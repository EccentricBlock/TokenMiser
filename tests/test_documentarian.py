"""Direct graph access, document role selection and prior-release lifecycle."""
import json
import re
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
import test_install as helpers
import test_shared_layout as layouts

I, BASE = helpers.I, helpers.BASE

class DocumentarianTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    write = helpers.InstallerTests.write
    snapshot = helpers.InstallerTests.snapshot
    shared = layouts.SharedLayoutTests.shared

    def manifest(self):
        return json.loads((self.root / I.STATE).read_text())

    def tools(self, rel):
        return re.search(r'^tools: (.*)$', (self.root / rel).read_text(), re.M)[1].split(', ')

    def check_mcp(self):
        for path in self.manifest()['files']:
            if path.startswith('.claude/agents/'):
                self.assertEqual([] if path == I.TASK_CLERK else I.names(self.manifest()['config']), [t for t in self.tools(path) if t.startswith('mcp__')], path)

    def test_all_agents_direct_mcp_and_native_only(self):
        self.run_cli('install', '--all-mcp-tools', '--no-task-tools')
        self.assertEqual(12, len(I.selected_agent_names(self.manifest()['roles'])))  # nine before the tasks group, three planning agents with it
        self.check_mcp()
        self.run_cli('install', '--mcp-server', 'graph-local', '--mcp-tools', 'trace_path', 'search_graph')
        self.check_mcp()
        self.run_cli('install', '--native-only')
        self.check_mcp()
        self.run_cli('check')

    def test_documentarian_spawn_rights_and_exact_native_tools(self):
        self.run_cli('install', '--agents', 'documentarian', '--native-only')
        self.assertEqual(['investigator', 'documentarian'], self.manifest()['roles'])
        self.assertEqual(['Read','Grep','Glob','LSP','Edit','Write','Agent','Bash','Skill','ToolSearch','ListSkills','SearchSkills'], self.tools(I.DOCUMENTARIAN))
        text = (self.root / I.DOCUMENTARIAN).read_text()
        for term in ('model: claude-haiku-5-5', 'effort: high', 'permissionMode: default', 'AGENTS.md/CLAUDE.md', 'minimal redacted reproduction', 'You may spawn Investigator, Reviewer and Task-Clerk and no other child', 'direct task-system calls', 'Never invent tested results', 'documentation generators'):
            self.assertIn(term, text)
        for forbidden in ('@WORKER_TOOLS@', 'maxTurns:', 'mcpServers:', 'hooks:'):
            self.assertNotIn(forbidden, text)
        rule = (self.root / I.RULE).read_text()
        self.assertIn('- Documentation.', rule)
        for prefix in ('- Engineering.', '- Diagnostics.', '- Review.'):
            self.assertNotIn(prefix, rule)
        self.run_cli('check')

    def test_selective_add_remove_preserves_shared_layout(self):
        self.shared()
        doc = self.write('AGENTS.md', '# Existing\n- Preserve.\n')
        self.run_cli('install', '--agents', 'engineer', '--update-agents-md')
        before = self.snapshot()
        self.run_cli('install', '--agents', 'engineer', 'documentarian', '--dry-run')
        self.assertEqual(before, self.snapshot())
        self.run_cli('install', '--agents', 'engineer', 'documentarian')
        self.assertIn('- Documentation.', doc.read_text())
        self.run_cli('install')
        self.assertTrue((self.root / I.DOCUMENTARIAN).exists())
        self.run_cli('install', '--agents', 'engineer')
        self.assertFalse((self.root / I.DOCUMENTARIAN).exists())
        self.assertNotIn('- Documentation.', doc.read_text())
        self.run_cli('uninstall')
        self.assertEqual('# Existing\n- Preserve.\n', doc.read_text())
        self.assertTrue((self.root/'.claude/agents').is_symlink())



    def test_conflict_and_modified_deselection(self):
        p = self.write(I.DOCUMENTARIAN, 'unmanaged')
        self.run_cli('install', '--agents', 'investigator')
        before = self.snapshot()
        self.run_cli('install', '--agents', 'documentarian', expected=2)
        self.assertEqual(before, self.snapshot())
        p.unlink()
        self.run_cli('install', '--agents', 'documentarian')
        p.write_text('modified')
        before = self.snapshot()
        self.run_cli('install', '--agents', 'investigator', expected=2)
        self.assertEqual(before, self.snapshot())

    def test_addition_rollback(self):
        self.run_cli('install', '--agents', 'investigator', '--update-agents-md')
        before = self.snapshot(); original = I.put
        def fail(root, rel, data, mode=None):
            if rel == I.STATE:
                raise OSError('injected state failure')
            return original(root, rel, data, mode)
        with patch.object(I, 'put', side_effect=fail):
            self.run_cli('install', '--agents', 'documentarian', expected=2)
        self.assertEqual(before, self.snapshot())
        self.run_cli('check')

    def test_fixture_and_links(self):
        cases = json.loads((BASE/'tests/documentarian-cases.json').read_text())
        fixture = BASE/'tests'/cases['fixture']
        source = {}
        exec((fixture/'service.py').read_text(), source)
        for value in (True, False, 0, -1, '1', 1.0, None):
            self.assertFalse(source['reserve'](value))
        self.assertTrue(source['reserve'](1))
        for warning in cases['must_preserve']:
            self.assertIn(warning, (fixture/'README.md').read_text())
        self.assertIn('zero or positive', (fixture/'README.md').read_text())
        self.assertIn('(docs/documentarian.md)', (BASE/'README.md').read_text())
        self.assertIn('```mermaid', (BASE/'docs/documentarian.md').read_text())
        for rel in re.findall(r'\]\(([^\s)]+\.md)\)', (BASE/'docs/documentarian.md').read_text()):
            self.assertTrue((BASE/'docs'/rel).is_file(), rel)
