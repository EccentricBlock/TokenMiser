"""Bounded native stdio MCP bootstrap; never proxies agent sessions."""
import json
import os
import selectors
import subprocess
import time

MAX_FRAME = 2 * 1024 * 1024
MAX_TOTAL = 8 * 1024 * 1024


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate JSON key')
            result[key] = value
        return result
    def invalid(value):
        raise ValueError('invalid JSON constant')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


class Session:
    def __init__(self, argv, cwd, env, timeout=30, protocol='2025-03-26', total_timeout=900, negotiate=False, client_version='1.4.0'):
        self.timeout = timeout
        self.deadline = time.monotonic()+total_timeout
        self.protocol = protocol
        self.negotiate = negotiate
        self.client_version = client_version
        self.proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        self.sel = selectors.DefaultSelector()
        self.buffer = bytearray()
        self.total = 0
        self.seq = 0
        self.failed = False
        self.closed = False
        self.stdout_eof = False
        try:
            for pipe in (self.proc.stdout, self.proc.stderr, self.proc.stdin):
                os.set_blocking(pipe.fileno(), False)
            self.sel.register(self.proc.stdout, selectors.EVENT_READ, 'out')
            self.sel.register(self.proc.stderr, selectors.EVENT_READ, 'err')
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        try:
            reply = self.request('initialize', {'protocolVersion': self.protocol, 'capabilities': {},
                                               'clientInfo': {'name': 'tokenmiser-bootstrap', 'version': self.client_version}})
            selected = reply.get('protocolVersion')
            if self.negotiate and selected in ('2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25'):
                self.protocol = selected
            if selected != self.protocol or 'tools' not in reply.get('capabilities', {}):
                raise ValueError('unsupported protocol or tool capability')
            self.send({'jsonrpc': '2.0', 'method': 'notifications/initialized'}, time.monotonic()+self.timeout)
            return self
        except BaseException:
            self.close()
            raise

    def __exit__(self, *args):
        self.close()

    def close(self):
        # Never signal a process group or stop the shared daemon.
        if self.closed:return
        self.closed=True
        self.sel.close()
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=2)
        self.proc.stdout.close()
        self.proc.stderr.close()

    def pump(self, deadline):
        remaining = min(deadline,self.deadline)-time.monotonic()
        if remaining <= 0:
            raise TimeoutError('MCP deadline exceeded')
        events = self.sel.select(remaining)
        if not events:
            raise TimeoutError('MCP deadline exceeded')
        writable = False
        for key, _ in events:
            if key.data == 'in':
                writable = True
                continue
            data = os.read(key.fd, 65536)
            if not data:
                self.sel.unregister(key.fileobj)
                if key.data == 'out':
                    self.stdout_eof=True
                continue
            self.total += len(data)
            if self.total > MAX_TOTAL:
                raise ValueError('MCP session output budget exceeded')
            if key.data == 'out':
                self.buffer.extend(data)
                if len(self.buffer) > MAX_FRAME:
                    raise ValueError('MCP receive buffer exceeded')
        return writable

    def send(self, payload, deadline):
        data = (json.dumps(payload, allow_nan=False, separators=(',', ':'))+'\n').encode()
        if len(data) > MAX_FRAME:
            raise ValueError('MCP request too large')
        self.sel.register(self.proc.stdin, selectors.EVENT_WRITE, 'in')
        try:
            while data:
                if self.pump(deadline):
                    try:
                        data = data[os.write(self.proc.stdin.fileno(), data):]
                    except BlockingIOError:
                        continue
        finally:
            self.sel.unregister(self.proc.stdin)

    def request(self, method, params, timeout=None):
        if self.closed or self.failed:raise ValueError('MCP session unusable; close frontend')
        self.seq += 1
        ident = self.seq
        deadline = time.monotonic()+(self.timeout if timeout is None else timeout)
        try:
            self.send({'jsonrpc': '2.0', 'id': ident, 'method': method, 'params': params}, deadline)
            while True:
                if time.monotonic()>=min(deadline,self.deadline):raise TimeoutError('MCP deadline exceeded')
                i = self.buffer.find(b'\n')
                if i == -1:
                    if self.stdout_eof:raise EOFError('MCP frontend closed stdout')
                    self.pump(deadline)
                    continue
                line = bytes(self.buffer[:i]); del self.buffer[:i+1]
                msg = strict_json(line)
                if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0':
                    raise ValueError('invalid MCP frame')
                if 'method' in msg and 'id' not in msg:
                    continue
                if type(msg.get('id')) is not int or msg['id'] != ident or 'method' in msg:
                    raise ValueError('unexpected MCP response or server request')
                if 'error' in msg or not isinstance(msg.get('result'), dict):
                    raise ValueError('MCP request rejected or malformed')
                return msg['result']
        except TimeoutError:
            self.failed=True
            # Best effort only; caller must abandon the session and not retry uncertain jobs.
            try:
                self.send({'jsonrpc':'2.0','method':'notifications/cancelled',
                           'params':{'requestId':ident,'reason':'deadline'}}, time.monotonic()+0.2)
            except (OSError, ValueError, TimeoutError, EOFError):
                pass
            raise
        except BaseException:
            self.failed=True
            raise

    def tools(self):
        found = {}; cursor = None; seen = set()
        for _ in range(16):
            page = self.request('tools/list', {} if cursor is None else {'cursor':cursor})
            if not isinstance(page.get('tools'), list):
                raise ValueError('invalid tools/list')
            for tool in page['tools']:
                if not isinstance(tool,dict):raise ValueError('invalid tool description')
                name = tool.get('name'); schema = tool.get('inputSchema')
                if not isinstance(name, str) or name in found or not isinstance(schema, dict):
                    raise ValueError('invalid/duplicate tool schema')
                found[name] = schema
            cursor = page.get('nextCursor')
            if cursor is None:
                return found
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise ValueError('invalid or repeated tools cursor')
            seen.add(cursor)
        raise ValueError('tool pagination limit exceeded')

    def call(self, name, args, timeout=None):
        result = self.request('tools/call', {'name': name, 'arguments': args}, timeout)
        if result.get('isError', False) is not False:
            raise ValueError('tool returned error')
        if isinstance(result.get('structuredContent'), dict):
            return result['structuredContent']
        content = result.get('content')
        if not isinstance(content,list) or len(content) != 1 or not isinstance(content[0],dict) or content[0].get('type') != 'text' or not isinstance(content[0].get('text'),str):
            raise ValueError('unsupported tool result shape')
        obj = strict_json(content[0]['text'])
        if not isinstance(obj, dict):
            raise ValueError('tool result is not an object')
        return obj
