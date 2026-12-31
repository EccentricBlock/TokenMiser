#!/usr/bin/env python3
"""Opt-in project-local Claude Code recorder and explicit OTLP management; no inference."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import stat
import sys
import tempfile
import time

import observability as OBS

VERSION = '1.5.2'
SCHEMA = 1
AGENTS = ('investigator', 'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced',
          'reviewer', 'reviewer-advanced', 'documentarian', 'task-clerk', 'coordinator', 'create-plan', 'build-plan')
EVENTS = {'PreToolUse': '^(Agent|Task)$', 'PostToolUse': '^(Agent|Task|SubagentHandback)$',
          'PostToolUseFailure': '^(Agent|Task)$', 'SubagentStart': '|'.join(AGENTS),
          'SubagentStop': '*'}
EVENTS['SubagentStart'] = '*'  # Legacy ownership inventory.
LEGACY_EVENTS = dict(EVENTS)
EVENTS = {event: '*' for event in OBS.HOOK_TYPES}
MAX_EVENT = 16 * 1024 * 1024
DEFAULT_QUOTA = 512 * 1024 * 1024
DEFAULT_FILE = 8 * 1024 * 1024
HEX = re.compile(r'^[a-f0-9]{64}$')
PERMISSION_MODES = ('default', 'acceptEdits', 'bypassPermissions', 'plan', 'dontAsk', 'auto')


def now():
    return datetime.now(timezone.utc).isoformat()


def key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def identifier(value):
    return isinstance(value, str) and 0 < len(value) <= 512


def agent_name(value):
    return value.lower() if isinstance(value, str) and value.lower() in AGENTS else None


def physical(path, create=False, private=False):
    """Reject symlink components; only private final directories may store corpus."""
    path = Path(os.path.abspath(path))
    for component in reversed([path, *path.parents]):
        try:
            s = component.lstat()
        except FileNotFoundError:
            if not create:
                raise
            component.mkdir(mode=0o700, exist_ok=True)
            s = component.lstat()
        if not stat.S_ISDIR(s.st_mode):
            raise ValueError('unsafe directory: ' + str(component))
    if private and (s.st_uid != os.getuid() or s.st_mode & 0o077):
        raise ValueError('corpus directory must be owned by you and mode 0700: ' + str(path))
    return path


def safe_file(path, private=False):
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_uid != os.getuid():
        raise ValueError('unsafe file: ' + str(path))
    if private and s.st_mode & 0o077:
        raise ValueError('non-private corpus file: ' + str(path))
    return s


def read(path, limit=MAX_EVENT, private=False):
    s = safe_file(path, private)
    if s.st_size > limit:
        raise ValueError('file exceeds read limit')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        opened = os.fstat(f.fileno())
        if (opened.st_dev, opened.st_ino) != (s.st_dev, s.st_ino):
            raise ValueError('file changed during read')
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError('file exceeds read limit')
    return data


def decode_json(raw):
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError('duplicate JSON key')
            obj[k] = v
        return obj
    def reject_constant(value):
        raise ValueError('invalid JSON constant')
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)


def load(path, private=False):
    return decode_json(read(path, private=private))


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()


_UNSPECIFIED = object()


def atomic(path, data, mode=0o600, expected=_UNSPECIFIED):
    def current():
        try:
            return read(path)
        except FileNotFoundError:
            return None
    if expected is not _UNSPECIFIED and current() != expected:
        raise ValueError('file changed before publication: ' + str(path))
    if path.exists() or path.is_symlink():
        safe_file(path)
    fd, tmp = tempfile.mkstemp(prefix='.tmp-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            os.fchmod(f.fileno(), mode)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if expected is not _UNSPECIFIED and current() != expected:
            raise ValueError('file changed during publication: ' + str(path))
        os.replace(tmp, path)
        # Persist directory metadata for recovery intents/settings as well as file contents.
        fd_dir = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd_dir)
        finally:
            os.close(fd_dir)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def state_base():
    return Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'tokenmiser' / 'recorder'


def project_state(project):
    return state_base() / key(str(project))


def settings_path(project):
    return project / '.claude/settings.local.json'


def hook_groups(project):
    command = ' '.join(shlex.quote(str(x)) for x in (sys.executable, '-B', Path(__file__).resolve(), '--project', project, 'hook'))
    # No dynamic shell fragments or event data interpolated into command.
    return {event: {'matcher': matcher, 'hooks': [{'type': 'command', 'command': command, 'timeout': 10}]}
            for event, matcher in EVENTS.items()}


def settings(project, create=False, with_raw=False):
    path = settings_path(project)
    if not path.parent.exists() and not create:
        return ({}, None, None) if with_raw else ({}, None)
    physical(path.parent, create=create)
    try:
        raw = read(path)
        obj = decode_json(raw)
        mode = stat.S_IMODE(safe_file(path).st_mode)
    except FileNotFoundError:
        return ({}, None, None) if with_raw else ({}, None)
    if not isinstance(obj, dict) or not isinstance(obj.get('hooks', {}), dict):
        raise ValueError('invalid settings/hooks object')
    for groups in obj.get('hooks', {}).values():
        if not isinstance(groups, list) or any(not isinstance(g, dict) for g in groups):
            raise ValueError('invalid hook groups')
    return (obj, mode, raw) if with_raw else (obj, mode)


def change_hooks(project, old, new):
    obj, mode, raw = settings(project, create=bool(new), with_raw=True)
    hooks = obj.setdefault('hooks', {})
    for event, group in old.items():
        groups = hooks.get(event, [])
        if groups.count(group) != 1:
            raise ValueError('owned hook missing, modified or duplicated: ' + event)
        groups.remove(group)
        if not groups:
            hooks.pop(event, None)
    for event, group in new.items():
        groups = hooks.setdefault(event, [])
        if group in groups:
            raise ValueError('unowned recorder hook already exists: ' + event)
        groups.append(group)
    if not hooks:
        obj.pop('hooks', None)
    atomic(settings_path(project), encoded(obj), mode if mode is not None else 0o600, expected=raw)


@contextmanager
def locked(project, create=False, timeout=None):
    base = project_state(project)
    if not create and not base.exists():
        yield None
        return
    physical(state_base(), create=create, private=True)
    physical(base, create=create, private=True)
    path = base / 'lock'
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        checked = safe_file(path, private=True)
        opened = os.fstat(fd)
        if (checked.st_dev, checked.st_ino) != (opened.st_dev, opened.st_ino):
            raise ValueError('lock changed during open')
        if timeout is None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        else:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError as exc:
                    if time.monotonic() >= deadline:
                        raise ValueError('recorder lock busy') from exc
                    time.sleep(0.025)
        yield base
    finally:
        os.close(fd)


def config(base):
    if base is None:
        return None
    try:
        c = load(base / 'config.json', private=True)
    except FileNotFoundError:
        return None
    if (not isinstance(c, dict) or c.get('schema_version') != SCHEMA or
            c.get('mode') not in OBS.LEVELS or
            not isinstance(c.get('hooks'), dict) or not isinstance(c.get('agents'), list) or
            not all(OBS.ident(a) for a in c['agents']) or not c['agents'] or
            not isinstance(c.get('quota_bytes'), int) or not isinstance(c.get('file_bytes'), int) or
            not isinstance(c.get('retention_days'), int) or not isinstance(c.get('log_dir'), str)):
        raise ValueError('invalid recorder configuration')
    if not (0 < c['file_bytes'] <= MAX_EVENT and c['file_bytes'] <= c['quota_bytes'] and 0 < c['retention_days'] <= 36500):
        raise ValueError('invalid recorder limits')
    if not isinstance(c.get('project'), str) or project_state(Path(c['project'])) != base:
        raise ValueError('configuration project mismatch')
    for groups in (c['hooks'], c.get('pending_hooks', {})):
        if not isinstance(groups, dict) or set(groups) not in (set(), set(EVENTS), set(LEGACY_EVENTS)):
            raise ValueError('invalid hook ownership inventory')
        for event, group in groups.items():
            if not isinstance(group, dict) or group.get('matcher') not in ({EVENTS[event], LEGACY_EVENTS.get(event)} if event in LEGACY_EVENTS else {EVENTS[event]}) or set(group) != {'matcher', 'hooks'}:
                raise ValueError('invalid hook ownership group')
            entries = group['hooks']
            if not isinstance(entries, list) or len(entries) != 1 or not isinstance(entries[0], dict):
                raise ValueError('invalid hook ownership entry')
            entry = entries[0]
            cmd = shlex.split(entry.get('command', ''))
            if (entry.get('type') != 'command' or entry.get('timeout') != 10 or
                    len(cmd) != 6 or cmd[1] != '-B' or Path(cmd[2]).name != 'recorder.py' or
                    cmd[3:] != ['--project', c['project'], 'hook']):
                raise ValueError('invalid owned recorder command')
    if any(type(c.get(k,True)) is not bool for k in ('tool_arguments','tool_results','transcripts')):
        raise ValueError('invalid full capture switches')
    if c.get('root_mode', c['mode']) not in OBS.LEVELS or type(c.get('capture_all', False)) is not bool:
        raise ValueError('invalid capture policy')
    modes = c.get('agent_modes', {})
    if not isinstance(modes, dict) or any(not OBS.ident(k) or v not in OBS.LEVELS for k,v in modes.items()):
        raise ValueError('invalid agent capture overrides')
    if c.get('capture_all') is True:
        # `configure` stores the list in force when it ran; after an upgrade that list lacks the agents added since.
        c['agents'] = list(AGENTS)
    return c


def log_dir(c):
    return physical(c['log_dir'], private=True)


def overlaps(a, b):
    return a == b or a in b.parents or b in a.parents


def configure(project, base, args):
    old = config(base)
    if old and old.get('pending_remove') and args.command != 'disable':
        raise ValueError('interrupted disable: run disable again before enabling')
    c = dict(old or {'schema_version': SCHEMA, 'project': str(project), 'mode': 'off',
                    'agents': list(AGENTS), 'capture_all': True, 'quota_bytes': DEFAULT_QUOTA,
                    'file_bytes': DEFAULT_FILE, 'retention_days': 90, 'hooks': {},
                    'log_dir': str(base / 'logs')})
    if args.command == 'disable':
        c['mode'] = 'off'
        pending = c.get('pending_hooks')
        if pending:
            obj, _ = settings(project)
            matches = [obj.get('hooks', {}).get(e, []).count(g) for e, g in pending.items()]
            if all(n == 1 for n in matches):
                c['hooks'] = pending
            elif any(matches):
                atomic(base / 'config.json', encoded(c))
                raise ValueError('partial pending hook installation; reconcile settings manually')
            c.pop('pending_hooks', None)
        atomic(base / 'config.json', encoded(c))
        if c['hooks']:
            obj, _ = settings(project)
            counts = [obj.get('hooks', {}).get(e, []).count(g) for e, g in c['hooks'].items()]
            if not (c.get('pending_remove') is True and all(n == 0 for n in counts)):
                if not all(n == 1 for n in counts):
                    raise ValueError('owned hook missing, modified or duplicated')
                atomic(base / 'config.json', encoded(dict(c, pending_remove=True)))
                change_hooks(project, c['hooks'], {})
            c['hooks'] = {}
            c.pop('pending_remove', None)
            atomic(base / 'config.json', encoded(c))
        return c
    for arg, field, scale in [('quota_mib', 'quota_bytes', 1024**2), ('file_mib', 'file_bytes', 1024**2), ('retention_days', 'retention_days', 1)]:
        value = getattr(args, arg, None)
        if value is not None:
            if value <= 0 or (field == 'retention_days' and value > 36500):
                raise ValueError('limits must be positive')
            c[field] = value * scale
    if c['file_bytes'] > MAX_EVENT or c['file_bytes'] > c['quota_bytes']:
        raise ValueError('file limit must not exceed 16 MiB or quota')
    if getattr(args, 'agents', None):
        c['capture_all'] = args.agents == ['all']
        c['agents'] = list(AGENTS) if c['capture_all'] else list(dict.fromkeys(args.agents))
    if getattr(args, 'root_mode', None) is not None:
        c['root_mode'] = args.root_mode
    for k in ('tool_arguments','tool_results','transcripts'):
        v=getattr(args,k,None)
        if v is not None: c[k]=v=='on'
    for override in getattr(args, 'agent_mode', None) or []:
        name, sep, level = override.rpartition('=')
        if not sep or not OBS.ident(name) or level not in OBS.LEVELS:
            raise ValueError('agent-mode must be exact-name=off|metadata|basic|full')
        c.setdefault('agent_modes', {})[name] = level
    if not c['agents'] or any(not OBS.ident(a) for a in c['agents']):
        raise ValueError('unknown agent')
    if args.log_dir:
        # Each project receives its own private child even if users share a destination.
        custom = Path(os.path.abspath(args.log_dir))
        if overlaps(custom, state_base()) and custom != base / 'logs':
            raise ValueError('custom destination overlaps recorder state')
        claude = Path(os.path.abspath(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude'))
        if overlaps(custom, claude):
            raise ValueError('custom destination overlaps Claude configuration')
        dest = custom / key(str(project))
        if old and dest != Path(old['log_dir']) and any(log_dir(old).iterdir()):
            raise ValueError('existing corpus: export or move it manually before changing log directory')
        c['log_dir'] = str(dest)
    dest = Path(c['log_dir'])
    if overlaps(dest, project) or dest == Path.home():
        raise ValueError('log directory must be outside project and dedicated to recorder')
    physical(dest, create=True, private=True)
    desired = getattr(args, 'mode', None) or (c['mode'] if c['mode'] != 'off' else 'basic')
    new = hook_groups(project)
    if c['hooks'] != new:
        obj, _ = settings(project)
        present = all(obj.get('hooks', {}).get(e, []).count(g) == 1 for e, g in new.items())
        if c.get('pending_hooks') == new and present:
            if any(g in obj.get('hooks', {}).get(e, []) for e, g in c['hooks'].items() if new.get(e) != g):
                raise ValueError('old and new hooks coexist; reconcile manually')
            c['hooks'] = new
        else:
            if any(g in obj.get('hooks', {}).get(e, []) for e, g in new.items() if c['hooks'].get(e) != g):
                raise ValueError('unowned or partially installed recorder hook')
            atomic(base / 'config.json', encoded(dict(c, mode='off', pending_hooks=new)))
            change_hooks(project, c['hooks'], new)
    else:
        obj, _ = settings(project)
        if not all(obj.get('hooks', {}).get(e, []).count(g) == 1 for e, g in new.items()):
            raise ValueError('owned hook missing, modified or duplicated')
    c.pop('pending_hooks', None)
    c.update(mode=desired, hooks=new)
    atomic(base / 'config.json', encoded(c))
    return c


def files_size(root):
    total = 0
    for directory, dirs, files in os.walk(root, followlinks=False):
        for d in dirs:
            physical(Path(directory) / d, private=True)
        for f in files:
            total += safe_file(Path(directory) / f, private=True).st_size
    return total


def save(c, path, data, immutable=False):
    if len(data) > c['file_bytes']:
        raise ValueError('capture exceeds file limit')
    existing = 0
    if path.exists() or path.is_symlink():
        existing = safe_file(path, private=True).st_size
        if immutable:
            if read(path, private=True) != data:
                raise ValueError('conflicting immutable capture')
            return
    if '_bytes_used' not in c:
        c['_bytes_used'] = files_size(log_dir(c))
    if c['_bytes_used'] - existing + len(data) > c['quota_bytes']:
        raise ValueError('corpus quota reached; prune explicitly')
    atomic(path, data)
    c['_bytes_used'] += len(data) - existing


def records(c):
    root = log_dir(c)
    parent = root / 'invocations'
    if not parent.exists() and not parent.is_symlink():
        return
    physical(parent, private=True)
    for p in sorted(parent.iterdir()):
        if not HEX.fullmatch(p.name):
            continue
        physical(p, private=True)
        try:
            m = load(p / 'metadata.json', private=True)
        except FileNotFoundError:
            continue  # Interrupted directory creation; never report it as a completed record.
        validate_record(p, m)
        yield p, m


def validate_record(p, m):
    if (not isinstance(m, dict) or m.get('invocation_id') != p.name or
            m.get('schema_version') != SCHEMA or not identifier(m.get('session_id')) or
            not identifier(m.get('tool_use_id')) or m.get('agent') not in AGENTS or
            key(m['session_id'], m['tool_use_id']) != p.name or
            m.get('status') not in ('requested', 'completed', 'failed', 'async_launched',
                                    'background_stopped', 'unknown_result', 'historical_result')):
        raise ValueError('invalid record identity or schema')


def record_path(c, session, tool):
    root = log_dir(c)
    parent = physical(root / 'invocations', create=True, private=True)
    return physical(parent / key(session, tool), create=True, private=True)


def text_file(c, p, name, value):
    if isinstance(value, str):
        save(c, p / name, value.encode('utf-8'), immutable=True)


def event_file(c, session, agent, payload):
    parent = physical(log_dir(c) / 'lifecycle' / key(session, agent), create=True, private=True)
    payload = dict(payload, session_id=session, agent_id=agent)
    data = encoded(payload)
    save(c, parent / (key(payload) + '.json'), data, immutable=True)


def lifecycle(c, session, agent):
    p = log_dir(c) / 'lifecycle' / key(session, agent)
    if not p.exists():
        return []
    physical(p, private=True)
    return [load(f, private=True) for f in sorted(p.glob('*.json'))]


def copy_transcript(c, p, path, session, agent):
    if c['mode'] != 'full' or not isinstance(path, str):
        return False
    # Only native project transcripts, not an arbitrary path supplied by a hook.
    root = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude') / 'projects'
    root = physical(root)
    source = Path(os.path.abspath(os.path.expanduser(path)))
    physical(source.parent)
    project_dir = re.sub(r'[^A-Za-z0-9_-]', '-', c['project'])
    if (root not in source.parents or source.parent.parent.parent != root / project_dir or source.parent.name != 'subagents' or
            source.parent.parent.name != session or source.name != 'agent-' + agent + '.jsonl'):
        raise ValueError('transcript outside native subagent directory')
    save(c, p / 'transcript.jsonl', read(source, c['file_bytes']), immutable=True)
    return True


def attach(c, p, m):
    aid = m.get('agent_id')
    if not aid:
        return
    # Reused agent IDs (resumes) cannot unambiguously bind lifecycle events to tool calls.
    peers = [(q, n) for q, n in records(c) if n.get('session_id') == m['session_id'] and n.get('agent_id') == aid]
    if len(peers) != 1 or m.get('resume_requested') or m.get('lifecycle_correlation') == 'ambiguous':
        for q, n in peers:
            n['lifecycle_correlation'] = 'ambiguous'
            save(c, q / 'metadata.json', encoded(n))
        return
    events = lifecycle(c, m['session_id'], aid)
    if not events:
        return
    m['lifecycle_correlation'] = 'unique_observed_agent_id'
    reports = [e for e in events if e['event'] == 'handback' and isinstance(e.get('message'), str)]
    stops = [e for e in events if e['event'] == 'stop']
    if any(e.get('agent') not in (None, m['agent']) for e in events):
        m['lifecycle_correlation'] = 'ambiguous'
        save(c, p / 'metadata.json', encoded(m))
        return
    if len(reports) == 1:
        text_file(c, p, 'handback.md', reports[0]['message'])
        m['handback_source'] = 'PostToolUse:SubagentHandback'
    elif len(reports) > 1:
        m['handback_source'] = 'ambiguous_multiple_reports'
        m['lifecycle_correlation'] = 'ambiguous'
    if len(stops) > 1:
        m['lifecycle_correlation'] = 'ambiguous'
    if len(stops) == 1:
        e = stops[0]
        text_file(c, p, 'final-message.md', e.get('message'))
        m['stop_observed'] = True
        if m['status'] == 'async_launched':
            m['status'] = 'background_stopped'
        try:
            m['transcript_captured'] = copy_transcript(c, p, e.get('path'), m['session_id'], aid)
        except (OSError, ValueError):
            m['transcript_captured'] = False
    save(c, p / 'metadata.json', encoded(m))


def handle(c, project, event, imported=False):
    if not isinstance(event, dict):
        raise ValueError('invalid event')
    session = event.get('session_id')
    if not identifier(session):
        return
    name = event.get('hook_event_name')
    tool = event.get('tool_name')
    inp = event.get('tool_input', {})
    if not isinstance(inp, dict):
        return
    if name in ('SubagentStart', 'SubagentStop') or (name == 'PostToolUse' and tool == 'SubagentHandback'):
        aid = event.get('agent_id')
        if not identifier(aid):
            return
        a = agent_name(event.get('agent_type'))
        if event.get('agent_type') not in (None, '') and a is None:
            return
        # Handback may omit type; only known selected agent IDs are admitted, or a selected start event.
        peers = [(p, m) for p, m in records(c) if m.get('session_id') == session and m.get('agent_id') == aid]
        if a not in c['agents']:
            if a is not None or not (any(m['agent'] in c['agents'] for _, m in peers) or any(e.get('agent') in c['agents'] for e in lifecycle(c, session, aid))):
                return
        if name == 'SubagentStart':
            payload = {'event': 'start', 'agent': a}
        elif name == 'SubagentStop':
            payload = {'event': 'stop', 'agent': a, 'message': event.get('last_assistant_message'), 'path': event.get('agent_transcript_path') if c['mode'] == 'full' else None}
        else:
            if not isinstance(inp.get('message'), str) or not identifier(event.get('tool_use_id')):
                return
            payload = {'event': 'handback', 'agent': a, 'message': inp['message'], 'tool_use_id': event.get('tool_use_id')}
        event_file(c, session, aid, payload)
        for p, m in peers:
            if m['agent'] in c['agents']:
                attach(c, p, m)
        return
    if tool not in ('Agent', 'Task') or name not in ('PreToolUse', 'PostToolUse', 'PostToolUseFailure'):
        return
    tid = event.get('tool_use_id')
    if not identifier(tid):
        return
    agent = agent_name(inp.get('subagent_type'))
    existing = log_dir(c) / 'invocations' / key(session, tid)
    if existing.exists() and (existing / 'metadata.json').exists():
        physical(existing, private=True)
        m = load(existing / 'metadata.json', private=True)
        validate_record(existing, m)
        if imported and m.get('source') != 'historical_parent_transcript':
            return
        if not imported and m.get('source') == 'historical_parent_transcript':
            m['capture_conflict'] = 'historical_live_overlap'
            save(c, existing / 'metadata.json', encoded(m))
            return
        if inp.get('subagent_type') is not None and agent != m['agent']:
            m['capture_conflict'] = 'agent_type_changed'
            m['executed_agent'] = inp.get('subagent_type')
            save(c, existing / 'metadata.json', encoded(m))
            return
        agent = m['agent']
        p = existing
    else:
        if agent not in c['agents'] or not isinstance(inp.get('prompt'), str):
            return
        p = record_path(c, session, tid)
        m = {'schema_version': SCHEMA, 'invocation_id': p.name, 'session_id': session,
             'tool_use_id': tid, 'agent': agent, 'project': str(project), 'created_at': now(),
             'recorder_version': VERSION, 'source': 'historical_parent_transcript' if imported else 'hook',
             'status': 'requested', 'request_source': 'historical_tool_input' if imported else ('pre_tool_input' if name == 'PreToolUse' else 'post_tool_input_only'),
             'permission_mode': event.get('permission_mode') if event.get('permission_mode') in PERMISSION_MODES else None,
             'requested_model': inp.get('model') if isinstance(inp.get('model'), str) else None,
             'parent_agent_id': event.get('agent_id') if identifier(event.get('agent_id')) else None, 'resume_requested': bool(inp.get('resume')),
             'requested_effort': inp.get('effort') if isinstance(inp.get('effort'), str) else None, 'telemetry_scope': 'final_api_request_only'}
        # Metadata first means quota failures leave a visible incomplete record, not a fabricated success.
        save(c, p / 'metadata.json', encoded(m))
    if agent not in c['agents']:
        return
    if name == 'PreToolUse' and (p / 'request.md').exists() and isinstance(inp.get('prompt'), str) and read(p / 'request.md', private=True) != inp['prompt'].encode():
        m['capture_conflict'] = 'conflicting_pre_tool_input'
        save(c, p / 'metadata.json', encoded(m))
        return
    if name == 'PreToolUse' or not (p / 'request.md').exists():
        text_file(c, p, 'request.md', inp.get('prompt'))
    elif isinstance(inp.get('prompt'), str) and read(p / 'request.md', private=True) != inp['prompt'].encode():
        text_file(c, p, 'executed-request.md', inp['prompt'])
        m['request_rewritten'] = True
    if name == 'PreToolUse':
        return
    if not imported and event.get('permission_mode') in PERMISSION_MODES:
        m['permission_mode'] = event['permission_mode']
    effort = event.get('effort')
    if isinstance(effort, dict) and effort.get('level') in ('low', 'medium', 'high', 'xhigh', 'max'):
        # Hook effort refers to the calling context, not necessarily the child.
        m['calling_context_effort'] = effort['level']
    if ((name == 'PostToolUseFailure' and (p / 'agent-result.json').exists()) or
            (name == 'PostToolUse' and m['status'] == 'failed')):
        m['capture_conflict'] = 'conflicting_terminal_events'
        save(c, p / 'metadata.json', encoded(m))
        return
    if name == 'PostToolUseFailure':
        text_file(c, p, 'error.txt', event.get('error'))
        m['status'] = 'failed'
    else:
        out = event.get('tool_response')
        # Historical parent tool results are exact structured content, not native telemetry.
        if imported:
            save(c, p / 'parent-result.json', encoded(out), immutable=True)
            m['status'] = 'historical_result'
            m['response_source'] = 'parent_transcript_tool_result_unclassified'
        elif isinstance(out, dict):
            if (p / 'agent-result.json').exists() and read(p / 'agent-result.json', private=True) != encoded(out):
                m['capture_conflict'] = 'conflicting_parent_results'
                save(c, p / 'metadata.json', encoded(m))
                return
            save(c, p / 'agent-result.json', encoded(out), immutable=True)
            status = out.get('status')
            m['status'] = status if status in ('completed', 'async_launched') else 'unknown_result'
            if identifier(out.get('agentId')):
                m['agent_id'] = out['agentId']
            if isinstance(out.get('resolvedModel'), str):
                m['resolvedModel'] = out['resolvedModel']
            if isinstance(out.get('modelsUsed'), list) and all(isinstance(v, str) for v in out['modelsUsed']):
                m['modelsUsed'] = out['modelsUsed']
            for field in ('totalTokens', 'totalDurationMs', 'totalToolUseCount'):
                if type(out.get(field)) is int and out[field] >= 0:
                    m[field] = out[field]
            if isinstance(out.get('usage'), dict):
                m['usage'] = {k: v for k, v in out['usage'].items() if k in ('input_tokens','output_tokens','cache_creation_input_tokens','cache_read_input_tokens') and type(v) is int and v >= 0}
            blocks = out.get('content')
            if status == 'completed' and isinstance(blocks, list) and all(isinstance(b, dict) and b.get('type') == 'text' and isinstance(b.get('text'), str) for b in blocks):
                text_file(c, p, 'response.md', '\n'.join(b['text'] for b in blocks))
                m['response_source'] = 'Agent.tool_response.content (may be handback acknowledgement)'
        else:
            save(c, p / 'agent-result.json', encoded(out), immutable=True)
            m['status'] = 'unknown_result'
    save(c, p / 'metadata.json', encoded(m))
    attach(c, p, m)


def historical(c, project, source):
    source = Path(os.path.abspath(source))
    physical(source.parent)
    # Explicit operator-selected file; bounded, no arbitrary transcript traversal.
    data = read(source, MAX_EVENT)
    pending = {}
    count = 0
    for line in data.splitlines():
        obj = decode_json(line)
        if not isinstance(obj, dict):
            continue
        session = obj.get('sessionId')
        message = obj.get('message', {})
        if not identifier(session) or not isinstance(message, dict) or not isinstance(message.get('content'), list):
            continue
        for b in message['content']:
            if not isinstance(b, dict):
                continue
            if b.get('type') == 'tool_use' and b.get('name') in ('Agent', 'Task') and identifier(b.get('id')):
                ev = {'session_id': session, 'tool_use_id': b['id'], 'tool_name': b['name'], 'tool_input': b.get('input'), 'hook_event_name': 'PreToolUse'}
                pending[(session, b['id'])] = ev
                handle(c, project, ev, imported=True)
            elif b.get('type') == 'tool_result' and identifier(b.get('tool_use_id')):
                ev = pending.pop((session, b['tool_use_id']), None)
                if ev:
                    ev.update(hook_event_name='PostToolUseFailure' if b.get('is_error') else 'PostToolUse', tool_response=b.get('content'), error=str(b.get('content')) if b.get('is_error') else None)
                    handle(c, project, ev, imported=True)
                    count += 1
    return {'matched_results': count, 'unmatched_requests': len(pending)}


def prune(c, days, apply):
    if apply and c['mode'] != 'off':
        raise ValueError('disable recording and stop active sessions before pruning')
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    selected = []
    # Use last filesystem modification (including recent feedback/lifecycle), not creation alone.
    inv = log_dir(c) / 'invocations'
    if inv.exists():
        physical(inv, private=True)
    for p in sorted(inv.iterdir()) if inv.exists() else []:
        if not HEX.fullmatch(p.name):
            continue
        physical(p, private=True)
        children = list(p.iterdir())
        stamp = max([p.stat().st_mtime] + [safe_file(f, private=True).st_mtime for f in children])
        if datetime.fromtimestamp(stamp, timezone.utc) < cutoff:
            selected.append(p)
    retained = {key(m['session_id'], m['agent_id']) for p, m in records(c) if p not in selected and identifier(m.get('agent_id'))}
    lifecycle_root = log_dir(c) / 'lifecycle'
    if lifecycle_root.exists():
        physical(lifecycle_root, private=True)
        for p in lifecycle_root.iterdir():
            physical(p, private=True)
            if not HEX.fullmatch(p.name) or p.name in retained:
                continue
            stamp = max([p.stat().st_mtime] + [safe_file(f, private=True).st_mtime for f in p.iterdir()])
            if datetime.fromtimestamp(stamp, timezone.utc) < cutoff:
                selected.append(p)
    if apply:
        for p in selected:
            for f in p.iterdir():
                safe_file(f, private=True)
                f.unlink()
            p.rmdir()
    return {'selected': [str(p.relative_to(log_dir(c))) for p in selected], 'deleted': len(selected) if apply else 0}



# Feedback is separate from the original observations. No score becomes ground truth.
FAILURES = ('delegation', 'context', 'retrieval', 'tool-selection', 'reasoning', 'coverage',
            'synthesis', 'handoff', 'authority', 'verification', 'infrastructure',
            'model-limitation', 'other')


def invocation(c, ident):
    if not HEX.fullmatch(ident):
        raise ValueError('invalid invocation id')
    p = physical(log_dir(c) / 'invocations' / ident, private=True)
    m = load(p / 'metadata.json', private=True)
    validate_record(p, m)
    return p, m


def assessments(p):
    entries = []
    for f in sorted(p.glob('assessment-*.json')):
        a = load(f, private=True)
        if (not isinstance(a, dict) or a.get('invocation_id') != p.name or a.get('schema_version') != 1 or
                a.get('assessment_id') != f.stem.removeprefix('assessment-') or
                a.get('assessment_id') != key({k: v for k, v in a.items() if k != 'assessment_id'}) or
                a.get('rating') not in ('satisfactory', 'unsatisfactory', 'mixed', 'unrated') or
                type(a.get('evaluation_candidate')) is not bool or a.get('ground_truth') is not False or
                not isinstance(a.get('recorded_at'), str) or not isinstance(a.get('feedback'), str) or
                a.get('reviewed_by') not in ('human', 'agent', 'unknown') or
                not isinstance(a.get('failure_categories'), list) or any(x not in FAILURES for x in a['failure_categories'])):
            raise ValueError('assessment identity or schema mismatch')
        entries.append(a)
    return sorted(entries, key=lambda a: (a['recorded_at'], a['assessment_id']))


def rate(c, args):
    p, _ = invocation(c, args.id)
    # Require text from the operator; no automatic grading or claim of independent verification.
    if not args.feedback.strip():
        raise ValueError('feedback must be nonempty')
    if len(args.feedback.encode()) > c['file_bytes'] // 2:
        raise ValueError('feedback too large')
    recorded = now()
    a = {'schema_version': 1, 'invocation_id': p.name, 'recorded_at': recorded,
         'rating': args.rating, 'failure_categories': sorted(set(args.category)),
         'feedback': args.feedback, 'reviewed_by': args.reviewer,
         'evaluation_candidate': args.candidate,
         'ground_truth': False}
    a['assessment_id'] = key(a)
    save(c, p / ('assessment-' + a['assessment_id'] + '.json'), encoded(a), immutable=True)
    return a


def redact(value, pattern):
    if isinstance(value, str):
        # One pass: do not re-process replacement strings or allow cascading substitutions.
        if pattern is None:
            return value
        return pattern.sub('[REDACTED]', value)
    if isinstance(value, list):
        return [redact(x, pattern) for x in value]
    if isinstance(value, dict):
        # Export field names are fixed by the schema; untrusted raw object keys are not exported.
        return {k: redact(v, pattern) for k, v in value.items()}
    return value


def export(c, project, args):
    if not args.ack_sensitive:
        raise ValueError('explicit --ack-sensitive required; review exported text before sharing')
    replacements = []
    if args.redact_file:
        path = Path(os.path.abspath(args.redact_file))
        physical(path.parent)
        replacements = load(path)
        if (not isinstance(replacements, list) or len(replacements) > 1000 or
                any(not isinstance(x, str) or not x or len(x) > 4096 for x in replacements)):
            raise ValueError('redaction file must be a JSON array of up to 1000 nonempty literal strings (max 4096 characters each)')
    pattern = re.compile('|'.join(re.escape(x) for x in sorted(set(replacements), key=lambda x: (-len(x), x)))) if replacements else None
    output = Path(os.path.abspath(args.output))
    physical(output.parent)
    if overlaps(output, project) or overlaps(output, log_dir(c)) or overlaps(output, state_base()):
        raise ValueError('export must be outside project, recorder state and corpus')
    if output.exists() or output.is_symlink():
        raise ValueError('export destination already exists')
    selected = set(args.id or [])
    for ident in selected:
        invocation(c, ident)
    count, excluded = 0, 0
    # Stream to private temporary file, publish with an exclusive hard-link operation; never overwrite.
    fd, tmp = tempfile.mkstemp(prefix='.tokenmiser-export-', dir=output.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            os.fchmod(f.fileno(), 0o600)
            for p, m in records(c):
                if (args.agent and m['agent'] != args.agent) or (selected and p.name not in selected):
                    continue
                reviews = assessments(p)
                if not args.all and not (reviews and reviews[-1]['evaluation_candidate']):
                    excluded += 1
                    continue
                # Explicitly represent missing/ambiguous handback rather than grade a launch ack.
                def text(name, p=p):
                    path = p / name
                    return read(path, private=True).decode('utf-8') if path.exists() else None
                historical_text = None
                if (p/'parent-result.json').exists():
                    old_result = load(p/'parent-result.json', private=True)
                    if isinstance(old_result, str):
                        historical_text = old_result
                    elif isinstance(old_result, list) and all(isinstance(b, dict) and b.get('type') == 'text' and isinstance(b.get('text'), str) for b in old_result):
                        historical_text = '\n'.join(b['text'] for b in old_result)
                request = text('request.md')
                handback = text('handback.md')
                parent = text('response.md')
                ambiguous = m.get('lifecycle_correlation') == 'ambiguous' or bool(m.get('capture_conflict'))
                response = handback if handback is not None and not ambiguous and m.get('status') in ('completed', 'async_launched', 'background_stopped') else None
                source = 'observed_dedicated_handback' if response is not None else None
                if response is None and parent is not None and m.get('status') == 'completed' and not ambiguous and (m.get('permission_mode') in ('default', 'acceptEdits', 'bypassPermissions', 'plan', 'dontAsk') or args.include_unclassified):
                    response, source = parent, 'parent_tool_text_unclassified'
                row = {'schema_version': 1, 'record_type': 'observed_invocation', 'invocation_id': p.name,
                       'agent': m['agent'], 'status': m['status'], 'capture_source': m.get('source'),
                       'recorder_version': m.get('recorder_version'), 'requested_model': m.get('requested_model'),
                       'resolved_model': m.get('resolvedModel'), 'requested_effort': m.get('requested_effort'),
                       'duration_ms': m.get('totalDurationMs'), 'final_request_tokens': m.get('totalTokens'),
                       'tool_calls': m.get('totalToolUseCount'), 'lifecycle_correlation': m.get('lifecycle_correlation'),
                       'calling_context_effort': m.get('calling_context_effort'),
                       'request_source': m.get('request_source', 'legacy_unknown'), 'permission_mode': m.get('permission_mode'), 'capture_conflict': m.get('capture_conflict'),
                       'request': request, 'executed_request': text('executed-request.md'),
                       'response': response, 'response_source': source, 'parent_response': parent,
                       'final_message': text('final-message.md'), 'historical_result_present': (p/'parent-result.json').exists(), 'historical_parent_result_text': historical_text,
                       'feedback_history': [{k: a[k] for k in ('rating', 'failure_categories', 'feedback', 'reviewed_by', 'evaluation_candidate', 'recorded_at')} for a in reviews],
                       'ground_truth': False, 'redaction_applied': bool(replacements),
                       'requires_human_review': True}
                if not args.include_incomplete and (not request or not response or ambiguous):
                    excluded += 1
                    continue
                for field in ('request', 'executed_request', 'response', 'parent_response', 'final_message', 'historical_parent_result_text', 'requested_model', 'resolved_model', 'requested_effort'):
                    row[field] = redact(row[field], pattern)
                for review in row['feedback_history']:
                    review['feedback'] = redact(review['feedback'], pattern)
                f.write((json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n').encode())
                count += 1
            f.flush()
            os.fsync(f.fileno())
        if not count:
            raise ValueError('no matching exportable records; inspect selection and incomplete filter')
        os.link(tmp, output, follow_symlinks=False)
    finally:
        os.unlink(tmp)
    return {'output': str(output), 'exported': count, 'excluded': excluded,
            'redaction_applied': bool(replacements), 'ground_truth': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', default=os.getcwd())
    parser.add_argument('--version', action='version', version=VERSION)
    subs = parser.add_subparsers(dest='command', required=True)
    for cmd in ('enable', 'configure'):
        enable = subs.add_parser(cmd)
        enable.add_argument('--mode', choices=['metadata', 'basic', 'full'])
        enable.add_argument('--agents', nargs='+')
        enable.add_argument('--log-dir')
        enable.add_argument('--quota-mib', type=int)
        enable.add_argument('--file-mib', type=int)
        enable.add_argument('--retention-days', type=int)
        enable.add_argument('--root-mode', choices=OBS.LEVELS)
        enable.add_argument('--agent-mode', action='append')
        for flag in ('tool-arguments','tool-results','transcripts'): enable.add_argument('--'+flag,choices=['on','off'])
    subs.add_parser('sessions'); subs.add_parser('health'); subs.add_parser('repair')
    jp=subs.add_parser('journal-prune'); jp.add_argument('--older-than-days',type=int); jp.add_argument('--apply',action='store_true')
    tree = subs.add_parser('tree'); tree.add_argument('--session', required=True)
    trace = subs.add_parser('trace'); trace.add_argument('--interaction', required=True); trace.add_argument('--session')
    sess = subs.add_parser('session-export'); sess.add_argument('--session', required=True); sess.add_argument('--output', required=True); sess.add_argument('--ack-sensitive', action='store_true')
    logging = subs.add_parser('logging').add_subparsers(dest='logging_command', required=True)
    lc = logging.add_parser('configure'); lc.add_argument('--mode', choices=['local','both']); lc.add_argument('--endpoint'); lc.add_argument('--allow-http', action='store_true', default=None); lc.add_argument('--native-join', action='store_true', default=None); lc.add_argument('--names', action='store_true', default=None); lc.add_argument('--auth-header-env'); lc.add_argument('--spool-mib',type=int); lc.add_argument('--text-field', action='append', choices=['prompt','delegation_prompt','final_message','parent_tool_text','handback']); lc.add_argument('--redact-file'); lc.add_argument('--ack-sensitive-remote', action='store_true'); lc.add_argument('--dry-run', action='store_true'); lc.add_argument('--metadata-only', action='store_true'); lc.add_argument('--no-auth',action='store_true'); lc.add_argument('--no-native-join',dest='native_join',action='store_false'); lc.add_argument('--no-names',dest='names',action='store_false')
    logging.add_parser('status'); logging.add_parser('test')
    rq=logging.add_parser('requeue'); rq.add_argument('--id'); rq.add_argument('--apply',action='store_true'); rq.add_argument('--ack-duplicates',action='store_true')
    flush=logging.add_parser('flush'); flush.add_argument('--max-batches',type=int,default=10)
    logging.add_parser('worker')
    discard=logging.add_parser('discard'); discard.add_argument('--apply',action='store_true'); discard.add_argument('--include-unprojected',action='store_true')
    for command in ('disable', 'status', 'hook'):
        subs.add_parser(command)
    listing = subs.add_parser('list')
    listing.add_argument('--agent', choices=AGENTS)
    show = subs.add_parser('show')
    show.add_argument('id')
    imp = subs.add_parser('import')
    imp.add_argument('transcript')
    pruning = subs.add_parser('prune')
    pruning.add_argument('--older-than-days', type=int)
    pruning.add_argument('--apply', action='store_true')
    rating = subs.add_parser('rate')
    rating.add_argument('id')
    rating.add_argument('--rating', choices=['satisfactory','unsatisfactory','mixed','unrated'], required=True)
    rating.add_argument('--category', choices=FAILURES, action='append', default=[])
    rating.add_argument('--feedback', required=True)
    rating.add_argument('--reviewer', choices=['human','agent','unknown'], default='unknown')
    rating.add_argument('--candidate', action='store_true')
    exporting = subs.add_parser('export')
    exporting.add_argument('--output', required=True)
    exporting.add_argument('--agent', choices=AGENTS)
    exporting.add_argument('--id', action='append')
    exporting.add_argument('--all', action='store_true', help='include unreviewed/noncandidate records')
    exporting.add_argument('--include-incomplete', action='store_true')
    exporting.add_argument('--include-unclassified', action='store_true', help='allow completed parent tool text even if auto/unknown permission mode; may be acknowledgement')
    exporting.add_argument('--ack-sensitive', action='store_true')
    exporting.add_argument('--redact-file')
    args = parser.parse_args(argv)
    stage = 'project'
    project = None
    try:
        project = physical(args.project)
        if args.command == 'logging' and args.logging_command in ('flush','worker','test'):
            import observability_otlp as OT
            if args.logging_command == 'flush':
                print(json.dumps(OT.flush(project, sys.modules[__name__], args.max_batches))); return 0
            if args.logging_command == 'test':
                with locked(project) as base:
                    c = config(base)
                    if not c or c['mode']=='off' or c.get('logging',{}).get('mode')!='both': raise ValueError('remote export not enabled')
                    cfg=c['logging']; auth=OT.credential(cfg)
                body=OT.envelope('logs',[{'timeUnixNano':str(time.time_ns()),'body':{'stringValue':'tokenmiser.synthetic_probe'}}])
                outcome,reason,_=OT.transmit(cfg,'logs',body,auth); print(json.dumps({'outcome':outcome,'reason':reason})); return 0 if outcome=='accepted' else 2
            base=project_state(project)
            with OT.lease(base,sys.modules[__name__]):
                try:
                    while True:
                        OT.flush_locked(project,sys.modules[__name__],10); time.sleep(2)
                except KeyboardInterrupt: return 0
        stage = 'lock'
        with locked(project, create=args.command == 'enable', timeout=2 if args.command == 'hook' else None) as base:
            stage = 'configuration'
            c = config(base)
            if args.command == 'hook':
                if c and c['mode'] != 'off':
                    stage = 'input'
                    raw = sys.stdin.buffer.read(MAX_EVENT + 1)
                    if len(raw) > MAX_EVENT:
                        raise ValueError('event too large')
                    event = decode_json(raw)
                    stage = 'journal'
                    ev = OBS.capture(c, sys.modules[__name__], event)
                    stage = 'compatibility_projection'
                    # Keep v1 specialist compatibility records, not generic root/tool events.
                    if ev and ev['capture_level'] in ('basic','full') and (not OBS.restricted(c) or not c.get('agent_modes') and c.get('root_mode',c['mode'])==c['mode']) and (ev['event_type'].startswith(('delegation.','child.')) or ev['event_type']=='handback.observed'):
                        legacy = dict(c, mode=ev['capture_level'])
                        if not OBS.uniform_full(c) or not c.get('transcripts',True): legacy['mode']='basic'
                        projected=event
                        if OBS.restricted(c) or not c.get('tool_results',True) or not c.get('tool_arguments',True):
                            # Do not retain arbitrary raw Agent response/error or transcript content
                            # through the v1 compatibility route when v2 policy forbids it.
                            projected={k:v for k,v in event.items() if k in ('session_id','hook_event_name','tool_name','tool_use_id','agent_id','agent_type','permission_mode','effort')}
                            raw_in=event.get('tool_input') if isinstance(event.get('tool_input'),dict) else {}
                            projected['tool_input']={k:v for k,v in raw_in.items() if k in ('subagent_type','model','effort','resume')}
                            if 'delegation_prompt' in ev['payload']: projected['tool_input']['prompt']=ev['payload']['delegation_prompt']
                            if 'handback' in ev['payload']: projected['tool_input']['message']=ev['payload']['handback']
                            raw_out=event.get('tool_response')
                            if isinstance(raw_out,dict):
                                projected['tool_response']={k:v for k,v in raw_out.items() if k in ('status','agentId','resolvedModel','modelsUsed','totalTokens','totalDurationMs','totalToolUseCount','usage')}
                                if 'parent_tool_text' in ev['payload']: projected['tool_response']['content']=[{'type':'text','text':ev['payload']['parent_tool_text']}]
                            if 'final_message' in ev['payload']: projected['last_assistant_message']=ev['payload']['final_message']
                        try:
                            handle(legacy, project, projected)
                        finally:
                            with OBS.database(c,sys.modules[__name__]) as db,db:
                                if '_bytes_used' in legacy:
                                    OBS.put(db,'legacy_bytes',max(0,legacy['_bytes_used']-(log_dir(c)/'observability.sqlite3').stat().st_size))
                return 0
            if args.command in ('enable','configure'):
                if args.command=='configure' and (not c or c['mode']=='off'): raise ValueError('enable recorder explicitly first')
                result = configure(project, base, args)
            elif args.command == 'disable':
                result = configure(project, base, args) if c else {'mode': 'off'}
            elif args.command == 'status':
                result = dict(c or {'mode': 'off'})
                if 'logging' in result: result['logging'] = {k:v for k,v in result['logging'].items() if k!='redactions'}
                if c:
                    result['bytes_used'] = files_size(log_dir(c))
                    observed = [m for _, m in records(c)]
                    result['records'] = len(observed)
                    result['status_counts'] = {status: sum(m['status'] == status for m in observed) for status in sorted({m['status'] for m in observed})}
                    obj, _ = settings(project)
                    result['owned_hooks_present'] = all(obj.get('hooks', {}).get(e, []).count(g) == 1 for e, g in c['hooks'].items())
            elif not c:
                raise ValueError('recorder not configured')
            elif args.command=='repair':
                OBS.refresh_legacy_bytes(c,sys.modules[__name__]); result=OBS.query(c,sys.modules[__name__],'health',args)
            elif args.command=='journal-prune':
                result=OBS.journal_prune(c,sys.modules[__name__],args)
            elif args.command in ('sessions','tree','trace','session-export','health'):
                result = OBS.query(c,sys.modules[__name__],args.command,args)
                if args.command=='health':
                    try: result['hook_failures_lower_bound']=load(base/'health.json',private=True)
                    except FileNotFoundError: result['hook_failures_lower_bound']={}
            elif args.command == 'logging':
                import observability_otlp as OT
                if args.logging_command == 'configure':
                    if args.dry_run: result=OT.configure(c,sys.modules[__name__],base,args)
                    else:
                        with OT.lease(base,sys.modules[__name__]): result = OT.configure(c,sys.modules[__name__],base,args)
                elif args.logging_command == 'status': result = OT.status(c,sys.modules[__name__])
                elif args.logging_command == 'requeue':
                    with OT.lease(base,sys.modules[__name__]): result=OT.requeue(c,sys.modules[__name__],args)
                elif args.logging_command == 'discard':
                    with OT.lease(base,sys.modules[__name__]): result = OT.discard(c,sys.modules[__name__],args)
            elif args.command == 'list':
                result = []
                for p, m in records(c):
                    if args.agent and m['agent'] != args.agent:
                        continue
                    reviews = assessments(p)
                    result.append(dict(m, assessment_count=len(reviews), latest_rating=reviews[-1]['rating'] if reviews else None, evaluation_candidate=reviews[-1]['evaluation_candidate'] if reviews else False))
            elif args.command == 'show':
                if not HEX.fullmatch(args.id):
                    raise ValueError('invalid invocation id')
                p, m = invocation(c, args.id)
                result = {'metadata': m, 'assessments': assessments(p)}
                for name in ('request.md', 'executed-request.md', 'response.md', 'handback.md', 'final-message.md', 'error.txt'):
                    if (p / name).exists():
                        result[name] = read(p / name, private=True).decode()
            elif args.command == 'rate':
                result = rate(c, args)
            elif args.command == 'export':
                result = export(c, project, args)
            elif args.command == 'import':
                result = historical(c, project, args.transcript)
            elif args.command == 'prune':
                days = args.older_than_days if args.older_than_days is not None else c['retention_days']
                if not 0 < days <= 36500:
                    raise ValueError('retention must be positive')
                result = prune(c, days, args.apply)
            if c and args.command in ('import','rate','prune'): OBS.refresh_legacy_bytes(c,sys.modules[__name__])
            if isinstance(result,dict) and isinstance(result.get('logging'),dict):
                result = dict(result,logging={k:v for k,v in result['logging'].items() if k!='redactions'})
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        if args.command == 'hook':
            # Never return a permission decision, stdout content or a blocking exit status.
            reason = (exc.reason if isinstance(exc, OBS.CaptureInputError) else
                      'lock_busy' if str(exc)=='recorder lock busy' else
                      stage + ('_invalid' if isinstance(exc,(ValueError,TypeError,KeyError)) else '_failure'))
            counted = False
            if project is not None:
                try: counted = OBS.record_drop(project,sys.modules[__name__],reason)
                except Exception: pass
            print('TokenMiser recorder: capture unavailable (' + reason + '; counter=' + ('recorded' if counted else 'unavailable') + ')', file=sys.stderr)
            return 0
        print('Recorder operation refused or incomplete: ' + str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
