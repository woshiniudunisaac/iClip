"""Offline migration formats for ClipBrain. IO: bounded bytes, no network or archive extraction.
Docs: docs/guide.md. Returns source records for the shared ingestion and storage pipeline.
"""

from __future__ import annotations

import csv
import io
import json
import re
import stat
import zipfile
import zlib
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any, Iterator

MAX_FILE = 4 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_ENTRIES = 10000
IMPORT_TYPES = ("pocket", "omnivore", "bookmarks")


class _NetscapeBookmarksParser(HTMLParser):
    """Pocket and browser exports use the same link shape with different timestamps."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.bookmarks: list[dict[str, Any]] = []
        self.current: dict[str, str] | None = None
        self.title: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.current = {k: v or "" for k, v in attrs}
            self.title = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.current is not None:
            a = self.current
            self.bookmarks.append({
                "url": a.get("href"), "title": "".join(self.title),
                "time_added": a.get("time_added") or a.get("add_date"), "tags": a.get("tags"),
            })
            self.current = None

    def handle_data(self, data: str) -> None:
        if self.current is not None:
            self.title.append(data)


def _archive(data: bytes) -> dict[str, str]:
    """Validate every member before processing any row, including ignored file types."""
    files = {}
    total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if len(archive.infolist()) > MAX_ENTRIES:
                raise ValueError("Too many ZIP members")
            for info in archive.infolist():
                name = info.orig_filename.replace("\\", "/")
                path = PurePosixPath(name)
                if (not path.parts or "\x00" in name or ".." in path.parts or path.is_absolute()
                        or PureWindowsPath(name).drive or stat.S_ISLNK(info.external_attr >> 16)):
                    raise ValueError("Unsafe ZIP member path")
                total += info.file_size
                if info.file_size > MAX_FILE or total > MAX_TOTAL:
                    raise ValueError("ZIP exceeds 4 MiB per member or 32 MiB total")
                if info.is_dir() or path.suffix.lower() not in (".json", ".html", ".htm", ".md", ".txt"):
                    continue
                if info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise ValueError("Unsupported ZIP encoding")
                with archive.open(info) as source:
                    payload = source.read(MAX_FILE + 1)
                if len(payload) != info.file_size or str(path) in files:
                    raise ValueError("Invalid or duplicate ZIP member")
                files[str(path)] = payload.decode("utf-8-sig")
    except (zipfile.BadZipFile, NotImplementedError, EOFError, zlib.error) as exc:
        raise ValueError("Invalid ZIP archive") from exc
    return files


def _articles(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        for key in ("items", "articles", "library", "data", "edges", "nodes", "search", "node"):
            if key in value and isinstance(value[key], (dict, list)) and "url" not in value:
                yield from _articles(value[key])
                return
        if any(key in value for key in ("url", "originalArticleUrl", "originalUrl")):
            yield value
    elif isinstance(value, list):
        for entry in value:
            yield from _articles(entry)


def _strings(value: Any, *keys: str) -> Iterator[str]:
    for part in value if isinstance(value, list) else [value]:
        if isinstance(part, dict):
            for key in keys:
                if isinstance(part.get(key), str) and part[key].strip():
                    yield part[key].strip()
                    break
        elif isinstance(part, str) and part.strip():
            yield part.strip()


def _omnivore(files: dict[str, str]) -> Iterator[dict[str, Any]]:
    # Official archives can keep article bodies separate from metadata_*.json.
    bodies = {PurePosixPath(name).stem: content for name, content in files.items()
              if not name.lower().endswith(".json")}
    for name, doc in files.items():
        if not name.lower().endswith(".json"):
            continue
        for row in _articles(json.loads(doc)):
            note = list(_strings(row.get("note") or row.get("notes"), "text", "content", "note"))
            highlights = row.get("highlights") or []
            for entry in highlights if isinstance(highlights, list) else [highlights]:
                for quote in _strings(entry, "quote", "text", "highlight"):
                    note.append("> " + quote.replace("\n", "\n> "))
                if isinstance(entry, dict):
                    note.extend(_strings(entry.get("annotation") or entry.get("note"), "text", "content"))
            body = row.get("content") or row.get("text") or row.get("originalHtml") or row.get("html")
            if not body:
                body = next((bodies[str(row[k])] for k in ("id", "slug", "libraryItemId")
                             if k in row and str(row[k]) in bodies), "")
            yield {
                "url": row.get("originalArticleUrl") or row.get("url") or row.get("originalUrl"),
                "title": row.get("title"), "author": row.get("author"),
                "time_added": row.get("savedAt") or row.get("createdAt"),
                "tags": list(_strings(row.get("labels") or row.get("tags"), "name", "label")),
                "note": "\n\n".join(note), "content": body, "highlights": highlights,
                "status": row.get("state"),
            }


def timestamp(value: Any) -> str | None:
    if value in (None, ""):
        return None
    try:
        if str(value).isdigit():
            seconds = int(value)
            dt = datetime.fromtimestamp(seconds / 1000 if seconds > 10**11 else seconds, timezone.utc)
        else:
            dt = datetime.fromisoformat(str(value).strip())
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except (OverflowError, ValueError, OSError):
        return None


def records(kind: str, data: bytes) -> Iterator[dict[str, Any]]:
    if kind not in IMPORT_TYPES or not data or len(data) > MAX_TOTAL:
        raise ValueError("Choose a supported, nonempty export up to 32 MiB")
    if kind == "omnivore":
        try:
            if data.startswith(b"PK"):
                files = _archive(data)
            elif len(data) <= MAX_FILE:
                files = {"metadata.json": data.decode("utf-8-sig")}
            else:
                raise ValueError("Omnivore JSON exceeds 4 MiB")
            yield from _omnivore(files)
        except RecursionError as exc:
            raise ValueError("Export nesting too deep") from exc
        return
    text = data.decode("utf-8-sig")
    if kind == "pocket" and not text.lstrip().startswith("<"):
        try:
            reader = csv.DictReader(io.StringIO(text, newline=""))
            if not reader.fieldnames or "url" not in reader.fieldnames:
                raise ValueError("Expected Pocket CSV with a url column")
            yield from reader
        except csv.Error as exc:
            raise ValueError("Invalid Pocket CSV") from exc
    else:
        parser = _NetscapeBookmarksParser()
        parser.feed(text)
        parser.close()
        yield from parser.bookmarks


def tags(value: Any) -> list[str]:
    tags = value if isinstance(value, list) else re.split(r"[,|，]", str(value or ""))
    return list(dict.fromkeys(t.strip() for t in tags if t.strip()))
