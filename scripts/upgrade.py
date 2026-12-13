#!/usr/bin/env python3
"""Verify predecessor ownership using only packaged, hash-bound renderer inputs."""
from contextlib import contextmanager
import hashlib
import base64
import os
import stat
import json
from pathlib import Path, PurePosixPath
import tempfile
import types
import zipfile
import io

# (installer version, compatibility ZIP SHA-256, original release ZIP SHA-256)
RELEASES = {'1.5.5': ('1.5.5', 'd374120b2afb9a0089066f306a5c38166f0c3e0ed9ccbe15b56a1266d5bee27b', '3b7169a3b040e209a1b3a3230a819344168989e868e3fd6c791c76b12577bda9'), '1.5.6-RC1': ('1.5.6', '23e6259e952be41d982b9c61031c0b31f82e027763f75b06b41cacb8a34c3a5f', '4635ac704502d187da13c4accb86c153387cb873c0c37d968ef234b17c33e46d'), '1.5.6-final': ('1.5.6', '2b5c16c555f5794dcd92e8ffe847a100b4e74af2249170f55d9dc409178accb9', '482fc20c4f1c3c0d64e0e51545d3bbd40e1051275cf4be7d93ff64ff8612f575'), '1.5.7-RC1': ('1.5.7', 'f6facd8373153cdef9f5dc96347242c0fa2fc0f6b66d0de404638c5e6d2f4af6', '638ba917384eec08d201775d015e53e126c4177326feda40672ddf2fa6d34528')}

RELEASES['1.5.7-final'] = ('1.5.7', '3d12dfd3044e93f52e2f3de5de306f3f03f406ae9e0025a5da65231ce9bf9a94', '4e5f4eefac13cb2fb6e9a87ff0293f58f82ed64ce67161a795493520ee6c5a74')

RELEASES['1.5.8-RC1'] = ('1.5.8', 'b01cbcdd5f61d3b8f452639799257e450652c6acc57c587d2d719aa2c9628eb3', '0832f2a13890e83bc61fa39137f81b65392f1d2f9c182fd094712ebdc3c2d725')

RELEASES['1.5.8-RC2'] = ('1.5.8', '25cb2a1c628892eb5e9a851b4679d20f4e964086fe7f035506d55b95bb433b72', 'c1b2fdd1e1bd79c11a9f0baf7047697a5c853415e0a218812078d79a4a29a2b0')

RELEASES['1.5.8-RC3'] = ('1.5.8', '65a6a0a1727806888f43044432a9e7e6b04dd516ad33c6ae900497d029c0ccdf', '698e5d0d3fdc1bac9c9bb2292a8bdceb1e753cbdbbd115059ce494ead79c7352')


RELEASES['1.5.8-RC4'] = ('1.5.8', '727e71f578fb09d979aca7091bfb7fb9d7b549ea5f423b5fdf52c3fa1718c6ca', 'bd92cd738e6b04ea010ad2185668435df0c4b68bc245d417a4f449e52495bf69')

RELEASES['1.5.8-RC5'] = ('1.5.8', 'fa595aa2a162cda25018434f1cb9ba7109cb2688523461056ac1d35339c30a5f', '6b2f68214dd48991c91a5fb48bdd1f11d5c7ba1c06f0ead9fd337316d87cfb1a')
RELEASES['1.5.8-RC6'] = ('1.5.8', '4d1424aab8c1f8fcd1b8af141461ce6087452582ad0433ee28c434c194ac0324', 'a6323d1ddb6d8f2877d928de0b3b2c4f9ad7b90c368e3a3b06857ef12bd2f6fe')

RELEASES['1.5.7-RC1-runtime-harness-revision5'] = ('1.5.7', '37a8688cdadd07c8958e9a8c96a1626e3f1a20cdc0992c37a7c03c879fd7025e', '0876d20495fec77b1ae98efe617f1863c87b6406835731482c001108010d5977')

RELEASES['1.5.7.1-RC1'] = ('1.5.7.1', '682b07fb95244908322297355b72cfff05446594b27d25e584c89f4e5bf8e0d4', '3f7afc43bede88302d26f98c684b0539c3d3edb9cb91f1c72be41115ecb06b23')

RELEASES['1.5.7.1'] = ('1.5.7.1', '1a29d5e3a92a84163e2aa76450bea0fe316a8f981ea8ccb3463930966905b646', 'e4eb61a93872382a979d481590b1799ccc23656a58fad1b3482ddc04a9e7a1bf')


RELEASES['1.5.7.2'] = ('1.5.7.2', '2ab6d7c38e92d06dae1dd084e72524fba0c698ee497f095a0cc2dae54d64c3f2', 'e56a8deb0b8ae0da7ac0e8074022640347038bfe684e1e91553cb375726b60d2')


RELEASES['1.5.7.3'] = ('1.5.7.3', 'f28e89349d9125b80c2131241478e04788f4cb94d78d7000f7547a49c386148c', 'a4b7d13dbb55e87936bbac6e417bc3900d9074bf8ca3bbb8b8ddb48a5c2ca5ad')


RELEASES['1.5.7.4'] = ('1.5.7.4', '1dbbe73d366c089861dec8a2f6cf003796a9bdec8da10da400e580d6c4832f08', '83d03c39296ecc6f24856f8391b39ff88665bd1bbf4d633d1a13cf8ed575d405')


@contextmanager
def renderer(base, label):
    if label not in RELEASES:
        raise ValueError('Unsupported predecessor release')
    path = base / 'compat' / (label + '.zip')
    with path.open('rb') as stream:
        data = stream.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != RELEASES[label][1]:
        raise ValueError('Predecessor renderer snapshot integrity failure')
    with tempfile.TemporaryDirectory(prefix='tokenmiser-renderer-') as folder:
        private = Path(folder)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            seen = set()
            for entry in archive.infolist():
                rel = PurePosixPath(entry.filename)
                if (rel.is_absolute() or '..' in rel.parts or str(rel) != entry.filename
                        or entry.filename in seen or entry.is_dir()
                        or not (entry.filename == 'scripts/install.py' or entry.filename.startswith(('templates/', 'skills/tokenmiser-knowledge/')))):
                    raise ValueError('Unexpected predecessor snapshot inventory')
                seen.add(entry.filename)
                dst = private / entry.filename
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(archive.read(entry))
        source = private / 'scripts/install.py'
        module = types.ModuleType('tokenmiser_predecessor')
        module.__file__ = str(source)
        # Only shipped, hash-verified code is executed; no executable path comes from the manifest.
        exec(compile(source.read_bytes(), str(source), 'exec'), module.__dict__)
        if module.VERSION != RELEASES[label][0] or module.PRODUCT != 'TokenMiser':
            raise ValueError('Predecessor identity mismatch')
        yield module


def match(base, root, raw, current, stack):
    """Return exactly one verified ownership contract, with complete existing bytes.

    Caller holds the harness lock. Do not use a manifest as a trust anchor or repair
    missing prior files. Current-release reconfiguration is idempotent via upgrade.
    """
    if raw is None:
        raise ValueError('No managed installation; use install for a fresh harness')
    obj = json.loads(raw, object_pairs_hook=current.unique, parse_constant=current.reject_constant)
    if not isinstance(obj, dict) or obj.get('product') != current.PRODUCT or not isinstance(obj.get('version'), str):
        raise ValueError('Unsupported predecessor ownership')
    candidates = []
    try:
        current_raw, owned = current.state(root)
    except (ValueError, TypeError, KeyError):
        pass
    else:
        if current_raw == raw and owned:
            candidates.append(('current', current, owned))
    if not candidates:
        for label, (version, _, _) in RELEASES.items():
            if version != obj['version']:
                continue
            old = stack.enter_context(renderer(base, label))
            try:
                old_raw, owned = old.state(root)
            except (ValueError, TypeError, KeyError):
                continue
            if old_raw == raw and owned:
                candidates.append((label, old, owned))
    verified = []
    errors = []
    for label, old, owned in candidates:
        try:
            for rel, expected in owned['files'].items():
                data = current.read(root, rel)
                if data is None or current.digest(data) != expected:
                    raise ValueError(f'Upgrade requires complete unchanged predecessor file: {rel}')
            # The embedded AGENTS.md block is not covered by files; verify its actual bytes too.
            changes = old.plan(root, 'check', owned['config'], raw, owned)
            if any(before != after for rel, before, after in changes if rel != current.STATE):
                raise ValueError('Predecessor check requires changes; restore owning state before upgrade')
            verified.append((label, old, owned))
        except (ValueError, TypeError, KeyError) as exc:
            errors.append(str(exc))
    if len(verified) != 1:
        if len(candidates) == 1 and errors:
            raise ValueError(errors[0])
        raise ValueError('No unique supported predecessor ownership contract; restore exact owning release or reconcile drift')
    label, old, owned = verified[0]
    if current.read(root, current.STATE) != raw:
        raise ValueError('Ownership changed during upgrade preflight')
    return label, old, owned


def migrate(label, config, roles):
    """Preserve configuration; make necessary old-policy transitions explicit."""
    result = dict(config)
    notes = []
    if label not in ('current', '1.5.7-final', '1.5.8-RC1', '1.5.8-RC2', '1.5.8-RC3', '1.5.8-RC4', '1.5.8-RC5', '1.5.8-RC6', '1.5.7-RC1-runtime-harness-revision5', '1.5.7.1-RC1', '1.5.7.1', '1.5.7.2', '1.5.7.3', '1.5.7.4'):
        if label != '1.5.7-RC1' and 'task-clerk' in roles and not result.get('inherit_mcp', False):
            # Previous explicit profile had no inherited backend when task_tools was absent.
            result.setdefault('task_tools', [])
        if label != '1.5.7-RC1' and not result.get('inherit_mcp', False):
            notes.append('Old explicit read-only dontAsk policy becomes default; use --permission-mode dontAsk only if intended.')
        if not result.get('legacy_inherit') and 'mcp_servers' not in result and (result.get('inherit_mcp') or ('task-clerk' in roles and 'task_tools' not in result)):
            notes.append('Unverified all-server selector replaced by the named CBM registration; explicitly list other MCP servers or opt into legacy inheritance.')
        if 'task_tools' in result:
            if label != '1.5.7-RC1' and result.get('inherit_mcp'):
                notes.append('Previously dormant exact task tool list becomes active; use --inherit-task-mcp or an independent task profile to change it.')
            notes.append('Exact Task-Clerk tools no longer inherit code-role CBM query selections.')
    if label not in ("current", "1.5.7.2", "1.5.7.3", "1.5.7.4"):
        notes.append("Unspecified Investigator, Reviewer and Documentarian shell profiles now default to inherited Bash; explicit profiles and host permissions are preserved.")
    if label not in ("current", "1.5.7.4") and "task-clerk" in roles and "task-clerk" not in result.get("shell_profiles", {}):
        notes.append("Task-Clerk now defaults to inherited Bash for read-only local computation; host permissions and backend authority are unchanged.")
    return result, notes


# Optional, explicitly requested private recovery plan. No recorder/knowledge/CBM
# data is captured. AGENTS.md can contain sensitive user text; keep the bundle private.
MAX_RECOVERY = 96 * 1024 * 1024
MAX_PLAN_BYTES = 64 * 1024 * 1024
MAX_FILE = 16 * 1024 * 1024


def backup_path(path, root, base, existing=False):
    if path is None or not path.is_absolute() or '..' in path.parts or path == Path(path.anchor):
        raise ValueError('Use an absolute physical recovery directory')
    parent = path.parent.resolve(strict=True)
    if parent != path.parent or path.is_symlink() or path == root or root in path.parents or path == base or base in path.parents:
        raise ValueError('Recovery directory must be physical and outside target/source')
    st = parent.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o022:
        raise ValueError('Recovery parent must be owner-controlled and not group/other writable')
    if existing:
        st = path.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise ValueError('Recovery directory must be private and owned by this user')
    elif path.exists():
        raise ValueError('Recovery directory already exists; choose a new directory')
    return path


def encoded(data):
    return None if data is None else base64.b64encode(data).decode('ascii')


def decode(value):
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > (MAX_FILE + 2) // 3 * 4:
        raise ValueError('Invalid recovery file encoding')
    try:
        result = base64.b64decode(value, validate=True)
    except (ValueError, UnicodeError) as exc:
        raise ValueError('Invalid recovery file encoding') from exc
    if len(result) > MAX_FILE or encoded(result) != value:
        raise ValueError('Noncanonical or oversized recovery file encoding')
    return result


def plan_digest(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()


def mode_of(current, root, rel, data):
    return None if data is None else stat.S_IMODE(current.safe(root, rel).lstat().st_mode)


def create_backup(path, root, base, current, source_release, changes):
    path = backup_path(path, root, base)
    if sum(len(v) for _, old, new in changes for v in (old, new) if v is not None) > MAX_PLAN_BYTES:
        raise ValueError('Recovery plan exceeds size limit')
    entries = []
    for rel, before, after in changes:
        if current.read(root, rel) != before:
            raise ValueError(f'Concurrent change before recovery snapshot: {rel}')
        mode = mode_of(current, root, rel, before)
        entries.append({'path': rel, 'before': encoded(before), 'after': encoded(after),
                        'before_mode': mode, 'after_mode': None if after is None else mode if mode is not None else 0o600})
    st = root.stat()
    record = {'format': 1, 'source_release': source_release, 'destination_release': current.RELEASE,
              'root': str(root), 'root_device': st.st_dev, 'root_inode': st.st_ino,
              'layout': current.layout(root), 'entries': entries}
    blob = (json.dumps({'record': record, 'sha256': plan_digest(record)}, ensure_ascii=True, sort_keys=True) + '\n').encode('ascii')
    if len(blob) > MAX_RECOVERY:
        raise ValueError('Recovery plan exceeds size limit')
    path.mkdir(mode=0o700)
    # Exclusive creation, private permissions; do not overwrite any existing backup.
    os.chmod(path, 0o700)
    fd = os.open(path / 'recovery.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(blob)
        stream.flush()
        os.fsync(stream.fileno())
    for directory in (path, path.parent):
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return {e['path']: e['after_mode'] for e in entries if e['after_mode'] is not None}


def read_backup(path, root, base, current):
    path = backup_path(path, root, base, existing=True)
    file = path / 'recovery.json'
    st = file.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.geteuid() or st.st_mode & 0o077 or st.st_size > MAX_RECOVERY:
        raise ValueError('Unsafe recovery plan file')
    def identity(s):
        return (s.st_dev, s.st_ino, s.st_size, s.st_mode, s.st_uid, s.st_nlink, s.st_mtime_ns, s.st_ctime_ns)
    fd = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if identity(st) != identity(os.fstat(stream.fileno())):
            raise ValueError('Recovery plan changed before reading')
        raw = stream.read(MAX_RECOVERY + 1)
        if len(raw) > MAX_RECOVERY or identity(st) != identity(os.fstat(stream.fileno())) or identity(st) != identity(file.lstat()):
            raise ValueError('Recovery plan changed during reading')
    obj = json.loads(raw, object_pairs_hook=current.unique, parse_constant=current.reject_constant)
    if not isinstance(obj, dict) or set(obj) != {'record', 'sha256'} or not isinstance(obj['record'], dict) or obj['sha256'] != plan_digest(obj['record']):
        raise ValueError('Recovery plan integrity mismatch')
    r = obj['record']
    expected_fields = {'format', 'source_release', 'destination_release', 'root', 'root_device', 'root_inode', 'layout', 'entries'}
    st = root.stat()
    if (set(r) != expected_fields or type(r['format']) is not int or r['format'] != 1
            or not isinstance(r['source_release'], str) or r['source_release'] not in (*RELEASES, 'current')
            or r['destination_release'] != current.RELEASE or r['root'] != str(root)
            or type(r['root_device']) is not int or type(r['root_inode']) is not int
            or (r['root_device'], r['root_inode']) != (st.st_dev, st.st_ino) or r['layout'] != current.layout(root)):
        raise ValueError('Recovery plan belongs to a different release, harness or layout')
    allowed = current.ALL_FILES | {current.STATE, current.AGENTS_MD}
    if not isinstance(r['entries'], list) or not 1 <= len(r['entries']) <= len(allowed):
        raise ValueError('Invalid recovery inventory')
    entries = {}
    total = 0
    for e in r['entries']:
        if (not isinstance(e, dict) or set(e) != {'path','before','after','before_mode','after_mode'}
                or not isinstance(e['path'], str) or e['path'] not in allowed or e['path'] in entries):
            raise ValueError('Invalid or duplicate recovery path')
        before, after = decode(e['before']), decode(e['after'])
        total += sum(len(v) for v in (before, after) if v is not None)
        if total > MAX_PLAN_BYTES:
            raise ValueError('Recovery plan exceeds size limit')
        bm, am = e['before_mode'], e['after_mode']
        for data, mode in ((before, bm), (after, am)):
            if (data is None and mode is not None) or (data is not None and (type(mode) is not int or not 0 <= mode <= 0o7777)):
                raise ValueError('Invalid recovery file mode')
        if am != (None if after is None else bm if bm is not None else 0o600):
            raise ValueError('Recovery plan changes existing modes')
        entries[e['path']] = (before, after, bm, am)
    if current.STATE not in entries or any(v is None for v in entries[current.STATE][:2]):
        raise ValueError('Missing predecessor or destination ownership manifest')
    return r, entries


def rollback_plan(path, root, base, current, stack):
    """Reconstruct the exact forward plan with trusted renderers before reversing it.

    Accept only the original or planned post-upgrade bytes/modes for each path.
    This handles a crash between file replacements without adopting drift.
    """
    r, entries = read_backup(path, root, base, current)
    old_raw, new_raw = entries[current.STATE][:2]
    # Re-render in a disposable physical harness with identical logical layout.
    with tempfile.TemporaryDirectory(prefix='tokenmiser-recovery-') as folder:
        stage = Path(folder)
        for logical, physical in r['layout'].items():
            if logical != physical:
                (stage / physical).mkdir(parents=True, exist_ok=True)
                link = stage / logical
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(os.path.relpath(stage / physical, link.parent), target_is_directory=True)
        for rel, (before, _, _, _) in entries.items():
            if before is not None:
                dst = current.safe(stage, rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(before)
        label, previous, owned = match(base, stage, old_raw, current, stack)
        if label != r['source_release']:
            raise ValueError('Recovery predecessor identity mismatch')
        desired = json.loads(new_raw, object_pairs_hook=current.unique, parse_constant=current.reject_constant)
        if not isinstance(desired, dict) or desired.get('schema') != 4 or desired.get('release_id') != current.RELEASE or desired.get('version') != current.VERSION:
            raise ValueError('Invalid recovery destination manifest')
        forward = current.plan(stage, 'install', desired['config'], old_raw, owned,
                               desired['agents_md'] is not None, desired['roles'], previous=previous)
        if {rel: (before, after) for rel, before, after in forward} != {rel: v[:2] for rel, v in entries.items()}:
            raise ValueError('Recovery plan does not reproduce exact trusted ownership transition')
        # Check fresh competing definitions/commands in the actual harness.
        if any(current.read(root, rel) is not None for rel in ('.claude/investigator-install.json', '.claude/rules/investigator-delegation.md')):
            raise ValueError('Recovery refused competing legacy ownership')
        current.conflicts(root, owned['roles'])
        if current.AGENTS_MD not in entries:
            outside = current.read(root, current.AGENTS_MD)
            if outside is not None:
                previous.valid_document(outside)
                previous.reject_duplicate(outside, owned['roles'])
    reverse = []
    modes = {}
    # Preserve forward ordering with the old ownership manifest committed last.
    for rel in [p for p in entries if p != current.STATE] + [current.STATE]:
        before, after, bm, am = entries[rel]
        actual = current.read(root, rel)
        actual_mode = mode_of(current, root, rel, actual)
        if (actual, actual_mode) not in ((before, bm), (after, am)):
            raise ValueError(f'Recovery refused modified or unexpected file: {rel}')
        reverse.append((rel, actual, before))
        if bm is not None:
            modes[rel] = bm
    return reverse, modes, r['source_release']
