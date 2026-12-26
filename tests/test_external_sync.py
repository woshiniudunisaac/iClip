"""End-to-end isolated regression tests for External Connector Protocol v1 and SyncEngine.

Domain: External read-only sync state machine, guardrails, HTTP API, Chinese quote search, and iClip MCP.
IO: Local temporary dirs, mock Python connector subprocesses, loopback HTTP only. Zero network, zero real accounts.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import base64
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from favbrain import mac_window
from favbrain.config import AppConfig
from favbrain.connectors import (
    ConnectorExecutionError,
    ConnectorSecurityError,
    discover_connectors,
    run_connector_action,
    validate_connectors_dir,
)
from favbrain.server import create_server
from favbrain.storage import Storage
from favbrain.sync_engine import (
    INITIAL_TOTAL_CAP,
    SyncEngine,
    SyncGuardError,
    in_sync_window,
    parse_collected_us,
)

# Minimal valid 1x1 PNG bytes for QR validation tests.
VALID_PNG_DATA_URL = "data:image/png;base64," + base64.b64encode(
    bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
    )
).decode("ascii")

MOCK_CONNECTOR_SCRIPT = textwrap.dedent(
    """\
    import json
    import sys
    from pathlib import Path

    def main() -> None:
        req = json.loads(sys.stdin.readline())
        action = req.get("action")
        params = req.get("params") or {}
        state_file = Path("mock_state.json")
        state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}

        calls = state.setdefault("calls", [])
        calls.append({"action": action, "params": params})
        state_file.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

        if state.get("fail_with"):
            err = state["fail_with"]
            print(json.dumps({"ok": False, "error": err}, ensure_ascii=False))
            return

        if action == "health":
            print(json.dumps({"ok": True, "data": {"available": True, "logged_in": state.get("logged_in", True), "message": "mock ready"}}))
            return

        if action == "auth_start":
            if state.get("bad_qr"):
                print(json.dumps({"ok": True, "data": {"pending": True, "qr_data_url": state["bad_qr"]}}))
            else:
                print(json.dumps({"ok": True, "data": {"pending": True, "qr_data_url": state["qr_data_url"], "message": "scan qr"}}))
            return

        if action == "auth_poll":
            print(json.dumps({"ok": True, "data": {"ready": bool(state.get("logged_in", True)), "account_id": state.get("account_id", ""), "message": "authorized"}}))
            return

        if action == "list_favorites":
            mode = params.get("mode", "recent")
            cursor = params.get("cursor") or ""
            pages = state.get(f"pages_{mode}") or state.get("pages") or {}
            if cursor:
                page = pages.get(str(cursor), {"items": [], "has_more": False, "next_cursor": None})
            else:
                page = pages.get("first", {"items": [], "has_more": False, "next_cursor": None})
            out = dict(page)
            if state.get("account_id") is not None:
                out["account_id"] = state["account_id"]
            print(json.dumps({"ok": True, "data": out}, ensure_ascii=False))
            return

        if action == "fetch_detail":
            key = params.get("work_key", "")
            token = params.get("detail_token", "")
            details = state.get("details") or {}
            if state.get("require_detail_token") and not token:
                print(json.dumps({"ok": False, "error": {"code": "MISSING_TOKEN", "message": "missing detail token"}}))
                return
            detail = dict(details.get(key) or {})
            if state.get("account_id") is not None and "account_id" not in detail and not state.get("omit_detail_account_id"):
                detail["account_id"] = state["account_id"]
            print(json.dumps({"ok": True, "data": detail}, ensure_ascii=False))
            return

        print(json.dumps({"ok": False, "error": {"code": "UNKNOWN", "message": f"unknown action {action}"}}))

    if __name__ == "__main__":
        main()
    """
)


def _install_mock_connector(
    connectors_dir: Path,
    cid: str,
    *,
    platform: str = "douyin",
    rate_limit: dict[str, object] | None = None,
    capabilities: list[str] | None = None,
    auth_mode: str = "qr",
    requires_consent_ack: bool = False,
    consent_label: str = "",
    state: dict[str, object] | None = None,
) -> Path:
    cdir = connectors_dir / cid
    cdir.mkdir(parents=True, exist_ok=True)
    script = cdir / "connector.py"
    script.write_text(MOCK_CONNECTOR_SCRIPT, encoding="utf-8")
    manifest = {
        "protocol_version": 1,
        "id": cid,
        "name": f"Mock {cid}",
        "platform": platform,
        "version": "1.0.0",
        "description": "Isolated test mock connector",
        "read_only": True,
        "entrypoint": "connector.py",
        "interpreter": "python3",
        "args": [],
        "capabilities": capabilities or ["health", "auth", "list_favorites", "fetch_detail"],
        "auth_mode": auth_mode,
        "requires_consent_ack": requires_consent_ack,
        "consent_label": consent_label,
        "rate_limit": rate_limit
        or {
            "min_interval_sec": 0.0,
            "max_interval_sec": 0.0,
            "action_cooldown_sec": 0.0,
            "daily_quota": 200,
            "max_consecutive_errors": 3,
            "pause_minutes": 30,
            "default_poll_interval_sec": 300,
        },
        "settings_schema": [
            {"key": "endpoint_port", "label": "Port", "type": "integer", "default": 18060, "min": 1024, "max": 65535}
        ],
    }
    (cdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if state is not None:
        (cdir / "mock_state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return cdir


def _write_state(cdir: Path, state: dict[str, object]) -> None:
    (cdir / "mock_state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


def _snapshot_tree(root: Path) -> dict[str, tuple[str, int]]:
    snap: dict[str, tuple[str, int]] = {}
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root))
        st = os.lstat(p)
        if stat.S_ISLNK(st.st_mode):
            snap[rel] = (f"symlink:{os.readlink(p)}", 0)
        elif stat.S_ISREG(st.st_mode):
            snap[rel] = (hashlib.sha256(p.read_bytes()).hexdigest(), st.st_mtime_ns)
        elif stat.S_ISDIR(st.st_mode):
            snap[rel] = ("dir", 0)
    return snap


def _http_json(url: str, *, method: str = "GET", body: dict[str, object] | None = None) -> tuple[int, dict[str, object]]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if method in ("POST", "PATCH") else {}
    req = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


class ExternalSyncEndToEndTests(unittest.TestCase):
    @contextmanager
    def _managed_engines(self):
        """Join background SQLite work before the enclosing temporary library disappears."""
        with ExitStack() as stack:
            def new_engine(*args, **kwargs) -> SyncEngine:
                engine = SyncEngine(*args, **kwargs)
                stack.callback(lambda: self.assertTrue(engine.stop()))
                return engine

            yield new_engine

    def test_timestamp_parser_accepts_only_explicit_favorite_times(self) -> None:
        now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
        now_us = int(now.timestamp() * 1_000_000)
        sec = int((now - timedelta(days=5)).timestamp())
        self.assertEqual(parse_collected_us(sec, now_us=now_us), sec * 1_000_000)
        self.assertEqual(parse_collected_us(str(sec), now_us=now_us), sec * 1_000_000)
        self.assertEqual(parse_collected_us(sec * 1000, now_us=now_us), sec * 1_000_000)
        self.assertEqual(parse_collected_us(sec * 1_000_000, now_us=now_us), sec * 1_000_000)
        self.assertIsNotNone(parse_collected_us("2026-12-10T08:00:00Z", now_us=now_us))
        self.assertIsNotNone(parse_collected_us("2026-12-10T16:00:00+08:00", now_us=now_us))
        # Reject naive ISO, bool, zero, negative, and future timestamps
        self.assertIsNone(parse_collected_us("2026-12-10T08:00:00", now_us=now_us))
        self.assertIsNone(parse_collected_us(True, now_us=now_us))
        self.assertIsNone(parse_collected_us(0, now_us=now_us))
        self.assertIsNone(parse_collected_us(sec + 30 * 86400, now_us=now_us))

    def test_initial_30d_and_100_cross_source_cap_plus_manual_history_preview(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self._managed_engines() as new_engine:
            root = Path(tmp).resolve()
            lib_dir = root / "iclip-lib"
            conn_dir = root / "connectors"
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            now_sec = int(now.timestamp())

            # Alpha: 65 valid recent items (mixed s / ms / us / ISO-Z / ISO+08:00), 1 older (>30d),
            # 1 future timestamp, and 1 missing collect time (with published_at that MUST NOT be borrowed).
            alpha_items = []
            for i in range(65):
                ts_sec = now_sec - (i + 1) * 3600
                if i % 4 == 0:
                    ts_val: object = ts_sec
                elif i % 4 == 1:
                    ts_val = ts_sec * 1000
                elif i % 4 == 2:
                    ts_val = ts_sec * 1_000_000
                else:
                    ts_val = datetime.fromtimestamp(ts_sec, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                alpha_items.append(
                    {
                        "work_key": f"alpha:{i}",
                        "url": f"https://example.org/video/alpha-{i}",
                        "platform": "douyin",
                        "title": f"Alpha Video {i}",
                        "author": "Creator A",
                        "collected_at": ts_val,
                    }
                )
            alpha_items.append(
                {
                    "work_key": "alpha:old",
                    "url": "https://example.org/video/alpha-old",
                    "title": "Alpha Older Than 30 Days",
                    "collected_at": datetime.fromtimestamp(now_sec - 40 * 86400, tz=timezone(timedelta(hours=8))).isoformat(),
                }
            )
            alpha_items.append(
                {
                    "work_key": "alpha:future",
                    "url": "https://example.org/video/alpha-future",
                    "title": "Alpha Future Invalid",
                    "collected_at": now_sec + 3600,
                }
            )
            alpha_items.append(
                {
                    "work_key": "alpha:nodate",
                    "url": "https://example.org/video/alpha-nodate",
                    "title": "Alpha Missing Collect Time",
                    "published_at": now_sec - 60,  # Must NEVER be borrowed!
                }
            )

            # Beta: 60 recent items + 1 duplicate URL matching alpha:0 (duplicate must NOT consume cap!)
            beta_items = [
                {
                    "work_key": "beta:dup",
                    "url": "https://example.org/video/alpha-0?utm_source=share",
                    "platform": "xiaohongshu",
                    "title": "Duplicate Alpha 0",
                    "collected_at": now_sec - 120,
                }
            ]
            for i in range(115):
                beta_items.append(
                    {
                        "work_key": f"beta:{i}",
                        "url": f"https://example.org/note/beta-{i}",
                        "platform": "xiaohongshu",
                        "title": f"Beta Note {i}",
                        "collected_at": now_sec - (i + 1) * 1800,
                    }
                )

            c_alpha = _install_mock_connector(
                conn_dir,
                "mock-alpha",
                platform="douyin",
                state={
                    "account_id": "secret-alpha-acct-001",
                    "pages_recent": {
                        "first": {"items": alpha_items[:40], "has_more": True, "next_cursor": "p2"},
                        "p2": {"items": alpha_items[40:], "has_more": False, "next_cursor": None},
                    },
                    "pages_history": {
                        "first": {
                            "items": [
                                {
                                    "work_key": "alpha:old",
                                    "url": "https://example.org/video/alpha-old",
                                    "title": "Alpha Older Than 30 Days",
                                    "collected_at": now_sec - 40 * 86400,
                                },
                                {
                                    "work_key": "alpha:0",
                                    "url": "https://example.org/video/alpha-0",
                                    "title": "Alpha Video 0",
                                    "collected_at": now_sec - 3600,
                                },
                            ],
                            "has_more": False,
                            "next_cursor": None,
                        }
                    },
                },
            )
            _install_mock_connector(
                conn_dir,
                "mock-beta",
                platform="xiaohongshu",
                state={
                    "account_id": "secret-beta-acct-002",
                    "pages_recent": {
                        "first": {"items": beta_items, "has_more": False, "next_cursor": None},
                    },
                },
            )

            storage = Storage(AppConfig(lib_dir))
            engine = new_engine(
                storage,
                connectors_dir=conn_dir,
                home=root,
                now_fn=lambda: now,
                local_now_fn=lambda: local_now,
                sleep_fn=lambda _s: None,
            )

            res_alpha = engine.sync_connector("mock-alpha")
            self.assertEqual(res_alpha["mode"], "initial")
            self.assertEqual(res_alpha["added"], 65)
            self.assertEqual(res_alpha["older_skipped"], 1)
            self.assertEqual(res_alpha["missing_time"], 2)
            self.assertEqual(res_alpha["initial_used"], 65)

            res_beta = engine.sync_connector("mock-beta")
            self.assertEqual(res_beta["mode"], "initial")
            self.assertEqual(res_beta["added"], INITIAL_TOTAL_CAP)
            self.assertTrue(res_beta["capped"])
            self.assertEqual(res_beta["initial_used"], INITIAL_TOTAL_CAP)
            self.assertEqual(storage.count_items(), 65 + INITIAL_TOTAL_CAP)
            self.assertFalse(storage.item_exists_by_canonical_url("https://example.org/video/alpha-old"))
            self.assertFalse(storage.item_exists_by_canonical_url("https://example.org/video/alpha-future"))
            self.assertFalse(storage.item_exists_by_canonical_url("https://example.org/video/alpha-nodate"))

            # Stop post-processing before restarting or removing the temporary library.
            self.assertTrue(engine.stop())
            # Re-open storage to simulate app restart: all 165 items and per-source sync_heads must persist.
            reopened = Storage(AppConfig(lib_dir))
            self.assertEqual(reopened.count_items(), 165)
            self.assertEqual(reopened.get_connector_initial_added("mock-alpha"), 65)
            self.assertEqual(reopened.get_connector_initial_added("mock-beta"), 100)
            self.assertEqual(reopened.get_total_initial_added(), 165)
            self.assertTrue(reopened.get_sync_head("mock-alpha")["initialized"])
            self.assertTrue(reopened.get_sync_head("mock-beta")["initialized"])

            # Manual history preview is strictly read-only; confirm adds ONLY selected new older item
            # and does NOT inflate initial_added.
            engine2 = new_engine(
                reopened,
                connectors_dir=conn_dir,
                home=root,
                now_fn=lambda: now,
                local_now_fn=lambda: local_now,
                sleep_fn=lambda _s: None,
            )
            preview = engine2.preview_history("mock-alpha")
            self.assertEqual(preview["total"], 2)
            self.assertEqual(preview["new_count"], 1)
            self.assertEqual(preview["duplicate_count"], 1)
            self.assertEqual(reopened.count_items(), 165)
            confirm = engine2.confirm_history("mock-alpha", preview["preview_token"], selected_keys=["alpha:old"])
            self.assertEqual(confirm["added"], 1)
            self.assertEqual(reopened.count_items(), 166)
            self.assertEqual(reopened.get_total_initial_added(), 165)
            self.assertTrue(reopened.item_exists_by_canonical_url("https://example.org/video/alpha-old"))

            # Verify raw account IDs never leaked into SQLite bytes.
            db_bytes = reopened.config.db_path.read_bytes()
            self.assertNotIn(b"secret-alpha-acct-001", db_bytes)
            self.assertNotIn(b"secret-beta-acct-002", db_bytes)
            _ = c_alpha

    def test_incremental_new_video_preserves_notes_searches_chinese_quote_and_mcp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            lib_dir = root / "iclip-mcp-lib"
            conn_dir = root / "connectors"
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            t1 = int((now - timedelta(hours=2)).timestamp())
            t2 = int((now - timedelta(hours=3)).timestamp())
            t_new = int((now - timedelta(minutes=10)).timestamp())

            cdir = _install_mock_connector(
                conn_dir,
                "mock-video",
                platform="douyin",
                state={
                    "account_id": "owner-raw-9988",
                    "require_detail_token": True,
                    "pages_recent": {
                        "first": {
                            "items": [
                                {"work_key": "v:1", "url": "https://example.org/v/1", "title": "旧视频一", "author": "作者甲", "collected_at": t1, "raw_text": "原始正文一"},
                                {"work_key": "v:2", "url": "https://example.org/v/2", "title": "旧视频二", "author": "作者乙", "collected_at": t2, "raw_text": "原始正文二"},
                            ],
                            "has_more": False,
                        }
                    },
                },
            )

            mac_window.ensure_iclip_data_dir(lib_dir, home=root)
            storage = Storage(AppConfig(lib_dir))
            engine = SyncEngine(
                storage,
                connectors_dir=conn_dir,
                home=root,
                now_fn=lambda: now,
                local_now_fn=lambda: local_now,
                sleep_fn=lambda _s: None,
            )
            init_res = engine.sync_connector("mock-video")
            self.assertEqual(init_res["added"], 2)

            # User edits v:1 (note, tags, folder, read status) — incremental sync MUST NOT overwrite any of them!
            folder = storage.create_folder("深度收藏")
            v1 = storage.list_items(query="旧视频一")[0]
            storage.update_item_user_fields(
                v1["id"],
                is_read=True,
                folder_id=folder["id"],
                personal_note="这是我的独家笔记，不能被同步覆盖。",
                tags=["重点", "复盘"],
            )

            # Now user favorites 1 brand-new video (with Chinese subtitle/transcript) while v:2 is reordered to top.
            _write_state(
                cdir,
                {
                    "account_id": "owner-raw-9988",
                    "require_detail_token": True,
                    "pages_incremental": {
                        "first": {
                            "items": [
                                {"work_key": "v:2", "url": "https://example.org/v/2", "title": "被篡改标题", "collected_at": t2, "raw_text": "被覆盖正文"},
                                {
                                    "work_key": "v:new",
                                    "url": "https://example.org/v/new",
                                    "title": "极简剪辑复盘方法",
                                    "author": "林间记录者",
                                    "collected_at": t_new,
                                    "needs_detail": True,
                                    "detail_token": "EPHEMERAL_TOKEN_SHOULD_NOT_PERSIST",
                                },
                                {"work_key": "v:1", "url": "https://example.org/v/1", "title": "篡改后旧视频一", "collected_at": t1, "raw_text": "篡改后正文"},
                            ],
                            "has_more": False,
                        }
                    },
                    "details": {
                        "v:new": {
                            "summary": "关于前三秒留存的实战复盘",
                            "raw_text": "发布文案简介",
                            "transcript_md": "# 逐字稿：极简剪辑复盘方法\n\n- `[01:12]` 真正决定完播率的是第一句直击痛点的反常识结论。\n",
                            "duration_sec": 185,
                        }
                    },
                },
            )

            inc_res = engine.sync_connector("mock-video")
            self.assertEqual(inc_res["mode"], "incremental")
            self.assertEqual(inc_res["added"], 1)
            self.assertEqual(storage.count_items(), 3)

            # Verify v:1 user fields were NOT overwritten.
            v1_after = storage.get_item(v1["id"])
            assert v1_after is not None
            self.assertEqual(v1_after["title"], "旧视频一")
            self.assertEqual(v1_after["raw_text"], "原始正文一")
            self.assertEqual(v1_after["personal_note"], "这是我的独家笔记，不能被同步覆盖。")
            self.assertEqual(v1_after["tags"], ["重点", "复盘"])
            self.assertEqual(v1_after["folder_id"], folder["id"])
            self.assertEqual(v1_after["is_read"], 1)

            # Verify Chinese quote search hits the new video's compressed transcript & extracts quote.
            hits = storage.list_items(query="第一句直击痛点")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["title"], "极简剪辑复盘方法")
            self.assertEqual(hits[0]["match_field"], "transcript")
            self.assertIn("第一句直击痛点的反常识结论", hits[0]["match_quote"])

            # Verify ephemeral detail_token and raw account_id NEVER persisted in SQLite bytes.
            db_bytes = storage.config.db_path.read_bytes()
            self.assertNotIn(b"EPHEMERAL_TOKEN_SHOULD_NOT_PERSIST", db_bytes)
            self.assertNotIn(b"owner-raw-9988", db_bytes)

            # Verify `iClip mcp` immediately sees the newly synced video & transcript via JSON-RPC!
            mcp_reqs = (
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "search_stashes", "arguments": {"query": "反常识结论"}}})
                + "\n"
                + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_stash_detail", "arguments": {"item_id": hits[0]["id"]}}})
                + "\n"
            ).encode("utf-8")
            in_stream = io.TextIOWrapper(io.BytesIO(mcp_reqs), encoding="utf-8")
            out_buf = io.BytesIO()
            out_stream = io.TextIOWrapper(out_buf, encoding="utf-8")
            with patch.object(Path, "home", return_value=root), patch.dict(os.environ, {}, clear=True), patch.object(sys, "stdin", in_stream), patch.object(sys, "stdout", out_stream):
                rc = mac_window.run_bundle_cli(["--home", str(lib_dir), "mcp"], silent=True)
            out_stream.flush()
            self.assertEqual(rc, 0)
            lines = [json.loads(ln) for ln in out_buf.getvalue().decode("utf-8").splitlines() if ln.strip()]
            search_payload = json.loads(lines[0]["result"]["content"][0]["text"])
            self.assertEqual(search_payload["count"], 1)
            self.assertEqual(search_payload["items"][0]["title"], "极简剪辑复盘方法")
            detail_payload = json.loads(lines[1]["result"]["content"][0]["text"])
            self.assertIn("第一句直击痛点的反常识结论", detail_payload["transcript_md"])

    def test_onboarding_schedule_preserves_manual_imports_and_saved_windows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            engine = SyncEngine(Storage(AppConfig(root / "library")), home=root,
                                local_now_fn=lambda: datetime(2026, 12, 20, 23, 30))
            initial = engine.get_status()
            self.assertFalse(initial["window_configured"])
            schedule = {**initial["window"], "enabled": True}
            engine.set_sync_window({**schedule, "automatic_only": True})
            self.assertTrue(engine.get_status()["window_configured"])
            engine._require_window(automatic=False)
            with self.assertRaises(SyncGuardError) as blocked:
                engine._require_window(automatic=True)
            self.assertEqual(blocked.exception.code, "outside_sync_window")
            engine.set_sync_window(schedule)
            with self.assertRaises(SyncGuardError):
                engine._require_window(automatic=False)
            engine.set_sync_window({**schedule, "enabled": False})
            self.assertTrue(engine.get_status()["window_configured"])
            self.assertFalse(engine.get_sync_window()["enabled"])
            with self.assertRaises(ValueError):
                engine.set_sync_window({**schedule, "automatic_only": "true"})

    def test_http_api_qr_validation_and_scheduler_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            lib_dir = root / "http-lib"
            conn_dir = root / "connectors"
            cdir = _install_mock_connector(
                conn_dir,
                "mock-http",
                platform="xiaohongshu",
                requires_consent_ack=True,
                consent_label="Dedicated non-publishing research account",
                state={
                    "logged_in": False,
                    "qr_data_url": VALID_PNG_DATA_URL,
                    "account_id": "acct-http-1",
                    "pages_recent": {"first": {"items": [], "has_more": False}},
                },
            )
            storage = Storage(AppConfig(lib_dir))
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 23, 30, 0, tzinfo=timezone(timedelta(hours=8)))
            engine = SyncEngine(
                storage,
                connectors_dir=conn_dir,
                home=root,
                now_fn=lambda: now,
                local_now_fn=lambda: local_now,
                sleep_fn=lambda _s: None,
                poll_tick_sec=60.0,
            )
            server = create_server(storage, host="127.0.0.1", port=0, sync_engine=engine, start_sync_scheduler=True)
            import threading

            t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                code, status = _http_json(f"{base}/api/sync/status")
                self.assertEqual(code, 200)
                self.assertEqual(len(status["connectors"]), 1)

                # Consent gate blocks enabling before ack
                code, err = _http_json(f"{base}/api/sync/connectors/mock-http/config", method="PATCH", body={"enabled": True})
                self.assertEqual(code, 400)
                self.assertEqual(err["code"], "consent_required")

                code, _ = _http_json(
                    f"{base}/api/sync/connectors/mock-http/config",
                    method="PATCH",
                    body={"consent_acked": True, "enabled": True, "automatic": True},
                )
                self.assertEqual(code, 200)

                # Cross-midnight window 22:00 - 07:00 includes 23:30
                code, win_res = _http_json(
                    f"{base}/api/sync/window",
                    method="PATCH",
                    body={"enabled": True, "start_minute": 22 * 60, "end_minute": 7 * 60},
                )
                self.assertEqual(code, 200)
                self.assertTrue(win_res["in_window"])

                # Valid PNG QR succeeds
                code, qr_res = _http_json(f"{base}/api/sync/connectors/mock-http/auth/start", method="POST", body={})
                self.assertEqual(code, 200)
                self.assertTrue(qr_res["qr_data_url"].startswith("data:image/png;base64,"))

                # Invalid SVG QR is rejected fail-closed
                _write_state(cdir, {"bad_qr": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=", "account_id": "acct-http-1"})
                code, svg_err = _http_json(f"{base}/api/sync/connectors/mock-http/auth/start", method="POST", body={})
                self.assertEqual(code, 502)
                self.assertEqual(svg_err["code"], "invalid_qr")

                # Auth poll binds owner digest without leaking raw account_id
                _write_state(cdir, {"logged_in": True, "account_id": "acct-http-1", "pages_recent": {"first": {"items": [], "has_more": False}}})
                code, poll_res = _http_json(f"{base}/api/sync/connectors/mock-http/auth/poll", method="POST", body={})
                self.assertEqual(code, 200)
                self.assertTrue(poll_res["ready"])
                self.assertTrue(poll_res["owner_bound"])
                self.assertNotIn("acct-http-1", json.dumps(poll_res))

                # Unbind clears owner digest cleanly
                code, unbind_res = _http_json(f"{base}/api/sync/connectors/mock-http/unbind", method="POST", body={})
                self.assertEqual(code, 200)
                self.assertFalse(unbind_res["connectors"][0]["state"]["owner_bound"])
            finally:
                server.shutdown()
                server.server_close()
                t.join(timeout=5.0)
            self.assertIsNone(engine._scheduler_thread)

    def test_risk_guardrails_window_quota_circuit_account_switch_and_security(self) -> None:
        # 1. Sync window checks (daytime and cross-midnight)
        day_win = {"enabled": True, "start_minute": 9 * 60, "end_minute": 22 * 60}
        self.assertTrue(in_sync_window(day_win, datetime(2026, 12, 20, 12, 0)))
        self.assertFalse(in_sync_window(day_win, datetime(2026, 12, 20, 2, 30)))
        night_win = {"enabled": True, "start_minute": 22 * 60, "end_minute": 7 * 60}
        self.assertTrue(in_sync_window(night_win, datetime(2026, 12, 20, 23, 0)))
        self.assertTrue(in_sync_window(night_win, datetime(2026, 12, 20, 1, 0)))
        self.assertFalse(in_sync_window(night_win, datetime(2026, 12, 20, 12, 0)))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            lib_dir = root / "guard-lib"
            conn_dir = root / "connectors"
            cdir = _install_mock_connector(
                conn_dir,
                "mock-guard",
                platform="xiaohongshu",
                rate_limit={
                    "min_interval_sec": 0.0,
                    "max_interval_sec": 0.0,
                    "action_cooldown_sec": 0.0,
                    "daily_quota": 2,
                    "max_consecutive_errors": 3,
                    "pause_minutes": 30,
                    "default_poll_interval_sec": 300,
                },
                state={"account_id": "orig-acct", "pages_recent": {"first": {"items": [], "has_more": False}}},
            )
            clock = {"utc": datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)}
            local_clock = {"dt": datetime(2026, 12, 20, 2, 30, 0, tzinfo=timezone(timedelta(hours=8)))}
            storage = Storage(AppConfig(lib_dir))
            engine = SyncEngine(
                storage,
                connectors_dir=conn_dir,
                home=root,
                now_fn=lambda: clock["utc"],
                local_now_fn=lambda: local_clock["dt"],
                sleep_fn=lambda _s: None,
            )

            # 2. Outside sync window blocks sync
            engine.set_sync_window(day_win)
            with self.assertRaises(SyncGuardError) as ctx:
                engine.sync_connector("mock-guard")
            self.assertEqual(ctx.exception.code, "outside_sync_window")

            # Move inside window; run 2 calls (daily_quota=2) -> 3rd call blocked, next day resets!
            local_clock["dt"] = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            engine.sync_connector("mock-guard")
            engine.sync_connector("mock-guard")
            with self.assertRaises(SyncGuardError) as qctx:
                engine.sync_connector("mock-guard")
            self.assertEqual(qctx.exception.code, "daily_quota_exceeded")

            # Advance to next day: quota resets, now test account switch rejection
            clock["utc"] = clock["utc"] + timedelta(days=1)
            local_clock["dt"] = local_clock["dt"] + timedelta(days=1)
            _write_state(
                cdir,
                {
                    "account_id": "DIFFERENT-ACCT-999",
                    "pages_incremental": {
                        "first": {
                            "items": [{"work_key": "bad:1", "url": "https://example.org/bad/1", "title": "Should Not Write", "collected_at": int(clock["utc"].timestamp()) - 60}],
                            "has_more": False,
                        }
                    },
                },
            )
            with self.assertRaises(SyncGuardError) as actx:
                engine.sync_connector("mock-guard")
            self.assertEqual(actx.exception.code, "account_changed")
            self.assertEqual(storage.count_items(), 0)
            self.assertNotIn(b"DIFFERENT-ACCT-999", storage.config.db_path.read_bytes())

            # 3. Circuit breaker: 3 consecutive failures pause 30m; 4th skips subprocess; +31m recovers!
            engine.unbind_owner("mock-guard")
            clock["utc"] = clock["utc"] + timedelta(days=1)
            local_clock["dt"] = local_clock["dt"] + timedelta(days=1)
            # Increase quota via a separate connector for clean 4-call circuit test
            c_cb = _install_mock_connector(
                conn_dir,
                "mock-cb",
                platform="douyin",
                rate_limit={
                    "min_interval_sec": 0.0,
                    "max_interval_sec": 0.0,
                    "action_cooldown_sec": 0.0,
                    "daily_quota": 10,
                    "max_consecutive_errors": 3,
                    "pause_minutes": 30,
                    "default_poll_interval_sec": 300,
                },
                state={"fail_with": {"code": "TEMP_FAIL", "message": "boom"}},
            )
            for _ in range(3):
                with self.assertRaises(ConnectorExecutionError):
                    engine.sync_connector("mock-cb")
            calls_after_3 = len(json.loads((c_cb / "mock_state.json").read_text("utf-8"))["calls"])
            with self.assertRaises(SyncGuardError) as cb_ctx:
                engine.sync_connector("mock-cb")
            self.assertEqual(cb_ctx.exception.code, "circuit_open")
            calls_after_4 = len(json.loads((c_cb / "mock_state.json").read_text("utf-8"))["calls"])
            self.assertEqual(calls_after_4, calls_after_3, "Circuit-open call must not spawn subprocess")

            # Advance 31 minutes and clear failure -> recovers cleanly
            clock["utc"] = clock["utc"] + timedelta(minutes=31)
            local_clock["dt"] = local_clock["dt"] + timedelta(minutes=31)
            _write_state(c_cb, {"account_id": "cb-acct-1", "pages_recent": {"first": {"items": [], "has_more": False}}})
            rec_res = engine.sync_connector("mock-cb")
            self.assertEqual(rec_res["added"], 0)

    def test_security_traps_and_legacy_zero_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data_dir = root / "lib"
            legacy_dir = root / ".favbrain"
            legacy_dir.mkdir()
            (legacy_dir / "keep.txt").write_text("do-not-touch\n", encoding="utf-8")
            legacy_before = _snapshot_tree(legacy_dir)

            # 1. Symlink connectors dir, overlap with data_dir, overlap with legacy dir
            real_conn = root / "real-conn"
            real_conn.mkdir()
            sym_conn = root / "sym-conn"
            sym_conn.symlink_to(real_conn)
            for bad in (sym_conn, data_dir, data_dir / "inside", legacy_dir):
                with self.assertRaises(ConnectorSecurityError, msg=f"Should reject {bad}"):
                    validate_connectors_dir(bad, data_dir=data_dir, home=root)

            # 2. Invalid manifests: symlinked dir, symlinked manifest, ../ escape, read_only=false
            bad_link_dir = real_conn / "sym-entry"
            outside = root / "outside"
            outside.mkdir()
            bad_link_dir.symlink_to(outside)

            sym_man_dir = real_conn / "sym-manifest"
            sym_man_dir.mkdir()
            (outside / "m.json").write_text("{}", encoding="utf-8")
            (sym_man_dir / "manifest.json").symlink_to(outside / "m.json")

            esc_dir = real_conn / "esc-plugin"
            esc_dir.mkdir()
            (esc_dir / "manifest.json").write_text(
                json.dumps(
                    {
                        "protocol_version": 1,
                        "id": "esc-plugin",
                        "platform": "web",
                        "read_only": True,
                        "entrypoint": "../outside/evil.py",
                        "interpreter": "python3",
                        "capabilities": ["health"],
                    }
                ),
                encoding="utf-8",
            )

            rw_dir = real_conn / "rw-plugin"
            rw_dir.mkdir()
            (rw_dir / "run.py").write_text("print('{}')", encoding="utf-8")
            (rw_dir / "manifest.json").write_text(
                json.dumps(
                    {
                        "protocol_version": 1,
                        "id": "rw-plugin",
                        "platform": "web",
                        "read_only": False,
                        "entrypoint": "run.py",
                        "interpreter": "python3",
                        "capabilities": ["health"],
                    }
                ),
                encoding="utf-8",
            )

            disc = discover_connectors(real_conn, data_dir=data_dir, home=root)
            self.assertEqual(disc.connectors, [])
            self.assertEqual(len(disc.errors), 4)
            self.assertEqual(_snapshot_tree(legacy_dir), legacy_before)

            # 3. Direct run_connector_action rejects disallowed action without spawning
            valid_dir = _install_mock_connector(real_conn, "mock-safe")
            spec = discover_connectors(real_conn, data_dir=data_dir, home=root).by_id()["mock-safe"]
            with self.assertRaises(ConnectorExecutionError) as ex:
                run_connector_action(spec, "delete_everything")  # type: ignore[arg-type]
            self.assertEqual(ex.exception.code, "INVALID_REQUEST")
            self.assertFalse((valid_dir / "mock_state.json").exists())

    def test_p0_1_owner_identity_generation_and_per_account_heads(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            lib_dir = root / "p01-lib"
            conn_dir = root / "connectors"
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            ts = int((now - timedelta(hours=1)).timestamp())

            cdir = _install_mock_connector(
                conn_dir,
                "mock-acct",
                platform="douyin",
                state={
                    "account_id": "",
                    "pages_recent": {
                        "first": {
                            "items": [{"work_key": "a:1", "url": "https://example.org/a/1", "title": "No ID", "collected_at": ts}],
                            "has_more": False,
                        }
                    },
                },
            )
            storage = Storage(AppConfig(lib_dir))
            engine = SyncEngine(storage, connectors_dir=conn_dir, home=root, now_fn=lambda: now, local_now_fn=lambda: local_now, sleep_fn=lambda _s: None)
            try:
                # Missing account_id on auth source MUST be rejected with 0 writes.
                with self.assertRaises(SyncGuardError) as missing_ctx:
                    engine.sync_connector("mock-acct")
                self.assertEqual(missing_ctx.exception.code, "account_unverified")
                self.assertEqual(storage.count_items(), 0)

                # Bind Account A and sync 1 item.
                _write_state(
                    cdir,
                    {
                        "account_id": "acct-A-secret",
                        "pages_recent": {
                            "first": {
                                "items": [{"work_key": "a:1", "url": "https://example.org/a/1", "title": "Acct A item", "collected_at": ts}],
                                "has_more": False,
                            }
                        },
                        "pages_history": {
                            "first": {
                                "items": [{"work_key": "h:1", "url": "https://example.org/h/1", "title": "Hist A", "collected_at": ts - 40 * 86400}],
                                "has_more": True,
                                "next_cursor": "p2",
                            },
                            "p2": {
                                "items": [{"work_key": "h:2", "url": "https://example.org/h/2", "title": "Hist B", "collected_at": ts - 41 * 86400}],
                                "has_more": False,
                            },
                        },
                    },
                )
                res_a = engine.sync_connector("mock-acct")
                self.assertEqual(res_a["added"], 1)
                gen_before = storage.get_binding_generation("mock-acct")

                # Mixed A/B account across preview_history pages MUST fail closed.
                mixed_script = textwrap.dedent(
                    """\
                    import json, sys
                    req = json.loads(sys.stdin.readline())
                    cursor = (req.get("params") or {}).get("cursor")
                    if not cursor:
                        print(json.dumps({"ok": True, "data": {"account_id": "acct-A-secret", "items": [{"work_key": "h:1", "url": "https://example.org/h/1", "title": "H1", "collected_at": 1762000000}], "has_more": True, "next_cursor": "p2"}}))
                    else:
                        print(json.dumps({"ok": True, "data": {"account_id": "acct-B-secret", "items": [{"work_key": "h:2", "url": "https://example.org/h/2", "title": "H2", "collected_at": 1761900000}], "has_more": False}}))
                    """
                )
                saved_script = (cdir / "connector.py").read_text(encoding="utf-8")
                (cdir / "connector.py").write_text(mixed_script, encoding="utf-8")
                with self.assertRaises(SyncGuardError) as mix_ctx:
                    engine.preview_history("mock-acct", max_pages=2)
                self.assertEqual(mix_ctx.exception.code, "account_changed")
                (cdir / "connector.py").write_text(saved_script, encoding="utf-8")

                # Create a valid preview token for Account A, then unbind -> generation increments & token invalidated.
                prev_a = engine.preview_history("mock-acct", max_pages=1)
                engine.unbind_owner("mock-acct")
                gen_after = storage.get_binding_generation("mock-acct")
                self.assertGreater(gen_after, gen_before)
                with self.assertRaises(SyncGuardError) as exp_ctx:
                    engine.confirm_history("mock-acct", prev_a["preview_token"])
                self.assertEqual(exp_ctx.exception.code, "preview_expired")

                # Switching to Account B starts in initial mode with its own head while preserving library initial_added count.
                _write_state(
                    cdir,
                    {
                        "account_id": "acct-B-secret",
                        "pages_recent": {
                            "first": {
                                "items": [{"work_key": "b:1", "url": "https://example.org/b/1", "title": "Acct B item", "collected_at": ts}],
                                "has_more": False,
                            }
                        },
                    },
                )
                res_b = engine.sync_connector("mock-acct")
                self.assertEqual(res_b["mode"], "initial")
                self.assertEqual(res_b["added"], 1)
                self.assertEqual(storage.get_total_initial_added(), 2)

                # P0-1 fetch_detail on auth source: omitting account_id or switching account_id MUST fail closed & not enrich.
                _write_state(
                    cdir,
                    {
                        "account_id": "acct-B-secret",
                        "omit_detail_account_id": True,
                        "pages_incremental": {
                            "first": {
                                "items": [{"work_key": "b:2", "url": "https://example.org/b/2", "title": "Need Detail No ID", "collected_at": ts + 10, "needs_detail": True}],
                                "has_more": False,
                            }
                        },
                        "details": {"b:2": {"transcript_md": "不应被写入的未核验字幕"}},
                    },
                )
                with self.assertRaises(SyncGuardError) as d_missing:
                    engine.sync_connector("mock-acct")
                self.assertEqual(d_missing.exception.code, "account_unverified")
                self.assertEqual(len(storage.list_items(query="不应被写入的未核验字幕")), 0)

                _write_state(
                    cdir,
                    {
                        "account_id": "acct-B-secret",
                        "pages_incremental": {"first": {"items": [], "has_more": False}},
                        "details": {"b:2": {"account_id": "acct-C-intruder", "transcript_md": "串号字幕绝不能写入"}},
                    },
                )
                with self.assertRaises(SyncGuardError) as d_switch:
                    engine.sync_connector("mock-acct")
                self.assertEqual(d_switch.exception.code, "account_changed")
                self.assertEqual(len(storage.list_items(query="串号字幕绝不能写入")), 0)
            finally:
                engine.stop(timeout=2.0)

    def test_p0_3_cross_process_quota_and_cross_midnight_recheck(self) -> None:
        import concurrent.futures

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            lib_dir = root / "q-lib"
            lib_dir_2 = root / "q-lib-2"
            cdir = _install_mock_connector(
                conn_dir,
                "mock-quota",
                platform="xiaohongshu",
                rate_limit={
                    "min_interval_sec": 0.0,
                    "max_interval_sec": 0.0,
                    "action_cooldown_sec": 0.0,
                    "daily_quota": 12,
                    "max_consecutive_errors": 3,
                    "pause_minutes": 30,
                    "default_poll_interval_sec": 300,
                },
                state={"account_id": "shared-xhs-1", "pages_recent": {"first": {"items": [], "has_more": False}}},
            )
            # Pre-seed 11 requests used today via engine1.
            clock = {"utc": datetime(2026, 12, 20, 4, 0, 0, tzinfo=timezone.utc)}
            local_clock = {"dt": datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone(timedelta(hours=8)))}
            s1 = Storage(AppConfig(lib_dir))
            s2 = Storage(AppConfig(lib_dir_2))
            e1 = SyncEngine(s1, connectors_dir=conn_dir, home=root, now_fn=lambda: clock["utc"], local_now_fn=lambda: local_clock["dt"], sleep_fn=lambda _s: None)
            e2 = SyncEngine(s2, connectors_dir=conn_dir, home=root, now_fn=lambda: clock["utc"], local_now_fn=lambda: local_clock["dt"], sleep_fn=lambda _s: None)
            for _ in range(11):
                e1.sync_connector("mock-quota")

            # Two concurrent engines racing for slot #12 across separate libraries: EXACTLY 1 succeeds!
            def _attempt(eng: SyncEngine) -> str:
                try:
                    eng.sync_connector("mock-quota")
                    return "ok"
                except SyncGuardError as exc:
                    return exc.code

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                outcomes = sorted(pool.map(_attempt, [e1, e2]))
            self.assertEqual(outcomes, ["daily_quota_exceeded", "ok"])
            calls = json.loads((cdir / "mock_state.json").read_text(encoding="utf-8"))["calls"]
            self.assertEqual(len(calls), 12)

            # Cross-midnight test: request starts at 23:59:40 with 45s cooldown -> wakes at 00:00:25 next day.
            cdir_m = _install_mock_connector(
                conn_dir,
                "mock-midnight",
                platform="xiaohongshu",
                rate_limit={
                    "min_interval_sec": 45.0,
                    "max_interval_sec": 45.0,
                    "action_cooldown_sec": 0.0,
                    "daily_quota": 12,
                    "max_consecutive_errors": 3,
                    "pause_minutes": 30,
                    "default_poll_interval_sec": 300,
                },
                state={"account_id": "midnight-acct", "pages_recent": {"first": {"items": [], "has_more": False}}},
            )
            m_utc = {"dt": datetime(2026, 12, 20, 15, 59, 40, tzinfo=timezone.utc)}
            m_loc = {"dt": datetime(2026, 12, 20, 23, 59, 40, tzinfo=timezone(timedelta(hours=8)))}

            def _advance_sleep(secs: float) -> None:
                m_utc["dt"] = m_utc["dt"] + timedelta(seconds=secs)
                m_loc["dt"] = m_loc["dt"] + timedelta(seconds=secs)

            s_m = Storage(AppConfig(root / "m-lib"))
            e_m = SyncEngine(s_m, connectors_dir=conn_dir, home=root, now_fn=lambda: m_utc["dt"], local_now_fn=lambda: m_loc["dt"], sleep_fn=_advance_sleep)
            e_m.sync_connector("mock-midnight")  # at 23:59:40
            e_m.sync_connector("mock-midnight")  # waits 45s -> dispatches at 00:00:25 next day
            rl = s_m.get_sync_rate_limit("mock-midnight")
            self.assertEqual(rl["quota_date"], "2026-12-21")
            self.assertEqual(rl["daily_count"], 1)
            _ = cdir_m

    def test_p0_4_validate_connectors_dir_legacy_and_overlap_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data_dir = root / "iclip-lib"
            legacy_hidden = root / ".favbrain" / "ext"
            legacy_bundle = root / "FavBrain Library" / "ext"
            legacy_app = root / "Applications" / "FavBrain Mac.app" / "ext"
            marker_parent = root / "marked"
            marker_parent.mkdir()
            (marker_parent / ".favbrain-library").write_text("legacy", encoding="utf-8")
            marker_child = marker_parent / "ext"
            official_dir = root / "Library" / "Application Support" / "io.github.woshiniudunisaac.iclip"
            for bad in (
                legacy_hidden,
                legacy_bundle,
                legacy_app,
                marker_child,
                data_dir,
                data_dir / "nested",
                data_dir.parent / "parent-overlap" if False else root,
                official_dir,
                official_dir / "ext",
            ):
                with self.assertRaises(ConnectorSecurityError, msg=f"Should reject {bad}"):
                    validate_connectors_dir(bad, data_dir=data_dir, home=root)

    def test_p1_1_config_consistency_and_disable_aborts_wait(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            lib_dir = root / "p11-lib"
            _install_mock_connector(
                conn_dir,
                "mock-toggle",
                platform="douyin",
                rate_limit={
                    "min_interval_sec": 10.0,
                    "max_interval_sec": 10.0,
                    "action_cooldown_sec": 0.0,
                    "daily_quota": 20,
                    "max_consecutive_errors": 3,
                    "pause_minutes": 30,
                    "default_poll_interval_sec": 300,
                },
                state={"account_id": "toggle-1", "pages_recent": {"first": {"items": [], "has_more": False}}},
            )
            storage = Storage(AppConfig(lib_dir))
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            engine_ref: dict[str, SyncEngine] = {}

            def _disable_during_sleep(_secs: float) -> None:
                engine_ref["e"].update_connector_config("mock-toggle", {"enabled": False, "automatic": False})

            engine = SyncEngine(storage, connectors_dir=conn_dir, home=root, now_fn=lambda: now, local_now_fn=lambda: local_now, sleep_fn=_disable_during_sleep)
            engine_ref["e"] = engine
            # Reject contradictory config (enabled=False, automatic=True)
            with self.assertRaises(ValueError):
                engine.update_connector_config("mock-toggle", {"enabled": False, "automatic": True})

            engine.set_sync_window({"enabled": True, "start_minute": 9 * 60, "end_minute": 22 * 60})
            engine.update_connector_config("mock-toggle", {"enabled": True, "automatic": True})
            engine.sync_connector("mock-toggle")  # seeds cooldown
            with self.assertRaises(SyncGuardError) as aborted:
                engine.sync_connector("mock-toggle", automatic=True)
            self.assertIn(aborted.exception.code, ("CANCELLED", "source_disabled"))

    def test_p1_2_incremental_undated_future_and_reorder_ties(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self._managed_engines() as new_engine:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            lib_dir = root / "p12-lib"
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            t_anchor = int((now - timedelta(hours=1)).timestamp())

            cdir = _install_mock_connector(
                conn_dir,
                "mock-inc",
                platform="douyin",
                state={
                    "account_id": "inc-acct",
                    "pages_recent": {
                        "first": {
                            "items": [{"work_key": "k:old", "url": "https://example.org/k/old", "title": "Old Anchor", "collected_at": t_anchor}],
                            "has_more": False,
                        }
                    },
                },
            )
            storage = Storage(AppConfig(lib_dir))
            engine = new_engine(storage, connectors_dir=conn_dir, home=root, now_fn=lambda: now, local_now_fn=lambda: local_now, sleep_fn=lambda _s: None)
            self.assertEqual(engine.sync_connector("mock-inc")["added"], 1)

            # Incremental page has [old_anchor, new_same_second, new_after_anchor, undated, future].
            _write_state(
                cdir,
                {
                    "account_id": "inc-acct",
                    "pages_incremental": {
                        "first": {
                            "items": [
                                {"work_key": "k:old", "url": "https://example.org/k/old", "title": "Old Anchor", "collected_at": t_anchor},
                                {"work_key": "k:tie", "url": "https://example.org/k/tie", "title": "Same Second Tie", "collected_at": t_anchor},
                                {"work_key": "k:new", "url": "https://example.org/k/new", "title": "After Anchor In Same Page", "collected_at": t_anchor + 60},
                                {"work_key": "k:nodate", "url": "https://example.org/k/nodate", "title": "Undated Item"},
                                {"work_key": "k:future", "url": "https://example.org/k/future", "title": "Future Item", "collected_at": int(now.timestamp()) + 7200},
                            ],
                            "has_more": False,
                        }
                    },
                },
            )
            inc = engine.sync_connector("mock-inc")
            self.assertEqual(inc["added"], 2)
            self.assertTrue(storage.item_exists_by_canonical_url("https://example.org/k/tie"))
            self.assertTrue(storage.item_exists_by_canonical_url("https://example.org/k/new"))
            self.assertFalse(storage.item_exists_by_canonical_url("https://example.org/k/nodate"))
            self.assertFalse(storage.item_exists_by_canonical_url("https://example.org/k/future"))

    def test_p1_3_budget_aware_details_pending_queue_and_inline_transcript(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self._managed_engines() as new_engine:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            lib_dir = root / "p13-lib"
            clock = {"utc": datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)}
            local_clock = {"dt": datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))}
            ts = int((clock["utc"] - timedelta(hours=1)).timestamp())

            # Case A: 12 quota, 12 items needing detail -> list uses 1, detail gets 11, 12th queued cleanly!
            items12 = [
                {"work_key": f"d:{i}", "url": f"https://example.org/d/{i}", "title": f"Item {i}", "collected_at": ts - i, "needs_detail": True}
                for i in range(12)
            ]
            details12 = {
                f"d:{i}": {"transcript_md": f"逐字稿内容第{i}条"} for i in range(12)
            }
            _install_mock_connector(
                conn_dir,
                "mock-b12",
                platform="douyin",
                rate_limit={"min_interval_sec": 0.0, "max_interval_sec": 0.0, "action_cooldown_sec": 0.0, "daily_quota": 12, "max_consecutive_errors": 3, "pause_minutes": 30, "default_poll_interval_sec": 300},
                state={"account_id": "b12-acct", "pages_recent": {"first": {"items": items12, "has_more": False}}, "details": details12},
            )
            storage = Storage(AppConfig(lib_dir))
            engine = new_engine(storage, connectors_dir=conn_dir, home=root, now_fn=lambda: clock["utc"], local_now_fn=lambda: local_clock["dt"], sleep_fn=lambda _s: None)
            r1 = engine.sync_connector("mock-b12")
            self.assertEqual(r1["added"], 12)
            self.assertEqual(r1["details_enriched"], 11)
            self.assertEqual(r1["details_pending"], 1)
            self.assertTrue(r1["partial_detail"])

            # Case B: 16 items with high quota -> max 15 details on run 1, 16th drained on run 2; inline transcript indexed immediately.
            items16 = [
                {"work_key": f"x:{i}", "url": f"https://example.org/x/{i}", "title": f"X Item {i}", "collected_at": ts - i, "needs_detail": True}
                for i in range(16)
            ] + [
                {"work_key": "x:inline", "url": "https://example.org/x/inline", "title": "Inline TX", "collected_at": ts + 10, "transcript_md": "口播直出关键词测试", "needs_detail": False}
            ]
            details16 = {f"x:{i}": {"transcript_md": f"补充逐字稿{i}"} for i in range(16)}
            _install_mock_connector(
                conn_dir,
                "mock-b16",
                platform="douyin",
                rate_limit={"min_interval_sec": 0.0, "max_interval_sec": 0.0, "action_cooldown_sec": 0.0, "daily_quota": 50, "max_consecutive_errors": 3, "pause_minutes": 30, "default_poll_interval_sec": 300},
                state={"account_id": "b16-acct", "pages_recent": {"first": {"items": items16, "has_more": False}}, "details": details16},
            )
            r2 = engine.sync_connector("mock-b16")
            self.assertEqual(r2["added"], 17)
            self.assertEqual(r2["details_enriched"], 15)
            self.assertEqual(r2["details_pending"], 1)
            self.assertEqual(len(storage.list_items(query="口播直出关键词测试")), 1)
            r3 = engine.sync_connector("mock-b16")
            self.assertEqual(r3["details_enriched"], 1)
            self.assertEqual(r3["details_pending"], 0)

    def test_p1_4_stop_interrupts_cooldown_and_kills_process_tree(self) -> None:
        import threading
        import time as _time

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            lib_dir = root / "p14-lib"
            pid_file = root / "child.pid"
            cdir = conn_dir / "mock-slow"
            cdir.mkdir(parents=True)
            (cdir / "connector.py").write_text(
                textwrap.dedent(
                    f"""\
                    import json, os, subprocess, sys, time
                    from pathlib import Path
                    _ = sys.stdin.readline()
                    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
                    Path({str(pid_file)!r}).write_text(f"{{os.getpid()}},{{child.pid}}", encoding="utf-8")
                    time.sleep(30)
                    """
                ),
                encoding="utf-8",
            )
            (cdir / "manifest.json").write_text(
                json.dumps(
                    {
                        "protocol_version": 1,
                        "id": "mock-slow",
                        "platform": "douyin",
                        "read_only": True,
                        "entrypoint": "connector.py",
                        "interpreter": "python3",
                        "capabilities": ["health", "list_favorites"],
                    }
                ),
                encoding="utf-8",
            )
            storage = Storage(AppConfig(lib_dir))
            engine = SyncEngine(storage, connectors_dir=conn_dir, home=root)
            caught: list[str] = []

            def _worker() -> None:
                try:
                    engine.sync_connector("mock-slow")
                except SyncGuardError as exc:
                    caught.append(exc.code)
                except ConnectorExecutionError as exc:
                    caught.append(exc.code)

            th = threading.Thread(target=_worker, daemon=True)
            th.start()
            for _ in range(50):
                if pid_file.exists():
                    break
                _time.sleep(0.05)
            self.assertTrue(pid_file.exists())
            _, child_pid = [int(x) for x in pid_file.read_text(encoding="utf-8").split(",")]
            t0 = _time.monotonic()
            stopped = engine.stop(timeout=3.0)
            elapsed = _time.monotonic() - t0
            th.join(timeout=3.0)
            self.assertTrue(stopped)
            self.assertLess(elapsed, 3.0)
            self.assertEqual(caught, ["CANCELLED"])
            self.assertEqual(storage.count_items(), 0)
            _time.sleep(0.1)
            if os.name == "posix":
                with self.assertRaises(ProcessLookupError):
                    os.kill(child_pid, 0)
            elif os.name == "nt":
                import ctypes

                kernel32 = ctypes.windll.kernel32
                handle = kernel32.OpenProcess(0x1000, False, child_pid)
                if handle:
                    try:
                        exit_code = ctypes.c_ulong(0)
                        if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                            self.assertNotEqual(exit_code.value, 259, "Grandchild process should have been terminated")
                    finally:
                        kernel32.CloseHandle(handle)

    def test_p1_5_new_library_history_preview_pagination_and_reset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self._managed_engines() as new_engine:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            lib_dir = root / "p15-lib"
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            ts = int((now - timedelta(days=45)).timestamp())

            _install_mock_connector(
                conn_dir,
                "mock-hist",
                platform="douyin",
                state={
                    "account_id": "hist-acct",
                    "pages_history": {
                        "first": {
                            "items": [{"work_key": "dup:1", "url": "https://example.org/dup/1", "title": "Already Saved", "collected_at": ts}],
                            "has_more": True,
                            "next_cursor": "page2",
                        },
                        "page2": {
                            "items": [{"work_key": "old:2", "url": "https://example.org/old/2", "title": "Page 2 Older", "collected_at": ts - 86400}],
                            "has_more": False,
                        },
                    },
                },
            )
            storage = Storage(AppConfig(lib_dir))
            storage.insert_synced_item({"url": "https://example.org/dup/1", "canonical_url": "https://example.org/dup/1", "platform": "douyin", "title": "Already Saved"})
            engine = new_engine(storage, connectors_dir=conn_dir, home=root, now_fn=lambda: now, local_now_fn=lambda: local_now, sleep_fn=lambda _s: None)
            server = create_server(storage, host="127.0.0.1", port=0, sync_engine=engine, start_sync_scheduler=False)
            import threading

            t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                # Head is None on new library -> must return HTTP 200, never 500!
                code, p1 = _http_json(f"{base}/api/sync/connectors/mock-hist/history/preview", method="POST", body={"max_pages": 1})
                self.assertEqual(code, 200)
                self.assertEqual(p1["new_count"], 0)
                self.assertEqual(p1["duplicate_count"], 1)
                self.assertTrue(p1["has_more"])

                # Next page via prev_preview_token reaches page2 without writing DB
                code, p2 = _http_json(
                    f"{base}/api/sync/connectors/mock-hist/history/preview",
                    method="POST",
                    body={"max_pages": 1, "prev_preview_token": p1["preview_token"]},
                )
                self.assertEqual(code, 200)
                self.assertEqual(p2["new_count"], 1)
                self.assertEqual(p2["items"][0]["title"], "Page 2 Older")
                self.assertEqual(storage.count_items(), 1)

                # Reset cursor returns cleanly to page 1
                code, p_reset = _http_json(
                    f"{base}/api/sync/connectors/mock-hist/history/preview",
                    method="POST",
                    body={"max_pages": 1, "reset_cursor": True},
                )
                self.assertEqual(code, 200)
                self.assertEqual(p_reset["items"][0]["title"], "Already Saved")
            finally:
                server.shutdown()
                server.server_close()
                t.join(timeout=5.0)

    def test_p1_6_single_item_detail_preview_confirm_and_mcp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self._managed_engines() as new_engine:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            lib_dir = root / "p16-lib"
            _install_mock_connector(
                conn_dir,
                "mock-bili",
                platform="bilibili",
                capabilities=["health", "fetch_detail"],
                auth_mode="none",
                state={
                    "details": {
                        "https://www.bilibili.com/video/BV1test12345": {
                            "url": "https://www.bilibili.com/video/BV1test12345",
                            "title": "B站字幕测试视频",
                            "author": "UP测试",
                            "summary": "摘要内容",
                            "raw_text": "简介文案",
                            "transcript_md": "# 逐字稿\n\n- `[00:15]` 单条外挂字幕原话命中演示。\n",
                            "duration_sec": 95,
                        }
                    }
                },
            )
            mac_window.ensure_iclip_data_dir(lib_dir, home=root)
            storage = Storage(AppConfig(lib_dir))
            engine = new_engine(storage, connectors_dir=conn_dir, home=root, sleep_fn=lambda _s: None)
            server = create_server(storage, host="127.0.0.1", port=0, sync_engine=engine, start_sync_scheduler=False)
            import threading

            t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                code, prev = _http_json(
                    f"{base}/api/sync/connectors/mock-bili/detail/preview",
                    method="POST",
                    body={"url": "https://www.bilibili.com/video/BV1test12345"},
                )
                self.assertEqual(code, 200)
                self.assertTrue(prev["has_transcript"])
                self.assertEqual(storage.count_items(), 0)

                code, conf = _http_json(
                    f"{base}/api/sync/connectors/mock-bili/detail/confirm",
                    method="POST",
                    body={"preview_token": prev["preview_token"]},
                )
                self.assertEqual(code, 200)
                self.assertTrue(conf["created"])

                code, search = _http_json(f"{base}/api/items?q=%E5%AD%97%E5%B9%95%E5%8E%9F%E8%AF%9D%E5%91%BD%E4%B8%AD")
                self.assertEqual(code, 200)
                self.assertEqual(search["total"], 1)
                self.assertEqual(search["items"][0]["match_field"], "transcript")
            finally:
                server.shutdown()
                server.server_close()
                t.join(timeout=5.0)

            mcp_req = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "search_stashes", "arguments": {"query": "单条外挂字幕原话"}}}) + "\n").encode("utf-8")
            out_buf = io.BytesIO()
            out_stream = io.TextIOWrapper(out_buf, encoding="utf-8")
            with patch.object(Path, "home", return_value=root), patch.dict(os.environ, {}, clear=True), patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(mcp_req), encoding="utf-8")), patch.object(sys, "stdout", out_stream):
                rc = mac_window.run_bundle_cli(["--home", str(lib_dir), "mcp"], silent=True)
            out_stream.flush()
            self.assertEqual(rc, 0)
            payload = json.loads(json.loads(out_buf.getvalue().decode("utf-8").splitlines()[0])["result"]["content"][0]["text"])
            self.assertEqual(payload["count"], 1)

    def test_p1_8_strict_protocol_allowlist_and_secret_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            cdir = conn_dir / "mock-proto"
            cdir.mkdir(parents=True)
            (cdir / "manifest.json").write_text(
                json.dumps(
                    {
                        "protocol_version": 1,
                        "id": "mock-proto",
                        "platform": "douyin",
                        "read_only": True,
                        "entrypoint": "connector.py",
                        "interpreter": "python3",
                        "capabilities": ["health", "list_favorites"],
                    }
                ),
                encoding="utf-8",
            )
            script = cdir / "connector.py"
            cases = [
                ("{}", "CONNECTOR_ERROR"),
                ('{"data": {}}', "CONNECTOR_ERROR"),
                ('{"ok": true, "data": {}}', "CONNECTOR_ERROR"),
            ]
            for raw_out, expected_code in cases:
                script.write_text(f"import sys; sys.stdin.readline(); print({raw_out!r})\n", encoding="utf-8")
                spec = discover_connectors(conn_dir, data_dir=root / "lib", home=root).by_id()["mock-proto"]
                with self.assertRaises(ConnectorExecutionError) as ex:
                    run_connector_action(spec, "list_favorites")
                self.assertEqual(ex.exception.code, expected_code)

            # Error code allowlist + full secret redaction (message + stderr).
            script.write_text(
                'import json, sys; sys.stdin.readline(); '
                'sys.stderr.write("Cookie: session=FAKE2 xsec_token=FAKE3\\n"); '
                'print(json.dumps({"ok": False, "error": {"code": "token=FAKE1", "message": "boom Cookie: session=FAKE2 xsec_token=FAKE3 token=FAKE1"}}))\n',
                encoding="utf-8",
            )
            spec = discover_connectors(conn_dir, data_dir=root / "lib", home=root).by_id()["mock-proto"]
            with self.assertRaises(ConnectorExecutionError) as ex:
                run_connector_action(spec, "health")
            self.assertEqual(ex.exception.code, "CONNECTOR_ERROR")
            for secret in ("FAKE1", "FAKE2", "FAKE3"):
                self.assertNotIn(secret, ex.exception.message)

    def test_p2_ui_csp_no_inline_style_and_dom_qr_binding(self) -> None:
        app_js = (Path(__file__).resolve().parents[1] / "favbrain" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn('style="', app_js)
        self.assertNotIn('src="${safeQr}"', app_js)
        self.assertIn("img.src = safeQr;", app_js)
        self.assertIn("syncDirtyCards", app_js)
        self.assertIn("syncDetailInputsDirty", app_js)
        self.assertIn("patchSyncCardInPlace", app_js)
        self.assertIn('if (cmd === "sync") { openSettings("sync"); return "ok"; }', app_js)
        self.assertIn('on("settings-btn", "click", () => openSettings("sync"));', app_js)
        html = (Path(__file__).resolve().parents[1] / "favbrain/web/index.html").read_text("utf-8")
        self.assertEqual(html.count('id="settings-btn"'), 1)
        settings = html.split('<dialog id="settings-dialog"', 1)[1].split("</dialog>", 1)[0]
        self.assertEqual(settings.count('role="tabpanel"'), 3)
        from scripts.build_doc_index import validate_doc_entries
        validate_doc_entries(html)
        for old in ("sync-btn", "ai-toolbar-btn", "ai-settings-btn", "about-dialog", "empty-sync", "import-btn"):
            self.assertNotIn(f'id="{old}"', html)
        for control in ("bookmarklet", "copy-mcp", "about-library", "import-form", "theme-toggle-btn"):
            self.assertIn(f'id="{control}"', html.split('id="settings-data"')[1].split("</section>")[0])

    def test_r2_p0_a_owner_continuity_and_strict_type_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self._managed_engines() as new_engine:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            lib_dir = root / "r2-p0a-lib"
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            ts = int((now - timedelta(hours=1)).timestamp())

            _install_mock_connector(conn_dir, "mock-a", platform="douyin", capabilities=["health", "auth", "list_favorites", "fetch_detail"], auth_mode="qr")
            storage = Storage(AppConfig(lib_dir))

            # Reject non-string account_id types (bool True/False, int, dict).
            for bad_id in (True, False, 123, {"id": "A"}):
                e_bad = new_engine(
                    storage,
                    connectors_dir=conn_dir,
                    home=root,
                    now_fn=lambda: now,
                    local_now_fn=lambda: local_now,
                    sleep_fn=lambda _s: None,
                    runner_fn=lambda _s, a, _p, _cfg, _b=bad_id, **kw: (
                        {"ready": True, "account_id": _b}
                        if a == "auth_poll"
                        else ({"account_id": _b, "url": "https://example.org/x", "raw_text": "body"} if a == "fetch_detail" else {"account_id": _b, "items": [{"work_key": "k1", "url": "https://example.org/1", "collected_at": ts}]})
                    ),
                )
                with self.assertRaises(SyncGuardError) as ex_s:
                    e_bad.sync_connector("mock-a")
                self.assertEqual(ex_s.exception.code, "account_unverified")
                with self.assertRaises(SyncGuardError) as ex_p:
                    e_bad.auth_poll("mock-a")
                self.assertEqual(ex_p.exception.code, "account_unverified")
                with self.assertRaises(SyncGuardError) as ex_h:
                    e_bad.preview_history("mock-a", max_pages=1)
                self.assertEqual(ex_h.exception.code, "account_unverified")
                with self.assertRaises(SyncGuardError) as ex_d:
                    e_bad.preview_single_detail("mock-a", url="12345")
                self.assertEqual(ex_d.exception.code, "account_unverified")
            self.assertEqual(storage.count_items(), 0)

            # Unbound preview_history page 1 (A) -> next page (B) MUST fail closed with account_changed.
            engine = new_engine(
                storage,
                connectors_dir=conn_dir,
                home=root,
                now_fn=lambda: now,
                local_now_fn=lambda: local_now,
                sleep_fn=lambda _s: None,
                runner_fn=lambda _s, _a, p, _cfg, **kw: {
                    "account_id": "acct-B" if p.get("cursor") else "acct-A",
                    "items": [{"work_key": "b1" if p.get("cursor") else "a1", "url": f"https://example.org/{'b' if p.get('cursor') else 'a'}", "collected_at": ts - 40 * 86400}],
                    "has_more": not bool(p.get("cursor")),
                    "next_cursor": "p2" if not p.get("cursor") else None,
                },
            )
            p1 = engine.preview_history("mock-a", max_pages=1)
            with self.assertRaises(SyncGuardError) as mix_prev:
                engine.preview_history("mock-a", max_pages=1, prev_preview_token=p1["preview_token"])
            self.assertEqual(mix_prev.exception.code, "account_changed")
            self.assertEqual(storage.get_binding_generation("mock-a"), 2)
            self.assertEqual(storage.get_sync_source("mock-a")["last_status"], "account_changed")
            self.assertEqual(storage.count_items(), 0)
            with self.assertRaises(SyncGuardError) as old_conf:
                engine.confirm_history("mock-a", p1["preview_token"])
            self.assertEqual(old_conf.exception.code, "account_changed")
            self.assertEqual(storage.count_items(), 0)
            self.assertEqual(storage.get_sync_owner("mock-a")["owner_digest"], "")

            # Unbound preview_single_detail (A) -> auth_poll binds B (gen 1 -> 2) -> confirm A MUST reject!
            s_dp = Storage(AppConfig(root / "r2-p0a-dp"))
            e_dp = new_engine(
                s_dp,
                connectors_dir=conn_dir,
                home=root,
                now_fn=lambda: now,
                local_now_fn=lambda: local_now,
                sleep_fn=lambda _s: None,
                runner_fn=lambda _s, a, _p, _cfg, **kw: (
                    {"ready": True, "account_id": "acct-B"}
                    if a == "auth_poll"
                    else {"account_id": "acct-A", "url": "https://example.org/single-a", "raw_text": "acct A text"}
                ),
            )
            self.assertEqual(s_dp.get_binding_generation("mock-a"), 1)
            dp_a = e_dp.preview_single_detail("mock-a", url="12345")
            e_dp.auth_poll("mock-a")
            self.assertEqual(s_dp.get_binding_generation("mock-a"), 2)
            with self.assertRaises(SyncGuardError) as dp_err:
                e_dp.confirm_single_detail("mock-a", dp_a["preview_token"])
            self.assertEqual(dp_err.exception.code, "account_changed")
            self.assertEqual(s_dp.count_items(), 0)

            # Unbound preview_single_detail (C) -> confirm (C) binds atomically & increments generation.
            lib2 = root / "r2-p0a-lib2"
            s2 = Storage(AppConfig(lib2))
            e2 = new_engine(
                s2,
                connectors_dir=conn_dir,
                home=root,
                now_fn=lambda: now,
                local_now_fn=lambda: local_now,
                sleep_fn=lambda _s: None,
                runner_fn=lambda _s, _a, _p, _cfg, **kw: {"account_id": "acct-C", "url": "https://example.org/single-c", "raw_text": "acct C text"},
            )
            self.assertEqual(s2.get_binding_generation("mock-a"), 1)
            dp_c = e2.preview_single_detail("mock-a", url="67890")
            conf_c = e2.confirm_single_detail("mock-a", dp_c["preview_token"])
            self.assertTrue(conf_c["created"])
            self.assertEqual(s2.get_binding_generation("mock-a"), 2)
            from favbrain.sync_engine import hash_owner
            self.assertEqual(s2.get_sync_owner("mock-a")["owner_digest"], hash_owner("mock-a", "acct-C"))

    def test_r2_p0_b_shared_protected_prefixes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data_dir = root / "iclip-lib"
            sym_parent = root / "sym-parent"
            sym_parent.symlink_to(root)
            for bad in (
                root / ".favbrain" / "ext",
                root / ".iclip" / "ext",
                root / "FavBrain Library" / "ext",
                root / "Applications" / "FavBrain Mac.app" / "ext",
                root / "Library" / "Application Support" / "FavBrain Preview" / "ext",
                root / "Library" / "Application Support" / "io.github.woshiniudunisaac.iclip" / "ext",
                root,
                sym_parent / "ext",
            ):
                with self.assertRaises(ConnectorSecurityError, msg=f"Layer A must reject {bad}"):
                    validate_connectors_dir(bad, data_dir=data_dir, home=root)

    def test_r2_p0_c_cross_source_initial_cap_multi_round_and_same_second(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self._managed_engines() as new_engine:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            ts = int(now.timestamp())

            _install_mock_connector(conn_dir, "src-one", platform="douyin", capabilities=["health", "auth", "list_favorites"], auth_mode="qr")
            _install_mock_connector(conn_dir, "src-two", platform="xiaohongshu", capabilities=["health", "auth", "list_favorites"], auth_mode="qr")

            # Case 1: Cross-source independence + per-source zero remaining cap after account switch.
            s1 = Storage(AppConfig(root / "cap-zero"))
            extra_new = {"flag": False}
            src_two_acct = {"id": "X0"}

            def _runner_zero(spec, _a, p, _cfg, **kw):
                if spec.id == "src-one":
                    page = int(p.get("cursor") or 0)
                    return {
                        "account_id": "D1",
                        "items": [{"work_key": f"d{i}", "url": f"https://example.org/d/{i}", "collected_at": ts - 100 - i} for i in range(page * 25, page * 25 + 25)],
                        "has_more": page < 3,
                        "next_cursor": str(page + 1),
                    }
                if src_two_acct["id"] == "X0":
                    page = int(p.get("cursor") or 0)
                    return {
                        "account_id": "X0",
                        "items": [{"work_key": f"x0-{i}", "url": f"https://example.org/x0/{i}", "collected_at": ts - 100 - i} for i in range(page * 25, page * 25 + 25)],
                        "has_more": page < 3,
                        "next_cursor": str(page + 1),
                    }
                items = [{"work_key": "preexisting", "url": "https://example.org/x/pre", "title": "Preexisting Old", "collected_at": ts - 3600}]
                if extra_new["flag"]:
                    items.insert(0, {"work_key": "truly-new", "url": "https://example.org/x/new", "title": "Truly New", "collected_at": ts + 10})
                return {"account_id": "X1", "items": items, "has_more": False}

            clock = {"now": now}
            e1 = new_engine(s1, connectors_dir=conn_dir, home=root, now_fn=lambda: clock["now"], local_now_fn=lambda: local_now, sleep_fn=lambda _s: None, runner_fn=_runner_zero)
            self.assertEqual(e1.sync_connector("src-one")["added"], 100)
            # src-two gets its own independent 100-item initial cap even after src-one used 100!
            self.assertEqual(e1.sync_connector("src-two")["added"], 100)
            self.assertEqual(s1.count_items(), 200)
            # Unbind src-two and switch to X1: src-two's own per-source initial cap is now exhausted (0 remaining).
            e1.unbind_owner("src-two")
            src_two_acct["id"] = "X1"
            r_init = e1.sync_connector("src-two")
            self.assertEqual(r_init["added"], 0)
            self.assertEqual(r_init["initial_used"], 100)
            # Round 2 with identical list MUST stay at 200 (NOT 201!).
            r_inc1 = e1.sync_connector("src-two")
            self.assertEqual(r_inc1["added"], 0)
            self.assertEqual(s1.count_items(), 200)
            # Round 3 with a genuinely new item imports ONLY the new item.
            clock["now"] = now + timedelta(seconds=20)
            extra_new["flag"] = True
            r_inc2 = e1.sync_connector("src-two")
            self.assertEqual(r_inc2["added"], 1)
            self.assertEqual(s1.count_items(), 201)
            self.assertFalse(s1.item_exists_by_canonical_url("https://example.org/x/pre"))
            self.assertTrue(s1.item_exists_by_canonical_url("https://example.org/x/new"))
            # Manual history preview + confirm CAN still import the deferred preexisting item.
            hist = e1.preview_history("src-two", max_pages=1)
            conf = e1.confirm_history("src-two", hist["preview_token"], selected_keys=["preexisting"])
            self.assertEqual(conf["added"], 1)
            self.assertTrue(s1.item_exists_by_canonical_url("https://example.org/x/pre"))

            # Case 2: Partial remaining per-source cap (98 used) + same-second tie (4 items at t0 -> 2 added, 2 deferred).
            s2 = Storage(AppConfig(root / "cap-partial"))
            t0 = ts - 600
            add_tie_new = {"flag": False}
            s2_acct = {"id": "X2-SEED"}

            def _runner_partial(spec, _a, _p, _cfg, **kw):
                if s2_acct["id"] == "X2-SEED":
                    return {
                        "account_id": "X2-SEED",
                        "items": [{"work_key": f"p{i}", "url": f"https://example.org/p/{i}", "collected_at": ts - 100 - i} for i in range(98)],
                        "has_more": False,
                    }
                items = [
                    {"work_key": f"tie{i}", "url": f"https://example.org/tie/{i}", "collected_at": t0}
                    for i in range(4)
                ]
                if add_tie_new["flag"]:
                    items.append({"work_key": "tie-brand-new", "url": "https://example.org/tie/new", "collected_at": t0})
                return {"account_id": "X2", "items": items, "has_more": False}

            e2 = new_engine(s2, connectors_dir=conn_dir, home=root, now_fn=lambda: now, local_now_fn=lambda: local_now, sleep_fn=lambda _s: None, runner_fn=_runner_partial)
            self.assertEqual(e2.sync_connector("src-two")["added"], 98)
            e2.unbind_owner("src-two")
            s2_acct["id"] = "X2"
            rp1 = e2.sync_connector("src-two")
            self.assertEqual(rp1["added"], 2)
            self.assertEqual(rp1["initial_used"], 100)
            rp2 = e2.sync_connector("src-two")
            self.assertEqual(rp2["added"], 0)
            self.assertEqual(s2.count_items(), 100)
            add_tie_new["flag"] = True
            rp3 = e2.sync_connector("src-two")
            self.assertEqual(rp3["added"], 1)
            self.assertTrue(s2.item_exists_by_canonical_url("https://example.org/tie/new"))
            self.assertFalse(s2.item_exists_by_canonical_url("https://example.org/tie/2"))
            self.assertFalse(s2.item_exists_by_canonical_url("https://example.org/tie/3"))

    def test_r3_p0_a_account_changed_invalidates_old_preview_and_tx_guard(self) -> None:
        from favbrain.sync_engine import hash_owner

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            ts = int((now - timedelta(hours=1)).timestamp())
            _install_mock_connector(
                conn_dir,
                "mock-r3-a",
                platform="douyin",
                capabilities=["health", "auth", "list_favorites", "fetch_detail"],
                auth_mode="qr",
            )

            # Cover unbound max_pages=1, unbound max_pages=2 (UI default), and pre-bound A.
            for label, max_pages, prebind_a in (
                ("unbound-p1", 1, False),
                ("unbound-p2", 2, False),
                ("bound-a", 1, True),
            ):
                with self.subTest(case=label):
                    storage = Storage(AppConfig(root / f"lib-{label}"))
                    phase = {"switch_to_b": False}

                    def _runner(_spec, action, params, _cfg, **kw):
                        if action == "auth_poll":
                            return {"ready": True, "account_id": "acct-A"}
                        cursor = params.get("cursor")
                        acct = "acct-B" if (phase["switch_to_b"] or (cursor == "p2")) else "acct-A"
                        if max_pages == 2 and not cursor:
                            return {
                                "account_id": "acct-A",
                                "items": [
                                    {
                                        "work_key": "a1",
                                        "url": "https://example.org/a1",
                                        "collected_at": ts - 40 * 86400,
                                        "transcript_md": "A transcript",
                                    }
                                ],
                                "has_more": True,
                                "next_cursor": "p1b",
                            }
                        if max_pages == 2 and cursor == "p1b":
                            return {
                                "account_id": "acct-A",
                                "items": [
                                    {
                                        "work_key": "a2",
                                        "url": "https://example.org/a2",
                                        "collected_at": ts - 41 * 86400,
                                        "transcript_md": "A2 transcript",
                                    }
                                ],
                                "has_more": True,
                                "next_cursor": "p2",
                            }
                        return {
                            "account_id": acct,
                            "items": [
                                {
                                    "work_key": f"{acct}-item",
                                    "url": f"https://example.org/{acct}-item",
                                    "collected_at": ts - 42 * 86400,
                                    "transcript_md": f"{acct} transcript",
                                }
                            ],
                            "has_more": not bool(cursor),
                            "next_cursor": "p2" if not cursor else None,
                        }

                    engine = SyncEngine(
                        storage,
                        connectors_dir=conn_dir,
                        home=root,
                        now_fn=lambda: now,
                        local_now_fn=lambda: local_now,
                        sleep_fn=lambda _s: None,
                        runner_fn=_runner,
                    )
                    if prebind_a:
                        poll = engine.auth_poll("mock-r3-a")
                        self.assertTrue(poll["owner_bound"])
                        engine.update_connector_config("mock-r3-a", {"enabled": True})
                    gen_before = storage.get_binding_generation("mock-r3-a")
                    owner_before = (storage.get_sync_owner("mock-r3-a") or {}).get("owner_digest") or ""

                    p1 = engine.preview_history("mock-r3-a", max_pages=max_pages)
                    phase["switch_to_b"] = True
                    with self.assertRaises(SyncGuardError) as page_err:
                        engine.preview_history("mock-r3-a", max_pages=max_pages, prev_preview_token=p1["preview_token"])
                    self.assertEqual(page_err.exception.code, "account_changed")
                    self.assertEqual(page_err.exception.status_code, 409)
                    self.assertEqual(storage.get_binding_generation("mock-r3-a"), gen_before + 1)
                    self.assertEqual(storage.get_sync_source("mock-r3-a")["last_status"], "account_changed")
                    self.assertEqual((storage.get_sync_owner("mock-r3-a") or {}).get("owner_digest") or "", owner_before)

                    # Old preview token MUST be rejected with 409 account_changed; zero writes.
                    with self.assertRaises(SyncGuardError) as conf_err:
                        engine.confirm_history("mock-r3-a", p1["preview_token"])
                    self.assertEqual(conf_err.exception.code, "account_changed")
                    self.assertEqual(conf_err.exception.status_code, 409)
                    self.assertEqual(storage.count_items(), 0)
                    with storage.connect() as conn:
                        self.assertEqual(conn.execute("SELECT COUNT(*) FROM item_transcripts").fetchone()[0], 0)
                    self.assertEqual((storage.get_sync_owner("mock-r3-a") or {}).get("owner_digest") or "", owner_before)

                    # In-tx defense: commit_sync_batch rejects while last_status == 'account_changed'.
                    with self.assertRaises(RuntimeError) as tx_err:
                        storage.commit_sync_batch(
                            connector_id="mock-r3-a",
                            platform="douyin",
                            items=[
                                {
                                    "url": "https://example.org/bypass",
                                    "canonical_url": "https://example.org/bypass",
                                    "platform": "douyin",
                                    "title": "bypass",
                                    "source_meta": {"connector_id": "mock-r3-a", "work_key": "bypass"},
                                }
                            ],
                            is_initial=False,
                            owner_digest=owner_before or hash_owner("mock-r3-a", "acct-A"),
                            expected_generation=storage.get_binding_generation("mock-r3-a"),
                            require_owner=True,
                            check_source_enabled=True,
                            check_account_conflict=True,
                        )
                    self.assertEqual(str(tx_err.exception), "account_changed")
                    self.assertEqual(storage.count_items(), 0)

                    # Re-verifying original owner A via auth_poll clears conflict status while keeping automatic=False.
                    reauth = engine.auth_poll("mock-r3-a")
                    self.assertTrue(reauth["ready"])
                    src_after = storage.get_sync_source("mock-r3-a")
                    self.assertEqual(src_after["last_status"], "ready")
                    self.assertFalse(src_after["automatic"])

    def test_r3_p0_c_cross_page_same_second_tie_reorder_stays_capped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self._managed_engines() as new_engine:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            ts = int((now - timedelta(hours=1)).timestamp())
            t0 = ts - 3600

            _install_mock_connector(conn_dir, "src-seed", platform="douyin", capabilities=["health", "auth", "list_favorites"], auth_mode="qr")
            _install_mock_connector(conn_dir, "src-tie", platform="xiaohongshu", capabilities=["health", "auth", "list_favorites"], auth_mode="qr")

            for used in (98, 100):
                for p1_size in (3, 30):
                    with self.subTest(used=used, page1=p1_size):
                        storage = Storage(AppConfig(root / f"cap-{used}-{p1_size}"))
                        state = {"mode": "seed"}
                        old_items = [
                            {"work_key": f"old-{i}", "url": f"https://example.org/tie/{i}", "collected_at": t0}
                            for i in range(p1_size + 1)
                        ]

                        def _runner(spec, _action, params, _cfg, **kw):
                            if state["mode"] == "seed":
                                return {
                                    "account_id": "SEED",
                                    "items": [
                                        {"work_key": f"s-{i}", "url": f"https://example.org/s/{i}", "collected_at": ts - 10 - i}
                                        for i in range(used)
                                    ],
                                    "has_more": False,
                                }
                            cursor = params.get("cursor")
                            if state["mode"] == "normal":
                                if not cursor:
                                    return {"account_id": "TIE", "items": old_items[:p1_size], "has_more": True, "next_cursor": "p2"}
                                return {"account_id": "TIE", "items": old_items[p1_size:], "has_more": False, "next_cursor": None}
                            if state["mode"] == "swapped":
                                swapped = [old_items[-1], *old_items[1:p1_size]]
                                if not cursor:
                                    return {"account_id": "TIE", "items": swapped, "has_more": True, "next_cursor": "p2"}
                                return {"account_id": "TIE", "items": [old_items[0]], "has_more": False, "next_cursor": None}
                            new_item = {"work_key": "brand-new", "url": "https://example.org/tie/brand-new", "collected_at": t0 + 1}
                            if not cursor:
                                return {"account_id": "TIE", "items": [new_item, *old_items[:p1_size - 1]], "has_more": True, "next_cursor": "p2"}
                            return {"account_id": "TIE", "items": old_items[p1_size - 1:], "has_more": False, "next_cursor": None}

                        engine = new_engine(
                            storage,
                            connectors_dir=conn_dir,
                            home=root,
                            now_fn=lambda: now,
                            local_now_fn=lambda: local_now,
                            sleep_fn=lambda _s: None,
                            runner_fn=_runner,
                        )
                        self.assertEqual(engine.sync_connector("src-tie")["added"], used)
                        engine.unbind_owner("src-tie")
                        state["mode"] = "normal"
                        r1 = engine.sync_connector("src-tie")
                        self.assertEqual(r1["added"], 100 - used)
                        self.assertEqual(storage.count_items(), 100)
                        owner_digest = storage.get_sync_owner("src-tie")["owner_digest"]
                        head = storage.get_sync_account_head("src-tie", owner_digest)
                        self.assertEqual(head["incomplete_tie_us"], t0 * 1_000_000)

                        # Round 2: stable order stays at 100.
                        r2 = engine.sync_connector("src-tie")
                        self.assertEqual(r2["added"], 0)
                        self.assertEqual(storage.count_items(), 100)

                        # Round 3: swap page-2 old tie item onto page 1 (NO new favorite!) -> MUST stay at 100.
                        state["mode"] = "swapped"
                        r3 = engine.sync_connector("src-tie")
                        self.assertEqual(r3["added"], 0)
                        self.assertEqual(storage.count_items(), 100)
                        self.assertFalse(storage.item_exists_by_canonical_url(f"https://example.org/tie/{p1_size}"))

                        # Round 4: genuinely newer favorite (t0 + 1) MUST still auto-import!
                        state["mode"] = "new"
                        r4 = engine.sync_connector("src-tie")
                        self.assertEqual(r4["added"], 1)
                        self.assertEqual(storage.count_items(), 101)
                        self.assertTrue(storage.item_exists_by_canonical_url("https://example.org/tie/brand-new"))

    def test_r2_p1_1_concurrent_disable_blocks_detail_enrich_and_history_confirm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            lib_dir = root / "r2-p11-lib"
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            ts = int((now - timedelta(hours=1)).timestamp())

            _install_mock_connector(conn_dir, "mock-dis", platform="douyin", capabilities=["health", "auth", "list_favorites", "fetch_detail"], auth_mode="qr")
            storage = Storage(AppConfig(lib_dir))
            other = Storage(AppConfig(lib_dir))

            def _disable_during_detail(_s, a, _p, _cfg, **kw):
                if a == "list_favorites":
                    return {"account_id": "A", "items": [{"work_key": "z", "url": "https://example.org/z", "collected_at": ts, "needs_detail": True}], "has_more": False}
                other.upsert_sync_source("mock-dis", platform="douyin", enabled=False, automatic=False)
                return {"account_id": "A", "transcript_md": "disabled transcript MUST NOT write"}

            engine = SyncEngine(storage, connectors_dir=conn_dir, home=root, now_fn=lambda: now, local_now_fn=lambda: local_now, sleep_fn=lambda _s: None, runner_fn=_disable_during_detail)
            with self.assertRaises(SyncGuardError) as ex:
                engine.sync_connector("mock-dis")
            self.assertEqual(ex.exception.code, "source_disabled")
            with storage.connect() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM item_transcripts").fetchone()[0], 0)

            # History confirm checks check_source_enabled inside the write transaction.
            other.upsert_sync_source("mock-dis", platform="douyin", enabled=True, automatic=False)
            engine._runner_fn = lambda _s, _a, _p, _cfg, **kw: {
                "account_id": "A",
                "items": [{"work_key": "h1", "url": "https://example.org/h1", "collected_at": ts - 40 * 86400}],
                "has_more": False,
            }
            prev = engine.preview_history("mock-dis", max_pages=1)
            other.upsert_sync_source("mock-dis", platform="douyin", enabled=False, automatic=False)
            with self.assertRaises(SyncGuardError) as hex_err:
                engine.confirm_history("mock-dis", prev["preview_token"])
            self.assertEqual(hex_err.exception.code, "source_disabled")
            self.assertFalse(storage.item_exists_by_canonical_url("https://example.org/h1"))

    def test_r2_p1_2_xhs_pending_detail_recovers_fresh_token_and_skips_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self._managed_engines() as new_engine:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            lib_dir = root / "r2-p12-lib"
            clock = {"now": datetime(2026, 12, 20, 5, 0, 0, tzinfo=timezone.utc)}
            ts = int(clock["now"].timestamp())

            _install_mock_connector(
                conn_dir,
                "mock-xhs",
                platform="xiaohongshu",
                capabilities=["health", "auth", "list_favorites", "fetch_detail"],
                auth_mode="qr",
                rate_limit={"min_interval_sec": 0.0, "max_interval_sec": 0.0, "action_cooldown_sec": 0.0, "daily_quota": 12, "max_consecutive_errors": 3, "pause_minutes": 30, "default_poll_interval_sec": 300},
            )
            detail_calls: list[str] = []
            list_mode = {"empty": False, "day": 0}

            def _runner(_s, a, p, _cfg, **kw):
                if a == "list_favorites":
                    if list_mode["empty"]:
                        return {"account_id": "X1", "items": [], "has_more": False}
                    return {
                        "account_id": "X1",
                        "items": [
                            {"work_key": f"xhs:{i}", "url": f"https://example.org/xhs/{i}", "collected_at": ts - i, "needs_detail": True, "detail_token": f"day{list_mode['day']}-tok-{i}"}
                            for i in range(12)
                        ],
                        "has_more": False,
                    }
                tok = str(p.get("detail_token") or "")
                detail_calls.append(tok)
                if not tok:
                    raise ConnectorExecutionError("MISSING_DETAIL_TOKEN", "missing token")
                return {"account_id": "X1", "raw_text": "detail body enriched ok"}

            storage = Storage(AppConfig(lib_dir))
            e0 = new_engine(storage, connectors_dir=conn_dir, home=root, now_fn=lambda: clock["now"], local_now_fn=lambda: clock["now"], sleep_fn=lambda _s: None, runner_fn=_runner)
            r0 = e0.sync_connector("mock-xhs")
            self.assertEqual((r0["added"], r0["details_enriched"], r0["details_pending"]), (12, 11, 1))
            self.assertNotIn(b"day0-tok-", storage.config.db_path.read_bytes())

            # Day 1 with fresh engine & empty list -> skips tokenless pending item without burning quota on fetch_detail.
            clock["now"] += timedelta(days=1)
            list_mode["day"] = 1
            list_mode["empty"] = True
            calls_before = len(detail_calls)
            e1 = new_engine(storage, connectors_dir=conn_dir, home=root, now_fn=lambda: clock["now"], local_now_fn=lambda: clock["now"], sleep_fn=lambda _s: None, runner_fn=_runner)
            r1 = e1.sync_connector("mock-xhs")
            self.assertEqual(r1["details_enriched"], 0)
            self.assertEqual(r1["details_pending"], 1)
            self.assertEqual(len(detail_calls), calls_before)
            self.assertEqual(storage.get_sync_rate_limit("mock-xhs")["daily_count"], 1)

            # Day 2 with fresh engine & list returning fresh tokens -> pending item recovers & enriches cleanly!
            clock["now"] += timedelta(days=1)
            list_mode["day"] = 2
            list_mode["empty"] = False
            e2 = new_engine(storage, connectors_dir=conn_dir, home=root, now_fn=lambda: clock["now"], local_now_fn=lambda: clock["now"], sleep_fn=lambda _s: None, runner_fn=_runner)
            r2 = e2.sync_connector("mock-xhs")
            self.assertEqual((r2["added"], r2["details_enriched"], r2["details_pending"]), (0, 1, 0))
            self.assertEqual(detail_calls[-1], "day2-tok-11")
            self.assertNotIn(b"day2-tok-", storage.config.db_path.read_bytes())

    def test_r2_p1_3_stop_barrier_zero_writes_and_server_timeout_flag(self) -> None:
        import threading
        import time as _time

        def _db_snapshot(store: Storage) -> dict[str, list[tuple]]:
            snap: dict[str, list[tuple]] = {}
            with store.connect() as conn:
                tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'items_fts%' ORDER BY name").fetchall()]
                for tb in tables:
                    snap[tb] = conn.execute(f"SELECT * FROM {tb}").fetchall()
            return snap

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            _install_mock_connector(conn_dir, "mock-stop", platform="douyin", capabilities=["health", "auth", "list_favorites"], auth_mode="qr")

            # Case 1: auth_poll blocked right before bind_sync_owner -> stop() waits cleanly until finished; zero writes after stop() == True.
            s1 = Storage(AppConfig(root / "stop-auth"))
            e1 = SyncEngine(s1, connectors_dir=conn_dir, home=root, runner_fn=lambda *a, **kw: {"ready": True, "account_id": "A"})
            entered = threading.Event()
            release = threading.Event()
            orig_bind = s1.bind_sync_owner

            def _slow_bind(*args, **kwargs):
                entered.set()
                release.wait(3.0)
                return orig_bind(*args, **kwargs)

            thread_errors: list[BaseException] = []

            def _run_auth_poll() -> None:
                try:
                    e1.auth_poll("mock-stop")
                except BaseException as exc:
                    thread_errors.append(exc)

            with patch.object(s1, "bind_sync_owner", side_effect=_slow_bind):
                th = threading.Thread(target=_run_auth_poll)
                th.start()
                self.assertTrue(entered.wait(2.0))
                self.assertFalse(e1.stop(timeout=0.1))
                release.set()
                self.assertTrue(e1.stop(timeout=2.0))
                th.join(timeout=2.0)
            self.assertEqual(len(thread_errors), 1)
            self.assertIsInstance(thread_errors[0], SyncGuardError)
            self.assertEqual(thread_errors[0].code, "CANCELLED")
            snap_at_stop = _db_snapshot(s1)
            _time.sleep(0.05)
            self.assertEqual(_db_snapshot(s1), snap_at_stop)
            self.assertIsNone(s1.get_sync_owner("mock-stop"))

            # Case 2: Cold stop rejects new sync without creating an 'idle' row.
            s2 = Storage(AppConfig(root / "stop-cold"))
            e2 = SyncEngine(s2, connectors_dir=conn_dir, home=root, runner_fn=lambda *a, **kw: {"account_id": "A", "items": []})
            self.assertTrue(e2.stop())
            with self.assertRaises(SyncGuardError) as cex:
                e2.sync_connector("mock-stop")
            self.assertEqual(cex.exception.code, "CANCELLED")
            self.assertIsNone(s2.get_sync_source("mock-stop"))

            # Case 3: Blocked runner -> stop(timeout=0.1) returns False, and post-stop release writes nothing.
            s3 = Storage(AppConfig(root / "stop-runner"))
            started3 = threading.Event()
            release3 = threading.Event()

            def _blocked(*_a, **_kw):
                started3.set()
                release3.wait(5.0)
                return {"account_id": "A", "items": [{"work_key": "late", "url": "https://example.org/late", "collected_at": 1797720000}]}

            e3 = SyncEngine(s3, connectors_dir=conn_dir, home=root, runner_fn=_blocked)
            e3.update_connector_config("mock-stop", {"enabled": True, "automatic": True})
            th3 = threading.Thread(target=lambda: self._swallow_sync(e3, "mock-stop"))
            th3.start()
            self.assertTrue(started3.wait(2.0))
            self.assertFalse(e3.stop(timeout=0.1))
            snap3 = _db_snapshot(s3)
            release3.set()
            th3.join(timeout=3.0)
            self.assertEqual(_db_snapshot(s3), snap3)
            self.assertEqual(s3.count_items(), 0)
            self.assertEqual(s3.get_sync_source("mock-stop")["last_status"], "idle")

            # Case 4: server_close records sync_stop_clean=False when engine.stop() times out.
            srv = create_server(s2, host="127.0.0.1", port=0, sync_engine=e2)
            with patch.object(e2, "stop", return_value=False):
                stderr_buf = io.StringIO()
                with patch.object(sys, "stderr", stderr_buf):
                    srv.server_close()
            self.assertFalse(srv.sync_stop_clean)

    @staticmethod
    def _swallow_sync(engine: SyncEngine, cid: str) -> None:
        try:
            engine.sync_connector(cid)
        except Exception:
            pass

    def test_r2_p1_4_first_hit_rate_limited_pauses_automatic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            _install_mock_connector(conn_dir, "mock-rl", platform="xiaohongshu", capabilities=["health", "auth", "list_favorites"], auth_mode="qr")
            storage = Storage(AppConfig(root / "rl-lib"))
            engine = SyncEngine(
                storage,
                connectors_dir=conn_dir,
                home=root,
                sleep_fn=lambda _s: None,
                runner_fn=lambda *a, **kw: (_ for _ in ()).throw(ConnectorExecutionError("RATE_LIMITED", "HTTP 429")),
            )
            engine.update_connector_config("mock-rl", {"enabled": True, "automatic": True})
            with self.assertRaises(ConnectorExecutionError) as ex:
                engine.sync_connector("mock-rl")
            self.assertEqual(ex.exception.code, "RATE_LIMITED")
            src = storage.get_sync_source("mock-rl")
            self.assertFalse(src["automatic"])
            self.assertEqual(src["last_status"], "paused")

    def test_r2_p1_5_json_multikey_cookie_and_stderr_redaction(self) -> None:
        from favbrain.security import redact_error

        samples = [
            'Cookie: a=FAKE1; b=FAKE2\n cont=FAKE2B',
            'xsec_token=FAKE3',
            '{"Cookie":"a=FAKE4; b=FAKE5","xsec_token":"FAKE6"}',
            '{\\"Cookie\\":\\"a=FAKE7; b=FAKE8\\"}',
            "{'Set-Cookie': 'a=FAKE9; b=FAKE10'}",
            '{"Set-Cookie": ["a=FAKE11", "b=FAKE12"]}',
        ]
        for raw in samples:
            out = redact_error(raw)
            for idx in range(1, 13):
                self.assertNotIn(f"FAKE{idx}", out, msg=f"Leaked FAKE{idx} in {out!r} from {raw!r}")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            cdir = _install_mock_connector(conn_dir, "fake-cookie", platform="douyin")
            proof = '{"Cookie":"a=FAKE4; b=FAKE5","xsec_token":"FAKE6"}'
            (cdir / "connector.py").write_text(
                f"import sys, json; sys.stdin.readline(); print(json.dumps({{'ok': False, 'error': {{'code': 'TEMP_FAIL', 'message': {proof!r}}}}}))\n",
                encoding="utf-8",
            )
            storage = Storage(AppConfig(root / "cookie-lib"))
            engine = SyncEngine(storage, connectors_dir=conn_dir, home=root, runner_fn=run_connector_action, sleep_fn=lambda _s: None)
            with self.assertRaises(ConnectorExecutionError) as ex:
                engine.sync_connector("fake-cookie")
            for leak in ("FAKE4", "FAKE5", "FAKE6"):
                self.assertNotIn(leak, ex.exception.message)
                self.assertNotIn(leak, storage.get_sync_source("fake-cookie")["last_message"])
                self.assertNotIn(leak, json.dumps(engine.get_status()))

            # Nonzero exit with Cookie in stderr MUST NOT leak stderr.
            (cdir / "connector.py").write_text(
                'import sys; sys.stdin.readline(); sys.stderr.write("Cookie: a=STDERRSECRET1; b=STDERRSECRET2\\n"); sys.exit(2)\n',
                encoding="utf-8",
            )
            with self.assertRaises(ConnectorExecutionError) as ex2:
                engine.sync_connector("fake-cookie")
            self.assertNotIn("STDERRSECRET1", ex2.exception.message)
            self.assertNotIn("STDERRSECRET2", ex2.exception.message)

    def test_r2_p2_true_multiprocess_quota_race(self) -> None:
        import sqlite3
        import subprocess

        repo_root = str(Path(__file__).resolve().parents[1])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            lib1 = root / "mp-lib-1"
            lib2 = root / "mp-lib-2"
            cdir = _install_mock_connector(
                conn_dir,
                "mp-quota",
                platform="xiaohongshu",
                rate_limit={
                    "min_interval_sec": 0.0,
                    "max_interval_sec": 0.0,
                    "action_cooldown_sec": 0.0,
                    "daily_quota": 12,
                    "max_consecutive_errors": 3,
                    "pause_minutes": 30,
                    "default_poll_interval_sec": 300,
                },
                state={"account_id": "mp-xhs-1", "pages_recent": {"first": {"items": [], "has_more": False}}},
            )
            # Replace connector with atomic counter + short sleep simulating network I/O.
            counter_file = root / "calls.txt"
            (cdir / "connector.py").write_text(
                textwrap.dedent(
                    f"""\
                    import json, sys, time
                    from pathlib import Path
                    req = json.loads(sys.stdin.readline())
                    with Path({str(counter_file)!r}).open("a", encoding="utf-8") as fh:
                        fh.write("1\\n")
                    time.sleep(0.2)
                    print(json.dumps({{"ok": True, "data": {{"account_id": "mp-xhs-1", "items": [], "has_more": False}}}}))
                    """
                ),
                encoding="utf-8",
            )
            fixed_utc = datetime(2026, 12, 20, 4, 0, 0, tzinfo=timezone.utc)
            fixed_loc = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            s1 = Storage(AppConfig(lib1))
            e1 = SyncEngine(s1, connectors_dir=conn_dir, home=root, now_fn=lambda: fixed_utc, local_now_fn=lambda: fixed_loc, sleep_fn=lambda _s: None)
            for _ in range(11):
                e1.sync_connector("mp-quota")
            self.assertEqual(len(counter_file.read_text(encoding="utf-8").splitlines()), 11)

            worker_code = textwrap.dedent(
                """\
                import sys
                from datetime import datetime, timezone, timedelta
                from pathlib import Path
                from favbrain.config import AppConfig
                from favbrain.storage import Storage
                from favbrain.sync_engine import SyncEngine, SyncGuardError
                lib, conn, home = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
                u = datetime(2026, 12, 20, 4, 0, 0, tzinfo=timezone.utc)
                l = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone(timedelta(hours=8)))
                e = SyncEngine(Storage(AppConfig(lib)), connectors_dir=conn, home=home, now_fn=lambda: u, local_now_fn=lambda: l, sleep_fn=lambda _s: None)
                try:
                    e.sync_connector("mp-quota")
                    print("ok")
                except SyncGuardError as exc:
                    print(exc.code)
                """
            )
            env = {**os.environ, "PYTHONPATH": repo_root, "PYTHONDONTWRITEBYTECODE": "1"}
            p1 = subprocess.Popen([sys.executable, "-c", worker_code, str(lib1), str(conn_dir), str(root)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
            p2 = subprocess.Popen([sys.executable, "-c", worker_code, str(lib2), str(conn_dir), str(root)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
            # Confirm SQLite stays writable during simulated network I/O (cross-process lock is outside SQLite!).
            db_conn = sqlite3.connect(str(s1.config.db_path), timeout=2.0)
            try:
                db_conn.execute("BEGIN IMMEDIATE")
                db_conn.rollback()
            finally:
                db_conn.close()
            out1, err1 = p1.communicate(timeout=15)
            out2, err2 = p2.communicate(timeout=15)
            self.assertEqual(p1.returncode, 0, err1)
            self.assertEqual(p2.returncode, 0, err2)
            self.assertEqual(sorted([out1.strip(), out2.strip()]), ["daily_quota_exceeded", "ok"])
            self.assertEqual(len(counter_file.read_text(encoding="utf-8").splitlines()), 12)

    def test_r4_real_subprocess_connector_account_errors_over_http(self) -> None:
        from http.client import HTTPConnection
        import threading
        from favbrain.server import create_server
        from favbrain.sync_engine import hash_owner

        def _http_post(port: int, path: str, body: dict) -> tuple[int, dict]:
            conn = HTTPConnection("127.0.0.1", port, timeout=10)
            try:
                conn.request(
                    "POST",
                    path,
                    json.dumps(body),
                    {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"},
                )
                resp = conn.getresponse()
                return resp.status, json.loads(resp.read())
            finally:
                conn.close()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            conn_dir = root / "connectors"
            now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 20, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            ts = int(now.timestamp())

            cid = "mock-r4-subproc"
            cdir = conn_dir / cid
            cdir.mkdir(parents=True)
            (cdir / "manifest.json").write_text(
                json.dumps(
                    {
                        "protocol_version": 1,
                        "id": cid,
                        "name": "Mock R4 Subproc",
                        "platform": "xiaohongshu",
                        "version": "1.0.0",
                        "entrypoint": "connector.py",
                        "interpreter": "python3",
                        "read_only": True,
                        "capabilities": ["health", "auth", "list_favorites", "fetch_detail"],
                        "auth_mode": "qr",
                        "requires_consent_ack": True,
                        "consent_label": "test",
                        "rate_limit": {"min_interval_sec": 0.0, "max_interval_sec": 0.0, "daily_quota": 50, "max_consecutive_errors": 3, "pause_minutes": 30},
                    }
                ),
                encoding="utf-8",
            )
            script = cdir / "connector.py"
            script.write_text(
                textwrap.dedent(
                    """\
                    import json, sys
                    req = json.loads(sys.stdin.readline())
                    action = req.get("action")
                    params = req.get("params") or {}
                    mode = (req.get("settings") or {}).get("mode") or "switch"
                    if action == "auth_poll":
                        print(json.dumps({"ok": True, "data": {"ready": True, "account_id": "acct-A"}}))
                    elif action == "list_favorites":
                        if mode == "unverified":
                            print(json.dumps({"ok": False, "error": {"code": "ACCOUNT_UNVERIFIED", "message": "Invalid account_id type", "retryable": False}}))
                        elif params.get("cursor"):
                            print(json.dumps({"ok": False, "error": {"code": "ACCOUNT_CHANGED", "message": "Account switched mid-request", "retryable": False}}))
                        else:
                            print(json.dumps({
                                "ok": True,
                                "data": {
                                    "account_id": "acct-A",
                                    "items": [{"work_key": "noteA1", "url": "https://example.org/noteA1", "title": "A1", "collected_at": 1762000000, "transcript_md": "A transcript"}],
                                    "has_more": True,
                                    "next_cursor": "p2",
                                },
                            }))
                    else:
                        print(json.dumps({"ok": False, "error": {"code": "UNKNOWN_ACTION", "message": action, "retryable": False}}))
                    """
                ),
                encoding="utf-8",
            )
            os.chmod(script, 0o700)

            # Case 1: ACCOUNT_CHANGED from real subprocess (unbound & pre-bound A).
            for label, prebind in (("unbound", False), ("bound-a", True)):
                with self.subTest(case=label):
                    storage = Storage(AppConfig(root / f"lib-{label}"))
                    clock = [now]
                    local_clock = [local_now]
                    engine = SyncEngine(
                        storage,
                        connectors_dir=conn_dir,
                        home=root,
                        now_fn=lambda: clock[0],
                        local_now_fn=lambda: local_clock[0],
                        sleep_fn=lambda s: (
                            clock.__setitem__(0, clock[0] + timedelta(seconds=s)),
                            local_clock.__setitem__(0, local_clock[0] + timedelta(seconds=s)),
                        ),
                        jitter_fn=lambda a, b: 0.0,
                    )
                    engine.set_sync_window({"enabled": True, "start_minute": 0, "end_minute": 1439})
                    engine.update_connector_config(cid, {"consent_acked": True, "enabled": True, "automatic": True})
                    if prebind:
                        self.assertTrue(engine.auth_poll(cid)["owner_bound"])
                    gen_before = storage.get_binding_generation(cid)
                    expected_owner = hash_owner(cid, "acct-A") if prebind else ""

                    srv = create_server(storage, host="127.0.0.1", port=0, sync_engine=engine)
                    th = threading.Thread(target=srv.serve_forever, daemon=True)
                    th.start()
                    try:
                        c1, r1 = _http_post(srv.server_port, f"/api/sync/connectors/{cid}/history/preview", {"max_pages": 1})
                        self.assertEqual(c1, 200, r1)
                        tok = r1["preview_token"]
                        c2, r2 = _http_post(srv.server_port, f"/api/sync/connectors/{cid}/history/preview", {"max_pages": 1, "prev_preview_token": tok})
                        self.assertEqual(c2, 409, r2)
                        self.assertEqual(r2["code"], "account_changed")
                        self.assertEqual(storage.get_binding_generation(cid), gen_before + 1)
                        src = storage.get_sync_source(cid)
                        self.assertFalse(src["automatic"])
                        self.assertEqual(src["last_status"], "account_changed")
                        self.assertEqual((storage.get_sync_owner(cid) or {}).get("owner_digest") or "", expected_owner)

                        c3, r3 = _http_post(srv.server_port, f"/api/sync/connectors/{cid}/history/confirm", {"preview_token": tok, "selected_keys": ["noteA1"]})
                        self.assertEqual(c3, 409, r3)
                        self.assertEqual(r3["code"], "account_changed")
                        self.assertEqual(storage.count_items(), 0)
                        with storage.connect() as conn:
                            self.assertEqual(conn.execute("SELECT COUNT(*) FROM item_transcripts").fetchone()[0], 0)
                    finally:
                        srv.shutdown()
                        srv.server_close()
                        th.join(timeout=3.0)

            # Case 2: ACCOUNT_UNVERIFIED from real subprocess via HTTP /sync.
            (cdir / "manifest.json").write_text(
                json.dumps(
                    {
                        "protocol_version": 1,
                        "id": cid,
                        "name": "Mock R4 Subproc",
                        "platform": "xiaohongshu",
                        "version": "1.0.0",
                        "entrypoint": "connector.py",
                        "interpreter": "python3",
                        "read_only": True,
                        "capabilities": ["health", "auth", "list_favorites", "fetch_detail"],
                        "auth_mode": "qr",
                        "requires_consent_ack": True,
                        "consent_label": "test",
                        "settings_schema": [{"key": "mode", "label": "mode", "type": "string", "default": "unverified"}],
                        "rate_limit": {"min_interval_sec": 0.0, "max_interval_sec": 0.0, "daily_quota": 50, "max_consecutive_errors": 3, "pause_minutes": 30},
                    }
                ),
                encoding="utf-8",
            )
            st2 = Storage(AppConfig(root / "lib-unverified"))
            eng2 = SyncEngine(
                st2,
                connectors_dir=conn_dir,
                home=root,
                now_fn=lambda: now,
                local_now_fn=lambda: local_now,
                sleep_fn=lambda _s: None,
                jitter_fn=lambda a, b: 0.0,
            )
            eng2.set_sync_window({"enabled": True, "start_minute": 0, "end_minute": 1439})
            eng2.update_connector_config(cid, {"consent_acked": True, "enabled": True, "automatic": True, "settings": {"mode": "unverified"}})
            srv2 = create_server(st2, host="127.0.0.1", port=0, sync_engine=eng2)
            th2 = threading.Thread(target=srv2.serve_forever, daemon=True)
            th2.start()
            try:
                cs, rs = _http_post(srv2.server_port, f"/api/sync/connectors/{cid}/sync", {})
                self.assertEqual(cs, 409, rs)
                self.assertEqual(rs["code"], "account_unverified")
                src2 = st2.get_sync_source(cid)
                self.assertFalse(src2["automatic"])
                self.assertEqual(src2["last_status"], "account_unverified")
            finally:
                srv2.shutdown()
                srv2.server_close()
                th2.join(timeout=3.0)

    def test_ordered_dateless_favorites_recovery_100_cap_and_incremental(self) -> None:
        from favbrain.connectors import DATA_ACTION_TIMEOUT_SEC, MAX_TIMEOUT_SEC
        from favbrain.sync_engine import hash_owner

        self.assertGreaterEqual(DATA_ACTION_TIMEOUT_SEC, 90.0)
        self.assertGreaterEqual(MAX_TIMEOUT_SEC, DATA_ACTION_TIMEOUT_SEC)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            lib_dir = root / "dateless-lib"
            conn_dir = root / "connectors"
            now = datetime(2026, 12, 20, 15, 30, 0, tzinfo=timezone.utc)
            local_now = datetime(2026, 12, 20, 23, 30, 0, tzinfo=timezone(timedelta(hours=8)))

            # Build 162 ordered favorites without per-item collected_at (matching real Douyin API).
            all_162 = [
                {
                    "work_key": f"douyin:{7500000000 + i}",
                    "url": f"https://www.douyin.com/video/{7500000000 + i}",
                    "platform": "douyin",
                    "title": f"收藏视频 #{i}",
                    "author": f"作者{i}",
                }
                for i in range(162)
            ]
            # Inject 1 explicit future collected_at that MUST still be skipped.
            all_162.insert(
                5,
                {
                    "work_key": "douyin:9999999999",
                    "url": "https://www.douyin.com/video/9999999999",
                    "platform": "douyin",
                    "title": "异常未来时间",
                    "collected_at": int(now.timestamp()) + 86400,
                },
            )
            pages = {}
            chunk = 30
            for idx in range(0, len(all_162), chunk):
                key = "first" if idx == 0 else f"c{idx}"
                nxt = f"c{idx + chunk}" if idx + chunk < len(all_162) else None
                pages[key] = {
                    "items": all_162[idx : idx + chunk],
                    "has_more": nxt is not None,
                    "next_cursor": nxt,
                    "collected_at_supported": False,
                    "list_order": "collected_desc",
                }

            _install_mock_connector(
                conn_dir,
                "mock-dy-dateless",
                platform="douyin",
                state={"account_id": "dy-owner-162", "pages": pages},
            )

            storage = Storage(AppConfig(lib_dir))
            # Simulate the pre-fix state: initialized=1 in sync_account_heads, initial_added=0, items=0.
            owner_digest = hash_owner("mock-dy-dateless", "dy-owner-162")
            storage.bind_sync_owner("mock-dy-dateless", owner_digest)
            storage.commit_sync_batch(
                connector_id="mock-dy-dateless",
                platform="douyin",
                items=[],
                is_initial=True,
                owner_digest=owner_digest,
                require_owner=True,
                newest_key="",
                newest_us=int(now.timestamp() * 1_000_000),
                update_head=True,
                status="ok",
                message="增量检查完成；162 条缺有效收藏时间已暂缓",
            )
            self.assertEqual(storage.count_items_by_connector("mock-dy-dateless"), 0)
            self.assertTrue(storage.get_sync_head("mock-dy-dateless")["initialized"])

            engine = SyncEngine(
                storage,
                connectors_dir=conn_dir,
                home=root,
                now_fn=lambda: now,
                local_now_fn=lambda: local_now,
                sleep_fn=lambda _s: None,
                jitter_fn=lambda a, b: 0.0,
            )

            # Should auto-recover into initial mode and import top 100 items (skipping the 1 explicit future item).
            res1 = engine.sync_connector("mock-dy-dateless")
            self.assertEqual(res1["mode"], "initial")
            self.assertEqual(res1["added"], 100)
            self.assertEqual(res1["missing_time"], 1)
            self.assertTrue(res1["capped"])
            self.assertEqual(storage.count_items_by_connector("mock-dy-dateless"), 100)
            self.assertFalse(storage.item_exists_by_canonical_url("https://www.douyin.com/video/9999999999"))
            newest_items = storage.list_items(limit=3, sort="newest")
            self.assertEqual(newest_items[0]["title"], "收藏视频 #0")
            self.assertEqual(newest_items[1]["title"], "收藏视频 #1")

            # Incremental sync with 2 brand-new favorites prepended at head.
            inc_page = [
                {"work_key": "douyin:8800000002", "url": "https://www.douyin.com/video/8800000002", "platform": "douyin", "title": "新收藏 B"},
                {"work_key": "douyin:8800000001", "url": "https://www.douyin.com/video/8800000001", "platform": "douyin", "title": "新收藏 A"},
                *all_162[:5],
            ]
            state_file = conn_dir / "mock-dy-dateless" / "mock_state.json"
            st_obj = json.loads(state_file.read_text(encoding="utf-8"))
            st_obj["pages"] = {
                "first": {
                    "items": inc_page,
                    "has_more": True,
                    "next_cursor": "should-not-fetch",
                    "collected_at_supported": False,
                    "list_order": "collected_desc",
                }
            }
            state_file.write_text(json.dumps(st_obj, ensure_ascii=False), encoding="utf-8")

            res2 = engine.sync_connector("mock-dy-dateless")
            self.assertEqual(res2["mode"], "incremental")
            self.assertEqual(res2["added"], 2)
            self.assertTrue(storage.item_exists_by_canonical_url("https://www.douyin.com/video/8800000002"))
            self.assertTrue(storage.item_exists_by_canonical_url("https://www.douyin.com/video/8800000001"))

    def test_unsupported_detail_and_empty_detail_dequeue_without_circuit_breaker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data_dir = root / "data"
            conn_dir = root / "connectors"
            data_dir.mkdir(parents=True)
            conn_dir.mkdir(parents=True)
            storage = Storage(AppConfig(data_dir=data_dir))
            cdir = conn_dir / "mock-empty-detail"
            cdir.mkdir(parents=True)
            manifest = {
                "protocol_version": 1,
                "id": "mock-empty-detail",
                "name": "Mock Empty Detail",
                "platform": "douyin",
                "entrypoint": "run.py",
                "read_only": True,
                "capabilities": ["health", "auth", "list_favorites", "fetch_detail"],
                "requires_consent_ack": False,
                "rate_limit": {
                    "min_interval_sec": 0.0,
                    "max_interval_sec": 0.0,
                    "action_cooldown_sec": 0.0,
                    "daily_quota": 50,
                    "max_consecutive_errors": 3,
                    "pause_minutes": 30,
                    "default_poll_interval_sec": 300,
                },
            }
            (cdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            run_py = cdir / "run.py"
            run_py.write_text("#!/usr/bin/env python3\nimport sys; sys.exit(0)\n", encoding="utf-8")
            os.chmod(run_py, 0o755)

            owner = "owner-empty-1"
            storage.upsert_sync_source("mock-empty-detail", platform="douyin", enabled=True, automatic=False)
            calls: list[str] = []

            def fake_runner(_spec: Any, action: str, params: dict[str, Any], _settings: dict[str, Any], **_kw: Any) -> dict[str, Any]:
                calls.append(action)
                if action == "auth_poll":
                    return {"ready": True, "account_id": owner}
                if action == "list_favorites":
                    return {"items": [], "has_more": False, "account_id": owner}
                if action == "fetch_detail":
                    if params.get("work_key") == "douyin:9001":
                        return {"unsupported_detail": True, "account_id": owner}
                    return {"account_id": owner}
                return {}

            engine = SyncEngine(
                storage,
                connectors_dir=conn_dir,
                home=root,
                runner_fn=fake_runner,
                sleep_fn=lambda _s: None,
                jitter_fn=lambda _a, _b: 0.0,
            )
            engine.auth_poll("mock-empty-detail")
            owner_digest = storage.get_sync_owner("mock-empty-detail")["owner_digest"]

            # Seed 20 pending detail items (1 returning unsupported_detail=True should clear queue without errors).
            for i in range(20):
                item, _ = storage.insert_synced_item(
                    {
                        "url": f"https://www.douyin.com/video/{9001 + i}",
                        "canonical_url": f"https://www.douyin.com/video/{9001 + i}",
                        "platform": "douyin",
                        "title": f"待补视频 {i}",
                        "raw_text": "已有文案",
                        "source_meta": {"connector_id": "mock-empty-detail", "work_key": f"douyin:{9001 + i}"},
                    }
                )
                with storage.connect() as conn:
                    conn.execute(
                        "INSERT OR IGNORE INTO sync_pending_details (item_id, connector_id, owner_digest, work_key, url, attempts, last_error, requires_token, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 0, '', 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                        (item["id"], "mock-empty-detail", owner_digest, f"douyin:{9001 + i}", item["url"]),
                    )

            res = engine.sync_connector("mock-empty-detail")
            self.assertEqual(res["connector_id"], "mock-empty-detail")
            self.assertEqual(storage.get_sync_source("mock-empty-detail")["last_status"], "ok")
            rl = storage.get_sync_rate_limit("mock-empty-detail")
            self.assertEqual(rl["consecutive_errors"], 0)
            self.assertEqual(rl["paused_until_ms"], 0)
            self.assertEqual(storage.count_pending_details("mock-empty-detail", owner_digest), 0)
            # Only 1 fetch_detail call was needed before clearing unsupported_detail queue.
            self.assertEqual(calls.count("fetch_detail"), 1)

            # Also verify DETAIL_EMPTY through real connector subprocess validator does NOT trip circuit breaker.
            from favbrain.connectors import _validate_action_payload

            _validate_action_payload("fetch_detail", {"unsupported_detail": True, "account_id": owner}, "mock-empty-detail")
            empty_calls = 0

            def empty_runner(_spec: Any, action: str, _params: dict[str, Any], _settings: dict[str, Any], **_kw: Any) -> dict[str, Any]:
                nonlocal empty_calls
                if action == "list_favorites":
                    return {"items": [], "has_more": False, "account_id": owner}
                if action == "fetch_detail":
                    empty_calls += 1
                    raise ConnectorExecutionError("DETAIL_EMPTY", "no usable detail fields")
                return {}

            engine2 = SyncEngine(
                storage,
                connectors_dir=conn_dir,
                home=root,
                runner_fn=empty_runner,
                sleep_fn=lambda _s: None,
                jitter_fn=lambda _a, _b: 0.0,
            )
            for i in range(10):
                item, _ = storage.insert_synced_item(
                    {
                        "url": f"https://www.douyin.com/video/{9501 + i}",
                        "canonical_url": f"https://www.douyin.com/video/{9501 + i}",
                        "platform": "douyin",
                        "title": f"空详情视频 {i}",
                        "raw_text": "已有文案",
                        "source_meta": {"connector_id": "mock-empty-detail", "work_key": f"douyin:{9501 + i}"},
                    }
                )
                with storage.connect() as conn:
                    conn.execute(
                        "INSERT OR IGNORE INTO sync_pending_details (item_id, connector_id, owner_digest, work_key, url, attempts, last_error, requires_token, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 0, '', 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                        (item["id"], "mock-empty-detail", owner_digest, f"douyin:{9501 + i}", item["url"]),
                    )
            engine2.sync_connector("mock-empty-detail")
            rl2 = storage.get_sync_rate_limit("mock-empty-detail")
            self.assertEqual(rl2["consecutive_errors"], 0)
            self.assertEqual(rl2["paused_until_ms"], 0)
            self.assertEqual(storage.count_pending_details("mock-empty-detail", owner_digest), 0)
            self.assertEqual(empty_calls, 3)


if __name__ == "__main__":
    unittest.main()
