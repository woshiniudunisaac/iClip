"""Unified waiting queue state tracker, snapshot builder, and safe control operations.

Domain: Queue Single Source of Truth (Item + Radar Job Tracking, Priority, Cancel, Retry, Clear Recent)
IO: Local SQLite (`queue_jobs` and `items` tables) with thread-local nested job tracking; zero network or AI calls.
Docs: docs/开发文档.md (D-11) and docs/产品文档.md (F-13).
"""

from __future__ import annotations

import contextlib
import json
import re
import sqlite3
import threading
import time
from collections.abc import Iterator, Mapping
from datetime import datetime, timezone
from typing import Any

from favbrain.config import validate_limit
from favbrain.security import redact_error
from favbrain.storage import StaleClaimError, Storage, _parse_iso_utc, utc_now_precise

JOB_TYPE_LABELS: dict[str, str] = {
    "extract_read": "提取原文与精读",
    "structure": "提取原文与精读",
    "teardown": "爆款拆解",
    "keyframes": "补抽关键帧",
    "transcribe": "语音转写",
    "retranscribe": "语音转写",
    "classify": "AI 自动分类",
    "storyboard": "生成全篇分镜",
    "fact_check": "真伪与逻辑审查",
    "skill_distill": "提炼技能",
    "extract_wisdom": "深度提炼洞察",
}

_PATTERN_TO_JOB_TYPE: dict[str, str] = {
    "viral_teardown": "teardown",
    "fact_check": "fact_check",
    "skill_distill": "skill_distill",
    "extract_wisdom": "extract_wisdom",
}

_VALID_TARGET_TYPES = frozenset({"item", "radar"})
_ACTIVE_JOBS_LOCAL = threading.local()
_MAX_ERROR_LEN = 140
_DONE_LIMIT_DEFAULT = 8


def job_type_label(job_type: str) -> str:
    """Return concise Chinese display label for a queue job type key."""
    key = str(job_type or "").strip().lower()
    return JOB_TYPE_LABELS.get(key, "提取原文与精读")


def job_type_for_pattern(pattern: str) -> tuple[str, str]:
    """Map an item analysis pattern name to (job_type_key, Chinese label)."""
    clean = str(pattern or "").strip().lower()
    key = _PATTERN_TO_JOB_TYPE.get(clean, "extract_read")
    return key, job_type_label(key)


def _elapsed_seconds(start_iso: str, end_dt: datetime) -> int:
    dt = _parse_iso_utc(start_iso)
    if dt is None:
        return 0
    return max(0, int((end_dt - dt).total_seconds()))


def _duration_seconds(start_iso: str, end_iso: str) -> int:
    dt_s = _parse_iso_utc(start_iso)
    dt_e = _parse_iso_utc(end_iso)
    if dt_s is None or dt_e is None:
        return 0
    return max(0, int((dt_e - dt_s).total_seconds()))


def humanize_queue_error(raw: Any) -> str:
    """Redact host paths/secrets and distill tracebacks into a concise, readable Chinese message.

    Preserves safe printable characters (including untrusted HTML tokens so frontends escape them properly).
    """
    text = redact_error(str(raw or "")).strip()
    if not text:
        return "处理未完成，可点击重试"

    # Strip multi-line Python tracebacks down to the final exception line.
    if "\n" in text:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if any(ln.startswith("Traceback ") or ln.startswith("File ") for ln in lines):
            text = lines[-1] if lines else text
        else:
            text = " · ".join(lines[:2])
    text = re.sub(r"\s+", " ", text).strip()
    lower = text.lower()

    if "timeout" in lower or "timed out" in lower or "504" in lower or "超时" in text:
        return "处理超时，请稍后重试"
    if "database is locked" in lower or ("sqlite" in lower and "busy" in lower):
        return "本地数据库短暂忙碌，请稍后重试"
    if "ai_config_error" in lower or "未配置" in text or "已禁用" in text:
        return "本机 AI 工具未配置或未启用，请检查设置"
    if "caption_only" in lower or "未获取到完整口播逐字稿" in text or "仅拿到视频简介" in text:
        return "仅获取到简介，缺少完整逐字稿"
    if (
        "401" in lower
        or "403" in lower
        or "auth_required" in lower
        or "auth_expired" in lower
        or "登录态" in text
        or "登录失效" in text
    ):
        return "来源登录态失效或受限，请检查连接器"
    if "429" in lower or "rate_limited" in lower or "risk_control" in lower or "限流" in text:
        return "触发平台限流，请稍后再试"
    if "ssrf" in lower or "invalid url" in lower:
        return "链接地址无效或受安全策略拦截"
    if "lease expired" in lower or "stale worker" in lower:
        return "上次处理意外中断，可重新排队重试"
    if "not found" in lower and "pattern" in lower:
        return "分析模板不存在，请检查模板设置后重试"
    if "empty" in lower and ("markdown" in lower or "response" in lower or "output" in lower):
        return "AI 返回内容为空，请重试"
    if len(text) > _MAX_ERROR_LEN:
        return text[: _MAX_ERROR_LEN - 1].rstrip() + "…"
    return text


def _has_table(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    try:
        return {str(r["name"]) for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}
    except sqlite3.OperationalError:
        return set()


def _parse_int_id(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val if val > 0 else None
    s = str(val).strip()
    if s.isdigit() and int(s) > 0:
        return int(s)
    return None


def _normalize_target(target_type: str, target_key: str) -> tuple[str, str]:
    tt = str(target_type or "").strip().lower()
    if tt not in _VALID_TARGET_TYPES:
        raise ValueError("Invalid target_type; expected 'item' or 'radar'")
    tk = str(target_key or "").strip()
    if not tk or len(tk) > 256:
        raise ValueError("Field 'target_key' is required")
    if tt == "item":
        iid = _parse_int_id(tk)
        if iid is None:
            raise ValueError("Item target_key must be a positive integer")
        tk = str(iid)
    return tt, tk


def _active_map() -> dict[tuple[str, str], QueueJobHandle]:
    mapping = getattr(_ACTIVE_JOBS_LOCAL, "jobs", None)
    if mapping is None:
        mapping = {}
        _ACTIVE_JOBS_LOCAL.jobs = mapping
    return mapping


def _retry_sqlite_write(fn: Any, *, attempts: int = 6) -> Any:
    for attempt in range(attempts):
        try:
            return fn()
        except sqlite3.OperationalError as exc:
            msg = str(exc).lower()
            if ("locked" in msg or "busy" in msg) and attempt < attempts - 1:
                time.sleep(0.02 * (attempt + 1))
                continue
            raise
    return None


class QueueJobHandle:
    """Handle passed into tracked job blocks for real step updates and terminal status transitions."""

    def __init__(
        self,
        storage: Storage | None,
        job_id: int | None,
        *,
        step_total: int = 1,
        is_child: bool = False,
    ) -> None:
        self._storage = storage
        self.job_id = job_id
        self.step_total = max(1, int(step_total or 1))
        self._is_child = is_child
        self._terminal = False
        self._failed = False

    def step(self, step_index: int, step_label: str, *, step_total: int | None = None) -> None:
        if self._storage is None or self.job_id is None or self._storage.read_only:
            return
        if self._terminal and not self._is_child:
            return
        if step_total is not None and int(step_total) > 0:
            self.step_total = max(1, int(step_total))
        idx = max(1, min(self.step_total, int(step_index or 1)))
        label = str(step_label or "").strip()[:80]
        now = utc_now_precise()
        job_id = self.job_id
        storage = self._storage

        def _update() -> None:
            with storage.connect() as conn:
                conn.execute(
                    """
                    UPDATE queue_jobs
                    SET current_step = ?, step_index = ?, step_total = ?, updated_at = ?
                    WHERE id = ? AND status = 'running'
                    """,
                    (label, idx, self.step_total, now, job_id),
                )

        try:
            _retry_sqlite_write(_update, attempts=3)
        except sqlite3.Error:
            pass

    def mark_failed(self, error_message: Any) -> None:
        if self._storage is None or self.job_id is None or self._storage.read_only:
            return
        self._failed = True
        if self._is_child:
            return
        self._terminal = True
        clean_err = humanize_queue_error(error_message)
        now = utc_now_precise()
        job_id = self.job_id
        storage = self._storage

        def _update() -> None:
            with storage.connect() as conn:
                conn.execute(
                    """
                    UPDATE queue_jobs
                    SET status = 'failed', error_message = ?, finished_at = ?, updated_at = ?
                    WHERE id = ? AND status IN ('running', 'queued')
                    """,
                    (clean_err, now, now, job_id),
                )

        try:
            _retry_sqlite_write(_update, attempts=4)
        except sqlite3.Error:
            pass

    def mark_done(self) -> None:
        if self._storage is None or self.job_id is None or self._storage.read_only or self._is_child:
            return
        if self._terminal or self._failed:
            return
        self._terminal = True
        now = utc_now_precise()
        job_id = self.job_id
        storage = self._storage

        def _update() -> None:
            with storage.connect() as conn:
                conn.execute(
                    """
                    UPDATE queue_jobs
                    SET status = 'done', step_index = step_total, error_message = '',
                        finished_at = ?, updated_at = ?, dismissed_at = ''
                    WHERE id = ? AND status = 'running'
                    """,
                    (now, now, job_id),
                )

        try:
            _retry_sqlite_write(_update, attempts=4)
        except sqlite3.Error:
            pass


_NOOP_HANDLE = QueueJobHandle(None, None, step_total=1, is_child=True)


def enqueue_queue_job(
    storage: Storage,
    target_type: str,
    target_key: str | int,
    *,
    title: str = "",
    platform: str = "web",
    job_type: str = "extract_read",
    payload: dict[str, Any] | None = None,
    priority: int = 0,
) -> dict[str, Any] | None:
    """Idempotently enqueue a waiting job row for an item or radar video."""
    if storage.read_only:
        return None
    tt, tk = _normalize_target(target_type, str(target_key))
    jtype = str(job_type or "extract_read").strip().lower()
    if jtype not in JOB_TYPE_LABELS:
        jtype = "extract_read"
    clean_title = str(title or "").strip()[:300]
    clean_plat = str(platform or "web").strip().lower()[:32] or "web"
    payload_json = json.dumps(payload or {}, ensure_ascii=False)
    prio = max(0, int(priority or 0))
    now = utc_now_precise()

    def _op() -> dict[str, Any] | None:
        with storage.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not _has_table(conn, "queue_jobs"):
                return None
            existing = conn.execute(
                """
                SELECT * FROM queue_jobs
                WHERE target_type = ? AND target_key = ? AND status IN ('queued', 'running')
                ORDER BY CASE WHEN status = 'running' THEN 0 ELSE 1 END ASC, id ASC
                LIMIT 1
                """,
                (tt, tk),
            ).fetchone()
            if existing is not None:
                if existing["status"] == "running":
                    return dict(existing)
                next_prio = max(int(existing["priority"] or 0), prio)
                conn.execute(
                    """
                    UPDATE queue_jobs
                    SET title = CASE WHEN ? != '' THEN ? ELSE title END,
                        platform = CASE WHEN ? != '' THEN ? ELSE platform END,
                        job_type = ?, priority = ?, payload_json = ?, dismissed_at = '', updated_at = ?
                    WHERE id = ?
                    """,
                    (clean_title, clean_title, clean_plat, clean_plat, jtype, next_prio, payload_json, now, existing["id"]),
                )
                row = conn.execute("SELECT * FROM queue_jobs WHERE id = ?", (existing["id"],)).fetchone()
                return dict(row) if row else None
            cur = conn.execute(
                """
                INSERT INTO queue_jobs (
                    target_type, target_key, title, platform, job_type, status, priority,
                    current_step, step_index, step_total, error_message, payload_json,
                    queued_at, started_at, finished_at, updated_at, dismissed_at
                ) VALUES (?, ?, ?, ?, ?, 'queued', ?, '', 0, 0, '', ?, ?, '', '', ?, '')
                """,
                (tt, tk, clean_title, clean_plat, jtype, prio, payload_json, now, now),
            )
            row = conn.execute("SELECT * FROM queue_jobs WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row) if row else None

    try:
        return _retry_sqlite_write(_op, attempts=4)
    except sqlite3.Error:
        return None


@contextlib.contextmanager
def track_queue_job(
    storage: Storage,
    target_type: str,
    target_key: str | int,
    *,
    title: str = "",
    platform: str = "web",
    job_type: str = "extract_read",
    initial_step: str = "准备处理",
    step_total: int = 3,
    payload: dict[str, Any] | None = None,
) -> Iterator[QueueJobHandle]:
    """Track a real running job in `queue_jobs`, deduplicating nested calls on the same thread."""
    if storage.read_only:
        yield _NOOP_HANDLE
        return
    try:
        tt, tk = _normalize_target(target_type, str(target_key))
    except ValueError:
        yield _NOOP_HANDLE
        return

    active = _active_map()
    key = (tt, tk)
    existing_handle = active.get(key)
    if existing_handle is not None and existing_handle.job_id is not None:
        child = QueueJobHandle(
            storage,
            existing_handle.job_id,
            step_total=existing_handle.step_total,
            is_child=True,
        )
        if initial_step:
            child.step(1 if step_total <= 1 else 2, initial_step)
        yield child
        return

    jtype = str(job_type or "extract_read").strip().lower()
    if jtype not in JOB_TYPE_LABELS:
        jtype = "extract_read"
    clean_title = str(title or "").strip()[:300]
    clean_plat = str(platform or "web").strip().lower()[:32] or "web"
    clean_step = str(initial_step or "正在处理").strip()[:80]
    total = max(1, int(step_total or 1))
    now = utc_now_precise()
    job_id: int | None = None

    def _start() -> int | None:
        with storage.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not _has_table(conn, "queue_jobs"):
                return None
            queued_row = conn.execute(
                """
                SELECT id FROM queue_jobs
                WHERE target_type = ? AND target_key = ? AND status = 'queued'
                ORDER BY priority DESC, queued_at ASC, id ASC
                LIMIT 1
                """,
                (tt, tk),
            ).fetchone()
            if queued_row is not None:
                qid = int(queued_row["id"])
                conn.execute(
                    """
                    UPDATE queue_jobs
                    SET status = 'running',
                        title = CASE WHEN ? != '' THEN ? ELSE title END,
                        platform = CASE WHEN ? != '' THEN ? ELSE platform END,
                        job_type = ?,
                        current_step = ?, step_index = 1, step_total = ?,
                        error_message = '', started_at = ?, finished_at = '',
                        dismissed_at = '', updated_at = ?
                    WHERE id = ?
                    """,
                    (clean_title, clean_title, clean_plat, clean_plat, jtype, clean_step, total, now, now, qid),
                )
                return qid
            cur = conn.execute(
                """
                INSERT INTO queue_jobs (
                    target_type, target_key, title, platform, job_type, status, priority,
                    current_step, step_index, step_total, error_message, payload_json,
                    queued_at, started_at, finished_at, updated_at, dismissed_at
                ) VALUES (?, ?, ?, ?, ?, 'running', 0, ?, 1, ?, '', ?, ?, ?, '', ?, '')
                """,
                (
                    tt,
                    tk,
                    clean_title,
                    clean_plat,
                    jtype,
                    clean_step,
                    total,
                    json.dumps(payload or {}, ensure_ascii=False),
                    now,
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid) if cur.lastrowid else None

    try:
        job_id = _retry_sqlite_write(_start, attempts=4)
    except sqlite3.Error:
        job_id = None

    if job_id is None:
        yield _NOOP_HANDLE
        return

    handle = QueueJobHandle(storage, job_id, step_total=total, is_child=False)
    active[key] = handle
    try:
        yield handle
    except StaleClaimError:
        # Yield cleanly when another worker legitimately took over the lease.
        handle._terminal = True
        raise
    except Exception as exc:
        handle.mark_failed(exc)
        raise
    else:
        if not handle._failed and not handle._terminal:
            handle.mark_done()
    finally:
        if active.get(key) is handle:
            active.pop(key, None)


def list_queued_radar_jobs(storage: Storage, *, limit: int = 20) -> list[dict[str, Any]]:
    """Return queued radar jobs strictly ordered by priority DESC, queued_at ASC, id ASC."""
    limit = validate_limit(limit, default=20, minimum=1, maximum=200)
    with storage.connect() as conn:
        if not _has_table(conn, "queue_jobs"):
            return []
        rows = conn.execute(
            """
            SELECT * FROM queue_jobs
            WHERE target_type = 'radar' AND status = 'queued'
            ORDER BY priority DESC, queued_at ASC, id ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def _resolve_target_meta(
    conn: sqlite3.Connection,
    has_radar: bool,
    target_type: str,
    target_key: str,
    stored_title: str,
    stored_platform: str,
) -> tuple[str, str, bool]:
    """Return (title, platform, is_live) without leaking missing/deleted items."""
    title = str(stored_title or "").strip()
    platform = str(stored_platform or "web").strip().lower() or "web"
    if target_type == "item":
        iid = _parse_int_id(target_key)
        if iid is None:
            return title, platform, False
        row = conn.execute(
            "SELECT title, platform, deleted_at FROM items WHERE id = ?",
            (iid,),
        ).fetchone()
        if row is None or row["deleted_at"] is not None:
            return title, platform, False
        live_title = str(row["title"] or "").strip()
        live_plat = str(row["platform"] or "").strip().lower()
        return live_title or title or f"Item #{iid}", live_plat or platform, True
    if target_type == "radar":
        if not has_radar:
            return title or target_key, platform, True
        row = conn.execute(
            "SELECT title, platform FROM radar_videos WHERE video_key = ?",
            (target_key,),
        ).fetchone()
        if row is None:
            return title or target_key, platform, True
        live_title = str(row["title"] or "").strip()
        live_plat = str(row["platform"] or "").strip().lower()
        return live_title or title or target_key, live_plat or platform, True
    return title, platform, True


def _serialize_job_row(
    row: Mapping[str, Any],
    *,
    title: str,
    platform: str,
    now_dt: datetime,
    include_state: str,
) -> dict[str, Any]:
    tt = str(row.get("target_type") or "item")
    tk = str(row.get("target_key") or "")
    item_id = _parse_int_id(tk) if tt == "item" else None
    jtype_key = str(row.get("job_type") or "extract_read").strip().lower()
    jtype_zh = job_type_label(jtype_key)
    base: dict[str, Any] = {
        "id": f"job:{int(row['id'])}",
        "job_id": int(row["id"]),
        "target_type": tt,
        "target_key": tk,
        "item_id": item_id,
        "title": title,
        "platform": platform,
        "job_type_key": jtype_key,
        "job_type": jtype_zh,
    }
    if include_state == "running":
        started_at = str(row.get("started_at") or row.get("updated_at") or "")
        step_total = max(1, int(row.get("step_total") or 1))
        step_index = max(1, min(step_total, int(row.get("step_index") or 1)))
        base.update(
            {
                "current_step": str(row.get("current_step") or "正在处理").strip() or "正在处理",
                "step_index": step_index,
                "step_total": step_total,
                "started_at": started_at,
                "elapsed_sec": _elapsed_seconds(started_at, now_dt),
            }
        )
    elif include_state == "queued":
        queued_at = str(row.get("queued_at") or row.get("updated_at") or "")
        base.update(
            {
                "priority": int(row.get("priority") or 0),
                "queued_at": queued_at,
                "wait_sec": _elapsed_seconds(queued_at, now_dt),
            }
        )
    elif include_state == "failed":
        failed_at = str(row.get("finished_at") or row.get("updated_at") or "")
        base.update(
            {
                "error_message": humanize_queue_error(row.get("error_message")),
                "failed_at": failed_at,
            }
        )
    elif include_state == "done":
        started_at = str(row.get("started_at") or row.get("queued_at") or "")
        finished_at = str(row.get("finished_at") or row.get("updated_at") or "")
        dur = _duration_seconds(started_at, finished_at)
        base.update(
            {
                "started_at": started_at,
                "finished_at": finished_at,
                "duration_sec": dur,
                "elapsed_sec": dur,
            }
        )
    return base


def get_queue_snapshot(
    storage: Storage,
    *,
    limit: int = 50,
    done_limit: int = _DONE_LIMIT_DEFAULT,
) -> dict[str, Any]:
    """Build the unified, read-only waiting queue snapshot preserving legacy `get_queue_summary` keys."""
    limit = validate_limit(limit, default=50, minimum=1, maximum=200)
    done_limit = validate_limit(done_limit, default=_DONE_LIMIT_DEFAULT, minimum=1, maximum=50)
    now_dt = datetime.now(timezone.utc)
    server_time = now_dt.strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")
    legacy = storage.get_queue_summary(limit=limit)

    running_all: list[dict[str, Any]] = []
    queued_all: list[tuple[int, str, int, dict[str, Any]]] = []
    failed_all: list[tuple[str, dict[str, Any]]] = []
    recent_done: list[dict[str, Any]] = []

    seen_running: set[tuple[str, str]] = set()
    seen_queued: set[tuple[str, str]] = set()
    seen_failed: set[tuple[str, str]] = set()

    with storage.connect() as conn:
        has_jobs = _has_table(conn, "queue_jobs")
        has_radar = _has_table(conn, "radar_videos")

        if has_jobs:
            # Running rows
            r_rows = conn.execute(
                "SELECT * FROM queue_jobs WHERE status = 'running' ORDER BY started_at ASC, id ASC"
            ).fetchall()
            for r in r_rows:
                tt = str(r["target_type"] or "item")
                tk = str(r["target_key"] or "")
                title, plat, is_live = _resolve_target_meta(conn, has_radar, tt, tk, r["title"], r["platform"])
                if not is_live:
                    continue
                pair = (tt, tk)
                if pair in seen_running:
                    continue
                seen_running.add(pair)
                running_all.append(_serialize_job_row(dict(r), title=title, platform=plat, now_dt=now_dt, include_state="running"))

            # Queued rows
            q_rows = conn.execute(
                "SELECT * FROM queue_jobs WHERE status = 'queued' ORDER BY priority DESC, queued_at ASC, id ASC"
            ).fetchall()
            for r in q_rows:
                tt = str(r["target_type"] or "item")
                tk = str(r["target_key"] or "")
                title, plat, is_live = _resolve_target_meta(conn, has_radar, tt, tk, r["title"], r["platform"])
                if not is_live:
                    continue
                pair = (tt, tk)
                if pair in seen_running or pair in seen_queued:
                    continue
                seen_queued.add(pair)
                prio = int(r["priority"] or 0)
                qat = str(r["queued_at"] or r["updated_at"] or "")
                entry = _serialize_job_row(dict(r), title=title, platform=plat, now_dt=now_dt, include_state="queued")
                queued_all.append((-prio, qat, int(r["id"]), entry))

            # Non-dismissed failed rows
            f_rows = conn.execute(
                """
                SELECT * FROM queue_jobs
                WHERE status = 'failed' AND dismissed_at = ''
                ORDER BY finished_at DESC, updated_at DESC, id DESC
                LIMIT 200
                """
            ).fetchall()
            for r in f_rows:
                tt = str(r["target_type"] or "item")
                tk = str(r["target_key"] or "")
                title, plat, is_live = _resolve_target_meta(conn, has_radar, tt, tk, r["title"], r["platform"])
                if not is_live:
                    continue
                pair = (tt, tk)
                if pair in seen_running or pair in seen_queued or pair in seen_failed:
                    continue
                seen_failed.add(pair)
                entry = _serialize_job_row(dict(r), title=title, platform=plat, now_dt=now_dt, include_state="failed")
                failed_all.append((entry["failed_at"], entry))

            # Recent completed rows
            d_rows = conn.execute(
                """
                SELECT * FROM queue_jobs
                WHERE status = 'done' AND dismissed_at = ''
                ORDER BY finished_at DESC, id DESC
                LIMIT ?
                """,
                (done_limit * 2,),
            ).fetchall()
            for r in d_rows:
                if len(recent_done) >= done_limit:
                    break
                tt = str(r["target_type"] or "item")
                tk = str(r["target_key"] or "")
                title, plat, is_live = _resolve_target_meta(conn, has_radar, tt, tk, r["title"], r["platform"])
                if not is_live:
                    continue
                recent_done.append(_serialize_job_row(dict(r), title=title, platform=plat, now_dt=now_dt, include_state="done"))

        # Merge live items rows not already represented by queue_jobs (also handles legacy read-only DBs).
        item_cols = _table_columns(conn, "items")
        pattern_expr = "pattern" if "pattern" in item_cols else "'default' AS pattern"
        error_expr = "last_error" if "last_error" in item_cols else "'' AS last_error"
        prio_expr = "queue_priority" if "queue_priority" in item_cols else "0 AS queue_priority"
        started_expr = "processing_started_at" if "processing_started_at" in item_cols else "'' AS processing_started_at"

        item_rows = conn.execute(
            f"""
            SELECT id, platform, title, status, {pattern_expr}, {error_expr}, {prio_expr},
                   {started_expr}, created_at, updated_at
            FROM items
            WHERE deleted_at IS NULL AND status IN ('processing', 'queued', 'pending', 'failed', 'error', 'partial')
            ORDER BY id ASC
            """
        ).fetchall()

        for row in item_rows:
            iid = int(row["id"])
            pair = ("item", str(iid))
            raw_status = str(row["status"] or "").strip().lower()
            title = str(row["title"] or "").strip() or f"Item #{iid}"
            plat = str(row["platform"] or "web").strip().lower() or "web"
            jtype_key, jtype_zh = job_type_for_pattern(str(row["pattern"] or "default"))

            if raw_status == "processing":
                if pair in seen_running:
                    continue
                seen_running.add(pair)
                started_at = str(row["processing_started_at"] or row["updated_at"] or "")
                running_all.append(
                    {
                        "id": f"item:{iid}",
                        "job_id": None,
                        "target_type": "item",
                        "target_key": str(iid),
                        "item_id": iid,
                        "title": title,
                        "platform": plat,
                        "job_type_key": jtype_key,
                        "job_type": jtype_zh,
                        "current_step": "AI 结构化分析",
                        "step_index": 1,
                        "step_total": 3,
                        "started_at": started_at,
                        "elapsed_sec": _elapsed_seconds(started_at, now_dt),
                    }
                )
            elif raw_status in ("queued", "pending"):
                if pair in seen_running or pair in seen_queued:
                    continue
                seen_queued.add(pair)
                prio = int(row["queue_priority"] or 0)
                qat = str(row["created_at"] or row["updated_at"] or "")
                queued_all.append(
                    (
                        -prio,
                        qat,
                        1_000_000_000 + iid,
                        {
                            "id": f"item:{iid}",
                            "job_id": None,
                            "target_type": "item",
                            "target_key": str(iid),
                            "item_id": iid,
                            "title": title,
                            "platform": plat,
                            "job_type_key": jtype_key,
                            "job_type": jtype_zh,
                            "priority": prio,
                            "queued_at": qat,
                            "wait_sec": _elapsed_seconds(qat, now_dt),
                        },
                    )
                )
            elif raw_status in ("failed", "error", "partial"):
                if pair in seen_running or pair in seen_queued or pair in seen_failed:
                    continue
                seen_failed.add(pair)
                fat = str(row["updated_at"] or row["created_at"] or "")
                failed_all.append(
                    (
                        fat,
                        {
                            "id": f"item:{iid}",
                            "job_id": None,
                            "target_type": "item",
                            "target_key": str(iid),
                            "item_id": iid,
                            "title": title,
                            "platform": plat,
                            "job_type_key": jtype_key,
                            "job_type": jtype_zh,
                            "error_message": humanize_queue_error(row["last_error"]),
                            "failed_at": fat,
                        },
                    )
                )

    queued_all.sort(key=lambda tup: (tup[0], tup[1], tup[2]))
    queued_ordered: list[dict[str, Any]] = []
    for pos, (_, _, _, entry) in enumerate(queued_all, start=1):
        entry["position"] = pos
        queued_ordered.append(entry)

    failed_all.sort(key=lambda tup: tup[0], reverse=True)
    failed_ordered = [entry for _, entry in failed_all]

    summary = {
        "running_count": len(running_all),
        "queued_count": len(queued_ordered),
        "failed_count": len(failed_ordered),
        "done_recent_count": len(recent_done),
    }

    return {
        **legacy,
        "summary": summary,
        "running": running_all[:limit],
        "queued": queued_ordered[:limit],
        "recent_failed": failed_ordered[:limit],
        "recent_done": recent_done,
        "server_time": server_time,
    }


def _resolve_control_ref(
    *,
    job_ref: Any = None,
    target_type: str | None = None,
    target_key: str | None = None,
    item_id: Any = None,
) -> tuple[int | None, str | None, str | None]:
    """Parse API selector into (job_id, target_type, target_key)."""
    if job_ref is not None and str(job_ref).strip() != "":
        raw = str(job_ref).strip()
        if raw.startswith("job:"):
            jid = _parse_int_id(raw[4:])
            if jid is None:
                raise ValueError("Invalid job id")
            return jid, None, None
        if raw.startswith("item:"):
            iid = _parse_int_id(raw[5:])
            if iid is None:
                raise ValueError("Invalid item id")
            return None, "item", str(iid)
        if raw.startswith("radar:"):
            rkey = raw[6:].strip()
            if not rkey:
                raise ValueError("Invalid radar target key")
            return None, "radar", rkey
        num = _parse_int_id(raw)
        if num is not None:
            return num, None, None
        raise ValueError("Invalid queue job id")

    if item_id is not None and str(item_id).strip() != "":
        iid = _parse_int_id(item_id)
        if iid is None:
            raise ValueError("Invalid item_id")
        return None, "item", str(iid)

    if target_type and target_key:
        tt, tk = _normalize_target(target_type, target_key)
        return None, tt, tk

    raise ValueError("Provide 'id', 'item_id', or both 'target_type' and 'target_key'")


def _find_job_and_item_in_conn(
    conn: sqlite3.Connection,
    job_id: int | None,
    target_type: str | None,
    target_key: str | None,
    *,
    preferred_statuses: tuple[str, ...] = ("queued", "running", "failed"),
) -> tuple[sqlite3.Row | None, sqlite3.Row | None, str, str]:
    """Locate matching queue_jobs row and optional live items row inside an active transaction."""
    has_jobs = _has_table(conn, "queue_jobs")
    job_row: sqlite3.Row | None = None
    item_row: sqlite3.Row | None = None
    tt = target_type or ""
    tk = target_key or ""

    if job_id is not None and has_jobs:
        job_row = conn.execute("SELECT * FROM queue_jobs WHERE id = ?", (job_id,)).fetchone()
        if job_row is not None:
            tt = str(job_row["target_type"] or "item")
            tk = str(job_row["target_key"] or "")
        else:
            # Allow raw integer fallback matching an item ID when no queue_jobs row shares that id.
            cand = conn.execute("SELECT * FROM items WHERE id = ? AND deleted_at IS NULL", (job_id,)).fetchone()
            if cand is not None:
                tt = "item"
                tk = str(cand["id"])
                item_row = cand

    if tt == "item" and item_row is None:
        iid = _parse_int_id(tk)
        if iid is not None:
            item_row = conn.execute("SELECT * FROM items WHERE id = ? AND deleted_at IS NULL", (iid,)).fetchone()

    if job_row is None and has_jobs and tt and tk:
        ph = ", ".join("?" for _ in preferred_statuses)
        job_row = conn.execute(
            f"""
            SELECT * FROM queue_jobs
            WHERE target_type = ? AND target_key = ? AND status IN ({ph})
            ORDER BY id DESC
            LIMIT 1
            """,
            (tt, tk, *preferred_statuses),
        ).fetchone()
        if job_row is None:
            job_row = conn.execute(
                """
                SELECT * FROM queue_jobs
                WHERE target_type = ? AND target_key = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (tt, tk),
            ).fetchone()

    return job_row, item_row, tt, tk


def prioritize_queue_job(
    storage: Storage,
    *,
    job_ref: Any = None,
    target_type: str | None = None,
    target_key: str | None = None,
    item_id: Any = None,
) -> dict[str, Any]:
    """Move a waiting queue task to the very front (#1) atomically."""
    if storage.read_only:
        raise RuntimeError("Queue mutation not allowed in read-only mode")
    jid, tt_in, tk_in = _resolve_control_ref(
        job_ref=job_ref,
        target_type=target_type,
        target_key=target_key,
        item_id=item_id,
    )

    def _op() -> tuple[str, int]:
        now = utc_now_precise()
        with storage.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            has_jobs = _has_table(conn, "queue_jobs")
            job_row, item_row, tt, tk = _find_job_and_item_in_conn(
                conn,
                jid,
                tt_in,
                tk_in,
                preferred_statuses=("queued",),
            )
            if job_row is None and item_row is None:
                raise KeyError("Queue task not found")

            job_status = str(job_row["status"] or "") if job_row is not None else ""
            item_status = str(item_row["status"] or "") if item_row is not None else ""

            if job_status == "running" or item_status == "processing":
                raise RuntimeError("任务正在处理中，无法调整顺位")
            if job_status != "queued" and item_status not in ("queued", "pending"):
                raise RuntimeError("该任务当前不在等待队列中")

            max_job_prio = 0
            if has_jobs:
                row_j = conn.execute("SELECT COALESCE(MAX(priority), 0) FROM queue_jobs WHERE status = 'queued'").fetchone()
                max_job_prio = int(row_j[0] or 0)
            row_i = conn.execute(
                "SELECT COALESCE(MAX(queue_priority), 0) FROM items WHERE deleted_at IS NULL AND status IN ('queued', 'pending')"
            ).fetchone()
            max_item_prio = int(row_i[0] or 0)
            next_prio = max(max_job_prio, max_item_prio, 0) + 1

            resolved_id = ""
            if job_row is not None and job_status == "queued":
                conn.execute(
                    "UPDATE queue_jobs SET priority = ?, updated_at = ? WHERE id = ? AND status = 'queued'",
                    (next_prio, now, int(job_row["id"])),
                )
                resolved_id = f"job:{int(job_row['id'])}"
            if tt == "item" and item_row is not None and item_status in ("queued", "pending"):
                conn.execute(
                    "UPDATE items SET queue_priority = ?, updated_at = ? WHERE id = ? AND status IN ('queued', 'pending')",
                    (next_prio, now, int(item_row["id"])),
                )
                if not resolved_id:
                    resolved_id = f"item:{int(item_row['id'])}"
            return resolved_id, next_prio

    resolved_id, next_prio = _retry_sqlite_write(_op)
    snapshot = get_queue_snapshot(storage)
    return {
        "ok": True,
        "id": resolved_id,
        "position": 1,
        "priority": next_prio,
        "queue": snapshot,
    }


def cancel_queue_job(
    storage: Storage,
    *,
    job_ref: Any = None,
    target_type: str | None = None,
    target_key: str | None = None,
    item_id: Any = None,
) -> dict[str, Any]:
    """Remove a waiting task from the queue without ever deleting the underlying item or radar video."""
    if storage.read_only:
        raise RuntimeError("Queue mutation not allowed in read-only mode")
    jid, tt_in, tk_in = _resolve_control_ref(
        job_ref=job_ref,
        target_type=target_type,
        target_key=target_key,
        item_id=item_id,
    )

    def _op() -> str:
        now = utc_now_precise()
        with storage.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            job_row, item_row, tt, tk = _find_job_and_item_in_conn(
                conn,
                jid,
                tt_in,
                tk_in,
                preferred_statuses=("queued", "running"),
            )
            if job_row is None and item_row is None:
                raise KeyError("Queue task not found")

            job_status = str(job_row["status"] or "") if job_row is not None else ""
            item_status = str(item_row["status"] or "") if item_row is not None else ""

            if job_status == "running" or item_status == "processing":
                raise RuntimeError("任务正在处理中，无法取消排队")
            if job_status != "queued" and item_status not in ("queued", "pending"):
                raise RuntimeError("该任务当前不在等待队列中")

            resolved_id = ""
            if job_row is not None and job_status == "queued":
                conn.execute(
                    """
                    UPDATE queue_jobs
                    SET status = 'cancelled', priority = 0, finished_at = ?, updated_at = ?
                    WHERE id = ? AND status = 'queued'
                    """,
                    (now, now, int(job_row["id"])),
                )
                resolved_id = f"job:{int(job_row['id'])}"
            if tt == "item" and item_row is not None and item_status in ("queued", "pending"):
                # Safe dequeue: mark ready so the favorite stays intact and leaves the waiting list.
                conn.execute(
                    """
                    UPDATE items
                    SET status = 'ready', queue_priority = 0, updated_at = ?
                    WHERE id = ? AND status IN ('queued', 'pending') AND deleted_at IS NULL
                    """,
                    (now, int(item_row["id"])),
                )
                if not resolved_id:
                    resolved_id = f"item:{int(item_row['id'])}"
            return resolved_id

    resolved_id = _retry_sqlite_write(_op)
    snapshot = get_queue_snapshot(storage)
    return {
        "ok": True,
        "cancelled": True,
        "id": resolved_id,
        "queue": snapshot,
    }


def _reset_item_failed_to_queued(conn: sqlite3.Connection, row: sqlite3.Row, now: str) -> None:
    try:
        meta = json.loads(row["source_meta_json"] or "{}")
        if not isinstance(meta, dict):
            meta = {}
    except json.JSONDecodeError:
        meta = {}
    meta.pop("last_error", None)
    conn.execute(
        """
        UPDATE items
        SET status = 'queued', last_error = '', processing_started_at = '', claim_token = '',
            source_meta_json = ?, updated_at = ?
        WHERE id = ? AND deleted_at IS NULL
        """,
        (json.dumps(meta, ensure_ascii=False), now, int(row["id"])),
    )


def retry_queue_jobs(
    storage: Storage,
    *,
    retry_all: bool = False,
    job_ref: Any = None,
    target_type: str | None = None,
    target_key: str | None = None,
    item_id: Any = None,
) -> dict[str, Any]:
    """Re-enqueue one failed task or all failed tasks atomically."""
    if storage.read_only:
        raise RuntimeError("Queue mutation not allowed in read-only mode")

    if retry_all:
        def _op_all() -> list[str]:
            now = utc_now_precise()
            retried_ids: list[str] = []
            seen_items: set[int] = set()
            with storage.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                if _has_table(conn, "queue_jobs"):
                    f_jobs = conn.execute(
                        "SELECT * FROM queue_jobs WHERE status = 'failed' AND dismissed_at = ''"
                    ).fetchall()
                    for jr in f_jobs:
                        conn.execute(
                            """
                            UPDATE queue_jobs
                            SET status = 'queued', current_step = '', step_index = 0,
                                error_message = '', queued_at = ?, started_at = '', finished_at = '',
                                dismissed_at = '', updated_at = ?
                            WHERE id = ?
                            """,
                            (now, now, int(jr["id"])),
                        )
                        retried_ids.append(f"job:{int(jr['id'])}")
                        if str(jr["target_type"] or "") == "item":
                            iid = _parse_int_id(jr["target_key"])
                            if iid is not None:
                                irow = conn.execute(
                                    "SELECT * FROM items WHERE id = ? AND deleted_at IS NULL AND status IN ('failed', 'error', 'partial')",
                                    (iid,),
                                ).fetchone()
                                if irow is not None:
                                    _reset_item_failed_to_queued(conn, irow, now)
                                    seen_items.add(iid)
                f_items = conn.execute(
                    "SELECT * FROM items WHERE deleted_at IS NULL AND status IN ('failed', 'error', 'partial')"
                ).fetchall()
                for ir in f_items:
                    iid = int(ir["id"])
                    if iid in seen_items:
                        continue
                    _reset_item_failed_to_queued(conn, ir, now)
                    retried_ids.append(f"item:{iid}")
            return retried_ids

        retried_ids = _retry_sqlite_write(_op_all)
        snapshot = get_queue_snapshot(storage)
        return {
            "ok": True,
            "retried": len(retried_ids),
            "retried_ids": retried_ids,
            "queue": snapshot,
        }

    jid, tt_in, tk_in = _resolve_control_ref(
        job_ref=job_ref,
        target_type=target_type,
        target_key=target_key,
        item_id=item_id,
    )

    def _op_one() -> list[str]:
        now = utc_now_precise()
        with storage.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            job_row, item_row, tt, tk = _find_job_and_item_in_conn(
                conn,
                jid,
                tt_in,
                tk_in,
                preferred_statuses=("failed",),
            )
            if job_row is None and item_row is None:
                raise KeyError("Queue task not found")

            job_status = str(job_row["status"] or "") if job_row is not None else ""
            item_status = str(item_row["status"] or "") if item_row is not None else ""
            if job_status == "running" or item_status == "processing":
                raise RuntimeError("任务正在处理中，请稍候")
            if job_status != "failed" and item_status not in ("failed", "error", "partial"):
                raise RuntimeError("该任务不是失败状态，无法重试")

            retried_ids: list[str] = []
            if job_row is not None and job_status == "failed":
                conn.execute(
                    """
                    UPDATE queue_jobs
                    SET status = 'queued', current_step = '', step_index = 0,
                        error_message = '', queued_at = ?, started_at = '', finished_at = '',
                        dismissed_at = '', updated_at = ?
                    WHERE id = ?
                    """,
                    (now, now, int(job_row["id"])),
                )
                retried_ids.append(f"job:{int(job_row['id'])}")
            if tt == "item" and item_row is not None and item_status in ("failed", "error", "partial"):
                _reset_item_failed_to_queued(conn, item_row, now)
                if not retried_ids:
                    retried_ids.append(f"item:{int(item_row['id'])}")
            return retried_ids

    retried_ids = _retry_sqlite_write(_op_one)
    snapshot = get_queue_snapshot(storage)
    return {
        "ok": True,
        "retried": len(retried_ids),
        "retried_ids": retried_ids,
        "queue": snapshot,
    }


def clear_recent_queue_jobs(storage: Storage, *, include_failed: bool = False) -> dict[str, Any]:
    """Dismiss recent completed/cancelled queue records without deleting any favorites or radar videos."""
    if storage.read_only:
        raise RuntimeError("Queue mutation not allowed in read-only mode")

    def _op() -> int:
        now = utc_now_precise()
        statuses = ("done", "cancelled", "failed") if include_failed else ("done", "cancelled")
        ph = ", ".join("?" for _ in statuses)
        with storage.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not _has_table(conn, "queue_jobs"):
                return 0
            cur = conn.execute(
                f"""
                UPDATE queue_jobs
                SET dismissed_at = ?, updated_at = ?
                WHERE status IN ({ph}) AND dismissed_at = ''
                """,
                (now, now, *statuses),
            )
            return int(cur.rowcount or 0)

    cleared = _retry_sqlite_write(_op)
    snapshot = get_queue_snapshot(storage)
    return {
        "ok": True,
        "cleared": cleared,
        "queue": snapshot,
    }
