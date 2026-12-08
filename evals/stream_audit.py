#!/usr/bin/env python3
"""Read one explicitly supplied private Claude Code stream; never import into recorder."""
import argparse
from collections import defaultdict
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import recorder as R

SAFE = re.compile(r'[A-Za-z0-9_.:-]{1,512}\Z', re.ASCII)
TOOL = re.compile(r'[A-Za-z0-9_-]{1,256}\Z', re.ASCII)
MISSING = re.compile(r'\A<tool_use_error>Error: No such tool available: ([A-Za-z0-9_-]{1,256})\.')


def safe(value):
    return isinstance(value, str) and bool(SAFE.fullmatch(value))


# Only fixed categories and verbatim known non-payload messages are emitted.
DENIAL_REASONS = {'asyncAgent', 'subcommandResults', 'other', 'rule', 'mode', 'classifier', 'hook', 'tool', 'sandbox'}
SAFE_REASONS = {"Permission prompts are not available in this context",
                "A for or select loop in this command can't be checked before it runs"}
RESULT_SUBTYPES = {'success', 'error_during_execution', 'error_max_turns', 'error_max_budget_usd', 'error_max_structured_output_retries'}
MAX_RECORDS = 100_000
MAX_OUTPUT = 64 * 1024 * 1024
MAX_PROJECTED_REFS = 250_000


def decode_stream_line(raw):
    """Use exact decimal input rather than silently rounding monetary values."""
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError('duplicate JSON key')
            obj[k] = v
        return obj
    def number(v):
        d = Decimal(v)
        if not d.is_finite() or len(d.as_tuple().digits) > 128 or abs(d.as_tuple().exponent) > 1024:
            raise ValueError('unsupported numeric range')
        return d
    def invalid(v):
        raise ValueError('invalid JSON constant')
    return json.loads(raw, object_pairs_hook=unique, parse_float=number, parse_constant=invalid)


EVENT_TYPES = {'tool.requested', 'tool.completed', 'tool.failed', 'tool.denied', 'delegation.requested', 'delegation.result', 'delegation.failed', 'handback.observed'}


def reason_fields(obj):
    kind = obj.get('decision_reason_type')
    reason = obj.get('decision_reason')
    return {'decision_reason_type': kind if isinstance(kind, str) and kind in DENIAL_REASONS else None,
            'decision_reason_type_status': 'known' if isinstance(kind, str) and kind in DENIAL_REASONS else 'missing' if kind is None else 'unrecognised',
            'decision_reason': reason if isinstance(reason, str) and reason in SAFE_REASONS else None,
            'decision_reason_status': 'known' if isinstance(reason, str) and reason in SAFE_REASONS else 'missing' if reason is None else 'redacted'}


def audit(raw):
    if len(raw) > 64 * 1024 * 1024:
        raise ValueError('stream exceeds input limit')
    sessions = set()
    requests = defaultdict(list)
    missing = []
    denials = []
    costs = set()
    cost_frames = []
    result_frames = []
    result_observations = defaultdict(list)
    hook_frames = []
    frame_types = defaultdict(int)
    delegation_returns = defaultdict(list)
    block_count = 0
    starts, failures = set(), set()
    seen = {}
    for number, line in enumerate(io.BytesIO(raw), 1):
        if not line.strip():
            continue
        if len(line) > 16 * 1024 * 1024:
            raise ValueError('oversize line')
        obj = decode_stream_line(line)
        if not isinstance(obj, dict) or not safe(obj.get('session_id')) or not safe(obj.get('uuid')):
            raise ValueError('invalid stream identity')
        sessions.add(obj['session_id'])
        if len(sessions) != 1:
            raise ValueError('mixed sessions')
        uid = obj['uuid']
        digest = hashlib.sha256(line).digest()
        if uid in seen:
            if seen[uid] != digest:
                raise ValueError('conflicting frame identity')
            continue
        if len(seen) >= MAX_RECORDS:
            raise ValueError('too many stream frames')
        seen[uid] = digest
        frame_type = obj.get('type')
        frame_types[frame_type if isinstance(frame_type, str) and frame_type in ('system','assistant','user','result','stream_event','tool_progress','tool_use_summary') else 'other'] += 1
        actor = obj.get('agent_id')
        if actor is not None and not safe(actor):
            raise ValueError('invalid actor identity')
        if obj.get('type') == 'system':
            if obj.get('subtype') in ('hook_started', 'hook_response') and obj.get('hook_event') == 'SessionStart':
                hid = obj.get('hook_id')
                if not safe(hid):
                    raise ValueError('invalid hook identity')
                if obj['subtype'] == 'hook_started':
                    starts.add(hid)
                    hook_frames.append({'hook_id': hid, 'frame_id': uid, 'line': number, 'phase': 'started'})
                elif isinstance(obj.get('stderr'), str) and obj['stderr'].startswith('TokenMiser recorder: capture unavailable ('):
                    failures.add(hid)
                    # Never echo arbitrary stderr or user-controlled exception text.
                    match = re.match(r'^TokenMiser recorder: capture unavailable \(([a-z_]+); counter=(recorded|unavailable)\)', obj['stderr'])
                    allowed = {'outside_configured_project','invalid_hook_object','missing_session_identity','lock_busy','project_invalid','project_failure','lock_invalid','lock_failure','configuration_invalid','configuration_failure','input_invalid','input_failure','journal_invalid','journal_failure','compatibility_projection_invalid','compatibility_projection_failure'}
                    hook_frames.append({'hook_id': hid, 'frame_id': uid, 'line': number, 'phase': 'recorder_error', 'category': match[1] if match and match[1] in allowed else 'legacy_or_unknown', 'counter': match[2] if match else 'unknown'})
            if obj.get('subtype') == 'permission_denied':
                tid, tool = obj.get('tool_use_id'), obj.get('tool_name')
                if not safe(tid) or not isinstance(tool, str) or not TOOL.fullmatch(tool):
                    raise ValueError('invalid denial identity')
                denials.append((actor, tid, tool, uid, number, reason_fields(obj)))
        if obj.get('type') in ('assistant', 'user'):
            msg = obj.get('message')
            if not isinstance(msg, dict):
                continue
            blocks = msg.get('content')
            if not isinstance(blocks, list):
                continue
            block_count += len(blocks)
            if block_count > MAX_RECORDS:
                raise ValueError('too many content blocks')
            # Structured return metadata is only attributable when there is one
            # tool_result block in the frame; never copy prompt/content/path.
            returns = [b for b in blocks if isinstance(b, dict) and b.get('type') == 'tool_result']
            meta = obj.get('tool_use_result')
            if obj['type'] == 'user' and len(returns) == 1 and isinstance(meta, dict) and meta.get('status') in ('async_launched','completed') and safe(meta.get('agentId')):
                tid = returns[0].get('tool_use_id')
                if not safe(tid):
                    raise ValueError('invalid delegation return identity')
                delegation_returns[(actor, tid)].append({'frame_id': uid, 'line': number, 'child_actor_id': meta['agentId'], 'host_status': meta['status'], 'host_is_async': meta.get('isAsync') if type(meta.get('isAsync')) is bool else None, 'is_error': returns[0].get('is_error') if type(returns[0].get('is_error')) is bool else None})
            for b in blocks:
                if not isinstance(b, dict):
                    continue
                if obj['type'] == 'assistant' and b.get('type') == 'tool_use':
                    tid, tool = b.get('id'), b.get('name')
                    if not safe(tid) or not isinstance(tool, str) or not TOOL.fullmatch(tool):
                        raise ValueError('invalid request identity')
                    record = {'tool_name': tool, 'frame_id': uid, 'line': number}
                    if tool in ('Agent','Task'):
                        inp = b.get('input') if isinstance(b.get('input'),dict) else {}
                        record['requested_background'] = inp.get('run_in_background') if type(inp.get('run_in_background')) is bool else None
                    requests[(actor, tid)].append(record)
                if obj['type'] == 'user' and b.get('type') == 'tool_result':
                    tid = b.get('tool_use_id')
                    if not safe(tid):
                        raise ValueError('invalid result identity')
                    error = b.get('is_error')
                    if error is not None and type(error) is not bool:
                        raise ValueError('invalid result error flag')
                    result_observations[(actor, tid)].append({'frame_id': uid, 'line': number, 'is_error': error})
                    if error is True and isinstance(b.get('content'), str):
                        match = MISSING.match(b['content'])
                        if match:
                            missing.append((actor, tid, match[1], uid, number, {}))
        if obj.get('type') == 'result':
            # A result subtype and error flag are independent of cost. Multiple
            # frames may belong to separate turns; never infer aggregate billing.
            val = obj.get('total_cost_usd')
            error = obj.get('is_error')
            if error is not None and type(error) is not bool:
                raise ValueError('invalid session result flag')
            subtype = obj.get('subtype')
            if not isinstance(subtype, str) or subtype not in RESULT_SUBTYPES:
                subtype = None
            result = {'frame_id': uid, 'line': number, 'subtype': subtype, 'is_error': error,
                      'host_outcome': 'error' if error is True or subtype and subtype != 'success' else 'reported_success' if error is False and subtype == 'success' else 'unknown', 'usd': None}
            if type(val) in (int, Decimal):
                d = Decimal(str(val))
                if d.is_finite() and d >= 0 and len(d.as_tuple().digits) <= 128 and abs(d.as_tuple().exponent) <= 1024:
                    costs.add(d)
                    result['usd'] = str(d)
                    cost_frames.append({'frame_id': uid, 'line': number, 'usd': str(d)})
                else:
                    raise ValueError('invalid cost')
            elif val is not None:
                raise ValueError('invalid cost type')
            else:
                costs.add(None)
            result_frames.append(result)
    if not sessions:
        raise ValueError('empty stream')
    delegations = []
    by_child = defaultdict(list)
    for (actor,tid), frames in requests.items():
        if not any(f['tool_name'] in ('Agent','Task') for f in frames):
            continue
        returned = delegation_returns.get((actor,tid),[])
        unique = len(frames)==len(returned)==len(result_observations.get((actor,tid),[]))==1
        compatible = unique and returned[0]['is_error'] is not True and returned[0]['line'] >= frames[0]['line'] and returned[0]['child_actor_id'] != actor
        item = {'actor_id':actor,'tool_use_id':tid,'request_frames':frames,'return_frames':returned,
                'binding':'unique stream coordinates' if compatible else 'conflicting return' if unique else 'incomplete or ambiguous'}
        delegations.append(item)
        if compatible:
            by_child[returned[0]['child_actor_id']].append({'tool_use_id':tid,'request_frame_id':frames[0]['frame_id'],'return_frame_id':returned[0]['frame_id'],'requested_background':frames[0]['requested_background'],'host_status':returned[0]['host_status'],'host_is_async':returned[0]['host_is_async']})
    projected_refs = 0
    def rows(records):
        nonlocal projected_refs
        groups = defaultdict(list)
        for actor, tid, tool, uid, number, details in records:
            groups[(actor, tid, tool)].append({'frame_id': uid, 'line': number, **details})
        result = []
        for (actor, tid, tool), refs in groups.items():
            matches = requests.get((actor, tid), [])
            associated = by_child.get(actor, []) if actor is not None else []
            projected_refs += len(matches) + len(result_observations.get((actor,tid),[])) + len(associated) + len(refs)
            if projected_refs > MAX_PROJECTED_REFS:
                raise ValueError('stream projection reference limit exceeded')
            names = {m['tool_name'] for m in matches}
            result.append({'actor_id': actor, 'tool_use_id': tid, 'tool_name': tool,
                           'request_binding': 'matching-name' if names == {tool} and len(matches) == 1 else 'conflicting' if matches else 'unmatched',
                           'request_frames': matches,
                           'result_frames': result_observations.get((actor, tid), []),
                           'observations': refs,
                           'candidate_delegation_frames': associated})
        return result
    cost = next(iter(costs)) if len(costs) == 1 else None
    return {'session_id': next(iter(sessions)), 'stream_sha256': hashlib.sha256(raw).hexdigest(),
            'session_start_hook_ids': sorted(starts), 'session_start_recorder_error_ids': sorted(failures),
            'observed_permission_denials': rows(denials), 'reported_unavailable_tools': rows(missing),
            'host_reported_cumulative_cost_usd': str(cost) if cost is not None else None,
            'cost_status': 'host-reported; not verified billing' if cost is not None else 'unknown or multiple reported cumulative values',
            'reported_tool_failures': [{'actor_id':a,'tool_use_id':t,'result_frames':[r for r in rs if r['is_error'] is True],
                                        'request_binding':'unique stream coordinates' if len(requests.get((a,t),[]))==1 else 'incomplete or ambiguous',
                                        'request_frames':requests.get((a,t),[])} for (a,t),rs in result_observations.items() if any(r['is_error'] is True for r in rs)],
            'observed_delegations': delegations,
            'host_cost_frames': cost_frames, 'host_result_frames': result_frames,
            'last_reported_result': result_frames[-1] if result_frames else None,
            'session_start_frames': hook_frames, 'frame_counts': dict(frame_types),
            'observed_tool_request_blocks': sum(map(len, requests.values())),
            'observed_tool_result_blocks': sum(map(len, result_observations.values())),
            'coverage': 'supplied stream only; missing events and nested operations may be unobservable',
            'actor_null': 'not established', 'ground_truth': False, 'recorder_mutated': False}


def compare_tree(report, raw):
    """Compare only the supplied graph projection; never infer missing events or alter it."""
    if len(raw) > 64 * 1024 * 1024:
        raise ValueError('tree exceeds input limit')
    tree = R.decode_json(raw)
    if not isinstance(tree, dict) or type(tree.get('schema_version')) is not int or tree['schema_version'] != 2 or not isinstance(tree.get('nodes'), list):
        raise ValueError('invalid tree')
    nodes = {}
    sessions = []
    operations = defaultdict(list)
    observations = {}
    for node in tree['nodes']:
        if not isinstance(node, dict) or not safe(node.get('id')) or node['id'] in nodes:
            raise ValueError('invalid tree node identity')
        nodes[node['id']] = node
        if node.get('kind') == 'session':
            sessions.append(node)
        if node.get('kind') == 'actor':
            actor, kind = node.get('actor_id'), node.get('actor_kind')
            if ('actor_id' not in node or kind not in ('root','subagent','unknown')
                    or (kind=='subagent' and not safe(actor))
                    or (kind!='subagent' and actor is not None)):
                raise ValueError('invalid tree actor identity')
        if node.get('kind') == 'observation':
            if not isinstance(node.get('event_type'),str):
                raise ValueError('invalid observation type')
            eid = node.get('event_id')
            if not safe(eid) or eid in observations:
                raise ValueError('invalid observation identity')
            observations[eid] = node
        if node.get('kind') == 'operation':
            actor, tid, tool = node.get('actor_id'), node.get('tool_use_id'), node.get('tool_name')
            if 'actor_id' not in node or (actor is not None and not safe(actor)) or not safe(tid) or not isinstance(tool, str) or not TOOL.fullmatch(tool):
                raise ValueError('invalid tree operation identity')
            operations[(actor, tid)].append(node)
    if len(sessions) != 1 or sessions[0].get('session_id') != report['session_id']:
        raise ValueError('tree session mismatch')
    session_node = sessions[0]['id']
    edges = tree.get('edges')
    if len(nodes) > MAX_RECORDS or not isinstance(edges, list) or len(edges) > 4*MAX_RECORDS:
        raise ValueError('tree edges required for evidence binding')
    links, incoming, outgoing = {}, defaultdict(list), defaultdict(list)
    edge_refs = 0
    for edge in edges:
        if not isinstance(edge, dict):
            raise ValueError('invalid tree edge')
        src, dst, kind = edge.get('from'), edge.get('to'), edge.get('kind')
        if not all(safe(x) for x in (src, dst, kind)) or src not in nodes or dst not in nodes:
            raise ValueError('invalid tree edge endpoints')
        key = (src, dst, kind)
        ids = edge.get('evidence')
        if key in links or not isinstance(ids, list) or not ids or not all(safe(e) and e in observations for e in ids) or len(set(ids)) != len(ids):
            raise ValueError('invalid tree edge evidence')
        edge_refs += len(ids)
        if edge_refs > 4*MAX_PROJECTED_REFS:
            raise ValueError('tree reference limit exceeded')
        # Only verified edges may support a coordinate comparison.
        links[key] = set(ids) if edge.get('confidence') == 'verified' else set()
        incoming[(dst, kind)].append(src)
        outgoing[(src, kind)].append(dst)

    def bound(candidate):
        op = candidate['id']
        ids = candidate.get('evidence')
        if not isinstance(ids, list) or not ids or not all(safe(e) and e in observations for e in ids) or len(set(ids)) != len(ids):
            raise ValueError('invalid tree evidence binding')
        es = set(ids)
        actors = incoming[(op, 'executes')]
        if len(actors) != 1:
            return None
        actor = actors[0]
        a = nodes[actor]
        if (a.get('kind') != 'actor' or a.get('actor_id') != candidate['actor_id']
                or a.get('actor_kind') not in ('root','subagent','unknown')
                or ('actor_kind' in candidate and candidate['actor_kind'] != a['actor_kind'])
                or links[(actor,op,'executes')] != es
                or not es <= links.get((session_node,actor,'contains'),set())):
            return None
        if set(outgoing[(op,'contains')]) != {observations[e]['id'] for e in es}:
            return None
        for e in es:
            o = observations[e]
            owners = [x for x in incoming[(o['id'],'contains')] if nodes[x].get('kind')=='operation']
            if (o.get('event_type') not in EVENT_TYPES or owners != [op]
                    or incoming[(o['id'],'observes')] != [actor]
                    or links.get((op,o['id'],'contains')) != {e}
                    or links.get((actor,o['id'],'observes')) != {e}):
                return None
        return a['actor_kind']

    # Cache validation once per operation: incident repeats must not amplify work.
    bindings = {n['id']: bound(n) for group in operations.values() for n in group}
    exact = defaultdict(list)
    for (actor,tid), group in operations.items():
        for n in group:
            exact[(actor,tid,n['tool_name'])].append(n)
    projected_refs = 0
    for group in ('observed_permission_denials', 'reported_unavailable_tools'):
        for item in report[group]:
            key = (item['actor_id'], item['tool_use_id'])
            candidates = operations.get(key, [])
            found = []
            for candidate in exact.get((*key,item['tool_name']),[]):
                kind = bindings[candidate['id']]
                projected_refs += len(candidate['evidence']) if kind else 1
                if projected_refs > MAX_PROJECTED_REFS:
                    raise ValueError('tree projection reference limit exceeded')
                found.append({'operation_node_id': candidate['id'], 'status': candidate.get('status') if candidate.get('status') in ('paired','partial','ambiguous') else 'unknown',
                              'evidence_binding': 'linked projection' if kind else 'unverified projection', 'tree_actor_kind': kind,
                              'terminal_outcome': candidate.get('terminal_outcome') if isinstance(candidate.get('terminal_outcome'),str) and candidate.get('terminal_outcome') in EVENT_TYPES else None,
                              'events': [{'event_id': e, 'event_type': observations[e]['event_type']} for e in candidate['evidence'] if observations[e].get('event_type') in EVENT_TYPES] if kind else []})
            item['tree_projection_matches'] = found
            if len(candidates) > 1:
                comparison = 'ambiguous matches'
            elif candidates and not found:
                comparison = 'conflicting tool name'
            elif not found:
                comparison = 'no matching operation in supplied tree'
            elif found[0]['evidence_binding'] != 'linked projection':
                comparison = 'unverified evidence binding'
            elif key[0] is None or found[0]['tree_actor_kind'] != 'subagent':
                comparison = 'candidate matches; exact actor kind not established'
            else:
                comparison = 'one matching operation'
            terminal_types = {e['event_type'] for m in found for e in m['events'] if e['event_type'] not in ('tool.requested','delegation.requested')}
            item['tree_terminal_types'] = sorted(terminal_types)
            item['tree_terminal_comparison'] = ('conflicting terminal observations' if terminal_types & {'tool.completed','delegation.result','handback.observed'} else 'failure or denial terminal observed' if terminal_types else 'no linked terminal observation')
            item['tree_comparison'] = comparison
    report['tree_sha256'] = hashlib.sha256(raw).hexdigest()
    report['tree_comparison_scope'] = 'derived tree only; not original hook payload or proof of complete capture'
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('stream', type=Path)
    p.add_argument('--tree', type=Path, help='Optional private schema-2 tree for exact-coordinate comparison')
    a = p.parse_args()
    try:
        R.physical(a.stream.absolute().parent)
        raw = R.read(a.stream.absolute(), 64 * 1024 * 1024, private=True)
        report = audit(raw)
        if a.tree:
            R.physical(a.tree.absolute().parent)
            report = compare_tree(report, R.read(a.tree.absolute(), 64 * 1024 * 1024, private=True))
        output = json.dumps(report, indent=2, allow_nan=False)
        if len(output) > MAX_OUTPUT:
            raise ValueError('report exceeds output limit')
        print(output)
        return 0
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError):
        print('Stream audit refused: invalid, unsafe or unsupported private input.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
