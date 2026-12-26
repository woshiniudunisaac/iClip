"""Configuration, default folders, and local directory resolution for ClipBrain.

Domain: Core configuration
IO: Reads environment variables and optional .env files; creates local data directories.
Docs: README.md.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_PORT = 8765
BASE_PATH_RE = re.compile(r"^(/[A-Za-z0-9][A-Za-z0-9._-]{0,63})*$")
MAX_TRANSCRIPT_BYTES = 4 * 1024 * 1024  # 4 MiB decompression bomb guard
MAX_MEDIA_DOWNLOAD_BYTES = 200 * 1024 * 1024  # 200 MiB media cap
MAX_MEDIA_DURATION_SEC = 3 * 3600  # 3 hours cap
AUDIO_CHUNK_SECONDS = 300  # 5-minute anti-OOM chunking
MAX_ASSET_CONFIG_BYTES = 64 * 1024  # 64 KiB cap for optional asset roots config


def normalize_base_path(raw: str | None) -> str:
    """Validate and normalize an optional reverse-proxy URL prefix (e.g. '/iclip').

    Returns '' for empty/root values, strips a single trailing slash, and rejects
    traversal ('..'), schemes, whitespace, control characters, and illegal segments.
    """
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ValueError("base_path must be a string")
    if any(ch in raw for ch in ("\r", "\n", "\x00", "\\")):
        raise ValueError(f"Invalid base_path: {raw!r}")
    val = raw.strip()
    if not val or val == "/":
        return ""
    if "//" in val:
        raise ValueError(f"Invalid base_path: {raw!r}")
    if val.endswith("/"):
        val = val[:-1]
    if not val:
        return ""
    segments = val.split("/")[1:]
    if any(seg in (".", "..") or ".." in seg for seg in segments):
        raise ValueError(f"Invalid base_path (path traversal rejected): {raw!r}")
    if not BASE_PATH_RE.fullmatch(val):
        raise ValueError(
            f"Invalid base_path {raw!r}: must match ^(/[A-Za-z0-9][A-Za-z0-9._-]{{0,63}})*$"
        )
    return val


def setting(*names: str) -> str:
    """Resolve new keys before their legacy aliases, also for .env configurations."""
    for prefix in ("CLIPBRAIN_", "FAVBRAIN_"):
        for name in names:
            value = os.environ.get(prefix + name, "").strip()
            if value:
                return value
    return ""


def normalize_markdown(text: str) -> str:
    """Use the same line boundaries for pasted, piped, generated and archived Markdown."""
    return text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")


def _parse_strict_int(value: Any, *, field_name: str, constraint_desc: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be {constraint_desc}")
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError(f"{field_name} must be {constraint_desc}")
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError as exc:
            raise ValueError(f"{field_name} must be {constraint_desc}") from exc
    raise ValueError(f"{field_name} must be {constraint_desc}")


def validate_limit(
    value: Any,
    *,
    default: int = 20,
    minimum: int = 1,
    maximum: int = 200,
    field_name: str = "limit",
) -> int:
    """Validate integer limit in [minimum, maximum]; None/blank returns default, invalid raises ValueError."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    parsed = _parse_strict_int(
        value,
        field_name=field_name,
        constraint_desc=f"an integer between {minimum} and {maximum}",
    )
    if parsed < minimum or parsed > maximum:
        raise ValueError(f"{field_name} must be between {minimum} and {maximum} (got {parsed})")
    return parsed


def validate_offset(value: Any, *, default: int = 0, field_name: str = "offset") -> int:
    """Validate non-negative integer pagination offset; invalid raises ValueError."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    parsed = _parse_strict_int(
        value,
        field_name=field_name,
        constraint_desc="a non-negative integer",
    )
    if parsed < 0:
        raise ValueError(f"{field_name} must be >= 0 (got {parsed})")
    return parsed


def resolve_extra_asset_dirs(*, home: Path | None = None) -> list[Path]:
    """Resolve optional read-only extra media asset root directories (Open-Core, zero hardcoded user paths).

    Sources in priority order:
      1. Env vars CLIPBRAIN_EXTRA_ASSET_DIRS / FAVBRAIN_EXTRA_ASSET_DIRS / ICLIP_EXTRA_ASSET_DIRS (os.pathsep-separated).
      2. Optional external JSON config file (CLIPBRAIN_ASSET_CONFIG / FAVBRAIN_ASSET_CONFIG / ICLIP_ASSET_CONFIG,
         or ~/.config/iclip/asset_roots.json with fallback to ~/.config/favbrain/asset_roots.json).
         Setting an explicit config env var to blank disables config file loading cleanly.
    Rejects symlinks across the full path chain, traversal segments, and non-directories.
    """
    from favbrain.security import validate_no_symlink_chain

    raw_candidates: list[str] = []
    for env_key in ("CLIPBRAIN_EXTRA_ASSET_DIRS", "FAVBRAIN_EXTRA_ASSET_DIRS", "ICLIP_EXTRA_ASSET_DIRS"):
        raw_env = os.environ.get(env_key, "").strip()
        if not raw_env:
            continue
        for part in raw_env.split(os.pathsep):
            cleaned = part.strip()
            if cleaned:
                raw_candidates.append(cleaned)

    cfg_env_keys = ("CLIPBRAIN_ASSET_CONFIG", "FAVBRAIN_ASSET_CONFIG", "ICLIP_ASSET_CONFIG")
    explicit_cfg_key = next((k for k in cfg_env_keys if k in os.environ), None)
    cfg_path: Path | None = None
    if explicit_cfg_key is not None:
        raw_cfg = os.environ.get(explicit_cfg_key, "").strip()
        if raw_cfg:
            cfg_path = Path(raw_cfg).expanduser()
    else:
        user_home = (home or Path.home()).expanduser()
        cand_iclip = user_home / ".config" / "iclip" / "asset_roots.json"
        cand_fav = user_home / ".config" / "favbrain" / "asset_roots.json"
        cfg_path = cand_iclip if (cand_iclip.exists() or cand_iclip.is_symlink()) else cand_fav

    if cfg_path is not None:
        try:
            safe_cfg = validate_no_symlink_chain(cfg_path, require_regular_file=True)
            o_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
            fd = os.open(os.fspath(safe_cfg), o_flags)
            try:
                st = os.fstat(fd)
                if stat.S_ISREG(st.st_mode) and 0 < st.st_size <= MAX_ASSET_CONFIG_BYTES:
                    chunks: list[bytes] = []
                    total = 0
                    while True:
                        chunk = os.read(fd, 8192)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > MAX_ASSET_CONFIG_BYTES:
                            chunks = []
                            break
                        chunks.append(chunk)
                    if chunks:
                        parsed = json.loads(b"".join(chunks).decode("utf-8"))
                        entries: Any = parsed.get("extra_asset_dirs") if isinstance(parsed, dict) else parsed
                        if isinstance(entries, list):
                            for item in entries:
                                if isinstance(item, str) and item.strip():
                                    raw_candidates.append(item.strip())
            finally:
                os.close(fd)
        except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
            pass

    resolved_dirs: list[Path] = []
    seen: set[str] = set()
    for raw_dir in raw_candidates:
        if "\x00" in raw_dir:
            continue
        try:
            cand = Path(raw_dir).expanduser()
            if ".." in cand.parts:
                continue
            safe_dir = validate_no_symlink_chain(cand, require_regular_file=False)
            if not safe_dir.is_dir():
                continue
            key = os.fspath(safe_dir.resolve())
        except (OSError, ValueError, RuntimeError):
            continue
        if key not in seen:
            seen.add(key)
            resolved_dirs.append(safe_dir)
    return resolved_dirs


def load_dotenv(env_path: Path | None = None) -> None:
    """Minimal stdlib .env loader (never overwrites already-set env vars)."""
    candidates = [env_path] if env_path else [Path.cwd() / ".env"]
    for path in candidates:
        if not path or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError:
            continue
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if key and key not in os.environ:
                os.environ[key] = value


def configure_utf8_stdio() -> None:
    """Best-effort UTF-8 stdio reconfiguration for Windows GBK/cp936 consoles and MCP pipes."""
    for stream_name, kwargs in (
        ("stdout", {"encoding": "utf-8", "errors": "replace"}),
        ("stderr", {"encoding": "utf-8", "errors": "replace"}),
        ("stdin", {"encoding": "utf-8", "errors": "replace"}),
    ):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(**kwargs)
            except (AttributeError, ValueError, OSError):
                pass


@dataclass(frozen=True)
class AppConfig:
    """Resolved local paths for a clipbrain workspace."""

    data_dir: Path

    @property
    def db_path(self) -> Path:
        return self.data_dir / "favbrain.sqlite3"

    @property
    def transcripts_dir(self) -> Path:
        return self.data_dir / "archive" / "transcripts"

    @property
    def notes_dir(self) -> Path:
        return self.data_dir / "archive" / "notes"

    @property
    def skills_dir(self) -> Path:
        return self.data_dir / "skills"

    @property
    def patterns_dir(self) -> Path:
        return self.data_dir / "patterns"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.transcripts_dir.mkdir(parents=True, exist_ok=True)
        self.notes_dir.mkdir(parents=True, exist_ok=True)
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        self.patterns_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls, data_dir: str | Path | None = None) -> "AppConfig":
        load_dotenv()
        if data_dir is not None:
            resolved = Path(data_dir).expanduser().resolve()
        else:
            env_home = setting("HOME", "DATA_DIR")
            if env_home:
                resolved = Path(env_home).expanduser().resolve()
            else:
                current, legacy = Path.home() / ".clipbrain", Path.home() / ".favbrain"
                resolved = (legacy if not current.exists() and legacy.is_dir() else current).resolve()
        return cls(data_dir=resolved)
