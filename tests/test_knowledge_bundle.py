"""Synthetic bundle transaction tests. Native upstream validator is NOT exercised."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from uuid import uuid4
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'scripts'))
from knowledge_bundle import BundleCore
from knowledge_profile import PREFIX, managed_metadata, assemble, parse_concept, link_target, dependency_applicability
from knowledge_schema import ContractError, raw_hash
from knowledge_query import candidates

def uid(): return str(uuid4())

class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); root=Path(self.temp.name)
        self.content=root/'content'; self.state=root/'state'; self.content.mkdir(mode=0o700); self.state.mkdir(mode=0o700)
        self.bid,self.pid,self.hid,self.task,self.attempt= [uid() for _ in range(5)]
        self.bundle={'id':self.bid,'slug':'fixture','title':'Synthetic','description':'Fixture only','project_ids':[self.pid],'classification':'internal','enabled':True}
        self.scope={'schema':1,'assignment_id':'scope','harness_id':self.hid,'bundle_ids':[self.bid],'repository_ids':[],'checkout_ids':[],'source_roots':[],'exclusions':[],'classification_ceiling':'internal','source_only':False}
        self.root=self.content/'projects'/'tasks'/self.task
        for p in (self.content/'projects',self.content/'projects'/'tasks',self.root,self.root/'attempts',self.root/'events',self.content/'architecture'): p.mkdir(mode=0o700)
        self.core=self.reopen()
    def reopen(self,validator=lambda files: True): return BundleCore(self.content,self.state,self.bundle,self.scope,validator)
    def event(self,kind,payload,attempt=None): return {'schema':1,'event_id':uid(),'type':kind,'task_id':self.task,'attempt_id':attempt or self.attempt,'scope_id':'scope','observed_at':'2026-12-05T12:00:00Z','producer':{'role':'parent','invocation_id':None},'parent_invocation_id':None,'trace_id':None,'payload':payload}
    def start(self): return self.event('task.started',{'objective':'Investigate auth','acceptance_criteria':['Verify auth'],'baselines':[],'backend':None})
    def test_durable_lifecycle_retry_and_resume(self):
        event=self.start(); r=self.core.event(event,content_reviewed=True); self.assertEqual(1,r['generation']); self.assertEqual(r,self.reopen().event(event,content_reviewed=True))
        self.assertEqual(1,self.core.snapshot()[0]); self.assertTrue((self.root/'task.md').exists()); self.assertTrue((self.root/'events'/(event['event_id']+'.md')).exists())
        bad=copy.deepcopy(event); bad['payload']['objective']='different'
        with self.assertRaisesRegex(ContractError,'DIGEST_CONFLICT'): self.core.event(bad,content_reviewed=True)
        core=self.reopen(); core.event(self.event('task.blocked',{'reason':'gap','continuation':['read source']}),content_reviewed=True)
        aid=uid(); core.event(self.event('task.resumed',{'prior_attempt':self.attempt,'baselines':[],'continuation':['read source']},aid),content_reviewed=True)
        end=self.event('task.completed',{'execution_outcome':'failure','acceptance':'rejected','acceptance_evidence':[],'remaining':['gap']},aid)
        core.event(end,content_reviewed=True); gen,files=core.snapshot(); self.assertEqual(4,gen)
        self.assertEqual(('finished','rejected','pending'),tuple(core._event_state(files)['tasks'][self.task][k] for k in ('execution','acceptance','knowledge')))
        self.assertEqual(4,len(core._event_state(files)['events']))
    def test_pending_event_recovery_and_receipt(self):
        e=self.start()
        def inject(boundary):
            if boundary.startswith('file:'): raise OSError('fixture interrupted')
        with self.assertRaises(OSError): self.core.event(e,content_reviewed=True,inject=inject)
        with self.assertRaisesRegex(ContractError,'PENDING_INTENT'): self.reopen().snapshot()
        self.reopen().journal.recover('forward'); r=self.reopen().event(e,content_reviewed=True)
        self.assertEqual(1,r['generation']); self.assertEqual(1,len(self.core._event_state(self.core.snapshot()[1])['events']))
    def test_journal_creates_directories_and_removes_on_rollback(self):
        j=self.core.journal
        def crash(boundary):
            if boundary=='directory:new/deep': raise OSError('interruption')
        with self.assertRaises(OSError): j.apply(0,{'new/deep/a.md':(None,b'a')},inject=crash)
        self.assertTrue((self.content/'new'/'deep').exists()); j.recover('rollback'); self.assertFalse((self.content/'new').exists())
        j.apply(0,{'new/deep/a.md':(None,b'a')}); self.assertEqual(b'a',(self.content/'new'/'deep'/'a.md').read_bytes())
    def test_query_pagination_generation_and_related_cycle(self):
        def row(ident,other):
            return {'ref':{'bundle_id':self.bid,'concept_id':ident},'path':ident+'.md','title':'auth '+ident,'type':'Architecture','classification':'internal','applicability':'unknown','assurance_summary':'unassessed','evidence_ids':[],'text':'auth','related':[{'bundle_id':self.bid,'concept_id':other}]}
        rows=[row('a','b'),row('b','a'),row('c','a')]; q={'schema':1,'scope_id':'scope','query':'auth','limit':1,'related_to':{'bundle_id':self.bid,'concept_id':'a'}}
        first=candidates(q,self.scope,rows,{self.bid:1}); self.assertEqual('a',first['matches'][0]['ref']['concept_id']); self.assertTrue(first['next_cursor'])
        nxt=dict(q,cursor=first['next_cursor']); self.assertEqual('b',candidates(nxt,self.scope,rows,{self.bid:1})['matches'][0]['ref']['concept_id'])
        with self.assertRaisesRegex(ContractError,'STALE_CURSOR'): candidates(nxt,self.scope,rows,{self.bid:2})
        with self.assertRaisesRegex(ContractError,'STALE_CURSOR'): candidates(dict(nxt,query='other'),self.scope,rows,{self.bid:1})
    def test_native_validation_gate_and_parent_approval(self):
        e=self.start()
        with self.assertRaisesRegex(ContractError,'VALIDATION_FAILED'): self.core.event(e)
        with self.assertRaisesRegex(ContractError,'VALIDATION_FAILED'): self.reopen(lambda _:False).event(e,content_reviewed=True)
        self.assertEqual((0,{}),self.core.snapshot())
    def proposal(self,**kw):
        draft={'local_id':'local','operation':'create','target':None,'suggested_path':'architecture/auth.md','resource_id':None,'reason':'new context','evidence_ids':[],'dependencies':[],'classification':'internal','conflicts':[]}
        proposal={'schema':1,'proposal_id':uid(),'event_id':None,'task':{'task_id':self.task,'attempt_id':self.attempt},'scope_id':'scope','bundle_id':self.bid,'producer_invocation':None,'draft':draft,'expected_digest':None,'expected_generation':self.core.snapshot()[0],'status':'pending'}
        proposal.update(kw); return proposal
    def stage_create(self):
        p=self.proposal(); receipt=self.core.propose(p); p2=copy.deepcopy(p);p2['proposal_id']=uid();p2['draft']['local_id']='other'; self.assertEqual(receipt['proposal_id'],self.core.propose(p2)['proposal_id'])
        meta=managed_metadata('auth',self.pid,'internal','Architecture','Auth',**{'x-custom':'preserve me'})
        stage=self.core.stage({'schema':1,'proposal_ids':[p['proposal_id']],'approved_tree':['architecture/auth.md'],'expected_generation':0},{'architecture/auth.md':meta})
        path=Path(stage['prose']['architecture/auth.md']); path.write_text('# Authentication\n\nAn observed system boundary.\n')
        return stage,path
    def test_stage_validate_publish_drift_and_query(self):
        stage,path=self.stage_create(); tid=stage['transaction_id']; receipt=self.core.validate_stage(tid)
        path.write_text('Edited after validation\n')
        with self.assertRaisesRegex(ContractError,'DIGEST_CONFLICT'): self.core.publish(tid,0,receipt['receipt'],content_reviewed=True)
        receipt=self.core.validate_stage(tid)
        with self.assertRaisesRegex(ContractError,'VALIDATION_FAILED'): self.core.publish(tid,0,receipt['receipt'])
        self.core.publish(tid,0,receipt['receipt'],content_reviewed=True); gen,rows=self.core.records(); self.assertEqual(1,gen)
        self.assertEqual('auth',rows[0]['ref']['concept_id']); self.assertIn('x-custom',self.core.show('auth')['content'])
        q={'schema':1,'scope_id':'scope','query':'auth'}; self.assertEqual('auth',candidates(q,self.scope,rows,{self.bid:gen})['matches'][0]['ref']['concept_id'])
        self.assertTrue((self.content/'architecture'/'index.md').exists())
    def test_stage_unexpected_file_and_escaping_link(self):
        stage,path=self.stage_create(); tid=stage['transaction_id']; extra=path.parent/'extra.md'; extra.write_text('unexpected')
        with self.assertRaisesRegex(ContractError,'PROTECTED_CONTENT'): self.core.validate_stage(tid)
        extra.unlink(); path.write_text('[bad](../../outside.md)\n')
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): self.core.validate_stage(tid)
        self.assertEqual((0,{}),self.core.snapshot())
    def test_explicit_invalidation_preserves_body_and_historical_events(self):
        stage,_=self.stage_create(); tid=stage['transaction_id']; receipt=self.core.validate_stage(tid)
        self.core.publish(tid,0,receipt['receipt'],content_reviewed=True)
        self.core.event(self.start(),content_reviewed=True)
        before=self.core.snapshot()[1]; original=self.core._parse(before['architecture/auth.md'])[1]
        event=self.event('knowledge.invalidated',{'refs':[{'bundle_id':self.bid,'concept_id':'auth'}],'reason':'Current source changed','dependencies':[]})
        self.core.event(event,content_reviewed=True)
        _,after=self.core.snapshot(); meta,body=self.core._parse(after['architecture/auth.md'])
        self.assertEqual('revalidation-required',meta[PREFIX+'applicability']); self.assertEqual(original,body)
        for p,raw in before.items():
            if '/events/' in p and p.endswith('.md') and not p.endswith('/index.md'): self.assertEqual(raw,after[p])
    def test_new_stage_cannot_manufacture_mechanical_or_verified_records(self):
        p=self.proposal(); self.core.propose(p)
        request={'schema':1,'proposal_ids':[p['proposal_id']],'approved_tree':['architecture/auth.md'],'expected_generation':0}
        for typ,extra in [('Task',{}),('Architecture',{'verified':'2026-12-05'}),('Architecture',{PREFIX+'classification':'public'})]:
            meta=managed_metadata('auth',self.pid,'internal',typ,'Auth',**extra)
            with self.assertRaisesRegex(ContractError,'PROTECTED_CONTENT'): self.core.stage(request,{'architecture/auth.md':meta})
        self.assertEqual((0,{}),self.core.snapshot())
    def test_reference_only_evidence_reconstruction_and_stale(self):
        from knowledge_capture import ingest,resolve
        from test_knowledge import fixture
        req,hb=fixture(); root=Path(self.temp.name)/'repo'; root.mkdir(mode=0o700); source=root/'a.md'; source.write_bytes(b'a\nb\n')
        repo,checkout=uid(),uid(); self.scope.update(repository_ids=[repo],checkout_ids=[checkout],source_roots=[str(root)])
        req['scope']['scope_id']='scope'; req['scope']['roots'][0]['path']=str(root); base=req['scope']['baselines'][0];base.update(repository_id=repo,checkout_id=checkout)
        hb['scope']=copy.deepcopy(req['scope']); hb['baselines']=copy.deepcopy(req['scope']['baselines']);hb['evidence'][0]['source']['baseline']=copy.deepcopy(base)
        core=self.reopen(); bindings={'root':{'repository_id':repo,'checkout_id':checkout,'checkout_root':str(root),'path':str(root),'files':{'a.md':raw_hash(source.read_bytes())}}}
        with self.assertRaisesRegex(ContractError,'VALIDATION_FAILED'): ingest(core,req,hb,bindings)
        first=ingest(core,req,hb,bindings,content_reviewed=True); ident=first['mapped']['E1']; self.assertEqual(1,first['generation']); self.assertEqual(1,ingest(core,req,hb,bindings,content_reviewed=True)['generation'])
        req['source_only']=False # Explicit historical evidence retrieval, not source-only investigation.
        m,_=core._parse(core.snapshot()[1]['evidence/'+ident+'.md']); self.assertIsNone(m[PREFIX+'evidence']['excerpt']); self.assertEqual('a\nb',resolve(core,ident,req,bindings)['excerpt'])
        source.write_bytes(b'a\nc\n'); self.assertEqual('stale',resolve(core,ident,req,bindings)['state'])
        # Rehashing the changed source in the leaf does not override the parent baseline.
        hb['evidence'][0]['source']['file_sha256']=raw_hash(source.read_bytes()); hb['evidence'][0]['excerpt']='a\nc'; hb['evidence'][0]['excerpt_sha256']=raw_hash(b'a\nc')
        mismatch=ingest(core,req,hb,bindings,content_reviewed=True); self.assertEqual({},mismatch['mapped']); self.assertEqual(1,core.snapshot()[0])
        self.scope['exclusions']=['a.md']; denied=self.reopen()
        with self.assertRaisesRegex(ContractError,'NOT_FOUND'): resolve(denied,ident,req,bindings)
    def test_health_detects_incomplete_task_and_foreign_entry(self):
        from knowledge_health import inspect
        self.core.event(self.start(),content_reviewed=True)
        foreign=self.content/'unknown.md'; foreign.write_text('leave alone')
        before=self.core.snapshot(); report=inspect(self.core)
        self.assertIn('INCOMPLETE_TASK',{x['code'] for x in report['findings']})
        self.assertIn('FOREIGN_ENTRY',{x['code'] for x in report['findings']})
        self.assertEqual(before,self.core.snapshot()); self.assertEqual('leave alone',foreign.read_text())
    def test_export_snapshot_no_overwrite_or_classification_leak(self):
        from knowledge_health import export
        self.core.event(self.start(),content_reviewed=True)
        dest=Path(self.temp.name)/'exported'
        with self.assertRaisesRegex(ContractError,'CLASSIFICATION_DENIED'): export(self.core,dest,approved=True,classification_ceiling='public')
        self.assertFalse(dest.exists())
        with self.assertRaisesRegex(ContractError,'VALIDATION_FAILED'): export(self.core,dest)
        self.assertFalse(dest.exists())
        receipt=export(self.core,dest,approved=True); self.assertEqual(1,receipt['generation'])
        self.assertEqual(self.core.snapshot()[1],{p.relative_to(dest).as_posix():p.read_bytes() for p in dest.rglob('*') if p.is_file()})
        self.assertFalse((dest/'generation.json').exists())
        with self.assertRaises(FileExistsError): export(self.core,dest,approved=True)
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): export(self.core,self.content/'export',approved=True)
    def test_export_rejects_native_validation_failure(self):
        from knowledge_health import export
        self.core.event(self.start(),content_reviewed=True); dest=Path(self.temp.name)/'export'
        with self.assertRaisesRegex(ContractError,'VALIDATION_FAILED'): export(self.reopen(lambda _:False),dest,approved=True)
        self.assertFalse(dest.exists())
    def test_claim_marker_and_dependency_checks(self):
        a={'exactness':'unchecked','applicability':'unknown','semantic_support':'unassessed','independent':'not-performed','runtime':'not-observed','authority':'observation'}
        m=managed_metadata('c',self.pid,'internal','Architecture','Auth'); m[PREFIX+'claims']=[{'id':'C1','kind':'observation','text_sha256':raw_hash(b'Fact unless condition.'),'evidence_ids':[],'assurance':a,'limitations':[]}]
        m[PREFIX+'dependencies']=[{'kind':'configuration','identity':'config','digest':'a'*64,'version':'test'}];m[PREFIX+'applicability']='applicable'
        raw=assemble(m,'<!-- tm-claim:C1 -->\nFact unless condition.\n'); meta,_=parse_concept(raw); self.assertEqual('applicable',dependency_applicability(meta,{('configuration','config'):('a'*64,'test')})); self.assertEqual('revalidation-required',dependency_applicability(meta,{('configuration','config'):('a'*64,'prod')}))
        with self.assertRaisesRegex(ContractError,'DIGEST_CONFLICT'): parse_concept(raw.replace(b' unless condition',b''))
        for value in ('../..//outside','%2e%2e/outside','bad\\path','/etc/passwd','//remote/path'):
            with self.assertRaises(ContractError): link_target('architecture/a.md',value)
        self.assertEqual('architecture/b.md',link_target('architecture/a.md','b.md')); self.assertIsNone(link_target('architecture/a.md','https://example.invalid/not-fetched'))

if __name__=='__main__': unittest.main()
