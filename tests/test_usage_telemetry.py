"""Unit and integration tests for Open-Core local NDJSON v1 usage telemetry.

Domain: Local usage telemetry (schema, dedup, rotation, privacy sanitization, HTTP CSRF/limits, mac allowlist, JS helpers).
IO: Uses isolated temporary directories, loopback HTTP server, and optional Node VM harness.
Docs: docs/guide.md.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from favbrain.config import AppConfig
from favbrain.mac_window import ProtectedLibraryError, ensure_iclip_data_dir, validate_iclip_data_dir
from favbrain.server import create_server
from favbrain.storage import Storage
from favbrain.usage_telemetry import (
    CANONICAL_VIEWS,
    SENSITIVE_KEY_SUBSTRINGS,
    UsageTelemetryRecorder,
    VIEW_ALIASES,
    sanitize_meta,
)


def _post_raw(
    url: str,
    body_bytes: bytes,
    *,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=body_bytes, headers=hdrs, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return int(resp.status), json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        finally:
            exc.close()
        return int(exc.code), payload


def _post_json(url: str, payload: dict, *, headers: dict[str, str] | None = None) -> tuple[int, dict]:
    return _post_raw(url, json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers=headers)


class _ManualClock:
    def __init__(self, start_mono: float = 100.0, start_wall: float = 1760000000.25) -> None:
        self.mono = start_mono
        self.wall = start_wall

    def get_mono(self) -> float:
        return self.mono

    def get_wall(self) -> float:
        return self.wall


class TestUsageTelemetryCore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.data_dir = Path(self.tmp.name) / "lib"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_schema_v1_aliases_and_posix_mode(self) -> None:
        clock = _ManualClock()
        rec = UsageTelemetryRecorder(
            self.data_dir,
            clock=clock.get_mono,
            wall_clock=clock.get_wall,
        )

        # Every alias maps to its exact canonical view entry
        for alias, expected_id in VIEW_ALIASES.items():
            clock.mono += 60.0
            res = rec.record_page_view({"page_id": alias, "source": "mac_app"})
            self.assertTrue(res["ok"])
            self.assertTrue(res["recorded"])
            self.assertEqual(res["page_id"], expected_id)

        act = rec.record_action(
            {
                "event_name": "iclip_item_open",
                "page_id": "unread",
                "target_id": "item:42",
                "target_label": "card",
                "source": "mac_app",
                "meta": {"platform": "douyin", "kind": "video", "subview": "structured"},
            }
        )
        self.assertTrue(act["ok"])
        self.assertTrue(act["recorded"])

        log_path = self.data_dir / "usage_telemetry.jsonl"
        self.assertTrue(log_path.is_file())
        if os.name == "posix":
            mode = stat.S_IMODE(log_path.stat().st_mode)
            self.assertEqual(mode, 0o600)

        lines = log_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), len(VIEW_ALIASES) + 1)

        pv_first = json.loads(lines[0])
        self.assertEqual(pv_first["v"], 1)
        self.assertEqual(pv_first["kind"], "page_view")
        self.assertEqual(pv_first["app"], "iclip")
        self.assertEqual(pv_first["source"], "mac_app")
        self.assertIn(pv_first["page_id"], CANONICAL_VIEWS)
        self.assertEqual(pv_first["route"], CANONICAL_VIEWS[pv_first["page_id"]]["route"])
        self.assertEqual(pv_first["title"], CANONICAL_VIEWS[pv_first["page_id"]]["title"])
        self.assertIsInstance(pv_first["ts_ms"], int)
        self.assertTrue(pv_first["ts"].endswith("Z"))

        action_rec = json.loads(lines[-1])
        self.assertEqual(action_rec["v"], 1)
        self.assertEqual(action_rec["kind"], "action")
        self.assertEqual(action_rec["app"], "iclip")
        self.assertEqual(action_rec["event_name"], "iclip_item_open")
        self.assertEqual(action_rec["page_id"], "iclip-favorites")
        self.assertEqual(action_rec["target_id"], "item:42")
        self.assertEqual(action_rec["target_label"], "card")
        self.assertEqual(action_rec["source"], "mac_app")
        self.assertEqual(action_rec["meta"], {"platform": "douyin", "kind": "video", "subview": "structured"})
        self.assertIsInstance(action_rec["ts_ms"], int)
        self.assertTrue(action_rec["ts"].endswith("Z"))

    def test_dedup_windows_pv_30s_and_action_2s(self) -> None:
        clock = _ManualClock()
        rec = UsageTelemetryRecorder(
            self.data_dir,
            clock=clock.get_mono,
            wall_clock=clock.get_wall,
        )

        # PV dedup 30s (by canonical page_id, so alias shares window)
        self.assertTrue(rec.record_page_view({"page_id": "favorites"})["recorded"])
        clock.mono += 10.0
        dup_pv = rec.record_page_view({"page_id": "unread"})
        self.assertTrue(dup_pv["ok"])
        self.assertFalse(dup_pv["recorded"])
        self.assertTrue(dup_pv["deduped"])

        # Different canonical view records immediately
        self.assertTrue(rec.record_page_view({"page_id": "radar"})["recorded"])

        # After 30s window elapses, favorites records again
        clock.mono += 21.0
        self.assertTrue(rec.record_page_view({"page_id": "iclip-favorites"})["recorded"])

        # Action dedup 2s (by (event_name, page_id, target_id))
        self.assertTrue(
            rec.record_action({"event_name": "iclip_radar_open", "page_id": "radar", "target_id": "radar:a"})["recorded"]
        )
        clock.mono += 1.0
        dup_act = rec.record_action({"event_name": "iclip_radar_open", "page_id": "radar", "target_id": "radar:a"})
        self.assertFalse(dup_act["recorded"])
        self.assertTrue(dup_act["deduped"])

        # Different target_id bypasses dedup
        self.assertTrue(
            rec.record_action({"event_name": "iclip_radar_open", "page_id": "radar", "target_id": "radar:b"})["recorded"]
        )

        # After 2s window elapses, same key records again
        clock.mono += 1.1
        self.assertTrue(
            rec.record_action({"event_name": "iclip_radar_open", "page_id": "radar", "target_id": "radar:a"})["recorded"]
        )

    def test_rotation_and_concurrent_thread_safety(self) -> None:
        log_path = self.data_dir / "usage_telemetry.jsonl"
        rotated_path = self.data_dir / "usage_telemetry.jsonl.1"
        clock = _ManualClock()
        rec = UsageTelemetryRecorder(
            self.data_dir,
            max_bytes=512,
            pv_dedup_sec=0.0,
            action_dedup_sec=0.0,
            clock=clock.get_mono,
            wall_clock=clock.get_wall,
        )

        errors: list[Exception] = []

        def worker(tid: int) -> None:
            try:
                for i in range(15):
                    rec.record_action(
                        {
                            "event_name": "iclip_item_open",
                            "page_id": "favorites",
                            "target_id": f"t{tid}-i{i}",
                            "meta": {"platform": "web", "subview": "structured"},
                        }
                    )
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(t,)) for t in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        self.assertEqual(errors, [])
        self.assertTrue(log_path.is_file())
        self.assertTrue(rotated_path.is_file())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(log_path.stat().st_mode), 0o600)
        for p in (log_path, rotated_path):
            for line in p.read_text(encoding="utf-8").splitlines():
                parsed = json.loads(line)
                self.assertEqual(parsed["v"], 1)
                self.assertEqual(parsed["kind"], "action")

    def test_sanitize_meta_strips_sensitive_keys_and_bounds_values(self) -> None:
        dirty = {f"user_{sub}_x": "sensitive-val" for sub in SENSITIVE_KEY_SUBSTRINGS}
        dirty.update(
            {
                "platform": "douyin",
                "subview": "x" * 200,
                "count": 3,
                "ratio": 1.25,
                "ok": True,
                "bad_nan": float("nan"),
                "bad_inf": float("inf"),
                "bad_none": None,
                "bad_obj": {"nested": 1},
                "bad_list": [1, 2, 3],
                "bad key!": "drop",
            }
        )
        clean = sanitize_meta(dirty)
        for sub in SENSITIVE_KEY_SUBSTRINGS:
            self.assertNotIn(f"user_{sub}_x", clean)
        self.assertEqual(clean["platform"], "douyin")
        self.assertEqual(len(clean["subview"]), 120)
        self.assertEqual(clean["count"], 3)
        self.assertEqual(clean["ratio"], 1.25)
        self.assertIs(clean["ok"], True)
        for bad in ("bad_nan", "bad_inf", "bad_none", "bad_obj", "bad_list", "bad key!"):
            self.assertNotIn(bad, clean)

        # Total compact JSON <= 1024 bytes
        huge = {f"field_{i:02d}": "a" * 120 for i in range(20)}
        bounded = sanitize_meta(huge)
        encoded = json.dumps(bounded, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.assertLessEqual(len(encoded), 1024)
        self.assertGreater(len(bounded), 0)

    def test_probe_disabled_readonly_symlink_and_env_override(self) -> None:
        rec = UsageTelemetryRecorder(self.data_dir)
        for hdr in ("X-Health-Check", "X-Workbench-Probe", "X-Probe"):
            r = rec.record_page_view({"page_id": "favorites"}, headers={hdr: "1"})
            self.assertEqual(r, {"ok": True, "recorded": False, "ignored": True, "reason": "probe"})
        for src in ("probe", "healthcheck", "bot", "crawler"):
            r = rec.record_action({"event_name": "iclip_item_open", "page_id": "favorites", "source": src})
            self.assertEqual(r, {"ok": True, "recorded": False, "ignored": True, "reason": "probe"})
        self.assertFalse((self.data_dir / "usage_telemetry.jsonl").exists())

        ro_rec = UsageTelemetryRecorder(self.data_dir, read_only=True)
        r_ro = ro_rec.record_page_view({"page_id": "favorites"})
        self.assertEqual(r_ro, {"ok": True, "recorded": False, "ignored": True, "reason": "read_only"})
        self.assertFalse((self.data_dir / "usage_telemetry.jsonl").exists())

        with patch.dict(os.environ, {"CLIPBRAIN_TELEMETRY_DISABLED": "1"}, clear=False):
            r_dis = rec.record_page_view({"page_id": "favorites"})
            self.assertEqual(r_dis, {"ok": True, "recorded": False, "ignored": True, "reason": "disabled"})
            self.assertFalse((self.data_dir / "usage_telemetry.jsonl").exists())

        custom_log = Path(self.tmp.name) / "custom" / "events.jsonl"
        with patch.dict(os.environ, {"CLIPBRAIN_TELEMETRY_LOG": str(custom_log)}, clear=False):
            r_custom = rec.record_page_view({"page_id": "radar"})
            self.assertTrue(r_custom["recorded"])
            self.assertTrue(custom_log.is_file())
            self.assertFalse((self.data_dir / "usage_telemetry.jsonl").exists())

        # Symlink target degrades silently without creating external file
        outside = Path(self.tmp.name) / "outside.jsonl"
        sym_dir = Path(self.tmp.name) / "sym_lib"
        sym_dir.mkdir(parents=True, exist_ok=True)
        sym_log = sym_dir / "usage_telemetry.jsonl"
        if hasattr(os, "symlink"):
            try:
                sym_log.symlink_to(outside)
            except OSError:
                pass
            else:
                sym_rec = UsageTelemetryRecorder(sym_dir)
                r_sym = sym_rec.record_page_view({"page_id": "layers"})
                self.assertTrue(r_sym["ok"])
                self.assertFalse(r_sym["recorded"])
                self.assertTrue(r_sym.get("degraded"))
                self.assertFalse(outside.exists())

    def test_mac_data_dir_allowlist_for_telemetry_files(self) -> None:
        fake_home = Path(self.tmp.name) / "home"
        lib = ensure_iclip_data_dir(fake_home / "iclip-lib", home=fake_home)
        (lib / "usage_telemetry.jsonl").write_text('{"v":1}\n', encoding="utf-8")
        (lib / "usage_telemetry.jsonl.1").write_text('{"v":1}\n', encoding="utf-8")
        self.assertEqual(validate_iclip_data_dir(lib, home=fake_home), lib.resolve())

        if hasattr(os, "symlink"):
            outside = Path(self.tmp.name) / "ext.jsonl"
            outside.write_text('{"v":1}\n', encoding="utf-8")
            (lib / "usage_telemetry.jsonl").unlink()
            try:
                (lib / "usage_telemetry.jsonl").symlink_to(outside)
            except OSError:
                return
            with self.assertRaises(ProtectedLibraryError):
                validate_iclip_data_dir(lib, home=fake_home)


class TestUsageTelemetryHTTPAndJS(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.data_dir = Path(self.tmp.name) / "data"
        self.storage = Storage(AppConfig(data_dir=self.data_dir))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_http_routes_validation_csrf_readonly_and_base_path(self) -> None:
        server = create_server(self.storage, host="127.0.0.1", port=0, base_path="/iclip")
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}/iclip"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            # Valid PV & Event under base_path
            st, body = _post_json(f"{base}/api/telemetry/page-view", {"page_id": "favorites", "source": "mac_app"})
            self.assertEqual(st, 200)
            self.assertTrue(body["recorded"])
            self.assertEqual(body["page_id"], "iclip-favorites")

            st, body = _post_json(
                f"{base}/api/telemetry/event",
                {
                    "event_name": "iclip_radar_open",
                    "page_id": "radar",
                    "target_id": "radar:abc",
                    "meta": {"platform": "youtube", "prompt": "secret", "video_key": "secret"},
                },
            )
            self.assertEqual(st, 200)
            self.assertTrue(body["recorded"])

            lines = (self.data_dir / "usage_telemetry.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            ev = json.loads(lines[1])
            self.assertEqual(ev["meta"], {"platform": "youtube"})

            # Probe header returns 200 ignored
            st, body = _post_json(
                f"{base}/api/telemetry/page-view",
                {"page_id": "layers"},
                headers={"X-Health-Check": "1"},
            )
            self.assertEqual(st, 200)
            self.assertTrue(body["ignored"])

            # Invalid page_id / event_name / meta / oversized (>64KiB) -> 400
            st, _ = _post_json(f"{base}/api/telemetry/page-view", {"page_id": "unknown-view"})
            self.assertEqual(st, 400)
            st, _ = _post_json(f"{base}/api/telemetry/event", {"event_name": "BAD EVENT!", "page_id": "radar"})
            self.assertEqual(st, 400)
            st, _ = _post_json(f"{base}/api/telemetry/event", {"event_name": "iclip_ok", "page_id": "radar", "meta": "nope"})
            self.assertEqual(st, 400)
            big = json.dumps({"page_id": "layers", "pad": "x" * 70000}).encode("utf-8")
            st, _ = _post_raw(f"{base}/api/telemetry/page-view", big)
            self.assertEqual(st, 400)

            # Cross-origin blocked (403) & text/plain sendBeacon-style blocked (415)
            st, _ = _post_json(
                f"{base}/api/telemetry/page-view",
                {"page_id": "layers"},
                headers={"Origin": "https://evil.example.com"},
            )
            self.assertEqual(st, 403)
            st, _ = _post_raw(
                f"{base}/api/telemetry/page-view",
                b'{"page_id":"layers"}',
                headers={"Content-Type": "text/plain"},
            )
            self.assertEqual(st, 415)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        # Read-only mode must return 200 ignored, never 403/500
        ro_dir = Path(self.tmp.name) / "ro_data"
        Storage(AppConfig(data_dir=ro_dir))
        ro_storage = Storage(AppConfig(data_dir=ro_dir), read_only=True)
        ro_server = create_server(ro_storage, host="127.0.0.1", port=0)
        ro_port = ro_server.server_address[1]
        ro_thread = threading.Thread(target=ro_server.serve_forever, daemon=True)
        ro_thread.start()
        try:
            st, body = _post_json(f"http://127.0.0.1:{ro_port}/api/telemetry/page-view", {"page_id": "sessions"})
            self.assertEqual(st, 200)
            self.assertFalse(body["recorded"])
            self.assertTrue(body["ignored"])
            self.assertFalse((ro_dir / "usage_telemetry.jsonl").exists())
        finally:
            ro_server.shutdown()
            ro_server.server_close()
            ro_thread.join(timeout=5)

    def test_frontend_telemetry_helpers_in_node(self) -> None:
        if not shutil.which("node"):
            self.skipTest("Node required for frontend telemetry harness")
        app_js = Path(__file__).resolve().parents[1] / "favbrain" / "web" / "app.js"
        program = r"""
const fs = require("fs"), vm = require("vm"), assert = require("assert/strict");
const source = fs.readFileSync(process.argv[1], "utf8");
const start = source.indexOf("const TELEMETRY_PV_DEDUP_MS =");
const end = source.indexOf("function showToast(");
assert(start > 0 && end > start, "Telemetry helper block not found");
const snippet = source.slice(start, end);

function makeHarness(isDemo, shouldReject) {
  const calls = [];
  let now = 100000;
  const sandbox = {
    demo: isDemo,
    desktop: true,
    state: { workspace: { desktop_mode: true } },
    Date: { now: () => now },
    withBasePath: p => "/iclip" + p,
    fetch: (url, opts) => {
      calls.push({ url, opts });
      if (shouldReject) return Promise.reject(new Error("offline"));
      return Promise.resolve({ ok: true, status: 200 });
    },
  };
  vm.createContext(sandbox);
  vm.runInContext(snippet + "\nglobalThis.__t = { reportAppPageView, reportAppAction };", sandbox);
  return { calls, advance: ms => { now += ms; }, api: sandbox.__t };
}

// 1. Demo mode skips completely
const d = makeHarness(true, false);
assert.equal(d.api.reportAppPageView("favorites"), false);
assert.equal(d.api.reportAppAction("iclip_item_open", "favorites", { target_id: "item:1" }), false);
assert.equal(d.calls.length, 0);

// 2. Live mode posts JSON with keepalive + base path + client dedup + silent reject swallow
const live = makeHarness(false, true);
assert.equal(live.api.reportAppPageView("unread", { subview: "unread" }), true);
assert.equal(live.api.reportAppPageView("folders"), false); // same canonical within 30s
assert.equal(live.calls.length, 1);
assert.equal(live.calls[0].url, "/iclip/api/telemetry/page-view");
assert.equal(live.calls[0].opts.method, "POST");
assert.equal(live.calls[0].opts.keepalive, true);
assert.equal(live.calls[0].opts.headers["Content-Type"], "application/json");
assert.equal(JSON.parse(live.calls[0].opts.body).page_id, "iclip-favorites");

live.advance(30001);
assert.equal(live.api.reportAppPageView("favorites"), true);
assert.equal(live.calls.length, 2);

assert.equal(live.api.reportAppAction("iclip_radar_open", "radar", { target_id: "radar:1", meta: { platform: "douyin" } }), true);
assert.equal(live.api.reportAppAction("iclip_radar_open", "radar", { target_id: "radar:1" }), false); // within 2s
assert.equal(live.api.reportAppAction("iclip_radar_open", "radar", { target_id: "radar:2" }), true);
live.advance(2001);
assert.equal(live.api.reportAppAction("iclip_radar_open", "radar", { target_id: "radar:1" }), true);
assert.equal(live.calls.length, 5);
assert.equal(live.calls[2].url, "/iclip/api/telemetry/event");
assert.equal(JSON.parse(live.calls[2].opts.body).page_id, "iclip-radar");
assert.equal(live.calls[2].opts.keepalive, true);
"""
        subprocess.run(["node", "-e", program, str(app_js)], check=True, timeout=10)
