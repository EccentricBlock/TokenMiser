"""Case-scoped evaluation treatments and disposable-only model rendering."""
from copy import deepcopy
import re

from observations import ROLES

# Keep this order: the import above puts scripts/ on sys.path for those below.
# isort: split
from cases import manifest
import install

MODEL=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}\Z',re.ASCII)
EFFORT={'low','medium','high','xhigh','max'}


def override_map(values, effort=False):
    result={}
    for value in values or []:
        if not isinstance(value,str) or value.count('=')!=1:raise ValueError('role override must be ROLE=VALUE')
        role,setting=value.split('=')
        if role not in ROLES|{'parent'} or role in result or (setting not in EFFORT if effort else not MODEL.fullmatch(setting)):raise ValueError('invalid or duplicate role override')
        result[role]=setting
    return result


def options(args,cases):
    models=override_map(args.model_override);efforts=override_map(args.effort_override,True)
    if args.parent_model:
        if not MODEL.fullmatch(args.parent_model) or 'parent' in models:raise ValueError('invalid or conflicting parent model')
        models['parent']=args.parent_model
    if args.comparison=='baseline':
        if any(c['suite']!='comparative' for c in cases) or args.execution=='direct' or (set(models)|set(efforts))-{'parent'}:raise ValueError('baseline only supported for comparative parent cases')
    for c in cases:effective(c,args.comparison,args.execution)
    return models,efforts


def effective(case,treatment='tokenmiser',execution=None):
    c=deepcopy(case)
    if execution and execution not in manifest(case)['execution_modes']:raise ValueError('execution mode not admitted by selected case')
    if execution:
        c['mode']=execution
        if execution=='delegated' and 'Agent' not in c['tools']:c['tools']=['Agent',*c['tools']]
    if treatment=='baseline':
        if c['suite']!='comparative' or c['mode']!='delegated':raise ValueError('case does not support ordinary-parent baseline')
        c['comparison']='baseline';c['required_roles']=[];c['role']='parent';c['tools']=[t for t in c['tools'] if t not in ('Agent','Task')]
    else:c['comparison']='tokenmiser'
    return c


def render(root,models,efforts):
    """Override only rendered disposable fixture bytes, never the installer or source.

    The fixture's installation manifest is deliberately not presented as an
    owning deployment after evaluation overrides. Report exact definition hashes.
    """
    result={}
    for role in sorted(ROLES):
        rel='.claude/agents/'+role+'.md';raw=install.read(root,rel)
        if raw is None:raise ValueError('missing rendered specialist')
        text=raw.decode('utf-8');parts=text.split('---',2)
        if len(parts)!=3:raise ValueError('invalid rendered front matter')
        header=parts[1]
        for field,settings in [('model',models),('effort',efforts)]:
            if role in settings:
                header,count=re.subn(r'^'+field+r': [^\n]+$',lambda m,field=field,settings=settings,role=role:field+': '+settings[role],header,flags=re.M)
                if count!=1:raise ValueError('missing or duplicate rendered field')
        changed=(parts[0]+'---'+header+'---'+parts[2]).encode()
        if changed!=raw:install.put(root,rel,changed)
        fields=dict(re.findall(r'^(model|effort): ([^\n]+)$',header,re.M))
        result[role]={'sha256':install.digest(changed),'requested':fields,'effective':'unknown'}
    return result
