"""A requester that the delegation rule names is accepted; any other installed worker is still refused.

With the `tasks` group installed, the task-workflow line of the rule names one requester (the Coordinator, acting within
its brief). Engineer, Diagnostics, Documentarian and Reviewer, and the rule lines about them, must accept a commission
import no_taskmaster  # noqa: F401
from it. Both advanced tiers still need explicit authority, and a Coordinator holds that only if its brief grants it. The
role templates never name the Coordinator, because they install without `tasks`, where no such requester exists: there
every other installed worker is refused exactly as before.

The expected wording is written out here. It is never read back from the code under test.
"""
import itertools
import re
import sys
import unittest

import test_install as helpers

I, BASE = helpers.I, helpers.BASE
for sub in ('evals', 'evals/harness', 'scripts', 'tests'):
    sys.path.insert(0, str(BASE / sub))

OLD_SIX = ('investigator', 'diagnostics', 'engineer', 'reviewer', 'documentarian', 'task-clerk')
CONFIGS = {
    'inherited': {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP), 'inherit_mcp': True, 'legacy_inherit': True},
    'native-only': {'server': 'codebase-memory-mcp', 'turns': None, 'tools': [], 'inherit_mcp': False, 'legacy_inherit': False,
                    'shell_profiles': {'documentarian': 'disabled', 'reviewer': 'disabled'}},
}
REQUESTED_ROLES = ('engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'reviewer-advanced', 'documentarian')

# Each pattern matches one sentence that used to refuse every installed worker, so it would also refuse a named requester.
# The old sentence beside it proves that the pattern still catches that wording.
REFUSALS = {
    r'never an installed worker': 'An authorised non-specialist parent (never an installed worker, including `Engineer-Advanced`) MUST delegate',
    r'Other installed specialist workers cannot commission Engineer': 'Other installed specialist workers cannot commission Engineer.',
    r'installed specialist workers cannot commission': 'installed specialist workers cannot commission Engineer.',
    r'Only parent or Engineer tiers commission': 'Only parent or Engineer tiers commission; Diagnostics tiers delegate',
    r'no installed worker commissions review except': 'no installed worker commissions review except the Engineer (either tier)',
    r'Parent alone invokes': 'Parent alone invokes advanced tier with explicit tier/scope/expenditure.',
    r'Explicit parent-authorised': 'Explicit parent-authorised high-risk or model-limited implementation',
    r'parent-managed (Engineer-Advanced|Reviewer-Advanced|Opus escalation)': 'ask your requester for the parent-managed Reviewer-Advanced',
    r'commissioned by the parent or by the (Engineer|requester)': 'commissioned by the parent or by the requester that produced the candidate',
    r'Parent alone invokes replacement': 'Parent alone invokes replacement; Opus returns',
    r'commissioned by an authorised non-specialist parent, or by the Engineer': 'commissioned by an authorised non-specialist parent, or by the Engineer',
}


def definitions(roles, config):
    """Every rendered agent definition, by path, from a selection."""
    return {rel: data.decode() for rel, data in I.render(config, False, roles).items() if rel.startswith('.claude/agents/')}


def rule_lines(roles):
    return [l for l in I.delegation_text(roles).splitlines() if l.startswith('- ')]


def one(lines, prefix):
    found = [l for l in lines if l.startswith(prefix)]
    assert len(found) == 1, (prefix, len(found))
    return found[0]


class RefusalPatternTests(unittest.TestCase):
    def test_each_pattern_matches_the_old_wording_it_stands_for(self):
        for pattern, old in REFUSALS.items():
            with self.subTest(pattern=pattern):
                self.assertRegex(old, pattern)


class WithTasksTests(unittest.TestCase):
    """The `tasks` group closes over every other group, so every definition and every rule line is installed."""

    def test_no_definition_and_no_rule_line_refuses_a_named_requester(self):
        count = 0
        for name, config in CONFIGS.items():
            texts = {**definitions(['tasks'], config), 'rule': I.delegation_text(['tasks'])}
            for rel, text in texts.items():
                for pattern in REFUSALS:
                    with self.subTest(config=name, file=rel, pattern=pattern):
                        self.assertNotRegex(text, pattern)
                        count += 1
        # AGENTS.md carries the same rule text.
        block = I.block_bytes({'created': False, 'newline': 'LF', 'separator': 0}, ['tasks']).decode()
        for pattern in REFUSALS:
            with self.subTest(file='AGENTS.md block', pattern=pattern):
                self.assertNotRegex(block, pattern)
                count += 1
        # Twelve definitions and the rule file under each configuration, plus the AGENTS.md block.
        self.assertEqual(len(REFUSALS) * (len(CONFIGS) * 13 + 1), count)

    def test_the_workflow_line_names_the_requester_and_what_it_may_commission(self):
        line = one(rule_lines(['tasks']), '- Task workflow.')
        for fragment in (
                'A Coordinator working within its brief is a requester that may commission Engineer, Diagnostics, Documentarian and Reviewer, ',
                'and `Engineer-Advanced`, `Diagnostics-Advanced` or `Reviewer-Advanced` only for the tier, scope and budget its brief grants',
                "it may close tickets only with the brief's closure grant and passed gates; only the main thread closes epics and accepts work"):
            self.assertIn(fragment, line)
        self.assertEqual(1, line.count('Reviewer-Advanced'))

    def test_every_role_line_of_the_rule_accepts_the_named_requester(self):
        lines = rule_lines(['tasks'])
        expected = {
            '- Engineering.': 'An authorised non-specialist parent, or an installed worker that a line of this rule names as a requester, MUST delegate approved',
            '- Diagnostics.': 'Only the parent, the Engineer tiers and a requester that a line of this rule names commission Diagnostics;',
            '- Review.': 'An authorised non-specialist parent, or a requester that a line of this rule names, MUST commission fresh independent `Reviewer`',
            '- Documentation.': 'Requesters (an installed worker only where a line of this rule gives it Documentarian) MUST delegate',
        }
        for prefix, sentence in expected.items():
            with self.subTest(line=prefix):
                self.assertIn(sentence, one(lines, prefix))
        self.assertIn('engineer-coordinated default or explicitly requester-coordinated (the parent, or a named requester);', one(lines, '- Diagnostics.'))
        # The Documentation line defers to the lines that give Documentarian to a worker; the workflow line does so by name.
        self.assertIn('Documentarian', one(lines, '- Task workflow.'))

    def test_advanced_tiers_stay_behind_explicit_authority_that_a_named_requester_holds_only_through_its_brief(self):
        lines = rule_lines(['tasks'])
        self.assertIn('a named requester does so only if its own brief grants that tier', one(lines, '- Engineering.'))
        self.assertIn('a named requester has that authority only if its own brief grants it; carry attempts. The commissioner verifies',
                      one(lines, '- Review.'))
        self.assertIn('Only the independent requester with explicit advanced-tier authority for scope/expenditure may invoke `Reviewer-Advanced`',
                      one(lines, '- Review.'))
        self.assertIn('Only the immediate requester with explicit advanced-tier authority for scope/expenditure may invoke `Diagnostics-Advanced`',
                      one(lines, '- Diagnostics.'))
        self.assertIn('a named requester has that authority only if its own brief grants it; carry attempts and confirm terminal state',
                      one(lines, '- Diagnostics.'))
        # A producer never reaches Reviewer-Advanced, and nobody but the producer's requester orders a second review.
        self.assertIn("A producer never commissions `Reviewer-Advanced` and passes a Reviewer's escalation request to its requester.", one(lines, '- Review.'))

    def test_the_review_safeguards_and_acceptance_rules_are_kept(self):
        review = one(rule_lines(['tasks']), '- Review.')
        for fragment in ('a fresh Reviewer that did not produce the candidate', 'the actual diff including untracked and deleted files',
                         'the brief and full report saved unedited in the handoff file',
                         'one request per candidate, again only after the candidate changes or after `incomplete` with the missing input supplied',
                         'Report every verdict', 'must commission the review itself if any safeguard is not evidenced',
                         'the parent alone accepts', 'no other installed worker commissions review except the Engineer (either tier) or Documentarian '
                                                     'that produced the candidate, and that producer only with all of these'):
            self.assertIn(fragment, review)

    def test_the_agents_of_the_workflow_reach_investigator_and_task_clerk_and_no_line_forbids_it(self):
        lines = rule_lines(['tasks'])
        workflow = one(lines, '- Task workflow.')
        self.assertIn('Every agent of this workflow delegates broad discovery to Investigator and every task operation to Task-Clerk.', workflow)
        self.assertIn('Planning agents draft and import a plan for the main thread, which alone reviews and approves it.', workflow)
        # The one line that says who plans does not leave planning to the main thread alone in a way that bars the planners.
        self.assertIn('Parent alone decides the plan and accepts.', one(lines, '- Specialist routing.'))
        self.assertNotIn('Parent alone plans', I.delegation_text(['tasks']))
        # Neither leaf line bars a spawner that is not the parent.
        self.assertIn('Investigator and Task-Clerk are leaves; Task-Clerk requests discovery through its spawner.', one(lines, '- Investigation.'))
        self.assertIn('Agents allowed to spawn do so for Task-Clerk where installed; others ask their spawner.', one(lines, '- Task administration.'))
        # Task operations and discovery are not reserved to the parent anywhere in the rule.
        for prefix in ('- Investigation.', '- Task administration.'):
            self.assertNotRegex(one(lines, prefix), r'(?i)only the parent|parent alone|only parent')
        # The planners' own definitions name exactly these two children.
        for rel in ('.claude/agents/create-plan.md', '.claude/agents/build-plan.md'):
            body = definitions(['tasks'], CONFIGS['inherited'])[rel]
            section = body.split('## Children, MCP and backend', 1)[1].split('\n## ', 1)[0]
            self.assertIn('You may spawn only Investigator', section)
            self.assertIn('Task-Clerk', section)
        coordinator = definitions(['tasks'], CONFIGS['inherited'])['.claude/agents/coordinator.md']
        self.assertIn('Your children, each where installed (else return to the main thread): Engineer, Diagnostics, Documentarian, Reviewer, Investigator, Task-Clerk.', coordinator)
        self.assertIn('Engineer-Advanced, Diagnostics-Advanced and Reviewer-Advanced only when `ADVANCED TIERS` authorises them, within its scope and budget.', coordinator)

    def test_each_requested_role_accepts_the_named_requester_in_its_own_definition(self):
        for name, config in CONFIGS.items():
            texts = definitions(['tasks'], config)
            with self.subTest(config=name):
                for rel in ('.claude/agents/engineer.md', '.claude/agents/engineer-advanced.md'):
                    self.assertIn('from an authorised non-specialist parent, or from a requester that the delegation rule names, not project planning. '
                                  'No other installed worker commissions Engineer.', texts[rel])
                self.assertIn('Sonnet default: ask your requester for Engineer-Advanced only for model-limited or high-risk work; never invoke it yourself.',
                              texts['.claude/agents/engineer.md'])
                self.assertIn('Opus tier: require explicit scope and expenditure approval in your brief, from the parent or from a requester that the '
                              'delegation rule names and whose own brief grants it; no further model escalation.', texts['.claude/agents/engineer-advanced.md'])
                self.assertIn('Explicitly authorised high-risk or model-limited implementation', re.search(r'^description: (.*)$', texts['.claude/agents/engineer-advanced.md'], re.M)[1])
                for rel in ('.claude/agents/diagnostics.md', '.claude/agents/diagnostics-advanced.md'):
                    self.assertIn('belongs to a Reviewer that your requester or the parent commissions', texts[rel])
                    self.assertIn('Receive one engineer-coordinated or requester-coordinated test scope', texts[rel])
                    self.assertIn('the parent alone accepts', texts[rel])
                self.assertIn('Sonnet default tier: ask your requester for Opus escalation for model-limited blockers.', texts['.claude/agents/diagnostics.md'])
                reviewer, advanced = texts['.claude/agents/reviewer.md'], texts['.claude/agents/reviewer-advanced.md']
                self.assertIn('commissioned by an authorised non-specialist parent, by a requester that the delegation rule names, or by the Engineer (either tier) '
                              'or Documentarian that produced the candidate, and never by another installed worker;', reviewer)
                self.assertIn('commissioned only by an independent authorised requester with explicit advanced-tier authority (the parent, or a requester that the '
                              'delegation rule names and whose own brief grants it), never by the Engineer (either tier) or Documentarian that produced the '
                              'candidate nor by any other installed worker; refuse a commission from the producer of the candidate: return `incomplete` naming '
                              'the defect, without reviewing', advanced)
                for text in (reviewer, advanced):
                    self.assertIn('Only the parent, or a requester that the delegation rule names and whose own brief grants it, invokes the advanced tier, '
                                  'with explicit tier/scope/expenditure.', text)
                self.assertIn('Explicitly authorised advanced independent read-only verification', re.search(r'^description: (.*)$', advanced, re.M)[1])
                self.assertIn('commissioned by the parent, by a requester that the delegation rule names, or by the Engineer (either tier) or Documentarian that '
                              'produced the candidate', re.search(r'^description: (.*)$', reviewer, re.M)[1])
                # Documentarian is commissioned by any requester the rule gives it to; its own text never limits that to the parent.
                self.assertNotRegex(texts['.claude/agents/documentarian.md'], r'(?i)only (the )?parent (may|can)|commissioned only by the parent')

    def test_the_role_definitions_never_name_the_coordinator_or_the_planners(self):
        for name, config in CONFIGS.items():
            for rel, text in definitions(['tasks'], config).items():
                if I.role_name(rel) in REQUESTED_ROLES or I.role_name(rel) in ('investigator', 'task-clerk'):
                    for word in ('Coordinator', 'Create-Plan', 'Build-Plan', 'tokenmiser-tasks'):
                        with self.subTest(config=name, file=rel, word=word):
                            self.assertNotIn(word, text)
        for template in ('engineer', 'diagnostics', 'documentarian', 'reviewer', 'investigator', 'task-clerk'):
            self.assertNotIn('Coordinator', (BASE / 'templates' / f'{template}.md').read_text(), template)
        # The one rule line that names the Coordinator is the workflow line; every other line is the same with and without `tasks`.
        named = [l for l in rule_lines(['tasks']) if 'Coordinator' in l]
        self.assertEqual(1, len(named))
        self.assertTrue(named[0].startswith('- Task workflow.'))
        for rel, text in definitions(['tasks'], CONFIGS['inherited']).items():
            if I.role_name(rel) in REQUESTED_ROLES:
                self.assertNotIn('Coordinator', re.search(r'^description: (.*)$', text, re.M)[1], rel)


class WithoutTasksTests(unittest.TestCase):
    """No requester is named, so every other worker is refused as before, in every selection without `tasks`."""

    def selections(self):
        for n in range(1, len(OLD_SIX) + 1):
            yield from itertools.combinations(OLD_SIX, n)

    def test_no_rule_line_or_definition_names_a_requester_without_tasks(self):
        count = 0
        for selection in self.selections():
            roles = list(selection)
            text = I.delegation_text(roles)
            with self.subTest(selection=selection):
                self.assertNotIn('Coordinator', text)
                self.assertNotIn('- Task workflow.', text)
                self.assertNotIn('is a requester that may commission', text)
                for rel, definition in definitions(roles, CONFIGS['inherited']).items():
                    self.assertNotIn('Coordinator', definition, rel)
                count += 1
        self.assertEqual(63, count)

    def test_the_rule_still_refuses_every_other_worker_in_each_selection_that_carries_the_line(self):
        refusals = {
            '- Engineering.': 'Any other installed worker, including `Engineer-Advanced`, never commissions Engineer.',
            '- Diagnostics.': 'Only the parent, the Engineer tiers and a requester that a line of this rule names commission Diagnostics;',
            '- Review.': 'no other installed worker commissions review except the Engineer (either tier) or Documentarian that produced the candidate, '
                         'and that producer only with all of these',
            '- Documentation.': 'Requesters (an installed worker only where a line of this rule gives it Documentarian)',
        }
        groups = {'- Engineering.': 'engineer', '- Diagnostics.': 'diagnostics', '- Review.': 'reviewer', '- Documentation.': 'documentarian'}
        seen = 0
        for selection in self.selections():
            lines = rule_lines(list(selection))
            chosen = I.resolve_roles(list(selection))
            for prefix, sentence in refusals.items():
                if groups[prefix] in chosen:
                    with self.subTest(selection=selection, line=prefix):
                        self.assertIn(sentence, one(lines, prefix))
                        seen += 1
        # Subsets of the six groups whose closure holds the group: engineer 32, diagnostics 48 (its own or Engineer's), reviewer 32, documentarian 32.
        self.assertEqual(32 + 48 + 32 + 32, seen)

    def test_the_named_requester_clauses_name_no_one_without_tasks(self):
        # Without the workflow line, no line gives any worker a requester role, so the clauses admit nobody.
        for selection in self.selections():
            text = I.delegation_text(list(selection))
            with self.subTest(selection=selection):
                self.assertNotRegex(text, r'(?i)is a requester that may commission|acting within its brief')
                self.assertEqual(0, text.count('Coordinator'))

    def test_the_definitions_still_refuse_other_workers_without_tasks(self):
        for selection in self.selections():
            roles = list(selection)
            chosen = I.resolve_roles(roles)
            texts = definitions(roles, CONFIGS['inherited'])
            with self.subTest(selection=selection):
                if 'engineer' in chosen:
                    for rel in ('.claude/agents/engineer.md', '.claude/agents/engineer-advanced.md'):
                        self.assertIn('No other installed worker commissions Engineer.', texts[rel])
                        self.assertNotIn('Coordinator', texts[rel])
                if 'reviewer' in chosen:
                    self.assertIn('and never by another installed worker;', texts['.claude/agents/reviewer.md'])
                    self.assertIn('nor by any other installed worker;', texts['.claude/agents/reviewer-advanced.md'])
                    self.assertIn('refuse a commission from the producer of the candidate', texts['.claude/agents/reviewer-advanced.md'])
                    self.assertNotIn('Commission your own review', texts['.claude/agents/reviewer.md'])
                if 'diagnostics' in chosen:
                    for rel in ('.claude/agents/diagnostics.md', '.claude/agents/diagnostics-advanced.md'):
                        self.assertIn('Do not commission review or substitute a generic agent.', texts[rel])
                        self.assertNotIn('Commission your own review', texts[rel])

    def test_the_templates_hold_no_refusal_pattern_for_a_named_requester_in_any_selection(self):
        # The old refusals are gone with or without `tasks`: the exceptions are clauses that name nobody.
        for selection in self.selections():
            roles = list(selection)
            texts = {**definitions(roles, CONFIGS['inherited']), 'rule': I.delegation_text(roles)}
            for rel, text in texts.items():
                for pattern in REFUSALS:
                    with self.subTest(selection=selection, file=rel, pattern=pattern):
                        self.assertNotRegex(text, pattern)


if __name__ == '__main__':
    unittest.main()
