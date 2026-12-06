"""Confirmation-bound privacy correction of managed content and known derived copies.

Cooperative local operation; no physical-erasure or external-copy guarantees.
A durable cleanup marker blocks ordinary access until correction and cleanup finish.
"""
import os
from pathlib import Path
from knowledge_schema import canonical, decode, digest, raw_hash, validate, fail, safe_path, check, ID
from knowledge_profile import PREFIX, assemble
from knowledge_publish import PrivateTree

MARKER='privacy-pending.json'
LIMITATIONS=['Logical removal of selected managed payload and enumerated owned derived copies only.', 'Unknown/exported/recorder/backed-up copies and SSD/filesystem physical erasure are not covered.', 'Semantic or transformed duplicate detection is not guaranteed; operator must inspect other stores.']


def _state_files(tree):
    stack=[None]; result={}; total=0; visited=0
    while stack:
        rel=stack.pop()
        with tree.directory(rel) as fd:
            for name in sorted(os.listdir(fd)):
                path=(rel+'/' if rel else '')+name
                visited+=1
                if not safe_path(path) or visited>10000: fail('$.state','LIMIT_EXCEEDED')
                import stat
                st=os.stat(name,dir_fd=fd,follow_symlinks=False)
                if stat.S_ISDIR(st.st_mode): stack.append(path)
                else:
                    raw=PrivateTree._read(fd,name)
                    if raw is None: fail('$.state','FOREIGN_MODIFICATION')
                    total+=len(raw)
                    if total>32*1024*1024: fail('$.state','LIMIT_EXCEEDED')
                    result[path]=raw
    return result


def _plan(core, request, operation):
    validate('PrivacyRequest',request)
    if operation not in ('redact','purge'): fail('$.operation')
    gen,files=core.snapshot()
    if gen!=request['expected_generation']: fail('$.generation','GENERATION_CONFLICT')
    targets=request['targets']; wanted={r['concept_id'] for r in targets}
    if not wanted or len(wanted)!=len(targets) or any(r['bundle_id']!=core.bundle['id'] for r in targets): fail('$.targets','SCOPE_DENIED')
    updates={}; paths=set(); needles=[]; found=set(); records={}
    for p,raw in files.items():
        if Path(p).name in ('index.md','log.md'): continue
        m,b=core._parse(raw); records[p]=(m,b)
        ident=m[PREFIX+'concept-id']
        if ident not in wanted: continue
        if m['type'] in ('Task','Attempt','TaskEvent','ApprovedDecision','PublicationReceipt','Redaction'): fail('$.targets','PROTECTED_CONTENT')
        found.add(ident); paths.add(p)
        if b.strip(): needles.append(b.strip().encode())
        excerpt=m.get(PREFIX+'evidence',{}).get('excerpt')
        if excerpt: needles.append(excerpt.encode())
        # No original title, source, excerpt, metadata or reason in the tombstone.
        tomb=core._metadata(ident,'Redaction','Removed knowledge observation',project=m[PREFIX+'project-id'],**{PREFIX+'redaction':{'operation':operation,'request_sha256':digest(request)}})
        tomb[PREFIX+'classification']=m[PREFIX+'classification']
        tomb[PREFIX+'applicability']='superseded'
        updates[p]=assemble(tomb,'# Removed knowledge observation\n\nThe previous payload was removed by explicit operator privacy correction.\n')
    if found!=wanted: fail('$.targets','NOT_FOUND')
    for p,(m,b) in records.items():
        if p in paths: continue
        # Detect exact repeated bodies/excerpts and refuse a partial correction.
        if any(len(n)>=8 and (n in files[p] or n in b.encode()) for n in needles): fail('$.derived_content','PROTECTED_CONTENT')
        changed=False
        for claim in m[PREFIX+'claims']:
            if wanted.intersection(claim['evidence_ids']):
                claim['assurance'].update(exactness='redacted',applicability='revalidation-required',semantic_support='unassessed',independent='not-performed',runtime='not-observed'); changed=True
        if changed:
            core._invalidate(m); updates[p]=assemble(m,b)
    state=core.journal.state; state_files=_state_files(state); cleanup={}; stage_roots=set(); known_exports=[]
    # An explicitly confirmed correction aborts matching owned stages; never delete
    # a stage containing unrelated assigned prose. Unknown state files block correction.
    for p,raw in state_files.items():
        if p.startswith('exports/') and p.endswith('.json'):
            record=decode(raw)
            affected=sorted(set(record['files'])&paths)
            if affected: known_exports.append({'export_id':Path(p).stem,'output':record['output'],'paths':affected,'generation':record['generation']})
        elif p.startswith('stages/') and p.endswith('/manifest.json'):
            m=decode(raw); root=p.rsplit('/',1)[0]; assigned={r['path'] for r in m['rows']}
            if assigned & paths:
                if not assigned<=paths: fail('$.stage','PROTECTED_CONTENT')
                stage_roots.add(root)
        elif p.startswith('proposals/') and p.endswith('.json'):
            row=decode(raw); proposal=validate('Proposal',row['proposal']); draft=proposal['draft']
            target=draft['target']; related=(row['path'] in paths or bool(wanted.intersection(draft['evidence_ids'])) or bool(target and target['concept_id'] in wanted))
            if related: cleanup[p]=raw_hash(raw)
    for root in stage_roots:
        manifest=decode(state_files[root+'/manifest.json']); approved={root+'/manifest.json',root+'/validation.json'}|{root+'/prose/'+r['name'] for r in manifest['rows']}
        actual={p for p in state_files if p.startswith(root+'/')}
        if not actual<=approved: fail('$.stage','FOREIGN_MODIFICATION')
        cleanup.update({p:raw_hash(state_files[p]) for p in actual})
    for p,raw in state_files.items():
        if p in cleanup or p in ('intent.json','generation.json','owner.json'): continue
        if any(len(n)>=8 and (n in raw or n.decode('utf-8').encode('unicode_escape') in raw) for n in needles): fail('$.derived_content','PROTECTED_CONTENT')
    after=core._with_indexes(files,updates); core._validate_snapshot(after)
    changes={p:(files.get(p),v) for p,v in after.items() if files.get(p)!=v}
    if len(changes)>100: fail('$.changes','LIMIT_EXCEEDED')
    plan={'schema':1,'operation':operation,'request_sha256':digest(request),'bundle_id':core.bundle['id'],'generation':gen,'changes':{p:{'before':raw_hash(b) if b is not None else None,'after':raw_hash(a)} for p,(b,a) in changes.items()},'cleanup':cleanup,'stage_roots':sorted(stage_roots),'known_external_exports':known_exports,'limitations':LIMITATIONS}
    return plan,changes


def correct(core, request, operation, confirm=None, *, dry_run=False, inject=lambda _:None):
    """Call under exclusive registry coordination. Preview is read-only."""
    validate('PrivacyRequest',request)
    state=core.journal.state; raw=state.read(MARKER)
    if raw is None:
        plan,changes=_plan(core,request,operation); token=digest(plan)
        if dry_run or confirm is None: return {'plan':plan,'confirm':token,'changed':False}
        if confirm!=token: fail('$.confirm','DIGEST_CONFLICT')
        raw=canonical(plan); state.replace(MARKER,None,raw); inject('privacy-marker')
        core.journal.apply(plan['generation'],changes,inject=inject)
    else:
        plan=decode(raw); token=digest(plan)
        if plan['operation']!=operation or plan['request_sha256']!=digest(request): fail('$.privacy','PENDING_INTENT')
        if dry_run or confirm is None: return {'plan':plan,'confirm':token,'changed':False,'pending':True}
        if confirm!=token: fail('$.confirm','DIGEST_CONFLICT')
        _,intent=core.journal._intent(); generation=core.journal.generation()[1]['generation']
        if intent and intent['state']=='intent':
            _,_,entries,_=core.journal._validate_intent(intent)
            actual={p:{'before':raw_hash(b) if b is not None else None,'after':raw_hash(a) if a is not None else None} for p,b,a in entries}
            if actual!=plan['changes']: fail('$.privacy','FOREIGN_MODIFICATION')
            core.journal.recover('forward',inject=inject,expected_transaction=intent['id'])
        elif generation==plan['generation']:
            # Crash before the intent: recompute exact plan, ignoring its marker.
            recomputed,changes=_plan(core,request,operation)
            if recomputed!=plan: fail('$.privacy','FOREIGN_MODIFICATION')
            core.journal.apply(plan['generation'],changes,inject=inject)
    # Commit must be durable and all effects must still match the approved plan.
    with state.lock(core.journal.wait):
        intent_raw,intent=core.journal._intent()
        if intent and intent['state']=='intent': fail('$.privacy','PENDING_INTENT')
        if core.journal.generation()[1]['generation']!=plan['generation']+1: fail('$.privacy','FOREIGN_MODIFICATION')
        for p,row in plan['changes'].items():
            if raw_hash(core.journal.content.read(p) or b'')!=row['after']: fail('$.privacy','FOREIGN_MODIFICATION')
        # Check every remaining copy before deleting anything else.
        for p,h in plan['cleanup'].items():
            actual=state.read(p)
            if actual is not None and raw_hash(actual)!=h: fail('$.privacy','FOREIGN_MODIFICATION')
        for p,h in sorted(plan['cleanup'].items(),key=lambda row:(row[0].endswith('/manifest.json'),row[0])):
            actual=state.read(p)
            if actual is not None: state.replace(p,actual,None); inject('privacy-cleanup:'+p)
        for root in plan['stage_roots']:
            for p in (root+'/prose',root):
                if state.directory_exists(p): state.rmdir(p)
        # The terminal journal contains the removed before-image; remove only
        # after durable commit and verified cleanup. Event receipts live in content.
        if intent_raw is not None: state.replace('intent.json',intent_raw,None); inject('privacy-journal')
        state.replace(MARKER,raw,None)
    return {'changed':True,'generation':plan['generation']+1,'removed_derived_files':len(plan['cleanup']),'known_external_exports':plan['known_external_exports'],'logical_only':True,'limitations':LIMITATIONS}
