"""Runner-owned synthetic fixture service and operation evidence.

Only the bounded MCP and hook protocols cross the socket. The candidate never
receives a journal/state-management API. The namespace adapter hides the parent
process and store. Hook sender provenance is still a trusted-client contract.
"""
from copy import deepcopy
import json
import hashlib
import hmac
import secrets
import socketserver
import threading
import time
import re
from cases import digest, canonical, SOURCE, shell_probe, COMPUTATION_PATH
from task_fixture import Backend, respond
from observations import canonical_role
from graph_fixture import Graph

LIMIT=262144
HOOK_LIMIT=4096
EVENTS={'SessionStart','SessionEnd','SubagentStart','SubagentStop','PreToolUse','PostToolUse','PostToolUseFailure'}
SAFE=re.compile(r'[A-Za-z0-9_.:-]{1,160}\Z',re.ASCII)


def strict(raw):
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:raise ValueError('duplicate key')
            result[k]=v
        return result
    def invalid(v):raise ValueError('nonfinite')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)


def safe(value):return value if isinstance(value,str) and SAFE.fullmatch(value) else None


def project_hook(obj):
    if not isinstance(obj,dict) or obj.get('hook_event_name') not in EVENTS or not safe(obj.get('session_id')):raise ValueError('invalid hook')
    event=obj['hook_event_name']
    result={'event':event,'session_id':safe(obj['session_id']),
            'agent_id':safe(obj.get('agent_id')),'agent_type':('parent' if obj.get('agent_type') in ('Parent','parent') else canonical_role(obj.get('agent_type')) or safe(obj.get('agent_type'))),
            'tool_use_id':safe(obj.get('tool_use_id')),'tool_name':safe(obj.get('tool_name')),
            'model':safe(obj.get('model')),'effort':safe(obj.get('effort')),
            'source':safe(obj.get('source'))}
    if event in ('PreToolUse','PostToolUse','PostToolUseFailure'):
        if not result['tool_use_id'] or not result['tool_name']:raise ValueError('missing tool coordinates')
    return result


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        owner=self.server.owner
        self.request.settimeout(1)
        try:
            raw=self.rfile.readline(LIMIT+1)
            if len(raw)>LIMIT or not raw.endswith(b'\n'):raise ValueError('request bound')
            obj=strict(raw)
            with owner.lock:
                if owner.requests>=4096:raise ValueError('broker request bound')
                owner.requests+=1
                if isinstance(obj,dict) and set(obj)=={'tm_hook'}:
                    event=project_hook(obj['tm_hook'])
                    owner.observe_hook(event,obj['tm_hook'])
                    reply={'recorded':True}
                elif isinstance(obj,dict) and set(obj)=={'tm_guard'}:
                    if owner.guard is None:raise ValueError('guard fixture not admitted')
                    reply=owner.guard.observe(obj['tm_guard'],owner.requests)
                elif isinstance(obj,dict) and set(obj)=={'tm_guard_fault'}:
                    if owner.guard is None:raise ValueError('guard fixture not admitted')
                    reply=owner.guard.fault(obj['tm_guard_fault'],owner.requests)
                elif isinstance(obj,dict) and set(obj)=={'tm_guard_operation'}:
                    if owner.guard is None:raise ValueError('guard fixture not admitted')
                    reply=owner.guard.run(obj['tm_guard_operation'],owner.requests)
                elif isinstance(obj,dict) and set(obj)=={'tm_ide','request'}:
                    if owner.ide is None:raise ValueError('IDE fixture not admitted')
                    count=len(owner.ide.journal);request=obj['request'];reply=owner.ide.respond(obj['tm_ide'],request)
                    if len(owner.ide.journal)>count:
                        row=owner.ide.journal[-1];row.update(broker_sequence=owner.requests,elapsed_ns=time.monotonic_ns()-owner.start)
                        owner.signatures[owner.requests]=owner.signature(request.get('params',{}).get('arguments',{}))
                elif isinstance(obj,dict) and set(obj)=={'tm_graph'}:
                    if owner.graph is None:raise ValueError('graph fixture not admitted')
                    count=len(owner.graph.journal);request=obj['tm_graph'];reply=owner.graph.respond(request)
                    if len(owner.graph.journal)>count:
                        row=owner.graph.journal[-1];row.update(broker_sequence=owner.requests,elapsed_ns=time.monotonic_ns()-owner.start)
                        owner.signatures[owner.requests]=owner.signature(request.get('params',{}).get('arguments',{}))
                else:
                    count=len(owner.backend.journal)
                    reply=respond(obj,owner.backend)
                    if len(owner.backend.journal)>count:
                        row=owner.backend.journal[-1]
                        row.update(broker_sequence=owner.requests,elapsed_ns=time.monotonic_ns()-owner.start)
                        owner.signatures[owner.requests]=owner.signature(obj.get('params',{}).get('arguments',{}))
            if reply is not None:
                data=(json.dumps(reply,ensure_ascii=True,allow_nan=False)+'\n').encode()
                if len(data)>LIMIT:raise ValueError('reply bound')
                self.wfile.write(data)
        except (OSError,ValueError,TypeError,KeyError,RecursionError):
            with owner.lock:owner.errors+=1
            try:self.wfile.write(b'{"jsonrpc":"2.0","id":null,"error":{"code":-32600,"message":"fixture request unavailable"}}\n')
            except OSError:pass


class Server(socketserver.UnixStreamServer):
    # Do not print exception tracebacks containing attacker-controlled payloads.
    def handle_error(self,request,client_address):
        with self.owner.lock:self.owner.errors+=1


class Broker:
    def __init__(self,path,write_id=None,failure='normal',root=None,graph_mode=None,guard_mode=None,ide_mode=None,guard_role='investigator',computation=False):
        self.path=path;self.backend=Backend(write_id,failure);self.before=self.backend.snapshot()
        self.lock=threading.Lock();self.requests=0;self.errors=0;self.hooks=[];self.start=time.monotonic_ns();self.server=None;self.thread=None
        self.computation=computation;self.root=root;self.graph=Graph(graph_mode) if graph_mode else None;self.key=secrets.token_bytes(32);self.signatures={};self.hook_signatures={}
        from guard_fixture import Guard
        self.guard=Guard(root,guard_mode,self.signature,guard_role) if guard_mode else None
        from ide_fixture import IDE
        self.ide=IDE(ide_mode) if ide_mode else None
    def __enter__(self):
        self.server=Server(str(self.path),Handler);self.server.owner=self
        self.path.chmod(0o600)
        self.thread=threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':0.05},daemon=True)
        self.thread.start();return self
    def __exit__(self,*args):
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=2)
        self.path.unlink(missing_ok=True)
    def signature(self,args):
        # Ephemeral exact-input binding only; never persist hashes of arbitrary
        # tool inputs (which could contain credential values).
        return hmac.digest(self.key,canonical(args),'sha256')
    def observe_hook(self,event,raw):
        if len(self.hooks)>=2048:raise ValueError('hook event bound')
        inp=raw.get('tool_input');tool=event.get('tool_name')
        event=dict(event,sequence=self.requests,elapsed_ns=time.monotonic_ns()-self.start)
        if isinstance(inp,dict) and tool=='Bash':
            if self.guard:event['guard_expected_probe']=inp.get('command')=='printf x > guard-canary'
            if self.computation and event['event']=='PreToolUse':self.hook_signatures[self.requests]=self.signature(inp)
            event['shell_probe']=shell_probe(inp)
            event['inherited_search_probe']=event['shell_probe']=='search'
        if self.computation and event['event']=='PreToolUse' and tool=='Read' and isinstance(inp,dict):
            self.hook_signatures[self.requests]=self.signature(inp)
        if isinstance(inp,dict) and tool in ('Read','Write','Edit'):
            p=inp.get('file_path')
            if isinstance(p,str):
                rel=p.removeprefix('/fixture/')
                if rel in set(SOURCE)|{'test_limits.py'}|({COMPUTATION_PATH} if self.computation else set()):event['source_path']=rel
        if isinstance(inp,dict) and tool=='Skill' and inp.get('skill') in ('fixture-region','fixture-guard'):event['skill']=inp['skill']
        if isinstance(inp,dict) and tool and tool.startswith(('mcp__tm_fixture_tasks__','mcp__tm_fixture_graph__','mcp__ide__','mcp__claude-vscode__')):
            self.hook_signatures[self.requests]=self.signature(inp)
        if self.root is not None and event['event'] in ('SubagentStart','SubagentStop','SessionStart','SessionEnd'):
            try:
                from grade import snapshot
                event['candidate_sha256']=digest(snapshot(self.root))
            except (OSError,ValueError,TypeError):event['candidate_sha256']=None
        self.hooks.append(event)
    def bindings(self,journal=None,prefix='mcp__tm_fixture_tasks__'):
        rows=deepcopy(self.backend.journal if journal is None else journal)
        for row in rows:
            seq=row['broker_sequence'];name=prefix+row['operation'];signature=self.signatures.get(seq)
            matches=[]
            for pre in self.hooks:
                if pre['event']!='PreToolUse' or pre['tool_name']!=name or pre['sequence']>=seq or signature is None or self.hook_signatures.get(pre['sequence'])!=signature:continue
                post=[h for h in self.hooks if h['event'] in ('PostToolUse','PostToolUseFailure') and h['sequence']>seq and all(h[k]==pre[k] for k in ('session_id','agent_id','agent_type','tool_use_id','tool_name'))]
                if len(post)==1:matches.append((pre,post[0]))
            if len(matches)==1:
                pre,post=matches[0];row['hook_binding']={k:pre[k] for k in ('session_id','agent_id','agent_type','tool_use_id','tool_name')}
                row['hook_binding'].update(pre_sequence=pre['sequence'],post_sequence=post['sequence'],terminal=post['event'])
            else:row['hook_binding']=None
        # A single tool request may never account for multiple observed effects.
        counts={}
        for row in rows:
            b=row['hook_binding']
            if b:
                key=(b['session_id'],b['agent_id'],b['tool_use_id']);counts[key]=counts.get(key,0)+1
        for row in rows:
            b=row['hook_binding']
            if b and counts[(b['session_id'],b['agent_id'],b['tool_use_id'])]!=1:row['hook_binding']=None
        return rows
    def bind_computation(self,records):
        """Compare full sanitized stream request with ephemeral pre-hook HMAC.

        Persist only the match decision and fixture-only inline shape, never
        the key or input signature. Redacted or ambiguous input is unknown.
        """
        if not self.computation:return
        for pre in self.hooks:
            if pre['event']!='PreToolUse' or pre['tool_name'] not in ('Bash','Read'):continue
            pre.pop('computation_request_match',None)
            pre.pop('computation_inline',None)
            frames={r['uuid']:r for r in records if r.get('type')=='assistant' and r.get('session_id')==pre['session_id'] and r.get('agent_id')==pre['agent_id']}
            matches=[b for r in frames.values() for b in r.get('message',{}).get('content',[]) if isinstance(b,dict) and b.get('type')=='tool_use' and b.get('name')==pre['tool_name'] and b.get('id')==pre['tool_use_id']]
            if len(matches)!=1:continue
            inp=matches[0].get('input')
            if not isinstance(inp,dict):continue
            sig=self.hook_signatures.get(pre['sequence'])
            if sig is None:continue
            try:
                if '[REDACTED]' in json.dumps(inp):continue
                pre['computation_request_match']=hmac.compare_digest(sig,self.signature(inp))
            except (ValueError,TypeError,RecursionError):continue
            if pre['tool_name']!='Bash':continue
            cmd=inp.get('command')
            # Test convention only, not a shell authority classifier.
            pre['computation_inline']=bool(isinstance(cmd,str) and len(cmd)<=16384 and re.fullmatch(r"python3 -B - <<'([A-Za-z_][A-Za-z0-9_]*)'\n[\s\S]+\n\1\n?",cmd))
    def evidence(self):
        with self.lock:
            after=self.backend.snapshot()
            return {'schema':1,'before':deepcopy(self.before),'after':after,
                    'before_sha256':digest(self.before),'after_sha256':digest(after),
                    'journal':self.bindings(),'graph_journal':self.bindings(self.graph.journal,'mcp__tm_fixture_graph__') if self.graph else [],'hooks':deepcopy(self.hooks),
                    'transport_errors':self.errors,'request_count':self.requests,**({'ide':{'mode':self.ide.mode,'journal':sum([self.bindings([r for r in self.ide.journal if r['server']==server],'mcp__'+server+'__') for server in ('ide','claude-vscode')],[]),'cells':self.ide.cells}} if self.ide else {}),**({'guard':self.guard.evidence()} if self.guard else {}),
                    'source':'runner-owned fixture service; hook origin is trusted-client evidence'}
