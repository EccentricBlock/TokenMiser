"""Derive durable proposal status from committed publication and exact staged bytes."""
import os

from knowledge_profile import PREFIX
from knowledge_publish import PrivateTree
from knowledge_schema import canonical, decode, digest, fail, raw_hash, validate


def queue(core, files=None, generation=None):
    if files is None: generation,files=core.snapshot()
    published={}
    for path,raw in files.items():
        if not path.startswith('publication/') or path.endswith('/index.md'): continue
        meta,_=core._parse(raw)
        if meta['type']!='PublicationReceipt': fail('$.publication','FOREIGN_MODIFICATION')
        record=meta[PREFIX+'publication']
        for ident in record['proposal_ids']: published[ident]=record['transaction_id']
    rows={}; state=core.journal.state
    try:
        with state.directory('proposals') as fd:
            names=os.listdir(fd)
            if len(names)>1000: fail('$.proposals','LIMIT_EXCEEDED')
            for name in sorted(names):
                raw=PrivateTree._read(fd,name); row=decode(raw); p=validate('Proposal',row['proposal'])
                if name!=row['key']+'.json' or p['proposal_id'] in rows: fail('$.proposal','FOREIGN_MODIFICATION')
                if p['scope_id']!=core.scope['assignment_id']: continue
                ident=p['proposal_id']; status='published' if ident in published else p['status']
                if status=='pending' and p['expected_generation']!=generation: status='conflicted'
                rows[ident]={'proposal_id':ident,'status':status,'key':row['key'],'path':row['path'],'proposal_sha256':raw_hash(raw),'transaction_id':published.get(ident)}
    except FileNotFoundError: pass
    try:
        with state.directory('stages') as fd:
            names=os.listdir(fd)
            if len(names)>1000: fail('$.stages','LIMIT_EXCEEDED')
            for name in sorted(names):
                raw=state.read('stages/'+name+'/manifest.json')
                if raw is None: continue # incomplete staging has no approved manifest
                m=decode(raw)
                if m['scope_id']!=core.scope['assignment_id'] or m['generation']!=generation: continue
                vraw=state.read('stages/'+name+'/validation.json'); valid=False
                if vraw is not None:
                    v=decode(vraw)
                    try:
                        _,_,_,_,changes=core._staged(name)
                        valid=v['manifest_sha256']==digest(m) and v['files']=={p:raw_hash(r) for p,r in changes.items()}
                    except Exception as e:
                        from knowledge_schema import ContractError
                        if not isinstance(e,(ContractError,OSError)): raise
                for ident in m['proposal_ids']:
                    if ident in rows and rows[ident]['status'] in ('pending','staged','validated'):
                        if rows[ident]['status']=='validated' and not valid: continue
                        rows[ident].update(status='validated' if valid else 'staged',transaction_id=name)
    except FileNotFoundError: pass
    return sorted(rows.values(),key=lambda r:r['proposal_id'])


def disposition(core, request,*,dry_run=False):
    validate('ProposalDisposition',request)
    gen,files=core.snapshot()
    if gen!=request['expected_generation']: fail('$.generation','GENERATION_CONFLICT')
    row=next((r for r in queue(core,files,gen) if r['proposal_id']==request['proposal_id']),None)
    if row is None: fail('$.proposal','NOT_FOUND')
    if row['status']=='published': fail('$.proposal','PROTECTED_CONTENT')
    state=core.journal.state; path='proposals/'+row['key']+'.json'
    with state.lock(core.journal.wait):
        if core.journal.generation()[1]['generation']!=gen: fail('$.generation','GENERATION_CONFLICT')
        raw=state.read(path)
        if raw_hash(raw)!=request['expected_digest']: fail('$.digest','DIGEST_CONFLICT')
        obj=decode(raw); proposal=obj['proposal']
        if request['status']=='pending' and proposal['expected_generation']!=gen:
            # Rebase only generation drift, never a changed target. A changed
            # target needs a new parent-approved draft and review.
            actual=files.get(obj['path'])
            if (raw_hash(actual) if actual is not None else None)!=proposal['expected_digest']: fail('$.target','DIGEST_CONFLICT')
            history=obj.setdefault('generation_history',[])
            if len(history)>=1000: fail('$.proposal','LIMIT_EXCEEDED')
            history.append({'previous':proposal['expected_generation'],'current':gen,'disposition_sha256':digest(request)})
            proposal['expected_generation']=gen
        proposal['status']=request['status']
        after=canonical(obj)
        if not dry_run: state.replace(path,raw,after)
    return {'proposal_id':row['proposal_id'],'status':request['status'],'changed':not dry_run and raw!=after}
