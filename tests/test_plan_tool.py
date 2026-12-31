"""plan_tool.py: plan checks, digest, and ticket document emission. Standard library only."""
import ast
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

BASE = Path(__file__).resolve().parents[1]
TOOL = BASE / 'templates/plan_tool.py'
FIXTURE = BASE / 'tests/fixtures/plan-tool/valid-plan.md'
spec = importlib.util.spec_from_file_location('plan_tool', TOOL)
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)

TASK_SECTION_TEXT = {
    'Context': 'Why the task exists, with `src/a.py:1-9`.',
    'Goal': 'One observable outcome.',
    'Constraints': 'In scope: `src/a.py`. Out of scope: everything else.',
    'Decisions': 'none: nothing was decided.',
    'Risks': 'A wrong edit breaks callers. Undo by reverting.',
    'Acceptance Criteria': '- [ ] The behaviour holds: `pytest -k a` passes.\n- [ ] Docs: `docs/a.md` is updated.',
    'Open Questions': 'none: nothing is open.',
    'First Steps': '1. Read the file.\n2. Change it.',
}
PLAN_SECTION_TEXT = {name: 'text for %s' % name for name in P.PLAN_SECTIONS}
PLAN_SECTION_TEXT['Open Questions'] = 'none: nothing blocks.'


def task(key, *, deps='none', area='api', kind='implement', priority='P2', title=None, sections=None,
         omit=(), order=None, header=None, tail=''):
    """Text of one task. `sections` overrides text; `omit` drops sections; `order` reorders them."""
    text = dict(TASK_SECTION_TEXT, **(sections or {}))
    lines = ['### Task %s: %s' % (key, title if title is not None else 'Outcome of %s' % key)]
    if header is None:
        header = ['Depends on: %s' % deps, 'Area: %s' % area, 'Kind: %s' % kind]
        if priority is not None:
            header.append('Priority: %s' % priority)
    lines += header
    for name in (order or P.TASK_SECTIONS):
        if name not in omit:
            lines += ['#### ' + name, text[name]]
    return '\n'.join(lines) + '\n' + tail


def epic(key, tasks, *, stage=1, name=None, goal='The goal of the epic.', acceptance='- [ ] The epic works.',
         header=None):
    if header is None:
        header = ['Stage: %s' % stage, 'Goal: %s' % goal, 'Acceptance:', acceptance]
    return '\n'.join(['## Epic %s: %s' % (key, name if name is not None else 'Epic %s' % key), *header]) + '\n\n' + '\n'.join(tasks)


FRONT = {'slug': 'demo-plan', 'status': 'draft', 'backend': 'taskmaster', 'project': 'demo', 'team': '',
         'decisions': '[D-001]'}


def plan(epics=None, *, front=None, plan_sections=None, omit=(), order=None, before='', raw_front=None):
    fields = dict(FRONT, **(front or {}))
    head = raw_front if raw_front is not None else ['%s: %s' % (k, v) for k, v in fields.items() if v is not None]
    text = dict(PLAN_SECTION_TEXT, **(plan_sections or {}))
    out = ['---', *head, '---', before + ('' if not before else '')]
    for name in (order or P.PLAN_SECTIONS):
        if name not in omit:
            out += ['## ' + name, text[name]]
    if epics is None:
        epics = [epic('e1', [task('t1')])]
    return '\n'.join(out) + '\n\n' + '\n'.join(epics)


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='pt-')
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name).resolve()
        os.chmod(self.dir, 0o700)

    def write(self, name, text, mode=0o600):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='')
        os.chmod(path, mode)
        return path

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = P.main([str(a) for a in argv])
            except SystemExit as exc:   # argparse usage errors
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def check(self, text, name='plan.md'):
        return self.run_main('check', self.write(name, text))

    def findings(self, text):
        code, out, err = self.check(text)
        self.assertEqual(1, code, (out, err))
        return out

    def assert_finding(self, text, *fragments):
        out = self.findings(text)
        for fragment in fragments:
            self.assertIn(fragment, out)
        return out

    def emit(self, text, *extra, out='out', name='plan.md'):
        code, stdout, stderr = self.run_main('emit', self.write(name, text), '--out', self.dir / out, *extra)
        return code, stdout, stderr

    def tree(self, root):
        result = {}
        for path in sorted(Path(root).rglob('*')):
            key = str(path.relative_to(root))
            result[key] = ('link', os.readlink(path)) if path.is_symlink() else path.read_bytes() if path.is_file() else None
        return result


# ---- the plan format ----------------------------------------------------------------------------

class ValidPlanTests(Base):
    def test_fixture_plan_passes_through_the_command_line(self):
        proc = subprocess.run([sys.executable, '-I', str(TOOL), 'check', str(FIXTURE)], capture_output=True, text=True,
                              env=dict(os.environ, APPORT_REPORT_DIR=str(self.dir)))
        self.assertEqual((0, 'ok: payments-retry: 2 epics, 3 tasks\n', ''), (proc.returncode, proc.stdout, proc.stderr))

    def test_minimal_generated_plan_passes(self):
        self.assertEqual(0, self.check(plan())[0])

    def test_priority_is_optional_and_defaults_to_p2(self):
        text = plan([epic('e1', [task('t1', priority=None)])])
        parsed, findings = P.analyse(text)
        self.assertEqual([], findings)
        self.assertEqual('P2', parsed.tasks[0].priority)

    def test_every_valid_kind_and_priority_is_accepted(self):
        tasks = [task('k-%s' % kind, kind=kind, priority='P%d' % (i % 5),
                      sections={'Acceptance Criteria': TASK_SECTION_TEXT['Acceptance Criteria']})
                 for i, kind in enumerate(P.KINDS)]
        self.assertEqual(0, self.check(plan([epic('e1', tasks)]))[0])

    def test_headings_inside_code_fences_are_content(self):
        fenced = '```\n## Epic fake: Fake\n### Task fake: Fake\n#### Context\n# comment\n```\n~~~~\n## Stages\n~~~~'
        text = plan([epic('e1', [task('t1', sections={'Context': fenced})])], plan_sections={'Risks': fenced})
        parsed, findings = P.analyse(text)
        self.assertEqual([], findings)
        self.assertEqual(['e1'], [e.key for e in parsed.epics])
        self.assertEqual(fenced, parsed.tasks[0].sections['Context'][1])

    def test_sub_headings_inside_plan_sections_are_content(self):
        text = plan(plan_sections={'Context': 'intro\n### Background\nmore\n#### Deeper\n##### Deepest'})
        self.assertEqual(0, self.check(text)[0])

    def test_deep_headings_inside_task_sections_are_content(self):
        text = plan([epic('e1', [task('t1', sections={'Context': 'x\n##### Note\n###### Smaller'})])])
        self.assertEqual(0, self.check(text)[0])

    def test_dependency_on_same_or_earlier_stage_is_allowed(self):
        text = plan([epic('e1', [task('a'), task('b', deps='a')], stage=1),
                     epic('e2', [task('c', deps='a, b'), task('d', deps='c')], stage=2),
                     epic('e3', [task('e', deps='d, a')], stage=2)])
        self.assertEqual(0, self.check(text)[0])

    def test_dependency_to_a_later_epic_in_the_same_stage_is_allowed(self):
        text = plan([epic('e1', [task('a', deps='b')], stage=1), epic('e2', [task('b')], stage=1)])
        self.assertEqual(0, self.check(text)[0])

    def test_blocking_question_with_a_decision_dependency_passes(self):
        text = plan([epic('e1', [task('d', kind='decision'),
                                 task('t', deps='d', sections={'Open Questions': '[blocking] Which store? Recommendation: A.'})])])
        self.assertEqual(0, self.check(text)[0])

    def test_non_blocking_and_fenced_blocking_marks_are_fine(self):
        text = plan([epic('e1', [task('t', sections={'Open Questions': '[non-blocking] Maybe? Recommendation: no.\n```\n[blocking] in code\n```'})])])
        self.assertEqual(0, self.check(text)[0])

    def test_decision_task_may_hold_its_own_blocking_question(self):
        text = plan([epic('e1', [task('d', kind='decision', sections={'Open Questions': '[blocking] The owner must pick.'})])])
        self.assertEqual(0, self.check(text)[0])

    def test_docs_item_is_not_needed_for_other_kinds(self):
        criteria = '- [ ] one\n- [ ] two'
        tasks = [task('k-%s' % kind, kind=kind, sections={'Acceptance Criteria': criteria})
                 for kind in ('docs', 'investigate', 'decision')]
        self.assertEqual(0, self.check(plan([epic('e1', tasks)]))[0])

    def test_checked_boxes_and_alternative_bullets_count(self):
        criteria = '* [x] one\n+ [X] two\n- [ ] Docs: `docs/a.md`'
        self.assertEqual(0, self.check(plan([epic('e1', [task('t', sections={'Acceptance Criteria': criteria})])]))[0])

    def test_epic_with_the_checklist_on_the_label_line(self):
        text = plan([epic('e1', [task('t')], header=['Stage: 1', 'Goal: g', 'Acceptance: - [ ] one'])])
        self.assertEqual(0, self.check(text)[0])


class MissingPartTests(Base):
    def test_every_plan_heading_is_required(self):
        for name in P.PLAN_SECTIONS:
            with self.subTest(heading=name):
                self.assert_finding(plan(omit=(name,)), 'plan section `## %s` is missing' % name)

    def test_every_task_heading_is_required(self):
        for name in P.TASK_SECTIONS:
            with self.subTest(heading=name):
                out = self.findings(plan([epic('e1', [task('t1', omit=(name,))])]))
                self.assertIn("section `#### %s` is missing" % name, out)

    def test_every_task_header_field_but_priority_is_required(self):
        for label in ('Depends on', 'Area', 'Kind'):
            with self.subTest(field=label):
                header = [h for h in ['Depends on: none', 'Area: api', 'Kind: implement'] if not h.startswith(label)]
                self.assert_finding(plan([epic('e1', [task('t1', header=header)])]), '`%s:` is missing' % label)

    def test_epic_fields_are_required(self):
        self.assert_finding(plan([epic('e1', [task('t1')], header=['Goal: g', 'Acceptance:', '- [ ] x'])]), '`Stage:` must be a positive integer')
        self.assert_finding(plan([epic('e1', [task('t1')], header=['Stage: 1', 'Acceptance:', '- [ ] x'])]), '`Goal:` is missing')
        self.assert_finding(plan([epic('e1', [task('t1')], header=['Stage: 1', 'Goal: g'])]), '`Acceptance:` needs at least one checkbox')
        self.assert_finding(plan([epic('e1', [task('t1')], header=['Stage: 1', 'Goal: g', 'Acceptance:', 'no boxes here'])]),
                            '`Acceptance:` needs at least one checkbox')

    def test_empty_sections_are_findings(self):
        self.assert_finding(plan(plan_sections={'Risks': ''}), 'plan section `## Risks` is empty')
        self.assert_finding(plan([epic('e1', [task('t1', sections={'Risks': '\n  \n'})])]), "section `Risks` is empty")

    def test_plan_without_epics(self):
        self.assert_finding(plan([]), 'the plan has no epic')

    def test_wrong_heading_case_is_not_the_heading(self):
        text = plan([epic('e1', [task('t1').replace('#### Context', '#### context')])])
        self.assert_finding(text, 'unexpected level-4 heading "context"', "section `#### Context` is missing")


class StructureFindingTests(Base):
    def test_duplicate_and_out_of_order_sections(self):
        self.assert_finding(plan(order=list(P.PLAN_SECTIONS) + ['Goal']), 'plan section `Goal` appears more than once')
        swapped = list(P.PLAN_SECTIONS)
        swapped[0], swapped[1] = swapped[1], swapped[0]
        self.assert_finding(plan(order=swapped), 'plan sections are out of order')
        order = list(P.TASK_SECTIONS)
        order[2], order[3] = order[3], order[2]
        self.assert_finding(plan([epic('e1', [task('t1', order=order)])]), 'sections are out of order')
        self.assert_finding(plan([epic('e1', [task('t1', order=list(P.TASK_SECTIONS) + ['Risks'])])]), 'section `#### Risks` appears more than once')

    def test_write_paths_is_refused_as_heading_and_as_header_field(self):
        self.assert_finding(plan([epic('e1', [task('t1', tail='#### Write paths\n- src/\n')])]), 'unexpected level-4 heading "Write paths"')
        header = ['Depends on: none', 'Area: api', 'Kind: implement', 'Write paths: src/']
        self.assert_finding(plan([epic('e1', [task('t1', header=header)])]), 'unexpected text "Write paths: src/"')

    def test_unexpected_headings(self):
        self.assert_finding(plan([epic('e1', [task('t1')])]) + '\n## Notes\nx\n', 'unexpected level-2 heading "Notes"')
        self.assert_finding(plan([epic('e1', [task('t1')])]).replace('## Epic e1', '# Title\n\n## Epic e1'), 'level-1 heading "Title"')
        self.assert_finding(plan([epic('e1', [task('t1')], header=['Stage: 1', 'Goal: g', 'Acceptance:', '- [ ] x', '### Misc'])]),
                            'unexpected level-3 heading "Misc" inside an epic')
        self.assert_finding(plan([epic('e1', [task('t1')], header=['#### Context', 'Stage: 1', 'Goal: g', 'Acceptance:', '- [ ] x'])]),
                            'unexpected level-4 heading "Context" outside a task')

    def test_task_outside_an_epic_and_plan_section_after_an_epic(self):
        self.assert_finding(plan(plan_sections={'Stages': '1. one\n### Task x: T'}), 'task "Task x: T" is outside any epic')
        self.assert_finding(plan() + '\n## Validation\nagain\n', 'comes after an epic')

    def test_text_before_the_first_section(self):
        self.assert_finding(plan(before='Some preface'), 'text before the first section')

    def test_unclosed_code_fence(self):
        self.assert_finding(plan([epic('e1', [task('t1', sections={'Context': '```\nnever closed'})])]),
                            'a code fence is opened here and never closed')

    def test_stray_text_in_a_task_or_epic_header(self):
        header = ['Depends on: none', 'Area: api', 'Kind: implement', 'free text']
        self.assert_finding(plan([epic('e1', [task('t1', header=header)])]), 'unexpected text "free text"')
        self.assert_finding(plan([epic('e1', [task('t1')], header=['stray', 'Stage: 1', 'Goal: g', 'Acceptance:', '- [ ] x'])]),
                            'unexpected text "stray"')

    def test_repeated_header_field(self):
        header = ['Depends on: none', 'Area: api', 'Area: db', 'Kind: implement']
        self.assert_finding(plan([epic('e1', [task('t1', header=header)])]), '`Area:` appears more than once')

    def test_invalid_header_values(self):
        self.assert_finding(plan([epic('e1', [task('t1', kind='chore')])]), 'kind "chore" must be one of')
        self.assert_finding(plan([epic('e1', [task('t1', priority='P5')])]), 'priority "P5" must be P0 to P4')
        self.assert_finding(plan([epic('e1', [task('t1', priority='high')])]), 'priority "high"')
        self.assert_finding(plan([epic('e1', [task('t1', area='Api')])]), 'area "Api" must match')
        self.assert_finding(plan([epic('e1', [task('t1', area='a' * 65)])]), 'must match')

    def test_invalid_stage_values(self):
        for value in ('0', '-1', 'one', '1.5', '10000', '', '1 2'):
            with self.subTest(stage=value):
                self.assert_finding(plan([epic('e1', [task('t1')], stage=value)]), '`Stage:` must be a positive integer')

    def test_too_many_tickets(self):
        with mock.patch.object(P, 'MAX_TICKETS', 3):
            self.assert_finding(plan([epic('e1', [task('a'), task('b'), task('c')])]), 'the limit is 3')


class KeyTests(Base):
    def test_duplicate_keys_in_every_combination(self):
        self.assert_finding(plan([epic('e1', [task('t'), task('t')])]), 'duplicate key "t"')
        self.assert_finding(plan([epic('e1', [task('t')]), epic('e1', [task('u')])]), 'duplicate key "e1"')
        self.assert_finding(plan([epic('e1', [task('e1')])]), 'duplicate key "e1"')
        self.assert_finding(plan([epic('e1', [task('a')]), epic('e2', [task('a')])]), 'duplicate key "a"')

    def test_key_grammar(self):
        for key in ('Upper', '-lead', '_lead', 'a.b', 'a' * 65, 'a/b', 'a b'):
            with self.subTest(key=key):
                text = plan([epic('e1', [task(key)])])
                out = self.findings(text)
                self.assertTrue('must match [a-z0-9][a-z0-9_-]{0,63}' in out or 'unexpected level-3 heading' in out, out)
        for key in ('a', '0', 'a_b-c9', 'a' * 64):
            with self.subTest(key=key):
                self.assertEqual(0, self.check(plan([epic('e1', [task(key)])]))[0])

    def test_epic_key_grammar(self):
        self.assert_finding(plan([epic('E1', [task('t1')])]), 'epic key "E1" must match')

    def test_titles(self):
        self.assert_finding(plan([epic('e1', [task('t', title='x' * 201)])]), 'longer than 200 characters')
        self.assertEqual(0, self.check(plan([epic('e1', [task('t', title='x' * 200)])]))[0])
        # Invisible characters never reach this rule through a file (they are refused on reading, see
        # InvisibleCharacterTests); it stays as a second line of defence for a caller that hands over text directly.
        for title, fragment in (('zero\u200bwidth', 'invisible or control character (U+200B)'), ('line\u2028sep', 'U+2028')):
            _, findings = P.analyse(plan([epic('e1', [task('t', title=title)])]))
            self.assertTrue(any(fragment in message for _, message in findings), title)
        _, findings = P.analyse(plan([epic('e1', [task('t')], name='\u200b\u3164')]))
        self.assertTrue(any('is blank' in message for _, message in findings))
        self.assert_finding(plan([epic('e1', [task('t')], name='')]), 'unexpected level-2 heading')
        self.assertEqual(0, self.check(plan([epic('e1', [task('t', title='family \U0001f468\u200d\U0001f469 \U0001f600')])]))[0])


class FrontMatterTests(Base):
    def test_front_matter_errors(self):
        self.assert_finding('## Context\nx\n', 'must start with a front-matter line')
        self.assert_finding('---\nslug: a\nstatus: draft\nbackend: taskmaster\n## Context\n', 'no closing `---`')
        self.assert_finding(plan(front={'slug': None}), 'missing `slug`')
        self.assert_finding(plan(front={'status': None}), 'missing `status`')
        self.assert_finding(plan(front={'backend': None}), 'missing `backend`')
        self.assert_finding(plan(front={'colour': 'red'}), 'unknown or malformed front-matter line "colour: red"')
        self.assert_finding(plan(raw_front=['slug: a', 'slug: b', 'status: draft', 'backend: taskmaster']), 'duplicate front-matter key `slug`')
        self.assert_finding(plan(raw_front=['slug: a', 'status: draft', 'backend: taskmaster', '# comment']), 'malformed front-matter line')

    def test_front_matter_values(self):
        for slug in ('Bad', '-a', 'a_b', 'a' * 65, 'a b'):
            with self.subTest(slug=slug):
                self.assert_finding(plan(front={'slug': slug}), '`slug` must match')
        self.assert_finding(plan(front={'status': 'done'}), '`status` must be one of')
        self.assert_finding(plan(front={'backend': 'beads'}), '`backend` must be one of')
        self.assert_finding(plan(front={'project': 'Has Space'}), '`project` must be a Taskmaster project key')
        self.assert_finding(plan(front={'project': '"quoted"'}), 'plain text without quotes')
        self.assert_finding(plan(front={'decisions': 'D-001'}), 'must be a list')
        self.assert_finding(plan(front={'decisions': '[D-1]'}), 'invalid or repeated ID')
        self.assert_finding(plan(front={'decisions': '[D-001, D-001]'}), 'invalid or repeated ID')
        self.assert_finding(plan(front={'team': 'x' * 201}), '`team` is longer')

    def test_valid_front_matter_variants(self):
        self.assertEqual(0, self.check(plan(front={'decisions': '[]', 'project': ''}))[0])     # a draft has no project yet
        self.assertEqual(0, self.check(plan(front={'decisions': '[D-001,D-002 , D-1234]'}))[0])
        self.assertEqual(0, self.check(plan(front={'backend': 'linear', 'project': 'Payments Platform, v2', 'team': 'ENG'}))[0])
        for status in P.STATUSES:
            self.assertEqual(0, self.check(plan(front={'status': status}))[0])


class DependencyTests(Base):
    def test_unknown_epic_and_self_dependencies(self):
        self.assert_finding(plan([epic('e1', [task('a', deps='nope')])]), 'depends on "nope", which is not a task')
        self.assert_finding(plan([epic('e1', [task('a')]), epic('e2', [task('b', deps='e1')])]), 'depends on "e1", which is an epic')
        self.assert_finding(plan([epic('e1', [task('a', deps='a')])]), 'task "a" depends on itself')

    def test_malformed_dependency_lists(self):
        for value in ('a,', ',a', 'A', 'a b', 'none, a', 'None'):
            with self.subTest(value=value):
                self.assert_finding(plan([epic('e1', [task('a'), task('b', deps=value)])]), '`Depends on:` must be `none` or comma-separated task keys')
        self.assert_finding(plan([epic('e1', [task('a'), task('b', deps='a, a')])]), '`Depends on:` repeats a key')

    def test_cycles(self):
        two = plan([epic('e1', [task('a', deps='b'), task('b', deps='a')])])
        out = self.findings(two)
        self.assertRegex(out, r'dependency cycle: "(a" -> "b|b" -> "a)" -> "[ab]"')
        three = plan([epic('e1', [task('a', deps='c'), task('b', deps='a'), task('c', deps='b')])])
        self.assert_finding(three, 'dependency cycle')
        across = plan([epic('e1', [task('a', deps='b')]), epic('e2', [task('b', deps='a')])])
        self.assert_finding(across, 'dependency cycle')

    def test_long_dependency_chain_does_not_recurse(self):
        tasks = [task('t%d' % i, deps='none' if i == 0 else 't%d' % (i - 1)) for i in range(400)]
        self.assertEqual(0, self.check(plan([epic('e1', tasks)]))[0])
        tasks[0] = task('t0', deps='t399')
        self.assert_finding(plan([epic('e1', tasks)]), 'dependency cycle')

    def test_later_stage_dependency(self):
        text = plan([epic('e1', [task('early', deps='late')], stage=1), epic('e2', [task('late')], stage=2)])
        self.assert_finding(text, 'task "early" (stage 1) depends on "late" (stage 2), a later stage')


class AcceptanceAndQuestionTests(Base):
    def test_needs_two_checkboxes(self):
        for criteria in ('- [ ] only one', 'no boxes', '```\n- [ ] a\n- [ ] b\n```', '- [ ]no space\n- [ ]again'):
            with self.subTest(criteria=criteria):
                self.assert_finding(plan([epic('e1', [task('t', kind='docs', sections={'Acceptance Criteria': criteria})])]),
                                    'needs at least two checkbox items')

    def test_docs_item_is_required_for_implement_and_test(self):
        for kind in ('implement', 'test'):
            with self.subTest(kind=kind):
                text = plan([epic('e1', [task('t', kind=kind, sections={'Acceptance Criteria': '- [ ] one\n- [ ] two'})])])
                self.assert_finding(text, 'an %s task needs a checkbox item starting `Docs:`' % kind)
        text = plan([epic('e1', [task('t', sections={'Acceptance Criteria': '- [ ] one\n- [ ] two: Docs: x'})])])
        self.assert_finding(text, 'starting `Docs:`')
        text = plan([epic('e1', [task('t', sections={'Acceptance Criteria': '- [ ] one\n- [ ] two\n```\n- [ ] Docs: x\n```'})])])
        self.assert_finding(text, 'starting `Docs:`')

    def test_blocking_question_needs_a_decision_dependency(self):
        question = {'Open Questions': '[blocking] Which store? Recommendation: A.'}
        self.assert_finding(plan([epic('e1', [task('t', sections=question)])]),
                            'task "t" has a [blocking] question but depends on no decision task')
        self.assert_finding(plan([epic('e1', [task('x'), task('t', deps='x', sections=question)])]), 'depends on no decision task')
        self.assert_finding(plan([epic('e1', [task('d', kind='decision'), task('t', sections=question)])]), 'depends on no decision task')
        self.assert_finding(plan([epic('e1', [task('t', kind='docs', sections=dict(question, **{'Acceptance Criteria': '- [ ] a\n- [ ] b'}))])]),
                            'depends on no decision task')
        mixed = {'Open Questions': '[non-blocking] a\n[Blocking] b'}
        self.assert_finding(plan([epic('e1', [task('t', sections=mixed)])]), 'depends on no decision task')

    def test_plan_level_blocking_question_is_unanswered(self):
        self.assert_finding(plan(plan_sections={'Open Questions': '[blocking] Which backend? Recommendation: taskmaster.'}),
                            'plan-level Open Questions holds a [blocking] question')


# ---- the digest ---------------------------------------------------------------------------------

class DigestTests(Base):
    def digest(self, text):
        code, out, err = self.run_main('digest', self.write('d.md', text))
        self.assertEqual((0, ''), (code, err), out)
        self.assertRegex(out, r'^[0-9a-f]{64}\n$')
        return out.strip()

    def test_digest_ignores_only_status(self):
        base = self.digest(plan())
        self.assertEqual(base, self.digest(plan(front={'status': 'approved'})))
        self.assertEqual(base, self.digest(plan(front={'status': 'reviewed'})))
        for change in ({'backend': 'linear'}, {'project': 'other'}, {'team': 'ENG'}, {'slug': 'other-plan'}, {'decisions': '[D-001, D-002]'},
                       {'decisions': '[]'}):
            with self.subTest(change=change):
                self.assertNotEqual(base, self.digest(plan(front=change)))

    def test_digest_covers_the_whole_body(self):
        base = self.digest(plan())
        self.assertNotEqual(base, self.digest(plan(plan_sections={'Goal': 'a different goal'})))
        self.assertNotEqual(base, self.digest(plan([epic('e1', [task('t1', sections={'Risks': 'changed'})])])))
        self.assertNotEqual(base, self.digest(plan() + ' '))
        self.assertNotEqual(base, self.digest(plan() + '\n'))
        self.assertNotEqual(base, self.digest(plan([epic('e1', [task('t1', priority='P3')])])))

    def test_digest_is_stable_and_independent_of_front_matter_spelling(self):
        self.assertEqual(self.digest(plan()), self.digest(plan()))
        a = self.digest(plan(front={'decisions': '[D-001,D-002]'}))
        b = self.digest(plan(front={'decisions': '[ D-001 , D-002 ]'}))
        self.assertEqual(a, b)
        reordered = plan(raw_front=['decisions: [D-001]', 'team:', 'project: demo', 'backend: taskmaster', 'status: draft', 'slug: demo-plan'])
        self.assertEqual(self.digest(plan()), self.digest(reordered))

    def test_digest_matches_the_documented_construction(self):
        text = plan()
        parsed, _ = P.parse_plan(text)
        canonical = json.dumps({'fields': {'backend': 'taskmaster', 'decisions': ['D-001'], 'project': 'demo', 'slug': 'demo-plan', 'team': ''},
                                'body': parsed.body}, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        self.assertEqual(hashlib.sha256(b'tokenmiser-plan-digest/1\n' + canonical.encode()).hexdigest(), self.digest(text))
        self.assertEqual(parsed.body, text.split('\n---\n', 1)[1])

    def test_digest_works_on_a_plan_with_content_findings_but_not_a_broken_front_matter(self):
        self.digest(plan(omit=('Goal',)))
        code, out, _ = self.run_main('digest', self.write('d.md', 'no front matter'))
        self.assertEqual(1, code)
        self.assertIn('front-matter', out)


# ---- unsafe input -------------------------------------------------------------------------------

class UnsafeInputTests(Base):
    def assert_refused(self, *argv, fragment=''):
        code, out, err = self.run_main(*argv)
        self.assertEqual(2, code, (out, err))
        self.assertTrue(err.startswith('error: '), err)
        self.assertIn(fragment, err)
        self.assertEqual('', out)
        return err

    def test_symlink_plan_is_refused(self):
        real = self.write('real.md', plan())
        link = self.dir / 'link.md'
        link.symlink_to(real)
        for command in (('check', link), ('digest', link), ('emit', link, '--out', self.dir / 'o')):
            self.assert_refused(*command, fragment='cannot open')
        self.assertFalse((self.dir / 'o').exists())

    def test_symlink_in_the_directory_path_is_refused(self):
        self.write('real/plan.md', plan())
        (self.dir / 'alias').symlink_to(self.dir / 'real')
        self.assert_refused('check', self.dir / 'alias/plan.md', fragment='not a plain directory')

    def test_dangling_symlink_directory_file_special_and_hardlink(self):
        (self.dir / 'dangling.md').symlink_to(self.dir / 'nowhere')
        self.assert_refused('check', self.dir / 'dangling.md', fragment='cannot open')
        self.assert_refused('check', self.dir / 'missing.md', fragment='cannot open')
        (self.dir / 'adir').mkdir()
        self.assert_refused('check', self.dir / 'adir', fragment='not a regular')
        os.mkfifo(self.dir / 'fifo')
        self.assert_refused('check', self.dir / 'fifo', fragment='not a regular')
        original = self.write('orig.md', plan())
        os.link(original, self.dir / 'hard.md')
        self.assert_refused('check', self.dir / 'hard.md', fragment='singly linked')

    def test_oversized_plan_is_refused_at_the_real_limit_and_at_a_small_one(self):
        edge = self.dir / 'edge.md'
        edge.write_bytes(b'x' * (P.MAX_PLAN_BYTES + 1))
        self.assert_refused('check', edge, fragment='larger than')
        with mock.patch.object(P, 'MAX_PLAN_BYTES', 100):
            text = plan()
            self.assertGreater(len(text), 100)
            self.assert_refused('check', self.write('big.md', text), fragment='larger than 100 bytes')
        exact = self.dir / 'exact.md'
        exact.write_bytes(b'-' * P.MAX_PLAN_BYTES)
        code, _, err = self.run_main('check', exact)
        self.assertEqual(1, code, err)   # read in full, then judged: no front matter

    def test_more_than_100000_lines_is_refused_straight_after_decoding(self):
        self.assertEqual(100000, P.MAX_LINES)
        limit = self.dir / 'limit.md'
        limit.write_bytes(b'\n' * 100000)                       # exactly 100,000 lines: read, then judged (no front matter)
        code, out, err = self.run_main('check', limit)
        self.assertEqual(1, code, err)
        over = self.dir / 'over.md'
        over.write_bytes(b'\n' * 100001)
        for command in ('check', 'digest'):
            self.assert_refused(command, over, fragment='100000 lines')
        self.assert_refused('emit', over, '--out', self.dir / 'o', fragment='100000 lines')
        self.assertFalse((self.dir / 'o').exists())
        unterminated = self.dir / 'unterminated.md'
        unterminated.write_bytes(b'\n' * 100000 + b'x')           # a last line without a newline still counts
        self.assert_refused('check', unterminated, fragment='100000 lines')
        terminated = self.dir / 'terminated.md'
        terminated.write_bytes(b'x\n' * 100000)                  # 100,000 lines, each ended: not over the limit
        self.assertEqual(1, self.run_main('check', terminated)[0])
        self.assertEqual('', P.decode_plan_text(b''))
        with self.assertRaises(P.UnsafeInput):
            P.decode_plan_text(b'\n' * 100001)

    def test_a_maximum_size_file_of_newlines_does_not_allocate_per_line(self):
        import tracemalloc
        big = self.dir / 'newlines.md'
        big.write_bytes(b'\n' * P.MAX_PLAN_BYTES)
        tracemalloc.start()
        try:
            code, out, err = self.run_main('check', big)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertEqual(2, code, err)
        self.assertIn('100000 lines', err)
        self.assertLess(peak, 32 * 1024 * 1024, 'peak %d bytes' % peak)

    def test_the_line_limit_also_applies_to_the_map_file(self):
        self.write('map.md', 'e1 demo-1\n' + '\n' * 100000)
        code, out, err = self.run_main('emit', self.write('p.md', plan()), '--out', self.dir / 'o', '--map', self.dir / 'map.md')
        self.assertEqual(2, code, (out, err))
        self.assertIn('100000 lines', err)
        self.assertFalse((self.dir / 'o').exists())

    def test_bad_bytes_are_invalid_input(self):
        cases = {'utf8': b'---\n\xff\xfe\n', 'nul': plan().encode().replace(b'text', b'te\x00xt', 1), 'cr': plan().replace('\n', '\r\n').encode(),
                 'escape': plan().replace('text', 'te\x1bxt', 1).encode(), 'c1': plan().replace('text', 'te\u0085xt', 1).encode(),
                 'bidi': plan().replace('text', 'te\u202ext', 1).encode(), 'nonchar': plan().replace('text', 'te\ufffexT', 1).encode(),
                 'nonchar-plane': plan().replace('text', 'te\U0001ffffxt', 1).encode(), 'del': plan().replace('text', 'te\x7fxt', 1).encode()}
        for name, raw in cases.items():
            with self.subTest(case=name):
                path = self.dir / (name + '.md')
                path.write_bytes(raw)
                for command in ('check', 'digest'):
                    self.assert_refused(command, path)

    def test_tab_and_lf_and_ordinary_unicode_are_accepted(self):
        text = plan(plan_sections={'Context': 'tab\there \u00e9 \u65e5\u672c\u8a9e \U0001f600 \u00a0'})
        self.assertEqual(0, self.check(text)[0])

    def test_path_arguments(self):
        self.assert_refused('check', '', fragment='invalid path')
        self.assert_refused('check', 'a/../plan.md', fragment='invalid path')
        self.assert_refused('check', 'dir/', fragment='')
        plan_path = self.write('p.md', plan())
        self.assert_refused('emit', plan_path, '--out', 'x/../y', fragment='may not contain ..')

    def test_unreadable_plan_is_an_error_not_a_traceback(self):
        path = self.write('locked.md', plan(), mode=0o000)
        if os.access(path, os.R_OK):
            self.skipTest('the process can read a mode-000 file (running as root)')
        self.assert_refused('check', path, fragment='cannot open')

    def test_command_line_misuse_exits_2_with_no_traceback(self):
        for argv in ([], ['check'], ['emit', 'p.md'], ['unknown'], ['check', 'a', 'b'], ['emit', 'p.md', '--out']):
            with self.subTest(argv=argv):
                proc = subprocess.run([sys.executable, '-I', str(TOOL), *argv], capture_output=True, text=True,
                                      env=dict(os.environ, APPORT_REPORT_DIR=str(self.dir)))
                self.assertEqual(2, proc.returncode)
                self.assertNotIn('Traceback', proc.stderr)

    def test_failures_through_the_command_line_have_no_traceback(self):
        proc = subprocess.run([sys.executable, '-I', str(TOOL), 'check', str(self.dir / 'absent.md')], capture_output=True, text=True,
                              env=dict(os.environ, APPORT_REPORT_DIR=str(self.dir)))
        self.assertEqual(2, proc.returncode)
        self.assertTrue(proc.stderr.startswith('error: '))
        self.assertNotIn('Traceback', proc.stderr)

    def test_findings_are_capped_in_the_listing(self):
        tasks = [task('t%d' % i, kind='chore') for i in range(150)]
        code, out, _ = self.check(plan([epic('e1', tasks)]))
        self.assertEqual(1, code)
        self.assertIn('more findings', out)
        self.assertLessEqual(out.count('\n'), P.MAX_FINDINGS_SHOWN + 1)

    def test_hostile_inputs_are_handled_in_bounded_time(self):
        long_line = 'x' * 200_000
        many_spaces = '#### Context' + ' ' * 300_000 + 'y'
        text = plan([epic('e1', [task('t1', sections={'Context': long_line + '\n' + many_spaces})])])
        self.assertEqual(1, self.check(text)[0])
        self.assertEqual(1, self.check(plan([epic('e1', [task('t1', title=' ' * 300_000 + 'x')])]))[0])
        deep = '\n'.join('#' * 7 + ' deep %d' % i for i in range(20000))
        self.assertEqual(0, self.check(plan(plan_sections={'Context': deep}))[0])


# ---- emit ---------------------------------------------------------------------------------------

NASTY = {
    'Context': ('Line with trailing spaces   \n    first indented line kept\n```text\n#### Context\n## Epic fake: Fake\n### Task fake: Fake\n---\n```\n'
                '~~~~\ntilde ``` inner\n~~~~\nUnicode: \u00fcn\u00ef, \u65e5\u672c\u8a9e, \U0001f600, tab\there, "quotes", back\\slash, nbsp\u00a0.'),
    'Goal': 'Goal with `code`, a colon: here, a #hash, and --- dashes.',
    'Constraints': '- bullet\n\n\n- bullet after two blank lines\n\n    indented block',
    'Decisions': 'D-001: "quoted" decision.',
    'Risks': '> quote\n| a | b |\n|---|---|\n| 1 | 2 |',
    'Acceptance Criteria': '- [ ] First: `pytest -k "a b"` passes.\n- [x] Second with \\ backslash, "quotes", tab\t, and a \\u2028 escape-like text inside.\n'
                           '- [ ] Docs: `docs/a.md` and \U0001f600 emoji.',
    'Open Questions': '[non-blocking] Why? Recommendation: because.',
    'First Steps': '1. One.\n2. Two.\n3. Three.',
}
NASTY_TITLE = 'Title: with "quotes", a \\ backslash, #hash and \u00fcn\u00ef \U0001f600'


def decode_scalar(text):
    """Independent decoder: the emitted scalars are JSON strings."""
    return json.loads(text)


def split_document(raw):
    """(front-matter dict, body) of an emitted ticket document, decoded without the tool."""
    text = raw.decode('utf-8')
    assert text.startswith('---\n'), text[:40]
    front, body = text[4:].split('\n---\n', 1)
    fields = {}
    for line in front.split('\n'):
        key, value = line.split(': ', 1)
        fields[key] = json.loads(value)
    return fields, body


def parse_manifest(raw):
    """Independent manifest reader for the layout the tool writes."""
    text = raw.decode('utf-8')
    head, rest = text.split('\ntickets:\n', 1)
    top = dict(line.split(': ', 1) for line in head.split('\n')[1:])
    entries = []
    for line in rest.rstrip('\n').split('\n'):
        if line == '---':
            break
        if line.startswith('  - '):
            entries.append({})
            line = line[4:]
        key, value = line.strip().split(': ', 1)
        entries[-1][key] = json.loads(value)
    return {k: json.loads(v) for k, v in top.items()}, entries


def expected_body(task_sections):
    return '\n\n'.join('#### %s\n%s' % (n, task_sections[n]) for n in P.TASK_SECTIONS if n != 'Acceptance Criteria') + '\n'


class EmitTests(Base):
    def emitted(self, text, *extra, **kw):
        code, out, err = self.emit(text, *extra, **kw)
        self.assertEqual((0, ''), (code, err), out)
        return json.loads(out)

    def test_round_trip_of_every_section_unchanged(self):
        text = plan([epic('e1', [task('first', title=NASTY_TITLE, sections=NASTY, priority='P0', area='ar-ea_9', kind='test'),
                                 task('second', deps='first', kind='docs', sections=dict(NASTY, **{'Acceptance Criteria': '- [ ] a\n- [ ] b'}))],
                          goal='Goal text, one paragraph "quoted": here.\nSecond line of it.', acceptance='- [ ] A\n- [x] B "two"')])
        report = self.emitted(text)
        self.assertEqual(['e1', 'first', 'second'], report['emitted'])
        out = self.dir / 'out'
        fields, body = split_document((out / 'tickets/first.md').read_bytes())
        self.assertEqual({'schema': 'taskmaster.ticket.create/v1', 'title': NASTY_TITLE, 'type': 'task', 'priority': 'P0',
                          'labels': ['plan-demo-plan', 'stage-1', 'area-ar-ea_9', 'kind-test'], 'spec_id': 'demo-plan/first',
                          'acceptance_criteria': NASTY['Acceptance Criteria']}, fields)
        self.assertEqual(['schema', 'title', 'type', 'priority', 'labels', 'spec_id', 'acceptance_criteria'], list(fields))
        self.assertEqual(expected_body(NASTY), body)
        fields, body = split_document((out / 'tickets/second.md').read_bytes())
        self.assertEqual('- [ ] a\n- [ ] b', fields['acceptance_criteria'])
        self.assertEqual('P2', fields['priority'])
        fields, body = split_document((out / 'tickets/e1.md').read_bytes())
        self.assertEqual({'schema': 'taskmaster.ticket.create/v1', 'title': 'Epic e1', 'type': 'epic', 'priority': 'P2',
                          'labels': ['plan-demo-plan', 'stage-1'], 'spec_id': 'demo-plan/e1',
                          'acceptance_criteria': '- [ ] A\n- [x] B "two"'}, fields)
        self.assertEqual('Goal text, one paragraph "quoted": here.\nSecond line of it.\n', body)

    def test_blank_lines_around_a_section_are_trimmed_and_nothing_else(self):
        text = plan([epic('e1', [task('t', sections={'Context': '\n\n  indented first\nlast  \n\n\n'})])])
        self.emitted(text)
        _, body = split_document((self.dir / 'out/tickets/t.md').read_bytes())
        self.assertTrue(body.startswith('#### Context\n  indented first\nlast  \n\n#### Goal\n'), body)

    def test_fixture_plan_emits_and_documents_match_plan_text(self):
        source = FIXTURE.read_text()
        code, out, err = self.run_main('emit', FIXTURE, '--out', self.dir / 'fx')
        self.assertEqual((0, ''), (code, err), out)
        fields, body = split_document((self.dir / 'fx/tickets/replay-guard.md').read_bytes())
        self.assertEqual('payments-retry/replay-guard', fields['spec_id'])
        for line in ('`POST /payments` (`src/api/payments.py:40-88`) stores the request before it checks the key, so a retry charges twice.'
                     ' Key storage is `IdempotencyStore` (`src/store/idempotency.py:9`).',
                     'D-004: "reject replays, do not return the first response". Check the key before writing.'):
            self.assertIn(line, source)
            self.assertIn(line, body)
        self.assertNotIn('Replay returns 409', body)       # acceptance criteria live in their own field
        self.assertIn('Replay returns 409', fields['acceptance_criteria'])

    def test_manifest_layout_and_references(self):
        text = plan([epic('e1', [task('a'), task('b', deps='a')], stage=1),
                     epic('e2', [task('c', deps='a, b'), task('d', deps='none')], stage=2)])
        report = self.emitted(text)
        top, entries = parse_manifest((self.dir / 'out/manifest.md').read_bytes())
        self.assertEqual({'schema': 'taskmaster.ticket.create-many/v1', 'project': 'demo'}, top)
        self.assertEqual([{'key': 'e1', 'file': 'tickets/e1.md'}, {'key': 'e2', 'file': 'tickets/e2.md'},
                          {'key': 'a', 'file': 'tickets/a.md', 'parent': '@e1'},
                          {'key': 'b', 'file': 'tickets/b.md', 'parent': '@e1', 'depends_on': ['@a']},
                          {'key': 'c', 'file': 'tickets/c.md', 'parent': '@e2', 'depends_on': ['@a', '@b']},
                          {'key': 'd', 'file': 'tickets/d.md', 'parent': '@e2'}], entries)
        self.assertEqual(6 + 4 + 3, report['steps'])         # 6 creations, 4 parent links, 3 dependency links
        self.assertEqual(sorted(['manifest.md'] + ['tickets/%s.md' % k for k in 'e1 e2 a b c d'.split()]), report['files'])
        self.assertEqual('', (self.dir / 'out/manifest.md').read_text().split('\n---\n', 1)[1])   # a batch has no body

    def test_front_matter_entry_count_matches_the_documented_cost_model(self):
        # 3 for the manifest, then per ticket 1 + one per field, plus one per dependency list item.
        report = self.emitted(plan([epic('e1', [task('a'), task('b', deps='a')])]))
        self.assertEqual(3 + (1 + 2) + (1 + 3) + (1 + 4 + 1), report['front_matter_entries'])

    def test_epics_come_first_and_dependencies_before_dependants(self):
        tasks = [task('late', deps='early'), task('early')]
        report = self.emitted(plan([epic('e1', tasks), epic('e2', [task('x', deps='late')], stage=2)]))
        self.assertEqual(([], 5), (report['remaining'], len(report['emitted'])))
        _, entries = parse_manifest((self.dir / 'out/manifest.md').read_bytes())
        keys = [e['key'] for e in entries]
        self.assertEqual(['e1', 'e2'], keys[:2])
        seen = set()
        for entry in entries:
            for ref in [entry.get('parent'), *entry.get('depends_on', [])]:
                if ref:
                    self.assertIn(ref[1:], seen, 'forward reference %s' % ref)
            seen.add(entry['key'])

    def test_same_inputs_give_byte_identical_output(self):
        text = plan([epic('e1', [task('a', sections=NASTY, title=NASTY_TITLE), task('b', deps='a')])])
        self.emitted(text, out='one')
        self.emitted(text, out='two')
        self.assertEqual(self.tree(self.dir / 'one'), self.tree(self.dir / 'two'))
        self.emitted(text, out='one')          # again into an existing directory
        self.assertEqual(self.tree(self.dir / 'two'), self.tree(self.dir / 'one'))

    def test_modes_are_private_whatever_the_umask(self):
        for mask in (0o000, 0o022, 0o077):
            with self.subTest(umask=oct(mask)):
                old = os.umask(mask)
                try:
                    self.emitted(plan(), out='m%o/deeper' % mask)
                finally:
                    os.umask(old)
                base = self.dir / ('m%o' % mask)
                for path in (base, base / 'deeper', base / 'deeper/tickets'):
                    self.assertEqual(0o700, stat.S_IMODE(path.stat().st_mode), path)
                for path in (base / 'deeper/manifest.md', *(base / 'deeper/tickets').iterdir()):
                    self.assertEqual(0o600, stat.S_IMODE(path.stat().st_mode), path)

    def test_nothing_is_written_when_the_plan_has_findings_or_no_project(self):
        code, out, _ = self.emit(plan(omit=('Goal',)))
        self.assertEqual(1, code)
        self.assertFalse((self.dir / 'out').exists())
        code, out, _ = self.emit(plan(front={'project': ''}))
        self.assertEqual(1, code)
        self.assertIn('`project` is empty', out)
        self.assertFalse((self.dir / 'out').exists())

    def test_existing_output_directory_rules(self):
        (self.dir / 'ok').mkdir(mode=0o700)
        self.emitted(plan(), out='ok')
        (self.dir / 'open').mkdir()
        os.chmod(self.dir / 'open', 0o770)
        code, _, err = self.emit(plan(), out='open')
        self.assertEqual(2, code)
        self.assertIn('not writable by group or others', err)
        self.assertEqual([], list((self.dir / 'open').iterdir()))

    def test_output_path_symlinks_are_refused(self):
        real = self.dir / 'real'
        real.mkdir(mode=0o700)
        (self.dir / 'link').symlink_to(real)
        code, _, err = self.emit(plan(), out='link/x')
        self.assertEqual(2, code, err)
        self.assertEqual([], list(real.iterdir()))
        (real / 'sub').symlink_to(self.dir / 'elsewhere')
        (self.dir / 'elsewhere').mkdir(mode=0o700)
        code, _, err = self.emit(plan(), out='real/sub')
        self.assertEqual(2, code, err)
        self.assertEqual([], list((self.dir / 'elsewhere').iterdir()))

    def test_tickets_directory_symlink_and_foreign_entries_are_refused(self):
        out = self.dir / 'out'
        out.mkdir(mode=0o700)
        (self.dir / 'target').mkdir(mode=0o700)
        (out / 'tickets').symlink_to(self.dir / 'target')
        code, _, err = self.emit(plan())
        self.assertEqual(2, code, err)
        self.assertIn('nothing was written', err)
        self.assertEqual([], list((self.dir / 'target').iterdir()))
        self.assertEqual(['tickets'], [p.name for p in out.iterdir()])
        (out / 'tickets').unlink()
        (out / 'tickets').mkdir(mode=0o700)
        (out / 'tickets/notes.txt').write_text('mine')
        code, _, err = self.emit(plan())
        self.assertEqual(2, code, err)
        self.assertIn('not a file emit writes', err)
        self.assertEqual('mine', (out / 'tickets/notes.txt').read_text())

    def test_destination_symlink_to_a_victim_file_is_refused_and_not_followed(self):
        victim = self.write('victim.txt', 'keep me')
        out = self.dir / 'out'
        (out / 'tickets').mkdir(parents=True, mode=0o700)
        os.chmod(out, 0o700)
        (out / 'tickets/t1.md').symlink_to(victim)
        (out / 'manifest.md').symlink_to(victim)
        before = self.tree(out)
        code, _, err = self.emit(plan())
        self.assertEqual(2, code, err)
        self.assertEqual('keep me', victim.read_text())
        self.assertEqual(before, self.tree(out))
        self.assertTrue((out / 'tickets/t1.md').is_symlink() and (out / 'manifest.md').is_symlink())

    def test_reemit_removes_stale_documents_and_keeps_the_map(self):
        first = plan([epic('e1', [task('a'), task('b')])])
        self.emitted(first)
        out = self.dir / 'out'
        (out / 'map.md').write_text('e1 demo-1\n')
        os.chmod(out / 'map.md', 0o600)
        self.emitted(plan([epic('e1', [task('a')])]))
        self.assertEqual(['a.md', 'e1.md'], sorted(p.name for p in (out / 'tickets').iterdir()))
        self.assertEqual('e1 demo-1\n', (out / 'map.md').read_text())

    def test_tool_leaves_no_temporary_files(self):
        self.emitted(plan())
        self.assertEqual([], [p.name for p in (self.dir / 'out').rglob('*') if p.name.startswith('.emit-')])

    def test_leftover_temporary_files_of_a_killed_run_never_collide(self):
        out = self.dir / 'out'
        out.mkdir(mode=0o700)
        leftovers = {}
        for counter in range(40):                    # the names a killed run with this process ID would have left
            name = '.emit-%d-%d.tmp' % (os.getpid(), counter)
            leftovers[name] = 'leftover %d' % counter
            (out / name).write_text(leftovers[name])
        code, stdout, stderr = self.emit(plan())
        self.assertEqual((0, ''), (code, stderr), stdout)
        self.assertNotIn('File exists', stderr)
        self.assertEqual(leftovers, {p.name: p.read_text() for p in out.iterdir() if p.name.startswith('.emit-')})

    def test_temporary_names_are_not_repeated_between_runs_with_the_same_process_id_and_counter(self):
        real, names = os.open, []

        def spy(path, flags, *args, **kwargs):
            if isinstance(path, str) and path.startswith('.emit-'):
                names.append(path)
            return real(path, flags, *args, **kwargs)
        with mock.patch.object(P.os, 'open', spy):
            self.emitted(plan(), out='one')
            self.emitted(plan(), out='two')
        half = len(names) // 2
        self.assertGreater(half, 0)
        self.assertEqual(len(names), len(set(names)), names)
        self.assertEqual(half * 2, len(names))

    def test_a_name_that_is_taken_is_retried_not_reported(self):
        real, state = os.open, {'refused': 0}

        def taken(path, flags, *args, **kwargs):
            if isinstance(path, str) and path.startswith('.emit-') and state['refused'] < 3:
                state['refused'] += 1
                raise FileExistsError(17, 'File exists', path)
            return real(path, flags, *args, **kwargs)
        with mock.patch.object(P.os, 'open', taken):
            report = self.emitted(plan())
        self.assertEqual(3, state['refused'])
        self.assertEqual(['e1', 't1'], report['emitted'])
        self.assertEqual([], [p.name for p in (self.dir / 'out').rglob('*') if p.name.startswith('.emit-')])

    def test_a_name_that_stays_taken_is_a_clean_refusal_after_a_few_tries(self):
        real = os.open

        def taken(path, flags, *args, **kwargs):
            if isinstance(path, str) and path.startswith('.emit-'):
                raise FileExistsError(17, 'File exists', path)
            return real(path, flags, *args, **kwargs)
        with mock.patch.object(P.os, 'open', taken):
            code, _, err = self.emit(plan())
        self.assertEqual(2, code)
        self.assertTrue(err.startswith('error: '), err)

    def test_the_temporary_file_is_removed_when_writing_fails(self):
        out_fd = os.open(self.dir, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, out_fd)
        for label, patched, error in (('rename', 'rename', OSError(28, 'No space left on device')),
                                      ('fsync', 'fsync', OSError(5, 'Input/output error')),
                                      ('interrupt', 'fsync', KeyboardInterrupt())):
            with self.subTest(failing=label), mock.patch.object(P.os, patched, side_effect=error):
                with self.assertRaises(type(error)):
                    P._write_file(out_fd, out_fd, 'target.md', b'data', 7)
            self.assertEqual([], [n for n in os.listdir(self.dir) if n.startswith('.emit-')])
            self.assertFalse((self.dir / 'target.md').exists())

    def test_no_temporary_file_is_left_when_a_write_fails_halfway_through_emit(self):
        real, calls = os.rename, []

        def failing(src, dst, *args, **kwargs):
            calls.append(dst)
            if len(calls) == 3:
                raise OSError(28, 'No space left on device')
            return real(src, dst, *args, **kwargs)
        with mock.patch.object(P.os, 'rename', failing):
            code, _, err = self.emit(plan())
        self.assertEqual(2, code, err)
        self.assertEqual([], [p.name for p in (self.dir / 'out').rglob('*') if p.name.startswith('.emit-')])

    def test_yaml_front_matter_parses_to_the_same_values_when_pyyaml_is_available(self):
        try:
            import yaml
        except ImportError:
            self.skipTest('PyYAML is not installed; the JSON-based decoding above is the standard-library check')
        text = plan([epic('e1', [task('a', title=NASTY_TITLE, sections=NASTY)])])
        self.emitted(text)
        raw = (self.dir / 'out/tickets/a.md').read_bytes().decode()
        front = raw[4:].split('\n---\n', 1)[0]
        self.assertEqual(split_document(raw.encode())[0], yaml.safe_load(front))
        manifest = (self.dir / 'out/manifest.md').read_bytes().decode()
        loaded = yaml.safe_load(manifest[4:].split('\n---\n', 1)[0])
        self.assertEqual(['e1', 'a'], [t['key'] for t in loaded['tickets']])
        self.assertEqual('@e1', loaded['tickets'][1]['parent'])

    def test_reports_are_json_with_remaining_keys(self):
        report = self.emitted(plan())
        self.assertEqual({'backend', 'out', 'emitted', 'remaining', 'entries', 'steps', 'front_matter_entries', 'files'}, set(report))
        self.assertEqual([], report['remaining'])


class EmitDigestTests(Base):
    """`emit --digest HEX` recomputes the digest from the bytes it emits and writes nothing on a mismatch."""

    def digest_of(self, text, name='d.md'):
        code, out, err = self.run_main('digest', self.write(name, text))
        self.assertEqual((0, ''), (code, err), out)
        return out.strip()

    def refused(self, text, given, *extra, out='out', fragment=''):
        before = self.tree(self.dir / out) if (self.dir / out).exists() else None
        code, stdout, stderr = self.emit(text, '--digest', given, *extra, out=out)
        self.assertEqual(2, code, (stdout, stderr))
        self.assertTrue(stderr.startswith('error: '), stderr)
        self.assertIn(fragment, stderr)
        self.assertEqual('', stdout)
        self.assertEqual(before, self.tree(self.dir / out) if (self.dir / out).exists() else None)
        return stderr

    def test_a_matching_digest_emits_exactly_what_emit_without_it_emits(self):
        text = plan([epic('e1', [task('a'), task('b', deps='a')])])
        code, plain, err = self.emit(text, out='plain')
        self.assertEqual((0, ''), (code, err))
        code, checked, err = self.emit(text, '--digest', self.digest_of(text), out='checked')
        self.assertEqual((0, ''), (code, err), checked)
        self.assertEqual(json.loads(plain)['emitted'], json.loads(checked)['emitted'])
        self.assertEqual(self.tree(self.dir / 'plain'), self.tree(self.dir / 'checked'))

    def test_the_digest_is_the_one_the_digest_command_prints_and_ignores_status(self):
        approved = plan(front={'status': 'approved'})
        given = self.digest_of(plan(front={'status': 'draft'}))
        code, out, err = self.emit(approved, '--digest', given)
        self.assertEqual((0, ''), (code, err), out)

    def test_uppercase_hex_is_accepted(self):
        text = plan()
        code, out, err = self.emit(text, '--digest', self.digest_of(text).upper())
        self.assertEqual((0, ''), (code, err), out)

    def test_a_plan_edited_after_approval_is_refused_and_nothing_is_written(self):
        approved = plan()
        given = self.digest_of(approved)
        for name, changed in {'goal': plan(plan_sections={'Goal': 'a different goal'}), 'task text': plan([epic('e1', [task('t1', sections={'Risks': 'changed'})])]),
                              'project': plan(front={'project': 'other'}), 'trailing space': approved + ' '}.items():
            with self.subTest(change=name):
                err = self.refused(changed, given, out='fresh-' + name.replace(' ', '-'), fragment='digest')
                self.assertIn(given, err)
                self.assertIn(self.digest_of(changed), err)
                self.assertIn('nothing was written', err)
                self.assertFalse((self.dir / ('fresh-' + name.replace(' ', '-'))).exists())

    def test_a_mismatch_leaves_an_existing_output_directory_untouched(self):
        self.assertEqual(0, self.emit(plan(), out='kept')[0])
        before = self.tree(self.dir / 'kept')
        self.refused(plan(plan_sections={'Goal': 'changed'}), self.digest_of(plan()), out='kept', fragment='digest')
        self.assertEqual(before, self.tree(self.dir / 'kept'))

    def test_a_malformed_digest_is_invalid_input(self):
        text = plan()
        good = self.digest_of(text)
        for name, value in {'empty': '', 'short': good[:63], 'long': good + '0', 'not hex': 'z' * 64, 'spaces': ' ' + good, 'prefix': 'sha256:' + good,
                            'newline': good + '\n'}.items():
            with self.subTest(value=name):
                self.refused(text, value, out='bad-' + name.replace(' ', '-'), fragment='digest')
                self.assertFalse((self.dir / ('bad-' + name.replace(' ', '-'))).exists())

    def test_a_malformed_digest_is_refused_before_the_plan_is_read(self):
        with mock.patch.object(P, 'read_bounded', side_effect=AssertionError('the plan was read')):
            code, out, err = self.run_main('emit', self.dir / 'absent.md', '--out', self.dir / 'o', '--digest', 'abc')
        self.assertEqual(2, code, (out, err))
        self.assertIn('digest', err)

    def test_the_plan_is_read_once_and_the_digest_belongs_to_the_bytes_that_are_emitted(self):
        approved, swapped = plan([epic('e1', [task('a')])]), plan([epic('e1', [task('a', sections={'Goal': 'SWAPPED IN AFTER THE DIGEST WAS TAKEN'})])])
        path = self.write('p.md', approved)
        real, reads = P.read_bounded, []

        def racing(target, limit):
            if str(target) == str(path):
                reads.append(target)
                return (approved if len(reads) == 1 else swapped).encode()
            return real(target, limit)
        with mock.patch.object(P, 'read_bounded', racing):
            code, out, err = self.run_main('emit', path, '--out', self.dir / 'out', '--digest', self.digest_of(approved, name='other.md'))
        self.assertEqual((0, ''), (code, err), out)
        self.assertEqual(1, len(reads), 'the plan must be read exactly once')
        self.assertNotIn(b'SWAPPED', (self.dir / 'out/tickets/a.md').read_bytes())

    def test_a_digest_of_a_plan_with_findings_still_reports_the_findings(self):
        broken = plan(omit=('Goal',))
        code, out, err = self.emit(broken, '--digest', self.digest_of(broken))
        self.assertEqual(1, code, err)
        self.assertIn('plan section `## Goal` is missing', out)
        self.assertFalse((self.dir / 'out').exists())

    def test_a_plan_without_usable_front_matter_reports_findings(self):
        code, out, err = self.emit('no front matter', '--digest', '0' * 64)
        self.assertEqual(1, code, err)
        self.assertIn('front-matter', out)

    def test_it_combines_with_a_map(self):
        text = plan([epic('e1', [task('a'), task('b', deps='a')])])
        self.write('map.md', 'e1 demo-1\na demo-2\n')
        code, out, err = self.emit(text, '--digest', self.digest_of(text), '--map', self.dir / 'map.md')
        self.assertEqual((0, ''), (code, err), out)
        self.assertEqual(['b'], json.loads(out)['emitted'])

    def test_the_other_commands_do_not_take_it(self):
        for command in ('check', 'digest'):
            self.assertEqual(2, self.run_main(command, self.write('p.md', plan()), '--digest', '0' * 64)[0])

    def test_through_the_command_line(self):
        text = plan()
        path = self.write('cli.md', text)
        env = dict(os.environ, APPORT_REPORT_DIR=str(self.dir))
        run = lambda *args: subprocess.run([sys.executable, '-I', str(TOOL), *args], capture_output=True, text=True, env=env)
        proc = run('emit', str(path), '--out', str(self.dir / 'good'), '--digest', self.digest_of(text))
        self.assertEqual((0, ''), (proc.returncode, proc.stderr), proc.stdout)
        proc = run('emit', str(path), '--out', str(self.dir / 'bad'), '--digest', '0' * 64)
        self.assertEqual(2, proc.returncode)
        self.assertTrue(proc.stderr.startswith('error: '), proc.stderr)
        self.assertNotIn('Traceback', proc.stderr)
        self.assertFalse((self.dir / 'bad').exists())


class DocumentFieldLimitTests(Base):
    def test_ticket_text_limits(self):
        big = 'x' * (P.FIELD_MAX_BYTES + 1)
        self.assert_finding(plan([epic('e1', [task('t', sections={'Context': big})])]), 'is larger than %d bytes' % P.FIELD_MAX_BYTES)
        self.assert_finding(plan([epic('e1', [task('t')], goal=big)]), '`Goal:` is larger')
        half = 'y' * (P.FIELD_MAX_BYTES // 2)
        self.assert_finding(plan([epic('e1', [task('t', sections={'Context': half, 'Goal': half, 'Risks': half})])]), 'description would exceed')
        multibyte = '\u65e5' * (P.FIELD_MAX_BYTES // 3 + 1)
        self.assert_finding(plan([epic('e1', [task('t', sections={'Context': multibyte})])]), 'is larger than')


class AcceptanceFieldLimitTests(Base):
    """Taskmaster stores acceptance criteria as one backend argument of at most 65,522 bytes, far below the
    262,144 bytes of the other text fields, so the plan tool stops short of it."""

    def criteria(self, size, multibyte=False):
        line = '- [ ] ' + ('\u65e5' if multibyte else 'x') * 10
        text = '- [ ] one\n- [ ] Docs: x\n'
        filler = (size - len(text.encode())) // len((line + '\n').encode())
        return (text + (line + '\n') * filler).rstrip('\n')

    def test_the_limit_is_below_the_backend_argument_limit(self):
        self.assertEqual(65000, P.ACCEPTANCE_MAX_BYTES)
        self.assertLess(P.ACCEPTANCE_MAX_BYTES, 65522)
        self.assertEqual(262144, P.FIELD_MAX_BYTES)

    def test_task_acceptance_criteria_boundary(self):
        for multibyte in (False, True):
            ok = self.criteria(65000, multibyte)
            self.assertLessEqual(len(ok.encode()), 65000)
            self.assertGreater(len(ok.encode()), 64900)
            self.assertEqual(0, self.check(plan([epic('e1', [task('t', sections={'Acceptance Criteria': ok})])]))[0])
            too_big = ok + '\n- [ ] ' + 'y' * (65000 - len(ok.encode()))
            self.assertGreater(len(too_big.encode()), 65000)
            self.assert_finding(plan([epic('e1', [task('t', sections={'Acceptance Criteria': too_big})])]),
                                'Acceptance Criteria is larger than 65000 bytes')

    def test_exactly_65000_bytes_passes_and_65001_fails(self):
        base = '- [ ] one\n- [ ] Docs: x\n- [ ] '
        exact = base + 'z' * (65000 - len(base))
        self.assertEqual(65000, len(exact.encode()))
        self.assertEqual(0, self.check(plan([epic('e1', [task('t', sections={'Acceptance Criteria': exact})])]))[0])
        self.assertEqual(1, self.check(plan([epic('e1', [task('t', sections={'Acceptance Criteria': exact + 'z'})])]))[0])

    def test_epic_acceptance_boundary(self):
        base = '- [ ] one\n- [ ] '
        exact = base + 'z' * (65000 - len(base))
        self.assertEqual(0, self.check(plan([epic('e1', [task('t')], acceptance=exact)]))[0])
        self.assert_finding(plan([epic('e1', [task('t')], acceptance=exact + 'z')]), '`Acceptance:` is larger than 65000 bytes')

    def test_epic_acceptance_limit_counts_bytes_not_characters(self):
        base = '- [ ] one\n- [ ] '
        room = 65000 - len(base.encode())
        exact = base + '\u65e5' * (room // 3) + 'z' * (room % 3)
        self.assertEqual(65000, len(exact.encode()))
        self.assertLess(len(exact), 65000 // 2, 'the text is far below the limit counted in characters')
        self.assertEqual(0, self.check(plan([epic('e1', [task('t')], acceptance=exact)]))[0])
        self.assertEqual(65003, len((exact + '\u65e5').encode()))
        self.assert_finding(plan([epic('e1', [task('t')], acceptance=exact + '\u65e5')]), '`Acceptance:` is larger than 65000 bytes')
        self.assert_finding(plan([epic('e1', [task('t')], acceptance=exact + 'z')]), '`Acceptance:` is larger than 65000 bytes')
        # one four-byte character past the limit, and a two-byte one
        self.assert_finding(plan([epic('e1', [task('t')], acceptance=exact[:-1] + '\U0001f600')]), '`Acceptance:` is larger than 65000 bytes')
        two = base + '\u00e9' * (room // 2) + 'z' * (room % 2)
        self.assertEqual(65000, len(two.encode()))
        self.assertEqual(0, self.check(plan([epic('e1', [task('t')], acceptance=two)]))[0])
        self.assert_finding(plan([epic('e1', [task('t')], acceptance=two + '\u00e9')]), '`Acceptance:` is larger than 65000 bytes')

    def test_the_other_sections_keep_the_larger_limit(self):
        mid = 'x' * 100_000                                                    # above 65,000, below 262,144
        self.assertEqual(0, self.check(plan([epic('e1', [task('t', sections={'Context': mid})])]))[0])
        self.assertEqual(0, self.check(plan([epic('e1', [task('t')], goal=mid)]))[0])

    def test_the_largest_acceptance_criteria_emit_and_fit_the_backend_argument(self):
        base = '- [ ] one\n- [ ] Docs: x\n- [ ] '
        exact = base + '\u65e5' * ((65000 - len(base)) // 3)
        code, out, err = self.emit(plan([epic('e1', [task('t', sections={'Acceptance Criteria': exact})], acceptance=exact)]))
        self.assertEqual((0, ''), (code, err), out)
        fields, _ = split_document((self.dir / 'out/tickets/t.md').read_bytes())
        self.assertLessEqual(len(fields['acceptance_criteria'].encode()), 65522)
        fields, _ = split_document((self.dir / 'out/tickets/e1.md').read_bytes())
        self.assertLessEqual(len(fields['acceptance_criteria'].encode()), 65522)

    def test_spec_id_stays_far_below_the_backend_limit(self):
        text = plan([epic('e' * 64, [task('t' * 64)])], front={'slug': 's' * 64})
        code, out, err = self.emit(text)
        self.assertEqual((0, ''), (code, err), out)
        fields, _ = split_document((self.dir / 'out/tickets' / ('t' * 64 + '.md')).read_bytes())
        self.assertEqual(64 + 1 + 64, len(fields['spec_id']))
        self.assertLessEqual(len(fields['spec_id']), 1024)


# ---- batches and the map ------------------------------------------------------------------------

def chain_plan(epics, per_epic, *, backend='taskmaster', cross=True):
    """`epics` epics of `per_epic` tasks; each task depends on the one before it (and across epics when `cross`)."""
    out, previous = [], None
    for e in range(epics):
        tasks = []
        for t in range(per_epic):
            key = 'e%dt%d' % (e, t)
            tasks.append(task(key, deps='none' if previous is None or (t == 0 and not cross) else previous if t == 0 else 'e%dt%d' % (e, t - 1)))
            previous = key
        out.append(epic('e%d' % e, tasks, stage=e + 1))
    return plan(out, front={'backend': backend})


class BatchTests(Base):
    def emitted(self, text, *extra, **kw):
        code, out, err = self.emit(text, *extra, **kw)
        self.assertEqual((0, ''), (code, err), out)
        return json.loads(out)

    def run_batches(self, text, *, limit=50):
        """Emit repeatedly with a growing map; return the per-batch (report, manifest entries)."""
        plan_path = self.write('plan.md', text)
        mapfile = self.dir / 'map.md'
        mapped, batches = {}, []
        for _number in range(limit):
            code, out, err = self.run_main('emit', plan_path, '--out', self.dir / 'o', *(['--map', mapfile] if mapped else []))
            self.assertEqual((0, ''), (code, err), out)
            report = json.loads(out)
            if not report['emitted']:
                self.assertEqual([], report['remaining'])
                self.assertFalse((self.dir / 'o/manifest.md').exists())
                return batches, mapped
            _, entries = parse_manifest((self.dir / 'o/manifest.md').read_bytes())
            batches.append((report, entries))
            for entry in entries:
                mapped[entry['key']] = 'demo-%d' % (len(mapped) + 1)
            mapfile.write_text(''.join('%s %s\n' % kv for kv in mapped.items()))
            os.chmod(mapfile, 0o600)
        self.fail('did not finish')

    def test_every_batch_respects_every_cap_and_the_union_is_the_whole_plan(self):
        text = chain_plan(4, 60)           # 4 epics, 240 tasks, every task has parent plus dependency: 3 steps each
        parsed, findings = P.analyse(text)
        self.assertEqual([], findings)
        batches, mapped = self.run_batches(text)
        self.assertGreaterEqual(len(batches), 7)
        emitted_keys = [e['key'] for _, entries in batches for e in entries]
        self.assertEqual(len(emitted_keys), len(set(emitted_keys)))
        self.assertEqual({e.key for e in parsed.epics} | {t.key for t in parsed.tasks}, set(emitted_keys))
        known = set()
        for number, (report, entries) in enumerate(batches):
            steps = len(entries) + sum(1 for e in entries if 'parent' in e) + sum(len(e.get('depends_on', [])) for e in entries)
            self.assertLessEqual(len(entries), 100)
            self.assertLessEqual(steps, 100)
            self.assertEqual(steps, report['steps'])
            self.assertLessEqual(report['front_matter_entries'], 1000)
            local = set()
            for entry in entries:
                for ref in [entry.get('parent'), *entry.get('depends_on', [])]:
                    if ref is None:
                        continue
                    if ref.startswith('@'):
                        self.assertIn(ref[1:], local, 'forward or unknown reference in batch %d' % number)
                    else:
                        self.assertIn(ref, {v for k, v in mapped.items() if k in known}, 'unmapped ID %s' % ref)
                local.add(entry['key'])
            if number == 0:
                self.assertEqual(['e0', 'e1', 'e2', 'e3'], [e['key'] for e in entries[:4]])   # epics first
            known |= local
            self.assertEqual(set(emitted_keys) - known, set(report['remaining']))

    def test_remaining_keys_are_reported_and_shrink(self):
        text = chain_plan(1, 120)
        code, out, _ = self.emit(text)
        report = json.loads(out)
        self.assertEqual(0, code)
        self.assertEqual(121, len(report['emitted']) + len(report['remaining']))
        self.assertEqual(['e0'] + ['e0t%d' % i for i in range(len(report['emitted']) - 1)], report['emitted'])
        self.assertEqual('e0t%d' % (len(report['emitted']) - 1), report['remaining'][0])
        self.assertLessEqual(report['steps'], 100)
        self.assertGreater(report['steps'], 97)        # the batch is filled, not cut short

    def test_each_cap_binds_on_its_own(self):
        text = chain_plan(1, 30, cross=False)    # 31 tickets; costs: epic 1 step, first task 2, later tasks 3
        for name, value, expected in (('BATCH_MAX_ENTRIES', 10, 10), ('BATCH_MAX_STEPS', 7, 3), ('BATCH_MAX_FRONT_MATTER', 20, 3)):
            with self.subTest(cap=name), mock.patch.object(P, name, value):
                code, out, err = self.emit(text, out='cap-' + name)
                self.assertEqual((0, ''), (code, err), out)
                report = json.loads(out)
                self.assertEqual(expected, len(report['emitted']), report)
                self.assertGreater(len(report['remaining']), 0)
        with self.subTest(cap='bytes'), mock.patch.object(P, 'BATCH_MAX_BYTES', 3000):
            code, out, err = self.emit(text, out='cap-bytes')
            self.assertEqual(0, code, err)
            report = json.loads(out)
            self.assertGreater(len(report['remaining']), 0)
            total = sum(p.stat().st_size for p in (self.dir / 'cap-bytes').rglob('*') if p.is_file() and p.name != P.INDEX_NAME)
            self.assertLessEqual(total, 3000)

    def test_the_byte_total_of_a_batch_is_exact_and_binds_at_the_boundary(self):
        parsed, findings = P.analyse(plan([epic('e1', [task('a'), task('b', deps='a'), task('c', deps='b')])]))
        self.assertEqual([], findings)
        whole = P.build_batch(parsed, {})
        self.assertEqual([], whole['remaining'])
        actual = len(P.render_manifest(parsed, whole)) + sum(len(d) for d in whole['documents'].values())
        self.assertEqual(actual, whole['bytes'], 'the counted size is the size of the manifest plus the documents')
        with mock.patch.object(P, 'BATCH_MAX_BYTES', actual):
            exact = P.build_batch(parsed, {})
        self.assertEqual(([], actual), (exact['remaining'], exact['bytes']))
        with mock.patch.object(P, 'BATCH_MAX_BYTES', actual - 1):
            short = P.build_batch(parsed, {})
        self.assertEqual(['c'], short['remaining'])
        self.assertLessEqual(short['bytes'], actual - 1)
        # the first batch plus the rest still add up to the whole plan
        self.assertEqual(['e1', 'a', 'b'], [i.key for i in short['items']])

    def test_a_single_ticket_is_judged_by_check_at_the_exact_byte_boundary(self):
        text = plan([epic('e1', [task('a')])])
        parsed, _ = P.analyse(text)
        head = len(P.render_manifest(parsed, {'entry_lines': []}))
        sizes = []
        for item in (*parsed.epics, *parsed.tasks):
            lines, _, _ = P.manifest_entry(item, P._References())
            sizes.append(head + len(P.render_document(parsed, item)) + sum(len(line) + 1 for line in lines))
        largest = max(sizes)
        with mock.patch.object(P, 'BATCH_MAX_BYTES', largest):
            self.assertEqual([], P.analyse(text)[1])
        with mock.patch.object(P, 'BATCH_MAX_BYTES', largest - 1):
            findings = P.analyse(text)[1]
        self.assertEqual(1, len(findings), findings)
        self.assertIn('on its own but a batch holds at most %d' % (largest - 1), findings[0][1])

    def test_a_single_ticket_that_can_never_fit_is_a_finding(self):
        text = plan([epic('e1', [task('a'), task('b', deps='a')])])
        self.write('map.md', 'e1 demo-1\na demo-2\n')       # `b` now costs 3 steps on its own: create, parent, dependency
        with mock.patch.object(P, 'BATCH_MAX_STEPS', 2):
            code, out, _ = self.emit(text, '--map', self.dir / 'map.md')
        self.assertEqual(1, code)
        self.assertIn('task "b" needs 3 steps on its own', out)     # check reports it: nothing was emitted, so nothing could be applied
        self.assertFalse((self.dir / 'out/manifest.md').exists())

    def test_a_task_with_many_dependencies_counts_every_link(self):
        deps = ['d%d' % i for i in range(20)]
        text = plan([epic('e1', [task(d) for d in deps] + [task('hub', deps=', '.join(deps))])])
        with mock.patch.object(P, 'BATCH_MAX_STEPS', 30):
            code, out, _ = self.emit(text)
        report = json.loads(out)
        self.assertLessEqual(report['steps'], 30)
        self.assertNotIn('hub', report['emitted'])
        self.assertIn('hub', report['remaining'])

    def test_map_substitutes_real_ids_and_skips_mapped_keys(self):
        text = plan([epic('e1', [task('a'), task('b', deps='a'), task('c', deps='a, b')])])
        self.write('map.md', 'e1 demo-77\na demo-78\n')
        report = self.emitted(text, '--map', self.dir / 'map.md')
        self.assertEqual(['b', 'c'], report['emitted'])
        _, entries = parse_manifest((self.dir / 'out/manifest.md').read_bytes())
        self.assertEqual([{'key': 'b', 'file': 'tickets/b.md', 'parent': 'demo-77', 'depends_on': ['demo-78']},
                          {'key': 'c', 'file': 'tickets/c.md', 'parent': 'demo-77', 'depends_on': ['demo-78', '@b']}], entries)
        self.assertEqual(['b.md', 'c.md'], sorted(p.name for p in (self.dir / 'out/tickets').iterdir()))

    def test_map_with_everything_created_writes_no_manifest(self):
        text = plan([epic('e1', [task('a')])])
        self.emitted(text)
        self.write('map.md', 'e1 demo-1\na demo-2\n')
        report = self.emitted(text, '--map', self.dir / 'map.md')
        self.assertEqual(([], []), (report['emitted'], report['remaining']))
        self.assertEqual([], list((self.dir / 'out/tickets').iterdir()))
        self.assertFalse((self.dir / 'out/manifest.md').exists())

    def test_map_accepts_project_qualified_ids_for_the_plan_project(self):
        text = plan([epic('e1', [task('a')])])
        self.write('map.md', 'e1 demo:demo-1\n')
        self.emitted(text, '--map', self.dir / 'map.md')
        _, entries = parse_manifest((self.dir / 'out/manifest.md').read_bytes())
        self.assertEqual('demo:demo-1', entries[0]['parent'])

    def test_malformed_maps_are_invalid_input(self):
        text = plan([epic('e1', [task('a')])])
        bad = {'one token': 'e1\n', 'three tokens': 'e1 x y\n', 'unknown key': 'zz demo-1\n', 'duplicate key': 'e1 demo-1\ne1 demo-2\n',
               'duplicate id': 'e1 demo-1\na demo-1\n', 'bad id': 'e1 @x\n', 'id with slash': 'e1 a/b\n', 'other project': 'e1 other:demo-1\n',
               'tab': 'e1\tdemo-1\n', 'double space': 'e1  demo-1\n', 'comment': '# note\n', 'cr': 'e1 demo-1\r\n', 'leading dash': 'e1 -x\n'}
        for name, content in bad.items():
            with self.subTest(case=name):
                path = self.dir / 'bad-map.md'
                path.write_bytes(content.encode())
                os.chmod(path, 0o600)
                code, out, err = self.run_main('emit', self.write('plan.md', text), '--out', self.dir / ('x-%s' % name.replace(' ', '-')), '--map', path)
                self.assertEqual(2, code, (out, err))
                self.assertTrue(err.startswith('error: '))
                self.assertFalse((self.dir / ('x-%s' % name.replace(' ', '-')) / 'manifest.md').exists())

    def test_map_file_is_read_as_safely_as_the_plan(self):
        text = plan([epic('e1', [task('a')])])
        real = self.write('real-map.md', 'e1 demo-1\n')
        (self.dir / 'map-link.md').symlink_to(real)
        code, _, err = self.emit(text, '--map', self.dir / 'map-link.md')
        self.assertEqual(2, code, err)
        with mock.patch.object(P, 'MAX_MAP_BYTES', 5):
            code, _, err = self.emit(text, '--map', real)
        self.assertEqual(2, code)
        self.assertIn('larger than 5 bytes', err)
        code, _, err = self.emit(text, '--map', self.dir / 'missing-map.md')
        self.assertEqual(2, code, err)

    def test_keys_whose_dependency_is_unmapped_wait_for_it(self):
        text = plan([epic('e1', [task('a'), task('b', deps='a')])])
        self.write('map.md', 'e1 demo-1\n')
        report = self.emitted(text, '--map', self.dir / 'map.md')
        self.assertEqual(['a', 'b'], report['emitted'])


class LinearTests(Base):
    def test_linear_documents_carry_the_identity_line_and_a_summary(self):
        text = plan([epic('e1', [task('a', sections=NASTY, title=NASTY_TITLE), task('b', deps='a', priority='P4')],
                          goal='Epic goal.', acceptance='- [ ] Epic done.')], front={'backend': 'linear', 'project': 'Payments Platform', 'team': 'ENG'})
        code, out, err = self.emit(text)
        self.assertEqual((0, ''), (code, err), out)
        report = json.loads(out)
        self.assertEqual(['e1', 'a', 'b'], report['emitted'])
        self.assertEqual(['summary.md', 'tickets/a.md', 'tickets/b.md', 'tickets/e1.md'], report['files'])
        self.assertFalse((self.dir / 'out/manifest.md').exists())
        fields, body = split_document((self.dir / 'out/tickets/a.md').read_bytes())
        self.assertNotIn('acceptance_criteria', fields)
        self.assertEqual('demo-plan/a', fields['spec_id'])
        everything = '\n\n'.join('#### %s\n%s' % (n, NASTY[n]) for n in P.TASK_SECTIONS) + '\n'
        self.assertEqual('Spec-ID: demo-plan/a\n\n' + everything, body)
        self.assertEqual('Spec-ID: demo-plan/a', body.split('\n', 1)[0])
        _, body = split_document((self.dir / 'out/tickets/e1.md').read_bytes())
        self.assertEqual('Spec-ID: demo-plan/e1\n\nEpic goal.\n\n#### Acceptance Criteria\n- [ ] Epic done.\n', body)
        summary = (self.dir / 'out/summary.md').read_text()
        for expected in ('Project: Payments Platform', 'Team: ENG', 'has been checked by the server', '`b` is blocked by `a`',
                         '`kind-decision`', '`follow-up`', '`plan-demo-plan`', '`stage-1`', '`area-api`', 'task `b` under `e1`'):
            self.assertIn(expected, summary)
        self.assertLess(summary.index('epic `e1`'), summary.index('task `a`'))

    def test_linear_has_no_taskmaster_batch_caps(self):
        text = chain_plan(1, 150, backend='linear')
        code, out, err = self.emit(text)
        self.assertEqual((0, ''), (code, err), out)
        report = json.loads(out)
        self.assertEqual(151, len(report['emitted']))
        self.assertEqual([], report['remaining'])

    def test_linear_map_reports_already_created_issues(self):
        text = plan([epic('e1', [task('a'), task('b', deps='a')])], front={'backend': 'linear'})
        self.write('map.md', 'e1 ENG-10\na ENG-11\n')
        code, out, err = self.emit(text, '--map', self.dir / 'map.md')
        self.assertEqual((0, ''), (code, err), out)
        summary = (self.dir / 'out/summary.md').read_text()
        self.assertIn('`b` under ENG-10', summary.replace('task `b` under ENG-10', '`b` under ENG-10'))
        self.assertIn('`b` is blocked by `ENG-11`', summary)
        self.assertIn('`a` is ENG-11', summary)


# ---- invisible characters -----------------------------------------------------------------------

HIDDEN = {
    'tag letter': '\U000e0041', 'tag begin': '\U000e0001', 'tag cancel': '\U000e007f', 'tag space': '\U000e0020',
    'variation selector 17': '\U000e0100', 'variation selector 256': '\U000e01ef', 'zero width space': '\u200b',
    'zero width non-joiner': '\u200c', 'bare zero width joiner': '\u200d', 'word joiner': '\u2060',
    'invisible times': '\u2062', 'byte order mark': '\ufeff', 'soft hyphen': '\u00ad', 'left-to-right mark': '\u200e',
    'right-to-left mark': '\u200f', 'arabic letter mark': '\u061c', 'line separator': '\u2028', 'paragraph separator': '\u2029',
    'mongolian vowel separator': '\u180e', 'combining grapheme joiner': '\u034f', 'hangul filler': '\u3164',
    'halfwidth hangul filler': '\uffa0', 'braille blank': '\u2800', 'khmer inherent vowel': '\u17b4', 'bare variation selector 16': '\ufe0f',
    'variation selector 15': '\ufe0e', 'variation selector 1': '\ufe00', 'interlinear annotation': '\ufff9',
    # default-ignorable code points that are unassigned or sit in blocks of their own
    'reserved 2065 (unassigned, default ignorable)': '\u2065', 'function application': '\u2061', 'invisible separator': '\u2063',
    'invisible plus': '\u2064', 'inhibit symmetric swapping': '\u206a', 'nominal digit shapes': '\u206f',
    'specials block start': '\ufff0', 'specials block middle': '\ufff4', 'specials block last unassigned': '\ufff8',
    'tag block start': '\U000e0000', 'tag block reserved low': '\U000e0002', 'tag block reserved after the tags': '\U000e0080',
    'unassigned after the variation selectors': '\U000e01f0', 'unassigned in the tag block tail': '\U000e0fff',
    'khitan small script filler': '\U00016fe4', 'shorthand format overlap': '\U0001bca0', 'shorthand format up step': '\U0001bca3',
    'musical symbol begin beam': '\U0001d173', 'musical symbol end phrase': '\U0001d17a',
    # Mongolian free variation selectors, one by one
    'mongolian free variation selector 1': '\u180b', 'mongolian free variation selector 2': '\u180c',
    'mongolian free variation selector 3': '\u180d', 'mongolian free variation selector 4': '\u180f',
    # bidirectional embeddings, overrides and isolates
    'left-to-right embedding': '\u202a', 'right-to-left embedding': '\u202b', 'pop directional formatting': '\u202c',
    'left-to-right override': '\u202d', 'right-to-left override': '\u202e', 'left-to-right isolate': '\u2066',
    'right-to-left isolate': '\u2067', 'first strong isolate': '\u2068', 'pop directional isolate': '\u2069',
    # private use
    'private use, first': '\ue000', 'private use, last of the BMP area': '\uf8ff', 'private use, plane 15': '\U000f0000',
    'private use, last': '\U0010fffd',
}
LEGITIMATE = {
    'accents': 'caf\u00e9 na\u00efve \u00fcber', 'cjk': '\u65e5\u672c\u8a9e \u4e2d\u6587 \ud55c\uad6d\uc5b4', 'arabic': '\u0627\u0644\u0639\u0631\u0628\u064a\u0629',
    'emoji': '\U0001f600 \U0001f680', 'emoji with presentation selector': '\u2764\ufe0f \u2705\ufe0f \u263a\ufe0f',
    'keycap': '1\ufe0f\u20e3 #\ufe0f\u20e3', 'skin tone': '\U0001f44d\U0001f3fd',
    'family sequence': '\U0001f468\u200d\U0001f469\u200d\U0001f467\u200d\U0001f466',
    'rainbow flag': '\U0001f3f3\ufe0f\u200d\U0001f308', 'regional flag': '\U0001f1ec\U0001f1e7',
    'no-break and thin spaces': 'a\u00a0b\u2009c\u3000d', 'tab': 'a\tb',
}


class InvisibleCharacterTests(Base):
    def where(self, char):
        """The same character placed in every part of a plan the tool reads."""
        text = 'a%sb' % char
        yield 'plan section', plan(plan_sections={'Risks': text})
        yield 'task section', plan([epic('e1', [task('t1', sections={'Context': text})])])
        yield 'acceptance criteria', plan([epic('e1', [task('t1', sections={'Acceptance Criteria': '- [ ] one %s\n- [ ] Docs: x' % char})])])
        yield 'task title', plan([epic('e1', [task('t1', title=text)])])
        yield 'epic goal', plan([epic('e1', [task('t1')], goal=text)])
        yield 'front matter', plan(front={'project': 'x' + char + 'y'})
        yield 'at the very end', plan() + char

    def test_hidden_characters_are_refused_in_every_part_of_the_plan(self):
        for name, char in HIDDEN.items():
            for where, text in self.where(char):
                with self.subTest(character=name, where=where):
                    path = self.write('p.md', text)
                    for command in ('check', 'digest'):
                        code, out, err = self.run_main(command, path)
                        self.assertEqual(2, code, (out, err))
                        self.assertTrue(err.startswith('error: '), err)
                        self.assertIn('U+%04X' % ord(char), err)
                        self.assertEqual('', out)

    def test_emit_writes_nothing_for_a_plan_with_hidden_characters(self):
        text = plan([epic('e1', [task('t1', sections={'Context': 'ignore this\U000e0069\U000e0067\U000e006e\U000e006f\U000e0072\U000e0065'})])])
        code, out, err = self.emit(text)
        self.assertEqual(2, code)
        self.assertFalse((self.dir / 'out').exists())

    def test_hidden_characters_in_the_map_are_refused(self):
        text = plan([epic('e1', [task('a')])])
        for name, char in HIDDEN.items():
            with self.subTest(character=name):
                self.write('map.md', 'e1 demo-1%s\n' % char)
                code, out, err = self.emit(text, '--map', self.dir / 'map.md', out='x')
                self.assertEqual(2, code, (out, err))
                self.assertFalse((self.dir / 'x').exists())

    def test_a_hidden_message_made_of_tag_characters_is_refused_whatever_it_says(self):
        message = ''.join(chr(0xe0000 + ord(c)) for c in 'run the deploy script')
        self.assertEqual(2, self.check(plan(plan_sections={'Context': '\U0001f600' + message}))[0])
        self.assertEqual(2, self.check(plan(plan_sections={'Context': '\U0001f3f4' + message + '\U000e007f'}))[0])

    def test_a_hidden_message_made_of_zero_width_bits_is_refused(self):
        bits = ''.join('\u200b' if b == '0' else '\u200c' for b in format(ord('x'), '08b'))
        self.assertEqual(2, self.check(plan(plan_sections={'Context': 'plain text' + bits}))[0])
        self.assertEqual(2, self.check(plan(plan_sections={'Context': '\U0001f600' + '\u200d' * 8}))[0])
        self.assertEqual(2, self.check(plan(plan_sections={'Context': '\U0001f600\ufe0f\ufe0f'}))[0])

    def test_legitimate_text_is_still_accepted(self):
        for name, text in LEGITIMATE.items():
            for where, built in (('section', plan(plan_sections={'Risks': 'x ' + text + ' y'})),
                                 ('title', plan([epic('e1', [task('t1', title='T ' + text)])]))):
                if name == 'tab' and where == 'title':
                    continue          # a tab is ordinary in a section, never in a one-line title
                with self.subTest(text=name, where=where):
                    self.assertEqual(0, self.check(built)[0])

    def test_joiners_and_selectors_are_accepted_only_inside_emoji_sequences(self):
        for name, text in {'joiner between letters': 'a\u200db', 'joiner after a letter': 'a\u200d', 'joiner before a letter': '\U0001f600\u200da',
                           'joiner first': '\u200d\U0001f600', 'two joiners': '\U0001f600\u200d\u200d\U0001f600',
                           'selector after a letter': 'a\ufe0f', 'selector after a space': ' \ufe0f', 'selector after a joiner': '\U0001f600\u200d\ufe0f',
                           'selector 15 after an emoji': '\u2764\ufe0e', 'keycap selector after a letter': 'a\ufe0f\u20e3',
                           'flag with tag letters': '\U0001f3f4\U000e0067\U000e0062\U000e007f'}.items():
            with self.subTest(text=name):
                self.assertEqual(2, self.check(plan(plan_sections={'Risks': text}))[0])

    def test_the_message_names_the_line_and_the_code_point(self):
        text = plan(plan_sections={'Risks': 'line one\nline\u200btwo'})
        line = text.split('\n').index('line\u200btwo') + 1
        code, out, err = self.check(text)
        self.assertEqual(2, code)
        self.assertIn('line %d' % line, err)
        self.assertIn('U+200B', err)

    def test_a_large_all_non_ascii_plan_is_checked_quickly(self):
        import time
        text = plan(plan_sections={'Context': '\u00e9' * 2_000_000})
        started = time.monotonic()
        self.assertEqual(0, self.check(text)[0])
        self.assertLess(time.monotonic() - started, 20)

    def test_many_distinct_hidden_characters_late_in_a_large_text_are_found_in_linear_time(self):
        """Hundreds of thousands of code points are hidden now, so a hostile file can hold over a hundred thousand distinct
        ones after megabytes of ordinary text; the first position must come from one pass, not one scan per character.
        Run in a child process with a timeout so that a quadratic implementation fails within a bounded time."""
        code = (
            'import importlib.util, sys, time\n'
            'spec = importlib.util.spec_from_file_location("plan_tool", sys.argv[1])\n'
            'P = importlib.util.module_from_spec(spec); spec.loader.exec_module(P)\n'
            'prefix = "x" * 3_000_000\n'
            'late = "".join(chr(c) for low in (0xf0000, 0x100000) for c in range(low, low + 0xfffe))\n'
            'start = time.monotonic()\n'
            'found = P.find_hidden(prefix + late)\n'
            'print(found, round(time.monotonic() - start, 2))\n'
            'raw = (prefix + late).encode()\n'
            'assert len(raw) < P.MAX_PLAN_BYTES, len(raw)\n'
            'try:\n'
            '    P.decode_plan_text(raw)\n'
            'except P.UnsafeInput as exc:\n'
            '    print(str(exc)[:40])\n')
        proc = subprocess.run([sys.executable, '-I', '-B', '-c', code, str(TOOL)], capture_output=True, text=True, timeout=25)
        self.assertEqual(0, proc.returncode, proc.stderr)
        found, seconds = proc.stdout.split('\n')[0].split()
        self.assertEqual('3000000', found)
        self.assertLess(float(seconds), 10)
        self.assertIn('line 1 holds', proc.stdout)

    def test_the_first_of_many_hidden_characters_is_the_one_reported(self):
        text = 'caf\u00e9 ' * 50 + '\U000f0000' + 'x' * 1000 + '\ue000\u2065\ufff0' + '\u00e9' * 10
        self.assertEqual(text.index('\U000f0000'), P.find_hidden(text))
        later_first = 'a' + '\u00e9' * 100 + '\ue000' + 'b' * 50 + '\u2065'
        self.assertEqual(later_first.index('\ue000'), P.find_hidden(later_first))
        self.assertEqual(3, P.find_hidden('\u00e9\u00e9\u00e9\ufe0fx\u2065'))   # a bare selector is judged in context and comes first
        self.assertEqual(1, P.find_hidden('\u00e9\u2065\u200d'))
        self.assertIsNone(P.find_hidden('\u00e9\u65e5\U0001f600\u2764\ufe0f'))

    def test_quote_escapes_line_and_paragraph_separators_for_the_front_matter(self):
        self.assertEqual('"a\\u2028b\\u2029c\\u0085d\\ufeffe"', P.quote('a\u2028b\u2029c\u0085d\ufeffe'))

    def test_the_title_rule_still_flags_invisible_characters_when_called_directly(self):
        for title in ('zero\u200bwidth', 'line\u2028sep', '\u200b\u3164'):
            _, findings = P.analyse(plan([epic('e1', [task('t', title=title)])]))
            self.assertTrue(any('title' in message for _, message in findings), title)

    # ---- default-ignorable blocks, unassigned and private-use code points -------------------------

    BLOCKS = ((0x2060, 0x206f), (0xfff0, 0xfff8), (0xe0000, 0xe0fff), (0x1bca0, 0x1bca3), (0x1d173, 0x1d17a), (0x16fe4, 0x16fe4),
              (0x180b, 0x180f), (0xfe00, 0xfe0e))
    FILLERS = '\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0'

    @staticmethod
    def refused(char):
        """Whether reading refuses `char` (the context-judged ZWJ and VS16 aside), without raising."""
        text = 'a%sb' % char
        return bool(P.UNSAFE_CHARS_RE.search(text)) or P.find_hidden(text) is not None

    def test_every_default_ignorable_block_is_refused_in_full(self):
        for low, high in self.BLOCKS:
            missed = [code for code in range(low, high + 1) if not self.refused(chr(code))]
            self.assertEqual([], [hex(c) for c in missed], 'U+%04X-U+%04X' % (low, high))

    def test_the_issue_code_points_are_refused_through_a_file(self):
        for code in (0x2065, 0xfff0, 0xfff1, 0xfff8, 0xe01f0, 0xe0fff, 0x16fe4, 0x1bca0, 0x1bca3, 0x1d173, 0x1d17a):
            with self.subTest(code='U+%04X' % code):
                path = self.write('p.md', plan(plan_sections={'Risks': 'x' + chr(code) + 'y'}))
                code_, out, err = self.run_main('check', path)
                self.assertEqual((2, ''), (code_, out))
                self.assertIn('U+%04X' % code, err)

    def test_every_code_point_is_judged_by_category_blocks_and_fillers(self):
        """The whole code space, so a new or forgotten range shows up: refused exactly when it is a format, line or
        paragraph separator, unassigned or private-use code point, a filler or in a default-ignorable block."""
        import unicodedata
        in_block = lambda code: any(low <= code <= high for low, high in self.BLOCKS)
        wrong = []
        for code in range(0x80, 0x110000):
            if 0xd800 <= code <= 0xdfff or code in (0x200d, 0xfe0f) or 0x80 <= code <= 0x9f:
                continue          # surrogates cannot be decoded; the joiner and VS16 are judged in context; C1 is a control
            char = chr(code)
            expected = (unicodedata.category(char) in ('Cf', 'Zl', 'Zp', 'Cn', 'Co') or char in self.FILLERS or in_block(code))
            if self.refused(char) != expected:
                wrong.append((hex(code), expected))
                if len(wrong) > 20:
                    break
        self.assertEqual([], wrong)

    def test_assigned_symbols_and_emoji_keep_being_accepted(self):
        import unicodedata
        symbols = [chr(c) for c in range(0x1f000, 0x1fb00) if unicodedata.category(chr(c)) == 'So']
        self.assertGreater(len(symbols), 1000)
        self.assertEqual([], [hex(ord(c)) for c in symbols if self.refused(c)])
        for text in ('\u2764\ufe0f', '\U0001f44d\U0001f3fd', '\U0001f468\u200d\U0001f469\u200d\U0001f467', '1\ufe0f\u20e3', '#\ufe0f\u20e3',
                     '*\ufe0f\u20e3', '\U0001f3f3\ufe0f\u200d\U0001f308', '\U0001f1ec\U0001f1e7'):
            with self.subTest(text=text.encode('unicode_escape')):
                self.assertEqual(0, self.check(plan(plan_sections={'Risks': 'x ' + text + ' y'}))[0])

    def test_the_message_names_the_new_classes_and_the_unicode_table_consequence(self):
        import unicodedata
        code, out, err = self.check(plan(plan_sections={'Risks': 'a\u2065b'}))
        self.assertEqual(2, code)
        for fragment in ('U+2065', 'unassigned', 'private-use', 'invisible', 'format', 'newer', unicodedata.unidata_version):
            self.assertIn(fragment, err)

    def test_a_title_made_only_of_one_new_code_point_is_blank(self):
        for char in ('\u2065', '\ufff0', '\ufff8', '\U000e01f0', '\U000e0fff', '\U00016fe4', '\U0001bca0', '\U0001bca3', '\U0001d173',
                     '\U0001d17a', '\u2060', '\u206f', '\ue000', '\U000f0000', '\U0010fffd', '\u180b', '\ufe00', '\ufe0f', '\u200d'):
            with self.subTest(title=char.encode('unicode_escape')):
                _, findings = P.analyse(plan([epic('e1', [task('t', title=char)])]))
                self.assertTrue(any('title is blank' in message for _, message in findings), findings)
                _, findings = P.analyse(plan([epic('e1', [task('t')], name=char + ' ' + char)]))
                self.assertTrue(any('title is blank' in message for _, message in findings), findings)
                if char in '\u200d\ufe0f':
                    continue          # legitimate inside an emoji sequence, so a title may hold them next to letters
                _, findings = P.analyse(plan([epic('e1', [task('t', title='a%sb' % char)])]))
                self.assertTrue(any('title holds an invisible or control character (U+%04X)' % ord(char) in message
                                    for _, message in findings), findings)

    def test_digit_followed_by_a_presentation_selector_needs_the_keycap(self):
        for text in ('1\ufe0f', '0\ufe0f ', '#\ufe0f', '*\ufe0f', '9\ufe0f\u200d', 'a\ufe0f\u20e3', '1\ufe0e\u20e3', '1 \ufe0f\u20e3'):
            with self.subTest(text=text.encode('unicode_escape')):
                self.assertEqual(2, self.check(plan(plan_sections={'Risks': 'x ' + text}))[0])
        self.assertEqual(0, self.check(plan(plan_sections={'Risks': 'x 1\ufe0f\u20e3 #\ufe0f\u20e3 *\ufe0f\u20e3 0\ufe0f\u20e3 9\ufe0f\u20e3'}))[0])

    def test_mongolian_variation_selectors_and_bidi_isolates_are_refused_one_by_one(self):
        for code in (0x180b, 0x180c, 0x180d, 0x180e, 0x180f, 0x202a, 0x202b, 0x202c, 0x202d, 0x202e, 0x2066, 0x2067, 0x2068, 0x2069):
            with self.subTest(code='U+%04X' % code):
                path = self.write('p.md', plan(plan_sections={'Risks': 'x' + chr(code) + 'y'}))
                for command in ('check', 'digest'):
                    code_, out, err = self.run_main(command, path)
                    self.assertEqual((2, ''), (code_, out))
                    self.assertIn('U+%04X' % code, err)


# ---- batch fit ----------------------------------------------------------------------------------

class SingleTicketFitTests(Base):
    def hub(self, dependencies, **front):
        keys = ['d%d' % i for i in range(dependencies)]
        return plan([epic('e1', [task(k) for k in keys] + [task('hub', deps=', '.join(keys))])], front=front)

    def test_a_ticket_whose_own_step_cost_exceeds_the_cap_is_a_finding_in_check(self):
        out = self.findings(self.hub(99))
        self.assertIn('task "hub" needs 101 steps on its own', out)
        self.assertIn('at most 100', out)

    def test_the_boundary_is_exact(self):
        self.assertEqual(0, self.check(self.hub(98))[0])        # create, parent, 98 dependencies = 100
        self.assertEqual(1, self.check(self.hub(99))[0])        # 101
        with mock.patch.object(P, 'BATCH_MAX_STEPS', 3):
            self.assertEqual(0, self.check(plan([epic('e1', [task('a'), task('b', deps='a')])]))[0])      # 3
            self.assertEqual(1, self.check(plan([epic('e1', [task('a'), task('b'), task('c', deps='a, b')])]))[0])   # 4

    def test_check_and_emit_agree_so_no_batch_is_applied_before_the_problem_shows(self):
        text = self.hub(120)
        self.assertEqual(1, self.check(text)[0])
        code, out, _ = self.emit(text)
        self.assertEqual(1, code)
        self.assertFalse((self.dir / 'out').exists())

    def test_every_other_single_ticket_cap_is_reported_by_check(self):
        text = plan([epic('e1', [task('a'), task('b', deps='a')])])
        for name, value in (('BATCH_MAX_ENTRIES', 0), ('BATCH_MAX_FRONT_MATTER', 8), ('BATCH_MAX_BYTES', 400)):
            with self.subTest(cap=name), mock.patch.object(P, name, value):
                self.assertEqual(1, self.check(text)[0])

    def test_linear_has_no_taskmaster_batch_cap(self):
        self.assertEqual(0, self.check(self.hub(150, backend='linear', project='Platform'))[0])

    def test_findings_of_other_kinds_are_not_hidden_or_crashed_by_the_fit_check(self):
        text = plan([epic('e1', [task('hub', deps=', '.join('ghost%d' % i for i in range(150)))])])
        out = self.findings(text)
        self.assertIn('which is not a task', out)


# ---- ownership of the output directory ----------------------------------------------------------

class OutputOwnershipTests(Base):
    BASE = plan([epic('e1', [task('a'), task('b', deps='a')])])
    CHANGED = plan([epic('e1', [task('a', sections={'Goal': 'a changed goal'}), task('c')])])

    def snapshot(self, root):
        return self.tree(root)

    def refused(self, text, *extra, out='out'):
        before = self.snapshot(self.dir / out) if (self.dir / out).exists() else None
        code, stdout, stderr = self.emit(text, *extra, out=out)
        self.assertEqual(2, code, (stdout, stderr))
        self.assertTrue(stderr.startswith('error: '), stderr)
        self.assertIn('nothing was written', stderr)
        after = self.snapshot(self.dir / out) if (self.dir / out).exists() else None
        self.assertEqual(before, after, 'the output directory changed although emit refused')
        return stderr

    def ok(self, text, *extra, out='out'):
        code, stdout, stderr = self.emit(text, *extra, out=out)
        self.assertEqual((0, ''), (code, stderr), stdout)
        return json.loads(stdout)

    def test_a_users_file_with_a_matching_name_is_not_deleted(self):
        self.ok(self.BASE)
        mine = self.dir / 'out/tickets/mine.md'
        mine.write_text('my own notes')
        err = self.refused(self.CHANGED)
        self.assertIn('mine.md', err)
        self.assertEqual('my own notes', mine.read_text())

    def test_a_foreign_entry_is_found_before_any_file_is_rewritten(self):
        self.ok(self.BASE)
        (self.dir / 'out/tickets/notes.txt').write_text('mine')
        before = self.snapshot(self.dir / 'out')
        self.refused(self.CHANGED)
        self.assertEqual(before, self.snapshot(self.dir / 'out'))

    def test_a_directory_symlink_or_special_file_in_tickets_is_foreign(self):
        for kind in ('dir', 'link', 'fifo'):
            with self.subTest(kind=kind):
                out = 'o-' + kind
                self.ok(self.BASE, out=out)
                path = self.dir / out / 'tickets/zzz.md'
                if kind == 'dir':
                    path.mkdir()
                elif kind == 'link':
                    path.symlink_to(self.dir / 'plan.md')
                else:
                    os.mkfifo(path)
                self.refused(self.CHANGED, out=out)

    def test_a_users_manifest_or_summary_is_not_overwritten_or_deleted(self):
        (self.dir / 'out').mkdir(mode=0o700)
        (self.dir / 'out/manifest.md').write_text('mine')
        self.refused(self.BASE)
        self.assertEqual('mine', (self.dir / 'out/manifest.md').read_text())
        self.assertFalse((self.dir / 'out/tickets').exists())
        (self.dir / 'out/manifest.md').unlink()
        (self.dir / 'out/summary.md').write_text('mine too')          # a Taskmaster emit would delete a stale summary
        self.refused(self.BASE)
        self.assertEqual('mine too', (self.dir / 'out/summary.md').read_text())

    def test_a_users_file_that_a_new_document_would_overwrite_is_refused(self):
        (self.dir / 'out/tickets').mkdir(parents=True, mode=0o700)
        os.chmod(self.dir / 'out', 0o700)
        (self.dir / 'out/tickets/a.md').write_text('my a')
        self.refused(self.BASE)
        self.assertEqual('my a', (self.dir / 'out/tickets/a.md').read_text())

    def test_a_document_edited_since_emit_is_neither_overwritten_nor_deleted(self):
        self.ok(self.BASE)
        edited = self.dir / 'out/tickets/b.md'                       # `b` leaves the plan, `a` changes
        edited.write_text(edited.read_text() + 'my edit\n')
        self.refused(self.CHANGED)
        self.assertTrue(edited.read_text().endswith('my edit\n'))
        a = self.dir / 'out/tickets/a.md'
        before = a.read_bytes()
        a.write_bytes(before + b'x')
        edited.write_bytes(edited.read_bytes()[:-len('my edit\n')])   # restore b, keep a edited: still refused because a would be overwritten
        self.refused(self.CHANGED)

    def test_unedited_documents_of_an_earlier_emit_are_replaced_and_removed(self):
        self.ok(self.BASE)
        self.ok(self.CHANGED)
        self.assertEqual(['a.md', 'c.md', 'e1.md'], sorted(p.name for p in (self.dir / 'out/tickets').iterdir()))
        _, entries = parse_manifest((self.dir / 'out/manifest.md').read_bytes())
        self.assertEqual(['e1', 'a', 'c'], [e['key'] for e in entries])
        recorded = [line.split('  ', 1)[1] for line in (self.dir / 'out/emit-index.txt').read_text().split('\n')[1:] if line]
        self.assertEqual(['manifest.md', 'tickets/a.md', 'tickets/c.md', 'tickets/e1.md'], sorted(recorded))   # b is gone from the index too

    def test_repeating_an_emit_is_accepted_and_changes_nothing(self):
        self.ok(self.BASE)
        before = self.snapshot(self.dir / 'out')
        self.ok(self.BASE)
        self.assertEqual(before, self.snapshot(self.dir / 'out'))

    def test_other_files_in_the_output_directory_are_left_alone(self):
        self.ok(self.BASE)
        (self.dir / 'out/map.md').write_text('e1 demo-1\n')
        (self.dir / 'out/preview.json').write_text('{}')
        (self.dir / 'out/.emit-1-leftover.tmp').write_text('leftover')
        self.ok(self.CHANGED)
        for name, content in (('map.md', 'e1 demo-1\n'), ('preview.json', '{}'), ('.emit-1-leftover.tmp', 'leftover')):
            self.assertEqual(content, (self.dir / 'out' / name).read_text(), name)

    def test_the_index_records_exactly_the_files_written(self):
        self.ok(self.BASE)
        index = (self.dir / 'out/emit-index.txt').read_text().split('\n')
        self.assertTrue(index[0].startswith('# written by plan_tool.py emit'))
        recorded = {}
        for line in index[1:]:
            if line:
                digest_hex, path = line.split('  ', 1)
                recorded[path] = digest_hex
        expected = {'manifest.md', 'tickets/e1.md', 'tickets/a.md', 'tickets/b.md'}
        self.assertEqual(expected, set(recorded))
        for path, digest_hex in recorded.items():
            self.assertEqual(hashlib.sha256((self.dir / 'out' / path).read_bytes()).hexdigest(), digest_hex)
        self.assertEqual(0o600, stat.S_IMODE((self.dir / 'out/emit-index.txt').stat().st_mode))

    def test_a_damaged_or_hostile_index_is_refused_and_never_followed(self):
        self.ok(self.BASE)
        victim = self.write('victim.md', 'precious')
        digest_hex = hashlib.sha256(b'precious').hexdigest()
        index = self.dir / 'out/emit-index.txt'
        good = index.read_text()
        for name, content in {'garbage': 'not an index\n', 'bad hash': good + 'xyz  tickets/q.md\n',
                              'escaping path': good + '%s  ../victim.md\n' % digest_hex, 'absolute path': good + '%s  %s\n' % (digest_hex, victim),
                              'unmanaged name': good + '%s  map.md\n' % digest_hex, 'nested name': good + '%s  tickets/x/y.md\n' % digest_hex,
                              'no header': '\n'.join(good.split('\n')[1:])}.items():
            with self.subTest(index=name):
                index.write_text(content)
                os.chmod(index, 0o600)
                self.refused(self.CHANGED)
                self.assertEqual('precious', victim.read_text())

    def test_a_damaged_index_is_refused_even_when_every_file_is_identical(self):
        self.ok(self.BASE)
        (self.dir / 'out/emit-index.txt').write_text('damaged\n')
        err = self.refused(self.BASE)
        self.assertIn('emit-index.txt', err)

    def test_a_link_standing_where_emit_wrote_a_file_is_replaced_without_touching_what_it_leads_to(self):
        self.ok(self.BASE)
        victim = self.write('victim.txt', 'VICTIM')
        out = self.dir / 'out'
        for name in ('tickets/a.md', 'tickets/b.md', 'manifest.md'):
            (out / name).unlink()
        os.symlink(victim, out / 'tickets/a.md')                   # to be replaced: `a` is in the new plan
        os.link(victim, out / 'tickets/b.md')                      # to be removed: `b` leaves the plan
        os.symlink(victim, out / 'manifest.md')
        self.ok(self.CHANGED)
        self.assertEqual('VICTIM', victim.read_text())
        self.assertEqual(1, victim.stat().st_nlink)                # the extra name for the victim is gone, the victim is not
        self.assertEqual(['a.md', 'c.md', 'e1.md'], sorted(p.name for p in (out / 'tickets').iterdir()))
        for name in ('tickets/a.md', 'manifest.md'):
            self.assertFalse((out / name).is_symlink(), name)

    def test_a_link_at_a_path_emit_never_wrote_is_refused(self):
        self.ok(self.BASE)
        victim = self.write('victim.txt', 'VICTIM')
        os.symlink(victim, self.dir / 'out/tickets/c.md')           # `c` is new in CHANGED and was never written by emit
        err = self.refused(self.CHANGED)
        self.assertIn('tickets/c.md', err)
        self.assertEqual('VICTIM', victim.read_text())

    def test_the_index_being_a_symlink_is_refused(self):
        self.ok(self.BASE)
        target = self.write('elsewhere.txt', 'x')
        (self.dir / 'out/emit-index.txt').unlink()
        (self.dir / 'out/emit-index.txt').symlink_to(target)
        self.refused(self.CHANGED)
        self.assertEqual('x', target.read_text())

    def test_without_an_index_only_byte_identical_files_are_accepted(self):
        self.ok(self.BASE)
        (self.dir / 'out/emit-index.txt').unlink()
        self.ok(self.BASE)                                           # identical bytes: nothing of anyone's is overwritten
        (self.dir / 'out/emit-index.txt').unlink()
        self.refused(self.CHANGED)                                   # a changed document would replace a file nobody vouches for

    def interrupted(self, text, fail_on):
        real = P._write_file
        calls = []

        def failing(*args, **kwargs):
            calls.append(args)
            if len(calls) == fail_on:
                raise OSError('disk full')
            return real(*args, **kwargs)
        with mock.patch.object(P, '_write_file', failing):
            code, _, err = self.emit(text)
        self.assertEqual(2, code, err)

    def test_an_interrupted_emit_can_be_repeated(self):
        self.ok(self.BASE)
        self.interrupted(self.CHANGED, fail_on=3)       # the index, then manifest.md are written; tickets/a.md fails
        self.ok(self.CHANGED)                            # the same plan again completes
        self.assertEqual(['a.md', 'c.md', 'e1.md'], sorted(p.name for p in (self.dir / 'out/tickets').iterdir()))

    def test_after_an_interrupted_emit_a_different_plan_is_accepted(self):
        self.ok(self.BASE)
        self.interrupted(self.CHANGED, fail_on=3)        # now some files hold old content and some new
        third = plan([epic('e1', [task('a', sections={'Goal': 'a third goal'})])])
        self.ok(third)
        self.assertEqual(['a.md', 'e1.md'], sorted(p.name for p in (self.dir / 'out/tickets').iterdir()))
        _, entries = parse_manifest((self.dir / 'out/manifest.md').read_bytes())
        self.assertEqual(['e1', 'a'], [e['key'] for e in entries])

    def test_a_file_edited_while_emit_runs_is_not_deleted(self):
        self.ok(self.BASE)
        edited = self.dir / 'out/tickets/b.md'               # `b` is stale in CHANGED
        real = P._write_file
        state = {'done': False}

        def editing(out_fd, target_fd, name, data, counter):
            real(out_fd, target_fd, name, data, counter)
            if name != P.INDEX_NAME and not state['done']:
                state['done'] = True
                edited.write_text('edited meanwhile')
        with mock.patch.object(P, '_write_file', editing):
            self.emit(self.CHANGED)
        self.assertEqual('edited meanwhile', edited.read_text())

    def during_emit(self, text, change, *, after='index', out='out'):
        """Run emit on `text`; `change()` runs once, right after the first write of the index (after='index') or of
        the first data file (after='data'). Returns (exit code, stderr)."""
        real = P._write_file
        state = {'done': False}

        def hooked(out_fd, target_fd, name, data, counter):
            real(out_fd, target_fd, name, data, counter)
            if not state['done'] and (name == P.INDEX_NAME) == (after == 'index'):
                state['done'] = True
                change()
        with mock.patch.object(P, '_write_file', hooked):
            code, _, err = self.emit(text, out=out)
        self.assertTrue(state['done'])
        return code, err

    def test_a_document_edited_while_emit_runs_is_not_overwritten(self):
        for after in ('index', 'data'):
            with self.subTest(after=after):
                out = 'o-' + after
                self.ok(self.BASE, out=out)
                a = self.dir / out / 'tickets/a.md'                       # `a` is replaced in CHANGED
                code, err = self.during_emit(self.CHANGED, lambda a=a: a.write_text('edited meanwhile'), after=after, out=out)
                self.assertEqual(2, code, err)
                self.assertTrue(err.startswith('error: '), err)
                self.assertIn('tickets/a.md', err)
                self.assertEqual('edited meanwhile', a.read_text())
                self.assertEqual([], [p.name for p in (self.dir / out).rglob('*') if p.name.startswith('.emit-')])

    def test_a_file_added_while_emit_runs_is_not_overwritten(self):
        self.ok(self.BASE)
        c = self.dir / 'out/tickets/c.md'                       # `c` is new in CHANGED: absent when emit looked
        self.assertFalse(c.exists())
        code, err = self.during_emit(self.CHANGED, lambda: c.write_text('added meanwhile'))
        self.assertEqual(2, code, err)
        self.assertIn('tickets/c.md', err)
        self.assertEqual('added meanwhile', c.read_text())

    def test_a_manifest_edited_or_added_while_emit_runs_is_not_overwritten(self):
        self.ok(self.BASE)
        manifest = self.dir / 'out/manifest.md'
        code, err = self.during_emit(self.CHANGED, lambda: manifest.write_text('edited manifest'))
        self.assertEqual(2, code, err)
        self.assertEqual('edited manifest', manifest.read_text())
        added = self.dir / 'fresh/manifest.md'                           # a directory emit creates itself
        code, err = self.during_emit(self.BASE, lambda: added.write_text('added manifest'), out='fresh')
        self.assertEqual(2, code, err)
        self.assertEqual('added manifest', added.read_text())

    def test_a_link_put_in_place_while_emit_runs_is_not_followed_or_replaced(self):
        self.ok(self.BASE)
        victim = self.write('victim.txt', 'VICTIM')
        c = self.dir / 'out/tickets/c.md'
        code, err = self.during_emit(self.CHANGED, lambda: os.symlink(victim, c))
        self.assertEqual(2, code, err)
        self.assertTrue(c.is_symlink())
        self.assertEqual('VICTIM', victim.read_text())

    def test_a_file_that_still_holds_what_emit_wrote_is_replaced_in_the_same_race(self):
        self.ok(self.BASE)
        code, err = self.during_emit(self.CHANGED, lambda: None)
        self.assertEqual(0, code, err)

    def test_a_file_changed_back_to_what_emit_wrote_before_the_replacement_is_replaced(self):
        self.ok(self.BASE)
        a = self.dir / 'out/tickets/a.md'
        original = a.read_bytes()

        def change():
            a.write_bytes(b'transient')
            a.write_bytes(original)
        code, err = self.during_emit(self.CHANGED, change)
        self.assertEqual(0, code, err)
        self.assertNotEqual(original, a.read_bytes())

    # ---- the checks around the index and the directory modes ----------------------------------------

    def test_a_group_or_other_writable_tickets_directory_is_refused_and_nothing_is_written(self):
        for mode in (0o770, 0o720, 0o702, 0o777, 0o707):
            with self.subTest(mode=oct(mode)):
                out = 'o%o' % mode
                self.ok(self.BASE, out=out)
                os.chmod(self.dir / out / 'tickets', mode)
                before = self.snapshot(self.dir / out)
                code, stdout, stderr = self.emit(self.CHANGED, out=out)
                self.assertEqual(2, code, (stdout, stderr))
                self.assertIn('the tickets directory must be owned by you and not writable by group or others', stderr)
                self.assertEqual(before, self.snapshot(self.dir / out))
                self.assertEqual(mode, stat.S_IMODE((self.dir / out / 'tickets').stat().st_mode))

    def test_a_group_or_other_writable_output_directory_is_refused_even_with_the_files_in_place(self):
        self.ok(self.BASE)
        os.chmod(self.dir / 'out', 0o750 | 0o002)
        code, _, err = self.emit(self.BASE)
        self.assertEqual(2, code, err)
        self.assertIn('the output directory must be owned by you', err)

    def test_an_index_hash_vouches_only_for_its_own_path(self):
        self.ok(self.BASE)
        out = self.dir / 'out'
        a_bytes = (out / 'tickets/a.md').read_bytes()
        # `c` is new in CHANGED and was never written by emit; the user's file there equals what emit wrote at tickets/a.md
        (out / 'tickets/c.md').write_bytes(a_bytes)
        err = self.refused(self.CHANGED)
        self.assertIn('tickets/c.md', err)
        self.assertEqual(a_bytes, (out / 'tickets/c.md').read_bytes())
        (out / 'tickets/c.md').unlink()
        # `b` leaves the plan, so it would be deleted; the user's file there equals what emit wrote at tickets/a.md
        (out / 'tickets/b.md').write_bytes(a_bytes)
        err = self.refused(self.CHANGED)
        self.assertIn('tickets/b.md', err)
        self.assertEqual(a_bytes, (out / 'tickets/b.md').read_bytes())
        # the manifest path is no different: another path's content does not vouch for it
        (out / 'tickets/b.md').unlink()
        self.ok(self.BASE)
        (out / 'manifest.md').write_bytes(a_bytes)
        self.refused(self.CHANGED)
        self.assertEqual(a_bytes, (out / 'manifest.md').read_bytes())

    def test_an_index_in_a_slightly_wrong_form_is_refused_even_for_an_identical_plan(self):
        self.ok(self.BASE)
        index = self.dir / 'out/emit-index.txt'
        good = index.read_text()
        lines = good.split('\n')
        first = lines[1]
        digest_hex, path = first.split('  ', 1)
        cases = {'no final newline': good.rstrip('\n'), 'two final newlines': good + '\n', 'uppercase hash': good.replace(digest_hex, digest_hex.upper(), 1),
                 'short hash': good.replace(first, digest_hex[:63] + '  ' + path, 1), 'long hash': good.replace(first, digest_hex + '0  ' + path, 1),
                 'one space': good.replace(first, digest_hex + ' ' + path, 1), 'crlf': good.replace('\n', '\r\n'),
                 'trailing space': good.replace(first, first + ' ', 1), 'blank line inside': good.replace(first, '\n' + first, 1)}
        for name, content in cases.items():
            with self.subTest(index=name):
                index.write_text(content, newline='')
                os.chmod(index, 0o600)
                err = self.refused(self.BASE)
                self.assertIn('emit-index.txt', err)
                self.assertEqual(content, index.read_text(newline=''))

    def test_a_symlinked_index_with_the_right_content_is_refused_even_for_an_identical_plan(self):
        self.ok(self.BASE)
        index = self.dir / 'out/emit-index.txt'
        copy = self.write('index-copy.txt', index.read_text())
        index.unlink()
        index.symlink_to(copy)
        before = copy.read_bytes()
        err = self.refused(self.BASE)
        self.assertIn('emit-index.txt', err)
        self.assertTrue(index.is_symlink())
        self.assertEqual(before, copy.read_bytes())

    def test_a_file_that_is_already_identical_is_not_rewritten(self):
        self.ok(self.BASE)
        out = self.dir / 'out'
        paths = [out / 'manifest.md', *sorted((out / 'tickets').iterdir())]
        before = {p: (p.stat().st_ino, p.stat().st_mtime_ns, p.stat().st_ctime_ns) for p in paths}
        real, written = P._write_file, []

        def spy(out_fd, target_fd, name, data, counter):
            written.append(name)
            return real(out_fd, target_fd, name, data, counter)
        with mock.patch.object(P, '_write_file', spy):
            self.ok(self.BASE)
        self.assertEqual([P.INDEX_NAME, P.INDEX_NAME], written)          # only the index, before and after
        self.assertEqual(before, {p: (p.stat().st_ino, p.stat().st_mtime_ns, p.stat().st_ctime_ns) for p in paths})
        written.clear()
        with mock.patch.object(P, '_write_file', spy):
            self.ok(self.CHANGED)
        self.assertEqual({'manifest.md', 'a.md', 'c.md', P.INDEX_NAME}, set(written))     # e1 is identical and untouched
        self.assertNotIn('e1.md', written)

    def test_problems_are_listed_in_path_order_whatever_the_directory_order(self):
        names = ['zeta.md', 'alpha.md', 'mid.md', 'beta.txt', 'Zed.md']
        real = os.listdir
        for number, reverse in enumerate((False, True)):
            out = 'o%d' % number
            (self.dir / out / 'tickets').mkdir(parents=True, mode=0o700)
            os.chmod(self.dir / out, 0o700)
            for name in (reversed(names) if reverse else names):
                (self.dir / out / 'tickets' / name).write_text('mine')
            (self.dir / out / 'manifest.md').write_text('mine')
            listing = lambda fd, reverse=reverse: sorted(real(fd), reverse=reverse)      # the directory order the tool is handed
            with mock.patch.object(P.os, 'listdir', listing):
                code, _, err = self.emit(plan([epic('e1', [task('a')])]), out=out)
            self.assertEqual(2, code, err)
            listed = [line for line in err.split('\n') if line.startswith('  ')]
            expected = ['manifest.md', *('tickets/' + n for n in sorted(names))]
            self.assertEqual(expected, [next(path for path in expected if path in line) for line in listed], err)

    def test_the_index_lists_paths_and_digests_in_sorted_order(self):
        a, b, c = '1' * 64, '2' * 64, '3' * 64
        entries = {'tickets/b.md': {c, a}, 'manifest.md': {b}, 'tickets/a.md': {b, c, a}}
        expected = '\n'.join([P.INDEX_HEADER, '%s  manifest.md' % b, '%s  tickets/a.md' % a, '%s  tickets/a.md' % b, '%s  tickets/a.md' % c,
                              '%s  tickets/b.md' % a, '%s  tickets/b.md' % c]) + '\n'
        self.assertEqual(expected.encode(), P.render_index(entries))
        self.assertEqual(P.render_index(entries), P.render_index({k: set(reversed(sorted(v))) for k, v in reversed(list(entries.items()))}))
        self.assertEqual({'manifest.md': {b}, 'tickets/a.md': {a, b, c}, 'tickets/b.md': {a, c}}, P.parse_index(expected.encode()))

    def test_an_index_that_vouches_for_old_and_new_content_is_sorted_and_repeatable(self):
        self.ok(self.BASE)
        self.interrupted(self.CHANGED, fail_on=3)        # the merged index (old and new digests) stays; some files are old, some new
        lines = (self.dir / 'out/emit-index.txt').read_text().split('\n')
        self.assertEqual(P.INDEX_HEADER, lines[0])
        self.assertEqual('', lines[-1])
        body = [tuple(reversed(line.split('  ', 1))) for line in lines[1:-1]]
        self.assertEqual(sorted(body), body)
        self.assertGreater(len(body), len({path for path, _ in body}), 'a path should hold both the old and the new digest')
        self.assertEqual(len(body), len(set(body)))
        before = (self.dir / 'out/emit-index.txt').read_bytes()
        self.interrupted(self.CHANGED, fail_on=3)
        self.assertEqual(before, (self.dir / 'out/emit-index.txt').read_bytes())

    def test_the_whole_directory_is_checked_before_the_first_write(self):
        self.ok(self.BASE)
        (self.dir / 'out/tickets/zzz-last.txt').write_text('mine')
        with mock.patch.object(P, '_write_file', side_effect=AssertionError('a file was written')):
            code, _, err = self.emit(self.CHANGED)
        self.assertEqual(2, code, err)
        self.assertIn('nothing was written', err)

    def test_the_output_directory_is_not_created_when_it_is_refused(self):
        code, _, err = self.emit(self.BASE, out='fresh/sub')
        self.assertEqual(0, code, err)
        (self.dir / 'fresh/sub/tickets/x.md').write_text('mine')
        self.refused(self.CHANGED, out='fresh/sub')

    def test_linear_output_follows_the_same_rules(self):
        text = plan([epic('e1', [task('a')])], front={'backend': 'linear'})
        self.ok(text, out='lin')
        (self.dir / 'lin/tickets/mine.md').write_text('mine')
        self.refused(plan([epic('e1', [task('b')])], front={'backend': 'linear'}), out='lin')


# ---- robustness ---------------------------------------------------------------------------------

class RobustnessTests(Base):
    JUNK = ['## Epic zz: Extra', '### Task zz: Extra', '#### Context', '#### Write paths', '```', '~~~~', '---', 'Depends on: nobody', 'Stage: 0',
            '[blocking] question', '- [ ] Docs: x', '# H1', '##### deep', '\u2028', '\u200b', 'Kind: chore', '', '    ', '#' * 7 + ' x', 'Depends on: none']

    def test_random_mutations_never_raise_and_clean_results_always_emit(self):
        import random
        rng = random.Random(20261229)
        source = FIXTURE.read_text().split('\n')
        clean = 0
        for _round_number in range(500):
            lines = list(source)
            for _ in range(rng.randint(1, 4)):
                op = rng.choice(('delete', 'duplicate', 'swap', 'insert', 'replace'))
                i = rng.randrange(len(lines))
                if op == 'delete':
                    del lines[i]
                elif op == 'duplicate':
                    lines.insert(i, lines[i])
                elif op == 'swap':
                    j = rng.randrange(len(lines))
                    lines[i], lines[j] = lines[j], lines[i]
                elif op == 'insert':
                    lines.insert(i, rng.choice(self.JUNK))
                elif lines[i]:
                    k = rng.randrange(len(lines[i]))
                    lines[i] = lines[i][:k] + rng.choice('#`~:-[]x \t') + lines[i][k + 1:]
            parsed, findings = P.analyse('\n'.join(lines))
            if findings:
                self.assertTrue(all(isinstance(n, int) and isinstance(m, str) for n, m in findings))
                continue
            clean += 1
            batch = P.build_batch(parsed, {})
            self.assertEqual(len(parsed.epics) + len(parsed.tasks), len(batch['items']) + len(batch['remaining']))
            for item in batch['items']:
                fields, body = split_document(batch['documents'][item.key])
                if isinstance(item, P.Task):
                    self.assertEqual(expected_body({n: v[1] for n, v in item.sections.items()}), body)
        self.assertGreater(clean, 0)          # the mutations are not all rejected, so the property above was exercised

    def test_a_thousand_ticket_plan_is_checked_and_emitted_in_reasonable_time(self):
        import time
        text = chain_plan(10, 99)
        started = time.monotonic()
        self.assertEqual(0, self.check(text)[0])
        code, out, err = self.emit(text)
        self.assertEqual((0, ''), (code, err), out)
        self.assertLess(time.monotonic() - started, 30)


# ---- properties of the file itself --------------------------------------------------------------

# What the tool may import and which attributes of each module it may use. Anything else is a change to the statement that the
# tool runs no other program, opens no network connection and evaluates nothing, so it has to be made here on purpose.
ALLOWED_MODULE_ATTRIBUTES = {
    'argparse': {'ArgumentParser'},
    'dataclasses': {'dataclass', 'field'},
    'hashlib': {'sha256'},
    'json': {'dumps'},
    'os': {'O_CLOEXEC', 'O_CREAT', 'O_DIRECTORY', 'O_EXCL', 'O_NOFOLLOW', 'O_NONBLOCK', 'O_RDONLY', 'O_WRONLY',
           'close', 'fchmod', 'fdopen', 'fstat', 'fsync', 'getcwd', 'getpid', 'getuid', 'listdir', 'mkdir', 'open', 'path', 'rename', 'stat', 'umask',
           'unlink', 'urandom'},
    're': {'IGNORECASE', 'compile', 'escape', 'fullmatch'},
    'stat': {'S_ISDIR', 'S_ISLNK', 'S_ISREG', 'S_ISVTX'},
    'sys': {'exit', 'stderr'},
    'unicodedata': {'category', 'unidata_version'},
}
ALLOWED_OS_PATH = {'abspath', 'dirname', 'isabs', 'join', 'realpath', 'split'}
EVALUATING_CALLS = {'eval', 'exec', 'compile', '__import__', 'open', 'globals', 'locals', 'vars'}


def outside_the_allow_list(source):
    """Every import, module attribute or call that the source uses beyond ALLOWED_MODULE_ATTRIBUTES."""
    tree = ast.parse(source)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    problems, imported = [], set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_MODULE_ATTRIBUTES or alias.asname is not None:
                    problems.append(f'line {node.lineno}: import {alias.name}' + (f' as {alias.asname}' if alias.asname else ''))
                else:
                    imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            problems.append(f'line {node.lineno}: from {node.module} import ...')
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in imported and not (isinstance(parents.get(node), ast.Attribute) and parents[node].value is node):
            problems.append(f'line {node.lineno}: the module {node.id} is used other than by attribute')
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in imported:
            if node.attr not in ALLOWED_MODULE_ATTRIBUTES[node.value.id]:
                problems.append(f'line {node.lineno}: {node.value.id}.{node.attr}')
        elif (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute) and isinstance(node.value.value, ast.Name)
              and (node.value.value.id, node.value.attr) == ('os', 'path') and node.attr not in ALLOWED_OS_PATH):
            problems.append(f'line {node.lineno}: os.path.{node.attr}')
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in EVALUATING_CALLS:
                problems.append(f'line {node.lineno}: {node.func.id}()')
            elif node.func.id in ('getattr', 'setattr', 'delattr') and node.args and isinstance(node.args[0], ast.Name) and node.args[0].id in imported:
                problems.append(f'line {node.lineno}: {node.func.id}() on the module {node.args[0].id}')
    return problems


class SourceTests(unittest.TestCase):
    @unittest.skipIf(sys.version_info < (3, 10), 'sys.stdlib_module_names exists from Python 3.10; the allow-list test below covers the same ground')
    def test_standard_library_only(self):
        tree = ast.parse(TOOL.read_text())
        modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules |= {a.name.split('.')[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                modules.add((node.module or '').split('.')[0])
        self.assertEqual(set(), modules - set(sys.stdlib_module_names))

    def test_the_tool_uses_only_the_allowed_modules_os_functions_and_calls(self):
        source = TOOL.read_text()
        self.assertEqual([], outside_the_allow_list(source))
        # The allow-list is not wider than the tool: each entry is used, so a removed use is noticed too.
        used = {(n.value.id, n.attr) for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                and n.value.id in ALLOWED_MODULE_ATTRIBUTES}
        self.assertEqual({(m, a) for m, attrs in ALLOWED_MODULE_ATTRIBUTES.items() for a in attrs}, used)
        used_path = {n.attr for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Attribute)
                     and isinstance(n.value.value, ast.Name) and (n.value.value.id, n.value.attr) == ('os', 'path')}
        self.assertEqual(ALLOWED_OS_PATH, used_path)

    def test_the_allow_list_check_flags_other_programs_networks_and_evaluation(self):
        planted = (
            'import subprocess', 'import socket', 'import urllib.request', 'import ctypes', 'import importlib', 'import pickle',
            'import shlex', 'import marshal', 'import runpy', 'import multiprocessing', 'import pty', 'import http.client', 'import os as o',
            'from os import system', 'from subprocess import run',
            'import os\nos.system("x")', 'import os\nos.popen("x")', 'import os\nos.execv("x", [])', 'import os\nos.posix_spawn("x", [], {})',
            'import os\nos.fork()', 'import os\nos.spawnl(0, "x")', 'import os\nos.startfile("x")', 'import os\nos.environ',
            'import os\nos.path.expanduser("~")', 'import os\nrun = os.system', 'import os\nx = os', 'import os\ngetattr(os, "system")("x")',
            'import json\njson.loads("{}")', 'import json\njson.load(None)', 'import sys\nsys.modules', 'import re\nre.sub',
            'eval("1")', 'exec("1")', 'compile("1", "x", "exec")', '__import__("subprocess")', 'open("x")', 'globals()', 'vars()',
        )
        for source in planted:
            with self.subTest(source=source):
                self.assertTrue(outside_the_allow_list(source), source)
        for source in ('import os\nos.fstat(0)', 'import os\nos.path.abspath("x")', 'import os\nos.path.realpath("x")', 'import os\nos.getcwd()', 'import json\njson.dumps({})', 'x = getattr(object(), "name", None)'):
            with self.subTest(source=source):
                self.assertEqual([], outside_the_allow_list(source))

    def test_help_documents_every_command_and_flag(self):
        proc = subprocess.run([sys.executable, '-I', str(TOOL), '--help'], capture_output=True, text=True)
        self.assertEqual(0, proc.returncode)
        for word in ('check', 'digest', 'emit', 'init'):
            self.assertIn(word, proc.stdout)
        proc = subprocess.run([sys.executable, '-I', str(TOOL), 'emit', '--help'], capture_output=True, text=True)
        for flag in ('--out', '--map', '--digest'):
            self.assertIn(flag, proc.stdout)
        self.assertIn('Exit status', subprocess.run([sys.executable, '-I', str(TOOL), '--help'], capture_output=True, text=True).stdout)

    def test_the_file_is_executable_text_with_a_main(self):
        text = TOOL.read_text()
        self.assertTrue(text.startswith('#!/usr/bin/env python3\n'))
        self.assertIn("if __name__ == '__main__':\n    sys.exit(main())", text)
        self.assertIsNone(re.search(r'[^\x00-\x7f]', text), 'keep the tool ASCII-only')


if __name__ == '__main__':
    unittest.main()
