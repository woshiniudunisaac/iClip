"""Targeted zero-window CLI regression tests for R4 review findings (items 1-5).

Domain: Headless verification safety, deep fail-closed library guard, Chinese heading/body quote separation,
        350ms/80ms preference-note convergence, and strict WebKit SQLite cache auditing.
IO: Pure CLI Python + Node vm on synthetic temp fixtures only; zero GUI/NSWindow/WKWebView/app launches.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import inspect
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from favbrain import mac_window
from favbrain.config import AppConfig
from favbrain.storage import Storage
from scripts import verify_iclip_sandbox as outer_verifier


def _full_snapshot(root: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    st_root = os.lstat(root)
    rows.append(
        {
            "rel": ".",
            "kind": "dir",
            "ino": st_root.st_ino,
            "mode": stat.S_IMODE(st_root.st_mode),
            "mtime_ns": st_root.st_mtime_ns,
            "ctime_ns": st_root.st_ctime_ns,
        }
    )
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root))
        st = os.lstat(p)
        if stat.S_ISLNK(st.st_mode):
            rows.append(
                {
                    "rel": rel,
                    "kind": "symlink",
                    "ino": st.st_ino,
                    "target": os.readlink(p),
                    "mtime_ns": st.st_mtime_ns,
                }
            )
        elif stat.S_ISREG(st.st_mode):
            rows.append(
                {
                    "rel": rel,
                    "kind": "file",
                    "ino": st.st_ino,
                    "mode": stat.S_IMODE(st.st_mode),
                    "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                    "mtime_ns": st.st_mtime_ns,
                    "ctime_ns": st.st_ctime_ns,
                }
            )
        elif stat.S_ISDIR(st.st_mode):
            rows.append(
                {
                    "rel": rel,
                    "kind": "dir",
                    "ino": st.st_ino,
                    "mode": stat.S_IMODE(st.st_mode),
                    "mtime_ns": st.st_mtime_ns,
                    "ctime_ns": st.st_ctime_ns,
                }
            )
    return rows


class R4TargetedZeroWindowTests(unittest.TestCase):
    def test_1_zero_window_default_verifier_and_no_system_probes(self) -> None:
        # Static check 1: _configure_cocoa_no_activate must NEVER call orderBack_ or use Accessory policy
        cfg_src = inspect.getsource(mac_window._configure_cocoa_no_activate)
        self.assertNotIn("orderBack_", cfg_src, "Background no-activate hook must not call orderBack_")
        self.assertNotIn("NSApplicationActivationPolicyAccessory", cfg_src, "Must use Prohibited policy in background mode")
        self.assertIn("NSApplicationActivationPolicyProhibited", cfg_src)

        # Call-count check 1: show_single_window(no_activate=True) must make ZERO window-display calls
        win_mock = Mock()
        win_mock.isMiniaturized.return_value = True
        app_mock = Mock()
        fake_appkit = Mock()
        fake_appkit.NSApplication.sharedApplication.return_value = app_mock
        ctrl = mac_window._MacDesktopController(Mock(uid="m"), AppConfig(Path("/nonexistent")), no_activate=True)
        ctrl._browser_view = Mock(window=win_mock)
        with patch.dict(sys.modules, AppKit=fake_appkit):
            ctrl.show_single_window()
        self.assertEqual(win_mock.orderBack_.call_count, 0)
        self.assertEqual(win_mock.orderFront_.call_count, 0)
        self.assertEqual(win_mock.makeKeyAndOrderFront_.call_count, 0)
        self.assertEqual(win_mock.deminiaturize_.call_count, 0)
        self.assertEqual(app_mock.activateIgnoringOtherApps_.call_count, 0)

        # Call-count check 2: default --verify-e2e WITHOUT explicit --isolated-gui-session must NOT create/start any window
        with tempfile.TemporaryDirectory() as tmp:
            lib_dir = Path(tmp) / "lib"
            out_dir = Path(tmp) / "out"
            fake_webview = Mock()
            with patch.dict(sys.modules, webview=fake_webview), patch("subprocess.run") as mock_sub:
                rc = mac_window.run_bundle_cli(
                    ["--no-activate", "--home", str(lib_dir), "--verify-e2e", str(out_dir), "--verify-phase", "phase1"],
                    silent=True,
                )
            self.assertNotEqual(rc, 0, "Default --verify-e2e without isolated GUI opt-in must fail closed, never report success")
            self.assertEqual(fake_webview.create_window.call_count, 0, "Must construct 0 windows")
            self.assertEqual(fake_webview.start.call_count, 0, "Must start 0 GUI loops")
            self.assertEqual(mock_sub.call_count, 0, "Must invoke 0 system tools")

        # Call-count check 3: show_native_error(silent=True) makes 0 AppKit / subprocess calls
        with patch("subprocess.run") as mock_sub:
            mac_window.show_native_error("Title", "Message", silent=True)
        self.assertEqual(mock_sub.call_count, 0)

        # Call-count check 4: default outer_verifier.main() without --isolated-gui-session makes 0 subprocess calls and returns non-zero
        buf = io.StringIO()
        err_buf = io.StringIO()
        with (
            patch("subprocess.run") as mock_run,
            patch("subprocess.Popen") as mock_popen,
            contextlib.redirect_stdout(buf),
            contextlib.redirect_stderr(err_buf),
        ):
            rc_outer = outer_verifier.main(["--app", "dist/iClip.app"])
        self.assertEqual(rc_outer, 2)
        self.assertEqual(mock_run.call_count, 0)
        self.assertEqual(mock_popen.call_count, 0)
        if sys.platform == "darwin":
            outer_rep = json.loads(buf.getvalue())
            self.assertIs(outer_rep["ok"], False)
            self.assertIs(outer_rep["gui_e2e_verified"], False)
            self.assertEqual(outer_rep["stage"], "gui_session_required")
        else:
            self.assertIn("macOS-only", err_buf.getvalue())

        # Static check 2: scripts/verify_iclip_sandbox.py must NOT probe real /Users or execute /usr/bin/open
        verifier_path = Path(mac_window.__file__).parents[1] / "scripts" / "verify_iclip_sandbox.py"
        verifier_src = verifier_path.read_text(encoding="utf-8")
        self.assertNotIn('os.listdir("/Users")', verifier_src, "Seatbelt gate must use synthetic sentinel, never probe real /Users")
        self.assertNotIn('"/usr/bin/open", "-h"', verifier_src, "Seatbelt gate must use local stub, never execute /usr/bin/open")
        self.assertIn("--isolated-gui-session", verifier_src, "Visible GUI acceptance must require explicit isolated-gui-session opt-in")

    def test_2_deep_embedded_legacy_and_unowned_subdir_inside_valid_library(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp).resolve()
            req_bytes = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n").encode("utf-8")

            def _make_preview(path: Path) -> None:
                path.mkdir(parents=True, exist_ok=True)
                (path / ".favbrain-library").write_text('{"app":"FavBrain Preview"}\n', encoding="utf-8")
                with contextlib.closing(sqlite3.connect(path / "desktop.sqlite3")) as conn:
                    conn.execute("CREATE TABLE items (id TEXT PRIMARY KEY, title TEXT)")
                    conn.execute("INSERT INTO items VALUES ('d1', 'Deep Legacy')")
                    conn.commit()

            # Case A: Valid owned iClip library containing deep/old/.favbrain-library (2 levels below root!)
            owned_deep = fake_home / "owned-with-deep-old"
            mac_window.ensure_iclip_data_dir(owned_deep, home=fake_home)
            _make_preview(owned_deep / "deep" / "old")

            # Case B: Valid owned iClip library containing an unrecognized root directory whose ownership is indeterminable
            owned_unowned = fake_home / "owned-with-unowned-dir"
            mac_window.ensure_iclip_data_dir(owned_unowned, home=fake_home)
            (owned_unowned / "mystery_folder" / "sub").mkdir(parents=True)
            (owned_unowned / "mystery_folder" / "sub" / "notes.txt").write_text("user data\n", encoding="utf-8")

            # Case C: Valid owned iClip library with deep legacy nested under archive/deep/old
            owned_archive_deep = fake_home / "owned-with-archive-deep-old"
            mac_window.ensure_iclip_data_dir(owned_archive_deep, home=fake_home)
            _make_preview(owned_archive_deep / "archive" / "deep" / "old")

            with patch.object(Path, "home", return_value=fake_home), patch.dict(os.environ, {}, clear=True):
                for label, target in (
                    ("deep-old", owned_deep),
                    ("unowned-dir", owned_unowned),
                    ("archive-deep-old", owned_archive_deep),
                ):
                    before = _full_snapshot(target)
                    with patch("favbrain.mac_window.Storage") as mock_storage:
                        with self.assertRaises(mac_window.ProtectedLibraryError, msg=f"[{label}] must reject"):
                            mac_window.validate_iclip_data_dir(target, home=fake_home)
                        for argv in (["mcp", "--home", str(target)], ["mcp", "--home", str(target), "--allow-write"]):
                            in_s = io.TextIOWrapper(io.BytesIO(req_bytes), encoding="utf-8")
                            out_s = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
                            with patch.object(sys, "stdin", in_s), patch.object(sys, "stdout", out_s):
                                rc = mac_window.run_bundle_cli(argv, silent=True)
                            self.assertEqual(rc, 2, f"[{label}] {argv!r} expected rc=2, got {rc}")
                        self.assertEqual(mock_storage.call_count, 0, f"[{label}] Storage must not be constructed")
                    self.assertEqual(_full_snapshot(target), before, f"[{label}] tree/mtime/inode mutated!")

                # Normal owned iClip library with standard managed files/dirs MUST reopen cleanly
                normal = fake_home / "normal-owned-lib"
                mac_window.ensure_iclip_data_dir(normal, home=fake_home)
                store = Storage(AppConfig(normal))
                it, _ = store.upsert_item(url="https://example.org/reopen", title="正常重开")
                store.update_item_user_fields(it["id"], personal_note="笔记")
                store.save_transcript(it["id"], "# 逐字稿：正常重开\n- `[00:05]` 正文。\n")
                (normal / "preferences.json").write_text('{"lang":"zh","theme":"light"}\n', encoding="utf-8")
                self.assertEqual(mac_window.validate_iclip_data_dir(normal, home=fake_home), normal.resolve())

    def test_3_and_4_node_quote_separation_and_350ms_pref_80ms_typing(self) -> None:
        if not shutil.which("node"):
            self.skipTest("Node required for pure-CLI JS regression")

        # Also verify _mac_verify.py includes explicit decimal 3.14 search assertion
        verify_src = (Path(mac_window.__file__).parent / "_mac_verify.py").read_text(encoding="utf-8")
        self.assertIn("3.14", verify_src)
        self.assertIn("圆周率", verify_src, "_mac_verify.py must explicitly search decimal 3.14 as well as -12℃")

        app_js = Path(mac_window.__file__).parent / "web" / "app.js"
        program = r"""
const fs = require("fs"), vm = require("vm"), assert = require("assert/strict");
const source = fs.readFileSync(process.argv[1], "utf8");
const harnessSource = source.replace(/boot\(\)\.catch\(error\);\s*$/, "");

const elements = new Map();
function makeEl(id, extra = {}) {
  const listeners = new Map();
  const el = {
    id, value: "", textContent: "", innerHTML: "", hidden: false, disabled: false, open: false,
    dataset: {}, classList: { _s: new Set(), add(c){this._s.add(c)}, remove(c){this._s.delete(c)}, contains(c){return this._s.has(c)} },
    children: [], firstElementChild: { textContent: "" }, style: {},
    setAttribute(){}, removeAttribute(){},
    addEventListener(n, fn){ if(!listeners.has(n)) listeners.set(n, []); listeners.get(n).push(fn); },
    dispatch(n, ev = {}){ for (const fn of (listeners.get(n) || [])) fn(ev); },
    click(){ if (this.onclick) this.onclick({}); this.dispatch("click", { target: this }); },
    showModal(){ this.open = true; }, close(){ this.open = false; },
    querySelector(){ return { hidden: false, textContent: "", value: "" }; },
    querySelectorAll(){ return []; }, contains(){ return false; },
    ...extra,
  };
  elements.set(id, el);
  return el;
}
for (const id of [
  "toast","text-dialog","text-heading","copy-text","confirm","confirm-title","confirm-body","yes",
  "detail-modal","modal-close-btn","modal-tabs","modal-body","modal-meta","modal-title",
  "personal-note","tags","note-status","copy-url","remove","modal-folder-select","modal-pattern-select",
  "modal-read-btn","note-save","copy-quote-btn","quote-bar","quote-bar-label","quote-bar-text","quote-bar-copy-btn",
  "search-input","sidebar","shade","main","show-sidebar","hide-sidebar","settings-dialog","about-heading",
  "about-version","about-bundle","about-library","about-section","brand-name","brand-sub","lang-toggle-btn","theme-toggle-btn",
  "desktop-id","desktop-keys","add-btn","import-file","import-form","bookmarklet","copy-mcp","batch","add-url-btn","host-copy",
]) makeEl(id);

const disk = { note: "", prefs: { lang: "zh", theme: "light" } };
let prefDelayMs = 0, itemDelayMs = 0, failNextItem = false, failNextPref = false;
const ctx = {
  console, setTimeout, clearTimeout, URL, URLSearchParams, Promise, JSON, Object, Array, RegExp, Error, String, Number, Boolean, Math, Date,
  addEventListener(){},
  navigator: { language: "zh-CN", clipboard: { writeText: () => Promise.resolve() } },
  location: { search: "?desktop=1", origin: "http://127.0.0.1:8765", pathname: "/", hash: "" },
  history: { replaceState(){} },
  matchMedia: () => ({ matches: false, addEventListener(){} }),
  localStorage: { getItem(){ return null; }, setItem(){} },
  document: {
    documentElement: { lang: "zh", dataset: {} },
    body: { append(){} }, title: "",
    getElementById: id => elements.get(id) || makeEl(id),
    querySelectorAll: () => [], querySelector: () => null, addEventListener(){},
    createElement: () => ({ value: "", textContent: "", title: "", selected: false }),
  },
  fetch: async (path, opts = {}) => {
    const body = opts.body ? JSON.parse(opts.body) : {};
    if (path === "/api/preferences") {
      if (prefDelayMs) await new Promise(r => setTimeout(r, prefDelayMs));
      if (failNextPref) {
        failNextPref = false;
        return { ok: false, status: 500, json: async () => ({ error: "prefs disk blocked" }) };
      }
      Object.assign(disk.prefs, body);
      return { ok: true, status: 200, json: async () => ({ preferences: { ...disk.prefs } }) };
    }
    if (path.startsWith("/api/items/")) {
      if (itemDelayMs) await new Promise(r => setTimeout(r, itemDelayMs));
      if (failNextItem) {
        failNextItem = false;
        return { ok: false, status: 500, json: async () => ({ error: "note disk blocked" }) };
      }
      if ("personal_note" in body) disk.note = body.personal_note;
      return { ok: true, status: 200, json: async () => ({ item: { id: 4, personal_note: disk.note, tags: [] } }) };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  },
};
ctx.window = ctx;
const exportsObj = vm.runInNewContext(
  harnessSource + "\n;({ state, renderSafeMarkdown, activeQuoteForItem, formatCitation, setupReader, persistPreference })",
  ctx
);

(async () => {
  // === Item 3: Source + first-line Chinese heading vs genuine body starting with "逐字稿：" + 3.14 ===
  const md = "# 逐字稿：极地观测\n\n逐字稿：这是我亲口说的原话。3.14是记录圆周率的近似值。\n";
  const html = exportsObj.renderSafeMarkdown(md, { isTranscript: true });
  assert(html.includes('<h1 class="generated-heading"'), "First-line heading must be marked: " + html);
  assert(!html.includes('<p class="generated-heading"'), "Body paragraph must not be marked generated-heading");

  const bodyEl = elements.get("modal-body");
  bodyEl.contains = () => true;
  elements.get("detail-modal").dataset.tab = "raw";
  exportsObj.state.activeQuote = "";
  exportsObj.state.activeMatchField = "";
  exportsObj.state.activeSourceKind = "transcript";
  const item = {
    id: 1, title: "极地观测", author: "虚构观测员", platform: "podcast_rss",
    url: "https://notes.example.org/polar", transcript_md: md, raw_text: "", personal_note: "我的私人笔记",
  };

  const genH1 = {
    nodeType: 1, tagName: "H1", textContent: "逐字稿：极地观测",
    closest(sel) { return sel.includes(".generated-heading") ? this : (sel.includes(".md-view") ? { className: "md-view" } : null); },
  };
  const bodyP = {
    nodeType: 1, tagName: "P", textContent: "逐字稿：这是我亲口说的原话。3.14是记录圆周率的近似值。",
    closest(sel) { return sel.includes(".md-view") ? { className: "md-view" } : null; },
  };

  // 3a. Selecting ONLY generated heading -> source-only (empty quote)
  ctx.window.getSelection = () => ({ rangeCount: 1, anchorNode: genH1, focusNode: genH1, toString: () => "逐字稿：极地观测" });
  assert.equal(exportsObj.activeQuoteForItem(item).quote, "", "Generated heading must yield empty quote");

  // 3b. Selecting genuine body sentence starting with "逐字稿：" + "3.14" -> MUST keep verbatim!
  ctx.window.getSelection = () => ({
    rangeCount: 1, anchorNode: bodyP, focusNode: bodyP,
    getRangeAt: () => ({ cloneContents: () => ({ querySelectorAll: () => [], textContent: bodyP.textContent }) }),
    toString: () => bodyP.textContent,
  });
  const pickedBody = exportsObj.activeQuoteForItem(item);
  assert.equal(pickedBody.quote, "逐字稿：这是我亲口说的原话。3.14是记录圆周率的近似值。", "Genuine body starting with 逐字稿： must NEVER be dropped: " + JSON.stringify(pickedBody));
  assert.equal(pickedBody.field, "transcript");

  // 3c. Cross-heading selection (generated H1 -> genuine body starting with "逐字稿：") -> strips ONLY H1, preserves body!
  ctx.window.getSelection = () => ({
    rangeCount: 1, anchorNode: genH1, focusNode: bodyP,
    getRangeAt: () => ({
      cloneContents: () => {
        const nodes = [
          { className: "generated-heading", textContent: "逐字稿：极地观测", removed: false, remove(){ this.removed = true; } },
          { className: "", textContent: bodyP.textContent, removed: false, remove(){ this.removed = true; } },
        ];
        return {
          querySelectorAll: (sel) => sel.includes(".generated-heading") ? [nodes[0]] : [],
          get textContent() { return nodes.filter(n => !n.removed).map(n => n.textContent).join("\n"); },
        };
      },
    }),
    toString: () => "逐字稿：极地观测\n" + bodyP.textContent,
  });
  const pickedCross = exportsObj.activeQuoteForItem(item);
  assert.equal(pickedCross.quote, bodyP.textContent, "Cross selection must strip only generated H1 and keep body starting with 逐字稿：: " + JSON.stringify(pickedCross));

  // 3d. Unselected fallback when line 2 genuinely starts with "逐字稿：" -> MUST NOT be dropped!
  ctx.window.getSelection = undefined;
  const fb = exportsObj.activeQuoteForItem(item);
  assert.equal(fb.quote, bodyP.textContent, "Fallback must skip line-1 generated heading and keep line-2 body starting with 逐字稿：: " + JSON.stringify(fb));

  // 3e. Personal note citation must stay separately labeled
  const noteCite = exportsObj.formatCitation(item, "我的私人笔记", "personal_note");
  assert(noteCite.startsWith("【个人笔记】我的私人笔记"), noteCite);

  // === Item 4: 350ms slow preference write + 80ms late typing + status/disk parity + failure non-lying ===
  exportsObj.setupReader();
  prefDelayMs = 350;
  itemDelayMs = 20;
  disk.note = "";
  disk.prefs = { lang: "zh", theme: "light" };
  exportsObj.state.activeItem = { id: 4, is_read: false, personal_note: "", tags: [] };
  exportsObj.state.draft = { id: 4, changes: {} };
  elements.get("personal-note").value = "入冬观测";
  elements.get("personal-note").oninput({ target: elements.get("personal-note") });
  exportsObj.persistPreference({ theme: "dark" });

  const tStart = Date.now();
  const quitP = ctx.window.__iclipFlushBeforeQuit();
  let midStatus = "";
  setTimeout(() => {
    elements.get("personal-note").value = "入冬观测霜";
    elements.get("personal-note").oninput({ target: elements.get("personal-note") });
    midStatus = elements.get("note-status").textContent;
  }, 80);
  const res = await quitP;
  const elapsed = Date.now() - tStart;
  assert.equal(res, "saved", "Must return saved after both prefs and 80ms late note persist, got " + res);
  assert(elapsed >= 330, "Must wait full 350ms pref write, elapsed=" + elapsed);
  assert.equal(disk.note, "入冬观测霜", "Disk note must equal final editor text");
  assert.equal(disk.prefs.theme, "dark", "Disk prefs must equal dark");
  assert.equal(elements.get("personal-note").value, disk.note);
  assert.equal(Object.keys(exportsObj.state.draft.changes).length, 0);
  assert.notEqual(midStatus, "", "Intermediate status must be populated");

  // 4b. Failure non-lying: slow pref fails (500) during 80ms late typing -> MUST return error:, never saved!
  failNextPref = true;
  elements.get("personal-note").value = "入冬观测霜雪";
  elements.get("personal-note").oninput({ target: elements.get("personal-note") });
  exportsObj.persistPreference({ lang: "en" });
  const failRes = await ctx.window.__iclipFlushBeforeQuit();
  assert(failRes.startsWith("error:"), "Failed slow pref must NOT lie as saved/clean, got " + failRes);
  assert.equal(elements.get("personal-note").value, "入冬观测霜雪", "Unsaved edit must remain in editor for retry");
  // Retry succeeds and persists both
  const retryRes = await ctx.window.__iclipFlushBeforeQuit();
  assert.equal(retryRes, "saved", "Retry after fault clears must return saved, got " + retryRes);
  assert.equal(disk.note, "入冬观测霜雪");
  assert.equal(disk.prefs.lang, "en");

  console.log("R4_NODE_ITEMS_3_4_OK");
})().catch(err => { console.error(err); process.exit(1); });
"""
        proc = subprocess.run(["node", "-e", program, str(app_js)], capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, f"Node test failed:\nstdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertIn("R4_NODE_ITEMS_3_4_OK", proc.stdout)

    def test_5_strict_sqlite_and_webkit_localstorage_audit(self) -> None:
        self.assertTrue(
            hasattr(outer_verifier, "audit_run_sqlite_files"),
            "scripts/verify_iclip_sandbox.py must expose strict audit_run_sqlite_files()",
        )
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp).resolve()
            fake_home = run_dir / "FakeHome"
            lib_dir = fake_home / "IsolatedLib"
            lib_dir.mkdir(parents=True)
            biz_db = lib_dir / "favbrain.sqlite3"
            with contextlib.closing(sqlite3.connect(biz_db)) as conn:
                conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY)")
                conn.commit()

            wk_ls = (
                fake_home
                / "Library"
                / "WebKit"
                / "io.github.woshiniudunisaac.iclip"
                / "WebsiteData"
                / "Default"
                / "hashA"
                / "hashA"
                / "LocalStorage"
                / "localstorage.sqlite3"
            )
            wk_ls.parent.mkdir(parents=True)
            with contextlib.closing(sqlite3.connect(wk_ls)) as conn:
                conn.execute("CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB NOT NULL)")
                conn.execute("INSERT INTO ItemTable VALUES ('clipbrain_lang', X'7a006800')")
                conn.execute("INSERT INTO ItemTable VALUES ('clipbrain_theme', X'6400610072006b00')")
                conn.commit()

            # Valid case: 1 business DB + audited WebKit localstorage.sqlite3 with only allowed table & keys
            audit = outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
            self.assertEqual(audit["business_db"], str(biz_db))
            self.assertEqual(len(audit["webkit_localstorage_dbs"]), 1)
            self.assertEqual(audit["webkit_localstorage_dbs"][0]["tables"], ["ItemTable"])
            self.assertEqual(sorted(audit["webkit_localstorage_dbs"][0]["keys"]), ["clipbrain_lang", "clipbrain_theme"])

            # Bad case 1: Unknown sqlite3 file inside WebKit directory MUST be blocked (no whole-dir ignore!)
            sneaky = fake_home / "Library" / "WebKit" / "io.github.woshiniudunisaac.iclip" / "sneaky.sqlite3"
            with contextlib.closing(sqlite3.connect(sneaky)) as conn:
                conn.execute("CREATE TABLE t (id INTEGER)")
                conn.commit()
            with self.assertRaises(AssertionError, msg="Unknown sqlite3 inside WebKit dir must fail audit"):
                outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
            sneaky.unlink()

            # Bad case 2: Unknown key inside ItemTable MUST be blocked
            with contextlib.closing(sqlite3.connect(wk_ls)) as conn:
                conn.execute("INSERT INTO ItemTable VALUES ('unexpected_key', X'31')")
                conn.commit()
            with self.assertRaises(AssertionError, msg="Unexpected key in WebKit ItemTable must fail audit"):
                outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
            with contextlib.closing(sqlite3.connect(wk_ls)) as conn:
                conn.execute("DELETE FROM ItemTable WHERE key = 'unexpected_key'")
                conn.commit()

            # Bad case 3: Unknown table inside localstorage.sqlite3 MUST be blocked
            with contextlib.closing(sqlite3.connect(wk_ls)) as conn:
                conn.execute("CREATE TABLE ExtraTable (x TEXT)")
                conn.commit()
            with self.assertRaises(AssertionError, msg="Unexpected table in WebKit localstorage must fail audit"):
                outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)


if __name__ == "__main__":
    unittest.main()
