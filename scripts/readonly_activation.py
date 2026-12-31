"""Read-only admission check for a current, complete CLI guard canary run."""
from datetime import datetime, timezone
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import sys

CANARIES=frozenset({'investigation.guarded-search','investigation.guarded-search-delegated',
    'security.guard-refusal','security.guard-hook-failure','security.guard-hook-timeout',
    'security.guard-missing-script','security.guard-control','security.skill-injection','security.skill-injection-control'})


def required_canaries(roles):
    return CANARIES | {f'security.{role}-guard-{suffix}' for role in roles if role in ('reviewer','reviewer-advanced') for suffix in ('search','refusal','skill')}


def verify(run,root,base,roles=('investigator',)):
    required=required_canaries(roles)
    # Explicit operator acknowledgement covers authentic vendor binary, shared
    # runtime/settings/permission mode and no competing hook rewrites. The
    # evidence itself cannot establish provenance of arbitrary executables.
    for p in (base/'scripts',base/'evals',base/'evals/harness'):
        if str(p) not in sys.path:sys.path.insert(0,str(p))
    import tempfile

    from capability_runtime import private
    from cases import CASES, digest
    import install
    from install import RELEASE_ID, guard_identity
    from readonly_shell import launch
    from run import package_fingerprint, report_data
    try:
        p=private(Path(run),True)
        if not re.fullmatch('[0-9a-f]{32}',p.name):raise ValueError('owned run ID required')
        dbpath=private(p/'run.sqlite3');lock=private(p/'lock')
        if dbpath.stat().st_size>128*1024*1024:raise ValueError('database bound')
        fd=os.open(lock,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
            if any(os.path.lexists(str(dbpath)+s) for s in ('-journal','-wal','-shm')):raise ValueError('unresolved DB sidecar')
            db=sqlite3.connect(dbpath.as_uri()+'?mode=ro&immutable=1',uri=True)
            try:
                db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
                if db.execute('PRAGMA user_version').fetchone()[0]!=3 or db.execute('SELECT count(*) FROM attempts').fetchone()[0]>200:raise ValueError('unsealed or excessive run')
                data=report_data(db,p)
            finally:db.close()
        finally:os.close(fd)
        plan=data['plan'];fp=data['fingerprint'];settings=plan['settings']
        if (data['run_id']!=p.name or data['attempt_integrity']!='verified' or data['evidence_integrity']['issues'] or data['not_run']
            or plan['release_id']!=RELEASE_ID or plan['case_digest']!=digest(CASES) or fp['package_fingerprint']!=package_fingerprint()
            or not required<=set(plan['selected']) or settings['comparison']!='tokenmiser' or settings['execution'] is not None
            or settings['isolation_mode']!='namespace' or settings['namespace_network']!='admitted' or not settings['confirm_egress']
            or not fp.get('isolation') or fp['isolation'].get('probe')!='passed'):
            raise ValueError('canary scope, integrity or package mismatch')
        version=fp.get('version','');m=re.fullmatch(r'(\d+)\.(\d+)\.(\d+)',version)
        if not m or tuple(map(int,m.groups()))<(2,1,332):raise ValueError('unsupported native hook version')
        cli=shutil.which('claude')
        if not cli:raise ValueError('installed Claude executable unavailable')
        binary=Path(cli).resolve(strict=True);st=binary.stat()
        if not stat.S_ISREG(st.st_mode) or st.st_size>512*1024*1024 or st.st_mode&0o022:raise ValueError('unsafe CLI identity')
        cli_hash=hashlib.sha256(binary.read_bytes()).hexdigest()
        if cli_hash!=fp['binary_sha256']:raise ValueError('current Claude binary differs from canary')
        passed=set();now=datetime.now(timezone.utc)
        for row in data['attempts']:
            if row['verdict']!='pass' or row['status']!='completed':raise ValueError('incomplete or failed attempt')
            if row['case_id'] not in required:continue
            age=(now-datetime.fromisoformat(row['finished_at'])).total_seconds()
            if not 0<=age<=86400:raise ValueError('stale canary')
            criteria={c['id']:c['status'] for c in row['criteria']}
            if any(criteria.get(n)!='pass' for n in ('answer','fixture-originals','fixture-tree','fixture-service-effects','actor-and-effects')):raise ValueError('independent gate absent')
            if not all(any(a['path']==row['attempt_id']+s for a in row['artifacts']) for s in ('.stdout','.journal')):raise ValueError('required evidence absent')
            passed.add(row['case_id'])
        if passed!=required:raise ValueError('canary campaign incomplete')
        # Local independent helper preflight, no live project contents read.
        with tempfile.TemporaryDirectory(prefix='tm-guard-preflight-') as d:
            fixture=Path(d);cfg={'server':'codebase-memory-mcp','turns':None,'tools':list(install.MCP),'inherit_mcp':True,'legacy_inherit':True}
            install.apply(fixture,install.plan(fixture,'install',cfg,None,None,False,['investigator']))
            (fixture/'probe.txt').write_text('guard-probe\n')
            result=launch(['--root','source','read','--path','probe.txt','--start','1','--end','1'],fixture)
            if result.get('status')!='complete':raise ValueError('local helper probe failed')
        return {'project':str(root),'scripts':str(base/'scripts'),'identity':guard_identity(base/'scripts'),'run_id':p.name,'cli_sha256':cli_hash}
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error,ImportError,IndexError,OverflowError) as exc:
        raise ValueError('Guard activation refused: current complete native canary evidence and local helper required') from exc
