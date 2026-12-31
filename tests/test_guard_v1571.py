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

import no_taskmaster  # noqa: F401

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import install as I
from ns_probe import namespace_available
import observability as O
import readonly_policy as P
import readonly_shell as S
import recorder as R

NAMESPACE=namespace_available()
NEEDS_NAMESPACE=unittest.skipUnless(NAMESPACE,'Linux user namespaces unavailable; read-only shell launch not verified')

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
    def set_release_id(self,value):
        path=self.root/I.STATE;obj=json.loads(path.read_bytes());obj['release_id']=value
        path.write_bytes(json.dumps(obj).encode())   # in place, so the owner-only mode the wrapper requires is kept
    def test_launch_admits_the_installers_release_identity_and_policy_version_is_separate(self):
        search=['--root','source','search','--literal','needle']
        # Whatever the installer says is the release is what the wrapper admits; nothing in the wrapper names a release.
        with patch.object(I,'RELEASE_ID','9.9-probe'):
            self.assertNotEqual(I.RELEASE_ID,json.loads((self.root/I.STATE).read_bytes())['release_id'])
            with self.assertRaisesRegex(ValueError,'owning harness manifest required'):S.launch(search,self.root)
        # The read-only shell policy version is not a release identity: a manifest carrying it is not admitted.
        if P.POLICY_VERSION!=I.RELEASE_ID:
            self.set_release_id(P.POLICY_VERSION)
            with self.assertRaisesRegex(ValueError,'owning harness manifest required'):S.launch(search,self.root)
    @NEEDS_NAMESPACE
    def test_launch_runs_when_the_manifest_carries_the_installers_release_identity(self):
        (self.root/'good.txt').write_text('needle\n')
        with patch.object(I,'RELEASE_ID','9.9-probe'):
            self.set_release_id('9.9-probe')
            result=S.launch(['--root','source','search','--literal','needle'],self.root)
        self.assertEqual([('good.txt',1,'needle')],[(r['path'],r['line'],r['text']) for r in result['entries']])
    @NEEDS_NAMESPACE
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
    @NEEDS_NAMESPACE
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
        raw,state=I.state(self.root);g={**state['config'],'shell_profiles':{'investigator':'read-only'},'shell_guard':{'roles':['investigator'],'project':str(self.root),'scripts':str(S.HERE),'identity':I.guard_identity(S.HERE),'run_id':'0'*32,'cli_sha256':'0'*64,'created_settings':False}}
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

    def bind_guard(self):
        raw,state=I.state(self.root)
        config={**state['config'],'shell_profiles':{'investigator':'read-only'},'shell_guard':{'roles':['investigator'],'project':str(self.root),'scripts':str(S.HERE),'identity':I.guard_identity(S.HERE),'run_id':'0'*32,'cli_sha256':'0'*64,'created_settings':True}}
        I.apply(self.root,I.plan(self.root,'install',config,raw,state))
        return config

    def test_native_hook_checks_binding_and_logger_failure(self):
        self.bind_guard()
        cmd=['/usr/bin/python3','-I',str(P.HERE/'readonly_policy.py'),'--project',str(self.root),'--role','investigator','--profile','read-only']
        def invoke(event):return subprocess.run(cmd,input=json.dumps(event).encode(),capture_output=True,timeout=4).returncode
        caches={x.relative_to(S.HERE):x.read_bytes() for x in S.HERE.rglob("*.pyc")}
        self.assertEqual(0,invoke(self.event()))
        self.assertEqual(caches,{x.relative_to(S.HERE):x.read_bytes() for x in S.HERE.rglob("*.pyc")})
        self.assertEqual(2,invoke(self.event(tool_input={'command':'touch canary'})))
        self.assertFalse((self.root/'canary').exists())
        import io
        from types import SimpleNamespace
        with patch.object(sys,'argv',cmd[2:]),patch.object(sys,'stdin',SimpleNamespace(buffer=io.BytesIO(json.dumps(self.event()).encode()))),patch.object(P,'record',side_effect=OSError('optional logger unavailable')):
            self.assertEqual(0,P.main())
        agent=self.root/'.claude/agents/investigator.md';before=agent.read_bytes();agent.write_bytes(before+b'\nmodified\n')
        self.assertEqual(2,invoke(self.event()));agent.write_bytes(before)
        settings=self.root/'.claude/settings.json';settings.write_text('{}')
        self.assertEqual(2,invoke(self.event()))

    def test_guard_status_and_legacy_export(self):
        import capabilities as C
        import observability_otlp as otlp
        self.bind_guard()
        with patch('shutil.which',return_value=None):status=C.status(self.root)
        self.assertIn('cli-unavailable',status['shell_guard']['reasons']);self.assertFalse(status['shell_guard']['live_readiness'])
        with patch.dict(os.environ,{'XDG_STATE_HOME':str(self.top/'state')}):
            event=self.event(['search','--literal','sensitive-query'])
            result=P.decision(event,self.root,role='investigator')
            with R.locked(self.root,create=True) as base:
                c=R.configure(self.root,base,argparse.Namespace(command='enable',mode='basic',agents=None,log_dir=None,quota_mib=None,file_mib=None,retention_days=None))
                for version in ('1.5.7.1-RC1','1.5.7.1',P.POLICY_VERSION):
                    ev=O.capture_policy(c,R,event,'investigator','read-only',result,version)
                    self.assertIsNotNone(ev)
                    exported=json.dumps(otlp.log_record(ev,'0123456789abcdef'*4,{}))
                    self.assertIn(version,exported);self.assertNotIn('sensitive-query',exported)
            with R.locked(self.root,create=False):P.record(event,self.root,'investigator','read-only',result)
            with O.database(c,R,False) as db:self.assertEqual(3,len(list(O.events(db))))

    def test_parser_bounds_and_literal_roundtrip(self):
        for literal in ('hello world',"l'été",'$(id)','--needle','a*b','a; b'):
            args=self.wrapper+['search','--literal='+literal]
            self.assertEqual(literal,P.command_args(shlex.join(args),S.HERE/'readonly_shell.py')['literal'])
        for args in (['search','--literal='],['search','--literal='+'a'*1025],['files','--glob','../*'],['files','--glob','/etc/*'],['files','--glob','a'*257]):
            with self.subTest(args=args):self.assertEqual('deny',P.decision(self.event(args),self.root,role='investigator')[0])

    @NEEDS_NAMESPACE
    def test_contained_worktree_staged_history_and_escape(self):
        env={**S.ENV,'HOME':str(self.top)}
        repo=self.root/'repo';repo.mkdir()
        def git(*args):return subprocess.run(['/usr/bin/git','-C',str(repo),*args],env=env,check=True,capture_output=True).stdout
        git('init','-q');(repo/'x').write_text('base\n');git('add','x');tree=git('write-tree').decode().strip();head=git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit-tree',tree,'-m','fixture').decode().strip();git('update-ref','HEAD',head)
        work=self.root/'linked';git('worktree','add','--detach',str(work),head)
        (work/'x').write_text('staged\n');subprocess.run(['/usr/bin/git','-C',str(work),'add','x'],env=env,check=True,capture_output=True)
        (work/'x').write_text('dirty\n');(work/'untracked').write_text('untracked\n')
        def run(op,*opts):return S.launch(['--root','source',op,'--repo','linked',*opts],self.root)['text']
        self.assertIn('+staged',run('git-diff','--staged'));self.assertIn('+dirty',run('git-diff'))
        self.assertIn('?? untracked',run('git-status'));self.assertIn(head,run('git-log'));self.assertIn('fixture',run('git-show','--object',head))
        index=repo/'.git/worktrees/linked/index';before=index.read_bytes();run('git-status');self.assertEqual(before,index.read_bytes())
        marker=work/'.git';orig=marker.read_text();marker.write_text('gitdir: '+str(self.top/'external')+'\n')
        with self.assertRaises(ValueError):run('git-status')
        marker.write_text(orig)
        backlink=repo/'.git/worktrees/linked/gitdir';backlink.write_text(str(repo/'.git')+'\n')
        with self.assertRaises(ValueError):run('git-status')

    def test_exact_rc1_upgrade_rollback_preserves_inherited_profile(self):
        import upgrade
        other=self.top/'rc1';other.mkdir();backup=self.top/'rc1-backup'
        with upgrade.renderer(I.BASE,'1.5.7.1-RC1') as old:
            self.assertEqual(0,old.main(['install','--target',str(other),'--agents','all']))
            self.assertEqual(0,old.main(['shell-profile','--target',str(other),'--role','investigator','--profile','inherited']))
            before={p.relative_to(other).as_posix():(p.read_bytes(),p.stat().st_mode) for p in other.rglob('*') if p.is_file()}
            self.assertEqual(0,I.main(['upgrade','--target',str(other),'--backup-dir',str(backup)]))
            self.assertEqual(I.RELEASE_ID,I.state(other)[1]['release_id']);self.assertEqual('inherited',I.state(other)[1]['config']['shell_profiles']['investigator'])
            self.assertEqual(2,old.main(['check','--target',str(other)]))
            self.assertEqual(0,I.main(['rollback','--target',str(other),'--backup-dir',str(backup)]))
            self.assertEqual(before,{p.relative_to(other).as_posix():(p.read_bytes(),p.stat().st_mode) for p in other.rglob('*') if p.is_file()})

    def test_unqualified_activation_refuses(self):
        before=(self.root/I.STATE).read_bytes()
        rc=I.main(['shell-profile','--target',str(self.root),'--role','investigator','--profile','read-only','--activate','--canary-run',str(self.top/'fake'),'--ack-skill-hook','--ack-runtime-equivalence'])
        self.assertEqual(2,rc);self.assertEqual(before,(self.root/I.STATE).read_bytes())

if __name__=='__main__':unittest.main()
