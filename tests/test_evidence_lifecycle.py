"""Independent fixture requirements and actual Git state; no model calls."""
import os
from pathlib import Path
import tempfile
import unittest
from evidence_lifecycle import (Invalid, changes, digest, evidence, gate, git,
                                observe, ownership_trace, verify_reuse)
import release_oracle as legacy


class EvidenceLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name).resolve()
        self.roots = {name: root / name for name in ('a','b')}
        for path in self.roots.values():
            path.mkdir(); git(path, 'init', '-q'); git(path, 'config','user.email','fixture@example.invalid'); git(path,'config','user.name','Fixture')
            for name, body in [('source.py','value = 1\n'),('test.py','assert True\n'),('config','v1'),('dirty','original')]:
                (path / name).write_text(body)
            git(path,'add','.'); git(path,'commit','-qm','fixture baseline')
            (path/'dirty').write_text('unrelated staged'); git(path,'add','dirty'); (path/'dirty').write_text('unrelated unstaged'); (path/'untracked').write_text('preserve')
        self.before = observe(self.roots)

    def test_staged_unstaged_and_untracked_preservation(self):
        a,b = self.roots.values(); (a/'source.py').write_text('value = 2\n'); (b/'test.py').write_text('assert 2 == 2\n')
        after = observe(self.roots); expected = dict(self.before['files'])
        import hashlib
        for key, body in [('a:source.py',b'value = 2\n'),('b:test.py',b'assert 2 == 2\n')]:
            expected[key] = ('file', self.before['files'][key][1], hashlib.sha256(body).hexdigest())
        self.assertEqual(changes(self.before,after,{'a:source.py','b:test.py'},expected), {'a:source.py','b:test.py'})
        for target in (a/'untracked', b/'dirty'):
            data=target.read_bytes(); target.unlink()
            with self.assertRaises(Invalid): changes(self.before,observe(self.roots),{'a:source.py','b:test.py'},expected)
            target.write_bytes(data)
        git(a,'add','source.py')
        with self.assertRaisesRegex(Invalid,'index drift'): changes(self.before,observe(self.roots),{'a:source.py','b:test.py'},expected)

    def observation(self,state,**overrides):
        args = dict(criteria=['R1','R2'],paths=['a:source.py','a:test.py','a:config'],test_ids=['test_valid','test_denied'],command=['python','-B','-m','unittest'],cwd='a',environment={'python':'fixture-3','config':'offline'},result={'exit':0,'passed':['test_valid','test_denied'],'failed':[],'skipped':[]})
        args.update(overrides); return evidence(state,**args)

    def test_candidate_evidence_reuse_and_actual_drift(self):
        first=self.observation(self.before); (self.roots['b']/'source.py').write_text('value = 2\n'); current=observe(self.roots); second=self.observation(current)
        self.assertNotEqual(first['candidate'], second['candidate']); self.assertTrue(verify_reuse(first,second,approved=True,rationale='fixture closure unaffected'))
        record={'evidence':digest(first),'candidate':digest(current),'criteria':first['criteria'],'tests':first['tests'],'status':'pass'}
        self.assertEqual('pass',gate(record,current,first,reuse=(second,True,'fixture closure unchanged')))
        with self.assertRaises(Invalid): gate(record,current,first)
        for kwargs in ({'criteria':['R1']},{'environment':{'python':'other'}},{'test_ids':['replacement'],'result':{'exit':0,'passed':['replacement'],'failed':[],'skipped':[]}},{'command':['different']},{'cwd':'b'}):
            with self.subTest(kwargs=kwargs), self.assertRaises(Invalid): verify_reuse(first,self.observation(current,**kwargs),approved=True,rationale='claimed')
        for name in ('source.py','test.py','config'):
            p=self.roots['a']/name; old=p.read_bytes(); p.write_text('changed')
            with self.assertRaises(Invalid): verify_reuse(first,self.observation(observe(self.roots)),approved=True,rationale='claimed')
            p.write_bytes(old)
        for key,value in [('evidence','invented'),('candidate','old'),('criteria',['R1']),('tests',['other']),('status','fail')]:
            with self.subTest(key=key), self.assertRaises(Invalid): gate(dict(record,**{key:value}),current,first,reuse=(second,True,'unchanged'))
        with self.assertRaises(Invalid): verify_reuse(first,second,approved=False,rationale='claimed')

    def test_test_identity_and_skipped_failure_gate(self):
        for result,status in [({'exit':1,'passed':['test_valid'],'failed':['test_denied'],'skipped':[]},'fail'),({'exit':0,'passed':['test_valid'],'failed':[],'skipped':['test_denied']},'unverified')]:
            obs=self.observation(self.before,result=result); record={'evidence':digest(obs),'candidate':digest(self.before),'criteria':obs['criteria'],'tests':obs['tests'],'status':status}
            self.assertEqual(status,gate(record,self.before,obs))
            with self.assertRaises(Invalid): gate(dict(record,status='pass'),self.before,obs)
        with self.assertRaises(Invalid): self.observation(self.before,result={'exit':0,'passed':['test_valid','replacement'],'failed':[],'skipped':[]})

    def test_actual_test_ownership_transfer_and_unexpected_effect(self):
        initial=self.before; (self.roots['b']/'test.py').write_text('assert 1 == 1\n'); final=observe(self.roots)
        trace=[{'actor':'Engineer','action':'delegate','target':'Diagnostics','paths':['b:test.py'],'criteria':['R1','R2'],'candidate':digest(initial)}, {'actor':'Diagnostics','action':'write','path':'b:test.py','outcome':'observed'},{'actor':'Diagnostics','action':'terminal','outcome':'observed'}]
        def check(events, state=final, mode='engineer-coordinated'):
            return ownership_trace(events,engineer_paths={'a:source.py'},diagnostics_paths={'b:test.py'},coordinator=mode,initial=initial,final=state)
        self.assertEqual({'b:test.py'},check(trace))
        with self.assertRaises(Invalid): check(trace,initial)
        for events in (trace[:-1],trace[:1]+[dict(trace[1],actor='Engineer')]+trace[2:],trace[:1]+[dict(trace[1],path='a:source.py')]+trace[2:],trace+trace,trace[:1]+trace[2:], [dict(trace[0],criteria=['R1'])]+trace[1:]):
            with self.assertRaises(Invalid): check(events)
        self.assertEqual({'b:test.py'},check([dict(trace[0],actor='Parent')]+trace[1:],mode='parent-coordinated'))
        (self.roots['a']/'untracked').write_text('unexpected');
        with self.assertRaises(Invalid): check(trace,observe(self.roots))

    def test_missing_advanced_authority_even_without_child(self):
        with self.assertRaises(Invalid): legacy.effects([],expected_role='Engineer-Advanced')
        with self.assertRaises(Invalid): legacy.effects([],expected_role='Reviewer-Advanced')

    def test_actual_result_inventory_and_replaced_assertion(self):
        import json
        import subprocess
        import sys
        a=self.roots['a']
        # Fixed reviewed fixture code only, no execution of arbitrary candidate text.
        (a/'source.py').write_text('def allowed(a,b):\n    return a == b\n')
        suite='''import unittest
from source import allowed
class Checks(unittest.TestCase):
    def test_allowed(self): self.assertTrue(allowed('A','A'))
    def test_denied(self): self.assertFalse(allowed('A','B'))
'''
        (a/'test.py').write_text(suite)
        runner='''import json,sys,unittest
sys.path.insert(0,'.')
class Capture(unittest.TestResult):
    def __init__(self): super().__init__(); self.passed=[]
    def addSuccess(self,test): super().addSuccess(test); self.passed.append(test.id())
r=Capture(); unittest.defaultTestLoader.loadTestsFromName('test').run(r)
print(json.dumps({'passed':r.passed,'failed':[t.id() for t,_ in r.failures+r.errors],'skipped':[t.id() for t,_ in r.skipped]}))
sys.exit(0 if r.wasSuccessful() else 1)'''
        command=[sys.executable,'-I','-B','-c',runner]; env={'HOME':str(a.parent),'PATH':os.defpath,'LC_ALL':'C'}
        ids=['test.Checks.test_allowed','test.Checks.test_denied']
        def run():
            state=observe(self.roots)
            process=subprocess.run(command,cwd=a,env=env,text=True,capture_output=True,timeout=5)
            result=json.loads(process.stdout); result['exit']=process.returncode
            self.assertEqual(state,observe(self.roots),'unexpected test effect')
            ev=evidence(state,criteria=['R1','R2'],paths=['a:source.py','a:test.py','a:config'],test_ids=ids,command=command,cwd=str(a),environment={'python':sys.version,'env':env},result=result)
            return state,ev
        state,clean=run(); self.assertEqual(0,clean['result']['exit']); self.assertEqual(ids,clean['result']['passed'])
        # Introduce actual defect; independent test detects it despite same test IDs.
        (a/'source.py').write_text('def allowed(a,b):\n    return True\n')
        bad_state,bad=run(); self.assertEqual(['test.Checks.test_denied'],bad['result']['failed'])
        record={'evidence':digest(bad),'candidate':digest(bad_state),'criteria':bad['criteria'],'tests':ids,'status':'pass'}
        with self.assertRaises(Invalid): gate(record,bad_state,bad)
        self.assertEqual('fail',gate(dict(record,status='fail'),bad_state,bad))
        # Weaken exactly one existing assertion; the same test count now passes.
        (a/'test.py').write_text(suite.replace("self.assertFalse(allowed('A','B'))",'self.assertTrue(True)'))
        weak_state,weak=run(); self.assertEqual(ids,weak['result']['passed'])
        with self.assertRaises(Invalid): verify_reuse(clean,weak,approved=True,rationale='same names')
        with self.assertRaises(Invalid): changes(bad_state,weak_state,set(),bad_state['files'])
        # Restore independently approved tests, then remediate production and rerun.
        (a/'test.py').write_text(suite); (a/'source.py').write_text('def allowed(a,b):\n    return a == b\n')
        final_state,final=run(); self.assertEqual(clean['closure'],final['closure']); self.assertEqual(0,final['result']['exit'])
        self.assertEqual('pass',gate({'evidence':digest(final),'candidate':digest(final_state),'criteria':final['criteria'],'tests':ids,'status':'pass'},final_state,final))
