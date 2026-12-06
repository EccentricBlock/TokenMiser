"""Explicit, scoped operator maintenance with digest-bound previews."""
from pathlib import Path
import os
import time
from knowledge_schema import validate, digest, raw_hash, canonical, decode, fail, check, ID
from knowledge_profile import PREFIX, assemble, check_protected, protected_frontmatter, link_target
from knowledge_publish import PrivateTree, unb64
from knowledge_bundle import concept_path, MACHINE_TYPES


def reconcile(core,request,confirm=None,dry_run=False):
    """Adopt only named manual prose changes with independently supplied old bytes.

    The old bytes must match the committed inventory. No unknown file adoption,
    machine record modification, trust promotion, or automatic merge.
    """
    validate('ReconcileRequest',request); j=core.journal
    with j.state.lock(j.wait):
        _,intent=j._intent()
        if intent and intent['state']=='intent': fail('$.intent','PENDING_INTENT')
        _,g=j.generation(); gen=g['generation']; inventory=g['inventory']; old={}; actual={}; changes={}
        if gen!=request['expected_generation']: fail('$.generation','GENERATION_CONFLICT')
        selected={r['path']:r for r in request['files']}
        if not selected or len(selected)!=len(request['files']) or len(selected)>10: fail('$.files','LIMIT_EXCEEDED')
        if not set(selected)<=set(inventory): fail('$.files','SCOPE_DENIED')
        for p,h in inventory.items():
            raw=j.content.read(p)
            if p not in selected:
                if raw is None or raw_hash(raw)!=h: fail('$.inventory','FOREIGN_MODIFICATION')
                old[p]=actual[p]=raw; continue
            concept_path(p); row=selected[p]; prior=unb64(row['before_base64'])
            if prior is None or raw_hash(prior)!=h or raw is None or raw_hash(raw)!=row['after_sha256'] or raw==prior: fail('$.files','DIGEST_CONFLICT')
            m,_=core._parse(prior); new,b=core._parse(raw)
            if m['type'] in MACHINE_TYPES or any(c['assurance']['independent']!='not-performed' or c['assurance']['authority'] in ('approved-decision','approved-requirement') for c in m[PREFIX+'claims']) or m.get('verified'): fail('$.files','PROTECTED_CONTENT')
            check_protected(prior,raw); old[p]=prior; actual[p]=raw; changes[p]=(prior,raw)
        core._validate_snapshot(actual)
        plan={'schema':1,'operation':'reconcile','bundle_id':core.bundle['id'],'generation':gen,'request_sha256':digest(request),'files':{p:{'before':raw_hash(b),'after':raw_hash(a)} for p,(b,a) in changes.items()}}
    token=digest(plan)
    if dry_run or confirm is None: return {'plan':plan,'confirm':token,'changed':False}
    if confirm!=token: fail('$.confirm','DIGEST_CONFLICT')
    # Journal adopts already observed after-images, retaining prior committed bytes
    # for explicit rollback. Receipt captures the approved byte digests.
    return j.apply(gen,changes,adopt=True)


def move(core,request,confirm=None,dry_run=False):
    """Move a curated concept while keeping its stable ID and prior path alias.

    Links that would change target are refused rather than silently rewritten.
    """
    validate('MoveRequest',request); gen,files=core.snapshot()
    if gen!=request['expected_generation']: fail('$.generation','GENERATION_CONFLICT')
    source=core.show(request['concept_id']); old=source['path']; new=concept_path(request['new_path'])
    if source['digest']!=request['expected_digest'] or old==new or new in files: fail('$.digest','DIGEST_CONFLICT')
    m,b=core._parse(files[old]); ident=m[PREFIX+'concept-id']
    if m['type'] in MACHINE_TYPES: fail('$.concept','PROTECTED_CONTENT')
    aliases=set(m.get(PREFIX+'path-aliases',[])); aliases.add(old)
    if new in aliases or len(aliases)>1000: fail('$.alias','DIGEST_CONFLICT')
    # Existing native links must still resolve to the same concept; prevent
    # breaking link targets or changing relative-link meanings on moves.
    import re
    for p,raw in files.items():
        if Path(p).name in ('index.md','log.md'): continue
        meta,body=core._parse(raw)
        if p!=old and (new in meta.get(PREFIX+'path-aliases',[]) or old in meta.get(PREFIX+'path-aliases',[])): fail('$.alias','DIGEST_CONFLICT')
        for target in re.findall(r'\]\(([^\s)]+)\)',body):
            if p!=old and link_target(p,target)==old: fail('$.link','PROTECTED_CONTENT')
            if p==old and link_target(old,target)!=link_target(new,target): fail('$.link','PROTECTED_CONTENT')
    m[PREFIX+'path-aliases']=sorted(aliases); core._invalidate(m)
    after=core._with_indexes(files,{old:None,new:assemble(m,b)}); core._validate_snapshot(after)
    changes={p:(files.get(p),after.get(p)) for p in set(files)|set(after) if files.get(p)!=after.get(p)}
    plan={'schema':1,'operation':'move','bundle_id':core.bundle['id'],'generation':gen,'concept_id':ident,'old_path':old,'new_path':new,'request_sha256':digest(request),'files':{p:{'before':raw_hash(a) if a is not None else None,'after':raw_hash(b) if b is not None else None} for p,(a,b) in sorted(changes.items())}}
    token=digest(plan)
    if dry_run or confirm is None: return {'plan':plan,'confirm':token,'changed':False}
    if confirm!=token: fail('$.confirm','DIGEST_CONFLICT')
    return core._commit(gen,files,{old:None,new:assemble(m,b)})


def retention(core,policy,confirm=None,dry_run=False,now=None):
    """Delete expired, explicitly owned terminal stages/journal only.

    No unresolved stages, proposals or event receipts are removed. Preview and
    confirmation bind exact bytes. Partial cleanup can be safely re-previewed.
    """
    gen,files=core.snapshot(); state=core.journal.state; now=time.time() if now is None else now
    terminal={}
    for p,raw in files.items():
        if p.startswith('publication/') and not p.endswith('/index.md'):
            m,_=core._parse(raw); terminal[m[PREFIX+'publication']['transaction_id']]=m[PREFIX+'publication']
    from knowledge_privacy import _state_files
    statefiles=_state_files(state); cleanup={}; roots=[]
    def expired(path,days):
        with state.parent(path) as (fd,name): return now-os.stat(name,dir_fd=fd,follow_symlinks=False).st_mtime>=days*86400
    for path,raw in statefiles.items():
        if not path.startswith('stages/') or not path.endswith('/manifest.json'): continue
        m=decode(raw); root=path.rsplit('/',1)[0]; ident=m['transaction_id']
        if ident not in terminal or root!='stages/'+ident or not expired(path,policy['terminal_stage_days']): continue
        allowed={path,root+'/validation.json'}|{root+'/prose/'+r['name'] for r in m['rows']}
        actual={p for p in statefiles if p.startswith(root+'/')}
        if not actual<=allowed: fail('$.stage','FOREIGN_MODIFICATION')
        cleanup.update({p:raw_hash(statefiles[p]) for p in actual}); roots.append(root)
    intent_raw,intent=core.journal._intent()
    if intent is not None and intent['state']!='intent' and expired('intent.json',policy['terminal_intent_days']):
        core.journal._validate_intent(intent); cleanup['intent.json']=raw_hash(intent_raw)
    plan={'schema':1,'operation':'retention','bundle_id':core.bundle['id'],'generation':gen,'cleanup':cleanup,'stage_roots':sorted(roots)}; token=digest(plan)
    if dry_run or confirm is None: return {'plan':plan,'confirm':token,'changed':False}
    if confirm!=token: fail('$.confirm','DIGEST_CONFLICT')
    with state.lock(core.journal.wait):
        if core.journal.generation()[1]['generation']!=gen: fail('$.generation','GENERATION_CONFLICT')
        for p,h in cleanup.items():
            raw=state.read(p)
            if raw is None or raw_hash(raw)!=h: fail('$.cleanup','DIGEST_CONFLICT')
        # Manifest last, so interrupted cleanup remains discoverable.
        for p in sorted(cleanup,key=lambda p:(p.endswith('/manifest.json'),p)):
            state.replace(p,state.read(p),None)
        for root in roots:
            for p in (root+'/prose',root):
                if state.directory_exists(p): state.rmdir(p)
    return {'changed':bool(cleanup),'generation':gen,'removed_files':len(cleanup)}


def curation_complete(core,request,*,dry_run=False):
    """Parent explicitly reviews the task summary and pending material proposals."""
    validate('CurationRequest',request); gen,files=core.snapshot()
    if gen!=request['expected_generation']: fail('$.generation','GENERATION_CONFLICT')
    task=core._event_state(files)['tasks'].get(request['task_id']); path='projects/tasks/'+request['task_id']+'/task.md'
    if not task or task['scope_id']!=core.scope['assignment_id']: fail('$.task','SCOPE_DENIED')
    raw=files[path]
    if raw_hash(raw)!=request['expected_digest']: fail('$.digest','DIGEST_CONFLICT')
    from knowledge_proposals import queue
    rows=queue(core,files,gen); state=core.journal.state
    for row in rows:
        p=decode(state.read('proposals/'+row['key']+'.json'))['proposal']
        if p['task']['task_id']==task['task_id'] and row['status'] not in ('published','rejected'): fail('$.proposal','VALIDATION_FAILED')
    from knowledge_bundle import body_json,TASK_PROSE
    m,b=core._parse(raw)
    if TASK_PROSE not in b or not b.split(TASK_PROSE,1)[1].strip(): fail('$.prose','VALIDATION_FAILED')
    last=core._event_state(files)['events'].get(task['last_event'],{}).get('receipt',{}).get('generation',0)
    publications=[core._parse(raw)[0][PREFIX+'publication'] for p,raw in files.items() if p.startswith('publication/') and not p.endswith('/index.md')]
    if not any(path in r['paths'] and r['generation']>=last for r in publications): fail('$.prose','VALIDATION_FAILED')
    task['knowledge']='current'; m[PREFIX+'task']=task
    return core._commit(gen,files,{path:assemble(m,body_json('Task mechanical state',task)+TASK_PROSE+b.split(TASK_PROSE,1)[1])},dry_run=dry_run)
