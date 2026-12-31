"""Role authority and exact predecessor ownership for v1.5.7.2."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import no_taskmaster  # noqa: F401

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import install as I
import readonly_activation as A
import readonly_policy as P
import upgrade

CFG={'server':'codebase-memory-mcp','turns':None,'tools':list(I.MCP),'inherit_mcp':True,'legacy_inherit':True}
ROLES=('investigator','reviewer','reviewer-advanced','documentarian','diagnostics','diagnostics-advanced','engineer','engineer-advanced','task-clerk')

class SpecialistShellTests(unittest.TestCase):
    def test_all_roles_and_explicit_profiles(self):
        for role in ROLES:
            with self.subTest(role=role):
                policy=I.tool_policy(role+'.md',CFG);denied=policy['disallowedTools']
                self.assertNotIn('tools',policy)
                self.assertNotIn('Bash', denied)
                self.assertEqual(role in ('investigator','reviewer','reviewer-advanced','task-clerk'),'Write' in denied)
                self.assertEqual(role in ('investigator','task-clerk'),'Agent' in denied)
                self.assertEqual(role in ('investigator','reviewer','reviewer-advanced','documentarian','task-clerk'),P.NOTEBOOK in denied)
                self.assertFalse(any(x in denied for x in ('mcp__*','mcp__ide__*','Skill','ToolSearch','Grep','Glob','LSP')))
                explicit=I.tool_policy(role+'.md',{**CFG,'inherit_mcp':False,'legacy_inherit':False,'task_tools':[]})
                self.assertIn('Bash', explicit['tools'])
                if role in I.SHELL_ROLES:
                    disabled={**CFG,'shell_profiles':{role:'disabled'}}
                    self.assertIn('Bash',I.tool_policy(role+'.md',disabled)['disallowedTools'])
                    guarded={**CFG,'shell_profiles':{role:'read-only'}}
                    if role in ('documentarian','task-clerk'):
                        with self.assertRaises(ValueError):I.validate(guarded)
                    else:
                        I.validate(guarded);self.assertEqual('disabled',I.shell_profile(role+'.md',guarded)['effective'])
        for profile in ({'task-clerk':'read-only'},{'reviewer':'bogus'},{'reviewer':[]},None):
            with self.assertRaises((ValueError,TypeError)):I.validate({**CFG,'shell_profiles':profile})
    def test_exact_predecessor_upgrade_and_rollback(self):
        with tempfile.TemporaryDirectory() as d:
            top=Path(d);root=top/'project';root.mkdir();backup=top/'backup'
            with upgrade.renderer(I.BASE,'1.5.7.1') as old:
                self.assertEqual(0,old.main(['install','--target',str(root),'--agents','all']))
                for role in ('investigator','reviewer'):
                    self.assertEqual(0,old.main(['shell-profile','--target',str(root),'--role',role,'--profile','disabled']))
                before={p.relative_to(root).as_posix():(p.read_bytes(),p.stat().st_mode) for p in root.rglob('*') if p.is_file()}
                self.assertEqual(0,I.main(['upgrade','--target',str(root),'--backup-dir',str(backup)]))
                cfg=I.state(root)[1]['config'];self.assertEqual({'investigator':'disabled','reviewer':'disabled'},cfg['shell_profiles'])
                self.assertEqual('inherited',I.shell_profile('reviewer-advanced.md',cfg)['effective']);self.assertEqual('inherited',I.shell_profile('documentarian.md',cfg)['effective'])
                self.assertEqual(0,I.main(['rollback','--target',str(root),'--backup-dir',str(backup)]))
                self.assertEqual(before,{p.relative_to(root).as_posix():(p.read_bytes(),p.stat().st_mode) for p in root.rglob('*') if p.is_file()})
    def test_mixed_guard_global_skill_scope(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();I.apply(root,I.plan(root,'install',CFG,None,None,False,['all']))
            raw,state=I.state(root);cfg={**state['config'],'shell_profiles':{'investigator':'read-only','reviewer':'disabled','reviewer-advanced':'inherited'},'shell_guard':{'roles':['investigator'],'project':str(root),'scripts':str(P.HERE),'identity':I.guard_identity(P.HERE),'run_id':'0'*32,'cli_sha256':'0'*64,'created_settings':True}}
            I.apply(root,I.plan(root,'install',cfg,raw,state))
            for actor,code in [('Investigator',2),('Reviewer',2),('Reviewer-Advanced',0),('Documentarian',0),('Task-Clerk',0),('Diagnostics',0),(None,2)]:
                e={'hook_event_name':'PreSkillShellCommand','agent_type':actor,'agent_id':'child','session_id':'session','cwd':str(root),'command':'echo synthetic'}
                p=subprocess.run(['/usr/bin/python3','-I',str(P.HERE/'readonly_policy.py'),'--project',str(root),'--profile','read-only'],input=json.dumps(e).encode(),capture_output=True,timeout=5)
                self.assertEqual(code,p.returncode,(actor,p.stderr))
            raw,state=I.state(root);cfg['shell_profiles']['task-clerk']='disabled'
            I.apply(root,I.plan(root,'install',cfg,raw,state))
            e={'hook_event_name':'PreSkillShellCommand','agent_type':'Task-Clerk','agent_id':'child','session_id':'session','cwd':str(root),'command':'echo synthetic'}
            p=subprocess.run(['/usr/bin/python3','-I',str(P.HERE/'readonly_policy.py'),'--project',str(root),'--profile','read-only'],input=json.dumps(e).encode(),capture_output=True,timeout=5)
            self.assertEqual(2,p.returncode)
            self.assertTrue(A.CANARIES < A.required_canaries(['reviewer','reviewer-advanced']))
            for role in ('reviewer','reviewer-advanced'):
                self.assertIn('security.'+role+'-guard-search',A.required_canaries([role]))
