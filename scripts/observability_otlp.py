"""OTLP/HTTP JSON exporter. Imported only by explicit operator commands."""
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
import fcntl
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
from pathlib import Path
import random
import re
import secrets
import signal as signals
import ssl
import threading
import time
from urllib.parse import urlsplit

import observability as O

SIGNALS=('logs','traces','metrics')
TEXT_FIELDS=('prompt','delegation_prompt','final_message','parent_tool_text','handback')
MAX_BODY=1024*1024
MAX_RESPONSE=4*1024*1024


def endpoint(value,allow_http=False):
    if not isinstance(value,str) or len(value)>2048 or any(ord(x)<33 for x in value): raise ValueError('invalid endpoint')
    u=urlsplit(value)
    if u.scheme not in ('http','https') or not u.hostname or u.username is not None or u.password is not None or u.query or u.fragment or '\\' in value: raise ValueError('invalid endpoint')
    if u.scheme=='http':
        try: loop=ipaddress.ip_address(u.hostname).is_loopback
        except ValueError: loop=u.hostname=='localhost'
        if not allow_http or not loop: raise ValueError('HTTP requires explicit loopback development option')
    if u.port is not None and not 1<=u.port<=65535: raise ValueError('invalid port')
    return value.rstrip('/')


def binding(cfg):
    return O.digest('destination',cfg)


def credential(cfg):
    env=cfg.get('auth_header_env')
    if not env: return None
    val=os.environ.get(env)
    if not val or len(val)>8192 or '\r' in val or '\n' in val: raise ValueError('credential unavailable or invalid')
    return val


def pseudonym(secret,*parts,n=32):
    return hmac.new(bytes.fromhex(secret),json.dumps(parts,ensure_ascii=True).encode(),hashlib.sha256).hexdigest()[:n]


def anyvalue(value):
    if isinstance(value,bool): return {'boolValue':value}
    if isinstance(value,int): return {'intValue':str(value)}
    return {'stringValue':str(value)}


def attrs(values): return [{'key':k,'value':anyvalue(v)} for k,v in sorted(values.items()) if v is not None]


def envelope(signal,items):
    cap={'logs':'Logs','traces':'Spans','metrics':'Metrics'}[signal]
    records={'logs':'logRecords','traces':'spans','metrics':'metrics'}[signal]
    return json.dumps({'resource'+cap:[{'resource':{'attributes':attrs({'service.name':'tokenmiser'})},'scope'+cap:[{'scope':{'name':'tokenmiser.observability','version':'1.4.0'},records:items}]}]},separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()


def log_record(e,secret,cfg):
    # Never copy generic attributes. Host IDs/custom names are untrusted text.
    p,s=e['project_id'],e['session_id']; a={'tokenmiser.event':e['event_type'],'tokenmiser.event_id':pseudonym(secret,e['event_id']),
        'tokenmiser.project':pseudonym(secret,p),'tokenmiser.session':pseudonym(secret,p,s),
        'tokenmiser.actor_kind':e['actor_kind'],'tokenmiser.outcome':e['outcome'],'tokenmiser.capture_level':e['capture_level']}
    if e['prompt_id']: a['tokenmiser.interaction']=pseudonym(secret,p,s,e['prompt_id'])
    if e['actor_id']: a['tokenmiser.actor']=pseudonym(secret,p,s,e['actor_id'])
    if e['target_agent_id']: a['tokenmiser.target_actor']=pseudonym(secret,p,s,e['target_agent_id'])
    model=e['attributes'].get('model')
    if isinstance(model,str) and re.fullmatch(r'claude-(haiku|sonnet|opus)(-[0-9]{1,2}){0,2}(-[0-9]{8})?',model): a['tokenmiser.model']=model
    if e['attributes'].get('effort') in ('low','medium','high','xhigh','max'): a['tokenmiser.calling_effort']=e['attributes']['effort']
    if e['tool_use_id']: a['tokenmiser.operation']=pseudonym(secret,p,s,e['actor_id'],e['tool_use_id'])
    if e['event_type']=='policy.decision':
        for key,allowed in (('policy_decision',('defer','deny','unavailable')),('policy_reason',O.POLICY_REASONS),('policy_operation',O.POLICY_OPERATIONS),('shell_profile',('disabled','read-only','inherited')),('policy_version',('1.5.7.1-RC1','1.5.7.1','1.5.7.2','1.5.7.3','1.5.7.4','1.5.7.5','1.6-Beta1'))):
            if e['attributes'].get(key) in allowed:a['tokenmiser.'+key]=e['attributes'][key]
    if cfg.get('native_join'):
        for key,val in (('session.id',s),('prompt.id',e['prompt_id']),('tool_use_id',e['tool_use_id']),('agent.id',e['actor_id'])):
            if val and O.SAFE_ID.fullmatch(val): a[key]=val
    if cfg.get('names') and e['agent_type']: a['tokenmiser.agent_type']=e['agent_type']
    for k in cfg.get('text_fields',[]):
        v=e['payload'].get(k)
        if isinstance(v,str):
            for literal in cfg.get('redactions',[]): v=v.replace(literal,'[REDACTED]')
            a['tokenmiser.text.'+k]=v[:4096]
    result={'timeUnixNano':str(e['observed_at_ns']),'observedTimeUnixNano':str(e['observed_at_ns']),
            'body':{'stringValue':e['event_type']},'attributes':attrs(a)}
    if e['prompt_id']: result['traceId']=pseudonym(secret,'trace',p,s,e['prompt_id'])
    return result


def span_record(start,end,secret):
    p,s=start['project_id'],start['session_id']; prompt=start['prompt_id']; actor=start['actor_id']; tool=start['tool_use_id']
    if (not prompt or end['prompt_id']!=prompt or not O.compatible_terminal(start,end)
            or end['outcome'] in ('async_launched','unknown_result')): return None
    # Derived spans never claim native parents. Graph edges are separately retained.
    return {'traceId':pseudonym(secret,'trace',p,s,prompt),'spanId':pseudonym(secret,'span',p,s,actor,tool,n=16),
            'name':'delegation' if start['event_type']=='delegation.requested' else 'tool', 'kind':1,
            'startTimeUnixNano':str(start['observed_at_ns']),'endTimeUnixNano':str(end['observed_at_ns']),
            'status':{'code':2 if end['outcome']=='observed_failure' else 0},'attributes':attrs({'tokenmiser.derived':True,'tokenmiser.outcome':end['outcome'],'tokenmiser.operation':pseudonym(secret,p,s,actor,tool)})}


def project(db,cfg):
    cursor=O.get(db,'remote_cursor',0); secret=O.get(db,'remote_secret'); bound=binding(cfg)
    rows=list(db.execute('SELECT seq,data FROM events WHERE seq>? ORDER BY seq LIMIT 64',(cursor,)))
    if not rows: return 0
    events=[json.loads(x[1]) for x in rows]; logs=[]; spans=[]; emitted=[]; last=cursor
    for (seq,_),e in zip(rows,events):
        candidate=log_record(e,secret,cfg)
        if len(envelope('logs',logs+[candidate]))>MAX_BODY: break
        logs.append(candidate); last=seq
        if e['event_type'] in ('tool.completed','tool.failed','tool.denied','delegation.result','delegation.failed') and e['tool_use_id'] and e['outcome']!='async_launched':
            matches=[json.loads(row[0]) for row in db.execute('SELECT data FROM events WHERE op_key=?',(O.operation_key(e),))]
            starts=[x for x in matches if x['event_type'].endswith('requested')]; ends=[x for x in matches if x['event_type'] in ('tool.completed','tool.failed','tool.denied','delegation.result','delegation.failed')]
            if len(starts)==len(ends)==1 and starts[0]['observed_at_ns']>=O.get(db,'remote_enabled_ns',0) and starts[0]['attributes']['tool_name']==ends[0]['attributes']['tool_name'] and (starts[0]['attributes']['requested_agent_type']==ends[0]['attributes']['requested_agent_type'] or ends[0]['event_type']=='tool.denied' and ends[0]['attributes']['requested_agent_type'] is None):
                sp=span_record(starts[0],ends[0],secret)
                if sp and not db.execute('SELECT 1 FROM emitted WHERE id=?',(sp['spanId'],)).fetchone() and sp['spanId'] not in emitted:
                    spans.append(sp); emitted.append(sp['spanId'])
        if e['event_type'] in ('root.stopped','root.failed') and e['actor_kind']=='root' and e['prompt_id']:
            observed=[x for _,x in O.events(db,e['session_id']) if x['prompt_id']==e['prompt_id'] and x['actor_kind']=='root']
            starts=[x for x in observed if x['event_type']=='prompt.submitted']; ends=[x for x in observed if x['event_type'] in ('root.stopped','root.failed')]
            if len(starts)==len(ends)==1 and starts[0]['observed_at_ns']>=O.get(db,'remote_enabled_ns',0) and starts[0]['observed_at_ns']<=ends[0]['observed_at_ns']:
                trace=pseudonym(secret,'trace',e['project_id'],e['session_id'],e['prompt_id']); span=pseudonym(secret,'interaction',trace,n=16)
                if not db.execute('SELECT 1 FROM emitted WHERE id=?',(span,)).fetchone() and span not in emitted:
                    spans.append({'traceId':trace,'spanId':span,'name':'interaction','kind':1,'startTimeUnixNano':str(starts[0]['observed_at_ns']),'endTimeUnixNano':str(ends[0]['observed_at_ns']),'status':{'code':2 if e['event_type']=='root.failed' else 0},'attributes':attrs({'tokenmiser.derived':True})}); emitted.append(span)
    if not logs: raise ValueError('projection cannot fit batch')
    count=O.get(db,'remote_event_count',0)+len(logs)
    metrics=[{'name':'tokenmiser.observed.events','unit':'1','sum':{'aggregationTemporality':2,'isMonotonic':True,'dataPoints':[{'startTimeUnixNano':str(O.get(db,'remote_enabled_ns')),'timeUnixNano':str(time.time_ns()),'asInt':str(count)}]}}]
    batches=[('logs',envelope('logs',logs)),('metrics',envelope('metrics',metrics))]
    if spans: batches.append(('traces',envelope('traces',spans)))
    queued=db.execute('SELECT coalesce(sum(length(body)),0) FROM outbox').fetchone()[0]
    if queued+sum(len(b) for _,b in batches)>cfg['spool_bytes']: return 0
    for signal,body in batches:
        bid=O.digest('batch',bound,signal,cursor,last); db.execute('INSERT INTO outbox(id,signal,body,binding,created) VALUES(?,?,?,?,?)',(bid,signal,body,bound,time.time()))
    for sid in emitted: db.execute('INSERT INTO emitted VALUES(?)',(sid,))
    O.put(db,'remote_cursor',last); O.put(db,'remote_event_count',count)
    return len(batches)


def retry_after(value):
    if not value or len(value)>128: return None
    try:
        return min(300,max(0,int(value))) if value.isdigit() else min(300,max(0,int(parsedate_to_datetime(value).timestamp()-time.time())))
    except (ValueError,TypeError,OverflowError): return None


def strict_response(raw):
    def pairs(items):
        result={}
        for k,v in items:
            if k in result: raise ValueError('duplicate response field')
            result[k]=v
        return result
    def reject(v): raise ValueError('nonfinite response')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=reject)


def transmit(cfg,signal,body,auth):
    url=endpoint(cfg['endpoint'],cfg.get('allow_http',False)); u=urlsplit(url)
    conn=http.client.HTTPSConnection(u.hostname,u.port,timeout=3,context=ssl.create_default_context()) if u.scheme=='https' else http.client.HTTPConnection(u.hostname,u.port,timeout=3)
    headers={'Content-Type':'application/json','Accept':'application/json'}
    if auth: headers['Authorization']=auth
    # CLI exporter is single-threaded on Linux; impose a total socket-operation deadline.
    # DNS/library calls may still defer delivery of Python signals.
    timer=threading.current_thread() is threading.main_thread() and not signals.getitimer(signals.ITIMER_REAL)[0]
    previous=None
    if timer:
        def deadline(*unused): raise TimeoutError('delivery deadline')
        previous=signals.signal(signals.SIGALRM,deadline); signals.setitimer(signals.ITIMER_REAL,15)
    try:
        conn.connect(); conn.sock.settimeout(10)
        conn.request('POST',(u.path.rstrip('/')+'/v1/'+signal),body=body,headers=headers)
        res=conn.getresponse(); code=res.status
        if code in (429,502,503,504):
            return 'retry','http_'+str(code),retry_after(res.getheader('Retry-After'))
        if code!=200: return 'rejected','http_'+str(code),None
        raw=res.read(MAX_RESPONSE+1)
        if len(raw)>MAX_RESPONSE: return 'rejected','response_limit',None
        try:
            obj=strict_response(raw)
            if not isinstance(obj,dict) or set(obj)-{'partialSuccess'}: raise ValueError()
            part=obj.get('partialSuccess')
            if part is not None:
                if not isinstance(part,dict): raise ValueError()
                field={'logs':'rejectedLogRecords','traces':'rejectedSpans','metrics':'rejectedDataPoints'}[signal]
                if set(part)-{field,'errorMessage'}: raise ValueError()
                raw_count=part.get(field,0)
                if not (type(raw_count) is int or isinstance(raw_count,str) and raw_count.isdigit() and len(raw_count)<=19): raise ValueError()
                n=int(raw_count); msg=part.get('errorMessage','')
                if n<0 or n>2**63-1 or not isinstance(msg,str): raise ValueError()
                if n or msg: return 'partial','partial_success:'+str(n),None
            return 'accepted','http_200',None
        except (ValueError,TypeError,OverflowError): return 'rejected','invalid_response',None
    except ssl.SSLCertVerificationError: return 'rejected','tls_verification',None
    except (OSError,http.client.HTTPException): return 'retry','transport_unknown',None
    finally:
        if timer: signals.setitimer(signals.ITIMER_REAL,0); signals.signal(signals.SIGALRM,previous)
        conn.close()


@contextmanager
def lease(base,R):
    p=base/'exporter.lock'; fd=os.open(p,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        s=R.safe_file(p,True); t=os.fstat(fd)
        if (s.st_ino,s.st_dev)!=(t.st_ino,t.st_dev): raise ValueError('export lease changed')
        try: fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc: raise ValueError('exporter already running') from exc
        yield
    finally: os.close(fd)


def configure(c,R,base,args):
    old=c.get('logging',{'mode':'local'}); mode=args.mode or old['mode']
    if mode=='local': new={'mode':'local'}
    else:
        new=dict(old) if old['mode']=='both' else {'mode':'both','spool_bytes':128*1024*1024,'text_fields':[],'redactions':[],'native_join':False,'names':False,'allow_http':False,'auth_header_env':None}
        for attr in ('native_join','names','allow_http','auth_header_env'):
            v=getattr(args,attr,None)
            if v is not None: new[attr]=v
        new['endpoint']=endpoint(args.endpoint or new.get('endpoint'),new['allow_http'])
        if new['auth_header_env'] and not re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,127}',new['auth_header_env']): raise ValueError('invalid auth environment name')
        if args.spool_mib is not None:
            if not 2<=args.spool_mib<=1024: raise ValueError('invalid spool limit')
            new['spool_bytes']=args.spool_mib*1024*1024
        if getattr(args,'metadata_only',False): new['text_fields']=[]; new['redactions']=[]
        if getattr(args,'no_auth',False): new['auth_header_env']=None
        if args.text_field is not None:
            if not args.ack_sensitive_remote: raise ValueError('explicit remote content approval required')
            new['text_fields']=sorted(set(args.text_field))
        if args.redact_file:
            if not args.ack_sensitive_remote: raise ValueError('explicit remote content approval required')
            literals=R.load(Path(args.redact_file))
            if not isinstance(literals,list) or len(literals)>1000 or any(not isinstance(x,str) or not x or len(x)>4096 for x in literals): raise ValueError('invalid redaction list')
            new['redactions']=literals
    public={k:v for k,v in new.items() if k!='redactions'}
    if args.dry_run:
        with O.database(c,R,False) as db:
            pending=db.execute("SELECT count(*) FROM outbox WHERE state!='accepted'").fetchone()[0] if db is not None else 0
            lag=db.execute('SELECT count(*) FROM events WHERE seq>?',(O.get(db,'remote_cursor',0),)).fetchone()[0] if db is not None and old['mode']=='both' else 0
        return {'proposed':public,'historical_upload':False,'pending_batches':pending,'unprojected_old_policy_events':lag}
    with O.database(c,R) as db,db:
        if old!=new or O.get(db,'remote_binding')!=binding(new):
            if db.execute("SELECT 1 FROM outbox WHERE state IN ('pending','partial','rejected','expired') LIMIT 1").fetchone(): raise ValueError('pending/quarantined batches: explicitly discard before changing destination or policy')
            latest=db.execute('SELECT coalesce(max(seq),0) FROM events').fetchone()[0]
            if old['mode']=='both' and db.execute('SELECT 1 FROM events WHERE seq>? LIMIT 1',(O.get(db,'remote_cursor',0),)).fetchone(): raise ValueError('unprojected old-policy events: explicitly flush or discard before reconfiguration')
            O.put(db,'remote_cursor',latest); O.put(db,'remote_enabled_ns',time.time_ns()); O.put(db,'remote_event_count',0)
            if not O.get(db,'remote_secret'): O.put(db,'remote_secret',secrets.token_hex(32))
            O.put(db,'credential_binding',None)
            O.put(db,'remote_binding',binding(new))
    c['logging']=new; R.atomic(base/'config.json',R.encoded(c)); return {'logging':public,'historical_upload':False}


def requeue(c,R,args):
    cfg=c.get('logging',{})
    with O.database(c,R,False) as db:
        if db is None: return {'selected':[]}
        rows=list(db.execute("SELECT id FROM outbox WHERE state IN ('partial','rejected','expired') AND binding=? ORDER BY id",(binding(cfg),)))
        ids=[r[0] for r in rows if not args.id or r[0]==args.id]
        if args.apply:
            if not args.ack_duplicates: raise ValueError('explicit --ack-duplicates required')
            with db:
                for bid in ids: db.execute("UPDATE outbox SET state='pending',attempts=0,next=0,created=?,reason='explicit_requeue' WHERE id=?",(time.time(),bid))
        return {'selected':ids,'requeued':len(ids) if args.apply else 0}


def status(c,R):
    result={'logging':{k:v for k,v in c.get('logging',{'mode':'local'}).items() if k!='redactions'}}
    with O.database(c,R,False) as db:
        if db is not None:
            result.update(cursor=O.get(db,'remote_cursor',0),latest=db.execute('SELECT coalesce(max(seq),0) FROM events').fetchone()[0],states=dict(db.execute('SELECT state,count(*) FROM outbox GROUP BY state')),spool_bytes=db.execute('SELECT coalesce(sum(length(body)),0) FROM outbox').fetchone()[0],last_success=O.get(db,'last_success'),oldest_pending_epoch=db.execute("SELECT min(created) FROM outbox WHERE state='pending'").fetchone()[0],unknown_delivery=db.execute("SELECT count(*) FROM outbox WHERE reason IN ('delivery_in_flight','transport_unknown')").fetchone()[0])
    return result


def flush(project,R,max_batches=10):
    if not 1<=max_batches<=100: raise ValueError('invalid batch limit')
    base=R.project_state(project)
    with lease(base,R):
        return flush_locked(project,R,max_batches)


def flush_locked(project,R,max_batches):
    counts={}
    for _ in range(max_batches):
        # Do not hold recorder lock over HTTP. A concurrent disable may allow one
        # already claimed request to finish; subsequent requests recheck config.
        with R.locked(project) as base:
            c=R.config(base)
            if not c or c['mode']=='off' or c.get('logging',{}).get('mode')!='both': raise ValueError('remote export not enabled')
            cfg=c['logging']; auth=credential(cfg)
            with O.database(c,R) as db,db:
                if O.get(db,'remote_binding')!=binding(cfg): raise ValueError('configuration transaction incomplete; reconfigure')
                fingerprint=pseudonym(O.get(db,'remote_secret'),'credential',auth)
                prior=O.get(db,'credential_binding')
                if prior and prior!=fingerprint: raise ValueError('credential changed; explicit disposition required')
                O.put(db,'credential_binding',fingerprint)
                project_events(db,cfg)
                row=db.execute("SELECT id,signal,body,attempts,created,binding FROM outbox WHERE state='pending' AND next<=? ORDER BY created,id LIMIT 1",(time.time(),)).fetchone()
                if not row: break
                bid,signal,body,attempts,created,bound=row
                if bound!=binding(cfg): raise ValueError('batch destination binding mismatch')
                if attempts>=10 or time.time()-created>7*86400:
                    db.execute("UPDATE outbox SET state='expired',reason='retry_limit' WHERE id=?",(bid,)); counts['expired']=counts.get('expired',0)+1; continue
                db.execute('UPDATE outbox SET attempts=attempts+1,reason=? WHERE id=?',('delivery_in_flight',bid))
        state,reason,delay=transmit(cfg,signal,body,auth)
        with R.locked(project) as base:
            with O.database(c,R) as db,db:
                if state=='retry': db.execute('UPDATE outbox SET next=?,reason=? WHERE id=?',(time.time()+(delay if delay is not None else min(300,2**attempts+random.random())),reason,bid))
                elif state=='accepted':
                    db.execute("UPDATE outbox SET state='accepted',body=x'',reason=? WHERE id=?",(reason,bid)); O.put(db,'last_success',time.time())
                else: db.execute('UPDATE outbox SET state=?,reason=? WHERE id=?',(state,reason,bid))
        counts[state]=counts.get(state,0)+1
    return counts


# Avoid shadowing the project path parameter in the worker.
project_events=project


def discard(c,R,args):
    with O.database(c,R,False) as db:
        if db is None: return {'selected':0}
        n=db.execute("SELECT count(*) FROM outbox WHERE state!='accepted'").fetchone()[0]
        lag=db.execute('SELECT count(*) FROM events WHERE seq>?',(O.get(db,'remote_cursor',0),)).fetchone()[0] if c.get('logging',{}).get('mode')=='both' else 0
        if args.apply:
            with db:
                db.execute("DELETE FROM outbox WHERE state!='accepted'"); O.put(db,'credential_binding',None)
                if getattr(args,'include_unprojected',False):
                    O.put(db,'remote_cursor',db.execute('SELECT coalesce(max(seq),0) FROM events').fetchone()[0]); O.put(db,'discarded_unprojected',O.get(db,'discarded_unprojected',0)+lag)
        return {'selected':n,'discarded':n if args.apply else 0,'unprojected':lag,'unprojected_discarded':lag if args.apply and getattr(args,'include_unprojected',False) else 0}
