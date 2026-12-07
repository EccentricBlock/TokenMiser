"""Offline documentation consistency, local links and fence checks.

This is not a full Markdown or Mermaid parser. External links and renderer
compatibility require separate authorised verification.
"""
from collections import Counter
from pathlib import Path
import re
import unittest
from urllib.parse import unquote, urlsplit
from test_install import I, BASE


def prose(source):
    """Ignore fenced examples, preserving headings and relative links in prose."""
    fence = None
    for line in source.splitlines():
        m = re.match(r'^\s{0,3}(`{3,}|~{3,})(.*)$', line)
        if fence:
            if m and m[1][0] == fence[0] and len(m[1]) >= len(fence) and not m[2].strip():
                fence = None
            continue
        if m:
            fence = m[1]
        else:
            yield line
    if fence:
        raise ValueError('unclosed fence')


def anchors(path):
    result = set(); counts = Counter()
    for line in prose(path.read_text(encoding='utf-8')):
        m = re.match(r'^#{1,6} +(.+?)\s*#*$', line)
        if not m: continue
        slug = re.sub(r'[^\w\- ]','',m[1].lower()).replace(' ','-')
        n=counts[slug]; counts[slug]+=1
        result.add(slug + ('-'+str(n) if n else ''))
    return result


class ReleaseDocumentationTests(unittest.TestCase):
    def test_active_markdown_local_links_fragments_and_fences(self):
        paths = sorted(set(BASE.glob('*.md')) | set((BASE/'docs').glob('*.md')) | set((BASE/'references').rglob('*.md')) | set((BASE/'evals').rglob('*.md')) | set((BASE/'skills').rglob('*.md')))
        count=0; fragments=0
        for p in paths:
            with self.subTest(path=p.relative_to(BASE).as_posix()):
                text='\n'.join(prose(p.read_text(encoding='utf-8')))
                for match in re.finditer(r'(?<!\!)\[[^\]\n]+\]\(([^\s)]+)\)',text):
                    url=urlsplit(match[1]);
                    if url.scheme or url.netloc: continue
                    target=(p.parent/unquote(url.path)).resolve() if url.path else p
                    self.assertTrue(target.is_file() or target.is_dir(),f'{p}: {match[1]}'); count+=1
                    if url.fragment and target.suffix=='.md':
                        self.assertIn(unquote(url.fragment),anchors(target),f'{p}: {match[1]}'); fragments+=1
        self.assertGreater(count,300); self.assertGreater(fragments,0)

    def test_readme_selection_counts_from_renderer(self):
        readme=(BASE/'README.md').read_text()
        for label in ('investigator','diagnostics','engineer','reviewer','documentarian','task-clerk','engineer reviewer','all'):
            roles=list(I.ROLES) if label=='all' else label.split()
            rendered=I.selected_files(roles,False)
            count=sum(p.startswith('.claude/agents/') for p in rendered)
            row=re.search(r'^\| `'+re.escape(label)+r'` \| [^|]+ \| (\d+) \|$',readme,re.M)
            self.assertIsNotNone(row,label); self.assertEqual(count,int(row[1]),label)
        self.assertIn('EA[Engineer-Advanced - High]',readme)
        self.assertIn('| engineer | Engineer, Engineer-Advanced |',(BASE/'docs/user-guide.md').read_text())
        self.assertEqual('1.5.2',I.VERSION)
        self.assertIn('direct Bash/Edit/Write/Agent/NotebookEdit excluded; leaf by instruction',(BASE/'docs/security-model.md').read_text())
