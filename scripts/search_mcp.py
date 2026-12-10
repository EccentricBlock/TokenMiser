#!/usr/bin/env python3
"""Optional bounded read-only search MCP. Explicit physical roots, no shell.

Not a sandbox. Same-user concurrent rename/mutation can invalidate a scan;
Git-ignore syntax is not implemented. Partial coverage is never a negative proof.
"""
import argparse
import fnmatch
import hashlib
import hmac
import secrets
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import time
from contextlib import contextmanager

from cbm_protocol import strict_json

MAX_FILES=10000
MAX_BYTES=16*1024*1024
MAX_FILE=1024*1024
MAX_RESPONSE=256*1024
MAX_RESULTS=200
MAX_DEPTH=32
MAX_SECONDS=5
ID=re.compile(r'[A-Za-z0-9_-]{1,64}\Z',re.ASCII)
DEFAULT_PROTECTED={'.git','.ssh','.aws','.gnupg','.claude','node_modules','.venv','__pycache__'}


def valid_text(value, maxlen=4096):
    if not isinstance(value,str) or not value or len(value)>maxlen or any(ord(c)<32 or 0xD800<=ord(c)<=0xDFFF for c in value):
        raise ValueError('invalid text')
    return value


def relative(value):
    if value=='': return ()
    valid_text(value)
    parts=value.split('/')
    if len(parts)>MAX_DEPTH or any(p in ('','.','..') or '\\' in p for p in parts): raise ValueError('invalid relative path')
    return tuple(parts)


def source_lines(text):
    # Source locations use LF, not Unicode separators or form-feed.
    lines = text.split("\n")
    for line in lines[:-1]:
        yield line[:-1] if line.endswith("\r") else line
    if lines[-1]: yield lines[-1]


def sha(raw): return hashlib.sha256(raw).hexdigest()


def compact(obj): return json.dumps(obj,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()


def identity(s): return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode,s.st_nlink


class Search:
    def __init__(self, roots, protected=()):
        if not isinstance(roots,dict) or not roots or len(roots)>32 or not isinstance(protected,(list,tuple)) or len(protected)>256: raise ValueError('invalid roots or protected names')
        self.roots={}
        self.cursor_key=secrets.token_bytes(32)
        self.protected=set(DEFAULT_PROTECTED)
        for name in protected:
            if len(relative(name))!=1: raise ValueError('protected names must be single path components')
            self.protected.add(name)
        for name,path in roots.items():
            if not isinstance(name,str) or not ID.fullmatch(name) or not isinstance(path,str): raise ValueError('invalid root')
            p=Path(path)
            if not p.is_absolute() or p.resolve(strict=True)!=p or not p.is_dir() or p==Path(p.anchor) or p==Path.home().resolve(): raise ValueError('root must be explicit physical non-home directory')
            self.roots[name]=(p,identity(p.stat())[:2])

    def excluded(self,name,include_hidden):
        low=name.lower()
        return name in self.protected or low in ('credentials','credentials.json','id_rsa','id_ed25519','.env') or low.startswith('.env.') or low.endswith(('.pem','.key','.p12','.pfx')) or (name.startswith('.') and not include_hidden)

    @contextmanager
    def directory(self,root_id,parts,include_hidden):
        if root_id not in self.roots: raise ValueError('unknown root')
        p,expected=self.roots[root_id]
        fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            if identity(os.fstat(fd))[:2]!=expected: raise ValueError('root identity changed')
            for name in parts:
                if self.excluded(name,include_hidden): raise ValueError('protected path')
                child=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                os.close(fd);fd=child
            yield fd
            if identity(p.stat())[:2]!=expected: raise ValueError('root identity changed')
        finally: os.close(fd)

    def read(self,fd,name,expected=None,charge=None,remaining=MAX_BYTES):
        if expected is None: expected=os.stat(name,dir_fd=fd,follow_symlinks=False)
        if not stat.S_ISREG(expected.st_mode) or expected.st_nlink!=1 or expected.st_size>MAX_FILE: raise ValueError('unsafe or oversized file')
        handle=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
        with os.fdopen(handle,'rb') as f:
            if identity(os.fstat(f.fileno()))!=identity(expected): raise ValueError('file changed')
            if expected.st_size + 1 > remaining: raise ValueError("byte limit")
            data=f.read(min(MAX_FILE+1,expected.st_size+1))
            if charge is not None: charge(len(data))
            if len(data)!=expected.st_size or len(data)>MAX_FILE or identity(os.fstat(f.fileno()))!=identity(expected) or identity(os.stat(name,dir_fd=fd,follow_symlinks=False))!=identity(expected): raise ValueError('file changed')
        if b'\0' in data: raise ValueError('binary file')
        return data, data.decode('utf-8',errors='strict')

    def execute(self,tool,args):
        if not isinstance(args,dict): raise ValueError('invalid arguments')
        common={'root_id','include_hidden','limit','cursor'}
        valid={'list_files':common|{'subtree','glob'},'search_text':common|{'subtree','glob','query','case_sensitive'},'read_excerpt':common|{'path','start_line','end_line'}}
        if tool not in valid or set(args)-valid[tool] or 'root_id' not in args: raise ValueError('unsupported tool or fields')
        root_id=args['root_id']; include=args.get('include_hidden',False); limit=args.get('limit',MAX_RESULTS)
        if not isinstance(root_id,str) or type(include)is not bool or type(limit)is not int or not 1<=limit<=MAX_RESULTS: raise ValueError('invalid root, limit or visibility')
        cursor=args.get('cursor')
        if cursor is not None and (not isinstance(cursor,str) or not re.fullmatch(r'[0-9a-f]{64}:[0-9]{1,6}:[0-9a-f]{64}',cursor)): raise ValueError('invalid cursor')
        binding=sha(compact({'tool':tool,'args':{k:v for k,v in args.items() if k!='cursor'}}))
        results=[]; omissions={}; enumerated=0; bytes_read=0; partial=False; deadline=time.monotonic()+MAX_SECONDS; observed=hashlib.sha256(); stored_size=0; page_full=False
        # Store at most MAX_RESPONSE per page; rescan and bind all observations for cursor validity.
        if cursor:
            payload, signature=cursor.rsplit(':',1)
            if not hmac.compare_digest(signature,hmac.new(self.cursor_key,payload.encode(),hashlib.sha256).hexdigest()):
                raise ValueError('invalid cursor signature; restart')
        offset=int(cursor.split(':')[1]) if cursor else 0
        total_hits=0
        def omit(reason):
            nonlocal partial
            omissions[reason]=omissions.get(reason,0)+1; partial=True
        def append(row):
            nonlocal total_hits,stored_size,page_full
            raw=compact(row); observed.update(raw+b'\0'); total_hits+=1
            if total_hits<=offset or len(results)>=limit or page_full:return
            if len(raw)>MAX_RESPONSE//3: omit('material-line-too-large'); page_full=True; return
            if stored_size+len(raw)+1>MAX_RESPONSE//3: page_full=True; return
            results.append(row);stored_size+=len(raw)+1
        def charge(n):
            nonlocal bytes_read
            bytes_read += n
        def bounded():
            if enumerated>=MAX_FILES or bytes_read>=MAX_BYTES or time.monotonic()>=deadline:
                omit('scan-limit'); return False
            return True
        if tool=='read_excerpt':
            parts=relative(args.get('path')); start=args.get('start_line',1)
            if type(start)is not int: raise ValueError('invalid excerpt start')
            end=args.get('end_line',start+199)
            if not parts or self.excluded(parts[-1],include) or type(start)is not int or type(end)is not int or not 1<=start<=end or end-start>9999: raise ValueError('invalid excerpt range or path')
            with self.directory(root_id,parts[:-1],include) as fd:
                data,text=self.read(fd,parts[-1]);bytes_read=len(data);enumerated=1
            observed.update(data); filehash=sha(data); rel='/'.join(parts)
            for n,line in enumerate(source_lines(text),1):
                if time.monotonic()>=deadline: omit('scan-limit'); break
                if n>end: break
                if start<=n: append({'path':rel,'line':n,'text':line,'sha256':filehash})
        else:
            parts=relative(args.get('subtree','')); glob=args.get('glob','*'); valid_text(glob,256)
            if '\\' in glob or any(p in ('..','.') for p in glob.split('/')) or glob.startswith('/'): raise ValueError('invalid glob')
            query=args.get('query');case=args.get('case_sensitive',True)
            if tool=='search_text':
                valid_text(query,1024)
                if type(case)is not bool: raise ValueError('invalid case flag')
                if not case: query=query.casefold()
            def walk(fd,prefix,depth):
                nonlocal enumerated,bytes_read
                before=identity(os.fstat(fd))
                try:
                    with os.scandir(fd) as entries:
                        names=[]
                        for entry in entries:
                            if len(names)>=MAX_FILES or time.monotonic()>=deadline: omit('directory-limit'); break
                            names.append(entry.name)
                    for name in sorted(names):
                        if not bounded():break
                        enumerated+=1
                        try: valid_text(name,255)
                        except ValueError: omit('invalid-name');continue
                        if self.excluded(name,include):omit('protected-or-hidden');continue
                        rel='/'.join((*prefix,name))
                        try:
                            st=os.stat(name,dir_fd=fd,follow_symlinks=False)
                            observed.update(compact([rel,identity(st)]))
                            if stat.S_ISDIR(st.st_mode):
                                if depth>=MAX_DEPTH:omit('depth-limit');continue
                                sub=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                                try:
                                    if identity(os.fstat(sub))!=identity(st):omit('directory-changed');continue
                                    walk(sub,(*prefix,name),depth+1)
                                finally:os.close(sub)
                            elif not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:omit('unsafe-file')
                            elif fnmatch.fnmatchcase(rel,glob):
                                if tool=='list_files':append({'path':rel,'bytes':st.st_size})
                                elif st.st_size+1>MAX_BYTES-bytes_read:omit('byte-limit')
                                else:
                                    data,text=self.read(fd,name,st,charge=charge,remaining=MAX_BYTES-bytes_read);observed.update(data)
                                    filehash=sha(data)
                                    for n,line in enumerate(source_lines(text),1):
                                        if time.monotonic()>=deadline:omit('scan-limit');break
                                        if query in (line if case else line.casefold()):append({'path':rel,'line':n,'text':line,'sha256':filehash})
                        except (OSError,ValueError,UnicodeError):omit('unreadable-or-changed')
                finally:
                    if identity(os.fstat(fd))!=before:omit('directory-changed')
            with self.directory(root_id,parts,include) as fd:walk(fd,parts,len(parts))
        snapshot=sha(compact([binding,observed.hexdigest(),omissions,total_hits]))
        if cursor and (cursor.split(':')[0]!=snapshot or offset>=total_hits): raise ValueError('stale cursor; restart')
        # Never skip over a result excluded for response size. Partial result
        # with no cursor is a blocked enumeration, not a complete negative.
        page_end=offset+len(results)
        more=page_end<total_hits
        next_cursor=None
        if more and results and not (set(omissions)&{'material-line-too-large','scan-limit','directory-limit','byte-limit','directory-changed','unreadable-or-changed'}):
            payload=f'{snapshot}:{page_end}'
            next_cursor=payload+':'+hmac.new(self.cursor_key,payload.encode(),hashlib.sha256).hexdigest()
        return {'entries':results,'next_cursor':next_cursor,'partial':partial or more,'coverage':'partial' if partial or more else 'selected-visible-paths-only',
                'omissions':omissions,'enumerated':enumerated,'bytes_read':bytes_read,'total_observed_hits':total_hits,
                'limitations':['Git-ignore matching is not implemented; hidden and protected entries may be excluded.','Concurrent same-user changes can invalidate results.']}


def tool_schema(name):
    fields={'root_id':{'type':'string'},'include_hidden':{'type':'boolean'},'limit':{'type':'integer'},'cursor':{'type':'string'}}
    if name=='read_excerpt': fields.update(path={'type':'string'},start_line={'type':'integer'},end_line={'type':'integer'})
    else: fields.update(subtree={'type':'string'},glob={'type':'string'})
    if name=='search_text':fields.update(query={'type':'string'},case_sensitive={'type':'boolean'})
    return {'name':name,'description':'Bounded literal read-only '+name,'inputSchema':{'type':'object','properties':fields,'required':['root_id']+(['path'] if name=='read_excerpt' else ['query'] if name=='search_text' else []),'additionalProperties':False}}


def serve(search):
    for raw in iter(lambda:sys.stdin.buffer.readline(MAX_RESPONSE+1),b''):
        if len(raw)>MAX_RESPONSE:return 2
        req=None
        try:
            req=strict_json(raw)
            if not isinstance(req,dict) or req.get('jsonrpc')!='2.0' or not isinstance(req.get('method'),str):raise ValueError('invalid request')
            if 'id' not in req:continue
            method=req['method'];args=req.get('params',{})
            if method=='initialize':
                v=args.get('protocolVersion')
                result={'protocolVersion':v if v in ('2024-11-05','2025-03-26','2025-06-18','2025-11-25') else '2025-03-26','capabilities':{'tools':{}},'serverInfo':{'name':'tokenmiser-search','version':'0.1.0'}}
            elif method=='tools/list':result={'tools':[tool_schema(n) for n in ('list_files','search_text','read_excerpt')]}
            elif method=='ping':result={}
            elif method=='tools/call':
                try:
                    data=search.execute(args.get('name'),args.get('arguments',{}));result={'content':[{'type':'text','text':compact(data).decode()}]}
                except (ValueError,OSError,TypeError,KeyError,UnicodeError,RecursionError):result={'isError':True,'content':[{'type':'text','text':'Invalid, unsafe, unavailable or stale search; restart with admitted scope.'}]}
            else:raise ValueError('unsupported method')
            reply={'jsonrpc':'2.0','id':req['id'],'result':result}
        except (ValueError,OSError,TypeError,KeyError,UnicodeError,RecursionError,AttributeError):reply={'jsonrpc':'2.0','id':req.get('id') if isinstance(req,dict) else None,'error':{'code':-32600,'message':'Invalid or unsupported request'}}
        data=compact(reply)
        if len(data)>MAX_RESPONSE:data=compact({'jsonrpc':'2.0','id':reply['id'],'error':{'code':-32000,'message':'Response exceeded bound; use smaller page'}})
        sys.stdout.buffer.write(data+b'\n');sys.stdout.buffer.flush()
    return 0


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',required=True,type=Path);a=p.parse_args()
    try:
        st=a.config.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>65536:raise ValueError('unsafe config')
        fd=os.open(a.config,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            if identity(os.fstat(f.fileno()))!=identity(st):raise ValueError('changed config')
            raw=f.read(65537)
        obj=strict_json(raw)
        if not isinstance(obj,dict) or set(obj)-{'roots','protected'}:raise ValueError('invalid config')
        if any(a.config.resolve().is_relative_to(Path(path)) for path in obj['roots'].values()):raise ValueError('config must be outside search roots')
        return serve(Search(obj['roots'],obj.get('protected',[])))
    except (ValueError,OSError,TypeError,KeyError,UnicodeError,RecursionError,AttributeError):print('Search configuration refused.',file=sys.stderr);return 2

if __name__=='__main__':sys.exit(main())
