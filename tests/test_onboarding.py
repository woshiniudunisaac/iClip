"""Offline first-run tests for the public CLI and MCP.

IO: Temporary vaults, stdio and simulated server startup.
Docs: README.md.
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from favbrain.cli import main
from favbrain.config import AppConfig
from favbrain.mcp_server import MCPServer
from favbrain.patterns import BUILTIN_PATTERNS
from favbrain.security import FetchResult
from favbrain.storage import Storage


class OnboardingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "demo path"
        self.config = AppConfig(self.root)

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["--data-dir", str(self.root), *args]), 0)
        return out.getvalue()

    def test_try_bilingual_no_open_and_serve_actual_port(self):
        with (mock.patch("favbrain.cli.create_server") as create, mock.patch("webbrowser.open") as launch):
            create.return_value.server_address = ("127.0.0.1", 9123)
            self.cli("try", "--no-open", "--port", "0")
            launch.assert_not_called()
            create.return_value.serve_forever.assert_called_once()
            create.return_value.server_close.assert_called_once()
            db = create.call_args.args[0]
            self.assertFalse(self.config.db_path.exists())
            self.assertEqual(db.count_items(), 6)
            self.assertGreater(db.count_items(query="小红书"), 0)
            self.assertGreater(db.count_items(query="Hygiene"), 0)
            db.update_item_user_fields(1, is_read=True)
            self.cli("try")
            launch.assert_called_once_with("http://127.0.0.1:9123")
            self.assertTrue(db.get_item(1)["is_read"])
            self.cli("serve", "--open", "--port", "0")
            self.assertEqual(launch.call_count, 2)
            self.assertEqual(Storage(self.config).count_items(), 0)
            self.cli("serve")
            self.assertEqual(launch.call_count, 2)

    def test_doctor_json_and_repair_commands_do_not_seed_db(self):
        with mock.patch("shutil.which", return_value=None):
            for system, tool in (("Windows", "winget"), ("Darwin", "brew"), ("Linux", "ffmpeg")):
                with mock.patch("platform.system", return_value=system):
                    report = json.loads(self.cli("doctor", "--json"))
                    self.assertTrue(report["database"]["writable"])
                    self.assertTrue(report["database"]["readable"])
                    self.assertEqual(report["port"]["number"], 8765)
                    self.assertIn("available", report["port"])
                    self.assertIn("stdio", report)
                    self.assertIn("version", report["python"])
                    for name in ("yt-dlp", "ffmpeg", "ffprobe", "mlx-whisper", "faster-whisper"):
                        self.assertIn(name, report["tools"])
                    self.assertIn(tool, self.cli("doctor"))
        self.assertFalse(self.config.db_path.exists())
        Storage(self.config)
        report = json.loads(self.cli("doctor", "--json"))
        self.assertTrue(report["database"]["writable"])
        self.assertTrue(report["database"]["readable"])

    def test_mcp_config_paths_and_codex_toml(self):
        shim = r"C:\Program Files\Tools\favbrain.exe"
        with mock.patch("shutil.which", return_value=shim):
            for client in ("claude", "cursor", "workbuddy", "codex"):
                raw = self.cli("mcp-config", "--client", client, "--allow-write")
                self.assertIn(r"C:\\Program Files", raw)
                key = "mcp_servers" if client == "codex" else "mcpServers"
                spec = json.loads(raw)[key]["clipbrain"]
                self.assertEqual(spec["command"], shim)
                self.assertEqual(spec["args"][-2:], ["mcp", "--allow-write"])
                self.assertIn(str(self.root.resolve()), spec["args"])
            native = self.cli("mcp-config", "--client", "codex", "--toml", "--allow-write")
            self.assertEqual(tomllib.loads(native)["mcp_servers"]["clipbrain"], spec)
        with mock.patch("shutil.which", return_value=None):
            config = json.loads(self.cli("mcp-config", "--client", "claude"))["mcpServers"]["clipbrain"]
        self.assertTrue(os.path.isabs(config["command"]))
        self.assertEqual(config["args"][:2], ["-m", "favbrain"])
        self.assertNotIn("--allow-write", config["args"])
        self.assertFalse(self.config.db_path.exists())
        # Run the generated source-checkout command from a different working directory.
        cold = subprocess.run(
            [config["command"], *config["args"]], cwd=self.root.parent,
            input='{"jsonrpc":"2.0","id":1,"method":"ping"}\n', env={**os.environ, **config.get("env", {})},
            capture_output=True, text=True, encoding="utf-8", timeout=10, check=True,
        )
        self.assertEqual(json.loads(cold.stdout)["result"], {})

    def test_cold_stdio_starts_read_only_then_host_write_roundtrip(self):
        def exchange(allow_write, messages):
            cmd = [sys.executable, "-m", "favbrain", "--data-dir", str(self.root), "mcp"]
            if allow_write:
                cmd.append("--allow-write")
            data = "".join(json.dumps({"id": i, "jsonrpc": "2.0", "method": m, "params": p}) + "\n"
                           for i, (m, p) in enumerate(messages))
            finished = subprocess.run(cmd, text=True, encoding="utf-8", input=data, capture_output=True, timeout=15)
            self.assertEqual(finished.returncode, 0, finished.stderr)
            return [json.loads(line)["result"] for line in finished.stdout.splitlines()]

        def call(name, **args):
            return ("tools/call", {"name": name, "arguments": args})

        add = call("add_stash", text="\ufeff从小红书整理干货\r\n核对来源", title="Notes", tags=["Audit", "audit"])
        init, ro, denied = exchange(False, [("initialize", {}), ("tools/list", {}), add])
        self.assertEqual(set(init["capabilities"]), {"tools", "prompts", "resources"})
        self.assertTrue(self.config.db_path.exists())
        self.assertTrue(denied["isError"])
        self.assertEqual(len(ro["tools"]), 15)
        self.assertNotIn("add_stash", [t["name"] for t in ro["tools"]])
        self.assertEqual(Storage(self.config).count_items(), 0)
        tools, saved, prep, result = exchange(True, [
            ("tools/list", {}), add, call("prepare_for_host", item_id=1, pattern="skill_distill"),
            call("save_host_analysis", item_id=1, pattern="skill_distill", content="## Steps\n\nCheck sources."),
        ])
        self.assertIn("add_stash", [t["name"] for t in tools["tools"]])
        for tool in tools["tools"]:
            self.assertFalse({"oneOf", "anyOf", "allOf"} & tool["inputSchema"].keys())
        capture, payload, final = [json.loads(x["content"][0]["text"]) for x in (saved, prep, result)]
        self.assertEqual(capture["item_id"], 1)
        self.assertEqual(payload["source_text"], "从小红书整理干货\n核对来源")
        self.assertEqual(payload["llm_calls_made"], 0)
        self.assertEqual(final["item"]["status"], "ready")
        self.assertEqual(final["tags"], ["Audit"])
        self.assertTrue(Path(final["skill"]["export_path"]).is_file())
        self.assertIn("Audit", Path(final["archive_note_path"]).read_text(encoding="utf-8"))

    def test_mcp_url_capture_and_invalid_inputs(self):
        db = Storage(self.config)
        server = MCPServer(db)
        def call(args):
            return server.handle_request({"id": 1, "method": "tools/call",
                                          "params": {"name": "add_stash", "arguments": args}})["result"]
        for args in ([], {}, {"text": " "}, {"url": "file:///x"}, {"text": "t", "url": "https://e.org"},
                     {"text": "t", "tags": [False]}, {"text": "t", "no_transcribe": "false"}, {"text": "t", "path": "file"}):
            self.assertTrue(call(args)["isError"])
        self.assertEqual(db.count_items(), 0)
        url = "https://example.org/audio"
        page = FetchResult(url, url, 200, "text/html", b'<meta property="og:audio" content="https://example.org/mp3"><p>Example</p>')
        with (mock.patch("favbrain.ingest.validate_public_url"),
              mock.patch("favbrain.ingest.safe_fetch_bytes", return_value=page),
              mock.patch("favbrain.ingest.transcribe_media_to_archive") as asr):
            saved = call({"url": url, "title": "Episode", "tags": ["podcast"], "no_transcribe": True})
            asr.assert_not_called()
        item = db.get_item(json.loads(saved["content"][0]["text"])["item_id"])
        self.assertEqual(item["title"], "Episode")
        self.assertEqual(json.loads(item["source_meta_json"])["tags"], ["podcast"])

    def test_readonly_prompts_and_skill_resources(self):
        db = Storage(self.config)
        skill = db.save_skill(item_id=None, slug="guide", name="Guide", description="Test", markdown="# Guide")
        server = MCPServer(Storage(self.config, read_only=True))
        def rpc(method, **params):
            return server.handle_request({"id": 1, "method": method, "params": params})
        prompts = rpc("prompts/list")["result"]["prompts"]
        self.assertEqual({p["name"] for p in prompts}, set(BUILTIN_PATTERNS))
        for p in prompts:
            res = rpc("prompts/get", name=p["name"], arguments={"text": "Example input"})
            self.assertIn("Example input", res["result"]["messages"][0]["content"]["text"])
        self.assertEqual(rpc("prompts/get", name="../x")["error"]["code"], -32602)
        resource = rpc("resources/list")["result"]["resources"][0]
        self.assertEqual(resource["uri"], "clipbrain://skills/guide")
        actual = rpc("resources/read", uri=resource["uri"])["result"]["contents"][0]
        self.assertEqual(actual["text"], skill["markdown"])
        self.assertEqual(actual["mimeType"], "text/markdown")
        for uri in ("file:///x", "favbrain://skills/../x", "favbrain://skills/%2F", "favbrain://skills/absent"):
            self.assertIn("error", rpc("resources/read", uri=uri))
        self.assertIsNone(server.handle_request({"method": "ping"}))


    def test_mcp_framing_limits_and_typed_ids(self):
        server = MCPServer(Storage(self.config))
        def framed(headers, body):
            out = io.BytesIO()
            server.serve_stdio(io.BytesIO(headers + b"\r\n\r\n" + body), out)
            prefix, data = out.getvalue().split(b"\r\n\r\n")
            self.assertEqual(int(prefix.split(b":")[1]), len(data))
            return json.loads(data)
        msg = b'{"id":1,"method":"ping"}'
        headers = b"Content-Type: application/json\r\nContent-Length: " + str(len(msg)).encode()
        self.assertEqual(framed(headers, msg)["result"], {})
        for size in (b"-1", b"bad", b"8388609", b"0"):
            self.assertEqual(framed(b"Content-Length: " + size, b"")["error"]["code"], -32700)
        for args in ({}, {"item_id": True}, {"item_id": 1.2}, "text"):
            res = server.handle_request({"method": "tools/call", "id": 1,
                                         "params": {"name": "get_stash_detail", "arguments": args}})
            self.assertTrue(res["result"]["isError"])

    def test_doctor_unusable_db_and_busy_port(self):
        self.root.mkdir()
        self.config.db_path.mkdir()
        with mock.patch("favbrain.onboarding.socket.socket") as socket:
            socket.return_value.__enter__.return_value.bind.side_effect = OSError("busy")
            report = json.loads(self.cli("doctor", "--json"))
        self.assertFalse(report["database"]["writable"])
        self.assertFalse(report["port"]["available"])
        self.assertIn("clipbrain serve --port 8766", report["fixes"])
