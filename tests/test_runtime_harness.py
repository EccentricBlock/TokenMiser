"""Synthetic process integration, schema-4 ownership and security regressions."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

import no_taskmaster  # noqa: F401
import test_install as install_helpers
from test_install import BASE, I
from test_upgrade_v157 import U

sys.path.insert(0,str(BASE/'evals/harness'))
from process import capture
from security import environment, sanitise
from task_fixture import respond


class ReleaseIdentityTests(unittest.TestCase):
    setUp=install_helpers.InstallerTests.setUp
    run_cli=install_helpers.InstallerTests.run_cli
    snapshot=install_helpers.InstallerTests.snapshot

    def test_rc6_exact_rollback_and_old_installer_refusal(self):
        for embedded in (False,True):
            with self.subTest(embedded=embedded):
                with U.renderer(BASE,'1.5.8-RC6') as old:
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(0,old.main(['install','--target',str(self.root),'--update-agents-md' if embedded else '--claude-rule']))
                    before=self.snapshot(); backup=Path(self.temp.name)/f'backup-{embedded}'
                    self.run_cli('upgrade','--backup-dir',str(backup)); self.run_cli('check')
                    manifest=json.loads((self.root/I.STATE).read_text())
                    self.assertEqual(4,manifest['schema']); self.assertEqual(I.RELEASE,manifest['release_id']); self.assertEqual(embedded,manifest['agents_md'] is not None)
                    changed=self.snapshot()
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        for action in ('install','check','uninstall'):
                            self.assertEqual(2,old.main([action,'--target',str(self.root)]))
                    self.assertEqual(changed,self.snapshot()); self.run_cli('rollback','--backup-dir',str(backup)); self.assertEqual(before,self.snapshot())
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(0,old.main(['uninstall','--target',str(self.root)]))

    def test_schema_four_rejects_wrong_identity_and_missing_presence(self):
        self.run_cli('install'); path=self.root/I.STATE; original=json.loads(path.read_text())
        for changed in ({**original,'release_id':'1.5.7-RC1'}, {**original,'unexpected':True}, {k:v for k,v in original.items() if k!='agents_md'}):
            path.write_text(json.dumps(changed)); before=self.snapshot()
            for action in ('install','check','uninstall'):
                self.run_cli(action,expected=2); self.assertEqual(before,self.snapshot())


class AuthAndProcessTests(unittest.TestCase):
    def opts(self,**changes):
        return SimpleNamespace(**{**dict(auth_mode='oauth',auth_token_env='TEST_SECRET',auth_target_env=None,base_url_env='TEST_ENDPOINT',allow_loopback_http=False,use_default_endpoint=False,tool_search='auto'),**changes})

    def test_explicit_auth_modes_and_child_filter(self):
        source={'TEST_SECRET':'synthetic-token-984276','TEST_ENDPOINT':'https://example.invalid/api','PATH':'/usr/bin','AWS_SECRET_ACCESS_KEY':'not-admitted','ANTHROPIC_API_KEY':'old','SSH_AUTH_SOCK':'forbidden'}
        for mode,target in [('oauth','CLAUDE_CODE_OAUTH_TOKEN'),('api-key','ANTHROPIC_API_KEY'),('auth-token','ANTHROPIC_AUTH_TOKEN')]:
            env,secrets,fp=environment(self.opts(auth_mode=mode),source,Path('/disposable'))
            self.assertEqual(source['TEST_SECRET'],env[target]); self.assertEqual(source['TEST_ENDPOINT'],env['ANTHROPIC_BASE_URL'])
            self.assertFalse({'TEST_SECRET','TEST_ENDPOINT','AWS_SECRET_ACCESS_KEY','SSH_AUTH_SOCK'} & set(env)); self.assertEqual(64,len(fp))
        self.assertEqual('old',source['ANTHROPIC_API_KEY'])
        for options in (self.opts(auth_mode='inherited'),self.opts(auth_target_env='PATH'),self.opts(auth_token_env='PATH'),self.opts(auth_token_env='missing'),self.opts(auth_token_env='TEST_ENDPOINT')):
            with self.assertRaises(ValueError): environment(options,source,Path('/disposable'))
        for url in ('http://example.invalid','https://alice:password@example.invalid','https://example.invalid/?secret=x','https://example.invalid:99999','https://example.invalid/#frag','file:///tmp/a'):
            with self.assertRaises(ValueError): environment(self.opts(),dict(source,TEST_ENDPOINT=url),Path('/disposable'))

    def test_sanitise_and_process_limits(self):
        import base64
        token='test-"-λ-credential'
        text=json.dumps({'raw':token,'encoded':base64.b64encode(token.encode()).decode()}).encode()
        self.assertNotIn(token.encode(),sanitise(text,[token])); self.assertNotIn(base64.b64encode(token.encode()),sanitise(text,[token]))
        with self.assertRaises(UnicodeError): sanitise(b'\xff',[token])
        with tempfile.TemporaryDirectory() as d:
            state,rc,out,err,_=capture([sys.executable,'-c','import sys; print(sys.stdin.read()); print("err", file=sys.stderr)'],d,{},b'hello',2,4096)
            self.assertEqual(('completed',0),(state,rc)); self.assertIn(b'hello',out); self.assertIn(b'err',err)
            self.assertEqual('timeout',capture([sys.executable,'-c','import time; time.sleep(20)'],d,{},b'',0.1,4096)[0])
            self.assertEqual('output-limit',capture([sys.executable,'-c','print("X"*10000)'],d,{},b'',2,1024)[0])

    def test_mock_task_protocol(self):
        r=respond({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'get_issue','arguments':{'id':'fixture-issue-021'}}})
        self.assertEqual('fixture-issue-021',json.loads(r['result']['content'][0]['text'])['id'])
        self.assertTrue(respond({'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':'get_issue','arguments':{'id':'wrong'}}})['result']['isError'])
        self.assertIn('error',respond({'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'delete'}}))


class EndToEndTests(unittest.TestCase):
    def test_fake_cli_pipeline_and_secret_sentinel(self):
        with tempfile.TemporaryDirectory() as d:
            top=Path(d); cli=top/'fake-claude'; output=top/'output'
            sentinel='sentinel-never-persist-789134'
            cli.write_text('#!'+sys.executable+'\n'+'''import json,os,sys
if '--version' in sys.argv: print('2.1.332'); sys.exit(0)
if '--help' in sys.argv: print('-p --output-format --verbose --permission-mode --strict-mcp-config --mcp-config --setting-sources --max-turns --max-budget-usd --allowedTools --agent --tools'); sys.exit(0)
assert 'TEST_TOKEN' not in os.environ and 'AWS_SECRET_ACCESS_KEY' not in os.environ
assert os.environ['CLAUDE_CODE_OAUTH_TOKEN']
assert os.environ['ANTHROPIC_BASE_URL']=='https://example.invalid'
assert '--dangerously-skip-permissions' not in sys.argv
assert '--strict-mcp-config' in sys.argv
assert 'policy.py' in os.listdir('.')
assert os.environ['CLAUDE_CODE_OAUTH_TOKEN'] not in sys.stdin.read()
sys.stderr.write(os.environ['CLAUDE_CODE_OAUTH_TOKEN'][:10]); sys.stderr.flush(); sys.stderr.write(os.environ['CLAUDE_CODE_OAUTH_TOKEN'][10:])
print(json.dumps(dict(type='result',uuid='result-1',session_id='session-1',subtype='success',is_error=False,total_cost_usd=0.01,result=json.dumps({'path':'policy.py','line':2,'code':'    return request.get("role") == "operator"'}))))
'''); cli.chmod(0o700)
            env=dict(os.environ,TEST_TOKEN=sentinel,TEST_URL='https://example.invalid',AWS_SECRET_ACCESS_KEY='synthetic-unrelated')
            common=['--output-dir',str(output)]
            auth=['--claude-bin',str(cli),'--base-url-env','TEST_URL','--auth-mode','oauth','--auth-token-env','TEST_TOKEN','--confirm-isolation','--isolation-mode','attested']
            def call(*args):
                return subprocess.run([sys.executable,'-B',str(BASE/'evals/run.py'),*args,*common],env=env,capture_output=True,text=True,timeout=30)
            self.assertEqual(0,call('list').returncode)
            self.assertEqual(0,call('plan','--case','investigation.control',*auth).returncode)
            self.assertFalse(output.exists())
            self.assertEqual(0,call('doctor',*auth).returncode)
            p=call('run','--case','investigation.control',*auth); self.assertEqual(1,p.returncode,p.stderr)
            run=json.loads(p.stdout)['run_id']; p=call('report',run,'--format','json'); self.assertEqual(0,p.returncode,p.stderr)
            data=json.loads(p.stdout); self.assertEqual('unverified',data['attempts'][0]['verdict']); self.assertEqual('completed',data['attempts'][0]['status']); self.assertEqual('0.01',data['attempts'][0]['cost_usd'])
            self.assertEqual(0,call('compare',run,run).returncode); self.assertEqual(0,call('clean',run,'--dry-run').returncode)
            self.assertEqual(1,call('resume',run,*auth).returncode)
            for f in output.rglob('*'):
                if f.is_file(): self.assertNotIn(sentinel.encode(),f.read_bytes(),str(f)); self.assertFalse(f.stat().st_mode & 0o077)
            self.assertEqual(2,call('report','../escape').returncode)

if __name__=='__main__': unittest.main()

class SearchAdapterTests(unittest.TestCase):
    def test_bounded_search_path_and_pagination(self):
        sys.path.insert(0,str(BASE/'scripts'))
        from search_mcp import Search
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'a.txt').write_text('hello\nHELLO\nhello\n'); (root/'.env').write_text('secret\n'); (root/'alias').symlink_to('/etc/passwd'); (root/'pipe').touch(); (root/'pipe').unlink(); os.mkfifo(root/'pipe')
            s=Search({'fixture':d})
            args={'root_id':'fixture','query':'hello','case_sensitive':False,'limit':1}
            first=s.execute('search_text',args); self.assertEqual(1,first['entries'][0]['line']); self.assertTrue(first['partial']); self.assertIsNotNone(first['next_cursor'])
            second=s.execute('search_text',{**args,'cursor':first['next_cursor']}); self.assertEqual(2,second['entries'][0]['line'])
            (root/'a.txt').write_text('changed\n')
            with self.assertRaises(ValueError): s.execute('search_text',{**args,'cursor':first['next_cursor']})
            for path in ('../etc/passwd','/etc/passwd','.env','alias','pipe'):
                with self.assertRaises((ValueError,OSError)): s.execute('read_excerpt',{'root_id':'fixture','path':path})
            self.assertEqual('changed',s.execute('read_excerpt',{'root_id':'fixture','path':'a.txt'})['entries'][0]['text'])
            with self.assertRaises(ValueError): s.execute('search_text',{'root_id':'fixture','query':'','limit':1})

class LauncherTests(unittest.TestCase):
    def test_explicit_tool_flags(self):
        sys.path.insert(0,str(BASE/'scripts'))
        from claude_launch import build_args
        self.assertEqual(['/cli','--allowedTools','Glob,Grep','--model','test'],build_args('/cli',['--model','test'],True))
        for flag in ('--allowedTools=Read','--tools','--dangerously-skip-permissions'):
            with self.assertRaises(ValueError): build_args('/cli',[flag],True)
