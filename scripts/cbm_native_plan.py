"""Explicit native installer plan/apply; does not manage daemon or registrations.

Only locally supplied, independently reviewed upstream script bytes are accepted.
No implicit download or network action during preview. Native side effects are
not transactional and must be treated as uncertain on an interrupted update.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import sys
import tempfile

import cbm_state as fs
import cbm_trusted as trusted
from cbm_reconcile import private_plan, read_private

UPSTREAM='https://github.com/DeusData/codebase-memory-mcp/blob/main/install.sh'
SHA=re.compile(r'[a-f0-9]{64}\Z')


def file_id(path,limit=256*1024*1024):
    raw=fs.read(path,limit)
    if raw is None:return None
    st=path.lstat()
    if st.st_uid not in (os.getuid(),0) or st.st_mode&0o022:raise ValueError('unsafe native input')
    return {'sha256':hashlib.sha256(raw).hexdigest(),'mode':stat.S_IMODE(st.st_mode),'bytes':len(raw)}


def build(home,action,installer,expected,install_dir,reviewed,updater_digest=None):
    if platform.system()!='Linux' or platform.machine() not in ('x86_64','aarch64','arm64','amd64'):raise ValueError('unsupported native platform')
    if action not in ('install','update') or not reviewed or not isinstance(expected,str) or not SHA.fullmatch(expected):raise ValueError('explicit reviewed installer digest required')
    installer=fs.checked(Path(installer).absolute());dest=fs.checked(Path(install_dir).absolute())
    if home not in dest.parents or not dest.is_dir() or dest.stat().st_uid!=os.getuid() or not os.access(dest,os.W_OK|os.X_OK):raise ValueError('existing user-owned native directory below HOME required')
    source=file_id(installer,1024*1024)
    if not source or source['sha256']!=expected:raise ValueError('reviewed script bytes do not match')
    script=fs.read(installer,1024*1024)
    # This is a necessary source check, not a proof of semantics. The operator
    # attests reviewed upstream bytes and supported options for this revision.
    if b'--skip-config' not in script or b'--dir' not in script or b'DeusData/codebase-memory-mcp' not in script:raise ValueError('reviewed upstream option markers absent')
    binary=file_id(dest/'codebase-memory-mcp');updater=file_id(dest/'install.sh',1024*1024)
    if (action=='install' and binary is not None) or (action=='update' and binary is None):raise ValueError('native action does not match current state')
    if updater and updater['sha256'] not in (expected,updater_digest):raise ValueError('generic install.sh collision; independently review existing updater')
    if updater_digest is not None and (not SHA.fullmatch(updater_digest) or not updater or updater['sha256']!=updater_digest):raise ValueError('existing updater digest mismatch')
    return {'schema':1,'kind':'cbm-native-plan','action':action,'installer':str(installer),'installer_identity':source,'install_dir':str(dest),'binary_before':binary,'updater_before':updater,'reviewed_updater_sha256':updater_digest,
            'platform':platform.machine(),'source_reference':UPSTREAM,'verification':'operator-reviewed local digest and required option markers; publisher signature not verified',
            'argv_options':['--skip-config','--dir='+str(dest)],'network_on_apply':True,'shared_maintenance_required':action=='update','native_rollback_available':False,'registrations_changed_by_tokenmiser':False}


def apply(home,state,plan_path,confirm,network,maintenance):
    if not confirm or not network:raise ValueError('explicit apply and network admission required')
    plan=read_private(plan_path)
    if plan.get('kind')!='cbm-native-plan' or plan.get('schema')!=1:raise ValueError('invalid native plan')
    if plan['action']=='update' and not maintenance:raise ValueError('shared maintenance admission required')
    with trusted.locked(state):
        current=build(home,plan['action'],plan['installer'],plan['installer_identity']['sha256'],plan['install_dir'],True,plan['reviewed_updater_sha256'])
        if current!=plan:raise ValueError('native plan changed; regenerate')
        raw=fs.read(Path(plan['installer']),1024*1024)
        if hashlib.sha256(raw).hexdigest()!=plan['installer_identity']['sha256']:raise ValueError('script changed before staging')
        # Bounded process-group helper. No operator auth/proxy/download overrides
        # are inherited; actual installer network is explicitly admitted.
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'evals/harness'))
        from process import capture
        with tempfile.TemporaryDirectory(prefix='tm-native-installer-') as d:
            staged=Path(d)/'installer.sh';staged.write_bytes(raw);staged.chmod(0o700)
            env={'HOME':str(home),'PATH':'/usr/local/bin:/usr/bin:/bin','LANG':'C.UTF-8','TMPDIR':d}
            outcome,rc,_,_,_=capture(['/bin/bash',str(staged),*plan['argv_options']],home,env,b'',180,1024*1024)
        dest=Path(plan['install_dir']);after=file_id(dest/'codebase-memory-mcp');updater=file_id(dest/'install.sh',1024*1024)
        complete=outcome=='completed' and rc==0 and after is not None and bool(after['mode']&0o100)
        # Process completion is not verified version, upgrade or daemon health.
        changed=after!=plan['binary_before']
        return {'completed':complete,'binary_changed':changed,'native_version_verified':False,'update_verified':False,'process_state':outcome,'exit':rc,'binary_after':after,'updater_after':updater,'possible_partial_native_effects':not complete,'native_rollback_available':False,'daemon_health':'unknown','registrations_changed_by_tokenmiser':False}


def main(argv):
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='command',required=True)
    q=s.add_parser('native-plan');q.add_argument('--action',choices=('install','update'),required=True);q.add_argument('--installer',required=True,type=Path);q.add_argument('--installer-sha256',required=True);q.add_argument('--install-dir',type=Path);q.add_argument('--confirm-reviewed-installer',action='store_true');q.add_argument('--existing-updater-sha256');q.add_argument('--plan',type=Path)
    q=s.add_parser('native-apply');q.add_argument('--plan',required=True,type=Path);q.add_argument('--confirm',action='store_true');q.add_argument('--allow-network',action='store_true');q.add_argument('--confirm-maintenance',action='store_true')
    a=p.parse_args(argv)
    try:
        home,state=trusted.home_paths()
        if a.command=='native-plan':
            result=build(home,a.action,a.installer,a.installer_sha256,a.install_dir or home/'.local/bin',a.confirm_reviewed_installer,a.existing_updater_sha256)
            if a.plan:private_plan(a.plan,result)
            code=0
        else:
            result=apply(home,state,a.plan,a.confirm,a.allow_network,a.confirm_maintenance);code=0 if result['completed'] else 1
        print(json.dumps(result,indent=2));return code
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,RecursionError):
        print('Native operation refused or incomplete; native side effects may require operator inspection.',file=sys.stderr);return 2
