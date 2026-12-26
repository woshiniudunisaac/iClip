"""External read-only sync state machine, cross-process guardrails, and in-process scheduler.

Domain: Open-Core Sync Engine (30-day / 100-item init cap, per-account heads, shared cross-process
        rate limits/locking, binding-generation unbind isolation, incremental dedup, single-item fetch)
IO: Coordinates Storage sync tables, optional <connectors_dir>/.runtime/ lock+quota state, and
    External Connector subprocesses. Zero OS daemons, zero paid LLM calls.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import re
import tempfile
import threading
import time
from typing import Any, Iterator
import uuid

try:
    import fcntl as _fcntl
except ImportError:  # pragma: no cover - Windows fallback
    _fcntl = None  # type: ignore[assignment]

try:
    import msvcrt as _msvcrt
except ImportError:  # pragma: no cover - POSIX default
    _msvcrt = None  # type: ignore[assignment]

from favbrain.connectors import (
    DATA_ACTION_TIMEOUT_SEC,
    DEFAULT_TIMEOUT_SEC,
    ConnectorExecutionError,
    ConnectorSecurityError,
    ConnectorSpec,
    default_connectors_dir,
    discover_connectors,
    run_connector_action,
    validate_settings_values,
)
from favbrain.ingest import canonicalize_url
from favbrain.security import is_safe_http_url, redact_error
from favbrain.storage import Storage
from favbrain.transcribe import get_item_keyframes_grid_path, needs_transcript_backfill, transcribe_video_item
from favbrain.x_extractor import classify_x_content_types

INITIAL_WINDOW_DAYS = 30
INITIAL_TOTAL_CAP = 100
PAGE_CEILING = 8
SYNC_PAGE_LIMIT = 30
METRIC_BACKFILL_RETRY_SEC = 24 * 3600
MAX_DETAIL_FETCHES_PER_PASS = 15
PREVIEW_TTL_SEC = 900.0
MAX_CACHED_PREVIEWS = 12
DEFAULT_POLL_TICK_SEC = 30.0
AUTH_RECOVERY_PROBE_INTERVAL_SEC = 300.0
_DAY_US = 86_400 * 1_000_000

_DIGITS_RE = re.compile(r"^[0-9]+$")
_SIMPLE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
_RISK_STOP_CODES = frozenset(
    ("CAPTCHA_REQUIRED", "RISK_CONTROL", "VERIFY_REQUIRED", "RATE_LIMITED", "QUOTA_EXCEEDED", "ACCOUNT_CHANGED")
)
_AUTH_STOP_CODES = frozenset(("AUTH_REQUIRED", "AUTH_EXPIRED", "SCOPE_INSUFFICIENT"))
_AUTH_MSG_RE = re.compile(r"(登录|授权|过期|扫码|重新授权|auth|token|scope|expired)", re.IGNORECASE)
_RISK_MSG_RE = re.compile(r"(风控|验证|限额|限流|频率|captcha|risk|rate|quota|verify)", re.IGNORECASE)

_PROC_LOCKS_GUARD = threading.Lock()
_PROC_LOCKS: dict[str, threading.Lock] = {}


def _get_proc_lock(key: str) -> threading.Lock:
    with _PROC_LOCKS_GUARD:
        lock = _PROC_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _PROC_LOCKS[key] = lock
        return lock


@contextmanager
def _cross_process_lock(lock_path: Path) -> Iterator[None]:
    """Serialize access across threads in this process and across separate engine/app processes."""
    norm_key = os.path.realpath(os.fspath(lock_path))
    thread_lock = _get_proc_lock(norm_key)
    with thread_lock:
        lock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fh = lock_path.open("a+b")
        locked_win = False
        try:
            if _fcntl is not None:
                _fcntl.flock(fh.fileno(), _fcntl.LOCK_EX)
            elif _msvcrt is not None:
                while True:
                    try:
                        fh.seek(0, os.SEEK_END)
                        if fh.tell() == 0:
                            fh.write(b" ")
                            fh.flush()
                        fh.seek(0)
                        _msvcrt.locking(fh.fileno(), _msvcrt.LK_NBLCK, 1)
                        locked_win = True
                        break
                    except OSError:
                        time.sleep(0.01)
            yield
        finally:
            if _fcntl is not None:
                try:
                    _fcntl.flock(fh.fileno(), _fcntl.LOCK_UN)
                except OSError:
                    pass
            elif _msvcrt is not None and locked_win:
                try:
                    fh.seek(0)
                    _msvcrt.locking(fh.fileno(), _msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
            fh.close()


@contextmanager
def _try_cross_process_lock(lock_path: Path) -> Iterator[bool]:
    """Try to acquire an in-process + OS file lock without blocking; yield True if acquired else False."""
    norm_key = os.path.realpath(os.fspath(lock_path))
    thread_lock = _get_proc_lock(norm_key)
    if not thread_lock.acquire(blocking=False):
        yield False
        return
    fh = None
    locked_posix = False
    locked_win = False
    acquired = False
    try:
        lock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fh = lock_path.open("a+b")
        if _fcntl is not None:
            try:
                _fcntl.flock(fh.fileno(), _fcntl.LOCK_EX | _fcntl.LOCK_NB)
                locked_posix = True
                acquired = True
            except OSError:
                acquired = False
        elif _msvcrt is not None:
            try:
                fh.seek(0, os.SEEK_END)
                if fh.tell() == 0:
                    fh.write(b" ")
                    fh.flush()
                fh.seek(0)
                _msvcrt.locking(fh.fileno(), _msvcrt.LK_NBLCK, 1)
                locked_win = True
                acquired = True
            except OSError:
                acquired = False
        else:
            acquired = True
        if acquired:
            try:
                payload = f"pid={os.getpid()} ts={_us_to_iso(_dt_to_us(_utc_now()))}\n".encode("utf-8")
                if _fcntl is not None:
                    fh.seek(0)
                    fh.truncate()
                    fh.write(payload)
                elif _msvcrt is not None:
                    # Keep byte 0 intact while locked on Windows so peers never race on truncation.
                    fh.seek(1)
                    fh.write(payload)
                fh.flush()
            except OSError:
                pass
        yield acquired
    finally:
        if fh is not None:
            if locked_posix and _fcntl is not None:
                try:
                    _fcntl.flock(fh.fileno(), _fcntl.LOCK_UN)
                except OSError:
                    pass
            elif locked_win and _msvcrt is not None:
                try:
                    fh.seek(0)
                    _msvcrt.locking(fh.fileno(), _msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
            fh.close()
        thread_lock.release()


def _parse_expires_at_dt(raw: str | None) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_expiry_suffix(expires_at: str, now_dt: datetime) -> str:
    exp_dt = _parse_expires_at_dt(expires_at)
    if exp_dt is None:
        return ""
    remain_sec = int((exp_dt - now_dt.astimezone(timezone.utc)).total_seconds())
    if remain_sec <= 0:
        return "授权令牌已过期。"
    hours = remain_sec // 3600
    mins = (remain_sec % 3600) // 60
    if hours > 0:
        return f"令牌剩余约 {hours} 小时 {mins} 分钟。"
    return f"令牌剩余约 {max(1, mins)} 分钟。"


class SyncGuardError(RuntimeError):
    """Raised when a sync guardrail blocks execution (window, quota, circuit, consent, disabled, or owner)."""

    def __init__(self, code: str, message: str, *, status_code: int = 409) -> None:
        super().__init__(redact_error(message))
        self.code = code
        self.message = redact_error(message)
        self.status_code = status_code


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _local_now() -> datetime:
    return datetime.now().astimezone()


def _dt_to_us(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(round(dt.astimezone(timezone.utc).timestamp() * 1_000_000))


def _dt_to_ms(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(round(dt.astimezone(timezone.utc).timestamp() * 1_000))


def _us_to_iso(ts_us: int) -> str:
    return datetime.fromtimestamp(ts_us / 1_000_000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")


def parse_collected_us(value: Any, *, now_us: int | None = None) -> int | None:
    """Parse an explicit favorite/collect timestamp into UTC microseconds; never borrow publish time."""
    if value is None or isinstance(value, bool):
        return None
    result: int | None = None
    if isinstance(value, int):
        if value <= 0:
            return None
        digits = len(str(value))
        if digits == 10:
            result = value * 1_000_000
        elif digits == 13:
            result = value * 1_000
        elif digits == 16:
            result = value
        else:
            return None
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if _DIGITS_RE.fullmatch(text):
            num = int(text)
            if num <= 0:
                return None
            if len(text) == 10:
                result = num * 1_000_000
            elif len(text) == 13:
                result = num * 1_000
            elif len(text) == 16:
                result = num
            else:
                return None
        else:
            iso = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
            try:
                parsed = datetime.fromisoformat(iso)
            except ValueError:
                return None
            if parsed.tzinfo is None:
                return None
            result = _dt_to_us(parsed)
    else:
        return None

    if result <= 0:
        return None
    if now_us is not None and result > now_us:
        return None
    return result


def hash_owner(connector_id: str, account_id: str) -> str:
    """Return an irreversible SHA-256 digest binding a connector to one account without storing raw IDs."""
    if not isinstance(account_id, str):
        raise ValueError("account_id must be a non-empty string")
    clean = account_id.strip()
    if not clean or len(clean) > 256 or any(ord(ch) < 32 or ord(ch) == 127 for ch in clean):
        raise ValueError("account_id must be a clean non-empty string (<= 256 chars)")
    return hashlib.sha256(f"{connector_id}\0{clean}".encode("utf-8")).hexdigest()


def _hash_key(work_key: str) -> str:
    return hashlib.sha256(work_key.encode("utf-8")).hexdigest()[:32]


def requires_owner_identity(spec: ConnectorSpec) -> bool:
    return ("auth" in spec.capabilities) or (spec.auth_mode != "none")


def validate_sync_window(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("Sync window must be an object")
    enabled = raw.get("enabled")
    if type(enabled) is not bool:
        raise ValueError("window.enabled must be a boolean")
    start_min = raw.get("start_minute")
    end_min = raw.get("end_minute")
    if type(start_min) is not int or not (0 <= start_min < 1440):
        raise ValueError("window.start_minute must be an integer between 0 and 1439")
    if type(end_min) is not int or not (0 <= end_min < 1440):
        raise ValueError("window.end_minute must be an integer between 0 and 1439")
    if start_min == end_min:
        raise ValueError("window.start_minute and window.end_minute cannot be equal")
    # The onboarding schedule must not silently restrict manual imports.
    # Existing user-defined windows still guard both manual and background reads.
    if type(raw.get("automatic_only", False)) is not bool:
        raise ValueError("window.automatic_only must be a boolean")
    return {
        **({"automatic_only": True} if raw.get("automatic_only") else {}),
        "enabled": enabled,
        "start_minute": start_min,
        "end_minute": end_min,
    }


def in_sync_window(window_cfg: dict[str, Any] | None, local_dt: datetime) -> bool:
    """Check whether local_dt falls within the configured daily window (supports cross-midnight)."""
    if not isinstance(window_cfg, dict) or not window_cfg.get("enabled"):
        return False
    start = window_cfg.get("start_minute")
    end = window_cfg.get("end_minute")
    if type(start) is not int or type(end) is not int or not (0 <= start < 1440) or not (0 <= end < 1440):
        return False
    if start == end:
        return False
    now_min = local_dt.hour * 60 + local_dt.minute
    if start < end:
        return start <= now_min < end
    return now_min >= start or now_min < end


_COLLECT_TIME_KEYS = (
    "collected_at",
    "collect_time",
    "collectTime",
    "favorite_time",
    "favoriteTime",
    "favorited_at",
)


def _has_explicit_collect_time(raw_item: dict[str, Any]) -> bool:
    for key in _COLLECT_TIME_KEYS:
        if key not in raw_item or raw_item[key] is None:
            continue
        val = raw_item[key]
        if isinstance(val, str) and not val.strip():
            continue
        return True
    return False


def _extract_collected_us(raw_item: dict[str, Any], *, now_us: int) -> int | None:
    for key in _COLLECT_TIME_KEYS:
        if key in raw_item and raw_item[key] is not None:
            parsed = parse_collected_us(raw_item[key], now_us=now_us)
            if parsed is not None:
                return parsed
    return None


def _normalize_candidate(
    raw_item: dict[str, Any],
    spec: ConnectorSpec,
    *,
    now_us: int,
) -> tuple[dict[str, Any], str] | None:
    """Normalize a connector favorite entry; keep any detail_token strictly out of persisted fields."""
    if not isinstance(raw_item, dict):
        return None
    raw_url = str(raw_item.get("url") or "").strip()
    if not raw_url or not is_safe_http_url(raw_url):
        return None
    canon_input = str(raw_item.get("canonical_url") or raw_url).strip()
    if canon_input.startswith(("http://", "https://")):
        canon_url = canonicalize_url(canon_input) if is_safe_http_url(canon_input) else canonicalize_url(raw_url)
    else:
        canon_url = canonicalize_url(raw_url)

    work_key = str(raw_item.get("work_key") or canon_url).strip()[:240]
    if not work_key:
        return None
    collected_us = _extract_collected_us(raw_item, now_us=now_us)
    detail_token = str(raw_item.get("detail_token") or "").strip()[:4096]
    platform = str(raw_item.get("platform") or spec.platform).strip()[:24] or spec.platform
    title = str(raw_item.get("title") or raw_url).strip()[:300]
    author = str(raw_item.get("author") or "").strip()[:120]
    summary = str(raw_item.get("summary") or "").strip()[:1000]
    raw_text = str(raw_item.get("raw_text") or "")
    transcript_md = str(raw_item.get("transcript_md") or "")
    cover_url = str(raw_item.get("cover_url") or "").strip()
    if cover_url and not is_safe_http_url(cover_url):
        cover_url = ""
    raw_dur = raw_item.get("duration_sec", 0)
    duration_sec = int(raw_dur) if isinstance(raw_dur, int) and not isinstance(raw_dur, bool) and raw_dur >= 0 else 0

    def _safe_metric(key: str) -> int:
        val = raw_item.get(key, 0)
        if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
            return val
        return 0

    likes = _safe_metric("likes")
    collects = _safe_metric("collects")
    shares = _safe_metric("shares")
    comments = _safe_metric("comments")
    views = _safe_metric("views")
    needs_detail = bool(raw_item.get("needs_detail", False)) and not bool(transcript_md.strip())

    source_meta: dict[str, Any] = {
        "connector_id": spec.id,
        "work_key": work_key,
    }
    if collected_us is not None:
        source_meta["collected_at"] = _us_to_iso(collected_us)
    tags = raw_item.get("tags")
    if isinstance(tags, list):
        clean_tags = [str(t).strip()[:48] for t in tags if isinstance(t, str) and str(t).strip()][:20]
        if clean_tags:
            source_meta["tags"] = clean_tags
    if platform == "x":
        raw_meta_in = raw_item.get("raw_metadata") if isinstance(raw_item.get("raw_metadata"), dict) else {}
        allowed_x_meta = (
            "has_quote",
            "quoted_author",
            "quoted_handle",
            "quoted_url",
            "external_links",
            "expanded_links_count",
            "blocked_external_links",
            "has_video",
            "video_count",
            "video_transcribed",
            "video_duration_sec",
            "has_article",
            "article_title",
            "author_url",
            "author_handle",
            "published_at",
            "metrics",
            "x_provider",
            "x_content_type",
            "x_types",
        )
        for mk in allowed_x_meta:
            if mk in raw_meta_in and mk not in ("connector_id", "work_key"):
                source_meta[mk] = raw_meta_in[mk]
        if raw_item.get("has_video") and not source_meta.get("has_video"):
            source_meta["has_video"] = True
        if isinstance(raw_item.get("external_links"), list) and raw_item["external_links"] and not source_meta.get("external_links"):
            source_meta["external_links"] = raw_item["external_links"]
        x_ctype, x_types = classify_x_content_types(
            {
                **source_meta,
                **({"video_duration_sec": duration_sec} if duration_sec > 0 and not source_meta.get("video_duration_sec") else {}),
            }
        )
        source_meta["x_content_type"] = x_ctype
        source_meta["x_types"] = x_types
    elif platform == "github" and isinstance(raw_item.get("raw_metadata"), dict):
        allowed_gh_meta = ("full_name", "language", "topics", "stars", "forks", "license", "starred_at")
        for mk in allowed_gh_meta:
            if mk in raw_item["raw_metadata"] and mk not in ("connector_id", "work_key"):
                source_meta[mk] = raw_item["raw_metadata"][mk]
    elif platform == "youtube" and isinstance(raw_item.get("raw_metadata"), dict):
        allowed_yt_meta = (
            "video_id",
            "playlist_id",
            "playlist_title",
            "published_at",
            "fetch_engine",
            "chapters",
            "chapter_count",
            "subtitle_lang",
            "subtitle_kind",
        )
        for mk in allowed_yt_meta:
            if mk in raw_item["raw_metadata"] and mk not in ("connector_id", "work_key"):
                source_meta[mk] = raw_item["raw_metadata"][mk]

    raw_stream = str(raw_item.get("source_stream") or "").strip()[:32]
    raw_streams_in = raw_item.get("source_streams")
    source_streams: list[str] = []
    if isinstance(raw_streams_in, list):
        for s in raw_streams_in:
            cs = str(s or "").strip()[:32]
            if cs and cs not in source_streams:
                source_streams.append(cs)
    if raw_stream and raw_stream not in source_streams:
        source_streams.insert(0, raw_stream)

    record: dict[str, Any] = {
        "work_key": work_key,
        "url": raw_url,
        "canonical_url": canon_url,
        "platform": platform,
        "title": title,
        "author": author,
        "summary": summary,
        "raw_text": raw_text,
        "transcript_md": transcript_md,
        "cover_url": cover_url,
        "duration_sec": duration_sec,
        "likes": likes,
        "collects": collects,
        "shares": shares,
        "comments": comments,
        "views": views,
        "collected_us": collected_us,
        "has_explicit_collect_time": _has_explicit_collect_time(raw_item),
        "created_at": _us_to_iso(collected_us) if collected_us is not None else "",
        "needs_detail": needs_detail,
        "source_meta": source_meta,
    }
    if source_streams:
        record["source_stream"] = source_streams[0]
        record["source_streams"] = source_streams
    return record, detail_token


def _persistable_record(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "url": record["url"],
        "canonical_url": record["canonical_url"],
        "platform": record["platform"],
        "title": record["title"],
        "author": record["author"],
        "summary": record["summary"],
        "raw_text": record["raw_text"],
        "transcript_md": record["transcript_md"],
        "cover_url": record["cover_url"],
        "duration_sec": record["duration_sec"],
        "likes": int(record.get("likes") or 0),
        "collects": int(record.get("collects") or 0),
        "shares": int(record.get("shares") or 0),
        "comments": int(record.get("comments") or 0),
        "views": int(record.get("views") or 0),
        "created_at": record["created_at"],
        "source_meta": dict(record["source_meta"]),
    }


def _preview_item_summary(record: dict[str, Any], *, is_duplicate: bool) -> dict[str, Any]:
    return {
        "work_key": record["work_key"],
        "url": record["url"],
        "canonical_url": record["canonical_url"],
        "platform": record["platform"],
        "title": record["title"],
        "author": record["author"],
        "summary": record["summary"][:200],
        "collected_at": record["created_at"],
        "is_duplicate": is_duplicate,
    }


class SyncEngine:
    """Coordinates external read-only connectors, shared guardrails, history previews, and polling."""

    def __init__(
        self,
        storage: Storage,
        *,
        connectors_dir: Path | None = None,
        home: Path | None = None,
        now_fn: Callable[[], datetime] = _utc_now,
        local_now_fn: Callable[[], datetime] = _local_now,
        sleep_fn: Callable[[float], None] | None = None,
        jitter_fn: Callable[[float, float], float] = random.uniform,
        runner_fn: Callable[..., dict[str, Any]] = run_connector_action,
        poll_tick_sec: float = DEFAULT_POLL_TICK_SEC,
        include_builtins: bool | None = None,
        transcribe_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.storage = storage
        self.connectors_dir = connectors_dir
        self._home = home
        self._now_fn = now_fn
        self._local_now_fn = local_now_fn
        self._custom_sleep_fn = sleep_fn
        self._jitter_fn = jitter_fn
        self._runner_fn = runner_fn
        self._poll_tick_sec = max(0.05, float(poll_tick_sec))
        self._include_builtins_explicit = include_builtins
        self._transcribe_fn = transcribe_fn

        self._state_lock = threading.Lock()
        self._previews: dict[str, dict[str, Any]] = {}
        self._detail_previews: dict[str, dict[str, Any]] = {}
        self._ephemeral_detail_tokens: dict[tuple[str, str, str], str] = {}
        self._progress: dict[str, Any] = {
            "active": False,
            "connector_id": "",
            "phase": "idle",
            "message": "",
            "added": 0,
            "duplicates": 0,
            "skipped": 0,
        }
        self._stopped = False
        self._stop_event = threading.Event()
        self._scheduler_thread: threading.Thread | None = None
        self._task_seq = 0
        self._active_tasks: dict[int, tuple[str, threading.Event, threading.Thread]] = {}
        self._post_lock = threading.Lock()
        self._post_thread: threading.Thread | None = None
        self._post_pending_ids: list[int] = []
        self._post_cover_queue: list[tuple[int, str]] = []
        if not getattr(storage, "read_only", False):
            try:
                storage.purge_stale_pending_details()
            except Exception:
                pass

    def _metric_backfill_due(self, connector_id: str) -> bool:
        """True when this source still has all-zero-metric rows and no deep refresh ran within 24h."""
        last = self.storage.get_sync_setting(f"metric_backfill_at:{connector_id}", 0)
        try:
            last_ts = float(last or 0)
        except (TypeError, ValueError):
            last_ts = 0.0
        if time.time() - last_ts < METRIC_BACKFILL_RETRY_SEC:
            return False
        return self.storage.count_zero_metric_items(connector_id) > 0

    def _schedule_post_process(
        self,
        item_ids: list[int],
        cover_items: list[tuple[int, str]] = (),
    ) -> None:
        """Enqueue newly synced items for non-blocking background cover caching & opt-in AI auto-processing."""
        if self._stopped or self._stop_event.is_set() or getattr(self.storage, "read_only", False):
            return
        clean_ids = [int(i) for i in item_ids if int(i) > 0]
        clean_covers = [(int(i), str(u).strip()) for i, u in cover_items if int(i) > 0 and str(u).strip().startswith(("http://", "https://"))]
        if not clean_ids and not clean_covers:
            return
        with self._post_lock:
            seen_ids = set(self._post_pending_ids)
            for iid in clean_ids:
                if iid not in seen_ids:
                    self._post_pending_ids.append(iid)
                    seen_ids.add(iid)
            seen_cov = {i for i, _ in self._post_cover_queue}
            for iid, url in clean_covers:
                if iid not in seen_cov:
                    self._post_cover_queue.append((iid, url))
                    seen_cov.add(iid)
            if self._post_thread is not None and self._post_thread.is_alive():
                return
            th = threading.Thread(
                target=self._run_post_process_loop,
                name="iclip-auto-postprocess",
                daemon=True,
            )
            self._post_thread = th
            th.start()

    def _run_post_process_loop(self) -> None:
        """Serial, stop-interruptible consumer: caches covers, then runs auto_classify / auto_structure if enabled."""
        from favbrain.ai_cli import get_ai_config, is_ai_ready
        from favbrain.ai_engine import batch_classify_items_with_cli, structure_item_with_cli

        while not self._stopped and not self._stop_event.is_set():
            with self._post_lock:
                cov_batch = self._post_cover_queue[:20]
                del self._post_cover_queue[:20]
                id_batch = self._post_pending_ids[:10]
                del self._post_pending_ids[:10]
                if not cov_batch and not id_batch:
                    self._post_thread = None
                    return

            # 1) Cache remote cover images locally so ~14-day signed URLs survive expiration.
            if cov_batch:
                try:
                    from favbrain.server import _load_or_fetch_cover

                    for iid, curl in cov_batch:
                        if self._stopped or self._stop_event.is_set():
                            return
                        try:
                            _load_or_fetch_cover(self.storage.config.data_dir, iid, curl)
                        except Exception:
                            continue
                except Exception:
                    pass

            if not id_batch or self._stopped or self._stop_event.is_set():
                continue

            # 2) Opt-in AI post-processing (strictly fill-empty, never mock, respects folder_locked=1).
            try:
                cfg = get_ai_config(self.storage)
                if not is_ai_ready(self.storage):
                    continue
                want_classify = bool(cfg.get("auto_classify", False))
                want_structure = bool(cfg.get("auto_structure", False))
            except Exception:
                continue

            if want_classify and not self._stop_event.is_set():
                cls_ids: list[int] = []
                for iid in id_batch:
                    it = self.storage.get_item(iid, include_transcript=False)
                    if it and not it.get("deleted_at") and it.get("folder_id") is None and not bool(it.get("folder_locked")):
                        cls_ids.append(iid)
                if cls_ids and self.storage.list_folders():
                    try:
                        batch_classify_items_with_cli(
                            self.storage,
                            cls_ids,
                            force=False,
                            only_unclassified=True,
                            stop_event=self._stop_event,
                            budget_sec=180.0,
                        )
                    except Exception:
                        pass

            if want_structure and not self._stop_event.is_set():
                from favbrain.queue_manager import enqueue_queue_job

                for iid in id_batch:
                    it_q = self.storage.get_item(iid, include_transcript=False)
                    if it_q and not it_q.get("deleted_at") and not str(it_q.get("structured_md") or "").strip():
                        enqueue_queue_job(
                            self.storage,
                            "item",
                            iid,
                            title=str(it_q.get("title") or ""),
                            platform=str(it_q.get("platform") or "web"),
                            job_type="extract_read",
                        )
                for iid in id_batch:
                    if self._stopped or self._stop_event.is_set():
                        return
                    it = self.storage.get_item(iid, include_transcript=True)
                    if not it or it.get("deleted_at"):
                        continue
                    if str(it.get("structured_md") or "").strip():
                        continue
                    # Always attempt real full-video transcript extraction ONCE before structuring
                    # so captions never silently masquerade as full spoken transcripts.
                    if needs_transcript_backfill(it, storage=self.storage):
                        try:
                            if self._transcribe_fn is not None:
                                self._transcribe_fn(self.storage, it)
                            else:
                                transcribe_video_item(self.storage, it, home=self._home)
                        except Exception:
                            pass
                        it = self.storage.get_item(iid, include_transcript=True)
                        if not it or it.get("deleted_at"):
                            continue
                        # If a video still lacks a valid full transcript and has no keyframes contact sheet, do not auto-structure its caption.
                        if needs_transcript_backfill(it, storage=self.storage) and get_item_keyframes_grid_path(it, self.storage) is None:
                            continue
                    has_text = bool(
                        str(it.get("transcript_md") or "").strip()
                        or str(it.get("raw_text") or "").strip()
                        or str(it.get("summary") or "").strip()
                        or get_item_keyframes_grid_path(it, self.storage) is not None
                    )
                    if not has_text:
                        continue
                    try:
                        structure_item_with_cli(
                            self.storage,
                            iid,
                            force=False,
                            include_judgment=False,
                            auto_transcribe=False,
                        )
                    except Exception:
                        continue

    def _should_include_builtins(self) -> bool:
        if self._include_builtins_explicit is not None:
            return bool(self._include_builtins_explicit)
        if self.connectors_dir is None:
            return True
        try:
            configured = Path(os.path.realpath(os.fspath(self.connectors_dir.expanduser())))
            default_dir = Path(os.path.realpath(os.fspath(default_connectors_dir(home=self._home).expanduser())))
            return configured == default_dir
        except OSError:
            return False

    def _discover(self) -> tuple[Path | None, dict[str, ConnectorSpec], list[dict[str, str]]]:
        use_builtins = self._should_include_builtins()
        if self.connectors_dir is None and not use_builtins:
            return None, {}, []
        try:
            res = discover_connectors(
                self.connectors_dir,
                data_dir=self.storage.config.data_dir,
                home=self._home,
                include_builtins=use_builtins,
            )
            return res.connectors_dir, res.by_id(), res.errors
        except ConnectorSecurityError as exc:
            return self.connectors_dir, {}, [{"id": "*", "error": redact_error(exc)}]

    def _get_spec(self, connector_id: str) -> ConnectorSpec:
        _, by_id, errors = self._discover()
        spec = by_id.get(connector_id)
        if spec is None:
            for err in errors:
                if err.get("id") == connector_id:
                    raise SyncGuardError("CONNECTOR_ERROR", err["error"], status_code=400)
            raise KeyError(f"Connector '{connector_id}' not found")
        return spec

    def _runtime_dir(self, spec: ConnectorSpec | None = None) -> Path | None:
        if self.connectors_dir is not None and not (spec is not None and spec.builtin and not self.connectors_dir.exists()):
            base = self.connectors_dir
        elif spec is not None and spec.builtin:
            # Keep builtin runtime locks/quotas in a dedicated sibling directory outside the library root
            # so strict data_dir validation never sees unmanaged subdirectories inside data_dir.
            data_dir = self.storage.config.data_dir.expanduser().resolve()
            rt = data_dir.parent / f".{data_dir.name}.sync_runtime"
            if rt.is_symlink():
                raise ConnectorSecurityError("Connectors runtime directory cannot be a symlink.")
            return rt
        else:
            base = spec.directory.parent if spec else None
        if base is None:
            return None
        rt = base / ".runtime"
        if rt.is_symlink():
            raise ConnectorSecurityError("Connectors runtime directory cannot be a symlink.")
        return rt

    def _scheduler_runtime_dir(self) -> Path:
        if self.connectors_dir is not None and self.connectors_dir.exists():
            rt = self.connectors_dir / ".runtime"
        else:
            data_dir = self.storage.config.data_dir.expanduser().resolve()
            rt = data_dir.parent / f".{data_dir.name}.sync_runtime"
        if rt.is_symlink():
            raise ConnectorSecurityError("Connectors runtime directory cannot be a symlink.")
        return rt

    def _record_auth_or_risk_pause(self, spec: ConnectorSpec, code_up: str, message: str) -> None:
        """Persist pause classification and preserve prior automatic=True so auth recovery can safely restore it."""
        if self._stopped or self._stop_event.is_set():
            return
        src = self.storage.get_sync_source(spec.id)
        prev_meta = self.storage.get_sync_setting(f"sync_pause_meta:{spec.id}")
        prev_dict = prev_meta if isinstance(prev_meta, dict) else {}
        pause_kind = "auth" if code_up in _AUTH_STOP_CODES else "risk"
        # Preserve restore_automatic across repeated failures while already paused.
        restore_auto = bool(prev_dict.get("restore_automatic") or (src or {}).get("automatic"))
        now_iso = _us_to_iso(_dt_to_us(self._now_fn()))
        try:
            self.storage.set_sync_setting(
                f"sync_pause_meta:{spec.id}",
                {
                    "pause_kind": pause_kind,
                    "pause_code": code_up,
                    "restore_automatic": restore_auto,
                    "paused_at": str(prev_dict.get("paused_at") or now_iso),
                    "last_probe_at": str(prev_dict.get("last_probe_at") or ""),
                },
            )
        except Exception:
            pass
        self.storage.upsert_sync_source(
            spec.id,
            platform=spec.platform,
            automatic=False,
            last_status="paused",
            last_message=message,
        )

    def _clear_pause_meta(self, connector_id: str) -> None:
        try:
            self.storage.set_sync_setting(f"sync_pause_meta:{connector_id}", {})
        except Exception:
            pass

    def _update_auth_expiry_meta(self, connector_id: str, expires_at: str) -> None:
        if not expires_at:
            return
        try:
            rt_meta = self.storage.get_sync_setting(f"sync_runtime_meta:{connector_id}")
            merged = dict(rt_meta) if isinstance(rt_meta, dict) else {}
            merged["auth_expires_at"] = str(expires_at).strip()
            self.storage.set_sync_setting(f"sync_runtime_meta:{connector_id}", merged)
        except Exception:
            pass

    def _pause_meta_eligible_for_auth_recovery(
        self,
        spec: ConnectorSpec,
        src: dict[str, Any],
        pause_meta: dict[str, Any],
    ) -> bool:
        if "auth" not in spec.capabilities:
            return False
        if not src.get("enabled") or str(src.get("last_status") or "") != "paused":
            return False
        if spec.requires_consent_ack and not src.get("consent_acked"):
            return False
        kind = str(pause_meta.get("pause_kind") or "").strip().lower()
        if kind:
            return kind == "auth"
        # Legacy pre-upgrade DB without sync_pause_meta: only allow unambiguous auth messages.
        last_msg = str(src.get("last_message") or "")
        return bool(_AUTH_MSG_RE.search(last_msg) and not _RISK_MSG_RE.search(last_msg))

    def _read_shared_limits(self, rt_dir: Path | None) -> dict[str, dict[str, Any]]:
        if rt_dir is None:
            return {}
        path = rt_dir / "rate_limits.json"
        if path.is_symlink() or not path.is_file():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_shared_limits(self, rt_dir: Path | None, data: dict[str, dict[str, Any]]) -> None:
        if rt_dir is None:
            return
        rt_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = rt_dir / "rate_limits.json"
        if target.is_symlink():
            raise ConnectorSecurityError("Shared rate-limits file cannot be a symlink.")
        payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(prefix=".rl_", suffix=".tmp", dir=str(rt_dir))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            os.replace(tmp_path, target)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    @staticmethod
    def _merge_limit_buckets(buckets: list[dict[str, Any]], *, today: str, key_label: str) -> dict[str, Any]:
        daily_count = 0
        last_req = 0
        last_act = 0
        consec = 0
        paused_until = 0
        pause_reason = ""
        for b in buckets:
            if not isinstance(b, dict):
                continue
            if b.get("quota_date") == today:
                daily_count = max(daily_count, int(b.get("daily_count") or 0))
            last_req = max(last_req, int(b.get("last_request_ms") or 0))
            last_act = max(last_act, int(b.get("last_action_ms") or 0))
            consec = max(consec, int(b.get("consecutive_errors") or 0))
            p_until = int(b.get("paused_until_ms") or 0)
            if p_until >= paused_until:
                paused_until = p_until
                if b.get("pause_reason"):
                    pause_reason = str(b["pause_reason"])
        return {
            "connector_id": key_label,
            "quota_date": today,
            "daily_count": daily_count,
            "last_request_ms": last_req,
            "last_action_ms": last_act,
            "consecutive_errors": consec,
            "paused_until_ms": paused_until,
            "pause_reason": pause_reason,
        }

    def _limit_keys(self, spec: ConnectorSpec, owner_digest: str | None) -> list[str]:
        keys = [spec.id]
        if owner_digest:
            keys.append(f"{spec.id}:{owner_digest}")
        return keys

    def _get_effective_rate_limit(self, spec: ConnectorSpec, owner_digest: str | None, *, today: str) -> dict[str, Any]:
        rt_dir = self._runtime_dir(spec)
        db_rl = self.storage.get_sync_rate_limit(spec.id)
        shared = self._read_shared_limits(rt_dir)
        buckets = [db_rl]
        for key in self._limit_keys(spec, owner_digest):
            if key in shared:
                buckets.append(shared[key])
        return self._merge_limit_buckets(buckets, today=today, key_label=spec.id)

    def _persist_rate_limit_locked(
        self,
        rt_dir: Path | None,
        shared_map: dict[str, dict[str, Any]],
        spec: ConnectorSpec,
        owner_digest: str | None,
        merged: dict[str, Any],
    ) -> None:
        self.storage.save_sync_rate_limit(spec.id, merged)
        if rt_dir is not None:
            for key in self._limit_keys(spec, owner_digest):
                shared_map[key] = dict(merged, connector_id=key)
            self._write_shared_limits(rt_dir, shared_map)

    @contextmanager
    def _task_scope(self, connector_id: str) -> Iterator[threading.Event]:
        with self._state_lock:
            if self._stopped:
                raise SyncGuardError("CANCELLED", "同步引擎已停止，拒绝新任务。")
            self._task_seq += 1
            tid = self._task_seq
            ev = threading.Event()
            self._active_tasks[tid] = (connector_id, ev, threading.current_thread())
        try:
            yield ev
        finally:
            with self._state_lock:
                self._active_tasks.pop(tid, None)

    def _remember_detail_tokens(self, connector_id: str, owner_digest: str | None, tokens: dict[str, str]) -> None:
        """Cache ephemeral detail_tokens strictly in RAM keyed by (source, owner_digest, work_key)."""
        if not tokens:
            return
        owner_key = str(owner_digest or "")
        with self._state_lock:
            for wk, tok in tokens.items():
                clean_tok = str(tok or "").strip()
                if not wk or not clean_tok:
                    continue
                key = (connector_id, owner_key, str(wk))
                if key in self._ephemeral_detail_tokens:
                    del self._ephemeral_detail_tokens[key]
                self._ephemeral_detail_tokens[key] = clean_tok[:4096]
            while len(self._ephemeral_detail_tokens) > 1000:
                oldest = next(iter(self._ephemeral_detail_tokens))
                self._ephemeral_detail_tokens.pop(oldest, None)

    def _get_ephemeral_detail_token(self, connector_id: str, owner_digest: str | None, work_key: str) -> str:
        key = (connector_id, str(owner_digest or ""), str(work_key))
        with self._state_lock:
            return self._ephemeral_detail_tokens.get(key, "")

    def _forget_detail_token(self, connector_id: str, owner_digest: str | None, work_key: str) -> None:
        key = (connector_id, str(owner_digest or ""), str(work_key))
        with self._state_lock:
            self._ephemeral_detail_tokens.pop(key, None)

    def _invalidate_connector_previews(self, connector_id: str) -> None:
        with self._state_lock:
            for tok in [k for k, v in self._previews.items() if v.get("connector_id") == connector_id]:
                self._previews.pop(tok, None)
            for tok in [k for k, v in self._detail_previews.items() if v.get("connector_id") == connector_id]:
                self._detail_previews.pop(tok, None)
            for tkey in [k for k in self._ephemeral_detail_tokens if k[0] == connector_id]:
                self._ephemeral_detail_tokens.pop(tkey, None)

    def _cancel_connector_tasks(self, connector_id: str) -> None:
        with self._state_lock:
            for _, (cid, ev, _th) in self._active_tasks.items():
                if cid == connector_id:
                    ev.set()
        self._invalidate_connector_previews(connector_id)

    def _interruptible_sleep(self, seconds: float, cancel_event: threading.Event | None) -> None:
        if seconds <= 0:
            return
        if self._custom_sleep_fn is not None:
            if cancel_event is not None and cancel_event.is_set():
                raise SyncGuardError("CANCELLED", "同步任务已取消。")
            self._custom_sleep_fn(seconds)
            if self._stop_event.is_set() or (cancel_event is not None and cancel_event.is_set()):
                raise SyncGuardError("CANCELLED", "同步任务已取消。")
            return
        deadline = time.monotonic() + seconds
        while True:
            if self._stop_event.is_set() or (cancel_event is not None and cancel_event.is_set()):
                raise SyncGuardError("CANCELLED", "同步任务已取消。")
            remain = deadline - time.monotonic()
            if remain <= 0:
                return
            if cancel_event is not None:
                cancel_event.wait(min(0.1, remain))
            else:
                self._stop_event.wait(min(0.1, remain))

    def _check_not_cancelled(self, cancel_event: threading.Event | None, *, connector_id: str = "", expected_generation: int | None = None) -> None:
        if self._stopped or self._stop_event.is_set() or (cancel_event is not None and cancel_event.is_set()):
            raise SyncGuardError("CANCELLED", "同步任务已取消。")
        if connector_id and expected_generation is not None:
            if self.storage.get_binding_generation(connector_id) != expected_generation:
                raise SyncGuardError("ACCOUNT_CHANGED", "账号绑定已变更或解绑，当前任务已取消。")

    def get_sync_window(self) -> dict[str, Any]:
        stored = self.storage.get_sync_setting("sync_window")
        if isinstance(stored, dict):
            try:
                return validate_sync_window(stored)
            except ValueError:
                pass
        return {"enabled": False, "start_minute": 9 * 60, "end_minute": 22 * 60}

    def set_sync_window(self, raw: dict[str, Any]) -> dict[str, Any]:
        with self._task_scope("__admin__"):
            cfg = validate_sync_window(raw)
            self.storage.set_sync_setting("sync_window", cfg)
            return {
                "window": cfg,
                "in_window": in_sync_window(cfg, self._local_now_fn()),
            }

    def _ensure_source_row(self, spec: ConnectorSpec, *, default_enabled: bool = False) -> dict[str, Any]:
        row = self.storage.get_sync_source(spec.id)
        if row is not None:
            return row
        return self.storage.upsert_sync_source(
            spec.id,
            platform=spec.platform,
            enabled=default_enabled,
            automatic=False,
            consent_acked=False,
            settings={},
            poll_interval_sec=spec.rate_limit.default_poll_interval_sec,
            last_status="idle",
            last_message="",
        )

    def _effective_settings(self, spec: ConnectorSpec, source_row: dict[str, Any]) -> dict[str, Any]:
        try:
            return validate_settings_values(spec, source_row.get("settings") or {})
        except ValueError:
            return validate_settings_values(spec, {})

    def _set_progress(
        self,
        *,
        active: bool,
        connector_id: str = "",
        phase: str = "idle",
        message: str = "",
        added: int = 0,
        duplicates: int = 0,
        skipped: int = 0,
    ) -> None:
        with self._state_lock:
            self._progress = {
                "active": active,
                "connector_id": connector_id,
                "phase": phase,
                "message": redact_error(message),
                "added": int(added),
                "duplicates": int(duplicates),
                "skipped": int(skipped),
            }

    def get_status(self) -> dict[str, Any]:
        resolved_dir, by_id, errors = self._discover()
        window_cfg = self.get_sync_window()
        local_dt = self._local_now_fn()
        now_ms = _dt_to_ms(self._now_fn())
        today = local_dt.strftime("%Y-%m-%d")
        initial_used = self.storage.get_total_initial_added()
        connectors_out: list[dict[str, Any]] = []
        for cid in sorted(by_id):
            spec = by_id[cid]
            src = self.storage.get_sync_source(cid) or {
                "connector_id": cid,
                "platform": spec.platform,
                "enabled": False,
                "automatic": False,
                "consent_acked": False,
                "settings": {},
                "poll_interval_sec": spec.rate_limit.default_poll_interval_sec,
                "last_sync_at": "",
                "last_status": "idle",
                "last_message": "",
                "last_added": 0,
                "last_skipped": 0,
            }
            owner = self.storage.get_sync_owner(cid)
            owner_digest = str(owner["owner_digest"]) if owner and owner.get("owner_digest") else ""
            owner_bound = bool(owner_digest)
            binding_gen = int(owner["binding_generation"]) if owner else 1
            head = self.storage.get_sync_head(cid)
            rl = self._get_effective_rate_limit(spec, owner_digest or None, today=today)
            paused_until_ms = int(rl.get("paused_until_ms") or 0)
            circuit_open = paused_until_ms > now_ms
            pending_details = self.storage.count_pending_details(cid, owner_digest if owner_bound else None)
            rt_meta = self.storage.get_sync_setting(f"sync_runtime_meta:{cid}")
            if not isinstance(rt_meta, dict):
                rt_meta = {}
            pause_meta = self.storage.get_sync_setting(f"sync_pause_meta:{cid}")
            if not isinstance(pause_meta, dict):
                pause_meta = {}
            auth_expires_at = str(rt_meta.get("auth_expires_at") or "").strip()
            exp_dt = _parse_expires_at_dt(auth_expires_at)
            auth_expires_in_sec = int((exp_dt - self._now_fn().astimezone(timezone.utc)).total_seconds()) if exp_dt else None
            pause_kind = str(pause_meta.get("pause_kind") or "").strip() if str(src.get("last_status") or "") == "paused" else ""
            connectors_out.append(
                {
                    **spec.to_public_dict(),
                    "state": {
                        "enabled": bool(src.get("enabled")),
                        "automatic": bool(src.get("automatic")),
                        "consent_acked": bool(src.get("consent_acked")),
                        "settings": self._effective_settings(spec, src),
                        "poll_interval_sec": int(src.get("poll_interval_sec") or spec.rate_limit.default_poll_interval_sec),
                        "last_sync_at": str(src.get("last_sync_at") or ""),
                        "last_status": str(src.get("last_status") or "idle"),
                        "last_message": redact_error(src.get("last_message") or ""),
                        "last_added": int(src.get("last_added") or 0),
                        "last_skipped": int(src.get("last_skipped") or 0),
                        "effective_sync_mode": str(rt_meta.get("effective_sync_mode") or ""),
                        "partial_warning": redact_error(str(rt_meta.get("partial_warning") or "")),
                        "auth_expires_at": auth_expires_at,
                        "auth_expires_in_sec": auth_expires_in_sec,
                        "pause_kind": pause_kind,
                        "initialized": bool(head and head.get("initialized")),
                        "initial_added": int(head.get("initial_added") or 0) if head else 0,
                        "initial_remaining": max(0, INITIAL_TOTAL_CAP - (int(head.get("initial_added") or 0) if head else 0)),
                        "has_history_cursor": bool(head and head.get("history_cursor")),
                        "owner_bound": owner_bound,
                        "binding_generation": binding_gen,
                        "pending_details": pending_details,
                        "daily_count": int(rl.get("daily_count") or 0),
                        "daily_quota": spec.rate_limit.daily_quota,
                        "consecutive_errors": int(rl.get("consecutive_errors") or 0),
                        "circuit_open": circuit_open,
                        "paused_until_ms": paused_until_ms if circuit_open else 0,
                        "pause_reason": str(rl.get("pause_reason") or "") if circuit_open else "",
                    },
                }
            )
        with self._state_lock:
            progress = dict(self._progress)
        return {
            "connectors_dir": str(resolved_dir) if resolved_dir else "",
            "connectors_dir_exists": bool(resolved_dir and resolved_dir.exists()),
            "connectors": connectors_out,
            "discovery_errors": errors,
            "window": window_cfg,
            "window_configured": self.storage.get_sync_setting("sync_window") is not None,
            "in_window": in_sync_window(window_cfg, local_dt),
            "initial_policy": {
                "window_days": INITIAL_WINDOW_DAYS,
                "total_cap": INITIAL_TOTAL_CAP,
                "scope": "per_source",
                "used": initial_used,
                "remaining": max(0, INITIAL_TOTAL_CAP - initial_used),
            },
            "progress": progress,
        }

    def update_connector_config(self, connector_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        with self._task_scope("__admin__"):
            spec = self._get_spec(connector_id)
            allowed = {"enabled", "automatic", "consent_acked", "settings", "poll_interval_sec"}
            if not isinstance(updates, dict) or not updates or (set(updates) - allowed):
                raise ValueError("Invalid or unknown connector config fields")

            current = self._ensure_source_row(spec)
            fields: dict[str, Any] = {}

            if "consent_acked" in updates:
                if type(updates["consent_acked"]) is not bool:
                    raise ValueError("consent_acked must be a boolean")
                fields["consent_acked"] = updates["consent_acked"]
            if "enabled" in updates:
                if type(updates["enabled"]) is not bool:
                    raise ValueError("enabled must be a boolean")
                fields["enabled"] = updates["enabled"]
            if "automatic" in updates:
                if type(updates["automatic"]) is not bool:
                    raise ValueError("automatic must be a boolean")
                fields["automatic"] = updates["automatic"]
            if "settings" in updates:
                if not isinstance(updates["settings"], dict):
                    raise ValueError("settings must be an object")
                fields["settings"] = validate_settings_values(spec, updates["settings"])
            if "poll_interval_sec" in updates:
                pv = updates["poll_interval_sec"]
                if type(pv) is not int or pv < 60 or pv > 86400 * 7:
                    raise ValueError("poll_interval_sec must be an integer between 60 and 604800")
                fields["poll_interval_sec"] = pv

            # Explicit disable takes strict precedence; reject contradictory payloads outright.
            if updates.get("enabled") is False and updates.get("automatic") is True:
                raise ValueError("Cannot enable automatic sync while source is disabled")

            eff_consent = bool(fields.get("consent_acked", current.get("consent_acked")))
            eff_enabled = bool(fields.get("enabled", current.get("enabled")))
            eff_auto = bool(fields.get("automatic", current.get("automatic")))

            if updates.get("automatic") is True and not eff_enabled:
                raise ValueError("Enable the source before turning on automatic sync")
            if not eff_enabled:
                fields["automatic"] = False
                eff_auto = False

            if spec.requires_consent_ack and (eff_enabled or eff_auto) and not eff_consent:
                raise SyncGuardError(
                    "consent_required",
                    "请先勾选确认使用前提后再启用该来源。",
                    status_code=400,
                )

            self.storage.upsert_sync_source(connector_id, platform=spec.platform, **fields)
            if "automatic" in fields or fields.get("enabled") is False:
                self._clear_pause_meta(connector_id)
            if "settings" in fields:
                try:
                    self.storage.set_sync_setting(f"sync_runtime_meta:{connector_id}", {})
                except Exception:
                    pass
            if not eff_enabled:
                self._cancel_connector_tasks(connector_id)
            return self.get_status()

    def unbind_owner(self, connector_id: str) -> dict[str, Any]:
        with self._task_scope("__admin__"):
            self._get_spec(connector_id)
            self.storage.clear_sync_owner(connector_id)
            self._clear_pause_meta(connector_id)
            try:
                self.storage.set_sync_setting(f"sync_runtime_meta:{connector_id}", {})
            except Exception:
                pass
            self._cancel_connector_tasks(connector_id)
            return self.get_status()

    def _require_consent(self, spec: ConnectorSpec, source_row: dict[str, Any]) -> None:
        if spec.requires_consent_ack and not source_row.get("consent_acked"):
            raise SyncGuardError(
                "consent_required",
                "请先勾选确认使用前提（独立调研号及发稿避峰）后再执行操作。",
                status_code=400,
            )

    def _require_source_active(self, spec: ConnectorSpec, *, automatic: bool) -> dict[str, Any]:
        fresh = self.storage.get_sync_source(spec.id)
        if fresh is None:
            return self._ensure_source_row(spec)
        if not fresh.get("enabled"):
            raise SyncGuardError("source_disabled", f"来源 {spec.name} 已禁用，已取消操作。")
        if automatic and not fresh.get("automatic"):
            raise SyncGuardError("source_paused", f"来源 {spec.name} 已暂停后台自动同步。")
        if spec.requires_consent_ack and not fresh.get("consent_acked"):
            raise SyncGuardError("consent_required", "请先勾选确认使用前提后再执行操作。", status_code=400)
        return fresh

    def _require_window(self, *, automatic: bool) -> None:
        window_cfg = self.get_sync_window()
        local_dt = self._local_now_fn()
        if automatic:
            if not window_cfg.get("enabled"):
                raise SyncGuardError("sync_window_disabled", "尚未开启每日同步时段，已跳过自动同步。")
            if not in_sync_window(window_cfg, local_dt):
                raise SyncGuardError("outside_sync_window", "当前处于避峰/非同步时段，自动同步已等待。")
            return
        if window_cfg.get("enabled") and not window_cfg.get("automatic_only") and not in_sync_window(window_cfg, local_dt):
            raise SyncGuardError("outside_sync_window", "当前处于避峰时段，已阻止外部读取；进入允许时段后再试。")

    def _remaining_daily_quota(self, spec: ConnectorSpec, owner_digest: str | None) -> int:
        today = self._local_now_fn().strftime("%Y-%m-%d")
        rl = self._get_effective_rate_limit(spec, owner_digest, today=today)
        return max(0, spec.rate_limit.daily_quota - int(rl.get("daily_count") or 0))

    def _invoke_with_guard(
        self,
        spec: ConnectorSpec,
        source_row: dict[str, Any],
        action: str,
        params: dict[str, Any] | None = None,
        *,
        is_data_action: bool,
        enforce_window: bool = False,
        automatic: bool = False,
        owner_digest: str | None = None,
        expected_generation: int | None = None,
        cancel_event: threading.Event | None = None,
        require_enabled: bool = False,
    ) -> dict[str, Any]:
        """Run one connector action with cross-process lock, post-sleep recheck, and atomic quota reserve."""
        rl_spec = spec.rate_limit
        rt_dir = self._runtime_dir(spec)
        rl_lock_path = (rt_dir / "rl.lock") if rt_dir is not None else None
        net_tag = re.sub(r"[^a-zA-Z0-9_-]+", "_", spec.id)
        if owner_digest:
            net_tag = f"{net_tag}-{owner_digest[:12]}"
        net_lock_path = (rt_dir / f"net-{net_tag}.lock") if rt_dir is not None else None

        def _reserve_slot() -> tuple[int, dict[str, Any]]:
            self._check_not_cancelled(cancel_event, connector_id=spec.id, expected_generation=expected_generation)
            fresh_row = self._require_source_active(spec, automatic=automatic) if require_enabled else source_row
            if enforce_window:
                self._require_window(automatic=automatic)

            now_dt = self._now_fn()
            local_dt = self._local_now_fn()
            now_ms = _dt_to_ms(now_dt)
            today = local_dt.strftime("%Y-%m-%d")

            shared_map = self._read_shared_limits(rt_dir)
            db_rl = self.storage.get_sync_rate_limit(spec.id)
            buckets = [db_rl]
            for key in self._limit_keys(spec, owner_digest):
                if key in shared_map:
                    buckets.append(shared_map[key])
            rl = self._merge_limit_buckets(buckets, today=today, key_label=spec.id)

            paused_until = int(rl.get("paused_until_ms") or 0)
            if paused_until > now_ms:
                remain_min = max(1, (paused_until - now_ms + 59_999) // 60_000)
                raise SyncGuardError(
                    "circuit_open",
                    f"来源 {spec.name} 连续异常已触发熔断，暂停中（约剩余 {remain_min} 分钟）。",
                )

            if is_data_action and int(rl.get("daily_count") or 0) >= rl_spec.daily_quota:
                raise SyncGuardError(
                    "daily_quota_exceeded",
                    f"来源 {spec.name} 今日读取已达上限（{rl_spec.daily_quota} 次），明日自动恢复。",
                )

            gap_sec = self._jitter_fn(rl_spec.min_interval_sec, rl_spec.max_interval_sec)
            wait_ms = 0
            last_req = int(rl.get("last_request_ms") or 0)
            if last_req > 0 and gap_sec > 0:
                wait_ms = max(wait_ms, (last_req + int(gap_sec * 1000)) - now_ms)
            if is_data_action and rl_spec.action_cooldown_sec > 0:
                last_act = int(rl.get("last_action_ms") or 0)
                if last_act > 0:
                    wait_ms = max(wait_ms, (last_act + int(rl_spec.action_cooldown_sec * 1000)) - now_ms)

            if wait_ms > 0:
                return wait_ms, fresh_row

            # Atomic reservation at the ACTUAL request instant (post-sleep local date!).
            rl["quota_date"] = today
            rl["last_request_ms"] = now_ms
            if is_data_action:
                rl["last_action_ms"] = now_ms
                rl["daily_count"] = int(rl.get("daily_count") or 0) + 1
            self._persist_rate_limit_locked(rt_dir, shared_map, spec, owner_digest, rl)
            return 0, fresh_row

        # Acquire per-source/account network lock across processes (never holds SQLite write lock).
        if net_lock_path is not None:
            net_cm = _cross_process_lock(net_lock_path)
        else:
            net_cm = _cross_process_lock(Path(tempfile.gettempdir()) / f"iclip-net-{net_tag}.lock")

        with net_cm:
            while True:
                if rl_lock_path is not None:
                    with _cross_process_lock(rl_lock_path):
                        wait_ms, fresh_row = _reserve_slot()
                else:
                    wait_ms, fresh_row = _reserve_slot()
                if wait_ms <= 0:
                    break
                # Release rl.lock BEFORE sleeping so waiters/other connectors are never stalled.
                self._interruptible_sleep(wait_ms / 1000.0, cancel_event)

            settings = self._effective_settings(spec, fresh_row)
            self._check_not_cancelled(cancel_event, connector_id=spec.id, expected_generation=expected_generation)
            if require_enabled:
                self._require_source_active(spec, automatic=automatic)

            try:
                action_timeout = DATA_ACTION_TIMEOUT_SEC if is_data_action else DEFAULT_TIMEOUT_SEC
                try:
                    data = self._runner_fn(
                        spec,
                        action,
                        params or {},
                        settings,
                        timeout=action_timeout,
                        cancel_event=cancel_event,
                    )
                except TypeError:
                    # Backwards compatibility for injected fake runners without timeout/cancel_event kwargs.
                    try:
                        data = self._runner_fn(spec, action, params or {}, settings, cancel_event=cancel_event)
                    except TypeError:
                        data = self._runner_fn(spec, action, params or {}, settings)
            except ConnectorExecutionError as exc:
                self._check_not_cancelled(cancel_event, connector_id=spec.id, expected_generation=expected_generation)
                code_up = str(exc.code or "").upper()
                if code_up == "CANCELLED":
                    raise SyncGuardError("CANCELLED", exc.message) from exc
                if code_up in ("OWN_VIDEO_ONLY", "DETAIL_UNSUPPORTED", "UNSUPPORTED_DETAIL", "NO_DETAIL_AVAILABLE", "DETAIL_EMPTY"):
                    self._record_outcome(spec, owner_digest, ok=True)
                    raise
                if code_up == "ACCOUNT_CHANGED":
                    self._invalidate_connector_previews(spec.id)
                    if not self._stopped and not self._stop_event.is_set() and (cancel_event is None or not cancel_event.is_set()):
                        self.storage.invalidate_sync_owner_generation(
                            spec.id,
                            platform=spec.platform,
                            status="account_changed",
                            message=exc.message,
                        )
                    raise SyncGuardError("account_changed", exc.message, status_code=409) from exc
                if code_up == "ACCOUNT_UNVERIFIED":
                    if not self._stopped and not self._stop_event.is_set() and (cancel_event is None or not cancel_event.is_set()):
                        self.storage.upsert_sync_source(
                            spec.id,
                            platform=spec.platform,
                            automatic=False,
                            last_status="account_unverified",
                            last_message=exc.message,
                        )
                    raise SyncGuardError("account_unverified", exc.message, status_code=409) from exc
                self._record_outcome(spec, owner_digest, ok=False, error_code=code_up, error_message=exc.message)
                if code_up in _RISK_STOP_CODES or code_up in _AUTH_STOP_CODES:
                    self._record_auth_or_risk_pause(spec, code_up, exc.message)
                raise
            else:
                self._check_not_cancelled(cancel_event, connector_id=spec.id, expected_generation=expected_generation)
                self._record_outcome(spec, owner_digest, ok=True)
                return data

    def _record_outcome(
        self,
        spec: ConnectorSpec,
        owner_digest: str | None,
        *,
        ok: bool,
        error_code: str = "",
        error_message: str = "",
    ) -> None:
        if self._stopped or self._stop_event.is_set():
            return
        rt_dir = self._runtime_dir(spec)
        rl_lock_path = (rt_dir / "rl.lock") if rt_dir is not None else None

        def _update() -> None:
            if self._stopped or self._stop_event.is_set():
                return
            now_ms = _dt_to_ms(self._now_fn())
            today = self._local_now_fn().strftime("%Y-%m-%d")
            shared_map = self._read_shared_limits(rt_dir)
            db_rl = self.storage.get_sync_rate_limit(spec.id)
            buckets = [db_rl]
            for key in self._limit_keys(spec, owner_digest):
                if key in shared_map:
                    buckets.append(shared_map[key])
            rl = self._merge_limit_buckets(buckets, today=today, key_label=spec.id)
            if ok:
                rl["consecutive_errors"] = 0
                if int(rl.get("paused_until_ms") or 0) <= now_ms:
                    rl["paused_until_ms"] = 0
                    rl["pause_reason"] = ""
            else:
                errors = int(rl.get("consecutive_errors") or 0) + 1
                if errors >= spec.rate_limit.max_consecutive_errors:
                    rl["consecutive_errors"] = 0
                    rl["paused_until_ms"] = now_ms + spec.rate_limit.pause_minutes * 60_000
                    rl["pause_reason"] = redact_error(error_message or error_code or "consecutive_errors")
                else:
                    rl["consecutive_errors"] = errors
            self._persist_rate_limit_locked(rt_dir, shared_map, spec, owner_digest, rl)

        if rl_lock_path is not None:
            with _cross_process_lock(rl_lock_path):
                _update()
        else:
            _update()

    def _verify_owner_identity(
        self,
        spec: ConnectorSpec,
        raw_account_id: Any,
        *,
        expected_digest: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> str | None:
        """Require explicit non-empty string account_id on auth sources; reject invalid types and switches."""
        existing = self.storage.get_sync_owner(spec.id)
        bound_digest = str(existing["owner_digest"]) if existing and existing.get("owner_digest") else ""
        must_have_id = requires_owner_identity(spec) or bool(bound_digest) or bool(expected_digest)

        def _pause_account_source(msg: str, *, status: str = "account_changed", invalidate_generation: bool = False) -> None:
            if invalidate_generation:
                self._invalidate_connector_previews(spec.id)
            if self._stopped or self._stop_event.is_set() or (cancel_event is not None and cancel_event.is_set()):
                return
            if invalidate_generation:
                self.storage.invalidate_sync_owner_generation(
                    spec.id,
                    platform=spec.platform,
                    status=status,
                    message=msg,
                )
            else:
                self.storage.upsert_sync_source(
                    spec.id,
                    platform=spec.platform,
                    automatic=False,
                    last_status=status,
                    last_message=msg,
                )

        if raw_account_id is not None and not isinstance(raw_account_id, str):
            msg = "账号身份字段类型无效（必须为非空字符串），已拒绝写入以防混号。"
            _pause_account_source(msg, status="account_unverified")
            raise SyncGuardError("account_unverified", msg)

        clean = raw_account_id.strip() if isinstance(raw_account_id, str) else ""
        if clean and (len(clean) > 256 or any(ord(ch) < 32 or ord(ch) == 127 for ch in clean)):
            msg = "账号身份字段格式无效，已拒绝写入以防混号。"
            _pause_account_source(msg, status="account_unverified")
            raise SyncGuardError("account_unverified", msg)

        if not clean:
            if must_have_id:
                msg = "未能核对当前登录账号身份（缺少本人账号标识），已拒绝写入以防混号。"
                _pause_account_source(msg, status="account_unverified")
                raise SyncGuardError("account_unverified", msg)
            return None

        digest = hash_owner(spec.id, clean)
        if bound_digest and bound_digest != digest:
            msg = "检测到登录账号已变更，已立即暂停同步写入。请确认后解绑旧账号或切回原账号。"
            _pause_account_source(msg, invalidate_generation=True)
            raise SyncGuardError("account_changed", msg)
        if expected_digest and expected_digest != digest:
            msg = "分页或详情期间检测到账号变化，已暂停写入以防混号。"
            _pause_account_source(msg, invalidate_generation=True)
            raise SyncGuardError("account_changed", msg)
        return digest

    def try_recover_paused_auth(
        self,
        connector_id: str,
        *,
        force_probe: bool = False,
        preloaded_health: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Safely unfreeze an auth-paused connector once read-only health reports valid login & matching owner_digest."""
        spec = self._get_spec(connector_id)
        src = self.storage.get_sync_source(spec.id)
        if src is None:
            return {"connector_id": spec.id, "recovered": False, "reason": "missing_source"}
        pause_raw = self.storage.get_sync_setting(f"sync_pause_meta:{spec.id}")
        pause_meta = dict(pause_raw) if isinstance(pause_raw, dict) else {}
        if not self._pause_meta_eligible_for_auth_recovery(spec, src, pause_meta):
            return {"connector_id": spec.id, "recovered": False, "reason": "not_eligible"}

        now_dt = self._now_fn()
        now_ms = _dt_to_ms(now_dt)
        owner = self.storage.get_sync_owner(spec.id)
        bound_digest = str(owner["owner_digest"]) if owner and owner.get("owner_digest") else ""
        today = self._local_now_fn().strftime("%Y-%m-%d")
        rl = self._get_effective_rate_limit(spec, bound_digest or None, today=today)
        if int(rl.get("paused_until_ms") or 0) > now_ms:
            return {"connector_id": spec.id, "recovered": False, "reason": "circuit_open"}

        if preloaded_health is None and not force_probe:
            last_probe = _parse_expires_at_dt(str(pause_meta.get("last_probe_at") or ""))
            if last_probe is not None and (now_dt.astimezone(timezone.utc) - last_probe).total_seconds() < AUTH_RECOVERY_PROBE_INTERVAL_SEC:
                return {"connector_id": spec.id, "recovered": False, "reason": "probe_cooldown"}

        if preloaded_health is not None:
            data = preloaded_health
        else:
            try:
                with self._task_scope(spec.id) as cancel_ev:
                    data = self._invoke_with_guard(
                        spec,
                        src,
                        "health",
                        {"probe_session": True},
                        is_data_action=False,
                        enforce_window=False,
                        cancel_event=cancel_ev,
                    )
            except (SyncGuardError, ConnectorExecutionError, OSError, ValueError) as exc:
                pause_meta["last_probe_at"] = _us_to_iso(_dt_to_us(now_dt))
                self.storage.set_sync_setting(f"sync_pause_meta:{spec.id}", pause_meta)
                return {"connector_id": spec.id, "recovered": False, "reason": redact_error(exc)[:120]}

        expires_at = str(data.get("expires_at") or "").strip()
        if expires_at:
            self._update_auth_expiry_meta(spec.id, expires_at)
        now_iso = _us_to_iso(_dt_to_us(now_dt))
        exp_suffix = _format_expiry_suffix(expires_at, now_dt)

        if not bool(data.get("logged_in")):
            pause_meta["last_probe_at"] = now_iso
            pause_meta.setdefault("pause_kind", "auth")
            self.storage.set_sync_setting(f"sync_pause_meta:{spec.id}", pause_meta)
            base_msg = redact_error(str(data.get("message") or "尚未登录或授权已失效，请本人扫码。"))
            full_msg = f"{base_msg} {exp_suffix}".strip() if exp_suffix and exp_suffix not in base_msg else base_msg
            self.storage.upsert_sync_source(
                spec.id,
                platform=spec.platform,
                automatic=False,
                last_status="paused",
                last_message=full_msg,
            )
            return {"connector_id": spec.id, "recovered": False, "reason": "not_logged_in", "expires_at": expires_at}

        # Strict owner identity verification before unfreezing a bound connector!
        raw_acct = data.get("account_id")
        clean_acct = raw_acct.strip() if isinstance(raw_acct, str) else ""
        if bound_digest:
            if not clean_acct:
                pause_meta["last_probe_at"] = now_iso
                self.storage.set_sync_setting(f"sync_pause_meta:{spec.id}", pause_meta)
                return {"connector_id": spec.id, "recovered": False, "reason": "account_unverified", "expires_at": expires_at}
            probe_digest = hash_owner(spec.id, clean_acct)
            if probe_digest != bound_digest:
                self._invalidate_connector_previews(spec.id)
                self._clear_pause_meta(spec.id)
                self.storage.invalidate_sync_owner_generation(
                    spec.id,
                    platform=spec.platform,
                    status="account_changed",
                    message="检测到授权恢复后的登录账号与原绑定账号不一致，已拒绝解冻。请切回原账号或解绑后重试。",
                )
                return {"connector_id": spec.id, "recovered": False, "reason": "account_changed", "expires_at": expires_at}

        restore_auto = bool(pause_meta["restore_automatic"]) if "restore_automatic" in pause_meta else bool(src.get("automatic"))
        msg = "检测到授权已恢复有效，已自动解冻同步。"
        if exp_suffix:
            msg = f"{msg} {exp_suffix}"
        self.storage.upsert_sync_source(
            spec.id,
            platform=spec.platform,
            automatic=restore_auto,
            last_status="idle",
            last_message=msg,
        )
        self._clear_pause_meta(spec.id)
        try:
            with self.storage.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO sync_runs (source, status, added_count, updated_count, error_message, started_at, finished_at)
                    VALUES (?, 'recovered', 0, 0, ?, ?, ?)
                    """,
                    (f"connector:{spec.id}", msg, now_iso, now_iso),
                )
        except Exception:
            pass
        try:
            import sys as _sys

            _sys.stderr.write(f"[clipbrain] Auto-recovered paused auth connector: {spec.id} (automatic={restore_auto})\n")
        except Exception:
            pass
        return {
            "connector_id": spec.id,
            "recovered": True,
            "automatic_restored": restore_auto,
            "expires_at": expires_at,
            "message": msg,
        }

    def recover_paused_auth_sources(self, *, force_probe: bool = False) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        _, by_id, _ = self._discover()
        for cid, spec in sorted(by_id.items()):
            if "auth" not in spec.capabilities:
                continue
            src = self.storage.get_sync_source(cid)
            if not src or not src.get("enabled") or str(src.get("last_status") or "") != "paused":
                continue
            try:
                results.append(self.try_recover_paused_auth(cid, force_probe=force_probe))
            except Exception:
                continue
        return results

    def check_health(self, connector_id: str) -> dict[str, Any]:
        spec = self._get_spec(connector_id)
        with self._task_scope(spec.id) as cancel_ev:
            source_row = self._ensure_source_row(spec)
            # Never probe login sessions before explicit user consent ack!
            probe_session = bool(not spec.requires_consent_ack or source_row.get("consent_acked"))
            data = self._invoke_with_guard(
                spec,
                source_row,
                "health",
                {"probe_session": probe_session},
                is_data_action=False,
                enforce_window=False,
                cancel_event=cancel_ev,
            )
        expires_at = str(data.get("expires_at") or "").strip()
        exp_dt = _parse_expires_at_dt(expires_at)
        expires_in_sec = int((exp_dt - self._now_fn().astimezone(timezone.utc)).total_seconds()) if exp_dt else None
        if expires_at:
            self._update_auth_expiry_meta(spec.id, expires_at)
        auto_recovered = False
        if probe_session and str(source_row.get("last_status") or "") == "paused":
            try:
                rec = self.try_recover_paused_auth(spec.id, preloaded_health=data)
                auto_recovered = bool(rec.get("recovered"))
            except Exception:
                auto_recovered = False
        msg = redact_error(data.get("message") or ("可用" if data.get("available", True) else "不可用"))
        return {
            "connector_id": spec.id,
            "available": bool(data.get("available", True)),
            "logged_in": data.get("logged_in") if probe_session else None,
            "session_probed": probe_session,
            "version": str(data.get("version") or spec.version)[:40],
            "message": msg,
            "auto_recovered": auto_recovered,
            "expires_at": expires_at,
            "expires_in_sec": expires_in_sec,
        }

    def auth_start(self, connector_id: str) -> dict[str, Any]:
        spec = self._get_spec(connector_id)
        if "auth" not in spec.capabilities:
            raise SyncGuardError("auth_not_supported", "该来源无需登录授权。", status_code=400)
        with self._task_scope(spec.id) as cancel_ev:
            source_row = self._ensure_source_row(spec)
            self._require_consent(spec, source_row)
            data = self._invoke_with_guard(
                spec,
                source_row,
                "auth_start",
                {},
                is_data_action=False,
                enforce_window=False,
                cancel_event=cancel_ev,
            )
        return self._sanitize_auth_reply(spec, data)

    def auth_poll(self, connector_id: str) -> dict[str, Any]:
        spec = self._get_spec(connector_id)
        if "auth" not in spec.capabilities:
            raise SyncGuardError("auth_not_supported", "该来源无需登录授权。", status_code=400)
        with self._task_scope(spec.id) as cancel_ev:
            source_row = self._ensure_source_row(spec)
            self._require_consent(spec, source_row)
            expected_gen = self.storage.get_binding_generation(spec.id)
            data = self._invoke_with_guard(
                spec,
                source_row,
                "auth_poll",
                {},
                is_data_action=False,
                enforce_window=False,
                expected_generation=expected_gen,
                cancel_event=cancel_ev,
            )
            self._check_not_cancelled(cancel_ev, connector_id=spec.id, expected_generation=expected_gen)
            reply = self._sanitize_auth_reply(spec, data)
            if reply["ready"]:
                digest = self._verify_owner_identity(spec, data.get("account_id"), cancel_event=cancel_ev)
                if digest:
                    try:
                        self.storage.bind_sync_owner(
                            spec.id,
                            digest,
                            expected_generation=expected_gen,
                            check_cancelled=lambda: self._check_not_cancelled(
                                cancel_ev, connector_id=spec.id, expected_generation=expected_gen
                            ),
                        )
                    except SyncGuardError:
                        raise
                    except RuntimeError as exc:
                        raise SyncGuardError(str(exc), "绑定期间账号已变化或解绑，请重新授权。") from exc
                    reply["owner_bound"] = True
                if str(source_row.get("last_status") or "") == "paused":
                    pause_raw = self.storage.get_sync_setting(f"sync_pause_meta:{spec.id}")
                    pause_meta = dict(pause_raw) if isinstance(pause_raw, dict) else {}
                    if self._pause_meta_eligible_for_auth_recovery(spec, source_row, pause_meta):
                        restore_auto = bool(pause_meta["restore_automatic"]) if "restore_automatic" in pause_meta else bool(source_row.get("automatic"))
                        self.storage.upsert_sync_source(
                            spec.id,
                            platform=spec.platform,
                            automatic=restore_auto,
                            last_status="idle",
                            last_message="重新授权成功，已自动解冻同步。",
                        )
                        self._clear_pause_meta(spec.id)
                if data.get("expires_at"):
                    self._update_auth_expiry_meta(spec.id, str(data["expires_at"]))
            return reply

    def _sanitize_auth_reply(self, spec: ConnectorSpec, data: dict[str, Any]) -> dict[str, Any]:
        owner = self.storage.get_sync_owner(spec.id)
        out: dict[str, Any] = {
            "connector_id": spec.id,
            "ready": bool(data.get("ready") or data.get("logged_in")),
            "pending": bool(data.get("pending", False)),
            "message": redact_error(data.get("message") or ""),
            "owner_bound": bool(owner and owner.get("owner_digest")),
        }
        if data.get("qr_data_url"):
            out["qr_data_url"] = data["qr_data_url"]
        return out

    def _enrich_items_phase(
        self,
        spec: ConnectorSpec,
        source_row: dict[str, Any],
        ephemeral_items: list[tuple[int, dict[str, Any], str]],
        *,
        owner_digest: str | None,
        expected_generation: int,
        automatic: bool,
        cancel_event: threading.Event,
        fresh_tokens: dict[str, str] | None = None,
        committed_added: int = 0,
    ) -> tuple[int, int, bool]:
        """Serially enrich newly committed/pending items within remaining daily quota without failing Phase 1."""
        if "fetch_detail" not in spec.capabilities:
            return 0, 0, False

        self.storage.purge_stale_pending_details(spec.id)
        enriched = 0
        empty_streak = 0
        quota_hit = False
        seen_ids: set[int] = set()
        queue: list[tuple[int, str, str, str]] = []
        for item_id, rec, token in ephemeral_items:
            if item_id in seen_ids:
                continue
            seen_ids.add(item_id)
            wk = str(rec["work_key"])
            eff_tok = token or (fresh_tokens or {}).get(wk) or self._get_ephemeral_detail_token(spec.id, owner_digest, wk)
            queue.append((item_id, wk, rec["url"], eff_tok))

        if len(queue) < MAX_DETAIL_FETCHES_PER_PASS:
            for row in self.storage.list_pending_details(
                spec.id,
                owner_digest or "",
                limit=100,
            ):
                if len(queue) >= MAX_DETAIL_FETCHES_PER_PASS:
                    break
                pid = int(row["item_id"])
                if pid in seen_ids:
                    continue
                wk = str(row["work_key"])
                eff_tok = (fresh_tokens or {}).get(wk) or self._get_ephemeral_detail_token(spec.id, owner_digest, wk)
                # Avoid wasting daily quota on doomed empty-token requests when a connector requires detail_token.
                if bool(row.get("requires_token")) and not eff_tok:
                    continue
                seen_ids.add(pid)
                queue.append((pid, wk, str(row["url"]), eff_tok))

        for item_id, work_key, url, token in queue[:MAX_DETAIL_FETCHES_PER_PASS]:
            self._check_not_cancelled(cancel_event, connector_id=spec.id, expected_generation=expected_generation)
            if self._remaining_daily_quota(spec, owner_digest) <= 0:
                quota_hit = True
                break
            self._set_progress(
                active=True,
                connector_id=spec.id,
                phase="enriching",
                message=(
                    f"已入库 {committed_added} 条，正在补充详情（{enriched + 1}/{min(len(queue), MAX_DETAIL_FETCHES_PER_PASS)}）…"
                    if committed_added > 0
                    else f"正在补充详情（{enriched + 1}/{min(len(queue), MAX_DETAIL_FETCHES_PER_PASS)}）…"
                ),
                added=committed_added if committed_added > 0 else enriched,
            )
            detail_params: dict[str, Any] = {"work_key": work_key, "url": url}
            if token:
                detail_params["detail_token"] = token
            try:
                detail_data = self._invoke_with_guard(
                    spec,
                    source_row,
                    "fetch_detail",
                    detail_params,
                    is_data_action=True,
                    enforce_window=True,
                    automatic=automatic,
                    owner_digest=owner_digest,
                    expected_generation=expected_generation,
                    cancel_event=cancel_event,
                    require_enabled=True,
                )
            except SyncGuardError as exc:
                if exc.code == "daily_quota_exceeded":
                    quota_hit = True
                    break
                raise
            except ConnectorExecutionError as exc:
                code_up = str(exc.code or "").upper()
                if code_up in ("OWN_VIDEO_ONLY", "DETAIL_UNSUPPORTED", "UNSUPPORTED_DETAIL", "NO_DETAIL_AVAILABLE", "DETAIL_EMPTY"):
                    if not self._stopped and not self._stop_event.is_set() and not cancel_event.is_set():
                        self.storage.mark_pending_detail_done(item_id)
                        self._forget_detail_token(spec.id, owner_digest, work_key)
                        if code_up in ("OWN_VIDEO_ONLY", "DETAIL_UNSUPPORTED", "UNSUPPORTED_DETAIL"):
                            self.storage.clear_pending_details_for_connector(spec.id, owner_digest)
                            break
                        if code_up == "DETAIL_EMPTY":
                            empty_streak += 1
                            if empty_streak >= 3:
                                self.storage.clear_pending_details_for_connector(spec.id, owner_digest)
                                break
                    continue
                if not self._stopped and not self._stop_event.is_set() and not cancel_event.is_set():
                    self.storage.record_pending_detail_error(
                        item_id,
                        exc.message,
                        mark_requires_token=(code_up == "MISSING_DETAIL_TOKEN"),
                    )
                if code_up in _RISK_STOP_CODES or code_up in _AUTH_STOP_CODES:
                    raise
                continue

            empty_streak = 0

            if detail_data.get("unsupported_detail") is True:
                if not self._stopped and not self._stop_event.is_set() and not cancel_event.is_set():
                    self.storage.mark_pending_detail_done(item_id)
                    self.storage.clear_pending_details_for_connector(spec.id, owner_digest)
                self._forget_detail_token(spec.id, owner_digest, work_key)
                break

            if requires_owner_identity(spec) or detail_data.get("account_id") is not None:
                self._verify_owner_identity(
                    spec,
                    detail_data.get("account_id"),
                    expected_digest=owner_digest,
                    cancel_event=cancel_event,
                )

            if spec.platform == "x":
                raw_txt = str(detail_data.get("raw_text") or "")
                has_links = bool(detail_data.get("external_links"))
                has_expanded = "[内嵌外链展开]" in raw_txt
                if (has_links and not has_expanded) or not raw_txt.strip():
                    try:
                        from favbrain.x_extractor import enrich_x_payload

                        saved_acct = detail_data.get("account_id")
                        enriched_x = enrich_x_payload(
                            {**detail_data, "url": str(detail_data.get("url") or url)},
                            fetch_network=not raw_txt.strip(),
                            expand_links=has_links and not has_expanded,
                        )
                        if saved_acct is not None:
                            enriched_x["account_id"] = saved_acct
                        detail_data = enriched_x
                    except Exception:
                        pass
                dm = dict(detail_data.get("raw_metadata")) if isinstance(detail_data.get("raw_metadata"), dict) else {}
                if detail_data.get("has_video") and not dm.get("has_video"):
                    dm["has_video"] = True
                if isinstance(detail_data.get("external_links"), list) and detail_data["external_links"] and not dm.get("external_links"):
                    dm["external_links"] = detail_data["external_links"]
                x_ctype, x_types = classify_x_content_types(dm)
                dm["x_content_type"] = x_ctype
                dm["x_types"] = x_types
                detail_data["raw_metadata"] = dm

            try:
                updated_any = self.storage.enrich_synced_item_empty_fields(
                    item_id,
                    detail_data,
                    connector_id=spec.id,
                    owner_digest=owner_digest,
                    expected_generation=expected_generation,
                    require_owner=requires_owner_identity(spec),
                    require_consent=spec.requires_consent_ack,
                    check_source_enabled=True,
                    automatic=automatic,
                    check_cancelled=lambda: self._check_not_cancelled(
                        cancel_event, connector_id=spec.id, expected_generation=expected_generation
                    ),
                )
            except RuntimeError as exc:
                code = str(exc)
                if code in (
                    "source_disabled",
                    "source_paused",
                    "consent_required",
                    "binding_generation_changed",
                    "account_changed",
                    "account_unverified",
                ):
                    raise SyncGuardError(code, f"详情写回被阻止（{code}）。") from exc
                raise
            self._forget_detail_token(spec.id, owner_digest, work_key)
            if updated_any:
                enriched += 1

        pending_left = self.storage.count_pending_details(spec.id, owner_digest or "")
        return enriched, pending_left, quota_hit

    def _library_lock_tag(self) -> str:
        resolved = os.path.realpath(os.fspath(self.storage.config.data_dir.expanduser()))
        return hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:12]

    def sync_connector(self, connector_id: str, *, automatic: bool = False) -> dict[str, Any]:
        spec = self._get_spec(connector_id)
        if "list_favorites" not in spec.capabilities:
            raise SyncGuardError("list_not_supported", "该来源仅支持单条公开详情，不支持收藏列表同步。", status_code=400)

        rt_dir = self._runtime_dir(spec) or self._scheduler_runtime_dir()
        cid_tag = re.sub(r"[^a-zA-Z0-9_-]+", "_", spec.id)
        lib_tag = self._library_lock_tag()
        sync_lock_path = rt_dir / f"sync-{cid_tag}-{lib_tag}.lock"

        with _try_cross_process_lock(sync_lock_path) as got_sync_lock:
            if not got_sync_lock:
                raise SyncGuardError(
                    "sync_in_progress",
                    f"来源 {spec.name} 正在另一进程中同步，已跳过重复执行。",
                    status_code=409,
                )
            return self._sync_connector_locked(spec, automatic=automatic)

    def _sync_connector_locked(self, spec: ConnectorSpec, *, automatic: bool = False) -> dict[str, Any]:
        with self._task_scope(spec.id) as cancel_ev:
            existing_src = self.storage.get_sync_source(spec.id)
            if existing_src is None:
                if automatic:
                    raise SyncGuardError("source_paused", "来源尚未启用后台自动同步。")
                source_row = self._ensure_source_row(spec, default_enabled=not spec.requires_consent_ack)
            else:
                if (
                    not automatic
                    and existing_src.get("enabled")
                    and str(existing_src.get("last_status") or "") == "paused"
                    and "auth" in spec.capabilities
                ):
                    try:
                        rec = self.try_recover_paused_auth(spec.id, force_probe=True)
                        if rec.get("recovered"):
                            existing_src = self.storage.get_sync_source(spec.id) or existing_src
                    except Exception:
                        pass
                source_row = existing_src
                if not source_row.get("enabled"):
                    raise SyncGuardError("source_disabled", f"来源 {spec.name} 已禁用，请先在同步面板重新启用。")
                if automatic and not source_row.get("automatic"):
                    raise SyncGuardError("source_paused", f"来源 {spec.name} 已暂停后台自动同步。")

            self._require_consent(spec, source_row)
            self._require_window(automatic=automatic)

            owner_row = self.storage.get_sync_owner(spec.id)
            expected_gen = int(owner_row["binding_generation"]) if owner_row else 1
            task_owner_digest: str | None = (
                str(owner_row["owner_digest"]) if owner_row and owner_row.get("owner_digest") else None
            )

            # Look up per-account head strictly for the active bound owner (or "" for auth-free sources).
            acct_head = (
                self.storage.get_sync_account_head(spec.id, task_owner_digest)
                if task_owner_digest is not None
                else (None if requires_owner_identity(spec) else self.storage.get_sync_account_head(spec.id, ""))
            )
            is_initial = not bool(acct_head and acct_head.get("initialized"))
            now_dt = self._now_fn()
            now_us = _dt_to_us(now_dt)
            cutoff_us = now_us - INITIAL_WINDOW_DAYS * _DAY_US
            connector_initial_used = self.storage.get_connector_initial_added(spec.id)
            # Incremental runs are bounded only by the page ceiling (never truncate mid-list: dropping the tail
            # beyond a 100-item cap while advancing the head silently lost the oldest new favorites).
            remaining_cap = (
                max(0, INITIAL_TOTAL_CAP - connector_initial_used)
                if is_initial
                else max(INITIAL_TOTAL_CAP, PAGE_CEILING * SYNC_PAGE_LIMIT)
            )
            anchor_key = str(acct_head.get("newest_key") or "") if (acct_head and not is_initial) else ""
            stream_anchors: dict[str, str] = (
                dict(acct_head.get("stream_heads") or {}) if (acct_head and not is_initial) else {}
            )
            watermark_us = int(acct_head.get("newest_us") or 0) if (acct_head and not is_initial) else 0
            prior_processed = set(acct_head.get("processed_keys") or []) if (acct_head and not is_initial) else set()
            prior_deferred = set(acct_head.get("deferred_keys") or []) if (acct_head and not is_initial) else set()
            prior_incomplete_tie_us = int(acct_head.get("incomplete_tie_us") or 0) if (acct_head and not is_initial) else 0

            self._set_progress(
                active=True,
                connector_id=spec.id,
                phase="initializing" if is_initial else "incremental",
                message=f"正在检查 {spec.name} {'近 30 天收藏' if is_initial else '新增收藏'}…",
            )
            try:
                accepted: list[tuple[dict[str, Any], str]] = []
                accepted_canon: set[str] = set()
                dup_records: dict[str, dict[str, Any]] = {}
                deep_backfill_wanted = False
                try:
                    deep_backfill_wanted = self._metric_backfill_due(spec.id) and not is_initial
                except Exception:
                    deep_backfill_wanted = False
                deep_backfill_ran = False
                confirmed_existing_keys: list[tuple[str, int]] = []
                deferred_pairs: list[tuple[str, int]] = []
                fresh_tokens: dict[str, str] = {}
                page1_visible_digests: list[str] = []
                page1_head_key = ""
                page1_stream_heads: dict[str, str] = {}
                stream_done: dict[str, bool] = {}
                stream_consecutive_existing: dict[str, int] = {}
                known_streams: set[str] = set()
                multi_stream_mode = False
                effective_sync_mode_out = ""
                partial_warning_out = ""
                cursor: str | None = None
                missing_time = 0
                older_count = 0
                duplicates_seen = 0
                seen_items_total = 0
                consecutive_existing = 0
                ordered_dateless_mode = False
                capped = False
                stopped_incomplete = False
                incomplete_tie_deferred = 0
                seen_cursors: set[str] = set()

                for page_idx in range(1, PAGE_CEILING + 1):
                    self._check_not_cancelled(cancel_ev, connector_id=spec.id, expected_generation=expected_gen)
                    params: dict[str, Any] = {
                        "mode": "recent" if is_initial else "incremental",
                        "since_us": cutoff_us if is_initial else watermark_us,
                        "cursor": cursor,
                        "limit": SYNC_PAGE_LIMIT,
                    }
                    if multi_stream_mode:
                        done_list = sorted(s for s, is_done in stream_done.items() if is_done)
                        if done_list:
                            params["done_streams"] = done_list
                    page_data = self._invoke_with_guard(
                        spec,
                        source_row,
                        "list_favorites",
                        params,
                        is_data_action=True,
                        enforce_window=True,
                        automatic=automatic,
                        owner_digest=task_owner_digest,
                        expected_generation=expected_gen,
                        cancel_event=cancel_ev,
                        require_enabled=True,
                    )
                    verified_digest = self._verify_owner_identity(
                        spec,
                        page_data.get("account_id"),
                        expected_digest=task_owner_digest,
                        cancel_event=cancel_ev,
                    )
                    if verified_digest:
                        task_owner_digest = verified_digest

                    if page_data.get("effective_sync_mode"):
                        effective_sync_mode_out = str(page_data.get("effective_sync_mode") or "").strip()[:32]
                    if page_data.get("partial_warning") and not partial_warning_out:
                        partial_warning_out = redact_error(str(page_data.get("partial_warning") or "")).strip()[:240]

                    raw_items = page_data.get("items")
                    if not isinstance(raw_items, list):
                        raise ConnectorExecutionError("CONNECTOR_ERROR", "Connector items field must be a list.")

                    page_ordered_dateless = bool(
                        page_data.get("ordered_favorites") is True
                        or page_data.get("list_order") == "collected_desc"
                        or page_data.get("collected_at_supported") is False
                    )
                    if not ordered_dateless_mode and page_ordered_dateless:
                        ordered_dateless_mode = True
                        # Recover from an earlier empty run where initialized=1 was recorded with 0 saved items.
                        if not is_initial:
                            base_head = self.storage.get_sync_head(spec.id)
                            if (
                                int((base_head or {}).get("initial_added") or 0) == 0
                                and self.storage.count_items_by_connector(spec.id) == 0
                            ):
                                is_initial = True
                                remaining_cap = max(0, INITIAL_TOTAL_CAP - connector_initial_used)
                                anchor_key = ""
                                stream_anchors = {}
                                watermark_us = 0
                                prior_processed = set()
                                prior_deferred = set()
                                prior_incomplete_tie_us = 0

                    normalized: list[tuple[dict[str, Any], str]] = []
                    for raw_entry in raw_items:
                        parsed = _normalize_candidate(raw_entry, spec, now_us=now_us)
                        if parsed is None:
                            missing_time += 1
                            continue
                        normalized.append(parsed)
                    seen_items_total += len(normalized)

                    raw_stream_more = page_data.get("stream_has_more")
                    if isinstance(raw_stream_more, dict) and raw_stream_more:
                        multi_stream_mode = True
                        for sk, smore in raw_stream_more.items():
                            clean_sk = str(sk).strip()
                            if not clean_sk:
                                continue
                            known_streams.add(clean_sk)
                            stream_done.setdefault(clean_sk, False)
                            stream_consecutive_existing.setdefault(clean_sk, 0)
                            if not bool(smore):
                                stream_done[clean_sk] = True
                    for rec, _ in normalized:
                        item_streams_scan = list(rec.get("source_streams") or ([] if not rec.get("source_stream") else [rec["source_stream"]]))
                        if item_streams_scan:
                            multi_stream_mode = True
                            for s in item_streams_scan:
                                known_streams.add(s)
                                stream_done.setdefault(s, False)
                                stream_consecutive_existing.setdefault(s, 0)

                    if page_idx == 1 and normalized:
                        page1_visible_digests = [_hash_key(rec["work_key"]) for rec, _ in normalized[:100]]
                        page1_head_key = normalized[0][0]["work_key"]
                        if multi_stream_mode:
                            for rec, _ in normalized:
                                for s in (rec.get("source_streams") or ([] if not rec.get("source_stream") else [rec["source_stream"]])):
                                    if s and s not in page1_stream_heads:
                                        page1_stream_heads[s] = rec["work_key"]

                    saw_anchor_on_page = False
                    saw_below_watermark = False
                    saw_valid_date = False

                    def _mark_streams_existing(item_streams_list: list[str], wk: str) -> bool:
                        """Update per-stream anchor/existing counters; return True if every stream of this item hit its anchor."""
                        if not multi_stream_mode or not item_streams_list:
                            return False
                        all_anchored = True
                        for s in item_streams_list:
                            s_anchor = stream_anchors.get(s, "")
                            if s_anchor and wk == s_anchor:
                                stream_done[s] = True
                                stream_consecutive_existing[s] = stream_consecutive_existing.get(s, 0) + 1
                            else:
                                all_anchored = False
                                stream_consecutive_existing[s] = stream_consecutive_existing.get(s, 0) + 1
                                if ordered_dateless_mode and not is_initial and stream_consecutive_existing[s] >= 3:
                                    stream_done[s] = True
                        return all_anchored

                    def _reset_streams_existing(item_streams_list: list[str]) -> None:
                        if not multi_stream_mode or not item_streams_list:
                            return
                        for s in item_streams_list:
                            stream_consecutive_existing[s] = 0

                    # Scan FULL page so reordered [old_anchor, new_item] never drops new_item!
                    for rec, detail_token in normalized:
                        # Capture fresh ephemeral tokens in memory even for already-saved pending items.
                        if detail_token:
                            fresh_tokens[rec["work_key"]] = detail_token

                        item_streams_list = list(
                            rec.get("source_streams") or ([] if not rec.get("source_stream") else [rec["source_stream"]])
                        )
                        key_hash = _hash_key(rec["work_key"])

                        if multi_stream_mode and item_streams_list:
                            hit_any_stream_anchor = False
                            for s in item_streams_list:
                                s_anchor = stream_anchors.get(s, "")
                                if s_anchor and rec["work_key"] == s_anchor:
                                    stream_done[s] = True
                                    stream_consecutive_existing[s] = stream_consecutive_existing.get(s, 0) + 1
                                    hit_any_stream_anchor = True
                            if hit_any_stream_anchor:
                                dup_records[rec["canonical_url"]] = rec
                                consecutive_existing += 1
                                if key_hash not in prior_deferred:
                                    confirmed_existing_keys.append((rec["work_key"], rec["collected_us"] or 0))
                                continue
                        elif anchor_key and rec["work_key"] == anchor_key:
                            saw_anchor_on_page = True
                            dup_records[rec["canonical_url"]] = rec
                            consecutive_existing += 1
                            if key_hash not in prior_deferred:
                                confirmed_existing_keys.append((rec["work_key"], rec["collected_us"] or 0))
                            continue

                        c_us = rec["collected_us"]
                        # Missing / invalid / future timestamps NEVER auto-import on timestamped connectors.
                        # Ordered dateless favorite lists (e.g. official Douyin/XHS) accept truly absent collect times in list order.
                        if c_us is None:
                            if ordered_dateless_mode and not rec.get("has_explicit_collect_time"):
                                saw_valid_date = True
                                if not is_initial and key_hash in prior_deferred:
                                    duplicates_seen += 1
                                    dup_records[rec["canonical_url"]] = rec
                                    consecutive_existing += 1
                                    _mark_streams_existing(item_streams_list, rec["work_key"])
                                    continue
                                if not is_initial and key_hash in prior_processed:
                                    duplicates_seen += 1
                                    dup_records[rec["canonical_url"]] = rec
                                    consecutive_existing += 1
                                    _mark_streams_existing(item_streams_list, rec["work_key"])
                                    confirmed_existing_keys.append((rec["work_key"], 0))
                                    continue
                                canon = rec["canonical_url"]
                                if canon in accepted_canon or self.storage.item_exists_by_canonical_url(canon):
                                    duplicates_seen += 1
                                    dup_records[rec["canonical_url"]] = rec
                                    consecutive_existing += 1
                                    _mark_streams_existing(item_streams_list, rec["work_key"])
                                    confirmed_existing_keys.append((rec["work_key"], 0))
                                    continue
                                consecutive_existing = 0
                                _reset_streams_existing(item_streams_list)
                                if len(accepted) >= remaining_cap:
                                    capped = True
                                    if is_initial:
                                        deferred_pairs.append((rec["work_key"], 0))
                                    continue
                                accepted_canon.add(canon)
                                accepted.append((rec, detail_token))
                                continue
                            missing_time += 1
                            continue
                        saw_valid_date = True

                        if is_initial:
                            if c_us < cutoff_us:
                                older_count += 1
                                continue
                        else:
                            effective_floor_us = watermark_us if watermark_us > 0 else cutoff_us
                            if c_us < effective_floor_us:
                                saw_below_watermark = True
                                continue

                        if not is_initial and key_hash in prior_deferred:
                            duplicates_seen += 1
                            dup_records[rec["canonical_url"]] = rec
                            consecutive_existing += 1
                            _mark_streams_existing(item_streams_list, rec["work_key"])
                            continue

                        if not is_initial and key_hash in prior_processed:
                            duplicates_seen += 1
                            dup_records[rec["canonical_url"]] = rec
                            consecutive_existing += 1
                            _mark_streams_existing(item_streams_list, rec["work_key"])
                            confirmed_existing_keys.append((rec["work_key"], c_us))
                            continue

                        canon = rec["canonical_url"]
                        if canon in accepted_canon or self.storage.item_exists_by_canonical_url(canon):
                            duplicates_seen += 1
                            dup_records[rec["canonical_url"]] = rec
                            consecutive_existing += 1
                            _mark_streams_existing(item_streams_list, rec["work_key"])
                            confirmed_existing_keys.append((rec["work_key"], c_us))
                            continue

                        consecutive_existing = 0
                        _reset_streams_existing(item_streams_list)
                        # Items at or below an incomplete initial tie-second boundary cannot be proven new.
                        if not is_initial and prior_incomplete_tie_us > 0 and c_us <= prior_incomplete_tie_us:
                            incomplete_tie_deferred += 1
                            continue

                        if len(accepted) >= remaining_cap:
                            capped = True
                            if is_initial:
                                deferred_pairs.append((rec["work_key"], c_us))
                            continue

                        accepted_canon.add(canon)
                        accepted.append((rec, detail_token))

                    self._set_progress(
                        active=True,
                        connector_id=spec.id,
                        phase="initializing" if is_initial else "incremental",
                        message=f"正在同步 {spec.name} 收藏（已拉取 {seen_items_total} 条，待入库 {len(accepted)} 条）…",
                        added=len(accepted),
                        duplicates=duplicates_seen,
                        skipped=missing_time + older_count,
                    )

                    next_cursor = page_data.get("next_cursor")
                    next_cursor_str = (
                        str(next_cursor).strip() if next_cursor is not None and str(next_cursor).strip() else None
                    )
                    has_more = bool(page_data.get("has_more"))
                    has_unvisited_next = bool(has_more and next_cursor_str and next_cursor_str not in seen_cursors)
                    # One bounded deep pass (<=PAGE_CEILING pages, at most daily) refreshes interaction counts of
                    # old rows that were saved with zeros, so early-exit heuristics are suspended during it.
                    deep_pass = bool(deep_backfill_wanted and ordered_dateless_mode and not is_initial)
                    if deep_pass:
                        deep_backfill_ran = True

                    if multi_stream_mode:
                        all_streams_done = bool(known_streams) and all(stream_done.get(s, False) for s in known_streams)
                        stop_multi = bool(not is_initial and all_streams_done and not deep_pass)
                        should_stop = (
                            capped
                            or stop_multi
                            or saw_below_watermark
                            or not has_more
                            or not next_cursor_str
                            or next_cursor_str in seen_cursors
                            or (is_initial and not saw_valid_date)
                        )
                    else:
                        stop_existing_run = bool(
                            ordered_dateless_mode and not is_initial and consecutive_existing >= 3 and not deep_pass
                        )
                        should_stop = (
                            capped
                            or (saw_anchor_on_page and not deep_pass)
                            or saw_below_watermark
                            or stop_existing_run
                            or not has_more
                            or not next_cursor_str
                            or next_cursor_str in seen_cursors
                            or (is_initial and not saw_valid_date)
                        )

                    if should_stop:
                        if is_initial and capped and has_unvisited_next and not ordered_dateless_mode:
                            stopped_incomplete = True
                        break
                    if is_initial and page_idx == PAGE_CEILING and has_unvisited_next and saw_valid_date and not ordered_dateless_mode:
                        stopped_incomplete = True
                    seen_cursors.add(next_cursor_str)
                    cursor = next_cursor_str

                # Fill-empty refresh for rows already saved (metrics that were 0, empty cover); never touches user fields.
                if dup_records:
                    try:
                        self.storage.backfill_synced_items(list(dup_records.values()))
                    except Exception:
                        pass
                if deep_backfill_ran:
                    try:
                        self.storage.set_sync_setting(f"metric_backfill_at:{spec.id}", time.time())
                    except Exception:
                        pass

                # Preserve favorite list order (index 0 = newest) for dateless items without inventing collect_time metadata.
                for idx, (rec, _tok) in enumerate(accepted):
                    if rec["collected_us"] is None and not rec["created_at"]:
                        rec["created_at"] = _us_to_iso(now_us - idx * 1_000)

                # Cache fresh ephemeral detail tokens strictly in RAM under (source, owner, work_key).
                self._remember_detail_tokens(spec.id, task_owner_digest, fresh_tokens)

                # Track confirmed vs baseline-deferred items so cross-source 100-cap holds across future rounds.
                confirmed_pairs: list[tuple[str, int]] = [
                    *((rec["work_key"], int(rec["collected_us"] or 0)) for rec, _ in accepted),
                    *confirmed_existing_keys,
                ]
                confirmed_hashes = [_hash_key(wk) for wk, _ in confirmed_pairs]
                deferred_hashes = [_hash_key(wk) for wk, _ in deferred_pairs]
                if ordered_dateless_mode:
                    eff_newest_key = page1_head_key or anchor_key
                    eff_newest_us = max((ts for _, ts in [*confirmed_pairs, *deferred_pairs]), default=watermark_us if not is_initial else 0)
                    new_incomplete_tie_us = 0
                elif is_initial:
                    baseline_pairs = [*confirmed_pairs, *deferred_pairs]
                    if baseline_pairs:
                        eff_newest_key, eff_newest_us = max(baseline_pairs, key=lambda pair: pair[1])
                    else:
                        eff_newest_key, eff_newest_us = "", now_us
                    if stopped_incomplete:
                        new_incomplete_tie_us = (
                            max(ts for _, ts in deferred_pairs) if deferred_pairs else eff_newest_us
                        )
                    else:
                        new_incomplete_tie_us = 0
                else:
                    if confirmed_pairs:
                        best_wk, best_us = max(confirmed_pairs, key=lambda pair: pair[1])
                        eff_newest_key = best_wk if (best_us >= watermark_us or not anchor_key) else anchor_key
                        eff_newest_us = max(best_us, watermark_us)
                    else:
                        eff_newest_key = anchor_key
                        eff_newest_us = watermark_us
                    new_incomplete_tie_us = 0

                # Phase 1: commit list items BEFORE spending detail quota (never lose items/checkpoints on quota hit!).
                pending_detail_keys = {
                    rec["work_key"] for rec, _ in accepted if rec["needs_detail"] and not rec["transcript_md"].strip()
                }
                pending_token_keys = {
                    rec["work_key"] for rec, tok in accepted if rec["work_key"] in pending_detail_keys and bool(tok)
                }
                msg_parts = [f"首次近 {INITIAL_WINDOW_DAYS} 天同步完成" if is_initial else "增量检查完成"]
                if partial_warning_out:
                    msg_parts.append(partial_warning_out)
                if missing_time:
                    msg_parts.append(f"{missing_time} 条缺有效收藏时间已暂缓")
                if older_count:
                    msg_parts.append(f"{older_count} 条超出 30 天（可手动补历史）")
                if capped:
                    msg_parts.append("已达 100 条上限")
                if incomplete_tie_deferred:
                    msg_parts.append(f"{incomplete_tie_deferred} 条跨页同秒未核验旧项已暂缓（可手动补历史）")

                eff_stream_heads: dict[str, str] | None = None
                if multi_stream_mode:
                    merged_sh = dict(stream_anchors)
                    merged_sh.update(page1_stream_heads)
                    eff_stream_heads = merged_sh

                commit_res = self.storage.commit_sync_batch(
                    connector_id=spec.id,
                    platform=spec.platform,
                    items=[_persistable_record(rec) for rec, _ in accepted],
                    is_initial=is_initial,
                    global_initial_cap=INITIAL_TOTAL_CAP,
                    owner_digest=task_owner_digest,
                    expected_generation=expected_gen,
                    require_owner=requires_owner_identity(spec),
                    newest_key=eff_newest_key,
                    newest_us=eff_newest_us,
                    visible_keys=page1_visible_digests if page1_visible_digests else None,
                    processed_keys=confirmed_hashes,
                    deferred_keys=deferred_hashes if deferred_hashes else None,
                    incomplete_tie_us=(new_incomplete_tie_us if is_initial else None),
                    stream_heads=eff_stream_heads,
                    pending_detail_keys=pending_detail_keys,
                    pending_token_keys=pending_token_keys,
                    update_head=True,
                    skipped_count=missing_time + older_count + duplicates_seen + incomplete_tie_deferred,
                    status="ok",
                    message="；".join(msg_parts),
                    check_cancelled=lambda: self._check_not_cancelled(
                        cancel_ev, connector_id=spec.id, expected_generation=expected_gen
                    ),
                    check_source_enabled=True,
                    check_account_conflict=True,
                    automatic=automatic,
                    require_consent=spec.requires_consent_ack,
                )
                # Refresh expected_gen because first-time binding atomically increments binding_generation.
                expected_gen = int(commit_res.pop("binding_generation", expected_gen))

                self._set_progress(
                    active=True,
                    connector_id=spec.id,
                    phase="enriching",
                    message=(
                        f"已入库 {commit_res['added']} 条，正在检查详情…"
                        if commit_res["added"] > 0
                        else "正在检查待补详情…"
                    ),
                    added=commit_res["added"],
                    duplicates=commit_res["duplicates"],
                    skipped=missing_time + older_count,
                )

                # Phase 2: enrich newly inserted + pending details within remaining daily quota.
                inserted_map = commit_res.get("inserted_map") or {}
                ephemeral_queue: list[tuple[int, dict[str, Any], str]] = []
                for rec, token in accepted:
                    if rec["work_key"] in pending_detail_keys and rec["work_key"] in inserted_map:
                        ephemeral_queue.append((int(inserted_map[rec["work_key"]]), rec, token))

                details_enriched, details_pending, detail_quota_hit = self._enrich_items_phase(
                    spec,
                    source_row,
                    ephemeral_queue,
                    owner_digest=task_owner_digest,
                    expected_generation=expected_gen,
                    automatic=automatic,
                    cancel_event=cancel_ev,
                    fresh_tokens=fresh_tokens,
                    committed_added=commit_res["added"],
                )
                if detail_quota_hit:
                    msg_parts.append("详情补齐已达今日配额，已保存进度待次日继续")
                elif details_pending:
                    msg_parts.append(f"剩余 {details_pending} 条详情待补齐")

                final_msg = "；".join(msg_parts)
                self._check_not_cancelled(cancel_ev, connector_id=spec.id, expected_generation=expected_gen)
                stale_pause_raw = self.storage.get_sync_setting(f"sync_pause_meta:{spec.id}")
                stale_pause = stale_pause_raw if isinstance(stale_pause_raw, dict) else {}
                extra_src_fields: dict[str, Any] = {}
                if stale_pause and stale_pause.get("restore_automatic") and not source_row.get("automatic"):
                    extra_src_fields["automatic"] = True
                if stale_pause:
                    self._clear_pause_meta(spec.id)
                self.storage.upsert_sync_source(
                    spec.id,
                    platform=spec.platform,
                    last_message=final_msg,
                    **extra_src_fields,
                )
                try:
                    prev_rt_raw = self.storage.get_sync_setting(f"sync_runtime_meta:{spec.id}")
                    prev_rt = dict(prev_rt_raw) if isinstance(prev_rt_raw, dict) else {}
                    prev_rt.update(
                        {
                            "effective_sync_mode": effective_sync_mode_out,
                            "partial_warning": partial_warning_out,
                        }
                    )
                    self.storage.set_sync_setting(f"sync_runtime_meta:{spec.id}", prev_rt)
                except Exception:
                    pass
                result = {
                    "connector_id": spec.id,
                    "mode": "initial" if is_initial else "incremental",
                    **commit_res,
                    "missing_time": missing_time,
                    "older_skipped": older_count,
                    "capped": capped,
                    "details_enriched": details_enriched,
                    "details_pending": details_pending,
                    "partial_detail": bool(detail_quota_hit or details_pending > 0),
                    "message": final_msg,
                }
                if effective_sync_mode_out:
                    result["effective_sync_mode"] = effective_sync_mode_out
                if partial_warning_out:
                    result["partial_warning"] = partial_warning_out
                try:
                    new_ids = [int(i) for i in (commit_res.get("inserted_ids") or [])]
                    cov_pairs: list[tuple[int, str]] = []
                    for rec, _tok in accepted:
                        iid = inserted_map.get(rec["work_key"])
                        curl = str(rec.get("cover_url") or "").strip()
                        if iid and curl:
                            cov_pairs.append((int(iid), curl))
                    for rec in dup_records.values():
                        curl = str(rec.get("cover_url") or "").strip()
                        if curl:
                            existing_row = self.storage.get_item_by_canonical_url(rec["canonical_url"]) if hasattr(self.storage, "get_item_by_canonical_url") else None
                            if existing_row and not existing_row.get("deleted_at"):
                                cov_pairs.append((int(existing_row["id"]), curl))
                    self._schedule_post_process(new_ids, cov_pairs)
                except Exception:
                    pass
                result.pop("inserted_map", None)
                self._set_progress(
                    active=False,
                    connector_id=spec.id,
                    phase="done",
                    message=final_msg,
                    added=commit_res["added"],
                    duplicates=commit_res["duplicates"],
                    skipped=missing_time + older_count,
                )
                return result
            except (SyncGuardError, ConnectorExecutionError) as exc:
                if not self._stopped and not self._stop_event.is_set():
                    code_up = str(exc.code or "").upper()
                    if isinstance(exc, ConnectorExecutionError) and (
                        code_up in _RISK_STOP_CODES or code_up in _AUTH_STOP_CODES
                    ):
                        self._record_auth_or_risk_pause(spec, code_up, exc.message)
                        self.storage.upsert_sync_source(
                            spec.id,
                            platform=spec.platform,
                            last_sync_at=_us_to_iso(_dt_to_us(self._now_fn())),
                        )
                    elif isinstance(exc, SyncGuardError) and code_up in ("ACCOUNT_CHANGED", "ACCOUNT_UNVERIFIED"):
                        self.storage.upsert_sync_source(
                            spec.id,
                            platform=spec.platform,
                            automatic=False,
                            last_sync_at=_us_to_iso(_dt_to_us(self._now_fn())),
                            last_status=code_up.lower(),
                            last_message=exc.message,
                        )
                    else:
                        self.storage.upsert_sync_source(
                            spec.id,
                            platform=spec.platform,
                            last_sync_at=_us_to_iso(_dt_to_us(self._now_fn())),
                            last_status="blocked" if isinstance(exc, SyncGuardError) else "error",
                            last_message=exc.message,
                        )
                self._set_progress(active=False, connector_id=spec.id, phase="error", message=exc.message)
                raise
            except RuntimeError as exc:
                code = str(exc)
                if code in ("binding_generation_changed", "account_changed", "account_unverified", "source_disabled", "source_paused", "consent_required"):
                    self._set_progress(active=False, connector_id=spec.id, phase="error", message=code)
                    raise SyncGuardError(code, f"提交前校验未通过（{code}），已放弃写入。") from exc
                raise

    def preview_history(
        self,
        connector_id: str,
        *,
        max_pages: int = 2,
        reset_cursor: bool = False,
        prev_preview_token: str | None = None,
    ) -> dict[str, Any]:
        """Strictly read-only preview of older favorites with per-page owner consistency and pagination."""
        spec = self._get_spec(connector_id)
        if "list_favorites" not in spec.capabilities:
            raise SyncGuardError("list_not_supported", "该来源不支持历史列表预览。", status_code=400)
        with self._task_scope(spec.id) as cancel_ev:
            existing_src = self.storage.get_sync_source(spec.id)
            if existing_src is None:
                source_row = self._ensure_source_row(spec, default_enabled=not spec.requires_consent_ack)
            else:
                source_row = existing_src
                if not source_row.get("enabled"):
                    raise SyncGuardError("source_disabled", f"来源 {spec.name} 已禁用，请先在同步面板重新启用。")
            self._require_consent(spec, source_row)
            self._require_window(automatic=False)

            owner_row = self.storage.get_sync_owner(spec.id)
            expected_gen = int(owner_row["binding_generation"]) if owner_row else 1
            task_owner_digest: str | None = (
                str(owner_row["owner_digest"]) if owner_row and owner_row.get("owner_digest") else None
            )

            cursor: str | None = None
            if prev_preview_token:
                if source_row.get("last_status") == "account_changed":
                    raise SyncGuardError("account_changed", "检测到账号身份变更，旧预览已失效，请先核验或解绑。")
                with self._state_lock:
                    self._prune_previews_unlocked(time.monotonic())
                    prev_snap = self._previews.get(str(prev_preview_token))
                if prev_snap is None or prev_snap["connector_id"] != spec.id:
                    raise SyncGuardError("preview_expired", "上一页预览已过期，请从头重新预览。", status_code=400)
                prev_owner = prev_snap.get("owner_digest")
                if task_owner_digest and prev_owner and prev_owner != task_owner_digest:
                    raise SyncGuardError("account_changed", "预览链账号与当前绑定账号不一致，请重新预览。")
                if int(prev_snap.get("binding_generation") or 0) != expected_gen:
                    raise SyncGuardError("preview_expired", "账号绑定已变更，请重新预览。", status_code=400)
                if requires_owner_identity(spec) and not prev_owner:
                    raise SyncGuardError("account_unverified", "上一页预览缺少已核验账号身份，请重新预览。")
                if not task_owner_digest and prev_owner:
                    task_owner_digest = str(prev_owner)
                cursor = prev_snap.get("next_cursor") or None
            elif not reset_cursor:
                acct_head = (
                    self.storage.get_sync_account_head(spec.id, task_owner_digest)
                    if task_owner_digest is not None
                    else (None if requires_owner_identity(spec) else self.storage.get_sync_account_head(spec.id, ""))
                )
                cursor = (str((acct_head or {}).get("history_cursor") or "") or None)

            now_us = _dt_to_us(self._now_fn())
            safe_pages = max(1, min(4, int(max_pages)))
            entries: list[tuple[dict[str, Any], str, bool]] = []
            seen_keys: set[str] = set()
            next_cursor_out = ""
            has_more_out = False

            for _ in range(safe_pages):
                self._check_not_cancelled(cancel_ev, connector_id=spec.id, expected_generation=expected_gen)
                page_data = self._invoke_with_guard(
                    spec,
                    source_row,
                    "list_favorites",
                    {"mode": "history", "cursor": cursor, "limit": 30},
                    is_data_action=True,
                    enforce_window=True,
                    automatic=False,
                    owner_digest=task_owner_digest,
                    expected_generation=expected_gen,
                    cancel_event=cancel_ev,
                    require_enabled=True,
                )
                verified_digest = self._verify_owner_identity(
                    spec,
                    page_data.get("account_id"),
                    expected_digest=task_owner_digest,
                    cancel_event=cancel_ev,
                )
                if verified_digest:
                    task_owner_digest = verified_digest

                raw_items = page_data.get("items")
                if not isinstance(raw_items, list):
                    raise ConnectorExecutionError("CONNECTOR_ERROR", "Connector items field must be a list.")
                for raw_entry in raw_items:
                    parsed = _normalize_candidate(raw_entry, spec, now_us=now_us)
                    if parsed is None:
                        continue
                    rec, detail_token = parsed
                    if rec["work_key"] in seen_keys:
                        continue
                    seen_keys.add(rec["work_key"])
                    is_dup = self.storage.item_exists_by_canonical_url(rec["canonical_url"])
                    entries.append((rec, detail_token, is_dup))

                nc = page_data.get("next_cursor")
                next_cursor_out = str(nc).strip() if nc is not None and str(nc).strip() else ""
                has_more_out = bool(page_data.get("has_more")) and bool(next_cursor_out)
                if not has_more_out or next_cursor_out == cursor:
                    break
                cursor = next_cursor_out

            token = uuid.uuid4().hex
            now_mono = time.monotonic()
            with self._state_lock:
                self._prune_previews_unlocked(now_mono)
                self._previews[token] = {
                    "connector_id": spec.id,
                    "created_mono": now_mono,
                    "owner_digest": task_owner_digest,
                    "binding_generation": expected_gen,
                    "next_cursor": next_cursor_out,
                    "entries": entries,
                }

        return {
            "preview_token": token,
            "connector_id": spec.id,
            "total": len(entries),
            "new_count": sum(1 for _, _, is_dup in entries if not is_dup),
            "duplicate_count": sum(1 for _, _, is_dup in entries if is_dup),
            "has_more": has_more_out,
            "items": [_preview_item_summary(rec, is_duplicate=is_dup) for rec, _, is_dup in entries],
        }

    def confirm_history(
        self,
        connector_id: str,
        preview_token: str,
        selected_keys: list[str] | None = None,
    ) -> dict[str, Any]:
        """Commit user-selected preview items with generation+owner+enabled re-check and budget-aware detail enrich."""
        spec = self._get_spec(connector_id)
        with self._task_scope(spec.id) as cancel_ev:
            source_row = self._require_source_active(spec, automatic=False)
            self._require_consent(spec, source_row)
            if source_row.get("last_status") == "account_changed":
                raise SyncGuardError("account_changed", "检测到账号身份变更，旧预览已失效，请先核验或解绑。", status_code=409)

            now_mono = time.monotonic()
            with self._state_lock:
                self._prune_previews_unlocked(now_mono)
                snapshot = self._previews.pop(str(preview_token or ""), None)
            if snapshot is None or snapshot["connector_id"] != spec.id:
                raise SyncGuardError("preview_expired", "补历史预览已过期或无效，请重新预览。", status_code=400)

            snap_gen = int(snapshot.get("binding_generation") or 1)
            owner_digest = snapshot.get("owner_digest")
            existing_owner = self.storage.get_sync_owner(spec.id)
            if existing_owner and existing_owner.get("owner_digest") and existing_owner["owner_digest"] != owner_digest:
                raise SyncGuardError("account_changed", "账号身份已变化，已取消补录。")
            cur_gen = self.storage.get_binding_generation(spec.id)
            if cur_gen != snap_gen:
                raise SyncGuardError("preview_expired", "账号已解绑或重新绑定，旧预览已失效，请重新预览。", status_code=409)

            wanted = set(selected_keys) if selected_keys is not None else None
            chosen: list[tuple[dict[str, Any], str]] = []
            snap_tokens: dict[str, str] = {}
            for rec, detail_token, is_dup in snapshot["entries"]:
                if detail_token:
                    snap_tokens[rec["work_key"]] = detail_token
                if is_dup:
                    continue
                if wanted is not None and rec["work_key"] not in wanted:
                    continue
                chosen.append((rec, detail_token))

            pending_detail_keys = {
                rec["work_key"] for rec, _ in chosen if rec["needs_detail"] and not rec["transcript_md"].strip()
            }
            pending_token_keys = {
                rec["work_key"] for rec, tok in chosen if rec["work_key"] in pending_detail_keys and bool(tok)
            }

            try:
                commit_res = self.storage.commit_sync_batch(
                    connector_id=spec.id,
                    platform=spec.platform,
                    items=[_persistable_record(rec) for rec, _ in chosen],
                    is_initial=False,
                    owner_digest=owner_digest,
                    expected_generation=snap_gen,
                    require_owner=requires_owner_identity(spec),
                    pending_detail_keys=pending_detail_keys,
                    pending_token_keys=pending_token_keys,
                    history_cursor=snapshot.get("next_cursor") or "",
                    update_head=False,
                    status="ok",
                    message=f"手动补历史完成（新增 {len(chosen)} 条候选）",
                    check_cancelled=lambda: self._check_not_cancelled(
                        cancel_ev, connector_id=spec.id, expected_generation=snap_gen
                    ),
                    check_source_enabled=True,
                    check_account_conflict=True,
                    automatic=False,
                    require_consent=spec.requires_consent_ack,
                )
            except RuntimeError as exc:
                code = str(exc)
                if code == "binding_generation_changed":
                    raise SyncGuardError("preview_expired", "账号已解绑或重新绑定，旧预览已失效，请重新预览。", status_code=409) from exc
                raise SyncGuardError(code, f"补历史提交被阻止（{code}），请重新预览。", status_code=409) from exc

            eff_gen = int(commit_res.pop("binding_generation", snap_gen))
            self._remember_detail_tokens(spec.id, owner_digest, snap_tokens)
            try:
                hist_imap = commit_res.get("inserted_map") or {}
                hist_cov = [
                    (int(hist_imap[rec["work_key"]]), str(rec.get("cover_url") or "").strip())
                    for rec, _tok in chosen
                    if rec["work_key"] in hist_imap and str(rec.get("cover_url") or "").strip()
                ]
                self._schedule_post_process(list(commit_res.get("inserted_ids") or []), hist_cov)
            except Exception:
                pass

            inserted_map = commit_res.get("inserted_map") or {}
            ephemeral_queue = [
                (int(inserted_map[rec["work_key"]]), rec, token)
                for rec, token in chosen
                if rec["work_key"] in pending_detail_keys and rec["work_key"] in inserted_map
            ]
            details_enriched, details_pending, detail_quota_hit = self._enrich_items_phase(
                spec,
                source_row,
                ephemeral_queue,
                owner_digest=owner_digest,
                expected_generation=eff_gen,
                automatic=False,
                cancel_event=cancel_ev,
                fresh_tokens=snap_tokens,
            )

        out = {"connector_id": spec.id, **commit_res}
        out.pop("inserted_map", None)
        out.update(
            {
                "details_enriched": details_enriched,
                "details_pending": details_pending,
                "partial_detail": bool(detail_quota_hit or details_pending > 0),
            }
        )
        return out

    # --- Generic Single-Item Read-Only Detail Preview & Confirm (e.g. fetch_detail-only connectors) ---

    def preview_single_detail(self, connector_id: str, *, url: str) -> dict[str, Any]:
        spec = self._get_spec(connector_id)
        if "fetch_detail" not in spec.capabilities:
            raise SyncGuardError("DETAIL_NOT_SUPPORTED", "该来源不支持单条详情读取。", status_code=400)
        raw_input = str(url or "").strip()
        if not raw_input or len(raw_input) > 2048:
            raise ValueError("Please provide a valid public URL or item ID")
        if raw_input.startswith(("http://", "https://")):
            if not is_safe_http_url(raw_input):
                raise ValueError("URL must be a safe HTTP(S) address without credentials")
        elif not _SIMPLE_ID_RE.fullmatch(raw_input):
            raise ValueError("Provide a public HTTP(S) URL or alphanumeric item ID")

        with self._task_scope(spec.id) as cancel_ev:
            existing_src = self.storage.get_sync_source(spec.id)
            if existing_src is None:
                source_row = self._ensure_source_row(spec, default_enabled=not spec.requires_consent_ack)
            else:
                source_row = existing_src
                if not source_row.get("enabled"):
                    raise SyncGuardError("source_disabled", f"来源 {spec.name} 已禁用，请先在同步面板重新启用。")
            self._require_consent(spec, source_row)
            self._require_window(automatic=False)
            owner_row = self.storage.get_sync_owner(spec.id)
            expected_gen = int(owner_row["binding_generation"]) if owner_row else 1
            owner_digest = str(owner_row["owner_digest"]) if owner_row and owner_row.get("owner_digest") else None

            detail = self._invoke_with_guard(
                spec,
                source_row,
                "fetch_detail",
                {"url": raw_input, "work_key": raw_input},
                is_data_action=True,
                enforce_window=True,
                automatic=False,
                owner_digest=owner_digest,
                expected_generation=expected_gen,
                cancel_event=cancel_ev,
                require_enabled=True,
            )
            if requires_owner_identity(spec) or detail.get("account_id") is not None:
                verified_digest = self._verify_owner_identity(
                    spec,
                    detail.get("account_id"),
                    expected_digest=owner_digest,
                    cancel_event=cancel_ev,
                )
                if verified_digest:
                    owner_digest = verified_digest

            resolved_url = str(detail.get("url") or (raw_input if raw_input.startswith(("http://", "https://")) else "")).strip()
            if not resolved_url or not is_safe_http_url(resolved_url):
                raise SyncGuardError("INVALID_REQUEST", "连接器未返回可保存的公开 HTTP(S) 链接。", status_code=400)

            canon_url = canonicalize_url(resolved_url)
            now_us = _dt_to_us(self._now_fn())
            record: dict[str, Any] = {
                "url": resolved_url,
                "canonical_url": canon_url,
                "platform": spec.platform,
                "title": str(detail.get("title") or resolved_url).strip()[:300],
                "author": str(detail.get("author") or "").strip()[:120],
                "summary": str(detail.get("summary") or "").strip()[:1000],
                "raw_text": str(detail.get("raw_text") or "").strip()[:120000],
                "transcript_md": str(detail.get("transcript_md") or "").strip(),
                "cover_url": str(detail.get("cover_url") or "").strip() if is_safe_http_url(str(detail.get("cover_url") or "")) else "",
                "duration_sec": int(detail["duration_sec"]) if isinstance(detail.get("duration_sec"), int) and not isinstance(detail.get("duration_sec"), bool) and detail["duration_sec"] > 0 else 0,
                "created_at": _us_to_iso(now_us),
                "source_meta": {"connector_id": spec.id, "work_key": raw_input},
            }
            is_dup = self.storage.item_exists_by_canonical_url(canon_url)
            token = uuid.uuid4().hex
            now_mono = time.monotonic()
            with self._state_lock:
                self._prune_previews_unlocked(now_mono)
                self._detail_previews[token] = {
                    "connector_id": spec.id,
                    "owner_digest": owner_digest,
                    "binding_generation": expected_gen,
                    "created_mono": now_mono,
                    "record": record,
                    "is_duplicate": is_dup,
                }
        return {
            "preview_token": token,
            "connector_id": spec.id,
            "url": record["url"],
            "title": record["title"],
            "author": record["author"],
            "summary": record["summary"][:240],
            "has_transcript": bool(record["transcript_md"]),
            "transcript_preview": record["transcript_md"][:240],
            "is_duplicate": is_dup,
        }

    def confirm_single_detail(self, connector_id: str, preview_token: str) -> dict[str, Any]:
        spec = self._get_spec(connector_id)
        with self._task_scope(spec.id) as cancel_ev:
            source_row = self._require_source_active(spec, automatic=False)
            self._require_consent(spec, source_row)
            if source_row.get("last_status") == "account_changed":
                raise SyncGuardError("account_changed", "检测到账号身份变更，旧预览已失效，请先核验或解绑。", status_code=409)
            now_mono = time.monotonic()
            with self._state_lock:
                self._prune_previews_unlocked(now_mono)
                snap = self._detail_previews.pop(str(preview_token or ""), None)
            if snap is None or snap["connector_id"] != spec.id:
                raise SyncGuardError("preview_expired", "单条详情预览已过期或无效，请重新读取。", status_code=400)
            snap_owner = snap.get("owner_digest")
            snap_gen = int(snap.get("binding_generation") or 1)
            existing_owner = self.storage.get_sync_owner(spec.id)
            if existing_owner and existing_owner.get("owner_digest") and existing_owner["owner_digest"] != snap_owner:
                raise SyncGuardError("account_changed", "账号身份已变化，已取消保存。", status_code=409)
            if self.storage.get_binding_generation(spec.id) != snap_gen:
                raise SyncGuardError("preview_expired", "来源绑定已变更，请重新读取。", status_code=409)
            try:
                item, created, _eff_gen = self.storage.commit_single_synced_item(
                    snap["record"],
                    connector_id=spec.id,
                    owner_digest=snap_owner,
                    expected_generation=snap_gen,
                    require_owner=requires_owner_identity(spec),
                    require_consent=spec.requires_consent_ack,
                    check_source_enabled=True,
                    check_account_conflict=True,
                    check_cancelled=lambda: self._check_not_cancelled(
                        cancel_ev, connector_id=spec.id, expected_generation=snap_gen
                    ),
                )
            except RuntimeError as exc:
                code = str(exc)
                if code == "binding_generation_changed":
                    raise SyncGuardError("preview_expired", "来源绑定已变更，请重新读取。", status_code=409) from exc
                if code in ("account_changed", "account_unverified", "source_disabled", "source_paused", "consent_required"):
                    raise SyncGuardError(code, f"单条详情保存被阻止（{code}），请重新读取。", status_code=409) from exc
                raise
        try:
            cov = [(int(item["id"]), str(item.get("cover_url") or "").strip())] if str(item.get("cover_url") or "").strip() else []
            self._schedule_post_process([int(item["id"])] if created else [], cov)
        except Exception:
            pass
        return {
            "connector_id": spec.id,
            "created": created,
            "added": 1 if created else 0,
            "duplicates": 0 if created else 1,
            "item_id": int(item["id"]),
            "title": item["title"],
        }

    def _prune_previews_unlocked(self, now_mono: float) -> None:
        for store in (self._previews, self._detail_previews):
            expired = [k for k, v in store.items() if now_mono - v["created_mono"] > PREVIEW_TTL_SEC]
            for k in expired:
                store.pop(k, None)
            while len(store) >= MAX_CACHED_PREVIEWS:
                oldest_key = min(store, key=lambda k: store[k]["created_mono"])
                store.pop(oldest_key, None)

    # --- In-Process Background Scheduler (no OS daemons) ---

    def _poll_once(self) -> None:
        if self._stopped or self._stop_event.is_set():
            return
        if self.connectors_dir is None and not self._should_include_builtins():
            return
        try:
            sched_lock_path = self._scheduler_runtime_dir() / f"scheduler-{self._library_lock_tag()}.lock"
            with _try_cross_process_lock(sched_lock_path) as got_sched:
                if not got_sched:
                    return
                _, by_id, _ = self._discover()
                # Check auth-paused connectors first (even outside sync window, read-only health check only).
                for cid, spec in sorted(by_id.items()):
                    if self._stopped or self._stop_event.is_set():
                        return
                    if "auth" not in spec.capabilities:
                        continue
                    src = self.storage.get_sync_source(cid)
                    if src and src.get("enabled") and str(src.get("last_status") or "") == "paused":
                        try:
                            self.try_recover_paused_auth(cid, force_probe=False)
                        except Exception:
                            continue
                window_cfg = self.get_sync_window()
                if not in_sync_window(window_cfg, self._local_now_fn()):
                    return
                now_dt = self._now_fn()
                for cid, spec in sorted(by_id.items()):
                    if self._stopped or self._stop_event.is_set():
                        return
                    if "list_favorites" not in spec.capabilities:
                        continue
                    src = self.storage.get_sync_source(cid)
                    if not src or not src.get("enabled") or not src.get("automatic"):
                        continue
                    if spec.requires_consent_ack and not src.get("consent_acked"):
                        continue
                    last_sync = str(src.get("last_sync_at") or "").strip()
                    interval = max(60, int(src.get("poll_interval_sec") or spec.rate_limit.default_poll_interval_sec))
                    if last_sync:
                        try:
                            parsed = datetime.fromisoformat(last_sync.replace("Z", "+00:00"))
                            if parsed.tzinfo is None:
                                parsed = parsed.replace(tzinfo=timezone.utc)
                            if (now_dt - parsed.astimezone(timezone.utc)).total_seconds() < interval:
                                continue
                        except ValueError:
                            pass
                    try:
                        self.sync_connector(cid, automatic=True)
                    except (SyncGuardError, ConnectorExecutionError, KeyError, OSError):
                        continue
        except Exception:
            return

    def start_scheduler(self) -> None:
        with self._state_lock:
            if self._stopped:
                return
            if self._scheduler_thread is not None and self._scheduler_thread.is_alive():
                return
            if self.connectors_dir is None and not self._should_include_builtins():
                return
            self._stop_event.clear()

            def _loop() -> None:
                if not self._stopped and not self._stop_event.is_set():
                    try:
                        sched_lock_path = self._scheduler_runtime_dir() / f"scheduler-{self._library_lock_tag()}.lock"
                        with _try_cross_process_lock(sched_lock_path) as got_sched:
                            if got_sched:
                                self.recover_paused_auth_sources(force_probe=True)
                    except Exception:
                        pass
                while not self._stop_event.wait(self._poll_tick_sec):
                    self._poll_once()

            self._scheduler_thread = threading.Thread(
                target=_loop,
                name="iclip-sync-poller",
                daemon=True,
            )
            self._scheduler_thread.start()

    def stop_scheduler(self, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + max(0.05, float(timeout))
        with self._state_lock:
            self._stopped = True
            self._stop_event.set()
            self._previews.clear()
            self._detail_previews.clear()
            self._ephemeral_detail_tokens.clear()
            active_entries = list(self._active_tasks.values())
            for _, ev, _ in active_entries:
                ev.set()
            sched = self._scheduler_thread

        all_exited = True
        if sched is not None and sched is not threading.current_thread():
            remain = max(0.0, deadline - time.monotonic())
            sched.join(timeout=remain)
            if sched.is_alive():
                all_exited = False
            else:
                with self._state_lock:
                    if self._scheduler_thread is sched:
                        self._scheduler_thread = None

        for _, _, th in active_entries:
            if th is threading.current_thread():
                continue
            remain = max(0.0, deadline - time.monotonic())
            if remain > 0:
                th.join(timeout=remain)
            if th.is_alive():
                all_exited = False

        with self._post_lock:
            post_th = self._post_thread
        if post_th is not None and post_th is not threading.current_thread():
            remain = max(0.0, deadline - time.monotonic())
            if remain > 0:
                post_th.join(timeout=remain)
            if post_th.is_alive():
                all_exited = False
            else:
                with self._post_lock:
                    if self._post_thread is post_th:
                        self._post_thread = None

        with self._state_lock:
            for _, _, th in self._active_tasks.values():
                if th is not threading.current_thread() and th.is_alive():
                    all_exited = False
                    break
        return all_exited

    def stop(self, timeout: float = 5.0) -> bool:
        return self.stop_scheduler(timeout=timeout)
