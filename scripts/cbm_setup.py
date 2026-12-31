"""Opt-in CBM installation for `install.py --install-cbm`: one pinned upstream release and one `.mcp.json` entry.

It fetches one pinned archive over HTTPS, checks its
size and SHA-256 before opening it, takes only the executable from it, and runs neither the executable nor the
upstream install.sh. Neither result is recorded as TokenMiser's, so uninstall leaves both.
"""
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
# .mcp.json is committed and shared, so no account's paths go in it: Claude Code expands ${HOME}. No CBM
# directories are set: CBM then uses its own per-user cache and runtime locations, which every project shares.
ENTRY = {'type': 'stdio', 'command': '${HOME}/.local/bin/' + NAME, 'args': []}
SOCKET_TIMEOUT = 30    # for each blocking socket operation
DEADLINE = 900    # compared between reads only, so not a hard limit on the total time


def say(api, text):
    print('CBM: ' + api.display(text))


def architecture():
    machine = platform.machine()
    if sys.platform != 'linux' or machine.lower() not in MACHINES:
        raise ValueError(f'--install-cbm supports Linux on x86_64 or arm64 only, not {sys.platform} on {machine or "unknown"}; '
                         'install CBM yourself and leave the option out')
    return MACHINES[machine.lower()]


def destination():
    home = Path.home()
    if not home.is_absolute():
        raise ValueError('HOME must be an absolute path')
    return home / '.local/bin' / NAME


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


def publish(source, target, sha256):
    """Put a mode 0755 copy of source at target in one step, never replacing anything."""
    fd, temp = tempfile.mkstemp(prefix='.tokenmiser-cbm-', dir=target.parent)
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


def install_binary(arch, target):
    scripts = str(Path(__file__).resolve().parent)
    if scripts not in sys.path:
        sys.path.append(scripts)
    from cbm import extract_binary  # the archive member rules of the CBM control plane

    archive_sha, size, binary_sha = PINS[arch]
    target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    info = target.parent.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o002:
        raise ValueError(f'{target.parent} is not owned by this user or is world-writable; nothing installed')
    with tempfile.TemporaryDirectory(prefix='tokenmiser-cbm-') as temp:
        work = Path(temp).resolve()
        download(URL.format(arch=arch), work / 'archive.tar.gz', size, archive_sha)
        extract_binary(work / 'archive.tar.gz', work / NAME)
        if file_sha256(work / NAME) != binary_sha:
            raise ValueError('the extracted executable differs from the pinned one; nothing installed')
        publish(work / NAME, target, binary_sha)


def shown(entry):
    """A conflicting entry as printed: environment and header values may be secrets, so only their names are shown."""
    if not isinstance(entry, dict):
        return '(not an object; value not shown)'
    copy = dict(entry)
    for key in ('env', 'headers'):
        if key in copy:
            copy[key] = ({name: '<redacted>' for name in copy[key]} if isinstance(copy[key], dict) else '<redacted>')
    return json.dumps(copy, sort_keys=True)


def missing_runtime(root, entry):
    """A warning when the entry names a CBM runtime directory that does not exist, with which CBM does not start.

    A relative value resolves against the project directory. Nothing is created: the path comes from an entry that
    is not TokenMiser's and may point anywhere.
    """
    env = entry.get('env') if isinstance(entry, dict) else None
    value = env.get('CBM_RUNTIME_DIR') if isinstance(env, dict) else None
    if not isinstance(value, str) or not value:
        return None
    expanded = value.replace('${HOME}', str(Path.home()))
    if '${' in expanded:    # another variable, which only the client can expand
        return None
    path = root / expanded
    if os.path.isdir(path):
        return None
    return (f'WARNING: the CBM_RUNTIME_DIR directory of this entry does not exist, and CBM {VERSION} does not start without it. '
            f'Create it with mode 0700: mkdir -p -m 700 {shlex.quote(str(path))}')


def plan_entry(api, root, server):
    """Return (old bytes, new bytes, lines to print); old == new means that .mcp.json stays as it is."""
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
            return raw, raw, [f'{MCP} already holds the "{server}" entry']
        notes = [f'{MCP} already defines "{server}" differently; it was left unchanged.',
                 '  existing:  ' + shown(found),
                 '  --install-cbm would add:  ' + json.dumps(ENTRY, sort_keys=True)]
        warning = missing_runtime(root, found)
        if warning:
            notes.append(warning)
        return raw, raw, notes
    others = [name for name, entry in servers.items()
              if isinstance(entry, dict) and isinstance(entry.get('command'), str) and Path(entry['command']).name == NAME]
    if others:
        return raw, raw, [f'{MCP} already runs CBM as {", ".join(others)}; no second entry "{server}" was added']
    document['mcpServers'] = {**servers, server: ENTRY}
    # Keep the file's indentation, line endings and final newline; other layout is normalised.
    indent = re.search(rb'\n([ \t]+)', raw or b'')
    text = json.dumps(document, indent=indent[1].decode() if indent else 2, ensure_ascii=False, allow_nan=False)
    if raw is None or raw.endswith(b'\n'):
        text += '\n'
    if raw is not None and b'\r\n' in raw:
        text = text.replace('\n', '\r\n')
    return raw, text.encode('utf-8'), []


def run(api, root, action, dry_run, server, layout):
    """action is 'install' or 'check'. True when nothing is left to do, or, on a dry run, nothing stands in the way."""
    try:
        arch = architecture()
        target = destination()
        sha256 = PINS[arch][2]
        before, after, notes = plan_entry(api, root, server)    # first, so that a bad file stops before the download
        state = binary_state(target, sha256)
        ready = True
        if state == 'different':
            say(api, f'{target} exists and is not the pinned {VERSION} executable; it was not overwritten and {MCP} was not '
                     'changed. Move it away and run install --install-cbm again, or keep it and leave the option out.')
            return False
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
            say(api, f'installed {VERSION} as {target}')
        for note in notes:
            say(api, note)
        if before != after:
            if action == 'check':
                say(api, f'{MCP} has no "{server}" entry')
                ready = False
            elif dry_run:
                say(api, f'would add "{server}" to {MCP}: ' + json.dumps(ENTRY))
            else:
                api.apply(root, [(MCP, before, after)], layout)
                say(api, f'added "{server}" to {MCP}')
        if str(target.parent) not in os.get_exec_path():
            say(api, f'NOTICE: {target.parent} is not on PATH; an entry or command that names only `{NAME}` will not find it')
        say(api, 'uninstall leaves the executable (shared by all projects) and the .mcp.json entry in place')
        return ready
    except (OSError, ValueError, EOFError, RecursionError, tarfile.TarError) as exc:
        say(api, f'ERROR: {exc}')
        return False
