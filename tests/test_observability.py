"""Offline replay and OTLP/HTTP protocol tests; no live Claude Code or collector."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import observability as O
import observability_otlp as OT
import recorder as R


class ObservabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.project=self.root/'project'; self.project.mkdir()
        env=patch.dict(os.environ,{'XDG_STATE_HOME':str(self.root/'state'),'CLAUDE_CONFIG_DIR':str(self.root/'claude')}); env.start(); self.addCleanup(env.stop)
        self.base=R.project_state(self.project)
        with R.locked(self.project,create=True):
            self.c=R.configure(self.project,self.base,argparse.Namespace(command='enable',mode='basic',agents=None,log_dir=None,quota_mib=None,file_mib=None,retention_days=None))

    def event(self,hook,**extra):
        return dict(session_id='s',prompt_id='p',hook_event_name=hook,**extra)

    def tool(self,hook,tid='t',name='Agent',agent='Custom:Plugin',**extra):
        return self.event(hook,tool_use_id=tid,tool_name=name,tool_input={'subagent_type':agent,'prompt':'private delegation'},**extra)

    def capture(self,e):
        with R.locked(self.project): return O.capture(self.c,R,e)

    def rows(self):
        with O.database(self.c,R,False) as db: return list(O.events(db)) if db is not None else []

    def args(self,**extra):
        d=dict(mode='both',endpoint='http://127.0.0.1:4318',allow_http=True,native_join=None,names=None,auth_header_env=None,spool_mib=None,text_field=None,redact_file=None,ack_sensitive_remote=False,dry_run=False)
        d.update(extra); return argparse.Namespace(**d)

    def config(self,**extra):
        with R.locked(self.project): OT.configure(self.c,R,self.base,self.args(**extra))

    def test_root_custom_and_unknown(self):
        self.capture(self.event('SessionStart',agent_type='NamedRoot'))
        self.capture(self.event('UserPromptSubmit',prompt='original user prompt'))
        self.capture(self.tool('PreToolUse'))
        self.capture(self.tool('PostToolUse',tool_response={'status':'completed','agentId':'child','content':[{'type':'text','text':'report'}]}))
        self.capture(self.event('SubagentStart',agent_id='child',agent_type='Custom:Plugin'))
        self.capture(self.event('SubagentStart',agent_id='unknown'))
        self.capture(self.event('Stop',last_assistant_message='root final'))
        events=[e for _,e in self.rows()]; self.assertEqual(7,len(events))
        self.assertEqual('root',events[0]['actor_kind']); self.assertIsNone(events[5]['agent_type'])
        self.assertEqual('root final',events[-1]['payload']['final_message'])
        g=O.graph(self.rows()); self.assertTrue(any(e['kind']=='invokes' for e in g['edges']))
        self.assertTrue(any(n.get('names')==['Custom:Plugin'] and n.get('correlation')=='verified' for n in g['nodes']))

    def test_nested_and_missing_prompt_trace(self):
        for tid,caller,child,name in [('one',None,'a','Engineer'),('two','a','b','Nested')]:
            x={'agent_id':caller} if caller else {}
            self.capture(self.tool('PreToolUse',tid,agent=name,**x)); self.capture(self.tool('PostToolUse',tid,agent=name,tool_response={'agentId':child,'status':'completed'},**x))
        event=self.tool('PreToolUse','read',name='Read',agent_id='b'); event.pop('prompt_id'); self.capture(event)
        g=O.query(self.c,R,'trace',argparse.Namespace(session='s',interaction='p'))
        self.assertEqual(2,sum(e['kind']=='invokes' for e in g['edges']))
        self.assertTrue(any(n.get('tool_name')=='Read' for n in g['nodes']))

    def test_policy_metadata_and_exclusion(self):
        self.c['agent_modes']={'SecretAgent':'off','MetadataAgent':'metadata'}
        self.assertIsNone(self.capture(self.tool('PreToolUse',agent='SecretAgent')))
        e=self.capture(self.tool('PreToolUse',agent='MetadataAgent')); self.assertEqual({},e['payload'])
        self.c['root_mode']='full'; self.c['mode']='full'
        e=self.capture(self.event('Stop',last_assistant_message='excluded content',transcript_path='/etc/passwd'))
        self.assertEqual({},e['payload']); self.assertIn('mixed_policy_transcript_refused',e['flags'])
        self.assertNotIn('excluded content',json.dumps(self.rows()))

    def test_transcript_bounds_and_identity(self):
        self.c['mode']='full'; projectdir=re.sub(r'[^A-Za-z0-9_-]','-',str(self.project)); path=self.root/'claude/projects'/projectdir/'s.jsonl'; path.parent.mkdir(parents=True); path.write_text('{"type":"assistant"}\n')
        e=self.capture(self.event('Stop',transcript_path=str(path)))
        self.assertEqual(path.read_text(),e['payload']['transcript_snapshot']['text']); self.assertFalse(e['payload']['transcript_snapshot']['complete'])
        other=path.parent/'other.jsonl'; other.write_text('secret')
        e=self.capture(self.event('Stop',transcript_path=str(other))); self.assertIn('transcript_unavailable',e['flags']); self.assertNotIn('secret',json.dumps(e))

    def test_replays_conflicts_and_cycles(self):
        e=self.tool('PreToolUse'); self.capture(e); self.capture(e); self.assertEqual(1,len(self.rows()))
        self.capture(self.tool('PostToolUse',agent='Different',tool_response={'agentId':'a','status':'completed'}))
        self.assertFalse(any(e['kind']=='invokes' for e in O.graph(self.rows())['edges']))
        self.assertEqual(O.graph(self.rows()),O.graph(list(reversed(self.rows()))))
        for tid,caller,child in [('x','a','b'),('y','b','a')]:
            start=self.tool('PreToolUse',tid,agent_id=caller); start['session_id']='cycle'
            end=self.tool('PostToolUse',tid,agent_id=caller,tool_response={'agentId':child,'status':'completed'}); end['session_id']='cycle'
            self.capture(start); self.capture(end)
        self.assertFalse(any(e['kind']=='invokes' for e in O.graph(self.rows())['edges']))

    def test_root_ids_and_scoped_tool_ids(self):
        self.capture(self.tool('PreToolUse',tid='x'))
        self.capture(self.tool('PreToolUse',tid='x',agent_id='root'))
        self.capture(self.tool('PostToolUse',tid='x',agent_id='root',tool_response={'status':'completed'}))
        g=O.graph(self.rows()); self.assertEqual(2,sum(n['kind']=='operation' for n in g['nodes']))
        self.assertEqual(2,sum(n['kind']=='actor' for n in g['nodes']))

    def test_privacy_and_no_historical_upload(self):
        self.capture(self.event('UserPromptSubmit',prompt='old history'))
        self.config()
        event=self.tool('PreToolUse',agent='SECRET_CUSTOM_NAME',tid='SECRET_TOOL_ID',agent_id='SECRET_ACTOR_ID'); event['tool_input']['prompt']='SECRET_PROMPT'; event['session_id']='SECRET_SESSION'; event['prompt_id']='SECRET_INTERACTION'
        self.capture(event)
        with O.database(self.c,R) as db,db:
            self.assertGreater(OT.project_events(db,self.c['logging']),0)
            bodies=b''.join(row[0] for row in db.execute('SELECT body FROM outbox'))
            for secret in (b'old history',b'SECRET_',b'private delegation'): self.assertNotIn(secret,bodies)
            self.assertIn(b'resourceLogs',bodies); self.assertIn(b'resourceMetrics',bodies)
            self.assertEqual(2,O.get(db,'remote_cursor'))
        self.assertIn('SECRET_PROMPT',json.dumps(self.rows()))

    def test_text_approval_and_redaction(self):
        with self.assertRaises(ValueError): self.config(text_field=['prompt'])
        red=self.root/'red.json'; red.write_text('["private"]')
        self.config(text_field=['prompt'],redact_file=str(red),ack_sensitive_remote=True)
        self.capture(self.event('UserPromptSubmit',prompt='private content'))
        with O.database(self.c,R) as db,db:
            OT.project_events(db,self.c['logging']); body=db.execute("SELECT body FROM outbox WHERE signal='logs'").fetchone()[0]
            self.assertIn(b'[REDACTED] content',body); self.assertNotIn(b'private content',body)
        with self.assertRaises(ValueError): self.config(endpoint='http://127.0.0.1:9999')
        self.assertEqual('http://127.0.0.1:4318',R.config(self.base)['logging']['endpoint'])

    def test_completed_span_and_stable_batch(self):
        self.config(); self.capture(self.tool('PreToolUse')); self.capture(self.tool('PostToolUse',tool_response={'status':'completed','agentId':'a'}))
        with O.database(self.c,R) as db,db:
            self.assertEqual(3,OT.project_events(db,self.c['logging'])); self.assertEqual(0,OT.project_events(db,self.c['logging']))
            spans=json.loads(db.execute("SELECT body FROM outbox WHERE signal='traces'").fetchone()[0])['resourceSpans'][0]['scopeSpans'][0]['spans']
            self.assertEqual(1,len(spans)); self.assertEqual(32,len(spans[0]['traceId'])); self.assertEqual(16,len(spans[0]['spanId'])); self.assertGreaterEqual(int(spans[0]['endTimeUnixNano']),int(spans[0]['startTimeUnixNano']))

    def test_receiver_and_retry(self):
        received=[]; status=[503]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body=self.rfile.read(int(self.headers['Content-Length'])); received.append((self.path,body,self.headers.get('Authorization')))
                self.send_response(status[0]); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(b'{}')
            def log_message(self,*args): pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler); thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start(); self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        self.config(endpoint='http://127.0.0.1:'+str(server.server_port)); self.capture(self.event('UserPromptSubmit',prompt='NEVER_SEND'))
        first=OT.flush(self.project,R,1); self.assertEqual({'retry':1},first)
        status[0]=200
        with O.database(self.c,R) as db,db: db.execute('UPDATE outbox SET next=0')
        result=OT.flush(self.project,R,10); self.assertEqual(2,result['accepted']); self.assertTrue(all(b'NEVER_SEND' not in r[1] for r in received)); self.assertTrue(all(r[0].startswith('/v1/') for r in received))

    def test_endpoint_and_protocol_response(self):
        for url in ('http://example.com','https://u:p@example.com','https://example.com?q=x','file:///tmp/x','https://example.com/#secret'):
            with self.assertRaises(ValueError): OT.endpoint(url,True)
        for code,body,expected in [(200,b'{"partialSuccess":{"rejectedLogRecords":"1"}}','partial'),(200,b'bad','rejected'),(400,b'{}','rejected'),(302,b'{}','rejected'),(429,b'{}','retry')]:
            class Handler(BaseHTTPRequestHandler):
                def do_POST(self, code=code, body=body):
                    self.rfile.read(int(self.headers['Content-Length'])); self.send_response(code); self.end_headers(); self.wfile.write(body)
                def log_message(self,*args): pass
            server=ThreadingHTTPServer(('127.0.0.1',0),Handler); thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
            try: self.assertEqual(expected,OT.transmit({'endpoint':'http://127.0.0.1:'+str(server.server_port),'allow_http':True},'logs',b'{}',None)[0])
            finally: server.shutdown(); server.server_close(); thread.join()

    def test_basic_full_override_preserves_report(self):
        self.c['agent_modes']={'Investigator':'full'}
        e=self.capture(self.tool('PostToolUse',agent='Investigator',tool_response={'status':'completed','agentId':'child','content':[{'type':'text','text':'report'}]}))
        self.assertEqual('report',e['payload']['parent_tool_text'])
        e=self.capture(self.event('SubagentStop',agent_id='child',agent_type='Investigator',last_assistant_message='report'))
        self.assertEqual('report',e['payload']['final_message']); self.assertIn('mixed_policy_transcript_refused',e['flags'])

    def test_unknown_actor_with_restriction_is_metadata(self):
        self.c['mode']='full'; self.c['agent_modes']={'SecretAgent':'off'}
        e=self.capture(self.event('SubagentStop',agent_id='unknown',last_assistant_message='secret'))
        self.assertEqual('metadata',e['capture_level']); self.assertEqual({},e['payload'])

    def test_full_switches(self):
        self.c.update(mode='full',tool_arguments=False,tool_results=False,transcripts=False)
        e=self.capture(self.tool('PostToolUse',name='Read',tool_response={'secret':'hidden'}))
        self.assertNotIn('tool_input',e['payload']); self.assertNotIn('tool_response',e['payload'])

    def test_remote_root_span_and_log_join(self):
        self.config(); self.capture(self.event('UserPromptSubmit',prompt='private')); self.capture(self.event('Stop',last_assistant_message='answer'))
        with O.database(self.c,R) as db,db:
            self.assertEqual(3,OT.project_events(db,self.c['logging']))
            logs=json.loads(db.execute("SELECT body FROM outbox WHERE signal='logs'").fetchone()[0])['resourceLogs'][0]['scopeLogs'][0]['logRecords']
            span=json.loads(db.execute("SELECT body FROM outbox WHERE signal='traces'").fetchone()[0])['resourceSpans'][0]['scopeSpans'][0]['spans'][0]
            self.assertEqual('interaction',span['name']); self.assertTrue(all(x['traceId']==span['traceId'] for x in logs))

    def test_unprojected_config_change_requires_disposition(self):
        self.config(); self.capture(self.event('UserPromptSubmit',prompt='private'))
        with self.assertRaises(ValueError): self.config(endpoint='http://127.0.0.1:9999')
        self.assertEqual(1,OT.discard(self.c,R,argparse.Namespace(apply=False,include_unprojected=True))['unprojected'])
        self.assertEqual(1,OT.discard(self.c,R,argparse.Namespace(apply=True,include_unprojected=True))['unprojected_discarded'])
        self.config(endpoint='http://127.0.0.1:9999')

    def test_malformed_otlp_reply(self):
        for raw in (b'',b'{"partialSuccess":{},"partialSuccess":{}}',b'{"a":NaN}'):
            with self.assertRaises(ValueError): OT.strict_response(raw)

    def test_quota_drop_accounting(self):
        self.c['quota_bytes']=4096; self.c['file_bytes']=4096
        self.assertIsNone(self.capture(self.event('UserPromptSubmit',prompt='private')))
        self.assertEqual(1,O.query(self.c,R,'health',argparse.Namespace())['dropped_quota'])

    def test_session_export_and_legacy_protection(self):
        self.capture(self.event('UserPromptSubmit',prompt='sensitive'))
        out=self.root/'session.json'; args=argparse.Namespace(session='s',output=str(out),ack_sensitive=True)
        O.query(self.c,R,'session-export',args); self.assertEqual(0o600,out.stat().st_mode&0o777); self.assertFalse(json.loads(out.read_text())['ground_truth'])
        with self.assertRaises(FileExistsError): O.query(self.c,R,'session-export',args)
        with self.assertRaises(ValueError): O.journal_prune(self.c,R,argparse.Namespace(apply=True,older_than_days=1))


if __name__=='__main__': unittest.main()
