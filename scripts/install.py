#!/usr/bin/env python3
"""TokenMiser project-local agent suite installer. No external dependencies; global search approval is a separate explicit action."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import unicodedata

BASE = Path(__file__).resolve().parent.parent
VERSION = '1.6-RC3'
DISPLAY_RELEASE = '1.6-RC3'
RELEASE_ID = DISPLAY_RELEASE
RELEASE = RELEASE_ID
PRODUCT = 'TokenMiser'
MODEL = 'claude-haiku-5-5'
MCP = ('list_projects', 'index_status', 'check_index_coverage', 'search_graph',
       'search_code', 'trace_path', 'get_code_snippet', 'get_file_outline',
       'get_graph_schema', 'get_architecture', 'query_graph', 'detect_changes', 'compare_graphs')
FILES = {'.claude/agents/investigator.md': 'investigator.md',
         '.claude/rules/tokenmiser-delegation.md': 'delegation.md',
         '.claude/skills/investigate-codebase/SKILL.md': 'runtime-skill.md',
         '.claude/skills/investigate/SKILL.md': 'runtime-skill.md',
         '.claude/tokenmiser/corpus.py': 'corpus.py',
         '.claude/tokenmiser/verify_evidence.py': 'verify_evidence.py'}
INVESTIGATION_FILES = frozenset(FILES)
ENGINEER = '.claude/agents/engineer.md'
ENGINEER_ADVANCED = '.claude/agents/engineer-advanced.md'
FILES[ENGINEER] = FILES[ENGINEER_ADVANCED] = 'engineer.md'
DIAGNOSTICS = '.claude/agents/diagnostics.md'
DIAGNOSTICS_ADVANCED = '.claude/agents/diagnostics-advanced.md'
FILES[DIAGNOSTICS] = FILES[DIAGNOSTICS_ADVANCED] = 'diagnostics.md'
REVIEWER = '.claude/agents/reviewer.md'
REVIEWER_ADVANCED = '.claude/agents/reviewer-advanced.md'
FILES[REVIEWER] = FILES[REVIEWER_ADVANCED] = 'reviewer.md'
DOCUMENTARIAN = '.claude/agents/documentarian.md'
FILES[DOCUMENTARIAN] = 'documentarian.md'
TASK_CLERK = '.claude/agents/task-clerk.md'
FILES[TASK_CLERK] = 'task-clerk.md'
# The `tasks` group: three planning and coordination agents, one helper script and the main-thread skill.
COORDINATOR = '.claude/agents/coordinator.md'
CREATE_PLAN = '.claude/agents/create-plan.md'
BUILD_PLAN = '.claude/agents/build-plan.md'
PLAN_TOOL = '.claude/tokenmiser/plan_tool.py'
FILES[COORDINATOR] = 'coordinator.md'
FILES[CREATE_PLAN] = 'create-plan.md'
FILES[BUILD_PLAN] = 'build-plan.md'
FILES[PLAN_TOOL] = 'plan_tool.py'
# Explicit opt-in; do not change default file set or grant any new permissions.
KNOWLEDGE_FILES = {'.claude/skills/tokenmiser-knowledge/'+name: 'skills/tokenmiser-knowledge/'+name
                   for name in ('SKILL.md','references/consume.md','references/contribute.md',
                                'references/curate.md','references/provenance.md','references/applicability.md','references/lifecycle.md')}
# The tasks skill is rendered only with the `tasks` group, from the repository's skills directory (not templates/).
TASK_SKILL_FILES = {'.claude/skills/tokenmiser-tasks/'+name: 'skills/tokenmiser-tasks/'+name
                    for name in ('SKILL.md','references/planning.md','references/plan-review.md','references/execution.md')}
ALL_FILES = set(FILES) | set(KNOWLEDGE_FILES) | set(TASK_SKILL_FILES)
# Knowledge files that every release offering the knowledge option rendered. An installation that records the
# option must own all of them; do not grow this set for new files.
KNOWLEDGE_REQUIRED = frozenset(KNOWLEDGE_FILES)
# Managed paths that an earlier release shipped and a later one dropped: add a path here when you remove it
# from the managed set. Empty today. An upgrade may delete such a path when the old manifest lists it; it is
# never otherwise adopted.
RETIRED_FILES = frozenset()
CONFIG_KEYS = frozenset({'server', 'turns', 'tools', 'task_tools', 'inherit_mcp', 'knowledge', 'permission_mode', 'legacy_inherit',
                         'mcp_servers', 'global_mcp', 'task_mcp_servers', 'task_mcp_mode', 'shell_profiles', 'shell_guard'})
ROLES = ('investigator', 'diagnostics', 'engineer', 'reviewer', 'documentarian', 'task-clerk', 'tasks')
# `tasks` needs every group its agents may spawn. No other group depends on it, and the existing groups
# gain no dependency, so an upgrade never adds files to an installation that did not choose `tasks`.
DEPENDENCIES = {'investigator': (), 'diagnostics': ('investigator',),
                'engineer': ('investigator', 'diagnostics'), 'reviewer': ('investigator',), 'documentarian': ('investigator',), 'task-clerk': (),
                'tasks': ('investigator', 'diagnostics', 'engineer', 'reviewer', 'documentarian', 'task-clerk')}
ROLE_FILES = {'investigator': INVESTIGATION_FILES - {'.claude/rules/tokenmiser-delegation.md'},
              'engineer': {ENGINEER, ENGINEER_ADVANCED}, 'diagnostics': {DIAGNOSTICS, DIAGNOSTICS_ADVANCED},
              'reviewer': {REVIEWER, REVIEWER_ADVANCED}, 'documentarian': {DOCUMENTARIAN}, 'task-clerk': {TASK_CLERK},
              'tasks': {COORDINATOR, CREATE_PLAN, BUILD_PLAN, PLAN_TOOL, *TASK_SKILL_FILES}}
RULE = '.claude/rules/tokenmiser-delegation.md'
AGENTS_MD = 'AGENTS.md'
ANCHOR = '<!-- TOKENMISER — AGENT DELEGATION -->'.encode('utf-8')
BEGIN = b'<!-- tokenmiser:begin -->'
END = b'<!-- tokenmiser:end -->'
STATE = '.claude/tokenmiser-install.json'
# Only these two provider-neutral directory aliases are supported. All other
# path components, including the alias targets, must be physical directories.
ALIASES = {'.claude/agents': '.agents/agents', '.claude/skills': '.agents/skills'}


def resolve_path(root, relative, directory=False):
    """Resolve supported aliases without following arbitrary symbolic links."""
    path = root
    parts = Path(relative).parts
    if not parts or Path(relative).is_absolute() or '..' in parts:
        raise ValueError('Unsafe relative path')
    for i, part in enumerate(parts):
        path = path / part
        is_dir = directory or i < len(parts) - 1
        try:
            st = path.lstat()
        except FileNotFoundError:
            continue
        if is_dir:
            if stat.S_ISLNK(st.st_mode):
                target = ALIASES.get('/'.join(parts[:i + 1]))
                if target is None:
                    raise ValueError(f'Unsafe directory: {path}')
                expected = root / target
                # Reject traversal, chains, external targets and broken aliases.
                # Accept the exact conventional relative link or absolute path.
                if os.readlink(path) not in (os.path.relpath(expected, path.parent), str(expected)):
                    raise ValueError(f'Unsupported directory alias: {path}; expected {expected}')
                for component in (expected.parent, expected):
                    try:
                        target_stat = component.lstat()
                    except FileNotFoundError as exc:
                        raise ValueError(f'Broken directory alias: {path}') from exc
                    if not stat.S_ISDIR(target_stat.st_mode):
                        raise ValueError(f'Unsafe alias target: {component}')
                path = expected
            elif not stat.S_ISDIR(st.st_mode):
                raise ValueError(f'Unsafe directory: {path}')
        elif not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError(f'Unsafe file: {path}')
    return path


def safe(root, relative):
    return resolve_path(root, relative)


def layout(root):
    return {p: resolve_path(root, p, directory=True).relative_to(root).as_posix()
            for p in ALIASES}


def read(root, rel):
    path = safe(root, rel)
    try:
        before = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > 16 * 1024 * 1024:
        raise ValueError(f'Unsafe or oversized configuration file: {path}')
    def identity(st):
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if identity(os.fstat(stream.fileno())) != identity(before):
            raise ValueError(f'Configuration changed before reading: {rel}')
        data = stream.read(16 * 1024 * 1024 + 1)
        if len(data) > 16 * 1024 * 1024 or identity(os.fstat(stream.fileno())) != identity(before) or identity(path.lstat()) != identity(before):
            raise ValueError(f'Configuration changed during reading: {rel}')
    return data


def digest(data):
    return hashlib.sha256(data).hexdigest()


def display(text):
    """Make text that came from an unverified manifest or block safe to print.

    Control, format, line-separator and paragraph-separator characters (categories Cc, Cf, Zl, Zp) other than
    newline and tab are shown as escapes, so hostile text can neither drive the terminal nor reorder or split
    what is printed; CRLF prints as a newline. Only what is printed changes, never what is stored.
    """
    text = text.replace('\r\n', '\n')

    def shown(c):
        if c in '\n\t' or unicodedata.category(c) not in ('Cc', 'Cf', 'Zl', 'Zp'):
            return c
        code = ord(c)
        return f'\\x{code:02x}' if code < 256 else f'\\u{code:04x}' if code < 0x10000 else f'\\U{code:08x}'
    return ''.join(map(shown, text))


def reject_constant(value):
    raise ValueError('Invalid non-finite JSON constant')


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON key: {key}')
        result[key] = value
    return result


def resolve_roles(requested=None):
    if requested is None or requested == ['all']:
        return list(ROLES)
    if (not isinstance(requested, list) or not requested
            or any(not isinstance(x, str) or x not in ROLES for x in requested)
            or len(set(requested)) != len(requested)):
        raise ValueError('Select unique agent groups or all alone')
    selected = set(requested)
    pending = list(requested)
    while pending:
        for dependency in DEPENDENCIES[pending.pop()]:
            if dependency not in selected:
                selected.add(dependency)
                pending.append(dependency)
    return [role for role in ROLES if role in selected]


def selected_files(roles, agents_md=False):
    paths = set().union(*(ROLE_FILES[r] for r in resolve_roles(roles)))
    if not agents_md:
        paths.add(RULE)
    return paths


def owned_roles(owned):
    return owned['roles'] if owned else None


def managed_selection(roles, agents_md, config):
    """Files that a manifest's own roles, delegation location and config select."""
    return selected_files(roles, agents_md is not None) | (set(KNOWLEDGE_FILES) if config.get('knowledge') is True else set())


def check_listed(owned):
    """A manifest read for upgrade may list only paths its own selection owns, or retired paths.

    Never bypassed: a forged manifest must not be able to name (and so delete) a user's file.
    """
    outside = sorted(set(owned['files']) - managed_selection(owned['roles'], owned['agents_md'], owned['config']) - RETIRED_FILES)
    if outside:
        raise ValueError('Manifest lists paths that its own agent selection and configuration do not own; refusing: '
                         + ', '.join(ascii(p) for p in outside))
    absent = sorted(KNOWLEDGE_REQUIRED - set(owned['files'])) if owned['config'].get('knowledge') is True else []
    if absent:
        # Otherwise the upgrade would create the knowledge skill without the knowledge prerequisite check.
        raise ValueError('Manifest records the knowledge option but does not list its knowledge files; refusing: '
                         + ', '.join(ascii(p) for p in absent))


def delegation_text(roles=None):
    prefixes = {'- Investigation.': 'investigator', '- Engineering.': 'engineer',
                '- Diagnostics.': 'diagnostics', '- Review.': 'reviewer', '- Documentation.': 'documentarian', '- Task administration.': 'task-clerk',
                '- Task workflow.': 'tasks'}
    selected = resolve_roles(roles)
    lines = (BASE / 'templates' / 'delegation.md').read_text(encoding='utf-8').splitlines(keepends=True)
    return ''.join(line for line in lines if not any(line.startswith(prefix) and role not in selected
                                                    for prefix, role in prefixes.items()))


class OtherRelease(ValueError):
    """The ownership manifest is TokenMiser's, but another release wrote it."""

    def __init__(self, version, embedded):
        super().__init__(f'TokenMiser {version} is installed; upgrade it first')
        self.version, self.embedded = version, embedded


def state(root):
    if any(read(root, path) is not None for path in ('.claude/investigator-install.json', '.claude/rules/investigator-delegation.md')):
        raise ValueError('Foreign installation present; uninstall it with its own installer first')
    raw = read(root, STATE)
    if raw is None:
        return None, None
    obj = json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)
    if not isinstance(obj, dict) or obj.get('product') != PRODUCT or not isinstance(obj.get('version'), str):
        raise ValueError('Unsupported TokenMiser manifest')
    if obj['version'] != VERSION:
        raise OtherRelease(obj['version'], obj.get('agents_md') is not None)
    if type(obj.get('schema')) is not int or obj['schema'] != 4 or obj.get('release_id') != RELEASE_ID:
        raise ValueError('Unsupported TokenMiser manifest; run upgrade')
    fields = {'product', 'schema', 'version', 'release_id', 'config', 'files', 'layout', 'roles', 'agents_md'}
    if set(obj) != fields or not isinstance(obj['files'], dict):
        raise ValueError('Invalid ownership manifest')
    roles = obj['roles']
    if not isinstance(roles, list) or roles != resolve_roles(roles):
        raise ValueError('Invalid or non-closed manifest agent selection')
    if obj['layout'] != layout(root):
        raise ValueError('Managed directory layout changed; restore original layout before proceeding')
    config = obj['config']
    if not isinstance(config, dict) or not {'server', 'turns', 'tools'} <= set(config) or set(config) - CONFIG_KEYS:
        raise ValueError('Invalid manifest config')
    validate(config)
    if obj['agents_md'] is not None:
        validate_block_metadata(obj['agents_md'])
    expected = {p: digest(v) for p, v in render(config, obj['agents_md'] is not None, roles).items()}
    if obj['files'] != expected:
        raise ValueError('Manifest does not match current release configuration')
    return raw, obj


GUARD_ROLES = ('investigator', 'reviewer', 'reviewer-advanced')
SHELL_ROLES = (*GUARD_ROLES, 'documentarian', 'task-clerk')
# Roles whose shell is not configurable here: they always inherit the host's Bash.
PLANNING_ROLES = ('coordinator', 'create-plan', 'build-plan')
INHERITED_SHELL_ROLES = ('engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced', *PLANNING_ROLES)


def shell_profile(rel, config):
    name = Path(rel).stem
    requested = config.get('shell_profiles', {}).get(name, 'inherited')
    if name not in SHELL_ROLES:
        return {'requested': 'unchanged', 'effective': 'inherited' if name in INHERITED_SHELL_ROLES else 'disabled', 'qualification':'not-applicable'}
    active = name in config.get('shell_guard',{}).get('roles',[])
    return {'requested': requested, 'effective': 'disabled' if requested == 'read-only' and not active else requested,
            'qualification': ('configured-from-canaries; fresh-session verification required' if active else 'pending-native-canaries') if requested == 'read-only' else 'not-applicable'}


def validate(config):
    profiles = config.get('shell_profiles', {})
    if not isinstance(profiles, dict) or any(k not in SHELL_ROLES or v not in ('disabled','read-only','inherited') or k not in GUARD_ROLES and v == 'read-only' for k,v in profiles.items()):
        raise ValueError('Invalid shell profile')
    guard=config.get('shell_guard')
    if guard is not None:
        if (not isinstance(guard,dict) or set(guard)!={'roles','project','scripts','identity','run_id','cli_sha256','created_settings'}
            or not isinstance(guard['roles'],list) or not guard['roles'] or sorted(set(guard['roles']))!=guard['roles']
            or any(r not in GUARD_ROLES or profiles.get(r,'inherited')!='read-only' for r in guard['roles'])
            or any(not isinstance(guard[k],str) or not Path(guard[k]).is_absolute() or '..' in Path(guard[k]).parts or any(ord(c)<32 for c in guard[k]) for k in ('project','scripts'))
            or any(not isinstance(guard[k],str) or not re.fullmatch(r'[a-f0-9]{64}',guard[k]) for k in ('identity','cli_sha256'))
            or not isinstance(guard['run_id'],str) or not re.fullmatch(r'[a-f0-9]{32}',guard['run_id'])
            or type(guard['created_settings']) is not bool):
            raise ValueError('Invalid shell guard binding')
    server, turns, tools = config['server'], config['turns'], config['tools']
    if not isinstance(server, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,99}', server) or '__' in server:
        raise ValueError('Invalid MCP registration name (simple exact names only)')
    if turns is not None and (type(turns) is not int or not 1 <= turns <= 100):
        raise ValueError('Turns must be between 1 and 100 or omitted')
    if (not isinstance(tools, list) or any(not isinstance(t, str) or t not in MCP for t in tools)
            or len(set(tools)) != len(tools)):
        raise ValueError('MCP tools must be unique members of the fixed read-query allowlist')


    if type(config.get('knowledge', False)) is not bool:
        raise ValueError('Invalid knowledge skill installation flag')
    if type(config.get('inherit_mcp', False)) is not bool:
        raise ValueError('Invalid MCP inheritance flag')
    if config.get('permission_mode', 'default') not in ('default', 'dontAsk'):
        raise ValueError('Invalid permission mode')
    if type(config.get('legacy_inherit', False)) is not bool:
        raise ValueError('Invalid legacy inheritance flag')
    task_mode = config.get('task_mcp_mode')
    if 'task_mcp_mode' in config and (task_mode not in ('named', 'legacy', 'global', 'unconfigured') or 'task_tools' in config
            or (task_mode == 'named') != ('task_mcp_servers' in config)):
        raise ValueError('Invalid independent Task-Clerk selector mode')
    if 'task_tools' in config and 'task_mcp_servers' in config:
        raise ValueError('Exact and named Task-Clerk selections are mutually exclusive')
    if type(config.get('global_mcp', False)) is not bool:
        raise ValueError('Invalid global MCP selector flag')
    if config.get('global_mcp') and ('mcp_servers' in config or config.get('legacy_inherit')):
        raise ValueError('Global and named MCP selectors are mutually exclusive')
    for field in ('mcp_servers', 'task_mcp_servers'):
        if field not in config:
            continue
        servers = config[field]
        if (not isinstance(servers, list) or not 1 <= len(servers) <= 64
                or any(not isinstance(n, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,99}', n) for n in servers)
                or len(set(servers)) != len(servers) or (field == 'mcp_servers' and config.get('legacy_inherit'))):
            raise ValueError('Named MCP server selection requires unique exact names and non-legacy rendering')
    task_tools = config.get('task_tools', [])
    if (not isinstance(task_tools, list) or len(task_tools) > 64
            or any(not isinstance(t, str) or not re.fullmatch(r'mcp__[A-Za-z0-9][A-Za-z0-9_-]{0,99}__[A-Za-z0-9][A-Za-z0-9_-]{0,99}', t)
                   or len(t.split('__')) != 3 or t.split('__')[1] in (server, 'codebase-memory', 'codebase-memory-mcp') for t in task_tools)
            or len(set(task_tools)) != len(task_tools)):
        raise ValueError('Task tools must be unique exact MCP names from a separately reviewed task server; no CBM or wildcard')


def names(config):
    return [f'mcp__{config["server"]}__{t}' for t in config['tools']]


# Native capability selection is independent of extension and approval policy.
NATIVE = {
    'investigator': ('Read', 'Grep', 'Glob', 'LSP'),
    'engineer': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent'),
    'diagnostics': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent'),
    'reviewer': ('Read', 'Grep', 'Glob', 'LSP', 'Agent'),
    'documentarian': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Agent'),
    'task-clerk': ('Read', 'Grep', 'Glob'),
    'coordinator': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent'),
    'create-plan': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent'),
    'build-plan': ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent'),
}
EXTENSIONS = ('Skill', 'ToolSearch', 'ListSkills', 'SearchSkills')
# Default trusted host inheritance. Inheritance remains an open-ended native pool;
# these exclusions are not an isolation guarantee, nor do they restore search.
LEGACY_EXTRA = ('EnterWorktree', 'ExitWorktree', 'SendMessage', 'TaskStop',
                'WebFetch', 'WebSearch', 'Artifact', 'SearchPlugins', 'ListPlugins',
                'AskUserQuestion', 'EnterPlanMode', 'ExitPlanMode', 'ScheduleWakeup',
                'Workflow', 'TaskCreate', 'TaskGet', 'TaskList', 'TaskUpdate',
                'CronCreate', 'CronDelete', 'CronList', 'Monitor', 'REPL', 'PowerShell',
                'EndConversation', 'WaitForMcpServers', 'propose_skills', 'ListAgents', 'MultiEdit', 'TodoWrite',
                'SuggestPluginInstall', 'SuggestSkills', 'ShareOnboardingGuide',
                'RemoteTrigger', 'PushNotification', 'SendFeedback')


def role_name(rel):
    return Path(rel).stem.removesuffix('-advanced')


def tool_policy(rel, config):
    role = role_name(rel)
    task = role == 'task-clerk'
    inherited = 'task_tools' not in config if task else config.get('inherit_mcp', False)
    native = list(NATIVE[role])
    if shell_profile(rel, config)['effective'] in ('inherited','read-only') and 'Bash' not in native:
        native.append('Bash')
    mode = config.get('permission_mode', 'default')
    task_mode = config.get('task_mcp_mode') if task else None
    legacy = task_mode == 'legacy' if task_mode else config.get('legacy_inherit') and (not task or 'task_mcp_servers' not in config)
    if inherited and legacy:
        denied = ['NotebookEdit', *LEGACY_EXTRA]
        if role in ('investigator','reviewer','documentarian','task-clerk', *PLANNING_ROLES):
            denied.append('mcp__ide__executeCode')
        if 'Bash' not in native:
            denied += ['Bash']
        if 'Edit' not in native:
            denied += ['Edit', 'Write']
        if 'Agent' not in native:
            denied += ['Agent', 'Task']
        return {'permissionMode': mode, 'disallowedTools': denied}
    if task_mode == 'unconfigured':
        selectors = []
    elif inherited:
        # Named server selectors are documented. Never silently rely on an
        # undocumented positive all-server wildcard. Shared names are a fallback
        # only; Task-Clerk can select its own named servers independently.
        servers = config.get('task_mcp_servers') if task else None
        if servers is None:
            servers = config.get('mcp_servers')
        global_selector = task_mode == 'global' if task_mode else servers is None and config.get('global_mcp')
        selectors = (['mcp__*'] if global_selector else
                     [f'mcp__{n}__*' for n in (servers or [config['server']])])
    else:
        selectors = config.get('task_tools', []) if task else names(config)
    policy = {'permissionMode': mode, 'tools': native + selectors + list(EXTENSIONS)}
    if role in ('investigator','reviewer','documentarian','task-clerk', *PLANNING_ROLES):
        policy['disallowedTools'] = ['mcp__ide__executeCode']
    return policy


def mcp_selection(rel, config):
    """Describe actual requested selectors, not effective host tools or authority."""
    policy = tool_policy(rel, config)
    if 'tools' not in policy:
        return {'mode': 'host-inherited', 'servers': [], 'selectors': [], 'coverage': 'host-inherited'}
    selectors = [t for t in policy['tools'] if t.startswith('mcp__')]
    if 'mcp__*' in selectors:
        return {'mode': 'global-experimental', 'servers': [], 'selectors': selectors, 'coverage': 'unknown'}
    servers = list(dict.fromkeys(t[5:-3] if t.endswith('__*') else t[5:].split('__', 1)[0]
                                 for t in selectors))
    mode = ('named' if any(t.endswith('__*') for t in selectors) else 'exact' if selectors else
            'unconfigured' if role_name(rel) == 'task-clerk' and config.get('task_mcp_mode') == 'unconfigured' else 'none')
    return {'mode': mode, 'servers': servers, 'selectors': selectors, 'coverage': 'explicit-only'}


TASKMASTER_NOTE = 'The default taskmaster backend runs through Bash and the taskmaster command, not an MCP registration.'


def task_mcp_warning(config):
    """MCP selection only reaches the Linear backend; taskmaster needs Bash (see task_shell_warning)."""
    selection = mcp_selection(TASK_CLERK, config)
    if selection['mode'] == 'host-inherited':
        return 'Task-Clerk inherits host MCP tools without a server allowlist; if briefs may name Linear, verify its registration in a fresh session. ' + TASKMASTER_NOTE
    if selection['mode'] == 'global-experimental':
        return 'Task-Clerk experimental global selector is unverified; if briefs may name Linear, test its registration in a fresh session. ' + TASKMASTER_NOTE
    if selection['mode'] == 'unconfigured':
        return ('Task-Clerk has no MCP registration selected, so a brief naming Linear is blocked until you select the actual registration with --task-mcp-servers or exact --task-tools; '
                'supplied-data extraction remains available. ' + TASKMASTER_NOTE)
    if selection['mode'] == 'none':
        return 'Task-Clerk MCP access is disabled, so a brief naming Linear is blocked; supplied-data extraction remains available. ' + TASKMASTER_NOTE
    graph_names = {config['server'], 'codebase-memory', 'codebase-memory-mcp'}
    if set(selection['servers']) <= graph_names:
        return ('Task-Clerk selects only known CBM registrations; no Linear registration is selected, so a brief naming Linear is blocked. '
                'Use --add-task-mcp-servers or --task-mcp-servers with the actual Linear registration if briefs may name it. ' + TASKMASTER_NOTE)
    return None


def task_shell_warning(config, roles=()):
    """The default backend needs Bash: a Task-Clerk without it can only serve a brief that names Linear.

    One notice serves both cases. With the `tasks` group selected the planning workflow depends on that
    Task-Clerk too, so the same notice says so rather than printing a second one.
    """
    if shell_profile(TASK_CLERK, config)['effective'] == 'disabled':
        text = 'Task-Clerk shell profile is disabled, so a brief with the default taskmaster backend is blocked; only a brief naming Linear, or supplied-data extraction, can proceed.'
        if 'tasks' in roles:
            text += (' The tasks group is selected: its planning and execution workflow reads and writes every ticket through Task-Clerk,'
                     ' so it cannot work on the taskmaster backend until you set the Task-Clerk shell profile to inherited.')
        return text
    return None


def validate_server_names(names, allow_empty=False):
    if (not isinstance(names, list) or len(names) > 64 or (not names and not allow_empty)
            or any(not isinstance(n, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,99}', n) for n in names)
            or len(set(names)) != len(names)):
        raise ValueError('Expected unique exact MCP registration names (maximum 64)')


def edit_named_servers(config, task, additions, removals):
    """Incremental named selection only; never widen exact or broad policies implicitly."""
    additions, removals = additions or [], removals or []
    validate_server_names(additions, allow_empty=True)
    validate_server_names(removals, allow_empty=True)
    if set(additions) & set(removals):
        raise ValueError('Cannot add and remove the same MCP registration')
    selection = mcp_selection(TASK_CLERK if task else ENGINEER, config)
    if selection['mode'] not in ('named', 'unconfigured'):
        raise ValueError('Incremental changes require named selection (or unconfigured Task-Clerk). Host inheritance already includes available servers; to restrict it, explicitly choose named selection first.')
    current = selection['servers']
    if not set(removals) <= set(current):
        raise ValueError('Cannot remove a server that is not selected')
    result = [n for n in current if n not in removals]
    result += [n for n in additions if n not in result]
    if not result:
        raise ValueError('Cannot remove the last named server incrementally; use --no-task-tools or --native-only explicitly')
    validate_server_names(result)
    if task:
        config['task_mcp_mode'] = 'named'
        config['task_mcp_servers'] = result
    else:
        config['mcp_servers'] = result
        config['inherit_mcp'] = True
        config.pop('legacy_inherit', None)
        config.pop('global_mcp', None)


RETRIEVAL_TEMPLATES = frozenset({'investigator.md', 'engineer.md', 'diagnostics.md',
                                 'reviewer.md', 'documentarian.md', 'coordinator.md', 'create-plan.md', 'build-plan.md'})
RETRIEVAL_MARKER = '@RETRIEVAL_CONTRACT@'


def render_retrieval(template, content):
    expected = int(template in RETRIEVAL_TEMPLATES)
    if content.count(RETRIEVAL_MARKER) != expected:
        raise ValueError('Invalid retrieval fragment marker count')
    if expected:
        fragment = (BASE / 'templates/retrieval.md').read_text(encoding='utf-8').rstrip('\n')
        if not fragment or RETRIEVAL_MARKER in fragment:
            raise ValueError('Invalid retrieval fragment')
        content = content.replace(RETRIEVAL_MARKER, fragment)
    return content


def render_capability(template, content):
    marker = '@CAPABILITY_CONTRACT@'
    expected = int(template in RETRIEVAL_TEMPLATES or template == 'task-clerk.md')
    if content.count(marker) != expected:
        raise ValueError('Invalid capability fragment marker count')
    if expected:
        fragment = (BASE / 'templates/capability.md').read_text(encoding='utf-8').rstrip('\n')
        if not fragment or marker in fragment or RETRIEVAL_MARKER in fragment:
            raise ValueError('Invalid capability fragment')
        content = content.replace(marker, fragment)
    return content


GUARD_SETTINGS='.claude/settings.json'

def guard_identity(scripts):
    names=('readonly_shell.py','readonly_policy.py','search_mcp.py','cbm_protocol.py','install.py')
    return digest(json.dumps({name:digest((scripts/name).read_bytes()) for name in names},sort_keys=True,separators=(',',':')).encode())


def guard_entry(config, role=None):
    g=config['shell_guard']
    args=['-I',str(Path(g['scripts'])/'readonly_policy.py'),'--project',g['project'],'--profile',
          'read-only']
    if role:args+=['--role',role]
    return {'type':'command','command':'/usr/bin/python3','args':args,'timeout':2,'onFailure':'block'}


def guard_group(config):
    if not config or not config.get('shell_guard'):return None
    return {'matcher':'Bash|PowerShell','hooks':[guard_entry(config)]}


def guard_settings_change(root,old,new):
    before_group,after_group=guard_group(old),guard_group(new)
    if before_group is None and after_group is None:return None
    raw=read(root,GUARD_SETTINGS)
    obj=json.loads(raw,object_pairs_hook=unique,parse_constant=reject_constant) if raw is not None else {}
    if not isinstance(obj,dict) or not isinstance(obj.get('hooks',{}),dict):raise ValueError('Invalid project hook settings')
    hooks=obj.setdefault('hooks',{}); groups=hooks.get('PreSkillShellCommand',[])
    if not isinstance(groups,list) or any(not isinstance(g,dict) for g in groups):raise ValueError('Invalid skill hook groups')
    if before_group is not None and groups.count(before_group)!=1:raise ValueError('Owned shell skill hook missing, modified or duplicated')
    if before_group is not None and any(g != before_group and 'readonly_policy.py' in json.dumps(g) for g in groups):
        raise ValueError('Conflicting shell policy hook present')
    if before_group==after_group:return (GUARD_SETTINGS,raw,raw)
    if before_group is not None:groups.remove(before_group)
    if after_group is not None:
        if after_group in groups or any('readonly_policy.py' in json.dumps(g) for g in groups):raise ValueError('Unowned shell policy hook present')
        groups.append(after_group)
    if groups:hooks['PreSkillShellCommand']=groups
    else:hooks.pop('PreSkillShellCommand',None)
    if not hooks:obj.pop('hooks',None)
    if not obj and not after_group and old['shell_guard']['created_settings']:updated=None
    else:updated=(json.dumps(obj,indent=2,sort_keys=True)+'\n').encode()
    return GUARD_SETTINGS,raw,updated


# Explicit role/profile fragments: missing or duplicated markers fail
# rendering rather than silently retaining obsolete execution prohibitions.
def render_shell_authority(template, body, profile, config):
    effective=profile['effective']
    role=template.removesuffix('.md')
    expected={
        'investigator': {'@SHELL_AUTHORITY@','@SHELL_FALLBACK@'},
        'reviewer': {'@SHELL_AUTHORITY@','@SHELL_FALLBACK@'},
        'documentarian': {'@SHELL_AUTHORITY@','@SHELL_FALLBACK@','@SHELL_DOC_CHECKS@'},
        'task-clerk': {'@SHELL_AUTHORITY@','@SHELL_FALLBACK@'},
    }.get(role,set())
    markers={'@SHELL_AUTHORITY@','@SHELL_FALLBACK@','@SHELL_DOC_CHECKS@'}
    if any(body.count(m)!=int(m in expected) for m in markers):
        raise ValueError('Invalid shell authority fragment marker count')
    if not expected:return body
    fallback='Shell unavailable by profile; use sufficient authorised native or extension retrieval, otherwise report partial/blocked.'
    if role=='investigator':
        authority={'disabled':'execute commands','inherited':'execute mutating commands','read-only':'execute commands outside the guarded retrieval wrapper'}[effective]
        inherited='Use bounded inherited Bash for scoped read-only retrieval and inline authored programs, pipelines, suitable CLI tools and read-only database queries; no subject code execution, tests or mutations. Report exclusions and partial coverage.'
    elif role=='reviewer':
        authority={'disabled':'no Bash or Git execution, ','inherited':'no ','read-only':'no Bash or Git execution outside the guarded retrieval wrapper, '}[effective]
        inherited='Use bounded inherited Bash for scoped retrieval, Git inspection, inline authored programs, pipelines, suitable CLI tools and read-only database queries for non-mutating static analysis or mathematical analysis. Do not execute candidate tests, builds or subject code; do not create reports/caches. Inspect tool/config effects first.'
    elif role=='task-clerk':
        authority={'disabled':'No Bash, so no `taskmaster` call.',
                   'read-only':'Bash only through the guarded wrapper below, which cannot run `taskmaster`.',
                   'inherited':'Bash may run `taskmaster` commands within the assignment\'s authority, and read-only local computation on supplied task data. Inline programs and pipelines never invoke `taskmaster`. Bash never runs `bd` or Dolt and never edits files.'}[effective]
        inherited='Use bounded inherited Bash for `taskmaster` commands (one command per call, no pipes or redirects). Separately, use inline authored programs, pipelines and suitable CLI tools only on supplied task data or legitimately acquired local task data files; these never invoke `taskmaster`. Never query the board\'s storage, and never run `bd` or Dolt, even to read. Edit no files. No general filesystem discovery; use only the backend the brief names.'
    else:
        authority={'disabled':'no Bash, command execution, ','inherited':'no '}[effective]
        inherited='Use bounded inherited Bash for own-role retrieval and authorised documentation generation/validation; writes limited to approved documentation and your own handoff and comment files (`chmod 600` on the comment file, and `mkdir -m 700` for a missing handoff directory, are allowed).'
        checks=('Run authorised local documentation generators, link/fence/diagram validators and scoped retrieval; only approved prose outputs may change. Inspect scripts and effects first; no production builds, tests, dependency installs or unapproved network checks. Report actual commands/results; never claim unrun checks.' if effective=='inherited' else 'Do not claim command-based validation without actual evidence; request parent-run deterministic checks and record actual supplied results only.')
        body=body.replace('@SHELL_DOC_CHECKS@',checks)
    if effective=='inherited':fallback=inherited+' Host permissions and role authority apply; no confinement guarantee.'
    elif effective=='read-only':
        from shlex import join
        wrapper=join(['/usr/bin/python3','-I',str(Path(config['shell_guard']['scripts'])/'readonly_shell.py'),'--root','source'])
        fallback='Guarded shell: use exactly '+wrapper+' search --literal NEEDLE --path src (files, read, stat, git-status, git-diff, git-log, git-show also available). Canonical quoting; no other commands, pipelines, background or tests. Report exclusions and partial results. Host permission still applies.'
    elif profile['requested']=='read-only':fallback='Guarded shell pending native canaries. '+fallback
    if role=='reviewer':fallback += ' Use current source/LSP or bounded Investigator discovery; missing material coverage prevents satisfactory-for-scope.'
    elif role=='task-clerk':
        fallback += ' Supplied-data extraction must not call the backend; use only supplied authorised data or report partial/blocked.'
        if effective!='inherited':fallback += ' A brief with the `taskmaster` backend is blocked; only `BACKEND: linear` can proceed.'
    elif role=='documentarian':fallback += ' If required search or editing remains unavailable, report partial/blocked or request exact inputs from your requester.'
    return body.replace('@SHELL_AUTHORITY@',authority).replace('@SHELL_FALLBACK@',fallback)


REVIEWER_COMMISSION = {
    False: 'commissioned by an authorised non-specialist parent, by a requester that the delegation rule names, or by the Engineer (either tier) or Documentarian that produced the candidate, and never by another installed worker',
    True: 'commissioned only by an independent authorised requester with explicit advanced-tier authority (the parent, or a requester that the delegation rule names and whose own brief grants it), never by the Engineer (either tier) or Documentarian that produced the candidate nor by any other installed worker; '
          'refuse a commission from the producer of the candidate: return `incomplete` naming the defect, without reviewing; a brief that says `PRODUCER: yes` is the producer\'s',
}
REVIEWER_BRIEF = {
    False: "A producer's brief must hold the task text as received (or its ID, if you can fetch it through Task-Clerk), the actual diff including untracked and deleted files, and the test or check evidence, or a statement that none exists, and must state no conclusion or verdict the producer wants; it says `PRODUCER: yes`, and a brief without that line is a requester's, which these producer checks do not bind. Whatever the brief says, refuse a brief that states a verdict it wants or producer conclusions: return `incomplete` naming the defect, without reviewing; a claim quoted for you to check is the subject of your review, not a wanted verdict. Check the supplied diff against the checkout yourself (status, untracked and deleted files) and name what you could not verify. Name the candidate you reviewed, so the producer can save your brief and full report with its return.",
    True: 'The brief holds the task text as received (or its ID, if you can fetch it through Task-Clerk). Check the supplied diff against the checkout yourself (status, untracked and deleted files) and name what you could not verify. Name the candidate you reviewed.',
}
REVIEWER_DIFF = {False: "or you verify a producer's diff yourself against the checkout", True: 'or you verify the supplied diff yourself against the checkout'}


def render(config, agents_md=False, roles=None):
    validate(config)
    result = {}
    for rel, template in FILES.items():
        if rel not in selected_files(roles, agents_md):
            continue
        content = (BASE / 'templates' / template).read_text(encoding='utf-8')
        content = render_capability(template, render_retrieval(template, content))
        if template == 'delegation.md':
            content = delegation_text(roles)
        if template == 'investigator.md':
            content = (content.replace('@MODEL@', MODEL).replace('maxTurns: @TURNS@\n', '' if config['turns'] is None else f"maxTurns: {config['turns']}\n")
                       )
        if template == 'engineer.md':
            advanced = rel == ENGINEER_ADVANCED
            content = (content.replace('@ENGINEER_NAME@', 'Engineer-Advanced' if advanced else 'Engineer')
                       .replace('@ENGINEER_MODEL@', 'claude-opus-5-6' if advanced else 'claude-sonnet-5-6')
                       .replace('@ENGINEER_DESCRIPTION@', 'Explicitly authorised high-risk or model-limited implementation of an approved unit of work; never auto-select for routine work or independent verification.' if advanced else 'Required for approved substantive implementation, defect remediation and behavioural code or configuration changes, including basic regression tests and local checks. Not independent review or project planning; escalate material decisions.')
                       .replace('@ENGINEER_TIER@', 'Opus tier: require explicit scope and expenditure approval in your brief, from the parent or from a requester that the delegation rule names and whose own brief grants it; no further model escalation.' if advanced else 'Sonnet default: ask your requester for Engineer-Advanced only for model-limited or high-risk work; never invoke it yourself.'))
        if template == 'diagnostics.md':
            advanced = rel == DIAGNOSTICS_ADVANCED
            content = (content.replace('@DIAGNOSTICS_NAME@', 'Diagnostics-Advanced' if advanced else 'Diagnostics')
                       .replace('@DIAGNOSTICS_MODEL@', 'claude-opus-5-6' if advanced else 'claude-sonnet-5-6')
                       .replace('@DIAGNOSTICS_DESCRIPTION@', 'Explicitly authorised advanced diagnostics, executable validation and independent test engineering for complex or model-limited work; never auto-select for routine work.' if advanced else 'Required for independent requirements-driven test engineering, executable verification, build/test/log troubleshooting and security or invariant testing. Assess tests for this work; independent read-only assurance belongs to Reviewer.')
                       .replace('@DIAGNOSTICS_TIER@', 'Opus escalation tier: consume the prior attempt evidence; do not repeat discovery or escalate to another agent.' if advanced else 'Sonnet default tier: ask your requester for Opus escalation for model-limited blockers.'))
        if template == 'reviewer.md':
            advanced = rel == REVIEWER_ADVANCED
            content = (content.replace('@REVIEWER_NAME@', 'Reviewer-Advanced' if advanced else 'Reviewer')
                       .replace('@REVIEWER_MODEL@', 'claude-opus-5-6' if advanced else 'claude-sonnet-5-6')
                       .replace('@REVIEWER_COMMISSION@', REVIEWER_COMMISSION[advanced]).replace('@REVIEWER_BRIEF@', REVIEWER_BRIEF[advanced]).replace('@REVIEWER_DIFF@', REVIEWER_DIFF[advanced])
                       .replace('@REVIEWER_DESCRIPTION@', 'Explicitly authorised advanced independent read-only verification and audit for complex, high-risk or model-limited work; never auto-select for routine work.' if advanced else 'Required for independent read-only verification (including "Verify X" against known criteria), review and audit of implementations, agent claims, findings, controls, architecture, documentation and test evidence. No test execution or changes; commissioned by the parent, by a requester that the delegation rule names, or by the Engineer (either tier) or Documentarian that produced the candidate; the parent alone accepts.')
                       .replace('@REVIEWER_TIER@', 'Opus tier: return unresolved issues to parent/expert; no further model escalation.' if advanced else 'Sonnet tier: for model-limited or high-risk review, ask your requester for Reviewer-Advanced; never commission it yourself.')
                       )
        if template == 'runtime-skill.md':
            content = content.replace('@SKILL_NAME@', Path(rel).parent.name)
        if rel.startswith('.claude/agents/'):
            policy = tool_policy(rel, config)
            # Restrict replacements to the unique front matter fields, never body text.
            opening, front, body = content.split('---', 2)
            if opening or len(re.findall(r'^tools: @(?:TOOLS|REVIEWER_TOOLS|WORKER_TOOLS|TASK_TOOLS)@$', front, re.M)) != 1 or len(re.findall(r'^permissionMode: .*$', front, re.M)) != 1:
                raise ValueError('Invalid agent front matter tool policy markers')
            key = 'tools' if 'tools' in policy else 'disallowedTools'
            front = re.sub(r'^tools: .*$', lambda m, key=key, policy=policy: key + ': ' + ', '.join(policy[key]), front, count=1, flags=re.M)
            front = re.sub(r'^permissionMode: .*$', lambda m, policy=policy: 'permissionMode: ' + policy['permissionMode'], front, count=1, flags=re.M)
            if key == 'tools' and 'disallowedTools' in policy:
                front = front.rstrip('\n') + '\ndisallowedTools: ' + ', '.join(policy['disallowedTools']) + '\n'
            profile = shell_profile(rel, config)
            if profile['effective']=='read-only':
                hook={'PreToolUse':[{'matcher':'Bash|mcp__ide__executeCode','hooks':[guard_entry(config,Path(rel).stem)]}]}
                front=front.rstrip('\n')+'\nhooks: '+json.dumps(hook,ensure_ascii=True)+'\n'
            body = render_shell_authority(template, body, profile, config)
            content = '---' + front + '---' + body
        result[rel] = content.encode('utf-8')
    if config.get('knowledge'):
        result.update({rel: (BASE / source).read_bytes() for rel,source in KNOWLEDGE_FILES.items()})
    chosen = selected_files(roles, agents_md)
    result.update({rel: (BASE / source).read_bytes() for rel, source in TASK_SKILL_FILES.items() if rel in chosen})
    return result


def manifest(root, config, desired, block=None, roles=None):
    obj = {'product': PRODUCT, 'schema': 4, 'version': VERSION, 'release_id': RELEASE_ID, 'agents_md': block,
           'config': config, 'layout': layout(root), 'roles': resolve_roles(roles),
           'files': {p: digest(v) for p, v in desired.items()}}
    return (json.dumps(obj, indent=2, sort_keys=True) + '\n').encode()


def validate_block_metadata(meta):
    if (not isinstance(meta, dict) or set(meta) != {'created', 'newline', 'separator'}
            or type(meta['created']) is not bool or meta['newline'] not in ('LF', 'CRLF')
            or type(meta['separator']) is not int or not 0 <= meta['separator'] <= 2
            or (meta['created'] and meta['separator'] != 0)):
        raise ValueError('Invalid AGENTS.md block metadata')


def newline_for(meta):
    return b'\r\n' if meta['newline'] == 'CRLF' else b'\n'


def block_bytes(meta, roles=None):
    validate_block_metadata(meta)
    nl = newline_for(meta)
    rule = delegation_text(roles).rstrip('\n').encode('utf-8')
    return nl * meta['separator'] + BEGIN + nl + rule.replace(b'\n', nl) + nl + END + nl


def valid_document(data):
    if data is not None:
        data.decode('utf-8-sig')  # do not rewrite or normalise the original bytes
        if b'\x00' in data or re.search(rb'\r(?!\n)', data):
            raise ValueError('AGENTS.md must be UTF-8 text with LF or CRLF line endings')


def anchor_count(data):
    return sum(line.strip() == ANCHOR.decode('utf-8')
               for line in data.decode('utf-8-sig').splitlines())


def has_managed_markers(data):
    return (BEGIN in data or END in data or b'<!-- investigator-installer:' in data
            or anchor_count(data) > 0)


def reject_duplicate(data, roles=None):
    # Ordinary user policy may mention delegates and named agents. Only explicit
    # markers or a verbatim current-release rule indicate a possible duplicate.
    if has_managed_markers(data):
        raise ValueError('Unowned or duplicate TokenMiser markers/anchor in AGENTS.md; reconcile manually')
    rendered_rules = {line for line in delegation_text().splitlines()
                      if line.startswith('- ')}
    for lineno, line in enumerate(data.decode('utf-8-sig').splitlines(), 1):
        if line in rendered_rules:
            raise ValueError(f'Verbatim managed agent delegation in AGENTS.md:{lineno}; reconcile manually')


def check_append_context(data):
    # Conservative guard for common unfinished top-level Markdown constructs.
    # Not a complete CommonMark parser; review the preview in complex documents.
    fence = None
    comment = False
    for line in data.decode('utf-8-sig').splitlines():
        match = re.match(r'^ {0,3}(`{3,}|~{3,})(.*)$', line)
        if fence:
            if match and match[1][0] == fence[0] and len(match[1]) >= len(fence) and not match[2].strip():
                fence = None
        elif not comment and match:
            fence = match[1]
        else:
            for token in re.findall(r'<!--|-->', line):
                comment = token == '<!--'
    if fence or comment:
        raise ValueError('AGENTS.md has an unclosed Markdown fence or comment; reconcile manually')


def add_block(data, roles=None):
    valid_document(data)
    original = data if data is not None else b''
    reject_duplicate(original, roles)
    check_append_context(original)
    first = re.search(rb'\r?\n', original)
    nl = first[0] if first else b'\n'
    # A blank line separates the standalone managed section. Own only the added bytes.
    separator = 0 if not original or original.endswith((b'\n\n', b'\n\r\n')) else 1 if original.endswith(b'\n') else 2
    meta = {'created': data is None, 'newline': 'CRLF' if nl == b'\r\n' else 'LF', 'separator': separator}
    return original + block_bytes(meta, roles=roles), meta


def remove_block(data, meta, roles=None):
    valid_document(data)
    expected = block_bytes(meta, roles)
    if (data is None or data.count(BEGIN) != 1 or data.count(END) != 1
            or data.count(expected) != 1 or anchor_count(data) != 1):
        raise ValueError('Managed AGENTS.md block missing, duplicated or modified; reconcile manually')
    start = data.index(expected)
    if start and not data[:start + len(newline_for(meta)) * meta['separator']].endswith(b'\n'):
        raise ValueError('Managed AGENTS.md block no longer starts on a separate line')
    remaining = data[:start] + data[start + len(expected):]
    # If text has been appended after a managed block, retain a line boundary
    # instead of joining it to pre-existing text that had no terminal newline.
    if start and start + len(expected) < len(data) and not data[:start].endswith(b'\n') and not data[start + len(expected):].startswith((b'\r\n', b'\n')):
        remaining = data[:start] + newline_for(meta) + data[start + len(expected):]
    return None if meta['created'] and not remaining else remaining


def structural_region(data, meta):
    """Locate the managed AGENTS.md block without knowing its text; return (start, end) spans.

    Requires exactly one begin marker, one end marker and one anchor, each on its own line and in that
    order, plus the recorded separator before the begin marker. A structural failure is final.
    """
    validate_block_metadata(meta)
    if data is None:
        raise ValueError('Managed AGENTS.md block missing; reconcile manually')
    valid_document(data)
    if data.count(BEGIN) != 1 or data.count(END) != 1 or data.count(ANCHOR) != 1 or anchor_count(data) != 1:
        raise ValueError('Managed AGENTS.md block markers missing or duplicated; reconcile manually')
    begin, end, anchor = data.index(BEGIN), data.index(END), data.index(ANCHOR)
    def own_line(at, marker):
        tail = data[at + len(marker):at + len(marker) + 2]
        return (at == 0 or data[at - 1:at] == b'\n') and (tail == b'' or tail[:1] == b'\n' or tail == b'\r\n')
    if not (begin < anchor < end) or not own_line(begin, BEGIN) or not own_line(end, END):
        raise ValueError('Managed AGENTS.md block markers are not each on their own line in order; reconcile manually')
    prefix = newline_for(meta) * meta['separator']
    start = begin - len(prefix)
    if start < 0 or data[start:begin] != prefix:
        raise ValueError('Managed AGENTS.md block separator differs from the recorded metadata; reconcile manually')
    stop = end + len(END)
    for newline in (b'\r\n', b'\n'):
        if data[stop:stop + len(newline)] == newline:
            stop += len(newline)
            break
    return start, stop


def selected_agent_names(roles=None):
    return sorted(Path(p).stem for p in selected_files(roles) if p.startswith('.claude/agents/'))


def conflicts(root, roles=None):
    selected = selected_files(roles)
    agent_names = selected_agent_names(roles)
    pattern = '|'.join(re.escape(name) for name in agent_names)
    agents = resolve_path(root, '.claude/agents', directory=True)
    def scan_error(exc):
        raise ValueError('Cannot inspect agent definitions: directory enumeration failed') from exc
    if agents.is_dir():
        for folder, dirs, files in os.walk(agents, followlinks=False, onerror=scan_error):
            for dirname in dirs:
                if (Path(folder) / dirname).is_symlink():
                    raise ValueError('Cannot inspect symlinked agents directory')
            for file in files:
                candidate = Path(folder) / file
                if candidate.suffix.lower() != '.md':
                    continue
                rel = (Path('.claude/agents') / candidate.relative_to(agents)).as_posix()
                if rel in selected:
                    continue
                raw = read(root, rel)
                if raw is None:
                    raise ValueError(f'Agent definition disappeared during scan: {rel}')
                text = raw.decode('utf-8-sig')
                front = re.match(r'\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)', text, re.S)
                if candidate.stem.casefold() in agent_names or (front and re.search(
                        r'^[ \t]*["\']?name["\']?\s*:\s*["\']?(?:' + pattern + r')["\']?\s*(?:#.*)?$',
                        front[1], re.I | re.M)):
                    raise ValueError(f'Competing managed agent definition: {rel}')
    for name in ('investigate-codebase', 'investigate'):
        command = f'.claude/commands/{name}.md'
        if read(root, command) is not None:
            raise ValueError(f'Competing manual command: {command}')


def plan(root, action, config, raw, owned, agents_md=None, roles=None, unverified=None):
    """Plan a change set. ``unverified`` is None except for an upgrade, where the old text is known only by the
    manifest's checksums: {'ignore_hashes': bool, 'differing': [], 'old_block': None}. ``old_block`` is set only when the
    AGENTS.md block differs from what this release renders for the installed roles."""
    old_block = owned.get('agents_md') if owned else None
    previous_roles = owned_roles(owned)
    roles = resolve_roles(previous_roles if roles is None else roles)
    use_agents_md = old_block is not None if agents_md is None else agents_md
    if action == 'uninstall':
        if not owned:
            shared = read(root, AGENTS_MD)
            if shared is not None and has_managed_markers(shared):
                raise ValueError('Unowned managed block; refusing removal')
            if any(read(root, p) is not None for p in ALL_FILES):
                raise ValueError('Unowned destination file exists; refusing removal')
            return []
        before = {p: read(root, p) for p in sorted(owned['files'])}
        modified = [p for p, data in before.items() if data is not None and digest(data) != owned['files'][p]]
        if modified:
            raise ValueError(f'Modified managed file: {", ".join(modified)}; reconcile manually')
        changes = [(p, data, None) for p, data in before.items()]
        if old_block is not None:
            original = read(root, AGENTS_MD)
            changes.append((AGENTS_MD, original, remove_block(original, old_block, previous_roles)))
        hook_change=guard_settings_change(root,owned['config'],None)
        if hook_change:changes.append(hook_change)
        return changes + [(STATE, raw, None)]
    desired = render(config, use_agents_md, roles)
    # Inspect only desired destinations and previously owned files; never adopt/delete unselected files.
    relevant = set(desired) | (set(owned['files']) if owned else set()) | {RULE}
    managed = ALL_FILES | RETIRED_FILES
    if not relevant <= managed:
        raise ValueError('Predecessor contains unsupported managed paths; refusing upgrade')
    if unverified is not None:
        check_listed(owned)
    before = {p: read(root, p) for p in sorted(managed) if p in relevant}
    if owned:
        for p, data in before.items():
            if p not in owned['files'] and data is not None:
                raise ValueError(f'Unowned destination file: {p}; refusing overwrite')
            if p in owned['files'] and data is not None and digest(data) != owned['files'][p]:
                if unverified is None or not unverified['ignore_hashes']:
                    raise ValueError(f'Modified managed file: {p}; reconcile manually')
                unverified['differing'].append((p, 'modified'))
            elif p in owned['files'] and data is None and unverified is not None and unverified['ignore_hashes']:
                unverified['differing'].append((p, 'missing'))
    elif any(v is not None for v in before.values()):
        raise ValueError('Unowned destination file exists; refusing adoption or overwrite')
    conflicts(root, roles)
    if old_block is None and not use_agents_md:
        shared_bytes = read(root, AGENTS_MD)
        if shared_bytes is not None:
            valid_document(shared_bytes)
            reject_duplicate(shared_bytes, roles)
    changes = [(p, before[p], desired.get(p)) for p in before if p in desired or before[p] is not None]
    meta = None
    if use_agents_md or old_block is not None:
        original = read(root, AGENTS_MD)
        if old_block is not None and unverified is not None:
            # The manifest does not record the old text: replace the structurally located region as a whole.
            first, last = structural_region(original, old_block)
            if original[first:last] != block_bytes(old_block, previous_roles):
                unverified['old_block'] = original[first:last]
            outside = original[:first] + original[last:]
            if old_block['created'] and not outside:
                outside = None
            reject_duplicate(outside or b'', roles)
            if use_agents_md:
                check_append_context(original[:first])
                updated, meta = original[:first] + block_bytes(old_block, roles=roles) + original[last:], old_block
            else:
                updated = outside
        elif old_block is not None:
            outside = remove_block(original, old_block, previous_roles)
            reject_duplicate(outside or b'', roles)
            if use_agents_md:
                # Ensure the block has not been enclosed by later edits above it.
                old_bytes = block_bytes(old_block, previous_roles)
                check_append_context(original[:original.index(old_bytes)])
                updated, meta = original.replace(old_bytes, block_bytes(old_block, roles=roles), 1), old_block
            else:
                updated = outside
        else:
            updated, meta = add_block(original, roles)
        changes.append((AGENTS_MD, original, updated))
    hook_change=guard_settings_change(root,owned['config'] if owned else None,config)
    if hook_change:
        # Publish the skill hook before exposing guarded Bash, remove after deactivation.
        if config.get('shell_guard'):changes.insert(0,hook_change)
        else:changes.append(hook_change)
    return changes + [(STATE, raw, manifest(root, config, desired, meta, roles))]


def put(root, rel, data, mode=None):
    path = safe(root, rel)
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if safe(root, rel) != path:
        raise ValueError(f'Directory layout changed: {rel}')
    fd, temp = tempfile.mkstemp(prefix='.tokenmiser-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            os.chmod(temp, mode)
        if safe(root, rel) != path:
            raise ValueError(f'Directory layout changed: {rel}')
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def remove_empty_directories(root, relatives):
    """Remove, deepest first, the listed directories that are empty and have no symbolic link on their path; return those removed."""
    removed = []
    for rel in sorted(relatives, key=lambda text: text.count('/'), reverse=True):
        parts = Path(rel).parts
        try:
            if not parts or any((root.joinpath(*parts[:i + 1])).is_symlink() for i in range(len(parts))):
                continue
            (root / rel).rmdir()
        except OSError:
            continue
        removed.append(rel)
    return removed


def apply(root, changes, expected_layout=None, desired_modes=None):
    expected_layout = layout(root) if expected_layout is None else expected_layout
    desired_modes = {} if desired_modes is None else desired_modes
    def check_layout():
        if layout(root) != expected_layout:
            raise ValueError('Managed directory layout changed during installation')
    check_layout()
    pending = [(p, a, b) for p, a, b in changes if a != b]
    modes = {}
    for p, old, _ in pending:
        if read(root, p) != old:
            raise ValueError(f'Concurrent change: {p}')
        modes[p] = stat.S_IMODE(safe(root, p).stat().st_mode) if old is not None else None
    attempted = []
    # Track initially absent directories, only remove if empty after rollback.
    absent = {parent for p, _, _ in pending for parent in safe(root, p).parents
              if parent != root and root in parent.parents and not parent.exists()}
    try:
        for p, old, new in pending:
            check_layout()
            if read(root, p) != old:
                raise ValueError(f'Concurrent change: {p}')
            # Register intent before the call: replace/unlink may commit and then raise.
            attempted.append((p, old, new))
            put(root, p, new, desired_modes.get(p, modes[p]))
        # Verify the entire planned state, including unchanged files, before success.
        check_layout()
        for p, _, new in changes:
            if read(root, p) != new or (p in desired_modes and new is not None and stat.S_IMODE(safe(root, p).lstat().st_mode) != desired_modes[p]):
                raise ValueError(f'Post-apply verification failed: {p}')
    except (OSError, ValueError, KeyboardInterrupt) as exc:
        failures = []
        for p, old, new in reversed(attempted):
            try:
                check_layout()
                current = read(root, p)
                if current == old:
                    continue  # operation did not commit (or already restored)
                if current != new:
                    raise ValueError('Changed after installer write')
                put(root, p, old, modes[p])
                if read(root, p) != old:
                    raise ValueError('Rollback verification failed')
            except (OSError, ValueError) as rollback:
                failures.append(f'{p}: {rollback}')
        for directory in sorted(absent, key=lambda p: len(p.parts), reverse=True):
            try:
                check_layout()
                directory.rmdir()
            except (OSError, ValueError):
                pass
        if failures:
            raise ValueError(f'{exc}; rollback incomplete: {failures}') from exc
        raise
    return len(pending)


@contextmanager
def workspace_lock(root):
    """Advisory exclusion for cooperating installers on a local POSIX filesystem."""
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError('Another installer holds the workspace lock') from exc
        yield
    finally:
        os.close(fd)


def main(argv=None):
    actual = list(sys.argv[1:] if argv is None else argv)
    if actual and actual[0] == 'routing-policy':
        from routing_policy import main as routing_main
        return routing_main(actual[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('install', 'upgrade', 'rollback', 'check', 'uninstall', 'permissions', 'list', 'add', 'remove', 'global-search', 'shell-profile'), nargs='?', default='install')
    parser.add_argument('--agents', nargs='+', choices=('all', *ROLES), help='Desired capability groups, including dependencies; omitted retains current selection or defaults to all')
    parser.add_argument('--task-tools', nargs='+', help='Exact reviewed task MCP names for Task Clerk only')
    parser.add_argument('--no-task-tools', action='store_true', help='Remove all direct Task-Clerk MCP selectors')
    parser.add_argument('--inherit-task-mcp', action='store_true', help='Restore independent host MCP and skill inheritance for Task-Clerk')
    parser.add_argument('--permission-mode', choices=('default', 'dontAsk'), help='Explicit specialist approval mode, independent of tool selection')
    servers = parser.add_mutually_exclusive_group()
    servers.add_argument('--mcp-servers', nargs='+', help='Use explicit native tools and documented named whole-server selectors for code/document roles')
    servers.add_argument('--all-mcp-servers', action='store_true', help='Opt into experimental global MCP wildcard (validate runtime)')
    parser.add_argument('--task-mcp-servers', nargs='+', help='Independent named server selection for Task-Clerk (replaces list)')
    parser.add_argument('--add-mcp-servers', nargs='+', help='Add named code-role MCP registrations without replacing existing names')
    parser.add_argument('--remove-mcp-servers', nargs='+', help='Remove named code-role MCP registrations')
    parser.add_argument('--add-task-mcp-servers', nargs='+', help='Add named Task-Clerk MCP registrations independently')
    parser.add_argument('--remove-task-mcp-servers', nargs='+', help='Remove named Task-Clerk MCP registrations independently')
    parser.add_argument('--legacy-inherit-task-mcp', action='store_true', help='Alias for --inherit-task-mcp')
    parser.add_argument('--all-task-mcp-servers', action='store_true', help='Independent experimental global MCP selector for Task-Clerk')
    parser.add_argument('--target', type=Path, help='Existing harness root; defaults to cwd outside skill/provider directories')
    parser.add_argument('--mcp-server')
    turns = parser.add_mutually_exclusive_group()
    turns.add_argument('--max-turns', type=int)
    turns.add_argument('--unlimited-turns', action='store_true', help='Omit Investigator maxTurns (no explicit cap)')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--inherit-mcp', action='store_true', help='Restore host MCP and skill inheritance for code/document roles (fresh default); --mcp-servers overrides with named selection')
    group.add_argument('--legacy-inherit-mcp', action='store_true', help='Alias for host inheritance; search needs host validation')
    group.add_argument('--native-only', action='store_true', help='Remove direct CBM from code roles; Task Clerk backend policy is independent')
    group.add_argument('--all-mcp-tools', action='store_true', help='Restore all exact default query names, retaining the registered server name')
    group.add_argument('--mcp-tools', nargs='+', choices=MCP)
    delegation = parser.add_mutually_exclusive_group()
    delegation.add_argument('--update-agents-md', dest='agents_md', action='store_true', default=None,
                            help='Manage a delegation block in AGENTS.md instead of .claude/rules')
    delegation.add_argument('--claude-rule', dest='agents_md', action='store_false',
                            help='Use the Claude-specific rule and remove an owned AGENTS.md block')
    knowledge = parser.add_mutually_exclusive_group()
    knowledge.add_argument('--knowledge', dest='knowledge', action='store_true', default=None,
                           help='Install restricted knowledge skill only for an explicitly enabled registered harness')
    knowledge.add_argument('--no-knowledge', dest='knowledge', action='store_false',
                           help='Remove owned knowledge skill files; retain global knowledge')
    parser.add_argument('--no-taskmaster', action='store_true',
                        help='Leave the taskmaster skill and command alone: no bd or Dolt download, submodule clone, skill copy, removal or command install '
                             '(TOKENMISER_NO_TASKMASTER=1 does the same)')
    parser.add_argument('--install-tools', action='store_true',
                        help='install/add only: when bd or Dolt is not on PATH, download the pinned release into ~/.local/bin '
                             'without asking (a terminal is asked first; elsewhere nothing is downloaded without this)')
    parser.add_argument('--no-git-workflow', action='store_true',
                        help='Leave the git-workflows skill alone: no submodule clone, skill copy or removal '
                             '(TOKENMISER_NO_GIT_WORKFLOW=1 does the same)')
    parser.add_argument('--install-cbm', action='store_true',
                        help='install/check only: download the pinned CBM release (network), verify its SHA-256, install it to '
                             '~/.local/bin and add it to the target .mcp.json if absent; check and --dry-run download nothing')
    parser.add_argument('--backup-dir', type=Path,
                        help='Private new directory for the recovery bundle (upgrade, or install over an older release), or existing directory for rollback')
    parser.add_argument('--ignore-hashes', action='store_true',
                        help='Upgrade only, needs --backup-dir: skip checksum comparison and overwrite edited or missing managed files; path, ownership and layout checks remain')
    parser.add_argument('--allow-global-search', action='store_true', help='With global-search only: add exact Glob/Grep to user-scope permissions.allow (does not restore omitted tools)')
    parser.add_argument('--role', choices=SHELL_ROLES)
    parser.add_argument('--profile', choices=('disabled','read-only','inherited'))
    parser.add_argument('--activate', action='store_true')
    parser.add_argument('--canary-run', type=Path)
    parser.add_argument('--ack-skill-hook', action='store_true')
    parser.add_argument('--ack-runtime-equivalence', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--version', action='version', version=RELEASE_ID)
    args = parser.parse_args(argv)
    # Some actions are rewritten to 'install' below; the skill steps follow what was asked for.
    requested_action = args.action
    try:
        if args.ignore_hashes and args.action != 'upgrade':
            raise ValueError('--ignore-hashes is valid only with the upgrade action')
        if args.ignore_hashes and args.backup_dir is None:
            raise ValueError('--ignore-hashes requires --backup-dir: the recovery bundle is the only way to get local edits back')
        if args.install_tools and args.action not in ('install', 'add'):
            raise ValueError('--install-tools is valid only with the install or add action')
        cbm_setup = None
        if args.install_cbm:
            if args.action not in ('install', 'check'):
                raise ValueError('--install-cbm is valid only with the install or check action')
            from importlib.util import module_from_spec, spec_from_file_location
            spec = spec_from_file_location('tokenmiser_cbm_setup', BASE / 'scripts/cbm_setup.py')
            cbm_setup = module_from_spec(spec)
            spec.loader.exec_module(cbm_setup)
            cbm_setup.preflight()
        if args.action == 'global-search':
            if any(v is not None and v is not False for k, v in vars(args).items()
                   if k not in ('action', 'allow_global_search', 'dry_run')):
                raise ValueError('global-search accepts only --allow-global-search and --dry-run; it is independent of harness installation')
            from importlib.util import module_from_spec, spec_from_file_location
            spec = spec_from_file_location('tokenmiser_global_search', BASE / 'scripts/global_search.py')
            search = module_from_spec(spec)
            spec.loader.exec_module(search)
            print(json.dumps(search.run(apply=args.allow_global_search, dry_run=args.dry_run), indent=2))
            return 0
        if args.action != 'shell-profile' and (args.role or args.profile or args.activate or args.canary_run or args.ack_skill_hook or args.ack_runtime_equivalence):
            raise ValueError('Shell profile options require shell-profile action')
        if args.allow_global_search:
            raise ValueError('--allow-global-search requires the separate global-search action')
        code_edits = args.add_mcp_servers is not None or args.remove_mcp_servers is not None
        task_edits = args.add_task_mcp_servers is not None or args.remove_task_mcp_servers is not None
        if (code_edits or task_edits) and args.action not in ('install', 'upgrade', 'check', 'add', 'remove'):
            raise ValueError('Incremental MCP options require install/upgrade/check/add/remove')
        if code_edits and any((args.mcp_server is not None, args.mcp_servers is not None, args.all_mcp_servers, args.inherit_mcp, args.legacy_inherit_mcp, args.native_only, args.all_mcp_tools, args.mcp_tools is not None)):
            raise ValueError('Incremental code MCP options cannot be combined with replacement/profile options')
        if task_edits and any((args.task_tools is not None, args.no_task_tools, args.inherit_task_mcp, args.task_mcp_servers is not None, args.legacy_inherit_task_mcp, args.all_task_mcp_servers)):
            raise ValueError('Incremental Task-Clerk MCP options cannot be combined with replacement/profile options')
        # An explicitly symlinked target is rejected; canonical parent aliases are resolved.
        target = args.target if args.target is not None else Path.cwd()
        if target.is_symlink():
            raise ValueError('Symlink target refused')
        root = target.resolve(strict=True)
        inside_source = root == BASE or BASE in root.parents
        if args.target is None and (inside_source or {'.agents', '.claude'} & set(root.parts)):
            raise ValueError(f'Current directory is inside a skill/provider directory: {root}; specify --target /absolute/harness-root')
        if inside_source and args.action in ('install', 'upgrade', 'rollback', 'add', 'remove'):
            raise ValueError(f'Target is inside the TokenMiser source: {root}; specify --target /absolute/harness-root')
        # Explicit targets do not make a provider subtree a harness. Keep
        # explicit inspection/uninstall available for recovery of old mistakes.
        if args.action in ('install', 'upgrade', 'rollback', 'add', 'remove') and ({'.agents', '.claude'} & (set(root.parts) | set(target.absolute().parts))):
            raise ValueError(f'Target is inside a skill/provider directory: {root}; specify --target /absolute/harness-root')
        if not root.is_dir() or root in (Path.home().resolve(), Path(root.anchor)):
            raise ValueError('Target must be an existing harness directory, not home or filesystem root')
        if args.backup_dir is not None and args.action not in ('install', 'upgrade', 'rollback'):
            raise ValueError('--backup-dir is valid only for upgrade, rollback, or an install over an older release')
        if args.action == 'rollback':
            if args.backup_dir is None or any(v is not None and v is not False for k, v in vars(args).items() if k not in ('action','target','backup_dir','dry_run')):
                raise ValueError('Rollback requires --backup-dir and accepts only target/dry-run')
        with workspace_lock(root):
            current_layout = layout(root)
            upgrading = args.action == 'upgrade'
            unverified = None
            chosen = None
            # Local import keeps a plain install independent of the upgrade code.
            # Tests and direct library callers may load install.py without adding scripts/ to sys.path.
            def upgrade_module():
                from importlib.util import module_from_spec, spec_from_file_location
                spec = spec_from_file_location('tokenmiser_upgrade', BASE / 'scripts/upgrade.py')
                module = module_from_spec(spec)
                spec.loader.exec_module(module)
                return module
            def upgrade_api():
                from types import SimpleNamespace
                return SimpleNamespace(read=read, digest=digest, STATE=STATE, BASE=BASE,
                                       PRODUCT=PRODUCT, VERSION=VERSION, RELEASE=RELEASE, ALL_FILES=ALL_FILES,
                                       AGENTS_MD=AGENTS_MD, unique=unique, reject_constant=reject_constant,
                                       safe=safe, layout=layout,
                                       conflicts=conflicts, valid_document=valid_document, reject_duplicate=reject_duplicate,
                                       RETIRED_FILES=RETIRED_FILES, check_listed=check_listed, resolve_roles=resolve_roles,
                                       validate_block_metadata=validate_block_metadata)
            if args.action not in ('upgrade', 'rollback'):
                try:
                    raw, owned = state(root)
                except OtherRelease as other:
                    # install upgrades an older installation itself; nothing else touches another release's files.
                    upgrade = upgrade_module()
                    if args.action != 'install' or upgrade.direction(other.version, VERSION) != 'older':
                        raise ValueError(upgrade.other_release(upgrade_api(), root, other.version, other.embedded, args.action)) from other
                    upgrading = True
                else:
                    if args.backup_dir is not None:
                        raise ValueError('--backup-dir applies only to an upgrade; there is no older installation here to back up')
            if upgrading or args.action == 'rollback':
                upgrade = upgrade_module()
                api = upgrade_api()
                if args.action == 'rollback':
                    changes, modes, source, created = upgrade.rollback_plan(args.backup_dir, root, BASE, api)
                    for rel, before, after in changes:
                        print(f'{"OK" if before == after else "RESTORE"}: {rel}')
                    if args.dry_run:
                        for rel in sorted(created, key=lambda text: text.count('/'), reverse=True):
                            if (root / rel).is_dir():
                                print(f'REMOVE DIRECTORY IF EMPTY: {rel}/')
                        print('Dry run: no files changed.')
                        return 0
                    count = apply(root, changes, current_layout, desired_modes=modes)
                    for rel in remove_empty_directories(root, created):
                        print(f'REMOVE: {rel}/ (empty directory the upgrade created)')
                    print(f'Rollback to {source}: {count} file(s) changed. Recovery bundle retained. Use the restored owning release.')
                    return 0
                if args.backup_dir is not None:
                    upgrade.backup_path(args.backup_dir, root, BASE)
                raw = read(root, STATE)
                chosen = upgrade.select(root, raw, api, ignore_hashes=args.ignore_hashes, requested=args.agents)
                owned, verification = chosen.owned, chosen.verification
                if owned['config'].get('shell_guard'):raise ValueError('Deactivate guarded shell before upgrade/rollback')
                unverified = {'ignore_hashes': verification == 'ignore-hashes', 'differing': [], 'old_block': None}
                lenient = {'schema': chosen.schema, 'allowed': CONFIG_KEYS,
                           'shell_roles': [r for r in SHELL_ROLES if r in selected_agent_names(owned['roles'])]}
                config, notes = upgrade.migrate(chosen.version, owned['config'], owned['roles'], VERSION, lenient)
                order = upgrade.direction(chosen.version, VERSION)
                print(f'Upgrade: {display(chosen.version)} -> {RELEASE}.')
                if verification == 'manifest':
                    print('NOTICE: every managed file matches the checksum in the installation\'s own manifest. This detects accidental edits '
                          'only: it shows the files are unchanged since installation, not that they are genuine.')
                else:
                    print('WARNING: --ignore-hashes: no checksum comparison was made. Edited or missing managed files are replaced; the recovery bundle holds the old bytes.')
                if args.backup_dir is None:
                    print('NOTICE: no recovery bundle: --backup-dir was not given, so no backup is made and this upgrade cannot be undone with rollback.')
                if order == 'newer':
                    print(f'NOTICE: this is a downgrade: installed {display(chosen.version)} is newer than {RELEASE}.')
                elif order == 'same':
                    print(f'NOTICE: installed version is already {RELEASE}.')
                elif order is None:
                    print(f'NOTICE: {display(chosen.version)} and {RELEASE} cannot be ordered, so this is not described as an upgrade or a downgrade.')
                for note in notes:
                    print('NOTICE: ' + note)
                print('NOTICE: Existing MCP selections are preserved. To adopt broad defaults explicitly, pass --inherit-mcp --inherit-task-mcp (for installed Task-Clerk).')
                # Reuse exactly the normal install configuration and plan machinery.
                args.action = 'install'
            else:
                config = dict(owned['config']) if owned else {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(MCP), 'inherit_mcp': True, 'legacy_inherit': True}
            if args.action == 'shell-profile':
                if not owned or not args.role or not args.profile:
                    raise ValueError('shell-profile requires an installed role and --role/--profile')
                if args.role not in selected_agent_names(owned['roles']):
                    raise ValueError('Shell profile role is not installed')
                if any(v is not None and v is not False for k,v in vars(args).items() if k not in ('action','target','role','profile','activate','dry_run','canary_run','ack_skill_hook','ack_runtime_equivalence')):
                    raise ValueError('shell-profile accepts only role/profile/activate/target/dry-run')
                config['shell_profiles'] = {**config.get('shell_profiles', {}),args.role:args.profile}
                if args.profile == 'read-only' and args.role not in GUARD_ROLES:
                    raise ValueError('Role supports inherited or disabled shell only')
                if args.activate:
                    if args.profile!='read-only' or not args.canary_run or not args.ack_skill_hook or not args.ack_runtime_equivalence:
                        raise ValueError('Guard activation requires read-only, verified CLI canary run and both explicit acknowledgements')
                    from importlib.util import module_from_spec, spec_from_file_location
                    spec=spec_from_file_location('tm_guard_activation',BASE/'scripts/readonly_activation.py');activation=module_from_spec(spec);spec.loader.exec_module(activation)
                    prior=config.get('shell_guard',{})
                    binding=activation.verify(args.canary_run,root,BASE,sorted(set(prior.get('roles',[]))|{args.role}))
                    config['shell_guard']={**binding,'roles':sorted(set(prior.get('roles',[]))|{args.role}),
                        'created_settings':prior.get('created_settings',read(root,GUARD_SETTINGS) is None)}
                elif args.canary_run or args.ack_skill_hook or args.ack_runtime_equivalence:
                    raise ValueError('Canary options require --activate')
                elif config.get('shell_guard') and args.role in config['shell_guard']['roles']:
                    config['shell_guard']={**config['shell_guard'],'roles':[r for r in config['shell_guard']['roles'] if r!=args.role]}
                    if not config['shell_guard']['roles']:config.pop('shell_guard')
                validate(config)
                print('Shell profile: '+json.dumps(shell_profile(args.role+'.md',config)))
                args.action='install'
            new_options = any((args.permission_mode is not None, args.mcp_servers is not None, args.all_mcp_servers,
                               args.legacy_inherit_mcp, args.inherit_task_mcp, args.task_mcp_servers is not None, args.legacy_inherit_task_mcp, args.all_task_mcp_servers))
            if new_options and args.action not in ('install', 'check', 'add', 'remove'):
                raise ValueError('Capability options are valid only for install/check/add/remove')
            if args.action == 'list':
                if any((args.agents is not None, args.agents_md is not None, args.dry_run, args.mcp_server is not None, args.max_turns is not None, args.unlimited_turns, args.inherit_mcp, args.native_only, args.all_mcp_tools, args.mcp_tools is not None, args.task_tools is not None, args.no_task_tools, args.knowledge is not None)):
                    raise ValueError('List accepts only target')
                inventory = []
                if owned:
                    for path, expected_hash in sorted(owned['files'].items()):
                        physical_path = next((physical + path[len(logical):]
                                              for logical, physical in current_layout.items()
                                              if path.startswith(logical + '/')), path)
                        inventory.append({'logical': path, 'physical': physical_path,
                                          'expected_sha256': expected_hash})
                print(json.dumps({'installed': owned_roles(owned) or [], 'available': list(ROLES),
                                  'dependencies': DEPENDENCIES,
                                  'definitions': selected_agent_names(owned['roles']) if owned else [],
                                  'task_tools': config.get('task_tools', []),
                                  'mcp_access': mcp_selection(ENGINEER, config)['mode'],
                                  'task_mcp_access': mcp_selection(TASK_CLERK, config)['mode'] if owned and 'task-clerk' in owned['roles'] else 'not-installed',
                                  'task_mcp_mode': mcp_selection(TASK_CLERK, config)['mode'] if owned and 'task-clerk' in owned['roles'] else 'not-installed',
                                  'task_mcp_servers': config.get('task_mcp_servers', []),
                                  'native_policy': 'host-inherited-for-code-roles' if config.get('legacy_inherit') and config.get('inherit_mcp') else 'explicit',
                                  'code_mcp_selection': mcp_selection(ENGINEER, config),
                                  'task_mcp_selection': mcp_selection(TASK_CLERK, config) if owned and 'task-clerk' in owned['roles'] else None,
                                  'permission_mode': config.get('permission_mode', 'default'),
                                  'shell_profiles': {r:shell_profile(r+'.md',config) for r in SHELL_ROLES},
                                  'inherited_server_selectors': config.get('mcp_servers'),
                                  'target': str(root), 'manifest': STATE, 'owned_files': inventory,
                                  'owns_agents_md_block': bool(owned and owned.get('agents_md') is not None),
                                  'status': 'owned manifest only; run check for file integrity'}, indent=2))
                return 0
            if args.action in ('add', 'remove'):
                if not args.agents:
                    raise ValueError('Specify capability groups with --agents')
                requested = resolve_roles(args.agents)
                current = owned_roles(owned) or []
                if args.action == 'add':
                    args.agents = [r for r in ROLES if r in set(current) | set(requested)]
                else:
                    if not owned or 'all' in args.agents or not set(args.agents) <= set(current):
                        raise ValueError('Remove requires installed groups; use uninstall for all')
                    remaining = [r for r in current if r not in args.agents]
                    if not remaining or set(resolve_roles(remaining)) & set(args.agents):
                        raise ValueError('Removal would remove a required dependency or last group; explicitly remove dependants or uninstall')
                    args.agents = remaining
                args.action = 'install'
            if args.agents is not None and args.action not in ('install', 'check'):
                raise ValueError('Agent selection is only valid for install or check')
            roles = resolve_roles(args.agents if args.agents is not None else owned_roles(owned))
            if args.agents_md is not None and args.action not in ('install', 'check'):
                raise ValueError('Delegation location options are only valid for install or check')
            if args.action == 'check' and args.dry_run:
                raise ValueError('Check does not accept dry-run')
            if args.action == 'permissions' and (args.max_turns is not None or args.unlimited_turns or args.dry_run):
                raise ValueError('Permissions does not accept turn limits or dry-run')
            if args.action == 'uninstall' and any((args.mcp_server is not None, args.max_turns is not None, args.unlimited_turns, args.inherit_mcp, args.native_only, args.all_mcp_tools, args.mcp_tools is not None, args.task_tools is not None, args.no_task_tools)):
                raise ValueError('Uninstall does not accept configuration overrides')
            if owned and 'task-clerk' in owned['roles'] and 'task_tools' not in config and 'task_mcp_mode' not in config:
                if config.get('legacy_inherit'):
                    config['task_mcp_mode'] = 'legacy'
                elif config.get('global_mcp'):
                    config['task_mcp_mode'] = 'global'
                else:
                    config['task_mcp_mode'] = 'named'
                    config['task_mcp_servers'] = list(config.get('task_mcp_servers', config.get('mcp_servers', [config['server']])))
            if args.mcp_server is not None:
                config['server'] = args.mcp_server
            if args.max_turns is not None:
                config['turns'] = args.max_turns
            elif args.unlimited_turns:
                config['turns'] = None
            if args.inherit_mcp or args.legacy_inherit_mcp:
                config['inherit_mcp'] = True
                config.pop('global_mcp', None)
                config.pop('mcp_servers', None)
                config['legacy_inherit'] = True
            elif args.native_only or args.all_mcp_tools or args.mcp_tools is not None:
                config['inherit_mcp'] = False
                # Drop dormant profile selectors: explicit selection is not host inheritance.
                for field in ('legacy_inherit', 'global_mcp', 'mcp_servers'):
                    config.pop(field, None)
            if args.mcp_servers is not None and (args.native_only or args.all_mcp_tools or args.mcp_tools is not None or args.legacy_inherit_mcp):
                raise ValueError('Named code MCP servers require inherited code MCP selection')
            if args.mcp_servers is not None:
                config['mcp_servers'] = args.mcp_servers
                config.pop('global_mcp', None)
                config.pop('legacy_inherit', None)
                config['inherit_mcp'] = True
            elif args.all_mcp_servers:
                if args.native_only or args.all_mcp_tools or args.mcp_tools is not None or args.legacy_inherit_mcp:
                    raise ValueError('Global MCP selector requires explicit native tools and inherited code MCP selection')
                config.pop('mcp_servers', None)
                config.pop('legacy_inherit', None)
                config['global_mcp'] = True
                config['inherit_mcp'] = True
            if args.permission_mode is not None:
                config['permission_mode'] = args.permission_mode
            if args.native_only:
                config['tools'] = []
            elif args.all_mcp_tools:
                config['tools'] = list(MCP)
            elif args.mcp_tools is not None:
                config['tools'] = args.mcp_tools
            if code_edits:
                edit_named_servers(config, False, args.add_mcp_servers, args.remove_mcp_servers)
            task_options = (args.task_tools is not None, args.no_task_tools, args.inherit_task_mcp,
                            args.task_mcp_servers is not None, args.legacy_inherit_task_mcp, args.all_task_mcp_servers)
            if sum(task_options) > 1:
                raise ValueError('Task MCP options are mutually exclusive')
            if any(task_options):
                if args.action not in ('install', 'check', 'permissions'):
                    raise ValueError('Invalid task tool options')
                if args.action != 'permissions' and 'task-clerk' not in roles:
                    raise ValueError('Select Task Clerk before configuring task tools')
                for field in ('task_tools', 'task_mcp_servers', 'task_mcp_mode'):
                    config.pop(field, None)
                if args.task_tools is not None or args.no_task_tools:
                    config['task_tools'] = [] if args.no_task_tools else args.task_tools
                elif args.inherit_task_mcp or args.legacy_inherit_task_mcp:
                    config['task_mcp_mode'] = 'legacy'
                elif args.all_task_mcp_servers:
                    config['task_mcp_mode'] = 'global'
                else:
                    config['task_mcp_mode'] = 'named'
                    config['task_mcp_servers'] = list(args.task_mcp_servers if args.task_mcp_servers is not None else config.get('mcp_servers', [config['server']]))
            if args.action in ('install', 'check'):
                if 'task-clerk' not in roles:
                    for field in ('task_tools', 'task_mcp_servers', 'task_mcp_mode'):
                        config.pop(field, None)
                elif 'task_tools' not in config and 'task_mcp_mode' not in config:
                    # Host pool inheritance does not guess backend names. Independent from code selection.
                    config['task_mcp_mode'] = 'legacy'
                    if upgrading and 'task-clerk' not in owned['roles']:
                        print("NOTICE: this upgrade adds Task-Clerk to a configuration that records no task settings, so Task-Clerk inherits the host's MCP tools "
                              'without a server allowlist. To restrict it, pass --task-mcp-servers NAME, --task-tools TOOL or --no-task-tools.')
                if task_edits:
                    if 'task-clerk' not in roles:
                        raise ValueError('Select Task Clerk before configuring task tools')
                    edit_named_servers(config, True, args.add_task_mcp_servers, args.remove_task_mcp_servers)
            if args.knowledge is not None:
                if args.action not in ('install','check'):
                    raise ValueError('Knowledge installation options are valid only for install/check')
                if args.knowledge: config['knowledge'] = True
                else: config.pop('knowledge', None)
            if args.action == 'install' and config.get('knowledge') and not (upgrading and owned['config'].get('knowledge') and args.knowledge is None):
                # Stdlib-only on default install. Explicit opt-in reads, never creates,
                # the separate global metadata store; native validation is optional at runtime.
                import warnings

                from knowledge import roots
                from knowledge_native import available
                from knowledge_registry import OperatorStore
                from knowledge_state import KnowledgePermissionWarning, warn_umask
                try:
                    with warnings.catch_warnings(record=True) as notices:
                        warnings.simplefilter('always', KnowledgePermissionWarning)
                        warn_umask()
                        policy = OperatorStore(roots()).status(str(root))
                except (OSError, ValueError) as exc:
                    raise ValueError(f'Knowledge prerequisite check failed for target {root}: {exc}; inspect knowledge.py status --harness with this exact target') from exc
                finally:
                    for notice in notices:
                        if isinstance(notice.message, KnowledgePermissionWarning):
                            print(f'WARNING [{notice.message.code}]: {notice.message}', file=sys.stderr)
                        else:
                            warnings.showwarning(notice.message, notice.category, notice.filename, notice.lineno)
                if not policy.get('metadata_enabled') or not policy.get('registry_ready') or policy.get('pending_registry') or not available():
                    raise ValueError(f'Knowledge prerequisites not met for target {root}: enabled registered harness, consistent registry/catalogue and local validator dependencies required; inspect knowledge.py status --harness with this exact target, or use --no-knowledge to remove owned references')
                if 'documentarian' not in roles:
                    print('Knowledge: Documentarian not selected; substantive curation remains pending.')
            validate(config)
            guard=config.get('shell_guard')
            if guard and args.action!='uninstall':
                if guard['project']!=str(root) or guard['scripts']!=str(BASE/'scripts') or not set(guard['roles'])<=set(selected_agent_names(roles)):
                    raise ValueError('Shell guard binding drift; deactivate using shell-profile before changes')
                if guard['identity']!=guard_identity(BASE/'scripts'):
                    raise ValueError('Shell guard scripts changed; deactivate and requalify')
            if args.action == 'permissions':
                # Never recommend session-wide task mutation approvals or wildcard grants.
                print(json.dumps({'permissions': {'allow': [] if config.get('inherit_mcp') else names(config)}}, indent=2))
                return 0
            changes = plan(root, args.action, config, raw, owned, args.agents_md, roles, unverified=unverified)
            if unverified is not None and unverified['old_block'] is not None and not args.ignore_hashes:
                if chosen.version == VERSION:
                    raise ValueError(f'The managed block in {AGENTS_MD} differs from what {RELEASE} renders, so it was edited; nothing was changed. '
                                     'Restore it, or overwrite it with --ignore-hashes and --backup-dir: '
                                     + upgrade.command(api, root, 'upgrade', '--ignore-hashes', '--backup-dir', '/absolute/new-directory'))
                if args.backup_dir is None:
                    raise ValueError(f'The managed block in {AGENTS_MD} differs from what this release renders, and the manifest does not record what '
                                     f'{display(chosen.version)} wrote, so it cannot be told whether it was edited; --backup-dir is required')
            if upgrading and not args.ignore_hashes:
                planned_before = {rel: before for rel, before, _ in changes}
                for rel, expected in owned['files'].items():
                    before = planned_before.get(rel)
                    if before is None or digest(before) != expected:
                        raise ValueError(f'Predecessor changed during upgrade planning: {rel}')
            if unverified is not None:
                for p, kind in unverified['differing']:
                    print(f'IGNORED HASH: {p} ({kind}); {"local edits are overwritten" if kind == "modified" else "the file is recreated"}, old bytes kept in the recovery bundle')
                if unverified['old_block'] is not None:
                    edited = ('it was edited' if chosen.version == VERSION
                              else 'it cannot be told whether it was edited or only written by another release')
                    print(f'Existing AGENTS.md block, replaced as a whole (also kept in the recovery bundle); it differs from this release\'s, and {edited}:')
                    print(display(unverified['old_block'].decode('utf-8', 'replace')).rstrip('\n'))
            for p, old, new in changes:
                print(f'{"OK" if old == new else "REMOVE" if new is None else "CREATE" if old is None else "UPDATE"}: {p}')
            print(f'Target: {root}')
            if args.action != 'uninstall':
                print('Agent groups: ' + ', '.join(roles))
                if args.agents is not None and args.agents != ['all']:
                    added = [r for r in roles if r not in args.agents]
                    if added:
                        print('Required dependencies added: ' + ', '.join(added))
                print('Agent definitions: ' + ', '.join(selected_agent_names(roles)))
                if config.get('knowledge'): print('Knowledge: restricted references only; no automatic capture or permissions granted.')
                print('MCP access: ' + ('host-inherited pool (all available MCP and skills)' if config.get('legacy_inherit') and config.get('inherit_mcp') else 'named or explicitly experimental selectors; no automatic permission grants' if config.get('inherit_mcp') else 'explicit query selection'))
                if 'task-clerk' in roles:
                    selection = mcp_selection(TASK_CLERK, config)
                    print('Task MCP access: ' + selection['mode'] + ('; selectors: ' + ', '.join(selection['selectors']) if selection['selectors'] else ''))
                    for warning in (task_mcp_warning(config), task_shell_warning(config, roles)):
                        if warning:
                            print('NOTICE: ' + warning)
                print('Permission mode: ' + config.get('permission_mode', 'default') + ' (requested only)')
                if (config.get('legacy_inherit') and config.get('inherit_mcp')) or config.get('task_mcp_mode') == 'legacy':
                    print('WARNING: host inheritance does not guarantee Glob/Grep. On Linux/macOS/WSL, operator may launch Claude with --allowedTools Glob,Grep (preapproves search), or choose explicit named profiles. Optional global approval: global-search --allow-global-search --dry-run (does not restore omitted tools). Validate actual tools; no settings changed.')
                if (config.get('global_mcp') and config.get('inherit_mcp')) or config.get('task_mcp_mode') == 'global':
                    print('WARNING: experimental global MCP wildcard requires target-client validation; see docs/capability-validation.md.')
                if 'mcp_servers' not in config and config.get('inherit_mcp') and not config.get('legacy_inherit') and not config.get('global_mcp'):
                    print('NOTICE: code/document MCP selection uses the configured CBM registration only; list actual additional code servers with --mcp-servers.')
                use_agents_md = bool(owned and owned.get('agents_md') is not None) if args.agents_md is None else args.agents_md
                print(f'Delegation: {AGENTS_MD if use_agents_md else RULE}')
                if use_agents_md:
                    print('Verify AGENTS.md is loaded by your Claude session and nested agents; no CLAUDE.md changes made.')
            for logical, physical in current_layout.items():
                if logical != physical:
                    print(f'ALIAS: {logical} -> {physical} (shared with other consumers)')
                    if args.action != 'check' and any(p.startswith(logical + '/') and old != new for p, old, new in changes):
                        print(f'WARNING: planned changes affect shared physical directory {root / physical}; other harnesses and nested Git repositories/submodules may see these changes. Review their Git status and the ownership manifest; uninstall or --no-knowledge removes only applicable owned files.', file=sys.stderr)
            def skill_step(module):
                """Load a skill set-up module; return it, its file operations and the counts of files they changed."""
                from importlib.util import module_from_spec, spec_from_file_location
                from types import SimpleNamespace
                spec = spec_from_file_location('tokenmiser_' + module, BASE / f'scripts/{module}.py')
                loaded = module_from_spec(spec)
                spec.loader.exec_module(loaded)
                written = []

                def counted(*change):
                    written.append(apply(*change))
                api = SimpleNamespace(read=read, safe=safe, apply=counted, digest=digest, unique=unique, display=display,
                                      reject_constant=reject_constant, remove_empty_directories=remove_empty_directories)
                return loaded, api, written

            tool_paths = []    # bd and dolt the taskmaster step installed outside the target
            tool_answer = None    # whether to download bd and dolt, settled before anything is written

            def taskmaster_skipped():
                return args.no_taskmaster or os.environ.get('TOKENMISER_NO_TASKMASTER') == '1'

            def taskmaster_unchanged():
                # add and remove of other groups leave it alone: only newly selecting or deselecting Task-Clerk counts.
                return requested_action in ('add', 'remove') and 'task-clerk' in roles and 'task-clerk' in (owned_roles(owned) or [])

            def taskmaster_step():
                """The Task-Clerk group's taskmaster skill and command.

                Return (status, its installer's exit status or None, files of the target changed).
                """
                selected = 'task-clerk' in roles
                if requested_action == 'shell-profile' or taskmaster_unchanged():
                    return 'ok', None, 0
                if taskmaster_skipped():
                    if selected:
                        print('Taskmaster: skill and command step skipped (--no-taskmaster or TOKENMISER_NO_TASKMASTER).')
                    return 'ok', None, 0
                if requested_action == 'upgrade':
                    if selected:
                        print('NOTICE: upgrade does not set up the taskmaster skill or command; run install to add or refresh them.')
                    return 'ok', None, 0
                taskmaster, api, written = skill_step('taskmaster_setup')
                status, code = taskmaster.run(api, BASE, root, args.action, args.dry_run, selected, current_layout, tool_paths,
                                              tool_answer)
                return status, code, sum(written)

            def git_workflow_step():
                """The git-workflows skill, which no agent group selects. Return (status, files of the target changed)."""
                # add and remove change the groups of an existing installation; an add that creates one is an install.
                if requested_action == 'shell-profile' or (requested_action in ('add', 'remove') and owned):
                    return 'ok', 0
                if args.no_git_workflow or os.environ.get('TOKENMISER_NO_GIT_WORKFLOW') == '1':
                    print('Git workflow: the git-workflows skill is left alone (--no-git-workflow or TOKENMISER_NO_GIT_WORKFLOW).')
                    return 'ok', 0
                if requested_action == 'upgrade':
                    print('NOTICE: upgrade does not set up the git-workflows skill; run install to add or refresh it.')
                    return 'ok', 0
                git_workflow, api, written = skill_step('git_workflow_setup')
                status = git_workflow.run(api, BASE, root, args.action, args.dry_run, current_layout)
                return status, sum(written)

            def cbm_step():
                """The opt-in CBM executable and .mcp.json entry.

                Return (True when nothing is unfinished, files of the target changed, paths written outside it).
                """
                if cbm_setup is None:
                    return True, 0, []
                from types import SimpleNamespace
                api = SimpleNamespace(read=read, apply=apply, unique=unique, display=display, reject_constant=reject_constant)
                return cbm_setup.run(api, root, args.action, args.dry_run, config['server'], current_layout)

            # Ask about bd and dolt now, while nothing has been written, and only where the taskmaster step installs.
            if (requested_action in ('install', 'add') and 'task-clerk' in roles and not taskmaster_skipped()
                    and not taskmaster_unchanged()):
                taskmaster, api_tools, _ = skill_step('taskmaster_setup')
                try:
                    tool_answer = taskmaster.offer(api_tools, BASE, args.dry_run, args.install_tools)
                except KeyboardInterrupt:
                    print('\nInterrupted; nothing was changed.', file=sys.stderr)
                    return 130
            if args.action == 'check':
                print('Static file check only; runtime behaviour is not verified.')
                status = taskmaster_step()[0]
                git_status = git_workflow_step()[0]
                cbm_ready = cbm_step()[0]
                return int(any(a != b for _, a, b in changes) or status != 'ok' or git_status != 'ok' or not cbm_ready)
            if args.dry_run:
                if args.backup_dir is not None:
                    print(f'Recovery bundle will be created at {args.backup_dir} before writes.')
                taskmaster_step()
                git_workflow_step()
                cbm_ready = cbm_step()[0]
                print('Dry run: no files changed.')
                return int(not cbm_ready)
            if upgrading and args.backup_dir is not None:
                modes = upgrade.create_backup(args.backup_dir, root, BASE, api, chosen.version, changes, chosen.verification)
                print(f'Private recovery bundle saved: {args.backup_dir}')
                count = apply(root, changes, current_layout, desired_modes=modes)
            else:
                count = apply(root, changes, current_layout)
            status, installer_exit, skill_count = taskmaster_step()
            count += skill_count
            git_status, git_count = git_workflow_step()
            count += git_count
            # Before the summary, which has to cover what this step writes.
            cbm_ready, cbm_count, cbm_paths = cbm_step()
            count += cbm_count
            wrote = ' '.join(f'Outside the target, {who} {display(", ".join(paths))}.'
                             for who, paths in (('the taskmaster step installed', tool_paths), ('--install-cbm wrote', cbm_paths))
                             if paths)
            if installer_exit is None:
                outside = wrote or 'Global files untouched.'
            elif installer_exit == 0:
                outside = (f"Global files were changed by taskmaster's own installer. {wrote}" if wrote else
                           "Global files were changed only by taskmaster's own installer.")
            else:    # it may have refused without writing anything
                ran = "taskmaster's installer ran" if wrote else "Outside the target only taskmaster's installer ran"
                outside = (f'{wrote} {ran}; it exited {installer_exit}, so see its messages for what, if anything, '
                           'it changed.').lstrip()
            # Flushed so that, piped, the warnings on stderr below follow the lines on stdout they refer to.
            print(f'{"upgrade" if requested_action == "upgrade" else args.action}: {count} file(s) changed. {outside} Restart harness session.',
                  flush=True)
            if status != 'ok':
                # Exit status stays 0: TokenMiser itself is installed, and a host without access to taskmaster is supported.
                if args.action == 'uninstall' or 'task-clerk' not in roles:
                    print('WARNING: the taskmaster skill copy was not removed (see the Taskmaster lines above).', file=sys.stderr)
                else:
                    print('WARNING: the taskmaster step is incomplete (see the Taskmaster lines above). Task-Clerk\'s default backend '
                          'needs the taskmaster skill and command; unless you provide both yourself, fix this and run install again.',
                          file=sys.stderr)
            if git_status != 'ok':
                if args.action == 'uninstall':
                    print('WARNING: the git-workflows skill copy was not removed (see the Git workflow lines above).', file=sys.stderr)
                else:
                    print('WARNING: the git-workflows step is incomplete (see the Git workflow lines above). Fix the cause and run '
                          'install again, or pass --no-git-workflow.', file=sys.stderr)
            if not cbm_ready:
                print('WARNING: TokenMiser is installed, but the CBM step is incomplete (see the CBM lines above). Fix the cause '
                      'and run install --install-cbm again.', file=sys.stderr)
                return 1
            return 0
    except KeyboardInterrupt:
        print('ERROR: interrupted; inspect installation state', file=sys.stderr)
        return 130
    except (OSError, ValueError, UnicodeError, RecursionError, TypeError, KeyError) as exc:
        print(f'ERROR: {display(str(exc))}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
