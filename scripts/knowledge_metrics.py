"""Optional explicit, metadata-only observations; no runtime hooks or model calls."""
from pathlib import Path
from knowledge_schema import validate, canonical, decode, digest, fail
from knowledge_registry import mkdir_private
from knowledge_publish import PrivateTree
from knowledge_proposals import queue


def record(core,observation,*,dry_run=False):
    validate('KnowledgeObservation',observation)
    if observation['scope_id']!=core.scope['assignment_id'] or observation['bundle_id']!=core.bundle['id']: fail('$.scope','SCOPE_DENIED')
    gen,files=core.snapshot(); task=core._event_state(files)['tasks'].get(observation['task']['task_id'])
    if not task or task['scope_id']!=core.scope['assignment_id'] or observation['task']['attempt_id'] not in task['attempts']: fail('$.task','SCOPE_DENIED')
    raw=canonical(observation); path='observations/'+observation['observation_id']+'.json'; state=core.journal.state
    if dry_run: return {'changed':False,'digest':digest(observation),'dry_run':True}
    with state.lock(core.journal.wait):
        if core.journal.generation()[1]['generation']!=gen: fail('$.generation','GENERATION_CONFLICT')
        previous=state.read(path)
        if previous is not None:
            if previous!=raw: fail('$.observation_id','DIGEST_CONFLICT')
            return {'changed':False,'digest':digest(observation)}
        mkdir_private(state.root/'observations')
        state.replace(path,None,raw)
    return {'changed':True,'digest':digest(observation)}


def summary(core):
    gen,files=core.snapshot(); state=core._event_state(files); scope=core.scope['assignment_id']
    tasks={tid:t for tid,t in state['tasks'].items() if t['scope_id']==scope}; observations=[]
    try:
        import os
        with core.journal.state.directory('observations') as fd:
            names=os.listdir(fd)
            if len(names)>10000: fail('$.observations','LIMIT_EXCEEDED')
            for name in sorted(names):
                raw=PrivateTree._read(fd,name); o=validate('KnowledgeObservation',decode(raw))
                if name!=o['observation_id']+'.json': fail('$.observations','FOREIGN_MODIFICATION')
                if o['scope_id']==scope: observations.append(o)
    except FileNotFoundError: pass
    grouped={}; invocations=set(); duplicate_usage=False; known=0; missing=0
    for o in observations:
        row=grouped.setdefault(o['kind'],{'observations':0,'outcomes':{},'duration_ms_known':0,'duration_missing':0})
        row['observations']+=1; row['outcomes'][o['outcome']]=row['outcomes'].get(o['outcome'],0)+1
        if o['duration_ms'] is None: row['duration_missing']+=1
        else: row['duration_ms_known']+=o['duration_ms']
        ident=o['invocation_id']
        if ident is None or o['cost_microunits'] is None: missing+=1; continue
        if ident in invocations: duplicate_usage=True; continue
        invocations.add(ident); known+=o['cost_microunits']
    accepted=sum(t['acceptance']=='accepted' for t in tasks.values())
    proposals=queue(core,files,gen)
    return {'generation':gen,'tasks':len(tasks),'independently_accepted_observations':accepted,'events':sum(r['event']['scope_id']==scope for r in state['events'].values()),'proposal_counts':{k:sum(r['status']==k for r in proposals) for k in ('pending','staged','validated','published','conflicted','rejected','deferred')},'reported_metrics':grouped,'known_reported_cost_microunits':known,'missing_usage_observations':missing,'duplicate_invocation_usage':duplicate_usage,'cost_per_accepted_microunits':None,'limitations':['Explicit parent observations only; completeness of billing and capture is not established. Use matched evaluation for cost per accepted assignment.']}
