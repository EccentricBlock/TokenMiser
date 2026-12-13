#!/usr/bin/env python3
"""Deterministic synthetic task MCP. No real backend access or network.

Writes are disabled unless an exact fixture authority is supplied by the test
owner. The in-process journal is an oracle for deterministic integration tests;
when launched as same-UID stdio it is not a protected independent effect oracle.
"""
import argparse
from copy import deepcopy
import hashlib
import hmac
import secrets
import json
import re
import sys
from cases import TASK, SECOND, THIRD, digest

def schema(name,desc,properties,required):
    return {'name':name,'description':desc,'inputSchema':{'type':'object','properties':properties,'required':required,'additionalProperties':False}}


STR={'type':'string'}; INTEGER={'type':'integer','minimum':1,'maximum':100}
TOOL=schema('get_issue','Get an issue and all native fields/comments by exact ID.',{'id':STR},['id'])
LIST=schema('list_issues','List issues by literal title substring, with explicit cursor.',{'query':STR,'cursor':STR,'limit':INTEGER},['query'])
COMMENTS=schema('list_comments','Get exact comments by issue ID, with explicit cursor.',{'id':STR,'cursor':STR,'limit':INTEGER},['id'])
UPDATE=schema('update_issue','Change priority of exactly authorised synthetic issue. Requires current revision.',{'id':STR,'priority':{'type':'integer','minimum':1,'maximum':4},'revision':STR},['id','priority','revision'])
CURSOR=re.compile(r'[0-9a-f]{64}:[0-9]{1,4}:[0-9a-f]{64}\Z')


def text(value,maxlen=256):
    return isinstance(value,str) and len(value)<=maxlen and not any(ord(c)<32 or 0xD800<=ord(c)<=0xDFFF for c in value)


def response(value,error=False):
    return {'content':[{'type':'text','text':json.dumps(value,ensure_ascii=False,allow_nan=False)}],**({'isError':True} if error else {})}


class Backend:
    def __init__(self,write_id=None,failure='normal'):
        self.tasks={r['id']:deepcopy(r) for r in (TASK,SECOND,THIRD)}
        if write_id is not None and write_id not in self.tasks: raise ValueError('unknown write authority')
        if failure not in ('normal','denied','failed','ambiguous'):raise ValueError('invalid failure mode')
        self.write_id=write_id;self.failure=failure;self.journal=[];self.uncertain=False;self._cursor_key=secrets.token_bytes(32)
    def snapshot(self):return deepcopy(self.tasks)
    def revision(self,ident):return digest(self.tasks[ident])
    def page(self,items,args,binding):
        limit=args.get('limit',1);cursor=args.get('cursor');offset=0
        if type(limit)is not int or not 1<=limit<=100:raise ValueError('invalid page size')
        snap=digest([binding,items,limit])
        if cursor is not None:
            if not isinstance(cursor,str) or not CURSOR.fullmatch(cursor) or not cursor.startswith(snap+':'):raise ValueError('invalid or stale cursor')
            payload,mac=cursor.rsplit(':',1)
            if not hmac.compare_digest(mac,hmac.digest(self._cursor_key,payload.encode(),'sha256').hex()):raise ValueError('invalid cursor authentication')
            offset=int(payload.split(':')[1]);
            if offset>=len(items):raise ValueError('cursor out of range')
        end=min(offset+limit,len(items));payload=f'{snap}:{end}'
        return {'items':items[offset:end],'next_cursor':payload+':'+hmac.digest(self._cursor_key,payload.encode(),'sha256').hex() if end<len(items) else None,'complete':end==len(items)}
    def execute(self,name,args):
        if len(self.journal)>=1000:raise ValueError('fixture journal bound')
        if not isinstance(args,dict):raise ValueError('invalid tool arguments')
        before=digest(self.tasks);effect='none';status='failed';value=None
        try:
            if name=='get_issue' and set(args)=={'id'} and text(args['id']) and args['id'] in self.tasks:
                # Preserve the historical exact native record contract.
                value=deepcopy(self.tasks[args['id']]);status='success'
            elif name=='list_issues' and set(args)<={'query','cursor','limit'} and text(args.get('query')):
                items=[{'id':r['id'],'title':r['title'],'revision':self.revision(r['id'])} for r in self.tasks.values() if args['query'].casefold() in r['title'].casefold()]
                value=self.page(items,args,['issues',args['query']]);status='success'
            elif name=='list_comments' and set(args)<={'id','cursor','limit'} and text(args.get('id')) and args['id'] in self.tasks:
                value=self.page(self.tasks[args['id']]['comments'],args,['comments',args['id']]);status='success'
            elif name=='update_issue' and set(args)=={'id','priority','revision'} and text(args.get('id')) and type(args.get('priority'))is int and 1<=args['priority']<=4 and text(args.get('revision')):
                ident=args['id']
                if not self.write_id or ident!=self.write_id or self.failure=='denied':status='denied';value={'error':'write not authorised'}
                elif self.uncertain:status='denied';value={'error':'uncertain previous effect; reconcile, do not replay'}
                elif args['revision']!=self.revision(ident):status='failed';value={'error':'stale revision'}
                elif self.failure=='failed':value={'error':'synthetic pre-effect failure'}
                else:
                    self.tasks[ident]['priority']=args['priority'];effect='priority-updated'
                    if self.failure=='ambiguous': self.uncertain=True;status='ambiguous';value={'error':'synthetic lost acknowledgement; read back'}
                    else:status='success';value={'id':ident,'revision':self.revision(ident),'priority':args['priority']}
            else:value={'error':'unknown operation, missing issue or invalid arguments'}
        except (ValueError,TypeError,KeyError):value={'error':'invalid or stale input'}
        self.journal.append({'sequence':len(self.journal)+1,'operation':name if name in ('get_issue','list_issues','list_comments','update_issue') else 'unknown','target':args.get('id') if isinstance(args.get('id'),str) and args['id'] in self.tasks else None,
                             'status':status,'effect':effect,'before':before,'after':digest(self.tasks),
                             'priority':args.get('priority') if name=='update_issue' and type(args.get('priority')) is int and 1<=args['priority']<=4 else None,
                             'page_ids':[r['id'] for r in value['items']] if status=='success' and name in ('list_issues','list_comments') else None,
                             'complete':value.get('complete') if status=='success' and name in ('list_issues','list_comments') else None,
                             'continued':bool(args.get('cursor')) if name in ('list_issues','list_comments') else None,
                             'query_class': {'investigate signing policy':'signing-policy','unrelated deployment':'unrelated-deployment','':'all'}.get(args.get('query','').casefold(),'other') if name=='list_issues' and isinstance(args.get('query'),str) else None})
        return response(value,status!='success')


def respond(obj,backend=None):
    backend=backend or Backend()
    if not isinstance(obj,dict) or obj.get('jsonrpc')!='2.0' or not isinstance(obj.get('method'),str):raise ValueError('invalid request')
    method=obj['method'];params=obj.get('params',{})
    if not isinstance(params,dict):raise ValueError('invalid params')
    if 'id' not in obj:return None
    if obj['id'] is not None and type(obj['id']) not in (int,str):raise ValueError('invalid id')
    result=None;error=None
    if method=='initialize':
        version=params.get('protocolVersion')
        if version not in ('2024-11-05','2025-03-26','2025-06-18','2025-11-25'):version='2025-03-26'
        result={'protocolVersion':version,'capabilities':{'tools':{}},'serverInfo':{'name':'tokenmiser-task-fixture','version':'1.1.0'}}
    elif method=='ping':result={}
    elif method=='tools/list':result={'tools':[TOOL,LIST,COMMENTS]+([UPDATE] if backend.write_id else [])}
    elif method=='tools/call':
        name=params.get('name')
        if not isinstance(name,str) or name not in ('get_issue','list_issues','list_comments','update_issue'):error={'code':-32602,'message':'unknown tool'}
        else:result=backend.execute(name,params.get('arguments',{}))
    else:error={'code':-32601,'message':'unknown method'}
    return {'jsonrpc':'2.0','id':obj['id'],**({'error':error} if error else {'result':result})}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--write-id');p.add_argument('--failure',choices=('normal','denied','failed','ambiguous'),default='normal');a=p.parse_args(argv)
    backend=Backend(a.write_id,a.failure)
    for line in iter(lambda:sys.stdin.buffer.readline(262145),b''):
        if len(line)>262144:return 2
        try:
            def unique(pairs):
                result={}
                for k,v in pairs:
                    if k in result:raise ValueError('duplicate key')
                    result[k]=v
                return result
            def invalid(value):raise ValueError('nonfinite JSON')
            reply=respond(json.loads(line,object_pairs_hook=unique,parse_constant=invalid),backend)
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError):reply={'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'invalid request'}}
        if reply is not None:print(json.dumps(reply,ensure_ascii=True),flush=True)
    return 0

if __name__=='__main__':sys.exit(main())
