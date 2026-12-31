"""Explicit, cooperative human review records; never infer review from a role string."""
from copy import deepcopy

from knowledge_profile import PREFIX, assemble
from knowledge_schema import digest, fail, raw_hash, validate


def evidence_index(core, files):
    result={}
    for path,raw in files.items():
        if path.endswith('/index.md') or path in ('index.md','log.md') or path.endswith('/log.md'): continue
        m,_=core._parse(raw)
        if m['type']=='Evidence':
            record=m.get(PREFIX+'evidence',{})
            if record.get('exactness')=='matched' and record.get('id')==m[PREFIX+'concept-id']:
                result[record['id']]=dict(record,project_id=m[PREFIX+'project-id'])
    return result


def acceptance_review(core, files, generation, event, review, artifact=None, current_check=None):
    """Verify review bindings and the committed mandatory check ledger.

    Human identity and independence are operator attestations, not authenticated
    identities. The core checks durable evidence and actual event bindings; it
    does not execute the reviewer or prove the semantic truth of their judgement.
    """
    validate('AcceptanceReview',review)
    _review_artifact(review,artifact)
    if review['event_digest']!=digest(event) or review['expected_generation']!=generation or review['scope_id']!=event['scope_id']: fail('$.review','DIGEST_CONFLICT')
    if event['type'] not in ('task.completed','decision.recorded') or not review['independent']: fail('$.review','VALIDATION_FAILED')
    state=core._event_state(files); task=state['tasks'].get(event['task_id']); attempt=state['attempts'].get(event['attempt_id'])
    if not task or not attempt or task['scope_id']!=event['scope_id'] or task['active_attempt']!=attempt['id']: fail('$.review','SCOPE_DENIED')
    from datetime import datetime
    def dt(x): return datetime.fromisoformat(x[:-1]+'+00:00')
    if dt(review['reviewed_at'])>dt(event['observed_at']) or dt(review['reviewed_at'])<dt(attempt['started_at']): fail('$.review.reviewed_at','VALIDATION_FAILED')
    required=event['payload'].get('acceptance_evidence',event['payload'].get('approval_evidence',[]))
    if not required or set(required)!=set(review['evidence_ids']) or len(set(required))!=len(required): fail('$.review.evidence_ids','VALIDATION_FAILED')
    evidence=evidence_index(core,files)
    if not set(required)<=set(evidence): fail('$.review.evidence_ids','EVIDENCE_UNAVAILABLE')
    if any(evidence[x]['project_id']!=task['project_id'] or evidence[x]['source']['baseline'] not in attempt['baselines'] for x in required): fail('$.review.baseline','BASELINE_MISMATCH')
    if current_check is None: fail('$.review.baseline','BASELINE_MISMATCH')
    current_check([evidence[x] for x in required])
    if event['type']=='decision.recorded':
        if not event['payload']['approved']: fail('$.review','VALIDATION_FAILED')
        return False,True
    if event['payload']['acceptance']!='accepted' or event['payload']['remaining']: fail('$.review','VALIDATION_FAILED')
    # All named acceptance criteria must have a separately recorded passing check.
    # Latest chronological check wins; ties preserve committed generation order.
    latest={}; listed=set(review['validation_events'])
    if len(listed)!=len(review['validation_events']): fail('$.review.validation_events')
    for row in sorted(state['events'].values(),key=lambda r:r['receipt']['generation']):
        e=row['event']
        if e['task_id']!=task['task_id'] or e['attempt_id']!=attempt['id']: continue
        if e['type']=='validation.completed':
            for c in e['payload']['checks']: latest[c['name']]=(e['event_id'],c,e['observed_at'])
    for name in task['acceptance_criteria']:
        if name not in latest: fail('$.review.validation_events','VALIDATION_FAILED')
        eid,c,when=latest[name]
        if eid not in listed or dt(when)>dt(review['reviewed_at']) or c['outcome']!='pass' or not c['evidence_ids'] or not set(c['evidence_ids'])<=set(evidence): fail('$.review.validation_events','VALIDATION_FAILED')
        if c['baseline'] is None or c['baseline']['origin']!='parent-independent' or c['baseline'] not in attempt['baselines']: fail('$.review.baseline','BASELINE_MISMATCH')
        if any(evidence[x]['source']['baseline']!=c['baseline'] for x in c['evidence_ids']): fail('$.review.baseline','BASELINE_MISMATCH')
        current_check([evidence[x] for x in c['evidence_ids']])
    actual={x[0] for x in latest.values()}
    if not listed<=actual or not task['acceptance_criteria']: fail('$.review.validation_events','VALIDATION_FAILED')
    return True,False


def verify_claim(core, review, artifact=None, current_check=None,*,dry_run=False):
    """Explicit semantic adjudication with immutable digest-bound history."""
    validate('ClaimReview',review)
    _review_artifact(review,artifact)
    gen,files=core.snapshot()
    if review['scope_id']!=core.scope['assignment_id'] or review['target']['bundle_id']!=core.bundle['id']: fail('$.scope','SCOPE_DENIED')
    if gen!=review['expected_generation']: fail('$.generation','GENERATION_CONFLICT')
    for path,raw in files.items():
        if path.rsplit('/',1)[-1] in ('index.md','log.md'): continue
        m,body=core._parse(raw)
        if m[PREFIX+'concept-id']!=review['target']['concept_id']: continue
        if m['type'] in ('Task','Attempt','TaskEvent','Evidence','ApprovedDecision','PublicationReceipt','Redaction'): fail('$.target','PROTECTED_CONTENT')
        if raw_hash(raw)!=review['expected_digest']: fail('$.digest','DIGEST_CONFLICT')
        claim=next((c for c in m[PREFIX+'claims'] if c['id']==review['claim_id']),None)
        if claim is None or claim['text_sha256']!=review['claim_sha256']: fail('$.claim','DIGEST_CONFLICT')
        if not review['independent'] or not review['evidence_ids'] or set(review['evidence_ids'])!=set(claim['evidence_ids']): fail('$.review','VALIDATION_FAILED')
        evidence=evidence_index(core,files)
        if not set(review['evidence_ids'])<=set(evidence): fail('$.review','EVIDENCE_UNAVAILABLE')
        if any(evidence[x]['project_id']!=m[PREFIX+'project-id'] for x in review['evidence_ids']): fail('$.review','SCOPE_DENIED')
        if current_check is None: fail('$.review.baseline','BASELINE_MISMATCH')
        current_check([evidence[x] for x in review['evidence_ids']])
        history=m.setdefault(PREFIX+'verification-history',[])
        if len(history)>=1000: fail('$.history','LIMIT_EXCEEDED')
        if any(x['review_id']==review['review_id'] for x in history): fail('$.review_id','DIGEST_CONFLICT')
        history.append(deepcopy(review))
        claim['assurance']['semantic_support']='supported' if review['outcome']=='confirmed' else 'unsupported'
        claim['assurance']['independent']=review['outcome']
        # Do not promote native OKF trust, runtime, exactness, applicability or authority.
        return core._commit(gen,files,{path:assemble(m,body)},dry_run=dry_run)
    fail('$.target','NOT_FOUND')


def _review_artifact(review,artifact):
    if not review['independent'] or review['reviewer'].strip().casefold()==review['producer_identity'].strip().casefold() or not review['reviewer'].strip() or not review['producer_identity'].strip(): fail('$.review.independent','VALIDATION_FAILED')
    if not isinstance(artifact,bytes) or not artifact or len(artifact)>4*1024*1024 or raw_hash(artifact)!=review['review_sha256']: fail('$.review.artifact','DIGEST_CONFLICT')


def check_current(core, registry, records):
    """Read independently captured file bytes under currently approved checkout mapping.

    Does not prove a deployment, test execution, or semantic claim. Existing verifier
    path and line bounds are retained. The caller must attest the actual review.
    """
    from pathlib import Path
    from uuid import uuid4

    from knowledge_capture import resolve
    from knowledge_state import physical
    checkout_map={c['id']:(r['id'],c['root']) for r in registry['repositories'] for c in r['checkouts']}
    for record in records:
        source=record['source']; base=source['baseline']
        pair=checkout_map.get(base['checkout_id']) if base else None
        if not pair or pair[0]!=base['repository_id']: fail('$.review.baseline','BASELINE_MISMATCH')
        checkout=physical(pair[1],exists=True,source=True); root=physical(checkout/record['checkout_relative_root'],exists=True,source=True)
        if root!=checkout and checkout not in root.parents: fail('$.review.baseline','SCOPE_DENIED')
        req={'schema':2,'investigation_id':uuid4().hex,'objective':'Independent review source recheck','scope':{'roots':[{'root_id':'source','path':str(root)}],'exclusions':[],'scope_id':core.scope['assignment_id'],'baselines':[base]},'task':None,'coverage':'targeted','corpus':[],'capabilities':['verify'],'disclosure':'evidence','required_signals':[],'required_evidence':[],'prior_evidence':[],'source_only':False,'soft_limits':None}
        binding={'source':{'repository_id':pair[0],'checkout_id':base['checkout_id'],'checkout_root':str(checkout),'path':str(root),'files':{source['path']:source['file_sha256']}}}
        result=resolve(core,record['id'],req,binding)
        if result['state']!='available': fail('$.review.baseline','BASELINE_MISMATCH')
        # Even retained excerpts must be verified against actual current file bytes.
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'templates'))
        from verify_evidence import MAX_FILE, bounded_read, canonical_root, checked_path
        if raw_hash(bounded_read(checked_path(canonical_root(root),source['path']),MAX_FILE))!=source['file_sha256']: fail('$.review.baseline','BASELINE_MISMATCH')
