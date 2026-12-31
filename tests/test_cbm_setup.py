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
import shutil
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

BASE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('cbm_setup_under_test', BASE / 'scripts/cbm_setup.py')
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)

NAME = 'codebase-memory-mcp'
BINARY = b'#!/bin/sh\necho fixture\n'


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
        temp = tempfile.TemporaryDirectory()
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

    def test_an_executable_other_than_the_pinned_one_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'differs from the pinned'):
            self.install(archive(), binary=b'something else')
        self.assertEqual([], self.left())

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
        env = {'HOME': str(self.home), 'PATH': '/usr/bin:/bin', 'TOKENMISER_NO_TASKMASTER': '1',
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

    def test_install_then_repeat_then_uninstall(self):
        output = self.cli('install', '--install-cbm')
        self.assertEqual(BINARY, self.dest.read_bytes())
        self.assertEqual({NAME: {'type': 'stdio', 'command': '${HOME}/.local/bin/' + NAME, 'args': []}}, self.servers())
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

    def test_without_the_flag_nothing_of_cbm_is_touched(self):
        self.cli('install')
        self.cli('check')
        self.assertFalse(self.mcp.exists())
        self.assertEqual([], list(self.home.iterdir()))

    def test_dry_run_and_check_neither_download_nor_write(self):
        output = self.cli('install', '--install-cbm', '--dry-run')
        self.assertIn('would download https://github.com/', output)
        self.assertIn('would add', output)
        self.assertEqual([], list(self.target.iterdir()))
        self.cli('install')
        self.assertIn('is not installed', self.cli('check', '--install-cbm', expected=1))
        self.assertEqual([], list(self.home.iterdir()))
        self.assertFalse(self.mcp.exists())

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

    def conflicting(self, **env):
        # The shape a harness may already have: a bare command and its own CBM directories.
        original = json.dumps({'mcpServers': {NAME: {'type': 'stdio', 'command': NAME, 'args': [], 'env': env}}},
                              indent=2).encode()
        self.mcp.write_bytes(original)
        return original

    def test_a_conflicting_entry_is_left_and_shown(self):
        original = self.conflicting(CBM_CACHE_DIR='.codebase-memory', CBM_RUNTIME_DIR='.codebase-memory/run')
        output = self.cli('install', '--install-cbm')
        self.assertEqual(original, self.mcp.read_bytes())
        self.assertEqual(BINARY, self.dest.read_bytes())
        run = self.target / '.codebase-memory/run'
        for text in ('left unchanged', 'existing:', 'would add:', '${HOME}', 'does not exist', f'mkdir -p -m 700 {run}',
                     'not on PATH'):
            self.assertIn(text, output)
        self.assertFalse(run.parent.exists())
        self.cli('check', '--install-cbm')
        self.assertNotIn('not on PATH', self.cli('check', '--install-cbm', PATH=f'{self.dest.parent}:/usr/bin:/bin'))
        run.mkdir(parents=True)
        self.assertNotIn('WARNING: the CBM_RUNTIME_DIR', self.cli('install', '--install-cbm'))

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
                self.conflicting(CBM_RUNTIME_DIR=value)
                self.assertEqual(warned, 'does not exist' in self.cli('check', '--install-cbm'))

    def test_environment_and_header_values_are_never_printed(self):
        secret = 'sk-do-not-print'
        for entry in ({'command': NAME, 'env': {'API_TOKEN': secret}},
                      {'type': 'http', 'url': 'https://example.invalid', 'headers': {'Authorization': secret}},
                      {'command': NAME, 'env': secret}, secret):
            with self.subTest(entry=entry):
                self.mcp.write_text(json.dumps({'mcpServers': {NAME: entry}}))
                output = self.cli('install', '--install-cbm')
                self.assertNotIn(secret, output)
                self.assertIn('left unchanged', output)
        self.assertIn('"API_TOKEN": "<redacted>"', M.shown({'env': {'API_TOKEN': secret}}))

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
