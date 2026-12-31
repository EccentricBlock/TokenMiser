"""Offline candidate regression. No host mutation, model calls or upstream execution."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'scripts'))
from knowledge_evidence import handback, render, verify_exact
from knowledge_lifecycle import reduce_event
from knowledge_schema import ContractError, D, decode, digest, raw_hash
from knowledge_state import configure_plan, defaults, scope_plan
from knowledge_yaml import frontmatter

spec=importlib.util.spec_from_file_location('knowledge_eval',BASE/'evals/knowledge.py')
evalmod=importlib.util.module_from_spec(spec); spec.loader.exec_module(evalmod)

def uid(): return str(uuid4())

def fixture():
    base=dict(repository_id='repo',checkout_id='checkout',revision='abc',snapshot_id=None,dirty=False,environment='test',origin='parent-independent')
    scope=dict(roots=[dict(root_id='root',path='/tmp/example')],exclusions=[],scope_id=None,baselines=[base])
    req=dict(schema=2,investigation_id='invest',objective='inspect',scope=scope,task=None,coverage='exhaustive',corpus=[dict(root_id='root',path='a.md',start=1,end=2)],capabilities=['extract'],disclosure='evidence',required_signals=[],required_evidence=[],prior_evidence=[],source_only=True,soft_limits=None)
    e=dict(id='E1',source=dict(kind='file',baseline=base,path='a.md',start=1,end=2,file_sha256=raw_hash(b'a\nb\n'),resource=None,version=None,observed_at=None),state='inline',excerpt='a\nb',excerpt_sha256=raw_hash(b'a\nb'),persistent_id=None,language='text',limitations=[])
    assurance=dict(exactness='unchecked',applicability='unknown',semantic_support='unassessed',independent='not-performed',runtime='not-observed',authority='observation')
    signal=dict(id='F1',kind='observation',tags=['exception'],claim='a unless b',applicability=None,evidence_ids=['E1'],counterevidence_ids=[],limitations=[],significance=None,critical=True,negative_scope=None,assurance=assurance)
    hb=dict(schema=2,investigation_id=req['investigation_id'],task=None,objective=req['objective'],execution='complete',coverage_mode='exhaustive',coverage_status='satisfied',evidence_support='sufficient',reasoning='parent-review',disclosure='evidence',capabilities=['extract'],scope=scope,baselines=[base],conclusion='observed',signals=[signal],evidence=[e],ledger=[dict(root_id='root',path='a.md',start=1,end=2,state='inspected',eof=True,reason=None)],discovery=[],discovery_complete=True,continuations=[],incidents=[],proposals=[])
    return copy.deepcopy(req),copy.deepcopy(hb)

class ContractTests(unittest.TestCase):
    def test_strict_json(self):
        for raw in (b'{"a":1,"a":2}',b'{"a":NaN}',b'{"a":1.0}',b'{}{}',b'\xff',b'['*33+b']'*33,b'```json\n{}\n```\nextra'):
            with self.subTest(raw=raw),self.assertRaises(ContractError): decode(raw,fenced=True)
        self.assertEqual({},decode(b'```json\n{}\n```',fenced=True))
    def test_request_and_handback_valid_and_render(self):
        req,hb=fixture(); self.assertTrue(handback(hb,req)['format_valid']); self.assertFalse(handback(hb,req)['independent_acceptance']); self.assertIn('a.md:1-2',render(hb)); self.assertIn('```text\na\nb\n```',render(hb))
        for val in ('signal','evidence','extended'):
            req['disclosure']=hb['disclosure']=val; self.assertTrue(handback(hb,req)['format_valid'])
    def test_unknown_missing_and_bool_fields(self):
        for edit in (lambda h:h.update(unexpected=True),lambda h:h.pop('scope'),lambda h:h.update(schema=True),lambda h:h['evidence'][0]['source'].update(start=True)):
            req,hb=fixture(); edit(hb)
            with self.assertRaises(ContractError): handback(hb,req)
    def test_dangling_reference_and_self_verification(self):
        for edit in (lambda h:h['signals'][0].update(evidence_ids=['absent']),lambda h:h['signals'][0]['assurance'].update(independent='confirmed'),lambda h:h['signals'][0]['assurance'].update(exactness='matched')):
            req,hb=fixture(); edit(hb)
            with self.assertRaises(ContractError): handback(hb,req)
    def test_source_only_scope_and_coverage(self):
        for edit in (lambda h:h['ledger'][0].update(end=1),lambda h:h['ledger'][0].update(state='search-only'),lambda h:h['ledger'][0].update(root_id='foreign'),lambda h:h['ledger'][0].update(path='../secret'),lambda h:h['ledger'][0].update(path='a%2f..'),lambda h:h.update(discovery_complete=False)):
            req,hb=fixture(); edit(hb)
            with self.assertRaises(ContractError): handback(hb,req)
    def test_unresolved_published_reference_is_partial(self):
        req,hb=fixture(); hb['evidence'][0].update(state='published',excerpt=None,excerpt_sha256=None,persistent_id='ev-x')
        self.assertTrue(handback(hb,req)['limitations'])
    def test_exact_parent_baseline_mismatch(self):
        req,hb=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'a.md'; p.write_bytes(b'a\nb\n'); e=hb['evidence']
            self.assertEqual('pass',verify_exact(e,tmp,{'a.md':raw_hash(p.read_bytes())})['status'])
            old=raw_hash(p.read_bytes()); p.write_bytes(b'a\nc\n'); e[0]['source']['file_sha256']=raw_hash(p.read_bytes()); e[0]['excerpt']='a\nc'
            self.assertEqual('baseline-mismatch',verify_exact(e,tmp,{'a.md':old})['results'][0]['status'])
    def test_negative_signal_and_exhaustive_eof(self):
        req,hb=fixture(); hb['signals'][0]['kind']='negative'
        with self.assertRaises(ContractError): handback(hb,req)
        req,hb=fixture(); req['corpus'][0]['end']=None; hb['ledger'][0]['eof']=False
        with self.assertRaises(ContractError): handback(hb,req)
    def test_schema_artifacts(self):
        for name in D:
            obj=json.loads((BASE/'schemas'/f'{name}.json').read_text()); self.assertEqual(D[name],obj['$defs'][name]); self.assertEqual('#/$defs/'+name,obj['$ref'])
    def test_all_capabilities(self):
        req,hb=fixture(); req['capabilities']=hb['capabilities']=['locate','trace','extract','reconcile','enumerate','scan','verify']; self.assertTrue(handback(hb,req)['format_valid'])

class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.bid,self.pid,self.hid,self.tid,self.aid=[uid() for _ in range(5)]
        self.scope=dict(schema=1,assignment_id='s',harness_id=self.hid,bundle_ids=[self.bid],repository_ids=[],checkout_ids=[],source_roots=[],exclusions=[],classification_ceiling='internal',source_only=False)
        self.state=dict(bundle_id=self.bid,project_id=self.pid)
    def event(self,kind,payload,attempt=None):
        return dict(schema=1,event_id=uid(),type=kind,task_id=self.tid,attempt_id=attempt or self.aid,scope_id='s',observed_at='2026-12-05T12:00:00Z',producer=dict(role='parent',invocation_id=None),parent_invocation_id=None,trace_id=None,payload=payload)
    def start(self): return self.event('task.started',dict(objective='inspect',acceptance_criteria=['check'],baselines=[],backend=None))
    def test_idempotency_and_conflict(self):
        ev=self.start(); s,r=reduce_event(self.state,ev,self.scope); s2,r2=reduce_event(s,ev,self.scope); self.assertEqual((s,r),(s2,r2)); ev['payload']['objective']='changed'
        with self.assertRaises(ContractError): reduce_event(s,ev,self.scope)
        self.assertNotIn('tasks',self.state)
    def test_block_resume_completion_and_backend_independence(self):
        s,_=reduce_event(self.state,self.start(),self.scope)
        s,_=reduce_event(s,self.event('backend.observed',dict(backend_state='closed',source='backend',observed_at='2026-12-05T12:00:00Z')),self.scope)
        self.assertEqual('active',s['tasks'][self.tid]['execution'])
        s,_=reduce_event(s,self.event('task.blocked',dict(reason='missing',continuation=['retry'])),self.scope)
        new=uid(); s,_=reduce_event(s,self.event('task.resumed',dict(prior_attempt=self.aid,baselines=[],continuation=['retry']),new),self.scope)
        self.assertEqual('blocked',s['attempts'][self.aid]['execution']); self.assertIsNotNone(s['attempts'][self.aid]['ended_at'])
        end=self.event('task.completed',dict(execution_outcome='success',acceptance='accepted',acceptance_evidence=['E'],remaining=[]),new)
        with self.assertRaises(ContractError): reduce_event(s,end,self.scope)
        s,_=reduce_event(s,end,self.scope,acceptance_verified=True); task=s['tasks'][self.tid]; self.assertEqual(('finished','accepted','pending'),(task['execution'],task['acceptance'],task['knowledge']))
    def test_invalid_transition_and_failure(self):
        s,_=reduce_event(self.state,self.start(),self.scope)
        with self.assertRaises(ContractError): reduce_event(s,self.start(),self.scope)
        s,_=reduce_event(s,self.event('task.interrupted',dict(reason='stop',continuation=['next'])),self.scope)
        with self.assertRaises(ContractError): reduce_event(s,self.event('task.checkpointed',dict(summary='late',continuation=[],proposal_ids=[])),self.scope)
        s,_=reduce_event(s,self.event('task.abandoned',dict(reason='stop',continuation=[])),self.scope); self.assertEqual('abandoned',s['tasks'][self.tid]['execution'])

class PolicyTests(unittest.TestCase):
    def test_default_status_and_block_no_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            env=dict(os.environ,HOME=tmp,XDG_DATA_HOME='relative',XDG_CONFIG_HOME=tmp+'/config',XDG_STATE_HOME=tmp+'/state')
            def run(*args): return subprocess.run([sys.executable,'-B',str(BASE/'scripts/knowledge.py'),*args],env=env,capture_output=True,text=True)
            status=run('status'); self.assertEqual(0,status.returncode); self.assertFalse(json.loads(status.stdout)['data']['effective_available']); self.assertEqual(2,run('publish','--transaction','T','--expected-generation','1','--receipt','a').returncode); self.assertEqual([],list(Path(tmp).iterdir()))
    def test_config_cas_limits_and_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); loc=dict(content=p/'data',config=p/'config'/'config.json',state=p/'state'); old=defaults(loc['content'])
            req=dict(schema=1,expected_digest=digest(old),patch=dict(limits=dict(candidates=12)))
            self.assertEqual(12,configure_plan(old,req,loc)['config']['limits']['candidates'])
            for patch in (dict(limits=dict(candidates=True)),dict(content_root=str(p/'state')),dict(policy=dict(allowed_classifications=['restricted']))):
                with self.assertRaises(ContractError): configure_plan(old,dict(req,patch=patch),loc)
            with self.assertRaises(ContractError): configure_plan(old,dict(req,expected_digest=None),loc)
    def test_scoped_catalogue(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); loc=dict(content=p/'data',config=p/'config'/'config.json',state=p/'state'); h=p/'harness'; h.mkdir(mode=0o700); bid,pid,hid,rid,cid,other=[uid() for _ in range(6)]; repo=h/'repo'; repo.mkdir(mode=0o700)
            c=defaults(loc['content']); c['enabled']=True;c['harnesses']=[dict(id=hid,root=str(h),enabled=True,bundle_ids=[bid],repository_ids=[rid])]
            registry=dict(schema=1,generation=0,bundles=[dict(id=bid,slug='allowed',title='Allowed',description='',project_ids=[pid],classification='internal',enabled=True),dict(id=other,slug='private',title='Private',description='',project_ids=[uid()],classification='internal',enabled=True)],repositories=[dict(id=rid,project_id=pid,checkouts=[dict(id=cid,root=str(repo))])])
            s=dict(schema=1,assignment_id='s',harness_id=hid,bundle_ids=[bid],repository_ids=[rid],checkout_ids=[cid],source_roots=[str(repo)],exclusions=[],classification_ceiling='internal',source_only=False)
            self.assertEqual([bid],[b['id'] for b in scope_plan(s,c,registry,loc)['catalogue']]); s['bundle_ids']=[other]
            with self.assertRaises(ContractError): scope_plan(s,c,registry,loc)
    def test_yaml_scalar_and_adversarial(self):
        try: import ruamel.yaml  # noqa: F401, I001  (one-line availability probe: skips the test when absent)
        except ImportError: self.skipTest('optional dependency missing')
        meta,body=frontmatter(b'---\ntype: concept\na: on\nb: yes\nc: 012\nd: 0o12\ne: null\nf: true\n---\nBody\n')
        self.assertEqual(('on','yes',12,10,None,True),(meta['a'],meta['b'],meta['c'],meta['d'],meta['e'],meta['f'])); self.assertEqual('Body\n',body)
        for text in ('a: 1\na: 2','a: &anchor x\nb: *anchor','a: !!str x','a: {<<: x}','1: a','a: '+ '['*40+'0'+']'*40):
            with self.assertRaises(ContractError): frontmatter(('---\n'+text+'\n---\n').encode())

class EvaluationTests(unittest.TestCase):
    def test_missing_qualifier_not_masked_by_parent_rework(self):
        ref=dict(id='T',critical=['qualifier'],mandatory_checks=['test']); result=dict(assignment_id='T',signals=[],checks={'test':'pass'},execution='complete',coverage='satisfied',false_complete=False,exact_mismatches=0,scope_violations=0,invocations=[])
        review=dict(reference_sha256=digest(ref),result_sha256=digest(result),reviewer='oracle',independent=True,preserved=[],unsupported_material=False,parent_reinvestigated=True,decision_correct=True)
        self.assertFalse(evalmod.score(ref,result,review)['accepted']); review['preserved']=['qualifier']; result['signals']=['qualifier']; review['result_sha256']=digest(result); self.assertTrue(evalmod.score(ref,result,review)['accepted']); review['unsupported_material']=True; self.assertFalse(evalmod.score(ref,result,review)['accepted'])
    def test_cost_includes_failed_attempts_and_unknowns(self):
        rows=[dict(assignment_id='a',accepted=False,invocations=[dict(id='1',cost_microunits=2)]),dict(assignment_id='b',accepted=True,invocations=[dict(id='2',cost_microunits=3)])]
        self.assertEqual(5,evalmod.economy(rows)['cost_per_accepted_microunits']); rows[0]['invocations'][0]['cost_microunits']=None; self.assertIsNone(evalmod.economy(rows)['cost_per_accepted_microunits']); rows[1]['invocations'][0]['id']='1'
        with self.assertRaises(ContractError): evalmod.economy(rows)

class JournalTests(unittest.TestCase):
    def setUp(self):
        from knowledge_publish import Journal
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name); self.content=p/'content'; self.state=p/'state'; self.content.mkdir(mode=0o700); self.state.mkdir(mode=0o700); self.journal=Journal(self.content,self.state,wait_ms=20)
    def test_cas_and_recovery_at_each_effect(self):
        from knowledge_publish import Journal
        changes={'a.md':(None,b'a'),'index.md':(None,b'i')}
        for boundary in ('before-intent','after-intent','file:a.md','file:index.md','generation','terminal'):
            for strategy in ('forward','rollback'):
                with self.subTest(boundary=boundary,strategy=strategy), tempfile.TemporaryDirectory() as tmp:
                    c=Path(tmp)/'content'; s=Path(tmp)/'state'; c.mkdir(mode=0o700); s.mkdir(mode=0o700); j=Journal(c,s)
                    def inject(b, boundary=boundary):
                        if b==boundary: raise OSError('synthetic interruption')
                    with self.assertRaises(OSError): j.apply(0,changes,inject=inject)
                    j.recover(strategy)
                    committed=boundary=='terminal' or boundary!='before-intent' and strategy=='forward'
                    self.assertEqual(int(committed),j.generation()[1]['generation']); self.assertEqual(b'a' if committed else None,j.content.read('a.md')); self.assertEqual(b'i' if committed else None,j.content.read('index.md'))
        self.journal.apply(0,changes)
        with self.assertRaises(ContractError): self.journal.apply(0,{'a.md':(b'a',b'b')})
    def test_foreign_change_stops_before_recovery_effects(self):
        def inject(boundary):
            if boundary=='after-intent': raise OSError('interrupted')
        with self.assertRaises(OSError): self.journal.apply(0,{'a.md':(None,b'a'),'b.md':(None,b'b')},inject=inject)
        self.journal.content.replace('b.md',None,b'foreign')
        with self.assertRaises(ContractError): self.journal.recover('forward')
        self.assertIsNone(self.journal.content.read('a.md')); self.assertEqual(b'foreign',self.journal.content.read('b.md'))
    def test_links_permissions_and_lock(self):
        (self.content/'bad').symlink_to('/etc/passwd')
        with self.assertRaises(OSError): self.journal.apply(0,{'bad':(None,b'x')})
        self.journal.content.replace('source',None,b'a'); os.link(self.content/'source',self.content/'hard')
        with self.assertRaises(ContractError): self.journal.content.read('hard')
        with self.journal.state.lock(10):
            with self.assertRaises(ContractError): self.journal.apply(0,{'new':(None,b'x')})
        self.assertFalse((self.state/'intent.json').exists())

class EvidenceIdentityAndQueryTests(unittest.TestCase):
    def test_identity_requires_parent_binding_and_distinguishes_baselines(self):
        from knowledge_evidence import evidence_identity
        req,hb=fixture(); e=hb['evidence'][0]; binding=raw_hash(b'parent baseline'); kw=dict(parent_verified=True,snapshot_binding=binding)
        first=evidence_identity('bundle',e,**kw); self.assertEqual(first,evidence_identity('bundle',e,**kw))
        with self.assertRaises(ContractError): evidence_identity('bundle',e)
        changed=copy.deepcopy(e); changed['source']['baseline']['checkout_id']='other'; self.assertNotEqual(first,evidence_identity('bundle',changed,**kw))
        changed=copy.deepcopy(e); changed['source']['start']=2; self.assertNotEqual(first,evidence_identity('bundle',changed,**kw))
        changed=copy.deepcopy(e); changed['state']='redacted'; self.assertNotEqual(first,evidence_identity('bundle',changed,redaction_variant='mask',**kw))
    def test_candidate_scope_no_leak_and_source_only(self):
        from knowledge_query import candidates
        a,b,h=uid(),uid(),uid(); scope=dict(schema=1,assignment_id='s',harness_id=h,bundle_ids=[a],repository_ids=[],checkout_ids=[],source_roots=[],exclusions=[],classification_ceiling='internal',source_only=False)
        def rec(bid,title,classification='internal'):
            return dict(ref=dict(bundle_id=bid,concept_id='one'),path='architecture/a.md',title=title,type='concept',classification=classification,applicability='unknown',assurance_summary='unassessed',evidence_ids=[],text='auth')
        q=dict(schema=1,scope_id='s',query='auth',limit=1)
        result=candidates(q,scope,[rec(a,'auth'),rec(b,'private'),rec(a,'restricted','restricted')],{a:1,b:2}); self.assertEqual([a],list(result['generations'])); self.assertEqual(['auth'],[r['title'] for r in result['matches']]); self.assertFalse(result['truncated'])
        with self.assertRaises(ContractError): candidates(dict(q,bundle_ids=[b]),scope,[],{})
        with self.assertRaises(ContractError): candidates(dict(q,cursor='bad'),scope,[],{})
        self.assertEqual([],candidates(dict(q,source_only=True),scope,[rec(a,'auth')],{a:1})['matches'])
    def test_parent_can_compute_missing_excerpt_digest(self):
        req,hb=fixture(); hb['evidence'][0]['excerpt_sha256']=None
        self.assertTrue(handback(hb,req)['limitations'])
