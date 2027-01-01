#!/usr/bin/env python3
"""Upgrade any earlier TokenMiser installation, with a recovery bundle for rollback.

Library for ``install.py upgrade`` and command line:
``upgrade.py --target DIR [--backup-dir DIR] [--ignore-hashes] [--dry-run]``.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import stat
import sys
from types import SimpleNamespace


def mismatches(root, current, owned):
    """List every owned file that is missing or differs from the recorded checksum."""
    result = []
    for rel, expected in sorted(owned['files'].items()):
        data = current.read(root, rel)
        if data is None or current.digest(data) != expected:
            result.append(f'{rel} ({"missing" if data is None else "modified"})')
    return result


VERSION_TEXT = re.compile(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,63}')
SHA256_TEXT = re.compile(r'[a-f0-9]{64}')
MANIFEST_FIELDS = frozenset({'product', 'schema', 'version', 'release_id', 'config', 'files', 'layout', 'roles', 'agents_md'})
VERIFICATIONS = ('manifest', 'ignore-hashes')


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


def command(current, root, action, *options):
    """The exact command that runs ``action`` from this source against ``root``."""
    return shlex.join(['python3', '-B', str(current.BASE / 'scripts/install.py'), action, *options, '--target', str(root)])


def other_release(current, root, version, embedded, action):
    """Why an action stops on an installation that another release wrote, and the command that moves it forward."""
    order = direction(version, current.VERSION)
    # The other release's AGENTS.md block may differ from this one's, which needs a recovery bundle, so suggest one.
    options = ('--backup-dir', '/absolute/new-directory') if embedded else ()
    head = f'TokenMiser {version} is installed here and this installer is {current.VERSION}; nothing was changed. '
    if order == 'older':
        if action in ('list', 'uninstall'):    # neither needs what a full install downloads and clones
            return (head + f"Use the {action} of {version}'s own installer, or upgrade it first without downloads or clones: "
                    + command(current, root, 'install', '--no-taskmaster', '--no-git-workflow', *options))
        return head + 'Upgrade it first: ' + command(current, root, 'install', *options)
    relation = 'The installed release is newer' if order == 'newer' else 'The two versions cannot be ordered'
    return (head + f'{relation}, so install will not replace it. Use the installer of {version}, or replace it deliberately with: '
            + command(current, root, 'upgrade', *options))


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


def select(root, raw, current, ignore_hashes=False, requested=None):
    """Read the installed manifest and require every file it lists to match its recorded checksum.

    The manifest is the only record of what was installed, so this detects accidental edits, not a forged
    installation. ``ignore_hashes`` skips the comparison; path, ownership and layout checks remain.
    """
    if raw is None:
        raise ValueError('No managed installation; use install for a fresh harness')
    obj = json.loads(raw, object_pairs_hook=current.unique, parse_constant=current.reject_constant)
    if not isinstance(obj, dict) or obj.get('product') != current.PRODUCT or not isinstance(obj.get('version'), str):
        raise ValueError('Unsupported predecessor ownership')
    version = obj['version']
    owned, schema = read_manifest(root, raw, current, requested)
    current.check_listed(owned)
    if not ignore_hashes:
        mismatched = mismatches(root, current, owned)
        if mismatched:
            options = ('--ignore-hashes', '--backup-dir', '/absolute/new-directory')
            raise ValueError(f'Upgrade from {version} requires complete unchanged managed files, and these differ from its manifest: '
                             + ', '.join(mismatched) + '. Restore them, or overwrite them with --ignore-hashes and --backup-dir (the '
                             'backup is the only way to get local edits back): ' + command(current, root, 'upgrade', *options))
    return SimpleNamespace(owned=owned, version=version, schema=schema,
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


# Configuration rules, keyed by the manifest's version string. A version that is not listed here (and is not this
# release) is unknown, so add each release to KNOWN_RELEASES when the version moves past it.
SHELL_OFF = frozenset({'1.5.5', '1.5.6', '1.5.7', '1.5.8', '1.5.7.1'})  # no default Bash for read-only roles
TASK_SHELL_OFF = SHELL_OFF | {'1.5.7.2', '1.5.7.3'}                    # no default Bash for Task-Clerk
NOTICES_SHIPPED = frozenset({'1.6-Beta1', '1.6-RC1', '1.6-RC2'})       # already had what UPGRADE_NOTES announces
KNOWN_RELEASES = TASK_SHELL_OFF | NOTICES_SHIPPED | {'1.5.7.4', '1.5.7.5'}
OLD_PROFILES = frozenset({'1.5.5', '1.5.6'})                           # explicit selection had no task backend


def migrate(version, config, roles, current_version, lenient):
    """Return the configuration to render for an installation of ``version``, and the notices to print.

    ``lenient`` describes the manifest: {'schema': int or None, 'allowed': recognised config keys,
    'shell_roles': installed shell-profile roles}. Nothing the old configuration did not record is granted to an
    unknown release.
    """
    result = dict(config)
    notes = []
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
    known = version in KNOWN_RELEASES or version == current_version
    if not known and lenient['schema'] == 4:
        # Unknown release with a current-shape manifest: no old-profile rules apply and every shell
        # profile it did not record stays off.
        profiles = dict(result.get('shell_profiles', {}))
        pinned = [r for r in lenient['shell_roles'] if r not in profiles]
        for role in pinned:
            profiles[role] = 'disabled'
        if pinned:
            result['shell_profiles'] = profiles
            notes.append('Shell profiles not recorded by the old release were set to disabled for: ' + ', '.join(pinned)
                         + '. Enable inherited Bash with install.py shell-profile if intended.')
    else:
        # An unknown release with an older manifest shape predates every listed release.
        if version in OLD_PROFILES or not known:
            _migrate_old_profile(result, roles, notes)
        if version in SHELL_OFF or not known:
            notes.append('Unspecified Investigator, Reviewer and Documentarian shell profiles now default to inherited Bash; '
                         'explicit profiles and host permissions are preserved.')
        if (version in TASK_SHELL_OFF or not known) and 'task-clerk' in roles and 'task-clerk' not in result.get('shell_profiles', {}):
            notes.append('Task-Clerk now defaults to inherited Bash; host permissions and backend authority are unchanged.')
    if version not in NOTICES_SHIPPED and version != current_version:
        notes.extend(text for groups, text in UPGRADE_NOTES if groups & set(roles))
    return result, notes


def _migrate_old_profile(result, roles, notes):
    """Make the transitions from the explicit profiles of 1.5.6 and earlier explicit."""
    if ('task-clerk' in roles and not result.get('inherit_mcp', False)
            and 'task_mcp_mode' not in result and 'task_mcp_servers' not in result):
        # Previous explicit profile had no inherited backend when task_tools was absent. A recorded
        # independent selector already says what Task-Clerk gets and cannot sit beside an exact list.
        result.setdefault('task_tools', [])
    if not result.get('inherit_mcp', False):
        notes.append('Old explicit read-only dontAsk policy becomes default; use --permission-mode dontAsk only if intended.')
    if not result.get('legacy_inherit') and 'mcp_servers' not in result and (result.get('inherit_mcp') or ('task-clerk' in roles and 'task_tools' not in result)):
        notes.append('Unverified all-server selector replaced by the named CBM registration; explicitly list other MCP servers or opt into legacy inheritance.')
    if 'task_tools' in result:
        if result.get('inherit_mcp'):
            notes.append('Previously dormant exact task tool list becomes active; use --inherit-task-mcp or an independent task profile to change it.')
        notes.append('Exact Task-Clerk tools no longer inherit code-role CBM query selections.')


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


def create_backup(path, root, base, current, source_release, changes, verification):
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
    # source_release is the old manifest's version string. created_directories lists the directories this
    # upgrade creates, so that rollback can remove them again when they are empty.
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
    fields = {'format', 'verification', 'source_release', 'destination_release', 'root', 'root_device', 'root_inode', 'layout', 'entries'}
    st = root.stat()
    if (not fields <= set(r) <= fields | {'created_directories'} or type(r['format']) is not int or r['format'] != 2
            or r['verification'] not in VERIFICATIONS or not isinstance(r['source_release'], str)
            or not VERSION_TEXT.fullmatch(r['source_release'])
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


def rollback_plan(path, root, base, current):
    """Reverse a recorded upgrade.

    Accept only the original or planned post-upgrade bytes/modes for each path.
    This handles a crash between file replacements without adopting drift.

    The old release cannot be re-rendered and the recovery file's integrity hash is unkeyed, so this
    trusts the private recovery.json.
    """
    r, entries = read_backup(path, root, base, current)
    old_raw, new_raw = entries[current.STATE][:2]
    desired = json.loads(new_raw, object_pairs_hook=current.unique, parse_constant=current.reject_constant)
    if not isinstance(desired, dict) or desired.get('schema') != 4 or desired.get('release_id') != current.RELEASE or desired.get('version') != current.VERSION:
        raise ValueError('Invalid recovery destination manifest')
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
