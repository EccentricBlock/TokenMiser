"""Taskmaster skill and command set-up for the Task-Clerk group; install.py calls run() after its own work.

The skill is copied by skill_setup.py. The command and its runtime belong to taskmaster's own per-user installer:
TokenMiser runs it and never removes what it installed. bd and Dolt are never installed.
"""
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys

_spec = spec_from_file_location('tokenmiser_skill_setup', Path(__file__).with_name('skill_setup.py'))
shared = module_from_spec(_spec)
_spec.loader.exec_module(shared)

SKILL = shared.Skill(label='Taskmaster', name='taskmaster', product='taskmaster', folder='taskmaster',
                     record='.claude/tokenmiser-taskmaster.json', files=('SKILL.md',), trees=('references',),
                     needs=('install.py',), kind='private submodule', lost='the taskmaster skill and command were not installed')
SOURCE, DEST, RECORD = SKILL.source, SKILL.dest, SKILL.record
USER_SKILL = '.claude/skills/taskmaster'    # relative to HOME: a copy the user registered there
MIN_PYTHON = (3, 12)
NOT_EXHAUSTIVE = ("these are only the checks TokenMiser makes; taskmaster's installer may still refuse for other reasons (an old "
                  'uv, a ~/.local/bin/taskmaster it does not manage, a leftover install directory)')
CLONE_TIMEOUT = shared.CLONE_TIMEOUT


def run(api, base, root, action, dry_run, selected, layout):
    """Set up (action install), check or remove (uninstall, or Task-Clerk not selected).

    Return (status, installer_exit); status is 'ok', 'drift' (check only) or 'incomplete', installer_exit is None
    unless taskmaster's installer ran. Its own failures are reported, not raised: TokenMiser's installation has
    already been written when this runs.
    """
    try:
        raw, owned = SKILL.load_record(api, root)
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
    SKILL.say(api, text)


def data_home():
    return os.environ.get('XDG_DATA_HOME') or '~/.local/share'


def clone(api, base, dry_run):
    return SKILL.clone(api, base, dry_run, CLONE_TIMEOUT)


def remove(api, root, raw, owned, layout, dry_run):
    """Remove the skill copy. The per-user command stays."""
    SKILL.remove(api, root, raw, owned, layout, dry_run)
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
        SKILL.pin_notice(api, base)
        copied = SKILL.copy(api, base, root, raw, owned, layout, dry_run)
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
    status = SKILL.compare(api, base, root, raw, owned, selected)
    if selected:
        SKILL.report_source(api, base)
        warn_project(api, base, root)
        # A skill or command the user provides counts as much as ours.
        if not any((folder / 'SKILL.md').is_file() for folder in (root / DEST, Path.home() / USER_SKILL)):
            status = 'drift'
        command = shutil.which('taskmaster')
        say(api, f'command: {command or "not found on PATH"}')
        if command is None:
            status = 'drift'
    return status
