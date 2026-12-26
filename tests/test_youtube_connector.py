"""Offline tests for the 6th built-in YouTube Playlist connector & long-podcast subtitle/disk guards.

Domain: Built-in YouTube Playlist Connector (youtube-playlist-ro), Official Subtitle + Chapter
        Extraction, 256G Anti-Disk-Explosion Protection, Thread-Safety (BUG-208), and 50k+ char
        Long Podcast Non-Truncating Structuring.
IO: Isolated temporary directories and mocked subprocesses/HTTPS only. Zero real network, zero
    cookies, zero Keychain access, zero paid APIs.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from favbrain.ai_cli import update_ai_config
from favbrain.ai_engine import (
    _split_text_for_structure,
    ensure_video_keyframes,
    structure_item_with_cli,
)
from favbrain.builtin_connectors import BUILTIN_CONNECTOR_IDS
from favbrain.builtin_connectors.youtube import connector as yt_conn
from favbrain.config import AppConfig
from favbrain.connectors import _run_builtin_in_process, discover_connectors, run_connector_action
from favbrain.ingest import detect_platform, ingest_url
from favbrain.media_resolver import (
    extract_youtube_subtitles_and_metadata,
    format_youtube_transcript_markdown,
    parse_vtt_cues,
    select_youtube_subtitle_track,
)
from favbrain.storage import Storage
from favbrain.sync_engine import SyncEngine
from favbrain.transcribe import is_valid_full_transcript, transcribe_video_item


SAMPLE_ATOM_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
      xmlns:media="http://search.yahoo.com/mrss/"
      xmlns="http://www.w3.org/2005/Atom">
  <title>AI Long Podcasts Unlisted</title>
  <entry>
    <id>yt:video:dQw4w9WgXcQ</id>
    <yt:videoId>dQw4w9WgXcQ</yt:videoId>
    <title>Two-Hour Deep Dive on Local Agents</title>
    <author><name>Systems Podcast</name></author>
    <published>2026-12-20T10:00:00+00:00</published>
    <media:group>
      <media:description>Full discussion on local-first agents.</media:description>
      <media:thumbnail url="https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg" width="480" height="360"/>
    </media:group>
  </entry>
  <entry>
    <id>yt:video:9bZkp7q19f0</id>
    <yt:videoId>9bZkp7q19f0</yt:videoId>
    <title>Second Episode on SQLite FTS5</title>
    <author><name>Systems Podcast</name></author>
    <published>2026-12-19T08:00:00+00:00</published>
    <media:group>
      <media:description>SQLite engineering details.</media:description>
    </media:group>
  </entry>
</feed>
"""


class TestYouTubePlaylistConnectorAndSecurity(unittest.TestCase):
    def test_builtin_discovery_and_manifest_contract(self) -> None:
        self.assertIn("youtube-playlist-ro", BUILTIN_CONNECTOR_IDS)
        specs = discover_connectors().by_id()
        self.assertIn("youtube-playlist-ro", specs)
        yt = specs["youtube-playlist-ro"]
        self.assertTrue(yt.builtin)
        self.assertTrue(yt.read_only)
        self.assertEqual(yt.platform, "youtube")
        self.assertEqual(yt.auth_mode, "none")
        self.assertEqual(yt.capabilities, frozenset(("health", "list_favorites", "fetch_detail")))
        field = next((f for f in yt.settings_schema if f.key == "playlist_urls"), None)
        assert field is not None
        self.assertEqual(field.type, "string")
        self.assertTrue(field.multiline)
        self.assertGreaterEqual(field.max_length or 0, 2000)
        self.assertEqual(detect_platform("https://music.youtube.com/playlist?list=PL9876501298abcd"), "youtube")

    def test_rejects_private_wl_and_ll_with_chinese_guidance(self) -> None:
        bad_inputs = (
            "WL",
            "wl",
            "LL",
            "ll",
            "https://www.youtube.com/playlist?list=WL",
            "https://www.youtube.com/playlist?list=LL",
            "https://youtube.com/watch?v=dQw4w9WgXcQ&list=WL",
            "https://m.youtube.com/playlist?list=LL&si=abc",
        )
        for raw in bad_inputs:
            with self.subTest(raw=raw):
                resp = yt_conn.handle_request(
                    {"action": "list_favorites", "params": {}, "settings": {"playlist_urls": raw}}
                )
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], "FAV_UNSUPPORTED")
                self.assertFalse(resp["error"]["retryable"])
                self.assertIn("稍后观看", resp["error"]["message"])
                self.assertIn("不列出", resp["error"]["message"])

                h_resp = yt_conn.handle_request(
                    {"action": "health", "params": {}, "settings": {"playlist_urls": raw}}
                )
                self.assertFalse(h_resp["ok"])
                self.assertEqual(h_resp["error"]["code"], "FAV_UNSUPPORTED")

    def test_strict_domain_ssrf_and_command_injection_blocking(self) -> None:
        blocked_cases = [
            ("https://evil.example.com/playlist?list=PL9876501298abcdef", "HOST_BLOCKED"),
            ("https://youtube.com.evil.com/playlist?list=PL9876501298abcdef", "HOST_BLOCKED"),
            ("http://127.0.0.1:8080/playlist?list=PL9876501298abcdef", "HOST_BLOCKED"),
            ("file:///etc/passwd", "URL_BLOCKED"),
            ("javascript:alert(1)", "URL_BLOCKED"),
            ("https://user:pass@www.youtube.com/playlist?list=PL9876501298abcdef", "URL_BLOCKED"),
            ("https://www.youtube.com/playlist?list=short", "INVALID_ID"),
            ("https://www.youtube.com/playlist?list=PL98765;rm%20-rf", "INVALID_ID"),
            ("--exec=whoami", "INVALID_ID"),
            ("PL9876501298;cat /etc/passwd", "URL_BLOCKED"),
        ]
        for raw, expected_code in blocked_cases:
            with self.subTest(raw=raw):
                resp = yt_conn.handle_request(
                    {"action": "list_favorites", "params": {}, "settings": {"playlist_urls": raw}}
                )
                self.assertFalse(resp["ok"])
                self.assertEqual(resp["error"]["code"], expected_code)

        # Allowed hosts & bare ID parsing
        parsed = yt_conn.parse_playlist_inputs(
            {
                "playlist_urls": (
                    "https://youtube.com/playlist?list=PL1111111111aaaa\n"
                    "https://www.youtube.com/playlist?list=PL2222222222bbbb, "
                    "https://m.youtube.com/playlist?list=PL3333333333cccc\n"
                    "https://music.youtube.com/playlist?list=PL4444444444dddd\n"
                    "https://youtu.be/dQw4w9WgXcQ?list=PL5555555555eeee, PL6666666666ffff"
                )
            },
            {},
        )
        self.assertEqual(
            parsed,
            [
                "PL1111111111aaaa",
                "PL2222222222bbbb",
                "PL3333333333cccc",
                "PL4444444444dddd",
                "PL5555555555eeee",
                "PL6666666666ffff",
            ],
        )

    def test_ytdlp_primary_multi_playlist_merge_dedup_and_separator(self) -> None:
        captured_cmds: list[list[str]] = []
        sleep_calls = 0

        class _FakeProc:
            def __init__(self, payload: dict) -> None:
                self.returncode = 0
                self._out = json.dumps(payload, ensure_ascii=False).encode("utf-8")

            def communicate(self, timeout=None):
                return self._out, b""

        def fake_popen(cmd, **kwargs):
            self.assertIs(kwargs.get("shell"), False)
            captured_cmds.append(list(cmd))
            # Verify strict -- separator, --flat-playlist, --dump-single-json, and ZERO cookies/download flags
            self.assertIn("--flat-playlist", cmd)
            self.assertIn("--dump-single-json", cmd)
            self.assertIn("--", cmd)
            sep_idx = cmd.index("--")
            self.assertEqual(sep_idx, len(cmd) - 2)
            for arg in cmd:
                self.assertNotIn("cookies", arg.lower())
            url = cmd[-1]
            if "PLaaaaaaaaaa1111" in url:
                return _FakeProc(
                    {
                        "title": "Podcast List A",
                        "entries": [
                            {
                                "id": "dQw4w9WgXcQ",
                                "title": "Shared Long Podcast",
                                "channel": "Host A",
                                "duration": 7400,
                                "upload_date": "20261220",
                            },
                            {
                                "id": "abcdefghijk",
                                "title": "Unique Episode A",
                                "uploader": "Host A2",
                                "duration": 3600,
                                "upload_date": "20261219",
                            },
                            {"id": "98765012981", "title": "[Deleted video]"},
                        ],
                    }
                )
            return _FakeProc(
                {
                    "title": "Podcast List B",
                    "entries": [
                        {
                            "id": "dQw4w9WgXcQ",
                            "title": "Shared Long Podcast Duplicate",
                            "channel": "Host A",
                            "duration": 7400,
                        },
                        {
                            "id": "zyxwvutsrqp",
                            "title": "Unique Episode B",
                            "channel": "Host B",
                            "duration": 5400,
                            "upload_date": "20261218",
                        },
                    ],
                }
            )

        def fake_sleep() -> None:
            nonlocal sleep_calls
            sleep_calls += 1

        with (
            mock.patch.object(yt_conn, "_find_cli_binary", return_value="/opt/homebrew/bin/yt-dlp"),
            mock.patch.object(yt_conn.subprocess, "Popen", side_effect=fake_popen),
            mock.patch.object(yt_conn, "_sleep_between_playlists", side_effect=fake_sleep),
        ):
            resp = yt_conn.handle_request(
                {
                    "action": "list_favorites",
                    "params": {"limit": 10},
                    "settings": {
                        "playlist_urls": "https://www.youtube.com/playlist?list=PLaaaaaaaaaa1111\nPLbbbbbbbbbb2222"
                    },
                }
            )

        self.assertTrue(resp["ok"], resp)
        data = resp["data"]
        self.assertEqual(len(captured_cmds), 2)
        self.assertEqual(sleep_calls, 1)  # polite serial backoff between playlist 1 and playlist 2
        self.assertEqual(data["playlists_synced"], 2)
        self.assertEqual(data["engines_used"], ["yt-dlp"])
        self.assertTrue(data["ordered_favorites"])
        self.assertFalse(data["collected_at_supported"])
        items = data["items"]
        self.assertEqual(len(items), 3)  # deduplicated dQw4w9WgXcQ & skipped [Deleted video]
        self.assertEqual(
            [it["canonical_url"] for it in items],
            [
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "https://www.youtube.com/watch?v=abcdefghijk",
                "https://www.youtube.com/watch?v=zyxwvutsrqp",
            ],
        )
        self.assertEqual(items[0]["cover_url"], "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg")
        self.assertEqual(items[0]["duration_sec"], 7400)
        self.assertEqual(items[0]["published_at"], "2026-12-20")
        self.assertEqual(items[0]["raw_metadata"]["playlist_id"], "PLaaaaaaaaaa1111")

    def test_atom_rss_automatic_fallback_when_ytdlp_missing_or_timeout(self) -> None:
        seen_rss_urls: list[str] = []

        def fake_https_get(url: str, *, allow_hosts=None, timeout=12.0) -> str:
            seen_rss_urls.append(url)
            self.assertEqual(allow_hosts, frozenset(("www.youtube.com",)))
            return SAMPLE_ATOM_RSS

        # Case 1: yt-dlp missing -> automatic fallback to Atom RSS
        with (
            mock.patch.object(yt_conn, "_find_cli_binary", return_value=None),
            mock.patch.object(yt_conn, "_https_get_text", side_effect=fake_https_get),
        ):
            resp = yt_conn.handle_request(
                {
                    "action": "list_favorites",
                    "params": {},
                    "settings": {"playlist_url": "PLfallback987650"},
                }
            )
        self.assertTrue(resp["ok"], resp)
        self.assertEqual(resp["data"]["engines_used"], ["atom_rss"])
        self.assertEqual(len(resp["data"]["items"]), 2)
        self.assertEqual(resp["data"]["items"][0]["canonical_url"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(resp["data"]["items"][0]["author"], "Systems Podcast")
        self.assertEqual(
            seen_rss_urls,
            ["https://www.youtube.com/feeds/videos.xml?playlist_id=PLfallback987650"],
        )

        # Case 2: yt-dlp times out -> automatic fallback to Atom RSS
        with (
            mock.patch.object(yt_conn, "_fetch_playlist_via_ytdlp", side_effect=RuntimeError("TIMEOUT:timed out")),
            mock.patch.object(yt_conn, "_https_get_text", side_effect=fake_https_get),
        ):
            resp2 = yt_conn.handle_request(
                {
                    "action": "list_favorites",
                    "params": {},
                    "settings": {"playlist_urls": "PLfallback987650"},
                }
            )
        self.assertTrue(resp2["ok"], resp2)
        self.assertEqual(resp2["data"]["engines_used"], ["atom_rss"])

        # Case 3: DTD/ENTITY XML rejected fail-closed
        with self.assertRaises(RuntimeError):
            yt_conn._parse_atom_rss_xml("<!DOCTYPE foo [<!ENTITY xxe SYSTEM 'file:///etc/passwd'>]><feed/>", "PL9876501298")

    def test_concurrent_thread_safety_no_stdio_mutation(self) -> None:
        sentinel_in = io.StringIO("")
        sentinel_out = io.StringIO()
        saved_in, saved_out = sys.stdin, sys.stdout
        sys.stdin, sys.stdout = sentinel_in, sentinel_out
        in_id, out_id = id(sys.stdin), id(sys.stdout)
        errors: list[str] = []
        spec = discover_connectors().by_id()["youtube-playlist-ro"]

        try:
            with (
                mock.patch.object(yt_conn, "_find_cli_binary", return_value=None),
                mock.patch.object(yt_conn, "_https_get_text", return_value=SAMPLE_ATOM_RSS),
            ):
                def worker(idx: int) -> None:
                    for j in range(15):
                        pid = f"PLThreadSafe{idx:02d}{j:02d}"
                        res = _run_builtin_in_process(
                            spec,
                            "list_favorites",
                            {
                                "protocol_version": 1,
                                "action": "list_favorites",
                                "params": {"limit": 5},
                                "settings": {"playlist_urls": pid},
                            },
                            timeout=5.0,
                            cancel_event=None,
                        )
                        if len(res.get("items") or []) != 2:
                            errors.append(f"thread {idx} iter {j} unexpected items: {res!r}")
                        if id(sys.stdin) != in_id or id(sys.stdout) != out_id:
                            errors.append("stdio mutated")

                threads = [threading.Thread(target=worker, args=(t,)) for t in range(6)]
                for th in threads:
                    th.start()
                for th in threads:
                    th.join(timeout=15)
            leaked = sentinel_out.getvalue()
        finally:
            sys.stdin, sys.stdout = saved_in, saved_out

        self.assertEqual(errors, [])
        self.assertEqual(leaked, "")

    def test_sync_engine_end_to_end_incremental_dedup_and_detail_enrichment(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            storage = Storage(AppConfig(data_dir=root / "lib"))
            engine = SyncEngine(storage, connectors_dir=None, home=root, sleep_fn=lambda _s: None)
            engine.update_connector_config(
                "youtube-playlist-ro",
                {"enabled": True, "settings": {"playlist_urls": "https://www.youtube.com/playlist?list=PLsyncTest987650"}},
            )

            sample_detail_md = (
                "# Transcript: Two-Hour Deep Dive on Local Agents\n\n"
                "## [00:00] Opening\n\n"
                + ("这里是一段非常完整清晰的中文播客官方字幕正文内容，包含核心论据与工程实践细节。" * 6)
            )

            def fake_yt_detail(url: str, **_kwargs):
                return {
                    "ok": True,
                    "available": True,
                    "platform": "youtube",
                    "video_id": url.split("v=")[-1],
                    "url": url,
                    "canonical_url": url,
                    "title": "Two-Hour Deep Dive on Local Agents",
                    "author": "Systems Podcast",
                    "summary": "Podcast description",
                    "description": "Podcast description",
                    "raw_text": "Podcast description",
                    "cover_url": f"https://i.ytimg.com/vi/{url.split('v=')[-1]}/hqdefault.jpg",
                    "published_at": "2026-12-20",
                    "duration_sec": 7400,
                    "chapters": [{"start_time": 0.0, "title": "Opening"}],
                    "chapter_count": 1,
                    "subtitle_kind": "manual",
                    "subtitle_lang": "zh-Hans",
                    "subtitle_text": "",
                    "transcript_md": sample_detail_md,
                    "has_valid_subtitles": True,
                    "audio_url": "",
                    "video_url": "",
                    "method": "youtube_subtitles_manual",
                    "error": "",
                }

            with (
                mock.patch.object(sys, "frozen", True, create=True),
                mock.patch.object(yt_conn, "_find_cli_binary", return_value=None),
                mock.patch.object(yt_conn, "_https_get_text", return_value=SAMPLE_ATOM_RSS),
                mock.patch("favbrain.media_resolver.extract_youtube_subtitles_and_metadata", side_effect=fake_yt_detail),
            ):
                r1 = engine.sync_connector("youtube-playlist-ro")
                self.assertEqual(r1["added"], 2)
                self.assertEqual(r1["details_enriched"], 2)

                # Second incremental sync with identical playlist must deduplicate to 0 added
                r2 = engine.sync_connector("youtube-playlist-ro")
                self.assertEqual(r2["added"], 0)
                self.assertEqual(len(storage.list_items(platform="youtube", limit=10)), 2)

            items = storage.list_items(platform="youtube", limit=10)
            self.assertEqual(len(items), 2)
            full_item = storage.get_item(items[0]["id"], include_transcript=True)
            assert full_item is not None
            self.assertTrue(full_item["has_transcript"])
            self.assertIn("## [00:00] Opening", full_item["transcript_md"])
            self.assertEqual(full_item["source_meta"].get("subtitle_kind"), "manual")
            self.assertEqual(full_item["source_meta"].get("playlist_id"), "PLsyncTest987650")


class TestYouTubeSubtitlesChaptersAndDiskProtection(unittest.TestCase):
    def test_subtitle_priority_manual_over_auto_and_language_order(self) -> None:
        # Manual en beats auto zh-Hans!
        info_manual_en = {
            "subtitles": {"en": [{"ext": "vtt"}]},
            "automatic_captions": {"zh-Hans": [{"ext": "vtt"}], "en": [{"ext": "vtt"}]},
        }
        self.assertEqual(select_youtube_subtitle_track(info_manual_en), ("manual", "en"))

        # Within manual subtitles: zh-Hans > zh-CN > zh-Hant > zh > en-US > en
        info_manual_multi = {
            "subtitles": {
                "en": [{"ext": "vtt"}],
                "zh-Hant": [{"ext": "vtt"}],
                "zh-CN": [{"ext": "vtt"}],
                "zh-Hans": [{"ext": "vtt"}],
            }
        }
        self.assertEqual(select_youtube_subtitle_track(info_manual_multi), ("manual", "zh-Hans"))

        info_manual_cn = {"subtitles": {"en-US": [{"ext": "vtt"}], "zh-CN": [{"ext": "vtt"}]}}
        self.assertEqual(select_youtube_subtitle_track(info_manual_cn), ("manual", "zh-CN"))

        # Auto fallback follows same priority order
        info_auto_only = {
            "subtitles": {},
            "automatic_captions": {"fr": [{"ext": "vtt"}], "en": [{"ext": "vtt"}], "zh-Hant": [{"ext": "vtt"}]},
        }
        self.assertEqual(select_youtube_subtitle_track(info_auto_only), ("auto", "zh-Hant"))

        # Empty / live_chat only -> None
        self.assertEqual(select_youtube_subtitle_track({"subtitles": {"live_chat": [{"ext": "json"}]}}), (None, None))

    def test_vtt_cleaning_rolling_dedup_and_chapter_alignment(self) -> None:
        rolling_vtt = """WEBVTT
Kind: captions
Language: zh-Hans

NOTE
This is a multiline note block
that must be removed completely.

00:00:01.000 --> 00:00:03.500 align:start position:0%
欢迎<00:00:01.500><c>来到</c><00:00:02.000><c>本期</c>两小时深度播客

00:00:03.500 --> 00:00:06.000 align:start position:0%
欢迎来到本期两小时深度播客
今天我们系统拆解本地优先知识库架构设计。

00:00:06.000 --> 00:00:08.500
今天我们系统拆解本地优先知识库架构设计。
以及为什么必须优先提取官方字幕而不是下载视频。

00:15:02.000 --> 00:15:08.000
<b>第二章开始</b>：在 256G 笔记本上绝对不能为了看字幕去下载几个 GB 的视频文件。

01:15:30.000 --> 01:15:38.000
第三章深入讨论两小时长播客如何按章节分段精读并且保留完整原话与逻辑链条不丢字。
"""
        cues, saw_markup = parse_vtt_cues(rolling_vtt)
        self.assertTrue(saw_markup)
        self.assertEqual(len(cues), 5)
        joined_cues = "\n".join(txt for _, txt in cues)
        self.assertNotIn("WEBVTT", joined_cues)
        self.assertNotIn("<c>", joined_cues)
        self.assertNotIn("<b>", joined_cues)
        self.assertNotIn("multiline note block", joined_cues)
        # Adjacent rolling duplicate line must appear exactly once
        self.assertEqual(joined_cues.count("欢迎来到本期两小时深度播客"), 1)
        self.assertEqual(joined_cues.count("今天我们系统拆解本地优先知识库架构设计。"), 1)

        chapters = [
            {"start_time": 0, "title": "开场与架构背景"},
            {"start_time": 900, "title": "256G 磁盘防爆盘红线"},
            {"start_time": 4500, "title": "超长播客章节不截断"},
        ]
        md = format_youtube_transcript_markdown(rolling_vtt, title="深度播客", chapters=chapters)
        self.assertIn("## [00:00] 开场与架构背景", md)
        self.assertIn("## [15:00] 256G 磁盘防爆盘红线", md)
        self.assertIn("## [01:15:00] 超长播客章节不截断", md)
        self.assertTrue(is_valid_full_transcript(md))
        self.assertIn("绝对不能为了看字幕去下载几个 GB", md)
        self.assertIn("保留完整原话与逻辑链条不丢字", md)

    def test_disk_protection_zero_media_download_zero_whisper_and_skip_keyframes(self) -> None:
        long_vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:09.000\n" + (
            "这是一段超过八十个有效汉字的真实官方字幕内容，验证系统绝对不会下载视频或音频文件，也绝不会调用本地语音转写。" * 2
        )
        fake_meta = {
            "id": "dQw4w9WgXcQ",
            "title": "Two Hour Podcast With Official Subtitles",
            "channel": "DeepTalks",
            "duration": 7800,
            "upload_date": "20261221",
            "description": "Short description only.",
            "chapters": [
                {"start_time": 0, "title": "Intro"},
                {"start_time": 3600, "title": "Hour Two Deep Dive"},
            ],
            "subtitles": {"zh-Hans": [{"ext": "vtt"}]},
            "automatic_captions": {"en": [{"ext": "vtt"}]},
            "formats": [
                {"url": "https://cdn.example.net/huge_2gb_video.mp4", "vcodec": "avc1", "acodec": "mp4a"},
                {"url": "https://cdn.example.net/huge_200mb_audio.m4a", "vcodec": "none", "acodec": "mp4a"},
            ],
        }

        with (
            mock.patch("favbrain.media_resolver._find_cli_binary", return_value="/opt/homebrew/bin/yt-dlp"),
            mock.patch("favbrain.media_resolver.fetch_youtube_metadata", return_value=fake_meta),
            mock.patch("favbrain.media_resolver.download_youtube_subtitle_text", return_value=long_vtt),
        ):
            res = extract_youtube_subtitles_and_metadata("https://www.youtube.com/watch?v=dQw4w9WgXcQ")

        self.assertTrue(res["ok"])
        self.assertTrue(res["has_valid_subtitles"])
        self.assertEqual(res["audio_url"], "")
        self.assertEqual(res["video_url"], "")
        self.assertEqual(res["subtitle_kind"], "manual")
        self.assertEqual(res["subtitle_lang"], "zh-Hans")
        self.assertIn("## [00:00] Intro", res["transcript_md"])

        # Transcribing & ingesting & ensuring keyframes MUST NEVER download media or invoke Whisper!
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            storage = Storage(AppConfig(data_dir=Path(tmp) / "lib"))
            with (
                mock.patch("favbrain.media_resolver._find_cli_binary", return_value="/opt/homebrew/bin/yt-dlp"),
                mock.patch("favbrain.media_resolver.fetch_youtube_metadata", return_value=fake_meta),
                mock.patch("favbrain.media_resolver.download_youtube_subtitle_text", return_value=long_vtt),
                mock.patch("favbrain.transcribe._stream_download_media", side_effect=AssertionError("MUST NOT DOWNLOAD MEDIA")),
                mock.patch("favbrain.transcribe.detect_local_asr_backend", side_effect=AssertionError("MUST NOT INVOKE WHISPER")),
                mock.patch("favbrain.transcribe.extract_video_keyframes_grid", side_effect=AssertionError("MUST NOT EXTRACT KEYFRAMES")),
            ):
                item, _ = storage.upsert_item(
                    url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                    platform="youtube",
                    title="Two Hour Podcast",
                    duration_sec=7800,
                )
                tr = transcribe_video_item(storage, item)
                self.assertTrue(tr["ok"], tr)
                self.assertEqual(tr["transcript_status"], "full")
                self.assertEqual(tr["method"], "subtitles")

                # ensure_video_keyframes MUST skip remote download on YouTube!
                kf = ensure_video_keyframes(storage, item["id"])
                self.assertFalse(kf["ok"])
                self.assertTrue(kf["skipped"])
                self.assertEqual(kf["reason"], "youtube_skip_remote_keyframe_download")

                # ingest_url on YouTube with valid subtitles also downloads 0 bytes of media!
                with mock.patch("favbrain.ingest.validate_public_url"):
                    ing = ingest_url(storage, "https://www.youtube.com/watch?v=dQw4w9WgXcQ", fetch_network=True)
                self.assertTrue(ing["transcription"]["ok"])
                self.assertEqual(ing["item"]["audio_url"], "")

        # Long YouTube podcast (>=30m) WITHOUT subtitles must ALSO omit audio_url & video_url (256G guard)
        no_sub_long_meta = {**fake_meta, "subtitles": {}, "automatic_captions": {}}
        with (
            mock.patch("favbrain.media_resolver._find_cli_binary", return_value="/opt/homebrew/bin/yt-dlp"),
            mock.patch("favbrain.media_resolver.fetch_youtube_metadata", return_value=no_sub_long_meta),
        ):
            res_no_sub = extract_youtube_subtitles_and_metadata("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertFalse(res_no_sub["has_valid_subtitles"])
        self.assertEqual(res_no_sub["audio_url"], "")
        self.assertEqual(res_no_sub["video_url"], "")
        self.assertIn("保护本地磁盘", res_no_sub["error"])

    def test_super_long_50k_chaptered_podcast_structuring_no_truncation(self) -> None:
        """A 50,000+ Chinese char 2-hour YouTube podcast with 40 chapters must structure completely without truncation."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            storage = Storage(AppConfig(data_dir=root / "lib"))
            captured_prompts_file = root / "prompts.jsonl"
            mock_cli = root / "mock_long_cli.py"
            mock_cli.write_text(
                f"""#!/usr/bin/env python3
import json, re, sys
from pathlib import Path
prompt = sys.stdin.read()
with Path({str(captured_prompts_file)!r}).open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"len": len(prompt), "prompt": prompt}}, ensure_ascii=False) + "\\n")
chapters = re.findall(r"## \\[\\d{{2}}:\\d{{2}}(?::\\d{{2}})?\\] [^\\n]+", prompt)
first_ch = chapters[0] if chapters else "NO_CHAPTER"
last_ch = chapters[-1] if chapters else "NO_CHAPTER"
print(f"### 精读段落\\n- 覆盖章节数: {{len(chapters)}}\\n- 首章: {{first_ch}}\\n- 末章: {{last_ch}}")
""",
                encoding="utf-8",
            )
            mock_cli.chmod(0o755)
            update_ai_config(
                storage,
                {
                    "enabled": True,
                    "provider": "custom",
                    "display_name": "MockLongCLI",
                    "command": sys.executable,
                    "args": [str(mock_cli)],
                    "use_stdin": True,
                    "model": "mock-long",
                    "timeout_sec": 30,
                },
            )

            # Build a realistic 52,000+ char chaptered 2.5-hour podcast transcript (40 chapters)
            chapter_blocks: list[str] = ["# Transcript: 150-Minute AI Systems Podcast"]
            for i in range(1, 41):
                ts_sec = (i - 1) * 225
                h, rem = divmod(ts_sec, 3600)
                m, s = divmod(rem, 60)
                ts_label = f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
                body = (
                    f"第{i:02d}章核心观点_MARKER_{i:02d}："
                    + ("我们围绕真实工程权衡、延迟预算、成本结构与可验证实践案例展开深入讨论，确保每一段推理都有一手数据支撑。" * 24)
                )
                chapter_blocks.append(f"## [{ts_label}] 章节{i:02d}深度议题\n\n{body}")
            transcript_50k = "\n\n".join(chapter_blocks) + "\n"
            self.assertGreater(len(transcript_50k), 50000)

            # Verify chapter-aligned splitting covers 100% of text without cutting mid-heading
            chunks, covered_end = _split_text_for_structure(transcript_50k)
            self.assertGreaterEqual(len(chunks), 3)
            self.assertEqual(covered_end, len(transcript_50k.strip()))
            for idx, ch_txt in enumerate(chunks[1:], start=2):
                self.assertTrue(ch_txt.startswith("## ["), f"Chunk {idx} should align on chapter heading")

            item, _ = storage.upsert_item(
                url="https://www.youtube.com/watch?v=LongPod1234",
                platform="youtube",
                title="150-Minute AI Systems Podcast",
                author="FoundersTalk",
                summary="仅20字短视频简介",
                duration_sec=9000,
            )
            storage.save_transcript(item["id"], transcript_50k)

            with mock.patch("favbrain.transcribe._stream_download_media", side_effect=AssertionError("NO VIDEO DOWNLOAD")):
                res = structure_item_with_cli(storage, item["id"], force=True)

            self.assertTrue(res["ok"])
            self.assertFalse(res["blocked"])
            self.assertEqual(res["source_kind"], "transcript")
            self.assertFalse(res["partial_coverage"])
            self.assertEqual(res["remaining_chars"], 0)
            self.assertEqual(res["covered_chars"], res["source_chars"])
            self.assertGreaterEqual(res["chunk_count"], 3)
            # Final structured output must cover both Chapter 01 AND Chapter 40 (never truncated to intro/blurb!)
            self.assertIn("章节01深度议题", res["structured_md"])
            self.assertIn("章节40深度议题", res["structured_md"])
            prompts = [
                json.loads(line)["prompt"]
                for line in captured_prompts_file.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            self.assertEqual(len(prompts), res["chunk_count"])
            combined_prompts = "\n".join(prompts)
            self.assertIn("第01章核心观点_MARKER_01", combined_prompts)
            self.assertIn("第40章核心观点_MARKER_40", combined_prompts)


if __name__ == "__main__":
    unittest.main()
