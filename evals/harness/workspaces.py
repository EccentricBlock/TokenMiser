"""Run-owned transient workspace ledger; never signal arbitrary host processes.

Use a short /tmp path because pathname Unix sockets have a 108-byte limit.
Crash windows before ledger creation remain manual inspection cases.
"""
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

ID=re.compile(r'[a-f0-9]{32}\Z')
NAME=re.compile(r'tm-eval-case-[A-Za-z0-9_-]{8,32}\Z')


def atomic(path,obj):
    fd,tmp=tempfile.mkstemp(prefix='.workspace-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(obj,f,sort_keys=True);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.lexists(tmp):os.unlink(tmp)


def identity(pid):
    try:
        boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        raw=Path('/proc')/str(pid)/'stat';text=raw.read_text();fields=text[text.rindex(')')+2:].split()
        return [pid,boot,int(fields[19])]
    except (OSError,ValueError,IndexError):return None


def read(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1 or st.st_mode&0o077 or st.st_size>8192:raise ValueError('unsafe workspace ledger')
        return json.loads(f.read(8193))


def validated(run,ledger):
    row=read(ledger);ident=ledger.name.removesuffix('.workspace.json')
    if not ID.fullmatch(ident) or set(row)!={'schema','run_id','attempt_id','path','identity','process','phase','isolation'} or row['schema']!=1 or row['run_id']!=run.name or row['attempt_id']!=ident or row['phase'] not in ('setup','launching','running','reaped') or row['isolation'] not in ('namespace','attested'):raise ValueError('invalid workspace ledger')
    root=Path(row['path'])
    if root.parent!=Path('/tmp') or not NAME.fullmatch(root.name):raise ValueError('invalid transient root')
    if os.path.lexists(root):
        st=root.lstat()
        if root.resolve()!=root or not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077 or row['identity']!=[st.st_dev,st.st_ino]:raise ValueError('workspace identity changed')
        marker=read(root/'owner.json')
        if marker!={'run_id':run.name,'attempt_id':ident,'identity':row['identity']}:raise ValueError('workspace owner mismatch')
    p=row['process']
    if p is not None and (not isinstance(p,list) or len(p)!=3 or type(p[0])is not int or p[0]<=1 or not isinstance(p[1],str) or type(p[2])is not int):raise ValueError('invalid process identity')
    return root,row


def delete_owned(run,ledger,confirmed=False,normal=False):
    root,row=validated(run,ledger)
    p=row['process']; current=identity(p[0]) if p else None
    if p and current==p:raise ValueError('owned process still running; no automatic signal')
    # PID non-observation cannot prove detached descendants absent in attested mode.
    if not normal and not confirmed and (row['phase']!='reaped' or row['isolation']!='namespace'):raise ValueError('explicit orphan process inspection required')
    if os.path.lexists(root):
        if not shutil.rmtree.avoids_symlink_attacks:raise ValueError('safe recursive removal unavailable')
        shutil.rmtree(root)
    ledger.unlink()


@contextlib.contextmanager
def owned(run,ident,isolation):
    if not ID.fullmatch(ident) or not ID.fullmatch(run.name):raise ValueError('invalid run or attempt identity')
    led=run/(ident+'.workspace.json')
    if os.path.lexists(led):raise ValueError('workspace ledger already exists')
    root=Path(tempfile.mkdtemp(prefix='tm-eval-case-',dir='/tmp'));st=root.stat();identities=[st.st_dev,st.st_ino]
    row={'schema':1,'run_id':run.name,'attempt_id':ident,'path':str(root),'identity':identities,'process':None,'phase':'setup','isolation':isolation}
    atomic(root/'owner.json',{'run_id':run.name,'attempt_id':ident,'identity':identities});atomic(led,row)
    def phase(name,pid=None):
        row['phase']=name
        if pid is not None:
            row['process']=identity(pid)
            if row['process'] is None:raise ValueError('cannot bind process identity')
        atomic(led,row)
    try:yield root,phase
    finally:
        # Normal capture reaps its process. If failure occurs while launching,
        # keep the ledger rather than guessing about a detached descendant.
        if row['phase'] in ('setup','reaped'):delete_owned(run,led,normal=True)


def clean(run,attempts,apply=False,confirmed=False):
    ids={a['attempt_id'] for a in attempts};results=[]
    for ledger in sorted(run.glob('*.workspace.json')):
        ident=ledger.name.removesuffix('.workspace.json')
        # validated() uses the exact attempt ID, not a path supplied by a model.
        if ident not in ids:raise ValueError('unrecognised workspace ledger')
        root,row=validated(run,ledger);p=row['process'];active=p is not None and identity(p[0])==p
        safe=not active and (confirmed or row['phase']=='reaped' and row['isolation']=='namespace')
        item={'attempt_id':ident,'phase':row['phase'],'process_active':active,'eligible':safe,'removed':False}
        if apply and safe:delete_owned(run,ledger,confirmed);item['removed']=True
        results.append(item)
    return {'transient_resources':results,'evidence_retained':True,'changed':any(x['removed'] for x in results),'blocked':any(not x['eligible'] for x in results)}
