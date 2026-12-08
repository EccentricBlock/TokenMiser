#!/usr/bin/env python3
"""Inspect owned specialist declarations; never launch Claude or change settings."""
import argparse
import json
import re
from pathlib import Path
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


def status(target, registered=None, required_task=None, discover_project=False):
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
        agents = []
        for rel, template in install.FILES.items():
            if rel not in owned['files'] or not rel.startswith('.claude/agents/'):
                continue
            policy = install.tool_policy(rel, config)
            role = install.role_name(rel)
            warnings = []
            if 'disallowedTools' in policy:
                warnings.append('Host-inherited pool: native search and effective tools unverified; no TokenMiser server allowlist')
            elif 'mcp__*' in policy['tools']:
                warnings.append('global MCP selector: validate against target client')
            if 'Bash' in install.NATIVE[role]:
                warnings.append('Linux may omit Glob/Grep with Bash; verify authorised search alternative')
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
                warning = install.task_mcp_warning(config)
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
                    warnings.append('Required task backend absent from direct MCP selection; configure exact registered names and restart')
            front = desired[rel].decode('utf-8').split('---', 2)[1]
            declared = dict(re.findall(r'^(model|effort|maxTurns|permissionMode): (.+)$', front, re.M))
            agents.append({'declared_configuration': declared, 'definition': Path(rel).stem, 'declared_policy': policy, 'mcp_selection': selection,
                           'requested_native': [t for t in install.NATIVE[role] if t in policy.get('tools', [])],
                           'native_expectation': list(install.NATIVE[role]),
                           'skill_identity_policy': 'unrestricted-on-demand',
                           'skill_request': 'inherited' if 'disallowedTools' in policy else 'explicit',
                           'file_status': 'missing-or-pending' if rel in pending else 'owned-bytes-match',
                           'effective_tools': 'unknown', 'effective_model_effort_mode': 'unknown',
                           'runtime_warnings': warnings})
        task = next((a['mcp_selection'] for a in agents if a['definition'] == 'task-clerk'), None)
        task_status = ('not-assessed' if required_task is None else
                       task['required_task_selection_status'] if task else 'task-clerk-not-installed')
        return {'installed': True, 'version': install.VERSION, 'static_status': 'pending' if pending else 'match',
                'pending_files': pending, 'agents': agents, 'runtime_status': 'not-run',
                'release': install.RELEASE, 'mcp_registration_evidence': registration_evidence,
                'required_task_servers': required_task, 'required_task_selection_status': task_status,
                'restart_required_after_configuration_change': True,
                'permission_changes': False, 'runtime_readiness_established': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'discover'))
    parser.add_argument('--target', type=Path, required=True)
    parser.add_argument('--registered-mcp-servers', nargs='*', help='Exact registration names supplied by operator after inspecting the target client; no inferred completeness')
    parser.add_argument('--required-task-servers', nargs='+', help='Exact operator-declared required task backend registrations')
    parser.add_argument('--discover-project-mcp', action='store_true', help='Explicitly inspect project .mcp.json declarations; not host runtime discovery')
    args = parser.parse_args(argv)
    try:
        if args.action == 'discover':
            if args.registered_mcp_servers is not None or args.required_task_servers is not None:
                raise ValueError('Use status for inventory comparison')
            report = project_registrations(physical_root(args.target))
            print(json.dumps(report, indent=2))
            return 0
        report = status(args.target, args.registered_mcp_servers, args.required_task_servers, args.discover_project_mcp)
        print(json.dumps(report, indent=2))
        return 0 if (report['installed'] and report.get('static_status') == 'match' and
                     report.get('required_task_selection_status') in ('not-assessed', 'declared-only', 'inherited-policy')) else 1
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        print('Capability status refused: invalid, unsafe or conflicting installation; run owning installer check.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
