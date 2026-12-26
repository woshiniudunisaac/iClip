"""Unit and HTTP API tests for unified waiting queue snapshot, tracking, and control routes.

Domain: Queue Snapshot Single Source of Truth, Priority, Cancel, Retry, Clear Recent & Security Boundaries
IO: Isolated temporary SQLite libraries and loopback HTTP server; zero external network or user libraries.
Docs: docs/开发文档.md (D-11) and docs/产品文档.md (F-13).
"""

from __future__ import annotations

import http.client
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from favbrain.config import AppConfig
from favbrain.queue_manager import (
    enqueue_queue_job,
    get_queue_snapshot,
    humanize_queue_error,
    track_queue_job,
)
from favbrain.radar import upsert_radar_creator
from favbrain.server import create_server
from favbrain.storage import Storage


class TestQueueSnapshotAndControls(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_path = Path(self.tmp.name)
        self.config = AppConfig(data_dir=self.tmp_path / "data")
        self.storage = Storage(self.config)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _start_server(self, *, base_path: str = ""):
        server = create_server(
            self.storage,
            host="127.0.0.1",
            port=0,
            provider_name="mock",
            base_path=base_path,
            start_sync_scheduler=False,
        )
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3.0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def _http(
        self,
        port: int,
        method: str,
        path: str,
        payload: dict | None = None,
        *,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict]:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            req_headers = {"Host": f"127.0.0.1:{port}"}
            body_bytes = b""
            if method in ("POST", "PATCH", "DELETE"):
                body_bytes = json.dumps(payload if payload is not None else {}, ensure_ascii=False).encode("utf-8")
                req_headers["Content-Type"] = "application/json"
            if headers:
                req_headers.update(headers)
            conn.request(method, path, body=body_bytes, headers=req_headers)
            resp = conn.getresponse()
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                data = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                data = {"raw": raw}
            return resp.status, data
        finally:
            conn.close()

    def _seed_radar_video(self, video_key: str, title: str, platform: str = "douyin") -> None:
        upsert_radar_creator(
            self.storage,
            {
                "creator_key": f"{platform}:creator_q",
                "platform": platform,
                "nickname": "QueueRadarCreator",
                "active": 1,
            },
        )
        now = datetime.now(timezone.utc).isoformat()
        with self.storage.connect() as conn:
            conn.execute(
                """
                INSERT INTO radar_videos (
                    video_key, creator_key, platform, video_id, url, title, published_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    video_key,
                    f"{platform}:creator_q",
                    platform,
                    video_key.split(":")[-1],
                    f"https://example.org/r/{video_key.split(':')[-1]}",
                    title,
                    now,
                    now,
                ),
            )

    def test_humanize_queue_error_redacts_paths_and_tracebacks(self) -> None:
        self.assertEqual(humanize_queue_error("upstream timeout 504"), "处理超时，请稍后重试")
        self.assertEqual(humanize_queue_error("sqlite3.OperationalError: database is locked"), "本地数据库短暂忙碌，请稍后重试")
        self.assertEqual(humanize_queue_error("AUTH_EXPIRED: token invalid"), "来源登录态失效或受限，请检查连接器")
        self.assertEqual(humanize_queue_error("RATE_LIMITED 429"), "触发平台限流，请稍后再试")
        self.assertEqual(humanize_queue_error("Processing lease expired (reclaimed stale worker lock)"), "上次处理意外中断，可重新排队重试")

        fake_home_path = "/" + "home" + "/alice/secret/file.py"
        tb = (
            "Traceback (most recent call last):\n"
            f'  File "{fake_home_path}", line 42, in run\n'
            "    raise ValueError('bad boom')\n"
            "ValueError: bad boom"
        )
        cleaned = humanize_queue_error(tb)
        self.assertNotIn("Traceback", cleaned)
        self.assertNotIn(fake_home_path, cleaned)
        self.assertIn("bad boom", cleaned)

        xss = "<img src=x onerror=alert(1)> custom failure"
        cleaned_xss = humanize_queue_error(xss)
        self.assertEqual(cleaned_xss, xss)

    def test_track_queue_job_steps_nested_dedup_and_recent_done_cap(self) -> None:
        item, _ = self.storage.upsert_item(
            url="https://example.org/step-test",
            title="Nested Step Video",
            platform="bilibili",
            status="queued",
        )
        enqueue_queue_job(self.storage, "item", item["id"], title="Nested Step Video", platform="bilibili", job_type="transcribe")

        with track_queue_job(
            self.storage,
            "item",
            item["id"],
            title="Nested Step Video",
            platform="bilibili",
            job_type="transcribe",
            initial_step="下载音频",
            step_total=4,
        ) as job:
            job.step(2, "本地 Whisper 转写")
            # Nested call on same target must reuse parent row without duplicating running entries
            with track_queue_job(
                self.storage,
                "item",
                item["id"],
                title="Nested Step Video",
                platform="bilibili",
                job_type="extract_read",
                initial_step="抽取关键帧",
                step_total=3,
            ):
                snap = get_queue_snapshot(self.storage)
                self.assertEqual(snap["summary"]["running_count"], 1)
                self.assertEqual(len(snap["running"]), 1)
                self.assertEqual(snap["running"][0]["current_step"], "抽取关键帧")
                self.assertEqual(snap["running"][0]["step_total"], 4)
            job.step(4, "AI 结构化分析")

        # Seed 10 more completed jobs to verify recent_done cap = 8
        for idx in range(10):
            it, _ = self.storage.upsert_item(
                url=f"https://example.org/done-{idx}",
                title=f"Done Item {idx}",
                status="ready",
            )
            with track_queue_job(self.storage, "item", it["id"], title=f"Done Item {idx}", job_type="extract_read", step_total=2) as j:
                j.step(2, "保存处理结果")

        snap_after = get_queue_snapshot(self.storage)
        self.assertEqual(snap_after["summary"]["running_count"], 0)
        self.assertEqual(snap_after["summary"]["done_recent_count"], 8)
        self.assertEqual(len(snap_after["recent_done"]), 8)
        self.assertEqual(snap_after["recent_done"][0]["title"], "Done Item 9")

    def test_snapshot_order_controls_and_legacy_readonly_compat(self) -> None:
        base_dt = datetime.now(timezone.utc) - timedelta(minutes=10)
        i1, _ = self.storage.upsert_item(url="https://example.org/q1", title="First Queued", platform="douyin", status="queued")
        i2, _ = self.storage.upsert_item(url="https://example.org/q2", title="Second Queued", platform="xiaohongshu", status="queued")
        i3, _ = self.storage.upsert_item(url="https://example.org/q3", title="Third Queued", platform="bilibili", status="queued")
        i_run, _ = self.storage.upsert_item(url="https://example.org/run", title="Running Item", platform="youtube", status="processing")
        i_fail, _ = self.storage.upsert_item(url="https://example.org/fail", title="Failed Item", platform="web", status="failed")
        self.storage.mark_item_status(i_fail["id"], status="failed", error_message="upstream timeout 504")
        self._seed_radar_video("douyin:rv_queue_1", "Radar Teardown Job", "douyin")

        with self.storage.connect() as conn:
            conn.execute("UPDATE items SET created_at = ? WHERE id = ?", ((base_dt + timedelta(seconds=10)).isoformat(), i1["id"]))
            conn.execute("UPDATE items SET created_at = ? WHERE id = ?", ((base_dt + timedelta(seconds=20)).isoformat(), i2["id"]))
            conn.execute("UPDATE items SET created_at = ? WHERE id = ?", ((base_dt + timedelta(seconds=30)).isoformat(), i3["id"]))
            conn.execute("UPDATE items SET processing_started_at = ? WHERE id = ?", ((base_dt + timedelta(minutes=9)).isoformat(), i_run["id"]))

        r_job = enqueue_queue_job(self.storage, "radar", "douyin:rv_queue_1", title="Radar Teardown Job", platform="douyin", job_type="teardown")
        assert r_job is not None
        with self.storage.connect() as conn:
            conn.execute("UPDATE queue_jobs SET queued_at = ? WHERE id = ?", ((base_dt + timedelta(seconds=40)).isoformat(), r_job["id"]))

        done_it, _ = self.storage.upsert_item(url="https://example.org/d1", title="Recently Finished", status="ready")
        with track_queue_job(self.storage, "item", done_it["id"], title="Recently Finished", job_type="extract_read", step_total=2):
            pass

        server = self._start_server(base_path="/iclip")
        port = server.server_port

        # Measure GET /api/queue speed & verify full contract (including /iclip prefix)
        t0 = time.perf_counter()
        st, snap = self._http(port, "GET", "/iclip/api/queue")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(st, 200)
        self.assertLess(elapsed_ms, 200.0)
        # Verify internal snapshot call itself is well under 20ms
        t_snap = time.perf_counter()
        _ = get_queue_snapshot(self.storage)
        self.assertLess((time.perf_counter() - t_snap) * 1000.0, 20.0)

        self.assertEqual(snap["summary"], {"running_count": 1, "queued_count": 4, "failed_count": 1, "done_recent_count": 1})
        self.assertEqual([q["position"] for q in snap["queued"]], [1, 2, 3, 4])
        self.assertEqual([q["title"] for q in snap["queued"]], ["First Queued", "Second Queued", "Third Queued", "Radar Teardown Job"])
        self.assertEqual(snap["running"][0]["title"], "Running Item")
        self.assertGreaterEqual(snap["running"][0]["elapsed_sec"], 50)
        self.assertEqual(snap["recent_failed"][0]["error_message"], "处理超时，请稍后重试")
        # Legacy fields preserved
        self.assertEqual(snap["counts"]["queued"], 3)
        self.assertEqual(snap["counts"]["processing"], 1)
        self.assertEqual(snap["counts"]["failed"], 1)

        # Cross-site CSRF must be blocked on control POSTs
        st_csrf, _ = self._http(port, "POST", "/iclip/api/queue/prioritize", {"id": f"item:{i3['id']}"}, headers={"Origin": "https://evil.example"})
        self.assertEqual(st_csrf, 403)

        # Prioritize #3 -> becomes #1 in BOTH snapshot and execution list_queue_items()
        st_p, p_data = self._http(port, "POST", "/iclip/api/queue/prioritize", {"id": f"item:{i3['id']}"})
        self.assertEqual(st_p, 200)
        self.assertEqual(p_data["queue"]["queued"][0]["title"], "Third Queued")
        self.assertEqual(p_data["queue"]["queued"][0]["position"], 1)
        exec_order = self.storage.list_queue_items()
        self.assertEqual(exec_order[0]["id"], i3["id"])

        # Cancel running task must return 409 Conflict
        st_cr, _ = self._http(port, "POST", "/iclip/api/queue/cancel", {"id": f"item:{i_run['id']}"})
        self.assertEqual(st_cr, 409)

        # Invalid/missing refs return 400 / 404
        st_400, _ = self._http(port, "POST", "/iclip/api/queue/cancel", {})
        self.assertEqual(st_400, 400)
        st_404, _ = self._http(port, "POST", "/iclip/api/queue/cancel", {"id": "job:999999"})
        self.assertEqual(st_404, 404)

        # Cancel waiting item removes from queue without deleting item itself
        st_c1, c1_data = self._http(port, "POST", "/iclip/api/queue/cancel", {"id": f"item:{i2['id']}"})
        self.assertEqual(st_c1, 200)
        self.assertNotIn("Second Queued", [q["title"] for q in c1_data["queue"]["queued"]])
        still_item = self.storage.get_item(i2["id"])
        assert still_item is not None
        self.assertIsNone(still_item["deleted_at"])
        self.assertEqual(still_item["status"], "ready")

        # Cancel waiting radar job removes from queue without deleting radar video
        st_c2, c2_data = self._http(port, "POST", "/iclip/api/queue/cancel", {"id": f"job:{r_job['id']}"})
        self.assertEqual(st_c2, 200)
        self.assertNotIn("Radar Teardown Job", [q["title"] for q in c2_data["queue"]["queued"]])
        with self.storage.connect() as conn:
            rv_exists = conn.execute("SELECT 1 FROM radar_videos WHERE video_key = 'douyin:rv_queue_1'").fetchone()
            self.assertIsNotNone(rv_exists)

        # Retry single failed item re-enqueues it and clears error
        st_ret1, ret1_data = self._http(port, "POST", "/iclip/api/queue/retry", {"id": f"item:{i_fail['id']}"})
        self.assertEqual(st_ret1, 200)
        self.assertEqual(ret1_data["retried"], 1)
        self.assertEqual(ret1_data["queue"]["summary"]["failed_count"], 0)
        self.assertIn("Failed Item", [q["title"] for q in ret1_data["queue"]["queued"]])

        # Bulk retry all failed jobs (item + radar)
        self.storage.mark_item_status(i_fail["id"], status="failed", error_message="RATE_LIMITED")
        with track_queue_job(self.storage, "radar", "douyin:rv_queue_1", title="Radar Teardown Job", job_type="teardown") as rf:
            rf.mark_failed("boom")
        st_reta, reta_data = self._http(port, "POST", "/iclip/api/queue/retry", {"all": True})
        self.assertEqual(st_reta, 200)
        self.assertEqual(reta_data["retried"], 2)
        self.assertEqual(reta_data["queue"]["summary"]["failed_count"], 0)

        # Clear recent done does not delete items
        st_clr, clr_data = self._http(port, "POST", "/iclip/api/queue/clear-recent", {})
        self.assertEqual(st_clr, 200)
        self.assertGreaterEqual(clr_data["cleared"], 1)
        self.assertEqual(clr_data["queue"]["summary"]["done_recent_count"], 0)
        self.assertIsNotNone(self.storage.get_item(done_it["id"]))

    def test_legacy_readonly_db_without_queue_jobs_table(self) -> None:
        legacy_cfg = AppConfig(data_dir=self.tmp_path / "legacy_ro")
        legacy_cfg.ensure_dirs()
        conn = sqlite3.connect(str(legacy_cfg.db_path))
        conn.executescript(
            """
            CREATE TABLE folders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                icon TEXT NOT NULL DEFAULT '📁',
                is_default INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE items (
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
                folder_id INTEGER,
                folder_locked INTEGER NOT NULL DEFAULT 0,
                is_read INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'queued',
                content_route TEXT NOT NULL DEFAULT 'standard',
                structured_md TEXT NOT NULL DEFAULT '',
                fact_check_md TEXT NOT NULL DEFAULT '',
                deconstruct_md TEXT NOT NULL DEFAULT '',
                deconstruct_status TEXT NOT NULL DEFAULT 'pending',
                source_meta_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                deleted_at TEXT
            );
            INSERT INTO items (url, canonical_url, title, status, created_at, updated_at)
            VALUES ('https://example.org/old-q', 'https://example.org/old-q', 'Legacy Queued Item', 'queued', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00');
            """
        )
        conn.commit()
        conn.close()

        ro = Storage(legacy_cfg, read_only=True)
        ro_list = ro.list_queue_items()
        self.assertEqual(len(ro_list), 1)
        self.assertEqual(ro_list[0]["title"], "Legacy Queued Item")
        snap = get_queue_snapshot(ro)
        self.assertEqual(snap["summary"]["queued_count"], 1)
        self.assertEqual(snap["queued"][0]["position"], 1)
        self.assertEqual(snap["queued"][0]["title"], "Legacy Queued Item")
        self.assertEqual(snap["recent_done"], [])


if __name__ == "__main__":
    unittest.main()
