"""Regression coverage for the v1.5.7.2 capability audit corrections."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import no_taskmaster  # noqa: F401

BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE/'scripts'),str(BASE/'evals'),str(BASE/'evals/harness')]
from broker import Broker, project_hook
import capabilities as C
from cases import INHERITED_SEARCH
import install as I
import readonly_policy as P
import upgrade

CFG={'server':'codebase-memory-mcp','turns':None,'tools':list(I.MCP),'inherit_mcp':True,'legacy_inherit':True}

class CapabilityReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.top=Path(self.temp.name).resolve();self.root=self.top/'project';self.root.mkdir()
    def install(self,cfg=CFG,roles=None):
        raw,owned=I.state(self.root)
        I.apply(self.root,I.plan(self.root,'install',cfg,raw,owned,False,roles or ['all']))
    def binding(self,cfg,role):
        return {**cfg,'shell_guard':{'roles':[role],'project':str(self.root),'scripts':str(P.HERE),'identity':I.guard_identity(P.HERE),'run_id':'0'*32,'cli_sha256':'0'*64,'created_settings':True}}
    def skill(self,actor,profile='read-only'):
        e={'hook_event_name':'PreSkillShellCommand','agent_type':actor,'agent_id':'child','session_id':'session','cwd':str(self.root),'tool_name':'Bash','tool_input':{'command':'echo synthetic'}}
        return subprocess.run(['/usr/bin/python3','-I',str(P.HERE/'readonly_policy.py'),'--project',str(self.root),'--profile',profile],input=json.dumps(e).encode(),capture_output=True,timeout=5)
    def test_actual_rendered_role_bodies_and_frontmatter_agree(self):
        for role in I.SHELL_ROLES:
            for requested in ('disabled','inherited','read-only'):
                if role in ('documentarian','task-clerk') and requested=='read-only':continue
                for explicit in (False,True):
                    cfg={**CFG,'legacy_inherit':not explicit,'shell_profiles':{role:requested}}
                    variants=[cfg]
                    if requested=='read-only':variants.append(self.binding(cfg,role))
                    for c in variants:
                        with self.subTest(role=role,requested=requested,explicit=explicit,active='shell_guard' in c):
                            profile=I.shell_profile(role+'.md',c);eff=profile['effective']
                            text=I.render(c)['.claude/agents/'+role+'.md'].decode();front,body=text.split('---',2)[1:]
                            self.assertNotIn('@SHELL_',text)
                            policy=I.tool_policy(role+'.md',c)
                            for key in ('tools','disallowedTools'):
                                if key in policy:self.assertIn(key+': '+', '.join(policy[key]),front)
                            self.assertEqual(eff!='disabled','Bash' in policy['tools'] if explicit else 'Bash' not in policy['disallowedTools'])
                            if eff=='inherited':
                                self.assertIn('bounded inherited Bash',body);self.assertNotIn('no Bash or Git execution',body);self.assertNotIn('no Bash, command execution',body)
                                self.assertIn('no confinement guarantee',body)
                            elif eff=='read-only':self.assertIn('Guarded shell: use exactly',body);self.assertIn('hooks:',front)
                            else:self.assertIn('Shell unavailable by profile',body);self.assertNotIn('Guarded shell: use exactly',body)
                            if role.startswith('reviewer'):self.assertIn('Do not execute tests.',body)
                            if role=='documentarian':self.assertIn('only approved prose outputs may change' if eff=='inherited' else 'request parent-run deterministic checks',body)
    def test_markers_fail_closed_instead_of_silent_rewrite(self):
        profile=I.shell_profile('reviewer.md',CFG)
        for bad in ('no markers','@SHELL_AUTHORITY@','@SHELL_AUTHORITY@ @SHELL_FALLBACK@ @SHELL_FALLBACK@','@SHELL_AUTHORITY@ @SHELL_FALLBACK@ @SHELL_DOC_CHECKS@'):
            with self.assertRaises(ValueError):I.render_shell_authority('reviewer.md',bad,profile,CFG)
        with self.assertRaises(ValueError):I.render_shell_authority('diagnostics.md','@SHELL_FALLBACK@',profile,CFG)
    def test_static_policy_matches_explicit_ide_exclusion(self):
        cfg={**CFG,'legacy_inherit':False,'mcp_servers':['ide','claude-vscode'],'task_tools':['mcp__tasks__get_issue']}
        self.install(cfg)
        for row in C.status(self.root)['agents']:
            role=row['definition'];pol=row['declared_policy']
            self.assertIn('tools',pol);self.assertEqual('explicit',row['skill_request']);self.assertNotEqual('host-inherited',row['mcp_selection']['mode'])
            self.assertEqual(role in ('investigator','reviewer','reviewer-advanced','documentarian','task-clerk','coordinator','create-plan','build-plan'),P.NOTEBOOK in pol.get('disallowedTools',[]))
            self.assertNotIn('mcp__ide__*',pol.get('disallowedTools',[]))
    def test_reviewer_only_guard_stable_across_investigator_profiles(self):
        cfg=self.binding({**CFG,'shell_profiles':{'reviewer':'read-only'}},'reviewer')
        self.install(cfg)
        old=(self.root/I.GUARD_SETTINGS).read_bytes()
        self.assertEqual(0,self.skill('Investigator').returncode);self.assertEqual(2,self.skill('Reviewer').returncode)
        cfg={**cfg,'shell_profiles':{'reviewer':'read-only','investigator':'disabled'}};self.install(cfg)
        self.assertEqual(old,(self.root/I.GUARD_SETTINGS).read_bytes())
        self.assertEqual(2,self.skill('Investigator').returncode);self.assertEqual(0,self.skill('Diagnostics').returncode)
        # An actual absent or altered managed definition cannot be treated as a verified inherited actor.
        agent=self.root/I.DIAGNOSTICS;original=agent.read_bytes();agent.write_bytes(original+b'\nmodified\n')
        self.assertEqual(2,self.skill('Diagnostics').returncode);agent.unlink()
        self.assertEqual(2,self.skill('Diagnostics').returncode);agent.write_bytes(original)
        self.assertEqual(0,self.skill('Diagnostics').returncode)
        # A competing copy must be detected even on an unchanged guard plan.
        settings=self.root/I.GUARD_SETTINGS;obj=json.loads(old);group=I.guard_group(cfg)
        conflict=json.loads(json.dumps(group));conflict['hooks'][0]['timeout']=1
        obj['hooks']['PreSkillShellCommand'].append(conflict);settings.write_text(json.dumps(obj))
        self.assertEqual(2,self.skill('Diagnostics').returncode)
        with self.assertRaises(ValueError):I.guard_settings_change(self.root,cfg,cfg)
    def test_exact_v1572_upgrade_rollback_with_explicit_profiles(self):
        with upgrade.renderer(I.BASE,'1.5.7.2') as old:
            self.assertEqual(0,old.main(['install','--target',str(self.root),'--agents','all']))
            self.assertEqual(0,old.main(['shell-profile','--target',str(self.root),'--role','reviewer','--profile','disabled']))
            snapshot=lambda:{p.relative_to(self.root).as_posix():(p.read_bytes(),p.stat().st_mode) for p in self.root.rglob('*') if p.is_file()}
            before=snapshot();backup=self.top/'backup'
            self.assertEqual(0,I.main(['upgrade','--target',str(self.root),'--backup-dir',str(backup),'--dry-run']));self.assertEqual(before,snapshot())
            self.assertEqual(0,I.main(['upgrade','--target',str(self.root),'--backup-dir',str(backup)]));self.assertEqual('disabled',I.state(self.root)[1]['config']['shell_profiles']['reviewer'])
            self.assertEqual(2,old.main(['check','--target',str(self.root)]))
            self.assertEqual(0,I.main(['rollback','--target',str(self.root),'--backup-dir',str(backup)]));self.assertEqual(before,snapshot())
    def test_probe_only_accepts_exact_typed_execution_options(self):
        # Pathname Unix sockets are limited to 108 bytes, so do not place the socket under a long TMPDIR.
        sock=Path(tempfile.mkdtemp(prefix='tm-sock-',dir='/tmp'));self.addCleanup(shutil.rmtree,sock,True)
        with Broker(sock/'broker.sock') as b:
            for options,expected in (({},True),({'timeout':1,'run_in_background':False,'dangerouslyDisableSandbox':False},True),({'timeout':True},False),({'timeout':-1},False),({'timeout':120001},False),({'run_in_background':0},False),({'dangerouslyDisableSandbox':None},False),({'description':[]},False),({'cwd':'/elsewhere'},False),({'unknown':True},False)):
                with self.subTest(options=options):
                    event={'hook_event_name':'PreToolUse','session_id':'s','agent_id':'a','agent_type':'Reviewer','tool_use_id':'t','tool_name':'Bash','tool_input':{'command':INHERITED_SEARCH,**options}}
                    b.observe_hook(project_hook(event),event)
                    self.assertEqual(expected,b.hooks[-1]['inherited_search_probe'])
