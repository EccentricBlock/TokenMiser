#!/usr/bin/env python3
"""Narrow direct-shell policy; hook decisions never grant host permission."""
import argparse
import hashlib
import os
from pathlib import Path
import shlex
import signal
import sys

HERE=Path(__file__).resolve().parent
# Isolated Python still writes local import caches unless explicitly disabled.
sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE))
from readonly_shell import parse, strict_json

ROLES={'investigator','reviewer','reviewer-advanced','documentarian','task-clerk'}
PLANNING={'coordinator','create-plan','build-plan'}
# Roles whose Bash is the host's own (this guard never confines it). The planning roles never run IDE code.
OTHER={'engineer','engineer-advanced','diagnostics','diagnostics-advanced'}|PLANNING
NOTEBOOK='mcp__ide__executeCode'
POLICY_VERSION='1.6-Beta1'


def command_args(command,helper):
    if not isinstance(command,str) or len(command)>16384 or any(ord(c)<32 or ord(c)==127 or 0xd800<=ord(c)<=0xdfff for c in command):
        raise ValueError('invalid command')
    argv=shlex.split(command,posix=True)
    # Only canonical literal quoting (shlex.join) is accepted. No expansions,
    # operators, environment assignments or any arbitrary shell grammar.
    if shlex.join(argv)!=command or argv[:3]!=['/usr/bin/python3','-I',str(helper)]:
        raise ValueError('wrapper required')
    try: return parse(argv[3:])
    except SystemExit as exc: raise ValueError('invalid wrapper arguments') from exc


def decision(event,project,profile='read-only',role=None,helper=None):
    if not isinstance(event,dict):return 'deny','invalid_event','unknown'
    kind=event.get('hook_event_name'); raw=event.get('agent_type'); actor=raw.lower() if isinstance(raw,str) else None
    # Only exact managed role labels (case-insensitive as renderer uses Title Case).
    if actor not in ROLES|OTHER:actor=None
    if role is not None and (role not in ROLES or (raw is not None and actor!=role)):
        return 'deny','actor_conflict','unknown'
    if role is not None:actor=role # role-local hook is a separate source of scope
    if kind=='PreSkillShellCommand':
        if actor in OTHER or actor in ROLES and profile=='inherited':return 'defer','unaffected_actor','skill.injection'
        return 'deny','skill_shell_not_authorised' if actor else 'unknown_actor','skill.injection'
    if kind!='PreToolUse':return 'deny','invalid_event','unknown'
    tool=event.get('tool_name')
    if tool==NOTEBOOK:
        return ('deny','ide_execution_not_authorised','ide.execution') if actor in ROLES|PLANNING or not actor else ('defer','unaffected_actor','ide.execution')
    if tool!='Bash':return 'deny','unexpected_tool','unknown'
    if actor in OTHER or actor in ROLES and profile=='inherited':return 'defer','unaffected_actor','shell'
    if actor not in ('investigator','reviewer','reviewer-advanced') or profile!='read-only':return 'deny','shell_disabled','shell'
    inp=event.get('tool_input')
    if not isinstance(inp,dict) or set(inp)-{'command','description','timeout','run_in_background','dangerouslyDisableSandbox'}:
        return 'deny','invalid_tool_input','shell'
    if any(type(inp[k]) is not bool or inp[k] for k in ('run_in_background','dangerouslyDisableSandbox') if k in inp):return 'deny','unsafe_execution_option','shell'
    if 'timeout' in inp and (type(inp['timeout']) is not int or not 1<=inp['timeout']<=120000):return 'deny','invalid_tool_input','shell'
    if 'description' in inp and not isinstance(inp['description'],str):return 'deny','invalid_tool_input','shell'
    cwd=event.get('cwd')
    if not isinstance(cwd,str) or cwd!=str(project) or project.resolve()!=project:return 'deny','root_not_admitted','shell'
    try:a=command_args(inp.get('command'),helper or HERE/'readonly_shell.py')
    except (ValueError,TypeError,RecursionError):return 'deny','wrapper_required','shell'
    return 'defer','validated_operation','shell.'+a['op']


def deployment_binding(project, role, profile):
    """Recheck local owned policy before native hook admission (not a same-UID sandbox)."""
    import install
    _,owned=install.state(project)
    if not owned:raise ValueError('guard ownership missing')
    config=owned['config']; binding=config.get('shell_guard')
    if (not binding or binding['project']!=str(project) or binding['scripts']!=str(HERE)
        or binding['identity']!=install.guard_identity(HERE)):
        raise ValueError('guard binding drift')
    if role is not None:
        if role not in binding['roles'] or profile!='read-only':raise ValueError('guard role drift')
        rel='.claude/agents/'+role+'.md'
        raw=install.read(project,rel)
        if raw is None or install.digest(raw)!=owned['files'].get(rel):raise ValueError('guard definition drift')
    elif profile!='read-only':
        raise ValueError('guard profile drift')
    # Verify the separately owned project skill hook has not disappeared or changed.
    install.guard_settings_change(project,config,config)
    return owned


def record(event,project,role,profile,result):
    """Best effort only. Existing recorder state; no external I/O, no setup."""
    # Bound the entire optional synchronous path, including imports and lock.
    def expired(*_):raise TimeoutError('recorder budget')
    previous=signal.signal(signal.SIGALRM,expired)
    signal.setitimer(signal.ITIMER_REAL,.05)
    try:
        import recorder as R
        import observability as O
        base=R.project_state(project)
        c=R.config(base) if base.exists() else None
        if not c or c['mode']=='off':return
        with R.locked(project,create=False,timeout=0) as base:
            c=R.config(base)
            if not c or c['mode']=='off':return
            O.capture_policy(c,R,event,role,profile,result,POLICY_VERSION)
    except Exception:
        pass # deliberately does not change decision; missing metadata is not proof
    finally:
        signal.setitimer(signal.ITIMER_REAL,0); signal.signal(signal.SIGALRM,previous)


def main():
    p=argparse.ArgumentParser(allow_abbrev=False);p.add_argument('--project',required=True,type=Path);p.add_argument('--role',choices=sorted(ROLES));p.add_argument('--profile',choices=('disabled','read-only','inherited'),default='read-only');a=p.parse_args()
    try:
        raw=sys.stdin.buffer.read(65537)
        if len(raw)>65536:raise ValueError('input bound')
        event=strict_json(raw)
        if not a.project.is_absolute() or a.project.resolve()!=a.project:raise ValueError('unsafe project')
        owned=deployment_binding(a.project,a.role,a.profile)
        config=owned['config']
        profile=a.profile
        if a.role is None and isinstance(event,dict) and isinstance(event.get('agent_type'),str):
            import install
            actor=event['agent_type'].lower()
            if actor in ROLES|OTHER:
                rel='.claude/agents/'+actor+'.md'
                # A managed role label alone is not proof of an admitted local definition.
                raw=install.read(a.project,rel)
                if raw is None or install.digest(raw)!=owned['files'].get(rel):
                    raise ValueError('skill actor definition unavailable or changed')
                if actor in install.SHELL_ROLES:
                    profile=install.shell_profile(actor+'.md',config)['effective']
        result=decision(event,a.project,profile,a.role)
    except (ValueError,OSError,TypeError,RecursionError,UnicodeError,KeyError,ImportError):
        print('TokenMiser policy: invalid event.',file=sys.stderr);return 2
    if isinstance(event,dict):
        try:record(event,a.project,a.role,profile,result)
        except Exception:pass  # optional logging is never an execution precondition
    if result[0]=='deny':print('TokenMiser policy: '+result[1],file=sys.stderr);return 2
    return 0

if __name__=='__main__':sys.exit(main())
