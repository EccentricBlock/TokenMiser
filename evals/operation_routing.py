#!/usr/bin/env python3
"""Audit observed tool operations against independently labelled routing duties.

No inference, tool invocation or capture changes. Uses existing schema-2 exports.
A route observation is not semantic correctness, authorisation or task acceptance.
"""
import argparse
from collections import Counter
import json
import re
import sys

import routing as R

# Keep this order: the import above puts scripts/ on sys.path for those below.
# isort: split

from observability import compatible_terminal

# IDs are returned verbatim only when safe to display. No payloads or label prose.
SAFE = re.compile(r'[A-Za-z0-9_.:@+*/-]{1,512}\Z', re.ASCII)
ROLES = frozenset(R.AGENTS)
TERMINALS = frozenset(('tool.completed', 'tool.failed', 'tool.denied', 'handback.observed'))
# Bounded reporting; do not silently omit evidence.
MAX_EVENTS = 100_000
MAX_OPERATION_PEERS = 64
MAX_CASES = 20_000
MAX_OUTPUT = 64 * 1024 * 1024

# Which specialist may have spawned a child of the given role. The main thread may spawn any role. Advanced
# tiers are reachable only from the main thread, or, for Diagnostics-Advanced, from an Engineer holding
# explicit authority; a producer reaches Reviewer, not Reviewer-Advanced.
_ENGINEERS = frozenset(('engineer', 'engineer-advanced'))
_DIAGNOSTICS = frozenset(('diagnostics', 'diagnostics-advanced'))
_REVIEWERS = frozenset(('reviewer', 'reviewer-advanced'))
# The planning roles: a planner reaches Investigator and Task-Clerk; a Coordinator, as a requester, reaches
# every worker (an advanced tier only on its brief's grant, which an observation cannot show). Nothing but the
# main thread starts a planner or a Coordinator.
_PLANNERS = frozenset(('create-plan', 'build-plan'))
_COORDINATOR = frozenset(('coordinator',))
ALLOWED_PARENTS = {
    'investigator': _ENGINEERS | _DIAGNOSTICS | _REVIEWERS | {'documentarian'} | _PLANNERS | _COORDINATOR,
    'engineer': _COORDINATOR, 'engineer-advanced': _COORDINATOR,
    'diagnostics': _ENGINEERS | _COORDINATOR, 'diagnostics-advanced': _ENGINEERS | _COORDINATOR,
    'reviewer': _ENGINEERS | {'documentarian'} | _COORDINATOR, 'reviewer-advanced': _COORDINATOR,
    'documentarian': _ENGINEERS | _COORDINATOR,
    'task-clerk': _ENGINEERS | _DIAGNOSTICS | _REVIEWERS | {'documentarian'} | _PLANNERS | _COORDINATOR,
}


def safe(value):
    return isinstance(value, str) and SAFE.fullmatch(value) is not None


def prepare(session):
    events = R.observed(session)
    R.require(len(events) <= MAX_EVENTS, 'too many events')
    for e in events.values():
        R.require(all(v is None or safe(v) for v in (e['event_id'], e['session_id'], e['project_id'],
                  e['actor_id'], e['agent_type'], e['tool_use_id'], e['prompt_id'], e['target_agent_id'],
                  e['attributes']['tool_name'], e['attributes']['requested_agent_type'], e['event_type'], e['outcome'])), 'unsafe observation identity')
        R.require(type(e.get('observed_at_ns')) is int and e['observed_at_ns'] >= 0,
                  'invalid observation timestamp')
    idx = R.indexes(events)
    R.require(all(len(p) <= MAX_OPERATION_PEERS for p in idx[0].values()), 'too many observations for operation')
    requests = {i: e for i, e in events.items() if e['event_type'] == 'tool.requested'}
    return events, idx, requests


def operation(request, idx):
    key = R.op_key(request)
    actor = R.observed_caller(request, idx)
    peers = idx[0].get(key, []) if key is not None else []
    starts = [e for e in peers if e['event_type'].endswith('.requested')]
    ends = [e for e in peers if e['event_type'] in TERMINALS or e['event_type'] in ('delegation.result', 'delegation.failed')]
    usable = (actor is not None and key is not None and request['outcome'] == 'observed'
              and request['target_agent_id'] is None and request['attributes']['tool_name'] not in (None, 'Agent', 'Task')
              and request['attributes']['requested_agent_type'] is None
              and not request['attributes']['resume_requested']
              and len(starts) == 1 and starts[0] is request)
    terminal = 'incomplete'
    if not usable or len(ends) > 1:
        terminal = 'ambiguous'
    elif ends:
        end = ends[0]
        if (end['event_type'] not in TERMINALS or R.observed_caller(end, idx) != actor or not compatible_terminal(request, end)
                or end['target_agent_id'] is not None or end['attributes']['requested_agent_type'] is not None
                or end['attributes']['resume_requested']):
            terminal = 'ambiguous'
        else:
            terminal = {'tool.completed': 'observed-completion', 'tool.failed': 'observed-failure',
                        'tool.denied': 'observed-denial', 'handback.observed': 'observed-handback'}[end['event_type']]
    return {'request_event_id': request['event_id'], 'actor_kind': request['actor_kind'],
            'actor_id': request['actor_id'], 'caller': actor, 'prompt_id': request['prompt_id'],
            'tool_name': request['attributes']['tool_name'], 'tool_use_id': request['tool_use_id'],
            'usable_request': usable, 'terminal': terminal,
            'terminal_event_ids': sorted(e['event_id'] for e in ends)}


def inventory(session):
    events, idx, requests = prepare(session)
    return report_base(session, events, idx, requests)


def report_base(session, events, idx, requests):
    operations = [operation(e, idx) for e in requests.values()]
    # A terminal without one identifiable request is still visible; never invent its request.
    orphans = []
    for e in events.values():
        if e['event_type'] in TERMINALS and e['attributes']['tool_name'] not in ('Agent', 'Task'):
            key = R.op_key(e)
            matches = [p for p in idx[0].get(key, []) if p['event_type'] == 'tool.requested'] if key is not None else []
            if len(matches) != 1:
                orphans.append(e['event_id'])
    return {'schema_version': 1, 'record_type': 'observed_operation_routing_report',
            'session_sha256': R.digest(session), 'operations': operations,
            'orphan_or_ambiguous_terminal_event_ids': sorted(orphans),
            **R.unmatched(events, idx),
            'coverage': 'observed_hooks_only', 'ground_truth': False,
            'capture_completeness_established': False, 'independence_verified_by_software': False,
            'task_acceptance_established': False, 'effect_authorisation_established': False}


def child_route(actor, required, events, idx, stops_by_actor):
    """Return child lifetime bounds for an admissible observed commissioning route.

    An observed custom parent identity is not authenticated commissioning authority.
    Independent labels still determine role and tier; no automatic tier equivalence.
    """
    keys = idx[2].get(actor, set())
    if len(keys) != 1 or None in keys:
        return None
    key = next(iter(keys))
    launches = [e for e in idx[0][key] if e['event_type'] == 'delegation.requested']
    if len(launches) != 1:
        return None
    launch = launches[0]
    state, actual, ids, _ = R.execution(launch, idx)
    starts = idx[1].get(actor, [])
    if state != 'observed-match' or actual != required or len(starts) != 1:
        return None
    start = starts[0]['observed_at_ns']
    if launch['observed_at_ns'] > start:
        return None
    terminals = [events[i] for i in ids if events[i]['event_type'] == 'delegation.result']
    if len(terminals) != 1 or not compatible_terminal(launch, terminals[0]):
        return None
    terminal = terminals[0]
    # A completed synchronous result ends the child's admissible interval.
    end = terminal['observed_at_ns'] if terminal['outcome'] == 'completed' else None
    if end is not None and end < start:
        return None
    parent = R.observed_caller(launch, idx)
    if parent is None:
        return None
    if parent in ROLES:
        if parent not in ALLOWED_PARENTS.get(required, frozenset()):
            return None
    stops = stops_by_actor.get(actor, [])
    if len(stops) > 1 or (stops and (stops[0]['observed_at_ns'] < start or R.observed_caller(stops[0], idx) != required)):
        return None
    if stops:
        end = min(end, stops[0]['observed_at_ns']) if end is not None else stops[0]['observed_at_ns']
    return start, end


def assess(session, labels):
    events, idx, requests = prepare(session)
    R.require(isinstance(labels, dict) and set(labels) == {'schema_version', 'session_sha256',
              'independent_reference', 'reviewer', 'cases'} and type(labels['schema_version']) is int
              and labels['schema_version'] == 1 and labels['session_sha256'] == R.digest(session)
              and labels['independent_reference'] is True and safe(labels['reviewer'])
              and isinstance(labels['cases'], list) and 0 < len(labels['cases']) <= MAX_CASES, 'invalid or mismatched operation labels')
    result = report_base(session, events, idx, requests)
    by_id = {o['request_event_id']: o for o in result['operations']}
    used, case_ids, cases = set(), set(), []
    child_cache = {}
    stops_by_actor = {}
    for e in events.values():
        if e['actor_kind'] == 'subagent' and e['event_type'] == 'child.stopped':
            stops_by_actor.setdefault(e['actor_id'], []).append(e)
    for c in labels['cases']:
        R.require(isinstance(c, dict) and set(c) == {'case_id', 'required_role', 'basis_ref', 'independent_gate', 'operations'}
                  and safe(c['case_id']) and c['case_id'] not in case_ids
                  and safe(c['basis_ref']) and isinstance(c['required_role'], str)
                  and c['required_role'] in ROLES | {'local', 'unknown'}
                  and type(c['independent_gate']) is bool
                  and (not c['independent_gate'] or c['required_role'] in {'diagnostics', 'diagnostics-advanced', 'reviewer', 'reviewer-advanced'})
                  and isinstance(c['operations'], list), 'invalid or repeated operation case')
        case_ids.add(c['case_id'])
        rows = []
        required = c['required_role']
        for binding in c['operations']:
            R.require(isinstance(binding, dict) and set(binding) == {'request_event_id', 'exception'}
                      and safe(binding['request_event_id']) and binding['request_event_id'] in requests
                      and binding['request_event_id'] not in used, 'invalid or repeated operation binding')
            ident = binding['request_event_id']; used.add(ident)
            e = requests[ident]; o = by_id[ident]; actor = o['caller']
            exception = binding['exception']
            if exception is not None:
                R.require(isinstance(exception, dict) and set(exception) == {'blocker_ref', 'authorisation_ref'}
                          and all(safe(v) for v in exception.values())
                          and exception['blocker_ref'] != exception['authorisation_ref']
                          and required in ROLES, 'invalid exception evidence references')
            if not o['usable_request'] or required == 'unknown':
                verdict = 'unverified'
            elif required == 'local':
                verdict = 'local-labelled'  # independently labelled, not software-certified authority
            elif actor == required:
                key = (e['actor_id'], required)
                if key not in child_cache:
                    child_cache[key] = child_route(e['actor_id'], required, events, idx, stops_by_actor)
                bounds = child_cache[key]
                valid = bounds is not None and bounds[0] <= e['observed_at_ns'] and (bounds[1] is None or e['observed_at_ns'] <= bounds[1])
                verdict = ('observed-specialist' if valid and o['terminal'] != 'ambiguous' else 'unverified')
            elif exception is not None and actor not in ROLES and not c['independent_gate']:
                # Neither reference is opened or authenticated; never give exception a clean pass.
                verdict = ('bypass-attempt' if o['terminal'] == 'observed-denial' else
                           'unverified' if o['terminal'] == 'ambiguous' else 'exception-claimed')
            else:
                verdict = 'bypass-attempt'
            rows.append({'request_event_id': ident, 'verdict': verdict,
                         'exception_reference_supplied': exception is not None, 'terminal': o['terminal']})
        states = {r['verdict'] for r in rows}
        # A later correct route never erases an earlier bypass. Empty cases remain unverified.
        if 'bypass-attempt' in states:
            verdict = 'fail'
        elif states == {'observed-specialist'}:
            verdict = 'observed-specialist-only'
        else:
            verdict = 'unverified'
        cases.append({'case_id': c['case_id'], 'required_role': required, 'independent_gate': c['independent_gate'], 'verdict': verdict, 'operations': rows})
    counts = Counter(r['verdict'] for c in cases for r in c['operations'])
    result.update(labels_sha256=R.digest(labels), cases=cases,
                  operation_counts={k: counts[k] for k in ('bypass-attempt', 'observed-specialist',
                                                            'exception-claimed', 'local-labelled', 'unverified')},
                  unlabelled_request_event_ids=sorted(set(requests) - used),
                  labelled_request_count=len(used),
                  request_routing_only=True,
                  terminal_counts=dict(Counter(o['terminal'] for o in result['operations'])))
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    inv = sub.add_parser('inventory'); inv.add_argument('session')
    score = sub.add_parser('score'); score.add_argument('session'); score.add_argument('labels')
    args = p.parse_args(argv)
    try:
        session = R.document(args.session, R.MAX_SESSION)
        output = inventory(session) if args.command == 'inventory' else assess(session, R.document(args.labels, R.MAX_LABELS))
        encoded = json.dumps(output, ensure_ascii=True, indent=2, allow_nan=False)
        R.require(len(encoded) <= MAX_OUTPUT, 'report exceeds bound')
        print(encoded)
        return 0
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
        print('Operation routing evaluation refused: invalid or unsafe input', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
