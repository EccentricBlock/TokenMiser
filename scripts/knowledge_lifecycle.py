"""Pure event reducer. Persistence and parent authorisation are separate gates."""
from copy import deepcopy
from datetime import datetime

from knowledge_schema import digest, fail, validate


def reduce_event(state, event, scope, *, acceptance_verified=False, decisions_verified=False,scope_transfer_verified=False):
    """Return (new state, receipt). Caller must commit atomically before returning receipt.

    The explicit verification flags are trusted parent-side inputs, not inferred from role strings.
    This module does not authenticate or persist.
    """
    validate('Event',event); validate('Scope',scope)
    if event['scope_id']!=scope['assignment_id']: fail('$.scope_id','SCOPE_DENIED')
    state=deepcopy(state); events=state.setdefault('events',{}); tasks=state.setdefault('tasks',{}); attempts=state.setdefault('attempts',{})
    eid=event['event_id']; tid=event['task_id']; aid=event['attempt_id']; typ=event['type']; p=event['payload']; h=digest(event)
    if eid in events:
        if state.get('bundle_id') not in scope['bundle_ids']: fail('$.scope_id','SCOPE_DENIED')
        if events[eid]['digest']!=h: fail('$.event_id','DIGEST_CONFLICT')
        return state,events[eid]['receipt']
    if state.get('bundle_id') not in scope['bundle_ids']: fail('$.scope_id','SCOPE_DENIED')
    task=tasks.get(tid); attempt=attempts.get(aid)
    def dt(value): return datetime.fromisoformat(value[:-1]+'+00:00')
    when=dt(event['observed_at'])
    # Commit order and observation order are different for late backend observations.
    # Execution history must not move backwards or predate the attempt.
    if attempt and when<dt(attempt['started_at']): fail('$.observed_at','INVALID_TRANSITION')
    if typ not in ('backend.observed','knowledge.invalidated') and task:
        previous=[r['event']['observed_at'] for r in events.values() if r['event']['task_id']==tid and r['event']['type'] not in ('backend.observed','knowledge.invalidated')]
        if previous and when<max(map(dt,previous)): fail('$.observed_at','INVALID_TRANSITION')
    def check_baselines(items):
        for b in items:
            if b['repository_id'] not in scope['repository_ids'] or b['checkout_id'] not in scope['checkout_ids']: fail('$.payload.baselines','SCOPE_DENIED')
    check_baselines(p.get('baselines',[]))
    def close(execution, acceptance=None, continuation=None):
        attempt['execution']=execution; attempt['ended_at']=event['observed_at']; task['execution']=execution; task['active_attempt']=None
        if acceptance is not None: task['acceptance']=attempt['acceptance']=acceptance
        if continuation is not None: attempt['continuation']=continuation
    def start():
        attempts[aid]={'id':aid,'task_id':tid,'parent_attempt':p.get('parent_attempt') if typ=='task.started' else attempts[p['prior_attempt']]['parent_attempt'],'started_at':event['observed_at'],'ended_at':None,'execution':'active','acceptance':'pending','baselines':p['baselines'],'continuation':p.get('continuation',[])}
        task['active_attempt']=aid; task['attempts'].append(aid); task['execution']='active'; task['acceptance']='pending'; task['scope_id']=event['scope_id']
    if typ=='task.started':
        if task or attempt: fail('$.task_id','DIGEST_CONFLICT')
        if p['backend'] and any(t['backend']==p['backend'] for t in tasks.values()): fail('$.payload.backend','DIGEST_CONFLICT')
        projects=state.get('project_ids',[state.get('project_id')])
        project=p.get('project_id',state.get('project_id'))
        if project is None or project not in projects: fail('$.payload.project_id','AMBIGUOUS_MAPPING')
        if len(set(p['acceptance_criteria']))!=len(p['acceptance_criteria']): fail('$.payload.acceptance_criteria')
        parent=p.get('parent_attempt')
        if parent is not None:
            pa=attempts.get(parent); pt=tasks.get(pa['task_id']) if pa else None
            if not pt or pt['scope_id']!=event['scope_id'] or pt['project_id']!=project or pt['active_attempt']!=parent or pa['execution']!='active' or when<dt(pa['started_at']): fail('$.payload.parent_attempt','SCOPE_DENIED')
        task={'schema':1,'task_id':tid,'project_id':project,'bundle_id':state['bundle_id'],'backend':p['backend'],'objective':p['objective'],'acceptance_criteria':p['acceptance_criteria'],'scope_id':event['scope_id'],'backend_state':None,'execution':'not-started','acceptance':'pending','knowledge':'pending','active_attempt':None,'attempts':[],'related':[],'last_event':None}
        tasks[tid]=task; start()
    elif typ=='task.resumed':
        if not task or attempt or not task['attempts'] or p['prior_attempt']!=task['attempts'][-1]: fail('$.attempt_id','INVALID_TRANSITION')
        prior=attempts[p['prior_attempt']]
        if task['scope_id']!=event['scope_id']:
            if not scope_transfer_verified or p.get('prior_scope')!=task['scope_id']: fail('$.payload.prior_scope','SCOPE_DENIED')
        elif 'prior_scope' in p and p['prior_scope']!=task['scope_id']: fail('$.payload.prior_scope','SCOPE_DENIED')
        if when<dt(prior['ended_at'] or prior['started_at']): fail('$.observed_at','INVALID_TRANSITION')
        if prior['execution'] not in ('blocked','interrupted','finished','abandoned'): fail('$.payload.prior_attempt','INVALID_TRANSITION')
        if task['active_attempt'] not in (None,prior['id']): fail('$.attempt_id','INVALID_TRANSITION')
        if prior['ended_at'] is None: prior['ended_at']=event['observed_at']
        start()
    else:
        if not task or not attempt or attempt['task_id']!=tid: fail('$.attempt_id','INVALID_TRANSITION')
        if task['scope_id']!=event['scope_id']: fail('$.scope_id','SCOPE_DENIED')
        active=task['active_attempt']==aid and attempt['execution'] in ('active','blocked')
        if not active and typ not in ('backend.observed','knowledge.invalidated','task.abandoned'): fail('$.type','INVALID_TRANSITION')
        if typ=='task.blocked':
            if attempt['execution']!='active': fail('$.type','INVALID_TRANSITION')
            task['execution']=attempt['execution']='blocked'; attempt['continuation']=p['continuation']
        elif typ=='task.interrupted': close('interrupted',continuation=p['continuation'])
        elif typ=='task.abandoned':
            if not active and not (task['execution']=='interrupted' and task['attempts'][-1]==aid): fail('$.type','INVALID_TRANSITION')
            close('abandoned','not-assessed',p['continuation'])
        elif typ=='task.completed':
            if p['acceptance']=='accepted' and (p['execution_outcome']!='success' or not p['acceptance_evidence'] or not acceptance_verified): fail('$.payload.acceptance','VALIDATION_FAILED')
            if p['acceptance']=='accepted' and any(a['parent_attempt']==aid and a['execution'] in ('active','blocked') for a in attempts.values()): fail('$.payload.acceptance','VALIDATION_FAILED')
            close('finished',p['acceptance'],p['remaining'])
        elif typ=='backend.observed':
            if dt(p['observed_at'])>when: fail('$.payload.observed_at','INVALID_TRANSITION')
            previous=[dt(r['event']['payload']['observed_at']) for r in events.values() if r['event']['task_id']==tid and r['event']['type']=='backend.observed']
            # Preserve late observations without allowing an older backend state to replace a newer one.
            if not previous or dt(p['observed_at'])>=max(previous): task['backend_state']=p['backend_state']
        elif typ=='implementation.changed':
            if attempt['execution']!='active': fail('$.type','INVALID_TRANSITION')
            for c in p['changed']:
                if c['repository_id'] not in scope['repository_ids'] or c['checkout_id'] not in scope['checkout_ids']: fail('$.payload.changed','SCOPE_DENIED')
                if (c['operation']=='rename') != ('old_path' in c): fail('$.payload.changed')
            task['knowledge']='pending'
        elif typ=='validation.completed':
            if len({c['name'] for c in p['checks']})!=len(p['checks']): fail('$.payload.checks')
            for check in p['checks']:
                if check['outcome']!='pass' and not check['reason']: fail('$.payload.checks')
                if check['baseline']: check_baselines([check['baseline']])
        elif typ=='decision.recorded' and p['approved'] and (not p['approval_evidence'] or not decisions_verified): fail('$.payload.approved','VALIDATION_FAILED')
        elif typ=='task.checkpointed': attempt['continuation']=p['continuation']; task['knowledge']='pending'
        elif typ=='investigation.completed': task['knowledge']='pending'
        elif typ=='knowledge.invalidated':
            if any(r['bundle_id'] not in scope['bundle_ids'] for r in p['refs']): fail('$.payload.refs','SCOPE_DENIED')
            task['knowledge']='pending'
    if typ not in ('backend.observed',): task['knowledge']='pending'
    task['last_event']=eid
    validate('Task',task)
    for a in attempts.values(): validate('Attempt',a)
    receipt={'task_id':tid,'attempt_id':aid,'event_id':eid,'event_digest':h,'knowledge':task['knowledge']}
    events[eid]={'digest':h,'event':event,'receipt':receipt}
    return state,receipt
