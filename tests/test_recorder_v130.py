"""Regression cases for recorder integrity and recoverable configuration."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import recorder as R


class RecorderIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.project = self.root/'project'; self.project.mkdir()
        env = patch.dict(os.environ, {'XDG_STATE_HOME':str(self.root/'state'), 'CLAUDE_CONFIG_DIR':str(self.root/'claude')})
        env.start(); self.addCleanup(env.stop)
        self.base = R.project_state(self.project)
        self.args = argparse.Namespace(command='enable',mode='basic',agents=None,log_dir=None,quota_mib=None,file_mib=None,retention_days=None)
        with R.locked(self.project,create=True):
            self.c = R.configure(self.project,self.base,self.args)

    def ev(self, name='PreToolUse', tid='t', agent='Investigator', **extra):
        return dict(hook_event_name=name,session_id='s',tool_use_id=tid,tool_name='Agent',permission_mode='default',tool_input={'subagent_type':agent,'prompt':'request'},**extra)

    def post(self, **extra):
        return self.ev('PostToolUse',tool_response={'status':'completed','agentId':'a','content':[{'type':'text','text':'response'}]},**extra)

    def handle(self,event,imported=False):
        R.handle(R.config(self.base),self.project,event,imported=imported)

    def record(self):
        return next(R.records(R.config(self.base)))

    def export(self,**extra):
        args = dict(ack_sensitive=True,redact_file=None,output=str(self.root/'out.jsonl'),id=None,agent=None,all=True,include_incomplete=False,include_unclassified=False)
        args.update(extra)
        return R.export(R.config(self.base),self.project,argparse.Namespace(**args))

    def test_changed_agent_is_not_attributed_to_original(self):
        self.handle(self.ev()); self.handle(self.post(agent='Other'))
        p,m=self.record(); self.assertEqual('agent_type_changed',m['capture_conflict']); self.assertFalse((p/'response.md').exists())
        with self.assertRaises(ValueError): self.export()

    def test_post_only_and_auto_mode(self):
        e=self.post(); e['permission_mode']='auto'; self.handle(e)
        _,m=self.record(); self.assertEqual('post_tool_input_only',m['request_source'])
        with self.assertRaises(ValueError): self.export()
        self.export(include_unclassified=True)
        row=json.loads((self.root/'out.jsonl').read_text()); self.assertEqual('parent_tool_text_unclassified',row['response_source'])

    def test_conflicting_terminal_events(self):
        self.handle(self.post()); self.handle(self.ev('PostToolUseFailure',error='failure'))
        _,m=self.record(); self.assertEqual('completed',m['status']); self.assertEqual('conflicting_terminal_events',m['capture_conflict'])
        with self.assertRaises(ValueError): self.export()

    def test_conflicting_result_excludes_pair(self):
        self.handle(self.post()); event=self.post(); event['tool_response']['content'][0]['text']='different'; self.handle(event)
        p,m=self.record(); self.assertEqual('conflicting_parent_results',m['capture_conflict']); self.assertEqual('response',(p/'response.md').read_text())
        with self.assertRaises(ValueError): self.export()

    def test_import_overlap_never_merges_sources(self):
        self.handle(self.ev(),imported=True); self.handle(self.post())
        p,m=self.record(); self.assertEqual('historical_live_overlap',m['capture_conflict']); self.assertFalse((p/'response.md').exists())

    def test_unrelated_agent_and_distinct_identical_handbacks(self):
        self.handle(self.post()); base=dict(hook_event_name='PostToolUse',session_id='s',agent_id='a',tool_name='SubagentHandback',tool_input={'message':'report'})
        self.handle(dict(base,agent_type='Other',tool_use_id='h0'))
        p,m=self.record(); self.assertFalse((p/'handback.md').exists())
        self.handle(dict(base,agent_type='Investigator',tool_use_id='h1')); self.handle(dict(base,agent_type='Investigator',tool_use_id='h2'))
        self.assertEqual('ambiguous',self.record()[1]['lifecycle_correlation'])
        with self.assertRaises(ValueError): self.export()

    def test_prune_requires_disabled_and_retains_linked_events(self):
        self.handle(self.post()); self.handle(dict(hook_event_name='SubagentStop',session_id='s',agent_id='a',agent_type='Investigator',last_assistant_message='end'))
        life=R.log_dir(self.c)/'lifecycle'/R.key('s','a');
        for p in life.iterdir(): os.utime(p,(1,1))
        os.utime(life,(1,1))
        with self.assertRaises(ValueError): R.prune(self.c,1,True)
        disabled=R.configure(self.project,self.base,argparse.Namespace(command='disable'))
        self.assertEqual([],R.prune(disabled,1,True)['selected']); self.assertTrue(life.exists())

    def test_recovery_after_hook_publication(self):
        R.configure(self.project,self.base,argparse.Namespace(command='disable'))
        original=R.atomic
        def fail_final(path,data,*args,**kwargs):
            if path.name=='config.json' and json.loads(data).get('mode')=='basic': raise OSError('simulated interruption')
            return original(path,data,*args,**kwargs)
        with patch.object(R,'atomic',side_effect=fail_final), self.assertRaises(OSError): R.configure(self.project,self.base,self.args)
        self.assertEqual('off',R.config(self.base)['mode']); self.assertTrue(R.config(self.base)['pending_hooks'])
        c=R.configure(self.project,self.base,self.args); self.assertEqual('basic',c['mode']); self.assertNotIn('pending_hooks',c)

    def test_recovery_after_hook_removal(self):
        original=R.atomic
        def fail_final(path,data,*args,**kwargs):
            if path.name=='config.json' and not json.loads(data).get('hooks'): raise OSError('simulated interruption')
            return original(path,data,*args,**kwargs)
        with patch.object(R,'atomic',side_effect=fail_final), self.assertRaises(OSError): R.configure(self.project,self.base,argparse.Namespace(command='disable'))
        self.assertTrue(R.config(self.base)['pending_remove'])
        c=R.configure(self.project,self.base,argparse.Namespace(command='disable')); self.assertEqual({},c['hooks']); self.assertNotIn('pending_remove',c)

    def test_strict_json_and_identity(self):
        for raw in ('{"a":1,"a":2}','{"a":NaN}'):
            with self.assertRaises(ValueError): R.decode_json(raw)
        self.handle(self.post()); p,m=self.record(); m['tool_use_id']='other'; R.atomic(p/'metadata.json',R.encoded(m))
        with self.assertRaises(ValueError): list(R.records(self.c))

    def test_feedback_tamper_and_redaction_preserves_schema(self):
        self.handle(self.post()); p,m=self.record(); a=R.rate(self.c,argparse.Namespace(id=p.name,feedback='completed',rating='mixed',category=[],reviewer='human',candidate=True))
        rules=self.root/'rules.json'; rules.write_text('["completed"]'); self.export(redact_file=str(rules)); row=json.loads((self.root/'out.jsonl').read_text())
        self.assertEqual('completed',row['status']); self.assertEqual('[REDACTED]',row['feedback_history'][0]['feedback'])
        a['feedback']='changed'; R.atomic(p/('assessment-'+a['assessment_id']+'.json'),R.encoded(a))
        with self.assertRaises(ValueError): R.assessments(p)

    def test_settings_compare_before_replace(self):
        path=R.settings_path(self.project); before=path.read_bytes()
        with self.assertRaises(ValueError): R.atomic(path,b'{}',expected=b'wrong')
        self.assertEqual(before,path.read_bytes())
