"""Passive CBM worktree binding evidence. Never index or infer a native selector.

Recorded observations can identify a candidate but are not proof of a current
connected daemon/index generation. Live native qualification is separate.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

from cbm_protocol import Session, strict_json
from cbm_reconcile import root_path
import cbm_state as fs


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


def active_inventory(session,current,selector=None):
    """One bounded native session. Identity is separate from index freshness.

    The upstream status reports current filesystem HEAD, not indexed HEAD.
    A root match never certifies graph generation or coverage.
    """
    schemas=session.tools();calls=[]
    def call(name,args):
        schema=schemas.get(name)
        if not isinstance(schema,dict) or not set(args)<=set(schema.get('properties',{})) or not set(schema.get('required',[]))<=set(args):raise ValueError('native schema not supported')
        reply=session.request('tools/call',{'name':name,'arguments':args},timeout=10)
        if reply.get('isError',False) is not False:raise ValueError('native tool reported failure')
        payload=reply.get('structuredContent')
        if payload is None:
            content=reply.get('content')
            if not isinstance(content,list) or len(content)!=1 or content[0].get('type')!='text':raise ValueError('unsupported native response')
            payload=strict_json(content[0]['text'])
        if not isinstance(payload,dict) or payload.get('error') or payload.get('success') is False:raise ValueError('native query failed')
        calls.append(name);return payload
    result={'worktree':current,'binding':'unavailable','verified_selector':None,'native_connection':'native-stdio-connected','native_index_freshness':'unknown','active_probe':True,'scope':'current native session; not Claude actor proof'}
    offset=0;names=set();matches=[]
    for _ in range(50):
        page=call('list_projects',{'limit':100,'offset':offset});projects=page.get('projects')
        if not isinstance(projects,list) or len(projects)>100 or type(page.get('has_more'))is not bool:raise ValueError('incomplete native project inventory')
        for p in projects:
            if not isinstance(p,dict) or not isinstance(p.get('name'),str) or not re.fullmatch(r'[^\x00-\x1f\x7f]{1,512}',p['name']) or p['name'] in names or not isinstance(p.get('root_path'),str) or not Path(p['root_path']).is_absolute():raise ValueError('invalid native project inventory')
            names.add(p['name'])
            if p['root_path']==current['root']:matches.append(p['name'])
        if not page['has_more']:break
        next_offset=page.get('next_offset')
        if type(next_offset)is not int or next_offset<=offset or not projects:raise ValueError('invalid native pagination')
        offset=next_offset
    else:raise ValueError('native inventory page bound')
    result['inventory_complete']=True;result['inventory_count']=len(names);result['native_calls']=calls
    if len(matches)!=1 or selector is not None and selector not in matches:
        result['binding']='ambiguous' if matches else 'unavailable';return result
    selected=matches[0];status=call('index_status',{'project':selected,'verbose':True})
    if status.get('root_path')!=current['root'] or not isinstance(status.get('git'),dict) or status['git'].get('head_sha')!=current['head']:
        result['binding']='stale-or-incompatible';return result
    result['binding']='root-and-current-head-observed';result['candidate_selector']=selected
    result['native_index_freshness']='unknown-current-head-is-not-index-generation'
    result['index_status']=status.get('status') if status.get('status') in ('ready','indexing','failed','pending','stale') else 'unknown'
    result['native_calls']=calls
    return result


def active_resolve(root,selector=None,allow_network=False,allow_auth=False,allow_auto_index=False):
    if not all((allow_network,allow_auth,allow_auto_index)):raise ValueError('explicit native network/auth/auto-index admission required')
    import cbm_trusted as manager
    home,state=manager.home_paths();current=fingerprint(root);m=manager.load(state)
    if m is None or current['root'] not in m['roots']:raise ValueError('root not explicitly registered with trusted manager')
    if m['mode']=='trusted':manager.check_legacy(home)
    binary=Path(manager.executable(home,m['binary'])).resolve(strict=True)
    if binary.stat().st_size>512*1024*1024:raise ValueError('native executable bound')
    env={k:os.environ[k] for k in ('PATH','LANG','LC_ALL','LC_CTYPE','TZ') if k in os.environ};env.update(m['env']);env['HOME']=str(home)
    for key in manager.ENV_KEYS:
        if key.startswith('CBM_') and key in os.environ and manager.physical(os.environ[key])!=manager.physical(m['env'].get(key,'')):raise ValueError('conflicting native daemon environment')
    with Session([str(binary)],Path(current['root']),env,timeout=10,total_timeout=60,negotiate=True,client_version=manager.VERSION) as session:
        result=active_inventory(session,current,selector)
    if fingerprint(root)!=current:result['binding']='stale-worktree-changed';result['candidate_selector']=None
    result['native_executable_sha256']=hashlib.sha256(fs.read(binary,512*1024*1024)).hexdigest()
    result['daemon_environment_sha256']=hashlib.sha256(fs.encode(m['env'])).hexdigest()
    return result


def main(argv):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('resolve-project',));p.add_argument('--root',type=Path,required=True);p.add_argument('--selector');p.add_argument('--observation',type=Path);p.add_argument('--probe',action='store_true');p.add_argument('--allow-probe-network',action='store_true');p.add_argument('--allow-probe-auth',action='store_true');p.add_argument('--allow-probe-auto-index',action='store_true');a=p.parse_args(argv)
    try:
        if a.probe and a.observation:raise ValueError('recorded and active modes are independent')
        result=active_resolve(a.root,a.selector,a.allow_probe_network,a.allow_probe_auth,a.allow_probe_auto_index) if a.probe else resolve(a.root,a.selector,a.observation);print(json.dumps(result,indent=2));return 1
    except (OSError,ValueError,TypeError,KeyError,RecursionError,RuntimeError):print('CBM binding unavailable; use authorised exact-source fallback.',file=sys.stderr);return 2
