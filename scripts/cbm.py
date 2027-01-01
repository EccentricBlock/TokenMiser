#!/usr/bin/env python3
"""Opt-in CBM host provisioning. Native runtime operations require reviewed compatibility evidence."""
import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import platform
import re
import selectors
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid

from cbm_protocol import Session, strict_json
from cbm_state import atomic, checked, encode, load, lock, private_dir, read, recover, transaction

VERSION='1.4.0'
MAX_BINARY=768*1024*1024
QUERY=('list_projects','index_status','check_index_coverage','search_graph','search_code','trace_path',
       'get_code_snippet','get_file_outline','get_graph_schema','get_architecture','query_graph','detect_changes','compare_graphs')
SETTINGS={'auto_index':'false','auto_watch':'true','watcher_enabled':'true','ignore_worktrees':'true','watch_non_git':'false'}
SERVICE='tokenmiser-cbm.service'
RECONCILE='tokenmiser-cbm-reconcile.service'
HEALTH='tokenmiser-cbm-health.service'
TIMER='tokenmiser-cbm-health.timer'
MAX_PROJECTS=128
STATE_FILES=('cbm.py','cbm_state.py','cbm_protocol.py','compatibility.json','lease.json','journal.json','observed.json','index-intents.json','settings-intent.json')
GATES=('passive-status','status-identity','settings-readback','ui-disabled','canonical-environment',
       'watch-after-disconnect','cache-only-index','admission-canaries','schema-effects','systemd-lifecycle')


def file_identity(path, executable=False):
    """Structural local-file safety, not publisher authentication or a content hash."""
    path=checked(Path(path)); st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or not 0<st.st_size<=MAX_BINARY:
        raise ValueError('unsafe local artefact')
    if executable and not os.access(path,os.X_OK):raise ValueError('local binary is not executable')
    return [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_mode]


def verify_binary(contract):
    if file_identity(contract['binary'],executable=True)!=contract['binary_identity']:
        raise ValueError('local executable changed since staging; coordinate native revalidation and clean provisioning')


def extract_binary(archive,target,name='codebase-memory-mcp'):
    """Copy only the executable from an operator-trusted local release archive."""
    archive=checked(Path(archive));target=checked(Path(target));before=file_identity(archive)
    if target.exists() or not target.parent.is_dir():raise ValueError('new target in existing private directory required')
    fd,tmp=tempfile.mkstemp(prefix='.cbm-extract-',dir=target.parent);total=0;count=0;found=False
    try:
        with os.fdopen(fd,'wb') as out,os.fdopen(os.open(archive,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as src,tarfile.open(fileobj=src,mode='r|*') as tar:
            for member in tar:
                count+=1;total+=member.size
                path=Path(member.name)
                if count>1000 or total>2*MAX_BINARY or member.size<0 or member.size>MAX_BINARY or path.is_absolute() or '..' in path.parts or any(ord(c)<32 for c in member.name) or not (member.isfile() or member.isdir()):raise ValueError('unsafe or oversized archive member')
                if member.isfile() and path.name==name:
                    if found:raise ValueError('ambiguous executable in archive')
                    found=True
                    with tar.extractfile(member) as inp:shutil.copyfileobj(inp,out)
            out.flush();os.fchmod(out.fileno(),0o700);os.fsync(out.fileno())
        if not found or file_identity(archive)!=before:raise ValueError('executable absent or archive changed')
        file_identity(Path(tmp),executable=True);os.link(tmp,target)
        return {'extracted':True,'trust':'operator-supplied local archive; no publisher/digest verification'}
    finally:Path(tmp).unlink(missing_ok=True)


def home_paths():
    import pwd
    if os.getuid()==0 or os.geteuid()!=os.getuid() or platform.system()!='Linux':
        raise ValueError('run as the non-root target Linux account')
    home=checked(Path(pwd.getpwuid(os.getuid()).pw_dir))
    if Path(os.environ.get('HOME',''))!=home: raise ValueError('HOME differs from account home')
    return home, checked(home/'.config/tokenmiser/cbm')


def resolve_binary(home, value):
    candidate=value or shutil.which('codebase-memory-mcp') or str(home/'.local/bin/codebase-memory-mcp')
    return checked(Path(candidate))


def root_identity(path, home):
    p=checked(Path(path))
    if p==home or home not in p.parents or any(x in {'.ssh','.aws','.gnupg','.kube','.docker','.password-store','.git'} for x in p.parts):
        raise ValueError('root must be a specific authorised checkout below HOME')
    st=p.stat(); git=checked(p/'.git')
    # Default only ordinary Git checkouts, not linked worktrees, broad forests or non-Git roots.
    if not stat.S_ISDIR(st.st_mode) or not git.is_dir(): raise ValueError('ordinary Git checkout required; use native fallback for worktrees/non-Git')
    gst=git.stat()
    git_env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    code,top=run_bounded(['git','--no-optional-locks','-C',str(p),'rev-parse','--show-toplevel','--absolute-git-dir'],git_env,str(p))
    if code or top.splitlines()!=[str(p),str(git)]:raise ValueError('unverified Git checkout identity')
    return {'path':str(p),'device':st.st_dev,'inode':st.st_ino,'git_device':gst.st_dev,'git_inode':gst.st_ino}



DISCOVERY_EXCLUSIONS=frozenset({'.git','.ssh','.aws','.gnupg','.kube','.docker','.password-store','node_modules','vendor','target','.terraform','.venv','__pycache__','.worktrees'})
MAX_DISCOVERY_DIRS=50000


def collection_identity(path,home):
    p=checked(Path(path))
    if home not in p.parents or any(part in DISCOVERY_EXCLUSIONS for part in p.relative_to(home).parts) or not p.is_dir():
        raise ValueError('collection must be a specific physical directory below HOME, outside excluded trees')
    st=p.stat()
    return {'path':str(p),'device':st.st_dev,'inode':st.st_ino}


def collection_record(name,path,home):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',name):raise ValueError('invalid collection name')
    return {'name':name,'identity':collection_identity(path,home)}


def discover_repos(paths,home):
    """Read-only bounded discovery; stop at checkout boundaries, never follow links."""
    found={}; skipped=[]; visits=0
    def fail(exc):raise ValueError('repository discovery incomplete: '+str(exc)) from exc
    for path in paths:
        identity=collection_identity(path,home)
        for folder,dirs,files in os.walk(identity['path'],topdown=True,followlinks=False,onerror=fail):
            visits+=1
            if visits>MAX_DISCOVERY_DIRS:raise ValueError('discovery directory limit exceeded; narrow scope')
            root=Path(folder)
            if '.git' in dirs or '.git' in files:
                dirs[:]=[]
                try: found[str(root)]=root_identity(root,home)
                except (ValueError,OSError) as exc:
                    skipped.append({'path':str(root),'reason':str(exc)})
                if len(found)>MAX_PROJECTS or len(skipped)>MAX_PROJECTS:raise ValueError('discovery result limit exceeded; narrow scope')
                continue
            dirs[:]=sorted(d for d in dirs if d not in DISCOVERY_EXCLUSIONS and not (root/d).is_symlink())
        if collection_identity(path,home)!=identity:raise ValueError('collection replaced during discovery')
    return {'candidates':sorted(found),'skipped':skipped,'policy':'ordinary Git roots only; links, excluded directories and nested checkouts within discovered Git roots not traversed; no admission or indexing'}


def collection_roots(m,names):
    entries=m.get('collections',[]);home=Path(m['contract']['home']); roots=[]
    for name in names:
        matches=[e for e in entries if e['name']==name]
        if len(matches)!=1:raise ValueError('unknown collection: '+name)
        ident=matches[0]['identity']
        if collection_identity(ident['path'],home)!=ident:raise ValueError('collection identity changed; remove/reapprove')
        roots.append(ident['path'])
    return roots


def selected_inventory(m,roots=None,collections=None):
    inventory=m['inventory']; selected=set(roots or [])
    for name in collections or []:
        path=Path(collection_roots(m,[name])[0]); matches={e['identity']['path'] for e in inventory if Path(e['identity']['path'])==path or path in Path(e['identity']['path']).parents}
        if not matches:raise ValueError('collection has no approved projects: '+name)
        selected.update(matches)
    if not roots and not collections:return inventory
    if not selected <= {e['identity']['path'] for e in inventory}:raise ValueError('unapproved targeted root')
    return [e for e in inventory if e['identity']['path'] in selected]


def register_roots(m,paths,home):
    if m['mode']!='managed':raise ValueError('external inventory is read-only')
    inventory=list(m['inventory']); added=[]; c=m['contract']
    for path in paths:
        ident=root_identity(path,home); root=Path(ident['path'])
        validate_domains(home,c['binary'],c['cache'],c['runtime'],[root])
        existing=[e for e in inventory if e['identity']['path']==str(root)]
        if existing:
            if len(existing)!=1 or existing[0]['identity']!=ident:raise ValueError('existing checkout identity changed; explicit reapproval required')
            continue
        if len(inventory)>=MAX_PROJECTS:raise ValueError('approved root limit exceeded')
        if any(overlaps(root,e['identity']['path']) for e in inventory):raise ValueError('overlapping inventory root')
        item={'id':uuid.uuid4().hex,'identity':ident,'watch':True,'approved_at':datetime.now(timezone.utc).isoformat()}
        inventory.append(item);added.append(str(root))
    return inventory,added


def write_manifest(state,m):
    old=read(state/'manifest.json');transaction(state/'journal.json',[(state/'manifest.json',old,encode(m),0o600)])

def command_env(contract, root=None):
    env=dict(os.environ)
    desired=contract['environment']
    # Refuse inherited conflicting startup settings, including explicitly unset ones.
    if any(k.startswith('CBM_') and k not in {'CBM_CACHE_DIR','CBM_RUNTIME_DIR','CBM_WORKERS','CBM_LOG_LEVEL','CBM_DIAGNOSTICS','CBM_MEM_BUDGET_MB','CBM_ALLOWED_ROOT','CBM_DOWNLOAD_URL'} for k in env):
        raise ValueError('unreviewed inherited CBM environment variable')
    for key in ('CBM_CACHE_DIR','CBM_RUNTIME_DIR','CBM_WORKERS','CBM_LOG_LEVEL','CBM_DIAGNOSTICS','CBM_MEM_BUDGET_MB','CBM_ALLOWED_ROOT','CBM_DOWNLOAD_URL'):
        target= str(root) if key=='CBM_ALLOWED_ROOT' and root is not None else desired.get(key)
        if key in env and env[key]!=target: raise ValueError('conflicting inherited '+key)
        if target is None: env.pop(key,None)
        else: env[key]=target
    return env


def run_bounded(argv, env, cwd, timeout=10, include_stderr=False):
    """Bound both pipes and terminate only the owned frontend on timeout."""
    with subprocess.Popen(argv,env=env,cwd=cwd,stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:
        deadline=time.monotonic()+timeout; buffers=[bytearray(),bytearray()]
        try:
            with selectors.DefaultSelector() as sel:
                for i,pipe in enumerate((p.stdout,p.stderr)):
                    os.set_blocking(pipe.fileno(),False);sel.register(pipe,selectors.EVENT_READ,i)
                while sel.get_map():
                    remaining=deadline-time.monotonic()
                    if remaining<=0:raise TimeoutError('command deadline exceeded')
                    events=sel.select(remaining)
                    if not events:raise TimeoutError('command deadline exceeded')
                    for key,_ in events:
                        data=os.read(key.fd,65536)
                        if not data:sel.unregister(key.fileobj);continue
                        buf=buffers[key.data];buf.extend(data)
                        if len(buf)>65536:raise ValueError('command output budget exceeded')
            code=p.wait(timeout=max(.01,deadline-time.monotonic()))
            out = buffers[0].decode('utf-8','strict').strip()
            if include_stderr:
                return code, out, buffers[1].decode('utf-8','replace').strip()
            return code, out
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=2)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=2)


def native(m, args, timeout=10):
    c=m['contract']; binary=Path(c['binary'])
    verify_binary(c)
    return run_bounded([str(binary),*args],command_env(c),c['home'],timeout)


def inspect_plan(state,plan):
    if plan['mode']=='disabled':return {'mode':'disabled','writes':False}
    c=plan['contract']; cache=Path(c['cache']); binary=Path(c['binary'])
    details={'binary':'existing-local' if binary.exists() else 'staged-source-required','cache':'existing' if cache.exists() else 'absent','ownership':'absent','native_process_state':'not-probed'}
    if read(state/'manifest.json') is not None:
        m=manifest(state);verify_owned(m);details['ownership']='same-release';details['configuration_matches']=m['mode']==plan['mode'] and m['contract']==c and m['health_interval']==plan['health_interval'] and [e['identity'] for e in m['inventory']]==plan['roots'] and m.get('collections',[])==plan.get('collections',[]);details['pending_transaction']=read(state/'journal.json') is not None
    else:
        collisions=[str(state/name) for name in STATE_FILES if read(state/name) is not None]
        if plan['mode']=='managed':collisions += [str(Path(c['home'])/'.config/systemd/user'/name) for name in (SERVICE,RECONCILE,HEALTH,TIMER) if read(Path(c['home'])/'.config/systemd/user'/name) is not None]
        details['unowned_collisions']=collisions
    return details

def overlaps(a,b):
    a,b=Path(a),Path(b)
    return a==b or a in b.parents or b in a.parents


def validate_domains(home,binary,cache,runtime,roots):
    state=home/'.config/tokenmiser/cbm'
    units=home/'.config/systemd/user'
    domains=[Path(binary),Path(cache),state,units]+([Path(runtime)] if runtime else [])
    if any(overlaps(a,b) for i,a in enumerate(domains) for b in domains[i+1:]):
        raise ValueError('binary, cache, runtime and managed configuration paths must be disjoint')
    if any(overlaps(root,d) for root in roots for d in domains):
        raise ValueError('checkout overlaps binary, cache, runtime or managed configuration')
    for path in (Path(cache),Path(runtime) if runtime else None):
        if path is not None and path.exists():
            st=path.stat()
            if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
                raise ValueError('existing cache/runtime must be a private account-owned directory')


def config(args,home):
    mode=args.mode
    if mode=='disabled': return {'mode':mode}
    binary=resolve_binary(home,args.binary)
    arch=platform.machine()
    source=checked(Path(args.source_binary)) if args.source_binary else binary
    source_identity=file_identity(source,executable=True)
    release=args.release or 'operator-unreported'
    if not isinstance(release,str) or not release.strip() or len(release)>128 or any(ord(ch)<32 for ch in release):raise ValueError('invalid operator release label')
    if binary.exists() and (source!=binary or file_identity(binary,executable=True)!=source_identity):raise ValueError('existing binary conflicts; never replace automatically')
    if not binary.exists() and mode=='external': raise ValueError('external binary must already exist')
    cache=checked(Path(args.cache or str(home/'.cache/codebase-memory-mcp')))
    runtime=checked(Path(args.runtime)) if args.runtime else None
    if home not in cache.parents or (runtime and home not in runtime.parents): raise ValueError('explicit private paths below HOME required')
    if runtime and (runtime==cache or runtime in cache.parents or cache in runtime.parents): raise ValueError('cache/runtime must be distinct')
    if not 1<=args.workers<=256: raise ValueError('invalid worker count')
    env={'CBM_CACHE_DIR':str(cache),'CBM_WORKERS':str(args.workers),'CBM_LOG_LEVEL':'warn','CBM_DIAGNOSTICS':'false'}
    if runtime: env['CBM_RUNTIME_DIR']=str(runtime)
    c={'home':str(home),'uid':os.getuid(),'binary':str(binary),'binary_identity':source_identity,'release':release,'architecture':arch,'provenance':args.provenance or 'operator-trusted local executable; publisher not verified',
       'cache':str(cache),'runtime':str(runtime) if runtime else None,'environment':env,'policy_revision':1}
    command_env(c)
    if len(args.root)>MAX_PROJECTS:raise ValueError('approved root limit exceeded')
    roots=[root_identity(x,home) for x in args.root]
    if len({r['path'] for r in roots})!=len(roots) or any(Path(x['path']) in Path(y['path']).parents for x in roots for y in roots):
        raise ValueError('duplicate or overlapping approved roots')
    if not 15<=args.health_interval<=3600:raise ValueError('invalid health interval')
    collections=[]
    for value in getattr(args,'collection',[]):
        name,sep,path=value.partition('=')
        if not sep:raise ValueError('collection syntax NAME=/absolute/path')
        collections.append(collection_record(name,path,home))
    if len(collections)>MAX_PROJECTS or len({e['name'] for e in collections})!=len(collections):raise ValueError('duplicate or excessive collections')
    discovery=discover_repos([e['identity']['path'] for e in collections]+getattr(args,'discover_repos',[]),home) if args.action=='plan' and (collections or getattr(args,'discover_repos',[])) else None
    if args.action=='apply' and getattr(args,'discover_repos',[]):raise ValueError('discovery is preview only; pass explicit --root values')
    if not roots and not (args.action=='plan' and discovery is not None): raise ValueError('active integration requires 1–128 explicitly approved roots')
    validate_domains(home,binary,cache,runtime,[r['path'] for r in roots])
    return {'mode':mode,'contract':c,'contract_sha256':hashlib.sha256(encode(c)).hexdigest(),'source_binary':str(source),'roots':roots,'collections':collections,'discovery':discovery,'health_interval':args.health_interval}


def quote_unit(value):
    if any(ord(c)<32 or ord(c)==127 for c in value):raise ValueError('unsafe systemd argument')
    return '"'+value.replace('\\','\\\\').replace('"','\\"').replace('%','%%').replace('$','$$')+'"'


def unit_files(state, interval):
    if not 15<=interval<=3600: raise ValueError('health interval out of range')
    executable=' '.join(map(quote_unit,[sys.executable,'-B',str(state/'cbm.py')]))
    base='[Service]\nType=oneshot\nUMask=0077\n'
    return {SERVICE:('[Unit]\nDescription=TokenMiser CBM startup controller\n\n'+base+'RemainAfterExit=yes\n'
                      +f'ExecStart={executable} service-start\nExecStop={executable} service-stop\nTimeoutStartSec=90\nTimeoutStopSec=60\n\n[Install]\nWantedBy=default.target\n'),
            RECONCILE:('[Unit]\nDescription=Restore approved CBM watches\nRequires='+SERVICE+'\nAfter='+SERVICE+'\nPartOf='+SERVICE+'\n\n'+base+
                       f'ExecStart={executable} reconcile\nTimeoutStartSec=infinity\n\n[Install]\nWantedBy=default.target\n'),
            HEALTH:('[Unit]\nDescription=Passive TokenMiser CBM health\n\n'+base+f'ExecStart={executable} health\nTimeoutStartSec=10\n'),
            TIMER:('[Unit]\nDescription=Periodic passive CBM health\nPartOf='+SERVICE+'\n\n[Timer]\n'+f'OnBootSec={interval}s\nOnUnitActiveSec={interval}s\nUnit={HEALTH}\n\n[Install]\nWantedBy=timers.target\n')}


def manifest(state):
    st=checked(state).stat()
    if st.st_uid!=os.getuid() or not stat.S_ISDIR(st.st_mode) or st.st_mode&0o077:raise ValueError('private state required')
    m=load(state/'manifest.json')
    if m.get('product')!='TokenMiser-CBM' or m.get('version')!=VERSION or m.get('schema')!=1 or m.get('mode') not in ('managed','external'):
        raise ValueError('foreign ownership state; no migration')
    if m['contract']['uid']!=os.getuid() or Path(m['contract']['home'])/'.config/tokenmiser/cbm'!=state: raise ValueError('account/state mismatch')
    expected={str(state/name) for name in ('cbm.py','cbm_state.py','cbm_protocol.py')}
    if m['mode']=='managed':expected|={str(Path(m['contract']['home'])/'.config/systemd/user'/name) for name in (SERVICE,RECONCILE,HEALTH,TIMER)}
    if set(m['owned'])!=expected or any(not re.fullmatch(r'[a-f0-9]{64}',x) for x in m['owned'].values()):raise ValueError('invalid managed inventory')
    return m


def verify_owned(m):
    for name,sha in m['owned'].items():
        data=read(Path(name))
        if data is None or hashlib.sha256(data).hexdigest()!=sha: raise ValueError('owned file changed: '+name)


def stage(state,plan):
    if plan['mode']=='disabled': return {'state':'disabled','changed':False}
    if read(state/'journal.json') is not None:raise ValueError('pending transaction; recover first')
    existing=read(state/'manifest.json')
    if existing is not None:
        old=manifest(state); verify_owned(old)
        if any(old[k]!=plan[k] for k in ('mode','contract','health_interval')) or [r['identity'] for r in old['inventory']]!=plan['roots'] or old.get('collections',[])!=plan.get('collections',[]):
            raise ValueError('existing integration differs; use original remove and explicit clean configuration')
        verify_binary(old['contract'])
        return {'state':'staged','changed':False}
    if any(read(state/name) is not None for name in STATE_FILES):raise ValueError('partial unowned integration; inspect before staging')
    c=dict(plan['contract']); binary=Path(c['binary']); source=Path(plan['source_binary'])
    if file_identity(source,executable=True)!=c['binary_identity']:raise ValueError('local source changed since plan')
    # Binary publication is separate from the integration journal: retain local binaries on failure/removal.
    if not binary.exists():
        if Path(c['home']) not in binary.parents:raise ValueError('new binary must be below HOME')
        if any(read(state/name) is not None for name in STATE_FILES):raise ValueError('partial unowned integration; inspect before staging')
        if plan['mode']=='managed' and any(read(Path(c['home'])/'.config/systemd/user'/name) is not None for name in unit_files(state,plan['health_interval'])):raise ValueError('existing unowned unit')
        checked(binary.parent).mkdir(mode=0o700,parents=True,exist_ok=True)
        fd,temp=tempfile.mkstemp(prefix='.cbm-',dir=binary.parent)
        try:
            with os.fdopen(fd,'wb') as f, os.fdopen(os.open(source,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as inp:
                shutil.copyfileobj(inp,f); f.flush(); os.fchmod(f.fileno(),0o700); os.fsync(f.fileno())
            if file_identity(source,executable=True)!=c['binary_identity']:raise ValueError('source changed while staging')
            file_identity(Path(temp),executable=True)
            os.link(temp,binary)  # exclusive publish, never overwrite existing binary
        finally:
            Path(temp).unlink(missing_ok=True)
    c['binary_identity']=file_identity(binary,executable=True)
    files={}
    for name in ('cbm.py','cbm_state.py','cbm_protocol.py'):
        files[state/name]=Path(__file__).with_name(name).read_bytes()
    if plan['mode']=='managed':
        units=checked(Path(c['home'])/'.config/systemd/user')
        units.mkdir(mode=0o700,parents=True,exist_ok=True)
        files.update({units/name:text.encode() for name,text in unit_files(state,plan['health_interval']).items()})
    changes=[]
    for p,data in files.items():
        if read(p) is not None: raise ValueError('unowned integration file: '+str(p))
        changes.append((p,None,data,0o600))
    m={'product':'TokenMiser-CBM','version':VERSION,'schema':1,'mode':plan['mode'],'contract':c,
       'health_interval':plan['health_interval'],'owned':{str(p):hashlib.sha256(d).hexdigest() for p,d in files.items()},
       'inventory':[{'id':uuid.uuid4().hex,'identity':r,'watch':True,'approved_at':datetime.now(timezone.utc).isoformat()} for r in plan['roots']],
       'clients':{},'compatibility':None,'collections':plan.get('collections',[])}
    changes.append((state/'manifest.json',None,encode(m),0o600))
    transaction(state/'journal.json',changes)
    return {'state':'staged','changed':True,'runtime':'not activated','binary_retained_on_remove':True,'contract_sha256':hashlib.sha256(encode(c)).hexdigest(),'binary_identity':c['binary_identity']}


def compatibility(m, state):
    raw=read(state/'compatibility.json')
    if raw is None or hashlib.sha256(raw).hexdigest()!=m.get('compatibility'):
        raise ValueError('no approved compatibility record')
    record=strict_json(raw)
    verify_binary(m['contract']); validate_record(m,record)
    return record


def valid_registration(name):
    return isinstance(name,str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',name) is not None and '__' not in name

def validate_record(m,r):
    if r.get('release')!=m['contract']['release'] or r.get('binary_identity')!=m['contract']['binary_identity'] or r.get('architecture')!=m['contract']['architecture']:
        raise ValueError('compatibility record does not bind to binary')
    if r.get('contract_sha256')!=hashlib.sha256(encode(m['contract'])).hexdigest():raise ValueError('compatibility does not bind canonical launch contract')
    if not isinstance(r.get('provenance'),str) or not r['provenance'].strip() or not isinstance(r.get('evidence'),dict):raise ValueError('operator provenance/trust statement and evidence required')
    required=GATES if m['mode']=='managed' else ('passive-status','canonical-environment','ui-disabled','schema-effects')
    if any(not isinstance(r['evidence'].get(g),str) or not r['evidence'][g].strip() for g in required):raise ValueError('missing native evidence gate')
    if not isinstance(r.get('query_tools'),list) or not r['query_tools'] or len(set(r['query_tools']))!=len(r['query_tools']) or not set(r['query_tools'])<=set(QUERY):raise ValueError('invalid reviewed query subset')
    if not isinstance(r.get('schemas'),dict) or not set(r['query_tools'])<=set(r['schemas']):raise ValueError('reviewed actual tool schemas required')
    for _name,schema in r['schemas'].items():
        if not isinstance(schema,dict):raise ValueError('invalid schema')
    if r.get('protocol') not in ('2024-11-05','2025-03-26','2025-06-18','2025-11-25'):raise ValueError('unsupported protocol record')
    for name in ('stopped','persistent'):
        case=r.get('status',{}).get(name,{})
        if type(case.get('exit')) is not int or not isinstance(case.get('pattern'),str) or not case['pattern'] or len(case['pattern'])>512:raise ValueError('reviewed native status pattern required')
        rx=re.compile(case['pattern'])
        if name=='persistent' and 'identity' not in rx.groupindex:raise ValueError('native daemon identity required')
    profiles=r.get('frontend_args',[])
    if profiles not in ([],['--tool-profile=scout'],['--tool-profile=analysis']):raise ValueError('unsupported frontend arguments')
    if profiles:
        if not isinstance(r['evidence'].get('frontend-profile'),str) or not r['evidence']['frontend-profile'].strip():raise ValueError('native frontend profile enforcement evidence required')
        prof=r.get('frontend_schemas')
        if not isinstance(prof,dict) or not set(r['query_tools'])<=set(prof) or not set(prof)<=set(QUERY) or any(not isinstance(v,dict) or encode(v)!=encode(r['schemas'].get(k)) for k,v in prof.items()):raise ValueError('reviewed profile must expose only known query schemas and the approved subset')
    mapping=r.get('mapping',{})
    if not all(isinstance(mapping.get(k),str) and mapping[k] for k in ('project_path','project_id')) or not {'list_projects','index_status'}<=set(r['schemas']):raise ValueError('native project binding schemas required')
    if m['mode']=='managed':
        if set(r.get('settings',{}))!=set(SETTINGS) or any(not isinstance(v,str) or not v for v in r['settings'].values()):raise ValueError('exact desired setting readback required (including unsupported-key gate)')
        if not {'list_projects','index_status','index_repository'}<=set(r['schemas']):raise ValueError('registration schemas required')
        if not isinstance(r.get('index_args'),dict) or 'repo_path' in r['index_args'] or 'project' in r['index_args'] or r['index_args'].get('async',False) is not False:raise ValueError('reviewed synchronous cache-only index arguments required')
        mapping=r.get('mapping',{})
        if not all(isinstance(mapping.get(k),str) and mapping[k] for k in ('project_path','project_id','watch_field')):raise ValueError('native result mapping required')
        if 'watch_value' not in mapping or not isinstance(mapping.get('indexed_status'),list) or not mapping['indexed_status'] or any(not isinstance(v,str) or not v for v in mapping['indexed_status']):raise ValueError('native terminal/watch values required')
    for kind,entry in r.get('harnesses',{}).items():
        if kind not in ('claude','vscode') or not isinstance(entry,dict) or not isinstance(entry.get('config'),str) or not Path(entry['config']).is_absolute() or not valid_registration(entry.get('registration')) or not isinstance(entry.get('evidence'),str) or not entry['evidence'].strip():
            raise ValueError('reviewed client path, registration and permission evidence required')


def approve(m,state,path):
    verify_binary(m['contract']); record=load(path); validate_record(m,record)
    data=encode(record); old=read(state/'compatibility.json')
    if old is not None and hashlib.sha256(old).hexdigest()!=m.get('compatibility'):raise ValueError('compatibility drift')
    if m.get('compatibility') and old!=data:raise ValueError('changed compatibility requires clean removal')
    before=read(state/'manifest.json'); m['compatibility']=hashlib.sha256(data).hexdigest()
    transaction(state/'journal.json',[(state/'compatibility.json',old,data,0o600),(state/'manifest.json',before,encode(m),0o600)])
    return {'approved_record':True,'note':'operator attestation, not independently executed native tests'}


def daemon_status(m,r):
    code,out=native(m,['daemon','status'])
    matches=[]
    for name,case in r['status'].items():
        if name not in ('stopped','persistent'):continue
        match=re.fullmatch(case['pattern'],out) if code==case['exit'] else None
        if match:matches.append((name,match.groupdict().get('identity')))
    if len(matches)!=1 or (matches[0][0]=='persistent' and not matches[0][1]):return ('unknown',None)
    return matches[0]


def verify_settings(m,r):
    c=m['contract']; cache=checked(Path(c['cache']))
    if not cache.is_dir() or cache.stat().st_uid!=os.getuid() or cache.stat().st_mode & 0o077:raise ValueError('private cache required')
    if c['runtime'] and (not Path(c['runtime']).is_dir() or checked(Path(c['runtime'])).stat().st_mode & 0o077):raise ValueError('private runtime required')
    ui=load(cache/'config.json')
    if ui.get('ui_enabled') is not False:raise ValueError('explicit UI disable required before startup')
    for key,want in r['settings'].items():
        code,out=native(m,['config','get',key])
        if code!=0 or out!=want:raise ValueError('shared setting not verified: '+key)


def read_setting(m,key):
    code,out=native(m,['config','get',key])
    if code!=0 or not out or len(out)>1024:raise ValueError('cannot verify current native setting: '+key)
    return out


def settings_check(m,state,r):
    """Active CLI readback, not a passive/non-starting doctor."""
    if m['mode']!='managed':raise ValueError('external settings are not owned')
    if daemon_status(m,r)[0]!='stopped':raise ValueError('drain clients and verify stopped daemon before settings inspection')
    cache=checked(Path(m['contract']['cache']))
    if not cache.exists() or not any(cache.iterdir()):return {'cache':'empty','settings':{},'pending':read(state/'settings-intent.json') is not None}
    if not cache.is_dir() or cache.stat().st_uid!=os.getuid() or cache.stat().st_mode&0o077:raise ValueError('private cache required')
    ui=load(cache/'config.json')
    if ui.get('ui_enabled') is not False:raise ValueError('explicit UI disable required before settings probes')
    matched={}
    for key,want in r['settings'].items():
        matched[key]=read_setting(m,key)==want
        if daemon_status(m,r)[0]!='stopped':raise ValueError('settings probe unexpectedly started daemon')
    return {'cache':'existing','settings':matched,'all_match':all(matched.values()),'pending':read(state/'settings-intent.json') is not None}


def configure(m,state,r,resume=False):
    """Initialise a new cache. Resume only a recorded, operator-approved owned initialisation.

    Never rewrite a pre-existing shared cache. Settings effects are not file-transaction rollback.
    """
    if m['mode']!='managed':raise ValueError('external settings are not owned')
    if daemon_status(m,r)[0]!='stopped':raise ValueError('drain clients and stop external daemon explicitly')
    cache=checked(Path(m['contract']['cache']));intent_path=state/'settings-intent.json'
    raw=read(intent_path)
    contract_hash=hashlib.sha256(encode(m['contract'])).hexdigest()
    if raw is None:
        if resume:raise ValueError('no owned settings initialisation to resume')
        if cache.exists() and any(cache.iterdir()):
            verify_settings(m,r)
            if daemon_status(m,r)[0]!='stopped':raise ValueError('settings probe unexpectedly started daemon; no takeover')
            return {'settings':'already matching','changed':False}
        private_dir(cache)
        if m['contract']['runtime']:private_dir(Path(m['contract']['runtime']))
        st=cache.stat();intent={'contract_sha256':contract_hash,'cache_identity':[st.st_dev,st.st_ino],'completed':{},'pending':None}
        atomic(intent_path,encode(intent),expected=None)
    else:
        if not resume:raise ValueError('pending settings initialisation; review and explicitly resume')
        intent=strict_json(raw)
        if not cache.is_dir():raise ValueError('owned initialisation cache missing; retain intent')
        st=private_dir(cache).stat()
        if intent.get('contract_sha256')!=contract_hash or intent.get('cache_identity')!=[st.st_dev,st.st_ino]:raise ValueError('settings initialisation cache/contract changed')
        if not isinstance(intent.get('completed'),dict) or not set(intent['completed'])<=set(SETTINGS) or any(v!=r['settings'][k] for k,v in intent['completed'].items()):raise ValueError('invalid completed settings intent')
        pending=intent.get('pending')
        if pending is not None and (not isinstance(pending,dict) or set(pending)!={'key','before'} or pending['key'] not in SETTINGS or pending['key'] in intent['completed'] or not isinstance(pending['before'],str)):raise ValueError('invalid pending setting intent')
        if m['contract']['runtime']:private_dir(Path(m['contract']['runtime']))
    def persist():
        atomic(intent_path,encode(intent),expected=read(intent_path))
    ui_path=cache/'config.json';ui=read(ui_path)
    if ui is None:
        if any(cache.iterdir()):raise ValueError('unexpected files before UI initialisation; retain intent')
        atomic(ui_path,encode({'ui_enabled':False}),expected=None)
    elif ui!=encode({'ui_enabled':False}):raise ValueError('owned initialisation UI configuration changed; retain intent')
    # Every setting is read before a change; unknown or conflicting values are not replayed.
    for key,value in SETTINGS.items():
        if daemon_status(m,r)[0]!='stopped':raise ValueError('unexpected daemon during configuration; no takeover')
        current=read_setting(m,key);want=r['settings'][key]
        if daemon_status(m,r)[0]!='stopped':raise ValueError('settings read unexpectedly started daemon')
        if key in intent['completed']:
            if current!=want:raise ValueError('completed setting changed; retain intent: '+key)
            continue
        pending=intent['pending']
        if pending is not None:
            if pending['key']!=key or current not in (pending['before'],want):raise ValueError('uncertain setting conflict; retain intent: '+key)
        else:
            intent['pending']={'key':key,'before':current};persist()
        if current!=want:
            code,_=native(m,['config','set',key,value])
            if code!=0:raise ValueError('native config set failed; retain intent: '+key)
            if daemon_status(m,r)[0]!='stopped':raise ValueError('settings change unexpectedly started daemon')
            if read_setting(m,key)!=want:raise ValueError('native config readback mismatch; retain intent: '+key)
        intent['completed'][key]=want;intent['pending']=None;persist()
    verify_settings(m,r)
    if daemon_status(m,r)[0]!='stopped':raise ValueError('unexpected daemon after configuration')
    atomic(intent_path,None,expected=read(intent_path))
    return {'settings':'verified','changed':True,'cache_retained_on_remove':True}


def boot_id():
    value=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    return str(uuid.UUID(value))

def start(m,state,r):
    if m['mode']!='managed':raise ValueError('external daemon is not owned')
    verify_owned(m)
    if read(state/'settings-intent.json') is not None:raise ValueError('pending settings initialisation; complete or abandon before startup')
    if daemon_status(m,r)[0]!='stopped':raise ValueError('existing or unknown daemon: drain and reconcile externally')
    lease_path=state/'lease.json'
    if read(lease_path) is not None:
        old=load(lease_path)
        if not old.get('boot_id') or old['boot_id']==boot_id():raise ValueError('existing lifecycle lease; coordinated recovery required')
        atomic(lease_path,None,expected=read(lease_path))
    verify_settings(m,r)
    if daemon_status(m,r)[0]!='stopped':raise ValueError('settings probe unexpectedly started daemon')
    boot=boot_id();pending=encode({'state':'starting','boot_id':boot})
    atomic(lease_path,pending,expected=None)
    code,_=native(m,['daemon','start'],60)
    status,identity=daemon_status(m,r)
    if code!=0 or status!='persistent' or boot_id()!=boot:raise ValueError('startup uncertain; retain intent, no automatic stop or takeover')
    atomic(lease_path,encode({'identity':identity,'boot_id':boot}),expected=pending)
    return {'daemon':'persistent','identity_recorded':True}


def stop(m,state,r):
    if m['mode']!='managed':raise ValueError('external daemon is not owned')
    if index_intents(state):raise ValueError('unresolved index submissions; verify terminal state before shutdown')
    lease=load(state/'lease.json'); status,identity=daemon_status(m,r)
    if status!='persistent' or identity!=lease.get('identity') or lease.get('boot_id')!=boot_id():raise ValueError('daemon ownership uncertain; no stop')
    code,_=native(m,['daemon','stop'],45)
    if code!=0 or daemon_status(m,r)[0]!='stopped':raise ValueError('stop uncertain; retain lease')
    atomic(state/'lease.json',None,expected=encode(lease))
    return {'daemon':'stopped'}


def readiness(m,state,r):
    status,ident=daemon_status(m,r)
    if status!='persistent':raise ValueError('persistent daemon not verified')
    if m['mode']=='managed':
        lease=load(state/'lease.json')
        if lease.get('identity')!=ident or lease.get('boot_id')!=boot_id():raise ValueError('daemon identity mismatch')
    return ident


def git_observation(root):
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    code,head=run_bounded(['git','--no-optional-locks','-C',root,'rev-parse','HEAD'],env,root)
    if code or not re.fullmatch(r'[a-f0-9]{40}|[a-f0-9]{64}',head):head=None
    code,status=run_bounded(['git','--no-optional-locks','-C',root,'status','--porcelain','--untracked-files=normal'],env,root)
    return {'head':head,'dirty':bool(status) if code==0 else None,'status_sha256':hashlib.sha256(status.encode()).hexdigest() if code==0 else None}

def disk_guard(cache):
    disk=shutil.disk_usage(cache)
    if disk.free<5*1024**3 or disk.free/disk.total<.1:raise ValueError('insufficient free disk; no indexing')


def field(obj,path):
    for part in path.split('.'):
        if not isinstance(obj,dict) or part not in obj:raise ValueError('missing native result field')
        obj=obj[part]
    return obj


def project_id(result,root,mapping):
    rows=result.get('projects')
    if not isinstance(rows,list):raise ValueError('unknown project inventory shape')
    matches=[]
    for row in rows:
        if field(row,mapping['project_path'])==root:matches.append(field(row,mapping['project_id']))
    if len(matches)>1 or any(not isinstance(x,str) or not x for x in matches):raise ValueError('ambiguous project identity')
    if matches and sum(field(row,mapping['project_id'])==matches[0] for row in rows)!=1:raise ValueError('duplicate native ID')
    return matches[0] if matches else None


def schema_gate(session,r):
    actual=session.tools()
    for name,schema in r['schemas'].items():
        if name not in actual or encode(actual[name])!=encode(schema):raise ValueError('native tool schema drift: '+name)


def index_intents(state):
    p=state/'index-intents.json';raw=read(p)
    if raw is None:return {}
    obj=strict_json(raw)
    if not isinstance(obj,dict) or any(not isinstance(v,dict) or v.get('entry')!=k for k,v in obj.items()):raise ValueError('invalid index intent ledger')
    return obj


def put_intent(state,entry,record):
    p=state/'index-intents.json';old=read(p);items=index_intents(state)
    if record is None:items.pop(entry,None)
    else:
        if entry in items:raise ValueError('unresolved index submission; inspect native terminal state')
        items[entry]=record
    atomic(p,encode(items) if items else None,expected=old)


def save_observed(state,identity,results):
    p=state/'observed.json'
    observed={'daemon_identity':identity,'boot_id':boot_id(),'checked_at':datetime.now(timezone.utc).isoformat(),'projects':results}
    atomic(p,encode(observed),expected=read(p))
    return observed


def reconcile(m,state,r,force=False,roots=None,collections=None):
    if m['mode']!='managed':raise ValueError('external registration requires separate operator approval; no mutation')
    items=selected_inventory(m,roots,collections)
    identity=readiness(m,state,r); c=m['contract']; results=[]; mp=r['mapping']
    prior=load(state/'observed.json') if read(state/'observed.json') is not None else {}
    selected_ids={e['id'] for e in items}; approved_ids={e['id'] for e in m['inventory']}
    preserved=[e for e in prior.get('projects',[]) if e['entry'] in approved_ids-selected_ids] if prior.get('daemon_identity')==identity and prior.get('boot_id')==boot_id() else []
    # Invalidate only selected roots; unrelated observations retain their own age and are advisory.
    save_observed(state,identity,preserved)
    for item in items:
        root=item['identity']['path']; result={'entry':item['id'],'state':'unknown','watch':'unknown'}
        try:
            if item['id'] in index_intents(state):raise ValueError('unresolved index submission; no automatic retry')
            if root_identity(root,Path(c['home']))!=item['identity']:raise ValueError('checkout identity changed; reapproval required')
            if readiness(m,state,r)!=identity:raise ValueError('daemon generation changed')
            before=git_observation(root)
            env=command_env(c,root)
            with Session([c['binary']],root,env,protocol=r['protocol'],total_timeout=900) as session:
                schema_gate(session,r)
                pid=project_id(session.call('list_projects',{}),root,mp)
                if pid is None or force:
                    disk_guard(c['cache'])
                    # Synchronous-only approved schema; no retry after uncertain response.
                    put_intent(state,item['id'],{'entry':item['id'],'checkout':root,'daemon_identity':identity,'boot_id':boot_id(),'submitted_at':datetime.now(timezone.utc).isoformat()})
                    indexed=session.call('index_repository',dict(r['index_args'],repo_path=root),timeout=900)
                    if indexed.get('status') not in mp['indexed_status']:raise ValueError('index did not reach approved terminal success; intent retained')
                    put_intent(state,item['id'],None)
                    pid=project_id(session.call('list_projects',{}),root,mp)
                    if pid is None:raise ValueError('native identity not published')
                status=session.call('index_status',{'project':pid})
                if encode(field(status,mp['watch_field']))!=encode(mp['watch_value']):raise ValueError('watch not established')
            if readiness(m,state,r)!=identity:raise ValueError('daemon generation changed after disconnect')
            # A second rooted session may itself register a watch, so this cannot prove persistence.
            # Use separately validated passive native CLI status query for the watch if recorded.
            code,out=native(m,['cli','index_status','--project',pid,'--format','json'],30)
            if code!=0 or encode(field(strict_json(out),mp['watch_field']))!=encode(mp['watch_value']):raise ValueError('post-disconnect watch not verified')
            after=git_observation(root)
            if root_identity(root,Path(c['home']))!=item['identity']:raise ValueError('checkout replaced during reconciliation')
            result.update({'state':'usable-unverified' if before==after else 'stale','watch':'observed','project':pid,'git':after})
        except (ValueError,OSError,TimeoutError,EOFError,KeyError,TypeError,AttributeError,RecursionError) as exc:
            result.update({'state':'failed','error':type(exc).__name__,'pending_index':item['id'] in index_intents(state)})
        result['checked_at']=datetime.now(timezone.utc).isoformat()
        results.append(result)
        save_observed(state,identity,preserved+results)
    if readiness(m,state,r)!=identity:raise ValueError('daemon generation changed during reconciliation')
    observed=save_observed(state,identity,preserved+results)
    return dict(observed,projects=results)


def route(m,state,r,root):
    ident=root_identity(root,Path(m['contract']['home']))
    matches=[x for x in m['inventory'] if x['identity']==ident]
    if len(matches)!=1:raise ValueError('unapproved checkout binding')
    if matches[0]['id'] in index_intents(state):raise ValueError('unresolved index submission; use source fallback')
    generation=readiness(m,state,r)
    observed=load(state/'observed.json')
    if observed.get('daemon_identity')!=generation or observed.get('boot_id')!=boot_id():raise ValueError('stale observed routing state; reconcile/probe')
    projects=[x for x in observed['projects'] if x['entry']==matches[0]['id'] and x.get('state')=='usable-unverified']
    if len(projects)!=1 or not isinstance(projects[0].get('project'),str) or not projects[0]['project']:raise ValueError('project not ready; use source fallback')
    current=git_observation(root)
    if root_identity(root,Path(m['contract']['home']))!=ident:raise ValueError('checkout replaced during routing')
    freshness='stale' if projects[0].get('git')!=current or current['head'] is None or current['dirty'] is None else 'usable-unverified'
    return {'checkout':root,'native_project':projects[0]['project'],'freshness':freshness,'git':current}


def codex_config(m,state):
    entry=client_entry(m,state)
    return '[mcp_servers.codebase-memory-mcp]\ncommand = '+json_literal(entry['command'])+'\nargs = '+json_literal(entry['args'])+'\n\n[mcp_servers.codebase-memory-mcp.env]\n'+''.join(k+' = '+json_literal(v)+'\n' for k,v in entry['env'].items())

def json_literal(value):
    import json
    return json.dumps(value,ensure_ascii=False)

def client_entry(m,state):
    c=m['contract']; return {'type':'stdio','command':sys.executable,'args':['-B',str(state/'cbm.py'),'launch'],'env':c['environment']}

def launch(m,state,r):
    cwd=Path.cwd(); root=checked(Path(os.environ.get('TOKENMISER_CBM_TASK_ROOT',str(cwd))))
    if cwd!=root: raise ValueError('client cwd must equal explicitly bound checkout')
    matched=[e for e in m['inventory'] if e['identity']['path']==str(root)]
    if len(matched)!=1 or root_identity(root,Path(m['contract']['home']))!=matched[0]['identity']:
        raise ValueError('no approved current checkout binding')
    if route(m,state,r,str(root))['freshness']=='stale':raise ValueError('checkout changed since observation; reconcile or use native source')
    c=m['contract']; env=command_env(c,root)
    verify_binary(c)
    os.execve(c['binary'],[c['binary'],*r.get('frontend_args',[])],env)



def publish(m,state,r,path,kind,name):
    readiness(m,state,r)
    if not isinstance(r.get('harnesses',{}).get(kind),dict) or r['harnesses'][kind].get('config')!=str(path) or r['harnesses'][kind].get('registration')!=name or not r['harnesses'][kind].get('evidence'):
        raise ValueError('reviewed client version/scope and permission evidence required')
    if not valid_registration(name):raise ValueError('invalid registration name')
    p=checked(Path(path)); home=Path(m['contract']['home'])
    if home not in p.parents:raise ValueError('client config must be under HOME')
    c=m['contract']
    if any(overlaps(p,x) for x in (state,c['binary'],c['cache'],c['runtime'],home/'.config/systemd/user') if x):raise ValueError('client config overlaps managed resources')
    mapkey='servers' if kind=='vscode' else 'mcpServers'
    entry=client_entry(m,state); before=read(p); obj={} if before is None else strict_json(before)
    if not isinstance(obj,dict) or not isinstance(obj.setdefault(mapkey,{}),dict):raise ValueError('invalid client JSON')
    owned=m['clients'].get(str(p))
    if owned and (owned['name']!=name or owned['map']!=mapkey or obj[mapkey].get(name)!=owned['entry']):raise ValueError('existing client ownership conflict')
    if name in obj[mapkey]:
        if obj[mapkey][name]!=entry:raise ValueError('same-name conflict; no overwrite')
        if not owned:
            # Track the consumer without claiming its entry; removing our launcher would otherwise break it.
            m['clients'][str(p)]={'map':mapkey,'name':name,'entry':entry,'created':False,'owned':False}
            transaction(state/'journal.json',[(state/'manifest.json',read(state/'manifest.json'),encode(m),0o600)])
        return {'reused':True,'owned':bool(owned and owned.get('owned',True))}
    if any(isinstance(e,dict) and (e.get('command')==m['contract']['binary'] or (e.get('command')==entry['command'] and e.get('args')==entry['args'])) for e in obj[mapkey].values()):raise ValueError('possible duplicate CBM registration')
    if str(p) in m['clients']:raise ValueError('existing ownership conflict')
    obj[mapkey][name]=entry
    oldmode=stat.S_IMODE(p.stat().st_mode) if before is not None else 0o600
    m['clients'][str(p)]={'map':mapkey,'name':name,'entry':entry,'created':before is None,'owned':True}
    transaction(state/'journal.json',[(p,before,encode(obj),oldmode),(state/'manifest.json',read(state/'manifest.json'),encode(m),0o600)])
    return {'published':True,'registration':name,'verified_query_tools':r['query_tools']}


def agent_config(m,state,r):
    """Return argv fragments only; never change project installer or global permissions."""
    h=r.get('harnesses',{}).get('claude')
    if not h:raise ValueError('no reviewed Claude registration')
    p=checked(Path(h['config'])); name=h['registration']; obj=load(p)
    if obj.get('mcpServers',{}).get(name)!=client_entry(m,state):raise ValueError('reviewed Claude entry not present; publish or configure first')
    readiness(m,state,r)
    return {'registration':name,'installer_args':['--inherit-mcp'],
            'optional_explicit_args':['--mcp-server',name,'--mcp-tools',*r['query_tools']],
            'permissions':{'allow':['mcp__'+name+'__'+tool for tool in r['query_tools']]},
            'status':'host inheritance default; reviewed CBM query fragment is optional, not a permission grant; verify actual tools in every agent'}


def remove(m,state):
    verify_owned(m)
    if read(state/'lease.json') is not None:raise ValueError('stop owned daemon after draining clients before removal')
    if index_intents(state):raise ValueError('unresolved index submissions; inspect native terminal state before removal')
    if read(state/'settings-intent.json') is not None:raise ValueError('pending settings initialisation; explicitly abandon or complete before removal')
    if m['mode']=='managed':
        # Never unlink unit files while enabled/active; require real user bus.
        for unit in (TIMER,RECONCILE,SERVICE,HEALTH):
            for verb,allowed in (('is-active',{'inactive','failed','unknown'}),('is-enabled',{'disabled','static','not-found'})):
                _,out=run_bounded(['systemctl','--user',verb,unit],dict(os.environ),m['contract']['home'])
                if out not in allowed:raise ValueError('disable/stop managed units and verify user bus before remove')
    changes=[]
    for name,record in m['clients'].items():
        p=checked(Path(name)); before=read(p)
        if record.get('owned',True) is False:
            if before is not None:
                obj=strict_json(before);servers=obj.get(record['map'],{})
                # Do not break a reused consumer. Operator must detach it independently.
                if any(isinstance(e,dict) and e.get('command')==record['entry']['command'] and e.get('args')==record['entry']['args'] for e in servers.values()):raise ValueError('detach reused client from TokenMiser launcher before removal')
            continue
        if before is None:raise ValueError('client file missing; ownership conflict')
        obj=strict_json(before); servers=obj.get(record['map'],{})
        if servers.get(record['name'])!=record['entry']:raise ValueError('client entry drift; preserve user edits')
        del servers[record['name']]
        after=None if record['created'] and obj=={record['map']:{}} else encode(obj)
        changes.append((p,before,after,stat.S_IMODE(p.stat().st_mode)))
    for name in m['owned']:
        p=Path(name);changes.append((p,read(p),None,0o600))
    if m['compatibility']:
        p=state/'compatibility.json'; data=read(p)
        if data is None or hashlib.sha256(data).hexdigest()!=m['compatibility']:raise ValueError('compatibility drift')
        changes.append((p,data,None,0o600))
    for name in ('observed.json','index-intents.json'):
        p=state/name;data=read(p)
        if data is not None:changes.append((p,data,None,0o600))
    changes.append((state/'manifest.json',read(state/'manifest.json'),None,0o600))
    transaction(state/'journal.json',changes)
    return {'removed':True,'binary_and_graphs_retained':True,'lingering_unchanged':True}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='action',required=True)
    for action in ('plan','apply'):
        q=sub.add_parser(action);q.add_argument('--mode',choices=('disabled','external','managed'),required=True)
        q.add_argument('--binary');q.add_argument('--source-binary');q.add_argument('--cache');q.add_argument('--runtime')
        q.add_argument('--release',help='Optional operator-supplied version label; not a pin');q.add_argument('--provenance',help='Optional operator trust/source note')
        q.add_argument('--root',action='append',default=[]);q.add_argument('--collection',action='append',default=[],metavar='NAME=PATH');q.add_argument('--discover-repos',action='append',default=[]);q.add_argument('--workers',type=int,default=4);q.add_argument('--health-interval',type=int,default=60)
    q=sub.add_parser('approve');q.add_argument('record',type=Path)
    q=sub.add_parser('register');q.add_argument('root',nargs='+');q.add_argument('--dry-run',action='store_true')
    q=sub.add_parser('discover');q.add_argument('root',nargs='*');q.add_argument('--collection',action='append',default=[])
    q=sub.add_parser('collection-add');q.add_argument('name');q.add_argument('root')
    q=sub.add_parser('collection-remove');q.add_argument('name')
    sub.add_parser('collections')
    q=sub.add_parser('unregister');q.add_argument('root')
    q=sub.add_parser('reconcile');q.add_argument('--refresh',action='store_true');q.add_argument('--root',action='append');q.add_argument('--collection',action='append')
    q=sub.add_parser('probe');q.add_argument('root')
    q=sub.add_parser('route');q.add_argument('root')
    q=sub.add_parser('configure');q.add_argument('--resume-owned-settings',action='store_true')
    q=sub.add_parser('abandon-settings-intent');q.add_argument('--confirm-retain-cache',action='store_true',required=True)
    q=sub.add_parser('clear-index-intent');q.add_argument('root');q.add_argument('--confirm-no-running-job',action='store_true',required=True)
    q=sub.add_parser('extract');q.add_argument('--archive',required=True);q.add_argument('--output',required=True)
    q=sub.add_parser('publish');q.add_argument('--kind',choices=('claude','vscode'),required=True);q.add_argument('--config',required=True);q.add_argument('--name',default='codebase-memory-mcp')
    for action in ('doctor','health','service-start','service-stop','projects','settings','client-config','remove','recover','launch','settings-check','clear-lease','agent-config'):
        sub.add_parser(action)
    args=p.parse_args(argv)
    try:
        home,state=home_paths()
        if args.action=='extract':
            target=checked(Path(args.output))
            if home not in target.parents:raise ValueError('extraction target must be below HOME')
            result=extract_binary(args.archive,target)
        elif args.action=='discover' and args.root and not args.collection:
            result=discover_repos(args.root,home)
        elif args.action in ('plan','apply'):
            plan=config(args,home)
            if args.action=='plan' or plan['mode']=='disabled': result={'plan':plan,'runtime_checks':'not run','state_exists':state.exists(),'inspection':inspect_plan(state,plan)}
            else:
                with lock(state):
                    inspection=inspect_plan(state,plan)
                    if inspection.get('unowned_collisions'):raise ValueError('unowned integration collision; review plan')
                    result=stage(state,plan)
        elif args.action in ('doctor','health'):
            if not (state/'manifest.json').exists(): result={'installation':'absent','daemon':'unknown','healthy':False}
            else:
                if read(state/'journal.json') is not None:raise ValueError('pending transaction; recover first')
                m=manifest(state);verify_owned(m); result={'installation':'valid','mode':m['mode'],'daemon':'unknown','healthy':False,'runtime_validation':'not established'}
                verify_binary(m['contract'])
                result['compatibility_record']='approved-attestation' if m['compatibility'] else 'absent'
                result['pending_settings']=read(state/'settings-intent.json') is not None
                result['pending_index_count']=len(index_intents(state))
                result['lifecycle_lease']='absent' if read(state/'lease.json') is None else ('starting' if load(state/'lease.json').get('state')=='starting' else 'recorded')
                if args.action=='doctor':
                    cache=Path(m['contract']['cache'])
                    if cache.is_dir():
                        disk=shutil.disk_usage(cache);result['disk']={'free_bytes':disk.free,'total_bytes':disk.total}
                    result['desired_projects']=len(m['inventory'])
                    result['observed_state']='recorded-not-currently-verified' if (state/'observed.json').exists() else 'absent'
                    result['unit_state']='not-applicable' if m['mode']=='external' else 'unknown'
                    if m['mode']=='managed':
                        try:
                            _,unit=run_bounded(['systemctl','--user','is-active',SERVICE],dict(os.environ),m['contract']['home'],3)
                            if unit in ('active','inactive','failed','activating','deactivating'):result['unit_state']=unit
                        except (OSError,ValueError,TimeoutError,subprocess.SubprocessError):pass
                if m['compatibility']:
                    r=compatibility(m,state); status,_=daemon_status(m,r);result['daemon']=status
                    # Do not equate passive reachability with full native acceptance.
                    if status=='persistent':readiness(m,state,r);result['persistent_identity']='observed'
            print(encode(result).decode(),end='');return 0 if args.action=='doctor' else (0 if result.get('persistent_identity')=='observed' else 1)
        elif args.action=='launch':
            # Serialise with inventory/ownership mutations through exec; lock fd is non-inheritable.
            if not state.is_dir():raise ValueError('no host integration')
            with lock(state):
                if read(state/'journal.json') is not None:raise ValueError('pending transaction')
                m=manifest(state);verify_owned(m);launch(m,state,compatibility(m,state));raise RuntimeError('exec unexpectedly returned')
        else:
            if not state.is_dir():raise ValueError('no host integration; run plan/apply first')
            with lock(state):
                if args.action=='recover':recover(state/'journal.json');result={'recovery':'complete or no pending file transaction'}
                else:
                    if read(state/'journal.json') is not None:raise ValueError('pending transaction; recover first')
                    m=manifest(state);verify_owned(m)
                    if args.action=='approve':result=approve(m,state,checked(args.record.absolute()))
                    elif args.action=='remove':result=remove(m,state)
                    elif args.action=='collections':result={'collections':m.get('collections',[])}
                    elif args.action=='discover':
                        names=args.collection or ([] if args.root else [e['name'] for e in m.get('collections',[])])
                        result=discover_repos(args.root+collection_roots(m,names),home)
                    elif args.action in ('collection-add','collection-remove'):
                        if m['mode']!='managed':raise ValueError('external inventory is read-only')
                        entries=m.get('collections',[]); matches=[e for e in entries if e['name']==args.name]
                        if args.action=='collection-add':
                            item=collection_record(args.name,args.root,home)
                            if matches and matches!=[item]:raise ValueError('collection name conflict')
                            if not matches:
                                if len(entries)>=MAX_PROJECTS:raise ValueError('collection limit exceeded')
                                entries=entries+[item]
                        else:
                            if len(matches)!=1:raise ValueError('unknown collection')
                            entries=[e for e in entries if e['name']!=args.name]
                        m['collections']=entries;write_manifest(state,m);result={'collections':entries,'note':'approved projects and graphs unchanged'}
                    elif args.action=='projects':result={'desired':m['inventory'],'observed':load(state/'observed.json') if (state/'observed.json').exists() else None,'pending_index':index_intents(state)}
                    elif args.action=='clear-index-intent':
                        if m['mode']!='managed':raise ValueError('external inventory is read-only')
                        matches=[e for e in m['inventory'] if e['identity']['path']==args.root and e['id'] in index_intents(state)]
                        if len(matches)!=1:raise ValueError('no exact pending approved root')
                        put_intent(state,matches[0]['id'],None);result={'cleared':True,'note':'operator attestation only; reconcile before use'}
                    elif args.action=='settings':result={'environment':m['contract']['environment'],'settings':SETTINGS,'ui':{'ui_enabled':False},'applied':False}
                    elif args.action=='client-config':result={'claude':{'mcpServers':{'codebase-memory-mcp':client_entry(m,state)}},'vscode':{'servers':{'codebase-memory-mcp':client_entry(m,state)}},'codex_toml':codex_config(m,state),'custom':client_entry(m,state),'status':'template only; verify effective client permissions'}
                    elif args.action=='unregister':
                        if m['mode']!='managed':raise ValueError('external inventory is read-only')
                        old_inventory=m['inventory']
                        if any(e['identity']['path']==args.root and e['id'] in index_intents(state) for e in old_inventory):raise ValueError('resolve index intent before revoking root')
                        m['inventory']=[e for e in old_inventory if e['identity']['path']!=args.root]
                        if len(old_inventory)==len(m['inventory']):raise ValueError('no exact approved root')
                        old=read(state/'manifest.json');transaction(state/'journal.json',[(state/'manifest.json',old,encode(m),0o600)]);result={'revoked':True,'native_watch':'may persist until coordinated restart','graphs_retained':True}
                    elif args.action=='register':
                        inventory,added=register_roots(m,args.root,home)
                        if not args.dry_run and added:
                            m['inventory']=inventory;write_manifest(state,m)
                        result={'registered':'preview only' if args.dry_run else 'desired only; run reconcile','added':added,'already_approved':sorted(set(args.root)-set(added)),'dry_run':args.dry_run}
                    else:
                        r=compatibility(m,state)
                        if args.action=='configure':result=configure(m,state,r,args.resume_owned_settings)
                        elif args.action=='settings-check':result=settings_check(m,state,r)
                        elif args.action=='abandon-settings-intent':
                            if m['mode']!='managed' or daemon_status(m,r)[0]!='stopped':raise ValueError('abandon only verified stopped managed initialisation')
                            p=state/'settings-intent.json';old=read(p)
                            if old is None:raise ValueError('no settings intent')
                            atomic(p,None,expected=old);result={'abandoned':True,'cache_retained':True,'note':'not a rollback; manually reconcile retained settings'}
                        elif args.action=='clear-lease':
                            if m['mode']!='managed' or daemon_status(m,r)[0]!='stopped':raise ValueError('clear lease only for verified stopped managed daemon')
                            lease=state/'lease.json';atomic(lease,None,expected=read(lease));result={'lease':'cleared'}
                        elif args.action=='service-start':result=start(m,state,r)
                        elif args.action=='service-stop':result=stop(m,state,r)
                        elif args.action=='route':result=route(m,state,r,args.root)
                        elif args.action=='agent-config':result=agent_config(m,state,r)
                        elif args.action=='probe':
                            generation=readiness(m,state,r);c=m['contract'];ident=root_identity(args.root,home)
                            matches=[e for e in m['inventory'] if e['identity']==ident]
                            if len(matches)!=1:raise ValueError('unapproved probe root')
                            entry=matches[0]['id'];before=git_observation(args.root)
                            if entry in index_intents(state):raise ValueError('unresolved index submission')
                            prior=load(state/'observed.json') if read(state/'observed.json') is not None else {}
                            projects=prior.get('projects',[]) if prior.get('daemon_identity')==generation and prior.get('boot_id')==boot_id() else []
                            projects=[e for e in projects if e['entry']!=entry]
                            # Invalidate the old binding before an active external probe.
                            if m['mode']=='external':save_observed(state,generation,projects)
                            with Session([c['binary']],args.root,command_env(c,args.root),protocol=r['protocol']) as session:
                                schema_gate(session,r);result={'handshake':'pass','tool_schemas':'matched','query_tools':r['query_tools']}
                                if m['mode']=='external':
                                    pid=project_id(session.call('list_projects',{}),args.root,r['mapping'])
                                    if pid is None:raise ValueError('external graph missing; operator registration required')
                                    session.call('index_status',{'project':pid})
                            if r.get('frontend_args'):
                                if readiness(m,state,r)!=generation:raise ValueError('daemon changed before profile probe')
                                with Session([c['binary'],*r['frontend_args']],args.root,command_env(c,args.root),protocol=r['protocol']) as session:
                                    if encode(session.tools())!=encode(r['frontend_schemas']):raise ValueError('native frontend profile schema drift')
                                result['frontend_profile']='schema matched; effect enforcement requires native evidence'
                            if readiness(m,state,r)!=generation or root_identity(args.root,home)!=ident:raise ValueError('daemon or root changed during probe')
                            after=git_observation(args.root)
                            if m['mode']=='external':
                                projects.append({'entry':entry,'state':'usable-unverified' if before==after else 'stale','watch':'unknown','project':pid,'git':after,'checked_at':datetime.now(timezone.utc).isoformat()})
                                save_observed(state,generation,projects)
                                if before!=after:raise ValueError('checkout observation changed during probe')
                        elif args.action=='reconcile':result=reconcile(m,state,r,args.refresh,args.root,args.collection)
                        elif args.action=='publish':result=publish(m,state,r,args.config,args.kind,args.name)
        print(encode(result).decode(),end='');return 1 if args.action=='reconcile' and any(e['state']!='usable-unverified' for e in result['projects']) else 0
    except (ValueError,OSError,TimeoutError,EOFError,KeyError,TypeError,AttributeError,RuntimeError,RecursionError,re.error,tarfile.TarError,subprocess.SubprocessError) as exc:
        print('CBM operation refused or incomplete: '+str(exc),file=sys.stderr);return 1


def dispatch(argv=None):
    """Public CLI defaults to trusted. Staged legacy copies remain self-contained."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if not Path(__file__).with_name('cbm_trusted.py').is_file():
        return main(argv)
    explicit = bool(argv and argv[0] == '--hardened')
    if explicit:
        argv = argv[1:]
    argv = ['--mode=managed' if v == '--mode=hardened' else v for v in argv]
    if '--mode' in argv and argv.index('--mode') + 1 < len(argv):
        i = argv.index('--mode') + 1
        if argv[i] == 'hardened': argv[i] = 'managed'
    managed = '--mode=managed' in argv or ('--mode' in argv and argv.index('--mode') + 1 < len(argv) and argv[argv.index('--mode') + 1] == 'managed')
    if explicit or managed:
        # Cooperative CLI check, not a security boundary against direct native calls.
        if argv and argv[0] in ('apply', 'service-start', 'configure', 'reconcile', 'launch', 'publish') and not ('--mode=disabled' in argv or ('--mode' in argv and argv.index('--mode') + 1 < len(argv) and argv[argv.index('--mode') + 1] == 'disabled')):
            from cbm_trusted import home_paths as trusted_paths
            try:
                home, trusted = trusted_paths()
                if any(os.path.lexists(trusted / n) for n in ('manifest.json', 'journal.json')) or os.path.lexists(home / '.config/systemd/user/tokenmiser-cbm-trusted.service'):
                    raise ValueError('trusted CBM integration present; detach its owned integration first')
            except (ValueError, OSError) as exc:
                print('CBM operation refused or incomplete: '+str(exc), file=sys.stderr)
                return 1
        return main(argv)
    if argv and argv[0]=='resolve-project':
        from cbm_binding import main as binding_main
        return binding_main(argv)
    if argv and argv[0] in ('native-plan','native-apply'):
        from cbm_native_plan import main as native_main
        return native_main(argv)
    if argv and argv[0] in ('reconcile','reconcile-rollback'):
        from cbm_reconcile import main as scope_main
        return scope_main(argv)
    from cbm_trusted import main as trusted_main
    return trusted_main(argv)


if __name__=='__main__':raise SystemExit(dispatch())
