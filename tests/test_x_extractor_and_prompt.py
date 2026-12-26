"""Offline unit tests for X/Twitter compound extractor and x_structure prompt routing."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from favbrain.ai_cli import get_ai_prompt, list_ai_prompts, reset_ai_prompt, save_ai_prompt
from favbrain.ai_engine import _extract_raw_for_structure, structure_item_with_cli
from favbrain.config import AppConfig
from favbrain.ingest import detect_platform, ingest_url
from favbrain.security import SSRFError
from favbrain.storage import Storage
from favbrain.x_extractor import (
    SECTION_ARTICLE,
    SECTION_LINKS,
    SECTION_MAIN,
    SECTION_QUOTE,
    SECTION_VIDEO,
    enrich_x_payload,
    expand_external_links,
    fetch_x_status_data,
    parse_x_status_url,
    transcribe_x_video_to_archive,
)


def _fake_public_resolver(host: str, port: int) -> list[str]:
    if host in ("127.0.0.1", "localhost", "169.254.169.254", "10.0.0.1", "192.168.1.1"):
        return [host if host != "localhost" else "127.0.0.1"]
    return ["93.184.216.34"]


class TestXExtractorAndPrompt(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name) / "data"
        self.storage = Storage(AppConfig(self.data_dir))
        self.mock_cli = Path(self.tmp.name) / "mock_x_cli.py"
        self.mock_cli.write_text(
            """#!/usr/bin/env python3
import sys
prompt = sys.stdin.read()
if "CUSTOM_X_OVERRIDE_TOKEN" in prompt:
    print("# Custom X Result\\n\\nCUSTOM_X_OVERRIDE_TOKEN")
elif "主推核心结论与英文原话对照" in prompt and "观点归因：引用原推 vs 转发者点评" in prompt:
    print("# X 精读｜Mock\\n\\n## 1. 主推核心结论与英文原话对照\\nOK\\n\\nHAS_TRANSCRIPT=" + str("TRANSCRIPT_MARKER_77" in prompt))
else:
    print("# Generic Structure\\n\\nNOT_X_PROMPT")
""",
            encoding="utf-8",
        )
        self.mock_cli.chmod(0o755)
        from favbrain.ai_cli import update_ai_config

        update_ai_config(
            self.storage,
            {
                "enabled": True,
                "provider": "custom",
                "display_name": "MockXCLI",
                "command": sys.executable,
                "args": [str(self.mock_cli)],
                "use_stdin": True,
                "model": "mock-x",
                "timeout_sec": 30,
            },
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_parse_x_status_url_and_platform_detection(self) -> None:
        self.assertEqual(detect_platform("https://x.com/alice/status/188001"), "x")
        self.assertEqual(detect_platform("https://twitter.com/i/web/status/987654"), "x")
        self.assertEqual(detect_platform("https://fxtwitter.com/bob/status/42"), "x")
        self.assertEqual(parse_x_status_url("https://x.com/alice/status/188001?s=20"), ("alice", "188001"))
        self.assertEqual(parse_x_status_url("https://twitter.com/i/web/status/987654"), ("i", "987654"))
        self.assertIsNone(parse_x_status_url("https://x.com/alice"))
        self.assertIsNone(parse_x_status_url("https://example.com/alice/status/123"))

    def test_compound_fxtwitter_extraction_links_ssrf_and_metadata(self) -> None:
        fx_payload = {
            "code": 200,
            "tweet": {
                "id": "1888000111222",
                "url": "https://x.com/alice/status/1888000111222",
                "text": "Short preview",
                "raw_text": {
                    "text": "Shipping our local-first toolkit today! https://t.co/abc https://t.co/def http://127.0.0.1:8080/internal",
                    "facets": [
                        {"type": "url", "original": "https://t.co/abc", "replacement": "https://github.com/example/toolkit"},
                        {"type": "url", "original": "https://t.co/def", "replacement": "https://example.org/blog/release"},
                    ],
                },
                "author": {
                    "name": "Alice Dev",
                    "screen_name": "alice",
                    "url": "https://x.com/alice",
                },
                "created_at": "Mon Dec 22 01:00:00 +0000 2026",
                "likes": 1200,
                "bookmarks": 450,
                "retweets": 210,
                "replies": 34,
                "views": 98000,
                "article": {
                    "title": "Deep Dive: Zero-Key Pipelines",
                    "content": {
                        "blocks": [
                            {"type": "header-two", "text": "Why Local First"},
                            {"type": "unstyled", "text": "Because ownership matters more than convenience."},
                        ]
                    },
                },
                "quote": {
                    "id": "1887999000111",
                    "url": "https://x.com/bob/status/1887999000111",
                    "text": "Local indexing beats cloud lock-in every time.",
                    "author": {"name": "Bob Builder", "screen_name": "bob"},
                    "media": {"photos": [{"url": "https://pbs.twimg.com/media/q1.jpg"}]},
                    "quote": {
                        "text": "Nested quote must NOT recurse",
                        "author": {"name": "Charlie", "screen_name": "charlie"},
                    },
                },
                "media": {
                    "videos": [
                        {
                            "url": "https://video.twimg.com/ext_tw_video/1/pu/vid/demo.mp4",
                            "duration": 42,
                            "thumbnail_url": "https://pbs.twimg.com/thumb/demo.jpg",
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            },
        }
        fetched_urls: list[str] = []

        def fake_fetcher(url: str, *, timeout: float, max_bytes: int, resolver=None):
            fetched_urls.append(url)
            if url.startswith("https://api.fxtwitter.com/"):
                return url, "application/json", json.dumps(fx_payload).encode("utf-8")
            if url == "https://github.com/example/toolkit":
                html = "<html><head><title>example/toolkit</title></head><body><p>" + ("A" * 1600) + "</p></body></html>"
                return url, "text/html", html.encode("utf-8")
            if url == "https://example.org/blog/release":
                html = "<html><head><title>Release Notes</title></head><body><p>Zero-key release details.</p></body></html>"
                return url, "text/html", html.encode("utf-8")
            raise AssertionError(f"Unexpected network fetch (SSRF or leak): {url}")

        res = enrich_x_payload(
            {"url": "https://x.com/alice/status/1888000111222"},
            fetch_network=True,
            expand_links=True,
            max_links=2,
            max_link_chars=1200,
            resolver=_fake_public_resolver,
            fetcher=fake_fetcher,
        )

        raw = res["raw_text"]
        self.assertIn(SECTION_MAIN, raw)
        self.assertIn(SECTION_ARTICLE, raw)
        self.assertIn("Deep Dive: Zero-Key Pipelines", raw)
        self.assertIn("## Why Local First", raw)
        self.assertIn(SECTION_QUOTE, raw)
        self.assertIn("Bob Builder (@bob)", raw)
        self.assertNotIn("Nested quote must NOT recurse", raw)
        self.assertIn(SECTION_LINKS, raw)
        self.assertIn("example/toolkit", raw)
        self.assertIn("Release Notes", raw)
        self.assertIn(SECTION_VIDEO, raw)
        self.assertIn("42s", raw)

        # Ensure external link excerpt was capped at ~1200 chars (+ optional ellipsis).
        self.assertLessEqual(raw.count("A"), 1205)

        # Ensure SSRF internal URL was blocked and never fetched.
        self.assertNotIn("http://127.0.0.1:8080/internal", fetched_urls)
        meta = res["raw_metadata"]
        self.assertTrue(meta["has_quote"])
        self.assertEqual(meta["quoted_handle"], "bob")
        self.assertTrue(meta["has_video"])
        self.assertEqual(meta["video_duration_sec"], 42)
        self.assertTrue(meta["has_article"])
        self.assertEqual(meta["expanded_links_count"], 2)
        self.assertEqual(meta["metrics"]["likes"], 1200)
        self.assertEqual(meta["metrics"]["collects"], 450)
        self.assertEqual(meta["metrics"]["shares"], 210)
        self.assertEqual(meta["metrics"]["comments"], 34)
        self.assertEqual(meta["metrics"]["views"], 98000)

    def test_ssrf_internal_links_blocked_explicitly(self) -> None:
        called: list[str] = []

        def fail_if_called(url: str, *, timeout: float, max_bytes: int, resolver=None):
            called.append(url)
            raise AssertionError(f"Should never fetch blocked URL: {url}")

        expanded, blocked = expand_external_links(
            [
                "http://127.0.0.1:9000/admin",
                "http://169.254.169.254/latest/meta-data",
                "http://192.168.1.1/router",
            ],
            resolver=_fake_public_resolver,
            fetcher=fail_if_called,
        )
        self.assertEqual(expanded, [])
        self.assertEqual(called, [])
        self.assertEqual(len(blocked), 3)

    def test_provider_fallback_fxtwitter_to_vxtwitter_to_syndication(self) -> None:
        calls: list[str] = []

        def vx_only_fetcher(url: str, *, timeout: float, max_bytes: int, resolver=None):
            calls.append(url)
            if "fxtwitter.com" in url:
                raise RuntimeError("fxtwitter 502")
            if "vxtwitter.com" in url:
                return (
                    url,
                    "application/json",
                    json.dumps(
                        {
                            "tweetID": "555",
                            "tweetURL": "https://x.com/carol/status/555",
                            "user_name": "Carol",
                            "user_screen_name": "carol",
                            "text": "VxTwitter fallback succeeded!",
                            "likes": 88,
                            "retweets": 12,
                            "replies": 4,
                        }
                    ).encode("utf-8"),
                )
            raise AssertionError(f"Unexpected third hop: {url}")

        data, errs = fetch_x_status_data(
            "https://x.com/carol/status/555",
            resolver=_fake_public_resolver,
            fetcher=vx_only_fetcher,
        )
        self.assertEqual(data["source_provider"], "vxtwitter")
        self.assertEqual(data["author"], "Carol (@carol)")
        self.assertEqual(data["metrics"]["likes"], 88)
        self.assertEqual(len(errs), 1)
        self.assertEqual(len(calls), 2)

        def synd_only_fetcher(url: str, *, timeout: float, max_bytes: int, resolver=None):
            if "cdn.syndication.twimg.com" in url:
                return (
                    url,
                    "application/json",
                    json.dumps(
                        {
                            "id_str": "777",
                            "text": "Syndication fallback works",
                            "user": {"name": "Dave", "screen_name": "dave"},
                            "favorite_count": 19,
                            "conversation_count": 3,
                        }
                    ).encode("utf-8"),
                )
            raise RuntimeError("upstream down")

        sdata, serrs = fetch_x_status_data(
            "https://x.com/dave/status/777",
            resolver=_fake_public_resolver,
            fetcher=synd_only_fetcher,
        )
        self.assertEqual(sdata["source_provider"], "syndication")
        self.assertEqual(sdata["metrics"]["likes"], 19)
        self.assertEqual(len(serrs), 2)

    def test_video_transcription_graceful_degradation_and_success(self) -> None:
        item, _ = self.storage.upsert_item(
            url="https://x.com/alice/status/999",
            platform="x",
            title="Video Tweet",
            raw_text="[主推原文]\nWatch this clip",
        )
        videos = [
            {
                "url": "https://video.twimg.com/ext/sample.mp4",
                "duration_sec": 35,
                "thumbnail_url": "https://pbs.twimg.com/thumb.jpg",
            }
        ]
        # 1. No local Whisper backend -> graceful degradation, never crashes.
        with mock.patch("favbrain.x_extractor.detect_local_asr_backend", return_value=None):
            deg = transcribe_x_video_to_archive(
                self.storage,
                item["id"],
                videos=videos,
                tweet_url="https://x.com/alice/status/999",
                title="Video Tweet",
                resolver=_fake_public_resolver,
            )
        self.assertFalse(deg["ok"])
        self.assertEqual(deg["method"], "unavailable")
        self.assertEqual(deg["duration_sec"], 35)
        self.assertIn("35s", deg["message"])

        # 2. With transcriber_fn & mocked download -> saves transcript via favbrain.transcribe.
        def fake_transcribe_media(storage, item_id, *, title="", audio_url=None, local_media_path=None, **kw):
            rel = storage.save_transcript(item_id, "# Transcript\n\n- `[00:00]` TRANSCRIPT_MARKER_77")
            return {"ok": True, "method": "custom", "transcript_path": rel, "chars": 40, "message": "ok"}

        with mock.patch("favbrain.x_extractor.transcribe_media_to_archive", side_effect=fake_transcribe_media):
            ok_res = transcribe_x_video_to_archive(
                self.storage,
                item["id"],
                videos=videos,
                tweet_url="https://x.com/alice/status/999",
                title="Video Tweet",
                transcriber_fn=lambda media_file, tmp_dir: "# Transcript\n\n- `[00:00]` TRANSCRIPT_MARKER_77",
                resolver=_fake_public_resolver,
            )
        self.assertTrue(ok_res["ok"])
        saved = self.storage.get_item(item["id"], include_transcript=True)
        self.assertIn("TRANSCRIPT_MARKER_77", saved["transcript_md"])

    def test_ingest_url_routes_x_platform_and_persists_metrics(self) -> None:
        fake_enriched = {
            "platform": "x",
            "title": "X Ingest Test",
            "author": "Alice (@alice)",
            "summary": "Summary here",
            "raw_text": "[主推原文]\nHello X\n\n[引用原推]\n引用作者：Bob (@bob)\nQuoted body",
            "cover_url": "https://pbs.twimg.com/cover.jpg",
            "duration_sec": 0,
            "likes": 321,
            "collects": 99,
            "shares": 45,
            "comments": 12,
            "views": 10200,
            "videos": [],
            "raw_metadata": {
                "has_quote": True,
                "quoted_handle": "bob",
                "external_links": [],
                "has_video": False,
                "x_provider": "fxtwitter",
            },
        }
        with mock.patch("favbrain.ingest.enrich_x_payload", return_value=fake_enriched):
            out = ingest_url(
                self.storage,
                "https://x.com/alice/status/20261222",
                fetch_network=True,
                transcribe_audio=False,
            )
        item = out["item"]
        self.assertEqual(item["platform"], "x")
        self.assertEqual(item["likes"], 321)
        self.assertEqual(item["collects"], 99)
        self.assertEqual(item["shares"], 45)
        self.assertEqual(item["comments"], 12)
        self.assertEqual(item["views"], 10200)
        meta = json.loads(item["source_meta_json"])
        self.assertTrue(meta["has_quote"])
        self.assertEqual(meta["quoted_handle"], "bob")

    def test_x_structure_prompt_catalog_auto_routing_and_edit_reset(self) -> None:
        prompts = list_ai_prompts(self.storage)
        keys = [p["key"] for p in prompts]
        self.assertEqual(keys[:6], ["classify", "structure", "fact_check", "storyboard", "viral_teardown", "x_structure"])

        x_prompt = get_ai_prompt(self.storage, "x_structure")
        for heading in (
            "主推核心结论与英文原话对照",
            "观点归因：引用原推 vs 转发者点评",
            "外链 / 项目 / 工具资源卡",
            "内嵌视频 / 图文补充要点",
            "信源与一手边界",
        ):
            self.assertIn(heading, x_prompt["content"])

        x_item, _ = self.storage.upsert_item(
            url="https://x.com/alice/status/33333",
            platform="x",
            title="Compound X Post",
            author="Alice (@alice)",
            raw_text=(
                "[主推原文]\nMain point\n\n"
                "[引用原推]\n引用作者：Bob (@bob)\nQuoted claim\n\n"
                "[内嵌视频逐字稿]\n检测到 1 段内嵌视频（最长时长 25s），暂未完成本地语音转写。"
            ),
        )
        self.storage.save_transcript(x_item["id"], "# Transcript\n\n- `[00:00]` TRANSCRIPT_MARKER_77")
        loaded = self.storage.get_item(x_item["id"], include_transcript=True)
        combined, _ = _extract_raw_for_structure(loaded)
        self.assertIn("[主推原文]", combined)
        self.assertIn("[引用原推]", combined)
        self.assertIn("TRANSCRIPT_MARKER_77", combined)
        self.assertNotIn("暂未完成本地语音转写", combined)

        # Auto-routes to x_structure for platform == "x".
        struct_res = structure_item_with_cli(self.storage, x_item["id"], force=True)
        self.assertEqual(struct_res["prompt_key"], "x_structure")
        self.assertIn("HAS_TRANSCRIPT=True", struct_res["structured_md"])

        # Web item still routes to generic "structure".
        web_item, _ = self.storage.upsert_item(
            url="https://example.com/article",
            platform="web",
            title="Normal Article",
            raw_text="Plain web text.",
        )
        web_res = structure_item_with_cli(self.storage, web_item["id"], force=True)
        self.assertEqual(web_res["prompt_key"], "structure")
        self.assertIn("NOT_X_PROMPT", web_res["structured_md"])

        # Editable & resettable in prompt registry.
        saved = save_ai_prompt(self.storage, "x_structure", "CUSTOM_X_OVERRIDE_TOKEN\n{{raw_text}}")
        self.assertTrue(saved["is_custom"])
        custom_res = structure_item_with_cli(self.storage, x_item["id"], force=True)
        self.assertIn("CUSTOM_X_OVERRIDE_TOKEN", custom_res["structured_md"])

        restored = reset_ai_prompt(self.storage, "x_structure")
        self.assertFalse(restored["is_custom"])
        self.assertIn("主推核心结论与英文原话对照", restored["content"])


if __name__ == "__main__":
    unittest.main()
