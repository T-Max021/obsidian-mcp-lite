"""Command-line entry point: ``obsidian-mcp-lite --vault PATH``."""
from __future__ import annotations

import argparse
import io
import logging
import os
import sys

from . import __version__
from .server import Server
from .tools import Toolbox
from .vault import Vault, VaultError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="obsidian-mcp-lite",
        description="MCP server (stdio) that exposes an Obsidian vault to AI assistants.",
    )
    parser.add_argument("--vault", default=os.environ.get("OBSIDIAN_VAULT"),
                        help="path to the vault folder (or set OBSIDIAN_VAULT)")
    parser.add_argument("--allow-write", action="store_true",
                        help="enable create_note and append_to_note (read-only by default)")
    parser.add_argument("--log-level", default="WARNING",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    logging.basicConfig(stream=sys.stderr, level=args.log_level,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if not args.vault:
        parser.error("no vault given: use --vault PATH or set OBSIDIAN_VAULT")
    try:
        vault = Vault(args.vault)
    except VaultError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    # The protocol is UTF-8 regardless of the platform's default encoding.
    stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
    stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n")
    try:
        Server(Toolbox(vault, allow_write=args.allow_write)).serve(stdin, stdout)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
