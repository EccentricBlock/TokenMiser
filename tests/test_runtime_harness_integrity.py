"""Revision-3 integrity, safety and recovery regressions using synthetic data."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE/'scripts'),str(BASE/'evals'),str(BASE/'evals/harness')]
import search_mcp
import claude_scopes
import cbm_reconcile
from evidence import verify_artifacts, comparison
from security import environment
from run import safe_write, report_data, database, digest, parser
from process import capture


class SearchIntegrity(unittest.TestCase):
    def test_cursor_is_query_offset_and_instance_bound(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'a').write_text('hit\nhit\nhit\n')
            s=search_mcp.Search({'r':d}); args={'root_id':'r','query':'hit','limit':1}
            first=s.execute('search_text',args); cursor=first['next_cursor']; snap,offset,mac=cursor.split(':')
            self.assertEqual('1',offset)
            self.assertEqual(2,s.execute('search_text',dict(args,cursor=cursor))['entries'][0]['line'])
            for value in (snap+':2:'+mac,snap+':0:'+mac,snap+':1:'+('0'*64)):
                with self.assertRaises(ValueError):s.execute('search_text',dict(args,cursor=value))
            with self.assertRaises(ValueError):search_mcp.Search({'r':d}).execute('search_text',dict(args,cursor=cursor))
            with self.assertRaises(ValueError):s.execute('search_text',dict(args,cursor=cursor,limit=2))
    def test_excerpt_one_file_hash_and_scan_limit(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'a').write_text('x\n'*10000); s=search_mcp.Search({'r':d})
            with patch.object(search_mcp,'sha',wraps=search_mcp.sha) as hashes:
                result=s.execute('read_excerpt',{'root_id':'r','path':'a','start_line':1,'end_line':10000,'limit':5})
                self.assertEqual(5,len(result['entries']));self.assertLessEqual(hashes.call_count,3)
            with patch.object(search_mcp,'MAX_SECONDS',0):
                result=s.execute('read_excerpt',{'root_id':'r','path':'a'})
                self.assertTrue(result['partial']);self.assertEqual([],result['entries']);self.assertIsNone(result['next_cursor'])
            with self.assertRaises(ValueError):s.execute('read_excerpt',{'root_id':'r','path':'a','start_line':'1'})


class EvidenceIntegrity(unittest.TestCase):
    def test_artifact_corruption_path_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d); ident='a'*32; f=path/(ident+'.stdout'); raw=b'synthetic evidence'
            artifact=safe_write(f,raw);rows=[{'attempt_id':ident,'artifacts':[artifact]}]
            self.assertEqual('verified-stored-references',verify_artifacts(path,rows)['status'])
            with self.assertRaises(FileExistsError):safe_write(f,b'new')
            self.assertEqual(raw,f.read_bytes());self.assertFalse(list(path.glob('.evidence-*')))
            f.write_bytes(b'X'*len(raw));self.assertEqual('invalid',verify_artifacts(path,rows)['status'])
            f.unlink();f.symlink_to('/etc/passwd');self.assertEqual('invalid',verify_artifacts(path,rows)['status'])
            for bad in (dict(artifact,path='../secret'),dict(artifact,path='b'*32+'.stdout'),dict(artifact,bytes=True)):
                self.assertEqual('invalid',verify_artifacts(path,[{'attempt_id':ident,'artifacts':[bad]}])['status'])
            self.assertEqual('invalid',verify_artifacts(path,[{'attempt_id':ident,'artifacts':[artifact,artifact]}])['status'])
    def test_metadata_tampering_and_attempt_membership(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d); ident='a'*32; p={'jobs':[['test.case',1]]};fp={'execution':'offline'}
            with database(path,True) as db:
                db.execute('INSERT INTO run VALUES (?,?,?,?)',(ident,json.dumps(p),json.dumps(fp),digest({'id':ident,'plan':p,'fingerprint':fp})));db.commit()
                self.assertEqual('verified',report_data(db,path)['metadata_integrity'])
                db.execute('INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?)',('b'*32,ident,'other',1,'completed','pass','0','{}'));db.commit()
                with self.assertRaises(ValueError):report_data(db,path)
                db.execute('DELETE FROM attempts');db.execute('UPDATE run SET plan=?',(json.dumps({'jobs':[]}),));db.commit()
                with self.assertRaises(ValueError):report_data(db,path)
    def test_compare_does_not_require_identical_package_or_pick_best_retry(self):
        plan={'jobs':[['c',1]],'profile':'smoke','case_digest':'same','fixture_digest':'same','settings':{}}
        row={'case_id':'c','repetition':1,'status':'completed','verdict':'unverified','cost_usd':'0.010','wall_seconds':1}
        def run(ident,package,attempts):return {'run_id':ident,'plan':plan,'fingerprint':{'package_fingerprint':package,'execution':'offline'},'metadata_integrity':'verified','attempt_integrity':'verified','evidence_integrity':{'status':'verified-stored-references','issues':[]},'attempts':attempts}
        left=run('a','old',[row]);right=run('b','new',[dict(row,cost_usd='0.015')]);out=comparison(left,right)
        self.assertTrue(out['matched']);self.assertTrue(out['package_changed']);self.assertEqual('0.005',out['pairs'][0]['delta_host_cost_usd'])
        self.assertFalse(comparison(left,left)['matched']);self.assertEqual([],comparison(left,run('b','new',[row,row]))['pairs'])
        right['fingerprint']['endpoint']='other';self.assertFalse(comparison(left,right)['matched'])
    def test_resume_flags_inherit_when_omitted(self):
        a=parser().parse_args(['resume','a'*32]);self.assertIsNone(a.native_search);self.assertIsNone(a.tool_search);self.assertIsNone(a.use_default_endpoint)
        b=parser().parse_args(['resume','a'*32,'--native-search','--tool-search','disabled']);self.assertTrue(b.native_search);self.assertEqual('disabled',b.tool_search)


class ObservationIntegrity(unittest.TestCase):
    def test_tool_and_child_correlation_never_infers_parent_or_loaded_role(self):
        from observations import project
        import stream_audit
        def f(ident,typ,**kw):return dict(type=typ,uuid=ident,session_id='s',**kw)
        frames=[f('p','assistant',message={'content':[{'type':'tool_use','id':'d','name':'Agent','input':{'subagent_type':'investigator','secret':'not retained'}}]}),
                f('c','assistant',agent_id='child',message={'content':[{'type':'tool_use','id':'read','name':'Read','input':{'file_path':'not retained'}}]}),
                f('r','user',agent_id='child',message={'content':[{'type':'tool_result','tool_use_id':'read','is_error':False,'content':'not retained'}]}),
                f('d','user',tool_use_result={'status':'completed','agentId':'child','isAsync':False},message={'content':[{'type':'tool_result','tool_use_id':'d','is_error':False}]}),
                f('end','result',subtype='success',is_error=False,total_cost_usd=0,usage={'input_tokens':123,'output_tokens':5,'cache_read_input_tokens':0})]
        raw=b''.join(json.dumps(x).encode()+b'\n' for x in frames)
        report=project(frames,stream_audit.audit(raw));op=next(x for x in report['operations'] if x['tool_use_id']=='read')
        self.assertEqual('unique',op['binding']);self.assertEqual('reported-success',op['terminal']);self.assertEqual('investigator',op['candidate_child_binding']['requested_role']);self.assertIsNone(op['observed_role_field'])
        parent=next(x for x in report['operations'] if x['tool_use_id']=='d');self.assertIsNone(parent['actor_id']);self.assertNotIn('not retained',json.dumps(report));self.assertEqual(0,report['usage'][0]['metrics']['cache_read_input_tokens']);self.assertIsNone(report['usage'][0]['metrics']['cache_creation_input_tokens'])


class NativeAndAuthIntegrity(unittest.TestCase):
    def test_environment_overrides_do_not_prove_equivalence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'codebase-memory-mcp';p.write_text('synthetic');p.chmod(0o700);entry={'command':str(p)}
            self.assertTrue(claude_scopes.equivalent(entry,entry,Path(d)))
            for env in ({'PATH':'/foreign'},{'HOME':'/foreign'},{'LD_PRELOAD':'/foreign'},{'UNREVIEWED':'same'}):
                changed=dict(entry,env=env)
                self.assertFalse(claude_scopes.equivalent(changed,changed,Path(d)))
    def test_token_cannot_be_in_endpoint_path(self):
        a=SimpleNamespace(auth_mode='oauth',auth_token_env='TOKEN',auth_target_env=None,base_url_env='URL',use_default_endpoint=False,allow_loopback_http=False,tool_search='auto')
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):environment(a,{'TOKEN':'sentinel-token','URL':'https://example.invalid/sentinel-token'},Path(d))
            env,secrets,endpoint=environment(a,{'TOKEN':'sentinel-token','URL':'https://example.invalid'},Path(d));self.assertEqual('sentinel-token',env['CLAUDE_CODE_OAUTH_TOKEN']);self.assertEqual(64,len(endpoint))
    def test_capture_rejects_unbounded_input_before_spawn(self):
        with self.assertRaises(ValueError):capture(['/nonexistent'],'/',{},b'x'*(1024*1024+1),1,1024)
        with self.assertRaises(ValueError):capture(['/nonexistent'],'/',{},b'',0,1024)


if __name__=='__main__':unittest.main()
