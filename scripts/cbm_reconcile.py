"""Operator-only Claude CBM scope repair, never a daemon or credential operation.

Only equivalent, explicitly identified registrations are consolidated. Private
backup contains original configuration bytes, potentially including credentials;
never share it. Same-account non-cooperating writers remain a residual risk.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

import cbm_state as fs
import cbm_trusted as trusted
from claude_scopes import CBM, load_scope, equivalent, command_identity, approval_names

SCHEMA=1


def digest(data): return None if data is None else hashlib.sha256(data).hexdigest()


def owned_file(path, raw):
    if raw is None: return
    st=path.lstat()
    if st.st_uid!=os.getuid() or st.st_mode&0o022 or not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:
        raise ValueError('unsafe configuration ownership')


def root_path(value):
    root=Path(value).absolute()
    if fs.checked(root)!=root or root.resolve(strict=True)!=root or not root.is_dir() or root in (Path.home().resolve(),Path(root.anchor)):
        raise ValueError('physical project root required')
    return root


def build(root,home,state,scope,allow_unowned=False,clean=False):
    if scope not in ('user','project'): raise ValueError('invalid scope')
    if os.environ.get('CLAUDE_CONFIG_DIR'): raise ValueError('alternate Claude config requires manual version-specific reconciliation')
    locations,docs,registrations,aliases=load_scope(root,home)
    if aliases: raise ValueError('ambiguous local project aliases')
    # Never detach a hardened registration, even if native command looks equal.
    if fs.read(home/'.config/tokenmiser/cbm/manifest.json') is not None:
        raise ValueError('hardened state present; use owning workflow')
    mpath=trusted.manifest_path(state)
    mraw=fs.read(mpath)
    manifest=trusted.load(state) if mraw is not None else None
    if fs.read(state/'journal.json') is not None: raise ValueError('pending CBM transaction')
    by_scope={s:r[CBM] for s,r in registrations.items() if CBM in r}
    if not by_scope: raise ValueError('no exact CBM registration; use explicit configure workflow')
    canonical=by_scope.get(scope) or next(iter(by_scope.values()))
    identity=command_identity(canonical)
    if identity is None or any(not equivalent(canonical,e,home) for e in by_scope.values()):
        raise ValueError('CBM endpoint identity differs or unresolved')
    # Require native basename; do not mistake arbitrary same-name shell wrapper for CBM.
    if Path(identity[0]).name!=CBM: raise ValueError('unverified native executable identity')
    if manifest and not equivalent(canonical,trusted.entry(manifest),home):
        raise ValueError('registration conflicts with trusted native identity')
    for regs in registrations.values():
        for name,entry in regs.items():
            if name!=CBM and (name=='codebase-memory' or command_identity(entry)==identity):
                raise ValueError('additional CBM alias requires explicit manual reconciliation')
    copies={k:copy.deepcopy(v[0]) for k,v in docs.items()}
    user=copies['user-local']; project=copies['project']
    containers={'user':user.setdefault('mcpServers',{}), 'project':project.setdefault('mcpServers',{})}
    if 'local' in by_scope:
        containers['local']=user['projects'][str(root)]['mcpServers']
    canonical_key='user-local' if scope=='user' else 'project'
    ownership=copy.deepcopy(manifest) if manifest else None
    old_clients=manifest['clients'] if manifest else {}
    def client_path(s): return locations['project' if s=='project' else 'user-local']
    removed=[]; owned_removed=[]
    for s,entry in by_scope.items():
        if s==scope: continue
        path=client_path(s)
        record=old_clients.get(str(path)) if s!='local' else None
        owned=bool(record and record.get('format','json')=='json' and record.get('map')=='mcpServers' and record.get('entry')==entry)
        if record and not owned: raise ValueError('existing ownership conflict')
        if not owned and not allow_unowned: raise ValueError('explicit unowned removal authority required')
        del containers[s][CBM]; removed.append({'scope':s,'owned':owned})
        if owned:
            del ownership['clients'][str(path)]; owned_removed.append(s)
            if not containers[s] and record.get('map_created'):
                del copies['project' if s=='project' else 'user-local']['mcpServers']
    canonical_entry=copy.deepcopy(canonical); canonical_entry['command']=identity[0]
    existing=by_scope.get(scope)
    # Changing an existing unowned spelling also needs explicit authority.
    record=old_clients.get(str(locations[canonical_key]))
    if existing and existing!=canonical_entry:
        if record:
            if record.get('entry')!=existing or record.get('map')!='mcpServers': raise ValueError('canonical ownership conflict')
            ownership['clients'][str(locations[canonical_key])]['entry']=canonical_entry
        elif not allow_unowned: raise ValueError('explicit unowned canonical normalisation required')
    containers[scope][CBM]=canonical_entry
    if existing is None and ownership is not None:
        ownership['clients'][str(locations[canonical_key])]={'format':'json','map':'mcpServers','entry':canonical_entry,
             'created':docs[canonical_key][1] is None,'map_created':'mcpServers' not in docs[canonical_key][0]}
    if clean and any(e['scope']=='project' for e in removed):
        # Only corresponding project/local settings, never user/global approvals.
        for k in ('project-settings','local-settings'):
            for field in ('enabledMcpjsonServers','disabledMcpjsonServers'):
                if field in copies[k]: copies[k][field]=[n for n in approval_names(copies[k],field) if n!=CBM]
    changes=[]
    for k,(obj,raw,mode) in docs.items():
        after=copies[k]
        # Do not introduce unrelated empty maps or create untouched documents.
        if 'mcpServers' not in obj and after.get('mcpServers')=={}: after.pop('mcpServers',None)
        if obj==after: continue
        path=locations[k]; owned_file(path,raw)
        if not path.parent.is_dir(): raise ValueError('configuration parent absent')
        changes.append((path,raw,fs.encode(after),mode if mode is not None else 0o600))
    if ownership is not None and ownership!=manifest:
        owned_file(mpath,mraw); changes.append((mpath,mraw,trusted.encode(ownership),0o600))
    # Bind all relevant documents and their modes, including unchanged inputs.
    fingerprints={k:{'sha256':digest(raw),'mode':mode} for k,(_,raw,mode) in docs.items()}
    fingerprints['trusted-manifest']={'sha256':digest(mraw),'mode':stat.S_IMODE(mpath.stat().st_mode) if mraw else None}
    binary=Path(identity[0]); st=binary.stat()
    if st.st_size>256*1024*1024: raise ValueError('native binary exceeds identity bound')
    with binary.open('rb') as f:
        executable_digest=hashlib.file_digest(f,'sha256').hexdigest() if hasattr(hashlib,'file_digest') else hashlib.sha256(f.read()).hexdigest()
    if (binary.stat().st_mtime_ns,binary.stat().st_ctime_ns)!=(st.st_mtime_ns,st.st_ctime_ns): raise ValueError('native binary changed')
    plan={'schema':SCHEMA,'kind':'cbm-scope-plan','root':str(root),'scope':scope,
          'allow_unowned':allow_unowned,'clean_stale_approvals':clean,'before':fingerprints,
          'operations':[{'source':next((k for k,v in locations.items() if v==p),'trusted-manifest'),
                        'after_sha256':digest(a),'mode':mode} for p,_,a,mode in changes],
          'removed':removed,'canonical_scope':scope,'identity_fingerprint':hashlib.sha256(repr(identity).encode()).hexdigest(),'executable_sha256':executable_digest,
          'effective_connection':'unknown','managed_policy':'unknown','restart_required':bool(changes)}
    return plan,changes


def backup_payload(plan,changes):
    return {'schema':SCHEMA,'kind':'cbm-scope-backup','plan':plan,'entries':[
        {'path':str(p),'before':fs.b64(b),'after':fs.b64(a),'before_mode':stat.S_IMODE(p.stat().st_mode) if b is not None else None,'after_mode':mode}
        for p,b,a,mode in changes]}


def private_plan(path, obj):
    path=fs.checked(path.absolute())
    if not path.parent.is_dir(): raise ValueError('private plan parent absent')
    fs.private_dir(path.parent)
    if fs.read(path) is not None: raise ValueError('plan path already exists')
    fs.atomic(path,fs.encode(obj))


def read_private(path):
    path=fs.checked(path.absolute()); fs.private_dir(path.parent)
    raw=fs.read(path)
    if raw is None or path.stat().st_uid!=os.getuid() or path.stat().st_mode&0o077: raise ValueError('private plan required')
    from cbm_protocol import strict_json
    value=strict_json(raw)
    if not isinstance(value,dict): raise ValueError('invalid private plan')
    return value


def apply(plan_path,home,state,allow_unowned,backup_dir):
    plan=read_private(plan_path)
    if plan.get('kind')!='cbm-scope-plan' or plan.get('schema')!=SCHEMA or type(plan.get('allow_unowned')) is not bool or type(plan.get('clean_stale_approvals')) is not bool:
        raise ValueError('invalid plan')
    if plan['allow_unowned']!=allow_unowned: raise ValueError('unowned removal must be confirmed on apply')
    with trusted.locked(state):
        current,changes=build(root_path(plan['root']),home,state,plan['scope'],allow_unowned,plan['clean_stale_approvals'])
        if plan!=current: raise ValueError('plan inputs changed; regenerate')
        if not changes: return {'changed':False,'restart_required':False}
        dest=fs.checked(backup_dir.absolute())
        if dest.exists() or Path(plan['root']) in dest.parents: raise ValueError('new private backup directory outside project required')
        dest.mkdir(mode=0o700); fs.private_dir(dest)
        payload=backup_payload(plan,changes)
        if len(fs.encode(payload))>fs.LIMIT: raise ValueError('backup exceeds bound')
        fs.atomic(dest/'backup.json',fs.encode(payload))
        # Shared trusted-manager journal serialises these edits with configure/remove.
        trusted.changes_transaction(state,changes)
        return {'changed':True,'restart_required':True,'backup_created':True,'connection':'unknown'}


def rollback(backup_dir,home,state):
    data=read_private(backup_dir/'backup.json')
    if set(data)!={'schema','kind','plan','entries'} or data.get('kind')!='cbm-scope-backup' or type(data.get('schema')) is not int or data['schema']!=SCHEMA or not isinstance(data.get('entries'),list) or not data['entries']: raise ValueError('invalid backup')
    plan=data['plan']; root=root_path(plan['root'])
    from claude_scopes import paths
    if os.environ.get('CLAUDE_CONFIG_DIR'): raise ValueError('alternate Claude config requires manual version-specific rollback')
    locations=paths(root,home); locations['trusted-manifest']=trusted.manifest_path(state)
    allowed=set(locations.values())
    operations=plan.get('operations')
    if not isinstance(operations,list) or len(operations)!=len(data['entries']) or any(not isinstance(op,dict) or set(op)!={'source','after_sha256','mode'} for op in operations): raise ValueError('invalid backup plan operations')
    by_path={locations[op['source']]:op for op in operations}
    if len(by_path)!=len(operations): raise ValueError('duplicate backup operation')
    with trusted.locked(state):
        changes=[]; seen=set()
        for e in data['entries']:
            if not isinstance(e,dict) or set(e)!={'path','before','after','before_mode','after_mode'}: raise ValueError('invalid backup entry')
            p=fs.checked(Path(e['path'])); b=fs.unb64(e['before']); a=fs.unb64(e['after']); mode=e['before_mode']; amode=e['after_mode']
            if p not in allowed or p in seen or a is None or (b is not None and (type(mode)is not int or not 0<=mode<=0o777)) or type(amode)is not int or not 0<=amode<=0o777: raise ValueError('invalid rollback entry')
            op=by_path.get(p)
            if op is None or digest(a)!=op['after_sha256'] or amode!=op['mode']: raise ValueError('backup destination fingerprint mismatch')
            prior=plan['before'][op['source']]
            if digest(b)!=prior['sha256'] or mode!=prior['mode']: raise ValueError('backup predecessor fingerprint mismatch')
            seen.add(p)
            if fs.read(p)!=a or stat.S_IMODE(p.stat().st_mode)!=amode: raise ValueError('post-state changed; no rollback')
            changes.append((p,a,b,mode if b is not None else 0o600))
        trusted.changes_transaction(state,changes)
    return {'rolled_back':True,'restart_required':True,'native_state_changed':False}


def main(argv):
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='action',required=True)
    q=sub.add_parser('reconcile'); q.add_argument('--target',type=Path); q.add_argument('--scope',choices=('user','project'),default='user'); q.add_argument('--dry-run',action='store_true'); q.add_argument('--plan',type=Path); q.add_argument('--apply',action='store_true'); q.add_argument('--backup-dir',type=Path); q.add_argument('--allow-unowned-cbm-entry-removal',action='store_true'); q.add_argument('--clean-stale-approvals',action='store_true')
    q=sub.add_parser('reconcile-rollback'); q.add_argument('--backup-dir',type=Path,required=True)
    a=p.parse_args(argv)
    try:
        home,state=trusted.home_paths()
        if a.action=='reconcile-rollback': result=rollback(a.backup_dir,home,state)
        elif a.apply:
            if a.dry_run or a.target or a.clean_stale_approvals or not a.plan or not a.backup_dir: raise ValueError('apply requires plan and backup directory')
            result=apply(a.plan,home,state,a.allow_unowned_cbm_entry_removal,a.backup_dir)
        else:
            if not a.target or a.backup_dir: raise ValueError('plan requires target')
            result,_=build(root_path(a.target),home,state,a.scope,a.allow_unowned_cbm_entry_removal,a.clean_stale_approvals)
            if a.plan and not a.dry_run: private_plan(a.plan,result)
        print(json.dumps(result,indent=2)); return 0
    except (OSError,ValueError,TypeError,KeyError,RecursionError,RuntimeError):
        print('CBM scope operation refused or incomplete; inspect owning configuration and private recovery state.',file=sys.stderr); return 2
