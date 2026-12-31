"""Planning text after review: the one plan revision, ready-work reads, server mode, project creation, the delegation
rule's two lines, section limits, the nobody-to-ask stop and Task-Clerk's default backend.

Expected phrases are written out here from the design. Each assertion fails on the text as it was before the change.
"""
import re
import sys
import unittest

import no_taskmaster  # noqa: F401
import test_install as helpers

I, BASE = helpers.I, helpers.BASE
sys.path[:0] = [str(BASE / 'scripts'), str(BASE / 'evals')]


def read(path):
    return (BASE / path).read_text(encoding='utf-8')


BUILD = 'templates/build-plan.md'
CREATE = 'templates/create-plan.md'
COORDINATOR = 'templates/coordinator.md'
SKILL = 'skills/tokenmiser-tasks/SKILL.md'
PLANNING = 'skills/tokenmiser-tasks/references/planning.md'
REVIEW = 'skills/tokenmiser-tasks/references/plan-review.md'
EXECUTION = 'skills/tokenmiser-tasks/references/execution.md'
BRIEF = re.compile(r'```text\nLEVEL: 1     MODE: normalise \| preview \| create\n.*?```', re.S)


def between(text, start, end=None):
    """The text from `start` up to `end` (or to the end), failing loudly if a marker is missing."""
    assert start in text, start
    rest = text.split(start, 1)[1]
    return rest if end is None else rest.split(end, 1)[0]


class ReviewRevisionTests(unittest.TestCase):
    """Item 1: both planners are told how to receive findings, and the three texts agree."""

    def test_create_plan_revises_its_own_plan_in_place_from_the_report(self):
        text = read(CREATE)
        self.assertIn('`REVIEW REPORT: <path>` appears only in the one revision that follows a Reviewer verdict of `changes-required`', text)
        paragraph = between(text, '`REVIEW REPORT: <path>` appears only', '\n\n')
        for fragment in ('revise the plan at that path in place', 'never write another plan file', 'fix each blocking finding',
                         'keep `status: draft`', 'rerun `check` until it exits 0', 'return `Status: draft-ready`'):
            self.assertIn(fragment, paragraph)

    def test_build_plan_brief_has_the_line_and_normalise_revises_its_own_plan(self):
        for path in (BUILD, PLANNING):
            blocks = BRIEF.findall(read(path))
            self.assertEqual(1, len(blocks), path)
            self.assertIn('REVIEW REPORT: <path>                     (normalise, revision only; the brief says whether PLAN is yours or the owner\'s)', blocks[0], path)
        self.assertEqual(BRIEF.findall(read(BUILD)), BRIEF.findall(read(PLANNING)))
        mode = between(read(BUILD), '## MODE normalise', '## MODE preview')
        for fragment in ('With `REVIEW REPORT`', 'the one revision after a verdict of `changes-required`',
                         'Your own earlier normalised plan: read the report, revise that plan in place and never create another',
                         'fix each blocking finding', 'keep `status: draft`', 'rerun `check` until it exits 0', 'return `Status: draft-ready`'):
            self.assertIn(fragment, mode)
        self.assertIn('which you only read, unless the brief has `REVIEW REPORT`', read(BUILD))

    def test_skill_review_reference_and_planning_agree(self):
        step3 = between(read(SKILL), '3. Review:', '\n4. ')
        part2 = between(read(REVIEW), '- `changes-required`:', '\n- `incomplete`')
        planning = read(PLANNING)
        for name, text in (('SKILL step 3', step3), ('plan-review', part2)):
            for fragment in ('`REVIEW REPORT: <path>`', 'in place', 'Create-Plan', '`MODE: normalise`', 'own', 'unedited', '.tokenmiser/handoff/'):
                self.assertIn(fragment, text, name)
            self.assertNotIn('author revises once', text, name)
        for fragment in ('`REVIEW REPORT: <path>`', 'revises that plan in place', 'never creates another', 'keeps `status: draft`', 'reruns `check`'):
            self.assertIn(fragment, planning)
        self.assertIn('one re-review', step3)
        self.assertIn('re-reviewed once', part2)


class ReadyWorkTests(unittest.TestCase):
    """Item 2: Build-Plan may read ready work, through Task-Clerk, for the stage-1 check."""

    def test_ready_work_is_a_read_and_has_an_operation_row(self):
        text = read(BUILD)
        self.assertNotIn('defer, ready work and blocked work are execution operations', text)
        self.assertIn('Start, return to ready, close, defer and blocked work are execution operations; you never run them.', text)
        self.assertIn('Ready work you only read, through Task-Clerk in `retrieve` mode, for the stage-1 check in step 7.', text)
        rows = [line for line in between(text, '| Operation | Taskmaster | Linear MCP |', '\n\n').splitlines() if line.startswith('| Ready work |')]
        self.assertEqual(1, len(rows))
        self.assertIn('`board ready` with the labels', rows[0])
        self.assertIn('with every blocker completed', rows[0])
        self.assertIn('the stage-1 ready list (labels `plan-<slug>` and `stage-1`)', between(text, '\n7. Verify', '\n\n'))


class ServerModeTests(unittest.TestCase):
    """Item 3: one rule for `backend info --project`, an early stop, no import without links, escalate exit 4."""

    RULE = 'with `--project <key>` once the project exists, without it before then'

    def test_the_project_rule_reads_the_same_everywhere_and_step_2_defers_to_it(self):
        for path in (BUILD, PLANNING, SKILL):
            self.assertEqual(1, read(path).count(self.RULE), path)
        build = read(BUILD)
        self.assertIn('(`mode` is then `null`: read `configured_mode`)', build)
        step2 = between(build, '\n2. Have Task-Clerk find the project.', '\n3. ')
        self.assertIn('as the server-mode bullet says', step2)
        self.assertNotIn('backend info --project', step2)

    def test_never_import_without_the_links(self):
        build = read(BUILD)
        self.assertIn('Never import without the parent and dependency links.', between(build, '- Server mode.', '\n- Taskmaster allows'))
        self.assertIn('never imports without the parent and dependency links', read(PLANNING))

    def test_the_early_backend_check_stops_on_server_mode(self):
        step3 = between(read(SKILL), '3. Through Task-Clerk, check the backend', '\n\n')
        self.assertIn('a reported `configured_mode` or `mode` of `server`, stop and report', step3)
        self.assertIn('Linear: the Linear tools are available and the team key exists; if not, stop and report.', step3)

    def test_a_refused_create_or_dependency_in_the_blocker_route_is_escalated(self):
        for path in (COORDINATOR, EXECUTION):
            text = read(path)
            route = between(text, 'Dependency ticket.', 'Follow-up.')
            self.assertIn('If the backend refuses the create or the dependency (exit 4, which Task-Clerk returns as `blocked`), escalate it; never retry it or work round it.', route, path)
            self.assertIn('a create or dependency the backend refuses (exit 4)', between(text, 'Escalate to the main thread for:', '\n'), path)


class ProjectCreationTests(unittest.TestCase):
    """Item 4: a project is created only when `PROJECT TO CREATE` equals the plan's project; the preview ID is the grant."""

    def test_build_plan_blocks_a_different_project_and_briefs_the_grant(self):
        build = read(BUILD)
        step6 = between(build, '\n6. The main thread starts `create`', '\n7. Verify')
        self.assertIn("If `PROJECT TO CREATE` differs from the plan's `project`, stop with `Status: blocked`", step6)
        self.assertIn("Brief the creation with the `APPROVED PREVIEW` decision ID as Task-Clerk's grant.", step6)
        self.assertLess(step6.index('differs from'), step6.index('names a project that is still missing'))
        self.assertIn("only when `PROJECT TO CREATE` names it and equals the plan's `project`", build)

    def test_planning_reference_says_the_same(self):
        create = next(l for l in read(PLANNING).splitlines() if l.startswith('- `create`:'))
        self.assertIn("only if `PROJECT TO CREATE` equals the plan's `project`, otherwise it returns `blocked`", create)
        self.assertIn("the approved preview's decision ID is Task-Clerk's grant", create)


class DelegationRuleTests(unittest.TestCase):
    """Item 5: the decision-log duty and the planning clause are conditional, so installs without tasks keep their meaning."""

    def line(self, text, prefix):
        return next(l for l in text.splitlines() if l.startswith(prefix))

    def test_logging_is_owed_only_where_a_decision_log_exists(self):
        for roles in (['investigator'], ['tasks'], None):
            line = self.line(I.delegation_text(roles), '- Source precedence.')
            self.assertIn('so where a decision log exists the main thread logs every decision a sub-agent relies on and cites its ID.', line)
            self.assertNotIn('so the main thread logs every decision', line)

    def test_planning_stays_local_unless_the_workflow_line_hands_it_on(self):
        for roles in (['investigator'], ['task-clerk'], ['tasks'], None):
            line = self.line(I.delegation_text(roles), '- Specialist routing.')
            self.assertIn('Keep planning (unless a line of this rule hands it to planning agents), decisions, narrow known-location reads and acceptance checks local;', line)
            self.assertNotIn('Keep planning, decisions', line)
        # Without the group no line of the rule names planning agents or the workflow; with it, one line hands planning on.
        for word in ('Task workflow', 'Create-Plan', 'Build-Plan', 'Coordinator'):
            self.assertNotIn(word, I.delegation_text(['investigator']))
        self.assertIn('Planning agents draft and import a plan', self.line(I.delegation_text(['tasks']), '- Task workflow.'))


class SectionLimitTests(unittest.TestCase):
    """Item 6: acceptance sections are limited to 65,000 bytes, every other section to 256 KiB."""

    def test_the_two_texts_that_state_a_limit_state_both(self):
        create = next(l for l in read(CREATE).splitlines() if '256 KiB' in l)
        self.assertIn("one section at most 256 KiB, except an epic's `Acceptance` and a task's `Acceptance Criteria`, which are at most 65,000 bytes", create)
        planning = next(l for l in read(PLANNING).splitlines() if '256 KiB' in l)
        self.assertIn("a section of 256 KiB (an epic's `Acceptance` and a task's `Acceptance Criteria` are limited to 65,000 bytes)", planning)

    def test_no_planning_text_gives_256_kib_without_the_exception(self):
        paths = [CREATE, BUILD, COORDINATOR, SKILL, PLANNING, REVIEW, EXECUTION]
        for path in paths:
            for line in read(path).splitlines():
                if re.search(r'256\s*KiB', line):
                    self.assertIn('65,000 bytes', line, path)


class NobodyToAskTests(unittest.TestCase):
    """Item 7: with nobody to ask, stop at the first approval the workflow needs."""

    def test_stop_at_the_first_approval_and_create_nothing(self):
        text = between(read(SKILL), '## Nobody to ask', '\n## ')
        self.assertIn("stop at the first step that needs the owner's approval (the plan, then the preview), create no tickets and report", text)
        self.assertNotIn('stop after the preview', text)
        self.assertIn('Never approve for the owner.', text)


class TaskClerkDefaultBackendTests(unittest.TestCase):
    """Item 8: the opening sentence no longer forbids the default backend."""

    def test_template_and_golden_bodies_name_the_default(self):
        old = 'use a backend the brief does not name'
        new = "use a backend other than the brief's (`taskmaster` when it names none)"
        self.assertNotIn(old, read('templates/task-clerk.md'))
        self.assertIn(new, read('templates/task-clerk.md'))
        for profile in ('inherited', 'disabled'):
            golden = read(f'tests/fixtures/task-clerk/rendered-body-{profile}.md')
            self.assertNotIn(old, golden, profile)
            self.assertEqual(1, golden.count(new), profile)
        # The Task backends section already makes taskmaster the default; the two sentences must agree.
        self.assertIn('`taskmaster` is the default when it names none', read('templates/task-clerk.md'))


class ImportChecksTests(unittest.TestCase):
    """Items 9 and 10: status, map rebuild, refused cycle check, entry IDs, batches and the Linear check."""

    def test_preview_and_create_need_an_approved_status(self):
        step1 = between(read(BUILD), '\n1. Run `python3 .claude/tokenmiser/plan_tool.py digest', '\n2. ')
        self.assertIn('If they differ, refuse with `Status: blocked`. Refuse the same way if the plan\'s `status` is not `approved`.', step1)
        self.assertIn("that the plan's status is `approved`", next(l for l in read(PLANNING).splitlines() if l.startswith('- `preview`:')))

    def test_a_re_run_rebuilds_the_map_by_matching_spec_id_to_key(self):
        step3 = between(read(BUILD), '\n3. If the project exists', '\n4. ')
        for fragment in ('After a re-run, rebuild `map.md` from them', "match each ticket's `spec_id` (Linear: the `Spec-ID:` line), which reads `<slug>/<key>`, to its key",
                         'write `<key> <ticket-id>`, one per line'):
            self.assertIn(fragment, step3)
        self.assertIn('rebuilds `map.md` from them by matching each `spec_id` to its key', read(PLANNING))

    def test_each_batch_entry_comes_back_with_key_and_id(self):
        step6 = between(read(BUILD), '\n6. The main thread starts `create`', '\n7. Verify')
        self.assertIn("ask Task-Clerk to return each batch entry's key and ID", step6)
        self.assertIn("asks Task-Clerk for each batch entry's key and ID", read(PLANNING))

    def test_a_refused_cycle_check_is_reported_and_the_graph_is_not_verified(self):
        step7 = between(read(BUILD), '\n7. Verify', '\n\n')
        self.assertIn('(if it is refused with exit 4, report that and do not treat the graph as verified)', step7)
        self.assertIn('If `dependency cycles` is refused (exit 4), it reports that and does not treat the graph as verified.', read(PLANNING))

    def test_skill_says_preview_and_create_repeat_per_batch(self):
        step5 = between(read(SKILL), '\n5. Build-Plan `MODE: preview`', '\n6. ')
        self.assertIn('For a split import, preview and create repeat for each batch, and the owner approves each preview.', step5)
        self.assertIn('so `preview` and `create` repeat for each batch', read(PLANNING))


if __name__ == '__main__':
    unittest.main()
