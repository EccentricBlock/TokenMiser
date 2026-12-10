"""Bounded local subprocess adapter; no shell, no persistent raw output."""
import os
import selectors
import shutil
import signal
import subprocess
import time
from pathlib import Path
import re


def capture(argv, cwd, env, prompt, timeout, limit, cancel=None, on_spawn=None):
    if not isinstance(prompt, bytes) or len(prompt)>1024*1024 or timeout<=0 or limit<=0:
        raise ValueError('invalid process capture limits or prompt')
    start = time.monotonic()
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    streams = {'stdout': bytearray(), 'stderr': bytearray()}
    status = 'completed'
    try:
        if on_spawn is not None:on_spawn(proc.pid)
        with selectors.DefaultSelector() as sel:
            for pipe, tag in ((proc.stdout, 'stdout'), (proc.stderr, 'stderr'), (proc.stdin, 'input')):
                os.set_blocking(pipe.fileno(), False)
                sel.register(pipe, selectors.EVENT_WRITE if tag == 'input' else selectors.EVENT_READ, tag)
            offset = 0
            while sel.get_map():
                if cancel is not None and cancel.is_set():
                    status = "cancelled"; break
                left = timeout - (time.monotonic() - start)
                if left <= 0:
                    status = 'timeout'; break
                for key, _ in sel.select(min(left, 0.1)):
                    tag = key.data
                    if tag == 'input':
                        try:
                            offset += os.write(key.fd, prompt[offset:offset+65536]) if offset < len(prompt) else 0
                        except BrokenPipeError:
                            if offset < len(prompt): status = 'input-incomplete'
                            offset = len(prompt)
                        except BlockingIOError:
                            continue
                        if offset >= len(prompt):
                            sel.unregister(key.fileobj); key.fileobj.close()
                        continue
                    try:
                        chunk = os.read(key.fd, 65536)
                    except BlockingIOError:
                        continue
                    if not chunk:
                        sel.unregister(key.fileobj); key.fileobj.close(); continue
                    remaining = limit - sum(map(len, streams.values()))
                    streams[tag].extend(chunk[:max(0, remaining)])
                    if len(chunk) > remaining:
                        status = 'output-limit'; break
                if status != 'completed': break
        if status == 'completed':
            while proc.poll() is None:
                if cancel is not None and cancel.is_set(): status='cancelled'; break
                left=timeout-(time.monotonic()-start)
                if left<=0: status='timeout'; break
                try: proc.wait(timeout=min(0.1,left))
                except subprocess.TimeoutExpired: pass
    except BaseException:
        status = 'interrupted'
        raise
    finally:
        # A fresh process group belongs to this invocation. Detached descendants
        # require external containment; do not signal arbitrary process identities.
        if proc.poll() is None or status != 'completed':
            try: os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError: pass
            try: proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired: pass
            try: os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError: pass
        proc.wait()
        for pipe in (proc.stdin, proc.stdout, proc.stderr): pipe.close()
    return status, proc.returncode, bytes(streams['stdout']), bytes(streams['stderr']), time.monotonic()-start


def executable(name):
    path = shutil.which(name)
    if not path:
        raise ValueError('Claude executable unavailable')
    return str(Path(path).resolve(strict=True))


def probe(binary, cwd, env, flags, wrap=None):
    result = {}
    for flag in ('--version', '--help'):
        argv=[binary,flag]
        state, rc, out, _, _ = capture(wrap(argv) if wrap else argv, cwd, env, b'', 20 if wrap else 10, 1024*1024)
        if state != 'completed' or rc:
            raise ValueError('Claude CLI contract probe failed')
        result[flag] = out.decode('utf-8', errors='strict')
    for flag in flags:
        if not re.search(r'(?<![\w-])' + re.escape(flag) + r'(?![\w-])', result['--help']):
            raise ValueError('required Claude CLI option unavailable: ' + flag)
    # Version output is untrusted; accept only a tightly bounded version token.
    version = re.search(r'\b\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.]+)?\b', result['--version'])
    if not version: raise ValueError('unrecognised Claude CLI version')
    return version.group(0)
