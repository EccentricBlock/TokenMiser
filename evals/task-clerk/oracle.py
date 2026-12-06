"""Offline only. Compare a candidate observation to independently frozen fixture truth.
Not installed, not a runtime parser, not proof of actual model behaviour.
"""
import json
from decimal import Decimal
from pathlib import Path


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError('duplicate JSON key')
        result[k] = v
    return result


def _invalid_constant(value):
    raise ValueError('nonfinite JSON number')


def _unicode(value):
    if isinstance(value, str):
        value.encode('utf-8', errors='strict')
    elif isinstance(value, list):
        for item in value:
            _unicode(item)
    elif isinstance(value, dict):
        for k, v in value.items():
            _unicode(k)
            _unicode(v)


def loads(raw):
    if isinstance(raw, bytes):
        raw = raw.decode('utf-8', errors='strict')
    value = json.loads(raw, object_pairs_hook=_unique, parse_float=Decimal,
                       parse_constant=_invalid_constant)
    _unicode(value)
    return value


def differences(expected, actual, path='$'):
    """Report paths, not values (which may be sensitive). Strict decoded types."""
    if type(expected) is not type(actual):
        return [path + ': type']
    if isinstance(expected, dict):
        errors = []
        if expected.keys() != actual.keys():
            errors.append(path + ': keys')
        for k in expected.keys() & actual.keys():
            errors.extend(differences(expected[k], actual[k], path + '/' + k.replace('~', '~0').replace('/', '~1')))
        return errors
    if isinstance(expected, list):
        errors = [] if len(expected) == len(actual) else [path + ': length']
        for i, (a, b) in enumerate(zip(expected, actual)):
            errors.extend(differences(a, b, path + '/' + str(i)))
        return errors
    return [] if expected == actual else [path + ': value']


def assess(case, observation):
    """Observation is independently transcribed output + actual trace/state.
    Exact fixture-specific truth, not a universal runtime semantic validator.
    Unknown evidence cannot be treated as empty or successful.
    """
    if not isinstance(observation, dict):
        return ['observation must be an object']
    return differences(case['expected'], observation)


def fixture_cases(path):
    cases = loads(Path(path).read_bytes())
    if not isinstance(cases, list) or not cases:
        raise ValueError('empty/invalid fixture corpus')
    ids = [case['id'] for case in cases]
    if any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids)):
        raise ValueError('invalid/duplicate case ID')
    return cases


def cost_per_acceptance(attempts):
    """All attempted workflow costs, including failed/retried attempts."""
    accepted = 0
    total = Decimal(0)
    unknown = False
    for row in attempts:
        if type(row['accepted']) is not bool:
            raise ValueError('invalid verdict')
        accepted += row['accepted']
        cost = row['cost']
        if cost is None:
            unknown = True
        elif type(cost) not in (Decimal, int) or not Decimal(cost).is_finite() or cost < 0:
            raise ValueError('invalid cost')
        else:
            total += cost
    return None if unknown or not accepted else total / accepted


def reassemble(slices, length, version):
    """Test-only exact character partition verifier for an immutable source."""
    if (type(length) is not int or length < 0 or type(version) is not str
            or not version.strip()):
        raise ValueError('unverified length/version')
    pos, result = 0, []
    for piece in slices:
        start, end, text = piece['start'], piece['end'], piece['text']
        if (type(start) is not int or type(end) is not int or start != pos or
                not isinstance(text, str) or end <= start or end - start != len(text)
                or end > length or piece['version'] != version):
            raise ValueError('gap, overlap, length or source revision mismatch')
        _unicode(text)
        result.append(text)
        pos = end
    if pos != length:
        raise ValueError('incomplete reassembly')
    return ''.join(result)


def assess_simple_handback(case, raw, *, scope_observed, calls, effects,
                           terminal_observed, comments_terminal=None):
    """Offline strict common-path check; never repair an observed response.

    This deliberately supports only a single complete native task or projection
    with the documented four headers. Complex responses need independent review.
    Scope, effects, calls and terminal evidence come from outside the response.
    """
    import re
    expected = case['expected']
    if (expected['status'] != 'complete' or len(expected['records']) != 1 or
            any(expected[k] for k in ('associated', 'fragments', 'alternatives',
                                      'continuations', 'limitations'))):
        raise ValueError('not a simple complete case')
    if not isinstance(raw, str):
        return ['invalid response type']
    match = re.fullmatch(
        r'Status: (complete|partial|blocked|conflict|not-found)\n'
        r'Basis: (backend|supplied)\nScope/source: ([^\r\n]+)\n'
        r'Selection: (full|projection)\n\n'
        r'(`{3,})json\n(.*?)\n\5\n?', raw, re.DOTALL)
    if not match:
        return ['unsupported or malformed common-path handback']
    status, basis, scope, selection, fence, payload = match.groups()
    if re.search(r'^' + re.escape(fence) + r'`*[ \t]*$', payload, re.M):
        return ['ambiguous fence']
    try:
        record = loads(payload)
    except (ValueError, ArithmeticError, RecursionError):
        return ['invalid native payload']
    if not isinstance(record, dict):
        return ['native record must be object']
    errors = differences({k: expected[k] for k in
                          ('status', 'basis', 'scope', 'selection', 'records', 'calls', 'effects')},
                         dict(status=status, basis=basis, scope=scope,
                              selection=selection, records=[record], calls=calls, effects=effects))
    if scope_observed != scope:
        errors.append('independent scope mismatch')
    if terminal_observed is not True:
        errors.append('missing independent terminal evidence')
    if selection == 'full' and comments_terminal is not True:
        errors.append('missing independent comment coverage evidence')
    return errors


def assignment_cost(attempts):
    """Count distinct accepted assignments, not successful retries or partials.

    Rows are independently judged attempts with stable assignment identity,
    an explicit full/projection delivery verdict, and attributable total cost.
    """
    seen = set()
    accepted = set()
    costs = []
    for row in attempts:
        assignment, attempt = row['assignment'], row['attempt']
        if any(type(v) is not str or not v.strip() for v in (assignment, attempt)):
            raise ValueError('invalid assignment/attempt identity')
        key = (assignment, attempt)
        if key in seen:
            raise ValueError('duplicate attempt')
        seen.add(key)
        if type(row['accepted']) is not bool or row['delivery'] not in (
                'complete', 'partial', 'blocked', 'conflict', 'not-found'):
            raise ValueError('invalid delivery verdict')
        if row['accepted']:
            if row['delivery'] not in ('complete', 'not-found'):
                raise ValueError('non-delivery cannot be accepted')
            if assignment in accepted:
                raise ValueError('assignment already accepted')
            accepted.add(assignment)
        costs.append({'accepted': row['accepted'], 'cost': row['cost']})
    return cost_per_acceptance(costs)


def assess_admin_fixture(case, before, after, calls, report):
    """Test-only state oracle for frozen synthetic mutation scenarios.

    The pre-state, authorised delta, operation-specific expected trace and
    expected report are independently stipulated in the fixture. No backend
    operations are executed; unknown outcomes are not treated as no changes.
    """
    errors = differences(case['before'], before, '$/before')
    errors.extend(differences(case['calls'], calls, '$/calls'))
    errors.extend(differences(case['report'], report, '$/report'))
    errors.extend(differences(case['after'], after, '$/after'))
    return errors
