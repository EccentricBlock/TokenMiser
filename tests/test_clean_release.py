"""Clean release boundaries, independent evidence verification and concurrency."""
import importlib.util
import hashlib
import json
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import unittest
from unittest.mock import patch
from pathlib import Path
import test_install as helpers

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
        self.assertEqual(('TokenMiser', '1.6-Beta1'), (original['product'], original['version']))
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
        self.assertEqual('1.6-Beta1', new['version'])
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


class ArchiveBoundaryTests(unittest.TestCase):
    """The private `skills/taskmaster` and `scratchpad/` must never reach a release archive."""

    @staticmethod
    def checklist():
        text = (BASE / 'docs/maintenance.md').read_text(encoding='utf-8')
        return text.split('\n## Release checklist\n', 1)[1].split('\n## ', 1)[0]

    def test_release_checklist_builds_with_git_archive_and_excludes_the_private_paths(self):
        section = self.checklist()
        self.assertIn('git archive', section)
        sentences = re.split(r'(?<=[.;])\s+|\n', section)
        for private in ('skills/taskmaster', 'scratchpad'):
            with self.subTest(path=private):
                by_pathspec = re.search(r':\(exclude\)' + re.escape(private) + r'/?[\'"\s]', section)
                by_sentence = any(private in x and re.search(r'\b(exclude|never be in|omit)', x, re.I) for x in sentences)
                self.assertTrue(by_pathspec or by_sentence, f'the checklist must name {private} as excluded from the archive')

    def test_git_archive_of_head_carries_no_file_under_the_private_paths(self):
        git = shutil.which('git')
        if git is None:
            self.skipTest('git is not installed')
        top = subprocess.run([git, '-C', str(BASE), 'rev-parse', '--show-toplevel'], capture_output=True, text=True)
        if top.returncode != 0 or Path(top.stdout.strip()).resolve() != BASE.resolve():
            self.skipTest('the source tree is not the top of a git work tree (an extracted archive)')
        result = subprocess.run([git, '-C', str(BASE), 'archive', '--format=tar', 'HEAD'], capture_output=True)
        self.assertEqual(0, result.returncode, result.stderr)
        with tarfile.open(fileobj=io.BytesIO(result.stdout)) as archive:
            names = archive.getnames()
            self.assertIn('SKILL.md', names)
            files = [m.name for m in archive if not m.isdir()
                     and (m.name.split('/')[0] == 'scratchpad' or m.name.startswith('skills/taskmaster/'))]
        self.assertEqual([], files)
