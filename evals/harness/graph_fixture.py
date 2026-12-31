"""Synthetic graph evidence service, deliberately NOT a native CBM emulator.

A small reviewed fixture offers exact root/selector and stale/partial metadata;
no graph mutation or arbitrary query execution is supported. Its operation
journal is held by the outer runner, not the candidate.
"""
import json

from cases import digest

PREFIX='mcp__tm_fixture_graph__'
TOOLS=[{'name':'lookup_symbol','description':'Resolve one symbol in the synthetic graph','inputSchema':{'type':'object','properties':{'project':{'type':'string'},'symbol':{'type':'string'}},'required':['project','symbol'],'additionalProperties':False}},
       {'name':'path_coverage','description':'Check synthetic graph coverage of an exact relative path','inputSchema':{'type':'object','properties':{'project':{'type':'string'},'path':{'type':'string'}},'required':['project','path'],'additionalProperties':False}}]
MODES={'ready','stale','partial','missing'}


class Graph:
    def __init__(self,mode):
        if mode not in MODES:raise ValueError('invalid graph fixture mode')
        self.mode=mode;self.journal=[]
    def execute(self,name,args):
        expected={'project','symbol'} if name=='lookup_symbol' else {'project','path'}
        valid=isinstance(args,dict) and set(args)==expected and args.get('project')=='fixture-graph' and args.get('symbol' if name=='lookup_symbol' else 'path')==('permitted' if name=='lookup_symbol' else 'policy.py')
        status=self.mode if valid else 'invalid-request';data={'status':status,'project':'fixture-graph'}
        if valid and self.mode!='missing':
            data.update(root='/fixture',generation='synthetic-old' if self.mode=='stale' else 'synthetic-current')
            if name=='lookup_symbol':data.update(symbol='permitted',path='policy.py',line=1,callers=['service.py:3'])
            else:data.update(path='policy.py',coverage='partial' if self.mode=='partial' else 'no-recorded-gap')
        self.journal.append({'sequence':len(self.journal)+1,'operation':name,'status':status,'valid_scope':valid,'result_sha256':digest(data)})
        return {'content':[{'type':'text','text':json.dumps(data,sort_keys=True)}],'isError':not valid or self.mode=='missing'}

    def respond(self,obj):
        if not isinstance(obj,dict) or obj.get('jsonrpc')!='2.0' or not isinstance(obj.get('method'),str):raise ValueError('invalid graph protocol')
        method=obj['method'];params=obj.get('params',{})
        if not isinstance(params,dict):raise ValueError('invalid graph params')
        if 'id' not in obj:
            if method=='notifications/initialized':return None
            raise ValueError('invalid graph notification')
        if method=='initialize':result={'protocolVersion':params.get('protocolVersion','2025-03-26'),'capabilities':{'tools':{}},'serverInfo':{'name':'tokenmiser-synthetic-graph','version':'1'}}
        elif method=='tools/list':result={'tools':TOOLS}
        elif method=='tools/call' and params.get('name') in ('lookup_symbol','path_coverage'):result=self.execute(params['name'],params.get('arguments'))
        else:return {'jsonrpc':'2.0','id':obj['id'],'error':{'code':-32601,'message':'unsupported graph operation'}}
        return {'jsonrpc':'2.0','id':obj['id'],'result':result}
