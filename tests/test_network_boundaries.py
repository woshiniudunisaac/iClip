"""Network and credential protection tests. See README.md.

IO: Fake DNS, sockets and provider, loopback-only HTTP and isolated SQLite.
"""

import contextlib
import http.client
import io
import json
import os
import shutil
import subprocess
import ssl
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from favbrain import ingest, security, transcribe
from favbrain.ai_engine import process_item, save_host_analysis
from favbrain.config import AppConfig
from favbrain.providers import GeminiProvider
from favbrain.server import create_server
from favbrain.storage import Storage


def response_socket(wire: bytes):
    sock = mock.Mock()
    sock.makefile.return_value = io.BytesIO(wire)
    return sock


class NetworkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = Storage(AppConfig(self.root))

    def test_pinned_hops_keep_original_host_sni_and_certificate_verification(self):
        first = response_socket(b"HTTP/1.1 302 Found\r\nLocation: https://cdn.example.org:8443/f\r\nContent-Length: 0\r\n\r\n")
        second = response_socket(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        dns = mock.Mock(side_effect=[["93.184.216.34"], ["1.1.1.1"], ["127.0.0.1"]])
        with (mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://127.0.0.1:1", "NO_PROXY": ""}),
              mock.patch("socket.create_connection", side_effect=[first, second]) as dial,
              mock.patch.object(ssl.SSLContext, "wrap_socket", autospec=True, return_value=second) as wrap):
            res = security.safe_fetch_bytes("http://article.example.org/page", resolver=dns)
        self.assertEqual(res.body, b"ok")
        self.assertEqual(dns.call_args_list, [mock.call("article.example.org", 80), mock.call("cdn.example.org", 8443)])
        self.assertEqual([c.args[0] for c in dial.call_args_list], [("93.184.216.34", 80), ("1.1.1.1", 8443)])
        self.assertIn(b"Host: cdn.example.org:8443", second.sendall.call_args.args[0])
        self.assertEqual(wrap.call_args.kwargs["server_hostname"], "cdn.example.org")
        self.assertTrue(wrap.call_args.args[0].check_hostname)
        self.assertEqual(wrap.call_args.args[0].verify_mode, ssl.CERT_REQUIRED)

    def test_stream_uses_same_pinned_connection_and_rejects_unsafe_hop(self):
        dest = self.root / "out"
        with (mock.patch.object(security, "default_dns_resolver", side_effect=[["1.1.1.1"], ["127.0.0.1"]]) as dns,
              mock.patch("socket.create_connection", return_value=response_socket(
                  b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")) as dial):
            self.assertEqual(transcribe._stream_download_media("http://public.example.org/file", dest), 2)
        self.assertEqual(dns.call_count, 1)
        self.assertEqual(dial.call_args.args[0], ("1.1.1.1", 80))
        self.assertEqual(dest.read_bytes(), b"ok")
        with (mock.patch.object(security, "default_dns_resolver", return_value=["1.1.1.1"]),
              mock.patch("socket.create_connection", return_value=response_socket(
                  b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1/private\r\n\r\n")) as dial):
            with self.assertRaises(security.SSRFError):
                transcribe._stream_download_media("http://public.example.org/file", dest)
            self.assertEqual(dial.call_count, 1)
        with self.assertRaises(security.SSRFError):
            security.validate_public_url("http://127.0.0.1/", resolver=lambda *_: ["1.1.1.1"])

    def test_video_fallback_propagates_ssrf_before_insert(self):
        with (mock.patch.object(ingest, "validate_public_url"),
              mock.patch.object(ingest, "_extract_video_with_ytdlp", return_value={"available": False}),
              mock.patch.object(ingest, "safe_fetch_bytes", side_effect=security.SSRFError("rejected"))):
            for url in ("https://youtu.be/test", "https://www.bilibili.com/video/test"):
                with self.assertRaises(security.SSRFError):
                    ingest.ingest_url(self.db, url)
        self.assertEqual(self.db.count_items(), 0)

    def test_offline_importers_skip_unsafe_schemes_and_unsafe_covers(self):
        path = self.root / "data.json"
        records = [{"url": u, "text": "sample"} for u in ("javascript:alert(1)", "data:,x", "file:///x", "https://[")]
        path.write_text(json.dumps(records), encoding="utf-8")
        for importer in (ingest.import_x_json, ingest.import_douyin_json):
            self.assertEqual(importer(self.db, path)["total"], 0)
        self.assertEqual(ingest.import_github(self.db, from_json=path)["total"], 0)
        path.write_text(json.dumps([{"url": "https://example.org/ok", "cover": "data:,x"}]), encoding="utf-8")
        ingest.import_douyin_json(self.db, path)
        self.assertEqual(self.db.list_items()[0]["cover_url"], "")

    def test_provider_header_and_scrubbed_errors_across_paths(self):
        with mock.patch("urllib.request.urlopen") as send:
            send.return_value.__enter__.return_value.read.return_value = b'{"candidates":[{"content":{"parts":[{"text":"ok"}]}}]}'
            self.assertEqual(GeminiProvider("sample-value").generate("s", "u"), "ok")
            req = send.call_args.args[0]
            self.assertNotIn("sample-value", req.full_url)
            self.assertNotIn("?key=", req.full_url)
            self.assertEqual(req.get_header("X-goog-api-key"), "sample-value")
        item_id = self.db.upsert_item(url="local-note://a", title="Workflow", raw_text="guide " * 80)[0]["id"]
        message = "failed ?key=leakA&access_token=leakB Bearer leakC sk-leakD AIzaLeakE x-goog-api-key: leakF"
        for phase in ("analysis", "skill", "host"):
            with self.subTest(phase=phase), contextlib.ExitStack() as stack:
                if phase == "analysis":
                    provider = mock.Mock()
                    provider.generate.side_effect = RuntimeError(message)
                    with self.assertRaises(RuntimeError):
                        process_item(self.db, item_id, provider=provider)
                elif phase == "skill":
                    stack.enter_context(mock.patch("favbrain.ai_engine.distill_skill", side_effect=RuntimeError(message)))
                    result = process_item(self.db, item_id, provider_name="mock", pattern="skill_distill")
                    self.assertNotIn("leak", result["error"].lower())
                else:
                    stack.enter_context(mock.patch.object(self.db, "save_analysis_markdown", side_effect=OSError(message)))
                    with self.assertRaises(OSError):
                        save_host_analysis(self.db, item_id, "# result", export_skill=False)
                row = self.db.get_item(item_id)
                for field in ("last_error", "source_meta_json"):
                    self.assertNotIn("leak", row[field].lower())
                    self.assertIn("failed", row[field])


class LocalServerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.db = Storage(AppConfig(Path(tmp.name)))
        server = create_server(self.db, port=0, provider_name="mock")
        self.port = server.server_port
        self.host = f"127.0.0.1:{self.port}"
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def request(self, method, path, body=None, *, hosts=None, origin=None, mime="application/json"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        with contextlib.closing(conn):
            conn.putrequest(method, path, skip_host=True)
            for host in ([self.host] if hosts is None else hosts):
                conn.putheader("Host", host)
            if origin is not None:
                conn.putheader("Origin", origin)
            data = json.dumps(body).encode() if body is not None else b""
            conn.putheader("Content-Length", str(len(data)))
            conn.putheader("Content-Type", mime)
            conn.endheaders(data)
            resp = conn.getresponse()
            payload = resp.read()
            return resp.status, json.loads(payload) if payload and "json" in resp.getheader("Content-Type", "") else payload

    def test_folder_note_tags_and_creator_roundtrip(self):
        for idx in range(2):
            self.db.upsert_item(url=f"https://example.org/{idx}", author="Lin", raw_text="Original")
        self.assertEqual(self.request("GET", "/api/folders")[1]["folders"], [])
        _, res = self.request("POST", "/api/folders", {"name": "设计"})
        folder_id = res["folder"]["id"]
        fields = {"personal_note": "私人想法", "folder_name": "设计", "is_read": True, "tags": ["ux", "UX", "设计"]}
        status, res = self.request("PATCH", "/api/items/1", fields)
        self.assertEqual(status, 200)
        row = res["item"]
        self.assertEqual((row["folder_locked"], row["folder_id"], row["tags"]), (1, folder_id, ["ux", "设计"]))
        self.assertEqual(self.db.count_items(query="想法"), 1)
        self.assertEqual(self.db.count_items(query="设计"), 1)
        self.assertEqual(self.db.count_items(query="UX"), 1)
        self.assertEqual(self.request("GET", "/api/items?author=Lin")[1]["total"], 2)
        author = self.request("GET", "/api/creators")[1]["creators"][0]
        self.assertEqual((author["author"], author["item_count"], author["unread_count"]), ("Lin", 2, 1))
        self.assertTrue(author["latest_at"])
        self.assertEqual(self.request("PATCH", f"/api/folders/{folder_id}", {"name": "产品"})[0], 200)
        self.assertEqual(self.db.get_item(1)["folder_name"], "产品")
        saved = save_host_analysis(self.db, 1, "# Breakdown", pattern="fact_check", always_export=True)
        self.assertEqual(self.db.get_item(1)["raw_text"], "Original")
        self.assertNotIn("私人想法", Path(saved["archive_note_path"]).read_text("utf-8"))
        self.assertEqual(self.request("DELETE", "/api/folders", {"id": folder_id})[0], 200)
        current = Storage(self.db.config).get_item(1)
        self.assertEqual((current["personal_note"], current["folder_name"]), ("私人想法", ""))
        self.assertIsNone(current["folder_id"])
        self.assertEqual(current["fact_check_md"], "# Breakdown")

    def test_restore_and_confirmed_purge(self):
        self.db.upsert_item(url="https://example.org/a", author="Book", raw_text="article")
        saved = save_host_analysis(self.db, 1, "# Guide", pattern="skill_distill", always_export=True)
        self.db.save_transcript(1, "transcript")
        self.db.update_item_user_fields(1, personal_note="personal")
        other = self.db.config.notes_dir / "1-unrelated.md"
        other.write_text("keep", encoding="utf-8")
        self.assertEqual(self.request("DELETE", "/api/items/1")[0], 200)
        self.assertEqual(self.db.get_overview()["total_items"], 0)
        self.assertEqual(self.db.get_queue_summary()["counts"]["total"], 0)
        self.assertFalse(self.db.list_creators())
        self.assertFalse(self.db.list_skills())
        self.assertEqual(self.request("GET", "/api/items?deleted=1")[1]["total"], 1)
        self.assertEqual(self.request("PATCH", "/api/items/1", {"deleted": False})[0], 200)
        self.assertEqual(self.db.get_item(1)["personal_note"], "personal")
        self.assertEqual(self.db.count_skills(), 1)
        self.assertEqual(self.request("PATCH", "/api/items/1", {"deleted": True})[0], 200)
        self.assertEqual(self.request("DELETE", "/api/trash")[0], 400)
        self.assertEqual(self.request("DELETE", "/api/trash", {"confirm": True})[1], {"purged": 1})
        self.assertIsNone(self.db.get_item(1))
        self.assertEqual(self.db.count_skills(), 0)
        self.assertTrue(other.exists())
        for path in (saved["skill"]["export_path"], saved["archive_note_path"],
                     self.db.config.notes_dir / "personal/1.md", self.db.config.transcripts_dir / "1.md.gz"):
            self.assertFalse(Path(path).exists())

    def test_offline_upload_and_management_guards(self):
        for method, path in [("GET", "/api/creators"), ("POST", "/api/import"), ("PATCH", "/api/items/1"),
                             ("DELETE", "/api/folders"), ("DELETE", "/api/trash")]:
            self.assertEqual(self.request(method, path, origin="https://example.org")[0], 403)
            self.assertEqual(self.request(method, path, hosts=["other.example"])[0], 403)
        self.assertEqual(self.request("POST", "/api/import", {"format": "pocket", "path": "file.csv"})[0], 400)
        body = {"format": "pocket", "content": "url,title\nhttps://example.org/a,One"}
        self.assertEqual(self.request("POST", "/api/import", body)[1]["added"], 1)
        for bad in ({"deleted": "false"}, {"folder_id": True}, {"tags": [1]}, {"raw_text": "replace"}):
            self.assertEqual(self.request("PATCH", "/api/items/1", bad)[0], 400)
        with mock.patch("favbrain.storage._write_bytes", side_effect=OSError("disk full")):
            self.assertEqual(self.request("PATCH", "/api/items/1", {"personal_note": "test"})[0], 500)
        self.assertEqual(self.db.get_item(1)["personal_note"], "")

    def test_all_methods_enforce_a_single_loopback_host(self):
        for method in ("GET", "HEAD", "POST", "PATCH", "DELETE", "OPTIONS"):
            for hosts in ([], ["untrusted.example"], [self.host, "localhost"], ["localhost:1"], ["127.0.0.1.evil"]):
                with self.subTest(method=method, hosts=hosts):
                    self.assertEqual(self.request(method, "/api/items", hosts=hosts)[0], 403)
        for host in ("127.0.0.1", "localhost", "[::1]"):
            self.assertEqual(self.request("GET", "/api/items", hosts=[f"{host}:{self.port}"])[0], 200)
        self.assertEqual(self.request("HEAD", "/api/items"), (200, b""))


    def test_http_host_roundtrip_and_cross_origin_defenses(self):
        item = self.db.upsert_item(url="local-note://draft", title="Draft", raw_text="Review all claims.")[0]
        base = f"/api/items/{item['id']}"
        origin = "http://" + self.host
        params = {"content": "# Analysis\n\nVerified.", "pattern": "fact_check"}
        for op in ("prepare", "save-result"):
            path = base + "/" + op
            for bad in ("null", "https://example.org", origin + ".evil", "http://localhost:1", "http://127.0.0.1:1"):
                self.assertEqual(self.request("POST", path, params, origin=bad)[0], 403)
            self.assertEqual(self.request("POST", path, params, hosts=["rebinding.example"])[0], 403)
            self.assertEqual(self.request("POST", path, params, mime="text/plain")[0], 415)
            self.assertEqual(self.request("GET", path)[0], 404)
        self.assertEqual(self.db.get_item(item["id"])["structured_md"], "")
        with mock.patch("favbrain.ai_engine.resolve_provider", side_effect=AssertionError("No model calls")):
            status, prep = self.request("POST", base + "/prepare", {"pattern": "fact_check"}, origin=origin)
            self.assertEqual(status, 200)
            self.assertEqual(prep["llm_calls_made"], 0)
            self.assertIn("Review all claims.", prep["prompt"])
            self.assertIn("Trust Verdict", prep["prompt"])
            for args in ({"content": []}, {"content": " "}, {**params, "force": True},
                         {**params, "export_dir": "outside"}, {**params, "export_skill": "false"}):
                self.assertEqual(self.request("POST", base + "/save-result", args, origin=origin)[0], 400)
            status, saved = self.request("POST", base + "/save-result", params, origin=origin)
            self.assertEqual(status, 200)
            self.assertEqual(saved["item"]["fact_check_md"], params["content"])
            self.assertEqual(saved["provider"], "host_ai")
            self.assertTrue(Path(saved["skill"]["export_path"]).is_file())
            self.assertTrue(Path(saved["archive_note_path"]).is_file())
        self.db.claim_item_for_processing(item["id"], allow_any_status=True)
        self.assertEqual(self.request("POST", base + "/save-result", params, origin=origin)[0], 409)

    def test_bookmarklet_get_never_adds_and_only_local_confirmation_can_write(self):
        url = "https://example.org/note"
        body = {"url": url, "queue": True}
        with mock.patch("favbrain.ingest.validate_public_url") as check:
            status, html = self.request("GET", "/?clip=https%3A%2F%2Fexample.org%2Fnote")
            self.assertEqual(status, 200)
            self.assertIn(b'id="bookmarklet"', html)
            self.assertIn(b'id="clip-dialog"', html)
            self.assertEqual(self.request("GET", "/api/items?url=https://example.org/note")[0], 200)
            self.assertEqual(self.request("POST", "/api/items", body, origin="https://example.org")[0], 403)
            self.assertEqual(self.request("POST", "/api/items", body, mime="application/x-www-form-urlencoded")[0], 415)
            self.assertEqual(self.db.count_items(), 0)
            check.assert_not_called()
            self.assertEqual(self.request("POST", "/api/items", body, origin="http://" + self.host)[0], 201)
            self.assertEqual(self.db.count_items(), 1)
            check.assert_called_once_with(url)

    @unittest.skipUnless(shutil.which("node"), "Node required for the browser event harness")
    def test_bookmarklet_script_only_submits_on_explicit_confirmation(self):
        # Run the shipped event wiring with a minimal DOM. Opening or cancelling must not
        # submit a request, even for a fragment supplied by an untrusted referrer.
        program = r"""
const assert = require("node:assert/strict"), vm = require("node:vm"), fs = require("node:fs");
const src = fs.readFileSync(process.argv[1], "utf8");
const init = src.slice(src.indexOf("function setupBookmarklet()"), src.indexOf("function setupHostBridge()"));
function openFragment(hash) {
  const elements = {};
  const $ = id => elements[id] ||= {};
  let writes = 0;
  $("queue-url-btn").click = () => writes++;
  const modal = $("clip-dialog");
  modal.showModal = () => modal.open = true;
  modal.close = () => modal.open = false;
  const window = { location: { origin:"http://127.0.0.1:8888", hash, pathname:"/", search:"" },
                   history: { replaceState: () => {} } };
  vm.runInNewContext(init + "\nsetupBookmarklet();", { $, window, URL, URLSearchParams, t:x=>x, showToast:()=>{} });
  assert.equal(writes, 0);
  return { $, modal, writes:()=>writes };
}
const link = openFragment("").$("bookmarklet").href;
assert(link.startsWith("javascript:"));
let destination;
const location = { href: "https://example.org/page?a=1&b=2#private" };
vm.runInNewContext(decodeURIComponent(link.slice(11)), { location, URL, window: { open: u=>destination=u } });
assert.equal(new URL(destination).origin, "http://127.0.0.1:8888");
assert.equal(new URL(destination).search, "");
const hash = new URL(destination).hash;
const cancel = openFragment(hash);
assert(cancel.modal.open);
cancel.$("clip-cancel").onclick();
assert.equal(cancel.writes(), 0);
const confirm = openFragment(hash);
confirm.$("clip-confirm").onclick();
assert.equal(confirm.writes(), 1);
assert.equal(confirm.$("add-url-input").value, "https://example.org/page?a=1&b=2");
assert(!openFragment("#clip=javascript%3Aalert(1)").modal.open);
"""
        script = Path(__file__).resolve().parents[1] / "favbrain" / "web" / "app.js"
        proc = subprocess.run([shutil.which("node"), "-e", program, str(script)], capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors="replace"))
