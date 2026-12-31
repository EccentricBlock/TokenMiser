"""Regression coverage for opt-in shared instruction file ownership."""
import json
import os
from pathlib import Path
import stat
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
import test_install as original
from test_install import AGENT, BASE, RULE, I
import test_shared_layout as linked


class AgentsMarkdownTests(unittest.TestCase):
    setUp = original.InstallerTests.setUp
    run_cli = original.InstallerTests.run_cli
    write = original.InstallerTests.write
    snapshot = original.InstallerTests.snapshot
    shared = linked.SharedLayoutTests.shared

    def test_default_leaves_shared_document_untouched(self):
        path = self.write('AGENTS.md', '# Rules\n- Existing.')
        stamp = path.stat().st_mtime_ns
        self.run_cli('install')
        self.assertEqual(b'# Rules\n- Existing.', path.read_bytes())
        self.assertEqual(stamp, path.stat().st_mtime_ns)
        self.assertTrue((self.root / RULE).is_file())

    def test_linked_layout_reconfigure_and_persist(self):
        self.shared()
        path = self.write('AGENTS.md', '# Rules\n- Existing.\n')
        self.run_cli('install', '--mcp-server', 'custom', '--max-turns', '45')
        before = self.snapshot()
        out, _ = self.run_cli('install', '--update-agents-md', '--dry-run')
        self.assertIn('REMOVE: ' + RULE, out)
        self.assertIn('UPDATE: AGENTS.md', out)
        self.assertEqual(before, self.snapshot())
        self.run_cli('install', '--update-agents-md')
        self.assertFalse((self.root / RULE).exists())
        self.assertEqual(1, path.read_bytes().count(I.BEGIN))
        self.assertIn((BASE / 'templates/delegation.md').read_bytes(), path.read_bytes())
        self.assertTrue((self.root / AGENT).samefile(self.root / '.agents/agents/investigator.md'))
        self.assertEqual('custom', json.loads((self.root / I.STATE).read_text())['config']['server'])
        after = self.snapshot()
        stamp = path.stat().st_mtime_ns
        self.run_cli('install')
        self.run_cli('check')
        self.assertEqual(after, self.snapshot())
        self.assertEqual(stamp, path.stat().st_mtime_ns)
        self.run_cli('install', '--max-turns', '50')
        self.assertEqual(after['AGENTS.md'], path.read_bytes())
        self.run_cli('uninstall')
        self.assertEqual(b'# Rules\n- Existing.\n', path.read_bytes())
        self.assertTrue((self.root / '.claude/agents').is_symlink())

    def test_roundtrip_preserves_original_bytes_and_mode(self):
        for data in (b'', b'plain', b'plain\n', b'plain\n\n', b'plain\r\n', b'plain\r\n\r\n',
                     b'first\r\nsecond\n', b'\xef\xbb\xbf# Rules\r\n', 'é — rules\n'.encode()):
            with self.subTest(data=data):
                p = self.root / 'AGENTS.md'
                p.write_bytes(data)
                p.chmod(0o640)
                self.run_cli('install', '--update-agents-md')
                self.assertTrue(p.read_bytes().startswith(data))
                self.assertEqual(0o640, stat.S_IMODE(p.stat().st_mode))
                self.run_cli('uninstall')
                self.assertEqual(data, p.read_bytes())
                self.assertEqual(0o640, stat.S_IMODE(p.stat().st_mode))

    def test_create_if_missing_and_remove_only_owned_file(self):
        self.run_cli('install', '--update-agents-md', '--dry-run')
        self.assertEqual({}, self.snapshot())
        self.run_cli('install', '--update-agents-md')
        self.assertTrue((self.root / 'AGENTS.md').exists())
        self.run_cli('uninstall', '--dry-run')
        self.assertTrue((self.root / 'AGENTS.md').exists())
        self.run_cli('uninstall')
        self.assertEqual({}, self.snapshot())

    def test_user_edits_before_and_after_block_preserved(self):
        p = self.write('AGENTS.md', 'original\n')
        self.run_cli('install', '--update-agents-md')
        p.write_bytes(b'new prefix\n' + p.read_bytes() + b'new suffix\n')
        self.run_cli('check')
        self.run_cli('uninstall')
        self.assertEqual(b'new prefix\noriginal\nnew suffix\n', p.read_bytes())

    def test_no_final_newline_then_user_append_keeps_boundary(self):
        p = self.write('AGENTS.md', 'original')
        self.run_cli('install', '--update-agents-md')
        p.write_bytes(p.read_bytes() + b'new suffix\n')
        self.run_cli('uninstall')
        self.assertEqual(b'original\nnew suffix\n', p.read_bytes())

    def test_created_document_with_user_content_not_removed(self):
        self.run_cli('install', '--update-agents-md')
        p = self.root / 'AGENTS.md'
        p.write_bytes(p.read_bytes() + b'user content')
        self.run_cli('uninstall')
        self.assertEqual(b'user content', p.read_bytes())

    def test_switch_back_to_claude_rule(self):
        p = self.write('AGENTS.md', 'original')
        self.run_cli('install', '--update-agents-md')
        self.run_cli('check', '--claude-rule', expected=1)
        self.run_cli('install', '--claude-rule')
        self.assertEqual(b'original', p.read_bytes())
        self.assertTrue((self.root / RULE).exists())
        self.run_cli('install')
        self.run_cli('check')
        self.run_cli('uninstall')
        self.assertEqual({'AGENTS.md': b'original'}, self.snapshot())

    def test_missing_modified_or_duplicated_block_refused(self):
        p = self.write('AGENTS.md', 'original\n')
        self.run_cli('install', '--update-agents-md')
        good = p.read_bytes()
        for corrupt in (None, b'original\n', good.replace(b'MUST delegate', b'MAY delegate'), good + good,
                        good.replace(I.BEGIN, b'removed marker'), good.replace(I.ANCHOR, b'removed anchor'),
                        good + I.ANCHOR + b'\n'):
            with self.subTest(corrupt=str(corrupt)[:80]):
                if corrupt is None:
                    p.unlink()
                else:
                    p.write_bytes(corrupt)
                before = self.snapshot()
                for action in ('install', 'check', 'uninstall'):
                    self.run_cli(action, expected=2)
                    self.assertEqual(before, self.snapshot())
                p.write_bytes(good)

    def test_unmanaged_markers_and_obvious_duplicate_refused(self):
        for data in (I.BEGIN, I.END, I.ANCHOR, b'<!-- investigator-installer:begin -->',
                     next(line.encode() for line in I.delegation_text().splitlines() if line.startswith('- Investigation.'))):
            with self.subTest(data=data):
                (self.root / 'AGENTS.md').write_bytes(data)
                before = self.snapshot()
                self.run_cli('install', '--update-agents-md', expected=2)
                self.assertEqual(before, self.snapshot())

    def test_generic_review_policy_preserved_in_both_rule_locations(self):
        self.shared()
        data = (b'# Rules\n'
                b'- Independent review. MUST delegate non-trivial work to a separate, read-only adversarial review agent when supported; otherwise perform explicit self-review and disclose the limitation. The reviewer must assess original requirements against actual artefacts and form findings independently of implementation conclusions.\n'
                b'- Sub-agent orchestration. Default to delegating suitable work to sub-agents.\n'
                b'- Custom engineering policy. Delegate approved work to an engineer.\n'
                b'- Custom review policy. Delegate independent review to `Reviewer` where supported.\n'
                b'- Review. Delegate work to `Reviewer`.\n'
                b'- Investigation. Delegate substantive work to `Investigator`.\n'
                b'- Delegate test work to Diagnostics.\n')
        p = self.root / 'AGENTS.md'
        p.write_bytes(data)
        (self.root / 'CLAUDE.md').symlink_to('AGENTS.md')
        for flag in ('--claude-rule', '--update-agents-md'):
            with self.subTest(flag=flag):
                before = self.snapshot()
                self.run_cli('install', '--agents', 'all', '--unlimited-turns', flag, '--dry-run')
                self.assertEqual(before, self.snapshot())
                self.run_cli('install', '--agents', 'all', '--unlimited-turns', flag)
                self.run_cli('check')
                self.assertTrue(p.read_bytes().startswith(data))
                if flag == '--claude-rule':
                    self.assertEqual(data, p.read_bytes())
                    self.assertEqual(1, (self.root / RULE).read_bytes().count(I.ANCHOR))
                else:
                    self.assertEqual(1, p.read_bytes().count(I.ANCHOR))
                    self.assertIn(I.BEGIN + b'\n' + I.ANCHOR, p.read_bytes())
                self.assertTrue((self.root / 'CLAUDE.md').is_symlink())
                self.run_cli('uninstall')
                self.assertEqual(before, self.snapshot())
                self.assertEqual(data, p.read_bytes())

    def test_verbatim_duplicate_rules_refused_with_line_number(self):
        for line in (line for line in I.delegation_text().splitlines() if line.startswith('- ')):
            for flag in ('--claude-rule', '--update-agents-md'):
                with self.subTest(line=line[:50], flag=flag):
                    self.write('AGENTS.md', '# Existing\n' + line + '\n')
                    before = self.snapshot()
                    _, err = self.run_cli('install', flag, expected=2)
                    self.assertIn('AGENTS.md:2;', err)
                    self.assertEqual(before, self.snapshot())

    def test_orphan_anchor_refused_in_both_locations_and_uninstall(self):
        for marker in (I.ANCHOR, I.BEGIN, I.END):
            p = self.root / 'AGENTS.md'
            p.write_bytes(b'# Existing\r\n' + marker + b'\r\n')
            before = self.snapshot()
            for args in (('install', '--claude-rule'), ('install', '--update-agents-md'), ('uninstall',)):
                self.run_cli(*args, expected=2)
                self.assertEqual(before, self.snapshot())

    def test_anchor_selection_and_line_endings(self):
        for group in I.ROLES:
            with self.subTest(group=group):
                p = self.root / 'AGENTS.md'
                data = b'# Rules\r\n'
                p.write_bytes(data)
                self.run_cli('install', '--agents', group, '--update-agents-md')
                result = p.read_bytes()
                self.assertEqual(1, result.count(I.ANCHOR))
                self.assertIn(I.BEGIN + b'\r\n' + I.ANCHOR + b'\r\n', result)
                self.run_cli('check')
                self.run_cli('uninstall')
                self.assertEqual(data, p.read_bytes())

    def test_invalid_document_and_unclosed_constructs_refused(self):
        for data in (b'\xff', b'abc\x00', b'old\rline', b'```md\nexample', b'<!-- unfinished'):
            with self.subTest(data=data):
                (self.root / 'AGENTS.md').write_bytes(data)
                self.run_cli('install', '--update-agents-md', expected=2)
                self.assertEqual({'AGENTS.md':data}, self.snapshot())

    def test_linked_or_special_agents_md_rejected(self):
        p = self.root / 'AGENTS.md'
        outside = Path(self.temp.name) / 'outside.md'
        outside.write_bytes(b'outside')
        p.symlink_to(outside)
        self.run_cli('install', '--update-agents-md', expected=2)
        p.unlink()
        os.link(outside, p)
        self.run_cli('install', '--update-agents-md', expected=2)
        p.unlink()
        p.mkdir()
        self.run_cli('install', '--update-agents-md', expected=2)
        self.assertEqual(b'outside', outside.read_bytes())

    def test_unowned_claude_rule_is_not_removed(self):
        self.run_cli('install', '--update-agents-md')
        self.write(RULE, 'unowned rule')
        before = self.snapshot()
        self.run_cli('install', '--claude-rule', expected=2)
        self.assertEqual(before, self.snapshot())
        self.run_cli('uninstall')
        self.assertEqual({RULE:b'unowned rule'}, self.snapshot())

    def test_manifest_metadata_strict(self):
        self.run_cli('install', '--update-agents-md')
        p = self.root / I.STATE
        good = p.read_bytes()
        for key, val in (('created', 1), ('newline', []), ('separator', True), ('separator', -1), ('separator', 3)):
            obj = json.loads(good)
            obj['agents_md'][key] = val
            p.write_text(json.dumps(obj))
            self.run_cli('uninstall', expected=2)
            self.assertTrue((self.root / 'AGENTS.md').exists())
        p.write_bytes(good)
        self.run_cli('check')

    def test_rollback_on_manifest_failure_during_switch(self):
        self.shared()
        self.write('AGENTS.md', 'original\n')
        self.run_cli('install')
        before = self.snapshot()
        raw, owned = I.state(self.root)
        changes = I.plan(self.root, 'install', owned['config'], raw, owned, True)
        put = I.put
        def fail(root, rel, data, mode=None):
            if rel == I.STATE:
                raise OSError('injected failure')
            return put(root, rel, data, mode)
        with patch.object(I, 'put', side_effect=fail), self.assertRaises(OSError):
            I.apply(self.root, changes)
        self.assertEqual(before, self.snapshot())

    def test_concurrent_document_edit_before_apply_refused(self):
        p = self.write('AGENTS.md', 'original')
        config = {'server':'test','turns':30,'tools':[]}
        changes = I.plan(self.root, 'install', config, None, None, True)
        p.write_bytes(b'newer')
        with self.assertRaisesRegex(ValueError, 'Concurrent change'):
            I.apply(self.root, changes)
        self.assertEqual({'AGENTS.md':b'newer'}, self.snapshot())

    def test_flags_invalid_for_uninstall_and_permissions(self):
        for action in ('uninstall','permissions'):
            self.run_cli(action, '--update-agents-md', expected=2)
        self.run_cli('install', '--update-agents-md', '--claude-rule', expected=2)
        self.assertEqual({}, self.snapshot())



if __name__ == '__main__':
    unittest.main()
