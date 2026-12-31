"""RC2 controls derived from returned headless observations; no native runtime."""
import copy
import json
import sys
import unittest

import no_taskmaster  # noqa: F401
from test_install import BASE

sys.path.insert(0, str(BASE/'scripts'))
sys.path.insert(0, str(BASE/'evals'))
import observability as O
import observability_otlp as OT
import stream_audit as S


def frame(n, **kw):
    return dict(session_id='s', uuid=str(n), **kw)


def audit(*rows):
    return S.audit(('\n'.join(map(json.dumps, rows))+'\n').encode())


def event(hook, stamp, **kw):
    c = dict(project='/synthetic', mode='metadata', file_bytes=4096, capture_all=True)
    return O.normalize(c, dict(session_id='s', prompt_id='p', hook_event_name=hook,
                                tool_use_id='t', tool_name='Bash', agent_id='a', **kw), clock=stamp)


class RuntimeRC2(unittest.TestCase):
    def test_reason_categories_and_privacy(self):
        rows = [frame(1,type='system',subtype='permission_denied',agent_id='a',tool_use_id='t',tool_name='Bash',decision_reason_type='asyncAgent',decision_reason='Permission prompts are not available in this context'),
                frame(2,type='system',subtype='permission_denied',agent_id='a',tool_use_id='t',tool_name='Bash',decision_reason_type='secret-category',decision_reason='secret payload'),
                frame(3,type='system',subtype='permission_denied',agent_id='a',tool_use_id='t',tool_name='Bash')]
        r=audit(*rows); obs=r['observed_permission_denials'][0]['observations']
        self.assertEqual(['known','unrecognised','missing'],[o['decision_reason_type_status'] for o in obs])
        self.assertEqual(['known','redacted','missing'],[o['decision_reason_status'] for o in obs])
        self.assertEqual('asyncAgent',obs[0]['decision_reason_type']); self.assertNotIn('secret',json.dumps(r))

    def test_result_status_not_cost_or_subtype(self):
        rows=[frame(1,type='result',subtype='success',is_error=True,total_cost_usd=0),
              frame(2,type='result',subtype='success',is_error=False,total_cost_usd=0.1),
              frame(3,type='result',subtype='success',is_error=False,total_cost_usd=0.2)]
        r=audit(*rows); self.assertEqual(['error','reported_success','reported_success'],[x['host_outcome'] for x in r['host_result_frames']])
        self.assertIsNone(r['host_reported_cumulative_cost_usd']); self.assertEqual('0.2',r['last_reported_result']['usd'])
        self.assertEqual('unknown',audit(frame(4,type='result',total_cost_usd=0))['last_reported_result']['host_outcome'])
        for bad in ('0.1',True,-1):
            with self.assertRaises(ValueError): audit(frame(1,type='result',total_cost_usd=bad))
        with self.assertRaises(ValueError): audit(frame(1,type='result',is_error='false'))

    def test_mode_coordinates_and_exact_decimal(self):
        a=frame(1,type='assistant',message={'content':[{'type':'tool_use','id':'t','name':'Agent','input':{'run_in_background':False,'prompt':'private'}}]})
        b=frame(2,type='user',message={'content':[{'type':'tool_result','tool_use_id':'t'}]},tool_use_result={'status':'async_launched','agentId':'a','isAsync':True,'prompt':'private'})
        c=frame(3,type='system',subtype='permission_denied',agent_id='a',tool_use_id='b',tool_name='Bash')
        r=audit(a,b,c); d=r['observed_permission_denials'][0]['candidate_delegation_frames'][0]
        self.assertIs(d['requested_background'],False); self.assertEqual('async_launched',d['host_status']); self.assertIs(d['host_is_async'],True)
        self.assertNotIn('private',json.dumps(r)); self.assertEqual([],audit(a,dict(b,agent_id='different'),c)['observed_permission_denials'][0]['candidate_delegation_frames'])
        self.assertEqual('conflicting return',audit(b,a,c)['observed_delegations'][0]['binding'])
        self.assertEqual([],audit(a,b,dict(b,uuid='second'),c)['observed_permission_denials'][0]['candidate_delegation_frames'])
        raw=b'{"type":"result","session_id":"s","uuid":"1","total_cost_usd":0.1234567890123456789012345}\n'
        self.assertEqual('0.1234567890123456789012345',S.audit(raw)['last_reported_result']['usd'])
        with self.assertRaises(ValueError):S.audit(raw.replace(b'0.1234567890123456789012345',b'1e-9999'))

    def test_hook_error_categories_and_replay(self):
        a=frame(1,type='system',subtype='hook_started',hook_event='SessionStart',hook_id='h')
        b=frame(2,type='system',subtype='hook_response',hook_event='SessionStart',hook_id='h',stderr='TokenMiser recorder: capture unavailable (outside_configured_project; counter=recorded)\nsecret')
        c=frame(3,type='system',subtype='hook_response',hook_event='SessionStart',hook_id='h2',stderr='TokenMiser recorder: capture unavailable (ValueError)\n')
        r=audit(a,b,c,b); self.assertEqual(3,len(r['session_start_frames'])); self.assertEqual(['outside_configured_project','legacy_or_unknown'],[x['category'] for x in r['session_start_frames'][1:]])
        self.assertEqual('recorded',r['session_start_frames'][1]['counter']); self.assertNotIn('secret',json.dumps(r))

    def test_duplicate_request_conflict_and_result_flags(self):
        a=frame(1,type='assistant',agent_id='a',message={'content':[{'type':'tool_use','id':'t','name':'Bash'}]})
        b=frame(2,type='system',subtype='permission_denied',agent_id='a',tool_use_id='t',tool_name='Bash')
        c=frame(3,type='user',agent_id='a',message={'content':[{'type':'tool_result','tool_use_id':'t','is_error':True,'content':'secret'}]})
        r=audit(a,b,c,dict(a,uuid='4')); i=r['observed_permission_denials'][0]
        self.assertEqual('conflicting',i['request_binding']); self.assertEqual(2,r['observed_tool_request_blocks']); self.assertTrue(i['result_frames'][0]['is_error']); self.assertNotIn('secret',json.dumps(r))

    def test_tree_edge_binding_and_conflicting_terminal(self):
        def report(): return audit(frame(1,type='system',subtype='permission_denied',agent_id='a',tool_use_id='t',tool_name='Bash'))
        a,b=event('PreToolUse',1),event('PostToolUse',2)
        tree=O.graph(enumerate([a,b])); op=next(n for n in tree['nodes'] if n['kind']=='operation')
        def run(t): return S.compare_tree(report(),json.dumps(t).encode())['observed_permission_denials'][0]
        self.assertEqual('one matching operation',run(tree)['tree_comparison']); self.assertEqual('conflicting terminal observations',run(tree)['tree_terminal_comparison'])
        t=copy.deepcopy(tree); t['edges']=[e for e in t['edges'] if not(e['from']==op['id'] and e['kind']=='contains')]
        self.assertEqual('unverified evidence binding',run(t)['tree_comparison']); self.assertEqual([],run(t)['tree_projection_matches'][0]['events'])
        t=copy.deepcopy(tree); t['edges'].append(t['edges'][0])
        with self.assertRaises(ValueError): run(t)
        t=copy.deepcopy(tree); next(n for n in t['nodes'] if n['kind']=='operation')['tool_name']='Read'
        self.assertEqual('conflicting tool name',run(t)['tree_comparison'])
        t=copy.deepcopy(tree); t['nodes'].append(dict(next(n for n in t['nodes'] if n['kind']=='session'),id='other'))
        with self.assertRaises(ValueError): run(t)
        t=copy.deepcopy(tree); next(n for n in t['nodes'] if n['kind']=='operation').pop('actor_id')
        with self.assertRaises(ValueError): run(t)
        t=copy.deepcopy(tree); other=dict(op,id='another-operation',tool_use_id='other-tool'); t['nodes'].append(other)
        t['edges'] += [dict(e,**{'from':other['id']}) for e in tree['edges'] if e['from']==op['id'] and e['kind']=='contains']
        t['edges'] += [dict(e,to=other['id']) for e in tree['edges'] if e['to']==op['id'] and e['kind']=='executes']
        self.assertEqual('unverified evidence binding',run(t)['tree_comparison'])

    def test_shared_terminal_compatibility_and_remote_span(self):
        a=event('PreToolUse',10); b=event('PermissionDenied',11)
        self.assertTrue(O.compatible_terminal(a,b)); self.assertEqual(2,OT.span_record(a,b,'a'*64)['status']['code'])
        self.assertEqual(0,OT.span_record(a,event('PostToolUse',11),'a'*64)['status']['code'])
        for mutate in [dict(observed_at_ns=9),dict(outcome='observed_success'),dict(event_type='delegation.failed'),dict(prompt_id='other'),dict(actor_id='other')]:
            c=dict(b,**mutate); self.assertFalse(O.compatible_terminal(a,c)); self.assertIsNone(OT.span_record(a,c,'a'*64))
        c=dict(b,observed_at_ns=9); op=next(n for n in O.graph(enumerate([a,c]))['nodes'] if n['kind']=='operation')
        self.assertEqual('ambiguous',op['status']); self.assertEqual('unknown',op['terminal_outcome'])

    def test_unknown_delegation_result_does_not_bind_child(self):
        a=event('PreToolUse',1); b=event('PostToolUse',2)
        for x in (a,b): x['attributes']['tool_name']='Agent'
        a['event_type']='delegation.requested'; b.update(event_type='delegation.result',outcome='unknown_result',target_agent_id='child')
        graph=O.graph(enumerate([a,b])); self.assertFalse(any(e['kind']=='invokes' for e in graph['edges'])); self.assertIsNone(OT.span_record(a,b,'a'*64))

if __name__=='__main__':unittest.main()
