"""CBM control-plane tests with synthetic executables; NOT native compatibility evidence."""
import hashlib
import json
import os
from pathlib import Path
import sys
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout, redirect_stderr
import io

BASE=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(BASE/'scripts'))
import cbm as C
import cbm_state as S
import cbm_protocol as P

FAKE='''import json, sys, time
mode=sys.argv[1]
for line in sys.stdin:
    m=json.loads(line)
    if 'id' not in m: continue
    if mode=='timeout': time.sleep(10); continue
    if mode=='broken': break
    if mode=='invalid': print('garbage',flush=True); continue
    if mode=='flood': sys.stderr.write('x'*9000000);sys.stderr.flush();continue
    if mode=='wrong-id': m['id']+=1
    if m['method']=='initialize': result={'protocolVersion':'2025-03-26','capabilities':{'tools':{}}}
    elif m['method']=='tools/list':
        result={'tools':[{'name':'list_projects','inputSchema':{'type':'object'}}]}
        if mode=='cursor':result={'tools':[],'nextCursor':'repeat'}
    else: result={'structuredContent':{'projects':[]}}
    print(json.dumps({'jsonrpc':'2.0','method':'notifications/message','params':{}}),flush=True)
    print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':result}),flush=True)
'''

class CBMTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name);self.state=self.home/'.config/tokenmiser/cbm'
        self.repo=self.home/'repo with spaces';self.repo.mkdir();subprocess.run(['git','init','-q',str(self.repo)],check=True)
        self.bin=self.home/'codebase-memory-mcp';self.bin.write_bytes(b'fake executable');self.bin.chmod(0o700)
        self.identity=C.file_identity(self.bin,executable=True);self.original=self.bin.read_bytes()
        self.patcher=patch.object(C,'home_paths',return_value=(self.home,self.state));self.patcher.start();self.addCleanup(self.patcher.stop)
        self.env=patch.dict(os.environ,{k:v for k,v in os.environ.items() if not k.startswith('CBM_')},clear=True);self.env.start();self.addCleanup(self.env.stop)
    def cli(self,*args,expected=0):
        out=io.StringIO();err=io.StringIO()
        with redirect_stdout(out),redirect_stderr(err): rc=C.main(list(args))
        self.assertEqual(expected,rc,err.getvalue());return json.loads(out.getvalue()) if out.getvalue() else err.getvalue()
    def args(self,mode='managed',binary=None):
        return ['--mode',mode,'--binary',str(binary or self.bin),'--release','v9.8.7','--provenance','synthetic test only','--root',str(self.repo)]
    def staged(self,mode='managed'):
        self.cli('apply',*self.args(mode));return C.manifest(self.state)
    def record(self,m):
        return {'release':m['contract']['release'],'architecture':m['contract']['architecture'],'binary_identity':m['contract']['binary_identity'],
                'contract_sha256':hashlib.sha256(S.encode(m['contract'])).hexdigest(),'provenance':'synthetic fixture not native',
                'evidence':{g:'test fixture' for g in C.GATES},'query_tools':['list_projects'],
                'schemas':{n:{'type':'object'} for n in ('list_projects','index_status','index_repository')},
                'protocol':'2025-03-26','status':{'stopped':{'exit':1,'pattern':'stopped'},'persistent':{'exit':0,'pattern':'persistent (?P<identity>[0-9]+)'}},
                'settings':{k:v for k,v in C.SETTINGS.items()},'index_args':{'persistence':'cache'},
                'mapping':{'project_path':'path','project_id':'name','watch_field':'watch.active','watch_value':True,'indexed_status':['indexed']},
                'harnesses':{'claude':{'config':str(self.home/'.claude.json'),'registration':'codebase-memory-mcp','evidence':'synthetic'}}}
    def approved(self,mode='managed'):
        m=self.staged(mode);r=self.record(m);p=self.home/'record.json';p.write_bytes(S.encode(r));self.cli('approve',str(p));return C.manifest(self.state),r
    def test_disabled_and_plan_no_writes_or_execution(self):
        with patch.object(C,'native',side_effect=AssertionError('native invoked')):
            self.cli('apply','--mode','disabled');result=self.cli('plan',*self.args())
        self.assertFalse(self.state.exists());self.assertEqual(self.identity,result['plan']['contract']['binary_identity'])
    def test_reuse_and_idempotence(self):
        self.staged();snapshot={p:p.read_bytes() for p in self.state.iterdir()};r=self.cli('apply',*self.args())
        self.assertFalse(r['changed']);self.assertEqual(snapshot,{p:p.read_bytes() for p in self.state.iterdir()});self.assertEqual(self.original,self.bin.read_bytes())
    def test_clean_binary_stage_and_no_overwrite(self):
        target=self.home/'bin'/'codebase-memory-mcp';args=self.args(binary=target)+['--source-binary',str(self.bin)]
        self.cli('apply',*args);self.assertEqual(self.original,target.read_bytes());self.assertTrue(os.access(target,os.X_OK))
        target.write_bytes(b'changed');self.cli('apply',*args,expected=1);self.assertEqual(b'changed',target.read_bytes())
    def test_non_executable_does_not_write(self):
        self.bin.chmod(0o600);self.cli('apply',*self.args(),expected=1);self.assertFalse(self.state.exists())
    def test_symlink_and_broad_root_refused(self):
        alias=self.home/'alias';alias.symlink_to(self.repo,target_is_directory=True)
        for p in (alias,self.home):
            args=self.args()[:-1]+[str(p)];self.cli('plan',*args,expected=1)
    def test_inherited_cache_and_runtime_conflict(self):
        for key in ('CBM_CACHE_DIR','CBM_RUNTIME_DIR','CBM_UNREVIEWED'):
            with patch.dict(os.environ,{key:'/other'}):self.cli('plan',*self.args(),expected=1)
    def test_unowned_unit_collision(self):
        p=self.home/'.config/systemd/user'/C.SERVICE;p.parent.mkdir(parents=True);p.write_text('user-owned')
        self.cli('apply',*self.args(),expected=1);self.assertEqual('user-owned',p.read_text());self.assertFalse((self.state/'manifest.json').exists())
    def test_native_gate_refuses_unapproved(self):
        self.staged()
        with patch.object(C,'native',side_effect=AssertionError('must not run native')):
            self.cli('service-start',expected=1);self.cli('configure',expected=1);self.cli('reconcile',expected=1)
            self.assertEqual('unknown',self.cli('doctor')['daemon'])
    def test_record_binding_and_unknown_tools(self):
        m=self.staged();r=self.record(m)
        for bad in (dict(r,binary_identity=[0]*6),dict(r,contract_sha256='0'*64),dict(r,query_tools=['delete_project']),dict(r,evidence={})):
            with self.assertRaises(ValueError):C.validate_record(m,bad)
    def test_external_no_lifecycle_and_removal(self):
        m,r=self.approved('external')
        with patch.object(C,'native',side_effect=AssertionError('must not touch daemon')):
            self.cli('service-start',expected=1);self.cli('configure',expected=1);self.cli('reconcile',expected=1);self.cli('remove')
        self.assertTrue(self.bin.exists());self.assertFalse((self.state/'manifest.json').exists())
    def test_doctor_only_status_and_unknown_not_healthy(self):
        m,r=self.approved('external')
        with patch.object(C,'native',return_value=(1,'stopped')) as run:
            result=self.cli('doctor');self.assertEqual('stopped',result['daemon']);self.assertFalse(result['healthy']);self.assertEqual([['daemon','status']], [x.args[1] for x in run.call_args_list])
    def test_daemon_identity_and_no_takeover(self):
        m,r=self.approved()
        with patch.object(C,'native',return_value=(0,'persistent 123')) as run:
            self.cli('service-start',expected=1);self.assertEqual(1,run.call_count)
    def test_restart_new_boot_lease_and_stop_identity(self):
        m,r=self.approved();S.atomic(self.state/'lease.json',S.encode({'identity':'old','boot_id':'oldboot'}))
        with patch.object(C,'boot_id',return_value='newboot'),patch.object(C,'verify_settings'),patch.object(C,'daemon_status',side_effect=[('stopped',None),('stopped',None),('persistent','123')]),patch.object(C,'native',return_value=(0,'')):
            self.cli('service-start')
        self.assertEqual('123',S.load(self.state/'lease.json')['identity'])
        with patch.object(C,'boot_id',return_value='newboot'),patch.object(C,'daemon_status',return_value=('persistent','456')),patch.object(C,'native',side_effect=AssertionError('no stop')):
            self.cli('service-stop',expected=1)
    def test_configure_empty_cache_only(self):
        m,r=self.approved();cache=Path(m['contract']['cache'])
        actual={k:'other' for k in C.SETTINGS}
        def native(m,args):
            if args[1]=='get':return 0,actual[args[2]]
            actual[args[2]]=args[3];return 0,''
        with patch.object(C,'daemon_status',return_value=('stopped',None)),patch.object(C,'native',side_effect=native) as run,patch.object(C,'verify_settings'):
            self.cli('configure');self.assertEqual(C.SETTINGS,actual);self.assertEqual(len(C.SETTINGS),sum(x.args[1][1]=='set' for x in run.call_args_list));self.assertFalse(S.load(cache/'config.json')['ui_enabled'])
        with patch.object(C,'daemon_status',return_value=('stopped',None)),patch.object(C,'verify_settings',side_effect=ValueError('mismatch')),patch.object(C,'native',side_effect=AssertionError('no overwrite')):
            self.cli('configure',expected=1)
    def test_unit_generation_spaces_and_timer(self):
        units=C.unit_files(self.state,60);self.assertIn('RemainAfterExit=yes',units[C.SERVICE]);self.assertNotIn('Restart=',units[C.SERVICE]);self.assertIn('TimeoutStartSec=10',units[C.HEALTH]);self.assertIn('After='+C.SERVICE,units[C.RECONCILE]);self.assertEqual('"a b%%$$"',C.quote_unit('a b%$'))
    def test_publish_preserves_unrelated_and_remove_semantic(self):
        m,r=self.approved('external');cfg=self.home/'.claude.json';cfg.write_text('{"theme":"dark","mcpServers":{"other":{"command":"other"}}}')
        with patch.object(C,'readiness',return_value='123'):
            self.cli('publish','--kind','claude','--config',str(cfg))
            self.assertTrue(self.cli('publish','--kind','claude','--config',str(cfg))['reused'])
        data=json.loads(cfg.read_text());data['theme']='light';cfg.write_text(json.dumps(data));self.cli('remove')
        self.assertEqual({'theme':'light','mcpServers':{'other':{'command':'other'}}},json.loads(cfg.read_text()))
    def test_publish_conflict_and_record_required(self):
        m,r=self.approved('external');cfg=self.home/'.claude.json';cfg.write_text('{"mcpServers":{"codebase-memory-mcp":{"command":"different"}}}')
        before=cfg.read_bytes()
        with patch.object(C,'readiness',return_value='123'):
            self.cli('publish','--kind','claude','--config',str(cfg),expected=1)
            self.cli('publish','--kind','vscode','--config',str(cfg),expected=1)
        self.assertEqual(before,cfg.read_bytes())
    def test_project_binding_ambiguity(self):
        mp={'project_path':'path','project_id':'name'};p=str(self.repo)
        self.assertEqual('id',C.project_id({'projects':[{'path':p,'name':'id'},{'path':'/other','name':'other'}]},p,mp))
        with self.assertRaises(ValueError):C.project_id({'projects':[{'path':p,'name':'id'},{'path':'/other','name':'id'}]},p,mp)
        with self.assertRaises(ValueError):C.project_id({'projects':[{'path':p,'name':'id'},{'path':p,'name':'other'}]},p,mp)
    def test_revocation_and_replaced_root(self):
        self.staged();before=C.root_identity(str(self.repo),self.home);self.repo.rename(self.home/'old');self.repo.mkdir();subprocess.run(['git','init','-q',str(self.repo)],check=True)
        self.assertNotEqual(before,C.root_identity(str(self.repo),self.home));self.cli('unregister',str(self.repo));self.assertEqual([],self.cli('projects')['desired'])
    def test_low_disk_refusal(self):
        with patch.object(C.shutil,'disk_usage',return_value=type('D',(),{'free':100,'total':1000})()):
            with self.assertRaises(ValueError):C.disk_guard(self.home)
    def test_transaction_rollback_after_commit(self):
        S.private_dir(self.state);p=self.state/'target';original=S.atomic
        def fail(path,data,*args,**kwargs):
            original(path,data,*args,**kwargs)
            if path==p and data==b'new':raise OSError('post commit')
        with patch.object(S,'atomic',side_effect=fail):
            with self.assertRaises(OSError):S.transaction(self.state/'journal.json',[(p,None,b'new',0o600)])
        self.assertFalse(p.exists());self.assertFalse((self.state/'journal.json').exists())
    def test_recovery_preserves_conflict(self):
        S.private_dir(self.state);p=self.state/'target';p.write_bytes(b'user edit');p.chmod(0o600)
        j=self.state/'journal.json';j.write_bytes(S.encode({'schema':1,'entries':[{'path':str(p),'before':S.b64(b'old'),'after':S.b64(b'new'),'old_mode':0o600,'new_mode':0o600}]}))
        with self.assertRaises(ValueError):S.recover(j)
        self.assertEqual(b'user edit',p.read_bytes());self.assertTrue(j.exists())
    def test_lock_and_fifo_rejection(self):
        with S.lock(self.state):
            with self.assertRaises(BlockingIOError):
                with S.lock(self.state):pass
        p=self.state/'fifo';os.mkfifo(p)
        with self.assertRaises(ValueError):S.read(p)
    def test_archive_extract_and_traversal_refusal(self):
        archive=self.home/'release.tar.gz';target=self.home/'output'
        with tarfile.open(archive,'w:gz') as tar:tar.add(self.bin,arcname='release/codebase-memory-mcp')
        self.assertTrue(C.extract_binary(archive,target)['extracted']);self.assertEqual(self.original,target.read_bytes())
        target.unlink()
        with tarfile.open(archive,'w:gz') as tar:tar.add(self.bin,arcname='../codebase-memory-mcp')
        with self.assertRaises(ValueError):C.extract_binary(archive,target)
        self.assertFalse(target.exists())
    def test_route_requires_current_generation_and_approved_project(self):
        m,r=self.approved();entry=m['inventory'][0]['id']
        observed={'daemon_identity':'123','boot_id':C.boot_id(),'projects':[{'entry':entry,'state':'usable-unverified','project':'id'}]}
        S.atomic(self.state/'observed.json',S.encode(observed))
        with patch.object(C,'readiness',return_value='123'):
            self.assertEqual('id',C.route(m,self.state,r,str(self.repo))['native_project'])
        with patch.object(C,'readiness',return_value='new'):
            with self.assertRaises(ValueError):C.route(m,self.state,r,str(self.repo))
    def test_client_templates_do_not_write_and_use_launcher(self):
        self.staged();templates=self.cli('client-config')
        self.assertIn('mcp_servers.codebase-memory-mcp',templates['codex_toml'])
        self.assertEqual('launch',templates['custom']['args'][-1]);self.assertFalse((self.home/'.claude.json').exists())
    def test_plan_reports_partial_unit_collision(self):
        p=self.home/'.config/systemd/user'/C.SERVICE;p.parent.mkdir(parents=True);p.write_text('foreign')
        result=self.cli('plan',*self.args());self.assertIn(str(p),result['inspection']['unowned_collisions']);self.assertFalse(self.state.exists())
    def test_reconcile_index_success_and_independent_missing_root(self):
        m,r=self.approved();other=self.home/'missing';other.mkdir();subprocess.run(['git','init','-q',str(other)],check=True)
        m['inventory'].insert(0,{'id':'missing','identity':C.root_identity(str(other),self.home),'watch':True});other.rename(self.home/'moved')
        calls=[]
        class FakeSession:
            def __init__(self,*args,**kwargs):self.indexed=False
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def tools(self):return r['schemas']
            def call(self,name,args,timeout=None):
                calls.append(name)
                if name=='list_projects':return {'projects':[{'path':str(self_outer.repo),'name':'id'}] if self.indexed else []}
                if name=='index_repository':self.indexed=True;return {'status':'indexed'}
                return {'watch':{'active':True}}
        self_outer=self
        with patch.object(C,'Session',FakeSession),patch.object(C,'readiness',return_value='123'),patch.object(C,'disk_guard'),patch.object(C,'native',return_value=(0,'{"watch":{"active":true}}')):
            result=C.reconcile(m,self.state,r)
        self.assertEqual(['failed','usable-unverified'],[x['state'] for x in result['projects']]);self.assertEqual(['list_projects','index_repository','list_projects','index_status'],calls)
    def test_route_git_change_is_stale(self):
        m,r=self.approved();entry=m['inventory'][0]['id']
        S.atomic(self.state/'observed.json',S.encode({'daemon_identity':'123','boot_id':C.boot_id(),'projects':[{'entry':entry,'state':'usable-unverified','project':'id','git':C.git_observation(str(self.repo))}]}))
        (self.repo/'untracked.txt').write_text('changed')
        with patch.object(C,'readiness',return_value='123'):
            self.assertEqual('stale',C.route(m,self.state,r,str(self.repo))['freshness'])
    def test_protocol_notifications_and_tools(self):
        with P.Session([sys.executable,'-u','-c',FAKE,'normal'],self.home,dict(os.environ),timeout=2) as session:
            self.assertEqual({'list_projects':{'type':'object'}},session.tools());self.assertEqual({'projects':[]},session.call('list_projects',{}))
        self.assertIsNotNone(session.proc.poll())
    def test_protocol_malformed_timeout_and_flood(self):
        for mode in ('invalid','wrong-id','timeout','broken','flood'):
            with self.subTest(mode=mode):
                session=P.Session([sys.executable,'-u','-c',FAKE,mode],self.home,dict(os.environ),timeout=.4)
                with self.assertRaises((ValueError,TimeoutError,EOFError,OSError)):
                    with session:pass
                self.assertIsNotNone(session.proc.poll())
    def test_protocol_repeat_cursor_and_cli_output_budget(self):
        with P.Session([sys.executable,'-u','-c',FAKE,'cursor'],self.home,dict(os.environ),timeout=2) as session:
            with self.assertRaises(ValueError):session.tools()
        with self.assertRaises(ValueError):C.run_bounded([sys.executable,'-c','print("x"*100000)'],dict(os.environ),self.home,2)

    def test_orphaned_observations_and_intents_refuse_apply(self):
        S.private_dir(self.state)
        for name in ('observed.json','index-intents.json'):
            p=self.state/name;S.atomic(p,b'{}')
            self.assertIn(str(p),self.cli('plan',*self.args())['inspection']['unowned_collisions'])
            self.cli('apply',*self.args(),expected=1)
            self.assertEqual(b'{}',p.read_bytes());p.unlink()

    def test_domain_overlap_and_nonprivate_cache_refusal(self):
        for cache in (self.state,self.bin,self.home/'.config',self.repo):
            self.cli('plan',*self.args(),'--cache',str(cache),expected=1)
        cache=self.home/'public cache';cache.mkdir(mode=0o755)
        self.cli('plan',*self.args(),'--cache',str(cache),expected=1)
        self.assertFalse(self.state.exists())

    def test_no_state_operations_do_not_create_state(self):
        for cmd in ('projects','settings','client-config','recover','agent-config'):
            self.cli(cmd,expected=1);self.assertFalse(self.state.exists())

    def test_startup_intent_survives_uncertain_native_start(self):
        m,r=self.approved()
        with patch.object(C,'daemon_status',return_value=('stopped',None)),patch.object(C,'verify_settings'),patch.object(C,'native',side_effect=TimeoutError('uncertain')):
            self.cli('service-start',expected=1)
        self.assertEqual('starting',S.load(self.state/'lease.json')['state'])
        with patch.object(C,'daemon_status',return_value=('stopped',None)),patch.object(C,'native',side_effect=AssertionError('no duplicate startup')):
            self.cli('service-start',expected=1);self.cli('clear-lease')
        self.assertFalse((self.state/'lease.json').exists())

    def test_existing_settings_probe_cannot_start_daemon(self):
        m,r=self.approved();cache=Path(m['contract']['cache']);S.private_dir(cache);S.atomic(cache/'config.json',b'{}')
        with patch.object(C,'daemon_status',side_effect=[('stopped',None),('persistent','unexpected')]),patch.object(C,'verify_settings'):
            self.cli('configure',expected=1)

    def test_uncertain_index_never_repeated_and_old_route_invalidated(self):
        m,r=self.approved();entry=m['inventory'][0]['id'];old={'entry':entry,'state':'usable-unverified','project':'old','git':C.git_observation(str(self.repo))}
        C.save_observed(self.state,'123',[old]);calls=[]
        class F:
            def __init__(self,*a,**kw):pass
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def tools(self):return r['schemas']
            def call(self,name,args,timeout=None):
                calls.append(name)
                if name=='list_projects':return {'projects':[]}
                self_outer.assertEqual([],S.load(self_outer.state/'observed.json')['projects'])
                self_outer.assertIn(entry,C.index_intents(self_outer.state))
                raise TimeoutError('uncertain submission')
        self_outer=self
        with patch.object(C,'Session',F),patch.object(C,'readiness',return_value='123'),patch.object(C,'disk_guard'):
            a=C.reconcile(m,self.state,r);self.assertTrue(a['projects'][0]['pending_index'])
            b=C.reconcile(m,self.state,r,True);self.assertTrue(b['projects'][0]['pending_index'])
            with self.assertRaises(ValueError):C.route(m,self.state,r,str(self.repo))
        self.assertEqual(['list_projects','index_repository'],calls)
        self.cli('unregister',str(self.repo),expected=1);self.cli('remove',expected=1)
        self.cli('clear-index-intent',str(self.repo),'--confirm-no-running-job');self.assertEqual({},C.index_intents(self.state))
        self.assertEqual('failed',S.load(self.state/'observed.json')['projects'][0]['state'])

    def test_interrupted_reconciliation_invalidates_previous_route(self):
        m,r=self.approved();entry=m['inventory'][0]['id']
        C.save_observed(self.state,'123',[{'entry':entry,'state':'usable-unverified','project':'old'}])
        with patch.object(C,'readiness',return_value='123'),patch.object(C,'Session',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):C.reconcile(m,self.state,r)
            self.assertEqual([],S.load(self.state/'observed.json')['projects'])
            with self.assertRaises(ValueError):C.route(m,self.state,r,str(self.repo))

    def test_failed_external_probe_revokes_previous_route(self):
        m,r=self.approved('external');entry=m['inventory'][0]['id']
        C.save_observed(self.state,'123',[{'entry':entry,'state':'usable-unverified','project':'old'}])
        with patch.object(C,'readiness',return_value='123'),patch.object(C,'Session',side_effect=TimeoutError('probe failed')):
            self.cli('probe',str(self.repo),expected=1)
            self.assertEqual([],S.load(self.state/'observed.json')['projects'])
            with self.assertRaises(ValueError):C.route(m,self.state,r,str(self.repo))

    def test_publish_name_and_agent_config_match_verified_subset(self):
        m,r=self.approved('external');cfg=self.home/'.claude.json'
        with patch.object(C,'readiness',return_value='123'):
            self.cli('agent-config',expected=1)
            self.cli('publish','--kind','claude','--config',str(cfg),'--name','wrong-name',expected=1)
            self.assertFalse(cfg.exists())
            self.cli('publish','--kind','claude','--config',str(cfg));result=self.cli('agent-config')
            self.assertEqual(['--inherit-mcp'],result['installer_args']);self.assertEqual(['--mcp-server','codebase-memory-mcp','--mcp-tools','list_projects'],result['optional_explicit_args'])
            self.assertEqual(['mcp__codebase-memory-mcp__list_projects'],result['permissions']['allow'])
            cfg.write_text('{}');self.cli('agent-config',expected=1)

    def test_native_profile_requires_exact_reviewed_query_schema(self):
        m=self.staged();r=self.record(m);r['frontend_args']=['--tool-profile=scout']
        with self.assertRaises(ValueError):C.validate_record(m,r)
        r['evidence']['frontend-profile']='synthetic';r['frontend_schemas']={'list_projects':r['schemas']['list_projects']}
        C.validate_record(m,r)
        r['frontend_schemas']['index_repository']={'type':'object'}
        with self.assertRaises(ValueError):C.validate_record(m,r)
        r['frontend_args']=['--unsafe']
        with self.assertRaises(ValueError):C.validate_record(m,r)

    def test_launch_rechecks_local_identity_and_passes_profile(self):
        m,r=self.approved('external');r['frontend_args']=['--tool-profile=scout']
        with patch.object(C.Path,'cwd',return_value=self.repo),patch.object(C,'route',return_value={'freshness':'usable-unverified'}),patch.object(C.os,'execve') as execute:
            C.launch(m,self.state,r);self.assertEqual([str(self.bin),'--tool-profile=scout'],execute.call_args.args[1])
            execute.reset_mock();self.bin.write_bytes(b'changed')
            with self.assertRaises(ValueError):C.launch(m,self.state,r)
            execute.assert_not_called()

    def test_launch_refuses_concurrent_inventory_lock(self):
        self.staged()
        with S.lock(self.state),patch.object(C,'launch',side_effect=AssertionError('must not launch')):
            self.cli('launch',expected=1)

    def test_recovery_prevalidates_all_entries_and_duplicates(self):
        S.private_dir(self.state);p=self.state/'target';S.atomic(p,b'new');j=self.state/'journal.json'
        valid={'path':str(p),'before':S.b64(b'old'),'after':S.b64(b'new'),'old_mode':0o600,'new_mode':0o600}
        for entries in ([{'bad':True},valid],[valid,valid],[dict(valid,new_mode=True),valid]):
            raw=S.encode({'schema':1,'entries':entries});S.atomic(j,raw,expected=S.read(j))
            with self.assertRaises(ValueError):S.recover(j)
            self.assertEqual(b'new',p.read_bytes());self.assertEqual(raw,j.read_bytes())

    def test_git_observation_distinguishes_dirty_path_changes(self):
        (self.repo/'one').write_text('x');first=C.git_observation(str(self.repo));(self.repo/'two').write_text('x');second=C.git_observation(str(self.repo))
        self.assertTrue(first['dirty']);self.assertTrue(second['dirty']);self.assertNotEqual(first['status_sha256'],second['status_sha256'])

    def test_protocol_failed_session_refuses_reuse_and_close_is_idempotent(self):
        session=P.Session([sys.executable,'-u','-c',FAKE,'wrong-id'],self.home,dict(os.environ),timeout=1)
        with self.assertRaises(ValueError):session.request('initialize',{})
        with self.assertRaisesRegex(ValueError,'unusable'):session.request('initialize',{})
        session.close();session.close();self.assertIsNotNone(session.proc.poll())

    def test_owned_settings_resume_after_native_commit_timeout(self):
        m,r=self.approved();actual={k:'old' for k in C.SETTINGS};first=True;writes=[]
        def native(m,args):
            nonlocal first
            if args[1]=='get':return 0,actual[args[2]]
            actual[args[2]]=args[3];writes.append(args[2])
            if first:first=False;raise TimeoutError('committed but lost response')
            return 0,''
        with patch.object(C,'daemon_status',return_value=('stopped',None)),patch.object(C,'native',side_effect=native):
            self.cli('configure',expected=1);intent=S.load(self.state/'settings-intent.json');self.assertEqual('auto_index',intent['pending']['key'])
            self.cli('service-start',expected=1);self.cli('configure',expected=1)
            self.cli('configure','--resume-owned-settings')
        self.assertEqual(list(C.SETTINGS),writes);self.assertFalse((self.state/'settings-intent.json').exists());self.assertEqual(C.SETTINGS,actual)

    def test_settings_resume_preserves_conflicting_native_edits(self):
        m,r=self.approved();actual={k:'old' for k in C.SETTINGS};writes=[]
        def native(m,args):
            if args[1]=='get':return 0,actual[args[2]]
            writes.append(args[2]);raise TimeoutError('uncertain')
        with patch.object(C,'daemon_status',return_value=('stopped',None)),patch.object(C,'native',side_effect=native):
            self.cli('configure',expected=1);actual['auto_index']='user-change'
            self.cli('configure','--resume-owned-settings',expected=1)
            self.assertEqual(['auto_index'],writes);self.assertEqual('user-change',actual['auto_index'])
            self.cli('abandon-settings-intent','--confirm-retain-cache');self.assertFalse((self.state/'settings-intent.json').exists())
        self.assertTrue(Path(m['contract']['cache']).exists())

    def test_settings_check_existing_cache_never_writes_native_settings(self):
        m,r=self.approved();cache=Path(m['contract']['cache']);S.private_dir(cache);S.atomic(cache/'config.json',S.encode({'ui_enabled':False}))
        with patch.object(C,'daemon_status',return_value=('stopped',None)),patch.object(C,'native',return_value=(0,'different')) as run:
            result=self.cli('settings-check');self.assertFalse(result['all_match']);self.assertTrue(all(x.args[1][1]=='get' for x in run.call_args_list));self.assertEqual(len(C.SETTINGS),run.call_count)
        self.assertFalse((self.state/'settings-intent.json').exists())

    def test_reused_client_blocks_removal_until_detached(self):
        m,r=self.approved('external');cfg=self.home/'.claude.json';original=S.encode({'mcpServers':{'codebase-memory-mcp':C.client_entry(m,self.state)}});cfg.write_bytes(original)
        with patch.object(C,'readiness',return_value='123'):
            result=self.cli('publish','--kind','claude','--config',str(cfg));self.assertTrue(result['reused']);self.assertFalse(result['owned'])
            self.cli('remove',expected=1);self.assertEqual(original,cfg.read_bytes())
            cfg.write_bytes(S.encode({'mcpServers':{},'other':'keep'}));self.cli('remove')
        self.assertEqual({'mcpServers':{},'other':'keep'},S.load(cfg))

if __name__=='__main__':unittest.main()
