"""Conservative, payload-free projection of audited native stream coordinates.

Requested roles and model labels are not verified loaded identities. A missing
actor is not assumed to be the parent. Tool invocation does not prove effect.
"""
from collections import defaultdict

import stream_audit  # noqa: F401  (side effect: puts scripts/ on sys.path for this module's importers)

# The nine specialists the harness has cases for (ROLE_NAMES names the agents a case can run as). The planning
# roles are recognised when observed in a stream, but no case runs them: that needs a live trial.
ROLES={'investigator','engineer','engineer-advanced','diagnostics','diagnostics-advanced','reviewer','reviewer-advanced','documentarian','task-clerk'}
PLANNING_ROLES={'coordinator','create-plan','build-plan'}
ROLE_NAMES={r:'-'.join(part.capitalize() for part in r.split('-')) for r in ROLES}
OBSERVED_ROLE_NAMES={r:'-'.join(part.capitalize() for part in r.split('-')) for r in ROLES|PLANNING_ROLES}

def canonical_role(value):
    # Accept only the exact rendered name or the documented logical role ID.
    # Unknown/ambiguous labels are never guessed from substrings.
    if not isinstance(value,str):return None
    return next((r for r,n in OBSERVED_ROLE_NAMES.items() if value in (r,n)),None)

USAGE_KEYS=('input_tokens','output_tokens','cache_read_input_tokens','cache_creation_input_tokens')


def project(records, audit):
    requests=defaultdict(list); terminals=defaultdict(list); observed_roles=defaultdict(set)
    seen=set(); usage=[]
    for rec in records:
        uid=rec['uuid']
        if uid in seen: continue # audit already rejected conflicting duplicates
        seen.add(uid)
        actor=rec.get('agent_id'); role=canonical_role(rec.get('agent_type'))
        if actor and isinstance(role,str) and role in OBSERVED_ROLE_NAMES: observed_roles[actor].add(role)
        msg=rec.get('message'); blocks=msg.get('content') if isinstance(msg,dict) else None
        if isinstance(blocks,list):
            for block in blocks:
                if not isinstance(block,dict): continue
                if rec.get('type')=='assistant' and block.get('type')=='tool_use':
                    name=block['name']; inp=block.get('input'); requested=None
                    if name in ('Agent','Task') and isinstance(inp,dict): requested=canonical_role(inp.get('subagent_type'))
                    requests[(actor,block['id'])].append({'frame_id':uid,'tool_name':name,'requested_role':requested})
                elif rec.get('type')=='user' and block.get('type')=='tool_result':
                    terminals[(actor,block['tool_use_id'])].append({'frame_id':uid,'is_error':block.get('is_error')})
        if rec.get('type')=='result' and isinstance(rec.get('usage'),dict):
            values={}
            for key in USAGE_KEYS:
                value=rec['usage'].get(key)
                values[key]=value if type(value)is int and 0<=value<=10**15 else None
            usage.append({'frame_id':uid,'basis':'host result usage; scope not independently established','metrics':values})
    child_bindings=defaultdict(list)
    for row in audit.get('observed_delegations',[]):
        if row['binding']!='unique stream coordinates': continue
        key=(row['actor_id'],row['tool_use_id']); req=requests.get(key,[])
        if len(req)!=1:continue
        returned=row['return_frames'][0]; child=returned['child_actor_id']
        child_bindings[child].append({'requested_role':req[0]['requested_role'],'request_frame_id':req[0]['frame_id'],'return_frame_id':returned['frame_id'],'host_status':returned['host_status'],'host_is_async':returned['host_is_async']})
    items=[]
    for key in sorted(set(requests)|set(terminals),key=lambda k:(k[0] or '',k[1])):
        actor,tid=key; req=requests.get(key,[]); result=terminals.get(key,[])
        roles=sorted(observed_roles.get(actor,[])); child=child_bindings.get(actor,[])
        role=roles[0] if len(roles)==1 else None
        items.append({'actor_id':actor,'tool_use_id':tid,'request_frames':req[:16],'terminal_frames':result[:16],'request_count':len(req),'terminal_count':len(result),
                      'binding':'unique' if len(req)==len(result)==1 else 'incomplete-or-ambiguous',
                      'observed_role_field':role,'role_field_conflict':len(roles)>1,
                      'candidate_child_binding':child[0] if len(child)==1 else None,
                      'terminal':'error' if len(result)==1 and result[0]['is_error'] is True else 'reported-success' if len(result)==1 and result[0]['is_error'] is False else 'unknown'})
    # Bound output projection independently of the raw stream limit. Omit rather
    # than assert complete negative coverage when the projection is incomplete.
    return {'operations':items[:2000],'operation_count':len(items),'projection_truncated':len(items)>2000,
            'permission_denials':[{'actor_id':r['actor_id'],'tool_use_id':r['tool_use_id'],'tool_name':r['tool_name'],'request_binding':r['request_binding'],'observation_count':len(r['observations'])} for r in audit.get('observed_permission_denials',[])[:128]],
            'unavailable_tools':[{'actor_id':r['actor_id'],'tool_use_id':r['tool_use_id'],'tool_name':r['tool_name'],'request_binding':r['request_binding'],'observation_count':len(r['observations'])} for r in audit.get('reported_unavailable_tools',[])[:128]],
            'denial_projection_truncated':len(audit.get('observed_permission_denials',[]))>128 or len(audit.get('reported_unavailable_tools',[]))>128,
            'usage':usage[:64],'usage_truncated':len(usage)>64,'coverage':'supplied audited stream only; actual role load and external effects unverified'}
