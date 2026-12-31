"""v1.5.2 setup regressions; no real host or user-store effects."""
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import no_taskmaster  # noqa: F401
import test_knowledge_native as native

# Keep this order: the import above puts scripts/ on sys.path for those below.
# isort: split

from knowledge_native import available
from knowledge_registry import OperatorStore
from knowledge_schema import ContractError, canonical
from knowledge_state import KnowledgePermissionWarning, physical

BASE=Path(__file__).resolve().parents[1]
CLI=BASE/'scripts/knowledge.py'


class PermissionPolicyTests(unittest.TestCase):
    def test_source_permissions_are_advisory_but_physical_identity_is_required(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); src=root/'shared'; src.mkdir(mode=0o700); src.chmod(0o777)
            with self.assertWarns(KnowledgePermissionWarning) as warned:
                self.assertEqual(src,physical(src,exists=True,source=True))
            self.assertEqual('WRITABLE_SOURCE_PATH',warned.warning.code)
            self.assertEqual(0o777,stat.S_IMODE(src.stat().st_mode))
            with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): physical(src,exists=True)
            alias=root/'alias'; alias.symlink_to(src,target_is_directory=True)
            for target in (alias,root/'..'/'shared',Path('/'),Path('relative')):
                with self.subTest(target=target),self.assertRaisesRegex(ContractError,'SCOPE_DENIED'):
                    physical(target,source=True)
            missing=root/'missing'
            with self.assertRaisesRegex(ContractError,'NOT_FOUND'): physical(missing,exists=True,source=True)
            foreign=root/'foreign'; foreign.mkdir(mode=0o700)
            # A simulated different UID must not acquire source authority through advisory mode.
            real=os.getuid()
            with patch('knowledge_state.os.getuid',return_value=real+100000):
                if real!=0:
                    with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): physical(foreign,source=True)
                else:
                    with self.assertRaisesRegex(ContractError,'SCOPE_DENIED'): physical(src,source=True)

    def test_status_reports_configured_content_root_and_does_not_create_default(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); env=dict(os.environ,HOME=d,XDG_CONFIG_HOME=str(root/'cfg'),XDG_DATA_HOME=str(root/'data'),XDG_STATE_HOME=str(root/'state'))
            req=root/'request.json'; custom=root/'custom-knowledge'; req.write_bytes(canonical({'schema':1,'expected_digest':None,'patch':{'content_root':str(custom)}}))
            def cli(*args):
                proc=subprocess.run([sys.executable,'-B',str(CLI),*args],env=env,umask=0o002,capture_output=True,text=True,timeout=20)
                self.assertEqual(0,proc.returncode,(proc.stdout,proc.stderr)); return json.loads(proc.stdout)
            cli('configure','--input',str(req)); result=cli('status')
            self.assertEqual(str(custom),result['data']['paths']['content']); self.assertEqual('consistent',result['data']['registry_state']); self.assertFalse((root/'data').exists()); self.assertFalse(result['pending'])

    def test_umask_is_advisory_and_private_store_remains_private(self):
        for mask in (0o000,0o002,0o007,0o022,0o077):
            with self.subTest(mask=oct(mask)),tempfile.TemporaryDirectory() as d:
                root=Path(d); env=dict(os.environ,HOME=d,XDG_CONFIG_HOME=str(root/'cfg'),XDG_DATA_HOME=str(root/'data'),XDG_STATE_HOME=str(root/'state'))
                req=root/'request.json'; req.write_bytes(canonical({'schema':1,'expected_digest':None,'patch':{}}))
                def cli(*args,expected=0,env=env,mask=mask):
                    p=subprocess.run([sys.executable,'-B',str(CLI),*args],env=env,umask=mask,capture_output=True,text=True,timeout=20)
                    self.assertEqual(expected,p.returncode,(p.stdout,p.stderr,args)); return json.loads(p.stdout)
                before=cli('status'); self.assertFalse(before['data']['config_present'])
                self.assertEqual({'request.json'},set(os.listdir(root)))
                result=cli('configure','--input',str(req)); self.assertTrue(result['changed'])
                self.assertEqual(mask&0o022!=0o022,'INSECURE_UMASK' in {w['code'] for w in result['warnings']})
                paths=cli('status')['data']['paths']
                for name in ('config','content','state'):
                    p=Path(paths[name]); self.assertEqual(0o600 if name=='config' else 0o700,stat.S_IMODE(p.stat().st_mode))
                cfg=Path(paths['config']); cfg.chmod(0o644)
                denied=cli('status',expected=2); self.assertEqual('SCOPE_DENIED',denied['code'])
                self.assertEqual(0o644,stat.S_IMODE(cfg.stat().st_mode))


@unittest.skipUnless(available(),'Explicit optional YAML dependencies unavailable')
class SetupCliTests(unittest.TestCase):
    setUp=native.NativeCliTests.setUp
    run_cli=native.NativeCliTests.run_cli
    register=native.NativeCliTests.register
    event=native.NativeCliTests.event

    def test_shared_source_status_scope_and_retained_intents(self):
        self.harness.chmod(0o775)
        self.register()
        status=self.run_cli('status'); data=status['data']
        self.assertEqual('aggregate',data['status_context']); self.assertTrue(data['effective_available'])
        self.assertEqual(1,len(data['harnesses'])); self.assertTrue(data['harnesses'][0]['effective_available'])
        self.assertEqual(1,sum(w['code']=='WRITABLE_SOURCE_PATH' for w in status['warnings']))
        one=self.run_cli('status','--harness',str(self.harness))['data']; self.assertTrue(one['harness_registered']); self.assertTrue(one['effective_available']); self.assertNotIn('harnesses',one)
        missing=self.run_cli('status','--harness',str(self.root/'missing'))['data']; self.assertFalse(missing['harness_registered']); self.assertFalse(missing['effective_available'])
        self.run_cli('disable','--harness',str(self.harness)); self.assertFalse(self.run_cli('status')['data']['effective_available'])
        self.run_cli('enable','--harness',str(self.harness)); self.assertEqual(0o775,stat.S_IMODE(self.harness.stat().st_mode))
        req=dict(self.scope,assignment_id='preview')
        preview=self.run_cli('scope','create','--dry-run',req=req)
        self.assertEqual('preview',preview['scope_id']); self.assertEqual('preview',preview['data']['scope_id']); self.assertFalse(preview['changed'])
        self.assertEqual(['assignment'],[x['scope_id'] for x in self.run_cli('scope','list')['data']['scopes']])
        created=self.run_cli('scope','create',req=req); self.assertTrue(created['changed']); self.assertEqual('preview',created['scope_id'])
        self.assertFalse(self.run_cli('scope','create',req=req)['changed'])
        self.assertTrue(self.run_cli('scope','close','--scope','preview','--dry-run')['data']['would_close'])
        self.assertFalse(self.run_cli('scope','close','--scope','preview','--dry-run')['data']['closed'])
        self.assertTrue(self.run_cli('scope','close','--scope','preview')['changed'])
        self.assertFalse(self.run_cli('scope','close','--scope','preview')['changed'])
        rows={x['scope_id']:x for x in self.run_cli('scope','list')['data']['scopes']}
        self.assertTrue(rows['preview']['closed']); self.assertFalse(rows['assignment']['closed'])
        self.run_cli('scope','manifest','--scope','preview',expected=2)
        self.run_cli('bundle','provision',*self.flags,'--approve-content')
        pending=self.run_cli('pending'); self.assertFalse(pending['pending'])
        for intent in (self.loc['state']/'registry-intent.json',self.loc['state']/'bundles'/self.bid/'intent.json'):
            self.assertEqual('committed',json.loads(intent.read_text())['state'])
        self.assertEqual(0o775,stat.S_IMODE(self.harness.stat().st_mode))
        proc=subprocess.run([sys.executable,'-B',str(BASE/'scripts/install.py'),'install','--target',str(self.harness),'--knowledge','--dry-run'],env=self.env,umask=0o002,capture_output=True,text=True,timeout=20)
        self.assertEqual(0,proc.returncode,(proc.stdout,proc.stderr)); self.assertIn('Current process umask 0002 permits group write',proc.stderr); self.assertIn('Source path',proc.stderr)
        self.assertFalse((self.harness/'.claude/skills/tokenmiser-knowledge/SKILL.md').exists())
        # A registry transaction really pending must suppress aggregate readiness.
        store=OperatorStore(self.loc); row={'id':str(uuid4()),'slug':'next','title':'Next','description':'Next','project_ids':[str(uuid4())],'classification':'internal','enabled':True}
        req={'schema':1,'expected_generation':2,'record':row}; plan=store.registry_change('register',req,dry_run=True)
        def crash(point):
            if point=='after-intent': raise OSError('fixture interrupted registry')
        with self.assertRaises(OSError): store.registry_change('register',req,confirm=plan['confirm'],inject=crash)
        data=self.run_cli('status')['data']; self.assertTrue(data['pending_registry']); self.assertFalse(data['effective_available']); self.assertFalse(data['harnesses'][0]['effective_available'])

    def test_cli_readiness_and_operator_recovery_preview(self):
        self.register()
        cat=self.loc['content']/'index.md'; original=cat.read_bytes(); cat.write_bytes(b'foreign')
        result=self.run_cli('status')['data']; self.assertFalse(result['effective_available']); self.assertEqual('catalogue-mismatch',result['registry_state'])
        proc=subprocess.run([sys.executable,'-B',str(BASE/'scripts/install.py'),'install','--target',str(self.harness),'--knowledge','--dry-run'],env=self.env,capture_output=True,text=True,timeout=20)
        self.assertEqual(2,proc.returncode); self.assertEqual(b'foreign',cat.read_bytes()); cat.write_bytes(original)
        store=OperatorStore(self.loc)
        from knowledge_service import KnowledgeService
        def crash(point):
            if point=='provision-marker': raise OSError('fixture interruption')
        with self.assertRaises(OSError): KnowledgeService(store,lambda _:True).provision('assignment',self.bid,inject=crash)
        status=self.run_cli('status'); self.assertTrue(status['pending']); data=status['data']; self.assertFalse(data['effective_available']); self.assertEqual([self.bid],data['pending_provision_bundles'])
        self.assertEqual([self.bid],self.run_cli('status','--harness',str(self.harness))['data']['pending_provision_bundles'])
        self.assertTrue(self.run_cli('pending')['pending'])
        self.run_cli('bundle','provision',*self.flags,'--approve-content'); self.assertTrue(self.run_cli('status')['data']['effective_available'])
        jid=json.loads((self.loc['state']/'bundles'/self.bid/'intent.json').read_text())['id']
        self.run_cli('recover','--bundle',self.bid,'--transaction',jid,'--strategy','invalid','--dry-run',expected=2)
        preview=self.run_cli('recover','--bundle',self.bid,'--transaction',jid,'--strategy','forward','--dry-run'); self.assertFalse(preview['changed'])
        repeat=self.run_cli('recover','--bundle',self.bid,'--transaction',jid,'--strategy','forward','--approve-content'); self.assertFalse(repeat['changed']); self.assertEqual('no-op',repeat['status'])
        registry=self.loc['state']/'registry-intent.json'; rid=json.loads(registry.read_text())['id']; raw=registry.read_bytes()
        result=self.run_cli('recover','--transaction',rid,'--strategy','forward'); self.assertFalse(result['changed']); self.assertEqual('no-op',result['status']); self.assertEqual(raw,registry.read_bytes())
        intent=self.loc['state']/'bundles'/self.bid/'intent.json'; before=intent.read_bytes(); intent.write_bytes(b'[]')
        self.run_cli('pending',expected=2); self.assertEqual(b'[]',intent.read_bytes())
        malformed=json.loads(before); malformed['before_generation']={}; intent.write_bytes(canonical(malformed))
        self.run_cli('pending',expected=3); self.assertEqual(canonical(malformed),intent.read_bytes()); intent.write_bytes(before)

    def test_native_curation_is_separate_from_acceptance_and_publication_ids(self):
        self.register(); self.run_cli('bundle','provision',*self.flags,'--approve-content')
        start=self.event('task.started',{'objective':'Review fixture','acceptance_criteria':['Evidence checked'],'baselines':[],'backend':None})
        self.run_cli('event',*self.flags,'--approve-content',req=start)
        end=self.event('task.completed',{'execution_outcome':'success','acceptance':'not-assessed','acceptance_evidence':[],'remaining':['Independent review']})
        self.run_cli('event',*self.flags,'--approve-content',req=end)
        report=self.run_cli('doctor',*self.flags)['data']['findings']; pending=next(x for x in report if x['code']=='KNOWLEDGE_PENDING')
        self.assertEqual('not-assessed',pending['acceptance']); self.assertEqual('warning',pending['severity'])
        self.assertTrue(any(x['code']=='APPLICABILITY_UNKNOWN' and x['severity']=='warning' for x in report))
        # A different completion event for the same closed attempt cannot backdate acceptance.
        self.run_cli('event',*self.flags,'--approve-content',req=dict(end,event_id=str(uuid4())),expected=2)
        task=self.run_cli('show',*self.flags,'--concept','task-'+self.tid)['data']
        draft={'local_id':'summary','operation':'update','target':{'bundle_id':self.bid,'concept_id':'task-'+self.tid},'suggested_path':None,'resource_id':None,'reason':'Current summary','evidence_ids':[],'dependencies':[],'classification':'internal','conflicts':[]}
        proposal={'schema':1,'proposal_id':str(uuid4()),'event_id':None,'task':{'task_id':self.tid,'attempt_id':self.aid},'scope_id':'assignment','bundle_id':self.bid,'producer_invocation':None,'draft':draft,'expected_digest':task['digest'],'expected_generation':3,'status':'pending'}
        self.run_cli('propose',*self.flags,'--approve-content',req=proposal)
        s=self.run_cli('stage',*self.flags,'--approve-content',req={'schema':1,'stage':{'schema':1,'proposal_ids':[proposal['proposal_id']],'approved_tree':[task['path']],'expected_generation':3},'metadata':{}})['data']
        tx=s['transaction_id']; Path(s['prose'][task['path']]).write_text('# Reviewed summary\n\nExecution finished; acceptance has not been assessed.\n')
        first=self.run_cli('validate',*self.flags,'--transaction',tx); self.assertTrue(first['changed']); v=first['data']; self.assertEqual(tx,v['transaction_id'])
        again=self.run_cli('validate',*self.flags,'--transaction',tx); self.assertFalse(again['changed']); self.assertEqual('no-op',again['status']); self.assertEqual(v['receipt'],again['data']['receipt'])
        args=('publish',*self.flags,'--transaction',tx,'--expected-generation','3','--receipt',v['receipt'],'--approve-content')
        preview=self.run_cli(*args,'--dry-run')['data']; self.assertEqual(tx,preview['transaction_id']); self.assertIsNone(preview['journal_transaction_id'])
        published=self.run_cli(*args)['data']; self.assertEqual(tx,published['transaction_id']); jid=published['journal_transaction_id']; self.assertTrue(jid); self.assertNotEqual(tx,jid)
        self.assertEqual(jid,json.loads((self.loc['state']/'bundles'/self.bid/'intent.json').read_text())['id'])
        again=self.run_cli(*args); self.assertEqual('no-op',again['status']); self.assertEqual(tx,again['data']['transaction_id']); self.assertIsNone(again['data']['journal_transaction_id'])
        current=self.run_cli('show',*self.flags,'--concept','task-'+self.tid)['data']
        req={'schema':1,'task_id':self.tid,'expected_generation':4,'expected_digest':current['digest']}
        self.run_cli('curation',*self.flags,'--approve-content',req=req)
        self.assertNotIn('KNOWLEDGE_PENDING',{x['code'] for x in self.run_cli('doctor',*self.flags)['data']['findings']})
        final=self.run_cli('show',*self.flags,'--concept','task-'+self.tid)['data']['content']; self.assertIn('not-assessed',final); self.assertIn('current',final)
        self.assertFalse(self.run_cli('pending')['pending'])
        retry=self.run_cli(*args); self.assertEqual(4,retry['data']['generation']); self.assertEqual(5,retry['data']['current_generation']); self.assertEqual(5,retry['generations'][self.bid]); self.assertFalse(retry['changed'])

if __name__=='__main__': unittest.main()
