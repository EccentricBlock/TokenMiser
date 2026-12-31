"""Follow-ups to independent testing: requester-coordinated test scope in the Engineer contract, and historical
policy versions refusing roles that did not exist then."""
import copy
import sys
import unittest

import no_taskmaster  # noqa: F401
from test_install import BASE

sys.path.insert(0, str(BASE / 'evals'))
sys.path.insert(0, str(BASE / 'scripts'))
import capability_audit as CA
import cbm_utilisation as U
import observability as O
from routing import RoutingInputError
from test_cbm_utilisation import export, labels, native

PLANNING = ('coordinator', 'create-plan', 'build-plan')


class EngineerTestScopeTests(unittest.TestCase):
    def setUp(self):
        self.text = (BASE / 'templates/engineer.md').read_text()

    def line(self, start):
        return next(l for l in self.text.splitlines() if l.startswith(start))

    def test_validation_coordinator_may_be_any_requester_that_owns_checks(self):
        line = self.line('- Substantive changes require')
        self.assertIn('Default engineer-coordinated:', line)
        self.assertIn('Requester-coordinated when explicitly selected', line)
        self.assertIn('named requester whose brief says that requester owns checks', line)
        self.assertNotIn('Coordinator', line)       # this definition installs without the tasks group and never names its roles
        self.assertNotIn('Parent-coordinated when explicitly selected', line)

    def test_machine_read_report_token_is_still_the_pinned_one(self):
        line = self.line('- Substantive changes require')
        self.assertIn('coordinator field of your report', line)
        self.assertIn('`parent-coordinated`', line)
        self.assertIn('`engineer-coordinated`', line)
        tail = self.line('Implementation complete/partial/blocked')
        self.assertIn('engineer-coordinated missing mandatory independent checks likewise', tail)
        self.assertIn('requester-coordinated (reported as `parent-coordinated`) may complete implementation only', tail)

    def test_wording_agrees_with_the_diagnostics_template_and_the_rule(self):
        self.assertIn('requester-coordinated test scope', (BASE / 'templates/diagnostics.md').read_text())
        self.assertIn('explicitly requester-coordinated', (BASE / 'templates/delegation.md').read_text())


def scored(version, caller, tool='Edit'):
    s = export(native('PreToolUse', 'N1', tool=tool, agent_type=caller), native('PostToolUse', 'N1', tool=tool, tool_response='r', agent_type=caller))
    return s


class HistoricalPolicyRoleTests(unittest.TestCase):
    HISTORICAL = tuple(v for v in U.POLICY_VERSIONS if v != U.CURRENT_POLICY)

    def test_a_planning_role_under_any_historical_policy_is_refused(self):
        for version in self.HISTORICAL:
            for role in ('Coordinator', 'Create-Plan', 'Build-Plan'):
                for tool in ('Edit', 'NotebookEdit', 'WebFetch', 'Read'):
                    with self.subTest(version=version, role=role, tool=tool):
                        with self.assertRaises(RoutingInputError):
                            CA.inventory(scored(version, role, tool), policy_version=version)

    def test_the_same_export_is_accepted_under_the_current_policy_and_the_old_roles_under_every_policy(self):
        for role, flagged in (('Coordinator', False), ('Create-Plan', False), ('Build-Plan', False)):
            ops = CA.inventory(scored(U.CURRENT_POLICY, role), policy_version=U.CURRENT_POLICY)['operations']
            self.assertEqual([flagged], [o['forbidden_request'] for o in ops])
        for version in U.POLICY_VERSIONS:
            for role in ('Investigator', 'Engineer', 'Task-Clerk'):
                CA.inventory(scored(version, role), policy_version=version)

    def test_a_planning_role_label_is_refused_under_a_historical_policy_in_utilisation_scoring(self):
        for version in self.HISTORICAL:
            s = export(native('PreToolUse', 'N1', tool='Read'), native('PostToolUse', 'N1', tool='Read'))
            lab = labels(s)
            lab['cases'][0]['expected_role'] = 'coordinator'
            with self.subTest(version=version):
                with self.assertRaises(RoutingInputError):
                    U.score(s, lab, policy_version=version)
        for version in self.HISTORICAL:       # and with events that really are the planning role
            s = export(native('PreToolUse', 'N1', tool='Read', agent_type='Coordinator'), native('PostToolUse', 'N1', tool='Read', agent_type='Coordinator'))
            lab = labels(s)
            lab['cases'][0]['expected_role'] = 'coordinator'
            with self.subTest(version=version, events='coordinator'):
                with self.assertRaises(RoutingInputError):
                    U.score(s, lab, policy_version=version)
        s = export(native('PreToolUse', 'N1', tool='Read', agent_type='Coordinator'), native('PostToolUse', 'N1', tool='Read', agent_type='Coordinator'))
        lab = labels(s)
        lab['cases'][0]['expected_role'] = 'coordinator'
        U.score(s, lab, policy_version=U.CURRENT_POLICY)   # the current policy knows the role

    def test_graph_operations_by_a_planning_role_are_not_credited_under_a_historical_policy(self):
        def graph(hook, **extra):
            raw = dict(session_id='S1', prompt_id='P1', hook_event_name=hook, tool_use_id='T1', tool_name='mcp__codebase-memory-mcp__search_graph',
                       agent_type='Coordinator', agent_id='worker-1', tool_input={'project': 'synthetic', 'query': 'q'}, **extra)
            return O.normalize({'project': '/synthetic', 'mode': 'full', 'capture_all': True, 'file_bytes': 65536}, raw, clock=123)
        s = export(graph('PreToolUse'), graph('PostToolUse', tool_response={'isError': False, 'content': [{'type': 'text', 'text': 'r'}]}))
        lab = labels(s)
        lab['cases'][0]['expected_role'] = 'coordinator'
        credited = U.score(s, copy.deepcopy(lab), policy_version=U.CURRENT_POLICY)['cases'][0]['verdict']
        self.assertNotEqual('conflict-or-failure', credited)  # the same export is not a conflict where the role exists
        # Every historical policy refuses the label outright (it never scores to a verdict), so each version is asserted to refuse.
        for version in self.HISTORICAL:
            with self.subTest(version=version), self.assertRaises(RoutingInputError):
                U.score(s, copy.deepcopy(lab), policy_version=version)


if __name__ == '__main__':
    unittest.main()
