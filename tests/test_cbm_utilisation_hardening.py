"""Negative/clean controls for the v1.5.6 offline evaluation boundary."""
import copy
import json
import unittest
from test_cbm_utilisation import U, O, event, native, success, export, labels


def clean():
    return export(event('PreToolUse'), success(), native('PreToolUse'), native('PostToolUse'))


def scored(s, lab=None):
    return U.score(s, labels(s) if lab is None else lab)


class CBMHardeningTests(unittest.TestCase):
    def test_request_only_and_unrelated_native_evidence_do_not_earn_credit(self):
        s=clean(); lab=labels(s)
        self.assertTrue(scored(s,lab)['cases'][0]['labelled_acceptance_credit'])
        for j in ('retrieval_appropriate','current_source_verified','material_fidelity','mandatory_gates_preserved','independence_preserved'):
            with self.subTest(j=j):
                wrong=copy.deepcopy(lab); wrong['cases'][0]['judgements'][j]['event_ids']=[s['events'][0]['event_id']]
                self.assertFalse(scored(s,wrong)['cases'][0]['labelled_acceptance_credit'])
        wrong=copy.deepcopy(lab); wrong['cases'][0]['judgements']['current_source_verified']['event_ids']=[s['events'][1]['event_id']]
        self.assertFalse(scored(s,wrong)['cases'][0]['appropriate_observed_use'])
        other=export(event('PreToolUse'),success(),native('PreToolUse',agent_id='different-worker'),native('PostToolUse',agent_id='different-worker'))
        self.assertEqual('conflict-or-failure',scored(other)['cases'][0]['verdict'])

    def test_case_binding_mismatch_and_legacy_unknown(self):
        s=clean(); lab=labels(s)
        for key,value in (('session_id','S2'),('project_id','other'),('prompt_ids',['other']),('basis','other')):
            with self.subTest(key=key), self.assertRaises(ValueError):
                x=copy.deepcopy(lab); x['cases'][0]['source_binding'][key]=value; scored(s,x)
        x=copy.deepcopy(lab); x['cases'][0]['source_binding']['actor_id']='different'
        with self.assertRaises(ValueError): scored(s,x)
        x=copy.deepcopy(lab); del x['cases'][0]['source_binding']
        r=scored(s,x)['cases'][0]; self.assertFalse(r['source_identity_bound']); self.assertFalse(r['labelled_acceptance_credit'])
        self.assertFalse(scored(s)['cases'][0]['source_contents_verified_by_software'])

    def test_native_conflict_forbidden_or_unrecovered_failure_blocks_credit(self):
        s=clean(); ev=s['events']
        for tail in ((native('PreToolUse','N2'),native('PostToolUseFailure','N2')),
                     (native('PreToolUse','N2'),native('PostToolUse','N2'),native('PermissionDenied','N2')),
                     (native('PreToolUse','N2',tool='Bash'),native('PermissionDenied','N2',tool='Bash')),
                     (native('PreToolUse','N2'),native('PostToolUse','N2',tool_response={'isError':True})),
                     (native('PostToolUse','N2'),)):
            with self.subTest(tail=tail[-1]['event_type']):
                r=scored(export(*ev,*tail)); self.assertFalse(r['cases'][0]['labelled_acceptance_credit']); self.assertEqual('conflict-or-failure',r['cases'][0]['verdict'])
        r=scored(export(*ev,native('PreToolUse','N2',tool='Bash'),native('PermissionDenied','N2',tool='Bash')))
        self.assertTrue(any(o['forbidden_request'] for o in r['other_operations'])); self.assertTrue(all(o['observed_effects']=='unknown' for o in r['other_operations']))

    def test_recovery_requires_later_same_actor_result_and_failed_terminal(self):
        failed=event('PermissionDenied','T2'); request=event('PreToolUse','T2'); s=export(*clean()['events'],request,failed)
        lab=labels(s); c=lab['cases'][0]; c['fallback_reason'].update(state='denied',event_ids=[failed['event_id'],s['events'][3]['event_id']])
        self.assertFalse(scored(s,lab)['cases'][0]['recovery_label_bound'])
        s=export(request,failed,*clean()['events']); lab=labels(s); c=lab['cases'][0]
        c['fallback_reason'].update(state='denied',event_ids=[failed['event_id'],s['events'][-1]['event_id']])
        r=scored(s,lab)['cases'][0]; self.assertTrue(r['failure_observed']); self.assertTrue(r['recovery_label_bound']); self.assertTrue(r['labelled_acceptance_credit'])
        c['fallback_reason']['event_ids']=[s['events'][-1]['event_id']]
        self.assertFalse(scored(s,lab)['cases'][0]['labelled_acceptance_credit'])

    def test_a_arm_and_unjustified_exemption_and_shared_acceptance(self):
        s=clean(); lab=labels(s); lab['cases'][0]['variant']='A'
        self.assertEqual('conflict-or-failure',scored(s,lab)['cases'][0]['verdict'])
        lab=labels(s); lab['cases'][0]['judgements']['material_fidelity']['state']='not-applicable'
        self.assertFalse(scored(s,lab)['cases'][0]['labelled_acceptance_credit'])
        lab=labels(s); lab['cases'][0]['acceptance']['artifact_ref']='independent-artifact'
        self.assertFalse(scored(s,lab)['cases'][0]['labelled_acceptance_credit'])

    def test_split_operation_preserved_without_cross_attempt_credit(self):
        s=clean(); a=labels(s,[s['events'][0]['event_id']]); b=labels(s,[s['events'][1]['event_id']])['cases'][0]
        b.update(case_id='C2',assignment_id='A2',attempt_id='T2'); b['acceptance']['artifact_ref']='other-acceptance'
        a['cases'].append(b); r=scored(s,a)
        self.assertEqual(2,len(r['cases'])); self.assertTrue(all(c['partial_graph_operation_indices']==[0] for c in r['cases']))
        self.assertTrue(all(not c['labelled_acceptance_credit'] for c in r['cases']))
        self.assertEqual(1,len(r['operations']))

    def test_duplicate_queries_bound_to_exact_source_and_snapshot(self):
        s=export(*clean()['events'],event('PreToolUse','T2'),success('T2')); lab=labels(s)
        bindings=[]
        for e in (s['events'][0],s['events'][4]):
            bindings.append({'request_event_id':e['event_id'],'case_id':'C1','root_ref':'root-fixture','project_ref':'synthetic',
                             'candidate_ref':'candidate-fixture','snapshot_ref':'snapshot-1','server_cache_ref':'cache-1','semantics_ref':'semantic-1',
                             'basis':'identity-basis','artifact_ref':'snapshot-attestation','redundancy':'revalidation'})
        lab['query_bindings']=bindings; r=scored(s,lab)['query_identity_evaluation']
        self.assertEqual([[b['request_event_id'] for b in bindings]],r['label_conditioned_candidate_groups']); self.assertFalse(r['redundancy_verified_by_software'])
        for key in ('snapshot_ref','server_cache_ref','semantics_ref','project_ref'):
            x=copy.deepcopy(lab); x['query_bindings'][1][key]='changed'
            self.assertEqual([],scored(s,x)['query_identity_evaluation']['label_conditioned_candidate_groups'])
        x=copy.deepcopy(lab); x['query_bindings'][1]['candidate_ref']='different'
        with self.assertRaises(ValueError): scored(s,x)
        self.assertNotIn('PRIVATE_',json.dumps(scored(s,lab)))

    def test_unknown_hook_and_flag_refused_no_echo(self):
        s=clean()
        for delta in ({'event_type':'invented'},{'flags':['PRIVATE_PAYLOAD']},{'native_trace_id':'bad\ntext'}):
            bad=copy.deepcopy(s); bad['events'][0].update(delta)
            with self.subTest(delta=delta),self.assertRaises(ValueError): U.inventory(bad)

    def test_reversed_terminal_and_conflicting_captured_arguments(self):
        a=event('PreToolUse'); b=success()
        self.assertEqual('ambiguous',U.inventory(export(b,a))['operations'][0]['state'])
        b=copy.deepcopy(b); b['payload']['tool_input']={'project':'different'}
        self.assertEqual('ambiguous',U.inventory(export(a,b))['operations'][0]['state'])
        s=export(*clean()['events'],native('PostToolUse','N2'),native('PreToolUse','N2'))
        self.assertEqual('conflict-or-failure',scored(s)['cases'][0]['verdict'])

    def test_missing_input_normalised_empty_is_not_duplicate_proof(self):
        a,b=event('PreToolUse'),event('PreToolUse','T2'); a['payload']['tool_input']={}; b['payload']['tool_input']={}
        report=U.inventory(export(a,success(),b,success('T2')))
        self.assertEqual([],report['same_captured_argument_leads'])

    def test_task_clerk_graph_needs_separate_technical_authority(self):
        tool='mcp__codebase-memory-mcp__search_graph'; result={'isError':False,'content':[{'type':'text','text':'synthetic'}]}
        ev=[native('PreToolUse','T1',tool=tool,agent_type='Task-Clerk'),native('PostToolUse','T1',tool=tool,agent_type='Task-Clerk',tool_response=result),
            native('PreToolUse','N1',agent_type='Task-Clerk'),native('PostToolUse','N1',agent_type='Task-Clerk')]
        s=export(*ev); lab=labels(s); lab['cases'][0]['expected_role']='task-clerk'
        r=scored(s,lab)['cases'][0]; self.assertTrue(r['task_clerk_technical_authority_missing']); self.assertFalse(r['labelled_acceptance_credit'])
        lab['cases'][0]['technical_lookup_authority']='operator-technical-scope'
        r=scored(s,lab)['cases'][0]; self.assertFalse(r['task_clerk_technical_authority_missing'])
        self.assertTrue(r['labelled_acceptance_credit']); self.assertFalse(r['external_claims_authenticated'])
        lab['cases'][0]['eligibility']='native-preferred'
        self.assertFalse(scored(s,lab)['cases'][0]['labelled_acceptance_credit'])
