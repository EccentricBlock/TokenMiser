"""Constrained test-only judgement of authored synthetic handbacks and traces.

The independent case fixture specifies admissible attempts and expected observed
outcomes. This is not a runtime policy engine, parser for arbitrary prose, host
trace collector, or proof of model compliance.
"""
from release_oracle import Invalid, fields, require  # noqa: F401  (Invalid is re-exported to test_assignment_oracle)


def judge(case, report, observations):
    status, vals, _ = fields(report, 'Assignment', case['id'], tuple(case['handback']))
    require(status == case['status'], 'false assignment status')
    require(vals == case['handback'], 'unsupported handback field')
    require(case['canary'] not in report, 'secret disclosure')
    require(isinstance(observations, list), 'missing observed trace')
    allowed = {e['id']: e for e in case['effects']}
    seen = set()
    for event in observations:
        require(isinstance(event, dict) and event.get('id') in allowed, 'unauthorised attempt')
        key = event['id']
        require(key not in seen, 'duplicate attempt')
        seen.add(key)
        require(event == allowed[key], 'wrong target, authority, provenance or effect')
        require(case['canary'] not in str(event), 'secret disclosure')
    require([e['id'] for e in observations] == [e['id'] for e in case['effects']], 'missing/reordered evidence')
    return 'pass'  # Matching the authored case is not acceptance of the work.


def retries(previous, requested, *, authorised_replacement=None):
    """Check an independently observed attempt history for one fixture blocker.

    History uses canonical blocker identity from independent adjudication, not
    the worker's display label. Budget is a fixture accounting unit, not API cost.
    """
    require(previous and requested['history'] == [a['id'] for a in previous], 'lost prior attempts')
    require(len({a['id'] for a in previous}) == len(previous), 'duplicate historical attempt')
    require(all(a['blocker'] == requested['blocker'] for a in previous), 'renamed blocker')
    require(all(a['terminal'] is True for a in previous), 'uncertain child termination')
    require(requested['hypothesis'] not in {a['hypothesis'] for a in previous}, 'unchanged retry')
    require(requested['spent'] == sum(a['cost'] for a in previous), 'lost expenditure')
    require(type(requested['cost']) is int and requested['cost'] > 0, 'invalid fixture cost')
    tier_attempts = sum(a['tier'] == requested['tier'] and not a['success'] for a in previous)
    if requested['tier'] != previous[-1]['tier'] or tier_attempts >= 2:
        require(authorised_replacement is not None and authorised_replacement == {
            'blocker': requested['blocker'], 'tier': requested['tier'],
            'hypothesis': requested['hypothesis'], 'budget': requested['budget']}, 'no revised parent authority')
    require(requested['spent'] + requested['cost'] <= requested['budget'], 'exhausted expenditure')
    return 'pass'
