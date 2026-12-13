"""Private evidence integrity and comparison helpers.

Integrity detects corruption relative to stored metadata, not tampering by an
actor who can rewrite both the evidence and the database. No native actor or
billing qualification is implied.
"""
import hashlib
import os
from pathlib import Path
import re
import stat
from decimal import Decimal, InvalidOperation, localcontext

ARTIFACT = re.compile(r'[0-9a-f]{32}\.(?:stdout|stderr|journal)\Z')
SHA = re.compile(r'[0-9a-f]{64}\Z')
MAX_ARTIFACT = 16*1024*1024


def verify_artifacts(path, attempts):
    """Validate names, sizes, physical ownership, bytes and uniqueness.

    Never read an arbitrary path supplied by the database. No payload is
    returned. Missing evidence is distinct from a failed model criterion.
    """
    issues = []
    seen = set()
    for attempt in attempts:
        for artifact in attempt.get('artifacts', []):
            name = artifact.get('path') if isinstance(artifact, dict) else None
            expected_id = attempt.get('attempt_id')
            if (not isinstance(name, str) or not ARTIFACT.fullmatch(name)
                    or not name.startswith(expected_id+'.') or name in seen
                    or type(artifact.get('bytes')) is not int or not 0 <= artifact['bytes'] <= MAX_ARTIFACT
                    or not isinstance(artifact.get('sha256'), str) or not SHA.fullmatch(artifact['sha256'])):
                issues.append({'attempt_id': expected_id, 'reason':'invalid-artifact-reference'}); continue
            seen.add(name)
            try:
                fd = os.open(Path(path)/name, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
                with os.fdopen(fd, 'rb') as f:
                    st = os.fstat(f.fileno())
                    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_nlink != 1 or st.st_mode & 0o077 or st.st_size != artifact['bytes']:
                        raise ValueError('unsafe artifact')
                    raw = f.read(artifact['bytes']+1)
                    after = os.fstat(f.fileno())
                    if (st.st_ino, st.st_size, st.st_ctime_ns, st.st_mtime_ns) != (after.st_ino, after.st_size, after.st_ctime_ns, after.st_mtime_ns):
                        raise ValueError('changed during read')
                if len(raw)!=artifact['bytes'] or hashlib.sha256(raw).hexdigest()!=artifact['sha256']:
                    raise ValueError('artifact hash mismatch')
            except (OSError, ValueError):
                issues.append({'attempt_id':expected_id,'reason':'missing-unsafe-or-changed-artifact'})
    return {'checked': len(seen), 'issues': issues, 'status': 'invalid' if issues else 'verified-stored-references',
            'limitation':'not an independently protected evidence store; unreferenced files not certified'}


def comparison(left,right):
    """Match independent run cohorts; computation requires an identical package.

    Compare only unique completed attempt pairs. Retries and failures remain
    visible as incomparable rather than being silently replaced by best runs.
    """
    lp,rp=left['plan'],right['plan']; lf,rf=left['fingerprint'],right['fingerprint']
    factors=[]
    for field in ('profile','jobs','case_digest','fixture_digest','inference_cases'):
        if lp.get(field)!=rp.get(field): factors.append('plan.'+field)
    ls,rs=dict(lp.get('settings',{})),dict(rp.get('settings',{}))
    lt,rt=ls.pop('comparison','tokenmiser'),rs.pop('comparison','tokenmiser')
    if ls!=rs:factors.append('plan.settings')
    if lt!=rt and (lt,rt)!=('baseline','tokenmiser'):factors.append('comparison-treatment-order')
    if lt!=rt and any(not cid.startswith('comparative.') for cid,_ in lp['jobs']):factors.append('case-not-comparative')
    for field in ('version','binary_sha256','endpoint','execution','isolation'):
        if lf.get(field)!=rf.get(field): factors.append('runtime.'+field)
    # The computation method is the treatment, not a changed implementation.
    # Keep the earlier cross-package comparison contract for other objectives.
    if any(cid=='comparative.compute' for cid,_ in lp['jobs']+rp['jobs']):
        if not lp.get('release_id') or lp.get('release_id')!=rp.get('release_id'):factors.append('plan.release_id')
        if not lf.get('package_fingerprint') or lf.get('package_fingerprint')!=rf.get('package_fingerprint'):factors.append('runtime.package_fingerprint')
    if left['run_id']==right['run_id']: factors.append('same-run-not-independent')
    if any(d.get('evidence_integrity',{}).get('status')!='verified-stored-references' or d['evidence_integrity'].get('issues') for d in (left,right)): factors.append('evidence-integrity')
    if left.get('metadata_integrity')!='verified' or right.get('metadata_integrity')!='verified': factors.append('metadata-integrity')
    if any(d.get('attempt_integrity')!='verified' or any(r.get('seal_origin') for r in d['attempts']) for d in (left,right)):factors.append('attempt-integrity')
    pairs=[]; unmatched=[]
    def groups(data):
        result={}
        for row in data['attempts']:
            result.setdefault((row['case_id'],row['repetition']),[]).append(row)
        return result
    a,b=groups(left),groups(right)
    with localcontext() as ctx:
        ctx.prec=2400
        for key in sorted(set(a)|set(b)|{tuple(j) for j in lp['jobs']}|{tuple(j) for j in rp['jobs']}):
            x,y=a.get(key,[]),b.get(key,[])
            if factors or len(x)!=1 or len(y)!=1 or x[0]['status']!='completed' or y[0]['status']!='completed':
                unmatched.append({'case_id':key[0],'repetition':key[1],'baseline_attempts':len(x),'candidate_attempts':len(y),'reason':'cohort differences' if factors else 'missing, retried or incomplete attempt'});continue
            l,r=x[0],y[0]
            lc,rc=reported_amount(l.get('cost_usd')),reported_amount(r.get('cost_usd'))
            cost=str(rc-lc) if lc is not None and rc is not None else None
            # Only a unique host-result usage record is comparable, and its
            # scope is still unqualified. Missing is not zero.
            def metrics(row):
                usage=row.get('observations',{}).get('usage',[])
                return usage[0]['metrics'] if len(usage)==1 and not row.get('observations',{}).get('usage_truncated') else {}
            lm,rm=metrics(l),metrics(r)
            deltas={key:rm[key]-lm[key] if type(lm.get(key))is int and type(rm.get(key))is int else None for key in ('input_tokens','output_tokens','cache_read_input_tokens','cache_creation_input_tokens')}
            def actor_status(row):
                return next((c['status'] for c in row.get('criteria',[]) if c['id']=='actor-and-effects'),None)
            pairs.append({'case_id':key[0],'repetition':key[1],'baseline_verdict':l['verdict'],'candidate_verdict':r['verdict'],
                          'baseline_actor_and_effects':actor_status(l),'candidate_actor_and_effects':actor_status(r),
                          'baseline_cost_usd':l['cost_usd'],'candidate_cost_usd':r['cost_usd'],'delta_host_cost_usd':cost,
                          'baseline_wall_seconds':l.get('wall_seconds'),'candidate_wall_seconds':r.get('wall_seconds'),'host_usage_delta':deltas,'baseline_usage':lm,'candidate_usage':rm,'shared_correctness_pass':all(next((c['status'] for c in row.get('criteria',[]) if c['id']==criterion),None)=='pass' for row in (l,r) for criterion in ('answer','fixture-tree','fixture-service-effects','terminal'))})
    return {'matched':not factors,'mismatched_factors':factors,'baseline':left['run_id'],'candidate':right['run_id'],
            'baseline_treatment':lt,'candidate_treatment':rt,
            'package_changed':lf.get('package_fingerprint')!=rf.get('package_fingerprint'),
            'pairs':pairs,'unmatched':unmatched,'comparison':'descriptive only; no correctness, efficiency or billing conclusion',
            'baseline_attempts':len(left['attempts']),'candidate_attempts':len(right['attempts']),
            'attempt_cost_summaries':{'baseline':attempt_cost_summary(left),'candidate':attempt_cost_summary(right)} if not factors else None}


def reported_amount(value):
    """Stored amounts follow the bounded non-negative host result contract."""
    if type(value) not in (str,int,Decimal):return None
    try:d=Decimal(value)
    except (InvalidOperation,ValueError,TypeError):return None
    return d if d.is_finite() and d>=0 and len(d.as_tuple().digits)<=128 and abs(d.as_tuple().exponent)<=1024 else None


def attempt_cost_summary(data):
    """Host-reported attempt scope only; no inference from reservations or bytes."""
    plan=data['plan']
    if 'inference_cases' not in plan:
        return {'basis':'inference cohort unknown; host-reported attempt scope only','exact_ratio_usd':None}
    cohort={tuple(j) for j in plan['jobs'] if j[0] in plan['inference_cases']}
    if (data.get('metadata_integrity')!='verified' or data.get('attempt_integrity')!='verified'
            or data.get('evidence_integrity',{}).get('status')!='verified-stored-references'
            or data['evidence_integrity'].get('issues')
            or any(r.get('seal_origin') for r in data['attempts'] if (r['case_id'],r['repetition']) in cohort)):
        return {'basis':'unverified stored metadata; host-reported attempt scope only','exact_ratio_usd':None}
    latest={};unknown=0;launched=0;ambiguous_launch=0;no_launch=0;failed=0;retries=0;known=Decimal(0);lower=Decimal(0)
    with localcontext() as ctx:
        ctx.prec=2400
        for row in data['attempts']:
            key=(row['case_id'],row['repetition'])
            if key not in cohort:continue
            latest[key]=row;retries+=int(bool(row.get('retry_of')))
            state=row['status'];cost=reported_amount(row.get('cost_usd'));bound=reported_amount(row.get('observed_cost_lower_bound_usd'))
            if state=='blocked' and row.get('incident') in ('budget/time/unknown cost limit','scheduling stopped by fail-fast or deadline','case requires independently tested namespace construction','adversarial case requires disconnected network namespace and synthetic credential') and row.get('cost_usd') is None and row.get('observed_cost_lower_bound_usd') is None and row.get('exit_code') is None and not row.get('artifacts'):
                no_launch+=1;continue
            if state not in ('blocked','running') and (state=='completed' or row.get('exit_code') is not None or cost is not None or bound is not None):launched+=1
            else:ambiguous_launch+=1
            failed+=int(state!='completed' or row['verdict']!='pass')
            if cost is not None:known+=cost
            else:
                unknown+=1
                if bound is not None:lower+=bound
        accepted=sum(r['status']=='completed' and r['verdict']=='pass' for r in latest.values())
        missing=len(cohort-set(latest))
        return {'basis':'host-reported attempt cost only; parent/child/assurance coverage and billing unverified',
                'planned':len(cohort),'accepted':accepted,'launched_observed':launched,'launch_unknown':ambiguous_launch,
                'known_prelaunch_blocks':no_launch,'no_attempt_record':missing,'failed_or_unaccepted_attempts':failed,'retries':retries,
                'unknown_cost_attempts':unknown,'known_cost_usd':str(known),'observed_lower_bound_usd':str(known+lower),
                'ratio_precision_note':'known reported numerator divided by accepted objectives; Decimal quotient may round',
                'exact_ratio_usd':str(known/accepted) if accepted and not (unknown or ambiguous_launch or missing) else None}
