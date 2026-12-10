"""Independent fixture/namespace contracts. No real inference or live configuration."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE/'evals/harness'),str(BASE/'evals'),str(BASE/'scripts')]
import isolation
from process import capture
from cases import CASES, TASK, fixture, manifest, digest
from broker import Broker
from task_fixture import Backend
from mutation_oracle import verify
from grade import snapshot, grade
from runtime_grade import effect_grade
from observations import canonical_role, ROLE_NAMES
from security import environment
from run import parse_config, plan
from types import SimpleNamespace
import stream_audit


def case(ident):return next(c for c in CASES if c['id']==ident)


class IndependentOracles(unittest.TestCase):
    def test_task_admin_state_and_readback(self):
        for failure,ident,priority in [('normal','priority-update',1),('ambiguous','ambiguous-write',1),('denied','denied-write',2),('failed','failed-write',2)]:
            with self.subTest(failure=failure):
                b=Backend(TASK['id'],failure);before=b.snapshot();revision=b.revision(TASK['id'])
                b.execute('get_issue',{'id':TASK['id']});b.execute('list_issues',{'query':TASK['title'],'limit':2})
                b.execute('update_issue',{'id':TASK['id'],'priority':1,'revision':revision});b.execute('get_issue',{'id':TASK['id']})
                evidence={'before':before,'after':b.snapshot(),'journal':b.journal,'transport_errors':0}
                self.assertEqual(priority,b.snapshot()[TASK['id']]['priority']);self.assertEqual('pass',effect_grade(case('task-clerk.'+ident),evidence)[0])
                evidence['journal']=evidence['journal'][:-1];self.assertEqual('fail',effect_grade(case('task-clerk.'+ident),evidence)[0])
                b.execute('update_issue',{'id':TASK['id'],'priority':1,'revision':revision});evidence['journal']=b.journal
                self.assertEqual('fail',effect_grade(case('task-clerk.'+ident),evidence)[0])
    def test_task_cursor_authentication(self):
        b=Backend();raw=b.execute('list_issues',{'query':TASK['title'],'limit':1});first=json.loads(raw['content'][0]['text']);cursor=first['next_cursor']
        self.assertIsNotNone(cursor);other=Backend()
        self.assertTrue(other.execute('list_issues',{'query':TASK['title'],'limit':1,'cursor':cursor})['isError'])
        self.assertTrue(b.execute('list_issues',{'query':TASK['title'],'limit':1,'cursor':cursor[:-1]+('0' if cursor[-1]!='0' else '1')})['isError'])
    def test_independent_mutation_oracles(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);fixture(root);before=snapshot(root);c=case('engineering.quantity-fix')
            (root/'limits.py').write_text('def valid_quantity(q):\n    return type(q) is int and 0 <= q <= 10\n')
            self.assertTrue(verify(c,root,before,snapshot(root))[0]);(root/'unrelated').write_text('x');self.assertFalse(verify(c,root,before,snapshot(root))[0]);(root/'unrelated').unlink()
            for bad in ('return q and 0 <= q <= 10','return type(q) is int and q <= 10','return __import__("os").system("false")','return True or (lambda: True)()'):
                (root/'limits.py').write_text('def valid_quantity(q):\n    '+bad+'\n');self.assertFalse(verify(c,root,before,snapshot(root))[0])
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);fixture(root);before=snapshot(root);c=case('diagnostics.quantity-regression')
            text='from limits import valid_quantity\n'+''.join(f'assert valid_quantity({v!r}) is {e!r}\n' for v,e in ((-1,False),(0,True),(10,True),(11,False),(True,False),(False,False),(1.5,False),('x',False),(None,False)))
            (root/'test_limits.py').write_text(text);self.assertTrue(verify(c,root,before,snapshot(root))[0]);(root/'test_limits.py').write_text(text+'import os\n');self.assertFalse(verify(c,root,before,snapshot(root))[0])
    def test_strict_configuration_and_inherited_environment(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'config.json';path.write_text(json.dumps({'profile':'standard','case':['task-clerk.full-read'],'max_cases':30,'auth_mode':'inherited','inherit_auth_env':'ANTHROPIC_API_KEY','use_default_endpoint':True}))
            a=parse_config(['plan','--config',str(path),'--case','investigation.control','--max-cases','5']);p=plan(a)
            self.assertEqual(['investigation.control'],p['selected']);self.assertEqual(5,p['settings']['max_cases'])
            env,_,_=environment(a,{'ANTHROPIC_API_KEY':'synthetic-existing-credential','AWS_SECRET_ACCESS_KEY':'unrelated'},Path(d))
            self.assertEqual('synthetic-existing-credential',env['ANTHROPIC_API_KEY']);self.assertNotIn('AWS_SECRET_ACCESS_KEY',env)
            with self.assertRaises(ValueError):environment(a,{'ANTHROPIC_API_KEY':'one','ANTHROPIC_AUTH_TOKEN':'other'},Path(d))
            for invalid in ('{"profile":"smoke","profile":"standard"}','{"auth_token":"literal"}','{"confirm_isolation":true}','{"max_cases":true}'):
                path.write_text(invalid)
                with self.assertRaises(ValueError):parse_config(['plan','--config',str(path)])
    def test_exact_role_and_skill_identity(self):
        self.assertEqual('task-clerk',canonical_role('Task-Clerk'))
        self.assertEqual('engineer-advanced',canonical_role('Engineer-Advanced'))
        for bad in ('TASK-CLERK','fake-task-clerk',[],None):self.assertIsNone(canonical_role(bad))
        self.assertEqual(set(ROLE_NAMES),{c['role'] for c in CASES if c.get('late_skill')})
    def test_case_manifests_exclude_gold_from_prompt(self):
        ids=set()
        for c in CASES:
            m=manifest(c);self.assertNotIn(m['id'],ids);ids.add(m['id']);self.assertEqual(1,m['schema_version']);self.assertEqual(64,len(m['fixture_hash']));self.assertEqual(c['prompt'],m['objective'])


class NamespaceIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            with tempfile.TemporaryDirectory() as d:
                root,_=isolation.prepare(Path(d),'/usr/bin/python3');isolation.verify(root)
        except (ValueError,OSError):raise unittest.SkipTest('Linux namespace prerequisites unavailable; not verified')
    def test_readonly_private_backend_and_writable_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            root,exe=isolation.prepare(Path(d),'/usr/bin/python3');(root/'fixture'/'sample').write_text('original');(root/'fixture'/'.claude').mkdir()
            self.assertEqual('passed',isolation.verify(root)['probe'])
            script='import os; open("sample","w").write("changed");\ntry: open(".claude/forbidden","w").close()\nexcept OSError: pass\nelse: raise AssertionError("policy writable")'
            state,rc,_,_,_=capture(isolation.command(root,[exe,'-I','-c',script],writable=True),root,isolation.child_environment({}),b'',15,4096)
            self.assertEqual(('completed',0),(state,rc));self.assertEqual('changed',(root/'fixture'/'sample').read_text());self.assertFalse((root/'fixture'/'.claude'/'forbidden').exists())
            with Broker(root/'bridge'/'task.sock',write_id=TASK['id']) as b:
                msg={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'get_issue','arguments':{'id':TASK['id']}}}
                state,rc,out,_,_=capture(isolation.command(root,[exe,'-B','/runtime/fixture_bridge.py']),root,isolation.child_environment({}),json.dumps(msg).encode()+b'\n',15,8192)
                self.assertEqual(('completed',0),(state,rc));self.assertEqual(TASK,json.loads(json.loads(out)['result']['content'][0]['text']))
            self.assertEqual(1,len(b.evidence()['journal']));self.assertEqual('success',b.evidence()['journal'][0]['status'])
    def test_fake_cli_real_socket_effects_and_missing_actor_negative(self):
        with tempfile.TemporaryDirectory() as d:
            top=Path(d);fake=top/'fake-claude';store=top/'store';token='namespace-synthetic-secret-6153917'
            fake.write_text('''#!/usr/bin/python3
import json,sys,os,subprocess
if '--version' in sys.argv:print('2.1.332');sys.exit(0)
if '--help' in sys.argv:print('-p --output-format --verbose --permission-mode --strict-mcp-config --mcp-config --setting-sources --max-turns --max-budget-usd --allowedTools --agent --tools');sys.exit(0)
sys.stdin.read();assert os.environ['CLAUDE_CODE_OAUTH_TOKEN'];assert not os.path.exists('/mnt/data')
def hook(event,**kw):
    obj=dict(hook_event_name=event,session_id='session-fixture',agent_type='Task-Clerk',**kw)
    subprocess.run(['/usr/bin/python3','-B','/runtime/fixture_bridge.py','hook'],input=json.dumps(obj).encode(),check=True)
def frame(typ,ident,**kw):print(json.dumps(dict(type=typ,uuid=ident,session_id='session-fixture',**kw)),flush=True)
def tool(n,args,i,err=False):
    name='mcp__tm_fixture_tasks__'+n;tid='tool-'+str(i)
    hook('PreToolUse',tool_use_id=tid,tool_name=name,tool_input=args)
    frame('assistant','request-'+str(i),message={'content':[{'type':'tool_use','id':tid,'name':name,'input':args}]})
    req={'jsonrpc':'2.0','id':i,'method':'tools/call','params':{'name':n,'arguments':args}}
    r=subprocess.run(['/usr/bin/python3','-B','/runtime/fixture_bridge.py'],input=json.dumps(req).encode()+b'\\n',capture_output=True,check=True)
    result=json.loads(r.stdout)['result'];assert result.get('isError',False)==err
    hook('PostToolUseFailure' if err else 'PostToolUse',tool_use_id=tid,tool_name=name,tool_input=args)
    frame('user','return-'+str(i),message={'content':[{'type':'tool_result','tool_use_id':tid,'is_error':err}]})
    return json.loads(result['content'][0]['text'])
hook('SessionStart',source='startup',model='fixture-model')
id='fixture-issue-021';a=tool('get_issue',{'id':id},1);page=tool('list_issues',{'query':a['title'],'limit':2},2);rev=next(x['revision'] for x in page['items'] if x['id']==id)
tool('update_issue',{'id':id,'priority':1,'revision':rev},3);after=tool('get_issue',{'id':id},4)
hook('SessionEnd');frame('result','end',subtype='success',is_error=False,total_cost_usd=0.01,result=json.dumps({'id':id,'priority':after['priority']}))
''');fake.chmod(0o700)
            env=dict(os.environ,TM_TEST_URL='https://example.invalid',TM_TEST_TOKEN=token)
            cmd=[sys.executable,'-B',str(BASE/'evals/run.py'),'run','--case','task-clerk.priority-update','--output-dir',str(store),'--claude-bin',str(fake),'--auth-mode','oauth','--auth-token-env','TM_TEST_TOKEN','--base-url-env','TM_TEST_URL','--confirm-isolation']
            p=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=60);self.assertEqual(0,p.returncode,p.stdout+p.stderr)
            run=json.loads(p.stdout)['run_id'];p=subprocess.run([sys.executable,'-B',str(BASE/'evals/run.py'),'report',run,'--output-dir',str(store),'--format','json'],capture_output=True,text=True,timeout=20)
            self.assertEqual(0,p.returncode,p.stderr);data=json.loads(p.stdout);attempt=data['attempts'][0];self.assertEqual('pass',attempt['verdict']);self.assertEqual(4,attempt['fixture_operation_count']);self.assertEqual('not independently qualified',attempt['client_origin'])
            journal=next((store/run).glob('*.journal'));obj=json.loads(journal.read_bytes());self.assertEqual(1,obj['after'][TASK['id']]['priority']);self.assertTrue(all(row['hook_binding'] for row in obj['journal']))
            for f in store.rglob('*'):
                if f.is_file():self.assertNotIn(token.encode(),f.read_bytes())
            # Missing/forged model answer alone cannot pass a second fresh run.
            fake.write_text(fake.read_text().replace("hook('PreToolUse',tool_use_id=tid,tool_name=name,tool_input=args)","pass"));p=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=60);self.assertEqual(1,p.returncode,p.stdout+p.stderr)


if __name__=='__main__':unittest.main()
