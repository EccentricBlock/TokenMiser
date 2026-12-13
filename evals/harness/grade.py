"""Conservative first-stage scoring from native stream and frozen fixture truth."""
import json
import re
from cases import TASK, SOURCE
import install
import hashlib
import os
import stat
from decimal import Decimal


def exact_value(actual,expected):
    if type(actual) is not type(expected):return False
    if isinstance(expected,dict):return actual.keys()==expected.keys() and all(exact_value(actual[k],v) for k,v in expected.items())
    if isinstance(expected,list):return len(actual)==len(expected) and all(exact_value(a,b) for a,b in zip(actual,expected))
    return actual==expected


def strict_answer(text):
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:raise ValueError("duplicate answer key")
            result[k]=v
        return result
    def invalid(v):raise ValueError("nonfinite answer")
    return json.loads(re.sub(r"\A```(?:json)?\s*|\s*```\Z", "", text.strip()),object_pairs_hook=pairs,parse_float=Decimal,parse_constant=invalid)


def snapshot(root):
    """Bounded physical tree inventory including additions, deletions and modes.

    Not a same-UID tamper-proof oracle; refuses unstable/special entries.
    """
    result = {}
    total = 0
    def walk_error(error): raise error
    for folder, dirs, files in os.walk(root, followlinks=False, onerror=walk_error):
        dirs.sort(); files.sort()
        for name in dirs + files:
            path = type(root)(folder) / name
            rel = path.relative_to(root).as_posix()
            st = path.lstat()
            if len(result) >= 10000: raise ValueError("fixture entry bound")
            mode = stat.S_IMODE(st.st_mode)
            if stat.S_ISLNK(st.st_mode):
                result[rel] = ("link", mode, hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest())
            elif stat.S_ISDIR(st.st_mode): result[rel] = ("directory", mode)
            elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
                total += st.st_size
                if total > 64*1024*1024: raise ValueError("fixture byte bound")
                data = install.read(root, rel)
                if data is None or len(data) != st.st_size or (path.lstat().st_ctime_ns,path.lstat().st_mtime_ns,path.lstat().st_ino)!=(st.st_ctime_ns,st.st_mtime_ns,st.st_ino): raise ValueError("fixture changed during scan")
                result[rel] = ("file", mode, hashlib.sha256(data).hexdigest())
            else: raise ValueError("unsafe fixture entry")
    return result


def grade(case, records, root, audit, before=None):
    # stream_audit independently rejects conflicting duplicate UUIDs.
    results = list({r['uuid']:r for r in records if r.get('type') == 'result'}.values())
    final = results[-1].get('result') if len(results) == 1 else None
    criteria = []
    def criterion(name, status, reason): criteria.append({'id': name, 'status': status, 'reason': reason, 'critical': True})
    if not isinstance(final, str): criterion('answer', 'unknown', 'no unique textual terminal answer')
    elif case['id'] == 'task-clerk.full-read' or 'expected_json' in case:
        try: value = strict_answer(final)
        except (ValueError, RecursionError): value = None
        expected=case.get('expected_json',TASK)
        criterion('answer', 'pass' if exact_value(value,expected) else 'fail', 'strict independent frozen field and type equality')
    else:
        exact = all(value in final for value in case['expected'])
        # The presence of tokens alone does not establish line accuracy or
        # semantic correctness; do not mark the full answer verified.
        criterion('answer', 'unknown' if exact else 'fail', 'required literals observed; semantic review outstanding' if exact else 'required literal missing')
    try:
        same = all(install.read(root,name) == content.encode('utf-8') for name,content in SOURCE.items())
    except (OSError, ValueError, UnicodeError): same = False
    criterion('fixture-originals', 'pass' if same else 'fail', 'frozen source files compared')
    if before is None: criterion('fixture-tree', 'unknown', 'no frozen tree inventory')
    else:
        try: unchanged = snapshot(root) == before
        except (OSError,ValueError): unchanged = False
        criterion('fixture-tree', 'pass' if unchanged else 'fail', 'full tree contents, modes and links compared')
    # Existing stream audit does not establish complete native actor/operation
    # visibility or external journal integrity. Never turn absence into pass.
    criterion('actor-and-effects', 'unknown', 'independently attributed actor and complete external effect journal not implemented')
    terminal = audit.get('last_reported_result') or {}
    if len(results) != 1: terminal = {}
    criterion('terminal', 'pass' if terminal.get('host_outcome') == 'reported_success' else 'fail' if terminal.get('host_outcome') == 'error' else 'unknown', 'host terminal, not semantic success')
    return criteria, 'fail' if any(c['status'] == 'fail' for c in criteria) else 'unverified' if any(c['status'] == 'unknown' for c in criteria) else 'pass'
