"""Integration tests for the live HTTP Workbench server and Read-Only MCP stdio server.
IO: Loopback HTTP, in-memory JSON-RPC and temporary SQLite. See README.md.
Docs: README.md.
"""

from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from favbrain.config import AppConfig
from favbrain.demo import seed_demo_data
from favbrain.mcp_server import MCPServer
from favbrain.server import create_server
from favbrain.storage import Storage


class TestServerAndMCP(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_path = Path(self.tmp.name)
        self.storage = Storage(AppConfig(data_dir=self.tmp_path / "data"))
        self.demo_info = seed_demo_data(self.storage)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_live_http_server_endpoints_and_security(self) -> None:
        # Insert an item containing an XSS payload to verify safe JSON/UI handling
        xss_item, _ = self.storage.upsert_item(
            url="https://example.org/xss-test",
            title='<script>alert("xss")</script> Safe Title',
            raw_text='<img src=x onerror=alert(1)> Normal text',
        )

        server = create_server(self.storage, host="127.0.0.1", port=0, provider_name="mock")
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            # 1. Root HTML
            with urllib.request.urlopen(f"{base}/") as resp:
                self.assertEqual(resp.status, 200)
                html = resp.read().decode("utf-8")
                self.assertIn("FavBrain", html)
                self.assertIn("Content-Security-Policy", resp.headers)

            # 2. Static JS contains strict HTML escaping and explicit UTF-8 JS MIME type
            with urllib.request.urlopen(f"{base}/static/app.js") as resp:
                self.assertEqual(resp.status, 200)
                self.assertTrue(resp.headers.get("Content-Type", "").startswith("application/javascript"))
                js = resp.read().decode("utf-8")
                self.assertIn("escapeHtml", js)

            # 3. API GET endpoints
            for ep in (
                "/api/overview",
                "/api/items",
                f"/api/items/{xss_item['id']}",
                "/api/folders",
                "/api/skills",
                "/api/search?q=SQLite",
            ):
                with urllib.request.urlopen(f"{base}{ep}") as resp:
                    self.assertEqual(resp.status, 200, f"Failed GET {ep}")
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertIsInstance(data, dict)

            # 4. Cross-origin CSRF mutation blocked
            bad_req = urllib.request.Request(
                f"{base}/api/folders",
                data=json.dumps({"name": "Evil"}).encode("utf-8"),
                headers={"Content-Type": "application/json", "Origin": "https://evil.example.com"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(bad_req)
            self.assertEqual(ctx.exception.code, 403)
            ctx.exception.close()

            # 5. SSRF URL blocked via POST /api/items
            ssrf_req = urllib.request.Request(
                f"{base}/api/items",
                data=json.dumps({"url": "http://169.254.169.254/latest/meta-data/"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx2:
                urllib.request.urlopen(ssrf_req)
            self.assertEqual(ctx2.exception.code, 400)
            ctx2.exception.close()

            # 6. Pagination on /api/items (total, limit, offset, has_more)
            with urllib.request.urlopen(f"{base}/api/items?limit=2&offset=0") as resp:
                page1 = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(page1["count"], 2)
                self.assertEqual(page1["total"], 4)
                self.assertTrue(page1["has_more"])
            with urllib.request.urlopen(f"{base}/api/items?limit=2&offset=2") as resp:
                page2 = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(page2["count"], 2)
                self.assertEqual(page2["offset"], 2)
                self.assertFalse(page2["has_more"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_mcp_stdio_jsonrpc_roundtrip(self) -> None:
        slug = self.demo_info["demo_skill_slug"]
        first_item_id = self.demo_info["item_ids"][0]
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "search_stashes", "arguments": {"query": "SQLite"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "list_folders", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "list_skills", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "get_skill_markdown", "arguments": {"slug": slug}}},
            {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "get_stash_detail", "arguments": {"item_id": first_item_id}}},
        ]
        stdin_buf = io.BytesIO(("\n".join(json.dumps(r) for r in requests) + "\n").encode("utf-8"))
        stdout_buf = io.BytesIO()

        MCPServer(self.storage).serve_stdio(stdin=stdin_buf, stdout=stdout_buf)
        responses = [json.loads(line) for line in stdout_buf.getvalue().decode("utf-8").splitlines() if line.strip()]
        self.assertEqual(len(responses), 7)  # notification produces no response

        # initialize
        self.assertEqual(responses[0]["id"], 1)
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "ClipBrain")

        # tools/list
        tool_names = {t["name"] for t in responses[1]["result"]["tools"]}
        self.assertEqual(
            tool_names,
            {
                "get_library_head",
                "recall_for_task",
                "read_item_slice",
                "get_radar_overview",
                "search_radar_videos",
                "list_item_chats",
                "get_item_chat",
                "get_action_queue",
                "scan_actionable_items",
                "run_action_item",
                "search_stashes",
                "get_stash_detail",
                "list_folders",
                "list_skills",
                "get_skill_markdown",
                "list_patterns",
                "prepare_for_host",
                "save_host_analysis",
                "process_queue",
                "add_stash",
            },
        )

        # search_stashes
        search_payload = json.loads(responses[2]["result"]["content"][0]["text"])
        self.assertGreaterEqual(search_payload["count"], 1)

        # list_folders
        folders_payload = json.loads(responses[3]["result"]["content"][0]["text"])
        self.assertEqual(folders_payload["folders"], [])

        # list_skills
        skills_payload = json.loads(responses[4]["result"]["content"][0]["text"])
        self.assertGreaterEqual(len(skills_payload["skills"]), 1)

        # get_skill_markdown
        skill_md = responses[5]["result"]["content"][0]["text"]
        self.assertTrue(skill_md.startswith("---\nname: "))

        # get_stash_detail
        detail_payload = json.loads(responses[6]["result"]["content"][0]["text"])
        self.assertEqual(detail_payload["id"], first_item_id)

    def test_mcp_read_only_storage_and_non_object_jsonrpc_guard(self) -> None:
        ro_storage = Storage(self.storage.config, read_only=True)
        # Reads work cleanly in read-only mode
        self.assertEqual(ro_storage.list_folders(), [])
        # Any accidental write attempt is blocked by SQLite mode=ro / query_only=ON
        with self.assertRaises(sqlite3.OperationalError):
            ro_storage.create_folder("Should Fail")

        # Non-object JSON-RPC payloads return -32600 Invalid Request without crashing
        bad_stream = io.BytesIO(b"[1, 2, 3]\n\"not-an-object\"\n42\n")
        out_stream = io.BytesIO()
        MCPServer(ro_storage).serve_stdio(stdin=bad_stream, stdout=out_stream)
        responses = [json.loads(ln) for ln in out_stream.getvalue().decode("utf-8").splitlines() if ln.strip()]
        self.assertEqual(len(responses), 3)
        for resp in responses:
            self.assertEqual(resp["error"]["code"], -32600)

    def test_skills_pagination_over_100_records_and_api_process_counts(self) -> None:
        from unittest import mock

        # Seed 105 skills to verify pagination breaks the old 100-item ceiling
        for i in range(105):
            self.storage.save_skill(
                item_id=None,
                slug=f"bulk-skill-{i:03d}",
                name=f"bulk-skill-{i:03d}",
                description=f"Bulk skill {i}",
                markdown=f"---\nname: bulk-skill-{i:03d}\ndescription: Bulk {i}\n---\n# Bulk {i}\n",
            )
        total_expected = self.storage.count_skills()
        self.assertGreaterEqual(total_expected, 105)
        tail = self.storage.list_skills(limit=50, offset=100)
        self.assertEqual(len(tail), total_expected - 100)

        # Add 1 pending item that will fall into partial when distillation fails
        self.storage.upsert_item(
            url="https://example.org/api-partial",
            platform="web",
            title="AI Agent Workflow Guide",
            raw_text=("Step-by-step workflow checklist for reliable agents. " * 10),
        )

        server = create_server(self.storage, host="127.0.0.1", port=0, provider_name="mock")
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"{base}/api/skills?limit=40&offset=80") as resp:
                page = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(page["total"], total_expected)
                self.assertEqual(page["limit"], 40)
                self.assertEqual(page["offset"], 80)
                self.assertEqual(page["count"], total_expected - 80)
                self.assertFalse(page["has_more"])

            req = urllib.request.Request(
                f"{base}/api/process",
                data=json.dumps({}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with mock.patch("favbrain.ai_engine.distill_skill", side_effect=RuntimeError("boom")):
                with urllib.request.urlopen(req) as resp:
                    proc_data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(proc_data["succeeded"], 0)
                    self.assertEqual(proc_data["partial"], 1)
                    self.assertEqual(proc_data["failed"], 0)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_xiaohongshu_douyin_api_filter_and_bilingual_static_ui(self) -> None:
        self.storage.upsert_item(
            url="https://www.xiaohongshu.com/explore/xhs001",
            platform="xiaohongshu",
            title="XHS Test Note",
            raw_text="Sample content",
        )
        self.storage.upsert_item(
            url="https://www.douyin.com/video/dy001",
            platform="douyin",
            title="Douyin Test Video",
            raw_text="Sample video transcript",
        )

        server = create_server(self.storage, host="127.0.0.1", port=0, provider_name="mock")
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"{base}/api/items?platform=xiaohongshu") as resp:
                xhs_data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(xhs_data["total"], 1)
                self.assertEqual(xhs_data["items"][0]["platform"], "xiaohongshu")
                self.assertEqual(xhs_data["items"][0]["title"], "XHS Test Note")

            with urllib.request.urlopen(f"{base}/api/items?platform=douyin") as resp:
                dy_data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(dy_data["total"], 1)
                self.assertEqual(dy_data["items"][0]["platform"], "douyin")
                self.assertEqual(dy_data["items"][0]["title"], "Douyin Test Video")

            with urllib.request.urlopen(f"{base}/") as resp:
                html = resp.read().decode("utf-8")
                self.assertIn('id="primary-modules"', html)
                self.assertIn('id="sidebar-divider"', html)
                self.assertIn('id="sidebar-context"', html)
                self.assertIn('id="subnav-heading"', html)
                self.assertIn('id="platforms-heading"', html)
                self.assertIn('data-platform="all"', html)
                self.assertIn('data-platform="xiaohongshu"', html)
                self.assertIn('data-platform="douyin"', html)
                self.assertIn('id="lang-toggle-btn"', html)

            with urllib.request.urlopen(f"{base}/static/app.js") as resp:
                js = resp.read().decode("utf-8")
                for marker in (
                    "favbrain_lang", "小红书", "抖音", "原文结构", "真伪核查", "提炼技能",
                    "switchPrimaryModule", "selectRadarPlatform", "snapshotLibraryMemory",
                ):
                    self.assertIn(marker, js)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_init_demo_lang_zh_cli_and_seeder(self) -> None:
        import contextlib
        from favbrain.cli import main as cli_main

        zh_dir = self.tmp_path / "zh_demo"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli_main(["--data-dir", str(zh_dir), "init", "--demo", "--lang", "zh"])
        self.assertEqual(rc, 0)
        self.assertIn("(zh)", out.getvalue())

        zh_storage = Storage(AppConfig(data_dir=zh_dir))
        items = zh_storage.list_items()
        self.assertEqual(len(items), 3)
        platforms = {it["platform"] for it in items}
        self.assertEqual(platforms, {"xiaohongshu", "douyin", "github"})

        xhs_items = zh_storage.list_items(platform="xiaohongshu")
        self.assertEqual(len(xhs_items), 1)
        self.assertTrue(xhs_items[0]["has_skill"])
        full_xhs = zh_storage.get_item(xhs_items[0]["id"])
        assert full_xhs is not None
        self.assertTrue(full_xhs["structured_md"].strip())
        self.assertTrue(full_xhs["fact_check_md"].strip())
        self.assertTrue(full_xhs["deconstruct_md"].strip())

        skills = zh_storage.list_skills()
        self.assertGreaterEqual(len(skills), 1)
        skill_path = Path(skills[0]["export_path"])
        self.assertTrue(skill_path.is_file())
        self.assertTrue(skill_path.read_text(encoding="utf-8").startswith("---\nname: "))

    def test_item_cover_proxy_and_cache(self) -> None:
        from unittest.mock import patch
        from favbrain.security import FetchResult

        png_bytes = bytes.fromhex(
            "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
            "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
        )
        no_cover, _ = self.storage.upsert_item(url="https://example.com/no-cover", title="No Cover")
        with_cover, _ = self.storage.upsert_item(
            url="https://example.com/with-cover",
            title="With Cover",
            cover_url="https://cdn.example.com/cover.png",
        )
        bad_bytes_item, _ = self.storage.upsert_item(
            url="https://example.com/bad-cover",
            title="Bad Cover",
            cover_url="https://cdn.example.com/not-image.html",
        )

        server = create_server(self.storage, host="127.0.0.1", port=0)
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            # Missing item / missing cover_url -> 404
            for url in (f"{base}/api/items/99999/cover", f"{base}/api/items/{no_cover['id']}/cover"):
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(url)
                self.assertEqual(ctx.exception.code, 404)

            # Uncached valid cover fetches, validates magic bytes, caches, and serves with image/png
            fake_fetch = FetchResult(
                url="https://cdn.example.com/cover.png",
                final_url="https://cdn.example.com/cover.png",
                status=200,
                content_type="image/png",
                body=png_bytes,
            )
            with patch("favbrain.server.validate_public_url"), patch("favbrain.server.safe_fetch_bytes", return_value=fake_fetch) as m_fetch:
                with urllib.request.urlopen(f"{base}/api/items/{with_cover['id']}/cover") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get("Content-Type"), "image/png")
                    self.assertEqual(resp.read(), png_bytes)
                self.assertEqual(m_fetch.call_count, 1)

            cached_path = self.storage.config.data_dir / "archive" / "covers" / f"{with_cover['id']}.png"
            self.assertTrue(cached_path.is_file())

            # Second request served straight from cache (no refetch)
            with patch("favbrain.server.safe_fetch_bytes") as m_fetch2:
                with urllib.request.urlopen(f"{base}/api/items/{with_cover['id']}/cover") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get("Content-Type"), "image/png")
                    self.assertEqual(resp.read(), png_bytes)
                m_fetch2.assert_not_called()

            # Non-image payload rejected with 404 and not cached
            bad_fetch = FetchResult(
                url="https://cdn.example.com/not-image.html",
                final_url="https://cdn.example.com/not-image.html",
                status=200,
                content_type="text/html",
                body=b"<html>nope</html>",
            )
            with patch("favbrain.server.validate_public_url"), patch("favbrain.server.safe_fetch_bytes", return_value=bad_fetch):
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/api/items/{bad_bytes_item['id']}/cover")
                self.assertEqual(ctx.exception.code, 404)
            self.assertFalse((self.storage.config.data_dir / "archive" / "covers" / f"{bad_bytes_item['id']}.html").exists())
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
