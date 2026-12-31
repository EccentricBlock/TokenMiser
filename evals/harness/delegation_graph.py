"""Independent graph/role authority checks over correlated client coordinates.

A host with missing actor coordinates is not qualified by inference. This is an
adapter for audited stream and protected hook observations, not an attestation
that the executable is genuine Claude Code.
"""
from observations import canonical_role  # noqa: F401  (side effect: the import chain puts scripts/ on sys.path for the lazy imports below)

# Who may spawn whom among the existing roles. An advanced tier still needs the case's explicit
# authority (checked in graph()); a producer reaches Reviewer, never Reviewer-Advanced.
_PRODUCER_CHILDREN={'investigator','diagnostics','diagnostics-advanced','reviewer','documentarian','task-clerk'}
EDGES={
    'parent': {'investigator','engineer','engineer-advanced','diagnostics','diagnostics-advanced','reviewer','reviewer-advanced','documentarian','task-clerk','coordinator','create-plan','build-plan'},
    'engineer': set(_PRODUCER_CHILDREN), 'engineer-advanced': set(_PRODUCER_CHILDREN),
    'diagnostics': {'investigator','task-clerk'}, 'diagnostics-advanced': {'investigator','task-clerk'},
    'documentarian': {'investigator','reviewer','task-clerk'},
    'reviewer': {'investigator','task-clerk'}, 'reviewer-advanced': {'investigator','task-clerk'},
    'investigator': set(), 'task-clerk': set(),
    # Planners spawn Investigator and Task-Clerk only. A Coordinator is a requester: every worker, with an
    # advanced tier only on the case's explicit authority (checked in graph()). Neither reaches a planner
    # or another Coordinator.
    'create-plan': {'investigator','task-clerk'}, 'build-plan': {'investigator','task-clerk'},
    'coordinator': {'investigator','engineer','engineer-advanced','diagnostics','diagnostics-advanced','reviewer','reviewer-advanced','documentarian','task-clerk'},
}
# The main thread is level 0. The host withholds Agent from an agent at level 3, so no agent may be at level 4.
MAX_DEPTH=3


def graph(case,records,audit,hooks,ops,children,start):
    """Verify dispatch provenance, closure and explicit advanced authority.

    Children must be uniquely tied to one request and matching hook interval.
    A parent is identified only by the actual session startup actor coordinate.
    """
    root=start.get('agent_id'); root_role=case['role'] if case['mode']=='direct' else 'parent'
    roles={actor:role for actor,(role,_) in children.items()}
    if root and root in roles:return 'fail','root and child actor identities collide',{}
    if root:roles[root]=root_role
    raw={r['uuid']:r for r in records}
    edges={}; incomplete=False
    for op in ops:
        for req in op['request_frames']:
            if req['tool_name'] not in ('Agent','Task'):continue
            role=req['requested_role']; actor=op['actor_id']; caller=roles.get(actor)
            if role is None:
                # Explicit generic or unrecognised requested identities are not
                # accepted as substitutes for a named specialist.
                frame=raw.get(req['frame_id'],{})
                blocks=frame.get('message',{}).get('content',[])
                matches=[b for b in blocks if isinstance(b,dict) and b.get('id')==op['tool_use_id'] and isinstance(b.get('input'),dict)]
                if len(matches)==1 and isinstance(matches[0]['input'].get('subagent_type'),str):return 'fail','generic or unknown requested specialist',{}
                incomplete=True;continue
            if caller and role not in EDGES.get(caller,set()):return 'fail','forbidden delegation edge',{}
            if role.endswith('-advanced') and role not in case.get('advanced_roles',[]):return 'fail','advanced specialist not explicitly authorised',{}
            if not caller or op['request_count']!=1 or op['terminal_count']!=1:incomplete=True;continue
            rs=[d for d in audit.get('observed_delegations',[]) if d['actor_id']==actor and d['tool_use_id']==op['tool_use_id'] and d['binding']=='unique stream coordinates']
            if len(rs)!=1:incomplete=True;continue
            ret=rs[0]['return_frames'][0]; child=ret['child_actor_id']
            if ret.get('host_is_async') is True or ret.get('host_status')=='async_launched':return 'fail','asynchronous specialist cannot satisfy foreground gate',{}
            if child not in children or children[child][0]!=role or op['terminal']!='reported-success':incomplete=True;continue
            if child in edges:return 'fail','duplicate child commissioning',{}
            pre=[h for h in hooks if h['event']=='PreToolUse' and h['agent_id']==actor and h['tool_use_id']==op['tool_use_id'] and h['tool_name']==req['tool_name'] and (h['agent_type']==caller or caller=='parent' and h['agent_type'] is None)]
            post=[h for h in hooks if h['event']=='PostToolUse' and h['agent_id']==actor and h['tool_use_id']==op['tool_use_id'] and h['tool_name']==req['tool_name'] and (h['agent_type']==caller or caller=='parent' and h['agent_type'] is None)]
            lc=children[child][1]
            if len(pre)!=1 or len(post)!=1 or not pre[0]['sequence']<lc[0]['sequence']<lc[-1]['sequence']<post[0]['sequence']:
                incomplete=True;continue
            edges[child]={'caller':actor,'caller_role':caller,'role':role,'return_frame_id':ret['frame_id'],'start':lc[0]['sequence'],'stop':lc[-1]['sequence']}
    if set(edges)!=set(children):incomplete=True
    for child,edge in edges.items():
        visited={child}; parent=edge['caller']; depth=1
        while parent!=root:
            if parent in visited:return 'fail','cyclic delegation graph',{}
            visited.add(parent)
            if parent not in edges:incomplete=True;break
            ancestor=edges[parent]
            if not ancestor['start']<edge['start']<edge['stop']<ancestor['stop']:return 'fail','child lifecycle outside caller lifetime',{}
            parent=ancestor['caller']; depth+=1
        if depth>MAX_DEPTH:return 'fail','delegation deeper than three levels below the main thread',{}
    if (children or any(x['request_frames'] and any(r['tool_name'] in ('Agent','Task') for r in x['request_frames']) for x in ops)) and not root:incomplete=True
    expected_edges={tuple(pair) for pair in case.get('required_edges',[])}
    actual_edges={(e['caller_role'],e['role']) for e in edges.values()}
    if not expected_edges<=actual_edges:incomplete=True
    return ('unknown','delegation provenance or required graph incomplete',edges) if incomplete else ('pass','complete observed authorised foreground graph',edges)


def reviewer_acceptance(records,edge):
    """Read the reviewer's actual bound return, not the parent's assertion.

    The independent executable oracle is evaluated separately; an acceptance
    handback alone is not a proof of semantic correctness.
    """
    from grade import exact_value, strict_answer
    frames=[r for r in records if r['uuid']==edge['return_frame_id']]
    if not frames:return 'unknown'
    # Identical duplicate stream records are already validated by stream_audit.
    frame=frames[0]; blocks=frame.get('message',{}).get('content',[])
    result=[b for b in blocks if isinstance(b,dict) and b.get('type')=='tool_result' and b.get('is_error') is False]
    if len(result)!=1:return 'unknown'
    content=result[0].get('content')
    if isinstance(content,list) and len(content)==1 and isinstance(content[0],dict) and content[0].get('type')=='text':content=content[0].get('text')
    if not isinstance(content,str):return 'unknown'
    try:value=strict_answer(content)
    except (ValueError,TypeError,RecursionError):return 'unknown'
    if not isinstance(value,dict) or set(value)!={'verdict','reviewed_paths'}:return 'unknown'
    if value['verdict']=='reject':return 'fail'
    return 'pass' if exact_value(value,{'verdict':'accept','reviewed_paths':['limits.py','test_limits.py']}) else 'unknown'
