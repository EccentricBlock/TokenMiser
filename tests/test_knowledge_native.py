"""Native upstream checker, managed policy and disposable public CLI integration."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import no_taskmaster  # noqa: F401

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'scripts'))
from knowledge_native import available, report, validate_snapshot
from knowledge_profile import managed_metadata
from knowledge_registry import OperatorStore
from knowledge_schema import ContractError, canonical, digest


def uid(): return str(uuid4())

@unittest.skipUnless(available(),'Explicit optional YAML dependencies unavailable')
class NativeTests(unittest.TestCase):
    def files(self):
        return {'index.md': b'---\nokf_version: "0.3"\ntitle: Example\n---\n# Contents\n\n- [Auth](auth/)\n',
                'auth/index.md':b'# Contents\n\n- [Auth](auth.md)\n',
                'auth/auth.md':b'---\ntype: on\ntitle: yes\nx-number: 012\nx-octal: 0o12\ngenerated:\n  by: agent:fixture\n  at: 2026-01-01T00:00:00Z\nverified:\n  - by: human:fixture\n    at: 2026-01-02T00:00:00Z\nsources:\n  - id: s\n    resource: https://example.invalid/source\n---\n# Auth\n\nObservation [^s].\n',
                'log.md':b'# Log\n\n## 2026-01-02\n\n- Synthetic verification\n'}
    def test_native_conformance_with_yaml12_shadow(self):
        files=self.files(); before=copy.deepcopy(files); r=report(files)
        self.assertEqual(4,r['files_checked']); self.assertEqual([],r['errors']); self.assertEqual([],r['warnings']); self.assertTrue(validate_snapshot(files)); self.assertEqual(before,files)
    def test_upstream_errors_and_warnings_separate(self):
        files=self.files(); files['log.md']=b'## invalid\n'; r=report(files); self.assertIn('E005',r['errors']); self.assertFalse(validate_snapshot(files))
        files=self.files(); files['auth/auth.md']+=b'\n[missing](missing.md)\n'; r=report(files); self.assertEqual([],r['errors']); self.assertTrue(r['warnings']); self.assertFalse(validate_snapshot(files))
    def test_unsupported_version_and_unsafe_input(self):
        for key,value in [('index.md',b'---\nokf_version: "0.2"\n---\n# root\n'),('../escape.md',b'x'),('auth/auth.md',b'---\ntype: Test\nx: &anchor a\ny: *anchor\n---\nBody\n')]:
            with self.subTest(key=key),self.assertRaises(ContractError): report(dict(self.files(),**{key:value}))
    def test_missing_dependency_fails_closed(self):
        with patch('knowledge_native.available',return_value=False):
            with self.assertRaisesRegex(ContractError,'DEPENDENCY_MISSING'): report(self.files())
    def test_vendored_checker_unmodified_on_portable_example(self):
        p=subprocess.run([sys.executable,'-B',str(BASE/'vendor/okf/validate.py'),str(BASE/'examples/knowledge/synthetic-bundle'),'--json','--strict'],capture_output=True,text=True,timeout=15)
        self.assertEqual(0,p.returncode,p.stderr); r=json.loads(p.stdout); self.assertEqual((0,0),(r['errors'],r['warnings']))

@unittest.skipUnless(available(),'Explicit optional YAML dependencies unavailable')
class NativeCliTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root=Path(self.temp.name)
        self.env=dict(os.environ,HOME=str(self.root),XDG_DATA_HOME=str(self.root/'data'),XDG_STATE_HOME=str(self.root/'state'),XDG_CONFIG_HOME=str(self.root/'config'))
        self.bid,self.pid,self.hid,self.rid,self.cid,self.tid,self.aid=[uid() for _ in range(7)]
        self.harness=self.root/'harness'; self.harness.mkdir(mode=0o700)
        self.bundle={'id':self.bid,'slug':'native','title':'Native','description':'Disposable test','project_ids':[self.pid],'classification':'internal','enabled':True}
        self.scope={'schema':1,'assignment_id':'assignment','harness_id':self.hid,'bundle_ids':[self.bid],'repository_ids':[self.rid],'checkout_ids':[self.cid],'source_roots':[str(self.harness)],'exclusions':[],'classification_ceiling':'internal','source_only':False}
        self.loc={'content':self.root/'data/tokenmiser/knowledge','state':self.root/'state/tokenmiser/knowledge','config':self.root/'config/tokenmiser/knowledge/config.json'}
        self.flags=('--scope','assignment','--bundle',self.bid)
    def run_cli(self,*args,req=None,expected=0):
        if req is not None:
            path=self.root/'request.json';path.write_bytes(canonical(req));args+=('--input',str(path))
        p=subprocess.run([sys.executable,'-B',str(BASE/'scripts/knowledge.py'),*args],env=self.env,capture_output=True,text=True,timeout=20)
        self.assertEqual(expected,p.returncode,(p.stdout,p.stderr,args)); return json.loads(p.stdout)
    def register(self):
        self.run_cli('configure',req={'schema':1,'expected_digest':None,'patch':{}})
        repo={'id':self.rid,'project_id':self.pid,'checkouts':[{'id':self.cid,'root':str(self.harness)}]}
        for action,gen,record in [('register',0,self.bundle),('map',1,repo)]:
            req={'schema':1,'expected_generation':gen,'record':record}; plan=self.run_cli('bundle',action,'--dry-run',req=req)['data']; self.run_cli('bundle',action,'--confirm',plan['confirm'],req=req)
        _,config=OperatorStore(self.loc).config()
        self.run_cli('configure',req={'schema':1,'expected_digest':digest(config),'patch':{'enabled':True,'harnesses':[{'id':self.hid,'root':str(self.harness),'enabled':True,'bundle_ids':[self.bid],'repository_ids':[self.rid]}]}})
        self.run_cli('scope','create',req=self.scope)
    def event(self,typ,payload):
        return {'schema':1,'event_id':uid(),'type':typ,'task_id':self.tid,'attempt_id':self.aid,'scope_id':'assignment','observed_at':'2026-12-05T12:00:00Z','producer':{'role':'parent','invocation_id':None},'parent_invocation_id':None,'trace_id':None,'payload':payload}
    def test_owned_opt_in_skill_and_disabled_retention(self):
        def install(*args,expected=0):
            p=subprocess.run([sys.executable,'-B',str(BASE/'scripts/install.py'),*args,'--target',str(self.harness)],env=self.env,capture_output=True,text=True,timeout=20)
            self.assertEqual(expected,p.returncode,(p.stdout,p.stderr)); return p
        skill=self.harness/'.claude/skills/tokenmiser-knowledge/SKILL.md'
        install('install','--knowledge',expected=2); self.assertFalse(skill.exists()); self.assertFalse(self.loc['content'].exists())
        self.register(); self.run_cli('bundle','provision',*self.flags,'--approve-content')
        install('install'); self.assertFalse(skill.exists())
        install('install','--knowledge','--dry-run'); self.assertFalse(skill.exists())
        install('install','--knowledge'); self.assertTrue(skill.exists())
        install('check'); manifest=json.loads((self.harness/'.claude/tokenmiser-install.json').read_text())
        self.assertIn('.claude/skills/tokenmiser-knowledge/SKILL.md',manifest['files']); self.assertEqual(7,sum('tokenmiser-knowledge/' in p for p in manifest['files']))
        self.run_cli('disable','--harness',str(self.harness)); install('install','--knowledge',expected=2)
        install('install','--no-knowledge'); self.assertFalse(skill.exists())
        install('uninstall'); self.assertTrue((self.loc['content']/'native/index.md').exists())
    def test_real_cli_lifecycle_stage_publish_and_export(self):
        self.register(); self.assertEqual('NATIVE_VALIDATION_PER_SNAPSHOT',self.run_cli('status')['data']['write_gate'])
        self.run_cli('bundle','provision',*self.flags,'--dry-run','--approve-content'); self.assertFalse((self.loc['content']/'native').exists())
        self.run_cli('bundle','provision',*self.flags,'--approve-content')
        event=self.event('task.started',{'objective':'Auth research','acceptance_criteria':['Verify current source'],'baselines':[],'backend':None})
        self.run_cli('event',*self.flags,req=event,expected=4)
        first=self.run_cli('event',*self.flags,'--approve-content',req=event); self.assertTrue(first['changed']); self.assertEqual(2,first['data']['generation'])
        retry=self.run_cli('event',*self.flags,'--approve-content',req=event);self.assertFalse(retry['changed']);self.assertEqual(first['data'],retry['data'])
        self.assertIn('Auth research',self.run_cli('show',*self.flags,'--concept','task-'+self.tid)['data']['content'])
        self.assertTrue(self.run_cli('query',req={'schema':1,'scope_id':'assignment','query':'Auth'})['data']['matches'])
        self.assertIn(self.tid,self.run_cli('pending',*self.flags)['data']['tasks'])
        manifest=self.run_cli('scope','manifest','--scope','assignment')['data']
        self.assertEqual(2,manifest['generations'][self.bid]); self.assertTrue(any(x['ref']['concept_id']=='task-'+self.tid for x in manifest['files']))
        from knowledge_schema import raw_hash
        for row in manifest['files']: self.assertEqual(row['digest'],raw_hash(Path(row['read_path']).read_bytes()))
        # The native checker must not grant acceptance or semantic authority.
        end=self.event('task.completed',{'execution_outcome':'success','acceptance':'accepted','acceptance_evidence':['fabricated'],'remaining':[]})
        self.run_cli('event',*self.flags,'--approve-content',req=end,expected=4)
        draft={'local_id':'draft','operation':'create','target':None,'suggested_path':'architecture/auth.md','resource_id':None,'reason':'context','evidence_ids':[],'dependencies':[],'classification':'internal','conflicts':[]}
        proposal={'schema':1,'proposal_id':uid(),'event_id':None,'task':{'task_id':self.tid,'attempt_id':self.aid},'scope_id':'assignment','bundle_id':self.bid,'producer_invocation':None,'draft':draft,'expected_digest':None,'expected_generation':2,'status':'pending'}
        self.run_cli('propose',*self.flags,'--approve-content',req=proposal)
        stage={'schema':1,'proposal_ids':[proposal['proposal_id']],'approved_tree':['architecture/auth.md'],'expected_generation':2}
        meta=managed_metadata('auth',self.pid,'internal','Architecture','Auth')
        r=self.run_cli('stage',*self.flags,'--approve-content',req={'schema':1,'stage':stage,'metadata':{'architecture/auth.md':meta}})['data']; tx=r['transaction_id']; prose=Path(r['prose']['architecture/auth.md'])
        prose.write_text('# Auth\n\nAn observation, not independently verified.\n')
        receipt=self.run_cli('validate',*self.flags,'--transaction',tx)['data']['receipt']
        prose.write_text('# Edited\n'); self.run_cli('publish',*self.flags,'--transaction',tx,'--expected-generation','2','--receipt',receipt,'--approve-content',expected=3)
        receipt=self.run_cli('validate',*self.flags,'--transaction',tx)['data']['receipt']; self.run_cli('publish',*self.flags,'--transaction',tx,'--expected-generation','2','--receipt',receipt,'--approve-content')
        self.assertIn('Edited',self.run_cli('show',*self.flags,'--concept','auth')['data']['content'])
        out=self.root/'export'; self.run_cli('export',*self.flags,'--output',str(out),'--approve-content')
        raw=subprocess.run([sys.executable,'-B',str(BASE/'vendor/okf/validate.py'),str(out),'--strict','--json'],capture_output=True,text=True,timeout=20)
        self.assertEqual(0,raw.returncode,(raw.stdout,raw.stderr))
        self.run_cli('doctor',*self.flags)
        # Exercise actual CLI reference-only evidence capture, reconstruction and stale source.
        from test_knowledge import fixture
        req,hb=fixture(); source=self.harness/'a.md'; source.write_bytes(b'a\nb\n')
        req['scope']['scope_id']='assignment'; req['scope']['roots'][0]['path']=str(self.harness)
        base=req['scope']['baselines'][0]; base.update(repository_id=self.rid,checkout_id=self.cid)
        hb['scope']=copy.deepcopy(req['scope']); hb['baselines']=copy.deepcopy(req['scope']['baselines']); hb['evidence'][0]['source']['baseline']=copy.deepcopy(base)
        bindings={'root':{'repository_id':self.rid,'checkout_id':self.cid,'checkout_root':str(self.harness),'path':str(self.harness),'files':{'a.md':raw_hash(source.read_bytes())}}}
        evidence=self.run_cli('ingest',*self.flags,'--approve-content',req={'schema':1,'request':req,'handback':hb,'bindings':bindings})['data']['mapped']['E1']
        req['source_only']=False
        resolution={'schema':1,'request':req,'bindings':bindings}
        self.assertEqual('a\nb',self.run_cli('evidence','resolve',*self.flags,'--id',evidence,req=resolution)['data']['excerpt'])
        source.write_bytes(b'a\nc\n'); self.assertEqual('stale',self.run_cli('evidence','resolve',*self.flags,'--id',evidence,req=resolution)['data']['state'])
        self.run_cli('redact',*self.flags,expected=2)
        self.run_cli('scope','close','--scope','assignment'); self.run_cli('show',*self.flags,'--concept','auth',expected=2)
        self.assertTrue((out/'architecture/auth.md').exists())

if __name__=='__main__': unittest.main()
