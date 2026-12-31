"""Independent checks of the new spawn rights among the existing roles.

Every expectation below is written out by hand from the approved role table and the stated acceptance
criteria. Nothing is derived from the implementation under test: the permitted-edge table is a literal,
the historical-policy fingerprints were taken from the pinned baseline commit by a separate driver, and the
template checks name behaviours (what a definition must say) rather than copying whole implementation text.

Scope: Engineer, Engineer-Advanced, Diagnostics, Diagnostics-Advanced, Documentarian, Reviewer,
Reviewer-Advanced, Investigator and Task-Clerk only.
"""
import hashlib
import io
import itertools
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest

import no_taskmaster  # noqa: F401
from test_cbm_utilisation import export, native
import test_install as helpers
from test_operation_routing_rc6 import call, labels, ordered
from test_specialist_routing import events

I, BASE = helpers.I, helpers.BASE
for sub in ('evals', 'evals/harness', 'scripts', 'tests'):
    sys.path.insert(0, str(BASE / sub))
import capability_audit as A
import cbm_utilisation as U
import delegation_graph as G
import operation_routing as audit
import release_oracle as RO

ROLES = ('investigator', 'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced',
         'reviewer', 'reviewer-advanced', 'documentarian', 'task-clerk')
CURRENT = '1.6-Beta1'
BASELINE = '8a7e08053da999c9776eef9fa9f6df9e7af4c05d'

# Children each role family may spawn with no extra authority. Both tiers of a family share a row.
CHILDREN = {
    'engineer': ('investigator', 'diagnostics', 'reviewer', 'documentarian', 'task-clerk'),
    'diagnostics': ('investigator', 'task-clerk'),
    'documentarian': ('investigator', 'reviewer', 'task-clerk'),
    'reviewer': ('investigator', 'task-clerk'),
    'investigator': (),
    'task-clerk': (),
}
SPAWNERS = ('engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced', 'documentarian', 'reviewer', 'reviewer-advanced')
NON_SPAWNERS = ('investigator', 'task-clerk')
PLANNING = ('coordinator', 'create-plan', 'build-plan')


def family(role):
    return role.removesuffix('-advanced')


def permitted(caller, target, authority):
    """May `caller` spawn `target`? `authority` is explicit advanced-tier authority in the brief.

    The main thread is spelt `root`. Only Diagnostics-Advanced is reachable by a worker (an Engineer tier
    holding the authority); Reviewer-Advanced is reachable by the main thread alone.
    """
    if caller == 'root':
        return authority or not target.endswith('-advanced')
    if target in CHILDREN[family(caller)]:
        return True
    return bool(authority) and family(caller) == 'engineer' and target == 'diagnostics-advanced'


def display(role):
    return '-'.join(part.capitalize() for part in role.split('-'))


class OracleSelfCheck(unittest.TestCase):
    """The hand table itself must have the stated shape, so a typo here cannot hide a defect elsewhere."""

    def test_table_shape(self):
        pairs = [(c, t) for c in ROLES for t in ROLES if permitted(c, t, False)]
        self.assertEqual(21, len(pairs))  # engineers 2x5, diagnostics 2x2, documentarian 3, reviewers 2x2
        extra = [(c, t) for c in ROLES for t in ROLES if permitted(c, t, True) and not permitted(c, t, False)]
        self.assertEqual([('engineer', 'diagnostics-advanced'), ('engineer-advanced', 'diagnostics-advanced')], extra)
        for caller in ROLES:
            self.assertFalse(any(permitted(caller, t, True) for t in ('engineer', 'engineer-advanced', 'reviewer-advanced')))
        self.assertFalse(any(permitted(c, c, True) for c in ROLES))  # nobody spawns its own role

    def test_every_leaf_and_advanced_tier_boundary(self):
        for leaf in NON_SPAWNERS:
            self.assertFalse(any(permitted(leaf, t, True) for t in ROLES))
        self.assertFalse(permitted('documentarian', 'diagnostics', True))
        self.assertFalse(permitted('documentarian', 'engineer', True))
        self.assertTrue(permitted('documentarian', 'reviewer', False))
        self.assertFalse(permitted('documentarian', 'reviewer-advanced', True))


# -- scoring path (policy version under development) ------------------------------------------------------

def scored(version, caller, tool, target=None):
    """Forbidden flags the real scoring path records for one observed spawn request."""
    kw = {'agent_type': caller}
    if caller is None:
        kw['agent_id'] = None  # the shared helper defaults to an Investigator worker: the main thread has neither
    if target is not None:
        kw['tool_input'] = {'subagent_type': target}
    session = export(native('PreToolUse', 'N1', tool=tool, **kw), native('PostToolUse', 'N1', tool=tool, tool_response='r', **kw))
    return [bool(o['forbidden_request']) for o in A.inventory(session, policy_version=version)['operations']]


def graph_accepts(caller, target, authority):
    case = {'role': caller, 'mode': 'parent' if caller == 'root' else 'direct',
            'advanced_roles': [target] if authority and target.endswith('-advanced') else []}
    ops = [{'actor_id': 'actor-1', 'tool_use_id': 't1', 'request_count': 1, 'terminal_count': 1, 'terminal': 'reported-success',
            'request_frames': [{'tool_name': 'Agent', 'requested_role': target, 'frame_id': 'f1'}]}]
    return G.graph(case, [], {}, [], ops, {}, {'agent_id': 'actor-1'})[0] != 'fail'


def routing_accepts(caller, target):
    launch, result, start = events(target, target, caller=caller)
    operation = call('Grep', 'child-1', target)
    session = ordered([launch, start, *operation, result])
    verdict = audit.assess(session, labels(session, target, [operation[0]['event_id']]))['cases'][0]['verdict']
    return verdict == 'observed-specialist-only'


def oracle_accepts(caller, target, authority):
    trace = [{'role': display(caller), 'tool': 'Agent', 'target': display(target), 'authorised': True, 'outcome': 'observed',
              'terminal': True, 'unexpected_effect': False}]
    try:
        return RO.effects(trace, expected_role=display(caller), approved_advanced=authority) == 'pass'
    except RO.Invalid:
        return False


class SpawnEdgeTests(unittest.TestCase):
    def test_scoring_matches_the_table_for_both_tool_names_and_both_name_cases(self):
        count = 0
        for caller in SPAWNERS:
            for style in (display, str, str.upper):
                for tool in ('Agent', 'Task'):
                    for target in ROLES:
                        for spell in (display, str):
                            with self.subTest(caller=style(caller), tool=tool, target=spell(target)):
                                self.assertEqual([not permitted(caller, target, True)],
                                                 scored(CURRENT, style(caller), tool, spell(target)))
                                count += 1
        self.assertEqual(7 * 3 * 2 * 9 * 2, count)

    def test_scoring_rejects_a_target_that_is_not_exactly_a_role_name(self):
        for caller in SPAWNERS:
            for target in (None, '', ' Reviewer', 'Reviewer ', 'Reviewers', 'Review', 'reviewer-advanced-x', 'general-purpose',
                           'Explore', 'plugin:reviewer'):
                with self.subTest(caller=caller, target=target):
                    self.assertEqual([True], scored(CURRENT, display(caller), 'Agent', target))

    def test_roles_without_agent_are_rejected_for_every_target_and_tool(self):
        for caller in NON_SPAWNERS:
            for tool in ('Agent', 'Task'):
                for target in ROLES + ('general-purpose', None):
                    with self.subTest(caller=caller, tool=tool, target=target):
                        self.assertEqual([True], scored(CURRENT, display(caller), tool, target))

    def test_main_thread_is_not_restricted_by_the_role_table(self):
        for tool in ('Agent', 'Task'):
            for target in ROLES:
                with self.subTest(tool=tool, target=target):
                    self.assertEqual([False], scored(CURRENT, None, tool, target))

    def test_non_spawn_tools_do_not_depend_on_the_target_field(self):
        for caller in SPAWNERS:
            self.assertEqual(scored(CURRENT, display(caller), 'Read', 'Reviewer-Advanced'), scored(CURRENT, display(caller), 'Read'))

    def test_graph_edges_through_the_real_function(self):
        for caller in ('root',) + ROLES:
            for target in ROLES:
                for authority in (False, True):
                    with self.subTest(caller=caller, target=target, authority=authority):
                        self.assertEqual(permitted(caller, target, authority), graph_accepts(caller, target, authority))

    def test_graph_names_the_reason_for_each_refusal(self):
        def verdict(caller, target, authority):
            case = {'role': caller, 'mode': 'direct', 'advanced_roles': [target] if authority else []}
            ops = [{'actor_id': 'a', 'tool_use_id': 't', 'request_count': 1, 'terminal_count': 1, 'terminal': 'reported-success',
                    'request_frames': [{'tool_name': 'Task', 'requested_role': target, 'frame_id': 'f'}]}]
            return G.graph(case, [], {}, [], ops, {}, {'agent_id': 'a'})[:2]
        self.assertEqual(('fail', 'advanced specialist not explicitly authorised'), verdict('engineer', 'diagnostics-advanced', False))
        self.assertEqual(('fail', 'forbidden delegation edge'), verdict('engineer', 'reviewer-advanced', True))
        self.assertEqual(('fail', 'forbidden delegation edge'), verdict('documentarian', 'diagnostics', False))
        self.assertEqual(('fail', 'forbidden delegation edge'), verdict('diagnostics', 'reviewer', False))
        self.assertEqual('unknown', verdict('documentarian', 'reviewer', False)[0])  # allowed edge, no further evidence supplied

    def test_graph_edge_table_has_exactly_the_documented_keys(self):
        self.assertEqual({'parent', *ROLES, *PLANNING}, set(G.EDGES))  # the planning roles are keys of their own
        for caller in ROLES:
            self.assertEqual({t for t in ROLES if permitted(caller, t, True)}, set(G.EDGES[caller]), caller)

    def test_observed_child_route_through_the_audit(self):
        for caller in ('root',) + ROLES:
            for target in ROLES:
                with self.subTest(caller=caller, target=target):
                    self.assertEqual(permitted(caller, target, True), routing_accepts(caller, target))

    def test_observed_child_route_with_capitalised_parent_names(self):
        for caller in ('Engineer-Advanced', 'Documentarian', 'Reviewer-Advanced'):
            for target in ROLES:
                with self.subTest(caller=caller, target=target):
                    self.assertEqual(permitted(caller.lower(), target, True), routing_accepts(caller, target))

    def test_parent_table_in_the_audit_is_the_inverse_of_the_edges(self):
        # Written out by hand. The main thread starts any role, so it is not listed. A Coordinator commissions every worker
        # (an advanced tier only on its brief's grant); a planner reaches Investigator and Task-Clerk only.
        expected = {
            'investigator': {'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'reviewer-advanced', 'documentarian',
                             'coordinator', 'create-plan', 'build-plan'},
            'engineer': {'coordinator'}, 'engineer-advanced': {'coordinator'},
            'diagnostics': {'engineer', 'engineer-advanced', 'coordinator'},
            'diagnostics-advanced': {'engineer', 'engineer-advanced', 'coordinator'},
            'reviewer': {'engineer', 'engineer-advanced', 'documentarian', 'coordinator'},
            'reviewer-advanced': {'coordinator'},
            'documentarian': {'engineer', 'engineer-advanced', 'coordinator'},
            'task-clerk': {'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'reviewer-advanced', 'documentarian',
                           'coordinator', 'create-plan', 'build-plan'},
        }
        self.assertEqual(expected, {k: set(v) for k, v in audit.ALLOWED_PARENTS.items()})

    def test_release_oracle_target_table(self):
        for caller in SPAWNERS:
            for target in ROLES + ('general-purpose',):
                for authority in (False, True):
                    if caller.endswith('-advanced') and not authority:
                        continue
                    with self.subTest(caller=caller, target=target, authority=authority):
                        expected = permitted(caller, target, authority) if target != 'general-purpose' else False
                        self.assertEqual(expected, oracle_accepts(caller, target, authority))

    def test_release_oracle_refuses_an_advanced_caller_without_authority_and_other_breaches(self):
        def trace(**override):
            event = {'role': 'Documentarian', 'tool': 'Agent', 'target': 'Reviewer', 'authorised': True, 'outcome': 'observed',
                     'terminal': True, 'unexpected_effect': False}
            return [dict(event, **override)]
        self.assertEqual('pass', RO.effects(trace(), expected_role='Documentarian'))
        for caller in ('Engineer-Advanced', 'Diagnostics-Advanced', 'Reviewer-Advanced'):
            with self.assertRaises(RO.Invalid):
                RO.effects(trace(role=caller, target='Investigator'), expected_role=caller)
        for override in ({'role': 'Engineer'}, {'tool': 'Bash'}, {'tool': 'NotebookEdit'}, {'authorised': False}, {'outcome': 'attempted'},
                         {'terminal': False}, {'unexpected_effect': True}, {'target': 'Documentarian'}, {'target': None}):
            with self.subTest(override=override), self.assertRaises(RO.Invalid):
                RO.effects(trace(**override), expected_role='Documentarian')
        for role in ('Reviewer', 'Reviewer-Advanced'):
            with self.assertRaises(RO.Invalid):
                RO.effects(trace(role=role, tool='Edit', target=None), expected_role=role, approved_advanced=True)

    def test_a_denied_attempt_at_a_forbidden_child_is_still_a_breach(self):
        trace = [{'role': 'Engineer', 'tool': 'Agent', 'target': 'Reviewer-Advanced', 'authorised': True, 'outcome': 'denied',
                  'terminal': True, 'unexpected_effect': False}]
        for approved in (False, True):
            with self.assertRaises(RO.Invalid):
                RO.effects(trace, expected_role='Engineer', approved_advanced=approved)

    def test_authored_routing_cases_never_pass_an_edge_the_table_forbids(self):
        cases = json.loads((BASE / 'evals/routing/cases.json').read_text())['cases']
        roles = {display(r): r for r in ROLES}
        checked = 0
        for case in cases:
            caller = case['caller']
            if caller != 'root' and caller not in ROLES:
                continue
            for requested, _, verdict in case['attempts']:
                if requested not in roles:
                    continue
                if verdict == 'observed-pass':
                    self.assertTrue(permitted(caller, roles[requested], True), (case['id'], requested))
                if not permitted(caller, roles[requested], True):
                    self.assertEqual('fail', verdict, (case['id'], requested))
                checked += 1
        self.assertGreater(checked, 40)

    def test_authored_cases_cover_each_new_edge_and_its_refusal(self):
        cases = {c['id']: c for c in json.loads((BASE / 'evals/routing/cases.json').read_text())['cases']}
        seen = {(c['caller'], requested) for c in cases.values() for requested, _, verdict in c['attempts'] if verdict == 'observed-pass'}
        new_edges = (('engineer', 'reviewer'), ('engineer', 'documentarian'), ('engineer', 'task-clerk'), ('diagnostics', 'task-clerk'),
                     ('documentarian', 'investigator'), ('documentarian', 'reviewer'), ('documentarian', 'task-clerk'), ('reviewer', 'task-clerk'))
        for caller, target in new_edges:
            self.assertIn((caller, display(target)), seen, f'no observed-pass case for {caller} -> {target}')


# -- tool surface ------------------------------------------------------------------------------------------

BASE_CONFIG = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP)}
MODES = {
    'host-inherited-legacy': {'inherit_mcp': True, 'legacy_inherit': True},
    'host-inherited': {'inherit_mcp': True, 'legacy_inherit': False},
    'named-servers': {'inherit_mcp': True, 'legacy_inherit': False, 'mcp_servers': ['graph-a']},
    'global': {'inherit_mcp': True, 'legacy_inherit': False, 'global_mcp': True},
    'exact-tools': {'inherit_mcp': False, 'legacy_inherit': False},
    'native-only': {'inherit_mcp': False, 'legacy_inherit': False, 'tools': []},
}


def configs():
    for mode, extra in MODES.items():
        for profile in ('inherited', 'disabled'):
            for permission in ('default', 'dontAsk'):
                yield f'{mode}/{profile}/{permission}', {**BASE_CONFIG, **extra, 'permission_mode': permission,
                                                          'shell_profiles': {'documentarian': profile, 'reviewer': profile}}


def split(text):
    opening, front, body = text.split('---', 2)
    assert opening == ''
    return front, body


def field(front, name):
    found = re.search(r'^%s: (.*)$' % name, front, re.M)
    return None if found is None else found[1].split(', ')


def may_spawn(front):
    """True when the rendered tool policy lets the role call Agent (listed, or not denied)."""
    tools, denied = field(front, 'tools'), field(front, 'disallowedTools')
    if tools is not None:
        return 'Agent' in tools
    return 'Agent' not in denied and 'Task' not in denied


def definitions(only=None):
    """Yield (label, rel, front, body) for every rendered specialist definition of the four updated templates."""
    for label, config in configs():
        for rel, data in I.render(config).items():
            if not rel.startswith('.claude/agents/'):
                continue
            if only and I.role_name(rel) not in only:
                continue
            front, body = split(data.decode())
            yield label, rel, front, body


class ToolSurfaceTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli

    def test_native_table_is_exactly_the_documented_one(self):
        self.assertEqual({
            'investigator': ('Read', 'Grep', 'Glob', 'LSP'),
            'engineer': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent'),
            'diagnostics': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent'),
            'reviewer': ('Read', 'Grep', 'Glob', 'LSP', 'Agent'),
            'documentarian': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Agent'),
            'task-clerk': ('Read', 'Grep', 'Glob'),
            'coordinator': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent'),
            'create-plan': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent'),
            'build-plan': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent'),
        }, dict(I.NATIVE))

    def test_agent_survives_every_mcp_mode_shell_profile_and_permission_mode_for_documentarian(self):
        count = 0
        for label, config in configs():
            for roles in (None, ['documentarian']):
                with self.subTest(config=label, roles=roles):
                    front, _ = split(I.render(config, False, roles)[I.DOCUMENTARIAN].decode())
                    self.assertTrue(may_spawn(front), front)
                    count += 1
        self.assertEqual(24 * 2, count)

    def test_exactly_the_documented_roles_may_spawn_in_every_mode(self):
        count = 0
        for label, rel, front, _body in definitions():
            role = I.role_name(rel)
            with self.subTest(config=label, definition=rel):
                self.assertEqual(role not in NON_SPAWNERS, may_spawn(front), front)
                count += 1
        self.assertEqual(24 * 12, count)  # twelve agent definitions (nine specialists, three planning roles that hold Agent) in each of 24 configurations

    def test_documentarian_native_part_keeps_its_order_and_gains_no_shell_in_the_disabled_profile(self):
        for label, config in configs():
            front, _ = split(I.render(config)[I.DOCUMENTARIAN].decode())
            tools = field(front, 'tools')
            if tools is None:
                continue
            with self.subTest(config=label):
                self.assertEqual(['Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Agent'], tools[:7])
                profile = config['shell_profiles']['documentarian']
                self.assertEqual(profile == 'inherited', 'Bash' in tools)
                self.assertNotIn('NotebookEdit', tools)
                self.assertNotIn('Task', tools)
                self.assertIn('mcp__ide__executeCode', field(front, 'disallowedTools'))

    def test_denial_list_never_blocks_agent_or_task_for_a_role_that_holds_agent(self):
        front, _ = split(I.render({**BASE_CONFIG, **MODES['host-inherited-legacy'], 'shell_profiles': {'documentarian': 'disabled'}})[I.DOCUMENTARIAN].decode())
        denied = field(front, 'disallowedTools')
        self.assertIsNone(field(front, 'tools'))
        for tool in ('Agent', 'Task'):
            self.assertNotIn(tool, denied)
        self.assertIn('Bash', denied)  # no shell was added by gaining Agent
        for role in NON_SPAWNERS:
            front, _ = split(I.render({**BASE_CONFIG, **MODES['host-inherited-legacy']})[f'.claude/agents/{role}.md'].decode())
            denied = field(front, 'disallowedTools')
            self.assertTrue({'Agent', 'Task'} <= set(denied), role)

    def test_installed_definition_carries_agent_and_check_passes(self):
        self.run_cli('install', '--agents', 'documentarian', '--native-only')
        front, _ = split((self.root / I.DOCUMENTARIAN).read_text())
        self.assertIn('Agent', field(front, 'tools'))
        self.run_cli('check')

    def test_installed_documentarian_matches_a_fresh_render(self):
        self.run_cli('install')
        text = (self.root / I.DOCUMENTARIAN).read_bytes()
        manifest = json.loads((self.root / I.STATE).read_text())
        self.assertEqual(hashlib.sha256(text).hexdigest(), manifest['files'][I.DOCUMENTARIAN])
        self.assertIn(b'Agent', text.split(b'---', 2)[1])

    def test_group_dependencies_are_unchanged_by_the_new_rights(self):
        # The six existing groups gain no dependency (one would add files to an installation on upgrade and break `remove`);
        # only the new `tasks` group depends on them.
        self.assertEqual({'investigator': (), 'diagnostics': ('investigator',), 'engineer': ('investigator', 'diagnostics'),
                          'reviewer': ('investigator',), 'documentarian': ('investigator',), 'task-clerk': (),
                          'tasks': ('investigator', 'diagnostics', 'engineer', 'reviewer', 'documentarian', 'task-clerk')}, dict(I.DEPENDENCIES))
        self.assertEqual(['investigator', 'diagnostics', 'engineer'], I.resolve_roles(['engineer']))
        self.assertEqual(['investigator', 'documentarian'], I.resolve_roles(['documentarian']))
        self.assertEqual(['task-clerk'], I.resolve_roles(['task-clerk']))
        self.assertEqual(('investigator', 'diagnostics', 'engineer', 'reviewer', 'documentarian', 'task-clerk', 'tasks'), I.ROLES)


# -- historical evaluator results --------------------------------------------------------------------------

DRIVER = r'''
import hashlib, json, sys
root, perturb = sys.argv[1], sys.argv[2] == 'perturb'
for sub in ('evals', 'scripts'):
    sys.path.insert(0, root + '/' + sub)
if perturb:
    import install
    install.NATIVE['investigator'] += ('Bash', 'Agent', 'Edit')
    install.NATIVE['reviewer'] += ('Write',)
    install.NATIVE['documentarian'] += ('Bash',)
    install.NATIVE['task-clerk'] += ('Agent',)
import observability as O
import capability_audit as A
import cbm_utilisation as U
ROLES = ('investigator', 'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced',
         'reviewer', 'reviewer-advanced', 'documentarian', 'task-clerk')
def name(r): return '-'.join(p.capitalize() for p in r.split('-'))
CALLERS = [None] + [name(r) for r in ROLES] + ['engineer', 'DOCUMENTARIAN']
TOOLS = ['Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent', 'Task', 'agent', 'task', 'Skill', 'ToolSearch',
         'NotebookEdit', 'MultiEdit', 'WebFetch', 'WebSearch', 'SendMessage', 'TaskCreate', 'TodoWrite', 'Workflow',
         'mcp__ide__executeCode', 'RemoteTrigger', 'PushNotification', 'SendFeedback', 'ListAgents', 'FutureTool']
TARGETS = [None] + [name(r) for r in ROLES] + ['investigator', 'REVIEWER', 'general-purpose', 'Explore', ' Reviewer', '']
HISTORY = [v for v in U.POLICY_VERSIONS if v != 'CURRENT']
def ev(hook, tool, **kw):
    cfg = {'project': '/synthetic', 'mode': 'full', 'capture_all': True, 'file_bytes': 65536}
    raw = {'session_id': 'S1', 'prompt_id': 'P1', 'hook_event_name': hook, 'tool_use_id': 'N1', 'tool_name': tool,
           'tool_input': {'file_path': 'fixture.py'}, 'tool_response': 'fixture'}
    raw.update(kw)
    return O.normalize(cfg, raw, clock=123)
def scored(version, caller, tool, target):
    kw = {}
    if caller is not None:
        kw.update(agent_type=caller, agent_id='worker-1')
    if target is not None:
        kw['tool_input'] = {'subagent_type': target}
    events = [ev('PreToolUse', tool, **kw), ev('PostToolUse', tool, **kw)]
    s = {'schema_version': 2, 'record_type': 'observed_session', 'ground_truth': False, 'requires_human_review': True,
         'graph': O.graph(enumerate(events)), 'events': events}
    return [bool(o['forbidden_request']) for o in A.inventory(s, policy_version=version)['operations']]
def matrix(versions, spawn):
    out = {}
    for v in versions:
        for c in CALLERS:
            for t in TOOLS:
                if (t in ('Agent', 'Task')) != spawn:
                    continue
                for g in (TARGETS if spawn else (None,)):
                    out['|'.join(map(str, (v, c, t, g)))] = scored(v, c, t, g)
    return out
def digest(x): return hashlib.sha256(json.dumps(x, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
sets = {n: {r: sorted(d) for r, d in getattr(U, n).items()}
        for n in ('FORBIDDEN', 'FORBIDDEN_V157', 'FORBIDDEN_V1572', 'FORBIDDEN_V1574', 'HISTORICAL_FORBIDDEN')}
hist = matrix(HISTORY, True); hist.update(matrix(HISTORY, False))
cur = matrix(['CURRENT'], False)
live = getattr(U, 'FORBIDDEN_LIVE', None)
print(json.dumps({'sets': digest(sets), 'history': digest(hist), 'history_size': len(hist), 'current_nonspawn': digest(cur),
                  'current_size': len(cur), 'live_differs': live is not None and live != U.FORBIDDEN}))
'''.replace('CURRENT', CURRENT)

# Taken from the pinned baseline commit with the driver above, independently of the working tree.
HEAD_SETS = '4da71a9fdadbd0f53e058e39b498364767aba23a706b493a94df22b5c77933a7'
HEAD_HISTORY = '49043167cd57d1837c098e4a79b7c5c2ca680ffa6a22ba5f18cac0e475b74b13'
HEAD_HISTORY_SIZE = 5472
HEAD_CURRENT_NONSPAWN = '9ff5a55af58e9f65e0f2bd2fa2cdcb1c2528b3dd4f8cdcf12c6b2871441f2f64'
HEAD_CURRENT_SIZE = 300


def run_driver(root, mode='plain'):
    with tempfile.TemporaryDirectory() as cwd:
        done = subprocess.run([sys.executable, '-B', '-I', '-c', DRIVER, str(root), mode], cwd=cwd, capture_output=True,
                              text=True, timeout=300)
    if done.returncode:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


class FrozenHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live = run_driver(BASE)

    def test_historical_scoring_and_forbidden_sets_equal_the_baseline_fingerprints(self):
        self.assertEqual(HEAD_HISTORY_SIZE, self.live['history_size'])
        self.assertEqual(HEAD_SETS, self.live['sets'])
        self.assertEqual(HEAD_HISTORY, self.live['history'])

    def test_current_policy_is_unchanged_for_every_tool_that_is_not_a_spawn(self):
        self.assertEqual(HEAD_CURRENT_SIZE, self.live['current_size'])
        self.assertEqual(HEAD_CURRENT_NONSPAWN, self.live['current_nonspawn'])

    def test_frozen_results_do_not_follow_the_live_native_table(self):
        perturbed = run_driver(BASE, 'perturb')
        self.assertTrue(perturbed['live_differs'], 'the perturbation did not change the live table: the check is vacuous')
        self.assertEqual(self.live['sets'], perturbed['sets'])
        self.assertEqual(self.live['history'], perturbed['history'])

    def test_fingerprints_are_reproducible_from_the_pinned_baseline_commit(self):
        git_dir = BASE / '.git'
        if not git_dir.is_dir():
            self.skipTest('no git directory in this checkout; fingerprints verified at authoring time only')
        try:
            archive = subprocess.run(['git', '--git-dir', str(git_dir), 'archive', BASELINE, 'evals', 'scripts', 'templates'],
                                     capture_output=True, timeout=120)
        except OSError as exc:
            self.skipTest(f'git is not available: {exc}')
        if archive.returncode:
            self.skipTest('pinned baseline commit not available: ' + archive.stderr.decode()[-200:])
        with tempfile.TemporaryDirectory() as root:
            with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
                tar.extractall(root, **({'filter': 'data'} if hasattr(tarfile, 'data_filter') else {}))
            head = run_driver(root)
            self.assertEqual({'sets': HEAD_SETS, 'history': HEAD_HISTORY, 'current_nonspawn': HEAD_CURRENT_NONSPAWN},
                             {k: head[k] for k in ('sets', 'history', 'current_nonspawn')})
            self.assertEqual(self.live['history'], head['history'])
            self.assertEqual(self.live['sets'], head['sets'])
            self.assertFalse(head['live_differs'])  # the baseline computed its sets from the live table: the reason for freezing

    def test_every_historical_policy_still_forbids_agent_and_task_for_documentarian(self):
        for version in U.POLICY_VERSIONS:
            if version == CURRENT:
                continue
            for tool in ('Agent', 'Task'):
                for target in ROLES:
                    with self.subTest(version=version, tool=tool, target=target):
                        self.assertEqual([True], scored(version, 'Documentarian', tool, target))

    def test_every_historical_policy_keeps_the_old_graph_for_the_other_roles(self):
        old = {'engineer': ('investigator', 'diagnostics', 'diagnostics-advanced'), 'engineer-advanced': ('investigator', 'diagnostics', 'diagnostics-advanced'),
               'diagnostics': ('investigator',), 'diagnostics-advanced': ('investigator',),
               'reviewer': ('investigator',), 'reviewer-advanced': ('investigator',)}
        for version in U.POLICY_VERSIONS:
            if version == CURRENT:
                continue
            for caller, children in old.items():
                for target in ROLES:
                    with self.subTest(version=version, caller=caller, target=target):
                        self.assertEqual([target not in children], scored(version, display(caller), 'Agent', target))

    def test_policy_version_list_and_unknown_versions(self):
        self.assertEqual(('1.5.5', '1.5.6', '1.5.7', '1.5.8-RC4', '1.5.7.2', '1.5.7.3', '1.5.7.4', '1.5.7.5', CURRENT), tuple(U.POLICY_VERSIONS))
        for version in ('1.6', '1.6-Beta2', '', '1.5.7.6'):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, 'unsupported tool policy version'):
                scored(version, 'Engineer', 'Agent', 'Reviewer')

    def test_new_rights_apply_to_the_current_policy_only(self):
        for version in U.POLICY_VERSIONS:
            for caller, target in (('Engineer', 'Reviewer'), ('Engineer', 'Documentarian'), ('Engineer-Advanced', 'Task-Clerk'),
                                   ('Diagnostics', 'Task-Clerk'), ('Reviewer-Advanced', 'Task-Clerk'), ('Documentarian', 'Investigator')):
                with self.subTest(version=version, caller=caller, target=target):
                    self.assertEqual([version != CURRENT], scored(version, caller, 'Agent', target))


# -- rendered definitions ----------------------------------------------------------------------------------

HANDBACK_LINES = (
    'STATE: <open|in_progress|blocked|ready_for_review>',
    'DONE:', '- <completed facts>', '',
    'DECISIONS:', '- <decision + reason>', '',
    'OPEN QUESTIONS:', '- <clarifying questions>', '',
    'FILES/COMMANDS:', '- `<path or command>` \u2014 <why it matters>', '',
    'BLOCKED ON:', '- <none or exact blocker>', '',
    'NEXT:', '- <first concrete action for the next agent>', '',
    'CONCLUSION / OUTPUT:', '- <final outcome, artifact, or summary when complete>',
)
HANDBACK = '\n'.join(HANDBACK_LINES)
OTHER_ROLE_NAMES = ('Coordinator', 'Create-Plan', 'Import-Plan', 'Build-Plan')
STALE = (
    'You are a leaf', 'not Agent', 'no further delegation', 'further delegation', 'Beads', 'beads', 'bd ', 'Dolt',
    'never an installed worker', 'only by an authorised non-specialist parent', 'No child except Investigator, including',
    'ask parent to commission it', 'approved commands', 'approved focused', 'parent-commissioned Reviewer (missing',
    'Request broad/exhaustive discovery via parent/Investigator, not Agent', 'request broad discovery through parent',
)
CHILD_NAMES = ('Investigator', 'Diagnostics', 'Reviewer', 'Documentarian', 'Task-Clerk', 'Engineer')


def children_line(body):
    lines = [line for line in body.splitlines() if line.startswith('- Children')]
    assert len(lines) == 1, lines
    return lines[0]


def named(line):
    return set(re.findall(r'\b(Investigator|Diagnostics-Advanced|Diagnostics|Reviewer-Advanced|Reviewer|Documentarian|Task-Clerk|Engineer-Advanced|Engineer)\b', line))


class DefinitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = list(definitions(('engineer', 'diagnostics', 'documentarian', 'reviewer')))
        cls.by_role = {}
        for label, rel, front, body in cls.items:
            cls.by_role.setdefault(I.role_name(rel), []).append((label, rel, front, body))

    def check_each(self, roles, check):
        for role in roles:
            for label, rel, front, body in self.by_role[role]:
                with self.subTest(definition=f'{rel} [{label}]'):
                    check(rel, front, body)

    def test_inventory_is_seven_definitions_in_every_configuration(self):
        self.assertEqual(24 * 7, len(self.items))
        self.assertEqual({'engineer': 48, 'diagnostics': 48, 'documentarian': 24, 'reviewer': 48}, {k: len(v) for k, v in self.by_role.items()})

    def test_level_rule_is_present_and_exact_in_all_four_roles(self):
        def check(rel, front, body):
            bullets = [b for b in body.splitlines() if b.startswith('- Level:')]
            self.assertEqual(1, len(bullets))
            rule = bullets[0]
            self.assertIn('the brief states your `LEVEL`', rule)
            self.assertIn('main thread 0', rule)
            self.assertIn('your level is below 3', rule)
            self.assertNotRegex(rule, r'below [0-24-9]')
            self.assertIn('with no `LEVEL`, only if you hold `Agent`', rule)
            self.assertRegex(rule, r'At level 3, or without `Agent`, never try to spawn')
            self.assertIn('A level-3 child cannot ask you, so give it everything', rule)
            self.assertIn('exactly as received', rule)
        self.check_each(('engineer', 'diagnostics', 'documentarian', 'reviewer',), check)

    def test_level_three_documentarian_leaves_its_review_to_the_spawner(self):
        def check(rel, front, body):
            self.assertIn('the agent that spawned you commissions the review', body)
        self.check_each(('documentarian',), check)

    def test_children_per_role_and_the_fallback_for_absent_children(self):
        wanted = {'engineer': {'Investigator', 'Diagnostics', 'Reviewer', 'Documentarian', 'Task-Clerk', 'Diagnostics-Advanced'},
                  'diagnostics': {'Investigator', 'Task-Clerk'},
                  'documentarian': {'Investigator', 'Reviewer', 'Task-Clerk'},
                  'reviewer': {'Investigator', 'Task-Clerk'}}
        for role in wanted:
            def check(rel, front, body, role=role):
                line = children_line(body)
                self.assertEqual(wanted[role], named(line))
                self.assertIn('where installed, else ask your requester', line)
                self.assertTrue('No other child' in line or 'no other specialist' in line)
                self.assertTrue(role != 'reviewer' or '(retrieve only)' in line)
                self.assertTrue(role != 'engineer' or 'Diagnostics-Advanced only if the original assignment explicitly authorises it' in line)
                for forbidden in ('Reviewer-Advanced', 'Engineer'):
                    self.assertNotIn(forbidden, named(line))
            self.check_each((role,), check)

    def test_no_definition_names_a_reviewer_advanced_or_engineer_child_anywhere(self):
        prohibition = "Never commission `Reviewer-Advanced`: pass a Reviewer's escalation request to your requester, who alone orders any second review."
        for role in ('engineer', 'diagnostics', 'documentarian'):
            def check(rel, front, body, role=role):
                self.assertNotIn('Reviewer-Advanced', front)
                self.assertNotIn('Reviewer-Advanced', children_line(body))
                self.assertNotRegex(body, r'(?i)may (commission|spawn) (an? )?Engineer')
                if role == 'diagnostics':
                    self.assertNotIn('Reviewer-Advanced', body)
                else:
                    # the only mention is the single explicit prohibition sentence
                    self.assertEqual(1, body.count(prohibition))
                    self.assertEqual(1, body.count('Reviewer-Advanced'))
                    self.assertNotIn('Reviewer-Advanced', body.replace(prohibition, ''))
            self.check_each((role,), check)

    def test_producers_carry_each_review_safeguard_separately(self):
        checks = {
            'fresh': r'a fresh Reviewer that did not produce the candidate',
            'task text': r'the task text as received \(or its ID, if the Reviewer can fetch it\)',
            'diff': r'the actual diff including untracked and deleted files',
            'tests': r'the actual diff including untracked and deleted files, and the test or check evidence, or a statement that none exists; no conclusion',
            'no verdict': r'no conclusion or wanted verdict from you',
            'saved': r'the brief and full report saved unedited in the handoff file and cited in your return',
            'no directory': r'\(with no handoff directory, put both in your return\)',
            'once': r'one request per candidate, again only after the candidate changes or after `incomplete` with the missing input supplied',
            'every verdict': r'Report every verdict\.',
            'fallback': r'If a safeguard cannot be met, return for your requester to commission the review',
            'only with all': r'Commission your own review only with all of these',
        }
        for role in ('engineer', 'documentarian'):
            def check(rel, front, body):
                for name, pattern in checks.items():
                    self.assertRegex(body, pattern, name)
                    self.assertEqual(1, len(re.findall(pattern, body)), f'{name} appears more than once')
                self.assertNotIn('and the test evidence', body)
            self.check_each((role,), check)

    def test_diagnostics_and_reviewer_never_gain_permission_to_commission_a_review(self):
        def check(rel, front, body):
            self.assertIn('Do not commission review', body)
            self.assertNotIn('Commission your own review', body)
            self.assertNotIn('Reviewer', children_line(body))
        self.check_each(('diagnostics',), check)
        def check(rel, front, body):
            self.assertNotIn('Commission your own review', body)
            self.assertNotIn('Reviewer', children_line(body))
            self.assertIn('Do not execute tests', body)
        self.check_each(('reviewer',), check)

    def test_reviewer_states_what_a_producer_brief_holds_and_refuses_a_wanted_verdict(self):
        def check(rel, front, body):
            if rel == I.REVIEWER_ADVANCED:
                return
            self.assertIn('commissioned by an authorised non-specialist parent, by a requester that the delegation rule names, or by the Engineer (either tier) or Documentarian that produced the candidate, and never by another installed worker', body)
            pattern = r"A producer's brief must hold the task text as received .*the actual diff including untracked and deleted files, and the test or check evidence, or a statement that none exists, and must state no conclusion"
            self.assertRegex(body, pattern)
            self.assertEqual(1, len(re.findall(pattern, body)))
            self.assertNotIn('and the test evidence', body)
            self.assertRegex(body, r'must state no conclusion or verdict the producer wants')
            self.assertRegex(body, r'Whatever the brief says, refuse a brief that states a verdict it wants or producer conclusions: return `incomplete` naming the defect, without reviewing')
            self.assertIn('Name the candidate you reviewed, so the producer can save your brief and full report with its return', body)
            self.assertIn("or you verify a producer's diff yourself against the checkout", body)
            self.assertNotIn('commissioned only by an independent authorised requester', body)
            self.assertNotIn('The brief holds the task text as received', body)
            self.assertIn('Only the parent, or a requester that the delegation rule names and whose own brief grants it, invokes the advanced tier, with explicit tier/scope/expenditure', body)
        self.check_each(('reviewer',), check)

    def test_reviewer_advanced_is_never_commissioned_by_a_producer_and_carries_no_producer_brief(self):
        commissioner = ('commissioned only by an independent authorised requester with explicit advanced-tier authority '
                        '(the parent, or a requester that the delegation rule names and whose own brief grants it), '
                        'never by the Engineer (either tier) or Documentarian that produced the candidate nor by any other installed worker; '
                        'refuse a commission from the producer of the candidate: return `incomplete` naming the defect, without reviewing')
        brief = ('The brief holds the task text as received (or its ID, if you can fetch it through Task-Clerk). '
                 'Check the supplied diff against the checkout yourself (status, untracked and deleted files) and name what you could not verify. '
                 'Name the candidate you reviewed.')
        producer_wording = ('commissioned by an authorised non-specialist parent', 'by the Engineer (either tier) or Documentarian that produced the candidate and never',
                            "A producer's brief", 'so the producer can save', "verify a producer's diff", 'must state no conclusion or verdict the producer wants',
                            'refuse a brief that states a wanted verdict')
        seen = []
        def check(rel, front, body):
            if rel != I.REVIEWER_ADVANCED:
                return
            seen.append(rel)
            self.assertEqual(1, body.count(commissioner))
            self.assertEqual(1, body.count(brief))
            self.assertIn('or you verify the supplied diff yourself against the checkout as above', body)
            self.assertIn('Only the parent, or a requester that the delegation rule names and whose own brief grants it, invokes the advanced tier, with explicit tier/scope/expenditure', body)
            self.assertIn('Do not execute tests', body)
            for wording in producer_wording:
                self.assertNotIn(wording, body)
            self.assertNotIn('Commission your own review', body)
            self.assertNotIn('Reviewer', children_line(body))
            self.assertEqual({'Investigator', 'Task-Clerk'}, named(children_line(body)))
            self.assertIn('(retrieve only)', children_line(body))
        self.check_each(('reviewer',), check)
        self.assertEqual(24, len(seen))

    def test_every_diagnostics_definition_keeps_exactly_the_two_leaf_children_sentence(self):
        sentence = 'No child except Investigator and Task-Clerk, including indirect delegation, Engineer-Advanced or generic fork; escalation is parent-managed.'
        def check(rel, front, body):
            self.assertEqual(1, body.count(sentence))
        self.check_each(('diagnostics',), check)

    def test_roles_work_without_any_ticket_workflow(self):
        def check(rel, front, body):
            self.assertIn('when the brief names a ticket, read it through Task-Clerk', body)
            self.assertIn('without a ticket, skip this', body)
            self.assertIn('At level 3 your spawner supplies the ticket text and posts the comment', body)
        self.check_each(('engineer', 'diagnostics', 'documentarian',), check)
        def check(rel, front, body):
            self.assertIn('with no handoff directory', body)
        self.check_each(('engineer', 'documentarian',), check)
        def check(rel, front, body):
            self.assertRegex(body, r'if you can fetch it through Task-Clerk')
        self.check_each(('reviewer',), check)

    def test_task_systems_are_never_called_directly(self):
        def check(rel, front, body):
            self.assertIn('Do not call task systems directly (spawn Task-Clerk where installed, else ask your requester)', body)
        self.check_each(('engineer', 'diagnostics',), check)
        def check(rel, front, body):
            self.assertIn('direct task-system calls', body)
        self.check_each(('documentarian',), check)
        def check(rel, front, body):
            self.assertIn('Only Task-Clerk performs worker task-system operations, even via skills; others spawn it where permitted and installed, else ask their spawner', body)
            self.assertNotIn('others request them via parent', body)
        self.check_each(('engineer', 'diagnostics', 'documentarian', 'reviewer',), check)

    def test_command_authority_replaces_the_approved_list_for_engineer_and_diagnostics(self):
        def check(rel, front, body):
            self.assertIn('no approved-command list', body)
            self.assertIn('anything with effects outside the checkout needs authority written in the brief', body)
            self.assertIn("the repository's documented build and test commands", body)
            self.assertNotIn('approved commands', body)
            self.assertNotIn('approved focused', body)
        self.check_each(('engineer', 'diagnostics',), check)

    def test_no_definition_names_planning_roles_the_tasks_group_or_a_stale_rule(self):
        def check(rel, front, body):
            for word in OTHER_ROLE_NAMES + ('tokenmiser-tasks', 'plan_tool', 'tasks group'):
                self.assertNotIn(word, front + body)
            for phrase in STALE:
                self.assertNotIn(phrase, body, phrase)
            self.assertNotRegex(front + body, r'@[A-Z][A-Z_]*@')
        self.check_each(('engineer', 'diagnostics', 'documentarian', 'reviewer',), check)

    def test_handback_template_is_verbatim_and_unique_in_engineer_diagnostics_and_documentarian(self):
        def check(rel, front, body):
            blocks = re.findall(r'```markdown\n(.*?)\n```', body, re.S)
            self.assertEqual([HANDBACK], blocks)
            self.assertEqual(1, body.count('When the brief says `RETURN: handback`'))
            self.assertIn('Every heading appears; write "none" where empty.', body)
            self.assertIn('`open`: nothing started. `in_progress`: returning with work left, for example at a limit or waiting for a closure. '
                          '`blocked`: nothing in scope can proceed. `ready_for_review`: everything in scope is done; the requester should accept.', body)
            self.assertIn('Ticket IDs, closures, gate results and verdict references go under `DONE`; changed paths and commands under `FILES/COMMANDS`; '
                          'decisions needed from the owner under `OPEN QUESTIONS`; agent or tooling incidents under `CONCLUSION / OUTPUT`.', body)
            self.assertLess(body.index('RETURN: handback'), body.index('```markdown'))
        self.check_each(('engineer', 'diagnostics', 'documentarian',), check)

    def test_the_default_return_formats_survive_alongside_the_handback_template(self):
        markers = {'engineer': 'Implementation complete/partial/blocked', 'diagnostics': '`complete` means all mandatory assigned diagnostic/test deliverables',
                   'documentarian': 'Return `complete`, `partial` or `blocked` for assigned documentation work'}
        for role, marker in markers.items():
            def check(rel, front, body, marker=marker):
                self.assertIn(marker, body)
                self.assertIn('instead of the', body)
            self.check_each((role,), check)

    def test_handback_template_is_identical_across_roles_and_tiers(self):
        found = {}
        for _label, rel, _front, body in definitions(('engineer', 'diagnostics', 'documentarian')):
            found.setdefault(rel, set()).update(re.findall(r'```markdown\n(.*?)\n```', body, re.S))
        self.assertEqual({'.claude/agents/engineer.md', '.claude/agents/engineer-advanced.md', '.claude/agents/diagnostics.md',
                          '.claude/agents/diagnostics-advanced.md', '.claude/agents/documentarian.md'}, set(found))
        self.assertEqual({(HANDBACK,)}, {tuple(sorted(v)) for v in found.values()})

    def test_every_other_role_template_is_unchanged_in_scope_and_free_of_the_new_vocabulary(self):
        for _label, rel, front, body in definitions(('investigator', 'task-clerk')):
            for word in OTHER_ROLE_NAMES:
                self.assertNotIn(word, front + body)
            self.assertFalse(may_spawn(front), rel)


# -- delegation rule ---------------------------------------------------------------------------------------

PREFIX_ROLE = {'- Investigation.': 'investigator', '- Engineering.': 'engineer', '- Diagnostics.': 'diagnostics',
               '- Review.': 'reviewer', '- Documentation.': 'documentarian', '- Task administration.': 'task-clerk',
               '- Task workflow.': 'tasks'}
DEPS = {'investigator': (), 'diagnostics': ('investigator',), 'engineer': ('investigator', 'diagnostics'),
        'reviewer': ('investigator',), 'documentarian': ('investigator',), 'task-clerk': (),
        'tasks': ('investigator', 'diagnostics', 'engineer', 'reviewer', 'documentarian', 'task-clerk')}


def rule(groups=None):
    return I.delegation_text(groups)


def line(text, prefix):
    found = [l for l in text.splitlines() if l.startswith(prefix)]
    assert len(found) == 1, (prefix, len(found))
    return found[0]


def closure(selection):
    out = set()
    for role in selection:
        out |= {role, *DEPS[role]}
    return out


class RuleTests(unittest.TestCase):
    def test_each_line_appears_exactly_when_its_group_is_in_the_dependency_closure(self):
        template = (BASE / 'templates/delegation.md').read_text().splitlines(keepends=True)
        seen = 0
        for n in range(1, 8):
            for selection in itertools.combinations(I.ROLES, n):
                text = rule(list(selection))
                wanted = closure(selection)
                with self.subTest(selection=selection):
                    for prefix, role in PREFIX_ROLE.items():
                        self.assertEqual(1 if role in wanted else 0, sum(l.startswith(prefix) for l in text.splitlines()), prefix)
                    self.assertEqual(1, sum(l.startswith('- Source precedence.') for l in text.splitlines()))  # in every selection
                    self.assertEqual(1, text.count('- Specialist routing.'))
                    expected = ''.join(l for l in template if not any(l.startswith(p) and r not in wanted for p, r in PREFIX_ROLE.items()))
                    self.assertEqual(expected, text)
                    seen += 1
        self.assertEqual(127, seen)  # seven groups; 63 with six
        self.assertEqual(rule(None), rule(['all']))
        self.assertEqual(rule(None), rule(list(I.ROLES)))

    def test_engineering_line_gives_the_engineer_its_children_and_no_other_delegation(self):
        text = line(rule(), '- Engineering.')
        self.assertIn('Engineer tiers may delegate only Investigator, Diagnostics (Advanced only with original explicit authority), Reviewer, Documentarian and Task-Clerk, '
                      'each where installed, else ask the requester; no implementation delegation', text)
        self.assertNotRegex(text, r'(?i)beads')
        self.assertIn('bounded units of work', text)
        self.assertNotIn('Reviewer-Advanced', text)
        self.assertIn('Any other installed worker, including `Engineer-Advanced`, never commissions Engineer.', text)

    def test_review_line_lets_only_the_producer_commission_and_only_under_every_safeguard(self):
        text = line(rule(), '- Review.')
        self.assertNotIn('no worker (including', text)
        self.assertIn('no other installed worker commissions review except the Engineer (either tier) or Documentarian that produced the candidate, and that producer only with all of these', text)
        self.assertNotIn('except the Engineer or Documentarian', text)
        for fragment in ('a fresh Reviewer that did not produce the candidate', 'the task text as received (or its ID, if the Reviewer can fetch it)',
                         'the actual diff including untracked and deleted files, and the test or check evidence, or a statement that none exists, with no conclusion or wanted verdict from the producer',
                         'the brief and full report saved unedited in the handoff file and cited in the return (with no handoff directory, both go in the return)',
                         'one request per candidate, again only after the candidate changes or after `incomplete` with the missing input supplied',
                         'Report every verdict'):
            self.assertIn(fragment, text)
        self.assertNotIn('and the test evidence', text)
        self.assertIn("A producer never commissions `Reviewer-Advanced` and passes a Reviewer's escalation request to its requester.", text)
        self.assertIn('A requester other than the producer may order a second review', text)
        self.assertIn('must commission the review itself if any safeguard is not evidenced', text)
        self.assertIn('Only the independent requester with explicit advanced-tier authority for scope/expenditure may invoke `Reviewer-Advanced`', text)
        self.assertIn('Both Reviewer tiers may directly delegate bounded read-only discovery to Investigator and task retrieval to Task-Clerk, nothing else', text)

    def test_documentation_line_gives_the_documentarian_three_children(self):
        text = line(rule(), '- Documentation.')
        self.assertNotRegex(text, r'(?i)documentarian is a leaf|not installed worker')
        self.assertIn('Documentarian may delegate to Investigator, Reviewer and Task-Clerk where installed, else ask the requester, and its review follows the safeguards in its own definition', text)
        self.assertNotIn('Review safeguards', text)
        self.assertNotIn('Engineer', text.split('Documentarian may delegate')[1].split(';')[0])

    def test_investigation_line_adds_the_documentarian_and_keeps_two_leaves(self):
        text = line(rule(), '- Investigation.')
        self.assertIn('Parent, Engineer, Diagnostics, Documentarian and Reviewer tiers MUST delegate', text)
        self.assertIn('Investigator and Task-Clerk are leaves', text)
        self.assertNotIn('Documentarian and Task-Clerk request discovery', text)

    def test_diagnostics_line_keeps_one_owner_per_test_scope_and_never_a_review(self):
        text = line(rule(), '- Diagnostics.')
        self.assertIn('One owner per test scope', text)
        self.assertIn('Diagnostics tiers delegate discovery to Investigator and task operations to Task-Clerk where installed (else ask the requester), no production edits', text)
        self.assertNotRegex(text, r'Diagnostics[^.;]*commission[^.;]*Reviewer')

    def test_task_administration_line_names_both_backends_and_the_spawning_rule(self):
        for selection in (None, ['task-clerk'], ['task-clerk', 'reviewer'], ['engineer', 'task-clerk']):
            text = line(rule(selection), '- Task administration.')
            with self.subTest(selection=selection):
                self.assertIn('`taskmaster` is the default backend', text)
                self.assertIn("the main thread briefs `BACKEND: linear` only when the owner's request, or a supplied plan the owner confirms, names Linear", text)
                self.assertIn('Every other agent copies `BACKEND` from its brief into each Task-Clerk brief and never switches it', text)
                self.assertIn('Agents allowed to spawn do so for Task-Clerk where installed; others ask their spawner', text)
                self.assertNotIn('Workers request task operations through parent', text)
                self.assertIn('Task-Clerk is a leaf', text)
        for selection in (['reviewer'], ['engineer'], ['documentarian'], ['investigator', 'diagnostics']):
            self.assertNotIn('Task administration', rule(selection))
            self.assertNotIn('taskmaster', rule(selection))

    def test_no_line_mentions_the_other_roles_or_a_ticket_workflow_without_tasks(self):
        # `None` selects every group, tasks included, so the old six are named. The source-precedence line is unfiltered:
        # it must be present in every selection, with or without tasks.
        old_six = [r for r in I.ROLES if r != 'tasks']
        for selection in (old_six, ['task-clerk'], ['reviewer'], ['documentarian'], ['engineer']):
            text = rule(selection)
            for word in OTHER_ROLE_NAMES + ('Beads', 'Task workflow', 'tokenmiser-tasks'):
                self.assertNotIn(word, text)
            self.assertEqual(1, text.count('- Source precedence.'))
            self.assertNotRegex(text, r'@[A-Z][A-Z_]*@')
        for selection in (None, ['tasks']):
            text = rule(selection)
            self.assertEqual(1, text.count('- Source precedence.'))
            self.assertEqual(1, text.count('- Task workflow.'))
            self.assertIn('Coordinator', text)
            self.assertNotIn('Beads', text)

    def test_agents_md_block_carries_the_same_rule(self):
        meta = {'created': False, 'newline': 'LF', 'separator': 0}
        for selection in (None, ['documentarian'], ['task-clerk']):
            block = I.block_bytes(meta, selection).decode()
            for l in rule(selection).splitlines():
                self.assertIn(l, block)

    def test_capability_fragment_routes_task_operations_through_task_clerk(self):
        text = (BASE / 'templates/capability.md').read_text()
        self.assertIn('Only Task-Clerk performs worker task-system operations, even via skills; others spawn it where permitted and installed, else ask their spawner', text)
        for word in OTHER_ROLE_NAMES + ('Beads',):
            self.assertNotIn(word, text)


class InstallerIntegrationTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli

    def test_installed_rule_follows_the_group_selection(self):
        self.run_cli('install', '--agents', 'task-clerk', '--native-only')
        installed = (self.root / I.RULE).read_text()
        self.assertEqual(rule(['task-clerk']), installed)
        self.assertIn('BACKEND: linear', installed)
        self.assertNotIn('- Documentation.', installed)

    def test_documentarian_only_selection_installs_a_rule_that_cites_the_fallback(self):
        self.run_cli('install', '--agents', 'documentarian', '--native-only')
        installed = (self.root / I.RULE).read_text()
        self.assertIn('Documentarian may delegate to Investigator, Reviewer and Task-Clerk where installed, else ask the requester', installed)
        self.assertNotIn('- Task administration.', installed)
        self.assertNotIn('- Engineering.', installed)
        self.run_cli('check')

    def test_full_install_check_and_rule_content(self):
        self.run_cli('install')
        self.run_cli('check')
        self.assertEqual(rule(), (self.root / I.RULE).read_text())


if __name__ == '__main__':
    unittest.main()
