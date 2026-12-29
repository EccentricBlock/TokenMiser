"""Independent diagnostics of templates/plan_tool.py.

The oracle here is the plan format and the emit contract, written down again from the specification rather than
taken from the tool: the expected ticket text is derived by a small line parser of its own, the batch limits are
counted from the manifest text, and the digest sensitivities are listed by hand. Standard library only; every
case runs the tool as a separate process, the way an installed copy is used.
"""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
TOOL = BASE / 'templates/plan_tool.py'

SECTIONS = ('Context', 'Goal', 'Constraints', 'Decisions', 'Risks', 'Acceptance Criteria', 'Open Questions', 'First Steps')
PLAN_SECTIONS = SECTIONS + ('Validation', 'Stages')


def run(*args, umask=0o022, env=None):
    def prepare():
        os.umask(umask)
    proc = subprocess.run([sys.executable, '-B', str(TOOL), *map(str, args)], capture_output=True, text=True, timeout=120,
                          preexec_fn=prepare, env=env)
    return proc.returncode, proc.stdout, proc.stderr


def task_text(key, deps='none', stage_note='', extra_context='', kind='implement'):
    return '\n'.join([
        '### Task %s: Outcome of %s' % (key, key), 'Depends on: %s' % deps, 'Area: api', 'Kind: %s' % kind, 'Priority: P2',
        '#### Context', 'Why %s exists, with `src/a.py:1-9`.%s' % (key, extra_context),
        '#### Goal', 'One outcome for %s.' % key,
        '#### Constraints', 'In scope: `src/a.py`.',
        '#### Decisions', 'none: nothing was decided.',
        '#### Risks', 'A wrong edit breaks callers.',
        '#### Acceptance Criteria', '- [ ] It behaves: `pytest -k %s` passes.' % key, '- [ ] Docs: none affected.',
        '#### Open Questions', 'none: nothing is open.',
        '#### First Steps', '1. Read the file.', '2. Change it.', ''])


def plan_text(epics, status='approved', backend='taskmaster', project='demo', team='', slug='demo', decisions='[D-001]'):
    head = ['---', 'slug: %s' % slug, 'status: %s' % status, 'backend: %s' % backend, 'project: %s' % project,
            'team: %s' % team, 'decisions: %s' % decisions, '---']
    for name in PLAN_SECTIONS:
        head += ['## ' + name, 'none: generated for a test.' if name != 'Acceptance Criteria' else '- [ ] it works']
    return '\n'.join(head) + '\n\n' + '\n'.join(epics)


def epic_text(key, stage, tasks, goal='Goal of the epic.'):
    return '\n'.join(['## Epic %s: Epic %s' % (key, key), 'Stage: %d' % stage, 'Goal: %s' % goal, 'Acceptance:', '- [ ] done', '']) + '\n' + '\n'.join(tasks)


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name)
        os.chmod(self.work, 0o700)

    def write(self, name, text, mode=0o600):
        path = self.work / name
        path.write_bytes(text if isinstance(text, bytes) else text.encode('utf-8'))
        os.chmod(path, mode)
        return path


def sections_of(task_block):
    """Independent parser: the text of each `#### ` section of one task, outside code fences, blank edges trimmed."""
    sections, current, fenced = {}, None, False
    for line in task_block:
        if re.match(r' {0,3}(```|~~~)', line):
            fenced = not fenced
        if not fenced and line.startswith('#### '):
            current = line[5:]
            sections[current] = []
            continue
        if current:
            sections[current].append(line)
    return {k: '\n'.join(v).strip('\n') for k, v in sections.items()}


class RoundTripTests(Base):
    NASTY = ('Text with "quotes", a back\\slash, `ticks`, a tab:\there, unicode caf\u00e9 \u2603 \U0001f600,\n'
             '```bash\n## not a heading\n### Task fake: also not\n---\ntitle: injected\n```\n'
             '~~~~\n#### Goal\n~~~~\n\n    indented code\n- a list\n  - nested\n\ntrailing spaces:   ')

    def test_every_section_reaches_the_ticket_exactly_as_the_plan_has_it(self):
        epics = [epic_text('e1', 1, [task_text('t1', extra_context='\n' + self.NASTY),
                                     task_text('t2', deps='t1', kind='docs')])]
        plan = self.write('plan.md', plan_text(epics))
        out = self.work / 'out'
        code, stdout, stderr = run('emit', plan, '--out', out)
        self.assertEqual((0, ''), (code, stderr), stdout)
        lines = plan.read_text(encoding='utf-8').split('\n')
        start = lines.index('### Task t1: Outcome of t1')
        end = lines.index('### Task t2: Outcome of t2')
        expected = sections_of(lines[start + 1:end])
        document = (out / 'tickets/t1.md').read_text(encoding='utf-8')
        front, body = document.split('\n---\n', 1)
        self.assertTrue(front.startswith('---\n'))
        want_body = '\n\n'.join('#### %s\n%s' % (name, expected[name]) for name in SECTIONS if name != 'Acceptance Criteria') + '\n'
        self.assertEqual(want_body, body)
        acceptance = [l for l in front.split('\n') if l.startswith('acceptance_criteria: ')][0]
        self.assertEqual(expected['Acceptance Criteria'], json.loads(acceptance[len('acceptance_criteria: '):]))
        # the injected front matter inside the fence never became a field of the ticket
        self.assertEqual(1, front.count('\ntitle: '))
        self.assertIn('title: "Outcome of t1"', front)

    def test_hostile_titles_stay_one_quoted_scalar(self):
        title = 'He said "stop" \\ and `ran` #1: {a: [b]} \u2603'
        text = plan_text([epic_text('e1', 1, [task_text('t1')])]).replace('Outcome of t1', title)
        plan = self.write('plan.md', text)
        out = self.work / 'out'
        self.assertEqual(0, run('emit', plan, '--out', out)[0])
        line = [l for l in (out / 'tickets/t1.md').read_text(encoding='utf-8').split('\n') if l.startswith('title: ')][0]
        self.assertEqual(title, json.loads(line[len('title: '):]))

    def test_output_is_byte_identical_whatever_the_environment(self):
        epics = [epic_text('e1', 1, [task_text('t%02d' % i, deps='t%02d' % (i - 1) if i > 1 else 'none') for i in range(1, 12)])]
        plan = self.write('plan.md', plan_text(epics))
        results = []
        for number, (umask, env) in enumerate(((0o077, {'PYTHONHASHSEED': '0', 'TZ': 'UTC', 'LC_ALL': 'C'}),
                                               (0o000, {'PYTHONHASHSEED': '4242', 'TZ': 'Asia/Tokyo', 'LC_ALL': 'C.UTF-8'}),
                                               (0o022, {'PYTHONHASHSEED': 'random', 'TZ': 'America/Los_Angeles', 'LANG': 'de_DE.UTF-8'}))):
            out = self.work / ('o%d' % number)
            full = dict(os.environ, **env)
            self.assertEqual(0, run('emit', plan, '--out', out, umask=umask, env=full)[0])
            results.append({str(p.relative_to(out)): p.read_bytes() for p in sorted(out.rglob('*')) if p.is_file()})
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0], results[2])


class DigestSensitivityTests(Base):
    def digest(self, text):
        path = self.write('d.md', text)
        code, out, err = run('digest', path)
        self.assertEqual(0, code, err)
        return out.strip()

    def test_the_digest_moves_with_every_field_but_status(self):
        base = plan_text([epic_text('e1', 1, [task_text('t1')])])
        reference = self.digest(base)
        self.assertEqual(64, len(reference))
        same = {'status': base.replace('status: approved', 'status: draft'),
                'spacing in a value': base.replace('project: demo', 'project:    demo   '),
                'front matter order': base.replace('slug: demo\nstatus: approved\n', 'status: approved\nslug: demo\n')}
        different = {'backend': base.replace('backend: taskmaster', 'backend: linear'), 'project': base.replace('project: demo', 'project: other'),
                     'team': base.replace('team: \n', 'team: ENG\n'), 'slug': base.replace('slug: demo', 'slug: demo2'),
                     'decisions': base.replace('[D-001]', '[D-001, D-002]'), 'one body character': base.replace('Goal of the epic', 'Goal of the epics'),
                     'trailing newline': base + '\n', 'trailing space': base.replace('src/a.py:1-9`.', 'src/a.py:1-9`. ')}
        for name, text in same.items():
            self.assertEqual(reference, self.digest(text), name)
        seen = {reference}
        for name, text in different.items():
            value = self.digest(text)
            self.assertNotIn(value, seen, name)
            seen.add(value)

    def test_the_digest_is_not_a_plain_hash_of_the_file(self):
        base = plan_text([epic_text('e1', 1, [task_text('t1')])])
        self.assertNotEqual(hashlib.sha256(base.encode()).hexdigest(), self.digest(base))


class HostileInputTests(Base):
    def valid(self):
        return plan_text([epic_text('e1', 1, [task_text('t1')])])

    def test_special_files_and_aliases_are_refused_without_blocking(self):
        plan = self.write('plan.md', self.valid())
        os.symlink(plan, self.work / 'link.md')
        os.link(plan, self.work / 'hard.md')  # the plan itself now has two links, so every use of it below is refused
        good = self.write('good.md', self.valid())
        os.mkfifo(self.work / 'fifo')
        (self.work / 'dir').mkdir(mode=0o700)
        os.symlink(self.work / 'dir', self.work / 'dirlink')
        self.write('dir/p.md', self.valid())
        self.assertEqual(0, run('check', good)[0])
        for target in ('link.md', 'hard.md', 'fifo', 'dir', 'dirlink/p.md', 'dir/../plan.md', 'missing.md', '/dev/zero'):
            path = target if target.startswith('/') else str(self.work / target)
            code, out, err = run('check', path)
            self.assertEqual(2, code, (target, out, err))
            self.assertNotIn('Traceback', err, target)

    def test_bytes_that_are_not_plain_text_are_refused_before_parsing(self):
        good = self.valid()
        cases = {'utf-16': good.encode('utf-16'), 'latin-1': good.replace('Goal', 'Gl\u00e9').encode('latin-1'),
                 'nul': good.replace('Goal', 'G\x00al').encode(), 'escape': good.replace('Goal', 'G\x1b[2Jal').encode(),
                 'carriage return': good.replace('\n', '\r\n').encode(), 'c1 control': good.replace('Goal', 'G\u0085al').encode(),
                 'bidi override': good.replace('Goal', 'G\u202eal').encode(), 'bidi isolate': good.replace('Goal', 'G\u2066al').encode(),
                 'lone surrogate bytes': good.encode() + b'\xed\xa0\x80', 'overlong': good.encode() + b'\xc0\xaf',
                 'non-character': good.replace('Goal', 'G\ufffeal').encode(), 'delete': good.replace('Goal', 'G\x7fal').encode()}
        for name, data in cases.items():
            code, out, err = run('check', self.write('x.md', data))
            self.assertEqual(2, code, (name, out, err))
            self.assertNotIn('Traceback', err, name)

    def test_size_and_shape_limits(self):
        code, _, err = run('check', self.write('big.md', b'x' * (4 * 1024 * 1024 + 1)))
        self.assertEqual(2, code, err)
        head = plan_text([])
        # Specification: a file of more than 100,000 lines is unsafe input (exit 2, nothing parsed); a long single
        # line is within the size limit and is judged by the plan format (exit 1 with a finding, here because the
        # plan holds no epic or an over-long epic title).
        refused = 'input has more than 100000 lines'
        for name, tail, want_code, want_text, stream in (
                ('200k headings', '\n'.join('#### x%d' % i for i in range(200000)), 2, refused, 'err'),
                ('100k fences', '~~~~~~~~\n' * 100000, 2, refused, 'err'),
                ('2MB epic line', '## Epic a: ' + 'a:' * 1000000, 1, 'title is longer than 200 characters', 'out'),
                ('3MB blanks', '\n' * 3000000, 2, refused, 'err'),
                ('deep quotes', '> ' * 100000, 1, 'the plan has no epic', 'out')):
            code, out, err = run('check', self.write('s.md', head + '\n' + tail + '\n'))
            self.assertEqual(want_code, code, (name, out[:200], err[:200]))
            self.assertIn(want_text, out if stream == 'out' else err, name)
            if want_code == 2:
                self.assertEqual('', out, name)
            self.assertNotIn('Traceback', err, name)

    def test_the_line_cap_is_exact(self):
        # 100,000 lines are accepted for reading (the plan then fails on its content, exit 1); 100,001 are refused (exit 2).
        # A final line without a newline counts as a line, an empty file as none.
        for name, text, want in (('exactly 100000 with final LF', '\n' * 100000, 1), ('100001 with final LF', '\n' * 100001, 2),
                                 ('100000, last unterminated', '\n' * 99999 + 'x', 1), ('100001, last unterminated', '\n' * 100000 + 'x', 2)):
            code, out, err = run('check', self.write('c.md', text))
            self.assertEqual(want, code, (name, out[:100], err[:100]))
            self.assertEqual(want == 2, 'more than 100000 lines' in err, (name, err))

    def test_an_unclosed_fence_is_a_finding_and_hides_the_sections_after_it(self):
        text = self.valid().replace('#### Goal', '```bash\n#### Goal', 1)
        code, out, _ = run('check', self.write('f.md', text))
        self.assertEqual(1, code)
        self.assertIn('never closed', out)


class OutputSafetyTests(Base):
    def emit(self, name='out', umask=0o022, plan=None):
        plan = plan or self.write('plan.md', plan_text([epic_text('e1', 1, [task_text('t1'), task_text('t2', deps='t1')])]))
        out = self.work / name
        return run('emit', plan, '--out', out, umask=umask), out

    def test_modes_are_private_under_any_umask_and_created_parents_too(self):
        for umask in (0o000, 0o002, 0o022, 0o077):
            (code, _, err), out = self.emit('um%03o/a/b' % umask, umask)
            self.assertEqual(0, code, err)
            for current in (out, out.parent, out.parent.parent):
                self.assertEqual(0o700, stat.S_IMODE(current.stat().st_mode), (umask, current))
            for path in out.rglob('*'):
                self.assertEqual(0o700 if path.is_dir() else 0o600, stat.S_IMODE(path.lstat().st_mode), (umask, path))

    def test_unsafe_destinations_are_refused_and_nothing_is_written(self):
        plan = self.write('plan.md', plan_text([epic_text('e1', 1, [task_text('t1')])]))
        (self.work / 'real').mkdir(mode=0o700)
        os.symlink(self.work / 'real', self.work / 'alias')
        for name, mode in (('shared', 0o777), ('group', 0o770)):
            (self.work / name).mkdir()
            os.chmod(self.work / name, mode)
        attempts = {'dotdot': str(self.work / 'real/../x'), 'symlinked parent': str(self.work / 'alias/x'), 'symlink itself': str(self.work / 'alias'),
                    'world writable': str(self.work / 'shared'), 'group writable': str(self.work / 'group')}
        for name, target in attempts.items():
            code, out, err = run('emit', plan, '--out', target)
            self.assertEqual(2, code, (name, out, err))
        self.assertEqual([], list((self.work / 'real').iterdir()))
        self.assertEqual([], list((self.work / 'shared').iterdir()))
        self.assertEqual([], list((self.work / 'group').iterdir()))
        self.assertFalse((self.work / 'x').exists())

    def test_an_existing_destination_is_replaced_never_written_through(self):
        (code, _, err), out = self.emit()
        self.assertEqual(0, code, err)
        victim = self.write('victim.txt', 'VICTIM')
        for name in ('tickets/e1.md', 'tickets/t1.md', 'manifest.md'):
            (out / name).unlink()
        os.symlink(victim, out / 'tickets/e1.md')
        os.link(victim, out / 'tickets/t1.md')
        os.symlink(victim, out / 'manifest.md')
        self.assertEqual(0, run('emit', self.work / 'plan.md', '--out', out)[0])
        self.assertEqual('VICTIM', victim.read_text())
        for name in ('tickets/e1.md', 'tickets/t1.md', 'manifest.md'):
            self.assertFalse((out / name).is_symlink(), name)
            self.assertFalse((out / name).samefile(victim), name)

    def test_foreign_entries_stop_the_run_and_the_map_file_is_kept(self):
        (code, _, err), out = self.emit()
        self.assertEqual(0, code, err)
        (out / 'map.md').write_text('e1 demo-1\n')
        os.chmod(out / 'map.md', 0o600)
        (out / 'tickets/NOTES.txt').write_text('mine')
        os.chmod(out / 'tickets/NOTES.txt', 0o600)
        code, _, err = run('emit', self.work / 'plan.md', '--out', out)
        self.assertEqual(2, code)
        self.assertIn('unexpected entry', err)
        self.assertEqual('mine', (out / 'tickets/NOTES.txt').read_text())
        self.assertEqual('e1 demo-1\n', (out / 'map.md').read_text())


class FieldLimitTests(Base):
    """The Taskmaster limit of 262,144 bytes per text field, written out here rather than read from the tool."""
    LIMIT = 262144

    def padded(self, prefix, size):
        return prefix + 'x' * (size - len(prefix.encode('utf-8')))

    def verdict(self, text):
        code, out, err = run('check', self.write('p.md', text))
        self.assertNotIn('Traceback', err)
        return code, out

    ACCEPTANCE_LIMIT = 65000   # Taskmaster takes acceptance criteria as one backend argument of at most 65,522 bytes

    def test_the_acceptance_field_and_the_epic_goal_stop_at_exactly_the_limit(self):
        prefix = '- [ ] First: `true` exits 0.\n- [ ] Docs: none affected.\n'
        for limit, expected_at_limit in ((self.ACCEPTANCE_LIMIT, 0), (self.ACCEPTANCE_LIMIT + 1, 1)):
            acceptance = self.padded(prefix, limit)
            text = plan_text([epic_text('e1', 1, [task_text('t1').replace(
                '- [ ] It behaves: `pytest -k t1` passes.\n- [ ] Docs: none affected.', acceptance.rstrip('\n'))])])
            code, out = self.verdict(text)
            self.assertEqual(expected_at_limit, code, (limit, out[:200]))
        for size, expected in ((self.LIMIT, 0), (self.LIMIT + 1, 1)):
            goal = 'Goal: ' + self.padded('', size)
            code, out = self.verdict(plan_text([epic_text('e1', 1, [task_text('t1')]).replace('Goal: Goal of the epic.', goal)]))
            self.assertEqual(expected, code, (size, out[:200]))

    def test_the_description_is_limited_as_one_field_not_per_section(self):
        half = self.LIMIT // 2
        text = task_text('t1').replace('Why t1 exists, with `src/a.py:1-9`.', 'c' * half).replace('One outcome for t1.', 'g' * half)
        code, out = self.verdict(plan_text([epic_text('e1', 1, [text])]))
        self.assertEqual(1, code, out[:200])
        self.assertIn('exceed', out)


class BatchCountTests(Base):
    """The Taskmaster limits, counted again from the manifest text."""

    def counts(self, manifest):
        entries = steps = 0
        front = 3  # `schema`, `project`, `tickets`
        for line in manifest.split('\n'):
            if line.startswith('  - key: '):
                entries += 1; steps += 1; front += 3
            elif line.startswith('    parent: '):
                steps += 1; front += 1
            elif line.startswith('    depends_on: '):
                n = line.count('"@') + line.count('"demo-')
                steps += n; front += 1 + n
        return entries, steps, front

    def test_every_batch_respects_the_caps_and_together_they_cover_the_plan_once(self):
        tasks = []
        for i in range(1, 121):
            deps = ', '.join('t%03d' % j for j in range(max(1, i - 3), i)) if i > 1 else 'none'
            tasks.append(task_text('t%03d' % i, deps=deps))
        plan = self.write('big.md', plan_text([epic_text('e1', 1, tasks[:60]), epic_text('e2', 2, tasks[60:])]))
        out = self.work / 'out'
        mapping, covered, batches = {}, [], 0
        while True:
            args = ['emit', plan, '--out', out] + (['--map', self.work / 'map.md'] if mapping else [])
            code, stdout, err = run(*args)
            self.assertEqual(0, code, err)
            report = json.loads(stdout)
            if not report['emitted']:
                break
            batches += 1
            self.assertLess(batches, 40)
            manifest = (out / 'manifest.md').read_text()
            entries, steps, front = self.counts(manifest)
            self.assertEqual((report['entries'], report['steps']), (entries, steps))
            self.assertLessEqual(entries, 100)
            self.assertLessEqual(steps, 100)
            self.assertLessEqual(front, 1000)
            self.assertLessEqual(len(manifest) + sum(p.stat().st_size for p in (out / 'tickets').iterdir()), 10 * 1024 * 1024)
            for key in report['emitted']:
                self.assertNotIn(key, mapping)
                mapping[key] = 'demo-%03d' % (len(mapping) + 1)
            covered += report['emitted']
            # no reference to a ticket that is neither in this batch nor already created
            for ref in re.findall(r'"@([a-z0-9_-]+)"', manifest):
                self.assertIn(ref, report['emitted'])
            self.write('map.md', ''.join('%s %s\n' % item for item in mapping.items()))
            if not report['remaining']:
                break
        self.assertEqual(122, len(covered))
        self.assertEqual(len(covered), len(set(covered)))
        self.assertGreater(batches, 1)


if __name__ == '__main__':
    unittest.main()
