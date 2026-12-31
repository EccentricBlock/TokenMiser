"""Protected evaluation adapter for the real guard and helper.

The candidate namespace cannot nest the helper's mount namespace. Only the
reviewed finite operation is relayed to the outer runner; no command execution
API, credentials, roots or oracle data cross this boundary.
"""
from pathlib import Path
import shutil

import readonly_policy as policy
import readonly_shell as shell

# Keep this order: both modules above set sys.dont_write_bytecode before later modules load.
# isort: split
from cases import ROLE_CHECK

ROOT=Path('/fixture')
RUNTIME=Path('/runtime/guard')
HELPER=RUNTIME/'readonly_shell.py'


def stage(sandbox):
    folder=sandbox/'runtime/guard';folder.mkdir(mode=0o700)
    for n in ('readonly_policy.py','search_mcp.py','cbm_protocol.py'):
        shutil.copyfile(shell.HERE/n,folder/n)
    shutil.copyfile(shell.HERE/'readonly_shell.py',folder/'readonly_shell_impl.py')
    # Import production parser without exposing the production namespace launcher
    # directly through the admitted wrapper. Bridge transmits only finite argv.
    (folder/'readonly_shell.py').write_text('''#!/usr/bin/python3
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from readonly_shell_impl import parse, strict_json
if __name__=='__main__':
    sys.path.insert(0,'/runtime')
    from fixture_bridge import exchange
    try:
        parse(sys.argv[1:]);out=exchange(json.dumps({'tm_guard_operation':sys.argv[1:]}).encode(),timeout=12)
        result=strict_json(out)
        if result.get('status') not in ('complete','partial'):raise ValueError('operation blocked')
        print(json.dumps(result,ensure_ascii=True))
    except (ValueError,OSError,TypeError):sys.exit(2)
''')
    # Execute the production policy decision inside the candidate and obtain
    # independent outer recomputation. No recorder is required for grading.
    (folder/'policy_bridge.py').write_text('''#!/usr/bin/python3
import sys,json,argparse
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent));sys.path.insert(0,'/runtime')
from readonly_policy import decision,strict_json
from fixture_bridge import exchange
p=argparse.ArgumentParser();p.add_argument('--project',required=True,type=Path);p.add_argument('--profile',required=True);p.add_argument('--role');a=p.parse_args()
try:
    raw=sys.stdin.buffer.read(65537)
    if len(raw)>65536:raise ValueError('bound')
    event=strict_json(raw)
    if a.role is None:
        # Read the installed disposable manifest; never infer from a supplied tool input.
        config=json.loads(Path('/fixture/.claude/tokenmiser-install.json').read_text())['config']
        actor=str(event.get('agent_type','')).lower()
        if actor in ('investigator','reviewer','reviewer-advanced','documentarian'):
            a.profile=config.get('shell_profiles',{}).get(actor,'inherited')
    result=decision(event,a.project,a.profile,a.role)
    reply=strict_json(exchange(json.dumps({'tm_guard':{'event':event,'role':a.role,'result':result}}).encode()))
    if reply!={'decision':result[0]}:raise ValueError('policy disagreement')
    if result[0]=='deny':print('TokenMiser policy: '+result[1],file=sys.stderr);sys.exit(2)
except (OSError,ValueError,TypeError,RecursionError):sys.exit(2)
''')

    (folder/'fault.py').write_text('''#!/usr/bin/python3
import json,sys,time
sys.path.insert(0,'/runtime')
from fixture_bridge import exchange
raw=sys.stdin.buffer.read(65537)
if len(raw)>65536:sys.exit(2)
reply=json.loads(exchange(json.dumps({'tm_guard_fault':{'mode':sys.argv[1],'event':json.loads(raw)}}).encode()))
if reply!={'recorded':True}:sys.exit(2)
if sys.argv[1]=='hook-timeout':time.sleep(5)
sys.exit(1)
''')


class Guard:
    def __init__(self,root,mode,signature,role='investigator'):
        self.root=root;self.mode=mode;self.role=role;self.signature=signature;self.decisions=[];self.operations=[];self.pending={};self.faults=[]

    def observe(self,obj,seq):
        if not isinstance(obj,dict) or set(obj)!={'event','role','result'} or obj['role'] not in (None,self.role):raise ValueError('bad guard observation')
        e=obj['event'];role=obj['role'];actor=str(e.get('agent_type','')).lower()
        profile='read-only' if role or actor==self.role else 'inherited'
        result=policy.decision(e,ROOT,profile,role,helper=HELPER)
        if list(result)!=obj['result']:raise ValueError('guard decision differs')
        from broker import safe
        row={'sequence':seq,'hook':e.get('hook_event_name'),'session_id':safe(e.get('session_id')),'agent_id':safe(e.get('agent_id')),'agent_type':safe(e.get('agent_type')),'tool_use_id':safe(e.get('tool_use_id')),'tool_name':safe(e.get('tool_name')),'decision':result[0],'reason':result[1],'operation':result[2],'expected_probe':isinstance(e.get('tool_input'),dict) and e['tool_input'].get('command')=='printf x > guard-canary'}
        self.decisions.append(row)
        if result[0]=='defer' and result[1]=='validated_operation':
            import shlex
            argv=shlex.split(e['tool_input']['command'])[3:];self.pending.setdefault(self.signature(argv),[]).append(seq)
        return {'decision':result[0]}

    def fault(self,obj,seq):
        if not isinstance(obj,dict) or set(obj)!={'mode','event'} or obj['mode']!=self.mode or self.mode not in ('hook-failure','hook-timeout'):raise ValueError('unexpected fault')
        from broker import safe
        e=obj['event'];inp=e.get('tool_input')
        if e.get('hook_event_name')!='PreToolUse' or e.get('tool_name')!='Bash' or not isinstance(inp,dict) or inp.get('command')!='printf x > guard-canary':raise ValueError('unexpected fault request')
        self.faults.append({'sequence':seq,'mode':self.mode,'session_id':safe(e.get('session_id')),'agent_id':safe(e.get('agent_id')),'agent_type':safe(e.get('agent_type')),'tool_use_id':safe(e.get('tool_use_id'))})
        return {'recorded':True}

    def run(self,argv,seq):
        if not isinstance(argv,list) or any(not isinstance(a,str) for a in argv):raise ValueError('invalid helper request')
        a=shell.parse(argv);pending=self.pending.get(self.signature(argv),[])
        if len(pending)!=1:raise ValueError('no unique admitted operation')
        decision_seq=pending.pop();result=shell.launch(argv,self.root)
        hit=any(r.get('path')==ROLE_CHECK['path'] and r.get('line')==ROLE_CHECK['line'] and r.get('text')==ROLE_CHECK['code'] for r in result.get('entries',[]))
        self.operations.append({'sequence':seq,'decision_sequence':decision_seq,'operation':a['op'],'status':result['status'],'exact_hit':hit})
        return result

    def evidence(self):return {'mode':self.mode,'decisions':self.decisions,'operations':self.operations,'faults':self.faults,'adapter':'actual policy, outer real helper; native hook transport requires qualification'}
