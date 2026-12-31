#!/usr/bin/env python3
"""Inspect owned specialist declarations; never launch Claude or change settings."""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys

import install


def physical_root(target):
    if target.is_symlink():
        raise ValueError('Symlink target refused')
    root = target.resolve(strict=True)
    if not root.is_dir() or root in (Path.home().resolve(), Path(root.anchor)):
        raise ValueError('Expected physical harness directory')
    return root


def project_registrations(root):
    """Explicit project declaration inspection, no connection or credential output."""
    raw = install.read(root, ".mcp.json")
    if raw is None:
        return {"source": "project-.mcp.json", "present": False, "names": [], "complete_host_inventory": False}
    obj = json.loads(raw, object_pairs_hook=install.unique, parse_constant=install.reject_constant)
    if not isinstance(obj, dict) or not isinstance(obj.get("mcpServers"), dict):
        raise ValueError("Expected project MCP server mapping")
    names = list(obj["mcpServers"])
    install.validate_server_names(names, allow_empty=True)
    if any(not isinstance(v, dict) for v in obj["mcpServers"].values()):
        raise ValueError("Invalid project MCP declaration")
    return {"source": "project-.mcp.json", "present": True, "names": names, "complete_host_inventory": False}


# High-signal advisory hints only. Instruction semantics and actual loading are
# not established by text matching. Keep payloads out of the status report.
ROUTING_HINTS = {
    'possible-direct-task-routing': re.compile(r'\b(?:use|call|invoke|query|fetch|update|search)\b.{0,100}\b(?:linear|task backend|task system|task-system|beads)\b.{0,100}\b(?:directly|yourself|without delegat)', re.I),
    'possible-delegation-suppression': re.compile(r'\b(?:never|do not|don.t|avoid)\s+(?:use\s+)?(?:delegat\w*|sub.?agents?|specialists?)\b', re.I),
    'possible-direct-implementation': re.compile(r'\b(?:implement|write|edit|fix|test)\b.{0,100}\b(?:yourself|without delegat|in the main thread)\b', re.I),
}


def routing_sources(root, owned):
    """Bounded physical project instruction inventory, not a host loader."""
    paths = ['CLAUDE.md', 'AGENTS.md', '.claude/CLAUDE.md']
    rules = install.resolve_path(root, '.claude/rules', directory=True)
    omitted = []
    if rules.is_dir():
        count = 0
        for folder, dirs, files in os.walk(rules, followlinks=False):
            dirs.sort(); files.sort()
            count += len(dirs)
            if count > 128:
                raise ValueError('Too many project rule entries for routing inventory')
            physical = Path(folder)
            for name in list(dirs):
                if (physical/name).is_symlink():
                    dirs.remove(name); omitted.append('symbolic-rule-directory')
            for name in files:
                count += 1
                if count > 128:
                    raise ValueError('Too many project rule entries for routing inventory')
                if name.endswith('.md'):
                    paths.append((physical/name).relative_to(root).as_posix())
    result = []
    total = 0
    for rel in paths:
        try:
            path = install.safe(root, rel)
            try:
                st = path.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(st.st_mode) or st.st_size > 256*1024:
                omitted.append('unsafe-or-oversized-instruction-file'); continue
            data = install.read(root, rel)
            if data is None:
                omitted.append('instruction-disappeared'); continue
            total += len(data)
            if total > 4*1024*1024:
                raise ValueError('Routing inventory byte bound exceeded')
            if len(data) > 256*1024:
                omitted.append('oversized-instruction-file'); continue
            decoded = data.decode('utf-8')
        except (OSError, ValueError, UnicodeError):
            omitted.append('unreadable-or-unsafe-instruction-file'); continue
        managed = bool(owned and (rel == install.RULE and not owned.get('agents_md')
                                  or rel == install.AGENTS_MD and owned.get('agents_md')))
        inspect = decoded
        if managed and rel == install.RULE:
            inspect = ''
        elif managed:
            # The owned block is validated by plan; retain line numbering.
            start = inspect.find(install.BEGIN.decode()); end = inspect.find(install.END.decode(), start)
            if start >= 0 and end >= start:
                end += len(install.END)
                inspect = inspect[:start] + ''.join('\n' if c == '\n' else ' ' for c in inspect[start:end]) + inspect[end:]
        hints = []
        for number, line in enumerate(inspect.splitlines(), 1):
            for code, pattern in ROUTING_HINTS.items():
                if pattern.search(line):
                    hints.append({'line': number, 'category': code})
                    if len(hints) > 256:
                        raise ValueError('Too many routing hints')
        result.append({'path': rel, 'sha256': install.digest(data), 'contains_managed_policy': managed,
                       'potential_conflict_hints': hints, 'loaded_by_host': 'unknown'})
    return {'scope': 'physical-project-instructions-only', 'files': result, 'omissions': sorted(set(omitted)),
            'actual_loaded_policy': 'unknown', 'semantic_conflicts_established': False,
            'limitations': ['User/ancestor instructions, imports, conditional rules, other clients and active prompt context are not resolved.',
                            'Hints may be false positives or false negatives; inspect original lines locally. No hints does not establish consistency.']}


def status(target, registered=None, required_task=None, discover_project=False, inspect_routing=False):
    root = physical_root(target)
    if registered is not None:
        install.validate_server_names(registered, allow_empty=True)
    if required_task is not None:
        install.validate_server_names(required_task)
    with install.workspace_lock(root):
        registration_evidence = {"operator_supplied_names": registered,
                                 "project_declarations": project_registrations(root) if discover_project else None,
                                 "effective_registration_status": "unknown"}
        raw, owned = install.state(root)
        if not owned:
            return {'installed': False, 'runtime_status': 'not-run', 'agents': [], 'mcp_registration_evidence': registration_evidence, 'required_task_servers': required_task, 'runtime_readiness_established': False}
        config = owned['config']
        changes = install.plan(root, 'check', config, raw, owned)
        # plan verifies modified/unowned/conflicting files, but missing files
        # appear as pending changes. Do not turn those into declared readiness.
        pending = [p for p, before, after in changes if before != after]
        desired = {p: after for p, before, after in changes}
        guard=config.get('shell_guard')
        guard_status={'status':'not-activated'}
        if guard:
            import hashlib
            import shutil
            import stat
            reasons=[]
            try:
                if guard['project']!=str(root) or guard['scripts']!=str(install.BASE/'scripts') or guard['identity']!=install.guard_identity(install.BASE/'scripts'):
                    reasons.append('policy-binding-drift')
            except (OSError,ValueError):reasons.append('policy-unavailable')
            try:
                cli=shutil.which('claude')
                if not cli:reasons.append('cli-unavailable')
                else:
                    binary=Path(cli).resolve(strict=True); st=binary.stat()
                    if not stat.S_ISREG(st.st_mode) or st.st_size>512*1024*1024 or st.st_mode&0o022:reasons.append('cli-identity-unverified')
                    else:
                        h=hashlib.sha256()
                        with binary.open('rb') as stream:
                            for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
                        if h.hexdigest()!=guard['cli_sha256']:reasons.append('cli-identity-drift')
            except OSError:reasons.append('cli-identity-unverified')
            guard_status={'status':'unverified' if reasons else 'configured-from-canaries','reasons':reasons,'run_id':guard['run_id'],'roles':guard['roles'],'live_readiness':False}
        agents = []
        for rel, _template in install.FILES.items():
            if rel not in owned['files'] or not rel.startswith('.claude/agents/'):
                continue
            policy = install.tool_policy(rel, config)
            role = install.role_name(rel)
            warnings = []
            shell = install.shell_profile(rel, config)
            native = list(install.NATIVE[role])
            if shell['effective'] in ('read-only', 'inherited') and 'Bash' not in native:
                native.append('Bash')
            if 'tools' not in policy:
                warnings.append('Host-inherited pool: native search and effective tools unverified; no TokenMiser server allowlist')
            elif 'mcp__*' in policy['tools']:
                warnings.append('global MCP selector: validate against target client')
            if 'Bash' in native:
                warnings.append('Linux may omit Glob/Grep with Bash; verify authorised search alternative')
                if shell['effective']=='inherited':warnings.append('Inherited shell authority is behavioural, not filesystem confinement; host permissions still apply')
            if 'Agent' in install.NATIVE[role]:
                warnings.append('nested Agent/depth and effective child identity require validation')
            selection = install.mcp_selection(rel, config)
            explicit = selection['coverage'] == 'explicit-only'
            selection['not_in_operator_inventory'] = ([n for n in selection['servers'] if n not in registered]
                                                       if registered is not None and explicit else None)
            selection['operator_inventory_not_selected'] = ([n for n in registered if n not in selection['servers']]
                                                            if registered is not None and explicit else None)
            if selection['not_in_operator_inventory']:
                warnings.append('Selected registrations absent from supplied inventory; verify actual host registration')
            if role == 'task-clerk':
                for warning in (install.task_mcp_warning(config), install.task_shell_warning(config, owned['roles'])):
                    if warning:
                        warnings.append(warning)
                selection['required_task_servers'] = required_task
                selection['required_task_servers_not_selected'] = ([n for n in required_task if n not in selection['servers']]
                                                                   if required_task is not None and explicit else None)
                selection['required_task_servers_not_in_operator_inventory'] = ([n for n in required_task if n not in registered]
                                                                                if required_task is not None and registered is not None else None)
                selection['required_task_selection_status'] = ('not-assessed' if required_task is None else
                    'missing' if selection['required_task_servers_not_selected'] or selection['required_task_servers_not_in_operator_inventory'] else
                    'unknown' if rel in pending else
                    'inherited-policy' if selection['coverage'] == 'host-inherited' else
                    'unknown' if not explicit else 'declared-only')
                if selection['required_task_servers_not_selected']:
                    warnings.append('Required task MCP registration absent from direct MCP selection; configure exact registered names and restart')
            front = desired[rel].decode('utf-8').split('---', 2)[1]
            declared = dict(re.findall(r'^(model|effort|maxTurns|permissionMode): (.+)$', front, re.M))
            agents.append({'declared_configuration': declared, 'definition': Path(rel).stem, 'declared_policy': policy, 'mcp_selection': selection, 'shell_profile': shell,
                           'requested_native': [t for t in native if t in policy.get('tools', [])],
                           'native_expectation': native,
                           'skill_identity_policy': 'unrestricted-on-demand',
                           'skill_request': 'inherited' if 'tools' not in policy else 'explicit',
                           'file_status': 'missing-or-pending' if rel in pending else 'owned-bytes-match',
                           'effective_tools': 'unknown', 'effective_model_effort_mode': 'unknown',
                           'runtime_warnings': warnings})
        task = next((a['mcp_selection'] for a in agents if a['definition'] == 'task-clerk'), None)
        task_status = ('not-assessed' if required_task is None else
                       task['required_task_selection_status'] if task else 'task-clerk-not-installed')
        return {**({'routing_sources': routing_sources(root, owned)} if inspect_routing else {}),
                'installed': True, 'version': install.VERSION, 'static_status': 'pending' if pending else 'match',
                'pending_files': pending, 'agents': agents, 'shell_guard':guard_status, 'runtime_status': 'not-run',
                'release': install.RELEASE, 'mcp_registration_evidence': registration_evidence,
                'required_task_servers': required_task, 'required_task_selection_status': task_status,
                'restart_required_after_configuration_change': True,
                'permission_changes': False, 'runtime_readiness_established': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'discover'))
    parser.add_argument('--target', type=Path, required=True)
    parser.add_argument('--registered-mcp-servers', nargs='*', help='Exact registration names supplied by operator after inspecting the target client; no inferred completeness')
    parser.add_argument('--required-task-servers', nargs='+', help='Exact operator-declared required task MCP registrations (the Linear backend; taskmaster needs none)')
    parser.add_argument('--discover-project-mcp', action='store_true', help='Explicitly inspect project .mcp.json declarations; not host runtime discovery')
    parser.add_argument('--inspect-routing-sources', action='store_true', help='Inspect bounded project instruction files for possible routing conflicts; not actual loaded context')
    parser.add_argument('--plan-explicit-profile', action='store_true', help='Plan reviewed explicit named code and task profiles; no apply')
    parser.add_argument('--inventory-complete', action='store_true', help='Operator attests complete effective server inventory for this explicit profile')
    parser.add_argument('--inspect-mcp-scopes', action='store_true', help='Passive declared user/local/project inventory; no connection')
    parser.add_argument('--require-role', action='append', default=[])
    parser.add_argument('--require-capability', action='append', default=[])
    parser.add_argument('--observation', type=Path, help='Runtime evidence import (not yet qualified)')
    parser.add_argument('--probe-mcp', action='store_true', help='Explicit selected native stdio probe, not Claude actor proof')
    parser.add_argument('--probe-server',help='Exact reviewed native declaration name')
    parser.add_argument('--probe-binary-sha256',help='Independently reviewed executable digest')
    parser.add_argument('--probe-registration-sha256',help='Digest of independently reviewed scope, name, physical command and arguments')
    parser.add_argument('--allow-probe-network',action='store_true')
    parser.add_argument('--allow-probe-auth',action='store_true')
    parser.add_argument('--allow-probe-auto-index',action='store_true')
    parser.add_argument('--observation-scope',choices=('native','evaluation'),default='native',help='Evaluation-only gates do not certify the live target')
    args = parser.parse_args(argv)
    try:
        if args.plan_explicit_profile:
            if args.action!='status' or not args.inventory_complete or args.registered_mcp_servers is None or args.required_task_servers is None: raise ValueError('complete reviewed code/task inventory required')
            install.validate_server_names(args.registered_mcp_servers, allow_empty=True);install.validate_server_names(args.required_task_servers, allow_empty=True)
            if set(args.required_task_servers)-set(args.registered_mcp_servers):raise ValueError('task registration absent from inventory')
            root=physical_root(args.target)
            code=['--mcp-servers',*args.registered_mcp_servers] if args.registered_mcp_servers else ['--native-only']
            task=['--task-mcp-servers',*args.required_task_servers] if args.required_task_servers else ['--no-task-tools']
            print(json.dumps({'argv':[sys.executable,'-B',str(Path(install.__file__).resolve()),'install','--target',str(root),*code,*task,'--dry-run'],'inventory':'operator-attested, not independently verified','native_tools':{k:list(v) for k,v in install.NATIVE.items()},'new_registration_requires_refresh':True,'unrestricted_inheritance':False,'applied':False},indent=2));return 0
        if args.inventory_complete:raise ValueError('inventory attestation requires explicit profile planning')
        if not args.probe_mcp and any((args.probe_server,args.probe_binary_sha256,args.probe_registration_sha256,args.allow_probe_network,args.allow_probe_auth,args.allow_probe_auto_index)):raise ValueError('probe options require explicit active probe')
        if args.observation_scope=='evaluation' and not args.observation:raise ValueError('evaluation gate requires observation')
        if args.action == 'discover':
            if args.registered_mcp_servers is not None or args.required_task_servers is not None or args.inspect_routing_sources or args.inspect_mcp_scopes or args.require_role or args.require_capability or args.probe_mcp or args.observation:
                raise ValueError('Use status for inventory comparison')
            report = project_registrations(physical_root(args.target))
            print(json.dumps(report, indent=2))
            return 0
        report = status(args.target, args.registered_mcp_servers, args.required_task_servers, args.discover_project_mcp, args.inspect_routing_sources)
        if args.inspect_mcp_scopes:
            from claude_scopes import inventory
            cfg = os.environ.get('CLAUDE_CONFIG_DIR')
            report['scope_inventory'] = inventory(physical_root(args.target), Path.home().resolve(), Path(cfg).absolute() if cfg else None)
        if args.probe_mcp:
            from capability_runtime import probe
            cfg=os.environ.get('CLAUDE_CONFIG_DIR')
            report['active_probe']=probe(physical_root(args.target),Path.home().resolve(),args.probe_server,Path(cfg).absolute() if cfg else None,args.probe_binary_sha256,args.allow_probe_network,args.allow_probe_auth,args.allow_probe_auto_index,args.probe_registration_sha256)
        if args.observation:
            from capability_runtime import observed_run
            report['runtime_observation']=observed_run(args.observation,physical_root(args.target))
        if args.require_role or args.require_capability:
            roles = set(install.selected_agent_names())
            if set(args.require_role)-roles or any(not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',v) for v in args.require_capability): raise ValueError('invalid runtime requirement')
            from capability_runtime import requirements
            report['required_runtime_gates']=requirements(report.get('runtime_observation',{}),args.require_role,args.require_capability,args.observation_scope=='evaluation')
            print(json.dumps(report,indent=2));return 0 if report['required_runtime_gates']['status']=='verified-evaluation-only' else 1
        print(json.dumps(report, indent=2))
        if args.probe_mcp and report['active_probe']['connection']!='native-stdio-handshake-observed':return 1
        return 0 if (report['installed'] and report.get('static_status') == 'match' and
                     report.get('required_task_selection_status') in ('not-assessed', 'declared-only', 'inherited-policy')) else 1
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        print('Capability status refused: invalid, unsafe or conflicting installation; run owning installer check.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
