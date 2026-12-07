"""Independent, scope-bound evidence capture and resolution for BundleCore fixtures."""
from collections import defaultdict
from copy import deepcopy
from fnmatch import fnmatchcase
from pathlib import Path
from knowledge_evidence import handback, verify_exact, evidence_identity
from knowledge_profile import PREFIX, assemble
from knowledge_schema import canonical, digest, raw_hash, fail, validate, check, HASH, PATH, ID
from knowledge_state import physical, excluded_path


def _approved_binding(scope,request,bindings,baseline,path):
    """A parent-provided binding, not a leaf-provided hash, is required."""
    if baseline is None: fail('$.baseline','BASELINE_MISMATCH')
    if baseline['repository_id'] not in scope['repository_ids'] or baseline['checkout_id'] not in scope['checkout_ids']: fail('$.baseline','SCOPE_DENIED')
    if baseline['origin']!='parent-independent': fail('$.baseline','BASELINE_MISMATCH')
    match=[]
    for root in request['scope']['roots']:
        binding=bindings.get(root['root_id'])
        if binding is None: continue
        if set(binding)!={'repository_id','checkout_id','checkout_root','path','files'}: fail('$.binding')
        if binding['repository_id']!=baseline['repository_id'] or binding['checkout_id']!=baseline['checkout_id']: continue
        if binding['path']!=root['path']: fail('$.binding','SCOPE_DENIED')
        p=physical(binding['path'],exists=True,source=True)
        checkout=physical(binding['checkout_root'],exists=True,source=True)
        if not (p==checkout or checkout in p.parents): fail('$.root','SCOPE_DENIED')
        if not any(p==Path(r) or Path(r) in p.parents for r in scope['source_roots']): fail('$.root','SCOPE_DENIED')
        if path not in binding['files']: continue
        if excluded_path(p/path,[checkout,p,*scope['source_roots']],scope['exclusions']) or excluded_path(p/path,[p],request['scope']['exclusions']): fail('$.path','SCOPE_DENIED')
        check(HASH,binding['files'][path],'$.binding.files')
        match.append((root['root_id'],binding))
    if len(match)!=1: fail('$.binding','AMBIGUOUS_MAPPING' if match else 'BASELINE_MISMATCH')
    return match[0]


def ingest(core,request,response,bindings,*,content_reviewed=False,persist_exact_excerpts=False,repository_projects=None,dry_run=False):
    """Verify inline observations separately; commit evidence only on approved input.

    Proposal drafting remains separate from independent evidence and task acceptance.
    This offline integration does not accept unknown/restricted classification or
    external/runtime observations as exact file evidence.
    """
    if not content_reviewed: fail('$.review','VALIDATION_FAILED')
    from knowledge_evidence import request as validate_request
    validate_request(request)
    if request['scope']['scope_id']!=core.scope['assignment_id']: fail('$.scope','SCOPE_DENIED')
    if core.scope.get('primary_evidence_only'): fail('$.scope','SCOPE_DENIED')
    validate('Handback',response)
    if len(response['signals'])>core.limits['handback_signals']: fail('$.signals','LIMIT_EXCEEDED')
    gen,files=core.snapshot(); updates={}; mapped={}; grouped=defaultdict(list); binding_map={}
    taskref=request['task']; task=None
    if taskref is not None:
        task=core._event_state(files)['tasks'].get(taskref['task_id'])
        if not task or task['scope_id']!=core.scope['assignment_id'] or (taskref['attempt_id'] is not None and taskref['attempt_id'] not in task['attempts']): fail('$.task','SCOPE_DENIED')
    def resolved(e):
        ident=e['persistent_id']
        if request['source_only'] or ident is None: return False
        try:
            found=resolve(core,ident,request,bindings)
            if found['state']!='available' or found['source']!=e['source'] or (e['excerpt'] is not None and e['excerpt']!=found['excerpt']): return False
            if e['excerpt_sha256'] is not None and raw_hash(found['excerpt'].encode())!=e['excerpt_sha256']: return False
            mapped[e['id']]=ident; return True
        except Exception as exc:
            from knowledge_schema import ContractError
            if not isinstance(exc,(ContractError,OSError)): raise
            return False
    result=handback(response,request,resolved=resolved); limitations=list(result['limitations'])
    for e in response['evidence']:
        source=e['source']
        if e['id'] in mapped: continue
        if e['state']!='inline' or source['kind']!='file' or source['file_sha256'] is None:
            limitations.append('No independent exact persistent binding: '+e['id']); continue
        rid,binding=_approved_binding(core.scope,request,bindings,source['baseline'],source['path'])
        grouped[rid].append(e); binding_map[rid]=binding
    for rid,rows in grouped.items():
        binding=binding_map[rid]; verified=verify_exact(rows,binding['path'],binding['files']); status={r['id']:r['status'] for r in verified['results']}
        for e in rows:
            if status.get(e['id'])!='match': limitations.append('Exact evidence unavailable: '+e['id']); continue
            # Bind one file independently; unrelated baseline inventory changes
            # do not alter this evidence identity.
            snapshot_binding=digest({'repository_id':binding['repository_id'],'checkout_id':binding['checkout_id'],'path':(Path(binding['path']).relative_to(binding['checkout_root'])/e['source']['path']).as_posix(),'sha256':binding['files'][e['source']['path']]})
            ident=evidence_identity(core.bundle['id'],e,parent_verified=True,snapshot_binding=snapshot_binding)
            record={'id':ident,'source':e['source'],'excerpt_sha256':raw_hash(e['excerpt'].encode()),'excerpt':e['excerpt'] if persist_exact_excerpts else None,'binding':snapshot_binding,'checkout_relative_root':Path(binding['path']).relative_to(binding['checkout_root']).as_posix(),'exactness':'matched','applicability':'unknown'}
            project=(repository_projects or {}).get(binding['repository_id'],core.project)
            if task is not None and project!=task['project_id']: fail('$.project','SCOPE_DENIED')
            path='evidence/'+ident+'.md'; meta=core._metadata(ident,'Evidence','Historical source observation',project=project,**{PREFIX+'evidence':record})
            body='# Historical source observation\n\nExact bytes were independently compared with the parent-provided baseline; semantic support and current applicability are not established.\n'
            raw=assemble(meta,body)
            if path in files:
                old,_=core._parse(files[path])
                if old['type']=='Redaction': limitations.append('Previously removed evidence: '+e['id']); continue
                previous=old[PREFIX+'evidence']
                # Different retention preferences must not silently change immutable content.
                if {k:v for k,v in previous.items() if k!='excerpt'}!={k:v for k,v in record.items() if k!='excerpt'}: fail('$.evidence','DIGEST_CONFLICT')
            else: updates[path]=raw
            mapped[e['id']]=ident
    committed=core._commit(gen,files,updates,dry_run=dry_run) if updates else {'generation':gen,'changed':False}
    # Deterministic parent-approved draft ingestion. No model calls; exact
    # duplicates are idempotent. Unbound drafts remain explicitly unavailable.
    queued=[]
    if dry_run: return {'mapped':mapped,'generation':gen,'knowledge':'pending','changed':False,'limitations':limitations,'proposal_drafts':response['proposals'],'queued_proposals':[],'dry_run':True,'planned_evidence_files':sorted(updates)}
    for draft in response['proposals']:
        if task is None or any(x not in mapped for x in draft['evidence_ids']):
            limitations.append('Draft requires admitted task and resolved evidence: '+draft['local_id']); continue
        if draft['operation'] not in ('create','update'):
            limitations.append('Draft requires explicit operator relation/invalidation review: '+draft['local_id']); continue
        d=deepcopy(draft); d['evidence_ids']=[mapped[x] for x in draft['evidence_ids']]
        if d['classification'] not in ('public','internal'):
            limitations.append('Draft classification denied: '+d['local_id']); continue
        expected=None
        if d['target'] is not None:
            if d['target']['bundle_id']!=core.bundle['id']: fail('$.proposal','SCOPE_DENIED')
            expected=core.show(d['target']['concept_id'])['digest']
        proposal={'schema':1,'proposal_id':'prop-'+digest({'scope':core.scope['assignment_id'],'investigation':request['investigation_id'],'local_id':d['local_id']}),'event_id':None,'task':taskref,'scope_id':core.scope['assignment_id'],'bundle_id':core.bundle['id'],'producer_invocation':None,'draft':d,'expected_digest':expected,'expected_generation':committed['generation'],'status':'pending'}
        from knowledge_schema import ContractError
        try: queued.append(core.propose(proposal))
        except ContractError as exc: limitations.append('Draft not queued: '+d['local_id']+' ('+exc.code+')')
    return {'mapped':mapped,'generation':committed['generation'],'knowledge':'pending','changed':bool(updates) or any(not x['deduplicated'] for x in queued),'limitations':limitations,'independent_acceptance':False,'proposal_drafts':response['proposals'],'queued_proposals':queued}


def resolve(core,ident,request,bindings):
    check(ID,ident,'$.id')
    if request['scope']['scope_id']!=core.scope['assignment_id'] or request['source_only'] or core.scope['source_only']: fail('$.scope','SCOPE_DENIED')
    gen,files=core.snapshot(); path='evidence/'+ident+'.md'; raw=files.get(path)
    if raw is None: fail('$.evidence','NOT_FOUND')
    meta,_=core._parse(raw)
    if not core._visible(meta): fail('$.evidence','NOT_FOUND')
    if meta['type']=='Redaction': return {'state':'redacted','generation':gen,'source':None,'excerpt':None,'historical':True}
    record=meta[PREFIX+'evidence']; source=record['source']
    if record['id']!=ident or meta[PREFIX+'concept-id']!=ident: fail('$.evidence','DIGEST_CONFLICT')
    _,binding=_approved_binding(core.scope,request,bindings,source['baseline'],source['path'])
    if Path(binding['path']).relative_to(binding['checkout_root']).as_posix()!=record['checkout_relative_root']: fail('$.root','SCOPE_DENIED')
    if binding['files'][source['path']]!=source['file_sha256']: return {'state':'stale','generation':gen,'source':source,'excerpt':None}
    # Retained bytes are a historical observation, not current applicability.
    excerpt=record['excerpt']
    if excerpt is not None:
        if raw_hash(excerpt.encode())!=record['excerpt_sha256']: fail('$.evidence','DIGEST_CONFLICT')
        return {'state':'available','generation':gen,'source':source,'excerpt':excerpt,'applicability':'unknown','historical':True}
    # Reference-only evidence is resolvable only from identical authorised bytes.
    import sys,io
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'templates'))
    from verify_evidence import checked_path, bounded_read, canonical_root, MAX_FILE
    try:
        root=canonical_root(binding['path']); p=checked_path(root,source['path']); raw=bounded_read(p,MAX_FILE)
        if raw_hash(raw)!=source['file_sha256']: return {'state':'stale','generation':gen,'source':source,'excerpt':None}
        lines=[]
        for n,line in enumerate(io.BytesIO(raw),1):
            if n>source['end']: break
            if n>=source['start']:
                if line.endswith(b'\r\n'): line=line[:-2]
                elif line.endswith(b'\n'): line=line[:-1]
                if b'\r' in line or b'\x00' in line: fail('$.evidence','EVIDENCE_UNAVAILABLE')
                lines.append(line.decode('utf-8'))
        excerpt='\n'.join(lines)
        if len(lines)!=source['end']-source['start']+1 or raw_hash(excerpt.encode())!=record['excerpt_sha256']: fail('$.evidence','DIGEST_CONFLICT')
    except (OSError,UnicodeError): return {'state':'unavailable','generation':gen,'source':source,'excerpt':None}
    return {'state':'available','generation':gen,'source':source,'excerpt':excerpt,'applicability':'unknown','historical':True}
