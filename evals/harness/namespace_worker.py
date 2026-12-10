#!/usr/bin/env python3
"""Internal Linux namespace setup. Only runner-owned disposable trees are admitted.

Invoked by util-linux unshare in a fresh user/mount/PID/IPC/UTS namespace.
No mounting takes place in the caller's mount namespace. No host home bind.
"""
import os
import json
from pathlib import Path
import stat
import resource
import subprocess
import sys


def mount(*args):
    subprocess.run(['/usr/bin/mount', *args], check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=5,env={'PATH':'/usr/bin:/bin','LANG':'C'})


def bind(src, dst, readonly=True, device=False):
    mount('--bind', str(src), str(dst))
    opts = 'remount,bind,nosuid' + ('' if device else ',nodev') + (',ro' if readonly else ',rw')
    mount('-o', opts, str(dst))


def main():
    root = Path(sys.argv[1]); writable = sys.argv[2] == 'write'
    if len(sys.argv)<5 or sys.argv[2] not in ('read','write') or not root.is_absolute() or root.resolve()!=root or root.name!='sandbox':
        raise ValueError('invalid namespace root')
    # Refuse accidental direct invocation in the original host namespaces.
    if os.getpid()!=1 or os.getuid()!=0:
        raise ValueError('fresh mapped PID/user namespace required')
    previous=json.loads(sys.argv[3])
    if set(previous) not in ({'user','mnt','pid','ipc','uts'},{'user','mnt','pid','ipc','uts','net'}) or any(os.readlink('/proc/self/ns/'+k)==v for k,v in previous.items()):raise ValueError('namespace identity unchanged')
    mount('--make-rprivate', '/')
    bind(root,root,False)
    # Nonrecursive, read-only runtime mounts; do not expose host home, /run,
    # /sys, Docker socket, cloud credentials, or host process namespace.
    for name in ('usr','bin','sbin','lib','lib64'):
        src=Path('/')/name; dst=root/name
        if src.is_symlink():
            if not dst.is_symlink() or os.readlink(src)!=os.readlink(dst):raise ValueError('runtime layout mismatch')
        elif src.is_dir():bind(src,dst)
    for name in ('null','zero','random','urandom'):
        bind(Path('/dev')/name,root/'dev'/name,False,True)
    try:mount('-t','proc','-o','ro,nosuid,nodev,noexec','proc',str(root/'proc'))
    except subprocess.CalledProcessError:
        # Some containers mask host proc entries and prohibit a new proc mount.
        # Leave it empty rather than bind the host process namespace.
        pass
    for name in ('home','tmp'):
        mount('-t','tmpfs','-o','size=128m,mode=0700,nosuid,nodev', 'tmpfs',str(root/name))
    (root/'home'/'worker').mkdir(mode=0o700)
    (root/'home'/'worker'/'tmp').mkdir(mode=0o700)
    if writable:
        bind(root/'fixture',root/'fixture',False)
        # Candidate cannot modify installed policy via normal filesystem writes.
        if (root/'fixture'/'.claude').is_dir():bind(root/'fixture'/'.claude',root/'fixture'/'.claude')
    bind(root/'bridge',root/'bridge')
    mount('-o','remount,bind,ro,nosuid,nodev',str(root))
    os.chroot(root);os.chdir('/fixture')
    # With no capabilities, no-new-privs and empty bounding set, the workload
    # cannot mount or chroot again even though mapped uid is 0.
    argv=['/usr/bin/setpriv','--no-new-privs','--bounding-set=-all','--inh-caps=-all','--ambient-caps=-all','--',*sys.argv[4:]]
    # Per-process ceilings supplement wall/output limits. They are not a
    # cgroup-wide CPU, process-count or filesystem quota.
    for key,limit in ((resource.RLIMIT_CPU,1800),(resource.RLIMIT_FSIZE,64*1024*1024),(resource.RLIMIT_NOFILE,256),(resource.RLIMIT_CORE,0)):
        soft,hard=resource.getrlimit(key);bound=min(limit,hard) if hard!=resource.RLIM_INFINITY else limit
        resource.setrlimit(key,(bound,bound))
    os.execve(argv[0],argv,dict(os.environ))


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):
        print('TokenMiser namespace setup refused or failed.',file=sys.stderr);sys.exit(125)
