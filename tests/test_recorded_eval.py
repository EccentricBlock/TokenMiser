"""Offline evaluation bridge: explicit independent review, no invented judge."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'evals'))
import recorded as E


class RecordedReviewTests(unittest.TestCase):
    def setUp(self):
        self.row={'schema_version':1,'record_type':'observed_invocation','ground_truth':False,'requires_human_review':True,'invocation_id':'a'*64,'agent':'investigator','request':'Trace signing','response':'Observed findings','status':'completed','response_source':'parent_tool_text_unclassified'}
        self.case={'schema_version':1,'id':'inv.trace','revision':1,'agent':'investigator','objective':'Trace signing','criteria':[{'id':'path','description':'All paths','critical':True,'weight':3},{'id':'evidence','description':'Verified source','critical':False,'weight':2}]}
        self.review={'schema_version':1,'observation_sha256':E.digest(self.row),'case_sha256':E.digest(self.case),'reviewer_kind':'human','reviewer':'operator','independent_reference':True,'judgements':[{'id':'path','status':'pass','evidence':'Reviewed fixture paths'},{'id':'evidence','status':'pass','evidence':'Checked source ranges'}]}
    def test_pass_and_unknown(self):
        self.assertEqual('pass',E.score(self.row,self.case,self.review)['verdict'])
        self.review['judgements'][0]['status']='unknown'; result=E.score(self.row,self.case,self.review)
        self.assertEqual(('unverified',3,2,['path']),(result['verdict'],result['unknown_weight'],result['passed_weight'],result['critical_not_passed']))
        self.review['judgements'][0]['status']='fail'; self.assertEqual('fail',E.score(self.row,self.case,self.review)['verdict'])
    def test_binding_and_missing_judgements(self):
        self.row['response']='different'
        with self.assertRaises(ValueError): E.score(self.row,self.case,self.review)
        self.review['observation_sha256']=E.digest(self.row); self.review['judgements'].pop()
        with self.assertRaises(ValueError): E.score(self.row,self.case,self.review)
    def test_generic_task_clerk_and_critical_gate(self):
        self.row['agent']='task-clerk'; self.case['agent']='task-clerk'; self.case['id']='tc.update'
        self.review['observation_sha256']=E.digest(self.row); self.review['case_sha256']=E.digest(self.case)
        self.review['judgements'][0]['status']='fail'; result=E.score(self.row,self.case,self.review)
        self.assertEqual('fail',result['verdict']); self.assertFalse(result['live_execution_performed']); self.assertFalse(result['independence_verified_by_software'])
    def test_ambiguous_observation_and_duplicate_ids(self):
        self.row['capture_conflict']='conflict'; self.assertFalse(E.inventory({self.row['invocation_id']:self.row})[0]['reviewable'])
        with self.assertRaises(ValueError): E.score(self.row,self.case,self.review)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'obs.jsonl'; p.write_text(json.dumps(self.row)+'\n'+json.dumps(self.row)+'\n')
            with self.assertRaises(ValueError): E.corpus(p)
    def test_malformed_and_untrusted_review(self):
        self.review['independent_reference']=False
        with self.assertRaises(ValueError): E.score(self.row,self.case,self.review)
        self.review['independent_reference']=True; self.review['judgements'][0]['status']='mostly'
        with self.assertRaises(ValueError): E.score(self.row,self.case,self.review)
