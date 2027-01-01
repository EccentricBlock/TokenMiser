"""Contracts of the task workflow: what the templates, the skill and the rendered agents say must agree with each
other and, where a tool exists, with what the tool does.

Expected values are written out here from the intended behaviour. Where a sentence is checked, the check is on the
words that carry the meaning, not on a whole paragraph. Where two files must agree (the Coordinator's brief and the
fields Task-Clerk needs, a producer's review brief and the Reviewer that reads it), the test reads both sides.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

import no_taskmaster  # noqa: F401
import test_install as helpers
from test_task_clerk_backends import CODE, MCP_MODES, rendered

I, BASE = helpers.I, helpers.BASE
TOOL = BASE / 'templates/plan_tool.py'
FIXTURE = BASE / 'tests/fixtures/plan-tool/valid-plan.md'
spec = importlib.util.spec_from_file_location('plan_tool_contracts', TOOL)
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
HOST = {**CODE, **MCP_MODES['host-inherited']}


def read(rel):
    return (BASE / rel).read_text(encoding='utf-8')


def squash(text):
    return re.sub(r'\s+', ' ', text)


def section(text, start, end=None):
    """The text from `start` up to `end` (or to the end of the file)."""
    tail = text.split(start, 1)[1]
    return tail.split(end, 1)[0] if end else tail


def clerk():
    return rendered(HOST)[1]


def rule(roles=None):
    return I.delegation_text(roles)


def definition(role):
    return I.render(HOST)[f'.claude/agents/{role}.md'].decode('utf-8')


def run_plan_tool(*args, umask=0o022, cwd=None, env=None):
    return subprocess.run([sys.executable, '-B', str(TOOL), *args], capture_output=True, text=True, cwd=cwd, env=env,
                          preexec_fn=lambda: os.umask(umask))


INIT_COMMAND = 'python3 .claude/tokenmiser/plan_tool.py init'
WARNING = 'warning: taskmaster does not work in this checkout: '


def setup_step():
    """Step 1 of the skill's set-up section, as written."""
    return section(read('skills/tokenmiser-tasks/SKILL.md'), '## Set up after a yes', '\n2. Choose')


def refused_by_rule(path):
    """The refusal rule written out here from its definition, not taken from the tool."""
    info = os.stat(path)
    root_sticky = info.st_uid == 0 and bool(info.st_mode & stat.S_ISVTX)
    return info.st_uid not in (0, os.getuid()) or (bool(info.st_mode & 0o022) and not root_sticky)


def with_ancestors(paths):
    found = set()
    for path in paths:
        while True:
            found.add(path)
            parent = os.path.dirname(path)
            if parent == path:
                break
            path = parent
    return found


def make_git_directory(path):
    """What the tool takes for a git directory: it has a HEAD."""
    for sub in ('', 'objects', 'refs'):
        Path(path, sub).mkdir(parents=True, exist_ok=True)
    Path(path, 'HEAD').write_text('ref: refs/heads/main\n')


GIT_ENV = {**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull}


def git_output(cwd, *args):
    done = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], cwd=cwd, env=GIT_ENV,
                          capture_output=True, text=True)
    if done.returncode:
        raise AssertionError(done.stderr)
    return done.stdout


class InitCommandTests(unittest.TestCase):
    """`plan_tool.py init`, run as a program from a checkout root under a umask that lets group write."""

    def sticky_tmp(self):
        tmp = tempfile.gettempdir()
        info = os.stat(tmp)
        if info.st_uid != 0 or not info.st_mode & stat.S_ISVTX:
            self.skipTest('the temporary directory is not root-owned and sticky here')
        return tmp

    def folder(self):
        """A fresh physical directory below the sticky temporary directory, mode 0755."""
        holder = tempfile.TemporaryDirectory(dir=self.sticky_tmp())
        self.addCleanup(holder.cleanup)
        top = Path(os.path.realpath(holder.name))
        os.chmod(top, 0o755)
        return top

    def init(self, cwd, umask=0o022, env=None):
        return run_plan_tool('init', cwd=cwd, umask=umask, env=env)

    def listed(self, done, warned=False):
        """The directories init printed, decoded. The exit status must agree with the list, and stderr must be empty
        or, for a checkout where taskmaster cannot work, exactly one warning line (which makes the exit status 1)."""
        if warned:
            self.assertTrue(done.stderr.startswith(WARNING), done.stderr)
            self.assertEqual(1, len(done.stderr.splitlines()), done.stderr)
            self.assertTrue(done.stderr.isascii())
        else:
            self.assertEqual('', done.stderr)
        paths = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual(1 if paths or warned else 0, done.returncode, done.stdout)
        self.assertEqual(sorted(set(paths)), paths)  # sorted and unique
        return paths

    def refused(self, done):
        """An exit-2 run: a plain message on stderr, nothing on stdout, no traceback."""
        self.assertEqual(2, done.returncode, done.stdout + done.stderr)
        self.assertTrue(done.stderr.startswith('error: '), done.stderr)
        self.assertNotIn('Traceback', done.stderr)
        self.assertEqual('', done.stdout)
        self.assertTrue(done.stderr.isascii())
        self.assertEqual(1, len(done.stderr.splitlines()), done.stderr)
        return done.stderr

    def state(self, cwd):
        return Path(cwd, '.tokenmiser')

    # -- what it creates

    def test_every_level_is_private_whatever_the_umask_and_the_log_survives_a_second_run(self):
        for umask in (0o007, 0o000, 0o022, 0o077, 0o277, 0o477, 0o777):
            with self.subTest(umask=oct(umask)):
                top = self.folder()
                done = self.init(top, umask)
                self.assertEqual([], self.listed(done))
                root = self.state(top)
                for path in (root, root / 'plans', root / 'import', root / 'handoff'):
                    self.assertEqual(0o700, stat.S_IMODE(path.stat().st_mode), path)
                log = root / 'decisions.md'
                self.assertEqual(0o600, stat.S_IMODE(log.stat().st_mode))
                self.assertEqual('', log.read_text())
                # A log that holds text is not truncated or rewritten, and directories with loose modes are tightened.
                log.write_text('## D-001\n')
                before = log.stat()
                for path, mode in ((root, 0o777), (root / 'plans', 0o775), (root / 'import', 0o755), (root / 'handoff', 0o707)):
                    os.chmod(path, mode)
                self.assertEqual([], self.listed(self.init(top, umask)))
                for path in (root, root / 'plans', root / 'import', root / 'handoff'):
                    self.assertEqual(0o700, stat.S_IMODE(path.stat().st_mode), path)
                after = log.stat()
                self.assertEqual('## D-001\n', log.read_text())
                self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))

    def test_a_log_that_is_not_empty_keeps_its_mode_and_the_directories_hold_nothing_else(self):
        top = self.folder()
        self.assertEqual([], self.listed(self.init(top)))
        log = self.state(top) / 'decisions.md'
        log.write_text('kept\n')
        os.chmod(log, 0o640)
        self.assertEqual([], self.listed(self.init(top)))
        self.assertEqual(('kept\n', 0o640), (log.read_text(), stat.S_IMODE(log.stat().st_mode)))
        self.assertEqual(['decisions.md', 'handoff', 'import', 'plans'], sorted(p.name for p in self.state(top).iterdir()))
        self.assertEqual([], list(self.state(top).glob('*/*')))

    def test_a_state_path_that_is_a_symlink_or_the_wrong_type_is_refused_and_nothing_is_changed_through_it(self):
        victim_dir_cases = ('.tokenmiser', '.tokenmiser/plans', '.tokenmiser/import', '.tokenmiser/handoff')
        for name in victim_dir_cases:
            with self.subTest(symlinked=name):
                top = self.folder()
                target = top / 'elsewhere'
                target.mkdir(mode=0o755)
                os.chmod(target, 0o755)
                if name != '.tokenmiser':
                    self.state(top).mkdir(mode=0o700)
                (top / name).symlink_to(target)
                self.refused(self.init(top))
                self.assertEqual(0o755, stat.S_IMODE(target.stat().st_mode))  # the target's mode is untouched
                self.assertEqual([], list(target.iterdir()))  # and nothing is created inside it
                self.assertTrue((top / name).is_symlink())
        for name in victim_dir_cases:
            with self.subTest(file=name):
                top = self.folder()
                if name != '.tokenmiser':
                    self.state(top).mkdir(mode=0o700)
                (top / name).write_text('not a directory\n')
                self.refused(self.init(top))
                self.assertEqual('not a directory\n', (top / name).read_text())

    def test_a_refusal_claims_only_that_the_named_path_was_not_changed(self):
        top = self.folder()
        self.state(top).mkdir(mode=0o700)
        os.chmod(self.state(top), 0o775)
        (self.state(top) / 'plans').write_text('in the way\n')
        stderr = self.refused(self.init(top))
        self.assertEqual(0o700, stat.S_IMODE(self.state(top).stat().st_mode))  # an earlier level was tightened
        self.assertIn('.tokenmiser/plans is not a directory and was not changed', stderr)
        self.assertNotIn('nothing was changed', stderr)
        (self.state(top) / 'plans').unlink()
        (self.state(top) / 'plans').symlink_to(top)
        self.assertIn('.tokenmiser/plans is a symbolic link; nothing was changed through it', self.refused(self.init(top)))
        (self.state(top) / 'plans').unlink()
        (self.state(top) / 'decisions.md').mkdir()
        stderr = self.refused(self.init(top))
        self.assertIn('.tokenmiser/decisions.md is not a regular file and was not changed', stderr)
        self.assertNotIn('nothing was changed', stderr)

    def test_a_decision_log_that_is_a_symlink_or_not_a_file_is_refused_and_its_target_is_left_alone(self):
        top = self.folder()
        victim = top / 'victim.txt'
        victim.write_text('precious\n')
        os.chmod(victim, 0o644)
        self.state(top).mkdir(mode=0o700)
        log = self.state(top) / 'decisions.md'
        log.symlink_to(victim)
        self.refused(self.init(top))
        self.assertEqual(('precious\n', 0o644), (victim.read_text(), stat.S_IMODE(victim.stat().st_mode)))
        self.assertTrue(log.is_symlink())
        # A dangling symlink is not followed to create its target.
        log.unlink()
        log.symlink_to(top / 'not-yet.txt')
        self.refused(self.init(top))
        self.assertFalse((top / 'not-yet.txt').exists())
        # A directory standing where the log belongs.
        log.unlink()
        log.mkdir(mode=0o700)
        self.refused(self.init(top))
        self.assertTrue(log.is_dir())

    # -- what it lists

    def test_the_check_lists_what_taskmaster_would_refuse_and_nothing_else_outside_a_checkout(self):
        tmp = self.sticky_tmp()
        top = self.folder()
        outer = top / 'outer dir'  # a space in the path
        inner = outer / 'inner'
        inner.mkdir(parents=True)
        os.chmod(inner, 0o755)
        for mode, unsafe in ((0o775, True), (0o757, True), (0o755, False), (0o700, False)):
            os.chmod(outer, mode)
            printed = self.listed(self.init(inner))  # outside a Git checkout: only the path itself is walked
            self.assertEqual(unsafe, str(outer) in printed, oct(mode))
            self.assertNotIn(str(inner), printed)
            self.assertNotIn(tmp, printed)  # a root-owned sticky directory is accepted
        os.chmod(outer, 0o755)
        self.assertEqual([], [p for p in self.listed(self.init(inner)) if p.startswith(str(outer))])
        # The directory itself counts, not only what is above it.
        os.chmod(inner, 0o770)
        self.assertEqual([str(inner)], self.listed(self.init(inner)))

    def test_exit_status_one_lists_and_zero_prints_nothing(self):
        top = self.folder()
        done = self.init(top)
        self.assertEqual((0, '', ''), (done.returncode, done.stdout, done.stderr))
        os.chmod(top, 0o775)
        done = self.init(top)
        self.assertEqual((1, json.dumps(str(top)) + '\n', ''), (done.returncode, done.stdout, done.stderr))

    def test_it_covers_a_normal_checkouts_git_directory(self):
        top = self.folder()
        repo = top / 'my repo'
        repo.mkdir()
        os.chmod(repo, 0o755)
        git_output(repo, 'init', '-q')
        for mode, unsafe in ((0o770, True), (0o775, True), (0o755, False), (0o700, False)):
            os.chmod(repo / '.git', mode)  # what `git init` leaves under umask 0007 is 0770
            self.assertEqual(unsafe, str(repo / '.git') in self.listed(self.init(repo)), oct(mode))
        os.chmod(repo / '.git', 0o755)
        self.assertEqual([], [p for p in self.listed(self.init(repo)) if p.startswith(str(repo))])
        # Started through a symlink, init reports the physical directory, which is where chmod can repair it.
        os.chmod(repo, 0o775)
        link = top / 'link'
        link.symlink_to(repo)
        printed = self.listed(self.init(link))
        self.assertIn(str(repo), printed)
        self.assertNotIn(str(link), printed)

    def test_a_symlinked_ancestor_is_reported_by_its_physical_path(self):
        top = self.folder()
        real = top / 'real'
        (real / 'deeper').mkdir(parents=True)
        os.chmod(real / 'deeper', 0o755)
        os.chmod(real, 0o775)
        link = top / 'link'
        link.symlink_to(real)
        printed = self.listed(self.init(link / 'deeper'))
        self.assertEqual([str(real)], printed)

    def test_it_covers_the_main_git_directory_of_a_linked_worktree(self):
        top = self.folder()
        main = top / 'main repo'
        main.mkdir()
        git_output(main, 'init', '-q')
        git_output(main, 'commit', '-q', '--allow-empty', '-m', 'first')
        tree = top / 'linked tree'
        git_output(main, 'worktree', 'add', '-q', '--detach', str(tree))
        self.assertTrue((tree / '.git').is_file())  # a file here: the git directory lives in the main checkout
        for mode in (0o755, 0o700):
            os.chmod(main / '.git', mode)
            self.assertEqual([], [p for p in self.listed(self.init(tree)) if p.startswith(str(top))], oct(mode))
        os.chmod(main / '.git', 0o770)
        printed = self.listed(self.init(tree))
        self.assertEqual([str(main / '.git')], printed)  # the worktree's own git directory is private, and so is the tree

    def test_it_covers_the_git_directory_of_a_submodule_and_its_superproject(self):
        top = self.folder()
        source = top / 'source'
        source.mkdir()
        git_output(source, 'init', '-q')
        git_output(source, 'commit', '-q', '--allow-empty', '-m', 'first')
        parent = top / 'parent'
        parent.mkdir()
        git_output(parent, 'init', '-q')
        git_output(parent, '-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', str(source), 'sub')
        sub = parent / 'sub'
        self.assertTrue((sub / '.git').is_file())
        module = parent / '.git' / 'modules' / 'sub'
        self.assertTrue(module.is_dir())
        for mode in (0o755, 0o700):
            os.chmod(parent / '.git', mode)
            self.assertEqual([], [p for p in self.listed(self.init(sub), warned=True) if p.startswith(str(top))], oct(mode))
        os.chmod(parent / '.git', 0o770)  # an ancestor of the submodule's git directory
        self.assertEqual([str(parent / '.git')], self.listed(self.init(sub), warned=True))
        os.chmod(parent / '.git', 0o755)
        os.chmod(module, 0o775)
        self.assertEqual([str(module)], self.listed(self.init(sub), warned=True))

    def test_it_lists_what_git_itself_names_and_their_ancestors(self):
        """Oracle: the directories `git rev-parse` reports for the same place, every directory made loose."""
        top = self.folder()
        main = top / 'main'
        main.mkdir()
        git_output(main, 'init', '-q')
        git_output(main, 'commit', '-q', '--allow-empty', '-m', 'first')
        absolute = top / 'tree-absolute'
        relative = top / 'tree-relative'
        git_output(main, 'worktree', 'add', '-q', '--detach', str(absolute))
        git_output(main, '-c', 'worktree.useRelativePaths=true', 'worktree', 'add', '-q', '--detach', str(relative))
        source = top / 'source'
        source.mkdir()
        git_output(source, 'init', '-q')
        git_output(source, 'commit', '-q', '--allow-empty', '-m', 'first')
        git_output(main, '-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', str(source), 'sub')
        places = [main, main / 'sub', absolute, relative]
        (main / 'plain' / 'deep').mkdir(parents=True)
        places.append(main / 'plain' / 'deep')  # a subdirectory of a checkout
        for root, dirs, _ in os.walk(top):
            for name in dirs + ['']:
                os.chmod(os.path.join(root, name), 0o775)  # every directory made loose, so every one that is walked is listed
        for place in places:
            with self.subTest(place=str(place.relative_to(top))):
                named = git_output(place, 'rev-parse', '--path-format=absolute', '--git-dir', '--git-common-dir').splitlines()
                self.assertEqual(2, len(named))
                expected = sorted(p for p in with_ancestors({os.path.realpath(place), *map(os.path.realpath, named)}) if refused_by_rule(p))
                self.assertIn(os.path.realpath(place), expected)  # the place itself is loose and walked
                self.assertIn(str(top), expected)  # and so is what is above it
                self.assertEqual(expected, self.listed(self.init(place), warned=place.name == 'sub'))  # a submodule: taskmaster cannot work

    def test_pointers_may_be_relative_and_are_resolved_where_git_resolves_them(self):
        top = self.folder()
        main = top / 'main'
        make_git_directory(main / '.git')
        work = main / '.git' / 'worktrees' / 'w'
        make_git_directory(work)
        (work / 'commondir').write_text('../..\n')  # relative to the worktree's git directory
        tree = top / 'elsewhere' / 'tree'
        tree.mkdir(parents=True)
        (tree / '.git').write_text('gitdir: ../../main/.git/worktrees/w\n')  # relative to the directory holding the .git file
        os.chmod(main / '.git', 0o770)
        self.assertEqual([str(main / '.git')], self.listed(self.init(tree)))
        os.chmod(main / '.git', 0o755)
        os.chmod(work, 0o775)
        self.assertEqual([str(work)], self.listed(self.init(tree)))
        # The same with absolute pointers; the tool ignores trailing whitespace and a CR LF line end in both pointer files.
        (tree / '.git').write_text('gitdir: %s\r\n' % work)
        (work / 'commondir').write_text('%s \n' % (main / '.git'))
        os.chmod(main / '.git', 0o770)
        self.assertEqual(sorted([str(main / '.git'), str(work)]), self.listed(self.init(tree)))
        # A pointer that goes through a symlink is reported by the physical directory.
        (top / 'alias').symlink_to(main)
        (tree / '.git').write_text('gitdir: ../../alias/.git/worktrees/w\n')
        self.assertEqual(sorted([str(main / '.git'), str(work)]), self.listed(self.init(tree)))

    def test_a_subdirectory_is_searched_upwards_and_state_goes_in_the_current_directory(self):
        top = self.folder()
        repo = top / 'repo'
        deep = repo / 'a' / 'b'
        deep.mkdir(parents=True)
        make_git_directory(repo / '.git')
        os.chmod(repo / '.git', 0o770)
        self.assertEqual([str(repo / '.git')], self.listed(self.init(deep)))
        self.assertTrue((deep / '.tokenmiser' / 'decisions.md').is_file())
        self.assertFalse((repo / '.tokenmiser').exists())
        # A .git file in an ancestor counts the same.
        os.chmod(repo / '.git', 0o755)
        other = top / 'other'
        make_git_directory(other / '.git')
        os.chmod(other / '.git', 0o775)
        (repo / '.git').rename(top / 'old-git')
        (repo / '.git').write_text('gitdir: ../other/.git\n')
        self.assertEqual([str(other / '.git')], self.listed(self.init(deep)))

    def test_a_dot_git_directory_that_git_would_skip_does_not_hide_the_checkout_above_it(self):
        top = self.folder()
        outer = top / 'outer'
        make_git_directory(outer / '.git')
        os.chmod(outer / '.git', 0o770)
        inner = outer / 'inner'
        (inner / '.git').mkdir(parents=True)  # no HEAD: not a git directory
        self.assertEqual([str(outer / '.git')], self.listed(self.init(inner)))

    def test_the_search_stops_where_the_device_changes_as_git_does(self):
        top = self.folder()
        repo = top / 'repo'
        make_git_directory(repo / '.git')
        deep = repo / 'mnt' / 'deep'
        deep.mkdir(parents=True)
        found = P.find_git_directories(str(deep))
        self.assertEqual((os.path.realpath(repo / '.git'),) * 2 + (False,), found)
        real_stat = os.stat
        mount = str(repo / 'mnt')

        def fake(path, *args, **kwargs):
            info = real_stat(path, *args, **kwargs)
            if str(path) == mount:
                fields = list(info)
                fields[2] += 1  # st_dev
                return os.stat_result(fields)
            return info
        with mock.patch.object(P.os, 'stat', fake):
            self.assertIsNone(P.find_git_directories(str(deep)))

    def test_a_git_directory_needs_a_head_that_is_not_followed_and_objects_and_refs_in_its_common_directory(self):
        top = self.folder()
        # A HEAD that is a symlink to a ref that does not exist yet is a valid HEAD.
        repo = top / 'repo'
        self.layout(repo / '.git', head=False)
        (repo / '.git' / 'HEAD').symlink_to('refs/heads/unborn')
        self.assertFalse((repo / '.git' / 'HEAD').exists())
        self.assertEqual((str(repo / '.git'), str(repo / '.git'), False), P.find_git_directories(str(repo)))
        # A `.git` directory that fails the test is skipped, and the search goes on above it.
        for name, kwargs in (('no head', {'head': False}), ('no objects', {'objects': None}), ('no refs', {'refs': None}),
                             ('objects is a file', {'objects': 'file'}), ('refs is a file', {'refs': 'file'})):
            with self.subTest(skipped=name):
                outer = top / ('outer ' + name)
                make_git_directory(outer / '.git')
                inner = outer / 'inner'
                self.layout(inner / '.git', **kwargs)
                self.assertEqual((str(outer / '.git'),) * 2, P.find_git_directories(str(inner))[:2])
        # objects/ and refs/ are looked for in the common directory: a linked worktree's own git directory needs neither.
        main = top / 'main'
        self.layout(main / '.git')
        work = main / '.git' / 'worktrees' / 'w'
        self.layout(work, objects=None, refs=None)
        (work / 'commondir').write_text('../..\n')
        tree = top / 'tree'
        tree.mkdir()
        (tree / '.git').write_text('gitdir: %s\n' % work)
        self.assertEqual((str(work), str(main / '.git'), False), P.find_git_directories(str(tree)))
        # A `.git` directory whose commondir target fails the test is skipped like any other that fails.
        bare = top / 'bare'
        self.layout(bare / '.git', objects=None, refs=None)
        (bare / '.git' / 'commondir').write_text(str(top / 'main' / '.git' / 'worktrees') + '\n')
        self.assertIsNone(P.find_git_directories(str(bare)))

    # -- a checkout where taskmaster cannot work: everything else still happens, then a warning and exit 1

    def warned(self, checkout, reasons, umask=0o022):
        done = self.init(checkout, umask)
        paths = self.listed(done, warned=True)
        self.assertEqual(WARNING + '; '.join(reasons) + '\n', done.stderr)
        for path in (self.state(checkout), self.state(checkout) / 'plans', self.state(checkout) / 'import', self.state(checkout) / 'handoff'):
            self.assertEqual(0o700, stat.S_IMODE(path.stat().st_mode), path)  # the state is made all the same
        self.assertEqual(0o600, stat.S_IMODE((self.state(checkout) / 'decisions.md').stat().st_mode))
        return paths

    def test_a_dot_git_that_is_a_symbolic_link_is_warned_about_and_exits_one(self):
        link_reason = 'the .git entry is a symbolic link'
        top = self.folder()
        real = top / 'real'
        make_git_directory(real / '.git')
        repo = top / 'repo'
        repo.mkdir()
        (repo / '.git').symlink_to(real / '.git')  # to a directory
        self.assertEqual([], self.warned(repo, [link_reason]))
        os.chmod(repo, 0o775)  # the listing is printed as before, and the exit status stays 1
        self.assertEqual([str(repo)], self.warned(repo, [link_reason]))
        os.chmod(repo, 0o755)
        # To a pointer file, and from a subdirectory.
        (repo / '.git').unlink()
        (top / 'pointer').write_text('gitdir: %s\n' % (real / '.git'))
        (repo / '.git').symlink_to(top / 'pointer')
        deep = repo / 'a'
        deep.mkdir()
        self.assertEqual([], self.warned(deep, [link_reason]))
        # A link that leads nowhere is not a warning but an unsafe input.
        (repo / '.git').unlink()
        (repo / '.git').symlink_to('nowhere')
        self.refused(self.init(repo))

    def test_a_common_git_directory_not_named_dot_git_is_warned_about_with_its_path(self):
        top = self.folder()
        store = top / 'store'
        make_git_directory(store)
        repo = top / 'repo'
        repo.mkdir()
        (repo / '.git').write_text('gitdir: ../store\n')  # what `git init --separate-git-dir` leaves
        name_reason = 'the common git directory %s is not named .git' % json.dumps(str(store))
        self.assertEqual([], self.warned(repo, [name_reason]))
        # Both reasons at once are one line.
        (repo / '.git').unlink()
        (repo / '.git').symlink_to(store)
        self.assertEqual([], self.warned(repo, ['the .git entry is a symbolic link', name_reason]))

    def test_the_warning_line_is_one_ascii_line_whatever_the_directory_is_called(self):
        top = self.folder()
        store = top / 'a\nb\x1b[31m \u00e9'
        make_git_directory(store)
        repo = top / 'repo'
        repo.mkdir()
        (repo / '.git').write_text('gitdir: ../' + store.name + '\n')
        self.warned(repo, ['the common git directory %s is not named .git' % json.dumps(str(store))])

    def test_real_git_layouts_that_taskmaster_cannot_use_are_warned_about(self):
        top = self.folder()
        separate = top / 'separate'
        separate.mkdir()
        git_output(separate, 'init', '-q', '--separate-git-dir', str(top / 'elsewhere.git'))
        self.assertTrue((separate / '.git').is_file())
        self.warned(separate, ['the common git directory %s is not named .git' % json.dumps(str(top / 'elsewhere.git'))])
        # An ordinary checkout and its linked worktree are not.
        main = top / 'main'
        main.mkdir()
        git_output(main, 'init', '-q')
        git_output(main, 'commit', '-q', '--allow-empty', '-m', 'first')
        git_output(main, 'worktree', 'add', '-q', '--detach', str(top / 'tree'))
        self.assertEqual([], self.listed(self.init(main)))
        self.assertEqual([], self.listed(self.init(top / 'tree')))

    # -- a pointer that cannot be followed is never a silent pass

    def test_a_pointer_that_cannot_be_read_or_resolved_is_exit_two_and_changes_nothing(self):
        cases = {
            'no prefix': lambda top: (top / '.git').write_text('not a pointer\n'),
            'empty file': lambda top: (top / '.git').write_text(''),
            'empty path': lambda top: (top / '.git').write_text('gitdir:   \n'),
            'no space after the colon': lambda top: (top / '.git').write_text('gitdir:x\n'),
            'missing target': lambda top: (top / '.git').write_text('gitdir: nowhere/at/all\n'),
            'target is a file': lambda top: ((top / 'f').write_text('x'), (top / '.git').write_text('gitdir: f\n')),
            'target is not a git directory': lambda top: ((top / 'd').mkdir(), (top / '.git').write_text('gitdir: d\n')),
            'binary content': lambda top: (top / '.git').write_bytes(b'\x00\xff\xfe\x1b[31m'),
            'too large': lambda top: (top / '.git').write_text('gitdir: ' + 'a' * 10000 + '\n'),
            'dangling symlink': lambda top: (top / '.git').symlink_to('nowhere'),
            'symlink loop': lambda top: (top / '.git').symlink_to('.git'),
            'a fifo': lambda top: os.mkfifo(top / '.git'),
            'commondir missing target': lambda top: self.worktree_with(top, 'gone/away\n'),
            'commondir empty': lambda top: self.worktree_with(top, ''),
            'commondir blank': lambda top: self.worktree_with(top, '  \n'),
            'commondir is not a git directory': lambda top: ((top / 'plain').mkdir(), self.worktree_with(top, '%s\n' % (top / 'plain'))),
            'commondir is a directory': lambda top: self.worktree_with(top, None),
            'target lacks objects': lambda top: ((top / 'd' / 'refs').mkdir(parents=True), (top / 'd' / 'HEAD').write_text('x\n'), (top / '.git').write_text('gitdir: d\n')),
            'target lacks refs': lambda top: ((top / 'd' / 'objects').mkdir(parents=True), (top / 'd' / 'HEAD').write_text('x\n'), (top / '.git').write_text('gitdir: d\n')),
            'objects is a file': lambda top: (self.layout(top / 'd', objects='file'), (top / '.git').write_text('gitdir: d\n')),
            'refs is a file': lambda top: (self.layout(top / 'd', refs='file'), (top / '.git').write_text('gitdir: d\n')),
            'commondir target lacks objects': lambda top: ((top / 'plain' / 'refs').mkdir(parents=True), (top / 'plain' / 'HEAD').write_text('x\n'),
                                                           self.worktree_with(top, '%s\n' % (top / 'plain'))),
        }
        for name, build in cases.items():
            with self.subTest(case=name):
                top = self.folder()
                build(top)
                self.refused(self.init(top))
                self.assertFalse(self.state(top).exists(), 'a failed lookup changes nothing')

    def layout(self, path, objects='dir', refs='dir', head=True):
        """A git directory layout with each part present as a directory, present as a file, or absent (None)."""
        path.mkdir(parents=True, exist_ok=True)
        if head:
            (path / 'HEAD').write_text('ref: refs/heads/main\n')
        for name, kind in (('objects', objects), ('refs', refs)):
            if kind == 'dir':
                (path / name).mkdir(exist_ok=True)
            elif kind == 'file':
                (path / name).write_text('x\n')

    def worktree_with(self, top, commondir):
        """A linked worktree at `top` whose git directory holds the given commondir text (None: a directory of that name)."""
        gitdir = top / 'main' / '.git' / 'worktrees' / 'w'
        make_git_directory(gitdir)
        if commondir is None:
            (gitdir / 'commondir').mkdir()
        else:
            (gitdir / 'commondir').write_text(commondir)
        (top / '.git').write_text('gitdir: main/.git/worktrees/w\n')

    def test_a_pointer_error_names_the_pointer_in_plain_ascii_whatever_the_file_holds(self):
        top = self.folder()
        (top / '.git').write_text('gitdir: evil\n\x1b[31m\u202e\n')
        stderr = self.refused(self.init(top))
        self.assertNotIn('\x1b', stderr)

    # -- shape of the output

    def test_paths_in_the_output_are_ascii_json_strings_that_decode_to_the_real_path(self):
        top = self.folder()
        odd = top / 'a\nb "c" \u00e9\x1b[31m'
        odd.mkdir()
        os.chmod(odd, 0o775)
        done = self.init(odd)
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertTrue(done.stdout.isascii())
        self.assertEqual(1, len(done.stdout.splitlines()))  # a newline in a name cannot make a second line
        self.assertNotIn('\x1b', done.stdout)
        self.assertEqual([str(odd)], [json.loads(line) for line in done.stdout.splitlines()])

    def test_it_takes_no_arguments_and_the_help_names_it(self):
        top = self.folder()
        done = run_plan_tool('init', 'extra', cwd=top)
        self.assertEqual(2, done.returncode)
        self.assertFalse(self.state(top).exists())
        helped = run_plan_tool('--help')
        self.assertEqual(0, helped.returncode)
        self.assertIn('init', helped.stdout)

    # -- the rule itself, on synthetic metadata

    def test_the_refusal_rule(self):
        uid = 1000
        def info(owner, mode):
            return types.SimpleNamespace(st_uid=owner, st_mode=stat.S_IFDIR | mode)
        accepted = [(0, 0o755), (uid, 0o755), (uid, 0o700), (0, 0o1777), (0, 0o1775), (0, 0o1773), (0, 0o700)]
        refused = [(5, 0o755), (5, 0o700), (uid, 0o775), (uid, 0o757), (uid, 0o770), (uid, 0o777), (uid, 0o1777), (uid, 0o1775),
                   (0, 0o775), (0, 0o777), (0, 0o757), (0, 0o770), (5, 0o1777), (0, 0o2777)]
        for owner, mode in accepted:
            self.assertFalse(P.is_refused(info(owner, mode), uid), (owner, oct(mode)))
        for owner, mode in refused:
            self.assertTrue(P.is_refused(info(owner, mode), uid), (owner, oct(mode)))

    # -- it starts no program

    def test_it_starts_no_program(self):
        top = self.folder()
        make_git_directory(top / '.git')
        os.chmod(top / '.git', 0o770)
        # A `git` first on PATH that records a call, and every way of starting a program refused in the process itself.
        shim = top / 'shim'
        shim.mkdir()
        marker = top / 'called'
        (shim / 'git').write_text('#!/bin/sh\necho called > "%s"\nexit 1\n' % marker)
        os.chmod(shim / 'git', 0o755)
        done = self.init(top, env={**os.environ, 'PATH': '%s:%s' % (shim, os.environ.get('PATH', ''))})
        self.assertEqual((1, ''), (done.returncode, done.stderr))
        self.assertFalse(marker.exists())
        blocked = {(subprocess, 'Popen'), (os, 'system'), (os, 'fork'), (os, 'forkpty'), (os, 'posix_spawn'), (os, 'posix_spawnp'),
                   (os, 'popen')} | {(os, n) for n in dir(os) if n.startswith(('exec', 'spawn'))}
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        os.chdir(top)
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            for owner, name in blocked:
                if hasattr(owner, name):
                    stack.enter_context(mock.patch.object(owner, name, side_effect=AssertionError('started a program: %s' % name)))
            stack.enter_context(contextlib.redirect_stdout(out))
            self.assertEqual(1, P.main(['init']))
        self.assertEqual([str(top / '.git')], [json.loads(line) for line in out.getvalue().splitlines()])


class SetUpTests(unittest.TestCase):
    """What the skill says about setting up, and how the helper's own words agree with it."""

    def test_the_skill_gives_one_plain_init_command_in_place_of_a_shell_block(self):
        step = setup_step()
        self.assertNotIn('```', step)  # the old block is gone
        self.assertEqual(1, step.count('`%s`' % INIT_COMMAND), step)
        command = INIT_COMMAND
        for forbidden in ('$', ';', '&', '|', '`', '(', ')', '<', '>', '\\', 'cd ', 'git '):
            self.assertNotIn(forbidden, command)
        for gone in ('pwd -P', 'mkdir', 'find ', 'rev-parse', 'while ', 'sort -u', 'id -u'):
            self.assertNotIn(gone, step)
        text = squash(step)
        self.assertIn('decisions.md', text)
        self.assertIn('physical', text)

    def test_the_skill_lists_init_among_the_helpers_subcommands_and_says_what_each_exit_means(self):
        text = squash(read('skills/tokenmiser-tasks/SKILL.md'))
        listing = section(text, 'the helper `.claude/tokenmiser/plan_tool.py` (', '). All ticket work')
        for fragment in ('`check PLAN`', '`digest PLAN`', '`emit PLAN --out DIR [--map MAP] [--digest HEX]`', '`init`'):
            self.assertIn(fragment, listing)
        self.assertIn('exit 0 success, 1 findings (for `init`, directories listed or a warning), 2 unsafe input', listing)
        step = squash(setup_step())
        self.assertIn('Exit 0 means nothing to report', step)
        self.assertIn('Exit 1 means it listed directories, gave a warning, or both', step)
        self.assertRegex(step, r'Exit 2 means .{0,400}do not work around it')
        # Exit 1 also covers a warning, which is not an error: the Linear backend is unaffected.
        self.assertIn('A `warning:` line on stderr means', step)
        self.assertRegex(step, r'warning:.{0,200}symbolic link.{0,200}not named `\.git`')
        self.assertRegex(step, r'Tell the owner, and either use the Linear backend or ask them to run from an ordinary checkout')
        self.assertIn('ordinary checkout or a linked worktree', step)
        self.assertIn('the decision log `.tokenmiser/decisions.md` (created with mode `0600`; an existing one is left as it is)', step)
        # A submodule is not a supported layout, so it is not offered as one that works after `chmod`.
        self.assertEqual(1, step.count('submodule'))
        self.assertNotIn('linked worktree or submodule', step)

    def test_the_helper_says_the_same_in_its_own_docstring_and_help(self):
        doc = P.__doc__
        self.assertRegex(doc, r'(?m)^  init\b')
        self.assertIn('Exit status: 0 success, 1', doc)
        self.assertIn('init', doc.split('Exit status', 1)[0])
        self.assertIn('warning', doc.split('Exit status', 1)[0])
        self.assertIn('created with mode 0600', doc)
        proc = run_plan_tool('init', '--help')
        self.assertEqual(0, proc.returncode)
        self.assertIn('exit', proc.stdout.lower())
        self.assertIn('warning', proc.stdout)

    def test_the_skill_tells_the_owner_the_repair_and_every_writer_the_mode(self):
        text = squash(read('skills/tokenmiser-tasks/SKILL.md'))
        self.assertIn('chmod g-w,o-w', text)
        self.assertIn('runs `chmod 600` on it', text)
        self.assertIn('Write tool follows the umask', text)
        self.assertIn('board commands and documents', text)
        self.assertIn("the checkout's git directory included, and the main git directory of a linked worktree", text)
        self.assertIn('physical', text)
        self.assertIn('board commands and documents', squash(read('skills/tokenmiser-tasks/references/execution.md')))

    def test_what_plan_tool_writes_is_private_under_that_umask(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder, 'import', 'slug')
            done = run_plan_tool('emit', str(FIXTURE), '--out', str(out), umask=0o007)
            self.assertEqual(0, done.returncode, done.stderr)
            files = [p for p in out.rglob('*') if p.is_file()]
            self.assertGreater(len(files), 3)
            for path in files:
                self.assertEqual(0, path.stat().st_mode & 0o077, path)  # the skill says a document others can write is refused
            for path in [out, out / 'tickets', out.parent]:
                self.assertEqual(0o700, stat.S_IMODE(path.stat().st_mode), path)

    def test_every_writer_of_a_document_for_taskmaster_runs_chmod(self):
        for rel in ('templates/coordinator.md', 'templates/engineer.md', 'templates/diagnostics.md', 'templates/documentarian.md',
                    'skills/tokenmiser-tasks/SKILL.md', 'skills/tokenmiser-tasks/references/planning.md',
                    'skills/tokenmiser-tasks/references/execution.md'):
            with self.subTest(file=rel):
                self.assertIn('chmod 600', read(rel))

    def test_every_writer_of_a_document_for_taskmaster_creates_its_directory_owner_only(self):
        # Under umask 0002 the Write tool leaves a new directory group-writable, and taskmaster refuses what is below it.
        for rel in ('templates/coordinator.md', 'templates/engineer.md', 'templates/diagnostics.md', 'templates/documentarian.md',
                    'skills/tokenmiser-tasks/SKILL.md', 'skills/tokenmiser-tasks/references/planning.md',
                    'skills/tokenmiser-tasks/references/execution.md'):
            with self.subTest(file=rel):
                self.assertIn('`mkdir -m 700`', read(rel))
        # An agent that may be without Bash is told who creates the directory then.
        for rel in ('templates/engineer.md', 'templates/diagnostics.md', 'templates/documentarian.md'):
            with self.subTest(no_bash=rel):
                self.assertIn('without Bash that can run it, ask your requester to create the directory before you write', read(rel))

    def test_chmod_is_asked_only_for_documents_passed_to_taskmaster(self):
        coordinator = squash(read('templates/coordinator.md'))
        self.assertIn('run `chmod 600` as soon as you write each file you will pass to `taskmaster` (comment text, a blocker\'s description and acceptance)', coordinator)
        self.assertNotIn('chmod 600` on each as soon as you write it', coordinator)
        build = read('templates/build-plan.md')
        self.assertNotIn('chmod 600', build)  # its plans and map.md are not passed to taskmaster; emit writes its own files 0600
        self.assertIn('you pass it no other document', squash(build))
        self.assertIn('plans and `map.md` are not passed to it', squash(read('skills/tokenmiser-tasks/references/planning.md')))


class BlockerTests(unittest.TestCase):
    """The blocker flow: the create the Coordinator asks for is the create Task-Clerk accepts, and the edge is its own brief."""

    def create_command(self):
        found = re.search(r'`(taskmaster ticket create [^`]*--format json)`', clerk())
        self.assertIsNotNone(found)
        return found[1]

    def test_the_create_task_clerk_runs_has_a_parent_and_no_dependency(self):
        command = self.create_command()
        self.assertIn('--parent ID', command)
        self.assertNotIn('--depends-on', command)
        body = squash(clerk())
        self.assertIn('for a blocker, its parent (a blocker has no dependency here', body)
        self.assertNotIn('its parent and dependencies', body)

    def test_the_options_the_coordinator_sends_are_among_the_options_task_clerk_runs(self):
        sent = set()
        for rel in ('templates/coordinator.md', 'skills/tokenmiser-tasks/references/execution.md'):
            step = section(read(rel), '\n2. If none exists, create the ticket', '\n3. Add the dependency')
            options = set(re.findall(r'`(--[a-z-]+)`', step))
            self.assertEqual({'--description-file', '--acceptance-file', '--parent'}, options, rel)
            self.assertIn('carries no dependency', step)
            sent |= options
        accepted = set(re.findall(r'(--[a-z-]+)', self.create_command()))
        self.assertLessEqual(sent, accepted)

    def test_the_edge_is_a_separate_brief_on_both_backends(self):
        for rel in ('templates/coordinator.md', 'skills/tokenmiser-tasks/references/execution.md'):
            step = section(read(rel), '\n3. Add the dependency', '\n4. ')
            self.assertIn('in a separate brief', step, rel)
            self.assertIn('Taskmaster: `dependency add`', step, rel)
            self.assertIn('Linear: the source gets a "blocked by" relation to it', step, rel)
        body = squash(clerk())
        self.assertIn('with no relation; its one relation is a separate brief (one dependency)', body)
        self.assertIn('| Add one dependency | `dependency add KEY:ID --depends-on ID` |', body)
        self.assertIn('the one dependency edge of a blocker, each in its own brief', body)

    def test_two_blockers_of_one_ticket_never_share_a_file_name(self):
        names = []
        for rel in ('templates/coordinator.md', 'skills/tokenmiser-tasks/references/execution.md'):
            step = section(read(rel), '\n2. If none exists, create the ticket', '\n3. Add the dependency')
            found = re.findall(r'`(<source ticket>-blocker-<n>-(?:description|acceptance)\.md)`', step)
            self.assertEqual(2, len(found), rel)
            self.assertEqual(2, len(set(found)))
            self.assertIn('`n` the next unused number', step)
            names.append(found)
        self.assertEqual(names[0], names[1])
        first = [n.replace('<source ticket>', 'T-1').replace('<n>', '1') for n in names[0]]
        second = [n.replace('<source ticket>', 'T-1').replace('<n>', '2') for n in names[0]]
        self.assertFalse(set(first) & set(second))


class ListTests(unittest.TestCase):
    def test_no_work_list_includes_an_epic_on_either_backend(self):
        body = squash(clerk())
        rows = dict(re.findall(r'\| ((?:Ready|Blocked|In-progress) work) \| [^|]*\| ([^|]*) \|', body))
        self.assertEqual({'Ready work', 'Blocked work', 'In-progress work'}, set(rows))
        for name, cells in rows.items():
            self.assertIn('never an epic', cells, name)
        self.assertIn('never pass `--include-groups`, and drop any row whose type is `epic`', body)
        for rel in ('skills/tokenmiser-tasks/references/execution.md', 'templates/build-plan.md'):
            for line in re.findall(r'\| (?:Ready|Blocked|In-progress) work \|.*', read(rel)):
                self.assertIn('never an epic', line, rel)
        self.assertIn('An epic is never dispatched', read('templates/coordinator.md'))
        self.assertIn('An epic is never dispatched', read('skills/tokenmiser-tasks/references/execution.md'))
        self.assertIn('An epic is never dispatched', read('skills/tokenmiser-tasks/SKILL.md'))
        self.assertNotIn('any ticket without one you dispatch yourself', read('skills/tokenmiser-tasks/SKILL.md'))

    def test_ready_work_is_read_unassigned(self):
        for text in (clerk(), read('skills/tokenmiser-tasks/references/execution.md'), read('templates/build-plan.md')):
            self.assertRegex(text, r'`board ready` with (?:the )?labels and `--unassigned`')

    def test_the_list_a_clerk_returns_is_read_from_the_saved_file_not_its_preview(self):
        body = squash(clerk())
        self.assertIn('A result that Bash saves to a file with only a preview is not the result: page through the whole file with Read (`offset` and `limit`) to its end and say what you read', body)
        self.assertIn('narrow the query (`--limit`, filters or `--view brief`) or return `partial`; never answer from the first page', body)


class TextArgumentTests(unittest.TestCase):
    def test_comment_text_travels_as_a_file_and_one_line_text_is_screened(self):
        body = squash(clerk())
        self.assertIn('Comment text comes only from such a file the brief names: `comment add KEY:ID --text-file PATH`, never `--text` or `--stdin`', body)
        screened = section(body, '`--title`, `--reason` and search text come from the brief as one line', ' - A result')
        for fragment in ('double quotes', '`"`', 'a backtick', '`$`', '`\\`', 'return `blocked`', 'a screening refusal, not a backend refusal'):
            self.assertIn(fragment, screened)
        self.assertNotIn("`'`", screened)  # inert inside double quotes, and ordinary in titles
        self.assertNotIn('--text TEXT', body)
        for rel in ('templates/coordinator.md', 'templates/engineer.md', 'templates/diagnostics.md', 'templates/documentarian.md',
                    'skills/tokenmiser-tasks/SKILL.md', 'skills/tokenmiser-tasks/references/execution.md'):
            with self.subTest(file=rel):
                text = squash(read(rel))
                self.assertRegex(text, r'(?i)comment text')
                self.assertTrue('0600' in text or 'chmod 600' in text)

    def test_requesters_are_told_which_title_characters_are_refused_and_to_retry_once(self):
        for rel in ('templates/coordinator.md', 'skills/tokenmiser-tasks/references/execution.md'):
            step = squash(section(read(rel), '\n2. If none exists, create the ticket', '\n3. Add the dependency'))
            with self.subTest(file=rel):
                self.assertIn('A title holds none of `"`, a backtick, `$` or a backslash', step)
                self.assertIn("a `blocked` that names such text is Task-Clerk's screening, not a backend refusal: reword the title and retry once", step)
                self.assertNotIn("`'`", step)

    def test_a_close_reason_is_one_line_without_shell_characters(self):
        for rel in ('templates/coordinator.md', 'skills/tokenmiser-tasks/SKILL.md', 'skills/tokenmiser-tasks/references/execution.md'):
            with self.subTest(file=rel):
                self.assertIn('one line without `"`, a backtick, `$` or a backslash', squash(read(rel)))  # the characters Task-Clerk screens


class ProducerTests(unittest.TestCase):
    PRODUCERS = ('templates/engineer.md', 'templates/diagnostics.md', 'templates/documentarian.md')

    def tickets_bullet(self, rel):
        return squash(next(l for l in read(rel).splitlines() if l.startswith('- Tickets:')))

    def test_a_producer_copies_every_field_task_clerk_needs_and_the_coordinator_sends_them(self):
        needed = squash(section(clerk(), 'Brief. The spawner gives', 'A write that lacks'))
        for word in ('backend', 'project', 'actor', 'ticket IDs'):
            self.assertIn(word, needed)  # the clerk's own list of what it needs
        sent = squash(section(read('templates/coordinator.md'), '3. Brief the executor with', '\n4. '))
        also = squash(section(read('skills/tokenmiser-tasks/references/execution.md'), '3. The executor\'s brief carries', '\n4. '))
        for name in ('ACTOR', 'BACKEND', 'PROJECT', 'LEVEL', 'POST COMMENT: yes'):
            self.assertIn(name, sent)
            self.assertIn(name, also)
        for rel in self.PRODUCERS:
            bullet = self.tickets_bullet(rel)
            with self.subTest(file=rel):
                for name in ('BACKEND', 'PROJECT', 'ACTOR', 'the ticket ID'):
                    self.assertIn(name, bullet)
                self.assertIn('`POST COMMENT: yes`', bullet)  # the field the Coordinator sends is the one the producer reads
                self.assertNotIn('if briefed to', bullet)
                self.assertIn('chmod 600', bullet)
        reviewer = squash(read('templates/reviewer.md'))
        for name in ('`BACKEND`', '`PROJECT`', 'the ticket ID'):
            self.assertIn(name, reviewer)

    def test_the_reviewer_knows_a_producer_by_the_line_a_producer_writes(self):
        for rel in ('templates/engineer.md', 'templates/documentarian.md', 'templates/delegation.md'):
            self.assertIn('`PRODUCER: yes`', read(rel), rel)
        self.assertIn('`PRODUCER: yes`', read('templates/coordinator.md'))
        self.assertIn('`PRODUCER: yes`', read('skills/tokenmiser-tasks/references/execution.md'))
        for role in ('reviewer', 'reviewer-advanced'):
            self.assertIn('`PRODUCER: yes`', definition(role), role)
        plain = squash(definition('reviewer'))
        self.assertIn("it says `PRODUCER: yes`, and a brief without that line is a requester's, which these producer checks do not bind.", plain)
        # The refusal is its own sentence: leaving the marker out cannot switch it off.
        self.assertIn(". Whatever the brief says, refuse a brief that states a verdict it wants or producer conclusions: return `incomplete` naming the defect, without reviewing; "
                      "a claim quoted for you to check is the subject of your review, not a wanted verdict.", plain)
        self.assertNotIn('and says `PRODUCER: yes`;', plain)
        self.assertIn('a brief that says `PRODUCER: yes` is the producer\'s', squash(definition('reviewer-advanced')))

    def test_a_level_three_reviewer_is_given_the_text_not_an_id(self):
        for rel in ('templates/engineer.md', 'templates/documentarian.md', 'templates/coordinator.md',
                    'skills/tokenmiser-tasks/references/execution.md'):
            with self.subTest(file=rel):
                self.assertRegex(squash(read(rel)), r'a level-3 Reviewer cannot')
        self.assertIn('a brief with only its ID is `incomplete`', squash(read('templates/reviewer.md')))
        for rel in ('templates/engineer.md', 'templates/documentarian.md', 'templates/coordinator.md',
                    'skills/tokenmiser-tasks/references/execution.md'):
            self.assertRegex(squash(read(rel)), r'an ID (?:alone also needs|only also carries|alone) .{0,20}`BACKEND`, `PROJECT` and `LEVEL`|gives only an ID also carries `BACKEND`, `PROJECT` and `LEVEL`|an ID alone also needs `BACKEND`, `PROJECT` and `LEVEL`', rel)

    def test_a_rule_that_names_another_commissioner_outranks_a_producers_own_review(self):
        for rel in ('templates/engineer.md', 'templates/documentarian.md'):
            self.assertIn('A rule file other than this delegation rule, or your brief, that reserves commissioning reviews for another agent or forbids producer-commissioned review outranks this: return the gate pending for that agent', squash(read(rel)), rel)
        self.assertIn('A rule file other than this one, or a brief, that reserves commissioning for another agent or forbids producer-commissioned review outranks it', squash(read('templates/delegation.md')))
        for rel in ('templates/coordinator.md', 'skills/tokenmiser-tasks/references/execution.md'):
            self.assertIn('A rule file other than the delegation rule that has the main thread commission reviews outranks this section', squash(read(rel)), rel)

    def test_the_review_line_names_who_may_commission_without_naming_a_role_that_may_be_absent(self):
        for roles in (['reviewer'], list(I.ROLES)):
            line = next(l for l in rule(roles).splitlines() if l.startswith('- Review.'))
            self.assertIn('or a requester that a line of this rule names, MUST commission', line)  # who may commission, said once
            self.assertEqual(1, line.count('a requester that a line of this rule names'))
            self.assertIn('no other installed worker commissions review except the Engineer', line)
            self.assertNotIn('a level-3 Reviewer cannot', line)  # the producer templates carry that
            self.assertNotIn('Coordinator', line)

    def test_task_clerk_is_spawned_where_installed_in_every_producer(self):
        for rel in ('templates/engineer.md', 'templates/diagnostics.md'):
            text = read(rel)
            self.assertIn('(spawn Task-Clerk where installed, else ask your requester)', text, rel)
            self.assertNotIn('(spawn Task-Clerk)', text)
        self.assertIn('Investigator, Reviewer and Task-Clerk and no other child (each only where installed)', read('templates/documentarian.md'))

    def test_the_documentarian_may_write_its_comment_file_and_its_shell_wording_agrees(self):
        text = squash(read('templates/documentarian.md'))
        self.assertIn('Besides your handoff file and the comment file beside it, only edit explicitly assigned non-executable documentation files', text)
        self.assertIn('Write the comment text to `<ticket>-<actor>-comment.md` beside your handoff file, run `chmod 600` on it', text)
        self.assertIn('without Bash, return the text to your requester to post', text)
        config = {**HOST, 'shell_profiles': {'documentarian': 'inherited'}}
        inherited = squash(I.render(config)['.claude/agents/documentarian.md'].decode('utf-8'))
        self.assertIn('writes limited to approved documentation and your own handoff and comment files (`chmod 600` on the comment file, and '
                      '`mkdir -m 700` for a missing handoff directory, are allowed)', inherited)
        self.assertNotIn('writes limited to approved documentation.', inherited)

    def test_the_engineer_is_told_when_to_commission_the_documentarian(self):
        text = squash(read('templates/engineer.md'))
        self.assertIn('Commission Documentarian for the documentation the criteria require (a `Docs:` criterion', text)
        self.assertIn('exclusive document paths, the approved decisions and the actual change', text)
        self.assertIn('never hand it code, configuration or agent instructions', text)
        children = next(l for l in read('templates/engineer.md').splitlines() if l.startswith('- Children'))
        self.assertIn('Documentarian', children)
        self.assertIn('each where installed', children)


class SourcePrecedenceTests(unittest.TestCase):
    def test_the_ranking_separates_facts_from_instructions_in_every_copy(self):
        copies = {
            'delegation': next(l for l in rule(['investigator']).splitlines() if l.startswith('- Source precedence.')),
            'coordinator': section(read('templates/coordinator.md'), '## Sources\n', '\n'),
            'build-plan': section(read('templates/build-plan.md'), '## Sources\n', '\n'),
            'create-plan': section(read('templates/create-plan.md'), '## Sources\n', '\n'),
        }
        for name, text in copies.items():
            with self.subTest(copy=name):
                self.assertIn('about a fact or an instruction, the higher', text)
                self.assertRegex(text, r'source (?:code and live data|and live data) \(2\) state facts and never instruct')
                self.assertNotIn('When sources disagree, the higher', text)


class LinearSelectionTests(unittest.TestCase):
    def test_a_standing_line_in_a_rule_file_does_not_select_linear(self):
        line = squash(next(l for l in rule(['task-clerk']).splitlines() if l.startswith('- Task administration.')))
        for fragment in ('`taskmaster` is the default backend',
                         'A standing line in a rule file that names Linear does not select it',
                         'the main thread asks the owner once which backend to use and logs the answer',
                         'Every other agent copies `BACKEND` from its brief into each Task-Clerk brief and never switches it'):
            self.assertIn(fragment, line)
        self.assertIn("only when the owner's request, or a supplied plan the owner confirms, names Linear", line)
        planning = squash(read('skills/tokenmiser-tasks/references/planning.md'))
        self.assertIn('A standing line in a rule file that names Linear does not select it', planning)
        self.assertIn("ask the owner once which backend to use", planning)
        self.assertIn("Log the decision or the owner's answer", planning)


class BuildPlanTests(unittest.TestCase):
    def setUp(self):
        self.build = squash(read('templates/build-plan.md'))
        self.planning = squash(read('skills/tokenmiser-tasks/references/planning.md'))
        self.skill = squash(read('skills/tokenmiser-tasks/SKILL.md'))

    def emit(self, folder, *extra):
        out = Path(folder, 'import')
        done = run_plan_tool('emit', str(FIXTURE), '--out', str(out), *extra)
        self.assertEqual(0, done.returncode, done.stderr)
        return out, json.loads(done.stdout)

    def keys(self):
        plan, findings = P.analyse(FIXTURE.read_text(encoding='utf-8'))
        self.assertEqual([], findings)
        return [*(e.key for e in plan.epics), *(t.key for t in plan.tasks)]

    def test_the_hash_a_preview_returns_is_the_hash_of_the_manifest_and_it_moves_when_the_map_moves(self):
        with tempfile.TemporaryDirectory() as folder:
            out, _ = self.emit(folder)
            index = (out / 'emit-index.txt').read_text(encoding='utf-8')
            digest = hashlib.sha256((out / 'manifest.md').read_bytes()).hexdigest()
            self.assertIn('%s  manifest.md\n' % digest, index)
            first = self.keys()[0]
            Path(folder, 'map.md').write_text('%s payments:abc123\n' % first, encoding='utf-8')
            out2, _ = self.emit(folder, '--map', str(Path(folder, 'map.md')))
            moved = hashlib.sha256((out2 / 'manifest.md').read_bytes()).hexdigest()
            self.assertNotEqual(digest, moved)  # a map that changed since the preview is a manifest that changed
            self.assertIn('%s  manifest.md\n' % moved, (out2 / 'emit-index.txt').read_text(encoding='utf-8'))

    def test_create_refuses_a_manifest_that_is_not_the_one_previewed(self):
        for text in (self.build, self.planning):
            self.assertIn('emit-index.txt', text)
            self.assertIn('SHA-256', text)
            self.assertIn('`APPROVED MANIFEST', text)
        self.assertIn('if they differ (`map.md` changed since the preview), stop with `Status: blocked`', self.build)
        self.assertIn('refuses if its own emit differs', self.skill)
        self.assertIn('`APPROVED MANIFEST`', self.skill)
        self.assertIn('Log that approval with the manifest SHA-256', self.skill)
        self.assertIn('log that approval together with the manifest SHA-256 it names', self.planning)

    def test_the_preview_shows_what_a_reused_slug_would_adopt_and_where_a_new_board_lives(self):
        self.assertIn("every existing ticket found at step 3 with its ID and title (a reused slug adopts another plan's tickets", self.build)
        self.assertIn("a new Taskmaster project's board is a directory inside the checkout, or under the user data directory outside a Git checkout", self.build)
        # The preview wording names no hidden directory: the board location is described, not spelled.
        for excerpt in (section(self.build, 'everything the preview would create', ', the keys left over'),
                        section(self.planning, "where a new project's board will live", '). Return'),
                        section(self.skill, 'and where a new project\'s board will be', '. The owner approves')):
            self.assertIsNone(re.search(r'(?<![\w.])\.[a-z]', excerpt), excerpt)
        self.assertIn('every ticket it found already imported (ID and title), and where a new project\'s board will be', self.skill)

    def test_when_every_key_is_mapped_emit_writes_no_manifest_and_the_agent_goes_to_verification(self):
        with tempfile.TemporaryDirectory() as folder:
            self.emit(folder)  # an earlier batch leaves a manifest, which the next emit must remove
            Path(folder, 'map.md').write_text(''.join('%s payments:id%d\n' % (k, n) for n, k in enumerate(self.keys())), encoding='utf-8')
            out, printed = self.emit(folder, '--map', str(Path(folder, 'map.md')))
            self.assertEqual({'emitted': [], 'remaining': [], 'entries': 0, 'steps': 0, 'files': []},
                             {k: printed[k] for k in ('emitted', 'remaining', 'entries', 'steps', 'files')})
            self.assertFalse((out / 'manifest.md').exists())
        step4 = section(self.build, '4. Run `python3 .claude/tokenmiser/plan_tool.py check <plan>`', ' 5. Preview.')
        self.assertIn('When `emit` prints no emitted and no remaining keys (every key is mapped), it writes no manifest: there is no dry run and no apply, so go to step 7', step4)
        self.assertIn('When every key is already imported there is nothing to create: go to the verification', self.skill)
        self.assertIn('If `emit` reports every key mapped there is no manifest, no dry run and nothing to create', self.planning)

    def test_the_dry_run_is_an_administer_brief_without_a_grant(self):
        self.assertIn('Brief the dry run as `administer` with no grant, so it dry-runs and returns the preview without applying.', self.build)
        self.assertIn('an `administer` brief with no grant, so nothing is applied', self.planning)

    def test_a_partial_entry_is_recorded_then_repaired_edge_by_edge_and_a_missing_parent_goes_to_the_owner(self):
        tail = section(self.build, 'After a failed, partial or unknown write')
        for fragment in ('A `partial` entry has its ticket but perhaps not all its links', 'add each missing dependency edge with its own Task-Clerk brief',
                         '(`emit` cannot generate them)', 'report a missing parent to the main thread for the owner', 'no agent may set one'):
            self.assertIn(fragment, tail)
        self.assertIn('a `partial` entry included so it is never created twice', self.build)
        self.assertIn('return each batch entry\'s key and ID, and its outcome', self.build)
        self.assertIn('a missing parent is reported to you for the owner', self.planning)

    def test_dependencies_are_verified_with_the_list_command_the_clerk_maps(self):
        self.assertIn('`dependency list` for each imported ticket that has `Depends on`, counting only rows of `kind` `depends_on`: a `parent` row is not a dependency', self.build)
        self.assertIn('counting rows of `kind` `depends_on` only', self.planning)
        self.assertIn('| List dependencies | `dependency list KEY:ID`; the dependencies are the rows of `kind` `depends_on`, a `parent` row is not one |', squash(clerk()))
        self.assertIn('| List dependencies | `dependency list` |', self.build)

    def test_the_stage_one_prediction_counts_only_imported_keys(self):
        self.assertIn('its imported tasks with `Depends on: none`, not the keys still to import', self.build)
        self.assertIn('for the tasks imported so far', self.planning)

    def test_an_owner_plan_that_passes_check_is_revised_as_a_copy(self):
        for text in (self.build, self.planning, squash(read('skills/tokenmiser-tasks/references/plan-review.md')), self.skill):
            self.assertRegex(text, r'(?:never edit(?:s|ing)? the original|never edited)')
        self.assertIn('the brief says whose plan `PLAN` is', self.build)
        self.assertIn('(normalise, revision only; the brief says whether PLAN is yours or the owner\'s)', read('templates/build-plan.md'))
        self.assertIn('(normalise, revision only; the brief says whether PLAN is yours or the owner\'s)', read('skills/tokenmiser-tasks/references/planning.md'))

    def test_check_runs_before_the_digest_is_taken(self):
        review = read('skills/tokenmiser-tasks/references/plan-review.md')
        step = section(review, 'On approval:\n', '4. Log the approval')
        self.assertIn('plan_tool.py check', step)
        self.assertIn('plan_tool.py digest', step)
        self.assertLess(step.index('plan_tool.py check'), step.index('plan_tool.py digest'))
        self.assertIn('run `check` (it must exit 0), then `digest`', self.skill)

    def test_the_bash_timeout_is_a_number(self):
        for text in (squash(clerk()), self.build):
            self.assertIn('`timeout` 600000', text)
        for rel in sorted((BASE / 'templates').glob('*.md')) + sorted((BASE / 'skills/tokenmiser-tasks').rglob('*.md')):
            self.assertNotIn('longest command timeout', rel.read_text(encoding='utf-8'), rel.name)

    def test_the_slug_collision_suffix_keeps_the_slug_inside_its_grammar(self):
        rule_text = ('`slug:` is fixed when the plan is first written and never changes; a plan file is `<slug>.md`, and when that name is taken (a copy) '
                     'the new file is `<slug>-YYYYMMDDHHMMSS.md` in UTC, with the slug part shortened so the name before `.md` stays within 64 characters')
        for text in (squash(read('templates/create-plan.md')), self.build, self.planning):
            self.assertIn(rule_text, text)  # one rule, worded once, in all three
            self.assertNotIn('use the result as `slug:`', text)
        self.assertIn('a new file with the same `slug:` and a new file name by that rule', self.build)
        self.assertIn('same `slug:` and a new file name', self.planning)
        slug, stamp = 'a' * 64, '20311231235959'
        name = slug[:64 - len('-' + stamp)] + '-' + stamp
        self.assertEqual(64, len(name))
        self.assertTrue(P.SLUG_RE.fullmatch(name))
        self.assertIsNone(P.SLUG_RE.fullmatch('payments-2031-03-14T09:30:00Z'))  # an ISO time is not a slug

    def test_source_ids_are_written_as_lower_case_keys(self):
        self.assertIn("keys are lower-case, so write each source ID lower-cased with other characters turned into `-` and leading `-` or `_` removed, within 64 characters", self.build)
        self.assertIn('a numeric suffix (still within 64)', self.build)
        self.assertIn("keep the original ID in the task's Context", self.build)
        for source in ('T-1', 'Stage1.A', 'AUTH_2', '_1.1', '.hidden', 'x' * 80):
            key = re.sub(r'[^a-z0-9_-]', '-', source.lower()).lstrip('-_')[:64]
            self.assertTrue(P.KEY_RE.fullmatch(key), (source, key))

    def test_a_stage_is_checked_for_missing_tickets_before_dispatch_and_when_accepted_and_the_acceptance_is_logged(self):
        loop = section(self.skill, '## Main-thread loop')
        self.assertIn('Before the first dispatch, have Task-Clerk list the stage\'s imported tickets of every state', loop)
        self.assertIn('a key without a ticket means the import is unfinished, so stop and tell the owner', loop)
        self.assertIn('Accept the stage once the check of step 2 passes again', loop)
        self.assertIn('Log the acceptance (`D-nnn`, stage and commit) before the next stage starts', loop)

    def test_the_decision_log_exists_before_the_first_entry_is_written(self):
        triage = section(self.skill, '## Triage', '## Set up after a yes')
        self.assertIn('log the reply (the log and its directory come first: step 1 of Set up)', triage)
        self.assertIn('plan_tool.py init', setup_step())
        self.assertIn('`.tokenmiser/decisions.md`', setup_step())

    def test_set_up_checks_the_taskmaster_skill_and_the_clerk_reports_it(self):
        self.assertIn('that the `taskmaster` skill is available', self.skill)
        self.assertIn('without the `taskmaster` skill', self.skill)
        self.assertIn('say whether the `taskmaster` skill is available', squash(clerk()))
        self.assertIn('a missing skill or a denied card read is `blocked`', squash(clerk()))


class LinearIssueTests(unittest.TestCase):
    def test_labels_are_looked_up_fields_are_mapped_and_parents_come_from_the_brief(self):
        body = squash(clerk())
        for fragment in ('Before attaching or creating a label, list the labels by name, ignoring case, and use the one that exists',
                         'and none exists',
                         '`title` to the title, the text after the front matter to the description',
                         'ignore `schema`, `type` and `spec_id`',
                         'The parent and the blocking issues come from the brief, never from the document, and each ID is passed exactly as given'):
            self.assertIn(fragment, body)
        build = squash(read('templates/build-plan.md'))
        self.assertIn("brief each issue with its document, and its parent's and blockers' issue IDs from `map.md`", build)

    def test_the_fields_the_clerk_maps_are_the_fields_a_linear_document_has(self):
        with tempfile.TemporaryDirectory() as folder:
            plan = Path(folder, 'plan.md')
            plan.write_text(FIXTURE.read_text(encoding='utf-8').replace('backend: taskmaster', 'backend: linear'), encoding='utf-8')
            done = run_plan_tool('emit', str(plan), '--out', str(Path(folder, 'out')))
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
            document = next(Path(folder, 'out', 'tickets').glob('*.md')).read_text(encoding='utf-8')
        front = document.split('---\n')[1]
        fields = set(re.findall(r'^([a-z_]+):', front, re.M))
        mapped = {'title', 'priority', 'labels'}
        ignored = {'schema', 'type', 'spec_id'}
        self.assertEqual(fields, mapped | ignored)  # every field of the document is mapped or ignored by the clerk's rule
        self.assertTrue(document.split('---\n', 2)[2].startswith('Spec-ID: '))
        self.assertNotIn('parent', fields)
        self.assertNotIn('depends_on', fields)


class ExitRuleTests(unittest.TestCase):
    def test_exits_without_effect_and_project_create_recovery_have_a_rule(self):
        body = squash(clerk())
        self.assertIn('Exit 2, 3, 4, 6 or 9 means nothing was written: return `blocked` with the code and message', body)
        self.assertIn('Exit 5 is a conflict with nothing written: re-read the ticket and return `conflict` with the code, message and what you read', body)
        self.assertIn('never run it again unchanged and never edit a document to get past it', body)
        self.assertIn('A `CONFIGURATION_ERROR` that names a directory is the owner\'s to fix', body)
        self.assertIn('After a failed or unknown `project create`, report the `data.orphan_path` of its result and stop; `project get KEY --format json` shows the registry state, and its exit 3 is information, not a new failure', body)


class TrialDefectTests(unittest.TestCase):
    """Defects a live trial of the workflow found in what agents were told."""

    def setUp(self):
        self.clerk = squash(clerk())
        self.skill = squash(read('skills/tokenmiser-tasks/SKILL.md'))

    def test_every_write_carries_an_actor_the_brief_gives_when_the_ticket_has_no_assignee(self):
        actors = section(self.clerk, '- Actors:', ' - Uncertain write')
        self.assertIn('every ticket or comment write carries `--actor`', actors)
        self.assertIn('the assignee where the ticket has one, otherwise the `ACTOR` of the brief', actors)
        self.assertIn('a comment included', actors)

    def test_the_backend_field_of_command_output_is_not_the_brief_backend(self):
        sentence = re.search(r"The `backend` field of command output[^.]*\.", self.clerk)
        self.assertIsNotNone(sentence)
        self.assertIn("describes the board's storage: it is not the brief's `BACKEND` and is never reported as a conflict with it", sentence[0])
        for storage in ('beads', 'dolt', 'sqlite', 'postgres'):
            self.assertNotIn(storage, sentence[0].lower())  # no storage product is named

    def test_the_check_before_planning_reads_a_reference_card(self):
        self.assertIn('and read one of its reference cards with Read (name it)', self.clerk)
        self.assertIn('a missing skill or a denied card read is `blocked`', self.clerk)
        self.assertIn('and that one of its reference cards can be read', self.skill)

    def test_decision_log_times_come_from_the_clock(self):
        self.assertIn('Take the time of each entry from `date -u +%Y-%m-%dT%H:%M:%SZ`, never from memory', self.skill)
        self.assertIn('Take the time of each entry from `date -u +%Y-%m-%dT%H:%M:%SZ`', squash(read('skills/tokenmiser-tasks/references/planning.md')))

    def test_the_owner_is_told_how_execution_follows_before_the_preview_is_approved(self):
        step = section(self.skill, '5. Build-Plan `MODE: preview`', ' 6. Execute')
        self.assertIn('Before you ask for the approval, tell the owner that execution of stage 1 follows a verified import and each later stage follows the acceptance of the one before without further approval, unless the owner says to hold', step)
        self.assertLess(step.index('Before you ask for the approval'), step.index('The owner approves the preview'))
        self.assertNotIn('approves each stage', step)

    def test_an_owner_decision_that_changes_a_ticket_is_logged_commented_and_not_called_a_revision(self):
        text = section(self.skill, 'Settle routine matters')
        for fragment in ('An owner decision during execution that changes what a ticket requires: log it, comment it on each affected open ticket, tell the owner the plan text is now behind it, and do not claim a revision you have not made',
                         'a scope change still goes through plan revision and approval'):
            self.assertIn(fragment, text)

    def test_create_plan_plans_only_what_was_asked(self):
        text = squash(read('templates/create-plan.md'))
        self.assertIn('Plan only what the objective asks: a defect you notice on the way goes under Open Questions or is offered as a follow-up, never added as scope; give each section what a fresh agent needs and no more', text)

    def test_every_tasks_agent_and_the_skill_ask_for_one_plain_command_per_call(self):
        sentence = 'one plain command per Bash call, from the checkout root, with no variables, substitutions, chaining, `; echo $?` or `git -C`'
        for rel in ('templates/coordinator.md', 'templates/create-plan.md', 'templates/build-plan.md', 'skills/tokenmiser-tasks/SKILL.md'):
            with self.subTest(file=rel):
                self.assertIn(sentence, squash(read(rel)))
        self.assertIn('Start in the checkout root, and use no variables or `-C`', self.clerk)


class EmitCommandTests(unittest.TestCase):
    """The emit command each mode runs carries the approved digest and the import directory, so a changed plan writes nothing."""

    REQUIRED = ('plan_tool.py emit <plan>', '--digest <approved digest>', '--out .tokenmiser/import/<slug>')

    def command(self, text, start):
        found = re.search(r'`(python3 \.claude/tokenmiser/plan_tool\.py emit [^`]*)`', section(squash(text), start))
        self.assertIsNotNone(found, 'no emit command')
        return found[1]

    def check(self, text):
        command = self.command(text, '4. Run `python3 .claude/tokenmiser/plan_tool.py check <plan>`')
        for piece in self.REQUIRED:
            self.assertIn(piece, command)
        self.assertIn('--digest <approved digest>', section(squash(text), '6. The main thread starts `create`'))

    def test_step_four_and_step_six_emit_with_the_approved_digest(self):
        self.check(read('templates/build-plan.md'))

    def test_dropping_the_digest_from_either_step_is_caught(self):
        text = read('templates/build-plan.md')
        self.assertEqual(2, text.count('--digest <approved digest>'))
        first = text.replace(' --digest <approved digest> --out', ' --out', 1)
        self.assertNotEqual(text, first)
        with self.assertRaises(AssertionError):
            self.check(first)
        second = text.replace('with the same `--digest <approved digest>`', 'again', 1)
        self.assertNotEqual(text, second)
        with self.assertRaises(AssertionError):
            self.check(second)


class DocumentCopyTests(unittest.TestCase):
    """The set-up command is copied into two documents; a copy that drifts from the skill fails here."""

    def drift(self, text, wanted):
        have = {l.strip() for l in text.splitlines()}  # whole lines, so an edited line does not match as a substring
        return [l for l in wanted if l not in have]

    def test_the_task_workflow_and_troubleshooting_pages_carry_the_init_command_and_no_remnant_of_the_old_block(self):
        self.assertEqual([INIT_COMMAND], self.drift('', [INIT_COMMAND]))
        for rel in ('docs/task-workflow.md', 'docs/troubleshooting.md'):
            with self.subTest(file=rel):
                text = read(rel)
                self.assertEqual([], self.drift(text, [INIT_COMMAND]), rel + ' differs from the set-up command in the skill')
                for gone in ('pwd -P;', 'git rev-parse --path-format=absolute', 'mkdir -m 700', ': > .tokenmiser/decisions.md'):
                    self.assertNotIn(gone, text)

    def test_a_changed_line_is_noticed(self):
        self.assertEqual([], self.drift(INIT_COMMAND, [INIT_COMMAND]))
        self.assertNotEqual([], self.drift(INIT_COMMAND + ' --edited', [INIT_COMMAND]))
        self.assertNotEqual([], self.drift('python3 .claude/tokenmiser/plan_tool.py  init', [INIT_COMMAND]))


if __name__ == '__main__':
    unittest.main()
