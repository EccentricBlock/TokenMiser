"""Opt-in user-scope Glob/Grep permission merge, independent of harness ownership.

This is not tool registration. Only the launch flag can restore omitted native
search tools on affected Claude Code clients; managed policy still applies.
"""
import fcntl
import json
import os
from pathlib import Path
import stat
import math
import secrets
from decimal import Decimal

TOOLS = ('Glob', 'Grep')
MAX_SETTINGS = 4 * 1024 * 1024


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('Duplicate settings JSON key; repair settings manually')
        obj[key] = value
    return obj


def finite_float(text):
    value = float(text)
    if not math.isfinite(value) or Decimal(str(value)) != Decimal(text):
        raise ValueError('Settings contain a number that cannot be safely round-tripped')
    return value


def bounded_int(text):
    if len(text) > 256:
        raise ValueError('Settings contain an oversized integer')
    return int(text)


def reject_constant(_):
    raise ValueError('Nonfinite settings JSON value')


def config_directory():
    override = os.environ.get('CLAUDE_CONFIG_DIR')
    path = Path(override) if override is not None else Path.home() / '.claude'
    if not path.is_absolute() or '..' in path.parts or path == Path(path.anchor):
        raise ValueError('Claude config directory must be an absolute physical directory')
    uid = os.geteuid()
    for item in (*reversed(path.parents), path):
        try:
            st = item.lstat()
        except FileNotFoundError:
            if item != path:
                raise ValueError('Claude config directory parent must already exist') from None
            continue
        if (not stat.S_ISDIR(st.st_mode) or st.st_uid not in (0, uid)
                or (st.st_mode & 0o022 and not (item != path and st.st_uid == 0 and st.st_mode & stat.S_ISVTX))
                or (item == path and st.st_uid != uid)):
            raise ValueError(f'Unsafe Claude config directory or ancestor: {item}')
    # A missing final directory may only be created beneath an owned parent.
    if not path.exists() and path.parent.stat().st_uid != uid:
        raise ValueError('Claude config directory parent is not owned by this user')
    return path


def snapshot(directory_fd):
    """Return exact bytes and identity; never follow symlinks or special files."""
    try:
        before = os.stat('settings.json', dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None, None
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or before.st_uid != os.geteuid() or before.st_mode & 0o7022
            or before.st_size > MAX_SETTINGS):
        raise ValueError('Unsafe user settings file (ownership, type, mode, links or size)')
    def ident(st):
        return (st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_gid, st.st_nlink,
                st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    fd = os.open('settings.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
    with os.fdopen(fd, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if ident(before) != ident(opened):
            raise ValueError('User settings changed before read')
        if os.listxattr(stream.fileno()):
            raise ValueError('User settings have extended metadata; edit manually to preserve it')
        data = stream.read(MAX_SETTINGS + 1)
        after = os.fstat(stream.fileno())
    if (len(data) > MAX_SETTINGS or ident(before) != ident(opened)
            or ident(opened) != ident(after)
            or ident(after) != ident(os.stat('settings.json', dir_fd=directory_fd, follow_symlinks=False))):
        raise ValueError('User settings changed during read; retry in an idle client')
    return data, ident(after)


def plan(raw):
    try:
        obj = {} if raw is None else json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
                                                  parse_constant=reject_constant, parse_float=finite_float, parse_int=bounded_int)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('Invalid user settings JSON; repair it manually before applying') from exc
    if not isinstance(obj, dict):
        raise ValueError('User settings must be a JSON object')
    perms = obj.get('permissions', {})
    if not isinstance(perms, dict):
        raise ValueError('User settings permissions must be an object')
    for field in ('allow', 'deny', 'ask'):
        if field in perms and (not isinstance(perms[field], list) or any(not isinstance(x, str) for x in perms[field])):
            raise ValueError(f'User settings permissions.{field} must be a list of strings')
    existing = [tool for tool in TOOLS if tool in perms.get('allow', [])]
    additions = [tool for tool in TOOLS if tool not in existing]
    broad = {'*', 'Glob', 'Grep', 'Glob(*)', 'Grep(*)'}
    warnings = [field for field in ('deny', 'ask') if broad.intersection(perms.get(field, []))]
    if not additions:
        return raw, existing, additions, warnings
    obj.setdefault('permissions', {}).setdefault('allow', []).extend(additions)
    try:
        new = (json.dumps(obj, ensure_ascii=True, allow_nan=False, indent=2) + '\n').encode('utf-8')
    except (ValueError, RecursionError) as exc:
        raise ValueError('User settings cannot be safely serialised') from exc
    if len(new) > MAX_SETTINGS:
        raise ValueError('Updated user settings exceed size limit')
    return new, existing, additions, warnings


def run(*, apply=False, dry_run=False):
    directory = config_directory()
    # Status and preview must never create even the configuration directory.
    if apply and not dry_run and not directory.exists():
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            pass
        config_directory()  # refuse unsafe race-created directory
    fd = None
    tmp = None
    try:
        if directory.exists():
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            st = os.fstat(fd)
            if st.st_uid != os.geteuid() or st.st_mode & 0o022:
                raise ValueError('Unsafe Claude config directory')
            if apply and not dry_run:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ValueError('Another cooperating global settings operation holds the lock') from None
            raw, identity = snapshot(fd)
        else:
            raw, identity = None, None
        new, existing, additions, blockers = plan(raw)
        changed = False
        if apply and not dry_run and additions:
            if fd is None:
                raise ValueError('Claude config directory disappeared; no settings written')
            # The directory is owner-controlled. Cooperating operations use the
            # directory lock; an idle client is still required for other writers.
            mode = 0o600 if identity is None else stat.S_IMODE(identity[2])
            name = '.tokenmiser-search-' + secrets.token_hex(16)
            temp_fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
            tmp = name
            with os.fdopen(temp_fd, 'wb') as stream:
                if identity is not None and os.fstat(stream.fileno()).st_gid != identity[4]:
                    os.fchown(stream.fileno(), -1, identity[4])
                os.fchmod(stream.fileno(), mode)
                if os.listxattr(stream.fileno()):
                    raise ValueError('New settings would inherit extended metadata; edit manually')
                stream.write(new)
                stream.flush()
                os.fsync(stream.fileno())
            if snapshot(fd) != (raw, identity) or (directory.stat().st_dev, directory.stat().st_ino) != (st.st_dev, st.st_ino):
                raise ValueError('User settings or directory changed during planning; no replacement made')
            os.replace(tmp, 'settings.json', src_dir_fd=fd, dst_dir_fd=fd)
            tmp = None
            changed = True
            # If this fails the replacement may already have committed.
            try:
                os.fsync(fd)
            except OSError:
                raise ValueError('Settings replaced but directory sync failed; inspect global-search status before retrying') from None
        return {'scope': 'user-global', 'settings_path': str(directory / 'settings.json'),
                'settings_present': raw is not None or changed, 'existing_exact_allow': existing,
                'planned_additions': additions, 'added': additions if changed else [],
                'changed': changed, 'dry_run': dry_run,
                'broad_deny_or_ask_rules_present': blockers,
                'effective_permission': 'unknown', 'effective_tool_availability': 'unknown',
                'launch_command': 'claude --allowedTools Glob,Grep',
                'notice': 'User-scope allow rules preapprove searches where permitted; they do not restore omitted tools. Restart with the launch flag on affected clients. Managed, project and other applicable restrictions remain in force. No MCP or skill rules changed.'}
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp, dir_fd=fd)
            except FileNotFoundError:
                pass
        if fd is not None:
            os.close(fd)
