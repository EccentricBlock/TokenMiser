"""Synthetic policy cases and offline recorder routing measurement, not model trials."""
import argparse
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
from test_install import BASE, I

sys.path.insert(0, str(BASE / 'evals'))
sys.path.insert(0, str(BASE / 'scripts'))
import observability as O
import recorder as R
import routing as E

CASES = json.loads((BASE / 'evals/routing/cases.json').read_text())['cases']


def session(events):
    return {'schema_version': 2, 'record_type': 'observed_session', 'ground_truth': False,
            'requires_human_review': True, 'events': events, 'graph': {'ignored': 'not authority'}}


def case(s, target, caller='root', ids=None, name='case'):
    return {'schema_version': 1, 'session_sha256': E.digest(s), 'independent_reference': True,
            'reviewer': 'synthetic fixture author', 'cases': [{'case_id': name,
            'expected_caller': caller, 'allowed_targets': target, 'request_event_ids': ids or [],
            'basis': 'synthetic ground truth, not model output'}]}


def events(requested='Reviewer', actual='Reviewer', caller='root', tool='Agent', tid='tool-1', child='child-1', terminal='completed', resume=False):
    cfg = dict(project='/fixture', mode='metadata', root_mode='metadata', agents=[], capture_all=True,
               agent_modes={}, file_bytes=8192)
    parent = {} if caller == 'root' else {'agent_id': 'parent-1', 'agent_type': caller}
    inp = {'subagent_type': requested, 'prompt': 'secret-canary not for report', 'resume': resume}
    common = dict(session_id='session', prompt_id='prompt', tool_name=tool, tool_use_id=tid, tool_input=inp, **parent)
    raw = [dict(common, hook_event_name='PreToolUse'),
           dict(common, hook_event_name='PostToolUse', tool_response={'status': terminal, 'agentId': child})]
    if actual is not None:
        raw.append(dict(session_id='session', hook_event_name='SubagentStart', agent_id=child, agent_type=actual))
    return [O.normalize(cfg, e) for e in raw]


class RoutingTests(unittest.TestCase):
    def test_authored_policy_cases_clean_and_wrong_routes(self):
        for c in CASES:
            for requested, actual, expected in c['attempts']:
                with self.subTest(case=c['id'], requested=requested):
                    es = events(requested, actual, c['caller']); s = session(es)
                    labels = case(s, c['targets'], c['caller'], [es[0]['event_id']], c['id'])
                    r = E.assess(s, labels)
                    self.assertEqual(expected, r['cases'][0]['verdict'])
                    self.assertEqual(1, r['observed_requests'])
            if not c['targets']:
                s = session([])
                self.assertEqual('unverified', E.assess(s, case(s, [], c['caller']))['cases'][0]['verdict'])

    def test_unavailable_missing_child_failed_and_resume_are_not_passes(self):
        for es in (events(actual=None), events(terminal='unexpected'), events(resume=True), events()[:1]):
            s = session(es); r = E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))
            self.assertEqual('unverified', r['cases'][0]['verdict'])
            self.assertEqual(1, r['request_counts']['pass']); self.assertEqual(0, r['confirmed_route_count'])
        es = events(); es[1]['event_type'] = 'delegation.failed'; es[1]['outcome'] = 'observed_failure'; es[1]['target_agent_id'] = None
        s = session(es); r = E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))
        self.assertEqual(1, r['execution_counts']['not-confirmed'])
        es[1]['event_type'] = 'tool.denied'; s = session(es)
        self.assertEqual(1, E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))['execution_counts']['not-confirmed'])

    def test_actual_conflict_wrong_caller_unknown_and_ambiguous_identity(self):
        es = events(actual='general-purpose'); s = session(es)
        self.assertEqual('fail', E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))['cases'][0]['verdict'])
        es = events(caller='Engineer'); s = session(es)
        self.assertEqual('fail', E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))['cases'][0]['verdict'])
        es = events(caller='Engineer'); es[0]['agent_type'] = None; s = session(es)
        self.assertEqual('unverified', E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))['cases'][0]['verdict'])
        es = events(); es[2]['agent_type'] = None; s = session(es)
        self.assertEqual('unverified', E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))['cases'][0]['verdict'])
        es = events(); es.append(dict(es[2], event_id='second-start')); s = session(es)
        self.assertEqual('unverified', E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))['cases'][0]['verdict'])
        es = events(); es.extend(events(tid='tool-2')[:2]); s = session(es)
        self.assertEqual('unverified', E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))['cases'][0]['verdict'])

    def test_retries_unlabelled_and_missing_capture_have_explicit_denominators(self):
        es = events('general-purpose', 'general-purpose') + events(tid='tool-2', child='child-2') + events('Explore','Explore',tid='tool-3', child='child-3')
        s = session(es); r = E.assess(s, case(s, ['Reviewer'], ids=[es[0]['event_id'], es[3]['event_id']]))
        self.assertEqual({'numerator':1,'denominator':2,'fraction':0.5}, r['request_adherence'])
        self.assertEqual(3, r['observed_requests']); self.assertEqual(2, r['labelled_requests'])
        self.assertEqual([es[6]['event_id']], r['unlabelled_request_event_ids']); self.assertEqual('fail', r['cases'][0]['verdict'])
        r = E.assess(s, case(s, ['Reviewer']))
        self.assertIsNone(r['request_adherence']['fraction']); self.assertEqual(3, len(r['unlabelled_request_event_ids']))
        self.assertFalse(r['capture_completeness_established']); self.assertFalse(r['task_acceptance_established'])

    def test_excluded_capture_does_not_certify_fallback_or_absence(self):
        cfg = dict(project='/fixture', mode='metadata', root_mode='metadata', agents=['reviewer'],
                   capture_all=False, agent_modes={}, file_bytes=8192)
        raw = dict(session_id='s', hook_event_name='PreToolUse', tool_name='Agent', tool_use_id='t',
                   tool_input={'subagent_type':'general-purpose','prompt':'verify implementation'})
        self.assertIsNone(O.normalize(cfg, raw))
        s = session([])
        r = E.assess(s, case(s, ['reviewer']))
        self.assertEqual(0, r['observed_requests']); self.assertIsNone(r['request_adherence']['fraction'])
        self.assertEqual('unverified', r['cases'][0]['verdict'])
        self.assertFalse(r['capture_completeness_established'])

    def test_conflicting_lifecycle_and_cyclic_returned_identity(self):
        es = events(); es.append(dict(es[2], event_id='child-stop', event_type='child.stopped', agent_type='Explore'))
        s = session(es)
        self.assertEqual('unverified', E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))['cases'][0]['verdict'])
        es = events('Investigator','Investigator',caller='Reviewer',child='child-1')
        second = events('Reviewer','Reviewer',caller='Investigator',tid='tool-2',child='parent-1')
        for e in second[:2]: e['actor_id']='child-1'
        s = session(es+second)
        self.assertEqual('unverified', E.assess(s, case(s, ['investigator'],'reviewer',[es[0]['event_id']]))['cases'][0]['verdict'])

    def test_binding_malformed_inputs_and_custom_identity(self):
        es = events('Custom:Plugin','Custom:Plugin'); s = session(es); l = case(s,['Custom:Plugin'],ids=[es[0]['event_id']])
        self.assertEqual('observed-pass', E.assess(s,l)['cases'][0]['verdict'])
        self.assertEqual('fail', E.assess(s,case(s,['custom:plugin'],ids=[es[0]['event_id']]))['cases'][0]['verdict'])
        for bad in (dict(l, session_sha256='fake'), dict(l, independent_reference=False),
                    dict(l,cases=[dict(l['cases'][0], request_event_ids=['no-such-event'])]),
                    dict(l,cases=[dict(l['cases'][0], request_event_ids=[es[0]['event_id']]*2)]),
                    dict(l,cases=[dict(l['cases'][0], allowed_targets=['Reviewer','reviewer'])])):
            with self.assertRaises(ValueError): E.assess(s,bad)
        for bad in (session(es+[es[0]]), session(es+[dict(es[0],event_id='new',session_id='other')]),
                    session([dict(es[0],attributes=None)]), session([dict(es[0],schema_version=True)])):
            with self.assertRaises(ValueError): E.observed(bad)

    def test_actual_export_cli_metadata_and_private_input_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); project = root/'project'; project.mkdir()
            with patch.dict(os.environ,{'XDG_STATE_HOME':str(root/'state'),'CLAUDE_CONFIG_DIR':str(root/'claude')}):
                base=R.project_state(project)
                with R.locked(project,create=True):
                    cfg=R.configure(project,base,argparse.Namespace(command='enable',mode='metadata',agents=None,log_dir=None,quota_mib=None,file_mib=None,retention_days=None))
                for h, extra in [('PreToolUse', {'tool_name':'Task','tool_use_id':'t','tool_input':{'subagent_type':'Reviewer','prompt':'secret-canary'}}),
                                 ('PostToolUse', {'tool_name':'Task','tool_use_id':'t','tool_input':{'subagent_type':'Reviewer'},'tool_response':{'status':'completed','agentId':'child'}}),
                                 ('SubagentStart', {'agent_id':'child','agent_type':'Reviewer'})]:
                    with R.locked(project): O.capture(cfg,R,dict(session_id='s',hook_event_name=h,**extra))
                export=root/'session.json'; O.query(cfg,R,'session-export',argparse.Namespace(session='s',output=str(export),ack_sensitive=True))
                data=json.loads(export.read_text()); request=next(e for e in data['events'] if e['event_type']=='delegation.requested')
                label=root/'labels.json'; label.write_text(json.dumps(case(data,['reviewer'],ids=[request['event_id']]))); label.chmod(0o600)
                cmd=[sys.executable,'-B',str(BASE/'evals/routing.py')]
                for args in (['inventory',str(export)],['score',str(export),str(label)]):
                    run=subprocess.run(cmd+args,text=True,capture_output=True,timeout=15)
                    self.assertEqual(0,run.returncode,run.stderr); self.assertNotIn('secret-canary',run.stdout)
                self.assertEqual(1,json.loads(run.stdout)['confirmed_route_count'])
                label.chmod(0o644); run=subprocess.run(cmd+['score',str(export),str(label)],capture_output=True,timeout=15)
                self.assertEqual(2,run.returncode)

    def test_selection_matrix_and_descriptions(self):
        prefixes={'investigator':'- Investigation.','engineer':'- Engineering.','diagnostics':'- Diagnostics.',
                  'reviewer':'- Review.','documentarian':'- Documentation.','task-clerk':'- Task administration.','tasks':'- Task workflow.'}
        profiles=[dict(server='codebase-memory-mcp',turns=None,tools=[],inherit_mcp=True),
                  dict(server='codebase-memory-mcp',turns=42,tools=list(I.MCP)),
                  dict(server='codebase-memory-mcp',turns=None,tools=[]),
                  dict(server='other',turns=None,tools=['search_graph'],task_tools=['mcp__tasks__get'])]
        n=0
        for size in range(1,len(I.ROLES)+1):
            for groups in itertools.combinations(I.ROLES,size):
                roles=I.resolve_roles(list(groups)); rule=I.delegation_text(list(groups))
                self.assertEqual(1,rule.count('- Specialist routing.'))
                self.assertIn('mandatory gates pending/blocked',rule); self.assertIn('`general-purpose`',rule)
                for role,prefix in prefixes.items(): self.assertEqual(role in roles,prefix in rule)
                for cfg in profiles:
                    for agents_md in (False,True):
                        rendered=I.render(cfg,agents_md,list(groups)); n+=1
                        self.assertEqual(I.selected_files(list(groups),agents_md),set(rendered))
                        if 'reviewer' in roles:
                            description=rendered[I.REVIEWER].decode().splitlines()[2]
                            self.assertIn('independent read-only verification',description); self.assertIn('No test execution',description)
                            self.assertIn('never auto-select',rendered[I.REVIEWER_ADVANCED].decode().splitlines()[2])
                        if 'diagnostics' in roles:
                            self.assertIn('executable verification',rendered[I.DIAGNOSTICS].decode().splitlines()[2])
        self.assertEqual(1016,n)  # 127 selections of seven groups x 4 profiles x 2 delegation locations (504 with six groups)

    def test_conflicting_caller_identity_and_invalid_request_never_pass(self):
        es = events('Investigator', 'Investigator', caller='Reviewer')
        es.append(dict(es[0], event_id='other-actor-observation', event_type='child.started',
                       agent_type='Engineer', tool_use_id=None))
        s = session(es)
        report = E.assess(s, case(s, ['investigator'], 'reviewer', [es[0]['event_id']]))
        self.assertEqual(1, report['request_counts']['unverified'])
        self.assertEqual(0, report['confirmed_route_count'])
        for changes in ({'outcome':'observed_failure'}, {'target_agent_id':'premature-child'},
                        {'tool_use_id':None}, {'agent_type':'Engineer'}, {'actor_id':'spoofed-root'}):
            es = events(); es[0].update(changes); s = session(es)
            report = E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))
            self.assertEqual('unverified', report['cases'][0]['verdict'], changes)
            self.assertEqual(0, report['request_counts']['pass'], changes)
        es = events(); es[0]['attributes']['requested_agent_type'] = None; s = session(es)
        self.assertEqual('unverified', E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))['cases'][0]['verdict'])

    def test_unmatched_outcomes_and_children_are_visible_not_counted_as_requests(self):
        es = events(); orphan = dict(es[1], event_id='orphan-failed', event_type='delegation.failed',
                                      outcome='observed_failure', target_agent_id=None, tool_use_id='missing-request')
        denial = dict(orphan, event_id='orphan-denied', event_type='tool.denied', tool_use_id='missing-denied',
                      attributes=dict(orphan['attributes'], requested_agent_type=None))
        child = dict(es[2], event_id='orphan-child', actor_id='unlinked')
        other_tool = dict(denial, event_id='read-denied', attributes=dict(denial['attributes'], tool_name='Read'))
        s = session(es + [orphan, denial, child, other_tool]); report = E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))
        self.assertEqual(1, report['confirmed_route_count'])
        self.assertEqual(1, report['observed_requests'])
        self.assertEqual(['orphan-failed','orphan-denied'], [e['event_id'] for e in report['unmatched_delegation_outcomes']])
        self.assertEqual(['orphan-child'], [e['event_id'] for e in report['unmatched_child_events']])
        self.assertIsNone(report['unmatched_delegation_outcomes'][1]['requested_target'])
        self.assertFalse(report['capture_completeness_established'])
        s = session([orphan, denial, child]); report = E.assess(s, case(s, ['reviewer']))
        self.assertIsNone(report['request_adherence']['fraction']); self.assertEqual('unverified', report['cases'][0]['verdict'])
        self.assertEqual(2, len(report['unmatched_delegation_outcomes']))

    def test_duplicate_operation_and_malformed_terminal_are_not_clean_passes(self):
        es = events(); es.append(dict(es[0], event_id='second-request')); s = session(es)
        report = E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id'], 'second-request']))
        self.assertEqual(2, report['request_counts']['unverified']); self.assertEqual(0, report['confirmed_route_count'])
        self.assertEqual([es[1]['event_id']], [e['event_id'] for e in report['unmatched_delegation_outcomes']])
        es = events(); es[1]['event_type'] = 'tool.denied'; es[1]['outcome'] = 'completed'; s = session(es)
        report = E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))
        self.assertEqual(1, report['execution_counts']['unverified'])
        es = events('general-purpose', 'general-purpose'); es[0]['tool_use_id'] = None; s = session(es)
        self.assertEqual('fail', E.assess(s, case(s, ['reviewer'], ids=[es[0]['event_id']]))['cases'][0]['verdict'])

    def test_invalid_identity_inputs_and_bounded_ancestry(self):
        es = events(); s = session(es)
        for val in (' ', 'Reviewer\nEngineer', '\x00'):
            with self.assertRaises(ValueError): E.assess(s, case(s, [val], ids=[es[0]['event_id']]))
            with self.assertRaises(ValueError): E.observed(session([dict(es[0], event_id=val)]))
        # A consistent child start is not enough for an excessively deep ancestry.
        es = events('Investigator', 'Investigator', caller='Reviewer', child='child-1')
        for i in range(E.MAX_ANCESTRY):
            chain = events('Reviewer', 'Reviewer', caller='Reviewer', tid=f'chain-{i}',
                           child='parent-1' if i == 0 else f'ancestor-{i-1}')
            for event in chain[:2]: event['actor_id'] = f'ancestor-{i}'
            es.extend(chain)
        s = session(es); report = E.assess(s, case(s, ['investigator'], 'reviewer', [es[0]['event_id']]))
        self.assertEqual('unverified', report['cases'][0]['verdict'])
        self.assertIn('excessive', report['cases'][0]['attempts'][0]['reason'])

    def test_role_precedence_remains_visible_when_specialist_not_installed(self):
        for group in I.ROLES:
            rule = I.delegation_text([group]); line = next(x for x in rule.splitlines() if x.startswith('- Specialist routing.'))
            for name in ('Reviewer','Diagnostics','Investigator','Engineer','Task-Clerk','Documentarian'):
                self.assertIn(name, line)
            self.assertIn('select Reviewer by default', line)
            self.assertIn('even when absent, unavailable or denied', line)
            self.assertIn('not intermediary bypasses', line)
            self.assertIn('caller restrictions always apply', line)
