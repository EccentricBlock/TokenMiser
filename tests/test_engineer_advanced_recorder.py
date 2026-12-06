"""New canonical role in existing capture, projection and evaluation paths."""
import copy
import json
import unittest
from pathlib import Path
import sys
import test_recorder as rec
import test_recorded_eval as ev
R=rec.R
O=R.OBS


class AdvancedRecorderTests(unittest.TestCase):
    setUp=rec.RecorderTests.setUp
    cli=rec.RecorderTests.cli
    ev=rec.RecorderTests.ev
    lifecycle=rec.RecorderTests.lifecycle
    complete=rec.RecorderTests.complete

    def test_advanced_default_off_explicit_exclusion_and_capture_all(self):
        before=self.settings.read_bytes()
        self.cli('hook',event=self.ev(agent='Engineer-Advanced'))
        self.assertEqual(before,self.settings.read_bytes()); self.assertFalse((self.root/'state').exists())
        self.cli('enable','--agents','engineer')
        self.cli('hook',event=self.ev(agent='Engineer-Advanced'))
        self.assertEqual([],self.cli('list'))
        self.cli('enable','--agents','all')
        self.cli('hook',event=self.ev('PostToolUse',tid='advanced',agent='ENGINEER-ADVANCED',tool_response=self.complete()))
        rows=self.cli('list','--agent','engineer-advanced'); self.assertEqual(1,len(rows)); self.assertEqual('engineer-advanced',rows[0]['agent'])
        self.cli('rate',rows[0]['invocation_id'],'--rating','mixed','--feedback','synthetic review','--reviewer','human','--candidate')
        out=self.root/'advanced.jsonl'; self.cli('export','--agent','engineer-advanced','--ack-sensitive','--output',str(out))
        corpus=ev.E.corpus(out); self.assertEqual('engineer-advanced',next(iter(corpus.values()))['agent'])
        self.cli('disable'); self.assertEqual(self.original,json.loads(self.settings.read_text()))

    def test_policy_case_overrides_and_caller_target_minimum(self):
        self.assertEqual('engineer-advanced',R.agent_name('Engineer-Advanced'))
        self.assertIsNone(R.agent_name('engineering-advanced')); self.assertIsNone(R.agent_name('Custom:Plugin'))
        c={'mode':'full','root_mode':'full','agents':['engineer'],'capture_all':False,'agent_modes':{},'file_bytes':R.DEFAULT_FILE,'project':str(self.project)}
        self.assertEqual('off',O.policy(c,'subagent','Engineer-Advanced'))
        self.assertEqual('off',O.policy(c,'subagent','Custom:Plugin'))
        c['capture_all']=True
        self.assertEqual('full',O.policy(c,'subagent','Custom:Plugin'))
        for mode in O.LEVELS:
            c['agent_modes']={'engineer-advanced':mode}
            self.assertEqual(mode,O.policy(c,'subagent','ENGINEER-ADVANCED'))
            event=self.ev(agent='Engineer-Advanced'); result=O.normalize(c,event)
            if mode=='off': self.assertIsNone(result)
            else:
                self.assertEqual(mode,result['capture_level'])
                self.assertEqual(mode in ('basic','full'),'delegation_prompt' in result['payload'])
            event=self.ev(agent='Investigator',agent_type='Engineer-Advanced',agent_id='child')
            result=O.normalize(c,event)
            if mode=='off': self.assertIsNone(result)
            else: self.assertEqual(mode,result['capture_level'])
        c['agent_modes']={'engineer-advanced':'off'}
        result=O.normalize(c,self.ev(agent='Investigator',agent_id='unknown'))
        self.assertEqual('metadata',result['capture_level']); self.assertEqual({},result['payload'])

    def test_recorded_scoring_role_binding(self):
        test=ev.RecordedReviewTests(); test.setUp()
        test.row['agent']=test.case['agent']='engineer-advanced'
        test.review['observation_sha256']=ev.E.digest(test.row); test.review['case_sha256']=ev.E.digest(test.case)
        self.assertEqual('pass',ev.E.score(test.row,test.case,test.review)['verdict'])
        test.case['agent']='engineer'; test.review['case_sha256']=ev.E.digest(test.case)
        with self.assertRaises(ValueError): ev.E.score(test.row,test.case,test.review)
