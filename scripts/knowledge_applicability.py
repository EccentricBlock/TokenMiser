"""Material-reuse dependency checks; do not refresh semantic or deployment authority."""
from pathlib import Path
from fnmatch import fnmatchcase
from knowledge_schema import raw_hash, safe_path, fail
from knowledge_profile import PREFIX, dependency_applicability
from knowledge_state import excluded_path


def assess_current(core,registry,raw,generation):
    meta,_=core._parse(raw); observed={}; limits=[]; gen,files=core.snapshot()
    if gen!=generation: fail('$.generation','GENERATION_CONFLICT')
    checkouts={c['id']:(r['id'],c['root']) for r in registry['repositories'] for c in r['checkouts']}
    ids={}
    for p,b in files.items():
        if Path(p).name not in ('index.md','log.md'):
            m,_=core._parse(b); ids[m[PREFIX+'concept-id']]=raw_hash(b)
    for d in meta[PREFIX+'dependencies']:
        kind,ident=d['kind'],d['identity']; current=None
        if kind=='concept':
            key=ident.removeprefix(core.bundle['id']+'/')
            if key in ids: current=(ids[key],None)
        elif kind=='file':
            parts=ident.split('/',2)
            if len(parts)==3:
                repo,checkout,rel=parts; row=checkouts.get(checkout)
                if row and row[0]==repo and repo in core.scope['repository_ids'] and checkout in core.scope['checkout_ids'] and safe_path(rel):
                    path=Path(row[1])/rel
                    if any(path==Path(r) or Path(r) in path.parents for r in core.scope['source_roots']) and not excluded_path(path,[row[1],*core.scope['source_roots']],core.scope['exclusions']):
                        import sys
                        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'templates'))
                        from verify_evidence import bounded_read,checked_path,canonical_root,MAX_FILE
                        try: current=(raw_hash(bounded_read(checked_path(canonical_root(row[1]),rel),MAX_FILE)),None)
                        except (OSError,ValueError): pass
        if current is not None: observed[(kind,ident)]=current
        else: limits.append('Dependency not independently resolved: '+kind)
    # Matching file/concept bytes cannot establish environment or interpretation.
    state=dependency_applicability(meta,observed)
    return {'applicability':state,'dependency_limitations':sorted(set(limits)), 'assurance_summary':'historical-independent-review-recorded' if meta.get(PREFIX+'verification-history') else 'parent-review-required'}
