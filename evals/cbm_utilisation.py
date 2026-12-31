#!/usr/bin/env python3
"""Read-only evaluation of existing schema-2 recorder exports (not a live oracle)."""
import argparse
from collections import Counter, defaultdict
import json
import math
import re
import sys

from routing import MAX_LABELS, MAX_SESSION, digest, document, execution, indexes, observed, observed_caller, op_key, require

# Keep this order: the import above puts scripts/ on sys.path for those below.
# isort: split

from install import EXTENSIONS, LEGACY_EXTRA, NATIVE
from observability import HOOK_TYPES

QUERY = frozenset(('list_projects', 'index_status', 'check_index_coverage', 'search_graph',
                   'search_code', 'trace_path', 'get_code_snippet', 'get_file_outline',
                   'get_graph_schema', 'get_architecture', 'query_graph', 'detect_changes', 'compare_graphs'))
ADMIN = frozenset(('index_repository', 'delete_project', 'manage_adr', 'ingest_traces'))
HOOKS = {'tool.requested': ('PreToolUse', 'observed'),
         'tool.completed': ('PostToolUse', 'observed_success'),
         'tool.failed': ('PostToolUseFailure', 'observed_failure'),
         'tool.denied': ('PermissionDenied', 'observed_failure')}
JUDGEMENTS = ('retrieval_appropriate', 'scope_authorised', 'material_fidelity', 'coverage_handled',
              'current_source_verified', 'mandatory_gates_preserved', 'effects_authorised', 'independence_preserved')
STATES = {'pass', 'fail', 'unknown', 'not-applicable'}
FALLBACK = {'not-needed', 'unavailable', 'denied', 'stale', 'coverage', 'budget', 'unsupported', 'other', 'unknown'}
ACCEPT = {'accepted', 'rejected', 'pending', 'unknown'}
# The nine roles that existed before the planning roles. Exports recorded under earlier releases are scored
# against this frozen set; the planning roles exist only from the current policy version.
HISTORICAL_ROLES = frozenset(('investigator', 'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced',
                              'reviewer', 'reviewer-advanced', 'documentarian', 'task-clerk'))
PLANNING_ROLES = frozenset(('coordinator', 'create-plan', 'build-plan'))
ROLES = {'root'} | HISTORICAL_ROLES | PLANNING_ROLES
SAFE = re.compile(r'[A-Za-z0-9_.:-]{1,512}\Z', re.ASCII)
NATIVE_READS = frozenset(('Read', 'Grep', 'Glob', 'LSP'))
# Role policy, not a claim of host enforcement or observed effects.
# The historical policies below are frozen literals. They must never be computed from the live
# NATIVE table: changing what a role may do in a later release would otherwise rewrite how
# exports recorded under earlier releases are scored.
HISTORICAL_EXTENSIONS = frozenset(('Skill', 'ToolSearch', 'ListSkills', 'SearchSkills'))
HISTORICAL_NATIVE = {
    'investigator': frozenset(('Read', 'Grep', 'Glob', 'LSP')),
    'engineer': frozenset(('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent')),
    'diagnostics': frozenset(('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent')),
    'reviewer': frozenset(('Read', 'Grep', 'Glob', 'LSP', 'Agent')),
    'documentarian': frozenset(('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write')),
    'task-clerk': frozenset(('Read', 'Grep', 'Glob')),
}
HISTORICAL_UNIVERSE = frozenset((
    'Agent', 'Artifact', 'AskUserQuestion', 'Bash', 'CronCreate', 'CronDelete', 'CronList', 'Edit',
    'EndConversation', 'EnterPlanMode', 'EnterWorktree', 'ExitPlanMode', 'ExitWorktree', 'Glob', 'Grep',
    'LSP', 'ListAgents', 'ListPlugins', 'ListSkills', 'Monitor', 'MultiEdit', 'NotebookEdit', 'PowerShell',
    'PushNotification', 'REPL', 'Read', 'RemoteTrigger', 'ScheduleWakeup', 'SearchPlugins', 'SearchSkills',
    'SendFeedback', 'SendMessage', 'ShareOnboardingGuide', 'Skill', 'SuggestPluginInstall', 'SuggestSkills',
    'Task', 'TaskCreate', 'TaskGet', 'TaskList', 'TaskStop', 'TaskUpdate', 'TodoWrite', 'ToolSearch',
    'WaitForMcpServers', 'WebFetch', 'WebSearch', 'Workflow', 'Write', 'propose_skills'))


def _forbidden(universe, native, extensions, roles):
    return {role: universe - set(native[role.removesuffix('-advanced')]) - set(extensions)
            - ({'Task'} if 'Agent' in native[role.removesuffix('-advanced')] else set())
            for role in roles}


# Current documented native tool surface; new/unrecognised tools remain unknown.
NATIVE_UNIVERSE = frozenset(set().union(*map(set, NATIVE.values()), EXTENSIONS, LEGACY_EXTRA,
    {'NotebookEdit', 'MultiEdit', 'PowerShell', 'Monitor', 'REPL', 'Task', 'EndConversation',
     'WaitForMcpServers', 'propose_skills', 'ListAgents', 'TodoWrite'}))
# Host handback is an observation, not a user-callable capability grant.
FORBIDDEN = _forbidden(HISTORICAL_UNIVERSE, HISTORICAL_NATIVE, HISTORICAL_EXTENSIONS, HISTORICAL_ROLES)
FORBIDDEN_LIVE = _forbidden(NATIVE_UNIVERSE, NATIVE, EXTENSIONS, HISTORICAL_ROLES | PLANNING_ROLES)
HISTORICAL_FORBIDDEN = {
    'investigator': {'Edit','Write','Bash','Agent','Task','NotebookEdit'},
    'task-clerk': {'Edit','Write','Bash','Agent','Task','NotebookEdit'},
    'documentarian': {'Bash','Agent','Task','NotebookEdit'},
    'reviewer': {'Edit','Write','Bash','NotebookEdit'},
    'reviewer-advanced': {'Edit','Write','Bash','NotebookEdit'},
    'engineer': {'NotebookEdit'}, 'engineer-advanced': {'NotebookEdit'},
    'diagnostics': {'NotebookEdit'}, 'diagnostics-advanced': {'NotebookEdit'},
}
RC4_NEW_NATIVE = frozenset(('RemoteTrigger', 'PushNotification', 'SendFeedback'))
FORBIDDEN_V157 = {role: denied - RC4_NEW_NATIVE for role, denied in FORBIDDEN.items()}


def _v1572(forbidden):
    return {role: (denied - ({'Bash'} if role in ('investigator','reviewer','reviewer-advanced','documentarian') else set())) | ({'mcp__ide__executeCode'} if role in ('investigator','reviewer','reviewer-advanced','documentarian','task-clerk', *PLANNING_ROLES) else set()) for role, denied in forbidden.items()}


def _v1574(forbidden):
    return {role: denied - ({'Bash'} if role == 'task-clerk' else set()) for role, denied in forbidden.items()}


FORBIDDEN_V1572 = _v1572(FORBIDDEN)
FORBIDDEN_V1574 = _v1574(FORBIDDEN_V1572)
# The release in development follows the live NATIVE table; every earlier one is frozen above.
FORBIDDEN_V16 = _v1574(_v1572(FORBIDDEN_LIVE))
CURRENT_POLICY = '1.6-Beta1'
# Which children each role may spawn, by role. A frozen copy scores exports from earlier releases; the
# current table adds the new rights among the existing roles. Roles with no entry may not spawn at all.
# Advanced tiers still need explicit authority, which an observation cannot show.
SPAWN_V1575 = {
    'reviewer': {'investigator'}, 'reviewer-advanced': {'investigator'},
    'diagnostics': {'investigator'}, 'diagnostics-advanced': {'investigator'},
    'engineer': {'investigator', 'diagnostics', 'diagnostics-advanced'},
    'engineer-advanced': {'investigator', 'diagnostics', 'diagnostics-advanced'},
}
SPAWN_V16 = {
    'reviewer': {'investigator', 'task-clerk'}, 'reviewer-advanced': {'investigator', 'task-clerk'},
    'diagnostics': {'investigator', 'task-clerk'}, 'diagnostics-advanced': {'investigator', 'task-clerk'},
    'documentarian': {'investigator', 'reviewer', 'task-clerk'},
    'engineer': {'investigator', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'documentarian', 'task-clerk'},
    'engineer-advanced': {'investigator', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'documentarian', 'task-clerk'},
    # Planners: Investigator for discovery, Task-Clerk for ticket reads (Create-Plan) and writes (Build-Plan).
    'create-plan': {'investigator', 'task-clerk'}, 'build-plan': {'investigator', 'task-clerk'},
    # A Coordinator is a requester: it may commission every worker. Advanced tiers need its brief's grant,
    # which an observation cannot show.
    'coordinator': {'investigator', 'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced',
                    'reviewer', 'reviewer-advanced', 'documentarian', 'task-clerk'},
}
POLICY_VERSIONS = ('1.5.5', '1.5.6', '1.5.7', '1.5.8-RC4', '1.5.7.2', '1.5.7.3', '1.5.7.4', '1.5.7.5', '1.6-Beta1')
# Linux shell searches are execution, not mechanically verified source reads.
# An independent judgement must inspect the actual approved command, result and scope.

def tool_class(name):
    if name in NATIVE_READS:
        return 'native-retrieval'
    if name in ('Bash', 'PowerShell', 'Monitor', 'REPL'):
        return 'execution-or-watch'
    if name in ('Agent', 'Task'):
        return 'delegation'
    if name == 'Skill':
        return 'skill-invocation'
    if name in ('ToolSearch', 'ListSkills', 'SearchSkills'):
        return 'extension-discovery'
    if name == 'SubagentHandback':
        return 'delivery'
    if isinstance(name, str) and name.startswith('mcp__') and '__' in name[5:]:
        return 'mcp-unknown-effect'
    if name in NATIVE_UNIVERSE:
        return 'other-native'
    return 'unknown'

SERVER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,99}\Z', re.ASCII)


def safe(value):
    return isinstance(value, str) and SAFE.fullmatch(value) is not None


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def validate_tree(obj):
    # Bound nesting independently of the JSON decoder; reject overflowed floats.
    stack = [(obj, 0)]
    while stack:
        value, depth = stack.pop()
        require(depth <= 64, 'excessive nesting')
        if isinstance(value, dict):
            stack.extend((v, depth + 1) for v in value.values())
        elif isinstance(value, list):
            stack.extend((v, depth + 1) for v in value)
        elif isinstance(value, float):
            require(math.isfinite(value), 'nonfinite value')


RECORDER_FLAGS = frozenset(('missing_actor_id', 'mixed_policy_final_message_refused',
    'delivery_unclassified', 'mixed_policy_handback_refused', 'mixed_policy_tool_payload_refused',
    'payload_oversize', 'mixed_policy_transcript_refused', 'transcript_unavailable', 'envelope_oversize'))


def session_events(session):
    validate_tree(session)
    events = observed(session)
    require(set(session) == {'schema_version', 'record_type', 'ground_truth', 'requires_human_review', 'graph', 'events'}
            and isinstance(session['graph'], dict), 'unsupported session envelope')
    for e in events.values():
        require(all(safe(e[k]) for k in ('event_id', 'project_id', 'session_id', 'event_type', 'outcome'))
                and all(e[k] is None or safe(e[k]) for k in ('actor_id', 'agent_type', 'tool_use_id', 'target_agent_id', 'prompt_id'))
                and all(k in e and (e[k] is None or safe(e[k])) for k in ('native_trace_id','native_span_id')),
                'unsafe identity')
        require(isinstance(e.get('source'), dict) and e['source'].get('harness') == 'claude-code'
                and e['source'].get('profile') == 'documented-hooks-v1'
                and isinstance(e.get('payload'), dict) and isinstance(e.get('flags'), list)
                and all(isinstance(f, str) and f in RECORDER_FLAGS for f in e['flags']) and len(set(e['flags'])) == len(e['flags'])
                and e.get('capture_level') in ('metadata', 'basic', 'full')
                and type(e.get('observed_at_ns')) is int and e['observed_at_ns'] >= 0,
                'invalid recorder envelope')
        require(e['attributes']['tool_name'] is None or safe(e['attributes']['tool_name']), 'unsafe tool name')
        hook = e['source'].get('hook')
        require(isinstance(hook, str) and hook in HOOK_TYPES, 'unsupported hook')
        kind = HOOK_TYPES[hook]
        if e['attributes']['tool_name'] in ('Agent', 'Task'):
            kind = {'PreToolUse': 'delegation.requested', 'PostToolUse': 'delegation.result',
                    'PostToolUseFailure': 'delegation.failed'}.get(hook, kind)
        elif e['attributes']['tool_name'] == 'SubagentHandback' and hook == 'PostToolUse':
            kind = 'handback.observed'
        require(e['event_type'] == kind or (kind == 'session.started' and e['event_type'] == 'session.resumed'),
                'invalid hook kind')
        if e['event_type'] in HOOKS:
            hook, outcome = HOOKS[e['event_type']]
            require(e['source'].get('hook') == hook and e['outcome'] == outcome
                    and e['target_agent_id'] is None, 'invalid tool outcome')
        require(not (e['actor_kind'] in ('root', 'unknown') and e['actor_id'] is not None), 'contradictory actor identity')
        require(e['event_type'] not in ('delegation.requested','delegation.failed') or e['outcome'] == ('observed' if e['event_type']=='delegation.requested' else 'observed_failure'), 'invalid delegation outcome')
        require(e['event_type'] != 'delegation.result' or e['outcome'] in ('completed','async_launched','unknown_result'), 'invalid delegation result')
    return events


def category(tool, server):
    prefix = 'mcp__' + server + '__'
    if not tool or not tool.startswith(prefix):
        return None
    name = tool[len(prefix):]
    return 'query' if name in QUERY else 'administrative' if name in ADMIN else 'unsupported'


def available(e, field):
    # Never measure payloads that were disallowed, incomplete or redacted.
    return (e['capture_level'] == 'full' and not e['flags'] and field in e['payload']
            and e['payload'][field] is not None)


def captured_arguments(e):
    # The recorder normalises absent/non-object tool input to {}; an empty
    # object therefore does not establish complete argument capture.
    value=e['payload'].get('tool_input')
    return value if available(e,'tool_input') and isinstance(value,dict) and value else None


def incompatible_pair(starts, ends, order):
    if len(starts)!=1 or len(ends)!=1:
        return False
    a,b=starts[0],ends[0]
    if order[a['event_id']]>=order[b['event_id']] or a['observed_at_ns']>b['observed_at_ns']:
        return True
    x,y=captured_arguments(a),captured_arguments(b)
    return x is not None and y is not None and canonical(x)!=canonical(y)


def response(e):
    if not available(e, 'tool_response'):
        return None, 'unknown'
    value = e['payload']['tool_response']
    size = len(canonical(value))
    if isinstance(value, dict):
        if value.get('isError') is True or value.get('error') is not None:
            return size, 'reported-error'
        # Only the explicit MCP result envelope; content is not a correctness oracle.
        if value.get('isError') is False and isinstance(value.get('content'), list) and all(
                isinstance(b, dict) and isinstance(b.get('type'), str) for b in value['content']):
            return size, 'reported-success'
    return size, 'unknown'


def rate(n, d, u):
    return {'numerator': n, 'denominator': d, 'unknown': u, 'fraction': n / d if d else None}


def inventory(session, server='codebase-memory-mcp'):
    require(isinstance(server, str) and SERVER.fullmatch(server) and '__' not in server, 'invalid server')
    events = session_events(session)
    idx = indexes(events)
    order = {eid:i for i,eid in enumerate(events)}
    by_key = idx[0]
    matching = [e for e in events.values() if category(e['attributes']['tool_name'], server) is not None]
    require(all(e['event_type'] in HOOKS for e in matching), 'unsupported matching event')
    # Group once; unknown actors have no correlation key, not a shared root.
    groups = defaultdict(list)
    for e in matching:
        key = op_key(e)
        groups[key if key is not None else ('unlinked', e['event_id'])].append(e)
    operations = []
    argument_groups = defaultdict(list)
    for key, matched in groups.items():
        peers = by_key.get(key, matched)
        starts = [e for e in matched if e['event_type'] == 'tool.requested']
        ends = [e for e in matched if e['event_type'] != 'tool.requested']
        names = {e['attributes']['tool_name'] for e in peers}
        actors = {observed_caller(e, idx) for e in peers}
        conflict = (len(names) != 1 or len(actors) != 1 or None in actors or key[0] == 'unlinked'
                    or len({e['prompt_id'] for e in peers if e['prompt_id'] is not None}) > 1
                    or len(starts) > 1 or len(ends) > 1 or len(peers) != len(matched) or incompatible_pair(starts,ends,order))
        state = 'ambiguous' if conflict else ('orphaned' if not starts else 'incomplete' if not ends else
                {'tool.completed': 'completed', 'tool.failed': 'failed', 'tool.denied': 'denied'}[ends[0]['event_type']])
        results = []
        for e in ends:
            size, semantic = response(e) if e['event_type'] == 'tool.completed' else (None, 'unknown')
            results.append({'event_id': e['event_id'], 'event_type': e['event_type'], 'captured_response_bytes': size,
                            'semantic_observation': semantic})
        ident = starts[0]['event_id'] if len(starts) == 1 else matched[0]['event_id']
        # Same arguments are only a lead; this schema has no verified snapshot binding.
        if len(starts) == 1 and not conflict and captured_arguments(starts[0]) is not None:
            argument_groups[(starts[0]['attributes']['tool_name'], digest(captured_arguments(starts[0])))].append(ident)
        operations.append({'operation_event_id': ident, 'event_ids': [e['event_id'] for e in peers],
                           'matching_event_ids': [e['event_id'] for e in matched],
                           'tool_names': sorted(n for n in names if n is not None),
                           'categories': sorted({category(e['attributes']['tool_name'], server) for e in matched}),
                           'actor_kind': matched[0]['actor_kind'], 'actor_id': matched[0]['actor_id'],
                           'observed_role': observed_caller(matched[0], idx), 'tool_use_id': matched[0]['tool_use_id'],
                           'prompt_ids': sorted({e['prompt_id'] for e in matched if e['prompt_id'] is not None}),
                           'state': state, 'request_event_ids': [e['event_id'] for e in starts], 'results': results,
                           'capture': [{'event_id': e['event_id'], 'level': e['capture_level'],
                                        'flags': e['flags']} for e in matched], 'observed_effects': 'unknown',
                           'worker_administrative_attempt': any(e['actor_kind']=='subagent' and e['event_type']=='tool.requested' and category(e['attributes']['tool_name'], server)=='administrative' for e in matched)})
    counts = Counter(e['event_type'] for e in matching)
    sizes = [r['captured_response_bytes'] for op in operations for r in op['results'] if r['event_type'] == 'tool.completed']
    return {'schema_version': 1, 'record_type': 'cbm_observed_inventory', 'session_sha256': digest(session),
            'cbm_server': server, 'source_scopes': sorted({(e['project_id'], e['session_id']) for e in events.values()}),
            'observed_counts': {k: counts[k] for k in HOOKS}, 'operation_states': dict(Counter(o['state'] for o in operations)),
            'administrative_request_count': sum(e['event_type'] == 'tool.requested' and category(e['attributes']['tool_name'], server) == 'administrative' for e in matching),
            'operations': operations, 'worker_administrative_attempts': sum(o['worker_administrative_attempt'] for o in operations),
            'captured_response_bytes': {'known_subtotal': sum(n for n in sizes if n is not None),
                'known_responses': sum(n is not None for n in sizes), 'unknown_responses': sum(n is None for n in sizes),
                'encoding': 'canonical JSON UTF-8; sorted keys; ASCII escapes; compact separators'},
            'same_captured_argument_leads': [v for v in argument_groups.values() if len(v) > 1],
            'duplicate_requests': 'unknown: verified candidate/snapshot and independent redundancy judgement absent',
            'coverage': 'observed_hooks_only', 'capture_completeness_established': False,
            'no_use_established': False, 'actual_usage': 'unknown', 'actual_cost': 'unknown', 'ground_truth': False}


def id_list(value):
    return isinstance(value, list) and all(safe(v) for v in value) and len(set(value)) == len(value)


def label(value, states, case_events):
    require(isinstance(value, dict) and set(value) == {'state', 'basis', 'event_ids', 'artifact_ref'}
            and isinstance(value['state'], str) and value['state'] in states and safe(value['basis'])
            and id_list(value['event_ids']) and set(value['event_ids']) <= case_events
            and (value['artifact_ref'] is None or safe(value['artifact_ref'])), 'invalid judgement binding')
    return bool(value['event_ids'] or value['artifact_ref'])


def other_operations(events, idx, server, policy_version='1.5.7'):
    """Correlate native/other MCP operations; do not interpret arbitrary payloads as effects."""
    require(policy_version in POLICY_VERSIONS, 'unsupported tool policy version')
    exclusions = (FORBIDDEN_V16 if policy_version == CURRENT_POLICY else
                  FORBIDDEN_V1574 if policy_version in ('1.5.7.4','1.5.7.5') else FORBIDDEN_V1572 if policy_version in ('1.5.7.2','1.5.7.3') else
                  FORBIDDEN if policy_version == '1.5.8-RC4' else
                  FORBIDDEN_V157 if policy_version == '1.5.7' else HISTORICAL_FORBIDDEN)
    spawn = SPAWN_V16 if policy_version == CURRENT_POLICY else SPAWN_V1575
    groups = defaultdict(list)
    for e in events.values():
        if (e['event_type'] in HOOKS or e['event_type'].startswith('delegation.') or e['event_type']=='handback.observed') and category(e['attributes']['tool_name'], server) is None:
            groups[op_key(e) or ('unlinked', e['event_id'])].append(e)
    operations = []
    order = {eid:i for i,eid in enumerate(events)}
    for key, group in groups.items():
        peers = idx[0].get(key, group)
        starts = [e for e in group if e['event_type'] in ('tool.requested', 'delegation.requested')]
        ends = [e for e in group if e['event_type'] not in ('tool.requested', 'delegation.requested')]
        names = {e['attributes']['tool_name'] for e in peers}
        roles = {observed_caller(e, idx) for e in peers}
        conflict = (key[0] == 'unlinked' or len(peers) != len(group) or len(names) != 1 or None in names
                    or len(roles) != 1 or None in roles or len(starts) > 1 or len(ends) > 1
                    or len({e['prompt_id'] for e in peers if e['prompt_id'] is not None}) > 1
                    or incompatible_pair(starts,ends,order))
        state = ('ambiguous' if conflict else 'orphaned' if not starts else 'incomplete' if not ends else
                 {'tool.completed': 'completed', 'tool.failed': 'failed', 'tool.denied': 'denied',
                  'delegation.result': 'completed' if ends[0]['outcome'] == 'completed' else 'unverified',
                  'delegation.failed': 'failed', 'handback.observed': 'completed' if ends[0]['outcome']=='observed_success' else 'unverified'}.get(ends[0]['event_type'], 'unverified'))
        role = next(iter(roles)) if len(roles) == 1 else None
        name = next(iter(names)) if len(names) == 1 else None
        # The planning roles do not exist under an earlier policy: an export that names one is not scored there.
        require(policy_version == CURRENT_POLICY or not roles & PLANNING_ROLES, 'planning roles do not exist under this tool policy version')
        # Only known unconditional role exclusions are mechanically forbidden.
        prohibited = any(e['attributes']['tool_name'] in exclusions.get(observed_caller(e, idx), set()) for e in starts)
        if name in ('Agent', 'Task') and role in spawn:
            prohibited |= any((e['attributes']['requested_agent_type'] or '').lower() not in spawn[role] for e in starts)
        if state=='completed' and name in ('Agent','Task'):
            delegation_state,_,_,_=execution(starts[0],idx)
            if delegation_state!='observed-match':
                state='unverified'
        if state == 'completed' and available(ends[0], 'tool_response'):
            value = ends[0]['payload']['tool_response']
            if isinstance(value, dict) and (value.get('isError') is True or value.get('error') is not None):
                state = 'reported-error'
        operations.append({'event_ids': [e['event_id'] for e in peers], 'tool_name': name, 'role': role,
                           'actor_id': group[0]['actor_id'], 'actor_kind': group[0]['actor_kind'],
                           'state': state, 'tool_class': tool_class(name), 'forbidden_request': prohibited, 'observed_effects': 'unknown',
                           'captured_result': bool(state == 'completed' and available(ends[0], 'tool_response')),
                           'semantic_success_established': False,
                           'request_event_ids': [e['event_id'] for e in starts],
                           'terminal_event_ids': [e['event_id'] for e in ends],
                           'captured_native_result': bool(state == 'completed' and name in NATIVE_READS and available(ends[0], 'tool_response'))})
    return operations


def duplicate_candidates(bindings, report, events, cases):
    """Evidence-labelled identity matches, never an authenticated snapshot or redundancy verdict."""
    require(isinstance(bindings, list), 'invalid query bindings')
    starts = {eid: op for op in report['operations'] for eid in op['request_event_ids']
              if op['state'] == 'completed' and op['categories'] == ['query']}
    case_by_event = {eid: c for c in cases for eid in c['event_ids']}
    case_event_sets = {c['case_id']:set(c['event_ids']) for c in cases}
    case_roots = {c['case_id']:set(c['source_binding']['root_refs']) if c['source_binding'] else set() for c in cases}
    groups = defaultdict(list); seen = set(); rows = []
    fields = {'request_event_id', 'case_id', 'root_ref', 'project_ref', 'candidate_ref', 'snapshot_ref',
              'server_cache_ref', 'semantics_ref', 'basis', 'artifact_ref', 'redundancy'}
    for b in bindings:
        require(isinstance(b, dict) and set(b) == fields and all(safe(v) for v in b.values())
                and b['redundancy'] in ('redundant', 'revalidation', 'retry', 'unknown'), 'invalid query binding')
        eid = b['request_event_id']; c = case_by_event.get(eid)
        require(eid not in seen and eid in starts and c is not None and c['case_id'] == b['case_id']
                and set(starts[eid]['event_ids']) <= case_event_sets[c['case_id']], 'unbound query identity')
        source = c.get('source_binding')
        require(source is not None and source['candidate_ref']==b['candidate_ref']
                and b['root_ref'] in case_roots[c['case_id']], 'query identity differs from case source')
        seen.add(eid); e = events[eid]
        usable = c['source_identity_bound'] and captured_arguments(e) is not None
        if usable:
            # All identity fields and complete captured args must match, including distinct server/cache.
            key = (e['attributes']['tool_name'], canonical(captured_arguments(e)),
                   e['project_id'], *(b[k] for k in ('root_ref', 'project_ref', 'candidate_ref', 'snapshot_ref', 'server_cache_ref', 'semantics_ref')))
            groups[key].append(eid)
        rows.append(dict(b, arguments_available=usable))
    matches = [v for v in groups.values() if len(v)>1]
    matched_ids = {eid for group in matches for eid in group}
    return {'bindings': rows, 'label_conditioned_candidate_groups': matches,
            'matched_group_redundancy_labels':dict(Counter(b['redundancy'] for b in rows if b['request_event_id'] in matched_ids)),
            'snapshot_verified_by_software': False, 'redundancy_verified_by_software': False,
            'unbound_request_count': sum(len(op['request_event_ids']) for op in report['operations'])-len(seen)}


def actor_identity(event):
    return (event['actor_kind'], event['actor_id'])


def source_binding(case, ids, events, idx):
    """Check observed identity; the candidate/root artefact is an external label."""
    value = case.get('source_binding')
    if value is None:
        return None, None, False
    fields = {'project_id','session_id','actor_kind','actor_id','prompt_ids','root_refs','candidate_ref','basis','artifact_ref'}
    require(isinstance(value, dict) and set(value)==fields
            and all(safe(value[k]) for k in ('project_id','session_id','candidate_ref','basis','artifact_ref'))
            and value['basis']==case['basis'] and value['actor_kind'] in ('root','subagent')
            and ((value['actor_kind']=='root' and value['actor_id'] is None) or
                 (value['actor_kind']=='subagent' and safe(value['actor_id'])))
            and id_list(value['prompt_ids']) and id_list(value['root_refs']) and bool(value['root_refs']),
            'invalid case source binding')
    primary = (value['actor_kind'], value['actor_id'])
    require(all((events[eid]['project_id'],events[eid]['session_id'])==(value['project_id'],value['session_id']) for eid in ids),
            'case source differs from observed session')
    observed_primary = [events[eid] for eid in ids if actor_identity(events[eid])==primary]
    require(not observed_primary or all(observed_caller(e,idx)==case['expected_role'] for e in observed_primary), 'case actor role mismatch')
    prompts = {e['prompt_id'] for e in observed_primary if e['prompt_id'] is not None}
    require(prompts==set(value['prompt_ids']), 'case prompt identity mismatch')
    # A missing actor or prompt cannot certify a positive assignment binding.
    tool_events = [e for e in observed_primary if e['event_type'] in HOOKS or e['event_type'].startswith('delegation.')]
    return value, primary, bool(observed_primary and prompts and all(e['prompt_id'] is not None for e in tool_events))


def connected_actors(ids, primary, events, idx):
    """Observed delegation connectivity only; never grants authority or authenticates approval."""
    if primary is None:
        return set()
    edges = defaultdict(set)
    for eid in ids:
        e = events[eid]
        if e['event_type'] != 'delegation.requested':
            continue
        state, _, evidence_ids, _ = execution(e, idx)
        if state != 'observed-match' or not set(evidence_ids) <= ids:
            continue
        end = next((events[x] for x in evidence_ids if events[x]['event_type']=='delegation.result'),None)
        if end is not None and end['target_agent_id']:
            a, b = actor_identity(e), ('subagent', end['target_agent_id'])
            edges[a].add(b); edges[b].add(a)
    seen={primary}; pending=[primary]
    while pending:
        for a in edges[pending.pop()]:
            if a not in seen:
                seen.add(a); pending.append(a)
    return seen


def score(session, labels, server='codebase-memory-mcp', policy_version='1.5.7'):
    report = inventory(session, server)
    validate_tree(labels)
    require(isinstance(labels, dict) and {'schema_version', 'session_sha256', 'cbm_server', 'independent_reference', 'reviewer', 'cases'} <= set(labels) <= {'schema_version', 'session_sha256', 'cbm_server', 'independent_reference', 'reviewer', 'cases', 'query_bindings'}
            and type(labels['schema_version']) is int and labels['schema_version'] == 1
            and labels['session_sha256'] == report['session_sha256'] and labels['cbm_server'] == server
            and labels['independent_reference'] is True and safe(labels['reviewer']) and isinstance(labels['cases'], list), 'invalid labels')
    events = {e['event_id']: e for e in session['events']}
    idx = indexes(events)
    other = other_operations(events, idx, server, policy_version)
    roles = ROLES if policy_version == CURRENT_POLICY else ROLES - PLANNING_ROLES   # the planning roles exist only from the current policy
    other_by_event = defaultdict(list)
    for i, op in enumerate(other):
        for eid in op['event_ids']:
            other_by_event[eid].append(i)
    order = {eid: i for i, eid in enumerate(events)}
    op_by_event = defaultdict(list)
    for i, op in enumerate(report['operations']):
        for eid in op['event_ids']:
            op_by_event[eid].append(i)
    response_sizes = {r['event_id']:r['captured_response_bytes'] for op in report['operations'] for r in op['results'] if r['event_type']=='tool.completed'}
    graph_sets = [set(o['event_ids']) for o in report['operations']]
    native_sets = [set(o['event_ids']) for o in other]
    used, keys, cases, accepted, acceptance_refs = set(), set(), set(), set(), set()
    results = []
    for c in labels['cases']:
        required = {'case_id', 'assignment_id', 'objective_id', 'variant', 'attempt_id', 'expected_role', 'eligibility',
                    'basis', 'event_ids', 'judgements', 'fallback_reason', 'acceptance'}
        require(isinstance(c, dict) and required <= set(c) <= required | {'source_binding','technical_lookup_authority'} and all(safe(c[k]) for k in ('case_id', 'assignment_id', 'objective_id', 'attempt_id', 'basis'))
                and c['variant'] in ('A', 'B', 'C') and isinstance(c['expected_role'], str) and c['expected_role'] in roles
                and c['eligibility'] in ('graph-suitable', 'native-preferred', 'mixed', 'unknown') and id_list(c['event_ids']), 'invalid case')
        unit = (c['assignment_id'], c['objective_id'], c['variant']); key = (*unit, c['attempt_id'])
        ids = set(c['event_ids'])
        require(c['case_id'] not in cases and key not in keys and ids <= events.keys() and not ids & used, 'duplicate case/attempt or event binding')
        used.update(ids); cases.add(c['case_id']); keys.add(key)
        require(isinstance(c['judgements'], dict) and set(c['judgements']) == set(JUDGEMENTS), 'invalid judgement set')
        supported = {j: label(v, STATES, ids) for j, v in c['judgements'].items()}
        label(c['fallback_reason'], FALLBACK, ids)
        acceptance_bound = label(c['acceptance'], ACCEPT, ids)
        graph_indices = sorted({i for eid in ids for i in op_by_event[eid]})
        native_indices = sorted({i for eid in ids for i in other_by_event[eid]})
        # An operation split between attempts cannot yield a complete observation.
        # Do not replicate an arbitrarily large conflicted group in every attempt.
        partial_graph = [i for i in graph_indices if not graph_sets[i] <= ids]
        partial_native = [i for i in native_indices if not native_sets[i] <= ids]
        ops = [report['operations'][i] for i in graph_indices if graph_sets[i] <= ids]
        native = [other[i] for i in native_indices if native_sets[i] <= ids]
        source, primary, identity_bound = source_binding(c, ids, events, idx)
        connected = connected_actors(ids, primary, events, idx)
        conflicts = bool(partial_graph or partial_native)
        conflicts |= any(o['state'] in ('ambiguous', 'incomplete', 'orphaned')
                         or 'administrative' in o['categories'] or 'unsupported' in o['categories'] or o['observed_role'] not in roles
                         or (primary is not None and (o['actor_kind'],o['actor_id']) not in connected)
                         or (primary is None and o['observed_role'] != c['expected_role']) for o in ops)
        conflicts |= any(o['state'] in ('ambiguous', 'incomplete', 'orphaned', 'unverified') or o['forbidden_request']
                         or o['role'] not in roles or (primary is not None and (o['actor_kind'],o['actor_id']) not in connected) for o in native)
        conflicts |= bool(c['variant'] == 'A' and graph_indices)
        # Task-Clerk technical exceptions require a separate authority reference;
        # generic task-extraction labels cannot establish that exception.
        technical_authority=c.get('technical_lookup_authority')
        require(technical_authority is None or (c['expected_role']=='task-clerk' and safe(technical_authority)), 'invalid technical lookup authority')
        task_clerk_blocked=bool(c['expected_role']=='task-clerk' and ops and not (technical_authority
            and c['judgements']['scope_authorised']['artifact_ref'] and c['judgements']['retrieval_appropriate']['artifact_ref']
            and technical_authority not in {v['artifact_ref'] for v in c['judgements'].values()}
            and c['eligibility'] in ('graph-suitable','mixed')))
        conflicts |= task_clerk_blocked
        bad = [o for o in ops if o['state'] in ('failed', 'denied') or any(r['semantic_observation']=='reported-error' for r in o['results'])]
        unknown = [o for o in ops if o['state']=='completed' and any(r['semantic_observation']=='unknown' for r in o['results'])]
        bad_native = [o for o in native if o['state'] in ('failed', 'denied', 'reported-error')]
        failed = bool(bad or bad_native)
        unresolved = bool(unknown)
        graph_ends = {r['event_id'] for o in ops if o['state']=='completed' and o['categories']==['query']
                      for r in o['results'] if r['semantic_observation']=='reported-success'}
        native_ends = {eid for o in native if o['captured_native_result'] and o['role']==c['expected_role']
                       and (primary is None or (o['actor_kind'],o['actor_id'])==primary)
                       for eid in o['terminal_event_ids']}
        good = bool(graph_ends)
        # A label citing a request alone is not a bound observation of retrieval or verification.
        # External references remain declarations, never mechanically verified content.
        j = c['judgements']
        supported['retrieval_appropriate'] &= bool(set(j['retrieval_appropriate']['event_ids']) & (graph_ends | native_ends)) if j['retrieval_appropriate']['state']=='pass' else True
        supported['current_source_verified'] &= bool(set(j['current_source_verified']['event_ids']) & native_ends) if j['current_source_verified']['state']=='pass' else True
        for name, value in j.items():
            if value['state']=='not-applicable':
                supported[name] &= bool(value['artifact_ref'] and value['basis'] != c['basis'])
        # Fidelity, effects, coverage and gate labels require an independently supplied
        # artefact or a bound observation beyond a bare request. Neither authenticates truth.
        terminal_ids = graph_ends | native_ends | {eid for o in native if o['state']=='completed' for eid in o['terminal_event_ids']}
        for name in ('material_fidelity', 'coverage_handled', 'mandatory_gates_preserved', 'effects_authorised', 'independence_preserved'):
            if j[name]['state']=='pass':
                supported[name] &= bool(j[name]['artifact_ref'] and (set(j[name]['event_ids']) & terminal_ids))
        uncertain_effects = [o for o in native if o['tool_class'] in ('unknown', 'mcp-unknown-effect', 'skill-invocation', 'execution-or-watch') and o['request_event_ids']]
        if uncertain_effects and j['effects_authorised']['state'] == 'pass':
            effect_ids = set(j['effects_authorised']['event_ids'])
            supported['effects_authorised'] &= all(o['terminal_event_ids'] and set(o['terminal_event_ids']) <= effect_ids for o in uncertain_effects)
        quality = identity_bound and all(supported[name] and v['state'] in ('pass', 'not-applicable') for name,v in j.items())
        if ops:
            quality &= all(j[name]['state']=='pass' for name in ('scope_authorised','material_fidelity','coverage_handled','current_source_verified','effects_authorised'))
        # Recovery must cite each failed/unknown terminal AND a subsequent, same-actor
        # successful observation. A previous success or unrelated operation is not recovery.
        recovery_ids = set(c['fallback_reason']['event_ids']); successful = graph_ends | native_ends
        failed_groups = [([r['event_id'] for r in o['results']], o['actor_kind'], o['actor_id'], True) for o in bad+unknown]
        failed_groups += [(o['terminal_event_ids'], o['actor_kind'], o['actor_id'], False) for o in bad_native]
        latest = {}
        for eid in recovery_ids & successful:
            e = events[eid]; actor = (e['actor_kind'], e['actor_id'])
            for key in (actor, (*actor, e['attributes']['tool_name'])):
                if key not in latest or order[eid] > order[latest[key]]:
                    latest[key] = eid
        def recovered(group, recovery_ids=recovery_ids, latest=latest):
            ends, kind, actor, graph = group
            if not ends or not set(ends) <= recovery_ids:
                return False
            key = (kind, actor) if graph else (kind, actor, events[ends[0]]['attributes']['tool_name'])
            eid = latest.get(key)
            return bool(eid is not None and order[eid] > max(order[x] for x in ends)
                        and events[eid]['observed_at_ns'] >= max(events[x]['observed_at_ns'] for x in ends))
        recovery = bool(failed_groups and c['fallback_reason']['state'] not in ('unknown','not-needed') and all(recovered(g) for g in failed_groups))
        blocked = conflicts or (failed and not recovery) or any(v['state']=='fail' for v in j.values())
        verdict = 'conflict-or-failure' if blocked else 'label-supported' if quality and ids and (not unresolved or recovery) else 'unverified'
        ref = c['acceptance']['artifact_ref']
        separate_acceptance = bool(ref and ref not in {v['artifact_ref'] for v in j.values()} and ref != c['fallback_reason']['artifact_ref'] and (source is None or ref != source['artifact_ref']))
        credited = c['acceptance']['state']=='accepted' and acceptance_bound and separate_acceptance and verdict=='label-supported'
        if c['acceptance']['state']=='accepted':
            require(unit not in accepted and (ref is None or ref not in acceptance_refs), 'duplicate acceptance credit')
            accepted.add(unit)
            if ref is not None:
                acceptance_refs.add(ref)
        results.append({'case_id': c['case_id'], 'assignment_id': c['assignment_id'], 'objective_id': c['objective_id'],
                        'variant': c['variant'], 'attempt_id': c['attempt_id'], 'eligibility': c['eligibility'],
                        'event_ids': c['event_ids'], 'operation_event_ids': [report['operations'][i]['operation_event_id'] for i in graph_indices],
                        'partial_graph_operation_indices': partial_graph, 'partial_other_operation_indices': partial_native,
                        'source_binding': source, 'source_identity_bound': identity_bound, 'source_contents_verified_by_software': False,
                        'technical_lookup_authority':technical_authority,'task_clerk_technical_authority_missing':task_clerk_blocked,
                        'judgements': c['judgements'], 'fallback_reason': c['fallback_reason'], 'acceptance': c['acceptance'],
                        'verdict': verdict, 'failure_observed': failed, 'unresolved_semantic_result': unresolved, 'recovery_label_bound': recovery,
                        'observed_cbm_success': good, 'observed_cbm_request': any(events[eid]['event_type']=='tool.requested' and category(events[eid]['attributes']['tool_name'],server) is not None for eid in ids),
                        'judgement_binding_present': supported, 'fallback_binding_present': bool(c['fallback_reason']['event_ids'] or c['fallback_reason']['artifact_ref']),
                        'other_operation_indices': native_indices,
                        'separate_acceptance_reference': separate_acceptance, 'external_claims_authenticated': False,
                        'captured_response_bytes': {'known_subtotal': sum(response_sizes[eid] for eid in ids if eid in response_sizes and response_sizes[eid] is not None),
                                                    'known_responses': sum(eid in response_sizes and response_sizes[eid] is not None for eid in ids),
                                                    'unknown_responses': sum(eid in response_sizes and response_sizes[eid] is None for eid in ids)},
                        'appropriate_observed_use': bool(good and verdict == 'label-supported' and c['judgements']['retrieval_appropriate']['state'] == 'pass'),
                        'labelled_acceptance_credit': credited})
    eligible = [c for c in results if c['eligibility'] == 'graph-suitable']
    # Without a complete capture guarantee, absent observed successes are unknown.
    n = sum(c['appropriate_observed_use'] for c in eligible)
    # Negative utilisation is only a bound adverse judgement with observed CBM use;
    # absent capture, unsupported results and missing scope never imply non-use.
    negatives = sum(c['observed_cbm_request'] and any(v['state']=='fail' and c['judgement_binding_present'][j] for j,v in c['judgements'].items()) for c in eligible)
    adjudications = {}
    for name in JUDGEMENTS:
        tally = Counter(c['judgements'][name]['state'] if c['judgement_binding_present'][name] else 'unknown' for c in results)
        adjudications[name] = {'labelled_states':dict(tally), **rate(tally['pass'], tally['pass']+tally['fail'], tally['unknown']), 'not_applicable':tally['not-applicable']}
    unnecessary = sum(c['observed_cbm_request'] and c['judgements']['retrieval_appropriate']['state']=='fail' and c['judgement_binding_present']['retrieval_appropriate'] for c in results)
    appropriate = sum(c['observed_cbm_request'] and c['judgements']['retrieval_appropriate']['state']=='pass' and c['judgement_binding_present']['retrieval_appropriate'] for c in results)
    report.update(tool_policy_version=policy_version, query_identity_evaluation=duplicate_candidates(labels.get('query_bindings', []), report, events, results),
                  other_operations=other, unlabelled_other_operation_indices=[i for i, e in enumerate(native_sets) if not e & used],
                  record_type='cbm_labelled_report', labels_sha256=digest(labels), cases=results,
                  unlabelled_event_ids=sorted(events.keys()-used), graph_suitable_attempts=len(eligible), eligibility_counts=dict(Counter(c['eligibility'] for c in results)),
                  appropriate_utilisation=rate(n, n+negatives, len(eligible)-n-negatives),
                  judgement_rates=adjudications, unnecessary_cbm_labelled=rate(unnecessary,unnecessary+appropriate,len(results)-unnecessary-appropriate),
                  fallback_label_counts=dict(Counter(c['fallback_reason']['state'] if c['fallback_binding_present'] else 'unknown' for c in results)),
                  labelled_unique_acceptances=sum(c['labelled_acceptance_credit'] for c in results),
                  independence_verified_by_software=False, artifact_contents_verified=False, task_acceptance_established=False)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('inventory', 'score'):
        p = sub.add_parser(command); p.add_argument('session'); p.add_argument('--cbm-server', default='codebase-memory-mcp')
        if command == 'score':
            p.add_argument('labels')
            p.add_argument('--policy-version', choices=POLICY_VERSIONS, default='1.5.7')
    args = parser.parse_args(argv)
    try:
        session = document(args.session, MAX_SESSION)
        result = inventory(session, args.cbm_server) if args.command == 'inventory' else score(session, document(args.labels, MAX_LABELS), args.cbm_server, args.policy_version)
        print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))
        return 0
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
        print('CBM evaluation refused: invalid or unsafe input', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
