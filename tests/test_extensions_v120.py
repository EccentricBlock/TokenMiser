"""Default trusted extensions and optional explicit-selection regressions."""
import json
import re
import unittest

import no_taskmaster  # noqa: F401
import test_install as helpers

I = helpers.I


class ExtensionsTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    snapshot = helpers.InstallerTests.snapshot

    def test_default_all_roles_inherit_mcp_and_skill(self):
        self.run_cli('install')
        manifest = json.loads((self.root / I.STATE).read_text())
        self.assertTrue(manifest['config']['inherit_mcp'])
        paths = [p for p in manifest['files'] if p.startswith('.claude/agents/')]
        self.assertEqual(12, len(paths))  # nine specialists and the three agents of the tasks group
        for path in paths:
            front = (self.root / path).read_text().split('---')[1]
            self.assertNotRegex(front, r'(?m)^skills:')
            self.assertNotRegex(front, r'(?m)^tools:')
            self.assertIn('permissionMode: default', front)
            denied = re.search(r'(?m)^disallowedTools: (.*)$', front)[1].split(', ')
            self.assertFalse({'Read','Grep','Glob','Skill','ToolSearch','ListSkills','SearchSkills'} & set(denied))
            self.assertEqual({'mcp__ide__executeCode'} if I.role_name(path) in ('investigator','reviewer','documentarian','task-clerk','coordinator','create-plan','build-plan') else set(), {t for t in denied if t.startswith('mcp__')})
            self.assertTrue({'NotebookEdit','PowerShell','Monitor','REPL','EnterWorktree','TaskStop'} <= set(denied))
            role = I.role_name(path)
            for tool in ('Bash','Agent','Edit','Write'):
                self.assertEqual(tool not in I.NATIVE[role] and tool!='Bash', tool in denied)
        self.assertIn('effort: medium', (self.root / I.TASK_CLERK).read_text())
        self.run_cli('check')
        before = self.snapshot()
        out, _ = self.run_cli('permissions')
        self.assertEqual({'permissions': {'allow': []}}, json.loads(out))
        self.assertEqual(before, self.snapshot())

    def test_explicit_mode_and_restore_are_persistent(self):
        self.run_cli('install', '--agents', 'task-clerk', '--task-tools', 'mcp__linear__update_issue')
        self.assertIn('mcp__linear__update_issue', (self.root / I.TASK_CLERK).read_text())
        self.assertIn('Skill, ToolSearch', (self.root / I.TASK_CLERK).read_text())
        out, _ = self.run_cli('permissions')
        self.assertNotIn('update_issue', out)
        self.run_cli('add', '--agents', 'reviewer')
        self.run_cli('install', '--inherit-mcp')
        state = json.loads((self.root / I.STATE).read_text())
        self.assertEqual(['investigator', 'reviewer', 'task-clerk'], state['roles'])
        self.assertTrue(state['config']['inherit_mcp'])
        self.assertEqual(['mcp__linear__update_issue'], state['config']['task_tools'])
        self.run_cli('install', '--inherit-task-mcp')
        self.assertNotIn('task_tools', json.loads((self.root / I.STATE).read_text())['config'])
        self.run_cli('check')
        before = self.snapshot()
        self.run_cli('install')
        self.assertEqual(before, self.snapshot())
        self.run_cli('install', '--inherit-mcp', '--task-tools', 'mcp__linear__update_issue', '--no-task-tools', expected=2)
        self.assertEqual(before, self.snapshot())

    def test_all_role_selections_inherited(self):
        import itertools
        for n in range(1, len(I.ROLES)+1):
            for groups in itertools.combinations(I.ROLES, n):
                config = {'server':'codebase-memory-mcp','turns':None,'tools':list(I.MCP),'inherit_mcp':True,'legacy_inherit':True,'task_mcp_mode':'legacy'}
                result = I.render(config, roles=list(groups))
                for path, content in result.items():
                    if path.startswith('.claude/agents/'):
                        front = content.decode().split('---')[1]
                        self.assertNotRegex(front, r'(?m)^tools:')
                        self.assertIn('disallowedTools:', front)
                        denied = re.search(r'(?m)^disallowedTools: (.*)$', front)[1].split(', ')
                        self.assertEqual({'mcp__ide__executeCode'} if I.role_name(path) in ('investigator','reviewer','documentarian','task-clerk','coordinator','create-plan','build-plan') else set(), {t for t in denied if t.startswith('mcp__')})
                        self.assertNotRegex(front, r'(?m)^skills:')
