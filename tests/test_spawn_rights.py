"""Spawn rights among the existing roles: tool surface, evaluator edges, rule text and role templates.

The permitted-edge table below is written out by hand from the approved design and is the oracle for every
evaluator that encodes who may spawn whom. It is never derived from the code under test.
"""
import hashlib
import itertools
import json
import re
import sys
import unittest

import no_taskmaster  # noqa: F401
from test_cbm_utilisation import U, export, native
import test_install as helpers
from test_operation_routing_rc6 import call, labels, ordered
from test_specialist_routing import events

I, BASE = helpers.I, helpers.BASE
for sub in ('evals', 'evals/harness', 'scripts', 'tests'):
    sys.path.insert(0, str(BASE / sub))
import capability_audit as A
import delegation_graph as G
import operation_routing as audit
import release_oracle as RO

ROLES9 = ('investigator', 'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced',
          'reviewer', 'reviewer-advanced', 'documentarian', 'task-clerk')
ENGINEER_CHILDREN = frozenset(('investigator', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'documentarian', 'task-clerk'))
# Diagnostics-Advanced and Reviewer-Advanced always need explicit authority; the table names the edges
# the role graph may carry. A producer reaches Reviewer, not Reviewer-Advanced.
SPAWN = {
    'parent': frozenset(ROLES9),
    'engineer': ENGINEER_CHILDREN, 'engineer-advanced': ENGINEER_CHILDREN,
    'diagnostics': frozenset(('investigator', 'task-clerk')), 'diagnostics-advanced': frozenset(('investigator', 'task-clerk')),
    'documentarian': frozenset(('investigator', 'reviewer', 'task-clerk')),
    'reviewer': frozenset(('investigator', 'task-clerk')), 'reviewer-advanced': frozenset(('investigator', 'task-clerk')),
    'investigator': frozenset(), 'task-clerk': frozenset(),
}
# The graph every release up to the one before these rights scored against.
OLD_SPAWN = {
    'engineer': frozenset(('investigator', 'diagnostics', 'diagnostics-advanced')),
    'engineer-advanced': frozenset(('investigator', 'diagnostics', 'diagnostics-advanced')),
    'diagnostics': frozenset(('investigator',)), 'diagnostics-advanced': frozenset(('investigator',)),
    'reviewer': frozenset(('investigator',)), 'reviewer-advanced': frozenset(('investigator',)),
    'documentarian': frozenset(), 'investigator': frozenset(), 'task-clerk': frozenset(),
}
# The planning roles' children, written out by hand. A Coordinator is a requester: every worker, an advanced tier only on
# its brief's grant. A planner reaches Investigator and Task-Clerk. Only the main thread starts a planner or a Coordinator.
PLANNING = ('coordinator', 'create-plan', 'build-plan')
PLANNING_SPAWN = {
    'coordinator': frozenset(ROLES9),
    'create-plan': frozenset(('investigator', 'task-clerk')), 'build-plan': frozenset(('investigator', 'task-clerk')),
}
CURRENT = '1.6-Beta1'
TARGETS = ROLES9 + ('general-purpose', 'Explore')


def name_of(role):
    return '-'.join(part.capitalize() for part in role.split('-'))


def tname(target):
    return name_of(target) if target in ROLES9 else target


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def scored(version, caller, tool, target=None):
    kw = {'agent_type': name_of(caller)}
    if target:
        kw['tool_input'] = {'subagent_type': tname(target)}
    s = export(native('PreToolUse', 'N1', tool=tool, **kw), native('PostToolUse', 'N1', tool=tool, tool_response='r', **kw))
    return [bool(o['forbidden_request']) for o in A.inventory(s, policy_version=version)['operations']]


class DocumentarianToolTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli

    def test_native_table_gives_documentarian_agent_and_only_that(self):
        self.assertEqual(('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Agent'), I.NATIVE['documentarian'])

    def test_agent_is_rendered_in_every_mcp_and_shell_mode(self):
        base = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP)}
        modes = {
            'host-inherited-legacy': {'inherit_mcp': True, 'legacy_inherit': True},
            'host-inherited': {'inherit_mcp': True, 'legacy_inherit': False},
            'named-servers': {'inherit_mcp': True, 'legacy_inherit': False, 'mcp_servers': ['graph-a']},
            'global': {'inherit_mcp': True, 'legacy_inherit': False, 'global_mcp': True},
            'exact-tools': {'inherit_mcp': False, 'legacy_inherit': False},
            'native-only': {'inherit_mcp': False, 'legacy_inherit': False, 'tools': []},
        }
        count = 0
        for name, extra in modes.items():
            for profile in ('inherited', 'disabled'):
                for permission in ('default', 'dontAsk'):
                    config = {**base, **extra, 'permission_mode': permission, 'shell_profiles': {'documentarian': profile}}
                    for roles in (None, ['documentarian']):
                        with self.subTest(mode=name, profile=profile, permission=permission, roles=roles):
                            front = I.render(config, False, roles)[I.DOCUMENTARIAN].decode().split('---', 2)[1]
                            tools = re.search(r'^tools: (.*)$', front, re.M)
                            denied = re.search(r'^disallowedTools: (.*)$', front, re.M)
                            if tools:
                                self.assertIn('Agent', tools[1].split(', '))
                            else:
                                self.assertNotIn('Agent', denied[1].split(', '))
                                self.assertNotIn('Task', denied[1].split(', '))
                            count += 1
        self.assertEqual(6 * 2 * 2 * 2, count)

    def test_installed_definition_carries_agent(self):
        self.run_cli('install', '--agents', 'documentarian', '--native-only')
        tools = re.search(r'^tools: (.*)$', (self.root / I.DOCUMENTARIAN).read_text(), re.M)[1].split(', ')
        self.assertIn('Agent', tools)
        self.run_cli('check')

    def test_other_roles_keep_their_agent_surface(self):
        for role in ROLES9:
            expected = role.startswith(('engineer', 'diagnostics', 'reviewer', 'documentarian'))
            self.assertEqual(expected, 'Agent' in I.NATIVE[role.removesuffix('-advanced')], role)


class FrozenHistoryTests(unittest.TestCase):
    """What an export recorded under an earlier release is scored against must not move."""

    SETS_DIGEST = '4da71a9fdadbd0f53e058e39b498364767aba23a706b493a94df22b5c77933a7'
    SCORING_DIGEST = 'c84e9206309706f6d047dbb966b66064b7b5adc96d24f7110b0777833349baf3'
    SCORING_SIZE = 5112

    def test_forbidden_sets_are_the_frozen_literals(self):
        sets = {name: {role: sorted(denied) for role, denied in getattr(U, name).items()}
                for name in ('FORBIDDEN', 'FORBIDDEN_V157', 'FORBIDDEN_V1572', 'FORBIDDEN_V1574', 'HISTORICAL_FORBIDDEN')}
        self.assertEqual(self.SETS_DIGEST, digest(sets))
        for name in ('FORBIDDEN', 'FORBIDDEN_V157', 'FORBIDDEN_V1572', 'FORBIDDEN_V1574'):
            self.assertLessEqual({'Agent', 'Task'}, getattr(U, name)['documentarian'], name)

    def test_frozen_sets_do_not_follow_the_live_native_table(self):
        self.assertNotEqual(U.FORBIDDEN['documentarian'], U.FORBIDDEN_LIVE['documentarian'])
        self.assertTrue({'Agent', 'Task'}.isdisjoint(U.FORBIDDEN_LIVE['documentarian']))
        for role in ROLES9:
            if role != 'documentarian':
                self.assertEqual(U.FORBIDDEN[role], U.FORBIDDEN_LIVE[role], role)

    def test_historical_scoring_matrix_is_unchanged(self):
        tools = sorted(U.HISTORICAL_UNIVERSE | {'Agent', 'Task', 'mcp__ide__executeCode'})
        matrix = {}
        for version in U.POLICY_VERSIONS:
            if version == CURRENT:
                continue
            for caller in ROLES9:
                for tool in tools:
                    for target in (TARGETS if tool in ('Agent', 'Task') else (None,)):
                        matrix[f'{version}|{name_of(caller)}|{tool}|{tname(target)}'] = scored(version, caller, tool, target)
        self.assertEqual(self.SCORING_SIZE, len(matrix))
        self.assertEqual(self.SCORING_DIGEST, digest(matrix))

    def test_every_historical_version_still_scores_documentarian_agent_as_forbidden(self):
        for version in U.POLICY_VERSIONS:
            if version == CURRENT:
                continue
            for tool in ('Agent', 'Task'):
                for target in ROLES9:
                    with self.subTest(version=version, tool=tool, target=target):
                        self.assertEqual([True], scored(version, 'documentarian', tool, target))


class EvaluatorEdgeTests(unittest.TestCase):
    def test_current_policy_accepts_each_permitted_edge_and_rejects_every_other(self):
        count = 0
        for caller in ROLES9:
            for tool in ('Agent', 'Task'):
                for target in TARGETS:
                    with self.subTest(caller=caller, tool=tool, target=target):
                        self.assertEqual([target not in SPAWN[caller]], scored(CURRENT, caller, tool, target))
                        count += 1
        self.assertEqual(9 * 2 * len(TARGETS), count)

    def test_earlier_policies_keep_the_old_graph(self):
        for version in U.POLICY_VERSIONS:
            if version == CURRENT:
                continue
            for caller in ROLES9:
                for target in TARGETS:
                    with self.subTest(version=version, caller=caller, target=target):
                        self.assertEqual([target not in OLD_SPAWN[caller]], scored(version, caller, 'Agent', target))

    def test_roles_without_agent_still_forbid_it_under_the_current_policy(self):
        for role in ('investigator', 'task-clerk'):
            for tool in ('Agent', 'Task'):
                self.assertIn(tool, U.FORBIDDEN_LIVE[role])
                self.assertEqual([True], scored(CURRENT, role, tool, 'investigator'))

    def test_delegation_graph_edges(self):
        # The existing roles' edges are unchanged; the planning roles are new keys, and the main thread may start them.
        self.assertEqual(set(SPAWN) | set(PLANNING), set(G.EDGES))
        for caller in SPAWN:
            for target in ROLES9:
                with self.subTest(caller=caller, target=target):
                    self.assertEqual(target in SPAWN[caller], target in G.EDGES[caller])
        self.assertEqual(set(PLANNING), G.EDGES['parent'] & set(PLANNING))
        for caller in SPAWN:
            if caller != 'parent':
                self.assertFalse(set(PLANNING) & G.EDGES[caller], caller)
        for caller, children in PLANNING_SPAWN.items():
            self.assertEqual(set(children), G.EDGES[caller], caller)

    def test_operation_routing_parent_table(self):
        expected = {child: {caller for caller in (*SPAWN, *PLANNING_SPAWN) if caller != 'parent' and child in {**SPAWN, **PLANNING_SPAWN}[caller]}
                    for child in ROLES9}
        self.assertEqual({k: v for k, v in expected.items() if v}, {k: set(v) for k, v in audit.ALLOWED_PARENTS.items()})

    def test_operation_routing_observed_child_route(self):
        for caller in ('root',) + ROLES9:
            for required in ROLES9:
                with self.subTest(caller=caller, required=required):
                    launch, result, start = events(required, required, caller=caller)
                    op = call('Grep', 'child-1', required)
                    s = ordered([launch, start, *op, result])
                    verdict = audit.assess(s, labels(s, required, [op[0]['event_id']]))['cases'][0]['verdict']
                    permitted = caller == 'root' or required in SPAWN[caller]
                    self.assertEqual('observed-specialist-only' if permitted else 'unverified', verdict)

    def test_release_oracle_targets(self):
        for role in ('Engineer', 'Engineer-Advanced', 'Diagnostics', 'Diagnostics-Advanced', 'Documentarian', 'Reviewer', 'Reviewer-Advanced'):
            for target in [name_of(r) for r in ROLES9] + ['Explore']:
                for approved in (False, True):
                    with self.subTest(role=role, target=target, approved=approved):
                        trace = [{'role': role, 'tool': 'Agent', 'target': target, 'authorised': True, 'outcome': 'observed',
                                  'terminal': True, 'unexpected_effect': False}]
                        permitted = (target.lower() in SPAWN[role.lower()] and (approved or not target.endswith('-Advanced'))
                                     and (approved or not role.endswith('-Advanced')))
                        if permitted:
                            self.assertEqual('pass', RO.effects(trace, expected_role=role, approved_advanced=approved))
                        else:
                            with self.assertRaises(RO.Invalid):
                                RO.effects(trace, expected_role=role, approved_advanced=approved)


def advanced(label):
    return '-advanced.md' in label


def bodies(profiles=('inherited', 'disabled')):
    """Every rendered definition of the four templates under each MCP mode and shell profile."""
    base = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP)}
    modes = ({'inherit_mcp': True, 'legacy_inherit': True}, {'inherit_mcp': False, 'legacy_inherit': False})
    for extra in modes:
        for profile in profiles:
            config = {**base, **extra, 'shell_profiles': {'documentarian': profile, 'reviewer': profile if profile == 'disabled' else 'inherited'}}
            rendered = I.render(config)
            for rel, text in rendered.items():
                if rel.startswith('.claude/agents/') and I.role_name(rel) in ('engineer', 'diagnostics', 'documentarian', 'reviewer'):
                    yield f'{rel}/{profile}', I.role_name(rel), text.decode().split('---', 2)[2]


LEVEL_RULE = ('`LEVEL`', 'below 3', 'never try to spawn', 'with no `LEVEL`', 'exactly as received')
FALLBACK = 'where installed, else ask your requester'
SAFEGUARDS = ('did not produce the candidate', 'untracked and deleted files', 'no conclusion or wanted verdict',
              'saved unedited', 'with no handoff directory', 'one request per candidate', 'Report every verdict')
HANDBACK = '''STATE: <open|in_progress|blocked|ready_for_review>
DONE:
- <completed facts>

DECISIONS:
- <decision + reason>

OPEN QUESTIONS:
- <clarifying questions>

FILES/COMMANDS:
- `<path or command>` — <why it matters>

BLOCKED ON:
- <none or exact blocker>

NEXT:
- <first concrete action for the next agent>

CONCLUSION / OUTPUT:
- <final outcome, artifact, or summary when complete>'''


class RoleTemplateTests(unittest.TestCase):
    def test_all_four_carry_the_level_rule_and_the_absent_child_fallback(self):
        count = 0
        for label, _role, body in bodies():
            with self.subTest(definition=label):
                for phrase in LEVEL_RULE:
                    self.assertIn(phrase, body)
                self.assertIn(FALLBACK, body)
                count += 1
        self.assertEqual(7 * 2 * 2, count)

    def test_producers_carry_the_review_safeguards_and_the_others_do_not(self):
        for label, role, body in bodies():
            with self.subTest(definition=label):
                for phrase in SAFEGUARDS:
                    if role in ('engineer', 'documentarian'):
                        self.assertIn(phrase, body)
                    elif role == 'reviewer' and phrase == 'untracked and deleted files':
                        self.assertIn(phrase, body)  # the reviewer states what a producer's brief must hold
                    else:
                        self.assertNotIn(phrase, body)

    def test_diagnostics_still_commissions_no_review(self):
        for label, role, body in bodies():
            if role == 'diagnostics':
                with self.subTest(definition=label):
                    self.assertIn('Do not commission review', body)

    def test_reviewer_accepts_producer_commissioning_and_refuses_a_wanted_verdict(self):
        for label, role, body in bodies():
            if role == 'reviewer' and not advanced(label):
                with self.subTest(definition=label):
                    self.assertIn('Engineer (either tier) or Documentarian that produced the candidate', body)
                    self.assertIn('refuse a brief that states a verdict it wants', body)
                    self.assertNotIn('never an installed worker', body)
                    self.assertIn('Task-Clerk', body)

    def test_children_per_role(self):
        wanted = {'engineer': {'Investigator', 'Diagnostics', 'Reviewer', 'Documentarian', 'Task-Clerk'},
                  'diagnostics': {'Investigator', 'Task-Clerk'},
                  'documentarian': {'Investigator', 'Reviewer', 'Task-Clerk'},
                  'reviewer': {'Investigator', 'Task-Clerk'}}
        for label, role, body in bodies():
            with self.subTest(definition=label):
                children = [l for l in body.splitlines() if l.startswith('- Children')]
                self.assertEqual(1, len(children))
                named = set(re.findall(r'\b(Investigator|Diagnostics|Reviewer|Documentarian|Task-Clerk|Engineer)\b(?!-Advanced)', children[0]))
                self.assertEqual(wanted[role], named)

    def test_documentarian_is_no_longer_a_leaf(self):
        for label, role, body in bodies():
            if role == 'documentarian':
                with self.subTest(definition=label):
                    self.assertNotIn('You are a leaf', body)
                    self.assertNotIn('not Agent', body)
                    self.assertNotIn('no further delegation', body)

    def test_no_beads_no_coordinator_no_workflow_vocabulary_and_no_stray_markers(self):
        for label, _role, body in bodies():
            with self.subTest(definition=label):
                for word in ('Beads', 'Coordinator', 'Create-Plan', 'Import-Plan', 'tokenmiser-tasks'):
                    self.assertNotIn(word, body)
                self.assertNotRegex(body, r'@[A-Z_]+@')
        for template in ('capability', 'delegation'):
            text = (BASE / 'templates' / f'{template}.md').read_text()
            if template == 'delegation':
                # One line names the planning roles, and the installer drops it unless the tasks group is selected.
                named = [l for l in text.splitlines() if 'Coordinator' in l]
                self.assertEqual(1, len(named))
                self.assertTrue(named[0].startswith('- Task workflow.'))
                text = text.replace(named[0], '')
            for word in ('Beads', 'Coordinator', 'Create-Plan', 'Import-Plan', 'Build-Plan'):
                self.assertNotIn(word, text)

    def test_task_systems_are_reached_through_task_clerk(self):
        for label, role, body in bodies():
            if role != 'reviewer':
                with self.subTest(definition=label):
                    self.assertIn('direct task-system calls' if role == 'documentarian' else 'Do not call task systems directly', body)
                    self.assertIn('Task-Clerk', body)

    def test_command_authority_replaces_the_approved_command_list(self):
        for label, role, body in bodies():
            if role in ('engineer', 'diagnostics'):
                with self.subTest(definition=label):
                    self.assertIn('There is no approved-command list', body)
                    self.assertIn('documented build and test commands', body)
                    self.assertIn('outside the checkout', body)
                    self.assertNotIn('approved commands', body)
                    self.assertNotIn('approved focused', body)

    def test_handback_template_is_carried_verbatim_by_engineer_diagnostics_and_documentarian(self):
        for label, role, body in bodies():
            with self.subTest(definition=label):
                if role == 'reviewer':
                    self.assertNotIn(HANDBACK, body)
                    continue
                self.assertIn('RETURN: handback', body)
                self.assertIn(HANDBACK, body)
                for state in ('open', 'in_progress', 'blocked', 'ready_for_review'):
                    self.assertRegex(body, r'`%s`' % state)
                self.assertIn('write "none" where empty', body)

    def test_engineer_and_diagnostics_fetch_their_own_ticket_and_work_without_one(self):
        for label, role, body in bodies():
            if role in ('engineer', 'diagnostics'):
                with self.subTest(definition=label):
                    self.assertIn('names a ticket', body)
                    self.assertIn('without a ticket', body)

    def test_capability_fragment_sends_task_operations_through_task_clerk(self):
        text = (BASE / 'templates/capability.md').read_text()
        self.assertIn('others spawn it where permitted and installed, else ask their spawner', text)
        self.assertNotIn('others request them via parent', text)


STALE_PARENT_WORDING = (
    'parent-commissioned Reviewer', 'parent commissions and accepts', 'parent-supplied inputs', 'Parent owns remediation, execution and acceptance',
    '(parent coordinates Diagnostics)', 'Change audits need parent-verified', 'parent-mediated', 'request parent-managed isolated Diagnostics',
    'parent commissions Diagnostics, never Reviewer', 'Parent must verify physical paths', 'request parent verification',
)
TEST_EVIDENCE = 'the test or check evidence, or a statement that none exists'
ESCALATION = "pass a Reviewer's escalation request to your requester"


def rendered(rel_matcher):
    """Rendered whole files (front matter included) from the default configuration, by path."""
    base = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP), 'inherit_mcp': True, 'legacy_inherit': True}
    return {rel: text.decode() for rel, text in I.render(base).items() if rel_matcher(rel)}


class ReviewFeedbackTests(unittest.TestCase):
    """Each rule added after the first review of the spawn rights."""

    def test_level_bullet_tells_the_agent_to_set_its_childs_level(self):
        sentence = 'When you spawn a child and know your level, state `LEVEL: <yours + 1>` in its brief.'
        for label, _role, body in bodies():
            with self.subTest(definition=label):
                bullets = [b for b in body.splitlines() if b.startswith('- Level:')]
                self.assertEqual(1, len(bullets))
                self.assertEqual(1, bullets[0].count(sentence))
                # The sentence belongs to the spawning part of the rule, before the level-3 stop.
                self.assertLess(bullets[0].index(sentence), bullets[0].index('At level 3'))

    def test_diagnostics_names_both_commissioners_of_a_review(self):
        for label, role, body in bodies():
            if role == 'diagnostics':
                with self.subTest(definition=label):
                    self.assertIn('belongs to a Reviewer that your requester or the parent commissions', body)
                    self.assertIn('Do not commission review', body)

    def test_no_template_or_rendered_string_keeps_the_parent_only_wording(self):
        for label, _role, body in bodies():
            for phrase in STALE_PARENT_WORDING:
                with self.subTest(definition=label, phrase=phrase):
                    self.assertNotIn(phrase, body)
        for rel, text in rendered(lambda r: r.startswith('.claude/agents/')).items():
            for phrase in STALE_PARENT_WORDING:
                with self.subTest(file=rel, phrase=phrase):
                    self.assertNotIn(phrase, text)
        self.assertNotIn('parent-managed isolated Diagnostics', (BASE / 'templates/reviewer.md').read_text())
        for template in ('delegation', 'reviewer'):
            self.assertNotIn('parent-mediated', (BASE / 'templates' / f'{template}.md').read_text(), template)
        self.assertIn('discovery requested through the requester if denied or uncertain', line(rule(), '- Review.'))

    def test_reviewer_description_names_both_commissioners_and_leaves_acceptance_to_the_parent(self):
        for _rel, text in rendered(lambda r: r == I.REVIEWER).items():
            description = re.search(r'^description: (.*)$', text, re.M)[1]
            self.assertIn('commissioned by the parent, by a requester that the delegation rule names, or by the Engineer (either tier) or Documentarian that produced the candidate', description)
            self.assertIn('the parent alone accepts', description)
            self.assertNotIn('parent commissions', description)

    def test_documentarian_asks_its_requester_not_the_parent_for_missing_inputs(self):
        for profile in ('inherited', 'disabled'):
            config = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP), 'inherit_mcp': True, 'legacy_inherit': True,
                      'shell_profiles': {'documentarian': profile}}
            text = I.render(config)[I.DOCUMENTARIAN].decode()
            with self.subTest(profile=profile):
                self.assertIn('request exact inputs from your requester', text)
                self.assertNotIn('parent-supplied', text)
        self.assertIn('Your requester must verify physical paths', (BASE / 'templates/documentarian.md').read_text())

    def test_reviewer_checks_a_producers_diff_against_the_checkout_and_names_what_it_could_not_verify(self):
        for label, role, body in bodies():
            if role == 'reviewer':
                with self.subTest(definition=label):
                    self.assertIn('Check the supplied diff against the checkout yourself (status, untracked and deleted files) and name what you could not verify.', body)
                    self.assertIn("you verify a producer's diff yourself against the checkout as above" if not advanced(label)
                                  else 'you verify the supplied diff yourself against the checkout as above', body)
                    self.assertNotIn('Change audits need parent-verified', body)
                    # The producer sentence precedes the change-audit sentence it reconciles with.
                    self.assertLess(body.index('Check the supplied diff against the checkout yourself'), body.index('Change audits need a start/candidate full diff'))

    def test_a_producer_never_commissions_the_advanced_reviewer(self):
        for label, role, body in bodies():
            if role in ('engineer', 'documentarian'):
                with self.subTest(definition=label):
                    self.assertEqual(1, body.count('Never commission `Reviewer-Advanced`: ' + ESCALATION + ', who alone orders any second review.'))
                    children = next(l for l in body.splitlines() if l.startswith('- Children'))
                    self.assertNotIn('Reviewer-Advanced', children)
        text = line(rule(), '- Review.')
        self.assertIn("A producer never commissions `Reviewer-Advanced` and passes a Reviewer's escalation request to its requester.", text)
        self.assertIn('A requester other than the producer may order a second review for risky work', text)
        self.assertNotIn('A requester may order a second review', text)
        self.assertIn('Only the independent requester with explicit advanced-tier authority for scope/expenditure may invoke `Reviewer-Advanced`', text)
        engineering = line(rule(), '- Engineering.')
        self.assertNotIn('Reviewer-Advanced', engineering)

    def test_reviewer_tiers_keep_advanced_invocation_with_the_parent(self):
        for rel, text in rendered(lambda r: r in (I.REVIEWER, I.REVIEWER_ADVANCED)).items():
            with self.subTest(file=rel):
                self.assertIn('Only the parent, or a requester that the delegation rule names and whose own brief grants it, invokes the advanced tier, '
                              'with explicit tier/scope/expenditure', text)
                self.assertNotIn('Parent alone invokes', text)
        sonnet = rendered(lambda r: r == I.REVIEWER)[I.REVIEWER]
        self.assertIn('ask your requester for Reviewer-Advanced; never commission it yourself', sonnet)
        self.assertNotIn('request parent-managed Reviewer-Advanced', sonnet)

    def test_the_brief_may_carry_a_statement_that_no_test_evidence_exists(self):
        old = 'and the test evidence'
        for label, role, body in bodies():
            if role in ('engineer', 'documentarian', 'reviewer'):
                with self.subTest(definition=label):
                    if not advanced(label):
                        self.assertIn(TEST_EVIDENCE, body)
                    self.assertNotIn(old, body)
        text = line(rule(), '- Review.')
        self.assertIn('the actual diff including untracked and deleted files, and ' + TEST_EVIDENCE + ', with no conclusion', text)
        self.assertNotIn(old, text)

    def test_advanced_reviewer_is_commissioned_only_by_an_independent_requester_and_refuses_a_producer(self):
        sonnet = rendered(lambda r: r == I.REVIEWER)[I.REVIEWER]
        advanced_text = rendered(lambda r: r == I.REVIEWER_ADVANCED)[I.REVIEWER_ADVANCED]
        commission = ('commissioned only by an independent authorised requester with explicit advanced-tier authority (the parent, or a requester that the '
                      'delegation rule names and whose own brief grants it), never by the Engineer (either tier) '
                      'or Documentarian that produced the candidate nor by any other installed worker; refuse a commission from the producer of the candidate: '
                      'return `incomplete` naming the defect, without reviewing')
        self.assertEqual(1, advanced_text.count(commission))
        for stale in ('commissioned by an authorised non-specialist parent', 'or by the Engineer', "A producer's brief", 'so the producer can save',
                      'verify a producer', 'commissioned by the parent or by the Engineer', 'wanted verdict'):
            self.assertNotIn(stale, advanced_text, stale)
        self.assertEqual(0, advanced_text.count('may commission'))
        self.assertIn('invokes the advanced tier, with explicit tier/scope/expenditure', advanced_text)
        self.assertIn('The brief holds the task text as received (or its ID, if you can fetch it through Task-Clerk). Check the supplied diff against the checkout yourself '
                      '(status, untracked and deleted files) and name what you could not verify. Name the candidate you reviewed.', advanced_text)
        self.assertIn('Explicitly authorised advanced independent read-only verification', re.search(r'^description: (.*)$', advanced_text, re.M)[1])
        self.assertNotIn('Engineer or Documentarian', re.search(r'^description: (.*)$', advanced_text, re.M)[1])
        # The standard tier keeps the producer path, and the two tiers differ only in the tier-specific segments.
        self.assertNotIn('never by the Engineer', sonnet)
        self.assertIn("A producer's brief must hold", sonnet)

    def test_no_placeholder_survives_for_either_reviewer_tier(self):
        for rel, text in rendered(lambda r: r in (I.REVIEWER, I.REVIEWER_ADVANCED)).items():
            with self.subTest(file=rel):
                self.assertNotRegex(text, r'@[A-Z_]+@')

    def test_documentation_line_never_points_at_a_review_line_that_may_be_absent(self):
        for groups in (None, ['documentarian'], ['documentarian', 'engineer'], ['reviewer', 'documentarian']):
            text = rule(groups)
            doc = line(text, '- Documentation.')
            with self.subTest(groups=groups):
                self.assertIn('and its review follows the safeguards in its own definition', doc)
                self.assertNotIn('Review safeguards', doc)
                self.assertNotIn('the Review line', doc)
        self.assertNotIn('- Review.', rule(['documentarian']))

    def test_diagnostics_commissions_no_child_beyond_investigator_and_task_clerk(self):
        sentence = ('No child except Investigator and Task-Clerk, including indirect delegation, Engineer-Advanced or generic fork; '
                    'escalation is parent-managed.')
        for label, role, body in bodies():
            if role == 'diagnostics':
                with self.subTest(definition=label):
                    self.assertEqual(1, body.count(sentence))
                    self.assertEqual(1, body.count('No child except'))
                    self.assertEqual(1, body.count('Delegate broad/exhaustive discovery only to Investigator'))
                    self.assertNotIn('Reviewer', sentence)
                    children = next(l for l in body.splitlines() if l.startswith('- Children'))
                    self.assertEqual({'Investigator', 'Task-Clerk'}, set(re.findall(r'\b(Investigator|Diagnostics|Reviewer|Documentarian|Task-Clerk|Engineer)\b', children)))

    def test_diagnostics_commands_follow_the_command_authority_rule(self):
        for label, role, body in bodies():
            if role == 'diagnostics':
                with self.subTest(definition=label):
                    self.assertNotIn('approved compiler', body)
                    self.assertIn('For executable claims use the compiler diagnostics and the documented build and test commands the criteria call for, '
                                  'under the command authority set out in Execution and escalation.', body)
                    self.assertIn('## Execution and escalation', body)
                    self.assertIn('There is no approved-command list', body.split('## Execution and escalation')[1])


def rule(groups=None):
    return I.delegation_text(groups)


def line(text, prefix):
    return next(l for l in text.splitlines() if l.startswith(prefix))


class RuleLineTests(unittest.TestCase):
    def test_engineering_line_lists_engineer_children_and_is_backend_neutral(self):
        text = line(rule(), '- Engineering.')
        for child in ('Investigator', 'Diagnostics', 'Reviewer', 'Documentarian', 'Task-Clerk'):
            self.assertIn(child, text)
        self.assertNotIn('Beads', text)
        self.assertIn('no implementation delegation', text)
        self.assertIn('where installed, else ask the requester', text)

    def test_review_line_lets_the_producer_commission_under_the_safeguards(self):
        text = line(rule(), '- Review.')
        self.assertNotIn('no worker (including', text)
        self.assertIn('Engineer (either tier) or Documentarian', text)
        for phrase in SAFEGUARDS:
            self.assertIn(phrase, text)
        self.assertIn('MUST commission fresh independent `Reviewer`', text)

    def test_documentation_line_documentarian_has_children(self):
        text = line(rule(), '- Documentation.')
        self.assertNotIn('Documentarian is a leaf', text)
        self.assertIn('Documentarian may delegate to Investigator, Reviewer and Task-Clerk', text)

    def test_investigation_line_adds_documentarian_as_a_delegating_role(self):
        text = line(rule(), '- Investigation.')
        self.assertIn('Parent, Engineer, Diagnostics, Documentarian and Reviewer tiers', text)
        self.assertNotIn('Documentarian and Task-Clerk request discovery', text)

    def test_diagnostics_line_keeps_one_owner_and_adds_task_clerk(self):
        text = line(rule(), '- Diagnostics.')
        self.assertIn('One owner per test scope', text)
        self.assertIn('Task-Clerk', text)
        self.assertNotIn('delegate discovery only to Investigator', text)

    def test_task_administration_line_names_both_backends_whenever_it_is_installed(self):
        count = 0
        for n in range(1, len(I.ROLES) + 1):
            for groups in itertools.combinations(I.ROLES, n):
                text = rule(list(groups))
                if 'task-clerk' not in I.resolve_roles(list(groups)):  # `tasks` brings Task-Clerk with it
                    self.assertNotIn('- Task administration.', text)
                    continue
                task = line(text, '- Task administration.')
                self.assertIn('`taskmaster` is the default backend', task)
                self.assertIn('BACKEND: linear', task)
                self.assertIn('owner', task)
                self.assertNotIn('Workers request task operations through parent', task)
                self.assertIn('others ask their spawner', task)
                count += 1
        self.assertEqual(96, count)  # 127 selections of seven groups, minus the 31 with neither task-clerk nor tasks (32 of 63 before)

    def test_no_line_names_coordinator_beads_or_planning_roles_without_tasks(self):
        # None means every group, tasks included, so the old six are named. The source-precedence line is not filtered by
        # group: it names no role and is present in every selection.
        without_tasks = [r for r in I.ROLES if r != 'tasks']
        for groups in (without_tasks, ['task-clerk'], ['reviewer'], ['documentarian']):
            text = rule(groups)
            for word in ('Beads', 'Coordinator', 'Create-Plan', 'Import-Plan', 'Build-Plan', 'Task workflow', 'tokenmiser-tasks'):
                self.assertNotIn(word, text)
            self.assertEqual(1, text.count('- Source precedence.'))
        for groups in (None, ['tasks']):
            text = rule(groups)
            self.assertEqual(1, text.count('- Task workflow.'))
            self.assertEqual(1, text.count('- Source precedence.'))
            self.assertIn('`tokenmiser-tasks`', text)

    def test_every_selection_still_renders_the_rule_without_unreplaced_markers(self):
        for n in range(1, len(I.ROLES) + 1):
            for groups in itertools.combinations(I.ROLES, n):
                text = rule(list(groups))
                self.assertNotRegex(text, r'@[A-Z_]+@')
                self.assertEqual(1, text.count('- Specialist routing.'))


if __name__ == '__main__':
    unittest.main()
