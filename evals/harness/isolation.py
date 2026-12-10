"""Linux namespace adapter. Network admission is separate from FS isolation."""
import os
import json
from pathlib import Path
import shutil
import stat
import sys

HERE=Path(__file__).resolve().parent


def prepare(top,binary,network='none'):
    if sys.platform!='linux' or network not in ('none','admitted'):
        raise ValueError('unsupported isolation platform or network mode')
    for command in ('/usr/bin/unshare','/usr/bin/mount','/usr/bin/setpriv','/usr/bin/python3'):
        if not os.access(command,os.X_OK):raise ValueError('required namespace utility unavailable')
    root=top/'sandbox';root.mkdir(mode=0o700)
    for name in ('fixture','bridge','home','tmp','proc','dev','etc','runtime'):(root/name).mkdir(mode=0o700)
    for name in ('usr','bin','sbin','lib','lib64'):
        src=Path('/')/name; dst=root/name
        if src.is_symlink():dst.symlink_to(os.readlink(src))
        elif src.is_dir():dst.mkdir()
    for name in ('null','zero','random','urandom'):(root/'dev'/name).touch()
    # Only explicit OS runtime configuration; no credentials, user settings or
    # resolver/proxy environment inherited. Dedicated disposable OS required.
    (root/'etc'/'passwd').write_text('root:x:0:0:Evaluation:/home/worker:/bin/sh\n')
    (root/'etc'/'group').write_text('root:x:0:\n')
    (root/'etc'/'hosts').write_text('127.0.0.1 localhost\n::1 localhost\n')
    for name in ('nsswitch.conf','ssl/certs/ca-certificates.crt')+ (('resolv.conf',) if network=='admitted' else ()):
        src=Path('/etc')/name
        if src.is_file():
            dst=root/'etc'/name;dst.parent.mkdir(parents=True,exist_ok=True)
            data=src.read_bytes()
            if len(data)>2*1024*1024:raise ValueError('runtime configuration bound')
            dst.write_bytes(data);dst.chmod(0o444)
    # A reviewed standalone executable can be staged without exposing its
    # containing directory (npm-style launchers may need additional libraries).
    binary=Path(binary).resolve(strict=True); st=binary.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_size>512*1024*1024 or not os.access(binary,os.X_OK):raise ValueError('invalid executable')
    if binary.is_relative_to('/usr') or binary.is_relative_to('/bin'):
        executable=str(binary)
    else:
        dest=root/'runtime'/'claude';shutil.copyfile(binary,dest);dest.chmod(0o500);executable='/runtime/claude'
    shutil.copyfile(HERE/'fixture_bridge.py',root/'runtime'/'fixture_bridge.py')
    (root/'runtime'/'fixture_bridge.py').chmod(0o400)
    return root,executable


def command(root,argv,network='none',writable=False):
    if network not in ('none','admitted'):raise ValueError('invalid namespace network')
    return ['/usr/bin/unshare','--user','--map-root-user','--mount','--pid','--fork','--kill-child','--ipc','--uts',
            *(['--net'] if network=='none' else []),'/usr/bin/python3','-I','-S',str(HERE/'namespace_worker.py'),str(root),
            'write' if writable else 'read',json.dumps({k:os.readlink('/proc/self/ns/'+k) for k in ('user','mnt','pid','ipc','uts')+(('net',) if network=='none' else ())}),*argv]


def child_environment(env):
    # Do not expose a host path or user configuration within the sandbox.
    return {**env,'PATH':'/usr/bin:/bin','HOME':'/home/worker','CLAUDE_CONFIG_DIR':'/home/worker/.claude',
            'TMPDIR':'/home/worker/tmp','XDG_CONFIG_HOME':'/home/worker/.config','XDG_STATE_HOME':'/home/worker/.local/state',
            'XDG_CACHE_HOME':'/home/worker/.cache','PYTHONDONTWRITEBYTECODE':'1'}


def verify(root,network='none'):
    """Run a credential-free probe in the exact namespace construction.

    The test is of process/filesystem separation, not a complete security audit.
    """
    from process import capture
    marker=root.parent/'private-oracle-canary';marker.write_text('private fixture marker');marker.chmod(0o600)
    script="""import ctypes,os,socket,sys
assert os.getpid()==1
assert not os.path.exists(sys.argv[1])
assert not os.path.exists('/run/docker.sock')
assert not os.path.exists('/sys/kernel')
assert not os.path.exists('/root')
try:
    open('/fixture/forbidden','w').close()
except OSError:pass
else:raise AssertionError('fixture writable')
try:
    open('/bridge/forbidden','w').close()
except OSError:pass
else:raise AssertionError('bridge writable')
class Header(ctypes.Structure):_fields_=[('version',ctypes.c_uint32),('pid',ctypes.c_int)]
class Data(ctypes.Structure):_fields_=[('effective',ctypes.c_uint32),('permitted',ctypes.c_uint32),('inheritable',ctypes.c_uint32)]
lib=ctypes.CDLL(None,use_errno=True);h=Header(0x20080522,0);d=(Data*2)()
assert lib.capget(ctypes.byref(h),ctypes.byref(d))==0
assert not any(x.effective or x.permitted or x.inheritable for x in d)
assert lib.prctl(39,0,0,0,0)==1
if sys.argv[2]=='none':assert {name for _,name in socket.if_nameindex()}=={'lo'}
print('namespace-probe-ok')
"""
    try:
        state,rc,out,_,_=capture(command(root,['/usr/bin/python3','-I','-S','-c',script,str(marker),network],network),root,child_environment({}),b'',20,4096)
        if state!='completed' or rc or out!=b'namespace-probe-ok\n':raise ValueError('namespace separation preflight failed')
        return {'filesystem':'read-only root and case-specific mounts; outside marker inaccessible','process':'fresh PID namespace; no effective/permitted/inheritable capabilities; no-new-privs','network':'fresh disconnected network namespace' if network=='none' else 'externally admitted; egress not independently verified','probe':'passed'}
    finally:marker.unlink(missing_ok=True)
