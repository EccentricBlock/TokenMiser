"""Bounded, closed JSON contracts for knowledge and Investigator v2 (stdlib)."""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

MAX_REQUEST = 4 * 1024 * 1024

class ContractError(ValueError):
    def __init__(self, field, code='INVALID_SCHEMA'):
        self.field, self.code = field, code
        super().__init__(code + ' at ' + field)

def fail(field, code='INVALID_SCHEMA'):
    raise ContractError(field, code)

def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            fail('$', 'DUPLICATE_KEY')
        result[k] = v
    return result

def decode(raw, fenced=False, limit=MAX_REQUEST, max_depth=32):
    if len(raw) > limit:
        fail('$', 'LIMIT_EXCEEDED')
    try:
        text = raw.decode('utf-8', errors='strict')
        if fenced and text.strip().startswith('```'):
            match = re.fullmatch(r'```json[ \t]*\n(.*?)\n```', text.strip(), re.S)
            if not match:
                fail('$')
            text = match[1]
        # Bound nesting before parsing, including malformed inputs.
        depth = 0
        quoted = escaped = False
        for ch in text:
            if quoted:
                if escaped: escaped = False
                elif ch == '\\': escaped = True
                elif ch == '"': quoted = False
            elif ch == '"': quoted = True
            elif ch in '[{':
                depth += 1
                if depth > min(max_depth,64): fail('$', 'LIMIT_EXCEEDED')
            elif ch in ']}': depth -= 1
        return json.loads(text, object_pairs_hook=unique,
                          parse_constant=lambda _: fail('$'), parse_float=lambda _: fail('$'),
                          parse_int=lambda x: int(x) if len(x.lstrip("-"))<=19 else fail('$','LIMIT_EXCEEDED'))
    except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError):
        fail('$')

def canonical(obj):
    def walk(v, depth=0):
        if depth > 64: fail('$', 'LIMIT_EXCEEDED')
        if type(v) in (str, int, bool, type(None)): return
        if type(v) is list:
            for x in v: walk(x, depth+1)
        elif type(v) is dict:
            for k, x in v.items():
                if type(k) is not str: fail('$')
                walk(x, depth+1)
        else: fail('$')
    walk(obj)
    try:
        return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')
    except UnicodeError: fail('$')

def digest(obj): return hashlib.sha256(canonical(obj)).hexdigest()
def raw_hash(raw): return hashlib.sha256(raw).hexdigest()

def S(maximum=4096, minimum=1, **kw): return {'type':'string','minLength':minimum,'maxLength':maximum, **kw}
def I(minimum=0, maximum=None): return dict({'type':'integer','minimum':minimum}, **({'maximum':maximum} if maximum is not None else {}))
def E(*values): return {'enum':list(values)}
def C(value): return {'const':value}
def N(schema): return {'anyOf':[schema, {'type':'null'}]}
def A(schema, maximum=1000): return {'type':'array','items':schema,'maxItems':maximum}
def O(**fields):
    props = {k.rstrip('_'):v for k,v in fields.items()}
    return {'type':'object','properties':props,'required':[k for k in props if k in fields], 'additionalProperties':False}
def R(name): return {'$ref':'#/$defs/'+name}
BOOL = {'type':'boolean'}
ID = S(128, pattern=r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$')
UUID = S(36, pattern=r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')
HASH = S(64, pattern=r'^[a-f0-9]{64}$')
UTC = S(64, format='date-time',pattern=r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z$')
PATH = S(1024, **{'x-tokenmiser-path':True})
ABS = S(4096, **{'x-tokenmiser-absolute':True})
TEXT = S(); PROSE = S(65536); EXCERPT = S(262144,0)
CLASS = E('public','internal','restricted','unknown')
CAP = E('locate','trace','extract','reconcile','enumerate','scan','verify')
EXEC = E('not-started','active','blocked','interrupted','finished','abandoned')
ACCEPT = E('pending','accepted','rejected','not-assessed')
D = {}
D['Ref']=O(bundle_id=ID,concept_id=ID)
D['TaskRef']=O(task_id=ID,attempt_id=N(ID))
D['Baseline']=O(repository_id=ID,checkout_id=ID,revision=N(TEXT),snapshot_id=N(ID),dirty=N(BOOL),environment=N(TEXT),origin=E('parent-independent','agent-observed','unknown'))
D['Source']=O(kind=E('file','external','runtime'),baseline=N(R('Baseline')),path=N(PATH),start=N(I(1)),end=N(I(1)),file_sha256=N(HASH),resource=N(TEXT),version=N(TEXT),observed_at=N(UTC))
D['Assurance']=O(exactness=E('unchecked','matched','mismatch','redacted','unavailable'),applicability=E('unknown','applicable','revalidation-required','superseded','conflicted'),semantic_support=E('unassessed','supported','unsupported','conflicted'),independent=E('not-performed','confirmed','rejected'),runtime=E('not-observed','observed','failed'),authority=E('observation','approved-requirement','approved-decision','proposal','inference','unknown'))
D['Dependency']=O(kind=E('file','concept','configuration','environment','external'),identity=TEXT,digest=N(HASH),version=N(TEXT))
D['ProposalDraft']=O(local_id=ID,operation=E('create','update','invalidate','supersede'),target=N(R('Ref')),suggested_path=N(PATH),resource_id=N(TEXT),reason=TEXT,evidence_ids=A(ID),dependencies=A(R('Dependency')),classification=CLASS,conflicts=A(R('Ref')))
D['InvestigationScope']=O(roots=A(O(root_id=ID,path=ABS)),exclusions=A(TEXT),scope_id=N(ID),baselines=A(R('Baseline')))
D['InvestigationRequest']=O(schema=C(2),investigation_id=ID,objective=TEXT,scope=R('InvestigationScope'),task=N(R('TaskRef')),coverage=E('targeted','exhaustive'),corpus=A(O(root_id=ID,path=PATH,start=N(I(1)),end=N(I(1)))),capabilities=A(CAP),disclosure=E('signal','evidence','extended'),required_signals=A(TEXT),required_evidence=A(TEXT),prior_evidence=A(ID),source_only=BOOL,soft_limits=N(O(retrieval_bytes=N(I(1)),output_bytes=N(I(1)))))
D['Signal']=O(id=ID,kind=E('observation','inference','contradiction','negative','anomaly','unknown'),tags=A(E('invariant','precondition','postcondition','exception','dependency','relationship','trust-boundary','failure-mode','state-transition','authority','constraint','temporal','side-effect')),claim=PROSE,applicability=N(TEXT),evidence_ids=A(ID),counterevidence_ids=A(ID),limitations=A(TEXT),significance=N(TEXT),critical=N(BOOL),negative_scope=N(O(queries=A(TEXT),methods=A(TEXT),gaps=A(TEXT))),assurance=R('Assurance'))
D['Evidence']=O(id=ID,source=R('Source'),state=E('inline','staged','published','unavailable','redacted'),excerpt=N(EXCERPT),excerpt_sha256=N(HASH),persistent_id=N(ID),language=N(S(64,pattern=r'^[A-Za-z0-9_+.-]+$')),limitations=A(TEXT))
D['Coverage']=O(root_id=ID,path=PATH,start=N(I(1)),end=N(I(1)),state=E('inspected','search-only','excluded','unreadable','remaining'),eof=N(BOOL),reason=N(TEXT))
D['Candidate']=O(root_id=ID,path=PATH,start=N(I(1)),end=N(I(1)),disposition=E('inspected','not-selected','unreadable','excluded','remaining'),reason=N(TEXT))
D['Continuation']=O(root_id=ID,path=N(PATH),start=N(I(1)),end=N(I(1)),objective=TEXT,reason=TEXT)
D['Incident']=O(objective=TEXT,agent=TEXT,parent=N(TEXT),requested_model=N(TEXT),effective_model=N(TEXT),effort=N(TEXT),task=N(R('TaskRef')),invocation_id=N(ID),observed_at=N(UTC),runtime_version=N(TEXT),baseline=N(R('Baseline')),reproduction=TEXT,expected=TEXT,actual=TEXT,error=N(TEXT),attempts=A(TEXT),impact=TEXT,next_action=TEXT,recovered=BOOL)
D['Handback']=O(schema=C(2),investigation_id=ID,task=N(R('TaskRef')),objective=TEXT,execution=E('complete','partial','blocked'),coverage_mode=E('targeted','exhaustive'),coverage_status=E('satisfied','partial','unknown'),evidence_support=E('sufficient','insufficient','conflicted'),reasoning=E('none','parent-review','advanced-reasoning'),disclosure=E('signal','evidence','extended'),capabilities=A(CAP),scope=R('InvestigationScope'),baselines=A(R('Baseline')),conclusion=PROSE,signals=A(R('Signal')),evidence=A(R('Evidence')),ledger=A(R('Coverage')),discovery=A(R('Candidate')),discovery_complete=BOOL,continuations=A(R('Continuation')),incidents=A(R('Incident')),proposals=A(R('ProposalDraft')))
D['Backend']=O(kind=TEXT,namespace=TEXT,external_id=TEXT)
D['Task']=O(schema=C(1),task_id=ID,project_id=ID,bundle_id=ID,backend=N(R('Backend')),objective=TEXT,acceptance_criteria=A(TEXT),scope_id=ID,backend_state=N(TEXT),execution=EXEC,acceptance=ACCEPT,knowledge=E('current','pending','conflicted','incomplete'),active_attempt=N(ID),attempts=A(ID),related=A(R('Ref')),last_event=N(ID))
D['Attempt']=O(id=ID,task_id=ID,parent_attempt=N(ID),started_at=UTC,ended_at=N(UTC),execution=EXEC,acceptance=ACCEPT,baselines=A(R('Baseline')),continuation=A(TEXT))
D['Check']=O(name=TEXT,command=N(TEXT),outcome=E('pass','fail','not-run','blocked'),baseline=N(R('Baseline')),evidence_ids=A(ID),reason=N(TEXT))
PAYLOADS={
 'task.started':O(objective=TEXT,acceptance_criteria=A(TEXT),baselines=A(R('Baseline')),backend=N(R('Backend')),project_id_=UUID,parent_attempt_=UUID),
 'task.resumed':O(prior_attempt=ID,baselines=A(R('Baseline')),continuation=A(TEXT),prior_scope_=ID),
 'investigation.completed':O(handback_id=ID,status=E('complete','partial','blocked'),evidence_ids=A(ID),proposal_ids=A(ID)),
 'implementation.changed':O(changed=A(O(repository_id=ID,checkout_id=ID,path=PATH,operation=E('add','modify','delete','rename'),old_path_=PATH)),baselines=A(R('Baseline'))),
 'validation.completed':O(checks=A(R('Check'))),
 'decision.recorded':O(decision=N(R('Ref')),rationale=TEXT,approval_evidence=A(ID),approved=BOOL),
 'task.checkpointed':O(summary=TEXT,continuation=A(TEXT),proposal_ids=A(ID)),
 'task.blocked':O(reason=TEXT,continuation=A(TEXT)),
 'task.interrupted':O(reason=TEXT,continuation=A(TEXT)),
 'task.completed':O(execution_outcome=E('success','failure'),acceptance=E('accepted','rejected','not-assessed'),acceptance_evidence=A(ID),remaining=A(TEXT)),
 'task.abandoned':O(reason=TEXT,continuation=A(TEXT)),
 'knowledge.invalidated':O(refs=A(R('Ref')),reason=TEXT,dependencies=A(R('Dependency'))),
 'backend.observed':O(backend_state=N(TEXT),source=TEXT,observed_at=UTC)}
D['Event']={'anyOf':[O(schema=C(1),event_id=ID,type=C(kind),task_id=UUID,attempt_id=UUID,scope_id=ID,observed_at=UTC,producer=O(role=TEXT,invocation_id=N(ID)),parent_invocation_id=N(ID),trace_id=N(ID),payload=payload) for kind,payload in PAYLOADS.items()]}
D['Proposal']=O(schema=C(1),proposal_id=ID,event_id=N(ID),task=R('TaskRef'),scope_id=ID,bundle_id=ID,producer_invocation=N(ID),draft=R('ProposalDraft'),expected_digest=N(HASH),expected_generation=I(),status=E('pending','staged','validated','published','conflicted','rejected','deferred'))
D['Stage']=O(schema=C(1),transaction_id=ID,bundle_id=ID,scope_id=ID,proposal_ids=A(ID),expected_generation=I(),files=A(O(path=PATH,operation=E('create','replace','delete'),before_sha256=N(HASH),after_sha256=N(HASH),protected_sha256=N(HASH))),approved_tree=A(PATH),state=E('staged','validated','intent','applying','committed','rolled-back','conflicted','aborted'))
MAXIMA={'concept_bytes':1048576,'request_bytes':4194304,'snapshot_bytes':134217728,'candidates':500,'link_depth':8,'batch_files':100,'lock_wait_ms':60000,'scan_files':100000,'json_depth':64,'yaml_depth':64,'handback_signals':1000}
D['Limits']=O(**{k:I(1,v) for k,v in MAXIMA.items()})
D['Harness']=O(id=UUID,root=ABS,enabled=BOOL,bundle_ids=A(UUID),repository_ids=A(UUID),limits_=O(**{k+'_':I(1,v) for k,v in MAXIMA.items()}),allowed_classifications_=A(CLASS))
D['Config']=O(schema=C(1),enabled=BOOL,content_root=ABS,access_mode=C('cooperative'),limits=R('Limits'),policy=O(allowed_classifications=A(CLASS),persist_exact_excerpts=BOOL,optional_trace_refs=BOOL,curation=C('material-checkpoints'),terminal_stage_days=I(1),terminal_intent_days=I(1)),harnesses=A(R('Harness')))
D['Bundle']=O(id=UUID,slug=S(63,pattern=r'^[a-z0-9][a-z0-9-]{0,62}$'),title=TEXT,description=S(4096,0),project_ids=A(UUID),classification=CLASS,enabled=BOOL)
D['Repository']=O(id=UUID,project_id=UUID,checkouts=A(O(id=UUID,root=ABS)),remote_identity_=TEXT)
D['Registry']=O(schema=C(1),generation=I(),bundles=A(R('Bundle')),repositories=A(R('Repository')))
D['Scope']=O(schema=C(1),assignment_id=ID,harness_id=UUID,bundle_ids=A(UUID),repository_ids=A(UUID),checkout_ids=A(UUID),source_roots=A(ABS),exclusions=A(TEXT),classification_ceiling=CLASS,source_only=BOOL,primary_evidence_only_=BOOL)
D['Query']=O(schema=C(1),scope_id=ID,query=TEXT,types_=A(TEXT),bundle_ids_=A(ID),related_to_=R('Ref'),limit_=I(1,500),depth_=I(0,8),cursor_=TEXT,source_only_=BOOL)
D['StageRequest']=O(schema=C(1),proposal_ids=A(ID),approved_tree=A(PATH),expected_generation=I())
D['ReconcileRequest']=O(schema=C(1),expected_generation=I(),files=A(O(path=PATH,before_base64=S(1500000),after_sha256=HASH)))
D['KnowledgeObservation']=O(schema=C(1),observation_id=ID,scope_id=ID,bundle_id=UUID,task=R('TaskRef'),kind=E('retrieval','curation','reinvestigation','validation','recovery','reuse'),outcome=E('hit','miss','stale','unavailable','success','failure','deferred','no-op'),observed_at=UTC,duration_ms=N(I()),invocation_id=N(ID),cost_microunits=N(I()),input_tokens=N(I()),output_tokens=N(I()),cache_read_tokens=N(I()),cache_write_tokens=N(I()))
D['RelationRequest']=O(schema=C(1),expected_generation=I(),target=R('Ref'),other=R('Ref'),target_digest=HASH,other_digest=HASH,operation=E('supersede','conflict','resolve'),reason=TEXT)
D['MoveRequest']=O(schema=C(1),expected_generation=I(),concept_id=ID,expected_digest=HASH,new_path=PATH)
D['CurationRequest']=O(schema=C(1),expected_generation=I(),task_id=UUID,expected_digest=HASH)
D['PrivacyRequest']=O(schema=C(1),targets=A(R('Ref')),reason=TEXT,expected_generation=I())
D['ConfigureRequest']=O(schema=C(1),expected_digest=N(HASH),patch=O(**{k+'_':(O(**{p+'_':q for p,q in (D['Limits'] if k=='limits' else v)['properties'].items()}) if k in ('limits','policy') else v) for k,v in D['Config']['properties'].items() if k!='schema'}))
D['Claim']=O(id=ID,kind=D['Signal']['properties']['kind'],text_sha256=HASH,evidence_ids=A(ID),assurance=R('Assurance'),limitations=A(TEXT))
D['AcceptanceReview']=O(schema=C(1),scope_id=ID,event_digest=HASH,expected_generation=I(),reviewer=TEXT,producer_identity=TEXT,independent=BOOL,reviewed_at=UTC,evidence_ids=A(ID),validation_events=A(ID),review_sha256=HASH)
D['ProposalDisposition']=O(schema=C(1),proposal_id=ID,expected_generation=I(),expected_digest=HASH,status=E('rejected','deferred','pending'))
D['ClaimReview']=O(schema=C(1),review_id=ID,scope_id=ID,target=R('Ref'),claim_id=ID,claim_sha256=HASH,expected_digest=HASH,expected_generation=I(),reviewer=TEXT,producer_identity=TEXT,independent=BOOL,reviewed_at=UTC,evidence_ids=A(ID),outcome=E('confirmed','rejected'),review_sha256=HASH)


def safe_path(v):
    if type(v) is not str: return False
    try:
        if len(v.encode('utf-8'))>1024: return False
    except UnicodeError: return False
    if '\\' in v or '\x00' in v or ':' in v or '%' in v or any(ord(c)<32 for c in v): return False
    return all(p not in ('','.','..','.git') for p in v.split('/'))

def validate(name, value):
    check(D[name], value, '$')
    return value

def check(s, v, field):
    if '$ref' in s: return check(D[s['$ref'].split('/')[-1]],v,field)
    if 'anyOf' in s:
        for option in s['anyOf']:
            try: check(option,v,field); return
            except ContractError: pass
        fail(field)
    if 'const' in s and (type(v) is not type(s['const']) or v!=s['const']): fail(field)
    if 'enum' in s and v not in s['enum']: fail(field)
    t=s.get('type')
    if t=='object':
        if type(v) is not dict: fail(field)
        if not set(s['required']) <= set(v) or not set(v) <= set(s['properties']): fail(field)
        for k,x in v.items(): check(s['properties'][k],x,field+'.'+k)
    elif t=='array':
        if type(v) is not list or len(v)>s['maxItems']: fail(field)
        for i,x in enumerate(v): check(s['items'],x,f'{field}[{i}]')
    elif t=='integer':
        if type(v) is not int or v<s['minimum'] or v>s.get('maximum',2**63-1): fail(field)
    elif t=='boolean' and type(v) is not bool: fail(field)
    elif t=='null' and v is not None: fail(field)
    elif t=='string':
        if type(v) is not str: fail(field)
        try: n=len(v.encode('utf-8'))
        except UnicodeError: fail(field)
        if not s['minLength']<=n<=s['maxLength'] or '\x00' in v: fail(field)
        if 'pattern' in s and not re.fullmatch(s['pattern'],v): fail(field)
        if s.get('x-tokenmiser-path') and not safe_path(v): fail(field)
        if s.get('x-tokenmiser-absolute') and (not v.startswith('/') or not safe_path(v[1:])): fail(field)
        if s.get('format')=='date-time':
            try: datetime.fromisoformat(v[:-1]+'+00:00')
            except ValueError: fail(field)

def write_schemas(directory):
    for name,schema in D.items():
        document={'$schema':'https://json-schema.org/draft/2020-12/schema','$ref':'#/$defs/'+name,'$defs':D}
        # Only include transitively used definitions to keep artifacts small.
        needed={name}; todo=[name]
        while todo:
            current=todo.pop()
            for ref in re.findall(r'#/\$defs/([A-Za-z]+)',json.dumps(D[current])):
                if ref not in needed: needed.add(ref); todo.append(ref)
        document['$defs']={k:D[k] for k in sorted(needed)}
        (directory/(name+'.json')).write_text(json.dumps(document,indent=2)+'\n')

if __name__=='__main__': write_schemas(Path(__file__).resolve().parents[1]/'schemas')
