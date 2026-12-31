"""Upgrade from any earlier installation: verification paths, refusals, the checksum-skipping flag and rollback."""
import contextlib
import hashlib
import io
import itertools
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import no_taskmaster  # noqa: F401
import test_install as helpers
import test_shared_layout as layouts
import upgrade_fixtures as F

I, BASE, U = helpers.I, helpers.BASE, F.U
AGENT = helpers.AGENT
SKIP_GIT = 'the release commits are not available in this checkout'
# Two states of the 1.6-Beta1 release share one release identity: the branch head before the review and live-trial fixes,
# and the final state under the plain label. Each has its own renderer snapshot.
BETA1_SNAPSHOTS = (('1.6-Beta1-db637f2', 'db637f2031268fbcc568f7b04ee112d8f208a19a'),
                   ('1.6-Beta1', '787317258853618805277953cbc86e2c643f2f42'))
# The 1.6-RC1 release commit.
RC1_SNAPSHOT = ('1.6-RC1', '2715e8991e4274b05bfcd1c2d86e3ec615b6e825')
# What main shipped: the 1.5.7.5 release, as its own installer would run it from this commit.
MAIN_1575 = 'bacddf9a89cca4ad767426d0005c7cd3b7f0edf0'
MAIN_OPTIONS = (('--native-only',),
                ('--agents', 'reviewer', 'task-clerk', '--max-turns', '19', '--mcp-server', 'graph-local', '--mcp-tools', 'trace_path',
                 '--task-tools', 'mcp__tasks__read', '--update-agents-md'),
                ('--agents', 'investigator', '--native-only', '--claude-rule'))
RENDERER_PATHS = ('scripts/install.py', 'templates', 'skills/tokenmiser-knowledge', 'skills/tokenmiser-tasks')
FUTURE = '1.7'  # an installer release that is neither Beta1 nor anything registered, so only snapshots can verify Beta1


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def python_run(*args):
    return subprocess.run([sys.executable, '-I', '-B', *map(str, args)], capture_output=True, text=True, timeout=120)


class VersionOrderTests(unittest.TestCase):
    def test_direction_orders_only_versions_it_can_order(self):
        cases = (('1.5.7.5', '1.6-Beta1', 'older'), ('1.6-Beta1', '1.6-Beta1', 'same'), ('1.6', '1.6-Beta1', 'newer'),
                 ('1.6-RC1', '1.6-Beta1', 'newer'), ('1.6-Beta1', '1.6-RC1', 'older'), ('1.6-RC1', '1.6-RC1', 'same'), ('1.6-RC1', '1.6', 'older'), ('1.6-Beta2', '1.6-Beta1', 'newer'), ('1.5.8', '1.6-Beta1', 'older'),
                 ('1.5.7', '1.5.7.0', 'same'), ('1.5.7.10', '1.5.7.9', 'newer'), ('1.5.4', '1.5.7.5', 'older'),
                 ('2.0', '1.6-Beta1', 'newer'), ('unknown', '1.6-Beta1', None), ('1.6-Gamma1', '1.6-Beta1', None),
                 ('1.5.8-RC1-extra', '1.6-Beta1', None), ('', '1.6-Beta1', None))
        for source, target, expected in cases:
            with self.subTest(source=source, target=target):
                self.assertEqual(expected, U.direction(source, target))


class ReleaseRegistryTests(unittest.TestCase):
    def test_registry_matches_the_archives_and_the_removed_release_is_absent(self):
        self.assertNotIn('1.5.7.4', U.RELEASES)
        self.assertEqual(('1.5.7.5', '56c00280b2aa2e6ac4077dad8733e0d19c1d2111870110ae2398e52b5a541285', None), U.RELEASES['1.5.7.5'])
        for label, (_version, digest, _) in U.RELEASES.items():
            with self.subTest(label=label):
                data = (BASE / 'compat' / (label + '.zip')).read_bytes()
                self.assertEqual(digest, sha256(data))
                self.assertLessEqual(len(data), 2 * 1024 * 1024)
        self.assertEqual({p.name[:-4] for p in (BASE / 'compat').glob('*.zip')}, set(U.RELEASES))

    def test_git_built_snapshots_rebuild_identically(self):
        paths = ['scripts/install.py', 'templates', 'skills/tokenmiser-knowledge']
        for label, commit in (('1.5.7.3', '5995de0'), ('1.5.7.5', 'bacddf9')):
            with self.subTest(label=label):
                try:
                    names = subprocess.check_output(['git', '-C', str(BASE), 'ls-tree', '-r', '--name-only', commit, '--', *paths],
                                                    text=True, stderr=subprocess.DEVNULL).split()
                except (OSError, subprocess.CalledProcessError):
                    self.skipTest(SKIP_GIT)
                if not names:
                    self.skipTest(SKIP_GIT)
                buffer = io.BytesIO()
                with zipfile.ZipFile(buffer, 'w') as z:
                    for name in sorted(names):
                        info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                        info.compress_type = zipfile.ZIP_STORED
                        info.external_attr = 0o100644 << 16
                        info.create_system = 3
                        z.writestr(info, subprocess.check_output(['git', '-C', str(BASE), 'show', f'{commit}:{name}']))
                self.assertEqual(U.RELEASES[label][1], sha256(buffer.getvalue()))

    def test_1_6_snapshots_rebuild_identically_from_their_committed_revisions(self):
        for version, label, commit in (*(('1.6-Beta1', *item) for item in BETA1_SNAPSHOTS), ('1.6-RC1', *RC1_SNAPSHOT)):
            with self.subTest(label=label):
                try:
                    names = subprocess.check_output(['git', '-C', str(BASE), 'ls-tree', '-r', '--name-only', '-z', commit, '--', *RENDERER_PATHS],
                                                    text=True, stderr=subprocess.DEVNULL).split('\0')[:-1]
                except (OSError, subprocess.CalledProcessError):
                    self.skipTest(SKIP_GIT)
                if not names:
                    self.skipTest(SKIP_GIT)
                buffer = io.BytesIO()
                with zipfile.ZipFile(buffer, 'w') as z:
                    for name in sorted(names):
                        info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                        info.compress_type = zipfile.ZIP_STORED
                        info.external_attr = 0o100644 << 16
                        info.create_system = 3
                        z.writestr(info, subprocess.check_output(['git', '-C', str(BASE), 'show', f'{commit}:{name}']))
                self.assertEqual((version, sha256(buffer.getvalue()), None), U.RELEASES[label])
                self.assertEqual(buffer.getvalue(), (BASE / 'compat' / (label + '.zip')).read_bytes())

    def test_retired_paths_are_exactly_the_files_snapshots_shipped_and_this_release_dropped(self):
        shipped = set()
        for label in U.RELEASES:
            with U.renderer(BASE, label) as old:
                shipped |= set(old.FILES) | set(getattr(old, 'KNOWLEDGE_FILES', {}))
        self.assertEqual(shipped - I.ALL_FILES, set(I.RETIRED_FILES))
        self.assertFalse(set(I.RETIRED_FILES) & I.ALL_FILES)

    def test_snapshot_inventory_allows_the_tasks_skill_and_nothing_else_new(self):
        temp = Path(tempfile.mkdtemp(prefix='tm-registry-'))
        self.addCleanup(shutil.rmtree, temp, True)
        source = zipfile.ZipFile(BASE / 'compat/1.5.7.5.zip')
        for member, accepted in (('skills/tokenmiser-tasks/SKILL.md', True), ('skills/other/SKILL.md', False), ('scripts/other.py', False)):
            with self.subTest(member=member):
                path = temp / 'compat' / 'probe.zip'
                path.parent.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(path, 'w') as z:
                    for name in source.namelist():
                        z.writestr(name, source.read(name))
                    z.writestr(member, 'text')
                digest = sha256(path.read_bytes())
                with patch.dict(U.RELEASES, {'probe': ('1.5.7.5', digest, None)}):
                    if accepted:
                        with U.renderer(temp, 'probe') as module:
                            self.assertEqual('1.5.7.5', module.VERSION)
                    else:
                        with self.assertRaisesRegex(ValueError, 'inventory'):
                            with U.renderer(temp, 'probe'):
                                pass


@contextlib.contextmanager
def later_installer():
    """Make the installer a release that is not Beta1, as it is once the version has moved on."""
    with patch.multiple(I, VERSION=FUTURE, DISPLAY_RELEASE=FUTURE, RELEASE_ID=FUTURE, RELEASE=FUTURE):
        yield


class Beta1SnapshotTests(unittest.TestCase):
    """Both states of 1.6-Beta1 keep the byte-for-byte upgrade path, each selected only for its own installations."""
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli

    OPTIONS = (('--native-only',),
               ('--agents', 'reviewer', 'task-clerk', '--max-turns', '19', '--mcp-server', 'graph-local', '--mcp-tools', 'trace_path',
                '--task-tools', 'mcp__tasks__read', '--update-agents-md'),
               ('--agents', 'tasks', 'engineer', '--native-only', '--claude-rule'),
               ('--agents', 'investigator', '--native-only', '--update-agents-md'))

    @staticmethod
    def tree(root):
        return {p.relative_to(root).as_posix(): (p.read_bytes(), stat.S_IMODE(p.stat().st_mode)) for p in sorted(root.rglob('*')) if p.is_file()}

    def revision(self, commit):
        """The committed revision as its own installer would run it (never the working tree)."""
        try:
            data = subprocess.check_output(['git', '-C', str(BASE), 'archive', '--format=zip', commit, '--', '.',
                                            ':(exclude)skills/taskmaster', ':(exclude)scratchpad'], stderr=subprocess.DEVNULL)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest(SKIP_GIT)
        folder = Path(self.temp.name) / f'revision-{commit[:7]}'
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            archive.extractall(folder)
        return folder

    def revision_install(self, folder, name, options):
        root = Path(self.temp.name) / name
        root.mkdir()
        done = python_run(folder / 'scripts/install.py', 'install', '--target', root, *options)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return root

    def test_each_snapshot_renders_its_revisions_files_byte_for_byte(self):
        rendered = {}
        for label, commit in BETA1_SNAPSHOTS:
            folder = self.revision(commit)
            for number, options in enumerate(self.OPTIONS):
                with self.subTest(label=label, options=options):
                    real = self.revision_install(folder, f'real-{label}-{number}', options)
                    snapshot = Path(self.temp.name) / f'snapshot-{label}-{number}'
                    snapshot.mkdir()
                    with U.renderer(BASE, label) as old, contextlib.redirect_stdout(io.StringIO()):
                        self.assertEqual(0, old.main(['install', '--target', str(snapshot), *options]))
                    self.assertEqual('1.6-Beta1', json.loads((real / I.STATE).read_bytes())['version'])
                    self.assertEqual(self.tree(real), self.tree(snapshot))
                    rendered[label, number] = self.tree(real)
        for number, options in enumerate(self.OPTIONS):
            with self.subTest(options=options):
                # The two states differ in what they render, so a snapshot of one cannot stand in for the other.
                self.assertNotEqual(rendered[BETA1_SNAPSHOTS[0][0], number], rendered[BETA1_SNAPSHOTS[1][0], number])

    def test_each_snapshot_is_selected_for_the_installation_its_revision_produced_and_upgrades_and_rolls_back(self):
        for label, commit in BETA1_SNAPSHOTS:
            folder = self.revision(commit)
            for number, options in enumerate(self.OPTIONS):
                with self.subTest(label=label, options=options), later_installer():
                    root = self.revision_install(folder, f'{label}-{number}', options)
                    raw = (root / I.STATE).read_bytes()
                    with contextlib.ExitStack() as stack:
                        self.assertEqual(label, U.match(BASE, root, raw, I, stack)[0])
                    with contextlib.ExitStack() as stack:
                        chosen = U.select(BASE, root, raw, I, stack)
                        self.assertEqual((label, 'snapshot'), (chosen.label, chosen.verification))
                    self.root = root
                    before, backup = self.tree(root), Path(self.temp.name) / f'recovery-{label}-{number}'
                    out, _ = self.run_cli('upgrade', '--backup-dir', str(backup))
                    self.assertIn(f'Upgrade: {label} -> {FUTURE}; prior ownership and bytes verified.', out)
                    self.assertEqual(FUTURE, json.loads((root / I.STATE).read_bytes())['version'])
                    self.run_cli('check')
                    self.run_cli('rollback', '--backup-dir', str(backup))
                    self.assertEqual(before, self.tree(root))

    def fresh_install(self, name, options):
        """The same selection installed by this release's own installer, as the upgrade must leave it."""
        root = Path(self.temp.name) / name
        root.mkdir()
        done = python_run(BASE / 'scripts/install.py', 'install', '--target', root, *options)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return root

    def assert_real_upgrade(self, label, version, root, options, tag):
        """Upgrade an installation of an earlier release with the real, unpatched installer version, then roll back."""
        self.root = root
        old = json.loads((root / I.STATE).read_bytes())
        self.assertEqual(version, old['version'])
        self.assertNotEqual((I.VERSION, I.RELEASE_ID), (old['version'], old.get('release_id', old['version'])))
        self.assertEqual('older', U.direction(old['version'], I.VERSION))
        raw = (root / I.STATE).read_bytes()
        with contextlib.ExitStack() as stack:
            self.assertEqual(label, U.match(BASE, root, raw, I, stack)[0])
        with contextlib.ExitStack() as stack:
            chosen = U.select(BASE, root, raw, I, stack)
            self.assertEqual((label, 'snapshot'), (chosen.label, chosen.verification))
        before, modes = self.tree(root), {p.relative_to(root).as_posix(): stat.S_IMODE(p.stat().st_mode) for p in root.rglob('*') if p.is_file()}
        # Ordinary operations still refuse the previous ownership, so upgrade is the only way forward.
        self.run_cli('check', expected=2)
        self.run_cli('install', expected=2)
        self.assertEqual(before, self.tree(root))
        backup = Path(self.temp.name) / f'recovery-{tag}'
        out, _ = self.run_cli('upgrade', '--dry-run', '--backup-dir', str(backup))
        self.assertIn(f'{label} -> {I.RELEASE}', out)
        self.assertEqual(before, self.tree(root))
        out, _ = self.run_cli('upgrade', '--backup-dir', str(backup))
        self.assertIn(f'Upgrade: {label} -> {I.RELEASE}; prior ownership and bytes verified.', out)
        new = json.loads((root / I.STATE).read_bytes())
        self.assertEqual((4, I.VERSION, I.RELEASE_ID), (new['schema'], new['version'], new['release_id']))
        for key in ('roles', 'layout', 'config'):
            self.assertEqual(old[key], new[key], key)
        self.run_cli('check')
        # An upgraded installation is exactly what the current installer writes for the same selection.
        # (An upgrade keeps the installation's own agent groups, so the fresh install is given those, not the new defaults.)
        selection = ['--agents', *old['roles']] if '--agents' not in options else []
        fresh = self.fresh_install(f'fresh-{tag}', [*selection, *options])
        self.assertEqual(self.tree(fresh), self.tree(root))
        after = self.tree(root)
        self.run_cli('upgrade', '--backup-dir', str(Path(self.temp.name) / f'again-{tag}'))
        self.assertEqual(after, self.tree(root))
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.tree(root))
        self.assertEqual(modes, {p.relative_to(root).as_posix(): stat.S_IMODE(p.stat().st_mode) for p in root.rglob('*') if p.is_file()})

    def test_each_beta1_snapshot_installation_upgrades_to_the_real_release_and_rolls_back(self):
        for label, commit in BETA1_SNAPSHOTS:
            folder = self.revision(commit)
            for number, options in enumerate(self.OPTIONS):
                with self.subTest(label=label, options=options):
                    root = self.revision_install(folder, f'beta1-{label}-{number}', options)
                    self.assert_real_upgrade(label, '1.6-Beta1', root, options, f'{label}-{number}')

    def test_the_release_main_shipped_upgrades_to_the_real_release_and_rolls_back(self):
        folder = self.revision(MAIN_1575)
        self.assertIn("\nVERSION = '1.5.7.5'\n", (folder / 'scripts/install.py').read_text())
        for number, options in enumerate(MAIN_OPTIONS):
            with self.subTest(options=options):
                root = self.revision_install(folder, f'main-{number}', options)
                self.assert_real_upgrade('1.5.7.5', '1.5.7.5', root, options, f'main-{number}')

    def test_exactly_one_snapshot_verifies_every_group_selection(self):
        index = 0
        for size in range(1, len(I.ROLES) + 1):
            for selection in itertools.combinations(I.ROLES, size):
                embedded = index % 2 == 1
                index += 1
                for label, _ in (*BETA1_SNAPSHOTS, RC1_SNAPSHOT):
                    with self.subTest(label=label, selection=selection, embedded=embedded), later_installer():
                        root = Path(self.temp.name) / 'selection'
                        root.mkdir()
                        try:
                            with U.renderer(BASE, label) as old:
                                old.apply(root, old.plan(root, 'install', dict(F.CONFIG), None, None, embedded, list(selection)))
                            with contextlib.ExitStack() as stack:
                                self.assertEqual(label, U.match(BASE, root, (root / I.STATE).read_bytes(), I, stack)[0])
                        finally:
                            shutil.rmtree(root, ignore_errors=True)
        self.assertEqual(2 ** len(I.ROLES) - 1, index)

    def test_beta1_installations_keep_their_configuration_and_meet_no_old_release_rules(self):
        roles = ['task-clerk', 'reviewer']
        configs = (dict(F.CONFIG),
                   {**F.CONFIG, 'inherit_mcp': True, 'task_tools': ['mcp__tasks__read']},
                   {**F.CONFIG, 'task_mcp_servers': ['tasks']})
        for label, _ in BETA1_SNAPSHOTS:
            for config in configs:
                with self.subTest(label=label, config=config):
                    result, notes = U.migrate_config(label, config, roles)
                    self.assertEqual(U.migrate_config('current', config, roles), (result, notes))
                    self.assertEqual(config, result)
                    self.assertEqual([], notes)


class RC1SnapshotTests(unittest.TestCase):
    """A 1.6-RC1 installation keeps the byte-for-byte upgrade path once the installer has moved on."""
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    OPTIONS = Beta1SnapshotTests.OPTIONS
    tree = staticmethod(Beta1SnapshotTests.tree)
    revision = Beta1SnapshotTests.revision
    revision_install = Beta1SnapshotTests.revision_install
    NOTES = (U.TASK_BACKEND_NOTE, U.MODEL_NOTE, U.COMMAND_LIST_NOTE, U.SELF_REVIEW_NOTE)

    def assert_quiet(self, output):
        """RC1 already shipped what each notice announces, and none of its settings is restricted or re-defaulted."""
        for text in (*self.NOTES, 'set to disabled', 'now default', 'Dropped unrecognised'):
            self.assertNotIn(text, output)

    def test_the_snapshot_renders_the_release_commits_files_byte_for_byte(self):
        label, commit = RC1_SNAPSHOT
        folder = self.revision(commit)
        for number, options in enumerate(self.OPTIONS):
            with self.subTest(options=options):
                real = self.revision_install(folder, f'real-{number}', options)
                snapshot = Path(self.temp.name) / f'snapshot-{number}'
                snapshot.mkdir()
                with U.renderer(BASE, label) as old, contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(0, old.main(['install', '--target', str(snapshot), *options]))
                self.assertEqual('1.6-RC1', json.loads((real / I.STATE).read_bytes())['release_id'])
                self.assertEqual(self.tree(real), self.tree(snapshot))

    def test_an_rc1_installation_upgrades_through_its_snapshot_and_rolls_back(self):
        label, commit = RC1_SNAPSHOT
        folder = self.revision(commit)
        for number, options in enumerate(self.OPTIONS):
            with self.subTest(options=options), later_installer():
                root = self.revision_install(folder, f'rc1-{number}', options)
                raw = (root / I.STATE).read_bytes()
                with contextlib.ExitStack() as stack:
                    chosen = U.select(BASE, root, raw, I, stack)
                    self.assertEqual((label, 'snapshot'), (chosen.label, chosen.verification))
                self.root = root
                before, backup = self.tree(root), Path(self.temp.name) / f'recovery-{number}'
                out, _ = self.run_cli('upgrade', '--backup-dir', str(backup))
                self.assertIn(f'Upgrade: {label} -> {FUTURE}; prior ownership and bytes verified.', out)
                self.assert_quiet(out)
                new = json.loads((root / I.STATE).read_bytes())
                self.assertEqual(FUTURE, new['version'])
                self.assertEqual(json.loads(raw)['config'], new['config'])
                self.run_cli('check')
                self.run_cli('rollback', '--backup-dir', str(backup))
                self.assertEqual(before, self.tree(root))

    def test_an_rc1_installation_upgrades_through_its_snapshot_when_the_installer_renders_other_bytes(self):
        # Holds both before and after the version bump: only the registered snapshot can then verify RC1.
        render = I.render

        def changed(*args, **kwargs):
            files = render(*args, **kwargs)
            files[AGENT] += b'\nchanged since RC1\n'
            return files

        self.root = self.revision_install(self.revision(RC1_SNAPSHOT[1]), 'moved', ('--native-only',))
        before, backup = self.tree(self.root), Path(self.temp.name) / 'recovery'
        with patch.object(I, 'render', changed):
            out, _ = self.run_cli('upgrade', '--backup-dir', str(backup))
            self.assertIn(f'Upgrade: {RC1_SNAPSHOT[0]} -> {I.RELEASE}; prior ownership and bytes verified.', out)
            self.assert_quiet(out)
            self.run_cli('check')
            self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.tree(self.root))

    def test_an_edited_rc1_installation_overridden_later_is_not_pinned_to_disabled_shells(self):
        folder = self.revision(RC1_SNAPSHOT[1])
        with later_installer():
            self.root = self.revision_install(folder, 'edited', ('--native-only',))
            (self.root / AGENT).write_bytes((self.root / AGENT).read_bytes() + b'\nlocal edit')
            old = json.loads((self.root / I.STATE).read_bytes())
            out, _ = self.run_cli('upgrade', '--ignore-hashes', '--backup-dir', str(Path(self.temp.name) / 'recovery'))
            self.assertIn(f'source version 1.6-RC1 -> {FUTURE}', out)
            self.assert_quiet(out)
            new = json.loads((self.root / I.STATE).read_bytes())
            self.assertEqual(old['config'], new['config'])
            self.assertNotIn('shell_profiles', new['config'])

    def test_rc1_configuration_meets_no_old_release_rules(self):
        roles = list(I.ROLES)
        configs = (dict(F.CONFIG),
                   {**F.CONFIG, 'inherit_mcp': True, 'task_tools': ['mcp__tasks__read']},
                   {**F.CONFIG, 'task_mcp_servers': ['tasks']})
        for config in configs:
            with self.subTest(config=config):
                self.assertEqual((config, []), U.migrate_config(RC1_SNAPSHOT[0], config, roles))
                self.assertEqual((config, []), U.migrate(RC1_SNAPSHOT[0], config, roles))
                lenient = {'schema': 4, 'allowed': set(config), 'shell_roles': list(I.SHELL_ROLES)}
                result, notes = U.migrate(RC1_SNAPSHOT[0], config, roles, lenient)
                self.assertNotIn('shell_profiles', result)
                self.assertEqual([], notes)


class AnyVersionTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    write = helpers.InstallerTests.write
    snapshot = helpers.InstallerTests.snapshot
    shared = layouts.SharedLayoutTests.shared

    def modes(self):
        return {p.relative_to(self.root).as_posix(): stat.S_IMODE(p.stat().st_mode) for p in self.root.rglob('*') if p.is_file()}

    def directories(self):
        """Every directory below the root, including aliases, which the file-only snapshot never shows."""
        found = set()
        for folder, names, _ in os.walk(self.root):
            found.update((Path(folder) / name).relative_to(self.root).as_posix() for name in names)
        return found

    def backup(self, name='recovery'):
        return Path(self.temp.name) / name

    def installed(self, version='1.5.7.4', **options):
        return F.install_as(self.root, version, **options)

    def real_install(self, label, *options):
        """Install with the real release code from its snapshot."""
        with U.renderer(BASE, label) as old, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, old.main(['install', '--target', str(self.root), *options]))

    def refuse(self, *args, contains=None):
        """The action fails with exit status 2 and leaves every file, mode and the backup location unchanged."""
        before, modes = self.snapshot(), self.modes()
        entries = sorted(p.name for p in Path(self.temp.name).iterdir())
        _, err = self.run_cli('upgrade', *args, expected=2)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(modes, self.modes())
        self.assertEqual(entries, sorted(p.name for p in Path(self.temp.name).iterdir()))
        if contains is not None:
            self.assertIn(contains, err)
        return err

    def refuse_both(self, contains=None):
        """Refused whether or not checksums are ignored."""
        self.refuse('--backup-dir', str(self.backup('plain')), contains=contains)
        self.refuse('--backup-dir', str(self.backup('flag')), '--ignore-hashes', contains=contains)

    # ---- the verification paths -------------------------------------------------------------

    def test_real_1575_install_upgrades_with_the_script_and_rolls_back_byte_for_byte(self):
        self.write('AGENTS.md', '# Unrelated\n')
        self.write('.claude/agents/custom.md', '---\nname: custom\n---\nKeep')
        with U.renderer(BASE, '1.5.7.5') as old, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, old.main(['install', '--target', str(self.root), '--update-agents-md']))
        (self.root / I.ENGINEER).chmod(0o640)
        before, modes, backup = self.snapshot(), self.modes(), self.backup()
        done = python_run(BASE / 'scripts/upgrade.py', '--target', self.root, '--backup-dir', backup)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn(f'1.5.7.5 -> {I.RELEASE}; prior ownership and bytes verified', done.stdout)
        self.run_cli('check')
        self.assertEqual(I.VERSION, F.read_manifest(self.root)['version'])
        self.assertEqual(0o640, stat.S_IMODE((self.root / I.ENGINEER).stat().st_mode))
        after = self.snapshot()
        again = python_run(BASE / 'scripts/upgrade.py', '--target', self.root, '--backup-dir', self.backup('again'))
        self.assertEqual(0, again.returncode, again.stdout + again.stderr)
        self.assertEqual(after, self.snapshot())
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot())
        self.assertEqual(modes, self.modes())

    def test_upgrading_a_real_1575_install_moves_opus_and_sonnet_agents_to_the_56_models_keeping_haiku_and_efforts(self):
        def models(front_matter_files):
            found = {}
            for rel, data in front_matter_files.items():
                if not rel.startswith('.claude/agents/'):
                    continue
                front = dict(line.split(': ', 1) for line in data.decode().split('---', 2)[1].strip().splitlines())
                found[rel] = (front['model'], front['effort'])
            return found

        self.real_install('1.5.7.5')
        old = models(self.snapshot())
        # The 1.5.7.5 snapshot renders the earlier Opus and Sonnet IDs, and Haiku for the light agents.
        self.assertEqual({'claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5'}, {m for m, _ in old.values()})
        self.assertEqual(9, len(old))
        done = python_run(BASE / 'scripts/upgrade.py', '--target', self.root, '--backup-dir', self.backup())
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.run_cli('check')
        new = models(self.snapshot())
        self.assertEqual(set(old), set(new))
        retired = {'claude-opus-5-5', 'claude-sonnet-5-5'}
        self.assertFalse(retired & {m for m, _ in new.values()})
        for rel, (model, effort) in old.items():
            expected = {'claude-opus-5-5': 'claude-opus-5-6', 'claude-sonnet-5-5': 'claude-sonnet-5-6'}.get(model, model)
            self.assertEqual((expected, effort), new[rel], rel)
        for rel in (I.ENGINEER_ADVANCED, I.DIAGNOSTICS_ADVANCED, I.REVIEWER_ADVANCED):
            self.assertEqual('claude-opus-5-6', new[rel][0])
        for rel in (I.ENGINEER, I.DIAGNOSTICS, I.REVIEWER):
            self.assertEqual('claude-sonnet-5-6', new[rel][0])
        for rel in ('.claude/agents/investigator.md', I.DOCUMENTARIAN, I.TASK_CLERK):
            self.assertEqual('claude-haiku-5-5', new[rel][0])
        for path, data in self.snapshot().items():
            if path.startswith('.claude/agents/'):
                self.assertNotIn(b'claude-opus-5-5', data)
                self.assertNotIn(b'claude-sonnet-5-5', data)

    def test_script_requires_a_target_and_shares_the_installer_code_path(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            U.main(['--dry-run'])
        self.assertEqual(2, raised.exception.code)
        self.installed('1.5.7.4')
        before = self.snapshot()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, U.main(['--target', str(self.root), '--dry-run']))
        self.assertIn('Dry run: no files changed.', out.getvalue())
        self.assertEqual(before, self.snapshot())
        # An option of install.py upgrade that the script does not name is passed through.
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, U.main(['--target', str(self.root), '--max-turns', '7']))
        self.assertEqual(7, F.read_manifest(self.root)['config']['turns'])

    def test_manifest_path_for_a_version_without_a_snapshot_then_exact_rollback(self):
        self.installed('1.5.7.4', renderer='1.5.7.3', config={**F.CONFIG, 'shell_profiles': {'reviewer': 'disabled'}})
        before, modes, backup = self.snapshot(), self.modes(), self.backup()
        out, _ = self.run_cli('upgrade', '--backup-dir', str(backup), '--dry-run')
        self.assertIn(f'source version 1.5.7.4 -> {I.RELEASE}', out)
        self.assertIn('release verification was not possible', out)
        self.assertNotIn('downgrade', out)
        self.assertEqual(before, self.snapshot())
        self.assertFalse(backup.exists())
        self.run_cli('upgrade', '--backup-dir', str(backup))
        self.run_cli('check')
        self.assertNotEqual(before[AGENT], self.snapshot()[AGENT])
        record = json.loads((backup / 'recovery.json').read_bytes())['record']
        self.assertEqual((2, 'manifest', '1.5.7.4'), (record['format'], record['verification'], record['source_release']))
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot())
        self.assertEqual(modes, self.modes())

    def test_an_upgrade_verified_without_a_snapshot_and_without_a_backup_says_it_cannot_be_undone(self):
        notice = 'NOTICE: no recovery bundle'
        self.installed('1.5.7.4')
        before = self.snapshot()
        out, _ = self.run_cli('upgrade', '--dry-run')
        self.assertIn(notice, out)
        self.assertIn('old release cannot be re-rendered', out)
        self.assertIn('--backup-dir', out.split(notice, 1)[1].splitlines()[0])
        self.assertEqual(before, self.snapshot())
        out, _ = self.run_cli('upgrade')
        self.assertIn(notice, out)
        self.run_cli('check')
        # A recovery bundle, or a snapshot-verified release, needs no such notice.
        root = self.root
        self.root = root / 'with-backup'
        self.root.mkdir()
        self.installed('1.5.7.4')
        out, _ = self.run_cli('upgrade', '--backup-dir', str(self.backup('kept')))
        self.assertNotIn('no recovery bundle', out)
        self.root = root / 'snapshot'
        self.root.mkdir()
        self.installed('1.5.7.5')
        out, _ = self.run_cli('upgrade')
        self.assertNotIn('no recovery bundle', out)
        # The override cannot run without a bundle at all.
        self.root = root / 'override'
        self.root.mkdir()
        self.installed('1.5.7.4')
        _, err = self.run_cli('upgrade', '--ignore-hashes', expected=2)
        self.assertIn('--backup-dir', err)
        self.root = root

    def test_manifest_path_lists_every_mismatch_changes_nothing_and_names_the_flag(self):
        self.installed('1.5.7.4')
        (self.root / AGENT).write_bytes((self.root / AGENT).read_bytes() + b'\nlocal edit')
        (self.root / I.ENGINEER).unlink()
        err = self.refuse(contains=f'{AGENT} (modified)')
        self.assertIn(f'{I.ENGINEER} (missing)', err)
        self.assertIn('--ignore-hashes', err)
        self.assertIn('no snapshot', err)

    def test_adding_task_clerk_to_a_configuration_without_task_settings_says_it_inherits_host_tools_and_grants_no_more(self):
        notice = 'this upgrade adds Task-Clerk to a configuration that records no task settings'
        self.installed('1.5.7.5', roles=('reviewer',))
        old = F.read_manifest(self.root)['config']
        self.assertEqual(['investigator', 'reviewer'], F.read_manifest(self.root)['roles'])
        for key in ('task_tools', 'task_mcp_mode', 'task_mcp_servers'):
            self.assertNotIn(key, old)
        out, _ = self.run_cli('upgrade', '--agents', 'all', '--dry-run')
        self.assertIn(notice, out)
        self.assertIn('inherits the host', out.split(notice, 1)[1].splitlines()[0])
        self.assertIn('--task-mcp-servers', out.split(notice, 1)[1].splitlines()[0])
        out, _ = self.run_cli('upgrade', '--agents', 'all')
        self.assertIn(notice, out)
        # What is granted is unchanged: the host-inherited selection that the upgrade always produced here.
        config = F.read_manifest(self.root)['config']
        self.assertEqual('legacy', config['task_mcp_mode'])
        self.assertEqual('host-inherited', I.mcp_selection(I.TASK_CLERK, config)['mode'])
        # No notice when Task-Clerk was already installed, when its settings are chosen, or when it is not added.
        sparse = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP)}
        inherited = {**sparse, 'inherit_mcp': True, 'legacy_inherit': True}
        for name, version, schema, config, roles, options in (
                ('already', '1.5.7.5', 4, None, ('all',), ()), ('already-explicit-agents', '1.5.7.5', 4, None, ('all',), ('--agents', 'all')),
                ('already-sparse-unknown-release', '9.9', 4, sparse, ('all',), ()), ('already-sparse-older-shape', '1.5.4', 2, sparse, ('all',), ()),
                ('already-host-inherited', '1.5.7.4', 4, inherited, ('all',), ()), ('already-alone', '1.5.7.5', 4, sparse, ('task-clerk',), ('--dry-run',)),
                ('chosen', '1.5.7.5', 4, None, ('reviewer',), ('--agents', 'all', '--task-mcp-servers', 'tasks')),
                ('not-added', '1.5.7.5', 4, None, ('reviewer',), ())):
            with self.subTest(case=name):
                root = self.root
                self.root = root / name
                self.root.mkdir()
                self.installed(version, roles=roles, config=config, schema=schema)
                out, _ = self.run_cli('upgrade', *options)
                self.assertNotIn(notice, out)
                self.root = root

    def test_registered_version_never_falls_through_to_the_weaker_manifest_check(self):
        self.installed('1.5.7.5')
        path = self.root / AGENT
        path.write_bytes(path.read_bytes() + b'\nforged')
        obj = F.read_manifest(self.root)
        obj['files'][AGENT] = sha256(path.read_bytes())  # the manifest now agrees with the edited file
        F.write_manifest(self.root, obj)
        err = self.refuse(contains='No unique supported predecessor ownership contract')
        self.assertIn('--ignore-hashes', err)
        # With the genuine manifest, every mismatch is listed on the snapshot path too.
        root = self.root
        self.root = root / 'genuine'
        self.root.mkdir()
        self.installed('1.5.7.5')
        (self.root / AGENT).write_bytes(b'different')
        (self.root / I.ENGINEER).unlink()
        err = self.refuse(contains=f'{AGENT} (modified)')
        self.assertIn(f'{I.ENGINEER} (missing)', err)
        self.assertIn('--ignore-hashes', err)

    def test_a_registered_version_that_matches_none_of_its_snapshots_says_so_and_names_the_override(self):
        self.installed('1.5.7.5')
        path = self.root / AGENT
        path.write_bytes(path.read_bytes() + b'\nforged')
        obj = F.read_manifest(self.root)
        obj['files'][AGENT] = sha256(path.read_bytes())
        F.write_manifest(self.root, obj)
        for flags in ((), ('--dry-run',)):
            err = self.refuse('--backup-dir', str(self.backup('forged')), *flags)
            self.assertIn('release 1.5.7.5 is registered, but this installation matches none of its snapshots', err)
            self.assertIn('--ignore-hashes', err)
            self.assertNotIn('has no snapshot', err)
        # The refusal stays a refusal: the manifest's own checksums are never accepted for a registered version.
        self.assertIn(b'forged', path.read_bytes())

    def test_a_missing_or_unreadable_snapshot_names_the_archive_and_the_override_instead_of_an_errno(self):
        for label in ('1.5.7.5', '1.5.8-RC6'):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as folder:
                empty = Path(folder)
                with self.assertRaises(ValueError) as raised:
                    with U.renderer(empty, label):
                        pass
                message = str(raised.exception)
                self.assertIn(f'compat/{label}.zip', message)
                self.assertIn('--ignore-hashes', message)
                self.assertNotIn('Errno', message)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'compat/1.5.7.5.zip').mkdir(parents=True)
            with self.assertRaises(ValueError) as raised:
                with U.renderer(Path(folder), '1.5.7.5'):
                    pass
            self.assertIn('compat/1.5.7.5.zip', str(raised.exception))
            self.assertIn('--ignore-hashes', str(raised.exception))
        # End to end: an installer whose release archive lost compat/ refuses the upgrade of a registered version.
        self.installed('1.5.7.5')
        before = self.snapshot()
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder)
            (fake / 'scripts').mkdir()
            shutil.copy(BASE / 'scripts/upgrade.py', fake / 'scripts/upgrade.py')
            with patch.object(I, 'BASE', fake):
                _, err = self.run_cli('upgrade', expected=2)
        self.assertIn('compat/1.5.7.5.zip', err)
        self.assertIn('--ignore-hashes', err)
        self.assertNotIn('Errno', err)
        self.assertEqual(before, self.snapshot())

    def test_older_and_unknown_versions_take_the_manifest_path_and_announce_direction(self):
        for version, schema, direction in (('1.5.4', 2, 'older'), ('1.5.8-RC9', 4, 'older'), ('9.9', 4, 'newer'), ('local-build', 4, None)):
            with self.subTest(version=version):
                root = self.root
                self.root = root / f'case-{version}'
                self.root.mkdir()
                self.installed(version, schema=schema)
                out, _ = self.run_cli('upgrade', '--backup-dir', str(self.backup(f'b-{version}')))
                self.assertIn(f'source version {version} -> {I.RELEASE}', out)
                self.assertEqual('this is a downgrade' in out, direction == 'newer')
                self.assertEqual('cannot be ordered' in out, direction is None)
                self.run_cli('check')
                self.root = root

    def test_old_manifest_shapes_are_read_without_the_current_release_code(self):
        # Schema 2 has neither agents_md nor release_id; schema 3 adds agents_md for a block.
        self.installed('1.5.4', schema=2)
        raw = json.loads((self.root / I.STATE).read_bytes())
        self.assertEqual({'product', 'schema', 'version', 'config', 'files', 'layout', 'roles'}, set(raw))
        self.run_cli('upgrade')
        self.run_cli('check')
        self.assertEqual(4, F.read_manifest(self.root)['schema'])
        root = self.root
        self.root = root / 'block'
        self.root.mkdir()
        self.write('AGENTS.md', '# Unrelated\n')
        self.installed('1.5.5.1', schema=3, agents_md=True)
        self.assertIn('agents_md', json.loads((self.root / I.STATE).read_bytes()))
        self.run_cli('upgrade', '--backup-dir', str(self.backup()))
        self.run_cli('check')

    def test_manifest_without_roles_requires_an_explicit_selection(self):
        def drop(obj):
            del obj['roles']
        self.installed('1.5.7.4', edit=drop)
        self.refuse_both(contains='--agents')
        # The statement stands in for the missing roles: a narrower one cannot own every listed file.
        self.refuse('--agents', 'investigator', '--backup-dir', str(self.backup('narrow')), contains='do not own')
        self.run_cli('upgrade', '--agents', 'all', '--backup-dir', str(self.backup()))
        self.assertEqual(list(I.ROLES), F.read_manifest(self.root)['roles'])

    def test_missing_config_keys_take_restrictive_values_and_unknown_keys_are_dropped_and_reported(self):
        def edit(obj):
            del obj['config']['tools']
            obj['config']['surprise'] = True
        self.installed('1.5.7.4', edit=edit)
        out, _ = self.run_cli('upgrade')
        self.assertIn("Dropped unrecognised configuration keys: 'surprise'", out)
        self.assertIn('restrictive value: tools', out)
        config = F.read_manifest(self.root)['config']
        self.assertNotIn('surprise', config)
        self.assertEqual([], config['tools'])
        self.run_cli('check')

    def test_unknown_release_with_a_current_shape_manifest_grants_nothing_it_did_not_record(self):
        unknown = {**F.CONFIG, 'inherit_mcp': False}
        self.installed('1.5.9', config=unknown)
        old = F.read_manifest(self.root)['config']
        self.assertNotIn('shell_profiles', old)
        out, _ = self.run_cli('upgrade')
        config = F.read_manifest(self.root)['config']
        self.assertNotIn('task_tools', config)  # the old-profile rules do not apply
        self.assertEqual({r: 'disabled' for r in ('investigator', 'reviewer', 'reviewer-advanced', 'documentarian', 'task-clerk')}, config['shell_profiles'])
        self.assertIn('set to disabled', out)
        front = (self.root / AGENT).read_text().split('---')[1]
        self.assertNotIn('Bash', front.split('tools:')[1].split('\n')[0])
        self.assertNotIn('Unspecified Investigator', out)
        # The same configuration on a known release keeps that release's own default (inherited Bash).
        root = self.root
        self.root = root / 'known'
        self.root.mkdir()
        self.installed('1.5.7.4', config=unknown)
        self.run_cli('upgrade')
        self.assertNotIn('shell_profiles', F.read_manifest(self.root)['config'])

    def test_unknown_release_with_an_older_manifest_shape_gets_the_old_profile_rules(self):
        self.installed('1.5.4', schema=2, config={**F.CONFIG, 'inherit_mcp': False})
        out, _ = self.run_cli('upgrade')
        self.assertEqual([], F.read_manifest(self.root)['config']['task_tools'])
        self.assertIn('Old explicit read-only dontAsk policy becomes default', out)

    def test_migrate_treats_1575_like_the_other_current_profile_releases(self):
        config = {**F.CONFIG}
        result, notes = U.migrate('1.5.7.5', config, ['task-clerk'])
        self.assertEqual(config, result)
        # Only the backend notice: Task-Clerk now expects taskmaster unless the brief names Linear.
        self.assertEqual([U.TASK_BACKEND_NOTE], notes)
        result, notes = U.migrate('1.5.6-final', config, ['task-clerk'])
        self.assertIn('task_tools', result)

    # ---- manifest shape refusals ------------------------------------------------------------

    def test_malformed_manifests_are_refused_on_every_path(self):
        shape, schema = 'Unsupported ownership manifest shape', 'Unsupported ownership manifest schema'
        shapes = {
            'unknown field': (lambda o: o.update(extra=1), shape),
            'other product': (lambda o: o.update(product='Other'), 'Unsupported predecessor ownership'),
            'version not text': (lambda o: o.update(version=7), 'Unsupported predecessor ownership'),
            'version with control characters': (lambda o: o.update(version='1.5\nx'), shape),
            'version too long': (lambda o: o.update(version='1' * 65), shape),
            'files missing': (lambda o: o.pop('files'), shape),
            'files not a mapping': (lambda o: o.update(files=[]), 'must map paths to SHA-256'),
            'digest not sha256': (lambda o: o['files'].update({AGENT: 'abc'}), 'must map paths to SHA-256'),
            'digest uppercase': (lambda o: o['files'].update({AGENT: o['files'][AGENT].upper()}), 'must map paths to SHA-256'),
            'schema 1': (lambda o: o.update(schema=1), schema),
            'schema 5': (lambda o: o.update(schema=5), schema),
            'schema as text': (lambda o: o.update(schema='4'), schema),
            'roles not closed': (lambda o: o.update(roles=['engineer']), 'non-closed manifest agent selection'),
            'unknown role': (lambda o: o.update(roles=['nonsense']), 'Select unique agent groups'),
            'roles not a list': (lambda o: o.update(roles='all'), 'non-closed manifest agent selection'),
            'layout changed': (lambda o: o.update(layout={'.claude/agents': '.agents/agents', '.claude/skills': '.claude/skills'}), 'layout changed'),
            'config not a mapping': (lambda o: o.update(config=[]), shape),
            'block metadata invalid': (lambda o: o.update(agents_md={'created': 'yes'}), 'Invalid AGENTS.md block metadata'),
            'release_id not text': (lambda o: o.update(release_id=4), shape),
        }
        for name, (edit, message) in shapes.items():
            with self.subTest(shape=name):
                root = self.root
                self.root = root / name.replace(' ', '-')
                self.root.mkdir()
                self.installed('1.5.7.4', edit=edit)
                self.refuse_both(contains=message)
                self.root = root

    def test_duplicate_keys_and_non_finite_constants_are_refused(self):
        self.installed('1.5.7.4')
        path = self.root / I.STATE
        good = path.read_text()
        for name, text in (('duplicate key', good.replace('"product"', '"product": "TokenMiser",\n  "product"', 1)),
                           ('non-finite constant', good.replace('"turns": null', '"turns": NaN', 1)),
                           ('not JSON', 'not json'), ('not an object', '[]')):
            with self.subTest(case=name):
                path.write_text(text)
                self.assertNotEqual(good, text)
                self.refuse_both()

    def test_the_older_investigator_product_is_still_refused(self):
        self.installed('1.5.7.4')
        self.write('.claude/investigator-install.json', '{}')
        self.refuse_both(contains='Foreign installation')

    def test_missing_manifest_and_foreign_product_are_refused_and_point_to_install(self):
        self.refuse(contains='use install')
        self.assertEqual({}, self.snapshot())
        self.refuse('--backup-dir', str(self.backup()), '--ignore-hashes', contains='use install')

    def test_a_foreign_product_manifest_is_refused_with_every_file_intact_even_with_the_flag(self):
        for version in ('1.5.7.4', '1.5.7.5'):
            with self.subTest(version=version):
                root = self.root
                self.root = root / version
                self.root.mkdir()
                self.installed(version)
                obj = F.read_manifest(self.root)
                obj['product'] = 'Foreign'
                F.write_manifest(self.root, obj)
                # Nothing else is wrong, so only the product can cause the refusal.
                self.refuse_both(contains='Unsupported predecessor ownership')
                obj['product'] = 'TokenMiser'
                F.write_manifest(self.root, obj)
                self.run_cli('upgrade')
                self.root = root

    # ---- paths a manifest may name ----------------------------------------------------------

    def test_paths_outside_the_managed_set_are_refused_even_with_the_flag(self):
        for name, listed in (('agents file', 'AGENTS.md'), ('settings', '.claude/settings.json'), ('state file', I.STATE),
                             ('traversal', '../outside.md'), ('absolute', '/etc/hostname'), ('other agent', '.claude/agents/custom.md')):
            with self.subTest(path=listed):
                root = self.root
                self.root = root / name.replace(' ', '-')
                self.root.mkdir()
                self.write('AGENTS.md', 'user text\n')
                self.write('.claude/settings.json', '{}')
                self.write('.claude/agents/custom.md', 'custom')
                (self.root.parent / 'outside.md').write_text('keep')

                def add(obj, listed=listed):
                    obj['files'][listed] = sha256(b'user text\n' if listed == 'AGENTS.md' else b'')
                self.installed('1.5.7.4', edit=add)
                self.refuse_both(contains='do not own')
                self.assertEqual(b'user text\n', (self.root / 'AGENTS.md').read_bytes())
                self.root = root

    def test_a_listed_path_its_own_roles_do_not_select_is_refused(self):
        # Selecting only investigator, yet listing an engineer definition that exists on disk.
        self.write(I.ENGINEER, 'a file that belongs to the user')
        self.installed('1.5.7.4', roles=('investigator',), edit=lambda o: o['files'].update({I.ENGINEER: sha256(b'a file that belongs to the user')}))
        self.refuse_both(contains='do not own')
        self.assertEqual(b'a file that belongs to the user', (self.root / I.ENGINEER).read_bytes())
        # Even when the upgrade itself selects the file, a listing that the old selection does not own is refused.
        self.refuse('--agents', 'all', '--backup-dir', str(self.backup('wide')), '--ignore-hashes', contains='do not own')

    def test_knowledge_files_are_listed_only_when_the_old_config_selected_them(self):
        knowledge = '.claude/skills/tokenmiser-knowledge/SKILL.md'
        self.write(knowledge, 'user skill')
        self.installed('1.5.7.4', edit=lambda o: o['files'].update({knowledge: sha256(b'user skill')}))
        self.refuse_both(contains='do not own')
        self.assertEqual(b'user skill', (self.root / knowledge).read_bytes())

    def knowledge_edit(self, listed):
        """Mark the config as a knowledge install and list (and write) only the given knowledge files."""
        def edit(obj):
            obj['config']['knowledge'] = True
            for name in listed:
                obj['files'][name] = sha256(f'knowledge {name}'.encode())
        for name in listed:
            self.write(name, f'knowledge {name}')
        return edit

    def test_a_knowledge_install_must_list_every_knowledge_file_every_release_rendered(self):
        everything = sorted(I.KNOWLEDGE_FILES)
        for name, listed in (('none listed', []), ('one missing', everything[1:]), ('only the skill file', everything[:1])):
            with self.subTest(case=name):
                root = self.root
                self.root = root / name.replace(' ', '-')
                self.root.mkdir()
                self.installed('1.5.7.4', edit=self.knowledge_edit(listed))
                self.refuse_both(contains='knowledge')
                self.assertFalse(any((self.root / f).exists() for f in everything if f not in listed))
                self.root = root

    def test_a_knowledge_install_with_an_empty_file_map_is_refused(self):
        def empty(obj):
            obj['files'].clear()
            obj['config']['knowledge'] = True
        self.installed('1.5.7.4', edit=empty)
        self.refuse_both(contains='knowledge')
        self.assertFalse((self.root / '.claude/skills/tokenmiser-knowledge').exists())

    def test_a_recorded_task_server_selection_is_not_mixed_with_exact_task_tools_in_an_unrecognised_release(self):
        # task_mcp_servers without task_mcp_mode: an exact tool list beside it would be refused as invalid.
        for flag in ((), ('--ignore-hashes',)):
            with self.subTest(flag=flag):
                root = self.root
                self.root = root / f'servers-{len(flag)}'
                self.root.mkdir()
                self.installed('1.5.4', schema=2, config={**F.CONFIG, 'task_mcp_servers': ['tasks']})
                config = F.read_manifest(self.root)['config']
                self.assertNotIn('task_mcp_mode', config)
                self.run_cli('upgrade', '--backup-dir', str(self.backup(f'servers-{len(flag)}')), *flag)
                config = F.read_manifest(self.root)['config']
                self.assertNotIn('task_tools', config)
                self.assertEqual(['tasks'], config['task_mcp_servers'])
                self.assertEqual(['tasks'], I.mcp_selection(I.TASK_CLERK, config)['servers'])
                self.root = root

    def test_legitimate_knowledge_installs_of_every_snapshot_release_still_upgrade(self):
        for renderer in sorted(U.RELEASES):
            with self.subTest(renderer=renderer):
                root = self.root
                self.root = root / renderer
                self.root.mkdir()
                with U.renderer(BASE, renderer) as old:
                    config = {**F.CONFIG, 'knowledge': True}
                    old.apply(self.root, old.plan(self.root, 'install', config, None, None, False, ['all']))
                obj = F.read_manifest(self.root)
                self.assertTrue(set(I.KNOWLEDGE_FILES) <= set(obj['files']))
                obj['version'] = '9.9-unknown'
                F.write_manifest(self.root, obj)
                self.run_cli('upgrade', '--backup-dir', str(self.backup(renderer)))
                self.assertTrue(F.read_manifest(self.root)['config']['knowledge'])
                self.assertTrue(set(I.KNOWLEDGE_FILES) <= set(F.read_manifest(self.root)['files']))
                self.root = root

    def test_the_required_knowledge_files_are_what_every_snapshot_release_rendered(self):
        common = None
        for label in U.RELEASES:
            with U.renderer(BASE, label) as old:
                rendered = {p for p in old.render({**F.CONFIG, 'knowledge': True}, False, ['all']) if p in I.KNOWLEDGE_FILES or 'tokenmiser-knowledge' in p}
            common = rendered if common is None else common & rendered
        self.assertEqual(common, set(I.KNOWLEDGE_REQUIRED))
        self.assertTrue(set(I.KNOWLEDGE_REQUIRED) <= set(I.KNOWLEDGE_FILES))

    def test_task_selector_modes_in_an_unrecognised_release_are_not_mixed_with_exact_task_tools(self):
        # A real install made with an explicit selection records a task selector mode; an unknown older release
        # must not gain an exact tool list beside it.
        self.real_install('1.5.8-RC6', '--native-only')
        obj = F.read_manifest(self.root)
        self.assertIn('task_mcp_mode', obj['config'])
        obj['version'] = '9.9-unknown'
        F.write_manifest(self.root, obj)
        self.run_cli('upgrade', '--backup-dir', str(self.backup('plain')))
        self.assertNotIn('task_tools', F.read_manifest(self.root)['config'])
        self.run_cli('check')

    def test_relabelled_and_verified_upgrades_of_the_same_install_are_identical(self):
        for label in ('1.5.7-final', '1.5.8-RC1', '1.5.8-RC6'):
            for options in (('--native-only',), ('--mcp-tools', 'trace_path'), ('--agents', 'reviewer', 'task-clerk', '--native-only')):
                with self.subTest(label=label, options=options):
                    root = self.root
                    results = {}
                    for kind in ('verified', 'relabelled', 'flag'):
                        self.root = root / f'{label}-{"-".join(options)}-{kind}'.replace('--', '')
                        self.root.mkdir()
                        self.real_install(label, *options)
                        if kind != 'verified':
                            obj = F.read_manifest(self.root)
                            obj['version'] = '9.9-unknown'
                            F.write_manifest(self.root, obj)
                        extra = ('--ignore-hashes',) if kind == 'flag' else ()
                        self.run_cli('upgrade', '--backup-dir', str(self.backup(f'b-{label}-{"-".join(options)}-{kind}'.replace('--', ''))), *extra)
                        results[kind] = self.snapshot()
                    self.root = root
                    self.assertEqual(results['verified'], results['relabelled'])
                    self.assertEqual(results['verified'], results['flag'])

    def test_a_retired_path_is_deleted_only_when_the_manifest_lists_it_and_is_otherwise_never_adopted(self):
        retired = '.claude/agents/retired-helper.md'
        self.write(retired, 'old managed file')
        self.write('.claude/agents/unlisted-retired.md', 'user file')
        self.installed('1.5.7.4', edit=lambda o: o['files'].update({retired: sha256(b'old managed file')}))
        # Today the retired list is empty, so a listed path outside the managed set is refused.
        self.refuse_both(contains='do not own')
        with patch.object(I, 'RETIRED_FILES', frozenset({retired, '.claude/agents/unlisted-retired.md'})):
            before, modes, backup = self.snapshot(), self.modes(), self.backup()
            out, _ = self.run_cli('upgrade', '--backup-dir', str(backup))
            self.assertIn(f'REMOVE: {retired}', out)
            self.assertFalse((self.root / retired).exists())
            self.assertEqual(b'user file', (self.root / '.claude/agents/unlisted-retired.md').read_bytes())
            self.run_cli('rollback', '--backup-dir', str(backup))
            self.assertEqual(before, self.snapshot())
            self.assertEqual(modes, self.modes())

    def test_a_retired_path_must_still_match_its_checksum_without_the_flag(self):
        retired = '.claude/agents/retired-helper.md'
        self.write(retired, 'edited by the user')
        self.installed('1.5.7.4', edit=lambda o: o['files'].update({retired: sha256(b'what was installed')}))
        with patch.object(I, 'RETIRED_FILES', frozenset({retired})):
            self.refuse(contains=f'{retired} (modified)')
            self.run_cli('upgrade', '--backup-dir', str(self.backup()), '--ignore-hashes')
            self.assertFalse((self.root / retired).exists())

    def test_files_the_new_release_no_longer_renders_are_removed_when_the_old_selection_owned_them(self):
        knowledge = '.claude/skills/tokenmiser-knowledge/SKILL.md'
        self.installed('1.5.7.4', edit=self.knowledge_edit(sorted(I.KNOWLEDGE_FILES)))
        before, backup = self.snapshot(), self.backup()
        self.run_cli('upgrade', '--no-knowledge', '--backup-dir', str(backup))
        self.assertFalse((self.root / knowledge).exists())
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot())

    def test_an_unowned_destination_file_is_refused_even_with_the_flag(self):
        self.installed('1.5.7.4', roles=('investigator',))
        self.write(I.ENGINEER, 'the user own engineer agent')
        self.refuse('--agents', 'all', '--backup-dir', str(self.backup('plain')), contains='Unowned destination file')
        self.refuse('--agents', 'all', '--backup-dir', str(self.backup('flag')), '--ignore-hashes', contains='Unowned destination file')
        self.assertEqual(b'the user own engineer agent', (self.root / I.ENGINEER).read_bytes())

    def test_symlinks_hard_links_and_layout_changes_are_refused_even_with_the_flag(self):
        self.installed('1.5.7.4')
        path = self.root / AGENT
        data = path.read_bytes()
        other = Path(self.temp.name) / 'elsewhere.md'
        other.write_bytes(data)
        path.unlink()
        path.symlink_to(other)
        self.refuse_both(contains='Unsafe file')
        path.unlink()
        path.write_bytes(data)
        os.link(path, Path(self.temp.name) / 'hardlink.md')
        self.refuse_both(contains='Unsafe file')
        (Path(self.temp.name) / 'hardlink.md').unlink()
        agents = self.root / '.claude/agents'
        moved = Path(self.temp.name) / 'moved-agents'
        agents.rename(moved)
        agents.symlink_to(moved)
        self.refuse_both(contains='directory alias')

    def aliases(self):
        return {name: os.readlink(self.root / '.claude' / name) for name in ('agents', 'skills') if (self.root / '.claude' / name).is_symlink()}

    def test_the_supported_alias_layout_upgrades_on_the_manifest_and_override_paths_and_rolls_back_exactly(self):
        for kind, version, flag in (('manifest', '1.5.7.4', ()), ('flag', '1.5.7.4', ('--ignore-hashes',)),
                                    ('manifest-unknown', '1.5.9', ()), ('flag-absolute', '1.5.7.4', ('--ignore-hashes',))):
            with self.subTest(kind=kind):
                root = self.root
                self.root = root / kind
                self.root.mkdir()
                self.shared(absolute=kind.endswith('absolute'))
                self.write('.agents/agents/custom.md', '---\nname: custom\n---\nKeep')
                self.installed(version)
                if flag:
                    (self.root / AGENT).write_bytes((self.root / AGENT).read_bytes() + b'\nlocal edit')
                physical = '.agents/agents/investigator.md'  # the file listing shows the physical path
                before, modes, folders, links = self.snapshot(), self.modes(), self.directories(), self.aliases()
                self.assertEqual(2, len(links))
                self.assertEqual(I.ALIASES, F.read_manifest(self.root)['layout'])
                backup = self.backup(kind)
                out, _ = self.run_cli('upgrade', '--backup-dir', str(backup), *flag)
                self.assertIn('ALIAS: .claude/agents -> .agents/agents', out)
                self.run_cli('check')
                self.assertEqual(links, self.aliases())
                self.assertEqual(I.ALIASES, F.read_manifest(self.root)['layout'])
                self.assertTrue((self.root / AGENT).samefile(self.root / '.agents/agents/investigator.md'))
                self.assertEqual(I.VERSION, F.read_manifest(self.root)['version'])
                self.assertEqual(before['.agents/agents/custom.md'], self.snapshot()['.agents/agents/custom.md'])
                self.assertNotEqual(before[physical], self.snapshot()[physical])
                self.run_cli('rollback', '--backup-dir', str(backup))
                self.assertEqual(before, self.snapshot())
                self.assertEqual(modes, self.modes())
                self.assertEqual(folders, self.directories())
                self.assertEqual(links, self.aliases())
                self.root = root

    def test_a_layout_that_differs_from_the_recorded_one_is_refused_on_the_manifest_and_override_paths(self):
        self.installed('1.5.7.4')
        # The manifest recorded physical directories; the directories have since become aliases.
        for name in ('agents', 'skills'):
            physical = self.root / '.agents' / name
            physical.parent.mkdir(exist_ok=True)
            (self.root / '.claude' / name).rename(physical)
            (self.root / '.claude' / name).symlink_to('../.agents/' + name, target_is_directory=True)
        self.refuse_both(contains='layout changed')

    def test_the_workspace_lock_is_never_bypassed(self):
        self.installed('1.5.7.4')
        with I.workspace_lock(self.root):
            self.refuse_both(contains='Another installer holds the workspace lock')

    def test_an_active_guarded_shell_is_never_bypassed(self):
        guard = {'roles': ['investigator'], 'project': str(self.root), 'scripts': str(BASE / 'scripts'), 'identity': 'a' * 64,
                 'run_id': 'b' * 32, 'cli_sha256': 'c' * 64, 'created_settings': False}
        self.installed('1.5.7.4', edit=lambda o: o['config'].update(shell_guard=guard, shell_profiles={'investigator': 'read-only'}))
        self.refuse_both(contains='Deactivate guarded shell')

    # ---- the flag ---------------------------------------------------------------------------

    def test_the_flag_needs_a_backup_directory_and_only_the_upgrade_action(self):
        self.installed('1.5.7.4')
        before = self.snapshot()
        self.run_cli('upgrade', '--ignore-hashes', expected=2)
        self.run_cli('upgrade', '--ignore-hashes', '--dry-run', expected=2)
        for action in ('install', 'check', 'uninstall', 'list', 'permissions', 'add', 'remove', 'global-search', 'shell-profile'):
            with self.subTest(action=action):
                self.run_cli(action, '--ignore-hashes', expected=2)
        _, err = self.run_cli('rollback', '--backup-dir', str(self.backup()), '--ignore-hashes', expected=2)
        self.assertIn('only with the upgrade action', err)
        self.assertEqual(before, self.snapshot())
        self.assertFalse(self.backup().exists())

    def test_the_flag_overwrites_edits_recreates_missing_files_reports_each_and_rolls_back(self):
        self.installed('1.5.7.4', renderer='1.5.7.3', config={**F.CONFIG, 'shell_profiles': {'reviewer': 'disabled'}})
        edited = self.root / AGENT
        edited.write_bytes(edited.read_bytes() + b'\nlocal edit')
        (self.root / I.ENGINEER).unlink()
        before, modes, backup = self.snapshot(), self.modes(), self.backup()
        out, _ = self.run_cli('upgrade', '--backup-dir', str(backup), '--ignore-hashes', '--dry-run')
        self.assertIn(f'IGNORED HASH: {AGENT} (modified)', out)
        self.assertIn(f'IGNORED HASH: {I.ENGINEER} (missing)', out)
        self.assertEqual(before, self.snapshot())
        self.assertFalse(backup.exists())
        self.run_cli('upgrade', '--backup-dir', str(backup), '--ignore-hashes')
        self.run_cli('check')
        self.assertNotIn(b'local edit', (self.root / AGENT).read_bytes())
        self.assertTrue((self.root / I.ENGINEER).exists())
        record = json.loads((backup / 'recovery.json').read_bytes())['record']
        self.assertEqual(('ignore-hashes', '1.5.7.4'), (record['verification'], record['source_release']))
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot())
        self.assertEqual(modes, self.modes())
        self.assertIn(b'local edit', (self.root / AGENT).read_bytes())

    def tampered_source(self):
        """A source tree whose 1.5.7.5 snapshot has the wrong checksum and would write a marker if executed."""
        src = Path(self.temp.name) / 'src'
        shutil.copytree(BASE / 'templates', src / 'templates')
        shutil.copytree(BASE / 'skills/tokenmiser-knowledge', src / 'skills/tokenmiser-knowledge')
        (src / 'scripts').mkdir()
        shutil.copy(BASE / 'scripts/upgrade.py', src / 'scripts/upgrade.py')
        marker = Path(self.temp.name) / 'marker'
        (src / 'compat').mkdir()
        with zipfile.ZipFile(src / 'compat/1.5.7.5.zip', 'w') as z:
            z.writestr('scripts/install.py', f"open({str(marker)!r}, 'w').write('ran')\nVERSION = '1.5.7.5'\nPRODUCT = 'TokenMiser'\n")
        return src, marker

    def test_the_flag_runs_no_snapshot_code_for_a_registered_version(self):
        self.installed('1.5.7.5')
        (self.root / AGENT).write_bytes(b'edited')
        src, marker = self.tampered_source()
        with patch.object(I, 'BASE', src):
            self.run_cli('upgrade', '--backup-dir', str(self.backup()), '--ignore-hashes')
        self.assertFalse(marker.exists())
        self.assertEqual(I.VERSION, F.read_manifest(self.root)['version'])

    def test_a_tampered_snapshot_is_refused_before_any_of_its_code_runs(self):
        self.installed('1.5.7.5')
        src, marker = self.tampered_source()
        before = self.snapshot()
        with patch.object(I, 'BASE', src):
            _, err = self.run_cli('upgrade', expected=2)
        self.assertIn('integrity failure', err)
        self.assertFalse(marker.exists())
        self.assertEqual(before, self.snapshot())

    def test_the_flag_also_covers_the_current_release_and_never_changes_unowned_files(self):
        self.installed(I.VERSION, schema=4, renderer='1.5.7.5', edit=lambda o: o.update(release_id=I.RELEASE))
        (self.root / AGENT).write_bytes(b'edited')
        self.write('.claude/agents/custom.md', 'custom')
        custom = self.snapshot()['.claude/agents/custom.md']
        self.run_cli('upgrade', '--backup-dir', str(self.backup()), '--ignore-hashes')
        self.run_cli('check')
        self.assertEqual(custom, self.snapshot()['.claude/agents/custom.md'])

    def test_a_file_that_changes_during_planning_is_refused_unless_the_flag_is_given(self):
        original = I.plan
        def delete(root):
            (root / I.ENGINEER).unlink(missing_ok=True)
        def edit(root):
            (root / I.ENGINEER).write_bytes((root / I.ENGINEER).read_bytes() + b'\nraced edit')
        for change, refusal in ((delete, 'Predecessor changed during upgrade planning'), (edit, 'Modified managed file')):
            for flag in (False, True):
                with self.subTest(change=change.__name__, flag=flag):
                    root = self.root
                    self.root = root / f'{change.__name__}-{flag}'
                    self.root.mkdir()
                    self.installed('1.5.7.4')
                    before = self.snapshot()
                    options = ('--backup-dir', str(self.backup(f'b-{change.__name__}-{flag}')), *(('--ignore-hashes',) if flag else ()))
                    def racing(root_, action, config, raw, owned, *args, change=change, **kwargs):
                        change(root_)
                        return original(root_, action, config, raw, owned, *args, **kwargs)
                    with patch.object(I, 'plan', side_effect=racing):
                        if flag:
                            self.run_cli('upgrade', *options)
                            self.assertTrue((self.root / I.ENGINEER).exists())
                            self.assertNotIn(b'raced edit', (self.root / I.ENGINEER).read_bytes())
                        else:
                            _, err = self.run_cli('upgrade', *options, expected=2)
                            self.assertIn(refusal, err)
                            (self.root / I.ENGINEER).write_bytes(before[I.ENGINEER])
                            self.assertEqual(before, self.snapshot())
                    self.root = root

    # ---- the AGENTS.md block ----------------------------------------------------------------

    def block_install(self, newline='\n', version='1.5.7.4'):
        original = newline.join(['# Project rules', 'Keep this.', '']).encode()
        (self.root / 'AGENTS.md').write_bytes(original)
        self.installed(version, agents_md=True)
        return original

    def test_block_install_needs_a_backup_and_the_old_block_is_printed_then_replaced_as_a_whole(self):
        original = self.block_install()
        before, modes = self.snapshot(), self.modes()
        self.refuse(contains='--backup-dir is required')
        backup = self.backup()
        out, _ = self.run_cli('upgrade', '--backup-dir', str(backup))
        self.assertIn('Existing AGENTS.md block, replaced as a whole', out)
        self.assertIn(I.BEGIN.decode(), out)
        self.run_cli('check')
        document = (self.root / 'AGENTS.md').read_bytes()
        self.assertTrue(document.startswith(original))
        self.assertEqual(1, document.count(I.BEGIN))
        obj = F.read_manifest(self.root)
        self.assertEqual(original, I.remove_block(document, obj['agents_md'], obj['roles']))
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot())
        self.assertEqual(modes, self.modes())

    def test_an_edit_between_the_markers_is_undetectable_so_it_is_printed_replaced_and_recoverable(self):
        self.block_install()
        path = self.root / 'AGENTS.md'
        path.write_bytes(path.read_bytes().replace(I.END, b'A local note inside the block.\n' + I.END, 1))
        before, backup = self.snapshot(), self.backup()
        out, _ = self.run_cli('upgrade', '--backup-dir', str(backup))
        self.assertIn('A local note inside the block.', out)
        self.assertNotIn(b'A local note inside the block.', path.read_bytes())
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot())

    def test_a_crlf_block_is_replaced_and_restored_exactly(self):
        self.block_install(newline='\r\n')
        before, backup = self.snapshot(), self.backup()
        self.run_cli('upgrade', '--backup-dir', str(backup), '--ignore-hashes')
        document = (self.root / 'AGENTS.md').read_bytes()
        self.assertNotRegex(document, rb'(?<!\r)\n')
        self.run_cli('check')
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot())

    def test_the_block_can_be_dropped_for_the_rule_file_on_upgrade(self):
        original = self.block_install()
        before, backup = self.snapshot(), self.backup()
        self.run_cli('upgrade', '--claude-rule', '--backup-dir', str(backup))
        self.assertEqual(original, (self.root / 'AGENTS.md').read_bytes())
        self.assertTrue((self.root / I.RULE).exists())
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot())

    def test_rollback_removes_the_directories_the_upgrade_created_and_keeps_every_other_one(self):
        for kind, version, flag in (('snapshot', '1.5.7.5', ()), ('manifest', '1.5.7.4', ()), ('flag', '1.5.7.4', ('--ignore-hashes',))):
            with self.subTest(kind=kind):
                root = self.root
                self.root = root / kind
                self.root.mkdir()
                self.block_install(version=version)
                before, folders, backup = self.snapshot(), self.directories(), self.backup(kind)
                self.assertNotIn('.claude/rules', folders)
                self.run_cli('upgrade', '--claude-rule', '--backup-dir', str(backup), *flag)
                self.assertIn('.claude/rules', self.directories() - folders)
                record = json.loads((backup / 'recovery.json').read_bytes())['record']
                self.assertEqual(['.claude/rules'], record['created_directories'])
                self.run_cli('rollback', '--backup-dir', str(backup), '--dry-run')
                self.assertIn('.claude/rules', self.directories())
                self.run_cli('rollback', '--backup-dir', str(backup))
                self.assertEqual(before, self.snapshot())
                self.assertEqual(folders, self.directories())
                self.root = root
        # A directory that was already there, even empty, is not the upgrade's to remove.
        self.root = root / 'existing'
        self.root.mkdir()
        self.block_install()
        (self.root / '.claude/rules').mkdir()
        folders, backup = self.directories(), self.backup('existing')
        self.run_cli('upgrade', '--claude-rule', '--backup-dir', str(backup))
        self.assertEqual([], json.loads((backup / 'recovery.json').read_bytes())['record']['created_directories'])
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(folders, self.directories())
        self.root = root

    def test_rollback_after_an_interrupted_upgrade_and_in_an_alias_layout_leaves_no_created_directory(self):
        class Crash(BaseException):
            pass
        self.shared()
        self.installed('1.5.7.5', roles=('reviewer',))
        before, folders, backup = self.snapshot(), self.directories(), self.backup('alias')
        original = I.put
        def crash(root_, rel, data, mode=None):
            original(root_, rel, data, mode)
            if rel.startswith('.claude/skills/tokenmiser-tasks/references/'):
                raise Crash()
        with patch.object(I, 'put', side_effect=crash), self.assertRaises(Crash):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                I.main(['upgrade', '--target', str(self.root), '--backup-dir', str(backup), '--agents', 'all'])
        self.assertTrue(self.directories() - folders)
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot())
        self.assertEqual(folders, self.directories())
        # The same upgrade completed, then rolled back.
        backup = self.backup('alias-complete')
        self.run_cli('upgrade', '--backup-dir', str(backup), '--agents', 'all')
        created = json.loads((backup / 'recovery.json').read_bytes())['record']['created_directories']
        self.assertIn('.agents/skills/tokenmiser-tasks/references', created)
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot())
        self.assertEqual(folders, self.directories())

    def test_a_failed_apply_leaves_no_directory_it_created(self):
        self.block_install()
        before, folders, backup = self.snapshot(), self.directories(), self.backup()
        original = I.put
        for fail_at in range(1, 13):
            with self.subTest(fail_at=fail_at):
                count = []
                def failing(root_, rel, data, mode=None, count=count, fail_at=fail_at):
                    count.append(rel)
                    if len(count) == fail_at:
                        raise OSError('simulated write failure')
                    original(root_, rel, data, mode)
                with patch.object(I, 'put', side_effect=failing):
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(2, I.main(['upgrade', '--target', str(self.root), '--claude-rule', '--backup-dir', str(backup)]))
                self.assertEqual(before, self.snapshot())
                self.assertEqual(folders, self.directories())
                shutil.rmtree(backup)

    def test_a_structural_failure_in_the_block_is_refused_even_with_the_flag(self):
        begin, end, anchor = I.BEGIN, I.END, I.ANCHOR
        def mutate(document):
            yield 'end marker missing', document.replace(end, b'', 1)
            yield 'begin marker missing', document.replace(begin, b'', 1)
            yield 'begin marker duplicated', document.replace(begin, begin + b'\n' + begin, 1)
            yield 'end marker duplicated', document.replace(end, end + b'\n' + end, 1)
            yield 'begin not on its own line', document.replace(begin, b'text ' + begin, 1)
            yield 'begin followed by text', document.replace(begin, begin + b' trailing', 1)
            yield 'end not on its own line', document.replace(end, b'text ' + end, 1)
            yield 'end followed by text', document.replace(end, end + b' trailing', 1)
            yield 'anchor missing', document.replace(anchor, b'', 1)
            yield 'anchor duplicated', document + b'\n' + anchor + b'\n'
            yield 'anchor not on its own line', document.replace(anchor, b'text ' + anchor, 1)
            yield 'markers out of order', document.replace(begin, b'@@', 1).replace(end, begin, 1).replace(b'@@', end, 1)
            yield 'binary', b'\x00' + document
        pristine = None
        for index in range(len(list(mutate(b'x')))):
            root = self.root
            self.root = root / f'case-{index}'
            self.root.mkdir()
            self.block_install()
            pristine = (self.root / 'AGENTS.md').read_bytes()
            name, text = list(mutate(pristine))[index]
            with self.subTest(case=name):
                self.assertNotEqual(pristine, text)
                (self.root / 'AGENTS.md').write_bytes(text)
                self.refuse_both()
            self.root = root

    def test_structural_region_is_exact_and_rejects_markers_out_of_order_or_an_anchor_outside_the_block(self):
        meta = {'created': False, 'newline': 'LF', 'separator': 1}
        block = I.block_bytes(meta)
        document = b'# Rules\n' + block + b'# After\n'
        start, stop = I.structural_region(document, meta)
        self.assertEqual(block, document[start:stop])
        self.assertEqual((b'# Rules\n', b'# After\n'), (document[:start], document[stop:]))
        swapped = document.replace(I.BEGIN, b'@@', 1).replace(I.END, I.BEGIN, 1).replace(b'@@', I.END, 1)
        outside = document.replace(I.ANCHOR, b'', 1) + I.ANCHOR + b'\n'
        for name, text in (('markers out of order', swapped), ('anchor outside the block', outside), ('no block', b'# Rules\n'), ('missing file', None)):
            with self.subTest(case=name), self.assertRaises(ValueError):
                I.structural_region(text, meta)

    def test_plan_itself_refuses_paths_an_unverified_manifest_has_no_right_to_name(self):
        self.installed('1.5.7.4', roles=('investigator',))
        raw = (self.root / I.STATE).read_bytes()
        owned = json.loads(raw)
        owned['files'][I.ENGINEER] = sha256(b'x')  # a managed path, but not one that investigator alone selects
        for ignore in (False, True):
            with self.subTest(ignore_hashes=ignore), self.assertRaisesRegex(ValueError, 'do not own'):
                I.plan(self.root, 'install', owned['config'], raw, owned, False, ['investigator'],
                       unverified={'ignore_hashes': ignore, 'differing': [], 'old_block': None})

    def test_a_block_separator_that_differs_from_the_recorded_metadata_is_refused(self):
        (self.root / 'AGENTS.md').write_bytes(b'# Rules without a final newline')
        self.installed('1.5.7.4', agents_md=True)
        self.assertEqual(2, F.read_manifest(self.root)['agents_md']['separator'])
        path = self.root / 'AGENTS.md'
        path.write_bytes(path.read_bytes().replace(b'\n\n' + I.BEGIN, b'\n' + I.BEGIN, 1))
        self.refuse_both(contains='separator')

    def test_block_metadata_that_cannot_be_trusted_is_refused(self):
        self.block_install()
        obj = F.read_manifest(self.root)
        for meta in ({'created': False, 'newline': 'LF'}, {'created': False, 'newline': 'CR', 'separator': 0},
                     {'created': False, 'newline': 'LF', 'separator': 3}, {'created': True, 'newline': 'LF', 'separator': 1}, 'block'):
            with self.subTest(meta=meta):
                F.write_manifest(self.root, {**obj, 'agents_md': meta})
                self.refuse_both()

    def test_a_1574_install_from_a_fixture_manifest_upgrades_to_both_delegation_destinations(self):
        # The snapshot loop cannot cover 1.5.7.4 (no snapshot exists), so this repeats every assertion of that loop
        # on a fixture manifest. Adjusted for the manifest path: the block install needs --backup-dir, also for the dry run.
        options = ('--agents', 'reviewer', 'task-clerk', '--max-turns', '19', '--mcp-server', 'graph-local',
                   '--mcp-tools', 'trace_path', '--task-tools', 'mcp__tasks__read')
        for embedded in (False, True):
            with self.subTest(embedded=embedded):
                root = self.root
                self.root = root / f'fixture-{embedded}'
                self.root.mkdir()
                self.write('AGENTS.md', '# Unrelated\n')
                self.write('.claude/settings.local.json', '{"hooks":{"custom":[]}}')
                self.write('.claude/agents/custom.md', '---\nname: custom\n---\nKeep')
                self.real_install('1.5.7.5', *options, '--update-agents-md' if embedded else '--claude-rule')
                old = F.relabel(self.root, '1.5.7.4')
                if embedded:
                    path = self.root / 'AGENTS.md'
                    path.write_bytes(path.read_bytes() + b'\n# Added later\n')
                before = self.snapshot()
                backup = lambda name, embedded=embedded: ('--backup-dir', str(self.backup(f'{name}-{embedded}'))) if embedded else ()
                out, _ = self.run_cli('upgrade', '--dry-run', *backup('dry'))
                self.assertIn(f'1.5.7.4 -> {I.RELEASE}', out)
                self.assertEqual(before, self.snapshot())
                self.run_cli('upgrade', *backup('real'))
                self.run_cli('check')
                new = F.read_manifest(self.root)
                self.assertEqual(I.VERSION, new['version'])
                self.assertEqual(old['roles'], new['roles'])
                self.assertEqual(old['layout'], new['layout'])
                self.assertEqual(4, new['schema'])
                self.assertEqual(I.RELEASE, new['release_id'])
                for key in ('turns', 'server', 'tools', 'task_tools'):
                    self.assertEqual(old['config'][key], new['config'][key])
                for rel in ('.claude/settings.local.json', '.claude/agents/custom.md'):
                    self.assertEqual(before[rel], self.snapshot()[rel])
                if embedded:
                    outside = I.remove_block((self.root / 'AGENTS.md').read_bytes(), new['agents_md'], new['roles'])
                    self.assertIn(b'# Unrelated', outside)
                    self.assertIn(b'# Added later', outside)
                else:
                    self.assertEqual(before['AGENTS.md'], (self.root / 'AGENTS.md').read_bytes())
                current = self.snapshot()
                self.run_cli('upgrade')
                self.assertEqual(current, self.snapshot())
                self.root = root

    def test_every_registered_snapshot_release_upgrades_and_rolls_back_byte_and_mode_exact(self):
        options = ('--agents', 'reviewer', 'task-clerk', '--max-turns', '19', '--mcp-server', 'graph-local',
                   '--mcp-tools', 'trace_path', '--task-tools', 'mcp__tasks__read')
        for label in U.RELEASES:
            for embedded in (False, True):
                with self.subTest(label=label, embedded=embedded):
                    root = self.root
                    self.root = root / f'{label}-{embedded}'
                    self.root.mkdir()
                    self.write('AGENTS.md', '# Unrelated\n')
                    self.real_install(label, *options, '--update-agents-md' if embedded else '--claude-rule')
                    (self.root / I.TASK_CLERK).chmod(0o640)
                    before, modes, backup = self.snapshot(), self.modes(), self.backup(f'{label}-{embedded}')
                    self.run_cli('upgrade', '--backup-dir', str(backup))
                    self.run_cli('check')
                    self.assertEqual(I.VERSION, F.read_manifest(self.root)['version'])
                    self.run_cli('rollback', '--backup-dir', str(backup))
                    self.assertEqual(before, self.snapshot())
                    self.assertEqual(modes, self.modes())
                    self.root = root

    # ---- access keys a manifest does not record ---------------------------------------------

    def test_access_keys_missing_from_a_manifest_are_read_restrictively(self):
        sparse = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP)}
        for version, schema in (('9.9-unknown', 4), ('1.5.4', 2), ('9.9-unknown', 3)):
            for flag in ((), ('--ignore-hashes',)):
                with self.subTest(version=version, schema=schema, flag=flag):
                    root = self.root
                    self.root = root / f'{version}-{schema}-{len(flag)}'
                    self.root.mkdir()
                    self.installed(version, schema=schema, config=sparse)
                    old = F.read_manifest(self.root)['config']
                    for key in ('inherit_mcp', 'legacy_inherit', 'global_mcp', 'permission_mode', 'task_tools', 'task_mcp_mode', 'task_mcp_servers'):
                        self.assertNotIn(key, old)
                    self.run_cli('upgrade', '--backup-dir', str(self.backup(f'b-{version}-{schema}-{len(flag)}')), *flag)
                    config = F.read_manifest(self.root)['config']
                    for key in ('inherit_mcp', 'legacy_inherit', 'global_mcp'):
                        self.assertIs(False, config.get(key, False), key)
                    self.assertEqual('default', config.get('permission_mode', 'default'))
                    self.assertNotEqual('legacy', config.get('task_mcp_mode'))
                    self.assertNotEqual('global', config.get('task_mcp_mode'))
                    self.assertEqual('exact', I.mcp_selection(I.ENGINEER, config)['mode'])
                    self.assertNotIn(I.mcp_selection(I.TASK_CLERK, config)['mode'], ('host-inherited', 'global-experimental'))
                    for rel in (I.ENGINEER, I.TASK_CLERK):
                        front = (self.root / rel).read_text().split('---')[1]
                        self.assertIn('permissionMode: default\n', front)
                        self.assertNotIn('mcp__*', front.split('tools: ')[1].split('\n')[0].split(', '))
                    engineer = (self.root / I.ENGINEER).read_text().split('---')[1]
                    self.assertIn('tools: Read, Grep, Glob, LSP, Edit, Write, Bash, Agent, mcp__codebase-memory-mcp__list_projects', engineer)
                    self.assertNotIn('WebFetch', engineer.split('tools:')[1].split('\n')[0])
                    self.root = root

    # ---- text printed from an unverified manifest or block -----------------------------------

    def test_display_escapes_control_characters_but_keeps_newlines_and_tabs(self):
        self.assertEqual('a\nb\tc', I.display('a\r\nb\tc'))
        self.assertEqual('\\x1b[31m\\x07\\x0d\\x00\\x9b\\x7f', I.display('\x1b[31m\x07\r\x00\x9b\x7f'))
        self.assertEqual('plain text, ünïcode ✓', I.display('plain text, ünïcode ✓'))

    def test_display_also_escapes_format_line_separator_and_paragraph_separator_characters(self):
        cases = {'\u202e': '\\u202e', '\u2066': '\\u2066', '\u200b': '\\u200b', '\u200d': '\\u200d', '\ufeff': '\\ufeff',
                 '\u00ad': '\\xad', '\u2028': '\\u2028', '\u2029': '\\u2029', '\U000e0041': '\\U000e0041'}
        for char, shown in cases.items():
            with self.subTest(char=shown):
                self.assertEqual(f'a{shown}b', I.display(f'a{char}b'))
        # Reordering and separator characters cannot reach a terminal or log line unescaped.
        hostile = 'safe\u202eevil\u2028new line\u2029paragraph\u2066x'
        self.assertEqual('safe\\u202eevil\\u2028new line\\u2029paragraph\\u2066x', I.display(hostile))
        # Printable text, newlines and tabs are unchanged.
        self.assertEqual('plain \u00fcn\u00efcode \u2713 \u65e5\u672c\n\t', I.display('plain \u00fcn\u00efcode \u2713 \u65e5\u672c\r\n\t'))

    def test_the_old_block_is_printed_escaped_but_stored_and_restored_exactly(self):
        for newline in ('\n', '\r\n'):
            with self.subTest(newline=newline):
                root = self.root
                self.root = root / ('lf' if newline == '\n' else 'crlf')
                self.root.mkdir()
                self.block_install(newline=newline)
                hostile = b'safe\ttab\x1b[31mred\x1b]0;title\x07' + '\x9b'.encode() + b'X\x08\x7fend'
                path = self.root / 'AGENTS.md'
                path.write_bytes(path.read_bytes().replace(I.END, hostile + b'\n' + I.END, 1))
                before, backup = self.snapshot(), self.backup(f'hostile-{len(newline)}')
                outputs = []
                for flag in (('--dry-run',), ()):
                    out, _ = self.run_cli('upgrade', '--backup-dir', str(backup), *flag)
                    outputs.append(out)
                    if flag:
                        self.assertEqual(before, self.snapshot())
                for out in outputs:
                    self.assertNotRegex(out, '[\x00-\x08\x0b-\x1f\x7f-\x9f]')
                    self.assertIn('\\x1b[31mred', out)
                    self.assertIn('safe\ttab', out)
                    if newline == '\r\n':
                        self.assertNotIn('\r', out)
                # What is stored is untouched by the escaping.
                record = json.loads((backup / 'recovery.json').read_bytes())['record']
                entry = next(e for e in record['entries'] if e['path'] == 'AGENTS.md')
                self.assertIn(hostile, U.decode(entry['before']))
                self.run_cli('rollback', '--backup-dir', str(backup))
                self.assertEqual(before, self.snapshot())
                self.root = root

    def test_errors_about_a_hostile_manifest_never_carry_control_characters(self):
        self.installed('1.5.7.4')
        path = self.root / I.STATE
        good = path.read_text()
        duplicate = good.replace('"product"', '"k\\u001b[31m\\u0007": 1,\n  "k\\u001b[31m\\u0007": 2,\n  "product"', 1)
        version = good.replace('"version": "1.5.7.4"', '"version": "1.5\\u001b[31mred"', 1)
        for name, text in (('duplicate key', duplicate), ('version', version)):
            with self.subTest(case=name):
                self.assertNotEqual(good, text)
                path.write_text(text)
                for flag in ((), ('--ignore-hashes',)):
                    before = self.snapshot()
                    _, err = self.run_cli('upgrade', '--backup-dir', str(self.backup(f'e-{name}-{len(flag)}')), *flag, expected=2)
                    self.assertNotRegex(err, '[\x00-\x08\x0b-\x1f\x7f-\x9f]')
                    self.assertEqual(before, self.snapshot())

    # ---- labels for unregistered versions ---------------------------------------------------

    def test_an_unregistered_version_that_equals_a_registry_key_or_current_is_still_unrecognised(self):
        for version in ('1.5.7-final', '1.5.8-RC1', 'current', '1.5.7-RC1', '1.5.7.1-RC1'):
            with self.subTest(version=version):
                self.assertNotIn(version, {v for v, _, _ in U.RELEASES.values()} | {I.VERSION})
                self.assertNotIn(U.lenient_label(version, I), set(U.RELEASES) | {'current', '1.5.7.4'})
                root = self.root
                self.root = root / version
                self.root.mkdir()
                self.installed(version, config={**F.CONFIG, 'inherit_mcp': False})
                out, _ = self.run_cli('upgrade')
                self.assertIn(f'source version {version} -> ', out)
                config = F.read_manifest(self.root)['config']
                self.assertEqual({r: 'disabled' for r in ('investigator', 'reviewer', 'reviewer-advanced', 'documentarian', 'task-clerk')},
                                 config['shell_profiles'])
                self.root = root
        # Registered versions and the one removed release keep their labels.
        self.assertEqual('current', U.lenient_label(I.VERSION, I))
        self.assertEqual('1.5.8-RC6', U.lenient_label('1.5.8', I))
        self.assertEqual('1.5.7.5', U.lenient_label('1.5.7.5', I))
        self.assertEqual('1.5.7.4', U.lenient_label('1.5.7.4', I))

    # ---- recovery bundles -------------------------------------------------------------------

    def test_recovery_format_one_is_still_read_and_unknown_records_are_refused(self):
        self.installed('1.5.7.5', renderer='1.5.7.5')
        # A snapshot-path upgrade from a different release so that real files change.
        root = self.root
        self.root = root / 'legacy'
        self.root.mkdir()
        self.installed('1.5.7.3', renderer='1.5.7.3', config={**F.CONFIG, 'shell_profiles': {'reviewer': 'disabled'}})
        before, backup = self.snapshot(), self.backup()
        self.run_cli('upgrade', '--backup-dir', str(backup))
        file = backup / 'recovery.json'
        obj = json.loads(file.read_bytes())
        self.assertEqual(('snapshot', 2), (obj['record']['verification'], obj['record']['format']))

        def rewrite(**changes):
            record = dict(obj['record'])
            for key, value in changes.items():
                if value is None:
                    record.pop(key, None)
                else:
                    record[key] = value
            file.write_text(json.dumps({'record': record, 'sha256': U.plan_digest(record)}))
        after = self.snapshot()
        for name, changes in (('format 3', {'format': 3}), ('unknown verification', {'verification': 'other'}),
                              ('format 1 with a verification field', {'format': 1}),
                              ('format 2 without a verification field', {'verification': None}),
                              ('snapshot with a free-text source', {'source_release': '1.5.9'}),
                              ('manifest with a malformed source', {'verification': 'manifest', 'source_release': 'a b'})):
            with self.subTest(case=name):
                rewrite(**changes)
                self.run_cli('rollback', '--backup-dir', str(backup), expected=2)
                self.assertEqual(after, self.snapshot())
        # A real format 1 record has neither a verification kind nor a directory list.
        rewrite(format=1, verification=None)
        self.run_cli('rollback', '--backup-dir', str(backup), expected=2)
        self.assertEqual(after, self.snapshot())
        rewrite(format=1, verification=None, created_directories=None)
        self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertEqual(before, self.snapshot())

    def test_recovery_bundles_of_every_kind_keep_their_integrity_privacy_and_state_checks(self):
        for kind in ('snapshot', 'manifest', 'ignore-hashes'):
            with self.subTest(kind=kind):
                root = self.root
                self.root = root / kind
                self.root.mkdir()
                version = '1.5.7.5' if kind == 'snapshot' else '1.5.7.4'
                self.installed(version, renderer='1.5.7.3' if kind != 'snapshot' else '1.5.7.5',
                               config={**F.CONFIG, 'shell_profiles': {'reviewer': 'disabled'}} if kind != 'snapshot' else None)
                before, backup = self.snapshot(), self.backup(kind)
                flag = ('--ignore-hashes',) if kind == 'ignore-hashes' else ()
                self.run_cli('upgrade', '--backup-dir', str(backup), *flag)
                after = self.snapshot()
                file = backup / 'recovery.json'
                raw = file.read_bytes()
                obj = json.loads(raw)
                self.assertEqual(kind, obj['record']['verification'])
                obj['record']['entries'][0]['before'] = U.encoded(b'forged')  # digest not recomputed
                file.write_text(json.dumps(obj))
                self.run_cli('rollback', '--backup-dir', str(backup), expected=2)
                self.assertEqual(after, self.snapshot())
                file.write_bytes(raw)
                file.chmod(0o644)
                self.run_cli('rollback', '--backup-dir', str(backup), expected=2)
                file.chmod(0o600)
                # A file changed by someone else after the upgrade is neither the old nor the new bytes.
                (self.root / AGENT).write_bytes(b'later edit')
                self.run_cli('rollback', '--backup-dir', str(backup), expected=2)
                self.assertEqual(b'later edit', (self.root / AGENT).read_bytes())
                (self.root / AGENT).write_bytes(after[AGENT])
                other = self.root.parent / 'other-harness'
                other.mkdir(exist_ok=True)
                saved, self.root = self.root, other
                self.run_cli('rollback', '--backup-dir', str(backup), expected=2)
                self.root = saved
                self.run_cli('rollback', '--backup-dir', str(backup))
                self.assertEqual(before, self.snapshot())
                self.root = root

    def forge(self, backup, edit):
        """Change the recovery record and recompute its digest, as someone who can write the private file could."""
        file = backup / 'recovery.json'
        record = json.loads(file.read_bytes())['record']
        edit(record)
        file.write_text(json.dumps({'record': record, 'sha256': U.plan_digest(record)}))

    def test_a_tampered_recovery_record_is_refused_on_every_path_even_with_its_digest_recomputed(self):
        def entry(record, path):
            return next(e for e in record['entries'] if e['path'] == path)

        def add_path(path):
            return lambda r: r['entries'].append({'path': path, 'before': None, 'after': U.encoded(b'x'), 'before_mode': None, 'after_mode': 0o600})

        def duplicate(record):
            record['entries'].append(dict(record['entries'][0]))

        def change_mode(record):
            entry(record, AGENT)['after_mode'] = 0o777

        def drop_state(record):
            record['entries'] = [e for e in record['entries'] if e['path'] != I.STATE]

        def other_destination_manifest(record):
            state = entry(record, I.STATE)
            obj = json.loads(U.decode(state['after']))
            obj['version'] = '9.9'
            state['after'] = U.encoded(json.dumps(obj, sort_keys=True).encode())

        def forged_after(record):
            entry(record, AGENT)['after'] = U.encoded(b'forged destination bytes')

        def directories(value):
            return lambda r: r.__setitem__('created_directories', value)

        cases = (('path outside the managed set', add_path('docs/unrelated.md'), 'Invalid or duplicate recovery path'),
                 ('path above the root', add_path('../outside.md'), 'Invalid or duplicate recovery path'),
                 ('duplicate path', duplicate, 'Invalid or duplicate recovery path'),
                 ('changed mode', change_mode, 'changes existing modes'),
                 ('no ownership manifest', drop_state, 'Missing predecessor or destination ownership manifest'),
                 ('other destination release', other_destination_manifest, 'Invalid recovery destination manifest'),
                 ('other harness', lambda r: r.__setitem__('root', '/somewhere/else'), 'different release, harness or layout'),
                 ('other layout', lambda r: r.__setitem__('layout', {'.claude/agents': '.agents/agents', '.claude/skills': '.agents/skills'}), 'different release, harness or layout'),
                 ('unrelated directory to remove', directories(['unrelated']), 'Invalid recovery directory list'),
                 ('the root itself', directories(['.']), 'Invalid recovery directory list'),
                 ('directory above the root', directories(['../elsewhere']), 'Invalid recovery directory list'),
                 ('absolute directory', directories(['/tmp']), 'Invalid recovery directory list'),
                 ('directory list that is not a list', directories('.claude'), 'Invalid recovery directory list'),
                 ('non-string directory', directories([1]), 'Invalid recovery directory list'),
                 ('duplicate directory', directories(['.claude/rules', '.claude/rules']), 'Invalid recovery directory list'),
                 ('forged destination bytes', forged_after, {'snapshot': 'does not reproduce exact trusted ownership transition',
                                                             'manifest': 'Recovery refused modified or unexpected file: ' + AGENT,
                                                             'flag': 'Recovery refused modified or unexpected file: ' + AGENT}))
        for kind, version, flag in (('snapshot', '1.5.7.5', ()), ('manifest', '1.5.7.4', ()), ('flag', '1.5.7.4', ('--ignore-hashes',))):
            root = self.root
            self.root = root / kind
            self.root.mkdir()
            (self.root / 'unrelated').mkdir()
            self.block_install(version=version)
            before, folders, backup = self.snapshot(), self.directories(), self.backup(kind)
            self.run_cli('upgrade', '--claude-rule', '--backup-dir', str(backup), *flag)
            after, after_folders = self.snapshot(), self.directories()
            genuine = (backup / 'recovery.json').read_bytes()
            for name, edit, message in cases:
                with self.subTest(kind=kind, case=name):
                    self.forge(backup, edit)
                    _, err = self.run_cli('rollback', '--backup-dir', str(backup), expected=2)
                    self.assertIn(message[kind] if isinstance(message, dict) else message, err)
                    self.assertEqual(after, self.snapshot())
                    self.assertEqual(after_folders, self.directories())
                    (backup / 'recovery.json').write_bytes(genuine)
            self.run_cli('rollback', '--backup-dir', str(backup))
            self.assertEqual(before, self.snapshot())
            self.assertEqual(folders, self.directories())
            self.assertTrue((self.root / 'unrelated').is_dir())
            self.root = root

    def test_rollback_dry_run_lists_the_directories_it_would_remove_and_removes_nothing(self):
        self.block_install()
        before, backup = self.snapshot(), self.backup()
        self.run_cli('upgrade', '--claude-rule', '--backup-dir', str(backup))
        after, folders = self.snapshot(), self.directories()
        out, _ = self.run_cli('rollback', '--backup-dir', str(backup), '--dry-run')
        self.assertIn('REMOVE DIRECTORY IF EMPTY: .claude/rules/', out)
        self.assertIn('Dry run: no files changed.', out)
        self.assertEqual((after, folders), (self.snapshot(), self.directories()))
        out, _ = self.run_cli('rollback', '--backup-dir', str(backup))
        self.assertIn('REMOVE: .claude/rules/ (empty directory the upgrade created)', out)
        self.assertNotIn('IF EMPTY', out)
        self.assertEqual(before, self.snapshot())
        # An upgrade that created no directory lists none.
        root = self.root
        self.root = root / 'none'
        self.root.mkdir()
        self.installed('1.5.7.4')
        backup = self.backup('none')
        self.run_cli('upgrade', '--backup-dir', str(backup))
        out, _ = self.run_cli('rollback', '--backup-dir', str(backup), '--dry-run')
        self.assertNotIn('DIRECTORY', out)
        self.root = root

    def test_a_forged_directory_list_cannot_remove_a_directory_that_is_not_empty(self):
        root = self.root
        for name in ('one non-empty ancestor', 'every ancestor'):
            with self.subTest(case=name):
                self.root = root / name.replace(' ', '-')
                self.root.mkdir()
                self.block_install()
                before, backup = self.snapshot(), self.backup(name.replace(' ', '-'))
                self.run_cli('upgrade', '--claude-rule', '--backup-dir', str(backup))
                record = json.loads((backup / 'recovery.json').read_bytes())['record']
                # The largest list a record may hold: every distinct ancestor directory of a recorded file, once each.
                ancestors = sorted({parent.relative_to(self.root).as_posix() for e in record['entries'] for parent in I.safe(self.root, e['path']).parents
                                    if parent != self.root and self.root in parent.parents}, key=lambda t: (t.count('/'), t))
                self.assertIn('.claude', ancestors)
                self.assertGreater(len(ancestors), 3)
                listed = ['.claude'] if name == 'one non-empty ancestor' else ancestors
                self.forge(backup, lambda r, listed=listed: r.__setitem__('created_directories', listed))
                self.run_cli('rollback', '--backup-dir', str(backup))
                self.assertEqual(before, self.snapshot())
                for directory in ancestors:
                    # Only the directory that the genuine list names may go, and only when the forged list names it too.
                    self.assertEqual(directory not in listed or directory != '.claude/rules', (self.root / directory).is_dir(), directory)
        self.root = root

    def test_remove_empty_directories_skips_symbolic_links_and_non_empty_directories(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'root'
            outside = Path(folder) / 'outside'
            (root / 'real/empty').mkdir(parents=True)
            (root / 'real/full').mkdir()
            (root / 'real/full/file').write_text('x')
            (root / 'a/b/c').mkdir(parents=True)
            (outside / 'inner').mkdir(parents=True)
            (root / 'link').symlink_to(outside, target_is_directory=True)
            (root / 'leaf-link').symlink_to(outside / 'inner', target_is_directory=True)
            removed = I.remove_empty_directories(root, ['link/inner', 'leaf-link', 'real/full', 'real/empty', 'missing', 'a/b', 'a/b/c', 'a'])
            self.assertEqual({'real/empty', 'a/b/c', 'a/b', 'a'}, set(removed))
            self.assertEqual(['a/b/c', 'a/b', 'a'], [r for r in removed if r.startswith('a')])  # deepest first
            self.assertTrue((outside / 'inner').is_dir())      # reached only through a link: left alone
            self.assertTrue((root / 'link').is_symlink() and (root / 'leaf-link').is_symlink())
            self.assertTrue((root / 'real/full/file').is_file())
            self.assertFalse((root / 'real/empty').exists())

    def test_an_interrupted_manifest_or_flag_upgrade_is_recovered_exactly(self):
        class Crash(BaseException):
            pass
        for flag in (False, True):
            with self.subTest(flag=flag):
                root = self.root
                self.root = root / f'flag-{flag}'
                self.root.mkdir()
                self.installed('1.5.7.4', renderer='1.5.7.3', config={**F.CONFIG, 'shell_profiles': {'reviewer': 'disabled'}})
                before, modes, backup = self.snapshot(), self.modes(), self.backup(f'b{flag}')
                original, writes = I.put, []
                def crash(root_, rel, data, mode=None, original=original, writes=writes):
                    original(root_, rel, data, mode)
                    writes.append(rel)
                    if len(writes) == 3:
                        raise Crash()
                with patch.object(I, 'put', side_effect=crash), self.assertRaises(Crash):
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        I.main(['upgrade', '--target', str(self.root), '--backup-dir', str(backup), *(('--ignore-hashes',) if flag else ())])
                self.assertNotEqual(before, self.snapshot())
                self.run_cli('rollback', '--backup-dir', str(backup))
                self.assertEqual(before, self.snapshot())
                self.assertEqual(modes, self.modes())
                self.root = root

    def test_dry_run_writes_nothing_on_any_path(self):
        for name, version, flag in (('snapshot', '1.5.7.5', ()), ('manifest', '1.5.7.4', ()), ('flag', '1.5.7.4', ('--ignore-hashes',))):
            with self.subTest(path=name):
                root = self.root
                self.root = root / name
                self.root.mkdir()
                self.installed(version, renderer='1.5.7.5' if name == 'snapshot' else '1.5.7.3',
                               config={**F.CONFIG, 'shell_profiles': {'reviewer': 'disabled'}} if name != 'snapshot' else None)
                before, modes = self.snapshot(), self.modes()
                backup = self.backup(name)
                out, _ = self.run_cli('upgrade', '--dry-run', '--backup-dir', str(backup), *flag)
                self.assertIn('Dry run: no files changed.', out)
                self.assertIn(f'Recovery bundle will be created at {backup}', out)
                self.assertEqual(before, self.snapshot())
                self.assertEqual(modes, self.modes())
                self.assertFalse(backup.exists())
                self.root = root

    def test_intact_older_manifest_now_upgrades_but_edits_to_it_are_still_refused(self):
        # An intact installation of an unregistered version is upgraded from its manifest checksums.
        self.installed('1.5.4', schema=2)
        before = self.snapshot()
        (self.root / AGENT).write_bytes(before[AGENT] + b'\nedit')
        self.refuse(contains='--ignore-hashes')
        (self.root / AGENT).write_bytes(before[AGENT])
        self.run_cli('upgrade')
        self.run_cli('check')


if __name__ == '__main__':
    unittest.main()
