"""Explicit, bounded capability observations and selected native MCP probes.

A direct stdio probe is not a Claude worker invocation. Imported evaluation
observations are scoped to their frozen fixture/client and never certify the
live harness. No arbitrary configuration payload is emitted.
"""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys

from cbm_protocol import Session, strict_json
import cbm_state as fs
from claude_scopes import NAME, command_identity, load_scope
import install

SHA=re.compile(r'[a-f0-9]{64}\Z')
RUN=re.compile(r'[a-f0-9]{32}\Z')
TOOL=re.compile(r'[A-Za-z0-9_-]{1,256}\Z',re.ASCII)


def private(path,directory=False):
    p=fs.checked(Path(path).absolute());st=p.lstat()
    if st.st_uid!=os.geteuid() or st.st_mode&0o077 or (not stat.S_ISDIR(st.st_mode) if directory else not stat.S_ISREG(st.st_mode) or st.st_nlink!=1):raise ValueError('private observation path required')
    return p


def observed_run(path,target,max_age=3600):
    """Recheck the actual private run database and referenced evidence.

    Rebuild actor/terminal correlations from the original sanitised records
    and protected journal, not the candidate's claimed result or a free-form
    JSON status file. Target definition equality is checked separately.
    """
    root=Path(__file__).resolve().parents[1]
    for p in (root/'evals',root/'evals/harness'):
        if str(p) not in sys.path:sys.path.insert(0,str(p))
    from cases import CASES, digest
    from evidence import verify_artifacts
    from runtime_grade import actor_grade
    import store
    import stream_audit
    from treatments import effective
    path=Path(path)
    if not path.is_dir() and path.name!='run.sqlite3':raise ValueError('exact run database or directory required')
    path=private(path,True) if path.is_dir() else private(private(path).parent,True)
    if not RUN.fullmatch(path.name):raise ValueError('observation must be an owned evaluation run directory')
    dbpath=private(path/'run.sqlite3'); lock=private(path/'lock')
    if dbpath.stat().st_size>128*1024*1024:raise ValueError('observation database size bound')
    fd=os.open(lock,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
        if any(os.path.lexists(str(dbpath)+s) for s in ('-journal','-wal','-shm')):raise ValueError('observation has unresolved database sidecars')
        db=sqlite3.connect(dbpath.as_uri()+'?mode=ro&immutable=1',uri=True)
        try:
            db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
            schema=db.execute('PRAGMA user_version').fetchone()[0]
            if schema not in (2,3):raise ValueError('unsupported observation database schema')
            ident,raw_plan,raw_fp,seal=db.execute('SELECT id,plan,fingerprint,metadata_sha256 FROM run').fetchone()
            plan=strict_json(raw_plan);fingerprint=strict_json(raw_fp)
            if ident!=path.name or seal!=digest({'id':ident,'plan':plan,'fingerprint':fingerprint}) or plan['case_digest']!=digest(CASES):raise ValueError('observation identity or current catalogue mismatch')
            jobs={tuple(j) for j in plan['jobs']};cases={c['id']:c for c in CASES};attempts=[]
            for row in db.execute('SELECT id,case_id,repetition,status,verdict,cost,details FROM attempts LIMIT 4001'):
                aid,cid,rep,status,verdict,cost,details=row
                if not RUN.fullmatch(aid) or (cid,rep) not in jobs or cid not in cases:raise ValueError('invalid observation attempt membership')
                details=strict_json(details)
                attempts.append({**details,'attempt_id':aid,'case_id':cid,'repetition':rep,'status':status,'verdict':verdict,'cost_usd':cost})
            if len(attempts)>4000:raise ValueError('observation attempt bound')
            store.verify(db,attempts)
            if verify_artifacts(path,attempts)['issues']:raise ValueError('observation evidence changed')
            items=[]; now=datetime.now(timezone.utc)
            for attempt in attempts:
                if attempt['status']!='completed' or attempt.get('treatment','tokenmiser')!='tokenmiser':continue
                aid=attempt['attempt_id'];refs={x['path']:x for x in attempt.get('artifacts',[])}
                if not all(aid+s in refs for s in ('.stdout','.journal')):continue
                stdout=fs.read(path/(aid+'.stdout'),16*1024*1024); journal_raw=fs.read(path/(aid+'.journal'),16*1024*1024)
                if any(hashlib.sha256(raw).hexdigest()!=refs[aid+s]['sha256'] for raw,s in ((stdout,'.stdout'),(journal_raw,'.journal'))):raise ValueError('observation bytes changed')
                journal=strict_json(journal_raw);audit=stream_audit.audit(stdout)
                records=[stream_audit.decode_stream_line(line) for line in stdout.splitlines() if line.strip()]
                c=effective(cases[attempt['case_id']],plan.get('settings',{}).get('comparison','tokenmiser'),plan.get('settings',{}).get('execution'))
                actors={}; tree=attempt.get('assurance',{}).get('candidate_sha256')
                outcome,_=actor_grade(c,records,audit,journal,tree,actors)
                # A failed or unknown overall actor graph is never used as
                # proof of a successful capability, but remains a gap.
                if outcome!='pass':continue
                observed_at=attempt.get('finished_at');fresh=False
                if isinstance(observed_at,str):
                    ts=datetime.fromisoformat(observed_at.replace('Z','+00:00'))
                    if ts.tzinfo is not None:fresh=0<=(now-ts).total_seconds()<=max_age
                for op in actors.get('operations',[]):
                    role=op.get('role');tool=op.get('tool')
                    if role not in install.selected_agent_names() or not isinstance(tool,str) or not TOOL.fullmatch(tool):continue
                    definition=attempt.get('rendered_agents',{}).get(role,{}).get('sha256');raw=install.read(target,'.claude/agents/'+role+'.md')
                    same=isinstance(definition,str) and raw is not None and install.digest(raw)==definition
                    items.append({'role':role,'capability':tool,'actor_id':op['actor_id'],'tool_use_id':op['tool_use_id'],'request_frame_id':op['request_frame_id'],'terminal_frame_id':op['terminal_frame_id'],'terminal':op['terminal'],'observed_at':observed_at,'fresh':fresh,'definition_match':same,'attempt_id':aid,'source':'verified stored stream and fixture hook correlation','scope':'synthetic fixture / evaluated client; live target not observed','requested':'recorded definition','load_identity':'unknown','registration_scope':'unknown','approval':'unknown','connection':'not assessed for live target','discovery':'unknown','invoked':'observed','effect':'fixture actor gate passed','coverage':'selected fixture only'})
                    if len(items)>10000:raise ValueError('observation projection bound')
            return {'run_id':ident,'observations':items,'runtime_fingerprint':digest(fingerprint),'scope':'evaluation only; native client identity and target readiness not established','validated_evidence':True,'target_runtime_readiness':False}
        finally:db.close()
    finally:os.close(fd)


def requirements(observed,roles,capabilities,evaluation_scope=False):
    selected=roles or sorted({r['role'] for r in observed.get('observations',[])})
    gates=[]
    for role in selected:
        for capability in capabilities or ['any-observed']:
            rows=[r for r in observed.get('observations',[]) if r['role']==role and (capability=='any-observed' or r['capability']==capability)]
            valid=[r for r in rows if r['fresh'] and r['definition_match'] and r['terminal']=='reported-success']
            status='verified-evaluation-invocation' if valid and evaluation_scope else 'native-unverified' if valid else 'stale-or-different-definition' if rows else 'unknown'
            gates.append({'role':role,'capability':capability,'status':status,'evidence':[{'attempt_id':r['attempt_id'],'tool_use_id':r['tool_use_id']} for r in valid]})
    return {'gates':gates,'status':'verified-evaluation-only' if gates and all(g['status']=='verified-evaluation-invocation' for g in gates) else 'unknown','live_target_readiness':False}


def probe(root,home,name,config_dir,expected,allow_network=False,allow_auth=False,allow_auto_index=False,registration_sha256=None):
    """Probe exactly one reviewed stdio registration; no other client startup.

    Opening a native frontend may start a daemon, authenticate or index. All
    three possible effects require explicit admission. This is not an egress
    sandbox or approval of a foreign command. No raw arguments/env/results
    are returned. Remote transports and unresolved identities are refused.
    """
    if not isinstance(name,str) or not NAME.fullmatch(name) or not isinstance(expected,str) or not SHA.fullmatch(expected) or not all((allow_network,allow_auth,allow_auto_index)):raise ValueError('exact reviewed registration and explicit network/auth/auto-index admission required')
    _,_,regs,aliases=load_scope(root,home,config_dir)
    if aliases or config_dir is not None:raise ValueError('ambiguous effective registration sources')
    entries=[(scope,m[name]) for scope,m in regs.items() if name in m]
    if len(entries)!=1:raise ValueError('unique selected declared registration required')
    scope,entry=entries[0]
    # Digest non-secret reviewed executable and args; config digest including
    # secrets is deliberately not emitted or required. Explicit env overrides
    # refused; the native tool may use admitted existing local login state.
    identity=command_identity(entry)
    args=entry.get('args',[])
    if not identity or entry.get('env',{}) or set(entry)-{'type','command','args','env'} or not isinstance(args,list) or len(args)>64 or any(not isinstance(v,str) or len(v)>4096 or '$' in v or any(ord(c)<32 for c in v) for v in args):raise ValueError('unresolved or unreviewed native registration')
    binary=Path(identity[0]);raw=fs.read(binary,512*1024*1024)
    reviewed=hashlib.sha256(json.dumps({'scope':scope,'name':name,'command':str(binary),'args':args},sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()).hexdigest()
    if not isinstance(registration_sha256,str) or not SHA.fullmatch(registration_sha256) or reviewed!=registration_sha256:raise ValueError('exact reviewed registration arguments required')
    if hashlib.sha256(raw).hexdigest()!=expected:raise ValueError('selected executable differs from reviewed bytes')
    env={k:os.environ[k] for k in ('PATH','LANG','LC_ALL','LC_CTYPE','TZ') if k in os.environ};env['HOME']=str(home)
    try:
        with Session([str(binary),*args],root,env,timeout=5,total_timeout=20,negotiate=True) as session:
            tools=session.tools()
            if len(tools)>4096 or any(not TOOL.fullmatch(t) for t in tools):raise ValueError('unsafe tool catalogue')
            return {'server':name,'declared_scope':scope,'connection':'native-stdio-handshake-observed','discovery':'native-tools-list-observed','tool_names':sorted(tools),'protocol':session.protocol,'approval':'unknown','effective_claude_connection':'unknown','actor_invocation':'not-run','effect':'not-run','scope':'one selected reviewed native declaration'}
    except (OSError,ValueError,TimeoutError,EOFError,RecursionError):
        return {'server':name,'declared_scope':scope,'connection':'failed-or-incompatible','discovery':'unknown','approval':'unknown','effective_claude_connection':'unknown','actor_invocation':'not-run'}
