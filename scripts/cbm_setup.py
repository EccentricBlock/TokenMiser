"""Opt-in CBM installation for `install.py --install-cbm`: one pinned upstream release and one `.mcp.json` entry.

It fetches one pinned archive over HTTPS, checks its size and SHA-256 before opening it and takes only the
executable from it. It never runs the upstream install.sh. The one thing it runs is that verified executable, as
`config set ui_enabled false`, to turn CBM's web UI off. None of the results is recorded as TokenMiser's, so
uninstall leaves them.

taskmaster_setup.py uses the same download, checks and publication (install_release) for bd and Dolt.
"""
import contextlib
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

NAME = 'codebase-memory-mcp'
VERSION = '0.13.0'
URL = f'https://github.com/DeusData/{NAME}/releases/download/v{VERSION}/{NAME}-linux-{{arch}}-portable.tar.gz'
# The static "portable" builds: the other amd64 build of this release needs glibc 2.43.
# Per architecture: archive SHA-256 (equal in GitHub's asset digest and checksums.txt), archive bytes, and the
# SHA-256 of the executable inside it. Change all of them together with VERSION.
PINS = {'amd64': ('1d5faa15a19db9237fc5ccba5820f9c8c097b9e5001e28e99df7af98614c7681', 51291230,
                  '5de0b8c9dcf511fe1960c5f42f1b06f3bb9426a3a1beb5e7b3c7bb12567b090e'),
        'arm64': ('499af48ba7988bb32c5a416bb7eadf1d199224fa9f0f05133d83bb6da300e558', 50215139,
                  '3760b10a83dc2a1589f829088da74f2b236f52b864e5fa010c98d6d57f70f4d3')}
MACHINES = {'x86_64': 'amd64', 'amd64': 'amd64', 'aarch64': 'arm64', 'arm64': 'arm64'}
MCP = '.mcp.json'
CACHE_DIR = '.codebase-memory'
RUNTIME_DIR = CACHE_DIR + '/run'
# .mcp.json is committed and shared, so no account's paths go in it: Claude Code expands ${HOME}, and the CBM
# directories are relative, so each checkout has its own cache and daemon. 0.13.0 serves a web UI on
# 127.0.0.1:9749 unless told not to; the setting is stored per cache, so a fresh clone needs the argument.
ENTRY = {'type': 'stdio', 'command': '${HOME}/.local/bin/' + NAME, 'args': ['--ui=false'],
         'env': {'CBM_CACHE_DIR': CACHE_DIR, 'CBM_RUNTIME_DIR': RUNTIME_DIR}}
PATH_KEYS = ('CBM_CACHE_DIR', 'CBM_RUNTIME_DIR')    # paths, so printed; used for the one command that is run
# CBM does not start without run/, so .gitkeep carries it into clones; the rest of the directory stays local.
DIRECTORY_FILES = ((CACHE_DIR + '/.gitignore', b"""# Written by TokenMiser's --install-cbm. CBM's cache and runtime files stay on this machine.
*
!.gitignore
!run/
run/*
!run/.gitkeep
"""), (RUNTIME_DIR + '/.gitkeep', b''))
# Bytes of <resolved runtime directory>/cbm-daemon-<uid>: measured, 0.13.0 starts with 81 and not with 82.
SOCKET_LIMIT = 81
COMMAND_TIMEOUT = 60
SOCKET_TIMEOUT = 30    # for each blocking socket operation
DEADLINE = 900    # compared between reads only, so not a hard limit on the total time


def say(api, text):
    print('CBM: ' + api.display(text))


def linux_arch():
    """'amd64' or 'arm64' on a Linux machine with a pinned release, else None."""
    return MACHINES.get(platform.machine().lower()) if sys.platform == 'linux' else None


def architecture():
    arch = linux_arch()
    if arch is None:
        raise ValueError(f'--install-cbm supports Linux on x86_64 or arm64 only, not {sys.platform} on '
                         f'{platform.machine() or "unknown"}; install CBM yourself and leave the option out')
    return arch


def destination(name=NAME):
    home = Path.home()
    if not home.is_absolute():
        raise ValueError('HOME must be an absolute path')
    return home / '.local/bin' / name


def on_path(directory):
    """True when PATH leads to the directory, however the entry is written (a trailing slash, a link)."""
    return os.path.realpath(directory) in (os.path.realpath(d) for d in os.get_exec_path() if os.path.isabs(d))


def preflight():
    """Refuse an unsupported host before the installer writes anything."""
    architecture()
    destination()


class HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith('https://'):
            raise ValueError('download refused: redirected away from HTTPS')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url):
    if not url.lower().startswith('https://'):
        raise ValueError('download refused: not an HTTPS address')
    return urllib.request.build_opener(HttpsOnly).open(url, timeout=SOCKET_TIMEOUT)


def download(url, target, size, sha256):
    """Save url to the new file target, which must end up with exactly this size and SHA-256."""
    total, digest, deadline = 0, hashlib.sha256(), time.monotonic() + DEADLINE
    try:
        # Mode 0600 whatever the umask is: the extractor refuses a group- or world-writable archive.
        with open_url(url) as response, os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as out:
            while chunk := response.read1(1 << 16):
                total += len(chunk)
                if total > size:
                    raise ValueError(f'download is larger than the pinned {size} bytes')
                if time.monotonic() > deadline:
                    raise ValueError(f'download took longer than {DEADLINE} seconds')
                digest.update(chunk)
                out.write(chunk)
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError(f'download failed (is this host offline?): {exc}') from exc
    if total != size:
        raise ValueError(f'download is truncated: {total} of the pinned {size} bytes')
    if digest.hexdigest() != sha256:
        raise ValueError(f'download SHA-256 {digest.hexdigest()} differs from the pinned {sha256}')


def file_sha256(path):
    digest = hashlib.sha256()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        while chunk := stream.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def binary_state(path, sha256):
    """absent | same (a regular file with the pinned content) | different (anything else, including a link)."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return 'absent'
    return 'same' if stat.S_ISREG(info.st_mode) and file_sha256(path) == sha256 else 'different'


def publish(source, target, sha256, tag='cbm'):
    """Put a mode 0755 copy of source at target in one step, never replacing anything."""
    fd, temp = tempfile.mkstemp(prefix=f'.tokenmiser-{tag}-', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as out, open(source, 'rb') as stream:
            shutil.copyfileobj(stream, out)
            out.flush()
            os.fchmod(out.fileno(), 0o755)
            os.fsync(out.fileno())
        try:
            os.link(temp, target)
        except FileExistsError:
            if binary_state(target, sha256) != 'same':
                raise ValueError(f'{target} appeared during the download and differs; not overwritten') from None
    finally:
        Path(temp).unlink(missing_ok=True)


@contextlib.contextmanager
def no_group_write():
    """Directories created inside are not group- or world-writable; mkdir's mode does not reach parents."""
    previous = os.umask(0o022)
    os.umask(previous | 0o022)
    try:
        yield
    finally:
        os.umask(previous)


def install_release(url, target, size, archive_sha, binary_sha, tag):
    """Install as target the one executable of that name in a pinned release archive. tag names temporary files."""
    scripts = str(Path(__file__).resolve().parent)
    if scripts not in sys.path:
        sys.path.append(scripts)
    from cbm import extract_binary  # the archive member rules of the CBM control plane
    from skill_setup import trapped_signals

    with no_group_write():    # cbm_trusted refuses a binary below a group-writable directory
        target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    info = target.parent.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o002:
        raise ValueError(f'{target.parent} is not owned by this user or is world-writable; nothing installed')
    # A terminating signal removes the partial files and is then delivered.
    with trapped_signals(), tempfile.TemporaryDirectory(prefix=f'tokenmiser-{tag}-') as temp:
        work = Path(temp).resolve()
        download(url, work / 'archive.tar.gz', size, archive_sha)
        extract_binary(work / 'archive.tar.gz', work / target.name, target.name)
        if file_sha256(work / target.name) != binary_sha:
            raise ValueError('the extracted executable differs from the pinned one; nothing installed')
        publish(work / target.name, target, binary_sha, tag)


def install_binary(arch, target):
    archive_sha, size, binary_sha = PINS[arch]
    install_release(URL.format(arch=arch), target, size, archive_sha, binary_sha, 'cbm')


def shown(entry):
    """An entry as printed. Environment and header values may be secrets, so only their names are shown, except
    for the two CBM directories in env, which are paths."""
    if not isinstance(entry, dict):
        return '(not an object; value not shown)'
    copy = dict(entry)
    for key in ('env', 'headers'):
        if key in copy:
            copy[key] = ({name: value if key == 'env' and name in PATH_KEYS and isinstance(value, str) else '<redacted>'
                          for name, value in copy[key].items()} if isinstance(copy[key], dict) else '<redacted>')
    return json.dumps(copy, sort_keys=True)


def directory(entry, key):
    """The entry's value for one of PATH_KEYS with ${HOME} expanded, or None.

    A value that still holds '${' names another variable, which only the client can expand.
    """
    env = entry.get('env') if isinstance(entry, dict) else None
    value = env.get(key) if isinstance(env, dict) else None
    return value.replace('${HOME}', str(Path.home())) if isinstance(value, str) and value else None


def runs_executable(root, entry, target, sha256):
    """True when the entry starts the pinned executable, or names it bare and leaves the choice to PATH."""
    if not isinstance(entry, dict) or entry.get('type', 'stdio') != 'stdio' or not isinstance(entry.get('command'), str):
        return False
    command = entry['command'].replace('${HOME}', str(Path.home()))
    if '/' not in command:
        return command == NAME
    path = os.path.realpath(root / command)
    try:
        return path == os.path.realpath(target) or binary_state(Path(path), sha256) == 'same'
    except (OSError, ValueError):
        return False


def path_decides(entry, target, sha256):
    """True when an entry that names the command bare may not get this executable: it sets PATH, or PATH here does not
    lead to it."""
    if entry['command'] != NAME:
        return False
    env = entry.get('env')
    found = shutil.which(NAME)
    if (isinstance(env, dict) and 'PATH' in env) or found is None:
        return True
    path = os.path.realpath(found)
    try:
        return path != os.path.realpath(target) and binary_state(Path(path), sha256) != 'same'
    except (OSError, ValueError):
        return True


def uses_project_directories(root, entry):
    value = directory(entry, 'CBM_RUNTIME_DIR')
    return (value is not None and '${' not in value
            and os.path.realpath(root / value) == os.path.realpath(root / RUNTIME_DIR))


def refused_directory(runtime, cache):
    """(directory, reason) for which CBM refuses the runtime directory, or None. Directories not yet there are skipped.

    Measured on 0.13.0: nothing on the resolved path may be world-writable unless it is root's and sticky (/var/tmp), and
    the runtime directory itself must otherwise be this user's and writable. The cache directory is left out of the
    first rule, because CBM sets it to 0700 before looking.
    """
    resolved = Path(os.path.realpath(runtime))
    for path in (resolved, *resolved.parents):
        try:
            info = path.stat()
        except FileNotFoundError:
            continue
        if info.st_uid == 0 and info.st_mode & stat.S_ISVTX:
            continue
        if info.st_mode & stat.S_IWOTH and path != cache:
            return path, 'is world-writable'
        if path == resolved and (info.st_uid != os.getuid() or not os.access(path, os.W_OK | os.X_OK)):
            return path, 'is not a directory of yours that you can write to'
    return None


def start_problems(root, entry, will_create):
    """Warnings about a runtime directory with which CBM does not start.

    A relative value resolves against the project directory. Nothing is created here: the path comes from an entry
    that may point anywhere.
    """
    value = directory(entry, 'CBM_RUNTIME_DIR')
    if value is None or '${' in value:
        return []
    path, problems = root / value, []
    if not will_create and not os.path.isdir(path):
        problems.append(f'WARNING: the CBM_RUNTIME_DIR directory of this entry does not exist, and CBM {VERSION} does not '
                        f'start without it. Create it with mode 0700: mkdir -p -m 700 {shlex.quote(str(path))}')
    cache = directory(entry, 'CBM_CACHE_DIR')
    refused = refused_directory(path, Path(os.path.realpath(root / cache)) if cache else None)
    if refused:
        problems.append(f'WARNING: CBM {VERSION} cannot start: {refused[0]} {refused[1]}, so it refuses the runtime '
                        'directory. Use a directory of yours that others cannot write to, on such a path.')
    resolved = os.path.realpath(path)
    excess = len(os.fsencode(f'{resolved}/cbm-daemon-{os.getuid()}')) - SOCKET_LIMIT
    if excess > 0:
        problems.append(f'WARNING: CBM {VERSION} cannot start: the path {resolved} is too long for its Unix socket by '
                        f'{excess} byte(s); CBM itself only says "secure daemon endpoint could not be created". Use a '
                        'project path that much shorter, or set CBM_RUNTIME_DIR in the entry to a short directory of mode 0700.')
    return problems


def run_refusal(root, env, cache):
    """Why `config set` is not run with these directories, or None.

    The entry is shared content, and CBM changes what it is pointed at: it sets the cache directory to mode 0700 and
    writes its database there. So the command runs only on the two places expected.
    """
    own = os.path.realpath(root)
    expected = (os.path.join(own, CACHE_DIR), os.path.realpath(Path.home() / '.cache' / NAME))
    resolved = os.path.realpath(cache)
    if resolved not in expected:
        return f'the cache {cache} is neither the target\'s {CACHE_DIR} nor the default account cache'
    runtime = env.get('CBM_RUNTIME_DIR')
    if runtime and os.path.realpath(root / runtime) != os.path.join(own, RUNTIME_DIR):
        return f'CBM_RUNTIME_DIR {runtime} is not the target\'s {RUNTIME_DIR}'
    database = os.path.join(resolved, '_config.db')
    try:
        info = os.lstat(database)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return f'{database} is not a regular file with a single link'
    return None


def plan_entry(api, root, server, target, sha256):
    """Return (old bytes, new bytes, name and value of the CBM entry that will be in effect, lines to print).

    A line may be a function that returns it.

    old == new means that .mcp.json stays as it is. An existing entry is never edited.
    """
    raw = api.read(root, MCP)    # refuses a symbolic link, a hard link and anything but a regular file
    try:
        document = {} if raw is None else json.loads(raw.decode('utf-8'), object_pairs_hook=api.unique,
                                                     parse_constant=api.reject_constant)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f'{MCP} is not valid JSON and was left unchanged: {exc}') from exc
    if not isinstance(document, dict) or not isinstance(document.get('mcpServers', {}), dict):
        raise ValueError(f'{MCP} does not hold an object of MCP servers and was left unchanged')
    servers = document.get('mcpServers', {})
    if server in servers:
        found = servers[server]
        if found == ENTRY:
            notes = [f'{MCP} already holds the "{server}" entry']
        elif runs_executable(root, found, target, sha256):
            def note():    # asked after the download, which may be what puts the executable on PATH
                how = (f'names {NAME} without a path, so PATH decides which executable it runs'
                       if path_decides(found, target, sha256) else 'runs this executable')
                return f'{MCP} already has a "{server}" entry that {how}; it is left as it is: {shown(found)}'
            notes = [note]
        else:
            notes = [f'{MCP} already defines "{server}" differently; it was left unchanged.',
                     '  existing:  ' + shown(found),
                     '  --install-cbm would add:  ' + json.dumps(ENTRY, sort_keys=True)]
        return raw, raw, server, found, notes
    others = [name for name, entry in servers.items()
              if isinstance(entry, dict) and isinstance(entry.get('command'), str) and Path(entry['command']).name == NAME]
    if others:
        name = next((n for n in others if runs_executable(root, servers[n], target, sha256)), others[0])
        return raw, raw, name, servers[name], [f'{MCP} already runs CBM as {", ".join(others)}; it is left as it is and '
                                               f'no second entry "{server}" was added']
    document['mcpServers'] = {**servers, server: ENTRY}
    # Keep the file's indentation, line endings and final newline; other layout is normalised.
    indent = re.search(rb'\n([ \t]+)', raw or b'')
    text = json.dumps(document, indent=indent[1].decode() if indent else 2, ensure_ascii=False, allow_nan=False)
    if raw is None or raw.endswith(b'\n'):
        text += '\n'
    if raw is not None and b'\r\n' in raw:
        text = text.replace('\n', '\r\n')
    return raw, text.encode('utf-8'), server, ENTRY, []


def web_ui(api, root, name, entry, target, sha256, dry_run, outside):
    """Turn CBM's web UI off in the cache the entry uses, and say how to turn it on. False when that failed.

    Appends to outside the cache directory written to, when it is not below the target.
    """
    args = entry.get('args') if isinstance(entry, dict) else None
    args = args if isinstance(args, list) else []
    manual = f'`{NAME} config set ui_enabled false` with the CBM_CACHE_DIR of the entry turns it off'
    if not runs_executable(root, entry, target, sha256):
        say(api, f'the web UI setting was not changed: "{name}" does not run the pinned executable. CBM {VERSION} serves '
                 f'it on 127.0.0.1:9749 by default; {manual}.')
        return True
    if '--ui=true' in args:
        say(api, f'the web UI stays on (127.0.0.1:9749): the args of "{name}" hold --ui=true')
        return True
    values = {key: directory(entry, key) for key in PATH_KEYS}
    values = {key: value for key, value in values.items() if value is not None}
    if any('${' in value for value in values.values()):
        say(api, f'WARNING: the web UI was not turned off: "{name}" names a CBM directory with a variable that only the '
                 f'client can expand; {manual}.')
        return True
    # Only the two CBM directories of the entry: .mcp.json is shared, so nothing else of it may shape this process.
    env = {**os.environ, **values}
    # 0.13.0 ignores XDG_CACHE_HOME for its default cache.
    cache = root / (env.get('CBM_CACHE_DIR') or Path.home() / '.cache' / NAME)
    prefix = ''.join(f'{key}={shlex.quote(value)} ' for key, value in values.items())
    command = f'cd {shlex.quote(str(root))} && {prefix}{shlex.quote(str(target))} config set ui_enabled'
    refusal = run_refusal(root, env, cache)
    if refusal:
        say(api, f'WARNING: the web UI was not turned off: {refusal}. To do it yourself, after checking those paths: '
                 f'{command} false')
        return True
    if dry_run:
        say(api, f'would turn the web UI off (`config set ui_enabled false`) in {cache}')
        return True
    if not Path(os.path.realpath(cache)).is_relative_to(os.path.realpath(root)):
        outside.append(str(cache))
    try:
        done = subprocess.run([str(target), 'config', 'set', 'ui_enabled', 'false'], cwd=root, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=COMMAND_TIMEOUT)
        lines = done.stderr.decode('utf-8', 'replace').strip().splitlines()
        failure = None if done.returncode == 0 else f'exited {done.returncode}' + (f': {lines[-1]}' if lines else '')
    except subprocess.TimeoutExpired:
        failure = f'did not finish within {COMMAND_TIMEOUT} seconds'
    if failure:
        say(api, f'ERROR: could not turn the web UI off in {cache}: `config set ui_enabled false` {failure}')
        return False
    say(api, f'turned the web UI off in {cache}')
    if '--ui=false' in args:
        say(api, f'to turn it on again (127.0.0.1:9749), change "--ui=false" to "--ui=true" in the args of "{name}" in '
                 f'{MCP} and restart the client')
    else:
        say(api, f'to turn it on again: {command} true')
        say(api, 'the setting belongs to that cache: where there is none yet (another machine or, for a per-project cache, '
                 'a fresh clone) the web UI is on until install --install-cbm runs there or the entry has --ui=false')
    return True


def run(api, root, action, dry_run, server, layout):
    """action is 'install' or 'check'.

    Return (ready, files of the target changed, paths outside the target written to). ready is True when nothing is
    left to do, or, on a dry run, nothing stands in the way.
    """
    changed, outside = 0, []
    try:
        arch = architecture()
        target = destination()
        sha256 = PINS[arch][2]
        # Planned first, so that a bad file stops before the download.
        before, after, name, entry, notes = plan_entry(api, root, server, target, sha256)
        adding = before != after
        # A file of the target is never replaced; api.read refuses a linked directory.
        missing = []
        if uses_project_directories(root, entry):
            for rel, data in DIRECTORY_FILES:
                old = api.read(root, rel)
                if old is None:
                    missing.append((rel, None, data))
                elif data and old != data:
                    notes.append(f'{rel} already exists and was left as it is; it has to keep the cache out of Git')
        state = binary_state(target, sha256)
        ready = True
        if state == 'different':
            say(api, f'{target} exists and is not the pinned {VERSION} executable; it was not overwritten and {MCP} was not '
                     'changed. Move it away and run install --install-cbm again, or keep it and leave the option out.')
            return False, changed, outside
        if state == 'same':
            say(api, f'{target} is already the pinned {VERSION} executable')
            if not os.access(target, os.X_OK):
                say(api, f'it is not executable; run `chmod 755 {target}`')
                ready = False
        elif action == 'check':
            say(api, f'{target} is not installed')
            ready = False
        elif dry_run:
            say(api, f'would download {URL.format(arch=arch)} (network), require SHA-256 {PINS[arch][0]} and install the '
                     f'executable as {target}')
        else:
            say(api, f'downloading {URL.format(arch=arch)} (network)')
            sys.stdout.flush()
            install_binary(arch, target)
            outside.append(str(target))
            say(api, f'installed {VERSION} as {target}')
        for note in notes:
            say(api, note() if callable(note) else note)
        if isinstance(entry, dict) and entry.get('command') == NAME:
            say(api, f'"{name}" names the command bare, so the client that starts it needs {target.parent} on its own PATH, which '
                     f'may differ from this one; "command": "{ENTRY["command"]}" avoids that')
        if action == 'check':
            if adding:
                say(api, f'{MCP} has no "{server}" entry')
                ready = False
            for rel, _, _ in missing:
                say(api, f'{rel} is missing; install --install-cbm creates it')
        elif dry_run:
            if adding:
                say(api, f'would add "{server}" to {MCP}: ' + json.dumps(ENTRY))
            for rel, _, _ in missing:
                say(api, f'would create {rel}')
        else:
            changes = ([(MCP, before, after)] if adding else []) + missing
            if changes:
                with no_group_write():    # CBM refuses a world-writable runtime directory
                    changed = api.apply(root, changes, layout)
            if adding:
                say(api, f'added "{server}" to {MCP}')
            for rel, _, _ in missing:
                say(api, f'created {rel}')
        if not (adding and action == 'check'):
            for problem in start_problems(root, entry, dry_run and bool(missing)):
                say(api, problem)
                ready = False
            if action == 'install':
                if ready:
                    ready = web_ui(api, root, name, entry, target, sha256, dry_run, outside)
                else:
                    say(api, 'the web UI setting was not changed; run install --install-cbm again once CBM can start')
        if not on_path(target.parent):
            say(api, f'NOTICE: {target.parent} is not on PATH; an entry or command that names only `{NAME}` will not find it')
        say(api, f'uninstall leaves the executable (shared by all projects), the {MCP} entry and {CACHE_DIR} in place')
        return ready, changed, outside
    except (OSError, ValueError, EOFError, RecursionError, tarfile.TarError) as exc:
        say(api, f'ERROR: {exc}')
        return False, changed, outside
