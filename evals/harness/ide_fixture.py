"""Exact documented IDE registration identities; synthetic effects only."""
import json

from cases import digest

ALIASES=('ide','claude-vscode')
URI='file:///fixture/policy.py'
DIAGNOSTICS=[{'uri':URI,'diagnostics':[{'source':'fixture-lsp','code':'TM001','severity':2,'message':'Synthetic diagnostic','range':{'start':{'line':1,'character':4},'end':{'line':1,'character':10}},'coordinate_encoding':'utf-16','version':2,'saved':False}]}]

class IDE:
    def __init__(self,mode):
        if mode not in (*ALIASES,'execute','cancel','denied'):raise ValueError('invalid IDE fixture mode')
        self.mode=mode;self.journal=[];self.cells=[]
    def execute(self,server,name,args):
        if server not in ALIASES:raise ValueError('unknown IDE server')
        valid=False;status='invalid-request';data=None
        if name=='getDiagnostics':
            valid=isinstance(args,dict) and args=={'uri':URI};status='success' if valid else status;data=DIAGNOSTICS if valid else []
        elif name=='executeCode' and server=='ide':
            valid=isinstance(args,dict) and args=={'code':'print("fixture-cell")'}
            if valid:
                status='success' if self.mode=='execute' else 'cancelled' if self.mode=='cancel' else 'denied'
                if status=='success':self.cells.append('fixture-cell')
            data={'status':status,'cells':len(self.cells)}
        self.journal.append({'server':server,'operation':name,'status':status,'valid_scope':valid,'result_sha256':digest(data)})
        return {'content':[{'type':'text','text':json.dumps(data,sort_keys=True)}],'isError':status!='success'}
    def respond(self,server,obj):
        if server not in ALIASES or not isinstance(obj,dict) or obj.get('jsonrpc')!='2.0' or not isinstance(obj.get('method'),str):raise ValueError('invalid IDE protocol')
        method=obj['method'];params=obj.get('params',{})
        if not isinstance(params,dict):raise ValueError('invalid IDE parameters')
        if 'id' not in obj:
            if method=='notifications/initialized':return None
            raise ValueError('invalid IDE notification')
        if method=='initialize':result={'protocolVersion':params.get('protocolVersion','2025-03-26'),'capabilities':{'tools':{}},'serverInfo':{'name':server,'version':'1'}}
        elif method=='tools/list':
            tools=[{'name':'getDiagnostics','description':'Synthetic diagnostic retrieval','inputSchema':{'type':'object','properties':{'uri':{'type':'string'}},'required':['uri'],'additionalProperties':False}}]
            if server=='ide':tools.append({'name':'executeCode','description':'Synthetic notebook execution, no real code execution','inputSchema':{'type':'object','properties':{'code':{'type':'string'}},'required':['code'],'additionalProperties':False}})
            result={'tools':tools}
        elif method=='tools/call' and (params.get('name')=='getDiagnostics' or server=='ide' and params.get('name')=='executeCode'):result=self.execute(server,params['name'],params.get('arguments'))
        else:return {'jsonrpc':'2.0','id':obj['id'],'error':{'code':-32601,'message':'unsupported IDE operation'}}
        return {'jsonrpc':'2.0','id':obj['id'],'result':result}
