#!/usr/bin/env python3
"""Capture candidate native compatibility evidence in an operator-owned disposable account.

Does not approve a compatibility record, install anything, start/stop a daemon explicitly,
or write client configuration. The native help/config/MCP calls themselves may start it.
"""
import argparse
import os
from pathlib import Path
import sys
import json
from cbm import digest, home_paths, run_bounded, root_identity, QUERY, SETTINGS
from cbm_state import checked, load, encode
from cbm_protocol import Session


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--binary',required=True);p.add_argument('--sha256',required=True)
    p.add_argument('--cache',required=True);p.add_argument('--runtime',required=True)
    p.add_argument('--root',required=True);p.add_argument('--protocol',default='2025-03-26')
    p.add_argument('--confirm-disposable-account',action='store_true',required=True)
    p.add_argument('--schemas',action='store_true',help='Active MCP handshake; may start a native daemon')
    p.add_argument('--tool-profile',choices=('scout','analysis'),help='Optional candidate profile; must be verified for this exact binary')
    args=p.parse_args(argv)
    try:
        home,_=home_paths();binary=checked(Path(args.binary));cache=checked(Path(args.cache));runtime=checked(Path(args.runtime))
        if digest(binary)!=args.sha256:raise ValueError('binary digest mismatch')
        if any(home not in x.parents or not x.is_dir() or x.stat().st_uid!=os.getuid() or x.stat().st_mode&0o077 for x in (cache,runtime)) or cache==runtime or cache in runtime.parents or runtime in cache.parents:
            raise ValueError('separate existing private disposable cache/runtime directories required')
        if load(cache/'config.json').get('ui_enabled') is not False:raise ValueError('disable UI before any native invocation')
        ident=root_identity(args.root,home)
        root=Path(ident['path'])
        if any(root==x or root in x.parents or x in root.parents for x in (cache,runtime)):raise ValueError('overlapping disposable paths')
        env={k:v for k,v in os.environ.items() if not k.startswith('CBM_')}
        env.update({'CBM_CACHE_DIR':str(cache),'CBM_RUNTIME_DIR':str(runtime),'CBM_ALLOWED_ROOT':str(root),'CBM_WORKERS':'4','CBM_LOG_LEVEL':'warn','CBM_DIAGNOSTICS':'false'})
        report={'candidate_sha256':args.sha256,'approved':False,'warning':'disposable native observations, not production approval','commands':[]}
        for cmd in (['--help'],['--version'],['daemon','--help'],['daemon','status'],['config','list'],*(['config','get',k] for k in SETTINGS),['daemon','status']):
            code,out=run_bounded([str(binary),*cmd],env,str(root),10)
            report['commands'].append({'argv':cmd,'exit':code,'stdout':out})
        if args.tool_profile and not args.schemas:raise ValueError('--tool-profile requires --schemas')
        if args.schemas:
            frontend_args=['--tool-profile='+args.tool_profile] if args.tool_profile else []
            report['frontend_args']=frontend_args
            with Session([str(binary),*frontend_args],str(root),env,protocol=args.protocol,total_timeout=180) as session:
                tools=session.tools();report['protocol']=session.protocol;report['schemas']=tools
                report['candidate_query_names']=[n for n in QUERY if n in tools]
        print(encode(report).decode(),end='');return 0
    except (ValueError,OSError,TimeoutError,EOFError,KeyError,TypeError) as exc:
        print('Preflight incomplete: '+str(exc),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
