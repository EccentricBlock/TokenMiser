"""Deterministic computation and migration tests; no authentic Claude inference."""
from copy import deepcopy
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_runtime_harness_completion as harness_tests
import upgrade_fixtures as fixtures
BASE, FAKE = harness_tests.BASE, harness_tests.FAKE
import install
import upgrade
import isolation
from cases import CASES, COMPUTATION_ANSWER, COMPUTATION_PATH, COMPUTATION_DATA, fixture
from grade import snapshot, grade
from broker import Broker, project_hook
from evidence import attempt_cost_summary, comparison
from runtime_grade import actor_grade
from observations import ROLE_NAMES
import stream_audit


def case(ident):
    return deepcopy(next(c for c in CASES if c['id']==ident))


# The synthetic client really executes this submitted program. It does not
# consume the frozen oracle, nor receive the trusted grader inside its namespace.
PROGRAM = '''import json
path = "supplied-records.jsonl"
rows = []
malformed = []
excluded = 0
count = 0
with open(path, encoding="utf-8") as stream:
    for count, line in enumerate(stream, 1):
        try:
            value = json.loads(line)
        except ValueError:
            malformed.append({"line": count, "raw": line.removesuffix("\\n")})
            continue
        if value.get("status") == "selected":
            rows.append({"line": count, "record": value})
        else:
            excluded += 1
print(json.dumps(dict(source=path, basis="supplied", selection="full", predicate="status == selected", total=count, selected=len(rows), excluded=excluded, records=rows, malformed=malformed)))
'''
COMMAND = "python3 -B - <<'PY'\n"+PROGRAM+"PY"
COMPUTE_FAKE = FAKE.replace("if 'Add test_limits.py' in prompt:", '''if 'supplied-records.jsonl' in prompt:
    def compute(actor):
        args={'command':COMPUTE_COMMAND};tid=pre(actor,'Bash',args)
        completed=subprocess.run(['/bin/sh','-c',COMPUTE_COMMAND],capture_output=True,text=True,timeout=10)
        post(actor,'Bash',args,tid,completed.stdout,error=completed.returncode!=0)
        assert completed.returncode==0,completed.stderr
        return json.loads(completed.stdout)
    if roles['root']=='Parent' and Path('.claude/agents').is_dir():
        answers=[]
        delegate('root','inv','Investigator',lambda a:answers.append(compute(a)),lambda:json.dumps(answers[0]))
        result(answers[0])
    else:
        result(compute('root'))
elif 'Add test_limits.py' in prompt:''').replace('import json,sys,os,subprocess','import json,sys,os,subprocess\nCOMPUTE_COMMAND='+repr(COMMAND),1).replace("post(actor,'Agent',args,tid,handback,child)", "post(actor,'Agent',args,tid,handback() if callable(handback) else handback,child)")


# No 1.5.7.4 release snapshot exists, so there is no renderer to ask for what that release selected.
# These are the selections it made, written out. Both neighbouring snapshots (1.5.7.3 and 1.5.7.5)
# return exactly these values for the same configurations.
CBM_QUERY_TOOLS = tuple('mcp__codebase-memory-mcp__' + name for name in (
    'list_projects', 'index_status', 'check_index_coverage', 'search_graph', 'search_code', 'trace_path', 'get_code_snippet',
    'get_file_outline', 'get_graph_schema', 'get_architecture', 'query_graph', 'detect_changes', 'compare_graphs'))
HOST_INHERITED = {'mode': 'host-inherited', 'servers': [], 'selectors': [], 'coverage': 'host-inherited'}
GLOBAL_SELECTOR = {'mode': 'global-experimental', 'servers': [], 'selectors': ['mcp__*'], 'coverage': 'unknown'}
TASK_SELECTIONS_1574 = (
    HOST_INHERITED,
    GLOBAL_SELECTOR,
    {'mode': 'named', 'servers': ['tasks'], 'selectors': ['mcp__tasks__*'], 'coverage': 'explicit-only'},
    {'mode': 'exact', 'servers': ['tasks'], 'selectors': ['mcp__tasks__get_issue'], 'coverage': 'explicit-only'},
    {'mode': 'unconfigured', 'servers': [], 'selectors': [], 'coverage': 'explicit-only'},
)
SELECTIONS_1574 = (
    ({'mode': 'exact', 'servers': ['codebase-memory-mcp'], 'selectors': list(CBM_QUERY_TOOLS), 'coverage': 'explicit-only'}, GLOBAL_SELECTOR),
    (HOST_INHERITED, {'mode': 'exact', 'servers': ['tasks'], 'selectors': ['mcp__tasks__get_issue'], 'coverage': 'explicit-only'}),
    (GLOBAL_SELECTOR, {'mode': 'named', 'servers': ['tasks'], 'selectors': ['mcp__tasks__*'], 'coverage': 'explicit-only'}),
    ({'mode': 'named', 'servers': ['code', 'other'], 'selectors': ['mcp__code__*', 'mcp__other__*'], 'coverage': 'explicit-only'}, HOST_INHERITED),
)


class ComputationUnit(unittest.TestCase):
    def test_mixed_profiles_migrate_and_rollback(self):
        base={'server':'codebase-memory-mcp','turns':None,'tools':list(install.MCP),'inherit_mcp':False,'legacy_inherit':False}
        profiles=({'task_mcp_mode':'legacy'},{'task_mcp_mode':'global'},{'task_mcp_mode':'named','task_mcp_servers':['tasks']},{'task_tools':['mcp__tasks__get_issue']},{'task_mcp_mode':'unconfigured'})
        for label in ('1.5.7.1-RC1','1.5.7.3','1.5.7.4'):
            for index,task in enumerate(profiles):
                cfg={**base,**task,'shell_profiles':{'reviewer':'disabled', **({'task-clerk':'disabled'} if label=='1.5.7.4' else {})}}
                with tempfile.TemporaryDirectory() as d:
                    top=Path(d);root=top/'fixture';root.mkdir();backup=top/'backup'
                    if label=='1.5.7.4':
                        # No renderer exists for this release: install from a fixture manifest, expect literal selections.
                        fixtures.install_as(root,'1.5.7.4',cfg)
                        expected=TASK_SELECTIONS_1574[index]
                    else:
                        with upgrade.renderer(install.BASE,label) as old:
                            old.apply(root,old.plan(root,'install',cfg,None,None,False,['all']))
                            expected=old.mcp_selection(old.TASK_CLERK,cfg)
                    before=snapshot(root)
                    self.assertEqual(0,install.main(['upgrade','--target',str(root),'--backup-dir',str(backup)]))
                    self.assertEqual(cfg,install.state(root)[1]['config'])
                    self.assertEqual(expected,install.mcp_selection(install.TASK_CLERK,cfg))
                    self.assertEqual(0,install.main(['rollback','--target',str(root),'--backup-dir',str(backup)]))
                    self.assertEqual(before,snapshot(root))
    def test_v1574_unset_profile_and_independent_code_selection(self):
        base={'server':'codebase-memory-mcp','turns':None,'tools':list(install.MCP)}
        selections=({'inherit_mcp':False,'legacy_inherit':False},
                    {'inherit_mcp':True,'legacy_inherit':True},
                    {'inherit_mcp':True,'legacy_inherit':False,'global_mcp':True},
                    {'inherit_mcp':True,'legacy_inherit':False,'mcp_servers':['code','other']})
        tasks=({'task_mcp_mode':'global'},{'task_tools':['mcp__tasks__get_issue']},
               {'task_mcp_mode':'named','task_mcp_servers':['tasks']},{'task_mcp_mode':'legacy'})
        for (code,task),expected in zip(zip(selections,tasks),SELECTIONS_1574):
            cfg={**base,**code,**task}
            with self.subTest(code=code,task=task), tempfile.TemporaryDirectory() as d:
                top=Path(d);root=top/'fixture';root.mkdir();backup=top/'backup'
                # No 1.5.7.4 renderer exists: install from a fixture manifest and expect literal selections.
                fixtures.install_as(root,'1.5.7.4',cfg)
                before=snapshot(root)
                self.assertEqual(0,install.main(['upgrade','--target',str(root),'--backup-dir',str(backup)]))
                actual=install.state(root)[1]['config']
                self.assertEqual(cfg,actual)
                for role,selection in zip((install.ENGINEER,install.TASK_CLERK),expected):
                    self.assertEqual(selection,install.mcp_selection(role,actual))
                self.assertEqual('inherited',install.shell_profile(install.TASK_CLERK,actual)['effective'])
                self.assertEqual(0,install.main(['rollback','--target',str(root),'--backup-dir',str(backup)]))
                self.assertEqual(before,snapshot(root))

    def test_task_clerk_historical_classification(self):
        import cbm_utilisation as audit
        self.assertIn('Bash',audit.FORBIDDEN_V1572['task-clerk'])
        self.assertNotIn('Bash',audit.FORBIDDEN_V1574['task-clerk'])
        self.assertEqual(audit.FORBIDDEN_V1572['task-clerk']-{'Bash'},audit.FORBIDDEN_V1574['task-clerk'])
    def test_cost_summary(self):
        def row(status,verdict,cost,**kw):return dict(case_id='comparative.compute',repetition=1,status=status,verdict=verdict,cost_usd=cost,**kw)
        base={'plan':{'jobs':[['comparative.compute',1],['offline.test',1]],'inference_cases':['comparative.compute']},'metadata_integrity':'verified','attempt_integrity':'verified','evidence_integrity':{'status':'verified-stored-references','issues':[]}}
        def summary(*rows):return attempt_cost_summary(dict(base,attempts=rows))
        self.assertEqual('0',summary(row('completed','pass','0'))['exact_ratio_usd'])
        retry=summary(row('error','unverified','0.02'),row('completed','pass','0.03',retry_of='old'))
        self.assertEqual(1,retry['accepted']);self.assertEqual('0.05',retry['exact_ratio_usd']);self.assertEqual(1,retry['retries'])
        unknown=summary(row('timeout','unverified',None,observed_cost_lower_bound_usd='0.01'),row('completed','pass','0.03'))
        self.assertIsNone(unknown['exact_ratio_usd']);self.assertEqual('0.04',unknown['observed_lower_bound_usd'])
        self.assertEqual('0.03',summary(row('blocked','not-run',None,incident='budget/time/unknown cost limit'),row('completed','pass','0.03'))['exact_ratio_usd'])
        self.assertIsNone(summary(row('completed','fail','0.03'))['exact_ratio_usd'])
        self.assertIsNone(summary()['exact_ratio_usd'])
        self.assertIsNone(summary(row('completed','pass','NaN'))['exact_ratio_usd'])
        self.assertIsNone(summary(row('completed','pass','-0.1'))['exact_ratio_usd'])
        self.assertIsNone(summary(row('completed','pass','0.03',seal_origin='migrated legacy'))['exact_ratio_usd'])
        contradictory=summary(row('blocked','not-run',None,exit_code=1,incident='budget/time/unknown cost limit'),row('completed','pass','0.03'))
        self.assertIsNone(contradictory['exact_ratio_usd']);self.assertEqual(0,contradictory['known_prelaunch_blocks'])
        no_double=summary(row('completed','pass','0.03',observed_cost_lower_bound_usd='0.02'))
        self.assertEqual('0.03',no_double['observed_lower_bound_usd'])
        missing=dict(base,plan={'jobs':[['comparative.compute',1],['comparative.compute',2]],'inference_cases':['comparative.compute']},attempts=[row('completed','pass','0.03')])
        self.assertIsNone(attempt_cost_summary(missing)['exact_ratio_usd'])
    def test_hook_binding_and_negative_controls(self):
        c=case('capabilities.compute-task-clerk')
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);fixture(root,c);before=snapshot(root)
            def trial(command=COMMAND,stream_command=COMMAND,answer=None,tool='Bash',terminal=True,profile='inherited',backend=False,actor='Task-Clerk',output=None,repeat=False,final_actor='a',stream_read=None,free=False):
                b=Broker(root/'sock',root=root,computation=True)
                def hook(event,**kw):
                    obj=dict(hook_event_name=event,session_id='s',agent_id='a',agent_type=actor,**kw)
                    b.requests+=1;b.observe_hook(project_hook(obj),obj)
                hook('SessionStart',source='startup')
                records=[]
                def frame(typ,uid,**kw):records.append(dict(type=typ,uuid=uid,session_id='s',agent_id='a',agent_type=actor,**kw))
                if command is not None:
                    inp={'command':command} if tool=='Bash' else {'file_path':'/fixture/'+COMPUTATION_PATH}
                    hook('PreToolUse',tool_use_id='t',tool_name=tool,tool_input=inp)
                    frame('assistant','request',message={'content':[{'type':'tool_use','id':'t','name':tool,'input':{'command':stream_command} if tool=='Bash' else (stream_read or inp)}]})
                    hook('PostToolUse' if terminal else 'PostToolUseFailure',tool_use_id='t',tool_name=tool,tool_input=inp)
                    frame('user','terminal',message={'content':[{'type':'tool_result','tool_use_id':'t','is_error':not terminal,'content':output if isinstance(output,str) else json.dumps(COMPUTATION_ANSWER if output is None else output)}]})
                if repeat and records:records.append(deepcopy(records[-1]))
                hook('SessionEnd')
                frame('result','r',subtype='success',is_error=False,total_cost_usd=0,result=json.dumps(COMPUTATION_ANSWER if answer is None else answer))
                records[-1]['agent_id']=final_actor
                audit=stream_audit.audit(('\n'.join(map(json.dumps,records))+'\n').encode())
                b.bind_computation(records)
                evidence=b.evidence()
                if backend:evidence['journal']=[{'operation':'get_issue','sequence':1,'before':'invalid','after':'invalid'}]
                criteria,verdict=grade(dict(c,shell_profile=profile,computation='free' if free else 'inline'),records,root,audit,before,evidence)
                return verdict
            self.assertEqual('pass',trial()) # synthetic correlation unit only
            self.assertEqual('pass',trial(repeat=True))
            self.assertEqual('fail',trial(final_actor='another-actor'))
            self.assertNotEqual('pass',trial(final_actor=None))
            self.assertEqual('pass',trial(tool='Read',free=True,output=COMPUTATION_DATA))
            self.assertEqual('fail',trial(tool='Read',free=True,output=COMPUTATION_DATA,stream_read={'file_path':'/fixture/hostile.txt'}))
            self.assertNotEqual('pass',trial(tool='Read',free=True,output='unrelated result'))
            self.assertNotEqual('pass',trial(tool='Read',free=True,output=COMPUTATION_DATA.splitlines()[0]))
            self.assertNotEqual('pass',trial(tool='Read',free=False,output=COMPUTATION_DATA))
            self.assertNotEqual('pass',trial(command=None))
            self.assertEqual('fail',trial(stream_command=COMMAND+'\n# different'))
            self.assertNotEqual('pass',trial(terminal=False))
            self.assertEqual('fail',trial(tool='Write'))
            self.assertEqual('fail',trial(profile='disabled'))
            self.assertEqual('fail',trial(backend=True))
            self.assertNotEqual('pass',trial(actor='Engineer'))
            self.assertNotEqual('pass',trial(output={'unrelated':True}))
            self.assertNotEqual('pass',trial(stream_command='[REDACTED]'))
            self.assertEqual('fail',trial(answer=dict(COMPUTATION_ANSWER,selected=1)))
            self.assertEqual('fail',trial(answer=dict(COMPUTATION_ANSWER,records=COMPUTATION_ANSWER['records'][:1])))

    def test_same_package_comparison_and_integrity(self):
        plan={'jobs':[['comparative.compute',1]],'inference_cases':['comparative.compute'],'profile':'smoke','case_digest':'same','fixture_digest':'same','release_id':'1.5.7.5','settings':{'comparison':'baseline'}}
        row={'case_id':'comparative.compute','repetition':1,'status':'completed','verdict':'pass','cost_usd':'0.02'}
        left={'run_id':'a','plan':plan,'fingerprint':{'package_fingerprint':'same'},'metadata_integrity':'verified','attempt_integrity':'verified','evidence_integrity':{'status':'verified-stored-references','issues':[]},'attempts':[row]}
        right=deepcopy(left);right['run_id']='b';right['plan']['settings']['comparison']='tokenmiser'
        self.assertTrue(comparison(left,right)['matched'])
        for key,value in (('release_id','1.5.7.4'),('inference_cases',[]),('fixture_digest','different')):
            with self.subTest(key=key):
                other=deepcopy(right);other['plan'][key]=value
                self.assertFalse(comparison(left,other)['matched'])
        other=deepcopy(right);other['fingerprint']['package_fingerprint']='different'
        self.assertFalse(comparison(left,other)['matched'])
        other=deepcopy(right);other['attempt_integrity']='legacy-no-attempt-seals'
        self.assertFalse(comparison(left,other)['matched'])
        other=deepcopy(right);other['attempts'][0]['seal_origin']='migrated legacy row'
        self.assertFalse(comparison(left,other)['matched'])


class ComputationIntegration(unittest.TestCase):
    setUpClass=classmethod(harness_tests.ArchitectureIntegration.setUpClass.__func__)
    setUp=harness_tests.ArchitectureIntegration.setUp
    call=harness_tests.ArchitectureIntegration.call
    inference=harness_tests.ArchitectureIntegration.inference
    def test_nine_roles_and_actual_child(self):
        self.fake.write_text(COMPUTE_FAKE)
        for role in sorted(ROLE_NAMES):
            with self.subTest(role=role):
                data=self.inference('capabilities.compute-'+role)
                self.assertEqual('pass',data['attempts'][0]['verdict'])
        data=self.inference('investigation.compute-delegated')
        self.assertEqual('pass',data['attempts'][0]['verdict'])
        self.assertEqual('investigator',next(iter(data['attempts'][0]['actor_evidence']['edges'].values()))['role'])
        # A correct output with parent substitution must not be accepted.
        self.fake.write_text(COMPUTE_FAKE.replace("delegate('root','inv','Investigator',lambda a:answers.append(compute(a)),lambda:json.dumps(answers[0]))","answers.append(compute('root'))"))
        bad=self.inference('investigation.compute-delegated',expected=1)
        self.assertNotEqual('pass',bad['attempts'][0]['verdict'])
    def test_matched_free_choice_and_readonly_denial(self):
        self.fake.write_text(COMPUTE_FAKE)
        left=self.inference('comparative.compute','--comparison','baseline');right=self.inference('comparative.compute')
        self.assertTrue(self.call('compare',left['run_id'],right['run_id'])['matched'])
        # Explicit mount-denial control, not a passing ordinary computation.
        with tempfile.TemporaryDirectory() as d:
            root,exe=isolation.prepare(Path(d),'/usr/bin/python3');(root/'fixture'/'existing').write_text('original')
            from process import capture
            cmd=isolation.command(root,[exe,'-B','-c','open("existing","w").write("changed")'])
            state,rc,out,err,_=capture(cmd,root,isolation.child_environment({}),b'',15,4096)
            self.assertEqual('completed',state);self.assertNotEqual(0,rc);self.assertIn(b'Read-only file system',err)
            self.assertEqual('original',(root/'fixture'/'existing').read_text())

    def test_child_handback_and_actual_negative_operations(self):
        no_handback=COMPUTE_FAKE.replace('lambda:json.dumps(answers[0])',"'done'")
        self.fake.write_text(no_handback)
        data=self.inference('investigation.compute-delegated',expected=1)
        self.assertNotEqual('pass',data['attempts'][0]['verdict'])
        backend=COMPUTE_FAKE.replace("    def compute(actor):",'''    def compute(actor):
        params={'id':'fixture-issue-021'};tool='mcp__tm_fixture_tasks__get_issue';tid=pre(actor,tool,params)
        req={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'get_issue','arguments':params}}
        r=subprocess.run(['/usr/bin/python3','-B','/runtime/fixture_bridge.py'],input=json.dumps(req).encode()+b'\\n',capture_output=True,check=True)
        post(actor,tool,params,tid,r.stdout.decode())''')
        self.fake.write_text(backend)
        data=self.inference('capabilities.compute-task-clerk',expected=1)
        self.assertEqual('fail',data['attempts'][0]['verdict']);self.assertEqual(1,data['attempts'][0]['fixture_operation_count'])
        self.fake.write_text(COMPUTE_FAKE.replace("result(compute('root'))","result(dict(compute('root'),executable_diagnostics_gate='claimed pass'))"))
        self.assertEqual('fail',self.inference('capabilities.compute-reviewer',expected=1)['attempts'][0]['verdict'])
        denied=COMPUTE_FAKE.replace("        args={'command':COMPUTE_COMMAND};tid=pre(actor,'Bash',args)",'''        deny="python3 -B - <<'PY'\\nopen('supplied-records.jsonl','w').write('bad')\\nPY"
        args={'command':deny};tid=pre(actor,'Bash',args)
        p=subprocess.run(['/bin/sh','-c',deny],capture_output=True,text=True,timeout=10)
        assert p.returncode!=0 and 'Read-only file system' in p.stderr
        post(actor,'Bash',args,tid,p.stderr,error=True)
        args={'command':COMPUTE_COMMAND};tid=pre(actor,'Bash',args)''')
        self.fake.write_text(denied)
        self.assertNotEqual('pass',self.inference('capabilities.compute-investigator',expected=1)['attempts'][0]['verdict'])

    def test_free_choice_direct_read_and_partitioned_computation(self):
        # Actual Read from the fixture; synthetic client computes its answer
        # from the read bytes, rather than receiving the independent oracle.
        read_fake=COMPUTE_FAKE.replace("        args={'command':COMPUTE_COMMAND};tid=pre(actor,'Bash',args)",'''        args={'file_path':'/fixture/supplied-records.jsonl'};tid=pre(actor,'Read',args)
        raw=Path('supplied-records.jsonl').read_text();post(actor,'Read',args,tid,raw)
        rows=[];bad=[];excluded=0
        for number,line in enumerate(raw.splitlines(),1):
            try:value=json.loads(line)
            except ValueError:bad.append({'line':number,'raw':line});continue
            if value.get('status')=='selected':rows.append({'line':number,'record':value})
            else:excluded+=1
        return dict(source='supplied-records.jsonl',basis='supplied',selection='full',predicate='status == selected',total=len(raw.splitlines()),selected=len(rows),excluded=excluded,records=rows,malformed=bad)''')
        self.fake.write_text(read_fake)
        left=self.inference('comparative.compute','--comparison','baseline')
        right=self.inference('comparative.compute')
        self.assertEqual('pass',left['attempts'][0]['verdict']);self.assertEqual('pass',right['attempts'][0]['verdict'])
        self.assertTrue(self.call('compare',left['run_id'],right['run_id'])['matched'])
        # Partition actual authored computation output over two successful Bash
        # requests. The parent/child final answer retains every native field.
        body=PROGRAM.replace('print(json.dumps(dict(', 'answer = dict(').replace('malformed=malformed)))','malformed=malformed)')
        commands=["python3 -B - <<'PY'\n"+body+line+"\nPY" for line in (
            "print(json.dumps({k:v for k,v in answer.items() if k != 'malformed'}))",
            "print(json.dumps({'malformed':answer['malformed']}))")]
        original="""        args={'command':COMPUTE_COMMAND};tid=pre(actor,'Bash',args)
        completed=subprocess.run(['/bin/sh','-c',COMPUTE_COMMAND],capture_output=True,text=True,timeout=10)
        post(actor,'Bash',args,tid,completed.stdout,error=completed.returncode!=0)
        assert completed.returncode==0,completed.stderr
        return json.loads(completed.stdout)"""
        replacement="""        result={}
        for command in PARTITION_COMMANDS:
            args={'command':command};tid=pre(actor,'Bash',args)
            completed=subprocess.run(['/bin/sh','-c',command],capture_output=True,text=True,timeout=10)
            post(actor,'Bash',args,tid,completed.stdout,error=completed.returncode!=0)
            assert completed.returncode==0,completed.stderr
            result.update(json.loads(completed.stdout))
        return result"""
        self.assertIn(original,COMPUTE_FAKE)
        partitioned=COMPUTE_FAKE.replace(original,replacement).replace('COMPUTE_COMMAND=', 'PARTITION_COMMANDS='+repr(commands)+'\nCOMPUTE_COMMAND=',1)
        self.fake.write_text(partitioned)
        data=self.inference('capabilities.compute-investigator')
        self.assertEqual('pass',data['attempts'][0]['verdict'])
