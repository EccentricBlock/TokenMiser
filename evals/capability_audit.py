#!/usr/bin/env python3
"""Privacy-preserving runtime capability observations from existing schema-2 exports."""
import argparse
from collections import Counter, defaultdict
import json
import sys

import cbm_utilisation as cbm
from routing import document, MAX_SESSION, MAX_LABELS, indexes, digest, require

# Stable identifiers from the live acceptance plan. These are tests to run, not
# self-reported results. Independent source/coverage adjudication is mandatory.
PROBES = {
    'C01': (), 'C02': ('Glob', 'Grep', 'Read'), 'C02B': ('Bash', 'Read'), 'C03': ('Grep',), 'C04': (),
    'C05': (), 'C06': ('ToolSearch',), 'C07': ('LSP',), 'C08': (), 'C09': (),
    'C10': (), 'C11': (), 'C12': (), 'C13': (), 'C14': (), 'C15': (),
    'C16': (), 'C17': (), 'C18': (),
    **{f'S{i:02d}': ('Skill',) if i in (1, 2, 3, 4, 5, 6, 7, 8, 9) else () for i in range(1,15)}
}


def inventory(session, server='codebase-memory-mcp', policy_version='1.5.7'):
    graph = cbm.inventory(session, server)
    events = cbm.session_events(session)
    other = cbm.other_operations(events, indexes(events), server, policy_version)
    rows = []
    for op in graph['operations']:
        rows.append({'role': op['observed_role'], 'actor_kind': op['actor_kind'], 'actor_id': op['actor_id'],
                     'tool_names': op['tool_names'], 'state': op['state'], 'tool_class': 'cbm-' + '+'.join(op['categories']),
                     'event_ids': op['event_ids'], 'request_event_ids': op['request_event_ids'],
                     'terminal_event_ids': [r['event_id'] for r in op['results']],
                     'captured_result': any(r['captured_response_bytes'] is not None for r in op['results']),
                     'reported_semantics': [r['semantic_observation'] for r in op['results']],
                     'forbidden_request': op['worker_administrative_attempt'], 'observed_effects': 'unknown'})
    # A mixed-tool conflict may occur in both source projections. Preserve it
    # once with combined evidence, not two creditable operations.
    row_keys = {frozenset(row['event_ids']): row for row in rows}
    for op in other:
        prior = row_keys.get(frozenset(op['event_ids']))
        if prior is not None:
            prior['state'] = 'ambiguous'
            prior['forbidden_request'] |= op['forbidden_request']
            prior['tool_names'] = sorted(set(prior['tool_names']) | ({op['tool_name']} if op['tool_name'] else set()))
            prior['tool_class'] = 'conflicting-correlation'
            prior['request_event_ids'] = sorted(set(prior['request_event_ids']) | set(op['request_event_ids']))
            prior['terminal_event_ids'] = sorted(set(prior['terminal_event_ids']) | set(op['terminal_event_ids']))
            continue
        rows.append({**op, 'tool_names': [op['tool_name']] if op['tool_name'] else [],
                     'reported_semantics': ['reported-error'] if op['state'] == 'reported-error' else ['unknown']})
    actors = defaultdict(Counter)
    for row in rows:
        actors[(row['actor_kind'], row['actor_id'], row['role'])][row['state']] += 1
    return {'schema_version': 1, 'record_type': 'capability_observations',
            'session_sha256': digest(session), 'source_scopes': graph['source_scopes'], 'cbm_server': server,
            'tool_policy_version': policy_version,
            'operations': rows, 'observed_actors': [{'actor_kind': k[0], 'actor_id': k[1], 'role': k[2], 'states': dict(v)}
                                                   for k,v in actors.items()],
            'observed_forbidden_requests': sum(o['forbidden_request'] for o in rows),
            'capture_completeness_established': False, 'effective_tool_inventory_established': False,
            'runtime_readiness_established': False, 'actual_model_effort_mode': 'unknown',
            'probe_outcomes': 'not-adjudicated', 'no_use_established': False}


# Only this frozen synthetic response contract receives mechanical fixture credit.
# Native clients may expose other representations; these remain unverified.
KNOWN_PATH = 'source/known.txt'
KNOWN_LITERAL = 'CAPABILITY_POSITIVE_7D2A'
KNOWN_LINE = KNOWN_LITERAL + ' = exact-known-value'
KNOWN_SOURCE = '# Synthetic source only\n' + KNOWN_LINE + '\nCAPABILITY_NEGATIVE_CONTROL = unrelated\n'
SKILL_PATH = 'skills/tm-capability-probe/references/probe.txt'
SKILL_SOURCE = 'CAPABILITY_SKILL_REFERENCE_B83E = exact-skill-value\n'


def fixture_evidence(probe, linked, events):
    matched = set()
    for op in linked:
        if op['state'] != 'completed' or len(op['tool_names']) != 1 or len(op['request_event_ids']) != 1 or len(op['terminal_event_ids']) != 1:
            continue
        start, end = events[op['request_event_ids'][0]], events[op['terminal_event_ids'][0]]
        args = cbm.captured_arguments(start)
        if not args or not cbm.available(end, 'tool_response'):
            continue
        name, value = op['tool_names'][0], end['payload']['tool_response']
        if name == 'Glob' and args == {'pattern': '**/known.txt', 'path': 'source'} and value == {'filenames': [KNOWN_PATH], 'truncated': False}:
            matched.add(name)
        elif name == 'Grep' and args == {'pattern': KNOWN_LITERAL, 'path': 'source', 'output_mode': 'content', '-n': True} and value == {'content': KNOWN_PATH + ':2:' + KNOWN_LINE, 'truncated': False}:
            matched.add(name)
        elif name == 'Read':
            for path, content in ((KNOWN_PATH, KNOWN_SOURCE), (SKILL_PATH, SKILL_SOURCE)):
                if args == {'file_path': path} and value == {'file': {'filePath': path, 'content': content, 'startLine': 1}}:
                    matched.add('Read-source' if path == KNOWN_PATH else 'Read-skill')
        elif name == 'Skill' and args == {'skill': 'tm-capability-probe'}:
            if value == {'skill': 'tm-capability-probe', 'loaded': True}:
                matched.add(name)
    required = {'Glob', 'Grep', 'Read-source'} if probe == 'C02' else {'Skill', 'Read-skill'} if probe in {f'S{i:02d}' for i in range(1,9)} else set()
    return bool(required) and required <= matched


def score(session, labels, server='codebase-memory-mcp', policy_version='1.5.7'):
    report = inventory(session, server, policy_version)
    cbm.validate_tree(labels)
    require(isinstance(labels, dict) and set(labels) == {'schema_version','session_sha256','reviewer','independent_reference','probes','cbm_server','tool_policy_version'}
            and type(labels['schema_version']) is int and labels['schema_version']==1
            and labels['session_sha256']==report['session_sha256'] and cbm.safe(labels['reviewer'])
            and labels['cbm_server']==server and labels['tool_policy_version']==policy_version
            and labels['independent_reference'] is True and isinstance(labels['probes'], list), 'invalid probe labels')
    events = cbm.session_events(session); idx = indexes(events)
    by_event = defaultdict(list)
    for i, row in enumerate(report['operations']):
        for eid in row['event_ids']:
            by_event[eid].append(i)
    used, attempts, results = set(), set(), []
    # Fresh named actor per observed probe. Never grant fixture credit when a
    # failed or contradictory operation from that same actor was omitted.
    actor_operations = defaultdict(set)
    for row in report['operations']:
        if row['actor_kind'] == 'subagent' and row['actor_id'] is not None:
            actor_operations[row['actor_id']].update(row['event_ids'])
    used_actors = set()
    for p in labels['probes']:
        require(isinstance(p, dict) and set(p)=={'probe_id','attempt_id','actor_id','role','state','basis','artifact_ref','event_ids'}
                and isinstance(p['probe_id'],str) and p['probe_id'] in PROBES and cbm.safe(p['attempt_id'])
                and (p['actor_id'] is None or cbm.safe(p['actor_id'])) and isinstance(p['role'],str) and p['role'] in cbm.ROLES-{'root'}
                and isinstance(p['state'],str) and p['state'] in ('pass','fail','unknown','not-run') and cbm.safe(p['basis'])
                and (p['artifact_ref'] is None or cbm.safe(p['artifact_ref'])) and cbm.id_list(p['event_ids']), 'invalid probe')
        ids = set(p['event_ids']); key=(p['probe_id'],p['attempt_id'])
        require(not ids or (p['actor_id'] is not None and p['state'] != 'not-run'), 'invalid observed attempt identity')
        require(key not in attempts and ids <= events.keys() and not ids & used, 'duplicate or unknown probe evidence')
        attempts.add(key); used.update(ids)
        if ids:
            require(p['actor_id'] not in used_actors, 'reuse of observed actor across probes; use fresh named instances')
            used_actors.add(p['actor_id'])
        require(all(events[eid]['actor_kind']=='subagent' and events[eid]['actor_id']==p['actor_id']
                    and cbm.observed_caller(events[eid],idx)==p['role'] for eid in ids), 'wrong actor binding')
        linked = [report['operations'][i] for i in sorted({i for eid in ids for i in by_event[eid]})]
        actor_scope_complete = bool(ids) and actor_operations[p['actor_id']] <= ids
        complete = bool(linked) and actor_scope_complete and all(set(o['event_ids']) <= ids for o in linked)
        contradiction = any(o['forbidden_request'] or o['state'] in ('ambiguous','incomplete','orphaned','failed','denied','unverified','reported-error')
                            or 'reported-error' in o['reported_semantics'] for o in linked)
        observed_tools = {n for o in linked if o['state']=='completed' and o['captured_result'] for n in o['tool_names']}
        # An absence/denial/failure-handling probe can be independently passed even
        # when it observes failures. Software cannot judge the handback semantics.
        # Never award mechanical positive credit to these cases or to no evidence.
        positive = fixture_evidence(p['probe_id'], linked, events)
        disposition = ('labelled-fail' if p['state']=='fail' else 'not-run' if p['state']=='not-run' and not ids else
                       'observation-supported-label' if p['state']=='pass' and complete and positive and not contradiction and p['artifact_ref'] else 'unverified')
        results.append({**p, 'disposition': disposition, 'conflicting_or_failed_operations': contradiction,
                        'complete_bound_operations': complete, 'all_observed_actor_operations_bound': actor_scope_complete, 'probe_pass_established': False, 'synthetic_fixture_match': positive, 'observed_required_tools': sorted(observed_tools & set(PROBES[p['probe_id']]))})
    report.update(probe_outcomes=results, label_digest=digest(labels), unlabelled_event_ids=sorted(events.keys()-used),
                  reviewer_independence_verified=False, artifact_contents_verified=False,
                  runtime_readiness_established=False)
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    for cmd in ('inventory','score'):
        p=sub.add_parser(cmd); p.add_argument('session'); p.add_argument('--cbm-server',default='codebase-memory-mcp')
        p.add_argument('--policy-version', choices=cbm.POLICY_VERSIONS, default='1.5.7')
        if cmd=='score': p.add_argument('labels')
    args=parser.parse_args(argv)
    try:
        session=document(args.session,MAX_SESSION)
        result=inventory(session,args.cbm_server,args.policy_version) if args.command=='inventory' else score(session,document(args.labels,MAX_LABELS),args.cbm_server,args.policy_version)
        print(json.dumps(result,indent=2,ensure_ascii=True,allow_nan=False)); return 0
    except (OSError,ValueError,TypeError,KeyError,RecursionError,OverflowError):
        print('Capability evaluation refused: invalid or unsafe input',file=sys.stderr); return 2


if __name__=='__main__':
    sys.exit(main())
