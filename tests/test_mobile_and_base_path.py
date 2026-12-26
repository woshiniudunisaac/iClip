"""Tests for reverse-proxy base-path, X-Forwarded-Prefix, --no-auto-sync bridge mode, and 390px mobile UI.

Domain: Server Routing, CLI Flags, Bridge Mode, and Mobile Responsive Contracts
IO: Isolated temporary SQLite libraries, loopback HTTP server, and optional Node VM harness; zero external network.
Docs: README.md.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from favbrain import cli
from favbrain.config import AppConfig, normalize_base_path
from favbrain.server import WEB_DIR, create_server
from favbrain.storage import Storage

ROOT = Path(__file__).resolve().parents[1]


def _minimal_jpeg() -> bytes:
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"


class BasePathValidationTests(unittest.TestCase):
    def test_valid_base_paths(self) -> None:
        self.assertEqual(normalize_base_path(None), "")
        self.assertEqual(normalize_base_path(""), "")
        self.assertEqual(normalize_base_path("/"), "")
        self.assertEqual(normalize_base_path("   "), "")
        self.assertEqual(normalize_base_path("/iclip"), "/iclip")
        self.assertEqual(normalize_base_path("/iclip/"), "/iclip")
        self.assertEqual(normalize_base_path("/tools/iclip/"), "/tools/iclip")
        self.assertEqual(normalize_base_path("/v1.2_beta-3/app"), "/v1.2_beta-3/app")

    def test_invalid_base_paths_rejected(self) -> None:
        bad_values = [
            "/../evil",
            "/iclip/../secret",
            "/iclip/a..b",
            "/.",
            "http://evil",
            "https://evil.example/iclip",
            "iclip",
            "//evil",
            "/iclip//",
            "/iclip//sub",
            "/iclip?foo=1",
            "/iclip#frag",
            "/iclip<script>",
            "/iclip\"x",
            "/iclip\r\nX-Inject: 1",
            "/iclip\\sub",
            "/" + "a" * 65,
            "/bad space",
        ]
        for bad in bad_values:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    normalize_base_path(bad)


class ServeCliOptionsTests(unittest.TestCase):
    def test_cli_serve_base_path_and_no_auto_sync_flags(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            fake_server = mock.MagicMock()
            fake_server.server_address = ("127.0.0.1", 18765)
            fake_server.sync_stop_clean = True
            fake_server.serve_forever.side_effect = KeyboardInterrupt

            with mock.patch("favbrain.cli.create_server", return_value=fake_server) as create_mock:
                rc = cli.main(
                    [
                        "--data-dir",
                        tmp,
                        "serve",
                        "--port",
                        "0",
                        "--base-path",
                        "/iclip/",
                        "--no-auto-sync",
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertEqual(create_mock.call_count, 1)
            kwargs = create_mock.call_args.kwargs
            self.assertEqual(kwargs["base_path"], "/iclip")
            self.assertFalse(kwargs["start_sync_scheduler"])

    def test_cli_serve_env_base_path_precedence(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            fake_server = mock.MagicMock()
            fake_server.server_address = ("127.0.0.1", 18765)
            fake_server.sync_stop_clean = True
            fake_server.serve_forever.side_effect = KeyboardInterrupt

            env = {"CLIPBRAIN_BASE_PATH": "/from-clip", "FAVBRAIN_BASE_PATH": "/from-fav"}
            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch("favbrain.cli.create_server", return_value=fake_server) as create_mock:
                rc = cli.main(["--data-dir", tmp, "serve", "--port", "0"])
            self.assertEqual(rc, 0)
            self.assertEqual(create_mock.call_args.kwargs["base_path"], "/from-clip")
            self.assertTrue(create_mock.call_args.kwargs["start_sync_scheduler"])

            env_fav_only = {"CLIPBRAIN_BASE_PATH": "", "FAVBRAIN_BASE_PATH": "/from-fav/"}
            with mock.patch.dict(os.environ, env_fav_only, clear=False), \
                 mock.patch("favbrain.cli.create_server", return_value=fake_server) as create_mock:
                rc = cli.main(["--data-dir", tmp, "serve", "--port", "0"])
            self.assertEqual(rc, 0)
            self.assertEqual(create_mock.call_args.kwargs["base_path"], "/from-fav")

    def test_cli_serve_rejects_invalid_base_path(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            with mock.patch("favbrain.cli.create_server") as create_mock:
                rc = cli.main(["--data-dir", tmp, "serve", "--base-path", "/../evil"])
            self.assertNotEqual(rc, 0)
            create_mock.assert_not_called()


class BasePathAndBridgeServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name) / "library"
        self.storage = Storage(AppConfig(data_dir=self.data_dir))
        self.item, _ = self.storage.upsert_item(
            url="https://example.org/video-1",
            title="Test Video With Keyframe",
            raw_text="Useful prompt template:\n\nYou are an expert editor. Rewrite the draft clearly.",
        )
        # Seed a local keyframe and cached cover image
        kf_dir = self.data_dir / "archive" / "keyframes" / str(self.item["id"])
        kf_dir.mkdir(parents=True, exist_ok=True)
        (kf_dir / "frame_01.jpg").write_bytes(_minimal_jpeg())
        covers_dir = self.data_dir / "archive" / "covers"
        covers_dir.mkdir(parents=True, exist_ok=True)
        (covers_dir / f"{self.item['id']}.jpg").write_bytes(_minimal_jpeg())
        with self.storage.connect() as conn:
            conn.execute(
                "UPDATE items SET cover_url = ? WHERE id = ?",
                ("https://cdn.example.org/cover.jpg", self.item["id"]),
            )
            conn.commit()

    def _start_server(self, *, base_path: str = "", start_sync_scheduler: bool = False):
        srv = create_server(
            self.storage,
            host="127.0.0.1",
            port=0,
            provider_name="mock",
            base_path=base_path,
            start_sync_scheduler=start_sync_scheduler,
        )
        thread = threading.Thread(target=srv.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3.0)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv

    def _req(
        self,
        port: int,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        headers: dict[str, str] | list[tuple[str, str]] | None = None,
        host: str | None = None,
        content_type: str = "application/json",
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        with contextlib.closing(conn):
            conn.putrequest(method, path, skip_host=True)
            conn.putheader("Host", host if host is not None else f"127.0.0.1:{port}")
            if headers:
                pairs = headers.items() if isinstance(headers, dict) else headers
                for k, v in pairs:
                    conn.putheader(k, v)
            data = json.dumps(body).encode("utf-8") if body is not None else b""
            conn.putheader("Content-Length", str(len(data)))
            if body is not None or method in ("POST", "PATCH"):
                conn.putheader("Content-Type", content_type)
            conn.endheaders(data)
            resp = conn.getresponse()
            raw = resp.read()
            resp_hdrs = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_hdrs, raw

    def test_explicit_base_path_html_static_api_and_security(self) -> None:
        srv = self._start_server(base_path="/iclip", start_sync_scheduler=False)
        port = srv.server_port
        self.assertEqual(srv.base_path, "/iclip")
        self.assertFalse(srv.auto_sync_enabled)
        # Bridge mode: scheduler thread must NOT start
        self.assertIsNone(srv.sync_engine._scheduler_thread)  # noqa: SLF001

        # 1. /iclip without trailing slash redirects to /iclip/ preserving query
        st, hdrs, _ = self._req(port, "GET", "/iclip?lang=zh")
        self.assertEqual(st, 302)
        self.assertEqual(hdrs.get("location"), "/iclip/?lang=zh")

        # 2. /iclip/ injects meta & prefixed asset paths + keeps strict CSP + iPhone meta tags
        st, hdrs, raw = self._req(port, "GET", "/iclip/")
        self.assertEqual(st, 200)
        html = raw.decode("utf-8")
        self.assertIn('<meta name="iclip-base-path" content="/iclip">', html)
        self.assertIn('href="/iclip/static/styles.css"', html)
        self.assertIn('src="/iclip/static/app.js"', html)
        self.assertIn('<meta name="apple-mobile-web-app-capable" content="yes">', html)
        self.assertIn('<meta name="apple-mobile-web-app-status-bar-style" content="default">', html)
        self.assertIn('<meta name="apple-mobile-web-app-title" content="iClip">', html)
        self.assertIn("default-src 'self'", hdrs.get("content-security-policy", ""))
        self.assertEqual(hdrs.get("x-frame-options"), "DENY")

        # 3. Static files under /iclip/static/
        st_css, _, raw_css = self._req(port, "GET", "/iclip/static/styles.css")
        self.assertEqual(st_css, 200)
        self.assertIn(b"--pane-vars-ready", raw_css)
        st_js, _, raw_js = self._req(port, "GET", "/iclip/static/app.js")
        self.assertEqual(st_js, 200)
        self.assertIn(b"withBasePath", raw_js)

        # 4. Both prefixed (/iclip/api/...) and stripped (/api/...) routes work
        for ep in (
            "/iclip/api/bootstrap",
            "/api/bootstrap",
            "/iclip/api/items",
            "/api/items",
            f"/iclip/api/items/{self.item['id']}",
            "/iclip/api/layers/head",
            "/iclip/api/actions",
        ):
            st, _, raw = self._req(port, "GET", ep)
            self.assertEqual(st, 200, f"GET {ep} failed: {raw!r}")
            payload = json.loads(raw.decode("utf-8"))
            self.assertIsInstance(payload, dict)
            if ep.endswith("/bootstrap"):
                self.assertEqual(payload["base_path"], "/iclip")
                self.assertFalse(payload["auto_sync_enabled"])

        # 5. Keyframes & cover images work under both prefixed and stripped paths
        for asset_ep in (
            f"/iclip/api/assets/keyframes/{self.item['id']}/frame_01.jpg",
            f"/api/assets/keyframes/{self.item['id']}/frame_01.jpg",
            f"/iclip/api/items/{self.item['id']}/cover",
            f"/api/items/{self.item['id']}/cover",
        ):
            st, hdrs, raw = self._req(port, "GET", asset_ep)
            self.assertEqual(st, 200, f"GET {asset_ep} failed")
            self.assertEqual(hdrs.get("content-type"), "image/jpeg")
            self.assertTrue(raw.startswith(b"\xff\xd8\xff"))

        # 6. Write APIs (personal note + AI chat) work normally in --no-auto-sync bridge mode
        origin_hdr = {"Origin": f"http://127.0.0.1:{port}"}
        st, _, raw = self._req(
            port,
            "PATCH",
            f"/iclip/api/items/{self.item['id']}",
            {"personal_note": "Mobile bridge note saved"},
            headers=origin_hdr,
        )
        self.assertEqual(st, 200, raw)
        self.assertEqual(json.loads(raw)["item"]["personal_note"], "Mobile bridge note saved")

        st, _, raw = self._req(
            port,
            "POST",
            f"/iclip/api/items/{self.item['id']}/chats",
            {"title": "Mobile Chat"},
            headers=origin_hdr,
        )
        self.assertEqual(st, 201, raw)
        sid = json.loads(raw)["session"]["id"]

        st, _, raw = self._req(
            port,
            "POST",
            f"/iclip/api/items/{self.item['id']}/chats/send",
            {"session_id": sid, "message": "Summarize key points"},
            headers=origin_hdr,
        )
        self.assertEqual(st, 200, raw)
        self.assertIn("session", json.loads(raw))

        # 7. Non-matching prefix (/iclip2/...) is NOT falsely stripped
        st, _, _ = self._req(port, "GET", "/iclip2/api/items")
        self.assertEqual(st, 404)

        # 8. Explicit --base-path takes precedence over valid X-Forwarded-Prefix
        st, _, raw = self._req(port, "GET", "/iclip/", headers={"X-Forwarded-Prefix": "/other"})
        self.assertEqual(st, 200)
        self.assertIn('<meta name="iclip-base-path" content="/iclip">', raw.decode("utf-8"))

        # 9. Security boundaries remain strictly enforced under prefixed routes
        st, _, _ = self._req(port, "GET", "/iclip/api/items", host="evil.example.com")
        self.assertEqual(st, 403)
        st, _, _ = self._req(
            port,
            "PATCH",
            f"/iclip/api/items/{self.item['id']}",
            {"personal_note": "blocked"},
            headers={"Origin": "https://evil.example.com"},
        )
        self.assertEqual(st, 403)
        st, _, _ = self._req(
            port,
            "POST",
            f"/iclip/api/items/{self.item['id']}/chats",
            {"title": "bad mime"},
            headers=origin_hdr,
            content_type="text/plain",
        )
        self.assertEqual(st, 415)

    def test_forwarded_prefix_on_root_server_and_invalid_prefix_rejected(self) -> None:
        srv = self._start_server(base_path="", start_sync_scheduler=False)
        port = srv.server_port

        # Root without header remains 100% backward compatible
        st, _, raw = self._req(port, "GET", "/")
        self.assertEqual(st, 200)
        html = raw.decode("utf-8")
        self.assertIn('<meta name="iclip-base-path" content="">', html)
        self.assertIn('href="/static/styles.css"', html)
        self.assertIn('src="/static/app.js"', html)

        # Loopback request with valid X-Forwarded-Prefix: /iclip
        st, _, raw = self._req(port, "GET", "/", headers={"X-Forwarded-Prefix": "/iclip"})
        self.assertEqual(st, 200)
        html_pf = raw.decode("utf-8")
        self.assertIn('<meta name="iclip-base-path" content="/iclip">', html_pf)
        self.assertIn('href="/iclip/static/styles.css"', html_pf)
        self.assertIn('src="/iclip/static/app.js"', html_pf)

        # Both /api/... and /iclip/api/... work with X-Forwarded-Prefix
        st1, _, raw1 = self._req(port, "GET", "/api/bootstrap", headers={"X-Forwarded-Prefix": "/iclip"})
        self.assertEqual(st1, 200)
        self.assertEqual(json.loads(raw1)["base_path"], "/iclip")
        st2, _, raw2 = self._req(port, "GET", "/iclip/api/items", headers={"X-Forwarded-Prefix": "/iclip"})
        self.assertEqual(st2, 200)
        self.assertEqual(json.loads(raw2)["total"], 1)

        # Invalid X-Forwarded-Prefix strictly rejected with 400
        for bad_hdr in ("/../evil", "http://evil", "/iclip//bad", "/iclip?x=1"):
            st, _, _ = self._req(port, "GET", "/", headers={"X-Forwarded-Prefix": bad_hdr})
            self.assertEqual(st, 400, f"Expected 400 for X-Forwarded-Prefix={bad_hdr!r}")

        # Duplicate X-Forwarded-Prefix headers rejected with 400
        st, _, _ = self._req(
            port,
            "GET",
            "/",
            headers=[("X-Forwarded-Prefix", "/a"), ("X-Forwarded-Prefix", "/b")],
        )
        self.assertEqual(st, 400)

    def test_create_server_rejects_invalid_base_path(self) -> None:
        for bad in ("/../evil", "http://evil", "no-slash"):
            with self.assertRaises(ValueError):
                create_server(self.storage, host="127.0.0.1", port=0, base_path=bad)


class FrontendBasePathAndMobileContractTests(unittest.TestCase):
    def test_mobile_meta_and_css_contracts(self) -> None:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")

        # iPhone Add-to-Home-Screen meta tags & zero inline style attributes
        self.assertIn('content="width=device-width, initial-scale=1, viewport-fit=cover"', html)
        self.assertIn('<meta name="apple-mobile-web-app-capable" content="yes">', html)
        self.assertIn('<meta name="apple-mobile-web-app-status-bar-style" content="default">', html)
        self.assertIn('<meta name="apple-mobile-web-app-title" content="iClip">', html)
        self.assertIn('<meta name="iclip-base-path" content="">', html)
        self.assertNotRegex(html, r'\bstyle\s*=')

        # Mobile 760px CSS rules: hide all pane resizers, safe area insets, 16px anti-zoom chat input
        self.assertIn(".pane-resizer { display: none !important; }", css)
        self.assertIn("env(safe-area-inset-bottom)", css)
        self.assertIn("env(safe-area-inset-top)", css)
        self.assertIn(".note-chat-composer textarea { font-size: 16px;", css)
        self.assertIn("#item-grid:not(.folder-grid), #item-grid.folder-grid { grid-template-columns: minmax(0,1fr); }", css)
        # Keep CSSOM layout-vars rule at the end of styles.css
        self.assertTrue(css.rstrip().endswith("--pane-vars-ready: 1;\n}"))

    @unittest.skipUnless(shutil.which("node"), "node is required for app.js base-path VM check")
    def test_app_js_base_path_prefixing_and_keyframe_safety(self) -> None:
        probe = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");
const code = fs.readFileSync(process.argv[1], "utf8");
const elements = new Map();
const fetchCalls = [];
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
const metaBase = {
  getAttribute(name) { return name === "content" ? "/iclip" : null; },
  content: "/iclip",
};
const ctx = {
  console, setTimeout, clearTimeout, URL, URLSearchParams, Promise, JSON, Object, Array, RegExp, Error, String, Number, Boolean, Math, Date,
  addEventListener(){},
  navigator: { language: "zh-CN", clipboard: { writeText: () => Promise.resolve() } },
  location: { search: "", origin: "https://gw.example.org", pathname: "/iclip/", hash: "" },
  history: { replaceState(){} },
  matchMedia: () => ({ matches: false, addEventListener(){} }),
  localStorage: { getItem(){ return null; }, setItem(){} },
  document: {
    documentElement: { lang: "zh", dataset: {} },
    body: { append(){} },
    title: "",
    getElementById: id => elements.get(id) || makeEl(id),
    querySelectorAll: () => [],
    querySelector: sel => (sel === 'meta[name="iclip-base-path"]' ? metaBase : null),
    addEventListener(){},
    createElement: () => ({ value: "", textContent: "", title: "", selected: false, appendChild(){} }),
  },
  fetch: async (url, opts) => {
    fetchCalls.push({ url, opts });
    return { ok: true, status: 200, json: async () => ({ ok: true }) };
  },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(
  code.replace(
    "boot().catch(error);",
    "globalThis.__exports = { BASE_PATH, withBasePath, api, renderSafeMarkdown, renderKeyframesCard, openImageLightbox, isSafeKeyframeAssetUrl };"
  ),
  ctx
);
const { BASE_PATH, withBasePath, api, renderSafeMarkdown, renderKeyframesCard, openImageLightbox, isSafeKeyframeAssetUrl } = ctx.__exports;

assert.strictEqual(BASE_PATH, "/iclip");
assert.strictEqual(withBasePath("/api/items"), "/iclip/api/items");
assert.strictEqual(withBasePath("/iclip/api/items"), "/iclip/api/items");
assert.strictEqual(withBasePath("data:image/png;base64,AAAA"), "data:image/png;base64,AAAA");

(async () => {
  await api("/api/overview");
  assert.strictEqual(fetchCalls[0].url, "/iclip/api/overview");

  // Inline keyframe in markdown: validates raw /api/assets/keyframes/... and emits prefixed src + lightbox attr
  const md = [
    "## 第一章",
    "",
    "![关键画面 00:42 · 帧 #1](/api/assets/keyframes/12/frame_01.jpg)",
    "![关键画面 00:03 · 帧 #2](/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_02.jpg)",
    "![外部图拦截](https://evil.example.com/a.jpg)",
    "![路径穿越拦截](/api/assets/keyframes/../secret.jpg)",
  ].join("\n");
  const html = renderSafeMarkdown(md);
  assert(html.includes('src="/iclip/api/assets/keyframes/12/frame_01.jpg"'), "Missing prefixed inline keyframe src: " + html);
  assert(html.includes('data-lightbox-src="/iclip/api/assets/keyframes/12/frame_01.jpg"'), "Missing prefixed lightbox attr: " + html);
  assert(html.includes('src="/iclip/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_02.jpg"'), "Missing prefixed cross-feed src: " + html);
  assert(!/<img[^>]+evil\.example\.com/i.test(html), "External img leaked");
  assert(!/<img[^>]+secret\.jpg/i.test(html), "Traversal img leaked");
  assert(!/\bstyle\s*=/i.test(html), "Inline style leaked");

  // Contact sheet card emits prefixed URL
  const cardHtml = renderKeyframesCard({ id: 12, keyframes_grid: "12_grid.jpg", keyframes_count: 6 });
  assert(cardHtml.includes('src="/iclip/api/assets/keyframes/12_grid.jpg"'), "Missing prefixed contact sheet: " + cardHtml);
  assert(cardHtml.includes('data-lightbox-src="/iclip/api/assets/keyframes/12_grid.jpg"'), "Missing prefixed contact sheet lightbox: " + cardHtml);

  // SAFE_KEYFRAME_URL_RE / SAFE_CROSS_FEED_ASSET_URL_RE still only accept canonical unprefixed /api/...
  assert.strictEqual(isSafeKeyframeAssetUrl("/api/assets/keyframes/12/frame_01.jpg"), true);
  assert.strictEqual(isSafeKeyframeAssetUrl("/iclip/api/assets/keyframes/12/frame_01.jpg"), false);
  assert.strictEqual(isSafeKeyframeAssetUrl("/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_02.jpg"), true);
  assert.strictEqual(isSafeKeyframeAssetUrl("/iclip/api/cross-feed/asset/douyin/douyin_demo_001/keyframes/frame_02.jpg"), false);
  assert.strictEqual(isSafeKeyframeAssetUrl("/api/assets/keyframes/../secret.jpg"), false);

  // Lightbox accepts prefixed valid keyframe and rejects traversal/external
  openImageLightbox("/iclip/api/assets/keyframes/../secret.jpg", "bad");
  assert.strictEqual(elements.get("image-lightbox")?.open || false, false);
  openImageLightbox("https://evil.example.com/a.jpg", "bad");
  assert.strictEqual(elements.get("image-lightbox")?.open || false, false);
  openImageLightbox("/iclip/api/assets/keyframes/12/frame_01.jpg", "帧 #1");
  assert.strictEqual(elements.get("image-lightbox").open, true);
  assert.strictEqual(elements.get("lightbox-img").src, "/iclip/api/assets/keyframes/12/frame_01.jpg");

  console.log("OK");
})().catch(err => {
  console.error(err);
  process.exit(1);
});
"""
        proc = subprocess.run(
            [shutil.which("node"), "-e", probe, str(WEB_DIR / "app.js")],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertIn("OK", proc.stdout)

    def test_scheme_a_sidebar_mobile_drawer_and_css_contract(self) -> None:
        """Scheme A sidebar preserves 44px mobile touch targets, zero inline styles, and auto-closing drawer calls."""
        css = (WEB_DIR / "styles.css").read_text("utf-8")
        js = (WEB_DIR / "app.js").read_text("utf-8")
        self.assertIn(".sidebar-modules", css)
        self.assertIn(".sidebar-divider", css)
        self.assertIn(".sidebar-context[hidden]", css)
        self.assertIn("#navigation button:not(.icon), footer button:not(.icon) { min-height: 44px !important; }", css)
        self.assertIn("hideSidebar();", js[js.index("function switchPrimaryModule"):js.index("function switchPrimaryModule") + 180])
        self.assertIn("hideSidebar();", js[js.index("async function selectRadarPlatform"):js.index("async function selectRadarPlatform") + 160])


if __name__ == "__main__":
    unittest.main()
