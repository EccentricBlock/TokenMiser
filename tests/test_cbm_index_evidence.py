"""Operator example tests; status/list effects mocked, not live native observations."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('cbm_index_evidence', BASE/'examples/cbm_index_evidence.py')
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)


class IndexEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.harness = self.root/'harness'; self.container = self.harness/'repos'
        self.a = self.container/'backend/common/auth'; self.b = self.container/'frontend/web'
        for p in (self.a,self.b): p.mkdir(parents=True); (p/'.git').mkdir()
        self.plan = {'schema':1,'harness':str(self.harness),'container':str(self.container),
                     'projects':E.rows(self.container,[str(self.b),str(self.a)])}

    def test_name_collision_case_overlap_and_escape_are_refused(self):
        for roots in ([self.container/'a-b/c',self.container/'a/b-c'],[self.container/'A',self.container/'a'],
                      [self.a,self.a/'nested'],[self.a,self.a],[self.container],[self.root/'elsewhere']):
            with self.subTest(roots=roots),self.assertRaises(ValueError): E.rows(self.container,list(map(str,roots)))
        self.assertEqual(['backend-common-auth','frontend-web'],[r['name'] for r in self.plan['projects']])

    def test_plan_uses_discovery_and_never_indexes(self):
        # Mock the subprocess boundary; separate trusted CLI tests exercise real discovery.
        good={'exit_code':0,'stdout':json.dumps({'roots':[str(self.a),str(self.b)],'errors':[]}), 'stderr':''}
        with patch.object(E,'record',return_value=good) as run:
            p=E.make_plan(self.harness,self.container)
            self.assertEqual(self.plan['projects'],p['projects']); run.assert_called_once_with(['discover',str(self.container)])
        for reply in ({'roots':[str(self.a)],'errors':['denied']},{'roots':[],'errors':[]}):
            with patch.object(E,'record',return_value=dict(good,stdout=json.dumps(reply))),self.assertRaises(ValueError): E.make_plan(self.harness,self.container)

    def test_status_observation_preserves_failures_and_no_resubmission(self):
        def reply(args):
            if args[0]=='projects': return {'exit_code':0,'stdout':'{}','stderr':''}
            if str(self.a) in args:
                return {'exit_code':0,'stdout':json.dumps({'result':{'structuredContent':{'status':'succeeded'}}}),'stderr':''}
            return {'exit_code':1,'stdout':'','stderr':'native error'}
        dest=self.root/'evidence.jsonl'
        with patch.object(E,'record',side_effect=reply) as run:
            self.assertEqual(1,E.observe(self.plan,dest))
            calls=[c.args[0] for c in run.call_args_list]
            self.assertEqual(['index-status','index-status','projects'],[c[0] for c in calls])
            self.assertIn('--name=backend-common-auth',calls[0]); self.assertIn('--result-only',calls[0])
            self.assertIn('--name=frontend-web',calls[1])
            with self.assertRaises(FileExistsError): E.observe(self.plan,dest)
            self.assertEqual(3,run.call_count)
        data=[json.loads(x) for x in dest.read_text().splitlines()]
        self.assertEqual('succeeded',data[1]['reported_state']); self.assertIsNone(data[2]['reported_state'])
        self.assertEqual('native error',data[2]['command']['stderr']); self.assertFalse(data[-1]['identity_membership_freshness_coverage_verified'])
        self.assertEqual(0o600, dest.stat().st_mode & 0o777)

    def test_missing_root_and_invalid_plan_or_output_do_not_trigger_index(self):
        self.b.rename(self.container/'moved')
        result={'exit_code':0,'stdout':json.dumps({'result':{'content':[{'type':'text','text':'{"state":"succeeded"}'}]}}),'stderr':''}
        dest=self.root/'stale.jsonl'
        with patch.object(E,'record',return_value=result) as run:
            self.assertEqual(1,E.observe(self.plan,dest)); self.assertEqual(2,run.call_count)
            for plan,output in [(dict(self.plan,projects=[{'root':str(self.a),'name':'wrong'}]),self.root/'bad'),(self.plan,self.harness/'bad')]:
                with self.assertRaises(ValueError): E.observe(plan,output)
            self.assertEqual(2,run.call_count)
        self.assertIn('source root missing',dest.read_text()); self.assertFalse((self.harness/'bad').exists())

    def test_state_does_not_infer_success_from_ambiguous_or_failed_payload(self):
        for payload in ({'state':'succeeded','status':'running'},{'result':'succeeded'},{'state':True},['succeeded']):
            self.assertIsNone(E.reported_state({'exit_code':0,'stdout':json.dumps({'result':{'structuredContent':payload}})}))
        self.assertIsNone(E.reported_state({'exit_code':1,'stdout':'{"result":{"structuredContent":{"state":"succeeded"}}}'}))

    def test_replaced_checkout_in_v2_plan_is_not_queried(self):
        good = {'exit_code':0,'stdout':json.dumps({'roots':[str(self.a),str(self.b)],'errors':[]}), 'stderr':''}
        with patch.object(E,'record',return_value=good): plan = E.make_plan(self.harness,self.container)
        self.a.rename(self.container/'old')
        self.a.mkdir(); (self.a/'.git').mkdir()
        dest = self.root/'replaced.jsonl'
        with patch.object(E,'record',return_value=good) as run:
            self.assertEqual(1,E.observe(plan,dest))
            self.assertEqual(2,run.call_count)
        data=[json.loads(x) for x in dest.read_text().splitlines()]
        self.assertFalse(data[1]['checkout_identity_stable']); self.assertIsNone(data[1]['command'])
        self.assertIn('plan_sha256',data[0])

    def test_membership_requires_recognised_page_and_no_conflicts(self):
        def reply(payload, code=0):
            return {'exit_code':code,'stdout':json.dumps({'result':{'structuredContent':payload}}),'stderr':''}
        clean=[{'name':r['name'],'repo_path':r['root']} for r in self.plan['projects']]
        for i,(listing,expected) in enumerate([({'projects':clean},0),({'projects':clean[:1]},1),
                ({'projects':[dict(clean[0],repo_path='/wrong'),clean[1]]},1),
                ({'projects':clean+[clean[0]]},1),({},1)]):
            with patch.object(E,'record',side_effect=lambda args, listing=listing: reply(listing if args[0]=='projects' else {'state':'succeeded'})):
                self.assertEqual(expected,E.observe(self.plan,self.root/f'membership-{i}.jsonl'))
        self.assertEqual('failed',E.reported_state(reply({'state':'failed','error':'fixture'},1)))
        self.assertIsNone(E.reported_state(reply({'state':'succeeded'},1)))

    def test_contradictory_or_duplicate_native_payload_rejected(self):
        raw = '{"result":{"structuredContent":{"state":"failed","state":"succeeded"}}}'
        self.assertIsNone(E.reported_state({'exit_code':0,'stdout':raw}))
        raw = json.dumps({'result': {'structuredContent': {'state':'succeeded'}, 'content':[{'type':'text','text':json.dumps({'state':'failed'})}]}})
        self.assertIsNone(E.reported_state({'exit_code':0,'stdout':raw}))

    def test_timeout_does_not_continue_native_calls(self):
        dest=self.root/'timeout.jsonl'
        with patch.object(E,'record',return_value={'exit_code':None,'timed_out':True,'stdout':'','stderr':''}) as run:
            self.assertEqual(1,E.observe(self.plan,dest)); self.assertEqual(1,run.call_count)
        data=[json.loads(x) for x in dest.read_text().splitlines()]
        self.assertIsNone(data[2]['command']); self.assertTrue(data[-1]['stopped_after_timeout'])

    def test_v2_discovery_mismatch_refused_before_calls(self):
        good={'exit_code':0,'stdout':json.dumps({'roots':[str(self.a),str(self.b)],'errors':[]}), 'stderr':''}
        with patch.object(E,'record',return_value=good): plan=E.make_plan(self.harness,self.container)
        plan['projects'].pop()
        with patch.object(E,'record') as run, self.assertRaises(ValueError):
            E.observe(plan,self.root/'invalid.jsonl')
        run.assert_not_called()

    def test_pagination_native_root_path_and_conflicting_alias(self):
        def response(payload, code=0):
            return {'exit_code':code,'stdout':json.dumps({'result':{'structuredContent':payload}}),'stderr':''}
        clean=[{'name':r['name'],'root_path':r['root']} for r in self.plan['projects']]
        for i, (first, second, expected) in enumerate([
                ({'projects':clean[:1],'has_more':True,'next_offset':1},{'projects':clean[1:],'has_more':False},0),
                ({'projects':clean[:1],'has_more':True,'next_offset':0},None,1),
                ({'projects':clean[:1],'has_more':True,'next_offset':1},{'projects':clean[1:],'has_more':True,'next_offset':1},1),
                ({'projects':clean[:1],'has_more':True,'next_offset':1},None,1),
                ({'projects':[dict(clean[0],repo_path='/wrong'),clean[1]],'has_more':False},None,1),
                ({'projects':[dict(clean[0],root_path='/wrong'),clean[1]],'has_more':False},None,1)]):
            def fake(args, first=first, second=second):
                if args[0] != 'projects': return response({'state':'succeeded'})
                if '--offset' not in args: return response(first)
                self.assertEqual('1',args[-1]); return response(second) if second else response({'error':'unsupported'},1)
            dest=self.root/f'pages-{i}.jsonl'
            with patch.object(E,'record',side_effect=fake) as run:
                self.assertEqual(expected,E.observe(self.plan,dest))
                self.assertLessEqual(run.call_count,4)
            data=[json.loads(x) for x in dest.read_text().splitlines()]
            if i == 0:
                self.assertEqual('native-end-reported',data[-1]['pagination'])
                self.assertEqual(2,data[-1]['project_list_pages'])
                self.assertTrue(all(x['root_observation']=='reported-root-match' for x in data if x['kind']=='membership'))
