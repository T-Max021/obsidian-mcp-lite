import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from obsidian_mcp_lite.server import Server, SUPPORTED_PROTOCOL_VERSIONS
from obsidian_mcp_lite.tools import Toolbox
from obsidian_mcp_lite.vault import Vault
from tests.helpers import make_vault

SRC = Path(__file__).resolve().parents[1] / "src"


def request(method, params=None, msg_id=1):
    msg = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        msg["params"] = params
    return msg


class ServerTests(unittest.TestCase):
    def setUp(self):
        self._tmp, self.root = make_vault()
        self.server = Server(Toolbox(Vault(self.root)))

    def tearDown(self):
        self._tmp.cleanup()

    def call(self, name, arguments=None):
        response = self.server.handle(request("tools/call", {"name": name, "arguments": arguments or {}}))
        return response["result"]

    def test_initialize_negotiates_version(self):
        result = self.server.handle(request("initialize", {"protocolVersion": "2025-06-18"}))["result"]
        self.assertEqual(result["protocolVersion"], "2025-06-18")
        self.assertIn("tools", result["capabilities"])
        unknown = self.server.handle(request("initialize", {"protocolVersion": "1999-01-01"}))["result"]
        self.assertEqual(unknown["protocolVersion"], SUPPORTED_PROTOCOL_VERSIONS[0])

    def test_notifications_get_no_response(self):
        self.assertIsNone(self.server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertTrue(self.server.initialized)

    def test_protocol_errors(self):
        self.assertEqual(self.server.handle_line("{not json")["error"]["code"], -32700)
        self.assertEqual(self.server.handle({"id": 1, "method": "ping"})["error"]["code"], -32600)
        self.assertEqual(self.server.handle(request("nope"))["error"]["code"], -32601)
        self.assertEqual(self.server.handle(request("tools/call", {"name": "nope"}))["error"]["code"], -32602)
        self.assertEqual(self.server.handle(request("ping"))["result"], {})

    def test_leading_byte_order_mark_is_accepted(self):
        response = self.server.handle_line("﻿" + json.dumps(request("ping", msg_id=7)))
        self.assertEqual(response, {"jsonrpc": "2.0", "id": 7, "result": {}})

    def test_read_only_by_default(self):
        names = {t["name"] for t in self.server.handle(request("tools/list"))["result"]["tools"]}
        self.assertIn("search_notes", names)
        self.assertNotIn("create_note", names)
        writable = Server(Toolbox(Vault(self.root), allow_write=True))
        names = {t["name"] for t in writable.handle(request("tools/list"))["result"]["tools"]}
        self.assertIn("create_note", names)

    def test_tool_definitions_are_valid_schemas(self):
        for tool in self.server.handle(request("tools/list"))["result"]["tools"]:
            with self.subTest(tool=tool["name"]):
                self.assertEqual(tool["inputSchema"]["type"], "object")
                self.assertTrue(tool["description"])
                for key in tool["inputSchema"]["required"]:
                    self.assertIn(key, tool["inputSchema"]["properties"])

    def test_search_and_read_tools(self):
        result = self.call("search_notes", {"query": "roadmap", "limit": 1})
        self.assertFalse(result["isError"])
        self.assertEqual(json.loads(result["content"][0]["text"])[0]["path"], "Projects/Roadmap.md")
        note = json.loads(self.call("read_note", {"path": "Ideas", "max_chars": 100})["content"][0]["text"])
        self.assertTrue(note["truncated"])
        self.assertEqual(len(note["content"]), 100)

    def test_tool_errors_are_reported_to_the_model(self):
        for args in ({"path": "../secret"}, {"path": "Missing"}, {}):
            with self.subTest(args=args):
                result = self.call("read_note", args)
                self.assertTrue(result["isError"])
        self.assertTrue(self.call("search_notes", {"query": "x", "limit": "many"})["isError"])


class StdioIntegrationTest(unittest.TestCase):
    """Runs the real server process and talks to it over stdin/stdout like an MCP client."""

    def test_full_session(self):
        tmp, root = make_vault()
        self.addCleanup(tmp.cleanup)
        messages = [
            request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                   "clientInfo": {"name": "test", "version": "0"}}, 1),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            request("tools/list", None, 2),
            request("tools/call", {"name": "search_notes", "arguments": {"query": "sync"}}, 3),
        ]
        env = {**os.environ, "PYTHONPATH": str(SRC)}
        proc = subprocess.run(
            [sys.executable, "-m", "obsidian_mcp_lite", "--vault", str(root)],
            input="\n".join(json.dumps(m) for m in messages) + "\n",
            capture_output=True, text=True, encoding="utf-8", env=env, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r["id"] for r in responses], [1, 2, 3])
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "obsidian-mcp-lite")
        hits = json.loads(responses[2]["result"]["content"][0]["text"])
        self.assertEqual([h["path"] for h in hits], ["Projects/Roadmap.md"])


if __name__ == "__main__":
    unittest.main()
