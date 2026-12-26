"""Pure-function, zero-launch regression tests for R5 review blockers (no GUI, no app/CLI launch, no subprocess).

Domain: Verification-intent decision order & zero-write/stream-only rejection; header-based two-phase SQLite audit.
IO: Synthetic files inside caller-provided private temp dir only; zero network, zero process spawning.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import ast
import contextlib
import errno
import hashlib
import inspect
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tempfile
import unittest
from unittest import mock

from favbrain import mac_window
from scripts import verify_iclip_sandbox as outer_verifier


def _create_sqlite(path: Path, sql_statements: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(path)) as conn:
        for stmt in sql_statements:
            conn.execute(stmt)
        conn.commit()


def _create_stopped_wal_fixture(target: Path, base_sql: list[str], wal_sql: list[str]) -> int:
    """Create a stopped SQLite DB with committed transactions residing strictly in its companion -wal file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as stage_str:
        stage_db = Path(stage_str) / target.name
        c1 = sqlite3.connect(stage_db)
        c2 = sqlite3.connect(stage_db)
        try:
            c1.execute("PRAGMA journal_mode=WAL;")
            c1.execute("PRAGMA wal_autocheckpoint=0;")
            for stmt in base_sql:
                c1.execute(stmt)
            c1.commit()
            c1.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            # Hold a read snapshot on c2 so committed WAL frames from c1 stay uncheckpointed in -wal.
            c2.execute("BEGIN DEFERRED;")
            c2.execute("SELECT name FROM sqlite_master LIMIT 1;").fetchall()
            for stmt in wal_sql:
                c1.execute(stmt)
            c1.commit()
            wal_stage = Path(str(stage_db) + "-wal")
            assert wal_stage.is_file() and wal_stage.stat().st_size > 0, "Expected non-empty committed WAL"
            shutil.copyfile(stage_db, target)
            shutil.copyfile(wal_stage, Path(str(target) + "-wal"))
            wal_bytes = Path(str(target) + "-wal").stat().st_size
        finally:
            c2.close()
            c1.close()
    return wal_bytes


def _snapshot(root: Path) -> list[tuple[str, str, int, int, int]]:
    rows: list[tuple[str, str, int, int, int]] = []
    for p in [root, *sorted(root.rglob("*"))]:
        st = os.lstat(p)
        rel = "." if p == root else str(p.relative_to(root))
        digest = hashlib.sha256(p.read_bytes()).hexdigest() if stat.S_ISREG(st.st_mode) else ""
        rows.append((rel, digest, st.st_ino, st.st_mtime_ns, st.st_ctime_ns))
    return rows


class R5PureDecisionAndAuditTests(unittest.TestCase):
    def test_blocker1_pure_verification_intent_decision_and_static_order(self) -> None:
        self.assertTrue(
            hasattr(mac_window, "decide_bundle_cli_action"),
            "mac_window must expose pure decide_bundle_cli_action(argv, env=..., silent=...)",
        )
        decide = mac_window.decide_bundle_cli_action

        # 1. Phase-only, isolated-flag-only, missing --home with blank ICLIP_HOME, non-silent, missing env,
        #    and verify_dir overlapping legacy must ALL reject via standard stream only (rc=2, zero writes, zero alerts).
        reject_cases = [
            (["--verify-phase", "phase1"], {}, False),
            (["--home", "/tmp/lib", "--verify-phase", "phase1"], {}, False),
            (["--isolated-gui-session"], {}, False),
            (["--verify-e2e", "/tmp/out"], {"ICLIP_HOME": "   "}, False),
            (["--verify-e2e", "/tmp/out", "--home", "/tmp/lib"], {}, False),
            (["--verify-e2e", "/tmp/out", "--home", "/tmp/lib", "--isolated-gui-session"], {}, False),
            (["--home", "--no-activate"], {}, False),
        ]
        for argv, env, silent in reject_cases:
            decision = decide(argv, env=env, silent=silent)
            self.assertEqual(decision["action"], "reject", (argv, decision))
            self.assertEqual(decision["exit_code"], 2, (argv, decision))
            self.assertIs(decision["stream_only"], True, (argv, decision))
            self.assertIs(decision.get("write_report", False), False, (argv, decision))

        # 2. Normal user launch (no verification intent) must stay untouched (non-stream-only GUI flow).
        for argv in ([], ["--home", "/tmp/normal-user-lib"]):
            decision = decide(argv, env={}, silent=False)
            self.assertEqual(decision["action"], "gui", (argv, decision))
            self.assertIs(decision["has_verify_intent"], False, (argv, decision))
            self.assertIs(decision["stream_only"], False, (argv, decision))

        # 3. Verify output dir pointing at/inside a legacy Preview dir, iClip dir, or symlink must be rejected read-only with 0 writes.
        self.assertTrue(hasattr(mac_window, "validate_verify_output_dir"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            legacy = root / "LegacyPreview"
            legacy.mkdir()
            (legacy / ".favbrain-library").write_text('{"app":"FavBrain Preview"}\n', encoding="utf-8")
            link_out = root / "link-out"
            link_out.symlink_to(legacy)
            before = _snapshot(legacy)
            for bad_out in (legacy, legacy / "sub-out", link_out):
                with self.assertRaises(mac_window.ProtectedLibraryError):
                    mac_window.validate_verify_output_dir(bad_out, home=root)
            self.assertEqual(_snapshot(legacy), before, "Legacy dir mutated during verify_dir validation")
            clean_out = root / "clean-out"
            self.assertEqual(mac_window.validate_verify_output_dir(clean_out, home=root), clean_out)
            self.assertFalse(clean_out.exists(), "validate_verify_output_dir must be strictly read-only")

        # 4. Static control-flow check on mac_window.py:
        #    - run_bundle_cli calls decide_bundle_cli_action BEFORE resolve_iclip_target_dir
        #    - launch() rejection branch contains ZERO mkdir/write_text/show_native_error calls
        run_src = inspect.getsource(mac_window.run_bundle_cli)
        self.assertIn("decide_bundle_cli_action", run_src)
        self.assertLess(run_src.index("decide_bundle_cli_action"), run_src.index("resolve_iclip_target_dir"))

        launch_src = inspect.getsource(mac_window.launch)
        self.assertNotIn("verify_dir.mkdir", launch_src, "launch() must NEVER mkdir/write verify_dir on rejection")
        self.assertNotIn("gui_session_required", launch_src.split("write_text")[0] if "write_text" in launch_src else "")
        self.assertNotIn("write_text", launch_src, "launch() must not write report files directly on rejection")

    def test_blocker2_header_based_sqlite_audit_and_two_phase_coverage(self) -> None:
        # Static check: _run_e2e_pair must invoke audit_run_sqlite_files at least twice (after phase1 AND after phase2)
        e2e_src = inspect.getsource(outer_verifier._run_e2e_pair)
        self.assertGreaterEqual(
            e2e_src.count("audit_run_sqlite_files("),
            2,
            "_run_e2e_pair must audit SQLite files after BOTH phase1 and phase2",
        )
        # Static check: audit_run_sqlite_files must NOT use unescaped SQL NOT LIKE 'sqlite_%'
        audit_src = inspect.getsource(outer_verifier.audit_run_sqlite_files)
        self.assertNotIn("NOT LIKE 'sqlite_%'", audit_src, "SQL LIKE '_' wildcard falsely hides sqliteCache")

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp).resolve()
            fake_home = run_dir / "FakeHome"
            lib_dir = fake_home / "IsolatedLib"
            biz_db = lib_dir / "favbrain.sqlite3"
            _create_sqlite(biz_db, ["CREATE TABLE items (id INTEGER PRIMARY KEY)"])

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
            _create_sqlite(
                wk_ls,
                [
                    "CREATE TABLE ItemTable (id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, value BLOB)",
                    "INSERT INTO ItemTable (key, value) VALUES ('clipbrain_lang', X'7a006800')",
                    "INSERT INTO ItemTable (key, value) VALUES ('clipbrain_theme', X'6400610072006b00')",
                ],
            )

            # 1. Normal sample (with genuine SQLite internal table sqlite_sequence!) MUST pass with ZERO side-effect writes
            before_audit = _snapshot(run_dir)
            res1 = outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
            self.assertEqual(_snapshot(run_dir), before_audit, "audit_run_sqlite_files must be zero-side-effect read-only")
            self.assertEqual(res1["business_db"], str(biz_db))
            self.assertEqual(len(res1["webkit_localstorage_dbs"]), 1)
            self.assertEqual(res1["webkit_localstorage_dbs"][0]["tables"], ["ItemTable"])
            self.assertEqual(sorted(res1["webkit_localstorage_dbs"][0]["keys"]), ["clipbrain_lang", "clipbrain_theme"])

            # 2. Header-identified unknown SQLite DBs with NO suffix, .db, .sqlite MUST all be blocked!
            for rel_name in ("no_suffix_db", "extra.db", "extra.sqlite", "FakeHome/Library/WebKit/io.github.woshiniudunisaac.iclip/rogue.db"):
                extra = run_dir / rel_name
                _create_sqlite(extra, ["CREATE TABLE t (x INTEGER)"])
                with self.assertRaises(AssertionError, msg=f"Header-identified SQLite {rel_name} must be blocked"):
                    outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
                extra.unlink()

            # 3. Table named 'sqliteCache' (matches SQL LIKE 'sqlite_%' but NOT literal 'sqlite_') MUST be blocked!
            with contextlib.closing(sqlite3.connect(wk_ls)) as conn:
                conn.execute("CREATE TABLE sqliteCache (k TEXT)")
                conn.commit()
            with self.assertRaises(AssertionError, msg="Table 'sqliteCache' must NOT be excluded as system table"):
                outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
            with contextlib.closing(sqlite3.connect(wk_ls)) as conn:
                conn.execute("DROP TABLE sqliteCache")
                conn.commit()

            # 4. Symlinked SQLite DB pointing to allowed biz_db MUST be caught via raw-path check BEFORE resolve()
            link_db = run_dir / "alias_to_biz"
            link_db.symlink_to(biz_db)
            with self.assertRaises(AssertionError, msg="Symlink to SQLite DB must be rejected before resolve()"):
                outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
            link_db.unlink()

            # 5. Simulate phase2 adding a brand-new SQLite file after phase1 passed -> second audit MUST fail!
            outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
            phase2_added = run_dir / "phase2_extra"
            _create_sqlite(phase2_added, ["CREATE TABLE leaked (v TEXT)"])
            with self.assertRaises(AssertionError, msg="Phase2 newly created SQLite file must fail second audit"):
                outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)

    def test_blocker2_wal_uncheckpointed_valid_and_unknown_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()

            # Case 1 (valid-uncheckpointed): ItemTable + clipbrain_lang & clipbrain_theme exist ONLY in committed -wal
            run1 = root / "run_valid_wal"
            fake_home1 = run1 / "FakeHome"
            biz1 = fake_home1 / "IsolatedLib" / "favbrain.sqlite3"
            _create_sqlite(biz1, ["CREATE TABLE items (id INTEGER PRIMARY KEY)"])
            wk1 = (
                fake_home1
                / "Library"
                / "WebKit"
                / "io.github.woshiniudunisaac.iclip"
                / "WebsiteData"
                / "Default"
                / "originA"
                / "originA"
                / "LocalStorage"
                / "localstorage.sqlite3"
            )
            wal_bytes_1 = _create_stopped_wal_fixture(
                wk1,
                base_sql=[],
                wal_sql=[
                    "CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB NOT NULL)",
                    "INSERT INTO ItemTable VALUES ('clipbrain_lang', X'7a006800')",
                    "INSERT INTO ItemTable VALUES ('clipbrain_theme', X'6400610072006b00')",
                ],
            )
            self.assertGreater(wal_bytes_1, 0)
            before1 = _snapshot(run1)
            res1 = outer_verifier.audit_run_sqlite_files(run1, biz1, fake_home1)
            self.assertEqual(res1["webkit_localstorage_dbs"][0]["tables"], ["ItemTable"])
            self.assertEqual(sorted(res1["webkit_localstorage_dbs"][0]["keys"]), ["clipbrain_lang", "clipbrain_theme"])
            self.assertEqual(_snapshot(run1), before1, "Original valid-uncheckpointed files/metadata mutated!")

            # Case 2 (new-key-uncheckpointed): main DB has only 2 valid keys, committed -wal adds unknown key 'unlisted'
            run2 = root / "run_unknown_wal_key"
            fake_home2 = run2 / "FakeHome"
            biz2 = fake_home2 / "IsolatedLib" / "favbrain.sqlite3"
            _create_sqlite(biz2, ["CREATE TABLE items (id INTEGER PRIMARY KEY)"])
            wk2 = (
                fake_home2
                / "Library"
                / "WebKit"
                / "io.github.woshiniudunisaac.iclip"
                / "WebsiteData"
                / "Default"
                / "originB"
                / "originB"
                / "LocalStorage"
                / "localstorage.sqlite3"
            )
            wal_bytes_2 = _create_stopped_wal_fixture(
                wk2,
                base_sql=[
                    "CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB NOT NULL)",
                    "INSERT INTO ItemTable VALUES ('clipbrain_lang', X'7a006800')",
                    "INSERT INTO ItemTable VALUES ('clipbrain_theme', X'6400610072006b00')",
                ],
                wal_sql=[
                    "INSERT INTO ItemTable VALUES ('unlisted', X'31')",
                ],
            )
            self.assertGreater(wal_bytes_2, 0)
            before2 = _snapshot(run2)
            with self.assertRaises(AssertionError, msg="Uncheckpointed WAL key 'unlisted' MUST be rejected"):
                outer_verifier.audit_run_sqlite_files(run2, biz2, fake_home2)
            self.assertEqual(_snapshot(run2), before2, "Original new-key-uncheckpointed files/metadata mutated!")

            # Case 3 (symlinked -wal sidecar): MUST be rejected without following symlink target
            wal2_path = Path(str(wk2) + "-wal")
            wal2_path.unlink()
            wal2_path.symlink_to(biz2)
            with self.assertRaises(AssertionError, msg="Symlinked -wal sidecar must be rejected"):
                outer_verifier.audit_run_sqlite_files(run2, biz2, fake_home2)

    def test_blocker2_read_failure_header_and_dir_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            os.chmod(root, 0o700)
            run_dir = root / "run_read_fail"
            fake_home = run_dir / "home"
            biz_db = fake_home / "IsolatedLib" / "favbrain.sqlite3"
            _create_sqlite(biz_db, ["CREATE TABLE items (id INTEGER PRIMARY KEY)"])
            # Readable non-SQLite regular file must remain unaffected (not treated as DB or failure).
            plain_note = fake_home / "IsolatedLib" / "readme.txt"
            plain_note.write_text("plain non-sqlite content\n", encoding="utf-8")

            wk_ls = (
                fake_home
                / "Library"
                / "WebKit"
                / "io.github.woshiniudunisaac.iclip"
                / "WebsiteData"
                / "Default"
                / "origin"
                / "origin"
                / "LocalStorage"
                / "localstorage.sqlite3"
            )
            _create_sqlite(
                wk_ls,
                [
                    "CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB NOT NULL)",
                    "INSERT INTO ItemTable VALUES ('clipbrain_lang', X'7a006800')",
                    "INSERT INTO ItemTable VALUES ('clipbrain_theme', X'6400610072006b00')",
                    "INSERT INTO ItemTable VALUES ('unlisted', X'31')",
                ],
            )
            before = _snapshot(run_dir)

            # 1. File-header EPERM (bad-header): MUST fail closed with AssertionError, never ALLOW [].
            real_open = Path.open

            def _deny_header_open(self_path: Path, *args: object, **kwargs: object):
                if os.path.normpath(os.fspath(self_path)) == os.path.normpath(os.fspath(wk_ls)):
                    raise PermissionError(errno.EPERM, "Operation not permitted", os.fspath(self_path))
                return real_open(self_path, *args, **kwargs)

            with mock.patch.object(Path, "open", _deny_header_open):
                with self.assertRaises(AssertionError, msg="Unreadable file header (EPERM) MUST fail closed"):
                    outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
            self.assertEqual(_snapshot(run_dir), before, "Original tree mutated during bad-header failure")

            # 2. Directory-traversal EPERM (bad-dir): MUST fail closed via os.walk onerror, never ALLOW [].
            real_scandir = os.scandir
            denied_dir = os.path.normpath(os.fspath(wk_ls.parent))

            def _deny_dir_scandir(path: object = "."):
                if os.path.normpath(os.fspath(path)) == denied_dir:
                    raise PermissionError(errno.EPERM, "Operation not permitted", os.fspath(path))
                return real_scandir(path)

            with mock.patch.object(os, "scandir", _deny_dir_scandir):
                with self.assertRaises(AssertionError, msg="Unreadable directory traversal (EPERM) MUST fail closed"):
                    outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
            self.assertEqual(_snapshot(run_dir), before, "Original tree mutated during bad-dir failure")

            # 3. After read access is restored, original tree is identical and unknown key 'unlisted' is STILL rejected.
            self.assertEqual(_snapshot(run_dir), before)
            with self.assertRaises(AssertionError, msg="Restored read access MUST still reject unknown key 'unlisted'"):
                outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
            self.assertEqual(_snapshot(run_dir), before)

            # 4. Readable non-SQLite regular file alongside a valid WebKit DB MUST still pass cleanly.
            with contextlib.closing(sqlite3.connect(wk_ls)) as conn:
                conn.execute("DELETE FROM ItemTable WHERE key = 'unlisted'")
                conn.commit()
            res_ok = outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
            self.assertEqual(res_ok["webkit_localstorage_dbs"][0]["keys"], ["clipbrain_lang", "clipbrain_theme"])


_ALT_SERVICES_DDL = [
    (
        "CREATE TABLE alt_services ("
        "partition text NOT NULL, host text NOT NULL, alternateHost text NOT NULL, "
        "port int NOT NULL, alternatePort int NOT NULL, type int NOT NULL, "
        "creation_time int, expires_time int, UNIQUE(partition, host, port, type))"
    )
]
_ENHANCED_SECURITY_DDL = [
    "CREATE TABLE sites (site TEXT PRIMARY KEY NOT NULL, enhanced_security_state INT NOT NULL, last_modified REAL NOT NULL)",
    "CREATE INDEX idx_sites_enhanced_security_state ON sites(enhanced_security_state)",
]
_OBSERVATIONS_DDL = [
    (
        "CREATE TABLE ObservedDomains ("
        "domainID INTEGER PRIMARY KEY, registrableDomain TEXT NOT NULL UNIQUE ON CONFLICT FAIL, "
        "lastSeen REAL NOT NULL, hadUserInteraction INTEGER NOT NULL, "
        "mostRecentUserInteractionTime REAL NOT NULL, grandfathered INTEGER NOT NULL, "
        "isPrevalent INTEGER NOT NULL, isVeryPrevalent INTEGER NOT NULL, "
        "dataRecordsRemoved INTEGER NOT NULL, "
        "timesAccessedAsFirstPartyDueToUserInteraction INTEGER NOT NULL, "
        "timesAccessedAsFirstPartyDueToStorageAccessAPI INTEGER NOT NULL, "
        "isScheduledForAllButCookieDataRemoval INTEGER NOT NULL, "
        "mostRecentWebPushInteractionTime REAL NOT NULL)"
    ),
    "CREATE TABLE OperatingDates (year INTEGER NOT NULL, month INTEGER NOT NULL, monthDay INTEGER NOT NULL)",
    "CREATE UNIQUE INDEX OperatingDates_year_month_monthDay on OperatingDates (year, month, monthDay)",
    (
        "CREATE TABLE StorageAccessUnderTopFrameDomains ("
        "domainID INTEGER NOT NULL, topLevelDomainID INTEGER NOT NULL ON CONFLICT FAIL)"
    ),
    (
        "CREATE TABLE SubframeUnderTopFrameDomains ("
        "subFrameDomainID INTEGER NOT NULL, lastUpdated REAL NOT NULL, topFrameDomainID INTEGER NOT NULL)"
    ),
    (
        "CREATE TABLE SubresourceUnderTopFrameDomains ("
        "subresourceDomainID INTEGER NOT NULL, lastUpdated REAL NOT NULL, topFrameDomainID INTEGER NOT NULL)"
    ),
    (
        "CREATE TABLE SubresourceUniqueRedirectsFrom ("
        "subresourceDomainID INTEGER NOT NULL, fromDomainID INTEGER NOT NULL)"
    ),
    (
        "CREATE TABLE SubresourceUniqueRedirectsTo ("
        "subresourceDomainID INTEGER NOT NULL, lastUpdated REAL NOT NULL, toDomainID INTEGER NOT NULL)"
    ),
    (
        "CREATE TABLE TopFrameLinkDecorationsFrom ("
        "toDomainID INTEGER NOT NULL, lastUpdated REAL NOT NULL, fromDomainID INTEGER NOT NULL)"
    ),
    (
        "CREATE TABLE TopFrameLoadedThirdPartyScripts ("
        "topFrameDomainID INTEGER NOT NULL, subresourceDomainID INTEGER NOT NULL)"
    ),
    (
        "CREATE TABLE TopFrameUniqueRedirectsFrom ("
        "targetDomainID INTEGER NOT NULL, fromDomainID INTEGER NOT NULL)"
    ),
    (
        "CREATE TABLE TopFrameUniqueRedirectsTo ("
        "sourceDomainID INTEGER NOT NULL, toDomainID INTEGER NOT NULL)"
    ),
    (
        "CREATE TABLE TopFrameUniqueRedirectsToSinceSameSiteStrictEnforcement ("
        "sourceDomainID INTEGER NOT NULL, toDomainID INTEGER NOT NULL)"
    ),
    "CREATE TABLE TopLevelDomains (topLevelDomainID INTEGER PRIMARY KEY)",
]
_RESOURCE_MONITOR_DDL = [
    "CREATE TABLE records (host TEXT NOT NULL, access REAL NOT NULL)",
    "CREATE INDEX idx_records_access ON records(access)",
    "CREATE INDEX idx_records_host ON records(host)",
]


def _build_full_webkit_fixture(
    run_dir: Path,
    *,
    wal_only: bool = False,
    empty_wal_for_checkpointed: bool = False,
) -> tuple[Path, Path, dict[str, Path]]:
    """Build a synthetic stopped run tree with 1 business DB, 1 LocalStorage DB, and all 4 WebKit system caches."""
    fake_home = run_dir / "FakeHome"
    biz_db = fake_home / "IsolatedLib" / "favbrain.sqlite3"
    _create_sqlite(biz_db, ["CREATE TABLE items (id INTEGER PRIMARY KEY)"])

    wk_ls = (
        fake_home
        / "Library"
        / "WebKit"
        / outer_verifier.ICLIP_BUNDLE_ID
        / "WebsiteData"
        / "Default"
        / "originHash1"
        / "originHash1"
        / "LocalStorage"
        / "localstorage.sqlite3"
    )
    ls_sql = [
        "CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB NOT NULL)",
        "INSERT INTO ItemTable VALUES ('clipbrain_lang', X'65006e00')",
        "INSERT INTO ItemTable VALUES ('clipbrain_theme', X'6400610072006b00')",
    ]
    if wal_only:
        _create_stopped_wal_fixture(wk_ls, base_sql=[], wal_sql=ls_sql)
    else:
        _create_sqlite(wk_ls, ls_sql)

    paths: dict[str, Path] = {
        "localstorage": wk_ls,
        **{
            kind: fake_home.joinpath(*rel_parts)
            for kind, rel_parts in outer_verifier.WEBKIT_SYSTEM_CACHE_REL_PATHS.items()
        },
    }

    specs: list[tuple[str, list[str]]] = [
        ("alternative_services", _ALT_SERVICES_DDL),
        (
            "enhanced_security",
            [*_ENHANCED_SECURITY_DDL, "INSERT INTO sites VALUES ('127.0.0.1', 0, 1797724800.0)"],
        ),
        (
            "resource_load_statistics",
            [*_OBSERVATIONS_DDL, "INSERT INTO OperatingDates VALUES (2026, 11, 20)"],
        ),
        ("resource_monitor_throttler", _RESOURCE_MONITOR_DDL),
    ]
    for kind, stmts in specs:
        target = paths[kind]
        if wal_only:
            _create_stopped_wal_fixture(target, base_sql=[], wal_sql=stmts)
        else:
            _create_sqlite(target, stmts)
            if empty_wal_for_checkpointed and kind in ("enhanced_security", "resource_load_statistics"):
                Path(f"{target}-wal").write_bytes(b"")
    return fake_home, biz_db, paths


class WebKitSystemCacheAuditTests(unittest.TestCase):
    def test_four_webkit_system_caches_positive_wal_and_checkpointed_zero_side_effects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()

            # Phase-1-like: all 5 WebKit DBs have committed schema + rows strictly inside uncheckpointed -wal
            run_p1 = root / "phase1_wal"
            fake_home1, biz1, _paths1 = _build_full_webkit_fixture(run_p1, wal_only=True)
            before1 = _snapshot(run_p1)
            res1 = outer_verifier.audit_run_sqlite_files(run_p1, biz1, fake_home1)
            self.assertEqual(_snapshot(run_p1), before1, "Phase-1-like WAL audit mutated original tree")
            self.assertEqual(res1["business_db"], str(biz1))
            self.assertEqual(len(res1["webkit_localstorage_dbs"]), 1)
            self.assertEqual(
                sorted(item["kind"] for item in res1["webkit_system_cache_dbs"]),
                [
                    "alternative_services",
                    "enhanced_security",
                    "resource_load_statistics",
                    "resource_monitor_throttler",
                ],
            )
            by_kind1 = {item["kind"]: item for item in res1["webkit_system_cache_dbs"]}
            self.assertEqual(by_kind1["enhanced_security"]["summary"], {"sites": ["127.0.0.1"]})
            self.assertEqual(by_kind1["resource_load_statistics"]["summary"], {"operating_dates": [[2026, 11, 20]]})
            self.assertEqual(by_kind1["alternative_services"]["table_counts"], {"alt_services": 0})
            self.assertEqual(by_kind1["resource_monitor_throttler"]["table_counts"], {"records": 0})

            # Phase-2-like: checkpointed main DBs with 0-byte -wal sidecars + midnight 2-date OperatingDates
            run_p2 = root / "phase2_ckpt"
            fake_home2, biz2, paths2 = _build_full_webkit_fixture(
                run_p2, wal_only=False, empty_wal_for_checkpointed=True
            )
            with contextlib.closing(sqlite3.connect(paths2["resource_load_statistics"])) as conn:
                conn.execute("INSERT INTO OperatingDates VALUES (2026, 11, 21)")
                conn.commit()
            before2 = _snapshot(run_p2)
            res2 = outer_verifier.audit_run_sqlite_files(run_p2, biz2, fake_home2)
            self.assertEqual(_snapshot(run_p2), before2, "Phase-2-like checkpointed audit mutated original tree")
            by_kind2 = {item["kind"]: item for item in res2["webkit_system_cache_dbs"]}
            self.assertEqual(
                by_kind2["resource_load_statistics"]["summary"],
                {"operating_dates": [[2026, 11, 20], [2026, 11, 21]]},
            )

    def test_webkit_system_caches_reject_filename_only_and_whole_dir_bypass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            run_dir = root / "run_paths"
            fake_home, biz_db, _paths = _build_full_webkit_fixture(run_dir, wal_only=False)
            bundle = outer_verifier.ICLIP_BUNDLE_ID

            # 1. Valid-schema cache files placed at WRONG paths MUST all be rejected (no filename-only allowlist).
            wrong_path_cases = [
                (fake_home / "AlternativeService.sqlite", _ALT_SERVICES_DDL),
                (fake_home / "Library" / "Caches" / bundle / "WebKit" / "AlternativeService.sqlite", _ALT_SERVICES_DDL),
                (fake_home / "Library" / "Caches" / "other.bundle.id" / "WebKit" / "AlternativeServices" / "AlternativeService.sqlite", _ALT_SERVICES_DDL),
                (fake_home / "Library" / "WebKit" / bundle / "WebsiteData" / "EnhancedSecurity" / "sub" / "EnhancedSecuritySites.db", _ENHANCED_SECURITY_DDL),
                (fake_home / "Library" / "WebKit" / bundle / "WebsiteData" / "Other" / "observations.db", _OBSERVATIONS_DDL),
                (fake_home / "Library" / "WebKit" / bundle / "WebsiteData" / "ResourceMonitorPersistence.db", _RESOURCE_MONITOR_DDL),
                (
                    fake_home / "Library" / "WebKit" / bundle / "WebsiteData" / "Default" / "originA" / "originB" / "LocalStorage" / "localstorage.sqlite3",
                    ["CREATE TABLE ItemTable (key TEXT UNIQUE, value BLOB NOT NULL)"],
                ),
            ]
            for rogue, stmts in wrong_path_cases:
                _create_sqlite(rogue, stmts)
                with self.assertRaises(AssertionError, msg=f"Wrong-path DB must be rejected: {rogue}"):
                    outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
                rogue.unlink()

            # 2. Extra SQLite DB inside ANY of the 4 cache directories MUST be rejected (no whole-dir exemption).
            extra_inside_cache_dirs = [
                fake_home / "Library" / "Caches" / bundle / "WebKit" / "AlternativeServices" / "extra.sqlite",
                fake_home / "Library" / "WebKit" / bundle / "WebsiteData" / "EnhancedSecurity" / "extra.db",
                fake_home / "Library" / "WebKit" / bundle / "WebsiteData" / "ResourceLoadStatistics" / "no_ext_db",
                fake_home / "Library" / "WebKit" / bundle / "WebsiteData" / "ResourceMonitorThrottler" / "extra.sqlite3",
            ]
            for extra in extra_inside_cache_dirs:
                _create_sqlite(extra, ["CREATE TABLE t (x INTEGER)"])
                with self.assertRaises(AssertionError, msg=f"Extra DB inside cache dir must be rejected: {extra}"):
                    outer_verifier.audit_run_sqlite_files(run_dir, biz_db, fake_home)
                extra.unlink()

    def test_webkit_system_caches_reject_unknown_schema_and_abnormal_content_main_and_wal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()

            # Helper to run an isolated mutation on a fresh full fixture and assert REJECT + zero mutation.
            def assert_rejected(label: str, mutator) -> None:
                case_dir = root / label
                fake_home, biz_db, paths = _build_full_webkit_fixture(case_dir, wal_only=False)
                mutator(fake_home, biz_db, paths)
                before = _snapshot(case_dir)
                with self.assertRaises(AssertionError, msg=f"Case {label} MUST be rejected"):
                    outer_verifier.audit_run_sqlite_files(case_dir, biz_db, fake_home)
                self.assertEqual(_snapshot(case_dir), before, f"Audit mutated files on rejection case {label}")

            # 1. Unknown table (including sqliteCache!) & view/trigger & altered columns
            def _add_sqlite_cache_tbl(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                with contextlib.closing(sqlite3.connect(paths["alternative_services"])) as conn:
                    conn.execute("CREATE TABLE sqliteCache (k TEXT)")
                    conn.commit()

            assert_rejected("alt_extra_sqliteCache_table", _add_sqlite_cache_tbl)

            def _add_view(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                with contextlib.closing(sqlite3.connect(paths["enhanced_security"])) as conn:
                    conn.execute("CREATE VIEW v_sites AS SELECT * FROM sites")
                    conn.commit()

            assert_rejected("enhanced_security_view", _add_view)

            def _add_trigger(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                with contextlib.closing(sqlite3.connect(paths["resource_monitor_throttler"])) as conn:
                    conn.execute("CREATE TRIGGER tr_rec AFTER INSERT ON records BEGIN SELECT 1; END")
                    conn.commit()

            assert_rejected("resource_monitor_trigger", _add_trigger)

            def _extra_column(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                with contextlib.closing(sqlite3.connect(paths["resource_monitor_throttler"])) as conn:
                    conn.execute("ALTER TABLE records ADD COLUMN extra TEXT")
                    conn.commit()

            assert_rejected("resource_monitor_extra_col", _extra_column)

            def _missing_obs_table(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                with contextlib.closing(sqlite3.connect(paths["resource_load_statistics"])) as conn:
                    conn.execute("DROP TABLE TopLevelDomains")
                    conn.commit()

            assert_rejected("observations_missing_table", _missing_obs_table)

            # 2. Abnormal content in main DB AND uncheckpointed -wal
            def _alt_wal_row(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                target = paths["alternative_services"]
                target.unlink()
                _create_stopped_wal_fixture(
                    target,
                    base_sql=_ALT_SERVICES_DDL,
                    wal_sql=[
                        "INSERT INTO alt_services VALUES ('p', 'example.org', 'alt.example.org', 443, 443, 1, 1, 2)"
                    ],
                )

            assert_rejected("alt_services_nonempty_wal", _alt_wal_row)

            def _enhanced_external_site_wal(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                target = paths["enhanced_security"]
                target.unlink()
                _create_stopped_wal_fixture(
                    target,
                    base_sql=[*_ENHANCED_SECURITY_DDL, "INSERT INTO sites VALUES ('127.0.0.1', 0, 1797724800.0)"],
                    wal_sql=["INSERT INTO sites VALUES ('example.org', 0, 1797724800.0)"],
                )

            assert_rejected("enhanced_security_external_site_wal", _enhanced_external_site_wal)

            def _enhanced_nonzero_state(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                with contextlib.closing(sqlite3.connect(paths["enhanced_security"])) as conn:
                    conn.execute("UPDATE sites SET enhanced_security_state = 1")
                    conn.commit()

            assert_rejected("enhanced_security_nonzero_state", _enhanced_nonzero_state)

            def _obs_domain_wal(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                target = paths["resource_load_statistics"]
                target.unlink()
                _create_stopped_wal_fixture(
                    target,
                    base_sql=[*_OBSERVATIONS_DDL, "INSERT INTO OperatingDates VALUES (2026, 11, 20)"],
                    wal_sql=[
                        "INSERT INTO ObservedDomains VALUES (1, 'example.org', 1.0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0.0)"
                    ],
                )

            assert_rejected("observations_domain_wal", _obs_domain_wal)

            def _obs_invalid_date(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                with contextlib.closing(sqlite3.connect(paths["resource_load_statistics"])) as conn:
                    conn.execute("DELETE FROM OperatingDates")
                    conn.execute("INSERT INTO OperatingDates VALUES (2026, 1, 30)")  # Feb 30 (month is 0-indexed)
                    conn.commit()

            assert_rejected("observations_invalid_calendar_date", _obs_invalid_date)

            def _obs_too_many_dates(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                with contextlib.closing(sqlite3.connect(paths["resource_load_statistics"])) as conn:
                    conn.execute("INSERT INTO OperatingDates VALUES (2026, 11, 21)")
                    conn.execute("INSERT INTO OperatingDates VALUES (2026, 11, 22)")
                    conn.commit()

            assert_rejected("observations_three_dates", _obs_too_many_dates)

            def _rm_wal_row(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                target = paths["resource_monitor_throttler"]
                target.unlink()
                _create_stopped_wal_fixture(
                    target,
                    base_sql=_RESOURCE_MONITOR_DDL,
                    wal_sql=["INSERT INTO records VALUES ('example.org', 1797724800.0)"],
                )

            assert_rejected("resource_monitor_nonempty_wal", _rm_wal_row)

    def test_webkit_system_caches_reject_corruption_truncation_links_and_read_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()

            def assert_rejected(label: str, mutator) -> None:
                case_dir = root / label
                fake_home, biz_db, paths = _build_full_webkit_fixture(case_dir, wal_only=True)
                mutator(fake_home, biz_db, paths)
                before = _snapshot(case_dir)
                with self.assertRaises(AssertionError, msg=f"Case {label} MUST be rejected"):
                    outer_verifier.audit_run_sqlite_files(case_dir, biz_db, fake_home)
                self.assertEqual(_snapshot(case_dir), before, f"Audit mutated files on rejection case {label}")

            # 1. Corrupted header at known WebKit cache path (must NOT be silently skipped as non-SQLite)
            assert_rejected(
                "corrupt_cache_header",
                lambda _fh, _biz, paths: paths["enhanced_security"].write_bytes(b"NOT_A_SQLITE_FILE"),
            )

            # 2. Valid 16-byte SQLite header + garbage body at business DB or cache DB
            assert_rejected(
                "corrupt_biz_body",
                lambda _fh, biz, _paths: biz.write_bytes(outer_verifier.SQLITE_HEADER + b"\xff" * 4080),
            )
            assert_rejected(
                "corrupt_cache_body",
                lambda _fh, _biz, paths: paths["alternative_services"].write_bytes(
                    outer_verifier.SQLITE_HEADER + b"\xff" * 4080
                ),
            )

            # 3. Missing business DB
            assert_rejected("missing_biz_db", lambda _fh, biz, _paths: biz.unlink())

            # 4. Truncated -wal (1 byte cut off) and bit-flipped -wal last byte
            def _truncate_wal(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                wal = Path(f"{paths['enhanced_security']}-wal")
                data = wal.read_bytes()
                wal.write_bytes(data[:-1])

            assert_rejected("truncated_wal", _truncate_wal)

            def _bitflip_wal(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                wal = Path(f"{paths['observations' if 'observations' in paths else 'resource_load_statistics']}-wal")
                data = bytearray(wal.read_bytes())
                data[-1] ^= 0x01
                wal.write_bytes(bytes(data))

            assert_rejected("bitflipped_wal", _bitflip_wal)

            # 5. Corrupted rollback -journal header
            assert_rejected(
                "corrupt_journal",
                lambda _fh, _biz, paths: Path(f"{paths['resource_monitor_throttler']}-journal").write_bytes(
                    b"BADJRNL!" * 16
                ),
            )

            # 6. Orphan -wal when main cache DB is deleted, and orphan -wal at unknown path
            assert_rejected(
                "orphan_known_wal",
                lambda _fh, _biz, paths: paths["alternative_services"].unlink(),
            )
            assert_rejected(
                "orphan_unknown_wal",
                lambda fh, _biz, _paths: (fh / "rogue.db-wal").write_bytes(b"\x00" * 64),
            )

            # 7. Symlinked cache file and hardlinked cache file
            def _symlink_cache(_fh: Path, biz: Path, paths: dict[str, Path]) -> None:
                target = paths["alternative_services"]
                target.unlink()
                target.symlink_to(biz)

            assert_rejected("symlink_cache", _symlink_cache)

            def _hardlink_cache(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                outside = root / "outside_hardlink_target.sqlite"
                shutil.copyfile(paths["alternative_services"], outside)
                paths["alternative_services"].unlink()
                os.link(outside, paths["alternative_services"])

            assert_rejected("hardlink_cache", _hardlink_cache)

            # 8. Unreadable cache header EPERM & unreadable cache dir EPERM
            case_eperm = root / "cache_eperm"
            fake_home_e, biz_e, paths_e = _build_full_webkit_fixture(case_eperm, wal_only=True)
            before_e = _snapshot(case_eperm)
            target_cache = os.path.normpath(os.fspath(paths_e["enhanced_security"]))
            real_open = Path.open

            def _deny_cache_open(self_path: Path, *args: object, **kwargs: object):
                if os.path.normpath(os.fspath(self_path)) == target_cache:
                    raise PermissionError(errno.EPERM, "Operation not permitted", os.fspath(self_path))
                return real_open(self_path, *args, **kwargs)

            with mock.patch.object(Path, "open", _deny_cache_open):
                with self.assertRaises(AssertionError):
                    outer_verifier.audit_run_sqlite_files(case_eperm, biz_e, fake_home_e)
            self.assertEqual(_snapshot(case_eperm), before_e)

            # 9. Unreadable -wal EPERM & unreadable -journal EPERM
            target_wal = os.path.normpath(os.fspath(Path(f"{paths_e['enhanced_security']}-wal")))

            def _deny_wal_open(self_path: Path, *args: object, **kwargs: object):
                if os.path.normpath(os.fspath(self_path)) == target_wal:
                    raise PermissionError(errno.EPERM, "Operation not permitted", os.fspath(self_path))
                return real_open(self_path, *args, **kwargs)

            with mock.patch.object(Path, "open", _deny_wal_open):
                with self.assertRaises(AssertionError):
                    outer_verifier.audit_run_sqlite_files(case_eperm, biz_e, fake_home_e)
            self.assertEqual(_snapshot(case_eperm), before_e)

            case_jperm = root / "journal_eperm"
            fake_home_j, biz_j, paths_j = _build_full_webkit_fixture(case_jperm, wal_only=False)
            journal_path = Path(f"{paths_j['resource_monitor_throttler']}-journal")
            journal_path.write_bytes(b"\x00" * 512)
            before_j = _snapshot(case_jperm)
            target_journal = os.path.normpath(os.fspath(journal_path))

            def _deny_journal_open(self_path: Path, *args: object, **kwargs: object):
                if os.path.normpath(os.fspath(self_path)) == target_journal:
                    raise PermissionError(errno.EPERM, "Operation not permitted", os.fspath(self_path))
                return real_open(self_path, *args, **kwargs)

            with mock.patch.object(Path, "open", _deny_journal_open):
                with self.assertRaises(AssertionError):
                    outer_verifier.audit_run_sqlite_files(case_jperm, biz_j, fake_home_j)
            self.assertEqual(_snapshot(case_jperm), before_j)

    def test_wal_tail_corruption_vs_restart_reuse_and_rollback_journal_controls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            stage = root / "stage"
            stage.mkdir(mode=0o700)

            # Build real two-commit WAL, 1-bit tail-salt corruption, and real wal_checkpoint(RESTART) reuse.
            wal_stage_db = stage / "sites_wal.db"
            pre_restart_main = stage / "sites_pre_restart.db"
            post_restart_main = stage / "sites_post_restart.db"
            with contextlib.closing(sqlite3.connect(wal_stage_db)) as conn:
                self.assertEqual(conn.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
                conn.execute("PRAGMA wal_autocheckpoint=0")
                for stmt in _ENHANCED_SECURITY_DDL:
                    conn.execute(stmt)
                conn.execute("INSERT INTO sites VALUES ('127.0.0.1', 0, 1797724800.0)")
                conn.commit()
                self.assertEqual(conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0], 0)
                for ts in (1797724801.0, 1797724802.0):
                    conn.execute("UPDATE sites SET last_modified = ?", (ts,))
                    conn.commit()
                shutil.copyfile(wal_stage_db, pre_restart_main)
                fresh_two_wal = Path(f"{wal_stage_db}-wal").read_bytes()

                pgsize = int.from_bytes(fresh_two_wal[8:12], "big")
                self.assertEqual(len(fresh_two_wal), 32 + 2 * (24 + pgsize))
                salt1_flipped_wal = bytearray(fresh_two_wal)
                salt1_flipped_wal[-pgsize - 16] ^= 1
                salt2_flipped_wal = bytearray(fresh_two_wal)
                salt2_flipped_wal[-pgsize - 12] ^= 1

                # Real SQLite RESTART checkpoint reuse: leaves a stale-salt frame from the prior cycle.
                self.assertEqual(conn.execute("PRAGMA wal_checkpoint(RESTART)").fetchone()[0], 0)
                conn.execute("UPDATE sites SET last_modified = 1797724803.0")
                conn.commit()
                shutil.copyfile(wal_stage_db, post_restart_main)
                restart_reuse_wal = Path(f"{wal_stage_db}-wal").read_bytes()

            # Build real PERSIST inactive rollback journal (zeroed sector header, >= 512 bytes).
            persist_stage_db = stage / "sites_persist.db"
            with contextlib.closing(sqlite3.connect(persist_stage_db)) as conn:
                self.assertEqual(conn.execute("PRAGMA journal_mode=PERSIST").fetchone(), ("persist",))
                for stmt in _ENHANCED_SECURITY_DDL:
                    conn.execute(stmt)
                conn.execute("INSERT INTO sites VALUES ('127.0.0.1', 0, 1797724800.0)")
                conn.commit()
            persist_journal_bytes = Path(f"{persist_stage_db}-journal").read_bytes()
            self.assertGreaterEqual(len(persist_journal_bytes), 512)
            self.assertEqual(persist_journal_bytes[:28], b"\x00" * 28)

            def _make_sites_case(label: str, main_src: Path, side_ext: str, side_bytes: bytes) -> tuple[Path, Path, Path]:
                case_dir = root / label
                fake_home = case_dir / "FakeHome"
                biz_db = fake_home / "IsolatedLib" / "favbrain.sqlite3"
                _create_sqlite(biz_db, ["CREATE TABLE items (id INTEGER PRIMARY KEY)"])
                sites_db = fake_home.joinpath(*outer_verifier.WEBKIT_SYSTEM_CACHE_REL_PATHS["enhanced_security"])
                sites_db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                shutil.copyfile(main_src, sites_db)
                Path(f"{sites_db}{side_ext}").write_bytes(side_bytes)
                return case_dir, biz_db, fake_home

            # 1. Intact two-commit WAL MUST PASS (zero mutation).
            c_ok, biz_ok, fh_ok = _make_sites_case("fresh_two_commits", pre_restart_main, "-wal", fresh_two_wal)
            snap_ok = _snapshot(c_ok)
            res_ok = outer_verifier.audit_run_sqlite_files(c_ok, biz_ok, fh_ok)
            self.assertEqual(_snapshot(c_ok), snap_ok)
            self.assertEqual(res_ok["webkit_system_cache_dbs"][0]["summary"], {"sites": ["127.0.0.1"]})

            # 2. One-bit tail-salt error (salt1 or salt2) MUST REJECT as provably corrupted tail.
            for label, bad_wal in (
                ("one_bit_tail_salt1", bytes(salt1_flipped_wal)),
                ("one_bit_tail_salt2", bytes(salt2_flipped_wal)),
            ):
                c_bad, biz_bad, fh_bad = _make_sites_case(label, pre_restart_main, "-wal", bad_wal)
                snap_bad = _snapshot(c_bad)
                with self.assertRaises(AssertionError) as ctx:
                    outer_verifier.audit_run_sqlite_files(c_bad, biz_bad, fh_bad)
                self.assertIn("Corrupted SQLite WAL tail frame", str(ctx.exception))
                self.assertEqual(_snapshot(c_bad), snap_bad)

            # 3. Real wal_checkpoint(RESTART) reuse MUST FAIL CLOSED as explicitly unverified (never silently ACCEPT).
            c_reuse, biz_reuse, fh_reuse = _make_sites_case(
                "normal_sqlite_restart_reuse", post_restart_main, "-wal", restart_reuse_wal
            )
            snap_reuse = _snapshot(c_reuse)
            with self.assertRaises(AssertionError) as ctx_reuse:
                outer_verifier.audit_run_sqlite_files(c_reuse, biz_reuse, fh_reuse)
            self.assertIn("Unverified SQLite WAL tail frames", str(ctx_reuse.exception))
            self.assertEqual(_snapshot(c_reuse), snap_reuse)

            # 4. Normal inactive PERSIST rollback journal MUST PASS (zero mutation).
            c_per, biz_per, fh_per = _make_sites_case(
                "normal_inactive_persist", persist_stage_db, "-journal", persist_journal_bytes
            )
            snap_per = _snapshot(c_per)
            outer_verifier.audit_run_sqlite_files(c_per, biz_per, fh_per)
            self.assertEqual(_snapshot(c_per), snap_per)

            # 5. Header-only 8-byte valid rollback magic MUST REJECT; short zeroed fragment & truncated hot header MUST REJECT.
            truncated_hot_512 = bytearray(512)
            truncated_hot_512[0:8] = outer_verifier.SQLITE_JOURNAL_HEADER
            truncated_hot_512[8:12] = (1).to_bytes(4, "big")  # claims 1 page record, 0 follow
            truncated_hot_512[20:24] = (512).to_bytes(4, "big")
            truncated_hot_512[24:28] = (4096).to_bytes(4, "big")
            for label, bad_j in (
                ("header_only_rollback_8b", outer_verifier.SQLITE_JOURNAL_HEADER),
                ("short_zeroed_journal_8b", b"\x00" * 8),
                ("truncated_hot_journal_512b", bytes(truncated_hot_512)),
            ):
                c_j, biz_j, fh_j = _make_sites_case(label, persist_stage_db, "-journal", bad_j)
                snap_j = _snapshot(c_j)
                with self.assertRaises(AssertionError, msg=f"{label} MUST be rejected"):
                    outer_verifier.audit_run_sqlite_files(c_j, biz_j, fh_j)
                self.assertEqual(_snapshot(c_j), snap_j)

    def test_table_xinfo_generated_columns_and_declared_type_metadata_enforcement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()

            def _assert_rejected(label: str, mutator) -> None:
                case_dir = root / label
                fake_home, biz_db, paths = _build_full_webkit_fixture(case_dir, wal_only=False)
                mutator(fake_home, biz_db, paths)
                before = _snapshot(case_dir)
                with self.assertRaises(AssertionError, msg=f"{label} MUST be rejected"):
                    outer_verifier.audit_run_sqlite_files(case_dir, biz_db, fake_home)
                self.assertEqual(_snapshot(case_dir), before, f"Audit mutated files on rejection case {label}")

            # 1. Main DB VIRTUAL generated column (table_xinfo hidden=2)
            def _virtual_gen_main(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                with contextlib.closing(sqlite3.connect(paths["resource_monitor_throttler"])) as conn:
                    conn.execute("ALTER TABLE records ADD COLUMN extra INTEGER AS (length(host)) VIRTUAL")
                    conn.commit()

            _assert_rejected("extra_column_generated_main", _virtual_gen_main)

            # 2. WAL-only VIRTUAL generated column (table_xinfo hidden=2 only in -wal)
            def _virtual_gen_wal(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                target = paths["enhanced_security"]
                target.unlink()
                _create_stopped_wal_fixture(
                    target,
                    base_sql=[*_ENHANCED_SECURITY_DDL, "INSERT INTO sites VALUES ('127.0.0.1', 0, 1797724800.0)"],
                    wal_sql=["ALTER TABLE sites ADD COLUMN extra INTEGER AS (length(site)) VIRTUAL"],
                )

            _assert_rejected("extra_column_generated_wal", _virtual_gen_wal)

            # 3. STORED generated column in LocalStorage ItemTable (table_xinfo hidden=3)
            def _stored_gen_ls(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                target = paths["localstorage"]
                target.unlink()
                _create_sqlite(
                    target,
                    [
                        "CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB NOT NULL, extra INTEGER GENERATED ALWAYS AS (length(value)) STORED)",
                        "INSERT INTO ItemTable (key, value) VALUES ('clipbrain_lang', X'7A006800')",
                    ],
                )

            _assert_rejected("extra_column_stored_localstorage", _stored_gen_ls)

            # 4. Declared type mutation (records.access REAL -> BLOB, and ItemTable.value BLOB -> TEXT)
            def _records_type_blob(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                target = paths["resource_monitor_throttler"]
                target.unlink()
                _create_sqlite(
                    target,
                    [
                        "CREATE TABLE records (host TEXT NOT NULL, access BLOB NOT NULL)",
                        "CREATE INDEX idx_records_access ON records(access)",
                        "CREATE INDEX idx_records_host ON records(host)",
                    ],
                )

            _assert_rejected("different_declared_type_records", _records_type_blob)

            def _ls_type_text(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                target = paths["localstorage"]
                target.unlink()
                _create_sqlite(
                    target,
                    [
                        "CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value TEXT NOT NULL)",
                        "INSERT INTO ItemTable VALUES ('clipbrain_lang', 'zh')",
                    ],
                )

            _assert_rejected("different_declared_type_localstorage", _ls_type_text)

            # 5. Column metadata mutation (dropping NOT NULL / adding DEFAULT)
            def _records_nullable_default(_fh: Path, _biz: Path, paths: dict[str, Path]) -> None:
                target = paths["resource_monitor_throttler"]
                target.unlink()
                _create_sqlite(
                    target,
                    [
                        "CREATE TABLE records (host TEXT DEFAULT '', access REAL NOT NULL)",
                        "CREATE INDEX idx_records_access ON records(access)",
                        "CREATE INDEX idx_records_host ON records(host)",
                    ],
                )

            _assert_rejected("different_notnull_default_records", _records_nullable_default)

            # 6. Legal SQLite case variation (lowercase text/int/real in DDL) MUST PASS
            case_lower = root / "legal_lowercase_ddl"
            fh_l, biz_l, paths_l = _build_full_webkit_fixture(case_lower, wal_only=False)
            paths_l["resource_monitor_throttler"].unlink()
            _create_sqlite(
                paths_l["resource_monitor_throttler"],
                [
                    "CREATE TABLE records (host text NOT NULL, access real NOT NULL)",
                    "CREATE INDEX idx_records_access ON records(access)",
                    "CREATE INDEX idx_records_host ON records(host)",
                ],
            )
            before_l = _snapshot(case_lower)
            outer_verifier.audit_run_sqlite_files(case_lower, biz_l, fh_l)
            self.assertEqual(_snapshot(case_lower), before_l)


if __name__ == "__main__":
    unittest.main()
