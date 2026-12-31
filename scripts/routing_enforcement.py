"""Narrow, operator-controlled direct-operation routing decisions.

No tool input, server discovery, inferred actors, inference or network access.
The authority is a separately owned read-only file reviewed by an operator,
not an exception minted by a candidate. The client and hook installation remain
trusted; this is not a sandbox or a replacement for host permissions.
"""
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import stat

from cbm_protocol import strict_json
import cbm_state as fs

ID=re.compile(r'[A-Za-z0-9_.:-]{1,160}\Z',re.ASCII)
TOOL=re.compile(r'mcp__[A-Za-z0-9_-]{1,100}__[A-Za-z0-9_-]{1,100}\Z',re.ASCII)
SHA=re.compile(r'[a-f0-9]{64}\Z',re.ASCII)
ROLES={'parent','investigator','engineer','engineer-advanced','diagnostics','diagnostics-advanced','reviewer','reviewer-advanced','documentarian','task-clerk','coordinator','create-plan','build-plan'}
EVENTS=('SessionStart','SessionEnd','SubagentStart','SubagentStop','PreToolUse','PostToolUse','PostToolUseFailure')


def date(value):
    if not isinstance(value,str) or len(value)>40:raise ValueError('invalid policy time')
    t=datetime.fromisoformat(value.replace('Z','+00:00'))
    if t.tzinfo is None:raise ValueError('policy time requires timezone')
    return t.astimezone(timezone.utc)


def match(pattern,v):return isinstance(v,str) and bool(pattern.fullmatch(v))


def exact_tools(values):
    if not isinstance(values,list) or not 1<=len(values)<=128 or any(not match(TOOL,v) for v in values) or len(set(values))!=len(values):raise ValueError('exact reviewed task tools required')
    return values


def validate(obj,root,now=None):
    now=now or datetime.now(timezone.utc)
    if not isinstance(obj,dict) or set(obj)!={'schema','root','task_tools','assignment','actors','exceptions','qualification'} or type(obj['schema']) is not int or obj['schema']!=2 or obj['root']!=str(root):raise ValueError('invalid authority schema/root')
    tools=exact_tools(obj['task_tools']);a=obj['assignment']
    if not isinstance(a,dict) or set(a)!={'id','session_id','expires_at'} or not all(match(ID,a[k]) for k in ('id','session_id')) or not 0<(date(a['expires_at'])-now).total_seconds()<=86400:raise ValueError('current bounded assignment required')
    actors=obj['actors']
    if not isinstance(actors,dict) or not 1<=len(actors)<=64 or any(not match(ID,k) or not isinstance(v,str) or v not in ROLES for k,v in actors.items()) or list(actors.values()).count('parent')>1:raise ValueError('invalid explicit actor inventory')
    exceptions=obj['exceptions'];seen=set()
    if not isinstance(exceptions,list) or len(exceptions)>128:raise ValueError('exception bound')
    for e in exceptions:
        if not isinstance(e,dict) or set(e)!={'audit_id','session_id','assignment_id','actor_id','tools','expires_at'} or not match(ID,e['audit_id']) or e['audit_id'] in seen or not match(ID,e['actor_id']) or e['actor_id'] not in actors or e['session_id']!=a['session_id'] or e['assignment_id']!=a['id'] or not set(exact_tools(e['tools']))<=set(tools) or date(e['expires_at'])>date(a['expires_at']):raise ValueError('invalid bounded exception')
        seen.add(e['audit_id'])
    q=obj['qualification']
    if not isinstance(q,dict) or set(q)!={'client_path','client_sha256','version','observed_at','evidence_path','evidence_sha256','contract'} or q['contract']!='reviewed-native-pretooluse-deny-v1' or not all(match(SHA,q[k]) for k in ('client_sha256','evidence_sha256')) or not match(ID,q['version']) or not all(isinstance(q[k],str) and Path(q[k]).is_absolute() and len(q[k])<=4096 for k in ('client_path','evidence_path')) or not 0<=(now-date(q['observed_at'])).total_seconds()<=7*86400:raise ValueError('recent independently reviewed native qualification required')
    return obj


def protected(path):
    """Require an OS principal distinct from the candidate to own authority.

    On a normal Linux deployment that is root. Same-user files and writable
    ancestors are refused; root evaluation cannot activate this mode.
    """
    path=fs.checked(Path(path).absolute())
    if os.geteuid()==0:raise ValueError('enforcement authority requires a distinct non-candidate owner')
    for p in [*path.parents,path]:
        st=p.lstat()
        if st.st_uid!=0 or st.st_mode&0o022 and not (p!=path and stat.S_ISDIR(st.st_mode) and st.st_mode&stat.S_ISVTX):raise ValueError('authority must be separately owned and non-writable')
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_mode&0o222:raise ValueError('authority must be a read-only regular file')
    return path


def load(path,root,expected_hash=None,client_identity=None):
    path=protected(path);raw=fs.read(path,256*1024)
    sha=hashlib.sha256(raw).hexdigest()
    if expected_hash is not None and sha!=expected_hash:raise ValueError('authority changed; operator reconfiguration required')
    obj=validate(strict_json(raw),root);q=obj['qualification']
    client=fs.checked(Path(q['client_path']));st=client.stat()
    if not stat.S_ISREG(st.st_mode) or not os.access(client,os.X_OK) or st.st_size>512*1024*1024:raise ValueError('invalid qualified executable')
    identity=[st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns,st.st_mtime_ns]
    if client_identity is None:
        if hashlib.sha256(fs.read(client,512*1024*1024)).hexdigest()!=q['client_sha256']:raise ValueError('qualified executable changed')
        evidence=fs.read(protected(q['evidence_path']),1024*1024)
        if hashlib.sha256(evidence).hexdigest()!=q['evidence_sha256']:raise ValueError('qualification evidence changed')
        proof=strict_json(evidence)
        # The independently protected operator artefact binds actual local
        # runtime observations. A runner cannot self-promote a synthetic test.
        if not isinstance(proof,dict) or set(proof)!={'schema','origin','client_sha256','version','actor_contract','deny_observed','backend_unchanged','negative_control_allowed','observed_at'} or type(proof['schema']) is not int or proof['schema']!=1 or proof['origin']!='operator-reviewed-native' or proof['client_sha256']!=q['client_sha256'] or proof['version']!=q['version'] or proof['observed_at']!=q['observed_at'] or proof['actor_contract']!='explicit-session-and-actor' or not all(proof[k] is True for k in ('deny_observed','backend_unchanged','negative_control_allowed')):raise ValueError('native qualification evidence contract not satisfied')
    elif identity!=client_identity:raise ValueError('qualified executable identity changed')
    return obj,sha,identity


def decision(record,authority,prior,now=None):
    """Pure exact-match policy evaluation; missing/contradictory evidence opens no gate."""
    now=now or datetime.now(timezone.utc)
    if record.get('event')!='PreToolUse' or record.get('tool') not in authority['task_tools']:return {'decision':'not-applicable','reason':'not exact reviewed direct operation'}
    a=authority['assignment'];actor=record.get('agent_id');role=record.get('agent_type')
    if record.get('session_id')!=a['session_id'] or now>=date(a['expires_at']) or not actor or authority['actors'].get(actor)!=role or not role or not record.get('tool_use_id'):return {'decision':'unknown','reason':'assignment or actor identity unverified'}
    # Explicit session/actor coordinates and a unique active lifecycle are
    # required. A missing ID is never inferred to identify the parent.
    peers=[h for h in prior if h.get('session_id')==a['session_id'] and h.get('agent_id')==actor]
    start='SessionStart' if role=='parent' else 'SubagentStart';stop='SessionEnd' if role=='parent' else 'SubagentStop'
    lifecycle=[h for h in peers if h.get('event') in (start,stop)]
    if len(lifecycle)!=1 or lifecycle[0].get('event')!=start or lifecycle[0].get('agent_type')!=role or any(h.get('event')=='PreToolUse' and h.get('tool_use_id')==record['tool_use_id'] for h in peers):return {'decision':'unknown','reason':'actor lifecycle or request identity ambiguous'}
    if role=='task-clerk':return {'decision':'allow-route','reason':'required role observed'}
    permitted=[e for e in authority['exceptions'] if e['actor_id']==actor and e['session_id']==a['session_id'] and e['assignment_id']==a['id'] and record['tool'] in e['tools'] and now<date(e['expires_at'])]
    if len(permitted)==1:return {'decision':'allow-exception','reason':'operator-issued bounded routing exception','audit_id':permitted[0]['audit_id']}
    if len(permitted)>1:return {'decision':'unknown','reason':'overlapping exceptions'}
    return {'decision':'deny','reason':'route exact task operation through Task-Clerk'}
