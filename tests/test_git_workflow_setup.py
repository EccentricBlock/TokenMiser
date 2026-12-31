"""The git-workflows step of install.py, against local fixture repositories only.

Every installer run uses a copy of the TokenMiser sources whose skills/git-workflow submodule points at a local
repository, a temporary HOME and git limited to file transport. The real submodule, HOME and network are never used.
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import no_taskmaster  # noqa: F401
from test_taskmaster_setup import BASE, GIT_ENV, SYSTEM_PATH, I, files, git

SOURCE = 'skills/git-workflow'
DEST = '.claude/skills/git-workflows'
RECORD = '.claude/tokenmiser-git-workflow.json'
HELPER = b'import sibling\n'
SKILL = {'SKILL.md': b'---\nname: git-workflows\n---\n[a](references/git/a.md)\n', 'LICENSE': b'licence\n',
         'references/git/a.md': b'a\n', 'scripts/helper.py': HELPER, 'scripts/sibling.py': b'VALUE = 1\n',
         'scripts/install.sh': b'touch "$HOME/installer-ran"\n', 'template/T.md': b't\n', 'assets/graphql/q.graphql': b'q\n'}
NOT_COPIED = {'README.md': b'read me\n', 'docs/d.md': b'd\n', 'agents/openai.yaml': b'x\n', 'tests/test_x.py': b'x\n',
              '.gitignore': b'__pycache__/\n'}


@unittest.skipUnless(shutil.which('git', path=SYSTEM_PATH), 'git is required for the fixture repositories')
class GitWorkflowSetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.origin = self.temp / 'git-workflow-origin'
        self.origin.mkdir()
        for name, data in {**SKILL, **NOT_COPIED}.items():
            self.write(self.origin / name, data)
        git(self.origin, 'init', '-q')
        git(self.origin, 'add', '-A')
        git(self.origin, 'commit', '-qm', 'one')
        self.src = self.temp / 'tokenmiser'
        self.src.mkdir()
        for part in ('scripts', 'templates', 'skills/tokenmiser-knowledge', 'skills/tokenmiser-tasks'):
            shutil.copytree(BASE / part, self.src / part, ignore=shutil.ignore_patterns('__pycache__'))
        git(self.src, 'init', '-q')
        git(self.src, 'submodule', 'add', '-q', str(self.origin), SOURCE)
        git(self.src, 'add', '-A')
        git(self.src, 'commit', '-qm', 'one')
        self.target = self.temp / 'harness'
        self.target.mkdir()
        self.home = self.temp / 'home'
        self.home.mkdir()

    @staticmethod
    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def env(self, **extra):
        return {'HOME': str(self.home), 'PATH': SYSTEM_PATH, 'TOKENMISER_NO_TASKMASTER': '1', **GIT_ENV, **extra}

    def cli(self, *args, src=None, expected=0, **env):
        done = subprocess.run([sys.executable, '-B', str((src or self.src) / 'scripts/install.py'), *args, '--target', str(self.target)],
                              env=self.env(**env), capture_output=True, text=True, timeout=60)
        self.assertEqual(expected, done.returncode, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def unpopulated(self):
        """A checkout cloned without its submodules: skills/git-workflow is an empty directory."""
        clone = self.temp / 'clone'
        git(self.temp, 'clone', '-q', str(self.src), str(clone))
        self.assertEqual([], list((clone / SOURCE).iterdir()))
        return clone

    def installed(self):
        return files(self.target / DEST) if (self.target / DEST).is_dir() else {}

    def recorded(self):
        return set(json.loads((self.target / RECORD).read_bytes())['files'])

    def run_helper(self):
        """Run an installed script as the skill does, without -B, so that Python writes __pycache__ beside it."""
        subprocess.run([sys.executable, str(self.target / DEST / 'scripts/helper.py')], env=self.env(), check=True, timeout=30)
        self.assertTrue(list((self.target / DEST / 'scripts/__pycache__').glob('sibling.*.pyc')))

    # ------------------------------------------------------------------ install

    def test_every_install_copies_the_runtime_files_and_runs_nothing(self):
        out = self.cli('install', '--agents', 'reviewer')
        self.assertEqual(SKILL, self.installed())
        self.assertEqual(set(SKILL), self.recorded())
        self.assertNotIn('clone needed', out)
        self.assertNotIn('Git workflow: NOTICE', out)
        self.assertFalse((self.home / 'installer-ran').exists())
        self.assertEqual([], list(self.home.iterdir()))
        # Nothing from the submodule enters the release manifest.
        self.assertFalse([p for p in json.loads((self.target / I.STATE).read_bytes())['files'] if 'git-workflow' in p])
        before = files(self.target)
        self.cli('install')
        self.assertEqual(before, files(self.target))
        self.assertIn(f'{DEST} matches its record', self.cli('check'))
        self.assertEqual(before, files(self.target))

    def test_litter_and_bytecode_in_the_source_are_not_copied(self):
        for name in ('scripts/__pycache__/helper.cpython-312.pyc', 'references/.DS_Store', 'assets/a.json~'):
            self.write(self.src / SOURCE / name, b'litter')
        self.cli('install')
        self.assertEqual(SKILL, self.installed())

    def test_empty_or_missing_submodule_is_cloned_at_the_pinned_commit(self):
        clone = self.unpopulated()
        self.write(self.origin / 'SKILL.md', b'newer than the pin\n')
        git(self.origin, 'commit', '-qam', 'two')
        for remove_directory in (False, True):
            with self.subTest(missing=remove_directory):
                if remove_directory:
                    git(clone, 'submodule', 'deinit', '-f', SOURCE)
                    (clone / SOURCE).rmdir()
                out = self.cli('install', src=clone, GIT_DIR=str(self.temp / 'elsewhere'))
                self.assertIn('clone needed: running', out)
                self.assertEqual(SKILL, self.installed())

    def test_clone_failure_stops_the_step_but_not_the_installation(self):
        clone = self.unpopulated()
        self.origin.rename(self.temp / 'unreachable')
        out = self.cli('install', src=clone)
        self.assertIn('clone failed', out)
        self.assertIn('the git-workflows skill was not installed', out)
        self.assertIn('submodule update --init skills/git-workflow', out)
        self.assertIn('--no-git-workflow', out)
        self.assertIn('WARNING: the git-workflows step is incomplete', out)
        self.assertTrue((self.target / I.STATE).is_file())
        self.assertEqual({}, self.installed())
        (self.temp / 'unreachable').rename(self.origin)
        self.cli('install', src=clone)
        self.assertEqual(SKILL, self.installed())

    def test_release_archive_without_git_is_not_cloned(self):
        archive = self.temp / 'archive'
        shutil.copytree(self.src, archive, ignore=shutil.ignore_patterns('.git*', 'git-workflow'))
        out = self.cli('install', src=archive)
        self.assertIn('is not a git checkout', out)
        self.assertNotIn('clone needed', out)
        self.assertEqual({}, self.installed())

    def test_incomplete_checkout_is_left_alone(self):
        (self.src / SOURCE / 'LICENSE').unlink()
        out = self.cli('install')
        self.assertIn('is not a complete git-workflow checkout', out)
        self.assertFalse((self.src / SOURCE / 'LICENSE').exists())
        self.assertEqual({}, self.installed())

    # ------------------------------------------------------------------ preview, check, opt out

    def test_dry_run_and_check_neither_clone_nor_write(self):
        clone = self.unpopulated()
        out = self.cli('install', '--dry-run', src=clone)
        self.assertIn('clone needed: would run', out)
        self.assertIn('would follow the clone', out)
        self.assertEqual({}, files(self.target))
        out = self.cli('check', src=clone, expected=1)
        self.assertIn('is missing or empty; clone needed', out)
        self.assertEqual({}, files(self.target))
        self.assertEqual([], list((clone / SOURCE).iterdir()))
        out = self.cli('install', '--dry-run')
        self.assertIn(f'CREATE: {DEST}/SKILL.md', out)
        self.assertEqual({}, files(self.target))
        self.cli('install')
        before = files(self.target)
        self.assertIn(f'REMOVE: {DEST}/SKILL.md', self.cli('uninstall', '--dry-run'))
        self.assertEqual(before, files(self.target))

    def test_check_reports_a_missing_or_drifted_copy_unless_opted_out(self):
        self.cli('install', '--no-git-workflow')
        self.assertIn(f'{DEST} is not installed; run install', self.cli('check', expected=1))
        self.cli('check', '--no-git-workflow')
        self.cli('check', TOKENMISER_NO_GIT_WORKFLOW='1')
        self.cli('install')
        self.cli('check')
        (self.target / DEST / 'template/T.md').unlink()
        self.assertIn('differs from what install would leave (template/T.md)', self.cli('check', expected=1))
        self.cli('install')
        (self.src / SOURCE / 'SKILL.md').write_bytes(b'new\n')
        self.assertIn('differs from what install would leave', self.cli('check', expected=1))

    def test_opt_out_touches_nothing_not_even_on_uninstall(self):
        for args, env in ((('--no-git-workflow',), {}), ((), {'TOKENMISER_NO_GIT_WORKFLOW': '1'})):
            with self.subTest(args=args, env=env):
                out = self.cli('install', *args, **env)
                self.assertIn('the git-workflows skill is left alone', out)
                self.assertEqual(({}, False), (self.installed(), (self.target / RECORD).exists()))
        self.cli('install')
        self.cli('uninstall', '--no-git-workflow')
        self.assertEqual(SKILL, self.installed())
        self.assertTrue((self.target / RECORD).is_file())

    def test_group_changes_and_upgrade_leave_it_alone_but_a_first_add_installs_it(self):
        self.cli('add', '--agents', 'reviewer')
        self.assertEqual(SKILL, self.installed())
        (self.src / SOURCE / 'SKILL.md').write_bytes(b'new\n')
        for args in (('add', '--agents', 'documentarian'), ('remove', '--agents', 'documentarian')):
            self.assertNotIn('Git workflow', self.cli(*args))
        self.assertIn('upgrade does not set up the git-workflows skill', self.cli('upgrade'))
        self.assertEqual(SKILL, self.installed())

    # ------------------------------------------------------------------ ownership

    def test_foreign_skill_is_not_overwritten_or_removed(self):
        self.write(self.target / DEST / 'SKILL.md', b'mine\n')
        out = self.cli('install')
        self.assertIn('not overwritten', out)
        self.assertIn('WARNING: the git-workflows step is incomplete', out)
        self.cli('uninstall')
        self.assertEqual({'SKILL.md': b'mine\n'}, self.installed())
        self.assertFalse((self.target / RECORD).exists())

    def test_identical_unowned_copy_is_not_adopted(self):
        for name, data in SKILL.items():
            self.write(self.target / DEST / name, data)
        self.assertIn('not installed by TokenMiser', self.cli('install'))
        self.assertFalse((self.target / RECORD).exists())
        self.cli('uninstall')
        self.assertEqual(SKILL, self.installed())

    def test_an_edited_file_is_neither_overwritten_nor_removed(self):
        self.cli('install')
        self.write(self.target / DEST / 'scripts/helper.py', b'edited\n')
        (self.src / SOURCE / 'SKILL.md').write_bytes(b'new\n')
        self.assertIn('nothing in it was changed', self.cli('install'))
        self.assertEqual({**SKILL, 'scripts/helper.py': b'edited\n'}, self.installed())
        self.assertIn('edited files are kept', self.cli('uninstall'))
        self.assertEqual({'scripts/helper.py': b'edited\n'}, self.installed())

    def test_forged_record_cannot_name_files_outside_the_skill(self):
        self.cli('install')
        victim = self.target / '.claude/skills/victim'
        self.write(victim, b'keep\n')
        for name in ('../victim', 'references/../../victim', 'docs/d.md'):
            with self.subTest(name=name):
                (self.target / RECORD).write_text(json.dumps({'product': 'TokenMiser', 'schema': 1, 'files': {name: I.digest(b'keep\n')}}))
                self.assertIn('Invalid ownership record', self.cli('uninstall' if name == '../victim' else 'install'))
                self.assertEqual(b'keep\n', victim.read_bytes())

    # ------------------------------------------------------------------ bytecode of the installed helpers

    def test_bytecode_does_not_disturb_check_update_or_uninstall(self):
        self.cli('install')
        self.run_helper()
        self.assertIn(f'{DEST} matches its record', self.cli('check'))
        (self.src / SOURCE / 'scripts/sibling.py').write_bytes(b'VALUE = 2\n')
        self.assertNotIn('WARNING', self.cli('install').split('Git workflow:', 1)[1])
        self.assertEqual(b'VALUE = 2\n', (self.target / DEST / 'scripts/sibling.py').read_bytes())
        self.run_helper()
        self.assertIn('__pycache__', self.cli('uninstall'))
        self.assertFalse((self.target / DEST).exists())
        self.assertFalse((self.target / RECORD).exists())
        out = self.cli('install')
        self.assertNotIn('not overwritten', out)
        self.assertEqual({**SKILL, 'scripts/sibling.py': b'VALUE = 2\n'}, self.installed())

    def test_only_names_python_gives_its_bytecode_are_removed(self):
        self.cli('install')
        cache = self.target / DEST / 'scripts/__pycache__'
        compiled = ('sibling.cpython-312.pyc', 'sibling.cpython-313.opt-1.pyc', 'sibling.pypy39.pyc', 'sibling.pypy3-72.opt-2.pyc')
        others = ('sibling.pyc', 'sibling.backup.pyc', 'sibling.notes.pyc', 'sibling.cpython-312.bak.pyc', 'sibling.cpython-312.opt-.pyc',
                  'sibling.cpython-.pyc', 'sibling.cpython-312-pytest-8.0.pyc', 'unrelated.cpython-312.pyc')
        for name in (*compiled, *others):
            self.write(cache / name, b'x')
        self.cli('uninstall')
        self.assertEqual(sorted(others), sorted(p.name for p in cache.iterdir()))

    def test_retired_scripts_take_their_bytecode_and_a_directory_can_become_a_file(self):
        self.cli('install')
        self.run_helper()
        source = self.src / SOURCE
        (source / 'scripts/sibling.py').unlink()
        self.cli('install')
        self.assertEqual([], list((self.target / DEST / 'scripts').rglob('sibling.*')))
        self.write(source / 'references/git/tool.py', b'VALUE = 1\n')
        self.cli('install')
        subprocess.run([sys.executable, '-m', 'py_compile', str(self.target / DEST / 'references/git/tool.py')], env=self.env(),
                       check=True, timeout=30)
        shutil.rmtree(source / 'references/git')
        self.write(source / 'references/git', b'now a file\n')
        self.assertNotIn('is in the way', self.cli('install'))
        self.assertEqual(b'now a file\n', (self.target / DEST / 'references/git').read_bytes())
        self.cli('check')


if __name__ == '__main__':
    unittest.main()
