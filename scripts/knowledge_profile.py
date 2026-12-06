"""Managed-profile checks, independent of native OKF conformance and semantic review.

No source URI is resolved or executed. The upstream compatibility gate is separate.
"""
import re
import posixpath
from urllib.parse import unquote, urlsplit
from knowledge_yaml import frontmatter
from knowledge_schema import validate, check, ID, CLASS, TEXT, raw_hash, canonical, fail, safe_path

PREFIX='x-tokenmiser-'
FIELDS={'schema','concept-id','project-id','classification','resource-id','applicability','dependencies','task-refs','related','claims'}
APPLICABILITY={'unknown','applicable','revalidation-required','superseded','conflicted'}
MARKER=re.compile(r'^<!-- tm-claim:([A-Za-z0-9][A-Za-z0-9_.-]{0,127}) -->$',re.M)


def managed_metadata(ident,project,classification,typ,title,**extras):
    result={'type':typ,'title':title,PREFIX+'schema':1,PREFIX+'concept-id':ident,PREFIX+'project-id':project,PREFIX+'classification':classification,PREFIX+'resource-id':None,PREFIX+'applicability':'unknown',PREFIX+'dependencies':[],PREFIX+'task-refs':[],PREFIX+'related':[],PREFIX+'claims':[]}
    result.update(extras); return result


def assemble(meta,body):
    """Canonical JSON mapping is valid YAML 1.2; never reserialise unknown native fields on edit."""
    return b'---\n'+canonical(meta)+b'\n---\n'+body.encode('utf-8')


def assertion_blocks(body):
    markers=list(MARKER.finditer(body)); result={}
    # The assertion block extends to the next blank line or next marker.
    for i,m in enumerate(markers):
        ident=m.group(1)
        if ident in result or m.end()>=len(body) or body[m.end()]!='\n': fail('$.claims','INVALID_SCHEMA')
        end=markers[i+1].start() if i+1<len(markers) else len(body)
        segment=body[m.end()+1:end]
        # A block cannot start empty, or contain an ambiguous nested marker.
        block=re.split(r'\n[ \t]*\n',segment,maxsplit=1)[0].removesuffix('\n')
        if not block or block.startswith('\n') or '<!-- tm-claim:' in block: fail('$.claims')
        result[ident]=raw_hash(block.encode('utf-8'))
    if body.count('<!-- tm-claim:')!=len(markers): fail('$.claims')
    return result


def parse_concept(raw,*,project_ids=None,classification_ceiling='internal',limit=262144,max_depth=32):
    meta,body=frontmatter(raw,limit=limit,max_depth=max_depth)
    check(TEXT,meta.get('type'),'$.type')
    if meta['type'].casefold()=='attested computation' or any(k in meta for k in ('attester','runtime','computation')): fail('$.type','VALIDATION_FAILED')
    if not {PREFIX+f for f in FIELDS}<=set(meta): fail('$.metadata')
    if type(meta[PREFIX+'schema']) is not int or meta[PREFIX+'schema']!=1: fail('$.schema','UNSUPPORTED_VERSION')
    check(ID,meta[PREFIX+'concept-id'],'$.concept_id'); check(ID,meta[PREFIX+'project-id'],'$.project_id')
    if project_ids is not None and meta[PREFIX+'project-id'] not in project_ids: fail('$.project_id','SCOPE_DENIED')
    c=meta[PREFIX+'classification']; check(CLASS,c,'$.classification')
    ranks={'public':0,'internal':1}
    if c not in ranks or ranks[c]>ranks.get(classification_ceiling,-1): fail('$.classification','CLASSIFICATION_DENIED')
    resource=meta[PREFIX+'resource-id']
    if resource is not None: check(TEXT,resource,'$.resource_id')
    if meta[PREFIX+'applicability'] not in APPLICABILITY: fail('$.applicability')
    for key,schema in (('dependencies','Dependency'),('task-refs','TaskRef'),('related','Ref'),('claims','Claim')):
        rows=meta[PREFIX+key]
        if type(rows) is not list or len(rows)>1000: fail('$.metadata')
        for row in rows: validate(schema,row)
    aliases=meta.get(PREFIX+'path-aliases',[])
    if type(aliases) is not list or len(aliases)>1000 or any(type(a) is not str or not safe_path(a) or not a.endswith('.md') for a in aliases) or len(set(aliases))!=len(aliases): fail('$.aliases')
    history=meta.get(PREFIX+'verification-history',[])
    if type(history) is not list or len(history)>1000: fail('$.history')
    for review in history: validate('ClaimReview',review)
    relation_history=meta.get(PREFIX+'relation-history',[])
    if type(relation_history) is not list or len(relation_history)>1000: fail('$.history')
    for relation in relation_history: validate('RelationRequest',relation)
    actual=assertion_blocks(body); claims=meta[PREFIX+'claims']; expected={c['id']:c['text_sha256'] for c in claims}
    if len(expected)!=len(claims) or expected!=actual: fail('$.claims','DIGEST_CONFLICT')
    return meta,body


def protected_frontmatter(raw):
    # Validate first, then keep exact bytes; edits cannot accidentally drop native extensions.
    frontmatter(raw)
    end=raw.find(b'\n---\n',4)
    return raw[:end+5]


def check_protected(before,after):
    if protected_frontmatter(before)!=protected_frontmatter(after): fail('$.metadata','PROTECTED_CONTENT')
    old,oldbody=frontmatter(before); new,newbody=frontmatter(after)
    # Mechanical/approved records may never be edited via prose staging.
    if old.get('type') in ('Task','Attempt','TaskEvent','Evidence','ApprovedDecision') and before!=after: fail('$.body','PROTECTED_CONTENT')
    return True


def link_target(path,target):
    """Resolve a local Markdown link without ever fetching/reading a URI."""
    if not target or '\\' in target or any(ord(c)<32 for c in target): fail('$.link','SCOPE_DENIED')
    try: parsed=urlsplit(target)
    except ValueError: fail('$.link','SCOPE_DENIED')
    if parsed.scheme: return None
    if parsed.netloc or parsed.path.startswith('/'): fail('$.link','SCOPE_DENIED')
    # Disallow encoded traversal/separators and all ambiguous percent escapes in managed paths.
    if '%' in parsed.path or parsed.query: fail('$.link','SCOPE_DENIED')
    name=parsed.path
    if not name: return path
    if name.endswith('/'): name+='index.md'
    result=posixpath.normpath(name.lstrip('/') if name.startswith('/') else posixpath.join(posixpath.dirname(path),name))
    if not safe_path(result) or result.startswith('../'): fail('$.link','SCOPE_DENIED')
    return result


def dependency_applicability(meta,observed):
    """Parent supplies current authorised dependency fingerprints; absence is not proof."""
    state=meta[PREFIX+'applicability']
    if state in ('superseded','conflicted'): return state
    deps=meta[PREFIX+'dependencies']
    if not deps: return 'unknown' if state=='applicable' else state
    for d in deps:
        key=(d['kind'],d['identity']); current=observed.get(key)
        if current is None or (d['digest'] is None and d['version'] is None) or current!=(d['digest'],d['version']): return 'revalidation-required'
    # Matching bytes do not promote a prior interpretation or verification.
    return state
