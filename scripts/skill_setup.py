"""Set-up shared by the skills TokenMiser takes from a submodule: clone, copy, ownership record, removal and check.

taskmaster_setup.py and git_workflow_setup.py each describe their skill with a Skill. A copy in a target is recorded
in the skill's own file and never in the release manifest (release archives do not hold the submodules).
"""
import contextlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys

SKILLS = '.claude/skills'
CLONE_TIMEOUT = 300
# Variables that would point git at another repository than the TokenMiser checkout.
GIT_REDIRECTS = ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR', 'GIT_OBJECT_DIRECTORY', 'GIT_NAMESPACE')
# What Python appends to a module's name for its bytecode: the interpreter tag, an optimisation level and .pyc.
BYTECODE_SUFFIX = r'\.(?:cpython-|pypy(?:3-|-)?)[0-9]+(?:\.opt-[0-9]+)?\.pyc'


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


class Terminated(KeyboardInterrupt):
    """A terminating signal arrived under trapped_signals()."""


@contextlib.contextmanager
def trapped_signals():
    """Turn SIGTERM, SIGHUP and SIGQUIT into an exception so that clean-up runs, then deliver the signal as before.

    Used around git, which runs in its own process group and would not receive them itself, and around downloads.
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


def empty_tree(path):
    """A real directory that holds nothing but empty directories."""
    return path.is_dir() and not path.is_symlink() and all(p.is_dir() and not p.is_symlink() for p in path.rglob('*'))


def record_bytes(files):
    return (json.dumps({'product': 'TokenMiser', 'schema': 1, 'files': files}, indent=2, sort_keys=True) + '\n').encode()


def report(skill, api, changes):
    for path, old, new in changes:
        if old is not None or new is not None:
            skill.say(api, f'{"OK" if old == new else "REMOVE" if new is None else "CREATE" if old is None else "UPDATE"}: {path}')


class Skill:
    def __init__(self, *, label, name, product, folder, record, files, trees, needs=(), kind='submodule', lost):
        """name is the folder under skills/ and in --no-<name>; folder is the directory name under .claude/skills.

        files and trees (whole directories) are what gets copied; needs are further files a usable checkout holds.
        """
        self.label, self.name, self.product, self.folder, self.record = label, name, product, folder, record
        self.files, self.trees, self.needs, self.kind, self.lost = files, trees, needs, kind, lost
        self.source = 'skills/' + name
        self.dest = f'{SKILLS}/{folder}'
        # The only names a record may list, so that a forged one cannot reach outside dest.
        self.names = re.compile('|'.join(map(re.escape, files)) + '|(?:' + '|'.join(map(re.escape, trees))
                                + r')(?:/[A-Za-z0-9_][A-Za-z0-9._-]*)+')

    def say(self, api, text):
        print(f'{self.label}: ' + api.display(text))

    def clone_command(self, base):
        return f'git -C {shlex.quote(str(base))} submodule update --init {self.source}'

    def module_data(self, base):
        """Where git keeps the submodule's repository; read from .git, so that no further git process is started."""
        store = base / '.git'
        if store.is_file():
            line = store.read_text(encoding='utf-8').strip()
            if line.startswith('gitdir:'):
                store = base / line[len('gitdir:'):].strip()
        return Path(os.path.normpath(store / 'modules' / self.source))

    def move_aside_hint(self, base):
        """The only advice for an incomplete source. TokenMiser never forces a checkout: that can drop work git cannot show."""
        if not (base / '.git').exists():
            return 'Replace it with a complete copy, or run install from a git clone of TokenMiser.'
        source = shlex.quote(str(base / self.source))
        return (f'Move it aside (`mv {source} {source}.aside`) and run install again. Your files stay in the moved copy; '
                'changes staged in the submodule are reset.')

    def load_record(self, api, root):
        raw = api.read(root, self.record)
        if raw is None:
            return None, {}
        obj = json.loads(raw, object_pairs_hook=api.unique, parse_constant=api.reject_constant)
        if (not isinstance(obj, dict) or set(obj) != {'product', 'schema', 'files'} or obj['product'] != 'TokenMiser'
                or obj['schema'] != 1 or not isinstance(obj['files'], dict)
                or not all(self.names.fullmatch(n) and isinstance(d, str) and re.fullmatch(r'[a-f0-9]{64}', d)
                           for n, d in obj['files'].items())):
            raise ValueError(f'Invalid ownership record {self.record}; nothing in {self.dest} was touched')
        return raw, obj['files']

    def source_state(self, source):
        """ready | empty (missing or no entries) | incomplete."""
        if source.is_symlink() or (source.exists() and not source.is_dir()):
            return 'incomplete'
        if not source.exists() or not any(source.iterdir()):
            return 'empty'
        ready = (all((source / f).is_file() for f in (*self.files, *self.needs))
                 and all((source / t).is_dir() and any((source / t).iterdir()) for t in self.trees))
        return 'ready' if ready else 'incomplete'

    def pin_notice(self, api, base):
        """Say when what gets copied is not the pinned commit's content. Never a failure."""
        source = base / self.source
        problem = 'cannot be compared with the commit TokenMiser pins'
        if (base / '.git').exists() and (source / '.git').exists():
            pinned = (git_output(base, 'ls-files', '--stage', '--', self.source) or '').split()
            head = git_output(source, 'rev-parse', 'HEAD')
            changes = git_output(source, 'status', '--porcelain')
            if len(pinned) > 1 and head is not None and changes is not None:
                found = ['is not at the commit TokenMiser pins'] if head.strip() != pinned[1] else []
                found += ['has local changes'] if changes else []
                problem = ' and '.join(found)
        if problem:
            self.say(api, f'NOTICE: {source} {problem}; its working-tree files are what gets copied' + (' and run' if self.needs else ''))

    def payload(self, api, base):
        """The files to copy: the named files and the whole of each tree."""
        source = base / self.source

        def fail(exc):
            raise exc
        names = list(self.files)
        for tree in self.trees:
            for folder, dirs, files in os.walk(source / tree, onerror=fail):
                # Desktop and editor litter (.DS_Store, a.md~, #a.md#) and bytecode are not part of the skill.
                dirs[:] = [d for d in dirs if not d.startswith('.') and d != '__pycache__']
                files = [f for f in files if not f.startswith(('.', '#')) and not f.endswith('~')]
                if any((Path(folder) / d).is_symlink() for d in dirs):
                    raise ValueError(f'Symbolic link in the {self.product} skill source')
                names += [(Path(folder).relative_to(source) / f).as_posix() for f in files]
        result = {}
        for name in sorted(names):
            if not self.names.fullmatch(name):
                raise ValueError(f'Unexpected file name in the {self.product} skill source: {name}')
            result[name] = api.read(base, f'{self.source}/{name}')
        return result

    def obtainable(self, base):
        """True when the source is there, or clone() has what it needs to try to fetch it."""
        state = self.source_state(base / self.source)
        return state == 'ready' or (state == 'empty' and (base / '.git').exists() and shutil.which('git') is not None)

    def clone(self, api, base, dry_run, timeout=CLONE_TIMEOUT):
        """Make the submodule source present, at the pinned commit; only a missing or empty one is touched."""
        source = base / self.source
        state = self.source_state(source)
        if state == 'ready':
            return True
        if state != 'empty':
            self.say(api, f'{source} is not a complete {self.name} checkout; it was left as it is. {self.move_aside_hint(base)}')
            return False
        if not (base / '.git').exists():    # without this, git would act on whatever repository encloses an archive
            self.say(api, f'{source} is missing or empty and {base} is not a git checkout (release archives do not hold this '
                          f'{self.kind}). Run install from a git clone of TokenMiser, or pass --no-{self.name}.')
            return False
        command = self.clone_command(base)
        git = shutil.which('git')
        if git is None:
            self.say(api, f'{source} is missing or empty and git was not found; run `{command}` and then install again.')
            return False
        if dry_run:
            self.say(api, f'clone needed: would run `{command}` (network; SSH access to the {self.kind.replace("submodule", "repository")})')
            return False
        self.say(api, f'clone needed: running `{command}` (network; the pinned commit)')
        sys.stdout.flush()
        try:
            code = run_group([git, '-C', str(base), 'submodule', 'update', '--init', '--', self.source], git_env(), timeout)
        except subprocess.TimeoutExpired:
            code = f'timeout after {timeout} seconds'
        if code == 0 and self.source_state(source) == 'ready':
            return True
        self.say(api, f'clone failed (git: {code}); {self.lost}. Get SSH read access to the '
                      f'repository named in {base / ".gitmodules"} (a key passphrase must already be in an SSH agent) and run install '
                      f'again, or pass --no-{self.name}. If git reports that the submodule data is broken, also move '
                      f'{self.module_data(base)} aside (it holds any local commits made in the submodule).')
        return False

    def linked(self, api, root, raw):
        """A link at dest with no record is the user's own registration: report it and never follow it for a write."""
        if raw is None and (root / self.dest).is_symlink():
            self.say(api, f'{self.dest} is a link that TokenMiser did not make; left as it is and not compared')
            return True
        return False

    def at(self, api, root, name):
        """The bytes of one skill file; None if absent, or if a file and a directory have changed places on its path."""
        path = root / self.dest / name
        if path.is_dir() and not path.is_symlink():
            return None
        if any((root / self.dest / parent).is_file() for parent in Path(name).parents if parent.name):
            return None
        return api.read(root, f'{self.dest}/{name}')

    def bytecode(self, api, root, names):
        """{name: bytes} of the compiled files Python left beside these scripts when they were run from the copy."""
        found = {}
        for name in names:
            path = Path(name)
            cache = root / self.dest / path.parent / '__pycache__'
            if path.suffix != '.py' or cache.is_symlink() or not cache.is_dir():
                continue
            tagged = re.compile(re.escape(path.stem) + BYTECODE_SUFFIX)
            for compiled in cache.glob(path.stem + '.*.pyc'):
                if tagged.fullmatch(compiled.name) and compiled.is_file() and not compiled.is_symlink():
                    rel = (path.parent / '__pycache__' / compiled.name).as_posix()
                    found[rel] = api.read(root, f'{self.dest}/{rel}')
        return dict(sorted(found.items()))

    def in_the_way(self, root, source, retired):
        """Paths that must change between file and directory for these files but hold more than retired files of ours."""
        folder = root / self.dest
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

    def copy(self, api, base, root, raw, owned, layout, dry_run):
        """Copy the skill into the target; never overwrite a file TokenMiser did not write. False if refused."""
        if self.linked(api, root, raw):
            return (root / self.dest / 'SKILL.md').is_file()
        source = self.payload(api, base)
        folder = api.safe(root, self.dest + '/SKILL.md').parent   # refuses a linked or non-directory dest
        current = {n: self.at(api, root, n) for n in sorted(set(source) | set(owned))}
        if raw is None and folder.is_dir() and any(folder.iterdir()):
            if all(current[n] == source[n] for n in source):
                self.say(api, f'{self.dest} already holds this skill and was not installed by TokenMiser; left as it is (never updated or removed by TokenMiser)')
                return True
            self.say(api, f'{self.dest} exists and is not TokenMiser\'s; not overwritten. Move it away and run install again to have it installed.')
            return False
        changed = [n for n, data in current.items()
                   if data is not None and data != source.get(n) and (n not in owned or api.digest(data) != owned[n])]
        if changed:
            self.say(api, f'{self.dest} has files that are edited or not TokenMiser\'s ({", ".join(changed)}); nothing in it was changed. '
                          'Move them away and run install again.')
            return False
        retired = set(owned) - set(source)
        compiled = self.bytecode(api, root, retired)    # goes with the retired scripts
        current.update(compiled)
        retired |= set(compiled)
        # An interrupted file/directory swap can leave empty directories where this version needs a file.
        hollow = [n for n in source if empty_tree(folder / n)]
        if hollow and not dry_run:
            physical = Path(layout[SKILLS]) / self.folder
            api.remove_empty_directories(root, [(physical / p.relative_to(folder)).as_posix()
                                                for n in hollow for p in (folder / n, *(folder / n).rglob('*'))])
        blockers = self.in_the_way(root, [n for n in source if n not in hollow], retired)
        if blockers:
            self.say(api, f'{self.dest}: {", ".join(blockers)} is in the way of this version\'s files and was not installed by TokenMiser; '
                          'nothing was changed. Move it away and run install again.')
            return False
        if any(old.startswith(new + '/') or new.startswith(old + '/') for old in retired for new in source):
            # A file became a directory or the reverse: the retired files have to go before the new ones can be written.
            first = [(f'{self.dest}/{n}', current[n], None) for n in sorted(retired) if current[n] is not None]
            owned = {n: d for n, d in owned.items() if n in source}
            first.append((self.record, raw, record_bytes(owned)))
            report(self, api, first)
            if not dry_run:
                api.apply(root, first, layout)
                self.prune(api, root, layout, retired)
            raw, retired = first[-1][2], set()
            current = {n: self.at(api, root, n) for n in sorted(source)}
        record = record_bytes({n: api.digest(data) for n, data in source.items() if n in owned or current[n] is None})
        changes = [(f'{self.dest}/{n}', data, source.get(n)) for n, data in current.items() if data is not None or n in source]
        changes.append((self.record, raw, record))
        report(self, api, changes)
        if not dry_run:
            api.apply(root, changes, layout)
            self.prune(api, root, layout, retired)
        return True

    def prune(self, api, root, layout, names):
        """Remove the directories that removing these files left empty (physical paths: a supported alias is never followed)."""
        if names:
            folder = Path(layout[SKILLS]) / self.folder
            api.remove_empty_directories(root, sorted({(folder / parent).as_posix() for n in names for parent in Path(n).parents}))

    def remove(self, api, root, raw, owned, layout, dry_run):
        """Remove the recorded files that are unchanged, their bytecode and the record."""
        current = {n: self.at(api, root, n) for n in sorted(owned)}
        kept = [n for n, data in current.items() if data is not None and api.digest(data) != owned[n]]
        compiled = self.bytecode(api, root, sorted(set(owned) - set(kept)))
        changes = [(f'{self.dest}/{n}', data, None) for n, data in {**current, **compiled}.items() if data is not None and n not in kept]
        changes.append((self.record, raw, None))
        report(self, api, changes)
        if not dry_run:
            api.apply(root, changes, layout)
            self.prune(api, root, layout, (set(owned) - set(kept)) | set(compiled))
        if kept:
            self.say(api, f'edited files are kept in {self.dest} and are no longer tracked by TokenMiser: {", ".join(kept)}')

    def compare(self, api, base, root, raw, owned, selected):
        """Static report on the copy. 'drift' when install would change or remove an owned copy, else 'ok'."""
        if raw is None:
            if selected and not self.linked(api, root, raw):
                present = api.read(root, self.dest + '/SKILL.md') is not None
                self.say(api, f'{self.dest} ' + ('is present and not owned by TokenMiser' if present else 'is not installed; run install'))
            return 'ok'
        differs = [n for n, expected in owned.items()
                   if (data := self.at(api, root, n)) is None or api.digest(data) != expected]
        source = self.payload(api, base) if self.source_state(base / self.source) == 'ready' else {}
        # A file that only left the source counts too: install would remove it.
        stale = bool(source) and (bool(set(owned) - set(source)) or any(self.at(api, root, n) != data for n, data in source.items()))
        if differs or stale or not selected:
            self.say(api, f'{self.dest} differs from what install would leave' + (f' ({", ".join(differs)})' if differs else ''))
            return 'drift'
        self.say(api, f'{self.dest} matches its record')
        return 'ok'

    def report_source(self, api, base):
        """Say what a check finds in the submodule source."""
        state = self.source_state(base / self.source)
        if state == 'ready':
            self.pin_notice(api, base)
        elif state == 'empty':
            self.say(api, f'{base / self.source} is missing or empty; clone needed: `{self.clone_command(base)}`')
        else:
            self.say(api, f'{base / self.source} is not a complete {self.name} checkout. {self.move_aside_hint(base)}')
