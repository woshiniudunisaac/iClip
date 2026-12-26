"""Tests for Plugin Extension Protocol v1, reader expand/zoom controls, and caption_only UI contract.

Domain: Open-Core Extension Points & Reader UX
IO: Uses isolated temporary directories and local loopback HTTP servers; zero external network calls.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error
import urllib.request

from favbrain.ai_cli import save_ai_prompt, update_ai_config
from favbrain.config import AppConfig
from favbrain.plugins import discover_plugins, resolve_plugins_dir
from favbrain.server import WEB_DIR, create_server
from favbrain.storage import Storage

ROOT = Path(__file__).resolve().parents[1]


def _write_plugin(
    root: Path,
    folder: str,
    manifest: dict,
    files: dict[str, str] | None = None,
) -> Path:
    pdir = root / folder
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "plugin.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    for rel, content in (files or {}).items():
        target = pdir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return pdir


class PluginsDiscoveryTests(unittest.TestCase):
    def test_missing_or_empty_dir_returns_pure_core(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does-not-exist"
            reg = discover_plugins(missing)
            self.assertFalse(reg.plugins_dir_exists)
            self.assertEqual(reg.enabled_plugins if hasattr(reg, "enabled_plugins") else list(reg.plugins), [])
            self.assertEqual(
                reg.enabled_capabilities,
                {"skill_distiller": False, "viral_teardown": False, "storyboard": False},
            )

    def test_valid_plugins_enable_capabilities_and_strip_prompt_comment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p_root = Path(tmp) / "plugins"
            _write_plugin(
                p_root,
                "skill-distiller",
                {
                    "id": "skill-distiller",
                    "name": "Skill Distiller",
                    "version": "1.0.0",
                    "tabs": ["skill"],
                },
            )
            _write_plugin(
                p_root,
                "creator-suite",
                {
                    "id": "creator-suite",
                    "name": "Creator Suite",
                    "version": "1.0.0",
                    "tabs": ["deconstruct", "storyboard"],
                    "prompts": ["viral_teardown", "storyboard"],
                    "prompt_files": {
                        "viral_teardown": "prompts/viral.md",
                        "storyboard": "prompts/sb.md",
                    },
                },
                files={
                    "prompts/viral.md": "<!-- private header -->\nCUSTOM_VIRAL_PROMPT {{title}}",
                    "prompts/sb.md": "CUSTOM_STORYBOARD_PROMPT {{ref_text}}",
                },
            )
            reg = discover_plugins(p_root)
            self.assertTrue(reg.plugins_dir_exists)
            self.assertEqual(list(reg.errors), [])
            self.assertEqual(
                reg.enabled_capabilities,
                {"skill_distiller": True, "viral_teardown": True, "storyboard": True},
            )
            self.assertEqual(reg.prompt_defaults["viral_teardown"], "CUSTOM_VIRAL_PROMPT {{title}}")
            self.assertEqual(reg.prompt_defaults["storyboard"], "CUSTOM_STORYBOARD_PROMPT {{ref_text}}")

    def test_rejects_symlink_and_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            secret = base / "secret.md"
            secret.write_text("SECRET", encoding="utf-8")

            p_root = base / "plugins"
            _write_plugin(
                p_root,
                "traversal",
                {
                    "id": "traversal",
                    "name": "Bad Traversal",
                    "prompts": ["viral_teardown"],
                    "prompt_files": {"viral_teardown": "../../secret.md"},
                },
            )
            bad_sym = _write_plugin(
                p_root,
                "sym-prompt",
                {
                    "id": "sym-prompt",
                    "name": "Bad Symlink",
                    "prompts": ["storyboard"],
                    "prompt_files": {"storyboard": "prompts/sb.md"},
                },
            )
            (bad_sym / "prompts").mkdir(parents=True, exist_ok=True)
            os.symlink(secret, bad_sym / "prompts" / "sb.md")

            reg = discover_plugins(p_root)
            self.assertEqual(reg.plugins, ())
            self.assertEqual(len(reg.errors), 2)
            self.assertEqual(
                reg.enabled_capabilities,
                {"skill_distiller": False, "viral_teardown": False, "storyboard": False},
            )

    def test_resolve_plugins_dir_env_and_data_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            data_dir = base / "lib"
            local_plugins = data_dir / "plugins"
            local_plugins.mkdir(parents=True)
            fake_home = base / "home"
            fake_home.mkdir()

            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("ICLIP_PLUGINS_DIR", None)
                os.environ.pop("CLIPBRAIN_PLUGINS_DIR", None)
                self.assertEqual(resolve_plugins_dir(data_dir=data_dir, home=fake_home), local_plugins)

            env_dir = base / "env-plugins"
            with mock.patch.dict(os.environ, {"ICLIP_PLUGINS_DIR": str(env_dir)}, clear=False):
                self.assertEqual(resolve_plugins_dir(data_dir=data_dir, home=fake_home), env_dir)

            with mock.patch.dict(os.environ, {"ICLIP_PLUGINS_DIR": ""}, clear=False):
                self.assertIsNone(resolve_plugins_dir(data_dir=data_dir, home=fake_home))


class PluginServerAndReaderContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.data_dir = self.base / "library"
        self.plugins_dir = self.base / "plugins"
        self.plugins_dir.mkdir()
        self.storage = Storage(AppConfig(data_dir=self.data_dir))
        self.server = create_server(
            self.storage,
            host="127.0.0.1",
            port=0,
            plugins_dir=self.plugins_dir,
        )
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3.0)
        self._tmp.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_bootstrap_and_plugins_pure_vs_mounted(self) -> None:
        code, boot = self._req("GET", "/api/bootstrap")
        self.assertEqual(code, 200)
        self.assertEqual(
            boot["enabled_capabilities"],
            {"skill_distiller": False, "viral_teardown": False, "storyboard": False},
        )
        self.assertEqual(boot["enabled_plugins"], [])

        code, pdata = self._req("GET", "/api/ai/prompts")
        self.assertEqual(code, 200)
        by_key = {p["key"]: p for p in pdata["prompts"]}
        self.assertFalse(by_key["viral_teardown"]["plugin_enabled"])
        self.assertFalse(by_key["storyboard"]["plugin_enabled"])
        self.assertTrue(by_key["structure"]["plugin_enabled"])
        self.assertTrue(by_key["fact_check"]["plugin_enabled"])

        # Mount plugins dynamically and verify bootstrap + prompts reflect them immediately.
        _write_plugin(
            self.plugins_dir,
            "skill-distiller",
            {"id": "skill-distiller", "name": "Skill Distiller", "tabs": ["skill"]},
        )
        _write_plugin(
            self.plugins_dir,
            "creator-suite",
            {
                "id": "creator-suite",
                "name": "Creator Suite",
                "tabs": ["deconstruct", "storyboard"],
                "prompts": ["viral_teardown", "storyboard"],
                "prompt_files": {"viral_teardown": "prompts/viral.md"},
            },
            files={"prompts/viral.md": "PLUGIN_DEFAULT_VIRAL {{title}}"},
        )

        code, plug = self._req("GET", "/api/plugins")
        self.assertEqual(code, 200)
        self.assertEqual(
            plug["enabled_capabilities"],
            {"skill_distiller": True, "viral_teardown": True, "storyboard": True},
        )

        code, pdata2 = self._req("GET", "/api/ai/prompts")
        self.assertEqual(code, 200)
        by_key2 = {p["key"]: p for p in pdata2["prompts"]}
        self.assertTrue(by_key2["viral_teardown"]["plugin_enabled"])
        self.assertTrue(by_key2["viral_teardown"]["plugin_provided"])
        self.assertTrue(by_key2["viral_teardown"]["has_plugin_default"])
        self.assertEqual(by_key2["viral_teardown"]["plugin_id"], "creator-suite")
        self.assertFalse(by_key2["viral_teardown"]["shadows_plugin_default"])
        self.assertEqual(by_key2["viral_teardown"]["source_status"], "plugin_default")
        self.assertEqual(by_key2["structure"]["source_status"], "builtin_default")
        self.assertEqual(by_key2["viral_teardown"]["default_content"], "PLUGIN_DEFAULT_VIRAL {{title}}")
        self.assertEqual(by_key2["viral_teardown"]["content"], "PLUGIN_DEFAULT_VIRAL {{title}}")

        # User SQLite override still takes precedence over plugin default and reports shadowing explicitly.
        save_ai_prompt(self.storage, "viral_teardown", "USER_OVERRIDE {{title}}")
        save_ai_prompt(self.storage, "structure", "USER_STRUCTURE {{raw_text}}")
        _, pdata3 = self._req("GET", "/api/ai/prompts")
        by_key3 = {p["key"]: p for p in pdata3["prompts"]}
        self.assertEqual(by_key3["viral_teardown"]["content"], "USER_OVERRIDE {{title}}")
        self.assertEqual(by_key3["viral_teardown"]["default_content"], "PLUGIN_DEFAULT_VIRAL {{title}}")
        self.assertTrue(by_key3["viral_teardown"]["is_custom"])
        self.assertTrue(by_key3["viral_teardown"]["has_plugin_default"])
        self.assertTrue(by_key3["viral_teardown"]["shadows_plugin_default"])
        self.assertEqual(by_key3["viral_teardown"]["source_status"], "custom_shadows_plugin")
        self.assertEqual(by_key3["viral_teardown"]["plugin_id"], "creator-suite")
        self.assertFalse(by_key3["structure"]["has_plugin_default"])
        self.assertFalse(by_key3["structure"]["shadows_plugin_default"])
        self.assertEqual(by_key3["structure"]["source_status"], "custom")

        # Also verify skill_distill is accepted in plugin prompt_files via ALLOWED_PROMPTS
        _write_plugin(
            self.plugins_dir,
            "skill-prompt-ext",
            {
                "id": "skill-prompt-ext",
                "name": "Skill Prompt Ext",
                "tabs": ["skill"],
                "prompts": ["skill_distill"],
                "prompt_files": {"skill_distill": "prompts/distill.md"},
            },
            files={"prompts/distill.md": "PLUGIN_SKILL_DISTILL {{content}}"},
        )
        _, pdata4 = self._req("GET", "/api/ai/prompts")
        by_key4 = {p["key"]: p for p in pdata4["prompts"]}
        self.assertTrue(by_key4["skill_distill"]["has_plugin_default"])
        self.assertEqual(by_key4["skill_distill"]["plugin_id"], "skill-prompt-ext")
        self.assertEqual(by_key4["skill_distill"]["source_status"], "plugin_default")

        # Verify sync connectors alias responds identically to /api/sync/status.
        code_s, st = self._req("GET", "/api/sync/status")
        code_c, conns = self._req("GET", "/api/sync/connectors")
        self.assertEqual(code_s, 200)
        self.assertEqual(code_c, 200)
        self.assertIn("connectors", conns)
        self.assertEqual(len(conns["connectors"]), len(st["connectors"]))

    def test_reader_source_link_preserves_sync_identity(self) -> None:
        url = "https://example.org/post/1"
        item, _ = self.storage.insert_synced_item({
            "url": url, "canonical_url": url, "platform": "web", "title": "Source",
        })
        path = f"/api/items/{item['id']}"
        link = "https://example.org/correction"
        _, result = self._req("PATCH", path, {"source_link": link, "tags": ["saved"]})
        self.assertEqual(result["item"]["source_meta"]["source_link"], link)
        self.assertEqual(result["item"]["url"], url)
        self.assertEqual(result["item"]["canonical_url"], url)
        for bad in ("javascript:alert(1)", "https://user:pass@example.org", 123):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._req("PATCH", path, {"source_link": bad})
            self.assertEqual(ctx.exception.code, 400)
        _, result = self._req("PATCH", path, {"source_link": ""})
        self.assertNotIn("source_link", result["item"]["source_meta"])
        self.assertEqual(result["item"]["tags"], ["saved"])

    def test_retranscribe_endpoint_uses_transcribe_video_item(self) -> None:
        item, _ = self.storage.insert_synced_item(
            {
                "url": "https://example.com/video/42",
                "canonical_url": "https://example.com/video/42",
                "platform": "douyin",
                "title": "Caption Only Video",
                "author": "Author",
                "summary": "Short caption only",
                "source_meta": {"transcript_status": "caption_only"},
            }
        )
        iid = item["id"]
        update_ai_config(self.storage, {"enabled": False})

        def fake_transcribe(store: Storage, row: dict, *, force: bool = False) -> dict:
            self.assertTrue(force)
            full_text = (
                "# Transcript\n\n- `[00:00]` FULL SPOKEN TRANSCRIPT TEXT 这是一段真实完整的口播逐字稿内容，"
                "包含足够的口播文字用于通过八十字有效全文逐字稿门禁检查并支持后续结构化精读。\n"
            )
            store.save_transcript(row["id"], full_text)
            return {
                "ok": True,
                "transcript_status": "full",
                "method": "mock_asr",
                "transcript_path": f"{row['id']}.md.gz",
                "chars": len(full_text),
                "reason": "",
            }

        import favbrain.transcribe as transcribe_mod

        with mock.patch.object(transcribe_mod, "transcribe_video_item", side_effect=fake_transcribe, create=True):
            code, res = self._req("POST", f"/api/items/{iid}/retranscribe", {"restructure": False})
        self.assertEqual(code, 200)
        self.assertEqual(res["transcript_status"], "full")
        self.assertTrue(res["retranscribed"])
        self.assertEqual(res["method"], "mock_asr")
        self.assertFalse(res["stale_structured"])

    def test_ui_html_css_js_contracts_and_demo_parity(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
        js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
        demo_html = (ROOT / "docs/demo/index.html").read_text(encoding="utf-8")

        # Pure Core HTML defaults plugin controls to hidden (zero flash).
        for snippet in (
            'id="reader-teardown-btn" class="btn primary" hidden',
            'data-tab="storyboard" data-i18n="tabStoryboard" hidden',
            'data-tab="teardown" data-i18n="viralTeardown" hidden',
            'data-tab="skill" hidden',
            'id="teardown-filter-label" hidden',
            'id="batch-teardown-btn" hidden',
            'id="host-export-option" hidden',
        ):
            self.assertIn(snippet, html)

        # Reader expand & zoom controls exist in both index.html and demo HTML.
        for dom_id in (
            "reader-expand-btn",
            "reader-zoom-out",
            "reader-zoom-reset",
            "reader-zoom-in",
        ):
            self.assertIn(f'id="{dom_id}"', html)
            self.assertIn(f'id="{dom_id}"', demo_html)

        self.assertIn("--reader-font-scale", css)
        self.assertIn("#detail-modal[data-reader-zoom=\"120\"]", css)
        self.assertIn("#detail-modal[data-reader-zoom=\"160\"]", css)
        self.assertIn("modal.dataset.readerZoom = String(zoom)", js)
        self.assertNotIn('setProperty("--reader-font-scale"', js)
        self.assertIn("#detail-modal.is-expanded", css)
        self.assertIn("min(94vw, 1180px)", css)
        self.assertIn('id="caption-only-banner"', js)
        self.assertIn('id="retranscribe-btn"', js)
        self.assertIn('api("/api/bootstrap")', js)

    def test_no_private_tokens_in_touched_files(self) -> None:
        forbidden = (
            re.compile("/" + "Users" + "/"),
            re.compile(r"\b" + "34" + "56" + r"\b"),
            re.compile(r"\b" + "ag" + "y" + r"\b", re.I),
            re.compile(r"\b" + "sc" + "ys" + r"\b", re.I),
            re.compile("生" + "财"),
        )
        targets = (
            ROOT / "favbrain/plugins.py",
            ROOT / "favbrain/ai_cli.py",
            ROOT / "favbrain/ai_engine.py",
            ROOT / "favbrain/server.py",
            WEB_DIR / "index.html",
            WEB_DIR / "styles.css",
            WEB_DIR / "app.js",
            ROOT / "docs/demo/index.html",
        )
        for path in targets:
            text = path.read_text(encoding="utf-8")
            for pat in forbidden:
                self.assertIsNone(pat.search(text), f"Privacy leak {pat.pattern!r} in {path}")


if __name__ == "__main__":
    unittest.main()
