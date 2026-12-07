"""Bundle transaction orchestration with separate native and managed validation.
The public CLI uses the vendored OKF checker; internal fixture validators remain
available for isolated tests only.
"""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import re
from knowledge_schema import canonical, decode, digest, raw_hash, validate, fail, safe_path, check, ID
from knowledge_profile import FIELDS, PREFIX, managed_metadata, assemble, parse_concept, protected_frontmatter, check_protected, link_target, dependency_applicability
from knowledge_publish import Journal, PrivateTree
from knowledge_yaml import frontmatter
from knowledge_lifecycle import reduce_event
from knowledge_registry import mkdir_private


TASK_PROSE='\n<!-- tokenmiser-task-prose -->\n'
MACHINE_TYPES=('Task','Attempt','TaskEvent','Evidence','ApprovedDecision','PublicationReceipt','Redaction')

def body_json(label,obj):
    # Inert observation, not executable or independent acceptance. Use a fence
    # longer than any backtick sequence in the serialized payload.
    text=canonical(obj).decode(); fence='`'*max(3,1+max((len(m) for m in re.findall(r'`+',text)),default=0))
    return f'# {label}\n\n{fence}json\n{text}\n{fence}\n'


def concept_path(path):
    if not isinstance(path,str) or not safe_path(path) or not path.endswith('.md') or Path(path).name in ('index.md','log.md') or any(p.startswith('.') for p in Path(path).parts): fail('$.path','SCOPE_DENIED')
    return path


class BundleCore:
    def __init__(self,content,state,bundle,scope,native_validate):
        validate('Bundle',bundle); validate('Scope',scope)
        if scope['source_only'] or bundle['id'] not in scope['bundle_ids'] or not bundle['enabled']: fail('$.scope','SCOPE_DENIED')
        ranks={'public':0,'internal':1}
        if ranks.get(bundle['classification'],99)>ranks.get(scope['classification_ceiling'],-1): fail('$.classification','CLASSIFICATION_DENIED')
        from knowledge_state import DEFAULT_LIMITS
        self.limits=dict(DEFAULT_LIMITS)
        self.journal=Journal(content,state); self.bundle=deepcopy(bundle); self.scope=deepcopy(scope); self.native_validate=native_validate
        if not bundle['project_ids'] or len(set(bundle['project_ids']))!=len(bundle['project_ids']): fail('$.project','AMBIGUOUS_MAPPING')
        self.project=bundle['project_ids'][0] if len(bundle['project_ids'])==1 else None
        self.checkout_roots={}
    def snapshot(self):
        generation,files=self.journal.snapshot()
        if len(files)>self.limits['scan_files'] or sum(map(len,files.values()))>self.limits['snapshot_bytes']: fail('$.snapshot','LIMIT_EXCEEDED')
        return generation,files
    def _parse(self,raw): return parse_concept(raw,project_ids=self.bundle['project_ids'],classification_ceiling=self.scope['classification_ceiling'],limit=self.limits['concept_bytes'],max_depth=self.limits['yaml_depth'])
    def _metadata(self,ident,typ,title,*,project=None,**extras):
        project=project or self.project
        if project not in self.bundle['project_ids']: fail('$.project','AMBIGUOUS_MAPPING')
        return managed_metadata(ident,project,self.bundle['classification'],typ,title,**extras)
    def _write_allowed(self):
        if self.scope.get('primary_evidence_only'): fail('$.scope','SCOPE_DENIED')
    def _visible(self,meta):
        if self.scope.get('primary_evidence_only') and meta['type'] not in ('Evidence','Redaction'): return False
        if any(r['bundle_id'] not in self.scope['bundle_ids'] for r in meta[PREFIX+'related']): return False
        if meta['type']=='Evidence':
            source=meta.get(PREFIX+'evidence',{}).get('source',{}); base=source.get('baseline')
            if base is not None and (base['repository_id'] not in self.scope['repository_ids'] or base['checkout_id'] not in self.scope['checkout_ids']): return False
            if source.get('kind')=='file':
                if base is None: return False
                from knowledge_state import excluded_path
                root=self.checkout_roots.get(base['checkout_id'])
                rel=meta[PREFIX+'evidence']['checkout_relative_root']; path=source['path']
                if root is not None:
                    actual=Path(root)/rel/path
                    if not any(Path(r) in actual.parents for r in self.scope['source_roots']): return False
                    if excluded_path(actual,[root,Path(root)/rel,*self.scope['source_roots']],self.scope['exclusions']): return False
                elif excluded_path(Path('/')/rel/path,[Path('/'),Path('/')/rel],self.scope['exclusions']): return False
        return True
    def _check_native(self,files):
        # Native syntax/conformance is separate from scope and semantic review.
        if self.native_validate(files) is not True: fail('$.native','VALIDATION_FAILED')
    def _index(self,files,directory,previous=None):
        prefix=directory+'/' if directory else ''; direct=[]; folders=set()
        for p,raw in files.items():
            if not p.startswith(prefix): continue
            sub=p[len(prefix):]
            if '/' in sub: folders.add(sub.split('/',1)[0]); continue
            if sub in ('index.md','log.md'): continue
            if sub.endswith('.md'): direct.append(sub)
        lines=['# Contents','']
        lines += [f'- [{p}]({p})' for p in sorted(direct)]
        lines += [f'- [{p}]({p}/)' for p in sorted(folders)]
        body=('\n'.join(lines)+'\n').encode()
        if not directory:
            if previous is not None: return protected_frontmatter(previous)+body
            return assemble({'okf_version':'0.3','title':self.bundle['title'],'description':self.bundle['description']},body.decode())
        return body
    def _with_indexes(self,old,changes):
        after=dict(old)
        for path,raw in changes.items():
            if raw is None: after.pop(path,None)
            else: after[path]=raw
        directories={''}
        for p in changes:
            for parent in Path(p).parents:
                if str(parent)!='.': directories.add(parent.as_posix())
        for directory in sorted(directories,key=lambda x:-x.count('/')):
            p=(directory+'/' if directory else '')+'index.md'
            after[p]=self._index(after,directory,old.get(p))
        return after
    def _validate_snapshot(self,files):
        if len(files)>self.limits['scan_files'] or sum(map(len,files.values()))>self.limits['snapshot_bytes']: fail('$.snapshot','LIMIT_EXCEEDED')
        ids={}; records={}; aliases={}
        if 'index.md' not in files: fail('$.index','VALIDATION_FAILED')
        meta,_=frontmatter(files['index.md'])
        if meta.get('okf_version')!='0.3': fail('$.version','UNSUPPORTED_VERSION')
        for p,raw in files.items():
            if Path(p).name in ('index.md','log.md'): continue
            concept_path(p); m,b=self._parse(raw); ident=m[PREFIX+'concept-id']
            if ident in ids: fail('$.concept_id','DIGEST_CONFLICT')
            ids[ident]=p; records[p]=(m,b)
            for alias in m.get(PREFIX+'path-aliases',[]):
                concept_path(alias)
                if alias in aliases or alias in files: fail('$.alias','DIGEST_CONFLICT')
                aliases[alias]=ident
        # Markdown links are inert. This deliberately limited recognizer is a
        # managed policy check, not a general CommonMark parser.
        for p,(m,b) in records.items():
            for target in re.findall(r'\]\(([^\s)]+)\)',b):
                resolved=link_target(p,target)
                if resolved is not None and resolved not in files: fail('$.link','VALIDATION_FAILED')
            for r in m[PREFIX+'related']:
                if r['bundle_id'] not in self.scope['bundle_ids']: fail('$.related','SCOPE_DENIED')
                if r['bundle_id']==self.bundle['id'] and r['concept_id'] not in ids: fail('$.related','VALIDATION_FAILED')
            for claim in m[PREFIX+'claims']:
                for ev in claim['evidence_ids']:
                    if ev not in ids or records[ids[ev]][0]['type'] not in ('Evidence','Redaction'): fail('$.claims.evidence_ids','EVIDENCE_UNAVAILABLE')
        from knowledge_relations import validate_relations
        validate_relations(self,records)
        self._check_native(files)
        return records
    @staticmethod
    def _invalidate(meta):
        if meta[PREFIX+'applicability'] not in ('superseded','conflicted'):
            meta[PREFIX+'applicability']='revalidation-required'
            for claim in meta[PREFIX+'claims']: claim['assurance']['applicability']='revalidation-required'

    def _commit(self,gen,old,updates,inject=lambda _:None,*,dry_run=False):
        # Propagate dependency invalidation across current same-bundle concept IDs.
        self._write_allowed()
        updates=dict(updates); changed=set()
        for p,raw in updates.items():
            if raw!=old.get(p) and Path(p).name not in ('index.md','log.md'):
                m,_=self._parse(raw if raw is not None else old[p]); ident=m[PREFIX+'concept-id']; changed.update((ident,self.bundle['id']+'/'+ident))
        for _ in range(len(old)+1):
            added=False
            for p,raw in old.items():
                if p in updates or Path(p).name in ('index.md','log.md'): continue
                m,b=self._parse(raw)
                if m['type'] in MACHINE_TYPES or not any(d['kind']=='concept' and d['identity'] in changed for d in m[PREFIX+'dependencies']): continue
                self._invalidate(m); updates[p]=assemble(m,b); ident=m[PREFIX+'concept-id']; changed.update((ident,self.bundle['id']+'/'+ident)); added=True
            if not added: break
        after=self._with_indexes(old,updates); self._validate_snapshot(after)
        changes={p:(old.get(p),after.get(p)) for p in sorted(set(old)|set(after)) if old.get(p)!=after.get(p)}
        if not changes: return {'changed':False,'generation':gen}
        if dry_run: return {'changed':False,'generation':gen,'planned_generation':gen+1,'files':{p:raw_hash(a) if a is not None else None for p,(_,a) in changes.items()},'dry_run':True}
        return self.journal.apply(gen,changes,inject=inject)
    def _event_state(self,files):
        state={'bundle_id':self.bundle['id'],'project_id':self.project,'project_ids':self.bundle['project_ids'],'tasks':{},'attempts':{},'events':{}}
        for p,raw in files.items():
            if Path(p).name in ('index.md','log.md'): continue
            meta,_=self._parse(raw); typ=meta['type']
            if typ=='Task':
                row=validate('Task',meta[PREFIX+'task'])
                if row['task_id'] in state['tasks'] or row['project_id']!=meta[PREFIX+'project-id'] or row['bundle_id']!=self.bundle['id']: fail('$.task','FOREIGN_MODIFICATION')
                state['tasks'][row['task_id']]=row
            elif typ=='Attempt':
                row=validate('Attempt',meta[PREFIX+'attempt'])
                if row['id'] in state['attempts']: fail('$.attempt','FOREIGN_MODIFICATION')
                state['attempts'][row['id']]=row
            elif typ=='TaskEvent':
                ev=validate('Event',meta[PREFIX+'event']); receipt=meta[PREFIX+'receipt']
                if ev['event_id'] in state['events'] or receipt['event_digest']!=digest(ev): fail('$.event','DIGEST_CONFLICT')
                state['events'][ev['event_id']]={'event':ev,'digest':digest(ev),'receipt':receipt}
        for task in state['tasks'].values():
            if len(set(task['attempts']))!=len(task['attempts']) or any(a not in state['attempts'] or state['attempts'][a]['task_id']!=task['task_id'] for a in task['attempts']): fail('$.attempts','FOREIGN_MODIFICATION')
            if task['active_attempt'] is not None and task['active_attempt'] not in task['attempts']: fail('$.attempts','FOREIGN_MODIFICATION')
        return state
    def event(self,event,*,content_reviewed=False,acceptance_verified=False,decisions_verified=False,review=None,review_artifact=None,current_check=None,scope_transfer_verified=False,optional_trace_refs=False,inject=lambda _:None,return_change=False,dry_run=False):
        """Commit task/attempt/event and receipt as one recoverable generation.

        Explicit review flags are parent assertions, not authentication. Never
        pass them solely because an agent claims an independent check occurred.
        """
        self._write_allowed()
        validate('Event',event)
        if not content_reviewed: fail('$.review','VALIDATION_FAILED')
        if not optional_trace_refs and (event['trace_id'] is not None or event['parent_invocation_id'] is not None or event['producer']['invocation_id'] is not None):
            # Metadata-only correlation remains opt-in.
            fail('$.trace_id','CLASSIFICATION_DENIED')
        gen,files=self.snapshot(); state=self._event_state(files)
        if event['event_id'] in state['events'] and review is not None:
            existing=files.get('projects/tasks/'+event['task_id']+'/events/'+event['event_id']+'.md')
            if existing is None or self._parse(existing)[0].get(PREFIX+'acceptance-review')!=review: fail('$.review','DIGEST_CONFLICT')
        if review is not None and event['event_id'] not in state['events']:
            from knowledge_assurance import acceptance_review
            acceptance_verified,decisions_verified=acceptance_review(self,files,gen,event,review,review_artifact,current_check)
        new,receipt=reduce_event(state,event,self.scope,acceptance_verified=acceptance_verified,decisions_verified=decisions_verified,scope_transfer_verified=scope_transfer_verified)
        if new==state: return (deepcopy(receipt),False) if return_change else deepcopy(receipt)
        receipt=dict(receipt,generation=gen+1)
        tid=event['task_id']; aid=event['attempt_id']; eid=event['event_id']; root='projects/tasks/'+tid
        updates={}
        task=new['tasks'][tid]; project=task['project_id']
        task_path=root+'/task.md'; task_id='task-'+tid
        previous_meta,previous_body=self._parse(files[task_path]) if task_path in files else ({},'')
        prose=previous_body.split(TASK_PROSE,1)[1] if TASK_PROSE in previous_body else ''
        task_meta=previous_meta or self._metadata(task_id,'Task','Task '+tid,project=project)
        task_meta[PREFIX+'task']=task
        updates[task_path]=assemble(task_meta,body_json('Task mechanical state',task)+(TASK_PROSE+prose if prose else ''))
        for ident,attempt in new['attempts'].items():
            if attempt['task_id']!=tid or attempt==state['attempts'].get(ident): continue
            updates[root+'/attempts/'+ident+'.md']=assemble(self._metadata('attempt-'+ident,'Attempt','Attempt '+ident,project=project,**{PREFIX+'attempt':attempt}),body_json('Attempt observation',attempt))
        event_path=root+'/events/'+eid+'.md'
        if event_path in files: fail('$.event','DIGEST_CONFLICT')
        event_meta={PREFIX+'event':event,PREFIX+'receipt':receipt}
        if review is not None: event_meta[PREFIX+'acceptance-review']=review
        updates[event_path]=assemble(self._metadata('event-'+eid,'TaskEvent','Lifecycle observation',project=project,**event_meta),body_json('Observed lifecycle event',event))
        if event['type']=='decision.recorded' and event['payload']['approved']:
            # Preserve the exact approved rationale and evidence references; no new policy authority.
            decision=event['payload']; ref=decision['decision']
            if ref is not None and ref['bundle_id'] not in self.scope['bundle_ids']: fail('$.decision','SCOPE_DENIED')
            updates['decisions/decision-'+eid+'.md']=assemble(self._metadata('decision-'+eid,'ApprovedDecision','Approved decision observation',project=project,**{PREFIX+'decision':decision,PREFIX+'approval-event':eid}),body_json('Parent-approved decision observation',decision))
        # Explicit same-bundle invalidation is part of the event transaction.
        # Historical evidence remains an immutable observation. Cross-bundle
        # requests must be split by the parent; no cross-bundle atomic claim.
        if event['type']=='implementation.changed':
            changed=set()
            for c in event['payload']['changed']:
                for p in [c['path']]+([c['old_path']] if 'old_path' in c else []):
                    changed.update((p,c['repository_id']+'/'+c['checkout_id']+'/'+p))
            for path,raw in files.items():
                if Path(path).name in ('index.md','log.md'): continue
                meta,body=self._parse(raw)
                if meta['type'] in MACHINE_TYPES: continue
                if any(d['kind']=='file' and d['identity'] in changed for d in meta[PREFIX+'dependencies']):
                    self._invalidate(meta); updates[path]=assemble(meta,body)
        if event['type']=='knowledge.invalidated':
            refs=event['payload']['refs']
            if any(r['bundle_id']!=self.bundle['id'] for r in refs): fail('$.refs','SCOPE_DENIED')
            wanted={r['concept_id'] for r in refs}; found=set()
            for path,raw in files.items():
                if Path(path).name in ('index.md','log.md'): continue
                meta,body=self._parse(raw); ident=meta[PREFIX+'concept-id']
                if ident not in wanted: continue
                found.add(ident)
                if meta['type'] in ('Task','Attempt','TaskEvent','Evidence','ApprovedDecision'): continue
                if meta[PREFIX+'applicability'] not in ('superseded','conflicted'):
                    self._invalidate(meta); updates[path]=assemble(meta,body)
            if wanted!=found: fail('$.refs','NOT_FOUND')
        plan=self._commit(gen,files,updates,inject,dry_run=dry_run)
        if dry_run: return (plan,False) if return_change else plan
        return (receipt,True) if return_change else receipt
    def records(self,observed=None):
        gen,files=self.snapshot(); rows=[]
        for path,raw in sorted(files.items()):
            if Path(path).name in ('index.md','log.md'): continue
            meta,body=self._parse(raw)
            if not self._visible(meta): continue
            rows.append({'ref':{'bundle_id':self.bundle['id'],'concept_id':meta[PREFIX+'concept-id']},'path':path,'title':meta.get('title',Path(path).stem),'type':meta['type'],'classification':meta[PREFIX+'classification'],'applicability':dependency_applicability(meta,observed or {}),'assurance_summary':'parent-review-required','evidence_ids':sorted({e for c in meta[PREFIX+'claims'] for e in c['evidence_ids']}),'text':body,'related':meta[PREFIX+'related'],'digest':raw_hash(raw)})
        return gen,rows
    def show(self,ident):
        if '/' in ident or ident.endswith('.md'): concept_path(ident)
        else: check(ID,ident,'$.concept')
        gen,files=self.snapshot()
        for path,raw in files.items():
            if Path(path).name in ('index.md','log.md'): continue
            meta,_=self._parse(raw)
            if not self._visible(meta): continue
            if meta[PREFIX+'concept-id']==ident or path==ident or ident in meta.get(PREFIX+'path-aliases',[]): return {'path':path,'digest':raw_hash(raw),'generation':gen,'content':raw.decode(),'applicability':dependency_applicability(meta,{})}
        fail('$.concept','NOT_FOUND')
    def propose(self,proposal,*,dry_run=False):
        self._write_allowed()
        validate('Proposal',proposal)
        if proposal['bundle_id']!=self.bundle['id'] or proposal['scope_id']!=self.scope['assignment_id']: fail('$.scope','SCOPE_DENIED')
        if proposal['status']!='pending': fail('$.status')
        # Unsupported operation types must not become arbitrary prose updates.
        if proposal['draft']['operation'] not in ('create','update'): fail('$.operation','VALIDATION_FAILED')
        gen,files=self.snapshot()
        draft=proposal['draft']
        evidence_ids={m[PREFIX+'concept-id'] for p,raw in files.items() if Path(p).name not in ('index.md','log.md') for m in [self._parse(raw)[0]] if m['type']=='Evidence' and self._visible(m)}
        if not set(draft['evidence_ids'])<=evidence_ids: fail('$.evidence_ids','EVIDENCE_UNAVAILABLE')
        if any(r['bundle_id'] not in self.scope['bundle_ids'] for r in draft['conflicts']): fail('$.conflicts','SCOPE_DENIED')
        ranks={'public':0,'internal':1}
        if ranks.get(draft['classification'],99)>ranks[self.scope['classification_ceiling']]: fail('$.classification','CLASSIFICATION_DENIED')
        semantic={k:v for k,v in draft.items() if k!='local_id'}
        key=digest({'scope':proposal['scope_id'],'bundle':proposal['bundle_id'],'task':proposal['task'],'draft':semantic})
        legacy=digest({'scope':proposal['scope_id'],'bundle':proposal['bundle_id'],'draft':semantic})
        previous=self.journal.state.read('proposals/'+key+'.json')
        if previous is None:
            old=self.journal.state.read('proposals/'+legacy+'.json')
            if old is not None and decode(old)['proposal']['task']==proposal['task']: key=legacy; previous=old
        if previous is not None:
            saved=decode(previous)['proposal']
            if saved['task']!=proposal['task']: fail('$.task','DIGEST_CONFLICT')
            return {'proposal_id':saved['proposal_id'],'deduplicated':True,'key':key}
        if proposal['expected_generation']!=gen: fail('$.generation','GENERATION_CONFLICT')
        draft=proposal['draft']; ranks={'public':0,'internal':1}
        if ranks.get(draft['classification'],99)>ranks[self.scope['classification_ceiling']]: fail('$.classification','CLASSIFICATION_DENIED')
        if draft['operation']=='create':
            if draft['target'] is not None or proposal['expected_digest'] is not None: fail('$.target')
            path=concept_path(draft['suggested_path'])
            if path in files: fail('$.path','DIGEST_CONFLICT')
        else:
            target=draft['target']
            if not target or target['bundle_id']!=self.bundle['id']: fail('$.target','SCOPE_DENIED')
            found=self.show(target['concept_id'])
            if found['generation']!=gen or found['digest']!=proposal['expected_digest']: fail('$.digest','DIGEST_CONFLICT')
            path=found['path']
            target_meta,_=self._parse(files[path])
            if target_meta['type'] in MACHINE_TYPES and target_meta['type']!='Task': fail('$.target','PROTECTED_CONTENT')
            if target_meta['type']=='Task' and target_meta[PREFIX+'task']['task_id']!=proposal['task']['task_id']: fail('$.target','SCOPE_DENIED')
        # State-only proposal queue: no content publication, no semantic merge.
        semantic={k:v for k,v in draft.items() if k!='local_id'}
        key=digest({'scope':proposal['scope_id'],'bundle':proposal['bundle_id'],'task':proposal['task'],'draft':semantic})
        directory=self.journal.state.root/'proposals'
        if dry_run: return {'proposal_id':proposal['proposal_id'],'deduplicated':False,'key':key,'path':path,'dry_run':True}
        mkdir_private(directory); tree=PrivateTree(directory)
        with self.journal.state.lock(self.journal.wait):
            if self.journal.generation()[1]['generation']!=gen: fail('$.generation','GENERATION_CONFLICT')
            name=key+'.json'; raw=tree.read(name)
            if raw is not None:
                saved=decode(raw)['proposal']
                if saved['task']!=proposal['task']: fail('$.task','DIGEST_CONFLICT')
                return {'proposal_id':saved['proposal_id'],'deduplicated':True,'key':key}
            with tree.directory() as fd:
                import os
                names=os.listdir(fd)
                if len(names)>=1000: fail('$.proposals','LIMIT_EXCEEDED')
                for item in names:
                    if not re.fullmatch(r'[0-9a-f]{64}\.json',item): fail('$.proposals','FOREIGN_MODIFICATION')
                    if decode(PrivateTree._read(fd,item))['proposal']['proposal_id']==proposal['proposal_id']: fail('$.proposal_id','DIGEST_CONFLICT')
            tree.replace(name,None,canonical({'proposal':proposal,'path':path,'key':key})); return {'proposal_id':proposal['proposal_id'],'deduplicated':False,'key':key}
    def stage(self,request,metadata,*,dry_run=False):
        """Create exact assigned prose files; parent-owned metadata stays in manifest.

        Fixture interface: metadata is path->new concept metadata for creates.
        Existing content is protected byte-for-byte outside the editable body.
        """
        self._write_allowed()
        validate('StageRequest',request); gen,files=self.snapshot()
        if gen!=request['expected_generation']: fail('$.generation','GENERATION_CONFLICT')
        if not request['approved_tree'] or len(request['approved_tree'])>self.limits['batch_files'] or len(set(request['approved_tree']))!=len(request['approved_tree']): fail('$.approved_tree','LIMIT_EXCEEDED')
        directory=self.journal.state.root/'proposals'; proposals={}
        with PrivateTree(directory).directory() as fd:
            import os
            names=os.listdir(fd)
            if len(names)>1000: fail('$.proposals','LIMIT_EXCEEDED')
            for name in names:
                if not re.fullmatch(r'[0-9a-f]{64}\.json',name): fail('$.proposals','FOREIGN_MODIFICATION')
                r=decode(PrivateTree._read(fd,name)); p=r['proposal']; proposals[p['proposal_id']]=r
        selected=[]
        if len(set(request['proposal_ids']))!=len(request['proposal_ids']): fail('$.proposal_ids')
        for ident in request['proposal_ids']:
            r=proposals.get(ident)
            if r is None or r['proposal']['scope_id']!=self.scope['assignment_id'] or r['proposal']['expected_generation']!=gen or r['proposal']['status']!='pending': fail('$.proposal_ids','SCOPE_DENIED')
            selected.append(r)
        if set(request['approved_tree'])!={r['path'] for r in selected} or len(selected)!=len(request['approved_tree']): fail('$.approved_tree','SCOPE_DENIED')
        if not set(metadata)<=set(request['approved_tree']): fail('$.metadata','PROTECTED_CONTENT')
        projects=set()
        tasks=self._event_state(files)['tasks']
        for row in selected:
            task=tasks.get(row['proposal']['task']['task_id'])
            project=task['project_id'] if task else self.project
            if project is None: fail('$.project','AMBIGUOUS_MAPPING')
            projects.add(project)
            existing=files.get(row['path'])
            meta=self._parse(existing)[0] if existing is not None else metadata.get(row['path'],{})
            if meta.get(PREFIX+'project-id')!=project: fail('$.project','SCOPE_DENIED')
        if len(projects)!=1: fail('$.project','AMBIGUOUS_MAPPING')
        from uuid import uuid4
        tid=uuid4().hex; root=self.journal.state.root/'stages'/tid
        rows=[]; bodies={}
        for i,path in enumerate(request['approved_tree']):
            concept_path(path); before=files.get(path); name=f'body-{i}.md'; mechanical=None
            if before is None:
                m=metadata.get(path)
                if m is None: fail('$.metadata')
                # New prose cannot manufacture machine-owned records, verification
                # history or a classification different from the approved proposal.
                approved=[r['proposal']['draft'] for r in selected if r['path']==path]
                if len(approved)!=1 or m.get(PREFIX+'classification')!=approved[0]['classification'] or m.get(PREFIX+'resource-id')!=approved[0]['resource_id'] or m.get(PREFIX+'dependencies')!=approved[0]['dependencies']: fail('$.metadata','PROTECTED_CONTENT')
                if not {e for c in m.get(PREFIX+'claims',[]) for e in c['evidence_ids']}<=set(approved[0]['evidence_ids']): fail('$.claims','EVIDENCE_UNAVAILABLE')
                if str(m.get('type','')).casefold() in {t.casefold() for t in MACHINE_TYPES} or m.get(PREFIX+'applicability') not in ('unknown','revalidation-required') or any(k.startswith(PREFIX) and k[len(PREFIX):] not in FIELDS for k in m) or any(k in m for k in ('verified','generated','status','superseded_by')): fail('$.metadata','PROTECTED_CONTENT')
                header=protected_frontmatter(assemble(m,'')); body=''
            else:
                m,body=self._parse(before); header=protected_frontmatter(before)
                if path in metadata:
                    if m['type'] in MACHINE_TYPES or set(metadata[path])!={PREFIX+'claims'}: fail('$.metadata','PROTECTED_CONTENT')
                    # Parent approves a new claim index; the Documentarian edits prose only.
                    proposed=metadata[path][PREFIX+'claims']
                    if type(proposed) is not list: fail('$.claims')
                    permitted=set(next(r['proposal']['draft']['evidence_ids'] for r in selected if r['path']==path))|{e for c in m[PREFIX+'claims'] for e in c['evidence_ids']}
                    for claim in proposed:
                        validate('Claim',claim)
                        if not set(claim['evidence_ids'])<=permitted: fail('$.claims','EVIDENCE_UNAVAILABLE')
                    m[PREFIX+'claims']=proposed; header=protected_frontmatter(assemble(m,''))
                if m['type']=='Task':
                    mechanical=body.split(TASK_PROSE,1)[0]
                    body=body.split(TASK_PROSE,1)[1] if TASK_PROSE in body else ''
                elif m['type'] in MACHINE_TYPES: fail('$.body','PROTECTED_CONTENT')
            # Unverified authoring only. Assurance promotion requires a separate
            # independently bound verification event, not this prose workflow.
            if before is None or path in metadata:
                for c in m.get(PREFIX+'claims',[]):
                    a=c['assurance']
                    if a['independent']!='not-performed' or a['exactness']=='matched' or a['semantic_support']=='supported' or a['runtime']!='not-observed' or a['applicability']=='applicable' or a['authority'] in ('approved-requirement','approved-decision'): fail('$.claims','PROTECTED_CONTENT')
            if before is not None:
                oldmeta,_=self._parse(before)
                if oldmeta.get('verified') or oldmeta.get(PREFIX+'superseded-by') or oldmeta.get(PREFIX+'conflicts') or any(c['assurance']['authority'] in ('approved-decision','approved-requirement') for c in oldmeta[PREFIX+'claims']): fail('$.claims','PROTECTED_CONTENT')
            bodies[name]=body.encode(); rows.append({'path':path,'name':name,'before_sha256':raw_hash(before) if before is not None else None,'header':header.decode(),'mechanical':mechanical,'claim_edit':before is not None and path in metadata})
        manifest={'schema':1,'transaction_id':tid,'scope_id':self.scope['assignment_id'],'bundle_id':self.bundle['id'],'generation':gen,'rows':rows,'proposal_ids':request['proposal_ids'],'project_id':next(iter(projects))}
        raw_manifest=canonical(manifest)
        if len(raw_manifest)>4*1024*1024 or sum(map(len,bodies.values()))>self.limits['snapshot_bytes']: fail('$.stage','LIMIT_EXCEEDED')
        if dry_run: return {'changed':False,'generation':gen,'approved_tree':request['approved_tree'],'dry_run':True}
        mkdir_private(root); mkdir_private(root/'prose'); tree=PrivateTree(root); prose=PrivateTree(root/'prose')
        for name,body in bodies.items(): prose.replace(name,None,body)
        tree.replace('manifest.json',None,raw_manifest); return {'transaction_id':tid,'prose':{r['path']:str(root/'prose'/r['name']) for r in rows}}
    def _staged(self,tid):
        check(ID,tid,'$.transaction'); root=self.journal.state.root/'stages'/tid; tree=PrivateTree(root); prose=PrivateTree(root/'prose')
        raw=tree.read('manifest.json')
        if raw is None: fail('$.transaction','NOT_FOUND')
        manifest=decode(raw)
        if manifest['scope_id']!=self.scope['assignment_id'] or manifest['bundle_id']!=self.bundle['id'] or manifest['transaction_id']!=tid: fail('$.scope','SCOPE_DENIED')
        gen,files=self.snapshot()
        # Recheck disposition at validation and publication, including rejection after staging.
        for name in manifest['proposal_ids']:
            found=False
            import os
            with self.journal.state.directory('proposals') as fd:
                for entry in os.listdir(fd):
                    p=decode(PrivateTree._read(fd,entry))['proposal']
                    if p['proposal_id']==name and p['scope_id']==self.scope['assignment_id'] and p['status']=='pending': found=True
            if not found: fail('$.proposal','PROTECTED_CONTENT')
        if gen!=manifest['generation']: fail('$.generation','GENERATION_CONFLICT')
        changes={}
        with prose.directory() as fd:
            import os
            if set(os.listdir(fd))!={r['name'] for r in manifest['rows']}: fail('$.prose','PROTECTED_CONTENT')
            for r in manifest['rows']:
                path=r['path']; before=files.get(path)
                if (raw_hash(before) if before is not None else None)!=r['before_sha256']: fail('$.digest','DIGEST_CONFLICT')
                body=PrivateTree._read(fd,r['name'])
                if r.get('mechanical') is not None:
                    if TASK_PROSE.strip().encode() in body or b'<!-- tm-claim:' in body: fail('$.body','PROTECTED_CONTENT')
                    after=r['header'].encode()+r['mechanical'].encode()+TASK_PROSE.encode()+body
                    if before is None or protected_frontmatter(before)!=protected_frontmatter(after) or self._parse(before)[1].split(TASK_PROSE,1)[0]!=r['mechanical']: fail('$.body','PROTECTED_CONTENT')
                else:
                    after=r['header'].encode()+body
                    if before is not None:
                        oldmeta,oldbody=self._parse(before); newmeta,newbody=self._parse(after)
                        if r.get('claim_edit'):
                            if {k:v for k,v in oldmeta.items() if k!=PREFIX+'claims'}!={k:v for k,v in newmeta.items() if k!=PREFIX+'claims'}: fail('$.metadata','PROTECTED_CONTENT')
                        else: check_protected(before,after)
                        if oldbody!=newbody or oldmeta[PREFIX+'claims']!=newmeta[PREFIX+'claims']:
                            # Changed surrounding context can change meaning even if a claim
                            # block is unchanged. Preserve history, withdraw live assurance.
                            self._invalidate(newmeta)
                            for c in newmeta[PREFIX+'claims']:
                                c['assurance'].update(exactness='unchecked',semantic_support='unassessed',independent='not-performed',runtime='not-observed')
                            after=assemble(newmeta,newbody)
                self._parse(after); changes[path]=after
        return tree,manifest,gen,files,changes
    def validate_stage(self,tid,*,dry_run=False):
        self._write_allowed()
        tree,manifest,gen,files,changes=self._staged(tid)
        self._validate_snapshot(self._with_indexes(files,changes))
        receipt={'schema':1,'manifest_sha256':digest(manifest),'generation':gen,'files':{p:raw_hash(r) for p,r in changes.items()},'semantic_support':'unassessed'}
        raw=tree.read('validation.json'); encoded=canonical(receipt)
        changed=not dry_run and raw!=encoded
        if changed: tree.replace('validation.json',raw,encoded)
        return {'receipt':digest(receipt),'transaction_id':tid,'generation':gen,'semantic_support':'unassessed','changed':changed}
    def publish(self,tid,expected,receipt,*,content_reviewed=False,inject=lambda _:None,dry_run=False):
        self._write_allowed()
        if not content_reviewed: fail('$.approval','VALIDATION_FAILED')
        check(ID,tid,'$.transaction')
        current,committed=self.snapshot()
        existing=committed.get('publication/'+tid+'.md')
        if existing is not None:
            m,_=self._parse(existing); record=m[PREFIX+'publication']
            if record['scope_id']!=self.scope['assignment_id'] or record['receipt']!=receipt or record['generation']!=expected+1: fail('$.receipt','DIGEST_CONFLICT')
            return {'changed':False,'state':'committed','generation':record['generation'],'current_generation':current,'transaction_id':tid,'journal_transaction_id':None}
        tree,manifest,gen,files,changes=self._staged(tid)
        if expected!=gen: fail('$.generation','GENERATION_CONFLICT')
        raw=tree.read('validation.json')
        if raw is None: fail('$.receipt','VALIDATION_FAILED')
        v=decode(raw)
        if digest(v)!=receipt or v['manifest_sha256']!=digest(manifest) or v['generation']!=gen or v['files']!={p:raw_hash(r) for p,r in changes.items()}: fail('$.receipt','DIGEST_CONFLICT')
        record={'transaction_id':tid,'scope_id':self.scope['assignment_id'],'proposal_ids':manifest['proposal_ids'],'generation':gen+1,'receipt':receipt,'paths':sorted(changes)}
        path='publication/'+tid+'.md'
        if path in files: fail('$.transaction','DIGEST_CONFLICT')
        changes[path]=assemble(self._metadata('publication-'+tid,'PublicationReceipt','Publication observation',project=manifest.get('project_id'),**{PREFIX+'publication':record}),body_json('Publication observation',record))
        result=self._commit(gen,files,changes,inject,dry_run=dry_run)
        return dict(result,transaction_id=tid,journal_transaction_id=result.get('transaction_id'),current_generation=result['generation'])
