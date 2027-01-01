"""`install.py --install-cbm` against local fixtures only: a temporary HOME and target and a fake release archive.

The command-line tests run a copy of the sources whose cbm_setup.py is pinned to the fixture archive and reads it
from a local file, so no test reaches the network, the real HOME or a real CBM.
"""
import hashlib
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

import no_taskmaster  # noqa: F401
import upgrade_fixtures as F

BASE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('cbm_setup_under_test', BASE / 'scripts/cbm_setup.py')
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)

NAME = 'codebase-memory-mcp'
# The fixture executable records how it was called; FIXTURE_CBM_EXIT makes it fail.
BINARY = (b'#!/bin/sh\n'
          b'printf "%s|%s|%s|%s\\n" "$*" "$PWD" "${CBM_CACHE_DIR-}" "${CBM_RUNTIME_DIR-}" >> "$HOME/cbm-calls"\n'
          b'env > "$HOME/cbm-env"\n'
          b'exit "${FIXTURE_CBM_EXIT:-0}"\n')
ENTRY = {'type': 'stdio', 'command': '${HOME}/.local/bin/' + NAME, 'args': ['--ui=false'],
         'env': {'CBM_CACHE_DIR': '.codebase-memory', 'CBM_RUNTIME_DIR': '.codebase-memory/run'}}
DIRECTORIES = dict(ENTRY['env'])


def archive(members=((NAME, BINARY), ('LICENSE', b'MIT\n'), ('install.sh', b'exit 9\n')), links=()):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w:gz') as tar:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755
            tar.addfile(info, io.BytesIO(data))
        for name, target in links:
            info = tarfile.TarInfo(name)
            info.type, info.linkname = tarfile.SYMTYPE, target
            tar.addfile(info)
    return out.getvalue()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pins(data, binary=BINARY):
    return {arch: (sha(data), len(data), sha(binary)) for arch in ('amd64', 'arm64')}


class Temp(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir='/tmp')    # short: CBM limits the length of a project path
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.home = self.temp / 'home'
        self.home.mkdir(mode=0o700)
        self.dest = self.home / '.local/bin' / NAME


class DownloadTests(Temp):
    DATA = b'x' * 5000

    def fetch(self, served, size=None, digest=None):
        target = self.temp / 'out'
        target.unlink(missing_ok=True)
        with patch.object(M, 'open_url', lambda url: io.BytesIO(served)):
            M.download('https://example.invalid/a', target, len(self.DATA) if size is None else size,
                       digest or sha(self.DATA))
        return target

    def test_exact_content_is_saved(self):
        self.assertEqual(self.DATA, self.fetch(self.DATA).read_bytes())

    def test_digest_mismatch_truncation_and_excess_are_refused(self):
        for served, message in ((b'y' * 5000, 'SHA-256'), (self.DATA[:-1], 'truncated'), (self.DATA + b'x', 'larger')):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.fetch(served)

    def test_an_oversized_body_is_not_read_to_the_end(self):
        stream = io.BytesIO(b'x' * (1 << 20))
        with patch.object(M, 'open_url', lambda url: stream), self.assertRaisesRegex(ValueError, 'larger'):
            M.download('https://example.invalid/a', self.temp / 'out', 10, sha(b'x'))
        self.assertTrue(stream.closed)
        self.assertLessEqual((self.temp / 'out').stat().st_size, 10)

    def test_overall_deadline(self):
        with patch.object(M, 'DEADLINE', -1), self.assertRaisesRegex(ValueError, 'took longer'):
            self.fetch(self.DATA)

    def test_offline_and_broken_transfers_say_so(self):
        for error in (urllib.error.URLError('Name or service not known'), TimeoutError('timed out'),
                      http.client.IncompleteRead(b'')):
            opener = unittest.mock.Mock()
            opener.open.side_effect = error
            with self.subTest(error=error), patch.object(urllib.request, 'build_opener', return_value=opener):
                with self.assertRaisesRegex(ValueError, 'download failed .is this host offline'):
                    M.download('https://example.invalid/a', self.temp / 'out', 1, sha(b'x'))
                self.assertEqual(M.SOCKET_TIMEOUT, opener.open.call_args.kwargs['timeout'])

    def test_only_https_is_opened_or_followed(self):
        for url in ('http://example.invalid/a', 'file:///etc/passwd', 'ftp://example.invalid/a'):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, 'not an HTTPS'):
                M.open_url(url)
        handler, request = M.HttpsOnly(), urllib.request.Request('https://example.invalid/a')
        for url in ('http://example.invalid/b', 'ftp://example.invalid/b'):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, 'away from HTTPS'):
                handler.redirect_request(request, None, 302, 'Found', {}, url)
        followed = handler.redirect_request(request, None, 302, 'Found', {}, 'https://cdn.example.invalid/b')
        self.assertEqual('https://cdn.example.invalid/b', followed.full_url)

    def test_pins_are_complete(self):
        self.assertEqual({'amd64', 'arm64'}, set(M.PINS))
        self.assertEqual(set(M.PINS), set(M.MACHINES.values()))
        for archive_sha, size, binary_sha in M.PINS.values():
            self.assertRegex(archive_sha, r'\A[a-f0-9]{64}\Z')
            self.assertRegex(binary_sha, r'\A[a-f0-9]{64}\Z')
            self.assertGreater(size, 10 ** 7)
        self.assertRegex(M.URL.format(arch='amd64'), rf'\Ahttps://github\.com/DeusData/.*/v{M.VERSION}/.*-portable\.tar\.gz\Z')

    def test_unsupported_hosts(self):
        with patch.object(M.platform, 'machine', return_value='riscv64'), self.assertRaisesRegex(ValueError, 'riscv64'):
            M.architecture()
        with patch.object(M.sys, 'platform', 'darwin'), self.assertRaisesRegex(ValueError, 'Linux'):
            M.architecture()
        for machine, expected in (('x86_64', 'amd64'), ('aarch64', 'arm64')):
            with patch.object(M.platform, 'machine', return_value=machine):
                self.assertEqual(expected, M.architecture())


class BinaryTests(Temp):
    def install(self, data, binary=BINARY):
        def serve(url):
            return io.BytesIO(data)
        with patch.object(M, 'PINS', pins(data, binary)), patch.object(M, 'open_url', serve):
            M.install_binary('amd64', self.dest)

    def left(self):
        return sorted(p.name for p in self.dest.parent.iterdir())

    def test_only_the_executable_is_installed_with_mode_0755(self):
        self.install(archive())
        self.assertEqual([NAME], self.left())
        self.assertEqual(BINARY, self.dest.read_bytes())
        self.assertEqual((0o755, 1), (stat.S_IMODE(self.dest.stat().st_mode), self.dest.stat().st_nlink))

    def test_a_group_writable_umask_does_not_block_the_install(self):
        previous = os.umask(0o002)
        try:
            self.install(archive())
        finally:
            os.umask(previous)
        self.assertEqual(0o755, stat.S_IMODE(self.dest.stat().st_mode))

    def test_bad_archive_members_install_nothing(self):
        for label, data in (
                ('link', archive(members=(), links=((NAME, '/bin/sh'),))),
                ('extra link', archive(links=(('other', '/etc/passwd'),))),
                ('traversal', archive(members=((NAME, BINARY), ('../escape', b'x')))),
                ('absolute', archive(members=((NAME, BINARY), ('/abs', b'x')))),
                ('two executables', archive(members=((NAME, BINARY), ('sub/' + NAME, BINARY)))),
                ('no executable', archive(members=(('LICENSE', b'x'),))),
                ('not an archive', b'<html>rate limited</html>')):
            with self.subTest(label), self.assertRaises((ValueError, tarfile.TarError, OSError)):
                self.install(data)
            self.assertEqual([], self.left())

    def test_a_terminating_signal_during_a_download_leaves_nothing_behind(self):
        scratch = self.temp / 'tmp'
        scratch.mkdir(mode=0o700)
        child = '''
import importlib.util, signal, sys
spec = importlib.util.spec_from_file_location('cbm', sys.argv[1])
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

class Response:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read1(self, size):
        signal.raise_signal(int(sys.argv[2]))
        return b''

M.open_url = lambda url: Response()
M.install_binary('amd64', M.destination())
'''
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT):
            with self.subTest(signal=sig.name):
                done = subprocess.run([sys.executable, '-B', '-c', child, str(BASE / 'scripts/cbm_setup.py'), str(int(sig))],
                                      env={'HOME': str(self.home), 'TMPDIR': str(scratch), 'PATH': '/usr/bin:/bin'},
                                      capture_output=True, text=True, timeout=60,
                                      preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (0, 0)))
                self.assertEqual(-sig, done.returncode, done.stderr)    # still dies of the signal
                self.assertEqual([], list(scratch.iterdir()))
                self.assertEqual([], self.left())

    def test_an_executable_other_than_the_pinned_one_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'differs from the pinned'):
            self.install(archive(), binary=b'something else')
        self.assertEqual([], self.left())

    def test_created_parent_directories_are_not_group_writable(self):
        for mask, mode in ((0o002, 0o755), (0o077, 0o700)):
            with self.subTest(mask=oct(mask)):
                shutil.rmtree(self.home / '.local', ignore_errors=True)
                previous = os.umask(mask)
                try:
                    self.install(archive())
                    self.assertEqual(mask, os.umask(mask))    # the process umask is put back
                finally:
                    os.umask(previous)
                for directory in (self.home / '.local', self.dest.parent):
                    self.assertEqual(mode, stat.S_IMODE(directory.stat().st_mode), directory)

    def test_a_root_owned_sticky_directory_is_accepted_and_one_that_cannot_be_written_is_not(self):
        # CBM 0.13.0 starts with /var/tmp (root, 1777) as its runtime directory, and not with /usr. Only stat calls.
        def problems(value):
            return M.start_problems(self.temp, {'env': {'CBM_RUNTIME_DIR': value}}, False)
        self.assertEqual([], problems('/var/tmp'))
        if os.getuid():
            self.assertIn('not a directory of yours', ' '.join(problems('/usr')))

    def test_a_setting_command_that_hangs_is_reported(self):
        api = unittest.mock.Mock(display=str)
        entry = {'command': NAME, 'args': []}
        with patch.object(M.subprocess, 'run', side_effect=subprocess.TimeoutExpired(NAME, M.COMMAND_TIMEOUT)) as run, \
                patch('sys.stdout', new_callable=io.StringIO) as output:
            self.assertFalse(M.web_ui(api, self.temp, NAME, entry, self.dest, sha(BINARY), False, []))
        self.assertEqual(M.COMMAND_TIMEOUT, run.call_args.kwargs['timeout'])
        self.assertIn('did not finish within 60 seconds', output.getvalue())

    def test_publish_never_replaces(self):
        source = self.temp / 'source'
        source.write_bytes(BINARY)
        self.dest.parent.mkdir(parents=True)
        self.dest.write_bytes(b'mine')
        with self.assertRaisesRegex(ValueError, 'not overwritten'):
            M.publish(source, self.dest, sha(BINARY))
        self.assertEqual(b'mine', self.dest.read_bytes())
        self.dest.write_bytes(BINARY)
        M.publish(source, self.dest, sha(BINARY))
        self.assertEqual([NAME], self.left())

    def test_world_writable_directory_is_refused_before_any_request(self):
        self.dest.parent.mkdir(parents=True)
        self.dest.parent.chmod(0o777)
        with patch.object(M, 'open_url', side_effect=AssertionError('no request expected')):
            with self.assertRaisesRegex(ValueError, 'world-writable'):
                M.install_binary('amd64', self.dest)


# Appended to the copied cbm_setup.py: pins for the fixture archive, and a "network" that is one local file.
OVERRIDES = '''
PINS = {arch: (%r, %d, %r) for arch in ('amd64', 'arm64')}
platform.machine = lambda: os.environ.get('FIXTURE_MACHINE', 'x86_64')


def open_url(url):
    with open(Path.home() / 'requests', 'a') as log:
        log.write(url + chr(10))
    return open(os.environ['FIXTURE_ARCHIVE'], 'rb')
'''


class CommandTests(Temp):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.source = Path(temp.name).resolve()
        for part in ('scripts', 'templates', 'skills/tokenmiser-knowledge', 'skills/tokenmiser-tasks'):
            shutil.copytree(BASE / part, cls.source / part, ignore=shutil.ignore_patterns('__pycache__'))
        data = archive()
        cls.fixture = cls.source / 'release.tar.gz'
        cls.fixture.write_bytes(data)
        with open(cls.source / 'scripts/cbm_setup.py', 'a') as stream:
            stream.write(OVERRIDES % (sha(data), len(data), sha(BINARY)))

    def setUp(self):
        super().setUp()
        self.target = self.temp / 'harness'
        self.target.mkdir()
        self.mcp = self.target / '.mcp.json'

    def cli(self, *args, expected=0, **env):
        env = {'HOME': str(self.home), 'PATH': '/usr/bin:/bin', 'TOKENMISER_NO_TASKMASTER': '1', 'TOKENMISER_NO_GIT_WORKFLOW': '1',
               'FIXTURE_ARCHIVE': str(self.fixture), **env}
        done = subprocess.run([sys.executable, '-B', str(self.source / 'scripts/install.py'), *args,
                               '--target', str(self.target)], env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(expected, done.returncode, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def requests(self):
        log = self.home / 'requests'
        return log.read_text().splitlines() if log.exists() else []

    def servers(self):
        return json.loads(self.mcp.read_bytes())['mcpServers']

    def installed(self):
        return (self.target / '.claude/tokenmiser-install.json').is_file()

    def calls(self):
        log = self.home / 'cbm-calls'
        return [line.split('|') for line in log.read_text().splitlines()] if log.exists() else []

    def cbm_files(self):
        return sorted(p.relative_to(self.target).as_posix() for p in (self.target / '.codebase-memory').rglob('*'))

    def git(self, *args, cwd=None):
        env = {'HOME': str(self.home), 'PATH': '/usr/bin:/bin', 'GIT_CONFIG_NOSYSTEM': '1'}
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args],
                              cwd=cwd or self.target, env=env, capture_output=True, text=True, check=True,
                              timeout=60).stdout

    def test_install_then_repeat_then_uninstall(self):
        output = self.cli('install', '--install-cbm')
        self.assertEqual(BINARY, self.dest.read_bytes())
        self.assertEqual({NAME: ENTRY}, self.servers())
        self.assertNotIn(str(self.home), self.mcp.read_text())
        self.assertEqual(1, len(self.requests()))
        self.assertIn('not on PATH', output)
        before = (self.mcp.read_bytes(), self.dest.stat().st_ino, self.dest.stat().st_mtime_ns)
        self.assertIn('already the pinned', self.cli('install', '--install-cbm'))
        self.cli('check', '--install-cbm')
        self.assertEqual(before, (self.mcp.read_bytes(), self.dest.stat().st_ino, self.dest.stat().st_mtime_ns))
        self.cli('uninstall')
        self.assertFalse(self.installed())
        self.assertEqual(before, (self.mcp.read_bytes(), self.dest.stat().st_ino, self.dest.stat().st_mtime_ns))
        self.assertEqual(1, len(self.requests()))

    def test_the_same_command_upgrades_a_1_6_rc1_installation_and_then_installs_cbm(self):
        release = F.release_source(self, '2715e89', self.temp / 'rc1')
        env = {'HOME': str(self.home), 'PATH': '/usr/bin:/bin', 'TOKENMISER_NO_TASKMASTER': '1', 'TOKENMISER_NO_GIT_WORKFLOW': '1'}
        done = subprocess.run([sys.executable, '-B', str(release / 'scripts/install.py'), 'install', '--target', str(self.target)],
                              env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        state = self.target / '.claude/tokenmiser-install.json'
        old = json.loads(state.read_bytes())
        self.assertEqual('1.6-RC1', old['version'])
        before = {p.relative_to(self.target).as_posix(): p.read_bytes() for p in self.target.rglob('*') if p.is_file()}
        preview = self.cli('install', '--install-cbm', '--dry-run')
        for text in ('Upgrade: 1.6-RC1 -> ', 'no backup is made', 'would download', 'Dry run: no files changed.'):
            self.assertIn(text, preview)
        self.assertEqual(before, {p.relative_to(self.target).as_posix(): p.read_bytes() for p in self.target.rglob('*') if p.is_file()})
        self.assertEqual([], list(self.home.iterdir()))
        output = self.cli('install', '--install-cbm')
        self.assertIn('no backup is made', output)
        new = json.loads(state.read_bytes())
        self.assertNotEqual(old['version'], new['version'])
        self.assertEqual(old['config'], new['config'])
        self.assertEqual(old['roles'], new['roles'])
        self.assertEqual(BINARY, self.dest.read_bytes())
        self.assertEqual({NAME: ENTRY}, self.servers())
        self.cli('check', '--install-cbm')

    def test_local_bin_written_differently_in_path_is_still_on_path(self):
        out = self.cli('install', '--install-cbm', PATH=f'{self.home}//.local/bin/:/usr/bin:/bin')
        self.assertNotIn('is not on PATH', out)
        self.assertIn('is not on PATH', self.cli('install', '--install-cbm'))

    def test_without_the_flag_nothing_of_cbm_is_touched(self):
        self.cli('install')
        self.cli('check')
        self.assertFalse(self.mcp.exists())
        self.assertEqual([], list(self.home.iterdir()))

    def test_dry_run_and_check_neither_download_nor_write(self):
        output = self.cli('install', '--install-cbm', '--dry-run')
        for text in ('would download https://github.com/', 'would add', 'would create .codebase-memory/run/.gitkeep',
                     'would turn the web UI off', 'Dry run: no files changed.'):
            self.assertIn(text, output)
        self.assertNotIn('WARNING: the CBM_RUNTIME_DIR', output)
        self.assertEqual([], list(self.target.iterdir()))
        self.cli('install')
        self.assertIn('is not installed', self.cli('check', '--install-cbm', expected=1))
        self.assertEqual([], list(self.home.iterdir()))
        self.assertFalse(self.mcp.exists())
        self.assertFalse((self.target / '.codebase-memory').exists())

    def test_a_new_entry_gets_its_directories_and_the_web_ui_is_turned_off(self):
        output = self.cli('install', '--install-cbm')
        self.assertEqual({NAME: ENTRY}, self.servers())
        self.assertEqual(['.codebase-memory/.gitignore', '.codebase-memory/run', '.codebase-memory/run/.gitkeep'],
                         self.cbm_files())
        self.assertEqual([['config set ui_enabled false', str(self.target), *DIRECTORIES.values()]], self.calls())
        self.assertIn('change "--ui=false" to "--ui=true"', output)

    def test_the_summary_counts_and_names_what_the_cbm_step_wrote(self):
        self.cli('install')
        output = self.cli('install', '--install-cbm')
        # .mcp.json, .codebase-memory/.gitignore and run/.gitkeep
        self.assertIn(f'install: 3 file(s) changed. Outside the target, --install-cbm wrote {self.dest}. ', output)
        self.assertNotIn('Global files untouched', output)
        self.assertLess(output.index('CBM: '), output.index('file(s) changed'))
        self.assertIn('install: 0 file(s) changed. Global files untouched.', self.cli('install', '--install-cbm'))

    def test_the_directories_keep_the_cache_out_of_git_and_reach_a_fresh_clone(self):
        self.git('init', '-q')
        self.cli('install', '--install-cbm')
        cache = self.target / '.codebase-memory'
        for name in ('_config.db', 'project.db', 'logs/daemon.log', 'run/cbm-daemon-1/x.lock'):
            (cache / name).parent.mkdir(parents=True, exist_ok=True)
            (cache / name).write_bytes(b'x')
        self.git('add', '-A')
        self.assertEqual(['.codebase-memory/.gitignore', '.codebase-memory/run/.gitkeep'],
                         self.git('ls-files', '.codebase-memory').split())
        self.git('commit', '-qm', 'x')
        clone = self.temp / 'clone'
        self.git('clone', '-q', str(self.target), str(clone), cwd=self.temp)
        self.assertTrue((clone / '.codebase-memory/run').is_dir())

    def test_existing_files_of_the_cache_directory_are_not_replaced(self):
        (self.target / '.codebase-memory/run').mkdir(parents=True)
        ignore, keep = self.target / '.codebase-memory/.gitignore', self.target / '.codebase-memory/run/.gitkeep'
        ignore.write_bytes(b'mine\n')
        keep.write_bytes(b'also mine')
        self.assertIn('already exists and was left as it is', self.cli('install', '--install-cbm'))
        self.assertEqual((b'mine\n', b'also mine'), (ignore.read_bytes(), keep.read_bytes()))

    def test_a_linked_cache_directory_is_refused_before_the_download(self):
        elsewhere = self.temp / 'elsewhere'
        elsewhere.mkdir()
        (self.target / '.codebase-memory').symlink_to(elsewhere)
        self.assertIn('Unsafe directory', self.cli('install', '--install-cbm', expected=1))
        self.assertEqual([], list(elsewhere.iterdir()))
        self.assertEqual([], self.requests())
        self.assertFalse(self.mcp.exists())

    def test_a_failed_ui_setting_leaves_the_step_incomplete(self):
        output = self.cli('install', '--install-cbm', expected=1, FIXTURE_CBM_EXIT='3')
        self.assertIn('could not turn the web UI off', output)
        self.assertIn('exited 3', output)
        self.assertIn('CBM step is incomplete', output)
        self.assertEqual({NAME: ENTRY}, self.servers())

    def test_the_longest_project_path_that_cbm_can_start_in(self):
        # <project>/.codebase-memory/run/cbm-daemon-<uid> may take 81 bytes: CBM 0.13.0 fails at 82.
        longest = 81 - len(f'/.codebase-memory/run/cbm-daemon-{os.getuid()}')
        for length, expected in ((longest, 0), (longest + 1, 1)):
            with self.subTest(length=length):
                self.target = self.temp / ('p' * (length - len(str(self.temp)) - 1))
                self.assertEqual(length, len(str(self.target)))
                self.target.mkdir()
                self.mcp = self.target / '.mcp.json'
                (self.home / 'cbm-calls').unlink(missing_ok=True)
                output = self.cli('install', '--install-cbm', expected=expected)
                self.assertEqual(bool(expected), 'too long for its Unix socket' in output)
                self.assertEqual(expected, len(self.calls()) ^ 1)
                self.cli('check', '--install-cbm', expected=expected)

    def test_other_actions_refuse_the_flag(self):
        for args in (('uninstall',), ('list',), ('upgrade',), ('add', '--agents', 'reviewer')):
            with self.subTest(args=args):
                self.assertIn('only with the install or check', self.cli(*args, '--install-cbm', expected=2))
        self.assertEqual([], self.requests())

    def test_unsupported_architecture_stops_before_any_write(self):
        output = self.cli('install', '--install-cbm', expected=2, FIXTURE_MACHINE='riscv64')
        self.assertIn('riscv64', output)
        self.assertEqual([], list(self.target.iterdir()))
        self.assertEqual([], list(self.home.iterdir()))

    def test_offline_failure_leaves_tokenmiser_installed_and_cbm_absent(self):
        output = self.cli('install', '--install-cbm', expected=1, FIXTURE_ARCHIVE=str(self.temp / 'unreachable'))
        self.assertIn('download failed (is this host offline?)', output)
        self.assertIn('CBM step is incomplete', output)
        self.assertTrue(self.installed())
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.mcp.exists())

    def test_a_different_binary_or_a_link_is_never_overwritten(self):
        self.dest.parent.mkdir(parents=True)
        self.dest.write_bytes(b'an older build')
        self.assertIn('not overwritten', self.cli('install', '--install-cbm', expected=1))
        self.assertEqual(b'an older build', self.dest.read_bytes())
        self.dest.unlink()
        real = self.temp / 'real'
        real.write_bytes(BINARY)
        self.dest.symlink_to(real)
        self.assertIn('not overwritten', self.cli('install', '--install-cbm', expected=1))
        self.assertTrue(self.dest.is_symlink())
        self.assertEqual([], self.requests())
        self.assertFalse(self.mcp.exists())

    def test_entry_is_added_beside_existing_content(self):
        original = {'note': 'kept é', 'mcpServers': {'linear': {'type': 'http', 'url': 'https://example.invalid'}},
                    'after': [1, None, 12345678901234567890]}
        self.mcp.write_bytes(json.dumps(original, indent=4, ensure_ascii=False).encode())
        self.mcp.chmod(0o664)
        self.cli('install', '--install-cbm')
        text = self.mcp.read_bytes()
        result = json.loads(text)
        self.assertEqual(['note', 'mcpServers', 'after'], list(result))
        self.assertEqual(['linear', NAME], list(result['mcpServers']))
        del result['mcpServers'][NAME]
        self.assertEqual(original, result)
        self.assertIn(b'\n    "mcpServers"', text)
        self.assertFalse(text.endswith(b'\n'))
        self.assertEqual(0o664, stat.S_IMODE(self.mcp.stat().st_mode))

    def test_the_selected_registration_name_is_used(self):
        self.cli('install', '--install-cbm', '--mcp-server', 'graph')
        self.assertEqual(['graph'], list(self.servers()))

    def existing(self, command=NAME, args=(), **env):
        # The shape a harness may already have: a bare command and its own CBM directories.
        entry = {'type': 'stdio', 'command': command, 'args': list(args), 'env': env}
        original = json.dumps({'mcpServers': {NAME: entry}}, indent=2).encode()
        self.mcp.write_bytes(original)
        return original

    def test_an_existing_entry_for_this_executable_is_left_and_set_up(self):
        for command in (NAME, '${HOME}/.local/bin/' + NAME, str(self.dest)):
            with self.subTest(command=command):
                shutil.rmtree(self.target / '.codebase-memory', ignore_errors=True)
                (self.home / 'cbm-calls').unlink(missing_ok=True)
                original = self.existing(command, **DIRECTORIES)
                output = self.cli('install', '--install-cbm', PATH=f'{self.dest.parent}:/usr/bin:/bin')
                self.assertEqual(original, self.mcp.read_bytes())
                self.assertIn('runs this executable; it is left as it is', output)
                self.assertNotIn('would add', output)
                self.assertTrue((self.target / '.codebase-memory/run/.gitkeep').is_file())
                self.assertEqual([['config set ui_enabled false', str(self.target), *DIRECTORIES.values()]],
                                 self.calls())
                # Without --ui=false in the entry, a fresh clone has no cache that holds the setting.
                self.assertIn('config set ui_enabled true', output)
                self.assertIn('fresh clone', output)
                self.cli('check', '--install-cbm')

    def test_check_fails_while_the_entry_cannot_start(self):
        original = self.existing(**DIRECTORIES)
        self.cli('install')
        self.dest.parent.mkdir(parents=True)
        self.dest.write_bytes(BINARY)
        self.dest.chmod(0o755)
        run = self.target / '.codebase-memory/run'
        output = self.cli('check', '--install-cbm', expected=1)
        for text in ('does not exist', f'mkdir -p -m 700 {run}', 'not on PATH'):
            self.assertIn(text, output)
        self.assertFalse(run.parent.exists())
        self.assertEqual([], self.calls())
        self.assertNotIn('not on PATH', self.cli('check', '--install-cbm', expected=1,
                                                 PATH=f'{self.dest.parent}:/usr/bin:/bin'))
        self.assertNotIn('WARNING: the CBM_RUNTIME_DIR', self.cli('install', '--install-cbm'))
        self.cli('check', '--install-cbm')
        self.assertEqual(original, self.mcp.read_bytes())

    def test_a_conflicting_entry_is_left_and_shown(self):
        original = self.existing('/opt/bin/' + NAME, **DIRECTORIES)
        output = self.cli('install', '--install-cbm')
        self.assertEqual(original, self.mcp.read_bytes())
        self.assertEqual(BINARY, self.dest.read_bytes())
        for text in ('left unchanged', 'existing:', 'would add:', '${HOME}', 'web UI setting was not changed'):
            self.assertIn(text, output)
        # Its directories are the target's own, so they are set up; its executable's settings are not touched.
        self.assertTrue((self.target / '.codebase-memory/run/.gitkeep').is_file())
        self.assertEqual([], self.calls())

    def assert_not_run(self, output):
        self.assertEqual([], self.calls())
        self.assertIn('WARNING: the web UI was not turned off', output)
        self.assertRegex(output, r'To do it yourself.*: cd .* config set ui_enabled false')

    def test_the_setting_command_is_not_run_on_other_directories(self):
        (self.temp / 'elsewhere').mkdir()
        (self.temp / 'runtime').mkdir(mode=0o700)
        own = DIRECTORIES['CBM_RUNTIME_DIR']
        for env in ({'CBM_CACHE_DIR': '.', 'CBM_RUNTIME_DIR': own}, {'CBM_CACHE_DIR': '..'},
                    {'CBM_CACHE_DIR': '${HOME}'}, {'CBM_CACHE_DIR': str(self.temp / 'elsewhere')},
                    {'CBM_CACHE_DIR': '.codebase-memory/../..'}, {'CBM_CACHE_DIR': '.codebase-memory/sub'},
                    {'CBM_CACHE_DIR': '.codebase-memory', 'CBM_RUNTIME_DIR': str(self.temp / 'runtime')}):
            with self.subTest(env=env):
                self.existing(**env)
                self.assert_not_run(self.cli('install', '--install-cbm'))
                self.assert_not_run_on_dry_run()

    def assert_not_run_on_dry_run(self):
        output = self.cli('install', '--install-cbm', '--dry-run')
        self.assertIn('WARNING: the web UI was not turned off', output)
        self.assertNotIn('would turn the web UI off', output)

    def test_an_inherited_cache_directory_is_held_to_the_same_rule(self):
        self.mcp.write_text(json.dumps({'mcpServers': {NAME: {'command': NAME}}}))
        self.assert_not_run(self.cli('install', '--install-cbm', CBM_CACHE_DIR=str(self.temp / 'mine')))

    def test_a_linked_cache_directory_or_database_is_not_written_through(self):
        cache = self.target / '.codebase-memory'
        victim = self.temp / 'victim'
        victim.write_bytes(b'keep')
        cache.mkdir()
        database = cache / '_config.db'
        for plant in (lambda: database.symlink_to(victim), lambda: os.link(victim, database),
                      lambda: database.symlink_to(self.temp / 'absent'), lambda: database.mkdir()):
            plant()
            with self.subTest(mode=database.lstat().st_mode):
                self.assert_not_run(self.cli('install', '--install-cbm'))
                self.assertEqual(b'keep', victim.read_bytes())
            database.rmdir() if database.is_dir() and not database.is_symlink() else database.unlink()
        shutil.rmtree(cache)
        (self.temp / 'elsewhere').mkdir()
        cache.symlink_to(self.temp / 'elsewhere')
        self.existing(CBM_CACHE_DIR='.codebase-memory')    # no runtime directory, so nothing else refuses the link
        self.assert_not_run(self.cli('install', '--install-cbm'))

    def test_the_setting_command_runs_on_the_two_expected_caches(self):
        account = '${HOME}/.cache/' + NAME
        (self.target / '.codebase-memory').mkdir()
        (self.target / '.codebase-memory/_config.db').write_bytes(b'')
        for env in ({'CBM_CACHE_DIR': '.codebase-memory'}, {'CBM_CACHE_DIR': str(self.target / '.codebase-memory')},
                    {'CBM_CACHE_DIR': account}, {'CBM_CACHE_DIR': account, **{'CBM_RUNTIME_DIR': '.codebase-memory/run'}}):
            with self.subTest(env=env):
                (self.home / 'cbm-calls').unlink(missing_ok=True)
                self.existing(**env)
                self.cli('install', '--install-cbm')
                self.assertEqual(1, len(self.calls()))

    def test_a_world_writable_runtime_path_is_not_ready(self):
        self.cli('install', '--install-cbm')
        run, cache = self.target / '.codebase-memory/run', self.target / '.codebase-memory'
        # As CBM 0.13.0 does: group bits are accepted, and it sets its cache directory to 0700 itself.
        for directory, mode, expected in ((run, 0o775, 0), (run, 0o770, 0), (run, 0o777, 1), (run, 0o702, 1),
                                          (run, 0o1777, 1), (run, 0o500, 1), (cache, 0o777, 0),
                                          (self.target, 0o777, 1)):
            with self.subTest(directory=directory.name, mode=oct(mode)):
                previous = stat.S_IMODE(directory.stat().st_mode)
                directory.chmod(mode)
                try:
                    output = self.cli('check', '--install-cbm', expected=expected)
                finally:
                    directory.chmod(previous)
                self.assertEqual(bool(expected), 'cannot start' in output, output)

    def test_an_install_on_an_unusable_runtime_directory_is_incomplete(self):
        (self.target / '.codebase-memory/run').mkdir(parents=True)
        (self.target / '.codebase-memory/run').chmod(0o777)
        output = self.cli('install', '--install-cbm', expected=1)
        self.assertIn('is world-writable', output)
        self.assertEqual([], self.calls())

    def test_a_bare_name_is_claimed_only_when_path_leads_to_this_executable(self):
        other = self.temp / 'bin'
        other.mkdir()
        (other / NAME).write_bytes(b'#!/bin/sh\n')
        (other / NAME).chmod(0o755)
        local = f'{self.dest.parent}:/usr/bin:/bin'
        for path, env, claimed in ((local, {}, True), ('/usr/bin:/bin', {}, False), (f'{other}:{local}', {}, False),
                                   (local, {'PATH': str(other)}, False)):
            with self.subTest(path=path, env=env):
                self.existing(**env, **DIRECTORIES)
                output = self.cli('install', '--install-cbm', PATH=path)
                self.assertEqual(claimed, 'runs this executable' in output, output)
                self.assertEqual(not claimed, 'PATH decides' in output, output)
                self.assertIn('left as it is', output)
                self.assertNotIn('would add', output)

    def test_a_bare_name_is_told_what_the_client_needs_on_its_path(self):
        advice = f'the client that starts it needs {self.dest.parent} on its own PATH'
        for command, told in ((NAME, True), ('${HOME}/.local/bin/' + NAME, False)):
            with self.subTest(command=command):
                self.existing(command, **DIRECTORIES)
                output = self.cli('install', '--install-cbm', PATH=f'{self.dest.parent}:/usr/bin:/bin')
                self.assertEqual(told, advice in output, output)
                self.assertEqual(told, f'"command": "${{HOME}}/.local/bin/{NAME}" avoids that' in output, output)

    def test_nothing_else_of_a_shared_entry_reaches_the_executable(self):
        self.existing(TOKENMISER_FIXTURE_FOREIGN='from-the-file', LD_LIBRARY_PATH='/nonexistent', **DIRECTORIES)
        self.cli('install', '--install-cbm')
        seen = (self.home / 'cbm-env').read_text()
        self.assertIn('CBM_CACHE_DIR=.codebase-memory\n', seen)
        self.assertNotIn('from-the-file', seen)
        self.assertNotIn('LD_LIBRARY_PATH', seen)

    def test_an_entry_elsewhere_with_a_missing_runtime_directory_is_incomplete(self):
        self.existing(CBM_RUNTIME_DIR='elsewhere/run')
        output = self.cli('install', '--install-cbm', expected=1)
        self.assertIn('does not exist', output)
        self.assertIn('CBM step is incomplete', output)
        self.assertFalse((self.target / 'elsewhere').exists())
        self.assertFalse((self.target / '.codebase-memory').exists())
        self.assertEqual([], self.calls())

    def test_an_entry_with_the_default_directories_has_the_ui_setting_written_to_the_account_cache(self):
        self.mcp.write_text(json.dumps({'mcpServers': {NAME: {'command': NAME}}}))
        output = self.cli('install', '--install-cbm')
        self.assertEqual([['config set ui_enabled false', str(self.target), '', '']], self.calls())
        self.assertIn(f'{self.dest}, {self.home}/.cache/{NAME}. ', output)
        self.assertFalse((self.target / '.codebase-memory').exists())

    def test_an_entry_that_asks_for_the_web_ui_keeps_it(self):
        self.existing(args=['--ui=true'], **DIRECTORIES)
        self.assertIn('the web UI stays on', self.cli('install', '--install-cbm'))
        self.assertEqual([], self.calls())

    def test_the_runtime_warning_is_only_for_a_missing_directory(self):
        self.cli('install')
        self.dest.parent.mkdir(parents=True)
        self.dest.write_bytes(BINARY)
        self.dest.chmod(0o755)
        (self.target / 'present').mkdir()
        (self.home / 'present').mkdir()
        for value, warned in (('present', False), (str(self.temp), False), ('${HOME}/present', False), ('', False),
                              ('${XDG_RUNTIME_DIR}/cbm', False), ('absent', True), (str(self.temp / 'absent'), True),
                              ('${HOME}/absent', True)):
            with self.subTest(value=value):
                self.existing(CBM_RUNTIME_DIR=value)
                output = self.cli('check', '--install-cbm', expected=int(warned))
                self.assertEqual(warned, 'does not exist' in output)

    def test_only_the_cbm_directories_of_an_entry_are_printed(self):
        secret = 'sk-do-not-print'
        for entry in ({'command': NAME, 'env': {'API_TOKEN': secret}},
                      {'type': 'http', 'url': 'https://example.invalid', 'headers': {'Authorization': secret}},
                      {'command': NAME, 'env': secret}, secret):
            with self.subTest(entry=entry):
                self.mcp.write_text(json.dumps({'mcpServers': {NAME: entry}}))
                output = self.cli('install', '--install-cbm')
                self.assertNotIn(secret, output)
                self.assertRegex(output, 'left (unchanged|as it is)')
        printed = M.shown({'env': {'API_TOKEN': secret, 'CBM_CACHE_DIR': '.codebase-memory',
                                   'CBM_RUNTIME_DIR': '/run/x', 'XDG_CACHE_HOME': secret},
                           'headers': {'CBM_CACHE_DIR': secret}})
        self.assertEqual({'env': {'API_TOKEN': '<redacted>', 'CBM_CACHE_DIR': '.codebase-memory',
                                  'CBM_RUNTIME_DIR': '/run/x', 'XDG_CACHE_HOME': '<redacted>'},
                          'headers': {'CBM_CACHE_DIR': '<redacted>'}}, json.loads(printed))
        self.assertEqual({'env': {'CBM_CACHE_DIR': '<redacted>'}},
                         json.loads(M.shown({'env': {'CBM_CACHE_DIR': [secret]}})))

    def test_no_second_cbm_entry_under_another_name(self):
        original = json.dumps({'mcpServers': {'graph': {'command': '/opt/bin/' + NAME}}}).encode()
        self.mcp.write_bytes(original)
        self.assertIn('already runs CBM as graph', self.cli('install', '--install-cbm'))
        self.assertEqual(original, self.mcp.read_bytes())

    def test_an_unusable_mcp_file_is_left_alone_and_stops_before_the_download(self):
        for original in (b'{"mcpServers": {', b'[]', b'{"mcpServers": []}', b'{"a": 1, "a": 2}', b'{"a": NaN}', b'\xff\xfe'):
            with self.subTest(original=original):
                self.mcp.write_bytes(original)
                self.assertIn('left unchanged', self.cli('install', '--install-cbm', expected=1))
                self.assertEqual(original, self.mcp.read_bytes())
        self.assertEqual([], self.requests())
        self.assertFalse(self.dest.exists())

    def test_a_linked_mcp_file_is_not_followed(self):
        shared = self.temp / 'shared.json'
        shared.write_bytes(b'{}')
        self.mcp.symlink_to(shared)
        self.assertIn('Unsafe file', self.cli('install', '--install-cbm', expected=1))
        self.assertEqual(b'{}', shared.read_bytes())
        self.assertTrue(self.mcp.is_symlink())
        self.assertEqual([], self.requests())


if __name__ == '__main__':
    unittest.main()
