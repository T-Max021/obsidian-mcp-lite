"""Model Context Protocol server over stdio.

Implements the JSON-RPC 2.0 message flow from the MCP specification
(https://modelcontextprotocol.io/specification): one JSON message per line on
stdin/stdout. Logs go to stderr, because stdout belongs to the protocol.
"""
from __future__ import annotations

import json
import logging
import sys
from typing import IO, Any

from . import __version__
from .tools import Toolbox, ToolError

log = logging.getLogger("obsidian_mcp_lite")

SUPPORTED_PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class Server:
    def __init__(self, toolbox: Toolbox):
        self.toolbox = toolbox
        self.initialized = False

    # ---------- method handlers ----------

    def _initialize(self, params: dict) -> dict:
        requested = params.get("protocolVersion")
        version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
        client = params.get("clientInfo", {})
        log.info("initialize from %s %s (protocol %s)", client.get("name"), client.get("version"), version)
        return {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "obsidian-mcp-lite", "version": __version__},
            "instructions": (
                f"Tools for the Obsidian vault at {self.toolbox.vault.root}. "
                "Use search_notes to find notes, then read_note to read them. Paths are vault-relative."
            ),
        }

    def _tools_list(self, params: dict) -> dict:
        return {"tools": self.toolbox.definitions()}

    def _tools_call(self, params: dict) -> dict:
        name = params.get("name")
        if not isinstance(name, str):
            raise RpcError(INVALID_PARAMS, "tools/call requires a tool name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise RpcError(INVALID_PARAMS, "arguments must be an object")
        try:
            text = self.toolbox.call(name, arguments)
        except KeyError:
            raise RpcError(INVALID_PARAMS, f"Unknown tool: {name}") from None
        except ToolError as exc:
            # Tool failures are reported to the model, not as protocol errors.
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        return {"content": [{"type": "text", "text": text}], "isError": False}

    METHODS = {
        "initialize": _initialize,
        "ping": lambda self, params: {},
        "tools/list": _tools_list,
        "tools/call": _tools_call,
    }

    # ---------- dispatch ----------

    def handle(self, message: Any) -> dict | None:
        """Handle one decoded JSON-RPC message. Returns the response, or None for notifications."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error(None, INVALID_REQUEST, "Invalid JSON-RPC 2.0 message")

        msg_id = message.get("id")
        method = message.get("method")
        is_notification = "id" not in message

        if method is None:
            return None  # a response to something we never send; ignore
        if is_notification:
            if method == "notifications/initialized":
                self.initialized = True
            return None

        handler = self.METHODS.get(method)
        if handler is None:
            return _error(msg_id, METHOD_NOT_FOUND, f"Method not found: {method}")
        params = message.get("params") or {}
        if not isinstance(params, dict):
            return _error(msg_id, INVALID_PARAMS, "params must be an object")
        try:
            return {"jsonrpc": "2.0", "id": msg_id, "result": handler(self, params)}
        except RpcError as exc:
            return _error(msg_id, exc.code, exc.message)
        except Exception:  # never let one bad request kill the server
            log.exception("Unhandled error in %s", method)
            return _error(msg_id, INTERNAL_ERROR, "Internal error")

    def handle_line(self, line: str) -> dict | None:
        try:
            # Some Windows hosts prefix the stream with a UTF-8 byte order mark.
            message = json.loads(line.lstrip("﻿"))
        except json.JSONDecodeError:
            return _error(None, PARSE_ERROR, "Parse error")
        return self.handle(message)

    def serve(self, stdin: IO[str] = sys.stdin, stdout: IO[str] = sys.stdout) -> None:
        log.info("obsidian-mcp-lite %s serving vault %s", __version__, self.toolbox.vault.root)
        for line in stdin:
            if not line.strip():
                continue
            response = self.handle_line(line)
            if response is not None:
                stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                stdout.flush()


def _error(msg_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}
