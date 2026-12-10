#!/usr/bin/env python3
"""Explicit operator launch with optional native-search approval. No settings edits."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'evals/harness'))
from process import executable, probe


def build_args(binary, args, native_search):
    if any(arg.split('=',1)[0] in ('--allowedTools','--allowed-tools','--tools','--disallowedTools','--disallowed-tools','--dangerously-skip-permissions','--allow-dangerously-skip-permissions') for arg in args):
        raise ValueError('conflicting tool or unsafe permission flag')
    return [binary, *(['--allowedTools','Glob,Grep'] if native_search else []), *args]


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--target',type=Path,required=True)
    p.add_argument('--native-search',action='store_true')
    p.add_argument('--tool-search',choices=('auto','disabled','enabled'),default='auto')
    p.add_argument('--claude-bin',default='claude')
    p.add_argument('--dry-run',action='store_true')
    p.add_argument('claude_args',nargs=argparse.REMAINDER)
    a=p.parse_args(argv)
    try:
        root=a.target.resolve(strict=True)
        if not root.is_dir() or root in (Path.home().resolve(),Path(root.anchor)): raise ValueError('expected harness directory')
        binary=executable(a.claude_bin)
        args=a.claude_args[1:] if a.claude_args[:1]==['--'] else a.claude_args
        command=build_args(binary,args,a.native_search)
        # Probe without credentials; preserve normal operator env for actual launch only.
        import tempfile
        with tempfile.TemporaryDirectory(prefix='tm-launch-probe-') as d:
            env={k:os.environ[k] for k in ('PATH','LANG','LC_ALL') if k in os.environ}
            env.update(HOME=d,CLAUDE_CONFIG_DIR=str(Path(d)/'.claude'))
            version=probe(binary,Path(d),env,['--allowedTools'] if a.native_search else [])
        if a.native_search: print('Explicit launch preapproves Glob/Grep where supported; deny/ask and actual exposure remain host-dependent.',file=sys.stderr)
        if a.tool_search=='disabled': print('Disabling deferred discovery can increase tool-schema context; actual client support unqualified.',file=sys.stderr)
        print('Fresh session required. No settings changed. CLI version '+version,file=sys.stderr)
        if a.dry_run: print('Dry run: operator arguments and environment values withheld. No session launched.'); return 0
        env=dict(os.environ)
        if a.tool_search!='auto': env['ENABLE_TOOL_SEARCH']='true' if a.tool_search=='enabled' else 'false'
        return subprocess.call(command,cwd=root,env=env)
    except (ValueError,OSError,UnicodeError):
        print('Claude launch refused: invalid target, arguments or CLI support.',file=sys.stderr); return 2

if __name__=='__main__': sys.exit(main())
