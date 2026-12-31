"""RC4 host inheritance, independent overrides, diagnostics and exact upgrade."""
import json
import re
import subprocess
import sys
import unittest

import no_taskmaster  # noqa: F401
from test_cbm_utilisation import export, native
import test_install as helpers
import test_upgrade_v157 as upgrades
import upgrade_fixtures as F

# Keep this order: the import above puts evals/ and scripts/ on sys.path for those below.
# isort: split

import capabilities as C
import capability_audit as audit

I, BASE = helpers.I, helpers.BASE


class TrustedExtensionsRC4Tests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    snapshot = helpers.InstallerTests.snapshot
    write = helpers.InstallerTests.write
    shared = upgrades.UpgradeTests.shared
    old_install = upgrades.UpgradeTests.old_install
    manifest = upgrades.UpgradeTests.manifest
    backup = upgrades.UpgradeTests.backup
    modes = upgrades.UpgradeTests.modes

    def front(self, rel):
        return (self.root / rel).read_text().split('---', 2)[1]

    def assert_inherited(self):
        for rel in self.manifest()['files']:
            if not rel.startswith('.claude/agents/'):
                continue
            front = self.front(rel)
            self.assertNotRegex(front, r'(?m)^tools:|^skills:|^mcpServers:')
            denied = set(re.search(r'(?m)^disallowedTools: (.*)$', front)[1].split(', '))
            self.assertFalse(any(t.startswith('Skill') for t in denied))
            self.assertEqual({'mcp__ide__executeCode'} if I.role_name(rel) in ('investigator','reviewer','documentarian','task-clerk','coordinator','create-plan','build-plan') else set(), {t for t in denied if t.startswith('mcp__')})
            self.assertFalse(denied & {'Read','Glob','Grep','Skill','ToolSearch','ListSkills','SearchSkills'})
            self.assertTrue({'NotebookEdit','RemoteTrigger','SendFeedback','PushNotification'} <= denied)
            native = I.NATIVE[I.role_name(rel)]
            for tool in ('Bash','Edit','Write','Agent'):
                self.assertEqual(tool not in native and tool!='Bash', tool in denied)
            self.assertEqual('Agent' not in native, 'Task' in denied)

    def test_fresh_default_no_inventory_no_host_settings(self):
        self.write('.mcp.json', '{"mcpServers":{"linear":{"command":"never-execute"}}}')
        self.write('.claude/settings.local.json', '{"permissions":{"deny":["mcp__private"]}}')
        before = self.snapshot()
        out, _ = self.run_cli('install', '--dry-run'); self.assertEqual(before, self.snapshot())
        self.assertIn('host-inherited pool', out); self.assertIn('--allowedTools Glob,Grep', out)
        self.run_cli('install'); self.assert_inherited()
        for rel, value in before.items(): self.assertEqual(value, self.snapshot()[rel])
        after = self.snapshot()
        self.write('.mcp.json', '{"mcpServers":{"linear":{},"new-server":{}}}')
        self.run_cli('check'); self.run_cli('install'); self.assert_inherited()
        for rel in self.manifest()['files']: self.assertEqual(after[rel], self.snapshot()[rel])
        self.assertEqual({'permissions': {'allow': []}}, json.loads(self.run_cli('permissions')[0]))

    def test_upgrade_rc3_preserve_then_explicit_broad_and_rollback(self):
        self.shared(); self.write('AGENTS.md', '# Keep\n'); self.write('.claude/settings.local.json', '{"hooks":{"custom":[]}}')
        self.old_install('1.5.8','--mcp-servers','codebase-memory-mcp','--task-mcp-servers','linear','--update-agents-md','--permission-mode','dontAsk')
        before = self.snapshot(); modes = self.modes(); backup = self.backup()
        out, _ = self.run_cli('upgrade','--backup-dir',str(backup),'--dry-run')
        self.assertIn('1.5.8 -> '+I.RELEASE,out); self.assertEqual(before,self.snapshot())
        self.run_cli('upgrade','--backup-dir',str(backup),'--inherit-mcp','--inherit-task-mcp')
        self.assert_inherited(); self.assertIn('permissionMode: dontAsk', self.front(I.TASK_CLERK)); self.run_cli('check')
        self.assertEqual(before['.claude/settings.local.json'],self.snapshot()['.claude/settings.local.json'])
        self.run_cli('rollback','--backup-dir',str(backup)); self.assertEqual(before,self.snapshot()); self.assertEqual(modes,self.modes())
        self.run_cli('upgrade','--backup-dir',str(self.backup('again'))); self.assertIn('mcp__linear__*',self.front(I.TASK_CLERK)); self.assertIn('mcp__codebase-memory-mcp__*',self.front(I.ENGINEER)); self.run_cli('check')

    def test_predecessor_unconfigured_preserved_and_opt_in(self):
        F.install_as(self.root, '1.5.8', {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP), 'inherit_mcp': True,
                                        'task_mcp_mode': 'unconfigured'})
        self.run_cli('upgrade')
        self.assertEqual('unconfigured', self.manifest()['config']['task_mcp_mode'])
        self.run_cli('install','--inherit-mcp','--inherit-task-mcp'); self.assert_inherited(); self.run_cli('check')

    def test_explicit_profiles_reversible_independent_and_no_preload(self):
        self.run_cli('install'); self.assert_inherited()
        self.run_cli('install','--mcp-servers','reports__v2','linear','--task-tools','mcp__linear__get_issue')
        task = self.front(I.TASK_CLERK)
        self.assertIn('mcp__reports__v2__*',self.front(I.ENGINEER)); self.assertIn('mcp__linear__get_issue',task)
        self.run_cli('install','--inherit-mcp'); self.assertEqual(task,self.front(I.TASK_CLERK))
        self.assertNotRegex(self.front(I.ENGINEER),r'(?m)^tools:')
        self.run_cli('install','--native-only','--no-task-tools')
        for rel in self.manifest()['files']:
            if rel.startswith('.claude/agents/'):
                front=self.front(rel); self.assertNotIn('mcp__', re.search(r'(?m)^tools: (.*)$',front)[1]); self.assertIn('Skill, ToolSearch, ListSkills, SearchSkills',front)
                denied=re.search(r'(?m)^disallowedTools: (.*)$',front)
                self.assertEqual('mcp__ide__executeCode' if I.role_name(rel) in ('investigator','reviewer','documentarian','task-clerk','coordinator','create-plan','build-plan') else None, denied[1] if denied else None)
                self.assertNotRegex(front,r'(?m)^skills:')
        self.assertNotIn('legacy_inherit',self.manifest()['config'])
        self.run_cli('install','--inherit-mcp','--inherit-task-mcp'); self.assert_inherited(); self.run_cli('check')
        before=self.snapshot()
        for opts in (('--add-mcp-servers','linear'),('--remove-task-mcp-servers','linear'),('--inherit-task-mcp','--no-task-tools')):
            self.run_cli('install',*opts,expected=2); self.assertEqual(before,self.snapshot())

    def test_status_distinguishes_inherited_policy_from_runtime(self):
        self.run_cli('install'); before=self.snapshot()
        r=C.status(self.root,registered=['linear','future-server'],required_task=['linear'])
        self.assertEqual('inherited-policy',r['required_task_selection_status']); self.assertFalse(r['runtime_readiness_established'])
        for a in r['agents']:
            self.assertEqual('host-inherited',a['mcp_selection']['mode']); self.assertEqual('inherited',a['skill_request']); self.assertEqual('unknown',a['effective_tools'])
            self.assertIsNone(a['mcp_selection']['operator_inventory_not_selected'])
        self.assertEqual('missing', C.status(self.root,registered=[],required_task=['linear'])['required_task_selection_status'])
        self.assertEqual('inherited-policy', C.status(self.root,required_task=['linear'])['required_task_selection_status'])
        cmd=[sys.executable,'-B',str(BASE/'scripts/capabilities.py'),'status','--target',str(self.root),'--required-task-servers','linear']
        self.assertEqual(0,subprocess.run(cmd,capture_output=True).returncode); self.assertEqual(before,self.snapshot())
        (self.root/I.TASK_CLERK).unlink(); self.assertEqual('unknown', C.status(self.root,required_task=['linear'])['required_task_selection_status'])
        self.assertEqual(1,subprocess.run(cmd,capture_output=True).returncode)

    def test_versioned_native_exclusions_do_not_relabel_old_forbidden_calls(self):
        s=export(native('PreToolUse','T1',tool='RemoteTrigger'),native('PostToolUse','T1',tool='RemoteTrigger'))
        self.assertFalse(audit.inventory(s,policy_version='1.5.7')['operations'][0]['forbidden_request'])
        self.assertTrue(audit.inventory(s,policy_version='1.5.8-RC4')['operations'][0]['forbidden_request'])
