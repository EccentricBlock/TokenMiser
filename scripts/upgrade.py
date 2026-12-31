#!/usr/bin/env python3
"""Upgrade any earlier TokenMiser installation, with a recovery bundle for rollback.

Library for ``install.py upgrade`` and command line:
``upgrade.py --target DIR [--backup-dir DIR] [--ignore-hashes] [--dry-run]``.
"""
import argparse
import base64
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import zipfile

# (installer version, compatibility ZIP SHA-256, original release ZIP SHA-256)
# The third value is not read; None where no original release archive exists.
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


RELEASES['1.5.7.3'] = ('1.5.7.3', '7c9118212750997294ae8518f785f1307f0b997c742803cb2ddc90672097db7a', 'a4b7d13dbb55e87936bbac6e417bc3900d9074bf8ca3bbb8b8ddb48a5c2ca5ad')


# No commit holds a 1.5.7.4 release; its installations take the manifest path.
RELEASES['1.5.7.5'] = ('1.5.7.5', '56c00280b2aa2e6ac4077dad8733e0d19c1d2111870110ae2398e52b5a541285', None)


# Two states of 1.6-Beta1 share one release identity. db637f2 is the branch head before the review and live-trial
# fixes; the plain label is the final state (7873172). Which one an installation matches is decided by its files.
RELEASES['1.6-Beta1-db637f2'] = ('1.6-Beta1', 'a5c7a75754aad1b656f714c535cd135878a4fe6b9a508188949f65582d684ede', None)
RELEASES['1.6-Beta1'] = ('1.6-Beta1', '62f4b3cb4f409b3d1db9683a444ab133114b767cd5e0422717019a69343ae02f', None)

# The 1.6-RC1 release commit (2715e89).
RELEASES['1.6-RC1'] = ('1.6-RC1', 'a896ad6bf5492e94fab1318c4e234e5814a77c28a8b5135905e853aeb6ffc673', None)


@contextmanager
def renderer(base, label):
    if label not in RELEASES:
        raise ValueError('Unsupported predecessor release')
    path = base / 'compat' / (label + '.zip')
    try:
        with path.open('rb') as stream:
            data = stream.read(2 * 1024 * 1024 + 1)
    except OSError as exc:
        raise ValueError(f'The release snapshot compat/{label}.zip is missing or unreadable ({exc.strerror or type(exc).__name__}); '
                         'the release archive must include its compat/ directory. Restore it from the release archive, or upgrade without it '
                         'with --ignore-hashes and --backup-dir') from exc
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
                        or not (entry.filename == 'scripts/install.py' or entry.filename.startswith(('templates/', 'skills/tokenmiser-knowledge/', 'skills/tokenmiser-tasks/')))):
                    raise ValueError('Unexpected predecessor snapshot inventory')
                seen.add(entry.filename)
                dst = private / entry.filename
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(archive.read(entry))
        source = private / 'scripts/install.py'
        module = ModuleType('tokenmiser_predecessor')
        module.__file__ = str(source)
        # Only shipped, hash-verified code is executed; no executable path comes from the manifest.
        exec(compile(source.read_bytes(), str(source), 'exec'), module.__dict__)
        if module.VERSION != RELEASES[label][0] or module.PRODUCT != 'TokenMiser':
            raise ValueError('Predecessor identity mismatch')
        yield module


def mismatches(root, current, owned):
    """List every owned file that is missing or differs from the recorded checksum."""
    result = []
    for rel, expected in sorted(owned['files'].items()):
        data = current.read(root, rel)
        if data is None or current.digest(data) != expected:
            result.append(f'{rel} ({"missing" if data is None else "modified"})')
    return result


FLAG_HINT = ('; --ignore-hashes with --backup-dir overwrites edited or missing managed files '
             'and skips this check (the backup is the only way to get local edits back)')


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
            mismatched = mismatches(root, current, owned)
            if mismatched:
                raise ValueError('Upgrade requires complete unchanged predecessor files: ' + ', '.join(mismatched) + FLAG_HINT)
            # The embedded AGENTS.md block is not covered by files; verify its actual bytes too.
            changes = old.plan(root, 'check', owned['config'], raw, owned)
            if any(before != after for rel, before, after in changes if rel != current.STATE):
                raise ValueError('Predecessor check requires changes; restore owning state before upgrade' + FLAG_HINT)
            verified.append((label, old, owned))
        except (ValueError, TypeError, KeyError) as exc:
            errors.append(str(exc))
    if len(verified) != 1:
        if len(candidates) == 1 and errors:
            raise ValueError(errors[0])
        if obj['version'] in registered_versions(current):
            raise ValueError(f'No unique supported predecessor ownership contract: release {obj["version"]} is registered, '
                             'but this installation matches none of its snapshots; restore the exact owning release or reconcile the drift' + FLAG_HINT)
        raise ValueError('No unique supported predecessor ownership contract; restore exact owning release or reconcile drift' + FLAG_HINT)
    label, old, owned = verified[0]
    if current.read(root, current.STATE) != raw:
        raise ValueError('Ownership changed during upgrade preflight')
    return label, old, owned


VERSION_TEXT = re.compile(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,63}')
SHA256_TEXT = re.compile(r'[a-f0-9]{64}')
MANIFEST_FIELDS = frozenset({'product', 'schema', 'version', 'release_id', 'config', 'files', 'layout', 'roles', 'agents_md'})
VERIFICATIONS = ('snapshot', 'manifest', 'ignore-hashes')


def registered_versions(current):
    """Versions whose installations are verified against a release snapshot (or the current release)."""
    return {version for version, _, _ in RELEASES.values()} | {current.VERSION}


def version_key(text):
    """Order key for versions such as 1.5.7.4, 1.5.8-RC1 or 1.6-Beta1; None if not orderable."""
    found = re.fullmatch(r'(\d+(?:\.\d+)*)(?:-(Beta|RC)(\d+))?', text)
    if not found:
        return None
    numbers = [int(n) for n in found[1].split('.')]
    while numbers and numbers[-1] == 0:
        numbers.pop()
    return tuple(numbers), {'Beta': 0, 'RC': 1, None: 2}[found[2]], int(found[3] or 0)


def direction(source, target):
    """Return 'older', 'same' or 'newer' for source relative to target; None if they cannot be ordered."""
    a, b = version_key(source), version_key(target)
    if a is None or b is None:
        return None
    return 'older' if a < b else 'newer' if a > b else 'same'


def read_manifest(root, raw, current, requested=None):
    """Shape-check an ownership manifest of any release, trusting nothing in it.

    Requires product, a version string and files (path -> SHA-256). Roles, config and agents_md are
    optional; without roles the caller must state the selection. Returns (owned, schema).
    """
    if any(current.read(root, path) is not None for path in ('.claude/investigator-install.json', '.claude/rules/investigator-delegation.md')):
        raise ValueError('Foreign installation present; uninstall it with its own installer first')
    obj = json.loads(raw, object_pairs_hook=current.unique, parse_constant=current.reject_constant)
    if (not isinstance(obj, dict) or not {'product', 'version', 'files'} <= set(obj) or set(obj) - MANIFEST_FIELDS
            or obj['product'] != current.PRODUCT or not isinstance(obj['version'], str)
            or not VERSION_TEXT.fullmatch(obj['version'])):
        raise ValueError('Unsupported ownership manifest shape')
    if 'schema' in obj and (type(obj['schema']) is not int or obj['schema'] not in (2, 3, 4)):
        raise ValueError('Unsupported ownership manifest schema')
    if 'release_id' in obj and not isinstance(obj['release_id'], str):
        raise ValueError('Unsupported ownership manifest shape')
    files = obj['files']
    if (not isinstance(files, dict) or any(not isinstance(k, str) or not isinstance(v, str) or not SHA256_TEXT.fullmatch(v)
                                           for k, v in files.items())):
        raise ValueError('Ownership manifest files must map paths to SHA-256 values')
    config = obj.get('config', {})
    if not isinstance(config, dict):
        raise ValueError('Unsupported ownership manifest shape')
    block = obj.get('agents_md')
    if block is not None:
        current.validate_block_metadata(block)
    if 'layout' in obj and obj['layout'] != current.layout(root):
        raise ValueError('Managed directory layout changed; restore original layout before proceeding')
    if 'roles' in obj:
        roles = obj['roles']
        if not isinstance(roles, list) or roles != current.resolve_roles(roles):
            raise ValueError('Invalid or non-closed manifest agent selection')
    elif requested is None:
        raise ValueError('The manifest records no agent selection; state it with --agents')
    else:
        roles = current.resolve_roles(requested)
    return {'files': dict(files), 'config': dict(config), 'roles': roles, 'agents_md': block}, obj.get('schema')


def lenient_label(version, current):
    """Name the migration rules for a version read from a manifest."""
    if version == current.VERSION:
        return 'current'
    labels = [label for label, (v, _, _) in RELEASES.items() if v == version]
    if labels:
        return labels[-1]
    # The one release without a snapshot keeps its own rules. Any other unregistered version gets a label that
    # contains a space, which no registry key can contain, so it is never taken for a known release.
    return version if version == '1.5.7.4' else f'unregistered {version}'


def select(base, root, raw, current, stack, ignore_hashes=False, requested=None):
    """Choose and run the verification for the installed release; never fall through to a weaker one.

    snapshot: a registered release is checked byte for byte against its renderer snapshot.
    manifest: any other release is checked against the checksums in its own manifest.
    ignore-hashes: no checksum comparison and no snapshot code. Path, ownership and layout checks remain.
    """
    if raw is None:
        raise ValueError('No managed installation; use install for a fresh harness')
    obj = json.loads(raw, object_pairs_hook=current.unique, parse_constant=current.reject_constant)
    if not isinstance(obj, dict) or obj.get('product') != current.PRODUCT or not isinstance(obj.get('version'), str):
        raise ValueError('Unsupported predecessor ownership')
    version = obj['version']
    if not ignore_hashes and version in registered_versions(current):
        label, previous, owned = match(base, root, raw, current, stack)
        return SimpleNamespace(label=label, previous=previous, owned=owned, verification='snapshot', version=version, schema=None)
    owned, schema = read_manifest(root, raw, current, requested)
    current.check_listed(owned)
    if not ignore_hashes:
        mismatched = mismatches(root, current, owned)
        if mismatched:
            raise ValueError(f'Release {version} has no snapshot, so its files were checked against its manifest. '
                             'Upgrade requires complete unchanged managed files: ' + ', '.join(mismatched) + FLAG_HINT)
    return SimpleNamespace(label=lenient_label(version, current), previous=None, owned=owned, version=version, schema=schema,
                           verification='ignore-hashes' if ignore_hashes else 'manifest')


TASK_BACKEND_NOTE = ('Task-Clerk now expects the `taskmaster` command unless the brief says `BACKEND: linear`, and never falls back from one backend to the other. '
                     'Only `taskmaster` and Linear task backends are supported. '
                     'Without taskmaster on the host and Bash allowed for Task-Clerk, a brief that does not name Linear is blocked.')
MODEL_NOTE = ('Opus and Sonnet agents now use 5.6. This needs Claude Code 2.1.354 or later. '
              'Opus 5.6 needs 30-day data retention unless your organisation qualifies under zero data retention.')
COMMAND_LIST_NOTE = ('Engineer and Diagnostics no longer use an approved-command list. '
                     'They run the documented build and test commands; any effect outside the checkout needs authority written in the brief.')
SELF_REVIEW_NOTE = ('Engineer and Documentarian may now commission a review of their own work, under the safeguards in the delegation rule.')

# (groups that make the notice relevant, notice). Printed only for an upgrade from an older release.
UPGRADE_NOTES = (({'task-clerk'}, TASK_BACKEND_NOTE),
                 ({'engineer', 'diagnostics', 'reviewer', 'tasks'}, MODEL_NOTE),
                 ({'engineer', 'diagnostics'}, COMMAND_LIST_NOTE),
                 ({'engineer', 'documentarian'}, SELF_REVIEW_NOTE))


# Both states of 1.6-Beta1, and 1.6-RC1, already shipped every change that UPGRADE_NOTES announces, so they get none
# of them. A manifest or --ignore-hashes upgrade from 1.6-Beta1 or 1.6-RC1 takes the plain label from lenient_label
# and is covered too.
NOTICES_SHIPPED = frozenset({'1.6-Beta1', '1.6-Beta1-db637f2', '1.6-RC1'})


def migrate(label, config, roles, lenient=None):
    result, notes = migrate_config(label, config, roles, lenient)
    if label != 'current' and label not in NOTICES_SHIPPED:
        notes.extend(text for groups, text in UPGRADE_NOTES if groups & set(roles))
    return result, notes


def migrate_config(label, config, roles, lenient=None):
    """Preserve configuration; make necessary old-policy transitions explicit.

    ``lenient`` is None for a snapshot-verified release. For a manifest read without a snapshot it is
    {'schema': int or None, 'allowed': recognised config keys, 'shell_roles': installed shell-profile roles}.
    """
    result = dict(config)
    notes = []
    if lenient is not None:
        dropped = sorted(k for k in result if k not in lenient['allowed'])
        for key in dropped:
            del result[key]
        if dropped:
            notes.append('Dropped unrecognised configuration keys: ' + ', '.join(ascii(k) for k in dropped))
        filled = [k for k in ('server', 'turns', 'tools') if k not in result]
        result.setdefault('server', 'codebase-memory-mcp')
        result.setdefault('turns', None)
        result.setdefault('tools', [])
        if filled:
            notes.append('Configuration keys missing from the manifest were set to the restrictive value: ' + ', '.join(filled))
        if lenient['schema'] == 4 and label not in RELEASES and label not in ('current', '1.5.7.4'):
            # Unknown release with a current-shape manifest: no old-profile rules apply and no
            # access that the old configuration did not record may be granted.
            profiles = dict(result.get('shell_profiles', {}))
            pinned = [r for r in lenient['shell_roles'] if r not in profiles]
            for role in pinned:
                profiles[role] = 'disabled'
            if pinned:
                result['shell_profiles'] = profiles
                notes.append('Shell profiles not recorded by the old release were set to disabled for: ' + ', '.join(pinned)
                             + '. Enable inherited Bash with install.py shell-profile if intended.')
            return result, notes
    if label not in ('current', '1.5.7-final', '1.5.8-RC1', '1.5.8-RC2', '1.5.8-RC3', '1.5.8-RC4', '1.5.8-RC5', '1.5.8-RC6', '1.5.7-RC1-runtime-harness-revision5', '1.5.7.1-RC1', '1.5.7.1', '1.5.7.2', '1.5.7.3', '1.5.7.4', '1.5.7.5', '1.6-Beta1-db637f2', '1.6-Beta1', '1.6-RC1'):
        if (label != '1.5.7-RC1' and 'task-clerk' in roles and not result.get('inherit_mcp', False)
                and 'task_mcp_mode' not in result and 'task_mcp_servers' not in result):
            # Previous explicit profile had no inherited backend when task_tools was absent. A recorded
            # independent selector already says what Task-Clerk gets and cannot sit beside an exact list.
            result.setdefault('task_tools', [])
        if label != '1.5.7-RC1' and not result.get('inherit_mcp', False):
            notes.append('Old explicit read-only dontAsk policy becomes default; use --permission-mode dontAsk only if intended.')
        if not result.get('legacy_inherit') and 'mcp_servers' not in result and (result.get('inherit_mcp') or ('task-clerk' in roles and 'task_tools' not in result)):
            notes.append('Unverified all-server selector replaced by the named CBM registration; explicitly list other MCP servers or opt into legacy inheritance.')
        if 'task_tools' in result:
            if label != '1.5.7-RC1' and result.get('inherit_mcp'):
                notes.append('Previously dormant exact task tool list becomes active; use --inherit-task-mcp or an independent task profile to change it.')
            notes.append('Exact Task-Clerk tools no longer inherit code-role CBM query selections.')
    if label not in ("current", "1.5.7.2", "1.5.7.3", "1.5.7.4", "1.5.7.5", "1.6-Beta1-db637f2", "1.6-Beta1", "1.6-RC1"):
        notes.append("Unspecified Investigator, Reviewer and Documentarian shell profiles now default to inherited Bash; explicit profiles and host permissions are preserved.")
    if label not in ("current", "1.5.7.4", "1.5.7.5", "1.6-Beta1-db637f2", "1.6-Beta1", "1.6-RC1") and "task-clerk" in roles and "task-clerk" not in result.get("shell_profiles", {}):
        notes.append("Task-Clerk now defaults to inherited Bash; host permissions and backend authority are unchanged.")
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


def created_directories(root, current, changes):
    """Physical directories (relative to the root) that applying ``changes`` creates: the absent parents of changed files."""
    found = set()
    for rel, before, after in changes:
        if before != after:
            found.update(parent.relative_to(root).as_posix() for parent in current.safe(root, rel).parents
                         if parent != root and root in parent.parents and not parent.exists())
    return sorted(found, key=lambda text: (text.count('/'), text))


def create_backup(path, root, base, current, source_release, changes, verification='snapshot'):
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
    if verification not in VERIFICATIONS:
        raise ValueError('Unknown upgrade verification')
    # Format 2 adds the verification kind. For manifest and ignore-hashes, source_release is the
    # manifest's version string. Format 1 (snapshot only) is still read. created_directories lists the
    # directories this upgrade creates, so that rollback can remove them again when they are empty.
    record = {'format': 2, 'source_release': source_release, 'destination_release': current.RELEASE,
              'verification': verification, 'root': str(root), 'root_device': st.st_dev,
              'root_inode': st.st_ino, 'layout': current.layout(root), 'entries': entries,
              'created_directories': created_directories(root, current, changes)}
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
    optional_fields = set()
    if type(r.get('format')) is int and r['format'] == 2:
        expected_fields = expected_fields | {'verification'}
        optional_fields = {'created_directories'}
    st = root.stat()
    verification = r.get('verification', 'snapshot')
    if (not expected_fields <= set(r) <= expected_fields | optional_fields or type(r['format']) is not int or r['format'] not in (1, 2)
            or verification not in VERIFICATIONS or not isinstance(r['source_release'], str)
            or (r['source_release'] not in (*RELEASES, 'current') if verification == 'snapshot'
                else not VERSION_TEXT.fullmatch(r['source_release']))
            or r['destination_release'] != current.RELEASE or r['root'] != str(root)
            or type(r['root_device']) is not int or type(r['root_inode']) is not int
            or (r['root_device'], r['root_inode']) != (st.st_dev, st.st_ino) or r['layout'] != current.layout(root)):
        raise ValueError('Recovery plan belongs to a different release, harness or layout')
    allowed = current.ALL_FILES | current.RETIRED_FILES | {current.STATE, current.AGENTS_MD}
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
    # Only an ancestor directory of a recorded file can be listed as created, once each, so a changed record
    # cannot name an unrelated directory for removal. That already bounds the list by the recorded paths, and
    # create_backup writes exactly such a list, so no separate size cap is applied (one could refuse a record
    # that create_backup had just written).
    created = r.get('created_directories', [])
    if not isinstance(created, list) or len(set(map(str, created))) != len(created):
        raise ValueError('Invalid recovery directory list')
    parents = {parent for rel in entries for parent in current.safe(root, rel).parents}
    for text in created:
        if (not isinstance(text, str) or not PurePosixPath(text).parts or PurePosixPath(text).is_absolute()
                or str(PurePosixPath(text)) != text or '..' in PurePosixPath(text).parts or root / text not in parents):
            raise ValueError('Invalid recovery directory list')
    return r, entries


def rollback_plan(path, root, base, current, stack):
    """Reconstruct the exact forward plan with trusted renderers before reversing it.

    Accept only the original or planned post-upgrade bytes/modes for each path.
    This handles a crash between file replacements without adopting drift.

    After a manifest or ignore-hashes upgrade the old release cannot be re-rendered, so only that
    reconstruction is skipped; every file must still equal the recorded before or after bytes.
    The recovery file's integrity hash is unkeyed, so these two kinds trust the private recovery.json.
    """
    r, entries = read_backup(path, root, base, current)
    old_raw, new_raw = entries[current.STATE][:2]
    desired = json.loads(new_raw, object_pairs_hook=current.unique, parse_constant=current.reject_constant)
    if not isinstance(desired, dict) or desired.get('schema') != 4 or desired.get('release_id') != current.RELEASE or desired.get('version') != current.VERSION:
        raise ValueError('Invalid recovery destination manifest')
    if r.get('verification', 'snapshot') == 'snapshot':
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
    else:
        roles = desired['roles']
        old = json.loads(old_raw, object_pairs_hook=current.unique, parse_constant=current.reject_constant)
        if isinstance(old, dict) and isinstance(old.get('roles'), list):
            try:
                if old['roles'] == current.resolve_roles(old['roles']):
                    roles = old['roles']
            except ValueError:
                pass
        if any(current.read(root, rel) is not None for rel in ('.claude/investigator-install.json', '.claude/rules/investigator-delegation.md')):
            raise ValueError('Recovery refused competing legacy ownership')
        current.conflicts(root, roles)
        if current.AGENTS_MD not in entries:
            outside = current.read(root, current.AGENTS_MD)
            if outside is not None:
                current.valid_document(outside)
                current.reject_duplicate(outside, roles)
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
    return reverse, modes, r['source_release'], r.get('created_directories', [])


def main(argv=None):
    """Command line: the installer's upgrade action, through the same code path as install.py upgrade."""
    parser = argparse.ArgumentParser(
        prog='upgrade.py', description='Upgrade an earlier TokenMiser installation to this release.',
        epilog='Every other option of "install.py upgrade" is accepted and passed through unchanged.')
    parser.add_argument('--target', required=True, help='Existing harness root (never the skill directory or a live harness you have not backed up)')
    parser.add_argument('--backup-dir', help='New private directory for the recovery bundle used by "install.py rollback"')
    parser.add_argument('--ignore-hashes', action='store_true',
                        help='Skip checksum comparison: overwrite edited or missing managed files (needs --backup-dir; path, ownership and layout checks remain)')
    parser.add_argument('--dry-run', action='store_true', help='Print the plan and write nothing')
    known, rest = parser.parse_known_args(argv)
    forward = ['upgrade', '--target', known.target]
    if known.backup_dir is not None:
        forward += ['--backup-dir', known.backup_dir]
    forward += [flag for flag, on in (('--ignore-hashes', known.ignore_hashes), ('--dry-run', known.dry_run)) if on]
    from importlib.util import module_from_spec, spec_from_file_location
    spec = spec_from_file_location('tokenmiser_install', Path(__file__).resolve().parent / 'install.py')
    installer = module_from_spec(spec)
    spec.loader.exec_module(installer)
    return installer.main(forward + rest)


if __name__ == '__main__':
    sys.exit(main())
