"""Policy and registry planning; persistent operator operations live in knowledge_registry."""
from copy import deepcopy
from fnmatch import fnmatchcase
import os
from pathlib import Path
import stat
import warnings

from knowledge_schema import digest, fail, validate

DEFAULT_LIMITS=dict(concept_bytes=262144,request_bytes=4194304,snapshot_bytes=33554432,candidates=50,link_depth=3,batch_files=10,lock_wait_ms=5000,scan_files=10000,json_depth=32,yaml_depth=32,handback_signals=1000)

def defaults(content):
    return dict(schema=1,enabled=False,content_root=str(content),access_mode='cooperative',limits=deepcopy(DEFAULT_LIMITS),policy=dict(allowed_classifications=['public','internal'],persist_exact_excerpts=False,optional_trace_refs=False,curation='material-checkpoints',terminal_stage_days=7,terminal_intent_days=30),harnesses=[])

class KnowledgePermissionWarning(UserWarning):
    """Advisory permission finding, never a grant of scope or host isolation."""
    def __init__(self, code, message):
        super().__init__(message)
        self.code=code


def warn_umask():
    # Linux exposes the current process mask without changing this process's
    # umask (os.umask is process-global and unsafe for a read-only probe).
    try:
        line=next(x for x in Path('/proc/self/status').read_text().splitlines() if x.startswith('Umask:'))
        mask=int(line.split()[1],8)
    except (OSError, StopIteration, ValueError, IndexError):
        return
    if mask&0o022!=0o022:
        exposed = ', '.join(name for bit, name in ((0o020, 'group write'), (0o002, 'other write')) if not mask & bit)
        warnings.warn(KnowledgePermissionWarning('INSECURE_UMASK',
            f'Current process umask {mask:04o} permits {exposed}. '
            f'Ordinary new files requested as 0666 may be {0o666 & ~mask:04o}; directories requested as 0777 may be {0o777 & ~mask:04o} (ACLs and explicit modes can differ). '
            'Check in the launching shell with `umask`; run `umask 0022` to remove group/other write, or `umask 0027` to also remove all other-user access, or `umask 0077` for private defaults. '
            'Then rerun the command from that shell. For persistence, review the appropriate shell startup or service UMask setting and restart that process; changing a login default does not change a running process. '
            'This does not repair existing files; inspect their modes separately. Advisory only: TokenMiser does not change the umask, and managed storage still requires private modes.'), stacklevel=1)


def physical(path, *, exists=False, source=False):
    """Validate physical roots; shared source permissions are advisory only.

    Managed state and export paths retain their existing strict policy. Source
    paths must still be physical and owned by the current user or root.
    """
    p=Path(path)
    if not p.is_absolute() or p==Path('/') or '..' in p.parts: fail('$.root','SCOPE_DENIED')
    for item in [*reversed(p.parents),p]:
        try: st=item.lstat()
        except FileNotFoundError:
            if exists: fail('$.root','NOT_FOUND')
            continue
        if not stat.S_ISDIR(st.st_mode) or st.st_uid not in (0,os.getuid()): fail('$.root','SCOPE_DENIED')
        if st.st_mode&0o022 and not(item!=p and st.st_uid==0 and st.st_mode&stat.S_ISVTX):
            if not source or st.st_uid!=os.getuid(): fail('$.root','SCOPE_DENIED')
            warnings.warn(KnowledgePermissionWarning('WRITABLE_SOURCE_PATH',f'Source path {item} has mode {stat.S_IMODE(st.st_mode):04o}; group/other writers may change evidence. Inspect ownership and mode with stat or ls -ld; if sharing is unintended, an authorised owner may remove group/other write on that specific directory (chmod go-w -- PATH). Do not recursively change shared trees; a umask change affects only newly created paths.'), stacklevel=1)
    return p

def overlap(a,b):
    a,b=Path(a),Path(b)
    return a==b or a in b.parents or b in a.parents

def excluded_path(path, roots, patterns):
    """Evaluate exclusions relative to all approved containing roots, not only
    the leaf-selected subdirectory. A nested read cannot bypass a parent deny.
    """
    p=Path(path)
    for root in roots:
        r=Path(root)
        if p==r or r in p.parents:
            rel=p.relative_to(r).as_posix()
            if any(fnmatchcase(rel,x) or rel==x.rstrip('/') or rel.startswith(x.rstrip('/')+'/') for x in patterns): return True
    return False

def unique(values, field):
    if len(values)!=len(set(values)): fail(field,'AMBIGUOUS_MAPPING')

def config_policy(config, locations):
    validate('Config',config)
    content=physical(config['content_root'])
    roots=[content,physical(locations['config'].parent),physical(locations['state'])]
    if any(overlap(a,b) for i,a in enumerate(roots) for b in roots[i+1:]): fail('$.content_root','SCOPE_DENIED')
    if any(p==Path.home() or p in Path.home().parents for p in roots): fail('$.content_root','SCOPE_DENIED')
    allowed=config['policy']['allowed_classifications']; unique(allowed,'$.policy.allowed_classifications')
    # This release candidate cannot establish restricted host isolation.
    if not set(allowed)<= {'public','internal'}: fail('$.policy.allowed_classifications','CLASSIFICATION_DENIED')
    hs=config['harnesses']; unique([h['id'] for h in hs],'$.harnesses'); paths=[]
    for h in hs:
        root=physical(h['root'],exists=True,source=True)
        if any(overlap(root,x) for x in roots+paths): fail('$.harnesses','AMBIGUOUS_MAPPING')
        paths.append(root)
        if any(v>config['limits'][k] for k,v in h.get('limits',{}).items()): fail('$.harnesses.limits','SCOPE_DENIED')
        if not set(h.get('allowed_classifications',allowed))<=set(allowed): fail('$.harnesses.allowed_classifications','CLASSIFICATION_DENIED')
        unique(h['bundle_ids'],'$.harnesses.bundle_ids'); unique(h['repository_ids'],'$.harnesses.repository_ids')
    return config

def configure_plan(old, req, locations):
    validate('ConfigureRequest',req)
    if req['expected_digest']!=(digest(old) if old is not None else None): fail('$.expected_digest','DIGEST_CONFLICT')
    new=deepcopy(old) if old is not None else defaults(locations['content'])
    for k,v in req['patch'].items():
        if k in ('limits','policy'): new[k].update(deepcopy(v))
        else: new[k]=deepcopy(v)
    config_policy(new,locations)
    if old and old['content_root']!=new['content_root']: fail('$.content_root','MIGRATION_REQUIRED')
    return {'config':new,'digest':digest(new),'changed':new!=old,'applied':False}

def registry_policy(registry,config,locations):
    validate('Registry',registry); config_policy(config,locations)
    bundles=registry['bundles']; repos=registry['repositories']; unique([b['id'] for b in bundles],'$.bundles'); unique([b['slug'].casefold() for b in bundles],'$.bundles'); unique([r['id'] for r in repos],'$.repositories')
    for b in bundles:
        if not b['project_ids']: fail('$.project_ids','AMBIGUOUS_MAPPING')
        unique(b['project_ids'],'$.project_ids')
    paths=[]; checkout_ids=[]
    known_projects={p for b in bundles for p in b['project_ids']}
    for r in repos:
        if r['project_id'] not in known_projects: fail('$.repositories.project_id','AMBIGUOUS_MAPPING')
        for c in r['checkouts']:
            p=physical(c['root'],exists=True,source=True)
            if any(overlap(p,x) for x in paths+[Path(config['content_root']),locations['state'],locations['config'].parent]): fail('$.repositories.checkouts','AMBIGUOUS_MAPPING')
            paths.append(p); checkout_ids.append(c['id'])
    unique(checkout_ids,'$.repositories.checkouts')
    return registry

def scope_plan(scope,config,registry,locations):
    validate('Scope',scope)
    for key in ('bundle_ids','repository_ids','checkout_ids','source_roots','exclusions'): unique(scope[key],'$.scope.'+key)
    registry_policy(registry,config,locations)
    hs={h['id']:h for h in config['harnesses']}; h=hs.get(scope['harness_id'])
    if not config['enabled'] or not h or not h['enabled']: fail('$.harness_id','DISABLED')
    b={x['id']:x for x in registry['bundles']}; r={x['id']:x for x in registry['repositories']}
    if not set(scope['bundle_ids'])<=set(h['bundle_ids'])&set(b) or not set(scope['repository_ids'])<=set(h['repository_ids'])&set(r): fail('$.scope','SCOPE_DENIED')
    ceiling=scope['classification_ceiling']; allowed=h.get('allowed_classifications',config['policy']['allowed_classifications'])
    if ceiling not in allowed: fail('$.classification_ceiling','CLASSIFICATION_DENIED')
    classes={'public':0,'internal':1}; permitted=[]
    for ident in scope['bundle_ids']:
        item=b[ident]
        if not item['enabled'] or item['classification'] not in allowed or classes[item['classification']]>classes[ceiling]: fail('$.bundle_ids','CLASSIFICATION_DENIED')
        permitted.append({'id':ident,'slug':item['slug'],'title':item['title']})
    projects={p for ident in scope['bundle_ids'] for p in b[ident]['project_ids']}
    if scope['source_only']: projects.update(r[ident]['project_id'] for ident in scope['repository_ids'])
    checkouts={c['id']:c['root'] for ident in scope['repository_ids'] for c in r[ident]['checkouts'] if r[ident]['project_id'] in projects}
    if not set(scope['checkout_ids'])<=set(checkouts): fail('$.checkout_ids','SCOPE_DENIED')
    for root in scope['source_roots']:
        p=physical(root,exists=True,source=True)
        if not any(p==Path(checkouts[c]) or Path(checkouts[c]) in p.parents for c in scope['checkout_ids']): fail('$.source_roots','SCOPE_DENIED')
    return {'scope_id':scope['assignment_id'],'scope':deepcopy(scope),'catalogue':[] if scope['source_only'] else permitted,'generation':registry['generation'],'applied':False}
