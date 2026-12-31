import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
import test_install as original
from test_install import AGENT, BASE, I

SPEC = importlib.util.spec_from_file_location('corpus', BASE / 'templates/corpus.py')
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)


class CorpusTests(unittest.TestCase):
    setUp = original.InstallerTests.setUp
    write = original.InstallerTests.write
    snapshot = original.InstallerTests.snapshot

    def run_corpus(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = C.main(['--root', str(self.root), '--suffix', '.md', *args])
        self.assertEqual(expected, code, out.getvalue() + err.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else None

    def test_plan_exact_boundaries_no_source_content(self):
        p = self.write('dir/a.MD', 'private content\n\nlast line')
        self.write('empty.md', '')
        self.write('not-selected.txt', 'other')
        before = self.snapshot()
        plan = self.run_corpus('--max-lines', '2')
        self.assertEqual(before, self.snapshot())
        self.assertEqual(['dir/a.MD', 'empty.md'], [f['path'] for f in plan['files']])
        f = plan['files'][0]
        self.assertEqual([[1, 2], [3, 3]], f['ranges'])
        self.assertEqual(3, f['lines'])
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), f['sha256'])
        self.assertNotIn('private content', json.dumps(plan))
        self.assertEqual([], plan['files'][1]['ranges'])

    def test_byte_bound_and_overlong_line_continuation(self):
        self.write('a.md', '1234\n5678\n' + 'x'*30 + '\nlast\n')
        f = self.run_corpus('--max-page-bytes', '8', expected=1)['files'][0]
        self.assertEqual([[1,1], [2,2], [4,4]], f['ranges'])
        self.assertEqual([[3,3]], f['oversized_lines'])

    def test_encoding_newlines_binary_and_file_bound(self):
        self.write('crlf.md', 'a\nb\n').write_bytes(b'a\r\nb\r\n')
        self.write('binary.md', '').write_bytes(b'\xffsecret')
        self.write('nul.md', '').write_bytes(b'a\x00b')
        self.write('cr.md', '').write_bytes(b'a\rb')
        self.write('large.md', 'x'*100)
        p = self.run_corpus('--max-file-bytes','20','--max-page-bytes','10',expected=1)
        self.assertEqual(['crlf.md'], [x['path'] for x in p['files']])
        self.assertEqual(2, p['files'][0]['lines'])
        self.assertEqual({'binary.md','nul.md','cr.md','large.md'}, {x['path'] for x in p['gaps']})
        self.assertNotIn('secret', json.dumps(p))

    def test_inventory_cap_ignores_gitignore_and_respects_exclusion(self):
        for i in range(121):
            self.write(f'docs/{i}.md', 'x')
        self.write('.gitignore', 'docs/')
        self.write('.git/internal.md', 'not corpus')
        self.write('excluded/a.md', 'not corpus')
        self.write('excluded-other/a.md', 'in scope')
        p = self.run_corpus('--exclude','excluded')
        self.assertEqual(122,len(p['files']))
        self.assertEqual(['.git','excluded'],p['excluded_paths'])

    def test_symlink_hardlink_and_special_file_rejected(self):
        outside = Path(self.temp.name) / 'external.md'
        outside.write_text('secret')
        (self.root / 'link.md').symlink_to(outside)
        (self.root / 'dirlink').symlink_to(outside.parent, target_is_directory=True)
        os.link(outside, self.root/'hard.md')
        if hasattr(os,'mkfifo'):
            os.mkfifo(self.root/'fifo.md')
        plan = self.run_corpus(expected=1)
        self.assertEqual([],plan['files'])
        self.assertTrue({'link.md','dirlink','hard.md'} <= {x['path'] for x in plan['gaps']})
        self.assertNotIn('secret',json.dumps(plan))

    def test_ledger_union_gaps_empty_and_hash(self):
        self.write('a.md','1\n2\n3\n4\n5\n6')
        self.write('empty.md','')
        plan = self.run_corpus()
        a,b = plan['files']
        entry = {'path':a['path'],'sha256':a['sha256'],'ranges':[[4,5],[1,2],[2,2]]}
        ledger = {'files':[entry]}
        result = C.coverage(plan,ledger)
        self.assertEqual('partial',result['status'])
        self.assertEqual([[3,3],[6,6]],result['remaining'][0]['ranges'])
        self.assertEqual('empty.md',result['remaining'][1]['path'])
        ledger['files'].append({'path':b['path'],'sha256':b['sha256'],'ranges':[]})
        entry['ranges'].extend([[3,4],[6,6]])
        self.assertEqual('ledger_complete',C.coverage(plan,ledger)['status'])
        self.write('ledger.json',json.dumps(ledger))
        self.write('baseline.json',json.dumps(plan))
        args = ('--baseline',str(self.root/'baseline.json'),'--ledger',str(self.root/'ledger.json'))
        self.assertEqual('ledger_complete', self.run_corpus(*args)['coverage']['status'])
        self.write('a.md','changed')
        self.run_corpus(*args,expected=2)

    def test_invalid_ledger_and_options(self):
        self.write('a.md','x')
        plan = self.run_corpus()
        f = plan['files'][0]
        valid = {'path':'a.md','sha256':f['sha256'],'ranges':[[1,1]]}
        for items in ([valid,valid], [dict(valid,path='../a.md')], [dict(valid,ranges=[[True,1]])], [dict(valid,ranges=[[1,2]])], [dict(valid,ranges=None)]):
            with self.subTest(items=items), self.assertRaises(ValueError):
                C.coverage(plan,{'files':items})
        self.run_corpus('--exclude','../outside',expected=2)
        self.run_corpus('--max-lines','0',expected=2)
        self.write('bad.json','{"files":[],"files":[]}')
        self.run_corpus('--ledger',str(self.root/'bad.json'),expected=2)
        self.write('baseline.json',json.dumps(plan))
        self.run_corpus('--baseline',str(self.root/'baseline.json'),'--ledger',str(self.root/'bad.json'),expected=2)

    def test_baseline_detects_deleted_unread_and_new_files(self):
        self.write('a.md','first')
        self.write('b.md','second')
        plan = self.run_corpus()
        self.write('baseline.json',json.dumps(plan))
        a = plan['files'][0]
        self.write('ledger.json',json.dumps({'files':[{'path':a['path'],'sha256':a['sha256'],'ranges':[[1,1]]}]}))
        args = ('--baseline',str(self.root/'baseline.json'),'--ledger',str(self.root/'ledger.json'))
        self.assertEqual('partial',self.run_corpus(*args,expected=1)['coverage']['status'])
        (self.root/'b.md').unlink()
        self.run_corpus(*args,expected=2)
        self.write('b.md','second')
        self.write('c.md','third')
        self.run_corpus(*args,expected=2)

    def test_empty_corpus_is_not_complete(self):
        p = self.run_corpus(expected=1)
        self.assertEqual('empty',p['status'])
        self.assertEqual('partial',C.coverage(p,{'files':[]})['status'])

    def test_fixture_plan_real_corpus(self):
        root = BASE/'tests/fixtures/harness/kb'
        p = C.inventory(root,['.md','.txt'],[],200,32768,64*1024*1024)
        f = next(x for x in p['files'] if x['path']=='runbooks/large.md')
        self.assertGreater(f['lines'],6000)
        self.assertEqual(1,f['ranges'][0][0])
        self.assertEqual(f['lines'],f['ranges'][-1][1])
        self.assertTrue(all(a[1]+1==b[0] for a,b in zip(f['ranges'],f['ranges'][1:])))
        over = next(x for x in p['files'] if x['path']=='runbooks/long-line.txt')
        self.assertEqual([[2,2]],over['oversized_lines'])
        self.assertIn([3,3],over['ranges'])


class InstallerRegressionTests(unittest.TestCase):
    setUp = original.InstallerTests.setUp
    run_cli = original.InstallerTests.run_cli
    write = original.InstallerTests.write
    snapshot = original.InstallerTests.snapshot


    def test_current_manifest_hash_forgery_refused(self):
        self.run_cli('install')
        p = self.write(AGENT,'unrelated file')
        manifest = json.loads((self.root/I.STATE).read_text())
        manifest['files'][AGENT] = I.digest(p.read_bytes())
        self.write(I.STATE,json.dumps(manifest))
        before = self.snapshot()
        self.run_cli('uninstall',expected=2)
        self.assertEqual(before,self.snapshot())

    def test_non_string_version_rejected_without_traceback(self):
        self.run_cli('install')
        manifest = json.loads((self.root/I.STATE).read_text())
        manifest['version'] = []
        self.write(I.STATE,json.dumps(manifest))
        self.run_cli('check',expected=2)

    def test_interrupt_rolls_back(self):
        config = {'server':'test','turns':30,'tools':[]}
        changes = I.plan(self.root,'install',config,None,None)
        original = I.put
        def interrupt(root,rel,data,mode=None):
            if rel == '.claude/rules/tokenmiser-delegation.md' and data is not None:
                raise KeyboardInterrupt()
            return original(root,rel,data,mode)
        with patch.object(I,'put',side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            I.apply(self.root,changes)
        self.assertEqual({},self.snapshot())

    def test_helper_owned_and_not_granted_to_agent(self):
        self.run_cli('install','--mcp-servers','codebase-memory-mcp')
        path = '.claude/tokenmiser/corpus.py'
        self.assertEqual((BASE/'templates/corpus.py').read_bytes(),(self.root/path).read_bytes())
        front = (self.root/AGENT).read_text().split('---')[1]
        self.assertIn('tools: Read, Grep, Glob, LSP, Bash, mcp__codebase-memory-mcp__*, Skill, ToolSearch, ListSkills, SearchSkills',front)
        self.assertNotRegex(front, r'(?m)^tools:.*(?:Agent|Edit|Write|NotebookEdit)')
        self.assertNotIn('corpus.py',front)
        self.run_cli('uninstall')
        self.assertFalse((self.root/path).exists())
