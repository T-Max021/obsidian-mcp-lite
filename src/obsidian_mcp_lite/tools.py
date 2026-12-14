"""MCP tool definitions and their implementations."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from .vault import Vault, VaultError

DEFAULT_MAX_CHARS = 20_000


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict
    handler: Callable[[Vault, dict], Any]
    writes: bool = False

    def definition(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
            "annotations": {"readOnlyHint": not self.writes},
        }


def _schema(properties: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties, "required": required or [],
            "additionalProperties": False}


PATH = {"type": "string", "description": "Vault-relative note path, e.g. 'Projects/Plan.md' (the .md is optional)"}


def _search(vault: Vault, args: dict):
    return vault.search(args["query"], limit=int(args.get("limit", 10)), folder=args.get("folder", ""))


def _read(vault: Vault, args: dict):
    note = vault.read(args["path"])
    max_chars = int(args.get("max_chars", DEFAULT_MAX_CHARS))
    body = note.body
    truncated = len(body) > max_chars
    return {
        "path": note.path,
        "frontmatter": note.frontmatter,
        "tags": sorted(note.tags),
        "content": body[:max_chars],
        "truncated": truncated,
        "length": len(body),
    }


def _list(vault: Vault, args: dict):
    limit = int(args.get("limit", 200))
    paths = [vault.relative(p) for p in vault.iter_paths(args.get("folder", ""))]
    return {"total": len(paths), "notes": paths[:limit], "truncated": len(paths) > limit}


TOOLS: list[Tool] = [
    Tool(
        "search_notes",
        "Full-text search across the vault. Every word in the query must appear in the note. "
        "Returns paths, titles and a snippet around the first match, best matches first.",
        _schema({
            "query": {"type": "string", "description": "Words to search for"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            "folder": {"type": "string", "description": "Only search inside this folder"},
        }, ["query"]),
        _search,
    ),
    Tool(
        "read_note",
        "Read one note: its Markdown content, front matter and tags.",
        _schema({
            "path": PATH,
            "max_chars": {"type": "integer", "minimum": 100, "default": DEFAULT_MAX_CHARS,
                          "description": "Truncate long notes to this many characters"},
        }, ["path"]),
        _read,
    ),
    Tool(
        "list_notes",
        "List note paths in the vault or in one folder.",
        _schema({
            "folder": {"type": "string", "description": "Folder to list; omit for the whole vault"},
            "limit": {"type": "integer", "minimum": 1, "default": 200},
        }),
        _list,
    ),
    Tool(
        "list_tags",
        "List all tags in the vault with how many notes use each.",
        _schema({}),
        lambda vault, args: vault.all_tags(),
    ),
    Tool(
        "find_by_tag",
        "List notes that have a tag. Nested tags match too: 'project' finds 'project/active'.",
        _schema({"tag": {"type": "string", "description": "Tag with or without '#'"}}, ["tag"]),
        lambda vault, args: vault.find_by_tag(args["tag"]),
    ),
    Tool(
        "get_backlinks",
        "List notes that link to the given note with [[wikilinks]].",
        _schema({"path": PATH}, ["path"]),
        lambda vault, args: vault.backlinks(args["path"]),
    ),
    Tool(
        "get_outgoing_links",
        "List the [[wikilinks]] in a note and the note each one points to (null if it does not exist).",
        _schema({"path": PATH}, ["path"]),
        lambda vault, args: vault.outgoing_links(args["path"]),
    ),
    Tool(
        "create_note",
        "Create a new note. Fails if the note already exists.",
        _schema({"path": PATH, "content": {"type": "string"}}, ["path", "content"]),
        lambda vault, args: {"created": vault.create(args["path"], args["content"])},
        writes=True,
    ),
    Tool(
        "append_to_note",
        "Append Markdown to the end of an existing note.",
        _schema({"path": PATH, "content": {"type": "string"}}, ["path", "content"]),
        lambda vault, args: {"updated": vault.append(args["path"], args["content"])},
        writes=True,
    ),
]


class ToolError(Exception):
    """A tool failed in a way the model should see (returned with isError: true)."""


class Toolbox:
    def __init__(self, vault: Vault, allow_write: bool = False):
        self.vault = vault
        self.tools = {t.name: t for t in TOOLS if allow_write or not t.writes}

    def definitions(self) -> list[dict]:
        return [t.definition() for t in self.tools.values()]

    def call(self, name: str, arguments: dict | None) -> str:
        tool = self.tools.get(name)
        if tool is None:
            raise KeyError(name)
        args = arguments or {}
        missing = [k for k in tool.input_schema["required"] if k not in args]
        if missing:
            raise ToolError(f"Missing required argument(s): {', '.join(missing)}")
        try:
            result = tool.handler(self.vault, args)
        except (VaultError, ValueError) as exc:
            raise ToolError(str(exc)) from exc
        return json.dumps(result, ensure_ascii=False, indent=2)
