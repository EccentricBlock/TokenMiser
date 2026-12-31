"""Bounded scoped candidate ranking over caller-supplied committed records."""
import base64
from collections import deque
import re

from knowledge_schema import canonical, decode, digest, fail, validate


def _cursor(binding,offset):
    return base64.urlsafe_b64encode(canonical({'binding':binding,'offset':offset})).decode().rstrip('=')


def candidates(query,scope,records,generations,limits=None):
    validate('Query',query); validate('Scope',scope)
    allowed=set(scope['bundle_ids'])
    if query['scope_id']!=scope['assignment_id']: fail('$.scope_id','SCOPE_DENIED')
    requested=set(query.get('bundle_ids',allowed))
    if not requested<=allowed: fail('$.bundle_ids','SCOPE_DENIED')
    generations={k:v for k,v in generations.items() if k in requested}
    base={'schema':1,'scope_id':query['scope_id'],'generations':generations,'matches':[],'conflicts':[],'limitations':[],'truncated':False,'next_cursor':None,'suggested_expansion':[]}
    if query.get('source_only') or scope['source_only']:
        base['generations']={}; base['limitations']=['Source-only; no knowledge retrieval']; return base
    lim=dict(candidates=50,link_depth=3,scan_files=10000,snapshot_bytes=33554432)
    if limits: lim.update({k:v for k,v in limits.items() if k in lim})
    limit=min(query.get('limit',lim['candidates']),lim['candidates']); depth=min(query.get('depth',lim['link_depth']),lim['link_depth'])
    terms=set(re.findall(r'\w+',query['query'].casefold())); ranked=[]; visible={}; used=0; scan_truncated=False
    ceiling={'public':0,'internal':1}.get(scope['classification_ceiling'],-1)
    def key(ref): return (ref['bundle_id'],ref['concept_id'])
    # Filter first; never leak inaccessible counts, path names or ranking details.
    for row in records:
        if row['ref']['bundle_id'] not in requested or {'public':0,'internal':1}.get(row['classification'],999)>ceiling: continue
        if len(visible)>=lim['scan_files']: scan_truncated=True; break
        used+=len(row.get('text','').encode('utf-8'))
        if used>lim['snapshot_bytes']: scan_truncated=True; break
        ident=key(row['ref'])
        if ident in visible: fail('$.records','DIGEST_CONFLICT')
        visible[ident]=row
    related={}
    if 'related_to' in query:
        start=key(query['related_to'])
        if start[0] not in requested: fail('$.related_to','SCOPE_DENIED')
        if start not in visible: base['limitations'].append('Related reference unavailable within scope.')
        else:
            queue=deque([(start,0)]); visited={start}
            while queue:
                current,d=queue.popleft(); related[current]=d
                if d>=depth: continue
                for ref in visible[current].get('related',[]):
                    nxt=key(ref)
                    if nxt in visible and nxt not in visited: visited.add(nxt); queue.append((nxt,d+1))
    for ident,row in visible.items():
        if query.get('types') and row['type'] not in query['types']: continue
        title=row['title'].casefold(); score=100 if title==query['query'].casefold() or ident[1].casefold()==query['query'].casefold() else 0
        score+=10*len(terms&set(re.findall(r'\w+',title)))
        score+=len(terms&set(re.findall(r'\w+',row.get('text','').casefold())))
        if ident in related: score+=max(1,20-related[ident])
        if score: ranked.append((score,ident[0],row['path'],row))
    ranked.sort(key=lambda r:(-r[0],r[1],r[2]))
    binding=digest({'query':{k:v for k,v in query.items() if k!='cursor'},'scope':scope,'generations':generations,'limits':lim,'records':[[r[1],r[2],r[3].get('digest') or digest(r[3])] for r in ranked]})
    offset=0
    if query.get('cursor'):
        token=query['cursor']
        try:
            if len(token)>1024 or not re.fullmatch(r'[A-Za-z0-9_-]+',token): raise ValueError()
            obj=decode(base64.urlsafe_b64decode(token+'='*(-len(token)%4)))
            if set(obj)!={'binding','offset'} or obj['binding']!=binding or type(obj['offset']) is not int or not 0<obj['offset']<len(ranked) or obj['offset']%limit: raise ValueError()
            offset=obj['offset']
        except (ValueError,TypeError,KeyError): fail('$.cursor','STALE_CURSOR')
    for _,_,_,row in ranked[offset:offset+limit]:
        indicators=['lexical-candidate']
        if key(row['ref']) in related: indicators.append('related-candidate')
        base['matches'].append({k:row[k] for k in ('ref','path','title','applicability','assurance_summary','evidence_ids')}|{'indicators':indicators})
        if row['applicability']=='conflicted': base['conflicts'].append(row['ref'])
    base['truncated']=scan_truncated or offset+limit<len(ranked)
    base['limitations'].append('Candidates only; no-match is not proof of absence or current applicability.')
    if scan_truncated: base['limitations'].append('Scan bound reached; narrow scope or query.')
    if offset+limit<len(ranked) and not scan_truncated: base['next_cursor']=_cursor(binding,offset+limit)
    if base['truncated']: base['suggested_expansion'].append('Narrow query or continue permitted snapshot.')
    return base
