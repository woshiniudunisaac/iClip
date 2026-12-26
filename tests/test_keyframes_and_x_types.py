"""Offline unit tests for video keyframes contact sheet extraction, visual fusion structuring, and X 5-genre classification."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from favbrain.ai_cli import UNTRUSTED_CLOSE, UNTRUSTED_OPEN, update_ai_config
from favbrain.ai_engine import (
    _embed_keyframes_into_structured_md,
    ensure_video_keyframes,
    structure_item_with_cli,
)
from favbrain.config import AppConfig
from favbrain.connectors import discover_connectors
from favbrain.ingest import ingest_url
from favbrain.storage import Storage
from favbrain.sync_engine import SyncEngine, _normalize_candidate
from favbrain.transcribe import (
    MAX_KEYFRAMES_GRID_BYTES,
    _find_cli_binary,
    extract_video_keyframes_grid,
    get_item_keyframes_grid_path,
    parse_item_source_meta,
    resolve_keyframes_grid_path,
    transcribe_video_item,
)
from favbrain.x_extractor import (
    classify_x_content_types,
    enrich_x_payload,
    transcribe_x_video_to_archive,
)


def _fake_public_resolver(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


def _generate_synthetic_mp4(dest: Path, *, duration_sec: int = 3) -> Path:
    ffmpeg = _find_cli_binary("ffmpeg")
    if not ffmpeg:
        raise unittest.SkipTest("ffmpeg is required for real keyframes grid test")
    cmd = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=duration={int(duration_sec)}:size=640x360:rate=25",
        "-pix_fmt",
        "yuv420p",
        str(dest),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    if proc.returncode != 0 or not dest.is_file() or dest.stat().st_size == 0:
        raise RuntimeError(f"Failed to generate synthetic MP4: {proc.stderr}")
    return dest


class TestKeyframesAndXTypes(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name).resolve()
        self.storage = Storage(AppConfig(data_dir=self.root / "data"))
        self.captured_file = self.root / "captured_prompts.jsonl"
        self.mock_cli = self.root / "mock_visual_cli.py"
        self.mock_cli.write_text(
            f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path
prompt = sys.stdin.read()
with Path({str(self.captured_file)!r}).open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"prompt": prompt}}, ensure_ascii=False) + "\\n")
if "纯画面/少口播视频视觉融合精读" in prompt:
    print("# 视觉融合精读\\n\\n## 画面步骤\\n- VISUAL_FUSION_OK")
elif "视觉关键帧补充参考" in prompt:
    print("# 双融合精读\\n\\n## 口播与画面核对\\n- DUAL_FUSION_OK")
else:
    print("# 常规结构化\\n\\n- PLAIN_OK")
""",
            encoding="utf-8",
        )
        self.mock_cli.chmod(0o755)
        update_ai_config(
            self.storage,
            {
                "enabled": True,
                "provider": "custom",
                "display_name": "MockVisualCLI",
                "command": sys.executable,
                "args": [str(self.mock_cli)],
                "use_stdin": True,
                "model": "mock-vision",
                "timeout_sec": 30,
            },
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _read_captured_prompts(self) -> list[str]:
        if not self.captured_file.is_file():
            return []
        return [
            json.loads(line)["prompt"]
            for line in self.captured_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def test_extract_video_keyframes_grid_real_ffmpeg_and_safety_guards(self) -> None:
        mp4_3s = _generate_synthetic_mp4(self.root / "sample_3s.mp4", duration_sec=3)
        archive_dir = self.storage.config.data_dir / "archive"

        res_3s = extract_video_keyframes_grid(mp4_3s, archive_dir, item_id=101)
        self.assertTrue(res_3s["ok"], res_3s)
        self.assertEqual(res_3s["rel_path"], "101_grid.jpg")
        self.assertEqual(res_3s["frame_count"], 6)
        self.assertEqual(res_3s["grid"], "2x3")
        out_path = Path(res_3s["abs_path"])
        self.assertTrue(out_path.is_file())
        self.assertEqual(out_path.parent.name, "keyframes")
        raw_bytes = out_path.read_bytes()
        self.assertEqual(raw_bytes[:3], b"\xff\xd8\xff")
        self.assertGreater(len(raw_bytes), 512)
        self.assertLessEqual(len(raw_bytes), MAX_KEYFRAMES_GRID_BYTES)

        # Single frames frame_01.jpg..frame_06.jpg saved under archive/keyframes/<item_id>/
        frames_3s = res_3s.get("keyframes_frames") or []
        self.assertEqual(len(frames_3s), 6, frames_3s)
        for expected_idx, fentry in enumerate(frames_3s, start=1):
            self.assertEqual(fentry["index"], expected_idx)
            self.assertEqual(fentry["rel_path"], f"101/frame_{expected_idx:02d}.jpg")
            self.assertRegex(fentry["ts"], r"^\d{2}:\d{2}(?::\d{2})?$")
            fpath = archive_dir / "keyframes" / fentry["rel_path"]
            self.assertTrue(fpath.is_file(), f"missing {fpath}")
            self.assertEqual(fpath.read_bytes()[:3], b"\xff\xd8\xff")

        # Longer (>12s) synthetic video produces 3x3 (9-frame) grid under 350 KB
        mp4_15s = _generate_synthetic_mp4(self.root / "sample_15s.mp4", duration_sec=15)
        res_15s = extract_video_keyframes_grid(mp4_15s, archive_dir, item_id=102)
        self.assertTrue(res_15s["ok"], res_15s)
        self.assertEqual(res_15s["rel_path"], "102_grid.jpg")
        self.assertEqual(res_15s["frame_count"], 9)
        self.assertEqual(res_15s["grid"], "3x3")
        out_15s = Path(res_15s["abs_path"])
        self.assertEqual(out_15s.read_bytes()[:3], b"\xff\xd8\xff")
        self.assertLessEqual(out_15s.stat().st_size, MAX_KEYFRAMES_GRID_BYTES)

        # Safe path resolution blocks traversal and symlinks
        self.assertEqual(resolve_keyframes_grid_path(self.storage, "101_grid.jpg"), out_path.resolve())
        self.assertIsNone(resolve_keyframes_grid_path(self.storage, "../101_grid.jpg"))
        self.assertIsNone(resolve_keyframes_grid_path(self.storage, "sub/101_grid.jpg"))
        sym = archive_dir / "keyframes" / "999_grid.jpg"
        sym.symlink_to(out_path)
        self.assertIsNone(resolve_keyframes_grid_path(self.storage, "999_grid.jpg"))

        # Audio-only WAV returns ok=False cleanly
        wav_path = self.root / "audio_only.wav"
        ffmpeg = _find_cli_binary("ffmpeg")
        assert ffmpeg is not None
        subprocess.run(
            [ffmpeg, "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "1", str(wav_path)],
            check=True,
        )
        res_wav = extract_video_keyframes_grid(wav_path, archive_dir, item_id=103)
        self.assertFalse(res_wav["ok"])
        self.assertEqual(res_wav["error"], "no video stream")

    def test_silent_video_visual_only_structuring_not_blocked_as_caption_only(self) -> None:
        mp4_3s = _generate_synthetic_mp4(self.root / "silent_demo.mp4", duration_sec=3)
        item, _ = self.storage.upsert_item(
            url="https://www.douyin.com/video/7788990011223344556",
            platform="douyin",
            title="纯画面演示：三步完成界面动效",
            author="DesignLab",
            summary="无口播纯画面演示视频简介",
        )

        def fake_download(url: str, dest: Path, **kwargs) -> int:
            shutil.copyfile(mp4_3s, dest)
            return dest.stat().st_size

        with mock.patch("favbrain.transcribe._stream_download_media", side_effect=fake_download):
            tr = transcribe_video_item(
                self.storage,
                item,
                resolver_fn=lambda p, u: {
                    "ok": True,
                    "platform": "douyin",
                    "audio_url": "https://cdn.example.net/demo.mp4",
                    "video_url": "https://cdn.example.net/demo.mp4",
                    "subtitle_text": "",
                    "duration_sec": 3,
                    "method": "douyin_dtk",
                },
                transcriber_fn=lambda media_file, tmp_dir: "# Transcript\n\n- `[00:00]` 太短了\n",
            )

        self.assertFalse(tr["ok"])
        self.assertEqual(tr["transcript_status"], "visual_only")
        self.assertTrue(tr["has_keyframes"])
        expected_rel = f"{item['id']}_grid.jpg"
        self.assertEqual(tr["keyframes_grid"], expected_rel)

        reloaded = self.storage.get_item(item["id"], include_transcript=True)
        assert reloaded is not None
        meta = parse_item_source_meta(reloaded)
        self.assertEqual(meta["transcript_status"], "visual_only")
        self.assertEqual(meta["keyframes_grid"], expected_rel)
        self.assertTrue(meta["has_keyframes"])
        kf_path = get_item_keyframes_grid_path(reloaded, self.storage)
        self.assertIsNotNone(kf_path)
        assert kf_path is not None

        # Structuring must NOT block as caption_only; must run visual_keyframes fusion without re-downloading
        with mock.patch("favbrain.transcribe.transcribe_video_item") as m_retrans:
            sres = structure_item_with_cli(self.storage, item["id"], force=True)
        self.assertEqual(m_retrans.call_count, 0)
        self.assertTrue(sres["ok"])
        self.assertFalse(sres["blocked"])
        self.assertEqual(sres["source_kind"], "visual_keyframes")
        self.assertEqual(sres["transcript_status"], "visual_keyframes")
        self.assertTrue(sres["has_keyframes"])
        self.assertEqual(sres["keyframes_grid"], expected_rel)
        self.assertIn("VISUAL_FUSION_OK", sres["structured_md"])

        final_meta = parse_item_source_meta(sres["item"])
        self.assertEqual(final_meta["structure_source_kind"], "visual_keyframes")
        self.assertEqual(final_meta["transcript_status"], "visual_keyframes")

        prompts = self._read_captured_prompts()
        self.assertEqual(len(prompts), 1)
        self.assertIn(str(kf_path), prompts[0])
        # Trusted keyframes path must appear BEFORE the untrusted data fence (outside untrusted raw_text)
        data_fence_pos = prompts[0].rindex(UNTRUSTED_OPEN)
        self.assertLess(prompts[0].index(str(kf_path)), data_fence_pos)
        self.assertNotIn(str(kf_path), prompts[0][data_fence_pos : prompts[0].rindex(UNTRUSTED_CLOSE)])

    def test_full_transcript_plus_keyframes_dual_fusion_and_honest_caption_gate(self) -> None:
        mp4_3s = _generate_synthetic_mp4(self.root / "spoken_demo.mp4", duration_sec=3)
        spoken_full = (
            "# Transcript\n\n"
            "- `[00:00]` 今天我们用三分钟完整拆解本地化知识库的关键架构设计，先看数据存储和全文检索，再看如何结合关键帧画面验证演示细节，最后给出一份可直接复用的核对清单，确保每一步都真实可追溯。\n"
        )
        item, _ = self.storage.upsert_item(
            url="https://www.douyin.com/video/7788990011223344999",
            platform="douyin",
            title="口播+画面双融合演示",
            author="TechTalk",
            summary="简短简介",
        )
        tr = transcribe_video_item(
            self.storage,
            item,
            local_media_path=mp4_3s,
            transcriber_fn=lambda media_file, tmp_dir: spoken_full,
        )
        self.assertTrue(tr["ok"])
        self.assertEqual(tr["transcript_status"], "full")
        self.assertTrue(tr["has_keyframes"])
        expected_rel = f"{item['id']}_grid.jpg"
        self.assertEqual(tr["keyframes_grid"], expected_rel)

        sres = structure_item_with_cli(self.storage, item["id"], force=True)
        self.assertTrue(sres["ok"])
        self.assertFalse(sres["blocked"])
        self.assertEqual(sres["source_kind"], "transcript")
        self.assertEqual(sres["transcript_status"], "full")
        self.assertTrue(sres["has_keyframes"])
        self.assertIn("DUAL_FUSION_OK", sres["structured_md"])

        prompts = self._read_captured_prompts()
        self.assertEqual(len(prompts), 1)
        self.assertIn("本地化知识库的关键架构设计", prompts[0])
        self.assertIn(expected_rel, prompts[0])

        # Control: video with NEITHER transcript NOR keyframes is still strictly blocked as caption_only
        no_kf_item, _ = self.storage.upsert_item(
            url="https://www.douyin.com/video/7788990011223344000",
            platform="douyin",
            title="无口播也无关键帧",
            summary="只有简介",
        )
        with mock.patch(
            "favbrain.transcribe.transcribe_video_item",
            return_value={"ok": False, "transcript_status": "caption_only", "reason": "offline"},
        ):
            blocked = structure_item_with_cli(self.storage, no_kf_item["id"], force=True)
        self.assertTrue(blocked["blocked"])
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["transcript_status"], "caption_only")

    def test_sync_engine_auto_structure_proceeds_for_visual_only_keyframes(self) -> None:
        mp4_3s = _generate_synthetic_mp4(self.root / "sync_visual.mp4", duration_sec=3)
        item, _ = self.storage.upsert_item(
            url="https://www.douyin.com/video/7788990011223344777",
            platform="douyin",
            title="同步自动视觉精读测试",
            summary="纯画面演示",
        )

        def fake_sync_transcribe(st: Storage, row: dict) -> dict:
            return transcribe_video_item(
                st,
                row,
                local_media_path=mp4_3s,
                transcriber_fn=lambda media_file, tmp_dir: "# Transcript\n\n- `[00:00]` 短\n",
            )

        engine = SyncEngine(self.storage, connectors_dir=None, transcribe_fn=fake_sync_transcribe)
        engine._post_pending_ids.append(item["id"])
        with mock.patch(
            "favbrain.ai_cli.get_ai_config",
            return_value={
                "enabled": True,
                "provider": "custom",
                "display_name": "MockVisualCLI",
                "command": sys.executable,
                "args": [str(self.mock_cli)],
                "use_stdin": True,
                "model": "mock-vision",
                "timeout_sec": 30,
                "auto_classify": False,
                "auto_structure": True,
            },
        ):
            engine._run_post_process_loop()

        updated = self.storage.get_item(item["id"], include_transcript=True)
        assert updated is not None
        self.assertIn("VISUAL_FUSION_OK", updated["structured_md"])
        meta = parse_item_source_meta(updated)
        self.assertEqual(meta["transcript_status"], "visual_keyframes")
        self.assertEqual(meta["structure_source_kind"], "visual_keyframes")

    def test_classify_x_content_types_five_genres_and_compound_labels(self) -> None:
        # 5 pure single genres
        self.assertEqual(classify_x_content_types({"has_article": True}), ("article", ["article"]))
        self.assertEqual(classify_x_content_types({"has_video": True}), ("video", ["video"]))
        self.assertEqual(classify_x_content_types({"has_quote": True}), ("quote", ["quote"]))
        self.assertEqual(classify_x_content_types({"external_links": ["https://example.org"]}), ("link", ["link"]))
        self.assertEqual(classify_x_content_types({}), ("post", ["post"]))
        self.assertEqual(classify_x_content_types(None), ("post", ["post"]))

        # Priority: article > video > quote > link > post
        self.assertEqual(
            classify_x_content_types({"has_quote": True, "has_video": True}),
            ("video", ["video", "quote"]),
        )
        self.assertEqual(
            classify_x_content_types(
                {
                    "article_title": "Long Essay",
                    "videos": [{"url": "https://video.twimg.com/v.mp4", "duration_sec": 12}],
                    "quoted_url": "https://x.com/bob/status/1",
                    "external_links": [{"url": "https://github.com/example/repo"}],
                }
            ),
            ("article", ["article", "video", "quote", "link"]),
        )
        self.assertEqual(
            classify_x_content_types({"quoted_handle": "bob", "expanded_links_count": 1}),
            ("quote", ["quote", "link"]),
        )
        self.assertEqual(
            classify_x_content_types({"video_duration_sec": 24, "external_links": ["https://example.org/a"]}),
            ("video", ["video", "link"]),
        )

    def test_x_types_persisted_via_ingest_sync_and_x_video_keyframes_fusion(self) -> None:
        # 1) enrich_x_payload + ingest_url persists x_content_type & x_types
        fx_payload = {
            "code": 200,
            "tweet": {
                "id": "199000111222",
                "url": "https://x.com/alice/status/199000111222",
                "text": "Demo clip quoting Bob",
                "author": {"name": "Alice", "screen_name": "alice"},
                "quote": {
                    "id": "199000000111",
                    "url": "https://x.com/bob/status/199000000111",
                    "text": "Original thesis",
                    "author": {"name": "Bob", "screen_name": "bob"},
                },
                "media": {
                    "videos": [
                        {
                            "url": "https://video.twimg.com/ext_tw_video/1/vid.mp4",
                            "duration": 10,
                            "thumbnail_url": "https://pbs.twimg.com/thumb.jpg",
                        }
                    ]
                },
            },
        }

        def fake_fetcher(url: str, *, timeout: float, max_bytes: int, resolver=None):
            return url, "application/json", json.dumps(fx_payload).encode("utf-8")

        enriched = enrich_x_payload(
            {"url": "https://x.com/alice/status/199000111222"},
            fetch_network=True,
            expand_links=False,
            resolver=_fake_public_resolver,
            fetcher=fake_fetcher,
        )
        self.assertEqual(enriched["raw_metadata"]["x_content_type"], "video")
        self.assertEqual(enriched["raw_metadata"]["x_types"], ["video", "quote"])
        self.assertEqual(enriched["source_meta"]["x_content_type"], "video")
        self.assertEqual(enriched["source_meta"]["x_types"], ["video", "quote"])

        with mock.patch("favbrain.ingest.enrich_x_payload", return_value=enriched):
            ing = ingest_url(
                self.storage,
                "https://x.com/alice/status/199000111222",
                fetch_network=True,
                transcribe_audio=False,
            )
        ing_meta = parse_item_source_meta(ing["item"])
        self.assertEqual(ing_meta["x_content_type"], "video")
        self.assertEqual(ing_meta["x_types"], ["video", "quote"])

        # 2) SyncEngine _normalize_candidate auto-computes x_content_type & x_types from x-bookmarks-ro payload
        x_spec = discover_connectors(None, include_builtins=True).by_id()["x-bookmarks-ro"]
        norm_res = _normalize_candidate(
            {
                "url": "https://x.com/carol/status/199000222333",
                "work_key": "x:199000222333",
                "title": "X Article + Link",
                "raw_metadata": {
                    "has_article": True,
                    "article_title": "Deep Dive",
                    "external_links": [{"url": "https://example.org/doc"}],
                },
            },
            x_spec,
            now_us=1_700_000_000_000_000,
        )
        assert norm_res is not None
        rec, _tok = norm_res
        self.assertEqual(rec["source_meta"]["x_content_type"], "article")
        self.assertEqual(rec["source_meta"]["x_types"], ["article", "link"])

        # 3) X native video (has_video=True) runs keyframes grid + visual fusion structuring cleanly
        mp4_3s = _generate_synthetic_mp4(self.root / "x_native_demo.mp4", duration_sec=3)
        x_item = ing["item"]

        def fake_dl(url: str, dest: Path, **kwargs) -> int:
            shutil.copyfile(mp4_3s, dest)
            return dest.stat().st_size

        with mock.patch("favbrain.transcribe._stream_download_media", side_effect=fake_dl):
            x_tr = transcribe_x_video_to_archive(
                self.storage,
                x_item["id"],
                videos=enriched["videos"],
                tweet_url=x_item["url"],
                title=x_item["title"],
                transcriber_fn=lambda media_file, tmp_dir: "# Transcript\n\n- `[00:00]` silent\n",
                resolver=_fake_public_resolver,
            )

        self.assertFalse(x_tr["ok"])
        self.assertEqual(x_tr["transcript_status"], "visual_only")
        self.assertTrue(x_tr["has_keyframes"])
        self.assertEqual(x_tr["keyframes_grid"], f"{x_item['id']}_grid.jpg")

        x_struct = structure_item_with_cli(self.storage, x_item["id"], force=True)
        self.assertTrue(x_struct["ok"])
        self.assertFalse(x_struct["blocked"])
        self.assertEqual(x_struct["prompt_key"], "x_structure")
        self.assertEqual(x_struct["source_kind"], "visual_keyframes")
        self.assertEqual(x_struct["transcript_status"], "visual_keyframes")
        self.assertTrue(x_struct["has_keyframes"])
        self.assertIn("VISUAL_FUSION_OK", x_struct["structured_md"])

    def test_inline_keyframes_persisted_and_embedded_into_structured_md(self) -> None:
        mp4_3s = _generate_synthetic_mp4(self.root / "inline_demo.mp4", duration_sec=3)
        spoken_full = (
            "# Transcript\n\n"
            "- `[00:00]` 第一部分讲解如何把复杂视频拆成清晰的三段结构，先看核心结论，再看具体操作步骤，最后总结避坑与复用模板，确保每一步都真实可复现。\n"
            "- `[00:15]` 第二部分补充关键画面与口播的对照方法，以及如何在离线本地知识库里保留完整逐字稿与单帧截图以便后续随时回溯复查。\n"
        )
        item, _ = self.storage.upsert_item(
            url="https://www.douyin.com/video/7788990011223344888",
            platform="douyin",
            title="段落内联关键帧自动嵌入测试",
            author="InlineDemo",
            summary="测试简介",
        )
        tr = transcribe_video_item(
            self.storage,
            item,
            local_media_path=mp4_3s,
            transcriber_fn=lambda media_file, tmp_dir: spoken_full,
        )
        self.assertTrue(tr["ok"])
        self.assertEqual(len(tr.get("keyframes_frames") or []), 6)

        reloaded = self.storage.get_item(item["id"], include_transcript=True)
        assert reloaded is not None
        meta = parse_item_source_meta(reloaded)
        self.assertEqual(len(meta.get("keyframes_frames") or []), 6)
        self.assertEqual(meta["keyframes_frames"][0]["rel_path"], f"{item['id']}/frame_01.jpg")
        self.assertEqual(meta["keyframes_frames"][5]["rel_path"], f"{item['id']}/frame_06.jpg")

        # structure_item_with_cli embeds all 6 single frames beneath H2/H3 sections
        sres = structure_item_with_cli(self.storage, item["id"], force=True)
        self.assertTrue(sres["ok"])
        md = sres["structured_md"]
        for i in range(1, 7):
            self.assertIn(f"(/api/assets/keyframes/{item['id']}/frame_{i:02d}.jpg)", md)
            self.assertIn(f"· 帧 #{i}](", md)

        # Pure helper spreads frames across H2/H3 sections, never inside code blocks, and is idempotent
        sample_md = (
            "## 第一章 背景\n\n这是背景段落。\n\n"
            "### 1.1 示例\n\n```python\nprint('keep code intact')\n```\n\n"
            "## 第二章 实操\n\n第一步演示。\n\n"
            "## 第三章 总结\n\n收尾要点。"
        )
        frames = [
            {"index": 1, "ts": "00:10", "rel_path": "9/frame_01.jpg"},
            {"index": 2, "ts": "00:30", "rel_path": "9/frame_02.jpg"},
            {"index": 3, "ts": "00:55", "rel_path": "9/frame_03.jpg"},
        ]
        embedded = _embed_keyframes_into_structured_md(sample_md, frames)
        self.assertIn("![关键画面 00:10 · 帧 #1](/api/assets/keyframes/9/frame_01.jpg)", embedded)
        self.assertIn("![关键画面 00:30 · 帧 #2](/api/assets/keyframes/9/frame_02.jpg)", embedded)
        self.assertIn("![关键画面 00:55 · 帧 #3](/api/assets/keyframes/9/frame_03.jpg)", embedded)
        self.assertIn("```python\nprint('keep code intact')\n```", embedded)
        # Idempotent: calling again does not duplicate images
        self.assertEqual(_embed_keyframes_into_structured_md(embedded, frames), embedded)

        # Verify each frame is placed IMMEDIATELY beneath its corresponding ## heading (before the first paragraph)
        lines = embedded.splitlines()
        for h_text, expected_url in (
            ("## 第一章 背景", "/api/assets/keyframes/9/frame_01.jpg"),
            ("## 第二章 实操", "/api/assets/keyframes/9/frame_02.jpg"),
            ("## 第三章 总结", "/api/assets/keyframes/9/frame_03.jpg"),
        ):
            h_idx = lines.index(h_text)
            self.assertEqual(lines[h_idx + 1], "")
            self.assertIn(expected_url, lines[h_idx + 2], f"Expected {expected_url} right under {h_text}, got: {lines[h_idx:h_idx+5]}")

    def test_restructure_auto_backfills_missing_keyframes_and_degrades_safely(self) -> None:
        mp4_3s = _generate_synthetic_mp4(self.root / "backfill_demo.mp4", duration_sec=3)
        spoken_full = (
            "# Transcript\n\n"
            "- `[00:00]` 这是一段老视频的完整口播逐字稿，之前只做了文字转写，本地没有抽过单帧关键帧，现在重跑结构化时应当自动补抽 6 张单帧并插到章节标题正下方。\n"
            "- `[00:12]` 第二部分补充具体实践步骤、风险边界和可复用检查清单，确保全链路无需重复跑 Whisper 语音转写即可补全关键帧。\n"
        )
        # Override mock CLI to output 3 clear H2 sections so we can assert exact heading placement
        self.mock_cli.write_text(
            "#!/usr/bin/env python3\n"
            "import sys\n"
            "_ = sys.stdin.read()\n"
            "print('## 第一节 背景\\n\\n第一节正文。\\n\\n## 第二节 实操\\n\\n第二节正文。\\n\\n## 第三节 总结\\n\\n第三节正文。')\n",
            encoding="utf-8",
        )
        self.mock_cli.chmod(0o755)

        item, _ = self.storage.upsert_item(
            url="https://www.douyin.com/video/7788990011223344666",
            platform="douyin",
            title="老视频重跑结构化自动补抽关键帧测试",
            author="BackfillDemo",
            summary="已有逐字稿但缺少单帧关键帧",
        )
        self.storage.save_transcript(item["id"], spoken_full)
        kf_dir_item = self.storage.config.data_dir / "archive" / "keyframes" / str(item["id"])
        self.assertFalse((kf_dir_item / "frame_01.jpg").exists())

        dl_calls = {"count": 0}

        def fake_dl(url: str, dest: Path, **kwargs) -> int:
            dl_calls["count"] += 1
            shutil.copyfile(mp4_3s, dest)
            return dest.stat().st_size

        with (
            mock.patch(
                "favbrain.transcribe.resolve_video_media_url",
                return_value={
                    "ok": True,
                    "platform": "douyin",
                    "video_url": "https://cdn.example.net/backfill.mp4",
                    "audio_url": "https://cdn.example.net/backfill.mp4",
                    "headers": {},
                },
            ),
            mock.patch("favbrain.transcribe._stream_download_media", side_effect=fake_dl),
            mock.patch("favbrain.transcribe.transcribe_video_item", side_effect=AssertionError("Must not re-run Whisper ASR")),
        ):
            sres = structure_item_with_cli(self.storage, item["id"], force=True)

        self.assertTrue(sres["ok"])
        self.assertEqual(dl_calls["count"], 1)
        self.assertTrue(sres["keyframes_backfill"]["ok"])
        self.assertTrue(sres["keyframes_backfill"]["extracted"])
        self.assertTrue(sres["has_keyframes"])
        self.assertEqual(sres["keyframes_grid"], f"{item['id']}_grid.jpg")
        for i in range(1, 7):
            self.assertTrue((kf_dir_item / f"frame_{i:02d}.jpg").is_file())
            self.assertIn(f"/api/assets/keyframes/{item['id']}/frame_{i:02d}.jpg", sres["structured_md"])

        # Verify frames appear immediately beneath ## headings (never after section body paragraphs)
        md_lines = sres["structured_md"].splitlines()
        h1_idx = md_lines.index("## 第一节 背景")
        self.assertIn(f"/api/assets/keyframes/{item['id']}/frame_01.jpg", md_lines[h1_idx + 2])

        # Second call reuses existing single frames at zero cost (0 downloads)
        reuse_res = ensure_video_keyframes(self.storage, item["id"])
        self.assertTrue(reuse_res["ok"])
        self.assertTrue(reuse_res["reused"])
        self.assertFalse(reuse_res["extracted"])
        self.assertEqual(dl_calls["count"], 1)

        # Graceful degradation: when remote video resolve fails, structuring still succeeds cleanly
        fail_item, _ = self.storage.upsert_item(
            url="https://www.bilibili.com/video/BV1offlinekf99",
            platform="bilibili",
            title="离线失败优雅降级测试",
            author="OfflineAuthor",
        )
        self.storage.save_transcript(fail_item["id"], spoken_full)
        with mock.patch(
            "favbrain.transcribe.resolve_video_media_url",
            return_value={"ok": False, "error": "network unavailable"},
        ):
            fail_sres = structure_item_with_cli(self.storage, fail_item["id"], force=True)
        self.assertTrue(fail_sres["ok"])
        self.assertFalse(fail_sres["blocked"])
        self.assertIn("## 第一节 背景", fail_sres["structured_md"])
        self.assertFalse(fail_sres["keyframes_backfill"]["ok"])
        self.assertIn("network unavailable", fail_sres["keyframes_backfill"]["reason"])

        # Non-video item is skipped cleanly
        web_item, _ = self.storage.upsert_item(
            url="https://example.org/plain-article",
            platform="web",
            title="纯文章条目",
            raw_text="正文内容",
        )
        skip_res = ensure_video_keyframes(self.storage, web_item["id"])
        self.assertFalse(skip_res["ok"])
        self.assertTrue(skip_res["skipped"])
        self.assertEqual(skip_res["reason"], "not_video_item")


if __name__ == "__main__":
    unittest.main()
