import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401

BASE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('installer', BASE / 'scripts/install.py')
I = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(I)
AGENT = '.claude/agents/investigator.md'
RULE = '.claude/rules/tokenmiser-delegation.md'
SKILL = '.claude/skills/investigate-codebase/SKILL.md'


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'harness with spaces'
        self.root.mkdir()

    def run_cli(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                result = I.main([*args, '--target', str(self.root)])
            except SystemExit as exc:
                result = exc.code
        self.assertEqual(expected, result, out.getvalue() + err.getvalue())
        return out.getvalue(), err.getvalue()

    def write(self, rel, value):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
        return path

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_preview_and_missing_check(self):
        self.run_cli('install', '--dry-run')
        self.assertEqual([], list(self.root.iterdir()))
        self.run_cli('check', expected=1)
        self.assertEqual([], list(self.root.iterdir()))

    def test_install_idempotent_preserves_files(self):
        self.write('CLAUDE.md', 'existing rules')
        self.write('.claude/settings.local.json', '{"permissions":{"deny":["Bash"]}}')
        self.write('.claude/agents/worker.md', '---\nname: worker\n---\nexisting worker')
        old = self.snapshot()
        self.run_cli('install')
        new = self.snapshot()
        self.assertEqual(set(old) | set(I.FILES) | set(I.TASK_SKILL_FILES) | {I.STATE}, set(new))
        for p in old:
            self.assertEqual(old[p], new[p])
        times = {p: (self.root / p).stat().st_mtime_ns for p in new}
        self.run_cli('install')
        self.run_cli('check')
        self.assertEqual(new, self.snapshot())
        self.assertEqual(times, {p: (self.root / p).stat().st_mtime_ns for p in new})

    def test_explicit_tool_contract(self):
        self.run_cli('install', '--all-mcp-tools')
        front = (self.root / AGENT).read_text().split('---')[1]
        self.assertIn('name: Investigator\n', front)
        self.assertIn('model: claude-haiku-5-5\n', front)
        self.assertIn('effort: high\n', front)
        self.assertIn('permissionMode: default\n', front)
        tools = re.search(r'^tools: (.*)$', front, re.M).group(1).split(', ')
        self.assertEqual(['Read', 'Grep', 'Glob', 'LSP', 'Bash'] + ['mcp__codebase-memory-mcp__' + x for x in I.MCP] + ['Skill','ToolSearch','ListSkills','SearchSkills'], tools)
        self.assertEqual(22, len(tools))
        self.assertNotIn('*', ''.join(tools))
        for field in ('memory:', 'hooks:', 'isolation:', 'skills:'):
            self.assertNotIn(field, front)
        manual = (self.root / SKILL).read_text().split('---')[1]
        for line in ('context: fork', 'agent: Investigator', 'effort: high', 'background: false', 'disable-model-invocation: true'):
            self.assertIn(line + '\n', manual)
        self.assertNotIn('allowed-tools:', manual)

    def test_reconfigure_and_persist(self):
        self.run_cli('install', '--mcp-server', 'graph-local', '--max-turns', '42', '--mcp-tools', 'search_graph', 'trace_path')
        self.run_cli('check')
        text = (self.root / AGENT).read_text()
        self.assertIn('maxTurns: 42', text)
        self.assertIn('tools: Read, Grep, Glob, LSP, Bash, mcp__graph-local__search_graph, mcp__graph-local__trace_path, Skill, ToolSearch, ListSkills, SearchSkills\n', text)
        self.run_cli('install')
        self.assertEqual(text, (self.root / AGENT).read_text())
        self.run_cli('install', '--native-only')
        self.assertIn('tools: Read, Grep, Glob, LSP, Bash, Skill, ToolSearch, ListSkills, SearchSkills\n', (self.root / AGENT).read_text())
        self.run_cli('check')

    def test_permissions_print_only(self):
        self.run_cli('install', '--mcp-tools', 'search_graph')
        before = self.snapshot()
        out, _ = self.run_cli('permissions')
        self.assertEqual({'permissions': {'allow': ['mcp__codebase-memory-mcp__search_graph']}}, json.loads(out))
        self.assertEqual(before, self.snapshot())

    def test_uninstall_owned_only_and_preview(self):
        self.write('.claude/settings.json', '{}')
        self.run_cli('install')
        old = self.snapshot()
        self.run_cli('uninstall', '--dry-run')
        self.assertEqual(old, self.snapshot())
        self.run_cli('uninstall')
        self.assertEqual({'.claude/settings.json': b'{}'}, self.snapshot())
        self.run_cli('uninstall')
        self.run_cli('check', expected=1)

    def test_unowned_identical_or_modified_refused(self):
        self.run_cli('install')
        (self.root / I.STATE).unlink()
        before = self.snapshot()
        self.run_cli('install', expected=2)
        self.run_cli('uninstall', expected=2)
        self.assertEqual(before, self.snapshot())

    def test_modified_managed_file_refused(self):
        self.run_cli('install')
        self.write(AGENT, 'modified')
        old = self.snapshot()
        for action in ('install', 'check', 'uninstall'):
            self.run_cli(action, expected=2)
        self.assertEqual(old, self.snapshot())

    def test_missing_managed_file_repaired(self):
        self.run_cli('install')
        original = self.snapshot()
        (self.root / RULE).unlink()
        self.run_cli('check', expected=1)
        self.run_cli('install')
        self.assertEqual(original, self.snapshot())

    def test_invalid_manifest_refused(self):
        for raw in ('null', '{"schema":1,"schema":1}', '{bad', '{}'):
            with self.subTest(raw=raw):
                self.write(I.STATE, raw)
                self.run_cli('install', expected=2)
                self.assertEqual(raw, (self.root / I.STATE).read_text())

    def test_manifest_injected_path_refused(self):
        self.run_cli('install')
        s = json.loads((self.root / I.STATE).read_text())
        s['files']['../../outside'] = 'a'*64
        self.write(I.STATE, json.dumps(s))
        self.run_cli('uninstall', expected=2)
        self.assertTrue((self.root / AGENT).exists())

    def test_competing_agent(self):
        self.write('.claude/agents/custom.md', '---\nname: "investigator" # existing\n---\n')
        self.run_cli('install', expected=2)
        self.assertFalse((self.root / AGENT).exists())


    def test_symlink_directory_and_file_refused(self):
        outside = Path(self.temp.name) / 'outside'
        outside.mkdir()
        (self.root / '.claude').symlink_to(outside, target_is_directory=True)
        self.run_cli('install', expected=2)
        self.assertEqual([], list(outside.iterdir()))
        (self.root / '.claude').unlink()
        p = self.root / AGENT
        p.parent.mkdir(parents=True)
        p.symlink_to(outside / 'missing')
        self.run_cli('install', expected=2)
        self.assertFalse((outside / 'missing').exists())

    def test_hardlink_refused(self):
        external = Path(self.temp.name) / 'external'
        external.write_text('external')
        p = self.root / AGENT
        p.parent.mkdir(parents=True)
        os.link(external, p)
        self.run_cli('install', expected=2)
        self.assertEqual('external', external.read_text())

    def test_bad_args(self):
        for args in (('--max-turns','0'), ('--max-turns','101'), ('--mcp-server','x__y'), ('--mcp-server','x*'), ('--mcp-tools','search_graph','search_graph'), ('--mcp-server','x\nBash')):
            with self.subTest(args=args):
                self.run_cli('install', *args, expected=2)
        self.run_cli('install', '--mcp-tools', 'index_repository', expected=2)
        self.assertEqual([], list(self.root.iterdir()))

    def test_target_reject(self):
        for target in (Path.home(), Path('/'), self.root / 'missing'):
            p = subprocess.run([sys.executable, '-B', str(BASE / 'scripts/install.py'), 'install', '--target', str(target)], capture_output=True)
            self.assertEqual(2, p.returncode)

    def test_rollback_on_mid_apply_failure(self):
        config = {'server': 'test', 'turns': 30, 'tools': []}
        changes = I.plan(self.root, 'install', config, None, None)
        original = I.put
        def faulty(root, rel, data, mode=None):
            if rel == RULE and data is not None:
                raise OSError('injected failure')
            return original(root, rel, data, mode)
        with patch.object(I, 'put', side_effect=faulty):
            with self.assertRaises(OSError):
                I.apply(self.root, changes)
        self.assertEqual({}, self.snapshot())
        self.assertEqual([], list(self.root.iterdir()))

    def test_rollback_reconfigure_preserves_original(self):
        self.run_cli('install')
        before = self.snapshot()
        raw, state = I.state(self.root)
        config = dict(state['config'], turns=45)
        changes = I.plan(self.root, 'install', config, raw, state)
        original = I.put
        def faulty(root, rel, data, mode=None):
            if rel == I.STATE:
                raise OSError('injected failure')
            return original(root, rel, data, mode)
        with patch.object(I, 'put', side_effect=faulty):
            with self.assertRaises(OSError):
                I.apply(self.root, changes)
        self.assertEqual(before, self.snapshot())

    def test_preflight_detects_race(self):
        changes = I.plan(self.root, 'install', {'server':'test','turns':30,'tools':[]}, None, None)
        self.write(AGENT, 'other writer')
        with self.assertRaises(ValueError):
            I.apply(self.root, changes)
        self.assertEqual({AGENT: b'other writer'}, self.snapshot())

    def test_example_evidence_exact(self):
        text = (BASE / 'docs/example-output.md').read_text()
        pattern = r'E\d+ — `([^`]+):(\d+)-(\d+)`[^\n]*\n\n```python\n(.*?)\n```'
        matches = re.findall(pattern, text, re.S)
        self.assertEqual(4, len(matches))
        for p, start, end, excerpt in matches:
            lines = (BASE / 'tests/fixtures/harness' / p).read_text().splitlines()
            self.assertEqual('\n'.join(lines[int(start)-1:int(end)]), excerpt)


if __name__ == '__main__':
    unittest.main()
