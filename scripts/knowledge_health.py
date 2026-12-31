"""Read-only health and all-or-nothing export of a committed bundle snapshot.

Internal API: requires an authorised BundleCore and its audited native validator.
Synthetic tests do not establish upstream compatibility or semantic correctness.
"""
from collections import defaultdict
import os
from pathlib import Path

from knowledge_profile import PREFIX
from knowledge_publish import PrivateTree
from knowledge_schema import ContractError, fail, raw_hash, safe_path
from knowledge_state import overlap, physical


def inspect(core, observed=None):
    """Return deterministic candidate findings, without repairing or adopting files."""
    findings = []
    marker=core.journal.state.read('privacy-pending.json')
    if marker is not None: return {'generation':core.journal.generation()[1]['generation'],'findings':[{'code':'PRIVACY_CLEANUP_PENDING'}],'limitations':['Explicit confirmed privacy recovery is required.']}
    try: gen,files=core.snapshot()
    except ContractError as exc:
        if exc.code not in ('FOREIGN_MODIFICATION','PENDING_INTENT'): raise
        _,record=core.journal.generation(); gen=record['generation']
        findings.append({'code':exc.code})
        if exc.code=='FOREIGN_MODIFICATION':
            for path,wanted in record['inventory'].items():
                raw=core.journal.content.read(path)
                if raw is None or raw_hash(raw)!=wanted: findings.append({'code':'MANAGED_DIGEST_DRIFT','path':path})
        return {'generation':gen,'findings':findings,'limitations':['No content is adopted or repaired.']}
    try: core._validate_snapshot(files)
    except ContractError as exc: findings.append({'code':exc.code,'field':exc.field})
    records = {}
    resources = defaultdict(list)
    ids = set()
    for path, raw in sorted(files.items()):
        if Path(path).name in ('index.md', 'log.md'):
            continue
        meta, _ = core._parse(raw)
        ident = meta[PREFIX+'concept-id']
        if ident in ids:
            findings.append({'code':'DUPLICATE_ID','path':path})
        ids.add(ident)
        records[path] = meta
        resource = meta[PREFIX+'resource-id']
        if resource is not None:
            resources[resource].append(path)
        for parent in Path(path).parents:
            index = 'index.md' if parent == Path('.') else (parent/'index.md').as_posix()
            if index not in files:
                findings.append({'code':'MISSING_INDEX','path':index})
    for paths in resources.values():
        if len(paths)>1:
            findings.append({'code':'RESOURCE_OVERLAP_CANDIDATE','paths':sorted(paths)})
    from knowledge_profile import dependency_applicability
    for path, meta in records.items():
        state=dependency_applicability(meta, observed or {})
        if state in ('unknown','revalidation-required','conflicted'):
            finding={'code':'APPLICABILITY_'+state.upper().replace('-','_'),'path':path}
            if state=='unknown': finding.update(severity='warning',resolution='No current applicability established; retain unknown until parent checks dependencies and relevance.')
            elif state=='revalidation-required': finding.update(resolution='Recheck current authorised dependencies and meaning before reuse; doctor does not perform semantic verification.')
            findings.append(finding)
        for ref in meta[PREFIX+'related']:
            if ref['bundle_id']==core.bundle['id'] and ref['concept_id'] not in ids:
                findings.append({'code':'UNRESOLVED_REFERENCE','path':path})
        if meta.get(PREFIX+'conflicts'): findings.append({'code':'EXPLICIT_CONFLICT','path':path})
        if meta.get(PREFIX+'superseded-by'): findings.append({'code':'SUPERSEDED_CONCEPT','path':path})
        if meta['type']=='Task':
            task=meta.get(PREFIX+'task',{})
            if task.get('execution') in ('active','blocked','interrupted'):
                findings.append({'code':'INCOMPLETE_TASK','path':path})
            if task.get('knowledge')!='current':
                findings.append({'code':'KNOWLEDGE_PENDING','path':path,'severity':'warning','knowledge':task.get('knowledge'),'acceptance':task.get('acceptance'),'resolution':'Review and publish current task prose, resolve outstanding proposals, then run explicit curation. Acceptance is separate.'})
    # Never classify arbitrary files as managed content. Names are operator-only.
    owned=set(files)
    stack=[None]; visited=0
    while stack:
        directory=stack.pop()
        with core.journal.content.directory(directory) as fd:
            for name in sorted(os.listdir(fd)):
                visited+=1
                if visited>10000: fail('$.scan','LIMIT_EXCEEDED')
                p=(directory+'/' if directory else '')+name
                if not safe_path(p):
                    findings.append({'code':'UNSAFE_ENTRY'}); continue
                import stat
                st=os.stat(name,dir_fd=fd,follow_symlinks=False)
                if stat.S_ISDIR(st.st_mode):
                    # Only visit directories implied by the committed inventory.
                    if any(x.startswith(p+'/') for x in owned): stack.append(p)
                    else: findings.append({'code':'FOREIGN_DIRECTORY','path':p})
                elif p not in owned: findings.append({'code':'FOREIGN_ENTRY','path':p})
    return {'generation':gen,'findings':findings,'limitations':['Deterministic candidates only; no semantic conflict adjudication.']}


def export(core, output, *, approved=False, classification_ceiling='internal',dry_run=False):
    """Export a complete approved snapshot; refuse rather than silently omit content.

    No state, journals or proposal drafts are copied. Output must be new and its
    parent must exist. Incomplete output after I/O failure is never called success.
    """
    if not approved and not dry_run: fail('$.approval','VALIDATION_FAILED')
    ranks={'public':0,'internal':1}
    if classification_ceiling not in ranks or ranks[classification_ceiling]>ranks.get(core.scope['classification_ceiling'],-1): fail('$.classification','CLASSIFICATION_DENIED')
    p=physical(output); parent=physical(p.parent,exists=True)
    if any(overlap(p,x) for x in (core.journal.content.root,core.journal.state.root,*core.scope['source_roots'])): fail('$.output','SCOPE_DENIED')
    gen, files=core.snapshot()
    if not files: fail('$.bundle','NOT_FOUND')
    records=core._validate_snapshot(files)
    if ranks.get(core.bundle['classification'],99)>ranks[classification_ceiling]: fail('$.classification','CLASSIFICATION_DENIED')
    for _,(meta,_) in records.items():
        if ranks.get(meta[PREFIX+'classification'],99)>ranks[classification_ceiling]: fail('$.classification','CLASSIFICATION_DENIED')
    if p.exists() or p.is_symlink(): raise FileExistsError(str(p))
    if dry_run: return {'generation':gen,'files':{p:raw_hash(raw) for p,raw in files.items()},'changed':False,'dry_run':True}
    # Descriptor-relative exclusive creation: no overwrite or adoption.
    tree=PrivateTree(parent)
    with tree.directory() as fd:
        os.mkdir(p.name,0o700,dir_fd=fd); os.fsync(fd)
    target=PrivateTree(p)
    for path,raw in sorted(files.items()):
        for d in reversed(Path(path).parents):
            if d!=Path('.') and not target.directory_exists(d.as_posix()): target.mkdir(d.as_posix())
        target.replace(path,None,raw)
    for path,raw in files.items():
        if target.read(path)!=raw: fail('$.output','DIGEST_CONFLICT')
    # Revalidate exported bytes using the same native validator.
    core._validate_snapshot({p:target.read(p) for p in files})
    cross={ (ref['bundle_id'],ref['concept_id']) for m,_ in records.values() for ref in m[PREFIX+'related'] if ref['bundle_id']!=core.bundle['id'] }
    return {'generation':gen,'files':{p:raw_hash(raw) for p,raw in files.items()},'unresolved_cross_bundle_count':len(cross),'limitations':['External copies and sensitive prose require independent operator review.']}
