"""RC3: independent task selection, bounded declaration discovery and exact upgrades."""
import json
import re
import subprocess
import sys
import unittest

import no_taskmaster  # noqa: F401
import test_install as helpers
import test_upgrade_v157 as upgrade_helpers

# Keep this order: the import above puts scripts/ on sys.path for those below.
# isort: split

import capabilities as C

I, BASE = helpers.I, helpers.BASE


class MCPConfigurationTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    write = helpers.InstallerTests.write
    snapshot = helpers.InstallerTests.snapshot
    old_install = upgrade_helpers.UpgradeTests.old_install
    manifest = upgrade_helpers.UpgradeTests.manifest
    shared = upgrade_helpers.UpgradeTests.shared
    backup = upgrade_helpers.UpgradeTests.backup
    modes = upgrade_helpers.UpgradeTests.modes

    def front(self, rel=I.TASK_CLERK):
        return (self.root / rel).read_text().split('---', 2)[1]

    def report(self, **kw):
        report = C.status(self.root, **kw)
        return report, next(a for a in report['agents'] if a['definition'] == 'task-clerk')

    def test_fresh_default_does_not_guess_backend_and_preserves_skills(self):
        self.write('.mcp.json', '{"mcpServers":{"linear":{"command":"dummy"}}}')
        out, _ = self.run_cli('install', '--mcp-servers', 'codebase-memory-mcp', 'linear')
        self.assertIn('inherits host MCP tools without a server allowlist', out)
        self.assertEqual(['mcp__ide__executeCode'], [t for t in re.search(r'(?m)^disallowedTools: (.*)$', self.front())[1].split(', ') if t.startswith('mcp__')])
        self.assertNotRegex(self.front(), r'(?m)^tools:')
        self.assertEqual('legacy', self.manifest()['config']['task_mcp_mode'])
        self.assertIn('mcp__linear__*', self.front(I.ENGINEER))
        self.run_cli('check'); before = self.snapshot()
        self.run_cli('install'); self.assertEqual(before, self.snapshot())
        self.run_cli('install', '--add-task-mcp-servers', 'linear', expected=2)
        self.run_cli('install', '--task-mcp-servers', 'linear')
        self.assertIn('mcp__linear__*', self.front()); self.assertNotIn('mcp__codebase-memory-mcp__*', self.front())

    def test_rc2_observed_bug_upgrade_with_explicit_linear_and_exact_rollback(self):
        self.shared()
        self.write('AGENTS.md', '# user instructions\n')
        self.write('.claude/settings.local.json', '{"hooks":{"custom":[]}}')
        self.old_install('1.5.8-RC2', '--update-agents-md')
        self.assertIn('mcp__codebase-memory-mcp__*', self.front())
        self.assertNotIn('mcp__linear__*', self.front())
        before = self.snapshot(); modes = self.modes(); backup = self.backup()
        out, _ = self.run_cli('upgrade', '--task-mcp-servers', 'linear', '--backup-dir', str(backup), '--dry-run')
        self.assertIn('1.5.8-RC2 -> '+I.RELEASE, out)
        self.assertIn('mcp__linear__*', out)
        self.assertNotIn('Task-Clerk selects only known CBM', out)
        self.assertFalse(backup.exists()); self.assertEqual(before, self.snapshot())
        self.run_cli('upgrade', '--task-mcp-servers', 'linear', '--backup-dir', str(backup))
        self.assertIn('mcp__linear__*', self.front()); self.assertNotIn('mcp__codebase-memory-mcp__*', self.front())
        self.assertEqual(re.sub(rb"(?m)^description:.*$", b"", before[".agents/agents/engineer.md"].split(b"---", 2)[1]).replace(b"claude-sonnet-5-5", b"claude-sonnet-5-6"), re.sub(rb"(?m)^description:.*$", b"", self.snapshot()[".agents/agents/engineer.md"].split(b"---", 2)[1]))
        self.assertEqual(before['.claude/settings.local.json'], self.snapshot()['.claude/settings.local.json'])
        self.run_cli('check'); self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot()); self.assertEqual(modes, self.modes())

    def test_legacy_selection_is_preserved_but_warned_on_upgrade(self):
        self.old_install('1.5.8-RC2')
        out, _ = self.run_cli('upgrade')
        self.assertIn('Task-Clerk selects only known CBM registrations', out)
        self.assertIn('mcp__codebase-memory-mcp__*', self.front())
        report, task = self.report(registered=['linear', 'codebase-memory-mcp'], required_task=['linear'])
        self.assertEqual(['linear'], task['mcp_selection']['required_task_servers_not_selected'])
        self.assertEqual('missing', report['required_task_selection_status'])
        self.assertFalse(report['runtime_readiness_established'])
        self.run_cli('install', '--add-task-mcp-servers', 'linear')
        report, task = self.report(registered=['linear', 'codebase-memory-mcp'], required_task=['linear'])
        self.assertEqual('declared-only', report['required_task_selection_status'])
        self.assertIn('mcp__linear__*', self.front())
        self.assertIn('mcp__codebase-memory-mcp__*', self.front())
        self.assertNotIn('mcp__linear__*', self.front(I.ENGINEER))

    def test_incremental_independence_and_order(self):
        self.run_cli('install', '--mcp-servers', 'codebase-memory-mcp', '--task-mcp-servers', 'linear', 'tasks')
        task = self.front()
        self.run_cli('install', '--add-mcp-servers', 'reports__v2', 'linear')
        self.assertEqual(task, self.front())
        self.run_cli('install', '--remove-mcp-servers', 'linear', '--add-mcp-servers', 'other')
        self.assertEqual(['codebase-memory-mcp', 'reports__v2', 'other'], self.manifest()['config']['mcp_servers'])
        code = self.front(I.ENGINEER)
        self.run_cli('install', '--add-task-mcp-servers', 'linear', 'jira', '--remove-task-mcp-servers', 'tasks')
        self.assertEqual(['linear', 'jira'], self.manifest()['config']['task_mcp_servers'])
        self.assertEqual(code, self.front(I.ENGINEER))
        before = self.snapshot(); self.run_cli('install', '--add-task-mcp-servers', 'jira'); self.assertEqual(before, self.snapshot())
        self.run_cli('check')

    def test_incremental_rejects_ambiguous_widening_and_invalid_names(self):
        self.run_cli('install', '--task-tools', 'mcp__linear__get_issue', '--all-mcp-tools')
        before = self.snapshot()
        for args in (('--add-task-mcp-servers','linear'), ('--add-mcp-servers','linear'),
                     ('--add-task-mcp-servers','linear','--task-mcp-servers','linear'),
                     ('--add-mcp-servers','linear','--native-only')):
            self.run_cli('install', *args, expected=2); self.assertEqual(before, self.snapshot())
        self.run_cli('install', '--mcp-servers', 'graph', '--task-mcp-servers', 'linear')
        before = self.snapshot()
        for args in (('--remove-task-mcp-servers','linear'), ('--remove-mcp-servers','graph'),
                     ('--remove-task-mcp-servers','missing'), ('--add-task-mcp-servers','*'),
                     ('--add-task-mcp-servers','x','x'), ('--add-task-mcp-servers','linear','--remove-task-mcp-servers','linear'),
                     ('--add-mcp-servers','x, Bash')):
            self.run_cli('install', *args, expected=2); self.assertEqual(before, self.snapshot())
        self.run_cli('uninstall','--add-task-mcp-servers','x',expected=2)
        self.run_cli('list','--add-mcp-servers','x',expected=2)
        self.assertEqual(before, self.snapshot())

    def test_discovery_names_only_and_no_auto_grants(self):
        path = self.write('.mcp.json', json.dumps({'mcpServers': {'linear': {'url':'https://example.invalid/private','headers':{'Authorization':'PRIVATE_MARKER'}}, 'reports__v2': {'command':'do-not-execute'}}}))
        self.run_cli('install'); before = self.snapshot()
        result, task = self.report(registered=['linear'], required_task=['linear'], discover_project=True)
        self.assertEqual(['linear','reports__v2'], result['mcp_registration_evidence']['project_declarations']['names'])
        self.assertFalse(result['mcp_registration_evidence']['project_declarations']['complete_host_inventory'])
        self.assertNotIn('PRIVATE_MARKER', json.dumps(result)); self.assertNotIn('example.invalid', json.dumps(result))
        self.assertIsNone(task['mcp_selection']['required_task_servers_not_selected'])
        self.assertEqual('inherited-policy', result['required_task_selection_status'])
        self.assertEqual(before, self.snapshot())
        path.write_text('{"mcpServers":{"linear":{},"linear":{}}}')
        with self.assertRaises(ValueError): C.project_registrations(self.root)
        path.write_text('{"mcpServers":{"bad\nname":{}}}')
        with self.assertRaises(ValueError): C.project_registrations(self.root)
        path.unlink(); path.symlink_to(self.root/I.STATE)
        with self.assertRaises(ValueError): C.project_registrations(self.root)

    def test_discovery_missing_file_and_disabled_or_broad_selection(self):
        self.assertEqual([], C.project_registrations(self.root)['names'])
        self.run_cli('install', '--no-task-tools')
        report, task = self.report(required_task=['linear'])
        self.assertEqual('none', task['mcp_selection']['mode']); self.assertEqual('missing', report['required_task_selection_status'])
        self.run_cli('install', '--legacy-inherit-task-mcp')
        report, task = self.report(required_task=['linear'])
        self.assertIsNone(task['mcp_selection']['required_task_servers_not_selected'])
        self.assertEqual('inherited-policy', report['required_task_selection_status'])
        self.run_cli('install', '--all-task-mcp-servers')
        self.assertEqual('unknown', self.report(required_task=['linear'])[0]['required_task_selection_status'])
        self.run_cli('install', '--task-tools', 'mcp__linear__get_issue')
        report, task = self.report(registered=[], required_task=['linear'])
        self.assertEqual('missing', report['required_task_selection_status'])
        self.assertEqual(['linear'], task['mcp_selection']['required_task_servers_not_in_operator_inventory'])
        self.assertEqual('exact', task['mcp_selection']['mode'])

    def test_capability_cli_exit_distinguishes_missing_required_backend(self):
        self.run_cli('install', '--no-task-tools')
        cmd = [sys.executable, '-B', str(BASE/'scripts/capabilities.py'), 'status','--target',str(self.root),'--registered-mcp-servers','linear','--required-task-servers','linear']
        r = subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(1,r.returncode,r.stderr); self.assertEqual('missing',json.loads(r.stdout)['required_task_selection_status'])
        self.run_cli('install','--task-mcp-servers','linear')
        r = subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(0,r.returncode,r.stderr); self.assertFalse(json.loads(r.stdout)['runtime_readiness_established'])
        self.run_cli('install','--agents','investigator')
        r = subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(1,r.returncode,r.stderr); self.assertEqual('task-clerk-not-installed',json.loads(r.stdout)['required_task_selection_status'])

    def test_required_backend_missing_file_is_not_declared_ready(self):
        self.run_cli('install','--task-mcp-servers','linear')
        (self.root/I.TASK_CLERK).unlink()
        report, task = self.report(required_task=['linear'])
        self.assertEqual('pending',report['static_status']); self.assertEqual('unknown',report['required_task_selection_status'])
        self.assertEqual('missing-or-pending',task['file_status'])

    def test_rc2_task_only_upgrade_preserves_exact_profile(self):
        self.old_install('1.5.8-RC2','--agents','task-clerk','--task-tools','mcp__linear__get_issue','--permission-mode','dontAsk')
        before=self.manifest()['config']; self.run_cli('upgrade'); self.assertEqual(before,self.manifest()['config']); self.run_cli('check')
        self.assertIn('mcp__linear__get_issue',self.front()); self.assertIn('permissionMode: dontAsk',self.front())

    def test_v157_default_upgrade_adds_linear_without_replacing_cbm(self):
        self.old_install('1.5.7-final')
        self.assertIn('mcp__codebase-memory-mcp__*', self.front())
        before = self.front(I.ENGINEER)
        self.run_cli('upgrade', '--add-task-mcp-servers', 'linear')
        self.assertIn('mcp__linear__*', self.front())
        self.assertIn('mcp__codebase-memory-mcp__*', self.front())
        # Prior release prompt changes are expected; exact native/MCP declarations remain.
        self.assertEqual(re.sub(r"(?m)^description:.*$", "", before).replace("claude-sonnet-5-5", "claude-sonnet-5-6"), re.sub(r"(?m)^description:.*$", "", self.front(I.ENGINEER)))
        self.run_cli('check')
