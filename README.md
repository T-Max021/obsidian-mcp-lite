# obsidian-mcp-lite

![tests](https://github.com/T-Max021/obsidian-mcp-lite/actions/workflows/tests.yml/badge.svg)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![license](https://img.shields.io/badge/license-MIT-green)

A [Model Context Protocol](https://modelcontextprotocol.io) server that lets AI assistants
(Claude Desktop, Claude Code, and other MCP clients) search and read an Obsidian vault.

- **No dependencies.** Pure Python standard library; the MCP stdio transport is implemented directly.
- **Read-only by default.** Write tools only exist when you start it with `--allow-write`.
- **Safe paths.** Requests outside the vault, or into `.obsidian/` and `.trash/`, are refused.
- **Understands Obsidian.** Front matter, `#tags` (including nested tags), `[[wikilinks]]`, aliases and backlinks.

## Tools

| Tool | Description |
|------|-------------|
| `search_notes` | Full-text search; all words must match, title matches rank higher, returns snippets |
| `read_note` | Note content, front matter and tags (long notes are truncated to protect context) |
| `list_notes` | Note paths in the vault or a folder |
| `list_tags` | All tags with usage counts |
| `find_by_tag` | Notes with a tag; `project` also matches `project/active` |
| `get_backlinks` | Notes that link to a note |
| `get_outgoing_links` | Links in a note and whether each target exists |
| `create_note` | Create a note (requires `--allow-write`) |
| `append_to_note` | Append to a note (requires `--allow-write`) |

## Install

```bash
pip install git+https://github.com/T-Max021/obsidian-mcp-lite
```

## Configure your client

### Claude Desktop

Edit `claude_desktop_config.json` (Settings > Developer > Edit Config):

```json
{
  "mcpServers": {
    "obsidian": {
      "command": "obsidian-mcp-lite",
      "args": ["--vault", "/path/to/your/vault"]
    }
  }
}
```

On Windows, use the full path to the executable if it is not on `PATH`, for example
`"command": "C:\\Users\\you\\AppData\\Roaming\\Python\\Python313\\Scripts\\obsidian-mcp-lite.exe"`,
and escape backslashes in the vault path.

### Claude Code

```bash
claude mcp add obsidian -- obsidian-mcp-lite --vault /path/to/your/vault
```

### Without installing

```bash
git clone https://github.com/T-Max021/obsidian-mcp-lite
PYTHONPATH=obsidian-mcp-lite/src python -m obsidian_mcp_lite --vault /path/to/vault
```

## Options

```text
--vault PATH     Vault folder (or set OBSIDIAN_VAULT)
--allow-write    Enable create_note and append_to_note
--log-level      DEBUG, INFO, WARNING (default) or ERROR; logs go to stderr
```

## Design

```text
src/obsidian_mcp_lite/
  vault.py      Vault access: parsing, search, tags, links, path safety
  tools.py      Tool definitions (JSON Schema) and dispatch
  server.py     JSON-RPC 2.0 / MCP message handling over stdio
  __main__.py   Command-line entry point
```

- Protocol versions `2025-11-25`, `2025-06-18`, `2025-03-26` and `2024-11-05` are accepted; the server answers with the client's version when supported.
- Tool failures (missing note, bad path) are returned as `isError: true` results so the model can recover; malformed requests get JSON-RPC errors.
- The vault is read from disk on every call, so edits made in Obsidian are visible immediately. This is fast for vaults of a few thousand notes; very large vaults would benefit from an index.

## Development

```bash
python -m unittest discover -v     # from the repository root, with src on PYTHONPATH
```

The suite includes an end-to-end test that starts the server as a subprocess and runs a full MCP session over stdio.

## License

MIT
