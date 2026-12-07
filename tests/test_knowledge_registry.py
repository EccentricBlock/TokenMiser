"""Disposable metadata persistence, registry recovery and scoped CLI integration."""
import copy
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
from knowledge_registry import OperatorStore, catalogue
from knowledge_schema import ContractError,digest,canonical

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root=Path(self.temp.name)
        self.paths={'state':self.root/'state','config':self.root/'config'/'config.json','content':self.root/'content'}
        self.store=OperatorStore(self.paths); self.harness=self.root/'harness'; self.harness.mkdir(mode=0o700)
        self.bid,self.pid,self.hid,self.rid,self.cid=[str(uuid4()) for _ in range(5)]
        self.bundle={'id':self.bid,'slug':'sample','title':'Sample','description':'Test','project_ids':[self.pid],'classification':'internal','enabled':True}
        self.scope={'schema':1,'assignment_id':'scope-1','harness_id':self.hid,'bundle_ids':[self.bid],'repository_ids':[self.rid],'checkout_ids':[self.cid],'source_roots':[str(self.harness)],'exclusions':[],'classification_ceiling':'internal','source_only':False}
    def init(self): self.store.configure({'schema':1,'expected_digest':None,'patch':{}})
    def change(self,action,record,gen,**kw):
        req={'schema':1,'expected_generation':gen,'record':record}; plan=self.store.registry_change(action,req,dry_run=True)
        return self.store.registry_change(action,req,confirm=plan['confirm'],**kw)
    def configured(self):
        self.init(); self.change('register',self.bundle,0); self.change('map',{'id':self.rid,'project_id':self.pid,'checkouts':[{'id':self.cid,'root':str(self.harness)}]},1)
        _,config=self.store.config()
        self.store.configure({'schema':1,'expected_digest':digest(config),'patch':{'enabled':True,'harnesses':[{'id':self.hid,'root':str(self.harness),'enabled':True,'bundle_ids':[self.bid],'repository_ids':[self.rid]}]}})
    def test_init_preview_status_and_cas(self):
        self.assertFalse(self.store.status()['config_present']); self.assertEqual(['harness'],os.listdir(self.root))
        self.store.configure({'schema':1,'expected_digest':None,'patch':{}},True); self.assertEqual(['harness'],os.listdir(self.root)); self.init()
        self.assertEqual(0,self.store.list()['generation']); self.assertEqual(0o600,self.paths['config'].stat().st_mode&0o777); self.assertEqual(0o700,self.paths['state'].stat().st_mode&0o777)
        with self.assertRaises(ContractError): self.init()
        self.assertEqual([],self.store.list()['bundles'])
    def test_registry_catalogue_foreign_discovery_and_nonadoption(self):
        self.init(); (self.paths['content']/'foreign').mkdir(mode=0o700)
        self.assertEqual(['foreign'],self.store.list(True)['candidates']); self.assertNotIn(b'foreign',(self.paths['content']/'index.md').read_bytes())
        other=dict(self.bundle,slug='foreign')
        with self.assertRaises(ContractError): self.change('register',other,0)
        self.change('register',self.bundle,0); self.assertIn(b'sample/index.md',(self.paths['content']/'index.md').read_bytes()); self.assertFalse((self.paths['content']/'sample').exists())
        plan=self.store.registry_change('unregister',bundle=self.bid,dry_run=True); self.store.registry_change('unregister',bundle=self.bid,confirm=plan['confirm']); self.assertTrue((self.paths['content']/'foreign').exists()); self.assertEqual([],self.store.list()['bundles'])
    def test_scope_lifecycle_and_policy_recheck(self):
        self.configured(); self.assertEqual([self.bid],[b['id'] for b in self.store.scope_create(self.scope)['catalogue']]); self.assertEqual(self.scope,OperatorStore(self.paths).scope_read('scope-1')['scope'])
        with self.assertRaises(ContractError): self.store.scope_create(dict(self.scope,assignment_id='bad',bundle_ids=[str(uuid4())]))
        self.store.toggle(str(self.harness),False)
        with self.assertRaisesRegex(ContractError,'DISABLED'): self.store.scope_read('scope-1')
        self.store.toggle(str(self.harness),True); self.store.scope_close('scope-1')
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): self.store.scope_read('scope-1')
        self.assertEqual(2,self.store.list()['generation']); self.assertTrue((self.paths['state']/'scopes'/'scope-1.json').exists())
    def test_crash_recovery_and_stale_confirmation(self):
        self.init()
        def inject(boundary):
            if boundary=='registry': raise OSError('fixture crash')
        with self.assertRaises(OSError): self.change('register',self.bundle,0,inject=inject)
        self.assertTrue(self.store.status()['pending_registry']); _,intent=self.store._intent()
        with self.assertRaisesRegex(ContractError,'PENDING_INTENT'): self.store.list()
        self.store.recover_registry(intent['id'],'rollback'); self.assertEqual(0,self.store.list()['generation'])
        with self.assertRaises(OSError): self.change('register',self.bundle,0,inject=inject)
        _,intent=self.store._intent(); self.store.recover_registry(intent['id'],'forward'); self.assertEqual(1,self.store.list()['generation']); self.assertIn(b'sample/index.md',(self.paths['content']/'index.md').read_bytes())
        with self.assertRaises(ContractError): self.change('register',dict(self.bundle,id=str(uuid4()),slug='other'),0)
    def test_recovery_foreign_content_preserved(self):
        self.init()
        def inject(boundary):
            if boundary=='after-intent': raise OSError('fixture crash')
        with self.assertRaises(OSError): self.change('register',self.bundle,0,inject=inject)
        _,intent=self.store._intent(); (self.paths['content']/'index.md').write_text('foreign')
        with self.assertRaisesRegex(ContractError,'FOREIGN_MODIFICATION'): self.store.recover_registry(intent['id'],'forward')
        self.assertEqual(b'foreign',(self.paths['content']/'index.md').read_bytes()); self.assertEqual(0,json.loads((self.paths['state']/'registry.json').read_text())['generation'])
    def test_status_checks_registry_catalogue_and_mapping_without_repair(self):
        self.configured(); self.assertTrue(self.store.status()['registry_ready'])
        cat=self.paths['content']/'index.md'; before=cat.read_bytes(); cat.write_bytes(b'foreign')
        status=self.store.status(); self.assertEqual('catalogue-mismatch',status['registry_state']); self.assertFalse(status['registry_ready']); self.assertEqual(b'foreign',cat.read_bytes())
        cat.write_bytes(before); reg=self.paths['state']/'registry.json'; raw=reg.read_bytes(); reg.unlink()
        self.assertEqual('missing-registry',self.store.status()['registry_state']); self.assertFalse(reg.exists())
        reg.write_bytes(raw); reg.chmod(0o600)
        record=json.loads(raw); record['repositories']=[]; reg.write_bytes(canonical(record)); cat.write_bytes(catalogue(record))
        self.assertEqual('mapping-mismatch',self.store.status()['registry_state'])
        reg.write_bytes(raw); cat.write_bytes(before); self.assertTrue(self.store.status()['registry_ready'])

    def test_scope_preview_detects_collision_and_revocation_survives_removed_source(self):
        self.assertEqual([],self.store.scope_list()['scopes']); self.assertFalse(self.paths['state'].exists())
        self.configured(); preview=self.store.scope_create(self.scope,True); self.assertTrue(preview['would_create']); self.assertFalse((self.paths['state']/'scopes').exists())
        self.store.scope_create(self.scope); self.assertFalse(self.store.scope_create(self.scope,True)['would_create'])
        with self.assertRaisesRegex(ContractError,'DIGEST_CONFLICT'): self.store.scope_create(dict(self.scope,exclusions=['secret']),True)
        self.harness.rmdir()
        with self.assertRaisesRegex(ContractError,'NOT_FOUND'): self.store.scope_read('scope-1')
        listing=self.store.scope_list(); self.assertFalse(listing['admission_rechecked']); self.assertFalse(listing['scopes'][0]['closed'])
        self.assertTrue(self.store.scope_close('scope-1',True)['would_close']); self.assertTrue(self.store.scope_close('scope-1')['changed'])
        self.assertTrue(self.store.scope_list()['scopes'][0]['closed']); self.assertFalse(self.store.scope_close('scope-1')['changed'])
        self.harness.mkdir(mode=0o700)
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): self.store.scope_read('scope-1')
        with self.assertRaisesRegex(ContractError,'DIGEST_CONFLICT'): self.store.scope_create(self.scope,True)

    def test_invalid_registry_intent_and_recovery_noop(self):
        self.init(); self.change('register',self.bundle,0)
        intent=self.paths['state']/'registry-intent.json'; raw=intent.read_bytes(); ident=json.loads(raw)['id']
        self.assertFalse(self.store.recover_registry(ident,'forward')['changed']); self.assertEqual(raw,intent.read_bytes())
        for bad in (b'',b'[]',canonical({'state':'unknown'}),canonical(dict(json.loads(raw),state='unknown'))):
            intent.write_bytes(bad)
            with self.assertRaises(ContractError): self.store.status()
            self.assertEqual(bad,intent.read_bytes())

    def test_unsafe_existing_root_and_nonfinite_rejected(self):
        self.paths['content'].mkdir(mode=0o700); (self.paths['content']/'foreign').write_text('keep')
        with self.assertRaisesRegex(ContractError,'FOREIGN_MODIFICATION'): self.init()
        self.assertFalse(self.paths['state'].exists()); self.assertEqual('keep',(self.paths['content']/'foreign').read_text())
    def test_registry_coordinated_bundle_lifecycle_and_revocation(self):
        from knowledge_service import KnowledgeService
        self.configured(); self.store.scope_create(self.scope)
        service=KnowledgeService(self.store,lambda _:True)
        self.assertEqual([],service.query({'schema':1,'scope_id':'scope-1','query':'Auth'})['matches'])
        service.provision('scope-1',self.bid)
        event={'schema':1,'event_id':str(uuid4()),'type':'task.started','task_id':str(uuid4()),'attempt_id':str(uuid4()),'scope_id':'scope-1','observed_at':'2026-12-05T12:00:00Z','producer':{'role':'parent','invocation_id':None},'parent_invocation_id':None,'trace_id':None,'payload':{'objective':'Auth research','acceptance_criteria':['Verify current source'],'baselines':[],'backend':None}}
        receipt=service.event(self.bid,event,content_reviewed=True)
        self.assertEqual(2,receipt['generation']); reopened=KnowledgeService(OperatorStore(self.paths),lambda _:True)
        self.assertEqual(receipt,reopened.event(self.bid,event,content_reviewed=True))
        self.assertTrue(reopened.query({'schema':1,'scope_id':'scope-1','query':'Auth'})['matches'])
        self.assertIn('Auth research',reopened.show('scope-1',self.bid,'task-'+event['task_id'])['content'])
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): reopened.show('scope-1',str(uuid4()),'task-'+event['task_id'])
        self.store.scope_close('scope-1')
        with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): reopened.event(self.bid,event,content_reviewed=True)
        self.assertTrue((self.paths['content']/'sample'/'projects'/'tasks'/event['task_id']/'task.md').exists())
    def test_provision_native_gate_and_nonadoption(self):
        from knowledge_service import KnowledgeService
        self.configured(); self.store.scope_create(self.scope)
        with self.assertRaisesRegex(ContractError,'VALIDATION_FAILED'): KnowledgeService(self.store,lambda _:False).provision('scope-1',self.bid)
        root=self.paths['content']/'sample'; self.assertFalse(root.exists())
        root.mkdir(mode=0o700); (root/'foreign.md').write_text('keep')
        with self.assertRaisesRegex(ContractError,'FOREIGN_MODIFICATION'): KnowledgeService(self.store,lambda _:True).provision('scope-1',self.bid)
        self.assertEqual('keep',(root/'foreign.md').read_text())
    def test_cli_restarts_and_source_only(self):
        env=dict(os.environ,HOME=str(self.root),XDG_DATA_HOME=str(self.root/'data'),XDG_STATE_HOME=str(self.root/'st'),XDG_CONFIG_HOME=str(self.root/'cfg'))
        def run(*args,req=None):
            if req is not None:
                p=self.root/'input.json'; p.write_bytes(canonical(req)); args+=('--input',str(p))
            p=subprocess.run([sys.executable,'-B',str(BASE/'scripts/knowledge.py'),*args],env=env,capture_output=True,text=True)
            return p.returncode,json.loads(p.stdout)
        self.assertEqual(0,run('configure',req={'schema':1,'expected_digest':None,'patch':{}})[0]); req={'schema':1,'expected_generation':0,'record':self.bundle}
        rc,plan=run('bundle','register','--dry-run',req=req); self.assertEqual(0,rc)
        self.assertEqual(0,run('bundle','register','--confirm',plan['data']['confirm'],req=req)[0]); self.assertEqual(1,run('bundle','list')[1]['data']['generation'])
        self.assertEqual(2,run('event',req={})[0]); self.assertEqual(2,run('publish','--transaction','fake')[0]); self.assertFalse(run('status')[1]['data']['effective_available'])

if __name__=='__main__': unittest.main()
