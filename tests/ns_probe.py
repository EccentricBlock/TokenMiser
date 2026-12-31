"""Shared probe: can the read-only shell create its unprivileged Linux namespace here?"""
import subprocess


def namespace_available():
    # Same unshare flags as readonly_shell.launch; unprivileged user namespaces may be restricted (e.g. AppArmor).
    try:return subprocess.run(['/usr/bin/unshare','--user','--map-root-user','--mount','--pid','--fork','--kill-child','--net','--ipc','--uts','/usr/bin/true'],capture_output=True,timeout=10).returncode==0
    except (OSError,subprocess.TimeoutExpired):return False
