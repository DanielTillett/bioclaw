"""Lightweight MCP client for calling MCP servers from Python scripts.

In the BioClaw container, MCP servers are mounted at /tmp/{srv}-mcp-server/.
This module spawns them as subprocesses and communicates via JSON-RPC over stdio.

Usage:
    from mcp_client import McpClient

    with McpClient("ctgov") as ctgov:
        result = ctgov.call("ct_gov_studies", method="search", lead="Pfizer")
"""

import io
import json
import os
import selectors
import subprocess
import time
from threading import Lock
from typing import Any


class McpClient:
    """Minimal MCP client that talks to a local Node.js MCP server via stdio."""

    RESPONSE_TIMEOUT_SECONDS = 120
    RAISE_ON_TOOL_ERROR = ("pubmed", "biorxiv", "openalex", "nlm")

    def __init__(self, server_name: str, server_dir: str | None = None):
        self.server_name = server_name
        self.server_dir = server_dir or self._find_server(server_name)
        self.proc = None
        self.msg_id = 0
        self._call_lock = Lock()
        self._buffer = bytearray()
        self._tool_name = None

    @staticmethod
    def _find_server(name: str) -> str:
        """Find MCP server directory — check container path, env var, then local dev paths."""
        # Container path (inside Docker)
        container_path = f"/tmp/{name}-mcp-server"
        if os.path.exists(os.path.join(container_path, "build", "index.js")):
            return container_path

        # Environment variable (e.g., CTGOV_MCP_SERVER_PATH)
        env_key = f"{name.upper().replace('-', '_')}_MCP_SERVER_PATH"
        env_path = os.environ.get(env_key, "")
        if env_path and os.path.exists(os.path.join(env_path, "build", "index.js")):
            return env_path

        if name == 'fda':
            included = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../../fda-mcp'))
            if os.path.isfile(os.path.join(included, 'build', 'index.js')):
                return included

        # Local dev path (~/code/{name}-mcp-server)
        home = os.environ.get("HOME", os.path.expanduser("~"))
        local_path = os.path.join(home, "code", f"{name}-mcp-server")
        if os.path.exists(os.path.join(local_path, "build", "index.js")):
            return local_path

        return container_path  # Fallback (will fail with clear error)

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *args):
        self.close()

    def connect(self):
        """Start the MCP server process and initialize."""
        entry = os.path.join(self.server_dir, "build", "index.js")
        if not os.path.exists(entry):
            raise FileNotFoundError(f"MCP server not found: {entry}")

        if self.proc is not None:
            raise RuntimeError("MCP client already connected")
        self._buffer.clear()
        self._tool_name = None
        self.proc = subprocess.Popen(
            ["node", entry],
            cwd=self.server_dir,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )

        try:
            self._initialize()
        except Exception:
            self.close()
            raise

    def _initialize(self):
        # Initialize
        self.msg_id += 1
        self._send({
            "jsonrpc": "2.0",
            "id": self.msg_id,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "bioclaw-script", "version": "1.0.0"},
            },
        })
        resp = self._recv()
        if "result" not in resp:
            raise ConnectionError(f"Failed to initialize {self.server_name}")

        # Send initialized notification
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

        # Discover tool name
        self.msg_id += 1
        self._send({"jsonrpc": "2.0", "id": self.msg_id, "method": "tools/list", "params": {}})
        tools_resp = self._recv()
        if "error" in tools_resp:
            raise ConnectionError(f"Failed to list tools for {self.server_name}")
        tools = tools_resp['result'].get('tools', [])
        expected = {'ema': 'ema_info', 'fda': 'fda_info'}.get(self.server_name)
        if expected and not any(t['name'] == expected for t in tools):
            raise ConnectionError(f'{self.server_name} server does not advertise {expected}')
        if tools:
            self._tool_name = expected or tools[0]['name']

    def call(self, tool_name: str | None = None, **kwargs) -> Any:
        """Call a tool on the MCP server. Returns parsed result or raw text."""
        # This synchronous client has one pending request per connection.
        with self._call_lock:
            return self._call(tool_name, kwargs)

    def _call(self, tool_name, kwargs):
        tool = tool_name or self._tool_name
        if not tool:
            raise ValueError("No tool name specified and none discovered")

        self.msg_id += 1
        self._send({
            "jsonrpc": "2.0",
            "id": self.msg_id,
            "method": "tools/call",
            "params": {"name": tool, "arguments": kwargs},
        })

        resp = self._recv()
        if "error" in resp:
            raise RuntimeError(f"MCP error: {resp['error'].get('message', resp['error'])}")

        result = resp.get("result", {})
        if result.get("isError"):
            text = (result.get("content") or [{}])[0].get("text", "Unknown error")
            if self.server_name in self.RAISE_ON_TOOL_ERROR:
                raise RuntimeError(f"{self.server_name} error: {text}")
            return {"error": text}

        content = result.get("content", [])
        if content and content[0].get("text"):
            text = content[0]["text"]
            try:
                return json.loads(text)
            except (json.JSONDecodeError, TypeError):
                return text

        return result

    def close(self):
        """Terminate the MCP server process."""
        if self.proc:
            with self.proc as proc:
                if proc.poll() is None:
                    proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            self.proc = None

    def _send(self, msg: dict):
        if not self.proc or not self.proc.stdin:
            raise ConnectionError(f"{self.server_name} is not connected")
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def _recv(self) -> dict:
        try:
            return self._receive_reply_for_id(self.msg_id)
        except (ConnectionError, TimeoutError):
            # Late frames on a failed stream must never reach another caller.
            self.close()
            raise

    def _receive_reply_for_id(self, expected_id: int) -> dict:
        if not self.proc or not self.proc.stdout:
            raise ConnectionError(f"{self.server_name} is not connected")
        deadline = time.monotonic() + self.RESPONSE_TIMEOUT_SECONDS
        while True:
            line = self._read_line(self.proc.stdout, deadline)
            if not line:
                raise ConnectionError(f"{self.server_name} closed its output")
            try:
                message = json.loads(line)
            except (ValueError, UnicodeError) as exc:
                raise ConnectionError("Invalid JSON from MCP server") from exc
            if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
                raise ConnectionError("Invalid JSON-RPC message")
            if "method" in message:
                if "id" in message:
                    # Servers can ping while a long tool call is pending.
                    reply = {"jsonrpc": "2.0", "id": message["id"]}
                    if message["method"] == "ping":
                        reply["result"] = {}
                    else:
                        reply["error"] = {"code": -32601, "message": "Method not found"}
                    self._send(reply)
                continue
            if type(message.get("id")) is not int or message["id"] != expected_id:
                raise ConnectionError(f"Unexpected MCP reply ID, expected {expected_id}")
            if ("result" in message) == ("error" in message):
                raise ConnectionError("Invalid JSON-RPC reply")
            return message

    def _read_line(self, stream, deadline):
        # Poll the pipe directly. TextIOWrapper can prefetch a second line, and
        # readline() on a partially written message can block past the deadline.
        if isinstance(stream, io.StringIO):
            return stream.readline()
        with selectors.DefaultSelector() as selector:
            selector.register(stream, selectors.EVENT_READ)
            start = 0
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"Timed out waiting for {self.server_name}")
                end = self._buffer.find(b"\n", start)
                if end >= 0:
                    line = self._buffer[:end]
                    del self._buffer[:end + 1]
                    return line
                if not selector.select(remaining):
                    raise TimeoutError(f"Timed out waiting for {self.server_name}")
                chunk = os.read(stream.fileno(), 65536)
                if not chunk:
                    raise ConnectionError(f"{self.server_name} closed its output")
                start = len(self._buffer)
                self._buffer.extend(chunk)
