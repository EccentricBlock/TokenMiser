"""Durable operator metadata and scoped admission, independent of OKF publication.

The registry/catalogue pair uses a recoverable intent. No bundle files are
created or adopted here. All callers are cooperative, not authenticated.
"""
from contextlib import contextmanager
from copy import deepcopy
import html
import os
from pathlib import Path
import re
import stat
from uuid import uuid4
from knowledge_publish import PrivateTree, b64, unb64
from knowledge_schema import canonical, decode, digest, fail, validate, check, UUID, ID
from knowledge_state import configure_plan, config_policy, registry_policy, scope_plan, physical, overlap

EMPTY = {'schema':1,'generation':0,'bundles':[],'repositories':[]}


def mkdir_private(path):
    """Create only missing components, checking every descriptor and fsyncing parents."""
    p=Path(path)
    physical(p)
    fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC)
    try:
        for i,part in enumerate(p.parts[1:]):
            final=i==len(p.parts)-2
            try: child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=fd)
            except FileNotFoundError:
                try: os.mkdir(part,0o700,dir_fd=fd); os.fsync(fd)
                except FileExistsError: pass
                child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=fd)
            st=os.fstat(child)
            if (final and (st.st_uid!=os.getuid() or st.st_mode&0o077)) or (not final and (st.st_uid not in (0,os.getuid()) or st.st_mode&0o022 and not(st.st_uid==0 and st.st_mode&stat.S_ISVTX))):
                os.close(child); fail('$.root','SCOPE_DENIED')
            os.close(fd); fd=child
    finally: os.close(fd)


def local_mount(path):
    """Conservative mount type check; does not attest physical durability."""
    p=Path(path); matches=[]
    def unescape(s): return re.sub(r'\\([0-7]{3})',lambda m:chr(int(m[1],8)),s)
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        pre,post=line.split(' - ',1); mount=Path(unescape(pre.split()[4])); kind=post.split()[0]
        if p==mount or mount in p.parents: matches.append((len(mount.parts),kind))
    if not matches or max(matches)[1] not in {'ext4','ext3','ext2','xfs','btrfs','f2fs','zfs','overlay','tmpfs'}: fail('$.root','UNSUPPORTED_FILESYSTEM')
    return max(matches)[1]


def safe_title(text):
    # No links, markup, multiline instructions or HTML in the generated catalogue.
    return html.escape(' '.join(text.split()),quote=True).replace('[','&#91;').replace(']','&#93;').replace('`','&#96;').replace('*','&#42;').replace('_','&#95;').replace('\\','&#92;')


def catalogue(registry):
    lines=['# Registered knowledge bundles','','Operator catalogue; entries are registrations, not validation or access grants.','']
    for item in sorted(registry['bundles'],key=lambda x:x['slug']):
        lines.append(f"- [{safe_title(item['title'])}]({item['slug']}/index.md) — {safe_title(item['description'])}" + ('' if item['enabled'] else ' (disabled)'))
    return ('\n'.join(lines)+'\n').encode()


class OperatorStore:
    def __init__(self,locations):
        self.paths={k:Path(v) for k,v in locations.items()}
        self.state=PrivateTree(self.paths['state']); self.cfg=PrivateTree(self.paths['config'].parent)
    def _read(self,tree,name):
        try: return tree.read(name)
        except FileNotFoundError: return None
    def config(self):
        raw=self._read(self.cfg,'config.json')
        if raw is None: return None,None
        obj=decode(raw)
        if type(obj) is dict and obj.get('schema')!=1: fail('$.schema','UNSUPPORTED_VERSION')
        return raw,config_policy(obj,self.paths)
    def _registry(self,config):
        raw=self._read(self.state,'registry.json')
        if raw is None: return None,deepcopy(EMPTY)
        obj=decode(raw)
        if type(obj) is dict and obj.get('schema')!=1: fail('$.schema','UNSUPPORTED_VERSION')
        return raw,registry_policy(obj,config,self.paths)
    def _intent(self):
        raw=self._read(self.state,'registry-intent.json')
        return raw,decode(raw) if raw else None
    def _clear(self):
        if self._read(self.state,'bootstrap.json') is not None: fail('$.bootstrap','PENDING_INTENT')
        _,intent=self._intent()
        if intent and intent.get('state')=='intent': fail('$.registry','PENDING_INTENT')
    def _validate_roots(self,config):
        for p in (self.paths['state'],self.paths['config'].parent,Path(config['content_root'])): local_mount(p)
    @contextmanager
    def locked(self,*,shared=False):
        with self.state.lock(shared=shared): yield
    def configure(self,request,dry_run=False,inject=lambda _:None):
        raw,old=self.config()
        bootstrap=self._read(self.state,'bootstrap.json')
        # A repeat of the exact initial request is the explicit recovery path,
        # including a crash after config was committed but before marker cleanup.
        initial=(raw is None or bootstrap is not None)
        if initial:
            plan=configure_plan(None,request,self.paths)
            config=plan['config']; self._validate_roots(config)
            if any(h['bundle_ids'] or h['repository_ids'] for h in config['harnesses']): fail('$.harnesses','AMBIGUOUS_MAPPING')
            content=PrivateTree(config['content_root']); marker=canonical({'schema':1,'request_digest':digest(request),'config_digest':digest(config),'content_root':str(content.root)})
            if bootstrap is not None and bootstrap!=marker: fail('$.bootstrap','PENDING_INTENT')
            if raw is not None and raw!=canonical(config): fail('$.bootstrap','FOREIGN_MODIFICATION')
            trees=((self.state,{'bootstrap.json','registry.json'}),(self.cfg,{'config.json'}),(content,{'index.md'}))
            # Preflight all existing roots before creating anything. Only a
            # durable matching bootstrap marker permits known partial files.
            if bootstrap is None:
                for tree,_ in trees:
                    if tree.root.exists():
                        with tree.directory() as fd:
                            if os.listdir(fd): fail('$.root','FOREIGN_MODIFICATION')
            if dry_run: return dict(plan,pending_bootstrap=bootstrap is not None)
            for tree,_ in trees: mkdir_private(tree.root)
            with self.locked():
                actual=self.state.read('bootstrap.json'); cfgraw=self.cfg.read('config.json')
                if actual is None:
                    # Another initialiser may have completed while we waited.
                    if cfgraw is not None: fail('$.expected_digest','DIGEST_CONFLICT')
                    for tree,_ in trees:
                        with tree.directory() as fd:
                            if os.listdir(fd): fail('$.root','FOREIGN_MODIFICATION')
                    self.state.replace('bootstrap.json',None,marker); inject('bootstrap-marker')
                elif actual!=marker: fail('$.bootstrap','PENDING_INTENT')
                for tree,allowed in trees:
                    with tree.directory() as fd:
                        if not set(os.listdir(fd))<=allowed: fail('$.bootstrap','FOREIGN_MODIFICATION')
                steps=((self.state,'registry.json',canonical(EMPTY)),(content,'index.md',catalogue(EMPTY)),(self.cfg,'config.json',canonical(config)))
                # Validate all existing bytes before effecting any additional writes.
                for tree,name,value in steps:
                    if tree.read(name) not in (None,value): fail('$.bootstrap','FOREIGN_MODIFICATION')
                for tree,name,value in steps:
                    current=tree.read(name)
                    if current is None: tree.replace(name,None,value)
                    inject('bootstrap:'+name)
                self.state.replace('bootstrap.json',marker,None)
                return dict(plan,applied=True,pending_bootstrap=False)
        plan=configure_plan(old,request,self.paths)
        if dry_run: return plan
        self._validate_roots(plan['config'])
        with self.locked():
            self._clear()
            actual,current=self.config()
            if actual!=raw: fail('$.expected_digest','DIGEST_CONFLICT')
            plan=configure_plan(current,request,self.paths)
            _,reg=self._registry(plan['config'])
            registry_policy(reg,plan['config'],self.paths)
            if any(not set(h['bundle_ids'])<={b['id'] for b in reg['bundles']} or not set(h['repository_ids'])<={r['id'] for r in reg['repositories']} for h in plan['config']['harnesses']): fail('$.harnesses','AMBIGUOUS_MAPPING')
            self.cfg.replace('config.json',raw,canonical(plan['config']))
            return dict(plan,applied=True)
    def status(self,harness=None):
        raw,config=self.config(); _,intent=self._intent()
        result={'enabled':False,'effective_available':False,'config_present':raw is not None,'pending_registry':bool(intent and intent.get('state')=='intent') or self._read(self.state,'bootstrap.json') is not None}
        if config:
            result['enabled']=config['enabled']; result['config_digest']=digest(config)
            if harness:
                entry=next((h for h in config['harnesses'] if h['root']==str(Path(harness))),None)
                result['harness_enabled']=bool(entry and entry['enabled']); result['metadata_enabled']=bool(config['enabled'] and entry and entry['enabled'])
        return result
    def toggle(self,harness,enabled,dry_run=False):
        _,config=self.config()
        if config is None: fail('$.config','NOT_FOUND')
        h=next((h for h in config['harnesses'] if h['root']==str(Path(harness or ''))),None)
        if h is None: fail('$.harness','NOT_FOUND')
        entries=deepcopy(config['harnesses'])
        for entry in entries:
            if entry['id']==h['id']: entry['enabled']=enabled
        return self.configure({'schema':1,'expected_digest':digest(config),'patch':{'harnesses':entries}},dry_run)
    def _require(self):
        self._clear()
        _,config=self.config()
        if config is None: fail('$.config','NOT_FOUND')
        self._clear(); self._validate_roots(config)
        raw,reg=self._registry(config)
        if raw is None: fail('$.registry','FOREIGN_MODIFICATION')
        tree=PrivateTree(config['content_root'])
        if tree.read('index.md')!=catalogue(reg): fail('$.catalogue','FOREIGN_MODIFICATION')
        return config,raw,reg,tree
    def list(self,discover=False):
        if self.config()[0] is None: return {'generation':0,'bundles':[],'repositories':[],'candidates':[]}
        with self.locked():
            config,_,reg,tree=self._require()
            data=deepcopy(reg)
            if discover:
                slugs={b['slug'] for b in reg['bundles']}
                with tree.directory() as fd:
                    names=os.listdir(fd)
                    if len(names)>config['limits']['scan_files']: fail('$.catalogue','LIMIT_EXCEEDED')
                    data['candidates']=[n for n in sorted(names) if n not in slugs and re.fullmatch(r'[a-z0-9][a-z0-9-]{0,62}',n) and stat.S_ISDIR(os.stat(n,dir_fd=fd,follow_symlinks=False).st_mode)]
            return data
    def registry_change(self,action,request=None,bundle=None,confirm=None,dry_run=False,inject=lambda _:None):
        with self.locked():
            config,raw,reg,tree=self._require(); new=deepcopy(reg)
            with self.state.directory() as fd:
                if any(name.startswith('provision-') and name.endswith('.json') for name in os.listdir(fd)): fail('$.provision','PENDING_INTENT')
            if action in ('register','map'):
                # Envelope is explicit; no implicit mapping from remotes or folders.
                if type(request) is not dict or set(request)!={'schema','expected_generation','record'} or type(request['schema']) is not int or request['schema']!=1 or type(request['expected_generation']) is not int or request['expected_generation']!=reg['generation']: fail('$.expected_generation','GENERATION_CONFLICT')
                record=request['record']; validate('Bundle' if action=='register' else 'Repository',record)
                if action=='register':
                    if any(b['id']==record['id'] or b['slug']==record['slug'] for b in reg['bundles']): fail('$.record','DIGEST_CONFLICT')
                    # Registration never adopts a pre-existing bundle or creates native content.
                    with tree.directory() as fd:
                        try: os.stat(record['slug'],dir_fd=fd,follow_symlinks=False)
                        except FileNotFoundError: pass
                        else: fail('$.record.slug','FOREIGN_MODIFICATION')
                    new['bundles'].append(record)
                else:
                    if any(r['id']==record['id'] for r in reg['repositories']): fail('$.record','DIGEST_CONFLICT')
                    new['repositories'].append(record)
            elif action=='unregister':
                check(UUID,bundle,'$.bundle')
                record=next((b for b in reg['bundles'] if b['id']==bundle),None)
                if record is None: fail('$.bundle','NOT_FOUND')
                if any(bundle in h['bundle_ids'] for h in config['harnesses']): fail('$.bundle','SCOPE_DENIED')
                new['bundles']=[b for b in reg['bundles'] if b['id']!=bundle]
            else: fail('$.action')
            new['generation']+=1; registry_policy(new,config,self.paths)
            plan={'action':action,'before_generation':reg['generation'],'registry':new,'config_digest':digest(config)}
            confirmation=digest(plan)
            if dry_run: return {'plan':plan,'confirm':confirmation,'applied':False}
            if confirmation!=confirm: fail('$.confirm','DIGEST_CONFLICT')
            old_intent,_=self._intent()
            intent={'schema':1,'id':uuid4().hex,'state':'intent','config_digest':digest(config),'before_registry':b64(raw),'after_registry':b64(canonical(new)),'before_catalogue':b64(catalogue(reg)),'after_catalogue':b64(catalogue(new))}
            encoded=canonical(intent)
            inject('before-intent'); self.state.replace('registry-intent.json',old_intent,encoded); inject('after-intent')
            receipt=self._recover(config,tree,encoded,intent,'forward',inject)
            return dict(receipt,registry=new,applied=True)
    def _recover(self,config,tree,raw,intent,strategy,inject=lambda _:None):
        if set(intent)!={'schema','id','state','config_digest','before_registry','after_registry','before_catalogue','after_catalogue'} or intent['schema']!=1 or intent['config_digest']!=digest(config): fail('$.intent','FOREIGN_MODIFICATION')
        before,after=unb64(intent['before_registry']),unb64(intent['after_registry']); bc,ac=unb64(intent['before_catalogue']),unb64(intent['after_catalogue'])
        old,new=decode(before),decode(after); registry_policy(old,config,self.paths); registry_policy(new,config,self.paths)
        if new['generation']!=old['generation']+1 or bc!=catalogue(old) or ac!=catalogue(new): fail('$.intent','FOREIGN_MODIFICATION')
        actual=self.state.read('registry.json'); cat=tree.read('index.md')
        if actual not in (before,after) or cat not in (bc,ac): fail('$.intent','FOREIGN_MODIFICATION')
        self.state.replace('registry.json',actual,after if strategy=='forward' else before); inject('registry')
        tree.replace('index.md',cat,ac if strategy=='forward' else bc); inject('catalogue')
        terminal=dict(intent,state='committed' if strategy=='forward' else 'rolled-back')
        self.state.replace('registry-intent.json',raw,canonical(terminal)); inject('terminal')
        return {'transaction_id':intent['id'],'state':terminal['state'],'generation':(new if strategy=='forward' else old)['generation']}
    def recover_registry(self,transaction,strategy,dry_run=False):
        if strategy not in ('forward','rollback'): fail('$.strategy')
        with self.locked():
            _,config=self.config(); raw,intent=self._intent()
            if not config or not intent or intent.get('id')!=transaction: fail('$.transaction','NOT_FOUND')
            if intent['state']!='intent': return {'state':intent['state'],'transaction_id':transaction}
            self._validate_roots(config)
            if dry_run: return {'transaction_id':transaction,'strategy':strategy,'applied':False}
            return self._recover(config,PrivateTree(config['content_root']),raw,intent,strategy)
    def scope_create(self,scope,dry_run=False):
        with self.locked():
            config,_,reg,_=self._require(); plan=scope_plan(scope,config,reg,self.paths)
            if dry_run: return plan
            mkdir_private(self.paths['state']/'scopes'); tree=PrivateTree(self.paths['state']/'scopes'); name=scope['assignment_id']+'.json'
            raw=tree.read(name); record={'schema':1,'scope':scope,'closed':False}
            if raw is not None:
                if decode(raw)!=record: fail('$.assignment_id','DIGEST_CONFLICT')
                return dict(plan,applied=True)
            tree.replace(name,None,canonical(record)); return dict(plan,applied=True)
    def _scope(self,ident,config,reg,allow_closed=False):
        check(ID,ident,'$.scope'); tree=PrivateTree(self.paths['state']/'scopes'); raw=self._read(tree,ident+'.json')
        if raw is None: fail('$.scope','NOT_FOUND')
        record=decode(raw)
        if set(record)!={'schema','scope','closed'} or record['schema']!=1 or type(record['closed']) is not bool: fail('$.scope')
        if record['closed'] and not allow_closed: fail('$.scope','SCOPE_DENIED')
        if record['scope']['assignment_id']!=ident: fail('$.scope','SCOPE_DENIED')
        return tree,raw,record
    def scope_read(self,ident):
        with self.locked():
            config,_,reg,_=self._require(); _,_,record=self._scope(ident,config,reg)
            return scope_plan(record['scope'],config,reg,self.paths)
    def scope_close(self,ident,dry_run=False):
        with self.locked():
            config,_,reg,_=self._require(); tree,raw,record=self._scope(ident,config,reg,allow_closed=True)
            if not dry_run: tree.replace(ident+'.json',raw,canonical(dict(record,closed=True)))
            return {'scope_id':ident,'closed':not dry_run}
