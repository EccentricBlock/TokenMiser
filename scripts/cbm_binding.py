"""Passive CBM worktree binding evidence. Never index or infer a native selector.

Recorded observations can identify a candidate but are not proof of a current
connected daemon/index generation. Live native qualification is separate.
"""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

import cbm_state as fs
from cbm_protocol import strict_json
from cbm_reconcile import root_path


def git(root,*args):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'evals/harness'))
    from process import capture
    env={'PATH':os.environ.get('PATH',os.defpath),'HOME':str(Path.home()),'LANG':'C','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0','GIT_OPTIONAL_LOCKS':'0'}
    status,rc,out,_,_=capture(['git','--no-optional-locks','-c','core.fsmonitor=false','-c','core.untrackedCache=false','-C',str(root),*args],root,env,b'',10,4*1024*1024)
    if status!='completed' or rc:raise ValueError('git identity unavailable')
    return out


def fingerprint(root):
    root=root_path(root)
    if Path(os.fsdecode(git(root,'rev-parse','--show-toplevel').rstrip(b'\n'))).resolve()!=root:raise ValueError('root must be exact worktree top-level')
    head=git(root,'rev-parse','HEAD').decode('ascii').strip()
    if not re.fullmatch(r'[a-f0-9]{40}|[a-f0-9]{64}',head):raise ValueError('unknown HEAD')
    identity=[]
    for flag in ('--git-dir','--git-common-dir'):
        path=Path(os.fsdecode(git(root,'rev-parse','--path-format=absolute',flag).rstrip(b'\n'))).resolve(strict=True);s=path.stat()
        identity.append([str(path),s.st_dev,s.st_ino])
    def entries():return git(root,'ls-files','--cached','--others','--exclude-standard','-z')
    original=entries(); names=sorted(set(original.split(b'\0'))-{b''})
    if len(names)>10000:raise ValueError('worktree coverage bound')
    rows=[];total=0
    for name in names:
        rel=Path(name.decode('utf-8',errors='strict'))
        if rel.is_absolute() or '..' in rel.parts or '.git' in rel.parts:raise ValueError('invalid worktree path')
        p=root/rel
        # Tracked symlink leaves are data; never follow them or an aliased parent.
        if p.parent.resolve()!=p.parent:raise ValueError('aliased worktree ancestor')
        try:st=p.lstat()
        except FileNotFoundError:rows.append([rel.as_posix(),'deleted']);continue
        mode=stat.S_IMODE(st.st_mode)
        if stat.S_ISLNK(st.st_mode):data=os.fsencode(os.readlink(p));kind='symlink'
        elif stat.S_ISREG(st.st_mode):
            if st.st_nlink!=1 or st.st_size>64*1024*1024-total:raise ValueError('worktree byte or link bound')
            data=fs.read(p,64*1024*1024-total);kind='file'
        else:raise ValueError('submodule or special entry requires separate coverage')
        total+=len(data)
        if total>64*1024*1024:raise ValueError('worktree byte bound')
        rows.append([rel.as_posix(),kind,mode,hashlib.sha256(data).hexdigest()])
    if entries()!=original or git(root,'rev-parse','HEAD').decode('ascii').strip()!=head:raise ValueError('worktree changed during scan')
    st=root.stat(); info={'root':str(root),'physical_root':[st.st_dev,st.st_ino],'git_identity':identity,'head':head,'file_inventory_sha256':hashlib.sha256(fs.encode(rows)).hexdigest(),'file_count':len(rows),'bytes':total,'coverage':'tracked and nonignored untracked files; ignored paths and submodules not covered'}
    info['fingerprint']=hashlib.sha256(fs.encode(info)).hexdigest();return info


def resolve(root,selector=None,observation=None):
    current=fingerprint(root);result={'worktree':current,'binding':'unavailable','verified_selector':None,'native_connection':'unknown','native_index_freshness':'unknown','active_probe':False}
    if observation is None:return result
    obj=fs.load(fs.checked(Path(observation).absolute()))
    if set(obj)!={'schema','root','worktree_fingerprint','native_project','server_fingerprint','index_generation','observed_at'} or type(obj['schema'])is not int or obj['schema']!=1:raise ValueError('invalid recorded binding schema')
    if any(not isinstance(obj[k],str) or not obj[k] or len(obj[k])>1024 or any(ord(c)<32 for c in obj[k]) for k in ('root','worktree_fingerprint','native_project','server_fingerprint','index_generation','observed_at')):raise ValueError('invalid recorded binding fields')
    try:stamp=datetime.fromisoformat(obj['observed_at'].replace('Z','+00:00'));age=(datetime.now(timezone.utc)-stamp).total_seconds()
    except (ValueError,TypeError):raise ValueError('invalid observation time') from None
    if obj['root']!=current['root'] or obj['worktree_fingerprint']!=current['fingerprint'] or not 0<=age<=300:result['binding']='stale';return result
    if selector is not None and selector!=obj['native_project']:result['binding']='ambiguous';return result
    result['binding']='recorded-candidate-unverified';result['candidate_selector']=obj['native_project'];return result


def main(argv):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('resolve-project',));p.add_argument('--root',type=Path,required=True);p.add_argument('--selector');p.add_argument('--observation',type=Path);p.add_argument('--probe',action='store_true');a=p.parse_args(argv)
    try:
        if a.probe:raise ValueError('active native binding contract unqualified')
        result=resolve(a.root,a.selector,a.observation);print(json.dumps(result,indent=2));return 1
    except (OSError,ValueError,TypeError,KeyError,RecursionError,RuntimeError):print('CBM binding unavailable; use authorised exact-source fallback.',file=sys.stderr);return 2
