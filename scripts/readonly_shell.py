#!/usr/bin/env python3
"""Bounded retrieval operations in a fresh Linux namespace. No arbitrary shell."""
import argparse
import json
import os
from pathlib import Path
import re
import resource
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
# Isolated Python still writes local import caches unless explicitly disabled.
sys.dont_write_bytecode=True
sys.path.insert(0, str(HERE))
from search_mcp import MAX_RESPONSE, Search, compact, identity, relative, strict_json, valid_text

OPS = ('files', 'search', 'read', 'stat', 'git-status', 'git-diff', 'git-log', 'git-show')
ENV = {'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent', 'LANG': 'C.UTF-8', 'GIT_CONFIG_NOSYSTEM': '1',
       'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_OPTIONAL_LOCKS': '0', 'GIT_NO_LAZY_FETCH': '1',
       'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': '', 'GIT_PAGER': 'cat', 'GIT_LITERAL_PATHSPECS': '1'}


class Parser(argparse.ArgumentParser):
    def error(self,message):raise ValueError('invalid wrapper arguments')
    def exit(self,status=0,message=None):raise ValueError('invalid wrapper invocation')

def parse(argv):
    p = Parser(allow_abbrev=False)
    p.add_argument('--root', choices=('source',), required=True)
    sub = p.add_subparsers(dest='op', required=True)
    for op in OPS:
        s = sub.add_parser(op, allow_abbrev=False)
        s.add_argument('--path', default='' if op not in ('read', 'stat') else None, required=op in ('read', 'stat'))
        if op in ('files', 'search'):
            s.add_argument('--glob', default='*')
        if op in ('files', 'search', 'read', 'stat'):
            s.add_argument('--include-hidden', action='store_true')
        if op == 'search':
            s.add_argument('--literal', required=True)
            s.add_argument('--insensitive', action='store_true')
        if op == 'read':
            s.add_argument('--start', type=int, default=1)
            s.add_argument('--end', type=int, default=200)
        if op.startswith('git-'):s.add_argument('--repo',default='')
        if op == 'git-diff': s.add_argument('--staged', action='store_true')
        if op == 'git-show': s.add_argument('--object', default='HEAD')
        if op == 'git-log': s.add_argument('--count', type=int, default=20)
    # No duplicate options (argparse would otherwise silently use the last).
    opts = [x.split('=', 1)[0] for x in argv if x.startswith('--')]
    if len(opts) != len(set(opts)): raise ValueError('duplicate option')
    a = vars(p.parse_args(argv))
    relative(a['path'])
    if a['op'].startswith('git-'):relative(a['repo'])
    if a['op'] in ('files','search'):
        glob=valid_text(a['glob'],256)
        if glob.startswith('/') or '\\' in glob or any(part in ('.','..') for part in glob.split('/')):raise ValueError('invalid glob')
    if a['op']=='search':valid_text(a['literal'],1024)
    if a['op'] in ('read','stat') and not a['path']: raise ValueError('file required')
    if a['op'] == 'read' and not 1 <= a['start'] <= a['end'] <= a['start']+199: raise ValueError('range limit')
    if a['op'] == 'git-log' and not 1 <= a['count'] <= 100: raise ValueError('log limit')
    if a['op'] == 'git-show' and not re.fullmatch(r'HEAD|[0-9a-f]{40}|[0-9a-f]{64}', a['object']): raise ValueError('object ID required')
    if any(not isinstance(x,str) or any(ord(c)<32 or ord(c)==127 or 0xd800<=ord(c)<=0xdfff for c in x) or len(x)>4096 for x in argv): raise ValueError('invalid argument')
    return a


def capture(argv, cwd, timeout=8, cap=MAX_RESPONSE):
    """Bound both output streams; kill the whole owned process group on limit."""
    p = subprocess.Popen(argv, cwd=cwd, env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, start_new_session=True, close_fds=True)
    sel=selectors.DefaultSelector(); data={p.stdout:bytearray(),p.stderr:bytearray()}; deadline=time.monotonic()+timeout
    try:
        for f in data: sel.register(f, selectors.EVENT_READ)
        while sel.get_map():
            remaining=deadline-time.monotonic()
            if remaining<=0: raise TimeoutError('deadline')
            for k,_ in sel.select(remaining):
                chunk=os.read(k.fileobj.fileno(), 8192)
                if not chunk: sel.unregister(k.fileobj); continue
                data[k.fileobj].extend(chunk)
                if sum(map(len,data.values()))>cap: raise ValueError('output limit')
        rc=p.wait(timeout=max(.01,deadline-time.monotonic()))
        return rc, bytes(data[p.stdout]), bytes(data[p.stderr])
    finally:
        if p.poll() is None or sel.get_map():
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            p.wait()
        sel.close()
        for f in data: f.close()


def physical_directory(path,base):
    """Require a physical directory inside the already admitted source."""
    rel=path.relative_to(base)
    current=base
    for part in rel.parts:
        current=current/part
        if not stat.S_ISDIR(current.lstat().st_mode):raise ValueError('unsafe Git metadata directory')
    return current


def metadata_text(path):
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>4096:raise ValueError('unsafe Git pointer')
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        if identity(os.fstat(f.fileno()))!=identity(st):raise ValueError('Git pointer changed')
        raw=f.read(4097)
        if identity(os.fstat(f.fileno()))!=identity(st) or identity(path.lstat())!=identity(st):raise ValueError('Git pointer changed')
    text=raw.decode('utf-8').removesuffix('\n')
    if not text or len(raw)>4096 or any(ord(c)<32 or ord(c)==127 for c in text):raise ValueError('invalid Git pointer')
    return text


def contained_pointer(value,parent,source,host_source):
    if Path(value).is_absolute():
        # The pointer was written outside the chroot. Translate only paths
        # below the exact physical source admitted by the outer launcher.
        path=source/Path(value).relative_to(host_source)
    else:path=parent/value
    path=Path(os.path.normpath(path))
    path.relative_to(source)
    return path


def git(root,a,host_source=None):
    source=root;host_source=host_source or source
    root=physical_directory(root.joinpath(*relative(a.get('repo',''))),source)
    marker=root/'.git'; st=marker.lstat(); gitdir=marker
    if stat.S_ISREG(st.st_mode):
        pointer=metadata_text(marker)
        if not pointer.startswith('gitdir: '):raise ValueError('invalid Git worktree pointer')
        gitdir=physical_directory(contained_pointer(pointer[8:],root,source,host_source),source)
        common=metadata_text(gitdir/'commondir')
        if Path(common).is_absolute():raise ValueError('absolute Git common directory unsupported')
        g=physical_directory(contained_pointer(common,gitdir,source,host_source),source)
        if gitdir.parent!=g/'worktrees' or contained_pointer(metadata_text(gitdir/'gitdir'),gitdir,source,host_source)!=marker:
            raise ValueError('unverified Git worktree backlink')
        if (gitdir/'config.worktree').exists() or (gitdir/'config.worktree').is_symlink():raise ValueError('unsupported worktree config')
    else:g=physical_directory(marker,source)
    if any((g/x).exists() or (g/x).is_symlink() for x in ('commondir','objects/info/alternates','objects/info/http-alternates','config.worktree','shallow')): raise ValueError('unsupported Git metadata')
    cfg=g/'config'; st=cfg.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>65536: raise ValueError('unsafe Git config')
    base=['/usr/bin/git','--git-dir='+str(gitdir),'--work-tree='+str(root),'--no-pager','-c','core.fsmonitor=false','-c','core.hooksPath=/nonexistent','-c','core.untrackedCache=false','-c','core.preloadindex=false','-c','diff.external=','-c','submodule.recurse=false']
    rc,raw,_=capture(['/usr/bin/git','--git-dir='+str(gitdir),'--work-tree='+str(root),'config','--file',str(cfg),'--no-includes','--null','--list'],root,cap=65536)
    if rc: raise ValueError('Git config unavailable')
    # Refuse config-driven executables, includes, alternative worktrees and unknown settings.
    for item in raw.decode('utf-8').split('\0'):
        if not item: continue
        key=item.split('\n',1)[0].lower()
        if key not in ('core.repositoryformatversion','core.filemode','core.bare','core.logallrefupdates','core.ignorecase','core.symlinks','user.name','user.email') and not re.fullmatch(r'(remote\.[a-z0-9_.-]+\.(url|fetch)|branch\.[a-z0-9_./-]+\.(remote|merge))',key): raise ValueError('unsupported Git configuration')
    op=a['op']; path=['--',a['path']] if a['path'] else ['--']
    if op=='git-status': args=['status','--porcelain=v1','--untracked-files=all','--ignore-submodules=all',*path]
    elif op=='git-diff': args=['diff','--no-ext-diff','--no-textconv','--ignore-submodules=all',*(['--cached'] if a['staged'] else []),*path]
    elif op=='git-log': args=['log','--no-show-signature','--format=%H%x09%s','-n',str(a['count']),*path]
    else: args=['show','--no-ext-diff','--no-textconv','--no-show-signature','--format=fuller',a['object'],*path]
    rc,out,err=capture(base+args,root,timeout=5,cap=MAX_RESPONSE//2)
    if rc: raise ValueError('Git operation failed')
    return {'status':'complete','coverage':'selected Git operation only','text':out.decode('utf-8'), 'exit_code':rc,'warnings':bool(err)}


def operation(a, root, host_source=None):
    if a['op'].startswith('git-'): return git(root,a,host_source)
    search=Search({'source':str(root)})
    args={'root_id':'source','include_hidden':a.get('include_hidden',False)}
    if a['op']=='stat':
        parts=relative(a['path'])
        if search.excluded(parts[-1],args['include_hidden']): raise ValueError('protected path')
        with search.directory('source',parts[:-1],args['include_hidden']) as fd:
            s=os.stat(parts[-1],dir_fd=fd,follow_symlinks=False)
            if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1: raise ValueError('unsafe file')
            return {'status':'complete','path':a['path'],'bytes':s.st_size,'mode':stat.S_IMODE(s.st_mode)}
    if a['op']=='read': args.update(path=a['path'],start_line=a['start'],end_line=a['end']); tool='read_excerpt'
    else:
        args.update(subtree=a['path'],glob=a['glob']); tool='list_files'
        if a['op']=='search': args.update(query=a['literal'],case_sensitive=not a['insensitive']); tool='search_text'
    result=search.execute(tool,args); result.pop('next_cursor',None)
    result['status']='partial' if result['partial'] else 'complete'
    return result


def mount(*args):
    subprocess.run(['/usr/bin/mount',*map(str,args)],check=True,timeout=3,env=ENV,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def bind(src,dst):
    mount('--bind',src,dst); mount('-o','remount,bind,ro,nosuid,nodev',dst)


def worker(box,source,expected,previous,argv):
    if set(previous)!=set(('user','mnt','pid','net','ipc','uts')) or os.getpid()!=1 or os.getuid()!=0 or any(os.readlink('/proc/self/ns/'+k)==v for k,v in previous.items()): raise ValueError('namespace unchanged')
    if list(identity(source.stat())[:2])!=expected: raise ValueError('root changed')
    mount('--make-rprivate','/')
    mount('--bind',box,box)
    for name in ('usr','bin','sbin','lib','lib64'):
        src=Path('/')/name; dst=box/name
        if src.is_symlink():
            if os.readlink(dst)!=os.readlink(src): raise ValueError('runtime changed')
        elif src.is_dir(): bind(src,dst)
    bind(source,box/'source')
    if list(identity((box/'source').stat())[:2])!=expected: raise ValueError('source mount changed')
    mount('-t','tmpfs','-o','size=8m,mode=0700,nosuid,nodev,noexec','tmpfs',box/'tmp')
    # Git needs /dev/null; bind just the trusted character device.
    mount('--bind','/dev/null',box/'dev/null')
    mount('-o','remount,bind,ro,nosuid,nodev',box)
    os.chroot(box); os.chdir('/source')
    for k,v in ((resource.RLIMIT_CPU,5),(resource.RLIMIT_AS,256*1024*1024),(resource.RLIMIT_FSIZE,MAX_RESPONSE),(resource.RLIMIT_NOFILE,64),(resource.RLIMIT_CORE,0)):
        _,hard=resource.getrlimit(k); bound=min(v,hard) if hard!=resource.RLIM_INFINITY else v; resource.setrlimit(k,(bound,bound))
    cmd=['/usr/bin/setpriv','--no-new-privs','--bounding-set=-all','--inh-caps=-all','--ambient-caps=-all','--','/usr/bin/python3','-I','-S','/runtime/readonly_shell.py','--inside',str(source),*argv]
    os.execve(cmd[0],cmd,ENV)


def launch(argv,source):
    parse(argv)
    source=source.resolve(strict=True)
    if source in (Path('/'),Path.home().resolve(),Path('/tmp')) or not source.is_dir(): raise ValueError('unsafe source root')
    # The operator's installed project manifest admits the physical cwd, not a model supplied path.
    manifest=source/'.claude/tokenmiser-install.json'
    if manifest.parent.is_symlink() or manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size>1024*1024: raise ValueError('run from an installed harness root')
    st=manifest.lstat()
    if st.st_uid!=os.geteuid() or st.st_mode&0o022 or st.st_nlink!=1:raise ValueError('unsafe harness manifest')
    with os.fdopen(os.open(manifest,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        if identity(os.fstat(f.fileno()))!=identity(st):raise ValueError('manifest changed')
        obj=strict_json(f.read(1024*1024+1))
    try:from install import RELEASE_ID   # noqa: I001  (one-line try) the installer is beside this file; its release identity is the only one
    except ImportError as exc:raise ValueError('installer release identity unavailable') from exc
    if not isinstance(obj,dict) or obj.get('product')!='TokenMiser' or obj.get('schema')!=4 or obj.get('release_id')!=RELEASE_ID:raise ValueError('owning harness manifest required')
    expected=list(identity(source.stat())[:2]); previous={k:os.readlink('/proc/self/ns/'+k) for k in ('user','mnt','pid','net','ipc','uts')}
    with tempfile.TemporaryDirectory(prefix='tm-readonly-') as t:
        box=Path(t)/'sandbox'; box.mkdir()
        for name in ('source','runtime','tmp','dev','proc'): (box/name).mkdir()
        (box/'dev/null').touch()
        for name in ('usr','bin','sbin','lib','lib64'):
            src=Path('/')/name; dst=box/name
            if src.is_symlink(): dst.symlink_to(os.readlink(src))
            elif src.is_dir(): dst.mkdir()
        for name in ('readonly_shell.py','search_mcp.py','cbm_protocol.py'):
            shutil.copyfile(HERE/name,box/'runtime'/name)
        cmd=['/usr/bin/unshare','--user','--map-root-user','--mount','--pid','--fork','--kill-child','--net','--ipc','--uts','/usr/bin/python3','-I','-S',str(HERE/'readonly_shell.py'),'--setup',str(box),str(source),json.dumps(expected),json.dumps(previous),*argv]
        rc,out,err=capture(cmd,source,timeout=10)
        if rc: raise ValueError('isolated operation blocked or failed')
        result=strict_json(out)
        if not isinstance(result,dict): raise ValueError('invalid result')
        return result


def main():
    try:
        argv=sys.argv[1:]
        if argv and argv[0]=='--setup': worker(Path(argv[1]),Path(argv[2]),json.loads(argv[3]),json.loads(argv[4]),argv[5:]); return 2
        if argv and argv[0]=='--inside':
            # Inside mode is private implementation; calling it directly must never be an admitted wrapper operation.
            import ctypes
            import socket
            class Header(ctypes.Structure):_fields_=[('version',ctypes.c_uint32),('pid',ctypes.c_int)]
            class Data(ctypes.Structure):_fields_=[('effective',ctypes.c_uint32),('permitted',ctypes.c_uint32),('inheritable',ctypes.c_uint32)]
            lib=ctypes.CDLL(None,use_errno=True);h=Header(0x20080522,0);d=(Data*2)()
            if (os.getpid()!=1 or lib.capget(ctypes.byref(h),ctypes.byref(d))!=0 or any(x.effective or x.permitted or x.inheritable for x in d) or lib.prctl(39,0,0,0,0)!=1 or {name for _,name in socket.if_nameindex()}!={'lo'} or not os.statvfs('/source').f_flag&os.ST_RDONLY):raise ValueError('namespace constraints not established')
            result=operation(parse(argv[2:]),Path('/source'),Path(argv[1]))
        else: result=launch(argv,Path.cwd())
        raw=compact(result)
        if len(raw)>MAX_RESPONSE: raise ValueError('output limit')
        sys.stdout.buffer.write(raw+b'\n'); return 0
    except (OSError,ValueError,TimeoutError,subprocess.SubprocessError,UnicodeError,TypeError,KeyError,IndexError):
        print('{"status":"blocked","reason":"invalid, unavailable or bounded operation failed"}'); return 2

if __name__=='__main__': sys.exit(main())
