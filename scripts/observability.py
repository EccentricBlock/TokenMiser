"""Versioned hook journal and conservative session graph (stdlib only).

The v1 recorder remains a compatibility projection; this journal is the source
of new session observations. No network I/O in this module's capture path.
"""
import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

HOOK_TYPES = {'SessionStart':'session.started','SessionEnd':'session.ended',
              'UserPromptSubmit':'prompt.submitted','Stop':'root.stopped',
              'StopFailure':'root.failed','SubagentStart':'child.started',
              'SubagentStop':'child.stopped','PreToolUse':'tool.requested',
              'PostToolUse':'tool.completed','PostToolUseFailure':'tool.failed',
              'PermissionDenied':'tool.denied','PostModelSwitch':'model.changed',
              'PreCompact':'compaction.started','PostCompact':'compaction.completed'}
LEVELS = ('off','metadata','basic','full')
SPECIALISTS=('investigator','engineer','engineer-advanced','diagnostics','diagnostics-advanced','reviewer','reviewer-advanced','documentarian','task-clerk','coordinator','create-plan','build-plan')
SAFE_ID = re.compile(r'^[A-Za-z0-9_.:-]{1,512}$')


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def ident(x):
    return x if isinstance(x,str) and 0 < len(x) <= 512 else None


def text(x):
    return x if isinstance(x,str) else None


def policy(c, actor, name):
    if c['mode']=='off': return 'off'
    if actor=='root': return c.get('root_mode',c['mode'])
    if name in c.get('agent_modes',{}): return c['agent_modes'][name]
    if name and name.lower() in c.get('agent_modes',{}) and name.lower() in SPECIALISTS: return c['agent_modes'][name.lower()]
    if not name and c.get('agent_modes') and c.get('capture_all',False): return 'metadata' if restricted(c) else c['mode']
    if c.get('capture_all',False) or (name and (name in c['agents'] or name.lower() in SPECIALISTS and name.lower() in c['agents'])): return c['mode']
    return 'off'


def restricted(c):
    return (not c.get('capture_all',False) or c['mode'] in ('off','metadata') or
            c.get('root_mode',c['mode']) in ('off','metadata') or
            any(x in ('off','metadata') for x in c.get('agent_modes',{}).values()))


def uniform_full(c):
    return (c['mode']=='full' and c.get('capture_all',False) and c.get('root_mode',c['mode'])=='full' and
            all(v=='full' for v in c.get('agent_modes',{}).values()))


class CaptureInputError(ValueError):
    """Fixed diagnostic category; no event values in diagnostics."""
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def normalize(c, e, clock=None):
    if not isinstance(e,dict): raise CaptureInputError('invalid_hook_object')
    hook=e.get('hook_event_name')
    if not isinstance(hook,str) or hook not in HOOK_TYPES: return None
    session=ident(e.get('session_id'))
    if not session: raise CaptureInputError('missing_session_identity')
    cwd=e.get('cwd')
    if isinstance(cwd,str) and os.path.isabs(cwd):
        root=Path(c['project']); current=Path(os.path.realpath(cwd))
        if current!=root and root not in current.parents: raise CaptureInputError('outside_configured_project')
    aid=ident(e.get('agent_id')); name=ident(e.get('agent_type'))
    child=hook in ('SubagentStart','SubagentStop') or aid is not None
    actor='subagent' if child else 'root'
    if child and not aid: actor='unknown'
    level=policy(c,actor,name)
    tool=ident(e.get('tool_name')); tid=ident(e.get('tool_use_id'))
    inp=e.get('tool_input') if isinstance(e.get('tool_input'),dict) else {}
    out=e.get('tool_response'); outobj=out if isinstance(out,dict) else {}
    kind=HOOK_TYPES[hook]; target=None; requested=None
    if tool in ('Agent','Task') and hook in ('PreToolUse','PostToolUse','PostToolUseFailure','PermissionDenied'):
        kind={'PreToolUse':'delegation.requested','PostToolUse':'delegation.result','PostToolUseFailure':'delegation.failed','PermissionDenied':'tool.denied'}[hook]
        requested=ident(inp.get('subagent_type')); target=ident(outobj.get('agentId')) if hook!='PermissionDenied' else None
        # Both caller and target must permit payload capture. Unknown target names
        # do not bypass an explicit restricted capture configuration.
        target_level=policy(c,'subagent',requested)
        level=LEVELS[min(LEVELS.index(level),LEVELS.index(target_level))]
    elif tool=='SubagentHandback' and hook=='PostToolUse': kind='handback.observed'
    if level=='off': return None
    flags=[]; payload={}
    if actor=='unknown': flags.append('missing_actor_id')
    if hook=='SessionStart' and e.get('source')=='resume': kind='session.resumed'
    if level in ('basic','full'):
        if hook=='UserPromptSubmit': payload['prompt']=text(e.get('prompt'))
        if hook in ('Stop','SubagentStop'):
            if restricted(c):
                flags.append('mixed_policy_final_message_refused')
            else: payload['final_message']=text(e.get('last_assistant_message'))
        if kind.startswith('delegation.'):
            payload['delegation_prompt']=text(inp.get('prompt'))
            if outobj.get('status')=='completed' and not restricted(c):
                blocks=outobj.get('content')
                if isinstance(blocks,list) and all(isinstance(b,dict) and b.get('type')=='text' and isinstance(b.get('text'),str) for b in blocks):
                    payload['parent_tool_text']='\n'.join(b['text'] for b in blocks)
                    flags.append('delivery_unclassified')
        if kind=='handback.observed':
            if restricted(c): flags.append('mixed_policy_handback_refused')
            else: payload['handback']=text(inp.get('message'))
    if level=='full':
        # Full tool payloads can contain mixed actor data. For explicit mixed
        # policies refuse opaque tool payloads rather than leak excluded content.
        if not uniform_full(c):
            if tool: flags.append('mixed_policy_tool_payload_refused')
        else:
            if hook in ('PreToolUse','PostToolUse') and c.get('tool_arguments',True): payload['tool_input']=inp
            if hook=='PostToolUse' and c.get('tool_results',True): payload['tool_response']=out
            if hook=='PostToolUseFailure' and c.get('tool_results',True): payload['error']=text(e.get('error'))
    payload={k:v for k,v in payload.items() if v is not None}
    raw=json.dumps(payload,ensure_ascii=True,allow_nan=False).encode()
    if len(raw)>c['file_bytes']:
        payload={}; flags.append('payload_oversize')
    status='observed' if hook not in ('PostToolUseFailure','StopFailure','PermissionDenied') else 'observed_failure'
    if hook=='PostToolUse': status='observed_success'
    if kind=='delegation.result': status=outobj.get('status') if outobj.get('status') in ('completed','async_launched') else 'unknown_result'
    stamp=time.time_ns() if clock is None else clock
    attrs={'tool_name':tool,'requested_agent_type':requested,'requested_model':ident(inp.get('model')) if kind.startswith('delegation.') else None,
           'model':ident(outobj.get('resolvedModel') or e.get('model')),
           'permission_mode':e.get('permission_mode') if e.get('permission_mode') in ('default','acceptEdits','bypassPermissions','plan','dontAsk','auto') else None,
           'resume_requested':bool(inp.get('resume')) if kind.startswith('delegation.') else False,
           'effort':e.get('effort',{}).get('level') if isinstance(e.get('effort'),dict) and e['effort'].get('level') in ('low','medium','high','xhigh','max') else None,
           'session_source':e.get('source') if hook=='SessionStart' and e.get('source') in ('startup','resume','clear','compact') else None}
    ev={'schema_version':2,'event_type':kind,'source':{'harness':'claude-code','hook':hook,'host_version':None,'profile':'documented-hooks-v1'},
        'project_id':digest('project',c['project']),'session_id':session,'prompt_id':ident(e.get('prompt_id')),
        'actor_id':aid,'actor_kind':actor,'agent_type':name,'tool_use_id':tid,'target_agent_id':target,
        'native_trace_id':None,'native_span_id':None,'observed_at_ns':stamp,'capture_level':level,
        'outcome':status,'attributes':attrs,'flags':flags,'payload':payload}
    # Dedupe exact tool replays only. Distinct identical lifecycle/prompt events remain distinct.
    identity={k:v for k,v in ev.items() if k!='observed_at_ns'}
    ev['event_id']=digest('event',identity) if tid and tool else uuid.uuid4().hex
    return ev


@contextmanager
def database(c,R,create=True,timeout=0.3):
    root=R.log_dir(c); path=root/'observability.sqlite3'
    if not path.exists() and not path.is_symlink():
        if not create: yield None; return
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600); os.close(fd)
    R.safe_file(path,private=True)
    for suffix in ('-journal','-wal','-shm'):
        side=Path(str(path)+suffix)
        if side.exists() or side.is_symlink(): R.safe_file(side,private=True)
    db=sqlite3.connect(str(path),timeout=timeout)
    try:
        db.execute('PRAGMA busy_timeout='+str(int(timeout*1000))); db.execute('PRAGMA synchronous=FULL')
        db.execute('PRAGMA journal_mode=DELETE'); db.execute('PRAGMA temp_store=MEMORY')
        db.executescript('''CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE NOT NULL, session TEXT NOT NULL, op_key TEXT, data BLOB NOT NULL);
          CREATE INDEX IF NOT EXISTS events_session ON events(session,seq);
          CREATE INDEX IF NOT EXISTS events_operation ON events(op_key,seq);
          CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY,v TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY,signal TEXT NOT NULL,body BLOB NOT NULL,binding TEXT NOT NULL,created REAL NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,next REAL NOT NULL DEFAULT 0,state TEXT NOT NULL DEFAULT 'pending',reason TEXT);
          CREATE TABLE IF NOT EXISTS emitted(id TEXT PRIMARY KEY);''')
        if get(db,'legacy_bytes') is None:
            with db: put(db,'legacy_bytes',sum(R.safe_file(f,private=True).st_size for d in ('invocations','lifecycle') for f in (root/d).rglob('*') if f.is_file() and not f.is_symlink()))
        yield db
    finally: db.close()


def get(db,k,default=None):
    row=db.execute('SELECT v FROM kv WHERE k=?',(k,)).fetchone()
    return json.loads(row[0]) if row else default


def put(db,k,v):
    db.execute('INSERT OR REPLACE INTO kv VALUES(?,?)',(k,json.dumps(v,allow_nan=False)))


def operation_key(e):
    return digest('operation',e['project_id'],e['session_id'],e['actor_kind'],e['actor_id'],e['tool_use_id']) if e['tool_use_id'] and e['attributes']['tool_name'] else None


def capture(c,R,e):
    ev=normalize(c,e)
    if ev is None: return None
    if ev['capture_level']=='full' and c.get('transcripts',True) and e.get('hook_event_name') in ('Stop','SubagentStop'):
        if not uniform_full(c):
            ev['flags'].append('mixed_policy_transcript_refused')
        else:
            src=e.get('agent_transcript_path') if e['hook_event_name']=='SubagentStop' else e.get('transcript_path')
            try:
                if not isinstance(src,str): raise ValueError('missing transcript')
                root=R.physical(Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home()/'.claude')/'projects')
                path=Path(os.path.abspath(src)); R.physical(path.parent)
                rel=path.relative_to(root); sid=ev['session_id']; aid=ev['actor_id']
                # Only known native layouts within this project's encoded directory.
                project_dir=re.sub(r'[^A-Za-z0-9_-]','-',c['project'])
                expected=(project_dir,sid,'subagents','agent-'+aid+'.jsonl') if aid else (project_dir,sid+'.jsonl')
                if rel.parts!=expected: raise ValueError('transcript identity mismatch')
                data=R.read(path,c['file_bytes']); value=data.decode('utf-8')
                ev['payload']['transcript_snapshot']={'text':value,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data),'observed_at_ns':time.time_ns(),'complete':False}
            except (OSError,ValueError,UnicodeError,TypeError): ev['flags'].append('transcript_unavailable')
    return append_event(c,R,ev)


def append_event(c,R,ev,timeout=0.3):
    raw=json.dumps(ev,ensure_ascii=True,allow_nan=False,separators=(',',':')).encode()
    with database(c,R,timeout=timeout) as db, db:
        if db.execute('SELECT 1 FROM events WHERE id=?',(ev['event_id'],)).fetchone(): return ev
        # Logical bytes counter and physical page cap; no history scan in the journal hot path.
        used=get(db,'event_bytes',0)
        if len(raw)>c['file_bytes']:
            ev['payload']={}; ev['flags'].append('envelope_oversize'); raw=json.dumps(ev,ensure_ascii=True,separators=(',',':')).encode()
        # The compatibility writer still accounts for actual retained files; cache
        # its size separately for the general hook path. Reserve rollback overhead.
        legacy=get(db,'legacy_bytes',0)
        page=db.execute('PRAGMA page_size').fetchone()[0]; pages=db.execute('PRAGMA page_count').fetchone()[0]
        if len(raw)>c['file_bytes'] or used+len(raw)>c['quota_bytes'] or max(pages*page,(pages-db.execute('PRAGMA freelist_count').fetchone()[0])*page+len(raw)+4*page)+legacy>c['quota_bytes']:
            put(db,'dropped_quota',get(db,'dropped_quota',0)+1); return None
        # Reserve space for SQLite overhead and legacy compatibility files. This is
        # a conservative logical cap, not a guaranteed filesystem quota.
        db.execute('INSERT INTO events(id,session,op_key,data) VALUES(?,?,?,?)',(ev['event_id'],ev['session_id'],operation_key(ev),raw))
        put(db,'event_bytes',used+len(raw))
        if 'payload_oversize' in ev['flags'] or 'envelope_oversize' in ev['flags']: put(db,'dropped_payload',get(db,'dropped_payload',0)+1)
    return ev


POLICY_OPERATIONS = frozenset({'shell','skill.injection','ide.execution','unknown', *('shell.'+n for n in ('files','search','read','stat','git-status','git-diff','git-log','git-show'))})
POLICY_REASONS = frozenset({'invalid_event','actor_conflict','unaffected_actor','skill_shell_not_authorised','unknown_actor','ide_execution_not_authorised','unexpected_tool','shell_disabled','invalid_tool_input','unsafe_execution_option','root_not_admitted','wrapper_required','validated_operation'})


def capture_policy(c,R,event,role,profile,result,version):
    """Append metadata through the existing journal; never copy native payloads."""
    if c['mode']=='off':return None
    if profile not in ('disabled','read-only','inherited') or version not in ('1.5.7.1-RC1','1.5.7.1','1.5.7.2','1.5.7.3','1.5.7.4','1.5.7.5','1.6-Beta1'):return None
    verdict,reason,operation=result
    if verdict not in ('defer','deny','unavailable') or reason not in POLICY_REASONS or operation not in POLICY_OPERATIONS:return None
    def safe_id(value):return value if isinstance(value,str) and SAFE_ID.fullmatch(value) else None
    session=safe_id(event.get('session_id'))
    if not session:return None
    aid=safe_id(event.get('agent_id')); raw=event.get('agent_type')
    name=raw.lower() if isinstance(raw,str) and raw.lower() in SPECIALISTS else None
    if role in SPECIALISTS:
        if raw is not None and name!=role:name=None
        else:name=role
    actor='subagent' if aid and name else 'unknown'
    # Unknown actor must not bypass per-agent exclusions or become root.
    if actor=='unknown' and (restricted(c) or not c.get('capture_all')):return None
    level=policy(c,actor,name)
    if level=='off':return None
    hook=event.get('hook_event_name')
    if hook not in ('PreToolUse','PreSkillShellCommand'):return None
    tid=safe_id(event.get('tool_use_id')) if hook=='PreToolUse' else None
    tool=event.get('tool_name') if hook=='PreToolUse' else None
    if tool not in ('Bash','mcp__ide__executeCode'):tool=None
    attrs={'tool_name':tool,'requested_agent_type':None,'requested_model':None,'model':None,'permission_mode':None,'resume_requested':False,'effort':None,'session_source':None,
           'policy_decision':verdict,'policy_reason':reason,'policy_operation':operation,'shell_profile':profile,'policy_version':version}
    ev={'schema_version':2,'event_type':'policy.decision','source':{'harness':'claude-code','hook':hook,'host_version':None,'profile':'readonly-policy-v1'},
        'project_id':digest('project',c['project']),'session_id':session,'prompt_id':safe_id(event.get('prompt_id')),'actor_id':aid,'actor_kind':actor,'agent_type':name,'tool_use_id':tid,'target_agent_id':None,
        'native_trace_id':None,'native_span_id':None,'observed_at_ns':time.time_ns(),'capture_level':'metadata','outcome':'observed','attributes':attrs,'flags':(['missing_actor_id'] if not aid else ['actor_identity_unverified'] if actor=='unknown' else []),'payload':{}}
    # The skill command ID is a separate coordinate, never a transcript tool ID.
    skill_id=(safe_id(event.get('skill_command_id')) or safe_id(event.get('tool_use_id'))) if hook=='PreSkillShellCommand' else None
    if skill_id:attrs['skill_command_id']=skill_id
    identity={k:v for k,v in ev.items() if k!='observed_at_ns'}
    ev['event_id']=digest('policy',identity,skill_id) if tid or skill_id else uuid.uuid4().hex
    return append_event(c,R,ev,timeout=0)


def events(db,session=None):
    sql='SELECT seq,data FROM events'; params=()
    if session is not None: sql+=' WHERE session=?'; params=(session,)
    for seq,raw in db.execute(sql+' ORDER BY seq',params): yield seq,json.loads(raw)


def compatible_terminal(start, end):
    """Observed request/terminal compatibility, not semantic success or authority."""
    if (any(start[k] != end[k] for k in ('project_id','session_id','actor_kind','actor_id','tool_use_id'))
            or start['actor_kind']=='unknown' or (start['actor_kind']=='subagent' and not start['actor_id'])
            or not start['tool_use_id'] or not start['attributes']['tool_name']
            or start['attributes']['tool_name'] != end['attributes']['tool_name']
            or (start['prompt_id'] and end['prompt_id'] and start['prompt_id'] != end['prompt_id'])
            or end['observed_at_ns'] < start['observed_at_ns']):
        return False
    a,b = (x['attributes']['requested_agent_type'] for x in (start,end))
    if a and b and a != b:
        return False
    if start['event_type']=='delegation.requested':
        allowed = {'delegation.result':('completed','async_launched','unknown_result'),
                   'delegation.failed':('observed_failure',),'tool.denied':('observed_failure',)}
    elif start['event_type']=='tool.requested':
        allowed = {'tool.completed':('observed_success',),'tool.failed':('observed_failure',),
                   'tool.denied':('observed_failure',),'handback.observed':('observed_success',)}
    else:
        return False
    return end['outcome'] in allowed.get(end['event_type'],())


def graph(rows):
    """Evidence graph: tool pairing scoped by caller; child binding only unique returned ID."""
    es=sorted([e for _,e in rows],key=lambda e:e['event_id']); nodes={}; edges={}; operations={}; candidates={}
    def node(kind,*ids,**extra):
        i=digest(kind,*ids); nodes.setdefault(i,{'id':i,'kind':kind,**extra}); return i
    def edge(a,b,kind,ev,confidence='verified'):
        if a==b: return
        k=(a,b,kind); x=edges.setdefault(k,{'from':a,'to':b,'kind':kind,'confidence':confidence,'evidence':[],'algorithm_version':1})
        if ev not in x['evidence']: x['evidence'].append(ev)
    for e in es:
        s=e['session_id']; p=e['project_id']; eid=e['event_id']; aid=e['actor_id']; prompt=e['prompt_id']
        sn=node('session',p,s,session_id=s)
        inter=node('interaction',p,s,prompt or eid,prompt_id=prompt,provisional=not bool(prompt)); edge(sn,inter,'contains',eid,'verified' if prompt else 'unlinked')
        actor=node('actor',p,s,e['actor_kind'],aid if aid else ('root' if e['actor_kind']=='root' else eid),actor_id=aid,actor_kind=e['actor_kind'])
        if e['agent_type']: nodes[actor].setdefault('names',[]); nodes[actor]['names']=sorted(set(nodes[actor]['names']+[e['agent_type']]))
        edge(sn,actor,'contains',eid)
        observation=node('observation',eid,event_id=eid,event_type=e['event_type'],observed_at_ns=e['observed_at_ns'],outcome=e['outcome'])
        edge(inter,observation,'contains',eid,'verified' if prompt else 'unlinked'); edge(actor,observation,'observes',eid)
        if e['event_type']!='policy.decision' and e['tool_use_id'] and e['attributes']['tool_name']:
            op=node('operation',p,s,e['actor_kind'],aid,e['tool_use_id'],tool_use_id=e['tool_use_id'],actor_id=aid,tool_name=e['attributes']['tool_name'])
            operations.setdefault(op,[]).append(e); edge(actor,op,'executes',eid); edge(op,observation,'contains',eid)
            if e['target_agent_id'] and e['event_type']=='delegation.result' and e['outcome'] in ('completed','async_launched'):
                target=node('actor',p,s,'subagent',e['target_agent_id'],actor_id=e['target_agent_id'],actor_kind='subagent'); candidates.setdefault(target,{}).setdefault(op,[]).append(eid)
    for op,obs in operations.items():
        starts=[e for e in obs if e['event_type'].endswith('requested')]; ends=[e for e in obs if e['event_type'] in ('tool.completed','tool.failed','tool.denied','delegation.result','delegation.failed','handback.observed')]
        nodes[op]['delegation']=any(e['event_type'].startswith('delegation.') for e in obs)
        incompatible=any(e['actor_kind']=='unknown' or (e['actor_kind']=='subagent' and not e['actor_id']) for e in obs) or len({e['prompt_id'] for e in obs if e['prompt_id']})>1 or len({e['attributes']['tool_name'] for e in obs})>1 or len({e['attributes']['requested_agent_type'] for e in obs if e['attributes']['requested_agent_type']})>1
        if len(starts)==len(ends)==1:
            incompatible |= not compatible_terminal(starts[0],ends[0])
        nodes[op]['status']='paired' if len(starts)==len(ends)==1 and not incompatible else ('ambiguous' if incompatible or len(starts)>1 or len(ends)>1 else 'partial')
        nodes[op]['terminal_outcome']=ends[0]['event_type'] if nodes[op]['status']=='paired' else 'unknown'
        nodes[op]['host_outcome']=ends[0]['outcome'] if nodes[op]['status']=='paired' else 'unknown'
        nodes[op]['actor_kind']=obs[0]['actor_kind']
        nodes[op]['evidence']=sorted(e['event_id'] for e in obs)
    # Actor ancestry only from unique delegation evidence; reject cycles including self-parent.
    parents={}
    for target,opts in candidates.items():
        if len(opts)!=1: nodes[target]['correlation']='ambiguous'; continue
        op,ids=next(iter(opts.items())); obs=operations[op]; source=next((x['from'] for x in edges.values() if x['to']==op and x['kind']=='executes'),None)
        requested={e['attributes']['requested_agent_type'] for e in obs if e['attributes']['requested_agent_type']}
        actual=set(nodes[target].get('names',[]))
        if not source or nodes[op]['status']!='paired' or (requested and actual and not {x.lower() for x in requested}&{x.lower() for x in actual}) or any(e['attributes']['resume_requested'] for e in obs): nodes[target]['correlation']='ambiguous'; continue
        parents[target]=(source,op,ids)
    for target,(source,op,ids) in parents.items():
        seen={target}; cur=source
        while cur in parents and cur not in seen: seen.add(cur); cur=parents[cur][0]
        if cur in seen: nodes[target]['correlation']='ambiguous'; continue
        nodes[target]['correlation']='verified'
        for eid in ids: edge(op,target,'invokes',eid)
    for n in nodes.values():
        if n['kind']=='actor' and n['actor_kind']!='root': n.setdefault('correlation','unlinked')
    return {'schema_version':2,'nodes':sorted(nodes.values(),key=lambda n:n['id']),'edges':sorted(edges.values(),key=lambda e:(e['from'],e['to'],e['kind'])),'coverage':'observed_hooks_only','usage':'unknown'}


def record_drop(project,R,reason):
    # A separate nonblocking control lock avoids waiting on a contested journal.
    # If the filesystem itself is unavailable this remains a lower bound.
    import fcntl
    base=R.project_state(project)
    if not base.exists(): return False
    try:
        R.physical(base,private=True)
        lock=base/'health.lock'; fd=os.open(lock,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        try:
            s=R.safe_file(lock,True); t=os.fstat(fd)
            if (s.st_dev,s.st_ino)!=(t.st_dev,t.st_ino): return False
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            cfg=R.config(base)
            if not cfg or cfg['mode']=='off': return False
            path=base/'health.json'
            try: health=R.load(path,private=True)
            except FileNotFoundError: health={}
            health[reason]=min(2**63-1,int(health.get(reason,0))+1)
            R.atomic(path,R.encoded(health))
            return True
        finally: os.close(fd)
    except Exception: return False


def refresh_legacy_bytes(c,R):
    with database(c,R,False) as db:
        if db is not None:
            with db: put(db,'legacy_bytes',sum(R.safe_file(f,private=True).st_size for d in ('invocations','lifecycle') for f in (R.log_dir(c)/d).rglob('*') if f.is_file() and not f.is_symlink()))


def journal_prune(c,R,args):
    if args.apply and c['mode']!='off': raise ValueError('disable recording before journal pruning')
    days=args.older_than_days or c['retention_days']
    if not 1<=days<=36500: raise ValueError('invalid retention')
    cutoff=time.time_ns()-days*86400*10**9
    protected={m['session_id'] for _,m in R.records(c)}
    with database(c,R,False) as db:
        if db is None: return {'selected':[],'deleted':0}
        if db.execute("SELECT 1 FROM outbox WHERE state!='accepted' LIMIT 1").fetchone(): raise ValueError('pending or quarantined outbox: resolve before pruning journal')
        cursor=get(db,'remote_cursor',0); remote=c.get('logging',{}).get('mode')=='both'
        chosen=[]
        for session, in db.execute('SELECT DISTINCT session FROM events ORDER BY session'):
            if session in protected: continue
            rows=list(events(db,session))
            if rows and max(e['observed_at_ns'] for _,e in rows)<cutoff and (not remote or max(i for i,_ in rows)<=cursor): chosen.append(session)
        if args.apply:
            with db:
                for session in chosen: db.execute('DELETE FROM events WHERE session=?',(session,))
                put(db,'event_bytes',db.execute('SELECT coalesce(sum(length(data)),0) FROM events').fetchone()[0])
        return {'selected':chosen,'deleted':len(chosen) if args.apply else 0,'physical_reclamation':'SQLite pages reused; no automatic VACUUM'}


def query(c,R,action,args):
    with database(c,R,False) as db:
        if db is None:
            if action=='health': return {'journal_events':0,'coverage':'no_journal','observed_denial_events':0,'actual_denials':'unknown','unavailable_tool_calls':'unknown'}
            return [] if action=='sessions' else {'nodes':[],'edges':[],'coverage':'no_journal'}
        if action=='health':
            return {'journal_events':db.execute('SELECT count(*) FROM events').fetchone()[0],'event_bytes':get(db,'event_bytes',0),'dropped_quota':get(db,'dropped_quota',0),'dropped_payload':get(db,'dropped_payload',0),'coverage':'best_effort_lower_bound','observed_denial_events':sum(e['event_type']=='tool.denied' for _,e in events(db)), 'actual_denials':'unknown','unavailable_tool_calls':'unknown'}
        if action=='sessions':
            result=[]
            for s,n in db.execute('SELECT session,count(*) FROM events GROUP BY session ORDER BY session'):
                observed=[e for _,e in events(db,s)]; g=graph(enumerate(observed))
                result.append({'session_id':s,'events':n,'first_observed_ns':min(e['observed_at_ns'] for e in observed),'last_observed_ns':max(e['observed_at_ns'] for e in observed),'interactions':sum(x['kind']=='interaction' and not x['provisional'] for x in g['nodes']),'agents':sum(x['kind']=='actor' and x['actor_kind']!='root' for x in g['nodes']),'incomplete':sum(x.get('status') in ('partial','ambiguous') or x.get('correlation') in ('unlinked','ambiguous') for x in g['nodes']),'usage':'unknown'})
            return result
        rows=list(events(db,getattr(args,'session',None)))
        if action=='trace':
            rows=[(i,e) for i,e in rows if e['prompt_id']==args.interaction or digest('interaction',e['project_id'],e['session_id'],e['prompt_id'] or e['event_id'])==args.interaction]
            if len({e['session_id'] for _,e in rows})>1: raise ValueError('ambiguous prompt ID; specify --session')
            if rows:
                all_rows=list(events(db,rows[0][1]['session_id'])); g=graph(all_rows)
                nodes={n['id']:n for n in g['nodes']}; selected={e['event_id'] for _,e in rows}
                visited={n['id'] for n in nodes.values() if n['kind']=='observation' and n['event_id'] in selected}
                changed=True
                while changed:
                    previous=len(visited)
                    for edge in g['edges']:
                        if edge['confidence']!='verified': continue
                        a,b=edge['from'],edge['to']; ak,bk=nodes[a]['kind'],nodes[b]['kind']
                        if edge['kind']=='contains' and ak=='operation' and b in visited: visited.add(a)
                        if a in visited and ((ak=='operation' and edge['kind'] in ('contains','invokes')) or (ak=='actor' and nodes[a]['actor_kind']=='subagent' and edge['kind'] in ('executes','observes'))): visited.add(b)
                    changed=len(visited)!=previous
                linked={nodes[i]['event_id'] for i in visited if nodes[i]['kind']=='observation'}
                rows=[(i,e) for i,e in all_rows if e['event_id'] in linked]
        if action=='session-export':
            if not args.ack_sensitive: raise ValueError('explicit --ack-sensitive required')
            p=Path(os.path.abspath(args.output)); R.physical(p.parent)
            if R.overlaps(p,Path(c['project'])) or R.overlaps(p,R.state_base()) or R.overlaps(p,R.log_dir(c)): raise ValueError('export must be outside project and state')
            data=R.encoded({'schema_version':2,'record_type':'observed_session','ground_truth':False,'requires_human_review':True,'graph':graph(rows),'events':[e for _,e in rows]})
            import tempfile
            fd,tmp=tempfile.mkstemp(prefix='.session-export-',dir=p.parent)
            try:
                with os.fdopen(fd,'wb') as f: f.write(data); f.flush(); os.fsync(f.fileno())
                os.link(tmp,p,follow_symlinks=False)
            finally: os.unlink(tmp)
            return {'output':str(p),'events':len(rows)}
        return graph(rows)
