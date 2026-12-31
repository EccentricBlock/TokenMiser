"""Trusted-account CBM integration: native clients, optional startup, no certification gate.

TokenMiser never changes repository permissions or explicitly indexes without operator
authority. Active native sessions can trigger native-configured indexing/watches.
Cooperating operators are serialised;
this is not a security boundary against the same UID or a native compatibility claim.
"""
import argparse
import base64
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

from cbm import quote_unit, run_bounded
from cbm_protocol import Session, strict_json

VERSION = '1.5.1'
PRODUCT = 'TokenMiser-CBM-Trusted'
UNIT = 'tokenmiser-cbm-trusted.service'
NAME = 'codebase-memory-mcp'
LEGACY_UNITS = ('tokenmiser-cbm.service', 'tokenmiser-cbm-reconcile.service',
                'tokenmiser-cbm-health.service', 'tokenmiser-cbm-health.timer')
LIMIT = 8 * 1024 * 1024
ENV_KEYS = ('CBM_CACHE_DIR', 'CBM_RUNTIME_DIR', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME')


def physical(value):
    if not value or any(ord(c) < 32 or ord(c) == 127 for c in str(value)):
        raise ValueError('invalid path')
    return Path(value).expanduser().resolve()


def home_paths():
    if sys.platform != 'linux' or os.getuid() == 0 or os.getuid() != os.geteuid():
        raise ValueError('run as the intended non-root Linux user, without sudo')
    home = physical(Path.home())
    # Match legacy paths and systemd user configuration, not an arbitrary XDG alias.
    return home, home / '.config/tokenmiser/cbm-trusted'


def read(path):
    """No ancestor permission policy. Never follow a leaf symlink or special file."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'rb') as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid() or before.st_nlink != 1 or before.st_size > LIMIT:
            raise ValueError('not an ordinary user-owned configuration file: ' + str(path))
        data = f.read(LIMIT + 1)
        after = os.fstat(f.fileno())
        ident = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        if len(data) > LIMIT or ident(before) != ident(after) or ident(after) != ident(path.lstat()):
            raise ValueError('configuration changed during read: ' + str(path))
        return data


def encode(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()


def object_json(data):
    obj = strict_json(data)
    if not isinstance(obj, dict):
        raise ValueError('JSON object required')
    return obj


def digest(data):
    return hashlib.sha256(data).hexdigest()


def syncdir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic(path, before, after, mode=0o600):
    if read(path) != before:
        raise ValueError('configuration changed: ' + str(path))
    if before == after:
        return
    if after is None:
        path.unlink()
        syncdir(path.parent)
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.tokenmiser-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            os.fchmod(f.fileno(), mode)
            f.write(after)
            f.flush()
            os.fsync(f.fileno())
        if read(path) != before:
            raise ValueError('configuration changed: ' + str(path))
        if before is None:
            os.link(temp, path)  # exclusive publication
        else:
            os.replace(temp, path)
        syncdir(path.parent)
    finally:
        Path(temp).unlink(missing_ok=True)


def existing_mode(path):
    return stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600


@contextmanager
def locked(state):
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if os.fstat(fd).st_uid != os.getuid():
            raise ValueError('trusted state must be owned by current account')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def manifest_path(state):
    return state / 'manifest.json'


def load(state):
    data = read(manifest_path(state))
    if data is None:
        return None
    m = object_json(data)
    if m.get('product') != PRODUCT or m.get('schema') != 1 or m.get('uid') != os.getuid():
        raise ValueError('foreign trusted state')
    if m.get('version') != VERSION or m.get('mode') not in ('trusted', 'external') or not isinstance(m.get('clients'), dict) or not isinstance(m.get('roots'), list) or not isinstance(m.get('env'), dict) or not isinstance(m.get('collections', {}), dict):
        raise ValueError('invalid trusted manifest')
    if set(m['env']) - set(ENV_KEYS) or any(not isinstance(v, str) or not Path(v).is_absolute() for v in m['env'].values()):
        raise ValueError('invalid stored environment')
    if (not isinstance(m.get('binary'), str) or not Path(m['binary']).is_absolute()
            or any(not isinstance(v, str) or not Path(v).is_absolute() for v in m['roots'])
            or any(not isinstance(k, str) or not isinstance(v, str) or not Path(v).is_absolute() for k, v in m.get('collections', {}).items())
            or (m.get('unit') is not None and (not isinstance(m['unit'], str) or not re.fullmatch(r'[0-9a-f]{64}', m['unit'])))):
        raise ValueError('invalid stored binary, inventory or startup ownership')
    return m


def save(state, m):
    p = manifest_path(state)
    atomic(p, read(p), encode(m) if m is not None else None)


def b64(data):
    return None if data is None else base64.b64encode(data).decode('ascii')


def unb64(data):
    return None if data is None else base64.b64decode(data, validate=True)


def changes_transaction(state, changes):
    """Journal only explicit configuration files; never attempt native rollback."""
    journal = state / 'journal.json'
    if read(journal) is not None:
        raise ValueError('pending trusted configuration transaction; run recover')
    entries = []
    seen = set()
    for path, before, after, mode in changes:
        if not path.is_absolute() or path == journal or path in seen:
            raise ValueError('invalid or duplicate configuration transaction target')
        seen.add(path)
        if read(path) != before:
            raise ValueError('configuration changed: ' + str(path))
        if before != after:
            old_mode = existing_mode(path)
            if any(type(v) is not int or not 0 <= v <= 0o777 for v in (old_mode, mode)):
                raise ValueError('unsupported special configuration mode: ' + str(path))
            entries.append({'path': str(path), 'before': b64(before), 'after': b64(after),
                            'old_mode': old_mode, 'new_mode': mode})
    if not entries:
        return
    payload = encode({'product': PRODUCT, 'schema': 1, 'entries': entries})
    if len(payload) > LIMIT:
        raise ValueError('configuration transaction exceeds journal budget')
    atomic(journal, None, payload)
    try:
        for e in entries:
            p = Path(e['path'])
            if e['before'] is not None and existing_mode(p) != e['old_mode']:
                raise ValueError('configuration mode changed: ' + str(p))
            atomic(p, unb64(e['before']), unb64(e['after']), e['new_mode'])
        for e in entries:
            p = Path(e['path'])
            if read(p) != unb64(e['after']) or (e['after'] is not None and existing_mode(p) != e['new_mode']):
                raise ValueError('post-write configuration conflict: ' + str(p))
        atomic(journal, payload, None)
    except BaseException:
        recover(state)
        raise


def recover(state):
    journal = state / 'journal.json'
    payload = read(journal)
    if payload is None:
        return {'recovered': False}
    obj = object_json(payload)
    if obj.get('product') != PRODUCT or obj.get('schema') != 1:
        raise ValueError('foreign journal')
    # Validate all comparisons before reversing any writes. Trust same-account journal,
    # but never overwrite a subsequently edited file.
    seen = set()
    for e in obj['entries']:
        p = Path(e['path'])
        if not p.is_absolute() or p == journal or p in seen or any(type(e[k]) is not int or not 0 <= e[k] <= 0o777 for k in ('old_mode','new_mode')):
            raise ValueError('invalid journal target or mode')
        seen.add(p)
        current = read(p)
        if current not in (unb64(e['before']), unb64(e['after'])):
            raise ValueError('recovery conflict: ' + str(p))
        if current is not None:
            expected_mode = e['old_mode'] if current == unb64(e['before']) else e['new_mode']
            if existing_mode(p) != expected_mode:
                raise ValueError('recovery mode conflict: ' + str(p))
    for e in reversed(obj['entries']):
        p = Path(e['path'])
        if read(p) == unb64(e['after']):
            atomic(p, unb64(e['after']), unb64(e['before']), e['old_mode'])
    atomic(journal, payload, None)
    return {'recovered': True, 'native_effects_rolled_back': False}


def executable(home, value=None):
    # Preserve a symlink's selected spelling so an operator-managed upgrade can
    # retarget it; no content, inode, mode, version or publisher pinning.
    value = value or shutil.which(NAME) or str(home / '.local/bin' / NAME)
    p = Path(os.path.abspath(os.path.expanduser(value)))
    physical(p)
    if not p.is_file() or not os.access(p, os.X_OK):
        raise ValueError('CBM executable missing or not executable: ' + str(p))
    return str(p)


def environment(args, home):
    env = {}
    for key, option in zip(ENV_KEYS, ('cache', 'runtime', 'xdg_config_home', 'xdg_cache_home')):
        value = getattr(args, option, None) or os.environ.get(key)
        if not value and key in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME'):
            value = home / ('.config' if key == 'XDG_CONFIG_HOME' else '.cache')
        if value:
            p = physical(value)
            if p.exists() and (not p.is_dir() or not os.access(p, os.R_OK | os.W_OK | os.X_OK)):
                raise ValueError('CBM directory not accessible: ' + str(p))
            env[key] = str(p)
    if env.get('CBM_CACHE_DIR') is not None and env.get('CBM_CACHE_DIR') == env.get('CBM_RUNTIME_DIR'):
        raise ValueError('cache and runtime must be distinct')
    return env


def root(value):
    p = physical(value)
    if not p.is_dir() or not os.access(p, os.R_OK | os.X_OK):
        raise ValueError('root not readable: ' + str(p))
    return str(p)



def add_collection(m, name, path):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', name):
        raise ValueError('invalid collection name')
    collections = m.setdefault('collections', {})
    if name in collections and collections[name] != path:
        raise ValueError('collection name conflict; remove old advisory entry first')
    collections[name] = path


def import_inventory(state, m):
    saved = read(state / 'legacy-inventory.json')
    if saved is None:
        raise ValueError('no saved legacy inventory')
    inventory = object_json(saved)
    m['roots'] = sorted(set(m['roots']) | set(map(root, inventory['roots'])))
    for item in inventory['collections']:
        add_collection(m, item['name'], root(item['path']))


def parse_collections(values):
    m = {'collections': {}}
    for value in values:
        name, separator, path = value.partition('=')
        if not separator:
            raise ValueError('collection must be NAME=PATH')
        add_collection(m, name, root(path))
    return m['collections']


def discover(values):
    found = set()
    errors = []
    for value in values:
        for current, dirs, files in os.walk(root(value), followlinks=False, onerror=lambda e: errors.append(str(e))):
            if '.git' in dirs or '.git' in files:
                found.add(current)
            # Continue into nested checkouts, skip common generated trees.
            dirs[:] = sorted(d for d in dirs if d not in {'.git', 'node_modules', '.venv', 'target', '.terraform', '__pycache__'} and not (Path(current) / d).is_symlink())
    return {'roots': sorted(found), 'errors': errors, 'registered': False,
            'exclusions': ['.git','node_modules','.venv','target','.terraform','__pycache__','nested directory symlinks']}


def env_for(m):
    env = dict(os.environ)
    for key in ENV_KEYS:
        if key.startswith('CBM_') and key in env and key in m['env'] and physical(env[key]) != physical(m['env'][key]):
            raise ValueError('conflicting ' + key + '; use the same native daemon environment')
        if key in env and key not in m['env'] and key.startswith('CBM_'):
            raise ValueError('environment changed since install: ' + key + '; reinstall metadata after coordinating clients')
    env.update(m['env'])
    return env


def native(m, home, args, timeout=15):
    return run_bounded([executable(home, m['binary']), *args], env_for(m), str(home), timeout, include_stderr=True)


def command_result(m, home, args, timeout=15):
    code, out, err = native(m, home, args, timeout)
    return {'exit': code, 'output': out, 'stderr': err}


def observed_command(m, home, args):
    try:
        return command_result(m, home, args)
    except (ValueError, OSError, TimeoutError, subprocess.SubprocessError) as exc:
        return {'exit': None, 'error': str(exc)}


def daemon_status(m, home):
    # The raw result is authoritative; output varies by release. Never infer
    # persistent readiness solely from exit code or a substring such as 'running'.
    return observed_command(m, home, ['daemon', 'status'])


def lifecycle(m, home, verb):
    if m['mode'] != 'trusted':
        raise ValueError('external mode does not control daemon lifecycle')
    result = command_result(m, home, ['daemon', verb], 60)
    if result['exit'] != 0:
        raise ValueError('native daemon ' + verb + ' failed or unsupported: ' + str(result))
    return result


def entry(m, kind=None):
    result = {'command': m['binary'], 'args': []}
    if kind == 'vscode':
        result['type'] = 'stdio'
    if m['env']:
        result['env'] = dict(m['env'])
    return result


def templates(m):
    e = entry(m)
    # TOML basic strings use JSON-compatible escaping for these validated paths.
    t = '[mcp_servers.' + NAME + ']\ncommand = ' + json.dumps(e['command'], ensure_ascii=False) + '\nargs = []\n'
    if m['env']:
        t += '\n[mcp_servers.' + NAME + '.env]\n' + ''.join(k + ' = ' + json.dumps(v, ensure_ascii=False) + '\n' for k, v in m['env'].items())
    return {'claude': {'mcpServers': {NAME: e}}, 'vscode': {'servers': {NAME: entry(m, 'vscode')}},
            'cursor': {'mcpServers': {NAME: e}}, 'codex_toml': t, 'custom': e}


def client_path(value, home, state, m):
    p = physical(value)
    # Avoid touching managed state, native executable, graph caches or unit files.
    protected = [state, home / '.config/tokenmiser', home / '.config/systemd',
                 home / '.cache/codebase-memory-mcp', home / '.config/codebase-memory-mcp',
                 home / '.local/share/tokenmiser', home / '.local/state/tokenmiser', physical(m['binary'])]
    for key, default in [('XDG_CONFIG_HOME', home / '.config'), ('XDG_CACHE_HOME', home / '.cache')]:
        base = physical(m['env'].get(key, os.environ.get(key, str(default))))
        protected.extend((base / 'codebase-memory-mcp', base / 'tokenmiser'))
    protected += [physical(v) for k, v in m['env'].items() if k.startswith('CBM_')]
    if any(p == physical(x) or physical(x) in p.parents for x in protected):
        raise ValueError('client configuration overlaps protected resources')
    return p


def configure(state, home, m, kind, path):
    if path is None:
        all_templates = templates(m)
        return {'template': all_templates['codex_toml' if kind == 'codex' else kind], 'written': False}
    if kind == 'codex':
        return configure_codex(state, home, m, path)
    if kind not in ('claude', 'vscode', 'cursor'):
        raise ValueError('Custom configuration is a template; merge with native client')
    p = client_path(path, home, state, m)
    before = read(p)
    obj = object_json(before) if before is not None else {}
    key = 'servers' if kind == 'vscode' else 'mcpServers'
    servers = obj.setdefault(key, {})
    if not isinstance(servers, dict):
        raise ValueError('invalid MCP server map')
    e = entry(m, kind)
    old = m['clients'].get(str(p))
    if old and (old.get('format', 'json') != 'json' or old['map'] != key or servers.get(NAME) != old['entry']):
        raise ValueError('owned registration changed; preserve operator edits')
    if NAME in servers:
        if not equivalent_entry(servers[NAME], e, home):
            raise ValueError('existing same-name registration differs; no overwrite')
        return {'reused': True, 'owned': bool(old)}
    for other in servers.values():
        if isinstance(other, dict) and isinstance(other.get('command'), str) and command_identity(other['command']) == command_identity(e['command']):
            raise ValueError('possible duplicate native CBM registration; reuse existing entry')
    servers[NAME] = e
    m['clients'][str(p)] = {'format': 'json', 'map': key, 'entry': e, 'created': before is None, 'map_created': before is None or key not in object_json(before)}
    changes_transaction(state, [(p, before, encode(obj), existing_mode(p)),
                                (manifest_path(state), read(manifest_path(state)), encode(m), 0o600)])
    return {'configured': str(p), 'owned': True}



def command_identity(command):
    return physical(shutil.which(command) or command)


def equivalent_entry(actual, wanted, home=None):
    if not isinstance(actual, dict) or not isinstance(actual.get('command'), str) or actual.get('type', 'stdio') != 'stdio' or actual.get('args', []) != wanted['args']:
        return False
    env = actual.get('env', {})
    if not isinstance(env, dict) or not all(isinstance(v, str) for v in env.values()):
        return False
    # Existing extra client options remain operator-owned. Cache/runtime must
    # match explicitly; do not silently redirect another CBM environment.
    if command_identity(actual['command']) != command_identity(wanted['command']):
        return False
    expected = wanted.get('env', {})
    for key in ENV_KEYS:
        if key.startswith('XDG_') and home is not None:
            default = home / ('.config' if key == 'XDG_CONFIG_HOME' else '.cache')
            if physical(env.get(key, os.environ.get(key) or default)) != physical(expected.get(key, os.environ.get(key) or default)):
                return False
        elif (key in env) != (key in expected) or (key in env and physical(env[key]) != physical(expected[key])):
            return False
    return True


def parse_toml(data):
    try:
        import tomllib
    except ImportError as exc:
        raise ValueError('Codex file merge needs Python 3.11+; use the generated template on older Python') from exc
    return tomllib.loads(data.decode('utf-8'))


def configure_codex(state, home, m, path):
    p = client_path(path, home, state, m)
    before = read(p)
    obj = parse_toml(before or b'')
    servers = obj.get('mcp_servers', {})
    if not isinstance(servers, dict):
        raise ValueError('invalid Codex MCP server map')
    old = m['clients'].get(str(p))
    e = entry(m)
    if old and (old.get('format') != 'toml' or servers.get(NAME) != old['entry'] or (before or b'').count(unb64(old['block'])) != 1):
        raise ValueError('owned Codex registration changed; preserve operator edits')
    if NAME in servers:
        if not equivalent_entry(servers[NAME], e, home):
            raise ValueError('existing same-name Codex registration differs; no overwrite')
        return {'reused': True, 'owned': bool(old)}
    if any(isinstance(x, dict) and isinstance(x.get('command'), str) and command_identity(x['command']) == command_identity(e['command']) for x in servers.values()):
        raise ValueError('possible duplicate Codex registration')
    block = (b'\n\n' if before else b'') + templates(m)['codex_toml'].encode()
    after = (before or b'') + block
    expected = obj
    expected.setdefault('mcp_servers', {})[NAME] = e
    if parse_toml(after) != expected:
        raise ValueError('generated Codex registration changes unrelated settings')
    m['clients'][str(p)] = {'format': 'toml', 'entry': e, 'block': b64(block), 'created': before is None}
    changes_transaction(state, [(p, before, after, existing_mode(p)),
                                (manifest_path(state), read(manifest_path(state)), encode(m), 0o600)])
    return {'configured': str(p), 'owned': True}


def systemctl(home, *args):
    code, out, err = run_bounded(['systemctl', '--user', *args], dict(os.environ), str(home), 120, include_stderr=True)
    return code, out if not err or code == 0 else (out + '\n' + err).strip()


def unit_path(home):
    return home / '.config/systemd/user' / UNIT


def unit_bytes(m, home):
    # Environment= has no dollar expansion; unlike ExecStart it must not double $.
    env = ''.join('Environment=' + quote_unit(k + '=' + v).replace('$$', '$') + '\n' for k, v in m['env'].items())
    return ('[Unit]\nDescription=TokenMiser native CBM startup (trusted account)\n\n'
            '[Service]\nType=oneshot\nRemainAfterExit=yes\nWorkingDirectory=%h\n' + env +
            'ExecStart=' + quote_unit(m['binary']) + ' daemon start\nTimeoutStartSec=90\n'
            '# No ExecStop: shared native daemon may predate this unit.\n'
            '\n[Install]\nWantedBy=default.target\n').encode()


def verify_unit(home, m):
    p = unit_path(home)
    before = read(p)
    if m.get('unit') is None:
        if before is not None:
            raise ValueError('unowned trusted startup unit; no overwrite')
    elif before is None or digest(before) != m['unit']:
        raise ValueError('owned startup unit changed; preserve operator edits')
    return before


def verify_loaded_unit(home):
    code, out = systemctl(home, 'show', UNIT, '--property=FragmentPath', '--property=DropInPaths', '--all')
    props = dict(line.split('=', 1) for line in out.splitlines() if '=' in line)
    if code or not props.get('FragmentPath') or physical(props['FragmentPath']) != physical(unit_path(home)) or props.get('DropInPaths') != '':
        raise ValueError('effective startup unit differs or has drop-ins; inspect systemctl --user cat ' + UNIT)


def start_native_or_unit(m, home):
    if m['mode'] != 'trusted':
        raise ValueError('external mode does not control daemon lifecycle')
    if m.get('unit') is None:
        return lifecycle(m, home, 'start')
    verify_unit(home, m)
    verify_loaded_unit(home)
    _, active = systemctl(home, 'is-active', UNIT)
    if active == 'active':
        # A oneshot active marker does not prove daemon liveness. An explicit
        # start must still request native startup; do not stop a shared daemon.
        return lifecycle(m, home, 'start')
    if active not in ('inactive', 'failed'):
        raise ValueError('startup unit state unknown or transitional: ' + active)
    code, out = systemctl(home, 'start', UNIT)
    if code:
        raise ValueError('owned unit start failed; native effects may remain: ' + out)
    return {'exit': code, 'output': out, 'via': 'systemd', 'daemon_ready': None}


def enable_startup(state, home, m, start=False):
    if m['mode'] != 'trusted':
        raise ValueError('external mode cannot install a startup unit')
    check_legacy(home)
    p = unit_path(home)
    before = verify_unit(home, m)
    after = unit_bytes(m, home)
    m['unit'] = digest(after)
    changes_transaction(state, [(p, before, after, 0o600), (manifest_path(state), read(manifest_path(state)), encode(m), 0o600)])
    # Native/systemd effects are separate from file transaction. Retain ownership
    # on failure so an operator can retry or remove the unit.
    code, out = systemctl(home, 'daemon-reload')
    if code:
        raise ValueError('startup unit staged; systemctl daemon-reload failed: ' + out)
    verify_loaded_unit(home)
    code, out = systemctl(home, 'enable', UNIT)
    if code:
        raise ValueError('startup unit staged; systemctl enable failed: ' + out)
    startup_result = start_native_or_unit(m, home) if start else None
    return {'startup_enabled': True, 'start_requested': start, 'start_result': startup_result, 'started': False if not start else None,
            'pre_login': 'depends on existing user lingering; unchanged'}


def legacy_present(home):
    return (os.path.lexists(home / '.config/tokenmiser/cbm/manifest.json')
            or any(os.path.lexists(home / '.config/systemd/user' / n) for n in LEGACY_UNITS))


def installation_guidance(home):
    if legacy_present(home):
        return ('Inspect legacy state with --hardened doctor; transition only verified inactive unapproved staging, '
                'or use its original owning removal workflow before trusted install.')
    return ('Run plan --binary /absolute/path/to/codebase-memory-mcp, then install with the same selected binary; '
            '--start and --systemd are optional.')


def check_legacy(home):
    if legacy_present(home):
        raise ValueError('legacy CBM integration present; run transition for inactive unapproved staging or original owning removal')


def transition(state, home):
    """Detach unapproved legacy staging only; no binary/daemon/cache changes."""
    legacy = home / '.config/tokenmiser/cbm'
    if not os.path.lexists(legacy / 'manifest.json'):
        check_legacy(home)
        return {'transitioned': False, 'reason': 'no legacy staging'}
    # Old hardened launcher uses this same directory flock.
    with locked(legacy):
        return detach_staging(state, home, legacy)


def detach_staging(state, home, legacy):
    p = legacy / 'manifest.json'
    raw = read(p)
    if raw is None:
        check_legacy(home)
        return {'transitioned': False, 'reason': 'no legacy staging'}
    m = object_json(raw)
    if m.get('product') != 'TokenMiser-CBM' or m.get('version') != '1.4.0' or m.get('schema') != 1 or m.get('mode') not in ('managed', 'external') or m.get('contract', {}).get('uid') != os.getuid() or m['contract'].get('home') != str(home):
        raise ValueError('unrecognised legacy ownership; use original owner')
    if m.get('compatibility') or m.get('clients') or any(read(legacy / n) is not None for n in ('compatibility.json', 'journal.json', 'lease.json', 'settings-intent.json', 'index-intents.json', 'observed.json')):
        raise ValueError('legacy activation/client/effect evidence present; use original owning recovery/removal')
    expected = {legacy / n for n in ('cbm.py', 'cbm_state.py', 'cbm_protocol.py')}
    if m['mode'] == 'managed':
        expected.update(home / '.config/systemd/user' / n for n in LEGACY_UNITS)
    elif any(os.path.lexists(home / '.config/systemd/user' / n) for n in LEGACY_UNITS):
        raise ValueError('unexpected legacy systemd units; inspect ownership')
    if set(m.get('owned', {})) != {str(x) for x in expected}:
        raise ValueError('unexpected legacy file inventory')
    changes = []
    for f in sorted(expected):
        data = read(f)
        if data is None or digest(data) != m['owned'][str(f)]:
            raise ValueError('legacy owned file drift: ' + str(f))
        changes.append((f, data, None, existing_mode(f)))
    if m['mode'] == 'managed':
        for unit in LEGACY_UNITS:
            for verb, allowed in [('is-active', {'inactive', 'failed'}), ('is-enabled', {'disabled', 'static'})]:
                _, out = systemctl(home, verb, unit)
                if out not in allowed:
                    raise ValueError('legacy unit not confirmed inactive/disabled: ' + unit + ' ' + out)
    inventory = {'roots': [e['identity']['path'] for e in m.get('inventory', [])],
                 'collections': [{'name': e['name'], 'path': e['identity']['path']} for e in m.get('collections', [])]}
    # Preserve the desired inventory as advisory transition evidence, not admission.
    archive = state / 'legacy-inventory.json'
    prior = read(archive)
    saved = encode(inventory)
    if prior is not None and prior != saved:
        raise ValueError('existing transition inventory differs; retain or move it explicitly')
    changes.append((archive, prior, saved, 0o600))
    changes.append((p, raw, None, existing_mode(p)))
    changes_transaction(state, changes)
    if m['mode'] == 'managed':
        code, out = systemctl(home, 'daemon-reload')
        if code:
            return {'transitioned': True, 'warning': 'run systemctl --user daemon-reload: ' + out, 'binary_and_graphs_retained': True, 'daemon_stopped': False, 'inventory_saved': str(archive)}
    return {'transitioned': True, 'binary_and_graphs_retained': True, 'daemon_stopped': False,
            'legacy_inventory': inventory, 'inventory_saved': str(archive)}


def remove(state, home, m, confirm_unit_stop=False):
    before_unit = verify_unit(home, m) if m.get('unit') is not None else None
    changes = []
    for path, record in m['clients'].items():
        p = client_path(path, home, state, m)
        if p != Path(path):
            raise ValueError('owned configuration path changed identity: ' + path)
        before = read(p)
        if before is None:
            raise ValueError('owned client file missing: ' + path)
        if record.get('format') == 'toml':
            obj = parse_toml(before)
            block = unb64(record['block'])
            if obj.get('mcp_servers', {}).get(NAME) != record['entry'] or before.count(block) != 1:
                raise ValueError('owned Codex registration changed: ' + path)
            after = before.replace(block, b'', 1)
            remaining = parse_toml(after)
            # Removing a table can reparent later bare TOML keys. Verify all
            # non-owned semantic data, not only absence of the server name.
            expected = obj
            del expected['mcp_servers'][NAME]
            if not expected['mcp_servers'] and 'mcp_servers' not in remaining:
                del expected['mcp_servers']
            if remaining != expected:
                raise ValueError('Codex removal would change unrelated configuration; detach manually')
            changes.append((p, before, None if record['created'] and not after else after, existing_mode(p)))
            continue
        obj = object_json(before)
        servers = obj.get(record['map'])
        if not isinstance(servers, dict) or servers.get(NAME) != record['entry']:
            raise ValueError('owned registration changed: ' + path)
        del servers[NAME]
        if not servers and record['map_created']:
            del obj[record['map']]
        after = None if record['created'] and not obj else encode(obj)
        changes.append((p, before, after, existing_mode(p)))
    unit_stop_requested = False
    if before_unit is not None:
        verify_loaded_unit(home)
        _, active = systemctl(home, 'is-active', UNIT)
        if active not in ('inactive','failed'):
            if not confirm_unit_stop or active != 'active':
                raise ValueError('startup unit not confirmed inactive; drain clients, inspect status and use remove --confirm-unit-stop for an active owned unit')
            code, out = systemctl(home, 'stop', UNIT)
            if code:
                raise ValueError('owned unit stop failed; native effects may remain: ' + out)
            _, active = systemctl(home, 'is-active', UNIT)
            if active not in ('inactive','failed'):
                raise ValueError('owned unit not confirmed inactive after stop')
            unit_stop_requested = True
        code, out = systemctl(home, 'disable', UNIT)
        if code:
            raise ValueError('cannot disable owned startup unit: ' + out)
        changes.append((unit_path(home), before_unit, None, existing_mode(unit_path(home))))
    changes.append((manifest_path(state), read(manifest_path(state)), None, 0o600))
    changes_transaction(state, changes)
    result = {'removed': True, 'binary_and_graphs_retained': True, 'daemon_stopped': None if unit_stop_requested else False, 'unit_stop_requested': unit_stop_requested}
    if before_unit is not None:
        code, out = systemctl(home, 'daemon-reload')
        if code:
            result['warning'] = 'run systemctl --user daemon-reload: ' + out
    return result


class NativeReplyError(ValueError):
    """Preserve an actual native failure reply for compact diagnostic callers."""
    def __init__(self, message, result):
        super().__init__(message)
        self.result = result


def active_query(m, home, cwd, tool=None, arguments=None, call_timeout=120):
    if m['mode'] == 'trusted':
        check_legacy(home)
    # This opens a real native frontend; native auto-index/watch settings may
    # cause effects. No such call is made by install/status/configure.
    with Session([executable(home, m['binary'])], root(cwd), env_for(m), timeout=30,
                 total_timeout=call_timeout + 180, negotiate=True, client_version=VERSION) as session:
        tools = session.tools()
        result = {'protocol': session.protocol, 'tools': tools}
        if tool is not None:
            if tool not in tools:
                raise ValueError('native tool unavailable: ' + tool)
            schema = tools[tool]
            required = schema.get('required', [])
            props = schema.get('properties', {})
            if (not isinstance(required, list) or not isinstance(props, dict)
                    or any(not isinstance(k, str) or k not in arguments for k in required)
                    or any(k not in props for k in arguments)):
                raise ValueError('arguments do not match discovered tool schema; inspect capabilities')
            reply = session.request('tools/call', {'name': tool, 'arguments': arguments}, timeout=call_timeout)
            result['result'] = reply
            if reply.get('isError', False) is not False:
                raise NativeReplyError('native tool reported error: ' + tool, result)
            content = reply.get('content')
            structured = reply.get('structuredContent')
            if not isinstance(content, list) and not isinstance(structured, dict):
                raise ValueError('malformed native tool result: ' + tool)
            # Some native releases return error payloads without setting isError.
            payload = structured
            if payload is None and isinstance(content, list) and len(content) == 1 and isinstance(content[0], dict) and content[0].get('type') == 'text':
                try:
                    payload = strict_json(content[0].get('text', ''))
                except (ValueError, TypeError):
                    pass  # plain text is valid MCP; do not infer semantic success
            if isinstance(payload, dict) and (payload.get('error') or payload.get('success') is False or payload.get('state') in ('failed', 'error', 'cancelled') or payload.get('status') in ('failed', 'error', 'cancelled')):
                raise NativeReplyError('native tool reported failure: ' + tool + ': ' + str(payload)[:2048], result)
            result['result'] = reply  # retain native response shape, no inferred freshness
        return result


def timeout_seconds(value):
    seconds = int(value)
    if not 1 <= seconds <= 86400:
        raise argparse.ArgumentTypeError('timeout must be between 1 and 86400 seconds')
    return seconds


def nonnegative_offset(value):
    offset = int(value)
    if offset < 0 or offset > 2147483647:
        raise argparse.ArgumentTypeError('offset must be between 0 and 2147483647')
    return offset


def parser():
    p = argparse.ArgumentParser(description=__doc__, epilog='Strict legacy workflow: cbm.py --hardened --help')
    s = p.add_subparsers(dest='action', required=True)
    for name in ('install', 'plan', 'apply'):
        q = s.add_parser(name)
        q.add_argument('--mode', choices=('trusted', 'external', 'disabled'), default='trusted')
        q.add_argument('--binary'); q.add_argument('--cache'); q.add_argument('--runtime')
        q.add_argument('--xdg-config-home'); q.add_argument('--xdg-cache-home')
        q.add_argument('--import-legacy-inventory', action='store_true')
        q.add_argument('--root', action='append', default=[])
        q.add_argument('--collection', action='append', default=[], metavar='NAME=PATH')
        q.add_argument('--start', action='store_true'); q.add_argument('--systemd', action='store_true')
    for name in ('status', 'doctor', 'client-config', 'startup-enable', 'startup-disable', 'recover', 'collections'):
        s.add_parser(name)
    q = s.add_parser('start'); q.add_argument('--native', action='store_true', help='request native startup directly, without consulting systemd')
    q = s.add_parser('remove'); q.add_argument('--confirm-unit-stop', action='store_true', help='allow systemd to stop the active owned unit; may terminate shared daemon processes')
    for name in ('stop', 'restart'):
        q = s.add_parser(name); q.add_argument('--confirm-shared-stop', action='store_true', required=True)
    q = s.add_parser('transition'); q.add_argument('--confirm', action='store_true', required=True)
    q = s.add_parser('configure'); q.add_argument('--harness', choices=('claude','vscode','cursor','codex','custom'), required=True); q.add_argument('--config')
    q = s.add_parser('discover'); q.add_argument('root', nargs='*'); q.add_argument('--collection', action='append', default=[])
    q = s.add_parser('collection-add'); q.add_argument('name'); q.add_argument('root')
    q = s.add_parser('collection-remove'); q.add_argument('name')
    for name in ('register', 'unregister'):
        q = s.add_parser(name); q.add_argument('root', nargs='+'); q.add_argument('--dry-run', action='store_true')
    for name in ('capabilities', 'projects', 'verify', 'index', 'index-status'):
        q = s.add_parser(name); q.add_argument('--cwd', default=os.getcwd())
        if name in ('projects', 'verify', 'index', 'index-status'):
            q.add_argument('--result-only', action='store_true', help='omit discovered tool schemas; retain protocol, native MCP result and notes')
        if name == 'projects':
            q.add_argument('--offset', type=nonnegative_offset, help='explicit native page offset; requires discovered schema support')
        if name in ('index', 'index-status'):
            q.add_argument('root'); q.add_argument('--name')
        if name == 'index':
            q.add_argument('--confirm-index', action='store_true', required=True); q.add_argument('--async', dest='async_index', action='store_true')
            q.add_argument('--timeout', type=timeout_seconds, default=1800, metavar='SECONDS')
        if name == 'verify':
            q.add_argument('--project'); q.add_argument('--query-tool', choices=('index_status','get_graph_schema','get_architecture'), default='index_status')
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        home, state = home_paths()
        action = args.action
        if action == 'discover':
            collections = (load(state) or {}).get('collections', {}) if args.collection or not args.root else {}
            names = args.collection or ([] if args.root else list(collections))
            if not args.root and not names:
                raise ValueError('provide a discovery root or registered collection')
            result = discover(args.root + [collections[n] for n in names])
        elif action in ('plan', 'install', 'apply') and args.mode == 'disabled':
            result = {'mode': 'disabled', 'changed': False}
        elif action in ('plan', 'install', 'apply'):
            if args.mode == 'external' and (args.start or args.systemd):
                raise ValueError('external mode cannot start daemon or configure startup')
            m = {'product': PRODUCT, 'schema': 1, 'version': VERSION, 'uid': os.getuid(), 'mode': args.mode,
                 'binary': executable(home, args.binary), 'env': environment(args, home), 'roots': sorted(set(map(root, args.root))), 'collections': parse_collections(args.collection), 'clients': {}, 'unit': None}
            if action == 'plan':
                if args.import_legacy_inventory:
                    import_inventory(state, m)
                result = {'plan': m, 'native_checks': 'not run', 'legacy_present': legacy_present(home)}
            else:
                with locked(state):
                    if read(state / 'journal.json') is not None:
                        raise ValueError('pending transaction; recover first')
                    if args.mode == 'trusted':
                        check_legacy(home)
                    if args.import_legacy_inventory:
                        import_inventory(state, m)
                    old = load(state)
                    if old:
                        prior_env = dict(old['env'])
                        for key, default in [('XDG_CONFIG_HOME', home / '.config'), ('XDG_CACHE_HOME', home / '.cache')]:
                            prior_env.setdefault(key, str(physical(os.environ.get(key) or default)))
                        if any(old[k] != m[k] for k in ('mode','binary')) or prior_env != m['env']:
                            raise ValueError('integration differs; remove metadata first (native data retained)')
                        imported_roots = m['roots']
                        for name, path in m['collections'].items():
                            add_collection(old, name, path)
                        m = old
                        m['roots'] = sorted(set(m['roots']) | set(imported_roots))
                    if args.systemd: verify_unit(home, m)
                    save(state, m)
                    result = {'installed': True, 'mode': m['mode'], 'binary': m['binary'], 'native_validation': 'not run'}
                    if args.systemd:
                        result['startup'] = enable_startup(state, home, m, start=args.start)
                    elif args.start:
                        result['start'] = start_native_or_unit(m, home)
                    if args.start:
                        result['daemon_status'] = daemon_status(m, home)
        elif action in ('status', 'doctor'):
            pending = read(state / 'journal.json') is not None
            m = None if pending else load(state)
            if pending:
                result = {'installed': None, 'pending_transaction': True, 'readiness': 'unknown; recover file transaction before native operations'}
            elif m is None:
                result = {'installed': False, 'legacy_present': legacy_present(home), 'next_action': installation_guidance(home),
                          'covers': 'only this trusted integration. The binary and .mcp.json entry of install.py --install-cbm '
                                    'are not recorded here; do not run cbm.py install on top of them.'}
            else:
                result = {'installed': True, 'mode': m['mode'], 'binary': m['binary'], 'roots': m['roots'], 'collections': m.get('collections', {}),
                          'version': observed_command(m, home, ['--version']), 'daemon_status': daemon_status(m, home),
                          'startup_unit_owned': m.get('unit') is not None, 'pending_transaction': read(state / 'journal.json') is not None,
                          'readiness': 'not established; use verify for active MCP query'}
                if m.get('unit') is not None:
                    try:
                        verify_unit(home, m)
                        result['startup_unit'] = {verb: dict(zip(('exit','output'),systemctl(home, verb, UNIT))) for verb in ('is-active','is-enabled')}
                    except (ValueError, OSError, TimeoutError, subprocess.SubprocessError) as exc:
                        result['startup_unit'] = {'error': str(exc)}
        elif action == 'client-config' and not os.path.lexists(manifest_path(state)) and not os.path.lexists(state / 'journal.json'):
            # Do not create a state directory merely to explain a missing installation.
            raise ValueError('No trusted/external integration configured. ' + installation_guidance(home))
        else:
            with locked(state):
                if action == 'recover':
                    result = recover(state)
                else:
                    if read(state / 'journal.json') is not None:
                        raise ValueError('pending transaction; recover first')
                    if action == 'transition':
                        result = transition(state, home)
                    else:
                        m = load(state)
                        if m is None:
                            raise ValueError('No trusted/external integration configured. ' + installation_guidance(home))
                        if action == 'client-config': result = templates(m)
                        elif action == 'configure': result = configure(state, home, m, args.harness, args.config)
                        elif action == 'startup-enable': result = enable_startup(state, home, m)
                        elif action == 'startup-disable':
                            if m['mode'] != 'trusted' or m.get('unit') is None: raise ValueError('no owned startup unit')
                            verify_unit(home, m)
                            verify_loaded_unit(home)
                            code, out = systemctl(home, 'disable', UNIT)
                            if code: raise ValueError('systemctl disable failed: ' + out)
                            result = {'startup_enabled': False, 'daemon_stopped': False}
                        elif action == 'remove': result = remove(state, home, m, args.confirm_unit_stop)
                        elif action in ('start', 'stop', 'restart'):
                            check_legacy(home)
                            if action in ('stop','restart'):
                                if m.get('unit') is not None:
                                    verify_unit(home, m)
                                    verify_loaded_unit(home)
                                result = lifecycle(m, home, 'stop')
                                if m.get('unit') is not None:
                                    verify_unit(home, m)
                                    verify_loaded_unit(home)
                                    code, out = systemctl(home, 'stop', UNIT)
                                    if code: raise ValueError('native stop completed; systemd stop failed: ' + out)
                                if action == 'restart':
                                    result = start_native_or_unit(m, home)
                            else: result = lifecycle(m, home, 'start') if args.native else start_native_or_unit(m, home)
                            result['daemon_status'] = daemon_status(m, home)
                        elif action in ('register','unregister'):
                            values = set(map(root if action == 'register' else lambda v: str(physical(v)), args.root))
                            m['roots'] = sorted(set(m['roots']) | values if action == 'register' else set(m['roots']) - values)
                            if not args.dry_run: save(state, m)
                            result = {'roots': m['roots'], 'native_graphs_changed': False, 'dry_run': args.dry_run}
                        elif action in ('collections','collection-add','collection-remove'):
                            if action == 'collection-add': add_collection(m, args.name, root(args.root)); save(state, m)
                            elif action == 'collection-remove':
                                if args.name not in m.get('collections', {}): raise ValueError('unknown collection')
                                del m['collections'][args.name]; save(state, m)
                            result = {'collections': m.get('collections', {}), 'native_graphs_changed': False}
                        elif action == 'capabilities':
                            result = active_query(m, home, args.cwd)
                            result['version'] = observed_command(m, home, ['--version'])
                            result['daemon_help'] = observed_command(m, home, ['daemon','--help'])
                        elif action == 'projects':
                            result = active_query(m, home, args.cwd, 'list_projects', {} if args.offset is None else {'offset': args.offset})
                        elif action == 'verify':
                            result = active_query(m, home, args.cwd, args.query_tool if args.project else 'list_projects', {'project': args.project} if args.project else {})
                            result['mcp_query'] = 'response received; semantic correctness and graph freshness not certified'
                        elif action in ('index','index-status'):
                            if action == 'index' and m['mode'] != 'trusted': raise ValueError('external mode does not perform explicit indexing')
                            params = {'repo_path': root(args.root)}
                            if args.name: params['name'] = args.name
                            if action == 'index-status': params['status'] = True
                            elif args.async_index: params['async'] = True
                            result = active_query(m, home, args.cwd, 'index_repository', params, call_timeout=getattr(args, 'timeout', 120))
                            result['note'] = 'native response; verify index completion and freshness separately; do not retry uncertain results automatically'
        if getattr(args, 'result_only', False):
            result.pop('tools', None)
        print(encode(result).decode(), end='')
        return 0
    except NativeReplyError as exc:
        if getattr(args, 'result_only', False):
            result = dict(exc.result)
            result.pop('tools', None)
            result['error'] = str(exc)
            print(encode(result).decode(), end='')
        print('CBM trusted operation incomplete: ' + str(exc), file=sys.stderr)
        return 1
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RuntimeError, TimeoutError, EOFError, RecursionError, subprocess.SubprocessError) as exc:
        print('CBM trusted operation incomplete: ' + str(exc), file=sys.stderr)
        return 1
