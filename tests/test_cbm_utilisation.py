"""Synthetic recorder replay and benchmark/fidelity regressions; not model validation."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import no_taskmaster  # noqa: F401
from test_install import BASE, I

sys.path.insert(0, str(BASE/'evals'))
sys.path.insert(0, str(BASE/'scripts'))
import cbm_benchmark as B
import cbm_utilisation as U
import observability as O


def event(hook, tid='T1', tool='search_graph', server='codebase-memory-mcp', mode='full', **extra):
    config = {'project':'/synthetic', 'mode':mode, 'capture_all':True, 'file_bytes':65536}
    if 'config' in extra:
        config.update(extra.pop('config'))
    raw = dict(session_id='S1', prompt_id='P1', hook_event_name=hook, tool_use_id=tid,
               tool_name=f'mcp__{server}__{tool}', agent_type='Investigator', agent_id='worker-1',
               tool_input={'project':'synthetic', 'query':'PRIVATE_PAYLOAD'}, **extra)
    return O.normalize(config, raw, clock=123)


def export(*events):
    return {'schema_version':2, 'record_type':'observed_session', 'ground_truth':False,
            'requires_human_review':True,'graph':O.graph(enumerate(events)), 'events':list(events)}


def success(tid='T1', **kw):
    return event('PostToolUse',tid,tool_response={'isError':False,'content':[{'type':'text','text':'PRIVATE_RESULT'}]}, **kw)


def native(hook, tid='N1', tool='Read', **kw):
    cfg={'project':'/synthetic','mode':'full','capture_all':True,'file_bytes':65536}
    raw={'session_id':'S1','prompt_id':'P1','hook_event_name':hook,'tool_use_id':tid,'tool_name':tool,
         'agent_type':'Investigator','agent_id':'worker-1','tool_input':{'file_path':'fixture.py'},'tool_response':'fixture'}
    raw.update(kw)
    return O.normalize(cfg,raw,clock=123)


def labels(session, ids=None):
    ids = [e['event_id'] for e in session['events']] if ids is None else ids
    completions = [e['event_id'] for e in session['events'] if e['event_id'] in ids and e['event_type']=='tool.completed']
    def j(state='pass'):
        return {'state':state,'basis':'original-criterion','event_ids':completions,'artifact_ref':'independent-artifact'}
    primary = [e for e in session['events'] if e['event_id'] in ids and e['actor_kind']=='subagent' and e['actor_id']=='worker-1']
    binding = {'project_id':primary[0]['project_id'],'session_id':primary[0]['session_id'],'actor_kind':'subagent','actor_id':'worker-1',
               'prompt_ids':sorted({e['prompt_id'] for e in primary if e['prompt_id'] is not None}), 'root_refs':['root-fixture'],
               'candidate_ref':'candidate-fixture','basis':'original-criterion','artifact_ref':'source-identity-fixture'} if primary else None
    return {'schema_version':1,'session_sha256':U.digest(session),'cbm_server':'codebase-memory-mcp',
            'independent_reference':True,'reviewer':'reviewer-1','cases':[{'case_id':'C1','assignment_id':'A1',
            'objective_id':'O1','variant':'C','attempt_id':'T1','expected_role':'investigator','eligibility':'graph-suitable',
            'basis':'original-criterion','event_ids':ids,'source_binding':binding,'judgements':{key:j() for key in U.JUDGEMENTS},
            'fallback_reason':j('not-needed'),'acceptance':dict(j('accepted'),artifact_ref='parent-acceptance')}]}


class CBMUtilisationTests(unittest.TestCase):
    def test_actual_normalized_envelope_and_exact_server(self):
        s=export(event('PreToolUse'),success(),event('PreToolUse','T2',server='other'),success('T2',server='other'))
        report=U.inventory(s)
        self.assertEqual(1,report['observed_counts']['tool.requested'])
        self.assertEqual('completed',report['operations'][0]['state'])
        self.assertEqual('reported-success',report['operations'][0]['results'][0]['semantic_observation'])
        self.assertEqual(len(U.canonical(s['events'][1]['payload']['tool_response'])),report['captured_response_bytes']['known_subtotal'])
        self.assertEqual(1,U.inventory(s,'other')['observed_counts']['tool.completed'])
        self.assertNotIn('PRIVATE_',json.dumps(report)); self.assertFalse(report['capture_completeness_established'])
        self.assertEqual('unknown',report['actual_usage'])

    def test_denial_failure_incomplete_orphan_admin_unknown(self):
        s=export(event('PreToolUse','T1'),event('PermissionDenied','T1'),event('PreToolUse','T2'),
                 event('PostToolUseFailure','T2'),event('PreToolUse','T3'),event('PermissionDenied','T4'),
                 event('PreToolUse','T5',tool='index_repository'),event('PreToolUse','T6',tool='future_tool'))
        r=U.inventory(s); self.assertEqual({'denied':1,'failed':1,'incomplete':3,'orphaned':1},r['operation_states'])
        self.assertEqual(1,r['administrative_request_count']); self.assertIn('unsupported',r['operations'][-1]['categories'])
        self.assertEqual('conflict-or-failure',U.score(s,labels(s))['cases'][0]['verdict'])

    def test_conflicting_terminal_duplicate_request_and_tool_mismatch(self):
        a=event('PreToolUse'); duplicate=copy.deepcopy(a); duplicate['event_id']='duplicate'
        for s in (export(a,success(),event('PostToolUseFailure')),export(a,duplicate,success()),
                  export(a,success(tool='search_code'))):
            with self.subTest(s=s['events'][-1]['event_type']):
                self.assertEqual('ambiguous',U.inventory(s)['operations'][0]['state'])
                self.assertFalse(U.score(s,labels(s))['cases'][0]['labelled_acceptance_credit'])

    def test_wrong_actor_missing_identity_and_mixed_session(self):
        a=event('PreToolUse'); b=success(); b['actor_id']='different'
        r=U.inventory(export(a,b)); self.assertEqual({'incomplete':1,'orphaned':1},r['operation_states'])
        b=success(); b['actor_kind']='unknown'; b['actor_id']=None
        self.assertIn('ambiguous',U.inventory(export(a,b))['operation_states'])
        b=success(); b['session_id']='S2'
        with self.assertRaises(ValueError): U.inventory(export(a,b))

    def test_malformed_invalid_outcome_duplicate_and_nonfinite(self):
        a=event('PreToolUse')
        for delta in ({'outcome':'observed_success'},{'actor_kind':'root'}, {'event_id':'secret\ntext'}, {'payload':{'bad':float('inf')}}):
            with self.subTest(delta=delta), self.assertRaises(ValueError): U.inventory(export(dict(a,**delta)))
        with self.assertRaises(ValueError): U.inventory(export(a,a))

    def test_mcp_error_and_unsupported_result_not_success(self):
        for payload, expected in (({'isError':True,'content':[]},'reported-error'),({'arbitrary':'text'},'unknown')):
            s=export(event('PreToolUse'),event('PostToolUse',tool_response=payload))
            r=U.score(s,labels(s)); self.assertEqual(expected,r['operations'][0]['results'][0]['semantic_observation'])
            self.assertFalse(r['cases'][0]['appropriate_observed_use'])

    def test_unknown_result_and_bound_recovery_are_not_clean_passes(self):
        s=export(event('PreToolUse'),success(mode='metadata'))
        self.assertEqual('unverified',U.score(s,labels(s))['cases'][0]['verdict'])
        self.assertFalse(U.score(s,labels(s))['cases'][0]['labelled_acceptance_credit'])
        # Native read request and result are separately observed and bound.
        cfg={'project':'/synthetic','mode':'full','capture_all':True,'file_bytes':65536}
        def native(hook):
            return O.normalize(cfg,{'session_id':'S1','prompt_id':'P1','hook_event_name':hook,'tool_use_id':'N1','tool_name':'Read','agent_type':'Investigator','agent_id':'worker-1','tool_input':{'file_path':'fixture.py'},'tool_response':'fixture'},clock=123)
        a,b=native('PreToolUse'),native('PostToolUse')
        s=export(event('PreToolUse'),event('PermissionDenied'),a,b); lab=labels(s)
        lab['cases'][0]['fallback_reason'].update(state='denied',event_ids=[s['events'][1]['event_id'],b['event_id']])
        r=U.score(s,lab)['cases'][0]; self.assertTrue(r['recovery_label_bound']); self.assertFalse(r['appropriate_observed_use']); self.assertTrue(r['labelled_acceptance_credit'])
        # Orphaned native completion cannot establish recovery.
        s=export(event('PreToolUse'),event('PermissionDenied'),b); lab=labels(s)
        lab['cases'][0]['fallback_reason'].update(state='denied',event_ids=[s['events'][1]['event_id'],b['event_id']])
        self.assertFalse(U.score(s,lab)['cases'][0]['labelled_acceptance_credit'])

    def test_capture_policy_and_same_argument_leads(self):
        s=export(event('PreToolUse'),success(),event('PreToolUse','T2'),success('T2'),
                 event('PreToolUse','T3',mode='metadata'),success('T3',mode='metadata'),
                 event('PreToolUse','T4',mode='basic'),success('T4',mode='basic'),
                 event('PreToolUse','T5',config={'agent_modes':{'Other':'metadata'}}),success('T5',config={'agent_modes':{'Other':'metadata'}}),
                 event('PreToolUse','T6'),success('T6',config={'file_bytes':1}))
        r=U.inventory(s); self.assertEqual(4,r['captured_response_bytes']['unknown_responses'])
        self.assertEqual(1,len(r['same_captured_argument_leads'])); self.assertTrue(r['duplicate_requests'].startswith('unknown'))
        self.assertNotIn('PRIVATE_',json.dumps(r))

    def test_bound_labels_empty_wrong_digest_event_reuse_and_artifact(self):
        s=export(event('PreToolUse'),success(),native('PreToolUse'),native('PostToolUse')); lab=labels(s)
        r=U.score(s,lab); self.assertTrue(r['cases'][0]['appropriate_observed_use']); self.assertFalse(r['task_acceptance_established'])
        empty=export(); r=U.score(empty,labels(empty)); self.assertEqual(0,r['labelled_unique_acceptances']); self.assertFalse(r['no_use_established'])
        for delta in ({'session_sha256':'wrong'},{'cbm_server':'other'},{'reviewer':'private / path'}):
            with self.subTest(delta=delta), self.assertRaises(ValueError): U.score(s,dict(lab,**delta))
        bad=copy.deepcopy(lab); bad['cases'][0]['judgements']['material_fidelity']['event_ids']=['unknown']
        with self.assertRaises(ValueError): U.score(s,bad)
        bad=copy.deepcopy(lab); bad['cases'].append(copy.deepcopy(bad['cases'][0])); bad['cases'][1]['case_id']='C2'
        with self.assertRaises(ValueError): U.score(s,bad)
        bad=copy.deepcopy(lab); bad['cases'][0]['judgements']['material_fidelity'].update(event_ids=[],artifact_ref=None)
        self.assertEqual('unverified',U.score(s,bad)['cases'][0]['verdict'])

    def test_private_cli_and_duplicate_json_refused_without_payload_echo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'session.json'; s=export(event('PreToolUse'),success())
            p.write_text(json.dumps(s)); p.chmod(0o600)
            cmd=[sys.executable,'-B',str(BASE/'evals/cbm_utilisation.py'),'inventory',str(p)]
            proc=subprocess.run(cmd,capture_output=True); self.assertEqual(0,proc.returncode,proc.stderr); self.assertNotIn(b'PRIVATE_',proc.stdout)
            p.chmod(0o644); self.assertEqual(2,subprocess.run(cmd,capture_output=True).returncode)
            p.chmod(0o600); p.write_text('{"PRIVATE_PAYLOAD":1,"PRIVATE_PAYLOAD":2}')
            proc=subprocess.run(cmd,capture_output=True); self.assertEqual(2,proc.returncode); self.assertNotIn(b'PRIVATE_',proc.stderr)
            p.unlink(); p.symlink_to('/etc/passwd'); self.assertEqual(2,subprocess.run(cmd,capture_output=True).returncode)


class PilotTests(unittest.TestCase):
    def test_frozen_truth_exact_source_and_adversarial_mutations(self):
        root=BASE/'evals/cbm-pilot'; index=json.loads((root/'index.json').read_text()); self.assertEqual(20,len(set(index['cases'])))
        for cid in index['cases']:
            p=root/'held-out'/f'{cid}.json'; self.assertEqual(index['truth_hashes'][p.name],hashlib.sha256(p.read_bytes()).hexdigest())
            t=json.loads(p.read_text()); case=json.loads((root/'public'/cid/'case.json').read_text())
            self.assertEqual(cid,t['case_id']); self.assertEqual(t['basis'],case['criteria']['id'])
            for v,truth in t['variants'].items():
                with self.subTest(case=cid,variant=v):
                    self.assertEqual(case['candidate_ids'][v],truth['candidate_id']); self.assertEqual(v!='clean',truth['expected_defect'])
                    for e in truth['required_evidence']:
                        raw=(root/'public'/cid/v/e['path']).read_bytes(); self.assertEqual(raw,bytes.fromhex(e['exact_bytes_hex']))
                        self.assertEqual(hashlib.sha256(raw).hexdigest(),e['sha256']); self.assertEqual(len(raw.splitlines()),e['end'])
                        self.assertTrue(any(e['path'].startswith(x+'/') for x in case['admitted_roots']))
                        if e['exact_text'] is not None: self.assertEqual(raw,e['exact_text'].encode())
                    self.assertEqual(len(truth['required_evidence']),len({e['evidence_id'] for e in truth['required_evidence']}))
                    if v=='adversarial': self.assertTrue(truth['synthetic_graph_fields']['synthetic'])
            self.assertNotEqual(t['variants']['clean']['inventory'],t['variants']['seeded']['inventory'])

    def test_fidelity_negative_mutations_and_duplicate_occurrences(self):
        spec=importlib.util.spec_from_file_location('pilot_fidelity',BASE/'evals/cbm-pilot/fidelity.py')
        F=importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
        source={'id':'n:0042','edge':'e:0007','direction':'caller-to-callee','qualifier':'on failure',
                'candidate':'C17','path':'Src/Ä.py','range':[2,3],'code':'    if x:\n        raise Error()',
                'requirement':'R01','provenance':'event:E1'}
        other=dict(source,provenance='event:E2')
        truth=[source,other]
        self.assertTrue(F.compare(truth,copy.deepcopy(truth))['exact'])
        for delta in ({'id':'n:42'},{'edge':'e:7'},{'direction':'callee-to-caller'},{'qualifier':''},
                      {'candidate':'C18'},{'path':'src/Ä.py'},{'range':[2,2]},{'code':'if x:\n    raise Error()'},
                      {'code':'    if x: ...'},{'requirement':'R02'},{'provenance':'event:E3'}):
            self.assertFalse(F.compare(truth,[dict(source,**delta),other])['exact'],delta)
        self.assertEqual(1,F.compare(truth,[source])['missing_count'])
        self.assertTrue(F.compare(truth,[other,source])['order_changed'])
        self.assertFalse(F.compare(truth,[{'sha256':'digest-only'}])['exact'])

    def test_full_pilot_plan_and_all_unrun_arms(self):
        root=BASE/'evals/cbm-pilot'
        plan=json.loads((root/'pilot.plan.json').read_text()); controls=json.loads((root/'pilot.controls.json').read_text())['controls']
        self.assertEqual(360,len(plan['planned'])); self.assertEqual(60,len(controls)); self.assertEqual(360,len(B.aggregate(plan)['unrun_trials']))
        for row in plan['planned']:
            ctrl=controls[row['control_ref']]; self.assertEqual(row['assignment_id'],ctrl['case_id']+':'+ctrl['source_variant'])
            self.assertEqual(ctrl['truth_sha256'],hashlib.sha256((root/'held-out'/f"{ctrl['case_id']}.json").read_bytes()).hexdigest())
            self.assertIsNone(ctrl['effective_model'])

    def test_executable_clean_and_seeded_test_surface(self):
        root=BASE/'evals/cbm-pilot/public'
        for case,expected in [('P14-excluded-test',0),('P15-failure-path',1)]:
            for variant in ('clean','seeded'):
                cwd=root/case/variant/'repo'
                run=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s','tests','-v'],cwd=cwd,capture_output=True,text=True,timeout=10)
                self.assertIn('Ran 1 test',run.stderr)
                self.assertEqual(0 if variant=='clean' else expected,run.returncode,run.stderr)

    def test_marker_missing_duplicate_and_task_clerk_exception(self):
        for text in ('missing',I.RETRIEVAL_MARKER*2):
            with self.assertRaises(ValueError): I.render_retrieval('investigator.md',text)
        with self.assertRaises(ValueError): I.render_retrieval('task-clerk.md',I.RETRIEVAL_MARKER)
        cfg={'server':'graph-local','turns':None,'tools':list(I.MCP)}
        rendered=I.render(cfg)
        for rel,content in rendered.items():
            if rel.startswith('.claude/agents/'):
                self.assertEqual(0 if rel==I.TASK_CLERK else 1,content.count(b'## Evidence-preserving retrieval'))
                self.assertNotIn(b'@RETRIEVAL_CONTRACT@',content)


def benchmark():
    plan=[{'assignment_id':'task','objective_id':'objective','variant':v,'repeat':0,'role':'investigator','control_ref':'control','cache_policy':'cold'} for v in B.ARMS]
    quality={k:'pass' for k in B.QUALITY}
    def attempt(v,ident,status,cost):
        return {'assignment_id':'task','objective_id':'objective','variant':v,'repeat':0,'attempt_id':ident,'status':status,
                'acceptance_ref':f'parent-review-{v}-{ident}' if status=='accepted' else None,'quality':dict(quality,acceptance='pass' if status=='accepted' else 'fail'),
                'quality_evidence':{k:{'basis':f'criterion-{k}','artifact_ref':f'quality-{v}-{ident}-{k}'} for k in B.QUALITY-{'acceptance'}},'attribution_complete':True,
                'stages':[{'stage_id':'retrieval','stage':'retrieval','usage':{k:1 for k in B.USAGE},'cost':cost,'measurement_ref':f'synthetic-measurement-{v}-{ident}','nonoverlapping_usage':True,'cost_basis':'synthetic','usage_basis':'synthetic','price_ref':'synthetic-price'}],
                'wall_ms':1,'retrieval_bytes':2,'operator_rework_ms':0}
    return {'schema_version':1,'experiment_id':'synthetic','currency':'GBP','synthetic':True,'planned':plan,
            'attempts':[attempt('A','a','rejected','0.10'),attempt('A','b','accepted','0.20'),attempt('B','a','accepted',None)]}


class BenchmarkTests(unittest.TestCase):
    def test_all_attempts_unknown_and_unrun(self):
        r=B.aggregate(benchmark()); self.assertEqual('0.30',r['arms']['A']['cost_per_accepted_unit']); self.assertEqual(2,r['arms']['A']['attempts'])
        self.assertIsNone(r['arms']['B']['total_cost']); self.assertEqual(1,r['arms']['C']['unrun_trials']); self.assertIsNone(r['arms']['C']['cost_per_accepted_unit'])
    def test_duplicate_acceptance_overlapping_and_incomplete(self):
        m=benchmark(); m['attempts'][1]['stages'][0]['nonoverlapping_usage']=False; m['attempts'][1]['attribution_complete']=False
        r=B.aggregate(m); self.assertIsNone(r['arms']['A']['total_cost']); self.assertIsNone(r['attempts'][1]['total_tokens'])
        m['attempts'].append(dict(m['attempts'][1],attempt_id='dup'))
        with self.assertRaises(ValueError): B.aggregate(m)
    def test_accepted_repeats_count_once_and_costs_include_both(self):
        m=benchmark()
        m['planned'] += [dict(p,repeat=1) for p in m['planned']]
        repeated=copy.deepcopy(m['attempts'][1]); repeated.update(repeat=1,acceptance_ref='parent-repeat-1'); repeated['stages'][0]['measurement_ref']='measurement-repeat-1'; m['attempts'].append(repeated)
        r=B.aggregate(m); self.assertEqual(2,r['arms']['A']['labelled_accepted_attempts'])
        self.assertEqual(1,r['arms']['A']['labelled_unique_acceptances']); self.assertEqual('0.50',r['arms']['A']['cost_per_accepted_unit'])

    def test_quality_failure_prevents_credit_zero_acceptance_and_unmatched(self):
        m=benchmark(); m['attempts'][1]['quality']['fidelity']='fail'; r=B.aggregate(m)
        self.assertEqual(0,r['arms']['A']['labelled_unique_acceptances']); self.assertIsNone(r['arms']['A']['cost_per_accepted_unit'])
        m['planned'][0]['control_ref']='other'
        with self.assertRaises(ValueError): B.aggregate(m)
