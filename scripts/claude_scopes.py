"""Bounded, passive Claude registration and approval inventory.

No client launch, environment expansion, trust decisions or credential output.
Managed/plugin/connector discovery and installed-version validation remain separate.
"""
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat

from cbm_state import checked, read
from cbm_protocol import strict_json

NAME = re.compile(r'[A-Za-z0-9_-]{1,128}\Z', re.ASCII)
CBM = 'codebase-memory-mcp'


def object_file(path):
    raw = read(path)
    if raw is None:
        return {}, None, None
    obj = strict_json(raw)
    if not isinstance(obj, dict):
        raise ValueError('configuration object required')
    st = path.lstat()
    return obj, raw, stat.S_IMODE(st.st_mode)


def mapping(value):
    if not isinstance(value, dict):
        raise ValueError('registration map required')
    if len(value) > 1024 or any(not NAME.fullmatch(k) or not isinstance(v, dict) for k,v in value.items()):
        raise ValueError('invalid registration entries')
    return value


def paths(root, home, config_dir=None):
    root, home = checked(root), checked(home)
    cfg = checked(config_dir or home/'.claude')
    # Explicit alternative config location is not guessed: Claude versions
    # differ. Inspect both possible locations passively, refuse mutation when
    # alternative locations are in play until the operator verifies the version.
    standard = home/'.claude.json'
    alternative = cfg/'.claude.json'
    result = {'user-local': standard, 'project':root/'.mcp.json',
              'user-settings':cfg/'settings.json','project-settings':root/'.claude/settings.json',
              'local-settings':root/'.claude/settings.local.json'}
    if config_dir and alternative != standard:
        result['alternative-user-local'] = alternative
    return result


def load_scope(root, home, config_dir=None):
    locations = paths(root,home,config_dir)
    docs = {key: object_file(path) for key,path in locations.items()}
    user = docs['user-local'][0]
    projects = user.get('projects', {})
    if not isinstance(projects, dict): raise ValueError('invalid project map')
    local = projects.get(str(root),{})
    if not isinstance(local,dict): raise ValueError('invalid local project')
    registrations = {'local':mapping(local.get('mcpServers',{})),
                     'project':mapping(docs['project'][0].get('mcpServers',{})),
                     'user':mapping(user.get('mcpServers',{}))}
    aliases=[]
    # Detect physical aliases, never infer effective local selection from them.
    if len(projects)>4096: raise ValueError("project inventory exceeds bound")
    for key in projects:
        if not isinstance(key,str) or len(key)>4096: raise ValueError('invalid project key')
        if key != str(root) and key.startswith('/'):
            try:
                if Path(key).resolve()==root: aliases.append('alias-local-registration')
            except (OSError,RuntimeError): pass
    return locations,docs,registrations,aliases


def command_identity(entry, path_env=None):
    if not isinstance(entry,dict) or entry.get('type','stdio')!='stdio': return None
    env=entry.get('env',{})
    if not isinstance(env,dict) or 'PATH' in env or any(k in env for k in ('HOME','LD_PRELOAD','LD_LIBRARY_PATH','DYLD_INSERT_LIBRARIES','BASH_ENV','ENV','PYTHONPATH','NODE_OPTIONS')): return None
    command=entry.get('command')
    if not isinstance(command,str) or not command or '$' in command or any(ord(c)<32 for c in command): return None
    if '/' in command and not Path(command).is_absolute(): return None
    if not Path(command).is_absolute():
        actual_path=path_env if path_env is not None else os.environ.get('PATH',os.defpath)
        if any(not Path(p).is_absolute() for p in actual_path.split(os.pathsep)): return None
    selected=shutil.which(command,path=path_env)
    if not selected: return None
    try:
        p=Path(selected).resolve(strict=True); st=p.stat()
        if not stat.S_ISREG(st.st_mode): return None
        return str(p),st.st_dev,st.st_ino
    except (OSError,RuntimeError): return None


def equivalent(left,right,home,path_env=None):
    """Conservative equivalence. Unknown options/expansion are not equivalent."""
    if any(set(e)-{'type','command','args','env'} for e in (left,right)): return False
    a,b=command_identity(left,path_env),command_identity(right,path_env)
    if a is None or a!=b: return False
    if left.get('args',[])!=right.get('args',[]) or left.get('args',[])!=[]: return False
    # Preserve unknown environment options rather than claiming same endpoint.
    ea,eb=left.get('env',{}),right.get('env',{})
    if not isinstance(ea,dict) or not isinstance(eb,dict): return False
    if any(not isinstance(v,str) or '$' in v for e in (ea,eb) for v in e.values()): return False
    allowed={"CBM_CACHE_DIR","CBM_RUNTIME_DIR","XDG_CONFIG_HOME","XDG_CACHE_HOME"}
    if set(ea)-allowed or set(eb)-allowed: return False
    defaults={"XDG_CONFIG_HOME":str(home/".config"),"XDG_CACHE_HOME":str(home/".cache")}
    def normalized(e):
        result={k:v for k,v in e.items() if k not in allowed}
        for key in allowed:
            val=e.get(key,os.environ.get(key,defaults.get(key)))
            if val is not None:
                if not Path(val).is_absolute() or "$" in val: raise ValueError("unresolved native environment")
                result[key]=str(Path(val).resolve())
        return result
    try: return normalized(ea)==normalized(eb)
    except (OSError,ValueError,RuntimeError): return False


def approval_names(doc,field):
    values=doc.get(field,[])
    if not isinstance(values,list) or len(values)>1024 or any(not isinstance(n,str) or not NAME.fullmatch(n) for n in values):
        raise ValueError('invalid project approval list')
    return values


def inventory(root,home,config_dir=None):
    locations,docs,registrations,aliases=load_scope(root,home,config_dir)
    names=sorted(set().union(*(set(m) for m in registrations.values())))
    entries=[]
    for name in names:
        scopes=[s for s,m in registrations.items() if name in m]
        entries.append({'name':name,'declared_scopes':scopes,'precedence_candidate':scopes[0],
                        'effective_scope':'unknown','approval':'unknown','connection':'unknown','discovery':'unknown','invocation':'unknown'})
    approvals=[]
    for scope in ('user-settings','project-settings','local-settings'):
        doc=docs[scope][0]
        approvals.append({'source':scope,'enabled':approval_names(doc,'enabledMcpjsonServers'),
                          'disabled':approval_names(doc,'disabledMcpjsonServers'),
                          'enable_all_declared':doc.get('enableAllProjectMcpServers') is True,
                          'effective':'unknown'})
    return {'entries':entries,'approval_declarations':approvals,'aliases':aliases,
            'sources':{k:{'present':raw is not None,'scope':k} for k,(_,raw,_) in docs.items()},
            'alternative_config_location_unverified':bool(config_dir),
            'managed_plugin_connector_sources':'unknown','complete_host_inventory':False,
            'active_probe':False,'runtime_readiness_established':False}
