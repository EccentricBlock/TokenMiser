import copy
import unittest

from test_cbm_utilisation import B, benchmark


class BenchmarkHardeningTests(unittest.TestCase):
    def test_reused_measurement_across_attempts(self):
        m=benchmark(); m['attempts'][1]['stages'][0]['measurement_ref']=m['attempts'][0]['stages'][0]['measurement_ref']
        with self.assertRaises(ValueError): B.aggregate(m)

    def test_reused_acceptance_across_arms(self):
        m=benchmark(); m['attempts'][2]['acceptance_ref']=m['attempts'][1]['acceptance_ref']
        with self.assertRaises(ValueError): B.aggregate(m)

    def test_exact_large_and_small_decimal(self):
        m=benchmark(); m['attempts'][0]['stages'][0]['cost']='99999999999999999999999999999999'; m['attempts'][1]['stages'][0]['cost']='0.000000000000000000000000000001'
        self.assertEqual('99999999999999999999999999999999.000000000000000000000000000001', B.aggregate(m)['arms']['A']['total_cost'])

    def test_unknown_basis_and_missing_price(self):
        for field,value in [('price_ref',None),('cost_basis','unknown')]:
            m=benchmark(); m['attempts'][0]['stages'][0][field]=value
            self.assertIsNone(B.aggregate(m)['arms']['A']['total_cost'])

    def test_quality_evidence_and_exemptions(self):
        m=benchmark(); a=m['attempts'][1]; del a['quality_evidence']['fidelity']
        self.assertEqual(0,B.aggregate(m)['arms']['A']['labelled_unique_acceptances'])
        a['quality']['fidelity']='not-applicable'; a['quality_exemptions']={'fidelity':{'basis':'x','artifact_ref':'y'}}
        with self.assertRaises(ValueError): B.aggregate(m)
        m=benchmark(); a=m['attempts'][1]; a['quality']['mandatory_gates']='not-applicable'; del a['quality_evidence']['mandatory_gates']; a['quality_exemptions']={'mandatory_gates':{'basis':'no-execution-required','artifact_ref':'original-criteria'}}
        self.assertEqual(1,B.aggregate(m)['arms']['A']['labelled_unique_acceptances'])

    def test_pending_and_context(self):
        m=benchmark(); m['attempts'][0]['status']='pending'; self.assertIsNone(B.aggregate(m)['arms']['A']['total_cost'])
        m['attempts'][1]['context_measurement']={'peak_tokens':10,'measurement_ref':'context-1','trajectory':[1,10,2]}
        self.assertEqual(10,B.aggregate(m)['attempts'][1]['peak_context_tokens'])
        m['attempts'][1]['context_measurement']['trajectory'].append(11)
        with self.assertRaises(ValueError): B.aggregate(m)

    def test_shared_index_allocation_and_conflict(self):
        m=benchmark(); x={'preparation_cost':'0.10','maintenance_cost':'0.20','period_ref':'period','measurement_ref':'index1','allocation_numerator':1,'allocation_denominator':2,'cost_basis':'synthetic','price_ref':'price'}
        m['index_accounting']={'B':dict(x),'C':dict(x)}
        r=B.aggregate(m); self.assertEqual('0.15',r['arms']['B']['allocated_index_cost']); self.assertIsNone(r['arms']['B']['cost_including_allocated_index'])
        m['index_accounting']['C']['allocation_numerator']=2
        with self.assertRaises(ValueError): B.aggregate(m)
        m['index_accounting']['C']=dict(x,maintenance_cost='0.21')
        with self.assertRaises(ValueError): B.aggregate(m)

    def test_live_plan_requires_matched_repeats_and_controls(self):
        m=benchmark(); m['synthetic']=False
        with self.assertRaises(ValueError): B.aggregate(m)
        m['planned'] += [dict(p,repeat=1) for p in m['planned']]
        for a in m['attempts']:
            for s in a['stages']: s.update(cost_basis='measured',usage_basis='measured')
        with self.assertRaises(ValueError): B.aggregate(m)
        ctrl={k:'reference' for k in B.CONTROL_FIELDS}; ctrl.update(assignment_id='task',objective_id='objective',role='investigator',effective_effort='high')
        m['controls']={'control':ctrl}; r=B.aggregate(m)
        self.assertFalse(r['control_contents_verified']); self.assertEqual(1,r['arms']['C']['unrun_trials']-1)

    def test_paired_different_measurement_basis_not_comparable(self):
        m=benchmark(); a=copy.deepcopy(m['attempts'][1]); a.update(variant='C',acceptance_ref='c-acceptance'); a['stages'][0].update(measurement_ref='c-measurement',cost_basis='estimated',usage_basis='estimated'); m['attempts'].append(a)
        r=B.aggregate(m); pair=next(x for x in r['paired_differences'] if x['contrast']=='C-A')
        self.assertIsNone(pair['cost_difference']); self.assertIsNone(pair['total_tokens_difference']); self.assertEqual(1,len(r['cohorts']))
