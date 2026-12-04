#!/usr/bin/env python3
"""Check exact source excerpts against a parent-supplied UTF-8 snapshot. No writes."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys

MAX_FILE = 64 * 1024 * 1024
MAX_CLAIMS = 4 * 1024 * 1024
MAX_ITEMS = 1000
MAX_EXCERPT_LINES = 100_000
MAX_TOTAL_SOURCE_BYTES = 512 * 1024 * 1024


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError('invalid JSON constant')


def load_json(path):
    return json.loads(bounded_read(path, MAX_CLAIMS).decode('utf-8'), object_pairs_hook=unique, parse_constant=reject_constant)


def signature(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink)


def bounded_read(path, limit):
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > limit:
        raise ValueError('unsafe or oversized input')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if signature(os.fstat(stream.fileno())) != signature(before):
            raise ValueError('input changed before read')
        raw = stream.read(limit + 1)
        if len(raw) > limit or signature(os.fstat(stream.fileno())) != signature(before) or signature(path.lstat()) != signature(before):
            raise ValueError('input changed or exceeded limit')
    return raw


def checked_path(root, rel):
    if not isinstance(rel, str) or '\\' in rel or '\x00' in rel:
        raise ValueError('invalid relative path')
    parts = rel.split('/')
    if any(p in ('', '.', '..', '.git') for p in parts):
        raise ValueError('invalid relative path')
    path = root
    for part in parts[:-1]:
        path = path / part
        if not stat.S_ISDIR(path.lstat().st_mode):
            raise ValueError('unsafe directory')
    return path / parts[-1]


def canonical_root(root):
    root = Path(root).absolute()
    if any(p.is_symlink() for p in (root, *root.parents)) or root.resolve(strict=True) != root:
        raise ValueError('root must be canonical and physical')
    if not root.is_dir() or root in (Path.home().resolve(), Path(root.anchor)):
        raise ValueError('use a narrow authorised corpus root')
    return root


def assess(root, claims, baseline=None):
    root = canonical_root(root)
    if not isinstance(claims, dict) or set(claims) != {'evidence'} or not isinstance(claims['evidence'], list) or not 1 <= len(claims['evidence']) <= MAX_ITEMS:
        raise ValueError('invalid evidence inventory')
    # The baseline is a separate operator-supplied path/hash map, not agent authority.
    if baseline is not None:
        if not isinstance(baseline, dict) or set(baseline) != {'files'} or not isinstance(baseline['files'], dict) or not 1 <= len(baseline['files']) <= 100_000:
            raise ValueError('invalid independent baseline')
        for path, sha in baseline['files'].items():
            # Validate names syntactically without accessing unrelated files.
            if not isinstance(path, str) or '\\' in path or '\x00' in path or any(part in ('', '.', '..', '.git') for part in path.split('/')):
                raise ValueError('invalid baseline path')
            if not isinstance(sha, str) or not re.fullmatch('[0-9a-f]{64}', sha):
                raise ValueError('invalid baseline hash')
    seen = set()
    total_lines = 0
    for e in claims['evidence']:
        if not isinstance(e, dict) or set(e) != {'id', 'path', 'start', 'end', 'sha256', 'text'}:
            raise ValueError('invalid evidence entry')
        if not isinstance(e['id'], str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}', e['id']) or e['id'] in seen:
            raise ValueError('invalid or duplicate evidence ID')
        seen.add(e['id'])
        if (type(e['start']) is not int or type(e['end']) is not int or not 1 <= e['start'] <= e['end']
                or not isinstance(e['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', e['sha256'])
                or not isinstance(e['text'], str) or '\r' in e['text'] or '\x00' in e['text']):
            raise ValueError('invalid evidence bounds/hash/text')
        total_lines += e['end'] - e['start'] + 1
        if total_lines > MAX_EXCERPT_LINES:
            raise ValueError('too many claimed source lines; partition claims')
        checked_path(root, e['path'])
    results = []
    # Read each file once, discard before the next file; do not retain an entire corpus.
    groups = {}
    for e in claims['evidence']:
        groups.setdefault(e['path'], []).append(e)
    observations = {}
    total_bytes = 0
    for rel, entries in groups.items():
        path = checked_path(root, rel)
        before = signature(path.lstat())
        raw = bounded_read(path, MAX_FILE)
        if signature(path.lstat()) != before:
            raise ValueError('source changed during verification')
        observations[rel] = before
        total_bytes += len(raw)
        if total_bytes > MAX_TOTAL_SOURCE_BYTES:
            raise ValueError('aggregate source byte limit exceeded; partition claims')
        sha = hashlib.sha256(raw).hexdigest()
        # Match only claimed lines; avoid materialising millions of Python line objects
        # for an otherwise small file containing dense short lines.
        expected = {}
        mismatched = set()
        for e in entries:
            parts = e['text'].split('\n')
            if len(parts) != e['end'] - e['start'] + 1:
                mismatched.add(e['id'])
                continue
            for number, text in enumerate(parts, e['start']):
                expected.setdefault(number, []).append((e['id'], text))
        count = 0
        for count, line in enumerate(io.BytesIO(raw), 1):
            # LF defines a record; CRLF is normalised only for textual comparison.
            if line.endswith(b'\r\n'):
                line = line[:-2]
            elif line.endswith(b'\n'):
                line = line[:-1]
            if b'\r' in line or b'\x00' in line:
                raise ValueError('unsupported source encoding or record format')
            text = line.decode('utf-8', errors='strict')
            for eid, wanted in expected.get(count, ()):
                if text != wanted:
                    mismatched.add(eid)
        for e in entries:
            status = ('baseline-mismatch' if baseline is not None and baseline['files'].get(rel) != e['sha256']
                      else 'stale' if sha != e['sha256'] else 'out-of-range' if e['end'] > count
                      else 'mismatch' if e['id'] in mismatched else 'match')
            results.append({'id': e['id'], 'status': status})
    # Recheck all source identities, not merely the file most recently read.
    # This is not a transaction or a defence against a hostile filesystem.
    for rel, before in observations.items():
        if signature(checked_path(root, rel).lstat()) != before:
            raise ValueError('source changed before verification completed')
    return {'status': 'pass' if all(r['status'] == 'match' for r in results) else 'fail',
            'hash_binding': 'separate-baseline' if baseline is not None else 'claim-supplied',
            'results': sorted(results, key=lambda r: r['id']),
            'limitation': 'Exact text and snapshot hashes only; not proof of reading, semantic validity, authorisation or runtime behaviour. Baseline provenance must be established by the requester.'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--claims', required=True, type=Path)
    parser.add_argument('--baseline', type=Path, help='Separate trusted file/hash map; required for independent baseline binding')
    args = parser.parse_args(argv)
    try:
        baseline = load_json(args.baseline) if args.baseline is not None else None
        if args.baseline is not None and baseline is None:
            raise ValueError('invalid independent baseline')
        result = assess(args.root, load_json(args.claims), baseline)
        print(json.dumps(result, indent=2))
        return int(result['status'] != 'pass')
    except (OSError, ValueError, TypeError, RecursionError):
        print('ERROR: invalid, changed or inaccessible evidence input', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
