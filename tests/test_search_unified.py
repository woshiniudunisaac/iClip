"""Unit and HTTP tests for unified global search, CJK+ASCII infix matching, and radar creator search.

Domain: Search regression suite (100% synthetic data, zero network, zero private strings).
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

from favbrain.config import AppConfig
from favbrain.radar import import_radar_payload, list_radar_creators, list_radar_videos
from favbrain.search import (
    compact_search_text,
    match_tier_score,
    normalize_search_text,
    split_search_terms,
    unified_search,
)
from favbrain.server import create_server
from favbrain.storage import Storage

REPO_ROOT = Path(__file__).resolve().parents[1]


def _http_get(url: str) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class UnifiedSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="clipbrain_search_")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name)
        self.storage = Storage(AppConfig(data_dir=self.data_dir))

        # Synthetic favorite items covering CJK+ASCII suffixes, ASCII infixes, spaces, and notes.
        self.it_mixed, _ = self.storage.upsert_item(
            url="https://example.com/item-mixed",
            title="极光Lab 复盘：星辰AI 的留存设计",
            author="星辰AI",
            platform="douyin",
            summary="讲解短视频开场三秒的结构化方法。",
            raw_text="正文包含一段蓝鲸工作流与中文二字词检索样例。",
        )
        self.storage.update_item_user_fields(
            int(self.it_mixed["id"]),
            personal_note="合成笔记锚点：纸飞机折叠笔记",
            tags=["效率", "短视频"],
        )

        self.it_ascii_infix, _ = self.storage.upsert_item(
            url="https://example.com/item-infix",
            title="Tooling Overview",
            author="ClipBrainStudio",
            platform="youtube",
            summary="Workflow demo.",
            raw_text="Demo content without overlap.",
        )

        self.it_spaced, _ = self.storage.upsert_item(
            url="https://example.com/item-spaced",
            title="蓝鲸 AI 指南",
            author="蓝鲸 AI",
            platform="bilibili",
            summary="多词与空格兼容性样例。",
            raw_text="正文不含额外词。",
        )

        self.it_fav_only_creator, _ = self.storage.upsert_item(
            url="https://example.com/item-fav-only",
            title="纯收藏博主作品",
            author="晨光独行",
            platform="xiaohongshu",
            summary="只在收藏夹里出现的作者。",
        )

        # Synthetic radar dataset with 60 creators so rank #55 falls beyond default 50-row pages.
        creators = []
        videos = []
        for idx in range(1, 58):
            fans = (60 - idx) * 10000
            nick = f"合成博主{idx:02d}"
            if idx == 55:
                nick = "深海拾光"
            creators.append({
                "creator_key": f"douyin:syn-{idx:02d}",
                "platform": "douyin",
                "nickname": nick,
                "handle_token": f"syn_handle_{idx:02d}",
                "bio": f"合成简介 {idx}",
                "watch_group": "合成观测",
                "current_fans": fans,
                "total_likes": fans * 5,
                "follows_count": 120,
                "works_count": 10,
                "active": 1,
            })

        # Mixed CJK+ASCII creator present in BOTH radar and items (via exact author match).
        creators.append({
            "creator_key": "douyin:star-ai",
            "platform": "douyin",
            "nickname": "星辰AI",
            "handle_token": "star_ai_lab",
            "bio": "专注效率与叙事拆解",
            "watch_group": "核心对标",
            "current_fans": 880000,
            "total_likes": 4500000,
            "follows_count": 90,
            "works_count": 40,
            "active": 1,
        })
        videos.append({
            "video_key": "douyin:star-v1",
            "creator_key": "douyin:star-ai",
            "platform": "douyin",
            "author_nickname": "星辰AI",
            "title": "星辰AI 三秒钩子实操",
            "desc": "极光Lab 联合案例拆解。",
            "url": "https://example.com/radar-star-v1",
            "published_at": "2026-12-20",
            "published_ts": 1797724800,
            "likes": 12000,
            "collects": 6000,
            "comments": 500,
            "shares": 900,
            "weighted_score": 30700.0,
            "creator_median_score": 6000.0,
            "score_ratio": 5.12,
            "is_viral": 1,
            "hook_formula": "数字反差 + 场景切入",
        })

        # Radar-only creator with 0 items and 0 videos (mixed CJK+ASCII).
        creators.append({
            "creator_key": "bilibili:aurora-lab",
            "platform": "bilibili",
            "nickname": "极光Lab",
            "handle_token": "aurora_lab",
            "bio": "合成视觉研究",
            "discovery_note": "特别备注词：棱镜效应",
            "watch_group": "视觉实验",
            "current_fans": 420000,
            "total_likes": 1800000,
            "follows_count": 60,
            "works_count": 0,
            "active": 1,
        })

        # Inactive WeChat creator (active=0) with viral article.
        creators.append({
            "creator_key": "wechat:silent-ink",
            "platform": "wechat",
            "nickname": "静默墨水",
            "handle_token": "silent_ink_mp",
            "bio": "历史停用公众号样本",
            "watch_group": "历史观察",
            "current_fans": 150000,
            "works_count": 25,
            "active": 0,
        })
        videos.append({
            "video_key": "wechat:silent-v1",
            "creator_key": "wechat:silent-ink",
            "platform": "wechat",
            "author_nickname": "静默墨水",
            "title": "静默墨水 年度复盘长文",
            "desc": "公众号历史爆款文章",
            "url": "https://example.com/radar-silent-v1",
            "published_at": "2026-12-01",
            "published_ts": 1796083200,
            "likes": 8000,
            "collects": 4000,
            "weighted_score": 18000.0,
            "creator_median_score": 4000.0,
            "score_ratio": 4.5,
            "is_viral": 1,
        })

        # Alias creator key check for video lookup.
        creators.append({
            "creator_key": "douyin:alias-main",
            "platform": "douyin",
            "nickname": "双键作者",
            "alias_keys_json": json.dumps(["douyin:alias-old"]),
            "current_fans": 90000,
            "works_count": 5,
            "active": 1,
        })
        videos.append({
            "video_key": "douyin:alias-v1",
            "creator_key": "douyin:alias-old",
            "platform": "douyin",
            "author_nickname": "双键作者",
            "title": "旧键名关联作品",
            "url": "https://example.com/radar-alias-v1",
            "published_at": "2026-12-18",
            "published_ts": 1797552000,
            "weighted_score": 5000.0,
            "score_ratio": 2.0,
        })

        import_radar_payload(self.storage, {"creators": creators, "videos": videos})

    def test_text_helpers_nfkc_compact_and_terms(self) -> None:
        self.assertEqual(normalize_search_text("  ＡＩ　Lab  "), "ai lab")
        self.assertEqual(compact_search_text("蓝鲸 AI"), "蓝鲸ai")
        self.assertEqual(split_search_terms("AI ai  Lab  ＡＩ"), ["ai", "lab"])
        self.assertGreater(
            match_tier_score("星辰ai", "星辰ai", ["星辰ai"], "星辰AI"),
            match_tier_score("星辰ai", "星辰ai", ["星辰ai"], "今天聊星辰AI设计"),
        )

    def test_cjk_ascii_infix_and_space_and_note_recall(self) -> None:
        # CJK+ASCII author suffix ("AI" inside "星辰AI") must match.
        hits_ai = self.storage.list_items(query="AI", sort="relevance", limit=50)
        self.assertIn(int(self.it_mixed["id"]), {int(x["id"]) for x in hits_ai})

        # Full-width query matches ASCII/mixed text.
        hits_fw = self.storage.list_items(query="ＡＩ", sort="relevance", limit=50)
        self.assertIn(int(self.it_mixed["id"]), {int(x["id"]) for x in hits_fw})

        # CJK+ASCII title suffix ("Lab" inside "极光Lab").
        hits_lab = self.storage.list_items(query="Lab", sort="relevance", limit=50)
        self.assertIn(int(self.it_mixed["id"]), {int(x["id"]) for x in hits_lab})

        # ASCII infix inside single ASCII token ("Brain" inside "ClipBrainStudio").
        hits_brain = self.storage.list_items(query="Brain", sort="relevance", limit=50)
        self.assertIn(int(self.it_ascii_infix["id"]), {int(x["id"]) for x in hits_brain})

        # Space-stripped matching in both directions.
        hits_no_space = self.storage.list_items(query="蓝鲸AI", sort="relevance", limit=50)
        self.assertIn(int(self.it_spaced["id"]), {int(x["id"]) for x in hits_no_space})

        # Chinese 2-char substring inside personal_note.
        hits_note = self.storage.list_items(query="纸飞", sort="relevance", limit=50)
        self.assertIn(int(self.it_mixed["id"]), {int(x["id"]) for x in hits_note})

    def test_radar_creators_status_relax_rank_and_alias_videos(self) -> None:
        # Default status="active" without search_all_status stays strictly active-only.
        strict_res = list_radar_creators(self.storage, query="静默墨水", status="active")
        self.assertEqual(strict_res["total"], 0)
        self.assertFalse(strict_res["inactive_included"])

        # Explicit search_all_status=True with non-empty query includes inactive creators.
        relaxed = list_radar_creators(self.storage, query="静默墨水", status="active", search_all_status=True)
        self.assertEqual(relaxed["total"], 1)
        self.assertEqual(relaxed["effective_status"], "all")
        self.assertTrue(relaxed["inactive_included"])
        self.assertEqual(relaxed["creators"][0]["creator_key"], "wechat:silent-ink")

        # Rank #55 creator (2-char Chinese substring) and discovery_note match.
        rank55 = list_radar_creators(self.storage, query="拾光", status="active", search_all_status=True)
        self.assertEqual([c["creator_key"] for c in rank55["creators"]], ["douyin:syn-55"])

        note_hit = list_radar_creators(self.storage, query="棱镜效应", status="active", search_all_status=True)
        self.assertEqual([c["creator_key"] for c in note_hit["creators"]], ["bilibili:aurora-lab"])

        # Platform alias + nickname multi-term match.
        plat_hit = list_radar_creators(self.storage, query="抖音 拾光", status="active", search_all_status=True)
        self.assertEqual([c["creator_key"] for c in plat_hit["creators"]], ["douyin:syn-55"])

        # Alias expansion on list_radar_videos(creator_key=...).
        alias_vids = list_radar_videos(self.storage, creator_key="douyin:alias-main")
        self.assertEqual([v["video_key"] for v in alias_vids["videos"]], ["douyin:alias-v1"])

    def test_unified_search_merges_ranks_and_handles_xss_and_legacy_db(self) -> None:
        # Merged source="both" creator ranks above partial matches.
        res_star = unified_search(self.storage, query="星辰AI")
        self.assertGreaterEqual(res_star["creators_total"], 1)
        self.assertEqual(res_star["creators"][0]["nickname"], "星辰AI")
        self.assertEqual(res_star["creators"][0]["source"], "both")
        self.assertEqual(res_star["creators"][0]["favorite_count"], 1)
        self.assertEqual(res_star["radar_videos"][0]["video_key"], "douyin:star-v1")
        self.assertEqual(res_star["items"][0]["id"], int(self.it_mixed["id"]))

        # Radar-only creator with 0 videos and 0 items.
        res_aurora = unified_search(self.storage, query="极光Lab")
        self.assertEqual(res_aurora["creators"][0]["creator_key"], "bilibili:aurora-lab")
        self.assertEqual(res_aurora["creators"][0]["source"], "radar")

        # Favorites-only creator.
        res_fav = unified_search(self.storage, query="晨光")
        self.assertEqual(res_fav["creators"][0]["nickname"], "晨光独行")
        self.assertEqual(res_fav["creators"][0]["source"], "favorites")

        # Inactive creator still returned by unified global search.
        res_inactive = unified_search(self.storage, query="静默")
        self.assertEqual(res_inactive["creators"][0]["creator_key"], "wechat:silent-ink")
        self.assertEqual(res_inactive["creators"][0]["active"], 0)

        # XSS payload safely returns empty without crashing SQL.
        res_xss = unified_search(self.storage, query="<script>alert(1)</script>")
        self.assertEqual(res_xss["creators_total"], 0)
        self.assertEqual(res_xss["radar_videos_total"], 0)
        self.assertEqual(res_xss["items_total"], 0)

        # Legacy DB without radar tables still searches items cleanly.
        with tempfile.TemporaryDirectory(prefix="clipbrain_legacy_") as ldir:
            legacy = Storage(AppConfig(data_dir=Path(ldir)))
            legacy.upsert_item(url="https://example.com/legacy", title="旧库条目", author="旧作者")
            with legacy.connect() as conn:
                conn.execute("DROP TABLE IF EXISTS radar_videos")
                conn.execute("DROP TABLE IF EXISTS radar_creators")
            lres = unified_search(legacy, query="旧作者")
            self.assertEqual(lres["creators"][0]["source"], "favorites")
            self.assertEqual(lres["radar_videos_total"], 0)
            self.assertEqual(lres["items_total"], 1)

    def test_http_search_endpoint_contract(self) -> None:
        server = create_server(self.storage, host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            st_bad, _ = _http_get(f"http://127.0.0.1:{port}/api/search?q=test&limit=0")
            self.assertEqual(st_bad, 400)

            q = urllib.parse.quote("拾光")
            st_ok, body = _http_get(f"http://127.0.0.1:{port}/api/search?q={q}&creator_limit=5&radar_limit=5&limit=5")
            self.assertEqual(st_ok, 200)
            self.assertEqual(body["creators"][0]["creator_key"], "douyin:syn-55")
            self.assertIn("items", body)
            self.assertIn("skills", body)
            self.assertIn("counts", body)

            st_rc, rc_body = _http_get(
                f"http://127.0.0.1:{port}/api/radar/creators?q={urllib.parse.quote('静默墨水')}&status=active&search_all_status=1"
            )
            self.assertEqual(st_rc, 200)
            self.assertEqual(rc_body["total"], 1)
            self.assertTrue(rc_body["inactive_included"])
        finally:
            server.shutdown()
            server.server_close()

    def test_frontend_ime_and_cancel_button_guards(self) -> None:
        css = (REPO_ROOT / "favbrain/web/styles.css").read_text("utf-8")
        self.assertIn('input[type="search"]::-webkit-search-cancel-button', css)
        js = (REPO_ROOT / "favbrain/web/app.js").read_text("utf-8")
        self.assertIn("compositionend", js)
        self.assertIn("data-radar-clear-search", js)
        self.assertIn("data-radar-matched-creators", js)
        self.assertIn("global-search-panel", js)


if __name__ == "__main__":
    unittest.main()
