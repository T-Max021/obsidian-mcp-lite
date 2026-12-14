"""Read-only (by default) access to an Obsidian vault on disk.

A vault is just a folder of Markdown files. This module knows about the parts
of Obsidian's format that matter for search and navigation: YAML front matter,
``#tags``, and ``[[wikilinks]]``.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

IGNORED_DIRS = {".obsidian", ".trash", ".git", "node_modules"}

WIKILINK_RE = re.compile(r"\[\[([^\]|#^]+)(?:[#^][^\]|]*)?(?:\|[^\]]*)?\]\]")
INLINE_TAG_RE = re.compile(r"(?<![\w/#&])#([A-Za-z_][\w/-]*)")
FENCE_RE = re.compile(r"^(```|~~~).*?^\1", re.MULTILINE | re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")


class VaultError(Exception):
    """Raised for invalid requests, such as paths outside the vault."""


@dataclass
class Note:
    path: str                       # vault-relative, forward slashes, e.g. "Projects/Plan.md"
    title: str
    body: str                       # content without front matter
    frontmatter: dict = field(default_factory=dict)
    tags: set[str] = field(default_factory=set)
    links: set[str] = field(default_factory=set)  # raw link targets, lower-cased


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Split YAML front matter from the body.

    Supports the subset Obsidian users write by hand: ``key: value``,
    ``key: [a, b]`` and block lists (``- item``). Anything more complex is kept
    as a raw string rather than failing.
    """
    if not text.startswith("---"):
        return {}, text
    lines = text.split("\n")
    if lines[0].strip() != "---":
        return {}, text
    for end in range(1, len(lines)):
        if lines[end].strip() in ("---", "..."):
            break
    else:
        return {}, text

    data: dict = {}
    key = None
    for raw in lines[1:end]:
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = re.match(r"^\s+-\s+(.*)$", line) or re.match(r"^-\s+(.*)$", line)
        if item and key is not None:
            if not isinstance(data.get(key), list):
                data[key] = []
            data[key].append(_scalar(item.group(1)))
            continue
        pair = re.match(r"^([\w-]+)\s*:\s*(.*)$", line)
        if pair:
            key, value = pair.group(1), pair.group(2).strip()
            if value.startswith("[") and value.endswith("]"):
                data[key] = [_scalar(v) for v in value[1:-1].split(",") if v.strip()]
            else:
                data[key] = _scalar(value) if value else None
    return data, "\n".join(lines[end + 1:])


def _scalar(value: str):
    value = value.strip().strip("'\"")
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    return value


def extract_tags(body: str, frontmatter: dict) -> set[str]:
    tags: set[str] = set()
    fm_tags = frontmatter.get("tags") or frontmatter.get("tag") or []
    if isinstance(fm_tags, str):
        fm_tags = re.split(r"[,\s]+", fm_tags)
    tags.update(str(t).lstrip("#").lower() for t in fm_tags if str(t).strip())

    without_code = INLINE_CODE_RE.sub("", FENCE_RE.sub("", body))
    tags.update(t.lower() for t in INLINE_TAG_RE.findall(without_code))
    return tags


def extract_links(body: str) -> set[str]:
    return {m.strip().lower() for m in WIKILINK_RE.findall(body)}


class Vault:
    def __init__(self, root: str | os.PathLike):
        self.root = Path(root).expanduser().resolve()
        if not self.root.is_dir():
            raise VaultError(f"Vault folder not found: {self.root}")

    # ---------- paths ----------

    def resolve(self, relative: str, must_exist: bool = True) -> Path:
        """Turn a vault-relative path into an absolute one, refusing anything outside the vault."""
        rel = (relative or "").replace("\\", "/").strip().lstrip("/")
        if not rel:
            raise VaultError("Path must not be empty")
        if PurePosixPath(rel).suffix.lower() != ".md":
            rel += ".md"
        target = (self.root / rel).resolve()
        if target != self.root and self.root not in target.parents:
            raise VaultError(f"Path is outside the vault: {relative}")
        if any(part in IGNORED_DIRS for part in target.relative_to(self.root).parts):
            raise VaultError(f"Path is in an ignored folder: {relative}")
        if must_exist and not target.is_file():
            raise VaultError(f"Note not found: {relative}")
        return target

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    # ---------- reading ----------

    def iter_paths(self, folder: str = ""):
        start = self.root
        if folder:
            start = (self.root / folder.replace("\\", "/").strip("/")).resolve()
            if start != self.root and self.root not in start.parents:
                raise VaultError(f"Folder is outside the vault: {folder}")
            if not start.is_dir():
                raise VaultError(f"Folder not found: {folder}")
        for dirpath, dirnames, filenames in os.walk(start):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS and not d.startswith("."))
            for name in sorted(filenames):
                if name.lower().endswith(".md"):
                    yield Path(dirpath) / name

    def load(self, path: Path) -> Note:
        text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
        frontmatter, body = parse_frontmatter(text)
        return Note(
            path=self.relative(path),
            title=path.stem,
            body=body,
            frontmatter=frontmatter,
            tags=extract_tags(body, frontmatter),
            links=extract_links(body),
        )

    def notes(self, folder: str = ""):
        for path in self.iter_paths(folder):
            try:
                yield self.load(path)
            except OSError:
                continue

    def read(self, relative: str) -> Note:
        return self.load(self.resolve(relative))

    # ---------- queries ----------

    def search(self, query: str, limit: int = 10, folder: str = "") -> list[dict]:
        """Case-insensitive search. Every term must appear in the title or body.

        Results are ranked by matches, with title matches weighted higher.
        """
        terms = [t for t in query.lower().split() if t]
        if not terms:
            raise VaultError("Query must not be empty")
        results = []
        for note in self.notes(folder):
            title = note.title.lower()
            body = note.body.lower()
            if not all(t in title or t in body for t in terms):
                continue
            score = sum(body.count(t) + 10 * title.count(t) for t in terms)
            results.append({"path": note.path, "title": note.title, "score": score,
                            "snippet": snippet(note.body, terms[0])})
        results.sort(key=lambda r: (-r["score"], r["path"]))
        return results[:limit]

    def find_by_tag(self, tag: str) -> list[str]:
        wanted = tag.lstrip("#").lower()
        return [n.path for n in self.notes()
                if any(t == wanted or t.startswith(wanted + "/") for t in n.tags)]

    def all_tags(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for note in self.notes():
            for tag in note.tags:
                counts[tag] = counts.get(tag, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))

    def backlinks(self, relative: str) -> list[str]:
        """Notes that link to the given note, by name (``[[Plan]]``) or by path (``[[Projects/Plan]]``)."""
        target = self.read(relative)
        names = {target.title.lower(), target.path.lower(), target.path[:-3].lower()}
        return [n.path for n in self.notes() if n.path != target.path and n.links & names]

    def outgoing_links(self, relative: str) -> list[dict]:
        note = self.read(relative)
        index = {}
        for path in self.iter_paths():
            rel = self.relative(path)
            index.setdefault(path.stem.lower(), rel)
            index[rel[:-3].lower()] = rel
        return [{"link": link, "resolved": index.get(link)} for link in sorted(note.links)]

    # ---------- writing (only used when the server runs with --allow-write) ----------

    def create(self, relative: str, content: str) -> str:
        target = self.resolve(relative, must_exist=False)
        if target.exists():
            raise VaultError(f"Note already exists: {self.relative(target)}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return self.relative(target)

    def append(self, relative: str, content: str) -> str:
        target = self.resolve(relative)
        existing = target.read_text(encoding="utf-8")
        separator = "" if existing.endswith("\n") or not existing else "\n"
        target.write_text(existing + separator + content, encoding="utf-8")
        return self.relative(target)


def snippet(text: str, term: str, radius: int = 80) -> str:
    index = text.lower().find(term)
    if index == -1:
        return " ".join(text[: radius * 2].split())
    start = max(0, index - radius)
    end = min(len(text), index + len(term) + radius)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(text) else ""
    return prefix + " ".join(text[start:end].split()) + suffix
