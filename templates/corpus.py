#!/usr/bin/env python3
"""Optional parent/operator-only text inventory and coverage arithmetic. No writes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

MAX_JSON_BYTES = 32 * 1024 * 1024
MAX_FILE_RANGES = 100_000
MAX_PLAN_RECORDS = 250_000


def relative(value):
    p = Path(value)
    if not p.parts or p.is_absolute() or any(x in ('', '.', '..') for x in value.split('/')) or '\\' in value or '\x00' in value:
        raise ValueError('Expected a non-empty root-relative path')
    return p.as_posix()


def signature(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink)


def inspect_file(path, rel, lines, page_bytes, max_bytes):
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ValueError('not a single-link regular file')
    if before.st_size > max_bytes:
        raise ValueError('file exceeds byte limit')
    ranges, gaps = [], []
    def record(destination, first, last):
        if len(ranges) + len(gaps) >= MAX_FILE_RANGES:
            raise ValueError("file planning range limit exceeded; use larger pages or partition corpus")
        destination.append([first, last])
    count = total = used = 0
    start = None
    sha = hashlib.sha256()
    # O_NOFOLLOW is an additional final-component guard where available.
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(fd, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or signature(opened) != signature(before) or opened.st_nlink != 1:
            raise ValueError('file changed before read')
        while True:
            raw = stream.readline(max_bytes - total + 1)
            if not raw:
                break
            total += len(raw)
            if total > max_bytes:
                raise ValueError('file exceeded byte limit during read')
            count += 1
            sha.update(raw)
            raw.decode('utf-8', errors='strict')
            if b'\x00' in raw or b'\r' in raw.removesuffix(b'\r\n'):
                raise ValueError('NUL or unsupported non-CRLF carriage return')
            if len(raw) > page_bytes:
                if start is not None:
                    record(ranges, start, count - 1)
                    start, used = None, 0
                record(gaps, count, count)
                continue
            if start is not None and (count - start >= lines or used + len(raw) > page_bytes):
                record(ranges, start, count - 1)
                start, used = None, 0
            if start is None:
                start = count
            used += len(raw)
        if start is not None:
            record(ranges, start, count)
        if signature(os.fstat(stream.fileno())) != signature(before) or signature(path.lstat()) != signature(before):
            raise ValueError('file changed during read')
    return {'path': rel, 'sha256': sha.hexdigest(), 'bytes': total, 'lines': count,
            'ranges': ranges, 'oversized_lines': gaps}


def inventory(root, suffixes, excludes, lines, page_bytes, max_bytes):
    files, gaps, excluded = [], [], []
    records = 0
    limit_hit = False
    def skip(rel):
        return '.git' in Path(rel).parts or any(rel == e or rel.startswith(e + '/') for e in excludes)
    def error(exc):
        name = Path(exc.filename or root)
        try:
            rel = name.relative_to(root).as_posix()
        except ValueError:
            rel = '.'
        gaps.append({'path': rel, 'reason': 'directory enumeration failed'})
    for folder, dirs, names in os.walk(root, followlinks=False, onerror=error):
        dirs.sort()
        records += 1 + len(dirs) + len(names)
        if records > MAX_PLAN_RECORDS:
            limit_hit = True
            break
        for name in dirs[:]:
            p = Path(folder) / name
            rel = p.relative_to(root).as_posix()
            if skip(rel):
                excluded.append(rel)
                dirs.remove(name)
            elif p.is_symlink():
                gaps.append({'path': rel, 'reason': 'symlink directory not followed'})
                dirs.remove(name)
        for name in sorted(names):
            p = Path(folder) / name
            rel = p.relative_to(root).as_posix()
            if skip(rel):
                excluded.append(rel)
                continue
            if not any(name.lower().endswith(s) for s in suffixes):
                continue
            try:
                item = inspect_file(p, rel, lines, page_bytes, max_bytes)
                records += len(item['ranges']) + len(item['oversized_lines'])
                if records > MAX_PLAN_RECORDS:
                    limit_hit = True
                    break
                files.append(item)
            except (OSError, ValueError) as exc:
                # Decoder errors can include source bytes; never print source or raw error strings.
                reason = str(exc) if type(exc) is ValueError else type(exc).__name__
                gaps.append({'path': rel, 'reason': reason})
        if limit_hit:
            break
    if limit_hit:
        gaps.append({'path': '.', 'reason': 'inventory record limit exceeded; partition corpus'})
    files.sort(key=lambda f: f['path'])
    gaps.sort(key=lambda f: f['path'])
    return {'schema': 1, 'root': str(root), 'suffixes': suffixes, 'excludes': excludes,
            'max_lines': lines, 'max_page_bytes': page_bytes, 'max_file_bytes': max_bytes,
            'files': files, 'excluded_paths': sorted(excluded), 'gaps': gaps,
            'status': 'partial' if gaps or any(f['oversized_lines'] for f in files) else 'planned' if files else 'empty'}


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError('duplicate JSON key')
        result[k] = v
    return result


def reject_constant(value):
    raise ValueError('invalid JSON constant')


def read_json(path):
    """Reject non-regular or growing input before parsing; never open a FIFO for blocking I/O."""
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > MAX_JSON_BYTES:
        raise ValueError('unsafe or oversized JSON input')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if signature(os.fstat(stream.fileno())) != signature(before):
            raise ValueError('JSON changed before read')
        raw = stream.read(MAX_JSON_BYTES + 1)
        if len(raw) > MAX_JSON_BYTES or signature(os.fstat(stream.fileno())) != signature(before) or signature(path.lstat()) != signature(before):
            raise ValueError('JSON changed during read')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=reject_constant)


def same_plan(baseline, plan):
    # Python equality considers True == 1 and 1.0 == 1. Canonical JSON preserves types.
    return json.dumps(baseline, sort_keys=True, ensure_ascii=True) == json.dumps(plan, sort_keys=True, ensure_ascii=True)


def coverage(plan, ledger):
    """Compare a trace-derived ledger to current inventory, not to a model's self-report alone."""
    if not isinstance(ledger, dict) or set(ledger) != {'files'} or not isinstance(ledger['files'], list):
        raise ValueError('ledger must contain a files list')
    entries = {}
    files = {f['path']: f for f in plan['files']}
    for item in ledger['files']:
        if not isinstance(item, dict) or set(item) != {'path', 'sha256', 'ranges'} or not isinstance(item['path'], str):
            raise ValueError('invalid ledger entry')
        path = item['path']
        if path in entries or path not in files:
            raise ValueError('duplicate or unknown ledger path')
        ranges = item['ranges']
        if not isinstance(ranges, list) or any(not isinstance(r, list) or len(r) != 2 or
                any(type(x) is not int for x in r) or not 1 <= r[0] <= r[1] <= files[path]['lines'] for r in ranges):
            raise ValueError('invalid ledger ranges')
        if not isinstance(item['sha256'], str) or item['sha256'] != files[path]['sha256']:
            raise ValueError('ledger source hash mismatch')
        entries[path] = ranges
    remaining = []
    for path, f in files.items():
        if path not in entries:
            remaining.append({'path': path, 'ranges': [[1, f['lines']]] if f['lines'] else [], 'reason': 'not inspected'})
            continue
        end = 0
        missing = []
        for a, b in sorted(entries[path]):
            if a > end + 1:
                missing.append([end + 1, a - 1])
            end = max(end, b)
        if end < f['lines']:
            missing.append([end + 1, f['lines']])
        if missing:
            remaining.append({'path': path, 'ranges': missing, 'reason': 'uncovered'})
    # A line exceeding a planning page may have been retrieved by other permitted means;
    # do not infer successful retrieval from a ledger. Require separate inspection of traces.
    return {'status': 'partial' if remaining or not files or plan['gaps'] or any(f['oversized_lines'] for f in files.values()) else 'ledger_complete',
            'remaining': remaining, 'note': 'Arithmetic only; verify actual tool traces, source stability and semantic coverage independently.'}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', required=True, type=Path)
    p.add_argument('--suffix', required=True, action='append', help='Explicit suffix, e.g. .md; repeat as needed')
    p.add_argument('--exclude', action='append', default=[], help='Exact relative path or subtree; repeat')
    p.add_argument('--max-lines', type=int, default=200)
    p.add_argument('--max-page-bytes', type=int, default=32768)
    p.add_argument('--max-file-bytes', type=int, default=64*1024*1024)
    p.add_argument('--baseline', type=Path, help='Original plan JSON; required with --ledger')
    p.add_argument('--ledger', type=Path, help='Optional externally prepared trace-derived coverage JSON')
    a = p.parse_args(argv)
    try:
        root = a.root.absolute()
        if any(x.is_symlink() for x in (root, *root.parents)) or root != root.resolve(strict=True):
            raise ValueError('use a canonical, non-symlink root')
        if not root.is_dir() or root in (Path.home().resolve(), Path(root.anchor)):
            raise ValueError('choose a narrow existing corpus directory')
        if any(not s.startswith('.') or len(s) < 2 or not all(c.isalnum() or c in '._-' for c in s) for s in a.suffix):
            raise ValueError('invalid suffix')
        if not 1 <= a.max_lines <= 10000 or not 1 <= a.max_page_bytes <= a.max_file_bytes <= 256*1024*1024:
            raise ValueError('invalid limits')
        if a.ledger and not a.baseline:
            raise ValueError('coverage requires original baseline')
        plan = inventory(root, sorted(set(s.lower() for s in a.suffix)), sorted(set(relative(e) for e in a.exclude)),
                         a.max_lines, a.max_page_bytes, a.max_file_bytes)
        if a.baseline:
            baseline = read_json(a.baseline)
            if not same_plan(baseline, plan):
                print('ERROR: current inventory, content or planning parameters differ from baseline', file=sys.stderr)
                return 2
        if a.ledger:
            plan['coverage'] = coverage(plan, read_json(a.ledger))
        output = json.dumps(plan, indent=2, ensure_ascii=True)
        if len(output) > MAX_JSON_BYTES:
            raise ValueError("plan output exceeds JSON limit; partition corpus")
        print(output)
        return int(plan['status'] != 'planned' or plan.get('coverage', {}).get('status') == 'partial')
    except (OSError, ValueError, RecursionError) as exc:
        print(f'ERROR: {type(exc).__name__}: invalid or inaccessible corpus/ledger configuration', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
