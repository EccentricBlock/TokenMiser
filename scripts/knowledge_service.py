"""Registry-coordinated managed core; CLI uses the bundled native validator.

Test callers can inject a fixture validator, never via the public CLI.
"""
from contextlib import contextmanager
from pathlib import Path
import os
from knowledge_bundle import BundleCore
from knowledge_registry import mkdir_private, local_mount
from knowledge_publish import PrivateTree, Journal
from knowledge_state import scope_plan
from knowledge_schema import canonical, decode, fail, check, ID, UUID, validate
from knowledge_query import candidates
from knowledge_capture import ingest, resolve
from knowledge_health import inspect, export


class KnowledgeService:
    def __init__(self,store,native_validate):
        self.store=store
        if not callable(native_validate): fail('$.validator','VALIDATION_FAILED')
        self.native_validate=native_validate

    def _locations(self,config,bundle):
        return Path(config['content_root'])/bundle['slug'],self.store.paths['state']/'bundles'/bundle['id']

    def _scope_locked(self,ident):
        config,_,reg,_=self.store._require()
        _,_,record=self.store._scope(ident,config,reg)
        plan=scope_plan(record['scope'],config,reg,self.store.paths)
        return config,reg,plan['scope']

    @staticmethod
    def _bundle(reg,ident):
        check(UUID,ident,'$.bundle')
        row=next((b for b in reg['bundles'] if b['id']==ident),None)
        if row is None: fail('$.bundle','NOT_FOUND')
        return row

    def provision(self,scope_id,bundle_id,*,dry_run=False,inject=lambda _:None):
        """Explicit empty-bundle preparation, never adopt pre-existing paths.

        A private ownership marker binds the directories to the approved bundle.
        A matching durable plan permits explicit retry, never automatic adoption.
        """
        with self.store.locked():
            config,reg,scope=self._scope_locked(scope_id)
            if scope['source_only'] or scope.get('primary_evidence_only') or bundle_id not in scope['bundle_ids']: fail('$.scope','SCOPE_DENIED')
            bundle=self._bundle(reg,bundle_id); content,state=self._locations(config,bundle)
            local_mount(content); local_mount(state)
            marker_name='provision-'+bundle_id+'.json'; pending=self.store.state.read(marker_name)
            if pending is None and (content.exists() or state.exists() or content.is_symlink() or state.is_symlink()): fail('$.bundle','FOREIGN_MODIFICATION')
            # Validate a minimal native root before making any managed directories.
            from knowledge_profile import assemble,managed_metadata
            from knowledge_bundle import body_json
            root=assemble({'okf_version':'0.3','title':bundle['title'],'description':bundle['description']},'# Contents\n\n- [projects](projects/)\n')
            initial={'index.md':root}; links=[]
            for pid in sorted(bundle['project_ids']):
                project={'project_id':pid,'bundle_id':bundle_id,'repository_ids':[r['id'] for r in reg['repositories'] if r['project_id']==pid]}
                name='project-'+pid+'.md'; links.append('- [Project '+pid+']('+name+')')
                initial['projects/'+name]=assemble(managed_metadata('project-'+pid,pid,bundle['classification'],'Project',bundle['title']),body_json('Registered project identity',project))
            initial['projects/index.md']=('# Contents\n\n'+'\n'.join(links)+'\n').encode()
            if self.native_validate(initial) is not True: fail('$.native','VALIDATION_FAILED')
            from knowledge_schema import digest,raw_hash
            plan=canonical({'schema':1,'bundle_id':bundle_id,'slug':bundle['slug'],'content_root':str(content),'state_root':str(state),'registry_generation':reg['generation'],'files':{p:raw_hash(raw) for p,raw in initial.items()}})
            if pending is not None and pending!=plan: fail('$.provision','FOREIGN_MODIFICATION')
            if dry_run: return {'changed':False,'generation':0,'planned_generation':1,'dry_run':True,'pending_provision':pending is not None}
            if pending is None:
                self.store.state.replace(marker_name,None,plan); inject('provision-marker')
            mkdir_private(state); inject('provision-state'); mkdir_private(content); inject('provision-content')
            marker={'schema':1,'bundle_id':bundle_id,'slug':bundle['slug'],'content_root':str(content)}
            tree=PrivateTree(state); owner=tree.read('owner.json')
            with tree.directory() as fd:
                if not set(os.listdir(fd))<={'owner.json','generation.json','intent.json'}: fail('$.provision','FOREIGN_MODIFICATION')
            if owner not in (None,canonical(marker)): fail('$.provision','FOREIGN_MODIFICATION')
            if owner is None: tree.replace('owner.json',None,canonical(marker)); inject('provision-owner')
            core=BundleCore(content,state,bundle,scope,self.native_validate)
            journal=core.journal; _,intent=journal._intent(); generation=journal.generation()[1]['generation']
            # Only bytes authorised by this exact plan may exist. Check the
            # full private directory inventory, not only the journal targets.
            allowed=set(initial)|{p.as_posix() for path in initial for p in Path(path).parents if p!=Path('.')}
            stack=[None]; visited=0
            while stack:
                directory=stack.pop()
                with journal.content.directory(directory) as fd:
                    for name in os.listdir(fd):
                        path=(directory+'/' if directory else '')+name; visited+=1
                        if path not in allowed or visited>10000: fail('$.provision','FOREIGN_MODIFICATION')
                        import stat
                        if stat.S_ISDIR(os.stat(name,dir_fd=fd,follow_symlinks=False).st_mode): stack.append(path)
            from knowledge_privacy import _state_files
            current=_state_files(journal.content)
            if not set(current)<=set(initial) or any(raw!=initial[p] for p,raw in current.items()): fail('$.provision','FOREIGN_MODIFICATION')
            if intent is not None:
                old,new,entries,dirs=journal._validate_intent(intent)
                if old is not None or {p:(b,a) for p,b,a in entries}!={p:(None,b) for p,b in initial.items()}: fail('$.provision','FOREIGN_MODIFICATION')
            if generation==1 and intent and intent['state']=='committed':
                if journal.snapshot()!=(1,initial): fail('$.provision','FOREIGN_MODIFICATION')
                receipt={'changed':False,'generation':1,'transaction_id':intent['id'],'state':'committed'}
            elif intent and intent['state']=='intent':
                receipt=journal.recover('forward',inject=inject,expected_transaction=intent['id'])
            elif generation==0 and not current:
                receipt=journal.apply(0,{p:(None,b) for p,b in initial.items()},inject=inject)
            else: fail('$.provision','FOREIGN_MODIFICATION')
            self.store.state.replace(marker_name,plan,None)
            return receipt

    def _core_locked(self,config,reg,scope,bundle_id,*,allow_privacy=False):
        if scope['source_only'] or bundle_id not in scope['bundle_ids']: fail('$.scope','SCOPE_DENIED')
        bundle=self._bundle(reg,bundle_id); content,state=self._locations(config,bundle)
        if self.store.state.read('provision-'+bundle_id+'.json') is not None: fail('$.provision','PENDING_INTENT')
        marker=PrivateTree(state).read('owner.json')
        expected={'schema':1,'bundle_id':bundle_id,'slug':bundle['slug'],'content_root':str(content)}
        if marker is None or decode(marker)!=expected: fail('$.bundle','NOT_FOUND' if marker is None else 'FOREIGN_MODIFICATION')
        local_mount(content); local_mount(state)
        # Check managed directories before opening the bundle.
        with PrivateTree(content).directory(),PrivateTree(state).directory(): pass
        if not allow_privacy and PrivateTree(state).read('privacy-pending.json') is not None: fail('$.privacy','PENDING_INTENT')
        core=BundleCore(content,state,bundle,scope,self.native_validate)
        harness=next(h for h in config['harnesses'] if h['id']==scope['harness_id'])
        core.limits=dict(config['limits']); core.limits.update(harness.get('limits',{}))
        core.journal.wait=core.limits['lock_wait_ms']
        core.journal.snapshot_limit=core.limits['snapshot_bytes']; core.journal.scan_limit=core.limits['scan_files']
        core.checkout_roots={c['id']:c['root'] for r in reg['repositories'] for c in r['checkouts']}
        return core

    @contextmanager
    def scoped(self,scope_id,bundle_id,*,write=False):
        # Hold shared registry lock for the whole operation, before bundle lock.
        # Configuration and registry mutations take exclusive registry lock.
        with self.store.locked(shared=True):
            config,reg,scope=self._scope_locked(scope_id)
            if write and scope.get('primary_evidence_only'): fail('$.scope','SCOPE_DENIED')
            core=self._core_locked(config,reg,scope,bundle_id)
            with core.journal.state.lock(core.journal.wait,shared=not write,coordinated=True): yield core,config

    def event(self,bundle_id,event,**approval):
        validate('Event',event)
        with self.scoped(event['scope_id'],bundle_id,write=True) as (core,config):
            from knowledge_assurance import check_current
            _,_,reg,_=self.store._require()
            state=core._event_state(core.snapshot()[1]); task=state['tasks'].get(event['task_id'])
            payload=event['payload']; typ=event['type']; transfer=False
            if event['event_id'] not in state['events']:
                if typ=='task.resumed' and task and task['scope_id']!=event['scope_id']:
                    if payload.get('prior_scope')!=task['scope_id']: fail('$.payload.prior_scope','SCOPE_DENIED')
                    _,_,previous=self.store._scope(task['scope_id'],config,reg,allow_closed=True)
                    if not previous['closed'] or previous['scope']['harness_id']!=core.scope['harness_id']: fail('$.payload.prior_scope','SCOPE_DENIED')
                    transfer=True
                project=task['project_id'] if task else payload.get('project_id',core.project)
                checkouts={c['id']:(r['id'],r['project_id']) for r in reg['repositories'] for c in r['checkouts']}
                refs=payload.get('baselines',[])+[c['baseline'] for c in payload.get('checks',[]) if c['baseline'] is not None]+payload.get('changed',[])
                for ref in refs:
                    if checkouts.get(ref['checkout_id'])!=(ref['repository_id'],project): fail('$.baseline','SCOPE_DENIED')
            return core.event(event,current_check=lambda rows:check_current(core,reg,rows),scope_transfer_verified=transfer,optional_trace_refs=config['policy']['optional_trace_refs'],**approval)

    def _check_bindings(self,bindings):
        # Caller already holds the registry lock. Check all supplied checkout identities.
        if type(bindings) is not dict or len(bindings)>1000: fail('$.binding')
        _,_,reg,_=self.store._require()
        checkout_map={c['id']:(r['id'],c['root']) for r in reg['repositories'] for c in r['checkouts']}
        for key,b in bindings.items():
            check(ID,key,'$.binding')
            if type(b) is not dict or set(b)!={'repository_id','checkout_id','checkout_root','path','files'} or type(b['files']) is not dict: fail('$.binding')
            for k in ('repository_id','checkout_id'): check(UUID,b[k],'$.binding')
            if checkout_map.get(b['checkout_id'])!=(b['repository_id'],b['checkout_root']): fail('$.binding','SCOPE_DENIED')

    def ingest(self,scope_id,bundle_id,request,response,bindings,*,content_reviewed=False,dry_run=False):
        with self.scoped(scope_id,bundle_id,write=True) as (core,config):
            self._check_bindings(bindings)
            _,_,reg,_=self.store._require()
            return ingest(core,request,response,bindings,content_reviewed=content_reviewed,persist_exact_excerpts=config['policy']['persist_exact_excerpts'],repository_projects={r['id']:r['project_id'] for r in reg['repositories']},dry_run=dry_run)

    def resolve(self,scope_id,bundle_id,ident,request,bindings):
        from knowledge_evidence import request as validate_request
        validate_request(request)
        with self.scoped(scope_id,bundle_id) as (core,_):
            self._check_bindings(bindings)
            return resolve(core,ident,request,bindings)

    def doctor(self,scope_id,bundle_id):
        if scope_id is not None:
            with self.scoped(scope_id,bundle_id) as (core,_):
                if core.scope.get('primary_evidence_only'): fail('$.scope','SCOPE_DENIED')
                return inspect(core)
        with self.store.locked(shared=True):
            core,_=self._operator_core_locked(bundle_id,allow_privacy=True)
            return inspect(core)

    def export(self,scope_id,bundle_id,output,*,approved=False,classification_ceiling='internal',dry_run=False):
        # Exclusive registry coordination also serialises local export provenance.
        with self.store.locked():
            if scope_id is None: core,config=self._operator_core_locked(bundle_id)
            else:
                config,reg,scope=self._scope_locked(scope_id)
                if scope.get('primary_evidence_only'): fail('$.scope','SCOPE_DENIED')
                core=self._core_locked(config,reg,scope,bundle_id)
            from knowledge_state import overlap, physical
            path=physical(output)
            if any(overlap(path,Path(r)) for r in (config['content_root'],self.store.paths['state'],self.store.paths['config'].parent)): fail('$.output','SCOPE_DENIED')
            result=export(core,output,approved=approved,classification_ceiling=classification_ceiling,dry_run=dry_run)
            if not dry_run:
                # Export is a separately approved external copy, never silently erased.
                from uuid import uuid4
                mkdir_private(core.journal.state.root/'exports')
                ident=uuid4().hex
                record={'schema':1,'output':str(path),'generation':result['generation'],'files':result['files']}
                core.journal.state.replace('exports/'+ident+'.json',None,canonical(record))
                result['export_id']=ident
            return result

    def operator_pending(self):
        if self.store.state.read('bootstrap.json') is not None: return {'bundles':[],'pending_registry':True,'pending_bootstrap':True}
        if self.store.config()[0] is None: return {'bundles':[],'pending_registry':False}
        with self.store.locked(shared=True):
            _,intent=self.store._intent()
            if intent and intent['state']=='intent': return {'bundles':[],'pending_registry':True,'transaction_id':intent['id']}
            config,_,reg,_=self.store._require(); rows=[]
            for bundle in reg['bundles']:
                if self.store.state.read('provision-'+bundle['id']+'.json') is not None:
                    rows.append({'bundle_id':bundle['id'],'provision_pending':True}); continue
                _,state=self._locations(config,bundle)
                tree=PrivateTree(state)
                marker=tree.read('owner.json')
                if marker is None: continue
                if decode(marker)!={'schema':1,'bundle_id':bundle['id'],'slug':bundle['slug'],'content_root':str(Path(config['content_root'])/bundle['slug'])}: fail('$.bundle','FOREIGN_MODIFICATION')
                # Read a coherent bundle journal under its existing lock.
                with tree.lock(config['limits']['lock_wait_ms'],shared=True):
                    journal=Journal(Path(config['content_root'])/bundle['slug'],state)
                    _,rec=journal._intent(); privacy=tree.read('privacy-pending.json')
                    if rec is not None: journal._validate_intent(rec)
                    if privacy is not None or (rec and rec['state']=='intent'):
                        rows.append({'bundle_id':bundle['id'],'privacy_pending':privacy is not None,'transaction_id':rec['id'] if rec and rec['state']=='intent' else None})
            return {'bundles':rows,'pending_registry':False}

    def pending(self,scope_id,bundle_id):
        with self.scoped(scope_id,bundle_id) as (core,_):
            if core.scope.get('primary_evidence_only'): fail('$.scope','SCOPE_DENIED')
            with core.journal.state.lock(core.journal.wait,shared=True):
                _,intent=core.journal._intent()
                if intent is not None and intent['state']=='intent':
                    core.journal._validate_intent(intent)
                    # A shared bundle may contain another assignment's transaction.
                    # Do not disclose its ID via scoped pending output.
                    return {'pending_recovery':True,'proposals':[],'tasks':[]}
                proposals=[]
                try:
                    with core.journal.state.directory('proposals') as fd:
                        for name in sorted(os.listdir(fd)):
                            if len(proposals)>=1000: fail('$.proposals','LIMIT_EXCEEDED')
                            if not name.endswith('.json') or len(name)!=69: fail('$.proposals','FOREIGN_MODIFICATION')
                            row=decode(PrivateTree._read(fd,name))['proposal']
                            validate('Proposal',row)
                            if row['scope_id']==scope_id: proposals.append(row['proposal_id'])
                except FileNotFoundError: pass
            gen,files=core.snapshot()
            from knowledge_proposals import queue
            rows=queue(core,files,gen)
            tasks=[t['task_id'] for t in core._event_state(files)['tasks'].values() if t['scope_id']==scope_id and (t['knowledge']!='current' or t['execution'] in ('active','blocked','interrupted'))]
            counts={k:sum(r['status']==k for r in rows) for k in ('pending','staged','validated','published','conflicted','rejected','deferred')}
            return {'generation':gen,'pending_recovery':False,'proposals':[r['proposal_id'] for r in rows if r['status'] not in ('published','rejected')],'proposal_status':rows,'tasks':tasks,'counts':counts}



    def show(self,scope_id,bundle_id,concept):
        with self.scoped(scope_id,bundle_id) as (core,_):
            result=core.show(concept)
            from knowledge_applicability import assess_current
            _,_,reg,_=self.store._require()
            result.update(assess_current(core,reg,result['content'].encode(),result['generation']))
            return result

    def query(self,request):
        validate('Query',request)
        with self.store.locked(shared=True):
            config,reg,scope=self._scope_locked(request['scope_id'])
            if not set(request.get('bundle_ids',scope['bundle_ids']))<=set(scope['bundle_ids']): fail('$.scope','SCOPE_DENIED')
            if request.get('source_only') or scope['source_only']: return candidates(request,scope,[],{})
            rows=[]; generations={}; missing=False; partial=False; total=0
            harness=next(h for h in config['harnesses'] if h['id']==scope['harness_id'])
            limits=dict(config['limits']); limits.update(harness.get('limits',{}))
            for bid in sorted(request.get('bundle_ids',scope['bundle_ids'])):
                try: core=self._core_locked(config,reg,scope,bid)
                except Exception as exc:
                    from knowledge_schema import ContractError
                    if isinstance(exc,ContractError) and exc.code=='NOT_FOUND':
                        # A registered, not provisioned bundle is an explicit miss.
                        missing=True; continue
                    raise
                gen,found=core.records(); generations[bid]=gen
                for row in found:
                    size=len(canonical(row))
                    if len(rows)>=limits['scan_files'] or total+size>limits['snapshot_bytes']:
                        partial=True; break
                    total+=size; rows.append(row)
                if partial: break
            result=candidates(request,scope,rows,generations,limits)
            if missing: result['limitations'].append('An authorised bundle has not been provisioned.')
            if partial: result['truncated']=True; result['next_cursor']=None; result['limitations'].append('Aggregate scan bound reached; narrow the bundle selection.')
            if scope.get('primary_evidence_only'): result['limitations'].append('Primary evidence only; prior task outcomes and curated interpretations withheld.')
            return result

    def manifest(self,scope_id):
        """Committed, scope-bound native read paths; advisory, not an ACL."""
        with self.store.locked(shared=True):
            config,reg,scope=self._scope_locked(scope_id)
            result={'scope_id':scope_id,'generations':{},'files':[], 'truncated':False,
                    'limitations':['Advisory cooperative manifest; recheck digest/generation before material reuse.']}
            if scope['source_only']:
                result['limitations'].append('Source-only; no knowledge paths.'); return result
            if scope.get('primary_evidence_only'): result['limitations'].append('Primary evidence only; curated interpretations and verdicts withheld.')
            harness=next(h for h in config['harnesses'] if h['id']==scope['harness_id'])
            limit=min(config['limits']['scan_files'],harness.get('limits',{}).get('scan_files',config['limits']['scan_files']),1000)
            for bid in sorted(scope['bundle_ids']):
                try: core=self._core_locked(config,reg,scope,bid)
                except Exception as exc:
                    from knowledge_schema import ContractError
                    if isinstance(exc,ContractError) and exc.code=='NOT_FOUND': continue
                    raise
                gen,rows=core.records(); result['generations'][bid]=gen
                for row in rows:
                    if len(result['files'])>=limit:
                        result['truncated']=True; return result
                    result['files'].append({'ref':row['ref'],'path':row['path'],
                        'read_path':str(core.journal.content.root / row['path']), 'digest':row['digest'],
                        'generation':gen,'classification':row['classification']})
            return result

    def propose(self,proposal,*,dry_run=False):
        validate('Proposal',proposal)
        with self.scoped(proposal['scope_id'],proposal['bundle_id'],write=True) as (core,_):
            state=core._event_state(core.snapshot()[1]); task=state['tasks'].get(proposal['task']['task_id'])
            if not task or task['scope_id']!=proposal['scope_id'] or (proposal['task']['attempt_id'] is not None and proposal['task']['attempt_id'] not in task['attempts']): fail('$.task','SCOPE_DENIED')
            if proposal['event_id'] is not None:
                event=state['events'].get(proposal['event_id'],{}).get('event')
                if not event or event['task_id']!=task['task_id'] or event['attempt_id']!=proposal['task']['attempt_id'] or event['scope_id']!=proposal['scope_id']: fail('$.event_id','SCOPE_DENIED')
            return core.propose(proposal,dry_run=dry_run)

    def stage(self,scope_id,bundle_id,request,metadata,*,dry_run=False):
        with self.scoped(scope_id,bundle_id,write=True) as (core,_): return core.stage(request,metadata,dry_run=dry_run)

    def validate_stage(self,scope_id,bundle_id,transaction,*,dry_run=False):
        with self.scoped(scope_id,bundle_id,write=True) as (core,_): return core.validate_stage(transaction,dry_run=dry_run)

    def publish(self,scope_id,bundle_id,transaction,generation,receipt,*,content_reviewed=False,dry_run=False):
        with self.scoped(scope_id,bundle_id,write=True) as (core,_): return core.publish(transaction,generation,receipt,content_reviewed=content_reviewed,dry_run=dry_run)

    def recover(self,scope_id,bundle_id,transaction,strategy):
        check(ID,transaction,'$.transaction')
        with self.scoped(scope_id,bundle_id,write=True) as (core,_):
            # Recovery with active scope only in this adapter. Operator recovery
            # after scope revocation is a separate unresolved CLI contract.
            return core.journal.recover(strategy,expected_transaction=transaction)

    def verify_claim(self,scope_id,bundle_id,review,artifact,*,dry_run=False):
        from knowledge_assurance import verify_claim,check_current
        with self.scoped(scope_id,bundle_id,write=True) as (core,_):
            _,_,reg,_=self.store._require()
            return verify_claim(core,review,artifact,lambda rows:check_current(core,reg,rows),dry_run=dry_run)

    def disposition(self,scope_id,bundle_id,request,*,dry_run=False):
        from knowledge_proposals import disposition
        # Exclusive registry lock prevents a concurrent publication after the
        # disposition check. Ordinary independent bundle commits retain shared locks.
        with self.store.locked():
            config,reg,scope=self._scope_locked(scope_id)
            if scope.get('primary_evidence_only'): fail('$.scope','SCOPE_DENIED')
            return disposition(self._core_locked(config,reg,scope,bundle_id),request,dry_run=dry_run)

    def privacy(self,scope_id,bundle_id,request,operation,confirm=None,dry_run=False):
        from knowledge_privacy import correct
        with self.store.locked():
            config,reg,scope=self._scope_locked(scope_id)
            if scope.get('primary_evidence_only'): fail('$.scope','SCOPE_DENIED')
            return correct(self._core_locked(config,reg,scope,bundle_id,allow_privacy=True),request,operation,confirm,dry_run=dry_run)

    def _operator_core_locked(self,bundle_id,*,allow_privacy=False):
        # Explicit operator maintenance is independent of task/harness enablement.
        config,_,reg,_=self.store._require(); bundle=dict(self._bundle(reg,bundle_id))
        if self.store.state.read('provision-'+bundle_id+'.json') is not None: fail('$.provision','PENDING_INTENT')
        if bundle['classification'] not in config['policy']['allowed_classifications']: fail('$.classification','CLASSIFICATION_DENIED')
        bundle['enabled']=True
        content,state=self._locations(config,bundle)
        marker=PrivateTree(state).read('owner.json')
        if marker is None or decode(marker)!={'schema':1,'bundle_id':bundle_id,'slug':bundle['slug'],'content_root':str(content)}: fail('$.bundle','FOREIGN_MODIFICATION')
        local_mount(content); local_mount(state)
        if not allow_privacy and PrivateTree(state).read('privacy-pending.json') is not None: fail('$.privacy','PENDING_INTENT')
        repos=[r for r in reg['repositories'] if r['project_id'] in bundle['project_ids']]
        scope={'schema':1,'assignment_id':'operator-maintenance','harness_id':'00000000-0000-4000-8000-000000000000','bundle_ids':[b['id'] for b in reg['bundles'] if b['classification'] in config['policy']['allowed_classifications']], 'repository_ids':[r['id'] for r in repos], 'checkout_ids':[c['id'] for r in repos for c in r['checkouts']], 'source_roots':[c['root'] for r in repos for c in r['checkouts']], 'exclusions':[], 'classification_ceiling':'internal' if 'internal' in config['policy']['allowed_classifications'] else 'public','source_only':False}
        core=BundleCore(content,state,bundle,scope,self.native_validate); core.limits=dict(config['limits']); core.journal.wait=config['limits']['lock_wait_ms']; core.journal.snapshot_limit=config['limits']['snapshot_bytes']; core.journal.scan_limit=config['limits']['scan_files']
        core.checkout_roots={c['id']:c['root'] for r in reg['repositories'] for c in r['checkouts']}
        return core,config

    def maintenance(self,bundle_id,operation,request=None,confirm=None,dry_run=False,scope_id=None):
        from knowledge_maintenance import reconcile,move,retention,curation_complete
        with self.store.locked():
            if scope_id is not None:
                config,reg,scope=self._scope_locked(scope_id)
                if scope.get('primary_evidence_only'): fail('$.scope','SCOPE_DENIED')
                core=self._core_locked(config,reg,scope,bundle_id,allow_privacy=operation in ('redact','purge'))
            else: core,config=self._operator_core_locked(bundle_id,allow_privacy=operation in ('redact','purge'))
            if operation=='reconcile': return reconcile(core,request,confirm,dry_run)
            if operation=='move': return move(core,request,confirm,dry_run)
            if operation=='relation':
                from knowledge_relations import adjudicate
                return adjudicate(core,request,confirm,dry_run)
            if operation=='cleanup': return retention(core,config['policy'],confirm,dry_run)
            if operation=='curation':
                if scope_id is None: fail('$.scope','SCOPE_DENIED')
                return curation_complete(core,request,dry_run=dry_run)
            if operation in ('redact','purge'):
                from knowledge_privacy import correct
                return correct(core,request,operation,confirm,dry_run=dry_run)
            fail('$.operation')

    def operator_recover(self,bundle_id,transaction,strategy,dry_run=False):
        check(ID,transaction,'$.transaction')
        if strategy not in ('forward','rollback'): fail('$.strategy')
        with self.store.locked():
            core,_=self._operator_core_locked(bundle_id)
            if dry_run:
                raw,intent=core.journal._intent()
                if intent is None or intent['id']!=transaction: fail('$.transaction','NOT_FOUND')
                core.journal._validate_intent(intent)
                return {'transaction_id':transaction,'state':intent['state'],'strategy':strategy,'changed':False}
            return core.journal.recover(strategy,expected_transaction=transaction)

    def metrics(self,scope_id,bundle_id,observation=None,dry_run=False):
        from knowledge_metrics import record,summary
        with self.scoped(scope_id,bundle_id,write=observation is not None) as (core,config):
            if core.scope.get('primary_evidence_only'): fail('$.scope','SCOPE_DENIED')
            if observation is None: return summary(core)
            if observation.get('invocation_id') is not None and not config['policy']['optional_trace_refs']: fail('$.invocation_id','CLASSIFICATION_DENIED')
            return record(core,observation,dry_run=dry_run)
