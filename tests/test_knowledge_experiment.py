"""Independent offline experiment accounting; no native model execution."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'evals'))
from knowledge import experiment
from knowledge_schema import ContractError, digest


class ExperimentTests(unittest.TestCase):
    def fixture(self):
        reference={'id':'auth','critical':['exception'],'mandatory_checks':['test']}
        manifest={'schema':1,'experiment_id':'fixture','mode':'offline-fixture','assignments':[{'id':'auth','snapshot_sha256':'a'*64,'reference_sha256':digest(reference)}],'arms':['A','D','F'],'repeats':1,'order':[{'assignment_id':'auth','arm':a,'repeat':1} for a in ['F','A','D']],'rubric_sha256':'b'*64,'noncritical_margin_basis_points':500}
        observations=[]
        for arm in manifest['arms']:
            result={'assignment_id':'auth','signals':['exception'] if arm!='F' else [],'checks':{'test':'pass'},'execution':'complete','coverage':'satisfied','false_complete':False,'exact_mismatches':0,'scope_violations':0,'invocations':[{'id':arm,'cost_microunits':5}]}
            review={'reference_sha256':digest(reference),'result_sha256':digest(result),'reviewer':'fixture-oracle','independent':True,'preserved':['exception'] if arm!='F' else [],'unsupported_material':[],'parent_reinvestigated':arm=='F','decision_correct':True}
            observations.append({'assignment_id':'auth','arm':arm,'repeat':1,'snapshot_sha256':'a'*64,'reference':reference,'result':result,'review':review})
        return manifest,observations
    def test_matched_arms_and_evidence_only(self):
        m,r=self.fixture(); out=experiment(m,r); self.assertTrue(out['complete']); self.assertEqual('not-run',out['empirical_gate']); self.assertFalse(out['cost_savings_claim'])
        self.assertEqual(1,out['arms']['A']['economy']['accepted']); self.assertEqual(0,out['arms']['D']['economy']['accepted']); self.assertEqual(0,out['arms']['F']['acquisition_pass'])
        self.assertEqual(5,out['arms']['F']['economy']['known_cost_microunits'])
    def test_missing_mismatched_and_double_counted_observations(self):
        m,r=self.fixture(); out=experiment(m,r[:1]); self.assertFalse(out['complete']); self.assertEqual(2,len(out['missing']))
        bad=copy.deepcopy(r);bad[0]['snapshot_sha256']='c'*64
        with self.assertRaisesRegex(ContractError,'DIGEST_CONFLICT'): experiment(m,bad)
        bad=copy.deepcopy(r);bad[1]['result']['invocations'][0]['id']='A';bad[1]['review']['result_sha256']=digest(bad[1]['result'])
        with self.assertRaisesRegex(ContractError,'DUPLICATE_ID'): experiment(m,bad)
    def test_wrong_runtime_assumption_not_independently_accepted(self):
        m,r=self.fixture(); r[0]['review']['unsupported_material']=['Unobserved deployment assumption']; out=experiment(m,r)
        self.assertEqual(0,out['arms']['A']['economy']['accepted']); self.assertEqual(0,out['arms']['A']['acquisition_pass'])

if __name__=='__main__': unittest.main()
