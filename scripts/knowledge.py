#!/usr/bin/env python3
"""Parent-side Investigator v2 and experimental managed OKF workflows."""
import argparse
from importlib.util import find_spec
import json
import os
from pathlib import Path
import stat
import sys
import warnings

from knowledge_evidence import handback, render, request
from knowledge_native import available as native_available
from knowledge_native import validate_snapshot
from knowledge_registry import OperatorStore
from knowledge_schema import ContractError, decode, fail, validate
from knowledge_service import KnowledgeService
from knowledge_state import KnowledgePermissionWarning, warn_umask

GATE='UPSTREAM_VALIDATION_REQUIRED'
UNSUPPORTED='WORKFLOW_NOT_IMPLEMENTED'

def xdg(key, fallback):
    value=os.environ.get(key,'')
    return Path(value) if value and Path(value).is_absolute() else Path.home()/fallback

def roots():
    return {'content':xdg('XDG_DATA_HOME','.local/share')/'tokenmiser/knowledge','config':xdg('XDG_CONFIG_HOME','.config')/'tokenmiser/knowledge/config.json','state':xdg('XDG_STATE_HOME','.local/state')/'tokenmiser/knowledge'}

def read_input(path):
    path=Path(path)
    before=path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or before.st_size>4*1024*1024: fail('$','LIMIT_EXCEEDED')
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        st=os.fstat(f.fileno())
        if (st.st_dev,st.st_ino)!=(before.st_dev,before.st_ino): fail('$','DIGEST_CONFLICT')
        raw=f.read(4*1024*1024+1)
        if len(raw)>4*1024*1024: fail('$','LIMIT_EXCEEDED')
        after=os.fstat(f.fileno()); named=path.lstat()
        identity=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_nlink,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
        if identity(st)!=identity(after) or identity(st)!=identity(named): fail('$','DIGEST_CONFLICT')
    return raw

def envelope(status='ok',code='OK',data=None,field=None):
    return {'schema':1,'status':status,'code':code,'scope_id':None,'generations':{},'changed':False,'pending':False,'warnings':[],'errors':[] if status=='ok' else [{'code':code,'field':field,'message':code}],'data':data}

def managed(args,store):
    """Dispatch only implemented, explicitly authorised workflows. No fixture override."""
    cmd=args.command
    if not native_available():
        return envelope('blocked','DEPENDENCY_MISSING',{'limitations':['Install PyYAML and ruamel.yaml explicitly; no runtime downloads.']}),4
    service=KnowledgeService(store,validate_snapshot)
    def required(*names):
        for name in names:
            if getattr(args,name,None) is None: fail('$.'+name)
    def obj(keys=None):
        required('input'); raw=read_input(args.input); _,cfg=store.config()
        limits=cfg['limits'] if cfg is not None else {'request_bytes':4*1024*1024,'json_depth':32}
        data=decode(raw,limit=limits['request_bytes'],max_depth=limits['json_depth'])
        if type(data) is dict and cfg is not None:
            ident=args.scope or data.get('scope_id')
            if isinstance(ident,str) and cmd not in ('redact','purge','reconcile','cleanup'):
                scoped=store.scope_read(ident); harness=next(h for h in cfg['harnesses'] if h['id']==scoped['scope']['harness_id']); narrowed=dict(limits); narrowed.update(harness.get('limits',{}))
                decode(raw,limit=narrowed['request_bytes'],max_depth=narrowed['json_depth'])
        if keys is not None and (type(data) is not dict or set(data)!=set(keys) or type(data.get('schema')) is not int or data['schema']!=1): fail('$.input')
        return data
    def approval():
        if not args.approve_content and not args.dry_run: fail('$.approval','VALIDATION_FAILED')
    changed=False
    if cmd=='bundle' and args.action=='provision':
        required('scope','bundle'); approval(); data=service.provision(args.scope,args.bundle,dry_run=args.dry_run); changed=data.get('changed',False)
    elif cmd=='query':
        data=service.query(obj())
    elif cmd=='scope' and args.action=='manifest':
        required('scope'); data=service.manifest(args.scope)
    elif cmd=='show':
        required('scope','bundle','concept'); data=service.show(args.scope,args.bundle,args.concept)
    elif cmd=='event':
        required('bundle'); event=validate('Event',obj()); approval()
        if args.scope and args.scope!=event['scope_id']: fail('$.scope','SCOPE_DENIED')
        # Acceptance and normative approval cannot be established by a CLI flag.
        review=decode(read_input(args.review)) if args.review else None
        data,changed=service.event(args.bundle,event,content_reviewed=True,review=review,review_artifact=read_input(args.review_artifact) if args.review_artifact else None,return_change=True,dry_run=args.dry_run)
    elif cmd=='ingest':
        required('scope','bundle'); approval(); req=obj(('schema','request','handback','bindings'))
        data=service.ingest(args.scope,args.bundle,req['request'],req['handback'],req['bindings'],content_reviewed=True,dry_run=args.dry_run); changed=data['changed']
    elif cmd=='evidence' and args.action=='resolve':
        required('scope','bundle','id'); req=obj(('schema','request','bindings'))
        data=service.resolve(args.scope,args.bundle,args.id,req['request'],req['bindings'])
    elif cmd in ('redact','purge','reconcile','cleanup','curation'):
        required('bundle'); req=None if cmd=='cleanup' else obj()
        operation=args.action if cmd=='reconcile' and args.action in ('move','relation') else cmd
        if (args.confirm or cmd=='curation') and not args.dry_run: approval()
        data=service.maintenance(args.bundle,operation,req,args.confirm,args.dry_run,args.scope); changed=data.get('changed',False)
    elif cmd=='metrics':
        required('scope','bundle'); observation=None
        if args.action=='record': approval(); observation=validate('KnowledgeObservation',obj())
        elif args.action not in (None,'summary'): fail('$.action')
        data=service.metrics(args.scope,args.bundle,observation,args.dry_run); changed=data.get('changed',False)
    elif cmd=='verify-claim':
        required('scope','bundle','review_artifact'); approval(); data=service.verify_claim(args.scope,args.bundle,obj(),read_input(args.review_artifact),dry_run=args.dry_run); changed=data.get('changed',True)
    elif cmd=='propose' and args.action=='disposition':
        required('scope','bundle'); approval(); data=service.disposition(args.scope,args.bundle,obj(),dry_run=args.dry_run); changed=data['changed']
    elif cmd=='propose':
        proposal=validate('Proposal',obj()); approval()
        if (args.scope and args.scope!=proposal['scope_id']) or (args.bundle and args.bundle!=proposal['bundle_id']): fail('$.scope','SCOPE_DENIED')
        data=service.propose(proposal,dry_run=args.dry_run); changed=not args.dry_run and not data['deduplicated']
    elif cmd=='stage':
        required('scope','bundle'); approval(); req=obj(('schema','stage','metadata'))
        if type(req['metadata']) is not dict or any(type(v) is not dict for v in req['metadata'].values()): fail('$.metadata')
        data=service.stage(args.scope,args.bundle,req['stage'],req['metadata'],dry_run=args.dry_run); changed=not args.dry_run
    elif cmd=='validate':
        required('scope','bundle','transaction'); data=service.validate_stage(args.scope,args.bundle,args.transaction,dry_run=args.dry_run); changed=data['changed']
    elif cmd=='publish':
        required('scope','bundle','transaction','expected_generation','receipt'); approval()
        data=service.publish(args.scope,args.bundle,args.transaction,args.expected_generation,args.receipt,content_reviewed=True,dry_run=args.dry_run); changed=data.get('changed',True)
    elif cmd=='pending':
        required('scope','bundle'); data=service.pending(args.scope,args.bundle)
    elif cmd=='doctor':
        required('bundle'); data=service.doctor(args.scope,args.bundle)
    elif cmd=='recover':
        required('bundle','transaction','strategy')
        if not args.dry_run: approval()
        if args.scope and not args.dry_run: data=service.recover(args.scope,args.bundle,args.transaction,args.strategy)
        else: data=service.operator_recover(args.bundle,args.transaction,args.strategy,args.dry_run)
        changed=data.get('changed',False)
    elif cmd=='export':
        required('bundle','output')
        if not args.dry_run: approval()
        data=service.export(args.scope,args.bundle,args.output,approved=args.approve_content,classification_ceiling=args.classification_ceiling,dry_run=args.dry_run); changed=not args.dry_run
    else:
        return envelope('blocked',UNSUPPORTED,{'implemented':False}),4
    result=envelope(data=data); result['changed']=changed
    if cmd in ('event','publish','ingest','propose','curation','cleanup','verify-claim','validate','recover') and not changed and not args.dry_run: result.update(status='no-op',code='OK')
    result['scope_id']=args.scope or (data.get('scope_id') if isinstance(data,dict) else None)
    if isinstance(data,dict) and 'generations' in data: result['generations']=data['generations']
    elif isinstance(data,dict) and 'generation' in data and args.bundle: result['generations']={args.bundle:data.get('current_generation',data['generation'])}
    if isinstance(data,dict) and data.get('pending_recovery'):
        result.update(status='pending-recovery',code='PENDING_INTENT',pending=True); return result,3
    if isinstance(data,dict) and (data.get('truncated') or (cmd=='ingest' and data.get('limitations'))):
        result.update(status='partial',code='LIMIT_EXCEEDED' if data.get('truncated') else 'PARENT_REVIEW_REQUIRED'); return result,4
    return result,0


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('status'); p.add_argument('--harness')
    p=sub.add_parser('handback'); p.add_argument('--input',required=True); p.add_argument('--request',required=True); p.add_argument('--render',action='store_true')
    p=sub.add_parser('request'); p.add_argument('--input',required=True)
    p=sub.add_parser('schema'); p.add_argument('--name',required=True); p.add_argument('--input',required=True)
    for command in ('enable','disable','configure','bundle','scope','query','show','evidence','event','ingest','propose','stage','validate','publish','pending','doctor','recover','reconcile','export','redact','purge','verify-claim','cleanup','curation','metrics'):
        p=sub.add_parser(command,description='Operator metadata or explicitly approved experimental managed operation.')
        p.add_argument('action',nargs='?'); p.add_argument('--input'); p.add_argument('--review'); p.add_argument('--review-artifact'); p.add_argument('--scope'); p.add_argument('--bundle'); p.add_argument('--harness'); p.add_argument('--transaction'); p.add_argument('--id'); p.add_argument('--concept'); p.add_argument('--strategy'); p.add_argument('--output'); p.add_argument('--receipt'); p.add_argument('--confirm'); p.add_argument('--expected-generation',type=int); p.add_argument('--dry-run',action='store_true'); p.add_argument('--approve-content',action='store_true'); p.add_argument('--classification-ceiling',choices=('public','internal'),default='internal')
    for p in sub.choices.values(): p.add_argument('--json',action='store_true')
    args=parser.parse_args(argv)
    with warnings.catch_warnings(record=True) as notices:
        warnings.simplefilter('always', KnowledgePermissionWarning)
        if args.command not in ('request','handback','schema'): warn_umask()
        try:
            store=OperatorStore(roots())
            if args.command=='status':
                paths=roots(); available=False
                try: available=find_spec('ruamel.yaml') is not None
                except ModuleNotFoundError: pass
                try: data=store.status(args.harness)
                except ContractError as exc:
                    if exc.code!='UNSUPPORTED_VERSION': raise
                    data={'enabled':False,'effective_available':False,'config_present':True,'unsupported_version':True}
                native_ready=native_available()
                def effective(row): return bool(row.get('metadata_enabled') and row.get('registry_ready') and not data.get('pending_registry') and not row.get('pending_provision_bundles') and native_ready)
                for row in data.get('harnesses',[]): row['effective_available']=effective(row)
                data['effective_managed_cli']=any(row['effective_available'] for row in data['harnesses']) if 'harnesses' in data else effective(data)
                data['effective_available']=data['effective_managed_cli']
                data['readiness_basis']='Enabled metadata, consistent registry/catalogue, no mapped provision marker and locally discoverable validator dependencies; scope, bundle contents and live client readiness are not established by status.'
                locations={k:str(v) for k,v in paths.items()}
                locations['content']=data.get('content_root',locations['content'])
                data.update(write_gate='NATIVE_VALIDATION_PER_SNAPSHOT' if native_ready else GATE,paths=locations,yaml_installed=available,native_validator_available=native_ready,managed_cli_available=native_ready,limitations=['Explicit parent workflows; identity attestations are cooperative and privacy correction is logical only.'])
                result=envelope(data=data); result['pending']=bool(data.get('pending_registry') or data.get('pending_provision_bundles')); rc=0
            elif args.command=='request':
                request(decode(read_input(args.input))); result=envelope(data={'format_valid':True}); rc=0
            elif args.command=='handback':
                req=decode(read_input(args.request)); obj=decode(read_input(args.input),fenced=True); data=handback(obj,req)
                if args.render: data['markdown']=render(obj)
                result=envelope('partial' if data['limitations'] else 'ok','PARENT_REVIEW_REQUIRED' if data['limitations'] else 'OK',data); rc=4 if data['limitations'] else 0
            elif args.command=='schema':
                from knowledge_schema import D
                if args.name not in D: fail('$.name')
                validate(args.name,decode(read_input(args.input))); result=envelope(data={'format_valid':True}); rc=0
            elif args.command=='configure':
                if not args.input: fail('$.input')
                data=store.configure(decode(read_input(args.input)),args.dry_run)
                result=envelope(data=data); result['changed']=data['changed'] and data['applied']; rc=0
            elif args.command in ('enable','disable'):
                if not args.harness: fail('$.harness')
                data=store.toggle(args.harness,args.command=='enable',args.dry_run)
                result=envelope(data=data); result['changed']=data['changed'] and data['applied']; rc=0
            elif args.command=='bundle':
                if args.action in ('list','discover'):
                    result=envelope(data=store.list(args.action=='discover')); rc=0
                elif args.action in ('register','map','unregister'):
                    data=store.registry_change(args.action,decode(read_input(args.input)) if args.input else None,args.bundle,args.confirm,args.dry_run)
                    result=envelope(data=data); result['changed']=bool(data.get('applied')); rc=0
                elif args.action=='provision':
                    result,rc=managed(args,store)
                else: fail('$.action')
            elif args.command=='scope':
                if args.action=='create' and args.input:
                    data=store.scope_create(decode(read_input(args.input)),args.dry_run)
                elif args.action=='close' and args.scope:
                    data=store.scope_close(args.scope,args.dry_run)
                elif args.action=='list':
                    data=store.scope_list()
                elif args.action=='manifest':
                    result,rc=managed(args,store); data=None
                else: fail('$.action')
                if data is not None:
                    result=envelope(data=data); result['changed']=data.get('changed',False); result['scope_id']=data.get('scope_id'); rc=0
            elif args.command=='pending' and not args.scope:
                data=KnowledgeService(store,validate_snapshot).operator_pending()
                result=envelope(data=data); result['pending']=data['pending_registry'] or bool(data['bundles']); rc=0
            elif args.command=='recover' and not args.bundle:
                # Operator registry journal recovery.
                data=store.recover_registry(args.transaction,args.strategy,args.dry_run)
                result=envelope(data=data); result['changed']=data.get('changed',False); rc=0
                if not args.dry_run and not result['changed']: result['status']='no-op'
            elif args.command=='query' and args.input:
                obj=validate('Query',decode(read_input(args.input)))
                scoped=store.scope_read(obj['scope_id'])
                if not set(obj.get('bundle_ids',scoped['scope']['bundle_ids']))<=set(scoped['scope']['bundle_ids']): fail('$.bundle_ids','SCOPE_DENIED')
                if obj.get('source_only') or scoped['scope']['source_only']:
                    from knowledge_query import candidates
                    result=envelope(data=candidates(obj,scoped['scope'],[],{})); rc=0
                else:
                    result,rc=managed(args,store)
            else:
                result,rc=managed(args,store)
        except ContractError as e:
            if e.code in ('DIGEST_CONFLICT','GENERATION_CONFLICT','LOCK_TIMEOUT','FOREIGN_MODIFICATION','AMBIGUOUS_MAPPING','STALE_CURSOR'):
                status,rc='conflict',3
            elif e.code=='PENDING_INTENT': status,rc='pending-recovery',3
            elif e.code=='DISABLED': status,rc='disabled',2
            elif e.code=='NOT_FOUND': status,rc='not-found',2
            elif e.code in ('SCOPE_DENIED','CLASSIFICATION_DENIED'): status,rc='denied',2
            elif e.code in ('DEPENDENCY_MISSING','UNSUPPORTED_VERSION','UNSUPPORTED_FILESYSTEM','MIGRATION_REQUIRED','VALIDATION_FAILED','EVIDENCE_UNAVAILABLE','BASELINE_MISMATCH','PROTECTED_CONTENT','LIMIT_EXCEEDED'): status,rc='blocked',4
            else: status,rc='invalid',2
            result=envelope(status,e.code,field=e.field); result['pending']=status=='pending-recovery'
        except (OSError,ValueError): result=envelope('error','IO_FAILURE'); rc=5
    seen=set()
    for notice in notices:
        if isinstance(notice.message,KnowledgePermissionWarning):
            code,message=notice.message.code,str(notice.message)
            if (code,message) not in seen:
                seen.add((code,message)); result['warnings'].append({'code':code,'message':message})
        else:
            warnings.showwarning(notice.message,notice.category,notice.filename,notice.lineno)
    print(json.dumps(result,ensure_ascii=True,sort_keys=True)); return rc

if __name__=='__main__': sys.exit(main())
