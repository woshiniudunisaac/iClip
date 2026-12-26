"""SQLite WAL + FTS5 storage layer, atomic .md.gz transcript archive, and SKILL.md exporter.

Domain: Persistence & Search
IO: Reads/writes local SQLite database, gzipped transcript files, and exported SKILL.md files.
Docs: README.md.
"""

from __future__ import annotations

import contextlib
import gzip
import io
import json
import math
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unicodedata
import uuid
import zlib
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from favbrain.config import (
    AppConfig,
    MAX_TRANSCRIPT_BYTES,
    normalize_markdown,
    validate_limit,
    validate_offset,
)
from favbrain.search import (
    compact_search_text,
    escape_sql_like,
    match_tier_score,
    normalize_search_text,
    split_search_terms,
)
from favbrain.security import is_safe_http_url, redact_error

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
README_SECTION_MARKER = "\n\n## README\n\n"
DEFAULT_PROCESSING_LEASE_SEC = 600.0
LEGACY_STATUS_MAP: dict[str, str] = {
    "pending": "queued",
    "processed": "ready",
    "error": "failed",
}
VALID_QUEUE_STATUSES: frozenset[str] = frozenset({"queued", "processing", "ready", "partial", "failed"})
X_CONTENT_TYPES: tuple[str, ...] = ("article", "video", "quote", "link", "post")
X_CONTENT_TYPES_SET: frozenset[str] = frozenset(X_CONTENT_TYPES)
KEYFRAME_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.(?:jpg|jpeg|png|webp)$", re.IGNORECASE)


class StaleClaimError(RuntimeError):
    """Raised when a worker attempts to mutate an item with an expired or superseded claim_token."""


_UTC_PRECISE_LOCK = threading.Lock()
_LAST_UTC_PRECISE_DT: datetime | None = None


def _atomic_replace(source: str | Path, target: Path) -> None:
    """Windows readers and virus scanners may briefly hold a deny-delete handle."""
    for attempt in range(5):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if os.name != "nt" or attempt == 4:
                raise
            time.sleep(0.01 * 2**attempt)


def _write_bytes(target: Path, content: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".write_", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(content)
        _atomic_replace(tmp_name, target)
    finally:
        Path(tmp_name).unlink(missing_ok=True)


def normalize_item_status(status: str | None) -> str:
    """Normalize legacy or current item status names into the Karakeep queue state machine."""
    clean = (status or "queued").strip().lower()
    if not clean:
        return "queued"
    return LEGACY_STATUS_MAP.get(clean, clean)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def utc_now_precise() -> str:
    """Return a fixed-width, process-monotonic UTC timestamp with 6-digit microseconds."""
    global _LAST_UTC_PRECISE_DT
    with _UTC_PRECISE_LOCK:
        dt = datetime.now(timezone.utc)
        if _LAST_UTC_PRECISE_DT is not None and dt <= _LAST_UTC_PRECISE_DT:
            dt = _LAST_UTC_PRECISE_DT + timedelta(microseconds=1)
        _LAST_UTC_PRECISE_DT = dt
        return dt.strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")


def _parse_iso_utc(raw: str) -> datetime | None:
    text = (raw or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_processing_stale(
    processing_started_at: str,
    updated_at: str,
    *,
    now_dt: datetime,
    stale_after_sec: float,
) -> bool:
    started_dt = _parse_iso_utc(processing_started_at) or _parse_iso_utc(updated_at)
    if started_dt is None:
        return True
    return (now_dt - started_dt).total_seconds() >= float(stale_after_sec)


def slugify(text: str, fallback: str = "skill") -> str:
    """Convert arbitrary text into a safe lowercase kebab-case slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").strip().lower()).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    if not cleaned:
        cleaned = fallback
    cleaned = cleaned[:64].strip("-") or fallback
    if not cleaned[0].isalnum():
        cleaned = f"s-{cleaned}"[:64]
    return cleaned


def _fts_query(raw_query: str) -> str:
    """Turn a user query into a safe FTS5 MATCH expression without syntax crashes."""
    tokens = re.findall(r"[\w\u4e00-\u9fff]+", raw_query.strip())
    if not tokens:
        return ""
    return " ".join(f'"{t}"*' for t in tokens[:12])


SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS folders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        slug TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        icon TEXT NOT NULL DEFAULT '📁',
        is_default INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS custom_folders (
        folder_id INTEGER PRIMARY KEY REFERENCES folders(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        url TEXT NOT NULL,
        canonical_url TEXT NOT NULL UNIQUE,
        platform TEXT NOT NULL DEFAULT 'web',
        title TEXT NOT NULL,
        author TEXT NOT NULL DEFAULT '',
        summary TEXT NOT NULL DEFAULT '',
        raw_text TEXT NOT NULL DEFAULT '',
        transcript_path TEXT NOT NULL DEFAULT '',
        cover_url TEXT NOT NULL DEFAULT '',
        audio_url TEXT NOT NULL DEFAULT '',
        duration_sec INTEGER NOT NULL DEFAULT 0,
        likes INTEGER NOT NULL DEFAULT 0,
        collects INTEGER NOT NULL DEFAULT 0,
        shares INTEGER NOT NULL DEFAULT 0,
        comments INTEGER NOT NULL DEFAULT 0,
        views INTEGER NOT NULL DEFAULT 0,
        is_favorite INTEGER NOT NULL DEFAULT 1,
        folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL,
        personal_note TEXT NOT NULL DEFAULT '',
        folder_name TEXT NOT NULL DEFAULT '',
        deleted_at TEXT,
        folder_locked INTEGER NOT NULL DEFAULT 0,
        is_read INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'queued',
        pattern TEXT NOT NULL DEFAULT 'default',
        last_error TEXT NOT NULL DEFAULT '',
        processing_started_at TEXT NOT NULL DEFAULT '',
        claim_token TEXT NOT NULL DEFAULT '',
        queue_priority INTEGER NOT NULL DEFAULT 0,
        content_route TEXT NOT NULL DEFAULT 'standard',
        structured_md TEXT NOT NULL DEFAULT '',
        fact_check_md TEXT NOT NULL DEFAULT '',
        judgment_json TEXT NOT NULL DEFAULT '{}',
        storyboard_md TEXT NOT NULL DEFAULT '',
        deconstruct_md TEXT NOT NULL DEFAULT '',
        deconstruct_status TEXT NOT NULL DEFAULT 'pending',
        source_meta_json TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_items_platform ON items(platform)",
    "CREATE INDEX IF NOT EXISTS idx_items_folder ON items(folder_id)",
    "CREATE INDEX IF NOT EXISTS idx_items_status ON items(status)",
    "CREATE INDEX IF NOT EXISTS idx_items_updated ON items(updated_at DESC)",
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
        title,
        author,
        summary,
        raw_text,
        structured_md,
        fact_check_md,
        deconstruct_md,
        content='items',
        content_rowid='id',
        tokenize='unicode61'
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS items_ai AFTER INSERT ON items BEGIN
        INSERT INTO items_fts(rowid, title, author, summary, raw_text, structured_md, fact_check_md, deconstruct_md)
        VALUES (new.id, new.title, new.author, new.summary, new.raw_text, new.structured_md, new.fact_check_md, new.deconstruct_md);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS items_ad AFTER DELETE ON items BEGIN
        INSERT INTO items_fts(items_fts, rowid, title, author, summary, raw_text, structured_md, fact_check_md, deconstruct_md)
        VALUES ('delete', old.id, old.title, old.author, old.summary, old.raw_text, old.structured_md, old.fact_check_md, old.deconstruct_md);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS items_au AFTER UPDATE OF title, author, summary, raw_text, structured_md, fact_check_md, deconstruct_md ON items BEGIN
        INSERT INTO items_fts(items_fts, rowid, title, author, summary, raw_text, structured_md, fact_check_md, deconstruct_md)
        VALUES ('delete', old.id, old.title, old.author, old.summary, old.raw_text, old.structured_md, old.fact_check_md, old.deconstruct_md);
        INSERT INTO items_fts(rowid, title, author, summary, raw_text, structured_md, fact_check_md, deconstruct_md)
        VALUES (new.id, new.title, new.author, new.summary, new.raw_text, new.structured_md, new.fact_check_md, new.deconstruct_md);
    END
    """,
    """
    CREATE TABLE IF NOT EXISTS item_transcripts (
        item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
        content TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS skills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_id INTEGER REFERENCES items(id) ON DELETE SET NULL,
        slug TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        markdown TEXT NOT NULL,
        export_path TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_skills_item ON skills(item_id)",
    """
    CREATE TABLE IF NOT EXISTS queue_jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        target_type TEXT NOT NULL DEFAULT 'item',
        target_key TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '',
        platform TEXT NOT NULL DEFAULT 'web',
        job_type TEXT NOT NULL DEFAULT 'extract_read',
        status TEXT NOT NULL DEFAULT 'queued',
        priority INTEGER NOT NULL DEFAULT 0,
        current_step TEXT NOT NULL DEFAULT '',
        step_index INTEGER NOT NULL DEFAULT 0,
        step_total INTEGER NOT NULL DEFAULT 0,
        error_message TEXT NOT NULL DEFAULT '',
        payload_json TEXT NOT NULL DEFAULT '{}',
        queued_at TEXT NOT NULL,
        started_at TEXT NOT NULL DEFAULT '',
        finished_at TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL,
        dismissed_at TEXT NOT NULL DEFAULT ''
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_queue_jobs_status_order ON queue_jobs(status, priority DESC, queued_at ASC, id ASC)",
    "CREATE INDEX IF NOT EXISTS idx_queue_jobs_target ON queue_jobs(target_type, target_key, status)",
    "CREATE INDEX IF NOT EXISTS idx_queue_jobs_recent ON queue_jobs(status, dismissed_at, finished_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS sync_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'running',
        added_count INTEGER NOT NULL DEFAULT 0,
        updated_count INTEGER NOT NULL DEFAULT 0,
        error_message TEXT NOT NULL DEFAULT '',
        started_at TEXT NOT NULL,
        finished_at TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_settings (
        key TEXT PRIMARY KEY,
        value_json TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_sources (
        connector_id TEXT PRIMARY KEY,
        platform TEXT NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 0,
        automatic INTEGER NOT NULL DEFAULT 0,
        consent_acked INTEGER NOT NULL DEFAULT 0,
        settings_json TEXT NOT NULL DEFAULT '{}',
        poll_interval_sec INTEGER NOT NULL DEFAULT 900,
        last_sync_at TEXT NOT NULL DEFAULT '',
        last_status TEXT NOT NULL DEFAULT 'idle',
        last_message TEXT NOT NULL DEFAULT '',
        last_added INTEGER NOT NULL DEFAULT 0,
        last_skipped INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_heads (
        connector_id TEXT PRIMARY KEY,
        newest_key TEXT NOT NULL DEFAULT '',
        newest_us INTEGER NOT NULL DEFAULT 0,
        initial_added INTEGER NOT NULL DEFAULT 0,
        initialized INTEGER NOT NULL DEFAULT 0,
        visible_keys_json TEXT NOT NULL DEFAULT '[]',
        history_cursor TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_owners (
        connector_id TEXT PRIMARY KEY,
        owner_digest TEXT NOT NULL DEFAULT '',
        binding_generation INTEGER NOT NULL DEFAULT 1,
        bound_at TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_account_heads (
        connector_id TEXT NOT NULL,
        owner_digest TEXT NOT NULL,
        newest_key TEXT NOT NULL DEFAULT '',
        newest_us INTEGER NOT NULL DEFAULT 0,
        initialized INTEGER NOT NULL DEFAULT 0,
        visible_keys_json TEXT NOT NULL DEFAULT '[]',
        processed_keys_json TEXT NOT NULL DEFAULT '[]',
        deferred_keys_json TEXT NOT NULL DEFAULT '[]',
        incomplete_tie_us INTEGER NOT NULL DEFAULT 0,
        stream_heads_json TEXT NOT NULL DEFAULT '{}',
        history_cursor TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL,
        PRIMARY KEY (connector_id, owner_digest)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_pending_details (
        item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
        connector_id TEXT NOT NULL,
        owner_digest TEXT NOT NULL DEFAULT '',
        work_key TEXT NOT NULL,
        url TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        last_error TEXT NOT NULL DEFAULT '',
        requires_token INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_rate_limits (
        connector_id TEXT PRIMARY KEY,
        quota_date TEXT NOT NULL DEFAULT '',
        daily_count INTEGER NOT NULL DEFAULT 0,
        last_request_ms INTEGER NOT NULL DEFAULT 0,
        last_action_ms INTEGER NOT NULL DEFAULT 0,
        consecutive_errors INTEGER NOT NULL DEFAULT 0,
        paused_until_ms INTEGER NOT NULL DEFAULT 0,
        pause_reason TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS action_queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
        kind TEXT NOT NULL,
        risk_level TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'detected',
        title TEXT NOT NULL DEFAULT '',
        probe_score REAL NOT NULL DEFAULT 0.0,
        probe_signals_json TEXT NOT NULL DEFAULT '[]',
        extracted_payload TEXT NOT NULL DEFAULT '',
        safety_precheck_json TEXT NOT NULL DEFAULT '{}',
        run_output_md TEXT NOT NULL DEFAULT '',
        run_model TEXT NOT NULL DEFAULT '',
        user_context TEXT NOT NULL DEFAULT '',
        error_message TEXT NOT NULL DEFAULT '',
        source_hash TEXT NOT NULL DEFAULT '',
        notified_at TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE(item_id, kind)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_action_queue_status ON action_queue(status, updated_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_action_queue_item ON action_queue(item_id)",
    """
    CREATE TABLE IF NOT EXISTS item_chat_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
        radar_video_key TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL DEFAULT '默认对话',
        model TEXT DEFAULT '',
        message_count INTEGER NOT NULL DEFAULT 0,
        last_message_preview TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_item_chat_sessions_item_updated ON item_chat_sessions(item_id, updated_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_item_chat_sessions_radar_updated ON item_chat_sessions(radar_video_key, updated_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_item_chat_sessions_updated ON item_chat_sessions(updated_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS item_chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id INTEGER NOT NULL REFERENCES item_chat_sessions(id) ON DELETE CASCADE,
        item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
        radar_video_key TEXT NOT NULL DEFAULT '',
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        model TEXT DEFAULT '',
        elapsed_ms INTEGER DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'ok',
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_item_chat_messages_session ON item_chat_messages(session_id, id ASC)",
    """
    CREATE TABLE IF NOT EXISTS radar_creators (
        creator_key TEXT PRIMARY KEY,
        platform TEXT NOT NULL,
        creator_id TEXT DEFAULT '',
        handle_token TEXT DEFAULT '',
        nickname TEXT NOT NULL,
        profile_url TEXT DEFAULT '',
        bio TEXT DEFAULT '',
        avatar_url TEXT DEFAULT '',
        watch_group TEXT DEFAULT '默认观测',
        watch_role TEXT DEFAULT 'benchmark',
        current_fans INTEGER DEFAULT 0,
        initial_fans INTEGER DEFAULT 0,
        follows_count INTEGER DEFAULT 0,
        delta_fans_1d INTEGER,
        delta_fans_7d INTEGER,
        total_likes INTEGER DEFAULT 0,
        works_count INTEGER DEFAULT 0,
        pinned INTEGER DEFAULT 0,
        active INTEGER DEFAULT 1,
        canonical_creator_key TEXT DEFAULT '',
        dedup_status TEXT DEFAULT 'primary',
        alias_keys_json TEXT DEFAULT '[]',
        discovery_note TEXT DEFAULT '',
        manual_edited INTEGER DEFAULT 0,
        manual_override_at TEXT DEFAULT '',
        user_edited_fields_json TEXT DEFAULT '[]',
        last_synced_at TEXT DEFAULT '',
        fans_synced_at TEXT DEFAULT '',
        updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_radar_creators_platform_fans ON radar_creators(platform, current_fans DESC)",
    """
    CREATE TABLE IF NOT EXISTS radar_videos (
        video_key TEXT PRIMARY KEY,
        creator_key TEXT NOT NULL,
        platform TEXT NOT NULL,
        video_id TEXT DEFAULT '',
        author_nickname TEXT DEFAULT '',
        title TEXT NOT NULL,
        desc TEXT DEFAULT '',
        url TEXT DEFAULT '',
        published_at TEXT DEFAULT '',
        published_ts INTEGER DEFAULT 0,
        duration_sec INTEGER DEFAULT 0,
        media_type TEXT DEFAULT 'video',
        cover_url TEXT DEFAULT '',
        likes INTEGER DEFAULT 0,
        collects INTEGER DEFAULT 0,
        comments INTEGER DEFAULT 0,
        shares INTEGER DEFAULT 0,
        views INTEGER DEFAULT 0,
        weighted_score REAL DEFAULT 0,
        creator_median_score REAL DEFAULT 0,
        score_ratio REAL DEFAULT 0,
        score_per_fan REAL DEFAULT 0,
        is_viral INTEGER DEFAULT 0,
        is_top INTEGER DEFAULT 0,
        viral_tier TEXT DEFAULT '',
        content_type TEXT DEFAULT '',
        hook_formula TEXT DEFAULT '',
        production_format TEXT DEFAULT '',
        structure_skeleton TEXT DEFAULT '',
        pain_points_json TEXT DEFAULT '[]',
        takeaways_json TEXT DEFAULT '[]',
        structured_md TEXT DEFAULT '',
        viral_md TEXT DEFAULT '',
        raw_transcript_md TEXT DEFAULT '',
        user_note TEXT DEFAULT '',
        alias_keys_json TEXT DEFAULT '[]',
        manual_override_at TEXT DEFAULT '',
        user_edited_fields_json TEXT DEFAULT '[]',
        favorite_item_id INTEGER,
        in_favorites INTEGER DEFAULT 0,
        legacy_in_favorites INTEGER DEFAULT 0,
        legacy_fav_status TEXT DEFAULT '',
        fetched_at TEXT DEFAULT '',
        updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_radar_videos_platform_score ON radar_videos(platform, weighted_score DESC)",
    "CREATE INDEX IF NOT EXISTS idx_radar_videos_published ON radar_videos(published_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_radar_videos_creator ON radar_videos(creator_key)",
    """
    CREATE TABLE IF NOT EXISTS radar_deconstructions (
        decon_id TEXT PRIMARY KEY,
        platform TEXT NOT NULL,
        tier TEXT DEFAULT '',
        author TEXT DEFAULT '',
        author_id TEXT DEFAULT '',
        title TEXT NOT NULL,
        feed_id TEXT DEFAULT '',
        video_key TEXT DEFAULT '',
        source_url TEXT DEFAULT '',
        canonical_url TEXT DEFAULT '',
        linked_item_id INTEGER,
        published_at TEXT DEFAULT '',
        likes INTEGER DEFAULT 0,
        collects INTEGER DEFAULT 0,
        comments INTEGER DEFAULT 0,
        shares INTEGER DEFAULT 0,
        hook_formula TEXT DEFAULT '',
        structure_skeleton TEXT DEFAULT '',
        cover_formula TEXT DEFAULT '',
        material_method TEXT DEFAULT '',
        topic_category TEXT DEFAULT '',
        pain_points_json TEXT DEFAULT '[]',
        takeaways_json TEXT DEFAULT '[]',
        linked_topic_ids_json TEXT DEFAULT '[]',
        structured_md TEXT DEFAULT '',
        viral_breakdown_md TEXT DEFAULT '',
        raw_transcript_md TEXT DEFAULT '',
        deconstructed_at TEXT DEFAULT '',
        starred INTEGER DEFAULT 0,
        liked INTEGER DEFAULT 0,
        user_note TEXT DEFAULT '',
        manual_override_at TEXT DEFAULT '',
        user_edited_fields_json TEXT DEFAULT '[]',
        updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_radar_deconstructions_plat ON radar_deconstructions(platform, updated_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_radar_deconstructions_vkey ON radar_deconstructions(video_key)",
    "CREATE INDEX IF NOT EXISTS idx_radar_deconstructions_item ON radar_deconstructions(linked_item_id)",
    """
    CREATE TABLE IF NOT EXISTS radar_references (
        ref_id TEXT PRIMARY KEY,
        external_key TEXT DEFAULT '',
        platform TEXT NOT NULL,
        title TEXT NOT NULL,
        author TEXT DEFAULT '',
        source_url TEXT DEFAULT '',
        canonical_url TEXT DEFAULT '',
        folder_name TEXT DEFAULT '',
        summary TEXT DEFAULT '',
        structured_md TEXT DEFAULT '',
        viral_md TEXT DEFAULT '',
        raw_text TEXT DEFAULT '',
        likes INTEGER DEFAULT 0,
        collects INTEGER DEFAULT 0,
        views INTEGER DEFAULT 0,
        published_at TEXT DEFAULT '',
        read_status TEXT DEFAULT '',
        linked_topic_id TEXT DEFAULT '',
        linked_item_id INTEGER,
        linked_video_key TEXT DEFAULT '',
        manual_override_at TEXT DEFAULT '',
        user_edited_fields_json TEXT DEFAULT '[]',
        updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_radar_references_plat ON radar_references(platform)",
    "CREATE INDEX IF NOT EXISTS idx_radar_references_item ON radar_references(linked_item_id)",
    "CREATE INDEX IF NOT EXISTS idx_radar_references_vkey ON radar_references(linked_video_key)",
    """
    CREATE TABLE IF NOT EXISTS radar_sync_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        platform TEXT NOT NULL,
        trigger TEXT DEFAULT 'manual',
        status TEXT DEFAULT 'ok',
        creators_checked INTEGER DEFAULT 0,
        videos_added INTEGER DEFAULT 0,
        videos_updated INTEGER DEFAULT 0,
        message TEXT DEFAULT '',
        started_at TEXT NOT NULL,
        finished_at TEXT NOT NULL
    )
    """,
)

SCHEMA_SQL = ";\n".join(stmt.strip() for stmt in SCHEMA_STATEMENTS) + ";\n"


class Storage:
    """Local SQLite WAL + FTS5 + compressed transcript & SKILL.md store."""

    def __init__(self, config: AppConfig, *, read_only: bool = False) -> None:
        self.config = config
        self.read_only = read_only
        if not self.read_only:
            self.config.ensure_dirs()
            self._init_db()

    @contextlib.contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        if self.read_only:
            db_uri = f"{self.config.db_path.resolve().as_uri()}?mode=ro"
            conn = sqlite3.connect(db_uri, uri=True, timeout=30.0)
            conn.row_factory = sqlite3.Row
            try:
                # Provide default values for old read-only MCP libraries without migrating them.
                if "deleted_at" not in self._items_columns(conn):
                    conn.execute("""
                        CREATE TEMP VIEW items AS SELECT i.*, '' AS personal_note, NULL AS deleted_at
                        FROM main.items i
                    """)
                conn.execute("PRAGMA query_only=ON;")
                conn.execute("PRAGMA busy_timeout=15000;")
                yield conn
            finally:
                conn.close()
            return

        conn = sqlite3.connect(str(self.config.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout=15000;")
            # WAL persists after initialization. Do not reacquire mode locks for every read.
            conn.execute("PRAGMA foreign_keys=ON;")
            yield conn
            if conn.in_transaction:
                conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _needs_chat_radar_migration(self, conn: sqlite3.Connection) -> bool:
        for tbl in ("item_chat_sessions", "item_chat_messages"):
            info = conn.execute(f"PRAGMA table_info({tbl})").fetchall()
            if not info:
                continue
            cols = {str(r["name"]): r for r in info}
            if "radar_video_key" not in cols:
                return True
            if "item_id" in cols and int(cols["item_id"]["notnull"] or 0) == 1:
                return True
        return False

    def _migrate_chat_tables_for_radar(self, conn: sqlite3.Connection) -> None:
        """Rebuild legacy NOT NULL item_id chat tables so radar works can chat directly without items pollution."""
        sess_exists = bool(
            conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='item_chat_sessions'").fetchone()
        )
        msg_exists = bool(
            conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='item_chat_messages'").fetchone()
        )
        if not sess_exists and not msg_exists:
            return
        conn.execute("DROP TABLE IF EXISTS item_chat_messages_v2")
        conn.execute("DROP TABLE IF EXISTS item_chat_sessions_v2")
        conn.execute(
            """
            CREATE TABLE item_chat_sessions_v2 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
                radar_video_key TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL DEFAULT '默认对话',
                model TEXT DEFAULT '',
                message_count INTEGER NOT NULL DEFAULT 0,
                last_message_preview TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        if sess_exists:
            s_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(item_chat_sessions)").fetchall()}
            rv_expr = "COALESCE(radar_video_key, '')" if "radar_video_key" in s_cols else "''"
            conn.execute(
                f"""
                INSERT INTO item_chat_sessions_v2 (
                    id, item_id, radar_video_key, title, model, message_count,
                    last_message_preview, created_at, updated_at
                )
                SELECT id, item_id, {rv_expr}, title, model, message_count,
                       last_message_preview, created_at, updated_at
                FROM item_chat_sessions
                """
            )
        conn.execute(
            """
            CREATE TABLE item_chat_messages_v2 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL REFERENCES item_chat_sessions(id) ON DELETE CASCADE,
                item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
                radar_video_key TEXT NOT NULL DEFAULT '',
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                model TEXT DEFAULT '',
                elapsed_ms INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'ok',
                created_at TEXT NOT NULL
            )
            """
        )
        if msg_exists:
            m_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(item_chat_messages)").fetchall()}
            rv_expr = "COALESCE(radar_video_key, '')" if "radar_video_key" in m_cols else "''"
            conn.execute(
                f"""
                INSERT INTO item_chat_messages_v2 (
                    id, session_id, item_id, radar_video_key, role, content,
                    model, elapsed_ms, status, created_at
                )
                SELECT id, session_id, item_id, {rv_expr}, role, content,
                       model, elapsed_ms, status, created_at
                FROM item_chat_messages
                """
            )
        if msg_exists:
            conn.execute("DROP TABLE item_chat_messages")
        if sess_exists:
            conn.execute("DROP TABLE item_chat_sessions")
        conn.execute("ALTER TABLE item_chat_sessions_v2 RENAME TO item_chat_sessions")
        conn.execute("ALTER TABLE item_chat_messages_v2 RENAME TO item_chat_messages")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_item_chat_sessions_item_updated ON item_chat_sessions(item_id, updated_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_item_chat_sessions_radar_updated ON item_chat_sessions(radar_video_key, updated_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_item_chat_sessions_updated ON item_chat_sessions(updated_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_item_chat_messages_session ON item_chat_messages(session_id, id ASC)")
        fk_sess = conn.execute("PRAGMA foreign_key_check(item_chat_sessions)").fetchall()
        fk_msgs = conn.execute("PRAGMA foreign_key_check(item_chat_messages)").fetchall()
        if fk_sess or fk_msgs:
            raise RuntimeError(f"Foreign key check failed after chat migration: sessions={fk_sess}, messages={fk_msgs}")

    def _init_db(self) -> None:
        for attempt in range(15):
            conn = sqlite3.connect(str(self.config.db_path), timeout=30.0, isolation_level=None)
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA busy_timeout=15000;")
                conn.execute("PRAGMA journal_mode=WAL;")
                need_chat_mig = self._needs_chat_radar_migration(conn)
                if need_chat_mig:
                    conn.execute("PRAGMA foreign_keys=OFF;")
                else:
                    conn.execute("PRAGMA foreign_keys=ON;")
                conn.execute("BEGIN IMMEDIATE")
                if need_chat_mig:
                    self._migrate_chat_tables_for_radar(conn)
                for stmt in SCHEMA_STATEMENTS:
                    conn.execute(stmt)
                self._migrate_db(conn)
                conn.execute("COMMIT")
                if need_chat_mig:
                    conn.execute("PRAGMA foreign_keys=ON;")
                return
            except sqlite3.OperationalError as exc:
                if conn.in_transaction:
                    try:
                        conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < 14:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
            except Exception:
                if conn.in_transaction:
                    try:
                        conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                raise
            finally:
                conn.close()

    def _migrate_db(self, conn: sqlite3.Connection) -> None:
        """Idempotently upgrade legacy v0.1.x databases inside an active BEGIN IMMEDIATE transaction."""
        cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(items)").fetchall()}
        if "personal_note" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN personal_note TEXT NOT NULL DEFAULT ''")
        if "deleted_at" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN deleted_at TEXT")
        if "folder_name" not in cols:
            # Metadata-only updates must not run the external-content FTS trigger before INSERT indexing.
            conn.execute("DROP TRIGGER IF EXISTS items_au")
            conn.execute(next(stmt for stmt in SCHEMA_STATEMENTS if "TRIGGER IF NOT EXISTS items_au " in stmt))
            conn.execute("ALTER TABLE items ADD COLUMN folder_name TEXT NOT NULL DEFAULT ''")
            conn.execute("UPDATE items SET folder_name = COALESCE((SELECT name FROM folders WHERE id=folder_id), '')")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_library ON items(deleted_at, created_at DESC)")
        # Keep legacy IDs and slugs authoritative, with a projection for file/export consumers.
        conn.execute("INSERT OR IGNORE INTO custom_folders SELECT id FROM folders WHERE is_default = 0")
        for event in ("INSERT", "UPDATE OF folder_id"):
            conn.execute(f"""
                CREATE TRIGGER IF NOT EXISTS folder_link_{event.split()[0]} AFTER {event} ON items
                WHEN NEW.folder_id IS NOT NULL OR NEW.folder_name != ''
                BEGIN
                    UPDATE items SET folder_name = COALESCE((SELECT name FROM folders WHERE id = NEW.folder_id), '')
                    WHERE id = NEW.id;
                END
            """)
        if "pattern" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN pattern TEXT NOT NULL DEFAULT 'default'")
        if "last_error" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN last_error TEXT NOT NULL DEFAULT ''")
            rows = conn.execute(
                "SELECT id, source_meta_json FROM items WHERE source_meta_json LIKE '%last_error%'"
            ).fetchall()
            for r in rows:
                try:
                    meta = json.loads(r["source_meta_json"] or "{}")
                except json.JSONDecodeError:
                    meta = {}
                if isinstance(meta, dict) and meta.get("last_error"):
                    meta["last_error"] = redact_error(meta["last_error"])
                    conn.execute(
                        "UPDATE items SET last_error = ?, source_meta_json = ? WHERE id = ?",
                        (meta["last_error"], json.dumps(meta, ensure_ascii=False), r["id"]),
                    )
        if "processing_started_at" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN processing_started_at TEXT NOT NULL DEFAULT ''")
            conn.execute(
                "UPDATE items SET processing_started_at = updated_at WHERE status = 'processing' AND processing_started_at = ''"
            )
        if "claim_token" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN claim_token TEXT NOT NULL DEFAULT ''")
        if "queue_priority" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN queue_priority INTEGER NOT NULL DEFAULT 0")
        for col_name, col_def in (
            ("likes", "INTEGER NOT NULL DEFAULT 0"),
            ("collects", "INTEGER NOT NULL DEFAULT 0"),
            ("shares", "INTEGER NOT NULL DEFAULT 0"),
            ("comments", "INTEGER NOT NULL DEFAULT 0"),
            ("views", "INTEGER NOT NULL DEFAULT 0"),
            ("is_favorite", "INTEGER NOT NULL DEFAULT 1"),
            ("storyboard_md", "TEXT NOT NULL DEFAULT ''"),
            ("judgment_json", "TEXT NOT NULL DEFAULT '{}'"),
        ):
            if col_name not in cols:
                conn.execute(f"ALTER TABLE items ADD COLUMN {col_name} {col_def}")

        conn.execute("CREATE INDEX IF NOT EXISTS idx_items_pattern ON items(pattern)")
        conn.execute("UPDATE items SET status = 'queued' WHERE status = 'pending'")
        conn.execute("UPDATE items SET status = 'ready' WHERE status = 'processed'")
        conn.execute("UPDATE items SET status = 'failed' WHERE status = 'error'")
        conn.execute("UPDATE items SET pattern = 'default' WHERE pattern IS NULL OR pattern = ''")
        owner_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(sync_owners)").fetchall()}
        if owner_cols and "binding_generation" not in owner_cols:
            conn.execute("ALTER TABLE sync_owners ADD COLUMN binding_generation INTEGER NOT NULL DEFAULT 1")
        acct_head_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(sync_account_heads)").fetchall()}
        if acct_head_cols and "deferred_keys_json" not in acct_head_cols:
            conn.execute("ALTER TABLE sync_account_heads ADD COLUMN deferred_keys_json TEXT NOT NULL DEFAULT '[]'")
        if acct_head_cols and "incomplete_tie_us" not in acct_head_cols:
            conn.execute("ALTER TABLE sync_account_heads ADD COLUMN incomplete_tie_us INTEGER NOT NULL DEFAULT 0")
        if acct_head_cols and "stream_heads_json" not in acct_head_cols:
            conn.execute("ALTER TABLE sync_account_heads ADD COLUMN stream_heads_json TEXT NOT NULL DEFAULT '{}'")
        pending_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(sync_pending_details)").fetchall()}
        if pending_cols and "requires_token" not in pending_cols:
            conn.execute("ALTER TABLE sync_pending_details ADD COLUMN requires_token INTEGER NOT NULL DEFAULT 0")
        rc_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(radar_creators)").fetchall()}
        if rc_cols:
            for col_name, col_def in (
                ("follows_count", "INTEGER DEFAULT 0"),
                ("canonical_creator_key", "TEXT DEFAULT ''"),
                ("dedup_status", "TEXT DEFAULT 'primary'"),
                ("alias_keys_json", "TEXT DEFAULT '[]'"),
                ("discovery_note", "TEXT DEFAULT ''"),
                ("manual_edited", "INTEGER DEFAULT 0"),
                ("manual_override_at", "TEXT DEFAULT ''"),
                ("user_edited_fields_json", "TEXT DEFAULT '[]'"),
            ):
                if col_name not in rc_cols:
                    conn.execute(f"ALTER TABLE radar_creators ADD COLUMN {col_name} {col_def}")
        rv_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(radar_videos)").fetchall()}
        if rv_cols:
            for col_name, col_def in (
                ("structure_skeleton", "TEXT DEFAULT ''"),
                ("pain_points_json", "TEXT DEFAULT '[]'"),
                ("takeaways_json", "TEXT DEFAULT '[]'"),
                ("structured_md", "TEXT DEFAULT ''"),
                ("viral_md", "TEXT DEFAULT ''"),
                ("raw_transcript_md", "TEXT DEFAULT ''"),
                ("user_note", "TEXT DEFAULT ''"),
                ("alias_keys_json", "TEXT DEFAULT '[]'"),
                ("manual_override_at", "TEXT DEFAULT ''"),
                ("user_edited_fields_json", "TEXT DEFAULT '[]'"),
                ("favorite_item_id", "INTEGER"),
                ("legacy_in_favorites", "INTEGER DEFAULT 0"),
                ("legacy_fav_status", "TEXT DEFAULT ''"),
            ):
                if col_name not in rv_cols:
                    conn.execute(f"ALTER TABLE radar_videos ADD COLUMN {col_name} {col_def}")
            # Normalize legacy wechat_mp platform rows idempotently on migration
            conn.execute("UPDATE radar_creators SET platform = 'wechat' WHERE platform = 'wechat_mp'")
            conn.execute("UPDATE radar_videos SET platform = 'wechat' WHERE platform = 'wechat_mp'")
        if self._has_table(conn, "radar_deconstructions"):
            conn.execute("UPDATE radar_deconstructions SET platform = 'wechat' WHERE platform = 'wechat_mp'")
        if self._has_table(conn, "radar_references"):
            conn.execute("UPDATE radar_references SET platform = 'wechat' WHERE platform = 'wechat_mp'")
        self._backfill_transcript_index(conn)

    TRANSCRIPT_READ_ERRORS = (OSError, ValueError, EOFError, zlib.error, gzip.BadGzipFile, UnicodeDecodeError)

    def _backfill_transcript_index(self, conn: sqlite3.Connection) -> None:
        """Index existing compressed .md.gz transcripts so search can locate original sentences."""
        rows = conn.execute(
            """
            SELECT i.id, i.transcript_path, i.updated_at
            FROM items i
            LEFT JOIN item_transcripts t ON t.item_id = i.id
            WHERE i.transcript_path != '' AND t.item_id IS NULL
            """
        ).fetchall()
        for row in rows:
            tpath = str(row["transcript_path"])
            try:
                text = self.read_transcript(tpath)
            except self.TRANSCRIPT_READ_ERRORS as exc:
                print(
                    f"[clipbrain] Warning: skipped unreadable transcript {tpath} (item #{row['id']}): {type(exc).__name__}: {exc}",
                    file=sys.stderr,
                )
                continue
            conn.execute(
                """
                INSERT OR REPLACE INTO item_transcripts (item_id, content, updated_at)
                VALUES (?, ?, ?)
                """,
                (int(row["id"]), text, str(row["updated_at"] or utc_now_precise())),
            )

    @staticmethod
    def _has_table(conn: sqlite3.Connection, table_name: str) -> bool:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        ).fetchone()
        return row is not None

    @staticmethod
    def _extract_match_quote(query: str, fields: list[tuple[str, str]], max_chars: int = 220) -> tuple[str, str, int]:
        """Extract the best matching original sentence, field name, and 1-indexed line number."""
        raw_q = unicodedata.normalize("NFKC", query or "").strip()
        if not raw_q:
            return "", "", 0
        terms = [part.casefold() for part in raw_q.split() if part.strip()][:12]
        if not terms:
            return "", "", 0
        ordered_terms = sorted(terms, key=len, reverse=True)
        # Only strip genuine Markdown list/quote/heading prefixes at original line start with separating whitespace.
        line_prefix_re = re.compile(r"^\s*(?:(?:[-*+]|>)+|\d+[.)]|#{1,6})\s+")
        timestamp_re = re.compile(r"^`?(\[\d{1,2}:\d{2}(?::\d{2})?\])`?\s*")

        def _strip_line_prefix(raw_line: str) -> tuple[str, str]:
            line = raw_line.strip()
            # Peel real line-start list/blockquote/heading prefixes (never touches '-12℃' or '3.14')
            while True:
                m = line_prefix_re.match(line)
                if not m:
                    break
                line = line[m.end():].strip()
            ts = ""
            m_ts = timestamp_re.match(line)
            if m_ts:
                ts = m_ts.group(1)
                line = line[m_ts.end():].strip()
            line = re.sub(r"`(\[\d{1,2}:\d{2}(?::\d{2})?\])`", r"\1", line)
            line = re.sub(r"\s+", " ", line).strip()
            return ts, line

        def _clip_around(text: str, needle: str, ts_prefix: str = "") -> str:
            full = f"{ts_prefix} {text}".strip() if ts_prefix else text
            if len(full) <= max_chars:
                return full
            budget = max_chars - (len(ts_prefix) + 1 if ts_prefix else 0)
            pos = unicodedata.normalize("NFKC", text).casefold().find(needle)
            if pos < 0:
                clipped = text[: max(1, budget - 1)].rstrip() + "…"
            else:
                half = budget // 2
                start = max(0, pos - half)
                end = min(len(text), start + budget)
                if end - start < budget:
                    start = max(0, end - budget)
                prefix = "…" if start > 0 else ""
                suffix = "…" if end < len(text) else ""
                clipped = f"{prefix}{text[start:end].strip()}{suffix}"
            return f"{ts_prefix} {clipped}".strip() if ts_prefix else clipped

        generated_heading_re = re.compile(
            r"^#\s*(?:Transcript|逐字稿)(?:$|[\s:：\-—–|｜(（\[【].*)",
            re.IGNORECASE,
        )

        def _find_in_text(text: str, field_name: str, require_all: bool) -> tuple[str, int]:
            seen_non_empty = False
            for line_no, raw_line in enumerate(normalize_markdown(text).splitlines(), start=1):
                stripped = raw_line.strip()
                if not stripped:
                    continue
                is_first_non_empty = not seen_non_empty
                seen_non_empty = True
                if is_first_non_empty and field_name == "transcript" and generated_heading_re.match(stripped):
                    continue
                ts_prefix, body = _strip_line_prefix(stripped)
                if not body:
                    continue
                low_line = unicodedata.normalize("NFKC", body).casefold()
                if require_all and not all(term in low_line for term in terms):
                    continue
                if not require_all and not any(term in low_line for term in ordered_terms):
                    continue
                # Split natural Chinese/English sentences WITHOUT stripping leading '-' or decimals like '3.14'.
                sentences = re.split(r"(?<=[。！？!?])\s*|(?<=\.)\s+", body)
                for sent in sentences:
                    clean = re.sub(r"\s+", " ", sent).strip()
                    if not clean:
                        continue
                    low_sent = unicodedata.normalize("NFKC", clean).casefold()
                    if require_all and all(term in low_sent for term in terms):
                        return _clip_around(clean, ordered_terms[0], ts_prefix), line_no
                    if not require_all:
                        for term in ordered_terms:
                            if term in low_sent:
                                return _clip_around(clean, term, ts_prefix), line_no
                hit = next((t for t in ordered_terms if t in low_line), ordered_terms[0])
                return _clip_around(body, hit, ts_prefix), line_no
            return "", 0

        for require_all in (True, False):
            for field_name, content in fields:
                if not content or not content.strip():
                    continue
                snippet, line_no = _find_in_text(content, field_name, require_all=require_all)
                if snippet:
                    return snippet, field_name, line_no
        return "", "", 0

    @staticmethod
    def _items_columns(conn: sqlite3.Connection) -> set[str]:
        return {str(r["name"]) for r in conn.execute("PRAGMA table_info(items)").fetchall()}

    # --- Folders ---

    def list_folders(self, *, platform: str | None = None) -> list[dict[str, Any]]:
        plat = (platform or "").strip().lower()
        if plat == "all":
            plat = ""
        join_plat_sql = ""
        cover_plat_sql = ""
        join_params: list[Any] = []
        cover_params: list[Any] = []
        if plat:
            if plat == "podcast":
                join_plat_sql = " AND i.platform IN ('xiaoyuzhou', 'podcast_rss')"
                cover_plat_sql = " AND platform IN ('xiaoyuzhou', 'podcast_rss')"
            else:
                join_plat_sql = " AND i.platform = ?"
                cover_plat_sql = " AND platform = ?"
                join_params.append(plat)
                cover_params.append(plat)
        query = f"""
        SELECT
            f.id, f.slug, f.name, f.icon, f.is_default, f.created_at,
            COUNT(DISTINCT i.id) AS item_count,
            SUM(CASE WHEN i.id IS NOT NULL AND i.is_read = 0 THEN 1 ELSE 0 END) AS unread_count,
            COUNT(DISTINCT s.id) AS skill_count,
            SUM(CASE WHEN i.id IS NOT NULL AND i.deconstruct_status = 'done' AND i.deconstruct_md != '' THEN 1 ELSE 0 END) AS teardown_count,
            SUM(CASE WHEN i.id IS NOT NULL AND i.structured_md != '' THEN 1 ELSE 0 END) AS structured_count,
            COALESCE(MAX(i.updated_at), '') AS latest_at
        FROM folders f
        LEFT JOIN items i ON i.folder_id = f.id AND i.deleted_at IS NULL{join_plat_sql}
        LEFT JOIN skills s ON s.item_id = i.id
        GROUP BY f.id
        ORDER BY f.is_default DESC, f.id ASC
        """
        with self.connect() as conn:
            rows = conn.execute(query, join_params).fetchall()
            cover_rows = conn.execute(
                f"""
                SELECT folder_id, id
                FROM items
                WHERE deleted_at IS NULL AND folder_id IS NOT NULL AND cover_url != ''{cover_plat_sql}
                ORDER BY updated_at DESC, id DESC
                """,
                cover_params,
            ).fetchall()
        previews: dict[int, list[int]] = {}
        for cr in cover_rows:
            fid = int(cr["folder_id"])
            bucket = previews.setdefault(fid, [])
            if len(bucket) < 4:
                bucket.append(int(cr["id"]))
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["item_count"] = int(d.get("item_count") or 0)
            d["unread_count"] = int(d.get("unread_count") or 0)
            d["teardown_count"] = int(d.get("teardown_count") or 0)
            d["structured_count"] = int(d.get("structured_count") or 0)
            d["latest_at"] = str(d.get("latest_at") or "")
            pids = previews.get(int(d["id"]), [])
            d["preview_item_ids"] = pids
            d["covers"] = [f"/api/items/{pid}/cover" for pid in pids]
            out.append(d)
        return out

    def get_folder_by_slug(self, slug: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM folders WHERE slug = ?", (slug,)).fetchone()
        return dict(row) if row else None

    def get_folder_by_id(self, folder_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
        return dict(row) if row else None

    def create_folder(self, name: str, icon: str = "📁", slug: str | None = None) -> dict[str, Any]:
        clean_name = self._folder_name(name)
        base_slug = slugify(slug or clean_name, fallback="folder")
        candidate = base_slug
        now = utc_now()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._check_folder_duplicate(conn, clean_name)
            idx = 2
            while conn.execute("SELECT 1 FROM folders WHERE slug = ?", (candidate,)).fetchone():
                candidate = f"{base_slug[:58]}-{idx}"
                idx += 1
            cur = conn.execute(
                "INSERT INTO folders (slug, name, icon, is_default, created_at) VALUES (?, ?, ?, 0, ?)",
                (candidate, clean_name, (icon or "📁")[:8], now),
            )
            folder_id = cur.lastrowid
            conn.execute("INSERT INTO custom_folders VALUES (?)", (folder_id,))
            row = conn.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
        return dict(row)

    @staticmethod
    def _folder_name(name: str) -> str:
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
            raise ValueError("Folder name must be 1–80 characters")
        return name.strip()

    @staticmethod
    def _check_folder_duplicate(conn: sqlite3.Connection, name: str, exclude: int = 0) -> None:
        if conn.execute("SELECT 1 FROM folders WHERE name = ? COLLATE NOCASE AND id != ?", (name, exclude)).fetchone():
            raise ValueError("Folder already exists")

    def change_folder(self, folder_id: int, *, rename: str | None = None) -> dict[str, Any]:
        """Remove only the folder association, preserving every item including trashed ones."""
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM custom_folders WHERE folder_id = ?", (folder_id,)).fetchone():
                raise ValueError("Unknown custom folder")
            if rename is None:
                conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
                return {"deleted": True}
            name = self._folder_name(rename)
            self._check_folder_duplicate(conn, name, folder_id)
            conn.execute("UPDATE folders SET name = ? WHERE id = ?", (name, folder_id))
            conn.execute("UPDATE items SET folder_name = ? WHERE folder_id = ?", (name, folder_id))
            return {"folder": dict(conn.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone())}

    # --- Items ---

    def insert_export(self, source: str, records: Iterator[dict[str, Any]]) -> dict[str, int]:
        """Insert once per canonical URL. Never replace an existing item or revive trash on re-import."""
        total = added = 0
        now = utc_now_precise()
        with self._file_transaction() as (conn, write):
            for record in records:
                total += 1
                record["created_at"] = record["created_at"] or now
                record["updated_at"] = now
                row = conn.execute("""
                    INSERT INTO items (url, canonical_url, platform, title, author, raw_text, personal_note,
                                       is_read, source_meta_json, created_at, updated_at)
                    VALUES (:url, :canonical_url, :platform, :title, :author, :raw_text, :personal_note,
                            :is_read, :source_meta_json, :created_at, :updated_at)
                    ON CONFLICT(canonical_url) DO NOTHING RETURNING id
                """, record).fetchone()
                if row:
                    added += 1
                    if record["personal_note"]:
                        write(self._personal_path(row["id"]), record["personal_note"].encode("utf-8"))
            conn.execute("INSERT INTO sync_runs(source,status,added_count,started_at,finished_at) VALUES (?,'ok',?,?,?)",
                         (source, added, now, utc_now_precise()))
        return {"added": added, "updated": 0, "duplicates": total - added, "total": total}

    def upsert_item(
        self,
        *,
        url: str,
        canonical_url: str | None = None,
        platform: str = "web",
        title: str = "",
        author: str = "",
        summary: str = "",
        raw_text: str = "",
        cover_url: str = "",
        audio_url: str = "",
        duration_sec: int = 0,
        likes: int = 0,
        collects: int = 0,
        shares: int = 0,
        comments: int = 0,
        views: int = 0,
        folder_slug: str | None = None,
        source_meta: dict[str, Any] | None = None,
        replace_raw_text: bool = False,
        status: str = "queued",
        pattern: str | None = None,
        reset_status: bool = False,
        expected_claim_token: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Atomically insert or update an item by canonical_url. Returns (item_dict, created_bool)."""
        canon = (canonical_url or url).strip()
        clean_url = url.strip()
        clean_platform = platform.strip() or "web"
        clean_title = title.strip()
        clean_author = author.strip()
        clean_summary = summary.strip()
        clean_raw = normalize_markdown(raw_text).strip()
        clean_cover = cover_url.strip()
        clean_audio = audio_url.strip()
        clean_dur = max(0, int(duration_sec or 0))
        clean_likes = max(0, int(likes or 0))
        clean_collects = max(0, int(collects or 0))
        clean_shares = max(0, int(shares or 0))
        clean_comments = max(0, int(comments or 0))
        clean_views = max(0, int(views or 0))
        norm_status = normalize_item_status(status)
        has_pattern = 1 if (pattern is not None and pattern.strip()) else 0
        clean_pattern = pattern.strip().lower() if has_pattern else "default"
        has_meta = 1 if source_meta else 0
        folder = self.get_folder_by_slug(folder_slug) if folder_slug else None
        default_folder_id = folder["id"] if folder else None

        # Retry briefly on transient SQLite lock contention under heavy concurrency
        for attempt in range(6):
            now = utc_now_precise()
            try:
                with self.connect() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    pre = conn.execute(
                        "SELECT id, status, claim_token, raw_text, source_meta_json, deleted_at FROM items WHERE canonical_url = ?",
                        (canon,),
                    ).fetchone()
                    existed = pre is not None
                    if existed and pre["deleted_at"]:
                        raise ValueError("Restore this item from Recently Removed before adding it again")

                    if expected_claim_token is not None:
                        if (
                            pre is None
                            or str(pre["status"] or "") != "processing"
                            or str(pre["claim_token"] or "") != expected_claim_token
                        ):
                            raise StaleClaimError(
                                f"Stale claim token for canonical URL {canon}; refusing to overwrite newer worker state"
                            )

                    # Never allow re-enqueueing to clobber an item currently in active 'processing'
                    if reset_status and pre is not None and str(pre["status"] or "") == "processing":
                        current_row = conn.execute(
                            "SELECT * FROM items WHERE id = ?",
                            (pre["id"],),
                        ).fetchone()
                        return dict(current_row), False

                    effective_raw = clean_raw
                    effective_replace = replace_raw_text
                    effective_meta = dict(source_meta) if source_meta else None

                    # Hydration replaces extraction metadata. Keep annotations and archived results
                    # that belong to the user, plus an existing README on metadata-only re-import.
                    if pre is not None and effective_meta is not None:
                        try:
                            prev_meta = json.loads(pre["source_meta_json"] or "{}")
                            if not isinstance(prev_meta, dict):
                                prev_meta = {}
                        except json.JSONDecodeError:
                            prev_meta = {}
                        for key in ("tags", "archive_note_path", "analysis_source", "source_link"):
                            if key in prev_meta:
                                effective_meta.setdefault(key, prev_meta[key])
                        if (effective_meta.get("has_readme") is False
                                and prev_meta.get("has_readme") is True and pre["raw_text"]):
                            prev_raw = str(pre["raw_text"])
                            if README_SECTION_MARKER in prev_raw:
                                _, _, old_readme_body = prev_raw.partition(README_SECTION_MARKER)
                                effective_raw = f"{clean_raw}{README_SECTION_MARKER}{old_readme_body}".strip()
                            else:
                                effective_raw = prev_raw
                            effective_replace = True
                            effective_meta["has_readme"] = True

                    effective_meta_json = json.dumps(effective_meta or {}, ensure_ascii=False)
                    conflict_where = (
                        "WHERE items.status = 'processing' AND items.claim_token = ?"
                        if expected_claim_token is not None
                        else ""
                    )
                    sql_params: list[Any] = [
                        clean_url,
                        canon,
                        clean_platform,
                        clean_title or clean_url,
                        clean_author,
                        clean_summary,
                        effective_raw,
                        clean_cover,
                        clean_audio,
                        clean_dur,
                        clean_likes,
                        clean_collects,
                        clean_shares,
                        clean_comments,
                        clean_views,
                        default_folder_id,
                        norm_status,
                        clean_pattern,
                        effective_meta_json,
                        now,
                        now,
                        1 if effective_replace else 0,
                        has_pattern,
                        1 if reset_status else 0,
                        1 if reset_status else 0,
                        1 if reset_status else 0,
                        1 if reset_status else 0,
                        has_meta,
                    ]
                    if expected_claim_token is not None:
                        sql_params.append(expected_claim_token)
                    row = conn.execute(
                        f"""
                        INSERT INTO items (
                            url, canonical_url, platform, title, author, summary, raw_text,
                            cover_url, audio_url, duration_sec,
                            likes, collects, shares, comments, views,
                            folder_id, folder_locked,
                            is_read, status, pattern, last_error, source_meta_json, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, '', ?, ?, ?)
                        ON CONFLICT(canonical_url) DO UPDATE SET
                            title = CASE WHEN excluded.title != '' THEN excluded.title ELSE items.title END,
                            author = CASE WHEN excluded.author != '' THEN excluded.author ELSE items.author END,
                            summary = CASE WHEN excluded.summary != '' THEN excluded.summary ELSE items.summary END,
                            raw_text = CASE
                                WHEN ? = 1 THEN excluded.raw_text
                                WHEN LENGTH(excluded.raw_text) > LENGTH(items.raw_text) THEN excluded.raw_text
                                ELSE items.raw_text
                            END,
                            cover_url = CASE WHEN excluded.cover_url != '' THEN excluded.cover_url ELSE items.cover_url END,
                            audio_url = CASE WHEN excluded.audio_url != '' THEN excluded.audio_url ELSE items.audio_url END,
                            duration_sec = MAX(excluded.duration_sec, items.duration_sec),
                            likes = MAX(excluded.likes, items.likes),
                            collects = MAX(excluded.collects, items.collects),
                            shares = MAX(excluded.shares, items.shares),
                            comments = MAX(excluded.comments, items.comments),
                            views = MAX(excluded.views, items.views),
                            pattern = CASE WHEN ? = 1 AND items.status != 'processing' THEN excluded.pattern ELSE items.pattern END,
                            status = CASE WHEN ? = 1 AND items.status != 'processing' THEN excluded.status ELSE items.status END,
                            last_error = CASE WHEN ? = 1 AND items.status != 'processing' THEN '' ELSE items.last_error END,
                            processing_started_at = CASE WHEN ? = 1 AND items.status != 'processing' THEN '' ELSE items.processing_started_at END,
                            claim_token = CASE WHEN ? = 1 AND items.status != 'processing' THEN '' ELSE items.claim_token END,
                            source_meta_json = CASE WHEN ? = 1 THEN excluded.source_meta_json ELSE items.source_meta_json END,
                            updated_at = excluded.updated_at
                        {conflict_where}
                        RETURNING *
                        """,
                        sql_params,
                    ).fetchone()
                    if row is None:
                        raise StaleClaimError(
                            f"Stale claim token for canonical URL {canon}; refusing to overwrite newer worker state"
                        )
                    return dict(row), (not existed)
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < 5:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Failed to upsert item after retries")

    def get_item(self, item_id: int, include_transcript: bool = False) -> dict[str, Any] | None:
        with self.connect() as conn:
            cols = (
                self._items_columns(conn)
                if self.read_only
                else {
                    "pattern",
                    "last_error",
                    "processing_started_at",
                    "claim_token",
                    "likes",
                    "collects",
                    "shares",
                    "comments",
                    "views",
                    "is_favorite",
                    "storyboard_md",
                    "judgment_json",
                }
            )
            extra_cols = ""
            if "pattern" not in cols:
                extra_cols += ", 'default' AS pattern"
            if "last_error" not in cols:
                extra_cols += ", '' AS last_error"
            if "processing_started_at" not in cols:
                extra_cols += ", '' AS processing_started_at"
            if "claim_token" not in cols:
                extra_cols += ", '' AS claim_token"
            for mc in ("likes", "collects", "shares", "comments", "views"):
                if mc not in cols:
                    extra_cols += f", 0 AS {mc}"
            if "is_favorite" not in cols:
                extra_cols += ", CASE WHEN i.deleted_at IS NULL THEN 1 ELSE 0 END AS is_favorite"
            if "storyboard_md" not in cols:
                extra_cols += ", '' AS storyboard_md"
            if "judgment_json" not in cols:
                extra_cols += ", '{}' AS judgment_json"
            query = f"""
            SELECT
                i.*{extra_cols},
                f.slug AS folder_slug,
                f.name AS folder_name,
                f.icon AS folder_icon,
                s.slug AS skill_slug,
                s.name AS skill_name,
                s.export_path AS skill_export_path
            FROM items i
            LEFT JOIN folders f ON f.id = i.folder_id
            LEFT JOIN skills s ON s.item_id = i.id
            WHERE i.id = ?
            """
            row = conn.execute(query, (item_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["pattern"] = data.get("pattern") or "default"
        data["last_error"] = data.get("last_error") or ""
        data["processing_started_at"] = data.get("processing_started_at") or ""
        data["claim_token"] = data.get("claim_token") or ""
        for mc in ("likes", "collects", "shares", "comments", "views", "duration_sec"):
            raw_v = data.get(mc)
            data[mc] = int(raw_v) if isinstance(raw_v, (int, float)) and not isinstance(raw_v, bool) else 0
        data["is_favorite"] = 1 if (data.get("is_favorite") and not data.get("deleted_at")) else 0
        data["storyboard_md"] = str(data.get("storyboard_md") or "")
        raw_judgment_json = str(data.get("judgment_json") or "{}")
        judgment_obj = self._parse_judgment_obj(raw_judgment_json)
        data["judgment_json"] = raw_judgment_json
        data["judgment"] = judgment_obj
        data["has_skill"] = bool(data.get("skill_slug"))
        data["has_structured"] = bool(str(data.get("structured_md") or "").strip())
        data["has_storyboard"] = bool(data["storyboard_md"].strip())
        sb_url = ""
        sb_dir = self.config.data_dir / "archive" / "covers"
        if not sb_dir.is_symlink() and sb_dir.is_dir():
            for _ext in ("jpg", "png", "webp", "gif"):
                _cand = sb_dir / f"sb-{int(data['id'])}.{_ext}"
                if not _cand.is_symlink() and _cand.is_file():
                    sb_url = f"/api/items/{int(data['id'])}/storyboard.{_ext}"
                    break
        data["storyboard_url"] = sb_url
        data["has_fact_check"] = bool(str(data.get("fact_check_md") or "").strip())
        data["has_judgment"] = bool(judgment_obj) or data["has_fact_check"]
        data["has_teardown"] = bool(
            str(data.get("deconstruct_status") or "") == "done" and str(data.get("deconstruct_md") or "").strip()
        )
        meta = self._metadata(data["source_meta_json"])
        data["source_meta"] = meta
        data["tags"] = meta.get("tags", [])
        data["classify_reason"] = str(meta.get("classify_reason") or "")
        raw_conf = meta.get("classify_confidence")
        data["classify_confidence"] = float(raw_conf) if isinstance(raw_conf, (int, float)) and not isinstance(raw_conf, bool) else None
        data["classified_at"] = str(meta.get("classified_at") or "")
        data["structure_model"] = str(meta.get("structure_model") or "")
        data["structure_at"] = str(meta.get("structure_at") or "")
        data["storyboard_model"] = str(meta.get("storyboard_model") or "")
        data["storyboard_at"] = str(meta.get("storyboard_at") or "")
        data["teardown_model"] = str(meta.get("teardown_model") or "")
        data["teardown_at"] = str(meta.get("teardown_at") or "")
        data["teardown_evidence_level"] = str(meta.get("teardown_evidence_level") or "")
        raw_hist = meta.get("teardown_history")
        data["teardown_history"] = raw_hist if isinstance(raw_hist, list) else []
        if str(data.get("platform") or "").strip().lower() == "x":
            x_primary, x_types = self._resolve_x_content_types(meta, duration_sec=data["duration_sec"])
            data["x_content_type"] = x_primary
            data["x_types"] = x_types
        else:
            data["x_content_type"] = ""
            data["x_types"] = []
        kf_name, kf_url = self._resolve_keyframes_asset(meta)
        data["keyframes_grid"] = kf_name
        data["keyframes_url"] = kf_url
        data["has_keyframes"] = bool(kf_url)
        data["keyframes_count"] = int(meta.get("keyframes_count") or 0) if isinstance(meta.get("keyframes_count"), (int, float)) and not isinstance(meta.get("keyframes_count"), bool) else 0
        data["transcript_status"] = str(meta.get("transcript_status") or "")
        if include_transcript and data.get("transcript_path"):
            try:
                data["transcript_md"] = self.read_transcript(data["transcript_path"])
            except self.TRANSCRIPT_READ_ERRORS as exc:
                data["transcript_md"] = ""
                data["transcript_error"] = (
                    f"压缩逐字稿 {Path(str(data['transcript_path'])).name} 无法解压（{type(exc).__name__}）"
                )
        data["has_transcript"] = self._compute_has_transcript(
            transcript_path=str(data.get("transcript_path") or ""),
            platform=str(data.get("platform") or ""),
            duration_sec=int(data.get("duration_sec") or 0),
            meta=meta,
            preloaded_md=str(data.get("transcript_md") or "") if include_transcript else None,
        )
        return data

    def _compute_has_transcript(
        self,
        *,
        transcript_path: str,
        platform: str,
        duration_sec: int,
        meta: dict[str, Any],
        preloaded_md: str | None = None,
    ) -> bool:
        """Single source of truth for whether an item has a readable, valid archived transcript."""
        raw_tpath = str(transcript_path or "").strip()
        t_status = str(meta.get("transcript_status") or "").strip().lower()
        if not raw_tpath or t_status == "caption_only":
            return False
        if preloaded_md is not None:
            md_txt = str(preloaded_md).strip()
        else:
            try:
                md_txt = str(self.read_transcript(raw_tpath) or "").strip()
            except self.TRANSCRIPT_READ_ERRORS:
                return False
        if not md_txt:
            return False
        plat_l = str(platform or "").strip().lower()
        is_vid = plat_l in ("douyin", "bilibili", "youtube") or (
            plat_l == "x" and (bool(meta.get("has_video")) or int(duration_sec or 0) > 0)
        )
        if is_vid:
            from favbrain.transcribe import is_valid_full_transcript

            return is_valid_full_transcript(md_txt)
        return True

    @staticmethod
    def _resolve_x_content_types(meta: dict[str, Any], *, duration_sec: int = 0) -> tuple[str, list[str]]:
        """Determine primary X content type and full type tag list, with legacy item fallback."""
        explicit_types_raw = meta.get("x_types")
        explicit_primary = str(meta.get("x_content_type") or "").strip().lower()
        explicit_types: list[str] = []
        if isinstance(explicit_types_raw, list):
            for entry in explicit_types_raw:
                tok = str(entry or "").strip().lower()
                if tok in X_CONTENT_TYPES_SET and tok not in explicit_types:
                    explicit_types.append(tok)
        if explicit_primary in X_CONTENT_TYPES_SET and explicit_primary not in explicit_types:
            explicit_types.append(explicit_primary)

        if explicit_types:
            ordered = [t for t in X_CONTENT_TYPES if t in explicit_types]
            if len(ordered) > 1 and "post" in ordered:
                ordered = [t for t in ordered if t != "post"]
            primary = explicit_primary if explicit_primary in X_CONTENT_TYPES_SET else ordered[0]
            return primary, ordered

        detected: list[str] = []
        if bool(meta.get("has_article")) or bool(str(meta.get("article_title") or "").strip()):
            detected.append("article")
        vid_cnt = meta.get("video_count")
        vid_dur = meta.get("video_duration_sec")
        has_vid = (
            bool(meta.get("has_video"))
            or (isinstance(vid_cnt, (int, float)) and not isinstance(vid_cnt, bool) and int(vid_cnt) > 0)
            or (isinstance(vid_dur, (int, float)) and not isinstance(vid_dur, bool) and int(vid_dur) > 0)
            or int(duration_sec or 0) > 0
        )
        if has_vid:
            detected.append("video")
        if (
            bool(meta.get("has_quote"))
            or bool(str(meta.get("quoted_url") or "").strip())
            or bool(str(meta.get("quoted_handle") or "").strip())
            or bool(str(meta.get("quoted_author") or "").strip())
        ):
            detected.append("quote")
        ext_links = meta.get("external_links")
        exp_cnt = meta.get("expanded_links_count")
        has_link = (
            (isinstance(ext_links, list) and len(ext_links) > 0)
            or (isinstance(exp_cnt, (int, float)) and not isinstance(exp_cnt, bool) and int(exp_cnt) > 0)
        )
        if has_link:
            detected.append("link")
        if not detected:
            return "post", ["post"]
        return detected[0], detected

    def _resolve_keyframes_asset(self, meta: dict[str, Any]) -> tuple[str, str]:
        """Validate keyframes_grid basename and return (basename, safe_api_url) if file exists."""
        raw_name = str(meta.get("keyframes_grid") or "").strip()
        if not raw_name or ".." in raw_name or "/" in raw_name or "\\" in raw_name:
            return "", ""
        if not KEYFRAME_FILENAME_RE.fullmatch(raw_name):
            return "", ""
        kf_dir = self.config.data_dir / "archive" / "keyframes"
        if kf_dir.is_symlink() or not kf_dir.is_dir():
            return "", ""
        candidate = kf_dir / raw_name
        if candidate.is_symlink() or not candidate.is_file():
            return "", ""
        try:
            if candidate.resolve().parent != kf_dir.resolve():
                return "", ""
        except OSError:
            return "", ""
        return raw_name, f"/api/assets/keyframes/{raw_name}"

    @staticmethod
    def _x_type_sql_condition(x_type: str) -> tuple[str, list[Any]]:
        """Build a SQLite JSON1 predicate matching explicit x_types/x_content_type with legacy fallback."""
        has_explicit = (
            "(json_valid(i.source_meta_json) AND ("
            "TRIM(COALESCE(json_extract(i.source_meta_json, '$.x_content_type'), '')) != '' "
            "OR (COALESCE(json_type(i.source_meta_json, '$.x_types'), '') = 'array' "
            "AND COALESCE(json_array_length(i.source_meta_json, '$.x_types'), 0) > 0)"
            "))"
        )
        explicit_match = (
            "(json_valid(i.source_meta_json) AND ("
            "lower(COALESCE(json_extract(i.source_meta_json, '$.x_content_type'), '')) = ? "
            "OR EXISTS ("
            "SELECT 1 FROM json_each("
            "CASE WHEN COALESCE(json_type(i.source_meta_json, '$.x_types'), '') = 'array' "
            "THEN json_extract(i.source_meta_json, '$.x_types') ELSE '[]' END"
            ") WHERE lower(CAST(value AS TEXT)) = ?"
            ")))"
        )
        legacy_article = (
            "(json_valid(i.source_meta_json) AND ("
            "COALESCE(json_extract(i.source_meta_json, '$.has_article'), 0) IN (1, '1', 'true', 'True') "
            "OR TRIM(COALESCE(json_extract(i.source_meta_json, '$.article_title'), '')) != ''"
            "))"
        )
        legacy_video = (
            "(i.duration_sec > 0 OR (json_valid(i.source_meta_json) AND ("
            "COALESCE(json_extract(i.source_meta_json, '$.has_video'), 0) IN (1, '1', 'true', 'True') "
            "OR COALESCE(CAST(json_extract(i.source_meta_json, '$.video_count') AS INTEGER), 0) > 0 "
            "OR COALESCE(CAST(json_extract(i.source_meta_json, '$.video_duration_sec') AS INTEGER), 0) > 0"
            ")))"
        )
        legacy_quote = (
            "(json_valid(i.source_meta_json) AND ("
            "COALESCE(json_extract(i.source_meta_json, '$.has_quote'), 0) IN (1, '1', 'true', 'True') "
            "OR TRIM(COALESCE(json_extract(i.source_meta_json, '$.quoted_url'), '')) != '' "
            "OR TRIM(COALESCE(json_extract(i.source_meta_json, '$.quoted_handle'), '')) != '' "
            "OR TRIM(COALESCE(json_extract(i.source_meta_json, '$.quoted_author'), '')) != ''"
            "))"
        )
        legacy_link = (
            "(json_valid(i.source_meta_json) AND ("
            "COALESCE(CAST(json_extract(i.source_meta_json, '$.expanded_links_count') AS INTEGER), 0) > 0 "
            "OR (COALESCE(json_type(i.source_meta_json, '$.external_links'), '') = 'array' "
            "AND COALESCE(json_array_length(i.source_meta_json, '$.external_links'), 0) > 0)"
            "))"
        )
        legacy_map = {
            "article": legacy_article,
            "video": legacy_video,
            "quote": legacy_quote,
            "link": legacy_link,
            "post": f"NOT ({legacy_article} OR {legacy_video} OR {legacy_quote} OR {legacy_link})",
        }
        sql = (
            f"(i.platform = 'x' AND ("
            f"({has_explicit} AND {explicit_match}) "
            f"OR (NOT {has_explicit} AND {legacy_map[x_type]})"
            f"))"
        )
        return sql, [x_type, x_type]

    @staticmethod
    def _metadata(raw: str) -> dict[str, Any]:
        try:
            data = json.loads(raw or "{}")
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}

    @staticmethod
    def _parse_judgment_obj(raw: str) -> dict[str, Any] | None:
        if not raw or not str(raw).strip():
            return None
        try:
            data = json.loads(str(raw))
        except ValueError:
            return None
        if not isinstance(data, dict) or not data:
            return None
        return data

    def _build_item_filters(
        self,
        *,
        platform: str | None = None,
        folder_id: int | None = None,
        folder_slug: str | None = None,
        deleted: bool = False,
        author: str | None = None,
        stage: str | None = None,
        classified: str | None = None,
        teardown: str | None = None,
        x_type: str | None = None,
        unread_only: bool = False,
        has_skill: bool = False,
        status: str | None = None,
        query: str | None = None,
        include_transcript_index: bool = True,
        include_folder_name: bool = True,
    ) -> tuple[list[str], str, list[Any]]:
        conditions = ["i.deleted_at IS NOT NULL" if deleted else "i.deleted_at IS NULL"]
        if stage:
            stages = {
                "link": "i.raw_text = '' AND i.transcript_path = ''",
                "source": "(i.raw_text != '' OR i.transcript_path != '')",
                "analysis": "(i.structured_md != '' OR i.fact_check_md != '' OR i.deconstruct_md != '')",
                "skill": "s.id IS NOT NULL",
            }
            if stage not in stages:
                raise ValueError("Invalid stage")
            conditions.append(stages[stage])
        if classified:
            clean_cls = classified.strip().lower()
            if clean_cls not in ("all", "yes", "no"):
                raise ValueError("Field 'classified' must be all, yes, or no")
            if clean_cls == "yes":
                conditions.append("i.folder_id IS NOT NULL")
            elif clean_cls == "no":
                conditions.append("i.folder_id IS NULL")
        if teardown:
            clean_td = teardown.strip().lower()
            if clean_td not in ("all", "yes", "no"):
                raise ValueError("Field 'teardown' must be all, yes, or no")
            if clean_td == "yes":
                conditions.append("(i.deconstruct_status = 'done' AND i.deconstruct_md != '')")
            elif clean_td == "no":
                conditions.append("NOT (i.deconstruct_status = 'done' AND i.deconstruct_md != '')")
        params: list[Any] = []
        joins = [
            "LEFT JOIN folders f ON f.id = i.folder_id",
            "LEFT JOIN skills s ON s.item_id = i.id",
        ]
        if include_transcript_index:
            joins.append("LEFT JOIN item_transcripts t ON t.item_id = i.id")

        if author is not None:
            conditions.append("i.author = ?")
            params.append(author)
        if query and query.strip():
            term = unicodedata.normalize("NFKC", query).strip()[:200]
            fts_expr = _fts_query(term)
            # Unified hybrid search: FTS5 prefix hits PLUS literal LIKE infixes across ALL columns.
            # Never shortcut on term.isascii() because unicode61 glues CJK+ASCII (e.g. "星辰AI") into one token.
            columns = [
                "title",
                "author",
                "summary",
                "raw_text",
                "structured_md",
                "fact_check_md",
                "deconstruct_md",
                "personal_note",
                "url",
            ]
            if include_folder_name:
                columns.append("folder_name")
            alternatives: list[str] = []
            if fts_expr:
                alternatives.append("i.id IN (SELECT rowid FROM items_fts WHERE items_fts MATCH ?)")
                params.append(fts_expr)
            terms = split_search_terms(term)
            clauses: list[str] = []
            for word in terms:
                escaped = escape_sql_like(word, escape_char="!")
                matches = [f"i.{col} LIKE ? ESCAPE '!'" for col in columns]
                matches.append(
                    "CASE WHEN json_valid(i.source_meta_json) THEN "
                    "json_extract(i.source_meta_json, '$.tags') END LIKE ? ESCAPE '!'"
                )
                if include_transcript_index:
                    matches.append("COALESCE(t.content, '') LIKE ? ESCAPE '!'")
                clauses.append("(" + " OR ".join(matches) + ")")
                params.extend([f"%{escaped}%"] * len(matches))
            if clauses:
                alternatives.append("(" + " AND ".join(clauses) + ")")
            compact_term = compact_search_text(term)
            if len(compact_term) >= 2:
                esc_compact = escape_sql_like(compact_term, escape_char="!")
                alternatives.append(
                    "(REPLACE(LOWER(i.author), ' ', '') LIKE ? ESCAPE '!' "
                    "OR REPLACE(LOWER(i.title), ' ', '') LIKE ? ESCAPE '!')"
                )
                params.extend([f"%{esc_compact}%", f"%{esc_compact}%"])
            if alternatives:
                conditions.append("(" + " OR ".join(alternatives) + ")")

        if platform and platform != "all":
            plat_low = platform.strip().lower()
            if plat_low == "podcast":
                conditions.append("i.platform IN ('xiaoyuzhou', 'podcast_rss')")
            elif plat_low in ("wechat", "wechat_mp"):
                conditions.append("LOWER(i.platform) IN ('wechat', 'wechat_mp')")
            else:
                conditions.append("i.platform = ?")
                params.append(platform)
        if x_type:
            clean_xt = x_type.strip().lower()
            if clean_xt != "all":
                if clean_xt not in X_CONTENT_TYPES_SET:
                    raise ValueError("Field 'x_type' must be all, article, video, quote, link, or post")
                xt_sql, xt_params = self._x_type_sql_condition(clean_xt)
                conditions.append(xt_sql)
                params.extend(xt_params)
        if folder_id == 0:
            conditions.append("i.folder_id IS NULL")
        elif folder_id is not None:
            conditions.append("i.folder_id = ?")
            params.append(int(folder_id))
        if folder_slug:
            conditions.append("f.slug = ?")
            params.append(folder_slug)
        if unread_only:
            conditions.append("i.is_read = 0")
        if has_skill:
            conditions.append("s.id IS NOT NULL")
        if status:
            norm = normalize_item_status(status)
            if norm == "queued":
                conditions.append("i.status IN ('queued', 'pending')")
            elif norm == "ready":
                conditions.append("i.status IN ('ready', 'processed')")
            elif norm == "failed":
                conditions.append("i.status IN ('failed', 'error')")
            else:
                conditions.append("i.status = ?")
                params.append(norm)

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        return joins, where_sql, params

    def list_creators(self, **filters: Any) -> list[dict[str, Any]]:
        raw_query = str(filters.get("query") or "").strip()
        with self.connect() as conn:
            has_t = self._has_table(conn, "item_transcripts") if self.read_only else True
            has_fn = ("folder_name" in self._items_columns(conn)) if self.read_only else True
            joins, where, params = self._build_item_filters(
                **filters,
                include_transcript_index=has_t,
                include_folder_name=has_fn,
            )
            rows = conn.execute(f"""
                SELECT i.platform, i.author, COUNT(*) AS item_count, SUM(1-i.is_read) AS unread_count,
                       MAX(i.created_at) AS latest_at
                FROM items i {' '.join(joins)} {where} AND TRIM(i.author) != ''
                GROUP BY i.platform, i.author
                ORDER BY item_count DESC, latest_at DESC, i.author, i.platform
            """, params)
            results = [dict(row) for row in rows]
        if raw_query:
            q_norm = normalize_search_text(raw_query)
            q_compact = compact_search_text(raw_query)
            q_terms = split_search_terms(raw_query)
            # Python's Timsort is stable, so the SQL order (latest_at DESC, author ASC, platform ASC)
            # is preserved as tie-breaker inside identical (match_tier, item_count) buckets.
            results.sort(
                key=lambda r: (
                    -match_tier_score(q_norm, q_compact, q_terms, r.get("author")),
                    -int(r.get("item_count") or 0),
                )
            )
        return results

    def count_x_types(
        self,
        *,
        folder_id: int | None = None,
        folder_slug: str | None = None,
        deleted: bool = False,
        author: str | None = None,
        stage: str | None = None,
        classified: str | None = None,
        teardown: str | None = None,
        unread_only: bool = False,
        has_skill: bool = False,
        status: str | None = None,
        query: str | None = None,
    ) -> dict[str, int]:
        """Count X items per content type (article/video/quote/link/post) under current non-x_type filters."""
        counts: dict[str, int] = {"all": 0, "article": 0, "video": 0, "quote": 0, "link": 0, "post": 0}
        with self.connect() as conn:
            has_t = self._has_table(conn, "item_transcripts") if self.read_only else True
            cols = self._items_columns(conn) if self.read_only else {"duration_sec", "folder_name"}
            joins, where_sql, params = self._build_item_filters(
                platform="x",
                folder_id=folder_id,
                folder_slug=folder_slug,
                deleted=deleted,
                author=author,
                stage=stage,
                classified=classified,
                teardown=teardown,
                unread_only=unread_only,
                has_skill=has_skill,
                status=status,
                query=query,
                include_transcript_index=has_t,
                include_folder_name="folder_name" in cols,
            )
            dur_expr = "i.duration_sec" if "duration_sec" in cols else "0 AS duration_sec"
            rows = conn.execute(
                f"SELECT DISTINCT i.id, {dur_expr}, i.source_meta_json FROM items i {' '.join(joins)} {where_sql}",
                params,
            ).fetchall()
        counts["all"] = len(rows)
        for row in rows:
            meta = self._metadata(str(row["source_meta_json"] or "{}"))
            _, types = self._resolve_x_content_types(meta, duration_sec=int(row["duration_sec"] or 0))
            for xt in types:
                if xt in counts:
                    counts[xt] += 1
        return counts

    def count_items(
        self,
        *,
        platform: str | None = None,
        folder_id: int | None = None,
        folder_slug: str | None = None,
        deleted: bool = False,
        author: str | None = None,
        stage: str | None = None,
        classified: str | None = None,
        teardown: str | None = None,
        x_type: str | None = None,
        unread_only: bool = False,
        has_skill: bool = False,
        status: str | None = None,
        query: str | None = None,
    ) -> int:
        with self.connect() as conn:
            has_t = self._has_table(conn, "item_transcripts") if self.read_only else True
            has_fn = ("folder_name" in self._items_columns(conn)) if self.read_only else True
            joins, where_sql, params = self._build_item_filters(
                platform=platform,
                folder_id=folder_id,
                folder_slug=folder_slug,
                deleted=deleted, author=author, stage=stage,
                classified=classified, teardown=teardown,
                x_type=x_type,
                unread_only=unread_only,
                has_skill=has_skill,
                status=status,
                query=query,
                include_transcript_index=has_t,
                include_folder_name=has_fn,
            )
            sql = f"SELECT COUNT(DISTINCT i.id) FROM items i {' '.join(joins)} {where_sql}"
            return int(conn.execute(sql, params).fetchone()[0])

    def list_items(
        self,
        *,
        platform: str | None = None,
        folder_id: int | None = None,
        folder_slug: str | None = None,
        deleted: bool = False,
        author: str | None = None,
        stage: str | None = None,
        classified: str | None = None,
        teardown: str | None = None,
        x_type: str | None = None,
        unread_only: bool = False,
        has_skill: bool = False,
        status: str | None = None,
        query: str | None = None,
        sort: str = "updated",
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        limit = validate_limit(limit, default=50, minimum=1, maximum=200)
        offset = validate_offset(offset, default=0)
        has_query = bool(query and query.strip())
        order = {
            "updated": "i.updated_at DESC",
            "newest": "i.created_at DESC",
            "oldest": "i.created_at",
            "title": "i.title COLLATE NOCASE",
            "removed": "i.deleted_at DESC",
            "unread_first": "i.is_read ASC, i.updated_at DESC",
            "relevance": "i.updated_at DESC",
        }.get(sort)
        if not order:
            raise ValueError("Unknown sort")
        order_params: list[Any] = []
        if sort == "relevance" and has_query:
            q_norm = normalize_search_text(query)
            q_compact = compact_search_text(query)
            esc_norm = escape_sql_like(q_norm, escape_char="!")
            esc_compact = escape_sql_like(q_compact, escape_char="!")
            like_prefix = f"{esc_norm}%"
            like_sub = f"%{esc_norm}%"
            like_compact = f"%{esc_compact}%"
            order = (
                "CASE "
                "WHEN LOWER(TRIM(i.author)) = ? THEN 100 "
                "WHEN LOWER(TRIM(i.title)) = ? THEN 95 "
                "WHEN LOWER(TRIM(i.author)) LIKE ? ESCAPE '!' THEN 85 "
                "WHEN LOWER(TRIM(i.title)) LIKE ? ESCAPE '!' THEN 80 "
                "WHEN LOWER(i.title) LIKE ? ESCAPE '!' OR REPLACE(LOWER(i.title), ' ', '') LIKE ? ESCAPE '!' THEN 65 "
                "WHEN LOWER(i.author) LIKE ? ESCAPE '!' OR REPLACE(LOWER(i.author), ' ', '') LIKE ? ESCAPE '!' THEN 60 "
                "WHEN LOWER(i.summary) LIKE ? ESCAPE '!' OR LOWER(i.personal_note) LIKE ? ESCAPE '!' "
                "OR LOWER(COALESCE(CASE WHEN json_valid(i.source_meta_json) THEN "
                "json_extract(i.source_meta_json, '$.tags') END, '')) LIKE ? ESCAPE '!' THEN 40 "
                "ELSE 25 END DESC, i.updated_at DESC"
            )
            order_params = [
                q_norm,
                q_norm,
                like_prefix,
                like_prefix,
                like_sub,
                like_compact,
                like_sub,
                like_compact,
                like_sub,
                like_sub,
                like_sub,
            ]
        with self.connect() as conn:
            has_t = self._has_table(conn, "item_transcripts") if self.read_only else True
            cols = (
                self._items_columns(conn)
                if self.read_only
                else {
                    "pattern",
                    "last_error",
                    "processing_started_at",
                    "likes",
                    "collects",
                    "shares",
                    "comments",
                    "views",
                    "is_favorite",
                    "storyboard_md",
                    "judgment_json",
                    "folder_name",
                }
            )
            joins, where_sql, params = self._build_item_filters(
                platform=platform,
                folder_id=folder_id,
                folder_slug=folder_slug,
                deleted=deleted, author=author, stage=stage,
                classified=classified, teardown=teardown,
                x_type=x_type,
                unread_only=unread_only,
                has_skill=has_skill,
                status=status,
                query=query,
                include_transcript_index=has_t,
                include_folder_name="folder_name" in cols,
            )
            pattern_expr = "i.pattern" if "pattern" in cols else "'default' AS pattern"
            error_expr = "i.last_error" if "last_error" in cols else "'' AS last_error"
            started_expr = "i.processing_started_at" if "processing_started_at" in cols else "'' AS processing_started_at"
            metric_exprs = ", ".join(
                f"i.{mc}" if mc in cols else f"0 AS {mc}"
                for mc in ("likes", "collects", "shares", "comments", "views")
            )
            fav_expr = "i.is_favorite" if "is_favorite" in cols else "CASE WHEN i.deleted_at IS NULL THEN 1 ELSE 0 END AS is_favorite"
            storyboard_expr = "(i.storyboard_md != '') AS has_storyboard" if "storyboard_md" in cols else "0 AS has_storyboard"
            judgment_expr = (
                "(i.judgment_json NOT IN ('', '{}') OR i.fact_check_md != '') AS has_judgment"
                if "judgment_json" in cols
                else "(i.fact_check_md != '') AS has_judgment"
            )
            match_cols = ""
            if has_query:
                t_col = "COALESCE(t.content, '') AS _match_transcript" if has_t else "'' AS _match_transcript"
                match_cols = (
                    f", {t_col}, i.raw_text AS _match_raw, i.personal_note AS _match_note, "
                    "i.structured_md AS _match_structured, i.fact_check_md AS _match_fact, i.deconstruct_md AS _match_deconstruct"
                )
            sql = f"""
            SELECT
                i.id, i.url, i.canonical_url, i.platform, i.title, i.author, i.summary,
                i.cover_url, i.audio_url, i.duration_sec, {metric_exprs}, {fav_expr},
                i.folder_id, i.folder_locked,
                i.is_read, i.status, {pattern_expr}, {error_expr}, {started_expr},
                i.content_route, i.deconstruct_status,
                i.created_at, i.updated_at, i.deleted_at,
                i.transcript_path AS _transcript_path,
                (i.transcript_path != '') AS has_transcript,
                (i.raw_text != '' OR i.transcript_path != '') AS has_source,
                (i.deconstruct_md != '') AS has_deconstruct,
                (i.deconstruct_status = 'done' AND i.deconstruct_md != '') AS has_teardown,
                substr(i.personal_note, 1, 180) AS note_preview,
                i.source_meta_json AS _source_meta_json,
                (i.structured_md != '') AS has_structured,
                (i.fact_check_md != '') AS has_fact_check,
                {storyboard_expr},
                {judgment_expr},
                f.slug AS folder_slug, f.name AS folder_name, f.icon AS folder_icon,
                s.slug AS skill_slug, s.name AS skill_name
                {match_cols}
            FROM items i
            {' '.join(joins)}
            {where_sql}
            ORDER BY {order}, i.id DESC
            LIMIT ? OFFSET ?
            """
            params.extend([*order_params, limit, offset])
            rows = conn.execute(sql, params).fetchall()
        results: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            if has_query:
                transcript_text = d.pop("_match_transcript", "") or ""
                raw_text = d.pop("_match_raw", "") or ""
                note_text = d.pop("_match_note", "") or ""
                analysis_text = "\n".join(
                    part for part in (
                        d.pop("_match_structured", "") or "",
                        d.pop("_match_fact", "") or "",
                        d.pop("_match_deconstruct", "") or "",
                    ) if part
                )
                quote, field_name, line_no = self._extract_match_quote(
                    query or "",
                    [
                        ("transcript", transcript_text),
                        ("raw_text", raw_text),
                        ("personal_note", note_text),
                        ("summary", str(d.get("summary") or "")),
                        ("analysis", analysis_text),
                        ("title", str(d.get("title") or "")),
                        ("author", str(d.get("author") or "")),
                    ],
                )
                if quote:
                    d["match_quote"] = quote
                    d["match_field"] = field_name
                    d["match_line"] = line_no
            d["pattern"] = d.get("pattern") or "default"
            d["last_error"] = d.get("last_error") or ""
            for mc in ("likes", "collects", "shares", "comments", "views", "duration_sec"):
                raw_v = d.get(mc)
                d[mc] = int(raw_v) if isinstance(raw_v, (int, float)) and not isinstance(raw_v, bool) else 0
            d["is_favorite"] = 1 if (d.get("is_favorite") and not d.get("deleted_at")) else 0
            meta = self._metadata(str(d.pop("_source_meta_json", "{}") or "{}"))
            raw_tpath = str(d.pop("_transcript_path", "") or "").strip()
            d["has_transcript"] = self._compute_has_transcript(
                transcript_path=raw_tpath,
                platform=str(d.get("platform") or ""),
                duration_sec=int(d.get("duration_sec") or 0),
                meta=meta,
            )
            raw_tags = meta.get("tags")
            d["tags"] = raw_tags if isinstance(raw_tags, list) else []
            d["has_skill"] = bool(d.get("skill_slug"))
            d["has_structured"] = bool(d.get("has_structured"))
            d["has_storyboard"] = bool(d.get("has_storyboard"))
            d["has_fact_check"] = bool(d.get("has_fact_check"))
            d["has_judgment"] = bool(d.get("has_judgment"))
            d["has_teardown"] = bool(d.get("has_teardown"))
            d["classify_reason"] = str(meta.get("classify_reason") or "")
            raw_conf = meta.get("classify_confidence")
            d["classify_confidence"] = (
                float(raw_conf) if isinstance(raw_conf, (int, float)) and not isinstance(raw_conf, bool) else None
            )
            d["classified_at"] = str(meta.get("classified_at") or "")
            d["structure_model"] = str(meta.get("structure_model") or "")
            d["structure_at"] = str(meta.get("structure_at") or "")
            d["storyboard_model"] = str(meta.get("storyboard_model") or "")
            d["storyboard_at"] = str(meta.get("storyboard_at") or "")
            d["teardown_model"] = str(meta.get("teardown_model") or "")
            d["teardown_at"] = str(meta.get("teardown_at") or "")
            if str(d.get("platform") or "").strip().lower() == "x":
                x_primary, x_types = self._resolve_x_content_types(meta, duration_sec=d["duration_sec"])
                d["x_content_type"] = x_primary
                d["x_types"] = x_types
            else:
                d["x_content_type"] = ""
                d["x_types"] = []
            kf_name, kf_url = self._resolve_keyframes_asset(meta)
            d["keyframes_grid"] = kf_name
            d["keyframes_url"] = kf_url
            d["has_keyframes"] = bool(kf_url)
            d["transcript_status"] = str(meta.get("transcript_status") or "")
            results.append(d)
        return results

    def _personal_path(self, item_id: int) -> Path:
        # A dedicated subdirectory prevents collisions with any AI-generated slug.
        root = self.config.notes_dir / "personal"
        path = root / f"{int(item_id)}.md"
        if root.is_symlink() or path.is_symlink() or self.config.notes_dir.is_symlink():
            raise ValueError("Personal note cannot use a symlink")
        return self._safe_note_path(str(path.absolute()))

    def update_item_user_fields(
        self,
        item_id: int,
        *,
        is_read: bool | None = None,
        is_favorite: bool | None = None,
        folder_id: int | None = None,
        folder_name: str | None = None,
        lock_folder: bool = True,
        folder_locked: bool | None = None,
        personal_note: str | None = None,
        tags: list[str] | None = None,
        deleted: bool | None = None,
        source_link: str | None = None,
    ) -> dict[str, Any] | None:
        """Change only requested fields. Serialize note exports and metadata merges with AI writers."""
        with self._file_transaction() as (conn, write):
            row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
            if not row:
                return None
            changes: dict[str, Any] = {}
            if is_read is not None:
                changes["is_read"] = int(is_read)
            if folder_id is not None or folder_name is not None:
                if folder_id is not None and folder_name is not None:
                    raise ValueError("Use either folder_id or folder_name")
                if folder_name:
                    found = conn.execute("SELECT id FROM folders WHERE name = ?", (folder_name.strip(),)).fetchone()
                    if not found:
                        raise ValueError("Unknown folder")
                    folder_id = found["id"]
                if folder_id and not conn.execute("SELECT 1 FROM folders WHERE id = ?", (folder_id,)).fetchone():
                    raise ValueError("Unknown folder")
                changes["folder_id"] = folder_id or None
                if folder_locked is not None:
                    changes["folder_locked"] = int(folder_locked)
                elif lock_folder:
                    changes["folder_locked"] = 1
            elif folder_locked is not None:
                changes["folder_locked"] = int(folder_locked)
            if is_favorite is not None and deleted is None:
                deleted = not bool(is_favorite)
            if deleted is not None:
                if deleted and row["status"] == "processing":
                    raise RuntimeError("Item is still processing")
                changes["deleted_at"] = (row["deleted_at"] or utc_now_precise()) if deleted else None
                changes["is_favorite"] = 0 if deleted else 1
            if tags is not None or source_link is not None:
                meta = self._metadata(row["source_meta_json"])
                if tags is not None:
                    meta["tags"] = tags
                # Presentation override only. Keep sync identity and all network fetch targets intact.
                if source_link is not None:
                    link = source_link.strip()
                    if link:
                        if len(link) > 4096 or not is_safe_http_url(link):
                            raise ValueError("Expected an HTTP(S) link without credentials")
                        meta["source_link"] = link
                    else:
                        meta.pop("source_link", None)
                changes["source_meta_json"] = json.dumps(meta, ensure_ascii=False)
            if personal_note is not None:
                changes["personal_note"] = normalize_markdown(personal_note)
            if changes:
                changes["updated_at"] = utc_now_precise()
                sets = ", ".join(f"{key} = ?" for key in changes)
                conn.execute(f"UPDATE items SET {sets} WHERE id = ?", (*changes.values(), item_id))
                if personal_note is not None:
                    write(self._personal_path(item_id), changes["personal_note"].encode("utf-8"))
        return self.get_item(item_id)

    def save_ai_results(
        self,
        item_id: int,
        *,
        content_route: str,
        summary: str,
        structured_md: str,
        fact_check_md: str,
        deconstruct_md: str,
        deconstruct_status: str,
        suggested_folder_slug: str | None = None,
        status: str = "ready",
        pattern: str | None = None,
        error_message: str | None = None,
        expected_claim_token: str | None = None,
        extra_meta: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Persist AI pipeline output while strictly respecting folder_locked=1 and claim_token fencing."""
        structured_md = normalize_markdown(structured_md)
        fact_check_md = normalize_markdown(fact_check_md)
        deconstruct_md = normalize_markdown(deconstruct_md)
        norm_status = normalize_item_status(status)
        err_text = redact_error(error_message or "").strip()
        for attempt in range(6):
            now = utc_now_precise()
            try:
                with self.connect() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    current = conn.execute(
                        "SELECT folder_id, folder_locked, pattern, status, processing_started_at, claim_token, source_meta_json FROM items WHERE id = ?",
                        (item_id,),
                    ).fetchone()
                    if not current:
                        if expected_claim_token is not None:
                            raise StaleClaimError(
                                f"Stale claim token for missing item {item_id}; refusing to save results"
                            )
                        return None
                    if expected_claim_token is not None and (
                        str(current["status"] or "") != "processing"
                        or str(current["claim_token"] or "") != expected_claim_token
                    ):
                        raise StaleClaimError(
                            f"Stale claim token for item {item_id}; refusing to overwrite newer worker state"
                        )
                    new_folder_id = current["folder_id"]
                    if not current["folder_locked"] and suggested_folder_slug:
                        folder_row = conn.execute(
                            "SELECT id FROM folders WHERE slug = ?",
                            (suggested_folder_slug,),
                        ).fetchone()
                        if folder_row:
                            new_folder_id = folder_row["id"]

                    meta_json = current["source_meta_json"] or "{}"
                    try:
                        meta = json.loads(meta_json)
                        if not isinstance(meta, dict):
                            meta = {}
                    except json.JSONDecodeError:
                        meta = {}
                    if err_text:
                        meta["last_error"] = err_text
                    else:
                        meta.pop("last_error", None)
                    if extra_meta:
                        for mk, mv in extra_meta.items():
                            if mv is None:
                                meta.pop(mk, None)
                            else:
                                meta[mk] = mv

                    next_pattern = (
                        pattern.strip().lower()
                        if pattern and pattern.strip()
                        else (current["pattern"] or "default")
                    )
                    next_started = (
                        (str(current["processing_started_at"] or "") or now)
                        if norm_status == "processing"
                        else ""
                    )
                    next_claim_token = (
                        (expected_claim_token or str(current["claim_token"] or ""))
                        if norm_status == "processing"
                        else ""
                    )
                    where_sql = (
                        "WHERE id = ? AND status = 'processing' AND claim_token = ?"
                        if expected_claim_token is not None
                        else "WHERE id = ?"
                    )
                    params: list[Any] = [
                        content_route,
                        summary,
                        structured_md,
                        fact_check_md,
                        deconstruct_md,
                        deconstruct_status,
                        new_folder_id,
                        norm_status,
                        next_pattern,
                        err_text,
                        next_started,
                        next_claim_token,
                        json.dumps(meta, ensure_ascii=False),
                        now,
                        item_id,
                    ]
                    if expected_claim_token is not None:
                        params.append(expected_claim_token)

                    cur = conn.execute(
                        f"""
                        UPDATE items
                        SET content_route = ?,
                            summary = ?,
                            structured_md = ?,
                            fact_check_md = ?,
                            deconstruct_md = ?,
                            deconstruct_status = ?,
                            folder_id = ?,
                            status = ?,
                            pattern = ?,
                            last_error = ?,
                            processing_started_at = ?,
                            claim_token = ?,
                            source_meta_json = ?,
                            updated_at = ?
                        {where_sql}
                        """,
                        params,
                    )
                    if expected_claim_token is not None and int(cur.rowcount or 0) == 0:
                        raise StaleClaimError(
                            f"Stale claim token for item {item_id}; refusing to overwrite newer worker state"
                        )
                self._run_action_probe_hook(item_id)
                return self.get_item(item_id)
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < 5:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Failed to save AI results after retries")

    def mark_item_status(
        self,
        item_id: int,
        *,
        status: str,
        error_message: str = "",
        pattern: str | None = None,
        expected_claim_token: str | None = None,
    ) -> dict[str, Any] | None:
        """Update item processing status, last_error, optional pattern, and lease timestamp."""
        norm_status = normalize_item_status(status)
        err_text = redact_error(error_message or "").strip()
        for attempt in range(6):
            now = utc_now_precise()
            try:
                with self.connect() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    current = conn.execute(
                        "SELECT status, pattern, processing_started_at, claim_token, source_meta_json FROM items WHERE id = ?",
                        (item_id,),
                    ).fetchone()
                    if not current:
                        if expected_claim_token is not None:
                            raise StaleClaimError(
                                f"Stale claim token for missing item {item_id}; refusing status update"
                            )
                        return None
                    if expected_claim_token is not None and (
                        str(current["status"] or "") != "processing"
                        or str(current["claim_token"] or "") != expected_claim_token
                    ):
                        raise StaleClaimError(
                            f"Stale claim token for item {item_id}; refusing to overwrite newer worker status"
                        )
                    try:
                        meta = json.loads(current["source_meta_json"] or "{}")
                        if not isinstance(meta, dict):
                            meta = {}
                    except json.JSONDecodeError:
                        meta = {}
                    if err_text:
                        meta["last_error"] = err_text
                    else:
                        meta.pop("last_error", None)
                    next_pattern = (
                        pattern.strip().lower()
                        if pattern and pattern.strip()
                        else (current["pattern"] or "default")
                    )
                    next_started = (
                        (str(current["processing_started_at"] or "") or now)
                        if norm_status == "processing"
                        else ""
                    )
                    next_claim_token = (
                        (expected_claim_token or str(current["claim_token"] or ""))
                        if norm_status == "processing"
                        else ""
                    )
                    where_sql = (
                        "WHERE id = ? AND status = 'processing' AND claim_token = ?"
                        if expected_claim_token is not None
                        else "WHERE id = ?"
                    )
                    params: list[Any] = [
                        norm_status,
                        next_pattern,
                        err_text,
                        next_started,
                        next_claim_token,
                        json.dumps(meta, ensure_ascii=False),
                        now,
                        item_id,
                    ]
                    if expected_claim_token is not None:
                        params.append(expected_claim_token)
                    cur = conn.execute(
                        f"""
                        UPDATE items
                        SET status = ?, pattern = ?, last_error = ?, processing_started_at = ?, claim_token = ?, source_meta_json = ?, updated_at = ?
                        {where_sql}
                        """,
                        params,
                    )
                    if expected_claim_token is not None and int(cur.rowcount or 0) == 0:
                        raise StaleClaimError(
                            f"Stale claim token for item {item_id}; refusing to overwrite newer worker status"
                        )
                return self.get_item(item_id)
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < 5:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Failed to mark item status after retries")

    def reclaim_stale_processing(
        self,
        *,
        stale_after_sec: float = DEFAULT_PROCESSING_LEASE_SEC,
        error_message: str = "Processing lease expired (reclaimed stale worker lock)",
    ) -> int:
        """Transition expired 'processing' rows back to 'failed' so they never stay stuck as zombies."""
        error_message = redact_error(error_message)
        for attempt in range(6):
            now_dt = datetime.now(timezone.utc)
            now = utc_now_precise()
            reclaimed = 0
            try:
                with self.connect() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    rows = conn.execute(
                        "SELECT id, processing_started_at, claim_token, updated_at, source_meta_json FROM items WHERE status = 'processing'"
                    ).fetchall()
                    for row in rows:
                        if not _is_processing_stale(
                            str(row["processing_started_at"] or ""),
                            str(row["updated_at"] or ""),
                            now_dt=now_dt,
                            stale_after_sec=stale_after_sec,
                        ):
                            continue
                        try:
                            meta = json.loads(row["source_meta_json"] or "{}")
                            if not isinstance(meta, dict):
                                meta = {}
                        except json.JSONDecodeError:
                            meta = {}
                        meta["last_error"] = error_message
                        cur = conn.execute(
                            """
                            UPDATE items
                            SET status = 'failed', last_error = ?, processing_started_at = '', claim_token = '', source_meta_json = ?, updated_at = ?
                            WHERE id = ? AND status = 'processing' AND processing_started_at = ? AND claim_token = ?
                            """,
                            (
                                error_message,
                                json.dumps(meta, ensure_ascii=False),
                                now,
                                row["id"],
                                str(row["processing_started_at"] or ""),
                                str(row["claim_token"] or ""),
                            ),
                        )
                        reclaimed += int(cur.rowcount or 0)
                return reclaimed
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < 5:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Failed to reclaim stale processing items after retries")

    def renew_processing_lease(self, item_id: int, *, claim_token: str) -> bool:
        """Extend an active worker's processing lease when its claim_token still owns the item."""
        if not claim_token:
            return False
        for attempt in range(6):
            now = utc_now_precise()
            try:
                with self.connect() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    cur = conn.execute(
                        """
                        UPDATE items
                        SET processing_started_at = ?, updated_at = ?
                        WHERE id = ? AND status = 'processing' AND claim_token = ?
                        """,
                        (now, now, item_id, claim_token),
                    )
                    return int(cur.rowcount or 0) > 0
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < 5:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
        return False

    def verify_claim_token(self, item_id: int, claim_token: str) -> bool:
        """Check whether item_id is currently processing under the given claim_token."""
        if not claim_token:
            return False
        with self.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM items WHERE id = ? AND status = 'processing' AND claim_token = ?",
                (item_id, claim_token),
            ).fetchone()
        return row is not None

    def claim_item_for_processing(
        self,
        item_id: int,
        *,
        allowed_statuses: Sequence[str] | None = None,
        allow_any_status: bool = False,
        pattern: str | None = None,
        stale_after_sec: float = DEFAULT_PROCESSING_LEASE_SEC,
        force: bool = False,
    ) -> dict[str, Any] | None:
        """Atomically claim an item (or reclaim an expired/forced processing lease) by setting status='processing' and a fresh claim_token."""
        allowed = tuple(allowed_statuses or ("queued", "pending"))
        for attempt in range(6):
            now_dt = datetime.now(timezone.utc)
            now = utc_now_precise()
            lease_started = now
            claim_token = uuid.uuid4().hex
            try:
                with self.connect() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    row = conn.execute(
                        "SELECT id, status, pattern, last_error, processing_started_at, claim_token, updated_at, source_meta_json FROM items WHERE id = ? AND deleted_at IS NULL",
                        (item_id,),
                    ).fetchone()
                    if not row:
                        return None
                    cur_status = str(row["status"] or "")
                    cur_pattern = str(row["pattern"] or "default")
                    cur_last_error = str(row["last_error"] or "")
                    old_started = str(row["processing_started_at"] or "")
                    old_claim_token = str(row["claim_token"] or "")
                    prev_state = {
                        "status": cur_status,
                        "pattern": cur_pattern,
                        "last_error": cur_last_error,
                    }
                    reclaiming_stale = False
                    if cur_status == "processing":
                        if not force and not _is_processing_stale(
                            old_started,
                            str(row["updated_at"] or ""),
                            now_dt=now_dt,
                            stale_after_sec=stale_after_sec,
                        ):
                            return None
                        reclaiming_stale = True
                    elif not allow_any_status and cur_status not in allowed:
                        return None

                    try:
                        meta = json.loads(row["source_meta_json"] or "{}")
                        if not isinstance(meta, dict):
                            meta = {}
                    except json.JSONDecodeError:
                        meta = {}
                    meta.pop("last_error", None)
                    next_pattern = (
                        pattern.strip().lower()
                        if pattern and pattern.strip()
                        else (row["pattern"] or "default")
                    )

                    if reclaiming_stale:
                        cur = conn.execute(
                            """
                            UPDATE items
                            SET status = 'processing', pattern = ?, last_error = '', processing_started_at = ?, claim_token = ?, source_meta_json = ?, updated_at = ?
                            WHERE id = ? AND status = 'processing' AND processing_started_at = ? AND claim_token = ?
                            """,
                            (next_pattern, lease_started, claim_token, json.dumps(meta, ensure_ascii=False), now, item_id, old_started, old_claim_token),
                        )
                    elif allow_any_status:
                        cur = conn.execute(
                            """
                            UPDATE items
                            SET status = 'processing', pattern = ?, last_error = '', processing_started_at = ?, claim_token = ?, source_meta_json = ?, updated_at = ?
                            WHERE id = ? AND status != 'processing'
                            """,
                            (next_pattern, lease_started, claim_token, json.dumps(meta, ensure_ascii=False), now, item_id),
                        )
                    else:
                        placeholders = ", ".join("?" for _ in allowed)
                        cur = conn.execute(
                            f"""
                            UPDATE items
                            SET status = 'processing', pattern = ?, last_error = '', processing_started_at = ?, claim_token = ?, source_meta_json = ?, updated_at = ?
                            WHERE id = ? AND status IN ({placeholders})
                            """,
                            (next_pattern, lease_started, claim_token, json.dumps(meta, ensure_ascii=False), now, item_id, *allowed),
                        )
                    if cur.rowcount == 0:
                        return None
                claimed_item = self.get_item(item_id, include_transcript=True)
                if not claimed_item or str(claimed_item.get("claim_token") or "") != claim_token:
                    return None
                claimed_item["_claimed_prev_state"] = prev_state
                return claimed_item
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < 5:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Failed to claim item for processing after retries")

    def list_queue_items(self, *, include_failed: bool = False, limit: int = 20) -> list[dict[str, Any]]:
        """List queued (and optionally failed/partial) items, strictly prioritizing queued over failed."""
        limit = validate_limit(limit, default=20, minimum=1, maximum=200)
        statuses = ("queued", "pending", "failed", "error", "partial") if include_failed else ("queued", "pending")
        placeholders = ", ".join("?" for _ in statuses)
        with self.connect() as conn:
            cols = self._items_columns(conn) if self.read_only else {"pattern", "last_error", "queue_priority"}
            pattern_expr = "i.pattern" if "pattern" in cols else "'default' AS pattern"
            error_expr = "i.last_error" if "last_error" in cols else "'' AS last_error"
            priority_col = "i.queue_priority" if "queue_priority" in cols else "0"
            rows = conn.execute(
                f"""
                SELECT
                    i.id, i.url, i.canonical_url, i.platform, i.title, i.author, i.summary,
                    i.status, {pattern_expr}, {error_expr}, {priority_col} AS queue_priority,
                    i.content_route, i.created_at, i.updated_at
                FROM items i
                WHERE i.deleted_at IS NULL AND i.status IN ({placeholders})
                ORDER BY
                    CASE WHEN i.status IN ('queued', 'pending') THEN 0 ELSE 1 END ASC,
                    CASE WHEN i.status IN ('queued', 'pending') THEN {priority_col} ELSE 0 END DESC,
                    CASE WHEN i.status IN ('queued', 'pending') THEN i.created_at ELSE i.updated_at END ASC,
                    i.id ASC
                LIMIT ?
                """,
                (*statuses, limit),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["pattern"] = d.get("pattern") or "default"
            d["last_error"] = d.get("last_error") or ""
            d["queue_priority"] = int(d.get("queue_priority") or 0)
            out.append(d)
        return out

    def get_queue_summary(self, *, limit: int = 50) -> dict[str, Any]:
        """Return queue counts across states plus lists of queued, processing, and failed items."""
        limit = validate_limit(limit, default=50, minimum=1, maximum=200)
        counts = {"queued": 0, "processing": 0, "ready": 0, "partial": 0, "failed": 0, "total": 0}
        with self.connect() as conn:
            cols = self._items_columns(conn) if self.read_only else {"pattern", "last_error", "queue_priority", "processing_started_at"}
            pattern_expr = "pattern" if "pattern" in cols else "'default' AS pattern"
            error_expr = "last_error" if "last_error" in cols else "'' AS last_error"
            priority_col = "queue_priority" if "queue_priority" in cols else "0"
            started_expr = "processing_started_at" if "processing_started_at" in cols else "'' AS processing_started_at"
            grouped = conn.execute("SELECT status, COUNT(*) AS cnt FROM items WHERE deleted_at IS NULL GROUP BY status").fetchall()
            for r in grouped:
                norm = normalize_item_status(r["status"])
                cnt = int(r["cnt"])
                counts["total"] += cnt
                if norm in counts:
                    counts[norm] += cnt

            def _fetch_group(statuses: tuple[str, ...], *, order_sql: str = "updated_at DESC, id DESC") -> list[dict[str, Any]]:
                ph = ", ".join("?" for _ in statuses)
                rows = conn.execute(
                    f"""
                    SELECT id, url, platform, title, status, {pattern_expr}, {error_expr},
                           {priority_col} AS queue_priority, {started_expr}, created_at, updated_at
                    FROM items
                    WHERE deleted_at IS NULL AND status IN ({ph})
                    ORDER BY {order_sql}
                    LIMIT ?
                    """,
                    (*statuses, limit),
                ).fetchall()
                res: list[dict[str, Any]] = []
                for row in rows:
                    d = dict(row)
                    d["status"] = normalize_item_status(d.get("status"))
                    d["pattern"] = d.get("pattern") or "default"
                    d["last_error"] = d.get("last_error") or ""
                    d["queue_priority"] = int(d.get("queue_priority") or 0)
                    d["processing_started_at"] = str(d.get("processing_started_at") or "")
                    res.append(d)
                return res

            queued_items = _fetch_group(
                ("queued", "pending"),
                order_sql="queue_priority DESC, created_at ASC, id ASC",
            )
            processing_items = _fetch_group(("processing",), order_sql="updated_at ASC, id ASC")
            failed_items = _fetch_group(("failed", "error"))
            partial_items = _fetch_group(("partial",))

        return {
            "counts": counts,
            "queued_items": queued_items,
            "processing_items": processing_items,
            "failed_items": failed_items,
            "partial_items": partial_items,
        }

    def delete_item(self, item_id: int) -> bool:
        return self.update_item_user_fields(item_id, deleted=True) is not None

    def empty_trash(self) -> int:
        """Purge only removed records and their managed files. Leave external exports alone."""
        staged: list[Path] = []
        with self.connect() as conn, contextlib.ExitStack() as rollback:
            conn.execute("BEGIN IMMEDIATE")
            ids = [r[0] for r in conn.execute("SELECT id FROM items WHERE deleted_at IS NOT NULL")]
            notes = self._safe_managed_dir(self.config.notes_dir, label="Notes")
            transcripts = self._safe_managed_dir(self.config.transcripts_dir, label="Transcripts")
            skills = self._safe_managed_dir(self.config.skills_dir, label="Skills")
            for item_id in ids:
                paths = [self._personal_path(item_id), transcripts / f"{item_id}.md.gz"]
                raw = conn.execute("SELECT source_meta_json FROM items WHERE id = ?", (item_id,)).fetchone()[0]
                name = Path(self._metadata(raw).get("archive_note_path") or "").name
                if name.startswith(f"{item_id}-") and name.endswith(".md"):
                    paths.append(notes / name)
                for row in conn.execute("SELECT slug, export_path FROM skills WHERE item_id = ?", (item_id,)):
                    path = skills / row["slug"] / "SKILL.md"
                    if SLUG_RE.fullmatch(row["slug"]) and not path.parent.is_symlink() and str(path) == row["export_path"]:
                        paths.append(path)
                # Move in-place so rollback can restore large files without buffering them in memory.
                for path in paths:
                    if path.is_file() and not path.is_symlink():
                        backup = path.with_name(f".purge-{uuid.uuid4().hex}")
                        _atomic_replace(path, backup)
                        rollback.callback(_atomic_replace, backup, path)
                        staged.append(backup)
            conn.execute("DELETE FROM skills WHERE item_id IN (SELECT id FROM items WHERE deleted_at IS NOT NULL)")
            conn.execute("DELETE FROM items WHERE deleted_at IS NOT NULL")
            conn.commit()
            rollback.pop_all()
        for backup in staged:
            backup.unlink(missing_ok=True)
        return len(ids)

    # --- Workspace Subdirectory Symlink Containment ---

    def _safe_managed_dir(self, dir_path: Path, *, label: str) -> Path:
        """Resolve a default workspace subdirectory and verify no component escapes data_dir via symlinks."""
        data_root = self.config.data_dir.resolve()
        try:
            rel = dir_path.relative_to(self.config.data_dir)
        except ValueError as exc:
            raise ValueError(f"{label} directory is outside workspace data_dir: {dir_path}") from exc
        cursor = self.config.data_dir
        for part in rel.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                target = cursor.resolve()
                try:
                    target.relative_to(data_root)
                except ValueError as exc:
                    raise ValueError(f"{label} directory symlink escapes workspace data_dir: {cursor}") from exc
        resolved = dir_path.resolve()
        try:
            resolved.relative_to(data_root)
        except ValueError as exc:
            raise ValueError(f"{label} directory escapes workspace data_dir: {dir_path}") from exc
        return resolved

    @contextlib.contextmanager
    def _file_transaction(self) -> Iterator[tuple[sqlite3.Connection, Callable[[Path, bytes], None]]]:
        """Snapshot only after acquiring the write lock. Undo files even if commit fails."""
        with self.connect() as conn, contextlib.ExitStack() as undo:
            conn.execute("BEGIN IMMEDIATE")

            def write_file(target: Path, content: bytes) -> None:
                previous = target.read_bytes() if target.is_file() else None
                new_parent = not target.parent.exists()
                _write_bytes(target, content)
                undo.callback(self._compensate_file, target, previous, remove_empty_parent=new_parent)

            yield conn, write_file
            # Compensate before connect() rolls back and releases SQLite's writer lock.
            conn.commit()
            undo.pop_all()

    # --- Transcripts (.md.gz with path traversal & decompression bomb guards) ---

    def _safe_transcript_path(self, filename_or_path: str) -> Path:
        root = self._safe_managed_dir(self.config.transcripts_dir, label="Transcripts")
        candidate_raw = Path(filename_or_path)
        if candidate_raw.is_absolute():
            resolved = candidate_raw.resolve()
        else:
            resolved = (root / candidate_raw).resolve()
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"Transcript path escapes archive directory: {filename_or_path}") from exc
        if resolved.suffix != ".gz":
            raise ValueError("Transcript file must end with .md.gz")
        return resolved

    def save_transcript(
        self,
        item_id: int,
        markdown_text: str,
        *,
        expected_claim_token: str | None = None,
    ) -> str:
        """Atomically write compressed .md.gz transcript and link it to the item, gated by claim_token."""
        normalized_text = normalize_markdown(markdown_text)
        raw_bytes = normalized_text.encode("utf-8")
        if len(raw_bytes) > MAX_TRANSCRIPT_BYTES:
            raise ValueError(f"Transcript exceeds {MAX_TRANSCRIPT_BYTES} byte safety cap")
        filename = f"{int(item_id)}.md.gz"
        target = self._safe_transcript_path(filename)
        if expected_claim_token is not None and not expected_claim_token:
            raise StaleClaimError(
                f"Stale empty claim token for item {item_id}; refusing to overwrite transcript"
            )

        # Compress in memory first so stale-claim rejections create zero temp files and lock time stays minimal
        buf = io.BytesIO()
        with gzip.GzipFile(filename=f"{item_id}.md", mode="wb", fileobj=buf) as gz:
            gz.write(raw_bytes)
        gz_bytes = buf.getvalue()

        for attempt in range(6):
            now = utc_now_precise()
            try:
                with self._file_transaction() as (conn, write_file):
                    if expected_claim_token is not None:
                        cur = conn.execute(
                            """
                            UPDATE items
                            SET transcript_path = ?, updated_at = ?
                            WHERE id = ? AND status = 'processing' AND claim_token = ?
                            """,
                            (filename, now, item_id, expected_claim_token),
                        )
                        if int(cur.rowcount or 0) == 0:
                            raise StaleClaimError(
                                f"Stale claim token for item {item_id}; refusing to overwrite transcript"
                            )
                    else:
                        cur = conn.execute(
                            """
                            UPDATE items
                            SET transcript_path = ?, updated_at = ?
                            WHERE id = ? AND status != 'processing'
                            """,
                            (filename, now, item_id),
                        )
                        if int(cur.rowcount or 0) == 0:
                            owner = conn.execute(
                                "SELECT status FROM items WHERE id = ?",
                                (item_id,),
                            ).fetchone()
                            if owner and str(owner["status"] or "") == "processing":
                                raise StaleClaimError(
                                    f"Item {item_id} is currently processing; refusing to overwrite transcript without claim_token"
                                )

                    if int(cur.rowcount or 0) > 0:
                        conn.execute(
                            """
                            INSERT INTO item_transcripts (item_id, content, updated_at)
                            VALUES (?, ?, ?)
                            ON CONFLICT(item_id) DO UPDATE SET
                                content = excluded.content,
                                updated_at = excluded.updated_at
                            """,
                            (item_id, normalized_text, now),
                        )

                    write_file(target, gz_bytes)
                self._run_action_probe_hook(item_id)
                return filename
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < 5:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Failed to save transcript after retries")

    def read_transcript(self, filename_or_path: str) -> str:
        """Safely decompress a .md.gz transcript with path traversal and 4 MiB bomb guard."""
        target = self._safe_transcript_path(filename_or_path)
        if not target.is_file():
            raise FileNotFoundError(f"Transcript not found: {target.name}")
        chunks: list[bytes] = []
        total = 0
        with gzip.open(target, "rb") as gz:
            while True:
                chunk = gz.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_TRANSCRIPT_BYTES:
                    raise ValueError(
                        f"Transcript decompression exceeded {MAX_TRANSCRIPT_BYTES} byte safety cap"
                    )
                chunks.append(chunk)
        return normalize_markdown(b"".join(chunks).decode("utf-8"))

    # --- Analysis Markdown Archive (.md with path traversal & claim_token guards) ---

    def _safe_note_path(self, filename_or_path: str) -> Path:
        root = self._safe_managed_dir(self.config.notes_dir, label="Archive notes")
        candidate_raw = Path(filename_or_path)
        if candidate_raw.is_absolute():
            resolved = candidate_raw.resolve()
        else:
            resolved = (root / candidate_raw).resolve()
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"Archive note path escapes notes directory: {filename_or_path}") from exc
        if resolved.suffix.lower() != ".md":
            raise ValueError("Archive note file must end with .md")
        return resolved

    def resolve_analysis_note_path(self, item_id: int, slug: str) -> Path:
        """Compute and validate the target archive note path without writing to disk."""
        safe_slug = slugify(slug, fallback=f"item-{int(item_id)}")[:48]
        filename = f"{int(item_id)}-{safe_slug}.md"
        return self._safe_note_path(filename)

    def save_analysis_markdown(
        self,
        item_id: int,
        slug: str,
        markdown_text: str,
        *,
        expected_claim_token: str | None = None,
    ) -> Path:
        """Atomically write an archived analysis Markdown note under archive/notes/, gated by claim_token."""
        raw_bytes = normalize_markdown(markdown_text).encode("utf-8")
        if len(raw_bytes) > MAX_TRANSCRIPT_BYTES:
            raise ValueError(f"Analysis markdown exceeds {MAX_TRANSCRIPT_BYTES} byte safety cap")
        target = self.resolve_analysis_note_path(item_id, slug)
        if expected_claim_token is not None and not expected_claim_token:
            raise StaleClaimError(
                f"Stale empty claim token for item {item_id}; refusing to write archive note"
            )

        for attempt in range(6):
            try:
                with self._file_transaction() as (conn, write_file):
                    if expected_claim_token is not None:
                        owner = conn.execute(
                            "SELECT status, claim_token FROM items WHERE id = ?",
                            (item_id,),
                        ).fetchone()
                        if (
                            not owner
                            or str(owner["status"] or "") != "processing"
                            or str(owner["claim_token"] or "") != expected_claim_token
                        ):
                            raise StaleClaimError(
                                f"Stale claim token for item {item_id}; refusing to write archive note"
                            )
                    write_file(target, raw_bytes)
                return target
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < 5:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Failed to save archive note after retries")

    # --- Skills ---

    def save_skill(
        self,
        *,
        item_id: int | None,
        slug: str,
        name: str,
        description: str,
        markdown: str,
        export_dir: Path | None = None,
        expected_claim_token: str | None = None,
    ) -> dict[str, Any]:
        base_slug = slugify(slug, fallback="distilled-skill")
        if not SLUG_RE.match(base_slug):
            raise ValueError(f"Invalid skill slug: {base_slug}")

        base_dir = (
            export_dir.expanduser().resolve()
            if export_dir
            else self._safe_managed_dir(self.config.skills_dir, label="Skills")
        )

        for attempt in range(6):
            now = utc_now()
            try:
                with self._file_transaction() as (conn, write_file):
                    if expected_claim_token is not None:
                        if item_id is None:
                            raise StaleClaimError("Cannot verify claim token without item_id")
                        owner = conn.execute(
                            "SELECT status, claim_token FROM items WHERE id = ?",
                            (item_id,),
                        ).fetchone()
                        if (
                            not owner
                            or str(owner["status"] or "") != "processing"
                            or str(owner["claim_token"] or "") != expected_claim_token
                        ):
                            raise StaleClaimError(
                                f"Stale claim token for item {item_id}; refusing to overwrite SKILL.md"
                            )
                    base_dir.mkdir(parents=True, exist_ok=True)
                    own_existing = (
                        conn.execute(
                            "SELECT id, slug, export_path FROM skills WHERE item_id = ? LIMIT 1",
                            (item_id,),
                        ).fetchone()
                        if item_id is not None
                        else None
                    )

                    own_id = own_existing["id"] if own_existing else None
                    own_export_path = (
                        Path(own_existing["export_path"]).resolve()
                        if own_existing and own_existing["export_path"]
                        else None
                    )

                    def _slug_taken_in_db(candidate: str) -> bool:
                        row = conn.execute("SELECT id FROM skills WHERE slug = ?", (candidate,)).fetchone()
                        return row is not None and row["id"] != own_id

                    def _disk_path_conflicts(candidate: str) -> bool:
                        disk_file = (base_dir / candidate / "SKILL.md").resolve()
                        if not disk_file.exists():
                            return False
                        # Only allow in-place overwrite when target equals this skill's own registered export_path
                        return own_export_path is None or disk_file != own_export_path

                    def _is_taken(candidate: str) -> bool:
                        return _slug_taken_in_db(candidate) or _disk_path_conflicts(candidate)

                    preferred_slug = own_existing["slug"] if own_existing else base_slug
                    chosen_slug = preferred_slug
                    if _is_taken(chosen_slug):
                        found = False
                        if item_id is not None:
                            item_candidate = slugify(
                                f"{preferred_slug[:50]}-item-{item_id}",
                                fallback=f"skill-item-{item_id}",
                            )
                            if not _is_taken(item_candidate):
                                chosen_slug = item_candidate
                                found = True
                        if not found:
                            idx = 2
                            while True:
                                cand = slugify(f"{preferred_slug[:50]}-{idx}", fallback=f"skill-{idx}")
                                if not _is_taken(cand):
                                    chosen_slug = cand
                                    break
                                idx += 1

                    skill_dir = (base_dir / chosen_slug).resolve()
                    try:
                        skill_dir.relative_to(base_dir)
                    except ValueError as exc:
                        raise ValueError("Skill export path escapes skills directory") from exc
                    skill_file = skill_dir / "SKILL.md"
                    try:
                        skill_file.resolve().relative_to(base_dir)
                    except ValueError as exc:
                        raise ValueError("Skill file path escapes skills directory") from exc

                    # Keep YAML frontmatter `name:` consistent if slug was disambiguated
                    final_md = normalize_markdown(markdown)
                    if chosen_slug != base_slug and final_md.startswith("---\n"):
                        final_md = re.sub(r"(?m)^name:\s*.*$", f"name: {chosen_slug}", final_md, count=1)

                    final_name = chosen_slug if chosen_slug != base_slug else name
                    # Execute SQL mutations BEFORE touching disk so SQLite ABORT/trigger failures never leave split files
                    if own_id is not None:
                        conn.execute(
                            """
                            UPDATE skills
                            SET item_id = ?, slug = ?, name = ?, description = ?, markdown = ?,
                                export_path = ?, updated_at = ?
                            WHERE id = ?
                            """,
                            (item_id, chosen_slug, final_name, description, final_md, str(skill_file), now, own_id),
                        )
                        skill_id = own_id
                    else:
                        cur = conn.execute(
                            """
                            INSERT INTO skills (item_id, slug, name, description, markdown, export_path, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (item_id, chosen_slug, final_name, description, final_md, str(skill_file), now, now),
                        )
                        skill_id = cur.lastrowid
                    row = conn.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
                    saved_row = dict(row)

                    write_file(skill_file, final_md.encode("utf-8"))
                return saved_row
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < 5:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Failed to save skill after retries")

    @staticmethod
    def _compensate_file(
        target: Path,
        previous_bytes: bytes | None,
        *,
        remove_empty_parent: bool = False,
    ) -> None:
        """Restore a file to its previous bytes or remove a newly created file after a failed commit."""
        if previous_bytes is None:
            target.unlink(missing_ok=True)
            if remove_empty_parent:
                with contextlib.suppress(OSError):
                    target.parent.rmdir()
        else:
            _write_bytes(target, previous_bytes)

    def rollback_skill(
        self,
        *,
        created_skill_id: int | None,
        created_export_path: Path | None,
        previous_skill: dict[str, Any] | None,
        previous_file_bytes: bytes | None,
        item_id: int | None = None,
        expected_claim_token: str | None = None,
    ) -> None:
        """Claim-fenced rollback of a newly saved/updated skill row and exported SKILL.md on failure."""
        if expected_claim_token is not None and (not expected_claim_token or item_id is None):
            raise StaleClaimError("Cannot verify claim ownership during skill rollback")

        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if expected_claim_token is not None:
                owner = conn.execute(
                    "SELECT status, claim_token FROM items WHERE id = ?",
                    (int(item_id),),
                ).fetchone()
                if (
                    not owner
                    or str(owner["status"] or "") != "processing"
                    or str(owner["claim_token"] or "") != expected_claim_token
                ):
                    raise StaleClaimError(
                        f"Stale claim token for item {item_id}; aborting skill rollback without modifying DB or disk"
                    )
            if previous_skill is None:
                if created_skill_id is not None:
                    conn.execute("DELETE FROM skills WHERE id = ?", (int(created_skill_id),))
            else:
                conn.execute(
                    """
                    UPDATE skills
                    SET item_id = ?, slug = ?, name = ?, description = ?, markdown = ?,
                        export_path = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        previous_skill.get("item_id"),
                        previous_skill["slug"],
                        previous_skill["name"],
                        previous_skill.get("description", ""),
                        previous_skill.get("markdown", ""),
                        previous_skill.get("export_path", ""),
                        previous_skill.get("updated_at", utc_now()),
                        int(previous_skill["id"]),
                    ),
                )
            if previous_skill is None:
                if created_export_path is not None:
                    self._compensate_file(created_export_path, None, remove_empty_parent=True)
            else:
                prev_path = Path(previous_skill["export_path"]) if previous_skill.get("export_path") else None
                if created_export_path and prev_path and created_export_path != prev_path:
                    self._compensate_file(created_export_path, None, remove_empty_parent=True)
                if prev_path and previous_file_bytes is not None:
                    self._compensate_file(prev_path, previous_file_bytes)

    def rollback_host_save(
        self,
        *,
        item_id: int,
        expected_claim_token: str,
        error_message: str,
        pattern: str | None = None,
        wrote_note_path: Path | None = None,
        previous_note_bytes: bytes | None = None,
        saved_skill: dict[str, Any] | None = None,
        previous_skill: dict[str, Any] | None = None,
        previous_skill_bytes: bytes | None = None,
    ) -> None:
        """Atomically verify claim ownership inside BEGIN IMMEDIATE, then roll back files/skill and mark item failed."""
        if not expected_claim_token:
            raise StaleClaimError(f"Empty claim token for item {item_id}; aborting host-save rollback")

        err_text = redact_error(error_message or "").strip()
        for attempt in range(6):
            now = utc_now_precise()
            try:
                with self.connect() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    owner = conn.execute(
                        "SELECT status, pattern, claim_token, source_meta_json FROM items WHERE id = ?",
                        (int(item_id),),
                    ).fetchone()
                    if (
                        not owner
                        or str(owner["status"] or "") != "processing"
                        or str(owner["claim_token"] or "") != expected_claim_token
                    ):
                        raise StaleClaimError(
                            f"Stale claim token for item {item_id}; aborting host-save rollback without modifying newer state"
                        )

                    # 1. Roll back skill row + SKILL.md while holding the BEGIN IMMEDIATE lock
                    if saved_skill is not None:
                        created_export = Path(saved_skill["export_path"]) if saved_skill.get("export_path") else None
                        if previous_skill is None:
                            conn.execute("DELETE FROM skills WHERE id = ?", (int(saved_skill["id"]),))
                            if created_export is not None:
                                self._compensate_file(created_export, None, remove_empty_parent=True)
                        else:
                            conn.execute(
                                """
                                UPDATE skills
                                SET item_id = ?, slug = ?, name = ?, description = ?, markdown = ?,
                                    export_path = ?, updated_at = ?
                                WHERE id = ?
                                """,
                                (
                                    previous_skill.get("item_id"),
                                    previous_skill["slug"],
                                    previous_skill["name"],
                                    previous_skill.get("description", ""),
                                    previous_skill.get("markdown", ""),
                                    previous_skill.get("export_path", ""),
                                    previous_skill.get("updated_at", utc_now()),
                                    int(previous_skill["id"]),
                                ),
                            )
                            prev_path = Path(previous_skill["export_path"]) if previous_skill.get("export_path") else None
                            if created_export and prev_path and created_export != prev_path:
                                self._compensate_file(created_export, None, remove_empty_parent=True)
                            if prev_path and previous_skill_bytes is not None:
                                self._compensate_file(prev_path, previous_skill_bytes)

                    # 2. Roll back archive note while holding the BEGIN IMMEDIATE lock
                    if wrote_note_path is not None:
                        self._compensate_file(wrote_note_path, previous_note_bytes)

                    # 3. Mark item failed with claim_token fencing
                    try:
                        meta = json.loads(owner["source_meta_json"] or "{}")
                        if not isinstance(meta, dict):
                            meta = {}
                    except json.JSONDecodeError:
                        meta = {}
                    if err_text:
                        meta["last_error"] = err_text
                    next_pattern = (
                        pattern.strip().lower()
                        if pattern and pattern.strip()
                        else (owner["pattern"] or "default")
                    )
                    cur = conn.execute(
                        """
                        UPDATE items
                        SET status = 'failed', pattern = ?, last_error = ?, processing_started_at = '',
                            claim_token = '', source_meta_json = ?, updated_at = ?
                        WHERE id = ? AND status = 'processing' AND claim_token = ?
                        """,
                        (
                            next_pattern,
                            err_text,
                            json.dumps(meta, ensure_ascii=False),
                            now,
                            int(item_id),
                            expected_claim_token,
                        ),
                    )
                    if int(cur.rowcount or 0) == 0:
                        raise StaleClaimError(
                            f"Stale claim token for item {item_id}; aborting host-save rollback"
                        )
                return
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < 5:
                    time.sleep(0.02 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("Failed to roll back host save after retries")

    def count_skills(self, query: str | None = None) -> int:
        with self.connect() as conn:
            if query and query.strip():
                like = f"%{query.strip()}%"
                return int(
                    conn.execute(
                        """
                        SELECT COUNT(*) FROM skills s LEFT JOIN items i ON i.id = s.item_id
                        WHERE i.deleted_at IS NULL AND (s.slug LIKE ? OR s.name LIKE ? OR s.description LIKE ? OR s.markdown LIKE ?)
                        """,
                        (like, like, like, like),
                    ).fetchone()[0]
                )
            return int(conn.execute("SELECT COUNT(*) FROM skills s LEFT JOIN items i ON i.id = s.item_id WHERE i.deleted_at IS NULL").fetchone()[0])

    def list_skills(self, query: str | None = None, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        limit = validate_limit(limit, default=100, minimum=1, maximum=200)
        offset = validate_offset(offset, default=0)
        with self.connect() as conn:
            if query and query.strip():
                like = f"%{query.strip()}%"
                rows = conn.execute(
                    """
                    SELECT s.*, i.title AS item_title, i.platform AS item_platform, i.url AS item_url
                    FROM skills s
                    LEFT JOIN items i ON i.id = s.item_id
                    WHERE i.deleted_at IS NULL AND (s.slug LIKE ? OR s.name LIKE ? OR s.description LIKE ? OR s.markdown LIKE ?)
                    ORDER BY s.updated_at DESC, s.id DESC
                    LIMIT ? OFFSET ?
                    """,
                    (like, like, like, like, limit, offset),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT s.*, i.title AS item_title, i.platform AS item_platform, i.url AS item_url
                    FROM skills s
                    LEFT JOIN items i ON i.id = s.item_id
                    WHERE i.deleted_at IS NULL
                    ORDER BY s.updated_at DESC, s.id DESC
                    LIMIT ? OFFSET ?
                    """,
                    (limit, offset),
                ).fetchall()
        return [dict(r) for r in rows]

    def get_skill_by_slug(self, slug: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT s.*, i.title AS item_title, i.platform AS item_platform, i.url AS item_url
                FROM skills s
                LEFT JOIN items i ON i.id = s.item_id
                WHERE i.deleted_at IS NULL AND s.slug = ?
                """,
                (slug,),
            ).fetchone()
        return dict(row) if row else None

    def get_skill_by_item(self, item_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM skills WHERE item_id = ? ORDER BY updated_at DESC LIMIT 1",
                (item_id,),
            ).fetchone()
        return dict(row) if row else None

    # --- External Sync State & Non-Overwriting Persistence ---

    def get_item_by_canonical_url(self, canonical_url: str) -> dict[str, Any] | None:
        """Fetch an item row by canonical_url without mutating state."""
        canon = (canonical_url or "").strip()
        if not canon:
            return None
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM items WHERE canonical_url = ? LIMIT 1", (canon,)).fetchone()
        return dict(row) if row is not None else None

    def item_exists_by_canonical_url(self, canonical_url: str) -> bool:
        """Check existence across active and soft-deleted rows without mutating state."""
        canon = (canonical_url or "").strip()
        if not canon:
            return False
        with self.connect() as conn:
            row = conn.execute("SELECT 1 FROM items WHERE canonical_url = ? LIMIT 1", (canon,)).fetchone()
        return row is not None

    def get_sync_setting(self, key: str, default: Any = None) -> Any:
        with self.connect() as conn:
            row = conn.execute("SELECT value_json FROM sync_settings WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value_json"])
        except (TypeError, ValueError):
            return default

    def set_sync_setting(self, key: str, value: Any) -> None:
        now = utc_now_precise()
        payload = json.dumps(value, ensure_ascii=False)
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO sync_settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                """,
                (key, payload, now),
            )

    def get_sync_source(self, connector_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM sync_sources WHERE connector_id = ?", (connector_id,)).fetchone()
        if not row:
            return None
        out = dict(row)
        out["enabled"] = bool(out.get("enabled"))
        out["automatic"] = bool(out.get("automatic"))
        out["consent_acked"] = bool(out.get("consent_acked"))
        out["settings"] = self._metadata(str(out.pop("settings_json", "{}") or "{}"))
        return out

    def list_sync_sources(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM sync_sources ORDER BY connector_id ASC").fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            out = dict(row)
            out["enabled"] = bool(out.get("enabled"))
            out["automatic"] = bool(out.get("automatic"))
            out["consent_acked"] = bool(out.get("consent_acked"))
            out["settings"] = self._metadata(str(out.pop("settings_json", "{}") or "{}"))
            results.append(out)
        return results

    def upsert_sync_source(self, connector_id: str, *, platform: str, **fields: Any) -> dict[str, Any]:
        allowed = {
            "enabled",
            "automatic",
            "consent_acked",
            "settings",
            "poll_interval_sec",
            "last_sync_at",
            "last_status",
            "last_message",
            "last_added",
            "last_skipped",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Unknown sync source fields: {', '.join(sorted(unknown))}")
        now = utc_now_precise()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT * FROM sync_sources WHERE connector_id = ?", (connector_id,)).fetchone()
            if existing is None:
                settings_obj = fields.get("settings") if isinstance(fields.get("settings"), dict) else {}
                conn.execute(
                    """
                    INSERT INTO sync_sources (
                        connector_id, platform, enabled, automatic, consent_acked, settings_json,
                        poll_interval_sec, last_sync_at, last_status, last_message,
                        last_added, last_skipped, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        connector_id,
                        platform,
                        int(bool(fields.get("enabled", False))),
                        int(bool(fields.get("automatic", False))),
                        int(bool(fields.get("consent_acked", False))),
                        json.dumps(settings_obj, ensure_ascii=False),
                        int(fields.get("poll_interval_sec", 900)),
                        str(fields.get("last_sync_at", "")),
                        str(fields.get("last_status", "idle")),
                        redact_error(fields.get("last_message", "")),
                        int(fields.get("last_added", 0)),
                        int(fields.get("last_skipped", 0)),
                        now,
                    ),
                )
            else:
                updates: dict[str, Any] = {"platform": platform, "updated_at": now}
                for key in ("enabled", "automatic", "consent_acked"):
                    if key in fields:
                        updates[key] = int(bool(fields[key]))
                if "settings" in fields:
                    settings_obj = fields["settings"] if isinstance(fields["settings"], dict) else {}
                    updates["settings_json"] = json.dumps(settings_obj, ensure_ascii=False)
                for key in ("poll_interval_sec", "last_added", "last_skipped"):
                    if key in fields:
                        updates[key] = int(fields[key])
                for key in ("last_sync_at", "last_status"):
                    if key in fields:
                        updates[key] = str(fields[key])
                if "last_message" in fields:
                    updates["last_message"] = redact_error(fields["last_message"])
                sets = ", ".join(f"{k} = ?" for k in updates)
                conn.execute(
                    f"UPDATE sync_sources SET {sets} WHERE connector_id = ?",
                    (*updates.values(), connector_id),
                )
        updated = self.get_sync_source(connector_id)
        assert updated is not None
        return updated

    def get_sync_account_head(self, connector_id: str, owner_digest: str) -> dict[str, Any] | None:
        key_owner = str(owner_digest or "")
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM sync_account_heads WHERE connector_id = ? AND owner_digest = ?",
                (connector_id, key_owner),
            ).fetchone()
        if not row:
            return None
        out = dict(row)
        out["initialized"] = bool(out.get("initialized"))
        out["incomplete_tie_us"] = int(out.get("incomplete_tie_us") or 0)
        for col, out_key in (
            ("visible_keys_json", "visible_keys"),
            ("processed_keys_json", "processed_keys"),
            ("deferred_keys_json", "deferred_keys"),
        ):
            try:
                parsed = json.loads(str(out.pop(col, "[]") or "[]"))
                out[out_key] = [str(k) for k in parsed] if isinstance(parsed, list) else []
            except ValueError:
                out[out_key] = []
        try:
            raw_sh = json.loads(str(out.pop("stream_heads_json", "{}") or "{}"))
            out["stream_heads"] = (
                {str(k): str(v) for k, v in raw_sh.items() if str(k).strip() and str(v).strip()}
                if isinstance(raw_sh, dict)
                else {}
            )
        except ValueError:
            out["stream_heads"] = {}
        return out

    def get_sync_head(self, connector_id: str) -> dict[str, Any] | None:
        owner = self.get_sync_owner(connector_id)
        owner_digest = str(owner["owner_digest"]) if owner and owner.get("owner_digest") else ""
        acct_head = self.get_sync_account_head(connector_id, owner_digest)
        with self.connect() as conn:
            base_row = conn.execute("SELECT * FROM sync_heads WHERE connector_id = ?", (connector_id,)).fetchone()
        if acct_head is not None:
            acct_head["initial_added"] = int(base_row["initial_added"] or 0) if base_row else 0
            return acct_head
        if not base_row:
            return None
        # Only expose legacy sync_heads row when no account binding changed; unbound auth sources start fresh.
        out = dict(base_row)
        out["initialized"] = False if owner is not None and not owner_digest else bool(out.get("initialized"))
        if not out["initialized"]:
            out["newest_key"] = ""
            out["newest_us"] = 0
            out["history_cursor"] = ""
        try:
            keys = json.loads(str(out.pop("visible_keys_json", "[]") or "[]"))
            out["visible_keys"] = [str(k) for k in keys] if (out["initialized"] and isinstance(keys, list)) else []
        except ValueError:
            out["visible_keys"] = []
        out["processed_keys"] = list(out["visible_keys"])
        out["deferred_keys"] = []
        out["incomplete_tie_us"] = 0
        return out

    def get_total_initial_added(self) -> int:
        with self.connect() as conn:
            row = conn.execute("SELECT COALESCE(SUM(initial_added), 0) FROM sync_heads").fetchone()
        return int(row[0] or 0)

    def get_connector_initial_added(self, connector_id: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(initial_added, 0) FROM sync_heads WHERE connector_id = ?",
                (connector_id,),
            ).fetchone()
        return int(row[0] or 0) if row else 0

    def count_items_by_connector(self, connector_id: str) -> int:
        """Count total persisted items (including trashed) originating from one external connector."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM items WHERE json_extract(source_meta_json, '$.connector_id') = ?",
                (connector_id,),
            ).fetchone()
        return int(row[0] or 0)

    def get_sync_owner(self, connector_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM sync_owners WHERE connector_id = ?", (connector_id,)).fetchone()
        if not row:
            return None
        out = dict(row)
        out["binding_generation"] = int(out.get("binding_generation") or 1)
        out["owner_digest"] = str(out.get("owner_digest") or "")
        out["is_bound"] = bool(out["owner_digest"])
        return out

    def get_binding_generation(self, connector_id: str) -> int:
        owner = self.get_sync_owner(connector_id)
        return int(owner["binding_generation"]) if owner else 1

    def _verify_write_guards_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        connector_id: str,
        now: str,
        owner_digest: str | None = None,
        expected_generation: int | None = None,
        require_owner: bool = False,
        require_already_bound: bool = False,
        bind_owner_if_unbound: bool = False,
        check_source_enabled: bool = False,
        check_account_conflict: bool = False,
        automatic: bool = False,
        require_consent: bool = False,
        check_cancelled: Callable[[], None] | None = None,
    ) -> int:
        """Atomically verify cancellation, enabled/auto/consent, conflict state, owner digest, and binding generation."""
        if check_cancelled is not None:
            check_cancelled()

        if check_source_enabled or check_account_conflict:
            src_row = conn.execute(
                "SELECT enabled, automatic, consent_acked, last_status FROM sync_sources WHERE connector_id = ?",
                (connector_id,),
            ).fetchone()
            if check_source_enabled:
                if src_row is None or not bool(src_row["enabled"]):
                    raise RuntimeError("source_disabled")
                if automatic and not bool(src_row["automatic"]):
                    raise RuntimeError("source_paused")
                if require_consent and not bool(src_row["consent_acked"]):
                    raise RuntimeError("consent_required")
            if check_account_conflict and src_row is not None and str(src_row["last_status"] or "") == "account_changed":
                raise RuntimeError("account_changed")

        owner_row = conn.execute(
            "SELECT owner_digest, binding_generation FROM sync_owners WHERE connector_id = ?",
            (connector_id,),
        ).fetchone()
        cur_gen = int(owner_row["binding_generation"] or 1) if owner_row else 1
        cur_digest = str(owner_row["owner_digest"] or "") if owner_row else ""
        acct_key = str(owner_digest or "").strip()

        # Report explicit owner mismatch before generation drift when A vs B conflict occurs.
        if cur_digest and acct_key and acct_key != cur_digest:
            raise RuntimeError("account_changed")
        if expected_generation is not None and cur_gen != int(expected_generation):
            raise RuntimeError("binding_generation_changed")
        if require_owner and not acct_key:
            raise RuntimeError("account_unverified")
        if cur_digest and acct_key != cur_digest:
            raise RuntimeError("account_changed")
        if require_already_bound and not cur_digest:
            raise RuntimeError("account_unverified")

        if bind_owner_if_unbound and acct_key and not cur_digest:
            new_gen = cur_gen + 1
            if owner_row is None:
                conn.execute(
                    """
                    INSERT INTO sync_owners (connector_id, owner_digest, binding_generation, bound_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (connector_id, acct_key, new_gen, now, now),
                )
            else:
                conn.execute(
                    """
                    UPDATE sync_owners
                    SET owner_digest = ?, binding_generation = ?, bound_at = ?, updated_at = ?
                    WHERE connector_id = ? AND binding_generation = ?
                    """,
                    (acct_key, new_gen, now, now, connector_id, cur_gen),
                )
            return new_gen
        return cur_gen

    def bind_sync_owner(
        self,
        connector_id: str,
        owner_digest: str,
        *,
        expected_generation: int | None = None,
        check_cancelled: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(owner_digest, str) or not owner_digest.strip():
            raise ValueError("owner_digest must be a non-empty string")
        clean = owner_digest.strip()
        now = utc_now_precise()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if check_cancelled is not None:
                check_cancelled()
            row = conn.execute(
                "SELECT * FROM sync_owners WHERE connector_id = ?",
                (connector_id,),
            ).fetchone()
            cur_gen = int(row["binding_generation"] or 1) if row else 1
            cur_digest = str(row["owner_digest"] or "") if row else ""
            if cur_digest and cur_digest != clean:
                raise RuntimeError("account_changed")
            if expected_generation is not None and cur_gen != int(expected_generation):
                raise RuntimeError("binding_generation_changed")
            if not cur_digest:
                # First-time binding (or re-binding after unbind) ALWAYS increments binding_generation.
                new_gen = cur_gen + 1
                if row is None:
                    conn.execute(
                        """
                        INSERT INTO sync_owners (connector_id, owner_digest, binding_generation, bound_at, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (connector_id, clean, new_gen, now, now),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE sync_owners
                        SET owner_digest = ?, binding_generation = ?, bound_at = ?, updated_at = ?
                        WHERE connector_id = ? AND binding_generation = ?
                        """,
                        (clean, new_gen, now, now, connector_id, cur_gen),
                    )
            else:
                conn.execute(
                    "UPDATE sync_owners SET updated_at = ? WHERE connector_id = ?",
                    (now, connector_id),
                )
            # Clear a prior account_changed pause only after explicit owner re-verification/binding; keep automatic=0.
            conn.execute(
                """
                UPDATE sync_sources
                SET last_status = 'ready', last_message = '', automatic = 0, updated_at = ?
                WHERE connector_id = ? AND last_status = 'account_changed'
                """,
                (now, connector_id),
            )
        updated = self.get_sync_owner(connector_id)
        assert updated is not None
        return updated

    def invalidate_sync_owner_generation(
        self,
        connector_id: str,
        *,
        platform: str,
        status: str = "account_changed",
        message: str = "",
    ) -> int:
        """Atomically bump binding_generation on identity conflict while preserving any bound owner."""
        now = utc_now_precise()
        safe_msg = redact_error(message)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT binding_generation FROM sync_owners WHERE connector_id = ?",
                (connector_id,),
            ).fetchone()
            if row is None:
                new_gen = 2
                conn.execute(
                    """
                    INSERT INTO sync_owners (connector_id, owner_digest, binding_generation, bound_at, updated_at)
                    VALUES (?, '', ?, '', ?)
                    """,
                    (connector_id, new_gen, now),
                )
            else:
                new_gen = int(row["binding_generation"] or 1) + 1
                conn.execute(
                    """
                    UPDATE sync_owners
                    SET binding_generation = ?, updated_at = ?
                    WHERE connector_id = ?
                    """,
                    (new_gen, now, connector_id),
                )
            conn.execute(
                """
                INSERT INTO sync_sources (
                    connector_id, platform, enabled, automatic, consent_acked, settings_json,
                    poll_interval_sec, last_sync_at, last_status, last_message,
                    last_added, last_skipped, updated_at
                ) VALUES (?, ?, 0, 0, 0, '{}', 900, '', ?, ?, 0, 0, ?)
                ON CONFLICT(connector_id) DO UPDATE SET
                    platform = excluded.platform,
                    automatic = 0,
                    last_status = excluded.last_status,
                    last_message = excluded.last_message,
                    updated_at = excluded.updated_at
                """,
                (connector_id, platform, status, safe_msg, now),
            )
        return new_gen

    def set_sync_owner(self, connector_id: str, owner_digest: str) -> None:
        self.bind_sync_owner(connector_id, owner_digest)

    def clear_sync_owner(self, connector_id: str) -> int:
        """Unbind owner by incrementing binding_generation (invalidates pending tasks/previews; keeps items & cap)."""
        now = utc_now_precise()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT binding_generation FROM sync_owners WHERE connector_id = ?",
                (connector_id,),
            ).fetchone()
            if row is None:
                new_gen = 2
                conn.execute(
                    """
                    INSERT INTO sync_owners (connector_id, owner_digest, binding_generation, bound_at, updated_at)
                    VALUES (?, '', ?, '', ?)
                    """,
                    (connector_id, new_gen, now),
                )
            else:
                new_gen = int(row["binding_generation"] or 1) + 1
                conn.execute(
                    """
                    UPDATE sync_owners
                    SET owner_digest = '', binding_generation = ?, bound_at = '', updated_at = ?
                    WHERE connector_id = ?
                    """,
                    (new_gen, now, connector_id),
                )
            conn.execute(
                "UPDATE sync_sources SET automatic = 0, last_status = 'unbound', last_message = '', updated_at = ? WHERE connector_id = ?",
                (now, connector_id),
            )
        return new_gen

    def list_pending_details(self, connector_id: str, owner_digest: str, *, limit: int = 20) -> list[dict[str, Any]]:
        safe_limit = max(1, min(100, int(limit)))
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT p.* FROM sync_pending_details p
                JOIN items i ON i.id = p.item_id
                WHERE p.connector_id = ? AND p.owner_digest = ? AND i.deleted_at IS NULL
                ORDER BY p.attempts ASC, p.created_at ASC, p.item_id ASC
                LIMIT ?
                """,
                (connector_id, str(owner_digest or ""), safe_limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def count_pending_details(self, connector_id: str, owner_digest: str | None = None) -> int:
        with self.connect() as conn:
            if owner_digest is None:
                row = conn.execute(
                    "SELECT COUNT(*) FROM sync_pending_details p JOIN items i ON i.id = p.item_id WHERE p.connector_id = ? AND i.deleted_at IS NULL",
                    (connector_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) FROM sync_pending_details p JOIN items i ON i.id = p.item_id WHERE p.connector_id = ? AND p.owner_digest = ? AND i.deleted_at IS NULL",
                    (connector_id, owner_digest),
                ).fetchone()
        return int(row[0] or 0)

    def purge_stale_pending_details(self, connector_id: str | None = None) -> int:
        """Remove obsolete pending detail rows (missing/deleted items or items already having transcripts)."""
        with self.connect() as conn:
            if connector_id:
                cur = conn.execute(
                    """
                    DELETE FROM sync_pending_details
                    WHERE connector_id = ?
                      AND (
                        item_id NOT IN (SELECT id FROM items)
                        OR item_id IN (SELECT id FROM items WHERE deleted_at IS NOT NULL OR transcript_path != '')
                      )
                    """,
                    (connector_id,),
                )
            else:
                cur = conn.execute(
                    """
                    DELETE FROM sync_pending_details
                    WHERE item_id NOT IN (SELECT id FROM items)
                       OR item_id IN (SELECT id FROM items WHERE deleted_at IS NOT NULL OR transcript_path != '')
                    """
                )
            return int(cur.rowcount or 0)

    def clear_pending_details_for_connector(self, connector_id: str, owner_digest: str | None = None) -> int:
        """Bulk-clear pending details for a connector when it reports unsupported_detail."""
        with self.connect() as conn:
            if owner_digest is not None:
                cur = conn.execute(
                    "DELETE FROM sync_pending_details WHERE connector_id = ? AND owner_digest = ?",
                    (connector_id, str(owner_digest)),
                )
            else:
                cur = conn.execute(
                    "DELETE FROM sync_pending_details WHERE connector_id = ?",
                    (connector_id,),
                )
            return int(cur.rowcount or 0)

    def mark_pending_detail_done(self, item_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM sync_pending_details WHERE item_id = ?", (int(item_id),))

    def record_pending_detail_error(
        self,
        item_id: int,
        error_msg: str,
        *,
        mark_requires_token: bool = False,
    ) -> None:
        now = utc_now_precise()
        with self.connect() as conn:
            if mark_requires_token:
                conn.execute(
                    """
                    UPDATE sync_pending_details
                    SET attempts = attempts + 1, last_error = ?, requires_token = 1, updated_at = ?
                    WHERE item_id = ?
                    """,
                    (redact_error(error_msg)[:300], now, int(item_id)),
                )
            else:
                conn.execute(
                    """
                    UPDATE sync_pending_details
                    SET attempts = attempts + 1, last_error = ?, updated_at = ?
                    WHERE item_id = ?
                    """,
                    (redact_error(error_msg)[:300], now, int(item_id)),
                )

    def enrich_synced_item_empty_fields(
        self,
        item_id: int,
        detail: dict[str, Any],
        *,
        connector_id: str | None = None,
        owner_digest: str | None = None,
        expected_generation: int | None = None,
        require_owner: bool = False,
        require_consent: bool = False,
        check_source_enabled: bool = False,
        automatic: bool = False,
        check_cancelled: Callable[[], None] | None = None,
    ) -> bool:
        """Fill ONLY empty fields on an existing synced item (never overwrites user edits or non-empty text)."""
        now = utc_now_precise()
        with self._file_transaction() as (conn, write_file):
            if connector_id:
                self._verify_write_guards_in_tx(
                    conn,
                    connector_id=connector_id,
                    now=now,
                    owner_digest=owner_digest,
                    expected_generation=expected_generation,
                    require_owner=require_owner,
                    require_already_bound=require_owner,
                    bind_owner_if_unbound=False,
                    check_source_enabled=check_source_enabled,
                    check_account_conflict=check_source_enabled,
                    automatic=automatic,
                    require_consent=require_consent,
                    check_cancelled=check_cancelled,
                )
            elif check_cancelled is not None:
                check_cancelled()
            row = conn.execute("SELECT * FROM items WHERE id = ? AND deleted_at IS NULL", (int(item_id),)).fetchone()
            if row is None:
                conn.execute("DELETE FROM sync_pending_details WHERE item_id = ?", (int(item_id),))
                return False

            updates: dict[str, Any] = {}
            cur_title = str(row["title"] or "").strip()
            cur_url = str(row["url"] or "").strip()
            new_title = str(detail.get("title") or "").strip()[:300]
            if new_title and (not cur_title or cur_title == cur_url):
                updates["title"] = new_title

            for col, limit in (("author", 120), ("summary", 1000), ("cover_url", 2000)):
                cur_val = str(row[col] or "").strip()
                new_val = str(detail.get(col) or "").strip()[:limit]
                if new_val and not cur_val:
                    updates[col] = new_val

            cur_raw = str(row["raw_text"] or "").strip()
            new_raw = normalize_markdown(str(detail.get("raw_text") or "")).strip()[:120000]
            if new_raw and not cur_raw:
                updates["raw_text"] = new_raw

            cur_dur = int(row["duration_sec"] or 0)
            raw_dur = detail.get("duration_sec")
            if isinstance(raw_dur, int) and not isinstance(raw_dur, bool) and raw_dur > 0 and cur_dur == 0:
                updates["duration_sec"] = raw_dur

            for mc in ("likes", "collects", "shares", "comments", "views"):
                raw_mv = detail.get(mc)
                if isinstance(raw_mv, int) and not isinstance(raw_mv, bool) and raw_mv > 0:
                    cur_mv = int(row[mc] or 0) if mc in row.keys() else 0
                    if raw_mv > cur_mv:
                        updates[mc] = raw_mv

            raw_meta_in = detail.get("raw_metadata")
            if isinstance(raw_meta_in, dict) and raw_meta_in:
                cur_meta = self._metadata(str(row["source_meta_json"] or "{}"))
                meta_changed = False
                for mk in (
                    "full_name",
                    "language",
                    "topics",
                    "stars",
                    "forks",
                    "license",
                    "x_content_type",
                    "x_types",
                    "has_article",
                    "has_video",
                    "has_quote",
                    "external_links",
                    "expanded_links_count",
                    "article_title",
                    "quoted_author",
                    "quoted_handle",
                    "quoted_url",
                    "video_count",
                    "video_duration_sec",
                    "keyframes_grid",
                    "has_keyframes",
                    "keyframes_count",
                    "transcript_status",
                    "transcript_method",
                    "video_id",
                    "playlist_id",
                    "playlist_title",
                    "published_at",
                    "chapters",
                    "chapter_count",
                    "subtitle_lang",
                    "subtitle_kind",
                ):
                    if mk in raw_meta_in and raw_meta_in[mk] not in (None, "", []):
                        if not cur_meta.get(mk):
                            cur_meta[mk] = raw_meta_in[mk]
                            meta_changed = True
                if meta_changed:
                    updates["source_meta_json"] = json.dumps(cur_meta, ensure_ascii=False)

            transcript_raw = normalize_markdown(str(detail.get("transcript_md") or "")).strip()
            cur_tpath = str(row["transcript_path"] or "").strip()
            if transcript_raw and not cur_tpath:
                t_bytes = transcript_raw.encode("utf-8")
                if len(t_bytes) > MAX_TRANSCRIPT_BYTES:
                    raise ValueError(f"Transcript exceeds {MAX_TRANSCRIPT_BYTES} byte safety cap")
                filename = f"{int(item_id)}.md.gz"
                target = self._safe_transcript_path(filename)
                buf = io.BytesIO()
                with gzip.GzipFile(filename=f"{int(item_id)}.md", mode="wb", fileobj=buf) as gz:
                    gz.write(t_bytes)
                write_file(target, buf.getvalue())
                updates["transcript_path"] = filename
                conn.execute(
                    """
                    INSERT INTO item_transcripts (item_id, content, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(item_id) DO UPDATE SET
                        content = excluded.content,
                        updated_at = excluded.updated_at
                    """,
                    (int(item_id), transcript_raw, now),
                )

            if updates:
                updates["updated_at"] = now
                sets = ", ".join(f"{k} = ?" for k in updates)
                conn.execute(f"UPDATE items SET {sets} WHERE id = ?", (*updates.values(), int(item_id)))
            conn.execute("DELETE FROM sync_pending_details WHERE item_id = ?", (int(item_id),))
            return bool(updates)

    def get_sync_rate_limit(self, connector_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM sync_rate_limits WHERE connector_id = ?", (connector_id,)).fetchone()
        if not row:
            return {
                "connector_id": connector_id,
                "quota_date": "",
                "daily_count": 0,
                "last_request_ms": 0,
                "last_action_ms": 0,
                "consecutive_errors": 0,
                "paused_until_ms": 0,
                "pause_reason": "",
                "updated_at": "",
            }
        return dict(row)

    def save_sync_rate_limit(self, connector_id: str, state: dict[str, Any]) -> None:
        now = utc_now_precise()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO sync_rate_limits (
                    connector_id, quota_date, daily_count, last_request_ms, last_action_ms,
                    consecutive_errors, paused_until_ms, pause_reason, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(connector_id) DO UPDATE SET
                    quota_date = excluded.quota_date,
                    daily_count = excluded.daily_count,
                    last_request_ms = excluded.last_request_ms,
                    last_action_ms = excluded.last_action_ms,
                    consecutive_errors = excluded.consecutive_errors,
                    paused_until_ms = excluded.paused_until_ms,
                    pause_reason = excluded.pause_reason,
                    updated_at = excluded.updated_at
                """,
                (
                    connector_id,
                    str(state.get("quota_date", "")),
                    int(state.get("daily_count", 0)),
                    int(state.get("last_request_ms", 0)),
                    int(state.get("last_action_ms", 0)),
                    int(state.get("consecutive_errors", 0)),
                    int(state.get("paused_until_ms", 0)),
                    redact_error(state.get("pause_reason", "")),
                    now,
                ),
            )

    @staticmethod
    def _graduate_synced_queued(conn: sqlite3.Connection, item_id: int) -> None:
        """Once a local AI CLI wrote real output for a synced row, leave the legacy 'queued' state."""
        conn.execute(
            """
            UPDATE items SET status = 'ready'
            WHERE id = ? AND status IN ('queued', 'pending')
              AND json_extract(source_meta_json, '$.connector_id') IS NOT NULL
            """,
            (item_id,),
        )

    def graduate_queued_item(self, item_id: int) -> bool:
        """Explicitly move a queued/pending row to ready after a fill-empty CLI pass; returns True if changed."""
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                "UPDATE items SET status = 'ready', last_error = '', updated_at = ? "
                "WHERE id = ? AND status IN ('queued', 'pending') AND deleted_at IS NULL",
                (utc_now_precise(), int(item_id)),
            )
            return int(cur.rowcount or 0) > 0

    def list_structure_candidates(self, *, limit: int = 8, exclude_ids: Sequence[int] = ()) -> list[int]:
        """Live favorites with source text but no structured reading yet (oldest-first for stable draining)."""
        excl = [int(x) for x in exclude_ids]
        marks = ",".join("?" for _ in excl)
        extra = f" AND i.id NOT IN ({marks})" if excl else ""
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT i.id FROM items i
                WHERE i.deleted_at IS NULL AND i.is_favorite = 1
                  AND COALESCE(i.structured_md, '') = ''
                  AND (COALESCE(i.raw_text, '') <> '' OR COALESCE(i.summary, '') <> ''
                       OR COALESCE(i.transcript_path, '') <> '')
                  AND COALESCE(i.status, '') <> 'processing'{extra}
                ORDER BY i.id DESC
                LIMIT ?
                """,
                (*excl, int(limit)),
            ).fetchall()
        return [int(r[0]) for r in rows]

    def list_unclassified_candidates(self, *, limit: int = 8, exclude_ids: Sequence[int] = ()) -> list[int]:
        """Live, unlocked favorites without a folder."""
        excl = [int(x) for x in exclude_ids]
        marks = ",".join("?" for _ in excl)
        extra = f" AND i.id NOT IN ({marks})" if excl else ""
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT i.id FROM items i
                WHERE i.deleted_at IS NULL AND i.is_favorite = 1
                  AND i.folder_id IS NULL AND COALESCE(i.folder_locked, 0) = 0{extra}
                ORDER BY i.id DESC
                LIMIT ?
                """,
                (*excl, int(limit)),
            ).fetchall()
        return [int(r[0]) for r in rows]

    _BACKFILL_METRIC_COLS: tuple[str, ...] = ("likes", "collects", "shares", "comments", "views")

    def _cover_cached_locally(self, item_id: int) -> bool:
        covers_dir = self.config.data_dir / "archive" / "covers"
        if covers_dir.is_symlink() or not covers_dir.is_dir():
            return False
        return any((covers_dir / f"{int(item_id)}.{ext}").is_file() for ext in ("jpg", "png", "webp", "gif"))

    def _backfill_existing_row(self, conn: sqlite3.Connection, existing: sqlite3.Row, record: dict[str, Any]) -> bool:
        """Fill-empty refresh of an already-saved row: 0 metrics + empty/expired cover only.

        Never touches user-owned or AI-owned fields (notes, folder, read flag, structured/deconstruct output).
        """
        sets: list[str] = []
        params: list[Any] = []
        for col in self._BACKFILL_METRIC_COLS:
            try:
                new_val = int(record.get(col) or 0)
            except (TypeError, ValueError):
                new_val = 0
            if new_val > 0 and int(existing[col] or 0) == 0:
                sets.append(f"{col} = ?")
                params.append(new_val)
        new_cover = str(record.get("cover_url") or "").strip()[:2000]
        old_cover = str(existing["cover_url"] or "").strip()
        if new_cover and new_cover != old_cover and (not old_cover or not self._cover_cached_locally(int(existing["id"]))):
            # Empty cover, or the signed CDN URL has rotated and no local copy exists (signatures expire in ~14 days).
            sets.append("cover_url = ?")
            params.append(new_cover)
        if not sets:
            return False
        conn.execute(f"UPDATE items SET {', '.join(sets)} WHERE id = ?", (*params, int(existing["id"])))
        return True

    def backfill_synced_items(self, records: Sequence[dict[str, Any]]) -> int:
        """Safely backfill zero metrics / empty cover for rows that already exist (matched by canonical_url)."""
        changed = 0
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for record in records:
                canon = str(record.get("canonical_url") or record.get("url") or "").strip()
                if not canon:
                    continue
                existing = conn.execute("SELECT * FROM items WHERE canonical_url = ? LIMIT 1", (canon,)).fetchone()
                if existing is not None and self._backfill_existing_row(conn, existing, record):
                    changed += 1
        return changed

    def count_zero_metric_items(self, connector_id: str) -> int:
        """Count live rows from a connector whose five engagement counters are all still zero."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) FROM items
                WHERE json_extract(source_meta_json, '$.connector_id') = ?
                  AND deleted_at IS NULL
                  AND COALESCE(likes,0) + COALESCE(collects,0) + COALESCE(shares,0)
                      + COALESCE(comments,0) + COALESCE(views,0) = 0
                """,
                (connector_id,),
            ).fetchone()
        return int(row[0] or 0)

    def _insert_synced_row(
        self,
        conn: sqlite3.Connection,
        write_file: Callable[[Path, bytes], None],
        record: dict[str, Any],
        now: str,
    ) -> tuple[dict[str, Any], bool]:
        """Insert a single synced item inside an active _file_transaction; NEVER overwrite existing rows."""
        canon = str(record.get("canonical_url") or record.get("url") or "").strip()
        if not canon:
            raise ValueError("Synced item requires canonical_url or url")
        existing = conn.execute("SELECT * FROM items WHERE canonical_url = ? LIMIT 1", (canon,)).fetchone()
        if existing is not None:
            if self._backfill_existing_row(conn, existing, record):
                existing = conn.execute("SELECT * FROM items WHERE id = ?", (int(existing["id"]),)).fetchone() or existing
            return dict(existing), False

        clean_url = str(record.get("url") or canon).strip()
        platform = str(record.get("platform") or "web").strip()[:24] or "web"
        title = str(record.get("title") or clean_url).strip()[:300]
        author = str(record.get("author") or "").strip()[:120]
        summary = str(record.get("summary") or "").strip()[:1000]
        raw_text = normalize_markdown(str(record.get("raw_text") or "")).strip()[:120000]
        cover_url = str(record.get("cover_url") or "").strip()[:2000]
        duration_sec = max(0, int(record.get("duration_sec") or 0))
        likes = max(0, int(record.get("likes") or 0))
        collects = max(0, int(record.get("collects") or 0))
        shares = max(0, int(record.get("shares") or 0))
        comments = max(0, int(record.get("comments") or 0))
        views = max(0, int(record.get("views") or 0))
        created_at = str(record.get("created_at") or now).strip() or now
        meta_obj = record.get("source_meta") if isinstance(record.get("source_meta"), dict) else {}
        transcript_raw = normalize_markdown(str(record.get("transcript_md") or "")).strip()

        row = conn.execute(
            """
            INSERT INTO items (
                url, canonical_url, platform, title, author, summary, raw_text,
                cover_url, audio_url, duration_sec,
                likes, collects, shares, comments, views, is_favorite,
                folder_id, folder_locked,
                is_read, status, pattern, last_error, source_meta_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, 1, NULL, 0, 0, 'queued', 'default', '', ?, ?, ?)
            RETURNING *
            """,
            (
                clean_url,
                canon,
                platform,
                title,
                author,
                summary,
                raw_text,
                cover_url,
                duration_sec,
                likes,
                collects,
                shares,
                comments,
                views,
                json.dumps(meta_obj, ensure_ascii=False),
                created_at,
                now,
            ),
        ).fetchone()
        item_id = int(row["id"])

        if transcript_raw:
            t_bytes = transcript_raw.encode("utf-8")
            if len(t_bytes) > MAX_TRANSCRIPT_BYTES:
                raise ValueError(f"Transcript exceeds {MAX_TRANSCRIPT_BYTES} byte safety cap")
            filename = f"{item_id}.md.gz"
            target = self._safe_transcript_path(filename)
            buf = io.BytesIO()
            with gzip.GzipFile(filename=f"{item_id}.md", mode="wb", fileobj=buf) as gz:
                gz.write(t_bytes)
            write_file(target, buf.getvalue())
            conn.execute(
                "UPDATE items SET transcript_path = ? WHERE id = ?",
                (filename, item_id),
            )
            conn.execute(
                """
                INSERT INTO item_transcripts (item_id, content, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(item_id) DO UPDATE SET
                    content = excluded.content,
                    updated_at = excluded.updated_at
                """,
                (item_id, transcript_raw, now),
            )
            row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return dict(row), True

    def insert_synced_item(self, record: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Atomically insert one externally synced item (+ transcript); never overwrites existing rows."""
        now = utc_now_precise()
        with self._file_transaction() as (conn, write_file):
            return self._insert_synced_row(conn, write_file, record, now)

    def commit_single_synced_item(
        self,
        record: dict[str, Any],
        *,
        connector_id: str,
        owner_digest: str | None = None,
        expected_generation: int | None = None,
        require_owner: bool = False,
        require_consent: bool = False,
        check_source_enabled: bool = True,
        check_account_conflict: bool = True,
        check_cancelled: Callable[[], None] | None = None,
    ) -> tuple[dict[str, Any], bool, int]:
        """Atomically verify source/consent/conflict/owner/generation/cancel, bind if unbound, and insert single item."""
        now = utc_now_precise()
        with self._file_transaction() as (conn, write_file):
            eff_gen = self._verify_write_guards_in_tx(
                conn,
                connector_id=connector_id,
                now=now,
                owner_digest=owner_digest,
                expected_generation=expected_generation,
                require_owner=require_owner,
                require_already_bound=False,
                bind_owner_if_unbound=True,
                check_source_enabled=check_source_enabled,
                check_account_conflict=check_account_conflict,
                automatic=False,
                require_consent=require_consent,
                check_cancelled=check_cancelled,
            )
            row, created = self._insert_synced_row(conn, write_file, record, now)
            return row, created, eff_gen

    def commit_sync_batch(
        self,
        *,
        connector_id: str,
        platform: str,
        items: Sequence[dict[str, Any]],
        is_initial: bool,
        global_initial_cap: int = 100,
        owner_digest: str | None = None,
        expected_generation: int | None = None,
        require_owner: bool = False,
        newest_key: str = "",
        newest_us: int = 0,
        visible_keys: Sequence[str] | None = None,
        processed_keys: Sequence[str] | None = None,
        deferred_keys: Sequence[str] | None = None,
        incomplete_tie_us: int | None = None,
        stream_heads: dict[str, str] | None = None,
        pending_detail_keys: set[str] | None = None,
        pending_token_keys: set[str] | None = None,
        history_cursor: str | None = None,
        update_head: bool = True,
        skipped_count: int = 0,
        status: str = "ok",
        message: str = "",
        check_cancelled: Callable[[], None] | None = None,
        check_source_enabled: bool = False,
        check_account_conflict: bool = True,
        automatic: bool = False,
        require_consent: bool = False,
    ) -> dict[str, Any]:
        """Atomically verify cancellation/enabled/consent/conflict/generation/owner/cap, insert new rows, and update per-account head."""
        now = utc_now_precise()
        added = 0
        duplicates = 0
        inserted_ids: list[int] = []
        inserted_map: dict[str, int] = {}
        acct_key = str(owner_digest or "")
        pending_keys = pending_detail_keys or set()
        token_keys = pending_token_keys or set()
        tx_deferred_keys: list[str] = []
        tx_deferred_max_us = 0

        with self._file_transaction() as (conn, write_file):
            eff_gen = self._verify_write_guards_in_tx(
                conn,
                connector_id=connector_id,
                now=now,
                owner_digest=owner_digest,
                expected_generation=expected_generation,
                require_owner=require_owner,
                require_already_bound=False,
                bind_owner_if_unbound=True,
                check_source_enabled=check_source_enabled,
                check_account_conflict=check_account_conflict,
                automatic=automatic,
                require_consent=require_consent,
                check_cancelled=check_cancelled,
            )

            used_row = conn.execute(
                "SELECT COALESCE(initial_added, 0) FROM sync_heads WHERE connector_id = ?",
                (connector_id,),
            ).fetchone()
            used_before = int(used_row[0] or 0) if used_row else 0
            remaining = max(0, int(global_initial_cap) - used_before) if is_initial else len(items)

            for record in items:
                if is_initial and added >= remaining:
                    wk_tail = str((record.get("source_meta") or {}).get("work_key") or "")
                    if wk_tail:
                        tx_deferred_keys.append(hashlib.sha256(wk_tail.encode("utf-8")).hexdigest()[:32])
                    raw_col = (record.get("source_meta") or {}).get("collected_at") or ""
                    if raw_col:
                        try:
                            parsed_dt = datetime.fromisoformat(str(raw_col).replace("Z", "+00:00"))
                            if parsed_dt.tzinfo is not None:
                                tx_deferred_max_us = max(tx_deferred_max_us, int(round(parsed_dt.timestamp() * 1_000_000)))
                        except ValueError:
                            pass
                    continue
                if check_cancelled is not None:
                    check_cancelled()
                row, created = self._insert_synced_row(conn, write_file, record, now)
                item_id = int(row["id"])
                wk = str((record.get("source_meta") or {}).get("work_key") or "")
                if created:
                    added += 1
                    inserted_ids.append(item_id)
                    if wk:
                        inserted_map[wk] = item_id
                    if wk and wk in pending_keys and not str(row["transcript_path"] or ""):
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO sync_pending_details (
                                item_id, connector_id, owner_digest, work_key, url,
                                attempts, last_error, requires_token, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, 0, '', ?, ?, ?)
                            """,
                            (item_id, connector_id, acct_key, wk, str(record.get("url") or ""), 1 if wk in token_keys else 0, now, now),
                        )
                else:
                    duplicates += 1

            if is_initial and used_before + added > int(global_initial_cap):
                raise RuntimeError("Initial per-source sync cap exceeded during atomic commit.")

            if update_head:
                prior_acct = conn.execute(
                    "SELECT * FROM sync_account_heads WHERE connector_id = ? AND owner_digest = ?",
                    (connector_id, acct_key),
                ).fetchone()
                eff_newest_key = newest_key or (str(prior_acct["newest_key"]) if prior_acct else "")
                eff_newest_us = max(
                    int(newest_us or 0),
                    int(tx_deferred_max_us or 0),
                    int(prior_acct["newest_us"] or 0) if prior_acct else 0,
                )
                eff_visible = (
                    list(visible_keys)[:100]
                    if visible_keys is not None
                    else (
                        json.loads(str(prior_acct["visible_keys_json"] or "[]"))
                        if prior_acct
                        else []
                    )
                )
                prior_proc = (
                    json.loads(str(prior_acct["processed_keys_json"] or "[]"))
                    if prior_acct
                    else []
                )
                if processed_keys is not None:
                    merged_proc: list[str] = list(dict.fromkeys([*processed_keys, *prior_proc]))[:400]
                else:
                    merged_proc = list(prior_proc)[:400]
                prior_def = (
                    json.loads(str(prior_acct["deferred_keys_json"] or "[]"))
                    if prior_acct
                    else []
                )
                incoming_def = [*(deferred_keys or ()), *tx_deferred_keys]
                merged_def: list[str] = list(dict.fromkeys([*incoming_def, *prior_def]))[:1000]
                prior_tie_us = int(prior_acct["incomplete_tie_us"] or 0) if prior_acct else 0
                eff_incomplete_tie_us = (
                    max(prior_tie_us, int(incomplete_tie_us or 0))
                    if incomplete_tie_us is not None
                    else prior_tie_us
                )
                eff_cursor = (
                    history_cursor
                    if history_cursor is not None
                    else (str(prior_acct["history_cursor"]) if prior_acct else "")
                )
                prior_stream_heads: dict[str, str] = {}
                if prior_acct and "stream_heads_json" in prior_acct.keys():
                    try:
                        parsed_sh = json.loads(str(prior_acct["stream_heads_json"] or "{}"))
                        if isinstance(parsed_sh, dict):
                            prior_stream_heads = {
                                str(k): str(v) for k, v in parsed_sh.items() if str(k).strip() and str(v).strip()
                            }
                    except ValueError:
                        prior_stream_heads = {}
                merged_stream_heads = dict(prior_stream_heads)
                if isinstance(stream_heads, dict):
                    for sk, sv in stream_heads.items():
                        clean_sk = str(sk).strip()
                        clean_sv = str(sv).strip()
                        if clean_sk and clean_sv:
                            merged_stream_heads[clean_sk] = clean_sv
                conn.execute(
                    """
                    INSERT INTO sync_account_heads (
                        connector_id, owner_digest, newest_key, newest_us, initialized,
                        visible_keys_json, processed_keys_json, deferred_keys_json,
                        incomplete_tie_us, stream_heads_json, history_cursor, updated_at
                    ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(connector_id, owner_digest) DO UPDATE SET
                        newest_key = excluded.newest_key,
                        newest_us = MAX(sync_account_heads.newest_us, excluded.newest_us),
                        initialized = 1,
                        visible_keys_json = excluded.visible_keys_json,
                        processed_keys_json = excluded.processed_keys_json,
                        deferred_keys_json = excluded.deferred_keys_json,
                        incomplete_tie_us = MAX(sync_account_heads.incomplete_tie_us, excluded.incomplete_tie_us),
                        stream_heads_json = excluded.stream_heads_json,
                        history_cursor = excluded.history_cursor,
                        updated_at = excluded.updated_at
                    """,
                    (
                        connector_id,
                        acct_key,
                        eff_newest_key,
                        eff_newest_us,
                        json.dumps(eff_visible, ensure_ascii=False),
                        json.dumps(merged_proc, ensure_ascii=False),
                        json.dumps(merged_def, ensure_ascii=False),
                        eff_incomplete_tie_us,
                        json.dumps(merged_stream_heads, ensure_ascii=False),
                        eff_cursor,
                        now,
                    ),
                )
                # Preserve library-wide initial_added inside sync_heads.
                prior_base = conn.execute(
                    "SELECT initial_added FROM sync_heads WHERE connector_id = ?",
                    (connector_id,),
                ).fetchone()
                eff_initial_added = (int(prior_base["initial_added"] or 0) if prior_base else 0) + (
                    added if is_initial else 0
                )
                conn.execute(
                    """
                    INSERT INTO sync_heads (
                        connector_id, newest_key, newest_us, initial_added, initialized,
                        visible_keys_json, history_cursor, updated_at
                    ) VALUES (?, ?, ?, ?, 1, ?, ?, ?)
                    ON CONFLICT(connector_id) DO UPDATE SET
                        newest_key = excluded.newest_key,
                        newest_us = MAX(sync_heads.newest_us, excluded.newest_us),
                        initial_added = excluded.initial_added,
                        initialized = 1,
                        visible_keys_json = excluded.visible_keys_json,
                        history_cursor = excluded.history_cursor,
                        updated_at = excluded.updated_at
                    """,
                    (
                        connector_id,
                        eff_newest_key,
                        eff_newest_us,
                        eff_initial_added,
                        json.dumps(eff_visible, ensure_ascii=False),
                        eff_cursor,
                        now,
                    ),
                )
            elif history_cursor is not None:
                prior_acct = conn.execute(
                    "SELECT 1 FROM sync_account_heads WHERE connector_id = ? AND owner_digest = ?",
                    (connector_id, acct_key),
                ).fetchone()
                if prior_acct:
                    conn.execute(
                        "UPDATE sync_account_heads SET history_cursor = ?, updated_at = ? WHERE connector_id = ? AND owner_digest = ?",
                        (history_cursor, now, connector_id, acct_key),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO sync_account_heads (
                            connector_id, owner_digest, newest_key, newest_us, initialized,
                            visible_keys_json, processed_keys_json, deferred_keys_json, history_cursor, updated_at
                        ) VALUES (?, ?, '', 0, 0, '[]', '[]', '[]', ?, ?)
                        """,
                        (connector_id, acct_key, history_cursor, now),
                    )

            conn.execute(
                """
                INSERT INTO sync_sources (
                    connector_id, platform, enabled, automatic, consent_acked, settings_json,
                    poll_interval_sec, last_sync_at, last_status, last_message,
                    last_added, last_skipped, updated_at
                ) VALUES (?, ?, 1, 0, 0, '{}', 900, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(connector_id) DO UPDATE SET
                    platform = excluded.platform,
                    last_sync_at = excluded.last_sync_at,
                    last_status = excluded.last_status,
                    last_message = excluded.last_message,
                    last_added = excluded.last_added,
                    last_skipped = excluded.last_skipped,
                    updated_at = excluded.updated_at
                """,
                (
                    connector_id,
                    platform,
                    now,
                    status,
                    redact_error(message),
                    added,
                    int(skipped_count) + duplicates,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO sync_runs (source, status, added_count, updated_count, error_message, started_at, finished_at)
                VALUES (?, ?, ?, 0, ?, ?, ?)
                """,
                (f"connector:{connector_id}", status, added, redact_error(message), now, now),
            )
            conn_initial_row = conn.execute(
                "SELECT COALESCE(initial_added, 0) FROM sync_heads WHERE connector_id = ?",
                (connector_id,),
            ).fetchone()
            conn_initial = int(conn_initial_row[0] or 0) if conn_initial_row else 0
            total_initial = int(
                conn.execute("SELECT COALESCE(SUM(initial_added), 0) FROM sync_heads").fetchone()[0] or 0
            )
        return {
            "added": added,
            "duplicates": duplicates,
            "skipped": int(skipped_count),
            "inserted_ids": inserted_ids,
            "inserted_map": inserted_map,
            "initial_used": conn_initial,
            "total_initial_used": total_initial,
            "binding_generation": eff_gen,
        }

    # --- Sync Runs & Overview ---

    def record_sync_run(
        self,
        *,
        source: str,
        status: str,
        added_count: int = 0,
        updated_count: int = 0,
        error_message: str = "",
    ) -> int:
        now = utc_now()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO sync_runs (source, status, added_count, updated_count, error_message, started_at, finished_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (source, status, added_count, updated_count, error_message, now, now),
            )
            return int(cur.lastrowid)

    def save_classification_result(
        self,
        item_id: int,
        *,
        folder_id: int,
        reason: str = "",
        confidence: float | None = None,
        model: str = "",
        classified_at: str | None = None,
        force: bool = False,
    ) -> tuple[dict[str, Any] | None, bool, bool]:
        """Persist AI folder classification while strictly respecting folder_locked unless force=True.

        Returns (item_or_none, skipped_due_to_lock, changed_folder).
        """
        now = classified_at or utc_now_precise()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT id, folder_id, folder_locked, source_meta_json FROM items WHERE id = ? AND deleted_at IS NULL",
                (int(item_id),),
            ).fetchone()
            if not row:
                return None, False, False
            if bool(row["folder_locked"]) and not force:
                skipped = True
                changed = False
            else:
                if not conn.execute("SELECT 1 FROM folders WHERE id = ?", (int(folder_id),)).fetchone():
                    raise ValueError(f"Unknown folder ID: {folder_id}")
                meta = self._metadata(str(row["source_meta_json"] or "{}"))
                meta["classify_reason"] = str(reason or "").strip()[:160]
                if confidence is not None:
                    meta["classify_confidence"] = round(max(0.0, min(1.0, float(confidence))), 4)
                meta["classify_model"] = str(model or "").strip()[:120]
                meta["classified_at"] = now
                old_folder_id = row["folder_id"]
                conn.execute(
                    """
                    UPDATE items
                    SET folder_id = ?, source_meta_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (int(folder_id), json.dumps(meta, ensure_ascii=False), now, int(item_id)),
                )
                self._graduate_synced_queued(conn, int(item_id))
                skipped = False
                changed = old_folder_id != int(folder_id)
        return self.get_item(int(item_id)), skipped, changed

    def save_teardown_result(
        self,
        item_id: int,
        *,
        deconstruct_md: str,
        model: str = "",
        evidence_level: str = "",
        teardown_at: str | None = None,
        archive_md: str | None = None,
    ) -> dict[str, Any] | None:
        """Persist viral teardown Markdown, keep up to 3 prior revisions in source_meta_json, and export note."""
        clean_md = normalize_markdown(deconstruct_md).strip()
        if not clean_md:
            raise ValueError("Teardown markdown cannot be empty")
        now = teardown_at or utc_now_precise()
        with self._file_transaction() as (conn, write_file):
            row = conn.execute(
                "SELECT id, title, deconstruct_md, deconstruct_status, source_meta_json FROM items WHERE id = ? AND deleted_at IS NULL",
                (int(item_id),),
            ).fetchone()
            if not row:
                return None
            meta = self._metadata(str(row["source_meta_json"] or "{}"))
            old_md = str(row["deconstruct_md"] or "").strip()
            if old_md and str(row["deconstruct_status"] or "") == "done":
                history = meta.get("teardown_history")
                if not isinstance(history, list):
                    history = []
                history.insert(
                    0,
                    {
                        "md": old_md,
                        "model": str(meta.get("teardown_model") or ""),
                        "at": str(meta.get("teardown_at") or ""),
                        "evidence_level": str(meta.get("teardown_evidence_level") or ""),
                    },
                )
                meta["teardown_history"] = history[:3]
            meta["teardown_model"] = str(model or "").strip()[:120]
            meta["teardown_at"] = now
            clean_ev = str(evidence_level or "").strip()[:64]
            if clean_ev:
                meta["teardown_evidence_level"] = clean_ev
            if archive_md is not None:
                archive_bytes = normalize_markdown(archive_md).encode("utf-8")
                if len(archive_bytes) <= MAX_TRANSCRIPT_BYTES:
                    target = self.resolve_analysis_note_path(int(item_id), str(row["title"] or f"item-{item_id}"))
                    write_file(target, archive_bytes)
                    try:
                        rel_path = target.resolve().relative_to(self.config.data_dir.resolve()).as_posix()
                    except ValueError:
                        rel_path = target.name
                    meta["archive_note_path"] = rel_path
            conn.execute(
                """
                UPDATE items
                SET deconstruct_md = ?, deconstruct_status = 'done', source_meta_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (clean_md, json.dumps(meta, ensure_ascii=False), now, int(item_id)),
            )
            self._graduate_synced_queued(conn, int(item_id))
        self._run_action_probe_hook(int(item_id))
        return self.get_item(int(item_id), include_transcript=True)

    def _run_action_probe_hook(self, item_id: int) -> None:
        """Non-blocking zero-token push-layer probe hook (errors swallowed, never blocks pipeline)."""
        if self.read_only:
            return
        try:
            from favbrain.push_actions import probe_item_safely

            probe_item_safely(self, int(item_id))
        except Exception:
            pass

    def batch_update_items(
        self,
        *,
        action: str,
        item_ids: Sequence[int],
        folder_id: int | None = None,
        lock_folder: bool = True,
        is_read: bool | None = None,
    ) -> dict[str, Any]:
        """Apply a bulk user action (move, read, remove, restore, unlock_folder) atomically."""
        valid_actions = ("move", "read", "remove", "restore", "unlock_folder")
        if action not in valid_actions:
            raise ValueError(f"Unsupported batch action: {action!r}")
        deduped: list[int] = []
        seen: set[int] = set()
        for raw_id in item_ids:
            if isinstance(raw_id, bool) or not isinstance(raw_id, int) or raw_id <= 0:
                raise ValueError("item_ids must contain positive integers")
            if raw_id not in seen:
                seen.add(raw_id)
                deduped.append(raw_id)
        if not deduped:
            raise ValueError("item_ids cannot be empty")
        if len(deduped) > 200:
            raise ValueError("Batch action limit is 200 items")

        if action == "move":
            if folder_id is not None and (isinstance(folder_id, bool) or not isinstance(folder_id, int) or folder_id < 0):
                raise ValueError("Invalid folder_id")
            if not isinstance(lock_folder, bool):
                raise ValueError("Field 'lock_folder' must be a boolean")
        elif action == "read":
            if is_read is None:
                is_read = True
            if not isinstance(is_read, bool):
                raise ValueError("Field 'is_read' must be a boolean")

        now = utc_now_precise()
        updated_ids: list[int] = []
        failed = 0
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if action == "move" and folder_id and folder_id > 0:
                if not conn.execute("SELECT 1 FROM folders WHERE id = ?", (folder_id,)).fetchone():
                    raise ValueError("Unknown folder")
            for item_id in deduped:
                row = conn.execute(
                    "SELECT id, status, deleted_at FROM items WHERE id = ?",
                    (item_id,),
                ).fetchone()
                if not row:
                    failed += 1
                    continue
                if action == "move":
                    if row["deleted_at"] is not None:
                        failed += 1
                        continue
                    target_fid = folder_id if (folder_id and folder_id > 0) else None
                    if lock_folder:
                        conn.execute(
                            "UPDATE items SET folder_id = ?, folder_locked = 1, updated_at = ? WHERE id = ?",
                            (target_fid, now, item_id),
                        )
                    else:
                        conn.execute(
                            "UPDATE items SET folder_id = ?, updated_at = ? WHERE id = ?",
                            (target_fid, now, item_id),
                        )
                    updated_ids.append(item_id)
                elif action == "read":
                    if row["deleted_at"] is not None:
                        failed += 1
                        continue
                    conn.execute(
                        "UPDATE items SET is_read = ?, updated_at = ? WHERE id = ?",
                        (int(bool(is_read)), now, item_id),
                    )
                    updated_ids.append(item_id)
                elif action == "remove":
                    if row["status"] == "processing":
                        failed += 1
                        continue
                    conn.execute(
                        "UPDATE items SET deleted_at = COALESCE(deleted_at, ?), updated_at = ? WHERE id = ?",
                        (now, now, item_id),
                    )
                    updated_ids.append(item_id)
                elif action == "restore":
                    conn.execute(
                        "UPDATE items SET is_favorite = 1, deleted_at = NULL, updated_at = ? WHERE id = ?",
                        (now, item_id),
                    )
                    updated_ids.append(item_id)
                elif action == "unlock_folder":
                    if row["deleted_at"] is not None:
                        failed += 1
                        continue
                    conn.execute(
                        "UPDATE items SET folder_locked = 0, updated_at = ? WHERE id = ?",
                        (now, item_id),
                    )
                    updated_ids.append(item_id)

        return {
            "action": action,
            "updated": len(updated_ids),
            "failed": failed,
            "item_ids": updated_ids,
        }

    def save_structure_result(
        self,
        item_id: int,
        *,
        structured_md: str,
        model: str,
        source_kind: str = "",
        partial_coverage: bool = False,
        covered_chars: int = 0,
        total_chars: int = 0,
    ) -> dict[str, Any] | None:
        """Persist generated structured reading markdown independently from summary and raw transcript."""
        clean_md = normalize_markdown(structured_md).strip()
        if not clean_md:
            raise ValueError("structured_md cannot be empty")
        now = utc_now_precise()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT id, source_meta_json FROM items WHERE id = ? AND deleted_at IS NULL",
                (int(item_id),),
            ).fetchone()
            if not row:
                return None
            meta = self._metadata(str(row["source_meta_json"] or "{}"))
            meta["structure_model"] = str(model or "").strip()[:120]
            meta["structure_at"] = now
            meta["structure_stale"] = False
            if source_kind:
                meta["structure_source_kind"] = str(source_kind).strip()[:32]
            meta["structure_partial_coverage"] = bool(partial_coverage)
            if covered_chars > 0:
                meta["structure_covered_chars"] = int(covered_chars)
            if total_chars > 0:
                meta["structure_total_chars"] = int(total_chars)
            conn.execute(
                "UPDATE items SET structured_md = ?, source_meta_json = ?, updated_at = ? WHERE id = ?",
                (clean_md, json.dumps(meta, ensure_ascii=False), now, int(item_id)),
            )
            self._graduate_synced_queued(conn, int(item_id))
        self._run_action_probe_hook(int(item_id))
        return self.get_item(int(item_id), include_transcript=True)

    def _run_action_probe_hook(self, item_id: int) -> None:
        """Non-blocking zero-token push-layer probe hook (errors swallowed, never blocks pipeline)."""
        if self.read_only:
            return
        try:
            from favbrain.push_actions import probe_item_safely

            probe_item_safely(self, int(item_id))
        except Exception:
            pass

    def save_fact_check_result(
        self,
        item_id: int,
        *,
        fact_check_md: str,
        judgment: dict[str, Any],
        model: str,
    ) -> dict[str, Any] | None:
        """Persist structured fact/logic judgment JSON and companion Markdown."""
        clean_md = normalize_markdown(fact_check_md).strip()
        now = utc_now_precise()
        payload = dict(judgment or {})
        payload.setdefault("status", "done")
        payload.setdefault("model_used", str(model or "").strip()[:120])
        payload.setdefault("checked_at", now)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT id, source_meta_json FROM items WHERE id = ? AND deleted_at IS NULL",
                (int(item_id),),
            ).fetchone()
            if not row:
                return None
            meta = self._metadata(str(row["source_meta_json"] or "{}"))
            meta["judgment_model"] = str(model or "").strip()[:120]
            meta["judgment_at"] = now
            conn.execute(
                "UPDATE items SET fact_check_md = ?, judgment_json = ?, source_meta_json = ?, updated_at = ? WHERE id = ?",
                (
                    clean_md,
                    json.dumps(payload, ensure_ascii=False),
                    json.dumps(meta, ensure_ascii=False),
                    now,
                    int(item_id),
                ),
            )
            self._graduate_synced_queued(conn, int(item_id))
        self._run_action_probe_hook(int(item_id))
        return self.get_item(int(item_id), include_transcript=True)

    def _run_action_probe_hook(self, item_id: int) -> None:
        """Non-blocking zero-token push-layer probe hook (errors swallowed, never blocks pipeline)."""
        if self.read_only:
            return
        try:
            from favbrain.push_actions import probe_item_safely

            probe_item_safely(self, int(item_id))
        except Exception:
            pass

    def save_storyboard_result(
        self,
        item_id: int,
        *,
        storyboard_md: str,
        model: str,
    ) -> dict[str, Any] | None:
        """Persist full-video storyboard markdown."""
        clean_md = normalize_markdown(storyboard_md).strip()
        if not clean_md:
            raise ValueError("storyboard_md cannot be empty")
        now = utc_now_precise()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT id, source_meta_json FROM items WHERE id = ? AND deleted_at IS NULL",
                (int(item_id),),
            ).fetchone()
            if not row:
                return None
            meta = self._metadata(str(row["source_meta_json"] or "{}"))
            meta["storyboard_model"] = str(model or "").strip()[:120]
            meta["storyboard_at"] = now
            conn.execute(
                "UPDATE items SET storyboard_md = ?, source_meta_json = ?, updated_at = ? WHERE id = ?",
                (clean_md, json.dumps(meta, ensure_ascii=False), now, int(item_id)),
            )
            self._graduate_synced_queued(conn, int(item_id))
        self._run_action_probe_hook(int(item_id))
        return self.get_item(int(item_id), include_transcript=True)

    def _run_action_probe_hook(self, item_id: int) -> None:
        """Non-blocking zero-token push-layer probe hook (errors swallowed, never blocks pipeline)."""
        if self.read_only:
            return
        try:
            from favbrain.push_actions import probe_item_safely

            probe_item_safely(self, int(item_id))
        except Exception:
            pass

    def list_creator_works(
        self,
        author: str,
        *,
        platform: str | None = None,
        limit: int = 30,
        sort: str = "newest",
    ) -> dict[str, Any]:
        """Return enriched author profile KPIs (followers/following/likes/viral multiplier) and merged works."""
        from statistics import mean as _mean, median as _median
        from favbrain.ingest import canonicalize_url as _canon_url
        from favbrain.radar import (
            VIRAL_SCORE_RATIO_THRESHOLD,
            _build_creator_profile_payload,
            _compute_weighted_score,
            _creator_aliases_for_row,
            _extract_media_id_candidates,
            _radar_cover_proxy_url,
            _safe_bool_int,
            _safe_float,
            _safe_int,
            _safe_optional_int,
            _table_columns,
            find_creator_profile_for_author,
            normalize_radar_platform,
        )

        clean_author = (author or "").strip()
        if not clean_author:
            raise ValueError("Creator name cannot be empty")
        eff_limit = validate_limit(limit, default=30, minimum=1, maximum=100)
        clean_sort = str(sort or "newest").strip().lower()
        if clean_sort not in ("newest", "ratio", "likes", "score"):
            clean_sort = "newest"

        raw_plat = str(platform or "").strip().lower()
        has_plat_filter = bool(raw_plat) and raw_plat != "all"
        norm_filter_plat = normalize_radar_platform(raw_plat) if has_plat_filter else ""

        with self.connect() as conn:
            cols = self._items_columns(conn)
            conds = ["TRIM(i.author) = ?"]
            params: list[Any] = [clean_author]
            if "deleted_at" in cols:
                conds.append("i.deleted_at IS NULL")
            if has_plat_filter and "platform" in cols:
                if raw_plat == "podcast":
                    conds.append("i.platform IN ('xiaoyuzhou', 'podcast_rss')")
                elif norm_filter_plat == "wechat":
                    conds.append("LOWER(i.platform) IN ('wechat', 'wechat_mp')")
                else:
                    conds.append("LOWER(i.platform) = ?")
                    params.append(norm_filter_plat)
            where_sql = " AND ".join(conds)

            def _col_or(col: str, fallback: str) -> str:
                return f"i.{col}" if col in cols else f"{fallback} AS {col}"

            metric_exprs = ", ".join(
                _col_or(mc, "0") for mc in ("likes", "collects", "shares", "comments", "views")
            )
            fav_expr = _col_or("is_favorite", "1")
            struct_expr = (
                "(TRIM(COALESCE(i.structured_md, '')) != '') AS has_structured"
                if "structured_md" in cols
                else "0 AS has_structured"
            )
            sb_expr = (
                "(TRIM(COALESCE(i.storyboard_md, '')) != '') AS has_storyboard"
                if "storyboard_md" in cols
                else "0 AS has_storyboard"
            )
            if "judgment_json" in cols and "fact_check_md" in cols:
                jm_expr = "(i.judgment_json NOT IN ('', '{}') OR i.fact_check_md != '') AS has_judgment"
            elif "judgment_json" in cols:
                jm_expr = "(i.judgment_json NOT IN ('', '{}')) AS has_judgment"
            elif "fact_check_md" in cols:
                jm_expr = "(i.fact_check_md != '') AS has_judgment"
            else:
                jm_expr = "0 AS has_judgment"
            if "deconstruct_status" in cols and "deconstruct_md" in cols:
                td_expr = "(i.deconstruct_status = 'done' AND i.deconstruct_md != '') AS has_teardown"
            elif "deconstruct_md" in cols:
                td_expr = "(TRIM(COALESCE(i.deconstruct_md, '')) != '') AS has_teardown"
            else:
                td_expr = "0 AS has_teardown"
            meta_expr = _col_or("source_meta_json", "'{}'")

            if "is_favorite" in cols:
                fav_total_row = conn.execute(
                    f"SELECT COUNT(*) FROM items i WHERE {where_sql} AND COALESCE(i.is_favorite, 1) != 0",
                    params,
                ).fetchone()
                favorite_total = _safe_int(fav_total_row[0] if fav_total_row else 0, 0)
            else:
                total_row = conn.execute(f"SELECT COUNT(*) FROM items i WHERE {where_sql}", params).fetchone()
                favorite_total = _safe_int(total_row[0] if total_row else 0, 0)

            def _item_num_sql(col: str) -> str:
                return f"COALESCE(CASE WHEN typeof(i.{col}) IN ('integer','real') THEN i.{col} ELSE 0 END, 0)" if col in cols else "0"

            weighted_sql = (
                f"({_item_num_sql('likes')} * 1.0 + {_item_num_sql('collects')} * 2.5 "
                f"+ {_item_num_sql('comments')} * 2.0 + {_item_num_sql('shares')} * 3.0)"
            )
            created_ord = "i.created_at DESC, i.id DESC" if "created_at" in cols else "i.id DESC"
            if clean_sort == "likes" and "likes" in cols:
                items_order_sql = f"{_item_num_sql('likes')} DESC, {weighted_sql} DESC, {created_ord}"
            elif clean_sort in ("score", "ratio"):
                items_order_sql = f"{weighted_sql} DESC, {created_ord}"
            else:
                items_order_sql = created_ord

            pre_merge_cap = max(eff_limit, 2000)
            rows = conn.execute(
                f"""
                SELECT
                    i.id,
                    {_col_or("title", "''")},
                    {_col_or("url", "''")},
                    {_col_or("platform", "'web'")},
                    {_col_or("author", "''")},
                    {_col_or("cover_url", "''")},
                    {_col_or("summary", "''")},
                    {_col_or("duration_sec", "0")},
                    {metric_exprs},
                    {fav_expr},
                    {_col_or("is_read", "0")},
                    {meta_expr},
                    {struct_expr},
                    {sb_expr},
                    {jm_expr},
                    {td_expr},
                    {_col_or("created_at", "''")},
                    {_col_or("updated_at", "''")}
                FROM items i
                WHERE {where_sql}
                ORDER BY {items_order_sql}
                LIMIT ?
                """,
                [*params, pre_merge_cap],
            ).fetchall()

            works: list[dict[str, Any]] = []
            resolved_platform = norm_filter_plat if has_plat_filter else ""
            author_handle = ""
            for r in rows:
                d = dict(r)
                meta = self._metadata(str(d.pop("source_meta_json", "{}") or "{}"))
                if not author_handle:
                    author_handle = str(meta.get("author_handle") or "").strip()
                if not resolved_platform:
                    resolved_platform = str(d.get("platform") or "")
                for mc in ("likes", "collects", "shares", "comments", "views", "duration_sec"):
                    d[mc] = max(0, _safe_int(d.get(mc), 0))
                d["is_favorite"] = _safe_bool_int(d.get("is_favorite"), 1 if "is_favorite" not in cols else 0)
                d["is_read"] = _safe_bool_int(d.get("is_read"), 0)
                d["has_structured"] = bool(d.get("has_structured"))
                d["has_storyboard"] = bool(d.get("has_storyboard"))
                d["has_judgment"] = bool(d.get("has_judgment"))
                d["has_teardown"] = bool(d.get("has_teardown"))
                d["source_kind"] = "saved" if d["is_favorite"] else "local"
                d["published_at"] = str(meta.get("published_at") or d.get("created_at") or "")
                d["weighted_score"] = _compute_weighted_score(
                    d["likes"], d["collects"], d["comments"], d["shares"], d["views"]
                )
                sr_val = max(0.0, _safe_float(meta.get("score_ratio"), 0.0))
                d["score_ratio"] = round(sr_val, 2) if sr_val > 0 else 0.0
                d["viral_multiplier"] = d["score_ratio"]
                d["is_viral"] = 1 if (d["score_ratio"] >= VIRAL_SCORE_RATIO_THRESHOLD) else 0
                d["video_key"] = str(meta.get("radar_video_key") or "")
                d["cover_proxy_url"] = f"/api/items/{d['id']}/cover" if d.get("cover_url") else ""
                d["_media_ids"] = _extract_media_id_candidates(d.get("url"), video_key=d["video_key"])
                d["_matched_radar"] = False
                works.append(d)

            creator_row = find_creator_profile_for_author(
                conn,
                clean_author,
                platform=resolved_platform or norm_filter_plat or None,
                author_handle=author_handle,
            )

            # Enrich local items with matching radar_videos and merge unsaved radar works (schema-safe & sorted before limit).
            radar_vrows: list[sqlite3.Row] = []
            if creator_row is not None and self._has_table(conn, "radar_videos"):
                rv_cols = _table_columns(conn, "radar_videos")
                alias_keys = _creator_aliases_for_row(creator_row)
                if alias_keys and "creator_key" in rv_cols:
                    def _rv_or(col: str, fallback: str) -> str:
                        return col if col in rv_cols else f"{fallback} AS {col}"

                    def _rv_num(col: str) -> str:
                        return f"COALESCE(CASE WHEN typeof({col}) IN ('integer','real') THEN {col} ELSE 0 END, 0)" if col in rv_cols else "0"

                    rv_order_parts: list[str] = []
                    if clean_sort == "ratio" and "score_ratio" in rv_cols:
                        rv_order_parts.append(f"{_rv_num('score_ratio')} DESC")
                    elif clean_sort == "likes" and "likes" in rv_cols:
                        rv_order_parts.append(f"{_rv_num('likes')} DESC")
                    elif clean_sort == "score" and "weighted_score" in rv_cols:
                        rv_order_parts.append(f"{_rv_num('weighted_score')} DESC")
                    if "published_ts" in rv_cols:
                        rv_order_parts.append("published_ts DESC")
                    if "published_at" in rv_cols:
                        rv_order_parts.append("published_at DESC")
                    if "updated_at" in rv_cols:
                        rv_order_parts.append("updated_at DESC")
                    rv_order_sql = f"ORDER BY {', '.join(rv_order_parts)}" if rv_order_parts else ""
                    rv_struct = "(TRIM(COALESCE(structured_md, '')) != '') AS has_structured" if "structured_md" in rv_cols else "0 AS has_structured"
                    rv_viral = "(TRIM(COALESCE(viral_md, '')) != '') AS has_teardown" if "viral_md" in rv_cols else "0 AS has_teardown"
                    ph = ",".join("?" for _ in alias_keys)
                    radar_vrows = conn.execute(
                        f"""
                        SELECT
                            {_rv_or("video_key", "''")},
                            creator_key,
                            {_rv_or("platform", "'web'")},
                            {_rv_or("video_id", "''")},
                            {_rv_or("author_nickname", "''")},
                            {_rv_or("title", "''")},
                            {_rv_or("desc", "''")},
                            {_rv_or("url", "''")},
                            {_rv_or("published_at", "''")},
                            {_rv_or("published_ts", "0")},
                            {_rv_or("duration_sec", "0")},
                            {_rv_or("cover_url", "''")},
                            {_rv_or("likes", "0")},
                            {_rv_or("collects", "0")},
                            {_rv_or("comments", "0")},
                            {_rv_or("shares", "0")},
                            {_rv_or("views", "0")},
                            {_rv_or("weighted_score", "0")},
                            {_rv_or("creator_median_score", "0")},
                            {_rv_or("score_ratio", "0")},
                            {_rv_or("is_viral", "0")},
                            {_rv_or("favorite_item_id", "NULL")},
                            {_rv_or("in_favorites", "0")},
                            {rv_struct},
                            {rv_viral},
                            {_rv_or("updated_at", "''")}
                        FROM radar_videos
                        WHERE creator_key IN ({ph})
                        {rv_order_sql}
                        LIMIT ?
                        """,
                        [*alias_keys, pre_merge_cap],
                    ).fetchall()

            local_by_id = {int(w["id"]): w for w in works if w.get("id")}
            local_by_canon: dict[str, dict[str, Any]] = {}
            local_by_mid: dict[str, dict[str, Any]] = {}
            for w in works:
                u = str(w.get("url") or "").strip()
                if u:
                    local_by_canon[u] = w
                    if is_safe_http_url(u):
                        local_by_canon[_canon_url(u)] = w
                for mid in w.get("_media_ids") or ():
                    if len(mid) >= 6:
                        local_by_mid.setdefault(mid, w)

            extra_radar_works: list[dict[str, Any]] = []
            for rv in radar_vrows:
                rd = dict(rv)
                vk = str(rd.get("video_key") or "")
                ru = str(rd.get("url") or "").strip()
                fav_item_id = _safe_optional_int(rd.get("favorite_item_id"))
                matched = local_by_id.get(fav_item_id) if fav_item_id is not None else None
                if matched is None and ru:
                    matched = local_by_canon.get(ru) or (local_by_canon.get(_canon_url(ru)) if is_safe_http_url(ru) else None)
                if matched is None:
                    for mid in _extract_media_id_candidates(ru, str(rd.get("video_id") or ""), vk):
                        if len(mid) >= 6 and mid in local_by_mid:
                            matched = local_by_mid[mid]
                            break
                r_likes = max(0, _safe_int(rd.get("likes"), 0))
                r_collects = max(0, _safe_int(rd.get("collects"), 0))
                r_shares = max(0, _safe_int(rd.get("shares"), 0))
                r_comments = max(0, _safe_int(rd.get("comments"), 0))
                r_views = max(0, _safe_int(rd.get("views"), 0))
                r_duration = max(0, _safe_int(rd.get("duration_sec"), 0))
                r_ws = max(0.0, _safe_float(rd.get("weighted_score"), 0.0))
                if r_ws <= 0:
                    r_ws = _compute_weighted_score(r_likes, r_collects, r_comments, r_shares, r_views)
                r_sr = max(0.0, _safe_float(rd.get("score_ratio"), 0.0))
                r_med = max(0.0, _safe_float(rd.get("creator_median_score"), 0.0))
                r_is_viral = _safe_bool_int(rd.get("is_viral"), 0)
                if matched is not None:
                    matched["_matched_radar"] = True
                    if r_sr > 0:
                        matched["score_ratio"] = round(r_sr, 2)
                        matched["viral_multiplier"] = round(r_sr, 2)
                    if r_ws > _safe_float(matched.get("weighted_score"), 0.0):
                        matched["weighted_score"] = round(r_ws, 2)
                    if r_med > 0:
                        matched["creator_median_score"] = round(r_med, 2)
                    matched["is_viral"] = 1 if (r_is_viral or _safe_float(matched.get("score_ratio"), 0.0) >= VIRAL_SCORE_RATIO_THRESHOLD) else 0
                    if vk and not matched.get("video_key"):
                        matched["video_key"] = vk
                    for mc, rv_val in (
                        ("likes", r_likes),
                        ("collects", r_collects),
                        ("shares", r_shares),
                        ("comments", r_comments),
                        ("views", r_views),
                        ("duration_sec", r_duration),
                    ):
                        if rv_val > matched[mc]:
                            matched[mc] = rv_val
                else:
                    extra_radar_works.append(
                        {
                            "id": None,
                            "video_key": vk,
                            "title": str(rd.get("title") or ru or vk),
                            "url": ru,
                            "platform": normalize_radar_platform(rd.get("platform")),
                            "author": str(rd.get("author_nickname") or clean_author),
                            "cover_url": str(rd.get("cover_url") or ""),
                            "cover_proxy_url": _radar_cover_proxy_url(vk, str(rd.get("cover_url") or ""), None),
                            "summary": str(rd.get("desc") or "")[:240],
                            "duration_sec": r_duration,
                            "likes": r_likes,
                            "collects": r_collects,
                            "shares": r_shares,
                            "comments": r_comments,
                            "views": r_views,
                            "weighted_score": round(r_ws, 2),
                            "creator_median_score": round(r_med, 2),
                            "score_ratio": round(r_sr, 2),
                            "viral_multiplier": round(r_sr, 2) if r_sr > 0 else 0.0,
                            "is_viral": 1 if (r_is_viral or r_sr >= VIRAL_SCORE_RATIO_THRESHOLD) else 0,
                            "is_favorite": 0,
                            "is_read": 0,
                            "has_structured": bool(rd.get("has_structured")),
                            "has_storyboard": False,
                            "has_judgment": False,
                            "has_teardown": bool(rd.get("has_teardown")),
                            "source_kind": "radar",
                            "published_at": str(rd.get("published_at") or ""),
                            "created_at": str(rd.get("published_at") or rd.get("updated_at") or ""),
                            "updated_at": str(rd.get("updated_at") or ""),
                            "_matched_radar": True,
                        }
                    )

            merged_works = [*works, *extra_radar_works]
            profile = _build_creator_profile_payload(
                conn,
                creator_row,
                author_fallback=clean_author,
                platform_fallback=resolved_platform or "web",
                items_works=works,
            )

        # Backfill per-work multiplier from creator median score (newest 20 works, independent of requested sort).
        fallback_med = max(0.0, _safe_float(profile.get("creator_median_score"), 0.0))
        if fallback_med <= 0:
            newest_for_med = sorted(
                merged_works,
                key=lambda w: str(w.get("published_at") or w.get("created_at") or ""),
                reverse=True,
            )
            pos_scores = [
                _safe_float(w.get("weighted_score"), 0.0)
                for w in newest_for_med
                if _safe_float(w.get("weighted_score"), 0.0) > 0
            ]
            if len(pos_scores) >= 2:
                med_val = _safe_float(_median(pos_scores[:20]), 0.0)
                if math.isfinite(med_val) and med_val > 0:
                    fallback_med = med_val
                    rounded_med = round(fallback_med, 2)
                    profile["creator_median_score"] = rounded_med if math.isfinite(rounded_med) else None

        ratios_all: list[float] = []
        viral_count_30d = 0
        for w in merged_works:
            matched_radar = bool(w.pop("_matched_radar", False))
            w.pop("_media_ids", None)
            sr = max(0.0, _safe_float(w.get("score_ratio"), 0.0))
            ws = max(0.0, _safe_float(w.get("weighted_score"), 0.0))
            if sr <= 0 and fallback_med > 0 and ws > 0:
                cand_sr = ws / max(fallback_med, 1.0)
                if math.isfinite(cand_sr) and cand_sr > 0:
                    rounded_sr = round(cand_sr, 2)
                    sr = rounded_sr if math.isfinite(rounded_sr) else 0.0
                    w["score_ratio"] = sr
                    w["viral_multiplier"] = sr
            if sr > 0 and math.isfinite(sr):
                ratios_all.append(sr)
            is_hit = _safe_bool_int(w.get("is_viral"), 0) != 0 or sr >= VIRAL_SCORE_RATIO_THRESHOLD
            if not is_hit and creator_row is None and not matched_radar and sr <= 0:
                is_hit = w["likes"] >= 5000 or w["collects"] >= 2000
            w["is_viral"] = 1 if is_hit else 0
            if is_hit:
                viral_count_30d += 1

        if ratios_all and not profile.get("max_score_ratio"):
            max_raw = max(ratios_all)
            max_r = round(max_raw, 2) if math.isfinite(max_raw) else None
            if max_r is not None and not math.isfinite(max_r):
                max_r = None
            try:
                avg_raw = float(_mean(ratios_all))
            except (OverflowError, ValueError):
                avg_raw = float("nan")
            avg_r = round(avg_raw, 2) if math.isfinite(avg_raw) else None
            if avg_r is not None and not math.isfinite(avg_r):
                avg_r = None
            profile["max_score_ratio"] = max_r
            profile["viral_multiplier"] = max_r
            profile["avg_score_ratio"] = avg_r

        if clean_sort == "ratio":
            merged_works.sort(
                key=lambda w: (_safe_float(w.get("score_ratio"), 0.0), _safe_float(w.get("weighted_score"), 0.0), str(w.get("published_at") or w.get("created_at") or "")),
                reverse=True,
            )
        elif clean_sort == "likes":
            merged_works.sort(
                key=lambda w: (_safe_int(w.get("likes"), 0), _safe_float(w.get("weighted_score"), 0.0), str(w.get("published_at") or w.get("created_at") or "")),
                reverse=True,
            )
        elif clean_sort == "score":
            merged_works.sort(
                key=lambda w: (_safe_float(w.get("weighted_score"), 0.0), _safe_float(w.get("score_ratio"), 0.0), str(w.get("published_at") or w.get("created_at") or "")),
                reverse=True,
            )
        else:
            merged_works.sort(
                key=lambda w: (str(w.get("published_at") or w.get("created_at") or ""), _safe_int(w.get("id"), 0)),
                reverse=True,
            )

        sliced_works = merged_works[:eff_limit]
        profile["favorite_count"] = favorite_total
        effective_viral_count = (
            _safe_int(profile.get("viral_count"), 0)
            if creator_row is not None
            else viral_count_30d
        )

        return {
            "author": profile["author"] or clean_author,
            "platform": profile["platform"] or resolved_platform or "web",
            "works_count": profile["work_count"],
            "works_30d_count": len(sliced_works),
            "viral_count_30d": max(viral_count_30d, effective_viral_count) if creator_row is None else effective_viral_count,
            "favorite_count": favorite_total,
            "recent_works": sliced_works,
            "sort": clean_sort,
            "profile": profile,
            "creator_key": profile["creator_key"],
            "has_radar_profile": profile["has_radar_profile"],
            "follower_count": profile["follower_count"],
            "current_fans": profile["current_fans"],
            "following_count": profile["following_count"],
            "follows_count": profile["follows_count"],
            "total_likes": profile["total_likes"],
            "total_favorited": profile["total_favorited"],
            "likes_label_kind": profile["likes_label_kind"],
            "work_count": profile["work_count"],
            "synced_works_count": profile["synced_works_count"],
            "viral_count": profile["viral_count"],
            "viral_multiplier": profile["viral_multiplier"],
            "max_score_ratio": profile["max_score_ratio"],
            "avg_score_ratio": profile["avg_score_ratio"],
            "creator_median_score": profile["creator_median_score"],
            "avg_likes": profile["avg_likes"],
            "avg_views": profile["avg_views"],
            "delta_fans_1d": profile["delta_fans_1d"],
            "delta_fans_7d": profile["delta_fans_7d"],
            "bio": profile["bio"],
            "profile_url": profile["profile_url"],
            "watch_group": profile["watch_group"],
            "pinned": profile["pinned"],
            "active": profile["active"],
        }

    def get_overview(self) -> dict[str, Any]:
        counts = {"queued": 0, "processing": 0, "ready": 0, "partial": 0, "failed": 0, "total": 0}
        with self.connect() as conn:
            total_items = conn.execute("SELECT COUNT(*) FROM items WHERE deleted_at IS NULL").fetchone()[0]
            removed = conn.execute("SELECT COUNT(*) FROM items WHERE deleted_at IS NOT NULL").fetchone()[0]
            unfiled = conn.execute("SELECT COUNT(*) FROM items WHERE deleted_at IS NULL AND folder_id IS NULL").fetchone()[0]
            unread_items = conn.execute("SELECT COUNT(*) FROM items WHERE deleted_at IS NULL AND is_read = 0").fetchone()[0]
            teardown_done = conn.execute(
                "SELECT COUNT(*) FROM items WHERE deleted_at IS NULL AND deconstruct_status = 'done' AND deconstruct_md != ''"
            ).fetchone()[0]
            structured_items = conn.execute(
                "SELECT COUNT(*) FROM items WHERE deleted_at IS NULL AND structured_md != ''"
            ).fetchone()[0]
            cols = self._items_columns(conn) if self.read_only else {"storyboard_md", "judgment_json"}
            storyboard_items = (
                conn.execute("SELECT COUNT(*) FROM items WHERE deleted_at IS NULL AND storyboard_md != ''").fetchone()[0]
                if "storyboard_md" in cols
                else 0
            )
            judgment_items = (
                conn.execute(
                    "SELECT COUNT(*) FROM items WHERE deleted_at IS NULL AND (judgment_json NOT IN ('', '{}') OR fact_check_md != '')"
                ).fetchone()[0]
                if "judgment_json" in cols
                else conn.execute("SELECT COUNT(*) FROM items WHERE deleted_at IS NULL AND fact_check_md != ''").fetchone()[0]
            )
            status_rows = conn.execute("SELECT status, COUNT(*) AS cnt FROM items WHERE deleted_at IS NULL GROUP BY status").fetchall()
            for r in status_rows:
                norm = normalize_item_status(r["status"])
                cnt = int(r["cnt"])
                counts["total"] += cnt
                if norm in counts:
                    counts[norm] += cnt
            total_skills = conn.execute("SELECT COUNT(*) FROM skills s LEFT JOIN items i ON i.id = s.item_id WHERE i.deleted_at IS NULL").fetchone()[0]
            platform_rows = conn.execute(
                "SELECT platform, COUNT(*) AS cnt FROM items WHERE deleted_at IS NULL GROUP BY platform"
            ).fetchall()
            action_ready_count = 0
            action_needs_confirm_count = 0
            action_detected_count = 0
            if self._has_table(conn, "action_queue"):
                aq_rows = conn.execute(
                    """
                    SELECT aq.kind, aq.status, COUNT(*) AS cnt
                    FROM action_queue aq
                    JOIN items i ON i.id = aq.item_id
                    WHERE i.deleted_at IS NULL
                    GROUP BY aq.kind, aq.status
                    """
                ).fetchall()
                for ar in aq_rows:
                    st = str(ar["status"] or "")
                    kd = str(ar["kind"] or "")
                    cnt = int(ar["cnt"] or 0)
                    if st == "ready" and kd == "prompt":
                        action_ready_count += cnt
                    elif st == "needs_confirm":
                        action_needs_confirm_count += cnt
                    elif st == "detected":
                        action_detected_count += cnt
            chat_sessions_count = 0
            if self._has_table(conn, "item_chat_sessions"):
                s_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(item_chat_sessions)").fetchall()}
                if "radar_video_key" in s_cols and self._has_table(conn, "radar_videos"):
                    chat_sessions_count = int(
                        conn.execute(
                            """
                            SELECT COUNT(*)
                            FROM item_chat_sessions s
                            LEFT JOIN items i ON i.id = s.item_id
                            LEFT JOIN radar_videos rv
                              ON s.item_id IS NULL AND s.radar_video_key != '' AND rv.video_key = s.radar_video_key
                            WHERE (s.item_id IS NOT NULL AND i.id IS NOT NULL AND i.deleted_at IS NULL)
                               OR (s.item_id IS NULL AND s.radar_video_key != '' AND rv.video_key IS NOT NULL)
                            """
                        ).fetchone()[0]
                    )
                else:
                    chat_sessions_count = int(
                        conn.execute(
                            """
                            SELECT COUNT(*)
                            FROM item_chat_sessions s
                            JOIN items i ON i.id = s.item_id
                            WHERE i.deleted_at IS NULL
                            """
                        ).fetchone()[0]
                    )
            radar_creators_count = 0
            radar_videos_count = 0
            radar_viral_count = 0
            radar_deconstructions_count = 0
            radar_references_count = 0
            if self._has_table(conn, "radar_creators"):
                radar_creators_count = int(
                    conn.execute("SELECT COUNT(*) FROM radar_creators WHERE active = 1").fetchone()[0]
                )
            if self._has_table(conn, "radar_videos"):
                rv_row = conn.execute(
                    "SELECT COUNT(*) AS total, SUM(CASE WHEN is_viral = 1 THEN 1 ELSE 0 END) AS viral FROM radar_videos"
                ).fetchone()
                radar_videos_count = int(rv_row["total"] or 0)
                radar_viral_count = int(rv_row["viral"] or 0)
            if self._has_table(conn, "radar_deconstructions"):
                radar_deconstructions_count = int(
                    conn.execute("SELECT COUNT(*) FROM radar_deconstructions").fetchone()[0]
                )
            if self._has_table(conn, "radar_references"):
                radar_references_count = int(
                    conn.execute("SELECT COUNT(*) FROM radar_references").fetchone()[0]
                )
        platforms = {r["platform"]: r["cnt"] for r in platform_rows}
        platforms["podcast"] = platforms.get("xiaoyuzhou", 0) + platforms.get("podcast_rss", 0)
        classified_items = max(0, int(total_items) - int(unfiled))
        teardown_pending = max(0, int(total_items) - int(teardown_done))
        action_pending_count = action_ready_count + action_needs_confirm_count + action_detected_count
        return {
            "total_items": total_items,
            "deleted_items": removed,
            "unfiled": unfiled,
            "classified_items": classified_items,
            "unclassified_items": unfiled,
            "teardown_done_items": teardown_done,
            "teardown_pending_items": teardown_pending,
            "structured_items": structured_items,
            "storyboard_items": storyboard_items,
            "judgment_items": judgment_items,
            "unread_items": unread_items,
            "pending_items": counts["queued"],
            "queued_items": counts["queued"],
            "processing_items": counts["processing"],
            "ready_items": counts["ready"],
            "partial_items": counts["partial"],
            "failed_items": counts["failed"],
            "queue": counts,
            "total_skills": total_skills,
            "action_ready_count": action_ready_count,
            "action_needs_confirm_count": action_needs_confirm_count,
            "action_detected_count": action_detected_count,
            "action_pending_count": action_pending_count,
            "chat_sessions_count": chat_sessions_count,
            "radar_creators_count": radar_creators_count,
            "radar_videos_count": radar_videos_count,
            "radar_viral_count": radar_viral_count,
            "radar_deconstructions_count": radar_deconstructions_count,
            "radar_references_count": radar_references_count,
            "platforms": platforms,
            "x_type_counts": self.count_x_types(),
            "folders": self.list_folders(),
        }
