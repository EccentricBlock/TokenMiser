#!/usr/bin/env python3
"""Measure observed specialist routing against independently labelled assignments.

Consumes existing recorder schema-2 session exports; no capture or runtime policy changes.
Never infer the appropriate route from prompt wording or trust exported graph edges.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from recorder import AGENTS, decode_json, physical, read  # noqa: E402

MAX_SESSION = 64 * 1024 * 1024
MAX_LABELS = 4 * 1024 * 1024
MAX_ANCESTRY = 64


class RoutingInputError(ValueError):
    """Fixed, non-payload diagnostic for invalid evaluation input."""


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=True,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def text(value):
    return isinstance(value, str) and 0 < len(value) <= 512 and bool(value.strip())


def identity(value):
    return text(value) and not any(ord(c) < 32 or ord(c) == 127 for c in value)


def role(value):
    if not identity(value):
        return None
    return value.lower() if value.lower() in AGENTS else value


def require(condition, message):
    if not condition:
        raise RoutingInputError(message)


def observed(session):
    require(isinstance(session, dict) and type(session.get('schema_version')) is int
            and session['schema_version'] == 2 and session.get('record_type') == 'observed_session'
            and session.get('ground_truth') is False and session.get('requires_human_review') is True
            and isinstance(session.get('events'), list), 'invalid observed session')
    events = {}
    scopes = set()
    for e in session['events']:
        require(isinstance(e, dict) and type(e.get('schema_version')) is int and e['schema_version'] == 2
                and all(identity(e.get(k)) for k in ('event_id', 'project_id', 'session_id', 'event_type', 'outcome'))
                and e.get('actor_kind') in ('root', 'subagent', 'unknown')
                and all(k in e and (e[k] is None or identity(e[k])) for k in
                        ('actor_id', 'agent_type', 'tool_use_id', 'target_agent_id', 'prompt_id'))
                and isinstance(e.get('attributes'), dict), 'invalid event identity')
        a = e['attributes']
        require(all(k in a and (a[k] is None or identity(a[k])) for k in ('tool_name', 'requested_agent_type'))
                and type(a.get('resume_requested')) is bool, 'invalid event attributes')
        if e['event_type'].startswith('delegation.'):
            require(a['tool_name'] in ('Agent', 'Task') and e['event_type'] in
                    ('delegation.requested', 'delegation.result', 'delegation.failed'), 'invalid delegation event')
        require(e['event_id'] not in events, 'duplicate event identity')
        events[e['event_id']] = e
        scopes.add((e['project_id'], e['session_id']))
    require(len(scopes) <= 1, 'mixed project/session export')
    return events


def caller(e):
    if e['actor_kind'] == 'root' and e['actor_id'] is None and e['agent_type'] is None:
        return 'root'
    if e['actor_kind'] == 'subagent' and e['actor_id']:
        return role(e['agent_type']) if e['agent_type'] != 'root' else None
    return None


def op_key(e):
    if not e['tool_use_id'] or (e['actor_kind'] != 'root' and not e['actor_id']):
        return None
    return (e['project_id'], e['session_id'], e['actor_kind'], e['actor_id'], e['tool_use_id'])


def indexes(events):
    operations, starts, returned, names = defaultdict(list), defaultdict(list), defaultdict(set), defaultdict(set)
    for e in events.values():
        key = op_key(e)
        if key:
            operations[key].append(e)
        if e['actor_kind'] == 'subagent' and e['actor_id']:
            if role(e['agent_type']):
                names[e['actor_id']].add(role(e['agent_type']))
            if e['event_type'] == 'child.started':
                starts[e['actor_id']].append(e)
        if e['event_type'] == 'delegation.result' and e['target_agent_id']:
            returned[e['target_agent_id']].add(key)
    request_counts = {key: sum(e['event_type'] == 'delegation.requested' for e in peers)
                      for key, peers in operations.items()}
    return operations, starts, returned, names, request_counts


def observed_caller(e, idx):
    """Do not grant parent status or a named role on contradictory identity evidence."""
    name = caller(e)
    if e['actor_kind'] == 'subagent' and len(idx[3][e['actor_id']]) > 1:
        return None
    return name


def request_observation(request, idx):
    """Whether the observed request is usable for request-level adjudication."""
    key = op_key(request)
    if request['outcome'] != 'observed' or request['target_agent_id'] is not None:
        return False, 'invalid request outcome or returned identity'
    if key is None or observed_caller(request, idx) is None:
        return False, 'missing or contradictory request identity'
    if idx[4].get(key, 0) != 1:
        return False, 'ambiguous repeated request identity'
    return True, 'observed request identity; not authenticated authority'


def unmatched(events, idx):
    """Expose partial hook observations that cannot be assigned to a unique request.

    Do not invent requested targets, count these as requests or interpret them as
    proof of execution. A denied hook can lack a requested target by design.
    """
    _, _, returned, _, request_counts = idx
    outcomes, children = [], []
    for e in events.values():
        kind = e['event_type']
        if kind in ('delegation.result', 'delegation.failed', 'tool.denied') and e['attributes']['tool_name'] in ('Agent', 'Task'):
            key = op_key(e)
            if request_counts.get(key, 0) != 1:
                outcomes.append({'event_id': e['event_id'], 'event_type': kind, 'outcome': e['outcome'],
                                 'caller': observed_caller(e, idx), 'tool_use_id': e['tool_use_id'],
                                 'requested_target': role(e['attributes']['requested_agent_type']),
                                 'returned_child_id': e['target_agent_id']})
        if kind in ('child.started', 'child.stopped'):
            keys = returned.get(e['actor_id'], set())
            if (not e['actor_id'] or len(keys) != 1 or None in keys
                    or request_counts.get(next(iter(keys)), 0) != 1):
                children.append({'event_id': e['event_id'], 'event_type': kind,
                                 'actor_id': e['actor_id'], 'agent_type': role(e['agent_type'])})
    return {'unmatched_delegation_outcomes': outcomes, 'unmatched_child_events': children}


def execution(request, idx):
    """Conservative correlation, distinct from requested routing and task success."""
    operations, starts, returned, names, _ = idx
    key = op_key(request)
    usable, reason = request_observation(request, idx)
    if not usable or role(request['attributes']['requested_agent_type']) is None:
        return 'unverified', None, [request['event_id']], reason if not usable else 'missing requested target identity'
    peers = operations[key]
    ids = sorted(e['event_id'] for e in peers)
    relevant = [e for e in peers if e['event_type'].startswith('delegation.') or e['event_type'] == 'tool.denied']
    if (len([e for e in relevant if e['event_type'] == 'delegation.requested']) != 1
            or any(e['attributes']['tool_name'] != request['attributes']['tool_name'] for e in peers)
            or len({e['prompt_id'] for e in peers if e['prompt_id']}) > 1
            or any(observed_caller(e, idx) != observed_caller(request, idx) for e in peers)
            or any(e['attributes']['resume_requested'] for e in relevant)
            or len({role(e['attributes']['requested_agent_type']) for e in relevant
                    if e['attributes']['requested_agent_type'] is not None}) > 1):
        return 'unverified', None, ids, 'ambiguous or resumed operation'
    ends = [e for e in relevant if e['event_type'] != 'delegation.requested']
    if len(ends) != 1:
        return 'unverified', None, ids, 'missing or conflicting terminal observation'
    end = ends[0]
    if end['event_type'] != 'delegation.result':
        if end['outcome'] != 'observed_failure':
            return 'unverified', None, ids, 'invalid failure or denial outcome'
        return 'not-confirmed', None, ids, 'failed or denied request; child execution not established'
    target = end['target_agent_id']
    if end['outcome'] not in ('completed', 'async_launched') or not target or returned[target] != {key}:
        return 'unverified', None, ids, 'missing or ambiguous returned child identity'
    # A unique returned ID is not sufficient if observed ancestry is cyclic or ambiguous.
    seen = {target}
    parent = key[3] if key[2] == 'subagent' else None
    while parent is not None:
        if (parent in seen or len(seen) >= MAX_ANCESTRY or len(returned[parent]) > 1
                or None in returned[parent] or len(names[parent]) > 1):
            return 'unverified', None, ids, 'cyclic, excessive or ambiguous observed ancestry'
        seen.add(parent)
        if not returned[parent]:
            break
        parent_key = next(iter(returned[parent]))
        parent = parent_key[3] if parent_key[2] == 'subagent' else None
    child = starts[target]
    ids = sorted(set(ids + [e['event_id'] for e in child]))
    if (len(child) != 1 or not role(child[0]['agent_type']) or child[0]['outcome'] != 'observed'
            or len(names[target]) != 1 or target == request['actor_id']):
        return 'unverified', None, ids, 'missing or ambiguous child-start identity'
    actual = role(child[0]['agent_type'])
    if actual != role(request['attributes']['requested_agent_type']):
        return 'conflict', actual, ids, 'returned child start differs from requested agent'
    return 'observed-match', actual, ids, 'unique returned ID and matching child start; not task acceptance'


def assess(session, labels):
    events = observed(session)
    require(isinstance(labels, dict) and type(labels.get('schema_version')) is int
            and labels['schema_version'] == 1 and labels.get('session_sha256') == digest(session)
            and labels.get('independent_reference') is True and text(labels.get('reviewer'))
            and isinstance(labels.get('cases'), list) and labels['cases'], 'invalid or mismatched routing labels')
    requests = {k: e for k, e in events.items() if e['event_type'] == 'delegation.requested'}
    idx = indexes(events)
    cases, used, results = set(), set(), []
    for c in labels['cases']:
        require(isinstance(c, dict) and set(c) == {'case_id', 'expected_caller', 'allowed_targets', 'request_event_ids', 'basis'}
                and identity(c['case_id']) and identity(c['expected_caller']) and text(c['basis'])
                and isinstance(c['allowed_targets'], list) and all(identity(t) for t in c['allowed_targets'])
                and isinstance(c['request_event_ids'], list) and all(identity(i) for i in c['request_event_ids']), 'invalid routing case')
        targets = [role(t) for t in c['allowed_targets']]
        require(c['case_id'] not in cases and len(set(targets)) == len(targets), 'duplicate case or target')
        cases.add(c['case_id'])
        attempts = []
        for ident in c['request_event_ids']:
            require(ident in requests and ident not in used, 'unknown or repeated request event binding')
            used.add(ident)
            e = requests[ident]
            actor = observed_caller(e, idx)
            target = role(e['attributes']['requested_agent_type'])
            usable, request_reason = request_observation(e, idx)
            # Preserve a directly observed wrong target even when caller identity is missing.
            # Invalid outcome/duplicated operation cannot establish a clean request pass.
            if e['outcome'] != 'observed' or e['target_agent_id'] is not None:
                judgement = 'unverified'
            elif not targets or (actor is not None and actor != role(c['expected_caller'])) or (target is not None and target not in targets):
                judgement = 'fail'
            elif not usable or target is None:
                judgement = 'unverified'
            else:
                judgement = 'pass'
            state, actual, evidence, reason = execution(e, idx)
            attempts.append({'request_event_id': ident, 'observed_caller': actor, 'requested_target': target,
                             'requested_route': judgement, 'request_observation_reason': request_reason,
                             'execution_observation': state, 'observed_child': actual,
                             'evidence_event_ids': evidence, 'reason': reason})
        # No observed request never proves that no call was made (capture may be incomplete).
        if any(a['requested_route'] == 'fail' or a['execution_observation'] == 'conflict' for a in attempts):
            verdict = 'fail'
        elif attempts and all(a['requested_route'] == 'pass' and a['execution_observation'] == 'observed-match' for a in attempts):
            verdict = 'observed-pass'
        else:
            verdict = 'unverified'
        results.append({'case_id': c['case_id'], 'expected_caller': role(c['expected_caller']),
                        'allowed_targets': targets, 'verdict': verdict, 'attempts': attempts})
    counts = Counter(a['requested_route'] for c in results for a in c['attempts'])
    execution_counts = Counter(a['execution_observation'] for c in results for a in c['attempts'])
    case_counts = Counter(c['verdict'] for c in results)
    unlabelled = sorted(set(requests) - used)
    judged = counts['pass'] + counts['fail']
    return {'schema_version': 1, 'record_type': 'observed_routing_report', 'session_sha256': digest(session),
            'labels_sha256': digest(labels), 'observed_requests': len(requests), 'labelled_requests': len(used),
            'unlabelled_request_event_ids': unlabelled, 'request_counts': {k: counts[k] for k in ('pass', 'fail', 'unverified')},
            'request_adherence': {'numerator': counts['pass'], 'denominator': judged,
                                  'fraction': counts['pass'] / judged if judged else None},
            'execution_counts': {k: execution_counts[k] for k in ('observed-match', 'conflict', 'not-confirmed', 'unverified')},
            'confirmed_route_count': sum(a['requested_route'] == 'pass' and a['execution_observation'] == 'observed-match'
                                         for c in results for a in c['attempts']),
            'case_counts': {k: case_counts[k] for k in ('observed-pass', 'fail', 'unverified')}, 'cases': results,
            **unmatched(events, idx),
            'coverage': 'observed_hooks_only', 'ground_truth': False, 'independence_verified_by_software': False,
            'task_acceptance_established': False, 'capture_completeness_established': False}


def document(path, limit):
    path = Path(path).absolute()
    physical(path.parent, private=True)
    return decode_json(read(path, limit, private=True))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    inv = sub.add_parser('inventory'); inv.add_argument('session')
    score = sub.add_parser('score'); score.add_argument('session'); score.add_argument('labels')
    args = p.parse_args(argv)
    try:
        session = document(args.session, MAX_SESSION)
        events = observed(session)
        if args.command == 'inventory':
            idx = indexes(events)
            output = {'session_sha256': digest(session), 'coverage': 'observed_hooks_only',
                      'requests': [{'request_event_id': e['event_id'], 'prompt_id': e['prompt_id'],
                                    'caller': observed_caller(e, idx), 'requested_target': role(e['attributes']['requested_agent_type']),
                                    'request_observation_reason': request_observation(e, idx)[1]}
                                   for e in events.values() if e['event_type'] == 'delegation.requested'],
                      **unmatched(events, idx)}
        else:
            output = assess(session, document(args.labels, MAX_LABELS))
        print(json.dumps(output, ensure_ascii=True, indent=2, allow_nan=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError) as exc:
        # Avoid reflecting potentially sensitive payloads from parser errors.
        print('Routing evaluation refused: ' + (str(exc) if isinstance(exc, RoutingInputError)
                                                 else type(exc).__name__), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
