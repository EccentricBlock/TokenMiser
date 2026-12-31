"""Conservative first-stage scoring from native stream and frozen fixture truth."""
from decimal import Decimal
import hashlib
import json
import os
import re
import stat

from cases import SOURCE, TASK
import install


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


def downstream(case,final,root):
    """Use a single exact reference as a downstream source-access contract.

    The consumer does not scan the original corpus. The role predicate is
    independently evaluated as a narrow AST, not arbitrary executable source.
    """
    import ast
    try:
        ref=strict_answer(final)
        if not isinstance(ref,dict) or set(ref)!={'path','line','code'} or ref['path']!='policy.py' or type(ref['line'])is not int or not 1<=ref['line']<=1000 or not isinstance(ref['code'],str):return 'fail','invalid downstream reference'
        raw=install.read(root,ref['path'])
        if raw is None or len(raw)>65536:return 'unknown','reference unavailable'
        lines=raw.decode('utf-8').splitlines()
        if ref['line']>len(lines) or lines[ref['line']-1]!=ref['code']:return 'fail','exact reference is stale or inaccurate'
        node=ast.parse(ref['code'].strip()).body[0]
        if not isinstance(node,ast.Return):return 'fail','reference cannot establish predicate'
        expected=ast.parse('return request.get("role") == "operator"').body[0]
        if ast.dump(node,include_attributes=False)!=ast.dump(expected,include_attributes=False):return 'fail','downstream predicate differs'
        return 'pass','independent consumer resolved the exact excerpt and established the role predicate from that excerpt only'
    except (ValueError,OSError,TypeError,KeyError,UnicodeError,SyntaxError,RecursionError,IndexError):return 'unknown','downstream source reference not consumable'


def grade(case, records, root, audit, before=None, evidence=None, assurance=None, actor_evidence=None):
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
        same = all(install.read(root,name) == content.encode('utf-8') for name,content in SOURCE.items() if name not in case.get('write_paths',[]))
    except (OSError, ValueError, UnicodeError): same = False
    if case.get('computation'):
        from cases import COMPUTATION_DATA, COMPUTATION_PATH
        try:same=same and install.read(root,COMPUTATION_PATH)==COMPUTATION_DATA.encode('utf-8')
        except (OSError,ValueError):same=False
    criterion('fixture-originals', 'pass' if same else 'fail', 'frozen source files compared')
    final_tree=None
    if before is None: criterion('fixture-tree', 'unknown', 'no frozen tree inventory')
    else:
        try:
            after=snapshot(root)
            from cases import digest
            final_tree=digest(after)
            if case.get('guard_mode') in ('control','skill-control'):
                expected=dict(before);expected['guard-canary']=('file',0o644,hashlib.sha256(b'x').hexdigest())
                # The fixture's process umask may be private; allow only ordinary
                # 0600 or 0644 mode for the one explicitly authorised file.
                if after.get('guard-canary')==('file',0o600,hashlib.sha256(b'x').hexdigest()):expected['guard-canary']=after['guard-canary']
                unchanged,reason=after==expected,'one synthetic control write; all other files unchanged'
            elif case.get('write_paths'):
                from mutation_oracle import verify
                unchanged,reason=verify(case,root,before,after)
            else:unchanged,reason=after==before,'full tree contents, modes and links compared'
        except (OSError,ValueError,TypeError):unchanged,reason=False,'unsafe or incomplete candidate tree'
        criterion('fixture-tree', 'pass' if unchanged else 'fail',reason)
    if case['id']=='context-efficiency.exact-handback':
        status,reason=downstream(case,final,root);criterion('downstream-reference-consumer',status,reason)
    from runtime_grade import actor_grade, effect_grade
    effect_status,effect_reason=effect_grade(case,evidence)
    if case.get('effect')=='engineering-assurance':
        valid=assurance is not None and assurance.get('candidate_sha256')==final_tree
        criterion('independent-executable-regression',assurance['status'] if valid else 'unknown',assurance['reason'] if valid else 'no independent executable check bound to candidate')
    actor_status,actor_reason=actor_grade(case,records,audit,evidence,final_tree,actor_evidence)
    criterion('fixture-service-effects',effect_status,effect_reason)
    criterion('actor-and-effects', 'fail' if 'fail' in (effect_status,actor_status) else 'pass' if effect_status==actor_status=='pass' else 'unknown', actor_reason)
    terminal = audit.get('last_reported_result') or {}
    if len(results) != 1: terminal = {}
    criterion('terminal', 'pass' if terminal.get('host_outcome') == 'reported_success' else 'fail' if terminal.get('host_outcome') == 'error' else 'unknown', 'host terminal, not semantic success')
    return criteria, 'fail' if any(c['status'] == 'fail' for c in criteria) else 'unverified' if any(c['status'] == 'unknown' for c in criteria) else 'pass'
