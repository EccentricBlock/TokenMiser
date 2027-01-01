"""The taskmaster step of install.py, against local fixture repositories only.

Every installer run uses a copy of the TokenMiser sources whose skills/taskmaster submodule points at a local
repository with a fake taskmaster installer, a temporary HOME, fake bd and dolt, and git limited to file transport.
The real submodule, HOME and network are never used: the copied sources' only way to download bd or Dolt is
replaced by FIXTURE_RELEASES, and without it every download fails as if offline.
"""
import contextlib
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import pty
import re
import resource
import select
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import termios
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('installer_taskmaster', BASE / 'scripts/install.py')
I = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(I)

DEST = '.claude/skills/taskmaster'
RECORD = '.claude/tokenmiser-taskmaster.json'
SKILL = {'SKILL.md': b'---\nname: taskmaster\n---\nuse it\n', 'references/a.md': b'a\n', 'references/sub/b.md': b'b\n'}
FAKE_INSTALLER = '''import json, os, sys
with open(os.path.join(os.environ['HOME'], 'installer-calls'), 'a') as stream:
    stream.write(json.dumps(sys.argv[1:]) + '\\n')
os.umask(0o022)
runtime = os.path.join(os.environ['HOME'], '.local/share/taskmaster/install')
if not os.environ.get('FAKE_INSTALLER_EXIT'):
    os.makedirs(runtime, exist_ok=True)
    open(os.path.join(runtime, 'install.py'), 'w').close()
sys.exit(int(os.environ.get('FAKE_INSTALLER_EXIT', '0')))
'''
GIT_ENV = {'GIT_ALLOW_PROTOCOL': 'file', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.invalid',
           'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@example.invalid'}
SYSTEM_PATH = '/usr/bin:/bin'


# Appended to the copied sources before they are committed, so that clones of them have it too. Every run of the copy
# goes through this "network"; the pins are those of the fixture archives.
NETWORK_OVERRIDE = """

def open_url(url):
    with open(os.path.join(os.environ['HOME'], 'download-calls'), 'a') as log:
        log.write(url + chr(10))
    folder = os.environ.get('FIXTURE_RELEASES')
    if not folder:
        raise OSError('fixture network: offline')
    return open(os.path.join(folder, url.rsplit('/', 1)[1]), 'rb')
"""
PIN_OVERRIDE = """

import platform
platform.machine = lambda: os.environ.get('FIXTURE_MACHINE', 'x86_64')    # never the machine the tests run on
if os.environ.get('FIXTURE_NO_PYTHON'):
    interpreter = lambda: None
TOOLS = {name: (version, url, {arch: %r[name] for arch in ('amd64', 'arm64')})
         for name, (version, url, _) in globals().get('TOOLS', {}).items()}
METRICS_TIMEOUT = float(os.environ.get('FIXTURE_METRICS_TIMEOUT', '60'))
"""
# The fixture release records how it is run: name, umask, working directory and arguments.
TOOL_BINARY = {name: f"""#!/bin/sh
# fixture release of {name}
echo "{name}|$(umask)|$PWD|$*" >> "$HOME/tool-calls"
if [ "$FIXTURE_TOOL_HANGS" = {name} ]; then exec /bin/sleep 30; fi
if [ "$FIXTURE_TOOL_FAILS" = {name} ]; then echo "{name}: fixture cannot write the setting" >&2; exit 1; fi
exit 0
""".encode() for name in ('bd', 'dolt')}
METRICS_OFF = {'bd': 'metrics off', 'dolt': 'config --global --add metrics.disabled true'}
METRICS_ON = {'bd': 'metrics on', 'dolt': 'config --global --unset metrics.disabled'}
ARCHIVES = {'bd': ('beads_1.5.1_linux_{}.tar.gz', 'bd'), 'dolt': ('dolt-linux-{}.tar.gz', 'dolt-linux-amd64/bin/dolt')}


def release_archive(name):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w:gz') as tar:
        for member, data in (('LICENSE', b'licence\n'), (ARCHIVES[name][1], TOOL_BINARY[name])):
            info = tarfile.TarInfo(member)
            info.size, info.mode = len(data), 0o755
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def git(folder, *args):
    subprocess.run(['git', '-C', str(folder), *args], check=True, capture_output=True,
                   env={**GIT_ENV, 'HOME': str(folder), 'PATH': os.environ['PATH']})


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}


@unittest.skipUnless(shutil.which('git', path=SYSTEM_PATH), 'git is required for the fixture repositories')
class TaskmasterSetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.origin = self.temp / 'taskmaster-origin'
        self.origin.mkdir()
        for name, data in {**SKILL, 'install.py': FAKE_INSTALLER.encode()}.items():
            self.write(self.origin / name, data)
        git(self.origin, 'init', '-q')
        git(self.origin, 'add', '-A')
        git(self.origin, 'commit', '-qm', 'one')
        self.src = self.temp / 'tokenmiser'
        self.src.mkdir()
        for part in ('scripts', 'templates', 'skills/tokenmiser-knowledge', 'skills/tokenmiser-tasks'):
            shutil.copytree(BASE / part, self.src / part, ignore=shutil.ignore_patterns('__pycache__'))
        self.releases = self.temp / 'releases'
        self.releases.mkdir()
        pins = {}
        for name, (archive_name, _) in ARCHIVES.items():
            data = release_archive(name)
            pins[name] = (hashlib.sha256(data).hexdigest(), len(data), hashlib.sha256(TOOL_BINARY[name]).hexdigest())
            for arch in ('amd64', 'arm64'):
                (self.releases / archive_name.format(arch)).write_bytes(data)
        for script, text in (('cbm_setup.py', NETWORK_OVERRIDE), ('taskmaster_setup.py', PIN_OVERRIDE % pins)):
            with open(self.src / 'scripts' / script, 'a') as stream:
                stream.write(text)
        git(self.src, 'init', '-q')
        git(self.src, 'submodule', 'add', '-q', str(self.origin), 'skills/taskmaster')
        git(self.src, 'add', '-A')
        git(self.src, 'commit', '-qm', 'one')
        self.target = self.temp / 'harness'
        self.target.mkdir()
        self.target.chmod(0o755)    # whatever the umask: a writable project is warned about
        self.home = self.temp / 'home'
        self.home.mkdir()
        self.bin = self.temp / 'bin'
        self.bin.mkdir()
        self.home.chmod(0o755)
        self.bin.chmod(0o755)
        for name in ('bd', 'dolt', 'uv', 'taskmaster'):
            self.tool(name)

    @staticmethod
    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def tool(self, name, mode=0o755):
        path = self.bin / name
        path.write_text('#!/bin/sh\nexit 0\n')
        path.chmod(mode)

    def env(self, **extra):
        return {'HOME': str(self.home), 'PATH': f'{self.bin}{os.pathsep}{SYSTEM_PATH}', 'TOKENMISER_NO_GIT_WORKFLOW': '1', **GIT_ENV, **extra}

    def cli(self, *args, src=None, expected=0, **env):
        done = subprocess.run([sys.executable, '-B', str((src or self.src) / 'scripts/install.py'), *args, '--target', str(self.target)],
                              env=self.env(**env), capture_output=True, text=True, timeout=60)
        self.assertEqual(expected, done.returncode, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def calls(self):
        log = self.home / 'installer-calls'
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def downloads(self):
        log = self.home / 'download-calls'
        return [line.rsplit('/', 1)[1] for line in log.read_text().splitlines()] if log.exists() else []

    def local(self, name):
        return self.home / '.local/bin' / name

    def tool_calls(self):
        """(name, umask, working directory, arguments) of every run of a recording bd or dolt."""
        log = self.home / 'tool-calls'
        return [tuple(line.split('|', 3)) for line in log.read_text().splitlines()] if log.exists() else []

    def remove_tools(self, *names):
        for name in names or ('bd', 'dolt'):
            (self.bin / name).unlink()

    def path(self, local=True):
        """PATH with the fake tools and git only, and ~/.local/bin first or not at all."""
        return os.pathsep.join([str(self.local('x').parent)] * local + [str(self.bin), str(self.git_only())])

    def unpopulated(self):
        """A checkout cloned without its submodules: skills/taskmaster is an empty directory."""
        clone = self.temp / 'clone'
        git(self.temp, 'clone', '-q', str(self.src), str(clone))
        self.assertEqual([], list((clone / 'skills/taskmaster').iterdir()))
        return clone

    def installed(self):
        return files(self.target / DEST) if (self.target / DEST).is_dir() else {}

    def assert_core_installed(self):
        self.assertTrue((self.target / I.STATE).is_file())
        self.assertTrue((self.target / I.TASK_CLERK).is_file())

    # ------------------------------------------------------------------ the populated submodule

    def test_populated_submodule_installs_skill_and_command_without_cloning(self):
        out = self.cli('install')
        self.assertEqual(SKILL, self.installed())
        self.assertEqual([['--global']], self.calls())
        self.assertNotIn('clone needed', out)
        self.assertNotIn('WARNING: the taskmaster step', out)
        self.assertIn('outside the target', out)
        self.assertLess(out.index('outside the target'), out.index('running `'))
        self.assertIn("Global files were changed only by taskmaster's own installer.", out)
        self.assertEqual(set(SKILL), set(json.loads((self.target / RECORD).read_bytes())['files']))
        # Nothing from the submodule enters the release manifest.
        self.assertFalse([p for p in json.loads((self.target / I.STATE).read_bytes())['files'] if 'skills/taskmaster' in p])
        before = files(self.target)
        self.cli('install')
        self.assertEqual(before, files(self.target))
        self.assertIn(f'{DEST} matches its record', self.cli('check'))
        self.assertEqual(before, files(self.target))

    def test_unselected_group_does_nothing(self):
        out = self.cli('install', '--agents', 'reviewer', src=self.unpopulated())
        self.assertNotIn('Taskmaster', out)
        self.assertEqual(({}, [], False), (self.installed(), self.calls(), (self.target / RECORD).exists()))

    def test_tasks_group_selects_the_step_and_removing_task_clerk_removes_the_copy(self):
        self.cli('install', '--agents', 'tasks')
        self.assertEqual(SKILL, self.installed())
        self.cli('remove', '--agents', 'tasks', 'task-clerk')
        self.assertFalse((self.target / DEST).exists())
        self.assertFalse((self.target / RECORD).exists())
        self.assertEqual([['--global']], self.calls())

    # ------------------------------------------------------------------ cloning

    def test_empty_submodule_is_cloned_at_the_pinned_commit(self):
        clone = self.unpopulated()
        self.write(self.origin / 'SKILL.md', b'newer than the pin\n')
        git(self.origin, 'commit', '-qam', 'two')
        out = self.cli('install', src=clone, GIT_DIR=str(self.temp / 'elsewhere'))
        self.assertIn('clone needed: running', out)
        self.assertEqual(SKILL, self.installed())
        self.assertEqual([['--global']], self.calls())

    def test_missing_submodule_directory_is_cloned(self):
        clone = self.unpopulated()
        (clone / 'skills/taskmaster').rmdir()
        self.cli('install', src=clone)
        self.assertEqual(SKILL, self.installed())

    def test_clone_failure_stops_the_step_but_not_the_installation(self):
        clone = self.unpopulated()
        self.origin.rename(self.temp / 'unreachable')
        out = self.cli('install', src=clone)
        self.assertIn('clone failed', out)
        self.assertIn('submodule update --init skills/taskmaster', out)
        self.assertIn('--no-taskmaster', out)
        self.assertIn('WARNING: the taskmaster step is incomplete', out)
        self.assertIn('Global files untouched.', out)
        self.assert_core_installed()
        self.assertEqual(({}, []), (self.installed(), self.calls()))
        # Once access is back, running install again is enough.
        (self.temp / 'unreachable').rename(self.origin)
        self.cli('install', src=clone)
        self.assertEqual(SKILL, self.installed())

    def test_release_archive_without_git_is_not_cloned(self):
        # Extracted inside another repository: git must not act on that one.
        outer = self.temp / 'outer'
        outer.mkdir()
        git(outer, 'init', '-q')
        archive = outer / 'archive'
        shutil.copytree(self.src, archive, ignore=shutil.ignore_patterns('.git*', 'taskmaster'))
        out = self.cli('install', src=archive)
        self.assertIn('is not a git checkout', out)
        self.assertNotIn('clone needed: running', out)
        self.assert_core_installed()
        self.assertEqual(({}, []), (self.installed(), self.calls()))

    # An incomplete source is never repaired for the owner: no forced checkout, only advice to move it aside.

    def follow_the_advice(self):
        """Move the source aside exactly as the message says and install again."""
        source = self.src / 'skills/taskmaster'
        out = self.cli('install')
        self.assertIn('not a complete taskmaster checkout; it was left as it is', out)
        self.assertNotIn('--force', out)
        self.assertNotIn('clone needed: running', out)
        command = re.search(r'Move it aside \(`(mv [^`]+)`\)', out)[1]
        subprocess.run(command, shell=True, check=True)     # fixture paths only
        self.assertFalse(source.exists())
        self.assertIn('clone needed: running', self.cli('install'))
        self.assertEqual(SKILL, self.installed())
        self.assertEqual(SKILL['SKILL.md'], (source / 'SKILL.md').read_bytes())
        return source.with_name('taskmaster.aside')

    def assert_left_alone(self):
        source = self.src / 'skills/taskmaster'
        before = files(source)
        for action in (('install',), ('install', '--dry-run'), ('check',)):
            with self.subTest(action=action):
                out = self.cli(*action, expected=int(action == ('check',)))    # no skill is installed
                self.assertIn('not a complete taskmaster checkout', out)
                self.assertNotIn('--force', out)
                self.assertEqual(before, files(source))
        self.assertEqual(({}, []), (self.installed(), self.calls()))

    def head(self, repository):
        return subprocess.run(['git', '-C', str(repository), 'rev-parse', 'HEAD'], check=True, capture_output=True, env=self.env()).stdout

    def test_incomplete_checkout_is_left_alone_and_moving_it_aside_works(self):
        source = self.src / 'skills/taskmaster'
        (source / 'mine.txt').write_bytes(b'committed\n')
        git(source, 'switch', '-qc', 'mine')
        git(source, 'add', 'mine.txt')
        git(source, 'commit', '-qm', 'local work')
        commit = self.head(source)
        (source / 'install.py').unlink()
        (source / 'SKILL.md').write_bytes(b'local edit\n')
        self.assertTrue((self.src / '.git/modules/skills/taskmaster/HEAD').is_file())
        self.assert_left_alone()
        aside = self.follow_the_advice()
        self.assertEqual(b'local edit\n', (aside / 'SKILL.md').read_bytes())
        self.assertEqual(commit, subprocess.run(['git', '-C', str(source), 'rev-parse', 'mine'], check=True,
                                                capture_output=True, env=self.env()).stdout)

    def test_checkout_holding_only_git_is_not_refilled(self):
        source = self.src / 'skills/taskmaster'
        for path in source.iterdir():
            if path.name != '.git':
                shutil.rmtree(path) if path.is_dir() else path.unlink()
        self.assert_left_alone()
        self.follow_the_advice()

    def test_git_pointer_to_another_repository_is_never_moved(self):
        other = self.temp / 'other'
        other.mkdir()
        (other / 'file').write_text('theirs\n')
        git(other, 'init', '-q')
        git(other, 'add', '-A')
        git(other, 'commit', '-qm', 'theirs')
        head = self.head(other)
        source = self.src / 'skills/taskmaster'
        for path in source.iterdir():
            shutil.rmtree(path) if path.is_dir() else path.unlink()
        (source / '.git').write_text(f'gitdir: {other / ".git"}\n')
        self.assert_left_alone()
        self.follow_the_advice()
        self.assertEqual(head, self.head(other))
        self.assertEqual('theirs\n', (other / 'file').read_text())

    def test_broken_module_data_is_named_in_the_failure(self):
        clone = self.unpopulated()
        self.cli('install', src=clone)
        data = clone / '.git/modules/skills/taskmaster'
        shutil.rmtree(clone / 'skills/taskmaster')
        (data / 'HEAD').unlink()
        out = self.cli('install', src=clone)
        self.assertIn('clone failed', out)
        self.assertIn(f'also move {data} aside', out)
        shutil.move(data, self.temp / 'module-data.aside')
        shutil.rmtree(clone / 'skills/taskmaster')
        self.assertNotIn('WARNING: the taskmaster step', self.cli('install', src=clone))

    def test_notice_when_the_submodule_is_dirty_or_off_the_pin(self):
        self.assertNotIn('Taskmaster: NOTICE', self.cli('install') + self.cli('check'))
        source = self.src / 'skills/taskmaster'
        (source / 'note.txt').write_text('untracked\n')
        out = self.cli('install')
        self.assertIn('has local changes; its working-tree files are what gets copied and run', out)
        self.assertNotIn('WARNING: the taskmaster step', out)
        git(source, 'add', '-A')
        git(source, 'commit', '-qm', 'local')
        for action in ('install', 'check'):
            out = self.cli(action)
            self.assertIn('is not at the commit TokenMiser pins', out)
            self.assertNotIn('has local changes', out)

    def stuck_git(self):
        """A git whose helper ignores SIGTERM, as a stuck ssh might; returns the file that receives the helper's PID."""
        (self.bin / 'git').write_text('#!/bin/sh\n(trap "" TERM; exec /bin/sleep 60) &\necho $! > "$HOME/helper.pid"\nwait\n')
        (self.bin / 'git').chmod(0o755)
        pid_file = self.home / 'helper.pid'

        def cleanup():
            with contextlib.suppress(OSError, ValueError):
                os.kill(int(pid_file.read_text()), signal.SIGKILL)
        self.addCleanup(cleanup)
        return pid_file

    def assert_stopped(self, pid_file):
        pid = int(pid_file.read_text())

        def running():
            try:
                return Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[0] != 'Z'
            except (FileNotFoundError, ProcessLookupError):
                return False
        deadline = time.monotonic() + 5
        while running() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(running())

    def test_clone_timeout_leaves_no_git_process_running(self):
        spec = importlib.util.spec_from_file_location('taskmaster_setup_timeout', BASE / 'scripts/taskmaster_setup.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        pid_file = self.stuck_git()
        base = self.temp / 'base'
        (base / '.git').mkdir(parents=True)
        out = io.StringIO()
        handlers = [signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)]
        started = time.monotonic()
        with patch.dict(os.environ, self.env(), clear=True), patch.object(module, 'CLONE_TIMEOUT', 2), contextlib.redirect_stdout(out):
            self.assertFalse(module.clone(SimpleNamespace(display=I.display), base, False))
        # Without its own process group nothing is signalled and this waits for the helper's whole sleep.
        self.assertLess(time.monotonic() - started, 30)
        self.assertIn('timeout after 2 seconds', out.getvalue())
        self.assertEqual(handlers, [signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)])
        self.assert_stopped(pid_file)

    def interrupted_install(self, send, ignore=None):
        """Run install against a stuck git, send the signals and return the exit status."""
        source = self.src / 'skills/taskmaster'
        for path in source.iterdir():
            shutil.rmtree(path) if path.is_dir() else path.unlink()
        pid_file = self.stuck_git()
        pid_file.unlink(missing_ok=True)

        def prepare():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))    # SIGQUIT would dump core
            for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT):
                signal.signal(number, signal.SIG_IGN if number == ignore else signal.SIG_DFL)
        with subprocess.Popen([sys.executable, '-B', str(self.src / 'scripts/install.py'), 'install', '--target', str(self.target)],
                              env=self.env(), cwd=self.temp, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              preexec_fn=prepare) as child:
            try:
                deadline = time.monotonic() + 30
                while not (pid_file.exists() and pid_file.read_text().endswith('\n')):
                    self.assertLess(time.monotonic(), deadline, 'git never started')
                    time.sleep(0.05)
                if ignore:
                    child.send_signal(ignore)
                    time.sleep(0.5)
                    self.assertIsNone(child.poll())
                child.send_signal(send)
                status = child.wait(timeout=30)
            finally:
                child.kill()
        self.assert_stopped(pid_file)
        return status

    def test_terminating_signals_during_the_clone_stop_git(self):
        for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT):
            with self.subTest(signal=number.name):
                self.assertEqual(-number, self.interrupted_install(number))

    def test_an_ignored_hangup_stays_ignored(self):
        self.assertEqual(-signal.SIGTERM, self.interrupted_install(signal.SIGTERM, ignore=signal.SIGHUP))

    # ------------------------------------------------------------------ preview, check, opt-out

    def test_dry_run_and_check_report_the_clone_without_doing_it(self):
        clone = self.unpopulated()
        for action, expected in ((('install', '--dry-run'), 0), (('check',), 1)):
            with self.subTest(action=action):
                out = self.cli(*action, src=clone, expected=expected)
                self.assertIn('clone needed', out)
                self.assertNotIn('running `', out)
                self.assertEqual([], list((clone / 'skills/taskmaster').iterdir()))
                self.assertEqual([], list(self.target.iterdir()))
                self.assertEqual([], self.calls())

    def test_dry_run_previews_skill_and_command(self):
        out = self.cli('install', '--dry-run')
        self.assertIn(f'CREATE: {DEST}/SKILL.md', out)
        self.assertIn('outside the target', out)
        self.assertIn('would run `', out)
        self.assertEqual(([], []), (list(self.target.iterdir()), self.calls()))
        self.cli('install')
        before = files(self.target)
        self.assertIn(f'REMOVE: {DEST}/SKILL.md', self.cli('uninstall', '--dry-run'))
        self.assertEqual(before, files(self.target))

    def test_opt_out_by_flag_and_by_environment(self):
        clone = self.unpopulated()
        for args, env in ((('--no-taskmaster',), {}), ((), {'TOKENMISER_NO_TASKMASTER': '1'})):
            with self.subTest(args=args, env=env):
                out = self.cli('install', *args, src=clone, **env)
                self.assertIn('step skipped', out)
                self.assertNotIn('WARNING: the taskmaster step', out)
                self.assertEqual([], list((clone / 'skills/taskmaster').iterdir()))
                self.assertEqual(({}, []), (self.installed(), self.calls()))
                self.cli('uninstall', src=clone, **env)

    def test_opt_out_leaves_an_installed_copy_alone(self):
        self.cli('install')
        self.cli('uninstall', '--no-taskmaster')
        self.assertEqual(SKILL, self.installed())
        self.assertTrue((self.target / RECORD).is_file())

    # ------------------------------------------------------------------ prerequisites and installer failure

    def assert_command_skipped(self, reason, **env):
        out = self.cli('install', **env)
        self.assertIn("taskmaster's installer was not run", out)
        self.assertNotIn('command not installed', out)
        self.assertIn(reason, out)
        self.assertIn('TokenMiser does not change permissions', out)
        self.assertIn('WARNING: the taskmaster step is incomplete', out)
        self.assertEqual(SKILL, self.installed())
        self.assertEqual([], self.calls())

    # The PATH here holds only the fake tools, so that a real bd or dolt on the host cannot satisfy the check.
    def test_missing_bd(self):
        (self.bin / 'bd').unlink()
        self.assert_command_skipped('`bd` not found on PATH', PATH=str(self.bin))

    def test_missing_dolt(self):
        (self.bin / 'dolt').unlink()
        self.assert_command_skipped('`dolt` not found on PATH', PATH=str(self.bin))

    def test_group_writable_bd_is_not_trusted(self):
        self.tool('bd', 0o775)
        self.assert_command_skipped(f'{self.bin / "bd"} is group- or world-writable (mode 0775)')

    def test_old_python_without_a_newer_one(self):
        which = shutil.which

        def no_new_python(name, *args, **kwargs):
            return None if name.startswith('python') else which(name, *args, **kwargs)
        out = io.StringIO()
        with patch.dict(os.environ, self.env(), clear=True), patch.object(I, 'BASE', self.src), \
                patch('sys.version_info', (3, 11, 0, 'final', 0)), patch('shutil.which', no_new_python), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(0, I.main(['install', '--target', str(self.target)]))
        self.assertIn('Python 3.12 or newer not found', out.getvalue())
        self.assertEqual(SKILL, self.installed())
        self.assertEqual([], self.calls())

    def test_installer_failure_is_reported_and_keeps_the_skill(self):
        out = self.cli('install', FAKE_INSTALLER_EXIT='1')
        self.assertIn('its installer exited 1', out)
        self.assertIn('WARNING: the taskmaster step is incomplete', out)
        self.assertEqual(SKILL, self.installed())

    def test_every_unmet_prerequisite_is_reported_at_once_and_nothing_is_chmodded(self):
        for name in ('bd', 'uv'):
            (self.bin / name).unlink()
        self.tool('dolt', 0o775)
        local = self.home / '.local'
        local.mkdir()
        local.chmod(0o771)
        for action in (('install', '--dry-run'), ('install',)):
            with self.subTest(action=action):
                out = self.cli(*action, PATH=f'{self.bin}{os.pathsep}{self.git_only()}')
                for expected in ('`bd` not found on PATH', '`uv` not found on PATH',
                                 f'{self.bin / "dolt"} is group- or world-writable (mode 0775)',
                                 f'`chmod go-w {self.bin / "dolt"}`',
                                 f'{local} is group- or world-writable (mode 0771)', f'`chmod go-w {local}`'):
                    self.assertIn(expected, out)
                self.assertEqual(1, out.count(f'`chmod go-w {local}`'))
                self.assertNotIn('running `', out)
                self.assertNotIn('would run `', out)
                self.assertEqual([], self.calls())
                self.assertEqual(0o771, local.stat().st_mode & 0o777)

    def git_only(self):
        folder = self.temp / 'git-only'
        folder.mkdir(exist_ok=True)
        folder.chmod(0o755)
        if not (folder / 'git').exists():
            (folder / 'git').symlink_to(shutil.which('git', path=SYSTEM_PATH))
        return folder

    def writable_folder(self, *names):
        """A group-writable PATH entry holding these tools."""
        folder = self.temp / 'loose'
        folder.mkdir()
        for name in names:
            path = folder / name
            path.write_text('#!/bin/sh\nexit 0\n')
            path.chmod(0o755)
        folder.chmod(0o775)
        return folder, f'{folder}{os.pathsep}{self.bin}{os.pathsep}{SYSTEM_PATH}'

    def test_uv_and_dolt_may_sit_in_a_writable_directory(self):
        for name in ('uv', 'dolt'):
            (self.bin / name).unlink()
        _, path = self.writable_folder('uv', 'dolt')
        out = self.cli('install', PATH=path)
        self.assertNotIn('unmet prerequisites', out)
        self.assertEqual([['--global']], self.calls())

    def test_bd_in_a_writable_directory_is_reported(self):
        (self.bin / 'bd').unlink()
        folder, path = self.writable_folder('bd')
        out = self.cli('install', PATH=path)
        self.assertIn(f'{folder} is group- or world-writable (mode 0775)', out)
        self.assertEqual([], self.calls())

    def test_a_later_trusted_bd_is_accepted_as_the_runtime_would(self):
        folder, path = self.writable_folder('bd')
        for loose_file in (False, True):
            with self.subTest(loose_file=loose_file):
                if loose_file:
                    folder.chmod(0o755)
                    (folder / 'bd').chmod(0o775)
                self.assertNotIn('unmet prerequisites', self.cli('install', PATH=path))
        self.assertEqual([['--global']] * 2, self.calls())

    def test_uv_is_not_needed_once_a_runtime_is_installed(self):
        self.cli('install')
        (self.bin / 'uv').unlink()
        out = self.cli('install', PATH=f'{self.bin}{os.pathsep}{self.git_only()}')
        self.assertNotIn('unmet prerequisites', out)
        self.assertEqual([['--global']] * 2, self.calls())

    def test_a_skipped_installer_does_not_deny_a_command_that_is_there(self):
        (self.bin / 'bd').unlink()
        path = f'{self.bin}{os.pathsep}{self.git_only()}'
        out = self.cli('install', PATH=path)
        self.assertIn(f'`taskmaster` is on PATH at {self.bin / "taskmaster"}', out)
        (self.bin / 'taskmaster').unlink()
        self.assertIn('`taskmaster` is not on PATH', self.cli('install', PATH=path))

    def test_the_checks_are_not_presented_as_complete(self):
        self.assertIn('may still refuse', self.cli('install', '--dry-run'))
        (self.bin / 'bd').unlink()
        self.assertIn('may still refuse', self.cli('install', PATH=f'{self.bin}{os.pathsep}{self.git_only()}'))

    def test_project_directories_taskmaster_refuses_are_warned_about(self):
        self.assertNotIn('Taskmaster: WARNING', self.cli('install'))
        git(self.target, 'init', '-q')
        (self.target / '.git').chmod(0o775)
        for action in (('install', '--dry-run'), ('install',), ('check',)):
            with self.subTest(action=action):
                out = self.cli(*action)
                self.assertIn(f'Taskmaster: WARNING: {self.target / ".git"} is group- or world-writable', out)
        self.assertEqual(0o775, (self.target / '.git').stat().st_mode & 0o777)

    def test_a_separate_git_directory_is_warned_about(self):
        git(self.target, 'init', '-q', f'--separate-git-dir={self.temp / "elsewhere.git"}')
        self.assertIn('is not named .git', self.cli('install'))

    def test_a_command_still_not_on_path_after_the_installer_is_incomplete(self):
        (self.bin / 'taskmaster').unlink()
        out = self.cli('install', PATH=f'{self.bin}{os.pathsep}{self.git_only()}')
        self.assertEqual([['--global']], self.calls())
        self.assertIn(f'`taskmaster` is not on PATH: add {self.home / ".local/bin"} to PATH', out)
        self.assertIn('WARNING: the taskmaster step is incomplete', out)

    def test_a_writable_ancestor_of_the_config_directory_is_warned_about(self):
        self.assertNotIn('Taskmaster: WARNING', self.cli('install'))
        elsewhere = self.temp / 'config-home'
        for folder, extra in ((self.home / '.config', {}), (elsewhere, {'XDG_CONFIG_HOME': str(elsewhere)})):
            folder.mkdir()
            folder.chmod(0o775)    # taskmaster/ itself need not exist: its ancestors are walked first
            for action in (('install', '--dry-run'), ('install',), ('check',)):
                with self.subTest(folder=folder.name, action=action):
                    out = self.cli(*action, **extra)
                    self.assertIn(f'Taskmaster: WARNING: {folder} is group- or world-writable', out)
                    self.assertIn('`taskmaster` refuses board commands', out)
            self.assertEqual(0o775, folder.stat().st_mode & 0o777)
            folder.chmod(0o755)
            self.assertNotIn('Taskmaster: WARNING', self.cli('check', **extra))
        self.assertIn('XDG_CONFIG_HOME is not an absolute path', self.cli('check', XDG_CONFIG_HOME='relative'))

    def test_a_umask_that_leaves_group_write_on_is_noted(self):
        for mask, noted in ((0o002, True), (0o007, True), (0o022, False), (0o077, False)):
            for action in ('install', 'check'):
                with self.subTest(mask=oct(mask), action=action):
                    previous = os.umask(mask)
                    try:
                        out = self.cli(action)
                    finally:
                        os.umask(previous)
                    self.assertEqual(noted, f'Taskmaster: NOTE: the umask here is {mask:04o}' in out, out)

    def test_piped_output_keeps_the_final_warning_after_the_lines_it_refers_to(self):
        done = subprocess.run([sys.executable, str(self.src / 'scripts/install.py'), 'install', '--target', str(self.target)],
                              env=self.env(FAKE_INSTALLER_EXIT='1'), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, timeout=60)
        self.assertEqual(0, done.returncode, done.stdout)
        warning = done.stdout.index('WARNING: the taskmaster step is incomplete')
        self.assertLess(done.stdout.index('its installer exited 1'), warning)
        self.assertLess(done.stdout.index('file(s) changed'), warning)

    # ------------------------------------------------------------------ installing bd and Dolt

    def test_missing_bd_and_dolt_are_installed_and_the_command_follows(self):
        self.remove_tools()
        previous = os.umask(0o002)
        try:
            out = self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        finally:
            os.umask(previous)
        self.assertEqual(['beads_1.5.1_linux_amd64.tar.gz', 'dolt-linux-amd64.tar.gz'], self.downloads())
        for name in ('bd', 'dolt'):
            self.assertEqual(TOOL_BINARY[name], self.local(name).read_bytes())
            self.assertEqual(0o755, self.local(name).stat().st_mode & 0o7777)
        self.assertEqual(['bd', 'dolt'], sorted(p.name for p in self.local('x').parent.iterdir()))
        for folder in (self.home / '.local', self.home / '.local/bin'):
            self.assertEqual(0o755, folder.stat().st_mode & 0o7777, folder)
        self.assertEqual([['--global']], self.calls())
        self.assertLess(out.index('installed bd 1.5.1'), out.index('running `'))
        self.assertNotIn('unmet prerequisites', out)
        self.assertNotIn('WARNING: the taskmaster step', out)
        self.assertNotIn('Global files untouched', out)
        self.assertIn(f'the taskmaster step installed {self.local("bd")}, {self.local("dolt")}.', out)
        out = self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        self.assertEqual(2, len(self.downloads()))
        self.assertNotIn('the taskmaster step installed', out)

    def test_a_tool_on_path_is_never_replaced(self):
        self.tool('bd', 0o775)    # untrusted, but present
        out = self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        self.assertEqual([], self.downloads())
        self.assertFalse(self.local('bd').exists())
        self.assertIn(f'{self.bin / "bd"} is group- or world-writable', out)

    def test_only_the_missing_tool_is_installed(self):
        self.remove_tools('dolt')
        self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        self.assertEqual(['dolt-linux-amd64.tar.gz'], self.downloads())
        self.assertEqual([['--global']], self.calls())

    def test_local_bin_written_differently_in_path_is_still_on_path(self):
        self.remove_tools()
        path = f'{self.home}//.local/bin/{os.pathsep}{self.path(local=False)}'
        for action in (('install', '--dry-run'), ('install',)):
            with self.subTest(action=action):
                out = self.cli(*action, '--install-tools', PATH=path, FIXTURE_RELEASES=str(self.releases))
                self.assertNotIn('is not on PATH, so', out)
                self.assertNotIn('unmet prerequisites', out)
                self.assertIn('would run `' if '--dry-run' in action else 'running `', out)
        self.assertEqual([['--global']], self.calls())

    def test_installed_outside_path_is_said_and_not_downloaded_again(self):
        self.remove_tools()
        out = self.cli('install', '--install-tools', PATH=self.path(local=False), FIXTURE_RELEASES=str(self.releases))
        self.assertIn(f'{self.local("x").parent} is not on PATH', out)
        self.assertIn('`bd` not found on PATH', out)
        self.assertIn('WARNING: the taskmaster step is incomplete', out)
        self.assertEqual([], self.calls())
        out = self.cli('install', '--install-tools', PATH=self.path(local=False), FIXTURE_RELEASES=str(self.releases))
        self.assertIn(f'{self.local("bd")} is already the pinned bd 1.5.1', out)
        self.assertIn(f'{self.local("dolt")} is already the pinned dolt 2.9.1', out)
        self.assertEqual(2, len(self.downloads()))
        self.local('bd').chmod(0o644)
        self.assertIn(f'chmod 755 {self.local("bd")}', self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases)))
        self.assertEqual(2, len(self.downloads()))

    def test_another_file_in_local_bin_is_never_overwritten(self):
        self.remove_tools()
        self.local('bd').parent.mkdir(parents=True)
        self.local('bd').write_bytes(b'mine\n')
        self.local('dolt').symlink_to(self.temp / 'nowhere')
        out = self.cli('install', '--install-tools', PATH=self.path(local=False), FIXTURE_RELEASES=str(self.releases))
        self.assertEqual(([], b'mine\n'), (self.downloads(), self.local('bd').read_bytes()))
        self.assertTrue(self.local('dolt').is_symlink())
        self.assertFalse((self.temp / 'nowhere').exists())
        for name in ('bd', 'dolt'):
            self.assertIn(f'{self.local(name)} is not the pinned {name}', out)

    def test_a_failed_download_leaves_the_rest_installed(self):
        self.remove_tools()
        archive = self.releases / 'beads_1.5.1_linux_amd64.tar.gz'
        data = archive.read_bytes()
        for label, served, message in (('offline', None, 'download failed'), ('digest', bytes(len(data)), 'SHA-256'),
                                       ('truncated', data[:-1], 'truncated')):
            with self.subTest(label):
                archive.unlink(missing_ok=True)
                if served is not None:
                    archive.write_bytes(served)
                self.local('dolt').unlink(missing_ok=True)
                out = self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
                self.assertIn('ERROR: bd 1.5.1 was not installed', out)
                self.assertIn(message, out)
                self.assertIn('`bd` not found on PATH', out)
                self.assertIn('WARNING: the taskmaster step is incomplete', out)
                self.assertFalse(self.local('bd').exists())
                self.assertEqual(TOOL_BINARY['dolt'], self.local('dolt').read_bytes())    # the other is unaffected
                self.assertEqual((SKILL, []), (self.installed(), self.calls()))
                self.assert_core_installed()

    def test_dry_run_and_check_download_nothing(self):
        self.remove_tools()
        out = self.cli('install', '--dry-run', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        for name in ('bd', 'dolt'):
            self.assertIn(f'install it as {self.local(name)}', out)
        self.assertNotIn('[Y]/n', out)
        out = self.cli('install', '--dry-run', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        self.assertIn('would download https://github.com/', out)
        self.assertNotIn('would ask', out)
        self.cli('check', expected=1, PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        self.assertEqual([], self.downloads())
        self.assertEqual([], list(self.home.iterdir()))
        # Where the real run could not find them, the preview does not claim the command would be installed.
        out = self.cli('install', '--dry-run', PATH=self.path(local=False), FIXTURE_RELEASES=str(self.releases))
        self.assertIn('`bd` not found on PATH', out)
        self.assertNotIn('would run `', out)

    def test_uninstall_leaves_bd_and_dolt_and_says_so(self):
        self.remove_tools()
        self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        out = self.cli('uninstall', PATH=self.path())
        self.assertIn(f'left in place: {self.local("bd")}, {self.local("dolt")}', out)
        for name in ('bd', 'dolt'):
            self.assertTrue(self.local(name).is_file())
        self.assertEqual(2, len(self.downloads()))

    def test_no_download_when_the_step_does_not_run(self):
        self.remove_tools()
        for args, env in ((('--no-taskmaster',), {}), ((), {'TOKENMISER_NO_TASKMASTER': '1'}), (('--agents', 'reviewer'), {})):
            with self.subTest(args=args, env=env):
                self.cli('install', '--install-tools', *args, PATH=self.path(), FIXTURE_RELEASES=str(self.releases), **env)
                self.assertEqual([], self.downloads())
                self.assertFalse((self.home / '.local').exists())

    def test_an_unsupported_machine_is_told_and_the_rest_proceeds(self):
        self.remove_tools()
        out = self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases), FIXTURE_MACHINE='riscv64')
        self.assertIn('only for Linux on x86_64 or arm64', out)
        self.assertIn('riscv64', out)
        self.assertEqual([], self.downloads())
        self.assertEqual(SKILL, self.installed())
        self.assert_core_installed()

    def test_the_release_pins_are_complete(self):
        spec = importlib.util.spec_from_file_location('taskmaster_setup_pins', BASE / 'scripts/taskmaster_setup.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual({'bd': '1.5.1', 'dolt': '2.9.1'}, {name: tool[0] for name, tool in module.TOOLS.items()})
        repositories = {'bd': 'gastownhall/beads', 'dolt': 'dolthub/dolt'}
        for name, (version, url, pins) in module.TOOLS.items():
            self.assertEqual({'amd64', 'arm64'}, set(pins))
            for arch, (archive_sha, size, binary_sha) in pins.items():
                self.assertEqual(f'https://github.com/{repositories[name]}/releases/download/v{version}/'
                                 + ARCHIVES[name][0].format(arch), url.format(arch=arch))
                self.assertRegex(archive_sha, r'\A[a-f0-9]{64}\Z')
                self.assertRegex(binary_sha, r'\A[a-f0-9]{64}\Z')
                self.assertGreater(size, 10 ** 7)

    # ------------------------------------------------------------------ usage metrics of downloaded tools

    def test_downloaded_tools_have_their_metrics_turned_off_and_the_way_back_is_printed(self):
        self.remove_tools()
        previous = os.umask(0o002)
        try:
            out = self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        finally:
            os.umask(previous)
        calls = self.tool_calls()
        self.assertEqual([(name, METRICS_OFF[name]) for name in ('bd', 'dolt')], [(c[0], c[3]) for c in calls])
        for name, mask, folder, _ in calls:
            self.assertEqual('0022', mask, name)    # what the tool creates is not group-writable
            self.assertFalse(Path(folder).exists(), folder)    # a directory of its own, removed afterwards
            self.assertNotIn(Path(folder), (self.home, self.target, self.src, Path.cwd()))
        for name in ('bd', 'dolt'):
            self.assertIn(f'turned off the usage metrics of {name} for your user', out)
            self.assertIn(f'run `{self.local(name)} {METRICS_ON[name]}`', out)
            self.assertLess(out.index(f'turned off the usage metrics of {name}'), out.index('running `'))
        self.assertIn('~/.config/bd/config.yaml', out)
        self.assertIn('~/.dolt/config_global.json', out)
        self.assertIn('checks `bd version` and `dolt version` with an empty temporary HOME', out)
        # The next run downloads nothing and leaves whatever the user has set since.
        out = self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        self.assertEqual(calls, self.tool_calls())
        self.assertNotIn('the usage metrics of', out)

    def test_dolt_root_path_is_where_the_dolt_setting_is_said_to_be(self):
        self.remove_tools('dolt')
        root = self.temp / 'dolt-root'
        out = self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases),
                       DOLT_ROOT_PATH=str(root))
        self.assertIn(f'kept in {root}/.dolt/config_global.json', out)
        self.assertIn('checks `dolt version` with', out)
        self.assertNotIn('`bd version`', out)

    def test_a_setting_that_cannot_be_made_is_said_and_does_not_fail_the_install(self):
        self.remove_tools()
        for label, env, reason in (('exit status', {'FIXTURE_TOOL_FAILS': 'bd'}, 'it exited 1: bd: fixture cannot write the setting'),
                                   ('hang', {'FIXTURE_TOOL_HANGS': 'bd', 'FIXTURE_METRICS_TIMEOUT': '1'}, 'timed out')):
            with self.subTest(label):
                self.reset()
                out = self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases), **env)
                self.assertIn('WARNING: the usage metrics of bd were not turned off', out)
                self.assertIn(reason, out)
                self.assertIn(f'treat them as on. To turn them off, run `{self.local("bd")} metrics off`', out)
                self.assertNotIn('turned off the usage metrics of bd', out)
                self.assertIn('turned off the usage metrics of dolt', out)    # the other is unaffected
                self.assertNotIn('`bd version`', out)
                self.assertEqual([['--global']], self.calls())
                self.assertEqual(SKILL, self.installed())
                self.assertNotIn('WARNING: the taskmaster step', out)
                self.assertTrue(self.local('bd').is_file())
                self.assert_core_installed()

    def test_only_a_tool_downloaded_by_this_run_has_its_metrics_turned_off(self):
        # On PATH already, whether or not --install-tools is given.
        for name in ('bd', 'dolt'):
            (self.bin / name).write_bytes(TOOL_BINARY[name])
        self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        self.assertEqual(([], []), (self.tool_calls(), self.downloads()))
        # The pinned executable already in ~/.local/bin, but not on PATH.
        self.reset()
        self.remove_tools()
        self.local('x').parent.mkdir(parents=True)
        for name in ('bd', 'dolt'):
            self.local(name).write_bytes(TOOL_BINARY[name])
            self.local(name).chmod(0o755)
        out = self.cli('install', '--install-tools', PATH=self.path(local=False), FIXTURE_RELEASES=str(self.releases))
        self.assertIn('is already the pinned bd', out)
        self.assertEqual(([], []), (self.tool_calls(), self.downloads()))
        self.assertNotIn('the usage metrics of', out)

    def test_installed_outside_path_still_has_metrics_turned_off(self):
        self.remove_tools()
        self.cli('install', '--install-tools', PATH=self.path(local=False), FIXTURE_RELEASES=str(self.releases))
        self.assertEqual(['bd', 'dolt'], [c[0] for c in self.tool_calls()])

    def test_dry_run_no_download_and_no_consent_run_no_tool(self):
        self.remove_tools()
        for args in (('--dry-run',), ('--dry-run', '--install-tools')):
            out = self.cli('install', *args, PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
            for name in ('bd', 'dolt'):
                self.assertIn(f'turn its usage metrics off with `{self.local(name)} {METRICS_OFF[name]}`', out)
            self.assertNotIn('turned off', out)
        self.cli('install', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))    # no terminal, no flag
        self.terminal(b'n\n')
        self.assertEqual([], self.tool_calls())
        # A download that fails leaves nothing to run.
        self.reset()
        self.cli('install', '--install-tools', PATH=self.path())
        self.assertEqual([], self.tool_calls())

    # ------------------------------------------------------------------ asking before a download

    def test_a_dry_run_previews_what_the_real_run_would_do_with_or_without_a_terminal(self):
        self.remove_tools()
        env = {'PATH': self.path(), 'FIXTURE_RELEASES': str(self.releases)}
        # Without a terminal or --install-tools nothing would be downloaded, so the installer would not run.
        preview = self.cli('install', '--dry-run', **env)
        self.assertIn('would not be downloaded, because this is not an interactive terminal', preview)
        self.assertIn('with --install-tools it would download https://github.com/', preview)
        self.assertNotIn('would ask before downloading', preview)
        self.assertNotIn('would run `', preview)
        real = self.cli('install', **env)
        for line in ('- `bd` not found on PATH', '- `dolt` not found on PATH', "taskmaster's installer was not run"):
            self.assertIn(line, preview)
            self.assertIn(line, real)
        self.assertEqual(([], []), (self.calls(), self.downloads()))
        # In a terminal the real run asks, so the preview says so and goes on as after a yes.
        self.reset()
        preview = self.terminal(args=('install', '--dry-run'))
        self.assertIn('would ask before downloading https://github.com/', preview)
        self.assertIn('would run `', preview)
        self.assertNotIn('`bd` not found', preview)
        self.assertEqual([], self.downloads())

    def terminal(self, *answers, args=('install',), src=None, expected=0, path=None, **env):
        """Run the installer on a pseudo-terminal of its own, typing the next answer at each [Y]/n.

        Return the output. self.at_prompt holds what was written when the first question appeared.
        """
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        argv = [sys.executable, '-B', str((src or self.src) / 'scripts/install.py'), *args, '--target', str(self.target)]
        env = self.env(PATH=path or self.path(), FIXTURE_RELEASES=str(self.releases), **env)

        def own_terminal():
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)
        output, answered, self.at_prompt = b'', 0, None
        with subprocess.Popen(argv, env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
                              preexec_fn=own_terminal) as child:
            os.close(slave)
            try:
                deadline = time.monotonic() + 60
                while True:
                    self.assertLess(time.monotonic(), deadline, output)
                    if select.select([master], [], [], 0.1)[0]:
                        try:
                            chunk = os.read(master, 65536)
                        except OSError:    # the child closed its end
                            break
                        if not chunk:
                            break
                        output += chunk
                    if output.count(b'[Y]/n ') > answered:
                        if self.at_prompt is None:
                            self.at_prompt = (list(self.target.iterdir()), list(self.home.iterdir()))
                        self.assertLess(answered, len(answers), output)    # one question too many
                        os.write(master, answers[answered])
                        answered += 1
                status = child.wait(timeout=30)
            finally:
                child.kill()
        text = output.decode().replace('\r\n', '\n')
        self.assertEqual((expected, len(answers)), (status, answered), text)
        return text

    def reset(self):
        """Back to a host without the tools and a target without TokenMiser."""
        shutil.rmtree(self.target)
        self.target.mkdir()
        self.target.chmod(0o755)
        shutil.rmtree(self.home)
        self.home.mkdir()
        self.home.chmod(0o755)

    def test_enter_or_yes_installs_and_nothing_is_written_before_the_answer(self):
        self.remove_tools()
        for answer in (b'\n', b'y\n', b'YES\n'):
            with self.subTest(answer=answer):
                self.reset()
                out = self.terminal(answer)
                self.assertEqual(([], []), self.at_prompt)
                question = out[:out.index('[Y]/n') + 5]
                for expected in ('bd 1.5.1', 'dolt 2.9.1', str(self.local('bd')), str(self.local('dolt')), 'MB',
                                 'send usage metrics by default', 'TokenMiser turns these off for your user'):
                    self.assertIn(expected, question)
                for name in ('bd', 'dolt'):
                    self.assertEqual(TOOL_BINARY[name], self.local(name).read_bytes())
                self.assertEqual(2, len(self.downloads()))
                self.assertEqual([['--global']], self.calls())

    def test_no_and_end_of_input_skip_the_tools_and_install_the_rest(self):
        self.remove_tools()
        for answer in (b'n\n', b'No\n', b'\x04'):
            with self.subTest(answer=answer):
                self.reset()
                out = self.terminal(answer)
                self.assertEqual(([], []), (self.downloads(), self.calls()))
                self.assertFalse((self.home / '.local').exists())
                self.assertIn('`bd` not found on PATH', out)
                self.assertIn('WARNING: the taskmaster step is incomplete', out)
                self.assertEqual(SKILL, self.installed())
                self.assert_core_installed()

    def test_any_other_answer_asks_again(self):
        self.remove_tools()
        self.terminal(b'maybe\n', b'yess\n', b'n\n')
        self.assertEqual([], self.downloads())

    def test_ctrl_c_at_the_question_changes_nothing(self):
        self.remove_tools()
        out = self.terminal(b'\x03', expected=130)
        self.assertIn('Interrupted; nothing was changed.', out)
        self.assertNotIn('Traceback', out)
        self.assertEqual(([], [], []), (list(self.target.iterdir()), list(self.home.iterdir()), self.calls()))

    def test_only_the_missing_tool_is_named(self):
        self.remove_tools('dolt')
        out = self.terminal(b'\n')
        question = out[out.index('Taskmaster:'):out.index('[Y]/n')]
        self.assertIn('dolt 2.9.1', question)
        self.assertNotIn('bd 1.5.1', question)
        self.assertEqual(['dolt-linux-amd64.tar.gz'], self.downloads())

    def test_adding_task_clerk_asks_too(self):
        self.remove_tools()
        self.cli('install', '--agents', 'reviewer', PATH=self.path())
        self.terminal(b'n\n', args=('add', '--agents', 'task-clerk'))
        self.assertEqual([], self.downloads())

    def test_no_question_when_there_is_nothing_to_offer(self):
        # Present tools.
        self.terminal()
        self.reset()
        self.remove_tools()
        for label, args, env in (('flag', ('install', '--install-tools'), {}),
                                 ('opt-out', ('install', '--no-taskmaster'), {}),
                                 ('unselected', ('install', '--agents', 'reviewer'), {}),
                                 ('old Python', ('install',), {'FIXTURE_NO_PYTHON': '1'}),
                                 ('old Python, flag', ('install', '--install-tools'), {'FIXTURE_NO_PYTHON': '1'}),
                                 ('unsupported machine', ('install',), {'FIXTURE_MACHINE': 'riscv64'}),
                                 ('dry run', ('install', '--dry-run'), {})):
            with self.subTest(label):
                self.reset()
                self.terminal(args=args, **env)
                self.assertEqual(2 if label == 'flag' else 0, len(self.downloads()))
        self.reset()
        self.local('bd').parent.mkdir(parents=True)
        for name in ('bd', 'dolt'):
            self.local(name).write_bytes(b'mine\n')
        self.terminal(path=self.path(local=False))
        self.assertEqual([], self.downloads())

    def test_check_upgrade_and_uninstall_never_ask(self):
        self.remove_tools()
        self.cli('install', PATH=self.path())
        self.terminal(args=('check',))
        self.terminal(args=('upgrade',))
        self.terminal(args=('uninstall',))
        self.assertEqual([], self.downloads())
        for action in ('check', 'upgrade', 'uninstall'):
            with self.subTest(action=action):
                out = self.cli(action, '--install-tools', expected=2, PATH=self.path())
                self.assertIn('--install-tools is valid only with the install or add action', out)

    def test_without_the_taskmaster_source_nothing_is_offered_or_downloaded(self):
        self.remove_tools()
        outer = self.temp / 'archive'
        shutil.copytree(self.src, outer, ignore=shutil.ignore_patterns('.git*', 'taskmaster'))
        for args in (('install',), ('install', '--install-tools')):
            with self.subTest(args=args):
                self.reset()
                self.terminal(args=args, src=outer)
                self.assertEqual([], self.downloads())
        self.reset()
        out = self.cli('install', '--install-tools', src=outer, PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        self.assertIn('the taskmaster source is not available', out)
        self.assertEqual([], self.downloads())

    def test_a_failed_clone_downloads_nothing(self):
        self.remove_tools()
        clone = self.unpopulated()
        self.origin.rename(self.temp / 'unreachable')
        path = f'{self.path()}{os.pathsep}{SYSTEM_PATH}'    # `git submodule` is a script that needs the system's tools
        out = self.terminal(b'\n', src=clone, path=path)
        self.assertIn('clone failed', out)
        self.assertIn('the taskmaster source is not available', out)
        self.assertEqual([], self.downloads())
        (self.temp / 'unreachable').rename(self.origin)
        out = self.terminal(b'\n', src=clone, path=path)    # once it can be cloned, the download follows the clone
        self.assertLess(out.index('clone needed: running'), out.index('downloading https://'))
        self.assertEqual(2, len(self.downloads()))

    def test_nothing_is_offered_or_downloaded_while_uv_is_missing_and_no_runtime_is_installed(self):
        self.remove_tools('bd', 'dolt', 'uv')
        self.terminal()    # no question
        self.reset()
        out = self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        self.assertIn('`bd` is not on PATH and is not downloaded: uv', out)
        self.assertEqual(([], []), (self.downloads(), self.calls()))
        self.write(self.home / '.local/share/taskmaster/install/install.py', b'')    # uv only builds the runtime
        self.cli('install', '--install-tools', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        self.assertEqual(2, len(self.downloads()))

    def test_without_a_terminal_nothing_is_asked_or_downloaded(self):
        self.remove_tools()
        out = self.cli('install', PATH=self.path(), FIXTURE_RELEASES=str(self.releases))
        self.assertNotIn('[Y]/n', out)
        self.assertIn('not an interactive terminal', out)
        self.assertIn('--install-tools', out)
        self.assertIn('WARNING: the taskmaster step is incomplete', out)
        self.assertEqual(([], []), (self.downloads(), self.calls()))
        self.assert_core_installed()
        # A terminal for the input alone is not enough: the question would not be seen.
        self.reset()
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        done = subprocess.run([sys.executable, '-B', str(self.src / 'scripts/install.py'), 'install', '--target', str(self.target)],
                              env=self.env(PATH=self.path(), FIXTURE_RELEASES=str(self.releases)), stdin=slave,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertNotIn('[Y]/n', done.stdout)
        self.assertEqual([], self.downloads())
        # Nor with standard input closed altogether, where Python has no sys.stdin.
        done = subprocess.run([sys.executable, '-B', str(self.src / 'scripts/install.py'), 'install', '--target', str(self.target)],
                              env=self.env(PATH=self.path(), FIXTURE_RELEASES=str(self.releases)),
                              preexec_fn=lambda: os.close(0), capture_output=True, text=True, timeout=60)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn('not an interactive terminal', done.stdout)
        self.assertEqual([], self.downloads())

    # ------------------------------------------------------------------ truthful output

    def test_check_fails_while_the_skill_or_command_is_missing(self):
        self.cli('install', '--no-taskmaster')
        self.assertIn('is not installed', self.cli('check', expected=1))
        self.assertNotIn('Taskmaster:', self.cli('check', '--no-taskmaster').replace('Taskmaster: skill and command step skipped', ''))
        self.cli('check', TOKENMISER_NO_TASKMASTER='1')
        self.cli('install')
        self.cli('check')
        (self.bin / 'taskmaster').unlink()
        self.assertIn('command: not found on PATH', self.cli('check', expected=1, PATH=f'{self.bin}{os.pathsep}{self.git_only()}'))

    def test_check_accepts_a_skill_the_user_provides(self):
        for folder in (self.target / DEST, self.home / '.claude/skills/taskmaster'):
            with self.subTest(folder=folder):
                self.cli('install', '--no-taskmaster')
                self.write(folder / 'SKILL.md', b'mine\n')
                self.cli('check')
                (folder / 'SKILL.md').unlink()
                self.cli('check', expected=1)

    def test_summary_counts_the_skill_files(self):
        self.cli('install', '--no-taskmaster')
        (self.bin / 'bd').unlink()
        out = self.cli('install', PATH=f'{self.bin}{os.pathsep}{self.git_only()}')
        self.assertIn(f'install: {len(SKILL) + 1} file(s) changed. Global files untouched.', out)

    def test_summary_does_not_claim_a_failed_installer_changed_anything(self):
        out = self.cli('install', FAKE_INSTALLER_EXIT='1')
        self.assertNotIn('Global files were changed', out)
        self.assertNotIn('Global files untouched', out)
        self.assertIn('it exited 1', out)
        self.assertNotIn('Register it with', out)

    def test_summary_names_what_both_optional_steps_wrote(self):
        import test_cbm_setup as cbm
        data = cbm.archive()
        fixture = self.temp / 'release.tar.gz'
        fixture.write_bytes(data)
        with open(self.src / 'scripts/cbm_setup.py', 'a') as stream:
            stream.write(cbm.OVERRIDES % (cbm.sha(data), len(data), cbm.sha(cbm.BINARY)))
        binary = self.home / '.local/bin/codebase-memory-mcp'
        for status, sentence in (
                ('0', "Global files were changed by taskmaster's own installer. Outside the target, --install-cbm wrote {}."),
                ('1', "Outside the target, --install-cbm wrote {}. taskmaster's installer ran; it exited 1,")):
            with self.subTest(status=status):
                binary.unlink(missing_ok=True)
                out = self.cli('install', '--install-cbm', FIXTURE_ARCHIVE=str(fixture), FAKE_INSTALLER_EXIT=status)
                self.assertIn(sentence.format(binary), out)
                self.assertNotIn('untouched', out)
                self.assertNotIn('changed only', out)

    def test_the_installers_registration_advice_is_countermanded(self):
        out = self.cli('install')
        self.assertIn('skip', out[out.index('running `'):])
        self.assertIn('--harness claude', out)

    def test_uninstall_does_not_mention_a_command_that_was_never_installed(self):
        (self.bin / 'bd').unlink()
        self.cli('install', PATH=f'{self.bin}{os.pathsep}{self.git_only()}')
        out = self.cli('uninstall')
        self.assertNotIn('stay installed', out)
        self.assertNotIn('install.py --uninstall', out)

    # ------------------------------------------------------------------ when the step runs

    def test_changing_unrelated_groups_does_not_run_the_step(self):
        self.cli('install', '--no-taskmaster', '--agents', 'task-clerk')
        clone = self.unpopulated()
        for action in (('add', '--agents', 'reviewer'), ('add', '--agents', 'documentarian', '--dry-run'),
                       ('remove', '--agents', 'reviewer')):
            with self.subTest(action=action):
                self.assertNotIn('Taskmaster', self.cli(*action, src=clone))
        self.assertEqual([], list((clone / 'skills/taskmaster').iterdir()))
        self.assertEqual(({}, []), (self.installed(), self.calls()))

    def test_adding_task_clerk_runs_the_step_and_removing_it_removes_the_copy(self):
        self.cli('install', '--agents', 'reviewer')
        self.cli('add', '--agents', 'task-clerk')
        self.assertEqual((SKILL, [['--global']]), (self.installed(), self.calls()))
        self.cli('remove', '--agents', 'task-clerk')
        self.assertEqual({}, self.installed())

    def test_only_the_value_1_opts_out(self):
        for value in ('false', 'true', 'no'):
            with self.subTest(value=value):
                self.assertNotIn('step skipped', self.cli('install', TOKENMISER_NO_TASKMASTER=value))
        self.assertEqual(SKILL, self.installed())

    def test_hidden_and_backup_files_in_the_source_are_ignored(self):
        references = self.src / 'skills/taskmaster/references'
        for name in ('.DS_Store', 'a.md~', '#a.md#', '.cache/x.md', 'sub/.b.md.swp'):
            self.write(references / name, b'junk\n')
        out = self.cli('install')
        self.assertNotIn('Taskmaster: ERROR', out)
        self.assertEqual(SKILL, self.installed())
        self.cli('check')

    def test_uninstall_names_the_edited_managed_file(self):
        self.cli('install', '--no-taskmaster')
        (self.target / I.TASK_CLERK).write_bytes(b'edited\n')
        self.assertIn(f'Modified managed file: {I.TASK_CLERK}; reconcile manually', self.cli('uninstall', expected=2))

    # ------------------------------------------------------------------ ownership

    def test_foreign_skill_is_not_overwritten_or_removed(self):
        self.write(self.target / DEST / 'SKILL.md', b'mine\n')
        out = self.cli('install')
        self.assertIn('not overwritten', out)
        self.assertIn('WARNING: the taskmaster step is incomplete', out)
        self.assertIn('unless you provide both yourself', out)
        self.assertEqual({'SKILL.md': b'mine\n'}, self.installed())
        self.assertFalse((self.target / RECORD).exists())
        self.cli('uninstall')
        self.assertEqual({'SKILL.md': b'mine\n'}, self.installed())

    def test_identical_unowned_copy_is_not_adopted(self):
        for name, data in SKILL.items():
            self.write(self.target / DEST / name, data)
        self.assertIn('was not installed by TokenMiser', self.cli('install'))
        self.assertFalse((self.target / RECORD).exists())
        self.cli('uninstall')
        self.assertEqual(SKILL, self.installed())

    def test_linked_skill_directory_is_never_written_through(self):
        elsewhere = self.temp / 'elsewhere'
        elsewhere.mkdir()
        (self.target / DEST).parent.mkdir(parents=True)
        (self.target / DEST).symlink_to(elsewhere)
        out = self.cli('install')
        self.assertIn('is a link that TokenMiser did not make', out)
        self.assertIn('WARNING: the taskmaster step is incomplete', out)     # the link holds no skill
        self.assert_core_installed()
        self.assertEqual([], list(elsewhere.iterdir()))
        (elsewhere / 'SKILL.md').write_bytes(b'mine\n')
        self.assertNotIn('WARNING: the taskmaster step', self.cli('install'))
        self.cli('check')
        self.cli('uninstall')
        self.assertEqual({'SKILL.md': b'mine\n'}, files(elsewhere))
        self.assertTrue((self.target / DEST).is_symlink())

    def test_owned_copy_replaced_by_a_link_is_not_followed(self):
        self.cli('install')
        elsewhere = self.temp / 'elsewhere'
        shutil.move(self.target / DEST, elsewhere)
        (self.target / DEST).symlink_to(elsewhere)
        for action, expected in (('install', 0), ('check', 1), ('uninstall', 0)):
            with self.subTest(action=action):
                self.assertIn('Taskmaster: ERROR', self.cli(action, expected=expected))
                self.assertEqual(SKILL, files(elsewhere))

    def test_uninstall_removes_only_unchanged_owned_files(self):
        self.cli('install')
        self.write(self.target / DEST / 'references/a.md', b'edited\n')
        self.write(self.target / DEST / 'references/own.md', b'own\n')
        out = self.cli('uninstall')
        self.assertIn('edited files are kept', out)
        self.assertIn('install.py --uninstall', out)
        self.assertEqual({'references/a.md': b'edited\n', 'references/own.md': b'own\n'}, self.installed())
        self.assertFalse((self.target / RECORD).exists())
        self.assertEqual([['--global']], self.calls())

    def test_clean_uninstall_leaves_no_directory(self):
        self.cli('install')
        self.cli('uninstall')
        self.assertFalse((self.target / DEST).exists())

    def test_update_retires_files_and_never_overwrites_an_edit(self):
        self.cli('install')
        source = self.src / 'skills/taskmaster'
        (source / 'SKILL.md').write_bytes(b'new\n')
        (source / 'references/sub/b.md').unlink()
        self.assertIn('differs from what install would leave', self.cli('check', expected=1))
        self.cli('install')
        self.assertEqual({'SKILL.md': b'new\n', 'references/a.md': b'a\n'}, self.installed())
        self.assertFalse((self.target / DEST / 'references/sub').exists())
        self.cli('check')
        self.write(self.target / DEST / 'SKILL.md', b'edited\n')
        (source / 'references/a.md').write_bytes(b'newer\n')
        self.cli('check', expected=1)
        out = self.cli('install')
        self.assertIn('nothing in it was changed', out)
        self.assertEqual({'SKILL.md': b'edited\n', 'references/a.md': b'a\n'}, self.installed())

    def test_check_sees_an_update_that_only_removes_files(self):
        self.cli('install')
        (self.src / 'skills/taskmaster/references/sub/b.md').unlink()
        self.assertIn('differs from what install would leave', self.cli('check', expected=1))
        self.cli('install')
        self.cli('check')
        self.assertEqual({'SKILL.md', 'references/a.md'}, set(self.installed()))

    def reshape(self):
        """references/topic turns from a file into a directory and references/sub the other way."""
        references = self.src / 'skills/taskmaster/references'
        self.write(references / 'topic', b'file\n')
        self.cli('install')
        (references / 'topic').unlink()
        self.write(references / 'topic/x.md', b'x\n')
        shutil.rmtree(references / 'sub')
        self.write(references / 'sub', b'now a file\n')
        return {'SKILL.md': SKILL['SKILL.md'], 'references/a.md': b'a\n', 'references/sub': b'now a file\n', 'references/topic/x.md': b'x\n'}

    def test_files_and_directories_can_change_places_between_versions(self):
        expected = self.reshape()
        before = files(self.target)
        self.assertIn('differs from what install would leave', self.cli('check', expected=1))
        self.assertIn(f'CREATE: {DEST}/references/topic/x.md', self.cli('install', '--dry-run'))
        self.assertEqual(before, files(self.target))
        out = self.cli('install')
        self.assertNotIn('ERROR', out)
        self.assertEqual(expected, self.installed())
        self.assertEqual(set(expected), set(json.loads((self.target / RECORD).read_bytes())['files']))
        self.cli('check')
        self.cli('uninstall')
        self.assertFalse((self.target / DEST).exists())

    def test_a_file_of_yours_in_the_way_of_a_reshape_stops_it_with_nothing_changed(self):
        self.reshape()
        own = self.target / DEST / 'references/sub/own.md'
        own.write_bytes(b'own\n')
        before = files(self.target / DEST)
        out = self.cli('install')
        self.assertIn('references/sub/own.md is in the way', out)
        self.assertIn('Move it away', out)
        self.assertEqual(before, files(self.target / DEST))
        own.unlink()
        self.cli('install')
        self.cli('check')

    def test_an_interrupted_swap_that_left_empty_directories_recovers(self):
        for recorded in (False, True):
            with self.subTest(still_recorded=recorded):
                references = self.src / 'skills/taskmaster/references'
                if (references / 'sub').is_file():
                    (references / 'sub').unlink()
                    self.write(references / 'sub/b.md', b'b\n')
                self.cli('install')
                (references / 'sub/b.md').unlink()
                (references / 'sub').rmdir()
                self.write(references / 'sub', b'now a file\n')
                # Stopped after the old file was removed: its directory, and a nested one, are still there.
                (self.target / DEST / 'references/sub/b.md').unlink()
                (self.target / DEST / 'references/sub/deeper').mkdir()
                if not recorded:
                    record = json.loads((self.target / RECORD).read_bytes())
                    del record['files']['references/sub/b.md']
                    (self.target / RECORD).write_text(json.dumps(record))
                self.cli('install', '--dry-run')
                self.assertTrue((self.target / DEST / 'references/sub/deeper').is_dir())
                out = self.cli('install')
                self.assertNotIn('WARNING: the taskmaster step', out)
                self.assertEqual(b'now a file\n', self.installed()['references/sub'])
                self.cli('check')

    def test_failed_removal_does_not_claim_task_clerk_is_broken(self):
        self.cli('install')
        record = (self.target / RECORD).read_bytes()
        for action in (('remove', '--agents', 'tasks', 'task-clerk'), ('install', '--agents', 'reviewer'), ('uninstall',)):
            with self.subTest(action=action):
                self.cli('install', '--no-taskmaster', '--agents', 'all')
                (self.target / RECORD).write_bytes(b'{}')
                out = self.cli(*action)
                self.assertIn('the taskmaster skill copy was not removed', out)
                self.assertNotIn('default backend', out)
                (self.target / RECORD).write_bytes(record)

    def test_forged_record_cannot_name_files_outside_the_skill(self):
        self.cli('install')
        victim = self.target / 'keep.txt'
        victim.write_bytes(b'keep\n')
        for name in ('../../../keep.txt', 'references/../../../keep.txt', str(victim)):
            with self.subTest(name=name):
                (self.target / RECORD).write_text(json.dumps({'product': 'TokenMiser', 'schema': 1, 'files': {name: I.digest(b'keep\n')}}))
                self.assertIn('Invalid ownership record', self.cli('install'))
                self.assertIn('Invalid ownership record', self.cli('check', expected=1))
                self.assertEqual(b'keep\n', victim.read_bytes())
        self.assertIn('Invalid ownership record', self.cli('uninstall'))
        self.assertEqual(SKILL, self.installed())

    def test_alias_layout_with_tokenmiser_inside_the_target(self):
        shared = self.target / '.agents/skills'
        shared.mkdir(parents=True)
        (self.target / '.claude').mkdir()
        (self.target / '.claude/skills').symlink_to('../.agents/skills')
        inside = shared / 'tokenmiser'
        shutil.move(self.unpopulated(), inside)
        self.cli('install', src=inside)
        self.assertEqual(SKILL, files(shared / 'taskmaster'))
        self.assertTrue((self.target / '.claude/skills').is_symlink())
        self.cli('check', src=inside)
        self.cli('uninstall', src=inside)
        self.assertFalse((shared / 'taskmaster').exists())
        self.assertTrue((inside / 'skills/taskmaster/SKILL.md').is_file())

    def test_upgrade_only_points_at_install(self):
        self.cli('install', '--no-taskmaster')
        out = self.cli('upgrade', src=self.unpopulated())
        self.assertIn('upgrade does not set up the taskmaster skill or command', out)
        self.assertEqual(({}, []), (self.installed(), self.calls()))


class OptOutGuardTests(unittest.TestCase):
    RUNS_INSTALLER = re.compile(r'scripts/install\.py|^\s*(?:import|from) (?:test_)?install\b|[\'"]install\.py[\'"]', re.M)

    def test_every_test_module_that_runs_the_installer_opts_out(self):
        for form in ('import install', '    import install', 'import install as I', 'from install import main', 'import test_install'):
            self.assertRegex(form, self.RUNS_INSTALLER)
        for path in sorted((BASE / 'tests').glob('test_*.py')):
            text = path.read_text(encoding='utf-8')
            if path.name != Path(__file__).name and self.RUNS_INSTALLER.search(text):
                with self.subTest(module=path.name):
                    self.assertIn('\nimport no_taskmaster', text)


if __name__ == '__main__':
    unittest.main()
