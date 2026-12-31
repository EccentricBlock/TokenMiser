"""Offline native OKF validation using the supplied, unmodified upstream checker.

Validate only a bounded private snapshot; never run bundle code, follow a URI,
or expose upstream diagnostic prose (which can include sensitive metadata).
The managed YAML 1.2 parser runs first. A semantic shadow of frontmatter using
JSON-compatible YAML prevents the upstream YAML 1.1 loader changing scalars.
"""
from datetime import datetime, timezone
from importlib.util import find_spec, module_from_spec, spec_from_file_location
from pathlib import Path
import sys
import tempfile

from knowledge_schema import canonical, fail, safe_path
from knowledge_yaml import frontmatter

VENDOR = Path(__file__).resolve().parents[1] / 'vendor' / 'okf' / 'validate.py'
MAX_SNAPSHOT = 32 * 1024 * 1024
MAX_FILES = 10000


def available():
    try:
        return VENDOR.is_file() and find_spec('yaml') is not None and find_spec('ruamel.yaml') is not None
    except (ImportError, ValueError):
        return False


def _checker():
    if not available():
        fail('$.native', 'DEPENDENCY_MISSING')
    name = '_tokenmiser_vendored_okf_validator'
    if name not in sys.modules:
        spec = spec_from_file_location(name, VENDOR)
        module = module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except (Exception, SystemExit):
            sys.modules.pop(name, None)
            fail('$.native', 'DEPENDENCY_MISSING')
    return sys.modules[name]


def report(files):
    """Return only counts/codes; native warnings are distinct from errors.

    This is a managed snapshot adapter, not a generic arbitrary-bundle scanner.
    Frontmatter accepted by the managed parser is represented without coercion
    for the unmodified upstream checker. Reserved files retain their raw bytes.
    """
    checker = _checker()
    if type(files) is not dict or not files or len(files) > MAX_FILES:
        fail('$.snapshot', 'LIMIT_EXCEEDED')
    total = 0
    if 'index.md' not in files:
        fail('$.index', 'VALIDATION_FAILED')
    with tempfile.TemporaryDirectory(prefix='tokenmiser-okf-') as tmp:
        root = Path(tmp)
        for path, raw in sorted(files.items()):
            if not isinstance(path, str) or not safe_path(path) or any(p.startswith('.') for p in Path(path).parts) or not path.endswith('.md'):
                fail('$.path', 'SCOPE_DENIED')
            if type(raw) is not bytes:
                fail('$.snapshot', 'INVALID_SCHEMA')
            total += len(raw)
            if total > MAX_SNAPSHOT or len(raw) > 1024 * 1024:
                fail('$.snapshot', 'LIMIT_EXCEEDED')
            if path == 'index.md' or Path(path).name not in ('index.md', 'log.md'):
                meta, body = frontmatter(raw, limit=1024*1024)
                if path == 'index.md' and meta.get('okf_version') != '0.3':
                    fail('$.version', 'UNSUPPORTED_VERSION')
                # Canonical JSON strings/numbers are unambiguous for both YAML loaders.
                raw = b'---\n' + canonical(meta) + b'\n---\n' + body.encode('utf-8')
            else:
                raw.decode('utf-8')
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with target.open('xb') as stream:
                stream.write(raw)
            target.chmod(0o600)
        check = checker.Checker(root, datetime.now(timezone.utc))
        check.run()
        return {'okf_version': check.okf_version, 'files_checked': check.files_checked,
                'errors': sorted(f.code for f in check.findings if f.level == 'error'),
                'warnings': sorted(f.code for f in check.findings if f.level == 'warning'),
                'info': sorted(f.code for f in check.findings if f.level == 'info')}


def validate_snapshot(files):
    result = report(files)
    # Managed publication deliberately refuses warnings, not just native errors.
    # No parser or checker result grants semantic assurance.
    return not result['errors'] and not result['warnings']
