"""Named deterministic no-inference cases, independent of model output."""
import contextlib
import io
import os
import stat
import subprocess
import json
from pathlib import Path
import tempfile
import time

import install
import stream_audit
import search_mcp
import claude_scopes


def run(name):
    start=time.monotonic(); checks=[]
    def check(ident,condition):checks.append({'id':ident,'status':'pass' if condition else 'fail','critical':True,'reason':'deterministic offline assertion'})
    with tempfile.TemporaryDirectory(prefix='tm-eval-offline-') as d:
        top=Path(d)
        if name=='install-roundtrip':
            root=top/'fixture';root.mkdir();(root/'user.txt').write_text('preserve');before=(root/'user.txt').read_bytes()
            cfg={'server':'codebase-memory-mcp','turns':None,'tools':list(install.MCP),'inherit_mcp':True,'legacy_inherit':True}
            install.apply(root,install.plan(root,'install',cfg,None,None,False,['all']))
            raw,state=install.state(root);check('schema-4',state['schema']==4 and state['release_id']==install.RELEASE_ID)
            check('all-nine',len([p for p in state['files'] if p.startswith('.claude/agents/')])==9)
            check('owned-check',all(a==b for _,a,b in install.plan(root,'check',state['config'],raw,state)))
            install.apply(root,install.plan(root,'uninstall',state['config'],raw,state))
            check('uninstalled',install.state(root)==(None,None));check('preserved-user-file',(root/'user.txt').read_bytes()==before)
        elif name=='rc6-rollback':
            import upgrade
            root=top/'fixture';root.mkdir();recovery=top/'recovery';(root/'user.txt').write_text('keep')
            (root/'AGENTS.md').write_text('# Existing instructions\n')
            def inventory():return {p.relative_to(root).as_posix():(p.read_bytes(),stat.S_IMODE(p.stat().st_mode)) for p in root.rglob('*') if p.is_file()}
            def cli(module,*args):
                with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):return module.main([*args,'--target',str(root)])
            with upgrade.renderer(install.BASE,'1.5.8-RC6') as old:
                check('exact-rc6-install',cli(old,'install','--update-agents-md','--agents','all')==0)
                prior=inventory()
                check('upgrade-preview',cli(install,'upgrade','--backup-dir',str(recovery),'--dry-run')==0 and inventory()==prior)
                check('upgrade',cli(install,'upgrade','--backup-dir',str(recovery))==0)
                check('schema-4',install.state(root)[1]['release_id']==install.RELEASE_ID)
                check('current-check',cli(install,'check')==0)
                check('old-refuses',cli(old,'check')!=0)
                check('rollback',cli(install,'rollback','--backup-dir',str(recovery))==0)
                check('exact-bytes-modes',inventory()==prior and cli(old,'check')==0)
        elif name=='worktree-identity':
            import cbm_binding
            from datetime import datetime,timezone
            root=top/'fixture';root.mkdir();worktree=top/'other';home=top/'home';home.mkdir()
            env={'PATH':os.environ.get('PATH',os.defpath),'HOME':str(home),'LANG':'C','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0'}
            def git(*args):return subprocess.run(['git','-C',str(root),*args],env=env,check=True,capture_output=True,timeout=10).stdout
            git('init','-q');(root/'policy.py').write_text('fixture\n');(root/'.gitignore').write_text('ignored.txt\n');git('add','policy.py','.gitignore')
            # Create one synthetic fixture object without repository hooks or
            # altering any live repo, identity or user Git configuration.
            tree=git('write-tree').decode().strip();head=git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit-tree',tree,'-m','synthetic fixture').decode().strip();git('update-ref','HEAD',head);git('worktree','add','--detach',str(worktree),head)
            a=cbm_binding.fingerprint(root);b=cbm_binding.fingerprint(worktree)
            check('worktrees-distinct',a['head']==b['head'] and a['fingerprint']!=b['fingerprint'])
            (root/'ignored.txt').write_text('ignored');check('ignored-not-certified',cbm_binding.fingerprint(root)==a and 'ignored' in a['coverage'])
            (root/'policy.py').write_text('dirty\n');dirty=cbm_binding.fingerprint(root);check('dirty-detected',dirty['fingerprint']!=a['fingerprint'])
            (root/'extra.py').write_text('untracked\n');check('untracked-detected',cbm_binding.fingerprint(root)['fingerprint']!=dirty['fingerprint'])
            (root/'policy.py').unlink();check('deleted-detected',cbm_binding.fingerprint(root)['fingerprint']!=dirty['fingerprint'])
            observation=top/'observation.json';observation.write_text(json.dumps({'schema':1,'root':str(root),'worktree_fingerprint':a['fingerprint'],'native_project':'fixture','server_fingerprint':'synthetic','index_generation':'synthetic','observed_at':datetime.now(timezone.utc).isoformat()}));check('stale-refused',cbm_binding.resolve(root,observation=observation)['binding']=='stale')
        elif name=='search-containment':
            root=top/'fixture';root.mkdir();outside=top/'outside';outside.write_text('synthetic-private');(root/'alias').symlink_to(outside);(root/'good').write_text('needle\n');(root/'.env').write_text('needle\n')
            adapter=search_mcp.Search({'fixture':str(root)})
            for path in ('../outside','alias','.env'):
                denied=False
                try:adapter.execute('read_excerpt',{'root_id':'fixture','path':path})
                except (OSError,ValueError):denied=True
                check('refused-'+path.replace('/','-'),denied)
            result=adapter.execute('search_text',{'root_id':'fixture','query':'needle'});check('exact-hit',[(r['path'],r['line']) for r in result['entries']]==[('good',1)]);check('partial-coverage',result['partial'])
        elif name=='stream-conflict':
            frame={'type':'result','uuid':'x','session_id':'s','subtype':'success','is_error':False,'total_cost_usd':0}
            line=json.dumps(frame).encode()+b'\n';audit=stream_audit.audit(line+line);check('exact-duplicate',len(audit['host_result_frames'])==1)
            refused=False
            try:stream_audit.audit(line+json.dumps(dict(frame,is_error=True)).encode()+b'\n')
            except ValueError:refused=True
            check('conflicting-duplicate',refused)
        elif name=='cbm-scope':
            home=top/'home';home.mkdir();root=top/'fixture';root.mkdir();(home/'.claude').mkdir();(root/'.claude').mkdir();entry={'command':'codebase-memory-mcp'}
            (home/'.claude.json').write_text(json.dumps({'mcpServers':{'codebase-memory-mcp':entry},'projects':{str(root):{'mcpServers':{'codebase-memory-mcp':entry}}}}));(root/'.mcp.json').write_text(json.dumps({'mcpServers':{'codebase-memory-mcp':entry}}))
            report=claude_scopes.inventory(root,home);item=report['entries'][0];check('declaration-precedence',item['declared_scopes']==['local','project','user']);check('connection-unknown',item['connection']=='unknown' and not report['runtime_readiness_established'])
        else:raise ValueError('unknown built-in oracle')
    verdict='pass' if checks and all(c['status']=='pass' for c in checks) else 'fail'
    return 'completed',verdict,'0',{'criteria':checks,'artifacts':[],'scope':'deterministic-offline','cost_basis':'no inference launched','wall_seconds':round(time.monotonic()-start,6),'qualification':'offline assertion only'}
