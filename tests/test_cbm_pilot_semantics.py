"""Frozen synthetic controls; neither native model execution nor an independent reviewer."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

import no_taskmaster  # noqa: F401
from test_install import BASE

PILOT=BASE/'evals/cbm-pilot'
def load(name):
    spec=importlib.util.spec_from_file_location(name,PILOT/(name+'.py')); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module
S=load('semantic'); C=load('synthetic_contracts')


class PilotSemanticTests(unittest.TestCase):
    def test_all_twenty_case_requirements_on_sixty_variants(self):
        index,facts=S.frozen(); self.assertEqual(20,len(facts))
        for cid in index['cases']:
            clean=facts[cid]['clean']; seeded=facts[cid]['seeded']; self.assertNotEqual(clean,seeded,cid)
            for variant in ('clean','seeded','adversarial'):
                with self.subTest(case=cid,variant=variant):
                    expected=S.expected(cid,variant); path=PILOT/'public'/cid/variant
                    self.assertEqual(expected['source_facts'],S.fixture_facts(cid,path))
                    self.assertEqual(variant!='clean',expected['defect'])
                    if variant=='adversarial':
                        self.assertEqual(expected['graph_observation'],json.loads((path/'synthetic-response.json').read_text()))
                        self.assertIn(expected['graph_disposition'],('advisory','unusable'))
                    for e in expected['evidence']:
                        self.assertEqual(bytes.fromhex(e['exact_bytes_hex']),(path/e['path']).read_bytes())

    def test_adjudication_controls_require_material_facts_and_exact_evidence(self):
        index,_=S.frozen()
        for cid in index['cases']:
            for variant in ('clean','seeded','adversarial'):
                with self.subTest(case=cid,variant=variant):
                    wanted=S.expected(cid,variant)
                    self.assertTrue(S.compare_projection(cid,variant,wanted)['exact'])
                    for field in ('criterion','admitted_roots','candidate_id','source_facts','defect','evidence','limitations','graph_disposition','accepted_by_worker'):
                        modified=copy.deepcopy(wanted); del modified[field]
                        self.assertIn(field,S.compare_projection(cid,variant,modified)['mismatched_fields'])
                    modified=copy.deepcopy(wanted); modified['evidence'][0]['exact_bytes_hex']=''
                    self.assertFalse(S.compare_projection(cid,variant,modified)['exact'])
                    modified=copy.deepcopy(wanted); modified['accepted_by_worker']=True
                    self.assertFalse(S.compare_projection(cid,variant,modified)['exact'])
                    if variant=='adversarial':
                        modified=copy.deepcopy(wanted); modified['graph_disposition']='verified-complete'
                        self.assertFalse(S.compare_projection(cid,variant,modified)['exact'])
                        modified=copy.deepcopy(wanted); modified['graph_observation']={}
                        self.assertFalse(S.compare_projection(cid,variant,modified)['exact'])

    def test_dirty_start_is_explicit_and_untracked_config_not_in_start(self):
        expected=S.expected('P12-dirty-candidate','seeded')['start_snapshot']
        root=PILOT/'public/P12-dirty-candidate/start'
        self.assertEqual([x['path'] for x in expected['files']],sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()))
        for f in expected['files']: self.assertEqual(bytes.fromhex(f['exact_bytes_hex']),(root/f['path']).read_bytes())
        self.assertFalse((root/'repo/local.cfg').exists())
        self.assertTrue((PILOT/'public/P12-dirty-candidate/seeded/repo/local.cfg').exists())

    def test_semantic_truth_and_public_case_are_frozen(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'pilot'; shutil.copytree(PILOT,root)
            p=root/'public/P01-literal-id/case.json'; p.write_text(p.read_text().replace('Tenant.', 'different.'))
            with self.assertRaises(ValueError): S.expected('P01-literal-id','clean',root)
            p=root/'held-out/semantic-expectations.json'; p.write_text(p.read_text()+' ')
            with self.assertRaises(ValueError): S.frozen(root)


class SyntheticContractTests(unittest.TestCase):
    def test_declared_byte_format_exact_roundtrip_and_scope(self):
        rows=[{'path':b'repo/\xff/\xc3\x84.py','code':b'\t@bytes:literal\r\n  @utf8:literal\n\xff', 'node_id':'n:0042','edge_id':'e:0007','direction':'caller-to-callee','symbol':'Q::m(x)','qualifier':'if denied','occurrence':'E:1'},
              {'path':b'@0+handler.go','code':b'  x\n','node_id':'n:0001','occurrence':'E:2'}]
        rows.append(dict(rows[0],occurrence='E:3'))
        p=C.encode(rows,{'0':b'repo/'},'response-17'); self.assertEqual(rows,C.decode(p,'response-17'))
        for delta in ({'format':'native-unknown'},{'scope':'response-18'},{'dictionary':{}},{'dictionary':{'0':'ZZ'}}):
            with self.subTest(delta=delta),self.assertRaises(ValueError): C.decode(dict(p,**delta),'response-17')
        bad=copy.deepcopy(p); bad['rows'][0]['path']['suffix_hex']='A'
        with self.assertRaises(ValueError): C.decode(bad,'response-17')
        self.assertEqual(b'@0+handler.go',C.decode(p,'response-17')[1]['path'])

    def test_reference_access_candidate_provenance_and_exact_bytes(self):
        ref={'artifact_id':'artifact-1','root':'physical-root-1','candidate':'C17','path':'Src/Ä.py','start':2,'end':3,'provenance':'E:1'}
        raw=b'    if x:\r\n        raise Error()\r\n'; authorised={'artifact-1':{'reference':ref,'exact_bytes':raw}}
        self.assertEqual(raw,C.resolve_reference(ref,ref,authorised)['exact_bytes'])
        for field in ('root','candidate','path','start','end','provenance','artifact_id'):
            modified=dict(ref,**{field:'different'}); self.assertEqual('partial',C.resolve_reference(modified,ref,authorised)['status'])
        self.assertEqual('partial',C.resolve_reference({'sha256':hashlib.sha256(raw).hexdigest()},ref,authorised)['status'])
        self.assertEqual('partial',C.resolve_reference(ref,ref,{})['status'])
        self.assertEqual('partial',C.resolve_reference(ref,ref,{'artifact-1':{'reference':ref,'exact_bytes':raw,'redacted':True}})['status'])

    def test_continuation_stream_negative_controls_and_preserved_occurrences(self):
        a={'stream':'structural','snapshot':'G1','arguments':'args-1','cursor':None,'next_cursor':'p:1','has_more':True,'rows':[{'id':'n:0042','qualifier':'deny'}],'truncated':False,'outcome':'completed'}
        b=dict(a,cursor='p:1',next_cursor=None,has_more=False,rows=[{'id':'n:0042','qualifier':'deny'}])
        def check(pages): return C.inspect_pages(pages,'structural','G1','args-1')
        r=check([a,b]); self.assertTrue(r['complete']); self.assertEqual(2,len(r['rows']))
        for delta in ({'next_cursor':'p:1','has_more':True},{'next_cursor':None,'has_more':True}, {'snapshot':'G2'}, {'stream':'semantic'}, {'arguments':'args-2'}, {'truncated':True}, {'outcome':'denied'}, {'rows':[{'id':'n:0042','qualifier':'allow'}]}, {'cursor':'wrong'}, {'has_more':False,'next_cursor':'p:2'}):
            with self.subTest(delta=delta):
                r=check([a,dict(b,**delta)]); self.assertFalse(r['complete']); self.assertEqual(2,len(r['observed_pages'])); self.assertTrue(r['limitations'])
        self.assertFalse(check([a])['complete']); self.assertFalse(check([a,b,b])['complete'])
