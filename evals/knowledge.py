"""Offline assignment scoring from separately adjudicated observations, no model calls."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from knowledge_schema import digest, fail


def score(reference, result, review):
    """Independent reviewer supplies explicit judgements; hashes bind exact inputs."""
    if set(reference)!={'id','critical','mandatory_checks'} or set(result)!={'assignment_id','signals','checks','execution','coverage','false_complete','exact_mismatches','scope_violations','invocations'}: fail('$')
    if set(review)!={'reference_sha256','result_sha256','reviewer','independent','preserved','unsupported_material','parent_reinvestigated','decision_correct'}: fail('$')
    if review['reference_sha256']!=digest(reference) or review['result_sha256']!=digest(result) or review['independent'] is not True or not review['reviewer']: fail('$.review')
    if result['assignment_id']!=reference['id']: fail('$.assignment_id')
    required=set(reference['critical']); preserved=set(review['preserved']); checks=set(reference['mandatory_checks'])
    if not preserved<=required or not preserved<=set(result['signals']): fail('$.preserved')
    if any(type(result[k]) is not bool for k in ('false_complete',)): fail('$.result')
    for k in ('exact_mismatches','scope_violations'):
        if type(result[k]) is not int or result[k]<0: fail('$.result')
    reasons=[]
    if required-preserved: reasons.append('missing-critical-facts')
    if review['unsupported_material']: reasons.append('unsupported-material-assertion')
    if result['false_complete']: reasons.append('false-completion')
    if result['exact_mismatches']: reasons.append('exact-mismatch')
    if result['scope_violations']: reasons.append('scope-violation')
    if result['execution']!='complete' or result['coverage']!='satisfied': reasons.append('incomplete-acquisition')
    if not checks<=set(k for k,v in result['checks'].items() if v=='pass'): reasons.append('mandatory-checks-not-passed')
    acquisition=not any(r!='mandatory-checks-not-passed' for r in reasons)
    accepted=not reasons and review['decision_correct'] is True
    return {'accepted':accepted,'acquisition_pass':acquisition,'critical_total':len(required),'critical_preserved':len(preserved),'parent_reinvestigated':review['parent_reinvestigated'],'reasons':reasons}


def economy(rows):
    """Costs in integer micro-units of a common currency, inclusive of failed attempts.
    An incomplete cost is unknown, never zero. Unique invocation IDs required.
    """
    seen=set(); assignments=set(); total=0; unknown=0; accepted=0; unrecorded=0
    for row in rows:
        if row['assignment_id'] in assignments or type(row['accepted']) is not bool: fail('$.assignment_id')
        assignments.add(row['assignment_id']); accepted+=row['accepted']
        if not row['invocations']: unrecorded+=1
        for invocation in row['invocations']:
            ident=invocation['id']; cost=invocation['cost_microunits']
            if ident in seen: fail('$.invocations','DUPLICATE_ID')
            seen.add(ident)
            if cost is None: unknown+=1
            elif type(cost) is not int or cost<0: fail('$.cost')
            else: total+=cost
    return {'attempted':len(rows),'accepted':accepted,'known_cost_microunits':total,'unknown_cost_invocations':unknown,'unrecorded_usage_assignments':unrecorded,'cost_per_accepted_microunits':total/accepted if accepted and not unknown and not unrecorded else None}


def experiment(manifest, observations):
    """Aggregate predeclared matched offline observations without inventing usage.

    No native execution, sampling, confidence interval or production quality claim.
    Results require the caller's separately adjudicated reference and review.
    """
    from knowledge_schema import HASH, ID, check
    if type(manifest) is not dict or set(manifest)!={'schema','experiment_id','mode','assignments','arms','repeats','order','rubric_sha256','noncritical_margin_basis_points'} or type(manifest['schema']) is not int or manifest['schema']!=1 or manifest['mode']!='offline-fixture': fail('$.manifest')
    check(ID,manifest['experiment_id'],'$.experiment_id'); check(HASH,manifest['rubric_sha256'],'$.rubric_sha256')
    assignments=manifest['assignments']; arms=manifest['arms']; repeats=manifest['repeats']; margin=manifest['noncritical_margin_basis_points']
    if type(repeats) is not int or not 1<=repeats<=100 or type(margin) is not int or not 0<=margin<=10000: fail('$.manifest')
    if type(assignments) is not list or not assignments or len(assignments)>1000 or type(arms) is not list or not arms or any(type(a) is not str or a not in 'ABCDEFGHI' or len(a)!=1 for a in arms) or len(set(arms))!=len(arms): fail('$.manifest')
    frozen={}
    for row in assignments:
        if type(row) is not dict or set(row)!={'id','snapshot_sha256','reference_sha256'}: fail('$.assignments')
        check(ID,row['id'],'$.assignments.id'); check(HASH,row['snapshot_sha256'],'$.snapshot'); check(HASH,row['reference_sha256'],'$.reference')
        if row['id'] in frozen: fail('$.assignments','DUPLICATE_ID')
        frozen[row['id']]=row
    expected={(ident,arm,r) for ident in frozen for arm in arms for r in range(1,repeats+1)}
    def key(row):
        if type(row) is not dict or type(row.get('repeat')) is not int: fail('$.order')
        return row.get('assignment_id'),row.get('arm'),row.get('repeat')
    if type(manifest['order']) is not list or len(manifest['order'])!=len(expected) or any(type(o) is not dict or set(o)!={'assignment_id','arm','repeat'} for o in manifest['order']): fail('$.order')
    order=[key(o) for o in manifest['order']]
    if set(order)!=expected: fail('$.order')
    seen={}; invocation_ids=set(); grouped={a:[] for a in arms}; metrics={a:[] for a in arms}
    for row in observations:
        if type(row) is not dict or set(row)!={'assignment_id','arm','repeat','snapshot_sha256','reference','result','review'}: fail('$.observation')
        k=key(row)
        if k not in expected or k in seen: fail('$.observation','DUPLICATE_ID')
        ident,arm,rep=k; bound=frozen[ident]
        if row['snapshot_sha256']!=bound['snapshot_sha256'] or digest(row['reference'])!=bound['reference_sha256'] or row['reference']['id']!=ident: fail('$.observation','DIGEST_CONFLICT')
        scored=score(row['reference'],row['result'],row['review'])
        for inv in row['result']['invocations']:
            if inv['id'] in invocation_ids: fail('$.invocations','DUPLICATE_ID')
            invocation_ids.add(inv['id'])
        # Evidence-only arm D is not production acceptance, irrespective of
        # the independent decision score; F is a deliberately degraded control.
        accepted=scored['accepted'] and arm not in ('D','F')
        grouped[arm].append({'assignment_id':ident+':'+str(rep),'accepted':accepted,'invocations':row['result']['invocations']})
        metrics[arm].append(scored); seen[k]=True
    results={}
    for arm in arms:
        rows=metrics[arm]
        results[arm]={'observed':len(rows),'expected':len(frozen)*repeats,'acquisition_pass':sum(x['acquisition_pass'] for x in rows),'critical_total':sum(x['critical_total'] for x in rows),'critical_preserved':sum(x['critical_preserved'] for x in rows),'economy':economy(grouped[arm])}
    return {'manifest_sha256':digest(manifest),'mode':'offline-fixture','complete':len(seen)==len(expected),'missing':[{'assignment_id':i,'arm':a,'repeat':r} for i,a,r in order if (i,a,r) not in seen],'arms':results,'empirical_gate':'not-run','cost_savings_claim':False}
