"""Regression tests for provider-neutral harness directory aliases."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
import test_install as original
from test_install import AGENT, RULE, SKILL, I


class SharedLayoutTests(unittest.TestCase):
    setUp = original.InstallerTests.setUp
    run_cli = original.InstallerTests.run_cli
    write = original.InstallerTests.write
    snapshot = original.InstallerTests.snapshot

    def shared(self, absolute=False):
        (self.root / '.claude').mkdir()
        for name in ('agents', 'skills'):
            physical = self.root / '.agents' / name
            physical.mkdir(parents=True)
            (self.root / '.claude' / name).symlink_to(
                physical if absolute else '../.agents/' + name, target_is_directory=True)

    def test_exact_user_layout_full_lifecycle(self):
        self.shared()
        self.write('.agents/agents/worker.md', '---\nname: worker\n---\n')
        self.write('.agents/skills/tokenmiser/SKILL.md', 'installer remains')
        before = self.snapshot()
        out, _ = self.run_cli('install', '--dry-run')
        self.assertIn('ALIAS: .claude/agents -> .agents/agents', out)
        self.assertIn('ALIAS: .claude/skills -> .agents/skills', out)
        self.assertEqual(before, self.snapshot())
        self.assertFalse((self.root / '.claude/rules').exists())
        self.run_cli('install')
        self.run_cli('check')
        self.assertTrue((self.root / AGENT).samefile(self.root / '.agents/agents/investigator.md'))
        self.assertTrue((self.root / SKILL).samefile(self.root / '.agents/skills/investigate-codebase/SKILL.md'))
        self.assertTrue((self.root / RULE).is_file())
        self.assertEqual(I.ALIASES, json.loads((self.root / I.STATE).read_text())['layout'])
        installed = self.snapshot()
        self.run_cli('install')
        self.run_cli('uninstall', '--dry-run')
        self.assertEqual(installed, self.snapshot())
        self.run_cli('install', '--max-turns', '40')
        self.assertIn('maxTurns: 40', (self.root / AGENT).read_text())
        self.run_cli('check')
        self.run_cli('uninstall')
        self.assertEqual(before, self.snapshot())
        for name in ('agents', 'skills'):
            self.assertEqual('../.agents/' + name, str((self.root / '.claude' / name).readlink()))

    def test_absolute_alias_and_mixed_layout(self):
        self.shared(absolute=True)
        (self.root / '.claude/skills').unlink()
        self.run_cli('install')
        self.run_cli('check')
        self.assertEqual({'.claude/agents': '.agents/agents', '.claude/skills': '.claude/skills'},
                         json.loads((self.root / I.STATE).read_text())['layout'])
        self.run_cli('uninstall')

    def test_shared_collision_and_unowned_destination(self):
        self.shared()
        p = self.write('.agents/agents/worker.md', '---\nname: Investigator\n---\n')
        self.run_cli('install', expected=2)
        p.unlink()
        self.write('.agents/skills/investigate/SKILL.md', 'unowned')
        before = self.snapshot()
        self.run_cli('install', expected=2)
        self.assertEqual(before, self.snapshot())

    def test_bad_aliases_rejected(self):
        self.shared()
        link = self.root / '.claude/agents'
        link.unlink()
        outside = Path(self.temp.name) / 'outside'
        outside.mkdir()
        for target in (outside, '../.agents/skills', 'agents', '../missing', '../.agents/agents/../agents'):
            with self.subTest(target=target):
                link.symlink_to(target, target_is_directory=True)
                self.run_cli('install', '--dry-run', expected=2)
                self.run_cli('install', expected=2)
                self.assertEqual([], list(outside.iterdir()))
                link.unlink()
        link.symlink_to('../.agents/agents', target_is_directory=True)
        (self.root / '.agents/agents').rmdir()
        self.run_cli('install', expected=2)  # exact but broken
        (self.root / '.agents/agents').symlink_to(outside, target_is_directory=True)
        self.run_cli('install', expected=2)  # exact but chained
        self.assertEqual([], list(outside.iterdir()))

    def test_alias_parent_must_be_physical(self):
        self.shared()
        outside = Path(self.temp.name) / 'outside'
        (self.root / '.agents').rename(outside)
        (self.root / '.agents').symlink_to(outside, target_is_directory=True)
        self.run_cli('install', expected=2)
        self.assertEqual([], list((outside / 'agents').iterdir()))

    def test_nested_directory_file_and_hardlink_still_refused(self):
        self.shared()
        target = self.root / '.agents/skills/investigate'
        target.symlink_to(self.root / '.agents/agents', target_is_directory=True)
        self.run_cli('install', expected=2)
        target.unlink()
        source = self.write('canary.md', 'canary')
        p = self.root / AGENT
        p.symlink_to(source)
        self.run_cli('install', expected=2)
        p.unlink()
        import os
        os.link(source, p)
        self.run_cli('install', expected=2)
        self.assertEqual('canary', source.read_text())

    def test_layout_drift_rejected_even_with_identical_bytes(self):
        self.shared()
        self.run_cli('install')
        p = self.root / AGENT
        content = p.read_bytes()
        link = self.root / '.claude/agents'
        link.unlink()
        link.mkdir()
        p.write_bytes(content)
        for action in ('install', 'check', 'uninstall'):
            _, err = self.run_cli(action, expected=2)
            self.assertIn('layout changed', err)
        self.assertEqual(content, p.read_bytes())
        self.assertEqual(content, (self.root / '.agents/agents/investigator.md').read_bytes())

    def test_rollback_preserves_aliases_and_shared_content(self):
        self.shared()
        self.write('.agents/agents/worker.md', 'existing')
        before = self.snapshot()
        config = {'server': 'test', 'turns': 30, 'tools': []}
        changes = I.plan(self.root, 'install', config, None, None)
        original = I.put
        def faulty(root, rel, data, mode=None):
            if rel == I.STATE:
                raise OSError('injected failure')
            return original(root, rel, data, mode)
        with patch.object(I, 'put', side_effect=faulty), self.assertRaises(OSError):
            I.apply(self.root, changes)
        self.assertEqual(before, self.snapshot())
        self.assertTrue((self.root / '.claude/agents').is_symlink())
        self.assertTrue((self.root / '.claude/skills').is_symlink())
        self.assertFalse((self.root / '.agents/skills/investigate').exists())
        self.assertFalse((self.root / '.claude/rules').exists())

    def test_preflight_rejects_layout_change(self):
        self.shared()
        config = {'server': 'test', 'turns': 30, 'tools': []}
        layout = I.layout(self.root)
        changes = I.plan(self.root, 'install', config, None, None)
        link = self.root / '.claude/agents'
        link.unlink()
        link.mkdir()
        with self.assertRaisesRegex(ValueError, 'layout changed'):
            I.apply(self.root, changes, layout)
        self.assertEqual({}, self.snapshot())



if __name__ == '__main__':
    unittest.main()
