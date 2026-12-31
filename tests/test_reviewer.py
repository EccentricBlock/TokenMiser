"""Role closure, selective lifecycle, and Reviewer contract."""
import itertools
import json
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
import test_install as helpers
import test_shared_layout as layouts

I, BASE = helpers.I, helpers.BASE


class ReviewerTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    write = helpers.InstallerTests.write
    snapshot = helpers.InstallerTests.snapshot
    shared = layouts.SharedLayoutTests.shared

    def manifest(self):
        return json.loads((self.root / I.STATE).read_text())

    def test_dependency_closure_all_nonempty_subsets(self):
        expected = {'investigator': {'investigator'}, 'diagnostics': {'investigator','diagnostics'},
                    'engineer': {'investigator','diagnostics','engineer'}, 'reviewer': {'investigator','reviewer'}, 'documentarian': {'investigator','documentarian'}}
        for n in range(1, len(expected)+1):
            for requested in itertools.combinations(expected, n):
                with self.subTest(requested=requested):
                    roles = I.resolve_roles(list(requested))
                    self.assertEqual(set().union(*(expected[r] for r in requested)), set(roles))
                    self.assertEqual(roles, I.resolve_roles(roles))
                    self.assertEqual(roles, I.resolve_roles(list(reversed(requested))))

    def test_default_all_and_exact_read_only_reviewers(self):
        self.run_cli('install', '--all-mcp-tools')
        self.assertEqual(list(I.ROLES), self.manifest()['roles'])
        for path, model, name in ((I.REVIEWER, 'claude-sonnet-5-6', 'Reviewer'),
                                  (I.REVIEWER_ADVANCED, 'claude-opus-5-6', 'Reviewer-Advanced')):
            text = (self.root / path).read_text()
            front = text.split('---')[1]
            self.assertIn(f'name: {name}\n', front)
            self.assertIn(f'model: {model}\n', front)
            self.assertIn('effort: high\n', front)
            self.assertIn('permissionMode: default\n', front)
            tools = re.search(r'^tools: (.*)$', front, re.M)[1].split(', ')
            self.assertEqual(['Read','Grep','Glob','LSP','Agent','Bash'] + I.names(self.manifest()['config']) + ['Skill','ToolSearch','ListSkills','SearchSkills'], tools)
            for token in ('maxTurns:', 'hooks:', 'memory:', 'isolation:', 'skills:', 'mcpServers:'):
                self.assertNotIn(token, front)
            self.assertNotIn('@REVIEWER_', text)
            for token in ('changes-required', 'satisfactory-for-scope', 'incomplete', 'minimal redacted reproduction',
                          'non-mutating static analysis', 'Do not execute tests', 'invokes the advanced tier, with explicit tier/scope/expenditure', 'Re-review after relevant changes'):
                self.assertIn(token, text)
        self.run_cli('check')

    def test_select_reviewer_native_only_and_rules(self):
        out, _ = self.run_cli('install', '--agents', 'reviewer', '--native-only', '--dry-run')
        self.assertIn('Required dependencies added: investigator', out)
        self.assertEqual({}, self.snapshot())
        self.run_cli('install', '--agents', 'reviewer', '--native-only')
        self.assertEqual(['investigator','reviewer'], self.manifest()['roles'])
        self.assertEqual(I.selected_files(['reviewer']) | {I.STATE}, set(self.snapshot()))
        rule = (self.root / I.RULE).read_text()
        for prefix in ('- Investigation.', '- Review.', '- Handoff.', '- Agent diagnostics and debugging.'):
            self.assertIn(prefix, rule)
        for prefix in ('- Engineering.', '- Diagnostics.'):
            self.assertNotIn(prefix, rule)
        self.assertIn('tools: Read, Grep, Glob, LSP, Agent, Bash, Skill, ToolSearch, ListSkills, SearchSkills\n', (self.root / I.REVIEWER).read_text())
        out, _ = self.run_cli('permissions')
        self.assertEqual({'permissions': {'allow': []}}, json.loads(out))
        before = self.snapshot()
        self.run_cli('install'); self.run_cli('check')
        self.assertEqual(before, self.snapshot())
        self.run_cli('check', '--agents', 'all', expected=1)
        self.assertEqual(before, self.snapshot())

    def test_shared_reconfigure_reduces_and_expands_owned_files(self):
        self.shared()
        doc = self.write('AGENTS.md', '# Existing\n- Keep.\n')
        self.run_cli('install', '--update-agents-md', '--agents', 'engineer')
        self.assertEqual(['investigator','diagnostics','engineer'], self.manifest()['roles'])
        self.assertTrue((self.root / I.DIAGNOSTICS_ADVANCED).exists())
        self.assertFalse((self.root / I.REVIEWER).exists())
        self.assertNotIn('- Review.', doc.read_text())
        before = self.snapshot()
        out, _ = self.run_cli('install', '--agents', 'reviewer', '--dry-run')
        self.assertIn('REMOVE: ' + I.ENGINEER, out)
        self.assertEqual(before, self.snapshot())
        self.run_cli('install', '--agents', 'reviewer')
        self.assertFalse((self.root / I.ENGINEER).exists())
        self.assertFalse((self.root / I.DIAGNOSTICS_ADVANCED).exists())
        self.assertNotIn('- Engineering.', doc.read_text())
        self.assertIn('- Review.', doc.read_text())
        self.assertEqual(1, doc.read_bytes().count(I.BEGIN))
        self.run_cli('install', '--agents', 'all', '--claude-rule')
        self.assertEqual('# Existing\n- Keep.\n', doc.read_text())
        self.assertTrue((self.root / I.REVIEWER_ADVANCED).exists())
        self.run_cli('check')
        self.run_cli('uninstall')
        self.assertEqual('# Existing\n- Keep.\n', doc.read_text())
        self.assertTrue((self.root / '.claude/agents').is_symlink())

    def test_unselected_unmanaged_files_preserved_and_conflicts_on_selection(self):
        external = self.write(I.REVIEWER, '---\nname: Reviewer\n---\nunmanaged\n')
        self.run_cli('install', '--agents', 'investigator')
        before = self.snapshot()
        self.run_cli('install', '--agents', 'reviewer', expected=2)
        self.assertEqual(before, self.snapshot())
        self.run_cli('uninstall')
        self.assertEqual('---\nname: Reviewer\n---\nunmanaged\n', external.read_text())

    def test_duplicate_reviewer_name_rejected(self):
        self.write('.claude/agents/custom.md', '---\nname: "Reviewer-Advanced"\n---\nother\n')
        self.run_cli('install', '--agents', 'reviewer', expected=2)
        self.assertFalse((self.root / I.STATE).exists())

    def test_modified_deselected_agent_refused(self):
        self.run_cli('install')
        self.write(I.REVIEWER, 'local changes')
        before = self.snapshot()
        self.run_cli('install', '--agents', 'investigator', expected=2)
        self.assertEqual(before, self.snapshot())

    def test_invalid_role_options(self):
        for options in (('install','--agents','all','reviewer'), ('install','--agents','reviewer','reviewer'),
                        ('install','--agents','unknown'), ('install','--agents'),
                        ('uninstall','--agents','reviewer'), ('permissions','--agents','reviewer')):
            with self.subTest(options=options):
                self.run_cli(*options, expected=2)
        self.assertEqual({}, self.snapshot())

    def test_manifest_invalid_selection_rejected(self):
        self.run_cli('install', '--agents', 'reviewer')
        p = self.root / I.STATE
        old = p.read_bytes()
        for roles in ([], ['reviewer'], ['all'], ['reviewer','investigator'], ['investigator','reviewer','reviewer'], ['investigator'], [True], None, 'reviewer'):
            with self.subTest(roles=roles):
                obj = json.loads(old); obj['roles'] = roles; p.write_text(json.dumps(obj))
                self.run_cli('uninstall', expected=2)
                self.assertTrue((self.root / I.REVIEWER).exists())
        p.write_bytes(old); self.run_cli('check')



    def test_rollback_on_selection_change(self):
        self.run_cli('install', '--agents', 'engineer', '--update-agents-md')
        before = self.snapshot(); put = I.put
        def fail(root, rel, data, mode=None):
            if rel == I.STATE:
                raise OSError('injected manifest failure')
            return put(root, rel, data, mode)
        with patch.object(I, 'put', side_effect=fail):
            self.run_cli('install', '--agents', 'reviewer', expected=2)
        self.assertEqual(before, self.snapshot())
        self.run_cli('check')

    def test_current_subset_uninstall_with_other_unowned_agent(self):
        self.run_cli('install', '--agents', 'reviewer', '--update-agents-md')
        self.write(I.ENGINEER, 'unmanaged engineer')
        self.run_cli('uninstall')
        self.assertEqual({I.ENGINEER: b'unmanaged engineer'}, self.snapshot())


class ReviewFixtureTests(unittest.TestCase):
    def test_known_review_defects_and_clean_counterexamples(self):
        data = json.loads((BASE / 'tests/reviewer-cases.json').read_text())
        fixture = BASE / 'tests' / data['fixture']
        for finding in data['findings']:
            lines = (fixture / finding['path']).read_text().splitlines()
            start, end = finding['lines']
            self.assertTrue(1 <= start <= end <= len(lines))
        for version in ('baseline', 'candidate'):
            directory = fixture / version
            result = subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests'],
                                    cwd=directory, capture_output=True, text=True, timeout=10)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertIn('Ran 1 test', result.stderr)
            namespace = {}
            exec(compile((directory / 'reservation.py').read_text(), 'reservation.py', 'exec'), namespace)
            reserve = namespace['reserve']
            def check(tenant, amount, reserve=reserve):
                account = {'tenant': 'a', 'available': 10}
                return reserve(account, tenant, amount), account['available']
            self.assertEqual((True, 0), check('a', 10))
            self.assertEqual((True, 7), check('a', 3))
            if version == 'baseline':
                for tenant, amount in (('b', 3), ('a', True), ('a', 11)):
                    self.assertEqual((False, 10), check(tenant, amount))
            else:
                self.assertEqual((True, 7), check('b', 3))
                self.assertEqual((True, 9), check('a', True))
                self.assertEqual((False, -1), check('a', 11))


if __name__ == '__main__':
    unittest.main()
