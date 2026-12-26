"""Open-Core local-only NDJSON v1 usage telemetry recorder for ClipBrain / iClip.

Domain: Local usage telemetry (write-only JSONL, zero network, zero content/PII capture).
IO: Appends 0o600 UTF-8 NDJSON lines to <data_dir>/usage_telemetry.jsonl (or CLIPBRAIN_TELEMETRY_LOG)
    with 5 MiB atomic single-backup rotation (.1). Never touches SQLite or external services.
Docs: docs/guide.md.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import threading
import time
from typing import Any

SCHEMA_VERSION = 1
APP_ID = "iclip"
DEFAULT_LOG_FILENAME = "usage_telemetry.jsonl"
MAX_LOG_BYTES = 5 * 1024 * 1024  # 5 MiB rotation cap
MAX_BODY_BYTES = 64 * 1024  # 64 KiB HTTP payload cap
PV_DEDUP_WINDOW_SEC = 30.0
ACTION_DEDUP_WINDOW_SEC = 2.0
MAX_DEDUP_ENTRIES = 1024

EVENT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
SOURCE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
META_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,48}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")

MAX_TARGET_LEN = 160
MAX_META_STR_LEN = 120
MAX_META_JSON_BYTES = 1024

PROBE_HEADERS: tuple[str, ...] = ("x-health-check", "x-workbench-probe", "x-probe")
PROBE_SOURCES: frozenset[str] = frozenset(
    {"probe", "healthcheck", "health_check", "health-check", "bot", "crawler"}
)
SENSITIVE_KEY_SUBSTRINGS: tuple[str, ...] = (
    "token",
    "secret",
    "cookie",
    "password",
    "key",
    "balance",
    "amount",
    "shares",
    "account",
    "text",
    "content",
    "prompt",
    "clipboard",
    "path",
    "email",
    "phone",
    "url",
    "query",
    "note",
)

CANONICAL_VIEWS: dict[str, dict[str, str]] = {
    "iclip-favorites": {
        "page_id": "iclip-favorites",
        "route": "iclip://favorites",
        "title": "iClip · 收藏夹",
    },
    "iclip-radar": {
        "page_id": "iclip-radar",
        "route": "iclip://radar",
        "title": "iClip · 爆款雷达",
    },
    "iclip-layers": {
        "page_id": "iclip-layers",
        "route": "iclip://layers",
        "title": "iClip · 知识分层",
    },
    "iclip-sessions": {
        "page_id": "iclip-sessions",
        "route": "iclip://sessions",
        "title": "iClip · 历史会话",
    },
}

VIEW_ALIASES: dict[str, str] = {
    # Favorites / library module
    "iclip-favorites": "iclip-favorites",
    "favorites": "iclip-favorites",
    "library": "iclip-favorites",
    "all": "iclip-favorites",
    "unread": "iclip-favorites",
    "folders": "iclip-favorites",
    "creators": "iclip-favorites",
    "creator-home": "iclip-favorites",
    "skills": "iclip-favorites",
    "trash": "iclip-favorites",
    # Viral radar module
    "iclip-radar": "iclip-radar",
    "radar": "iclip-radar",
    # Knowledge layers / push action inbox module
    "iclip-layers": "iclip-layers",
    "layers": "iclip-layers",
    "lod": "iclip-layers",
    "push": "iclip-layers",
    # Chat history sessions module
    "iclip-sessions": "iclip-sessions",
    "sessions": "iclip-sessions",
    "chats": "iclip-sessions",
    "chat-history": "iclip-sessions",
}

_PATH_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.Lock] = {}


def _get_path_lock(path: Path) -> threading.Lock:
    key = os.path.realpath(os.fspath(path))
    with _PATH_LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _PATH_LOCKS[key] = lock
        return lock


def _clean_text(value: str, max_len: int) -> str:
    cleaned = _CONTROL_CHARS_RE.sub("", value).strip()
    return cleaned[:max_len]


def _normalize_optional_target(raw: Any, field_name: str) -> str:
    if raw is None:
        return ""
    if isinstance(raw, bool):
        raise ValueError(f"Field '{field_name}' must be a string or integer")
    if isinstance(raw, int):
        return _clean_text(str(raw), MAX_TARGET_LEN)
    if isinstance(raw, str):
        return _clean_text(raw, MAX_TARGET_LEN)
    raise ValueError(f"Field '{field_name}' must be a string or integer")


def _normalize_source(raw: Any) -> str:
    if raw is None:
        return "mac_app"
    if not isinstance(raw, str):
        raise ValueError("Field 'source' must be a string")
    val = raw.strip().lower()
    if val and SOURCE_RE.fullmatch(val):
        return val
    return "mac_app"


def normalize_page_view_target(raw_page_id: Any) -> dict[str, str]:
    """Normalize a module page_id or alias into its canonical {page_id, route, title} entry."""
    if not isinstance(raw_page_id, str):
        raise ValueError("Field 'page_id' is required")
    key = raw_page_id.strip().lower()
    canonical_id = VIEW_ALIASES.get(key)
    if not canonical_id:
        raise ValueError(f"Unknown telemetry page_id: {key!r}")
    return dict(CANONICAL_VIEWS[canonical_id])


def sanitize_meta(raw_meta: Any) -> dict[str, Any]:
    """Strip sensitive keys, keep only flat bounded scalars, and enforce <= 1024 B compact JSON."""
    if raw_meta is None:
        return {}
    if not isinstance(raw_meta, dict):
        raise ValueError("Field 'meta' must be an object")
    out: dict[str, Any] = {}
    for raw_key, raw_val in raw_meta.items():
        if not isinstance(raw_key, str):
            continue
        key = raw_key.strip()
        if not key or not META_KEY_RE.fullmatch(key):
            continue
        key_low = key.lower()
        if any(sub in key_low for sub in SENSITIVE_KEY_SUBSTRINGS):
            continue
        if isinstance(raw_val, bool):
            val: Any = raw_val
        elif isinstance(raw_val, int):
            val = raw_val
        elif isinstance(raw_val, float):
            if not math.isfinite(raw_val):
                continue
            val = raw_val
        elif isinstance(raw_val, str):
            val = _clean_text(raw_val, MAX_META_STR_LEN)
        else:
            continue
        candidate = {**out, key: val}
        encoded = json.dumps(candidate, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > MAX_META_JSON_BYTES:
            continue
        out[key] = val
    return out


def is_probe_request(headers: Mapping[str, str] | None, source: Any = None) -> bool:
    """Detect automated health checks, probes, bots, and crawlers that must not pollute telemetry."""
    if isinstance(source, str) and source.strip().lower() in PROBE_SOURCES:
        return True
    if not headers:
        return False
    for name, value in headers.items():
        if name.lower() in PROBE_HEADERS:
            norm = str(value or "").strip().lower()
            if norm not in ("", "0", "false"):
                return True
    return False


def is_telemetry_disabled() -> bool:
    """Return True when CLIPBRAIN_TELEMETRY_DISABLED requests silent opt-out."""
    raw = os.environ.get("CLIPBRAIN_TELEMETRY_DISABLED", "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def resolve_telemetry_log_path(data_dir: Path, explicit_path: Path | None = None) -> Path:
    """Resolve telemetry JSONL path: explicit arg > CLIPBRAIN_TELEMETRY_LOG > <data_dir>/usage_telemetry.jsonl."""
    if explicit_path is not None:
        return explicit_path.expanduser()
    env_override = os.environ.get("CLIPBRAIN_TELEMETRY_LOG", "").strip()
    if env_override:
        return Path(env_override).expanduser()
    return data_dir / DEFAULT_LOG_FILENAME


def _format_utc_iso_ms(ts_ms: int) -> str:
    return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class UsageTelemetryRecorder:
    """Thread-safe, fail-open local NDJSON v1 usage telemetry writer with dedup and rotation."""

    def __init__(
        self,
        data_dir: Path,
        *,
        read_only: bool = False,
        log_path: Path | None = None,
        disabled: bool | None = None,
        max_bytes: int = MAX_LOG_BYTES,
        pv_dedup_sec: float = PV_DEDUP_WINDOW_SEC,
        action_dedup_sec: float = ACTION_DEDUP_WINDOW_SEC,
        clock: Callable[[], float] | None = None,
        wall_clock: Callable[[], float] | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.read_only = bool(read_only)
        self._explicit_log_path = Path(log_path) if log_path is not None else None
        self._disabled = disabled
        self.max_bytes = max(1, int(max_bytes))
        self.pv_dedup_sec = max(0.0, float(pv_dedup_sec))
        self.action_dedup_sec = max(0.0, float(action_dedup_sec))
        self._clock = clock or time.monotonic
        self._wall_clock = wall_clock or time.time
        self._dedup_lock = threading.Lock()
        self._last_pv: dict[str, float] = {}
        self._last_action: dict[tuple[str, str, str], float] = {}

    @property
    def log_path(self) -> Path:
        return resolve_telemetry_log_path(self.data_dir, self._explicit_log_path)

    def _is_ignored_mode(self) -> str | None:
        if self.read_only:
            return "read_only"
        disabled = self._disabled if self._disabled is not None else is_telemetry_disabled()
        if disabled:
            return "disabled"
        return None

    def _prune_dedup_unlocked(self, table: dict[Any, float], window: float, now_mono: float) -> None:
        if len(table) <= MAX_DEDUP_ENTRIES:
            return
        cutoff = now_mono - window
        expired = [k for k, ts in table.items() if ts <= cutoff]
        for k in expired:
            table.pop(k, None)
        if len(table) > MAX_DEDUP_ENTRIES:
            table.clear()

    def _append_record(self, record: dict[str, Any]) -> bool:
        target = self.log_path
        rotated = target.with_name(target.name + ".1")
        # Never follow symlinks on the telemetry file or its single backup.
        if target.is_symlink() or rotated.is_symlink():
            return False
        line_bytes = (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        lock = _get_path_lock(target)
        with lock:
            if target.is_symlink() or rotated.is_symlink():
                return False
            if target.exists() and target.is_dir():
                return False
            if rotated.exists() and rotated.is_dir():
                return False
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                cur_size = target.stat().st_size
                if cur_size > self.max_bytes or (cur_size > 0 and cur_size + len(line_bytes) > self.max_bytes):
                    os.replace(target, rotated)
            flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0)
            fd = os.open(os.fspath(target), flags, 0o600)
            try:
                with os.fdopen(fd, "ab") as handle:
                    handle.write(line_bytes)
                    handle.flush()
            finally:
                try:
                    if os.name == "posix":
                        os.chmod(target, 0o600)
                except OSError:
                    pass
        return True

    def record_page_view(
        self,
        payload: Mapping[str, Any],
        *,
        headers: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        """Validate, dedup (30s), and append a v1 page_view event. Fails open on write errors."""
        if is_probe_request(headers, payload.get("source")):
            return {"ok": True, "recorded": False, "ignored": True, "reason": "probe"}
        skip_reason = self._is_ignored_mode()
        if skip_reason:
            return {"ok": True, "recorded": False, "ignored": True, "reason": skip_reason}

        canonical = normalize_page_view_target(payload.get("page_id"))
        source = _normalize_source(payload.get("source"))
        clean_meta = sanitize_meta(payload.get("meta"))
        page_id = canonical["page_id"]

        now_mono = self._clock()
        with self._dedup_lock:
            prev = self._last_pv.get(page_id)
            if prev is not None and (now_mono - prev) < self.pv_dedup_sec:
                return {"ok": True, "recorded": False, "deduped": True, "page_id": page_id}

            ts_ms = int(self._wall_clock() * 1000)
            record: dict[str, Any] = {
                "v": SCHEMA_VERSION,
                "kind": "page_view",
                "app": APP_ID,
                "page_id": page_id,
                "route": canonical["route"],
                "title": canonical["title"],
                "source": source,
                "ts": _format_utc_iso_ms(ts_ms),
                "ts_ms": ts_ms,
            }
            if clean_meta:
                record["meta"] = clean_meta

            try:
                written = self._append_record(record)
            except Exception:
                return {"ok": True, "recorded": False, "degraded": True, "page_id": page_id}
            if not written:
                return {"ok": True, "recorded": False, "degraded": True, "page_id": page_id}

            self._last_pv[page_id] = now_mono
            self._prune_dedup_unlocked(self._last_pv, self.pv_dedup_sec, now_mono)
            return {"ok": True, "recorded": True, "kind": "page_view", "page_id": page_id}

    def record_action(
        self,
        payload: Mapping[str, Any],
        *,
        headers: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        """Validate, sanitize, dedup (2s), and append a v1 action event. Fails open on write errors."""
        if is_probe_request(headers, payload.get("source")):
            return {"ok": True, "recorded": False, "ignored": True, "reason": "probe"}
        skip_reason = self._is_ignored_mode()
        if skip_reason:
            return {"ok": True, "recorded": False, "ignored": True, "reason": skip_reason}

        raw_event = payload.get("event_name")
        if not isinstance(raw_event, str):
            raise ValueError("Field 'event_name' is required")
        event_name = raw_event.strip().lower()
        if not EVENT_NAME_RE.fullmatch(event_name):
            raise ValueError(f"Invalid telemetry event_name: {raw_event!r}")

        canonical = normalize_page_view_target(payload.get("page_id"))
        page_id = canonical["page_id"]
        target_id = _normalize_optional_target(payload.get("target_id"), "target_id")
        target_label = _normalize_optional_target(payload.get("target_label"), "target_label")
        source = _normalize_source(payload.get("source"))
        clean_meta = sanitize_meta(payload.get("meta"))

        dedup_key = (event_name, page_id, target_id)
        now_mono = self._clock()
        with self._dedup_lock:
            prev = self._last_action.get(dedup_key)
            if prev is not None and (now_mono - prev) < self.action_dedup_sec:
                return {"ok": True, "recorded": False, "deduped": True, "event_name": event_name, "page_id": page_id}

            ts_ms = int(self._wall_clock() * 1000)
            record: dict[str, Any] = {
                "v": SCHEMA_VERSION,
                "kind": "action",
                "app": APP_ID,
                "event_name": event_name,
                "page_id": page_id,
                "target_id": target_id,
                "target_label": target_label,
                "source": source,
                "meta": clean_meta,
                "ts": _format_utc_iso_ms(ts_ms),
                "ts_ms": ts_ms,
            }

            try:
                written = self._append_record(record)
            except Exception:
                return {"ok": True, "recorded": False, "degraded": True, "event_name": event_name, "page_id": page_id}
            if not written:
                return {"ok": True, "recorded": False, "degraded": True, "event_name": event_name, "page_id": page_id}

            self._last_action[dedup_key] = now_mono
            self._prune_dedup_unlocked(self._last_action, self.action_dedup_sec, now_mono)
            return {"ok": True, "recorded": True, "kind": "action", "event_name": event_name, "page_id": page_id}
