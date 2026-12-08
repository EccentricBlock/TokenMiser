#!/usr/bin/env python3
"""Inspect owned specialist declarations; never launch Claude or change settings."""
import argparse
import json
import re
from pathlib import Path
import sys

import install


def status(target):
    if target.is_symlink():
        raise ValueError('Symlink target refused')
    root = target.resolve(strict=True)
    if not root.is_dir() or root in (Path.home().resolve(), Path(root.anchor)):
        raise ValueError('Expected physical harness directory')
    with install.workspace_lock(root):
        raw, owned = install.state(root)
        if not owned:
            return {'installed': False, 'runtime_status': 'not-run', 'agents': []}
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
                warnings.append('legacy-pool: native search and other effective tools unverified')
            elif 'mcp__*' in policy['tools']:
                warnings.append('global MCP selector: validate against target client')
            if 'Bash' in install.NATIVE[role]:
                warnings.append('Linux may omit Glob/Grep with Bash; verify authorised search alternative')
            if 'Agent' in install.NATIVE[role]:
                warnings.append('nested Agent/depth and effective child identity require validation')
            front = desired[rel].decode('utf-8').split('---', 2)[1]
            declared = dict(re.findall(r'^(model|effort|maxTurns|permissionMode): (.+)$', front, re.M))
            agents.append({'declared_configuration': declared, 'definition': Path(rel).stem, 'declared_policy': policy,
                           'requested_native': [t for t in install.NATIVE[role] if t in policy.get('tools', [])],
                           'native_expectation': list(install.NATIVE[role]),
                           'skill_identity_policy': 'unrestricted-on-demand',
                           'file_status': 'missing-or-pending' if rel in pending else 'owned-bytes-match',
                           'effective_tools': 'unknown', 'effective_model_effort_mode': 'unknown',
                           'runtime_warnings': warnings})
        return {'installed': True, 'version': install.VERSION, 'static_status': 'pending' if pending else 'match',
                'pending_files': pending, 'agents': agents, 'runtime_status': 'not-run',
                'permission_changes': False, 'runtime_readiness_established': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status',))
    parser.add_argument('--target', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = status(args.target)
        print(json.dumps(report, indent=2))
        return 0 if report['installed'] and report.get('static_status') == 'match' else 1
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        print('Capability status refused: invalid, unsafe or conflicting installation; run owning installer check.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
