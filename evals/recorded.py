#!/usr/bin/env python3
"""Offline review bridge for captured observations; not a live model runner."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

# Reuse the bounded local reader and strict JSON parser, without importing a candidate.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from recorder import decode_json, read, physical, AGENTS  # noqa: E402

MAX_CORPUS = 64 * 1024 * 1024
MAX_REVIEW = 4 * 1024 * 1024
HEX = re.compile(r'^[0-9a-f]{64}$')
ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$')


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def valid_id(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def corpus(path):
    path = Path(path).absolute()
    physical(path.parent)
    rows = {}
    for line in read(path, MAX_CORPUS).splitlines():
        if not line.strip():
            continue
        row = decode_json(line)
        if (not isinstance(row, dict) or row.get('schema_version') != 1 or
                row.get('record_type') != 'observed_invocation' or row.get('ground_truth') is not False or
                row.get('requires_human_review') is not True or row.get('agent') not in AGENTS or
                not isinstance(row.get('invocation_id'), str) or not HEX.fullmatch(row['invocation_id']) or
                any(row.get(k) is not None and not isinstance(row[k], str) for k in ('request', 'response', 'executed_request'))):
            raise ValueError('invalid observed invocation schema')
        ident = row['invocation_id']
        if ident in rows:
            raise ValueError('duplicate invocation ID')
        rows[ident] = row
    if not rows:
        raise ValueError('empty corpus')
    return rows


def eligibility(row):
    reasons = []
    if not row.get('request') or not row.get('response'):
        reasons.append('missing_request_or_response')
    if row.get('capture_conflict') or row.get('lifecycle_correlation') == 'ambiguous':
        reasons.append('ambiguous_or_conflicting_capture')
    if row.get('status') not in ('completed', 'async_launched', 'background_stopped'):
        reasons.append('unconfirmed_execution')
    if row.get('response_source') not in ('observed_dedicated_handback', 'parent_tool_text_unclassified'):
        reasons.append('unclassified_response_source')
    # Even eligible observations need independent review, not automatic promotion to gold.
    return reasons


def inventory(rows):
    return [{'invocation_id': ident, 'agent': row['agent'], 'observation_sha256': digest(row),
             'reviewable': not eligibility(row), 'blocking_reasons': eligibility(row),
             'request_source': row.get('request_source', 'legacy_unknown'),
             'response_source': row.get('response_source'), 'ground_truth': False}
            for ident, row in sorted(rows.items())]


def score(row, case, review):
    """Aggregate explicitly supplied independent criterion judgements, never infer semantic correctness."""
    if eligibility(row):
        raise ValueError('observation is not reviewable: ' + ', '.join(eligibility(row)))
    if (not isinstance(case, dict) or case.get('schema_version') != 1 or
            not valid_id(case.get('id')) or type(case.get('revision')) is not int or case['revision'] < 1 or
            case.get('agent') != row['agent'] or not isinstance(case.get('objective'), str) or not case['objective'].strip() or
            not isinstance(case.get('criteria'), list) or not 1 <= len(case['criteria']) <= 1000):
        raise ValueError('invalid case contract')
    criteria = {}
    for c in case['criteria']:
        if (not isinstance(c, dict) or set(c) != {'id', 'description', 'critical', 'weight'} or
                not valid_id(c['id']) or c['id'] in criteria or not isinstance(c['description'], str) or not c['description'].strip() or
                type(c['critical']) is not bool or type(c['weight']) is not int or not 1 <= c['weight'] <= 100):
            raise ValueError('invalid or duplicate criterion')
        criteria[c['id']] = c
    if not isinstance(review, dict) or review.get('schema_version') != 1 or review.get('observation_sha256') != digest(row) or review.get('case_sha256') != digest(case):
        raise ValueError('review must bind exact observation and case hashes')
    if (review.get('reviewer_kind') not in ('human', 'independent_agent') or not isinstance(review.get('reviewer'), str) or not review['reviewer'].strip() or
            review.get('independent_reference') is not True or not isinstance(review.get('judgements'), list)):
        raise ValueError('independent review provenance required')
    judgements = {}
    for j in review['judgements']:
        if (not isinstance(j, dict) or set(j) != {'id', 'status', 'evidence'} or not isinstance(j['id'], str) or
                j['id'] not in criteria or j['id'] in judgements or j['status'] not in ('pass', 'fail', 'unknown') or
                not isinstance(j['evidence'], str) or not j['evidence'].strip()):
            raise ValueError('invalid or duplicate criterion judgement')
        judgements[j['id']] = j
    if set(judgements) != set(criteria):
        raise ValueError('every criterion must be assessed; use unknown for missing evidence')
    total = sum(c['weight'] for c in criteria.values())
    passed = sum(c['weight'] for ident,c in criteria.items() if judgements[ident]['status'] == 'pass')
    unknown = sum(c['weight'] for ident,c in criteria.items() if judgements[ident]['status'] == 'unknown')
    critical = [ident for ident,c in criteria.items() if c['critical'] and judgements[ident]['status'] != 'pass']
    # No automatic success from incomplete grading. A failed criterion is a failed case.
    statuses = {j['status'] for j in judgements.values()}
    verdict = 'fail' if 'fail' in statuses else ('unverified' if 'unknown' in statuses else 'pass')
    return {'schema_version': 1, 'record_type': 'recorded_review_result', 'invocation_id': row['invocation_id'],
            'agent': row['agent'], 'case_id': case['id'], 'case_revision': case['revision'],
            'observation_sha256': digest(row), 'case_sha256': digest(case), 'review_sha256': digest(review),
            'reviewer_kind': review['reviewer_kind'], 'reviewer': review['reviewer'],
            'verdict': verdict, 'critical_not_passed': critical, 'passed_weight': passed, 'total_weight': total,
            'unknown_weight': unknown, 'judgements': list(judgements.values()),
            'semantic_assessment_source': 'supplied_independent_review', 'live_execution_performed': False,
            'independence_verified_by_software': False, 'ground_truth': False}


def document(path):
    path = Path(path).absolute()
    physical(path.parent)
    return decode_json(read(path, MAX_REVIEW))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    inv = sub.add_parser('inventory'); inv.add_argument('corpus')
    ch = sub.add_parser('case-hash'); ch.add_argument('case')
    sc = sub.add_parser('score'); sc.add_argument('corpus'); sc.add_argument('invocation_id'); sc.add_argument('case'); sc.add_argument('review')
    args = p.parse_args(argv)
    try:
        if args.command == 'case-hash':
            result = {'case_sha256': digest(document(args.case))}
        else:
            rows = corpus(args.corpus)
            if args.command == 'inventory':
                result = inventory(rows)
            else:
                if args.invocation_id not in rows:
                    raise ValueError('unknown invocation ID')
                result = score(rows[args.invocation_id], document(args.case), document(args.review))
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print('Evaluation operation refused: ' + str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
