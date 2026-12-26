"""Offline tests for built-in 4-platform connectors, X 2026 endpoints, external mlx_whisper CLI,
and full-video transcript gating (Luo Zhenyu caption-vs-transcript regression).

IO: Isolated temp directories and mocked subprocesses/HTTP only. Zero real network, zero real cookies.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from favbrain.ai_engine import _extract_source_text
from favbrain.builtin_connectors import BUILTIN_CONNECTOR_IDS
from favbrain.builtin_connectors.github import connector as gh_conn
from favbrain.builtin_connectors.x import connector as x_conn
from favbrain.builtin_connectors.xiaohongshu import connector as xhs_conn
from favbrain.config import AppConfig
from favbrain.connectors import (
    default_connectors_dir,
    discover_connectors,
    run_connector_action,
)
from favbrain.storage import Storage
from favbrain.sync_engine import SyncEngine
from favbrain.transcribe import (
    detect_local_asr_backend,
    find_douyin_dtk_python,
    find_local_mlx_whisper_bin,
    needs_transcript_backfill,
    parse_item_source_meta,
    resolve_video_media_url,
    transcribe_audio_with_mlx_cli,
    transcribe_video_item,
)


class TestBuiltinConnectorsAndDiscovery(unittest.TestCase):
    def test_zero_external_dir_discovers_all_six_builtins(self) -> None:
        res = discover_connectors()
        by_id = res.by_id()
        self.assertEqual(set(by_id.keys()), set(BUILTIN_CONNECTOR_IDS))
        self.assertEqual(
            set(by_id.keys()),
            {
                "bilibili-public-cc",
                "douyin-open-cli",
                "github-stars",
                "x-bookmarks-ro",
                "xiaohongshu-mcp-ro",
                "youtube-playlist-ro",
            },
        )
        self.assertEqual(
            {s.platform for s in res.connectors},
            {"douyin", "xiaohongshu", "bilibili", "x", "github", "youtube"},
        )
        x_spec = by_id["x-bookmarks-ro"]
        self.assertEqual(x_spec.name, "X (Twitter) 点赞与书签")
        sync_field = next((f for f in x_spec.settings_schema if f.key == "sync_mode"), None)
        assert sync_field is not None
        self.assertEqual(sync_field.default, "both")
        self.assertEqual(sync_field.choices, ("both", "likes", "bookmarks"))
        gh_spec = by_id["github-stars"]
        self.assertEqual(gh_spec.name, "GitHub")
        self.assertEqual(gh_spec.auth_mode, "cli")
        self.assertEqual(gh_spec.rate_limit.min_interval_sec, 1.0)
        self.assertEqual(gh_spec.rate_limit.max_interval_sec, 2.0)
        self.assertEqual(gh_spec.rate_limit.daily_quota, 200)
        for spec in res.connectors:
            self.assertTrue(spec.builtin)
            self.assertTrue(spec.read_only)
            self.assertTrue(spec.to_public_dict()["builtin"])

    def test_sync_engine_with_default_missing_dir_auto_discovers_builtins(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            storage = Storage(AppConfig(data_dir=root / "lib"))
            missing_default = default_connectors_dir(home=root)
            self.assertFalse(missing_default.exists())
            engine = SyncEngine(storage, connectors_dir=missing_default, home=root)
            status = engine.get_status()
            ids = {c["id"] for c in status["connectors"]}
            self.assertEqual(ids, set(BUILTIN_CONNECTOR_IDS))
            self.assertEqual(status["discovery_errors"], [])
            # Runtime dir must stay outside BOTH the app bundle/source tree AND the library root dir
            # so strict validate_iclip_data_dir() never sees unmanaged subdirectories inside data_dir.
            rt = engine._runtime_dir(next(iter(engine._discover()[1].values())))
            assert rt is not None
            self.assertFalse(str(rt).startswith(str(storage.config.data_dir) + os.sep))
            self.assertEqual(rt.parent, storage.config.data_dir.parent)
            self.assertEqual(rt.name, f".{storage.config.data_dir.name}.sync_runtime")

    def test_explicit_empty_dir_stays_isolated_unless_include_builtins_true(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            ext_dir = root / "ext-connectors"
            ext_dir.mkdir()
            self.assertEqual(discover_connectors(ext_dir, home=root).connectors, [])
            merged = discover_connectors(ext_dir, home=root, include_builtins=True)
            self.assertEqual(len(merged.connectors), 6)

    def test_external_connector_overrides_builtin_with_same_id(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            ext_dir = root / "ext-connectors"
            override_dir = ext_dir / "bilibili-public-cc"
            override_dir.mkdir(parents=True)
            (override_dir / "run.py").write_text("import sys; sys.stdin.readline(); print('{\"ok\":true,\"data\":{\"available\":true}}')\n", encoding="utf-8")
            (override_dir / "manifest.json").write_text(
                json.dumps(
                    {
                        "protocol_version": 1,
                        "id": "bilibili-public-cc",
                        "name": "B站自定义覆盖",
                        "platform": "bilibili",
                        "version": "9.9.9",
                        "read_only": True,
                        "entrypoint": "run.py",
                        "interpreter": "python3",
                        "capabilities": ["health"],
                    }
                ),
                encoding="utf-8",
            )
            merged = discover_connectors(ext_dir, home=root, include_builtins=True).by_id()
            self.assertEqual(merged["bilibili-public-cc"].version, "9.9.9")
            self.assertFalse(merged["bilibili-public-cc"].builtin)
            self.assertTrue(merged["douyin-open-cli"].builtin)

    def test_frozen_in_process_builtin_execution(self) -> None:
        spec = discover_connectors().by_id()["bilibili-public-cc"]
        with mock.patch.object(sys, "frozen", True, create=True):
            data = run_connector_action(spec, "health", {"probe_session": False})
        self.assertTrue(data["available"])

    def test_x_connector_live_2026_defaults_and_overrides(self) -> None:
        self.assertEqual(x_conn.DEFAULT_BOOKMARKS_QUERY_ID, "-o3LMml9J5Q8INq3-2dxlw")

        seen_urls: list[str] = []

        def fake_https_get(url: str, *, headers=None, allow_hosts=None, timeout=15.0, max_bytes=1024):
            seen_urls.append(url)
            if "api.x.com/1.1/account/settings.json" in url:
                return 200, "application/json", json.dumps({"screen_name": "demo_user"})
            if "/graphql/" in url and "/Viewer" in url:
                return 404, "text/plain", "not found"
            if "/graphql/" in url and "/Bookmarks" in url:
                return (
                    200,
                    "application/json",
                    json.dumps({"data": {"bookmark_timeline_v2": {"timeline": {"instructions": []}}}}),
                )
            return 404, "text/plain", ""

        auth_cfg = {
            "auth_token": "tok_test_1234",
            "ct0": "ct0_test_5678",
            "bookmarks_query_id": "CUSTOM_BM_QID",
            "bookmarks_features": {"custom_flag_2026": True},
        }
        with (
            mock.patch.object(x_conn, "_find_bird", return_value=None),
            mock.patch.object(x_conn, "_https_get_raw", side_effect=fake_https_get),
        ):
            ident = x_conn._resolve_whoami(auth_cfg, verify_pinned=False)
            self.assertEqual(ident["screen_name"], "demo_user")
            self.assertEqual(ident["engine"], "settings")
            page = x_conn._list_favorites_graphql({"limit": 10}, auth_cfg)

        self.assertEqual(page["items"], [])
        self.assertTrue(any("https://api.x.com/1.1/account/settings.json" in u for u in seen_urls))
        bm_urls = [u for u in seen_urls if "/CUSTOM_BM_QID/Bookmarks" in u]
        self.assertEqual(len(bm_urls), 1)
        self.assertIn("custom_flag_2026", bm_urls[0])

    def test_x_whoami_bookmarks_fallback_binds_auth_cfg_not_tweet_author(self) -> None:
        def fake_https_get(url: str, *, headers=None, allow_hosts=None, timeout=15.0, max_bytes=1024):
            if "/graphql/" in url and "/Viewer" in url:
                return 200, "application/json", json.dumps({"errors": [{"code": 37, "message": "Authorization error"}]})
            if "api.x.com/1.1/account/settings.json" in url:
                return 404, "application/json", json.dumps({"errors": [{"code": 34, "message": "Sorry, that page does not exist."}]})
            if "/graphql/" in url and "/Bookmarks" in url:
                payload = {
                    "data": {
                        "bookmark_timeline_v2": {
                            "timeline": {
                                "instructions": [
                                    {
                                        "entries": [
                                            {
                                                "entryId": "tweet-1",
                                                "content": {
                                                    "itemContent": {
                                                        "tweet_results": {
                                                            "result": {
                                                                "rest_id": "1900000001",
                                                                "core": {
                                                                    "user_results": {
                                                                        "result": {
                                                                            "legacy": {
                                                                                "screen_name": "other_author",
                                                                                "name": "Other Author",
                                                                            }
                                                                        }
                                                                    }
                                                                },
                                                                "legacy": {"full_text": "hello"},
                                                            }
                                                        }
                                                    }
                                                },
                                            }
                                        ]
                                    }
                                ]
                            }
                        }
                    }
                }
                return 200, "application/json", json.dumps(payload)
            return 404, "text/plain", ""

        auth_cfg = {
            "auth_token": "tok_real_abc",
            "ct0": "ct0_real_xyz",
            "user_id": "99887766",
            "screen_name": "owner_handle",
        }
        with (
            mock.patch.object(x_conn, "_find_bird", return_value=None),
            mock.patch.object(x_conn, "_https_get_raw", side_effect=fake_https_get),
        ):
            ident = x_conn._resolve_whoami(auth_cfg, verify_pinned=False)
        self.assertEqual(ident["engine"], "graphql_bookmarks")
        self.assertEqual(ident["account_id"], "99887766")
        self.assertEqual(ident["rest_id"], "99887766")
        self.assertEqual(ident["screen_name"], "owner_handle")
        self.assertNotEqual(ident["screen_name"], "other_author")

    def test_x_whoami_bookmarks_fallback_401_fails_closed(self) -> None:
        def fake_https_get(url: str, *, headers=None, allow_hosts=None, timeout=15.0, max_bytes=1024):
            if "/graphql/" in url and "/Viewer" in url:
                return 200, "application/json", json.dumps({"errors": [{"code": 37, "message": "Authorization error"}]})
            if "api.x.com/1.1/account/settings.json" in url:
                return 404, "application/json", json.dumps({"errors": [{"code": 34, "message": "Not found"}]})
            if "/graphql/" in url and "/Bookmarks" in url:
                return 401, "application/json", json.dumps({"errors": [{"code": 32, "message": "Could not authenticate you."}]})
            return 404, "text/plain", ""

        auth_cfg = {"auth_token": "tok_bad_1234", "ct0": "ct0_bad_5678"}
        with (
            mock.patch.object(x_conn, "_find_bird", return_value=None),
            mock.patch.object(x_conn, "_https_get_raw", side_effect=fake_https_get),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                x_conn._resolve_whoami(auth_cfg, verify_pinned=False)
        self.assertTrue(str(ctx.exception).startswith("AUTH_REQUIRED:"))

    def test_xhs_quiet_window_uses_generic_config_path_and_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            qfile = Path(tmp) / "quiet_window.json"
            with mock.patch.dict(os.environ, {"ICLIP_QUIET_STATE_FILE": str(qfile)}):
                # Missing quiet file does NOT block open-source users
                with mock.patch.object(xhs_conn, "_load_radar_quiet", return_value=None):
                    paused, _ = xhs_conn._check_quiet_guard()
                    self.assertFalse(paused)

                    # Active quiet file pauses read safely
                    qfile.write_text(json.dumps({"active": True, "reason": "publishing"}), encoding="utf-8")
                    paused, reason = xhs_conn._check_quiet_guard()
                    self.assertTrue(paused)
                    self.assertIn("publishing", reason)

                    # Malformed quiet file fails closed
                    qfile.write_text("{bad json", encoding="utf-8")
                    paused, _ = xhs_conn._check_quiet_guard()
                    self.assertTrue(paused)


class TestFullTranscriptEngine(unittest.TestCase):
    def _make_exec_script(self, path: Path, body: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/usr/bin/env python3\n" + body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

    def test_find_mlx_whisper_bin_works_without_python_import(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            home = Path(tmp).resolve()
            generic_bin = self._make_exec_script(
                home / ".local" / "share" / "my-asr" / "tools" / "mlx-whisper-venv" / "bin" / "mlx_whisper",
                "pass\n",
            )
            env_clean = {k: v for k, v in os.environ.items() if k not in ("MLX_WHISPER_BIN", "ICLIP_MLX_WHISPER_BIN")}
            with (
                mock.patch.dict(os.environ, env_clean, clear=True),
                mock.patch("shutil.which", return_value=None),
                mock.patch("importlib.util.find_spec", return_value=None),
            ):
                found = find_local_mlx_whisper_bin(home=home)
                self.assertEqual(found, generic_bin)
                self.assertEqual(detect_local_asr_backend(home=home), "mlx_whisper_cli")

            # Explicit env var wins over generic path
            env_bin = self._make_exec_script(home / "custom_mlx_whisper", "pass\n")
            with mock.patch.dict(os.environ, {"ICLIP_MLX_WHISPER_BIN": str(env_bin)}, clear=True):
                self.assertEqual(find_local_mlx_whisper_bin(home=home), env_bin)

    def test_transcribe_audio_with_mlx_cli_produces_timestamped_md_and_offline_env(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            home = Path(tmp).resolve()
            wav_file = home / "sample.wav"
            wav_file.write_bytes(b"RIFF0000WAVE")
            fake_mlx = self._make_exec_script(
                home / "bin" / "mlx_whisper",
                (
                    "import json, os, sys\n"
                    "args = sys.argv[1:]\n"
                    "out_dir = args[args.index('--output-dir') + 1]\n"
                    "out_name = args[args.index('--output-name') + 1]\n"
                    "payload = {'segments': [{'start': 0.0, 'text': '大家好我是测试主播'}, {'start': 12.5, 'text': os.environ.get('HF_HUB_OFFLINE', '0')}]}\n"
                    "open(os.path.join(out_dir, out_name + '.json'), 'w', encoding='utf-8').write(json.dumps(payload, ensure_ascii=False))\n"
                ),
            )
            # Create a fake HF cache snapshot to verify HF_HUB_OFFLINE=1 is automatically enabled
            snap = home / ".cache" / "huggingface" / "hub" / "models--mlx-community--whisper-small-mlx" / "snapshots" / "abc123"
            snap.mkdir(parents=True)
            (snap / "config.json").write_text("{}", encoding="utf-8")

            mlx_bin = fake_mlx
            if os.name == "nt":
                mlx_bin = home / "bin" / "mlx_whisper.cmd"
                mlx_bin.write_text(
                    f'@echo off\r\n"{sys.executable}" "{fake_mlx}" %*\r\n',
                    encoding="utf-8",
                )
            res = transcribe_audio_with_mlx_cli(
                wav_file,
                title="罗振宇演讲",
                mlx_bin=mlx_bin,
                model="mlx-community/whisper-small-mlx",
                home=home,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["method"], "mlx_whisper_cli")
            self.assertIn("`[00:00]` 大家好我是测试主播", res["markdown"])
            self.assertIn("`[00:12]` 1", res["markdown"])

    def test_resolve_video_media_url_douyin_dtk_then_ytdlp_fallback(self) -> None:
        with mock.patch(
            "favbrain.transcribe._probe_douyin_dtk_media",
            return_value={
                "ok": True,
                "platform": "douyin",
                "audio_url": "https://cdn.example.com/no-watermark.mp4",
                "video_url": "https://cdn.example.com/no-watermark.mp4",
                "subtitle_text": "",
                "duration_sec": 300,
                "method": "douyin_dtk",
                "error": "",
            },
        ):
            r = resolve_video_media_url("douyin", "https://www.douyin.com/video/7721708754860887323")
            self.assertTrue(r["ok"])
            self.assertEqual(r["method"], "douyin_dtk")

        with (
            mock.patch("favbrain.transcribe._probe_douyin_dtk_media", return_value={"ok": False, "error": "missing"}),
            mock.patch(
                "favbrain.transcribe._probe_ytdlp_media",
                return_value={
                    "ok": True,
                    "platform": "douyin",
                    "audio_url": "https://cdn.example.com/fallback.m4a",
                    "video_url": "",
                    "subtitle_text": "",
                    "duration_sec": 300,
                    "method": "ytdlp_stream",
                    "error": "",
                },
            ),
        ):
            r2 = resolve_video_media_url("douyin", "https://www.douyin.com/video/7721708754860887323")
            self.assertTrue(r2["ok"])
            self.assertEqual(r2["method"], "ytdlp_stream")

    def test_luo_zhenyu_caption_vs_full_transcript_and_auto_structure(self) -> None:
        """Reproduce douyin:7721708754860887323 (568-char caption vs 5000-char spoken transcript)."""
        caption_568 = ("这期视频聊聊长期主义与做事的方法论。" * 35)[:568]
        spoken_5000 = ("各位朋友大家好，今天我们完整复盘过去十年我亲眼见证的三个底层变化。" * 160)[:5000]
        self.assertEqual(len(caption_568), 568)
        self.assertGreaterEqual(len(spoken_5000), 5000)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            storage = Storage(AppConfig(data_dir=root / "data"))
            item, _ = storage.upsert_item(
                url="https://www.douyin.com/video/7721708754860887323",
                platform="douyin",
                title="罗振宇：长期主义的底层变化",
                author="罗振宇",
                summary=caption_568,
                raw_text=caption_568,
                source_meta={"work_key": "douyin:7721708754860887323"},
            )
            self.assertTrue(needs_transcript_backfill(item))

            captured_context: list[str] = []

            def fake_resolve(platform: str, url: str) -> dict:
                self.assertEqual(platform, "douyin")
                self.assertIn("7721708754860887323", url)
                return {
                    "ok": True,
                    "platform": "douyin",
                    "subtitle_text": f"WEBVTT\n\n00:00:01.000 --> 00:10:00.000\n{spoken_5000}\n",
                    "audio_url": "",
                    "video_url": "",
                    "duration_sec": 600,
                    "method": "ytdlp_subtitles",
                    "error": "",
                }

            def fake_structure(st: Storage, iid: int, **kwargs):
                loaded = st.get_item(iid, include_transcript=True)
                assert loaded is not None
                ctx = _extract_source_text(st, loaded)
                captured_context.append(ctx)
                return {"ok": True, "item_id": iid}

            def fake_transcribe_hook(st: Storage, it: dict):
                return transcribe_video_item(st, it, resolver_fn=fake_resolve)

            engine = SyncEngine(storage, connectors_dir=None, transcribe_fn=fake_transcribe_hook)
            engine._post_pending_ids.append(item["id"])
            with (
                mock.patch("favbrain.ai_cli.get_ai_config", return_value={"auto_classify": False, "auto_structure": True}),
                mock.patch("favbrain.ai_cli.is_ai_ready", return_value=True),
                mock.patch("favbrain.ai_engine.structure_item_with_cli", side_effect=fake_structure),
            ):
                engine._run_post_process_loop()

            updated = storage.get_item(item["id"], include_transcript=True)
            assert updated is not None
            self.assertTrue(updated["transcript_path"].endswith(".md.gz"))
            self.assertIn("今天我们完整复盘过去十年", updated["transcript_md"])
            meta = parse_item_source_meta(updated)
            self.assertEqual(meta["transcript_status"], "full")
            self.assertEqual(len(captured_context), 1)
            self.assertIn("今天我们完整复盘过去十年", captured_context[0])
            self.assertGreater(len(captured_context[0]), 4500)

    def test_failed_transcript_honestly_marks_caption_only(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            storage = Storage(AppConfig(data_dir=Path(tmp) / "data"))
            item, _ = storage.upsert_item(
                url="https://www.douyin.com/video/7721708754860887323",
                platform="douyin",
                title="罗振宇测试失败",
                raw_text="只有568字简介内容",
            )
            res = transcribe_video_item(
                storage,
                item,
                resolver_fn=lambda p, u: {"ok": False, "error": "missing yt-dlp & douyin-dtk"},
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["transcript_status"], "caption_only")
            loaded = storage.get_item(item["id"], include_transcript=True)
            assert loaded is not None
            meta = parse_item_source_meta(loaded)
            self.assertEqual(meta["transcript_status"], "caption_only")
            self.assertIn("missing yt-dlp", meta["transcript_reason"])

            # Later successful re-transcription (>=80 spoken chars) flips caption_only -> full and clears reason
            res2 = transcribe_video_item(
                storage,
                loaded,
                force=True,
                resolver_fn=lambda p, u: {
                    "ok": True,
                    "subtitle_text": (
                        "WEBVTT\n\n00:00:02.000 --> 00:00:55.000\n"
                        "完整口播内容补齐成功。今天我们系统复盘过去十年亲眼见证的三个底层变化，包括能力结构重构、工具杠杆放大与长期主义实践路径，同时逐条拆解背后的真实案例、数据依据与可落地执行清单，帮助大家建立经得起核验的判断框架。\n"
                    ),
                },
            )
            self.assertTrue(res2["ok"])
            self.assertEqual(res2["transcript_status"], "full")
            reloaded = storage.get_item(item["id"], include_transcript=True)
            assert reloaded is not None
            meta2 = parse_item_source_meta(reloaded)
            self.assertEqual(meta2["transcript_status"], "full")
            self.assertEqual(meta2["transcript_reason"], "")

    def test_probe_douyin_dtk_uses_server_client_and_parses_prefixed_json(self) -> None:
        """Bug 1 regression: _probe_douyin_dtk_media must import server from dtk_dir and call server.client.get_video."""
        from favbrain.transcribe import _find_cli_binary, _probe_douyin_dtk_media

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            home = Path(tmp).resolve()
            dtk_root = home / ".local" / "share" / "douyin-dtk-mcp"
            venv_bin = dtk_root / ".venv" / ("Scripts" if os.name == "nt" else "bin")
            venv_bin.mkdir(parents=True)
            (dtk_root / "server.py").write_text(
                (
                    "class _FakeClient:\n"
                    "    async def get_video(self, aweme_id_or_url=''):\n"
                    "        print('debug noise line before json')\n"
                    "        return {\n"
                    "            'ok': True,\n"
                    "            'aweme_id': aweme_id_or_url,\n"
                    "            'duration_ms': 1121600,\n"
                    "            'video_play_url': 'https://cdn.example.net/stream/luo.mp4',\n"
                    "        }\n"
                    "client = _FakeClient()\n"
                ),
                encoding="utf-8",
            )
            fake_py = venv_bin / ("python.exe" if os.name == "nt" else "python")
            symlink_ok = False
            try:
                fake_py.symlink_to(sys.executable)
                symlink_ok = True
            except OSError:
                if os.name != "nt":
                    raise

            patch_ctx = (
                mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}, clear=False)
                if os.name != "nt"
                else mock.patch.dict(os.environ, {}, clear=False)
            )
            with (
                patch_ctx,
                mock.patch("favbrain.transcribe.is_safe_http_url", return_value=True),
                mock.patch("favbrain.transcribe.find_douyin_dtk_python", return_value=Path(sys.executable))
                if not symlink_ok
                else mock.patch("favbrain.transcribe.find_douyin_dtk_python", wraps=find_douyin_dtk_python),
                mock.patch("favbrain.transcribe._resolve_douyin_dtk_dir", return_value=dtk_root)
                if not symlink_ok
                else mock.patch.dict(os.environ, {}, clear=False),
            ):
                res = _probe_douyin_dtk_media("7721708754860887323", home=home)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["method"], "douyin_dtk")
            self.assertEqual(res["duration_sec"], 1121)
            self.assertEqual(res["video_url"], "https://cdn.example.net/stream/luo.mp4")

            # Verify _find_cli_binary finds tools in ~/.local/bin even under stripped GUI PATH
            local_tool = self._make_exec_script(home / ".local" / "bin" / "demo_asr_tool", "pass\n")
            with mock.patch("shutil.which", return_value=None):
                self.assertEqual(_find_cli_binary("demo_asr_tool", home=home), str(local_tool))

    def test_structure_auto_transcribes_legacy_video_and_preserves_long_transcript(self) -> None:
        """Bug 2 & Bug 3 regressions: auto-transcribe video lacking transcript_path + >=24k single-pass & chunked >32k."""
        from favbrain.ai_cli import update_ai_config
        from favbrain.ai_engine import (
            STRUCTURE_SINGLE_PASS_MAX_CHARS,
            _extract_raw_for_structure,
            structure_item_with_cli,
        )

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            storage = Storage(AppConfig(data_dir=root / "data"))
            captured_prompts: list[str] = []
            mock_cli = self._make_exec_script(
                root / "mock_cli.py",
                (
                    "import json, sys\n"
                    "from pathlib import Path\n"
                    "raw = sys.stdin.read()\n"
                    f"out = Path({str(root / 'captured.jsonl')!r})\n"
                    "with out.open('a', encoding='utf-8') as f:\n"
                    "    f.write(json.dumps({'prompt': raw}, ensure_ascii=False) + '\\n')\n"
                    "print('## 结构化整理\\n\\n' + ('TAIL_26K_OK' if 'TAIL_MARKER_26K' in raw else 'CHUNK_OK'))\n"
                ),
            )
            update_ai_config(
                storage,
                {
                    "enabled": True,
                    "provider": "custom",
                    "command": sys.executable,
                    "args": [str(mock_cli)],
                    "use_stdin": True,
                },
            )

            # 1) Legacy video item (no source_meta.transcript_status, no transcript_path, only 568-char caption)
            item, _ = storage.upsert_item(
                url="https://www.douyin.com/video/7721708754860887323",
                platform="douyin",
                title="对谈罗振宇",
                author="JudyLink",
                summary="SHORT_CAPTION_568",
                raw_text="SHORT_CAPTION_568",
            )
            # 26,000-char transcript (> 24,000, <= 32,000 single-pass cap)
            long_transcript_26k = (
                "# Transcript\n\n- `[00:00]` 开场进入志向时代核心命题。\n"
                + ("- `[05:00]` 这是一段完整的口播论述与案例细节，用于验证长视频绝不会被截断在2000字。\n" * 580)
                + "\n- `[18:30]` TAIL_MARKER_26K 结尾金句必须完整进入结构化模型。\n"
            )
            self.assertGreater(len(long_transcript_26k), 24000)
            self.assertLessEqual(len(long_transcript_26k), STRUCTURE_SINGLE_PASS_MAX_CHARS)

            def fake_transcribe(st: Storage, row: dict, **kwargs) -> dict:
                rel = st.save_transcript(int(row["id"]), long_transcript_26k)
                return {
                    "ok": True,
                    "transcript_status": "full",
                    "method": "mlx_whisper_cli",
                    "transcript_path": rel,
                    "chars": len(long_transcript_26k),
                    "reason": "",
                }

            with mock.patch("favbrain.transcribe.transcribe_video_item", side_effect=fake_transcribe) as m_tr:
                sres = structure_item_with_cli(storage, item["id"], force=True)

            self.assertEqual(m_tr.call_count, 1)
            self.assertTrue(sres["auto_transcribed"])
            self.assertEqual(sres["chunk_count"], 1)
            self.assertGreater(sres["source_chars"], 24000)
            self.assertTrue(sres["item"]["has_transcript"])
            self.assertIn("TAIL_26K_OK", sres["structured_md"])

            # Verify _extract_raw_for_structure reads .md.gz even when transcript_md was not preloaded
            shallow = storage.get_item(item["id"], include_transcript=False)
            assert shallow is not None
            self.assertNotIn("transcript_md", shallow)
            extracted, _ = _extract_raw_for_structure(shallow, storage=storage)
            self.assertIn("TAIL_MARKER_26K", extracted)

            # Verify captured prompt received the tail marker (>24k chars, zero premature truncation)
            captured_lines = (root / "captured.jsonl").read_text(encoding="utf-8").splitlines()
            captured_prompts.extend(json.loads(ln)["prompt"] for ln in captured_lines)
            self.assertEqual(len(captured_prompts), 1)
            self.assertIn("TAIL_MARKER_26K", captured_prompts[0])
            self.assertIn("志向时代", captured_prompts[0])

            # 2) Ultra-long 55,000-char transcript (> 32,000) splits cleanly across chunks without losing the ending
            ultra_item, _ = storage.upsert_item(
                url="https://www.bilibili.com/video/BV1ultralong99",
                platform="bilibili",
                title="一小时深度对谈",
                author="Host",
            )
            ultra_md = (
                "# Transcript\n\n- `[00:00]` ULTRA_HEAD_MARKER\n"
                + ("- `[10:00]` 长播客完整口播逐字稿正文内容，确保后半段论点与出处全部保留。\n" * 1350)
                + "\n- `[58:00]` ULTRA_TAIL_MARKER\n"
            )
            self.assertGreater(len(ultra_md), STRUCTURE_SINGLE_PASS_MAX_CHARS + 10000)
            storage.save_transcript(ultra_item["id"], ultra_md)
            (root / "captured.jsonl").unlink()

            ures = structure_item_with_cli(storage, ultra_item["id"], force=True)
            self.assertGreaterEqual(ures["chunk_count"], 2)
            self.assertIn("长文分段精读", ures["structured_md"])
            ultra_prompts = [
                json.loads(ln)["prompt"]
                for ln in (root / "captured.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(ultra_prompts), ures["chunk_count"])
            self.assertIn("ULTRA_HEAD_MARKER", ultra_prompts[0])
            self.assertIn("ULTRA_TAIL_MARKER", ultra_prompts[-1])
            self.assertFalse(ures["partial_coverage"])

            # 3) >144k chars exceeds 6-chunk budget -> must honestly mark partial_coverage=True with remaining_chars
            huge_item, _ = storage.upsert_item(
                url="https://www.bilibili.com/video/BV1huge150k",
                platform="bilibili",
                title="三小时超长对谈",
                author="Host",
            )
            huge_md = "# Transcript\n\n" + ("- `[00:10]` 这是一段超长访谈逐字稿用于测试分段预算与部分覆盖诚实标注。\n" * 4400)
            self.assertGreater(len(huge_md), 150000)
            storage.save_transcript(huge_item["id"], huge_md)
            hres = structure_item_with_cli(storage, huge_item["id"], force=True)
            self.assertTrue(hres["partial_coverage"])
            self.assertGreater(hres["remaining_chars"], 0)
            self.assertLess(hres["covered_chars"], len(huge_md))
            self.assertIn("部分覆盖", hres["structured_md"])

    def test_p0_silent_empty_corrupt_transcript_caption_gate_and_single_attempt(self) -> None:
        """P0 #2 regressions: reject silent 'you'/heading-only ASR, detect corrupt .md.gz, block caption masquerade, single attempt."""
        from favbrain.ai_cli import update_ai_config
        from favbrain.ai_engine import structure_item_with_cli
        from favbrain.transcribe import is_valid_full_transcript

        self.assertFalse(is_valid_full_transcript("# Transcript: Demo\n\n- `[00:00]` you\n"))
        self.assertFalse(is_valid_full_transcript("# Transcript: Only Heading\n"))

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            storage = Storage(AppConfig(data_dir=root / "data"))
            mock_cli = self._make_exec_script(
                root / "mock_cli.py",
                "import sys; sys.stdin.read(); print('## 精读整理\\n\\nOK')\n",
            )
            update_ai_config(
                storage,
                {
                    "enabled": True,
                    "provider": "custom",
                    "command": sys.executable,
                    "args": [str(mock_cli)],
                    "use_stdin": True,
                },
            )

            # 1) Silent "you" VTT returned by resolver must NOT be marked full
            it_silent, _ = storage.upsert_item(
                url="https://www.douyin.com/video/7721708754860887323",
                platform="douyin",
                title="静音片段",
                summary="568字简介",
            )
            res_s = transcribe_video_item(
                storage,
                it_silent,
                resolver_fn=lambda p, u: {"ok": True, "subtitle_text": "WEBVTT\n\n00:00:00.000 --> 00:00:10.000\nyou\n"},
            )
            self.assertFalse(res_s["ok"])
            self.assertEqual(res_s["transcript_status"], "caption_only")

            # 2) Corrupt .md.gz archive marked full must still need backfill & block default structure
            it_corrupt, _ = storage.upsert_item(
                url="https://www.douyin.com/video/7721708754860887325",
                platform="douyin",
                title="损坏归档视频",
                summary="只有568字简介内容",
                raw_text="只有568字简介内容",
            )
            rel = storage.save_transcript(it_corrupt["id"], "# Transcript\n\n" + ("有效口播内容测试句子。" * 20))
            (storage.config.transcripts_dir / rel).write_bytes(b"corrupt-not-gzip")
            reloaded = storage.get_item(it_corrupt["id"], include_transcript=True)
            assert reloaded is not None
            self.assertFalse(reloaded["has_transcript"])
            self.assertTrue(needs_transcript_backfill(reloaded, storage=storage))

            # Default structure aborts instead of faking full reading from caption
            with mock.patch(
                "favbrain.transcribe.transcribe_video_item",
                return_value={"ok": False, "transcript_status": "caption_only", "reason": "no_media"},
            ) as m_tr:
                blk = structure_item_with_cli(storage, it_corrupt["id"], force=True)
            self.assertTrue(blk["blocked"])
            self.assertFalse(blk["ok"])
            self.assertEqual(blk["transcript_status"], "caption_only")
            self.assertEqual(m_tr.call_count, 1)

            # Explicit allow_caption_only=True succeeds and marks source_kind=caption_only
            cap_ok = structure_item_with_cli(
                storage,
                it_corrupt["id"],
                force=True,
                auto_transcribe=False,
                allow_caption_only=True,
            )
            self.assertTrue(cap_ok["ok"])
            self.assertFalse(cap_ok["blocked"])
            self.assertEqual(cap_ok["source_kind"], "caption_only")
            self.assertEqual(cap_ok["item"]["source_meta"]["structure_source_kind"], "caption_only")

            # 3) SyncEngine post-process loop invokes transcription AT MOST ONCE per failed item
            it_once, _ = storage.upsert_item(
                url="https://www.douyin.com/video/7721708754860887326",
                platform="douyin",
                title="防重复转写验证",
                summary="短简介",
            )
            calls: list[int] = []

            def fail_once(st: Storage, row: dict) -> dict:
                calls.append(int(row["id"]))
                return {"ok": False, "transcript_status": "caption_only", "reason": "offline"}

            engine = SyncEngine(storage, connectors_dir=None, transcribe_fn=fail_once)
            engine._post_pending_ids.append(it_once["id"])
            with (
                mock.patch("favbrain.ai_cli.get_ai_config", return_value={"auto_classify": False, "auto_structure": True}),
                mock.patch("favbrain.ai_cli.is_ai_ready", return_value=True),
            ):
                engine._run_post_process_loop()
            self.assertEqual(calls, [it_once["id"]])

    def test_p0_validate_iclip_data_dir_legacy_sync_runtime_compat_and_fail_closed(self) -> None:
        """P0 #1 regression: clean legacy .sync_runtime passes validation; foreign files/symlinks/dirs still fail closed."""
        from favbrain.mac_window import ProtectedLibraryError, ensure_iclip_data_dir, validate_iclip_data_dir

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            lib = ensure_iclip_data_dir(root / "clean_lib", home=root)

            # Clean legacy .sync_runtime with expected lock/json files is safely allowed
            legacy_rt = lib / ".sync_runtime"
            legacy_rt.mkdir(mode=0o700)
            (legacy_rt / "rl.lock").write_text("", encoding="utf-8")
            (legacy_rt / "bilibili-public-cc.lock").write_text("", encoding="utf-8")
            (legacy_rt / "rate_limits.json").write_text("{}", encoding="utf-8")
            self.assertEqual(validate_iclip_data_dir(lib, home=root), lib.resolve())

            # Any unexpected file inside .sync_runtime MUST fail closed
            (legacy_rt / "foreign.txt").write_text("x", encoding="utf-8")
            with self.assertRaises(ProtectedLibraryError):
                validate_iclip_data_dir(lib, home=root)
            (legacy_rt / "foreign.txt").unlink()

            # Any nested subdirectory inside .sync_runtime MUST fail closed
            (legacy_rt / "nested").mkdir()
            with self.assertRaises(ProtectedLibraryError):
                validate_iclip_data_dir(lib, home=root)
            (legacy_rt / "nested").rmdir()

            # Any symlink inside .sync_runtime MUST fail closed
            (legacy_rt / "rl.lock").unlink()
            (legacy_rt / "rl.lock").symlink_to(root)
            with self.assertRaises(ProtectedLibraryError):
                validate_iclip_data_dir(lib, home=root)

    def test_r2_four_edge_gates_empty_vtt_ingest_caption_only_and_list_consistency(self) -> None:
        """R2 audit regressions:
        1) 6-cue empty WEBVTT timecodes count as 0 spoken chars (no fallback to raw VTT, blocks structuring).
        2) Initial ingest_url with silent 'you' subtitle marks caption_only (not full) and writes no fake path.
        3) allow_caption_only=True disables auto_transcribe by default (0 media resolution calls, strictly caption).
        4) Corrupt archive reports has_transcript=False consistently in BOTH list_items() and get_item().
        """
        from favbrain.ai_cli import update_ai_config
        from favbrain.ai_engine import structure_item_with_cli
        from favbrain.ingest import ingest_url
        from favbrain.transcribe import (
            extract_spoken_transcript_text,
            is_valid_full_transcript,
            parse_subtitles_to_markdown,
        )

        # 1) Empty 6-cue WEBVTT timecodes -> 0 chars, parse returns "", never triggers structuring
        empty_vtt = (
            "WEBVTT\n\n"
            "00:00:00.000 --> 00:00:01.000\n\n"
            "00:00:01.000 --> 00:00:02.000\n\n"
            "00:00:02.000 --> 00:00:03.000\n\n"
            "00:00:03.000 --> 00:00:04.000\n\n"
            "00:00:04.000 --> 00:00:05.000\n\n"
            "00:00:05.000 --> 00:00:06.000\n\n"
        )
        self.assertEqual(parse_subtitles_to_markdown(empty_vtt, title="空字幕"), "")
        self.assertEqual(extract_spoken_transcript_text(empty_vtt), "")
        self.assertFalse(is_valid_full_transcript(empty_vtt))

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            storage = Storage(AppConfig(data_dir=root / "data"))
            mock_cli = self._make_exec_script(
                root / "mock_cli.py",
                "import sys; raw = sys.stdin.read(); print('## 精读\\n\\n' + ('GOT_CAPTION' if 'ONLY_CAPTION_MARKER' in raw else 'GOT_OTHER'))\n",
            )
            update_ai_config(
                storage,
                {
                    "enabled": True,
                    "provider": "custom",
                    "command": sys.executable,
                    "args": [str(mock_cli)],
                    "use_stdin": True,
                },
            )

            # Empty-cue VTT returned by resolver fails transcription and blocks structure
            it_vtt, _ = storage.upsert_item(
                url="https://www.bilibili.com/video/BV1emptyvtt01",
                platform="bilibili",
                title="空时间码测试",
                summary="ONLY_CAPTION_MARKER",
            )
            tr_vtt = transcribe_video_item(
                storage,
                it_vtt,
                resolver_fn=lambda p, u: {"ok": True, "subtitle_text": empty_vtt},
            )
            self.assertFalse(tr_vtt["ok"])
            self.assertEqual(tr_vtt["chars"], 0)
            self.assertEqual(tr_vtt["transcript_status"], "caption_only")

            # 2) Initial ingest_url on Bilibili video with only "you" subtitle must mark caption_only & no fake transcript_path
            fake_extract = {
                "title": "B站测试静音字幕",
                "author": "UP",
                "summary": "简短简介",
                "raw_text": "",
                "subtitle_text": "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nyou\n",
                "audio_url": "",
                "duration_sec": 60,
            }
            with (
                mock.patch("favbrain.ingest.validate_public_url", return_value="https://www.bilibili.com/video/BV1silent01"),
                mock.patch("favbrain.ingest._extract_video_with_ytdlp", return_value=fake_extract),
            ):
                ing = ingest_url(storage, "https://www.bilibili.com/video/BV1silent01", fetch_network=True)
            ing_item = storage.get_item(ing["item"]["id"], include_transcript=True)
            assert ing_item is not None
            self.assertEqual(ing_item["transcript_path"], "")
            self.assertFalse(ing_item["has_transcript"])
            self.assertEqual(parse_item_source_meta(ing_item).get("transcript_status"), "caption_only")

            # 3) allow_caption_only=True defaults auto_transcribe=False (0 transcribe calls, strictly caption)
            with mock.patch("favbrain.transcribe.transcribe_video_item") as m_tr:
                cap_res = structure_item_with_cli(storage, it_vtt["id"], force=True, allow_caption_only=True)
            self.assertEqual(m_tr.call_count, 0)
            self.assertTrue(cap_res["ok"])
            self.assertEqual(cap_res["source_kind"], "caption_only")
            self.assertIn("GOT_CAPTION", cap_res["structured_md"])
            self.assertEqual(cap_res["item"]["source_meta"]["structure_source_kind"], "caption_only")

            # 4) Corrupt .md.gz archive reports has_transcript=False in BOTH list_items() and get_item()
            it_bad, _ = storage.upsert_item(
                url="https://www.douyin.com/video/7721708754860887901",
                platform="douyin",
                title="列表与详情一致性测试",
                summary="仅简介内容",
            )
            rel = storage.save_transcript(it_bad["id"], "# Transcript\n\n" + ("这是有效口播逐字稿正文内容。" * 15))
            (storage.config.transcripts_dir / rel).write_bytes(b"broken-gzip-bytes")
            detail_bad = storage.get_item(it_bad["id"], include_transcript=True)
            list_rows = {row["id"]: row for row in storage.list_items(limit=50)}
            assert detail_bad is not None
            self.assertFalse(detail_bad["has_transcript"])
            self.assertFalse(list_rows[it_bad["id"]]["has_transcript"])

    def test_x_likes_and_bookmarks_modes_dedup_and_pagination(self) -> None:
        """X connector supports Likes + Bookmarks dual-source sync (both/likes/bookmarks), dedup & pagination."""
        self.assertEqual(x_conn.LIKES_QUERY_ID, "T3d9dQSqYsXq277yhUgNJQ")

        def _tweet_entry(tid: str, screen_name: str, text: str, *, wrapped: bool = False, has_ext: bool = False) -> dict:
            tweet_obj: dict = {
                "rest_id": tid,
                "core": {
                    "user_results": {
                        "result": {
                            "legacy": {"screen_name": screen_name, "name": f"Author {screen_name}"}
                        }
                    }
                },
                "legacy": {
                    "full_text": text,
                    "favorite_count": 42,
                    "bookmark_count": 10,
                    "retweet_count": 5,
                    "reply_count": 2,
                    "created_at": "Tue Dec 22 05:00:00 +0000 2026",
                    "entities": {
                        "urls": (
                            [{"url": "https://t.co/abc", "expanded_url": "https://example.org/post"}]
                            if has_ext
                            else []
                        )
                    },
                },
                "views": {"count": "1200"},
            }
            result_node = {"__typename": "TweetWithVisibilityResults", "tweet": tweet_obj} if wrapped else tweet_obj
            return {
                "entryId": f"tweet-{tid}",
                "content": {"itemContent": {"tweet_results": {"result": result_node}}},
            }

        def _cursor_entry(val: str) -> dict:
            return {
                "entryId": f"cursor-bottom-{val}",
                "content": {"cursorType": "Bottom", "value": val},
            }

        seen_calls: list[tuple[str, str, dict]] = []

        def fake_graphql(operation: str, qid: str, variables: dict, features: dict, auth_cfg: dict) -> dict:
            seen_calls.append((operation, qid, dict(variables)))
            cur = variables.get("cursor")
            if operation == "Likes":
                self.assertEqual(variables.get("userId"), "888001")
                self.assertFalse(variables.get("includePromotedContent"))
                self.assertTrue(variables.get("withVoice"))
                if not cur:
                    return {
                        "data": {
                            "user": {
                                "result": {
                                    "timeline_v2": {
                                        "timeline": {
                                            "instructions": [
                                                {
                                                    "entries": [
                                                        _tweet_entry("1001", "other_a", "Liked tweet one", wrapped=True, has_ext=True),
                                                        _tweet_entry("1002", "other_b", "Shared liked+bookmarked"),
                                                        _cursor_entry("LIKES_P2"),
                                                    ]
                                                }
                                            ]
                                        }
                                    }
                                }
                            }
                        }
                    }
                # Page 2 uses legacy `timeline.timeline.instructions` shape
                return {
                    "data": {
                        "user": {
                            "result": {
                                "timeline": {
                                    "timeline": {
                                        "instructions": [
                                            {"entries": [_tweet_entry("1003", "other_c", "Liked page 2")]}
                                        ]
                                    }
                                }
                            }
                        }
                    }
                }
            if operation == "Bookmarks":
                if not cur:
                    return {
                        "data": {
                            "bookmark_timeline_v2": {
                                "timeline": {
                                    "instructions": [
                                        {
                                            "entries": [
                                                _tweet_entry("1002", "other_b", "Shared liked+bookmarked"),
                                                _tweet_entry("2001", "other_d", "Bookmark only one"),
                                                _cursor_entry("BM_P2"),
                                            ]
                                        }
                                    ]
                                }
                            }
                        }
                    }
                return {
                    "data": {
                        "bookmark_timeline_v2": {
                            "timeline": {
                                "instructions": [
                                    {"entries": [_tweet_entry("2002", "other_e", "Bookmark page 2")]}
                                ]
                            }
                        }
                    }
                }
            raise AssertionError(f"Unexpected op: {operation}")

        auth_cfg = {
            "auth_token": "tok_dual_111",
            "ct0": "ct0_dual_222",
            "user_id": "888001",
            "likes_query_id": "CUSTOM_LIKES_QID",
            "likes_features": {"custom_likes_flag": True},
        }
        ident = {"account_id": "888001", "rest_id": "888001", "screen_name": "self_user", "engine": "graphql"}

        with (
            mock.patch.object(x_conn, "_graphql_get", side_effect=fake_graphql),
            mock.patch.object(x_conn, "_call_gap_sleep", return_value=None),
        ):
            # 1) both (default): Likes prioritized, deduped with Bookmarks, paginated cleanly without drops
            p1 = x_conn._list_favorites_graphql({"limit": 20}, auth_cfg, ident=ident, settings={"sync_mode": "both"})
            self.assertEqual([i["work_key"] for i in p1["items"]], ["x:1001", "x:1002", "x:2001"])
            self.assertTrue(p1["items"][0]["needs_detail"])
            self.assertEqual(p1["items"][0]["raw_text"], "")
            self.assertTrue(p1["has_more"])
            self.assertIsNotNone(p1["next_cursor"])

            p2 = x_conn._list_favorites_graphql(
                {"limit": 20, "cursor": p1["next_cursor"]},
                auth_cfg,
                ident=ident,
                settings={"sync_mode": "both"},
            )
            self.assertEqual([i["work_key"] for i in p2["items"]], ["x:1003", "x:2002"])
            self.assertFalse(p2["has_more"])
            self.assertIsNone(p2["next_cursor"])

            # 2) likes-only mode uses custom likes_query_id and likes:<c> cursor
            seen_calls.clear()
            pl1 = x_conn._list_favorites_graphql({"limit": 20}, auth_cfg, ident=ident, settings={"sync_mode": "likes"})
            self.assertEqual([i["work_key"] for i in pl1["items"]], ["x:1001", "x:1002"])
            self.assertEqual(pl1["next_cursor"], "likes:LIKES_P2")
            self.assertEqual(seen_calls[0][0], "Likes")
            self.assertEqual(seen_calls[0][1], "CUSTOM_LIKES_QID")
            pl2 = x_conn._list_favorites_graphql(
                {"limit": 20, "cursor": pl1["next_cursor"]},
                auth_cfg,
                ident=ident,
                settings={"sync_mode": "likes"},
            )
            self.assertEqual([i["work_key"] for i in pl2["items"]], ["x:1003"])
            self.assertFalse(pl2["has_more"])

            # 3) bookmarks-only mode calls Bookmarks only with bookmarks:<c> cursor
            seen_calls.clear()
            pb1 = x_conn._list_favorites_graphql({"limit": 20}, auth_cfg, ident=ident, settings={"sync_mode": "bookmarks"})
            self.assertEqual([i["work_key"] for i in pb1["items"]], ["x:1002", "x:2001"])
            self.assertEqual(pb1["next_cursor"], "bookmarks:BM_P2")
            self.assertEqual([c[0] for c in seen_calls], ["Bookmarks"])

            # 4) likes-only without rest_id/user_id fails closed with AUTH_REQUIRED
            with self.assertRaises(RuntimeError) as ctx:
                x_conn._list_favorites_graphql(
                    {"limit": 20},
                    {"auth_token": "tok_a", "ct0": "ct0_b"},
                    ident={"account_id": "sn_only", "rest_id": "", "screen_name": "sn_only", "engine": "settings"},
                    settings={"sync_mode": "likes"},
                )
            self.assertTrue(str(ctx.exception).startswith("AUTH_REQUIRED:"))

    def test_github_stars_connector_cli_auth_list_and_readme_detail(self) -> None:
        """GitHub Star built-in connector: gh api user/starred, base64 README decode, CLI_MISSING/AUTH_REQUIRED, owner isolation."""
        import base64 as _b64

        # 1) CLI_MISSING when gh binary is absent
        with mock.patch.object(gh_conn, "_find_cli_binary", return_value=None):
            h_miss = gh_conn.handle_request({"action": "health", "params": {}})
            self.assertTrue(h_miss["ok"])
            self.assertFalse(h_miss["data"]["available"])
            self.assertEqual(h_miss["data"]["code"], "CLI_MISSING")

            ap_miss = gh_conn.handle_request({"action": "auth_poll", "params": {}})
            self.assertFalse(ap_miss["ok"])
            self.assertEqual(ap_miss["error"]["code"], "CLI_MISSING")

        # 2) AUTH_REQUIRED with `gh auth login` hint when gh is not logged in
        with (
            mock.patch.object(gh_conn, "_find_cli_binary", return_value="/opt/homebrew/bin/gh"),
            mock.patch.object(gh_conn, "_run_gh_json", side_effect=RuntimeError("AUTH_REQUIRED:GitHub CLI 尚未登录，请执行 gh auth login。")),
        ):
            h_unauth = gh_conn.handle_request({"action": "health", "params": {}})
            self.assertTrue(h_unauth["ok"])
            self.assertTrue(h_unauth["data"]["available"])
            self.assertFalse(h_unauth["data"]["logged_in"])
            self.assertEqual(h_unauth["data"]["code"], "AUTH_REQUIRED")

            ap_unauth = gh_conn.handle_request({"action": "auth_poll", "params": {}})
            self.assertFalse(ap_unauth["ok"])
            self.assertEqual(ap_unauth["error"]["code"], "AUTH_REQUIRED")
            self.assertIn("gh auth login", ap_unauth["error"]["message"])

        # 3) Happy path: health, auth_poll, list_favorites (starred_at), fetch_detail (base64 README + 80k cap + owner isolation)
        long_readme = "# Demo Repo\n\n" + ("Detailed documentation line.\n" * 4000)
        readme_b64 = _b64.b64encode(long_readme.encode("utf-8")).decode("ascii")

        def fake_gh(args: list[str], *, timeout: float = 30.0):
            if args == ["api", "user"]:
                return {"id": 701099, "login": "self_dev", "name": "Self Dev"}
            if args[0] == "api" and args[1].startswith("user/starred?"):
                self.assertIn("Accept: application/vnd.github.star+json", args)
                return [
                    {
                        "starred_at": "2026-12-20T08:30:00Z",
                        "repo": {
                            "full_name": "other-org/cool-tool",
                            "owner": {"login": "other-org"},
                            "html_url": "https://github.com/other-org/cool-tool",
                            "description": "Fast local CLI tool",
                            "stargazers_count": 4200,
                            "forks_count": 310,
                            "language": "Python",
                            "topics": ["cli", "local-first"],
                            "license": {"spdx_id": "MIT"},
                        },
                    }
                ]
            if args == ["api", "repos/other-org/cool-tool"]:
                return {
                    "full_name": "other-org/cool-tool",
                    "owner": {"login": "other-org"},
                    "html_url": "https://github.com/other-org/cool-tool",
                    "description": "Fast local CLI tool",
                    "stargazers_count": 4200,
                    "forks_count": 310,
                    "language": "Python",
                    "topics": ["cli", "local-first"],
                    "license": {"spdx_id": "MIT"},
                }
            if args == ["api", "repos/other-org/cool-tool/readme"]:
                return {"encoding": "base64", "content": readme_b64}
            raise AssertionError(f"Unexpected gh args: {args}")

        with (
            mock.patch.object(gh_conn, "_find_cli_binary", return_value="/opt/homebrew/bin/gh"),
            mock.patch.object(gh_conn, "_run_gh_json", side_effect=fake_gh),
        ):
            hp = gh_conn.handle_request({"action": "health", "params": {}})
            self.assertTrue(hp["ok"])
            self.assertTrue(hp["data"]["logged_in"])
            self.assertEqual(hp["data"]["account_id"], "701099:self_dev")

            ap = gh_conn.handle_request({"action": "auth_poll", "params": {}})
            self.assertTrue(ap["ok"])
            self.assertTrue(ap["data"]["ready"])
            self.assertEqual(ap["data"]["account_id"], "701099:self_dev")

            lf = gh_conn.handle_request({"action": "list_favorites", "params": {"limit": 30}})
            self.assertTrue(lf["ok"])
            self.assertEqual(lf["data"]["account_id"], "701099:self_dev")
            self.assertEqual(len(lf["data"]["items"]), 1)
            it = lf["data"]["items"][0]
            self.assertEqual(it["work_key"], "github:other-org/cool-tool")
            self.assertEqual(it["author"], "other-org")
            self.assertEqual(it["published_at"], "2026-12-20T08:30:00Z")
            self.assertEqual(it["collected_at"], "2026-12-20T08:30:00Z")
            self.assertEqual(it["likes"], 4200)
            self.assertEqual(it["shares"], 310)
            self.assertTrue(it["needs_detail"])
            self.assertEqual(it["raw_text"], "")

            det = gh_conn.handle_request(
                {"action": "fetch_detail", "params": {"work_key": "github:other-org/cool-tool"}}
            )
            self.assertTrue(det["ok"])
            self.assertEqual(det["data"]["account_id"], "701099:self_dev")
            self.assertNotEqual(det["data"]["account_id"], "other-org")
            self.assertTrue(det["data"]["raw_text"].startswith("# Demo Repo"))
            self.assertLessEqual(len(det["data"]["raw_text"]), 80_000)
            self.assertEqual(det["data"]["raw_metadata"]["language"], "Python")
            self.assertEqual(det["data"]["raw_metadata"]["license"], "MIT")
            self.assertEqual(det["data"]["raw_metadata"]["stars"], 4200)
            self.assertEqual(det["data"]["raw_metadata"]["forks"], 310)

        # 4) _find_cli_binary scans ~/.local/bin even with empty PATH
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            fake_home = Path(tmp).resolve()
            fake_gh_bin = self._make_exec_script(fake_home / ".local" / "bin" / "gh", "pass\n")
            with (
                mock.patch.object(gh_conn, "EXTRA_CLI_BIN_DIRS", ()),
                mock.patch("shutil.which", return_value=None),
            ):
                self.assertEqual(gh_conn._find_cli_binary("gh", home=fake_home), str(fake_gh_bin))

    def test_astra_r3_p1_regressions_get_item_patch_and_x_video_min_chars(self) -> None:
        """Astra R3 P1 regressions:
        1) get_item() (default include_transcript=False) and PATCH / restore-favorite validate corrupt archives (has_transcript=False).
        2) X embedded video transcription enforces MIN_VALID_TRANSCRIPT_CHARS (79-char hallucination does not save fake full archive).
        """
        import threading
        import urllib.request
        from favbrain.server import create_server
        from favbrain.x_extractor import transcribe_x_video_to_archive

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            storage = Storage(AppConfig(data_dir=root / "data"))

            # 1) Corrupt archive -> get_item(id) (default), update_item_user_fields, HTTP PATCH & /favorite all report has_transcript=False
            it, _ = storage.upsert_item(
                url="https://www.douyin.com/video/7721708754860887999",
                platform="douyin",
                title="坏归档恢复与PATCH一致校验",
                summary="仅简介",
            )
            rel = storage.save_transcript(it["id"], "# Transcript\n\n" + ("这是完整口播逐字稿正文内容。" * 15))
            (storage.config.transcripts_dir / rel).write_bytes(b"corrupt-gzip-payload")

            default_got = storage.get_item(it["id"])
            assert default_got is not None
            self.assertFalse(default_got["has_transcript"])

            storage.update_item_user_fields(it["id"], is_favorite=False)
            restored = storage.update_item_user_fields(it["id"], is_favorite=True)
            assert restored is not None
            self.assertFalse(restored["has_transcript"])

            srv = create_server(storage, host="127.0.0.1", port=0, start_sync_scheduler=False)
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                port = srv.server_address[1]
                req_patch = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/items/{it['id']}",
                    data=json.dumps({"personal_note": "复核笔记"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="PATCH",
                )
                with urllib.request.urlopen(req_patch, timeout=5) as resp:
                    patch_payload = json.loads(resp.read().decode("utf-8"))
                self.assertFalse(patch_payload["item"]["has_transcript"])

                req_fav = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/items/{it['id']}/favorite",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_fav, timeout=5) as resp:
                    fav_payload = json.loads(resp.read().decode("utf-8"))
                self.assertFalse(fav_payload["item"]["has_transcript"])
            finally:
                srv.shutdown()
                srv.server_close()

            # 2) X embedded video transcription rejects 79-char hallucination (below 80-char threshold)
            it_x, _ = storage.upsert_item(
                url="https://x.com/demo/status/2026122299",
                platform="x",
                title="X 内嵌静音视频阈值测试",
                source_meta={"has_video": True},
            )
            short_79 = "测" * 79
            with (
                mock.patch("favbrain.x_extractor.validate_public_url", return_value="https://video.twimg.com/v.mp4"),
                mock.patch("favbrain.transcribe._stream_download_media", side_effect=lambda u, d, **kw: d.write_bytes(b"mp4")),
                mock.patch("favbrain.transcribe._probe_duration_sec", return_value=15.0),
            ):
                x_tr = transcribe_x_video_to_archive(
                    storage,
                    it_x["id"],
                    videos=[{"url": "https://video.twimg.com/v.mp4", "duration_sec": 15}],
                    tweet_url="https://x.com/demo/status/2026122299",
                    title="X 内嵌静音视频阈值测试",
                    transcriber_fn=lambda media_file, tmp_dir: f"# Transcript\n\n- `[00:00]` {short_79}\n",
                )
            self.assertFalse(x_tr["ok"])
            self.assertEqual(x_tr["transcript_path"], "")
            reloaded_x = storage.get_item(it_x["id"], include_transcript=True)
            assert reloaded_x is not None
            self.assertEqual(reloaded_x["transcript_path"], "")
            self.assertFalse(reloaded_x["has_transcript"])

    def test_r4_p0_bird_only_likes_fail_closed_and_both_degrades_transparently(self) -> None:
        """Astra R4 P0 #1 + hidden #2:
        - Bird-only + sync_mode='likes' MUST fail closed and NEVER call `bird bookmarks`.
        - Bird-only + sync_mode='both' MUST transparently report effective_sync_mode='bookmarks' + partial_warning.
        - GraphQL missing numeric user_id + sync_mode='both' MUST report effective_sync_mode='bookmarks' + partial_warning.
        """
        bird_calls: list[list[str]] = []

        def fake_run_bird(args: list[str], auth_cfg, *, timeout: float = 30.0):
            bird_calls.append(list(args))
            if args and args[0] == "whoami":
                return {"id": "777001", "username": "bird_owner", "name": "Bird Owner"}
            if args and args[0] == "bookmarks":
                return [
                    {
                        "id": "990001",
                        "text": "Private bookmark exclusive marker",
                        "author": {"username": "bm_author", "name": "BM Author"},
                        "createdAt": "Tue Dec 22 05:00:00 +0000 2026",
                    }
                ]
            raise AssertionError(f"Unexpected bird args: {args}")

        with (
            mock.patch.object(x_conn, "_find_bird", return_value="/usr/local/bin/bird"),
            mock.patch.object(x_conn, "_read_auth_config", return_value=None),
            mock.patch.object(x_conn, "_run_bird", side_effect=fake_run_bird),
            mock.patch.object(x_conn, "_call_gap_sleep", return_value=None),
        ):
            # 1) likes-only on bird-only MUST fail closed without ever invoking `bird bookmarks`
            res_likes = x_conn.handle_request(
                {"action": "list_favorites", "params": {"limit": 20}, "settings": {"sync_mode": "likes"}}
            )
            self.assertFalse(res_likes["ok"])
            self.assertEqual(res_likes["error"]["code"], "CONNECTOR_ERROR")
            self.assertIn("书签", res_likes["error"]["message"])
            self.assertFalse(any(call and call[0] == "bookmarks" for call in bird_calls))

            # 2) both on bird-only degrades transparently with effective_sync_mode='bookmarks' + partial_warning
            bird_calls.clear()
            res_both = x_conn.handle_request(
                {"action": "list_favorites", "params": {"limit": 20}, "settings": {"sync_mode": "both"}}
            )
            self.assertTrue(res_both["ok"])
            self.assertEqual(res_both["data"]["sync_mode"], "both")
            self.assertEqual(res_both["data"]["effective_sync_mode"], "bookmarks")
            self.assertTrue(bool(res_both["data"].get("partial_warning")))
            self.assertIn("书签", res_both["data"].get("message", ""))

        # 3) GraphQL missing numeric user_id in 'both' mode degrades transparently
        def fake_bm_graphql(operation: str, qid: str, variables: dict, features: dict, auth_cfg: dict) -> dict:
            self.assertEqual(operation, "Bookmarks")
            return {"data": {"bookmark_timeline_v2": {"timeline": {"instructions": []}}}}

        with (
            mock.patch.object(x_conn, "_graphql_get", side_effect=fake_bm_graphql),
            mock.patch.object(x_conn, "_call_gap_sleep", return_value=None),
        ):
            page = x_conn._list_favorites_graphql(
                {"limit": 10},
                {"auth_token": "tok_no_uid", "ct0": "ct0_no_uid"},
                ident={"account_id": "sn_only", "rest_id": "", "screen_name": "sn_only", "engine": "settings"},
                settings={"sync_mode": "both"},
            )
        self.assertEqual(page["sync_mode"], "both")
        self.assertEqual(page["effective_sync_mode"], "bookmarks")
        self.assertTrue(bool(page.get("partial_warning")))
        self.assertIn("仅同步了书签", page["partial_warning"])

    def test_r4_p0_dual_stream_incremental_36_both_directions(self) -> None:
        """Astra R4 P0 #2: Dual-stream incremental sync tracks per-stream heads independently.
        Direction A: Likes unchanged + Bookmarks +36 new -> incremental #1 adds 36, incremental #2 adds 0.
        Direction B: Bookmarks unchanged + Likes +36 new -> incremental #1 adds 36, incremental #2 adds 0.
        """
        from favbrain.connectors import discover_connectors

        def _make_gql_tweet(tid: str, label: str) -> dict:
            return {
                "entryId": f"tweet-{tid}",
                "content": {
                    "itemContent": {
                        "tweet_results": {
                            "result": {
                                "rest_id": tid,
                                "core": {
                                    "user_results": {
                                        "result": {
                                            "legacy": {"screen_name": "other_author", "name": "Other Author"}
                                        }
                                    }
                                },
                                "legacy": {
                                    "full_text": label,
                                    "favorite_count": 5,
                                    "bookmark_count": 2,
                                    "retweet_count": 1,
                                    "reply_count": 0,
                                    "created_at": "Tue Dec 22 05:00:00 +0000 2026",
                                },
                                "views": {"count": "50"},
                            }
                        }
                    }
                },
            }

        def _paginate(ids_and_labels: list[tuple[str, str]], cursor: str | None, limit: int = 30) -> tuple[list[dict], str | None]:
            start = int(cursor) if (cursor and cursor.isdigit()) else 0
            chunk = ids_and_labels[start : start + limit]
            entries = [_make_gql_tweet(tid, lbl) for tid, lbl in chunk]
            nxt = str(start + limit) if (start + limit) < len(ids_and_labels) else None
            if nxt:
                entries.append(
                    {"entryId": f"cursor-bottom-{nxt}", "content": {"cursorType": "Bottom", "value": nxt}}
                )
            return entries, nxt

        def _run_direction(direction: str) -> None:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                root = Path(tmp).resolve()
                storage = Storage(AppConfig(data_dir=root / "lib"))
                auth_cfg = {"auth_token": "tok_dual", "ct0": "ct0_dual", "user_id": "909001"}
                ident = {"account_id": "909001", "rest_id": "909001", "screen_name": "self_x", "engine": "graphql"}

                likes_feed: list[tuple[str, str]] = [("50000", "Initial Like 0")]
                bm_feed: list[tuple[str, str]] = [("60000", "Initial Bookmark 0")]

                def fake_graphql(operation: str, qid: str, variables: dict, features: dict, cfg: dict) -> dict:
                    cur = variables.get("cursor")
                    lim = int(variables.get("count") or 30)
                    if operation == "Likes":
                        entries, _ = _paginate(likes_feed, cur, lim)
                        return {
                            "data": {
                                "user": {
                                    "result": {"timeline_v2": {"timeline": {"instructions": [{"entries": entries}]}}}
                                }
                            }
                        }
                    if operation == "Bookmarks":
                        entries, _ = _paginate(bm_feed, cur, lim)
                        return {
                            "data": {"bookmark_timeline_v2": {"timeline": {"instructions": [{"entries": entries}]}}}
                        }
                    raise AssertionError(f"Unexpected op: {operation}")

                def runner(spec, action, params=None, settings=None, **kw):
                    if action == "auth_poll":
                        return {"ready": True, "logged_in": True, "account_id": "909001"}
                    if action == "list_favorites":
                        with (
                            mock.patch.object(x_conn, "_graphql_get", side_effect=fake_graphql),
                            mock.patch.object(x_conn, "_call_gap_sleep", return_value=None),
                        ):
                            page = x_conn._list_favorites_graphql(
                                params or {}, auth_cfg, ident=ident, settings=settings or {"sync_mode": "both"}
                            )
                        page["account_id"] = "909001"
                        return page
                    if action == "health":
                        return {"available": True, "logged_in": True}
                    raise AssertionError(f"Unexpected action: {action}")

                engine = SyncEngine(
                    storage,
                    connectors_dir=default_connectors_dir(home=root),
                    home=root,
                    sleep_fn=lambda _s: None,
                    runner_fn=runner,
                )
                engine.update_connector_config("x-bookmarks-ro", {"enabled": True, "settings": {"sync_mode": "both"}})
                engine.auth_poll("x-bookmarks-ro")

                # Initial sync: 1 like + 1 bookmark -> 2 items
                r0 = engine.sync_connector("x-bookmarks-ro")
                self.assertEqual(r0["added"], 2, f"{direction} initial should add 2")

                # Add 36 new items on one stream while keeping the other stream unchanged
                if direction == "bookmarks_36":
                    bm_feed[:0] = [(str(61000 + i), f"New Bookmark {i}") for i in range(36)]
                else:
                    likes_feed[:0] = [(str(51000 + i), f"New Like {i}") for i in range(36)]

                r1 = engine.sync_connector("x-bookmarks-ro")
                self.assertEqual(r1["added"], 36, f"{direction} incremental #1 must add all 36 (got {r1['added']})")

                r2 = engine.sync_connector("x-bookmarks-ro")
                self.assertEqual(r2["added"], 0, f"{direction} incremental #2 must add 0 (got {r2['added']})")

        _run_direction("bookmarks_36")
        _run_direction("likes_36")

    def test_r4_github_31_stars_restart_engine_completes_all_readmes(self) -> None:
        """Astra R4 hidden #1: 31 GitHub Stars across engine restart complete all 31 READMEs (requires_token=0)."""
        import base64 as _b64
        from datetime import datetime, timedelta, timezone

        now_dt = datetime.now(timezone.utc)
        repos = [
            {
                "starred_at": (now_dt - timedelta(hours=i + 1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "repo": {
                    "full_name": f"open-org/repo-{i:02d}",
                    "owner": {"login": "open-org"},
                    "html_url": f"https://github.com/open-org/repo-{i:02d}",
                    "description": f"Open source repo #{i:02d}",
                    "stargazers_count": 100 + i,
                    "forks_count": 10 + i,
                    "language": "Python",
                    "topics": ["tool"],
                    "license": {"spdx_id": "MIT"},
                },
            }
            for i in range(31)
        ]

        def fake_gh(args: list[str], *, timeout: float = 30.0):
            if args == ["api", "user"]:
                return {"id": 701099, "login": "self_dev", "name": "Self Dev"}
            if args[0] == "api" and args[1].startswith("user/starred?"):
                import urllib.parse as _up

                q = _up.parse_qs(_up.urlsplit(args[1]).query)
                page = int((q.get("page") or ["1"])[0])
                per_page = int((q.get("per_page") or ["30"])[0])
                start = (page - 1) * per_page
                return repos[start : start + per_page]
            if args[0] == "api" and args[1].startswith("repos/open-org/") and args[1].endswith("/readme"):
                rname = args[1].split("/")[2]
                md = f"# README for {rname}\n\nFull documentation body for {rname}.\n"
                return {"encoding": "base64", "content": _b64.b64encode(md.encode("utf-8")).decode("ascii")}
            if args[0] == "api" and args[1].startswith("repos/open-org/"):
                rname = args[1].split("/")[2]
                return {
                    "full_name": f"open-org/{rname}",
                    "owner": {"login": "open-org"},
                    "html_url": f"https://github.com/open-org/{rname}",
                    "description": f"Open source {rname}",
                    "stargazers_count": 150,
                    "forks_count": 20,
                    "language": "Python",
                    "topics": ["tool"],
                    "license": {"spdx_id": "MIT"},
                }
            raise AssertionError(f"Unexpected gh args: {args}")

        def runner(spec, action, params=None, settings=None, **kw):
            with (
                mock.patch.object(gh_conn, "_find_cli_binary", return_value="/opt/homebrew/bin/gh"),
                mock.patch.object(gh_conn, "_run_gh_json", side_effect=fake_gh),
            ):
                resp = gh_conn.handle_request({"action": action, "params": params or {}, "settings": settings or {}})
            if not resp.get("ok"):
                raise RuntimeError(str(resp))
            return resp["data"]

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            storage = Storage(AppConfig(data_dir=root / "lib"))
            eng1 = SyncEngine(
                storage,
                connectors_dir=default_connectors_dir(home=root),
                home=root,
                sleep_fn=lambda _s: None,
                runner_fn=runner,
            )
            eng1.update_connector_config("github-stars", {"enabled": True})
            eng1.auth_poll("github-stars")
            r1 = eng1.sync_connector("github-stars")
            self.assertEqual(r1["added"], 31)
            self.assertEqual(r1["details_enriched"], 15)
            self.assertEqual(r1["details_pending"], 16)

            # Verify zero rows in sync_pending_details have requires_token=1
            with storage.connect() as conn:
                req_tok_cnt = conn.execute(
                    "SELECT COUNT(*) FROM sync_pending_details WHERE connector_id='github-stars' AND requires_token != 0"
                ).fetchone()[0]
            self.assertEqual(req_tok_cnt, 0)

            # Recreate a brand-new SyncEngine (simulating full app restart with wiped RAM caches)
            eng2 = SyncEngine(
                storage,
                connectors_dir=default_connectors_dir(home=root),
                home=root,
                sleep_fn=lambda _s: None,
                runner_fn=runner,
            )
            r2 = eng2.sync_connector("github-stars")
            self.assertEqual(r2["added"], 0)
            self.assertEqual(r2["details_enriched"], 15)
            self.assertEqual(r2["details_pending"], 1)

            r3 = eng2.sync_connector("github-stars")
            self.assertEqual(r3["added"], 0)
            self.assertEqual(r3["details_enriched"], 1)
            self.assertEqual(r3["details_pending"], 0)

            all_items = storage.list_items(platform="github", limit=50)
            self.assertEqual(len(all_items), 31)
            for row in all_items:
                full_item = storage.get_item(row["id"])
                assert full_item is not None
                self.assertIn("# README for repo-", full_item["raw_text"])


if __name__ == "__main__":
    unittest.main()
