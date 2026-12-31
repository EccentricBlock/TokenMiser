"""Documents against code: version, models, agent groups and names, spawn rights, paths and flags.

Every expected value is read from the code (the installer's tables, the rendered agent definitions, the evaluator's
delegation edges and the scripts' own --help). A document is compared with those values; the test never carries
wording copied from a document. Each check takes a Docs object built from a directory, so the same check runs on
the real documents and on a temporary copy that a test then damages. A damaged copy must raise a problem that the
intact copy does not raise. Tables that a check reads carry a marker comment above them (an HTML comment on a line
of its own that names this file); a missing table or marker is a problem.

A pass is not proof that every statement is right. These claims are enforced only in these forms:
- models and effort: the README group table cell by cell; elsewhere only a model written as a family and version
  ("Opus 5.6", "claude-opus-5-6") or an effort level written next to the word effort ("high effort", "effort high"),
  tied to the nearest agent name in the same clause or to the page of that agent. Free prose that names neither is
  not read.
- spawn rights: the spawn table, the two delegation graphs, the native-capability table, and sentences of the form
  "X may spawn A, B and C", "X Agent limited by instruction to ...", and "X are leaves". Other wording is not read.
- counts: a number word or digit directly before "definitions", "definition identities", "groups", "combinations" or
  "selections" (the last two are the number of non-empty group selections), plus the
  few fixed sentences named in check_counts. A count in any other phrasing is not read.
- versions: "TokenMiser vX (" or "TokenMiser vX." statements, "machine identity", "installer X, release ID" and
  "release ID" statements, the README title and the newest CHANGELOG heading. A version in other prose is not read.
- flags: only after install.py, upgrade.py, plan_tool.py or $INSTALLER, in code fences and inline code, and the
  first column of the CLI table. Installed paths: only `.claude/...` and `.agents/skills/tokenmiser/...` spellings.
Exempt as history: PRUNED_PATHS (specifications, tests, the submodules and similar, by tree path
only), past CHANGELOG entries for every check, and, for the stale-model scan only, sections under a dated-result
heading or the HISTORICAL marker.
"""
import contextlib
import io
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
import test_install as helpers

I, BASE = helpers.I, helpers.BASE
for sub in ('evals', 'evals/harness', 'scripts'):
    sys.path.insert(0, str(BASE / sub))
import delegation_graph as G

MARKER = 'test_documentation_sync'
# The note above each table a check reads: a whole-line HTML comment that names this file.
NOTE = re.compile(r'<!--[^>]*tests/test_documentation_sync\.py[^>]*-->')
# Explicit marker that turns the section below its heading into a historical record for the stale-model scan.
HISTORICAL = '<!-- tokenmiser-docs: historical record -->'
DOC_TOP = ('README.md', 'SKILL.md', 'agent-start-here.md', 'CHANGELOG.md')
DOC_DIRS = ('docs', 'references', 'templates', 'skills/tokenmiser-tasks', 'skills/tokenmiser-knowledge', 'evals')
# Paths (relative to the tree root, never matched by directory name at any depth) whose contents are history,
# evidence, test material or a separately owned product: not current statements about TokenMiser.
PRUNED_PATHS = ('.git', 'scratchpad', 'tests', '.codebase-memory', 'docs/specifications', 'skills/taskmaster',
                'skills/git-workflow')
SCAN_SUFFIXES = frozenset(('.md', '.py', '.json', '.txt', '.yml', '.yaml', '.toml', '.sh', '.cfg'))
SCAN_LIMIT = 1_000_000
# Stale model identities that must not appear outside historical records.
STALE_MODELS = re.compile(r'(?<![A-Za-z])(?:claude[-_ ])?(?:opus|sonnet)[\s_-]*5[._-]5(?!\d)', re.I)
# Any model written as a family and a version, in the spellings people use.
MODEL_WORD = re.compile(r'(?<![A-Za-z])(?:claude[-_ ])?(haiku|sonnet|opus)[\s_-]*(\d+)[._-](\d+)(?!\d)', re.I)
# A dated heading is a historical record only if it is a result of a run (not a page title or a notes section).
DATED_RESULT = re.compile(r'(?=.*\b\d{4}-\d{2}-\d{2}\b)(?=.*\b(?:results?|validation|trial|run|evidence)\b)', re.I)
NUMBERS = {w: n for n, w in enumerate(
    'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen '
    'eighteen nineteen twenty'.split())}
ORDINALS = {w: n for n, w in enumerate(
    'zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth'.split())}
EFFORTS = 'high|medium|low|xhigh|max'


def display(role):
    """Role key to document spelling: investigator -> Investigator, task-clerk -> Task-Clerk."""
    return '-'.join(part.capitalize() for part in role.split('-'))


class Facts:
    """Everything the documents are compared with, read from the code.

    Construction never raises for an inconsistent installer: it records each inconsistency in `problems`, which the
    tests assert to be empty before any document is read.
    """

    def __init__(self):
        self.base = BASE
        self.problems = []
        self.version, self.release_id = I.VERSION, I.RELEASE_ID
        config = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP), 'inherit_mcp': True}
        self.agents = {}
        try:
            rendered = I.render(config, False, None)
        except Exception as exc:  # a broken installer table is a finding, not a crash
            rendered = {}
            self.problems.append(f'the installer cannot render the agent definitions: {exc!r}')
        for rel, data in rendered.items():
            if rel.startswith('.claude/agents/'):
                front = data.decode().split('---', 2)[1]
                self.agents[Path(rel).stem] = dict(re.findall(r'^(name|model|effort): (.+)$', front, re.M))
        for stem, fields in self.agents.items():
            if {'name', 'model', 'effort'} - set(fields):
                self.problems.append(f'agent {stem} renders without a name, model and effort')
                fields.update({k: '?' for k in ('name', 'model', 'effort') if k not in fields})
        self.groups = list(I.ROLES)
        self.group_agents, owned = {}, set()
        for g in self.groups:
            files = I.ROLE_FILES.get(g)
            if files is None:
                self.problems.append(f'group {g} has no entry in ROLE_FILES')
                files = ()
            stems = []
            for rel in sorted(files, key=lambda r: Path(r).stem):
                if rel.startswith('.claude/agents/'):
                    owned.add(rel)
                    if Path(rel).stem in self.agents:
                        stems.append(Path(rel).stem)
                    else:
                        self.problems.append(f'group {g} names the agent file {rel}, which the installer does not render')
            self.group_agents[g] = stems
        for rel in sorted(r for r in I.FILES if r.startswith('.claude/agents/') and r not in owned):
            self.problems.append(f'the installer defines {rel}, which belongs to no group')
        self.dependencies = {}
        for g in self.groups:
            if g not in I.DEPENDENCIES:
                self.problems.append(f'group {g} has no entry in DEPENDENCIES')
            self.dependencies[g] = list(I.DEPENDENCIES.get(g, ()))
        self.edges = {k: set(v) for k, v in G.EDGES.items()}
        if 'parent' not in self.edges:
            self.problems.append('the evaluator edges have no parent entry')
        for stem in sorted(self.agents):
            if stem not in self.edges:
                self.problems.append(f'the evaluator edges have no entry for {stem}')
        for stem in sorted(set(self.edges) - {'parent'} - set(self.agents)):
            self.problems.append(f'the evaluator edges name {stem}, which the installer does not render')
        self.native = {k: tuple(v) for k, v in I.NATIVE.items()}
        for stem in sorted(self.agents):
            if base_role(stem) not in self.native:
                self.problems.append(f'NATIVE has no entry for {base_role(stem)} (agent {stem})')
        # The skill steps install outside the release manifest; their directories come from the steps' own code.
        self.all_files = set(I.ALL_FILES)
        for name in ('taskmaster_setup', 'git_workflow_setup'):
            setup = load_module('doc_sync_' + name, BASE / f'scripts/{name}.py')
            self.all_files |= {setup.DEST + '/SKILL.md', setup.RECORD}
        self.names = {stem: f['name'] for stem, f in self.agents.items()}
        self.by_name = {name: stem for stem, name in self.names.items()}
        self._flags = self._actions = None

    def group_display(self, group):
        return self.names.get(group, display(group))

    def _load_help(self):
        self._flags, self._actions = help_flags()

    @property
    def flags(self):
        if self._flags is None:
            self._load_help()
        return self._flags

    @property
    def actions(self):
        if self._actions is None:
            self._load_help()
        return self._actions

    def model_phrase(self, stem):
        """claude-opus-5-6 -> ('Opus', '5.6')."""
        m = re.fullmatch(r'claude-(\w+)-(\d+)-(\d+)', self.agents[stem]['model'])
        return m[1].capitalize(), f'{m[2]}.{m[3]}'


def base_role(role):
    return role.removesuffix('-advanced')


# ---------------------------------------------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------------------------------------------

def fenced(lines):
    """Yield (line number, line, inside a code fence, fence language)."""
    fence = lang = None
    for n, line in enumerate(lines, 1):
        m = re.match(r'^\s{0,3}(`{3,}|~{3,})\s*([\w-]*)', line)
        if fence:
            if m and m[1][0] == fence[0] and len(m[1]) >= len(fence) and not line.strip().strip('`~'):
                fence = lang = None
                yield n, line, True, ''
            else:
                yield n, line, True, lang
        elif m:
            fence, lang = m[1], m[2]
            yield n, line, True, lang
        else:
            yield n, line, False, ''


def pruned(rel):
    """True for a tree-relative path at or below one of PRUNED_PATHS, or inside a bytecode cache."""
    return '__pycache__' in rel.split('/') or any(rel == p or rel.startswith(p + '/') for p in PRUNED_PATHS)


def mask_history(rel, lines, version, dated=False):
    """Blank (never delete) historical lines so that line numbers stay true.

    Past CHANGELOG entries are always blanked. With dated=True (the stale-model scan only), so are the sections
    below a heading that is plainly a dated result ("Validation result 2026-01-01") and the sections whose first
    line is the explicit HISTORICAL marker. A date in a page title or in a notes heading hides nothing.
    """
    keep = [True] * len(lines)
    if rel == 'CHANGELOG.md':
        current = True
        for n, line in enumerate(lines):
            if line.startswith('## '):
                current = line[3:].strip() == version
            keep[n] = current
    skipping = None
    for n, line, in_fence, _ in fenced(lines):
        m = None if in_fence or not dated else re.match(r'^(#{1,6}) +(.*)$', line)
        if m:
            if skipping and len(m[1]) <= skipping:
                skipping = None
            following = next((l.strip() for l in lines[n:] if l.strip()), '')
            if not skipping and len(m[1]) >= 2 and (DATED_RESULT.match(m[2]) or following == HISTORICAL):
                skipping = len(m[1])
        if skipping:
            keep[n - 1] = False
    return [line if ok else '' for line, ok in zip(lines, keep)]


def doc_paths(root):
    paths = [root / r for r in DOC_TOP if (root / r).is_file()]
    for d in DOC_DIRS:
        for p in sorted((root / d).rglob('*.md')) if (root / d).is_dir() else ():
            if not pruned(p.relative_to(root).as_posix()):
                paths.append(p)
    return paths


class Docs:
    """The current-statement view of a documentation tree: raw lines and history-masked lines per file."""

    def __init__(self, root, version):
        self.root, self.version = Path(root), version
        self.raw, self.lines, self.dated = {}, {}, {}
        for p in doc_paths(self.root):
            rel = p.relative_to(self.root).as_posix()
            self.raw[rel] = p.read_text(encoding='utf-8').splitlines()
            self.lines[rel] = mask_history(rel, self.raw[rel], version)
            # The same lines with dated results blanked too; used only to excuse a retired model named in a result.
            self.dated[rel] = mask_history(rel, self.raw[rel], version, dated=True)

    def get(self, rel):
        return self.lines.get(rel, [])


SEPARATOR = re.compile(r'^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$')


def split_row(line):
    text = line.strip()
    text = text[1:] if text.startswith('|') else text
    text = text[:-1] if text.endswith('|') else text
    return [c.strip() for c in text.split('|')]


def tables(lines):
    found, i = [], 0
    while i + 1 < len(lines):
        if lines[i].lstrip().startswith('|') and SEPARATOR.match(lines[i + 1]):
            rows, j = [], i + 2
            while j < len(lines) and lines[j].lstrip().startswith('|'):
                rows.append((j + 1, split_row(lines[j])))
                j += 1
            found.append({'line': i + 1, 'header': split_row(lines[i]), 'rows': rows})
            i = j
        else:
            i += 1
    return found


def pick_table(docs, rel, wanted, problems):
    """The one table of rel whose header satisfies wanted, with its marker comment; else a problem."""
    lines = docs.get(rel)
    hits = [t for t in tables(lines) if wanted(t['header'])]
    if len(hits) != 1:
        problems.append(f'{rel}: expected one table for the {wanted.__doc__}, found {len(hits)}')
        return None
    table = hits[0]
    above = lines[max(0, table['line'] - 4):table['line'] - 1]
    if not any(NOTE.fullmatch(line.strip()) for line in above):
        problems.append(f'{rel}:{table["line"]}: the {wanted.__doc__} table has no "a test reads this table" note above it')
    return table


def header_starts(text):
    def wanted(header):
        return bool(header) and header[0].startswith(text)
    wanted.__doc__ = f'"{text}" table'
    return wanted


# ---------------------------------------------------------------------------------------------------------------
# Version
# ---------------------------------------------------------------------------------------------------------------

def check_version(docs, facts):
    problems = []
    first = next((l for l in docs.raw.get('CHANGELOG.md', []) if l.startswith('## ')), None)
    if first is None or first[3:].strip() != facts.version:
        problems.append(f'CHANGELOG.md: newest entry is {first!r}, the installer is {facts.version}')
    seen = 0
    patterns = (('TokenMiser v(\\d[\\w.+-]*?)(?= \\(|\\.(?:\\s|$))', facts.version),
                ('machine identity `([^`]+)`', facts.version),
                ('installer `([^`]+)`, release ID', facts.version), ('release ID `([^`]+)`', facts.release_id))
    for rel, lines in docs.lines.items():
        for n, line in enumerate(lines, 1):
            for pattern, expected in patterns:
                for m in re.finditer(pattern, line):
                    seen += 1
                    found = m[1].rstrip('.,;:')
                    if found != expected:
                        problems.append(f'{rel}:{n}: names version {found}, the code has {expected}')
    readme = docs.get('README.md')
    if not readme or not re.match(r'# TokenMiser v' + re.escape(facts.version) + r'\b', readme[0]):
        problems.append(f'README.md:1: the title does not carry version {facts.version}')
    if seen < 4:
        problems.append(f'only {seen} version statements found; the scan is not reading the documents')
    return problems


# ---------------------------------------------------------------------------------------------------------------
# Models and effort
# ---------------------------------------------------------------------------------------------------------------

def name_pattern(facts):
    names = sorted(facts.by_name, key=len, reverse=True)
    return '|'.join(re.escape(n).replace(r'\-', '[- ]') for n in names)


def model_id_of(match):
    return f'claude-{match[1].lower()}-{match[2]}-{match[3]}'


def mentions_in(line, facts):
    """(start, end, agent stem) for every agent named on a line, by name or by .claude/agents path."""
    names = re.compile(r'(?<![\w-])(?:' + name_pattern(facts) + r')(?![\w-])')
    paths = re.compile(r'agents/(' + '|'.join(re.escape(s) for s in facts.agents) + r')\.md')
    found = [(m.start(), m.end(), facts.by_name[m[0].replace(' ', '-')]) for m in names.finditer(line)]
    found += [(m.start(), m.end(), m[1]) for m in paths.finditer(line)]
    return sorted(found)


def segment_start(line, position):
    """Where the clause holding position begins: after the last semicolon or sentence end before it."""
    start = 0
    for m in re.finditer(r';|\.\s+(?=[A-Z`])', line[:position]):
        start = m.end()
    return start


def model_claims(line, facts, file_agent):
    """Yield (agent stem or None, model id, effort or None) for each model named on a line.

    An agent owns a model when it is the nearest agent name before it in the same clause, with no closing bracket,
    semicolon or sentence end between them and no other model between them. With no agent name in the clause at all,
    a page named after an agent speaks for that agent. The only effort read here is the capitalised word right after
    the model ("Sonnet 5.6 High"); other forms of effort go through effort_claims.
    """
    models = list(MODEL_WORD.finditer(line))
    mentions = mentions_in(line, facts)
    for model in models:
        start = segment_start(line, model.start())
        agent = None
        for _s, e, stem in reversed([x for x in mentions if x[0] >= start and x[1] <= model.start()]):
            gap = line[e:model.start()]
            if ')' not in gap and ';' not in gap and len(gap) <= 90 and not any(o.start() >= e and o.end() <= model.start() for o in models):
                agent = stem
            break
        if agent is None and not any(x[0] >= start and x[1] <= model.start() for x in mentions):
            agent = file_agent
        m = re.match(r'^`?,? (High|Medium|Low|XHigh|Max)\b', line[model.end():])
        yield agent, model_id_of(model), (m[1].lower() if m else None)


EFFORT_FORMS = (re.compile(r'\b(%s) effort\b' % EFFORTS, re.I),                  # high effort, at high effort, with high effort
                re.compile(r'\beffort[ :]+`?(%s)`?\b' % EFFORTS, re.I))           # effort high, (effort high), with effort `high`


def effort_claims(line, facts, file_agent):
    """Yield (agent stem or None, model id or None, effort) for each effort level stated in words on a line.

    Tied to the nearest agent name before it in the clause (an intervening model or bracket does not break the tie);
    with no agent name in the clause, to the page's own agent, else to the nearest model before it.
    """
    models = list(MODEL_WORD.finditer(line))
    mentions = mentions_in(line, facts)
    seen = set()
    for form in EFFORT_FORMS:
        for found in form.finditer(line):
            if found.start(1) in seen:
                continue
            seen.add(found.start(1))
            start = segment_start(line, found.start())
            before = [x for x in mentions if x[0] >= start and x[1] <= found.start()]
            agent = model = None
            if before and ';' not in line[before[-1][1]:found.start()] and len(line[before[-1][1]:found.start()]) <= 90:
                agent = before[-1][2]
            elif not before and file_agent:
                agent = file_agent
            elif not before:
                near = [x for x in models if x.start() >= start and x.end() <= found.start() and len(line[x.end():found.start()]) <= 90]
                if near:
                    model = model_id_of(near[-1])
            if agent or model:
                yield agent, model, found[1].lower()


def check_models(docs, facts):
    problems, claims = [], 0
    in_use = {a['model'] for a in facts.agents.values()}
    for rel, lines in docs.lines.items():
        stem = Path(rel).stem
        file_agent = stem if rel.startswith('docs/') and stem in facts.agents else None
        for n, line in enumerate(lines, 1):
            for agent, model_id, effort in model_claims(line, facts, file_agent):
                if agent is None:
                    if model_id not in in_use and docs.dated[rel][n - 1]:
                        problems.append(f'{rel}:{n}: names model {model_id}, which no agent requests')
                    continue
                claims += 1
                actual = facts.agents[agent]
                if model_id != actual['model']:
                    problems.append(f'{rel}:{n}: gives {facts.names[agent]} model {model_id}, the code requests {actual["model"]}')
                if effort and effort != actual['effort']:
                    problems.append(f'{rel}:{n}: gives {facts.names[agent]} effort {effort}, the code requests {actual["effort"]}')
            for agent, model_id, effort in effort_claims(line, facts, file_agent):
                claims += 1
                if agent:
                    actual = facts.agents[agent]['effort']
                    if effort != actual:
                        problems.append(f'{rel}:{n}: gives {facts.names[agent]} effort {effort}, the code requests {actual}')
                else:
                    levels = {a['effort'] for a in facts.agents.values() if a['model'] == model_id}
                    if effort not in levels:
                        problems.append(f'{rel}:{n}: gives model {model_id} effort {effort}, the agents on it request {sorted(levels) or "none"}')
    if claims < len(facts.agents):
        problems.append(f'only {claims} model statements tied to an agent; expected at least one per agent')
    return problems


def check_readme_models(docs, facts):
    problems = []
    table = pick_table(docs, 'README.md', header_starts('Selectable group'), problems)
    if table is None:
        return problems
    covered = []
    for n, cells in table['rows']:
        group = cells[0].strip('`')
        if group not in facts.groups or len(cells) < 2:
            problems.append(f'README.md:{n}: row names group {group!r}, which is not an agent group')
            continue
        covered.append(group)
        listed = []
        for part in cells[1].split(';'):
            m = re.fullmatch(r'(?P<name>[\w -]+?) — (?P<family>Haiku|Sonnet|Opus) (?P<model>\d+\.\d+) (?P<effort>\w+)', part.strip())
            if not m:
                problems.append(f'README.md:{n}: cannot read the model statement {part.strip()!r}')
                continue
            stem = facts.by_name.get(m['name'])
            if stem is None:
                problems.append(f'README.md:{n}: {m["name"]!r} is not an agent name')
                continue
            listed.append(stem)
            family, version = facts.model_phrase(stem)
            if (m['family'], m['model']) != (family, version):
                problems.append(f'README.md:{n}: gives {m["name"]} {m["family"]} {m["model"]}, the code requests {family} {version}')
            if m['effort'].lower() != facts.agents[stem]['effort']:
                problems.append(f'README.md:{n}: gives {m["name"]} effort {m["effort"].lower()}, the code requests {facts.agents[stem]["effort"]}')
        if sorted(listed) != facts.group_agents[group]:
            problems.append(f'README.md:{n}: group {group} lists {sorted(listed)}, the installer holds {facts.group_agents[group]}')
    if sorted(covered) != sorted(facts.groups):
        problems.append(f'README.md:{table["line"]}: the table covers groups {sorted(covered)}, the installer has {sorted(facts.groups)}')
    return problems


# ---------------------------------------------------------------------------------------------------------------
# Agent groups, names and counts
# ---------------------------------------------------------------------------------------------------------------

def expected_agent_count(facts, selection):
    return sum(r.startswith('.claude/agents/') for r in I.selected_files(selection, False))


def check_groups(docs, facts):
    problems = []
    table = pick_table(docs, 'README.md', header_starts('`--agents` selection'), problems)
    if table:
        labels = []
        for n, cells in table['rows']:
            label = cells[0].strip('`')
            selection = label.split()
            if len(cells) < 3 or not selection or any(s != 'all' and s not in facts.groups for s in selection):
                problems.append(f'README.md:{n}: selection {label!r} is not made of agent groups')
                continue
            labels.append(label)
            if selection == ['all']:
                expected = ['All']
            else:
                expected = [facts.group_display(g) for g in I.resolve_roles(selection)]
            if sorted(cells[1].split(', ')) != sorted(expected):
                problems.append(f'README.md:{n}: {label!r} resolves to {cells[1]!r}, the installer resolves {expected}')
            count = expected_agent_count(facts, selection)
            if cells[2] != str(count):
                problems.append(f'README.md:{n}: {label!r} installs {cells[2]} definitions, the installer renders {count}')
        missing = (set(facts.groups) | {'all'}) - set(labels)
        if missing:
            problems.append(f'README.md:{table["line"]}: no row for selection {sorted(missing)}')
    table = pick_table(docs, 'docs/user-guide.md', header_starts('Group'), problems)
    if table:
        covered = []
        for n, cells in table['rows']:
            group = cells[0]
            if group not in facts.groups or len(cells) < 3:
                problems.append(f'docs/user-guide.md:{n}: row names group {group!r}, which is not an agent group')
                continue
            covered.append(group)
            names = sorted(facts.names[s] for s in facts.group_agents[group])
            if sorted(cells[1].split(', ')) != names:
                problems.append(f'docs/user-guide.md:{n}: group {group} lists {cells[1]!r}, the installer holds {names}')
            deps = sorted(facts.group_display(d) for d in facts.dependencies[group]) or ['None']
            if sorted(cells[2].split(', ')) != deps:
                problems.append(f'docs/user-guide.md:{n}: group {group} adds {cells[2]!r}, the installer adds {deps}')
        if sorted(covered) != sorted(facts.groups):
            problems.append(f'docs/user-guide.md:{table["line"]}: the table covers {sorted(covered)}, the installer has {sorted(facts.groups)}')
    return problems


def check_counts(docs, facts):
    problems, found = [], 0
    definitions, groups = len(facts.agents), len(facts.groups)
    dependencies = len(facts.dependencies['tasks'])
    middle = r'(?:(?:agent|selectable|exact|lower-case|other|dependency|installable) )*'
    count = re.compile(r'\b(' + '|'.join(NUMBERS) + r'|\d+)\b[ -]' + middle + r'(definitions|definition identities|groups)\b')
    for rel, lines in docs.lines.items():
        for n, line in enumerate(lines, 1):
            for m in count.finditer(line):
                said = NUMBERS.get(m[1]) if m[1] in NUMBERS else int(m[1])
                if m[2].startswith('definition'):
                    expected = definitions
                else:
                    other = (re.search(r'\bother\b|\bdependency\b', m[0]) or line[:m.start()].endswith('other ')
                             or re.match(r' (?:they|it|that)\b.{0,25}depend', line[m.end():]))
                    expected = dependencies if other else groups
                found += 1
                if said != expected:
                    problems.append(f'{rel}:{n}: says {m[0]!r}, the code has {expected}')
            for m in re.finditer(r'\b(' + '|'.join(NUMBERS) + r'|\d+)\b[ -](?:group )?(?:combinations|selections)\b', line):
                found += 1
                said = NUMBERS[m[1]] if m[1] in NUMBERS else int(m[1])
                if said != 2 ** groups - 1:
                    problems.append(f'{rel}:{n}: says {m[0]!r}, the code has {2 ** groups - 1} selections for {groups} groups')
            for m in re.finditer(r'`tasks` is an? (\w+) `--agents` group', line):
                found += 1
                if ORDINALS.get(m[1]) != facts.groups.index('tasks') + 1:
                    problems.append(f'{rel}:{n}: calls `tasks` the {m[1]} group, it is number {facts.groups.index("tasks") + 1}')
            for m in re.finditer(r'\((\d+) for (\w+) groups; (\d+) before', line):
                found += 1
                if (int(m[1]), NUMBERS.get(m[2]), int(m[3])) != (2 ** groups - 1, groups, 2 ** (groups - 1) - 1):
                    problems.append(f'{rel}:{n}: says {m[0]!r}, the code has {2 ** groups - 1} selections for {groups} groups')
            for m in re.finditer(r'\b(\w+) agents \(([^)]*)\)', line):
                if m[1] not in NUMBERS:
                    continue
                listed = re.split(r', | and ', m[2])
                if not all(x in facts.by_name for x in listed):
                    continue
                owners = [g for g in facts.groups if sorted(facts.names[s] for s in facts.group_agents[g]) == sorted(listed)]
                found += 1
                if not owners or NUMBERS[m[1]] != len(listed):
                    problems.append(f'{rel}:{n}: says {m[0]!r}, which is no installer group of {NUMBERS[m[1]]} agents')
            m = re.search(r'alongside ([^)]*?), which hold ([\d, and]+) agents', line)
            if m:
                found += 1
                names = re.split(r', | and ', m[1])
                counts = [int(x) for x in re.split(r', | and ', m[2])]
                expected = [len(facts.group_agents[g]) if g in facts.group_agents else None for g in names]
                if len(names) != len(counts) or counts != expected:
                    problems.append(f'{rel}:{n}: gives {dict(zip(names, counts))}, the installer holds {dict(zip(names, expected))}')
    if found < 6:
        problems.append(f'only {found} count statements found; the scan is not reading the documents')
    return problems


# ---------------------------------------------------------------------------------------------------------------
# Spawn rights
# ---------------------------------------------------------------------------------------------------------------

def roles_in(text, facts):
    """Base-tier and advanced role keys whose agent names occur in text."""
    pattern = r'(?<![\w-])(?:' + name_pattern(facts) + r')(?![\w-])'
    return [facts.by_name[m[0].replace(' ', '-')] for m in re.finditer(pattern, text)]


def check_native_agent(native, edges, agents):
    """Agent is a native request of exactly the agents whose spawn rights are not empty."""
    problems = []
    spawners = {r for r in edges if r != 'parent'}
    if spawners != set(agents):
        problems.append(f'evaluator edges name {sorted(spawners)}, the installer renders {sorted(agents)}')
    for role in sorted(spawners):
        tools = native.get(base_role(role))
        if tools is None:
            problems.append(f'NATIVE has no entry for {role}')
        elif ('Agent' in tools) != bool(edges[role]):
            problems.append(f'{role} may spawn {sorted(edges[role])} but Agent in NATIVE is {"Agent" in tools}')
    return problems


def check_spawn_table(docs, facts):
    rel = 'docs/specialist-routing.md'
    problems = []
    table = pick_table(docs, rel, header_starts('Spawner'), problems)
    if table is None:
        return problems
    columns = []
    for cell in table['header'][1:]:
        stem = facts.by_name.get(cell)
        columns.append(stem)
        if stem is None:
            problems.append(f'{rel}:{table["line"]}: column {cell!r} is not an agent name')
    expected_columns = sorted(r for r in facts.edges if r != 'parent' and not r.endswith('-advanced'))
    if sorted(c for c in columns if c) != expected_columns:
        problems.append(f'{rel}:{table["line"]}: columns {sorted(c for c in columns if c)}, the agents are {expected_columns}')
    covered = set()
    for n, cells in table['rows']:
        label = cells[0]
        spawners = ['parent'] if label.startswith('Parent') else roles_in(label, facts)
        if not spawners or len(cells) != len(columns) + 1:
            problems.append(f'{rel}:{n}: row {label!r} names no agent or has the wrong width')
            continue
        covered |= set(spawners)
        for role in spawners[1:]:
            if facts.edges[role] != facts.edges[spawners[0]]:
                problems.append(f'{rel}:{n}: tiers {spawners} have different spawn rights in the code')
        children = facts.edges[spawners[0]]
        for stem, cell in zip(columns, cells[1:]):
            if stem is None:
                continue
            advanced = stem + '-advanced'
            allowed = stem in children
            says_yes = cell.startswith(('Yes', 'Self-commission only'))
            says_no = cell.startswith('No')
            if not (says_yes or says_no) or says_yes != allowed:
                problems.append(f'{rel}:{n}: {label.split(" (")[0]} to {facts.names[stem]} is {cell!r}, the evaluator edge is {"allowed" if allowed else "absent"}')
                continue
            if advanced in facts.edges:
                conditional = bool(re.search(re.escape(facts.names[advanced]) + r' only', cell))
                if conditional != (advanced in children):
                    problems.append(f'{rel}:{n}: {label.split(" (")[0]} to {facts.names[advanced]} is {cell!r}, the evaluator edge is {"allowed" if advanced in children else "absent"}')
    if covered != set(facts.edges):
        problems.append(f'{rel}:{table["line"]}: rows cover {sorted(covered)}, the evaluator has {sorted(facts.edges)}')
    return problems


def mermaid_edges(lines, facts):
    """Nodes and arrows of each mermaid flowchart: {node: roles}, [(line, from, to)]."""
    nodes, arrows = {}, []
    for n, line, in_fence, lang in fenced(lines):
        if not (in_fence and lang == 'mermaid'):
            continue
        d = re.match(r'^\s*(\w+)\["([^"]*)"\]\s*$', line)
        if d:
            label = d[2].split('<br/>')[0]
            nodes[d[1]] = ['parent'] if label.startswith('Parent') else sorted({base_role(r) for r in roles_in(label, facts)})
        e = re.match(r'^\s*(\w+)\s*-->(?:\|"[^"]*"\|)?\s*(\w+)\s*$', line)
        if e:
            arrows.append((n, e[1], e[2]))
    return nodes, arrows


def check_spawn_graphs(docs, facts):
    problems = []
    base_edges = {(base_role(a), base_role(b)) for a, targets in facts.edges.items() for b in targets}
    for rel, exact in (('docs/specialist-routing.md', True), ('README.md', False)):
        nodes, arrows = mermaid_edges(docs.get(rel), facts)
        if not nodes or not arrows:
            problems.append(f'{rel}: no mermaid delegation graph found')
            continue
        drawn = {(a, b): n for n, a, b in arrows}
        for (a, b), n in sorted(drawn.items(), key=lambda x: x[1]):
            if a not in nodes or b not in nodes or not nodes[a] or not nodes[b]:
                problems.append(f'{rel}:{n}: arrow {a} to {b} joins a node that names no agent')
            elif not all((x, y) in base_edges for x in nodes[a] for y in nodes[b]):
                problems.append(f'{rel}:{n}: arrow {nodes[a]} to {nodes[b]} is not an evaluator edge')
        if exact:
            for a, names_a in nodes.items():
                for b, names_b in nodes.items():
                    if names_a and names_b and (a, b) not in drawn and any((x, y) in base_edges for x in names_a for y in names_b):
                        problems.append(f'{rel}: no arrow from {names_a} to {names_b}, which the evaluator allows')
    return problems


def check_spawn_prose(docs, facts):
    problems, found = [], 0
    name = r'(?:' + name_pattern(facts) + r')'
    item = name + r'(?: \([^)]*\))?'
    subject = fr'(?<![\w-]){name}(?:, {name})*(?: (?:and|or) {name})?(?: tiers)?'
    objects = fr'(?:nothing|{item}(?:, {item})*(?: (?:and|or) {item})?)'
    spawns = re.compile(fr'(?P<subject>{subject}) (?:may )?spawns? (?:only )?(?P<objects>{objects})')
    leaves = re.compile(fr'(?P<subject>{subject}) (?:are|is) (?:a )?(?:read-only )?(?:leaf|leaves)\b')
    loose = r'(?:, | (?:and|or)(?: to)? )'
    limited = re.compile(fr'(?P<before>(?:{subject} )?)Agent (?:is |kept but )?limited by instruction to '
                         fr'(?P<objects>(?:{item})(?:{loose}(?:{item}))*)(?=[ ;.,|])')

    def stems(text):
        return [facts.by_name[m[0].replace(' ', '-')] for m in re.finditer(name, text)]

    for rel, lines in docs.lines.items():
        for n, line in enumerate(lines, 1):
            for m in spawns.finditer(line):
                subjects = stems(m['subject'])
                expected = {base_role(c) for c in facts.edges[subjects[0]]}
                said = {base_role(s) for s in stems(re.sub(r'\([^)]*\)', '', m['objects']))}
                found += 1
                if any(facts.edges[s] != facts.edges[subjects[0]] for s in subjects):
                    problems.append(f'{rel}:{n}: {m["subject"]!r} share one sentence but not one spawn list in the code')
                elif said != expected:
                    problems.append(f'{rel}:{n}: says {m[0]!r}, the evaluator edges give {sorted(expected)}')
            for m in limited.finditer(line):
                # The subject is the name in front of Agent, else the first cell of a table row, else the page's own agent.
                row = split_row(line)[0] if line.lstrip().startswith('|') else ''
                page = Path(rel).stem
                subjects = (stems(m['before']) or stems(row) or ([page] if rel.startswith('docs/') and page in facts.agents else []))
                if not subjects:
                    continue
                expected = {base_role(c) for c in facts.edges[subjects[0]]}
                said = {base_role(x) for x in stems(re.sub(r'\([^)]*\)', '', m['objects']))}
                found += 1
                if said != expected:
                    problems.append(f'{rel}:{n}: gives {facts.names[subjects[0]]} the Agent children {sorted(said)}, the evaluator edges give {sorted(expected)}')
            for m in leaves.finditer(line):
                found += 1
                busy = [s for s in stems(m['subject']) if facts.edges[s]]
                if busy:
                    problems.append(f'{rel}:{n}: calls {busy} a leaf, but the evaluator lets it spawn')
    if found < 3:
        problems.append(f'only {found} spawn statements found in prose; the scan is not reading the documents')
    return problems


def check_native_table(docs, facts):
    rel = 'docs/extensions.md'
    problems = []
    table = pick_table(docs, rel, header_starts('Roles'), problems)
    if table is None:
        return problems
    covered = set()
    for n, cells in table['rows']:
        roles = roles_in(cells[0], facts)
        if not roles or len(cells) < 2:
            problems.append(f'{rel}:{n}: row {cells[0]!r} names no agent')
            continue
        said = set(re.findall(r'\b(LSP|Bash|Edit|Write|Agent)\b', cells[1]))
        for role in roles:
            covered.add(base_role(role))
            native = set(facts.native[base_role(role)])
            expected = native & {'LSP', 'Bash', 'Edit', 'Write', 'Agent'}
            # A shell profile can add Bash to a role that does not request it natively, and the table says so.
            profile = base_role(role) in {base_role(r) for r in I.SHELL_ROLES} and 'Bash' not in native
            if profile:
                expected.add('Bash')
            if said != expected:
                problems.append(f'{rel}:{n}: lists {sorted(said)} for {facts.names[role]}, the installer requests {sorted(expected)}')
            if profile and 'Bash' in said and 'profile-dependent' not in cells[1]:
                problems.append(f'{rel}:{n}: Bash for {facts.names[role]} comes from a shell profile and the row does not say so')
    if covered != set(facts.native):
        problems.append(f'{rel}:{table["line"]}: rows cover {sorted(covered)}, NATIVE has {sorted(facts.native)}')
    return problems


# ---------------------------------------------------------------------------------------------------------------
# Installed paths
# ---------------------------------------------------------------------------------------------------------------

# The skill package itself is not an installed file; the installer never writes under these.
PACKAGE_DIRS = ('.claude/skills/tokenmiser', '.agents/skills/tokenmiser')
INSTALLED_ROOTS = ('.claude/agents', '.claude/rules', '.claude/skills', '.claude/tokenmiser')


def check_paths(docs, facts):
    problems, seen = [], 0
    claude = re.compile(r'(?<![\w./-])(\.claude/[A-Za-z0-9_./-]*[A-Za-z0-9_])')
    package = re.compile(r'(?<![\w./-])\.agents/skills/tokenmiser/([A-Za-z0-9_./-]*[A-Za-z0-9_])')
    for rel, lines in docs.lines.items():
        for n, line in enumerate(lines, 1):
            for m in claude.finditer(line):
                path = m[1]
                if re.match(r'\.claude/tokenmiser-install\.json$', path):
                    seen += 1
                    if path != I.STATE:
                        problems.append(f'{rel}:{n}: names {path}, the installer writes {I.STATE}')
                    continue
                if not any(path == r or path.startswith(r + '/') for r in INSTALLED_ROOTS):
                    continue
                seen += 1
                if path in PACKAGE_DIRS:
                    continue
                if path not in facts.all_files and not any(f.startswith(path + '/') for f in facts.all_files):
                    problems.append(f'{rel}:{n}: names installed path {path}, which is in no installer file map')
            for m in package.finditer(line):
                seen += 1
                if not (facts.base / m[1]).exists():
                    problems.append(f'{rel}:{n}: names package path {m[1]}, which does not exist')
    if seen < 5:
        problems.append(f'only {seen} installed paths found; the scan is not reading the documents')
    return problems


# ---------------------------------------------------------------------------------------------------------------
# Command-line flags
# ---------------------------------------------------------------------------------------------------------------

def usage_flags(argv_call):
    """Flags in the usage block of a --help output, which argparse writes for every option."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), patch.dict(os.environ, {'COLUMNS': '300'}):
        try:
            argv_call()
        except SystemExit:
            pass
    text = out.getvalue()
    return set(re.findall(r'(?<![\w-])--[a-z][a-z0-9-]*', text.split('\n\n', 1)[0]))


def load_module(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def help_flags():
    """({(script, subcommand or None): flags in that --help}, {script: its actions or subcommands}).

    upgrade.py also takes every install.py option, as its own help says.
    """
    upgrade = load_module('doc_sync_upgrade', BASE / 'scripts/upgrade.py')
    plan_tool = load_module('doc_sync_plan_tool', BASE / 'templates/plan_tool.py')
    flags = {('install.py', None): usage_flags(lambda: I.main(['--help'])),
             ('install.py', 'routing-policy'): usage_flags(lambda: I.main(['routing-policy', '--help'])),
             ('upgrade.py', None): usage_flags(lambda: upgrade.main(['--help']))}
    flags[('upgrade.py', None)] |= flags[('install.py', None)]
    out = io.StringIO()
    with contextlib.redirect_stdout(out), patch.dict(os.environ, {'COLUMNS': '300'}):
        try:
            I.main(['--help'])
        except SystemExit:
            pass
    usage = out.getvalue().split('\n\n', 1)[0]
    actions = next(set(b.split(',')) for b in re.findall(r'\{([\w,-]+)\}', usage) if 'install' in b.split(','))
    parent = usage_flags(lambda: plan_tool.main(['--help']))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            plan_tool.main(['--help'])
        except SystemExit:
            pass
    subcommands = set(re.search(r'\{([\w,]+)\}', out.getvalue())[1].split(','))
    for sub in subcommands:
        flags[('plan_tool.py', sub)] = usage_flags(lambda sub=sub: plan_tool.main([sub, '--help'])) | parent
    return flags, {'install.py': actions | {'routing-policy'}, 'plan_tool.py': subcommands}


SCRIPT = re.compile(r'(?<![\w$./-])(?:\S*/)?(install\.py|upgrade\.py|plan_tool\.py)\b|\$INSTALLER\b')


def command_candidates(lines):
    """Command texts: whole logical lines inside code fences, inline code spans elsewhere."""
    pending, start = '', None
    for n, line, in_fence, _ in fenced(lines):
        if in_fence:
            pending = pending + ' ' + line.strip().rstrip('\\') if pending else line.strip().rstrip('\\')
            start = start or n
            if not line.rstrip().endswith('\\'):
                yield start, pending
                pending, start = '', None
        else:
            for m in re.finditer(r'`([^`\n]+)`', line):
                yield n, m[1]


def script_calls(text):
    """(script, text after it) for each call of a script in a command text, also after |, && and ; on the same line."""
    for segment in re.split(r' \|\|? | && | ; ', text.split(' # ')[0]):
        found = list(SCRIPT.finditer(segment))
        for i, m in enumerate(found):
            if 'taskmaster/' in m[0]:    # taskmaster's own installer, not TokenMiser's: its options are not ours
                continue
            stop = found[i + 1].start() if i + 1 < len(found) else len(segment)
            yield m[1] or 'install.py', segment[m.end():stop].split(' > ')[0]


def check_flags(docs, facts):
    problems, shown = [], 0
    for rel, lines in docs.lines.items():
        for n, text in command_candidates(lines):
            for script, tail in script_calls(text):
                words = re.findall(r'[\w$-][\w$./<>-]*', tail)
                flags = [w for w in words if re.fullmatch(r'--[a-z][a-z0-9-]*', w)]
                # An action is a literal word right after the script (not "install.py:358", not a placeholder).
                first = words[0] if words and tail[:1] in (' ', '"', "'") and not words[0].startswith(('-', '$', '<')) \
                    and not words[0].isupper() else None
                if script in facts.actions and first is not None and first not in facts.actions[script]:
                    problems.append(f'{rel}:{n}: runs {script} {first}, which is not one of its {"subcommands" if script == "plan_tool.py" else "actions"} {sorted(facts.actions[script])}')
                    continue
                if script == 'plan_tool.py':
                    known = facts.flags[(script, first)] if first else set().union(*(v for k, v in facts.flags.items() if k[0] == script))
                elif first == 'routing-policy':
                    known = facts.flags[('install.py', 'routing-policy')]
                else:
                    known = facts.flags[(script, None)]
                for flag in flags:
                    shown += 1
                    if flag not in known and flag != '--help':
                        problems.append(f'{rel}:{n}: shows {flag} for {script}{" " + first if script == "plan_tool.py" and first else ""}, which its --help does not list')
    table = pick_table(docs, 'docs/user-guide.md', header_starts('Operation or option'), problems)
    for n, cells in (table['rows'] if table else ()):
        for flag in re.findall(r'(?<![\w-])--[a-z][a-z0-9-]*', cells[0]):
            shown += 1
            if flag not in facts.flags[('install.py', None)] and flag != '--help':
                problems.append(f'docs/user-guide.md:{n}: lists {flag}, which install.py --help does not')
    if shown < 20:
        problems.append(f'only {shown} command-line flags found; the scan is not reading the documents')
    return problems


# ---------------------------------------------------------------------------------------------------------------
# Stale model names anywhere outside historical records
# ---------------------------------------------------------------------------------------------------------------

def check_stale_models(root, version):
    problems = []
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath).relative_to(root).as_posix()
        here = '' if here == '.' else here + '/'
        dirnames[:] = sorted(d for d in dirnames if not pruned(here + d))
        for name in sorted(filenames):
            p = Path(dirpath) / name
            rel = here + name
            if p.suffix not in SCAN_SUFFIXES or p.is_symlink() or pruned(rel) or p.stat().st_size > SCAN_LIMIT:
                continue
            try:
                lines = p.read_text(encoding='utf-8').splitlines()
            except UnicodeDecodeError:
                continue
            if p.suffix == '.md':
                lines = mask_history(rel, lines, version, dated=True)
            for n, line in enumerate(lines, 1):
                for m in STALE_MODELS.finditer(line):
                    problems.append(f'{rel}:{n}: names {m[0]}, a model the release no longer requests')
    return problems


# ---------------------------------------------------------------------------------------------------------------
# The checks, by fact class
# ---------------------------------------------------------------------------------------------------------------

def run_all(root, facts):
    docs = Docs(root, facts.version)
    return {
        'version': check_version(docs, facts),
        'models': check_models(docs, facts) + check_readme_models(docs, facts),
        'groups': check_groups(docs, facts) + check_counts(docs, facts),
        'spawn': check_spawn_table(docs, facts) + check_spawn_graphs(docs, facts) + check_spawn_prose(docs, facts)
                 + check_native_table(docs, facts) + check_native_agent(facts.native, facts.edges, facts.agents),
        'paths': check_paths(docs, facts),
        'flags': check_flags(docs, facts),
        'stale': check_stale_models(root, facts.version),
    }


_FACTS = None


def facts():
    global _FACTS
    if _FACTS is None:
        _FACTS = Facts()
    return _FACTS


class RealDocumentsAgreeWithCode(unittest.TestCase):
    """The documents in this checkout, one test per fact class. A failure lists every disagreement."""

    @classmethod
    def setUpClass(cls):
        cls.facts = facts()
        cls.found = None if cls.facts.problems else run_all(BASE, cls.facts)

    def agree(self, key):
        self.assertEqual([], self.facts.problems, 'the installer tables disagree with each other, so no document can be checked')
        self.assertEqual([], self.found[key], '\n' + '\n'.join(self.found[key]))

    def test_version(self):
        self.agree('version')

    def test_model_and_effort_of_each_agent(self):
        self.agree('models')

    def test_agent_groups_names_and_counts(self):
        self.agree('groups')

    def test_spawn_rights_and_agent_tool(self):
        self.agree('spawn')

    def test_installed_paths(self):
        self.agree('paths')

    def test_command_line_flags(self):
        self.agree('flags')

    def test_no_stale_models_outside_history(self):
        self.agree('stale')


class FixtureTests(unittest.TestCase):
    """Damage one fact in a temporary copy of the documents and expect a new problem in its class.

    The intact copy is checked first, so that a problem already present in the real documents cannot
    stand in for the one the damage causes. Every edit keeps the line count, so line numbers stay comparable.
    """

    def setUp(self):
        self.assertEqual([], self.facts.problems, 'the installer tables disagree with each other, so no document can be checked')

    @classmethod
    def setUpClass(cls):
        cls.facts = facts()
        if cls.facts.problems:
            cls.files, cls.baseline = {}, {}
            return
        cls.files = {}
        for p in doc_paths(BASE):
            cls.files[p.relative_to(BASE).as_posix()] = p.read_text(encoding='utf-8')
        for p in sorted((BASE / 'docs/specifications').glob('*.md')):
            cls.files[p.relative_to(BASE).as_posix()] = p.read_text(encoding='utf-8')
        cls.baseline = cls.check_copy(cls.files)

    @classmethod
    def check_copy(cls, files):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel, text in files.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text, encoding='utf-8')
            return run_all(root, cls.facts)

    def damaged(self, rel, old, new, count=1):
        files = dict(self.files)
        self.assertTrue(old in files[rel], f'{rel} no longer holds the text this test damages: {old!r}')
        files[rel] = files[rel].replace(old, new, count)
        self.assertEqual(len(files[rel].splitlines()), len(self.files[rel].splitlines()))
        return self.check_copy(files)

    def assertDetected(self, found, key, *fragments):
        fresh = sorted(set(found[key]) - set(self.baseline[key]))
        self.assertTrue(fresh, f'damage to a {key} fact went unnoticed')
        for fragment in fragments:
            self.assertTrue(any(fragment in p for p in fresh), f'{fragment!r} not in {fresh}')

    # version
    def test_version_in_the_title(self):
        found = self.damaged('README.md', f'# TokenMiser v{I.VERSION}', '# TokenMiser v1.5.7.5')
        self.assertDetected(found, 'version', 'README.md:1', '1.5.7.5')

    def test_version_in_the_newest_changelog_entry(self):
        found = self.damaged('CHANGELOG.md', f'## {I.VERSION}', '## 1.5.7.5')
        self.assertDetected(found, 'version', 'CHANGELOG.md')

    def test_version_in_a_release_identity_statement(self):
        found = self.damaged('docs/maintenance.md', f'release ID `{I.RELEASE_ID}`', 'release ID `1.5.7.5`')
        self.assertDetected(found, 'version', 'docs/maintenance.md', '1.5.7.5')

    # model and effort
    def test_model_in_the_readme_table(self):
        found = self.damaged('README.md', 'Engineer — Sonnet 5.6 High', 'Engineer — Opus 5.6 High')
        self.assertDetected(found, 'models', 'README.md', 'Engineer')

    def test_effort_in_the_readme_table(self):
        found = self.damaged('README.md', 'Task-Clerk — Haiku 5.5 Medium', 'Task-Clerk — Haiku 5.5 High')
        self.assertDetected(found, 'models', 'Task-Clerk', 'effort')

    def test_model_id_and_effort_in_a_role_page(self):
        found = self.damaged('docs/coordinator.md', '`claude-opus-5-6` with effort `medium`', '`claude-opus-5-6` with effort `high`')
        self.assertDetected(found, 'models', 'Coordinator', 'effort')
        found = self.damaged('docs/task-workflow.md', '`claude-opus-5-6`, effort medium', '`claude-sonnet-5-6`, effort medium')
        self.assertDetected(found, 'models', 'Coordinator', 'claude-sonnet-5-6')

    def test_model_in_a_prose_sentence(self):
        found = self.damaged('docs/diagnostics.md', 'Diagnostics` (Sonnet 5.6 High)', 'Diagnostics` (Sonnet 5.6 Low)')
        self.assertDetected(found, 'models', 'Diagnostics', 'effort')

    # groups, names and counts
    def test_agent_name_in_a_group_table(self):
        found = self.damaged('docs/user-guide.md', '| engineer | Engineer, Engineer-Advanced |', '| engineer | Engineer, Engineer-Plus |')
        self.assertDetected(found, 'groups', 'docs/user-guide.md', 'engineer')

    def test_dependency_in_a_group_table(self):
        found = self.damaged('docs/user-guide.md', '| reviewer | Reviewer, Reviewer-Advanced | Investigator |',
                             '| reviewer | Reviewer, Reviewer-Advanced | Engineer |')
        self.assertDetected(found, 'groups', 'reviewer')

    def test_definition_count_in_the_selection_table(self):
        found = self.damaged('README.md', '| `engineer` | Investigator, Diagnostics, Engineer | 5 |', '| `engineer` | Investigator, Diagnostics, Engineer | 4 |')
        self.assertDetected(found, 'groups', 'README.md', '5')

    def test_resolved_groups_in_the_selection_table(self):
        found = self.damaged('README.md', '| `reviewer` | Investigator, Reviewer | 3 |', '| `reviewer` | Reviewer | 3 |')
        self.assertDetected(found, 'groups', 'reviewer')

    def test_number_of_definitions_and_groups_in_prose(self):
        found = self.damaged('agent-start-here.md', 'twelve agent definitions in seven groups', 'eleven agent definitions in seven groups')
        self.assertDetected(found, 'groups', 'agent-start-here.md', 'eleven')
        found = self.damaged('agent-start-here.md', 'twelve agent definitions in seven groups', 'twelve agent definitions in eight groups')
        self.assertDetected(found, 'groups', 'agent-start-here.md', 'eight')
        found = self.damaged('docs/task-workflow.md', 'depends on the six other groups', 'depends on the five other groups')
        self.assertDetected(found, 'groups', 'docs/task-workflow.md', 'five')

    def test_number_of_group_combinations_and_selections_in_prose(self):
        every = 2 ** len(self.facts.groups) - 1
        stale = every - 64  # the count before the seventh group
        for said, number, kept in ((f'all {stale} group combinations', stale, False), (f'the {stale} group selections', stale, False),
                                   (f'{stale} selections of seven groups', stale, False), (f'all {every} group combinations', every, True),
                                   (f'the {every} group selections', every, True), (f'{every} selections of seven groups', every, True)):
            with self.subTest(said=said):
                files = dict(self.files)
                files['docs/limitations.md'] += f'\nThe installer tests cover {said}.\n'
                fresh = set(self.check_copy(files)['groups']) - set(self.baseline['groups'])
                self.assertEqual(not kept, bool(fresh), fresh)
                if not kept:
                    self.assertTrue(any(f"says '{number}" in p and f'the code has {every}' in p for p in fresh), fresh)

    def test_per_group_agent_counts_in_prose(self):
        found = self.damaged('SKILL.md', 'which hold 1, 2, 2, 2, 1 and 1 agents', 'which hold 1, 2, 3, 2, 1 and 1 agents')
        self.assertDetected(found, 'groups', 'SKILL.md')

    # spawn rights
    def test_spawn_table_cell(self):
        found = self.damaged('docs/specialist-routing.md', '| Reviewer tiers (Reviewer, Reviewer-Advanced) | Yes | No | No | No | No | Yes, retrieval of task text only |',
                             '| Reviewer tiers (Reviewer, Reviewer-Advanced) | Yes | No | No | No | Yes | Yes, retrieval of task text only |')
        self.assertDetected(found, 'spawn', 'docs/specialist-routing.md', 'Documentarian')

    def test_spawn_table_advanced_qualifier(self):
        found = self.damaged('docs/specialist-routing.md', 'Yes; Reviewer-Advanced only with explicit approval from the independent requester',
                             'Yes')
        self.assertDetected(found, 'spawn', 'Reviewer-Advanced')

    def test_spawn_table_leaf_row(self):
        found = self.damaged('docs/specialist-routing.md', '| Task-Clerk | No (leaf) | No |', '| Task-Clerk | Yes | No |')
        self.assertDetected(found, 'spawn', 'Task-Clerk')

    def test_spawn_graph_edge(self):
        found = self.damaged('docs/specialist-routing.md', '    D -->|"Discovery"| I\n', '    D -->|"Discovery"| C\n')
        self.assertDetected(found, 'spawn', 'docs/specialist-routing.md')

    def test_spawn_list_in_prose(self):
        found = self.damaged('SKILL.md', 'Documentarian may spawn Investigator, Reviewer and Task-Clerk',
                             'Documentarian may spawn Investigator, Engineer and Task-Clerk')
        self.assertDetected(found, 'spawn', 'SKILL.md', 'Documentarian')

    def test_leaf_claim_in_prose(self):
        found = self.damaged('SKILL.md', 'Investigator and Task-Clerk spawn nothing', 'Investigator, Documentarian and Task-Clerk are leaves')
        self.assertDetected(found, 'spawn', 'SKILL.md', 'documentarian')

    def test_limited_agent_list_in_a_table_row(self):
        found = self.damaged('docs/security-model.md', 'Agent limited by instruction to Investigator and Task-Clerk |',
                             'Agent limited by instruction to Investigator, Reviewer and Task-Clerk |')
        self.assertDetected(found, 'spawn', 'docs/security-model.md', 'Diagnostics')

    def test_limited_agent_list_on_a_role_page(self):
        found = self.damaged('docs/documentarian.md', 'limited by instruction to Investigator, Task-Clerk and Reviewer',
                             'limited by instruction to Investigator and Task-Clerk')
        self.assertDetected(found, 'spawn', 'docs/documentarian.md', 'Documentarian')

    def test_native_capability_table(self):
        found = self.damaged('docs/extensions.md', '| Documentarian | LSP, Edit, Write, Agent, Bash (profile-dependent) |',
                             '| Documentarian | LSP, Edit, Write, Bash (profile-dependent) |')
        self.assertDetected(found, 'spawn', 'docs/extensions.md', 'Documentarian')

    def test_agent_in_native_for_every_spawner(self):
        facts_ = self.facts
        self.assertEqual([], check_native_agent(facts_.native, facts_.edges, facts_.agents))
        without = dict(facts_.native, documentarian=tuple(t for t in facts_.native['documentarian'] if t != 'Agent'))
        self.assertTrue(any('documentarian' in p for p in check_native_agent(without, facts_.edges, facts_.agents)))
        extra = dict(facts_.native, investigator=(*facts_.native['investigator'], 'Agent'))
        self.assertTrue(any('investigator' in p for p in check_native_agent(extra, facts_.edges, facts_.agents)))
        missing = {k: v for k, v in facts_.native.items() if k != 'coordinator'}
        self.assertTrue(any('coordinator' in p for p in check_native_agent(missing, facts_.edges, facts_.agents)))
        edges = dict(facts_.edges, investigator={'task-clerk'})
        self.assertTrue(any('investigator' in p for p in check_native_agent(facts_.native, edges, facts_.agents)))

    # installed paths
    def test_installed_path(self):
        found = self.damaged('docs/task-workflow.md', '.claude/tokenmiser/plan_tool.py', '.claude/tokenmiser/plan_helper.py')
        self.assertDetected(found, 'paths', 'plan_helper.py')

    def test_installed_agent_path(self):
        found = self.damaged('docs/task-workflow.md', '.claude/agents/coordinator.md', '.claude/agents/foreman.md')
        self.assertDetected(found, 'paths', 'foreman.md')

    def test_package_path(self):
        found = self.damaged('docs/cbm-installation.md', '.agents/skills/tokenmiser/scripts/cbm.py', '.agents/skills/tokenmiser/scripts/cbn.py')
        self.assertDetected(found, 'paths', 'cbn.py')

    # command-line flags
    def test_installer_flag_in_a_command(self):
        found = self.damaged('docs/user-guide.md', 'install --target "$HARNESS" --backup-dir "$BACKUP" --dry-run',
                             'install --target "$HARNESS" --backup-folder "$BACKUP" --dry-run')
        self.assertDetected(found, 'flags', '--backup-folder')

    def test_upgrade_script_flag(self):
        found = self.damaged('docs/user-guide.md', 'upgrade.py" --target "$HARNESS" --backup-dir "$BACKUP" --dry-run',
                             'upgrade.py" --target "$HARNESS" --backup-dir "$BACKUP" --dry-runs')
        self.assertDetected(found, 'flags', '--dry-runs')

    def test_plan_tool_flag(self):
        found = self.damaged('docs/build-plan.md', '`--digest` makes `emit`', '`plan_tool.py emit --digst` makes `emit`')
        self.assertDetected(found, 'flags', '--digst')

    def test_flag_in_the_cli_table(self):
        found = self.damaged('docs/user-guide.md', '| `--inherit-mcp` |', '| `--inherit-mcps` |')
        self.assertDetected(found, 'flags', '--inherit-mcps')

    # effort stated in other forms
    def test_effort_in_the_at_and_with_forms(self):
        for phrase in ('runs at low effort', 'runs with low effort', 'runs (effort low)', 'runs at low effort per call'):
            with self.subTest(phrase=phrase):
                found = self.damaged('docs/reviewer.md', 'Reviewer (Sonnet 5.6 High)', f'Reviewer (Sonnet 5.6 High) {phrase}')
                self.assertDetected(found, 'models', 'docs/reviewer.md', 'effort low')

    def test_effort_tied_to_an_agent_without_a_model(self):
        found = self.damaged('docs/documentarian.md', 'This is not an authority', 'The agent runs at low effort. This is not an authority')
        self.assertDetected(found, 'models', 'docs/documentarian.md', 'effort low')
        found = self.damaged('docs/documentarian.md', 'This is not an authority', 'Documentarian works with medium effort. This is not an authority')
        self.assertDetected(found, 'models', 'Documentarian', 'effort medium')

    def test_effort_tied_to_a_model_alone(self):
        found = self.damaged('docs/operator-setup.md', 'Claude Sonnet 5.6 is not listed', 'Claude Sonnet 5.6 at low effort is not listed')
        self.assertDetected(found, 'models', 'claude-sonnet-5-6', 'effort low')

    def test_correct_effort_in_the_new_forms_is_accepted(self):
        found = self.damaged('docs/reviewer.md', 'Reviewer (Sonnet 5.6 High)', 'Reviewer (Sonnet 5.6 High) runs at high effort (effort high) with high effort')
        self.assertEqual(self.baseline['models'], found['models'])

    # flags: subcommands, actions and second commands
    def test_an_unknown_plan_tool_subcommand_fails(self):
        found = self.damaged('docs/build-plan.md', 'Run `plan_tool.py check`, then', 'Run `plan_tool.py chek`, then')
        self.assertDetected(found, 'flags', 'chek')
        found = self.damaged('docs/build-plan.md', '`plan_tool.py emit <plan> --out', '`plan_tool.py emitt <plan> --out')
        self.assertDetected(found, 'flags', 'emitt')

    def test_an_unknown_installer_action_fails(self):
        found = self.damaged('docs/user-guide.md', 'install.py" check --target "$HARNESS"', 'install.py" chek --target "$HARNESS"')
        self.assertDetected(found, 'flags', 'chek')

    def test_a_flag_after_a_second_script_on_the_line(self):
        for joiner in (' && ', ' ; ', ' | '):
            with self.subTest(joiner=joiner):
                found = self.damaged('docs/capability-validation.md', 'python3 -B "$INSTALLER" check --target "$HARNESS"',
                                     f'python3 -B "$INSTALLER" check --target "$HARNESS"{joiner}python3 -B "$INSTALLER" check --bogus-flag')
                self.assertDetected(found, 'flags', '--bogus-flag')

    def test_a_flag_after_a_non_script_command_is_not_charged_to_the_script(self):
        found = self.damaged('docs/capability-validation.md', 'python3 -B "$INSTALLER" check --target "$HARNESS"',
                             'python3 -B "$INSTALLER" check --target "$HARNESS" && grep --bogus-flag x')
        self.assertEqual(self.baseline['flags'], found['flags'])

    # stale models, and the exemptions
    def test_stale_model_in_a_document(self):
        found = self.damaged('docs/engineer-advanced.md', 'exact requested `claude-opus-5-6`', 'exact requested `claude-opus-5-5`')
        self.assertDetected(found, 'stale', 'docs/engineer-advanced.md', 'claude-opus-5-5')

    def test_stale_model_names_in_prose(self):
        found = self.damaged('docs/reviewer.md', 'Reviewer-Advanced (Opus 5.6 High)', 'Reviewer-Advanced (Opus 5.5 High)')
        self.assertDetected(found, 'stale', 'docs/reviewer.md', 'Opus 5.5')
        found = self.damaged('docs/engineering.md', 'Engineer is a Sonnet 5.6 High', 'Engineer is a Sonnet 5.5 High')
        self.assertDetected(found, 'stale', 'docs/engineering.md', 'Sonnet 5.5')

    def mutated(self, rel, change):
        """Apply change(text) -> text to one document of a copy and check it; the line count must not move."""
        files = dict(self.files)
        files[rel] = change(files[rel])
        self.assertEqual(len(files[rel].splitlines()), len(self.files[rel].splitlines()))
        return self.check_copy(files)

    def test_historical_records_may_name_stale_models(self):
        files = dict(self.files)
        spec = next(rel for rel in files if rel.startswith('docs/specifications/'))
        files[spec] += '\nOpus 5.5 and claude-sonnet-5-5 were requested then.\n'
        old = next(l for l in files['CHANGELOG.md'].splitlines() if l.startswith('## ') and l[3:] != I.VERSION)
        files['CHANGELOG.md'] = files['CHANGELOG.md'].replace(old, old + '\n\nSonnet 5.5 was requested in this release.', 1)
        files['docs/limitations.md'] += '\n## Validation result 2026-01-01\n\nOpus 5.5 passed.\n\n## Next section\n'
        files['docs/maintenance.md'] += '\n## Earlier trial\n' + HISTORICAL + '\n\nSonnet 5.5 passed.\n\n## Next section\n'
        self.assertEqual(self.baseline, self.check_copy(files))
        files['docs/limitations.md'] += '\nOpus 5.5 again, now in a current section.\n'
        self.assertTrue(set(self.check_copy(files)['stale']) - set(self.baseline['stale']))

    def test_a_date_in_a_page_title_does_not_hide_the_page(self):
        found = self.mutated('docs/reviewer.md', lambda t: re.sub(r'^(# .*)$', r'\1 2026-01-01', t, count=1, flags=re.M)
                             .replace('Reviewer-Advanced (Opus 5.6 High)', 'Reviewer-Advanced (Opus 5.5 High)'))
        self.assertDetected(found, 'stale', 'docs/reviewer.md', 'Opus 5.5')
        self.assertDetected(found, 'models', 'docs/reviewer.md')

    def test_a_dated_section_that_is_not_a_result_is_checked(self):
        found = self.mutated('docs/reviewer.md', lambda t: t.replace('## Architecture and invocation', '## Architecture notes of 2026-01-01', 1)
                             .replace('Reviewer-Advanced (Opus 5.6 High)', 'Reviewer-Advanced (Opus 5.5 High)'))
        self.assertDetected(found, 'stale', 'docs/reviewer.md', 'Opus 5.5')

    def test_a_dated_result_does_not_excuse_a_wrong_fact(self):
        text = '\n## Validation result 2026-01-01\n\nThe suite installs eleven definitions in seven groups.\n'
        files = dict(self.files)
        files['docs/limitations.md'] += text
        found = self.check_copy(files)
        self.assertTrue(set(found['groups']) - set(self.baseline['groups']))

    def test_stale_models_in_other_spellings(self):
        for spelling in ('Sonnet-5.5', 'Opus5.5', 'opus 5.5', 'Opus_5_5', 'claude-opus-5.5', 'claude_sonnet_5_5'):
            with self.subTest(spelling=spelling):
                found = self.damaged('docs/engineering.md', 'Engineer is a Sonnet 5.6 High', f'Engineer is a {spelling} High')
                self.assertDetected(found, 'stale', 'docs/engineering.md', spelling)

    def test_similar_text_is_not_a_stale_model(self):
        found = self.damaged('docs/engineering.md', 'Engineer is a Sonnet 5.6 High', 'Engineer is a Sonnet 5.6 High (build 5.50, bonus 5.5)')
        self.assertEqual(self.baseline['stale'], found['stale'])

    # which directories are pruned
    def test_pruning_applies_only_to_the_named_top_level_paths(self):
        for nested in ('docs/guides/tests/x.md', 'references/specifications/x.md', 'docs/artifacts/x.md',
                       'templates/scratchpad/x.md', 'docs/.git/x.md'):
            with self.subTest(nested=nested):
                files = dict(self.files)
                files[nested] = '# Page\n\nSonnet 5.5 is requested.\n'
                found = self.check_copy(files)
                self.assertTrue(set(found['stale']) - set(self.baseline['stale']), nested)

    def test_the_named_top_level_paths_are_pruned(self):
        for top in ('docs/specifications/x.md', 'tests/x.md', 'scratchpad/x.md', 'skills/taskmaster/docs/x.md',
                    'skills/taskmaster/artifacts/x.md', 'skills/taskmaster/tests/x.py'):
            with self.subTest(top=top):
                files = dict(self.files)
                files[top] = 'Sonnet 5.5 is requested.\n'
                self.assertEqual(self.baseline, self.check_copy(files), top)

    def test_the_taskmaster_submodule_is_not_scanned_for_facts_either(self):
        files = dict(self.files)
        files['skills/taskmaster/docs/x.md'] = 'It installs eleven definitions in seven groups and Task-Clerk is a leaf that spawns Engineer.\n'
        self.assertEqual(self.baseline, self.check_copy(files))

    def test_the_real_scan_skips_the_submodule(self):
        seen = []
        original = Path.read_text
        with patch.object(Path, 'read_text', lambda self_, *a, **k: seen.append(self_) or original(self_, *a, **k)):
            check_stale_models(BASE, I.VERSION)
        self.assertTrue(seen)
        self.assertEqual([], [p for p in seen if 'skills/taskmaster' in p.as_posix()])

    # facts that cannot be built
    def test_a_removed_group_member_is_an_assertion_not_a_crash(self):
        roles = {g: set(v) for g, v in I.ROLE_FILES.items()}
        roles['engineer'] = {f for f in roles['engineer'] if not f.endswith('engineer-advanced.md')}
        with patch.object(I, 'ROLE_FILES', roles):
            broken = Facts()
        self.assertTrue(broken.problems)
        self.assertTrue(any('engineer' in p for p in broken.problems), broken.problems)

    def test_a_renamed_role_file_is_an_assertion_not_a_crash(self):
        roles = {g: set(v) for g, v in I.ROLE_FILES.items()}
        roles['reviewer'] = {f.replace('reviewer-advanced', 'reviewer-senior') for f in roles['reviewer']}
        with patch.object(I, 'ROLE_FILES', roles):
            broken = Facts()
        self.assertTrue(any('reviewer-senior' in p for p in broken.problems), broken.problems)

    def test_missing_edges_or_native_entries_are_assertions_not_crashes(self):
        edges = {k: v for k, v in G.EDGES.items() if k != 'build-plan'}
        with patch.object(G, 'EDGES', edges):
            self.assertTrue(any('build-plan' in p for p in Facts().problems))
        native = {k: v for k, v in I.NATIVE.items() if k != 'documentarian'}
        with patch.object(I, 'NATIVE', native):
            self.assertTrue(any('documentarian' in p for p in Facts().problems))
        deps = {k: v for k, v in I.DEPENDENCIES.items() if k != 'tasks'}
        with patch.object(I, 'DEPENDENCIES', deps):
            self.assertTrue(any('tasks' in p for p in Facts().problems))

    def test_intact_code_gives_consistent_facts(self):
        self.assertEqual([], self.facts.problems)

    def test_the_docstring_states_which_claims_are_form_limited(self):
        doc = sys.modules[__name__].__doc__
        for topic in ('models', 'spawn', 'counts', 'versions'):
            self.assertTrue(re.search(r'only in these forms.*?' + topic, doc, re.S), topic)

    # vacuous passes
    def test_a_missing_spawn_table_is_a_problem(self):
        found = self.damaged('docs/specialist-routing.md', '| Spawner (rows)', '| Origin (rows)')
        self.assertDetected(found, 'spawn', 'expected one table')

    def test_a_missing_readme_table_is_a_problem(self):
        found = self.damaged('README.md', '| Selectable group |', '| Group chosen |')
        self.assertDetected(found, 'models', 'expected one table')

    def test_a_table_without_its_note_is_a_problem(self):
        files = dict(self.files)
        lines = files['docs/specialist-routing.md'].splitlines(keepends=True)
        marked = next(i for i, line in enumerate(lines) if MARKER in line)
        lines[marked] = '\n'
        files['docs/specialist-routing.md'] = ''.join(lines)
        found = self.check_copy(files)
        self.assertTrue(any('note above it' in p for p in found['spawn']), found['spawn'])

    def test_a_line_that_only_names_the_test_is_not_the_note(self):
        note = '<!-- A test reads this table: tests/test_documentation_sync.py -->'
        for impostor in ('See tests/test_documentation_sync.py for this table.', '`<!-- tests/test_documentation_sync.py -->`',
                         '<!-- tests/test_documentation_sync.py --> trailing prose', '<!-- unrelated -->'):
            with self.subTest(impostor=impostor):
                found = self.damaged('docs/specialist-routing.md', note, impostor)
                self.assertDetected(found, 'spawn', 'note above it')

    def test_an_empty_tree_fails_every_class(self):
        with tempfile.TemporaryDirectory() as tmp:
            found = run_all(Path(tmp), self.facts)
        for key in ('version', 'models', 'groups', 'spawn', 'paths', 'flags'):
            self.assertTrue(found[key], key)

    def test_the_marker_comment_is_a_comment(self):
        for rel in ('README.md', 'docs/specialist-routing.md', 'docs/user-guide.md', 'docs/extensions.md'):
            self.assertTrue(any(NOTE.fullmatch(l) for l in self.files[rel].splitlines()), rel)


if __name__ == '__main__':
    unittest.main()
