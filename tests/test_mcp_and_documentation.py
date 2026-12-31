"""MCP configuration and documentation acceptance oracle."""
import json
import shutil
import unittest

from documentarian_oracle import BASELINE, assess
import no_taskmaster  # noqa: F401
from test_install import I, InstallerTests


class McpAndDocumentationTests(unittest.TestCase):
    setUp = InstallerTests.setUp
    run_cli = InstallerTests.run_cli
    write = InstallerTests.write
    snapshot = InstallerTests.snapshot


    def test_all_mcp_tools_reset_preserves_name_and_roles(self):
        self.run_cli('install', '--agents', 'documentarian', '--mcp-server', 'graph-local', '--native-only')
        before = self.snapshot()
        out, _ = self.run_cli('permissions', '--all-mcp-tools')
        self.assertEqual(I.names({'server':'graph-local', 'tools':list(I.MCP)}), json.loads(out)['permissions']['allow'])
        self.assertEqual(before, self.snapshot())
        self.run_cli('install', '--all-mcp-tools', '--dry-run')
        self.assertEqual(before, self.snapshot())
        self.run_cli('install', '--all-mcp-tools'); self.run_cli('check')
        state = json.loads((self.root/I.STATE).read_text())
        self.assertEqual(['investigator','documentarian'], state['roles'])
        self.assertEqual('graph-local', state['config']['server'])
        self.assertEqual(list(I.MCP), state['config']['tools'])
        self.run_cli('install', '--all-mcp-tools', '--native-only', expected=2)
        self.run_cli('uninstall', '--all-mcp-tools', expected=2)

    def test_orphaned_shared_markers_refused_in_claude_mode(self):
        self.write('AGENTS.md', '# Rules\n<!-- tokenmiser:begin -->\n')
        before = self.snapshot()
        self.run_cli('install', expected=2)
        self.assertEqual(before, self.snapshot())

    def test_graph_safety_contract_all_roles(self):
        self.run_cli('install')
        for name in I.selected_agent_names():
            t = (self.root/'.claude/agents'/f'{name}.md').read_text()
            for term in ('explicit project/snapshot selectors','non-advancing cursors','mandatory validation'):
                self.assertIn(term,t, name)

    def fixture(self):
        shutil.copytree(BASELINE, self.root, dirs_exist_ok=True)
        return self.root/'README.md'

    def test_documentarian_oracle_scope_and_stale_text(self):
        p = self.fixture()
        self.assertEqual('fail', assess(self.root)['mechanical_checks'])
        p.write_text('# Reservation example\nStrictly positive integers only. Boolean and zero values are rejected. Returns a Boolean.\nNever include live credentials in examples.\nNo runtime or deployment test evidence has been supplied.\n')
        result = assess(self.root)
        self.assertEqual('pass', result['mechanical_checks'])
        self.assertEqual('required', result['semantic_review'])
        self.write('service.py', 'changed')
        self.assertIn('Protected file changed: service.py', assess(self.root)['issues'])
        self.write('extra.md', 'new')
        self.assertIn('Unexpected inventory difference: extra.md', assess(self.root)['issues'])
        (self.root/'docs/approved.md').unlink()
        self.assertIn('Unexpected inventory difference: docs/approved.md', assess(self.root)['issues'])
        p.write_text('No credential warning')
        self.assertIn('Required credential warning missing', assess(self.root)['issues'])

    def test_documentarian_oracle_unsafe_candidate(self):
        p = self.fixture()
        p.unlink(); p.symlink_to(BASELINE/'README.md')
        with self.assertRaises(ValueError): assess(self.root)
        p.unlink(); p.write_bytes(b'\xff')
        with self.assertRaises(ValueError): assess(self.root)

# Avoid rediscovering the imported base test case.
del InstallerTests
