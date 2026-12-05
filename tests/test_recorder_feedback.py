"""Corpus curation and export: deterministic observations, never gold answers."""
import json
from pathlib import Path
from test_recorder import RecorderTests

# Avoid inheriting the entire base TestCase suite under a second name.
import unittest

class FeedbackTests(unittest.TestCase):
    setUp = RecorderTests.setUp
    cli = RecorderTests.cli
    ev = RecorderTests.ev
    lifecycle = RecorderTests.lifecycle
    complete = RecorderTests.complete

    def capture(self):
        self.cli('enable')
        self.cli('hook', event=self.ev('PostToolUse', tool_response=self.complete()))
        return self.cli('list')[0]['invocation_id']

    def rate(self, ident, *extra):
        return self.cli('rate',ident,'--rating','unsatisfactory','--category','coverage','--feedback','missed Original','--reviewer','human',*extra)

    def test_feedback_separate_and_candidate_selection(self):
        ident = self.capture()
        before = self.cli('show', ident)
        a = self.rate(ident, '--candidate')
        self.assertFalse(a['ground_truth'])
        self.assertTrue(self.cli('list')[0]['evaluation_candidate'])
        self.rate(ident)
        after = self.cli('show', ident)
        self.assertEqual(before['request.md'],after['request.md'])
        self.assertEqual(before['response.md'],after['response.md'])
        self.assertEqual(2,len(after['assessments']))
        self.assertFalse(self.cli('list')[0]['evaluation_candidate'])
        self.cli('export','--output',str(self.root/'no.jsonl'),'--ack-sensitive',expected=2)
        self.assertFalse((self.root/'no.jsonl').exists())

    def test_export_redaction_privacy_and_no_overwrite(self):
        ident = self.capture(); self.rate(ident,'--candidate')
        output = self.root/'corpus.jsonl'
        rules = self.root/'redact.json'; rules.write_text(json.dumps(['Original']))
        self.cli('export','--output',str(output),expected=2)
        self.assertFalse(output.exists())
        result = self.cli('export','--output',str(output),'--ack-sensitive','--redact-file',str(rules))
        self.assertEqual(1,result['exported'])
        row = json.loads(output.read_text())
        self.assertEqual('[REDACTED]\nrequest\n',row['request'])
        self.assertEqual('[REDACTED]\nresponse\n',row['response'])
        self.assertNotIn('session_id',row)
        self.assertFalse(row['ground_truth'])
        self.assertTrue(row['requires_human_review'])
        self.assertEqual(0o600,output.stat().st_mode & 0o777)
        self.assertEqual('Original\nrequest\n',self.cli('show',ident)['request.md'])
        before = output.read_bytes()
        self.cli('export','--output',str(output),'--ack-sensitive',expected=2)
        self.assertEqual(before,output.read_bytes())

    def test_incomplete_and_unreviewed_explicit(self):
        self.cli('enable'); self.cli('hook',event=self.ev())
        ident = self.cli('list')[0]['invocation_id']
        output = self.root/'partial.jsonl'
        self.cli('export','--all','--ack-sensitive','--output',str(output),expected=2)
        self.cli('export','--all','--include-incomplete','--ack-sensitive','--id',ident,'--output',str(output))
        row = json.loads(output.read_text())
        self.assertIsNone(row['response'])
        self.assertEqual('requested',row['status'])
        self.assertFalse(row['ground_truth'])

    def test_dedicated_handback_preferred_and_ambiguity(self):
        ident = self.capture()
        self.cli('hook',event=self.lifecycle('PostToolUse',tool_name='SubagentHandback',tool_input={'message':'actual delivered report'},tool_use_id='hb'))
        self.rate(ident,'--candidate')
        out = self.root/'one.jsonl'
        self.cli('export','--ack-sensitive','--output',str(out))
        self.assertEqual('actual delivered report',json.loads(out.read_text())['response'])
        self.cli('hook',event=self.ev('PostToolUse',tid='tool-2',tool_response=self.complete()))
        self.cli('export','--ack-sensitive','--output',str(self.root/'two.jsonl'),expected=2)

    def test_invalid_export_and_feedback(self):
        ident=self.capture(); self.rate(ident,'--candidate')
        self.cli('rate',ident,'--rating','unsatisfactory','--feedback',' ',expected=2)
        self.cli('export','--ack-sensitive','--output',str(self.project/'data.jsonl'),expected=2)
        rules=self.root/'bad.json'; rules.write_text('[""]')
        self.cli('export','--ack-sensitive','--output',str(self.root/'bad.jsonl'),'--redact-file',str(rules),expected=2)
        self.cli('export','--ack-sensitive','--output',str(self.root/'bad.jsonl'),'--id','../../x',expected=2)

# unittest discovery also collects imported TestCase classes; remove the alias.
del RecorderTests
