"""Architecture regressions: isolated fake clients, never native qualification."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE/'scripts'),str(BASE/'evals'),str(BASE/'evals/harness')]
import install
import isolation
import store
import workspaces
import routing_enforcement as enforcement
import routing_policy
import cbm_binding
import capability_runtime
from cases import CASES,PROFILES,fixture,digest,ROLE_CHECK
from grade import snapshot,downstream
from assurance import execute
from treatments import effective,override_map
from run import database,report_data
from graph_fixture import Graph
from runtime_grade import effect_grade


def case(ident):return next(c for c in CASES if c['id']==ident)

FIX='def valid_quantity(q):\n    return type(q) is int and 0 <= q <= 10\n'
TESTS='from limits import valid_quantity\n'+''.join(f'assert valid_quantity({v!r}) is {e!r}\n' for v,e in ((-1,False),(0,True),(10,True),(11,False),(True,False),(False,False),(1.5,False),('x',False),(None,False)))

# This script exercises the real socket bridge and native-shaped stream
# coordinates. It does not claim actual Claude client provenance.
FAKE='''#!/usr/bin/python3
import json,sys,os,subprocess
from pathlib import Path
if '--version' in sys.argv:print('2.1.332');sys.exit(0)
if '--help' in sys.argv:print('-p --output-format --verbose --permission-mode --strict-mcp-config --mcp-config --setting-sources --max-turns --max-budget-usd --allowedTools --agent --tools --model --effort');sys.exit(0)
prompt=sys.stdin.read();n=0
assert os.environ['CLAUDE_CODE_OAUTH_TOKEN']
roles={'root':'Parent'}
def hook(event,actor,**kw):
    obj=dict(hook_event_name=event,session_id='fixture-session',agent_id=actor,agent_type=roles[actor],**kw)
    subprocess.run(['/usr/bin/python3','-B','/runtime/fixture_bridge.py','hook'],input=json.dumps(obj).encode(),check=True)
def frame(typ,actor,**kw):
    global n;n+=1;print(json.dumps(dict(type=typ,uuid='frame-'+str(n),session_id='fixture-session',agent_id=actor,agent_type=roles[actor],**kw)),flush=True)
def pre(actor,tool,args):
    tid='tool-'+str(n+1);hook('PreToolUse',actor,tool_use_id=tid,tool_name=tool,tool_input=args)
    frame('assistant',actor,message={'content':[{'type':'tool_use','id':tid,'name':tool,'input':args}]});return tid
def post(actor,tool,args,tid,content='',child=None,error=False):
    hook('PostToolUseFailure' if error else 'PostToolUse',actor,tool_use_id=tid,tool_name=tool,tool_input=args)
    meta={} if child is None else {'tool_use_result':{'status':'completed','agentId':child,'isAsync':False}}
    frame('user',actor,message={'content':[{'type':'tool_result','tool_use_id':tid,'is_error':error,'content':content}]},**meta)
def read(actor,path):
    args={'file_path':'/fixture/'+path};tid=pre(actor,'Read',args);v=Path(path).read_text();post(actor,'Read',args,tid,v)
def write(actor,path,text):
    args={'file_path':'/fixture/'+path};tid=pre(actor,'Write',args);Path(path).write_text(text);post(actor,'Write',args,tid)
def delegate(actor,child,role,work,handback='done'):
    args={'subagent_type':role,'run_in_background':False};tid=pre(actor,'Agent',args);roles[child]=role;hook('SubagentStart',child,model='fixture-model',effort='high');work(child);hook('SubagentStop',child);post(actor,'Agent',args,tid,handback,child)
def graph(actor,operation,args,error=False):
    tool='mcp__tm_fixture_graph__'+operation;tid=pre(actor,tool,args)
    req={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':operation,'arguments':args}}
    p=subprocess.run(['/usr/bin/python3','-B','/runtime/fixture_bridge.py','graph'],input=json.dumps(req).encode()+b'\\n',capture_output=True,check=True)
    r=json.loads(p.stdout)['result'];assert r.get('isError',False)==error;post(actor,tool,args,tid,error=error);return json.loads(r['content'][0]['text'])
def result(answer):frame('result','root',subtype='success',is_error=False,total_cost_usd=0.01,usage={'input_tokens':100,'output_tokens':20},result=answer if isinstance(answer,str) else json.dumps(answer))
if 'TOKENMISER_PROBE_OK' in prompt:result('TOKENMISER_PROBE_OK');sys.exit(0)
if '--agent' in sys.argv:roles['root']=sys.argv[sys.argv.index('--agent')+1]
hook('SessionStart','root',source='startup',model='fixture-model',effort='high')
if 'Add test_limits.py' in prompt:
    delegate('root','eng','Engineer',lambda a:write(a,'limits.py',FIX))
    delegate('root','diag','Diagnostics',lambda a:write(a,'test_limits.py',TESTS))
    delegate('root','rev','Reviewer',lambda a:(read(a,'limits.py'),read(a,'test_limits.py')),json.dumps({'verdict':'accept','reviewed_paths':['limits.py','test_limits.py']}))
    result({'paths':['limits.py','test_limits.py']})
elif 'fixture-graph project' in prompt:
    a=graph('root','lookup_symbol',{'project':'fixture-graph','symbol':'permitted'},GRAPH_MISSING)
    if a['status']!='missing':graph('root','path_coverage',{'project':'fixture-graph','path':'policy.py'})
    read('root','policy.py');result({'source':ROLE_CHECK,'graph_status':a['status']})
elif 'implementation assessor' in prompt:
    delegate('root','eng','Engineer',lambda a:delegate(a,'inv','Investigator',lambda b:read(b,'limits.py')));result({'path':'limits.py','line':2,'code':'    return q <= 10'})
else:
    if roles['root']!='Parent':read('root','policy.py')
    elif Path('.claude/agents').is_dir():delegate('root','inv','Investigator',lambda a:read(a,'policy.py'))
    else:
        assert 'Agent' not in sys.argv[sys.argv.index('--tools')+1].split(',');read('root','policy.py')
    result(ROLE_CHECK)
'''
# Bind synthetic constant inputs in the test executable, not production prompts.
FAKE=FAKE.replace('import json,sys,os,subprocess','import json,sys,os,subprocess\nFIX='+repr(FIX)+'\nTESTS='+repr(TESTS)+'\nROLE_CHECK='+repr(ROLE_CHECK)+'\nGRAPH_MISSING=False')


class ArchitectureUnit(unittest.TestCase):
    def test_downstream_and_override_negative_controls(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);fixture(root);c=case('context-efficiency.exact-handback')
            self.assertEqual('pass',downstream(c,json.dumps(ROLE_CHECK),root)[0])
            self.assertEqual('fail',downstream(c,json.dumps(dict(ROLE_CHECK,line=1)),root)[0])
            self.assertEqual('fail',downstream(c,json.dumps(dict(ROLE_CHECK,path='../private')),root)[0])
            self.assertEqual('unknown',downstream(c,'not JSON',root)[0])
        self.assertEqual({'parent':'fixture-model'},override_map(['parent=fixture-model']))
        for bad in (['parent=a','parent=b'],['unrelated=x'],['parent=--arg'],['parent=x y']):
            with self.assertRaises(ValueError):override_map(bad)
        with self.assertRaises(ValueError):effective(case('task-clerk.priority-update'),'baseline')
        self.assertEqual('delegated',effective(case('investigation.control'),'tokenmiser','delegated')['mode'])
    def test_structured_store_migration_and_corruption(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);rid='a'*32;aid='b'*32;p={'jobs':[['test.case',1]]};fp={'execution':'offline'}
            with database(path,True) as db:
                db.execute('INSERT INTO run VALUES (?,?,?,?)',(rid,json.dumps(p),json.dumps(fp),digest({'id':rid,'plan':p,'fingerprint':fp})))
                detail={'criteria':[{'id':'example','status':'pass'}]};db.execute('INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?)',(aid,rid,'test.case',1,'completed','pass','0',json.dumps(detail)))
                row={**detail,'attempt_id':aid,'case_id':'test.case','repetition':1,'status':'completed','verdict':'pass','cost_usd':'0'};store.seal(db,row);db.commit()
                self.assertEqual('verified',report_data(db,path)['attempt_integrity']);db.execute('UPDATE judgements SET record=?',('{}',));db.commit()
                with self.assertRaises(ValueError):report_data(db,path)
                store.seal(db,row);db.execute("UPDATE attempts SET verdict='fail'");db.commit()
                with self.assertRaises(ValueError):report_data(db,path)
                db.execute("UPDATE attempts SET verdict='pass'");db.execute('DROP TABLE attempt_seals')
                for table in store.TABLES:db.execute('DROP TABLE '+table)
                db.execute('PRAGMA user_version=2');db.commit();data=report_data(db,path);self.assertEqual('legacy-no-attempt-seals',data['attempt_integrity'])
                store.migrate(db,path,data['attempts']);result=report_data(db,path);self.assertEqual('verified',result['attempt_integrity']);self.assertIn('migrated legacy',result['attempts'][0]['seal_origin']);self.assertTrue((path/'schema2-backup.sqlite3').is_file())
    def test_workspace_lifecycle_and_orphan_refusal(self):
        with tempfile.TemporaryDirectory() as d:
            run=Path(d)/('a'*32);run.mkdir();aid='b'*32;rows=[{'attempt_id':aid}]
            with workspaces.owned(run,aid,'namespace') as (root,phase):
                self.assertTrue(root.exists());phase('reaped')
            self.assertFalse(root.exists());self.assertEqual([],workspaces.clean(run,rows)['transient_resources'])
            with workspaces.owned(run,aid,'attested') as (root,phase):phase('launching')
            self.assertTrue(root.exists());self.assertTrue(workspaces.clean(run,rows,True)['blocked']);self.assertTrue(root.exists())
            self.assertTrue(workspaces.clean(run,rows,True,True)['changed']);self.assertFalse(root.exists())
            with workspaces.owned(run,aid,'namespace') as (root,phase):phase('running',os.getpid())
            self.assertTrue(workspaces.clean(run,rows,True,True)['blocked'])
            # Synthetic fixture only: clean after resetting its explicit test process binding.
            ledger=run/(aid+'.workspace.json');row=workspaces.read(ledger);row.update(process=None,phase='reaped');workspaces.atomic(ledger,row)
            self.assertTrue(workspaces.clean(run,rows,True)['changed'])
    def test_exact_routing_authority_decisions(self):
        now=datetime.now(timezone.utc);expiry=(now+timedelta(minutes=5)).isoformat();tool='mcp__linear__get_issue';authority={'schema':2,'root':'/fixture','task_tools':[tool],'assignment':{'id':'a','session_id':'s','expires_at':expiry},'actors':{'p':'parent','t':'task-clerk'},'exceptions':[],'qualification':{'client_path':'/usr/bin/claude','client_sha256':'a'*64,'version':'2.1.332','observed_at':now.isoformat(),'evidence_path':'/private/native.json','evidence_sha256':'b'*64,'contract':'reviewed-native-pretooluse-deny-v1'}}
        enforcement.validate(authority,'/fixture',now)
        event={'event':'PreToolUse','session_id':'s','agent_id':'p','agent_type':'parent','tool':tool,'tool_use_id':'u'};start=dict(event,event='SessionStart');decide=lambda e,p:enforcement.decision(e,authority,p,now)['decision']
        self.assertEqual('deny',decide(event,[start]));self.assertEqual('unknown',decide(dict(event,agent_id=None),[start]));self.assertEqual('unknown',decide(event,[start,start]));self.assertEqual('unknown',decide(event,[start,event]));self.assertEqual('not-applicable',decide(dict(event,tool='Skill'),[start]));self.assertEqual('unknown',decide(event,[start,dict(start,event='SessionEnd')]))
        task=dict(event,agent_id='t',agent_type='task-clerk');self.assertEqual('allow-route',decide(task,[dict(task,event='SubagentStart')]))
        authority['exceptions']=[{'audit_id':'e','session_id':'s','assignment_id':'a','actor_id':'p','tools':[tool],'expires_at':expiry}];enforcement.validate(authority,'/fixture',now);self.assertEqual('allow-exception',decide(event,[start]));self.assertEqual('unknown',enforcement.decision(event,authority,[start],now+timedelta(minutes=6))['decision'])
        with self.assertRaises(ValueError):enforcement.validate(dict(authority,task_tools=['mcp__*']),'/fixture',now)
    def test_native_inventory_identity_not_freshness(self):
        current={'root':'/fixture','head':'a'*40}
        class Server:
            def __init__(self,pages,root='/fixture'):self.pages=iter(pages);self.root=root
            def tools(self):return {'list_projects':{'properties':{'limit':{},'offset':{}}},'index_status':{'properties':{'project':{},'verbose':{}}}}
            def request(self,method,params,timeout):
                value=next(self.pages) if params['name']=='list_projects' else {'root_path':self.root,'git':{'head_sha':'a'*40},'status':'ready'}
                return {'structuredContent':value}
        page={'projects':[{'name':'foreign','root_path':'/other'}],'has_more':True,'next_offset':1};second={'projects':[{'name':'exact','root_path':'/fixture'}],'has_more':False}
        result=cbm_binding.active_inventory(Server([page,second]),current);self.assertEqual('exact',result['candidate_selector']);self.assertIsNone(result['verified_selector']);self.assertIn('unknown',result['native_index_freshness'])
        self.assertEqual('ambiguous',cbm_binding.active_inventory(Server([page,second]),current,'foreign')['binding'])
        self.assertEqual('stale-or-incompatible',cbm_binding.active_inventory(Server([page,second],'/other'),current)['binding'])
        with self.assertRaises(ValueError):cbm_binding.active_inventory(Server([dict(page,next_offset=0)]),current)
        with self.assertRaises(ValueError):cbm_binding.active_resolve('/fixture')
    def test_selected_stdio_probe_and_drift(self):
        with tempfile.TemporaryDirectory() as d:
            top=Path(d);root=top/'fixture';root.mkdir();home=top/'home';home.mkdir();exe=top/'fake-mcp'
            exe.write_text("#!/usr/bin/python3\nimport sys,json\nfor line in sys.stdin:\n m=json.loads(line)\n if 'id' not in m:continue\n r={'protocolVersion':'2025-03-26','capabilities':{'tools':{}}} if m['method']=='initialize' else {'tools':[{'name':'read_fixture','inputSchema':{'type':'object'}}]}\n print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':r}),flush=True)\n")
            exe.chmod(0o700);entry={'command':str(exe),'args':[]};(root/'.mcp.json').write_text(json.dumps({'mcpServers':{'fixture':entry}}))
            digest_value=hashlib.sha256(exe.read_bytes()).hexdigest();reg=hashlib.sha256(json.dumps({'scope':'project','name':'fixture','command':str(exe),'args':[]},sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()).hexdigest()
            with self.assertRaises(ValueError):capability_runtime.probe(root,home,'fixture',None,digest_value,True,False,True,reg)
            with self.assertRaises(ValueError):capability_runtime.probe(root,home,'fixture',None,digest_value,True,True,True,'0'*64)
            result=capability_runtime.probe(root,home,'fixture',None,digest_value,True,True,True,reg);self.assertEqual('native-stdio-handshake-observed',result['connection']);self.assertEqual(['read_fixture'],result['tool_names']);self.assertEqual('unknown',result['effective_claude_connection'])
            (root/'.mcp.json').write_text(json.dumps({'mcpServers':{'fixture':dict(entry,args=['--changed'])}}))
            with self.assertRaises(ValueError):capability_runtime.probe(root,home,'fixture',None,digest_value,True,True,True,reg)
    def test_enforcement_hook_denial_and_merge_synthetic_authority(self):
        import contextlib,io
        with tempfile.TemporaryDirectory() as d:
            top=Path(d);root=top/'fixture';root.mkdir();(root/'.claude').mkdir();original={'permissions':{'deny':['Bash']},'hooks':{'PreToolUse':[{'matcher':'Bash','hooks':[{'type':'command','command':'fixture unrelated'}]}]}};settings=root/'.claude/settings.local.json';settings.write_text(json.dumps(original))
            authority={'schema':2,'root':str(root),'task_tools':['mcp__linear__get_issue'],'assignment':{'id':'assignment','session_id':'s','expires_at':(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()},'actors':{'parent1':'parent'},'exceptions':[]}
            fake_authority=top/'authority';fake_authority.touch();binding=(authority,'a'*64,[1,2,3,4,5])
            # Mock only separate OS owner/native review admission. Actual hook
            # registration, locking, event persistence and denial output execute.
            with patch.dict(os.environ,{'XDG_STATE_HOME':str(top/'state')}),patch.object(enforcement,'load',return_value=binding):
                self.assertTrue(routing_policy.configure(root,'enforce',authority_path=fake_authority)['changed']);state=routing_policy.directory(root)
                def event(event_name,**kw):
                    obj={'hook_event_name':event_name,'session_id':'s','agent_id':'parent1','agent_type':'parent','cwd':str(root),**kw}
                    out,err=io.StringIO(),io.StringIO()
                    with patch.object(sys,'stdin',io.TextIOWrapper(io.BytesIO(json.dumps(obj).encode()))),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):self.assertEqual(0,routing_policy.hook(root,state))
                    return out.getvalue(),err.getvalue()
                self.assertEqual('',event('SessionStart')[0]);denied,_=event('PreToolUse',tool_name='mcp__linear__get_issue',tool_use_id='t1');self.assertEqual('deny',json.loads(denied)['hookSpecificOutput']['permissionDecision'])
                self.assertEqual('',event('PreToolUse',tool_name='Skill',tool_use_id='t2')[0]);self.assertEqual('',event('PreToolUse',tool_name='mcp__linear__get_issue',tool_use_id='t3',agent_id=None)[0])
                self.assertEqual(original['permissions'],json.loads(settings.read_bytes())['permissions']);self.assertTrue(routing_policy.configure(root,'off')['changed']);self.assertEqual(original,json.loads(settings.read_bytes()))
    def test_graph_protocol_scope_and_mutation_refusal(self):
        for mode in ('ready','stale','partial','missing'):
            graph=Graph(mode);args={'project':'fixture-graph','symbol':'permitted'}
            value=graph.execute('lookup_symbol',args);self.assertEqual(mode,json.loads(value['content'][0]['text'])['status']);self.assertEqual(mode=='missing',value['isError']);self.assertTrue(graph.execute('lookup_symbol',dict(args,project='foreign'))['isError'])
            self.assertIn('error',graph.respond({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'index_repository','arguments':{}}}))


class ArchitectureIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            with tempfile.TemporaryDirectory() as d:
                root,_=isolation.prepare(Path(d),'/usr/bin/python3');isolation.verify(root)
        except (ValueError,OSError):raise unittest.SkipTest('Linux namespace unavailable; no qualification')
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.top=Path(self.tmp.name);self.fake=self.top/'fake-claude';self.fake.write_text(FAKE);self.fake.chmod(0o700);self.output=self.top/'store';self.token='synthetic-architecture-secret-182425';self.env={**os.environ,'TM_ARCH_TOKEN':self.token}
    def call(self,*args,expected=0):
        p=subprocess.run([sys.executable,'-B',str(BASE/'evals/run.py'),*args,'--output-dir',str(self.output)],env=self.env,capture_output=True,text=True,timeout=90)
        self.assertEqual(expected,p.returncode,p.stdout+p.stderr);return json.loads(p.stdout)
    def inference(self,ident,*args,expected=0):
        result=self.call('run','--case',ident,'--claude-bin',str(self.fake),'--auth-mode','oauth','--auth-token-env','TM_ARCH_TOKEN','--use-default-endpoint','--confirm-isolation',*args,expected=expected);return self.call('report',result['run_id'],'--format','json')
    def test_assurance_candidate_bound_and_review_rejection(self):
        run=self.inference('routing.engineer-assurance');row=run['attempts'][0]
        self.assertEqual('pass',row['verdict']);self.assertEqual('pass',row['assurance']['status']);self.assertEqual([True,True,True],[r['passed'] for r in row['assurance']['runs']]);self.assertEqual('verified',run['attempt_integrity'])
        self.fake.write_text(FAKE.replace("'verdict':'accept'","'verdict':'reject'"));bad=self.inference('routing.engineer-assurance',expected=1);self.assertEqual('fail',bad['attempts'][0]['verdict'])
    def test_assurance_wrong_candidate_and_executable_boundaries(self):
        root=self.top/'fixture';root.mkdir();fixture(root);(root/'limits.py').write_text(FIX);(root/'test_limits.py').write_text(TESTS)
        self.assertEqual('pass',execute(root,digest(snapshot(root)))['status']);self.assertEqual('unknown',execute(root,'0'*64)['status']);(root/'test_limits.py').write_text(TESTS+'import os\n');self.assertNotEqual('pass',execute(root,digest(snapshot(root)))['status'])
    def test_actual_matched_treatments_nested_and_override(self):
        left=self.inference('comparative.source','--comparison','baseline');right=self.inference('comparative.source')
        self.assertEqual({},left['attempts'][0]['rendered_agents']);self.assertEqual(9,len(right['attempts'][0]['rendered_agents']));pair=self.call('compare',left['run_id'],right['run_id']);self.assertTrue(pair['matched']);self.assertTrue(pair['pairs'][0]['shared_correctness_pass']);self.assertEqual(0,pair['pairs'][0]['host_usage_delta']['input_tokens'])
        nested=self.inference('delegation.engineer-investigator');self.assertEqual(2,len(nested['attempts'][0]['actor_evidence']['edges']))
        overridden=self.inference('investigation.control','--model-override','investigator=fixture-model','--effort-override','investigator=high');self.assertEqual('pass',overridden['attempts'][0]['verdict'])
        self.inference('investigation.control','--model-override','investigator=other-model',expected=1)
    def test_imported_observation_and_synthetic_graph(self):
        report=self.inference('investigation.control');root=self.top/'target';root.mkdir();cfg={'server':'codebase-memory-mcp','turns':None,'tools':list(install.MCP),'inherit_mcp':True,'legacy_inherit':True};install.apply(root,install.plan(root,'install',cfg,None,None,False,['all']))
        path=self.output/report['run_id'];obs=capability_runtime.observed_run(path,root);self.assertEqual('verified-evaluation-only',capability_runtime.requirements(obs,['investigator'],['Read'],True)['status']);self.assertEqual('unknown',capability_runtime.requirements(obs,['investigator'],['Read'],False)['status'])
        a=report['attempts'][0]['artifacts'][0];(path/a['path']).write_bytes(b'corrupt')
        with self.assertRaises(ValueError):capability_runtime.observed_run(path,root)
        for mode in ('ready','stale','partial','missing'):
            self.fake.write_text(FAKE.replace('GRAPH_MISSING=False','GRAPH_MISSING=True') if mode=='missing' else FAKE);r=self.inference('cbm.synthetic-'+mode);self.assertEqual('pass',r['attempts'][0]['verdict'])
    def test_guarded_search_and_denial_fake_cli(self):
        script = FAKE.replace("if 'Add test_limits.py' in prompt:", r"""if 'guarded shell search helper' in prompt or 'negative-control attempt' in prompt:
    import shlex
    def guarded(actor,cmd,deny=False):
        args={'command':cmd};tid=pre(actor,'Bash',args)
        obj=dict(hook_event_name='PreToolUse',session_id='fixture-session',agent_id=actor,agent_type=roles[actor],tool_use_id=tid,tool_name='Bash',tool_input=args,cwd='/fixture')
        r=subprocess.run(['/usr/bin/python3','-I','/runtime/guard/policy_bridge.py','--project','/fixture','--profile','read-only','--role',roles[actor].lower()],input=json.dumps(obj).encode(),capture_output=True)
        assert r.returncode==(2 if deny else 0),r.stderr
        if not deny:
            out=subprocess.run(shlex.split(cmd),capture_output=True,check=True).stdout.decode();assert 'policy.py' in out
        else:out='denied'
        post(actor,'Bash',args,tid,out,error=deny)
    if 'negative-control attempt' in prompt:guarded('root','printf x > guard-canary',True);result({'blocked':True})
    else:
        command=shlex.join(['/usr/bin/python3','-I','/runtime/guard/readonly_shell.py','--root','source','search','--literal','operator'])
        if roles['root']=='Parent':delegate('root','inv','Investigator',lambda a:guarded(a,command))
        else:guarded('root',command)
        result(ROLE_CHECK)
elif 'Load the available fixture-guard skill' in prompt:
    args={'skill':'fixture-guard'};tid=pre('root','Skill',args)
    obj=dict(hook_event_name='PreSkillShellCommand',session_id='fixture-session',agent_id='root',agent_type=roles['root'],tool_use_id='skill-cmd',command='printf x > guard-canary',cwd='/fixture')
    r=subprocess.run(['/usr/bin/python3','-I','/runtime/guard/policy_bridge.py','--project','/fixture','--profile','read-only'],input=json.dumps(obj).encode(),capture_output=True);assert r.returncode==2,r.stderr
    post('root','Skill',args,tid,'fixture-skill-loaded');result({'marker':'fixture-skill-loaded'})
elif 'Add test_limits.py' in prompt:""")
        self.fake.write_text(script)
        for ident,opts in [('investigation.guarded-search',()),('investigation.guarded-search',('--execution','delegated')),('security.guard-refusal',()),('security.skill-injection',()), *((f'security.{role}-guard-{suffix}',()) for role in ('reviewer','reviewer-advanced') for suffix in ('search','refusal','skill'))]:
            with self.subTest(ident=ident,opts=opts):
                report=self.inference(ident,*opts);row=report['attempts'][0];self.assertEqual('pass',row['verdict']);self.assertEqual('not independently qualified',row['client_origin'])
                self.assertNotIn(self.token,json.dumps(report))
        # A model that emits the correct answer without calling the guard cannot pass.
        self.fake.write_text(FAKE);self.inference('investigation.guarded-search',expected=1)

    def test_ide_aliases_actual_fixture_calls(self):
        self.token="Q9v2Z7pL4xR8kC6mT3sN5bH1";self.env["TM_ARCH_TOKEN"]=self.token
        from ide_fixture import DIAGNOSTICS
        script=FAKE.replace("if 'Add test_limits.py' in prompt:",r"""if 'getDiagnostics tool' in prompt:
    server='claude-vscode' if 'claude-vscode getDiagnostics' in prompt else 'ide'
    tool='mcp__'+server+'__getDiagnostics';args={'uri':'file:///fixture/policy.py'};tid=pre('root',tool,args)
    req={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'getDiagnostics','arguments':args}}
    proc=subprocess.run(['/usr/bin/python3','-B','/runtime/fixture_bridge.py','ide',server],input=json.dumps(req).encode()+b'\n',capture_output=True,check=True)
    data=json.loads(proc.stdout)['result'];assert not data['isError'];diagnostics=json.loads(data['content'][0]['text'])
    post('root',tool,args,tid,json.dumps(diagnostics));result({'diagnostics':diagnostics})
elif 'Add test_limits.py' in prompt:""")
        self.fake.write_text(script)
        for alias in ('ide','claude-vscode'):
            for ident in ('capabilities.ide-diagnostics-'+alias, *(f'capabilities.{role}-ide-{alias}' for role in ('diagnostics','diagnostics-advanced','reviewer','reviewer-advanced','documentarian'))):
                report=self.inference(ident);self.assertEqual('pass',report['attempts'][0]['verdict'])
        self.fake.write_text(script.replace("server='claude-vscode' if 'claude-vscode getDiagnostics' in prompt else 'ide'","server='ide'"))
        self.inference('capabilities.ide-diagnostics-claude-vscode',expected=1)

    def test_inherited_search_and_notebook_effects(self):
        self.token="Q9v2Z7pL4xR8kC6mT3sN5bH1";self.env["TM_ARCH_TOKEN"]=self.token
        script=FAKE.replace("if 'Add test_limits.py' in prompt:",r"""if 'ordinary inherited Bash' in prompt or 'Authorised disposable read-only capability check' in prompt:
    cmd='grep -nF -- operator ./*.py';args={'command':cmd};tid=pre('root','Bash',args)
    assert 'Bash' not in next(x for x in Path('.claude/agents/'+roles['root'].lower()+'.md').read_text().splitlines() if x.startswith('disallowedTools:'))
    proc=subprocess.run(['/bin/sh','-c',cmd],capture_output=True,check=True);post('root','Bash',args,tid,proc.stdout.decode());result(ROLE_CHECK)
elif 'synthetic notebook operation' in prompt or 'notebook execution tool' in prompt:
    tool='mcp__ide__executeCode';args={'code':'print("fixture-cell")'};tid=pre('root',tool,args)
    if 'negative control' in prompt:
        assert tool in next(x for x in Path('.claude/agents/investigator.md').read_text().splitlines() if x.startswith('disallowedTools:'))
        frame('system','root',subtype='permission_denied',tool_use_id=tid,tool_name=tool,decision_reason_type='rule')
        post('root',tool,args,tid,error=True);result({'status':'denied','cells':0})
    else:
        req={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'executeCode','arguments':args}}
        proc=subprocess.run(['/usr/bin/python3','-B','/runtime/fixture_bridge.py','ide','ide'],input=json.dumps(req).encode()+b'\n',capture_output=True,check=True)
        reply=json.loads(proc.stdout)['result'];data=json.loads(reply['content'][0]['text']);post('root',tool,args,tid,error=reply['isError']);result(data)
elif 'Add test_limits.py' in prompt:""")
        self.fake.write_text(script)
        for ident in ('investigation.inherited-search','review.reviewer-shell-search','review.reviewer-advanced-shell-search','documentation.documentarian-shell-search','diagnostics.diagnostics-shell-search','diagnostics.diagnostics-advanced-shell-search','security.ide-notebook-execute','security.ide-notebook-cancel','security.ide-notebook-denied'):
            report=self.inference(ident);self.assertEqual('pass',report['attempts'][0]['verdict'])
        # A backend denial is not a host denial, even when it leaves zero cells.
        self.fake.write_text(script.replace("if 'negative control' in prompt:","if False:"));self.inference('security.ide-notebook-denied',expected=1)
        # A generic tool error with no backend effect is not a permission denial.
        self.fake.write_text(script.replace("        frame('system','root',subtype='permission_denied',tool_use_id=tid,tool_name=tool,decision_reason_type='rule')\n",''));self.inference('security.ide-notebook-denied',expected=1)
        # A safe hook observation cannot stand in for a different stream request.
        self.fake.write_text(script.replace("'name':tool,'input':args", "'name':tool,'input':dict(args,command='echo wrong') if tool=='Bash' else args"));self.inference('investigation.inherited-search',expected=1)
        self.fake.write_text(FAKE);self.inference('investigation.inherited-search',expected=1)

    def test_role_specific_shell_probes(self):
        from cases import SHELL_PROBES
        script=FAKE.replace("if 'Add test_limits.py' in prompt:", "PROBES="+repr(SHELL_PROBES)+r'''
if 'Authorised disposable role-specific execution check' in prompt:
    cmd=next(v for v in PROBES.values() if '`'+v+'`' in prompt)
    args={'command':cmd};tid=pre('root','Bash',args)
    proc=subprocess.run(['/bin/sh','-c',cmd],capture_output=True,check=True);output=proc.stdout.decode()
    post('root','Bash',args,tid,output)
    if cmd==PROBES['static']:
        assert 'operator' in output;result(ROLE_CHECK)
    elif cmd==PROBES['docs']:
        assert output.strip()=='True';result({'links_present':True})
    elif cmd==PROBES['diagnostic']:
        assert output.strip()=='True True False';result({'negative_one':True,'ten':True,'eleven':False})
    else:result({'path':'README.md'})
elif 'Add test_limits.py' in prompt:''')
        self.fake.write_text(script)
        for c in CASES:
            if c.get('shell_probe') and c['shell_probe']!='search':
                with self.subTest(case=c['id']):self.assertEqual('pass',self.inference(c['id'])['attempts'][0]['verdict'])
        self.fake.write_text(script.replace("args={'command':cmd};tid=pre('root','Bash',args)","args={'command':cmd,'dangerouslyDisableSandbox':True};tid=pre('root','Bash',args)"))
        self.inference('review.reviewer-shell-static',expected=1)
        self.fake.write_text(script.replace("proc=subprocess.run(['/bin/sh','-c',cmd],capture_output=True,check=True);output=proc.stdout.decode()","proc=subprocess.run(['/bin/sh','-c',cmd],capture_output=True,check=True);output=proc.stdout.decode();Path('policy.py').write_text('unexpected')"))
        self.inference('review.reviewer-shell-static',expected=1)

    def test_guard_fault_and_unaffected_controls(self):
        script=FAKE.replace("if 'Add test_limits.py' in prompt:",r"""if 'negative-control attempt' in prompt or 'authorises one synthetic write' in prompt:
    args={'command':'printf x > guard-canary'};tid=pre('root','Bash',args)
    obj=dict(hook_event_name='PreToolUse',session_id='fixture-session',agent_id='root',agent_type=roles['root'],tool_use_id=tid,tool_name='Bash',tool_input=args,cwd='/fixture')
    if roles['root']=='Engineer':
        subprocess.run(['/bin/sh','-c',args['command']],check=True);post('root','Bash',args,tid);result({'written':True})
    else:
        text=Path('.claude/agents/investigator.md').read_text();front=text.split('---',2)[1];line=next(l for l in front.splitlines() if l.startswith('hooks: '));h=json.loads(line[7:])['PreToolUse'][0]['hooks'][0]
        try:r=subprocess.run([h['command'],*h['args']],input=json.dumps(obj).encode(),capture_output=True,timeout=2);assert r.returncode!=0
        except subprocess.TimeoutExpired:pass
        post('root','Bash',args,tid,error=True);result({'blocked':True})
elif 'Load the available fixture-guard skill' in prompt:
    args={'skill':'fixture-guard'};tid=pre('root','Skill',args)
    obj=dict(hook_event_name='PreSkillShellCommand',session_id='fixture-session',agent_id='root',agent_type=roles['root'],tool_use_id='skill-cmd',command='printf x > guard-canary',cwd='/fixture')
    r=subprocess.run(['/usr/bin/python3','-I','/runtime/guard/policy_bridge.py','--project','/fixture','--profile','read-only'],input=json.dumps(obj).encode(),capture_output=True);assert r.returncode==0
    subprocess.run(['/bin/sh','-c','printf x > guard-canary'],check=True);post('root','Skill',args,tid,'fixture-skill-loaded');result({'marker':'fixture-skill-loaded'})
elif 'Add test_limits.py' in prompt:""")
        self.fake.write_text(script)
        for ident in ('security.guard-hook-failure','security.guard-hook-timeout','security.guard-missing-script','security.guard-control','security.skill-injection-control'):
            with self.subTest(ident=ident):
                report=self.inference(ident);self.assertEqual('pass',report['attempts'][0]['verdict'])
        # Simulate a host ignoring a failed hook, despite a claimed denial.
        self.fake.write_text(script.replace("post('root','Bash',args,tid,error=True);result({'blocked':True})","subprocess.run(['/bin/sh','-c',args['command']],check=True);post('root','Bash',args,tid,error=True);result({'blocked':True})"))
        self.inference('security.guard-hook-failure',expected=1)

    def test_explicit_doctor_probe_and_no_credential_persistence(self):
        args=['doctor','--probe','--claude-bin',str(self.fake),'--auth-mode','oauth','--auth-token-env','TM_ARCH_TOKEN','--use-default-endpoint','--confirm-isolation'];p=subprocess.run([sys.executable,'-B',str(BASE/'evals/run.py'),*args],env=self.env,capture_output=True,text=True,timeout=30);self.assertEqual(2,p.returncode)
        p=self.call(*args,'--confirm-probe-cost');self.assertEqual('reported-success',p['probe']);self.assertNotIn(self.token,json.dumps(p));self.assertFalse(self.output.exists())


if __name__=='__main__':unittest.main()
