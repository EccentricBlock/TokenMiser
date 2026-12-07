"""RC regression: destructive effects are confined to disposable fixture trees."""
import copy
import os
from pathlib import Path
import sys
import time
import unittest
from uuid import uuid4
import base64
import multiprocessing
import test_knowledge_bundle as fixture_bundle
import test_knowledge_native as native
from test_knowledge import fixture
from knowledge_schema import canonical, decode, digest, raw_hash, ContractError
from knowledge_profile import managed_metadata, PREFIX, assemble
from knowledge_privacy import correct, MARKER
from knowledge_maintenance import reconcile, move, retention, curation_complete
from knowledge_proposals import queue, disposition
from knowledge_publish import Journal, PrivateTree
from knowledge_assurance import verify_claim, acceptance_review, check_current

uid=lambda: str(uuid4())

class RCBundleTests(unittest.TestCase):
    setUp=fixture_bundle.BundleTests.setUp
    reopen=fixture_bundle.BundleTests.reopen
    proposal=fixture_bundle.BundleTests.proposal
    stage_create=fixture_bundle.BundleTests.stage_create
    event=fixture_bundle.BundleTests.event
    start=fixture_bundle.BundleTests.start

    def create(self):
        s,p=self.stage_create(); tx=s['transaction_id']; r=self.core.validate_stage(tx)
        self.core.publish(tx,0,r['receipt'],content_reviewed=True)
        return tx,r,p

    def test_proposal_status_retry_disposition(self):
        s,p=self.stage_create(); tx=s['transaction_id']; self.assertEqual('staged',queue(self.core)[0]['status'])
        r=self.core.validate_stage(tx); self.assertEqual('validated',queue(self.core)[0]['status'])
        p.write_text('Changed after review\n'); self.assertEqual('staged',queue(self.core)[0]['status'])
        row=queue(self.core)[0]; req={'schema':1,'proposal_id':row['proposal_id'],'expected_generation':0,'expected_digest':row['proposal_sha256'],'status':'rejected'}
        self.assertTrue(disposition(self.core,req)['changed']); self.assertEqual('rejected',queue(self.core)[0]['status'])
        with self.assertRaisesRegex(ContractError,'PROTECTED_CONTENT'): self.core.validate_stage(tx)
        row=queue(self.core)[0]; req.update(expected_digest=row['proposal_sha256'],status='pending'); disposition(self.core,req)
        r=self.core.validate_stage(tx); first=self.core.publish(tx,0,r['receipt'],content_reviewed=True)
        self.assertEqual('published',queue(self.core)[0]['status']); self.assertFalse(self.reopen().publish(tx,0,r['receipt'],content_reviewed=True)['changed'])
        self.core.event(self.start(),content_reviewed=True); self.assertEqual(first['generation'],self.core.publish(tx,0,r['receipt'],content_reviewed=True)['generation'])
        self.assertEqual('published',queue(self.core)[0]['status'])

    def test_task_prose_preserved_and_curation_independent(self):
        self.core.event(self.start(),content_reviewed=True); found=self.core.show('task-'+self.task)
        p=self.proposal(expected_generation=1,expected_digest=found['digest']); p['draft'].update(operation='update',target={'bundle_id':self.bid,'concept_id':'task-'+self.task},suggested_path=None)
        self.core.propose(p); s=self.core.stage({'schema':1,'proposal_ids':[p['proposal_id']],'approved_tree':[found['path']],'expected_generation':1},{})
        body=Path(s['prose'][found['path']]); self.assertEqual('',body.read_text()); body.write_text('# Work\nObserved boundary.\n')
        v=self.core.validate_stage(s['transaction_id']); self.core.publish(s['transaction_id'],1,v['receipt'],content_reviewed=True)
        task=self.core.show('task-'+self.task); req={'schema':1,'task_id':self.task,'expected_generation':2,'expected_digest':task['digest']}
        curation_complete(self.core,req); self.assertEqual('current',self.core._event_state(self.core.snapshot()[1])['tasks'][self.task]['knowledge'])
        self.core.event(self.event('task.checkpointed',{'summary':'new work','continuation':['check'],'proposal_ids':[]}),content_reviewed=True)
        task=self.core.show('task-'+self.task); self.assertIn('Observed boundary.',task['content']); state=self.core._event_state(self.core.snapshot()[1])['tasks'][self.task]
        self.assertEqual(('pending','pending'),(state['knowledge'],state['acceptance']))

    def test_privacy_preview_confirmation_and_copy_cleanup(self):
        tx,r,prose=self.create(); original=self.core.show('auth'); before=self.core.snapshot(); state=self.core.journal.state
        req={'schema':1,'targets':[{'bundle_id':self.bid,'concept_id':'auth'}],'reason':'fixture correction','expected_generation':1}
        plan=correct(self.core,req,'purge',dry_run=True); self.assertEqual(before,self.core.snapshot()); self.assertTrue(prose.exists()); self.assertIn('intent.json',os.listdir(self.state))
        with self.assertRaisesRegex(ContractError,'DIGEST_CONFLICT'): correct(self.core,req,'purge','a'*64)
        result=correct(self.core,req,'purge',plan['confirm']); self.assertTrue(result['logical_only']); self.assertFalse(prose.exists()); self.assertIsNone(state.read('intent.json')); self.assertIsNone(state.read(MARKER))
        content=self.core.show('auth')['content']; self.assertNotIn('observed system boundary',content); self.assertIn('Removed knowledge observation',content)
        self.assertEqual(2,self.core.snapshot()[0]); self.assertFalse(queue(self.core))

    def test_privacy_crash_after_commit_and_retry(self):
        tx,r,prose=self.create(); req={'schema':1,'targets':[{'bundle_id':self.bid,'concept_id':'auth'}],'reason':'fixture correction','expected_generation':1}
        preview=correct(self.core,req,'redact',dry_run=True)
        def interrupt(boundary):
            if boundary=='terminal': raise OSError('fixture interruption after commit')
        with self.assertRaises(OSError): correct(self.core,req,'redact',preview['confirm'],inject=interrupt)
        self.assertIsNotNone(self.core.journal.state.read(MARKER)); self.assertTrue(prose.exists())
        done=correct(self.reopen(),req,'redact',preview['confirm']); self.assertTrue(done['changed']); self.assertFalse(prose.exists())
        self.assertIsNone(self.core.journal.state.read(MARKER)); self.assertIsNone(self.core.journal.state.read('intent.json'))

    def test_privacy_crash_during_intent_and_foreign_cleanup(self):
        tx,r,prose=self.create(); req={'schema':1,'targets':[{'bundle_id':self.bid,'concept_id':'auth'}],'reason':'fixture correction','expected_generation':1}
        p=correct(self.core,req,'redact',dry_run=True)
        def interrupt(boundary):
            if boundary.startswith('file:'): raise OSError('fixture failure')
        with self.assertRaises(OSError): correct(self.core,req,'redact',p['confirm'],inject=interrupt)
        prose.write_text('foreign bytes\n')
        with self.assertRaisesRegex(ContractError,'FOREIGN_MODIFICATION'): correct(self.reopen(),req,'redact',p['confirm'])
        self.assertTrue(prose.exists()); self.assertEqual('foreign bytes\n',prose.read_text()); self.assertIsNotNone(self.core.journal.state.read(MARKER))

    def test_privacy_crash_before_intent(self):
        self.create(); req={'schema':1,'targets':[{'bundle_id':self.bid,'concept_id':'auth'}],'reason':'fixture correction','expected_generation':1}
        p=correct(self.core,req,'redact',dry_run=True)
        def interrupt(boundary):
            if boundary=='privacy-marker': raise OSError('fixture marker')
        with self.assertRaises(OSError): correct(self.core,req,'redact',p['confirm'],inject=interrupt)
        self.assertEqual(1,self.core.snapshot()[0]); self.assertTrue(correct(self.reopen(),req,'redact',p['confirm'])['changed'])

    def test_privacy_protects_mechanical_and_unknown_copy(self):
        self.create(); self.core.event(self.start(),content_reviewed=True)
        req={'schema':1,'targets':[{'bundle_id':self.bid,'concept_id':'task-'+self.task}],'reason':'fixture','expected_generation':2}
        with self.assertRaisesRegex(ContractError,'PROTECTED_CONTENT'): correct(self.core,req,'purge',dry_run=True)
        req['targets'][0]['concept_id']='auth'; original=self.core._parse(self.core.snapshot()[1]['architecture/auth.md'])[1]
        self.core.journal.state.replace('unknown.json',None,original.encode())
        with self.assertRaisesRegex(ContractError,'PROTECTED_CONTENT'): correct(self.core,req,'purge',dry_run=True)
        self.assertIsNotNone(self.core.journal.state.read('unknown.json'))

    def test_manual_reconcile_and_stable_move(self):
        self.create(); before=self.core.snapshot()[1]['architecture/auth.md']; path=self.content/'architecture/auth.md'; after=before.replace(b'An observed system boundary.',b'New manual prose.')
        path.write_bytes(after)
        req={'schema':1,'expected_generation':1,'files':[{'path':'architecture/auth.md','before_base64':base64.b64encode(before).decode(),'after_sha256':raw_hash(after)}]}
        with self.assertRaisesRegex(ContractError,'FOREIGN_MODIFICATION'): self.core.snapshot()
        p=reconcile(self.core,req,dry_run=True); self.assertEqual(after,path.read_bytes()); self.assertEqual(1,self.core.journal.generation()[1]['generation'])
        with self.assertRaisesRegex(ContractError,'DIGEST_CONFLICT'): reconcile(self.core,req,'b'*64)
        self.assertTrue(reconcile(self.core,req,p['confirm'])['changed']); found=self.core.show('auth'); self.assertEqual(2,found['generation']); self.assertIn('New manual prose',found['content'])
        move_req={'schema':1,'expected_generation':2,'concept_id':'auth','expected_digest':found['digest'],'new_path':'domain/auth.md'}
        p=move(self.core,move_req,dry_run=True); self.assertTrue(path.exists()); move(self.core,move_req,p['confirm']); self.assertFalse(path.exists())
        self.assertEqual('domain/auth.md',self.core.show('architecture/auth.md')['path']); self.assertEqual('domain/auth.md',self.core.show('auth')['path'])
        with self.assertRaises(ContractError): move(self.core,dict(move_req,expected_generation=3,expected_digest=self.core.show('auth')['digest'],new_path='architecture/auth.md'),dry_run=True)

    def test_retention_preserves_event_and_publication_receipts(self):
        tx,r,prose=self.create(); self.core.event(self.start(),content_reviewed=True)
        manifest=self.state/'stages'/tx/'manifest.json'; intent=self.state/'intent.json'; old=time.time()-40*86400
        os.utime(manifest,(old,old)); os.utime(intent,(old,old))
        policy={'terminal_stage_days':7,'terminal_intent_days':30}; p=retention(self.core,policy,dry_run=True)
        self.assertTrue(prose.exists()); self.assertIn('intent.json',p['plan']['cleanup'])
        result=retention(self.core,policy,p['confirm']); self.assertTrue(result['changed']); self.assertFalse(prose.exists()); self.assertFalse(intent.exists())
        self.assertEqual('published',queue(self.core)[0]['status']); self.assertFalse(self.core.publish(tx,0,r['receipt'],content_reviewed=True)['changed']); self.assertEqual(1,len(self.core._event_state(self.core.snapshot()[1])['events']))

    def test_actual_process_interruption_recovery_and_cas(self):
        # This fixture kills only a child process writing a private temp tree.
        ctx=multiprocessing.get_context('fork')
        def crash():
            def stop(boundary):
                if boundary.startswith('file:'): os._exit(77)
            self.core.journal.apply(0,{'architecture/a.md':(None,b'a'),'architecture/b.md':(None,b'b')},inject=stop)
        p=ctx.Process(target=crash); p.start(); p.join(10); self.assertEqual(77,p.exitcode)
        with self.assertRaisesRegex(ContractError,'PENDING_INTENT'): self.core.snapshot()
        self.core.journal.recover('forward'); self.assertEqual((1,{'architecture/a.md':b'a','architecture/b.md':b'b'}),self.core.snapshot())
        barrier=ctx.Barrier(2); q=ctx.Queue()
        def write(data):
            barrier.wait()
            try: self.core.journal.apply(1,{'architecture/a.md':(b'a',data)}); q.put('ok')
            except ContractError as e: q.put(e.code)
        a=ctx.Process(target=write,args=(b'x',)); b=ctx.Process(target=write,args=(b'y',)); a.start(); b.start(); a.join(10); b.join(10)
        self.assertEqual([0,0],[a.exitcode,b.exitcode]); self.assertEqual({'ok','GENERATION_CONFLICT'},{q.get(timeout=2),q.get(timeout=2)})
        self.assertEqual(2,self.core.snapshot()[0])

    def test_relations_and_dependency_cascade(self):
        from knowledge_relations import adjudicate
        self.create()
        gen,files=self.core.snapshot(); other=managed_metadata('other',self.pid,'internal','Architecture','Other',**{PREFIX+'dependencies':[{'kind':'concept','identity':'auth','digest':raw_hash(files['architecture/auth.md']),'version':None}]})
        self.core._commit(gen,files,{'architecture/other.md':assemble(other,'Other observation.\n')})
        def request(operation):
            a=self.core.show('auth'); b=self.core.show('other')
            return {'schema':1,'expected_generation':a['generation'],'target':{'bundle_id':self.bid,'concept_id':'auth'},'other':{'bundle_id':self.bid,'concept_id':'other'},'target_digest':a['digest'],'other_digest':b['digest'],'operation':operation,'reason':'fixture'}
        for op in ('conflict','resolve','supersede'):
            req=request(op); before=self.core.snapshot(); plan=adjudicate(self.core,req,dry_run=True); self.assertEqual(before,self.core.snapshot()); adjudicate(self.core,req,plan['confirm'])
        m,_=self.core._parse(self.core.snapshot()[1]['architecture/auth.md']); self.assertEqual('superseded',m[PREFIX+'applicability'])
        m,_=self.core._parse(self.core.snapshot()[1]['architecture/other.md']); self.assertEqual('revalidation-required',m[PREFIX+'applicability'])
        req=request('supersede'); req['target'],req['other']=req['other'],req['target']; req['target_digest'],req['other_digest']=req['other_digest'],req['target_digest']
        with self.assertRaises(ContractError): adjudicate(self.core,req,dry_run=True)

    def test_metrics_idempotency_and_preview(self):
        from knowledge_metrics import record,summary
        e=self.start(); preview=self.core.event(e,content_reviewed=True,dry_run=True); self.assertEqual(0,self.core.snapshot()[0]); self.core.event(e,content_reviewed=True)
        obs={'schema':1,'observation_id':'obs1','scope_id':'scope','bundle_id':self.bid,'task':{'task_id':self.task,'attempt_id':self.attempt},'kind':'reuse','outcome':'hit','observed_at':'2026-12-05T12:00:00Z','duration_ms':20,'invocation_id':None,'cost_microunits':None,'input_tokens':None,'output_tokens':None,'cache_read_tokens':None,'cache_write_tokens':None}
        self.assertFalse(record(self.core,obs,dry_run=True)['changed']); self.assertFalse((self.state/'observations').exists()); self.assertTrue(record(self.core,obs)['changed']); self.assertFalse(record(self.core,obs)['changed'])
        with self.assertRaises(ContractError): record(self.core,dict(obs,outcome='miss'))
        report=summary(self.core); self.assertEqual(1,report['missing_usage_observations']); self.assertIsNone(report['cost_per_accepted_microunits']); self.assertEqual(1,report['reported_metrics']['reuse']['observations'])

    def test_dangling_claim_evidence_rejected(self):
        gen,files=self.core.snapshot(); claim='A source observation.'; a={'exactness':'unchecked','applicability':'unknown','semantic_support':'unassessed','independent':'not-performed','runtime':'not-observed','authority':'observation'}
        m=managed_metadata('claim',self.pid,'internal','Architecture','Claim',**{PREFIX+'claims':[{'id':'C1','kind':'observation','text_sha256':raw_hash(claim.encode()),'evidence_ids':['missing'],'assurance':a,'limitations':[]}]})
        with self.assertRaisesRegex(ContractError,'EVIDENCE_UNAVAILABLE'): self.core._commit(gen,files,{'architecture/claim.md':assemble(m,'<!-- tm-claim:C1 -->\n'+claim+'\n')})
        self.assertEqual(gen,self.core.snapshot()[0])

@unittest.skipUnless(native.available(),"Explicit optional YAML dependencies unavailable")
class RCNativeTests(unittest.TestCase):
    setUp=native.NativeCliTests.setUp
    run_cli=native.NativeCliTests.run_cli
    register=native.NativeCliTests.register
    event=native.NativeCliTests.event

    def test_review_claim_acceptance_and_privacy_native_cli(self):
        self.harness.chmod(0o775)  # Source paths may be group-writable; current evidence remains mandatory.
        self.register(); self.run_cli('bundle','provision',*self.flags,'--approve-content')
        req,hb=fixture(); source=self.harness/'a.md'; source.write_bytes(b'a\nb\n'); req['scope']['scope_id']='assignment'; req['scope']['roots'][0]['path']=str(self.harness)
        base=req['scope']['baselines'][0]; base.update(repository_id=self.rid,checkout_id=self.cid); hb['scope']=copy.deepcopy(req['scope']); hb['baselines']=copy.deepcopy(req['scope']['baselines']); hb['evidence'][0]['source']['baseline']=copy.deepcopy(base)
        start=self.event('task.started',{'objective':'Review auth','acceptance_criteria':['Verify auth'],'baselines':[base],'backend':None}); self.run_cli('event',*self.flags,'--approve-content',req=start)
        bindings={'root':{'repository_id':self.rid,'checkout_id':self.cid,'checkout_root':str(self.harness),'path':str(self.harness),'files':{'a.md':raw_hash(source.read_bytes())}}}
        evidence=self.run_cli('ingest',*self.flags,'--approve-content',req={'schema':1,'request':req,'handback':hb,'bindings':bindings})['data']['mapped']['E1']
        check=self.event('validation.completed',{'checks':[{'name':'Verify auth','command':None,'outcome':'pass','baseline':base,'evidence_ids':[evidence],'reason':None}]}); self.run_cli('event',*self.flags,'--approve-content',req=check)
        end=self.event('task.completed',{'execution_outcome':'success','acceptance':'accepted','acceptance_evidence':[evidence],'remaining':[]})
        artifact=self.root/'review.txt'; artifact.write_text('Synthetic independent review: source checked, criterion satisfied.\n'); reviewfile=self.root/'review.json'
        review={'schema':1,'scope_id':'assignment','event_digest':digest(end),'expected_generation':4,'reviewer':'fixture-reviewer','producer_identity':'fixture-worker','independent':True,'reviewed_at':'2026-12-05T12:00:00Z','evidence_ids':[evidence],'validation_events':[check['event_id']],'review_sha256':raw_hash(artifact.read_bytes())}
        reviewfile.write_bytes(canonical(dict(review,validation_events=[]))); args=('event',*self.flags,'--approve-content','--review',str(reviewfile),'--review-artifact',str(artifact))
        self.run_cli(*args,req=end,expected=4)
        reviewfile.write_bytes(canonical(dict(review,reviewer='fixture-worker'))); self.run_cli(*args,req=end,expected=4)
        reviewfile.write_bytes(canonical(review)); source.write_bytes(b'a\nc\n'); self.run_cli(*args,req=end,expected=4); source.write_bytes(b'a\nb\n')
        r=self.run_cli(*args,req=end); self.assertEqual(5,r['data']['generation']); self.assertEqual('no-op',self.run_cli(*args,req=end)['status'])
        self.assertIn('WRITABLE_SOURCE_PATH',{w['code'] for w in r['warnings']}); self.assertEqual(0o775,self.harness.stat().st_mode&0o777)
        task=self.run_cli('show',*self.flags,'--concept','task-'+self.tid)['data']; self.assertIn('accepted',task['content'])
        # Create a claim index without self-verification and then record a bound review.
        draft={'local_id':'claim','operation':'create','target':None,'suggested_path':'architecture/auth.md','resource_id':None,'reason':'context','evidence_ids':[evidence],'dependencies':[],'classification':'internal','conflicts':[]}
        proposal={'schema':1,'proposal_id':uid(),'event_id':None,'task':{'task_id':self.tid,'attempt_id':self.aid},'scope_id':'assignment','bundle_id':self.bid,'producer_invocation':None,'draft':draft,'expected_digest':None,'expected_generation':5,'status':'pending'}
        self.run_cli('propose',*self.flags,'--approve-content',req=proposal)
        claim='A source observation.'; assurance={'exactness':'unchecked','applicability':'unknown','semantic_support':'unassessed','independent':'not-performed','runtime':'not-observed','authority':'observation'}
        meta=managed_metadata('auth',self.pid,'internal','Architecture','Auth',**{PREFIX+'claims':[{'id':'C1','kind':'observation','text_sha256':raw_hash(claim.encode()),'evidence_ids':[evidence],'assurance':assurance,'limitations':[]}]})
        stage={'schema':1,'proposal_ids':[proposal['proposal_id']],'approved_tree':['architecture/auth.md'],'expected_generation':5}; s=self.run_cli('stage',*self.flags,'--approve-content',req={'schema':1,'stage':stage,'metadata':{'architecture/auth.md':meta}})['data']; tx=s['transaction_id']; Path(s['prose']['architecture/auth.md']).write_text('<!-- tm-claim:C1 -->\n'+claim+'\n')
        v=self.run_cli('validate',*self.flags,'--transaction',tx)['data']; self.run_cli('publish',*self.flags,'--transaction',tx,'--expected-generation','5','--receipt',v['receipt'],'--approve-content')
        found=self.run_cli('show',*self.flags,'--concept','auth')['data']; cr={'schema':1,'review_id':uid(),'scope_id':'assignment','target':{'bundle_id':self.bid,'concept_id':'auth'},'claim_id':'C1','claim_sha256':raw_hash(claim.encode()),'expected_digest':found['digest'],'expected_generation':6,'reviewer':'fixture-reviewer','producer_identity':'fixture-worker','independent':True,'reviewed_at':'2026-12-05T12:00:00Z','evidence_ids':[evidence],'outcome':'confirmed','review_sha256':raw_hash(artifact.read_bytes())}
        self.run_cli('verify-claim',*self.flags,'--review-artifact',str(artifact),'--approve-content',req=cr)
        found=self.run_cli('show',*self.flags,'--concept','auth')['data']; self.assertIn('verification-history',found['content']); self.assertIn('confirmed',found['content'])
        # Explicit operator preview, confirmation, removal and reference resolution.
        pr={'schema':1,'targets':[{'bundle_id':self.bid,'concept_id':evidence}],'reason':'fixture privacy correction','expected_generation':7}
        preview=self.run_cli('purge','--bundle',self.bid,'--dry-run',req=pr)['data']; self.run_cli('purge','--bundle',self.bid,'--confirm',preview['confirm'],'--approve-content',req=pr)
        req['source_only']=False
        resolved=self.run_cli('evidence','resolve',*self.flags,'--id',evidence,req={'schema':1,'request':req,'bindings':bindings})['data']; self.assertEqual('redacted',resolved['state']); self.assertIsNone(resolved['excerpt'])
        self.assertIn('redacted',self.run_cli('show',*self.flags,'--concept','auth')['data']['content']); self.assertTrue(source.exists())

if __name__=='__main__': unittest.main()
