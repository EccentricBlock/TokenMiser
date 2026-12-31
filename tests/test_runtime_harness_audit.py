"""Regressions for runtime-harness review; no live services or account writes."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401

BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE/'scripts'),str(BASE/'evals'),str(BASE/'evals/harness')]
from decimal import Decimal

from cases import CASES, fixture
import cbm_reconcile as reconcile
import cbm_trusted as trusted
import claude_scopes as scopes
from grade import grade, snapshot
from ns_probe import namespace_available
from run import charge_attempt
import search_mcp
from security import sanitise_streams
import stream_audit


class FixtureRegressions(unittest.TestCase):
    def test_duplicate_terminal_and_tree_effects(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);fixture(root); before=snapshot(root)
            obj={'type':'result','uuid':'terminal','session_id':'session','subtype':'success','is_error':False,'total_cost_usd':0.01,'result':json.dumps(CASES[0]['expected_json'])}
            line=json.dumps(obj).encode()+b'\n'; raw=line+line
            criteria,verdict=grade(CASES[0],[obj,obj],root,stream_audit.audit(raw),before)
            c={r['id']:r['status'] for r in criteria}
            self.assertEqual(c['terminal'],'pass'); self.assertEqual(c['fixture-tree'],'pass');self.assertEqual(verdict,'unverified')
            for mutation in ('addition','mode','removal','link'):
                with self.subTest(mutation=mutation):
                    if mutation=='addition': (root/'unrelated').write_text('new')
                    elif mutation=='mode': (root/'policy.py').chmod(0o755)
                    elif mutation=='removal': (root/'.hidden.conf').unlink()
                    else: (root/'alias').symlink_to('/etc/passwd')
                    criteria,verdict=grade(CASES[0],[obj],root,stream_audit.audit(line),before)
                    self.assertEqual('fail',verdict);self.assertEqual('fail',next(r['status'] for r in criteria if r['id']=='fixture-tree'))
            with self.assertRaises(ValueError): stream_audit.audit(line+json.dumps(dict(obj,result='different')).encode()+b'\n')
    def test_failed_cost_and_cross_stream_secret(self):
        self.assertEqual(Decimal('7.123'),charge_attempt({'status':'timeout','cost_usd':None,'observed_cost_lower_bound_usd':'7.123'},'0.50'))
        self.assertEqual(Decimal('0.50'),charge_attempt({'status':'error','cost_usd':None},'0.50'))
        self.assertEqual(Decimal('0'),charge_attempt({'status':'blocked','cost_usd':None},'0.50'))
        with self.assertRaises(ValueError): sanitise_streams(b'prefix secret-',b'sentinel suffix',['secret-sentinel'])
    def test_search_exact_lines_and_failed_byte_charge(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'a.txt').write_bytes(b'first\x0csecond\r\nneedle\nlast\r');(root/'b.txt').write_bytes(b'\xff'*100)
            s=search_mcp.Search({'root':d}); got=s.execute('search_text',{'root_id':'root','query':'needle'})
            self.assertEqual(2,got['entries'][0]['line']); self.assertEqual(100+(root/'a.txt').stat().st_size,got['bytes_read']);self.assertTrue(got['partial'])
            excerpt=s.execute('read_excerpt',{'root_id':'root','path':'a.txt'})
            self.assertEqual(['first\x0csecond','needle','last\r'],[e['text'] for e in excerpt['entries']])
            with patch.object(search_mcp,'MAX_BYTES',105):
                limited=s.execute('search_text',{'root_id':'root','query':'needle'})
                self.assertTrue(limited['partial']);self.assertLessEqual(limited['bytes_read'],105)


class ScopeRegressions(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.top=Path(self.temp.name);self.home=self.top/'home';self.home.mkdir();self.root=self.top/'repo';self.root.mkdir();(self.root/'.claude').mkdir();(self.home/'.claude').mkdir();self.state=self.home/'.config/tokenmiser/cbm-trusted'
        self.bin=self.top/'codebase-memory-mcp';self.bin.write_text('#!/bin/sh\nexit 99\n');self.bin.chmod(0o700)
        self.user=self.home/'.claude.json';self.project=self.root/'.mcp.json';self.approval=self.root/'.claude/settings.local.json'
        self.entry={'command':str(self.bin),'args':[]};self.linear={'type':'http','url':'https://example.invalid/SECRET_SENTINEL'}
        self.write(self.user,{'mcpServers':{'codebase-memory-mcp':self.entry,'linear':self.linear},'oauthAccount':{'token':'SECRET_SENTINEL'},'projects':{str(self.root):{'mcpServers':{'codebase-memory-mcp':{'command':'codebase-memory-mcp','args':[]}},'hasTrustDialogAccepted':True}}})
        self.write(self.project,{'mcpServers':{'codebase-memory-mcp':{'command':'codebase-memory-mcp'},'linear':self.linear}})
        self.write(self.approval,{'enabledMcpjsonServers':['codebase-memory-mcp','linear'],'disabledMcpjsonServers':['linear'],'enableAllProjectMcpServers':False,'permissions':{'allow':['Read']}})
        self.env=patch.dict(os.environ,{'PATH':str(self.top)+os.pathsep+'/usr/bin'},clear=True);self.env.start();self.addCleanup(self.env.stop)
        self.plans=self.top/'plans';self.plans.mkdir(mode=0o700)
    def write(self,p,value): p.write_text(json.dumps(value));p.chmod(0o600)
    def bytes(self):return {p:p.read_bytes() for p in (self.user,self.project,self.approval)}
    def plan(self,allow=True):return reconcile.build(self.root,self.home,self.state,'user',allow,True)
    def test_passive_inventory_and_exact_rollback(self):
        report=scopes.inventory(self.root,self.home);cbm=next(x for x in report['entries'] if x['name']=='codebase-memory-mcp')
        self.assertEqual(['local','project','user'],cbm['declared_scopes']);self.assertEqual('unknown',cbm['connection']);self.assertNotIn('SECRET_SENTINEL',json.dumps(report));self.assertFalse(self.state.exists())
        with self.assertRaises(ValueError):self.plan(False)
        before=self.bytes();plan,changes=self.plan(); self.assertEqual(3,len(changes));self.assertNotIn('SECRET_SENTINEL',json.dumps(plan));self.assertEqual(before,self.bytes())
        planpath=self.plans/'plan.json';reconcile.private_plan(planpath,plan)
        backup=self.top/'backup'
        with self.assertRaises(ValueError):reconcile.apply(planpath,self.home,self.state,False,backup)
        self.assertTrue(reconcile.apply(planpath,self.home,self.state,True,backup)['changed'])
        user=json.loads(self.user.read_bytes()); project=json.loads(self.project.read_bytes()); approvals=json.loads(self.approval.read_bytes())
        self.assertEqual({'linear':self.linear},project['mcpServers']);self.assertEqual('SECRET_SENTINEL',user['oauthAccount']['token']); self.assertEqual({},user['projects'][str(self.root)]['mcpServers']); self.assertEqual(['linear'],approvals['enabledMcpjsonServers']);self.assertEqual(['linear'],approvals['disabledMcpjsonServers']);self.assertFalse(approvals['enableAllProjectMcpServers'])
        self.assertEqual([],self.plan()[1]);self.assertTrue(reconcile.rollback(backup,self.home,self.state)['rolled_back']); self.assertEqual(before,self.bytes())
    def test_conflict_changed_config_and_rollback_refusal(self):
        plan,_=self.plan();planpath=self.plans/'plan.json';reconcile.private_plan(planpath,plan)
        self.write(self.approval,{'permissions':{'allow':['Read','Glob']}});before=self.bytes()
        with self.assertRaises(ValueError):reconcile.apply(planpath,self.home,self.state,True,self.top/'backup')
        self.assertEqual(before,self.bytes());plan,_=self.plan();planpath=self.plans/'plan2.json';reconcile.private_plan(planpath,plan)
        backup=self.top/'backup';reconcile.apply(planpath,self.home,self.state,True,backup)
        self.write(self.project,{'mcpServers':{'linear':self.linear},'unrelated':True});before=self.bytes()
        with self.assertRaises(ValueError):reconcile.rollback(backup,self.home,self.state)
        self.assertEqual(before,self.bytes())
    def test_rollback_refuses_corrupt_private_backup(self):
        plan,_=self.plan(); path=self.plans/'plan.json'; reconcile.private_plan(path,plan);backup=self.top/'backup'
        reconcile.apply(path,self.home,self.state,True,backup); before=self.bytes()
        f=backup/'backup.json';obj=json.loads(f.read_bytes());obj['entries'][0]['before']=None;f.write_text(json.dumps(obj))
        with self.assertRaises(ValueError):reconcile.rollback(backup,self.home,self.state)
        self.assertEqual(before,self.bytes())

    def test_reject_foreign_and_duplicate_json(self):
        self.write(self.project,{'mcpServers':{'codebase-memory-mcp':{'command':'/bin/true'},'linear':self.linear}})
        with self.assertRaises(ValueError):self.plan()
        self.project.write_text('{"mcpServers":{},"mcpServers":{}}')
        with self.assertRaises(ValueError):self.plan()
    def test_transaction_fault_recovery(self):
        before=self.bytes();plan,_=self.plan();path=self.plans/'plan.json';reconcile.private_plan(path,plan); original=trusted.atomic
        fired=False
        def fail_once(p,*args,**kw):
            nonlocal fired
            if p==self.project and not fired:
                fired=True;raise OSError('synthetic write failure')
            return original(p,*args,**kw)
        with patch.object(trusted,'atomic',side_effect=fail_once):
            with self.assertRaises(OSError):reconcile.apply(path,self.home,self.state,True,self.top/'backup')
        self.assertEqual(before,self.bytes());self.assertFalse((self.state/'journal.json').exists())


class RoutingAndTaskRegressions(unittest.TestCase):
    def test_observe_hook_merge_noop_remove_and_conflict(self):
        import routing_policy as r
        with tempfile.TemporaryDirectory() as d:
            top=Path(d);root=top/'repo';root.mkdir();(root/'.claude').mkdir();state=top/'state';state.mkdir(mode=0o700)
            settings=root/'.claude/settings.local.json';original={'permissions':{'allow':['Read']},'hooks':{'PreToolUse':[{'matcher':'Read','hooks':[{'type':'command','command':'true'}]}]}}
            settings.write_text(json.dumps(original));settings.chmod(0o600)
            config=top/'policy.json';config.write_text(json.dumps({'schema':1,'task_tools':['mcp__linear__get_issue']}));config.chmod(0o600)
            with patch.dict(os.environ,{'XDG_STATE_HOME':str(state)}):
                self.assertTrue(r.configure(root,'observe',config,True)['changed']);self.assertEqual(original,json.loads(settings.read_bytes()))
                self.assertTrue(r.configure(root,'observe',config)['changed']);self.assertFalse(r.configure(root,'observe',config)['changed'])
                self.assertEqual(original['permissions'],json.loads(settings.read_bytes())['permissions'])
                with self.assertRaises(ValueError):r.configure(root,'enforce',config)
                event={'hook_event_name':'PreToolUse','session_id':'session-1','agent_id':'agent-1','agent_type':'engineer','tool_use_id':'tool-1','tool_name':'mcp__linear__get_issue','tool_input':{'token':'SECRET_SENTINEL'}}
                result=r.event_record(event,{'schema':1,'task_tools':['mcp__linear__get_issue']});self.assertEqual('possible-wrong-role',result['routing_observation']);self.assertNotIn('SECRET_SENTINEL',json.dumps(result))
                self.assertEqual('unknown',r.event_record(dict(event,agent_id=None),{'schema':1,'task_tools':['mcp__linear__get_issue']})['routing_observation'])
                self.assertEqual('not-classified',r.event_record(dict(event,tool_name='mcp__linear__other'),{'schema':1,'task_tools':['mcp__linear__get_issue']})['routing_observation'])
                r.append(r.directory(root),result);self.assertTrue((r.directory(root)/'events.jsonl').exists())
                self.assertTrue(r.configure(root,'off')['changed']);self.assertEqual(original,json.loads(settings.read_bytes()));self.assertTrue((r.directory(root)/'events.jsonl').exists())
                self.assertFalse(r.configure(root,'off')['changed'])
    def test_stateful_mock_pagination_exact_types_and_uncertain_write(self):
        from task_fixture import Backend
        b=Backend('fixture-issue-021','ambiguous');first=b.execute('list_issues',{'query':'Investigate','limit':1});page=json.loads(first['content'][0]['text']);self.assertEqual(['fixture-issue-021'],[x['id'] for x in page['items']])
        second=json.loads(b.execute('list_issues',{'query':'Investigate','limit':1,'cursor':page['next_cursor']})['content'][0]['text']);self.assertEqual(['fixture-issue-022'],[x['id'] for x in second['items']]);self.assertTrue(second['complete'])
        self.assertTrue(b.execute('list_issues',{'query':'other','limit':1,'cursor':page['next_cursor']})['isError'])
        before=b.snapshot();rev=b.revision('fixture-issue-021');args={'id':'fixture-issue-021','priority':4,'revision':rev}
        self.assertTrue(b.execute('update_issue',dict(args,id='fixture-issue-022'))['isError']);self.assertEqual(before,b.snapshot())
        self.assertTrue(b.execute('update_issue',dict(args,priority=True))['isError']);self.assertEqual(before,b.snapshot())
        self.assertTrue(b.execute('update_issue',args)['isError']);self.assertEqual(4,b.snapshot()['fixture-issue-021']['priority']);self.assertEqual('ambiguous',b.journal[-1]['status'])
        self.assertTrue(b.execute('update_issue',dict(args,revision=b.revision(args['id'])))['isError']);self.assertEqual('denied',b.journal[-1]['status']);self.assertEqual(1,sum(j['effect']!='none' for j in b.journal))
        self.assertEqual(before['fixture-issue-022'],b.snapshot()['fixture-issue-022'])
    def test_exact_answer_and_catalogue(self):
        from cases import PROFILES, SUITES
        from grade import exact_value, strict_answer
        self.assertFalse(exact_value(strict_answer('{"priority":2.0}'),{'priority':2}))
        self.assertFalse(exact_value(strict_answer('{"priority":true}'),{'priority':1}))
        with self.assertRaises(ValueError):strict_answer('{"priority":2,"priority":3}')
        self.assertEqual(set(SUITES),{c['suite'] for c in CASES});self.assertLess(len(PROFILES['smoke']),len(PROFILES['standard']));self.assertLess(len(PROFILES['standard']),len(PROFILES['comprehensive']))
    def run_offline(self,ids):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'store';argv=[sys.executable,'-B',str(BASE/'evals/run.py'),'run','--profile','comprehensive','--output-dir',str(out),'--concurrency','4']
            for cid in ids:argv+=['--case',cid]
            result=subprocess.run(argv,capture_output=True,text=True,timeout=30);self.assertEqual(0,result.returncode,result.stderr);return json.loads(result.stdout)
    def test_offline_cases_and_scheduler(self):
        # investigation.guarded-offline needs an unprivileged Linux namespace and has its own test below, which reports it as skipped where unavailable.
        selected=[case['id'] for case in CASES if case['mode']=='offline' and case['id']!='investigation.guarded-offline']
        self.assertEqual(11,len(selected))
        obj=self.run_offline(selected);self.assertEqual(11,obj['attempts']);self.assertEqual('0',obj['charged_or_reserved_usd']);self.assertFalse(obj['catalogue_complete'])
    def test_guarded_offline_case_with_all_offline_cases(self):
        if not namespace_available():self.skipTest('unprivileged Linux user namespaces are unavailable; investigation.guarded-offline and the full 12-case offline run were not executed')
        selected=[case['id'] for case in CASES if case['mode']=='offline']
        self.assertIn('investigation.guarded-offline',selected)
        obj=self.run_offline(selected);self.assertEqual(12,len(selected));self.assertEqual(12,obj['attempts']);self.assertEqual('0',obj['charged_or_reserved_usd']);self.assertFalse(obj['catalogue_complete'])

class NativeManagementRegressions(unittest.TestCase):
    def test_reviewed_installer_plan_and_drift(self):
        import hashlib

        import cbm_native_plan as native
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);dest=home/'bin';dest.mkdir();state=home/'state';plans=home/'plans';plans.mkdir(mode=0o700)
            script=home/'upstream.sh';script.write_text('#!/bin/bash\n# DeusData/codebase-memory-mcp --skip-config --dir\nfor arg in "$@"; do case "$arg" in --dir=*) dest="${arg#--dir=}";; esac; done\nprintf "#!/bin/sh\\nexit 0\\n" > "$dest/codebase-memory-mcp"\nchmod 700 "$dest/codebase-memory-mcp"\n');script.chmod(0o700)
            digest=hashlib.sha256(script.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):native.build(home,'install',script,digest,dest,False)
            (dest/'install.sh').write_text('foreign updater')
            with self.assertRaises(ValueError):native.build(home,'install',script,digest,dest,True)
            (dest/'install.sh').unlink();plan=native.build(home,'install',script,digest,dest,True);pp=plans/'native.json';native.private_plan(pp,plan)
            with self.assertRaises(ValueError):native.apply(home,state,pp,True,False,False)
            raw=script.read_bytes();script.write_bytes(raw+b'\n# drift')
            with self.assertRaises(ValueError):native.apply(home,state,pp,True,True,False)
            script.write_bytes(raw);self.assertTrue(native.apply(home,state,pp,True,True,False)['completed'])
            self.assertTrue((dest/'codebase-memory-mcp').exists())
            update=native.build(home,'update',script,digest,dest,True);up=plans/'update.json';native.private_plan(up,update)
            with self.assertRaises(ValueError):native.apply(home,state,up,True,True,False)

    def test_binding_dirty_and_recorded_selector_not_verified(self):
        from datetime import datetime, timezone
        import subprocess

        import cbm_binding as binding
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);env=dict(os.environ,GIT_CONFIG_GLOBAL='/dev/null',GIT_CONFIG_NOSYSTEM='1')
            def git(*args):subprocess.run(['git','-C',d,*args],env=env,check=True,capture_output=True)
            git('init','-q');(root/'a.py').write_text('x=1\n');git('add','a.py');git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-qm','fixture')
            before=binding.fingerprint(root);self.assertEqual('unavailable',binding.resolve(root)['binding']);self.assertEqual(1,before['file_count'])
            with tempfile.TemporaryDirectory() as obsdir:
                obs=Path(obsdir)/'observation.json';obs.write_text(json.dumps({'schema':1,'root':str(root),'worktree_fingerprint':before['fingerprint'],'native_project':'fixture','server_fingerprint':'synthetic','index_generation':'1','observed_at':datetime.now(timezone.utc).isoformat()}));obs.chmod(0o600)
                self.assertEqual('recorded-candidate-unverified',binding.resolve(root,observation=obs)['binding']);self.assertIsNone(binding.resolve(root,observation=obs)['verified_selector']);self.assertEqual('ambiguous',binding.resolve(root,'different',obs)['binding'])
                (root/'a.py').write_text('x=2\n');self.assertEqual('stale',binding.resolve(root,observation=obs)['binding'])

if __name__=='__main__':unittest.main()
