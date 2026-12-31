#!/usr/bin/env python3
"""Validate a TokenMiser plan, fingerprint it, and write ticket documents from it.

Standard library only. The tool reads one plan file (and optionally one map file), writes only below
the directory given to `emit` (and, for `init`, below `.tokenmiser/` in the current directory), runs no
other program and contacts nothing. Plan text is untrusted data: it is never evaluated and never reaches a shell.

  check  PLAN                      list every problem in the plan
  digest PLAN                      print a SHA-256 of the plan body and every front-matter field but `status`
  emit   PLAN --out DIR [--map F] [--digest HEX]
                                   write one ticket document per epic and task, plus a manifest; with --digest,
                                   refuse and write nothing unless the plan's digest is HEX
  init                             run from the checkout root: create `.tokenmiser/` (plans, import, handoff, all
                                   mode 0700) and its decision log (created with mode 0600; an existing one is left
                                   as it is), then print each directory `taskmaster` would refuse (JSON-quoted,
                                   sorted, one per line). Where `taskmaster` cannot work at all (the `.git` entry is a
                                   symbolic link, or the common git directory is not named `.git`, as in a submodule),
                                   it also writes one `warning:` line to stderr

Exit status: 0 success, 1 the plan has findings (`init`: directories are listed or a warning is given), 2 invalid or
unsafe input.
"""
import argparse
import dataclasses
import hashlib
import json
import os
import re
import stat
import sys
import unicodedata

# ---- limits -------------------------------------------------------------------------------------

MAX_PLAN_BYTES = 4 * 1024 * 1024
MAX_MAP_BYTES = 1024 * 1024
MAX_LINES = 100_000           # per file read; a file of newlines would otherwise allocate per line
MAX_TICKETS = 1000            # epics and tasks together
MAX_FINDINGS_SHOWN = 100
TITLE_MAX_CHARS = 200         # ticket title limit
FIELD_MAX_BYTES = 262144      # ticket text field limit
ACCEPTANCE_MAX_BYTES = 65000  # acceptance criteria limit
BATCH_MAX_ENTRIES = 100       # entries per create-many batch
BATCH_MAX_STEPS = 100         # creations plus parent and dependency links per batch
BATCH_MAX_FRONT_MATTER = 1000  # front-matter collection entries per manifest
BATCH_MAX_BYTES = 10 * 1024 * 1024  # manifest plus included documents

# ---- plan grammar -------------------------------------------------------------------------------

TASK_SECTIONS = ('Context', 'Goal', 'Constraints', 'Decisions', 'Risks',
                 'Acceptance Criteria', 'Open Questions', 'First Steps')
PLAN_SECTIONS = TASK_SECTIONS + ('Validation', 'Stages')
KINDS = ('implement', 'test', 'docs', 'investigate', 'decision')
STATUSES = ('draft', 'reviewed', 'approved')
BACKENDS = ('taskmaster', 'linear')
FRONT_KEYS = ('slug', 'status', 'backend', 'project', 'team', 'decisions')
DEFAULT_PRIORITY = 'P2'

KEY_RE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}')
SLUG_RE = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')
PROJECT_RE = KEY_RE
DECISION_RE = re.compile(r'D-[0-9]{3,6}')
PRIORITY_RE = re.compile(r'P[0-4]')
STAGE_RE = re.compile(r'[1-9][0-9]{0,3}')
TICKET_ID_RE = re.compile(r'(?:([a-z0-9][a-z0-9_-]{0,63}):)?([A-Za-z0-9][A-Za-z0-9._-]{0,127})')
FRONT_LINE_RE = re.compile(r'([a-z]+):(.*)')
HEADING_RE = re.compile(r'(#{1,6})[ \t]+(\S.*)')
EPIC_RE = re.compile(r'Epic (\S+?): (\S.*)')
TASK_RE = re.compile(r'Task (\S+?): (\S.*)')
FENCE_OPEN_RE = re.compile(r' {0,3}(`{3,}|~{3,})(.*)')
FENCE_CLOSE_RE = re.compile(r' {0,3}(`{3,}|~{3,})[ \t]*')
CHECKBOX_RE = re.compile(r'\s*[-*+] \[[ xX]\](?:\s|$)')
DOCS_BOX_RE = re.compile(r'\s*[-*+] \[[ xX]\] Docs:')
BLOCKING_RE = re.compile(r'\[blocking\]', re.IGNORECASE)
_NONCHARACTERS = ''.join(chr(plane * 0x10000 + low) for plane in range(17) for low in (0xfffe, 0xffff))
UNSAFE_CHARS_RE = re.compile(
    '[\x00-\x08\x0b-\x1f\x7f-\x9f'      # controls (tab and LF are allowed); CR is \x0d, inside \x0b-\x1f
    '\u202a-\u202e\u2066-\u2069'          # bidirectional overrides and isolates
    '\ufdd0-\ufdef' + re.escape(_NONCHARACTERS) + ']')
_JOINERS = '\u200c\u200d'


class UnsafeInput(Exception):
    """The input cannot be read or written safely (exit 2)."""


# ---- safe file access ---------------------------------------------------------------------------

_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def _components(path):
    if not isinstance(path, str) or not path or '\x00' in path:
        raise UnsafeInput('invalid path')
    if '..' in path.split('/'):
        raise UnsafeInput('a path may not contain ..')
    return [part for part in os.path.abspath(path).split('/') if part]


def _open_dir(path, create=False, missing_ok=False):
    """Open a directory by walking every component without following a symlink.

    A missing component is an error, unless `create` makes it (mode 0700) or `missing_ok` returns None.
    """
    fd = os.open('/', _DIR_FLAGS)
    try:
        for name in _components(path):
            try:
                child = os.open(name, _DIR_FLAGS, dir_fd=fd)
            except FileNotFoundError:
                if create:
                    os.mkdir(name, 0o700, dir_fd=fd)
                    child = os.open(name, _DIR_FLAGS, dir_fd=fd)
                    os.fchmod(child, 0o700)
                elif missing_ok:
                    os.close(fd)
                    return None
                else:
                    raise UnsafeInput('directory does not exist: %s' % path) from None
            except OSError as exc:
                raise UnsafeInput('not a plain directory (symlink or other file in the path): %s: %s' % (name, exc.strerror)) from None
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _signature(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink)


def read_bounded(path, limit):
    """Read one regular, unlinked-elsewhere file of at most `limit` bytes; never follow a symlink."""
    if not isinstance(path, str) or not path or '\x00' in path:
        raise UnsafeInput('invalid path')
    parent, name = os.path.split(os.path.abspath(path))
    if not name or '..' in path.split('/'):
        raise UnsafeInput('invalid path')
    dirfd = _open_dir(parent)
    try:
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=dirfd)
        except OSError as exc:
            raise UnsafeInput('cannot open %s: %s' % (path, exc.strerror)) from None
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                raise UnsafeInput('not a regular, singly linked file: %s' % path)
            if before.st_size > limit:
                raise UnsafeInput('file is larger than %d bytes: %s' % (limit, path))
            stream = os.fdopen(fd, 'rb')
        except BaseException:
            os.close(fd)
            raise
        with stream:
            raw = stream.read(limit + 1)
            if len(raw) > limit or _signature(os.fstat(stream.fileno())) != _signature(before):
                raise UnsafeInput('file changed or grew while it was read: %s' % path)
        return raw
    finally:
        os.close(dirfd)


_PICTOGRAPHIC = ((0x00a9, 0x00a9), (0x00ae, 0x00ae), (0x203c, 0x203c), (0x2049, 0x2049), (0x2122, 0x2122), (0x2139, 0x2139),
                 (0x2190, 0x21ff), (0x2300, 0x23ff), (0x24c2, 0x24c2), (0x25a0, 0x25ff), (0x2600, 0x27bf), (0x2900, 0x297f),
                 (0x2b00, 0x2bff), (0x3030, 0x3030), (0x303d, 0x303d), (0x3297, 0x3297), (0x3299, 0x3299), (0x1f000, 0x1faff))
_HIDDEN_FILLERS = frozenset('\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0')
ZWJ = '\u200d'
VS16 = '\ufe0f'
KEYCAP = '\u20e3'


def _pictographic(char):
    code = ord(char)
    return any(low <= code <= high for low, high in _PICTOGRAPHIC)


# Default-ignorable blocks, refused in full whether or not a code point in them is assigned yet (a reserved one can be
# given an invisible meaning later): Mongolian free variation selectors, the invisible format controls U+2060..U+206F
# with the reserved U+2065, variation selectors, the unassigned part of Specials, the Khitan filler, the shorthand
# format controls, the musical beam and phrase controls, and the whole Tags block with the unassigned range after the
# variation selectors supplement.
_DEFAULT_IGNORABLE = ((0x180b, 0x180f), (0x2060, 0x206f), (0xfe00, 0xfe0f), (0xfff0, 0xfff8), (0x16fe4, 0x16fe4),
                      (0x1bca0, 0x1bca3), (0x1d173, 0x1d17a), (0xe0000, 0xe0fff))


def _always_hidden(char):
    """Characters that render as nothing, or that move or split text, and so can carry text a reader does not see.

    Refused: format (Cf), line and paragraph separators, every default-ignorable block above, the fillers, unassigned
    (Cn) and private-use (Co) code points. The consequence is that text using characters newer than this interpreter's
    Unicode table (unicodedata.unidata_version) is refused: to this table they are unassigned. Upgrade Python, or write
    the text with older characters. Emoji are judged by the context rules below, so a new emoji needs a new table too.
    """
    code = ord(char)
    if char in (ZWJ, VS16):
        return False   # judged in context
    return (unicodedata.category(char) in ('Cf', 'Zl', 'Zp', 'Cn', 'Co') or char in _HIDDEN_FILLERS
            or any(low <= code <= high for low, high in _DEFAULT_IGNORABLE))


def _hidden_in_context(text, index):
    """A zero-width joiner or an emoji presentation selector is legitimate only inside an emoji sequence."""
    before = text[index - 1] if index else ''
    after = text[index + 1] if index + 1 < len(text) else ''
    if text[index] == VS16:
        return not (before and (_pictographic(before) or (before in '#*0123456789' and after == KEYCAP)))
    if before == VS16 and index >= 2:
        before = text[index - 2]          # an emoji, its presentation selector, then the joiner
    return not (before and after and _pictographic(before) and _pictographic(after))


def find_hidden(text):
    """Index of the first invisible or format character in `text`, or None. Plain text is never touched."""
    if text.isascii():
        return None
    bad = {c for c in set(text) if c > '\x7f' and _always_hidden(c)}
    # One pass for the first of them: a scan per distinct character would be quadratic, and now that every unassigned and
    # private-use code point is hidden a hostile file can hold over a hundred thousand distinct ones.
    first = next((i for i, c in enumerate(text) if c in bad), None) if bad else None
    for char in (ZWJ, VS16):
        index = text.find(char)
        while index != -1:
            if _hidden_in_context(text, index):
                first = index if first is None else min(first, index)
                break
            index = text.find(char, index + 1)
    return first


def decode_plan_text(raw):
    """Strict UTF-8; refuse anything that is unsafe to carry into tickets or a terminal."""
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        raise UnsafeInput('input is not valid UTF-8') from None
    if text.count('\n') + (1 if text and not text.endswith('\n') else 0) > MAX_LINES:
        raise UnsafeInput('input has more than %d lines' % MAX_LINES)
    match = UNSAFE_CHARS_RE.search(text)
    index = match.start() if match else find_hidden(text)
    if index is not None:
        line = text.count('\n', 0, index) + 1
        raise UnsafeInput('line %d holds a control, CR, bidirectional-override, invisible, format, unassigned, private-use or '
                          'non-character code point (U+%04X); use LF line endings and visible text. A character newer than the '
                          'Unicode table of this Python (Unicode %s) counts as unassigned and is refused too'
                          % (line, ord(text[index]), unicodedata.unidata_version))
    return text


# ---- parsing ------------------------------------------------------------------------------------

@dataclasses.dataclass
class Block:
    """A heading and the lines below it, each as (line number, text, inside a code fence)."""
    name: str
    line: int
    lines: list = dataclasses.field(default_factory=list)
    sections: list = dataclasses.field(default_factory=list)   # a task's level-4 Blocks
    task: object = None                                         # the Task a level-3 Block describes


@dataclasses.dataclass
class Epic:
    key: str
    name: str
    line: int
    index: int
    stage: int = 0
    goal: str = ''
    acceptance: str = ''


@dataclasses.dataclass
class Task:
    key: str
    title: str
    line: int
    index: int
    epic: str
    stage: int = 0
    deps: tuple = ()
    area: str = ''
    kind: str = ''
    priority: str = DEFAULT_PRIORITY
    sections: dict = dataclasses.field(default_factory=dict)   # name -> (line, text, Block)
    blocking_line: object = None                                # first [blocking] question line, if any


@dataclasses.dataclass
class Plan:
    fields: dict
    body: str
    sections: dict          # plan-level section name -> text
    blocks: dict            # plan-level section name -> Block
    epics: list
    tasks: list


def show(value, limit=60):
    """Quote user text for a message: ASCII only, bounded."""
    return json.dumps(value[:limit] + ('...' if len(value) > limit else ''))


def trim_blank_edges(lines):
    start, end = 0, len(lines)
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    return lines[start:end]


def block_text(block):
    return '\n'.join(trim_blank_edges([text for _, text, _ in block.lines]))


def classify_lines(lines, first_number):
    """Per line: (inside a code fence, heading or None). Returns also an unclosed fence's line."""
    info = []
    fence = None
    for offset, line in enumerate(lines):
        if fence is not None:
            info.append((True, None))
            close = FENCE_CLOSE_RE.fullmatch(line)
            if close and close.group(1)[0] == fence[0] and len(close.group(1)) >= fence[1]:
                fence = None
            continue
        opening = FENCE_OPEN_RE.fullmatch(line)
        if opening and not (opening.group(1)[0] == '`' and '`' in opening.group(2)):
            fence = (opening.group(1)[0], len(opening.group(1)), first_number + offset)
            info.append((True, None))
            continue
        heading = HEADING_RE.fullmatch(line.rstrip(' \t'))
        info.append((False, (len(heading.group(1)), heading.group(2)) if heading else None))
    return info, (fence[2] if fence else None)


def _shows(char):
    """Whether a title character puts anything on the screen."""
    return not (char.isspace() or char in _JOINERS or char == VS16 or unicodedata.category(char) == 'Zs' or _always_hidden(char))


def title_problem(title):
    if not any(_shows(c) for c in title):
        return 'is blank'
    if len(title) > TITLE_MAX_CHARS:
        return 'is longer than %d characters' % TITLE_MAX_CHARS
    for char in title:
        if unicodedata.category(char) in ('Cc', 'Cs') or (char not in _JOINERS and _always_hidden(char)):
            return 'holds an invisible or control character (U+%04X)' % ord(char)
    return None


def parse_front(lines, findings):
    """Strict front matter: `key: value` lines, known keys once. Returns (fields, index of closing line)."""
    if not lines or lines[0] != '---':
        findings.append((1, 'the plan must start with a front-matter line `---`'))
        return None, 0
    end = next((i for i in range(1, len(lines)) if lines[i] == '---'), None)
    if end is None:
        findings.append((1, 'the front matter has no closing `---` line'))
        return None, 0
    raw = {}
    for number, line in enumerate(lines[1:end], 2):
        if not line.strip():
            continue
        match = FRONT_LINE_RE.fullmatch(line)
        if not match or match.group(1) not in FRONT_KEYS:
            findings.append((number, 'unknown or malformed front-matter line %s; allowed keys: %s' % (show(line), ', '.join(FRONT_KEYS))))
            continue
        if match.group(1) in raw:
            findings.append((number, 'duplicate front-matter key `%s`' % match.group(1)))
            continue
        raw[match.group(1)] = (number, match.group(2).strip())
    fields = {'slug': '', 'status': '', 'backend': '', 'project': '', 'team': '', 'decisions': []}
    for key, (number, value) in raw.items():
        if key == 'decisions':
            if not (value.startswith('[') and value.endswith(']')):
                findings.append((number, '`decisions` must be a list such as [D-001, D-002], or []'))
                continue
            items = [item.strip() for item in value[1:-1].split(',')] if value[1:-1].strip() else []
            if any(not DECISION_RE.fullmatch(item) for item in items) or len(set(items)) != len(items):
                findings.append((number, '`decisions` holds an invalid or repeated ID; each must look like D-001'))
                continue
            fields['decisions'] = items
        else:
            if value[:1] in ('"', "'", '[', '{', '|', '>', '&', '*', '!', '%', '@', '`') or any(ord(c) < 32 for c in value):
                findings.append((number, '`%s` must be plain text without quotes or YAML syntax' % key))
                continue
            fields[key] = value
    for key in ('slug', 'status', 'backend'):
        if key not in raw:
            findings.append((1, 'front matter is missing `%s`' % key))
    if fields['slug'] and not SLUG_RE.fullmatch(fields['slug']):
        findings.append((raw['slug'][0], '`slug` must match [a-z0-9][a-z0-9-]{0,63}'))
    if fields['status'] and fields['status'] not in STATUSES:
        findings.append((raw['status'][0], '`status` must be one of: %s' % ', '.join(STATUSES)))
    if fields['backend'] and fields['backend'] not in BACKENDS:
        findings.append((raw['backend'][0], '`backend` must be one of: %s' % ', '.join(BACKENDS)))
    project = fields['project']
    if project:
        number = raw['project'][0]
        if fields['backend'] == 'taskmaster' and not PROJECT_RE.fullmatch(project):
            findings.append((number, '`project` must be a Taskmaster project key: [a-z0-9][a-z0-9_-]{0,63}'))
        elif len(project) > 200:
            findings.append((number, '`project` is longer than 200 characters'))
    if len(fields['team']) > 200:
        findings.append((raw['team'][0], '`team` is longer than 200 characters'))
    return fields, end


def parse_header_fields(block, labels, findings, multiline):
    """Split `Label: value` lines at column 0. Returns {label: (line, text)}."""
    found = {}
    current = None
    for number, text, fenced in block.lines:
        match = None if fenced else re.fullmatch(r'(%s):(.*)' % '|'.join(re.escape(l) for l in labels), text)
        if match:
            label = match.group(1)
            if label in found:
                findings.append((number, '%s: `%s:` appears more than once' % (block.name, label)))
                current = None
                continue
            first = match.group(2)
            found[label] = [number, [first[1:] if first.startswith(' ') else first]]
            current = label
        elif current is not None and multiline:
            found[current][1].append(text)
        elif text.strip():
            findings.append((number, '%s: unexpected text %s before or between the header fields (%s)'
                             % (block.name, show(text), ', '.join(labels))))
    return {label: (number, '\n'.join(trim_blank_edges(lines)) if multiline else lines[0].strip())
            for label, (number, lines) in found.items()}


def parse_plan(text):
    """Parse the plan. Returns (Plan or None, findings). Never raises on content problems."""
    findings = []
    all_lines = text.split('\n')
    fields, end = parse_front(all_lines, findings)
    if fields is None:
        return None, findings
    body_lines = all_lines[end + 1:]
    first_number = end + 2
    info, unclosed = classify_lines(body_lines, first_number)
    if unclosed is not None:
        findings.append((unclosed, 'a code fence is opened here and never closed'))

    preamble = Block('text before the first section', first_number)
    plan_blocks = []     # plan-level section Blocks, in file order
    epic_parts = []      # (Epic, header Block, [task Blocks])
    current = preamble   # receives ordinary lines
    section = None       # the open task section, if any
    for offset, line in enumerate(body_lines):
        number = first_number + offset
        fenced, heading = info[offset]
        if heading is None:
            (section if section is not None else current).lines.append((number, line, fenced))
            continue
        level, name = heading
        epic_open = bool(epic_parts)
        task_open = current.task is not None
        if level == 2:
            section = None
            match = EPIC_RE.fullmatch(name)
            if match:
                epic = Epic(match.group(1), match.group(2).strip(), number, len(epic_parts))
                epic_parts.append((epic, Block(name, number), []))
                current = epic_parts[-1][1]
            elif name in PLAN_SECTIONS and not epic_open:
                plan_blocks.append(Block(name, number))
                current = plan_blocks[-1]
            else:
                findings.append((number, ('plan section `## %s` comes after an epic; plan sections come first' % name)
                                 if name in PLAN_SECTIONS else
                                 ('unexpected level-2 heading %s; use a plan section or `## Epic <key>: <name>`' % show(name))))
                current = Block(name, number)   # collects and discards its lines
        elif level == 3 and epic_open:
            section = None
            match = TASK_RE.fullmatch(name)
            if match:
                task_block = Block(name, number, task=Task(match.group(1), match.group(2).strip(), number, 0, epic_parts[-1][0].key))
                epic_parts[-1][2].append(task_block)
                current = task_block
            else:
                findings.append((number, 'unexpected level-3 heading %s inside an epic; use `### Task <key>: <title>`' % show(name)))
                current = Block(name, number)
        elif level == 3 and TASK_RE.fullmatch(name):
            findings.append((number, 'task %s is outside any epic' % show(name)))
            current = Block(name, number)
        elif level == 4 and task_open:
            if name in TASK_SECTIONS:
                section = Block(name, number)
                current.sections.append(section)
            else:
                findings.append((number, 'task %s: unexpected level-4 heading %s; the sections are: %s'
                                 % (show(current.task.key), show(name), ', '.join(TASK_SECTIONS))))
                section = Block(name, number)   # collects and discards its lines
        elif level == 4 and epic_open:
            findings.append((number, 'unexpected level-4 heading %s outside a task' % show(name)))
        elif level == 1:
            findings.append((number, 'level-1 heading %s is not allowed; fence shell comments in a code block' % show(name)))
        else:
            # a sub-heading inside a plan section or a task section: ordinary content
            (section if section is not None else current).lines.append((number, line, fenced))

    for number, line_text, _ in preamble.lines:
        if line_text.strip():
            findings.append((number, 'text before the first section: start with `## Context`'))
            break

    # plan-level sections
    blocks, sections = {}, {}
    for block in plan_blocks:
        if block.name in blocks:
            findings.append((block.line, 'plan section `%s` appears more than once' % block.name))
            continue
        blocks[block.name] = block
        sections[block.name] = block_text(block)
        if not sections[block.name].strip():
            findings.append((block.line, 'plan section `## %s` is empty; write "none" and why' % block.name))
    for name in PLAN_SECTIONS:
        if name not in blocks:
            findings.append((1, 'plan section `## %s` is missing' % name))
    order = [b.name for b in plan_blocks]
    if len(set(order)) == len(order) and order != [n for n in PLAN_SECTIONS if n in order]:
        findings.append((plan_blocks[0].line, 'plan sections are out of order; expected: %s' % ', '.join(PLAN_SECTIONS)))

    # epics and tasks
    epics, tasks = [], []
    for epic, header, task_blocks in epic_parts:
        epics.append(epic)
        read_epic(epic, header, findings)
        for task_block in task_blocks:
            task = task_block.task
            task.index = len(tasks)
            task.stage = epic.stage
            tasks.append(task)
            read_task(task, task_block, findings)

    seen = {}
    for item in [*epics, *tasks]:
        kind = 'epic' if isinstance(item, Epic) else 'task'
        if not KEY_RE.fullmatch(item.key):
            findings.append((item.line, '%s key %s must match [a-z0-9][a-z0-9_-]{0,63}' % (kind, show(item.key))))
        elif item.key in seen:
            findings.append((item.line, 'duplicate key %s (first used on line %d)' % (show(item.key), seen[item.key])))
        else:
            seen[item.key] = item.line
        problem = title_problem(item.name if kind == 'epic' else item.title)
        if problem:
            findings.append((item.line, '%s %s title %s' % (kind, show(item.key), problem)))
    if len(epics) + len(tasks) > MAX_TICKETS:
        findings.append((1, 'the plan has %d epics and tasks; the limit is %d' % (len(epics) + len(tasks), MAX_TICKETS)))
    if not epics:
        findings.append((1, 'the plan has no epic'))
    return Plan(fields, '\n'.join(body_lines), sections, blocks, epics, tasks), findings


def read_epic(epic, header, findings):
    label = 'epic %s' % show(epic.key)
    found = parse_header_fields(header, ('Stage', 'Goal', 'Acceptance'), findings, multiline=True)
    if 'Stage' in found and STAGE_RE.fullmatch(found['Stage'][1]):
        epic.stage = int(found['Stage'][1])
    else:
        findings.append((found['Stage'][0] if 'Stage' in found else epic.line, '%s: `Stage:` must be a positive integer' % label))
    if 'Goal' in found and found['Goal'][1].strip():
        epic.goal = found['Goal'][1]
    else:
        findings.append((epic.line, '%s: `Goal:` is missing or empty' % label))
    if 'Acceptance' in found and any(CHECKBOX_RE.match(l) for l in found['Acceptance'][1].split('\n')):
        epic.acceptance = found['Acceptance'][1]
    else:
        findings.append((found['Acceptance'][0] if 'Acceptance' in found else epic.line,
                         '%s: `Acceptance:` needs at least one checkbox item' % label))
    for name, text, limit in (('Goal', epic.goal, FIELD_MAX_BYTES), ('Acceptance', epic.acceptance, ACCEPTANCE_MAX_BYTES)):
        if len(text.encode('utf-8')) > limit:
            findings.append((epic.line, '%s: `%s:` is larger than %d bytes' % (label, name, limit)))


def read_task(task, block, findings):
    label = 'task %s' % show(task.key)
    found = parse_header_fields(block, ('Depends on', 'Area', 'Kind', 'Priority'), findings, multiline=False)
    for required in ('Depends on', 'Area', 'Kind'):
        if required not in found:
            findings.append((task.line, '%s: `%s:` is missing' % (label, required)))
    if 'Area' in found:
        if KEY_RE.fullmatch(found['Area'][1]):
            task.area = found['Area'][1]
        else:
            findings.append((found['Area'][0], '%s: area %s must match [a-z0-9][a-z0-9_-]{0,63}' % (label, show(found['Area'][1]))))
    if 'Kind' in found:
        if found['Kind'][1] in KINDS:
            task.kind = found['Kind'][1]
        else:
            findings.append((found['Kind'][0], '%s: kind %s must be one of: %s' % (label, show(found['Kind'][1]), ', '.join(KINDS))))
    if 'Priority' in found:
        if PRIORITY_RE.fullmatch(found['Priority'][1]):
            task.priority = found['Priority'][1]
        else:
            findings.append((found['Priority'][0], '%s: priority %s must be P0 to P4' % (label, show(found['Priority'][1]))))
    if 'Depends on' in found:
        number, value = found['Depends on']
        if value == 'none':
            task.deps = ()
        else:
            items = [part.strip() for part in value.split(',')]
            if any(not KEY_RE.fullmatch(i) or i == 'none' for i in items):
                findings.append((number, '%s: `Depends on:` must be `none` or comma-separated task keys' % label))
            elif len(set(items)) != len(items):
                findings.append((number, '%s: `Depends on:` repeats a key' % label))
            else:
                task.deps = tuple(items)
    # the eight sections
    names = [s.name for s in block.sections]
    for name in TASK_SECTIONS:
        if name not in names:
            findings.append((task.line, '%s: section `#### %s` is missing' % (label, name)))
    for name in sorted({n for n in names if names.count(n) > 1}):
        findings.append((task.line, '%s: section `#### %s` appears more than once' % (label, name)))
    if len(set(names)) == len(names) and names != [n for n in TASK_SECTIONS if n in names]:
        findings.append((task.line, '%s: sections are out of order; expected: %s' % (label, ', '.join(TASK_SECTIONS))))
    for section in block.sections:
        if section.name in task.sections:
            continue
        content = block_text(section)
        if section.name in TASK_SECTIONS:
            if not content.strip():
                findings.append((section.line, '%s: section `%s` is empty; write "none" and why' % (label, section.name)))
            task.sections[section.name] = (section.line, content, section)
    criteria = task.sections.get('Acceptance Criteria')
    if criteria:
        boxes = [t for _, t, f in criteria[2].lines if not f and CHECKBOX_RE.match(t)]
        if len(boxes) < 2:
            findings.append((criteria[0], '%s: Acceptance Criteria needs at least two checkbox items (found %d)' % (label, len(boxes))))
        if task.kind in ('implement', 'test') and not any(DOCS_BOX_RE.match(t) for t in boxes):
            findings.append((criteria[0], '%s: an %s task needs a checkbox item starting `Docs:`' % (label, task.kind)))
    questions = task.sections.get('Open Questions')
    if questions and task.kind != 'decision':
        marks = [n for n, t, f in questions[2].lines if not f and BLOCKING_RE.search(t)]
        if marks:
            task.blocking_line = marks[0]   # resolved against the dependencies in check_graph
    # size limits of the ticket fields
    for name in TASK_SECTIONS:
        limit = ACCEPTANCE_MAX_BYTES if name == 'Acceptance Criteria' else FIELD_MAX_BYTES
        if name in task.sections and len(task.sections[name][1].encode('utf-8')) > limit:
            findings.append((task.sections[name][0], '%s: section %s is larger than %d bytes' % (label, name, limit)))
    if len(task_description(task).encode('utf-8')) > FIELD_MAX_BYTES:
        findings.append((task.line, '%s: the ticket description would exceed %d bytes' % (label, FIELD_MAX_BYTES)))


def check_graph(plan, findings):
    """Dependencies: exist, are tasks, are not later, have no cycle; blocking questions have a decision task."""
    tasks = {t.key: t for t in plan.tasks}
    epics = {e.key for e in plan.epics}
    edges = {}
    for task in plan.tasks:
        edges[task.key] = []
        for dep in task.deps:
            if dep == task.key:
                findings.append((task.line, 'task %s depends on itself' % show(task.key)))
            elif dep in epics:
                findings.append((task.line, 'task %s depends on %s, which is an epic; only tasks can be named' % (show(task.key), show(dep))))
            elif dep not in tasks:
                findings.append((task.line, 'task %s depends on %s, which is not a task in this plan' % (show(task.key), show(dep))))
            else:
                if tasks[dep].stage > task.stage:
                    findings.append((task.line, 'task %s (stage %d) depends on %s (stage %d), a later stage'
                                     % (show(task.key), task.stage, show(dep), tasks[dep].stage)))
                edges[task.key].append(dep)
    # cycle detection, iterative depth-first search; one report per back edge
    state = {}
    for root in edges:
        if root in state:
            continue
        state[root] = 1
        path, stack = [root], [iter(edges[root])]
        while stack:
            for nxt in stack[-1]:
                if state.get(nxt) == 1:
                    cycle = path[path.index(nxt):] + [nxt]
                    findings.append((tasks[nxt].line, 'dependency cycle: %s' % ' -> '.join(show(k) for k in cycle)))
                elif nxt not in state:
                    state[nxt] = 1
                    path.append(nxt)
                    stack.append(iter(edges[nxt]))
                    break
            else:
                state[path.pop()] = 2
                stack.pop()
    for task in plan.tasks:
        number = getattr(task, 'blocking_line', None)
        if number is not None and not any(d in tasks and tasks[d].kind == 'decision' for d in task.deps):
            findings.append((number, 'task %s has a [blocking] question but depends on no decision task' % show(task.key)))
    return findings


class _References(dict):
    """Stand-in references for costing a ticket on its own: every other ticket is `@key`."""
    def __missing__(self, key):
        return '@' + key


def check_batch_fit(plan, findings):
    """A ticket that cannot fit one Taskmaster batch even alone must show up here, not after earlier batches are applied."""
    head = len(render_manifest(plan, {'entry_lines': []}))
    for item in [*plan.epics, *plan.tasks]:
        kind = 'epic' if isinstance(item, Epic) else 'task'
        lines, entries, steps = manifest_entry(item, _References())
        size = head + len(render_document(plan, item)) + sum(len(line) + 1 for line in lines)
        problems = []
        if BATCH_MAX_ENTRIES < 1:
            problems.append('cannot be emitted: a batch holds no entries')
        if steps > BATCH_MAX_STEPS:
            parts = 'one creation, one parent link and %d dependency links' % len(item.deps) if isinstance(item, Task) else 'one creation'
            problems.append('needs %d steps on its own (%s) but a batch holds at most %d; give it fewer dependencies'
                            % (steps, parts, BATCH_MAX_STEPS))
        if MANIFEST_HEAD_ENTRIES + entries > BATCH_MAX_FRONT_MATTER:
            problems.append('needs %d manifest front-matter entries on its own but a batch holds at most %d'
                            % (MANIFEST_HEAD_ENTRIES + entries, BATCH_MAX_FRONT_MATTER))
        if size > BATCH_MAX_BYTES:
            problems.append('would take %d bytes on its own but a batch holds at most %d' % (size, BATCH_MAX_BYTES))
        findings.extend((item.line, '%s %s %s' % (kind, show(item.key), problem)) for problem in problems)


def analyse(text):
    """Full check. Returns (Plan or None, sorted unique findings)."""
    plan, findings = parse_plan(text)
    if plan is not None:
        check_graph(plan, findings)
        if not findings and plan.fields['backend'] == 'taskmaster':
            check_batch_fit(plan, findings)
        block = plan.blocks.get('Open Questions')
        for number, line, fenced in (block.lines if block else ()):
            if not fenced and BLOCKING_RE.search(line):
                findings.append((number, 'the plan-level Open Questions holds a [blocking] question; answer it before the plan is approved'))
    return plan, sorted(set(findings))


# ---- digest -------------------------------------------------------------------------------------

DIGEST_RE = re.compile(r'[0-9a-f]{64}')


def digest(plan):
    fields = {k: v for k, v in plan.fields.items() if k != 'status'}
    canonical = json.dumps({'fields': fields, 'body': plan.body}, sort_keys=True, ensure_ascii=False,
                           separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(b'tokenmiser-plan-digest/1\n' + canonical).hexdigest()


# ---- document rendering -------------------------------------------------------------------------

def quote(value):
    """A YAML double-quoted scalar that is also a valid JSON string."""
    out = ['"']
    for char in value:
        code = ord(char)
        if char == '"':
            out.append('\\"')
        elif char == '\\':
            out.append('\\\\')
        elif char == '\n':
            out.append('\\n')
        elif char == '\t':
            out.append('\\t')
        elif code < 0x20 or 0x7f <= code <= 0x9f or code in (0x2028, 0x2029, 0xfeff) or code > 0x10ffff:
            out.append('\\u%04x' % code)
        else:
            out.append(char)
    out.append('"')
    return ''.join(out)


def quote_list(values):
    return '[' + ', '.join(quote(v) for v in values) + ']'


def task_description(task):
    parts = ['#### %s\n%s' % (name, task.sections[name][1]) for name in TASK_SECTIONS
             if name != 'Acceptance Criteria' and name in task.sections]
    return '\n\n'.join(parts) + '\n'


def labels_for(plan, item):
    labels = ['plan-%s' % plan.fields['slug'], 'stage-%d' % item.stage]
    if isinstance(item, Task):
        labels += ['area-%s' % item.area, 'kind-%s' % item.kind]
    return labels


def spec_id(plan, item):
    return '%s/%s' % (plan.fields['slug'], item.key)


def render_document(plan, item):
    """One taskmaster.ticket.create/v1 document, as bytes."""
    linear = plan.fields['backend'] == 'linear'
    epic = isinstance(item, Epic)
    head = ['schema: %s' % quote('taskmaster.ticket.create/v1'),
            'title: %s' % quote(item.name if epic else item.title),
            'type: %s' % quote('epic' if epic else 'task'),
            'priority: %s' % quote(DEFAULT_PRIORITY if epic else item.priority),
            'labels: %s' % quote_list(labels_for(plan, item)),
            'spec_id: %s' % quote(spec_id(plan, item))]
    if epic:
        description = item.goal + '\n'
        acceptance = item.acceptance
    else:
        description = task_description(item)
        acceptance = item.sections['Acceptance Criteria'][1]
    if linear:
        # Linear has no acceptance-criteria field: it is a description section, after the identity line.
        description = 'Spec-ID: %s\n\n%s' % (spec_id(plan, item), description if epic else task_description_all(item))
        if epic:
            description += '\n#### Acceptance Criteria\n%s\n' % acceptance
    else:
        head.append('acceptance_criteria: %s' % quote(acceptance))
    return ('---\n' + '\n'.join(head) + '\n---\n' + description).encode('utf-8')


def task_description_all(task):
    return '\n\n'.join('#### %s\n%s' % (name, task.sections[name][1]) for name in TASK_SECTIONS) + '\n'


# ---- batches ------------------------------------------------------------------------------------

def read_map(path, plan):
    """`<key> <ticket-id>` lines. Returns {key: id}. Any defect is invalid input."""
    text = decode_plan_text(read_bounded(path, MAX_MAP_BYTES))
    keys = {e.key for e in plan.epics} | {t.key for t in plan.tasks}
    result, ids = {}, set()
    for number, line in enumerate(text.split('\n'), 1):
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 2 or line != ' '.join(parts):
            raise UnsafeInput('map line %d must be `<key> <ticket-id>`' % number)
        key, ticket = parts
        match = TICKET_ID_RE.fullmatch(ticket)
        if not match:
            raise UnsafeInput('map line %d: %s is not a ticket ID' % (number, show(ticket)))
        if match.group(1) and plan.fields['project'] and match.group(1) != plan.fields['project']:
            raise UnsafeInput('map line %d: the ticket belongs to project %s, not the plan project' % (number, show(match.group(1))))
        if key not in keys:
            raise UnsafeInput('map line %d: %s is not a key in the plan' % (number, show(key)))
        if key in result:
            raise UnsafeInput('map line %d: %s appears twice' % (number, show(key)))
        if ticket in ids:
            raise UnsafeInput('map line %d: ticket %s appears twice' % (number, show(ticket)))
        result[key] = ticket
        ids.add(ticket)
    return result


def emit_order(plan, mapped):
    """Unmapped epics first, then tasks, dependencies before dependants, ties by stage then plan order."""
    epics = sorted((e for e in plan.epics if e.key not in mapped), key=lambda e: (e.stage, e.index))
    pending = sorted((t for t in plan.tasks if t.key not in mapped), key=lambda t: (t.stage, t.index))
    done = set(mapped)
    tasks = []
    while pending:
        for position, task in enumerate(pending):
            if all(dep in done for dep in task.deps):
                tasks.append(pending.pop(position))
                done.add(task.key)
                break
        else:
            raise UnsafeInput('dependency cycle among the remaining tasks; run check first')
    return [*epics, *tasks]


def manifest_entry(item, refs):
    """Manifest lines for one ticket, the front-matter entries and the steps it costs."""
    lines = ['  - key: %s' % quote(item.key), '    file: %s' % quote('tickets/%s.md' % item.key)]
    entries, steps = 3, 1   # the entry itself, `key`, `file`
    if isinstance(item, Task):
        lines.append('    parent: %s' % quote(refs[item.epic]))
        entries += 1
        steps += 1
        if item.deps:
            lines.append('    depends_on: %s' % quote_list([refs[d] for d in item.deps]))
            entries += 1 + len(item.deps)
            steps += len(item.deps)
    return lines, entries, steps


MANIFEST_HEAD_ENTRIES = 3   # `schema`, `project`, `tickets`


class UnsafeBatch(Exception):
    """One ticket can never fit a batch (reported as a finding, exit 1)."""


def build_batch(plan, mapped):
    """Choose the first batch. Returns dict with items, documents, manifest lines and counts, and the keys left."""
    linear = plan.fields['backend'] == 'linear'
    refs = dict(mapped)
    chosen, documents, entry_lines = [], {}, []
    entries_n = steps_n = 0
    front_n = MANIFEST_HEAD_ENTRIES
    size = len(render_manifest(plan, {'entry_lines': []}))
    order = emit_order(plan, mapped)
    for _position, item in enumerate(order):
        if isinstance(item, Task) and (item.epic not in refs or any(d not in refs for d in item.deps)):
            break
        document = render_document(plan, item)
        if linear:
            cost_entries = cost_steps = 0
            lines = []
        else:
            probe = {**refs, item.key: '@' + item.key}
            lines, cost_entries, cost_steps = manifest_entry(item, probe)
        extra = len(document) + sum(len(l) + 1 for l in lines)
        if not linear and (entries_n + 1 > BATCH_MAX_ENTRIES or steps_n + cost_steps > BATCH_MAX_STEPS
                           or front_n + cost_entries > BATCH_MAX_FRONT_MATTER or size + extra > BATCH_MAX_BYTES):
            if not chosen:
                raise UnsafeBatch('ticket %s alone exceeds a batch limit (entries %d, steps %d, front matter %d, bytes %d)'
                                  % (show(item.key), BATCH_MAX_ENTRIES, BATCH_MAX_STEPS, BATCH_MAX_FRONT_MATTER, BATCH_MAX_BYTES))
            break
        chosen.append(item)
        documents[item.key] = document
        entry_lines.extend(lines)
        refs[item.key] = '@' + item.key
        entries_n += 1
        steps_n += cost_steps
        front_n += cost_entries
        size += extra
    left = [i.key for i in order[len(chosen):]]
    return {'items': chosen, 'documents': documents, 'entry_lines': entry_lines, 'entries': entries_n,
            'steps': steps_n, 'front_matter': front_n, 'bytes': size, 'remaining': left, 'refs': refs}


def render_manifest(plan, batch):
    head = ['---', 'schema: %s' % quote('taskmaster.ticket.create-many/v1'),
            'project: %s' % quote(plan.fields['project']), 'tickets:']
    return ('\n'.join([*head, *batch['entry_lines'], '---']) + '\n').encode('utf-8')


def render_summary(plan, batch, mapped):
    """Linear: issues in creation order, relations and labels. The server has not validated any of it."""
    fields = plan.fields
    tasks = {t.key: t for t in plan.tasks}
    lines = ['# Import summary: %s' % fields['slug'], '',
             'Backend: linear. Nothing here has been checked by the server.',
             'Project: %s' % fields['project'], 'Team: %s' % (fields['team'] or 'none'), '', '## Issues, parents first', '']
    for number, item in enumerate(batch['items'], 1):
        if isinstance(item, Epic):
            lines.append('%d. epic `%s` stage %d: %s' % (number, item.key, item.stage, item.name))
        else:
            parent = mapped.get(item.epic, '`%s`' % item.epic)
            lines.append('%d. task `%s` under %s, stage %d, %s, area %s, kind %s: %s'
                         % (number, item.key, parent, item.stage, item.priority, item.area, item.kind, item.title))
    lines += ['', '## Blocked-by relations', '']
    relations = [(t.key, d) for t in batch['items'] if isinstance(t, Task) for d in t.deps]
    lines += ['- `%s` is blocked by `%s`' % (k, mapped.get(d, d)) for k, d in relations] or ['none']
    if mapped:
        lines += ['', '## Already created', ''] + ['- `%s` is %s' % (k, mapped[k]) for k in sorted(mapped)]
    labels = sorted({'plan-' + fields['slug'], 'follow-up', *('kind-' + k for k in KINDS),
                     *(l for e in plan.epics for l in ['stage-%d' % e.stage]),
                     *('area-' + t.area for t in tasks.values())})
    lines += ['', '## Labels the plan could need', ''] + ['- `%s`' % l for l in labels]
    if batch['remaining']:
        lines += ['', '## Not in this summary', ''] + ['- `%s`' % k for k in batch['remaining']]
    return ('\n'.join(lines) + '\n').encode('utf-8')


# ---- writing ------------------------------------------------------------------------------------
#
# The output directory may hold other people's files. emit looks at everything it could touch before it writes
# anything, and deletes or replaces only a file it can show it wrote: the directory carries an index of the
# files emit wrote and their SHA-256, and a file counts as ours only while its content still matches.

INDEX_NAME = 'emit-index.txt'
INDEX_HEADER = '# written by plan_tool.py emit: the files it wrote below this directory and their SHA-256; do not edit'
OWNED_NAME_RE = re.compile(KEY_RE.pattern + r'\.md')
INDEX_PATH_RE = re.compile(r'(?:manifest\.md|summary\.md|tickets/' + KEY_RE.pattern + r'\.md)')
INDEX_LINE_RE = re.compile(r'([0-9a-f]{64})  (\S+)')
TOP_LEVEL_FILES = ('manifest.md', 'summary.md')


def _own_dir(fd, label):
    info = os.fstat(fd)
    if info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise UnsafeInput('%s must be owned by you and not writable by group or others' % label)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


LINK = object()   # a symlink, or a file with other names, standing where emit once wrote a file


def _member(dir_fd, name):
    """Content of a regular file below `dir_fd`; None if absent; LINK for a symlink or a multiply linked file.

    Anything else (a directory, a pipe, an oversized file) is a ValueError.
    """
    try:
        info = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode):
        return LINK
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('is not a regular file')
    if info.st_nlink != 1:
        return LINK
    if info.st_size > BATCH_MAX_BYTES:
        raise ValueError('is larger than %d bytes' % BATCH_MAX_BYTES)
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=dir_fd)
    except OSError as exc:
        raise ValueError('changed while it was read (%s)' % exc.strerror) from None
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('is not a regular file')
        return stream.read(BATCH_MAX_BYTES + 1)


def _vouched(current, path, recorded):
    """Whether emit may replace or remove `current` at `path`: it is what emit wrote, or, for a link, a path emit wrote.

    Replacing or removing a link changes only the directory entry, never the file the link leads to.
    """
    if current is LINK:
        return path in recorded
    return _sha256(current) in recorded.get(path, ())


def parse_index(raw):
    """{path: {sha256, ...}} from an index file. ValueError when it is not exactly what emit writes."""
    try:
        lines = raw.decode('utf-8').split('\n')
    except UnicodeDecodeError:
        raise ValueError('is not text') from None
    if not lines or lines[0] != INDEX_HEADER or lines[-1] != '':
        raise ValueError('does not start with the header emit writes or does not end with a newline')
    recorded = {}
    for number, line in enumerate(lines[1:-1], 2):
        match = INDEX_LINE_RE.fullmatch(line)
        if not match or not INDEX_PATH_RE.fullmatch(match.group(2)):
            raise ValueError('line %d is not `<sha256>  <path emit writes>`' % number)
        recorded.setdefault(match.group(2), set()).add(match.group(1))
    return recorded


def render_index(entries):
    return ('\n'.join([INDEX_HEADER, *('%s  %s' % (digest, path) for path, digests in sorted(entries.items()) for digest in sorted(digests))]) + '\n').encode()


def _survey(out_fd, wanted):
    """Read-only look at everything emit could touch.

    Returns (problems, recorded index, deletions, tickets directory fd or None). A deletion is a file emit wrote
    earlier, unchanged since, that the new output no longer contains. The caller closes the tickets directory.
    """
    problems, deletions = [], []
    _own_dir(out_fd, 'the output directory')
    try:
        raw = _member(out_fd, INDEX_NAME)
        if raw is LINK:
            raise ValueError('is a link, not the file emit writes')
        recorded = parse_index(raw) if raw is not None else {}
    except ValueError as exc:
        problems.append('%s %s' % (INDEX_NAME, exc))
        recorded = {}

    def judge(directory, name, path):
        try:
            current = _member(directory, name)
        except ValueError as exc:
            problems.append('%s %s' % (path, exc))
            return
        if current is None:
            return
        ours = _vouched(current, path, recorded)
        if path in wanted:
            if current != wanted[path] and not ours:
                problems.append('%s exists and emit did not write it (it would be replaced)' % path)
        elif ours:
            deletions.append((directory, name, path))
        else:
            problems.append('%s exists and emit did not write it, or it was changed after emit wrote it (it would be deleted)' % path)
    for name in TOP_LEVEL_FILES:
        judge(out_fd, name, name)
    tickets_fd = None
    try:
        tickets_fd = os.open('tickets', _DIR_FLAGS, dir_fd=out_fd)
    except FileNotFoundError:
        pass
    except OSError as exc:
        problems.append('tickets is not a plain directory (%s)' % exc.strerror)
    if tickets_fd is not None:
        try:
            _own_dir(tickets_fd, 'the tickets directory')
        except UnsafeInput:
            os.close(tickets_fd)
            raise
        for name in sorted(os.listdir(tickets_fd)):
            if OWNED_NAME_RE.fullmatch(name):
                judge(tickets_fd, name, 'tickets/' + name)
            else:
                problems.append('unexpected entry tickets/%s: not a file emit writes' % show(name)[1:-1])
    return problems, recorded, deletions, tickets_fd


def _current(directory, name):
    try:
        return _member(directory, name)
    except ValueError as exc:
        raise UnsafeInput('%s changed while emit was running: it %s' % (name, exc)) from None


TEMP_TRIES = 8


def _create_temp(out_fd, counter):
    """Create a new private temporary file in the output directory and return (name, descriptor).

    The name holds random bytes besides the process ID and counter: a file left by a killed run, or by a process that
    had this ID earlier, never has the name a later run asks for, and a name that is taken anyway is simply tried again.
    """
    for _ in range(TEMP_TRIES):
        temp = '.emit-%d-%d-%s.tmp' % (os.getpid(), counter, os.urandom(8).hex())
        try:
            return temp, os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=out_fd)
        except FileExistsError:
            continue
    raise UnsafeInput('cannot find an unused temporary file name in the output directory after %d tries' % TEMP_TRIES)


def _write_file(out_fd, target_fd, name, data, counter):
    temp, fd = _create_temp(out_fd, counter)
    try:
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.rename(temp, name, src_dir_fd=out_fd, dst_dir_fd=target_fd)
    except BaseException:
        try:
            os.unlink(temp, dir_fd=out_fd)
        except OSError:
            pass
        raise


def write_output(out, files, tickets):
    """Write `files` (name -> bytes) in the output directory and `tickets` (name -> bytes) below tickets/."""
    wanted = {**files, **{'tickets/' + name: data for name, data in tickets.items()}}
    out_fd = _open_dir(out, missing_ok=True)
    tickets_fd = None
    try:
        problems, recorded, deletions = [], {}, []
        if out_fd is not None:
            problems, recorded, deletions, tickets_fd = _survey(out_fd, wanted)
        if problems:
            shown = problems[:10] + (['... and %d more' % (len(problems) - 10)] if len(problems) > 10 else [])
            raise UnsafeInput('refusing to use %s; nothing was written:\n  %s\nRemove or move these, or choose another --out'
                              % (out, '\n  '.join(shown)))
        if out_fd is None:
            out_fd = _open_dir(out, create=True)
        if tickets_fd is None:
            try:
                os.mkdir('tickets', 0o700, dir_fd=out_fd)
            except FileExistsError:
                pass
            tickets_fd = os.open('tickets', _DIR_FLAGS, dir_fd=out_fd)
            os.fchmod(tickets_fd, 0o700)
        new = {path: {_sha256(data)} for path, data in wanted.items()}
        # While files are replaced the index vouches for both the old and the new content of each path, so an
        # interrupted emit can always be repeated, with this plan or another.
        merged = {path: set(digests) for path, digests in recorded.items()}
        for path, digests in new.items():
            merged.setdefault(path, set()).update(digests)
        _write_file(out_fd, out_fd, INDEX_NAME, render_index(merged), 0)
        counter = 1
        for path, data in sorted(wanted.items()):
            directory, name = (tickets_fd, path[len('tickets/'):]) if path.startswith('tickets/') else (out_fd, path)
            current = _current(directory, name)
            if current != data:
                # Look again at the moment of replacement: the survey is older than the index write and the earlier
                # files, and a file added or edited since then is not one emit wrote.
                if current is not None and not _vouched(current, path, recorded):
                    raise UnsafeInput('%s changed while emit was running: it was added or edited after emit looked, so it was '
                                      'not replaced; some files may be written already, repeat the emit after dealing with it' % path)
                _write_file(out_fd, directory, name, data, counter)
                counter += 1
        for directory, name, path in deletions:
            current = _current(directory, name)
            if current is not None and _vouched(current, path, recorded):
                os.unlink(name, dir_fd=directory)
        _write_file(out_fd, out_fd, INDEX_NAME, render_index(new), counter)
    finally:
        for fd in (tickets_fd, out_fd):
            if fd is not None:
                os.close(fd)


# ---- init ---------------------------------------------------------------------------------------

STATE_DIR = '.tokenmiser'
STATE_SUBDIRS = ('plans', 'import', 'handoff')
DECISION_LOG = 'decisions.md'
POINTER_MAX_BYTES = 4096      # a `.git` file or a `commondir` file
PATH_SHOWN = 4096             # a physical path is listed whole, never cut short


def _private_dir(parent_fd, name, label):
    """Open `name` below `parent_fd`, making it if it is missing, and set its mode to 0700. Never through a symlink.

    `label` is a fixed name for messages. Returns the directory's descriptor; the caller closes it.
    """
    try:
        info = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except FileNotFoundError:
        try:
            os.mkdir(name, 0o700, dir_fd=parent_fd)
        except FileExistsError:
            pass
    else:
        if stat.S_ISLNK(info.st_mode):
            raise UnsafeInput('%s is a symbolic link; nothing was changed through it. Replace it with a directory' % label)
        if not stat.S_ISDIR(info.st_mode):
            raise UnsafeInput('%s is not a directory and was not changed. Move it aside' % label)
    try:
        fd = os.open(name, _DIR_FLAGS, dir_fd=parent_fd)
    except OSError as exc:
        raise UnsafeInput('cannot open %s as a plain directory: %s' % (label, exc.strerror)) from None
    try:
        os.fchmod(fd, 0o700)
    except OSError as exc:
        os.close(fd)
        raise UnsafeInput('cannot set mode 0700 on %s: %s' % (label, exc.strerror)) from None
    return fd


def _decision_log(dir_fd):
    """Create the decision log (mode 0600) if it is missing; an existing one is neither opened for writing nor changed."""
    label = '%s/%s' % (STATE_DIR, DECISION_LOG)
    try:
        fd = os.open(DECISION_LOG, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=dir_fd)
    except FileExistsError:
        info = os.stat(DECISION_LOG, dir_fd=dir_fd, follow_symlinks=False)
        if stat.S_ISLNK(info.st_mode):
            raise UnsafeInput('%s is a symbolic link; nothing was changed through it. Replace it with the file' % label) from None
        if not stat.S_ISREG(info.st_mode):
            raise UnsafeInput('%s is not a regular file and was not changed. Move it aside' % label) from None
        return
    try:
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)


def make_state(directory_fd):
    """Create `.tokenmiser/`, its three directories and the decision log below `directory_fd`, all private."""
    root = _private_dir(directory_fd, STATE_DIR, STATE_DIR)
    try:
        for name in STATE_SUBDIRS:
            os.close(_private_dir(root, name, '%s/%s' % (STATE_DIR, name)))
        _decision_log(root)
    finally:
        os.close(root)


def _directory(base, text, what):
    """The physical directory that pointer text names (relative to `base`), or UnsafeInput."""
    if not text or '\x00' in text:
        raise UnsafeInput('the %s is empty or not text: %s' % (what, show(text)))
    path = os.path.realpath(text if os.path.isabs(text) else os.path.join(base, text))
    try:
        isdir = stat.S_ISDIR(os.stat(path).st_mode)
    except OSError:
        isdir = False
    if not isdir:
        raise UnsafeInput('the %s leads to %s, which is not a directory' % (what, show(path, PATH_SHOWN)))
    return path


def _pointer_text(path, what):
    try:
        raw = read_bounded(path, POINTER_MAX_BYTES)
    except UnsafeInput:
        raise UnsafeInput('cannot read the %s %s: it must be a plain file of at most %d bytes'
                          % (what, show(path, PATH_SHOWN), POINTER_MAX_BYTES)) from None
    return raw.decode('utf-8', 'surrogateescape').rstrip()


def _has_head(gitdir):
    """Whether `gitdir` holds a HEAD. The HEAD is not followed: a symlink to a ref that does not exist yet counts."""
    try:
        os.stat(os.path.join(gitdir, 'HEAD'), follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def _has_layout(common):
    """Whether `objects` and `refs` are directories (a symlink to one counts) in the common git directory."""
    try:
        return all(stat.S_ISDIR(os.stat(os.path.join(common, name)).st_mode) for name in ('objects', 'refs'))
    except OSError:
        return False


def _common_directory(gitdir):
    """The common git directory: the target of a `commondir` file (relative to `gitdir`) if there is one, else `gitdir`."""
    common = os.path.join(gitdir, 'commondir')
    try:
        os.stat(common, follow_symlinks=False)
    except FileNotFoundError:
        return gitdir
    return _directory(gitdir, _pointer_text(common, 'commondir file'), 'commondir file of %s' % show(gitdir, PATH_SHOWN))


def _checkout_at(entry):
    """(git directory, common git directory) for the `.git` entry at `entry`.

    A git directory has a HEAD, and `objects/` and `refs/` in its common directory. A `.git` directory that is not one
    gives None (git skips it); a pointer to something that is not one is UnsafeInput.
    """
    path = os.path.realpath(entry)
    try:
        info = os.stat(path)
    except OSError:
        raise UnsafeInput('%s does not lead to a file or directory' % show(entry, PATH_SHOWN)) from None
    if stat.S_ISDIR(info.st_mode):
        if not _has_head(path):
            return None
        gitdir, pointer = path, None
    elif stat.S_ISREG(info.st_mode):
        text = _pointer_text(path, 'git pointer file')
        if not text.startswith('gitdir: '):
            raise UnsafeInput('%s is a file but not a "gitdir: PATH" pointer' % show(entry, PATH_SHOWN))
        pointer = 'pointer in %s' % show(entry, PATH_SHOWN)
        gitdir = _directory(os.path.dirname(entry), text[len('gitdir: '):], pointer)
    else:
        raise UnsafeInput('%s is neither a directory nor a file' % show(entry, PATH_SHOWN))
    headed = pointer is None or _has_head(gitdir)  # a `.git` directory was checked for its HEAD above
    common = _common_directory(gitdir) if headed else gitdir
    if headed and _has_layout(common):
        return gitdir, common
    if pointer is None:
        return None
    raise UnsafeInput('the %s leads to %s, which is not a git directory (it needs a HEAD, and objects/ and refs/ in its '
                      'common directory)' % (pointer, show(gitdir, PATH_SHOWN)))


def find_git_directories(start):
    """(git directory, common git directory, entry is a symlink) of the checkout that holds `start`; None outside one.

    Both directories are physical paths. Reads files only. Looks from `start` upwards as git does: a `.git` directory
    or a `.git` file holding `gitdir: PATH`, relative to its own directory; a linked worktree's git directory names
    the main one in its `commondir` file, relative to itself. The search stops where the device changes. A pointer
    that cannot be read or resolved is UnsafeInput, never a pass.
    """
    here = start
    while True:
        entry = os.path.join(here, '.git')
        try:
            entry_info = os.stat(entry, follow_symlinks=False)
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise UnsafeInput('cannot look at %s: %s' % (show(entry, PATH_SHOWN), exc.strerror)) from None
        else:
            found = _checkout_at(entry)
            if found is not None:
                return found + (stat.S_ISLNK(entry_info.st_mode),)
        parent = os.path.dirname(here)
        if parent == here or os.stat(parent).st_dev != os.stat(here).st_dev:
            return None
        here = parent


def taskmaster_problems(common, linked):
    """Why `taskmaster` cannot work in the checkout whose common git directory is `common`; an empty list if it can.

    It needs the common git directory to be named `.git` and the `.git` entry not to be a symbolic link. That excludes
    a submodule and a checkout made with a separate git directory, which have a git directory of another name.
    """
    problems = []
    if linked:
        problems.append('the .git entry is a symbolic link')
    if os.path.split(common)[1] != '.git':
        problems.append('the common git directory %s is not named .git' % show(common, PATH_SHOWN))
    return problems


def is_refused(info, uid):
    """Whether `taskmaster` would refuse a directory with this metadata: owned by neither root nor `uid`, or writable
    by group or others unless root-owned with the sticky bit."""
    sticky_root = info.st_uid == 0 and bool(info.st_mode & stat.S_ISVTX)
    return info.st_uid not in (0, uid) or bool(info.st_mode & 0o022 and not sticky_root)


def refused_directories(places):
    """The sorted, unique directories among `places` and every ancestor of each that `is_refused`."""
    uid, every = os.getuid(), set()
    for path in places:
        while True:
            every.add(path)
            parent = os.path.dirname(path)
            if parent == path:
                break
            path = parent
    return [path for path in sorted(every) if is_refused(os.stat(path), uid)]


# ---- commands -----------------------------------------------------------------------------------

def print_findings(findings):
    for number, message in findings[:MAX_FINDINGS_SHOWN]:
        print('line %d: %s' % (number, message))
    if len(findings) > MAX_FINDINGS_SHOWN:
        print('... and %d more findings' % (len(findings) - MAX_FINDINGS_SHOWN))


def load(path):
    return analyse(decode_plan_text(read_bounded(path, MAX_PLAN_BYTES)))


def cmd_check(args):
    plan, findings = load(args.plan)
    if findings:
        print_findings(findings)
        return 1
    print('ok: %s: %d epics, %d tasks' % (plan.fields['slug'], len(plan.epics), len(plan.tasks)))
    return 0


def cmd_digest(args):
    plan, findings = parse_plan(decode_plan_text(read_bounded(args.plan, MAX_PLAN_BYTES)))
    if plan is None:
        print_findings(sorted(set(findings)))
        return 1
    print(digest(plan))
    return 0


def cmd_emit(args):
    approved = None
    if args.digest is not None:
        approved = args.digest.lower()
        if not DIGEST_RE.fullmatch(approved):
            raise UnsafeInput('--digest must be 64 hexadecimal digits, as the digest command prints them')
    plan, findings = load(args.plan)
    # The digest is taken from the plan that was read and parsed for this emit, so it describes the bytes emitted.
    if approved is not None and plan is not None and digest(plan) != approved:
        raise UnsafeInput('the plan digest is %s, not the approved %s; nothing was written' % (digest(plan), approved))
    if plan is not None and not plan.fields['project']:
        findings = sorted({*findings, (1, '`project` is empty; emit needs the project the tickets go into')})
    if findings:
        print_findings(findings)
        return 1
    mapped = read_map(args.map, plan) if args.map else {}
    try:
        batch = build_batch(plan, mapped)
    except UnsafeBatch as exc:
        print('line 1: %s' % exc)
        return 1
    documents = {'%s.md' % key: data for key, data in batch['documents'].items()}
    files = {}
    if batch['items']:
        if plan.fields['backend'] == 'linear':
            files['summary.md'] = render_summary(plan, batch, mapped)
        else:
            files['manifest.md'] = render_manifest(plan, batch)
    write_output(args.out, files, documents)
    print(json.dumps({'backend': plan.fields['backend'], 'out': args.out,
                      'emitted': [i.key for i in batch['items']], 'remaining': batch['remaining'],
                      'entries': batch['entries'], 'steps': batch['steps'],
                      'front_matter_entries': batch['front_matter'] if batch['items'] else 0,
                      'files': sorted([*files, *('tickets/' + n for n in documents)])}, indent=2))
    return 0


def cmd_init(args):
    start = os.getcwd()  # the physical current directory
    found = find_git_directories(start)  # reading only: a pointer that cannot be followed stops everything first
    old_umask = os.umask(0o077)
    try:
        here = os.open('.', _DIR_FLAGS)
        try:
            make_state(here)
        finally:
            os.close(here)
    finally:
        os.umask(old_umask)
    listed = refused_directories([start, *(found[:2] if found else ())])
    for path in listed:
        print(show(path, PATH_SHOWN))
    problems = taskmaster_problems(found[1], found[2]) if found else []
    if problems:  # not an error: the other backend works here, so this is exit 1 with a line on stderr, not exit 2
        print('warning: taskmaster does not work in this checkout: ' + '; '.join(problems), file=sys.stderr)
    return 1 if listed or problems else 0


def build_parser():
    parser = argparse.ArgumentParser(prog='plan_tool.py', description=__doc__.split('\n\n')[0],
                                     epilog='Exit status: 0 success, 1 the plan has findings (init: directories are listed or a '
                                            'warning is given), 2 invalid or unsafe input.')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('check', help='list every problem in a plan')
    p.add_argument('plan', help='path of the plan file')
    p = sub.add_parser('digest', help='print the SHA-256 of the plan body and every front-matter field except status')
    p.add_argument('plan', help='path of the plan file')
    p = sub.add_parser('emit', help='write ticket documents and a manifest from a plan')
    p.add_argument('plan', help='path of the plan file')
    p.add_argument('--out', required=True, help='output directory, created with mode 0700 if missing')
    p.add_argument('--map', help='file of `<key> <ticket-id>` lines: skip those keys and reference their real IDs')
    p.add_argument('--digest', help='approved plan digest, 64 hex digits as the digest command prints them: refuse and write '
                                    'nothing unless the plan being emitted has exactly this digest')
    sub.add_parser('init', help='create .tokenmiser/ here and list the directories taskmaster would refuse',
                   description='Run from the checkout root. Creates .tokenmiser/ with plans, import and handoff (mode 0700) and '
                               'decisions.md (created with mode 0600; an existing one is left as it is), then prints each '
                               'directory taskmaster would refuse as a JSON string, one per line. Where taskmaster cannot work '
                               '(the .git entry is a symbolic link, or the common git directory is not named .git) it also '
                               'writes one warning: line to stderr. Exit status: 0 nothing to report, 1 directories listed or '
                               'a warning given, 2 unsafe input (a path that is a symlink or the wrong type is not changed).')
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return {'check': cmd_check, 'digest': cmd_digest, 'emit': cmd_emit, 'init': cmd_init}[args.command](args)
    except (UnsafeInput, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
