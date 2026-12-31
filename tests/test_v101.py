"""Regression cases for release 1.0.1, with no historical install support."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import diagnostics_oracle as diagnostics
import documentarian_oracle as docs
import no_taskmaster  # noqa: F401
from test_clean_release import V
from test_corpus import C
import test_install as helpers

I, BASE = helpers.I, helpers.BASE


class HardeningTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    write = helpers.InstallerTests.write
    snapshot = helpers.InstallerTests.snapshot

    def test_rollback_after_committed_create_raises(self):
        original = I.put
        def fail_after(root, rel, data, mode=None):
            original(root, rel, data, mode)
            if rel == helpers.AGENT and data is not None:
                raise OSError('injected after replace')
        with patch.object(I, 'put', side_effect=fail_after):
            self.run_cli('install', expected=2)
        self.assertEqual({}, self.snapshot())

    def test_rollback_after_committed_delete_raises(self):
        self.run_cli('install', '--update-agents-md')
        before = self.snapshot()
        original = I.put
        def fail_after(root, rel, data, mode=None):
            original(root, rel, data, mode)
            if rel == helpers.AGENT and data is None:
                raise OSError('injected after unlink')
        with patch.object(I, 'put', side_effect=fail_after):
            self.run_cli('uninstall', expected=2)
        self.assertEqual(before, self.snapshot())
        self.run_cli('check')

    def test_rollback_after_manifest_commit_raises(self):
        self.run_cli('install', '--agents', 'investigator')
        before = self.snapshot()
        original = I.put
        once = [True]
        def fail_after(root, rel, data, mode=None):
            original(root, rel, data, mode)
            if rel == I.STATE and once[0]:
                once[0] = False
                raise OSError('injected after manifest replacement')
        with patch.object(I, 'put', side_effect=fail_after):
            self.run_cli('install', '--agents', 'all', expected=2)
        self.assertEqual(before, self.snapshot())

    def test_collision_scan_failure_is_not_ignored(self):
        self.write('.claude/agents/worker.md', '---\nname: Worker\n---\n')
        before = self.snapshot()
        def bad_walk(*args, **kwargs):
            kwargs['onerror'](PermissionError('unreadable directory'))
            return iter(())
        with patch.object(I.os, 'walk', side_effect=bad_walk):
            # snapshot relies on pathlib rather than os.walk, but perform it after patch.
            _, err = self.run_cli('install', expected=2)
        self.assertIn('directory enumeration failed', err)
        self.assertEqual(before, self.snapshot())

    def test_corpus_json_rejects_fifo_links_and_oversize(self):
        p = self.root / 'fifo.json'
        os.mkfifo(p)
        with self.assertRaises(ValueError): C.read_json(p)
        regular = self.write('regular.json', '{}')
        alias = self.root / 'alias.json'; alias.symlink_to(regular)
        with self.assertRaises(ValueError): C.read_json(alias)
        hard = self.root / 'hard.json'; os.link(regular, hard)
        with self.assertRaises(ValueError): C.read_json(regular)
        large = self.root / 'large.json'
        with large.open('wb') as f: f.truncate(C.MAX_JSON_BYTES + 1)
        with self.assertRaises(ValueError): C.read_json(large)

    def test_corpus_baseline_type_and_json_strictness(self):
        self.assertFalse(C.same_plan({'schema': True}, {'schema': 1}))
        self.assertFalse(C.same_plan({'schema': 1.0}, {'schema': 1}))
        for val in ('{"a":NaN}', '{"a":1,"a":2}'):
            with self.assertRaises(ValueError): C.read_json(self.write('bad.json', val))
        for val in ('a//b', 'a/./b', 'a/', '../x', 'x\x00'):
            with self.assertRaises(ValueError): C.relative(val)

    def claim(self, path, ident='E1', start=1, end=1, text='one'):
        p = self.root/path
        return dict(id=ident,path=path,start=start,end=end,text=text,sha256=hashlib.sha256(p.read_bytes()).hexdigest())

    def test_evidence_separate_baseline_rejects_rehashed_source(self):
        p = self.write('a.md', 'one\n'); original = self.claim('a.md')
        baseline = {'files':{'a.md':original['sha256']}}
        result = V.assess(self.root, {'evidence':[original]}, baseline)
        self.assertEqual(('pass','separate-baseline'), (result['status'], result['hash_binding']))
        p.write_text('two\n'); changed = self.claim('a.md', text='two')
        self.assertEqual('claim-supplied', V.assess(self.root, {'evidence':[changed]})['hash_binding'])
        self.assertEqual('baseline-mismatch', V.assess(self.root, {'evidence':[changed]}, baseline)['results'][0]['status'])
        self.assertEqual('baseline-mismatch', V.assess(self.root, {'evidence':[changed]}, {'files':{'other.md':original['sha256']}})['results'][0]['status'])

    def test_evidence_baseline_null_cli_and_duplicate_keys(self):
        self.write('a.md','one\n'); claim = self.write('claims.json',json.dumps({'evidence':[self.claim('a.md')]}))
        base = self.write('baseline.json','null')
        cmd = [sys.executable,'-B',str(BASE/'templates/verify_evidence.py'),'--root',str(self.root),'--claims',str(claim),'--baseline',str(base)]
        for invalid in ('null','{"files":{"a.md":"x","a.md":"y"}}'):
            base.write_text(invalid)
            p = subprocess.run(cmd,capture_output=True,text=True,timeout=5)
            self.assertEqual(2,p.returncode,p.stdout+p.stderr)

    def test_evidence_streamed_line_semantics_and_budget(self):
        p = self.write('a.md',''); p.write_bytes(b'one\r\n\r\nlast')
        entries = [self.claim('a.md','E1',1,3,'one\n\nlast'),self.claim('a.md','E2',2,2,''),self.claim('a.md','E3',3,3,'last')]
        self.assertEqual('pass',V.assess(self.root,{'evidence':entries})['status'])
        self.assertEqual('mismatch',V.assess(self.root,{'evidence':[dict(entries[0],text='one\nlast')]})['results'][0]['status'])
        with patch.object(V,'MAX_EXCERPT_LINES',2), self.assertRaises(ValueError): V.assess(self.root,{'evidence':entries})
        with patch.object(V,'MAX_TOTAL_SOURCE_BYTES',2), self.assertRaises(ValueError): V.assess(self.root,{'evidence':entries})

    def test_evidence_cross_file_change_detected(self):
        a = self.write('a.md','one\n'); self.write('b.md','one\n')
        entries = [self.claim('a.md','E1'),self.claim('b.md','E2')]
        original = V.bounded_read
        def change(path, limit):
            result = original(path,limit)
            if path.name == 'b.md': a.write_text('changed\n')
            return result
        with patch.object(V,'bounded_read',side_effect=change), self.assertRaisesRegex(ValueError,'source changed before'):
            V.assess(self.root,{'evidence':entries})

    def test_mutation_oracle_detects_modified_subject_and_tests(self):
        tests = self.root/'tests'; tests.mkdir()
        source = (diagnostics.BASE/'quota.py').read_text()
        for target in ('quota.py','tests/test_case.py'):
            (tests/'test_case.py').write_text('import unittest\nfrom pathlib import Path\nclass T(unittest.TestCase):\n def test_modify(self):\n  Path('+repr(target)+').write_text("modified")\n')
            outcome = diagnostics.execute(source,tests)
            self.assertIn('changed',outcome['error'])

    def test_documentation_oracle_detects_empty_dirs_and_mode_changes(self):
        shutil.copytree(docs.BASELINE,self.root,dirs_exist_ok=True)
        (self.root/'empty').mkdir()
        self.assertIn('Unexpected inventory difference: empty',docs.assess(self.root)['issues'])
        p=self.root/'service.py'; p.chmod(p.stat().st_mode ^ 0o100)
        self.assertIn('Protected file changed: service.py',docs.assess(self.root)['issues'])

    def test_explicit_advanced_authority_contract_all_relevant_rules(self):
        self.run_cli('install')
        rules=(self.root/I.RULE).read_text()
        self.assertIn('advanced-tier authority/budget',rules)
        self.assertIn('Only the immediate requester with explicit advanced-tier authority',rules)
        self.assertIn('Only the independent requester with explicit advanced-tier authority',rules)
        self.assertIn('original assignment explicitly authorises advanced-tier expenditure', (self.root/I.ENGINEER).read_text())

    def test_corpus_range_and_inventory_budgets_report_partial(self):
        self.write('a.md','one\ntwo\nthree\n')
        with patch.object(C,'MAX_FILE_RANGES',2):
            plan = C.inventory(self.root,['.md'],[],1,100,1000)
            self.assertEqual('partial',plan['status'])
            self.assertIn('range limit',plan['gaps'][0]['reason'])
        with patch.object(C,'MAX_PLAN_RECORDS',2):
            plan = C.inventory(self.root,['.md'],[],1,100,1000)
            self.assertEqual('partial',plan['status'])
            self.assertIn('inventory record limit',plan['gaps'][0]['reason'])
