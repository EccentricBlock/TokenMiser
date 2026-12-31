"""Clean release boundaries, independent evidence verification and concurrency."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import no_taskmaster  # noqa: F401
import test_install as helpers
import upgrade_fixtures as F

I, BASE = helpers.I, helpers.BASE
spec = importlib.util.spec_from_file_location('verify_evidence', BASE / 'templates/verify_evidence.py')
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)


class CleanReleaseTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    write = helpers.InstallerTests.write
    snapshot = helpers.InstallerTests.snapshot

    def test_release_identity_and_no_version_upgrade(self):
        self.run_cli('install')
        path = self.root / I.STATE
        original = json.loads(path.read_text())
        self.assertEqual(('TokenMiser', '1.6-RC1'), (original['product'], original['version']))
        for key, val in [('product', 'Other'), ('version', '0.9.0'), ('version', '1.5.4'), ('version', '1.5.5'), ('version', '1.5.6'), ('version', '2.0.0'), ('schema', 1)]:
            path.write_text(json.dumps(dict(original, **{key: val})))
            before = self.snapshot()
            for action in ('install', 'check', 'uninstall', 'permissions'):
                self.run_cli(action, expected=2)
                self.assertEqual(before, self.snapshot())
        self.assertFalse(list((BASE/'templates').glob('*-v*.md')))
        self.assertFalse(any(p.name.startswith('v1') for p in (BASE/'tests/fixtures').iterdir()))

    def test_owning_release_replacement_preserves_custom_selection(self):
        # Isolate version-only ownership mismatch using identical rendered bytes.
        # Actual v1.5.5 owning-installer replacement is a separate release check.
        self.write('AGENTS.md', 'unrelated instructions\n')
        self.write('.claude/agents/custom.md', 'custom agent')
        before = self.snapshot()
        options = ('--agents', 'reviewer', 'task-clerk', '--update-agents-md',
                   '--max-turns', '42', '--mcp-server', 'graph-local',
                   '--mcp-tools', 'trace_path', '--task-tools', 'mcp__tasks__read')
        with patch.object(I, 'VERSION', '1.5.5'):
            self.run_cli('install', *options)
            self.run_cli('check')
        old = json.loads((self.root / I.STATE).read_text())
        owned = self.snapshot()
        for action in ('install', 'check', 'list', 'uninstall', 'permissions'):
            self.run_cli(action, expected=2)
            self.assertEqual(owned, self.snapshot())
        with patch.object(I, 'VERSION', '1.5.5'):
            self.run_cli('uninstall', '--dry-run')
            self.assertEqual(owned, self.snapshot())
            self.run_cli('uninstall')
        self.assertEqual(before, self.snapshot())
        self.run_cli('install', *options, '--dry-run')
        self.assertEqual(before, self.snapshot())
        self.run_cli('install', *options)
        self.run_cli('check')
        new = json.loads((self.root / I.STATE).read_text())
        self.assertEqual('1.6-RC1', new['version'])
        self.assertEqual({k:v for k,v in old.items() if k != 'version'},
                         {k:v for k,v in new.items() if k != 'version'})
        self.run_cli('uninstall')
        self.assertEqual(before, self.snapshot())

    def test_foreign_installation_and_orphan_block_refused(self):
        for path in ('.claude/investigator-install.json', '.claude/rules/investigator-delegation.md', 'AGENTS.md'):
            p = self.write(path, '<!-- investigator-installer:begin -->')
            before = self.snapshot()
            self.run_cli('install', expected=2)
            self.run_cli('uninstall', expected=2)
            self.assertEqual(before, self.snapshot())
            p.unlink()

    def test_manual_edits_not_adopted(self):
        self.run_cli('install', '--max-turns', '30')
        p = self.root / helpers.AGENT
        p.write_bytes(p.read_bytes().replace(b'maxTurns: 30\n', b''))
        before = self.snapshot()
        self.run_cli('install', '--unlimited-turns', expected=2)
        self.assertEqual(before, self.snapshot())

    def test_concurrent_install_excluded(self):
        with I.workspace_lock(self.root):
            proc = subprocess.run([sys.executable, '-B', str(BASE/'scripts/install.py'), 'install', '--target', str(self.root)], capture_output=True, text=True, timeout=5)
            self.assertEqual(2, proc.returncode)
            self.assertIn('workspace lock', proc.stderr)
            self.assertEqual({}, self.snapshot())
        self.run_cli('install')
        self.run_cli('check')

    def test_evidence_helper_owned_but_not_a_tool(self):
        self.run_cli('install', '--agents', 'reviewer')
        p = self.root/'.claude/tokenmiser/verify_evidence.py'
        self.assertEqual((BASE/'templates/verify_evidence.py').read_bytes(), p.read_bytes())
        for name in I.selected_agent_names(['reviewer']):
            front = (self.root/'.claude/agents'/f'{name}.md').read_text().split('---')[1]
            self.assertNotIn('verify_evidence', front)
        self.run_cli('uninstall')
        self.assertFalse(p.exists())

    def test_exact_excerpt_and_stale_hash(self):
        p = self.write('src/example.txt', '  a\n\n    b\n')
        p.write_bytes(b'  a\r\n\r\n    b\r\n')
        e = dict(id='E1', path='src/example.txt', start=1, end=3, text='  a\n\n    b', sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        def check(**kwargs):
            return V.assess(self.root, {'evidence':[dict(e, **kwargs)]})['results'][0]['status']
        self.assertEqual('match', check())
        self.assertEqual('mismatch', check(text='a\n\n    b'))
        self.assertEqual('out-of-range', check(end=4))
        p.write_bytes(b'  a\n\n    b\n')
        self.assertEqual('stale', check())

    def test_evidence_invalid_ids_ranges_paths_and_links(self):
        p = self.write('file.md', 'one\n')
        e = dict(id='E1', path='file.md', start=1, end=1, text='one', sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        for change in ({'path':'../outside'}, {'path':'/etc/passwd'}, {'path':'./file.md'}, {'start':True}, {'end':0}, {'sha256':'invalid'}, {'id':'line\nsecret'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                V.assess(self.root, {'evidence':[dict(e, **change)]})
        with self.assertRaises(ValueError): V.assess(self.root, {'evidence':[e,e]})
        (self.root/'link.md').symlink_to(p)
        with self.assertRaises(ValueError): V.assess(self.root, {'evidence':[dict(e,path='link.md')]})
        os.link(p, self.root/'hard.md')
        with self.assertRaises(ValueError): V.assess(self.root, {'evidence':[e]})

    def test_empty_claims_and_malformed_json_refused(self):
        with self.assertRaises(ValueError): V.assess(self.root, {'evidence':[]})
        p = self.write('claims.json', '{"evidence":[],"evidence":[]}')
        proc = subprocess.run([sys.executable, '-B', str(BASE/'templates/verify_evidence.py'), '--root', str(self.root), '--claims', str(p)], capture_output=True, text=True, timeout=5)
        self.assertEqual(2, proc.returncode)
        self.assertNotIn('evidence":', proc.stderr)

    def test_post_apply_verification_reports_external_change_and_preserves_it(self):
        self.run_cli('install')
        prior = self.snapshot()
        original = I.put
        def changed(root, rel, data, mode=None):
            original(root, rel, data, mode)
            if rel == I.STATE:
                (self.root / helpers.AGENT).write_text('external writer')
        with patch.object(I, 'put', side_effect=changed):
            _, err = self.run_cli('install', '--agents', 'reviewer', expected=2)
        self.assertIn('Post-apply verification failed', err)
        self.assertEqual(b'external writer', (self.root/helpers.AGENT).read_bytes())
        self.assertEqual(prior[I.STATE], (self.root/I.STATE).read_bytes())
        self.assertTrue((self.root/I.ENGINEER).is_file())

    def test_check_rejects_dry_run_and_oversized_input(self):
        self.run_cli('check', '--dry-run', expected=2)
        p = self.root/'AGENTS.md'
        with p.open('wb') as stream:
            stream.truncate(16*1024*1024+1)
        self.run_cli('install', expected=2)
        self.assertFalse((self.root/I.STATE).exists())


PRIVATE_PATHS = ('skills/taskmaster', 'scratchpad')
ARCHIVE_PREFIX = 'tokenmiser/'


def documented_archive_pathspecs(section):
    """The pathspecs of the `git archive` command that the release checklist shows: the words after `--`."""
    flat = section.replace('\\\n', ' ')
    for line in flat.splitlines():
        words = shlex.split(line) if 'archive' in line and ' -- ' in line else []
        if words[:1] == ['git'] and 'archive' in words and '--' in words:
            return words[words.index('--') + 1:]
    raise AssertionError('the release checklist shows no `git archive ... -- <pathspecs>` command')


def missing_exclusions(pathspecs):
    """The private paths that the pathspecs fail to exclude."""
    return [path for path in PRIVATE_PATHS if f':(exclude){path}' not in pathspecs]


def snapshot_problems(members, registry):
    """Every registered compatibility snapshot must be an archive member with the registered digest.

    ``members`` maps archive member names to their bytes (or None when only the name is known).
    """
    problems = []
    for label, (_, digest, _) in sorted(registry.items()):
        name = f'{ARCHIVE_PREFIX}compat/{label}.zip'
        if name not in members:
            problems.append(f'{name}: missing from the archive')
        elif members[name] is not None and hashlib.sha256(members[name]).hexdigest() != digest:
            problems.append(f'{name}: digest differs from the registered one')
    return problems


class ArchiveBoundaryTests(unittest.TestCase):
    """The private `skills/taskmaster` and `scratchpad/` must never reach a release archive, and `compat/` must."""

    @staticmethod
    def checklist():
        text = (BASE / 'docs/maintenance.md').read_text(encoding='utf-8')
        return text.split('\n## Release checklist\n', 1)[1].split('\n## ', 1)[0]

    @staticmethod
    def git_top():
        git = shutil.which('git')
        if git is None:
            raise unittest.SkipTest('git is not installed')
        top = subprocess.run([git, '-C', str(BASE), 'rev-parse', '--show-toplevel'], capture_output=True, text=True)
        if top.returncode != 0 or Path(top.stdout.strip()).resolve() != BASE.resolve():
            raise unittest.SkipTest('the source tree is not the top of a git work tree (an extracted archive)')
        return git

    def test_the_documented_archive_command_excludes_each_private_path_by_pathspec(self):
        pathspecs = documented_archive_pathspecs(self.checklist())
        self.assertIn('.', pathspecs)
        self.assertEqual([], missing_exclusions(pathspecs))

    def test_removing_a_documented_pathspec_makes_the_check_fail(self):
        section = self.checklist()
        pathspecs = documented_archive_pathspecs(section)
        for private in PRIVATE_PATHS:
            with self.subTest(path=private):
                removed = re.sub(r'''\s+['"]?:\(exclude\)''' + re.escape(private) + r'''['"]?''', '', section)
                self.assertNotEqual(section, removed)
                self.assertEqual([private], missing_exclusions(documented_archive_pathspecs(removed)))
        with self.assertRaises(AssertionError):
            documented_archive_pathspecs('Exclude skills/taskmaster and scratchpad from the archive.')
        self.assertEqual(list(PRIVATE_PATHS), missing_exclusions(['.']))
        self.assertEqual([], missing_exclusions(pathspecs))

    def test_the_snapshot_check_fails_for_a_missing_or_different_snapshot(self):
        registry = F.U.RELEASES
        every = {f'{ARCHIVE_PREFIX}compat/{label}.zip': None for label in registry}
        self.assertEqual([], snapshot_problems(every, registry))
        label = sorted(registry)[0]
        name = f'{ARCHIVE_PREFIX}compat/{label}.zip'
        self.assertEqual([f'{name}: missing from the archive'], snapshot_problems({k: v for k, v in every.items() if k != name}, registry))
        self.assertEqual([f'{name}: digest differs from the registered one'], snapshot_problems({**every, name: b'other bytes'}, registry))
        self.assertEqual(len(registry), len(snapshot_problems({}, registry)))

    def test_the_documented_git_archive_of_head_has_no_private_entry_and_every_registered_snapshot_with_its_digest(self):
        git = self.git_top()
        pathspecs = documented_archive_pathspecs(self.checklist())
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'release.zip'
            result = subprocess.run([git, '-C', str(BASE), 'archive', '--format=zip', f'--prefix={ARCHIVE_PREFIX}',
                                     '-o', str(output), 'HEAD', '--', *pathspecs], capture_output=True)
            self.assertEqual(0, result.returncode, result.stderr)
            with zipfile.ZipFile(output) as archive:
                names = archive.namelist()
                members = {n: archive.read(n) for n in names if n.startswith(ARCHIVE_PREFIX + 'compat/') and n.endswith('.zip')}
        self.assertIn(ARCHIVE_PREFIX + 'SKILL.md', names)
        self.assertEqual([], [n for n in names if not n.startswith(ARCHIVE_PREFIX)])
        private = [n for n in names for path in PRIVATE_PATHS
                   if n.rstrip('/') == ARCHIVE_PREFIX + path or n.startswith(f'{ARCHIVE_PREFIX}{path}/')]
        self.assertEqual([], private)
        self.assertEqual([], snapshot_problems(members, F.U.RELEASES))

    def test_git_archive_of_head_carries_no_file_under_the_private_paths(self):
        git = self.git_top()
        result = subprocess.run([git, '-C', str(BASE), 'archive', '--format=tar', 'HEAD'], capture_output=True)
        self.assertEqual(0, result.returncode, result.stderr)
        with tarfile.open(fileobj=io.BytesIO(result.stdout)) as archive:
            names = archive.getnames()
            self.assertIn('SKILL.md', names)
            files = [m.name for m in archive if not m.isdir()
                     and (m.name.split('/')[0] == 'scratchpad' or m.name.startswith('skills/taskmaster/'))]
        self.assertEqual([], files)
