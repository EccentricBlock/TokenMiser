"""Operator setup regressions; no live harness, native daemon or knowledge-store changes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import no_taskmaster  # noqa: F401
import test_install
from test_install import BASE, I
import test_knowledge_native as native

# Keep this order: the import above puts scripts/ on sys.path for those below.
# isort: split

from knowledge_native import available
import test_shared_layout


class InstallerTargetTests(unittest.TestCase):
    setUp = test_install.InstallerTests.setUp
    run_cli = test_install.InstallerTests.run_cli
    write = test_install.InstallerTests.write
    snapshot = test_install.InstallerTests.snapshot
    shared = test_shared_layout.SharedLayoutTests.shared

    def invoke(self, cwd, *args):
        env = dict(os.environ, HOME=self.temp.name,
                   XDG_CONFIG_HOME=str(Path(self.temp.name)/'config'),
                   XDG_DATA_HOME=str(Path(self.temp.name)/'data'),
                   XDG_STATE_HOME=str(Path(self.temp.name)/'state'))
        return subprocess.run([sys.executable, '-B', str(BASE/'scripts/install.py'), *args],
                              cwd=cwd, env=env, capture_output=True, text=True, timeout=20)

    def test_implicit_source_and_provider_targets_refused_before_writes(self):
        before = {p.name for p in BASE.iterdir()}
        nested = self.root / '.agents/skills/another-skill'
        nested.mkdir(parents=True)
        before_harness = self.snapshot()
        for cwd in (BASE, BASE/'scripts', nested):
            for args in (('install', '--dry-run'), ('install',), ('install', '--knowledge'), ('list',)):
                with self.subTest(cwd=cwd, args=args):
                    p = self.invoke(cwd, *args)
                    self.assertEqual(2, p.returncode, p.stdout + p.stderr)
                    self.assertIn('--target /absolute/harness-root', p.stderr)
        self.assertEqual(before, {p.name for p in BASE.iterdir()})
        self.assertEqual(before_harness, self.snapshot())

    def test_explicit_source_target_refused_but_explicit_harness_works(self):
        for target in (BASE, BASE/'scripts'):
            for action in ('install','add','remove'):
                p = self.invoke(self.root, action, '--target', str(target), '--agents', 'investigator', '--dry-run')
                self.assertEqual(2, p.returncode, p.stdout + p.stderr)
                self.assertIn('inside the TokenMiser source', p.stderr)
        p = self.invoke(BASE, 'install', '--target', str(self.root), '--dry-run')
        self.assertEqual(0, p.returncode, p.stderr)
        self.assertIn('Target: ' + str(self.root), p.stdout)
        p = self.invoke(self.root, 'install', '--dry-run')
        self.assertEqual(0, p.returncode, p.stderr)
        self.assertIn('Target: ' + str(self.root), p.stdout)
        self.assertFalse((self.root / '.claude').exists())

    def test_explicit_provider_targets_rejected_and_inspection_available(self):
        nested = self.root / '.agents/skills/another-skill'
        nested.mkdir(parents=True)
        before = self.snapshot()
        for action in ('install', 'add', 'remove'):
            for flags in ((), ('--dry-run',)):
                result = self.invoke(self.root, action, '--target', str(nested), '--agents', 'investigator', *flags)
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertIn('inside a skill/provider directory', result.stderr)
        result = self.invoke(self.root, 'list', '--target', str(nested))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(before, self.snapshot())

    def test_knowledge_prerequisite_error_identifies_exact_target(self):
        p = self.invoke(BASE, 'install', '--target', str(self.root), '--knowledge')
        self.assertEqual(2, p.returncode, p.stdout + p.stderr)
        self.assertIn('target ' + str(self.root), p.stderr)
        self.assertIn('status --harness', p.stderr)
        self.assertFalse((self.root / '.claude').exists())

    def test_alias_warning_and_manifest_inventory_are_scope_specific(self):
        self.shared()
        self.write('.agents/skills/.git', 'gitdir: elsewhere\n')
        self.write('.agents/skills/unrelated/SKILL.md', 'keep this')
        before = self.snapshot()
        out, err = self.run_cli('install', '--dry-run')
        for subdir in ('agents','skills'):
            self.assertIn('WARNING: planned changes affect shared physical directory ' + str(self.root/'.agents'/subdir), err)
        self.assertIn('submodules', err)
        self.assertEqual(before, self.snapshot())
        self.run_cli('install')
        out, err = self.run_cli('list')
        self.assertEqual('', err)
        listing = json.loads(out)
        self.assertEqual(str(self.root), listing['target'])
        self.assertEqual(I.STATE, listing['manifest'])
        manifest = json.loads((self.root/I.STATE).read_text())
        self.assertEqual(manifest['files'], {r['logical']: r['expected_sha256'] for r in listing['owned_files']})
        self.assertTrue(all((self.root/r['physical']).is_file() for r in listing['owned_files']))
        self.assertNotIn('.agents/skills/unrelated/SKILL.md', [r['physical'] for r in listing['owned_files']])
        self.assertIn('.agents/skills/investigate/SKILL.md', [r['physical'] for r in listing['owned_files']])
        _, err = self.run_cli('install')
        self.assertNotIn('WARNING:', err)
        self.run_cli('uninstall')
        self.assertEqual(before, self.snapshot())

    def test_agent_only_shared_changes_do_not_warn_about_unused_skill_alias(self):
        self.shared()
        _, err = self.run_cli('install', '--agents', 'task-clerk', '--dry-run')
        self.assertIn(str(self.root/'.agents/agents'), err)
        self.assertNotIn(str(self.root/'.agents/skills'), err)


@unittest.skipUnless(available(), 'Explicit optional YAML dependencies unavailable')
class SharedKnowledgeLifecycleTests(unittest.TestCase):
    setUp = native.NativeCliTests.setUp
    run_cli = native.NativeCliTests.run_cli
    register = native.NativeCliTests.register

    def test_no_knowledge_and_uninstall_preserve_shared_submodule_content_and_store(self):
        self.register()
        self.run_cli('bundle','provision',*self.flags,'--approve-content')
        (self.harness/'.claude').mkdir()
        for name in ('agents','skills'):
            (self.harness/'.agents'/name).mkdir(parents=True)
            (self.harness/'.claude'/name).symlink_to('../.agents/'+name, target_is_directory=True)
        shared = self.harness/'.agents/skills'
        (shared/'.git').write_text('gitdir: elsewhere\n')
        (shared/'unrelated').mkdir(); other=shared/'unrelated/SKILL.md'; other.write_text('pre-existing work')
        def install(*args):
            p=subprocess.run([sys.executable,'-B',str(BASE/'scripts/install.py'),*args,'--target',str(self.harness)],
                             env=self.env,umask=0o002,capture_output=True,text=True,timeout=20)
            self.assertEqual(0,p.returncode,(p.stdout,p.stderr)); return p
        p=install('install','--knowledge','--dry-run'); self.assertIn(str(shared),p.stderr)
        self.assertFalse((shared/'tokenmiser-knowledge/SKILL.md').exists())
        install('install','--knowledge')
        listing=json.loads(install('list').stdout)
        self.assertEqual(7,sum(r['physical'].startswith('.agents/skills/tokenmiser-knowledge/') for r in listing['owned_files']))
        self.assertTrue((shared/'tokenmiser-knowledge/SKILL.md').is_file())
        before={str(p):p.read_bytes() for root in (self.loc['content'],self.loc['state'],self.loc['config'].parent) for p in root.rglob('*') if p.is_file()}
        install('install','--no-knowledge','--dry-run'); self.assertTrue((shared/'tokenmiser-knowledge/SKILL.md').is_file())
        install('install','--no-knowledge'); self.assertFalse((shared/'tokenmiser-knowledge/SKILL.md').exists())
        install('check'); install('uninstall')
        self.assertEqual('pre-existing work',other.read_text()); self.assertTrue((shared/'.git').exists())
        self.assertTrue((self.harness/'.claude/skills').is_symlink())
        after={str(p):p.read_bytes() for root in (self.loc['content'],self.loc['state'],self.loc['config'].parent) for p in root.rglob('*') if p.is_file()}
        self.assertEqual(before,after)
