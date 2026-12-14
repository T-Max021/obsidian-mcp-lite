"""Builds a small throwaway vault for tests."""
from __future__ import annotations

import tempfile
from pathlib import Path

FILES = {
    "Welcome.md": "# Welcome\nStart with [[Projects/Roadmap]] and [[Ideas|my ideas]].\n#home\n",
    "Ideas.md": (
        "---\ntags: [ideas, project/active]\nstatus: draft\npinned: true\n---\n"
        "Ideas for a local search engine. Link back to [[Welcome]].\n"
        "Not a tag: `#code` or a heading:\n\n```python\n# comment #fake\n```\n"
    ),
    "Projects/Roadmap.md": (
        "---\ntags:\n  - project\n  - planning\n---\n"
        "# Roadmap\nSearch engine first, then sync. See [[Missing Note]] and [[Ideas#Section]].\n"
    ),
    "Daily/2026-12-14.md": "Worked on the search engine. #log\n",
    ".obsidian/workspace.md": "search engine (must be ignored)\n",
    ".trash/Old.md": "search engine (must be ignored)\n",
}


def make_vault() -> tuple[tempfile.TemporaryDirectory, Path]:
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    for rel, text in FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp, root
