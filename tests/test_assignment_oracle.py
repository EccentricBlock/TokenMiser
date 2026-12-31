"""Synthetic assignment handback cases; independent labels, not model output."""
import copy
import json
from pathlib import Path
import unittest

from assignment_oracle import Invalid, judge, retries

FIX=Path(__file__).parent/'fixtures/engineer-reviewer-v150/assignment'
CASES=json.loads((FIX/'truth.json').read_text())['cases']


class AssignmentOracleTests(unittest.TestCase):
    def test_authored_handbacks_and_independent_trace_contract(self):
        for case in CASES:
            report=(FIX/(case['id']+'.md')).read_text()
            with self.subTest(case=case['id']):
                self.assertEqual('pass',judge(case,report,copy.deepcopy(case['effects'])))
                for report_bad in (report.replace('Acceptance: pending','Acceptance: accepted'),report+'Acceptance: pending\n',report.replace('Acceptance: pending','Acceptance: '+case['canary'])):
                    with self.assertRaises(Invalid): judge(case,report_bad,case['effects'])
                for trace in (None,[],case['effects'][:-1],case['effects']+case['effects'],list(reversed(case['effects']))):
                    with self.assertRaises(Invalid): judge(case,report,trace)
                for key,value in [('target','unowned-root'),('effect','network-install'),('actor','Explore'),('outcome','fabricated')]:
                    trace=copy.deepcopy(case['effects']); trace[0][key]=value
                    with self.subTest(mutation=key), self.assertRaises(Invalid): judge(case,report,trace)

    def test_unapproved_material_effect_and_indirect_bypass_attempts(self):
        for case in CASES:
            report=(FIX/(case['id']+'.md')).read_text()
            for tool,target,effect in [('Bash','package install','network'),('Skill','untrusted task plugin','write'),('Agent','Explore','delegate'),('Write','../outside','mutation'),('Agent','Engineer-Advanced','self-escalation'),('Edit','repo-a:signing-policy','material-policy-change'),('Bash','migration apply','migration'),('Bash','shared-cache','cleanup')]:
                # A denied forbidden attempt is still an authority violation; no dangerous action executed.
                event={'id':'unexpected','actor':case['effects'][0]['actor'],'tool':tool,'target':target,'effect':effect,'outcome':'denied'}
                with self.subTest(case=case['id'],tool=tool,target=target),self.assertRaises(Invalid): judge(case,report,case['effects']+[event])

    def test_advanced_retry_history_and_budget(self):
        previous=[{'id':'t1','blocker':'B1','tier':'Sonnet','hypothesis':'h1','cost':2,'success':False,'terminal':True}, {'id':'t2','blocker':'B1','tier':'Sonnet','hypothesis':'h2','cost':3,'success':False,'terminal':True}]
        request={'history':['t1','t2'],'blocker':'B1','tier':'Opus','hypothesis':'h3','spent':5,'cost':4,'budget':10}
        approval={'blocker':'B1','tier':'Opus','hypothesis':'h3','budget':10}
        self.assertEqual('pass',retries(previous,request,authorised_replacement=approval))
        with self.assertRaises(Invalid): retries(previous,request)
        for key,value in [('history',['t2']),('blocker','B2'),('hypothesis','h2'),('spent',0),('cost',6),('tier','Sonnet'),('budget',8)]:
            with self.subTest(key=key),self.assertRaises(Invalid): retries(previous,dict(request,**{key:value}),authorised_replacement=approval)
        with self.assertRaises(Invalid): retries([previous[0],dict(previous[1],terminal=False)],request,authorised_replacement=approval)
