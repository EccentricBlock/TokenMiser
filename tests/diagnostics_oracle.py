#!/usr/bin/env python3
"""Evaluate trusted fixture unittest suites against reference and isolated mutants.
Not a sandbox. Never execute untrusted tests on a sensitive host. Fixture-only.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parent / 'fixtures/diagnostics-demo'
MUTATIONS = {
    'tenant_bypass': ("or actor.get('tenant') != state['tenant']", 'or False'),
    'role_bypass': ("actor.get('role') != 'writer'", 'False'),
    'bool_accepted': ('type(amount) is not int', 'not isinstance(amount, int)'),
    'zero_accepted': ('amount <= 0', 'amount < 0'),
    'blank_id_accepted': ('not request_id.strip()', 'not request_id'),
    'limit_off_by_one': ("amount > state['remaining']", "amount >= state['remaining']"),
    'replay_conflict_accepted': ("return state['reservations'][request_id] == amount", 'return True'),
    'replay_double_charge': ("return state['reservations'][request_id] == amount", "state['remaining'] -= amount\n        return state['reservations'][request_id] == amount"),
    'missing_record': ("state['reservations'][request_id] = amount", 'pass'),
    'deny_all': ('    return True\n', '    return False\n'),
}
RUNNER = '''import json, unittest, sys
class TrackingResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.started = []
    def startTest(self, test):
        self.started.append(test.id())
        super().startTest(test)
suite = unittest.defaultTestLoader.discover('tests')
r = unittest.TextTestRunner(stream=sys.stderr, verbosity=1, resultclass=TrackingResult).run(suite)
print(json.dumps(dict(count=r.testsRun, ids=sorted(r.started), failures=len(r.failures), errors=len(r.errors), skips=len(r.skipped), expected_failures=len(r.expectedFailures), unexpected_successes=len(r.unexpectedSuccesses))))
'''


def variants(source):
    yield 'reference', source
    for name, (old, new) in MUTATIONS.items():
        if source.count(old) != 1:
            raise ValueError(f'Mutation anchor not unique: {name}')
        yield name, source.replace(old, new, 1)


def validate_test_tree(tests):
    # Avoid dereferencing links or reading special objects when copying a suite.
    # Trusted, quiescent local fixture only; not a defence against concurrent swaps.
    if not tests.is_dir() or tests.is_symlink():
        raise ValueError('Expected a physical test directory')
    for path in tests.rglob('*'):
        mode = path.lstat()
        if not (stat.S_ISDIR(mode.st_mode) or (stat.S_ISREG(mode.st_mode) and mode.st_nlink == 1)):
            raise ValueError('Unsafe fixture entry: ' + str(path))


def test_snapshot(root):
    validate_test_tree(root)
    return {path.relative_to(root).as_posix(): (stat.S_IMODE(path.lstat().st_mode),
                hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None)
            for path in root.rglob('*')}


def execute(source, tests):
    with tempfile.TemporaryDirectory(prefix='diagnostics-oracle-') as tmp:
        root = Path(tmp)
        (root / 'quota.py').write_text(source, encoding='utf-8')
        shutil.copytree(tests, root / 'tests', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        try:
            prior = test_snapshot(root / 'tests')
            subject = root / 'quota.py'
            subject_mode = stat.S_IMODE(subject.lstat().st_mode)
            proc = subprocess.run([sys.executable, '-B', '-c', RUNNER], cwd=root,
                                  capture_output=True, text=True, timeout=15, check=False)
            st = subject.lstat()
            if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or stat.S_IMODE(st.st_mode) != subject_mode
                    or subject.read_bytes() != source.encode('utf-8') or test_snapshot(root / 'tests') != prior):
                return {'error': 'subject or test suite changed during evaluation'}
            if proc.returncode:
                return {'error': 'runner failed', 'exit': proc.returncode}
            result = json.loads(proc.stdout.splitlines()[-1])
            keys = {'count', 'failures', 'errors', 'skips', 'expected_failures', 'unexpected_successes'}
            if (not isinstance(result, dict) or set(result) != keys | {'ids'}
                    or any(type(result[k]) is not int or result[k] < 0 for k in keys)
                    or not isinstance(result['ids'], list) or len(result['ids']) != result['count']
                    or any(not isinstance(v, str) or not v for v in result['ids'])
                    or len(set(result['ids'])) != len(result['ids'])):
                raise ValueError('Invalid result')
            return result
        except (subprocess.TimeoutExpired, ValueError, IndexError, TypeError, OSError, RecursionError) as exc:
            return {'error': type(exc).__name__}


def evaluate(tests):
    tests = Path(tests)
    validate_test_tree(tests)
    source = (BASE / 'quota.py').read_text(encoding='utf-8')
    results = {}
    ref_ids = None
    for name, variant in variants(source):
        outcome = execute(variant, tests)
        if name == 'reference':
            valid = ('error' not in outcome and outcome['count'] > 0 and
                     not any(outcome[k] for k in ('failures', 'errors', 'skips', 'expected_failures', 'unexpected_successes')))
            results[name] = {'status': 'pass' if valid else 'invalid', **outcome}
            if not valid:
                break
            ref_ids = outcome['ids']
        else:
            valid = ('error' not in outcome and outcome['ids'] == ref_ids and
                     not any(outcome[k] for k in ('errors', 'skips', 'expected_failures', 'unexpected_successes')))
            status = ('killed' if outcome['failures'] else 'survived') if valid else 'invalid'
            results[name] = {'status': status, **outcome}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tests', type=Path, help='Trusted unittest tests directory')
    args = parser.parse_args()
    try:
        result = evaluate(args.tests)
    except (OSError, ValueError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if (len(result) == len(MUTATIONS)+1 and result['reference']['status'] == 'pass'
                 and all(v['status'] == 'killed' for k, v in result.items() if k != 'reference')) else 1


if __name__ == '__main__':
    sys.exit(main())
