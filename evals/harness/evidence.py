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
from decimal import Decimal, localcontext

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
    """Match independent run cohorts; changed package is the treatment.

    Compare only unique completed attempt pairs. Retries and failures remain
    visible as incomparable rather than being silently replaced by best runs.
    """
    lp,rp=left['plan'],right['plan']; lf,rf=left['fingerprint'],right['fingerprint']
    factors=[]
    for field in ('profile','jobs','case_digest','fixture_digest'):
        if lp.get(field)!=rp.get(field): factors.append('plan.'+field)
    ls,rs=dict(lp.get('settings',{})),dict(rp.get('settings',{}))
    lt,rt=ls.pop('comparison','tokenmiser'),rs.pop('comparison','tokenmiser')
    if ls!=rs:factors.append('plan.settings')
    if lt!=rt and (lt,rt)!=('baseline','tokenmiser'):factors.append('comparison-treatment-order')
    if lt!=rt and any(not cid.startswith('comparative.') for cid,_ in lp['jobs']):factors.append('case-not-comparative')
    for field in ('version','binary_sha256','endpoint','execution','isolation'):
        if lf.get(field)!=rf.get(field): factors.append('runtime.'+field)
    if left['run_id']==right['run_id']: factors.append('same-run-not-independent')
    if left.get('evidence_integrity',{}).get('issues') or right.get('evidence_integrity',{}).get('issues'): factors.append('evidence-integrity')
    if left.get('metadata_integrity')!='verified' or right.get('metadata_integrity')!='verified': factors.append('metadata-integrity')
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
            cost=(str(Decimal(r['cost_usd'])-Decimal(l['cost_usd'])) if l['cost_usd'] is not None and r['cost_usd'] is not None else None)
            # Only a unique host-result usage record is comparable, and its
            # scope is still unqualified. Missing is not zero.
            def metrics(row):
                usage=row.get('observations',{}).get('usage',[])
                return usage[0]['metrics'] if len(usage)==1 and not row.get('observations',{}).get('usage_truncated') else {}
            lm,rm=metrics(l),metrics(r)
            deltas={key:rm[key]-lm[key] if type(lm.get(key))is int and type(rm.get(key))is int else None for key in ('input_tokens','output_tokens','cache_read_input_tokens','cache_creation_input_tokens')}
            pairs.append({'case_id':key[0],'repetition':key[1],'baseline_verdict':l['verdict'],'candidate_verdict':r['verdict'],
                          'baseline_cost_usd':l['cost_usd'],'candidate_cost_usd':r['cost_usd'],'delta_host_cost_usd':cost,
                          'baseline_wall_seconds':l.get('wall_seconds'),'candidate_wall_seconds':r.get('wall_seconds'),'host_usage_delta':deltas,'baseline_usage':lm,'candidate_usage':rm,'shared_correctness_pass':all(next((c['status'] for c in row.get('criteria',[]) if c['id']==criterion),None)=='pass' for row in (l,r) for criterion in ('answer','fixture-tree','fixture-service-effects','terminal'))})
    return {'matched':not factors,'mismatched_factors':factors,'baseline':left['run_id'],'candidate':right['run_id'],
            'baseline_treatment':lt,'candidate_treatment':rt,
            'package_changed':lf.get('package_fingerprint')!=rf.get('package_fingerprint'),
            'pairs':pairs,'unmatched':unmatched,'comparison':'descriptive only; no correctness, efficiency or billing conclusion',
            'baseline_attempts':len(left['attempts']),'candidate_attempts':len(right['attempts'])}
