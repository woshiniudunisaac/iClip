"""Local HTTP Workbench Server (stdlib ThreadingHTTPServer, bound to 127.0.0.1 by default).

Domain: Local Web API & Static UI Server
IO: Serves static web assets and JSON REST endpoints backed by local SQLite Storage.
Docs: README.md.
"""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import re
import stat
import sys
import tempfile
import threading
import time
import urllib.parse
from collections.abc import Sequence
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from favbrain import __version__, exports, host_bridge, ingest as ingest_mod, transcribe as transcribe_mod
from favbrain.ai_cli import (
    AICLIConfigError,
    AICLIExecutionError,
    get_ai_config_payload,
    is_ai_ready,
    list_ai_prompts,
    reset_ai_prompt,
    save_ai_prompt,
    test_cli_connection,
    update_ai_config,
)
from favbrain.ai_engine import (
    batch_classify_items_with_cli,
    batch_teardown_items_with_cli,
    classify_item_with_cli,
    distill_skill,
    fact_check_item_with_cli,
    host_prompt_text,
    process_item,
    process_queue,
    process_queue_with_ai_cli,
    storyboard_item_with_cli,
    structure_item_with_cli,
    summarize_batch_results,
    teardown_item_with_cli,
)
from favbrain.config import (
    DEFAULT_PORT,
    normalize_base_path,
    resolve_extra_asset_dirs,
    validate_limit,
    validate_offset,
)
from favbrain.connectors import (
    CONNECTOR_ID_RE,
    ConnectorExecutionError,
    ConnectorSecurityError,
)
from favbrain.ingest import ingest_url, import_export
from favbrain.item_chat import (
    append_message_to_note,
    append_radar_message_to_note,
    create_item_session,
    create_radar_session,
    delete_item_session,
    get_item_chats_payload,
    get_radar_chats_payload,
    get_session_detail,
    list_item_sessions,
    list_radar_sessions,
    list_recent_chat_sessions,
    rename_item_session,
    send_chat_message,
    send_radar_chat_message,
)
from favbrain.layers import get_library_head, read_item_slice, recall_for_task
from favbrain.onboarding import mcp_config
from favbrain.patterns import list_patterns, load_pattern
from favbrain.plugins import discover_plugins, resolve_plugins_dir
from favbrain.push_actions import (
    get_action_badges_for_items,
    get_action_queue,
    get_item_actions,
    probe_single_item_action,
    run_action_item,
    scan_and_enqueue_library,
    update_action_status,
)
from favbrain.product_doc import load_product_doc
from favbrain.queue_manager import (
    cancel_queue_job,
    clear_recent_queue_jobs,
    get_queue_snapshot,
    prioritize_queue_job,
    retry_queue_jobs,
    track_queue_job,
)
from favbrain.radar import (
    clip_radar_video_to_favorites,
    get_radar_creator_profile,
    get_radar_overview,
    get_radar_video_detail,
    import_radar_payload,
    list_radar_creators,
    list_radar_deconstructions,
    list_radar_references,
    list_radar_videos,
    refresh_public_radar,
    update_radar_creator,
    update_radar_video_note,
    upsert_radar_creator,
)
from favbrain.security import (
    SSRFError,
    redact_error,
    safe_fetch_bytes,
    validate_no_symlink_chain,
    validate_public_url,
)
from favbrain.search import unified_search
from favbrain.storage import Storage
from favbrain.sync_engine import SyncEngine, SyncGuardError
from favbrain.usage_telemetry import MAX_BODY_BYTES as TELEMETRY_MAX_BODY_BYTES, UsageTelemetryRecorder

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_BODY_BYTES = 1 * 1024 * 1024  # 1 MiB JSON payload cap
MAX_COVER_BYTES = 5 * 1024 * 1024  # 5 MiB cap for cached cover images
COVER_NEG_CACHE_TTL_SEC = 600.0  # 10 min negative cache for unreachable/invalid cover URLs
COVER_NEG_CACHE_MAX = 2048
_COVER_NEG_LOCK = threading.Lock()
_COVER_NEG_CACHE: dict[tuple[str, int, str], float] = {}

COVER_EXT_MIME: dict[str, str] = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "gif": "image/gif",
}
_CROSS_FEED_PLATFORM_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_CROSS_FEED_ITEM_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_CROSS_FEED_SUBDIR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_CROSS_FEED_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.(?:jpg|jpeg|png|webp|gif)$", re.IGNORECASE)


def _read_cross_feed_asset(
    data_dir: Path,
    raw_tail: str,
    extra_dirs: Sequence[str | Path],
) -> tuple[HTTPStatus, bytes, str]:
    """Safely read a local compatibility asset at /api/cross-feed/asset/<platform>/<item_key>/...

    Searches data_dir/archive/{cross-feed,assets,keyframes} first, then validated read-only extra_dirs.
    Strictly blocks traversal, hidden segments, symlinks (full chain + O_NOFOLLOW), oversized files,
    and non-image payloads verified by magic bytes.
    """
    raw_parts = raw_tail.split("/")
    if not (3 <= len(raw_parts) <= 5) or any(not p for p in raw_parts):
        return HTTPStatus.BAD_REQUEST, b"Invalid asset path", ""
    segs = [urllib.parse.unquote(p) for p in raw_parts]
    if any(".." in s or "/" in s or "\\" in s or "\x00" in s or s.startswith(".") for s in segs):
        return HTTPStatus.BAD_REQUEST, b"Invalid asset path", ""
    if not _CROSS_FEED_PLATFORM_RE.fullmatch(segs[0]):
        return HTTPStatus.BAD_REQUEST, b"Invalid asset platform", ""
    if not _CROSS_FEED_ITEM_KEY_RE.fullmatch(segs[1]):
        return HTTPStatus.BAD_REQUEST, b"Invalid asset item key", ""
    for sub in segs[2:-1]:
        if not _CROSS_FEED_SUBDIR_RE.fullmatch(sub):
            return HTTPStatus.BAD_REQUEST, b"Invalid asset directory", ""
    if not _CROSS_FEED_FILENAME_RE.fullmatch(segs[-1]):
        return HTTPStatus.BAD_REQUEST, b"Invalid asset filename", ""

    roots: list[tuple[Path, bool]] = [
        (data_dir / "archive" / "cross-feed", False),
        (data_dir / "archive" / "assets", False),
        (data_dir / "archive" / "keyframes", False),
    ]
    for raw_extra in extra_dirs:
        roots.append((Path(raw_extra).expanduser(), True))

    o_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    expected_rel = Path(*segs)
    for root_cand, check_chain in roots:
        try:
            if check_chain:
                safe_root = validate_no_symlink_chain(root_cand, require_regular_file=False)
            else:
                if root_cand.is_symlink():
                    continue
                safe_root = root_cand
            if not safe_root.is_dir():
                continue
            cur = safe_root
            ok_walk = True
            for idx, seg in enumerate(segs):
                cur = cur / seg
                if cur.is_symlink():
                    ok_walk = False
                    break
                if idx < len(segs) - 1 and not cur.is_dir():
                    ok_walk = False
                    break
            if not ok_walk:
                continue
            resolved_root = safe_root.resolve()
            resolved_target = cur.resolve()
            if resolved_target.relative_to(resolved_root) != expected_rel:
                continue
            fd = os.open(os.fspath(cur), o_flags)
            try:
                st = os.fstat(fd)
                if not stat.S_ISREG(st.st_mode) or st.st_size <= 0 or st.st_size > MAX_COVER_BYTES:
                    continue
                chunks: list[bytes] = []
                total = 0
                while True:
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_COVER_BYTES:
                        chunks = []
                        break
                    chunks.append(chunk)
            finally:
                os.close(fd)
            if not chunks:
                continue
            raw_bytes = b"".join(chunks)
            ext = _detect_image_ext(raw_bytes)
            if ext not in COVER_EXT_MIME:
                continue
            return HTTPStatus.OK, raw_bytes, COVER_EXT_MIME[ext]
        except (OSError, ValueError, RuntimeError):
            continue

    return HTTPStatus.NOT_FOUND, b"Asset image not found", ""


def _detect_image_ext(data: bytes) -> str | None:
    """Detect supported raster image type strictly from magic bytes."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    return None


def _load_or_fetch_cached_cover(data_dir: Path, cache_stem: str, cover_url: str) -> tuple[bytes, str] | None:
    """Return cached cover bytes or fetch/validate/cache them atomically under archive/covers/."""
    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", str(cache_stem or "")).strip("_")[:64]
    if not safe_stem:
        return None
    covers_dir = data_dir / "archive" / "covers"
    if not covers_dir.is_symlink() and covers_dir.is_dir():
        for ext, mime in COVER_EXT_MIME.items():
            cached = covers_dir / f"{safe_stem}.{ext}"
            if cached.is_symlink() or not cached.is_file():
                continue
            try:
                size = cached.stat().st_size
                if 0 < size <= MAX_COVER_BYTES:
                    raw = cached.read_bytes()
                    if _detect_image_ext(raw) == ext:
                        return raw, mime
            except OSError:
                continue

    clean_url = (cover_url or "").strip()
    if not clean_url:
        return None

    url_sig = hashlib.sha256(clean_url.encode("utf-8", errors="replace")).hexdigest()[:16]
    neg_key = (os.path.realpath(os.fspath(data_dir)), safe_stem, url_sig)
    now_mono = time.monotonic()
    with _COVER_NEG_LOCK:
        exp = _COVER_NEG_CACHE.get(neg_key)
        if exp is not None:
            if now_mono < exp:
                return None
            _COVER_NEG_CACHE.pop(neg_key, None)

    def _mark_miss() -> None:
        with _COVER_NEG_LOCK:
            if len(_COVER_NEG_CACHE) >= COVER_NEG_CACHE_MAX:
                expired = [k for k, v in _COVER_NEG_CACHE.items() if now_mono >= v]
                for k in expired:
                    _COVER_NEG_CACHE.pop(k, None)
                if len(_COVER_NEG_CACHE) >= COVER_NEG_CACHE_MAX:
                    _COVER_NEG_CACHE.clear()
            _COVER_NEG_CACHE[neg_key] = time.monotonic() + COVER_NEG_CACHE_TTL_SEC

    try:
        validate_public_url(clean_url)
        fetched = safe_fetch_bytes(
            clean_url,
            timeout=10.0,
            max_bytes=MAX_COVER_BYTES,
            headers={"Accept": "image/avif,image/webp,image/png,image/jpeg,image/*;q=0.8"},
        )
    except Exception:
        _mark_miss()
        return None

    ext = _detect_image_ext(fetched.body)
    if not ext:
        _mark_miss()
        return None
    mime = COVER_EXT_MIME[ext]
    try:
        if covers_dir.is_symlink():
            return fetched.body, mime
        covers_dir.mkdir(parents=True, exist_ok=True)
        target = covers_dir / f"{safe_stem}.{ext}"
        if not target.is_symlink():
            fd, tmp_name = tempfile.mkstemp(prefix=f".cover_{safe_stem}_", suffix=".tmp", dir=str(covers_dir))
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(fetched.body)
                    handle.flush()
                try:
                    os.chmod(tmp_path, 0o600)
                except OSError:
                    pass
                os.replace(tmp_path, target)
            except Exception:
                tmp_path.unlink(missing_ok=True)
    except OSError:
        pass
    return fetched.body, mime


def _load_or_fetch_cover(data_dir: Path, item_id: int, cover_url: str) -> tuple[bytes, str] | None:
    return _load_or_fetch_cached_cover(data_dir, str(int(item_id)), cover_url)


def _load_or_fetch_radar_cover(data_dir: Path, video_key: str, cover_url: str) -> tuple[bytes, str] | None:
    digest = hashlib.sha256(str(video_key or "").encode("utf-8", errors="replace")).hexdigest()[:16]
    return _load_or_fetch_cached_cover(data_dir, f"radar-{digest}", cover_url)
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
LOOPBACK_CLIENTS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
STATIC_CONTENT_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


VALID_PREF_VALUES: dict[str, tuple[str, ...]] = {
    "lang": ("zh", "en"),
    "theme": ("light", "dark"),
}
VALID_PANE_SIZE_BOUNDS: dict[str, tuple[float, float]] = {
    "sidebar": (180.0, 360.0),
    "drawer": (560.0, 2400.0),
    "readerRight": (230.0, 680.0),
    "noteHeight": (72.0, 460.0),
    "chatHeight": (120.0, 680.0),
    "lodHead": (34.0, 68.0),
    "lodSplit": (32.0, 68.0),
    "lodSliceHeight": (180.0, 760.0),
    "promptList": (150.0, 300.0),
}
VALID_PREF_KEYS: set[str] = set(VALID_PREF_VALUES) | {"pane_sizes"}
_PREF_LOCKS_GUARD = threading.Lock()
_PREF_LOCKS: dict[str, threading.Lock] = {}


def _sanitize_pane_sizes(raw: Any, *, strict: bool = False) -> dict[str, float]:
    """Validate and clamp resizable pane dimensions (px or %)."""
    if not isinstance(raw, dict):
        if strict:
            raise ValueError("pane_sizes must be an object")
        return {}
    cleaned: dict[str, float] = {}
    for key, val in raw.items():
        if key not in VALID_PANE_SIZE_BOUNDS:
            if strict:
                raise ValueError(f"Unknown pane_sizes key: {key}")
            continue
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            if strict:
                raise ValueError(f"Invalid numeric value for pane_sizes.{key}")
            continue
        fval = float(val)
        if not (fval == fval) or fval in (float("inf"), float("-inf")):
            if strict:
                raise ValueError(f"Non-finite value for pane_sizes.{key}")
            continue
        lo, hi = VALID_PANE_SIZE_BOUNDS[key]
        clamped = max(lo, min(hi, fval))
        cleaned[key] = round(clamped, 1) if key in ("lodHead", "lodSplit") else float(round(clamped))
    return cleaned


def _pref_lock(data_dir: Path) -> threading.Lock:
    key = os.path.realpath(os.fspath(data_dir))
    with _PREF_LOCKS_GUARD:
        lock = _PREF_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _PREF_LOCKS[key] = lock
        return lock


def _read_preferences_unlocked(data_dir: Path) -> dict[str, Any]:
    path = data_dir / "preferences.json"
    if path.is_symlink() or not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    result: dict[str, Any] = {
        key: raw[key]
        for key, allowed in VALID_PREF_VALUES.items()
        if isinstance(raw.get(key), str) and raw[key] in allowed
    }
    if isinstance(raw.get("pane_sizes"), dict):
        pane_sizes = _sanitize_pane_sizes(raw["pane_sizes"], strict=False)
        if pane_sizes:
            result["pane_sizes"] = pane_sizes
    return result


def _read_preferences(data_dir: Path) -> dict[str, Any]:
    with _pref_lock(data_dir):
        return _read_preferences_unlocked(data_dir)


def _write_preferences(data_dir: Path, updates: dict[str, Any]) -> dict[str, Any]:
    if not updates or set(updates) - VALID_PREF_KEYS:
        raise ValueError("Unknown or missing preference field")
    sanitized: dict[str, Any] = {}
    for key, value in updates.items():
        if key == "pane_sizes":
            sanitized["pane_sizes"] = _sanitize_pane_sizes(value, strict=True)
        elif not isinstance(value, str) or value not in VALID_PREF_VALUES[key]:
            raise ValueError(f"Invalid value for {key}")
        else:
            sanitized[key] = value
    with _pref_lock(data_dir):
        merged = _read_preferences_unlocked(data_dir)
        for key, value in sanitized.items():
            if key == "pane_sizes" and not value:
                merged.pop("pane_sizes", None)
            else:
                merged[key] = value
        data_dir.mkdir(parents=True, exist_ok=True)
        target = data_dir / "preferences.json"
        if target.is_symlink():
            raise ValueError("Preferences file cannot be a symlink")
        payload = json.dumps(merged, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(prefix=".prefs_", suffix=".tmp", dir=str(data_dir))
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
        return merged


def _render_index_html(html_bytes: bytes, base_path: str) -> bytes:
    """Inject validated base-path meta tag and prefix static asset URLs in index.html."""
    clean_prefix = normalize_base_path(base_path)
    text = html_bytes.decode("utf-8")
    meta_tag = f'<meta name="iclip-base-path" content="{clean_prefix}">'
    if re.search(r'<meta\s+name="iclip-base-path"\s+content="[^"]*"\s*/?>', text):
        text = re.sub(
            r'<meta\s+name="iclip-base-path"\s+content="[^"]*"\s*/?>',
            meta_tag,
            text,
            count=1,
        )
    elif '<meta charset="utf-8">' in text:
        text = text.replace('<meta charset="utf-8">', f'<meta charset="utf-8">\n  {meta_tag}', 1)
    else:
        text = text.replace("<head>", f"<head>\n  {meta_tag}", 1)
    if clean_prefix:
        text = text.replace('href="/static/', f'href="{clean_prefix}/static/')
        text = text.replace('src="/static/', f'src="{clean_prefix}/static/')
        text = text.replace('href="/manifest', f'href="{clean_prefix}/manifest')
        text = text.replace('href="/favicon', f'href="{clean_prefix}/favicon')
        text = text.replace('href="/apple-touch-icon', f'href="{clean_prefix}/apple-touch-icon')
    return text.encode("utf-8")


def create_server(
    storage: Storage,
    *,
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    provider_name: str | None = None,
    workspace_meta: dict[str, Any] | None = None,
    connectors_dir: Path | None = None,
    plugins_dir: Path | None = None,
    sync_engine: SyncEngine | None = None,
    start_sync_scheduler: bool = False,
    base_path: str = "",
    extra_asset_dirs: Sequence[str | Path] | None = None,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer instance without blocking."""
    configured_base_path = normalize_base_path(base_path)
    explicit_extra_asset_dirs: tuple[Path, ...] | None = (
        tuple(Path(p).expanduser() for p in extra_asset_dirs)
        if extra_asset_dirs is not None
        else None
    )
    meta = dict(workspace_meta or {})
    engine = sync_engine if sync_engine is not None else SyncEngine(storage, connectors_dir=connectors_dir)
    telemetry = UsageTelemetryRecorder(storage.config.data_dir, read_only=bool(storage.read_only))

    def _load_plugins():
        resolved_dir = resolve_plugins_dir(plugins_dir, data_dir=storage.config.data_dir)
        return discover_plugins(resolved_dir)

    class ClipBrainHTTPServer(ThreadingHTTPServer):
        sync_stop_clean: bool = True
        base_path: str = configured_base_path
        auto_sync_enabled: bool = bool(start_sync_scheduler)

        def server_close(self) -> None:
            try:
                stop_ok = bool(engine.stop())
                self.sync_stop_clean = stop_ok
                if not stop_ok:
                    print(
                        "[clipbrain] Warning: sync engine did not stop cleanly before server close.",
                        file=sys.stderr,
                    )
            finally:
                super().server_close()

    class WorkbenchHandler(BaseHTTPRequestHandler):
        server_version = f"clipbrain/{__version__}"

        def _is_loopback_client(self) -> bool:
            client_ip = (self.client_address[0] or "").strip() if self.client_address else ""
            return client_ip in LOOPBACK_CLIENTS

        def _resolve_request_route(self) -> tuple[str, str, str, bool] | None:
            """Resolve (effective_base_path, routed_path, raw_query, needs_trailing_slash_redirect).

            Priority: explicit `--base-path` > validated loopback `X-Forwarded-Prefix` > ''.
            Rejects malformed/duplicate `X-Forwarded-Prefix` with HTTP 400.
            Supports both prefix-preserving (`/iclip/api/...`) and stripped (`/api/...`) proxy forwarding.
            """
            raw_hdrs = self.headers.get_all("X-Forwarded-Prefix", [])
            forwarded_prefix = ""
            if raw_hdrs:
                if len(raw_hdrs) != 1:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid X-Forwarded-Prefix"})
                    return None
                try:
                    forwarded_prefix = normalize_base_path(raw_hdrs[0])
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid X-Forwarded-Prefix"})
                    return None

            if configured_base_path:
                effective_prefix = configured_base_path
            elif forwarded_prefix and self._is_loopback_client():
                effective_prefix = forwarded_prefix
            else:
                effective_prefix = ""

            parsed = urllib.parse.urlparse(self.path)
            raw_path = parsed.path
            raw_query = parsed.query

            if effective_prefix:
                if raw_path == effective_prefix:
                    return effective_prefix, "/", raw_query, True
                if raw_path.startswith(effective_prefix + "/"):
                    routed_path = raw_path[len(effective_prefix):] or "/"
                    return effective_prefix, routed_path, raw_query, False

            return effective_prefix, raw_path, raw_query, False

        def _send_redirect(self, location: str, status: int = HTTPStatus.FOUND) -> None:
            self.send_response(status)
            self._send_security_headers()
            self.send_header("Location", location)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def parse_request(self) -> bool:
            # Guard every method before dispatch, including static files and unknown verbs.
            if not super().parse_request():
                return False
            hosts = self.headers.get_all("Host", [])
            allowed = LOCAL_HOSTS | {f"{name}:{self.server.server_port}" for name in LOCAL_HOSTS}
            if len(hosts) != 1 or hosts[0].lower() not in allowed:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid local Host"})
                return False
            return True

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            # Keep server stdout quiet in tests; errors still surface via HTTP status
            return

        def _send_security_headers(self, *, is_html: bool = False) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            if is_html:
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'",
                )

        def _send_json(self, status: int, payload: Any, *, cache_control: str = "no-store") -> None:
            try:
                body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            except ValueError:
                status = HTTPStatus.INTERNAL_SERVER_ERROR
                cache_control = "no-store"
                body = json.dumps(
                    {"error": "Internal response serialization error"},
                    ensure_ascii=False,
                    allow_nan=False,
                ).encode("utf-8")
            self.send_response(status)
            self._send_security_headers()
            self.send_header("Cache-Control", cache_control)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _send_static(self, rel_path: str, *, base_path: str = "") -> None:
            target = (WEB_DIR / rel_path).resolve()
            try:
                target.relative_to(WEB_DIR.resolve())
            except ValueError:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden path"})
                return
            if not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return
            body = target.read_bytes()
            is_html = target.suffix.lower() == ".html"
            if is_html and rel_path == "index.html":
                body = _render_index_html(body, base_path)
            ctype = STATIC_CONTENT_TYPES.get(target.suffix.lower())
            if not ctype:
                guessed, _ = mimetypes.guess_type(str(target))
                ctype = guessed or "application/octet-stream"
                if ctype.startswith(("text/", "application/javascript")):
                    ctype = f"{ctype}; charset=utf-8"
            self.send_response(HTTPStatus.OK)
            self._send_security_headers(is_html=is_html)
            if is_html:
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Vary", "X-Forwarded-Prefix")
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _read_json_body(self, routed_path: str | None = None) -> dict[str, Any]:
            length_str = self.headers.get("Content-Length", "0")
            try:
                length = int(length_str)
            except ValueError:
                raise ValueError("Invalid Content-Length header")
            req_path = routed_path if routed_path is not None else urllib.parse.urlsplit(self.path).path
            upload = req_path == "/api/import"
            radar_import = req_path == "/api/radar/import"
            is_telemetry = req_path in ("/api/telemetry/page-view", "/api/telemetry/event")
            if upload:
                cap = exports.MAX_TOTAL * 4 // 3 + 4096
            elif radar_import:
                cap = 16 * 1024 * 1024
            elif is_telemetry:
                cap = TELEMETRY_MAX_BODY_BYTES
            else:
                cap = MAX_BODY_BYTES
            if length < 0 or length > cap:
                raise ValueError(f"Request body exceeds {cap} byte limit")
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object")
            return data

        def _check_csrf(self) -> bool:
            origins = self.headers.get_all("Origin", [])
            expected = f"http://{self.headers['Host']}".lower()
            if (self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site")
                    or (origins and (len(origins) != 1 or origins[0].lower() != expected))):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Cross-origin mutation blocked"})
                return False
            if self.command in ("POST", "PATCH") and (
                len(self.headers.get_all("Content-Type", [])) != 1 or self.headers.get_content_type() != "application/json"
            ):
                self._send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected application/json"})
                return False
            return True

        def do_HEAD(self) -> None:  # noqa: N802
            self.do_GET()

        def do_GET(self) -> None:  # noqa: N802
            resolved = self._resolve_request_route()
            if resolved is None:
                return
            effective_base_path, path, raw_query, needs_redirect = resolved
            if needs_redirect:
                target_loc = f"{effective_base_path}/" + (f"?{raw_query}" if raw_query else "")
                self._send_redirect(target_loc)
                return
            qs = urllib.parse.parse_qs(raw_query)

            if path == "/" or path == "/index.html":
                self._send_static("index.html", base_path=effective_base_path)
                return
            if path.startswith("/static/"):
                self._send_static(path[len("/static/"):])
                return

            if path.startswith("/api/") and not self._check_csrf():
                return
            try:
                if path == "/api/mcp-config":
                    # Only the explicit copy action needs an executable path and full library location.
                    self._send_json(HTTPStatus.OK, {"mcp": mcp_config(storage.config, "claude", allow_write=False)})
                    return
                if path == "/api/plugins":
                    self._send_json(HTTPStatus.OK, _load_plugins().to_payload())
                    return
                if path in ("/api/workspace", "/api/bootstrap"):
                    plugin_payload = _load_plugins().to_payload()
                    payload = {
                        "home": str(storage.config.data_dir),
                        "app_name": "ClipBrain",
                        "brand_subtitle": "(formerly FavBrain)",
                        "brand_full": "ClipBrain",
                        "version": __version__,
                        "desktop_mode": False,
                        "base_path": effective_base_path,
                        "auto_sync_enabled": bool(start_sync_scheduler),
                        "preferences": _read_preferences(storage.config.data_dir),
                        "enabled_plugins": plugin_payload["enabled_plugins"],
                        "enabled_capabilities": plugin_payload["enabled_capabilities"],
                        "plugins_dir_exists": plugin_payload["plugins_dir_exists"],
                    }
                    payload.update(meta)
                    if path == "/api/bootstrap":
                        payload["plugins"] = plugin_payload
                    self._send_json(HTTPStatus.OK, payload)
                    return
                if path == "/api/preferences":
                    self._send_json(HTTPStatus.OK, {"preferences": _read_preferences(storage.config.data_dir)})
                    return
                if path in ("/api/sync/status", "/api/sync/connectors"):
                    self._send_json(HTTPStatus.OK, engine.get_status())
                    return
                if path == "/api/overview":
                    overview = storage.get_overview()
                    overview["ai_ready"] = is_ai_ready(storage)
                    self._send_json(HTTPStatus.OK, overview)
                    return

                if path == "/api/layers/head":
                    self._send_json(HTTPStatus.OK, get_library_head(storage))
                    return

                if path == "/api/product-doc":
                    try:
                        doc_payload = load_product_doc()
                    except Exception:
                        self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Product documentation unavailable"})
                        return
                    self._send_json(HTTPStatus.OK, doc_payload)
                    return

                if path == "/api/radar/overview":
                    self._send_json(HTTPStatus.OK, get_radar_overview(storage))
                    return

                if path == "/api/radar/creators":
                    plat = (qs.get("platform") or [""])[0].strip() or None
                    q = (qs.get("q") or [""])[0].strip() or None
                    pinned_only = (qs.get("pinned_only") or ["0"])[0].lower() in ("1", "true", "yes")
                    status_param = (qs.get("status") or [""])[0].strip() or None
                    active_raw = (qs.get("active_only") or ["1"])[0].lower()
                    active_only = active_raw not in ("0", "false", "no")
                    search_all_status = (qs.get("search_all_status") or ["0"])[0].lower() in ("1", "true", "yes")
                    watch_group = (qs.get("watch_group") or [""])[0].strip() or None
                    sort_by = (qs.get("sort") or ["fans"])[0].strip() or "fans"
                    limit = validate_limit((qs.get("limit") or [None])[0], default=100, minimum=1, maximum=500)
                    offset = validate_offset((qs.get("offset") or [None])[0], default=0)
                    self._send_json(
                        HTTPStatus.OK,
                        list_radar_creators(
                            storage,
                            platform=plat,
                            query=q,
                            pinned_only=pinned_only,
                            watch_group=watch_group,
                            active_only=active_only,
                            status=status_param,
                            search_all_status=search_all_status,
                            sort=sort_by,
                            limit=limit,
                            offset=offset,
                        ),
                    )
                    return

                m_radar_creator_detail = re.fullmatch(r"/api/radar/creators/([^/]+)", path)
                if m_radar_creator_detail:
                    ck = urllib.parse.unquote(m_radar_creator_detail.group(1)).strip()
                    self._send_json(HTTPStatus.OK, get_radar_creator_profile(storage, ck))
                    return

                if path == "/api/radar/videos":
                    plat = (qs.get("platform") or [""])[0].strip() or None
                    ck = (qs.get("creator_key") or [""])[0].strip() or None
                    viral_only = (qs.get("viral_only") or ["0"])[0].lower() in ("1", "true", "yes")
                    has_body = (qs.get("has_body") or ["0"])[0].lower() in ("1", "true", "yes")
                    legacy_fav_only = (qs.get("legacy_fav_only") or ["0"])[0].lower() in ("1", "true", "yes")
                    days = (qs.get("days") or qs.get("time_range") or [""])[0].strip() or None
                    q = (qs.get("q") or [""])[0].strip() or None
                    sort_by = (qs.get("sort") or ["score"])[0].strip() or "score"
                    limit = validate_limit((qs.get("limit") or [None])[0], default=50, minimum=1, maximum=200)
                    offset = validate_offset((qs.get("offset") or [None])[0], default=0)
                    self._send_json(
                        HTTPStatus.OK,
                        list_radar_videos(
                            storage,
                            platform=plat,
                            creator_key=ck,
                            viral_only=viral_only,
                            has_body=has_body,
                            legacy_fav_only=legacy_fav_only,
                            days=days,
                            query=q,
                            sort=sort_by,
                            limit=limit,
                            offset=offset,
                        ),
                    )
                    return

                m_radar_cover = re.fullmatch(r"/api/radar/videos/([^/]+)/cover", path)
                if m_radar_cover:
                    vkey = urllib.parse.unquote(m_radar_cover.group(1)).strip()
                    detail = get_radar_video_detail(storage, vkey)
                    video = detail.get("video") or {}
                    fav_item = detail.get("favorite_item") or {}
                    fav_id = fav_item.get("id") if (fav_item and not fav_item.get("deleted_at")) else None
                    cover_url = str(video.get("cover_url") or fav_item.get("cover_url") or "").strip()
                    if not cover_url:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Cover not found"}, cache_control="public, max-age=300")
                        return
                    result = (
                        _load_or_fetch_cover(storage.config.data_dir, int(fav_id), cover_url)
                        if fav_id
                        else _load_or_fetch_radar_cover(storage.config.data_dir, str(video.get("video_key") or vkey), cover_url)
                    )
                    if not result:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Cover unavailable"}, cache_control="public, max-age=300")
                        return
                    raw_img, mime = result
                    self.send_response(HTTPStatus.OK)
                    self._send_security_headers()
                    self.send_header("Cache-Control", "private, max-age=86400")
                    self.send_header("Content-Type", mime)
                    self.send_header("Content-Length", str(len(raw_img)))
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(raw_img)
                    return

                m_radar_chats = re.fullmatch(r"/api/radar/videos/([^/]+)/chats", path)
                if m_radar_chats:
                    vkey = urllib.parse.unquote(m_radar_chats.group(1)).strip()
                    sid_raw = (qs.get("session_id") or [""])[0].strip()
                    sid_val: int | None = None
                    if sid_raw:
                        if not sid_raw.isdigit() or int(sid_raw) <= 0:
                            raise ValueError("session_id must be a positive integer")
                        sid_val = int(sid_raw)
                    self._send_json(HTTPStatus.OK, get_radar_chats_payload(storage, vkey, session_id=sid_val))
                    return

                m_radar_video_detail = re.fullmatch(r"/api/radar/videos/([^/]+)", path)
                if m_radar_video_detail:
                    vkey = urllib.parse.unquote(m_radar_video_detail.group(1)).strip()
                    self._send_json(HTTPStatus.OK, get_radar_video_detail(storage, vkey))
                    return

                if path == "/api/radar/deconstructions":
                    plat = (qs.get("platform") or [""])[0].strip() or None
                    vk = (qs.get("video_key") or [""])[0].strip() or None
                    q = (qs.get("q") or [""])[0].strip() or None
                    limit = validate_limit((qs.get("limit") or [None])[0], default=50, minimum=1, maximum=200)
                    offset = validate_offset((qs.get("offset") or [None])[0], default=0)
                    self._send_json(
                        HTTPStatus.OK,
                        list_radar_deconstructions(
                            storage,
                            platform=plat,
                            video_key=vk,
                            query=q,
                            limit=limit,
                            offset=offset,
                        ),
                    )
                    return

                if path == "/api/radar/references":
                    plat = (qs.get("platform") or [""])[0].strip() or None
                    linked_only = (qs.get("linked_only") or ["0"])[0].lower() in ("1", "true", "yes")
                    q = (qs.get("q") or [""])[0].strip() or None
                    limit = validate_limit((qs.get("limit") or [None])[0], default=50, minimum=1, maximum=200)
                    offset = validate_offset((qs.get("offset") or [None])[0], default=0)
                    self._send_json(
                        HTTPStatus.OK,
                        list_radar_references(
                            storage,
                            platform=plat,
                            linked_only=linked_only,
                            query=q,
                            limit=limit,
                            offset=offset,
                        ),
                    )
                    return

                if path == "/api/actions":
                    status_f = (qs.get("status") or ["active"])[0]
                    kind_f = (qs.get("kind") or [""])[0].strip() or None
                    limit = validate_limit((qs.get("limit") or [None])[0], default=20, minimum=1, maximum=100)
                    self._send_json(
                        HTTPStatus.OK,
                        get_action_queue(storage, status=status_f, kind=kind_f, limit=limit),
                    )
                    return

                if path == "/api/layers/recall":
                    topic = (qs.get("topic") or qs.get("q") or [""])[0]
                    goal = (qs.get("goal") or ["research"])[0]
                    limit = validate_limit((qs.get("limit") or [None])[0], default=8, minimum=1, maximum=50)
                    offset = validate_offset((qs.get("offset") or [None])[0], default=0)
                    platform = (qs.get("platform") or [""])[0].strip() or None
                    folder_id_raw = (qs.get("folder_id") or [""])[0].strip()
                    folder_id = folder_id_raw if folder_id_raw != "" else None
                    self._send_json(
                        HTTPStatus.OK,
                        recall_for_task(
                            storage,
                            topic=topic,
                            goal=goal,
                            limit=limit,
                            offset=offset,
                            platform=platform,
                            folder_id=folder_id,
                        ),
                    )
                    return

                m_slice = re.fullmatch(r"/api/layers/items/(\d+)/slice", path)
                if m_slice:
                    item_id = int(m_slice.group(1))
                    view = (qs.get("view") or ["outline"])[0]
                    ls_raw = (qs.get("line_start") or [""])[0].strip()
                    le_raw = (qs.get("line_end") or [""])[0].strip()
                    if ls_raw:
                        if not ls_raw.isdigit() or int(ls_raw) < 1:
                            raise ValueError("line_start must be an integer >= 1")
                        line_start = int(ls_raw)
                    else:
                        line_start = 1
                    if le_raw:
                        if not le_raw.isdigit() or int(le_raw) < 1:
                            raise ValueError("line_end must be an integer >= 1")
                        line_end: int | None = int(le_raw)
                    else:
                        line_end = None
                    try:
                        payload = read_item_slice(
                            storage,
                            item_id,
                            view=view,
                            line_start=line_start,
                            line_end=line_end,
                        )
                    except LookupError as exc:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": redact_error(exc)})
                        return
                    self._send_json(HTTPStatus.OK, payload)
                    return

                if path == "/api/ai/config":
                    self._send_json(HTTPStatus.OK, get_ai_config_payload(storage))
                    return

                if path == "/api/ai/prompts":
                    reg = _load_plugins()
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "prompts": list_ai_prompts(
                                storage,
                                plugin_prompt_defaults=reg.prompt_defaults,
                                plugin_prompt_sources=reg.prompt_sources,
                                enabled_capabilities=reg.enabled_capabilities,
                            ),
                            "enabled_capabilities": reg.enabled_capabilities,
                        },
                    )
                    return

                if path == "/api/folders":
                    platform = (qs.get("platform") or [""])[0].strip().lower() or None
                    if platform == "all":
                        platform = None
                    folders_list = storage.list_folders(platform=platform)
                    resp_folders: dict[str, Any] = {"folders": folders_list}
                    if platform:
                        resp_folders["platform"] = platform
                        resp_folders["unfiled"] = storage.count_items(platform=platform, folder_id=0)
                    self._send_json(HTTPStatus.OK, resp_folders)
                    return

                if path == "/api/patterns":
                    patterns = [p.to_dict() for p in list_patterns(storage.config.patterns_dir)]
                    self._send_json(HTTPStatus.OK, {"patterns": patterns})
                    return

                if path == "/api/queue":
                    limit = validate_limit((qs.get("limit") or [None])[0], default=50, minimum=1, maximum=200)
                    self._send_json(HTTPStatus.OK, get_queue_snapshot(storage, limit=limit))
                    return

                if path in ("/api/items", "/api/creators"):
                    platform = (qs.get("platform") or [""])[0] or None
                    folder_id_str = (qs.get("folder_id") or [""])[0].strip()
                    folder_slug = (qs.get("folder_slug") or [""])[0].strip() or None
                    folder_alias = (qs.get("folder") or [""])[0].strip()
                    if folder_alias and not folder_id_str and not folder_slug:
                        if folder_alias.isdigit():
                            folder_id_str = folder_alias
                        else:
                            folder_slug = folder_alias
                    if folder_id_str and not folder_id_str.isdigit():
                        raise ValueError("folder_id must be a positive integer")
                    folder_id = int(folder_id_str) if folder_id_str else None
                    unread_only = (qs.get("unread") or ["0"])[0].lower() in ("1", "true", "yes")
                    has_skill = (qs.get("has_skill") or ["0"])[0].lower() in ("1", "true", "yes")
                    status = (qs.get("status") or [""])[0] or None
                    classified = (qs.get("classified") or [""])[0].strip() or None
                    teardown = (qs.get("teardown") or [""])[0].strip() or None
                    x_type = (qs.get("x_type") or [""])[0].strip() or None
                    q = (qs.get("q") or [""])[0] or None
                    author_param = qs.get("author", [None])[0]
                    if author_param is None:
                        author_param = qs.get("creator", [None])[0]
                    limit = validate_limit((qs.get("limit") or [None])[0], default=24, minimum=1, maximum=200)
                    offset = validate_offset((qs.get("offset") or [None])[0], default=0)
                    filters = dict(
                        platform=platform,
                        folder_id=folder_id,
                        folder_slug=folder_slug,
                        unread_only=unread_only,
                        has_skill=has_skill,
                        status=status,
                        classified=classified,
                        teardown=teardown,
                        x_type=x_type,
                        query=q,
                    )
                    filters.update(
                        deleted=path == "/api/items" and qs.get("deleted", [""])[0] in ("1", "true"),
                        author=author_param,
                        stage=qs.get("stage", [None])[0],
                    )
                    if path == "/api/creators":
                        self._send_json(HTTPStatus.OK, {"creators": storage.list_creators(**filters)})
                        return
                    total = storage.count_items(**filters)
                    items = storage.list_items(
                        **filters, sort=qs.get("sort", ["updated"])[0],
                        limit=limit,
                        offset=offset,
                    )
                    action_badges = get_action_badges_for_items(
                        storage,
                        [int(it["id"]) for it in items if it.get("id") is not None],
                    )
                    for it in items:
                        it["action_badge"] = action_badges.get(int(it["id"])) if it.get("id") is not None else None
                    resp_payload: dict[str, Any] = {
                        "items": items,
                        "count": len(items),
                        "total": total,
                        "limit": limit,
                        "offset": offset,
                        "has_more": (offset + len(items)) < total,
                    }
                    if platform == "x" or x_type:
                        x_count_filters = {k: v for k, v in filters.items() if k not in ("platform", "x_type")}
                        resp_payload["x_type_counts"] = storage.count_x_types(**x_count_filters)
                    self._send_json(HTTPStatus.OK, resp_payload)
                    return

                m_creator_works = re.fullmatch(r"/api/creators/([^/]+)/works", path)
                if m_creator_works:
                    creator_name = urllib.parse.unquote(m_creator_works.group(1)).strip()
                    platform = (qs.get("platform") or [""])[0].strip() or None
                    sort_by = (qs.get("sort") or ["newest"])[0].strip() or "newest"
                    limit = validate_limit((qs.get("limit") or [None])[0], default=30, minimum=1, maximum=100)
                    self._send_json(
                        HTTPStatus.OK,
                        storage.list_creator_works(creator_name, platform=platform, limit=limit, sort=sort_by),
                    )
                    return

                m_kf = re.fullmatch(r"/api/assets/keyframes/(.+)", path)
                if m_kf:
                    raw_tail = m_kf.group(1)
                    raw_parts = raw_tail.split("/")
                    if len(raw_parts) not in (1, 2) or any(not p for p in raw_parts):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid keyframe path"})
                        return
                    segs = [urllib.parse.unquote(p) for p in raw_parts]
                    if any(".." in s or "/" in s or "\\" in s or "\x00" in s for s in segs):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid keyframe path"})
                        return
                    if len(segs) == 2:
                        subdir_name, file_name = segs
                        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", subdir_name):
                            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid keyframe directory"})
                            return
                    else:
                        subdir_name, file_name = None, segs[0]
                    if not re.fullmatch(
                        r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.(?:jpg|jpeg|png|webp)",
                        file_name,
                        re.IGNORECASE,
                    ):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid keyframe filename"})
                        return
                    kf_dir = storage.config.data_dir / "archive" / "keyframes"
                    if kf_dir.is_symlink() or not kf_dir.is_dir():
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Keyframe image not found"})
                        return
                    if subdir_name is not None:
                        sub_dir = kf_dir / subdir_name
                        if sub_dir.is_symlink() or not sub_dir.is_dir():
                            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Keyframe image not found"})
                            return
                        target = sub_dir / file_name
                    else:
                        target = kf_dir / file_name
                    try:
                        resolved_target = target.resolve()
                        resolved_dir = kf_dir.resolve()
                        resolved_target.relative_to(resolved_dir)
                    except (OSError, ValueError):
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Keyframe image not found"})
                        return
                    expected_parent_ok = (
                        resolved_target.parent == resolved_dir
                        if subdir_name is None
                        else (resolved_target.parent.parent == resolved_dir and resolved_target.parent.name == subdir_name)
                    )
                    if target.is_symlink() or not target.is_file() or not expected_parent_ok:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Keyframe image not found"})
                        return
                    try:
                        size = target.stat().st_size
                        if size <= 0 or size > MAX_COVER_BYTES:
                            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Keyframe image invalid"})
                            return
                        raw_kf = target.read_bytes()
                    except OSError:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Keyframe image unreadable"})
                        return
                    ext = _detect_image_ext(raw_kf)
                    if ext not in ("jpg", "png", "webp"):
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unsupported keyframe format"})
                        return
                    self.send_response(HTTPStatus.OK)
                    self._send_security_headers()
                    self.send_header("Cache-Control", "private, max-age=86400")
                    self.send_header("Content-Type", COVER_EXT_MIME[ext])
                    self.send_header("Content-Length", str(len(raw_kf)))
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(raw_kf)
                    return

                m_cf = re.fullmatch(r"/api/cross-feed/asset/(.+)", path)
                if m_cf:
                    asset_roots = (
                        explicit_extra_asset_dirs
                        if explicit_extra_asset_dirs is not None
                        else resolve_extra_asset_dirs()
                    )
                    cf_status, cf_payload, cf_mime = _read_cross_feed_asset(
                        storage.config.data_dir,
                        m_cf.group(1),
                        asset_roots,
                    )
                    if cf_status != HTTPStatus.OK:
                        self._send_json(cf_status, {"error": cf_payload.decode("utf-8", errors="replace")})
                        return
                    self.send_response(HTTPStatus.OK)
                    self._send_security_headers()
                    self.send_header("Cache-Control", "private, max-age=86400")
                    self.send_header("Content-Type", cf_mime)
                    self.send_header("Content-Length", str(len(cf_payload)))
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(cf_payload)
                    return

                m_sb_img = re.fullmatch(r"/api/items/(\d+)/storyboard\.(?:jpg|jpeg|png|webp|gif)", path)
                if m_sb_img:
                    item_id = int(m_sb_img.group(1))
                    covers_dir = storage.config.data_dir / "archive" / "covers"
                    found_img: tuple[bytes, str] | None = None
                    if not covers_dir.is_symlink() and covers_dir.is_dir():
                        for ext, mime in COVER_EXT_MIME.items():
                            cand = covers_dir / f"sb-{item_id}.{ext}"
                            if cand.is_symlink() or not cand.is_file():
                                continue
                            try:
                                if 0 < cand.stat().st_size <= MAX_COVER_BYTES:
                                    raw_sb = cand.read_bytes()
                                    if _detect_image_ext(raw_sb) == ext:
                                        found_img = (raw_sb, mime)
                                        break
                            except OSError:
                                continue
                    if not found_img:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Storyboard image not found"}, cache_control="public, max-age=300")
                        return
                    raw_sb, mime_sb = found_img
                    self.send_response(HTTPStatus.OK)
                    self._send_security_headers()
                    self.send_header("Cache-Control", "private, max-age=86400")
                    self.send_header("Content-Type", mime_sb)
                    self.send_header("Content-Length", str(len(raw_sb)))
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(raw_sb)
                    return

                m_cover = re.fullmatch(r"/api/items/(\d+)/cover", path)
                if m_cover:
                    item_id = int(m_cover.group(1))
                    item = storage.get_item(item_id, include_transcript=False)
                    cover_url = str((item or {}).get("cover_url") or "").strip()
                    if not item or not cover_url:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Cover not found"}, cache_control="public, max-age=300")
                        return
                    result = _load_or_fetch_cover(storage.config.data_dir, item_id, cover_url)
                    if not result:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Cover unavailable"}, cache_control="public, max-age=300")
                        return
                    raw_img, mime = result
                    self.send_response(HTTPStatus.OK)
                    self._send_security_headers()
                    self.send_header("Cache-Control", "private, max-age=86400")
                    self.send_header("Content-Type", mime)
                    self.send_header("Content-Length", str(len(raw_img)))
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(raw_img)
                    return

                m_item_chats = re.fullmatch(r"/api/items/(\d+)/chats", path)
                if m_item_chats:
                    item_id = int(m_item_chats.group(1))
                    sid_raw = (qs.get("session_id") or [""])[0].strip()
                    sid_val: int | None = None
                    if sid_raw:
                        if not sid_raw.isdigit() or int(sid_raw) <= 0:
                            raise ValueError("session_id must be a positive integer")
                        sid_val = int(sid_raw)
                    self._send_json(HTTPStatus.OK, get_item_chats_payload(storage, item_id, session_id=sid_val))
                    return

                if path == "/api/chats/recent":
                    limit = validate_limit((qs.get("limit") or [None])[0], default=30, minimum=1, maximum=100)
                    q = (qs.get("q") or [""])[0].strip()
                    sessions = list_recent_chat_sessions(storage, limit=limit, query=q)
                    self._send_json(HTTPStatus.OK, {"sessions": sessions, "count": len(sessions)})
                    return

                m_chat_detail = re.fullmatch(r"/api/chats/(\d+)", path)
                if m_chat_detail:
                    sid = int(m_chat_detail.group(1))
                    limit = validate_limit((qs.get("limit") or [None])[0], default=200, minimum=1, maximum=500)
                    self._send_json(HTTPStatus.OK, get_session_detail(storage, sid, limit=limit))
                    return

                m_item = re.fullmatch(r"/api/items/(\d+)", path)
                if m_item:
                    item_id = int(m_item.group(1))
                    item = storage.get_item(item_id, include_transcript=True)
                    if not item:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Item not found"})
                        return
                    skill = storage.get_skill_by_item(item_id)
                    item["skill"] = skill
                    item["actions"] = get_item_actions(storage, item_id, include_dismissed=False)
                    item["action_badge"] = get_action_badges_for_items(storage, [item_id]).get(item_id)
                    self._send_json(HTTPStatus.OK, {"item": item})
                    return

                if path == "/api/skills":
                    q = (qs.get("q") or [""])[0] or None
                    limit = validate_limit((qs.get("limit") or [None])[0], default=24, minimum=1, maximum=200)
                    offset = validate_offset((qs.get("offset") or [None])[0], default=0)
                    total = storage.count_skills(query=q)
                    skills = storage.list_skills(query=q, limit=limit, offset=offset)
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "skills": skills,
                            "count": len(skills),
                            "total": total,
                            "limit": limit,
                            "offset": offset,
                            "has_more": (offset + len(skills)) < total,
                        },
                    )
                    return

                m_skill = re.fullmatch(r"/api/skills/([a-z0-9][a-z0-9-]{0,63})", path)
                if m_skill:
                    skill = storage.get_skill_by_slug(m_skill.group(1))
                    if not skill:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Skill not found"})
                        return
                    self._send_json(HTTPStatus.OK, {"skill": skill})
                    return

                if path == "/api/search":
                    q = (qs.get("q") or [""])[0].strip()
                    platform = (qs.get("platform") or [""])[0] or None
                    limit = validate_limit((qs.get("limit") or [None])[0], default=30, minimum=1, maximum=200)
                    creator_limit = validate_limit((qs.get("creator_limit") or [None])[0], default=12, minimum=1, maximum=50)
                    radar_limit = validate_limit((qs.get("radar_limit") or [None])[0], default=12, minimum=1, maximum=50)
                    res = unified_search(
                        storage,
                        query=q,
                        platform=platform,
                        limit=limit,
                        creator_limit=creator_limit,
                        radar_video_limit=radar_limit,
                    )
                    items = res.get("items") or []
                    action_badges = get_action_badges_for_items(
                        storage,
                        [int(it["id"]) for it in items if it.get("id") is not None],
                    )
                    for it in items:
                        it["action_badge"] = action_badges.get(int(it["id"])) if it.get("id") is not None else None
                    self._send_json(HTTPStatus.OK, res)
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": redact_error(exc)})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": redact_error(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": redact_error(exc)})

        def do_POST(self) -> None:  # noqa: N802
            if not self._check_csrf():
                return
            resolved = self._resolve_request_route()
            if resolved is None:
                return
            _, path, _, _ = resolved
            try:
                body = self._read_json_body(path)

                if path == "/api/telemetry/page-view":
                    hdrs = {k: v for k, v in self.headers.items()}
                    self._send_json(HTTPStatus.OK, telemetry.record_page_view(body, headers=hdrs))
                    return

                if path == "/api/telemetry/event":
                    hdrs = {k: v for k, v in self.headers.items()}
                    self._send_json(HTTPStatus.OK, telemetry.record_action(body, headers=hdrs))
                    return

                if path == "/api/import":
                    # Only file contents cross the HTTP boundary. Never accept a local path.
                    kind = body.get("format")
                    if "base64" in body and isinstance(body["base64"], str):
                        data = base64.b64decode(body["base64"], validate=True)
                    elif isinstance(body.get("content"), str):
                        data = body["content"].encode("utf-8")
                    else:
                        raise ValueError("Provide file content or base64")
                    self._send_json(HTTPStatus.OK, import_export(storage, kind, data))
                    return

                if path == "/api/items":
                    url = str(body.get("url") or "").strip()
                    if not url:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Field 'url' is required"})
                        return
                    fetch_network = host_bridge.boolean(body, "fetch_network", True)
                    title_override = str(body.get("title") or "").strip()
                    enqueue = host_bridge.boolean(body, "queue")
                    process = host_bridge.boolean(body, "process")
                    raw_pattern = str(body.get("pattern") or "").strip() or None
                    validated_pattern: str | None = None
                    if raw_pattern is not None:
                        validated_pattern = load_pattern(raw_pattern, patterns_dir=storage.config.patterns_dir).name
                    res = ingest_url(
                        storage,
                        url,
                        fetch_network=fetch_network,
                        title_override=title_override,
                        pattern=validated_pattern,
                        enqueue=enqueue,
                    )
                    item = res["item"]
                    if not enqueue and process:
                        proc = process_item(
                            storage,
                            item["id"],
                            provider_name=provider_name,
                            pattern=validated_pattern,
                        )
                        item = proc["item"]
                    self._send_json(
                        HTTPStatus.CREATED if res["created"] else HTTPStatus.OK,
                        {
                            "item": item,
                            "created": res["created"],
                            "queued": res.get("queued", False),
                            "already_processing": res.get("already_processing", False),
                            "hint": res.get("hint", ""),
                        },
                    )
                    return

                if path == "/api/folders":
                    name = body.get("name")
                    if not isinstance(name, str):
                        raise ValueError("Folder name required")
                    icon = str(body.get("icon") or "📁").strip()
                    folder = storage.create_folder(name=name, icon=icon)
                    self._send_json(HTTPStatus.CREATED, {"folder": folder})
                    return

                if path == "/api/queue/prioritize":
                    payload = prioritize_queue_job(
                        storage,
                        job_ref=body.get("id"),
                        target_type=body.get("target_type") if isinstance(body.get("target_type"), str) else None,
                        target_key=body.get("target_key") if isinstance(body.get("target_key"), str) else None,
                        item_id=body.get("item_id"),
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                if path == "/api/queue/cancel":
                    payload = cancel_queue_job(
                        storage,
                        job_ref=body.get("id"),
                        target_type=body.get("target_type") if isinstance(body.get("target_type"), str) else None,
                        target_key=body.get("target_key") if isinstance(body.get("target_key"), str) else None,
                        item_id=body.get("item_id"),
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                if path == "/api/queue/retry":
                    retry_all = host_bridge.boolean(body, "all", False)
                    payload = retry_queue_jobs(
                        storage,
                        retry_all=retry_all,
                        job_ref=body.get("id"),
                        target_type=body.get("target_type") if isinstance(body.get("target_type"), str) else None,
                        target_key=body.get("target_key") if isinstance(body.get("target_key"), str) else None,
                        item_id=body.get("item_id"),
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                if path == "/api/queue/clear-recent":
                    include_failed = host_bridge.boolean(body, "include_failed", False)
                    payload = clear_recent_queue_jobs(storage, include_failed=include_failed)
                    self._send_json(HTTPStatus.OK, payload)
                    return

                if path in ("/api/process", "/api/queue/process"):
                    limit = validate_limit(body.get("limit"), default=20, minimum=1, maximum=200)
                    prov = body.get("provider") or provider_name
                    retry_failed = host_bridge.boolean(body, "retry_failed")
                    raw_pattern = str(body.get("pattern") or "").strip() or None
                    auto_distill = host_bridge.boolean(body, "auto_distill", True)
                    if prov is None:
                        cli_res = process_queue_with_ai_cli(
                            storage,
                            limit=limit,
                            retry_failed=retry_failed,
                        )
                        self._send_json(HTTPStatus.OK, cli_res)
                        return
                    results = process_queue(
                        storage,
                        provider_name=prov,
                        limit=limit,
                        retry_failed=retry_failed,
                        pattern=raw_pattern,
                        auto_distill=auto_distill,
                    )
                    counts = summarize_batch_results(results)
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "processed": counts["succeeded"],
                            "total": counts["total"],
                            "succeeded": counts["succeeded"],
                            "partial": counts["partial"],
                            "failed": counts["failed"],
                            "queue": storage.get_queue_summary()["counts"],
                        },
                    )
                    return

                host_action = re.fullmatch(r"/api/items/(\d+)/(prepare|save-result)", path)
                if host_action:
                    item_id = int(host_action.group(1))
                    if host_action.group(2) == "prepare":
                        reg = _load_plugins()
                        payload = host_bridge.prepare(
                            storage,
                            item_id,
                            body,
                            plugin_prompt_defaults=reg.prompt_defaults,
                        )
                        payload["prompt"] = host_prompt_text(payload["pattern"]["system_prompt"], payload["source_text"])
                    else:
                        payload = host_bridge.save_result(storage, item_id, body, web=True)
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_proc = re.fullmatch(r"/api/items/(\d+)/process", path)
                if m_proc:
                    item_id = int(m_proc.group(1))
                    prov = body.get("provider") or provider_name
                    raw_pattern = str(body.get("pattern") or "").strip() or None
                    res = process_item(storage, item_id, provider_name=prov, pattern=raw_pattern)
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "item": res["item"],
                            "route": res["route"],
                            "pattern": res["pattern"],
                            "skill": res["skill"],
                            "error": res.get("error"),
                        },
                    )
                    return

                if path == "/api/radar/creators":
                    res = upsert_radar_creator(storage, body)
                    self._send_json(HTTPStatus.CREATED if res["created"] else HTTPStatus.OK, res)
                    return

                if path == "/api/radar/import":
                    res = import_radar_payload(storage, body)
                    self._send_json(HTTPStatus.OK, res)
                    return

                if path == "/api/radar/refresh-public":
                    res = refresh_public_radar(storage)
                    self._send_json(HTTPStatus.OK, res)
                    return

                m_radar_clip = re.fullmatch(r"/api/radar/videos/([^/]+)/clip", path)
                if m_radar_clip:
                    vkey = urllib.parse.unquote(m_radar_clip.group(1)).strip()
                    res = clip_radar_video_to_favorites(storage, vkey)
                    self._send_json(HTTPStatus.OK, res)
                    return

                m_radar_chat_create = re.fullmatch(r"/api/radar/videos/([^/]+)/chats", path)
                if m_radar_chat_create:
                    vkey = urllib.parse.unquote(m_radar_chat_create.group(1)).strip()
                    raw_title = body.get("title")
                    if raw_title is not None and not isinstance(raw_title, str):
                        raise ValueError("Field 'title' must be a string")
                    session = create_radar_session(storage, vkey, title=raw_title)
                    self._send_json(
                        HTTPStatus.CREATED,
                        {"session": session, "sessions": list_radar_sessions(storage, vkey)},
                    )
                    return

                m_radar_chat_send = re.fullmatch(r"/api/radar/videos/([^/]+)/chats/send", path)
                if m_radar_chat_send:
                    vkey = urllib.parse.unquote(m_radar_chat_send.group(1)).strip()
                    raw_msg = body.get("message")
                    if not isinstance(raw_msg, str):
                        raise ValueError("Field 'message' is required")
                    raw_sid = body.get("session_id")
                    sid_val = None
                    if raw_sid is not None and raw_sid != "":
                        if isinstance(raw_sid, bool) or not isinstance(raw_sid, int) or raw_sid <= 0:
                            raise ValueError("Field 'session_id' must be a positive integer")
                        sid_val = raw_sid
                    payload = send_radar_chat_message(storage, vkey, raw_msg, session_id=sid_val)
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_radar_chat_append = re.fullmatch(r"/api/radar/videos/([^/]+)/chats/append-note", path)
                if m_radar_chat_append:
                    vkey = urllib.parse.unquote(m_radar_chat_append.group(1)).strip()
                    raw_mid = body.get("message_id")
                    if isinstance(raw_mid, bool) or not isinstance(raw_mid, int) or raw_mid <= 0:
                        raise ValueError("Field 'message_id' must be a positive integer")
                    payload = append_radar_message_to_note(storage, vkey, raw_mid)
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_radar_structure = re.fullmatch(r"/api/radar/videos/([^/]+)/structure", path)
                if m_radar_structure:
                    vkey = urllib.parse.unquote(m_radar_structure.group(1)).strip()
                    force_flag = host_bridge.boolean(body, "force", True)
                    include_judgment = host_bridge.boolean(body, "include_judgment", False)
                    allow_caption_only = host_bridge.boolean(body, "allow_caption_only", False)
                    auto_transcribe = (
                        host_bridge.boolean(body, "auto_transcribe", not allow_caption_only)
                        if "auto_transcribe" in body
                        else (not allow_caption_only)
                    )
                    payload = structure_item_with_cli(
                        storage,
                        None,
                        force=force_flag,
                        include_judgment=include_judgment,
                        auto_transcribe=auto_transcribe,
                        allow_caption_only=allow_caption_only,
                        radar_video_key=vkey,
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_radar_teardown = re.fullmatch(r"/api/radar/videos/([^/]+)/teardown", path)
                if m_radar_teardown:
                    vkey = urllib.parse.unquote(m_radar_teardown.group(1)).strip()
                    force_flag = host_bridge.boolean(body, "force", True)
                    reg = _load_plugins()
                    payload = teardown_item_with_cli(
                        storage,
                        None,
                        force=force_flag,
                        plugin_prompt_defaults=reg.prompt_defaults,
                        radar_video_key=vkey,
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_radar_retranscribe = re.fullmatch(r"/api/radar/videos/([^/]+)/retranscribe", path)
                if m_radar_retranscribe:
                    vkey = urllib.parse.unquote(m_radar_retranscribe.group(1)).strip()
                    restructure = host_bridge.boolean(body, "restructure", True)
                    tr_fn = getattr(transcribe_mod, "transcribe_radar_video", None)
                    if not callable(tr_fn):
                        raise RuntimeError("Radar transcription handler unavailable")
                    pre_detail = get_radar_video_detail(storage, vkey)
                    pre_vid = pre_detail.get("video") or {}
                    with track_queue_job(
                        storage,
                        "radar",
                        str(pre_vid.get("video_key") or vkey),
                        title=str(pre_vid.get("title") or ""),
                        platform=str(pre_vid.get("platform") or "web"),
                        job_type="transcribe",
                        initial_step="下载音频",
                        step_total=3 if restructure else 2,
                    ) as qjob:
                        qjob.step(2, "本地 Whisper 转写")
                        tr_info = tr_fn(storage, vkey, force=True) or {}
                        updated_detail = get_radar_video_detail(storage, vkey)
                        updated_item = updated_detail["reader_item"]
                        transcript_status = str(tr_info.get("transcript_status") or ("full" if tr_info.get("ok") else "caption_only"))
                        restructured = False
                        structure_error = ""
                        if restructure and transcript_status == "full":
                            if is_ai_ready(storage):
                                qjob.step(3, "AI 结构化分析")
                                try:
                                    sres = structure_item_with_cli(
                                        storage,
                                        None,
                                        force=True,
                                        auto_transcribe=False,
                                        allow_caption_only=False,
                                        radar_video_key=vkey,
                                    )
                                    if sres.get("ok") and not sres.get("blocked"):
                                        updated_item = sres["item"]
                                        restructured = True
                                    else:
                                        structure_error = str(sres.get("reason") or "未满足全文精读条件")
                                except Exception as exc:
                                    structure_error = redact_error(exc)
                            else:
                                structure_error = "本机 AI 未启用或未配置，暂未重新精读"
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "item": updated_item,
                            "reader_item": updated_item,
                            "video_key": str(updated_detail["video"]["video_key"]),
                            "transcript_status": transcript_status,
                            "method": str(tr_info.get("method") or ""),
                            "reason": str(tr_info.get("reason") or ""),
                            "chars": int(tr_info.get("chars") or 0),
                            "retranscribed": bool(transcript_status == "full"),
                            "restructured": restructured,
                            "stale_structured": False,
                            "structure_error": structure_error,
                        },
                    )
                    return

                if path == "/api/ai/test":
                    self._send_json(HTTPStatus.OK, test_cli_connection(storage, body or None))
                    return

                if path == "/api/actions/scan":
                    limit = validate_limit(body.get("limit"), default=200, minimum=1, maximum=1000)
                    if "auto_run_safe_prompts" in body:
                        auto_run = host_bridge.boolean(body, "auto_run_safe_prompts", False)
                    elif "auto_run" in body:
                        auto_run = host_bridge.boolean(body, "auto_run", False)
                    else:
                        auto_run = False
                    raw_max = body.get("max_auto_runs", 3)
                    if isinstance(raw_max, bool) or not isinstance(raw_max, int):
                        raise ValueError("Field 'max_auto_runs' must be an integer between 0 and 20")
                    payload = scan_and_enqueue_library(
                        storage,
                        limit=limit,
                        auto_run_safe_prompts=auto_run,
                        max_auto_runs=raw_max,
                        provider_name=provider_name,
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_item_action_probe = re.fullmatch(r"/api/items/(\d+)/actions/probe", path)
                if m_item_action_probe:
                    item_id = int(m_item_action_probe.group(1))
                    if "auto_run_safe_prompts" in body:
                        auto_run = host_bridge.boolean(body, "auto_run_safe_prompts", True)
                    elif "auto_run" in body:
                        auto_run = host_bridge.boolean(body, "auto_run", True)
                    else:
                        auto_run = True
                    payload = probe_single_item_action(
                        storage,
                        item_id,
                        auto_run_safe=auto_run,
                        provider_name=provider_name,
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_action_run = re.fullmatch(r"/api/actions/(\d+)/run", path)
                if m_action_run:
                    aid = int(m_action_run.group(1))
                    user_ctx = body.get("user_context", "")
                    if not isinstance(user_ctx, str):
                        raise ValueError("Field 'user_context' must be a string")
                    confirm_flag = host_bridge.boolean(
                        body,
                        "confirm" if "confirm" in body else "force_confirm",
                        False,
                    )
                    payload = run_action_item(
                        storage,
                        aid,
                        user_context=user_ctx,
                        force_confirm=confirm_flag,
                        provider_name=provider_name,
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_action_status = re.fullmatch(r"/api/actions/(\d+)/status", path)
                if m_action_status:
                    aid = int(m_action_status.group(1))
                    new_status = body.get("status")
                    if not isinstance(new_status, str) or not new_status.strip():
                        raise ValueError("Field 'status' is required")
                    payload = update_action_status(storage, aid, new_status)
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_prompt_reset = re.fullmatch(r"/api/ai/prompts/([a-z0-9][a-z0-9_-]{0,63})/reset", path)
                if m_prompt_reset:
                    reg = _load_plugins()
                    prompt_obj = reset_ai_prompt(
                        storage,
                        m_prompt_reset.group(1),
                        plugin_prompt_defaults=reg.prompt_defaults,
                        plugin_prompt_sources=reg.prompt_sources,
                        enabled_capabilities=reg.enabled_capabilities,
                    )
                    self._send_json(HTTPStatus.OK, {"prompt": prompt_obj, "reset": True})
                    return

                if path == "/api/items/batch":
                    action = str(body.get("action") or "").strip()
                    raw_ids = body.get("item_ids")
                    if not isinstance(raw_ids, list):
                        raise ValueError("Field 'item_ids' must be a list of item IDs")
                    folder_id_val = body.get("folder_id")
                    if folder_id_val is None and "folder_id" in body:
                        folder_id_val = 0
                    lock_folder_val = host_bridge.boolean(body, "lock_folder", True)
                    is_read_val = host_bridge.boolean(body, "is_read", True) if "is_read" in body else None
                    payload = storage.batch_update_items(
                        action=action,
                        item_ids=raw_ids,
                        folder_id=folder_id_val,
                        lock_folder=lock_folder_val,
                        is_read=is_read_val,
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                if path == "/api/items/batch/classify":
                    raw_ids = body.get("item_ids")
                    if raw_ids is not None and not isinstance(raw_ids, list):
                        raise ValueError("Field 'item_ids' must be a list of item IDs")
                    force_flag = host_bridge.boolean(body, "force", False)
                    only_unclassified = host_bridge.boolean(body, "only_unclassified", False)
                    payload = batch_classify_items_with_cli(
                        storage,
                        raw_ids,
                        force=force_flag,
                        only_unclassified=only_unclassified,
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                if path == "/api/items/batch/teardown":
                    raw_ids = body.get("item_ids")
                    if not isinstance(raw_ids, list):
                        raise ValueError("Field 'item_ids' must be a list of item IDs")
                    skip_done = host_bridge.boolean(body, "skip_done", True)
                    reg = _load_plugins()
                    payload = batch_teardown_items_with_cli(
                        storage,
                        raw_ids,
                        skip_done=skip_done,
                        plugin_prompt_defaults=reg.prompt_defaults,
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_classify = re.fullmatch(r"/api/items/(\d+)/classify", path)
                if m_classify:
                    item_id = int(m_classify.group(1))
                    force_flag = host_bridge.boolean(body, "force", False)
                    payload = classify_item_with_cli(storage, item_id, force=force_flag)
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_teardown = re.fullmatch(r"/api/items/(\d+)/teardown", path)
                if m_teardown:
                    item_id = int(m_teardown.group(1))
                    force_flag = host_bridge.boolean(body, "force", True)
                    reg = _load_plugins()
                    payload = teardown_item_with_cli(
                        storage,
                        item_id,
                        force=force_flag,
                        plugin_prompt_defaults=reg.prompt_defaults,
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_structure = re.fullmatch(r"/api/items/(\d+)/structure", path)
                if m_structure:
                    item_id = int(m_structure.group(1))
                    force_flag = host_bridge.boolean(body, "force", True)
                    include_judgment = host_bridge.boolean(body, "include_judgment", False)
                    allow_caption_only = host_bridge.boolean(body, "allow_caption_only", False)
                    auto_transcribe = (
                        host_bridge.boolean(body, "auto_transcribe", not allow_caption_only)
                        if "auto_transcribe" in body
                        else (not allow_caption_only)
                    )
                    payload = structure_item_with_cli(
                        storage,
                        item_id,
                        force=force_flag,
                        include_judgment=include_judgment,
                        auto_transcribe=auto_transcribe,
                        allow_caption_only=allow_caption_only,
                    )
                    if isinstance(payload.get("item"), dict):
                        payload["item"]["actions"] = get_item_actions(storage, item_id, include_dismissed=False)
                        payload["item"]["action_badge"] = get_action_badges_for_items(storage, [item_id]).get(item_id)
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_chat_create = re.fullmatch(r"/api/items/(\d+)/chats", path)
                if m_chat_create:
                    item_id = int(m_chat_create.group(1))
                    raw_title = body.get("title")
                    if raw_title is not None and not isinstance(raw_title, str):
                        raise ValueError("Field 'title' must be a string")
                    session = create_item_session(storage, item_id, title=raw_title)
                    self._send_json(
                        HTTPStatus.CREATED,
                        {"session": session, "sessions": list_item_sessions(storage, item_id)},
                    )
                    return

                m_chat_send = re.fullmatch(r"/api/items/(\d+)/chats/send", path)
                if m_chat_send:
                    item_id = int(m_chat_send.group(1))
                    raw_msg = body.get("message")
                    if not isinstance(raw_msg, str):
                        raise ValueError("Field 'message' is required")
                    raw_sid = body.get("session_id")
                    sid_val: int | None = None
                    if raw_sid is not None and raw_sid != "":
                        if isinstance(raw_sid, bool) or not isinstance(raw_sid, int) or raw_sid <= 0:
                            raise ValueError("Field 'session_id' must be a positive integer")
                        sid_val = raw_sid
                    payload = send_chat_message(storage, item_id, raw_msg, session_id=sid_val)
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_chat_append = re.fullmatch(r"/api/items/(\d+)/chats/append-note", path)
                if m_chat_append:
                    item_id = int(m_chat_append.group(1))
                    raw_mid = body.get("message_id")
                    if isinstance(raw_mid, bool) or not isinstance(raw_mid, int) or raw_mid <= 0:
                        raise ValueError("Field 'message_id' must be a positive integer")
                    payload = append_message_to_note(storage, item_id, raw_mid)
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_fact_check = re.fullmatch(r"/api/items/(\d+)/(?:fact-check|judgment)", path)
                if m_fact_check:
                    item_id = int(m_fact_check.group(1))
                    force_flag = host_bridge.boolean(body, "force", True)
                    payload = fact_check_item_with_cli(storage, item_id, force=force_flag)
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_storyboard = re.fullmatch(r"/api/items/(\d+)/storyboard", path)
                if m_storyboard:
                    item_id = int(m_storyboard.group(1))
                    force_flag = host_bridge.boolean(body, "force", True)
                    reg = _load_plugins()
                    payload = storyboard_item_with_cli(
                        storage,
                        item_id,
                        force=force_flag,
                        plugin_prompt_defaults=reg.prompt_defaults,
                    )
                    self._send_json(HTTPStatus.OK, payload)
                    return

                m_retranscribe = re.fullmatch(r"/api/items/(\d+)/retranscribe", path)
                if m_retranscribe:
                    item_id = int(m_retranscribe.group(1))
                    restructure = host_bridge.boolean(body, "restructure", True)
                    existing = storage.get_item(item_id, include_transcript=True)
                    if not existing or existing.get("deleted_at"):
                        raise KeyError(f"Item {item_id} not found")
                    with track_queue_job(
                        storage,
                        "item",
                        item_id,
                        title=str(existing.get("title") or ""),
                        platform=str(existing.get("platform") or "web"),
                        job_type="transcribe",
                        initial_step="下载音频",
                        step_total=3 if restructure else 2,
                    ) as qjob:
                        transcribe_fn = getattr(transcribe_mod, "transcribe_video_item", None)
                        transcribe_info: dict[str, Any] = {}
                        if callable(transcribe_fn):
                            qjob.step(2, "本地 Whisper 转写")
                            transcribe_info = transcribe_fn(storage, existing, force=True) or {}
                            updated_item = storage.get_item(item_id, include_transcript=True)
                        else:
                            hydrated = ingest_mod.hydrate_queued_item(storage, item_id)
                            updated_item = hydrated if isinstance(hydrated, dict) and hydrated.get("id") else storage.get_item(item_id, include_transcript=True)
                        source_meta = (updated_item or {}).get("source_meta") or {}
                        transcript_status = str(
                            transcribe_info.get("transcript_status")
                            or source_meta.get("transcript_status")
                            or ""
                        )
                        has_transcript = bool(
                            transcribe_info.get("ok")
                            or (updated_item or {}).get("has_transcript")
                        )
                        if not transcript_status:
                            transcript_status = "full" if has_transcript else "caption_only"
                        restructured = False
                        structure_error = ""
                        stale_structured = False
                        if restructure and transcript_status in ("full", "visual_only"):
                            if is_ai_ready(storage):
                                qjob.step(3, "AI 结构化分析")
                                try:
                                    sres = structure_item_with_cli(
                                        storage,
                                        item_id,
                                        force=True,
                                        auto_transcribe=False,
                                        allow_caption_only=False,
                                    )
                                    if sres.get("ok") and not sres.get("blocked"):
                                        updated_item = sres["item"]
                                        restructured = True
                                    else:
                                        structure_error = str(sres.get("reason") or "未满足全文精读条件")
                                except Exception as exc:
                                    structure_error = redact_error(exc)
                            else:
                                structure_error = "本机 AI 未启用或未配置，暂未重新精读"
                        if transcript_status == "full" and not restructured and str((updated_item or {}).get("structured_md") or "").strip():
                            stale_structured = True
                            transcribe_mod.update_item_source_meta(storage, item_id, {"structure_stale": True})
                            updated_item = storage.get_item(item_id, include_transcript=True) or updated_item
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "item": updated_item,
                            "transcript_status": transcript_status,
                            "method": str(transcribe_info.get("method") or source_meta.get("transcript_method") or ""),
                            "reason": str(transcribe_info.get("reason") or source_meta.get("transcript_reason") or ""),
                            "chars": int(transcribe_info.get("chars") or 0),
                            "retranscribed": bool(transcript_status == "full"),
                            "restructured": restructured,
                            "stale_structured": stale_structured,
                            "structure_error": structure_error,
                        },
                    )
                    return

                m_unfav = re.fullmatch(r"/api/items/(\d+)/(unfavorite|favorite)", path)
                if m_unfav:
                    item_id = int(m_unfav.group(1))
                    is_fav = m_unfav.group(2) == "favorite"
                    updated = storage.update_item_user_fields(item_id, is_favorite=is_fav)
                    if not updated:
                        raise KeyError("Item not found")
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "item": updated,
                            "favorited": is_fav,
                            "unfavorited": not is_fav,
                            "deleted": not is_fav,
                        },
                    )
                    return

                m_distill = re.fullmatch(r"/api/items/(\d+)/distill", path)
                if m_distill:
                    item_id = int(m_distill.group(1))
                    prov = body.get("provider") or provider_name
                    reg = _load_plugins()
                    skill = distill_skill(
                        storage,
                        item_id,
                        provider_name=prov,
                        plugin_prompt_defaults=reg.prompt_defaults,
                    )
                    self._send_json(HTTPStatus.OK, {"skill": skill})
                    return

                m_sync = re.fullmatch(
                    r"/api/sync/connectors/([a-z0-9][a-z0-9_-]{0,47})/(health|auth/start|auth/poll|sync|history/preview|history/confirm|detail/preview|detail/confirm|unbind)",
                    path,
                )
                if m_sync:
                    cid, op = m_sync.group(1), m_sync.group(2)
                    if not CONNECTOR_ID_RE.fullmatch(cid):
                        raise ValueError("Invalid connector ID")
                    if op == "health":
                        payload = engine.check_health(cid)
                    elif op == "auth/start":
                        payload = engine.auth_start(cid)
                    elif op == "auth/poll":
                        payload = engine.auth_poll(cid)
                    elif op == "sync":
                        payload = engine.sync_connector(cid, automatic=False)
                    elif op == "history/preview":
                        max_pages = validate_limit(body.get("max_pages"), default=2, minimum=1, maximum=4, field_name="max_pages")
                        reset_cursor = host_bridge.boolean(body, "reset_cursor", False)
                        prev_token_raw = body.get("prev_preview_token")
                        if prev_token_raw is not None and not isinstance(prev_token_raw, str):
                            raise ValueError("Field 'prev_preview_token' must be a string")
                        payload = engine.preview_history(
                            cid,
                            max_pages=max_pages,
                            reset_cursor=reset_cursor,
                            prev_preview_token=(prev_token_raw.strip() or None) if prev_token_raw else None,
                        )
                    elif op == "history/confirm":
                        token = body.get("preview_token")
                        if not isinstance(token, str) or not token.strip():
                            raise ValueError("Field 'preview_token' is required")
                        selected = body.get("selected_keys")
                        if selected is not None:
                            if not isinstance(selected, list) or not all(isinstance(k, str) for k in selected):
                                raise ValueError("Field 'selected_keys' must be a list of strings")
                        payload = engine.confirm_history(cid, token.strip(), selected_keys=selected)
                    elif op == "detail/preview":
                        raw_url = body.get("url")
                        if not isinstance(raw_url, str) or not raw_url.strip():
                            raise ValueError("Field 'url' is required")
                        payload = engine.preview_single_detail(cid, url=raw_url.strip())
                    elif op == "detail/confirm":
                        token = body.get("preview_token")
                        if not isinstance(token, str) or not token.strip():
                            raise ValueError("Field 'preview_token' is required")
                        payload = engine.confirm_single_detail(cid, token.strip())
                    else:
                        payload = engine.unbind_owner(cid)
                    self._send_json(HTTPStatus.OK, payload)
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})
            except SyncGuardError as exc:
                self._send_json(exc.status_code, {"error": redact_error(exc.message), "code": exc.code})
            except ConnectorExecutionError as exc:
                risk_codes = (
                    "CAPTCHA_REQUIRED",
                    "RISK_CONTROL",
                    "VERIFY_REQUIRED",
                    "RATE_LIMITED",
                    "QUOTA_EXCEEDED",
                    "AUTH_REQUIRED",
                    "AUTH_EXPIRED",
                    "SCOPE_INSUFFICIENT",
                    "ACCOUNT_CHANGED",
                    "ACCOUNT_UNVERIFIED",
                )
                http_code = HTTPStatus.CONFLICT if exc.code in risk_codes else HTTPStatus.BAD_GATEWAY
                self._send_json(http_code, {"error": redact_error(exc.message), "code": exc.code})
            except ConnectorSecurityError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": redact_error(exc), "code": "connector_security"})
            except AICLIConfigError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": redact_error(exc), "code": "ai_config_error"})
            except AICLIExecutionError as exc:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": redact_error(exc), "code": "ai_cli_error"})
            except PermissionError as exc:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": redact_error(exc), "code": "requires_confirm"})
            except RuntimeError as exc:
                msg = str(exc)
                conflict_markers = ("processing", "claim", "无法取消", "不在等待队列", "不是失败状态", "无法调整顺位", "处理中")
                status = HTTPStatus.CONFLICT if any(m in msg for m in conflict_markers) else HTTPStatus.INTERNAL_SERVER_ERROR
                self._send_json(status, {"error": redact_error(exc)})
            except SSRFError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"SSRF blocked: {redact_error(exc)}"})
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": redact_error(exc)})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": redact_error(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": redact_error(exc)})

        def _edit_library(self) -> None:
            if not self._check_csrf():
                return
            resolved = self._resolve_request_route()
            if resolved is None:
                return
            _, path, raw_query, _ = resolved
            method = self.command
            try:
                body = self._read_json_body(path)
                folder = re.fullmatch(r"/api/folders(?:/(\d+))?", path)
                item = re.fullmatch(r"/api/items/(\d+)", path)
                if folder:
                    folder_id = folder.group(1) or body.get("id") or urllib.parse.parse_qs(raw_query).get("id", [""])[0]
                    if not str(folder_id).isdigit():
                        raise ValueError("Folder ID required")
                    name = body.get("name") if method == "PATCH" else None
                    if method == "PATCH" and not isinstance(name, str):
                        raise ValueError("New folder name required")
                    payload = storage.change_folder(int(folder_id), rename=name)
                elif method == "PATCH" and re.fullmatch(r"/api/radar/creators/([^/]+)", path):
                    ck = urllib.parse.unquote(path.split("/api/radar/creators/", 1)[1]).strip()
                    payload = update_radar_creator(storage, ck, body)
                elif method == "PATCH" and re.fullmatch(r"/api/radar/videos/([^/]+)", path):
                    vkey = urllib.parse.unquote(path.split("/api/radar/videos/", 1)[1]).strip()
                    if not body or body.keys() - {"personal_note"}:
                        raise ValueError("Only 'personal_note' can be updated on a radar video")
                    if not isinstance(body.get("personal_note"), str):
                        raise ValueError("personal_note must be text")
                    payload = update_radar_video_note(storage, vkey, body["personal_note"])
                elif method == "PATCH" and path == "/api/preferences":
                    payload = {"preferences": _write_preferences(storage.config.data_dir, body)}
                elif method == "PATCH" and path == "/api/ai/config":
                    update_ai_config(storage, body)
                    payload = get_ai_config_payload(storage)
                elif method == "PATCH" and path == "/api/ai/prompts":
                    prompt_key = str(body.get("key") or "").strip()
                    if not prompt_key:
                        raise ValueError("Field 'key' is required")
                    reg = _load_plugins()
                    payload = {
                        "prompt": save_ai_prompt(
                            storage,
                            prompt_key,
                            body.get("content"),
                            plugin_prompt_defaults=reg.prompt_defaults,
                            plugin_prompt_sources=reg.prompt_sources,
                            enabled_capabilities=reg.enabled_capabilities,
                        )
                    }
                elif method == "PATCH" and re.fullmatch(r"/api/ai/prompts/([a-z0-9][a-z0-9_-]{0,63})", path):
                    prompt_key = path.rsplit("/", 1)[-1]
                    reg = _load_plugins()
                    payload = {
                        "prompt": save_ai_prompt(
                            storage,
                            prompt_key,
                            body.get("content"),
                            plugin_prompt_defaults=reg.prompt_defaults,
                            plugin_prompt_sources=reg.prompt_sources,
                            enabled_capabilities=reg.enabled_capabilities,
                        )
                    }
                elif method == "PATCH" and path == "/api/sync/window":
                    payload = engine.set_sync_window(body)
                elif method == "PATCH" and re.fullmatch(r"/api/sync/connectors/([a-z0-9][a-z0-9_-]{0,47})/config", path):
                    cid = path.split("/")[4]
                    payload = engine.update_connector_config(cid, body)
                elif method == "PATCH" and re.fullmatch(r"/api/chats/(\d+)", path):
                    sid = int(path.rsplit("/", 1)[-1])
                    raw_title = body.get("title")
                    if not isinstance(raw_title, str):
                        raise ValueError("Field 'title' is required")
                    payload = {"session": rename_item_session(storage, sid, raw_title)}
                elif method == "DELETE" and re.fullmatch(r"/api/chats/(\d+)", path):
                    sid = int(path.rsplit("/", 1)[-1])
                    payload = delete_item_session(storage, sid)
                elif method == "DELETE" and path == "/api/trash":
                    if body.get("confirm") is not True:
                        raise ValueError("Confirm permanent removal")
                    payload = {"purged": storage.empty_trash()}
                elif item and method == "DELETE":
                    if not storage.delete_item(int(item.group(1))):
                        raise KeyError("Item not found")
                    payload = {"deleted": True}
                elif item:
                    fields = {"is_read", "is_favorite", "folder_id", "folder_name", "folder_locked", "personal_note", "tags", "deleted", "source_link"}
                    if not body or body.keys() - fields:
                        raise ValueError("Unknown or missing item field")
                    for key in ("is_read", "is_favorite", "deleted", "folder_locked"):
                        if key in body:
                            host_bridge.boolean(body, key)
                    for key in ("personal_note", "folder_name", "source_link"):
                        if key in body and not isinstance(body[key], str):
                            raise ValueError(f"{key} must be text")
                    if "folder_id" in body:
                        if body["folder_id"] is None:
                            body["folder_id"] = 0
                        if type(body["folder_id"]) is not int or body["folder_id"] < 0:
                            raise ValueError("Invalid folder ID")
                    if "tags" in body:
                        body["tags"] = host_bridge.tags_arg(body)
                    updated = storage.update_item_user_fields(int(item.group(1)), **body)
                    if not updated:
                        raise KeyError("Item not found")
                    payload = {"item": updated}
                else:
                    raise KeyError("Unknown endpoint")
                self._send_json(HTTPStatus.OK, payload)
            except SyncGuardError as exc:
                self._send_json(exc.status_code, {"error": redact_error(exc.message), "code": exc.code})
            except ConnectorExecutionError as exc:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": redact_error(exc.message), "code": exc.code})
            except ConnectorSecurityError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": redact_error(exc), "code": "connector_security"})
            except AICLIExecutionError as exc:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": redact_error(exc), "code": "ai_cli_error"})
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": redact_error(exc)})
            except (ValueError, OverflowError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": redact_error(exc)})
            except RuntimeError as exc:
                self._send_json(HTTPStatus.CONFLICT, {"error": redact_error(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": redact_error(exc)})

        do_PATCH = do_DELETE = _edit_library

    server = ClipBrainHTTPServer((host, port), WorkbenchHandler)
    server.sync_engine = engine  # type: ignore[attr-defined]
    server.usage_telemetry = telemetry  # type: ignore[attr-defined]
    if start_sync_scheduler:
        engine.start_scheduler()
    return server
