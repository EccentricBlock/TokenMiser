#!/usr/bin/env python3
"""Candidate-visible stdio bridge; contains no oracle or backend truth."""
import json
import socket
import sys

EVENTS={"SessionStart","SessionEnd","SubagentStart","SubagentStop","PreToolUse","PostToolUse","PostToolUseFailure"}
FIELDS=("hook_event_name","session_id","agent_id","agent_type","tool_use_id","tool_name","model","effort","source")

LIMIT=262144


def exchange(raw, path='/bridge/task.sock',timeout=3):
    if len(raw)>LIMIT:raise ValueError('request bound')
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout);sock.connect(path);sock.sendall(raw.rstrip(b'\n')+b'\n');sock.shutdown(socket.SHUT_WR)
        with sock.makefile('rb') as f:
            reply=f.readline(LIMIT+1)
    if len(reply)>LIMIT:raise ValueError('response bound')
    return reply


def main(graph=False,ide=None):
    for raw in iter(lambda:sys.stdin.buffer.readline(LIMIT+1),b''):
        try:
            reply=exchange(json.dumps({'tm_graph':strict(raw)},ensure_ascii=True).encode() if graph else json.dumps({'tm_ide':ide,'request':strict(raw)},ensure_ascii=True).encode() if ide else raw)
            if reply:sys.stdout.buffer.write(reply);sys.stdout.buffer.flush()
        except (OSError,ValueError):
            # Transport failure is not a successful or denied task operation.
            return 2
    return 0


def strict(raw):
    def pairs(items):
        obj={}
        for key,value in items:
            if key in obj:raise ValueError('duplicate key')
            obj[key]=value
        return obj
    def invalid(_):raise ValueError('nonfinite value')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)


def hook():
    # Forward only host coordinate fields, not prompts, credentials or tool payloads.
    try:
        raw=sys.stdin.buffer.read(LIMIT+1)
        if len(raw)>LIMIT:raise ValueError('hook input bound')
        obj=strict(raw)
        if not isinstance(obj,dict) or obj.get('hook_event_name') not in EVENTS:raise ValueError('invalid hook')
        projection={k:obj[k] for k in FIELDS if k in obj}
        if obj.get('tool_name') in ('Read','Edit','Write','Grep','Glob','Skill','Bash') or isinstance(obj.get('tool_name'),str) and obj['tool_name'].startswith(('mcp__tm_fixture_tasks__','mcp__tm_fixture_graph__','mcp__ide__','mcp__claude-vscode__')):
            projection['tool_input']=obj.get('tool_input')
        reply=exchange(json.dumps({'tm_hook':projection},ensure_ascii=True).encode())
        if json.loads(reply)!={'recorded':True}:raise ValueError('observation unavailable')
    except (OSError,ValueError,TypeError,RecursionError):
        print('TokenMiser fixture hook observation unavailable.',file=sys.stderr)
    return 0


if __name__=='__main__':sys.exit(hook() if sys.argv[1:]==['hook'] else main(sys.argv[1:]==['graph']) if sys.argv[1:] in ([],['graph']) else main(ide=sys.argv[2]) if len(sys.argv)==3 and sys.argv[1]=='ide' and sys.argv[2] in ('ide','claude-vscode') else 2)
