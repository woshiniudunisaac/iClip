"""Check the guide's routing claims against the real handlers and a synthetic CLI.

Domain: public documentation contracts. IO: disposable HOME, isolated SQLite, loopback
HTTP and an inert Python child that records only the model label and an input digest.
Docs: docs/开发文档.md D-07 and docs/产品文档.md F-10, F-16, F-17.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from favbrain import ai_cli, ai_engine, cli, patterns
from favbrain.config import AppConfig
from favbrain.mcp_server import MCPServer
from favbrain.server import create_server
from favbrain.storage import Storage
from scripts.verify_iclip_e2e_headless import http_json


_PROBE = r"""
import hashlib, json, sys
from pathlib import Path
with Path(__file__).with_suffix(".jsonl").open("a", encoding="utf-8") as log:
    print(json.dumps([sys.argv[1], hashlib.sha256(sys.stdin.buffer.read()).hexdigest()]), file=log)
print("---\nname: offline-probe\ndescription: Check only\n---\n## Steps\nFixture result")
"""


class GuideRouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR") if k in os.environ}
        env.update(HOME=str(root), USERPROFILE=str(root), CLIPBRAIN_HEADLESS="1", NO_PROXY="127.0.0.1")
        isolated = patch.dict(os.environ, env, clear=True)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.storage = Storage(AppConfig(root / "library"))
        self.plugins = root / "plugins"
        self.plugins.mkdir()
        self.probe = root / "probe.py"
        self.probe.write_text(_PROBE, encoding="utf-8")
        self.log = self.probe.with_suffix(".jsonl")
        self.log.touch()
        ai_cli.update_ai_config(self.storage, {
            "provider": "custom", "enabled": True, "command": sys.executable,
            "args": ["-I", str(self.probe), "{model}"], "use_stdin": True,
            "model": "GLOBAL", "task_models": {"structure": "STRUCT", "skill_distill": "SKILL", "classify": "CLASS"},
        })
        server = create_server(self.storage, port=0, plugins_dir=self.plugins,
                               connectors_dir=root / "connectors", extra_asset_dirs=[])
        self.base = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def request(self, route, body=None):
        status, _, data = http_json(self.base + "/api/" + route, method="POST" if body is not None else "GET",
                                    payload=body)
        self.assertEqual(status, 200, route)
        return data

    def command(self, *argv):
        # Pass the isolated config directly so the test never resolves the user's workspace.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = cli._run(cli.build_parser().parse_args(list(argv)), self.storage.config)
        self.assertEqual(status, 0)
        return out.getvalue()

    def expect_calls(self, *calls):
        expected = [[model, hashlib.sha256((ai_cli.ANTI_INJECTION_PREAMBLE + text).encode()).hexdigest()]
                    for model, text in calls]
        self.assertEqual([json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()], expected)
        self.log.write_text("", encoding="utf-8")

    def test_structure_platform_and_task_binding(self):
        for platform, template in [("web", ai_cli.DEFAULT_STRUCTURE_PROMPT), ("x", ai_cli.DEFAULT_X_STRUCTURE_PROMPT)]:
            with self.subTest(platform=platform):
                item, _ = self.storage.upsert_item(url=f"https://example.invalid/{platform}", title="Paper",
                                                   platform=platform, author="Example", raw_text="Fold the paper. " * 20)
                text, note = ai_engine._extract_raw_for_structure(item, self.storage)
                rendered = ai_cli.render_prompt_template(template, {
                    "title": "Paper", "platform": platform, "author": "Example", "raw_text": text,
                    "translation_instruction": ai_engine._FOREIGN_TRANSLATION_INSTRUCTION, "content_mode_note": note,
                })
                result = self.request(f"items/{item['id']}/structure", {"force": True, "auto_transcribe": False})
                self.assertIn("Fixture result", result["structured_md"])
                self.expect_calls(("STRUCT", rendered))

    def test_distill_batch_and_host_boundaries(self):
        original = self.request("product-doc")
        raw = "A" * 24000 + "END_OUTSIDE_LIMIT"
        item, _ = self.storage.upsert_item(url="https://example.invalid/guide", title="Guide", author="Sample",
                                           platform="web", raw_text=raw)
        iid = str(item["id"])
        key = "skill_distill"
        plugin_template = "PLUGIN {{content}}"
        override = "PERSONAL {{content}}"
        builtin = ai_cli.DEFAULT_SKILL_DISTILL_PROMPT
        variables = dict(title="Guide", author="Sample", platform="web", url=item["url"], content=raw[:24000])

        def rendered(template):
            return ai_cli.render_prompt_template(template, variables)

        def source_status():
            prompts = self.request("ai/prompts")["prompts"]
            return next(row["source_status"] for row in prompts if row["key"] == key)

        def single(template):
            self.request(f"items/{iid}/distill", {})
            self.expect_calls(("SKILL", rendered(template)))
            skill = self.storage.get_skill_by_item(item["id"])
            self.assertTrue(Path(skill["export_path"]).is_file())
            self.assertEqual(Path(skill["export_path"]).name, "SKILL.md")

        def batch(template):
            self.command("process", "--item-id", iid, "--pattern", key, "--provider", "auto")
            first = patterns.BUILTIN_PATTERNS[key].system_prompt + "\n\n---\n\n" + ai_engine._build_llm_context(item, "standard", raw)
            self.expect_calls(("GLOBAL", first), ("GLOBAL", rendered(template)))
            self.assertIn("Fixture result", self.storage.get_item(item["id"])["structured_md"])

        def host(web_template, local_template):
            args = dict(pattern=key, hydrate=False, transcribe=False)
            web = self.request(f"items/{iid}/prepare", args)
            self.assertEqual(web["prompt"], ai_engine.host_prompt_text(web_template, raw[:24000]))
            self.assertIn("{{content}}", web["prompt"])
            self.assertEqual(web["llm_calls_made"], 0)
            local = json.loads(self.command("prepare", iid, "--pattern", key, "--json", "--no-fetch", "--no-transcribe"))
            self.assertEqual(local["pattern"]["system_prompt"], local_template)
            self.assertEqual(local["source_text"], raw[:24000])
            for plugins, active in [(None, local_template), (self.plugins, web_template)]:
                server = MCPServer(Storage(self.storage.config, read_only=True), plugins_dir=plugins)
                got = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "prompts/get",
                                             "params": {"name": key, "arguments": {"text": raw}}})
                self.assertEqual(got["result"]["messages"][0]["content"]["text"],
                                 ai_engine.host_prompt_text(active, raw))
                prepared = server.handle_request({
                    "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": "prepare_for_host", "arguments": {**args, "item_id": item["id"]}},
                })
                payload = json.loads(prepared["result"]["content"][0]["text"])
                self.assertEqual(payload["pattern"]["system_prompt"], local_template)
                self.assertEqual(payload["source_text"], raw[:24000])
            self.expect_calls()

        self.assertEqual(source_status(), "builtin_default")
        single(builtin)
        folder = self.plugins / "synthetic"
        folder.mkdir()
        (folder / "plugin.json").write_text(json.dumps({
            "id": "synthetic", "name": "Synthetic", "protocol_version": 1, "capabilities": ["skill_distiller"],
            "prompts": [key], "prompt_files": {key: "sample.md"},
        }), encoding="utf-8")
        (folder / "sample.md").write_text(plugin_template, encoding="utf-8")
        self.assertEqual(source_status(), "plugin_default")
        single(plugin_template)
        self.command("distill", iid, "--provider", "auto")
        self.expect_calls(("SKILL", rendered(builtin)))
        batch(builtin)
        host(plugin_template, builtin)

        ai_cli.save_ai_prompt(self.storage, key, override)
        self.assertEqual(source_status(), "custom_shadows_plugin")
        single(override)
        self.command("distill", iid, "--provider", "auto")
        self.expect_calls(("SKILL", rendered(override)))
        batch(override)
        host(override, override)
        self.request(f"ai/prompts/{key}/reset", {})
        self.assertEqual(source_status(), "plugin_default")
        single(plugin_template)
        saved = self.request(f"items/{iid}/save-result", {"pattern": key, "content": "## Steps\nSynthetic guide", "export_skill": True})
        self.assertTrue(saved["skill"])
        self.assertTrue(list(self.storage.config.notes_dir.glob("*.md")))
        self.command("distill", iid, "--provider", "mock")
        self.command("process", "--item-id", iid, "--pattern", key, "--provider", "mock")
        self.expect_calls()
        self.assertEqual(self.request("product-doc"), original)
