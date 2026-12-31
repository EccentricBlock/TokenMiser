"""RC5 user-global approval, actionable permission warnings and upgrade controls."""
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
import test_install as helpers
import test_upgrade_v157 as upgrades

BASE, I = helpers.BASE, helpers.I
spec = importlib.util.spec_from_file_location('global_search_test', BASE/'scripts/global_search.py')
G = importlib.util.module_from_spec(spec)
spec.loader.exec_module(G)


class GlobalSearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.env = dict(os.environ, HOME=str(self.home))
        self.env.pop('CLAUDE_CONFIG_DIR', None)
        self.settings = self.home/'.claude/settings.json'

    def cli(self, *args, expected=0, env=None):
        p = subprocess.run([sys.executable, '-B', str(BASE/'scripts/install.py'), *args],
                           env=self.env if env is None else env, capture_output=True, text=True, timeout=10)
        self.assertEqual(expected, p.returncode, (p.stdout, p.stderr))
        return json.loads(p.stdout) if expected == 0 else p.stderr

    def write(self, data, mode=0o600):
        self.settings.parent.mkdir(exist_ok=True, mode=0o700)
        self.settings.write_bytes(data)
        self.settings.chmod(mode)

    def test_status_preview_create_and_idempotence(self):
        for args in [('global-search',), ('global-search', '--allow-global-search', '--dry-run')]:
            report = self.cli(*args)
            self.assertEqual(['Glob','Grep'],report['planned_additions'])
            self.assertEqual('unknown',report['effective_tool_availability'])
            self.assertFalse(self.settings.parent.exists())
        report = self.cli('global-search','--allow-global-search')
        self.assertTrue(report['changed']); self.assertEqual(['Glob','Grep'],report['added'])
        self.assertEqual({'permissions':{'allow':['Glob','Grep']}},json.loads(self.settings.read_bytes()))
        self.assertEqual(0o600,stat.S_IMODE(self.settings.stat().st_mode))
        self.assertEqual(0o700,stat.S_IMODE(self.settings.parent.stat().st_mode))
        before = (self.settings.read_bytes(),self.settings.stat().st_ino,self.settings.stat().st_mtime_ns)
        self.assertFalse(self.cli('global-search','--allow-global-search')['changed'])
        self.assertEqual(before,(self.settings.read_bytes(),self.settings.stat().st_ino,self.settings.stat().st_mtime_ns))

    def test_merge_preserves_all_unrelated_values_and_modes(self):
        original = {'permissions':{'allow':['Read','Glob','mcp__linear__get_issue'],
                     'deny':['Grep','Read(/secret)'],'ask':['Glob(*)'],'defaultMode':'default'},
                    'env':{'TOKEN':'private-test-value'},'hooks':{'SessionStart':[]},'other':{'decimal':0.125,'unicode':'é'}}
        self.write(json.dumps(original).encode(),0o640)
        before = self.settings.read_bytes()
        preview = self.cli('global-search','--allow-global-search','--dry-run')
        self.assertEqual(['Grep'],preview['planned_additions']); self.assertEqual(['deny','ask'],preview['broad_deny_or_ask_rules_present'])
        self.assertEqual(before,self.settings.read_bytes()); self.assertNotIn('private-test-value',str(preview))
        actual = self.cli('global-search','--allow-global-search')
        original['permissions']['allow'].append('Grep')
        self.assertEqual(original,json.loads(self.settings.read_bytes()))
        self.assertEqual(0o640,stat.S_IMODE(self.settings.stat().st_mode))
        self.assertEqual(['Grep'],actual['added']); self.assertNotIn('private-test-value',str(actual))
        self.assertEqual(['settings.json'],[p.name for p in self.settings.parent.iterdir()])

    def test_invalid_json_and_unsafe_numbers_refused_without_writes(self):
        for data in (b'[]',b'{',b'{"permissions":null}',b'{"permissions":{"allow":"Glob"}}',
                     b'{"permissions":{"deny":[3]}}',b'{"permissions":{},"permissions":{}}',
                     b'{"a":NaN}',b'{"a":1e999}',b'{"a":0.123456789123456789}',
                     b'{"a":'+b'9'*257+b'}',b'\xff'):
            with self.subTest(data=data[:50]):
                self.write(data)
                self.cli('global-search','--allow-global-search',expected=2)
                self.assertEqual(data,self.settings.read_bytes())
                self.assertEqual(['settings.json'],[p.name for p in self.settings.parent.iterdir()])

    def test_unsafe_files_and_directory_refused(self):
        self.write(b'{}',0o666)
        self.cli('global-search','--allow-global-search',expected=2)
        self.assertEqual(b'{}',self.settings.read_bytes()); self.settings.unlink()
        outside=self.home/'outside'; outside.write_bytes(b'{}')
        for link in ('symlink','hardlink','fifo'):
            with self.subTest(link=link):
                if link=='symlink': self.settings.symlink_to(outside)
                elif link=='hardlink': os.link(outside,self.settings)
                else: os.mkfifo(self.settings)
                self.cli('global-search','--allow-global-search',expected=2)
                self.settings.unlink()
                self.assertEqual(b'{}',outside.read_bytes())
        self.settings.parent.chmod(0o777)
        self.cli('global-search','--allow-global-search',expected=2)
        self.settings.parent.chmod(0o700); self.settings.parent.rmdir()
        outside_dir=self.home/'external'; outside_dir.mkdir()
        self.settings.parent.symlink_to(outside_dir,target_is_directory=True)
        self.cli('global-search','--allow-global-search',expected=2)
        self.assertFalse((outside_dir/'settings.json').exists())

    def test_extended_metadata_refused(self):
        self.write(b'{}')
        try:
            os.setxattr(self.settings, 'user.tokenmiser-test', b'keep')
        except OSError as exc:
            self.skipTest(f'Extended attributes unavailable: {exc}')
        self.cli('global-search','--allow-global-search',expected=2)
        self.assertEqual(b'{}',self.settings.read_bytes())
        self.assertEqual(b'keep',os.getxattr(self.settings,'user.tokenmiser-test'))

    def test_config_dir_override_and_scope_separation(self):
        other=self.home/'custom'; env=dict(self.env,CLAUDE_CONFIG_DIR=str(other))
        self.cli('global-search','--allow-global-search',env=env)
        self.assertTrue((other/'settings.json').exists()); self.assertFalse(self.settings.exists())
        for args in [('global-search','--allow-global-search','--target',str(self.home)),
                     ('global-search','--allow-global-search','--permission-mode','dontAsk'),
                     ('install','--allow-global-search','--target',str(self.home/'harness'))]:
            self.cli(*args,expected=2)
        self.assertFalse(self.settings.exists())
        for path in ('relative','/',str(self.home/'absent'/'nested')):
            self.cli('global-search','--allow-global-search',env=dict(self.env,CLAUDE_CONFIG_DIR=path),expected=2)
        harness=self.home/'harness'; harness.mkdir()
        p=subprocess.run([sys.executable,'-B',str(BASE/'scripts/install.py'),'install','--target',str(harness)],env=self.env,capture_output=True,text=True)
        self.assertEqual(0,p.returncode,p.stderr); self.assertFalse(self.settings.exists())

    def test_lock_replace_failure_and_concurrent_edit(self):
        self.write(b'{"permissions":{"allow":["Read"]}}')
        old=self.settings.read_bytes()
        fd=os.open(self.settings.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.cli('global-search','--allow-global-search',expected=2)
        finally: os.close(fd)
        with patch.dict(os.environ,self.env,clear=True),patch.object(G.os,'replace',side_effect=OSError('injected')):
            with self.assertRaises(OSError): G.run(apply=True)
        self.assertEqual(old,self.settings.read_bytes()); self.assertEqual(['settings.json'],[p.name for p in self.settings.parent.iterdir()])
        actual=G.snapshot; calls=0; concurrent=b'{"permissions":{"allow":["Read","LSP"]}}'
        def change(fd):
            nonlocal calls
            calls+=1
            if calls==2: self.settings.write_bytes(concurrent)
            return actual(fd)
        with patch.dict(os.environ,self.env,clear=True),patch.object(G,'snapshot',side_effect=change):
            with self.assertRaisesRegex(ValueError,'changed during planning'): G.run(apply=True)
        self.assertEqual(concurrent,self.settings.read_bytes()); self.assertEqual(['settings.json'],[p.name for p in self.settings.parent.iterdir()])


class PermissionWarningsTests(unittest.TestCase):
    def test_umask_details_and_advisory_only(self):
        with tempfile.TemporaryDirectory() as d:
            env=dict(os.environ,HOME=d,XDG_CONFIG_HOME=d+'/cfg',XDG_DATA_HOME=d+'/data',XDG_STATE_HOME=d+'/state')
            for mask, exposed, file, folder in [(0o000,'group write, other write','0666','0777'),(0o002,'group write','0664','0775'),(0o020,'other write','0646','0757'),(0o007,'group write','0660','0770'),(0o022,None,None,None),(0o027,None,None,None),(0o077,None,None,None)]:
                with self.subTest(mask=mask):
                    p=subprocess.run([sys.executable,'-B',str(BASE/'scripts/knowledge.py'),'status','--json'],env=env,umask=mask,capture_output=True,text=True,timeout=10)
                    self.assertEqual(0,p.returncode,p.stderr)
                    warnings=[w['message'] for w in json.loads(p.stdout)['warnings'] if w['code']=='INSECURE_UMASK']
                    if exposed:
                        self.assertEqual(1,len(warnings)); msg=warnings[0]
                        for term in (f'{mask:04o}',exposed,file,folder,'umask 0022','umask 0027','umask 0077','existing files','UMask','Advisory only'):
                            self.assertIn(term,msg)
                    else: self.assertEqual([],warnings)
                    self.assertEqual([],list(Path(d).iterdir()))


class RC4UpgradeTests(unittest.TestCase):
    setUp=helpers.InstallerTests.setUp
    run_cli=helpers.InstallerTests.run_cli
    snapshot=helpers.InstallerTests.snapshot
    write=helpers.InstallerTests.write
    shared=upgrades.UpgradeTests.shared
    old_install=upgrades.UpgradeTests.old_install
    manifest=upgrades.UpgradeTests.manifest
    modes=upgrades.UpgradeTests.modes
    backup=upgrades.UpgradeTests.backup

    def test_rc4_inherited_upgrade_rollback_and_no_settings_change(self):
        self.shared(); self.write('AGENTS.md','# Outside\n')
        self.write('.claude/settings.local.json','{"permissions":{"deny":["Grep"]},"hooks":{"custom":[]}}')
        self.old_install('1.5.8-RC4','--update-agents-md')
        before=self.snapshot(); modes=self.modes(); cfg=self.manifest()['config']; backup=self.backup()
        out,_=self.run_cli('upgrade','--backup-dir',str(backup),'--dry-run')
        self.assertIn('1.5.8-RC4 -> '+I.RELEASE,out); self.assertEqual(before,self.snapshot())
        self.run_cli('upgrade','--backup-dir',str(backup)); self.run_cli('check')
        self.assertEqual(cfg,self.manifest()['config'])
        self.assertEqual(before['.claude/settings.local.json'],self.snapshot()['.claude/settings.local.json'])
        for rel in self.manifest()['files']:
            if rel.startswith('.claude/agents/'):
                old_front=before[rel.replace('.claude/agents/', '.agents/agents/',1)].split(b'---',2)[1]
                new_front=(self.root/rel).read_bytes().split(b'---',2)[1]
                if I.role_name(rel) in ('investigator','reviewer','documentarian','task-clerk'):
                    self.assertEqual(1,new_front.count(b'mcp__ide__executeCode'))
                    new_front=new_front.replace(b', mcp__ide__executeCode',b'')
                if I.role_name(rel) in ('investigator','reviewer','documentarian','task-clerk'):
                    self.assertNotIn(b', Bash',new_front)
                    self.assertEqual(1,old_front.count(b', Bash'))
                    old_front=old_front.replace(b', Bash',b'')
                if I.role_name(rel)=='documentarian':
                    # The release before these rights denied Documentarian the Agent tool; it now holds it.
                    self.assertEqual(1,old_front.count(b', Agent, Task'))
                    self.assertTrue({b'Agent',b'Task'}.isdisjoint(re.search(rb'(?m)^disallowedTools: (.*)$',new_front)[1].split(b', ')))
                    old_front=old_front.replace(b', Agent, Task',b'')
                self.assertEqual(re.sub(rb"(?m)^description:.*$", b"",old_front).replace(b"claude-opus-5-5",b"claude-opus-5-6").replace(b"claude-sonnet-5-5",b"claude-sonnet-5-6"),re.sub(rb"(?m)^description:.*$", b"",new_front))
        self.run_cli('rollback','--backup-dir',str(backup)); self.assertEqual(before,self.snapshot()); self.assertEqual(modes,self.modes())
