#!/usr/bin/env python3
"""Opt-in project-local routing observation, independent of the recorder.

No inference, network, payload capture or permission changes. Enforcement is
refused until an actual native actor/deny contract has been qualified. Missing
or contradictory actor information never establishes compliance.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import stat
import sys

from cbm_protocol import strict_json
import cbm_state as fs
import routing_enforcement as enforcement

EVENTS=('SubagentStart','SubagentStop','PreToolUse','PostToolUse','PostToolUseFailure')
ROLES={'investigator','engineer','engineer-advanced','diagnostics','diagnostics-advanced','reviewer','reviewer-advanced','documentarian','task-clerk','coordinator','create-plan','build-plan'}
NATIVE={'Read','Glob','Grep','Edit','Write','Bash','Agent','Task','Skill','ToolSearch','ListSkills','SearchSkills','LSP'}
SAFE=re.compile(r'[A-Za-z0-9_.:-]{1,160}\Z',re.ASCII)
EXACT=re.compile(r'mcp__[A-Za-z0-9_-]{1,100}__[A-Za-z0-9_-]{1,100}\Z',re.ASCII)
MAX_INPUT=256*1024
MAX_LOG=4*1024*1024


def physical(root):
    p=fs.checked(Path(root).absolute())
    if not p.is_dir() or p.resolve()!=p or p in (Path.home().resolve(),Path(p.anchor)): raise ValueError('physical project root required')
    return p


def directory(root):
    base=Path(os.environ.get('XDG_STATE_HOME') or Path.home()/'.local/state').absolute()
    return base/'tokenmiser'/'routing-policy'/hashlib.sha256(os.fsencode(root)).hexdigest()


def safe(value): return value if isinstance(value,str) and SAFE.fullmatch(value) else None


def policy(raw):
    if raw is None:return {'schema':1,'task_tools':[]}
    obj=strict_json(raw)
    if not isinstance(obj,dict) or set(obj)!={'schema','task_tools'} or type(obj['schema']) is not int or obj['schema']!=1 or not isinstance(obj['task_tools'],list) or len(obj['task_tools'])>128 or any(not isinstance(v,str) or not EXACT.fullmatch(v) for v in obj['task_tools']) or len(set(obj['task_tools']))!=len(obj['task_tools']):
        raise ValueError('expected exact operator-reviewed task operation names')
    return obj


def groups(root,state,mode="observe"):
    command=' '.join(shlex.quote(str(x)) for x in (sys.executable,'-B',Path(__file__).resolve(),'hook','--target',root,'--state',state))
    return {e:{'matcher':'*','hooks':[{'type':'command','command':command,'timeout':1}]} for e in (enforcement.EVENTS if mode=="enforce" else EVENTS)}


def read_state(root,state):
    path=state/'policy.json'; raw=fs.read(path)
    if raw is None:return None,None
    if state.stat().st_uid!=os.getuid() or state.stat().st_mode&0o077 or path.stat().st_uid!=os.getuid() or path.stat().st_mode&0o077: raise ValueError('private routing state required')
    obj=strict_json(raw)
    common={'schema','root','mode','policy','groups','created_settings','policy_id'}
    if not isinstance(obj,dict) or obj.get('root')!=str(root) or type(obj.get('created_settings')) is not bool:raise ValueError('invalid routing ownership state')
    if obj.get('mode')=='observe':
        if set(obj)!=common or obj['schema']!=1 or set(obj['groups'])!=set(EVENTS):raise ValueError('invalid observation ownership state')
    elif obj.get('mode')=='enforce':
        if set(obj)!=common|{'authority','authority_sha256','client_identity'} or obj['schema']!=2 or set(obj['groups'])!=set(enforcement.EVENTS) or not isinstance(obj['authority'],str) or not enforcement.match(enforcement.SHA,obj['authority_sha256']) or not isinstance(obj['client_identity'],list) or len(obj['client_identity'])!=5 or any(type(x)is not int for x in obj['client_identity']):raise ValueError('invalid enforcement ownership state')
    else:raise ValueError('invalid routing mode')
    policy(fs.encode(obj['policy']))
    # Do not trust arbitrary altered ownership entries to remove user hooks.
    if obj['groups']!=groups(root,state,obj['mode']):raise ValueError('hook source changed; use owning package to detach')
    if obj['policy_id']!=hashlib.sha256(fs.encode(obj['policy'])).hexdigest():raise ValueError('policy identity changed')
    return obj,raw


def configure(root,mode,policy_path=None,dry=False,authority_path=None):
    root=physical(root);state=directory(root)
    if mode not in ('off','observe','enforce') or (mode=='off' and policy_path) or (mode!='enforce' and authority_path) or (mode=='enforce' and (not authority_path or policy_path)):raise ValueError('invalid routing mode or missing separately controlled authority')
    if not dry and mode=='off' and not state.exists():return {'changed':False,'mode':'off'}
    if dry:
        return change(root,state,mode,policy_path,True,authority_path)
    # Separate state, lock and journal from recorder and CBM.
    with fs.lock(state):return change(root,state,mode,policy_path,False,authority_path)


def change(root,state,mode,policy_path,dry,authority_path=None):
    if fs.read(state/'journal.json') is not None:raise ValueError('pending routing transaction; recover with owning state')
    old,oldraw=read_state(root,state)
    settings=root/'.claude/settings.local.json'; raw=fs.read(settings)
    obj={} if raw is None else strict_json(raw)
    if not isinstance(obj,dict) or not isinstance(obj.get('hooks',{}),dict):raise ValueError('invalid settings hooks')
    if raw is not None and settings.stat().st_uid!=os.getuid():raise ValueError('foreign settings owner')
    hooks=obj.setdefault('hooks',{})
    if any(not isinstance(v,list) or any(not isinstance(g,dict) for g in v) for v in hooks.values()):raise ValueError('invalid hook groups')
    if old:
        for event,group in old['groups'].items():
            peers=hooks.get(event,[])
            if peers.count(group)!=1:raise ValueError('owned hook changed or duplicated')
            peers.remove(group)
            if not peers:hooks.pop(event,None)
    new=None
    if mode in ('observe','enforce'):
        authority=None
        if mode=='enforce':
            authority,authority_hash,client_identity=enforcement.load(authority_path,root)
            selected={'schema':1,'task_tools':authority['task_tools']}
        else:selected=policy(fs.read(Path(policy_path).absolute()) if policy_path else None) if policy_path or not old else old['policy']
        if policy_path and not Path(policy_path).is_file():raise ValueError('policy file unavailable')
        wanted=groups(root,state,mode)
        for event,group in wanted.items():
            peers=hooks.setdefault(event,[])
            if group in peers:raise ValueError('unowned hook collision')
            peers.append(group)
        new={'schema':2 if mode=='enforce' else 1,'root':str(root),'mode':mode,'policy':selected,'groups':wanted,'created_settings':old['created_settings'] if old else raw is None,'policy_id':hashlib.sha256(fs.encode(selected)).hexdigest()}
        if authority is not None:new.update(authority=str(Path(authority_path).absolute()),authority_sha256=authority_hash,client_identity=client_identity)
    if not hooks:obj.pop('hooks',None)
    # Preserve bytes on a semantic no-op, including unrelated formatting.
    after=None if raw is None and not obj or old and mode=='off' and old['created_settings'] and not obj else fs.encode(obj)
    if raw is not None and after is not None and strict_json(raw)==obj:after=raw
    newraw=fs.encode(new) if new is not None else None
    changed=raw!=after or oldraw!=newraw
    if not dry and changed:
        if not settings.parent.is_dir():raise ValueError('install project before enabling routing observation')
        fs.transaction(state/'journal.json',[(settings,raw,after,stat.S_IMODE(settings.stat().st_mode) if raw is not None else 0o600),(state/'policy.json',oldraw,newraw,0o600)])
    return {'mode':mode,'changed':changed,'dry_run':dry,'restart_required':changed,'recorder_changed':False,'permission_changes':False,'native_qualification':'operator-reviewed protected evidence' if mode=='enforce' else 'unknown','enforcement':mode=='enforce'}


def event_record(obj,selected):
    if not isinstance(obj,dict) or obj.get('hook_event_name') not in enforcement.EVENTS or not safe(obj.get('session_id')):raise ValueError('invalid hook identity')
    event=obj['hook_event_name'];aid=safe(obj.get('agent_id'));role=obj.get('agent_type')
    # Missing agent_id is not reliable evidence of a parent; do not infer one.
    role=role.lower() if aid and isinstance(role,str) and role.lower() in ROLES|{'parent'} and role in (role.lower(),'-'.join(p.capitalize() for p in role.lower().split('-'))) else None
    tool=obj.get('tool_name'); exact=tool if isinstance(tool,str) and tool in selected['task_tools'] else None
    category='task-direct' if exact else 'native' if isinstance(tool,str) and tool in NATIVE else 'other' if tool is not None else None
    status='possible-wrong-role' if exact and role and role!='task-clerk' else 'expected-role-observed' if exact and role=='task-clerk' else 'unknown' if exact else 'not-classified'
    return {'schema':1,'event':event,'session_id':safe(obj['session_id']),'agent_id':aid,'agent_type':role,'tool_use_id':safe(obj.get('tool_use_id')),
            'tool':exact or (tool if category=='native' else None),'operation':category,'routing_observation':status,'decision':'observe-only','actor_binding':'host-fields-only; not independently correlated'}


def append(state,record):
    data=(json.dumps(record,ensure_ascii=True,separators=(',',':'))+'\n').encode()
    if len(data)>4096:raise ValueError('event bound')
    path=state/'events.jsonl';fd=os.open(path,os.O_CREAT|os.O_APPEND|os.O_WRONLY|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:raise ValueError('unsafe event file')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if os.fstat(fd).st_size+len(data)>MAX_LOG:raise ValueError('event log bound')
        if os.write(fd,data)!=len(data):raise OSError('short write')
    finally:os.close(fd)


def hook(root,state):
    try:
        root=physical(root);state=fs.checked(state.absolute())
        # Explicit state path in owned hook is stable across shell XDG changes.
        current,_=read_state(root,state)
        if current is None:return 0
        raw=sys.stdin.buffer.read(MAX_INPUT+1)
        if len(raw)>MAX_INPUT:raise ValueError('hook input bound')
        obj=strict_json(raw)
        if not isinstance(obj,dict) or not isinstance(obj.get('cwd'),str):raise ValueError('missing hook cwd')
        cwd=Path(obj['cwd']).resolve(strict=True)
        if cwd!=root and root not in cwd.parents:raise ValueError('outside configured project')
        record=event_record(obj,current['policy']);record['policy_id']=current['policy_id'];record['observed_at']=datetime.now(timezone.utc).isoformat()
        if current['mode']=='enforce':
            # Serialise actor lifecycle inspection with policy reconfiguration.
            # On contention, parse failure or changed authority, fail open with
            # a visible health incident; never call it enforcement success.
            with fs.lock(state):
                current,_=read_state(root,state)
                if not current or current['mode']!='enforce':raise ValueError('routing policy changed')
                authority,sha,_=enforcement.load(current['authority'],root,current['authority_sha256'],current['client_identity'])
                record['authority_sha256']=sha
                raw_events=fs.read(state/'events.jsonl',MAX_LOG) or b''
                previous=[strict_json(line) for line in raw_events.splitlines() if line]
                previous=[r for r in previous if isinstance(r,dict) and r.get('authority_sha256')==sha]
                decision=enforcement.decision(record,authority,previous)
                record.update(decision)
                append(state,record)
                if decision['decision']=='deny':
                    print(json.dumps({'hookSpecificOutput':{'hookEventName':'PreToolUse','permissionDecision':'deny','permissionDecisionReason':'Route this exact task-system operation through Task-Clerk.'}}))
                elif decision['decision']=='unknown':print('TokenMiser routing enforcement unavailable for this event; actor or assignment unverified.',file=sys.stderr)
        else:append(state,record)
    except (OSError,ValueError,TypeError,KeyError,RecursionError,RuntimeError):
        print('TokenMiser routing observation unavailable; no enforcement decision.',file=sys.stderr)
    return 0


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--target',required=True,type=Path);p.add_argument('--mode',choices=('off','observe','enforce'));p.add_argument('--policy',type=Path);p.add_argument('--authority',type=Path,help='separately owned reviewed native authority, enforce only');p.add_argument('--dry-run',action='store_true');p.add_argument('--state',type=Path);p.add_argument('--recover',action='store_true');p.add_argument('action',nargs='?',choices=('hook',))
    a=p.parse_args(argv)
    if a.action=='hook':return hook(a.target,a.state) if a.state else 0
    try:
        if a.recover:
            if a.mode or a.policy or a.authority or a.dry_run or a.state:raise ValueError('recover is exclusive')
            root=physical(a.target);state=directory(root)
            if not state.exists():raise ValueError('no owned state')
            with fs.lock(state):fs.recover(state/'journal.json')
            result={'recovered':True}
        else:
            if a.state:raise ValueError('state path is hook-only')
            result=configure(a.target,a.mode or 'observe',a.policy,a.dry_run,a.authority)
        print(json.dumps(result,indent=2));return 0
    except (OSError,ValueError,TypeError,KeyError,RecursionError,RuntimeError):
        print('Routing policy refused or unavailable; enforcement requires native qualification.',file=sys.stderr);return 2

if __name__=='__main__':sys.exit(main())
