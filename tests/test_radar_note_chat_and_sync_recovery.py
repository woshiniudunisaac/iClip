"""Unit and integration tests for direct viral radar notes/AI chat (Item 518) and sync auth auto-unfreeze + single-writer locks (Item 513).

Domain: Viral Radar Direct Interaction, Chat Inheritance, Sync Auto-Recovery & Cross-Process Locking
IO: Isolated temporary SQLite DBs, loopback HTTP servers, mock connectors, and subprocess lock checks.
Docs: docs/开发文档.md (D-09), docs/产品文档.md (F-04/F-05/F-06/F-09).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.parse
import urllib.request

from favbrain.ai_cli import update_ai_config
from favbrain.ai_engine import structure_item_with_cli, teardown_item_with_cli
from favbrain.config import AppConfig
from favbrain.item_chat import (
    append_radar_message_to_note,
    create_radar_session,
    get_radar_chats_payload,
    list_recent_chat_sessions,
    mcp_get_item_chat,
    mcp_list_item_chats,
    send_radar_chat_message,
)
from favbrain.radar import (
    clip_radar_video_to_favorites,
    get_radar_video_detail,
    import_radar_payload,
    update_radar_video_note,
)
from favbrain.server import create_server
from favbrain.storage import Storage
from favbrain.sync_engine import (
    SyncEngine,
    SyncGuardError,
    _try_cross_process_lock,
    hash_owner,
)
from favbrain.transcribe import transcribe_radar_video
from favbrain.connectors import ConnectorExecutionError


def _http_req(
    url: str,
    *,
    method: str = "GET",
    payload: dict | None = None,
) -> tuple[int, dict]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return int(resp.status), json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return int(exc.code), json.loads(exc.read().decode("utf-8"))


def _install_mock_auth_connector(conn_dir: Path, cid: str = "douyin-open-cli", platform: str = "douyin") -> Path:
    cdir = conn_dir / cid
    cdir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "protocol_version": 1,
        "id": cid,
        "name": "Mock Douyin Auth",
        "version": "1.0.0",
        "platform": platform,
        "description": "Mock Douyin auth connector for tests",
        "read_only": True,
        "entrypoint": "connector.py",
        "interpreter": "python3",
        "args": [],
        "capabilities": ["health", "auth", "list_favorites"],
        "auth_mode": "cli",
        "requires_consent_ack": True,
        "rate_limit": {
            "min_interval_sec": 0.01,
            "max_interval_sec": 0.01,
            "action_cooldown_sec": 0.0,
            "daily_quota": 50,
            "max_consecutive_errors": 3,
            "pause_minutes": 30,
            "default_poll_interval_sec": 900,
        },
        "settings_schema": [],
    }
    (cdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    (cdir / "connector.py").write_text("import json, sys; sys.stdin.readline(); print(json.dumps({'ok': True, 'data': {}}))\n", encoding="utf-8")
    return cdir


def _make_fake_cli_script(root: Path, reply_prefix: str = "SYNTH_REPLY") -> Path:
    script = root / "fake_ai_cli.py"
    script.write_text(
        f"""#!/usr/bin/env python3
import sys
prompt = sys.stdin.read()
sys.stdout.write("{reply_prefix}::len=" + str(len(prompt)) + "\\n- Action 1: Check hook\\n- Action 2: Save note\\n")
""",
        encoding="utf-8",
    )
    os.chmod(script, 0o755)
    return script


class RadarDirectNoteAndChatTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.storage = Storage(AppConfig(self.root / "lib"))
        self.cli_bin = _make_fake_cli_script(self.root, "RADAR_AI_OK")
        update_ai_config(
            self.storage,
            {
                "enabled": True,
                "provider": "custom",
                "display_name": "SynthCLI",
                "command": sys.executable,
                "args": [str(self.cli_bin)],
                "use_stdin": True,
                "model": "synth-model",
                "timeout_sec": 30,
            },
        )
        import_radar_payload(
            self.storage,
            {
                "creators": [
                    {
                        "creator_key": "douyin:c_synth_1",
                        "platform": "douyin",
                        "nickname": "合成测试博主",
                        "current_fans": 120000,
                    }
                ],
                "videos": [
                    {
                        "video_key": "douyin:990011223344556677",
                        "creator_key": "douyin:c_synth_1",
                        "platform": "douyin",
                        "video_id": "990011223344556677",
                        "title": "未收藏爆款直接记笔记对话测试",
                        "desc": "这是合成简介，用来验证爆款作品直接记笔记与 AI 对话。",
                        "url": "https://www.douyin.com/video/990011223344556677",
                        "published_at": "2026-12-26",
                        "likes": 8800,
                        "collects": 3200,
                        "score_ratio": 4.2,
                        "is_viral": 1,
                    },
                    {
                        "video_key": "douyin:990011223344556688",
                        "creator_key": "douyin:c_synth_1",
                        "platform": "douyin",
                        "video_id": "990011223344556688",
                        "title": "已存在收藏合并测试",
                        "desc": "已有收藏条目的合并继承验证。",
                        "url": "https://www.douyin.com/video/990011223344556688",
                        "published_at": "2026-12-25",
                        "likes": 5100,
                        "is_viral": 1,
                    },
                ],
            },
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_legacy_not_null_chat_table_migrates_cleanly(self) -> None:
        legacy_dir = self.root / "legacy-lib"
        legacy_dir.mkdir(parents=True, exist_ok=True)
        # Initialize a clean DB first, then replace chat tables with legacy NOT NULL item_id schema
        Storage(AppConfig(legacy_dir))
        db_path = legacy_dir / "favbrain.sqlite3"
        conn = sqlite3.connect(str(db_path))
        conn.execute("PRAGMA foreign_keys=OFF;")
        conn.execute("DROP TABLE IF EXISTS item_chat_messages")
        conn.execute("DROP TABLE IF EXISTS item_chat_sessions")
        conn.execute(
            "INSERT INTO items (id, url, canonical_url, platform, title, created_at, updated_at) "
            "VALUES (1, 'https://example.org/a', 'https://example.org/a', 'web', 'Old Item', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        )
        conn.execute(
            """
            CREATE TABLE item_chat_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
                title TEXT NOT NULL DEFAULT '默认对话',
                model TEXT DEFAULT '',
                message_count INTEGER NOT NULL DEFAULT 0,
                last_message_preview TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE item_chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL REFERENCES item_chat_sessions(id) ON DELETE CASCADE,
                item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                model TEXT DEFAULT '',
                elapsed_ms INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'ok',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO item_chat_sessions (id, item_id, title, model, message_count, last_message_preview, created_at, updated_at) "
            "VALUES (7, 1, 'Legacy Session', 'm', 1, 'hi', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        )
        conn.execute(
            "INSERT INTO item_chat_messages (id, session_id, item_id, role, content, model, elapsed_ms, status, created_at) "
            "VALUES (9, 7, 1, 'user', 'Legacy hello', '', 0, 'ok', '2026-01-01T00:00:00Z')"
        )
        conn.commit()
        conn.close()

        migrated = Storage(AppConfig(legacy_dir))
        with migrated.connect() as c:
            s_info = {str(r["name"]): r for r in c.execute("PRAGMA table_info(item_chat_sessions)").fetchall()}
            m_info = {str(r["name"]): r for r in c.execute("PRAGMA table_info(item_chat_messages)").fetchall()}
            self.assertIn("radar_video_key", s_info)
            self.assertIn("radar_video_key", m_info)
            self.assertEqual(int(s_info["item_id"]["notnull"]), 0)
            self.assertEqual(int(m_info["item_id"]["notnull"]), 0)
            self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])
            row = c.execute("SELECT title FROM item_chat_sessions WHERE id=7").fetchone()
            self.assertEqual(row["title"], "Legacy Session")
            msg = c.execute("SELECT content FROM item_chat_messages WHERE id=9").fetchone()
            self.assertEqual(msg["content"], "Legacy hello")

    def test_unclipped_radar_note_chat_zero_pollution_and_inheritance(self) -> None:
        vk = "douyin:990011223344556677"
        self.assertEqual(self.storage.count_items(), 0)

        # 1. Direct note persistence + re-import protection
        saved_note = update_radar_video_note(self.storage, vk, "第一条爆款思考笔记")
        self.assertEqual(saved_note["personal_note"], "第一条爆款思考笔记")
        self.assertEqual(saved_note["reader_item"]["personal_note"], "第一条爆款思考笔记")
        self.assertEqual(self.storage.count_items(), 0)

        # Re-importing video must NOT clobber user_note
        import_radar_payload(
            self.storage,
            {
                "videos": [
                    {
                        "video_key": vk,
                        "creator_key": "douyin:c_synth_1",
                        "platform": "douyin",
                        "title": "未收藏爆款直接记笔记对话测试",
                        "desc": "更新后的简介",
                        "url": "https://www.douyin.com/video/990011223344556677",
                        "user_note": "外来旧笔记不应覆盖",
                    }
                ]
            },
        )
        detail = get_radar_video_detail(self.storage, vk)
        self.assertEqual(detail["reader_item"]["personal_note"], "第一条爆款思考笔记")
        self.assertEqual(self.storage.count_items(), 0)

        # 2. Direct AI chat + append-to-note + History Sessions + MCP read-only
        sess = create_radar_session(self.storage, vk, title="开场钩子拆解")
        sid = int(sess["id"])
        self.assertIsNone(sess["item_id"])
        self.assertEqual(sess["radar_video_key"], vk)

        turn = send_radar_chat_message(self.storage, vk, "前3秒怎么优化？", session_id=sid)
        self.assertTrue(turn["ok"])
        self.assertIn("RADAR_AI_OK", turn["assistant_message"]["content"])
        asst_id = int(turn["assistant_message"]["id"])

        appended = append_radar_message_to_note(self.storage, vk, asst_id)
        self.assertIn("第一条爆款思考笔记", appended["personal_note"])
        self.assertIn("RADAR_AI_OK", appended["personal_note"])

        # Still zero Favorites pollution!
        self.assertEqual(self.storage.count_items(), 0)
        self.assertEqual(self.storage.list_items(), [])
        ov = self.storage.get_overview()
        self.assertEqual(ov["total_items"], 0)
        self.assertEqual(ov["chat_sessions_count"], 1)

        recent = list_recent_chat_sessions(self.storage, limit=20)
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["target_kind"], "radar")
        self.assertEqual(recent[0]["radar_video_key"], vk)
        self.assertIsNone(recent[0]["item_id"])

        mcp_list = mcp_list_item_chats(self.storage, limit=10)
        self.assertEqual(mcp_list["data"]["count"], 1)
        mcp_det = mcp_get_item_chat(self.storage, sid, limit=20)
        self.assertEqual(mcp_det["meta"]["radar_video_key"], vk)
        self.assertIsNone(mcp_det["meta"]["item_id"])

        # 3. Direct retranscribe / structure / teardown without inserting into items
        long_tx = "# Transcript\n\n" + ("这是一段用于直接测试雷达作品转写落库的完整口播文稿内容。" * 10)
        tr_res = transcribe_radar_video(
            self.storage,
            vk,
            force=True,
            resolver_fn=lambda _p, _u: {"ok": True, "transcript_md": long_tx},
        )
        self.assertTrue(tr_res["ok"])
        st_res = structure_item_with_cli(self.storage, None, radar_video_key=vk, auto_transcribe=False)
        self.assertTrue(st_res["ok"])
        td_res = teardown_item_with_cli(self.storage, None, radar_video_key=vk)
        self.assertIn("RADAR_AI_OK", td_res["deconstruct_md"])
        self.assertEqual(self.storage.count_items(), 0)

        # 4. Seamless clip inheritance (same session_id, zero duplicate sessions, note preserved)
        clipped = clip_radar_video_to_favorites(self.storage, vk)
        self.assertTrue(clipped["ok"])
        self.assertTrue(clipped["created"])
        self.assertTrue(clipped["inherited_note"])
        self.assertEqual(clipped["migrated_chat_sessions"], 1)
        fav_id = int(clipped["favorite_item_id"])
        self.assertEqual(self.storage.count_items(), 1)
        self.assertIn("第一条爆款思考笔记", clipped["item"]["personal_note"])
        self.assertIn("RADAR_AI_OK", clipped["item"]["personal_note"])

        chat_after = get_radar_chats_payload(self.storage, vk)
        self.assertEqual(chat_after["item_id"], fav_id)
        self.assertEqual(len(chat_after["sessions"]), 1)
        self.assertEqual(int(chat_after["sessions"][0]["id"]), sid)
        self.assertEqual(len(chat_after["messages"]), 2)

        # Re-clip is idempotent (zero duplicate items or sessions)
        reclip = clip_radar_video_to_favorites(self.storage, vk)
        self.assertFalse(reclip["created"])
        self.assertEqual(reclip["favorite_item_id"], fav_id)
        self.assertEqual(reclip["migrated_chat_sessions"], 0)
        self.assertEqual(self.storage.count_items(), 1)

    def test_clip_merges_note_when_favorite_already_existed(self) -> None:
        vk = "douyin:990011223344556688"
        existing, _ = self.storage.upsert_item(
            url="https://www.douyin.com/video/990011223344556688",
            canonical_url="https://www.douyin.com/video/990011223344556688",
            platform="douyin",
            title="已存在收藏",
        )
        fav_id = int(existing["id"])
        self.storage.update_item_user_fields(fav_id, personal_note="收藏夹原笔记")
        with self.storage.connect() as conn:
            conn.execute(
                "UPDATE radar_videos SET user_note = ?, user_edited_fields_json = '[\"user_note\"]' WHERE video_key = ?",
                ("雷达补充笔记", vk),
            )
        # Insert an unlinked radar session directly to simulate pre-link state
        with self.storage.connect() as conn:
            conn.execute(
                "INSERT INTO item_chat_sessions (item_id, radar_video_key, title, model, message_count, last_message_preview, created_at, updated_at) "
                "VALUES (NULL, ?, 'Merge Session', 'm', 0, '', '2026-12-26T00:00:00Z', '2026-12-26T00:00:00Z')",
                (vk,),
            )
        res = clip_radar_video_to_favorites(self.storage, vk)
        self.assertFalse(res["created"])
        self.assertEqual(res["migrated_chat_sessions"], 1)
        merged_note = res["item"]["personal_note"]
        self.assertIn("收藏夹原笔记", merged_note)
        self.assertIn("雷达补充笔记", merged_note)

    def test_http_radar_routes_and_base_path_bridge(self) -> None:
        srv = create_server(self.storage, host="127.0.0.1", port=0, base_path="/iclip")
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            vk_enc = urllib.parse.quote("douyin:990011223344556677", safe="")
            st, body = _http_req(f"http://127.0.0.1:{port}/iclip/api/radar/videos/{vk_enc}", method="PATCH", payload={"personal_note": "手机桥接笔记"})
            self.assertEqual(st, 200)
            self.assertEqual(body["personal_note"], "手机桥接笔记")

            st_send, send_body = _http_req(
                f"http://127.0.0.1:{port}/iclip/api/radar/videos/{vk_enc}/chats/send",
                method="POST",
                payload={"message": "手机端测试提问"},
            )
            self.assertEqual(st_send, 200)
            self.assertTrue(send_body["ok"])
            self.assertIn("RADAR_AI_OK", send_body["assistant_message"]["content"])

            st_rec, rec_body = _http_req(f"http://127.0.0.1:{port}/iclip/api/chats/recent")
            self.assertEqual(st_rec, 200)
            self.assertEqual(rec_body["count"], 1)
            self.assertEqual(rec_body["sessions"][0]["radar_video_key"], "douyin:990011223344556677")

            st_items, items_body = _http_req(f"http://127.0.0.1:{port}/iclip/api/items")
            self.assertEqual(st_items, 200)
            self.assertEqual(items_body["items"], [])
        finally:
            srv.shutdown()
            srv.server_close()


class SyncAutoUnfreezeAndSingleWriterTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.conn_dir = self.root / "connectors"
        _install_mock_auth_connector(self.conn_dir, "douyin-open-cli", "douyin")
        self.storage = Storage(AppConfig(self.root / "sync-lib"))
        self.now_dt = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
        self.local_dt = datetime(2026, 12, 26, 20, 0, 0).astimezone()
        self.acct_id = "open_id_synth_owner_1"
        self.owner_digest = hash_owner("douyin-open-cli", self.acct_id)
        self.storage.upsert_sync_source(
            "douyin-open-cli",
            platform="douyin",
            enabled=True,
            automatic=True,
            consent_acked=True,
            poll_interval_sec=900,
            last_status="ok",
        )
        self.storage.bind_sync_owner("douyin-open-cli", self.owner_digest)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _make_engine(self, runner_fn) -> SyncEngine:
        def _advance_sleep(sec: float) -> None:
            delta = timedelta(seconds=max(0.0, float(sec)))
            self.now_dt += delta
            self.local_dt += delta

        return SyncEngine(
            self.storage,
            connectors_dir=self.conn_dir,
            home=self.root,
            now_fn=lambda: self.now_dt,
            local_now_fn=lambda: self.local_dt,
            sleep_fn=_advance_sleep,
            runner_fn=runner_fn,
        )

    def test_auth_paused_auto_unfreezes_when_valid_and_owner_matches(self) -> None:
        expires_at = (self.now_dt + timedelta(hours=5)).isoformat()
        state = {"auth_ok": False, "account_id": self.acct_id}

        def runner(_spec, action, _params, _settings, **_kw):
            if action == "list_favorites":
                if not state["auth_ok"]:
                    raise ConnectorExecutionError("AUTH_REQUIRED", "尚未登录或授权已失效，请本人扫码。")
                return {"items": [], "has_more": False, "account_id": state["account_id"]}
            if action == "health":
                return {
                    "available": True,
                    "logged_in": state["auth_ok"],
                    "account_id": state["account_id"] if state["auth_ok"] else "",
                    "expires_at": expires_at if state["auth_ok"] else "",
                    "credential_status": "valid" if state["auth_ok"] else "expired",
                    "message": "ok" if state["auth_ok"] else "expired",
                }
            return {}

        engine = self._make_engine(runner)
        engine.set_sync_window({"enabled": True, "start_minute": 540, "end_minute": 1320, "automatic_only": True})

        with self.assertRaises(ConnectorExecutionError):
            engine.sync_connector("douyin-open-cli")
        src_paused = self.storage.get_sync_source("douyin-open-cli")
        self.assertEqual(src_paused["last_status"], "paused")
        self.assertFalse(src_paused["automatic"])

        # While still expired, recovery stays paused and respects 5-min cooldown
        r1 = engine.try_recover_paused_auth("douyin-open-cli", force_probe=False)
        self.assertFalse(r1["recovered"])
        self.assertEqual(r1["reason"], "not_logged_in")
        r2 = engine.try_recover_paused_auth("douyin-open-cli", force_probe=False)
        self.assertEqual(r2["reason"], "probe_cooldown")

        # Token recovers with MATCHING owner_digest -> auto unfreeze & restore automatic=True
        state["auth_ok"] = True
        self.now_dt += timedelta(minutes=6)
        r3 = engine.try_recover_paused_auth("douyin-open-cli", force_probe=False)
        self.assertTrue(r3["recovered"])
        self.assertTrue(r3["automatic_restored"])
        src_ok = self.storage.get_sync_source("douyin-open-cli")
        self.assertEqual(src_ok["last_status"], "idle")
        self.assertTrue(src_ok["automatic"])
        status_payload = engine.get_status()
        dy_state = status_payload["connectors"][0]["state"]
        self.assertIsNotNone(dy_state["auth_expires_in_sec"])
        self.assertNotIn(self.acct_id, json.dumps(status_payload))

    def test_auth_paused_refuses_wrong_owner_and_risk_pause(self) -> None:
        # 1. Wrong owner_digest MUST stay blocked as account_changed
        def runner_wrong(_spec, action, _params, _settings, **_kw):
            if action == "health":
                return {"available": True, "logged_in": True, "account_id": "different_account_999", "message": "ok"}
            raise ConnectorExecutionError("AUTH_REQUIRED", "尚未登录或授权已失效，请本人扫码。")

        engine = self._make_engine(runner_wrong)
        with self.assertRaises(ConnectorExecutionError):
            engine.sync_connector("douyin-open-cli")
        rec = engine.try_recover_paused_auth("douyin-open-cli", force_probe=True)
        self.assertFalse(rec["recovered"])
        self.assertEqual(rec["reason"], "account_changed")
        self.assertEqual(self.storage.get_sync_source("douyin-open-cli")["last_status"], "account_changed")

        # 2. Risk-control pause MUST NOT auto-unfreeze even if health reports logged_in=True
        self.storage.upsert_sync_source("douyin-open-cli", platform="douyin", enabled=True, automatic=True, consent_acked=True, last_status="ok")
        self.storage.bind_sync_owner("douyin-open-cli", self.owner_digest)

        def runner_risk(_spec, action, _params, _settings, **_kw):
            if action == "list_favorites":
                raise ConnectorExecutionError("RATE_LIMITED", "触发频率限制，已暂停")
            return {"available": True, "logged_in": True, "account_id": self.acct_id, "message": "ok"}

        engine2 = self._make_engine(runner_risk)
        with self.assertRaises(ConnectorExecutionError):
            engine2.sync_connector("douyin-open-cli")
        rec_risk = engine2.try_recover_paused_auth("douyin-open-cli", force_probe=True)
        self.assertFalse(rec_risk["recovered"])
        self.assertEqual(rec_risk["reason"], "not_eligible")
        self.assertEqual(self.storage.get_sync_source("douyin-open-cli")["last_status"], "paused")

    def test_cross_process_single_writer_lock_blocks_duplicate_sync(self) -> None:
        engine_probe = self._make_engine(lambda *a, **kw: {"items": [], "has_more": False, "account_id": self.acct_id})
        lib_tag = engine_probe._library_lock_tag()
        lock_file = self.conn_dir / ".runtime" / f"sync-douyin-open-cli-{lib_tag}.lock"
        # Hold the lock from a separate OS subprocess to simulate GUI + mobile bridge coexistence
        holder = subprocess.Popen(
            [
                sys.executable,
                "-c",
                (
                    "import sys, time; from pathlib import Path; "
                    f"sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r}); "
                    "from favbrain.sync_engine import _try_cross_process_lock; "
                    f"p = Path({str(lock_file)!r}); "
                    "\nwith _try_cross_process_lock(p) as ok:\n"
                    "    assert ok\n"
                    "    print('LOCKED', flush=True)\n"
                    "    sys.stdin.readline()\n"
                ),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        try:
            ready = holder.stdout.readline().strip() if holder.stdout else ""
            self.assertEqual(ready, "LOCKED")
            calls = []
            engine = self._make_engine(lambda *a, **kw: (calls.append(a[1]), {"items": [], "has_more": False, "account_id": self.acct_id})[1])
            with self.assertRaises(SyncGuardError) as ex:
                engine.sync_connector("douyin-open-cli")
            self.assertEqual(ex.exception.code, "sync_in_progress")
            self.assertEqual(calls, [])
        finally:
            if holder.stdin:
                holder.stdin.write("release\n")
                holder.stdin.flush()
                holder.stdin.close()
            if holder.stdout:
                holder.stdout.close()
            holder.wait(timeout=5)

        # Once subprocess releases lock, sync succeeds cleanly!
        calls_after = []
        engine2 = self._make_engine(lambda *a, **kw: (calls_after.append(a[1]), {"items": [], "has_more": False, "account_id": self.acct_id})[1])
        res = engine2.sync_connector("douyin-open-cli")
        self.assertEqual(res["connector_id"], "douyin-open-cli")
        self.assertIn("list_favorites", calls_after)


if __name__ == "__main__":
    unittest.main()
