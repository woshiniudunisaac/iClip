"""Tests for platform+folder stacked filtering, X 5-type filtering, keyframes route, and upgraded UI contracts.

Domain: Storage Queries, Safe Local Asset Route, and Reader/Filter UI
IO: Isolated temporary SQLite libraries and loopback HTTP server; zero external requests.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error
import urllib.request
import zlib

from favbrain.config import AppConfig
from favbrain.server import WEB_DIR, create_server
from favbrain.storage import Storage

ROOT = Path(__file__).resolve().parents[1]


def _make_png() -> bytes:
    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    raw = b"\x00" + bytes((40, 120, 220)) * 4
    ihdr = struct.pack(">IIBBBBB", 4, 1, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def _make_minimal_jpeg() -> bytes:
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"


def _make_minimal_webp() -> bytes:
    # Minimal valid RIFF/WEBP header for magic-byte validation tests
    return b"RIFF\x14\x00\x00\x00WEBPVP8 \x08\x00\x00\x00\x00\x00\x00\x00"


class UIFiltersAndKeyframesTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.data_dir = self.base / "library"
        self.storage = Storage(AppConfig(data_dir=self.data_dir))
        self.server = create_server(self.storage, host="127.0.0.1", port=0)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3.0)
        self._tmp.cleanup()

    def _get(self, path: str) -> tuple[int, dict[str, str], bytes]:
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method="GET")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return resp.status, hdrs, resp.read()
        except urllib.error.HTTPError as exc:
            hdrs = {k.lower(): v for k, v in exc.headers.items()}
            return exc.code, hdrs, exc.read()

    def _head(self, path: str) -> tuple[int, dict[str, str], bytes]:
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method="HEAD")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return resp.status, hdrs, resp.read()
        except urllib.error.HTTPError as exc:
            hdrs = {k.lower(): v for k, v in exc.headers.items()}
            return exc.code, hdrs, exc.read()

    def _get_json(self, path: str) -> tuple[int, dict]:
        code, _, raw = self._get(path)
        return code, json.loads(raw.decode("utf-8"))

    def test_platform_plus_folder_and_x_five_types_legacy_and_explicit(self) -> None:
        f_ai = self.storage.create_folder("AI工具与工程工作流")
        f_biz = self.storage.create_folder("商业模式")

        dy_ai, _ = self.storage.insert_synced_item(
            {
                "url": "https://www.douyin.com/video/101",
                "canonical_url": "https://www.douyin.com/video/101",
                "platform": "douyin",
                "title": "抖音 AI 工作流",
                "author": "A1",
            }
        )
        dy_biz, _ = self.storage.insert_synced_item(
            {
                "url": "https://www.douyin.com/video/102",
                "canonical_url": "https://www.douyin.com/video/102",
                "platform": "douyin",
                "title": "抖音 商业复盘",
                "author": "A2",
            }
        )
        xhs_ai, _ = self.storage.insert_synced_item(
            {
                "url": "https://www.xiaohongshu.com/explore/201",
                "canonical_url": "https://www.xiaohongshu.com/explore/201",
                "platform": "xiaohongshu",
                "title": "小红书 AI 笔记",
                "author": "A3",
            }
        )
        self.storage.update_item_user_fields(dy_ai["id"], folder_id=f_ai["id"])
        self.storage.update_item_user_fields(dy_biz["id"], folder_id=f_biz["id"])
        self.storage.update_item_user_fields(xhs_ai["id"], folder_id=f_ai["id"])

        # Stacked platform=douyin + folder_id=f_ai
        code, payload = self._get_json(f"/api/items?platform=douyin&folder_id={f_ai['id']}")
        self.assertEqual(code, 200)
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["items"][0]["id"], dy_ai["id"])

        # Seed 5 X items: mix of legacy (no x_content_type/x_types) and explicit multi-type
        x_article, _ = self.storage.insert_synced_item(
            {
                "url": "https://x.com/u/status/1001",
                "canonical_url": "https://x.com/u/status/1001",
                "platform": "x",
                "title": "Legacy X Article",
                "author": "@u1",
                "source_meta": {"has_article": True, "article_title": "Deep Dive"},
            }
        )
        x_video_quote, _ = self.storage.insert_synced_item(
            {
                "url": "https://x.com/u/status/1002",
                "canonical_url": "https://x.com/u/status/1002",
                "platform": "x",
                "title": "Explicit X Video + Quote",
                "author": "@u2",
                "source_meta": {"x_content_type": "video", "x_types": ["video", "quote"], "has_video": True, "has_quote": True},
            }
        )
        x_quote, _ = self.storage.insert_synced_item(
            {
                "url": "https://x.com/u/status/1003",
                "canonical_url": "https://x.com/u/status/1003",
                "platform": "x",
                "title": "Legacy X Quote",
                "author": "@u3",
                "source_meta": {"has_quote": True, "quoted_handle": "other"},
            }
        )
        x_link, _ = self.storage.insert_synced_item(
            {
                "url": "https://x.com/u/status/1004",
                "canonical_url": "https://x.com/u/status/1004",
                "platform": "x",
                "title": "Legacy X Link",
                "author": "@u4",
                "source_meta": {"external_links": ["https://example.org/post"]},
            }
        )
        x_post, _ = self.storage.insert_synced_item(
            {
                "url": "https://x.com/u/status/1005",
                "canonical_url": "https://x.com/u/status/1005",
                "platform": "x",
                "title": "Legacy X Short Post",
                "author": "@u5",
                "source_meta": {},
            }
        )
        self.storage.update_item_user_fields(x_article["id"], folder_id=f_ai["id"])
        self.storage.update_item_user_fields(x_post["id"], folder_id=f_ai["id"])

        code, x_all = self._get_json("/api/items?platform=x")
        self.assertEqual(code, 200)
        self.assertEqual(x_all["total"], 5)
        self.assertEqual(
            x_all["x_type_counts"],
            {"all": 5, "article": 1, "video": 1, "quote": 2, "link": 1, "post": 1},
        )

        # Each x_type returns exact set
        expected = {
            "article": {x_article["id"]},
            "video": {x_video_quote["id"]},
            "quote": {x_video_quote["id"], x_quote["id"]},
            "link": {x_link["id"]},
            "post": {x_post["id"]},
        }
        for xt, want_ids in expected.items():
            c, res = self._get_json(f"/api/items?platform=x&x_type={xt}")
            self.assertEqual(c, 200, xt)
            got_ids = {int(it["id"]) for it in res["items"]}
            self.assertEqual(got_ids, want_ids, f"x_type={xt}")

        # Stacked platform=x + folder_id + x_type
        c, res_combo = self._get_json(f"/api/items?platform=x&folder_id={f_ai['id']}&x_type=article")
        self.assertEqual(c, 200)
        self.assertEqual([it["id"] for it in res_combo["items"]], [x_article["id"]])
        self.assertEqual(res_combo["x_type_counts"], {"all": 2, "article": 1, "video": 0, "quote": 0, "link": 0, "post": 1})

        # Invalid x_type returns 400
        c_bad, _ = self._get_json("/api/items?platform=x&x_type=invalid_type")
        self.assertEqual(c_bad, 400)

    def test_keyframes_asset_route_security_and_item_payload(self) -> None:
        item, _ = self.storage.insert_synced_item(
            {
                "url": "https://www.douyin.com/video/5001",
                "canonical_url": "https://www.douyin.com/video/5001",
                "platform": "douyin",
                "title": "Silent Visual Demo",
                "author": "CreatorV",
                "source_meta": {"keyframes_grid": "5001_grid.jpg", "has_keyframes": True, "keyframes_count": 6},
            }
        )
        kf_dir = self.data_dir / "archive" / "keyframes"
        kf_dir.mkdir(parents=True, exist_ok=True)
        jpg_bytes = _make_minimal_jpeg()
        (kf_dir / "5001_grid.jpg").write_bytes(jpg_bytes)
        png_bytes = _make_png()
        (kf_dir / "5002_grid.png").write_bytes(png_bytes)

        # Fake text file with .jpg extension must be rejected by magic-byte check
        (kf_dir / "fake.jpg").write_text("not a jpeg", encoding="utf-8")
        # Symlink outside archive/keyframes must be rejected
        secret = self.base / "secret.jpg"
        secret.write_bytes(jpg_bytes)
        os.symlink(secret, kf_dir / "sym.jpg")

        code, detail = self._get_json(f"/api/items/{item['id']}")
        self.assertEqual(code, 200)
        self.assertEqual(detail["item"]["keyframes_url"], "/api/assets/keyframes/5001_grid.jpg")
        self.assertTrue(detail["item"]["has_keyframes"])
        self.assertEqual(detail["item"]["keyframes_count"], 6)

        # Valid JPG & PNG
        c_jpg, hdrs_jpg, body_jpg = self._get("/api/assets/keyframes/5001_grid.jpg")
        self.assertEqual(c_jpg, 200)
        self.assertEqual(hdrs_jpg.get("content-type"), "image/jpeg")
        self.assertEqual(body_jpg, jpg_bytes)

        c_png, hdrs_png, body_png = self._get("/api/assets/keyframes/5002_grid.png")
        self.assertEqual(c_png, 200)
        self.assertEqual(hdrs_png.get("content-type"), "image/png")
        self.assertEqual(body_png, png_bytes)

        # Path traversal, symlink, fake format, missing
        for bad_path, expected_codes in (
            ("/api/assets/keyframes/..%2Fsecret.jpg", (400, 404)),
            ("/api/assets/keyframes/..%5Csecret.jpg", (400, 404)),
            ("/api/assets/keyframes/sym.jpg", (404,)),
            ("/api/assets/keyframes/fake.jpg", (404,)),
            ("/api/assets/keyframes/missing.jpg", (404,)),
            ("/api/assets/keyframes/script.svg", (400,)),
        ):
            sc, _, _ = self._get(bad_path)
            self.assertIn(sc, expected_codes, f"{bad_path} -> {sc}")

    def test_enrich_synced_item_merges_x_and_keyframes_metadata(self) -> None:
        item, _ = self.storage.insert_synced_item(
            {
                "url": "https://x.com/dev/status/9001",
                "canonical_url": "https://x.com/dev/status/9001",
                "platform": "x",
                "title": "Stub tweet",
                "author": "@dev",
            }
        )
        changed = self.storage.enrich_synced_item_empty_fields(
            item["id"],
            {
                "raw_metadata": {
                    "x_content_type": "video",
                    "x_types": ["video", "quote"],
                    "has_video": True,
                    "has_quote": True,
                    "keyframes_grid": f"{item['id']}_grid.jpg",
                    "has_keyframes": True,
                }
            },
        )
        self.assertTrue(changed)
        updated = self.storage.get_item(item["id"])
        assert updated is not None
        self.assertEqual(updated["x_content_type"], "video")
        self.assertEqual(updated["x_types"], ["video", "quote"])
        self.assertEqual(updated["source_meta"].get("keyframes_grid"), f"{item['id']}_grid.jpg")

    def test_upgraded_ui_css_html_contracts(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
        js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

        self.assertIn('id="folder-filter"', html)
        self.assertIn('id="x-type-bar"', html)
        self.assertIn('id="image-lightbox"', html)
        self.assertIn("calc(17px * var(--reader-font-scale, 1))", css)
        self.assertIn("line-height: 1.88", css)
        self.assertIn("var(--pane-drawer-w, min(94vw, 1180px))", css)
        self.assertIn(':root[data-layout-vars="1"]', css)
        self.assertIn('id="resizer-sidebar"', html)
        self.assertIn('id="resizer-reader-split"', html)
        self.assertIn('id="resizer-note-chat"', html)
        self.assertIn('id="resizer-chat-messages"', html)
        self.assertIn("iclip_pane_sizes_v1", js)
        self.assertIn("width: 100vw;", css)
        self.assertIn("height: 100dvh;", css)
        self.assertIn("max-width: min(92ch, 1040px);", css)
        self.assertIn("/api/assets/keyframes/", js)
        self.assertIn('id="platform-browse-toggle"', html)
        self.assertIn(".pf-inline-keyframe", css)
        self.assertIn(".segmented-toggle", css)

    def test_keyframes_subdir_route_and_webp_security(self) -> None:
        kf_dir = self.data_dir / "archive" / "keyframes"
        sub_dir = kf_dir / "42"
        sub_dir.mkdir(parents=True, exist_ok=True)
        jpg_bytes = _make_minimal_jpeg()
        png_bytes = _make_png()
        webp_bytes = _make_minimal_webp()
        (sub_dir / "frame_01.jpg").write_bytes(jpg_bytes)
        (sub_dir / "frame_02.png").write_bytes(png_bytes)
        (sub_dir / "frame_03.webp").write_bytes(webp_bytes)
        (sub_dir / "fake.webp").write_text("not webp", encoding="utf-8")

        secret = self.base / "outside.jpg"
        secret.write_bytes(jpg_bytes)
        os.symlink(secret, sub_dir / "sym_frame.jpg")
        outside_dir = self.base / "outside_dir"
        outside_dir.mkdir(exist_ok=True)
        (outside_dir / "frame_01.jpg").write_bytes(jpg_bytes)
        os.symlink(outside_dir, kf_dir / "symdir")

        c1, h1, b1 = self._get("/api/assets/keyframes/42/frame_01.jpg")
        self.assertEqual(c1, 200)
        self.assertEqual(h1.get("content-type"), "image/jpeg")
        self.assertEqual(b1, jpg_bytes)

        c2, h2, b2 = self._get("/api/assets/keyframes/42/frame_02.png")
        self.assertEqual(c2, 200)
        self.assertEqual(h2.get("content-type"), "image/png")
        self.assertEqual(b2, png_bytes)

        c3, h3, b3 = self._get("/api/assets/keyframes/42/frame_03.webp")
        self.assertEqual(c3, 200)
        self.assertEqual(h3.get("content-type"), "image/webp")
        self.assertEqual(b3, webp_bytes)

        for bad_path, expected in (
            ("/api/assets/keyframes/42/..%2Foutside.jpg", (400, 404)),
            ("/api/assets/keyframes/..%2F42/frame_01.jpg", (400, 404)),
            ("/api/assets/keyframes/42/nested/frame_01.jpg", (400,)),
            ("/api/assets/keyframes/symdir/frame_01.jpg", (404,)),
            ("/api/assets/keyframes/42/sym_frame.jpg", (404,)),
            ("/api/assets/keyframes/42/fake.webp", (404,)),
            ("/api/assets/keyframes/42/frame_99.jpg", (404,)),
            ("/api/assets/keyframes/42/frame.svg", (400,)),
        ):
            sc, _, _ = self._get(bad_path)
            self.assertIn(sc, expected, f"{bad_path} -> {sc}")

    def test_folders_platform_scoped_counts_and_covers(self) -> None:
        f_ai = self.storage.create_folder("AI工具与工程工作流")
        f_biz = self.storage.create_folder("商业与产品")
        f_empty = self.storage.create_folder("内容增长")

        dy_ids: list[int] = []
        for idx in range(5):
            it, _ = self.storage.insert_synced_item(
                {
                    "url": f"https://www.douyin.com/video/700{idx}",
                    "canonical_url": f"https://www.douyin.com/video/700{idx}",
                    "platform": "douyin",
                    "title": f"抖音AI作品 {idx}",
                    "author": "CreatorD",
                    "cover_url": f"https://example.invalid/dy_{idx}.jpg",
                }
            )
            self.storage.update_item_user_fields(it["id"], folder_id=f_ai["id"], is_read=(idx >= 2))
            dy_ids.append(int(it["id"]))

        xhs_ai, _ = self.storage.insert_synced_item(
            {
                "url": "https://www.xiaohongshu.com/explore/8001",
                "canonical_url": "https://www.xiaohongshu.com/explore/8001",
                "platform": "xiaohongshu",
                "title": "小红书AI笔记",
                "author": "CreatorX",
                "cover_url": "https://example.invalid/xhs_1.jpg",
            }
        )
        self.storage.update_item_user_fields(xhs_ai["id"], folder_id=f_ai["id"], is_read=False)

        dy_unfiled, _ = self.storage.insert_synced_item(
            {
                "url": "https://www.douyin.com/video/7999",
                "canonical_url": "https://www.douyin.com/video/7999",
                "platform": "douyin",
                "title": "抖音未分类",
                "author": "CreatorD",
            }
        )
        self.assertGreater(dy_unfiled["id"], 0)

        code_dy, dy_payload = self._get_json("/api/folders?platform=douyin")
        self.assertEqual(code_dy, 200)
        self.assertEqual(dy_payload["platform"], "douyin")
        self.assertEqual(dy_payload["unfiled"], 1)
        by_id_dy = {int(f["id"]): f for f in dy_payload["folders"]}
        self.assertEqual(by_id_dy[f_ai["id"]]["item_count"], 5)
        self.assertEqual(by_id_dy[f_ai["id"]]["unread_count"], 2)
        self.assertEqual(len(by_id_dy[f_ai["id"]]["covers"]), 4)
        for cov in by_id_dy[f_ai["id"]]["covers"]:
            self.assertRegex(cov, r"^/api/items/\d+/cover$")
            self.assertNotIn(str(xhs_ai["id"]), cov)
        self.assertEqual(by_id_dy[f_biz["id"]]["item_count"], 0)
        self.assertEqual(by_id_dy[f_empty["id"]]["covers"], [])

        code_xhs, xhs_payload = self._get_json("/api/folders?platform=xiaohongshu")
        self.assertEqual(code_xhs, 200)
        by_id_xhs = {int(f["id"]): f for f in xhs_payload["folders"]}
        self.assertEqual(by_id_xhs[f_ai["id"]]["item_count"], 1)
        self.assertEqual(by_id_xhs[f_ai["id"]]["unread_count"], 1)
        self.assertEqual(by_id_xhs[f_ai["id"]]["covers"], [f"/api/items/{xhs_ai['id']}/cover"])

    def test_cross_feed_asset_route_builtin_extra_dirs_config_and_security(self) -> None:
        jpg_bytes = _make_minimal_jpeg()
        png_bytes = _make_png()
        webp_bytes = _make_minimal_webp()
        alt_jpg_bytes = jpg_bytes + b"\x00"

        extra_env_dir = self.base / "extra_env_assets"
        extra_cfg_dir = self.base / "extra_cfg_assets"
        cfg_file = self.base / "asset_roots.json"
        sym_root_target = self.base / "sym_root_target"
        outside_secret = self.base / "outside_secret.jpg"
        outside_secret.write_bytes(jpg_bytes)

        # 1. Built-in archive/cross-feed and archive/assets roots
        cf_file = self.data_dir / "archive" / "cross-feed" / "douyin" / "douyin_demo_001" / "keyframes" / "frame_01.jpg"
        cf_file.parent.mkdir(parents=True, exist_ok=True)
        cf_file.write_bytes(jpg_bytes)

        as_file = self.data_dir / "archive" / "assets" / "xiaohongshu" / "xhs_demo_002" / "keyframes" / "frame_02.png"
        as_file.parent.mkdir(parents=True, exist_ok=True)
        as_file.write_bytes(png_bytes)

        # 2. External read-only roots via env & JSON config (with precedence check)
        env_dup = extra_env_dir / "douyin" / "douyin_demo_001" / "keyframes" / "frame_01.jpg"
        env_dup.parent.mkdir(parents=True, exist_ok=True)
        env_dup.write_bytes(alt_jpg_bytes)
        env_webp = extra_env_dir / "douyin" / "douyin_demo_003" / "keyframes" / "frame_03.webp"
        env_webp.parent.mkdir(parents=True, exist_ok=True)
        env_webp.write_bytes(webp_bytes)

        cfg_jpg = extra_cfg_dir / "bilibili" / "bili_demo_004" / "keyframes" / "frame_04.jpg"
        cfg_jpg.parent.mkdir(parents=True, exist_ok=True)
        cfg_jpg.write_bytes(jpg_bytes)
        cfg_file.write_text(json.dumps({"extra_asset_dirs": [str(extra_cfg_dir)]}), encoding="utf-8")

        # Symlink & fake-image traps
        os.symlink(outside_secret, cf_file.parent / "sym_leaf.jpg")
        sym_sub = cf_file.parent.parent / "sym_dir"
        sym_target_dir = self.base / "sym_target_dir"
        sym_target_dir.mkdir()
        (sym_target_dir / "frame_01.jpg").write_bytes(jpg_bytes)
        os.symlink(sym_target_dir, sym_sub)
        (cf_file.parent / "fake.jpg").write_text("not an image", encoding="utf-8")
        (cf_file.parent / ".hidden.jpg").write_bytes(jpg_bytes)
        (cf_file.parent / "script.svg").write_text("<svg/>", encoding="utf-8")

        sym_root_target.mkdir()
        (sym_root_target / "douyin" / "sym_root_item" / "keyframes").mkdir(parents=True)
        (sym_root_target / "douyin" / "sym_root_item" / "keyframes" / "frame_01.jpg").write_bytes(jpg_bytes)
        sym_root_link = self.base / "sym_root_link"
        os.symlink(sym_root_target, sym_root_link)

        # Missing asset returns 404 when config override is blanked
        with mock.patch.dict(
            os.environ,
            {
                "CLIPBRAIN_ASSET_CONFIG": "",
                "CLIPBRAIN_EXTRA_ASSET_DIRS": "",
                "FAVBRAIN_EXTRA_ASSET_DIRS": "",
                "ICLIP_EXTRA_ASSET_DIRS": "",
            },
        ):
            c_miss, _, _ = self._get("/api/cross-feed/asset/douyin/douyin_missing_999/keyframes/frame_99.jpg")
            self.assertEqual(c_miss, 404)

            # Built-in archive/cross-feed hits with 200 image/jpeg and HEAD matches Content-Length
            c_cf, h_cf, b_cf = self._get("/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_01.jpg")
            self.assertEqual(c_cf, 200)
            self.assertEqual(h_cf.get("content-type"), "image/jpeg")
            self.assertEqual(b_cf, jpg_bytes)
            c_hd, h_hd, b_hd = self._head("/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_01.jpg")
            self.assertEqual(c_hd, 200)
            self.assertEqual(int(h_hd.get("content-length") or 0), len(jpg_bytes))
            self.assertEqual(b_hd, b"")

            # Built-in archive/assets hits
            c_as, h_as, b_as = self._get("/api/cross-feed/asset/xiaohongshu/xhs_demo_002/keyframes/frame_02.png")
            self.assertEqual(c_as, 200)
            self.assertEqual(h_as.get("content-type"), "image/png")
            self.assertEqual(b_as, png_bytes)

            # Security rejections
            for bad_path, expected_codes in (
                ("/api/cross-feed/asset/douyin/douyin_demo_001/..%2F..%2Foutside_secret.jpg", (400, 404)),
                ("/api/cross-feed/asset/douyin/douyin_demo_001/..%5Csecret.jpg", (400, 404)),
                ("/api/cross-feed/asset/douyin/..%2Fdemo/keyframes/frame_01.jpg", (400, 404)),
                ("/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/.hidden.jpg", (400,)),
                ("/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/script.svg", (400,)),
                ("/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/db.sqlite3", (400,)),
                ("/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/fake.jpg", (404,)),
                ("/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/sym_leaf.jpg", (404,)),
                ("/api/cross-feed/asset/douyin/douyin_demo_001/sym_dir/frame_01.jpg", (404,)),
                ("/api/cross-feed/asset/douyin/only_two.jpg", (400,)),
                ("/api/cross-feed/asset/douyin/item/a/b/c/d/frame_01.jpg", (400,)),
                ("/api/cross-feed/asset/DOUYIN/douyin_demo_001/keyframes/frame_01.jpg", (400,)),
            ):
                sc, _, _ = self._get(bad_path)
                self.assertIn(sc, expected_codes, f"{bad_path} -> {sc}")

        # Env extra root + JSON config extra root + data_dir precedence + symlink extra root rejected
        with mock.patch.dict(
            os.environ,
            {
                "CLIPBRAIN_ASSET_CONFIG": str(cfg_file),
                "CLIPBRAIN_EXTRA_ASSET_DIRS": os.pathsep.join([str(extra_env_dir), str(sym_root_link)]),
                "FAVBRAIN_EXTRA_ASSET_DIRS": "",
                "ICLIP_EXTRA_ASSET_DIRS": "",
            },
        ):
            # data_dir wins over extra_env_dir
            c_prec, _, b_prec = self._get("/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_01.jpg")
            self.assertEqual(c_prec, 200)
            self.assertEqual(b_prec, jpg_bytes)
            # env dir serves webp
            c_env, h_env, b_env = self._get("/api/cross-feed/asset/douyin/douyin_demo_003/keyframes/frame_03.webp")
            self.assertEqual(c_env, 200)
            self.assertEqual(h_env.get("content-type"), "image/webp")
            self.assertEqual(b_env, webp_bytes)
            # config file serves jpg
            c_cfg, h_cfg, b_cfg = self._get("/api/cross-feed/asset/bilibili/bili_demo_004/keyframes/frame_04.jpg")
            self.assertEqual(c_cfg, 200)
            self.assertEqual(h_cfg.get("content-type"), "image/jpeg")
            self.assertEqual(b_cfg, jpg_bytes)
            # symlink extra root is rejected
            c_symroot, _, _ = self._get("/api/cross-feed/asset/douyin/sym_root_item/keyframes/frame_01.jpg")
            self.assertEqual(c_symroot, 404)

        # Symlinked config file is ignored fail-closed
        sym_cfg = self.base / "sym_asset_roots.json"
        os.symlink(cfg_file, sym_cfg)
        with mock.patch.dict(
            os.environ,
            {
                "CLIPBRAIN_ASSET_CONFIG": str(sym_cfg),
                "CLIPBRAIN_EXTRA_ASSET_DIRS": "",
                "FAVBRAIN_EXTRA_ASSET_DIRS": "",
                "ICLIP_EXTRA_ASSET_DIRS": "",
            },
        ):
            c_scfg, _, _ = self._get("/api/cross-feed/asset/bilibili/bili_demo_004/keyframes/frame_04.jpg")
            self.assertEqual(c_scfg, 404)

        # --base-path /iclip compatibility
        prefixed_server = create_server(
            self.storage,
            host="127.0.0.1",
            port=0,
            base_path="/iclip",
            extra_asset_dirs=[extra_cfg_dir],
        )
        pt = threading.Thread(target=prefixed_server.serve_forever, daemon=True)
        pt.start()
        try:
            url = f"http://127.0.0.1:{prefixed_server.server_port}/iclip/api/cross-feed/asset/bilibili/bili_demo_004/keyframes/frame_04.jpg"
            with urllib.request.urlopen(url, timeout=10) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("Content-Type"), "image/jpeg")
                self.assertEqual(resp.read(), jpg_bytes)
        finally:
            prefixed_server.shutdown()
            prefixed_server.server_close()
            pt.join(timeout=3.0)

    def test_render_safe_markdown_strips_html_comments_and_renders_local_keyframes_only(self) -> None:
        import shutil
        import subprocess

        node = shutil.which("node")
        if not node:
            self.skipTest("node is required for app.js renderSafeMarkdown check")
        app_js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
        probe = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");
const code = fs.readFileSync(process.argv[1], "utf8");
const elements = new Map();
function makeEl(id) {
  const el = {
    id, hidden: false, open: false, textContent: "", value: "", innerHTML: "", src: "", alt: "",
    dataset: {}, children: [], options: [],
    classList: { add(){}, remove(){}, toggle(){}, contains(){ return false; } },
    setAttribute(){}, removeAttribute(){},
    addEventListener(){}, click(){}, focus(){}, select(){}, replaceChildren(){}, add(){},
    showModal(){ this.open = true; }, close(){ this.open = false; },
    querySelector(){ return null; }, querySelectorAll(){ return []; }, contains(){ return false; },
  };
  elements.set(id, el);
  return el;
}
const ctx = {
  console, setTimeout, clearTimeout, URL, URLSearchParams, Promise, JSON, Object, Array, RegExp, Error, String, Number, Boolean, Math, Date,
  addEventListener(){},
  navigator: { language: "zh-CN", clipboard: { writeText: () => Promise.resolve() } },
  location: { search: "", origin: "http://127.0.0.1:8765", pathname: "/", hash: "" },
  history: { replaceState(){} },
  matchMedia: () => ({ matches: false, addEventListener(){} }),
  localStorage: { getItem(){ return null; }, setItem(){} },
  document: {
    documentElement: { lang: "zh", dataset: {} },
    body: { append(){} },
    title: "",
    getElementById: id => elements.get(id) || makeEl(id),
    querySelectorAll: () => [],
    querySelector: () => null,
    addEventListener(){},
    createElement: () => ({ value: "", textContent: "", title: "", selected: false, appendChild(){} }),
  },
  fetch: async () => ({ ok: true, status: 200, json: async () => ({}) }),
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(
  code.replace("boot().catch(error);", "globalThis.__exports = { renderSafeMarkdown, renderStoryboardTab, openImageLightbox, isSafeKeyframeAssetUrl };"),
  ctx
);
const { renderSafeMarkdown, renderStoryboardTab, openImageLightbox, isSafeKeyframeAssetUrl } = ctx.__exports;

const sample = [
  "<!-- structured_meta: {\"model\":\"demo\",\"version\":2} -->",
  "## 核心结论",
  "",
  "正文第一段。",
  "",
  "![关键画面 01:12 · 帧 #1](/api/assets/keyframes/1/frame_01.jpg)",
  "",
  "![关键画面 00:03 · 帧 #1](/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_01.jpg)",
  "",
  "> ![关键画面 00:08 · 帧 #2](/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_02.jpg)",
  "",
  "- ![关键画面 00:15 · 帧 #3](/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_03.jpg)",
  "",
  "内联图示：![关键画面 00:20 · 帧 #4](/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_04.jpg) 结束。",
  "行内代码示例：`![关键画面 00:99 · 帧 #9](/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_09.jpg)`",
  "",
  "<!--",
  "multi-line comment secret_marker_999",
  "-->",
  "",
  "![外部图片必须拦截](https://evil.example.com/tracker.png)",
  "![越权路径拦截](/api/assets/keyframes/../secret.jpg)",
  "![跨源越权拦截](/api/cross-feed/asset/douyin/douyin_demo_001/../../secret.jpg)",
  "![坏链接](javascript:alert(1))",
  "![数据注入](data:text/html,<script>alert(1)</script>)",
  '![x" onerror="alert(1)](/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_05.jpg)',
  "![关键画面 02:30 · 帧 #2](/api/assets/keyframes/1/frame_02.webp)",
].join("\n");

const html = renderSafeMarkdown(sample);
assert(!html.includes("structured_meta"), "HTML comment leaked: " + html);
assert(!html.includes("secret_marker_999"), "Multiline HTML comment leaked: " + html);
assert(html.includes('<figure class="pf-inline-keyframe"><img class="pf-inline-keyframe-img" src="/api/assets/keyframes/1/frame_01.jpg"'), "Missing inline keyframe #1: " + html);
assert(html.includes('src="/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_01.jpg"'), "Missing cross-feed standalone frame: " + html);
assert(html.includes('<figcaption>关键画面 00:03 · 帧 #1</figcaption></figure>'), "Missing cross-feed figcaption: " + html);
assert(html.includes('src="/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_02.jpg"'), "Missing cross-feed blockquote frame: " + html);
assert(html.includes('<li><figure class="pf-inline-keyframe"><img class="pf-inline-keyframe-img" src="/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_03.jpg"'), "Missing cross-feed list frame: " + html);
assert(html.includes('class="pf-inline-keyframe pf-inline-keyframe-inline"'), "Missing inline paragraph frame: " + html);
assert(html.includes('<code>![关键画面 00:99 · 帧 #9](/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_09.jpg)</code>'), "Inline code span must stay literal: " + html);
assert(!html.replace(/<code>[\s\S]*?<\/code>/g, "").includes("![关键画面"), "Raw ![关键画面 leaked outside code: " + html);
assert(!html.includes("![外部图片") && !html.includes("![坏链接") && !html.includes("![数据注入"), "Raw blocked markdown leaked: " + html);
assert(!html.includes("javascript:") && !html.includes("<script"), "XSS payload leaked: " + html);
assert(!/onerror="/i.test(html), "Unescaped onerror attr leaked: " + html);
assert(html.includes('data-lightbox-src="/api/assets/keyframes/1/frame_01.jpg"'), "Missing lightbox attr: " + html);
assert(html.includes('<figcaption>关键画面 01:12 · 帧 #1</figcaption></figure>'), "Missing figcaption: " + html);
assert(html.includes('src="/api/assets/keyframes/1/frame_02.webp"'), "Missing webp inline keyframe #2: " + html);
assert(!html.includes('<img') || !html.includes('evil.example.com"'), "External img rendered: " + html);
assert(!/<img[^>]+https?:\/\//i.test(html), "External URL rendered inside <img>: " + html);
assert(!/<img[^>]+secret\.jpg/i.test(html), "Traversal path rendered inside <img>: " + html);
assert(!/\bstyle\s*=/i.test(html), "Inline style found in rendered markdown: " + html);

assert.strictEqual(isSafeKeyframeAssetUrl("/api/assets/keyframes/1/frame_01.jpg"), true);
assert.strictEqual(isSafeKeyframeAssetUrl("/api/assets/keyframes/1_grid.jpg"), true);
assert.strictEqual(isSafeKeyframeAssetUrl("/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_01.jpg"), true);
assert.strictEqual(isSafeKeyframeAssetUrl("/api/cross-feed/asset/douyin/douyin_demo_001/../../secret.jpg"), false);
assert.strictEqual(isSafeKeyframeAssetUrl("javascript:alert(1)"), false);
assert.strictEqual(isSafeKeyframeAssetUrl("data:text/html,<script>alert(1)</script>"), false);
assert.strictEqual(isSafeKeyframeAssetUrl("https://evil.example.com/a.jpg"), false);
assert.strictEqual(isSafeKeyframeAssetUrl("/api/assets/keyframes/../a.jpg"), false);

const sbHtml = renderStoryboardTab({
  id: 7,
  storyboard_url: "/api/items/7/storyboard.jpg",
  storyboard_md: "![分镜图](archive/covers/sb-7.jpg)\n\n- 时长(秒): 60",
});
assert(sbHtml.includes('src="/api/items/7/storyboard.jpg"'), "Missing storyboard img: " + sbHtml);
assert(!sbHtml.includes("archive/covers/sb-7.jpg"), "Redundant storyboard markdown leaked: " + sbHtml);

openImageLightbox("https://evil.example.com/a.jpg", "bad");
assert.strictEqual(elements.get("image-lightbox")?.open || false, false, "Lightbox must reject external URL");
openImageLightbox("/api/assets/keyframes/1/frame_01.jpg", "关键画面 01:12 · 帧 #1");
assert.strictEqual(elements.get("image-lightbox").open, true, "Lightbox must open for local frame");
assert.strictEqual(elements.get("lightbox-img").src, "/api/assets/keyframes/1/frame_01.jpg");
openImageLightbox("/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_01.jpg", "关键画面 00:03 · 帧 #1");
assert.strictEqual(elements.get("image-lightbox").open, true, "Lightbox must open for cross-feed frame");
assert.strictEqual(elements.get("lightbox-img").src, "/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_01.jpg");
console.log("OK");
"""
        proc = subprocess.run(
            [node, "-e", probe, str(WEB_DIR / "app.js")],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertIn("OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
