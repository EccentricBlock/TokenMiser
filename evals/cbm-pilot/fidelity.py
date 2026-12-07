"""Synthetic evidence comparison, not a semantic or live-model oracle."""
from collections import Counter
import json


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def compare(expected, submitted):
    """Compare complete material objects (including occurrence order and multiplicity).

    The independent adjudicator must establish which objects are material and verify
    reference access/candidate identity. Never treat this fixture comparison as that proof.
    """
    if not isinstance(expected, list) or not isinstance(submitted, list):
        raise ValueError('expected and submitted evidence must be lists')
    a,b = [canonical(x) for x in expected], [canonical(x) for x in submitted]
    missing, extra = Counter(a)-Counter(b), Counter(b)-Counter(a)
    return {'exact':a==b, 'missing_count':sum(missing.values()), 'extra_count':sum(extra.values()),
            'order_changed':a!=b and not missing and not extra}
