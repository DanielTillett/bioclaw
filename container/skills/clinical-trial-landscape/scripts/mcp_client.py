"""Synchronous MCP over Node stdio. Package with scripts/sync-skill-clients.py."""

import io
import json
import os
import selectors
import subprocess
import time
from pathlib import Path
from threading import Lock


class McpClient:
    RESPONSE_TIMEOUT_SECONDS = 120
    RAISE_ON_TOOL_ERROR = ("pubmed", "biorxiv", "openalex", "nlm")

    def __init__(self, server_name: str, server_dir: str | None = None):
        self.server_name = server_name
        self.server_dir = server_dir or self._find_server(server_name)
        self.msg_id = 0
        self.proc = None
        self._tool_name = None
        self._buffer = bytearray()
        self._call_lock = Lock()

    @staticmethod
    def _find_server(name: str) -> str:
        directory = f'{name}-mcp-server'
        mounted = Path('/tmp') / directory
        override = os.getenv(name.upper().replace('-', '_') + '_MCP_SERVER_PATH')
        candidates = [mounted]
        if override:
            candidates.append(Path(override))
        if name == 'fda':
            candidates.append((Path(__file__).parent / '../../../fda-mcp').resolve())
        candidates.append(Path.home() / 'code' / directory)
        for path in candidates:
            if (path / 'build/index.js').is_file():
                return str(path)
        return str(mounted)

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *args):
        self.close()

    def connect(self):
        if self.proc is not None:
            raise RuntimeError('MCP client already connected')
        entry = Path(self.server_dir).absolute() / 'build/index.js'
        if not entry.is_file():
            raise FileNotFoundError(f'MCP server not found: {entry}')

        self._buffer.clear()
        self._tool_name = None
        self.proc = subprocess.Popen(
            ['node', str(entry)], cwd=self.server_dir, text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        try:
            self._initialize()
        except BaseException:
            self.close()
            raise

    def close(self):
        proc, self.proc = self.proc, None
        if proc is None:
            return
        with proc:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def _initialize(self):
        response = self._request('initialize', {
            'protocolVersion': '2024-11-05',
            'capabilities': {},
            'clientInfo': {'name': 'bioclaw-script', 'version': '1.0.0'},
        })
        if 'error' in response:
            raise ConnectionError(f'Failed to initialize {self.server_name}')
        self._send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})

        listing = self._request('tools/list', {})
        if 'error' in listing:
            raise ConnectionError(f'Failed to list tools for {self.server_name}')
        names = [tool['name'] for tool in listing['result'].get('tools', [])]
        expected = {'ema': 'ema_info', 'fda': 'fda_info'}.get(self.server_name)
        if expected and expected not in names:
            raise ConnectionError(f'{self.server_name} server does not advertise {expected}')
        if names:
            self._tool_name = expected or names[0]

    def call(self, tool_name: str | None = None, **kwargs):
        tool = tool_name or self._tool_name
        if not tool:
            raise ValueError('No tool name specified and none discovered')
        response = self._request('tools/call', {'name': tool, 'arguments': kwargs})
        if 'error' in response:
            error = response['error']
            raise RuntimeError(f"MCP error: {error.get('message', error)}")

        result = response['result']
        first = (result.get('content') or [{}])[0]
        if result.get('isError'):
            error = first.get('text', 'Unknown error')
            if self.server_name in self.RAISE_ON_TOOL_ERROR:
                raise RuntimeError(f'{self.server_name} error: {error}')
            return {'error': error}

        text = first.get('text')
        if not text:
            return result
        try:
            return json.loads(text)
        except (TypeError, json.JSONDecodeError):
            return text

    def _request(self, method, params):
        # Only one outstanding request can own the stream.
        with self._call_lock:
            self.msg_id += 1
            self._send({'jsonrpc': '2.0', 'id': self.msg_id, 'method': method, 'params': params})
            return self._recv()

    def _send(self, msg):
        if not self.proc or not self.proc.stdin:
            raise ConnectionError(f'{self.server_name} is not connected')
        try:
            self.proc.stdin.write(json.dumps(msg) + '\n')
            self.proc.stdin.flush()
        except OSError:
            self.close()
            raise

    def _recv(self):
        if not self.proc or not self.proc.stdout:
            raise ConnectionError(f'{self.server_name} is not connected')
        deadline = time.monotonic() + self.RESPONSE_TIMEOUT_SECONDS
        try:
            while True:
                msg = self._message(deadline)
                if 'method' in msg:
                    if 'id' in msg:
                        self._answer(msg)
                    continue
                if type(msg.get('id')) is not int or msg['id'] != self.msg_id:
                    raise ConnectionError(f'Unexpected MCP reply ID, expected {self.msg_id}')
                if ('result' in msg) == ('error' in msg):
                    raise ConnectionError('Invalid JSON-RPC reply')
                return msg
        except OSError:
            # Discard a broken or expired stream before another call can use it.
            self.close()
            raise

    def _answer(self, msg):
        reply = {'jsonrpc': '2.0', 'id': msg['id']}
        if msg['method'] == 'ping':
            reply['result'] = {}
        else:
            reply['error'] = {'code': -32601, 'message': 'Method not found'}
        self._send(reply)

    def _message(self, deadline):
        line = self._read_line(self.proc.stdout, deadline)
        if not line:
            raise ConnectionError(f'{self.server_name} closed its output')
        try:
            msg = json.loads(line)
        except ValueError as exc:
            raise ConnectionError('Invalid JSON from MCP server') from exc
        if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0':
            raise ConnectionError('Invalid JSON-RPC message')
        return msg

    def _read_line(self, stream, deadline):
        if isinstance(stream, io.StringIO):
            return stream.readline()
        # Poll raw bytes so a partial line cannot block beyond the request deadline.
        start = 0
        with selectors.DefaultSelector() as selector:
            selector.register(stream, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f'Timed out waiting for {self.server_name}')
                end = self._buffer.find(b'\n', start)
                if end >= 0:
                    line = self._buffer[:end]
                    del self._buffer[:end + 1]
                    return line
                if not selector.select(remaining):
                    raise TimeoutError(f'Timed out waiting for {self.server_name}')
                chunk = os.read(stream.fileno(), 65536)
                if not chunk:
                    return None
                start = len(self._buffer)
                self._buffer.extend(chunk)
