"""Desktop release compatibility, legacy library protection, preferences, and window lifecycle tests.
IO: temporary isolated fixtures, loopback HTTP, no GUI. Docs: docs/iclip-mac.md and docs/guide.md.
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from favbrain import __version__, mac_window
from favbrain.config import AppConfig, setting
from favbrain.storage import Storage
from scripts.build_desktop import build_args, detect_min_macos_version


def _dir_snapshot(root: Path) -> dict[str, tuple[str, int]]:
    snap: dict[str, tuple[str, int]] = {}
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root))
        if p.is_symlink():
            snap[rel] = (f"symlink:{os.readlink(p)}", 0)
        elif p.is_file():
            st = p.stat()
            snap[rel] = (hashlib.sha256(p.read_bytes()).hexdigest(), st.st_mtime_ns)
        elif p.is_dir():
            snap[rel] = ("dir", 0)
    return snap


class DesktopTests(unittest.TestCase):
    def test_installed_names_share_entry(self) -> None:
        project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text("utf-8"))["project"]
        self.assertEqual((project["name"], project["version"], project["dependencies"]), ("clipbrain", __version__, []))
        for command in ("clipbrain", "favbrain"):
            self.assertEqual(project["scripts"][command], "favbrain.cli:main")

    def test_empty_existing_and_explicit_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), patch("favbrain.config.load_dotenv"):
            root = Path(tmp).resolve()
            with patch.object(Path, "home", return_value=root):
                self.assertEqual(AppConfig.from_env().data_dir, root / ".clipbrain")
                old = Storage(AppConfig(root / ".favbrain"))
                old.upsert_item(url="https://example.org/old")
                self.assertEqual(Storage(AppConfig.from_env()).count_items(), 1)
                (root / ".clipbrain").mkdir()
                self.assertEqual(AppConfig.from_env().data_dir, root / ".clipbrain")
                os.environ.update(FAVBRAIN_HOME=str(root / "old"), FAVBRAIN_BASE_URL="old")
                self.assertEqual(AppConfig.from_env().data_dir, root / "old")
                self.assertEqual(setting("BASE_URL"), "old")
                os.environ.update(CLIPBRAIN_HOME=str(root / "new"), CLIPBRAIN_BASE_URL="new")
                self.assertEqual(setting("BASE_URL"), "new")
                self.assertEqual(AppConfig.from_env().data_dir, root / "new")
                self.assertEqual(AppConfig.from_env(root).data_dir, root)

    def test_iclip_default_dir_is_isolated_and_never_falls_back(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp).resolve()
            (fake_home / ".favbrain").mkdir()
            (fake_home / ".clipbrain").mkdir()
            default_dir = mac_window.default_iclip_data_dir(home=fake_home)
            self.assertNotEqual(default_dir, fake_home / ".favbrain")
            self.assertNotEqual(default_dir, fake_home / ".clipbrain")
            if sys.platform == "darwin":
                self.assertEqual(
                    default_dir,
                    fake_home / "Library" / "Application Support" / mac_window.BUNDLE_ID,
                )

    def test_pre_storage_guard_protects_legacy_libraries_byte_for_byte(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp).resolve()

            # Fixture 1: Legacy Preview library with .favbrain-library + desktop.sqlite3
            preview_dir = fake_home / "CustomFavBrainLibrary"
            preview_dir.mkdir()
            (preview_dir / ".favbrain-library").write_text('{"app":"FavBrain Preview"}\n', encoding="utf-8")
            with contextlib.closing(sqlite3.connect(preview_dir / "desktop.sqlite3")) as conn:
                conn.execute("CREATE TABLE items (id TEXT PRIMARY KEY, title TEXT)")
                conn.execute("INSERT INTO items VALUES ('1', 'Legacy Item')")
                conn.commit()
            preview_before = _dir_snapshot(preview_dir)

            # Fixture 2: Legacy Preview App Support bundle dir (com.favbrain.preview.sync32)
            preview_app_support = fake_home / "Library" / "Application Support" / "com.favbrain.preview.sync32"
            preview_app_support.mkdir(parents=True)
            (preview_app_support / "desktop_config.json").write_text('{"library_path":"custom"}\n', encoding="utf-8")
            app_support_before = _dir_snapshot(preview_app_support)

            # Fixture 3: Third-party iClip (iclipapp.com) App Support dir
            third_party_iclip = fake_home / "Library" / "Application Support" / "iClip"
            third_party_iclip.mkdir(parents=True)
            (third_party_iclip / "clips.dat").write_bytes(b"third-party-clipboard-data")
            third_party_before = _dir_snapshot(third_party_iclip)

            # Fixture 4: Unmanaged favbrain.sqlite3 (without .iclip-library marker)
            unmanaged_dir = fake_home / "UnmanagedCore"
            Storage(AppConfig(unmanaged_dir)).upsert_item(url="https://example.org/legacy")
            unmanaged_before = _dir_snapshot(unmanaged_dir)

            # Fixture 5: Symlink alias pointing to legacy Preview dir
            alias_link = fake_home / "innocent-looking-alias"
            alias_link.symlink_to(preview_dir)

            # Fixture 6: ~/.favbrain and ~/.clipbrain
            dot_fav = fake_home / ".favbrain"
            dot_clip = fake_home / ".clipbrain"
            dot_fav.mkdir()
            dot_clip.mkdir()

            blocked_targets = [
                preview_dir,
                preview_dir / "subdir",
                preview_app_support,
                third_party_iclip,
                unmanaged_dir,
                alias_link,
                dot_fav,
                dot_clip,
            ]
            for target in blocked_targets:
                with self.assertRaises(mac_window.ProtectedLibraryError, msg=f"Should block {target}"):
                    mac_window.validate_iclip_data_dir(target, home=fake_home)

            # Verify ZERO byte or mtime changes across all legacy fixtures
            self.assertEqual(_dir_snapshot(preview_dir), preview_before)
            self.assertEqual(_dir_snapshot(preview_app_support), app_support_before)
            self.assertEqual(_dir_snapshot(third_party_iclip), third_party_before)
            self.assertEqual(_dir_snapshot(unmanaged_dir), unmanaged_before)

            # Verify read-only inspector reads legacy fixture without modifying a single byte
            info = mac_window.inspect_legacy_library(preview_dir)
            self.assertEqual(info["kind"], "preview_desktop")
            self.assertTrue(info["readable"])
            self.assertEqual(info["item_count"], 1)
            self.assertEqual(_dir_snapshot(preview_dir), preview_before)

    def test_window_uses_real_server_shared_assets_preferences_and_shuts_down(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = AppConfig(Path(tmp) / "iclip-isolated")
            mock = Mock()
            captured_url: list[str] = []

            def check_window(title: str, url: str, **options: object) -> Mock:
                self.assertEqual(title, "iClip")
                self.assertTrue(options.get("resizable"))
                self.assertEqual(options.get("min_size"), (860, 620))
                self.assertRegex(url, r"^http://127\.0\.0\.1:\d+/\?desktop=1$")
                captured_url.append(url)
                with urlopen(url, timeout=3) as res:
                    self.assertEqual(res.read(), (Path(mac_window.__file__).parent / "web/index.html").read_bytes())

                base = url.split("/?")[0]
                with urlopen(f"{base}/api/workspace", timeout=3) as res:
                    ws = json.loads(res.read().decode("utf-8"))
                self.assertEqual(ws["app_name"], "iClip")
                self.assertNotIn("mcp", ws)
                with urlopen(f"{base}/api/mcp-config", timeout=3) as res:
                    config = json.loads(json.load(res)["mcp"])["mcpServers"]["clipbrain"]
                self.assertIn(ws["home"], config["args"])
                self.assertNotIn("--allow-write", config["args"])
                self.assertEqual(ws["brand_subtitle"], "by Isaac")
                self.assertEqual(ws["brand_full"], "iClip by Isaac")
                self.assertEqual(ws["bundle_id"], mac_window.BUNDLE_ID)
                self.assertEqual(ws["default_lang"], "zh")

                # Persist language and theme via /api/preferences
                req = Request(
                    f"{base}/api/preferences",
                    data=json.dumps({"lang": "zh", "theme": "dark"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="PATCH",
                )
                with urlopen(req, timeout=3) as res:
                    prefs = json.loads(res.read().decode("utf-8"))["preferences"]
                self.assertEqual(prefs, {"lang": "zh", "theme": "dark"})
                return Mock()

            mock.create_window.side_effect = check_window
            with patch.dict(sys.modules, webview=mock):
                self.assertEqual(mac_window.launch(config, no_activate=True), 0)
            mock.start.assert_called_once_with(private_mode=True)
            self.assertTrue((config.data_dir / mac_window.LIBRARY_MARKER).is_file())
            self.assertEqual(Storage(config).count_items(), 0)

            # Port must be closed immediately after exit
            with self.assertRaises(OSError):
                urlopen(captured_url[0], timeout=2)

            # Re-opening the same isolated library must preserve persisted preferences
            with mac_window.desktop_server(config, validate_isolated=True) as url2:
                base2 = url2.split("/?")[0]
                with urlopen(f"{base2}/api/workspace", timeout=3) as res:
                    ws2 = json.loads(res.read().decode("utf-8"))
                self.assertEqual(ws2["preferences"], {"lang": "zh", "theme": "dark"})

            with patch.object(sys, "platform", "darwin"):
                args = build_args()
                self.assertIn(mac_window.BUNDLE_ID, args)
                self.assertIn("iClip", args)
                self.assertIn("--collect-data", args)

    def test_preferences_pane_sizes_validation_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = AppConfig(Path(tmp) / "iclip-pane-prefs")
            with mac_window.desktop_server(config, validate_isolated=True) as url:
                base = url.split("/?")[0]
                req = Request(
                    f"{base}/api/preferences",
                    data=json.dumps({
                        "pane_sizes": {
                            "sidebar": 288,
                            "drawer": 980,
                            "readerRight": 440,
                            "noteHeight": 190,
                            "chatHeight": 310,
                            "lodSplit": 58.4,
                        }
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="PATCH",
                )
                with urlopen(req, timeout=3) as res:
                    prefs = json.loads(res.read().decode("utf-8"))["preferences"]
                self.assertEqual(prefs["pane_sizes"]["sidebar"], 288.0)
                self.assertEqual(prefs["pane_sizes"]["drawer"], 980.0)
                self.assertEqual(prefs["pane_sizes"]["lodSplit"], 58.4)

                # Invalid pane key must be rejected with HTTP 400
                bad_req = Request(
                    f"{base}/api/preferences",
                    data=json.dumps({"pane_sizes": {"unknownKey": 123}}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="PATCH",
                )
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(bad_req, timeout=3)
                self.assertEqual(ctx.exception.code, 400)

                # Empty dict clears persisted pane_sizes cleanly
                clear_req = Request(
                    f"{base}/api/preferences",
                    data=json.dumps({"pane_sizes": {}}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="PATCH",
                )
                with urlopen(clear_req, timeout=3) as res:
                    cleared = json.loads(res.read().decode("utf-8"))["preferences"]
                self.assertNotIn("pane_sizes", cleared)

    def test_detect_min_macos_version_reads_highest_macho_minos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Fake.app"
            bin_dir = app / "Contents" / "MacOS"
            bin_dir.mkdir(parents=True)
            (bin_dir / "one").write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 12)
            (bin_dir / "two").write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 12)

            def fake_run(cmd: list[str], **_kwargs: object) -> Mock:
                target = Path(cmd[-1]).name
                out = "cmd LC_BUILD_VERSION\n  minos 15.0\n" if target == "two" else "cmd LC_BUILD_VERSION\n  minos 12.0\n"
                return Mock(returncode=0, stdout=out)

            with patch.object(sys, "platform", "darwin"), patch("shutil.which", return_value="/usr/bin/otool"), patch(
                "subprocess.run", side_effect=fake_run
            ):
                ver, count = detect_min_macos_version(app)
            self.assertEqual(ver, "15.0")
            self.assertEqual(count, 2)

    def test_packaged_mcp_rejects_abbreviated_flags_cwd_dotenv_and_blank_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp).resolve()
            preview_dir = fake_home / "PreviewFixture"
            preview_dir.mkdir()
            (preview_dir / ".favbrain-library").write_text('{"app":"FavBrain Preview"}\n', encoding="utf-8")
            with contextlib.closing(sqlite3.connect(preview_dir / "desktop.sqlite3")) as conn:
                conn.execute("CREATE TABLE items (id TEXT PRIMARY KEY, title TEXT)")
                conn.execute("INSERT INTO items VALUES ('p1', 'Preview Item')")
                conn.commit()
            preview_before = _dir_snapshot(preview_dir)

            dot_fav = fake_home / ".favbrain"
            Storage(AppConfig(dot_fav)).upsert_item(url="https://example.org/old-fav", title="Old Fav")
            dot_fav_before = _dir_snapshot(dot_fav)

            cwd_dir = fake_home / "WorkDirWithDotEnv"
            cwd_dir.mkdir()
            (cwd_dir / ".env").write_text(
                f"CLIPBRAIN_HOME={preview_dir}\nICLIP_DOTENV_LEAK=should_not_load\n",
                encoding="utf-8",
            )
            req_bytes = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n").encode("utf-8")

            old_cwd = Path.cwd()
            try:
                os.chdir(cwd_dir)
                with patch.object(Path, "home", return_value=fake_home), patch.dict(os.environ, {}, clear=True):
                    # 1. Abbreviated flags (--data, --hom, --data=) MUST be rejected (no second argparse pass)
                    for bad_argv in (
                        ["--data", str(preview_dir), "mcp"],
                        ["--hom", str(preview_dir), "mcp"],
                        [f"--data={preview_dir}", "mcp"],
                        ["--data", str(dot_fav), "mcp", "--allow-write"],
                        ["--data-dir", "   ", "mcp"],
                    ):
                        in_s = io.TextIOWrapper(io.BytesIO(req_bytes), encoding="utf-8")
                        out_s = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
                        with patch.object(sys, "stdin", in_s), patch.object(sys, "stdout", out_s):
                            rc = mac_window.run_bundle_cli(bad_argv, silent=True)
                        self.assertEqual(rc, 2, f"Expected exit 2 for {bad_argv!r}, got {rc}")

                    # 2. Blank ICLIP_HOME MUST fail closed instead of falling back to default directory
                    os.environ["ICLIP_HOME"] = "   "
                    rc_blank = mac_window.run_bundle_cli(["mcp"], silent=True)
                    self.assertEqual(rc_blank, 2)
                    self.assertFalse(mac_window.default_iclip_data_dir(home=fake_home).exists())
                    del os.environ["ICLIP_HOME"]

                    # 3. Normal `iClip mcp` from a directory containing .env MUST NOT read CWD .env
                    in_s = io.TextIOWrapper(io.BytesIO(req_bytes), encoding="utf-8")
                    out_raw = io.BytesIO()
                    out_s = io.TextIOWrapper(out_raw, encoding="utf-8")
                    with patch.object(sys, "stdin", in_s), patch.object(sys, "stdout", out_s):
                        rc_ok = mac_window.run_bundle_cli(["mcp"], silent=True)
                    out_s.flush()
                    self.assertEqual(rc_ok, 0)
                    self.assertNotIn("ICLIP_DOTENV_LEAK", os.environ)
                    self.assertNotIn("CLIPBRAIN_HOME", os.environ)
                    self.assertIn("tools", json.loads(out_raw.getvalue().decode("utf-8").splitlines()[0])["result"])

                    self.assertEqual(_dir_snapshot(preview_dir), preview_before)
                    self.assertEqual(_dir_snapshot(dot_fav), dot_fav_before)
            finally:
                os.chdir(old_cwd)

    def test_unmanaged_core_library_subdirectories_blocked_before_storage_init(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp).resolve()
            old_core = fake_home / "CustomLegacyCore"
            Storage(AppConfig(old_core)).upsert_item(url="https://example.org/custom-old", title="Custom Old")
            old_core_before = _dir_snapshot(old_core)
            req_bytes = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n").encode("utf-8")

            with patch.object(Path, "home", return_value=fake_home), patch.dict(os.environ, {}, clear=True):
                for target in (
                    old_core,
                    old_core / "archive",
                    old_core / "archive" / "notes",
                    old_core / "archive" / "transcripts",
                ):
                    with self.assertRaises(mac_window.ProtectedLibraryError, msg=f"Must reject {target}"):
                        mac_window.validate_iclip_data_dir(target, home=fake_home)
                    in_s = io.TextIOWrapper(io.BytesIO(req_bytes), encoding="utf-8")
                    out_s = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
                    with patch.object(sys, "stdin", in_s), patch.object(sys, "stdout", out_s):
                        rc = mac_window.run_bundle_cli(["--home", str(target), "mcp"], silent=True)
                    self.assertEqual(rc, 2, f"Packaged MCP must reject {target}")

            self.assertEqual(_dir_snapshot(old_core), old_core_before)

    def test_packaged_mcp_entry_enforces_iclip_isolation_and_never_touches_legacy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp).resolve()
            preview_dir = fake_home / "PreviewFixture"
            preview_dir.mkdir()
            (preview_dir / ".favbrain-library").write_text('{"app":"FavBrain Preview"}\n', encoding="utf-8")
            with contextlib.closing(sqlite3.connect(preview_dir / "desktop.sqlite3")) as conn:
                conn.execute("CREATE TABLE items (id TEXT PRIMARY KEY, title TEXT)")
                conn.execute("INSERT INTO items VALUES ('p1', 'Preview Item')")
                conn.commit()
            preview_before = _dir_snapshot(preview_dir)

            dot_fav = fake_home / ".favbrain"
            old_store = Storage(AppConfig(dot_fav))
            old_store.upsert_item(url="https://example.org/legacy-cli", title="Old CLI Item")
            dot_fav_before = _dir_snapshot(dot_fav)

            dot_clip = fake_home / ".clipbrain"
            self.assertFalse(dot_clip.exists())

            with patch.object(Path, "home", return_value=fake_home), patch.dict(os.environ, {}, clear=True):
                # 1. Packaged iClip --data-dir <Preview> mcp must reject BEFORE touching Preview dir
                rc1 = mac_window.run_bundle_cli(["--data-dir", str(preview_dir), "mcp"], silent=True)
                self.assertEqual(rc1, 2)
                self.assertEqual(_dir_snapshot(preview_dir), preview_before)

                # 2. Packaged iClip --data-dir ~/.favbrain mcp --allow-write must reject BEFORE migrating
                rc2 = mac_window.run_bundle_cli(["--data-dir", str(dot_fav), "mcp", "--allow-write"], silent=True)
                self.assertEqual(rc2, 2)
                self.assertEqual(_dir_snapshot(dot_fav), dot_fav_before)

                # 3. Packaged iClip mcp with no path must use isolated iClip dir, NEVER ~/.clipbrain or ~/.favbrain
                req_bytes = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n").encode("utf-8")
                in_stream = io.TextIOWrapper(io.BytesIO(req_bytes), encoding="utf-8")
                out_raw = io.BytesIO()
                out_stream = io.TextIOWrapper(out_raw, encoding="utf-8")
                with patch.object(sys, "stdin", in_stream), patch.object(sys, "stdout", out_stream):
                    rc3 = mac_window.run_bundle_cli(["mcp"], silent=True)
                out_stream.flush()
                self.assertEqual(rc3, 0)
                self.assertFalse(dot_clip.exists(), "Packaged iClip mcp must not create ~/.clipbrain")
                self.assertEqual(_dir_snapshot(dot_fav), dot_fav_before)
                self.assertTrue((mac_window.default_iclip_data_dir(home=fake_home) / mac_window.LIBRARY_MARKER).is_file())
                resp = json.loads(out_raw.getvalue().decode("utf-8").splitlines()[0])
                self.assertIn("tools", resp["result"])

    def test_managed_subpath_symlink_to_legacy_blocked_before_storage_init(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp).resolve()
            preview_dir = fake_home / "PreviewTarget"
            preview_dir.mkdir()
            (preview_dir / ".favbrain-library").write_text('{"app":"FavBrain Preview"}\n', encoding="utf-8")
            preview_before = _dir_snapshot(preview_dir)

            for sub_name in ("archive", "skills", "patterns", "preferences.json", "favbrain.sqlite3-wal"):
                bad_dir = fake_home / f"new-iclip-{sub_name}"
                bad_dir.mkdir()
                (bad_dir / sub_name).symlink_to(preview_dir)
                with self.assertRaises(mac_window.ProtectedLibraryError, msg=f"Should block symlink {sub_name}"):
                    with mac_window.desktop_server(AppConfig(bad_dir), validate_isolated=True, home=fake_home):
                        pass
                self.assertFalse((bad_dir / mac_window.LIBRARY_MARKER).exists())
                self.assertFalse((bad_dir / "favbrain.sqlite3").exists())
                self.assertEqual(_dir_snapshot(preview_dir), preview_before)

    def test_quit_flush_fails_closed_on_webview_error_timeout_or_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctrl = mac_window._MacDesktopController(Mock(uid="master"), AppConfig(Path(tmp)), no_activate=True)

            # Case 1: WKWebView completion handler returns an NSError
            class FakeWebViewError:
                def evaluateJavaScript_completionHandler_(self, script: str, handler: object) -> None:
                    handler(None, "NSError: WebContent process crashed")

            ctrl._browser_view = Mock(webview=FakeWebViewError())
            res_err = ctrl.flush_before_quit_on_main(timeout=0.3)
            self.assertTrue(res_err.startswith("error:"), f"Must fail closed on JS error, got {res_err!r}")

            # Case 2: WKWebView never invokes completion handler (hang / timeout)
            class FakeWebViewHang:
                def evaluateJavaScript_completionHandler_(self, script: str, handler: object) -> None:
                    return

            ctrl._browser_view = Mock(webview=FakeWebViewHang())
            res_timeout = ctrl.flush_before_quit_on_main(timeout=0.15)
            self.assertTrue(res_timeout.startswith("error:"), f"Must fail closed on timeout, got {res_timeout!r}")

            # Case 3: Unexpected / unknown status string must not pass as clean
            class FakeWebViewUnknown:
                def evaluateJavaScript_completionHandler_(self, script: str, handler: object) -> None:
                    handler("unexpected_state", None)

            ctrl._browser_view = Mock(webview=FakeWebViewUnknown())
            res_unknown = ctrl.flush_before_quit_on_main(timeout=0.2)
            self.assertTrue(res_unknown.startswith("error:"), f"Must fail closed on unknown result, got {res_unknown!r}")

            # Case 4: Explicit 'clean' or 'saved' confirmation passes
            class FakeWebViewSaved:
                def evaluateJavaScript_completionHandler_(self, script: str, handler: object) -> None:
                    if "__iclipStartQuitFlush" in script:
                        handler("started", None)
                    else:
                        handler("saved", None)

            ctrl._browser_view = Mock(webview=FakeWebViewSaved())
            self.assertEqual(ctrl.flush_before_quit_on_main(timeout=0.3), "saved")

    def test_concurrent_preferences_patch_preserves_all_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(Path(tmp) / "prefs-concurrent")
            with mac_window.desktop_server(cfg, validate_isolated=True) as url:
                base = url.split("/?")[0]

                def send_patch(payload: dict[str, str]) -> None:
                    req = Request(
                        f"{base}/api/preferences",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="PATCH",
                    )
                    with urlopen(req, timeout=3) as res:
                        self.assertEqual(res.status, 200)

                for round_idx in range(12):
                    send_patch({"lang": "zh", "theme": "light"})
                    barrier = threading.Barrier(2)

                    def worker(payload: dict[str, str]) -> None:
                        barrier.wait()
                        send_patch(payload)

                    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                        f1 = pool.submit(worker, {"lang": "en"})
                        f2 = pool.submit(worker, {"theme": "dark"})
                        f1.result()
                        f2.result()

                    with urlopen(f"{base}/api/preferences", timeout=3) as res:
                        prefs = json.loads(res.read().decode("utf-8"))["preferences"]
                    self.assertEqual(
                        prefs,
                        {"lang": "en", "theme": "dark"},
                        f"Lost concurrent preference update on round {round_idx + 1}: {prefs}",
                    )

    def test_frontend_citation_attribution_read_toggle_and_pref_flush(self) -> None:
        if not shutil.which("node"):
            self.skipTest("Node required for frontend JS unit harness")
        app_js = Path(mac_window.__file__).parent / "web" / "app.js"
        program = r"""
const fs = require("fs"), vm = require("vm"), assert = require("assert/strict");
const source = fs.readFileSync(process.argv[1], "utf8");
// Strip boot() invocation so we can unit-test pure helpers & handlers in isolation.
const harnessSource = source.replace(/boot\(\)\.catch\(error\);\s*$/, "");

const elements = new Map();
function makeEl(id, extra = {}) {
  const listeners = new Map();
  const el = {
    id, value: "", textContent: "", innerHTML: "", hidden: false, disabled: false, open: false,
    dataset: {}, classList: { _s: new Set(), add(c){this._s.add(c)}, remove(c){this._s.delete(c)}, contains(c){return this._s.has(c)}, toggle(c,f){f ? this._s.add(c) : this._s.delete(c)} },
    children: [], firstElementChild: { textContent: "" },
    style: {},
    setAttribute(){}, removeAttribute(){},
    addEventListener(n, fn){ if(!listeners.has(n)) listeners.set(n, []); listeners.get(n).push(fn); },
    dispatch(n, ev = {}){ for (const fn of (listeners.get(n) || [])) fn(ev); },
    click(){ if (this.onclick) this.onclick({}); this.dispatch("click", { target: this }); },
    focus(){}, select(){}, replaceChildren(){}, add(){},
    showModal(){ this.open = true; }, close(){ this.open = false; },
    querySelector(){ return { hidden: false, textContent: "", value: "" }; },
    querySelectorAll(){ return []; },
    contains(){ return false; },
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

const patches = [];
let prefDelayMs = 0;
let prefFail = false;
let itemDelayMs = 0;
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
    body: { append(){} },
    title: "",
    getElementById: id => elements.get(id) || makeEl(id),
    querySelectorAll: () => [],
    querySelector: () => null,
    addEventListener(){},
    createElement: () => ({ value: "", textContent: "", title: "", selected: false }),
  },
  fetch: async (path, opts = {}) => {
    const body = opts.body ? JSON.parse(opts.body) : {};
    if (path === "/api/preferences") {
      if (prefDelayMs) await new Promise(r => setTimeout(r, prefDelayMs));
      if (prefFail) return { ok: false, status: 500, json: async () => ({ error: "disk full" }) };
      patches.push({ path, body });
      return { ok: true, status: 200, json: async () => ({ preferences: body }) };
    }
    if (path.startsWith("/api/items/")) {
      if (itemDelayMs) await new Promise(r => setTimeout(r, itemDelayMs));
      patches.push({ path, method: opts.method, body });
      return { ok: true, status: 200, json: async () => ({ item: { id: 1, ...body } }) };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  },
};
ctx.window = ctx;
const exportsObj = vm.runInNewContext(
  harnessSource + "\n;({ state, formatCitation, activeQuoteForItem, setupReader, syncReadBtn, persistPreference, setTab, openItemModal, highlightBodyMatch })",
  ctx
);

(async () => {
  // 1. BUG-170: Citation attribution must NOT attribute personal_note or summary as author quote
  const item = {
    id: 1, title: "雪山便笺", author: "虚构观测员", platform: "podcast_rss",
    url: "https://example.org/snow-note",
    transcript_md: "# Transcript: 雪山便笺\n\n- `[05:17]` 我们测了两次。-12℃才是正确读数。\n",
    personal_note: "我猜应该换一支温度计。",
    summary: "这是自动摘要文本。",
  };
  const noteCite = exportsObj.formatCitation(item, "我猜应该换一支温度计。", "personal_note");
  assert(noteCite.includes("个人笔记"), "Note citation must explicitly label personal note: " + noteCite);
  assert(!noteCite.startsWith("「我猜应该换一支温度计。」\n——"), "Must not format personal note as author quote: " + noteCite);

  const summaryCite = exportsObj.formatCitation(item, "这是自动摘要文本。", "summary");
  assert(summaryCite.includes("摘要"), "Summary citation must label summary: " + summaryCite);

  const transcriptCite = exportsObj.formatCitation(item, "[05:17] -12℃才是正确读数。", "transcript");
  assert(transcriptCite.includes("「[05:17] -12℃才是正确读数。」"), transcriptCite);
  assert(transcriptCite.includes("雪山便笺｜虚构观测员"), transcriptCite);

  // Generated header "# Transcript: 雪山便笺" must never be returned as fallback quote
  exportsObj.state.activeQuote = "";
  exportsObj.state.activeMatchField = "";
  exportsObj.state.activeSourceKind = "transcript";
  const fallback = exportsObj.activeQuoteForItem({ ...item, transcript_md: "# Transcript: 雪山便笺\n", raw_text: "" });
  assert.equal(fallback.quote, "", "Generated transcript heading must be excluded: " + JSON.stringify(fallback));

  // 2. BUG-173: Reader read button clicked twice must send true then false
  exportsObj.setupReader();
  exportsObj.state.activeItem = { id: 1, is_read: false, personal_note: "", tags: [] };
  exportsObj.state.draft = { id: 1, changes: {} };
  exportsObj.syncReadBtn();
  await elements.get("modal-read-btn").click();
  await new Promise(r => setTimeout(r, 20));
  await elements.get("modal-read-btn").click();
  await new Promise(r => setTimeout(r, 20));
  const readPatches = patches.filter(p => p.path === "/api/items/1" && "is_read" in p.body).map(p => p.body.is_read);
  assert.deepEqual(readPatches, [true, false], "Double-clicking read toggle must send [true, false], got " + JSON.stringify(readPatches));

  // 3. BUG-174: Dual source (transcript_md + raw_text) selects raw_text when match_field==='raw_text'
  exportsObj.state.activeItem = {
    id: 2, title: "双源文章", platform: "web",
    transcript_md: "这是逐字稿内容。",
    raw_text: "这是原文独有的关键句。",
  };
  exportsObj.state.activeMatchField = "raw_text";
  exportsObj.state.activeSourceKind = "raw_text";
  exportsObj.state.activeSearch = "原文独有";
  exportsObj.setTab("raw");
  assert(elements.get("modal-body").innerHTML.includes("原文独有的关键句"), "raw_text match must render raw_text even when transcript_md exists");

  // 4. BUG-175: __iclipFlushBeforeQuit must wait for in-flight preference write (250ms) and report saved/error
  prefDelayMs = 250;
  exportsObj.state.draft = null;
  exportsObj.persistPreference({ theme: "dark" });
  const t0 = Date.now();
  const flushRes = await ctx.window.__iclipFlushBeforeQuit();
  const elapsed = Date.now() - t0;
  assert.equal(flushRes, "saved", "Must wait for in-flight preference save and report saved, got " + flushRes);
  assert(elapsed >= 200, "Must wait until preference PATCH completes, elapsed=" + elapsed);

  prefDelayMs = 20;
  prefFail = true;
  exportsObj.persistPreference({ lang: "en" });
  const failRes = await ctx.window.__iclipFlushBeforeQuit();
  assert(failRes.startsWith("error:"), "Failed preference save must report error on quit flush, got " + failRes);
  prefFail = false;
  exportsObj.state.prefQueue.lastError = null;
  exportsObj.state.prefQueue.changes = {};

  // 5. BUG-170 R2: Selecting generated `# Transcript: 白纸便笺` heading must NOT be treated as author quote
  const headingNode = {
    nodeType: 1, tagName: "H1", textContent: "Transcript: 白纸便笺",
    closest(sel) {
      if (sel.includes(".generated-heading") || sel.includes("h1")) return this;
      if (sel.includes(".md-view")) return { className: "md-view" };
      return null;
    },
  };
  elements.get("modal-body").contains = () => true;
  ctx.window.getSelection = () => ({
    rangeCount: 1,
    anchorNode: headingNode,
    focusNode: headingNode,
    toString: () => "Transcript: 白纸便笺",
  });
  const selGenerated = exportsObj.activeQuoteForItem({
    ...item, transcript_md: "# Transcript: 白纸便笺\n", raw_text: "",
  });
  assert.equal(selGenerated.quote, "", "Selected generated transcript heading must not become author quote: " + JSON.stringify(selGenerated));
  ctx.window.getSelection = undefined;

  // 6. BUG-171 R2: Typing arriving WHILE quit flush awaits a delayed preference PATCH must also be saved before returning 'saved'
  prefDelayMs = 220;
  itemDelayMs = 20;
  exportsObj.state.activeItem = { id: 9, is_read: false, personal_note: "", tags: [] };
  exportsObj.state.draft = { id: 9, changes: {} };
  elements.get("personal-note").value = "入冬观测";
  elements.get("personal-note").oninput({ target: elements.get("personal-note") });
  exportsObj.persistPreference({ theme: "dark" });
  const quitPromise = ctx.window.__iclipFlushBeforeQuit();
  setTimeout(() => {
    elements.get("personal-note").value = "入冬观测霜";
    elements.get("personal-note").oninput({ target: elements.get("personal-note") });
  }, 60);
  const convRes = await quitPromise;
  assert.equal(convRes, "saved", "Converged quit flush must return saved, got " + convRes);
  const notePatches = patches.filter(p => p.path === "/api/items/9" && "personal_note" in p.body).map(p => p.body.personal_note);
  assert.equal(notePatches.at(-1), "入冬观测霜", "Last character typed during pref wait must be persisted: " + JSON.stringify(notePatches));

  // 7. BUG-173 R2: Rapid double-click (20ms apart) under 120ms latency must send [true, false]
  itemDelayMs = 120;
  patches.length = 0;
  exportsObj.state.activeItem = { id: 10, is_read: false, personal_note: "", tags: [] };
  exportsObj.state.draft = { id: 10, changes: {} };
  exportsObj.syncReadBtn();
  elements.get("modal-read-btn").click();
  await new Promise(r => setTimeout(r, 20));
  elements.get("modal-read-btn").click();
  await new Promise(r => setTimeout(r, 340));
  const rapidReadPatches = patches.filter(p => p.path === "/api/items/10" && "is_read" in p.body).map(p => p.body.is_read);
  assert.deepEqual(rapidReadPatches, [true, false], "Rapid double-click under slow network must send [true, false], got " + JSON.stringify(rapidReadPatches));

  // 8. BUG-174 R2: Multi-word query must highlight full match / actual quote paragraph, not first partial match
  const p1 = { textContent: "[00:01] 地表温度记录与结冰无关。", classList: { _s: new Set(), add(c){ this._s.add(c); }, contains(c){ return this._s.has(c); } } };
  const p2 = { textContent: "[06:27] 地表温度记录到达临界点。", classList: { _s: new Set(), add(c){ this._s.add(c); }, contains(c){ return this._s.has(c); } } };
  const fakeBody = { querySelectorAll: () => [p1, p2] };
  const hitEl = exportsObj.highlightBodyMatch(fakeBody, "地表温度记录 临界点", "[06:27] 地表温度记录到达临界点。");
  assert.equal(hitEl, p2, "Multi-word query must highlight full quote paragraph (p2), not partial match (p1)");
  assert(p2.classList.contains("match-hit") && !p1.classList.contains("match-hit"));

  console.log("JS_HARNESS_OK");
})().catch(err => { console.error(err); process.exit(1); });
"""
        proc = subprocess.run(["node", "-e", program, str(app_js)], capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, f"Node harness failed:\nstdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertIn("JS_HARNESS_OK", proc.stdout)

    def test_m1_fail_closed_blocks_plain_nested_legacy_nonempty_and_marked_tampered_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp).resolve()
            req_bytes = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n").encode("utf-8")

            def _make_preview(path: Path) -> None:
                path.mkdir(parents=True, exist_ok=True)
                (path / ".favbrain-library").write_text('{"app":"FavBrain Preview"}\n', encoding="utf-8")
                with contextlib.closing(sqlite3.connect(path / "desktop.sqlite3")) as conn:
                    conn.execute("CREATE TABLE items (id TEXT PRIMARY KEY, title TEXT)")
                    conn.execute("INSERT INTO items VALUES ('p1', 'Preview Item')")
                    conn.commit()

            # 1. Plain (non-symlink) Preview library inside <parent>/archive, /skills, /patterns, /deep/old
            cases: list[tuple[str, Path]] = []
            for label, rel in (
                ("plain-archive", Path("archive")),
                ("plain-skills", Path("skills")),
                ("plain-patterns", Path("patterns")),
                ("plain-deep", Path("archive") / "nested-old"),
            ):
                parent = fake_home / f"parent-{label}"
                _make_preview(parent / rel)
                cases.append((label, parent))

            # 2. Arbitrary unrecognized non-empty user folder (must never be auto-claimed)
            unrecognized = fake_home / "unrecognized-user-dir"
            unrecognized.mkdir()
            (unrecognized / "readme.txt").write_text("do not claim\n", encoding="utf-8")
            cases.append(("unrecognized-nonempty", unrecognized))

            # 3. Already-owned iClip directory tampered with a plain embedded legacy library under archive/
            tampered = fake_home / "owned-then-tampered"
            mac_window.ensure_iclip_data_dir(tampered, home=fake_home)
            _make_preview(tampered / "archive" / "embedded-legacy")
            cases.append(("owned-tampered-archive", tampered))

            # 4. Already-owned iClip directory tampered with a nested legacy dir at root
            tampered_root = fake_home / "owned-tampered-root"
            mac_window.ensure_iclip_data_dir(tampered_root, home=fake_home)
            _make_preview(tampered_root / "old-preview")
            cases.append(("owned-tampered-root", tampered_root))

            with patch.object(Path, "home", return_value=fake_home), patch.dict(os.environ, {}, clear=True):
                for label, target in cases:
                    before = _dir_snapshot(target)
                    before_mtime = target.stat().st_mtime_ns
                    with patch("favbrain.mac_window.Storage") as mock_storage:
                        with self.assertRaises(mac_window.ProtectedLibraryError, msg=f"[{label}] validate must reject"):
                            mac_window.validate_iclip_data_dir(target, home=fake_home)
                        for mcp_argv in (
                            ["mcp", "--home", str(target)],
                            ["mcp", "--home", str(target), "--allow-write"],
                        ):
                            in_s = io.TextIOWrapper(io.BytesIO(req_bytes), encoding="utf-8")
                            out_s = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
                            with patch.object(sys, "stdin", in_s), patch.object(sys, "stdout", out_s):
                                rc = mac_window.run_bundle_cli(mcp_argv, silent=True)
                            self.assertEqual(rc, 2, f"[{label}] {mcp_argv!r} must exit 2, got {rc}")
                        self.assertEqual(mock_storage.call_count, 0, f"[{label}] Storage must not be called")
                    self.assertEqual(_dir_snapshot(target), before, f"[{label}] tree/content mutated")
                    self.assertEqual(target.stat().st_mtime_ns, before_mtime, f"[{label}] root mtime mutated")

                # 5. Unreadable target directory & unreadable managed subdir must fail closed with 0 writes
                if hasattr(os, "geteuid") and os.geteuid() != 0:
                    unreadable = fake_home / "unreadable-target"
                    unreadable.mkdir()
                    (unreadable / "hidden.txt").write_text("x", encoding="utf-8")
                    owned_unreadable_sub = fake_home / "owned-unreadable-sub"
                    mac_window.ensure_iclip_data_dir(owned_unreadable_sub, home=fake_home)
                    (owned_unreadable_sub / "archive").mkdir()
                    try:
                        os.chmod(unreadable, 0o000)
                        os.chmod(owned_unreadable_sub / "archive", 0o000)
                        with self.assertRaises(mac_window.ProtectedLibraryError):
                            mac_window.validate_iclip_data_dir(unreadable, home=fake_home)
                        with self.assertRaises(mac_window.ProtectedLibraryError):
                            mac_window.validate_iclip_data_dir(owned_unreadable_sub, home=fake_home)
                    finally:
                        os.chmod(unreadable, 0o700)
                        os.chmod(owned_unreadable_sub / "archive", 0o700)

                # 6. `clipbrain desktop --home <plain-archive-parent>` shares the exact same guard
                from favbrain import cli as fb_cli

                plain_parent = fake_home / "parent-plain-archive"
                before_cli = _dir_snapshot(plain_parent)
                rc_cli_desk = fb_cli.main(["desktop", "--home", str(plain_parent), "--no-activate"])
                self.assertEqual(rc_cli_desk, 2)
                self.assertEqual(_dir_snapshot(plain_parent), before_cli)

                # 7. Strictly empty existing directory AND valid clean owned library MUST still succeed!
                empty_dir = fake_home / "strictly-empty-ok"
                empty_dir.mkdir()
                resolved = mac_window.ensure_iclip_data_dir(empty_dir, home=fake_home)
                self.assertEqual(resolved, empty_dir.resolve())
                self.assertTrue((empty_dir / mac_window.LIBRARY_MARKER).is_file())
                # Re-opening the valid owned library must succeed cleanly
                self.assertEqual(mac_window.validate_iclip_data_dir(empty_dir, home=fake_home), empty_dir.resolve())

    def test_m3_packaged_cli_rejects_missing_value_and_ambiguous_flags_with_zero_cwd_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp).resolve()
            cwd_dir = fake_home / "CleanCwd"
            cwd_dir.mkdir()
            req_bytes = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n").encode("utf-8")
            bad_cases = [
                ["mcp", "--home", "--allow-write"],
                ["mcp", "--data-dir", "--provider=mock"],
                ["mcp", "--provider", "--home=unused"],
                ["mcp", "--provider", "invalid-provider"],
                ["mcp", "--home"],
                ["--data-dir", "mcp"],
                ["--home", "mcp"],
                ["--home", "--no-activate"],
                ["mcp", "--home", str(fake_home / "a"), "--home", str(fake_home / "b")],
                ["--allow-write"],
                ["mcp", "--no-activate"],
            ]
            old_cwd = Path.cwd()
            try:
                os.chdir(cwd_dir)
                with patch.object(Path, "home", return_value=fake_home), patch.dict(
                    os.environ, {"ICLIP_HOME": str(fake_home / "isolated-env")}, clear=True
                ):
                    for argv in bad_cases:
                        in_s = io.TextIOWrapper(io.BytesIO(req_bytes), encoding="utf-8")
                        out_s = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
                        with patch.object(sys, "stdin", in_s), patch.object(sys, "stdout", out_s):
                            rc = mac_window.run_bundle_cli(argv, silent=True)
                        self.assertEqual(rc, 2, f"Expected exit 2 for {argv!r}, got {rc}")
                    self.assertEqual(list(cwd_dir.iterdir()), [], f"CWD polluted: {list(cwd_dir.iterdir())}")
                    self.assertFalse((fake_home / "isolated-env").exists(), "Must not touch ICLIP_HOME on bad argv")
                    self.assertFalse(mac_window.default_iclip_data_dir(home=fake_home).exists())
            finally:
                os.chdir(old_cwd)

    def test_m4_m5_chinese_heading_cross_selection_and_raf_independent_scroll(self) -> None:
        if not shutil.which("node"):
            self.skipTest("Node required for frontend JS unit harness")
        # Also verify backend _extract_match_quote handles first-line Chinese/English generated heading vs body
        q1, f1, _ = Storage._extract_match_quote("雪山札记", [("transcript", "# 逐字稿：雪山札记\n\n- `[05:17]` -12℃才是正确读数。\n"), ("title", "雪山札记")])
        self.assertEqual((q1, f1), ("雪山札记", "title"))
        q2, f2, _ = Storage._extract_match_quote("这是原话", [("transcript", "# 逐字稿：雪山札记\n- `[05:17]` 逐字稿：这是原话。3.14是近似值。\n")])
        self.assertEqual(f2, "transcript")
        self.assertIn("逐字稿：这是原话", q2)
        q3, f3, _ = Storage._extract_match_quote("作者标题", [("raw_text", "# 逐字稿：作者标题\n正文。\n")])
        self.assertEqual(f3, "raw_text")

        app_js = Path(mac_window.__file__).parent / "web" / "app.js"
        program = r"""
const fs = require("fs"), vm = require("vm"), assert = require("assert/strict");
const source = fs.readFileSync(process.argv[1], "utf8");
const harnessSource = source.replace(/boot\(\)\.catch\(error\);\s*$/, "");

const elements = new Map();
function makeEl(id, extra = {}) {
  const el = {
    id, value: "", textContent: "", innerHTML: "", hidden: false, disabled: false, open: false,
    scrollTop: 0, scrollHeight: 0, clientHeight: 0,
    dataset: {}, classList: { _s: new Set(), add(c){this._s.add(c)}, remove(c){this._s.delete(c)}, contains(c){return this._s.has(c)} },
    children: [], firstElementChild: { textContent: "" }, style: {},
    setAttribute(){}, removeAttribute(){}, addEventListener(){},
    showModal(){ this.open = true; }, close(){ this.open = false; },
    querySelector(){ return null; }, querySelectorAll(){ return []; }, contains(){ return false; },
    ...extra,
  };
  elements.set(id, el);
  return el;
}
for (const id of ["detail-modal","modal-body","personal-note","tags","search-input","quote-bar"]) makeEl(id);

let rafCallbacks = [];
const ctx = {
  console, setTimeout, clearTimeout, URL, URLSearchParams, Promise, JSON, Object, Array, RegExp, Error, String, Number, Boolean, Math, Date,
  // Suspended rAF: stores callbacks and NEVER invokes them (simulates occluded/hidden WKWebView!)
  requestAnimationFrame(cb) { rafCallbacks.push(cb); return rafCallbacks.length; },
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
  },
  fetch: async () => ({ ok: true, status: 200, json: async () => ({}) }),
};
ctx.window = ctx;
const exportsObj = vm.runInNewContext(
  harnessSource + "\n;({ state, renderSafeMarkdown, activeQuoteForItem, formatCitation, scrollMatchIntoView })",
  ctx
);

// M4a: Real renderSafeMarkdown() MUST mark Chinese & English leading generated transcript headings
for (const heading of ["# 逐字稿：雪山札记", "# 逐字稿: 雪山札记", "# 逐字稿", "# 逐字稿（第一期）", "# Transcript: 白纸便笺", "# Transcript"]) {
  const html = exportsObj.renderSafeMarkdown(heading + "\n\n- `[05:17]` -12℃才是正确读数。", { isTranscript: true });
  assert(html.includes('class="generated-heading"'), `Missing .generated-heading for ${heading}: ${html}`);
}
// Non-transcript raw_text heading MUST NOT be stripped as generated transcript heading
const rawHtml = exportsObj.renderSafeMarkdown("# 逐字稿：作者自写标题\n\n正文", { isTranscript: false });
assert(!rawHtml.includes('class="generated-heading"'), "raw_text heading must not be marked generated-heading: " + rawHtml);
// Body line starting later or '# 逐字稿1' MUST NOT be marked generated-heading
const nonGenHtml = exportsObj.renderSafeMarkdown("# 逐字稿1\n\n正文", { isTranscript: true });
assert(!nonGenHtml.includes('class="generated-heading"'), "# 逐字稿1 must not falsely match: " + nonGenHtml);

// M4b: Selecting ONLY Chinese generated heading from REAL parsed HTML attributes -> quote must be ""
const bodyEl = elements.get("modal-body");
const zhHtml = exportsObj.renderSafeMarkdown("# 逐字稿：雪山札记\n\n- `[05:17]` -12℃才是正确读数。", { isTranscript: true });
const h1HasGenClass = /<h1[^>]*class="[^"]*generated-heading/.test(zhHtml);
const realH1 = {
  nodeType: 1, tagName: "H1", textContent: "逐字稿：雪山札记",
  closest(sel) {
    if (sel.includes(".generated-heading")) return h1HasGenClass ? this : null;
    if (sel.includes(".md-view")) return { className: "md-view" };
    return null;
  },
};
const realLi = {
  nodeType: 1, tagName: "LI", textContent: "[05:17] -12℃才是正确读数。",
  closest(sel) {
    if (sel.includes(".md-view")) return { className: "md-view" };
    return null;
  },
};
bodyEl.contains = () => true;
elements.get("detail-modal").dataset.tab = "raw";
exportsObj.state.activeQuote = "";
exportsObj.state.activeMatchField = "";
exportsObj.state.activeSourceKind = "transcript";
const item = { id: 1, title: "雪山札记", author: "观测员", platform: "podcast_rss", url: "https://notes.example.org/zh", transcript_md: "# 逐字稿：雪山札记\n- `[05:17]` -12℃才是正确读数。\n", raw_text: "" };

ctx.window.getSelection = () => ({
  rangeCount: 1,
  anchorNode: realH1,
  focusNode: realH1,
  toString: () => "逐字稿：雪山札记",
});
const onlyZhHeading = exportsObj.activeQuoteForItem(item);
assert.equal(onlyZhHeading.quote, "", "Chinese generated heading must not be quoted: " + JSON.stringify(onlyZhHeading));

// M4c: Cross-heading selection (anchor inside generated H1, focus inside real LI) must strip heading and keep verbatim quote!
ctx.window.getSelection = () => ({
  rangeCount: 1,
  anchorNode: realH1,
  focusNode: realLi,
  getRangeAt: () => ({
    cloneContents: () => {
      const nodes = [
        { className: "generated-heading", textContent: "逐字稿：雪山札记", removed: false, remove() { this.removed = true; } },
        { className: "", textContent: "[05:17] -12℃才是正确读数。", removed: false, remove() { this.removed = true; } },
      ];
      return {
        querySelectorAll: (sel) => sel.includes(".generated-heading") ? [nodes[0]] : [],
        get textContent() { return nodes.filter(n => !n.removed).map(n => n.textContent).join("\n"); },
      };
    },
  }),
  toString: () => "逐字稿：雪山札记\n[05:17] -12℃才是正确读数。",
});
const crossPicked = exportsObj.activeQuoteForItem(item);
assert.equal(crossPicked.quote, "[05:17] -12℃才是正确读数。", "Cross-heading selection must keep verbatim body and drop generated heading: " + JSON.stringify(crossPicked));
assert.equal(crossPicked.field, "transcript");
ctx.window.getSelection = undefined;

// M5: scrollMatchIntoView MUST scroll synchronously even when requestAnimationFrame NEVER fires (0 frames!)
rafCallbacks = [];
const scrollBody = {
  scrollTop: 0,
  scrollHeight: 3835,
  clientHeight: 500,
  contains(n) { return n === hitNode; },
  getBoundingClientRect() { return { top: 100, bottom: 600, height: 500 }; },
  querySelector(sel) { return sel === ".match-hit" ? hitNode : null; },
  addEventListener() {},
};
const hitNode = {
  getBoundingClientRect() {
    const top = 100 + 3600 - scrollBody.scrollTop;
    return { top, bottom: top + 36, height: 36 };
  },
  scrollIntoView() {
    scrollBody.scrollTop = 3368;
  },
};
exportsObj.scrollMatchIntoView(scrollBody);
assert(scrollBody.scrollTop > 3000, `scrollMatchIntoView must scroll WITHOUT waiting on rAF (got scrollTop=${scrollBody.scrollTop}, pending rAF=${rafCallbacks.length})`);
const afterBody = scrollBody.getBoundingClientRect();
const afterHit = hitNode.getBoundingClientRect();
assert(afterHit.top >= afterBody.top && afterHit.bottom <= afterBody.bottom, `Hit must be inside viewport immediately: ${JSON.stringify({afterBody, afterHit})}`);

console.log("M4_M5_OK");
"""
        proc = subprocess.run(["node", "-e", program, str(app_js)], capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, f"M4/M5 Node harness failed:\nstdout={proc.stdout}\nstderr={proc.stderr}")
        self.assertIn("M4_M5_OK", proc.stdout)

    def test_m6_verifier_failure_sets_nonzero_exit_code(self) -> None:
        from favbrain import _mac_verify

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            data_dir = Path(tmp) / "lib"
            ctrl = mac_window._MacDesktopController(Mock(uid="master"), AppConfig(data_dir), no_activate=True)
            fake_app = Mock()
            fake_appkit = Mock()
            fake_appkit.NSApplication.sharedApplication.return_value = fake_app
            fake_apphelper = Mock()
            fake_apphelper.callAfter.side_effect = lambda fn: fn()
            with patch.dict(sys.modules, AppKit=fake_appkit, PyObjCTools=Mock(AppHelper=fake_apphelper)), patch(
                "PyObjCTools.AppHelper", fake_apphelper, create=True
            ), patch.object(_mac_verify, "_eval_js", return_value=True):
                _mac_verify.run_packaged_verification(
                    ctrl,
                    url="http://127.0.0.1:59999/?desktop=1",
                    data_dir=data_dir,
                    output_dir=out_dir,
                    phase="invalid-phase",
                )
            rep = json.loads((out_dir / "verify-invalid-phase.json").read_text(encoding="utf-8"))
            self.assertEqual(rep.get("stage"), "failed")
            self.assertTrue(rep.get("error"))
            self.assertNotEqual(getattr(ctrl, "exit_code", 0), 0, "Verifier failure must propagate non-zero exit code")
            fake_app.stop_.assert_called_once_with(None)
            fake_app.terminate_.assert_not_called()
