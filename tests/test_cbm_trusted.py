"""Trusted-host regression fixtures. Real subprocess MCP, synthetic native and systemd effects.
No real CBM, systemd bus, account or network is used by this suite.
"""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_cbm import BASE, C, S

# Keep this order: the import above puts scripts/ on sys.path for those below.
# isort: split

import cbm_trusted as T

FAKE = r'''
import json, os, pathlib, sys
base = pathlib.Path(__file__).resolve().parent
state = base / 'native-state'
log = base / 'native-log'
args = sys.argv[1:]
with log.open('a') as f: f.write(json.dumps(args) + '\n')
if args == ['--version']:
    print((base / 'version').read_text()); sys.exit(0)
if args == ['daemon', '--help']:
    print('start stop status'); sys.exit(0)
if args == ['daemon', 'status']:
    print('persistent fixture' if state.exists() else 'stopped fixture'); sys.exit(0 if state.exists() else 1)
if args == ['daemon', 'start']:
    if (base / 'unsupported').exists(): print('unsupported', file=sys.stderr); sys.exit(2)
    state.write_text('running'); print('started'); sys.exit(0)
if args == ['daemon', 'stop']:
    state.unlink(missing_ok=True); print('stopped'); sys.exit(0)
if args: sys.exit(2)
for line in sys.stdin:
    msg = json.loads(line)
    if 'id' not in msg: continue
    method = msg['method']
    if method == 'initialize':
        result = {'protocolVersion': '2024-11-05', 'capabilities': {'tools': {}}}
    elif method == 'tools/list':
        names = {'list_projects': {}, 'index_status': {'project': {}}, 'get_graph_schema': {'project': {}},
                 'index_repository': {'repo_path': {}, 'name': {}, 'async': {}, 'status': {}}}
        if (base / 'no-index').exists(): del names['index_repository']
        result = {'tools': [{'name': n, 'inputSchema': {'type': 'object', 'properties': p,
                   'required': ['repo_path'] if n == 'index_repository' else ['project'] if n in ('index_status','get_graph_schema') else []}} for n,p in names.items()]}
    elif method == 'tools/call':
        params = msg['params']; name = params['name']; argv = params['arguments']
        with log.open('a') as f: f.write(json.dumps(params) + '\n')
        if name == 'index_repository' and not argv.get('status'):
            (base / 'index-effect').write_text(json.dumps(argv))
        result = {'content': [{'type': 'text', 'text': json.dumps({'tool': name, 'arguments': argv, 'fixture': True})}]}
        if (base / 'tool-error').exists(): result = {'content': [{'type': 'text', 'text': '{"error":"native failure"}'}]}
        if (base / 'malformed-result').exists(): result = {'unknown': True}
        if (base / 'failed-index').exists(): result = {'structuredContent': {'state': 'failed', 'error': 'fixture failure'}}
    else: result = {}
    print(json.dumps({'jsonrpc': '2.0', 'id': msg['id'], 'result': result}), flush=True)
'''


class TrustedCBMTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.state = self.home / '.config/tokenmiser/cbm-trusted'
        self.legacy = self.home / '.config/tokenmiser/cbm'
        self.bindir = self.home / 'bin'; self.bindir.mkdir()
        self.binary = self.bindir / T.NAME
        self.binary.write_text('#!' + sys.executable + '\n' + FAKE); self.binary.chmod(0o755)
        (self.bindir / 'version').write_text('0.12.1-fixture')
        self.repo = self.home / 'Work' / 'repos' / 'repo'; self.repo.mkdir(parents=True)
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True)
        self.cache = self.home / '.cache/codebase-memory-mcp'; self.cache.mkdir(mode=0o700, parents=True)
        (self.cache / 'existing.db').write_bytes(b'existing graph')
        self.knowledge = self.home / '.config/tokenmiser/knowledge/config.json'; self.knowledge.parent.mkdir(parents=True)
        self.knowledge.write_bytes(b'{"enabled": true}')
        self.home_patch = patch.object(T, 'home_paths', return_value=(self.home, self.state)); self.home_patch.start(); self.addCleanup(self.home_patch.stop)
        env = {k:v for k,v in os.environ.items() if not k.startswith('CBM_')}
        self.env_patch = patch.dict(os.environ, env, clear=True); self.env_patch.start(); self.addCleanup(self.env_patch.stop)

    def cli(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try: code = C.dispatch(list(args))
            except SystemExit as e: code = e.code
        self.assertEqual(expected, code, out.getvalue() + err.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else err.getvalue()

    def install(self, *args):
        return self.cli('install', '--binary', str(self.binary), *args)

    def log(self):
        p = self.bindir / 'native-log'
        return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []

    def assert_preserved(self):
        self.assertEqual(b'existing graph', (self.cache / 'existing.db').read_bytes())
        self.assertEqual(b'{"enabled": true}', self.knowledge.read_bytes())
        self.assertTrue(self.binary.exists())

    def fake_systemd(self, home, *args):
        if args[0] == 'show': return 0, 'FragmentPath=' + str(T.unit_path(home)) + '\nDropInPaths='
        if args[0] == 'is-active': return 3, 'inactive'
        if args[0] == 'is-enabled': return 1, 'static' if args[-1] == 'tokenmiser-cbm-health.service' else 'disabled'
        return 0, ''

    def stage_legacy(self, mode='managed'):
        # Actual old stage logic (no actual native commands); private directory
        # initially, then reproduce the operator's shared ancestor permissions.
        with patch.object(C, 'home_paths', return_value=(self.home, self.legacy)):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = C.main(['apply','--mode',mode,'--binary',str(self.binary),'--root',str(self.repo),
                             '--collection','omen='+str(self.repo.parent)])
            self.assertEqual(0, rc, err.getvalue())
        return S.load(self.legacy / 'manifest.json')

    def test_plan_and_disabled_have_no_writes_or_native_calls(self):
        self.cli('plan', '--binary', str(self.binary), '--root', str(self.repo.parent))
        self.cli('install', '--mode', 'disabled')
        self.assertFalse(self.state.exists()); self.assertEqual([], self.log()); self.assert_preserved()

    def test_group_writable_ancestors_non_git_and_binary_permission_changes(self):
        self.repo.parent.chmod(0o775); self.repo.chmod(0o775); (self.repo / '.git').chmod(0o775)
        self.binary.chmod(0o775)
        self.install('--root', str(self.repo.parent), '--root', str(self.repo))
        self.binary.chmod(0o750); (self.bindir / 'version').write_text('future-unpinned-fixture')
        status = self.cli('status')
        self.assertEqual('future-unpinned-fixture', status['version']['output'])
        self.assertEqual(0o775, stat.S_IMODE(self.repo.stat().st_mode)); self.assertEqual(0o775, stat.S_IMODE((self.repo/'.git').stat().st_mode))
        self.assertEqual(0o750, stat.S_IMODE(self.binary.stat().st_mode)); self.assert_preserved()

    def test_symlink_binary_retarget_and_root_alias(self):
        alias = self.home / 'cbm'; alias.symlink_to(self.binary)
        root_alias = self.home / 'alias'; root_alias.symlink_to(self.repo, target_is_directory=True)
        self.cli('install','--binary',str(alias),'--root',str(root_alias))
        self.assertEqual([str(self.repo)], T.load(self.state)['roots'])
        self.assertEqual(str(alias), T.load(self.state)['binary'])
        alternative = self.bindir / 'replacement'; alternative.write_bytes(self.binary.read_bytes()); alternative.chmod(0o755)
        alias.unlink(); alias.symlink_to(alternative)
        self.assertEqual(0, self.cli('status')['version']['exit'])

    def test_missing_binary_fails_before_state_creation(self):
        self.binary.chmod(0o600)
        self.cli('install','--binary',str(self.binary),expected=1)
        self.assertFalse(self.state.exists())

    def test_existing_native_daemon_not_stopped_on_install_or_remove(self):
        state = self.bindir/'native-state'; state.write_text('already-running')
        self.install(); self.cli('remove')
        self.assertEqual('already-running', state.read_text()); self.assertEqual([], self.log()); self.assert_preserved()

    def test_native_lifecycle_and_explicit_confirmation(self):
        self.install('--start'); self.assertTrue((self.bindir/'native-state').exists())
        self.cli('stop', expected=2)
        self.cli('restart','--confirm-shared-stop'); self.cli('stop','--confirm-shared-stop')
        self.assertFalse((self.bindir/'native-state').exists())
        self.assertEqual([['daemon','start'],['daemon','status'],['daemon','stop'],['daemon','start'],['daemon','status'],['daemon','stop'],['daemon','status']],self.log())

    def test_unsupported_daemon_does_not_block_install_or_native_frontend(self):
        (self.bindir/'unsupported').touch(); self.install()
        self.assertIn('unsupported',self.cli('start',expected=1)); self.assertTrue(T.load(self.state))
        result = self.cli('verify','--cwd',str(self.repo))
        self.assertEqual('2024-11-05',result['protocol']); self.assertIn('mcp_query',result)

    def test_dynamic_capabilities_and_query_exact_project(self):
        self.install()
        caps = self.cli('capabilities','--cwd',str(self.repo)); self.assertIn('index_repository',caps['tools'])
        self.assertEqual('2024-11-05',caps['protocol'])
        result = self.cli('verify','--cwd',str(self.repo),'--project','existing')
        payload = json.loads(result['result']['content'][0]['text'])
        self.assertEqual({'project':'existing'},payload['arguments'])
        self.assertFalse((self.bindir/'index-effect').exists())

    def test_native_index_explicit_and_status_not_resubmission(self):
        self.install()
        self.cli('index',str(self.repo.parent),expected=2)
        self.cli('index',str(self.repo.parent),'--cwd',str(self.repo.parent),'--name','omen-repos','--async','--confirm-index')
        effect = self.bindir/'index-effect'; original = effect.read_bytes()
        self.assertTrue(json.loads(original)['async'])
        self.cli('index-status',str(self.repo.parent),'--cwd',str(self.repo.parent),'--name','omen-repos')
        self.assertEqual(original,effect.read_bytes())
        self.assertTrue(self.log()[-1]['arguments']['status'])

    def test_missing_native_tool_refuses_only_requested_operation(self):
        self.install(); (self.bindir/'no-index').touch()
        self.assertIn('native tool unavailable',self.cli('index',str(self.repo),'--cwd',str(self.repo),'--confirm-index',expected=1))
        self.assertFalse((self.bindir/'index-effect').exists()); self.cli('projects','--cwd',str(self.repo))

    def test_external_never_controls_lifecycle_or_explicit_index(self):
        self.install('--mode','external'); self.cli('start',expected=1); self.cli('stop','--confirm-shared-stop',expected=1)
        self.cli('startup-enable',expected=1); self.cli('index',str(self.repo),'--confirm-index',expected=1)
        self.assertEqual([],self.log()); self.cli('remove'); self.assert_preserved()

    def test_worktree_discovery_collections_and_registration_preview(self):
        worktree = self.repo.parent/'worktree'; worktree.mkdir(); (worktree/'.git').write_text('gitdir: elsewhere')
        nested = self.repo/'nested'; nested.mkdir(); (nested/'.git').mkdir()
        self.install('--collection','omen='+str(self.repo.parent))
        found = self.cli('discover','--collection','omen')['roots']
        self.assertEqual(sorted(map(str,(self.repo,worktree,nested))),found)
        self.cli('register',*found,'--dry-run'); self.assertEqual([],T.load(self.state)['roots'])
        self.cli('register',*found); self.assertEqual(found,T.load(self.state)['roots'])
        self.cli('collection-remove','omen'); self.assertEqual({},T.load(self.state)['collections'])
        self.assertEqual(found,T.load(self.state)['roots']); self.assertEqual([],self.log())

    def test_discovery_does_not_follow_nested_symlinks(self):
        elsewhere=self.home/'outside'; elsewhere.mkdir(); (elsewhere/'.git').mkdir()
        (self.repo.parent/'alias').symlink_to(elsewhere,target_is_directory=True)
        self.assertEqual([str(self.repo)],self.cli('discover',str(self.repo.parent))['roots'])
        self.assertFalse(self.state.exists())

    def test_native_config_templates_and_environment_consistency(self):
        self.install('--cache',str(self.cache)); config=self.cli('client-config')
        self.assertEqual(str(self.binary),config['claude']['mcpServers'][T.NAME]['command'])
        self.assertEqual(str(self.cache),config['vscode']['servers'][T.NAME]['env']['CBM_CACHE_DIR'])
        self.assertIn('type',config['vscode']['servers'][T.NAME]); self.assertIn(str(self.binary),config['codex_toml'])
        with patch.dict(os.environ,{'CBM_CACHE_DIR':str(self.home/'other')}):
            self.cli('verify','--cwd',str(self.repo),expected=1)
        self.assertEqual([],self.log())

    def test_multiple_json_harnesses_and_owned_only_removal(self):
        self.install(); claude=self.home/'claude.json'; vs=self.home/'vscode.json'; cursor=self.home/'cursor.json'
        claude.write_text('{"unrelated": {"keep": true}}'); claude.chmod(0o664)
        for kind,p in [('claude',claude),('vscode',vs),('cursor',cursor)]: self.cli('configure','--harness',kind,'--config',str(p))
        obj=json.loads(claude.read_bytes()); obj['later']=1; claude.write_text(json.dumps(obj))
        self.cli('remove'); self.assertEqual({'unrelated':{'keep':True},'later':1},json.loads(claude.read_bytes()))
        self.assertFalse(vs.exists()); self.assertFalse(cursor.exists()); self.assertEqual(0o664,stat.S_IMODE(claude.stat().st_mode)); self.assert_preserved()

    def test_reuse_existing_client_with_extra_options_and_no_claim(self):
        self.install(); p=self.home/'config.json'; original=T.encode({'mcpServers':{T.NAME:{'command':str(self.binary),'args':[],'type':'stdio','env':{'EXTRA':'1'}}}}); p.write_bytes(original)
        self.assertFalse(self.cli('configure','--harness','claude','--config',str(p))['owned'])
        self.cli('remove'); self.assertEqual(original,p.read_bytes())

    def test_conflicting_and_duplicate_client_settings_refused(self):
        self.install(); p=self.home/'config.json'
        for obj in ({'mcpServers':{T.NAME:{'command':'other'}}},{'mcpServers':{'alias':{'command':str(self.binary)}}}):
            original=T.encode(obj); p.write_bytes(original)
            self.cli('configure','--harness','claude','--config',str(p),expected=1); self.assertEqual(original,p.read_bytes())
        self.assertEqual({},T.load(self.state)['clients'])

    @unittest.skipIf(sys.version_info < (3,11),'Codex direct merge requires Python 3.11')
    def test_codex_merge_removal_preserves_comments_and_unrelated_changes(self):
        self.install(); p=self.home/'config.toml'; original=b'# existing comment\nmodel = "example"\n'; p.write_bytes(original)
        self.cli('configure','--harness','codex','--config',str(p)); self.cli('configure','--harness','codex','--config',str(p))
        self.assertEqual(str(self.binary),T.parse_toml(p.read_bytes())['mcp_servers'][T.NAME]['command'])
        with p.open('ab') as f: f.write(b'\n[unrelated]\nflag = true\n')
        self.cli('remove'); self.assertEqual(original+b'\n[unrelated]\nflag = true\n',p.read_bytes())

    def test_modified_owned_entry_and_duplicate_json_refused(self):
        self.install(); p=self.home/'config.json'; p.write_text('{"mcpServers": {}, "mcpServers": {}}')
        self.cli('configure','--harness','claude','--config',str(p),expected=1)
        p.write_text('{}'); self.cli('configure','--harness','claude','--config',str(p)); p.write_text('{"mcpServers": {}}')
        self.cli('remove',expected=1); self.assertTrue(T.load(self.state)); self.assertEqual('{"mcpServers": {}}',p.read_text())

    def test_protected_config_target_and_link_identity(self):
        self.install(); self.cli('configure','--harness','claude','--config',str(self.knowledge),expected=1)
        p=self.home/'cfg'; q=self.home/'other'; p.write_text('{}'); self.cli('configure','--harness','claude','--config',str(p)); q.write_bytes(p.read_bytes()); p.unlink(); p.symlink_to(q)
        self.cli('remove',expected=1); self.assertIn(T.NAME,q.read_text()); self.assert_preserved()

    def test_systemd_startup_owns_only_unit_and_never_stops_on_remove(self):
        with patch.object(T,'systemctl',side_effect=self.fake_systemd) as ctl:
            self.install('--systemd'); unit=T.unit_path(self.home); text=unit.read_text()
            self.assertIn('RemainAfterExit=yes',text); self.assertNotIn('ExecStop=',text); self.assertIn('daemon start',text)
            self.assertIn('WorkingDirectory=%h\n',text)
            self.cli('startup-disable'); self.cli('remove')
        self.assertFalse(unit.exists()); self.assertFalse(any('stop' in a.args for a in ctl.call_args_list)); self.assertEqual([],self.log()); self.assert_preserved()

    def test_systemd_failure_retains_ownership_and_refuses_foreign_unit(self):
        self.install(); unit=T.unit_path(self.home); unit.parent.mkdir(parents=True); unit.write_text('external')
        self.cli('startup-enable',expected=1); self.assertEqual('external',unit.read_text()); self.cli('remove'); self.assertEqual('external',unit.read_text())
        unit.unlink(); self.install()
        with patch.object(T,'systemctl',return_value=(1,'bus unavailable')):
            self.cli('startup-enable',expected=1)
        self.assertEqual(T.digest(unit.read_bytes()),T.load(self.state)['unit'])

    def test_active_owned_unit_removal_requires_explicit_shared_stop(self):
        with patch.object(T,'systemctl',side_effect=self.fake_systemd): self.install('--systemd')
        with patch.object(T,'systemctl',return_value=(0,'active')): self.cli('remove',expected=1)
        self.assertTrue(T.unit_path(self.home).exists()); self.assertEqual([],self.log())

    def test_transition_existing_unapproved_staging_preserves_native_data(self):
        self.stage_legacy(); self.repo.parent.chmod(0o775); self.binary.chmod(0o750)
        self.cli('install','--binary',str(self.binary),expected=1)
        with patch.object(T,'systemctl',side_effect=self.fake_systemd): result=self.cli('transition','--confirm')
        self.assertTrue(result['transitioned']); self.assertFalse((self.legacy/'manifest.json').exists())
        self.assertEqual([str(self.repo)],result['legacy_inventory']['roots']); self.assertTrue(Path(result['inventory_saved']).exists())
        self.assertTrue(all(not (self.home/'.config/systemd/user'/n).exists() for n in T.LEGACY_UNITS))
        self.install(); self.assert_preserved(); self.assertEqual([],self.log()); self.assertEqual(0o750,stat.S_IMODE(self.binary.stat().st_mode))

    def test_transition_refuses_active_units_lease_and_drift(self):
        self.stage_legacy(); p=self.legacy/'lease.json'; p.write_text('{}'); self.cli('transition','--confirm',expected=1); p.unlink()
        with patch.object(T,'systemctl',return_value=(0,'active')): self.cli('transition','--confirm',expected=1)
        (self.legacy/'cbm.py').write_text('modified'); self.cli('transition','--confirm',expected=1)
        self.assertTrue((self.legacy/'manifest.json').exists()); self.assert_preserved()

    def test_transition_external_legacy_staging_no_systemd_calls(self):
        self.stage_legacy('external')
        with patch.object(T,'systemctl',side_effect=AssertionError('unexpected systemd call')):
            self.cli('transition','--confirm')
        self.assertFalse((self.legacy/'manifest.json').exists()); self.assert_preserved()

    def test_configuration_transaction_rollback_and_conflict_preservation(self):
        self.install(); p=self.home/'config.json'; p.write_text('{}'); initial=T.read(T.manifest_path(self.state)); original=T.atomic
        def fail(path,before,after,mode=0o600):
            if path==T.manifest_path(self.state) and before==initial and after!=initial: raise OSError('fixture write failure')
            return original(path,before,after,mode)
        with patch.object(T,'atomic',side_effect=fail): self.cli('configure','--harness','claude','--config',str(p),expected=1)
        self.assertEqual(b'{}',p.read_bytes()); self.assertEqual(initial,T.read(T.manifest_path(self.state))); self.assertFalse((self.state/'journal.json').exists())
        journal=self.state/'journal.json'; journal.write_bytes(T.encode({'product':T.PRODUCT,'schema':1,'entries':[{'path':str(p),'before':T.b64(b'{}'),'after':T.b64(b'{"new":1}'),'old_mode':0o600,'new_mode':0o600}]}))
        p.write_text('unrelated edit'); self.cli('recover',expected=1); self.assertEqual('unrelated edit',p.read_text()); self.assertTrue(journal.exists())

    def test_old_hardened_mode_is_explicit_and_keeps_native_gate(self):
        with patch.object(C,'home_paths',return_value=(self.home,self.legacy)):
            self.cli('--hardened','apply','--mode','hardened','--binary',str(self.binary),'--root',str(self.repo))
            self.cli('--hardened','service-start',expected=1)
        self.assertFalse(self.state.exists()); self.assertTrue((self.legacy/'manifest.json').exists()); self.assertEqual([],self.log())

    def test_startup_with_start_uses_owned_systemd_unit_once(self):
        with patch.object(T,'systemctl',side_effect=self.fake_systemd) as ctl:
            result = self.install('--systemd','--start')
        calls = [c.args[1:] for c in ctl.call_args_list]
        self.assertIn(('start',T.UNIT),calls)
        self.assertLess(calls.index(('enable',T.UNIT)),calls.index(('start',T.UNIT)))
        self.assertEqual([['daemon','status']],self.log())
        self.assertEqual('systemd',result['startup']['start_result']['via'])
        self.assertIsNone(result['startup']['started'])

    def test_effective_unit_override_refused_before_enable_or_start(self):
        def fake(home,*args):
            if args[0]=='show': return 0,'FragmentPath=/tmp/foreign.service\nDropInPaths=/tmp/override.conf'
            return self.fake_systemd(home,*args)
        with patch.object(T,'systemctl',side_effect=fake) as ctl:
            self.cli('install','--binary',str(self.binary),'--systemd','--start',expected=1)
        self.assertFalse(any(c.args[1] in ('enable','start','stop') for c in ctl.call_args_list))
        self.assertEqual([],self.log()); self.assertTrue(T.load(self.state)['unit'])

    def test_explicit_unit_only_removal_reports_unknown_daemon_effect(self):
        with patch.object(T,'systemctl',side_effect=self.fake_systemd): self.install('--systemd')
        active = [True]
        def fake(home,*args):
            if args[0]=='is-active': return (0,'active') if active[0] else (3,'inactive')
            if args[0]=='stop': active[0]=False; return 0,''
            return self.fake_systemd(home,*args)
        with patch.object(T,'systemctl',side_effect=fake):
            result=self.cli('remove','--confirm-unit-stop')
        self.assertTrue(result['unit_stop_requested']); self.assertIsNone(result['daemon_stopped'])
        self.assertEqual([],self.log()); self.assertFalse(T.unit_path(self.home).exists()); self.assert_preserved()

    def test_xdg_locations_propagate_and_protect_native_config(self):
        cfg=self.home/'xdg-config'; cache=self.home/'xdg-cache'
        self.install('--xdg-config-home',str(cfg),'--xdg-cache-home',str(cache))
        e=self.cli('client-config')['claude']['mcpServers'][T.NAME]['env']
        self.assertEqual(str(cfg),e['XDG_CONFIG_HOME']); self.assertEqual(str(cache),e['XDG_CACHE_HOME'])
        self.assertIn('XDG_CACHE_HOME='+str(cache),T.unit_bytes(T.load(self.state),self.home).decode())
        with patch.dict(os.environ, {'XDG_CONFIG_HOME': str(self.home/'other-config')}):
            self.assertEqual(str(cfg),T.env_for(T.load(self.state))['XDG_CONFIG_HOME'])
            self.cli('verify','--cwd',str(self.repo))
        self.cli('configure','--harness','claude','--config',str(cfg/'codebase-memory-mcp/config.json'),expected=1)
        self.cli('configure','--harness','claude','--config',str(self.home/'.local/share/tokenmiser/knowledge/data.json'),expected=1)
        self.cli('configure','--harness','claude','--config',str(cfg/'client/config.json'))

    def test_legacy_inventory_import_preview_and_install(self):
        self.stage_legacy()
        with patch.object(T,'systemctl',side_effect=self.fake_systemd): self.cli('transition','--confirm')
        preview=self.cli('plan','--binary',str(self.binary),'--import-legacy-inventory')['plan']
        self.assertEqual([str(self.repo)],preview['roots']); self.assertIsNone(T.load(self.state))
        self.install('--import-legacy-inventory')
        m=T.load(self.state); self.assertEqual(preview['roots'],m['roots']); self.assertEqual(preview['collections'],m['collections'])
        self.assertEqual([],self.log()); self.assert_preserved()

    def test_status_pending_transaction_does_not_start_native_process(self):
        self.install(); (self.state/'journal.json').write_text('{}')
        self.assertTrue(self.cli('status')['pending_transaction']); self.assertEqual([],self.log())

    def test_native_error_payload_and_malformed_envelope_not_success(self):
        self.install(); (self.bindir/'tool-error').touch()
        self.assertIn('native tool reported failure',self.cli('verify','--cwd',str(self.repo),expected=1))
        (self.bindir/'tool-error').unlink(); (self.bindir/'malformed-result').touch()
        self.assertIn('malformed native tool result',self.cli('verify','--cwd',str(self.repo),expected=1))

    def test_index_timeout_bounds_and_forwarded_deadline(self):
        self.install()
        for value in ('0','86401','bad'):
            self.cli('index',str(self.repo),'--confirm-index','--timeout',value,expected=2)
        with patch.object(T,'active_query',return_value={}) as q:
            self.cli('index',str(self.repo),'--confirm-index','--timeout','3600')
        self.assertEqual(3600,q.call_args.kwargs['call_timeout'])

    def test_recovery_does_not_overwrite_operator_mode_change(self):
        self.install(); p=self.home/'config.json'; p.write_bytes(b'new'); p.chmod(0o644)
        journal=self.state/'journal.json'; journal.write_bytes(T.encode({'product':T.PRODUCT,'schema':1,'entries':[{'path':str(p),'before':T.b64(b'old'),'after':T.b64(b'new'),'old_mode':0o600,'new_mode':0o600}]}))
        self.assertIn('recovery mode conflict',self.cli('recover',expected=1)); self.assertEqual(b'new',p.read_bytes()); self.assertTrue(journal.exists())

    def test_public_hardened_apply_refuses_second_controller(self):
        self.install()
        with patch.object(C,'home_paths',return_value=(self.home,self.legacy)):
            self.assertIn('trusted CBM integration present',self.cli('--hardened','apply','--binary',str(self.binary),'--root',str(self.repo),expected=1))
        self.assertFalse((self.legacy/'manifest.json').exists()); self.assertEqual([],self.log())

    def test_native_start_fallback_works_with_unavailable_systemd_bus(self):
        with patch.object(T,'systemctl',return_value=(1,'bus unavailable')):
            self.cli('install','--binary',str(self.binary),'--systemd',expected=1)
            self.cli('start','--native')
        self.assertTrue((self.bindir/'native-state').exists()); self.assertEqual([['daemon','start'],['daemon','status']],self.log())

    def test_rc_manifest_repeat_install_preserves_old_environment(self):
        self.install(); m=T.load(self.state); m['env']={}; T.save(self.state,m)
        self.install(); self.assertEqual({},T.load(self.state)['env'])

    def test_subprocess_public_help_default_and_hardened(self):
        for args,expected in [(['--help'],'startup-enable'),(['--hardened','--help'],'approve')]:
            r=subprocess.run([sys.executable,'-B',str(BASE/'scripts/cbm.py'),*args],capture_output=True,text=True,timeout=5)
            self.assertEqual(0,r.returncode,r.stderr); self.assertIn(expected,r.stdout)


    def test_uninstalled_diagnostics_and_client_config_are_actionable(self):
        for action in ('doctor','status'):
            result = self.cli(action)
            self.assertFalse(result['installed'])
            self.assertFalse(result['legacy_present'])
            self.assertIn('plan --binary', result['next_action'])
            # "installed": false must not read as "no CBM": the pinned download of install.py is not recorded here.
            self.assertIn('install.py --install-cbm', result['covers'])
        self.assertIn('plan --binary', self.cli('client-config', expected=1))
        self.assertFalse(self.state.exists())
        # A leftover legacy unit alone must not lead to a misleading fresh-install recommendation.
        unit = self.home/'.config/systemd/user'/T.LEGACY_UNITS[0]
        unit.parent.mkdir(parents=True); unit.touch()
        result = self.cli('doctor')
        self.assertTrue(result['legacy_present'])
        self.assertIn('--hardened doctor', result['next_action'])
        self.assertIn('--hardened doctor', self.cli('client-config', expected=1))
        self.assertFalse(self.state.exists())
        self.assertEqual([], self.log())

    def test_result_only_retains_native_reply_and_omits_schema(self):
        self.install()
        for action, args in [('projects', []), ('verify', []),
                             ('index-status', [str(self.repo), '--name', 'existing']),
                             ('index', [str(self.repo), '--name', 'existing', '--async', '--confirm-index'])]:
            with self.subTest(action=action):
                options = ['--cwd', str(self.repo), *args]
                # Do not submit the same index twice even in the fixture: compare status/read replies only.
                if action != 'index':
                    full = self.cli(action, *options)
                    compact = self.cli(action, *options, '--result-only')
                    self.assertIn('tools', full)
                    del full['tools']
                    self.assertEqual(full, compact)
                else:
                    compact = self.cli(action, *options, '--result-only')
                    self.assertNotIn('tools', compact)
                    self.assertTrue(json.loads(compact['result']['content'][0]['text'])['arguments']['async'])
        self.assertIn('tools', self.cli('capabilities','--cwd',str(self.repo)))
        effect = (self.bindir/'index-effect').read_bytes()
        (self.bindir/'tool-error').touch()
        self.assertIn('native tool reported failure', self.cli('index-status', str(self.repo),'--cwd',str(self.repo),'--result-only',expected=1)['error'])
        self.assertEqual(effect, (self.bindir/'index-effect').read_bytes())

    def test_projects_offset_is_validated_against_native_schema(self):
        self.install()
        # Existing native fixture has no offset property: reject before tool call.
        result = self.cli('projects', '--cwd', str(self.repo), '--offset', '2', '--result-only', expected=1)
        self.assertIn('arguments do not match discovered tool schema', result)
        self.assertFalse((self.bindir/'index-effect').exists())
        self.binary.write_text(self.binary.read_text().replace("'list_projects': {}", "'list_projects': {'offset': {}}"))
        result = self.cli('projects', '--cwd', str(self.repo), '--offset', '2', '--result-only')
        self.assertEqual({'offset': 2}, json.loads(result['result']['content'][0]['text'])['arguments'])
        self.assertIn('offset must be between', self.cli('projects', '--offset', '-1', expected=2))

    def test_compact_failed_index_retains_native_reply_and_nonzero_exit(self):
        self.install(); (self.bindir/'failed-index').touch()
        result = self.cli('index-status', str(self.repo), '--cwd', str(self.repo), '--result-only', expected=1)
        self.assertEqual('failed', result['result']['structuredContent']['state'])
        self.assertNotIn('tools', result)
        self.assertIn('native tool reported failure', result['error'])
        self.assertFalse((self.bindir/'index-effect').exists())

if __name__ == '__main__': unittest.main()
