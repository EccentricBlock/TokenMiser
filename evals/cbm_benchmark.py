#!/usr/bin/env python3
"""Offline aggregation of independently labelled matched retrieval trials.

This evaluator validates attribution identities and arithmetic, not the contents
of external measurement/approval artefacts or actual model quality. No I/O
other than the existing private input reader and stdout report.
"""
import argparse
from collections import Counter, defaultdict
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from fractions import Fraction
import json
import re
import statistics
import sys

from cbm_utilisation import ROLES, safe, validate_tree
from routing import MAX_LABELS, document, require

ARMS = ('A', 'B', 'C')
STAGES = {'parent', 'retrieval', 'implementation', 'diagnostics', 'review', 'repair', 'continuation'}
QUALITY = {'fidelity', 'coverage', 'mandatory_gates', 'critical_defects', 'clean_controls', 'scope_effects', 'acceptance'}
EXEMPTIBLE = {'mandatory_gates', 'critical_defects', 'clean_controls'}
USAGE = {'uncached_input', 'cache_read_input', 'cache_write_input', 'output', 'reasoning_exclusive'}
MEASUREMENT_BASES = {'measured','estimated','synthetic','unknown'}
CONTROL_FIELDS = {'assignment_id','objective_id','role','candidate_ref','effective_model','effective_effort',
                  'non_cbm_tools_ref','kb_scope_ref','operator_permissions_ref','budget_ref','adjudicator_ref',
                  'cbm_build_cache_scope_ref','pretrial_freshness_ref','source_snapshot_ref','price_usage_ref',
                  'stop_conditions_ref','protocol_ref'}


def nonnegative_int(v):
    return type(v) is int and 0 <= v <= 2**63-1


def money(v):
    if v is None:
        return None
    require(isinstance(v,str) and 0 < len(v) <= 32 and re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',v),'invalid decimal cost')
    return Decimal(v)


def ratio(value, denominator):
    return {'numerator':str(value),'denominator':denominator} if value is not None and denominator else None


def reference(value):
    return (isinstance(value,dict) and set(value)=={'basis','artifact_ref'} and all(safe(x) for x in value.values()))


def basis(value, synthetic):
    require(isinstance(value,str) and value in MEASUREMENT_BASES and (synthetic or value!='synthetic'),'invalid measurement basis')
    return value


def combined_basis(values):
    values=set(values)
    return next(iter(values)) if len(values)==1 else 'mixed' if values else 'unknown'


def sum_costs(values):
    return sum(values,Decimal(0))


def distribution(values, missing):
    return {'known_attempts':len(values),'unknown_attempts':missing,'distribution':sorted(values),
            'median':str(statistics.median([Decimal(v) for v in values])) if values else None}


def summarise(rows, expected, by_trial):
    unrun=sum(k not in by_trial for k in expected)
    known=[Decimal(r['cost']) for r in rows if r['cost'] is not None]
    accepted={tuple(r['trial'][:3]) for r in rows if r['labelled_attempt_accepted']}
    complete=bool(expected and not unrun and len(known)==len(rows))
    total=sum_costs(known) if complete else None
    cost_basis=combined_basis(r['cost_basis'] for r in rows) if total is not None else 'unknown'
    known_tokens=[r['total_tokens'] for r in rows if r['total_tokens'] is not None]
    total_tokens=sum(known_tokens) if expected and not unrun and len(known_tokens)==len(rows) else None
    token_basis=combined_basis(r['usage_basis'] for r in rows) if total_tokens is not None else 'unknown'
    count=len(accepted)
    result={'planned_trials':len(expected),'unrun_trials':unrun,'attempts':len(rows),
            'attempt_status_counts':dict(Counter(r['status'] for r in rows)),
            'labelled_unique_acceptances':count,'accepted_units':[list(k) for k in sorted(accepted)],
            'known_cost_attempts':len(known),'known_complete_attempt_cost_subtotal':str(sum_costs(known)),
            'known_stage_cost_subtotal':str(sum_costs(Decimal(r['known_stage_cost_subtotal']) for r in rows)),
            'known_stages':sum(r['known_stages'] for r in rows),'total_stages':sum(r['stages'] for r in rows),
            'labelled_accepted_attempts':sum(r['labelled_attempt_accepted'] for r in rows),
            'total_cost':str(total) if total is not None else None,'cost_basis':cost_basis,
            'actual_measured_cost':str(total) if cost_basis=='measured' else None,
            'cost_per_accepted_unit':str(total/count) if total is not None and count else None,
            'cost_per_accepted_unit_exact_ratio':ratio(total,count),
            'quality_failures':sum(any(v=='fail' for v in r['quality'].values()) for r in rows),
            'unknown_quality_attempts':sum(not r['quality_binding_complete'] for r in rows),
            'quality_states':{k:dict(Counter(r['quality'][k] for r in rows)) for k in sorted(QUALITY)},
            'known_usage_category_subtotals':{k:sum(r['known_usage_categories'][k] for r in rows) for k in sorted(USAGE)},
            'known_usage_stages':sum(r['known_usage_stages'] for r in rows),
            'total_attributed_tokens':total_tokens,'usage_basis':token_basis,
            'actual_measured_tokens':total_tokens if token_basis=='measured' else None}
    for metric in ('total_tokens','wall_ms','retrieval_bytes','operator_rework_ms','peak_context_tokens'):
        vals=[r[metric] for r in rows if r[metric] is not None]
        result[metric]=distribution(vals,len(rows)-len(vals))
    return result


def aggregate(run):
    # Exact additions/subtractions within bounded 32-character decimals and the
    # 4 MiB reader. Repeating divisions are labelled and expose exact ratios.
    with localcontext() as ctx:
        ctx.prec=100; ctx.rounding=ROUND_HALF_EVEN
        return _aggregate(run)


def _aggregate(run):
    validate_tree(run)
    required={'schema_version','experiment_id','currency','synthetic','planned','attempts'}
    require(isinstance(run,dict) and required <= set(run) <= required|{'index_accounting','controls'}
            and type(run['schema_version']) is int and run['schema_version']==1 and safe(run['experiment_id'])
            and run['currency'] in ('GBP','USD','EUR') and type(run['synthetic']) is bool
            and isinstance(run['planned'],list) and isinstance(run['attempts'],list),'invalid benchmark manifest')
    synthetic=run['synthetic']; planned={}; matched=defaultdict(list); repeat_controls=defaultdict(set); repeats=defaultdict(set)
    for item in run['planned']:
        require(isinstance(item,dict) and set(item)=={'assignment_id','objective_id','variant','repeat','role','control_ref','cache_policy'}
                and all(safe(item[k]) for k in ('assignment_id','objective_id','control_ref')) and item['variant'] in ARMS
                and nonnegative_int(item['repeat']) and isinstance(item['role'],str) and item['role'] in ROLES
                and item['cache_policy'] in ('warm','cold'),'invalid planned trial')
        key=(item['assignment_id'],item['objective_id'],item['variant'],item['repeat'])
        require(key not in planned,'duplicate planned trial'); planned[key]=item
        matched[(key[0],key[1],key[3])].append(item)
        repeat_controls[key[:2]].add((item['role'],item['control_ref'])); repeats[key[:2]].add(key[3])
    for items in matched.values():
        require({x['variant'] for x in items}==set(ARMS) and len({(x['role'],x['control_ref'],x['cache_policy']) for x in items})==1,'unmatched experimental controls')
    require(all(len(v)==1 for v in repeat_controls.values()),'changed role or controls across repeats')
    if not synthetic and run['attempts']:
        require(all(len(v)>=2 for v in repeats.values()),'live plan requires at least two matched repeats')
    controls=run.get('controls',{})
    require(isinstance(controls,dict) and set(controls) <= {p['control_ref'] for p in planned.values()},'unbound control register')
    for ref,control in controls.items():
        require(safe(ref) and isinstance(control,dict) and set(control)==CONTROL_FIELDS and all(safe(v) for v in control.values())
                and control['effective_effort'] in ('low','medium','high','xhigh','max'),'invalid matched controls')
    for p in planned.values():
        ctrl=controls.get(p['control_ref'])
        if ctrl is not None:
            require(all(ctrl[k]==p[k] for k in ('assignment_id','objective_id','role')),'control identity mismatch')
    by_trial=defaultdict(list); used=set(); accepted_trials=set(); accepted_units=set(); rows=[]
    measurement_refs=set(); acceptance_refs=set(); context_refs=set()
    for a in run['attempts']:
        fields={'assignment_id','objective_id','variant','repeat','attempt_id','status','acceptance_ref','quality','stages',
                'attribution_complete','wall_ms','retrieval_bytes','operator_rework_ms'}
        require(isinstance(a,dict) and fields <= set(a) <= fields|{'quality_exemptions','quality_evidence','context_measurement'}
                and all(safe(a[k]) for k in ('assignment_id','objective_id','attempt_id')) and a['variant'] in ARMS
                and nonnegative_int(a['repeat']) and a['status'] in ('accepted','rejected','blocked','cancelled','timeout','partial','pending')
                and (a['acceptance_ref'] is None or safe(a['acceptance_ref'])) and type(a['attribution_complete']) is bool
                and all(a[k] is None or nonnegative_int(a[k]) for k in ('wall_ms','retrieval_bytes','operator_rework_ms'))
                and isinstance(a['quality'],dict) and set(a['quality'])==QUALITY
                and all(v in ('pass','fail','unknown','not-applicable') for v in a['quality'].values()) and isinstance(a['stages'],list),'invalid attempt')
        trial=(a['assignment_id'],a['objective_id'],a['variant'],a['repeat']); unit=trial[:3]
        require(trial in planned and (*trial,a['attempt_id']) not in used,'unplanned or duplicate attempt'); used.add((*trial,a['attempt_id']))
        plan=planned[trial]; ctrl=controls.get(plan['control_ref'])
        require(synthetic or ctrl is not None,'actual attempt missing matched controls')
        exemptions=a.get('quality_exemptions',{}); evidence=a.get('quality_evidence',{})
        require(isinstance(exemptions,dict) and set(exemptions)<=EXEMPTIBLE and isinstance(evidence,dict) and set(evidence)<=QUALITY-{'acceptance'},'invalid quality evidence')
        for k,v in exemptions.items():
            require(a['quality'][k]=='not-applicable' and reference(v),'invalid quality exemption binding')
        for k,v in evidence.items():
            require(a['quality'][k] in ('pass','fail') and reference(v),'invalid quality evidence binding')
        context=a.get('context_measurement')
        if context is not None:
            require(isinstance(context,dict) and {'peak_tokens','measurement_ref'}<=set(context)<={'peak_tokens','measurement_ref','trajectory'}
                    and nonnegative_int(context['peak_tokens']) and safe(context['measurement_ref']) and context['measurement_ref'] not in context_refs,'invalid context measurement')
            context_refs.add(context['measurement_ref'])
            if 'trajectory' in context:
                require(isinstance(context['trajectory'],list) and bool(context['trajectory']) and all(nonnegative_int(v) and v<=context['peak_tokens'] for v in context['trajectory']),'invalid context trajectory')
        stage_ids=set(); costs=[]; tokens=[]; stage_rows=[]; cost_bases=[]; token_bases=[]; categories=Counter()
        for s in a['stages']:
            sf={'stage_id','stage','usage','cost','measurement_ref','nonoverlapping_usage'}
            require(isinstance(s,dict) and sf<=set(s)<=sf|{'cost_basis','usage_basis','price_ref'}
                    and safe(s['stage_id']) and s['stage_id'] not in stage_ids and s['stage'] in STAGES
                    and (s['measurement_ref'] is None or safe(s['measurement_ref'])) and type(s['nonoverlapping_usage']) is bool,'invalid stage')
            stage_ids.add(s['stage_id']); ref=s['measurement_ref']
            if ref is not None:
                require(ref not in measurement_refs,'duplicate global measurement identity'); measurement_refs.add(ref)
            cost=money(s['cost']); u=s['usage']; cb=basis(s.get('cost_basis','unknown'),synthetic); ub=basis(s.get('usage_basis','unknown'),synthetic); price=s.get('price_ref')
            require(price is None or safe(price),'invalid price source reference')
            require(u is None or isinstance(u,dict) and set(u)==USAGE and all(nonnegative_int(v) for v in u.values()),'invalid usage categories')
            cost_known=cost is not None and ref is not None and price is not None and cb!='unknown'
            usage_known=u is not None and ref is not None and s['nonoverlapping_usage'] and ub!='unknown'
            costs.append(cost if cost_known else None); tokens.append(sum(u.values()) if usage_known else None)
            if cost_known: cost_bases.append(cb)
            if usage_known: categories.update(u); token_bases.append(ub)
            stage_rows.append(dict(s,cost_basis=cb,usage_basis=ub,price_ref=price,cost_attribution_bound=cost_known,usage_attribution_bound=usage_known))
        complete=a['attribution_complete'] and bool(a['stages']) and a['status']!='pending'
        total_cost=sum_costs(costs) if complete and all(v is not None for v in costs) else None
        total_tokens=sum(tokens) if complete and all(v is not None for v in tokens) else None
        quality_binding_complete=all((v in ('pass','fail') and k in evidence) or (v=='not-applicable' and k in exemptions)
                                     for k,v in a['quality'].items() if k!='acceptance')
        acceptance_ref=a['acceptance_ref']; separate=bool(acceptance_ref and acceptance_ref not in {x['artifact_ref'] for x in (*evidence.values(),*exemptions.values())})
        quality_ok=quality_binding_complete and all(v in ('pass','not-applicable') for k,v in a['quality'].items() if k!='acceptance') and a['quality']['acceptance']=='pass'
        credit=a['status']=='accepted' and separate and quality_ok
        if a['status']=='accepted':
            require(trial not in accepted_trials,'duplicate acceptance within trial'); accepted_trials.add(trial)
            if acceptance_ref is not None:
                require(acceptance_ref not in acceptance_refs,'reused acceptance reference'); acceptance_refs.add(acceptance_ref)
        unique_credit=credit and unit not in accepted_units
        if credit: accepted_units.add(unit)
        row={'trial':list(trial),'attempt_id':a['attempt_id'],'status':a['status'],'role':plan['role'],'cache_policy':plan['cache_policy'],
             'control_ref':plan['control_ref'],'quality':a['quality'],'quality_evidence':evidence,'quality_exemptions':exemptions,
             'quality_binding_complete':quality_binding_complete and a['quality']['acceptance']!='unknown' and (a['status']!='accepted' or separate),
             'acceptance_ref':acceptance_ref,'separate_acceptance_reference':separate,'context_measurement':context,
             'peak_context_tokens':context['peak_tokens'] if context is not None else None,'labelled_attempt_accepted':credit,'labelled_acceptance_credit':unique_credit,
             'cost':str(total_cost) if total_cost is not None else None,'cost_basis':combined_basis(cost_bases) if total_cost is not None else 'unknown',
             'known_stage_cost_subtotal':str(sum_costs(v for v in costs if v is not None)), 'known_stages':sum(v is not None for v in costs),
             'stages':len(costs),'stage_observations':stage_rows,'total_tokens':total_tokens,'usage_basis':combined_basis(token_bases) if total_tokens is not None else 'unknown',
             'known_usage_categories':{k:categories[k] for k in sorted(USAGE)},'known_usage_stages':sum(v is not None for v in tokens),
             'wall_ms':a['wall_ms'],'retrieval_bytes':a['retrieval_bytes'],'operator_rework_ms':a['operator_rework_ms']}
        by_trial[trial].append(row); rows.append(row)
    summaries={arm:summarise([r for r in rows if r['trial'][2]==arm],[k for k in planned if k[2]==arm],by_trial) for arm in ARMS}
    cohorts=defaultdict(list)
    for k,p in planned.items():
        cohorts[(p['role'],p['cache_policy'])].append(k)
    cohort_reports=[]
    for (role,cache),keys in sorted(cohorts.items()):
        cohort_reports.append({'role':role,'cache_policy':cache,'arms':{arm:summarise([r for k in keys if k[2]==arm for r in by_trial.get(k,[])],[k for k in keys if k[2]==arm],by_trial) for arm in ARMS}})
    # Shared index costs may be allocated across arms only with a common exact
    # measurement identity, consistent underlying totals and total fraction <= 1.
    accounting=run.get('index_accounting',{}); shared={}; allocations=defaultdict(Fraction)
    require(isinstance(accounting,dict) and set(accounting)<=set(ARMS),'invalid index accounting')
    for arm in ARMS:
        data=accounting.get(arm); allocation=None; cb='unknown'; exact_allocation=None
        if data is not None:
            fields={'preparation_cost','maintenance_cost','period_ref','measurement_ref','allocation_numerator','allocation_denominator'}
            require(isinstance(data,dict) and fields<=set(data)<=fields|{'cost_basis','price_ref'} and safe(data['period_ref'])
                    and safe(data['measurement_ref']) and data['measurement_ref'] not in measurement_refs
                    and nonnegative_int(data['allocation_numerator']) and nonnegative_int(data['allocation_denominator'])
                    and 0<data['allocation_denominator'] and data['allocation_numerator']<=data['allocation_denominator'],'invalid index accounting')
            ref=data['measurement_ref']; prep,maintenance=money(data['preparation_cost']),money(data['maintenance_cost']); cb=basis(data.get('cost_basis','unknown'),synthetic); price=data.get('price_ref')
            require(price is None or safe(price),'invalid index price reference')
            binding=(prep,maintenance,data['period_ref'],cb,price)
            require(ref not in shared or shared[ref]==binding,'conflicting shared index measurement'); shared[ref]=binding
            frac=Fraction(data['allocation_numerator'],data['allocation_denominator']); allocations[ref]+=frac
            require(allocations[ref]<=1,'overallocated shared index measurement')
            if prep is not None and maintenance is not None and cb!='unknown' and price is not None:
                exact_allocation=Fraction(prep+maintenance)*frac; allocation=Decimal(exact_allocation.numerator)/exact_allocation.denominator
        summary=summaries[arm]; total=summary['total_cost']; count=summary['labelled_unique_acceptances']
        exact_combined=Fraction(Decimal(total))+exact_allocation if total is not None and exact_allocation is not None else None
        combined=Decimal(exact_combined.numerator)/exact_combined.denominator if exact_combined is not None else None
        summary.update(index_accounting=data,allocated_index_cost=str(allocation) if allocation is not None else None,
                       allocated_index_exact_ratio={'numerator':str(exact_allocation.numerator),'denominator':str(exact_allocation.denominator)} if exact_allocation is not None else None,
                       cost_including_allocated_index=str(combined) if combined is not None else None,
                       cost_including_index_basis=combined_basis((summary['cost_basis'],cb)) if combined is not None else 'unknown',
                       cost_per_accepted_unit_including_index=str(combined/count) if combined is not None and count else None)
    differences=[]
    for assignment,objective,repeat in sorted(matched):
        for other in ('A','B'):
            akey=(assignment,objective,other,repeat); ckey=(assignment,objective,'C',repeat); old=by_trial.get(akey,[]); new=by_trial.get(ckey,[])
            row={'assignment_id':assignment,'objective_id':objective,'repeat':repeat,'contrast':f'C-{other}',
                 'role':planned[ckey]['role'],'cache_policy':planned[ckey]['cache_policy'],
                 'baseline_attempts':len(old),'revised_attempts':len(new),'baseline_accepted':any(r['labelled_attempt_accepted'] for r in old),
                 'revised_accepted':any(r['labelled_attempt_accepted'] for r in new)}
            for metric in ('retrieval_bytes','total_tokens','wall_ms','cost'):
                def total_of(rs, metric=metric): return sum_costs(Decimal(r[metric]) for r in rs) if rs and all(r[metric] is not None and r['status']!='pending' for r in rs) else None
                x,y=total_of(old),total_of(new)
                basis_key={'cost':'cost_basis','total_tokens':'usage_basis'}.get(metric)
                comparable=not basis_key or (combined_basis(r[basis_key] for r in old+new) in ('measured','estimated','synthetic'))
                row[metric+'_difference']=str(y-x) if comparable and x is not None and y is not None else None
            differences.append(row)
    paired={}
    for contrast in ('C-A','C-B'):
        selected=[r for r in differences if r['contrast']==contrast]; paired[contrast]={'planned_pairs':len(selected)}
        for metric in ('retrieval_bytes','total_tokens','wall_ms','cost'):
            vals=sorted(Decimal(r[metric+'_difference']) for r in selected if r[metric+'_difference'] is not None)
            paired[contrast][metric]={'known_pairs':len(vals),'unknown_pairs':len(selected)-len(vals),'distribution':[str(v) for v in vals],
                                      'median':str(statistics.median(vals)) if vals else None}
    return {'schema_version':1,'experiment_id':run['experiment_id'],'synthetic':synthetic,'currency':run['currency'],
            'arms':summaries,'cohorts':cohort_reports,'attempts':rows,'paired_differences':differences,'paired_summary':paired,
            'controls_bound_count':len(controls),'control_contents_verified':False,
            'unrun_trials':[list(k) for k in sorted(planned) if k not in by_trial],
            'decimal_division_precision':100,'division_rounding':'ROUND_HALF_EVEN; exact base ratio reported separately',
            'wall_ms_interpretation':'per-attempt elapsed durations; paired sums are not experiment wall time',
            'statistical_limitation':'descriptive paired distributions only; no imputation or inference of non-inferiority',
            'independence_verified_by_software':False,'measurement_refs_verified':False,'live_quality_or_savings_established':False}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('manifest'); args=p.parse_args(argv)
    try:
        print(json.dumps(aggregate(document(args.manifest,MAX_LABELS)),indent=2,allow_nan=False)); return 0
    except (OSError,ValueError,TypeError,KeyError,RecursionError,OverflowError,InvalidOperation):
        print('Benchmark refused: invalid or unsafe input',file=sys.stderr); return 2


if __name__=='__main__':
    sys.exit(main())
