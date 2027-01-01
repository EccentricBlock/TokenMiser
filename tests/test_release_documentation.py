"""Offline documentation consistency, local links and fence checks.

This is not a full Markdown or Mermaid parser. External links and renderer
compatibility require separate authorised verification.
"""
from collections import Counter
import hashlib
from pathlib import Path
import re
import tempfile
import unittest
from urllib.parse import unquote, urlsplit

import no_taskmaster  # noqa: F401
from test_install import BASE, I

SUPPLIED = {'skills/taskmaster/docs/design/stage4.md': '010b82da42b9a4e8657e92a188d893a7c10a1d54748e7c746e0a2a73f07f8e00'}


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


# Support the link forms used by project guides; do not treat fenced code as prose.
# This is deliberately not a complete CommonMark parser.
DEST = r'(<[^>\n]+>|[^\s)]+)'
INLINE = re.compile(r'!?\[[^\]\n]+\]\(' + DEST + r'(?:\s+["\'][^\n]*?["\'])?\s*\)')
REFERENCE = re.compile(r'^ {0,3}\[[^\]\n]+\]:\s*' + DEST, re.M)


def local_links(path, root):
    text = '\n'.join(prose(path.read_text(encoding='utf-8')))
    for expression in (INLINE, REFERENCE):
        for match in expression.finditer(text):
            raw = match[1].removeprefix('<').removesuffix('>')
            url = urlsplit(raw)
            if url.scheme or url.netloc:
                continue
            target = (path.parent / unquote(url.path)).resolve() if url.path else path.resolve()
            if not target.is_relative_to(root.resolve()):
                raise ValueError(f'{path}: link escapes distribution: {raw}')
            if not (target.is_file() or target.is_dir()):
                raise ValueError(f'{path}: missing link target: {raw}')
            if url.fragment and target.suffix.lower() == '.md' and unquote(url.fragment) not in anchors(target):
                raise ValueError(f'{path}: missing heading fragment: {raw}')
            yield raw, bool(url.fragment and target.suffix.lower() == '.md')


class ReleaseDocumentationTests(unittest.TestCase):
    def test_active_markdown_local_links_fragments_and_fences(self):
        directories = ('docs', 'references', 'evals', 'skills', 'templates')
        paths = sorted(set(BASE.glob('*.md')) | {p for d in directories for p in (BASE/d).rglob('*.md')})
        count = fragments = 0
        for p in paths:
            rel = p.relative_to(BASE).as_posix()
            # This file's links are relative to its package root, not its own directory. It is excused only while
            # byte-identical to the pinned digest, so any edit subjects it to the normal link checks.
            if SUPPLIED.get(rel) == hashlib.sha256(p.read_bytes()).hexdigest():
                continue
            with self.subTest(path=rel):
                for _, fragment in local_links(p, BASE):
                    count += 1
                    fragments += fragment
        self.assertGreater(count, 0)
        self.assertGreater(fragments, 0)

    def test_link_validator_boundary_and_supported_forms(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); root = parent / 'distribution'; root.mkdir()
            outside = parent / 'outside.md'; outside.write_text('# Outside\n')
            target = root / 'space name.md'; target.write_text('# Hello\n# Hello\n')
            doc = root / 'guide.md'
            doc.write_text('# Local\n[title](<space name.md#hello-1>)\n'
                           '![image](space%20name.md)\n[ref]: space%20name.md#hello\n'
                           '[self](#local)\n```md\n[ignore](missing.md)\n```\n')
            self.assertEqual(4, len(list(local_links(doc, root))))
            (root / 'alias.md').symlink_to(outside)
            for bad in ('[escape](../outside.md)', '[encoded](%2e%2e/outside.md)',
                        '[alias](alias.md)', '[missing](absent.md)',
                        '[fragment](space%20name.md#wrong)', '[ref]: ../outside.md'):
                with self.subTest(bad=bad):
                    doc.write_text(bad)
                    with self.assertRaises(ValueError):
                        list(local_links(doc, root))
            doc.write_text('```md\n[ignore](missing.md)\n')
            with self.assertRaises(ValueError):
                list(local_links(doc, root))

    def test_readme_selection_counts_from_renderer(self):
        readme=(BASE/'README.md').read_text()
        for label in ('investigator','diagnostics','engineer','reviewer','documentarian','task-clerk','tasks','engineer reviewer','all'):
            roles=list(I.ROLES) if label=='all' else label.split()
            rendered=I.selected_files(roles,False)
            count=sum(p.startswith('.claude/agents/') for p in rendered)
            row=re.search(r'^\| `'+re.escape(label)+r'` \| [^|]+ \| (\d+) \|$',readme,re.M)
            self.assertIsNotNone(row,label); self.assertEqual(count,int(row[1]),label)
        self.assertIn('Engineer-Advanced — Opus 5.6 High', readme)
        self.assertIn('Reviewer-Advanced — Opus 5.6 High', readme)
        self.assertIn('Diagnostics-Advanced — Opus 5.6 High', readme)
        self.assertIn('| engineer | Engineer, Engineer-Advanced |',(BASE/'docs/user-guide.md').read_text())
        self.assertEqual('1.6-RC3',I.VERSION)
        self.assertIn(f'# TokenMiser v{I.VERSION}', readme)
        self.assertIn(f'## {I.VERSION}', (BASE/'CHANGELOG.md').read_text())
        self.assertIn('Bash profile-dependent; direct Edit/Write/Agent/NotebookEdit excluded; leaf by instruction',(BASE/'docs/security-model.md').read_text())
