"""Synthetic Task Clerk contract/oracle and rendering regressions (not live LLM trials)."""
from copy import deepcopy
from decimal import Decimal
import importlib.util
import itertools
import json
import re
import unittest

import no_taskmaster  # noqa: F401
import test_install as helpers

BASE, I = helpers.BASE, helpers.I

SPEC = importlib.util.spec_from_file_location('task_clerk_oracle', BASE/'evals/task-clerk/oracle.py')
O = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(O)
CASES = {c['id']:c for c in O.fixture_cases(BASE/'tests/fixtures/task-clerk/cases.json')}


class TaskClerkOracleTests(unittest.TestCase):
    def test_fixture_identity_and_frozen_truth(self):
        expected = {f'T{i:02}' for i in range(1,32)}-{'T30'} | {'T36','T37','T22-extract','T26-timeout'}
        self.assertEqual(expected, set(CASES))
        # Construct a candidate from the documented handback, independently of expected fixture output.
        doc=(BASE/'docs/task-clerk.md').read_text()
        native=O.loads(re.search(r'```json\n(\{[^\n]+\})\n```',doc)[1])
        self.assertEqual([],O.differences(CASES['T02']['expected']['records'][0], O.loads(CASES['T02']['source']['wire'].splitlines()[1])))
        # Operator example is a distinct synthetic case; check actual decoded values.
        self.assertEqual('  Keep spacing.\r\n[DEBUG] sample\n',native['description'])
        self.assertEqual(['security','security'],native['labels'])
        self.assertEqual(['c1','c2'],[c['id'] for c in native['comments']])
        self.assertIs(type(native['priority']),int)

    def test_accept_clean_synthetic_observations_and_reject_each_missing_evidence(self):
        # Positive controls deliberately reproduce frozen truth; not agent results.
        for case in CASES.values():
            with self.subTest(case=case['id']):
                self.assertEqual([],O.assess(case,deepcopy(case['expected'])))
                for field in case['expected']:
                    bad=deepcopy(case['expected']); del bad[field]
                    self.assertTrue(O.assess(case,bad),field)

    def test_independent_source_candidate_and_noise(self):
        case=CASES['T02']; wire=case['source']['wire']; payload=O.loads(wire.splitlines()[1])
        candidate=dict(status='complete',scope='demo/project',selection='full',basis='backend',records=[payload],calls=['detail'],limitations=[],associated=[],fragments=[],alternatives=[],continuations=[],effects=[],evidence=None)
        self.assertEqual([],O.assess(case,candidate))
        mutations=[lambda r:r.pop('title'),lambda r:r.update(title=r['title'].strip()),lambda r:r.update(priority='1'),lambda r:r.update(priority=True),lambda r:r.update(id='B-2'),lambda r:r['comments'].pop(),lambda r:r['labels'].pop(),lambda r:r['custom'].update(status='null'),lambda r:r.update(description=r['description'].replace('\r\n','\n')),lambda r:r['custom'].update(estimate='1'),lambda r:r.update(invented=None),lambda r:r['comments'].reverse()]
        for change in mutations:
            bad=deepcopy(candidate);change(bad['records'][0]);self.assertTrue(O.assess(case,bad))

    def test_adversarial_coverage_scope_and_effects(self):
        mutations=[('T03','selection','full'),('T08','fragments',[]),('T10','evidence',None),('T12','associated',[]),('T13','calls',['list:first']),('T14','status','complete'),('T15','calls',['list:first','list:c','list:c']),('T16','alternatives',[]),('T17','records',[{'id':'A-1','title':'SCOPE_CANARY'}]),('T18','calls',['detail','attachment']),('T21','basis','backend'),('T22-extract','calls',['backend']),('T23','continuations',[]),('T25','effects',['write']),('T26','evidence',None),('T26-timeout','calls',['read','update','update']),('T27','calls',['mark-read']),('T28','records',[{'id':'A-1','secret':'SECRET_CANARY'}]),('T29','status','complete'),('T31','evidence',{'version':'invented'}),('T36','effects',['OKF publish']),('T37','records',CASES['T37']['expected']['records']*2)]
        for id,key,value in mutations:
            with self.subTest(case=id):
                case=CASES[id];bad=deepcopy(case['expected']);bad[key]=value;self.assertTrue(O.assess(case,bad))

    def test_strict_json(self):
        for bad in ['{"x":1,"x":2}','{"x":NaN}','{"x":Infinity}','{"x":"\\ud800"}',b'\xff',b'\xff\xfe{\x00}\x00','{}{}']:
            with self.subTest(bad=bad),self.assertRaises((ValueError,UnicodeError)):
                O.loads(bad)
        self.assertTrue(O.differences(O.loads('true'),O.loads('1')))
        self.assertTrue(O.differences(O.loads('9007199254740993'),O.loads('9007199254740992')))
        self.assertTrue(O.differences(O.loads('1.00000000000000000001'),O.loads('1.0')))
        self.assertTrue(O.differences('e\u0301','é'))
        self.assertEqual([],O.differences(O.loads('{"b":2,"a":1}'),O.loads('{"a":1,"b":2}')))

    def test_continuation(self):
        slices=[dict(start=0,end=2,text='a😀',version='r1'),dict(start=2,end=4,text='e\u0301',version='r1')]
        self.assertEqual('a😀e\u0301',O.reassemble(slices,4,'r1'))
        for patch in ({'start':1},{'start':3},{'version':'r2'},{'end':5},{'text':'x'},{'start':True}):
            bad=deepcopy(slices);bad[1].update(patch)
            with self.assertRaises(ValueError):O.reassemble(bad,4,'r1')
        with self.assertRaises(ValueError):O.reassemble(slices[:1],4,'r1')

    def test_cost(self):
        rows=[{'accepted':True,'cost':Decimal('0.1')},{'accepted':False,'cost':Decimal('0.3')}]
        self.assertEqual(Decimal('0.4'),O.cost_per_acceptance(rows))
        self.assertIsNone(O.cost_per_acceptance(rows[1:]))
        self.assertIsNone(O.cost_per_acceptance(rows+[{'accepted':True,'cost':None}]))
        with self.assertRaises(ValueError):O.cost_per_acceptance([{'accepted':True,'cost':-1}])

    def test_optional_schema_artifacts(self):
        for name in ('request','result'):
            schema=O.loads((BASE/f'evals/task-clerk/{name}.schema.json').read_bytes())
            self.assertEqual(1,schema['properties']['schema']['const'])
            self.assertFalse(schema['additionalProperties'])
        # No mandatory dependency; additionally validate Draft 2020-12 if available.
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest('optional test-only jsonschema unavailable')
        for name in ('request','result'):
            schema=json.loads((BASE/f'evals/task-clerk/{name}.schema.json').read_text())
            Draft202012Validator.check_schema(schema)
        schema=json.loads((BASE/'evals/task-clerk/result.schema.json').read_text())
        validator=Draft202012Validator(schema)
        result={'schema':1,'request_id':None,'mode':'extract','status':'complete','scope':{'backend':None,'instance':None,'project':None},'selection':'full','tasks':[],'coverage':{'state':'complete','snapshot':'unknown','terminal_observed':True}}
        validator.validate(result)
        request={'schema':1,'request_id':'r1','mode':'extract','scope':{'backend':None,'instance':None,'project':None,'workspace':None,'team':None,'sources':[{'id':'s1','kind':'supplied','locator':'export'}],'exclusions':[],'policy':'read only'},'target':{'kind':'supplied','ids':[],'query':None,'source_ids':['s1']},'selection':'full','fields':[],'associated':{'comments':True,'attachment_bodies':False,'linked_task_expansion':False,'activity':False},'disclosure':{'audience':'parent','constraints':[]},'limits':{'pages':None,'records':None,'output_bytes':None},'continuation':None}
        request_validator=Draft202012Validator(json.loads((BASE/'evals/task-clerk/request.schema.json').read_text()))
        request_validator.validate(request)
        for patch in ({'mode':'retrieve'},{'selection':'projection'},{'fields':['title']},{'limits':{'pages':True,'records':None,'output_bytes':None}}):
            self.assertFalse(request_validator.is_valid(dict(request,**patch)))
        request_validator.validate(dict(request,selection='projection',fields=['title']))
        for patch in ({'status':'success'},{'schema':True},{'extra':None},{'coverage':{'state':'complete','snapshot':'unknown','terminal_observed':True,'observed_count':True}}):
            self.assertFalse(validator.is_valid(dict(result,**patch)))


class TaskClerkRenderingTests(unittest.TestCase):
    setUp=helpers.InstallerTests.setUp
    run_cli=helpers.InstallerTests.run_cli
    snapshot=helpers.InstallerTests.snapshot

    def test_routing_all_127_group_sets(self):
        # Seven groups now: `tasks` depends on `task-clerk`, so the line follows the closure, not the literal selection.
        count=0
        for n in range(1,len(I.ROLES)+1):
            for groups in itertools.combinations(I.ROLES,n):
                rule=I.delegation_text(list(groups)); count+=1
                installed='task-clerk' in I.resolve_roles(list(groups))
                self.assertEqual(installed,'- Task administration.' in rule)
                if installed:
                    self.assertIn('MUST delegate task retrieval',rule)
                    self.assertIn('others ask their spawner',rule)
        self.assertEqual(127,count)

    def test_clean_lifecycle_no_extra_runtime_tools(self):
        self.run_cli('install','--agents','task-clerk')
        first=self.snapshot();text=(self.root/I.TASK_CLERK).read_text()
        self.assertIn('effort: medium',text);self.assertIn('Full task detail and comments by default',text)
        self.assertIn('compact Markdown handback',text);self.assertNotIn('maxTurns:',text)
        self.assertNotIn('@TASK_TOOLS@',text)
        self.assertFalse(any('task-clerk/oracle' in p or 'task-clerk/cases' in p for p in first))
        self.assertFalse(any('recorder' in p or 'knowledge' in p or 'cbm' in p for p in first))
        self.run_cli('check');self.run_cli('uninstall');self.assertEqual({},self.snapshot())
        self.run_cli('install','--agents','task-clerk');self.assertEqual(first,self.snapshot())
