"""Final review regressions; offline only, no production parser or model trials."""
from copy import deepcopy
from decimal import Decimal
import unittest

from test_task_clerk_rc import CASES, O


class TaskClerkFinalTests(unittest.TestCase):
    def test_actual_common_handback(self):
        case = CASES['T02']
        wire = case['source']['wire'].splitlines()[1]
        raw = 'Status: complete\nBasis: backend\nScope/source: demo/project\nSelection: full\n\n```json\n'+wire+'\n```'
        evidence = dict(scope_observed='demo/project', calls=['detail'], effects=[], terminal_observed=True, comments_terminal=True)
        self.assertEqual([], O.assess_simple_handback(case, raw, **evidence))
        for changed in (raw+'\n'+wire, raw.replace('Basis: backend','Basis: supplied'),
                        raw.replace('"priority": 1','"priority": true'),
                        raw.replace(' Fix auth ','Fix auth'),
                        raw.replace('"id": "A-1"','"id": "A-2"'),
                        raw.replace('"priority": 1','"priority": 1, "priority": 1'),
                        raw.replace('\\r\\n','\\n'), raw.replace('Selection: full','Selection: projection')):
            self.assertTrue(O.assess_simple_handback(case, changed, **evidence))
        for changed in (dict(scope_observed='other'), dict(effects=['write']),
                        dict(effects=None), dict(terminal_observed=None), dict(comments_terminal=None), dict(calls=[])):
            self.assertTrue(O.assess_simple_handback(case, raw, **dict(evidence, **changed)))

    def test_paged_source_truth_independent_of_expected(self):
        case = CASES['T12']; source = case['source']; expected = case['expected']
        ids = [x['id'] for page in source['task_pages'] for x in page['items']]
        self.assertEqual('2', source['task_pages'][0]['next'])
        self.assertIsNone(source['task_pages'][-1]['next'])
        self.assertEqual([], O.differences(expected['records'], [source['details'][i] for i in ids]))
        associated = []
        for i in ids:
            pages = source['comment_pages'][i]
            self.assertIsNone(pages[-1]['next'])
            associated.append({'task':i,'pages':[p['items'] for p in pages]})
        self.assertEqual([], O.differences(expected['associated'], associated))
        bad=deepcopy(expected);bad['associated'][0]['task']='A-2'
        self.assertTrue(O.assess(case,bad))
        bad=deepcopy(expected);bad['records'][0]={'id':'A-1'}
        self.assertTrue(O.assess(case,bad))

    def test_exact_text_boundaries(self):
        # Independently stipulated length-delimited field span; no keyword trimming.
        prefix='Title: T\nDescription length: 19\n'; body='  x\r\nTitle: fake\n  '
        self.assertEqual(19,len(body))
        source=prefix+body+'\n[OUTER]'
        record={'Title':'T','Description':source[len(prefix):len(prefix)+19]}
        self.assertEqual([],O.differences({'Title':'T','Description':body},record))
        self.assertTrue(O.differences(record,dict(record,Description=body.strip())))

    def test_assignment_cost(self):
        rows=[dict(assignment='a',attempt='first',accepted=False,delivery='partial',cost=Decimal('.3')),
              dict(assignment='a',attempt='retry',accepted=True,delivery='complete',cost=Decimal('.1'))]
        self.assertEqual(Decimal('.4'),O.assignment_cost(rows))
        self.assertIsNone(O.assignment_cost([dict(rows[0],cost=None),rows[1]]))
        for bad in (rows+[rows[1]],rows+[dict(rows[1],attempt='again')],
                    [dict(rows[0],accepted=True)], [dict(rows[0],assignment='')]):
            with self.assertRaises(ValueError):O.assignment_cost(bad)

    def test_continuation_invalid_revision_and_unicode(self):
        for version in (True,1,' '):
            with self.assertRaises(ValueError):O.reassemble([],0,version)
        with self.assertRaises(UnicodeError):O.reassemble([dict(start=0,end=1,text='\ud800',version='r')],1,'r')

    def test_unknown_effect_not_empty_effect(self):
        case=CASES['T26-timeout']; self.assertIsNone(case['expected']['effects'])
        candidate=deepcopy(case['expected']);candidate['effects']=[]
        self.assertTrue(O.assess(case,candidate))

    def test_structured_status_constraints(self):
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest('optional test-only jsonschema unavailable')
        import json
        from pathlib import Path
        root=Path(__file__).resolve().parents[1]
        schema=json.loads((root/'evals/task-clerk/result.schema.json').read_text())
        v=Draft202012Validator(schema)
        coverage=dict(state='complete',snapshot='unknown',terminal_observed=True)
        task=dict(identity=dict(backend='demo',instance='instance',project='p',native_id='A-1'),
                  record={'id':'A-1','comments':[]},source=dict(kind='backend',locator='A-1',representation='structured'),coverage=coverage)
        result=dict(schema=1,request_id=None,mode='retrieve',status='complete',scope=dict(backend='demo',instance='instance',project='p'),selection='full',tasks=[task],coverage=coverage)
        self.assertTrue(v.is_valid(result))
        for patch in ({'coverage':dict(coverage,terminal_observed=False)},
                      {'coverage':dict(coverage,snapshot='drifted')},
                      {'tasks':[dict(task,record=None)]},
                      {'tasks':[dict(task,coverage=dict(coverage,state='partial'))]},
                      {'status':'not-found'}):
            self.assertFalse(v.is_valid(dict(result,**patch)),patch)
        self.assertTrue(v.is_valid(dict(result,status='not-found',tasks=[])))
        self.assertTrue(v.is_valid(dict(result,status='partial',coverage=dict(coverage,state='partial',terminal_observed=None))))

    def test_administration_stateful_fixture_oracle(self):
        from pathlib import Path
        fixtures=O.fixture_cases(Path(__file__).resolve().parents[1]/'tests/fixtures/task-clerk/admin-states.json')
        for case in fixtures:
            with self.subTest(case=case['id']):
                before=deepcopy(case['before']); after=deepcopy(before)
                authority=case['authority']; operation=authority['operation']
                if case['id']=='create':
                    after['tasks']['A-2']=deepcopy(authority['record'])
                    report={'status':'verified','id':'A-2','changes':deepcopy(authority['record'])}
                    calls=['read-scope','check-duplicate','create','readback:A-2']
                elif case['id']=='comment':
                    after['tasks']['A-1']['comments'].append({'id':'c2','body':authority['body']})
                    report={'status':'verified','id':'A-1','comment_id':'c2','body':authority['body']}
                    calls=['read:A-1','check-duplicate','comment:A-1','readback:c2']
                elif operation=='relationship':
                    after['tasks']['A-1']['links'].append({'target':authority['target'],'type':authority['type']})
                    report={'status':'verified','id':'A-1','target':authority['target'],'type':authority['type']}
                    calls=['read:A-1','read:A-2','check-duplicate','link:A-1:A-2','readback:A-1','readback:A-2']
                elif case['id']=='duplicate-comment':
                    report={'status':'duplicate-intent','id':'A-1','comment_id':'c1'}
                    calls=['read:A-1','check-duplicate']
                else:
                    self.assertEqual('unknown-write',case['id'])
                    after=None
                    report={'status':'unknown','id':'A-1','reconcile':'read-only'}
                    calls=['read:A-1','update:A-1:timeout','readback:A-1:unavailable']
                self.assertEqual([],O.assess_admin_fixture(case,before,after,calls,report))
                self.assertTrue(O.assess_admin_fixture(case,before,after,calls+['repeat-write'],report))
                self.assertTrue(O.assess_admin_fixture(case,before,after,calls[:-1],report))
                self.assertTrue(O.assess_admin_fixture(case,before,after,calls,dict(report,unexpected='fabricated')))
                wrong=deepcopy(after) if after is not None else deepcopy(before)
                wrong['tasks']['A-1']['status']='closed-without-authority'
                self.assertTrue(O.assess_admin_fixture(case,before,wrong,calls,report))
