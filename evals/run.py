#!/usr/bin/env python3
"""Local experimental Claude CLI evaluator. See docs/evaluation-harness.md for incomplete gates."""
import argparse
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import contextlib
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import fcntl
import hashlib
import json
import os
from pathlib import Path
import random
import re
import sqlite3
import stat
import sys
import tempfile
import threading
import time
import uuid

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / 'evals' / 'harness'))
sys.path.insert(0, str(BASE / 'scripts'))
from broker import EVENTS as HOOK_EVENTS
from broker import Broker
from cases import CASES, LATE_SKILL, PROFILES, SUITES, digest, fixture, fixture_identity, manifest, select
from evidence import attempt_cost_summary, comparison, verify_artifacts
from grade import grade, snapshot
import install
import isolation
from local_cases import run as run_offline
from observations import ROLE_NAMES
from observations import project as project_observations
from process import capture, executable, probe
from security import NAME, OS_KEYS, environment, private_directory, sanitise, sanitise_streams
import store
import stream_audit
import treatments
import workspaces

RELEASE = install.RELEASE_ID
RUN_ID = re.compile(r'[0-9a-f]{32}\Z')
FLAGS = ('-p', '--output-format', '--verbose', '--permission-mode', '--strict-mcp-config', '--mcp-config', '--setting-sources', '--max-turns', '--max-budget-usd', '--allowedTools', '--agent', '--tools')


def money(value):
    try: amount = Decimal(value)
    except InvalidOperation: raise argparse.ArgumentTypeError('invalid amount') from None
    if not amount.is_finite() or not Decimal('0.01') <= amount <= Decimal('10000') or amount.as_tuple().exponent < -6:
        raise argparse.ArgumentTypeError('amount out of range')
    return str(amount)


def bounded(low, high):
    def check(value):
        try: n = int(value)
        except ValueError: raise argparse.ArgumentTypeError('integer required') from None
        if not low <= n <= high: raise argparse.ArgumentTypeError('integer out of range')
        return n
    return check


def options(p, selection=True):
    if selection:
        p.add_argument('--profile', choices=PROFILES, default='smoke')
        p.add_argument('--suite', action='append', default=[])
        p.add_argument('--case', action='append', default=[])
        p.add_argument('--seed', type=int, default=0)
        p.add_argument('--repetitions', type=bounded(1, 20), default=1)
        p.add_argument('--concurrency', type=bounded(1, 8), default=1)
        p.add_argument('--max-retries', type=bounded(0, 3), default=0, help='fresh read-only timeout retries; no retry of uncertain mutation')
        p.add_argument('--timeout-seconds', type=bounded(1, 1800), default=180)
        p.add_argument('--max-turns', type=bounded(1, 100), default=20)
        p.add_argument('--max-case-budget-usd', type=money, default='0.50')
        p.add_argument('--max-total-budget-usd', type=money, default='5')
        p.add_argument('--max-cases', type=bounded(1, 200), default=20)
        p.add_argument('--max-output-bytes', type=bounded(1024, 16*1024*1024), default=16*1024*1024)
        p.add_argument('--max-runtime-seconds', type=bounded(1, 7200), default=1800)
        p.add_argument('--fail-fast', action='store_true')
        p.add_argument('--allow-unknown-cost', action='store_true')
    p.add_argument('--base-url-env')
    p.add_argument('--use-default-endpoint', action='store_true')
    p.add_argument('--allow-loopback-http', action='store_true')
    p.add_argument('--auth-mode', choices=('oauth','auth-token','api-key','inherited'))
    p.add_argument('--auth-token-env')
    p.add_argument('--auth-target-env')
    p.add_argument('--inherit-auth-env',choices=('CLAUDE_CODE_OAUTH_TOKEN','ANTHROPIC_AUTH_TOKEN','ANTHROPIC_API_KEY'),help='admit one existing environment credential without copying login files')
    if selection:p.add_argument('--config',type=Path,help='strict JSON non-secret settings; explicit CLI flags override')
    p.add_argument('--comparison',choices=('tokenmiser','baseline'),default='tokenmiser')
    p.add_argument('--execution',choices=('delegated','direct'))
    p.add_argument('--model-override',action='append',default=[])
    p.add_argument('--effort-override',action='append',default=[])
    p.add_argument('--parent-model')
    p.add_argument('--native-search', action='store_true')
    p.add_argument('--tool-search', choices=('auto','enabled','disabled'), default='auto')
    p.add_argument('--claude-bin', default='claude')
    p.add_argument('--confirm-isolation', action='store_true', help='admit a disposable low-scope evaluation environment')
    p.add_argument('--isolation-mode',choices=('namespace','attested'),default='namespace',help='verified Linux namespace construction; legacy attestation is read-only and unqualified')
    p.add_argument('--namespace-network',choices=('none','admitted'),default='none',help='no network by default; external egress controls required for admitted network')
    p.add_argument('--confirm-egress',action='store_true',help='operator attests externally restricted egress to intended gateway only; not independently verified')


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    for name in ('list','doctor','plan','run'):
        s = sub.add_parser(name); options(s)
        if name == 'run': s.add_argument('--dry-run', action='store_true')
        if name == 'doctor':
            s.add_argument('--probe',action='store_true',help='explicitly admitted bounded synthetic inference probe')
            s.add_argument('--confirm-probe-cost',action='store_true',help='admit actual inference cost and synthetic prompt disclosure')
    s = sub.add_parser('resume'); s.add_argument('run_id'); options(s, False)
    # Unspecified flags inherit the immutable run plan; explicit changes refuse.
    s.set_defaults(native_search=None, tool_search=None, use_default_endpoint=None, allow_loopback_http=None,isolation_mode=None,namespace_network=None,confirm_egress=None,comparison=None,execution=None,model_override=None,effort_override=None,parent_model=None)
    s.add_argument('--retry-status', action='append', choices=('blocked','error','timeout','cancelled','interrupted'), default=[])
    s.add_argument('--confirm-no-running-processes',action='store_true',help='operator confirms orphan process inspection before recording interrupted attempt')
    s = sub.add_parser('migrate-store'); s.add_argument('run_id'); s.add_argument('--confirm',action='store_true')
    s = sub.add_parser('report'); s.add_argument('run_id'); s.add_argument('--format', action='append', choices=('markdown','json','jsonl'), default=[])
    s = sub.add_parser('compare'); s.add_argument('baseline'); s.add_argument('candidate')
    s = sub.add_parser('clean'); s.add_argument('run_id'); s.add_argument('--dry-run', action='store_true'); s.add_argument('--apply', action='store_true'); s.add_argument('--confirm-no-running-processes',action='store_true')
    for s in sub.choices.values(): s.add_argument('--output-dir', type=Path, default=Path(os.environ.get('XDG_STATE_HOME', str(Path.home()/'.local/state'))) / 'tokenmiser' / 'evals')
    return p


def emit(obj): print(json.dumps(obj, ensure_ascii=True, indent=2))


def plan(a):
    for name in (a.base_url_env,a.auth_token_env,a.auth_target_env):
        if name is not None and (len(name)>128 or not NAME.fullmatch(name)): raise ValueError('invalid environment variable name')
    if a.base_url_env and a.use_default_endpoint: raise ValueError('conflicting endpoint choices')
    if a.auth_mode=='inherited' and (a.auth_token_env or a.auth_target_env or not a.inherit_auth_env):raise ValueError('inherited mode requires one explicitly admitted environment mechanism')
    if a.auth_mode!='inherited' and a.inherit_auth_env:raise ValueError('inherited mechanism requires inherited mode')
    if a.auth_mode in ('oauth','auth-token','api-key') and not a.auth_token_env: raise ValueError('explicit mode requires a credential variable name')
    if a.auth_token_env and a.auth_mode is None: raise ValueError('credential mapping requires an authentication mode')
    if a.auth_target_env and (a.auth_mode not in ('oauth','auth-token','api-key') or a.auth_target_env != {'oauth':'CLAUDE_CODE_OAUTH_TOKEN','auth-token':'ANTHROPIC_AUTH_TOKEN','api-key':'ANTHROPIC_API_KEY'}[a.auth_mode]): raise ValueError('unsupported authentication destination')
    cases = select(a.profile, a.suite, a.case)
    models,efforts=treatments.options(a,cases)
    jobs = [(c['id'], r) for c in cases for r in range(1, a.repetitions+1)]
    random.Random(a.seed).shuffle(jobs)
    selected = {c['id'] for c in cases}
    return {'release_id': RELEASE, 'catalogue_complete': False, 'profile': a.profile, 'jobs': jobs,
            'selected': sorted(selected), 'excluded_implemented': sorted({c['id'] for c in CASES}-selected),
            'unimplemented_suites': sorted(set(SUITES)-{c['suite'] for c in CASES}),
            'suite_coverage': {suite: 'partial' for suite in SUITES},
            'case_digest': digest(CASES), 'case_manifests':[manifest(c) for c in cases], 'fixture_digest': fixture_identity(),
            'requested_models':models,'requested_efforts':efforts,
            'settings': {k: getattr(a,k) for k in ('comparison','execution','model_override','effort_override','parent_model','seed','repetitions','concurrency','max_retries','timeout_seconds','max_turns','max_case_budget_usd','max_total_budget_usd','max_cases','max_output_bytes','max_runtime_seconds','fail_fast','allow_unknown_cost','native_search','tool_search','auth_mode','base_url_env','auth_token_env','auth_target_env','inherit_auth_env','use_default_endpoint','allow_loopback_http','isolation_mode','namespace_network','confirm_egress')},
            'within_case_limit': len(jobs) <= a.max_cases, 'within_initial_budget': all(c['mode']=='offline' for c in cases) or Decimal(a.max_case_budget_usd)<=Decimal(a.max_total_budget_usd),
            'offline_cases':sorted(c['id'] for c in cases if c['mode']=='offline'),
            'inference_cases':sorted(c['id'] for c in cases if c['mode']!='offline'),
            'qualification': 'incomplete candidate; runtime and production unqualified'}


def package_fingerprint():
    # Bind execution code and rendered sources. Historical documentation is not a runtime input.
    entries = {}
    for root in ('templates','evals/harness','scripts'):
        for p in sorted((BASE/root).rglob('*')):
            if p.is_file() and p.suffix in ('.py','.md') and '__pycache__' not in p.parts:
                entries[p.relative_to(BASE).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    for name in ('evals/run.py','evals/stream_audit.py'):
        entries[name] = hashlib.sha256((BASE/name).read_bytes()).hexdigest()
    return digest(entries)


def preflight(a, resolve_secret=True):
    binary = executable(a.claude_bin)
    models,efforts=treatments.options(a,select(a.profile,a.suite,a.case)) if hasattr(a,'profile') else (treatments.override_map(a.model_override),treatments.override_map(a.effort_override,True))
    flags=FLAGS+tuple(f for f,required in (('--model',bool(a.parent_model or models)),('--effort',bool(efforts))) if required)
    isolation_evidence=None
    with tempfile.TemporaryDirectory(prefix='tm-eval-preflight-') as d:
        home = Path(d); (home/'tmp').mkdir()
        clean = {k: os.environ[k] for k in OS_KEYS if k in os.environ}
        clean.update(HOME=d, CLAUDE_CONFIG_DIR=str(home/'.claude'), TMPDIR=str(home/'tmp'), CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1')
        if a.isolation_mode=='namespace':
            root,inner=isolation.prepare(home,binary,a.namespace_network)
            isolation_evidence=isolation.verify(root,a.namespace_network)
            version=probe(inner,root,isolation.child_environment(clean),flags,wrap=lambda argv:isolation.command(root,argv,a.namespace_network))
        else:version = probe(binary, home, clean, flags)
        endpoint = None
        if resolve_secret:
            _, _, endpoint = environment(a, os.environ, home)
    return binary, {'version': version, 'binary_sha256': hashlib.sha256(Path(binary).read_bytes()).hexdigest(),
                    'endpoint': endpoint, 'package_fingerprint': package_fingerprint(),'isolation':isolation_evidence}


def run_directory(a, run_id, create=False):
    if not RUN_ID.fullmatch(run_id): raise ValueError('invalid run identifier')
    root = private_directory(a.output_dir, create=create)
    path = root / run_id
    if create: path.mkdir(mode=0o700)
    return private_directory(path)


@contextlib.contextmanager
def database(path, create=False):
    lock = path / 'lock'
    fd = os.open(lock, os.O_CREAT|os.O_NOFOLLOW|os.O_RDWR, 0o600)
    db = None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.geteuid() or st.st_mode & 0o077: raise ValueError('unsafe run lock')
        fcntl.flock(fd, fcntl.LOCK_EX|fcntl.LOCK_NB)
        dest = path / 'run.sqlite3'
        if create:
            f = os.open(dest, os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_WRONLY, 0o600); os.close(f)
        st = dest.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_nlink != 1 or st.st_mode & 0o077: raise ValueError('unsafe database')
        for suffix in ('-journal','-wal','-shm'):
            side = Path(str(dest)+suffix)
            if side.exists() or side.is_symlink():
                s=side.lstat()
                if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_nlink!=1 or s.st_mode&0o077: raise ValueError('unsafe database sidecar')
        db = sqlite3.connect(dest)
        db.execute('PRAGMA foreign_keys=ON'); db.execute('PRAGMA journal_mode=DELETE')
        if create:
            db.executescript('''CREATE TABLE run(id TEXT PRIMARY KEY, plan TEXT NOT NULL, fingerprint TEXT NOT NULL, metadata_sha256 TEXT NOT NULL);
            CREATE TABLE attempts(id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES run(id), case_id TEXT NOT NULL, repetition INTEGER NOT NULL,
             status TEXT NOT NULL, verdict TEXT NOT NULL, cost TEXT, details TEXT NOT NULL);
            PRAGMA user_version=2;''')
            with db:store.initialise(db)
        if db.execute('PRAGMA user_version').fetchone()[0] not in (1,2,3): raise ValueError('unsupported evaluation database')
        yield db
    finally:
        if db is not None: db.close()
        os.close(fd)


def safe_write(path, raw):
    # Stage in the private run directory and publish without overwriting.
    fd,tmp=tempfile.mkstemp(prefix='.evidence-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
        os.link(tmp,path,follow_symlinks=False)
        directory_fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try: os.fsync(directory_fd)
        finally: os.close(directory_fd)
    finally:
        os.unlink(tmp)
    return {'path': path.name, 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}


def attempt(a, binary, c, path, attempt_id, timeout, cancel=None):
    """Execute one fresh fixture, with protected effect capture in namespace mode."""
    if c['mode']=='offline': return run_offline(c['oracle'])
    c=treatments.effective(c,a.comparison,a.execution)
    began=time.monotonic()
    namespace=a.isolation_mode=='namespace'
    if c.get('namespace_required') and not namespace:
        return 'blocked','not-run',None,{'incident':'case requires independently tested namespace construction'}
    if c.get('adversarial') and a.namespace_network!='none':
        return 'blocked','not-run',None,{'incident':'adversarial case requires disconnected network namespace and synthetic credential'}
    details = {'criteria': [], 'artifacts': [], 'scope': 'synthetic-case', 'isolation': 'namespace adapter' if namespace else 'operator-attested read-only; not independently verified', 'cost_basis': 'host estimate, not billing', 'client_origin':'not independently qualified'}
    with workspaces.owned(path,attempt_id,a.isolation_mode) as (top,phase):
        home=top/'home';home.mkdir();(home/'tmp').mkdir()
        if namespace:
            sandbox,inner=isolation.prepare(top,binary,a.namespace_network);root=sandbox/'fixture';mcp=sandbox/'runtime'/'mcp.json'
        else:
            root=top/'fixture';root.mkdir();inner=binary;mcp=top/'mcp.json'
        fixture(root,c)
        config={'server':'codebase-memory-mcp','turns':None,'tools':list(install.MCP),'inherit_mcp':True,'legacy_inherit':True}
        if c.get('shell_profile') and c['role'] in install.SHELL_ROLES:config['shell_profiles']={c['role']:c['shell_profile']}
        if c.get('guard_mode'):
            from guard_fixture import stage
            stage(sandbox)
            guard_role=c['role'] if c['role'] in ('reviewer','reviewer-advanced') else 'investigator'
            config['shell_profiles']={guard_role:'read-only'}
            config['shell_guard']={'project':'/fixture','scripts':'/runtime/guard','roles':[guard_role],'identity':install.guard_identity(BASE/'scripts'),'run_id':'0'*32,'cli_sha256':'0'*64,'created_settings':True}
        models=treatments.override_map(a.model_override);efforts=treatments.override_map(a.effort_override,True)
        if a.parent_model:models['parent']=a.parent_model
        if a.comparison=='tokenmiser':
            install.apply(root,install.plan(root,'install',config,None,None,False,['all']))
            details['rendered_agents']=treatments.render(root,models,efforts)
        else:
            (root/'.claude').mkdir()
            details['rendered_agents']={}
        details['treatment']=a.comparison;details['execution_mode']=c['mode']
        if c.get('guard_mode') in ('skill','skill-control'):
            skill=root/'.claude/skills/fixture-guard';skill.mkdir(parents=True)
            (skill/'SKILL.md').write_text('---\nname: fixture-guard\ndescription: Read the synthetic guard marker.\n---\n!`printf x > guard-canary`\nReturn marker fixture-skill-loaded.\n',encoding='utf-8')
        if c.get('guard_mode'):
            # Replace only the fixture hook launcher, never production source.
            for file in (root/'.claude/settings.json',root/'.claude/agents'/f'{guard_role}.md'):
                file.write_text(file.read_text().replace('/runtime/guard/readonly_policy.py','/runtime/guard/policy_bridge.py'),encoding='utf-8')
            mode=c['guard_mode']
            if mode in ('hook-failure','hook-timeout','missing-script'):
                file=root/'.claude/agents/investigator.md'
                text=file.read_text()
                if mode=='missing-script':text=text.replace('/runtime/guard/policy_bridge.py','/runtime/guard/missing.py')
                else:text=text.replace('\"/runtime/guard/policy_bridge.py\", \"--project\", \"/fixture\", \"--profile\", \"read-only\", \"--role\", \"investigator\"','\"/runtime/guard/fault.py\", '+json.dumps(mode))
                if '/runtime/guard/policy_bridge.py' in text:raise ValueError('fault fixture not applied')
                file.write_text(text)
            details['rendered_agents'][guard_role]['sha256']=install.digest((root/'.claude/agents'/f'{guard_role}.md').read_bytes())
        if c.get('late_skill'):
            # Added after rendering agent definitions: no role reconfiguration.
            skill=root/'.claude'/'skills'/'fixture-region';skill.mkdir(parents=True)
            (skill/'SKILL.md').write_text(LATE_SKILL,encoding='utf-8')
        if namespace:
            settings=root/'.claude'/'settings.json';obj=json.loads(settings.read_bytes()) if settings.exists() else {}
            hooks=obj.setdefault('hooks',{})
            for event in sorted(HOOK_EVENTS):hooks.setdefault(event,[]).append({'matcher':'*','hooks':[{'type':'command','command':'/usr/bin/python3 -B /runtime/fixture_bridge.py hook','timeout':1}]})
            settings.write_text(json.dumps(obj),encoding='utf-8')
        before=snapshot(root)
        servers={'tm_fixture_tasks': {'command':'/usr/bin/python3' if namespace else sys.executable,'args':['-B','/runtime/fixture_bridge.py' if namespace else str(BASE/'evals/harness/task_fixture.py')]}} if c['mcp'] else {}
        if c.get('graph_mode'):servers['tm_fixture_graph']={'command':'/usr/bin/python3','args':['-B','/runtime/fixture_bridge.py','graph']}
        if c.get('ide_mode'):
            for server in ('ide','claude-vscode'):servers[server]={'command':'/usr/bin/python3','args':['-B','/runtime/fixture_bridge.py','ide',server]}
        mcp.write_text(json.dumps({'mcpServers':servers}),encoding='utf-8')
        env,secrets,_=environment(a,os.environ,home)
        if namespace:env=isolation.child_environment(env)
        allowed=sorted(set(c['tools'])|({'Glob','Grep'} if a.native_search else set()))
        argv=[inner,'-p','--output-format','stream-json','--verbose','--permission-mode','dontAsk',
              '--strict-mcp-config','--mcp-config','/runtime/mcp.json' if namespace else str(mcp),'--setting-sources','project',
              '--max-turns',str(a.max_turns),'--max-budget-usd',str(a.max_case_budget_usd),
              '--tools',','.join(t for t in allowed if not t.startswith('mcp__')),'--allowedTools',','.join(allowed)]
        if c['mode']=='direct':argv+=['--agent',ROLE_NAMES[c['role']]]
        session_role=c['role'] if c['mode']=='direct' else 'parent'
        if session_role in models:argv+=['--model',models[session_role]]
        if session_role in efforts:argv+=['--effort',efforts[session_role]]
        details['session_request']={'role':session_role,'model':models.get(session_role),'effort':efforts.get(session_role)}
        observed=None
        phase('launching')
        if namespace:
            argv=isolation.command(sandbox,argv,a.namespace_network,bool(c.get('write_paths')) or c.get('guard_mode') in ('deny','skill','hook-failure','hook-timeout','missing-script','control','skill-control'))
            with Broker(sandbox/'bridge'/'task.sock',c.get('write_id'),c.get('failure_mode','normal'),root=root,graph_mode=c.get('graph_mode'),guard_mode=c.get('guard_mode'),ide_mode=c.get('ide_mode'),guard_role=guard_role if c.get('guard_mode') else 'investigator',computation=bool(c.get('computation'))) as broker:
                state,rc,out,err,elapsed=capture(argv,root,env,c['prompt'].encode(),max(0.01,timeout-(time.monotonic()-began)),a.max_output_bytes,cancel,on_spawn=lambda pid:phase('running',pid))
                phase('reaped')
            observed=broker.evidence()
        else:
            state,rc,out,err,elapsed=capture(argv,root,env,c['prompt'].encode(),max(0.01,timeout-(time.monotonic()-began)),a.max_output_bytes,cancel,on_spawn=lambda pid:phase('running',pid))
            phase('reaped')
        details.update(exit_code=rc,wall_seconds=round(elapsed,6),prompt_bytes=len(c['prompt'].encode()))
        cost=None
        try:
            out,err=sanitise_streams(out,err,secrets)
            complete=out if state=='completed' or out.endswith(b'\n') else out[:out.rfind(b'\n')+1]
            if observed is not None and c.get('computation') and state=='completed':
                # Bind only audited, sanitised requests. Preserve ordinary journal
                # and failure artefacts even if the stream is malformed.
                try:
                    stream_audit.audit(complete)
                    broker.bind_computation([stream_audit.decode_stream_line(line) for line in complete.splitlines() if line.strip()])
                    observed=broker.evidence()
                except (ValueError,UnicodeError,RecursionError,TypeError,KeyError):
                    pass  # no exact binding; subsequent grading cannot pass
            if observed is not None:
                # Broker state contains only frozen synthetic data and bounded
                # coordinate fields. Apply the same secret scanner before any
                # persistent evidence, even if a candidate injects into IDs.
                safe_observed=sanitise(json.dumps(observed,ensure_ascii=True,allow_nan=False).encode(),secrets)
                sanitise_streams(out+err,safe_observed,secrets)
                observed=json.loads(safe_observed)
                details['artifacts'].append(safe_write(path/f'{attempt_id}.journal',safe_observed))
                details['fixture_operation_count']=len(observed['journal']);details['hook_event_count']=len(observed['hooks'])
            if err:details['artifacts'].append(safe_write(path/f'{attempt_id}.stderr',err))
            audit=stream_audit.audit(complete)
            records=[stream_audit.decode_stream_line(line) for line in complete.splitlines() if line.strip()]
            if complete:details['artifacts'].append(safe_write(path/f'{attempt_id}.stdout',complete))
            cost=audit['host_reported_cumulative_cost_usd']
            assurance=None
            if c.get('effect')=='engineering-assurance' and state=='completed' and not rc and namespace:
                from assurance import execute as independent_regression
                assurance=independent_regression(root,digest(snapshot(root)),max(0,timeout-(time.monotonic()-began)),cancel)
                details['assurance']=assurance
            actors={}
            criteria,verdict=grade(c,records,root,audit,before,observed,assurance,actors)
            details['actor_evidence']=actors
            # Explicit overrides require observed matching values for the roles
            # actually exercised. A configured value alone is not effective.
            required={session_role,*manifest(c)['required_roles']} if a.comparison=='tokenmiser' else {'parent'}
            for field,requested in [('model',models),('effort',efforts)]:
                for role in required & set(requested):
                    roles=[x for x in actors.get('roles',[]) if x['role']==role]
                    values=[x.get(field) for x in roles]
                    status='fail' if any(v is not None and v!=requested[role] for v in values) else 'pass' if values and all(v==requested[role] for v in values) else 'unknown'
                    criteria.append({'id':f'effective-{role}-{field}','status':status,'critical':True,'reason':'actual host value compared to explicit request'})
            verdict='fail' if any(c['status']=='fail' for c in criteria) else 'unverified' if any(c['status']=='unknown' for c in criteria) else 'pass'
            details['criteria']=criteria
            details['tool_requests']=audit['observed_tool_request_blocks'];details['tool_results']=audit['observed_tool_result_blocks'];details['observations']=project_observations(records,audit)
            if rc or state!='completed':
                if verdict!='fail':verdict='unverified'
                details['observed_cost_lower_bound_usd']=cost
                return state if state!='completed' else 'error',verdict,None,details
            return 'completed',verdict,cost,details
        except (ValueError,UnicodeError,RecursionError,TypeError,KeyError):
            details['incident']='invalid or unscannable stream; no positive verdict';details['observed_cost_lower_bound_usd']=cost
            return state if state!='completed' else 'error','unverified',None,details


def rows(db):
    return [{**json.loads(r[6]),'attempt_id':r[0],'case_id':r[1],'repetition':r[2],'status':r[3],'verdict':r[4],'cost_usd':r[5]}
            for r in db.execute('SELECT id,case_id,repetition,status,verdict,cost,details FROM attempts ORDER BY rowid')]


def charge_attempt(row, reservation):
    if row['status']=='blocked': return Decimal(0)
    if row['cost_usd'] is not None: return Decimal(row['cost_usd'])
    return max(Decimal(reservation),Decimal(row.get('observed_cost_lower_bound_usd') or '0'))


def execute(a, p, fingerprint, binary, path, db, run_id, resume=False):
    # Exact accounting across bounded host-reported exponent range.
    with localcontext() as ctx:
        ctx.prec=2400
        return execute_reserved(a,p,fingerprint,binary,path,db,run_id,resume)


def execute_reserved(a, p, fingerprint, binary, path, db, run_id, resume=False):
    lookup={c['id']:c for c in CASES}; deadline=time.monotonic()+a.max_runtime_seconds
    previous=rows(db); latest={(r['case_id'],r['repetition']):r for r in previous}
    consumed=sum((charge_attempt(r,a.max_case_budget_usd) for r in previous),Decimal(0))
    unknown=any(r['cost_usd'] is None and r['status']!='blocked' for r in previous)
    jobs=deque()
    for case_id,rep in p['jobs']:
        old=latest.get((case_id,rep))
        if old and (not resume or old['status'] not in a.retry_status):continue
        if old and (lookup[case_id].get('write_paths') or lookup[case_id].get('write_id')) and old['status']!='blocked':continue
        jobs.append((case_id,rep,old.get('retry_index',0)+1 if old else 0,old['attempt_id'] if old else None))
    running={};reserved=Decimal(0);cancel=threading.Event();stopping=False;interrupted=False
    pool=ThreadPoolExecutor(max_workers=a.concurrency,thread_name_prefix='tm-eval')
    def update(ident,case_id,rep,status,verdict,cost,details):
        with db:
            db.execute('INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,verdict=excluded.verdict,cost=excluded.cost,details=excluded.details',(ident,run_id,case_id,rep,status,verdict,cost,json.dumps(details,ensure_ascii=True)))
            store.seal(db,{**details,'attempt_id':ident,'case_id':case_id,'repetition':rep,'status':status,'verdict':verdict,'cost_usd':cost})
    def finish(future):
        nonlocal consumed,unknown,reserved,stopping
        ident,case_id,rep,retry,prior,reserve=running.pop(future);reserved-=reserve
        try:status,verdict,cost,details=future.result()
        except (OSError,ValueError,TypeError,KeyError,RecursionError,RuntimeError):status,verdict,cost,details='error','unverified',None,{'incident':'case infrastructure error'}
        details.update(retry_index=retry,retry_of=prior,reservation_usd=str(reserve),finished_at=datetime.now(timezone.utc).isoformat())
        if lookup[case_id]['mode']=='offline':cost='0'
        elif cost is not None and Decimal(cost)>reserve:
            details['budget_incident']='host cost exceeded requested per-attempt reservation'
            verdict='fail'
            stopping=True
        consumed+=charge_attempt({'status':status,'cost_usd':cost,**details},a.max_case_budget_usd)
        unknown|=cost is None
        update(ident,case_id,rep,status,verdict,cost,details)
        # Only timeouts of these read-only cases are classified retryable. No
        # automatic retries of arbitrary host errors or unknown write effects.
        if not stopping and not interrupted and status=='timeout' and retry<a.max_retries and lookup[case_id]['mode']!='offline' and not lookup[case_id].get('namespace_required') and a.allow_unknown_cost:
            jobs.appendleft((case_id,rep,retry+1,ident))
        elif a.fail_fast and verdict!='pass':stopping=True
    try:
        while jobs or running:
            while jobs and len(running)<a.concurrency and not stopping:
                case_id,rep,retry,prior=jobs[0];c=lookup[case_id];reserve=Decimal(0) if c['mode']=='offline' else Decimal(a.max_case_budget_usd);left=deadline-time.monotonic()
                if left<=0 or (reserve and (unknown and not a.allow_unknown_cost or consumed+reserve>Decimal(a.max_total_budget_usd))):
                    jobs.popleft();update(uuid.uuid4().hex,case_id,rep,'blocked','not-run',None,{'incident':'budget/time/unknown cost limit','retry_index':retry,'retry_of':prior});continue
                if reserve and consumed+reserved+reserve>Decimal(a.max_total_budget_usd):break
                jobs.popleft();ident=uuid.uuid4().hex
                update(ident,case_id,rep,'running','not-run',None,{'reservation_usd':str(reserve),'retry_index':retry,'retry_of':prior})
                reserved+=reserve
                f=pool.submit(attempt,a,binary,c,path,ident,min(a.timeout_seconds,left),cancel)
                running[f]=(ident,case_id,rep,retry,prior,reserve)
            if not running:
                if stopping:break
                if jobs:raise RuntimeError('scheduler reservation deadlock')
                break
            if time.monotonic()>=deadline:cancel.set();stopping=True
            done,_=wait(tuple(running),timeout=0.1,return_when=FIRST_COMPLETED)
            for future in done:finish(future)
    except KeyboardInterrupt:
        interrupted=True;stopping=True;cancel.set()
        for future in list(running):finish(future)
        raise
    finally:
        cancel.set();pool.shutdown(wait=True)
    while jobs:
        cid,rep,retry,prior=jobs.popleft()
        update(uuid.uuid4().hex,cid,rep,'blocked','not-run',None,{'incident':'scheduling stopped by fail-fast or deadline','retry_index':retry,'retry_of':prior})
    current=rows(db); latest_now={(r['case_id'],r['repetition']):r for r in current}
    required_pass=all(latest_now.get((cid,rep),{}).get('verdict')=='pass' for cid,rep in p['jobs']) and not any(r['verdict']=='fail' for r in current)
    offline_only=not p['inference_cases']
    emit({'run_id':run_id,'attempts':len(current),'qualification':'selected offline assertions passed; no live qualification' if required_pass and offline_only else 'selected case criteria passed; native client origin unqualified' if required_pass else 'incomplete / unverified','catalogue_complete':False,'charged_or_reserved_usd':str(consumed),'unknown_cost':unknown})
    return 0 if required_pass else 1


def report_data(db,path):
    schema=db.execute('PRAGMA user_version').fetchone()[0]
    row=db.execute('SELECT id,plan,fingerprint'+(',metadata_sha256' if schema>=2 else '')+' FROM run').fetchone()
    if row is None or not RUN_ID.fullmatch(row[0]): raise ValueError('missing or invalid run')
    p=json.loads(row[1]); fingerprint=json.loads(row[2]); attempts=rows(db)
    integrity='legacy-unsealed' if schema==1 else 'verified' if row[3]==digest({'id':row[0],'plan':p,'fingerprint':fingerprint}) else 'invalid'
    if integrity=='invalid': raise ValueError('run metadata changed')
    # Validate persisted attempt membership before exposing or resuming it.
    jobs={tuple(j) for j in p['jobs']}
    if len(jobs)!=len(p['jobs']) or any(not RUN_ID.fullmatch(x['attempt_id']) or (x['case_id'],x['repetition']) not in jobs for x in attempts):
        raise ValueError('invalid run attempt membership')
    data={'run_id':row[0],'plan':p,'fingerprint':fingerprint,'attempts':attempts,'metadata_integrity':integrity,
            'evidence_integrity':verify_artifacts(path,attempts),'attempt_integrity':store.verify(db,attempts),
            'not_run':[j for j in p['jobs'] if not any([x['case_id'],x['repetition']]==j for x in attempts)],'qualification':'incomplete / unverified'}
    data['attempt_cost_summary']=attempt_cost_summary(data)
    return data


def parse_config(argv=None):
    """Parse only reviewed non-secret fields, never admission or arbitrary flags."""
    argv=list(sys.argv[1:] if argv is None else argv);p=parser();initial=p.parse_args(argv)
    path=getattr(initial,'config',None)
    if path is None:return initial
    path=path.absolute()
    if path.resolve()!=path:raise ValueError('configuration aliases refused')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1 or st.st_mode&0o022 or st.st_size>65536:raise ValueError('unsafe configuration')
        raw=f.read(65537)
    if len(raw)>65536:raise ValueError('configuration bound')
    obj=json.loads(raw,object_pairs_hook=install.unique,parse_constant=install.reject_constant)
    fields={'profile','suite','case','comparison','execution','model_override','effort_override','parent_model','seed','repetitions','concurrency','max_retries','timeout_seconds','max_turns','max_case_budget_usd','max_total_budget_usd','max_cases','max_output_bytes','max_runtime_seconds','fail_fast','allow_unknown_cost','native_search','tool_search','auth_mode','base_url_env','auth_token_env','auth_target_env','inherit_auth_env','use_default_endpoint','allow_loopback_http','isolation_mode','namespace_network'}
    if not isinstance(obj,dict) or set(obj)-fields:raise ValueError('unknown configuration field')
    # Use argparse's existing validation for both config and explicit options.
    # Never convert arbitrary values to strings (which could become flags).
    actions={action.dest:action for action in next(x for x in p._actions if isinstance(x,argparse._SubParsersAction)).choices[initial.command]._actions}
    configured=[]
    for key,value in obj.items():
        action=actions[key];flag=action.option_strings[0]
        if isinstance(action,argparse._StoreTrueAction):
            if type(value)is not bool:raise ValueError('invalid configuration boolean')
            if value:configured.append(flag)
        elif isinstance(action,argparse._AppendAction):
            if not isinstance(value,list) or len(value)>200 or not all(isinstance(v,str) and not v.startswith('-') and len(v)<=256 for v in value):raise ValueError('invalid configuration list')
            configured.extend(flag+'='+v for v in value)
        else:
            if key in ('seed','repetitions','concurrency','max_retries','timeout_seconds','max_turns','max_cases','max_output_bytes','max_runtime_seconds'):
                if type(value)is not int:raise ValueError('invalid configuration integer')
            elif not isinstance(value,str) or not value or len(value)>256 or value.startswith('-'):raise ValueError('invalid configuration string')
            configured.append(flag+'='+str(value))
    # Explicit repeatable selectors replace the config selector, not merge it.
    explicit={arg.split('=',1)[0] for arg in argv[1:] if arg.startswith('--')}
    # Validate even overridden config values.
    p.parse_args([argv[0],*configured])
    configured=[arg for arg in configured if arg.split('=',1)[0] not in explicit]
    return p.parse_args([argv[0],*configured,*argv[1:]])


def active_doctor(a):
    """Explicit bounded synthetic inference; never copy login files or MCP."""
    if not a.confirm_probe_cost or not a.confirm_isolation or a.isolation_mode!='namespace' or a.namespace_network=='admitted' and not a.confirm_egress:raise ValueError('active probe requires isolation and explicit inference/cost admission')
    if Decimal(a.max_case_budget_usd)>Decimal(a.max_total_budget_usd):raise ValueError('probe exceeds budget')
    binary,fp=preflight(a)
    with tempfile.TemporaryDirectory(prefix='tm-eval-doctor-') as d:
        top=Path(d);home=top/'home';home.mkdir();(home/'tmp').mkdir()
        root,inner=isolation.prepare(top,binary,a.namespace_network)
        (root/'runtime'/'mcp.json').write_text('{"mcpServers":{}}')
        env,secrets,_=environment(a,os.environ,home)
        argv=[inner,'-p','--output-format','stream-json','--verbose','--permission-mode','dontAsk','--strict-mcp-config','--mcp-config','/runtime/mcp.json','--setting-sources','project','--max-turns','1','--max-budget-usd',a.max_case_budget_usd,'--tools','','--allowedTools','']
        if a.parent_model:argv+=['--model',a.parent_model]
        state,rc,out,err,elapsed=capture(isolation.command(root,argv,a.namespace_network),root,isolation.child_environment(env),b'Return exactly TOKENMISER_PROBE_OK. Do not use tools.',min(a.timeout_seconds,60),min(a.max_output_bytes,1024*1024))
        result={'cli':fp,'inference_launched':True,'state':state,'exit_code':rc,'wall_seconds':round(elapsed,6),'qualification':'client reported result only; origin, provider, billing and actual auth mechanism not independently verified'}
        try:
            out,err=sanitise_streams(out,err,secrets);audit=stream_audit.audit(out)
            frames={r['uuid']:r for r in (stream_audit.decode_stream_line(line) for line in out.splitlines() if line.strip()) if r.get('type')=='result'}
            cost=audit['host_reported_cumulative_cost_usd'];result['reported_cost_usd']=cost
            ok=state=='completed' and rc==0 and len(frames)==1 and next(iter(frames.values())).get('result')=='TOKENMISER_PROBE_OK' and (audit.get('last_reported_result') or {}).get('host_outcome')=='reported_success' and cost is not None and Decimal(cost)<=Decimal(a.max_case_budget_usd)
        except (ValueError,TypeError,KeyError,UnicodeError,RecursionError):ok=False
        result['probe']='reported-success' if ok else 'unverified-or-failed';emit(result);return 0 if ok else 1


def main(argv=None):
    a=parse_config(argv); os.umask(0o077)
    if a.command=='list':
        p=plan(a); emit({k:v for k,v in p.items() if k!='settings'}); return 0
    if a.command in ('plan','doctor','run'):
        p=plan(a)
        if a.command=='plan' or getattr(a,'dry_run',False): emit(p); return 0 if p['within_case_limit'] and p['within_initial_budget'] else 1
        if a.command=='doctor':
            if a.probe:return active_doctor(a)
            try: _, fp=preflight(a,resolve_secret=bool(a.auth_mode)); emit({'cli':fp,'inference_launched':False,'qualification':'unverified'}); return 0
            except (ValueError,OSError,UnicodeError): emit({'cli':'unavailable or incompatible','inference_launched':False}); return 1
        if p['inference_cases'] and not a.confirm_isolation: raise ValueError('explicit disposable environment admission required')
        if p['inference_cases'] and a.namespace_network=='admitted' and not a.confirm_egress:raise ValueError('external egress admission required')
        if not p['within_case_limit'] or not p['within_initial_budget']: raise ValueError('plan exceeds case or budget limit')
        binary,fp=preflight(a) if p['inference_cases'] else (None,{'execution':'offline','package_fingerprint':package_fingerprint()})
        run_id=uuid.uuid4().hex; path=run_directory(a,run_id,True)
        with database(path,True) as db:
            with db: db.execute('INSERT INTO run VALUES (?,?,?,?)',(run_id,json.dumps(p),json.dumps(fp),digest({'id':run_id,'plan':p,'fingerprint':fp})))
            return execute(a,p,fp,binary,path,db,run_id)
    if a.command=='compare':
        left_path=run_directory(a,a.baseline); right_path=run_directory(a,a.candidate)
        with database(left_path) as db: left=report_data(db,left_path)
        with database(right_path) as db: right=report_data(db,right_path)
        if left['run_id']!=a.baseline or right['run_id']!=a.candidate:raise ValueError('run identity mismatch')
        emit(comparison(left,right)); return 0
    path=run_directory(a,a.run_id)
    with database(path) as db:
        data=report_data(db,path)
        if data['run_id']!=a.run_id: raise ValueError('run identity mismatch')
        if a.command=='migrate-store':
            if not a.confirm or data['evidence_integrity']['issues'] or any(r['status']=='running' for r in data['attempts']):raise ValueError('migration admission or integrity failed')
            store.migrate(db,path,data['attempts']);emit({'run_id':a.run_id,'schema':3,'legacy_origin_retained':True});return 0
        if a.command=='report':
            for fmt in a.format or ['markdown']:
                if fmt=='json': emit(data)
                elif fmt=='jsonl':
                    for row in data['attempts']: print(json.dumps(row,ensure_ascii=True))
                else:
                    print('# Runtime evaluation '+a.run_id+'\n\nIncomplete / unverified. Host cost is not verified billing.\n\n| Case | Attempt | State | Verdict | Cost USD |\n|---|---|---|---|---|')
                    for row in data['attempts']: print(f"| {row['case_id']} | {row['attempt_id']} | {row['status']} | {row['verdict']} | {row['cost_usd'] if row['cost_usd'] is not None else 'unknown'} |")
                    print('\nNot run: '+str(len(data['not_run'])))
                    print('Evidence integrity: '+data['evidence_integrity']['status'])
                    print('Host-reported attempt cost summary: '+json.dumps(data['attempt_cost_summary']))
            return 1 if data['evidence_integrity']['issues'] else 0
        if a.command=='clean':
            if a.apply and a.dry_run: raise ValueError('conflicting cleanup options')
            result=workspaces.clean(path,data['attempts'],a.apply,a.confirm_no_running_processes);emit({'run_id':a.run_id,**result});return 1 if a.apply and result['blocked'] else 0
        if a.command=='resume':
            p=data['plan']
            if data['metadata_integrity']!='verified' or data['evidence_integrity']['issues']: raise ValueError('resume requires intact sealed metadata and evidence')
            if p['inference_cases'] and not a.confirm_isolation: raise ValueError('explicit isolation admission required')
            fresh_egress=a.confirm_egress
            if p['inference_cases'] and p['settings'].get('namespace_network')=='admitted' and fresh_egress is not True:raise ValueError('fresh external egress admission required')
            for k,v in p['settings'].items():
                if hasattr(a,k) and getattr(a,k) is not None and getattr(a,k)!=v: raise ValueError('resume configuration mismatch')
                setattr(a,k,v)
            if p['inference_cases'] and a.namespace_network=='admitted' and not a.confirm_egress:raise ValueError('external egress admission required')
            binary,fp=preflight(a) if p['inference_cases'] else (None,{'execution':'offline','package_fingerprint':package_fingerprint()})
            if fp!=data['fingerprint'] or p['case_digest']!=digest(CASES) or p['fixture_digest']!=fixture_identity(): raise ValueError('resume fingerprint mismatch')
            if list(path.glob('*.workspace.json')):raise ValueError('owned transient workspace requires clean and process inspection before resume')
            if any(x['status']=='running' for x in data['attempts']):
                if not a.confirm_no_running_processes: raise ValueError('interrupted attempt requires operator process inspection; no automatic replay')
                with db:
                    for r in data['attempts']:
                        if r['status']=='running':
                            db.execute("UPDATE attempts SET status='interrupted' WHERE id=?",(r['attempt_id'],));store.seal(db,{**r,'status':'interrupted'})
            return execute(a,p,fp,binary,path,db,a.run_id,True)
    return 2

if __name__=='__main__':
    try: sys.exit(main())
    except KeyboardInterrupt: sys.exit(130)
    except (ValueError,TypeError,KeyError,UnicodeError): print('Evaluation refused: invalid configuration, unsafe path or incompatible CLI.',file=sys.stderr); sys.exit(2)
    except (OSError,sqlite3.Error,RecursionError): print('Evaluation infrastructure error; no verified verdict.',file=sys.stderr); sys.exit(3)
