"""Unit and HTTP integration tests for author homepage KPIs, creator backfill, and product doc reader API.

Domain: Favorites & Viral Radar creator profile parity + Open-Core product doc loader
IO: Uses isolated tempfile.TemporaryDirectory() SQLite DBs and ephemeral loopback HTTP server.
Docs: docs/产品文档.md
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.parse
import urllib.request

from favbrain.config import AppConfig
from favbrain.product_doc import load_product_doc, parse_product_doc_sections
from favbrain.radar import (
    backfill_radar_creators_from_sqlite,
    get_radar_creator_profile,
    import_radar_payload,
    list_radar_creators,
)
from favbrain.server import create_server
from favbrain.storage import Storage
from scripts import build_desktop

REPO_ROOT = Path(__file__).resolve().parents[1]


def _http_get_json(url: str) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read().decode("utf-8")
            return exc.code, json.loads(raw)
        finally:
            exc.close()


def _http_get_raw(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, exc.read().decode("utf-8")
        finally:
            exc.close()


class CreatorHomeAndProductDocTests(unittest.TestCase):
    def _make_storage(self, tmp: str) -> Storage:
        return Storage(AppConfig(Path(tmp) / "lib"))

    def test_creator_works_and_radar_profile_metrics_and_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = self._make_storage(tmp)
            # Seed watched creators: Douyin (fans/follows/likes/works), XHS (likes_collects), WeChat (alias), X (no received likes)
            import_radar_payload(
                storage,
                {
                    "creators": [
                        {
                            "creator_key": "douyin:dy-alpha",
                            "platform": "douyin",
                            "creator_id": "dy-alpha",
                            "nickname": "AlphaCreator",
                            "bio": "Focused on practical storytelling.",
                            "profile_url": "https://example.org/u/alpha",
                            "current_fans": 120000,
                            "follows_count": 180,
                            "total_likes": 950000,
                            "works_count": 88,
                            "delta_fans_1d": 1200,
                            "active": 1,
                        },
                        {
                            "creator_key": "xiaohongshu:xhs-beta",
                            "platform": "xiaohongshu",
                            "creator_id": "xhs-beta",
                            "nickname": "BetaNote",
                            "current_fans": 42000,
                            "follows_count": 55,
                            "total_likes": 310000,
                            "works_count": 30,
                            "active": 1,
                        },
                        {
                            "creator_key": "wechat:wx-gamma",
                            "platform": "wechat_mp",
                            "creator_id": "wx-gamma",
                            "nickname": "GammaMP",
                            "current_fans": 0,
                            "follows_count": 0,
                            "total_likes": 0,
                            "works_count": 12,
                            "active": 0,
                        },
                        {
                            "creator_key": "x:x-delta",
                            "platform": "x",
                            "creator_id": "x_delta",
                            "nickname": "Delta (@x_delta)",
                            "current_fans": 55000,
                            "follows_count": 320,
                            "total_likes": 9999,  # Must NOT be returned as received total_favorited on X
                            "works_count": 40,
                            "active": 1,
                        },
                    ],
                    "videos": [
                        {
                            "video_key": "douyin:v1",
                            "creator_key": "douyin:dy-alpha",
                            "platform": "douyin",
                            "video_id": "100001",
                            "author_nickname": "AlphaCreator",
                            "title": "Alpha Viral Video",
                            "url": "https://www.douyin.com/video/100001",
                            "published_at": "2026-12-24T10:00:00+00:00",
                            "likes": 15000,
                            "collects": 4000,
                            "comments": 500,
                            "shares": 300,
                            "weighted_score": 26900.0,
                            "creator_median_score": 5000.0,
                            "score_ratio": 5.38,
                            "is_viral": 1,
                        },
                        {
                            "video_key": "douyin:v2",
                            "creator_key": "douyin:dy-alpha",
                            "platform": "douyin",
                            "video_id": "100002",
                            "author_nickname": "AlphaCreator",
                            "title": "Alpha Normal Video",
                            "url": "https://www.douyin.com/video/100002",
                            "published_at": "2026-12-25T10:00:00+00:00",
                            "likes": 1200,
                            "collects": 200,
                            "comments": 20,
                            "shares": 10,
                            "weighted_score": 1770.0,
                            "creator_median_score": 5000.0,
                            "score_ratio": 0.35,
                            "is_viral": 0,
                        },
                    ],
                },
            )
            # Save only v2 + an unrelated author with no radar snapshot
            storage.upsert_item(
                url="https://www.douyin.com/video/100002",
                canonical_url="https://www.douyin.com/video/100002",
                platform="douyin",
                title="Alpha Normal Video",
                author="AlphaCreator",
                likes=1200,
                collects=200,
            )
            storage.upsert_item(
                url="https://example.org/mp/gamma-1",
                canonical_url="https://example.org/mp/gamma-1",
                platform="wechat_mp",
                title="Gamma Article",
                author="GammaMP",
            )
            storage.upsert_item(
                url="https://x.com/x_delta/status/20001",
                canonical_url="https://x.com/x_delta/status/20001",
                platform="x",
                title="Delta Thread",
                author="Delta",
                source_meta={"author_handle": "x_delta"},
            )
            storage.upsert_item(
                url="https://example.org/new-author/1",
                canonical_url="https://example.org/new-author/1",
                platform="web",
                title="Unsnapshotted Post",
                author="GhostAuthor",
            )

            # Check list_radar_creators exposes enriched metrics
            lc = list_radar_creators(storage, status="all")
            alpha_lc = next(c for c in lc["creators"] if c["creator_key"] == "douyin:dy-alpha")
            self.assertEqual(alpha_lc["follower_count"], 120000)
            self.assertEqual(alpha_lc["following_count"], 180)
            self.assertEqual(alpha_lc["total_favorited"], 950000)
            self.assertEqual(alpha_lc["max_score_ratio"], 5.38)
            self.assertEqual(alpha_lc["viral_multiplier"], 5.38)

            # Check get_radar_creator_profile for X masks outgoing likes
            delta_prof = get_radar_creator_profile(storage, "x:x-delta")["creator"]
            self.assertEqual(delta_prof["follower_count"], 55000)
            self.assertEqual(delta_prof["following_count"], 320)
            self.assertIsNone(delta_prof["total_favorited"])
            self.assertEqual(delta_prof["total_likes"], 0)

            # Check XHS likes label kind
            beta_prof = get_radar_creator_profile(storage, "xiaohongshu:xhs-beta")["creator"]
            self.assertEqual(beta_prof["likes_label_kind"], "likes_collects")
            self.assertEqual(beta_prof["total_favorited"], 310000)

            # Check HTTP endpoints
            srv = create_server(storage, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"
                st_r, body_r = _http_get_json(f"{base}/api/radar/creators/douyin%3Ady-alpha")
                self.assertEqual(st_r, 200)
                self.assertEqual(body_r["creator"]["viral_multiplier"], 5.38)
                self.assertEqual(body_r["creator"]["follower_count"], 120000)
                self.assertEqual(body_r["creator"]["following_count"], 180)
                self.assertEqual(body_r["creator"]["total_favorited"], 950000)

                st_404, _ = _http_get_json(f"{base}/api/radar/creators/douyin%3Adoes-not-exist")
                self.assertEqual(st_404, 404)

                # Favorites creator works merges unsaved radar video v1 & supports sort=ratio
                st_cw, cw = _http_get_json(f"{base}/api/creators/AlphaCreator/works?platform=douyin&sort=ratio")
                self.assertEqual(st_cw, 200)
                self.assertEqual(cw["follower_count"], 120000)
                self.assertEqual(cw["following_count"], 180)
                self.assertEqual(cw["total_favorited"], 950000)
                self.assertEqual(cw["viral_multiplier"], 5.38)
                self.assertEqual(len(cw["recent_works"]), 2)
                self.assertEqual(cw["recent_works"][0]["title"], "Alpha Viral Video")
                self.assertEqual(cw["recent_works"][0]["score_ratio"], 5.38)
                self.assertEqual(cw["recent_works"][1]["title"], "Alpha Normal Video")
                self.assertEqual(cw["recent_works"][1]["score_ratio"], 0.35)

                # wechat_mp alias matches normalized wechat creator
                st_wx, wx = _http_get_json(f"{base}/api/creators/GammaMP/works?platform=wechat_mp")
                self.assertEqual(st_wx, 200)
                self.assertTrue(wx["has_radar_profile"])
                self.assertEqual(wx["creator_key"], "wechat:wx-gamma")
                self.assertIsNone(wx["follower_count"])

                # X handle fallback matches "Delta" -> "Delta (@x_delta)"
                st_x, xw = _http_get_json(f"{base}/api/creators/Delta/works?platform=x")
                self.assertEqual(st_x, 200)
                self.assertTrue(xw["has_radar_profile"])
                self.assertEqual(xw["follower_count"], 55000)
                self.assertIsNone(xw["total_favorited"])

                # Unsnapshotted author returns None cleanly (not missing keys)
                st_g, gw = _http_get_json(f"{base}/api/creators/GhostAuthor/works")
                self.assertEqual(st_g, 200)
                self.assertFalse(gw["has_radar_profile"])
                self.assertIsNone(gw["follower_count"])
                self.assertIsNone(gw["following_count"])
                self.assertIsNone(gw["total_favorited"])
                self.assertIsNone(gw["viral_multiplier"])
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=5)

    def test_backfill_radar_creators_from_sqlite_readonly_and_x_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = self._make_storage(tmp)
            import_radar_payload(
                storage,
                {
                    "creators": [
                        {
                            "creator_key": "xiaohongshu:u100",
                            "platform": "xiaohongshu",
                            "creator_id": "u100",
                            "nickname": "NoteMaker",
                            "current_fans": 1000,
                            "follows_count": 0,
                            "total_likes": 0,
                            "works_count": 0,
                            "bio": "keep-manual",
                            "manual_edited": 1,
                            "user_edited_fields_json": json.dumps(["bio"]),
                        },
                        {
                            "creator_key": "x:tw1",
                            "platform": "x",
                            "creator_id": "tw1",
                            "nickname": "XWriter",
                            "current_fans": 500,
                            "follows_count": 0,
                            "total_likes": 0,
                        },
                    ],
                    "videos": [
                        {
                            "video_key": "xiaohongshu:n1",
                            "creator_key": "xiaohongshu:u100",
                            "platform": "xiaohongshu",
                            "title": "N1",
                            "weighted_score": 100.0,
                            "creator_median_score": 0.0,
                            "score_ratio": 0.0,
                        },
                        {
                            "video_key": "xiaohongshu:n2",
                            "creator_key": "xiaohongshu:u100",
                            "platform": "xiaohongshu",
                            "title": "N2",
                            "weighted_score": 300.0,
                            "creator_median_score": 0.0,
                            "score_ratio": 0.0,
                        },
                    ],
                },
            )
            src_db = Path(tmp) / "src_media.sqlite3"
            sconn = sqlite3.connect(str(src_db))
            sconn.execute(
                """
                CREATE TABLE media_creators (
                    creator_id TEXT, platform TEXT, platform_uid TEXT, nickname TEXT,
                    profile_url TEXT, fans_count INTEGER, follows_count INTEGER,
                    likes_collects_count INTEGER, notes_count INTEGER, bio TEXT
                )
                """
            )
            sconn.executemany(
                "INSERT INTO media_creators VALUES (?,?,?,?,?,?,?,?,?,?)",
                [
                    ("c1", "小红书", "u100", "NoteMaker", "https://example.org/u100", 8000, 90, 50000, 22, "overwrite-attempt"),
                    ("c2", "X", "tw1", "XWriter", "https://x.com/tw1", 4000, 210, 77777, 15, "x bio"),
                    ("c3", "抖音", "dy9", "NewInactive", "https://example.org/dy9", 9900, 12, 88000, 44, "dy bio"),
                    ("c4", "private_misc", "p1", "SkipMe", "", 123, 4, 5, 6, ""),
                ],
            )
            sconn.commit()
            sconn.close()

            dry = backfill_radar_creators_from_sqlite(storage, src_db, dry_run=True)
            self.assertTrue(dry["dry_run"])
            self.assertEqual(dry["matched_existing"], 2)
            self.assertEqual(dry["inserted_inactive"], 1)
            self.assertEqual(dry["skipped_unsupported_platform"], 1)
            self.assertEqual(dry["video_ratios_filled"], 2)
            # Ensure dry-run did not mutate target DB
            u100_before = get_radar_creator_profile(storage, "xiaohongshu:u100")["creator"]
            self.assertEqual(u100_before["follows_count"], 0)
            self.assertEqual(u100_before["total_likes"], 0)

            applied = backfill_radar_creators_from_sqlite(storage, src_db, dry_run=False)
            self.assertEqual(applied["updated_existing"], 2)
            self.assertEqual(applied["inserted_inactive"], 1)

            u100_after = get_radar_creator_profile(storage, "xiaohongshu:u100")["creator"]
            self.assertEqual(u100_after["follower_count"], 8000)
            self.assertEqual(u100_after["following_count"], 90)
            self.assertEqual(u100_after["total_favorited"], 50000)
            self.assertEqual(u100_after["bio"], "keep-manual")  # Manual override preserved
            self.assertEqual(u100_after["max_score_ratio"], 1.5)

            tw1_after = get_radar_creator_profile(storage, "x:tw1")["creator"]
            self.assertEqual(tw1_after["follower_count"], 4000)
            self.assertEqual(tw1_after["following_count"], 210)
            self.assertIsNone(tw1_after["total_favorited"])  # X outgoing likes must NOT leak

            # Second run must be completely idempotent
            second = backfill_radar_creators_from_sqlite(storage, src_db, dry_run=False)
            self.assertEqual(second["updated_existing"], 0)
            self.assertEqual(second["inserted_inactive"], 0)
            self.assertEqual(second["video_ratios_filled"], 0)

    def test_product_doc_endpoint_and_privacy_invariants(self) -> None:
        title, sections = parse_product_doc_sections(
            "# Demo Title\n\n## Sec A\n```md\n## Ignored Fence\n```\n### Sub A1\n"
        )
        self.assertEqual(title, "Demo Title")
        self.assertEqual([s["title"] for s in sections], ["Sec A", "Sub A1"])

        doc_path = REPO_ROOT / "docs" / "产品文档.md"
        self.assertTrue(doc_path.is_file(), "docs/产品文档.md must exist")
        doc_text = doc_path.read_text(encoding="utf-8")
        for marker in ("F-01", "F-03", "F-12", "G-01", "G-09", "T-01", "T-05"):
            self.assertIn(marker, doc_text)

        # Ensure CI 5-item privacy regexes have 0 hits in docs/产品文档.md
        forbidden_prefix = "/" + "Users" + "/"
        checks = [
            re.compile("stash" + "2" + "skill", re.I),
            re.compile(re.escape(forbidden_prefix)),
            re.compile("your-secret" + "-token"),
            re.compile("|".join(["sc" + "ys", "生" + "财", "34" + "56", "zs" + "xq", "ag" + "y"]), re.I),
            re.compile("ol" + "lama", re.I),
        ]
        for rx in checks:
            self.assertIsNone(rx.search(doc_text), f"Forbidden pattern {rx.pattern} hit in docs/产品文档.md")

        with tempfile.TemporaryDirectory() as tmp:
            storage = self._make_storage(tmp)
            custom_md = Path(tmp) / "custom_doc.md"
            custom_md.write_text("# Custom Doc\n\n> 2026-12-25\n\n## 章节一\n\n内容测试。\n", encoding="utf-8")
            with patch.dict(os.environ, {"ICLIP_PRODUCT_DOC_PATH": str(custom_md)}):
                custom_payload = load_product_doc()
                self.assertEqual(custom_payload["source_kind"], "custom")
                self.assertEqual(custom_payload["title"], "Custom Doc")
                self.assertNotIn(str(tmp), json.dumps(custom_payload, ensure_ascii=False))
                self.assertNotIn(forbidden_prefix, json.dumps(custom_payload, ensure_ascii=False))

            srv = create_server(storage, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                st, payload = _http_get_json(f"http://127.0.0.1:{port}/api/product-doc")
                self.assertEqual(st, 200)
                self.assertTrue(payload["markdown"].strip())
                self.assertGreaterEqual(len(payload["sections"]), 6)
                serialized = json.dumps(payload, ensure_ascii=False)
                self.assertNotIn(forbidden_prefix, serialized)
                self.assertNotIn(str(REPO_ROOT), serialized)
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=5)

    def test_build_desktop_bundles_product_doc(self) -> None:
        args = build_desktop.build_args()
        expected = f"{REPO_ROOT / 'docs' / '产品文档.md'}{os.pathsep}docs"
        self.assertIn("--add-data", args)
        self.assertIn(expected, args)

    def test_find_creator_profile_escapes_sql_like_wildcards(self) -> None:
        from favbrain.radar import find_creator_profile_for_author

        with tempfile.TemporaryDirectory() as tmp:
            storage = self._make_storage(tmp)
            import_radar_payload(
                storage,
                {
                    "creators": [
                        {
                            "creator_key": "x:real_vip",
                            "platform": "x",
                            "creator_id": "real_vip",
                            "handle_token": "real_vip",
                            "nickname": "RealVIP (@real_vip)",
                            "current_fans": 888888,
                            "active": 1,
                        },
                        {
                            "creator_key": "x:lit_u",
                            "platform": "x",
                            "creator_id": "lit_u",
                            "handle_token": "lit_u",
                            "nickname": "Literal%Name (@lit_u)",
                            "current_fans": 1200,
                            "active": 1,
                        },
                    ],
                },
            )
            with storage.connect() as conn:
                for bad in ("%", "_", "foo (@%)", "a\\b", "% (@%)"):
                    self.assertIsNone(
                        find_creator_profile_for_author(conn, bad, platform="x"),
                        f"Wildcard author {bad!r} must not hijack another creator",
                    )
                exact_lit = find_creator_profile_for_author(conn, "Literal%Name", platform="x")
                self.assertIsNotNone(exact_lit)
                self.assertEqual(exact_lit["creator_key"], "x:lit_u")
                exact_real = find_creator_profile_for_author(conn, "RealVIP", platform="x")
                self.assertIsNotNone(exact_real)
                self.assertEqual(exact_real["creator_key"], "x:real_vip")

    def test_list_creator_works_finite_bool_legacy_ro_and_presort_limit(self) -> None:
        import math
        from favbrain.radar import _safe_bool_int, _safe_float, _safe_int, _safe_optional_int

        self.assertEqual(_safe_bool_int(float("nan"), 0), 0)
        self.assertEqual(_safe_bool_int(float("inf"), 0), 0)
        self.assertEqual(_safe_bool_int(float("-inf"), 1), 1)
        self.assertEqual(_safe_int(True, 7), 7)
        self.assertEqual(_safe_int(float("inf"), 5), 5)
        self.assertIsNone(_safe_optional_int(True))
        self.assertIsNone(_safe_optional_int(float("nan")))
        self.assertEqual(_safe_float(True, 0.0), 0.0)
        self.assertEqual(_safe_float(float("inf"), 0.0), 0.0)
        self.assertEqual(_safe_float(float("nan"), 0.0), 0.0)

        with tempfile.TemporaryDirectory() as tmp:
            storage = self._make_storage(tmp)
            # Item with bool score_ratio=True in source_meta, plus bad numeric strings, plus is_favorite=0 item.
            storage.upsert_item(
                url="https://example.org/dy/bool-ratio",
                canonical_url="https://example.org/dy/bool-ratio",
                platform="douyin",
                title="BoolRatioItem",
                author="NumericGuardAuthor",
                source_meta={"score_ratio": True},
            )
            storage.upsert_item(
                url="https://example.org/web/cross-plat",
                canonical_url="https://example.org/web/cross-plat",
                platform="web",
                title="CrossPlatUnfav",
                author="NumericGuardAuthor",
            )
            with storage.connect() as conn:
                conn.execute("UPDATE items SET is_favorite = 0 WHERE title = 'CrossPlatUnfav'")
                conn.commit()
            import_radar_payload(
                storage,
                {
                    "creators": [
                        {
                            "creator_key": "douyin:ng1",
                            "platform": "douyin",
                            "creator_id": "ng1",
                            "nickname": "NumericGuardAuthor",
                            "current_fans": 10000,
                            "active": 1,
                        },
                        {
                            "creator_key": "douyin:big1",
                            "platform": "douyin",
                            "creator_id": "big1",
                            "nickname": "ManyWorksCreator",
                            "current_fans": 50000,
                            "active": 1,
                        },
                    ],
                },
            )
            with storage.connect() as conn:
                conn.execute(
                    "UPDATE items SET likes = 'bad_num', views = 'not_a_number' WHERE title = 'BoolRatioItem'"
                )
                conn.execute(
                    """
                    INSERT INTO radar_videos (
                        video_key, creator_key, platform, video_id, author_nickname, title, url,
                        published_at, published_ts, likes, collects, comments, shares, views,
                        weighted_score, creator_median_score, score_ratio, is_viral, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "douyin:inf-v",
                        "douyin:ng1",
                        "douyin",
                        "inf-v",
                        "NumericGuardAuthor",
                        "InfiniteScoreVideo",
                        "https://www.douyin.com/video/9990001",
                        "2026-12-25T10:00:00+00:00",
                        1798192800,
                        100,
                        10,
                        5,
                        2,
                        1000,
                        9e999,
                        0.0,
                        9e999,
                        float("nan"),
                        "2026-12-25T10:00:00+00:00",
                    ),
                )
                # Insert 125 works where the oldest (index 120) is a 99x viral hit to catch pre-sort LIMIT 100 bugs.
                for idx in range(125):
                    is_oldest_hit = idx == 120
                    conn.execute(
                        """
                        INSERT INTO radar_videos (
                            video_key, creator_key, platform, video_id, author_nickname, title, url,
                            published_at, published_ts, likes, collects, comments, shares, views,
                            weighted_score, creator_median_score, score_ratio, is_viral, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            f"douyin:mw-{idx}",
                            "douyin:big1",
                            "douyin",
                            f"mw{idx:06d}",
                            "ManyWorksCreator",
                            "Viral99xOld" if is_oldest_hit else f"Normal-{idx}",
                            f"https://www.douyin.com/video/770000{idx:04d}",
                            f"2026-12-01T00:{idx % 60:02d}:00+00:00",
                            1796083200 - idx * 60,
                            500 if is_oldest_hit else 10,
                            100 if is_oldest_hit else 1,
                            10,
                            5,
                            5000,
                            9900.0 if is_oldest_hit else 100.0,
                            100.0,
                            99.0 if is_oldest_hit else 1.0,
                            1 if is_oldest_hit else 0,
                            "2026-12-25T10:00:00+00:00",
                        ),
                    )
                conn.commit()

            # platform="all" returns both saved item and cross-platform item; favorite_count excludes is_favorite=0.
            all_res = storage.list_creator_works("NumericGuardAuthor", platform="all", limit=30)
            self.assertEqual(all_res["favorite_count"], 1)
            bool_item = next(w for w in all_res["recent_works"] if w["title"] == "BoolRatioItem")
            self.assertEqual(bool_item["score_ratio"], 0.0)
            self.assertEqual(bool_item["likes"], 0)
            inf_item = next(w for w in all_res["recent_works"] if w["title"] == "InfiniteScoreVideo")
            self.assertTrue(math.isfinite(inf_item["weighted_score"]))
            self.assertTrue(math.isfinite(inf_item["score_ratio"]))

            # Sorting by ratio must NOT truncate the 99x hit past row 100.
            mw_res = storage.list_creator_works("ManyWorksCreator", platform="douyin", sort="ratio", limit=30)
            self.assertEqual(mw_res["recent_works"][0]["title"], "Viral99xOld")
            self.assertEqual(mw_res["recent_works"][0]["score_ratio"], 99.0)

            # Verify HTTP endpoint emits strict RFC 8259 JSON (reject Infinity/NaN constants).
            srv = create_server(storage, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                st, raw = _http_get_raw(f"http://127.0.0.1:{port}/api/creators/NumericGuardAuthor/works?platform=all")
                self.assertEqual(st, 200)

                def _reject_nan(tok: str) -> None:
                    raise ValueError(f"Non-standard JSON constant emitted: {tok}")

                parsed = json.loads(raw, parse_constant=_reject_nan)
                self.assertEqual(parsed["favorite_count"], 1)
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=5)

            # Legacy read-only schema missing optional columns must NOT crash with OperationalError.
            legacy_dir = Path(tmp) / "legacy"
            legacy_dir.mkdir()
            legacy_db = legacy_dir / "favbrain.sqlite3"
            lconn = sqlite3.connect(str(legacy_db))
            lconn.execute(
                """
                CREATE TABLE items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT, url TEXT, platform TEXT, author TEXT,
                    cover_url TEXT, summary TEXT, likes INTEGER,
                    collects INTEGER, shares INTEGER, comments INTEGER,
                    is_read INTEGER, structured_md TEXT, fact_check_md TEXT,
                    deconstruct_status TEXT, deconstruct_md TEXT,
                    created_at TEXT, updated_at TEXT, deleted_at TEXT
                )
                """
            )
            lconn.execute(
                "INSERT INTO items (title, url, platform, author, likes, is_read, structured_md, fact_check_md, deconstruct_status, deconstruct_md, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                ("LegacyItem", "https://example.org/leg/1", "douyin", "LegacyAuthor", 42, 0, "", "", "", "", "2026-01-01", "2026-01-01"),
            )
            lconn.execute(
                "CREATE TABLE radar_creators (creator_key TEXT PRIMARY KEY, platform TEXT, nickname TEXT, current_fans INTEGER, updated_at TEXT)"
            )
            lconn.execute(
                "INSERT INTO radar_creators VALUES ('douyin:leg1', 'douyin', 'LegacyAuthor', 777, '2026-01-01')"
            )
            lconn.execute(
                "CREATE TABLE radar_videos (video_key TEXT PRIMARY KEY, creator_key TEXT, platform TEXT, title TEXT, url TEXT, likes INTEGER, weighted_score REAL, is_viral INTEGER, published_at TEXT, updated_at TEXT)"
            )
            lconn.execute(
                "INSERT INTO radar_videos VALUES ('douyin:lv1', 'douyin:leg1', 'douyin', 'LegacyVid', 'https://www.douyin.com/video/1', 100, 150.0, 0, '2026-01-01', '2026-01-01')"
            )
            lconn.commit()
            lconn.close()

            ro_storage = Storage(AppConfig(legacy_dir), read_only=True)
            leg_cw = ro_storage.list_creator_works("LegacyAuthor", platform="all")
            self.assertEqual(leg_cw["follower_count"], 777)
            self.assertEqual(leg_cw["favorite_count"], 1)
            self.assertEqual(len(leg_cw["recent_works"]), 2)
            leg_lc = list_radar_creators(ro_storage, status="all")
            self.assertEqual(len(leg_lc["creators"]), 1)
            self.assertEqual(leg_lc["creators"][0]["synced_works_count"], 1)
            leg_prof = get_radar_creator_profile(ro_storage, "douyin:leg1")["creator"]
            self.assertEqual(leg_prof["synced_works_count"], 1)
            self.assertEqual(leg_prof["viral_count"], leg_lc["creators"][0]["viral_count"])

    def test_creator_kpi_parity_across_list_detail_and_alias_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = self._make_storage(tmp)
            import_radar_payload(
                storage,
                {
                    "creators": [
                        {
                            "creator_key": "wechat:wx-alias-1",
                            "platform": "wechat",
                            "creator_id": "wx-alias-1",
                            "nickname": "AliasParityAuthor",
                            "alias_keys_json": json.dumps(["wechat_mp:wx-alias-1"]),
                            "current_fans": 0,
                            "active": 1,
                        }
                    ],
                },
            )
            with storage.connect() as conn:
                conn.executemany(
                    """
                    INSERT INTO radar_videos (
                        video_key, creator_key, platform, video_id, author_nickname, title, url,
                        published_at, published_ts, likes, collects, comments, shares, views,
                        weighted_score, creator_median_score, score_ratio, is_viral, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        ("wechat:v1", "wechat:wx-alias-1", "wechat", "w1", "AliasParityAuthor", "NormalHighLike", "https://example.org/w/1", "2026-12-20", 1797724800, 8000, 0, 0, 0, 0, 100.0, 0.0, 0.0, 0, "2026-12-20"),
                        ("wechat_mp:v2", "wechat_mp:wx-alias-1", "wechat_mp", "w2", "AliasParityAuthor", "AliasViral", "https://example.org/w/2", "2026-12-22", 1797897600, 200, 50, 10, 5, 0, 400.0, 0.0, 0.0, 0, "2026-12-22"),
                        ("wechat:v3", "wechat:wx-alias-1", "wechat", "w3", "AliasParityAuthor", "Base", "https://example.org/w/3", "2026-12-21", 1797811200, 100, 0, 0, 0, 0, 100.0, 0.0, 0.0, 0, "2026-12-21"),
                    ],
                )
                conn.commit()
            lc = next(c for c in list_radar_creators(storage, status="all", sort="viral")["creators"] if c["creator_key"] == "wechat:wx-alias-1")
            prof = get_radar_creator_profile(storage, "wechat:wx-alias-1")["creator"]
            cw = storage.list_creator_works("AliasParityAuthor", platform="wechat")
            for field in ("viral_count", "max_score_ratio", "avg_score_ratio", "viral_multiplier", "creator_median_score", "synced_works_count", "work_count"):
                self.assertEqual(lc[field], prof[field], f"list vs profile mismatch on {field}")
                self.assertEqual(prof[field], cw[field], f"profile vs creator_works mismatch on {field}")
            self.assertEqual(prof["synced_works_count"], 3)
            self.assertEqual(prof["viral_count"], 1)
            self.assertEqual(prof["max_score_ratio"], 4.0)

    def test_backfill_platform_uid_protected_fields_null_fans_and_dry_run_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = self._make_storage(tmp)
            import_radar_payload(
                storage,
                {
                    "creators": [
                        {
                            "creator_key": "xiaohongshu:real_uid_100",
                            "platform": "xiaohongshu",
                            "creator_id": "real_uid_100",
                            "nickname": "OldName",
                            "current_fans": 1000,
                            "follows_count": 12,
                            "total_likes": 340,
                            "works_count": 5,
                            "bio": "keep-bio",
                            "manual_edited": 1,
                            "user_edited_fields_json": json.dumps(["follows_count", "total_likes", "works_count", "bio"]),
                        }
                    ],
                },
            )
            src_db = Path(tmp) / "media_src.sqlite3"
            sconn = sqlite3.connect(str(src_db))
            sconn.execute(
                """
                CREATE TABLE media_creators (
                    creator_id TEXT, platform TEXT, platform_uid TEXT, nickname TEXT,
                    profile_url TEXT, current_fans INTEGER, fans_count INTEGER,
                    follows_count INTEGER, likes_collects_count INTEGER, notes_count INTEGER, bio TEXT
                )
                """
            )
            sconn.executemany(
                "INSERT INTO media_creators VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                [
                    # Synthetic creator_id differs from platform_uid AND nickname was renamed -> must NOT duplicate!
                    ("synthetic_c99", "小红书", "real_uid_100", "RenamedName", "https://example.org/u100", None, 9876, 999, 88888, 77, "overwrite-bio"),
                    # Two duplicate unmatched rows in the same source DB -> dry_run must match real run 1:1.
                    ("dup_1", "抖音", "dy_dup_uid", "DupCreator", "https://example.org/dy1", None, 2500, 10, 5000, 8, "bio1"),
                    ("dup_2", "抖音", "dy_dup_uid", "DupCreatorRenamed", "https://example.org/dy1", None, 3500, 15, 7000, 12, "bio2"),
                ],
            )
            sconn.commit()
            sconn.close()

            dry = backfill_radar_creators_from_sqlite(storage, src_db, dry_run=True)
            real = backfill_radar_creators_from_sqlite(storage, src_db, dry_run=False)
            self.assertEqual({k: v for k, v in dry.items() if k != "dry_run"}, {k: v for k, v in real.items() if k != "dry_run"})
            self.assertEqual(real["matched_existing"], 2)
            self.assertEqual(real["inserted_inactive"], 1)

            with storage.connect() as conn:
                cnt = conn.execute("SELECT COUNT(*) FROM radar_creators").fetchone()[0]
                self.assertEqual(cnt, 2)  # No cloned duplicate for RenamedName or DupCreatorRenamed
            prof = get_radar_creator_profile(storage, "xiaohongshu:real_uid_100")["creator"]
            self.assertEqual(prof["follower_count"], 9876)  # current_fans=NULL fell back to fans_count
            self.assertEqual(prof["follows_count"], 12)     # protected
            self.assertEqual(prof["total_likes"], 340)      # protected
            self.assertEqual(prof["works_count"], 5)        # protected
            self.assertEqual(prof["bio"], "keep-bio")       # protected

    def test_product_doc_symlink_ancestors_dataless_utf8_and_server_allow_nan_false(self) -> None:
        from favbrain import product_doc as pd_mod

        title, sections = parse_product_doc_sections("# Title\n\n## One\n~~~md\n## Fenced\n~~~\n### Sub\n")
        self.assertEqual(title, "Title")
        self.assertEqual([s["id"] for s in sections], ["pdoc-sec-1", "pdoc-sec-2"])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            secret_file = tmp_path / "secret.md"
            secret_file.write_text("# SECRET_CONTENT_DO_NOT_READ\n", encoding="utf-8")

            # Leaf symlink rejected
            leaf_link = tmp_path / "leaf.md"
            leaf_link.symlink_to(secret_file)
            with patch.dict(os.environ, {"ICLIP_PRODUCT_DOC_PATH": str(leaf_link)}):
                res = load_product_doc()
                self.assertNotIn("SECRET_CONTENT_DO_NOT_READ", res["markdown"])
                self.assertNotEqual(res["source_kind"], "custom")

            # Parent directory symlink rejected
            real_sub = tmp_path / "real_sub"
            real_sub.mkdir()
            (real_sub / "doc.md").write_text("# PARENT_SYMLINK_SECRET\n", encoding="utf-8")
            parent_link = tmp_path / "link_sub"
            parent_link.symlink_to(real_sub)
            with patch.dict(os.environ, {"ICLIP_PRODUCT_DOC_PATH": str(parent_link / "doc.md")}):
                res = load_product_doc()
                self.assertNotIn("PARENT_SYMLINK_SECRET", res["markdown"])
                self.assertNotEqual(res["source_kind"], "custom")

            # Grandparent directory symlink rejected
            deep_real = tmp_path / "grand_real" / "child"
            deep_real.mkdir(parents=True)
            (deep_real / "doc.md").write_text("# GRANDPARENT_SYMLINK_SECRET\n", encoding="utf-8")
            grand_link = tmp_path / "grand_link"
            grand_link.symlink_to(tmp_path / "grand_real")
            with patch.dict(os.environ, {"ICLIP_PRODUCT_DOC_PATH": str(grand_link / "child" / "doc.md")}):
                res = load_product_doc()
                self.assertNotIn("GRANDPARENT_SYMLINK_SECRET", res["markdown"])
                self.assertNotEqual(res["source_kind"], "custom")

            # '..' traversal segment rejected
            with patch.dict(os.environ, {"ICLIP_PRODUCT_DOC_PATH": str(tmp_path / "real_sub" / ".." / "secret.md")}):
                res = load_product_doc()
                self.assertNotIn("SECRET_CONTENT_DO_NOT_READ", res["markdown"])
                self.assertNotEqual(res["source_kind"], "custom")

            # SF_DATALESS rejected before calling os.open
            dataless_md = tmp_path / "cloud_only.md"
            dataless_md.write_text("# CLOUD_ONLY\n", encoding="utf-8")
            real_lstat = os.lstat

            class _FakeStat:
                def __init__(self, orig):
                    self.st_mode = orig.st_mode
                    self.st_size = orig.st_size
                    self.st_ino = orig.st_ino
                    self.st_dev = orig.st_dev
                    self.st_mtime = orig.st_mtime
                    self.st_flags = pd_mod._SF_DATALESS

            def _fake_lstat(p):
                st = real_lstat(p)
                if Path(p) == dataless_md:
                    return _FakeStat(st)
                return st

            with patch.object(pd_mod.os, "lstat", side_effect=_fake_lstat), patch.object(
                pd_mod.os, "open", side_effect=AssertionError("os.open must not run on SF_DATALESS files")
            ):
                self.assertIsNone(pd_mod._read_candidate(dataless_md))

            # Invalid UTF-8 bytes decode with replacement characters and return HTTP 200 custom doc
            bad_utf8 = tmp_path / "bad_utf8.md"
            bad_utf8.write_bytes(b"\xff\xfe\x80invalid-utf8")
            storage = self._make_storage(tmp)
            srv = create_server(storage, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with patch.dict(os.environ, {"ICLIP_PRODUCT_DOC_PATH": str(bad_utf8)}):
                    st, payload = _http_get_json(f"http://127.0.0.1:{port}/api/product-doc")
                    self.assertEqual(st, 200)
                    self.assertEqual(payload["source_kind"], "custom")
                    self.assertIn("\ufffd", payload["markdown"])
                    self.assertIn("invalid-utf8", payload["markdown"])
                    self.assertNotIn(str(tmp_path), json.dumps(payload, ensure_ascii=False))
                # Server _send_json strictly rejects NaN/Infinity with HTTP 500 (never misclassified as 400)
                for bad_val in (float("inf"), float("nan")):
                    with patch("favbrain.server.load_product_doc", return_value={"bad": bad_val}):
                        st_err, err_payload = _http_get_json(f"http://127.0.0.1:{port}/api/product-doc")
                        self.assertEqual(st_err, 500, f"Expected 500 for {bad_val!r}, got {st_err}: {err_payload}")
                        self.assertIn("error", err_payload)
                        self.assertNotIn("inf", err_payload["error"].lower())
                        self.assertNotIn("nan", err_payload["error"].lower())
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=5)

    def test_bug327_import_protection_readonly_sqlite_symlink_and_like_escape(self) -> None:
        import math
        from favbrain.radar import (
            _open_readonly_sqlite,
            _upsert_creator_in_conn,
            list_radar_deconstructions,
            list_radar_references,
            list_radar_videos,
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            storage = self._make_storage(tmp)

            # 1. Double 1e308 score_ratio mean must NOT overflow to inf in list_creator_works or HTTP JSON
            import_radar_payload(
                storage,
                {
                    "creators": [
                        {
                            "creator_key": "douyin:huge-ratio",
                            "platform": "douyin",
                            "creator_id": "huge-ratio",
                            "nickname": "HugeRatioAuthor",
                            "current_fans": 1000,
                            "active": 1,
                        },
                    ],
                },
            )
            with storage.connect() as conn:
                conn.executemany(
                    """
                    INSERT INTO radar_videos (
                        video_key, creator_key, platform, video_id, author_nickname, title, url,
                        published_at, published_ts, likes, collects, comments, shares, views,
                        weighted_score, creator_median_score, score_ratio, is_viral, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        ("douyin:hr-1", "douyin:huge-ratio", "douyin", "hr1", "HugeRatioAuthor", "HR1", "https://www.douyin.com/video/110001", "2026-12-25T10:00:00+00:00", 1798192800, 10, 0, 0, 0, 0, 1e308, 1.0, 1e308, 1, "2026-12-25T10:00:00+00:00"),
                        ("douyin:hr-2", "douyin:huge-ratio", "douyin", "hr2", "HugeRatioAuthor", "HR2", "https://www.douyin.com/video/110002", "2026-12-25T10:01:00+00:00", 1798192860, 10, 0, 0, 0, 0, 1e308, 1.0, 1e308, 1, "2026-12-25T10:01:00+00:00"),
                    ],
                )
                conn.commit()
            hr_res = storage.list_creator_works("HugeRatioAuthor", platform="douyin")
            avg_r = hr_res["avg_score_ratio"]
            self.assertTrue(avg_r is None or math.isfinite(avg_r), f"Non-finite avg_score_ratio: {avg_r!r}")
            self.assertTrue(hr_res["max_score_ratio"] is None or math.isfinite(hr_res["max_score_ratio"]))

            srv = create_server(storage, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                st_hr, raw_hr = _http_get_raw(f"http://127.0.0.1:{port}/api/creators/HugeRatioAuthor/works?platform=douyin")
                self.assertEqual(st_hr, 200)

                def _reject_nan(tok: str) -> None:
                    raise ValueError(f"Non-standard JSON constant emitted: {tok}")

                parsed_hr = json.loads(raw_hr, parse_constant=_reject_nan)
                self.assertTrue(parsed_hr["avg_score_ratio"] is None or math.isfinite(parsed_hr["avg_score_ratio"]))
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=5)

            # 2. _upsert_creator_in_conn(mode="import") protects follows_count, total_likes, works_count, avatar_url
            with storage.connect() as conn:
                _upsert_creator_in_conn(
                    conn,
                    {
                        "creator_key": "douyin:prot-4",
                        "platform": "douyin",
                        "creator_id": "prot-4",
                        "nickname": "ProtectedCreator",
                        "follows_count": 11,
                        "total_likes": 222,
                        "works_count": 33,
                        "avatar_url": "https://example.org/avatar-keep.png",
                        "manual_edited": 1,
                        "user_edited_fields_json": json.dumps(["follows_count", "total_likes", "works_count", "avatar_url"]),
                    },
                    "2026-12-25T10:00:00+00:00",
                    mode="import",
                )
                row_after, created, meta = _upsert_creator_in_conn(
                    conn,
                    {
                        "creator_key": "douyin:prot-4",
                        "platform": "douyin",
                        "creator_id": "prot-4",
                        "nickname": "ProtectedCreator",
                        "follows_count": 999,
                        "total_likes": 888888,
                        "works_count": 777,
                        "avatar_url": "https://example.org/avatar-overwrite.png",
                    },
                    "2026-12-25T11:00:00+00:00",
                    mode="import",
                )
                self.assertFalse(created)
                self.assertTrue(meta["preserved_manual_edit"])
                self.assertEqual(row_after["follows_count"], 11)
                self.assertEqual(row_after["total_likes"], 222)
                self.assertEqual(row_after["works_count"], 33)
                self.assertEqual(row_after["avatar_url"], "https://example.org/avatar-keep.png")

                # Unprotected creator updates normally in import mode
                _upsert_creator_in_conn(
                    conn,
                    {
                        "creator_key": "douyin:open-4",
                        "platform": "douyin",
                        "creator_id": "open-4",
                        "nickname": "OpenCreator",
                        "follows_count": 10,
                        "total_likes": 100,
                        "works_count": 5,
                        "avatar_url": "https://example.org/avatar-old.png",
                    },
                    "2026-12-25T10:00:00+00:00",
                    mode="import",
                )
                open_after, _, _ = _upsert_creator_in_conn(
                    conn,
                    {
                        "creator_key": "douyin:open-4",
                        "platform": "douyin",
                        "creator_id": "open-4",
                        "nickname": "OpenCreator",
                        "follows_count": 50,
                        "total_likes": 500,
                        "works_count": 15,
                        "avatar_url": "https://example.org/avatar-new.png",
                    },
                    "2026-12-25T11:00:00+00:00",
                    mode="import",
                )
                self.assertEqual(open_after["follows_count"], 50)
                self.assertEqual(open_after["total_likes"], 500)
                self.assertEqual(open_after["works_count"], 15)
                self.assertEqual(open_after["avatar_url"], "https://example.org/avatar-new.png")
                conn.commit()

            # 3. _open_readonly_sqlite rejects symlinks, ancestor symlinks, traversal ('..'), non-regular files
            real_dir = tmp_path / "real_dir"
            real_dir.mkdir()
            real_db = real_dir / "source.sqlite3"
            sconn = sqlite3.connect(str(real_db))
            sconn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
            sconn.commit()
            sconn.close()

            ro_conn = _open_readonly_sqlite(real_db)
            try:
                self.assertEqual(ro_conn.execute("PRAGMA query_only").fetchone()[0], 1)
            finally:
                ro_conn.close()

            leaf_link = tmp_path / "leaf.sqlite3"
            leaf_link.symlink_to(real_db)
            with self.assertRaises(ValueError):
                _open_readonly_sqlite(leaf_link)

            dir_link = tmp_path / "dir_link"
            dir_link.symlink_to(real_dir)
            with self.assertRaises(ValueError):
                _open_readonly_sqlite(dir_link / "source.sqlite3")

            with self.assertRaises(ValueError):
                _open_readonly_sqlite(f"{dir_link}/../real_dir/source.sqlite3")

            with self.assertRaises(ValueError):
                _open_readonly_sqlite(f"{real_dir}/../real_dir/source.sqlite3")

            with self.assertRaises(ValueError):
                _open_readonly_sqlite(real_dir)

            if hasattr(os, "mkfifo"):
                fifo_path = tmp_path / "pipe.sqlite3"
                os.mkfifo(str(fifo_path))
                with self.assertRaises(ValueError):
                    _open_readonly_sqlite(fifo_path)

            with self.assertRaises(FileNotFoundError):
                _open_readonly_sqlite(tmp_path / "missing.sqlite3")

            # 4. LIKE wildcard escaping across list_radar_videos, list_radar_deconstructions, list_radar_references
            with storage.connect() as conn:
                conn.executemany(
                    """
                    INSERT INTO radar_videos (
                        video_key, creator_key, platform, video_id, author_nickname, title, url,
                        published_at, published_ts, likes, collects, comments, shares, views,
                        weighted_score, creator_median_score, score_ratio, is_viral, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        ("douyin:like-plain", "douyin:open-4", "douyin", "lp1", "OpenCreator", "Plain Video", "https://www.douyin.com/video/220001", "2026-12-25", 1798192800, 10, 0, 0, 0, 0, 10.0, 0.0, 0.0, 0, "2026-12-25"),
                        ("douyin:like-pct", "douyin:open-4", "douyin", "lp2", "OpenCreator", "Gain 100% Today", "https://www.douyin.com/video/220002", "2026-12-25", 1798192801, 10, 0, 0, 0, 0, 10.0, 0.0, 0.0, 0, "2026-12-25"),
                        ("douyin:like-und", "douyin:open-4", "douyin", "lp3", "OpenCreator", "Tag foo_bar Here", "https://www.douyin.com/video/220003", "2026-12-25", 1798192802, 10, 0, 0, 0, 0, 10.0, 0.0, 0.0, 0, "2026-12-25"),
                    ],
                )
                conn.executemany(
                    """
                    INSERT INTO radar_deconstructions (decon_id, platform, title, author, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [
                        ("d-plain", "douyin", "Plain Decon", "Alice", "2026-12-25"),
                        ("d-pct", "douyin", "100% Retention", "Alice", "2026-12-25"),
                        ("d-und", "douyin", "Hook_Alpha", "Alice", "2026-12-25"),
                    ],
                )
                conn.executemany(
                    """
                    INSERT INTO radar_references (ref_id, platform, title, author, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [
                        ("r-plain", "douyin", "Plain Ref", "Bob", "2026-12-25"),
                        ("r-pct", "douyin", "Margin 50%", "Bob", "2026-12-25"),
                        ("r-und", "douyin", "Key_Note", "Bob", "2026-12-25"),
                    ],
                )
                conn.commit()

            self.assertEqual([v["video_key"] for v in list_radar_videos(storage, query="%")["videos"]], ["douyin:like-pct"])
            self.assertEqual([v["video_key"] for v in list_radar_videos(storage, query="_")["videos"]], ["douyin:like-und"])
            self.assertEqual([d["decon_id"] for d in list_radar_deconstructions(storage, query="%")["deconstructions"]], ["d-pct"])
            self.assertEqual([d["decon_id"] for d in list_radar_deconstructions(storage, query="_")["deconstructions"]], ["d-und"])
            self.assertEqual([r["ref_id"] for r in list_radar_references(storage, query="%")["references"]], ["r-pct"])
            self.assertEqual([r["ref_id"] for r in list_radar_references(storage, query="_")["references"]], ["r-und"])

    def test_frontend_app_js_bug320_regressions_via_node(self) -> None:
        import shutil
        import subprocess

        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node binary not available")

        app_js_path = REPO_ROOT / "favbrain" / "web" / "app.js"
        script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const src = fs.readFileSync(process.argv[1], 'utf8');

function extractFunc(name) {
  let aIdx = src.indexOf(`async function ${name}(`);
  if (aIdx === -1) aIdx = src.indexOf(`function ${name}(`);
  assert.ok(aIdx !== -1, `missing function ${name}`);
  const openParen = src.indexOf('(', aIdx);
  let pDepth = 0;
  let closeParen = -1;
  for (let i = openParen; i < src.length; i++) {
    if (src[i] === '(') pDepth++;
    else if (src[i] === ')') {
      pDepth--;
      if (pDepth === 0) { closeParen = i; break; }
    }
  }
  assert.ok(closeParen !== -1, `unclosed params for ${name}`);
  const brace = src.indexOf('{', closeParen);
  let depth = 0;
  for (let i = brace; i < src.length; i++) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}') {
      depth--;
      if (depth === 0) return src.slice(aIdx, i + 1);
    }
  }
  throw new Error(`unclosed function ${name}`);
}

// Minimal DOM & TreeWalker stub for XSS-safe highlight testing
class FakeNode {
  constructor(nodeType, nodeValue = '') {
    this.nodeType = nodeType;
    this.nodeValue = nodeValue;
    this.parentNode = null;
    this.parentElement = null;
    this.childNodes = [];
  }
  appendChild(child) {
    if (child.nodeType === 11) {
      for (const c of [...child.childNodes]) this.appendChild(c);
      child.childNodes = [];
      return child;
    }
    child.parentNode = this;
    child.parentElement = this.nodeType === 1 ? this : null;
    this.childNodes.push(child);
    return child;
  }
  replaceChild(newNode, oldNode) {
    const idx = this.childNodes.indexOf(oldNode);
    assert.ok(idx !== -1);
    if (newNode.nodeType === 11) {
      const kids = [...newNode.childNodes];
      for (const k of kids) { k.parentNode = this; k.parentElement = this; }
      this.childNodes.splice(idx, 1, ...kids);
      newNode.childNodes = [];
    } else {
      newNode.parentNode = this;
      newNode.parentElement = this;
      this.childNodes.splice(idx, 1, newNode);
    }
    oldNode.parentNode = null;
    oldNode.parentElement = null;
  }
}
class FakeEl extends FakeNode {
  constructor(tag) { super(1); this.tagName = tag.toUpperCase(); }
  set textContent(v) { this.childNodes = [new FakeNode(3, String(v))]; }
  get textContent() { return this.childNodes.map(c => c.nodeType === 3 ? c.nodeValue : c.textContent).join(''); }
  closest(sel) {
    const tags = sel.split(',').map(s => s.trim().toUpperCase());
    let cur = this;
    while (cur && cur.nodeType === 1) {
      if (tags.includes(cur.tagName)) return cur;
      cur = cur.parentElement;
    }
    return null;
  }
}
const NodeFilter = { SHOW_TEXT: 4, FILTER_ACCEPT: 1, FILTER_REJECT: 2 };
const fakeDocument = {
  createTextNode: txt => new FakeNode(3, txt),
  createElement: tag => new FakeEl(tag),
  createDocumentFragment: () => new FakeNode(11),
  createTreeWalker(root, _what, filter) {
    const list = [];
    const walk = n => {
      for (const c of [...(n.childNodes || [])]) {
        if (c.nodeType === 3) {
          if (!filter || filter.acceptNode(c) === NodeFilter.FILTER_ACCEPT) list.push(c);
        } else if (c.nodeType === 1) {
          walk(c);
        }
      }
    };
    walk(root);
    let pos = -1;
    return { nextNode: () => (++pos < list.length ? list[pos] : null) };
  },
};

const apiCalls = [];
const resolvers = [];
const els = new Map();
const getEl = id => {
  if (!els.has(id)) els.set(id, { id, hidden: false, open: false, textContent: '', innerHTML: '', dataset: {}, classList: { toggle() {} } });
  return els.get(id);
};

const ctx = {
  URL,
  URLSearchParams,
  Map,
  Set,
  Math,
  RegExp,
  Number,
  String,
  Boolean,
  Array,
  Object,
  JSON,
  Promise,
  encodeURIComponent,
  NodeFilter,
  document: fakeDocument,
  $: getEl,
  demo: false,
  currentLang: 'zh',
  platforms: { douyin: ['Douyin', '抖音'], xiaohongshu: ['Xiaohongshu', '小红书'], bilibili: ['Bilibili', 'B站'], youtube: ['YouTube'], x: ['X'], github: ['GitHub'], podcast: ['Podcast', '播客'], web: ['Web', '网页'] },
  PLATFORM_LOGOS: { douyin: { d: 'M0 0' }, wechat: { d: 'M0 0' }, web: { stroke: 'M0 0' }, x: { d: 'M0 0' } },
  WECHAT_PLATFORM_KEYS: new Set(['wechat', 'wechat_mp', 'wechat-mp', 'weixin', 'mp', 'gzh', '公众号', '微信公众号']),
  VIRAL_RATIO_THRESHOLD: 3.0,
  t: (k, p) => {
    const map = {
      'radar.plat.wechat': ctx.currentLang === 'zh' ? '公众号' : 'WeChat',
      'creatorHomeSavedBadge': '已收藏',
      'creatorHomeUnsavedBadge': '未收藏',
      'creatorHomeCurrent': '当前阅读',
      'radar.likesLabel': '获赞',
      'radar.likesCollectsLabel': '获赞与收藏',
      'radar.followsLabel': '关注',
      'radar.fansLabel': '粉丝',
      'radar.multiplierLabel': '爆款倍率',
      'radar.worksLabel': '作品',
      'radar.bioEmpty': '',
      'radar.backToCreators': '返回',
      'creatorHomeBack': '返回',
      'creatorHomeMyFavs': `我收藏的 (${p?.n ?? 0})`,
      'creatorHomeRecent30': `本地最近作品 (${p?.n ?? 0})`,
      'creatorHomeEmptyWorks': 'empty',
      'sort': '排序',
      'pdoc.copyRef': '复制引用',
      'pdoc.loadFailed': '加载失败',
      'sync.busy': '加载中',
      'sync.error': '错误',
      'radar.sortWork.newest': '最新',
      'radar.sortWork.ratio': '倍率',
      'radar.sortWork.likes': '赞',
      'radar.sortWork.score': '分',
      'radar.noSnapshotHint': 'hint',
    };
    return map[k] ?? k;
  },
  icon: () => '<svg></svg>',
  esc: null,
  withBasePath: p => p,
  coverOk: () => false,
  dateText: s => s || '',
  formatRadarDelta: () => ({ text: '0', cls: 'is-muted' }),
  renderMetrics: () => '',
  formatCompactCount: n => String(n),
  hideSidebar: () => {},
  renderSide: () => {},
  loadItems: async () => {},
  renderRadarView: () => {},
  window: { scrollTo() {} },
  state: {
    view: 'all',
    author: '',
    platform: '',
    folder: '',
    page: 0,
    selectedIds: new Set(),
    rows: [],
    creatorHomeSeq: 0,
    creatorHome: { author: '', platform: '', subtab: 'works30', sort: 'newest', bioExpanded: false, data: null, loading: false, error: '', seq: 0 },
    creatorWorksCache: new Map(),
    radar: {
      mode: 'videos',
      platform: 'all',
      creatorKey: '',
      creatorProfile: null,
      creatorProfileLoading: false,
      creatorProfileKeyInFlight: '',
      creatorProfileSeq: 0,
      videoSort: 'score',
      videoQuery: '',
      videoDays: 'all',
      viralOnly: false,
      hasBodyOnly: false,
      legacyFavOnly: false,
      videosLimit: 30,
      videosOffset: 0,
      loadVersion: 0,
      videos: [],
      videosTotal: 0,
    },
  },
  api: url => new Promise((resolve, reject) => {
    apiCalls.push(url);
    resolvers.push({ url, resolve, reject });
  }),
};
vm.createContext(ctx);
vm.runInContext([
  extractFunc('escapeHtml'),
  'esc = escapeHtml;',
  extractFunc('isWechatPlatform'),
  extractFunc('platformKey'),
  extractFunc('sourceLabel'),
  extractFunc('platformIcon'),
  extractFunc('renderInlineMarkdown'),
  extractFunc('splitTableRow'),
  extractFunc('isTableSeparator'),
  extractFunc('normalizeCreatorPlatformParam'),
  extractFunc('creatorCacheKey'),
  extractFunc('fetchCreatorWorks'),
  extractFunc('formatOptionalCount'),
  extractFunc('formatMultiplierValue'),
  extractFunc('safeProfileHttpUrl'),
  extractFunc('renderAuthorProfileHero'),
  extractFunc('renderWorkItem'),
  extractFunc('renderCreatorHomeShell'),
  extractFunc('openCreatorHome'),
  extractFunc('loadRadarCreatorProfile'),
  extractFunc('loadRadarVideos'),
  extractFunc('highlightDomTextNodes'),
  extractFunc('decorateProductDocInline'),
  extractFunc('stripProductDocHeadingMarkup'),
  extractFunc('renderProductDocMarkdown'),
  extractFunc('openAncestorDetails'),
  extractFunc('setActiveDocSection'),
  extractFunc('scrollProductDocToSection'),
].join('\n\n'), ctx);

(async () => {
  // 1. renderInlineMarkdown must not nest <strong> across <code>
  const inlineOut = ctx.renderInlineMarkdown('`a**b` and **c** `d**e`');
  assert.equal(inlineOut, '<code>a**b</code> and <strong>c</strong> <code>d**e</code>');

  // 2. TreeWalker highlight leaves entities intact and blocks XSS injection
  const root = new FakeEl('div');
  const p = new FakeEl('p');
  p.appendChild(new FakeNode(3, 'a < b & c'));
  const btn = new FakeEl('button');
  btn.appendChild(new FakeNode(3, 'ignore amp & b'));
  root.appendChild(p);
  root.appendChild(btn);
  assert.equal(ctx.highlightDomTextNodes(root, 'amp'), 0);
  assert.equal(ctx.highlightDomTextNodes(root, 'lt'), 0);
  assert.equal(ctx.highlightDomTextNodes(root, '&'), 1);
  assert.equal(p.childNodes.filter(n => n.tagName === 'MARK').length, 1);
  assert.equal(p.childNodes.find(n => n.tagName === 'MARK').textContent, '&');
  const xssRoot = new FakeEl('div');
  xssRoot.appendChild(new FakeNode(3, 'test <img src=x onerror=alert(1)> end'));
  const xssHits = ctx.highlightDomTextNodes(xssRoot, '<img src=x onerror=alert(1)>');
  assert.equal(xssHits, 1);
  assert.equal(xssRoot.childNodes.some(n => n.tagName === 'IMG'), false);

  // 3. TOC ID alignment matches Python parse_product_doc_sections
  const mdRes = ctx.renderProductDocMarkdown('# Title\n\n## One\n~~~md\n## Fenced\n~~~\n### Sub\n');
  assert.equal(JSON.stringify(mdRes.sections.map(s => s.id)), JSON.stringify(['pdoc-sec-1', 'pdoc-sec-2']));

  // 4. WeChat label & icon (never mislabeled as "网页")
  ctx.currentLang = 'zh';
  assert.equal(ctx.sourceLabel('wechat'), '公众号');
  assert.equal(ctx.sourceLabel('wechat_mp'), '公众号');
  const hero = ctx.renderAuthorProfileHero({ author: 'WX', platform: 'wechat_mp' }, { mode: 'favorites' });
  assert.ok(hero.includes('公众号') && hero.includes('data-plat-icon="wechat"'), hero);
  ctx.currentLang = 'en';
  assert.equal(ctx.sourceLabel('wechat_mp'), 'WeChat');

  // 5. is_favorite=0 boundary renders unsaved badge
  const unfavHtml = ctx.renderWorkItem({ id: 9, title: 'Removed', is_favorite: 0, platform: 'douyin' });
  assert.ok(unfavHtml.includes('未收藏'), unfavHtml);
  assert.ok(!unfavHtml.includes('已收藏'), unfavHtml);

  // 6. fetchCreatorWorks omits platform=all and pushes sort down
  const pAll = ctx.fetchCreatorWorks('Alice', 'all', { force: true, sort: 'ratio' });
  const lastCall = resolvers.pop();
  assert.ok(!lastCall.url.includes('platform=all'), lastCall.url);
  assert.ok(lastCall.url.includes('sort=ratio'), lastCall.url);
  lastCall.resolve({ author: 'Alice', favorite_count: 1, recent_works: [] });
  await pAll;

  // 7. openCreatorHome seq race drops stale first response
  const open1 = ctx.openCreatorHome('AuthorA', 'douyin', 'works30', 'newest', { reloadItems: false });
  const r1 = resolvers.pop();
  const open2 = ctx.openCreatorHome('AuthorB', 'douyin', 'works30', 'ratio', { reloadItems: false });
  const r2 = resolvers.pop();
  r2.resolve({ author: 'AuthorB', favorite_count: 2, recent_works: [] });
  await open2;
  r1.resolve({ author: 'AuthorA', favorite_count: 99, recent_works: [] });
  await open1;
  assert.equal(ctx.state.creatorHome.author, 'AuthorB');
  assert.equal(ctx.state.creatorHome.data.author, 'AuthorB');

  // 8. loadRadarVideos + concurrent loadRadarCreatorProfile deduplicates to 1 fetch & guards seq
  apiCalls.length = 0;
  ctx.state.radar.creatorKey = 'douyin:r1';
  ctx.state.radar.creatorProfile = null;
  ctx.state.radar.creatorProfileLoading = false;
  ctx.state.radar.creatorProfileKeyInFlight = '';
  const lv = ctx.loadRadarVideos();
  const dup = ctx.loadRadarCreatorProfile('douyin:r1');
  const profCalls = apiCalls.filter(u => u.startsWith('/api/radar/creators/douyin%3Ar1'));
  assert.equal(profCalls.length, 1, `expected 1 profile fetch, got ${profCalls.length}`);
  while (resolvers.length) {
    const req = resolvers.pop();
    if (req.url.startsWith('/api/radar/creators/')) req.resolve({ creator: { creator_key: 'douyin:r1', nickname: 'R1' } });
    else req.resolve({ videos: [], total: 0 });
  }
  await Promise.all([lv, dup]);
  assert.equal(ctx.state.radar.creatorProfile.creator_key, 'douyin:r1');

  // Stale profile response must not overwrite switched creator
  ctx.state.radar.creatorKey = 'douyin:old';
  const pOld = ctx.loadRadarCreatorProfile('douyin:old', { force: true });
  const rOld = resolvers.pop();
  ctx.state.radar.creatorKey = 'douyin:new';
  const pNew = ctx.loadRadarCreatorProfile('douyin:new', { force: true });
  const rNew = resolvers.pop();
  rNew.resolve({ creator: { creator_key: 'douyin:new', nickname: 'New' } });
  await pNew;
  rOld.resolve({ creator: { creator_key: 'douyin:old', nickname: 'Old' } });
  await pOld;
  assert.equal(ctx.state.radar.creatorProfile.creator_key, 'douyin:new');

  // 9. Tab-delimited ###\t heading must render as h3 (level 3), not h2
  const tabMd = ctx.renderProductDocMarkdown('# Top\n\n##\tSec Two\n\n###\tTab Sub\n');
  assert.equal(tabMd.sections.length, 2);
  assert.equal(tabMd.sections[0].level, 2);
  assert.equal(tabMd.sections[1].level, 3);
  assert.equal(tabMd.sections[1].title, 'Tab Sub');
  assert.ok(tabMd.html.includes('<h3 id="pdoc-sec-2"'), tabMd.html);

  // 10. Multi-line and attributed <details> strips unsafe attrs and keeps inner headings in TOC
  const detMd = ctx.renderProductDocMarkdown([
    '<details open class="extra" onclick="evil()">',
    '  <summary class="s">',
    '    Multi Summary',
    '  </summary>',
    '',
    '### Inside Heading',
    '',
    'Body text',
    '</details>',
  ].join('\n'));
  assert.ok(detMd.html.includes('<details class="pdoc-details" open>'), detMd.html);
  assert.ok(!detMd.html.includes('onclick'), detMd.html);
  assert.ok(detMd.html.includes('Multi Summary'), detMd.html);
  assert.equal(detMd.sections.length, 1);
  assert.equal(detMd.sections[0].title, 'Inside Heading');

  // 11. scrollProductDocToSection opens nested closed <details> ancestors BEFORE scrollIntoView
  const eventLog = [];
  const outerDet = { tagName: 'DETAILS', open: false, parentElement: null };
  const innerDet = { tagName: 'DETAILS', open: false, parentElement: outerDet };
  const targetHeading = {
    id: 'pdoc-sec-nested',
    parentElement: innerDet,
    scrollIntoView() {
      eventLog.push({ innerOpen: innerDet.open, outerOpen: outerDet.open });
    },
  };
  const bodyStub = {
    querySelector: sel => (sel === '[id="pdoc-sec-nested"]' ? targetHeading : null),
  };
  const tocBtn = { dataset: { pdocToc: 'pdoc-sec-nested' }, classList: { toggle() {} } };
  const tocStub = { querySelectorAll: () => [tocBtn] };
  outerDet.parentElement = bodyStub;
  els.set('product-doc-body', bodyStub);
  els.set('product-doc-toc', tocStub);
  ctx.state.productDoc = { activeSecId: '' };
  ctx.scrollProductDocToSection('pdoc-sec-nested');
  assert.equal(innerDet.open, true);
  assert.equal(outerDet.open, true);
  assert.equal(eventLog.length, 1);
  assert.deepEqual(eventLog[0], { innerOpen: true, outerOpen: true });

  // 12. decorateProductDocInline skips status pill injection inside <code> and <pre>
  const pillOut = ctx.decorateProductDocInline('`✅ 已实现` and ✅ 本次已修复 and <pre><code>🧪</code></pre> and 🧪');
  assert.ok(pillOut.includes('<code>✅ 已实现</code>'), pillOut);
  assert.ok(pillOut.includes('<pre><code>🧪</code></pre>'), pillOut);
  assert.ok(pillOut.includes('<span class="pdoc-pill is-ok">✅ 本次已修复</span>'), pillOut);
  assert.ok(pillOut.includes('<span class="pdoc-pill is-test">🧪</span>'), pillOut);

  console.log('NODE_APP_JS_OK');
})().catch(err => { console.error(err); process.exit(1); });
"""
        proc = subprocess.run(
            [node_bin, "-e", script, str(app_js_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Node regression failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}")
        self.assertIn("NODE_APP_JS_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
