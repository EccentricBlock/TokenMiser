"""Actual predecessor ownership, in-place upgrade, recovery and policy separation."""
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import re
import stat
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
from test_capabilities_v157 import A, audit_labels, pair, positive_search
from test_cbm_utilisation import export
import test_install as helpers
import test_shared_layout as layouts

I, BASE = helpers.I, helpers.BASE
spec = importlib.util.spec_from_file_location('upgrade_test', BASE/'scripts/upgrade.py')
U = importlib.util.module_from_spec(spec)
spec.loader.exec_module(U)


class UpgradeTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    write = helpers.InstallerTests.write
    snapshot = helpers.InstallerTests.snapshot
    shared = layouts.SharedLayoutTests.shared

    def old_install(self, label='1.5.7-RC1', *options):
        with U.renderer(BASE, label) as old:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(0, old.main(['install', '--target', str(self.root), *options]))
            return json.loads((self.root/I.STATE).read_bytes())

    def manifest(self):
        return json.loads((self.root/I.STATE).read_bytes())

    def modes(self):
        return {p.relative_to(self.root).as_posix(): stat.S_IMODE(p.stat().st_mode)
                for p in self.root.rglob('*') if p.is_file()}

    def backup(self, name='recovery'):
        return Path(self.temp.name)/name

    def test_actual_four_predecessors_both_delegation_destinations(self):
        for label in U.RELEASES:
            for embedded in (False, True):
                with self.subTest(label=label, embedded=embedded):
                    root = self.root
                    self.root = root/f'{label}-{embedded}'
                    self.root.mkdir()
                    self.write('AGENTS.md', '# Unrelated\n')
                    self.write('.claude/settings.local.json', '{"hooks":{"custom":[]}}')
                    self.write('.claude/agents/custom.md', '---\nname: custom\n---\nKeep')
                    old = self.old_install(label, '--agents', 'reviewer', 'task-clerk', '--max-turns', '19',
                                           '--mcp-server', 'graph-local', '--mcp-tools', 'trace_path',
                                           '--task-tools', 'mcp__tasks__read', '--update-agents-md' if embedded else '--claude-rule')
                    if embedded:
                        p = self.root/'AGENTS.md'
                        p.write_bytes(p.read_bytes()+b'\n# Added later\n')
                    before = self.snapshot()
                    # A snapshot of the release still installed is owned as 'current' while their bytes are identical.
                    try:
                        I.state(self.root)
                    except ValueError:
                        source = label
                    else:
                        self.assertEqual(I.RELEASE, label)
                        source = 'current'
                    out, _ = self.run_cli('upgrade', '--dry-run')
                    self.assertIn(f'{source} -> {I.RELEASE}', out)
                    self.assertEqual(before, self.snapshot())
                    self.run_cli('upgrade'); self.run_cli('check')
                    new = self.manifest()
                    self.assertEqual(I.VERSION,new['version'])
                    self.assertEqual(old['roles'],new['roles'])
                    self.assertEqual(old['layout'],new['layout'])
                    self.assertEqual(4,new['schema']); self.assertEqual(I.RELEASE,new['release_id'])
                    for key in ('turns','server','tools','task_tools'):
                        self.assertEqual(old['config'][key],new['config'][key])
                    for rel in ('.claude/settings.local.json','.claude/agents/custom.md'):
                        self.assertEqual(before[rel],self.snapshot()[rel])
                    if embedded:
                        outside=I.remove_block((self.root/'AGENTS.md').read_bytes(),new['agents_md'],new['roles'])
                        self.assertIn(b'# Unrelated',outside); self.assertIn(b'# Added later',outside)
                    else:
                        self.assertEqual(before['AGENTS.md'],(self.root/'AGENTS.md').read_bytes())
                    current=self.snapshot(); self.run_cli('upgrade'); self.assertEqual(current,self.snapshot())
                    self.root=root

    def test_rc1_same_version_upgrade_and_rollback_preserves_profile(self):
        self.shared()
        self.write('AGENTS.md','# Outside policy\n')
        self.write('.claude/settings.local.json','{"hooks":{"custom":[]}}')
        self.old_install('1.5.8-RC1','--agents','all','--mcp-servers','graph-local','tasks','--task-mcp-servers','tasks','--update-agents-md')
        before=self.snapshot(); modes=self.modes(); cfg=self.manifest()['config']; backup=self.backup()
        out,_=self.run_cli('upgrade','--backup-dir',str(backup),'--dry-run'); self.assertIn('1.5.8-RC1 -> '+I.RELEASE,out)
        self.assertEqual(before,self.snapshot()); self.run_cli('upgrade','--backup-dir',str(backup)); self.run_cli('check')
        self.assertEqual(cfg,self.manifest()['config']); self.assertEqual(before['.claude/settings.local.json'],self.snapshot()['.claude/settings.local.json'])
        self.run_cli('rollback','--backup-dir',str(backup)); self.assertEqual(before,self.snapshot()); self.assertEqual(modes,self.modes())

    def test_shared_alias_knowledge_and_exact_backup_rollback(self):
        self.shared()
        self.write('.agents/agents/custom.md','---\nname: custom\n---\nkeep')
        (self.root/'AGENTS.md').write_bytes(b'\xef\xbb\xbf# Existing\r\nNo newline')
        self.write('.claude/settings.local.json','{"hooks":{"custom":[]}}')
        # Simulate a previously admitted and installed knowledge skill without
        # constructing or mutating a live registry; exact predecessor renderer owns bytes.
        with U.renderer(BASE,'1.5.7-RC1') as old:
            config={'server':'graph-local','tools':list(old.MCP),'turns':11,'inherit_mcp':True,
                    'mcp_servers':['graph-local','tasks'], 'permission_mode':'dontAsk','knowledge':True}
            old.apply(self.root,old.plan(self.root,'install',config,None,None,True,['all']))
        p=self.root/I.ENGINEER; p.chmod(0o640)
        before=self.snapshot(); modes=self.modes(); backup=self.backup()
        self.run_cli('upgrade','--backup-dir',str(backup),'--dry-run')
        self.assertFalse(backup.exists()); self.assertEqual(before,self.snapshot())
        self.run_cli('upgrade','--backup-dir',str(backup)); self.run_cli('check')
        self.assertTrue(self.manifest()['config']['knowledge'])
        self.assertEqual('dontAsk',self.manifest()['config']['permission_mode'])
        self.assertEqual(['graph-local','tasks'],self.manifest()['config']['task_mcp_servers'])
        self.assertEqual(0o640,stat.S_IMODE(p.stat().st_mode))
        self.assertEqual(0o700,stat.S_IMODE(backup.stat().st_mode))
        self.assertEqual(0o600,stat.S_IMODE((backup/'recovery.json').stat().st_mode))
        after=self.snapshot(); self.run_cli('rollback','--backup-dir',str(backup),'--dry-run')
        self.assertEqual(after,self.snapshot())
        self.run_cli('rollback','--backup-dir',str(backup))
        self.assertEqual(before,self.snapshot()); self.assertEqual(modes,self.modes())
        self.run_cli('rollback','--backup-dir',str(backup)); self.assertEqual(before,self.snapshot())
        with U.renderer(BASE,'1.5.7-RC1') as old:
            raw,owned=old.state(self.root); self.assertFalse(any(a!=b for _,a,b in old.plan(self.root,'check',owned['config'],raw,owned)))

    def test_upgrade_failure_restores_bytes_and_modes_after_manifest_commit(self):
        self.old_install('1.5.6-final','--update-agents-md')
        (self.root/I.ENGINEER).chmod(0o640)
        before=self.snapshot(); modes=self.modes(); original=I.put; calls=[]
        def fail(root, rel, data, mode=None):
            original(root,rel,data,mode)
            if rel==I.STATE and not calls:
                calls.append(rel); raise OSError('synthetic commit failure')
        backup=self.backup()
        with patch.object(I,'put',side_effect=fail):
            self.run_cli('upgrade','--backup-dir',str(backup),expected=2)
        self.assertEqual(before,self.snapshot()); self.assertEqual(modes,self.modes())
        self.assertTrue((backup/'recovery.json').is_file())
        self.run_cli('rollback','--backup-dir',str(backup)); self.assertEqual(before,self.snapshot())

    def test_recovery_after_partial_file_publication(self):
        self.old_install('1.5.6-RC1','--agents','reviewer','--claude-rule')
        before=self.snapshot(); modes=self.modes(); backup=self.backup()
        original=I.put; writes=[]
        class SimulatedCrash(BaseException): pass
        def crash(root,rel,data,mode=None):
            original(root,rel,data,mode); writes.append(rel)
            if len(writes)==3: raise SimulatedCrash()
        with patch.object(I,'put',side_effect=crash), self.assertRaises(SimulatedCrash):
            with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                I.main(['upgrade','--target',str(self.root),'--agents','all','--update-agents-md','--backup-dir',str(backup)])
        self.assertNotEqual(before,self.snapshot())
        self.run_cli('rollback','--backup-dir',str(backup)); self.assertEqual(before,self.snapshot()); self.assertEqual(modes,self.modes())

    def test_rollback_restores_removed_rule_and_modes(self):
        self.old_install('1.5.7-RC1','--agents','reviewer','--claude-rule')
        (self.root/I.RULE).chmod(0o644)
        before=self.snapshot(); modes=self.modes(); backup=self.backup()
        self.run_cli('upgrade','--agents','all','--update-agents-md','--backup-dir',str(backup)); self.run_cli('check')
        self.assertFalse((self.root/I.RULE).exists()); self.assertTrue((self.root/'AGENTS.md').exists())
        self.run_cli('rollback','--backup-dir',str(backup))
        self.assertEqual(before,self.snapshot()); self.assertEqual(modes,self.modes())

    def test_drift_missing_forged_and_unowned_refuse_without_mutation(self):
        self.old_install('1.5.7-RC1','--agents','investigator','--update-agents-md')
        p=self.root/helpers.AGENT; data=p.read_bytes(); raw=(self.root/I.STATE).read_bytes()
        for variant in ('missing','modified','forged','block','collision'):
            with self.subTest(variant=variant):
                if variant=='missing':p.unlink()
                elif variant=='modified':p.write_bytes(data+b'\nchanged')
                elif variant=='forged':
                    p.write_bytes(data+b'\nchanged'); obj=json.loads(raw);obj['files'][helpers.AGENT]=I.digest(p.read_bytes());(self.root/I.STATE).write_text(json.dumps(obj))
                elif variant=='block':
                    q=self.root/'AGENTS.md'; saved=q.read_bytes();q.write_bytes(saved.replace(I.BEGIN,I.BEGIN+b'\nchanged',1))
                else:self.write(I.ENGINEER,'unowned agent')
                snap=self.snapshot()
                self.run_cli('upgrade','--agents','all',expected=2);self.assertEqual(snap,self.snapshot())
                p.write_bytes(data);(self.root/I.STATE).write_bytes(raw)
                if variant=='block':q.write_bytes(saved)
                if variant=='collision':(self.root/I.ENGINEER).unlink()
        self.run_cli('upgrade');self.run_cli('check')

    def test_backup_tamper_and_external_edit_never_overwritten(self):
        self.old_install(); backup=self.backup(); self.run_cli('upgrade','--backup-dir',str(backup))
        file=backup/'recovery.json'; raw=file.read_bytes(); obj=json.loads(raw)
        # Even with recalculated integrity digest, an arbitrary preimage is not a trusted renderer transition.
        obj['record']['entries'][0]['before']=U.encoded(b'forged')
        obj['sha256']=U.plan_digest(obj['record']);file.write_text(json.dumps(obj))
        after=self.snapshot();self.run_cli('rollback','--backup-dir',str(backup),expected=2);self.assertEqual(after,self.snapshot())
        file.write_bytes(raw);p=self.root/helpers.AGENT;p.write_bytes(b'new external edit')
        after=self.snapshot();self.run_cli('rollback','--backup-dir',str(backup),expected=2);self.assertEqual(after,self.snapshot())

    def test_backup_destination_privacy_and_wrong_target(self):
        self.old_install();before=self.snapshot()
        for p in (self.root/'inside',Path('relative'),self.backup().parent):
            self.run_cli('upgrade','--backup-dir',str(p),expected=2);self.assertEqual(before,self.snapshot())
        backup=self.backup();self.run_cli('upgrade','--backup-dir',str(backup))
        file=backup/'recovery.json';file.chmod(0o644);self.run_cli('rollback','--backup-dir',str(backup),expected=2);file.chmod(0o600)
        root=self.root;self.root=root.parent/'other';self.root.mkdir();self.run_cli('rollback','--backup-dir',str(backup),expected=2);self.root=root
        self.run_cli('rollback','--backup-dir',str(backup),'--native-only',expected=2)

    def test_missing_unknown_and_foreign_manifest_fail_closed(self):
        self.run_cli('upgrade',expected=2);self.assertEqual({},self.snapshot())
        self.old_install();p=self.root/I.STATE;obj=json.loads(p.read_bytes());obj['version']='1.5.4';p.write_text(json.dumps(obj))
        # An installation of an unregistered older version is no longer refused for its version: with every managed
        # file intact it upgrades from its manifest checksums. An edited file is still refused, and so is a foreign product.
        agent=self.root/helpers.AGENT;data=agent.read_bytes();agent.write_bytes(data+b'\nedit')
        before=self.snapshot();_,err=self.run_cli('upgrade',expected=2);self.assertEqual(before,self.snapshot());self.assertIn('modified',err)
        # With every file intact again, only the product can cause the next refusal.
        agent.write_bytes(data);obj['product']='Foreign';p.write_text(json.dumps(obj));before=self.snapshot()
        _,err=self.run_cli('upgrade',expected=2);self.assertEqual(before,self.snapshot());self.assertIn('Unsupported predecessor ownership',err)
        obj['product']='TokenMiser';p.write_text(json.dumps(obj));self.run_cli('upgrade');self.run_cli('check')

    def test_upgrade_obeys_lock(self):
        self.old_install();before=self.snapshot()
        with I.workspace_lock(self.root): self.run_cli('upgrade',expected=2)
        self.assertEqual(before,self.snapshot())

    def test_invalid_compat_snapshot_refused_before_execution(self):
        with self.assertRaises(ValueError):
            with U.renderer(BASE,'unknown'):pass
        temp=Path(self.temp.name)/'source'; (temp/'compat').mkdir(parents=True)
        (temp/'compat/1.5.7-RC1.zip').write_bytes(b'not an archive')
        with self.assertRaisesRegex(ValueError,'integrity'):
            with U.renderer(temp,'1.5.7-RC1'):pass

    def test_code_task_selection_never_silently_coupled(self):
        self.run_cli('install','--mcp-servers','graph-local','reports__v2','--task-mcp-servers','task-backend')
        before=(self.root/I.TASK_CLERK).read_bytes()
        for opts in (('--native-only',),('--all-mcp-tools',),('--mcp-servers','another-graph'),('--all-mcp-servers',),('--legacy-inherit-mcp',)):
            self.run_cli('install',*opts);self.assertEqual(before,(self.root/I.TASK_CLERK).read_bytes())
        self.run_cli('install','--task-tools','mcp__task-backend__get_task')
        exact=(self.root/I.TASK_CLERK).read_bytes();self.assertNotIn(b'mcp__graph-local__',exact)
        self.run_cli('install','--all-mcp-tools');self.assertEqual(exact,(self.root/I.TASK_CLERK).read_bytes())
        self.run_cli('install','--no-task-tools');front=(self.root/I.TASK_CLERK).read_text().split('---')[1]
        self.assertNotIn('mcp__',re.search(r'(?m)^tools: (.*)$',front)[1]);self.assertIn('Skill',front)
        self.assertEqual('mcp__ide__executeCode',re.search(r'(?m)^disallowedTools: (.*)$',front)[1])
        self.run_cli('install','--native-only','--all-task-mcp-servers')
        self.assertIn(b'mcp__*',(self.root/I.TASK_CLERK).read_bytes());self.assertNotIn(b'mcp__*',(self.root/I.ENGINEER).read_bytes())
        self.run_cli('install','--legacy-inherit-task-mcp');self.assertIn(b'disallowedTools:',(self.root/I.TASK_CLERK).read_bytes())
        self.run_cli('check')

    def test_positive_probe_cannot_omit_actor_failure(self):
        from test_cbm_utilisation import native
        s=export(*positive_search(),native('PreToolUse','N4',tool='Grep'),native('PermissionDenied','N4',tool='Grep'))
        labels=audit_labels(s,event_ids=[e['event_id'] for e in s['events'][:6]])
        r=A.score(s,labels)['probe_outcomes'][0]
        self.assertEqual('unverified',r['disposition']);self.assertFalse(r['all_observed_actor_operations_bound']);self.assertFalse(r['probe_pass_established'])

    def test_actor_cannot_be_split_across_distinct_probes(self):
        s=export(*positive_search(),*pair('Skill','N4',response={'skill':'tm-capability-probe','loaded':True},tool_input={'skill':'tm-capability-probe'}))
        lab=audit_labels(s,event_ids=[e['event_id'] for e in s['events'][:6]])
        p=copy.deepcopy(lab['probes'][0]);p.update(probe_id='S01',attempt_id='attempt-2',event_ids=[e['event_id'] for e in s['events'][6:]])
        lab['probes'].append(p)
        with self.assertRaisesRegex(ValueError,'reuse of observed actor'):A.score(s,lab)
