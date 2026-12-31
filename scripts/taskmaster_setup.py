"""Taskmaster skill and command set-up for the Task-Clerk group; install.py calls run() after its own work.

The skill copy in the target is TokenMiser's, recorded in its own file and never in the release manifest (release
archives and renderer snapshots do not hold the private submodule). The command and its runtime belong to
taskmaster's own per-user installer: TokenMiser runs it and never removes what it installed. bd and Dolt are never
installed.
"""
import contextlib
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys

SOURCE = 'skills/taskmaster'
SKILLS = '.claude/skills'
USER_SKILL = '.claude/skills/taskmaster'    # relative to HOME: a copy the user registered there
DEST = SKILLS + '/taskmaster'
RECORD = '.claude/tokenmiser-taskmaster.json'
# The only names a record may list, so that a forged one cannot reach outside DEST.
NAME = re.compile(r'SKILL\.md|references(?:/[A-Za-z0-9_][A-Za-z0-9._-]*)+')
MIN_PYTHON = (3, 12)
NOT_EXHAUSTIVE = ("these are only the checks TokenMiser makes; taskmaster's installer may still refuse for other reasons (an old "
                  'uv, a ~/.local/bin/taskmaster it does not manage, a leftover install directory)')
CLONE_TIMEOUT = 300
# Variables that would point git at another repository than the TokenMiser checkout.
GIT_REDIRECTS = ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR', 'GIT_OBJECT_DIRECTORY', 'GIT_NAMESPACE')


def run(api, base, root, action, dry_run, selected, layout):
    """Set up (action install), check or remove (uninstall, or Task-Clerk not selected).

    Return (status, installer_exit); status is 'ok', 'drift' (check only) or 'incomplete', installer_exit is None
    unless taskmaster's installer ran. Its own failures are reported, not raised: TokenMiser's installation has
    already been written when this runs.
    """
    try:
        raw, owned = load_record(api, root)
        if action == 'check':
            return check(api, base, root, raw, owned, selected), None
        if action == 'uninstall' or not selected:
            if raw is not None:
                remove(api, root, raw, owned, layout, dry_run)
            return 'ok', None
        return install(api, base, root, raw, owned, layout, dry_run)
    except (OSError, ValueError, UnicodeError, RecursionError) as exc:
        say(api, f'ERROR: {exc}')
        return 'incomplete', None


def say(api, text):
    print('Taskmaster: ' + api.display(text))


def data_home():
    return os.environ.get('XDG_DATA_HOME') or '~/.local/share'


def clone_command(base):
    return f'git -C {shlex.quote(str(base))} submodule update --init {SOURCE}'


def module_data(base):
    """Where git keeps the submodule's repository; read from .git, so that no further git process is started."""
    store = base / '.git'
    if store.is_file():
        line = store.read_text(encoding='utf-8').strip()
        if line.startswith('gitdir:'):
            store = base / line[len('gitdir:'):].strip()
    return Path(os.path.normpath(store / 'modules' / SOURCE))


def move_aside_hint(base):
    """The only advice for an incomplete source. TokenMiser never forces a checkout: that can drop work git cannot show."""
    if not (base / '.git').exists():
        return 'Replace it with a complete copy, or run install from a git clone of TokenMiser.'
    source = shlex.quote(str(base / SOURCE))
    return (f'Move it aside (`mv {source} {source}.aside`) and run install again. Your files stay in the moved copy; '
            'changes staged in the submodule are reset.')


def git_env():
    env = {k: v for k, v in os.environ.items() if k not in GIT_REDIRECTS}
    env['GIT_TERMINAL_PROMPT'] = '0'
    return env


def git_output(folder, *args):
    """The output of a local, read-only git command, or None if it did not succeed."""
    git = shutil.which('git')
    if git is None:
        return None
    try:
        done = subprocess.run([git, '--no-optional-locks', '-C', str(folder), *args], env=git_env(), stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, errors='replace', timeout=60, check=False)
    except subprocess.TimeoutExpired:
        return None
    return done.stdout if done.returncode == 0 else None


def load_record(api, root):
    raw = api.read(root, RECORD)
    if raw is None:
        return None, {}
    obj = json.loads(raw, object_pairs_hook=api.unique, parse_constant=api.reject_constant)
    if (not isinstance(obj, dict) or set(obj) != {'product', 'schema', 'files'} or obj['product'] != 'TokenMiser'
            or obj['schema'] != 1 or not isinstance(obj['files'], dict)
            or not all(NAME.fullmatch(n) and isinstance(d, str) and re.fullmatch(r'[a-f0-9]{64}', d)
                       for n, d in obj['files'].items())):
        raise ValueError(f'Invalid ownership record {RECORD}; nothing in {DEST} was touched')
    return raw, obj['files']


def source_state(source):
    """ready | empty (missing or no entries) | incomplete."""
    if source.is_symlink() or (source.exists() and not source.is_dir()):
        return 'incomplete'
    if not source.exists() or not any(source.iterdir()):
        return 'empty'
    references = source / 'references'
    ready = (source / 'SKILL.md').is_file() and (source / 'install.py').is_file() and references.is_dir() and any(references.iterdir())
    return 'ready' if ready else 'incomplete'


def pin_notice(api, base):
    """Say when what gets copied and run is not the pinned commit's content. Never a failure."""
    source = base / SOURCE
    problem = 'cannot be compared with the commit TokenMiser pins'
    if (base / '.git').exists() and (source / '.git').exists():
        pinned = (git_output(base, 'ls-files', '--stage', '--', SOURCE) or '').split()
        head = git_output(source, 'rev-parse', 'HEAD')
        changes = git_output(source, 'status', '--porcelain')
        if len(pinned) > 1 and head is not None and changes is not None:
            found = ['is not at the commit TokenMiser pins'] if head.strip() != pinned[1] else []
            found += ['has local changes'] if changes else []
            problem = ' and '.join(found)
    if problem:
        say(api, f'NOTICE: {source} {problem}; its working-tree files are what gets copied and run')


def payload(api, base):
    """The skill as taskmaster's installer defines it: SKILL.md and the whole references directory."""
    source = base / SOURCE

    def fail(exc):
        raise exc
    names = ['SKILL.md']
    for folder, dirs, files in os.walk(source / 'references', onerror=fail):
        # Desktop and editor litter (.DS_Store, a.md~, #a.md#) is not part of the skill.
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        files = [f for f in files if not f.startswith(('.', '#')) and not f.endswith('~')]
        if any((Path(folder) / d).is_symlink() for d in dirs):
            raise ValueError('Symbolic link in the taskmaster skill source')
        names += [(Path(folder).relative_to(source) / f).as_posix() for f in files]
    result = {}
    for name in sorted(names):
        if not NAME.fullmatch(name):
            raise ValueError(f'Unexpected file name in the taskmaster skill source: {name}')
        result[name] = api.read(base, f'{SOURCE}/{name}')
    return result


class Terminated(KeyboardInterrupt):
    """A terminating signal arrived while git ran."""


@contextlib.contextmanager
def trapped_signals():
    """Turn SIGTERM, SIGHUP and SIGQUIT into an exception so that clean-up runs, then deliver the signal as before.

    git runs in its own process group, so it would not receive them itself.
    """
    received, previous = [], {}

    def handler(signum, frame):
        if not received:    # a second signal must not cut the clean-up short
            received.append(signum)
            raise Terminated
    try:
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT):
            if signal.getsignal(sig) != signal.SIG_IGN:    # stays ignored, as under nohup
                previous[sig] = signal.signal(sig, handler)
        yield
    finally:
        for sig, old in previous.items():
            signal.signal(sig, signal.SIG_DFL if old is None else old)
        if received:
            signal.raise_signal(received[0])


def run_group(argv, env, timeout):
    """Run in a new process group, so that a timeout, interrupt or signal also stops ssh and the other helpers git started.

    The child has no controlling terminal, so ssh cannot prompt: it fails instead of waiting.
    """
    with trapped_signals(), subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, start_new_session=True) as child:
        try:
            return child.wait(timeout=timeout)
        finally:
            if child.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGTERM)    # lets git remove its lock files
                try:
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        child.wait(timeout=5)
                finally:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)


def clone(api, base, dry_run):
    """Make the submodule source present, at the pinned commit; only a missing or empty one is touched."""
    source = base / SOURCE
    state = source_state(source)
    if state == 'ready':
        return True
    if state != 'empty':
        say(api, f'{source} is not a complete taskmaster checkout; it was left as it is. {move_aside_hint(base)}')
        return False
    if not (base / '.git').exists():    # without this, git would act on whatever repository encloses an archive
        say(api, f'{source} is missing or empty and {base} is not a git checkout (release archives do not hold this private '
                 'submodule). Run install from a git clone of TokenMiser, or pass --no-taskmaster.')
        return False
    command = clone_command(base)
    git = shutil.which('git')
    if git is None:
        say(api, f'{source} is missing or empty and git was not found; run `{command}` and then install again.')
        return False
    if dry_run:
        say(api, f'clone needed: would run `{command}` (network; SSH access to the private repository)')
        return False
    say(api, f'clone needed: running `{command}` (network; the pinned commit)')
    sys.stdout.flush()
    try:
        code = run_group([git, '-C', str(base), 'submodule', 'update', '--init', '--', SOURCE], git_env(), CLONE_TIMEOUT)
    except subprocess.TimeoutExpired:
        code = f'timeout after {CLONE_TIMEOUT} seconds'
    if code == 0 and source_state(source) == 'ready':
        return True
    say(api, f'clone failed (git: {code}); the taskmaster skill and command were not installed. Get SSH read access to the '
             f'repository named in {base / ".gitmodules"} (a key passphrase must already be in an SSH agent) and run install '
             f'again, or pass --no-taskmaster. If git reports that the submodule data is broken, also move {module_data(base)} aside '
             '(it holds any local commits made in the submodule).')
    return False


def linked(api, root, raw):
    """A link at DEST with no record is the user's own registration: report it and never follow it for a write."""
    if raw is None and (root / DEST).is_symlink():
        say(api, f'{DEST} is a link that TokenMiser did not make; left as it is and not compared')
        return True
    return False


def at(api, root, name):
    """The bytes of one skill file; None if absent, or if a file and a directory have changed places on its path."""
    path = root / DEST / name
    if path.is_dir() and not path.is_symlink():
        return None
    if any((root / DEST / parent).is_file() for parent in Path(name).parents if parent.name):
        return None
    return api.read(root, f'{DEST}/{name}')


def in_the_way(root, source, retired):
    """Paths that must change between file and directory for these files but hold more than retired files of ours."""
    folder = root / DEST
    parents = {p.as_posix() for n in retired for p in Path(n).parents}
    found = set()
    for name in source:
        found.update(p.as_posix() for p in Path(name).parents
                     if p.name and (folder / p).is_file() and p.as_posix() not in retired)
        if (folder / name).is_dir():
            if name not in parents:
                found.add(name)
            for path in (folder / name).rglob('*'):
                rel = path.relative_to(folder).as_posix()
                if rel not in (parents if path.is_dir() else retired):
                    found.add(rel)
    return sorted(found)


def empty_tree(path):
    """A real directory that holds nothing but empty directories."""
    return path.is_dir() and not path.is_symlink() and all(p.is_dir() and not p.is_symlink() for p in path.rglob('*'))


def record_bytes(files):
    return (json.dumps({'product': 'TokenMiser', 'schema': 1, 'files': files}, indent=2, sort_keys=True) + '\n').encode()


def copy_skill(api, base, root, raw, owned, layout, dry_run):
    """Copy the skill into the target; never overwrite a file TokenMiser did not write. False if refused."""
    if linked(api, root, raw):
        return (root / DEST / 'SKILL.md').is_file()
    source = payload(api, base)
    folder = api.safe(root, DEST + '/SKILL.md').parent   # refuses a linked or non-directory DEST
    current = {n: at(api, root, n) for n in sorted(set(source) | set(owned))}
    if raw is None and folder.is_dir() and any(folder.iterdir()):
        if all(current[n] == source[n] for n in source):
            say(api, f'{DEST} already holds this skill and was not installed by TokenMiser; left as it is (never updated or removed by TokenMiser)')
            return True
        say(api, f'{DEST} exists and is not TokenMiser\'s; not overwritten. Move it away and run install again to have it installed.')
        return False
    changed = [n for n, data in current.items()
               if data is not None and data != source.get(n) and (n not in owned or api.digest(data) != owned[n])]
    if changed:
        say(api, f'{DEST} has files that are edited or not TokenMiser\'s ({", ".join(changed)}); nothing in it was changed. '
                 'Move them away and run install again.')
        return False
    retired = set(owned) - set(source)
    # An interrupted file/directory swap can leave empty directories where this version needs a file.
    hollow = [n for n in source if empty_tree(folder / n)]
    if hollow and not dry_run:
        physical = Path(layout[SKILLS]) / 'taskmaster'
        api.remove_empty_directories(root, [(physical / p.relative_to(folder)).as_posix()
                                            for n in hollow for p in (folder / n, *(folder / n).rglob('*'))])
    blockers = in_the_way(root, [n for n in source if n not in hollow], retired)
    if blockers:
        say(api, f'{DEST}: {", ".join(blockers)} is in the way of this version\'s files and was not installed by TokenMiser; '
                 'nothing was changed. Move it away and run install again.')
        return False
    if any(old.startswith(new + '/') or new.startswith(old + '/') for old in retired for new in source):
        # A file became a directory or the reverse: the retired files have to go before the new ones can be written.
        first = [(f'{DEST}/{n}', current[n], None) for n in sorted(retired) if current[n] is not None]
        owned = {n: d for n, d in owned.items() if n in source}
        first.append((RECORD, raw, record_bytes(owned)))
        report(api, first)
        if not dry_run:
            api.apply(root, first, layout)
            prune(api, root, layout, retired)
        raw, retired = first[-1][2], set()
        current = {n: at(api, root, n) for n in sorted(source)}
    record = record_bytes({n: api.digest(data) for n, data in source.items() if n in owned or current[n] is None})
    changes = [(f'{DEST}/{n}', data, source.get(n)) for n, data in current.items() if data is not None or n in source]
    changes.append((RECORD, raw, record))
    report(api, changes)
    if not dry_run:
        api.apply(root, changes, layout)
        prune(api, root, layout, retired)
    return True


def report(api, changes):
    for path, old, new in changes:
        if old is not None or new is not None:
            say(api, f'{"OK" if old == new else "REMOVE" if new is None else "CREATE" if old is None else "UPDATE"}: {path}')


def prune(api, root, layout, names):
    """Remove the directories that removing these files left empty (physical paths: a supported alias is never followed)."""
    if names:
        folder = Path(layout[SKILLS]) / 'taskmaster'
        api.remove_empty_directories(root, sorted({(folder / parent).as_posix() for n in names for parent in Path(n).parents}))


def remove(api, root, raw, owned, layout, dry_run):
    """Remove the recorded files that are unchanged, and the record. The per-user command stays."""
    current = {n: at(api, root, n) for n in sorted(owned)}
    kept = [n for n, data in current.items() if data is not None and api.digest(data) != owned[n]]
    changes = [(f'{DEST}/{n}', data, None) for n, data in current.items() if data is not None and n not in kept]
    changes.append((RECORD, raw, None))
    report(api, changes)
    if not dry_run:
        api.apply(root, changes, layout)
        prune(api, root, layout, set(owned) - set(kept))
    if kept:
        say(api, f'edited files are kept in {DEST} and are no longer tracked by TokenMiser: {", ".join(kept)}')
    if runtime_installed():
        say(api, 'the per-user taskmaster command and runtime are shared between projects and stay installed; to remove them run '
                 f'`python3 -B {data_home()}/taskmaster/install/install.py --uninstall`')


def interpreter():
    if sys.version_info[:2] >= MIN_PYTHON:
        return sys.executable
    return next(filter(None, (shutil.which(n) for n in ('python3.14', 'python3.13', 'python3.12'))), None)


def untrusted_directories(path):
    """(directory, reason) for every component of path that taskmaster refuses, as its installer and runtime do."""
    for current in [*reversed(path.parents), path]:
        try:
            info = current.lstat()
        except (FileNotFoundError, NotADirectoryError):
            return
        if not stat.S_ISDIR(info.st_mode):
            yield current, 'is a symbolic link or not a directory; taskmaster needs a real directory'
            return
        if info.st_uid not in (0, os.getuid()):
            yield current, f'is owned by another user (uid {info.st_uid})'
        elif info.st_mode & 0o022 and not (info.st_uid == 0 and info.st_mode & stat.S_ISVTX):
            yield current, writable(current, info)


def writable(path, info):
    return (f'is group- or world-writable (mode {stat.S_IMODE(info.st_mode):04o}); '
            f'run `chmod go-w {shlex.quote(str(path))}`')


def tool_problems(name):
    """Why taskmaster would not use `name`.

    uv and dolt: the file that is first on PATH. bd: as taskmaster's runtime picks it, any on PATH whose file and
    directories it trusts.
    """
    refused = []
    for directory in os.get_exec_path():
        found = Path(directory) / name
        if not (os.path.isabs(directory) and found.is_file() and os.access(found, os.X_OK)):
            continue
        target = found.resolve()
        info = target.stat()
        problems = []
        if info.st_uid not in (0, os.getuid()):
            problems.append(f'{target} is owned by another user (uid {info.st_uid})')
        elif info.st_mode & 0o022:
            problems.append(f'{target} {writable(target, info)}')
        if name != 'bd':
            return problems
        for folder in (found.parent.resolve(), target.parent):
            problems += [f'{path} {reason}' for path, reason in untrusted_directories(folder)]
        if not problems:
            return []
        refused = refused or problems
    return refused or [f'`{name}` not found on PATH']


def runtime_installed():
    return Path(data_home(), 'taskmaster/install/install.py').expanduser().is_file()


def prerequisites():
    """The checks TokenMiser makes before running taskmaster's installer, which may refuse for other reasons too."""
    problems = [] if interpreter() else [f'Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer not found']
    for name in ('uv', 'bd', 'dolt'):
        if name != 'uv' or not runtime_installed():    # uv only builds the runtime
            problems += tool_problems(name)
    data = Path(data_home()).expanduser()
    if not data.is_absolute():
        problems.append(f'XDG_DATA_HOME is not an absolute path: {data}')
    else:    # the directories its installer writes to
        for target in (data / 'taskmaster/install', Path.home() / '.local/bin'):
            problems += [f'{path} {reason}' for path, reason in untrusted_directories(target)]
    return list(dict.fromkeys(problems))


def warn_project(api, base, root):
    """Say what taskmaster's commands would refuse in the project directory and its git directory."""
    spec = spec_from_file_location('tokenmiser_plan_tool', base / 'templates/plan_tool.py')
    tool = module_from_spec(spec)
    previous, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(tool)
    finally:
        sys.dont_write_bytecode = previous
    try:
        found = tool.find_git_directories(str(root))
        places = [str(root), *(found[:2] if found else ())]
        problems = [f'{path} {reason}' for place in places for path, reason in untrusted_directories(Path(place))]
        if found:
            problems += tool.taskmaster_problems(found[1], found[2])
    except (OSError, tool.UnsafeInput) as exc:
        problems = [f'the git directory could not be checked: {exc}']
    for problem in dict.fromkeys(problems):
        say(api, f'WARNING: {problem}. `taskmaster` refuses board commands here until this is fixed (see docs/troubleshooting.md)')


def install(api, base, root, raw, owned, layout, dry_run):
    say(api, f'outside the target, this step may clone the pinned submodule into {base / SOURCE} (network) and run '
             f'taskmaster\'s own per-user installer, which writes {data_home()}/taskmaster/install/, ~/.local/bin/taskmaster '
             'and the uv cache and may download packages; --no-taskmaster skips it')
    missing = prerequisites()
    if missing:
        say(api, 'unmet prerequisites of the `taskmaster` command:')
        for problem in missing:
            say(api, f'  - {problem}')
    if missing or dry_run:
        say(api, NOT_EXHAUSTIVE)
    warn_project(api, base, root)
    ready = clone(api, base, dry_run)
    copied = True
    if ready:
        pin_notice(api, base)
        copied = copy_skill(api, base, root, raw, owned, layout, dry_run)
    elif not dry_run:
        return 'incomplete', None
    else:
        say(api, f'the skill copy into {DEST} and the command install would follow the clone')
    if missing:
        command = shutil.which('taskmaster')
        state = f'on PATH at {command}' if command else 'not on PATH, and the skill needs it'
        say(api, f"taskmaster's installer was not run: fix what is listed above and run install again. `taskmaster` is {state}. "
                 'TokenMiser does not install these and does not change permissions.')
        return 'incomplete', None
    argv = [interpreter(), '-I', '-B', str(base / SOURCE / 'install.py'), '--global']
    if dry_run:
        say(api, f'would run `{shlex.join(argv)}`')
        return 'ok' if copied else 'incomplete', None
    say(api, f'running `{shlex.join(argv)}`')
    sys.stdout.flush()
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL) as child:
        try:
            code = child.wait()
        except KeyboardInterrupt:
            child.wait()    # it got the same signal: let it roll back rather than killing it
            raise
    if copied and not code:
        say(api, f'skip any "Register it with ..." step its installer printed: the skill is already in {DEST}, and a user-level '
                 'copy (`--harness claude`) would shadow it')
    if code:
        say(api, f'its installer exited {code} (see its messages above; 1 also means installed but not ready to use). Fix the '
                 'cause and run install again.')
    return 'ok' if copied and not code else 'incomplete', code


def check(api, base, root, raw, owned, selected):
    """Static report. Drift: an owned copy that install would change, or no skill or command for a selected Task-Clerk."""
    status = 'ok'
    state = source_state(base / SOURCE)
    if raw is None:
        if selected and not linked(api, root, raw):
            present = api.read(root, DEST + '/SKILL.md') is not None
            say(api, f'{DEST} ' + ('is present and not owned by TokenMiser' if present else 'is not installed; run install'))
    else:
        differs = [n for n, expected in owned.items()
                   if (data := at(api, root, n)) is None or api.digest(data) != expected]
        source = payload(api, base) if state == 'ready' else {}
        # A file that only left the source counts too: install would remove it.
        stale = bool(source) and (bool(set(owned) - set(source)) or any(at(api, root, n) != data for n, data in source.items()))
        if differs or stale or not selected:
            status = 'drift'
            say(api, f'{DEST} differs from what install would leave' + (f' ({", ".join(differs)})' if differs else ''))
        else:
            say(api, f'{DEST} matches its record')
    if selected:
        if state == 'ready':
            pin_notice(api, base)
        elif state == 'empty':
            say(api, f'{base / SOURCE} is missing or empty; clone needed: `{clone_command(base)}`')
        else:
            say(api, f'{base / SOURCE} is not a complete taskmaster checkout. {move_aside_hint(base)}')
        warn_project(api, base, root)
        # A skill or command the user provides counts as much as ours.
        if not any((folder / 'SKILL.md').is_file() for folder in (root / DEST, Path.home() / USER_SKILL)):
            status = 'drift'
        command = shutil.which('taskmaster')
        say(api, f'command: {command or "not found on PATH"}')
        if command is None:
            status = 'drift'
    return status
