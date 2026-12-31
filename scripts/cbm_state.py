"""Private host state and recoverable compare-before-write file transactions.

Cooperating writers are serialised. This is not protection against hostile same-UID races.
"""
import base64
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile

from cbm_protocol import strict_json

LIMIT = 8 * 1024 * 1024


def checked(path):
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts or any(ord(c)<32 or ord(c)==127 for c in str(path)):
        raise ValueError('absolute physical path required')
    for part in [*reversed(path.parents), path]:
        try:
            st = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(st.st_mode):
            raise ValueError('symbolic link refused: '+str(part))
        if part != path and not stat.S_ISDIR(st.st_mode):
            raise ValueError('non-directory ancestor')
        if st.st_uid not in (0, os.getuid()):
            raise ValueError('foreign path owner')
        if st.st_mode & 0o022 and not (part != path and st.st_uid == 0 and st.st_mode & stat.S_ISVTX):
            raise ValueError('group/world writable path refused: '+str(part))
    return path


def read(path, limit=LIMIT):
    path = checked(path)
    try:
        before = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > limit:
        raise ValueError('unsafe or oversized file: '+str(path))
    with os.fdopen(os.open(path, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK), 'rb') as f:
        start = os.fstat(f.fileno())
        identity = lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
        if identity(start) != identity(before):
            raise ValueError('file changed while opening')
        data = f.read(limit+1)
        if len(data)>limit or identity(os.fstat(f.fileno())) != identity(start) or identity(path.lstat()) != identity(start):
            raise ValueError('file changed during read or exceeds limit')
    return data


def encode(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False)+'\n').encode()


def load(path):
    data = read(path)
    if data is None:
        raise ValueError('missing state: '+str(path))
    result = strict_json(data)
    if not isinstance(result, dict):
        raise ValueError('JSON object required')
    return result


def private_dir(path):
    path = checked(path)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = checked(path).stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError('private owner-only directory required: '+str(path))
    return path


def syncdir(path):
    fd = os.open(path, os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)


def atomic(path, data, mode=0o600, expected=None):
    path = checked(path)
    if read(path) != expected:
        raise ValueError('concurrent file change: '+str(path))
    if data is None:
        if expected is not None:
            path.unlink(); syncdir(path.parent)
        return
    if not path.parent.is_dir():
        raise ValueError('parent must exist')
    fd, tmp = tempfile.mkstemp(prefix='.tokenmiser-', dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),mode); f.write(data); f.flush(); os.fsync(f.fileno())
        if read(path) != expected:
            raise ValueError('concurrent file change: '+str(path))
        os.replace(tmp,path); syncdir(path.parent)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


@contextmanager
def lock(directory):
    # Lock a stable private directory, no lockfile unlink race.
    fd = os.open(private_dir(directory), os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def b64(data):
    return None if data is None else base64.b64encode(data).decode('ascii')


def unb64(data):
    return None if data is None else base64.b64decode(data, validate=True)


def transaction(journal, changes):
    """changes: (path, before, after, mode). Journal before any writes.
    Recovery rolls back only bytes still equal to staged bytes; journal survives conflicts.
    """
    if read(journal) is not None:
        raise ValueError('pending transaction: run recover')
    entries=[];seen=set()
    for path,before,after,mode in changes:
        path=checked(path)
        if path==journal or path in seen:raise ValueError('duplicate or journal transaction target')
        seen.add(path)
        if before == after: continue
        if read(path) != before: raise ValueError('changed preflight state')
        entries.append({'path':str(path),'before':b64(before),'after':b64(after),
                        'old_mode':stat.S_IMODE(path.stat().st_mode) if before is not None else None,
                        'new_mode':mode})
    if not entries: return
    payload=encode({'schema':1,'entries':entries})
    if len(payload)>LIMIT: raise ValueError('journal size limit exceeded')
    atomic(journal,payload)
    try:
        for e in entries:
            atomic(Path(e['path']),unb64(e['after']),e['new_mode'],unb64(e['before']))
        for e in entries:
            p=Path(e['path']); after=unb64(e['after'])
            if read(p)!=after or (after is not None and stat.S_IMODE(p.stat().st_mode)!=e['new_mode']):
                raise ValueError('post-commit verification failed')
        atomic(journal,None,expected=payload)
    except BaseException:
        recover(journal)
        raise


def recover(journal):
    payload=read(journal)
    if payload is None: return
    obj=strict_json(payload)
    if not isinstance(obj,dict) or type(obj.get('schema')) is not int or obj['schema']!=1 or not isinstance(obj.get('entries'),list):
        raise ValueError('unrecognised transaction journal')
    # Validate the whole journal before touching any target. Private operator state, not a sandbox.
    entries=[];seen=set()
    for e in obj['entries']:
        if not isinstance(e,dict) or set(e)!={'path','before','after','old_mode','new_mode'}:raise ValueError('invalid journal entry')
        p=checked(Path(e['path']));before=unb64(e['before']);after=unb64(e['after'])
        if p==journal or p in seen or before==after:raise ValueError('invalid or duplicate recovery target')
        if (before is None and e['old_mode'] is not None) or (before is not None and (type(e['old_mode']) is not int or not 0<=e['old_mode']<=0o777)) or type(e['new_mode']) is not int or not 0<=e['new_mode']<=0o777:raise ValueError('invalid journal mode')
        seen.add(p);entries.append((p,before,after,e))
    conflicts=[]
    for p,before,after,e in reversed(entries):
        current=read(p); mode=stat.S_IMODE(p.stat().st_mode) if current is not None else None
        if current==before and mode==e['old_mode']: continue
        if current!=after or (after is not None and mode!=e['new_mode']):
            conflicts.append(str(p)); continue
        atomic(p,before,e['old_mode'] if e['old_mode'] is not None else 0o600,after)
    if conflicts: raise ValueError('recovery conflict; journal retained: '+', '.join(conflicts))
    atomic(journal,None,expected=payload)
