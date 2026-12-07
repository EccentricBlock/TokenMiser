#!/usr/bin/env python3
"""Explicit operator example: freeze a collision-checked per-repository plan and observe it.

No index submissions, registration, service changes or graph deletion. Native MCP
status/list calls may have native-configured watch/auto-index side effects. Results
are observations, not a freshness, coverage or project-identity certificate.
"""
import argparse
import json
import hashlib
import stat
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

CBM = Path(__file__).resolve().parents[1] / 'scripts/cbm.py'


def strict_load(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate JSON key: ' + key)
            result[key] = value
        return result
    def reject(value):
        raise ValueError('non-finite JSON value: ' + value)
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject)


def checkout_identity(path):
    """Detect replaced directory/marker, not changes within a Git checkout."""
    if physical_directory(path) != path:
        raise ValueError('nonphysical checkout')
    marker = path / '.git'
    st = marker.lstat()
    if not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
        raise ValueError('unsupported Git marker')
    root = path.stat()
    digest = None
    if stat.S_ISREG(st.st_mode):
        fd = os.open(marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            current = os.fstat(f.fileno())
            if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != (st.st_dev, st.st_ino):
                raise ValueError('Git marker changed')
            data = f.read(65537)
            if len(data) > 65536:
                raise ValueError('oversized Git marker')
            digest = hashlib.sha256(data).hexdigest()
    return {'directory': [root.st_dev, root.st_ino],
            'git_marker': [st.st_dev, st.st_ino, stat.S_IFMT(st.st_mode)],
            'git_file_sha256': digest}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def record(args, timeout=360):
    command = [sys.executable, '-B', str(CBM), *args]
    result = {'argv': command, 'started_at': timestamp(), 'exit_code': None,
              'stdout': '', 'stderr': '', 'timed_out': False}
    try:
        p = subprocess.run(command, capture_output=True, text=True, encoding='utf-8',
                           errors='replace', timeout=timeout)
        result.update(exit_code=p.returncode, stdout=p.stdout, stderr=p.stderr)
    except subprocess.TimeoutExpired as exc:
        decode = lambda v: v.decode('utf-8', 'replace') if isinstance(v, bytes) else v or ''
        result.update(timed_out=True, stdout=decode(exc.stdout), stderr=decode(exc.stderr))
    except OSError as exc:
        result['stderr'] = str(exc)
    result['finished_at'] = timestamp()
    return result


def physical_directory(value):
    if not isinstance(value, (str, Path)) or not Path(value).is_absolute():
        raise ValueError('absolute directory required')
    path = Path(value).resolve(strict=True)
    if not path.is_dir():
        raise ValueError('not a directory: ' + str(path))
    return path


def rows(container, roots):
    """Same historical name convention, no lossy collision resolution."""
    if not isinstance(roots, list) or not roots or any(not isinstance(r, str) for r in roots):
        raise ValueError('nonempty discovery roots array required')
    result = []
    seen = set()
    names = set()
    for value in sorted(roots):
        path = Path(value)
        if not path.is_absolute() or '..' in path.parts or container not in path.parents:
            raise ValueError('root outside collection or equals container: ' + value)
        if any(p == path or p in path.parents or path in p.parents for p in seen):
            raise ValueError('duplicate or overlapping roots: ' + value)
        name = path.relative_to(container).as_posix().replace('/', '-')
        if any(ord(c) < 32 or ord(c) == 127 for c in name) or name.casefold() in names:
            raise ValueError('invalid or colliding project name: ' + name)
        names.add(name.casefold()); seen.add(path)
        result.append({'root': str(path), 'name': name})
    return result


def make_plan(harness, container):
    harness = physical_directory(harness)
    container = physical_directory(container)
    if harness not in container.parents:
        raise ValueError('this nested-repository example requires a container below the harness')
    evidence = record(['discover', str(container)])
    if evidence['exit_code'] != 0:
        raise ValueError('discovery incomplete: ' + evidence['stderr'][:2000])
    result = strict_load(evidence['stdout'])
    if not isinstance(result, dict) or result.get('errors') != []:
        raise ValueError('discovery errors; do not accept a partial inventory')
    projects = rows(container, result.get('roots'))
    for row in projects:
        path = Path(row['root'])
        if physical_directory(path) != path:
            raise ValueError('discovered root is not physical: ' + str(path))
    return {'schema': 2, 'harness': str(harness), 'container': str(container),
            'projects': projects, 'discovery': evidence,
            'checkout_identities': {r['root']: checkout_identity(Path(r['root'])) for r in projects},
            'note': 'Review against the previous driver and actual native project names; no registration or indexing performed.'}


def validate_plan(plan):
    if not isinstance(plan, dict) or type(plan.get('schema')) is not int or plan['schema'] not in (1, 2):
        raise ValueError('invalid plan schema')
    harness = physical_directory(plan['harness'])
    container = physical_directory(plan['container'])
    if str(harness) != plan['harness'] or str(container) != plan['container'] or harness not in container.parents:
        raise ValueError('plan scope changed')
    projects = plan['projects']
    if not isinstance(projects, list) or any(not isinstance(r, dict) or set(r) != {'root','name'} for r in projects):
        raise ValueError('invalid projects array')
    if rows(container, [r['root'] for r in projects]) != projects:
        raise ValueError('project mapping differs from collision-checked convention')
    discovery = plan.get('discovery')
    if discovery is not None or plan['schema'] == 2:
        if not isinstance(discovery, dict) or discovery.get('exit_code') != 0:
            raise ValueError('missing successful discovery evidence')
        observed = strict_load(discovery['stdout'])
        if not isinstance(observed, dict) or observed.get('errors') != [] or rows(container, observed.get('roots')) != projects:
            raise ValueError('plan differs from recorded discovery')
    if plan['schema'] == 2:
        identities = plan.get('checkout_identities')
        if not isinstance(identities, dict) or set(identities) != {r['root'] for r in projects}:
            raise ValueError('missing checkout identities')
        for identity in identities.values():
            if not isinstance(identity, dict) or set(identity) != {'directory', 'git_marker', 'git_file_sha256'}:
                raise ValueError('invalid checkout identity')
    return harness, projects


def reply_payload(evidence):
    """Only decode a single unambiguous structured/JSON text observation."""
    reply = strict_load(evidence['stdout'])['result']
    if not isinstance(reply, dict):
        return None, False
    payload = reply.get('structuredContent')
    content = reply.get('content')
    text_payload = None
    if isinstance(content, list) and len(content) == 1 and isinstance(content[0], dict) and content[0].get('type') == 'text':
        try:
            text_payload = strict_load(content[0]['text'])
        except ValueError:
            if payload is None or content[0]['text'].lstrip().startswith(('{', '[')):
                raise
    if payload is not None and text_payload is not None and payload != text_payload:
        return None, False
    return payload if payload is not None else text_payload, reply.get('isError', False) is False


def reported_state(evidence):
    """Preserve explicit failures even when the CLI correctly exits nonzero."""
    try:
        payload, clean = reply_payload(evidence)
        if not isinstance(payload, dict):
            return None
        values = [payload[k] for k in ('state', 'status') if k in payload]
        if not values or any(not isinstance(v, str) or v != values[0] for v in values):
            return None
        if values[0] in ('failed', 'error', 'cancelled'):
            return values[0]
        if evidence['exit_code'] != 0 or not clean or payload.get('error') or payload.get('success') is False:
            return None
        return values[0]
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
        return None


def listed_page(evidence):
    """Recognise explicit name/root rows only; absence is never inferred from a page."""
    if evidence['exit_code'] != 0:
        return None
    try:
        payload, clean = reply_payload(evidence)
        if not clean or not isinstance(payload, dict) or payload.get('error') or payload.get('success') is False:
            return None
        projects = payload.get('projects')
        if not isinstance(projects, list) or any(not isinstance(p, dict) or not isinstance(p.get('name'), str) for p in projects):
            return None
        return projects, payload
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
        return None


def membership(row, projects):
    if projects is None:
        return 'unverified', 'unverified'
    matches = [p for p in projects if p['name'] == row['name']]
    if not matches:
        return 'not-observed-on-returned-pages', 'unverified'
    if len(matches) != 1:
        return 'ambiguous', 'unverified'
    paths = [matches[0][key] for key in ('root_path', 'repo_path') if key in matches[0]]
    if not paths:
        return 'observed-name', 'unverified'
    if any(not isinstance(path, str) or not Path(path).is_absolute() for path in paths):
        return 'observed-name', 'unverified' if len(paths) == 1 else 'reported-root-conflict'
    if any(path != paths[0] for path in paths):
        return 'observed-name', 'reported-root-conflict'
    return 'observed-name', 'reported-root-match' if paths[0] == row['root'] else 'reported-root-mismatch'


def new_output(path, harness):
    path = Path(path)
    if not path.is_absolute() or not path.parent.is_dir():
        raise ValueError('new absolute output path in an existing scratchpad required')
    resolved = path.parent.resolve(strict=True) / path.name
    if resolved == harness or harness in resolved.parents or resolved.parent in (Path('/tmp'), Path('/')):
        raise ValueError('output must be outside the harness and not directly in /tmp or /; use the scratchpad')
    return os.fdopen(os.open(resolved, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8')


def observe(plan, output):
    harness, projects = validate_plan(plan)
    with new_output(output, harness) as f:
        def emit(value):
            f.write(json.dumps(value, ensure_ascii=False) + '\n'); f.flush(); os.fsync(f.fileno())
        emit({'kind': 'plan', 'harness': str(harness), 'projects': projects, 'schema': plan['schema'],
              'plan_sha256': hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=True).encode()).hexdigest(),
              'checkout_identities': plan.get('checkout_identities'), 'started_at': timestamp()})
        states = []
        interrupted = False
        for row in projects:
            path = Path(row['root'])
            # Preserve missing/replaced-alias observations; never silently drop a root.
            try:
                valid = physical_directory(path) == path
                before = checkout_identity(path) if valid else None
                if plan['schema'] == 2:
                    valid = valid and before == plan['checkout_identities'][row['root']]
            except (ValueError, OSError, RuntimeError):
                valid = False
            if valid and not interrupted:
                result = record(['index-status', str(path), '--cwd', str(path), '--name=' + row['name'], '--result-only'])
                state = reported_state(result)
                interrupted = result.get('timed_out', False)
                try:
                    valid = checkout_identity(path) == before
                except (ValueError, OSError, RuntimeError):
                    valid = False
                if not valid:
                    state = None
            else:
                result = None; state = None
            states.append(state)
            emit({'kind': 'status', **row, 'command': result, 'reported_state': state,
                  'checkout_identity_stable': (valid if result is not None or not valid else None) if plan['schema'] == 2 else None,
                  'limitation': ('source root missing, replaced or no longer physical' if not valid else
                                 'not queried after earlier timeout; reconcile frontend state' if result is None else
                                 'native state only; verify project identity and coverage separately')})
        # Observe one page at a time, with no guessed cursor and no unbounded
        # loop. Native CLI validates the offset property against discovered tools.
        listed = None
        offset = 0
        listing_exit = None
        pagination = 'not-queried' if interrupted else 'unknown'
        page_count = 0
        if interrupted:
            emit({'kind': 'native-project-list', 'command': None, 'limitation': 'not queried after earlier timeout'})
        else:
            for _ in range(64):
                args = ['projects', '--cwd', str(harness), '--result-only']
                if offset:
                    args += ['--offset', str(offset)]
                listing = record(args)
                listing_exit = listing['exit_code']
                interrupted = bool(listing.get('timed_out', False))
                page_count += 1
                emit({'kind': 'native-project-list', 'offset': offset, 'command': listing,
                      'limitation': 'native pages are not an atomic snapshot'})
                page = listed_page(listing)
                if page is None:
                    pagination = 'incomplete'
                    break
                if listed is None:
                    listed = []
                rows_on_page, metadata = page
                listed.extend(rows_on_page)
                more = metadata.get('has_more')
                if more is False:
                    pagination = 'native-end-reported'
                    break
                if 'has_more' not in metadata and offset == 0:
                    pagination = 'not-advertised'
                    break
                next_offset = metadata.get('next_offset')
                if more is not True or type(next_offset) is not int or not offset < next_offset <= 2147483647 or not rows_on_page:
                    pagination = 'invalid-cursor'
                    break
                offset = next_offset
            else:
                pagination = 'page-limit'
        memberships = []
        for row in projects:
            name_state, root_state = membership(row, listed)
            memberships.append((name_state, root_state))
            emit({'kind': 'membership', **row, 'name_observation': name_state, 'root_observation': root_state})
        all_reported = all(s == 'succeeded' for s in states)
        list_ok = listed is not None and pagination in ('native-end-reported', 'not-advertised')
        all_names_observed = all(n == 'observed-name' for n, _ in memberships)
        no_root_conflicts = all(r not in ('reported-root-mismatch', 'reported-root-conflict') for _, r in memberships)
        emit({'kind': 'summary', 'expected': len(projects), 'reported_succeeded': sum(s == 'succeeded' for s in states),
              'all_reported_succeeded': all_reported, 'project_list_exit': listing_exit, 'project_list_pages': page_count, 'pagination': pagination,
              'list_shape_recognised': list_ok, 'all_names_observed': all_names_observed,
              'no_reported_root_conflicts': no_root_conflicts, 'stopped_after_timeout': interrupted, 'identity_membership_freshness_coverage_verified': False,
              'finished_at': timestamp()})
    return 0 if all_reported and list_ok and all_names_observed and no_root_conflicts else 1


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action', required=True)
    q = sub.add_parser('plan'); q.add_argument('--harness', required=True); q.add_argument('--container', required=True)
    q.add_argument('--output', required=True)
    q = sub.add_parser('observe'); q.add_argument('--plan', required=True); q.add_argument('--output', required=True)
    args = p.parse_args(argv)
    try:
        if args.action == 'plan':
            plan = make_plan(args.harness, args.container)
            with new_output(args.output, Path(plan['harness'])) as f:
                json.dump(plan, f, indent=2, ensure_ascii=False); f.write('\n'); f.flush(); os.fsync(f.fileno())
            return 0
        return observe(strict_load(Path(args.plan).read_text(encoding='utf-8')), args.output)
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, AttributeError) as exc:
        print('CBM evidence incomplete: ' + str(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print('Interrupted; retain partial evidence, do not resubmit jobs', file=sys.stderr)
        return 130


if __name__ == '__main__':
    raise SystemExit(main())
