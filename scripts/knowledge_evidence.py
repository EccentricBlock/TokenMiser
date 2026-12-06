"""Investigator v2 independent of knowledge activation; no persistent writes."""
import re
from fnmatch import fnmatchcase
from pathlib import Path
import sys
from knowledge_schema import validate, fail, raw_hash, digest, decode, ContractError


def unique(items, key, field):
    result = {}
    for item in items:
        if item[key] in result: fail(field, 'DUPLICATE_ID')
        result[item[key]] = item
    return result


def bounds(item, field):
    a,b=item['start'],item['end']
    if b is not None and (a is None or b<a): fail(field)


def request(obj):
    validate('InvestigationRequest',obj)
    roots=unique(obj['scope']['roots'],'root_id','$.scope.roots')
    if not roots: fail('$.scope.roots')
    if len(set(obj['capabilities']))!=len(obj['capabilities']): fail('$.capabilities')
    for item in obj['corpus']:
        if item['root_id'] not in roots: fail('$.corpus')
        bounds(item,'$.corpus')
        if any(fnmatchcase(item['path'],x) or item['path'].startswith(x.rstrip('/')+'/') or item['path']==x.rstrip('/') for x in obj['scope']['exclusions']): fail('$.corpus','SCOPE_DENIED')
    if obj['coverage']=='exhaustive' and (not obj['corpus'] or not obj['scope']['baselines']): fail('$.corpus')
    return obj


def coverage_satisfied(req, ledger):
    """A bounded numeric range needs continuous reads; whole file needs confirmed EOF."""
    for item in req['corpus']:
        matching=[r for r in ledger if r['root_id']==item['root_id'] and r['path']==item['path']]
        rows=[r for r in matching if r['state']=='inspected']
        if any(r['state'] in ('unreadable','remaining','excluded') and (r['end'] is None or r['end']>=(item['start'] or 1)) and (item['end'] is None or r['start'] is None or r['start']<=item['end']) for r in matching): return False
        start=item['start'] or 1; end=item['end']
        if end is None:
            eofs={r['end'] for r in rows if r['eof'] is True}
            if eofs=={None} and item['start'] is None and all(r['start'] is None for r in rows): continue
            if len(eofs)!=1 or None in eofs: return False
            end=next(iter(eofs))
        if end<start: return False
        if any(r['end'] is not None and r['end']>end for r in rows) and item['end'] is None: return False
        cursor=start
        for a,b in sorted((r['start'],r['end']) for r in rows if r['start'] is not None and r['end'] is not None):
            if a>cursor: break
            cursor=max(cursor,b+1)
        if cursor<=end: return False
    return True


def handback(obj, req, resolved=None):
    request(req); validate('Handback',obj)
    for k in ('investigation_id','task','objective','scope','disclosure'):
        if obj[k]!=req[k]: fail('$.'+k,'SCOPE_DENIED')
    if obj['coverage_mode']!=req['coverage'] or obj['baselines']!=req['scope']['baselines']: fail('$.baselines','BASELINE_MISMATCH')
    if len(set(obj['capabilities']))!=len(obj['capabilities']) or not set(req['capabilities'])<=set(obj['capabilities']): fail('$.capabilities')
    roots=unique(req['scope']['roots'],'root_id','$.scope.roots')
    evidence=unique(obj['evidence'],'id','$.evidence'); unique(obj['signals'],'id','$.signals'); unique(obj['proposals'],'local_id','$.proposals')
    limitations=[]
    for key in ('ledger','discovery','continuations'):
        for row in obj[key]:
            bounds(row,'$.'+key)
            if row['root_id'] not in roots: fail('$.'+key,'SCOPE_DENIED')
            if row['path'] is not None and any(fnmatchcase(row['path'],x) or row['path']==x.rstrip('/') or row['path'].startswith(x.rstrip('/')+'/') for x in req['scope']['exclusions']):
                if row.get('state',row.get('disposition'))!='excluded': fail('$.'+key,'SCOPE_DENIED')
    for e in evidence.values():
        s=e['source']; bounds(s,'$.evidence.source')
        if s['kind']=='file':
            if s['baseline'] not in obj['baselines'] or any(s[k] is None for k in ('path','start','end','baseline')): fail('$.evidence.source','BASELINE_MISMATCH')
            if any(fnmatchcase(s['path'],x) or s['path']==x.rstrip('/') or s['path'].startswith(x.rstrip('/')+'/') for x in req['scope']['exclusions']): fail('$.evidence.source','SCOPE_DENIED')
        elif s['resource'] is None or any(s[k] is not None for k in ('path','start','end','file_sha256')): fail('$.evidence.source')
        text=e['excerpt']; state=e['state']
        if state=='inline' and (text is None or e['persistent_id'] is not None): fail('$.evidence.excerpt')
        if state=='published' and not e['persistent_id']: fail('$.evidence.persistent_id')
        if state=='unavailable' and (text is not None or e['excerpt_sha256'] is not None): fail('$.evidence.excerpt')
        if state=='redacted' and not e['limitations']: fail('$.evidence.limitations')
        if text is not None:
            if '\r' in text or (e['excerpt_sha256'] is not None and e['excerpt_sha256']!=raw_hash(text.encode())): fail('$.evidence.excerpt_sha256')
            if e['excerpt_sha256'] is None: limitations.append('Parent must compute excerpt digest: '+e['id'])
            if state=='inline' and s['kind']=='file' and len(text.split('\n'))!=s['end']-s['start']+1: fail('$.evidence.excerpt')
        if state=='published':
            if req['source_only'] or resolved is None or not resolved(e): limitations.append('Unresolved published reference: '+e['id'])
        elif state=='staged': limitations.append('Uncommitted staged reference: '+e['id'])
        elif state in ('unavailable','redacted'): limitations.append('Unavailable exact evidence: '+e['id'])
    for signal in obj['signals']:
        refs=signal['evidence_ids']+signal['counterevidence_ids']
        if not set(refs)<=set(evidence) or len(set(signal['evidence_ids']))!=len(signal['evidence_ids']) or len(set(signal['counterevidence_ids']))!=len(signal['counterevidence_ids']): fail('$.signals.evidence_ids')
        if signal['kind']=='observation' and not signal['evidence_ids']: fail('$.signals.evidence_ids')
        if signal['kind']=='contradiction' and not (signal['evidence_ids'] and signal['counterevidence_ids']) and not signal['limitations']: fail('$.signals.counterevidence_ids')
        if signal['kind']=='negative' and (signal['negative_scope'] is None or not signal['negative_scope']['queries'] or not signal['negative_scope']['methods'] or not obj['ledger']): fail('$.signals.negative_scope')
        if signal['assurance']['independent']!='not-performed' or signal['assurance']['exactness']=='matched' or signal['assurance']['semantic_support']=='supported' or signal['assurance']['runtime']!='not-observed' or signal['assurance']['applicability']=='applicable' or signal['assurance']['authority'] in ('approved-decision','approved-requirement') and not signal['evidence_ids']: fail('$.signals.assurance','SELF_VERIFICATION')
        if signal['kind']=='contradiction' and not (set(signal['evidence_ids'])-set(signal['counterevidence_ids']) and set(signal['counterevidence_ids'])-set(signal['evidence_ids'])): limitations.append('Contradiction sides not independently identified: '+signal['id'])
        if signal['critical'] is True or signal['kind'] in ('contradiction','anomaly'):
            if not refs or any((evidence[r]['excerpt'] is None or evidence[r]['state']!='inline') and not (evidence[r]['state']=='published' and resolved is not None and resolved(evidence[r])) for r in refs): limitations.append('Critical or unresolved signal requires parent evidence: '+signal['id'])
    for p in obj['proposals']:
        if not set(p['evidence_ids'])<=set(evidence): fail('$.proposals.evidence_ids')
        if p['operation']=='create' and (p['target'] is not None or p['suggested_path'] is None): fail('$.proposals')
        if p['operation']!='create' and p['target'] is None: fail('$.proposals')
    if obj['execution']=='complete':
        if obj['coverage_status']!='satisfied' or obj['continuations']: fail('$.execution','FALSE_COMPLETION')
        if req['coverage']=='exhaustive' and (not coverage_satisfied(req,obj['ledger']) or not obj['discovery_complete'] or any(r['state'] in ('remaining','unreadable') for r in obj['ledger'])): fail('$.ledger','FALSE_COMPLETION')
    # Required items are natural-language requirements: cannot establish coverage mechanically.
    if req['required_signals'] or req['required_evidence']: limitations.append('Parent must adjudicate requested natural-language signals/evidence')
    return {'format_valid':True,'limitations':limitations,'independent_acceptance':False}


def verify_exact(evidence, root, baseline_hashes):
    """One approved root per call; baseline map comes from parent, never leaf."""
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'templates'))
    from verify_evidence import assess
    rows=[]; mapping={}
    for e in evidence:
        validate('Evidence',e)
        s=e['source']
        if e['state']!='inline' or s['kind']!='file' or s['file_sha256'] is None: continue
        local='E'+str(len(rows)+1); mapping[local]=e['id']
        rows.append({'id':local,'path':s['path'],'start':s['start'],'end':s['end'],'sha256':s['file_sha256'],'text':e['excerpt']})
    if not rows: return {'status':'unavailable','results':[]}
    result=assess(root,{'evidence':rows},{'files':baseline_hashes})
    for row in result['results']: row['id']=mapping[row['id']]
    return result


def render(obj):
    validate('Handback',obj)
    lines=['# Investigation '+obj['investigation_id'], '', f"Execution: {obj['execution']}; coverage: {obj['coverage_status']}; evidence: {obj['evidence_support']}; reasoning: {obj['reasoning']}", '', obj['conclusion'], '', '## Signals']
    for s in obj['signals']:
        lines.extend(['',f"- {s['id']} ({s['kind']}): {s['claim']}", '  Evidence: '+', '.join(s['evidence_ids'])+'; counterevidence: '+', '.join(s['counterevidence_ids'])])
        lines.append('  Tags: '+', '.join(s['tags'])+'; critical: '+str(s['critical']))
        lines.append('  Assurance: '+', '.join(k+'='+v for k,v in sorted(s['assurance'].items())))
        if s['negative_scope'] is not None:
            from knowledge_schema import canonical
            lines.append('  Negative scope: '+canonical(s['negative_scope']).decode())
        for x in [s['applicability'],s['significance'],*s['limitations']]:
            if x: lines.append('  - '+x)
    lines+=['','## Evidence']
    for e in obj['evidence']:
        s=e['source']; lines+=['',f"### {e['id']} — {e['state']}",str(s['path'] or s['resource'])+ (f":{s['start']}-{s['end']}" if s['start'] else '')]
        if e['excerpt'] is not None:
            fence='`'*max(3,1+max([len(m) for m in re.findall(r'`+',e['excerpt'])],default=0))
            lines += [fence+(e['language'] or 'text'),e['excerpt'],fence]
        from knowledge_schema import canonical
        lines.append('Source binding: '+canonical(s).decode())
        lines.append('Reference: '+str(e['persistent_id'])+'; excerpt digest: '+str(e['excerpt_sha256']))
        lines+=e['limitations']
    for title,key in [('Coverage','ledger'),('Discovery','discovery'),('Continuation','continuations'),('Incidents','incidents'),('Proposals','proposals')]:
        lines+=['','## '+title]
        for item in obj[key]:
            from knowledge_schema import canonical
            lines.append('- '+canonical(item).decode())
    return '\n'.join(lines)+'\n'


def evidence_identity(bundle_id, evidence, *, parent_verified=False, snapshot_binding=None, redaction_variant='exact'):
    """Compute a source-bound persistent ID only from a parent-checked byte binding.

    This calculates identity, not proof of authority or a persistence receipt.
    """
    validate('Evidence',evidence)
    source=evidence['source']; base=source['baseline']; text=evidence['excerpt']
    if not parent_verified or source['kind']!='file' or not base or not source['file_sha256'] or not snapshot_binding or text is None: fail('$.evidence','EVIDENCE_UNAVAILABLE')
    content_digest=raw_hash(text.encode())
    if evidence['excerpt_sha256'] not in (None,content_digest): fail('$.excerpt_sha256','DIGEST_CONFLICT')
    if redaction_variant=='exact' and evidence['state']!='inline': fail('$.state','EVIDENCE_UNAVAILABLE')
    if redaction_variant!='exact' and evidence['state']!='redacted': fail('$.state')
    from knowledge_schema import check,ID,HASH
    check(ID,bundle_id,'$.bundle_id'); check(HASH,snapshot_binding,'$.snapshot_binding')
    envelope={'bundle_id':bundle_id,'source_identity':{'repository_id':base['repository_id'],'checkout_id':base['checkout_id'],'path':source['path']},'baseline_identity':{'file_sha256':source['file_sha256'],'snapshot_binding':snapshot_binding,'baseline':base},'range':[source['start'],source['end']],'content_digest':content_digest,'redaction_variant':redaction_variant}
    return 'ev-'+digest(envelope)
