"""Regression controls for returned 1.5.7 headless incidents."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
import test_install as H

sys.path.insert(0,str(H.BASE/'scripts'))
sys.path.insert(0,str(H.BASE/'evals'))
import observability as O
import recorder as R
import stream_audit as S

BASE=H.BASE

class RuntimeControls(unittest.TestCase):
    def test_fixture_tracked_and_ignored_only_in_test_workspace(self):
        fixture=BASE/'tests/fixtures/capability-probes'
        truth=json.loads((fixture/'truth.json').read_text())
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); shutil.copytree(fixture,root/'dist'); work=root/'work'; work.mkdir()
            for name in ('dist','work'):
                subprocess.run(['git','init','-q',str(root/name)],check=True)
            self.assertEqual(1,subprocess.run(['git','-C',str(root/'dist'),'check-ignore','--',truth['ignored']['path']],capture_output=True).returncode)
            shutil.copytree(fixture/'source',work/'source'); shutil.copyfile(fixture/'gitignore.fixture',work/'.gitignore')
            self.assertEqual(0,subprocess.run(['git','-C',str(work),'check-ignore','--',truth['ignored']['path']],capture_output=True).returncode)
            self.assertIn(truth['ignored']['literal'],(work/truth['ignored']['path']).read_text())
            self.assertEqual(truth['positive']['line_text'],(work/truth['positive']['path']).read_text().splitlines()[truth['positive']['line']-1])
    def test_stream_exact_observations_and_cost_dedup(self):
        def frame(n,**kw): return dict(session_id='s',uuid=str(n),**kw)
        frames=[frame(1,type='assistant',agent_id='a',message={'content':[{'type':'tool_use','id':'t','name':'Glob'}]}),
                frame(2,type='user',agent_id='a',message={'content':[{'type':'tool_result','tool_use_id':'t','is_error':True,'content':'<tool_use_error>Error: No such tool available: Glob. private</tool_use_error>'}]}),
                frame(3,type='system',subtype='permission_denied',tool_name='Bash',tool_use_id='b',message='secret'),
                frame(4,type='result',total_cost_usd=0.5),frame(5,type='result',total_cost_usd=0.5),
                frame(6,type='assistant',message={'content':[{'type':'text','text':'No such tool available: Grep.'}]})]
        def run(rows):return S.audit('\n'.join(map(json.dumps,rows)).encode())
        r=run(frames); self.assertEqual('0.5',r['host_reported_cumulative_cost_usd']); self.assertEqual(1,len(r['reported_unavailable_tools'])); self.assertEqual('matching-name',r['reported_unavailable_tools'][0]['request_binding']); self.assertEqual(1,len(r['observed_permission_denials'])); self.assertNotIn('private',json.dumps(r)); self.assertNotIn('secret',json.dumps(r))
        self.assertIsNone(run(frames+[frame(7,type='result',total_cost_usd=0.7)])['host_reported_cumulative_cost_usd'])
        for bad in (dict(frames[0],session_id='other'),dict(frames[0],message={}),frame(8,type='system',subtype='permission_denied',tool_name='Bash\nsecret',tool_use_id='b')):
            with self.assertRaises(ValueError):run(frames+[bad])
    def test_tree_reconciliation_requires_exact_session_and_actor(self):
        report={'session_id':'s','observed_permission_denials':[{'actor_id':'a','tool_use_id':'t','tool_name':'Bash'}], 'reported_unavailable_tools':[]}
        tree={'schema_version':2,'nodes':[{'id':'session','kind':'session','session_id':'s'},
            {'id':'op','kind':'operation','actor_id':'a','tool_use_id':'t','tool_name':'Bash','status':'partial','evidence':['ev']},
            {'id':'ob','kind':'observation','event_id':'ev','event_type':'tool.requested'},
            {'id':'actor','kind':'actor','actor_id':'a','actor_kind':'subagent'}],
            'edges':[{'from':a,'to':b,'kind':k,'confidence':'verified','evidence':['ev']} for a,b,k in
                     [('session','actor','contains'),('actor','op','executes'),('op','ob','contains'),('actor','ob','observes')]]}
        def run():return S.compare_tree(report,json.dumps(tree).encode())['observed_permission_denials'][0]
        self.assertEqual('one matching operation',run()['tree_comparison'])
        tree['nodes'][1]['actor_id']='other';self.assertEqual([],run()['tree_projection_matches'])
        tree['nodes'][0]['session_id']='other'
        with self.assertRaises(ValueError):run()
        tree['nodes'][0]['session_id']='s';tree['nodes'].append(tree['nodes'][1])
        with self.assertRaises(ValueError):run()

    def test_stream_cli_refuses_nonprivate_and_malformed_inputs(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'stream.jsonl';p.write_text('{"session_id":"s","uuid":"one","type":"result","total_cost_usd":1}\n');p.chmod(0o600)
            cmd=[sys.executable,'-B',str(BASE/'evals/stream_audit.py'),str(p)]
            self.assertEqual(0,subprocess.run(cmd,capture_output=True).returncode)
            p.chmod(0o644);self.assertEqual(2,subprocess.run(cmd,capture_output=True).returncode)
            p.chmod(0o600);p.write_text('{"uuid":"one","uuid":"two","session_id":"s"}')
            self.assertEqual(2,subprocess.run(cmd,capture_output=True).returncode)

    def test_recorder_scope_failure_and_denial_pairing(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ,{'XDG_STATE_HOME':td+'/state'}):
            root=Path(td)/'project'; root.mkdir(); base=R.project_state(root)
            with R.locked(root,create=True):
                c=R.configure(root,base,argparse.Namespace(command='enable',mode='basic',agents=None,log_dir=None,quota_mib=None,file_mib=None,retention_days=None))
            event={'session_id':'s','hook_event_name':'SessionStart','cwd':td}
            cmd=[sys.executable,'-B',str(BASE/'scripts/recorder.py'),'--project',str(root),'hook']
            p=subprocess.run(cmd,input=json.dumps(event),text=True,capture_output=True)
            self.assertEqual(0,p.returncode); self.assertEqual('',p.stdout); self.assertIn('outside_configured_project; counter=recorded',p.stderr); self.assertNotIn(td,p.stderr)
            self.assertEqual({'outside_configured_project':1},R.load(base/'health.json',private=True))
            def emit(hook,tool='Bash',tid='t',**kw):
                with R.locked(root): return O.capture(c,R,dict(session_id='s',cwd=str(root),hook_event_name=hook,tool_name=tool,tool_use_id=tid,**kw))
            emit('PreToolUse'); emit('PermissionDenied',reason='secret'); emit('PreToolUse',tid='u')
            with O.database(c,R,False) as db: rows=list(O.events(db))
            g=O.graph(rows); ops={n['tool_use_id']:n for n in g['nodes'] if n['kind']=='operation'}
            self.assertEqual(('paired','tool.denied'),(ops['t']['status'],ops['t']['terminal_outcome'])); self.assertEqual('unknown',ops['u']['terminal_outcome'])
            self.assertNotIn('secret',json.dumps(rows)); health=O.query(c,R,'health',argparse.Namespace()); self.assertEqual(1,health['observed_denial_events']); self.assertEqual('unknown',health['unavailable_tool_calls'])
            emit('PostToolUse')
            with O.database(c,R,False) as db: rows=list(O.events(db))
            self.assertEqual('ambiguous',next(n for n in O.graph(rows)['nodes'] if n.get('tool_use_id')=='t')['status'])

if __name__=='__main__':unittest.main()
