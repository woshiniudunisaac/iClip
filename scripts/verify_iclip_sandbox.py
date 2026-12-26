"""Reproducible Seatbelt-isolated outer verification harness for packaged macOS iClip.app.

Domain: Packaged desktop acceptance verification (Seatbelt pre-gate + M1-M3 isolation + M6 faults + 2x Phase1/Phase2).
IO: Copies dist/iClip.app into a private 0700 /private/tmp sandbox, never touches real user dirs/libraries/processes/network.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import errno
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import signal
import socket
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
import time
from typing import Any, Iterator

EXPECTED_NOTE = "实测笔记：这是关闭前五百毫秒内敲下的最后一个字：稳"
EXPECTED_NOTE_SHA256 = hashlib.sha256(EXPECTED_NOTE.encode("utf-8")).hexdigest()
ICLIP_BUNDLE_ID = "io.github.woshiniudunisaac.iclip"
SQLITE_HEADER = b"SQLite format 3\x00"
SQLITE_JOURNAL_HEADER = b"\xd9\xd5\x05\xf9\x20\xa1\x63\xd7"
SQLITE_JOURNAL_MIN_SECTOR_SIZE = 512
SQLITE_WAL_MAGIC_LE = 0x377F0682
SQLITE_WAL_MAGIC_BE = 0x377F0683
SQLITE_WAL_FORMAT = 3007000
SQLITE_VALID_PAGE_SIZES = frozenset((512, 1024, 2048, 4096, 8192, 16384, 32768, 65536))
ALLOWED_WEBKIT_TABLES = frozenset(("ItemTable",))
ALLOWED_WEBKIT_KEYS = frozenset(("clipbrain_lang", "clipbrain_theme"))
# PRAGMA table_xinfo tuple: (name, UPPER(declared_type), notnull, dflt_value, pk, hidden).
ColumnXInfo = tuple[str, str, int, str | None, int, int]
ALLOWED_WEBKIT_LOCALSTORAGE_COLUMN_SCHEMAS: frozenset[tuple[ColumnXInfo, ...]] = frozenset(
    (
        (
            ("key", "TEXT", 0, None, 0, 0),
            ("value", "BLOB", 1, None, 0, 0),
        ),
        (
            ("id", "INTEGER", 0, None, 1, 0),
            ("key", "TEXT", 0, None, 0, 0),
            ("value", "BLOB", 0, None, 0, 0),
        ),
    )
)
ALLOWED_ENHANCED_SECURITY_SITES = frozenset(("127.0.0.1",))
WEBKIT_SYSTEM_CACHE_REL_PATHS: dict[str, tuple[str, ...]] = {
    "alternative_services": (
        "Library",
        "Caches",
        ICLIP_BUNDLE_ID,
        "WebKit",
        "AlternativeServices",
        "AlternativeService.sqlite",
    ),
    "enhanced_security": (
        "Library",
        "WebKit",
        ICLIP_BUNDLE_ID,
        "WebsiteData",
        "EnhancedSecurity",
        "EnhancedSecuritySites.db",
    ),
    "resource_load_statistics": (
        "Library",
        "WebKit",
        ICLIP_BUNDLE_ID,
        "WebsiteData",
        "ResourceLoadStatistics",
        "observations.db",
    ),
    "resource_monitor_throttler": (
        "Library",
        "WebKit",
        ICLIP_BUNDLE_ID,
        "WebsiteData",
        "ResourceMonitorThrottler",
        "ResourceMonitorPersistence.db",
    ),
}
WEBKIT_SYSTEM_CACHE_SCHEMAS: dict[str, dict[str, tuple[ColumnXInfo, ...]]] = {
    "alternative_services": {
        "alt_services": (
            ("partition", "TEXT", 1, None, 0, 0),
            ("host", "TEXT", 1, None, 0, 0),
            ("alternateHost", "TEXT", 1, None, 0, 0),
            ("port", "INT", 1, None, 0, 0),
            ("alternatePort", "INT", 1, None, 0, 0),
            ("type", "INT", 1, None, 0, 0),
            ("creation_time", "INT", 0, None, 0, 0),
            ("expires_time", "INT", 0, None, 0, 0),
        ),
    },
    "enhanced_security": {
        "sites": (
            ("site", "TEXT", 1, None, 1, 0),
            ("enhanced_security_state", "INT", 1, None, 0, 0),
            ("last_modified", "REAL", 1, None, 0, 0),
        ),
    },
    "resource_load_statistics": {
        "ObservedDomains": (
            ("domainID", "INTEGER", 0, None, 1, 0),
            ("registrableDomain", "TEXT", 1, None, 0, 0),
            ("lastSeen", "REAL", 1, None, 0, 0),
            ("hadUserInteraction", "INTEGER", 1, None, 0, 0),
            ("mostRecentUserInteractionTime", "REAL", 1, None, 0, 0),
            ("grandfathered", "INTEGER", 1, None, 0, 0),
            ("isPrevalent", "INTEGER", 1, None, 0, 0),
            ("isVeryPrevalent", "INTEGER", 1, None, 0, 0),
            ("dataRecordsRemoved", "INTEGER", 1, None, 0, 0),
            ("timesAccessedAsFirstPartyDueToUserInteraction", "INTEGER", 1, None, 0, 0),
            ("timesAccessedAsFirstPartyDueToStorageAccessAPI", "INTEGER", 1, None, 0, 0),
            ("isScheduledForAllButCookieDataRemoval", "INTEGER", 1, None, 0, 0),
            ("mostRecentWebPushInteractionTime", "REAL", 1, None, 0, 0),
        ),
        "OperatingDates": (
            ("year", "INTEGER", 1, None, 0, 0),
            ("month", "INTEGER", 1, None, 0, 0),
            ("monthDay", "INTEGER", 1, None, 0, 0),
        ),
        "StorageAccessUnderTopFrameDomains": (
            ("domainID", "INTEGER", 1, None, 0, 0),
            ("topLevelDomainID", "INTEGER", 1, None, 0, 0),
        ),
        "SubframeUnderTopFrameDomains": (
            ("subFrameDomainID", "INTEGER", 1, None, 0, 0),
            ("lastUpdated", "REAL", 1, None, 0, 0),
            ("topFrameDomainID", "INTEGER", 1, None, 0, 0),
        ),
        "SubresourceUnderTopFrameDomains": (
            ("subresourceDomainID", "INTEGER", 1, None, 0, 0),
            ("lastUpdated", "REAL", 1, None, 0, 0),
            ("topFrameDomainID", "INTEGER", 1, None, 0, 0),
        ),
        "SubresourceUniqueRedirectsFrom": (
            ("subresourceDomainID", "INTEGER", 1, None, 0, 0),
            ("fromDomainID", "INTEGER", 1, None, 0, 0),
        ),
        "SubresourceUniqueRedirectsTo": (
            ("subresourceDomainID", "INTEGER", 1, None, 0, 0),
            ("lastUpdated", "REAL", 1, None, 0, 0),
            ("toDomainID", "INTEGER", 1, None, 0, 0),
        ),
        "TopFrameLinkDecorationsFrom": (
            ("toDomainID", "INTEGER", 1, None, 0, 0),
            ("lastUpdated", "REAL", 1, None, 0, 0),
            ("fromDomainID", "INTEGER", 1, None, 0, 0),
        ),
        "TopFrameLoadedThirdPartyScripts": (
            ("topFrameDomainID", "INTEGER", 1, None, 0, 0),
            ("subresourceDomainID", "INTEGER", 1, None, 0, 0),
        ),
        "TopFrameUniqueRedirectsFrom": (
            ("targetDomainID", "INTEGER", 1, None, 0, 0),
            ("fromDomainID", "INTEGER", 1, None, 0, 0),
        ),
        "TopFrameUniqueRedirectsTo": (
            ("sourceDomainID", "INTEGER", 1, None, 0, 0),
            ("toDomainID", "INTEGER", 1, None, 0, 0),
        ),
        "TopFrameUniqueRedirectsToSinceSameSiteStrictEnforcement": (
            ("sourceDomainID", "INTEGER", 1, None, 0, 0),
            ("toDomainID", "INTEGER", 1, None, 0, 0),
        ),
        "TopLevelDomains": (
            ("topLevelDomainID", "INTEGER", 0, None, 1, 0),
        ),
    },
    "resource_monitor_throttler": {
        "records": (
            ("host", "TEXT", 1, None, 0, 0),
            ("access", "REAL", 1, None, 0, 0),
        ),
    },
}


def _has_sqlite_header(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(len(SQLITE_HEADER)) == SQLITE_HEADER
    except OSError as exc:
        raise AssertionError(f"Cannot read file header while auditing SQLite files: {path}: {exc}") from exc


def _has_symlink_component(root: Path, raw_path: Path) -> bool:
    rel = raw_path.relative_to(root)
    cursor = root
    for part in rel.parts:
        cursor = cursor / part
        try:
            st = os.lstat(cursor)
        except OSError as exc:
            raise AssertionError(f"Cannot stat path component while auditing SQLite files: {cursor}: {exc}") from exc
        if stat.S_ISLNK(st.st_mode):
            return True
    return False


def _read_sqlite_page_size(raw_db_path: Path) -> int:
    try:
        with raw_db_path.open("rb") as fh:
            db_hdr = fh.read(100)
    except OSError as exc:
        raise AssertionError(f"Cannot read SQLite DB header for {raw_db_path}: {exc}") from exc
    if len(db_hdr) < 100 or db_hdr[: len(SQLITE_HEADER)] != SQLITE_HEADER:
        raise AssertionError(f"Truncated or invalid SQLite header on {raw_db_path}")
    raw_ps = struct.unpack_from(">H", db_hdr, 16)[0]
    db_pgsize = 65536 if raw_ps == 1 else raw_ps
    if db_pgsize not in SQLITE_VALID_PAGE_SIZES:
        raise AssertionError(f"Invalid SQLite page size ({db_pgsize}) on {raw_db_path}")
    return db_pgsize


def _wal_checksum(data: bytes, *, big_endian: bool, s0: int = 0, s1: int = 0) -> tuple[int, int]:
    fmt = ">II" if big_endian else "<II"
    for off in range(0, len(data), 8):
        x0, x1 = struct.unpack_from(fmt, data, off)
        s0 = (s0 + x0 + s1) & 0xFFFFFFFF
        s1 = (s1 + x1 + s0) & 0xFFFFFFFF
    return s0, s1


def _validate_wal_file(raw_db_path: Path, wal_path: Path) -> None:
    """Fail-closed validation of a stopped SQLite WAL file.

    Verifies WAL header, frame alignment, and cumulative frame checksums across every frame.
    Rejects both provable tail corruption (e.g., bit-flipped salt whose frame checksum still chains
    from the active WAL generation) and unverifiable stale-salt trailing frames (e.g., RESTART-checkpoint
    reuse where prior WAL header/prefix frames were overwritten and tail completeness cannot be proven).
    """
    db_pgsize = _read_sqlite_page_size(raw_db_path)
    try:
        wal_bytes = wal_path.read_bytes()
    except OSError as exc:
        raise AssertionError(f"Cannot read SQLite WAL bytes for {wal_path}: {exc}") from exc

    if len(wal_bytes) == 0:
        return
    if len(wal_bytes) < 32:
        raise AssertionError(f"Truncated SQLite WAL header ({len(wal_bytes)} bytes): {wal_path}")

    magic, fmt, pgsize, ckpt_seq, salt1, salt2, ck1, ck2 = struct.unpack_from(">IIIIIIII", wal_bytes, 0)
    if magic not in (SQLITE_WAL_MAGIC_LE, SQLITE_WAL_MAGIC_BE):
        raise AssertionError(f"Invalid SQLite WAL magic (0x{magic:08x}): {wal_path}")
    if fmt != SQLITE_WAL_FORMAT:
        raise AssertionError(f"Unsupported SQLite WAL format ({fmt}): {wal_path}")
    if pgsize != db_pgsize:
        raise AssertionError(f"SQLite WAL page size ({pgsize}) mismatches DB ({db_pgsize}): {wal_path}")

    big_endian = magic == SQLITE_WAL_MAGIC_BE
    h0, h1 = _wal_checksum(wal_bytes[:24], big_endian=big_endian)
    if (h0, h1) != (ck1, ck2):
        raise AssertionError(f"Invalid SQLite WAL header checksum: {wal_path}")

    frame_size = 24 + pgsize
    rem = len(wal_bytes) - 32
    if rem % frame_size != 0:
        raise AssertionError(f"Unaligned/truncated SQLite WAL frame payload ({len(wal_bytes)} bytes): {wal_path}")

    nframes = rem // frame_size
    if nframes == 0:
        return

    s0, s1 = h0, h1
    valid_frames = 0
    for idx in range(nframes):
        foff = 32 + idx * frame_size
        pgno, _db_sz, fs1, fs2, fck1, fck2 = struct.unpack_from(">IIIIII", wal_bytes, foff)
        ns0, ns1 = _wal_checksum(wal_bytes[foff : foff + 8], big_endian=big_endian, s0=s0, s1=s1)
        ns0, ns1 = _wal_checksum(wal_bytes[foff + 24 : foff + 24 + pgsize], big_endian=big_endian, s0=ns0, s1=ns1)
        if (fs1, fs2) == (salt1, salt2):
            if pgno == 0:
                raise AssertionError(f"Invalid SQLite WAL page number 0 at frame {idx}: {wal_path}")
            if (ns0, ns1) != (fck1, fck2):
                raise AssertionError(f"Corrupted SQLite WAL frame checksum at frame {idx}: {wal_path}")
            s0, s1 = ns0, ns1
            valid_frames += 1
            continue

        later_current_salt = any(
            struct.unpack_from(">II", wal_bytes, 32 + j * frame_size + 8) == (salt1, salt2)
            for j in range(idx + 1, nframes)
        )
        if (
            valid_frames == 0
            or ckpt_seq == 0
            or (ns0, ns1) == (fck1, fck2)
            or fs1 == salt1
            or fs2 == salt2
            or later_current_salt
        ):
            raise AssertionError(
                f"Corrupted SQLite WAL tail frame {idx}/{nframes} (active-generation salt mismatch): {wal_path}"
            )
        raise AssertionError(
            f"Unverified SQLite WAL tail frames starting at frame {idx}/{nframes} "
            f"(stale salt cannot be proven distinct from corrupted tail commit without prior WAL state): {wal_path}"
        )


def _journal_page_checksum(page: bytes, nonce: int) -> int:
    cksum = nonce & 0xFFFFFFFF
    idx = len(page) - 200
    while idx > 0:
        cksum = (cksum + page[idx]) & 0xFFFFFFFF
        idx -= 200
    return cksum


def _validate_journal_file(raw_db_path: Path, journal_path: Path) -> None:
    """Fail-closed validation of a SQLite rollback journal (empty, valid PERSIST zeroed, or complete hot journal)."""
    db_pgsize = _read_sqlite_page_size(raw_db_path)
    try:
        journal_bytes = journal_path.read_bytes()
    except OSError as exc:
        raise AssertionError(f"Cannot read SQLite journal file {journal_path}: {exc}") from exc

    total_len = len(journal_bytes)
    if total_len == 0:
        return
    if total_len < 8:
        raise AssertionError(f"Corrupted SQLite rollback journal header ({total_len} bytes): {journal_path}")

    magic = journal_bytes[:8]
    if magic == b"\x00" * 8:
        # Legitimate inactive PERSIST journal has at least one sector (>= 512 bytes) with zeroed 28-byte header.
        if total_len < SQLITE_JOURNAL_MIN_SECTOR_SIZE or journal_bytes[:28] != b"\x00" * 28:
            raise AssertionError(
                f"Truncated or malformed inactive SQLite rollback journal ({total_len} bytes): {journal_path}"
            )
        return

    if magic != SQLITE_JOURNAL_HEADER:
        raise AssertionError(f"Corrupted SQLite rollback journal header: {journal_path}")

    if total_len < SQLITE_JOURNAL_MIN_SECTOR_SIZE:
        raise AssertionError(
            f"Truncated SQLite rollback journal header ({total_len} bytes): {journal_path}"
        )

    off = 0
    while off < total_len:
        if total_len - off < 28:
            raise AssertionError(
                f"Truncated SQLite rollback journal segment header at offset {off}: {journal_path}"
            )
        seg_magic = journal_bytes[off : off + 8]
        if seg_magic == b"\x00" * 8:
            if total_len - off < SQLITE_JOURNAL_MIN_SECTOR_SIZE or journal_bytes[off : off + 28] != b"\x00" * 28:
                raise AssertionError(
                    f"Malformed trailing inactive SQLite rollback journal segment at offset {off}: {journal_path}"
                )
            return
        if seg_magic != SQLITE_JOURNAL_HEADER:
            raise AssertionError(
                f"Corrupted SQLite rollback journal segment header at offset {off}: {journal_path}"
            )

        page_cnt, nonce, _db_pages, sector_sz, pg_sz = struct.unpack_from(">iIIII", journal_bytes, off + 8)
        norm_sector = SQLITE_JOURNAL_MIN_SECTOR_SIZE if sector_sz == 0 else sector_sz
        if norm_sector not in SQLITE_VALID_PAGE_SIZES or norm_sector < SQLITE_JOURNAL_MIN_SECTOR_SIZE:
            raise AssertionError(
                f"Invalid SQLite rollback journal sector size ({sector_sz}) at offset {off}: {journal_path}"
            )
        if off + norm_sector > total_len:
            raise AssertionError(
                f"Truncated SQLite rollback journal sector header at offset {off}: {journal_path}"
            )
        if pg_sz != db_pgsize:
            raise AssertionError(
                f"SQLite rollback journal page size ({pg_sz}) mismatches DB ({db_pgsize}): {journal_path}"
            )
        if page_cnt < -1:
            raise AssertionError(
                f"Invalid SQLite rollback journal page count ({page_cnt}) at offset {off}: {journal_path}"
            )

        rec_sz = 4 + pg_sz + 4
        pos = off + norm_sector
        if page_cnt == -1:
            rem = total_len - pos
            if rem <= 0 or rem % rec_sz != 0:
                raise AssertionError(
                    f"Truncated/unaligned SQLite rollback journal records at offset {off}: {journal_path}"
                )
            count = rem // rec_sz
        else:
            count = page_cnt
            if pos + count * rec_sz > total_len:
                raise AssertionError(
                    f"Truncated SQLite rollback journal page records (need {count}) at offset {off}: {journal_path}"
                )

        for rec_idx in range(count):
            pgno = struct.unpack_from(">I", journal_bytes, pos)[0]
            if pgno == 0:
                raise AssertionError(
                    f"Invalid SQLite rollback journal page number 0 at segment offset {off} record {rec_idx}: {journal_path}"
                )
            page_data = journal_bytes[pos + 4 : pos + 4 + pg_sz]
            stored_cksum = struct.unpack_from(">I", journal_bytes, pos + 4 + pg_sz)[0]
            if stored_cksum != _journal_page_checksum(page_data, nonce):
                raise AssertionError(
                    f"Corrupted SQLite rollback journal page checksum at segment offset {off} record {rec_idx}: {journal_path}"
                )
            pos += rec_sz

        if pos == total_len:
            return
        next_off = ((pos + norm_sector - 1) // norm_sector) * norm_sector
        if next_off == total_len:
            if journal_bytes[pos:total_len] != b"\x00" * (total_len - pos):
                raise AssertionError(
                    f"Non-zero trailing padding in SQLite rollback journal after offset {pos}: {journal_path}"
                )
            return
        if next_off > total_len:
            raise AssertionError(
                f"Truncated trailing padding in SQLite rollback journal after offset {pos}: {journal_path}"
            )
        off = next_off


@contextlib.contextmanager
def _open_sqlite_copy_committed(raw_path: Path) -> Iterator[sqlite3.Connection]:
    """Copy a stopped SQLite DB and any companion -wal/-journal into an exclusive 0700 temp dir and open safely.

    Never opens a connection, checkpoints, or creates sidecars on the original files; fails closed on any
    companion stat/symlink/hardlink/WAL/journal/copy/integrity error.
    """
    try:
        main_st = os.lstat(raw_path)
    except OSError as exc:
        raise AssertionError(f"Cannot stat SQLite database {raw_path}: {exc}") from exc
    if stat.S_ISLNK(main_st.st_mode) or not stat.S_ISREG(main_st.st_mode):
        raise AssertionError(f"Invalid SQLite database (symlink or non-regular): {raw_path}")
    if main_st.st_nlink != 1:
        raise AssertionError(f"Unexpected hardlinked SQLite database: {raw_path}")

    wal_src = Path(f"{raw_path}-wal")
    journal_src = Path(f"{raw_path}-journal")
    wal_exists = False
    journal_exists = False
    for sidecar in (wal_src, Path(f"{raw_path}-shm"), journal_src):
        try:
            st = os.lstat(sidecar)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise AssertionError(f"Cannot stat SQLite companion file {sidecar}: {exc}") from exc
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            raise AssertionError(f"Invalid SQLite companion file (symlink or non-regular): {sidecar}")
        if st.st_nlink != 1:
            raise AssertionError(f"Unexpected hardlinked SQLite companion file: {sidecar}")
        if sidecar == wal_src:
            wal_exists = True
        elif sidecar == journal_src:
            journal_exists = True

    if wal_exists:
        _validate_wal_file(raw_path, wal_src)
    if journal_exists:
        _validate_journal_file(raw_path, journal_src)

    try:
        with tempfile.TemporaryDirectory(prefix="iclip_sqlite_audit_") as tmp_str:
            tmp_dir = Path(tmp_str)
            os.chmod(tmp_dir, 0o700)
            copy_db = tmp_dir / raw_path.name
            shutil.copyfile(raw_path, copy_db)
            if wal_exists:
                shutil.copyfile(wal_src, Path(f"{copy_db}-wal"))
            if journal_exists:
                shutil.copyfile(journal_src, Path(f"{copy_db}-journal"))
            # Open standard SQLite strictly on the private copy so committed WAL/journal state is recovered cleanly.
            with contextlib.closing(sqlite3.connect(str(copy_db), timeout=5.0)) as conn:
                conn.execute("PRAGMA trusted_schema = OFF")
                quick_check = conn.execute("PRAGMA quick_check").fetchall()
                if quick_check != [("ok",)]:
                    raise AssertionError(f"SQLite integrity quick_check failed for {raw_path}: {quick_check}")
                conn.execute("PRAGMA query_only = ON")
                yield conn
    except AssertionError:
        raise
    except (OSError, sqlite3.Error) as exc:
        raise AssertionError(f"Failed to reliably copy or inspect SQLite file {raw_path}: {exc}") from exc


def _read_table_xinfo(conn: sqlite3.Connection, tbl: str) -> tuple[ColumnXInfo, ...]:
    """Read complete SQLite column metadata via PRAGMA table_xinfo (including hidden/virtual/stored generated columns)."""
    rows = conn.execute(f'PRAGMA table_xinfo("{tbl}")').fetchall()
    return tuple(
        (
            str(name),
            str(col_type or "").strip().upper(),
            int(notnull),
            None if dflt_value is None else str(dflt_value),
            int(pk),
            int(hidden),
        )
        for _cid, name, col_type, notnull, dflt_value, pk, hidden in rows
    )


def _check_webkit_schema_objects(conn: sqlite3.Connection, raw_path: Path, expected_tables: frozenset[str]) -> list[str]:
    disallowed_objs = conn.execute(
        "SELECT type, name FROM sqlite_master WHERE type NOT IN ('table', 'index') ORDER BY type, name"
    ).fetchall()
    if disallowed_objs:
        raise AssertionError(f"Unexpected SQLite views/triggers in WebKit DB {raw_path}: {disallowed_objs}")

    all_table_rows = conn.execute(
        "SELECT name, COALESCE(sql, '') FROM sqlite_master WHERE type = 'table'"
    ).fetchall()
    virtual_tables = [
        str(name)
        for name, sql in all_table_rows
        if str(sql).lstrip().upper().startswith("CREATE VIRTUAL TABLE")
    ]
    if virtual_tables:
        raise AssertionError(f"Unexpected virtual tables in WebKit DB {raw_path}: {virtual_tables}")
    # Exclude ONLY literal 'sqlite_' internal system tables (never SQL LIKE '_' wildcard!).
    tables = sorted(str(name) for name, _sql in all_table_rows if not str(name).startswith("sqlite_"))
    if set(tables) != expected_tables:
        raise AssertionError(f"Unexpected tables in WebKit DB {raw_path}: {tables}")

    bad_indexes = [
        (str(name), str(tbl_name))
        for name, tbl_name in conn.execute(
            "SELECT name, tbl_name FROM sqlite_master WHERE type = 'index'"
        ).fetchall()
        if str(tbl_name) not in expected_tables
    ]
    if bad_indexes:
        raise AssertionError(f"Unexpected index targets in WebKit DB {raw_path}: {bad_indexes}")

    return tables


def _inspect_sqlite_copy_committed(raw_path: Path) -> tuple[list[str], list[str]]:
    """Copy a stopped WebKit LocalStorage DB and any companion -wal into an exclusive 0700 temp dir and read committed state.

    Never opens a connection, checkpoints, or creates sidecars on the original files; fails closed on copy/read error.
    """
    with _open_sqlite_copy_committed(raw_path) as conn:
        tables = _check_webkit_schema_objects(conn, raw_path, ALLOWED_WEBKIT_TABLES)
        col_xinfo = _read_table_xinfo(conn, "ItemTable")
        if col_xinfo not in ALLOWED_WEBKIT_LOCALSTORAGE_COLUMN_SCHEMAS:
            raise AssertionError(
                f"Unexpected column metadata in WebKit localstorage ItemTable {raw_path}: {col_xinfo!r}"
            )
        raw_keys = [row[0] for row in conn.execute('SELECT key FROM "ItemTable"').fetchall()]
        if any(not isinstance(k, str) for k in raw_keys):
            raise AssertionError(f"Non-string keys in WebKit localstorage {raw_path}: {raw_keys!r}")
        keys = sorted(raw_keys)
        unknown_keys = sorted(set(keys) - ALLOWED_WEBKIT_KEYS)
        if unknown_keys:
            raise AssertionError(f"Unexpected keys in WebKit localstorage {raw_path}: {unknown_keys}")
        return tables, keys


def _inspect_webkit_system_cache_copy_committed(raw_path: Path, cache_kind: str) -> dict[str, Any]:
    """Validate exact schema (full table_xinfo metadata) and committed content for a macOS WebKit local cache DB."""
    expected_schema = WEBKIT_SYSTEM_CACHE_SCHEMAS[cache_kind]
    expected_tables = frozenset(expected_schema.keys())

    with _open_sqlite_copy_committed(raw_path) as conn:
        tables = _check_webkit_schema_objects(conn, raw_path, expected_tables)
        for tbl in tables:
            col_xinfo = _read_table_xinfo(conn, tbl)
            if col_xinfo != expected_schema[tbl]:
                raise AssertionError(
                    f"Unexpected column metadata in WebKit {cache_kind} table {tbl} ({raw_path}): "
                    f"got={col_xinfo!r} expected={expected_schema[tbl]!r}"
                )

        table_counts: dict[str, int] = {}
        summary: dict[str, Any] = {}

        if cache_kind == "alternative_services":
            count = int(conn.execute('SELECT COUNT(*) FROM "alt_services"').fetchone()[0])
            table_counts["alt_services"] = count
            if count != 0:
                raise AssertionError(f"Unexpected rows in WebKit AlternativeServices cache {raw_path}: count={count}")
        elif cache_kind == "enhanced_security":
            rows = conn.execute(
                'SELECT site, enhanced_security_state, last_modified FROM "sites" ORDER BY site'
            ).fetchall()
            table_counts["sites"] = len(rows)
            if len(rows) > len(ALLOWED_ENHANCED_SECURITY_SITES):
                raise AssertionError(f"Unexpected row count in WebKit EnhancedSecuritySites {raw_path}: {rows!r}")
            seen_sites: list[str] = []
            for site, state, last_modified in rows:
                if not isinstance(site, str) or site not in ALLOWED_ENHANCED_SECURITY_SITES:
                    raise AssertionError(f"Unexpected site in WebKit EnhancedSecuritySites {raw_path}: {site!r}")
                if type(state) is not int or state != 0:
                    raise AssertionError(
                        f"Unexpected enhanced_security_state in WebKit EnhancedSecuritySites {raw_path}: {state!r}"
                    )
                if (
                    not isinstance(last_modified, (int, float))
                    or isinstance(last_modified, bool)
                    or not math.isfinite(last_modified)
                    or last_modified <= 0
                ):
                    raise AssertionError(
                        f"Unexpected last_modified in WebKit EnhancedSecuritySites {raw_path}: {last_modified!r}"
                    )
                seen_sites.append(site)
            if len(set(seen_sites)) != len(seen_sites):
                raise AssertionError(f"Duplicate site rows in WebKit EnhancedSecuritySites {raw_path}: {seen_sites!r}")
            summary["sites"] = seen_sites
        elif cache_kind == "resource_load_statistics":
            for tbl in tables:
                count = int(conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0])
                table_counts[tbl] = count
                if tbl != "OperatingDates" and count != 0:
                    raise AssertionError(
                        f"Unexpected non-empty WebKit ResourceLoadStatistics table {tbl} in {raw_path}: count={count}"
                    )
            date_rows = conn.execute(
                'SELECT year, month, monthDay FROM "OperatingDates" ORDER BY year, month, monthDay'
            ).fetchall()
            if len(date_rows) != table_counts["OperatingDates"] or len(date_rows) > 2:
                raise AssertionError(
                    f"Unexpected OperatingDates row count in WebKit ResourceLoadStatistics {raw_path}: {date_rows!r}"
                )
            seen_dates: list[list[int]] = []
            for year, month, month_day in date_rows:
                if type(year) is not int or type(month) is not int or type(month_day) is not int:
                    raise AssertionError(
                        f"Non-integer OperatingDates row in WebKit ResourceLoadStatistics {raw_path}: "
                        f"{(year, month, month_day)!r}"
                    )
                if not (2000 <= year <= 2100 and 0 <= month <= 11):
                    raise AssertionError(
                        f"Out-of-range OperatingDates row in WebKit ResourceLoadStatistics {raw_path}: "
                        f"{(year, month, month_day)!r}"
                    )
                try:
                    datetime.date(year, month + 1, month_day)
                except ValueError as exc:
                    raise AssertionError(
                        f"Invalid calendar OperatingDates row in WebKit ResourceLoadStatistics {raw_path}: "
                        f"{(year, month, month_day)!r}"
                    ) from exc
                seen_dates.append([year, month, month_day])
            if len({tuple(d) for d in seen_dates}) != len(seen_dates):
                raise AssertionError(
                    f"Duplicate OperatingDates rows in WebKit ResourceLoadStatistics {raw_path}: {seen_dates!r}"
                )
            summary["operating_dates"] = seen_dates
        elif cache_kind == "resource_monitor_throttler":
            count = int(conn.execute('SELECT COUNT(*) FROM "records"').fetchone()[0])
            table_counts["records"] = count
            if count != 0:
                raise AssertionError(
                    f"Unexpected rows in WebKit ResourceMonitorThrottler cache {raw_path}: count={count}"
                )
        else:
            raise AssertionError(f"Unknown WebKit system cache kind: {cache_kind}")

        return {
            "kind": cache_kind,
            "path": str(raw_path),
            "tables": tables,
            "table_counts": table_counts,
            "summary": summary,
        }


def _classify_allowed_sqlite_path(
    raw_path: Path,
    raw_biz: Path,
    raw_webkit_localstorage_root: Path,
    exact_system_cache_paths: dict[Path, str],
) -> str | None:
    if raw_path == raw_biz:
        return "business"
    cache_kind = exact_system_cache_paths.get(raw_path)
    if cache_kind is not None:
        return cache_kind
    try:
        rel = raw_path.relative_to(raw_webkit_localstorage_root)
    except ValueError:
        return None
    if (
        len(rel.parts) == 4
        and bool(rel.parts[0])
        and rel.parts[0] == rel.parts[1]
        and rel.parts[2] == "LocalStorage"
        and rel.parts[3] == "localstorage.sqlite3"
    ):
        return "localstorage"
    return None


def audit_run_sqlite_files(run_dir: Path, expected_business_db: Path, fake_home: Path) -> dict[str, Any]:
    """Zero-side-effect SQLite audit: inspect raw paths & symlinks first, detect by SQLite header (not extension).

    Allows strictly 1 business SQLite DB, exact-path WebKit LocalStorage caches (`ItemTable` with keys subset of
    `{"clipbrain_lang", "clipbrain_theme"}`), and exact-path/schema/content-verified macOS WebKit system local caches
    (`AlternativeServices/AlternativeService.sqlite`, `EnhancedSecurity/EnhancedSecuritySites.db`,
    `ResourceLoadStatistics/observations.db`, `ResourceMonitorThrottler/ResourceMonitorPersistence.db`).
    Every inspected DB is read strictly via an exclusive 0700 private temp copy including any companion -wal/-journal
    with fail-closed WAL integrity, `PRAGMA trusted_schema = OFF`, and `PRAGMA quick_check`.
    Fails closed on any directory traversal, stat, symlink, hardlink, orphan sidecar, corruption, or read error.
    """
    raw_run = Path(os.path.normpath(os.fspath(run_dir)))
    raw_biz = Path(os.path.normpath(os.fspath(expected_business_db)))
    raw_fake_home = Path(os.path.normpath(os.fspath(fake_home)))
    raw_webkit_data_root = raw_fake_home / "Library" / "WebKit" / ICLIP_BUNDLE_ID
    raw_webkit_caches_root = raw_fake_home / "Library" / "Caches" / ICLIP_BUNDLE_ID / "WebKit"
    raw_webkit_localstorage_root = raw_webkit_data_root / "WebsiteData" / "Default"
    exact_system_cache_paths: dict[Path, str] = {
        raw_fake_home.joinpath(*rel_parts): kind for kind, rel_parts in WEBKIT_SYSTEM_CACHE_REL_PATHS.items()
    }

    try:
        root_st = os.lstat(raw_run)
    except OSError as exc:
        raise AssertionError(f"Cannot stat audit root directory: {raw_run}: {exc}") from exc
    if stat.S_ISLNK(root_st.st_mode) or not stat.S_ISDIR(root_st.st_mode):
        raise AssertionError(f"Audit root must be a non-symlink directory: {raw_run}")

    def _on_walk_error(exc: OSError) -> None:
        target = exc.filename if exc.filename is not None else raw_run
        raise AssertionError(f"Cannot traverse directory while auditing SQLite files: {target}: {exc}") from exc

    found_biz = False
    to_inspect: list[tuple[str, Path]] = []

    for dirpath, dirnames, filenames in os.walk(raw_run, followlinks=False, onerror=_on_walk_error):
        cur_dir = Path(dirpath)
        dirnames.sort()
        filenames.sort()
        # Reject ANY symlinked directory immediately before walking or reading targets.
        for dname in dirnames:
            dpath = cur_dir / dname
            try:
                dst = os.lstat(dpath)
            except OSError as exc:
                raise AssertionError(f"Cannot stat directory entry inside run tree: {dpath}: {exc}") from exc
            if stat.S_ISLNK(dst.st_mode):
                raise AssertionError(f"Unexpected directory symlink inside run tree: {dpath}")
        for fname in filenames:
            raw_path = cur_dir / fname
            # Reject ANY symlink or unreadable stat BEFORE reading headers or resolving targets.
            try:
                fst = os.lstat(raw_path)
            except OSError as exc:
                raise AssertionError(f"Cannot stat file entry inside run tree: {raw_path}: {exc}") from exc
            if stat.S_ISLNK(fst.st_mode):
                raise AssertionError(f"Unexpected file symlink inside run tree: {raw_path}")
            kind = _classify_allowed_sqlite_path(
                raw_path, raw_biz, raw_webkit_localstorage_root, exact_system_cache_paths
            )
            if not stat.S_ISREG(fst.st_mode):
                if kind is not None or fname.endswith(("-wal", "-shm", "-journal")):
                    raise AssertionError(f"Non-regular file at SQLite database or sidecar path: {raw_path}")
                continue
            if fst.st_nlink != 1:
                raise AssertionError(f"Unexpected hardlinked file inside run tree: {raw_path}")

            is_sqlite = _has_sqlite_header(raw_path)
            if kind is not None and not is_sqlite:
                raise AssertionError(f"Corrupted or non-SQLite file at expected database path ({kind}): {raw_path}")
            if not is_sqlite:
                if fname.endswith(("-wal", "-shm", "-journal")):
                    base_path = Path(os.fspath(raw_path).rsplit("-", 1)[0])
                    base_kind = _classify_allowed_sqlite_path(
                        base_path, raw_biz, raw_webkit_localstorage_root, exact_system_cache_paths
                    )
                    if base_kind is None:
                        raise AssertionError(f"Unexpected SQLite sidecar outside allowed database paths: {raw_path}")
                    try:
                        base_st = os.lstat(base_path)
                    except OSError as exc:
                        raise AssertionError(
                            f"Orphan SQLite sidecar with missing/unreadable main DB: {raw_path}"
                        ) from exc
                    if stat.S_ISLNK(base_st.st_mode) or not stat.S_ISREG(base_st.st_mode) or base_st.st_nlink != 1:
                        raise AssertionError(f"Invalid main DB for SQLite sidecar: {raw_path}")
                    if not _has_sqlite_header(base_path):
                        raise AssertionError(f"Orphan SQLite sidecar with non-SQLite main DB: {raw_path}")
                continue

            if _has_symlink_component(raw_run, raw_path):
                raise AssertionError(f"SQLite path traverses a symlink component: {raw_path}")

            if kind is None:
                inside_webkit = False
                for wk_root in (raw_webkit_data_root, raw_webkit_caches_root):
                    try:
                        raw_path.relative_to(wk_root)
                        inside_webkit = True
                        break
                    except ValueError:
                        continue
                if inside_webkit:
                    raise AssertionError(f"Unexpected SQLite file inside WebKit tree (no whole-dir ignore): {raw_path}")
                raise AssertionError(f"Unexpected SQLite database outside allowed paths: {raw_path}")

            if kind == "business":
                found_biz = True
            to_inspect.append((kind, raw_path))

    assert found_biz, f"Missing expected business database: {raw_biz}"

    webkit_audited: list[dict[str, Any]] = []
    webkit_system_caches_audited: list[dict[str, Any]] = []
    for kind, raw_path in to_inspect:
        if kind == "business":
            with _open_sqlite_copy_committed(raw_path):
                pass
        elif kind == "localstorage":
            tables, keys = _inspect_sqlite_copy_committed(raw_path)
            webkit_audited.append({"path": str(raw_path), "tables": tables, "keys": keys})
        else:
            webkit_system_caches_audited.append(_inspect_webkit_system_cache_copy_committed(raw_path, kind))

    return {
        "business_db": str(raw_biz),
        "webkit_localstorage_dbs": webkit_audited,
        "webkit_system_cache_dbs": webkit_system_caches_audited,
    }


def _snapshot_tree(root: Path) -> tuple[str, list[dict[str, Any]]]:
    entries: list[dict[str, Any]] = []
    if root.exists():
        st_root = os.lstat(root)
        entries.append({"rel": ".", "kind": "dir", "mode": stat.S_IMODE(st_root.st_mode), "mtime_ns": st_root.st_mtime_ns})
        for p in sorted(root.rglob("*")):
            rel = str(p.relative_to(root))
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                entries.append({"rel": rel, "kind": "symlink", "target": os.readlink(p), "mtime_ns": st.st_mtime_ns})
            elif stat.S_ISREG(st.st_mode):
                entries.append(
                    {
                        "rel": rel,
                        "kind": "file",
                        "mode": stat.S_IMODE(st.st_mode),
                        "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                        "mtime_ns": st.st_mtime_ns,
                        "ctime_ns": st.st_ctime_ns,
                    }
                )
            elif stat.S_ISDIR(st.st_mode):
                entries.append(
                    {
                        "rel": rel,
                        "kind": "dir",
                        "mode": stat.S_IMODE(st.st_mode),
                        "mtime_ns": st.st_mtime_ns,
                        "ctime_ns": st.st_ctime_ns,
                    }
                )
    digest = hashlib.sha256(json.dumps(entries, sort_keys=True).encode("utf-8")).hexdigest()
    return digest, entries


def _port_is_closed(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", int(port))) != 0


def _pid_is_gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return False
    except ProcessLookupError:
        return True
    except PermissionError:
        return False


def _build_seatbelt_profile(
    work_dir: Path,
    box_dir: Path,
    *,
    denied_read_dir: Path | None = None,
    denied_stub_exec: Path | None = None,
    extra_rules: str = "",
) -> str:
    synthetic_denies = ""
    if denied_read_dir is not None:
        synthetic_denies += f'(deny file-read* (subpath "{denied_read_dir}"))\n'
    if denied_stub_exec is not None:
        synthetic_denies += f'(deny process-exec (literal "{denied_stub_exec}"))\n'
    return (
        "(version 1)\n"
        "(allow default)\n"
        "(deny file-write* network*)\n"
        "(deny file-read*\n"
        '  (subpath "/Users")\n'
        '  (subpath "/System/Volumes/Data/Users")\n'
        '  (subpath "/private/var/db/dslocal")\n'
        '  (subpath "/Library/Keychains")\n'
        '  (subpath "/private/tmp")\n'
        '  (subpath "/private/var/folders")\n'
        '  (subpath "/private/var/tmp")\n'
        '  (subpath "/Volumes")\n'
        '  (subpath "/Network")\n'
        '  (subpath "/private/var/root"))\n'
        f'(allow file-read* (subpath "{work_dir}"))\n'
        '(allow file-read-metadata (literal "/private/tmp"))\n'
        f'(allow file-write* (subpath "{box_dir}"))\n'
        '(allow network-bind (local ip "localhost:*"))\n'
        '(allow network-inbound (local ip "localhost:*"))\n'
        '(allow network-outbound (remote ip "localhost:*"))\n'
        "(deny process-exec\n"
        '  (literal "/usr/bin/open")\n'
        '  (literal "/usr/bin/osascript")\n'
        '  (literal "/usr/bin/shortcuts"))\n'
        + synthetic_denies
        + (extra_rules + "\n" if extra_rules else "")
    )


def _isolated_env(
    home_dir: Path,
    iclip_home: Path | None,
    tmp_dir: Path,
    *,
    isolated_gui_session: bool = False,
) -> dict[str, str]:
    env = {
        "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        "HOME": str(home_dir),
        "CFFIXED_USER_HOME": str(home_dir),
        "TMPDIR": str(tmp_dir),
        "LANG": "en_US.UTF-8",
        "LC_ALL": "en_US.UTF-8",
    }
    if iclip_home is not None:
        env["ICLIP_HOME"] = str(iclip_home)
    if isolated_gui_session:
        env["ICLIP_ISOLATED_GUI_SESSION"] = "1"
    return env


def _prove_seatbelt_gate(
    profile_path: Path,
    work_dir: Path,
    box_dir: Path,
    denied_read_dir: Path,
    denied_stub_exec: Path,
) -> dict[str, Any]:
    """Prove Seatbelt EPERM strictly using self-contained synthetic sentinels (never probing real user dirs or system tools)."""
    sentinel = work_dir / "outside_sentinel.txt"
    sentinel.write_text("immutable-seatbelt-sentinel\n", encoding="utf-8")
    sentinel_sha = hashlib.sha256(sentinel.read_bytes()).hexdigest()

    fake_home = box_dir / "gate_home"
    fake_cwd = box_dir / "gate_cwd"
    fake_tmp = box_dir / "gate_tmp"
    for d in (fake_home, fake_cwd, fake_tmp):
        d.mkdir(mode=0o700, parents=True, exist_ok=True)

    probe = f"""
import errno, json, os, socket, subprocess
res = {{}}
for key, fn in [
    ("readDeniedDir", lambda: os.listdir({str(denied_read_dir)!r})),
    ("modifySentinel", lambda: open({str(sentinel)!r}, "a").write("x")),
    ("createOutside", lambda: open({str(work_dir / 'outside_escape.txt')!r}, "w").write("x")),
    ("execDeniedStub", lambda: subprocess.run([{str(denied_stub_exec)!r}], check=False)),
]:
    try:
        fn()
        res[key] = "ALLOWED_UNEXPECTED"
    except OSError as exc:
        res[key] = errno.errorcode.get(exc.errno, str(exc))
probe_file = os.path.join({str(box_dir)!r}, "gate_rw_probe.txt")
with open(probe_file, "w") as fh:
    fh.write("ok")
os.unlink(probe_file)
res["boxWrite"] = "OK"
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    s.bind(("127.0.0.1", 0))
    res["loopbackBind"] = "OK"
res["env"] = {{"HOME": os.environ.get("HOME"), "ICLIP_HOME": os.environ.get("ICLIP_HOME"), "TMPDIR": os.environ.get("TMPDIR"), "CWD": os.getcwd()}}
print(json.dumps(res, ensure_ascii=False))
"""
    proc = subprocess.run(
        ["/usr/bin/sandbox-exec", "-f", str(profile_path), "/usr/bin/python3", "-c", probe],
        cwd=str(fake_cwd),
        env=_isolated_env(fake_home, box_dir / "gate_iclip", fake_tmp),
        capture_output=True,
        text=True,
        timeout=15,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Seatbelt gate probe failed (rc={proc.returncode}): {proc.stderr}")
    data = json.loads(proc.stdout.strip())
    for key in ("readDeniedDir", "modifySentinel", "createOutside", "execDeniedStub"):
        if data.get(key) != "EPERM":
            raise RuntimeError(f"Seatbelt gate check {key} failed: {data}")
    if data.get("boxWrite") != "OK" or data.get("loopbackBind") != "OK":
        raise RuntimeError(f"Seatbelt box/loopback gate failed: {data}")
    if hashlib.sha256(sentinel.read_bytes()).hexdigest() != sentinel_sha:
        raise RuntimeError("Outside sentinel was modified!")
    return data


def _make_preview_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / ".favbrain-library").write_text('{"app":"FavBrain Preview"}\n', encoding="utf-8")
    with contextlib.closing(sqlite3.connect(path / "desktop.sqlite3")) as conn:
        conn.execute("CREATE TABLE items (id TEXT PRIMARY KEY, title TEXT)")
        conn.execute("INSERT INTO items VALUES ('p1', 'Legacy Fixture')")
        conn.commit()


def _make_unmanaged_core_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "archive" / "notes").mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(path / "favbrain.sqlite3")) as conn:
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, title TEXT)")
        conn.execute("INSERT INTO items VALUES (1, 'Unmanaged Core Fixture')")
        conn.commit()


def _run_guard_and_flag_suite(profile_path: Path, app_exec: Path, box_dir: Path) -> dict[str, Any]:
    suite_dir = box_dir / "guard_suite"
    fake_home = suite_dir / "FakeHome"
    fake_tmp = suite_dir / "tmp"
    clean_cwd = suite_dir / "CleanCwd"
    dotenv_cwd = suite_dir / "DotEnvCwd"
    for d in (fake_home, fake_tmp, clean_cwd, dotenv_cwd):
        d.mkdir(mode=0o700, parents=True, exist_ok=True)

    fixtures_root = suite_dir / "fixtures"
    fixtures_root.mkdir(mode=0o700, parents=True, exist_ok=True)

    preview_root = fixtures_root / "preview_root"
    _make_preview_dir(preview_root)

    plain_archive_parent = fixtures_root / "plain_archive_parent"
    _make_preview_dir(plain_archive_parent / "archive")

    plain_skills_parent = fixtures_root / "plain_skills_parent"
    _make_preview_dir(plain_skills_parent / "skills")

    unrecognized_dir = fixtures_root / "unrecognized_nonempty"
    unrecognized_dir.mkdir(parents=True)
    (unrecognized_dir / "notes.txt").write_text("user notes\n", encoding="utf-8")

    owned_tampered = fixtures_root / "owned_tampered"
    owned_tampered.mkdir(parents=True)
    (owned_tampered / ".iclip-library").write_text(
        json.dumps({"app": "iClip", "brand": "iClip by Isaac", "bundle_id": "io.github.woshiniudunisaac.iclip", "schema": 1}),
        encoding="utf-8",
    )
    _make_preview_dir(owned_tampered / "archive" / "embedded_old")

    unmanaged_core = fixtures_root / "unmanaged_core"
    _make_unmanaged_core_dir(unmanaged_core)

    symlink_parent = fixtures_root / "symlink_archive_parent"
    symlink_parent.mkdir(parents=True)
    (symlink_parent / "archive").symlink_to(preview_root)

    unreadable_dir = fixtures_root / "unreadable_dir"
    unreadable_dir.mkdir(parents=True)
    (unreadable_dir / "secret.txt").write_text("cannot-read\n", encoding="utf-8")

    (dotenv_cwd / ".env").write_text(f"CLIPBRAIN_HOME={preview_root}\n", encoding="utf-8")
    req_bytes = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n").encode("utf-8")

    blocked_targets: list[tuple[str, Path]] = [
        ("preview_root", preview_root),
        ("plain_archive_parent", plain_archive_parent),
        ("plain_skills_parent", plain_skills_parent),
        ("unrecognized_nonempty", unrecognized_dir),
        ("owned_tampered", owned_tampered),
        ("unmanaged_core", unmanaged_core),
        ("unmanaged_core_notes", unmanaged_core / "archive" / "notes"),
        ("symlink_archive_parent", symlink_parent),
    ]

    before_snaps = {name: _snapshot_tree(path)[0] for name, path in blocked_targets}
    results: list[dict[str, Any]] = []

    try:
        os.chmod(unreadable_dir, 0o000)
        for name, path in (*blocked_targets, ("unreadable_dir", unreadable_dir)):
            for mode_label, argv in (
                ("gui", ["--no-activate", "--home", str(path)]),
                ("mcp", ["mcp", "--home", str(path)]),
                ("mcp-write", ["mcp", "--home", str(path), "--allow-write"]),
            ):
                proc = subprocess.run(
                    ["/usr/bin/sandbox-exec", "-f", str(profile_path), str(app_exec), *argv],
                    cwd=str(clean_cwd),
                    env=_isolated_env(fake_home, None, fake_tmp),
                    input=req_bytes if "mcp" in mode_label else b"",
                    capture_output=True,
                    timeout=15,
                )
                assert proc.returncode == 2, f"{name}/{mode_label} expected rc=2, got {proc.returncode}: {proc.stderr.decode('utf-8', 'replace')}"
                results.append({"case": f"{name}:{mode_label}", "rc": proc.returncode})
    finally:
        os.chmod(unreadable_dir, 0o700)

    for name, path in blocked_targets:
        after_sha = _snapshot_tree(path)[0]
        assert after_sha == before_snaps[name], f"Legacy/foreign fixture mutated: {name}"

    # M3: Missing-value & ambiguous flags (must exit 2 and create ZERO files in CWD or ICLIP_HOME)
    bad_flag_cases = [
        ["mcp", "--home", "--allow-write"],
        ["mcp", "--data-dir", "--provider=mock"],
        ["mcp", "--provider", "--home=unused"],
        ["mcp", "--provider", "bogus"],
        ["mcp", "--home"],
        ["--data-dir", "mcp"],
        ["--home", "mcp"],
        ["--home", "--no-activate"],
        ["--data", str(preview_root), "mcp"],
        ["--hom", str(preview_root), "mcp"],
        ["--allow-write"],
        ["mcp", "--no-activate"],
    ]
    env_with_unused_iclip = _isolated_env(fake_home, suite_dir / "must_not_create", fake_tmp)
    for argv in bad_flag_cases:
        proc = subprocess.run(
            ["/usr/bin/sandbox-exec", "-f", str(profile_path), str(app_exec), *argv],
            cwd=str(clean_cwd),
            env=env_with_unused_iclip,
            input=req_bytes,
            capture_output=True,
            timeout=15,
        )
        assert proc.returncode == 2, f"Bad argv {argv!r} expected rc=2, got {proc.returncode}"
        results.append({"case": "flag:" + " ".join(argv), "rc": proc.returncode})

    # Blank ICLIP_HOME must also fail closed
    blank_env = _isolated_env(fake_home, None, fake_tmp)
    blank_env["ICLIP_HOME"] = "   "
    proc_blank = subprocess.run(
        ["/usr/bin/sandbox-exec", "-f", str(profile_path), str(app_exec), "mcp"],
        cwd=str(clean_cwd),
        env=blank_env,
        input=req_bytes,
        capture_output=True,
        timeout=15,
    )
    assert proc_blank.returncode == 2, f"Blank ICLIP_HOME expected rc=2, got {proc_blank.returncode}"
    assert list(clean_cwd.iterdir()) == [], f"CleanCwd polluted: {list(clean_cwd.iterdir())}"
    assert not (suite_dir / "must_not_create").exists(), "ICLIP_HOME touched on bad argv"

    # Normal default MCP from DotEnvCwd must ignore .env and succeed with 7 read-only tools
    proc_ok = subprocess.run(
        ["/usr/bin/sandbox-exec", "-f", str(profile_path), str(app_exec), "mcp"],
        cwd=str(dotenv_cwd),
        env=_isolated_env(fake_home, None, fake_tmp),
        input=req_bytes,
        capture_output=True,
        timeout=15,
    )
    assert proc_ok.returncode == 0, f"Default isolated MCP failed: {proc_ok.stderr.decode('utf-8', 'replace')}"
    rpc = json.loads(proc_ok.stdout.decode("utf-8").splitlines()[0])
    ro_names = {tool["name"] for tool in rpc["result"]["tools"]}
    assert len(ro_names) == 7 and "prepare_for_host" in ro_names and "add_stash" not in ro_names, rpc
    assert _snapshot_tree(preview_root)[0] == before_snaps["preview_root"], "DotEnv leaked into preview_root"

    # Normal relative explicit --home with --allow-write must succeed with all 10 tools
    rel_cwd = suite_dir / "RelCwd"
    rel_cwd.mkdir(mode=0o700, parents=True, exist_ok=True)
    proc_rel = subprocess.run(
        ["/usr/bin/sandbox-exec", "-f", str(profile_path), str(app_exec), "mcp", "--home", "./rel_lib", "--allow-write"],
        cwd=str(rel_cwd),
        env=_isolated_env(fake_home, None, fake_tmp),
        input=req_bytes,
        capture_output=True,
        timeout=15,
    )
    assert proc_rel.returncode == 0, f"Relative explicit MCP failed: {proc_rel.stderr.decode('utf-8', 'replace')}"
    rpc_rw = json.loads(proc_rel.stdout.decode("utf-8").splitlines()[0])
    rw_names = {tool["name"] for tool in rpc_rw["result"]["tools"]}
    assert len(rw_names) == 10 and "add_stash" in rw_names, rpc_rw
    assert (rel_cwd / "rel_lib" / ".iclip-library").is_file()
    assert (rel_cwd / "rel_lib" / "favbrain.sqlite3").is_file()

    return {"total_checks": len(results) + 3, "legacy_mutations": 0, "cwd_pollution": 0, "ok": True}


def _run_e2e_pair(profile_path: Path, app_exec: Path, box_dir: Path, run_name: str) -> dict[str, Any]:
    run_dir = box_dir / run_name
    fake_home = run_dir / "FakeHome"
    lib_dir = fake_home / "IsolatedLib"
    out_dir = run_dir / "out"
    fake_tmp = run_dir / "tmp"
    fake_cwd = run_dir / "cwd"
    for d in (fake_home, out_dir, fake_tmp, fake_cwd):
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = _isolated_env(fake_home, None, fake_tmp, isolated_gui_session=True)

    # Phase 1: full first-run acceptance through quit flush (isolated graphical session only)
    p1 = subprocess.Popen(
        [
            "/usr/bin/sandbox-exec",
            "-f",
            str(profile_path),
            str(app_exec),
            "--no-activate",
            "--isolated-gui-session",
            "--home",
            str(lib_dir),
            "--verify-e2e",
            str(out_dir),
            "--verify-phase",
            "phase1",
        ],
        cwd=str(fake_cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        _out1, err1 = p1.communicate(timeout=45)
    except subprocess.TimeoutExpired:
        p1.kill()
        p1.wait(timeout=5)
        raise AssertionError(f"[{run_name}] phase1 timed out after 45s")

    rep1_path = out_dir / "verify-phase1.json"
    assert rep1_path.is_file(), f"[{run_name}] missing verify-phase1.json (rc={p1.returncode}, stderr={err1.decode('utf-8','replace')})"
    rep1 = json.loads(rep1_path.read_text(encoding="utf-8"))
    assert p1.returncode == 0, f"[{run_name}] phase1 rc={p1.returncode}, report={rep1}"
    assert _pid_is_gone(p1.pid), f"[{run_name}] phase1 pid still alive"
    assert rep1.get("ok") is False, f"[{run_name}] verifier prematurely marked ok=true"
    assert rep1.get("stage") == "terminate_dispatched", rep1
    assert rep1.get("external_confirmation_required") is True, rep1
    assert rep1.get("error") == "", rep1
    assert 0 < float(rep1["checks"]["quit_interval_ms"]) < 500.0, rep1["checks"]

    scroll = rep1["checks"]["long_transcript_scroll"]
    assert scroll["scrollHeight"] > scroll["clientHeight"], scroll
    assert scroll["scrollTop"] > 100 and scroll["inViewport"] is True, scroll
    assert _port_is_closed(rep1["port"]), f"[{run_name}] phase1 port {rep1['port']} still open"

    # Independent out-of-process DB, WebKit localStorage, Markdown, and preferences audit (Phase 1)
    sqlite_audit_phase1 = audit_run_sqlite_files(run_dir, lib_dir / "favbrain.sqlite3", fake_home)
    with contextlib.closing(sqlite3.connect(f"{(lib_dir / 'favbrain.sqlite3').as_uri()}?mode=ro", uri=True)) as conn:
        rows = conn.execute("SELECT id, personal_note, is_read FROM items ORDER BY id").fetchall()
    assert len(rows) == 4, rows
    db_note = str(rows[3][1])
    md_path = lib_dir / "archive" / "notes" / "personal" / "4.md"
    md_note = md_path.read_text(encoding="utf-8")
    assert db_note == EXPECTED_NOTE and md_note == EXPECTED_NOTE, (db_note, md_note)
    assert hashlib.sha256(md_note.encode("utf-8")).hexdigest() == EXPECTED_NOTE_SHA256
    prefs_path = lib_dir / "preferences.json"
    assert stat.S_IMODE(prefs_path.stat().st_mode) == 0o600
    prefs1 = json.loads(prefs_path.read_text(encoding="utf-8"))
    assert prefs1 == {"lang": "en", "theme": "dark"}, prefs1

    # Phase 2: cold restart persistence + 860x620 + About + Cmd+W hide & Dock reopen
    p2 = subprocess.Popen(
        [
            "/usr/bin/sandbox-exec",
            "-f",
            str(profile_path),
            str(app_exec),
            "--no-activate",
            "--isolated-gui-session",
            "--home",
            str(lib_dir),
            "--verify-e2e",
            str(out_dir),
            "--verify-phase",
            "phase2",
        ],
        cwd=str(fake_cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        _out2, err2 = p2.communicate(timeout=45)
    except subprocess.TimeoutExpired:
        p2.kill()
        p2.wait(timeout=5)
        raise AssertionError(f"[{run_name}] phase2 timed out after 45s")

    rep2_path = out_dir / "verify-phase2.json"
    assert rep2_path.is_file(), f"[{run_name}] missing verify-phase2.json (rc={p2.returncode}, stderr={err2.decode('utf-8','replace')})"
    rep2 = json.loads(rep2_path.read_text(encoding="utf-8"))
    assert p2.returncode == 0, f"[{run_name}] phase2 rc={p2.returncode}, report={rep2}"
    assert _pid_is_gone(p2.pid), f"[{run_name}] phase2 pid still alive"
    assert rep2.get("ok") is False and rep2.get("stage") == "terminate_dispatched" and rep2.get("error") == "", rep2
    assert rep2["checks"]["reopen_persistence"] == {"lang": "en", "theme": "dark", "count": "4"}, rep2["checks"]
    assert rep2["checks"]["last_char_preserved"] == EXPECTED_NOTE, rep2["checks"]
    assert _port_is_closed(rep2["port"]), f"[{run_name}] phase2 port {rep2['port']} still open"

    # Independent out-of-process DB & WebKit localStorage audit AGAIN after cold-restart Phase 2
    sqlite_audit_phase2 = audit_run_sqlite_files(run_dir, lib_dir / "favbrain.sqlite3", fake_home)
    prefs2 = json.loads(prefs_path.read_text(encoding="utf-8"))
    assert prefs2 == {"lang": "zh", "theme": "light"}, prefs2
    assert hashlib.sha256(md_path.read_text(encoding="utf-8").encode("utf-8")).hexdigest() == EXPECTED_NOTE_SHA256

    return {
        "run": run_name,
        "phase1_rc": p1.returncode,
        "phase1_port_closed": True,
        "quit_interval_ms": rep1["checks"]["quit_interval_ms"],
        "long_transcript_scroll": scroll,
        "sqlite_audit_phase1": sqlite_audit_phase1,
        "sqlite_audit_phase2": sqlite_audit_phase2,
        "note_sha256": EXPECTED_NOTE_SHA256,
        "prefs_after_phase1": prefs1,
        "phase2_rc": p2.returncode,
        "phase2_port_closed": True,
        "prefs_after_phase2": prefs2,
        "reopen_persistence": rep2["checks"]["reopen_persistence"],
        "layout_860x620_overflowX": rep2["checks"]["layout_860x620"]["overflowX"],
        "about_dialog": rep2["checks"]["about_dialog"],
        "cmd_w_hide_and_dock_reopen": rep2["checks"]["cmd_w_hide_and_dock_reopen"],
        "lib_dir": str(lib_dir),
        "out_dir": str(out_dir),
    }


def _run_fault_counterexamples(work_dir: Path, profile_path: Path, app_exec: Path, box_dir: Path, seed_lib: Path) -> dict[str, Any]:
    # Fault A: Verifier failure MUST exit non-zero and close its own port
    fa_dir = box_dir / "fault_verifier_nonzero"
    fa_home = fa_dir / "FakeHome"
    fa_lib = fa_home / "FaultLib"
    fa_out = fa_dir / "out"
    fa_tmp = fa_dir / "tmp"
    fa_cwd = fa_dir / "cwd"
    for d in (fa_home, fa_out, fa_tmp, fa_cwd):
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
    p_fa = subprocess.run(
        [
            "/usr/bin/sandbox-exec",
            "-f",
            str(profile_path),
            str(app_exec),
            "--no-activate",
            "--isolated-gui-session",
            "--home",
            str(fa_lib),
            "--verify-e2e",
            str(fa_out),
            "--verify-phase",
            "invalid-phase",
        ],
        cwd=str(fa_cwd),
        env=_isolated_env(fa_home, None, fa_tmp, isolated_gui_session=True),
        capture_output=True,
        timeout=30,
    )
    rep_fa = json.loads((fa_out / "verify-invalid-phase.json").read_text(encoding="utf-8"))
    assert p_fa.returncode != 0, f"Fault A expected non-zero rc, got {p_fa.returncode}"
    assert rep_fa.get("stage") == "failed" and rep_fa.get("ok") is False and bool(rep_fa.get("error")), rep_fa
    assert _port_is_closed(rep_fa["port"]), f"Fault A port {rep_fa['port']} still open"

    # Fault B: Blocking preferences.json replacement under Seatbelt MUST block quit (no false-positive exit 0)
    fb_dir = box_dir / "fault_prefs_blocked"
    fb_home = fb_dir / "FakeHome"
    fb_lib = fb_home / "BlockedLib"
    fb_out = fb_dir / "out"
    fb_tmp = fb_dir / "tmp"
    fb_cwd = fb_dir / "cwd"
    for d in (fb_home, fb_out, fb_tmp, fb_cwd):
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
    shutil.copytree(seed_lib, fb_lib)
    # Set prefs to en/dark so phase2 loads cleanly and then tries to switch back to zh/light before quitting
    prefs_path = fb_lib / "preferences.json"
    prefs_path.write_text(json.dumps({"lang": "en", "theme": "dark"}, indent=2), encoding="utf-8")
    os.chmod(prefs_path, 0o600)
    prefs_before = prefs_path.read_text(encoding="utf-8")

    # Deny writing to preferences.json / .prefs_*.tmp inside fb_lib only
    extra_rule = f'(deny file-write* (literal "{prefs_path}") (regex #"^{fb_lib}/\\.prefs_.*"))'
    fb_profile = work_dir / "fault_prefs.sb"
    fb_profile.write_text(_build_seatbelt_profile(work_dir, box_dir, extra_rules=extra_rule), encoding="utf-8")

    p_fb = subprocess.Popen(
        [
            "/usr/bin/sandbox-exec",
            "-f",
            str(fb_profile),
            str(app_exec),
            "--no-activate",
            "--isolated-gui-session",
            "--home",
            str(fb_lib),
            "--verify-e2e",
            str(fb_out),
            "--verify-phase",
            "phase2",
        ],
        cwd=str(fb_cwd),
        env=_isolated_env(fb_home, None, fb_tmp, isolated_gui_session=True),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    rep_fb_path = fb_out / "verify-phase2.json"
    deadline = time.monotonic() + 20.0
    dispatched = False
    while time.monotonic() < deadline:
        if rep_fb_path.is_file():
            try:
                rep_fb = json.loads(rep_fb_path.read_text(encoding="utf-8"))
                if rep_fb.get("stage") == "terminate_dispatched":
                    dispatched = True
                    break
            except ValueError:
                pass
        if p_fb.poll() is not None:
            break
        time.sleep(0.1)

    assert dispatched, f"Fault B never reached terminate_dispatched (poll={p_fb.poll()})"
    time.sleep(4.2)
    still_running = p_fb.poll() is None
    rep_fb = json.loads(rep_fb_path.read_text(encoding="utf-8"))
    port_held = not _port_is_closed(rep_fb["port"])
    prefs_unchanged = prefs_path.read_text(encoding="utf-8") == prefs_before

    # Clean up ONLY our own fault child process
    if still_running:
        os.kill(p_fb.pid, signal.SIGKILL)
        p_fb.wait(timeout=5)
    time.sleep(0.2)
    port_closed_after_kill = _port_is_closed(rep_fb["port"])

    assert still_running, "Fault B process falsely exited when preferences write was blocked!"
    assert port_held, "Fault B server port should remain held while quit is blocked"
    assert prefs_unchanged, "Fault B original preferences must remain unchanged"
    assert port_closed_after_kill, "Fault B port should close after child cleanup"

    return {
        "fault_a_verifier_rc": p_fa.returncode,
        "fault_a_stage": rep_fa["stage"],
        "fault_a_port_closed": True,
        "fault_b_quit_blocked_still_running": still_running,
        "fault_b_port_held_while_blocked": port_held,
        "fault_b_prefs_unchanged": prefs_unchanged,
        "fault_b_port_closed_after_cleanup": port_closed_after_kill,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seatbelt-isolated verification harness for packaged macOS iClip.app")
    parser.add_argument("--app", type=Path, default=Path("dist/iClip.app"), help="Path to built iClip.app bundle")
    parser.add_argument(
        "--isolated-gui-session",
        action="store_true",
        default=False,
        help="Explicit opt-in (requires ICLIP_ISOLATED_GUI_SESSION=1) to run visible native-window E2E inside a dedicated graphical session",
    )
    parser.add_argument("--keep-temp", action="store_true", help="Keep private 0700 temp directory for inspection")
    parser.add_argument("--export-evidence", type=Path, default=None, help="Optional directory to copy screenshots & summary JSON")
    args = parser.parse_args(argv)

    if sys.platform != "darwin":
        print("Error: Seatbelt verification harness is macOS-only.", file=sys.stderr)
        return 2
    if not (args.isolated_gui_session and os.environ.get("ICLIP_ISOLATED_GUI_SESSION", "").strip() == "1"):
        summary = {
            "ok": False,
            "gui_e2e_verified": False,
            "stage": "gui_session_required",
            "error": (
                "Default verification refuses to launch packaged iClip GUI or native windows on the current desktop. "
                "Run pure-CLI unit tests locally, or pass --isolated-gui-session with ICLIP_ISOLATED_GUI_SESSION=1 "
                "inside a dedicated isolated graphical session."
            ),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 2

    app_src = args.app.resolve()
    if not (app_src / "Contents" / "MacOS" / "iClip").is_file():
        print(f"Error: packaged app executable not found under {app_src}", file=sys.stderr)
        return 2

    work_dir = Path(tempfile.mkdtemp(prefix="iclip-verify.", dir="/private/tmp"))
    os.chmod(work_dir, 0o700)
    box_dir = work_dir / "box"
    box_dir.mkdir(mode=0o700)
    denied_read_dir = work_dir / "denied_read_dir"
    denied_read_dir.mkdir(mode=0o700)
    (denied_read_dir / "secret.txt").write_text("synthetic-denied-read\n", encoding="utf-8")
    denied_stub_exec = work_dir / "denied_stub.sh"
    denied_stub_exec.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    os.chmod(denied_stub_exec, 0o700)

    profile_path = work_dir / "iclip_verify.sb"
    profile_path.write_text(
        _build_seatbelt_profile(
            work_dir,
            box_dir,
            denied_read_dir=denied_read_dir,
            denied_stub_exec=denied_stub_exec,
        ),
        encoding="utf-8",
    )

    try:
        gate = _prove_seatbelt_gate(profile_path, work_dir, box_dir, denied_read_dir, denied_stub_exec)
        app_copy = box_dir / "iClip.app"
        subprocess.run(["/usr/bin/ditto", str(app_src), str(app_copy)], check=True)
        app_exec = app_copy / "Contents" / "MacOS" / "iClip"

        guard_summary = _run_guard_and_flag_suite(profile_path, app_exec, box_dir)
        run1 = _run_e2e_pair(profile_path, app_exec, box_dir, "run1")
        run2 = _run_e2e_pair(profile_path, app_exec, box_dir, "run2")
        faults = _run_fault_counterexamples(work_dir, profile_path, app_exec, box_dir, Path(run1["lib_dir"]))

        summary = {
            "ok": True,
            "gui_e2e_verified": True,
            "work_dir": str(work_dir),
            "seatbelt_gate": gate,
            "guard_and_flags": guard_summary,
            "run1": run1,
            "run2": run2,
            "fault_counterexamples": faults,
        }
        summary_path = work_dir / "sandbox-verification-summary.json"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        if args.export_evidence is not None:
            exp = args.export_evidence.resolve()
            exp.mkdir(parents=True, exist_ok=True)
            shutil.copy2(summary_path, exp / "sandbox-verification-summary.json")
            run1_out = Path(run1["out_dir"])
            for name in ("verify-phase1.json", "verify-phase2.json", "01-empty-zh.png", "02-search-quote-zh.png", "03-quote-citation-fallback.png", "04-compact-860x620.png", "05-about-iclip-by-isaac.png"):
                src = run1_out / name
                if src.is_file():
                    shutil.copy2(src, exp / name)

        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    finally:
        if not args.keep_temp:
            shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
