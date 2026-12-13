"""Read-only shell policy, actual namespace and recorder integration."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import readonly_shell as S
import readonly_policy as P
import install as I
import recorder as R
import observability as O

CFG={'server':'codebase-memory-mcp','turns':None,'tools':list(I.MCP),'inherit_mcp':True,'legacy_inherit':True}

class GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.top=Path(self.tmp.name);self.root=self.top/'project';self.root.mkdir()
        I.apply(self.root,I.plan(self.root,'install',CFG,None,None,False,['all']))
        self.wrapper=['/usr/bin/python3','-I',str(S.HERE/'readonly_shell.py'),'--root','source']
    def event(self,argv=None,**kw):
        e={'hook_event_name':'PreToolUse','session_id':'session','agent_id':'child','agent_type':'Investigator','tool_use_id':'tool','tool_name':'Bash','cwd':str(self.root),'tool_input':{'command':shlex.join(self.wrapper+(argv or ['files']))}}
        e.update(kw);return e
    def test_profiles_and_inheritance(self):
        for requested,enabled in [('disabled',False),('read-only',False),('inherited',True)]:
            cfg={**CFG,'shell_profiles':{'investigator':requested}};policy=I.tool_policy('.claude/agents/investigator.md',cfg)
            self.assertNotIn('tools',policy);self.assertEqual(enabled,'Bash' not in policy['disallowedTools']);self.assertIn(P.NOTEBOOK,policy['disallowedTools']);self.assertNotIn('mcp__ide__*',policy['disallowedTools'])
        before=(self.root/I.STATE).read_bytes()
        self.assertEqual(0,I.main(['shell-profile','--target',str(self.root),'--role','investigator','--profile','inherited','--dry-run']))
        self.assertEqual(before,(self.root/I.STATE).read_bytes())
        self.assertEqual(0,I.main(['shell-profile','--target',str(self.root),'--role','investigator','--profile','inherited']))
        self.assertEqual('inherited',I.state(self.root)[1]['config']['shell_profiles']['investigator'])
        self.assertEqual(0,I.main(['check','--target',str(self.root)]))
    def test_policy_canonical_command_and_injection(self):
        e=self.event(['search','--literal','$(touch canary)'])
        self.assertEqual(('defer','validated_operation','shell.search'),P.decision(e,self.root,role='investigator'))
        for cmd in ('ls','rm -rf .','echo x > canary',shlex.join(self.wrapper+['files'])+'; touch canary',shlex.join(self.wrapper+['files'])+' &',shlex.join(self.wrapper+['files'])+' $(id)',shlex.join(self.wrapper+['files'])+' | cat',shlex.join(self.wrapper+['read','--path','../outside']),shlex.join(self.wrapper+['files','--root','source'])):
            with self.subTest(cmd=cmd):
                e=self.event(tool_input={'command':cmd});self.assertEqual('deny',P.decision(e,self.root,role='investigator')[0])
        for field,value in [('run_in_background',True),('dangerouslyDisableSandbox',True),('timeout',0),('unknown',True)]:
            e=self.event();e['tool_input'][field]=value;self.assertEqual('deny',P.decision(e,self.root,role='investigator')[0])
        self.assertEqual('deny',P.decision(self.event(agent_type='custom'),self.root,role='investigator')[0])
        self.assertEqual('deny',P.decision(self.event(cwd=str(self.top)),self.root,role='investigator')[0])
        self.assertEqual('defer',P.decision(self.event(agent_type='Engineer'),self.root)[0])
    def test_skill_and_ide_separate(self):
        for actor,profile,want in [('Investigator','read-only','deny'),('Investigator','inherited','defer'),('Engineer','read-only','defer'),('Task-Clerk','read-only','deny'),(None,'read-only','deny')]:
            with self.subTest(actor=actor):
                self.assertEqual(want,P.decision(self.event(hook_event_name='PreSkillShellCommand',agent_type=actor),self.root,profile)[0])
        self.assertEqual('deny',P.decision(self.event(tool_name=P.NOTEBOOK),self.root,'inherited',role='investigator')[0])
        self.assertEqual('defer',P.decision(self.event(tool_name=P.NOTEBOOK,agent_type='Diagnostics'),self.root)[0])
    def test_actual_namespace_exact_and_protected(self):
        outside=self.top/'outside';outside.write_text('secret marker')
        (self.root/'good.txt').write_text('intro\nneedle é\n');(self.root/'alias').symlink_to(outside);(self.root/'.env').write_text('needle secret marker')
        os.mkfifo(self.root/'fifo')
        result=S.launch(['--root','source','search','--literal','needle'],self.root)
        self.assertEqual([('good.txt',2,'needle é')],[(r['path'],r['line'],r['text']) for r in result['entries']]);self.assertTrue(result['partial']);self.assertNotIn('secret marker',json.dumps(result))
        r=S.launch(['--root','source','read','--path','good.txt','--start','2','--end','2'],self.root);self.assertEqual('complete',r['status']);self.assertIn('needle',json.dumps(r))
        for bad in ('alias','.env','fifo','../outside'):
            with self.subTest(bad=bad),self.assertRaises(ValueError):S.launch(['--root','source','read','--path',bad],self.root)
        self.assertEqual('secret marker',outside.read_text())
    def test_git_no_mutation_and_config_refusal(self):
        env={**S.ENV,'HOME':str(self.top)}
        def git(*args):return subprocess.run(['/usr/bin/git','-C',str(self.root),*args],env=env,check=True,capture_output=True).stdout
        git('init','-q');(self.root/'x').write_text('base\n');git('add','x');tree=git('write-tree').decode().strip();head=git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit-tree',tree,'-m','fixture').decode().strip();git('update-ref','HEAD',head);(self.root/'x').write_text('changed\n')
        index=(self.root/'.git/index').read_bytes();diff=S.launch(['--root','source','git-diff','--path','x'],self.root)
        self.assertIn('+changed',diff['text']);self.assertEqual(index,(self.root/'.git/index').read_bytes())
        git('config','core.fsmonitor',str(self.top/'canary'))
        with self.assertRaises(ValueError):S.launch(['--root','source','git-status'],self.root)
    def test_recorder_policy_metadata_and_off(self):
        with patch.dict(os.environ,{'XDG_STATE_HOME':str(self.top/'state')}):
            e=self.event(['search','--literal','private-query'])
            result=P.decision(e,self.root,role='investigator');P.record(e,self.root,'investigator','read-only',result)
            self.assertFalse(R.project_state(self.root).exists())
            with R.locked(self.root,create=True) as base:
                c=R.configure(self.root,base,argparse.Namespace(command='enable',mode='basic',agents=None,log_dir=None,quota_mib=None,file_mib=None,retention_days=None))
                a=O.capture_policy(c,R,e,'investigator','read-only',result,P.POLICY_VERSION);self.assertIsNotNone(a)
                O.capture_policy(c,R,e,'investigator','read-only',result,P.POLICY_VERSION)
                skill=self.event(hook_event_name='PreSkillShellCommand',tool_use_id='skill-command');b=O.capture_policy(c,R,skill,'investigator','read-only',('deny','skill_shell_not_authorised','skill.injection'),P.POLICY_VERSION)
                self.assertIsNone(b['tool_use_id']);self.assertEqual('skill-command',b['attributes']['skill_command_id'])
            with O.database(c,R,False) as db: rows=list(O.events(db))
            self.assertEqual(2,len(rows));self.assertNotIn('private-query',json.dumps(rows));self.assertEqual(0,sum(n['kind']=='operation' for n in O.graph(rows)['nodes']))
    def test_guard_group_transaction_and_preserve_unrelated(self):
        settings=self.root/'.claude/settings.json';original={'permissions':{'allow':['Read']},'hooks':{'PreSkillShellCommand':[{'matcher':'custom','hooks':[{'type':'command','command':'unrelated'}]}]}}
        settings.write_text(json.dumps(original))
        raw,state=I.state(self.root);g={**state['config'],'shell_guard':{'roles':['investigator'],'project':str(self.root),'scripts':str(S.HERE),'identity':I.guard_identity(S.HERE),'run_id':'0'*32,'cli_sha256':'0'*64,'created_settings':False}}
        I.apply(self.root,I.plan(self.root,'install',g,raw,state))
        self.assertIn('onFailure', (self.root/'.claude/agents/investigator.md').read_text())
        self.assertEqual('read-only',I.shell_profile('investigator.md',g)['effective'])
        now=json.loads(settings.read_text());self.assertEqual(original['permissions'],now['permissions']);self.assertEqual(2,len(now['hooks']['PreSkillShellCommand']))
        raw,state=I.state(self.root);I.apply(self.root,I.plan(self.root,'install',CFG,raw,state))
        self.assertEqual(original,json.loads(settings.read_text()))
    def test_exact_revision5_migration_and_rollback(self):
        import upgrade
        other=self.top/'old';other.mkdir();backup=self.top/'backup'
        with upgrade.renderer(I.BASE,'1.5.7-RC1-runtime-harness-revision5') as old:
            self.assertEqual(0,old.main(['install','--target',str(other),'--agents','all']))
            previous={p.relative_to(other).as_posix():p.read_bytes() for p in other.rglob('*') if p.is_file()}
            self.assertEqual(0,I.main(['upgrade','--target',str(other),'--backup-dir',str(backup)]))
            self.assertEqual(I.RELEASE_ID,I.state(other)[1]['release_id'])
            self.assertEqual(2,old.main(['check','--target',str(other)]))
            self.assertEqual(0,I.main(['rollback','--target',str(other),'--backup-dir',str(backup)]))
            self.assertEqual(previous,{p.relative_to(other).as_posix():p.read_bytes() for p in other.rglob('*') if p.is_file()})

    def test_unqualified_activation_refuses(self):
        before=(self.root/I.STATE).read_bytes()
        rc=I.main(['shell-profile','--target',str(self.root),'--role','investigator','--profile','read-only','--activate','--canary-run',str(self.top/'fake'),'--ack-skill-hook','--ack-runtime-equivalence'])
        self.assertEqual(2,rc);self.assertEqual(before,(self.root/I.STATE).read_bytes())

if __name__=='__main__':unittest.main()
