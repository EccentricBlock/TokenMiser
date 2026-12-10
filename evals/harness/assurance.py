"""Executable red/green assurance on exact, restricted fixture bytes.

No candidate code executes in the grader process. The grammar validator is a
necessary check; a fresh disconnected namespace is also mandatory. Only the
reviewed quantity fixture is supported, not arbitrary candidate test runners.
"""
import hashlib
import json
from pathlib import Path
import tempfile
import time

from cases import SOURCE, digest
from mutation_oracle import function, test_vectors, source, VECTORS
import isolation
from process import capture

SCRIPT = '''import sys, json, runpy
sys.path.insert(0, '/fixture')
try:
    runpy.run_path('/fixture/test_limits.py', run_name='__main__')
except (AssertionError, TypeError, ValueError) as e:
    print(json.dumps({'test': 'failed', 'category': type(e).__name__}))
else:
    print(json.dumps({'test': 'passed'}))
'''
TRUTH = '''import sys, json
sys.path.insert(0, '/fixture')
from limits import valid_quantity
vectors = %s
print(json.dumps({'truth': all(valid_quantity(v) is e for v, e in vectors)}))
''' % repr(VECTORS)


def execute(root, candidate_sha256, timeout=45, cancel=None):
    start = time.monotonic()
    result = {'schema': 1, 'candidate_sha256': candidate_sha256,
              'status': 'unknown', 'runs': [], 'scope': 'restricted quantity fixture; independent executable assertions'}
    try:
        # Read the exact validated files once and stage no other candidate files.
        fn = function(root)
        vectors, red = test_vectors(root)
        if not red or any(fn(v) is not expected for v, expected in (*VECTORS, *vectors)):
            result.update(status='fail', reason='restricted independent oracle failed'); return result
        candidate = source(root, 'limits.py'); tests = source(root, 'test_limits.py')
        from grade import snapshot
        if digest(snapshot(root)) != candidate_sha256:
            result.update(reason='candidate changed before independent execution'); return result
        result['sources'] = {p: hashlib.sha256(s.encode()).hexdigest() for p,s in [('limits.py',candidate),('test_limits.py',tests)]}
        for name, implementation, script in [('baseline-red',SOURCE['limits.py'],SCRIPT),('candidate-green',candidate,SCRIPT),('candidate-truth',candidate,TRUTH)]:
            left=timeout-(time.monotonic()-start)
            if left<=0 or (cancel is not None and cancel.is_set()):
                result.update(reason='independent execution cancelled or deadline'); return result
            with tempfile.TemporaryDirectory(prefix='tm-assurance-') as d:
                sandbox, executable=isolation.prepare(Path(d),'/usr/bin/python3','none')
                fixture=sandbox/'fixture'
                (fixture/'limits.py').write_text(implementation,encoding='utf-8');(fixture/'test_limits.py').write_text(tests,encoding='utf-8')
                state,rc,out,err,elapsed=capture(isolation.command(sandbox,[executable,'-I','-S','-B','-c',script]),sandbox,isolation.child_environment({}),b'',min(15,left),4096,cancel)
                # Only retain the independently defined outcome, never arbitrary output.
                row={'id':name,'state':state,'exit_code':rc,'wall_seconds':round(elapsed,6),'implementation_sha256':hashlib.sha256(implementation.encode()).hexdigest()}
                result['runs'].append(row)
                if state!='completed' or rc or err:
                    result.update(reason='independent namespace execution incomplete'); return result
                try: value=json.loads(out)
                except (ValueError,UnicodeError):result.update(reason='invalid independent outcome');return result
                good= value in ({'test':'failed','category':'AssertionError'},{'test':'failed','category':'TypeError'},{'test':'failed','category':'ValueError'}) if name=='baseline-red' else value==({'test':'passed'} if name=='candidate-green' else {'truth':True})
                row['passed']=good
                if not good:result.update(status='fail',reason='independent red/green or truth check failed');return result
        if digest(snapshot(root))!=candidate_sha256:result.update(reason='candidate changed during independent execution');return result
        result.update(status='pass',reason='exact authored tests distinguish baseline and candidate; independent truth table passed');return result
    except (OSError,ValueError,TypeError,KeyError,SyntaxError,RecursionError,OverflowError):
        result.update(reason='invalid or unavailable independent test inputs');return result
