"""Replay documented hook payloads; no live Claude or external services."""
import json
import re
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import recorder as R


class RecorderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = self.root / 'workspace with spaces'
        self.project.mkdir()
        self.env = dict(os.environ, XDG_STATE_HOME=str(self.root/'state'), CLAUDE_CONFIG_DIR=str(self.root/'claude'))
        self.settings = self.project/'.claude/settings.local.json'
        self.settings.parent.mkdir()
        self.original = {'permissions': {'allow': ['Read']}, 'hooks': {'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type':'command','command':'echo keep'}]}]}}
        self.settings.write_text(json.dumps(self.original))

    def cli(self, *args, event=None, expected=0):
        p = subprocess.run([sys.executable, '-B', str(Path(R.__file__)), '--project', str(self.project), *args], input=json.dumps(event) if event is not None else '', text=True, capture_output=True, env=self.env, timeout=15)
        self.assertEqual(expected, p.returncode, p.stderr)
        return json.loads(p.stdout) if p.stdout else p.stderr

    def ev(self, name='PreToolUse', tid='tool-1', agent='Investigator', session='session-1', **kw):
        return dict(session_id=session, permission_mode='default', tool_use_id=tid, hook_event_name=name, tool_name='Agent', tool_input={'subagent_type':agent, 'prompt':'Original\nrequest\n'}, **kw)

    def lifecycle(self, event, aid='agent-1', **kw):
        return dict(session_id='session-1', hook_event_name=event, agent_id=aid, agent_type='Investigator', **kw)

    def complete(self, **kw):
        return dict(status='completed', agentId='agent-1', content=[{'type':'text','text':'Original\nresponse\n'}], totalTokens=42, **kw)

    def test_default_off_no_writes(self):
        before = self.settings.read_bytes()
        self.assertEqual('off', self.cli('status')['mode'])
        self.cli('hook', event=self.ev())
        self.assertEqual(before, self.settings.read_bytes())
        self.assertFalse((self.root/'state').exists())

    def test_enable_preserve_disable_and_idempotent(self):
        c = self.cli('enable', '--agents', 'investigator', 'task-clerk')
        self.assertEqual('basic', c['mode'])
        self.assertEqual(['investigator','task-clerk'], c['agents'])
        self.assertTrue(self.cli('status')['owned_hooks_present'])
        self.cli('enable', '--mode', 'full')
        obj = json.loads(self.settings.read_text())
        self.assertEqual(self.original['permissions'], obj['permissions'])
        self.assertEqual(self.original['hooks']['PreToolUse'][0], obj['hooks']['PreToolUse'][0])
        self.assertEqual(2, len(obj['hooks']['PreToolUse']))
        self.cli('disable')
        self.assertEqual(self.original, json.loads(self.settings.read_text()))
        self.assertEqual('off', self.cli('status')['mode'])
        self.cli('hook', event=self.ev())
        self.assertEqual([], self.cli('list'))

    def test_capture_exact_and_no_cross_talk(self):
        self.cli('enable')
        self.cli('hook', event=self.ev())
        self.cli('hook', event=self.ev(tid='tool-2', agent='Task-Clerk'))
        self.cli('hook', event=self.ev('PostToolUse', tool_response=self.complete(resolvedModel='observed')))
        self.cli('hook', event=self.ev('PostToolUseFailure', tid='tool-2', agent='Task-Clerk', error='cancelled'))
        recs = {m['agent']:m for m in self.cli('list')}
        record = self.cli('show', recs['investigator']['invocation_id'])
        self.assertEqual('Original\nrequest\n', record['request.md'])
        self.assertEqual('Original\nresponse\n', record['response.md'])
        self.assertEqual('final_api_request_only', record['metadata']['telemetry_scope'])
        self.assertEqual('failed', recs['task-clerk']['status'])
        self.assertEqual('cancelled', self.cli('show', recs['task-clerk']['invocation_id'])['error.txt'])
        self.cli('hook', event=self.ev(agent='Other'))
        self.assertEqual(2, len(self.cli('list')))

    def test_handback_before_parent_result(self):
        self.cli('enable')
        self.cli('hook', event=self.ev())
        self.cli('hook', event=self.lifecycle('SubagentStart'))
        self.cli('hook', event=self.lifecycle('PostToolUse', tool_name='SubagentHandback', tool_input={'message':'real report'}, tool_use_id='hb'))
        self.cli('hook', event=self.lifecycle('SubagentStop', last_assistant_message='closing'))
        self.cli('hook', event=self.ev('PostToolUse', tool_response=self.complete()))
        m = self.cli('list')[0]
        show = self.cli('show', m['invocation_id'])
        self.assertEqual('real report', show['handback.md'])
        self.assertEqual('closing', show['final-message.md'])
        self.assertEqual('PostToolUse:SubagentHandback', m['handback_source'])

    def test_background_and_full_transcript(self):
        self.cli('enable', '--mode', 'full')
        source = self.root/'claude/projects'/re.sub(r'[^A-Za-z0-9_-]', '-', str(self.project))/'session-1/subagents/agent-agent-1.jsonl'
        source.parent.mkdir(parents=True)
        source.write_text('{"type":"assistant"}\n')
        self.cli('hook', event=self.ev())
        self.cli('hook', event=self.ev('PostToolUse', tool_response={'status':'async_launched','agentId':'agent-1','content':[{'type':'text','text':'launch'}]}))
        self.assertEqual('async_launched', self.cli('list')[0]['status'])
        self.cli('hook', event=self.lifecycle('SubagentStop', last_assistant_message='done', agent_transcript_path=str(source)))
        m = self.cli('list')[0]
        self.assertEqual('background_stopped', m['status'])
        self.assertTrue(m['transcript_captured'])
        self.assertNotIn('response.md', self.cli('show', m['invocation_id']))
        p = Path(self.cli('status')['log_dir'])/'invocations'/m['invocation_id']/'transcript.jsonl'
        self.assertEqual(source.read_bytes(), p.read_bytes())
        self.assertEqual(0o600, p.stat().st_mode & 0o777)

    def test_ambiguous_reused_agent_id(self):
        self.cli('enable')
        self.cli('hook', event=self.ev('PostToolUse', tool_response=self.complete()))
        self.cli('hook', event=self.ev('PostToolUse', tid='tool-2', tool_response=self.complete()))
        self.assertTrue(all(m['lifecycle_correlation']=='ambiguous' for m in self.cli('list')))

    def test_rewritten_prompt(self):
        self.cli('enable')
        self.cli('hook', event=self.ev())
        e = self.ev('PostToolUse', tool_response=self.complete())
        e['tool_input']['prompt'] = 'rewritten'
        self.cli('hook', event=e)
        m = self.cli('list')[0]
        self.assertEqual('rewritten', self.cli('show', m['invocation_id'])['executed-request.md'])
        self.assertTrue(m['request_rewritten'])

    def test_selection_and_malformed_fail_open(self):
        self.cli('enable', '--agents','task-clerk')
        self.cli('hook', event=self.ev())
        self.assertEqual([], self.cli('list'))
        self.assertIn('capture unavailable', self.cli('hook', event=[]))
        self.cli('hook', event=self.ev(agent='Task-Clerk'))
        self.assertEqual(1, len(self.cli('list')))

    def test_quota_and_limit(self):
        self.cli('enable','--quota-mib','1','--file-mib','1')
        e = self.ev()
        e['tool_input']['prompt'] = 'x'*(1024*1024)
        self.assertIn('capture unavailable', self.cli('hook', event=e))
        self.assertEqual('requested', self.cli('list')[0]['status'])
        self.cli('enable','--quota-mib','2','--file-mib','1')
        self.cli('hook', event=self.ev())
        self.assertIn('request.md', self.cli('show', self.cli('list')[0]['invocation_id']))

    def test_drift_disable_fails_closed(self):
        self.cli('enable')
        obj = json.loads(self.settings.read_text())
        obj['hooks']['PreToolUse'].pop()
        self.settings.write_text(json.dumps(obj))
        before = self.settings.read_bytes()
        self.cli('disable', expected=2)
        self.assertEqual(before, self.settings.read_bytes())
        self.assertEqual('off', self.cli('status')['mode'])
        self.cli('hook', event=self.ev())
        self.assertEqual([], self.cli('list'))

    def test_custom_destination_and_unsafe_paths(self):
        self.cli('enable','--log-dir',str(self.project/'logs'),expected=2)
        dest = self.root/'external'
        c = self.cli('enable','--log-dir',str(dest))
        self.assertEqual(dest, Path(c['log_dir']).parent)
        self.cli('hook', event=self.ev())
        self.cli('enable','--log-dir',str(self.root/'other'),expected=2)
        self.cli('show','../../secret',expected=2)

    def test_historical_import_and_prune(self):
        self.cli('enable')
        self.cli('disable')
        src = self.root/'parent.jsonl'
        src.write_text('\n'.join(json.dumps({'sessionId':'s','message':{'content':[b]}}) for b in [
            {'type':'tool_use','name':'Agent','id':'t','input':{'subagent_type':'Investigator','prompt':'old prompt'}},
            {'type':'tool_result','tool_use_id':'t','content':'old result'}]))
        self.assertEqual(1,self.cli('import',str(src))['matched_results'])
        self.cli('import',str(src))
        m = self.cli('list')[0]
        self.assertEqual('historical_result',m['status'])
        p = Path(self.cli('status')['log_dir'])/'invocations'/m['invocation_id']
        self.assertEqual('old result',json.loads((p/'parent-result.json').read_text()))
        for f in p.iterdir():
            os.utime(f,(1,1))
        os.utime(p,(1,1))
        self.assertEqual(0,self.cli('prune','--older-than-days','1')['deleted'])
        self.assertEqual(1,self.cli('prune','--older-than-days','1','--apply')['deleted'])
        self.assertEqual([],self.cli('list'))

    def test_concurrent_processes_and_session_isolation(self):
        self.cli('enable')
        jobs = []
        for n in range(6):
            ev = self.ev('PostToolUse', tid='same-tool', session='session-'+str(n), tool_response=self.complete())
            ev['tool_input']['prompt'] = 'request '+str(n)
            p = subprocess.Popen([sys.executable,'-B',str(Path(R.__file__)),'--project',str(self.project),'hook'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=self.env)
            p.stdin.write(json.dumps(ev)); p.stdin.close(); p.stdin=None
            jobs.append(p)
        for p in jobs:
            out, err = p.communicate(timeout=15)
            self.assertEqual((0,'',''),(p.returncode,out,err))
        recs = self.cli('list')
        self.assertEqual(6,len(recs))
        for m in recs:
            self.assertEqual('request '+m['session_id'].split('-')[-1], self.cli('show',m['invocation_id'])['request.md'])

    def test_refuse_other_native_session_transcript(self):
        self.cli('enable','--mode','full')
        src = self.root/'claude/projects/example/other-session/subagents/agent-agent-1.jsonl'
        src.parent.mkdir(parents=True); src.write_text('other session')
        self.cli('hook',event=self.ev('PostToolUse',tool_response=self.complete()))
        self.cli('hook',event=self.lifecycle('SubagentStop',agent_transcript_path=str(src),last_assistant_message='end'))
        self.assertFalse(self.cli('list')[0]['transcript_captured'])

    def test_refuse_transcript_outside_native_root(self):
        self.cli('enable','--mode','full')
        src = self.root/'secret.jsonl'; src.write_text('sensitive')
        self.cli('hook', event=self.ev('PostToolUse',tool_response=self.complete()))
        self.cli('hook', event=self.lifecycle('SubagentStop',agent_transcript_path=str(src),last_assistant_message='end'))
        self.assertFalse(self.cli('list')[0]['transcript_captured'])

    def stored_config(self):
        with patch.dict(os.environ, self.env):
            return R.project_state(self.project) / 'config.json'

    def store(self, **changes):
        path = self.stored_config()
        stored = json.loads(path.read_text())
        stored.update(changes)
        path.write_text(json.dumps(stored, indent=2) + '\n')
        os.chmod(path, 0o600)
        return stored

    def test_capture_all_follows_the_current_agent_list_after_an_upgrade(self):
        """A stored configuration written before the planning agents existed holds a literal list; with capture_all
        the list in force is the one in this release."""
        planning = ('coordinator', 'create-plan', 'build-plan')
        self.cli('enable')
        stored = json.loads(self.stored_config().read_text())
        self.assertTrue(stored['capture_all'])
        old_list = [a for a in R.AGENTS if a not in planning]
        self.store(agents=old_list)
        self.assertEqual(old_list, json.loads(self.stored_config().read_text())['agents'])
        for name in ('Coordinator', 'Create-Plan', 'Build-Plan', 'Investigator'):
            self.cli('hook', event=self.ev(tid='tool-' + name, agent=name))
        self.assertEqual({'coordinator', 'create-plan', 'build-plan', 'investigator'}, {m['agent'] for m in self.cli('list')})
        self.assertEqual(list(R.AGENTS), self.cli('status')['agents'])

    def test_capture_all_ignores_a_stored_list_of_any_content_but_still_requires_a_valid_one(self):
        self.cli('enable')
        self.store(agents=['investigator'])
        self.assertEqual(list(R.AGENTS), self.cli('status')['agents'])
        self.store(agents=[])
        self.cli('status', expected=2)               # an empty or malformed list is still an invalid configuration
        self.store(agents='investigator')
        self.cli('status', expected=2)

    def test_a_chosen_list_stays_exactly_as_chosen_after_an_upgrade(self):
        c = self.cli('enable', '--agents', 'investigator', 'task-clerk')
        self.assertEqual(['investigator', 'task-clerk'], c['agents'])
        self.assertFalse(json.loads(self.stored_config().read_text())['capture_all'])
        self.assertEqual(['investigator', 'task-clerk'], self.cli('status')['agents'])
        self.cli('hook', event=self.ev(tid='tool-1', agent='Build-Plan'))
        self.cli('hook', event=self.ev(tid='tool-2', agent='Investigator'))
        self.assertEqual(['investigator'], [m['agent'] for m in self.cli('list')])

    def test_enable_with_all_agents_records_the_current_list(self):
        self.cli('enable', '--agents', 'investigator')
        c = self.cli('enable', '--agents', 'all')
        self.assertEqual(list(R.AGENTS), c['agents'])
        self.assertTrue(json.loads(self.stored_config().read_text())['capture_all'])


if __name__ == '__main__':
    unittest.main()
