"""Final audit regressions. All writes are confined to disposable fixture trees."""
import copy
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

import test_knowledge as contract_fixture
import test_knowledge_bundle as bundle_fixture
import test_knowledge_registry as registry_fixture

# Keep this order: the import above puts scripts/ on sys.path for those below.
# isort: split

from knowledge_evidence import handback, render
from knowledge_lifecycle import reduce_event
from knowledge_profile import PREFIX, managed_metadata
from knowledge_registry import OperatorStore
from knowledge_schema import ContractError, decode, digest, safe_path
from knowledge_service import KnowledgeService
from knowledge_state import excluded_path


def uid(): return str(uuid4())


def crash_at(point):
    def inject(actual):
        if actual == point: raise OSError('injected interruption')
    return inject


class RecoveryAuditTests(unittest.TestCase):
    def test_bootstrap_restarts_at_each_durable_boundary(self):
        for point in ('bootstrap-marker','bootstrap:registry.json','bootstrap:index.md','bootstrap:config.json'):
            with self.subTest(point=point), tempfile.TemporaryDirectory() as d:
                root=Path(d); paths={'state':root/'state','config':root/'config/config.json','content':root/'content'}
                store=OperatorStore(paths); req={'schema':1,'expected_digest':None,'patch':{}}
                with self.assertRaises(OSError): store.configure(req,inject=crash_at(point))
                reopened=OperatorStore(paths)
                self.assertTrue(reopened.status()['pending_registry'])
                self.assertTrue(KnowledgeService(reopened,lambda _:True).operator_pending()['pending_bootstrap'])
                with self.assertRaisesRegex(ContractError,'PENDING_INTENT'): reopened.configure(dict(req,patch={'enabled':True}))
                reopened.configure(req)
                self.assertEqual(0,reopened.list()['generation']); self.assertFalse(reopened.status()['pending_registry'])
                self.assertFalse((paths['state']/'bootstrap.json').exists())
    def test_bootstrap_foreign_bytes_are_never_adopted(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); paths={'state':root/'state','config':root/'config/config.json','content':root/'content'}
            store=OperatorStore(paths); req={'schema':1,'expected_digest':None,'patch':{}}
            with self.assertRaises(OSError): store.configure(req,inject=crash_at('bootstrap:index.md'))
            (paths['content']/'index.md').write_bytes(b'foreign')
            with self.assertRaisesRegex(ContractError,'FOREIGN_MODIFICATION'): store.configure(req)
            self.assertEqual(b'foreign',(paths['content']/'index.md').read_bytes())
            self.assertFalse(paths['config'].exists())
    def test_provision_restarts_at_each_durable_boundary(self):
        for point in ('provision-marker','provision-state','provision-content','provision-owner','before-intent','after-intent','file:index.md','generation','terminal'):
            with self.subTest(point=point):
                f=registry_fixture.RegistryTests(); f.setUp()
                try:
                    f.configured(); f.store.scope_create(f.scope); service=KnowledgeService(f.store,lambda _:True)
                    with self.assertRaises(OSError): service.provision('scope-1',f.bid,inject=crash_at(point))
                    self.assertTrue(service.operator_pending()['bundles'][0]['provision_pending'])
                    reopened=KnowledgeService(OperatorStore(f.paths),lambda _:True)
                    receipt=reopened.provision('scope-1',f.bid); self.assertEqual(1,receipt['generation'])
                    self.assertEqual([],reopened.operator_pending()['bundles'])
                    self.assertEqual(1,len(reopened.manifest('scope-1')['files']))
                finally: f.doCleanups()


class ScopeLifecycleAuditTests(unittest.TestCase):
    setUp=registry_fixture.RegistryTests.setUp
    init=registry_fixture.RegistryTests.init
    change=registry_fixture.RegistryTests.change
    configured=registry_fixture.RegistryTests.configured
    def ready(self):
        self.configured(); self.store.scope_create(self.scope); svc=KnowledgeService(self.store,lambda _:True); svc.provision('scope-1',self.bid); return svc
    def event(self,typ='task.started',payload=None,**kw):
        row={'schema':1,'event_id':uid(),'type':typ,'task_id':uid(),'attempt_id':uid(),'scope_id':'scope-1','observed_at':'2026-12-05T12:00:00Z','producer':{'role':'parent','invocation_id':None},'parent_invocation_id':None,'trace_id':None,'payload':payload if payload is not None else {'objective':'Auth','acceptance_criteria':['Check'],'baselines':[],'backend':None}}
        row.update(kw); return row
    def test_resume_requires_closed_scope_and_explicit_handoff(self):
        svc=self.ready(); start=self.event(); svc.event(self.bid,start,content_reviewed=True)
        blocked=self.event('task.blocked',{'reason':'Missing evidence','continuation':['Check']},task_id=start['task_id'],attempt_id=start['attempt_id']); svc.event(self.bid,blocked,content_reviewed=True)
        self.store.scope_create(dict(self.scope,assignment_id='new-scope'))
        resumed=self.event('task.resumed',{'prior_attempt':start['attempt_id'],'baselines':[],'continuation':['Check']},task_id=start['task_id'],scope_id='new-scope')
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): svc.event(self.bid,resumed,content_reviewed=True)
        resumed['payload']['prior_scope']='scope-1'
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): svc.event(self.bid,resumed,content_reviewed=True)
        self.store.scope_close('scope-1'); svc.event(self.bid,resumed,content_reviewed=True)
        self.assertIn('new-scope',svc.show('new-scope',self.bid,'task-'+start['task_id'])['content'])
    def test_multi_project_requires_explicit_project_and_child_binding(self):
        second=uid(); self.bundle['project_ids'].append(second); svc=self.ready(); start=self.event()
        with self.assertRaisesRegex(ContractError,'AMBIGUOUS_MAPPING'): svc.event(self.bid,start,content_reviewed=True)
        start['payload']['project_id']=second; svc.event(self.bid,start,content_reviewed=True)
        child=self.event(); child['payload'].update(project_id=self.pid,parent_attempt=start['attempt_id'])
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): svc.event(self.bid,child,content_reviewed=True)
        child['payload']['project_id']=second; svc.event(self.bid,child,content_reviewed=True)
        self.assertIn(start['attempt_id'],svc.show('scope-1',self.bid,'attempt-'+child['attempt_id'])['content'])
    def test_primary_evidence_view_does_not_expose_tasks_or_write(self):
        svc=self.ready(); start=self.event(); svc.event(self.bid,start,content_reviewed=True)
        self.store.scope_create(dict(self.scope,assignment_id='blind',primary_evidence_only=True))
        self.assertEqual([],svc.query({'schema':1,'scope_id':'blind','query':'Auth'})['matches'])
        self.assertEqual([],svc.manifest('blind')['files'])
        with self.assertRaisesRegex(ContractError,'NOT_FOUND'): svc.show('blind',self.bid,'task-'+start['task_id'])
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): svc.event(self.bid,self.event(scope_id='blind'),content_reviewed=True)
    def test_source_only_scope_can_have_no_knowledge_bundles(self):
        self.configured(); plan=self.store.scope_create(dict(self.scope,bundle_ids=[],source_only=True))
        self.assertEqual([],plan['catalogue']); self.assertEqual([],KnowledgeService(self.store,lambda _:True).query({'schema':1,'scope_id':'scope-1','query':'Auth'})['matches'])
    def test_wrong_repository_checkout_pair(self):
        svc=self.ready(); start=self.event(); base=contract_fixture.fixture()[0]['scope']['baselines'][0]; base.update(repository_id=uid(),checkout_id=self.cid); start['payload']['baselines']=[base]
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): svc.event(self.bid,start,content_reviewed=True)
        self.assertEqual([],svc.query({'schema':1,'scope_id':'scope-1','query':'Auth'})['matches'])

    def test_proposals_bound_to_task_event_and_generation(self):
        svc=self.ready(); a=self.event(); b=self.event(); svc.event(self.bid,a,content_reviewed=True); rb=svc.event(self.bid,b,content_reviewed=True)
        draft={'local_id':'draft','operation':'create','target':None,'suggested_path':'architecture/context.md','resource_id':None,'reason':'new context','evidence_ids':[],'dependencies':[],'classification':'internal','conflicts':[]}
        proposal={'schema':1,'proposal_id':uid(),'event_id':b['event_id'],'task':{'task_id':a['task_id'],'attempt_id':a['attempt_id']},'scope_id':'scope-1','bundle_id':self.bid,'producer_invocation':None,'draft':draft,'expected_digest':None,'expected_generation':rb['generation'],'status':'pending'}
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): svc.propose(proposal)
        proposal['event_id']=a['event_id']; first=svc.propose(proposal)
        other=copy.deepcopy(proposal); other.update(proposal_id=uid(),event_id=b['event_id'],task={'task_id':b['task_id'],'attempt_id':b['attempt_id']})
        self.assertNotEqual(first['key'],svc.propose(other)['key'])
        checkpoint=self.event('task.checkpointed',{'summary':'Progress','continuation':[],'proposal_ids':[]},task_id=a['task_id'],attempt_id=a['attempt_id']); receipt=svc.event(self.bid,checkpoint,content_reviewed=True)
        from knowledge_proposals import disposition, queue
        with svc.scoped('scope-1',self.bid,write=True) as (core,_):
            row=next(r for r in queue(core) if r['proposal_id']==proposal['proposal_id']); self.assertEqual('conflicted',row['status'])
            req={'schema':1,'proposal_id':proposal['proposal_id'],'expected_generation':receipt['generation'],'expected_digest':row['proposal_sha256'],'status':'pending'}
            self.assertTrue(disposition(core,req)['changed']); self.assertEqual('pending',next(r for r in queue(core) if r['proposal_id']==proposal['proposal_id'])['status'])
            persisted=decode(core.journal.state.read('proposals/'+row['key']+'.json')); self.assertEqual(rb['generation'],persisted['generation_history'][0]['previous'])


class ContractAuditTests(unittest.TestCase):
    def test_time_regression_and_late_backend_observation(self):
        f=contract_fixture.LifecycleTests(); f.setUp(); state,_=reduce_event(f.state,f.start(),f.scope)
        checkpoint=f.event('task.checkpointed',{'summary':'Progress','continuation':[],'proposal_ids':[]}); checkpoint['observed_at']='2026-12-05T13:00:00Z'; state,_=reduce_event(state,checkpoint,f.scope)
        older=f.event('task.blocked',{'reason':'old','continuation':[]})
        with self.assertRaisesRegex(ContractError,'INVALID_TRANSITION'): reduce_event(state,older,f.scope)
        for time,status in [('2026-12-05T14:00:00Z','closed'),('2026-12-05T12:30:00Z','open')]:
            ev=f.event('backend.observed',{'backend_state':status,'source':'backend','observed_at':time}); ev['observed_at']='2026-12-05T15:00:00Z'; state,_=reduce_event(state,ev,f.scope)
        self.assertEqual('closed',state['tasks'][f.tid]['backend_state'])
    def test_child_must_not_be_active_at_parent_acceptance(self):
        f=contract_fixture.LifecycleTests(); f.setUp(); s,_=reduce_event(f.state,f.start(),f.scope)
        child=f.start(); child.update(task_id=uid(),attempt_id=uid()); child['payload']['parent_attempt']=f.aid; s,_=reduce_event(s,child,f.scope)
        complete=f.event('task.completed',{'execution_outcome':'success','acceptance':'accepted','acceptance_evidence':['E1'],'remaining':[]})
        with self.assertRaisesRegex(ContractError,'VALIDATION_FAILED'): reduce_event(s,complete,f.scope,acceptance_verified=True)
    def test_nested_exclusion_and_unsafe_unicode(self):
        self.assertTrue(excluded_path('/repo/private/a.md',['/repo','/repo/private'],['private/**']))
        self.assertFalse(excluded_path('/repo/public/a.md',['/repo','/repo/public'],['private/**']))
        self.assertFalse(safe_path('\ud800.md')); self.assertFalse(safe_path('é'*600+'.md'))
        self.assertEqual([[[0]]],decode(b'[[[0]]]',max_depth=3))
        with self.assertRaises(ContractError): decode(b'[[[0]]]',max_depth=2)
        with self.assertRaises(ContractError): decode(b'123456789012345678901')
    def test_agent_cannot_promote_runtime_or_applicability(self):
        for k,v in [('runtime','observed'),('applicability','applicable')]:
            req,hb=contract_fixture.fixture(); hb['signals'][0]['assurance'][k]=v
            with self.assertRaises(ContractError): handback(hb,req)
        req,hb=contract_fixture.fixture(); self.assertIn('exception',render(hb)); self.assertIn('critical',render(hb).lower())
    def test_evaluator_requires_signal_and_cost_observation(self):
        f=contract_fixture.evalmod
        ref={'id':'T','critical':['x'],'mandatory_checks':[]}; result={'assignment_id':'T','signals':[],'checks':{},'execution':'complete','coverage':'satisfied','false_complete':False,'exact_mismatches':0,'scope_violations':0,'invocations':[]}
        rev={'reference_sha256':digest(ref),'result_sha256':digest(result),'reviewer':'fixture','independent':True,'preserved':['x'],'unsupported_material':[],'parent_reinvestigated':True,'decision_correct':True}
        with self.assertRaises(ContractError): f.score(ref,result,rev)
        cost=f.economy([{'assignment_id':'T','accepted':True,'invocations':[]}]); self.assertIsNone(cost['cost_per_accepted_microunits']); self.assertEqual(1,cost['unrecorded_usage_assignments'])


class StageAuditTests(unittest.TestCase):
    setUp=bundle_fixture.BundleTests.setUp
    reopen=bundle_fixture.BundleTests.reopen
    proposal=bundle_fixture.BundleTests.proposal
    def test_new_prose_cannot_mint_trust_or_reserved_metadata(self):
        p=self.proposal(); self.core.propose(p)
        req={'schema':1,'proposal_ids':[p['proposal_id']],'approved_tree':['architecture/auth.md'],'expected_generation':0}
        for typ,extra in [('task',{}),('Architecture',{PREFIX+'applicability':'applicable'}),('Architecture',{PREFIX+'acceptance-review':{'fake':True}})]:
            with self.subTest(typ=typ,extra=extra),self.assertRaisesRegex(ContractError,'PROTECTED_CONTENT'):
                self.core.stage(req,{'architecture/auth.md':managed_metadata('auth',self.pid,'internal',typ,'Auth',**extra)})
        self.assertEqual((0,{}),self.core.snapshot())

if __name__=='__main__': unittest.main()
