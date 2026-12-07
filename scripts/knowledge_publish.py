"""Local recoverable descriptor-relative transactions for the managed knowledge core.

Public callers coordinate registry policy and bundle locks through KnowledgeService.
"""
from contextlib import contextmanager
import base64
import fcntl
import json
import os
from pathlib import Path
import stat
import time
import threading
from uuid import uuid4
from knowledge_schema import safe_path, fail, canonical, decode, raw_hash, ContractError, check, ID

MAX_BYTES=4*1024*1024
MAX_FILES=100
_HELD=threading.local()

class PrivateTree:
    """Only pre-existing directories; no symlink following and no implicit adoption."""
    def __init__(self, root): self.root=Path(root)
    @contextmanager
    def directory(self, rel=None):
        if not self.root.is_absolute() or self.root==Path('/') or '..' in self.root.parts: fail('$.root','SCOPE_DENIED')
        fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC)
        try:
            parts=list(self.root.parts[1:]); extra=[] if rel is None else rel.split('/')
            if rel is not None and not safe_path(rel): fail('$.path','SCOPE_DENIED')
            for i,part in enumerate(parts+extra):
                new=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=fd)
                os.close(fd); fd=new; st=os.fstat(fd)
                managed=i>=len(parts)-1
                if managed:
                    if st.st_uid!=os.getuid() or st.st_mode&0o077: fail('$.path','SCOPE_DENIED')
                elif st.st_uid not in (0,os.getuid()) or st.st_mode&0o022 and not(st.st_uid==0 and st.st_mode&stat.S_ISVTX): fail('$.path','SCOPE_DENIED')
            yield fd
        finally: os.close(fd)
    @contextmanager
    def parent(self,path):
        if not safe_path(path): fail('$.path','SCOPE_DENIED')
        parts=path.split('/')
        with self.directory('/'.join(parts[:-1]) if len(parts)>1 else None) as fd: yield fd,parts[-1]
    @staticmethod
    def _read(fd,name):
        try: f=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,dir_fd=fd)
        except FileNotFoundError: return None
        with os.fdopen(f,'rb') as stream:
            st=os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1 or st.st_mode&0o077 or st.st_size>MAX_BYTES: fail('$.path','SCOPE_DENIED')
            data=stream.read(MAX_BYTES+1); after=os.fstat(stream.fileno()); named=os.stat(name,dir_fd=fd,follow_symlinks=False)
            identity=lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
            if len(data)>MAX_BYTES or identity(st)!=identity(after) or identity(st)!=identity(named): fail('$.path','DIGEST_CONFLICT')
            return data
    def read(self,path):
        try:
            with self.parent(path) as (fd,name): return self._read(fd,name)
        except FileNotFoundError:
            return None
    def directory_exists(self,path):
        try:
            with self.directory(path): return True
        except FileNotFoundError: return False
    def mkdir(self,path):
        with self.parent(path) as (fd,name):
            os.mkdir(name,0o700,dir_fd=fd); os.fsync(fd)
    def rmdir(self,path):
        # Only an approved, empty private directory can be removed.
        with self.directory(path) as fd:
            if os.listdir(fd): fail('$.directory','FOREIGN_MODIFICATION')
        with self.parent(path) as (fd,name):
            os.rmdir(name,dir_fd=fd); os.fsync(fd)
    def replace(self,path,before,after):
        if after is not None and len(after)>MAX_BYTES: fail('$.path','LIMIT_EXCEEDED')
        with self.parent(path) as (fd,name):
            if self._read(fd,name)!=before: fail('$.path','DIGEST_CONFLICT')
            if after==before: return
            if after is None:
                os.unlink(name,dir_fd=fd); os.fsync(fd); return
            temp='.tm-'+uuid4().hex
            f=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600,dir_fd=fd)
            try:
                with os.fdopen(f,'wb') as stream:
                    stream.write(after); stream.flush(); os.fsync(stream.fileno())
                if self._read(fd,name)!=before: fail('$.path','DIGEST_CONFLICT')
                os.replace(temp,name,src_dir_fd=fd,dst_dir_fd=fd); os.fsync(fd)
            finally:
                try: os.unlink(temp,dir_fd=fd)
                except FileNotFoundError: pass
    @contextmanager
    def lock(self,wait_ms=5000,*,shared=False,coordinated=False):
        if type(wait_ms) is not int or not 1<=wait_ms<=60000: fail('$.lock_wait_ms')
        with self.directory() as fd:
            # Re-enter only a lock actually held by this process and thread on
            # this inode. Never upgrade shared to exclusive, and never trust
            # thread-local state inherited by a forked child.
            st=os.fstat(fd); key=(os.getpid(),st.st_dev,st.st_ino)
            held=getattr(_HELD,'locks',None)
            if held is None: held=_HELD.locks={}
            if key in held:
                if not held[key][1] or held[key][0] and not shared: fail('$.lock','LOCK_TIMEOUT')
                yield
                return
            end=time.monotonic()+wait_ms/1000
            while True:
                try: fcntl.flock(fd,(fcntl.LOCK_SH if shared else fcntl.LOCK_EX)|fcntl.LOCK_NB); break
                except BlockingIOError:
                    if time.monotonic()>=end: fail('$.lock','LOCK_TIMEOUT')
                    time.sleep(min(.01,max(0,end-time.monotonic())))
            held[key]=(shared,coordinated)
            try: yield
            finally:
                del held[key]
                fcntl.flock(fd,fcntl.LOCK_UN)


def b64(raw): return None if raw is None else base64.b64encode(raw).decode('ascii')
def unb64(raw):
    if raw is None: return None
    if type(raw) is not str: fail('$.intent','FOREIGN_MODIFICATION')
    try: return base64.b64decode(raw,validate=True)
    except ValueError: fail('$.intent','FOREIGN_MODIFICATION')
def hash_or_none(raw): return None if raw is None else raw_hash(raw)


class Journal:
    """One state tree per bundle, one content tree. Both must already be private.

    A terminal intent and generation are retained; caller separately owns durable
    event receipts, global registry ordering and approval. No implicit recovery.
    """
    def __init__(self,content,state,wait_ms=5000):
        self.content=PrivateTree(content); self.state=PrivateTree(state); self.wait=wait_ms; self.snapshot_limit=32*1024*1024; self.scan_limit=10000
        a,b=Path(content),Path(state)
        if a==b or a in b.parents or b in a.parents: fail('$.root','SCOPE_DENIED')
    def generation(self):
        raw=self.state.read('generation.json')
        return raw,self._generation_record(raw)
    @staticmethod
    def _generation_record(raw):
        if raw is None: return {'generation':0,'inventory':{}}
        obj=decode(raw)
        if not isinstance(obj,dict) or set(obj)!={'generation','inventory'} or type(obj['generation']) is not int or obj['generation']<0 or type(obj['inventory']) is not dict: fail('$.generation')
        for path,digest in obj['inventory'].items():
            if not safe_path(path) or not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest): fail('$.generation')
        return obj
    def _intent(self):
        raw=self.state.read('intent.json'); return raw,decode(raw) if raw is not None else None
    def _validate_intent(self,obj):
        if type(obj) is not dict or set(obj)!={'schema','id','state','before_generation','after_generation','files','directories'} or type(obj['schema']) is not int or obj['schema']!=1 or obj['state'] not in ('intent','committed','rolled-back') or type(obj['files']) is not list or not 1<=len(obj['files'])<=MAX_FILES: fail('$.intent')
        check(ID,obj['id'],'$.intent.id')
        old,new=unb64(obj['before_generation']),unb64(obj['after_generation']); seen=set(); entries=[]
        for row in obj['files']:
            if type(row) is not dict or set(row)!={'path','before','after','before_hash','after_hash'}: fail('$.intent.files')
            path=row['path']
            if not isinstance(path,str) or not safe_path(path) or path in seen: fail('$.intent.files')
            seen.add(path); before,after=unb64(row['before']),unb64(row['after'])
            if before==after or hash_or_none(before)!=row['before_hash'] or hash_or_none(after)!=row['after_hash']: fail('$.intent.files')
            entries.append((path,before,after))
        before_gen=self._generation_record(old); after_gen=self._generation_record(new)
        expected=dict(before_gen['inventory'])
        for p,b,a in entries:
            if expected.get(p)!=hash_or_none(b): fail('$.intent','FOREIGN_MODIFICATION')
            if a is None: expected.pop(p,None)
            else: expected[p]=raw_hash(a)
        if after_gen!={'generation':before_gen['generation']+1,'inventory':expected}: fail('$.intent','FOREIGN_MODIFICATION')
        dirs=obj['directories']
        required={q.as_posix() for p,_,_ in entries for q in Path(p).parents if q!=Path('.')}
        if type(dirs) is not list or len(dirs)>1000 or any(type(d) is not str or d not in required for d in dirs) or len(set(dirs))!=len(dirs): fail('$.intent.directories')
        return old,new,entries,dirs
    def snapshot(self):
        """Consistent bounded view of the committed inventory; no pending reads."""
        with self.state.lock(self.wait,shared=True):
            _,intent=self._intent()
            if intent is not None:
                self._validate_intent(intent)
                if intent['state']=='intent': fail('$.intent','PENDING_INTENT')
            _,gen=self.generation(); files={}; total=0
            if len(gen['inventory'])>self.scan_limit: fail('$.snapshot','LIMIT_EXCEEDED')
            for path,wanted in gen['inventory'].items():
                raw=self.content.read(path)
                if raw is None or raw_hash(raw)!=wanted: fail('$.inventory','FOREIGN_MODIFICATION')
                total+=len(raw)
                if total>self.snapshot_limit: fail('$.snapshot','LIMIT_EXCEEDED')
                files[path]=raw
            return gen['generation'],files
    def apply(self,expected,changes,*,inject=lambda boundary:None,adopt=False):
        """changes is path -> (expected bytes or None, replacement bytes or None)."""
        with self.state.lock(self.wait):
            old_intent,prior=self._intent()
            if prior is not None and prior.get('state')=='intent': fail('$.intent','PENDING_INTENT')
            if prior is not None: self._validate_intent(prior)
            old_gen,gen=self.generation()
            if type(expected) is not int or gen['generation']!=expected: fail('$.generation','GENERATION_CONFLICT')
            if not 1<=len(changes)<=MAX_FILES: fail('$.changes','LIMIT_EXCEEDED')
            inv=dict(gen['inventory']); entries=[]
            for path,wanted in inv.items():
                actual=self.content.read(path)
                if hash_or_none(actual)!=wanted and not (adopt and path in changes and actual==changes[path][1] and hash_or_none(changes[path][0])==wanted): fail('$.inventory','FOREIGN_MODIFICATION')
            for p in sorted(changes,key=lambda p:(Path(p).name in ('index.md','log.md'),p)):
                before,after=changes[p]
                actual=self.content.read(p)
                if (actual!=before and not (adopt and actual==after and before is not None)) or hash_or_none(before)!=inv.get(p): fail('$.changes','DIGEST_CONFLICT')
                if before==after: continue
                entries.append({'path':p,'before':b64(before),'after':b64(after),'before_hash':hash_or_none(before),'after_hash':hash_or_none(after)})
                if after is None: inv.pop(p,None)
                else: inv[p]=raw_hash(after)
            if not entries: return {'changed':False,'generation':expected}
            new_gen=canonical({'generation':expected+1,'inventory':inv})
            dirs=set()
            for entry in entries:
                if entry['after'] is not None:
                    for p in Path(entry['path']).parents:
                        if p!=Path('.') and not self.content.directory_exists(p.as_posix()): dirs.add(p.as_posix())
            obj={'schema':1,'id':uuid4().hex,'state':'intent','before_generation':b64(old_gen),'after_generation':b64(new_gen),'files':entries,'directories':sorted(dirs,key=lambda p:(p.count('/'),p))}
            raw=canonical(obj)
            if len(raw)>MAX_BYTES: fail('$.intent','LIMIT_EXCEEDED')
            inject('before-intent'); self.state.replace('intent.json',old_intent,raw); inject('after-intent')
            return self._recover(raw,obj,'forward',inject)
    def _recover(self,raw,obj,strategy,inject):
        old,new,entries,dirs=self._validate_intent(obj)
        generation=self.state.read('generation.json')
        if generation not in (old,new): fail('$.generation','FOREIGN_MODIFICATION')
        actual={p:self.content.read(p) for p,_,_ in entries}
        # Validate all targets and unaffected managed bytes before any new effects.
        for p,b,a in entries:
            if actual[p] not in (b,a): fail('$.changes','FOREIGN_MODIFICATION')
        for p,h in self._generation_record(old)['inventory'].items():
            if p not in actual and hash_or_none(self.content.read(p))!=h: fail('$.inventory','FOREIGN_MODIFICATION')
        # In newly created directories, only intended descendants may exist.
        allowed={p for p,_,_ in entries}|set(dirs)
        for d in dirs:
            if self.content.directory_exists(d):
                with self.content.directory(d) as fd:
                    if any(d+'/'+name not in allowed for name in os.listdir(fd)): fail('$.directory','FOREIGN_MODIFICATION')
        if strategy=='forward':
            for d in dirs:
                if not self.content.directory_exists(d): self.content.mkdir(d); inject('directory:'+d)
        for p,b,a in entries if strategy=='forward' else reversed(entries):
            target=a if strategy=='forward' else b
            if actual[p]!=target: self.content.replace(p,actual[p],target)
            inject('file:'+p)
        if strategy=='rollback':
            for d in reversed(dirs):
                if self.content.directory_exists(d): self.content.rmdir(d); inject('remove-directory:'+d)
        target_gen=new if strategy=='forward' else old
        for p,b,a in entries:
            if self.content.read(p)!=(a if strategy=='forward' else b): fail('$.changes','FOREIGN_MODIFICATION')
        self.state.replace('generation.json',generation,target_gen); inject('generation')
        terminal=dict(obj,state='committed' if strategy=='forward' else 'rolled-back')
        self.state.replace('intent.json',raw,canonical(terminal)); inject('terminal')
        return {'changed':True,'transaction_id':obj['id'],'state':terminal['state'],'generation':self.generation()[1]['generation']}
    def recover(self,strategy,*,inject=lambda boundary:None,expected_transaction=None):
        if strategy not in ('forward','rollback'): fail('$.strategy')
        with self.state.lock(self.wait):
            raw,obj=self._intent()
            if obj is None:
                if expected_transaction is not None: fail('$.transaction','NOT_FOUND')
                return {'changed':False,'state':'absent'}
            self._validate_intent(obj)
            if expected_transaction is not None and obj['id']!=expected_transaction: fail('$.transaction','NOT_FOUND')
            if obj['state']!='intent': return {'changed':False,'state':obj['state']}
            return self._recover(raw,obj,strategy,inject)
