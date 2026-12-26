"""Isolated unit tests for scripts/build_desktop.py single-entry macOS packaging closure.

Domain: Desktop packaging regression tests (0o600 .tar.gz backup, dist cleanup, LaunchServices pruning,
    local fixed codesign resolution/redaction, and Info.plist Documents usage description).
IO: Uses tempfile.TemporaryDirectory() and mocked subprocess runners only; never touches real ~/Applications.
Docs: docs/iclip-mac.md and AGENTS.md.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import plistlib
import signal
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from favbrain.mac_window import APP_NAME, BUNDLE_ID
from scripts import build_desktop


def _make_fake_app(app_path: Path, marker: str, *, bundle_id: str = BUNDLE_ID) -> Path:
    macos_dir = app_path / "Contents" / "MacOS"
    frameworks_dir = app_path / "Contents" / "Frameworks"
    macos_dir.mkdir(parents=True, exist_ok=True)
    frameworks_dir.mkdir(parents=True, exist_ok=True)
    docs_dir = app_path / "Contents" / "Resources" / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    for name in build_desktop.DOC_FILES:
        (docs_dir / name).write_bytes((build_desktop.ROOT / "docs" / name).read_bytes())
    web_dir = docs_dir.parent / "favbrain" / "web"
    web_dir.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "app.js", "styles.css"):
        (web_dir / name).write_bytes((build_desktop.ROOT / "favbrain" / "web" / name).read_bytes())
    plist_data = {
        "CFBundleExecutable": APP_NAME,
        "CFBundleIdentifier": bundle_id,
        "CFBundleName": APP_NAME,
        "IClipTestMarker": marker,
    }
    (app_path / "Contents" / "Info.plist").write_bytes(plistlib.dumps(plist_data, fmt=plistlib.FMT_XML))
    (macos_dir / APP_NAME).write_bytes(f"binary-{marker}".encode("utf-8"))
    target_file = frameworks_dir / "libsample.dylib"
    target_file.write_bytes(b"dylib")
    link_path = frameworks_dir / "libsample-current.dylib"
    link_path.symlink_to(target_file.name)
    return app_path


def _format_ls_dump(entries: list[tuple[str, str]]) -> str:
    blocks: list[str] = []
    for idx, (bundle_id, path) in enumerate(entries, start=1):
        blocks.append(
            "\n".join(
                [
                    f"bundle id:                  Bundle{idx} (0x{idx:x})",
                    f"path:                       {path} (0x{idx + 100:x})",
                    f"identifier:                 {bundle_id}",
                    "class:                      kLSBundleClassApplication (0x2)",
                    "---",
                ]
            )
        )
    return "\n".join(blocks) + "\n"


def _ok(stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout, stderr=stderr)


class BuildDesktopSingleEntryTests(unittest.TestCase):
    def test_archive_existing_app_bundle_creates_tar_gz_and_preserves_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            backup_dir = root / "backups"
            missing = root / "Applications" / f"{APP_NAME}.app"
            self.assertIsNone(build_desktop.archive_existing_app_bundle(missing, backup_dir=backup_dir))

            installed = _make_fake_app(missing, "v1")
            first = build_desktop.archive_existing_app_bundle(
                installed,
                backup_dir=backup_dir,
                timestamp="20261225T100000Z",
            )
            self.assertIsNotNone(first)
            assert first is not None
            self.assertEqual(first.name, f"{APP_NAME}-20261225T100000Z.tar.gz")
            self.assertTrue(tarfile.is_tarfile(first))
            if os.name == "posix":
                self.assertEqual(first.stat().st_mode & 0o777, 0o600)

            # Collision at same timestamp must append numeric suffix rather than overwriting.
            second = build_desktop.archive_existing_app_bundle(
                installed,
                backup_dir=backup_dir,
                timestamp="20261225T100000Z",
            )
            self.assertIsNotNone(second)
            assert second is not None
            self.assertEqual(second.name, f"{APP_NAME}-20261225T100000Z-1.tar.gz")

            # Backup dir contains only .tar.gz archives and zero raw .app directories.
            entries = sorted(p.name for p in backup_dir.iterdir())
            self.assertEqual(entries, sorted([first.name, second.name]))
            self.assertFalse(any(p.name.endswith(".app") for p in backup_dir.rglob("*")))

            with tarfile.open(first, "r:gz") as tar:
                members = {m.name: m for m in tar.getmembers()}
                link_name = f"{APP_NAME}.app/Contents/Frameworks/libsample-current.dylib"
                self.assertIn(link_name, members)
                self.assertTrue(members[link_name].issym())
                self.assertEqual(members[link_name].linkname, "libsample.dylib")

            # Symlink app bundles must be rejected fail-closed.
            sym_app = root / "Symlink.app"
            sym_app.symlink_to(installed)
            with self.assertRaises(ValueError):
                build_desktop.archive_existing_app_bundle(sym_app, backup_dir=backup_dir)

            # Backup directory nested inside app bundle must be rejected.
            with self.assertRaises(ValueError):
                build_desktop.archive_existing_app_bundle(installed, backup_dir=installed / "nested-backups")

    def test_install_macos_app_archives_old_replaces_cleans_dist_and_build_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            dist_dir = root / "dist"
            build_dir = root / "build"
            work_dir = build_dir / "pyinstaller"
            built_app = _make_fake_app(dist_dir / f"{APP_NAME}.app", "new-v2")
            companion_dir = dist_dir / APP_NAME
            companion_dir.mkdir(parents=True)
            (companion_dir / APP_NAME).write_bytes(b"onedir")
            work_dir.mkdir(parents=True)
            (work_dir / "warn.txt").write_text("warn", encoding="utf-8")
            (build_dir / f"{APP_NAME}.spec").write_text("spec", encoding="utf-8")

            install_target = fake_home / "Applications" / f"{APP_NAME}.app"
            _make_fake_app(install_target, "old-v1")
            backup_dir = fake_home / "Library" / "Application Support" / build_desktop.BACKUP_BUNDLE_DIR
            calls: list[list[str]] = []

            def fake_runner(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                calls.append(cmd)
                if cmd[0] == "codesign":
                    return _ok()
                if "-dump" in cmd:
                    return _ok(_format_ls_dump([(BUNDLE_ID, str(install_target))]))
                return _ok()

            result = build_desktop.install_macos_app(
                built_app,
                install_path=install_target,
                backup_dir=backup_dir,
                work_dir=work_dir,
                spec_dir=build_dir,
                home=fake_home,
                platform_name="darwin",
                lsregister_bin=Path("/mock/lsregister"),
                runner=fake_runner,
            )

            self.assertFalse(result["skipped"])
            self.assertTrue(result["codesign_verify_ok"])
            self.assertFalse(result["kept_dist_app"])
            backup_archive = Path(str(result["backup_archive"]))
            self.assertTrue(backup_archive.is_file())
            self.assertTrue(backup_archive.name.endswith(".tar.gz"))
            self.assertFalse(any(p.name.endswith(".app") for p in backup_dir.rglob("*")))

            # Archived copy contains old-v1; installed bundle now contains new-v2.
            with tarfile.open(backup_archive, "r:gz") as tar:
                info_member = tar.extractfile(f"{APP_NAME}.app/Contents/Info.plist")
                assert info_member is not None
                self.assertIn(b"old-v1", info_member.read())
            self.assertIn("new-v2", (install_target / "Contents" / "Info.plist").read_text(encoding="utf-8"))

            # Build artifacts removed by default.
            self.assertFalse(built_app.exists())
            self.assertFalse(companion_dir.exists())
            self.assertFalse(work_dir.exists())
            self.assertFalse(build_dir.exists())

            # LaunchServices unregistered dist/temp/non-canonical /Applications and re-registered target.
            mock_lsreg = str(Path("/mock/lsregister"))
            unreg_targets = [cmd[2] for cmd in calls if cmd[0] == mock_lsreg and cmd[1] == "-u"]
            self.assertIn(str(built_app), unreg_targets)
            self.assertIn(str(work_dir), unreg_targets)
            self.assertIn(str(build_dir), unreg_targets)
            self.assertIn(str(Path("/Applications") / f"{APP_NAME}.app"), unreg_targets)
            self.assertNotIn(str(install_target), unreg_targets)
            self.assertIn([mock_lsreg, "-f", str(install_target)], calls)
            ls_info = result["launch_services"]
            assert isinstance(ls_info, dict)
            self.assertTrue(ls_info["verified_single_entry"])

    def test_install_macos_app_keep_dist_app_preserves_build_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            dist_dir = root / "dist"
            build_dir = root / "build"
            work_dir = build_dir / "pyinstaller"
            built_app = _make_fake_app(dist_dir / f"{APP_NAME}.app", "new-debug")
            work_dir.mkdir(parents=True)
            (build_dir / f"{APP_NAME}.spec").write_text("spec", encoding="utf-8")
            install_target = fake_home / "Applications" / f"{APP_NAME}.app"
            _make_fake_app(install_target, "old-v1")
            backup_dir = root / "backups"
            calls: list[list[str]] = []

            def fake_runner(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                calls.append(cmd)
                if "-dump" in cmd:
                    return _ok(_format_ls_dump([(BUNDLE_ID, str(install_target))]))
                return _ok()

            result = build_desktop.install_macos_app(
                built_app,
                install_path=install_target,
                backup_dir=backup_dir,
                work_dir=work_dir,
                spec_dir=build_dir,
                keep_dist_app=True,
                home=fake_home,
                platform_name="darwin",
                lsregister_bin=Path("/mock/lsregister"),
                runner=fake_runner,
            )

            self.assertTrue(result["kept_dist_app"])
            self.assertEqual(result["removed_artifacts"], [])
            self.assertTrue(built_app.is_dir())
            self.assertTrue(work_dir.is_dir())
            self.assertTrue(Path(str(result["backup_archive"])).is_file())
            self.assertIn("new-debug", (install_target / "Contents" / "Info.plist").read_text(encoding="utf-8"))
            mock_lsreg = str(Path("/mock/lsregister"))
            self.assertIn([mock_lsreg, "-u", str(built_app)], calls)
            self.assertIn([mock_lsreg, "-f", str(install_target)], calls)

    def test_cleanup_launch_services_entries_bidirectional_canonical_and_ghost_pruning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            user_app = fake_home / "Applications" / f"{APP_NAME}.app"
            sys_app = Path("/Applications") / f"{APP_NAME}.app"

            # Direction 1: canonical ~/Applications/iClip.app unregisters /Applications/iClip.app.
            calls1: list[list[str]] = []

            def run1(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                calls1.append(cmd)
                if "-dump" in cmd:
                    return _ok(_format_ls_dump([(BUNDLE_ID, str(user_app))]))
                return _ok()

            res1 = build_desktop.cleanup_launch_services_entries(
                user_app,
                home=fake_home,
                platform_name="darwin",
                lsregister_bin=Path("/mock/lsregister"),
                runner=run1,
            )
            unreg1 = [cmd[2] for cmd in calls1 if cmd[1] == "-u"]
            self.assertEqual(unreg1, [str(sys_app)])
            self.assertTrue(res1["verified_single_entry"])

            # Direction 2: canonical /Applications/iClip.app unregisters ~/Applications/iClip.app.
            calls2: list[list[str]] = []

            def run2(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                calls2.append(cmd)
                if "-dump" in cmd:
                    return _ok(_format_ls_dump([(BUNDLE_ID, str(sys_app))]))
                return _ok()

            res2 = build_desktop.cleanup_launch_services_entries(
                sys_app,
                home=fake_home,
                platform_name="darwin",
                lsregister_bin=Path("/mock/lsregister"),
                runner=run2,
            )
            unreg2 = [cmd[2] for cmd in calls2 if cmd[1] == "-u"]
            self.assertEqual(unreg2, [str(user_app)])
            self.assertTrue(res2["verified_single_entry"])

            # Ghost worktree entry reported by -dump is unregistered, re-registered, and verified clean.
            ghost_app = root / "worktree" / "dist" / f"{APP_NAME}.app"
            dump_count = 0
            calls3: list[list[str]] = []

            def run3(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                nonlocal dump_count
                calls3.append(cmd)
                if "-dump" in cmd:
                    dump_count += 1
                    if dump_count == 1:
                        return _ok(_format_ls_dump([(BUNDLE_ID, str(user_app)), (BUNDLE_ID, str(ghost_app))]))
                    return _ok(_format_ls_dump([(BUNDLE_ID, str(user_app))]))
                return _ok()

            res3 = build_desktop.cleanup_launch_services_entries(
                user_app,
                home=fake_home,
                platform_name="darwin",
                lsregister_bin=Path("/mock/lsregister"),
                runner=run3,
            )
            mock_lsreg = str(Path("/mock/lsregister"))
            self.assertEqual(res3["discovered_stale"], [str(ghost_app)])
            self.assertIn([mock_lsreg, "-u", str(ghost_app)], calls3)
            self.assertTrue(res3["verified_single_entry"])
            self.assertEqual(res3["stale_paths"], [])

            # Persistent ghost fails verification and strict install raises RuntimeError.
            built_app = _make_fake_app(root / "dist" / f"{APP_NAME}.app", "strict")
            persistent_ghost = root / "persistent-ghost" / f"{APP_NAME}.app"

            def run_persistent(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                if cmd[0] == "codesign":
                    return _ok()
                if "-dump" in cmd:
                    return _ok(
                        _format_ls_dump([(BUNDLE_ID, str(user_app)), (BUNDLE_ID, str(persistent_ghost))])
                    )
                return _ok()

            res_bad = build_desktop.cleanup_launch_services_entries(
                user_app,
                home=fake_home,
                platform_name="darwin",
                lsregister_bin=Path("/mock/lsregister"),
                runner=run_persistent,
            )
            self.assertFalse(res_bad["verified_single_entry"])
            self.assertEqual(res_bad["stale_paths"], [str(persistent_ghost)])

            with self.assertRaises(RuntimeError):
                build_desktop.install_macos_app(
                    built_app,
                    install_path=user_app,
                    backup_dir=root / "backups",
                    keep_dist_app=True,
                    home=fake_home,
                    platform_name="darwin",
                    lsregister_bin=Path("/mock/lsregister"),
                    runner=run_persistent,
                    strict_single_entry=True,
                )

    def test_cleanup_launch_services_entries_skips_gracefully_on_non_macos(self) -> None:
        called = False

        def fail_runner(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
            nonlocal called
            called = True
            return _ok()

        for plat in ("linux", "win32"):
            with self.subTest(platform=plat):
                res = build_desktop.cleanup_launch_services_entries(
                    Path(f"/opt/{APP_NAME}.app"),
                    platform_name=plat,
                    runner=fail_runner,
                )
                self.assertTrue(res["skipped"])
                self.assertFalse(res["registered"])
                self.assertFalse(res["verified_single_entry"])
                self.assertFalse(called)

    def test_parse_lsregister_bundle_paths_handles_spaces_hex_ids_and_other_bundles(self) -> None:
        sample = _format_ls_dump(
            [
                ("com.example.other", "/Applications/Other App.app"),
                (BUNDLE_ID, f"/opt/My Apps/{APP_NAME}.app"),
                (BUNDLE_ID, f"/opt/My Apps/{APP_NAME}.app"),
                (BUNDLE_ID, f"/opt/Archive Backups/{APP_NAME}.app"),
            ]
        )
        parsed = build_desktop.parse_lsregister_bundle_paths(sample, bundle_id=BUNDLE_ID)
        self.assertEqual(
            parsed,
            [
                f"/opt/My Apps/{APP_NAME}.app",
                f"/opt/Archive Backups/{APP_NAME}.app",
            ],
        )

    def test_build_app_with_install_sanitizes_manifest_without_personal_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "private_home_sentinel"
            dist_dir = root / "dist"
            work_dir = root / "build" / "pyinstaller"
            spec_dir = root / "build"
            install_target = fake_home / "Applications" / f"{APP_NAME}.app"
            _make_fake_app(install_target, "old-installed")
            backup_dir = fake_home / "Library" / "Application Support" / build_desktop.BACKUP_BUNDLE_DIR

            def fake_pyinstaller(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                if "PyInstaller" in cmd:
                    _make_fake_app(dist_dir / f"{APP_NAME}.app", "built-v3")
                    work_dir.mkdir(parents=True, exist_ok=True)
                    (spec_dir / f"{APP_NAME}.spec").write_text("spec", encoding="utf-8")
                    return _ok()
                return _ok("deadbeef12\n")

            def fake_install_runner(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                if cmd[0] == "codesign":
                    return _ok()
                if "-dump" in cmd:
                    return _ok(_format_ls_dump([(BUNDLE_ID, str(install_target))]))
                return _ok()

            fake_signing = {
                "signing_mode": "ad-hoc-local",
                "notarized": False,
                "codesign_verify_ok": True,
                "spctl_exit_code": 0,
                "binary_arch": "arm64",
                "app_binary_sha256": "abc",
            }
            with (
                patch.object(sys, "platform", "darwin"),
                patch.object(build_desktop, "git_short_commit", return_value="deadbeef12"),
                patch.object(build_desktop.subprocess, "run", side_effect=fake_pyinstaller),
                patch.object(build_desktop, "detect_min_macos_version", return_value=("15.0", 1)),
                patch.object(build_desktop, "stamp_info_plist", return_value={}),
                patch.object(build_desktop, "sign_and_verify_macos", return_value=fake_signing),
            ):
                manifest = build_desktop.build_app(
                    output_dir=dist_dir,
                    make_zip=False,
                    install=True,
                    install_path=install_target,
                    backup_dir=backup_dir,
                    work_dir=work_dir,
                    spec_dir=spec_dir,
                    home=fake_home,
                    runner=fake_install_runner,
                )

            self.assertFalse((dist_dir / f"{APP_NAME}.app").exists())
            manifest_text = (dist_dir / "BUILD-MANIFEST.json").read_text(encoding="utf-8")
            self.assertNotIn("private_home_sentinel", manifest_text)
            self.assertNotIn(str(fake_home), manifest_text)
            saved = json.loads(manifest_text)
            self.assertEqual(saved["install"]["install_target"], f"~/Applications/{APP_NAME}.app")
            self.assertTrue(saved["install"]["dist_app_removed"])
            self.assertTrue(saved["install"]["launch_services"]["verified_single_entry"])
            self.assertTrue(saved["install"]["backup_archive_name"].endswith(".tar.gz"))
            self.assertEqual(manifest["install"], saved["install"])

    def test_install_rolls_back_when_codesign_verify_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            built_app = _make_fake_app(root / "dist" / f"{APP_NAME}.app", "bad-sig")
            install_target = fake_home / "Applications" / f"{APP_NAME}.app"
            _make_fake_app(install_target, "good-old")
            backup_dir = root / "backups"

            def fail_codesign(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                if cmd[0] == "codesign":
                    return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="", stderr="invalid")
                return _ok()

            with self.assertRaises(RuntimeError):
                build_desktop.install_macos_app(
                    built_app,
                    install_path=install_target,
                    backup_dir=backup_dir,
                    home=fake_home,
                    platform_name="darwin",
                    lsregister_bin=Path("/mock/lsregister"),
                    runner=fail_codesign,
                )

            self.assertIn("good-old", (install_target / "Contents" / "Info.plist").read_text(encoding="utf-8"))
            self.assertTrue(built_app.is_dir())
            self.assertFalse(any(".staging-" in p.name for p in install_target.parent.iterdir()))
            self.assertFalse(backup_dir.exists())

    def test_resolve_codesign_config_priority_env_config_and_fallback(self) -> None:
        synthetic_file_sha1 = "1111111111111111111111111111111111111111"
        synthetic_env_sha1 = "2222222222222222222222222222222222222222"
        synthetic_file_pw = "file-secret-#not-comment-pw"
        synthetic_env_pw = "env-secret-pw"
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            cfg_file = fake_home / ".config" / "macos-codesign" / "config.env"
            cfg_file.parent.mkdir(parents=True)
            cfg_file.write_text(
                "\n".join(
                    [
                        "# local signing config",
                        'MACOS_CODESIGN_IDENTITY="Sample Dev Sign"',
                        f'MACOS_CODESIGN_CERT_SHA1="{synthetic_file_sha1}"',
                        f"export MACOS_CODESIGN_KEYCHAIN='{fake_home}/sample.keychain-db'",
                        f'MACOS_CODESIGN_KEYCHAIN_PASSWORD="{synthetic_file_pw}"',
                        "EXTRA_NOTE=hello # trailing comment",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            # Priority 1: explicit env overrides config.env and prefers SHA-1 over identity.
            env_kc = fake_home / "env.keychain-db"
            cfg_env = build_desktop.resolve_codesign_config(
                env={
                    "MACOS_CODESIGN_IDENTITY": "Ignored Identity",
                    "MACOS_CODESIGN_CERT_SHA1": synthetic_env_sha1,
                    "MACOS_CODESIGN_KEYCHAIN": str(env_kc),
                    "MACOS_CODESIGN_KEYCHAIN_PASSWORD": synthetic_env_pw,
                },
                home=fake_home,
            )
            self.assertEqual(cfg_env.sign_target, synthetic_env_sha1)
            self.assertEqual(cfg_env.keychain, env_kc)
            self.assertEqual(cfg_env.keychain_password, synthetic_env_pw)
            self.assertEqual(cfg_env.source, "env")
            self.assertEqual(cfg_env.signing_mode, "local-certificate")
            self.assertNotIn(synthetic_env_pw, repr(cfg_env))

            # Explicit env '-' forces ad-hoc even when config.env exists.
            cfg_forced_adhoc = build_desktop.resolve_codesign_config(
                env={"MACOS_CODESIGN_IDENTITY": "-"},
                home=fake_home,
            )
            self.assertEqual(cfg_forced_adhoc.sign_target, "-")
            self.assertIsNone(cfg_forced_adhoc.keychain)
            self.assertIsNone(cfg_forced_adhoc.keychain_password)
            self.assertEqual(cfg_forced_adhoc.source, "env")
            self.assertEqual(cfg_forced_adhoc.signing_mode, "ad-hoc-local")

            # Explicit env identity without keychain does NOT inherit config.env keychain/password.
            cfg_env_only = build_desktop.resolve_codesign_config(
                env={"MACOS_CODESIGN_IDENTITY": "Custom Env Identity"},
                home=fake_home,
            )
            self.assertEqual(cfg_env_only.sign_target, "Custom Env Identity")
            self.assertIsNone(cfg_env_only.keychain)
            self.assertIsNone(cfg_env_only.keychain_password)
            self.assertEqual(cfg_env_only.source, "env")

            # Priority 2: reads config.env when explicit env target is absent, preserving '#' in quotes.
            cfg_from_file = build_desktop.resolve_codesign_config(env={}, home=fake_home)
            self.assertEqual(cfg_from_file.sign_target, synthetic_file_sha1)
            self.assertEqual(cfg_from_file.keychain, fake_home / "sample.keychain-db")
            self.assertEqual(cfg_from_file.keychain_password, synthetic_file_pw)
            self.assertEqual(cfg_from_file.source, "config-file")
            self.assertEqual(cfg_from_file.signing_mode, "local-certificate")
            self.assertNotIn(synthetic_file_pw, repr(cfg_from_file))

            # Priority 2 trailing comment handling for unquoted values.
            parsed = build_desktop.parse_codesign_env_file(cfg_file)
            self.assertEqual(parsed["EXTRA_NOTE"], "hello")

            # Priority 3: missing env and config.env gracefully falls back to ad-hoc '-'.
            empty_home = Path(tmp) / "empty-home"
            cfg_fallback = build_desktop.resolve_codesign_config(env={}, home=empty_home)
            self.assertEqual(cfg_fallback.sign_target, "-")
            self.assertIsNone(cfg_fallback.keychain)
            self.assertIsNone(cfg_fallback.keychain_password)
            self.assertEqual(cfg_fallback.source, "ad-hoc-default")
            self.assertEqual(cfg_fallback.signing_mode, "ad-hoc-local")

    def test_sign_and_verify_macos_fixed_cert_unlock_and_no_runtime_option(self) -> None:
        synthetic_sha1 = "3333333333333333333333333333333333333333"
        synthetic_pw = '  unlock "secret" \\sentinel  '
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            app_path = _make_fake_app(Path(tmp) / f"{APP_NAME}.app", "fixed")
            kc_path = fake_home / "custom dir.keychain-db"
            cfg_file = fake_home / ".config" / "macos-codesign" / "config.env"
            cfg_file.parent.mkdir(parents=True)
            cfg_file.write_text(
                "\n".join(
                    [
                        f"MACOS_CODESIGN_CERT_SHA1={synthetic_sha1}",
                        f"MACOS_CODESIGN_KEYCHAIN={kc_path}",
                        f"MACOS_CODESIGN_KEYCHAIN_PASSWORD={synthetic_pw}",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            calls: list[list[str]] = []
            inputs: list[object] = []

            def fake_runner(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                calls.append(cmd)
                inputs.append(kwargs.get("input"))
                return _ok()

            result = build_desktop.sign_and_verify_macos(
                app_path,
                env={},
                home=fake_home,
                runner=fake_runner,
            )

            self.assertEqual(
                calls,
                [
                    ["security", "-i"],
                    ["codesign", "--keychain", str(kc_path), "--force", "--deep", "--sign", synthetic_sha1, str(app_path)],
                    ["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app_path)],
                    ["spctl", "--assess", "--type", "execute", "--verbose=4", str(app_path)],
                ],
            )
            expected_pw = synthetic_pw.replace("\\", "\\\\").replace('"', '\\"')
            expected_kc = str(kc_path).replace("\\", "\\\\").replace('"', '\\"')
            self.assertEqual(inputs[0], f'unlock-keychain -p "{expected_pw}" -- "{expected_kc}"\n')
            for cmd in calls:
                self.assertNotIn(synthetic_pw, cmd)
                self.assertFalse(any(synthetic_pw in arg for arg in cmd))
                self.assertNotIn("--options", cmd)
                self.assertNotIn("runtime", cmd)

            self.assertEqual(result["signing_mode"], "local-certificate")
            self.assertEqual(result["config_source"], "config-file")
            self.assertTrue(result["uses_custom_keychain"])
            self.assertTrue(result["codesign_verify_ok"])
            serialized = json.dumps(result)
            self.assertNotIn(synthetic_pw, serialized)
            self.assertNotIn(synthetic_sha1, serialized)
            self.assertNotIn(str(kc_path), serialized)
            self.assertNotIn(str(fake_home), serialized)

    def test_codesign_password_preserves_edge_spaces_and_handles_quoted_comments(self) -> None:
        synthetic_sha1 = "5555555555555555555555555555555555555555"
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            cfg_file = fake_home / ".config" / "macos-codesign" / "config.env"
            cfg_file.parent.mkdir(parents=True)

            # Env values retain leading/trailing spaces and strip only trailing CR/LF.
            for raw_pw, expected_pw in (
                ("  lead trail  ", "  lead trail  "),
                ("   ", "   "),
                ("  lead trail  \r\n", "  lead trail  "),
            ):
                with self.subTest(env_pw=raw_pw):
                    cfg = build_desktop.resolve_codesign_config(
                        env={
                            "MACOS_CODESIGN_CERT_SHA1": synthetic_sha1,
                            "MACOS_CODESIGN_KEYCHAIN_PASSWORD": raw_pw,
                        },
                        home=fake_home,
                    )
                    self.assertEqual(cfg.keychain_password, expected_pw)

            # config.env double-quoted password with escapes, '#', spaces, and trailing comment.
            cfg_file.write_text(
                "\n".join(
                    [
                        f'MACOS_CODESIGN_CERT_SHA1="{synthetic_sha1}" # trailing comment',
                        'MACOS_CODESIGN_KEYCHAIN_PASSWORD="  lead \\"q\\" \\\\b #hash  " # inline comment',
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            cfg_dq = build_desktop.resolve_codesign_config(env={}, home=fake_home)
            self.assertEqual(cfg_dq.sign_target, synthetic_sha1)
            self.assertEqual(cfg_dq.keychain_password, '  lead "q" \\b #hash  ')

            # config.env single-quoted password preserves backslashes and '#' plus edge spaces.
            cfg_file.write_text(
                "\n".join(
                    [
                        f"MACOS_CODESIGN_CERT_SHA1='{synthetic_sha1}' # single comment",
                        "MACOS_CODESIGN_KEYCHAIN_PASSWORD='  lead \\b #hash  ' # inline comment",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            cfg_sq = build_desktop.resolve_codesign_config(env={}, home=fake_home)
            self.assertEqual(cfg_sq.sign_target, synthetic_sha1)
            self.assertEqual(cfg_sq.keychain_password, "  lead \\b #hash  ")

            # config.env unquoted password preserves leading/trailing spaces and whitespace-only values.
            cfg_file.write_text(
                f"MACOS_CODESIGN_CERT_SHA1={synthetic_sha1}\n"
                "MACOS_CODESIGN_KEYCHAIN_PASSWORD=  unquoted lead trail  \n",
                encoding="utf-8",
            )
            cfg_uq = build_desktop.resolve_codesign_config(env={}, home=fake_home)
            self.assertEqual(cfg_uq.keychain_password, "  unquoted lead trail  ")

            cfg_file.write_text(
                f"MACOS_CODESIGN_CERT_SHA1={synthetic_sha1}\n"
                "MACOS_CODESIGN_KEYCHAIN_PASSWORD=   \n",
                encoding="utf-8",
            )
            cfg_ws = build_desktop.resolve_codesign_config(env={}, home=fake_home)
            self.assertEqual(cfg_ws.keychain_password, "   ")

    def test_sign_and_verify_default_keychain_and_control_char_rejection(self) -> None:
        synthetic_sha1 = "6666666666666666666666666666666666666666"
        synthetic_pw = "  def 'q' \"dq\" \\bs  "
        with tempfile.TemporaryDirectory() as tmp:
            app_path = _make_fake_app(Path(tmp) / f"{APP_NAME}.app", "default-kc")
            calls: list[list[str]] = []
            inputs: list[object] = []

            def fake_runner(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                calls.append(cmd)
                inputs.append(kwargs.get("input"))
                return _ok()

            cfg = build_desktop.CodesignConfig(
                sign_target=synthetic_sha1,
                keychain=None,
                keychain_password=synthetic_pw,
                source="env",
                signing_mode="local-certificate",
            )
            build_desktop.sign_and_verify_macos(app_path, config=cfg, runner=fake_runner)
            self.assertEqual(calls[0], ["security", "-i"])
            expected_pw = synthetic_pw.replace("\\", "\\\\").replace('"', '\\"')
            self.assertEqual(inputs[0], f'unlock-keychain -p "{expected_pw}"\n')

            for bad_pw in ("bad\npw", "bad\rpw", "bad\x00pw"):
                with self.subTest(bad_pw=bad_pw):
                    bad_cfg = build_desktop.CodesignConfig(
                        sign_target=synthetic_sha1,
                        keychain=None,
                        keychain_password=bad_pw,
                        source="env",
                        signing_mode="local-certificate",
                    )
                    with self.assertRaises(RuntimeError) as ctx:
                        build_desktop.sign_and_verify_macos(app_path, config=bad_cfg, runner=fake_runner)
                    self.assertNotIn(bad_pw, str(ctx.exception))

    def test_build_manifest_sanitizes_signing_and_blocks_raw_cert_sha1(self) -> None:
        synthetic_sha1 = "7777777777777777777777777777777777777777"
        synthetic_pw = "  manifest-secret-pw  "
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "private_home_sentinel"
            dist_dir = root / "dist"
            work_dir = root / "build" / "pyinstaller"
            spec_dir = root / "build"
            kc_path = fake_home / "signing.keychain-db"
            install_target = fake_home / "Applications" / f"{APP_NAME}.app"
            _make_fake_app(install_target, "old-manifest")
            backup_dir = fake_home / "Library" / "Application Support" / build_desktop.BACKUP_BUNDLE_DIR

            def fake_pyinstaller(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                if "PyInstaller" in cmd:
                    _make_fake_app(dist_dir / f"{APP_NAME}.app", "new-manifest")
                    work_dir.mkdir(parents=True, exist_ok=True)
                    (spec_dir / f"{APP_NAME}.spec").write_text("spec", encoding="utf-8")
                    return _ok()
                return _ok("deadbeef12\n")

            sign_calls: list[list[str]] = []
            sign_inputs: list[object] = []

            def fake_codesign(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                sign_calls.append(cmd)
                sign_inputs.append(kwargs.get("input"))
                return _ok()

            def fake_install_runner(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                if cmd[0] == "codesign":
                    return _ok()
                if cmd[0] == "ps":
                    return _ok("")
                if "-dump" in cmd:
                    return _ok(_format_ls_dump([(BUNDLE_ID, str(install_target))]))
                return _ok()

            with (
                patch.object(sys, "platform", "darwin"),
                patch.object(build_desktop, "git_short_commit", return_value="deadbeef12"),
                patch.object(build_desktop.subprocess, "run", side_effect=fake_pyinstaller),
                patch.object(build_desktop, "detect_min_macos_version", return_value=("15.0", 1)),
                patch.object(build_desktop, "stamp_info_plist", return_value={}),
            ):
                build_desktop.build_app(
                    output_dir=dist_dir,
                    make_zip=False,
                    install=True,
                    install_path=install_target,
                    backup_dir=backup_dir,
                    work_dir=work_dir,
                    spec_dir=spec_dir,
                    home=fake_home,
                    runner=fake_install_runner,
                    codesign_env={
                        "MACOS_CODESIGN_CERT_SHA1": synthetic_sha1,
                        "MACOS_CODESIGN_KEYCHAIN": str(kc_path),
                        "MACOS_CODESIGN_KEYCHAIN_PASSWORD": synthetic_pw,
                    },
                    codesign_runner=fake_codesign,
                )

            self.assertEqual(sign_calls[0], ["security", "-i"])
            escaped_kc = str(kc_path).replace("\\", "\\\\")
            self.assertEqual(
                sign_inputs[0],
                f'unlock-keychain -p "{synthetic_pw}" -- "{escaped_kc}"\n',
            )
            manifest_text = (dist_dir / "BUILD-MANIFEST.json").read_text(encoding="utf-8")
            self.assertNotIn(synthetic_sha1, manifest_text)
            self.assertNotIn(synthetic_pw, manifest_text)
            self.assertNotIn(str(kc_path), manifest_text)
            self.assertNotIn("private_home_sentinel", manifest_text)
            saved = json.loads(manifest_text)
            self.assertEqual(saved["signing"]["signing_mode"], "local-certificate")
            self.assertEqual(saved["signing"]["config_source"], "env")
            self.assertTrue(saved["signing"]["uses_custom_keychain"])

        # Unexpected keys are dropped; raw 40-hex SHA-1 in allowlisted text field raises ValueError.
        cleaned = build_desktop._sanitize_signing_manifest(
            {
                "signing_mode": "local-certificate",
                "cert_sha1": synthetic_sha1,
                "designated_requirement": f'certificate leaf = H"{synthetic_sha1}"',
                "authority": "Sample Local CA",
                "keychain_password": synthetic_pw,
                "app_binary_sha256": "a" * 64,
            }
        )
        self.assertEqual(
            cleaned,
            {
                "signing_mode": "local-certificate",
                "app_binary_sha256": "a" * 64,
            },
        )
        with self.assertRaises(ValueError):
            build_desktop._sanitize_signing_manifest({"signing_mode": f"bad-{synthetic_sha1}"})

    def test_bundle_identifier_guards_block_foreign_apps_and_preserve_ls_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            built_app = _make_fake_app(root / "dist" / f"{APP_NAME}.app", "ours")
            foreign_target = _make_fake_app(
                fake_home / "Applications" / f"{APP_NAME}.app",
                "foreign",
                bundle_id="com.thirdparty.foreign_iclip",
            )
            backup_dir = root / "backups"
            calls: list[list[str]] = []

            def fail_if_called(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                calls.append(cmd)
                return _ok()

            with self.assertRaises(ValueError):
                build_desktop.install_macos_app(
                    built_app,
                    install_path=foreign_target,
                    backup_dir=backup_dir,
                    home=fake_home,
                    platform_name="darwin",
                    lsregister_bin=Path("/mock/lsregister"),
                    runner=fail_if_called,
                )
            self.assertEqual(calls, [])
            self.assertFalse(backup_dir.exists())
            self.assertIn("foreign", (foreign_target / "Contents" / "Info.plist").read_text(encoding="utf-8"))

            with self.assertRaises(ValueError):
                build_desktop.archive_existing_app_bundle(foreign_target, backup_dir=backup_dir)

            # Corrupt/missing Info.plist target and dangling symlink target both fail closed.
            corrupt_target = root / "Corrupt.app"
            (corrupt_target / "Contents").mkdir(parents=True)
            (corrupt_target / "Contents" / "Info.plist").write_text("not-a-plist", encoding="utf-8")
            with self.assertRaises(ValueError):
                build_desktop.install_macos_app(
                    built_app,
                    install_path=corrupt_target,
                    backup_dir=backup_dir,
                    home=fake_home,
                    platform_name="darwin",
                    lsregister_bin=Path("/mock/lsregister"),
                    runner=fail_if_called,
                )

            dangling_target = root / "Dangling.app"
            dangling_target.symlink_to(root / "nonexistent.app")
            with self.assertRaises(ValueError):
                build_desktop.install_macos_app(
                    built_app,
                    install_path=dangling_target,
                    backup_dir=backup_dir,
                    home=fake_home,
                    platform_name="darwin",
                    lsregister_bin=Path("/mock/lsregister"),
                    runner=fail_if_called,
                )

            # cleanup_launch_services_entries skips existing foreign .app bundle while still
            # unregistering nonexistent paths and same-bundle-ID duplicates.
            canonical_app = _make_fake_app(root / "canonical" / f"{APP_NAME}.app", "canon")
            dup_app = _make_fake_app(root / "dup" / f"{APP_NAME}.app", "dup")
            missing_stale = root / "missing" / f"{APP_NAME}.app"
            ls_calls: list[list[str]] = []

            def fake_ls(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                ls_calls.append(cmd)
                if "-dump" in cmd:
                    return _ok(_format_ls_dump([(BUNDLE_ID, str(canonical_app))]))
                return _ok()

            build_desktop.cleanup_launch_services_entries(
                canonical_app,
                unregister_paths=[foreign_target, dup_app, missing_stale],
                home=fake_home,
                platform_name="darwin",
                lsregister_bin=Path("/mock/lsregister"),
                runner=fake_ls,
            )
            unreg = [cmd[2] for cmd in ls_calls if cmd[1] == "-u"]
            self.assertNotIn(str(foreign_target), unreg)
            self.assertIn(str(dup_app), unreg)
            self.assertIn(str(missing_stale), unreg)

    def test_install_preserves_old_stage_on_double_replace_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            built_app = _make_fake_app(root / "dist" / f"{APP_NAME}.app", "new-v2")
            install_target = fake_home / "Applications" / f"{APP_NAME}.app"
            _make_fake_app(install_target, "old-v1")
            backup_dir = root / "backups"
            real_replace = os.replace
            replace_count = 0

            def flaky_replace(src: os.PathLike[str] | str, dst: os.PathLike[str] | str) -> None:
                nonlocal replace_count
                src_p = Path(src)
                dst_p = Path(dst)
                if ".staging-" in src_p.name and dst_p == install_target:
                    replace_count += 1
                    raise OSError("simulated swap failure")
                if ".old-" in src_p.name and dst_p == install_target:
                    raise OSError("simulated rollback failure")
                real_replace(src, dst)

            def fake_runner(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                if cmd[0] == "ps":
                    return _ok("")
                return _ok()

            with patch.object(build_desktop.os, "replace", side_effect=flaky_replace):
                with self.assertRaises(OSError):
                    build_desktop.install_macos_app(
                        built_app,
                        install_path=install_target,
                        backup_dir=backup_dir,
                        home=fake_home,
                        platform_name="darwin",
                        lsregister_bin=Path("/mock/lsregister"),
                        runner=fake_runner,
                    )

            self.assertEqual(replace_count, 1)
            old_stages = [p for p in install_target.parent.iterdir() if ".old-" in p.name]
            self.assertEqual(len(old_stages), 1)
            self.assertIn("old-v1", (old_stages[0] / "Contents" / "Info.plist").read_text(encoding="utf-8"))
            self.assertFalse(any(".staging-" in p.name for p in install_target.parent.iterdir()))

    def test_install_rollback_restores_target_on_single_replace_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            built_app = _make_fake_app(root / "dist" / f"{APP_NAME}.app", "new-v2")
            install_target = fake_home / "Applications" / f"{APP_NAME}.app"
            _make_fake_app(install_target, "old-v1")
            backup_dir = root / "backups"
            real_replace = os.replace

            def single_fail_replace(src: os.PathLike[str] | str, dst: os.PathLike[str] | str) -> None:
                if ".staging-" in Path(src).name and Path(dst) == install_target:
                    raise OSError("simulated swap failure")
                real_replace(src, dst)

            with patch.object(build_desktop.os, "replace", side_effect=single_fail_replace):
                with self.assertRaises(OSError):
                    build_desktop.install_macos_app(
                        built_app,
                        install_path=install_target,
                        backup_dir=backup_dir,
                        home=fake_home,
                        platform_name="darwin",
                        lsregister_bin=Path("/mock/lsregister"),
                        runner=lambda cmd, **_kw: _ok("") if cmd[0] == "ps" else _ok(),
                    )

            self.assertIn("old-v1", (install_target / "Contents" / "Info.plist").read_text(encoding="utf-8"))
            self.assertFalse(any(".old-" in p.name for p in install_target.parent.iterdir()))
            self.assertFalse(any(".staging-" in p.name for p in install_target.parent.iterdir()))

    def test_stop_running_app_bundle_matches_exact_binary_and_escalates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = _make_fake_app(Path(tmp) / f"{APP_NAME}.app", "running")
            exact_bin = target / "Contents" / "MacOS" / APP_NAME
            other_bin = Path(tmp) / "Other" / f"{APP_NAME}.app" / "Contents" / "MacOS" / APP_NAME
            ps_output = "\n".join(
                [
                    f"  {os.getpid()} {exact_bin}",
                    f"  4242 {exact_bin}",
                    f"  5151 {other_bin}",
                    "  6262 /usr/bin/python3",
                ]
            )

            # Case 1: exact PID exits cleanly after SIGTERM.
            ps_calls = 0
            signals_sent: list[tuple[int, int]] = []

            def runner_clean(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                nonlocal ps_calls
                assert cmd == ["ps", "-ax", "-o", "pid=,comm="]
                ps_calls += 1
                return _ok(ps_output if ps_calls == 1 else f"  5151 {other_bin}\n")

            stopped = build_desktop.stop_running_app_bundle(
                target,
                platform_name="darwin",
                runner=runner_clean,
                killer=lambda pid, sig: signals_sent.append((pid, sig)),
                sleeper=lambda _s: None,
            )
            self.assertEqual(stopped, [4242])
            self.assertEqual(signals_sent, [(4242, signal.SIGTERM)])

            # Case 2: lingering exact PID escalates to SIGKILL after bounded polls.
            signals_esc: list[tuple[int, int]] = []
            build_desktop.stop_running_app_bundle(
                target,
                platform_name="darwin",
                runner=lambda cmd, **_kw: _ok(ps_output),
                killer=lambda pid, sig: signals_esc.append((pid, sig)),
                sleeper=lambda _s: None,
                timeout_seconds=0.4,
                poll_interval=0.2,
            )
            self.assertEqual(signals_esc, [(4242, signal.SIGTERM), (4242, getattr(signal, "SIGKILL", 9))])

    def test_sign_and_verify_macos_ad_hoc_fallback_and_secret_redaction_on_errors(self) -> None:
        synthetic_sha1 = "4444444444444444444444444444444444444444"
        synthetic_pw = "never-print-this-pw"
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "empty"
            app_path = _make_fake_app(Path(tmp) / f"{APP_NAME}.app", "adhoc")
            calls: list[list[str]] = []

            def fake_ok(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                calls.append(cmd)
                return _ok()

            res = build_desktop.sign_and_verify_macos(app_path, env={}, home=fake_home, runner=fake_ok)
            self.assertEqual(calls[0], ["codesign", "--force", "--deep", "--sign", "-", str(app_path)])
            self.assertFalse(any(cmd[0] == "security" for cmd in calls))
            for cmd in calls:
                self.assertNotIn("--options", cmd)
                self.assertNotIn("runtime", cmd)
            self.assertEqual(res["signing_mode"], "ad-hoc-local")
            self.assertEqual(res["config_source"], "ad-hoc-default")
            self.assertFalse(res["uses_custom_keychain"])

            kc_path = fake_home / "fail.keychain-db"
            cfg = build_desktop.CodesignConfig(
                sign_target=synthetic_sha1,
                keychain=kc_path,
                keychain_password=synthetic_pw,
                source="env",
                signing_mode="local-certificate",
            )

            def fail_unlock(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                if cmd[0] == "security":
                    return subprocess.CompletedProcess(
                        args=cmd,
                        returncode=36,
                        stdout="",
                        stderr=f"err {synthetic_pw} {kc_path}",
                    )
                return _ok()

            with self.assertRaises(RuntimeError) as unlock_ctx:
                build_desktop.sign_and_verify_macos(app_path, config=cfg, runner=fail_unlock)
            unlock_msg = str(unlock_ctx.exception)
            self.assertNotIn(synthetic_pw, unlock_msg)
            self.assertNotIn(str(kc_path), unlock_msg)

            def fail_codesign(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                if cmd[0] == "codesign":
                    return subprocess.CompletedProcess(
                        args=cmd,
                        returncode=1,
                        stdout="",
                        stderr=f"err {synthetic_pw} {synthetic_sha1} {kc_path}",
                    )
                return _ok()

            with self.assertRaises(RuntimeError) as sign_ctx:
                build_desktop.sign_and_verify_macos(app_path, config=cfg, runner=fail_codesign)
            sign_msg = str(sign_ctx.exception)
            self.assertNotIn(synthetic_pw, sign_msg)
            self.assertNotIn(synthetic_sha1, sign_msg)
            self.assertNotIn(str(kc_path), sign_msg)

    def test_stamp_info_plist_sets_documents_folder_usage_description(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app_path = Path(tmp) / f"{APP_NAME}.app"
            plist_path = app_path / "Contents" / "Info.plist"
            plist_path.parent.mkdir(parents=True)
            plist_path.write_bytes(plistlib.dumps({"CFBundleExecutable": APP_NAME}, fmt=plistlib.FMT_XML))

            stamped = build_desktop.stamp_info_plist(
                app_path,
                version="0.4.0",
                commit="abcdef0123",
                min_macos_version="15.0",
            )
            reloaded = plistlib.loads(plist_path.read_bytes())
            self.assertEqual(stamped, reloaded)
            self.assertEqual(reloaded["CFBundleIdentifier"], BUNDLE_ID)
            self.assertEqual(reloaded["CFBundleShortVersionString"], "0.4.0")
            self.assertEqual(reloaded["CFBundleVersion"], "0.4.0+abcdef0123")
            self.assertEqual(reloaded["IClipBuildCommit"], "abcdef0123")
            self.assertEqual(reloaded["LSMinimumSystemVersion"], "15.0")
            desc = reloaded["NSDocumentsFolderUsageDescription"]
            self.assertIsInstance(desc, str)
            self.assertTrue(desc.strip())
            self.assertIn("Documents", desc)


if __name__ == "__main__":
    unittest.main()
