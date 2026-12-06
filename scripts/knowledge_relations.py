"""Explicit supersession and conflict adjudication. No semantic merge."""
from pathlib import Path
from knowledge_schema import validate, digest, raw_hash, fail
from knowledge_profile import PREFIX, assemble, link_target
from knowledge_bundle import MACHINE_TYPES


def validate_relations(core,records):
    byid={m[PREFIX+'concept-id']:(p,m) for p,(m,b) in records.items()}; edges={}
    for ident,(path,m) in byid.items():
        successor=m.get(PREFIX+'superseded-by')
        if successor is not None:
            validate('Ref',successor)
            if successor['bundle_id']!=core.bundle['id'] or successor['concept_id'] not in byid or successor['concept_id']==ident: fail('$.supersession','VALIDATION_FAILED')
            target=byid[successor['concept_id']][0]
            if m.get('status')!='deprecated' or m.get('superseded_by')!='/'+target or m[PREFIX+'applicability']!='superseded': fail('$.supersession','VALIDATION_FAILED')
            edges[ident]=successor['concept_id']
        conflicts=m.get(PREFIX+'conflicts',[])
        if type(conflicts) is not list or len(conflicts)>1000: fail('$.conflicts')
        for r in conflicts:
            validate('Ref',r)
            if r['bundle_id']!=core.bundle['id'] or r['concept_id']==ident or r['concept_id'] not in byid: fail('$.conflicts','VALIDATION_FAILED')
            other=byid[r['concept_id']][1]
            if {'bundle_id':core.bundle['id'],'concept_id':ident} not in other.get(PREFIX+'conflicts',[]): fail('$.conflicts','VALIDATION_FAILED')
        if conflicts and m[PREFIX+'applicability']!='conflicted': fail('$.conflicts','VALIDATION_FAILED')
    for ident in edges:
        seen=set(); current=ident
        while current in edges:
            if current in seen: fail('$.supersession','VALIDATION_FAILED')
            seen.add(current); current=edges[current]


def adjudicate(core,request,confirm=None,dry_run=False):
    validate('RelationRequest',request); gen,files=core.snapshot()
    if gen!=request['expected_generation']: fail('$.generation','GENERATION_CONFLICT')
    if request['target']['bundle_id']!=core.bundle['id'] or request['other']['bundle_id']!=core.bundle['id'] or request['target']==request['other']: fail('$.relations','SCOPE_DENIED')
    a=core.show(request['target']['concept_id']); b=core.show(request['other']['concept_id'])
    if a['digest']!=request['target_digest'] or b['digest']!=request['other_digest']: fail('$.digest','DIGEST_CONFLICT')
    ma,ba=core._parse(files[a['path']]); mb,bb=core._parse(files[b['path']]); operation=request['operation']
    if ma['type'] in MACHINE_TYPES or mb['type'] in MACHINE_TYPES: fail('$.relations','PROTECTED_CONTENT')
    if operation=='supersede':
        if ma.get(PREFIX+'conflicts') or mb[PREFIX+'applicability']=='superseded': fail('$.relations','VALIDATION_FAILED')
        ma[PREFIX+'superseded-by']=request['other']; ma['status']='deprecated'; ma['superseded_by']='/'+b['path']; ma[PREFIX+'applicability']='superseded'
        for c in ma[PREFIX+'claims']: c['assurance']['applicability']='superseded'
    else:
        for m,other in ((ma,request['other']),(mb,request['target'])):
            if m[PREFIX+'applicability']=='superseded': fail('$.relations','VALIDATION_FAILED')
            refs=m.setdefault(PREFIX+'conflicts',[])
            if operation=='conflict':
                if other not in refs: refs.append(other)
                m[PREFIX+'applicability']='conflicted'
                for c in m[PREFIX+'claims']: c['assurance']['applicability']='conflicted'
            else:
                if other not in refs: fail('$.relations','VALIDATION_FAILED')
                refs.remove(other)
                if not refs:
                    m[PREFIX+'applicability']='revalidation-required'
                    for c in m[PREFIX+'claims']: c['assurance']['applicability']='revalidation-required'
    for m in (ma,mb) if operation!='supersede' else (ma,):
        history=m.setdefault(PREFIX+'relation-history',[])
        if len(history)>=1000: fail('$.relations','LIMIT_EXCEEDED')
        history.append(request)
    updates={a['path']:assemble(ma,ba)}
    if operation!='supersede': updates[b['path']]=assemble(mb,bb)
    after=core._with_indexes(files,updates); core._validate_snapshot(after)
    plan={'schema':1,'operation':operation,'generation':gen,'bundle_id':core.bundle['id'],'request_sha256':digest(request),'files':{p:raw_hash(raw) for p,raw in updates.items()}}; token=digest(plan)
    if dry_run or confirm is None: return {'plan':plan,'confirm':token,'changed':False}
    if confirm!=token: fail('$.confirm','DIGEST_CONFLICT')
    return core._commit(gen,files,updates)
