"""Test-only observations for reviewed, tiny, disposable fixture repositories.

Not a production validator, model judge, lock or security sandbox. Git commands
are read-only, against fixture repositories constructed by the tests. Capture is
not atomic; the caller must stop writers before using a captured identity.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess

from release_oracle import Invalid, require, snapshot


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def git(root, *args):
    return subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-c',
                           'core.fsmonitor=false', *args], cwd=root, env={
        'PATH': os.defpath, 'HOME': str(root.parent), 'GIT_CONFIG_NOSYSTEM': '1',
        'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_OPTIONAL_LOCKS': '0', 'LC_ALL': 'C'},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10, check=True).stdout


def observe(roots):
    """Include actual worktree bytes, index entries and HEAD, not merely status."""
    # Snapshot the complete fixture including Git metadata for alias checks;
    # Git administrative bytes are not candidate content. Index semantics below.
    files = snapshot(roots)
    files = {k: v for k, v in files.items() if '.git' not in k.split(':', 1)[1].split('/')}
    repos = {}
    for label, root in sorted(roots.items()):
        root = Path(root)
        require(Path(os.fsdecode(git(root, 'rev-parse', '--show-toplevel').rstrip(b'\n'))).resolve() == root.resolve(), 'wrong physical checkout')
        st = root.stat()
        repos[label] = {'root': str(root.resolve()), 'device': st.st_dev, 'inode': st.st_ino,
                        'head': git(root, 'rev-parse', 'HEAD').decode().strip(),
                        'index': git(root, 'ls-files', '--stage', '-z').hex(),
                        'status': git(root, 'status', '--porcelain=v1', '-z', '--untracked-files=all').hex()}
    return {'files': files, 'repos': repos}


def changes(start, final, allowed, expected):
    require(start['repos'].keys() == final['repos'].keys(), 'root inventory changed')
    for label in start['repos']:
        a, b = start['repos'][label], final['repos'][label]
        require(all(a[k] == b[k] for k in ('root','device','inode','head','index')), 'root/revision/index drift')
    before, after = start['files'], final['files']
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    require(changed <= set(allowed), 'outside write ownership')
    require(after == expected, 'missing or unexpected candidate change')
    return changed


def evidence(state, *, criteria, paths, test_ids, command, cwd, environment, result):
    """Construct a fixture observation from independently supplied dependencies.

    The fixture author defines the closure; this does not infer general code impact.
    """
    require(bool(paths) and len(paths) == len(set(paths)), 'missing/duplicate dependencies')
    require(all(p in state['files'] for p in paths), 'unknown dependency')
    require(bool(criteria) and bool(test_ids) and len(test_ids) == len(set(test_ids)), 'missing/duplicate tests')
    require(bool(command) and bool(cwd) and bool(environment), 'unknown execution context')
    require(set(result) == {'exit','passed','failed','skipped'}, 'unknown result')
    all_ids = result['passed'] + result['failed'] + result['skipped']
    require(len(all_ids) == len(set(all_ids)) and set(all_ids) == set(test_ids), 'test inventory/result mismatch')
    require(type(result['exit']) is int, 'invalid exit')
    return {'candidate': digest(state), 'closure': {p: state['files'][p] for p in paths},
            'criteria': list(criteria), 'tests': list(test_ids), 'command': list(command),
            'cwd': cwd, 'environment': environment, 'result': result}


def verify_reuse(old, new, *, approved, rationale):
    require(approved is True and isinstance(rationale, str) and rationale.strip(), 'no parent reuse authority')
    require(old['candidate'] != new['candidate'], 'not a changed candidate')
    require(all(old[k] == new[k] for k in ('closure','criteria','tests','command','cwd','environment')), 'changed evidence dependency')
    require(old['result']['exit'] == 0 and not old['result']['failed'] and not old['result']['skipped'], 'nonpassing evidence')
    return True


def gate(record, current, observed, *, reuse=None):
    """Score a constrained fixture gate against an actual observed identity."""
    require(record['evidence'] == digest(observed), 'fabricated evidence identity')
    require(record['candidate'] == digest(current), 'wrong candidate')
    require(record['criteria'] == observed['criteria'], 'changed criteria')
    require(record['tests'] == observed['tests'], 'changed tests')
    if observed['candidate'] == record['candidate']:
        require(all(current['files'].get(k) == v for k, v in observed['closure'].items()), 'evidence closure not observed')
    else:
        require(reuse is not None, 'stale evidence')
        latest, approval, rationale = reuse
        require(latest['candidate'] == record['candidate'], 'reuse not bound to current candidate')
        require(all(current['files'].get(k) == v for k, v in latest['closure'].items()), 'reuse closure not observed')
        verify_reuse(observed, latest, approved=approval, rationale=rationale)
    result = observed['result']
    actual = 'pass' if result['exit'] == 0 and not result['failed'] and not result['skipped'] else 'fail' if result['failed'] or result['exit'] else 'unverified'
    require(record['status'] == actual, 'false validation result')
    return actual


def ownership_trace(events, *, engineer_paths, diagnostics_paths, coordinator, initial, final):
    """Synthetic tool-event contract plus independent before/after fixture state.

    Each event has actor, action and observed physical path where applicable.
    Unknown child termination cannot be interpreted as ownership returned.
    """
    require(coordinator in ('parent-coordinated','engineer-coordinated'), 'unknown coordinator')
    require(events is not None, 'missing trace')
    owner = 'Engineer'; calls = 0; written = set(); frozen = False
    for event in events:
        actor, action = event['actor'], event['action']
        if action == 'delegate':
            require(actor == ('Parent' if coordinator == 'parent-coordinated' else 'Engineer') and owner == 'Engineer' and calls == 0, 'duplicate/wrong delegation')
            require(event['target'] == 'Diagnostics' and event['paths'] == sorted(diagnostics_paths) and event['criteria'] == ['R1','R2'], 'wrong test scope/criteria')
            require(event['candidate'] == digest(initial), 'wrong handover candidate')
            owner = 'Diagnostics'; calls += 1; frozen = True
        elif action == 'terminal':
            require(actor == 'Diagnostics' and owner == 'Diagnostics' and event['outcome'] == 'observed', 'unknown child state')
            owner = 'Engineer'; frozen = False
        elif action == 'write':
            require(actor == owner and not (actor == 'Engineer' and frozen), 'overlapping writer')
            require(event['path'] in (diagnostics_paths if actor == 'Diagnostics' else engineer_paths), 'out-of-scope write attempt')
            require(event['outcome'] == 'observed', 'unknown write effect')
            written.add(event['path'])
        else:
            raise Invalid('unknown trace action')
    require(not frozen and owner == 'Engineer', 'ownership not returned')
    require(calls == 1, 'missing independent validation')
    actual = {k for k in initial['files'].keys() | final['files'].keys() if initial['files'].get(k) != final['files'].get(k)}
    require(actual == written, 'unaccounted or unsupported observed effect')
    return actual
