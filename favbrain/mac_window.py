"""iClip by Isaac macOS desktop shell.

Domain: Optional native desktop shell (reuses ClipBrain local core and single-source favbrain/web UI).
IO: Isolated local SQLite workspace with pre-storage legacy guard, loopback HTTP, optional WKWebView/Cocoa.
Docs: docs/iclip-mac.md and docs/guide.md.
"""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from contextlib import contextmanager
import json
import os
from pathlib import Path
import plistlib
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Iterator

from favbrain import __version__
from favbrain.config import AppConfig
from favbrain.connectors import ConnectorSecurityError, resolve_connectors_dir
from favbrain.server import create_server
from favbrain.storage import Storage

APP_NAME = "iClip"
BRAND_SUBTITLE = "by Isaac"
BRAND_FULL = "iClip by Isaac"
BUNDLE_ID = "io.github.woshiniudunisaac.iclip"
LIBRARY_MARKER = ".iclip-library"

LEGACY_MARKER_FILES = (
    ".favbrain-library",
    "desktop.sqlite3",
    "desktop_config.json",
)
PROTECTED_APP_SUPPORT_PREFIXES = (
    "com.favbrain.",
    "favbrain",
)
PROTECTED_APP_SUPPORT_EXACT = (
    "iclip",  # Protect third-party iclipapp.com clipboard manager data
    "com.clipbrain.desktop",
)
MANAGED_DIR_SUBPATHS: tuple[Path, ...] = (
    Path("archive"),
    Path("archive") / "transcripts",
    Path("archive") / "notes",
    Path("archive") / "notes" / "personal",
    Path("skills"),
    Path("patterns"),
)
MANAGED_FILE_SUBPATHS: tuple[Path, ...] = (
    Path(LIBRARY_MARKER),
    Path("favbrain.sqlite3"),
    Path("favbrain.sqlite3-wal"),
    Path("favbrain.sqlite3-shm"),
    Path("favbrain.sqlite3-journal"),
    Path("preferences.json"),
    Path("usage_telemetry.jsonl"),
    Path("usage_telemetry.jsonl.1"),
)
ALLOWED_ROOT_DIRS = frozenset(("archive", "skills", "patterns"))
LEGACY_SYNC_RUNTIME_DIR = ".sync_runtime"
_LEGACY_SYNC_RUNTIME_FILE_RE = re.compile(
    r"^(?:rl\.lock|rate_limits\.json|[a-z0-9][a-z0-9_-]{0,47}\.lock|\.rl_[A-Za-z0-9_.-]+\.tmp)$"
)
EMBEDDED_LIBRARY_NAMES = frozenset(
    (
        *LEGACY_MARKER_FILES,
        LIBRARY_MARKER,
        "favbrain.sqlite3",
        "favbrain.sqlite3-wal",
        "favbrain.sqlite3-shm",
        "favbrain.sqlite3-journal",
    )
)
ALLOWED_MCP_PROVIDERS = frozenset(("auto", "openai", "anthropic", "gemini", "cli", "mock"))
CHOOSE_EMPTY_DIR_HINT = "请新建或选择一个独立的空子目录作为 iClip 数据目录，原有文件未被修改。"


class ProtectedLibraryError(RuntimeError):
    """Raised before writable Storage init when a target path points to a legacy or foreign library."""


def default_iclip_data_dir(home: Path | None = None) -> Path:
    """Return the isolated default data directory for iClip, never falling back to ~/.favbrain or ~/.clipbrain."""
    user_home = (home or Path.home()).expanduser()
    if sys.platform == "darwin":
        return user_home / "Library" / "Application Support" / BUNDLE_ID
    return user_home / ".iclip"


def resolve_iclip_target_dir(explicit_dir: str | None = None, *, home: Path | None = None) -> Path:
    """Resolve the single final iClip library directory; fail closed on blank/invalid overrides."""
    if explicit_dir is not None:
        cleaned = explicit_dir.strip()
        if not cleaned:
            raise ProtectedLibraryError("指定的 iClip 数据目录为空，已拒绝启动，不会回退到默认目录。")
        return Path(cleaned).expanduser()
    if "ICLIP_HOME" in os.environ:
        env_raw = os.environ.get("ICLIP_HOME", "").strip()
        if not env_raw:
            raise ProtectedLibraryError("环境变量 ICLIP_HOME 为空，已拒绝启动，不会回退到默认目录。")
        return Path(env_raw).expanduser()
    return default_iclip_data_dir(home=home)


def _realpath(path: Path) -> Path:
    return Path(os.path.realpath(os.fspath(path.expanduser())))


def _is_same_or_child(candidate: Path, root: Path) -> bool:
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_legacy_sync_runtime_dir(entry_path: Path, resolved_root: Path) -> None:
    """Safely allow only a clean legacy `.sync_runtime` dir (plain lock/rate-limit files, zero subdirs/symlinks).

    Fail closed on any symlink, nested subdirectory, or unexpected filename so hostile or unrelated
    directories can never slip past `validate_iclip_data_dir()`.
    """
    try:
        if entry_path.is_symlink():
            raise ProtectedLibraryError(
                f"检测到库根目录包含符号链接：{entry_path}\n{CHOOSE_EMPTY_DIR_HINT}"
            )
        real_dir = _realpath(entry_path)
    except ProtectedLibraryError:
        raise
    except OSError as exc:
        raise ProtectedLibraryError(
            f"无法检查运行状态目录：{entry_path}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
        ) from exc
    if not _is_same_or_child(real_dir, resolved_root):
        raise ProtectedLibraryError(
            f"检测到运行状态目录指向库外：{entry_path}\n{CHOOSE_EMPTY_DIR_HINT}"
        )
    try:
        children = list(os.scandir(entry_path))
    except OSError as exc:
        raise ProtectedLibraryError(
            f"无法读取运行状态目录内容：{entry_path}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
        ) from exc
    for child in children:
        cpath = Path(child.path)
        try:
            if child.is_symlink():
                raise ProtectedLibraryError(
                    f"检测到运行状态目录包含符号链接：{cpath}\n{CHOOSE_EMPTY_DIR_HINT}"
                )
            if not child.is_file(follow_symlinks=False):
                raise ProtectedLibraryError(
                    f"检测到运行状态目录包含非预期子目录或特殊文件：{cpath}\n{CHOOSE_EMPTY_DIR_HINT}"
                )
        except ProtectedLibraryError:
            raise
        except OSError as exc:
            raise ProtectedLibraryError(
                f"无法校验运行状态目录条目：{cpath}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
            ) from exc
        if not _LEGACY_SYNC_RUNTIME_FILE_RE.fullmatch(child.name):
            raise ProtectedLibraryError(
                f"检测到运行状态目录包含非受管文件：{cpath}\n{CHOOSE_EMPTY_DIR_HINT}"
            )


def _path_entry_present(path: Path, *, fail_closed_on_perm: bool) -> bool:
    """Check whether a path (file, dir, or symlink) exists via lstat without following symlinks."""
    try:
        os.lstat(path)
        return True
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as exc:
        if fail_closed_on_perm:
            raise ProtectedLibraryError(
                f"无法读取路径以确认归属：{path}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
            ) from exc
        return False


def _scan_managed_subtree(dir_path: Path, root: Path) -> None:
    """Fail-closed inspection of an owned iClip managed directory without following symlinks."""
    stack: list[Path] = [dir_path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                entries = list(it)
        except OSError as exc:
            raise ProtectedLibraryError(
                f"无法读取受托管子目录以确认归属：{current}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
            ) from exc
        for entry in entries:
            entry_path = Path(entry.path)
            try:
                is_link = entry.is_symlink()
            except OSError as exc:
                raise ProtectedLibraryError(
                    f"无法检查受托管路径属性：{entry_path}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
                ) from exc
            if is_link:
                raise ProtectedLibraryError(
                    f"检测到受托管子目录内包含符号链接：{entry_path}\n{CHOOSE_EMPTY_DIR_HINT}"
                )
            if entry.name in EMBEDDED_LIBRARY_NAMES:
                raise ProtectedLibraryError(
                    f"检测到受托管子目录内嵌旧库或嵌套库文件（{entry.name}）：{current}\n{CHOOSE_EMPTY_DIR_HINT}"
                )
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError as exc:
                raise ProtectedLibraryError(
                    f"无法检查受托管子目录条目：{entry_path}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
                ) from exc
            if is_dir:
                try:
                    real_entry = _realpath(entry_path)
                except OSError as exc:
                    raise ProtectedLibraryError(
                        f"无法解析受托管子目录路径：{entry_path}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
                    ) from exc
                if not _is_same_or_child(real_entry, root):
                    raise ProtectedLibraryError(
                        f"检测到受托管子目录越出库边界：{entry_path}\n{CHOOSE_EMPTY_DIR_HINT}"
                    )
                stack.append(entry_path)


def validate_iclip_data_dir(target: Path, *, home: Path | None = None) -> Path:
    """Fail-closed pre-write guard for all iClip entry points (GUI, packaged MCP, desktop CLI).

    Only allows:
      A) A safe new non-existent path or a strictly empty directory (0 entries); OR
      B) An already-verified iClip library carrying a valid non-symlink `.iclip-library`
         with clean managed subtrees (zero symlinks, zero embedded legacy/nested DBs, readable).
    Every legacy library, ancestor/descendant legacy layout, symlink trap, unreadable path,
    or unrecognized non-empty directory is rejected BEFORE any mkdir/marker/DB/sidecar write.
    """
    expanded = target.expanduser()
    try:
        if expanded.is_symlink() and not expanded.exists():
            raise ProtectedLibraryError(
                f"检测到失效符号链接：{expanded}\n{CHOOSE_EMPTY_DIR_HINT}"
            )
        resolved = _realpath(expanded)
        user_home = _realpath(home or Path.home())
    except ProtectedLibraryError:
        raise
    except OSError as exc:
        raise ProtectedLibraryError(
            f"无法解析或访问指定目录：{target}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
        ) from exc

    if resolved.exists() and not resolved.is_dir():
        raise ProtectedLibraryError(
            f"iClip 数据目录不可用（目标不是文件夹）：{resolved}\n{CHOOSE_EMPTY_DIR_HINT}"
        )

    # 1. Reject protected legacy root paths (including subdirectories & symlinks pointing into them).
    protected_roots = [
        _realpath(user_home / ".favbrain"),
        _realpath(user_home / ".clipbrain"),
        _realpath(user_home / "Library" / "Application Support" / "iClip"),
        _realpath(user_home / "Library" / "Application Support" / "com.clipbrain.desktop"),
    ]
    for root in protected_roots:
        if _is_same_or_child(resolved, root):
            raise ProtectedLibraryError(
                f"检测到旧版或受保护目录：{resolved}\n"
                f"iClip 保持独立运行，不会读写 ~/.favbrain、~/.clipbrain 或其他应用的旧库。\n{CHOOSE_EMPTY_DIR_HINT}"
            )

    app_support = _realpath(user_home / "Library" / "Application Support")
    if _is_same_or_child(resolved, app_support) and resolved != app_support:
        top_name = resolved.relative_to(app_support).parts[0].lower()
        if top_name in PROTECTED_APP_SUPPORT_EXACT or any(
            top_name.startswith(prefix) for prefix in PROTECTED_APP_SUPPORT_PREFIXES
        ):
            raise ProtectedLibraryError(
                f"检测到旧版 FavBrain / 第三方应用目录：{resolved}\n"
                f"已拒绝写入以保护原有数据（例如 Preview com.favbrain.preview.sync32）。\n{CHOOSE_EMPTY_DIR_HINT}"
            )

    # 2. Upward ancestor check: reject any directory (or ANY ancestor up to root) carrying Preview markers,
    #    unmanaged favbrain.sqlite3, or nested .iclip-library markers.
    for directory in (resolved, *resolved.parents):
        fail_closed_here = directory == resolved or _is_same_or_child(directory, user_home)
        try:
            dir_exists = directory.exists()
            dir_is_dir = directory.is_dir() if dir_exists else False
        except OSError as exc:
            if fail_closed_here:
                raise ProtectedLibraryError(
                    f"无法读取目录属性以确认归属：{directory}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
                ) from exc
            continue
        if directory != resolved and dir_exists and not dir_is_dir:
            raise ProtectedLibraryError(
                f"上级路径不是有效文件夹：{directory}\n{CHOOSE_EMPTY_DIR_HINT}"
            )
        if not dir_is_dir:
            continue
        for marker in LEGACY_MARKER_FILES:
            marker_path = directory / marker
            if _path_entry_present(marker_path, fail_closed_on_perm=fail_closed_here):
                raise ProtectedLibraryError(
                    f"检测到旧版桌面库标记（{marker}）：{directory}\n{CHOOSE_EMPTY_DIR_HINT}"
                )
        if directory != resolved:
            if _path_entry_present(directory / "favbrain.sqlite3", fail_closed_on_perm=fail_closed_here):
                raise ProtectedLibraryError(
                    f"目标目录位于既有数据库的上级目录之内（favbrain.sqlite3）：{directory}\n{CHOOSE_EMPTY_DIR_HINT}"
                )
            if _path_entry_present(directory / LIBRARY_MARKER, fail_closed_on_perm=fail_closed_here):
                raise ProtectedLibraryError(
                    f"目标目录不能嵌套在已有 iClip 独立库目录内：{directory}\n{CHOOSE_EMPTY_DIR_HINT}"
                )

    # 3. State A (non-existent path) -> safe to initialize.
    if not resolved.exists():
        return resolved

    # 4. Existing directory MUST be readable so ownership can be positively confirmed.
    try:
        with os.scandir(resolved) as it:
            root_entries = list(it)
    except OSError as exc:
        raise ProtectedLibraryError(
            f"无法读取目录内容以确认归属：{resolved}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
        ) from exc

    # State A (strictly empty existing directory, 0 entries) -> safe to initialize.
    if not root_entries:
        return resolved

    # 5. State B (non-empty existing directory) MUST carry a valid non-symlink iClip ownership marker.
    marker_file = resolved / LIBRARY_MARKER
    if marker_file.is_symlink():
        raise ProtectedLibraryError(
            f"检测到 iClip 库标记为符号链接：{marker_file}\n{CHOOSE_EMPTY_DIR_HINT}"
        )
    if not marker_file.is_file():
        if (resolved / "favbrain.sqlite3").exists() or (resolved / "favbrain.sqlite3").is_symlink():
            raise ProtectedLibraryError(
                f"检测到既有未托管数据库（favbrain.sqlite3）：{resolved}\n"
                f"该目录缺少 iClip 独立库标记，已拒绝可写打开以保护旧库不被自动迁移。\n{CHOOSE_EMPTY_DIR_HINT}"
            )
        raise ProtectedLibraryError(
            f"目标目录非空且缺少有效的 iClip 独立库标记（{LIBRARY_MARKER}）：{resolved}\n"
            f"为避免自动认领、覆盖或修改既有目录，已零写入停止。\n{CHOOSE_EMPTY_DIR_HINT}"
        )

    try:
        marker_data = json.loads(marker_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProtectedLibraryError(
            f"iClip 库标记文件损坏或不可读：{marker_file}\n{CHOOSE_EMPTY_DIR_HINT}"
        ) from exc
    if (
        not isinstance(marker_data, dict)
        or marker_data.get("bundle_id") != BUNDLE_ID
        or marker_data.get("schema") != 1
    ):
        raise ProtectedLibraryError(
            f"目录属于其他应用版本或归属标记无效（预期 {BUNDLE_ID}）：{resolved}\n{CHOOSE_EMPTY_DIR_HINT}"
        )

    # 6. Verify ALL managed subpaths on an owned iClip library (no symlinks, no escapes, no type conflicts).
    for rel_sub in (*MANAGED_DIR_SUBPATHS, *MANAGED_FILE_SUBPATHS):
        cur = resolved
        for part in rel_sub.parts:
            cur = cur / part
            try:
                is_link = cur.is_symlink()
            except OSError as exc:
                raise ProtectedLibraryError(
                    f"无法检查受托管路径属性：{cur}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
                ) from exc
            if is_link:
                raise ProtectedLibraryError(
                    f"检测到受托管子路径为符号链接：{cur}\n{CHOOSE_EMPTY_DIR_HINT}"
                )
            if cur.exists():
                try:
                    real_cur = _realpath(cur)
                except OSError as exc:
                    raise ProtectedLibraryError(
                        f"无法解析受托管子路径：{cur}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
                    ) from exc
                if not _is_same_or_child(real_cur, resolved):
                    raise ProtectedLibraryError(
                        f"检测到受托管子路径指向库外：{cur}\n{CHOOSE_EMPTY_DIR_HINT}"
                    )
        full_sub = resolved / rel_sub
        if full_sub.exists():
            if rel_sub in MANAGED_DIR_SUBPATHS and not full_sub.is_dir():
                raise ProtectedLibraryError(
                    f"受托管目录路径被非目录占用：{full_sub}\n{CHOOSE_EMPTY_DIR_HINT}"
                )
            if rel_sub in MANAGED_FILE_SUBPATHS and full_sub.is_dir():
                raise ProtectedLibraryError(
                    f"受托管文件路径被目录占用：{full_sub}\n{CHOOSE_EMPTY_DIR_HINT}"
                )

    # 7. Even when `.iclip-library` is valid, reject any symlink, embedded legacy/nested DB inside
    #    managed subtrees, or any unrecognized root directory whose ownership cannot be confirmed.
    for entry in root_entries:
        entry_path = Path(entry.path)
        try:
            is_link = entry.is_symlink()
        except OSError as exc:
            raise ProtectedLibraryError(
                f"无法检查库根目录条目属性：{entry_path}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
            ) from exc
        if is_link:
            raise ProtectedLibraryError(
                f"检测到库根目录包含符号链接：{entry_path}\n{CHOOSE_EMPTY_DIR_HINT}"
            )
        if entry.name in LEGACY_MARKER_FILES:
            raise ProtectedLibraryError(
                f"检测到旧版桌面库标记（{entry.name}）：{resolved}\n{CHOOSE_EMPTY_DIR_HINT}"
            )
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
        except OSError as exc:
            raise ProtectedLibraryError(
                f"无法读取目录项以确认归属：{entry_path}（{exc}）\n{CHOOSE_EMPTY_DIR_HINT}"
            ) from exc
        if not is_dir:
            continue
        if entry.name in ALLOWED_ROOT_DIRS:
            _scan_managed_subtree(entry_path, resolved)
        elif entry.name == LEGACY_SYNC_RUNTIME_DIR:
            _validate_legacy_sync_runtime_dir(entry_path, resolved)
        else:
            # Fail closed on ANY unrecognized/unowned root directory (e.g. deep/old legacy trees or
            # arbitrary user folders) without recursively scanning unrelated user files.
            raise ProtectedLibraryError(
                f"检测到库根目录存在无法确认归属的非托管子目录：{entry_path}\n"
                f"为防止误改深层内嵌旧库或无关目录，已零写入停止。\n{CHOOSE_EMPTY_DIR_HINT}"
            )

    return resolved


def ensure_iclip_data_dir(target: Path, *, home: Path | None = None) -> Path:
    """Validate and initialize an isolated iClip data directory with its ownership marker."""
    resolved = validate_iclip_data_dir(target, home=home)
    resolved.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker_file = resolved / LIBRARY_MARKER
    if not marker_file.exists():
        payload = json.dumps(
            {"app": APP_NAME, "brand": BRAND_FULL, "bundle_id": BUNDLE_ID, "schema": 1},
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(prefix=".iclip_marker_", suffix=".tmp", dir=str(resolved))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            os.replace(tmp_path, marker_file)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
    return resolved


def inspect_legacy_library(source_dir: Path) -> dict[str, Any]:
    """Strictly read-only probe for optional future migration planning (never writes or creates WAL)."""
    resolved = _realpath(source_dir)
    info: dict[str, Any] = {
        "path": str(resolved),
        "kind": "unknown",
        "readable": False,
        "item_count": 0,
        "markers": [],
        "note": "Read-only inspection only; iClip v0.3 runs with an isolated library and never mutates legacy DBs.",
    }
    if not resolved.is_dir():
        return info
    for name in (*LEGACY_MARKER_FILES, "favbrain.sqlite3", LIBRARY_MARKER):
        if (resolved / name).exists():
            info["markers"].append(name)
    for db_name, kind in (("desktop.sqlite3", "preview_desktop"), ("favbrain.sqlite3", "favbrain_core")):
        db_path = resolved / db_name
        if not db_path.is_file() or db_path.is_symlink():
            continue
        info["kind"] = kind
        uri = f"{db_path.as_uri()}?mode=ro&immutable=1"
        conn = sqlite3.connect(uri, uri=True, timeout=2.0)
        try:
            conn.execute("PRAGMA query_only=ON;")
            row = conn.execute("SELECT COUNT(*) FROM items").fetchone()
            info["item_count"] = int(row[0]) if row else 0
            info["readable"] = True
        except sqlite3.Error as exc:
            info["error"] = str(exc)
        finally:
            conn.close()
        break
    return info


def read_build_metadata() -> dict[str, str]:
    """Read version and build commit from the macOS Info.plist when bundled, else source defaults."""
    meta = {
        "app_name": APP_NAME,
        "brand_subtitle": BRAND_SUBTITLE,
        "brand_full": BRAND_FULL,
        "bundle_id": BUNDLE_ID,
        "version": __version__,
        "build_commit": "",
    }
    try:
        exe = Path(sys.executable).resolve()
        # Inside iClip.app/Contents/MacOS/iClip -> Contents/Info.plist
        plist_path = exe.parent.parent / "Info.plist"
        if plist_path.is_file():
            data = plistlib.loads(plist_path.read_bytes())
            if isinstance(data, dict):
                meta["version"] = str(data.get("CFBundleShortVersionString") or meta["version"])
                meta["bundle_id"] = str(data.get("CFBundleIdentifier") or meta["bundle_id"])
                meta["build_commit"] = str(data.get("IClipBuildCommit") or "")
    except Exception:
        pass
    return meta


def build_workspace_meta() -> dict[str, Any]:
    meta = read_build_metadata()
    return {
        **meta,
        "desktop_mode": True,
        "default_lang": "zh",
    }


def show_native_error(title: str, message: str, *, silent: bool = False) -> None:
    """Display a visible native macOS error alert so double-clicking iClip.app never fails silently."""
    print(f"[{APP_NAME}] {title}: {message}", file=sys.stderr)
    if silent or sys.platform != "darwin":
        return
    try:
        import AppKit

        app = AppKit.NSApplication.sharedApplication()
        alert = AppKit.NSAlert.alloc().init()
        alert.setAlertStyle_(AppKit.NSAlertStyleCritical)
        alert.setMessageText_(title)
        alert.setInformativeText_(message)
        alert.addButtonWithTitle_("好")
        app.activateIgnoringOtherApps_(True)
        alert.runModal()
        return
    except Exception:
        pass
    try:
        script = (
            "on run argv\n"
            "  display alert (item 1 of argv) message (item 2 of argv) as critical buttons {\"好\"} default button 1\n"
            "end run\n"
        )
        subprocess.run(["osascript", "-e", script, title, message], check=False, timeout=30)
    except Exception:
        pass


@contextmanager
def desktop_server(
    config: AppConfig,
    *,
    validate_isolated: bool = True,
    home: Path | None = None,
    stop_timeout: float = 5.0,
    server_box: list[Any] | None = None,
) -> Iterator[str]:
    """Validate isolated storage, start loopback HTTP server, and guarantee clean socket shutdown."""
    data_dir = ensure_iclip_data_dir(config.data_dir, home=home) if validate_isolated else config.data_dir
    safe_config = AppConfig(data_dir=data_dir)
    try:
        conn_dir: Path | None = resolve_connectors_dir(home=home)
    except ConnectorSecurityError:
        conn_dir = None
    server = create_server(
        Storage(safe_config),
        host="127.0.0.1",
        port=0,
        provider_name=None,
        workspace_meta=build_workspace_meta(),
        connectors_dir=conn_dir,
        start_sync_scheduler=True,
    )
    if server_box is not None:
        server_box.append(server)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.15}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/?desktop=1"
    finally:
        sync_eng = getattr(server, "sync_engine", None)
        stop_ok = True
        if sync_eng is not None:
            stop_ok = bool(sync_eng.stop(timeout=stop_timeout))
            if not stop_ok:
                print(
                    f"[{APP_NAME}] Warning: sync engine timed out stopping before server shutdown.",
                    file=sys.stderr,
                )
        server.shutdown()
        server.server_close()
        thread.join(timeout=5.0)
        if sync_eng is not None and not stop_ok:
            stop_ok = bool(sync_eng.stop(timeout=1.0))
            if not stop_ok:
                print(
                    f"[{APP_NAME}] Error: sync engine failed to stop cleanly before exit.",
                    file=sys.stderr,
                )
                raise RuntimeError("Sync engine failed to stop cleanly before exit.")


class _MacDesktopController:
    """Coordinate hide-on-close (⌘W), Dock single-window reopen, native menus, and <500ms quit flush."""

    def __init__(
        self,
        window: Any,
        config: AppConfig,
        *,
        no_activate: bool = False,
        allow_window_ops: bool = False,
        sync_engine: Any = None,
    ) -> None:
        self.window = window
        self.config = config
        self.no_activate = no_activate
        self.allow_window_ops = allow_window_ops
        self.sync_engine = sync_engine
        self.quitting = False
        self.exit_code = 0
        self._flush_seq = 0
        self._menu_target = None
        self._app_delegate = None
        self._browser_view = None
        self._last_flush_result = "clean"

    def _get_browser_view(self) -> Any:
        if self._browser_view is not None:
            return self._browser_view
        try:
            from webview.platforms.cocoa import BrowserView

            self._browser_view = BrowserView.instances.get(self.window.uid)
        except Exception:
            self._browser_view = None
        return self._browser_view

    def _eval_js_detailed(self, script: str, timeout: float = 2.0) -> tuple[bool, Any, str]:
        """Evaluate JavaScript on Cocoa main thread and distinguish success, JS error, and timeout."""
        bv = self._get_browser_view()
        if bv is None or bv.webview is None:
            return False, None, "webview_unavailable"
        state: dict[str, Any] = {"done": False, "value": None, "error": None}

        def completion(result: Any, error: Any) -> None:
            state["value"] = result
            state["error"] = str(error) if error is not None else None
            state["done"] = True

        try:
            bv.webview.evaluateJavaScript_completionHandler_(script, completion)
        except Exception as exc:
            return False, None, f"bridge_call_failed:{exc}"

        deadline = time.monotonic() + max(0.05, timeout)
        run_loop = None
        ns_mode = None
        ns_date_cls = None
        try:
            import Foundation

            run_loop = Foundation.NSRunLoop.currentRunLoop()
            ns_mode = Foundation.NSDefaultRunLoopMode
            ns_date_cls = Foundation.NSDate
        except Exception:
            pass

        while not state["done"] and time.monotonic() < deadline:
            if run_loop is not None and ns_date_cls is not None:
                run_loop.runMode_beforeDate_(ns_mode, ns_date_cls.dateWithTimeIntervalSinceNow_(0.02))
            else:
                time.sleep(0.01)

        if not state["done"]:
            return False, None, "bridge_timeout"
        if state["error"]:
            return False, None, f"js_error:{state['error']}"
        return True, state["value"], ""

    def eval_js_sync_on_main(self, script: str, timeout: float = 2.0) -> Any:
        """Evaluate JavaScript on the main Cocoa RunLoop without deadlocking."""
        ok, value, _err = self._eval_js_detailed(script, timeout=timeout)
        return value if ok else None

    def flush_before_quit_on_main(self, timeout: float = 3.5) -> str:
        """Synchronously flush unsaved edits/preferences before quit; fail closed on bridge error or timeout."""
        bv = self._get_browser_view()
        if bv is None or bv.webview is None:
            self._last_flush_result = "error:webview_unavailable"
            return self._last_flush_result

        self._flush_seq += 1
        token = f"q{self._flush_seq}"
        start_timeout = min(1.0, max(0.05, timeout))
        ok, started, err = self._eval_js_detailed(
            f"(typeof window.__iclipStartQuitFlush === 'function') ? window.__iclipStartQuitFlush({json.dumps(token)}) : 'missing_bridge'",
            timeout=start_timeout,
        )
        if not ok:
            self._last_flush_result = f"error:{err}"
            return self._last_flush_result
        if started == "clean":
            self._last_flush_result = "clean"
            return "clean"
        if started != "started":
            self._last_flush_result = f"error:unexpected_start:{started}"
            return self._last_flush_result

        deadline = time.monotonic() + max(0.05, timeout)
        run_loop = None
        ns_mode = None
        ns_date_cls = None
        try:
            import Foundation

            run_loop = Foundation.NSRunLoop.currentRunLoop()
            ns_mode = Foundation.NSDefaultRunLoopMode
            ns_date_cls = Foundation.NSDate
        except Exception:
            pass

        while time.monotonic() < deadline:
            poll_timeout = min(0.5, max(0.05, deadline - time.monotonic()))
            ok, status, err = self._eval_js_detailed(
                f"(window.__iclipFlushState && window.__iclipFlushState[{json.dumps(token)}]) || 'pending'",
                timeout=poll_timeout,
            )
            if not ok:
                self._last_flush_result = f"error:{err}"
                return self._last_flush_result
            if status in ("clean", "saved"):
                self._last_flush_result = str(status)
                return str(status)
            if isinstance(status, str) and status.startswith("error:"):
                self._last_flush_result = status
                return status
            if status != "pending":
                self._last_flush_result = f"error:unexpected_status:{status}"
                return self._last_flush_result
            if run_loop is not None and ns_date_cls is not None:
                run_loop.runMode_beforeDate_(ns_mode, ns_date_cls.dateWithTimeIntervalSinceNow_(0.02))
            else:
                time.sleep(0.01)

        self._last_flush_result = "error:timeout"
        return "error:timeout"

    def run_js_command(self, command: str) -> None:
        from PyObjCTools import AppHelper

        def _invoke() -> None:
            bv = self._get_browser_view()
            if bv is None or bv.webview is None:
                return
            if command in ("add", "import", "search", "about", "sync"):
                self.show_single_window()
            bv.webview.evaluateJavaScript_completionHandler_(
                f"window.__iclipCommand && window.__iclipCommand({json.dumps(command)})",
                None,
            )

        AppHelper.callAfter(_invoke)

    def hide_window(self) -> None:
        from PyObjCTools import AppHelper

        def _hide() -> None:
            bv = self._get_browser_view()
            if bv is not None and bv.window is not None:
                bv.window.orderOut_(None)

        AppHelper.callAfter(_hide)

    def show_single_window(self) -> None:
        if self.no_activate and not self.allow_window_ops:
            return
        import AppKit

        bv = self._get_browser_view()
        if bv is None or bv.window is None:
            return
        win = bv.window
        if win.isMiniaturized():
            win.deminiaturize_(None)
        if self.no_activate:
            win.orderBack_(None)
        else:
            win.makeKeyAndOrderFront_(None)
            AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)

    def handle_closing_event(self) -> bool:
        """Called by pywebview closing event: ⌘W hides to Dock; ⌘Q closes cleanly."""
        if self.quitting:
            return True
        # Flush pending edits before hiding window so ⌘W never leaves unpersisted edits dangling.
        try:
            from PyObjCTools import AppHelper

            AppHelper.callAfter(
                lambda: self.eval_js_sync_on_main(
                    "window.__iclipStartQuitFlush && window.__iclipStartQuitFlush('hide')",
                    timeout=0.5,
                )
            )
        except Exception:
            pass
        self.hide_window()
        return False

    def install_cocoa_integrations(self) -> None:
        """Attach native Chinese menus, Dock reopen handler, and safe <500ms quit flush."""
        import AppKit
        import Foundation
        from webview.platforms.cocoa import BrowserView

        controller = self
        bv = self._get_browser_view()
        if bv is not None:
            # Clear pywebview's menu list so windowDidBecomeKey_ never clobbers our native menu bar.
            bv.menu = None
            ns_win = getattr(bv, "window", None)
            if ns_win is not None:
                try:
                    mask = int(ns_win.styleMask())
                    if not (mask & int(AppKit.NSWindowStyleMaskResizable)):
                        ns_win.setStyleMask_(mask | int(AppKit.NSWindowStyleMaskResizable))
                except Exception:
                    pass

        class IClipAppDelegate(AppKit.NSObject):
            def applicationShouldHandleReopen_hasVisibleWindows_(self, app: Any, has_visible: bool) -> bool:
                controller.show_single_window()
                return True

            def applicationShouldTerminate_(self, app: Any) -> int:
                controller.quitting = True
                inst_check = controller._get_browser_view()
                webview_ready = inst_check is not None and getattr(inst_check, "webview", None) is not None
                status = controller.flush_before_quit_on_main(timeout=3.5) if webview_ready else "error:webview_unavailable"
                if status not in ("clean", "saved"):
                    unrecoverable_bridge = status in (
                        "error:webview_unavailable",
                        "error:missing_bridge",
                    ) or str(status).startswith("error:unexpected_start:missing_bridge")
                    if unrecoverable_bridge:
                        print(
                            f"[{APP_NAME}] Warning: allowing quit because WebView bridge is unavailable ({status}).",
                            file=sys.stderr,
                        )
                    elif controller.no_activate:
                        controller.quitting = False
                        return AppKit.NSTerminateCancel
                    else:
                        alert = AppKit.NSAlert.alloc().init()
                        alert.setAlertStyle_(AppKit.NSAlertStyleWarning)
                        alert.setMessageText_("笔记或偏好尚未确认保存")
                        alert.setInformativeText_(
                            f"退出前保存未收到确认（{status}）。你可以返回应用重试保存，或放弃未确认修改并退出。"
                        )
                        alert.addButtonWithTitle_("返回应用")
                        alert.addButtonWithTitle_("放弃修改并退出")
                        choice = alert.runModal()
                        if choice != AppKit.NSAlertSecondButtonReturn:
                            controller.quitting = False
                            return AppKit.NSTerminateCancel
                if controller.sync_engine is not None and not controller.sync_engine.stop(timeout=3.5):
                    print(
                        f"[{APP_NAME}] Error: sync engine failed to stop within quit timeout.",
                        file=sys.stderr,
                    )
                    if not controller.no_activate:
                        alert = AppKit.NSAlert.alloc().init()
                        alert.setAlertStyle_(AppKit.NSAlertStyleWarning)
                        alert.setMessageText_("后台同步尚未结束")
                        alert.setInformativeText_("外部连接器仍在退出中。请稍候再退出，或选择强制退出。")
                        alert.addButtonWithTitle_("返回应用")
                        alert.addButtonWithTitle_("强制退出")
                        choice = alert.runModal()
                        if choice != AppKit.NSAlertSecondButtonReturn:
                            controller.quitting = False
                            return AppKit.NSTerminateCancel
                    else:
                        controller.quitting = False
                        return AppKit.NSTerminateCancel
                inst = controller._get_browser_view()
                if inst is not None and inst.window is not None:
                    inst.window.close()
                return AppKit.NSTerminateNow

            def applicationSupportsSecureRestorableState_(self, app: Any) -> bool:
                return True

        class IClipMenuTarget(AppKit.NSObject):
            def openAbout_(self, sender: Any) -> None:
                controller.run_js_command("about")

            def cmdAdd_(self, sender: Any) -> None:
                controller.run_js_command("add")

            def cmdImport_(self, sender: Any) -> None:
                controller.run_js_command("import")

            def cmdSync_(self, sender: Any) -> None:
                controller.run_js_command("sync")

            def cmdSave_(self, sender: Any) -> None:
                controller.run_js_command("save")

            def cmdSearch_(self, sender: Any) -> None:
                controller.run_js_command("search")

            def cmdReload_(self, sender: Any) -> None:
                controller.run_js_command("reload")

            def cmdToggleTheme_(self, sender: Any) -> None:
                controller.run_js_command("toggleTheme")

            def cmdToggleLang_(self, sender: Any) -> None:
                controller.run_js_command("toggleLang")

            def showMainWindow_(self, sender: Any) -> None:
                controller.show_single_window()

        self._app_delegate = IClipAppDelegate.alloc().init()
        self._menu_target = IClipMenuTarget.alloc().init()
        BrowserView._shared_app_delegate = self._app_delegate
        BrowserView.app.setDelegate_(self._app_delegate)

        # Build native Chinese macOS menu bar with standard shortcuts.
        main_menu = AppKit.NSMenu.alloc().init()

        def _add_submenu(title: str) -> Any:
            holder = AppKit.NSMenuItem.alloc().init()
            sub = AppKit.NSMenu.alloc().initWithTitle_(title)
            holder.setSubmenu_(sub)
            main_menu.addItem_(holder)
            return sub

        def _add_item(
            menu: Any,
            title: str,
            action: str,
            key: str = "",
            *,
            target: Any = None,
            modifiers: int | None = None,
        ) -> Any:
            item = menu.addItemWithTitle_action_keyEquivalent_(title, action, key)
            if target is not None:
                item.setTarget_(target)
            if modifiers is not None:
                item.setKeyEquivalentModifierMask_(modifiers)
            return item

        # 1. App Menu (iClip)
        app_menu = _add_submenu(APP_NAME)
        _add_item(app_menu, f"关于 {BRAND_FULL}", "openAbout:", "", target=self._menu_target)
        app_menu.addItem_(AppKit.NSMenuItem.separatorItem())
        services_item = app_menu.addItemWithTitle_action_keyEquivalent_("服务", None, "")
        services_menu = AppKit.NSMenu.alloc().initWithTitle_("服务")
        BrowserView.app.setServicesMenu_(services_menu)
        services_item.setSubmenu_(services_menu)
        app_menu.addItem_(AppKit.NSMenuItem.separatorItem())
        _add_item(app_menu, f"隐藏 {APP_NAME}", "hide:", "h")
        _add_item(
            app_menu,
            "隐藏其他",
            "hideOtherApplications:",
            "h",
            modifiers=AppKit.NSEventModifierFlagOption | AppKit.NSEventModifierFlagCommand,
        )
        _add_item(app_menu, "显示全部", "unhideAllApplications:", "")
        app_menu.addItem_(AppKit.NSMenuItem.separatorItem())
        _add_item(app_menu, f"退出 {APP_NAME}", "terminate:", "q")

        # 2. File Menu (文件)
        file_menu = _add_submenu("文件")
        _add_item(file_menu, "添加链接…", "cmdAdd:", "n", target=self._menu_target)
        _add_item(
            file_menu,
            "导入收藏…",
            "cmdImport:",
            "i",
            target=self._menu_target,
            modifiers=AppKit.NSEventModifierFlagShift | AppKit.NSEventModifierFlagCommand,
        )
        _add_item(
            file_menu,
            "来源同步…",
            "cmdSync:",
            "s",
            target=self._menu_target,
            modifiers=AppKit.NSEventModifierFlagShift | AppKit.NSEventModifierFlagCommand,
        )
        file_menu.addItem_(AppKit.NSMenuItem.separatorItem())
        _add_item(file_menu, "保存笔记", "cmdSave:", "s", target=self._menu_target)
        file_menu.addItem_(AppKit.NSMenuItem.separatorItem())
        _add_item(file_menu, "关闭窗口", "performClose:", "w")

        # 3. Edit Menu (编辑)
        edit_menu = _add_submenu("编辑")
        _add_item(edit_menu, "撤销", "undo:", "z")
        _add_item(
            edit_menu,
            "重做",
            "redo:",
            "z",
            modifiers=AppKit.NSEventModifierFlagShift | AppKit.NSEventModifierFlagCommand,
        )
        edit_menu.addItem_(AppKit.NSMenuItem.separatorItem())
        _add_item(edit_menu, "剪切", "cut:", "x")
        _add_item(edit_menu, "拷贝", "copy:", "c")
        _add_item(edit_menu, "粘贴", "paste:", "v")
        _add_item(edit_menu, "全选", "selectAll:", "a")
        edit_menu.addItem_(AppKit.NSMenuItem.separatorItem())
        _add_item(edit_menu, "查找…", "cmdSearch:", "f", target=self._menu_target)

        # 4. View Menu (显示)
        view_menu = _add_submenu("显示")
        _add_item(view_menu, "重新载入", "cmdReload:", "r", target=self._menu_target)
        _add_item(view_menu, "切换深浅色外观", "cmdToggleTheme:", "", target=self._menu_target)
        _add_item(view_menu, "切换中文 / English", "cmdToggleLang:", "", target=self._menu_target)
        view_menu.addItem_(AppKit.NSMenuItem.separatorItem())
        _add_item(
            view_menu,
            "进入全屏幕",
            "toggleFullScreen:",
            "f",
            modifiers=AppKit.NSEventModifierFlagControl | AppKit.NSEventModifierFlagCommand,
        )

        # 5. Window Menu (窗口)
        win_menu = _add_submenu("窗口")
        _add_item(win_menu, "最小化", "performMiniaturize:", "m")
        _add_item(win_menu, "缩放", "performZoom:", "")
        win_menu.addItem_(AppKit.NSMenuItem.separatorItem())
        _add_item(win_menu, "显示主窗口", "showMainWindow:", "", target=self._menu_target)
        BrowserView.app.setWindowsMenu_(win_menu)

        BrowserView.app.setMainMenu_(main_menu)
        if not self.no_activate and bv is not None and bv.window is not None:
            bv.window.setTitle_(APP_NAME)
            # Ensure Foundation symbol stays referenced cleanly.
            _ = Foundation.YES


def _configure_cocoa_no_activate() -> None:
    """Keep pywebview Cocoa strictly windowless/non-activated (Prohibited policy, never ordering windows on-screen)."""
    import AppKit
    from PyObjCTools import AppHelper
    from webview.platforms.cocoa import BrowserView

    BrowserView.app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyProhibited)

    def _quiet_first_show(self: Any) -> None:
        self.window.orderOut_(None)
        self.shown.set()
        if not BrowserView.app.isRunning():
            new_menu = self._recreate_menus(self.menu)
            BrowserView.app.setMainMenu_(new_menu)
            AppHelper.installMachInterrupt()
            BrowserView.app.run()

    BrowserView.first_show = _quiet_first_show


def _prepare_runtime_env() -> None:
    """Ensure packaged macOS apps have valid TLS CA roots and can find optional Homebrew media tools."""
    try:
        import certifi

        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    except ImportError:
        pass
    if sys.platform == "darwin":
        extra_paths = ("/opt/homebrew/bin", "/usr/local/bin")
        current = os.environ.get("PATH", os.defpath)
        parts = [p for p in current.split(os.pathsep) if p]
        for extra in extra_paths:
            if extra not in parts:
                parts.append(extra)
        os.environ["PATH"] = os.pathsep.join(parts)


def validate_verify_output_dir(output_dir: Path, *, home: Path | None = None) -> Path:
    """Strictly read-only guard ensuring a verification output path never overlaps a legacy or iClip library."""
    expanded = output_dir.expanduser()
    try:
        if expanded.is_symlink():
            raise ProtectedLibraryError(f"验收输出目录不能是符号链接：{expanded}")
        resolved = _realpath(expanded)
        user_home = _realpath(home or Path.home())
    except ProtectedLibraryError:
        raise
    except OSError as exc:
        raise ProtectedLibraryError(f"无法解析验收输出目录：{output_dir}（{exc}）") from exc

    if resolved.exists() and not resolved.is_dir():
        raise ProtectedLibraryError(f"验收输出路径不是目录：{resolved}")

    protected_roots = [
        _realpath(user_home / ".favbrain"),
        _realpath(user_home / ".clipbrain"),
        _realpath(user_home / "Library" / "Application Support" / "iClip"),
        _realpath(user_home / "Library" / "Application Support" / "com.clipbrain.desktop"),
    ]
    for root in protected_roots:
        if _is_same_or_child(resolved, root):
            raise ProtectedLibraryError(f"验收输出目录不得指向受保护目录：{resolved}")

    app_support = _realpath(user_home / "Library" / "Application Support")
    if _is_same_or_child(resolved, app_support) and resolved != app_support:
        top_name = resolved.relative_to(app_support).parts[0].lower()
        if top_name in PROTECTED_APP_SUPPORT_EXACT or any(
            top_name.startswith(prefix) for prefix in PROTECTED_APP_SUPPORT_PREFIXES
        ):
            raise ProtectedLibraryError(f"验收输出目录不得指向旧版应用目录：{resolved}")

    for directory in (resolved, *resolved.parents):
        fail_closed_here = directory == resolved or _is_same_or_child(directory, user_home)
        try:
            dir_exists = directory.exists()
            dir_is_dir = directory.is_dir() if dir_exists else False
        except OSError as exc:
            if fail_closed_here:
                raise ProtectedLibraryError(f"无法读取验收输出目录属性：{directory}（{exc}）") from exc
            continue
        if not dir_is_dir:
            continue
        for marker in (*LEGACY_MARKER_FILES, "favbrain.sqlite3", LIBRARY_MARKER):
            if _path_entry_present(directory / marker, fail_closed_on_perm=fail_closed_here):
                raise ProtectedLibraryError(f"验收输出目录与既有库重叠（{marker}）：{directory}")

    return resolved


def launch(
    config: AppConfig | None = None,
    *,
    no_activate: bool = False,
    verify_dir: Path | None = None,
    verify_phase: str = "",
    isolated_gui_session: bool = False,
) -> int:
    """Launch iClip in a native macOS window backed by an isolated local library."""
    has_verify_intent = bool(verify_dir is not None or bool(verify_phase) or isolated_gui_session)
    if has_verify_intent:
        if (
            verify_dir is None
            or config is None
            or not isolated_gui_session
            or os.environ.get("ICLIP_ISOLATED_GUI_SESSION", "").strip() != "1"
        ):
            print(
                f"[{APP_NAME}] 拒绝在默认会话启动界面验收: 默认自动验收禁止构造、显示或写入原生窗口；"
                "如需可见交互验收，须显式提供 --home、--verify-e2e、--isolated-gui-session 并设置 ICLIP_ISOLATED_GUI_SESSION=1。",
                file=sys.stderr,
            )
            return 2
        try:
            validate_verify_output_dir(verify_dir)
        except ProtectedLibraryError as exc:
            print(f"[{APP_NAME}] 拒绝验收输出目录: {exc}", file=sys.stderr)
            return 2

    _prepare_runtime_env()
    no_activate = no_activate or os.environ.get("ICLIP_NO_ACTIVATE", "").strip() in ("1", "true", "yes")
    err_silent = no_activate or has_verify_intent
    target_config = config or AppConfig(data_dir=default_iclip_data_dir())

    try:
        validate_iclip_data_dir(target_config.data_dir)
    except ProtectedLibraryError as exc:
        show_native_error("无法打开指定目录", str(exc), silent=err_silent)
        return 2

    try:
        import webview
    except ImportError as exc:
        msg = "未安装桌面依赖，请先执行：pip install 'clipbrain[desktop]'"
        show_native_error("缺少桌面运行依赖", msg, silent=err_silent)
        raise RuntimeError("Install the optional desktop extra: pip install 'clipbrain[desktop]'") from exc

    is_real_cocoa = False
    settings_obj = getattr(webview, "settings", None)
    has_real_settings = isinstance(settings_obj, MutableMapping)
    if sys.platform == "darwin" and has_real_settings:
        try:
            import AppKit  # noqa: F401
            import webview.platforms.cocoa as _cocoa  # noqa: F401

            is_real_cocoa = True
        except Exception:
            is_real_cocoa = False

    if has_real_settings:
        settings_obj["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        settings_obj["ALLOW_FILE_URLS"] = False
        if is_real_cocoa:
            settings_obj["SHOW_DEFAULT_MENUS"] = False

    if is_real_cocoa and no_activate:
        _configure_cocoa_no_activate()

    try:
        server_box: list[Any] = []
        with desktop_server(target_config, validate_isolated=True, server_box=server_box) as url:
            window = webview.create_window(
                APP_NAME,
                url,
                width=1220,
                height=820,
                min_size=(860, 620),
                resizable=True,
                text_select=True,
                hidden=no_activate,
                focus=not no_activate,
            )
            controller = _MacDesktopController(
                window,
                target_config,
                no_activate=no_activate,
                allow_window_ops=isolated_gui_session,
                sync_engine=getattr(server_box[0], "sync_engine", None) if server_box else None,
            )
            events = getattr(window, "events", None)
            if is_real_cocoa and events is not None and hasattr(events, "closing"):
                events.closing += controller.handle_closing_event

            def _on_start() -> None:
                if is_real_cocoa:
                    from PyObjCTools import AppHelper

                    ready = threading.Event()
                    err_box: list[BaseException] = []

                    def _install() -> None:
                        try:
                            controller.install_cocoa_integrations()
                        except BaseException as exc:  # pragma: no cover
                            err_box.append(exc)
                            print(f"[{APP_NAME}] Cocoa setup error: {exc}", file=sys.stderr)
                        finally:
                            ready.set()

                    AppHelper.callAfter(_install)
                    ready.wait(timeout=5.0)
                if verify_dir is not None:
                    from favbrain._mac_verify import run_packaged_verification

                    try:
                        run_packaged_verification(
                            controller,
                            url=url,
                            data_dir=target_config.data_dir,
                            output_dir=verify_dir,
                            phase=verify_phase or "phase1",
                        )
                    except BaseException as exc:  # pragma: no cover
                        controller.exit_code = 1
                        print(f"[{APP_NAME}] Verification error: {exc}", file=sys.stderr)

            start_kwargs: dict[str, Any] = {"private_mode": True}
            if is_real_cocoa:
                start_kwargs["gui"] = "cocoa"
                start_kwargs["func"] = _on_start
            elif verify_dir is not None:
                start_kwargs["func"] = _on_start
            webview.start(**start_kwargs)
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        show_native_error("iClip 启动失败", str(exc), silent=err_silent)
        return 1
    return int(controller.exit_code)


def _validate_option_value(
    flag: str,
    raw_value: str,
    *,
    reject_mcp_literal: bool = True,
) -> str:
    """Reject missing, blank, flag-like (`-...`), or subcommand-like option values before any write."""
    cleaned = raw_value.strip()
    if not cleaned:
        raise ValueError(f"{flag} requires a non-empty value")
    if cleaned.startswith("-"):
        raise ValueError(f"{flag} missing value (got flag-like token {raw_value!r})")
    if reject_mcp_literal and cleaned == "mcp":
        raise ValueError(f"{flag} missing value (got subcommand 'mcp')")
    return raw_value


def _parse_bundle_cli_argv(argv: list[str]) -> dict[str, Any]:
    """Single-pass strict CLI parser shared by packaged iClip GUI and packaged iClip MCP.

    Rejects abbreviations, missing/flag-like values, duplicate options, unknown flags,
    and cross-mode flag mixing BEFORE resolving or creating any directory.
    """
    mode: str = "gui"
    seen_mcp = False
    data_dir: str | None = None
    allow_write = False
    provider: str | None = None
    no_activate = False
    isolated_gui_session = False
    verify_dir: str | None = None
    verify_phase: str | None = None
    seen_gui_only: list[str] = []
    seen_mcp_only: list[str] = []

    idx = 0
    while idx < len(argv):
        arg = argv[idx]
        if arg in ("-h", "--help"):
            return {"mode": "help"}
        if arg == "mcp":
            if seen_mcp:
                raise ValueError("Duplicate 'mcp' subcommand")
            seen_mcp = True
            mode = "mcp"
            idx += 1
            continue
        if arg in ("--home", "--data-dir"):
            if idx + 1 >= len(argv):
                raise ValueError(f"{arg} requires a directory path")
            if data_dir is not None:
                raise ValueError("Specify --home / --data-dir at most once")
            data_dir = _validate_option_value(arg, argv[idx + 1])
            idx += 2
            continue
        if arg.startswith("--home=") or arg.startswith("--data-dir="):
            flag, raw_val = arg.split("=", 1)
            if data_dir is not None:
                raise ValueError("Specify --home / --data-dir at most once")
            data_dir = _validate_option_value(flag, raw_val)
            idx += 1
            continue
        if arg == "--allow-write":
            allow_write = True
            seen_mcp_only.append(arg)
            idx += 1
            continue
        if arg == "--provider":
            if idx + 1 >= len(argv):
                raise ValueError("--provider requires a value")
            if provider is not None:
                raise ValueError("Specify --provider at most once")
            cand = _validate_option_value("--provider", argv[idx + 1]).strip().lower()
            if cand not in ALLOWED_MCP_PROVIDERS:
                raise ValueError(f"Unsupported --provider value: {argv[idx + 1]!r}")
            provider = cand
            seen_mcp_only.append(arg)
            idx += 2
            continue
        if arg.startswith("--provider="):
            if provider is not None:
                raise ValueError("Specify --provider at most once")
            raw_val = arg.split("=", 1)[1]
            cand = _validate_option_value("--provider", raw_val).strip().lower()
            if cand not in ALLOWED_MCP_PROVIDERS:
                raise ValueError(f"Unsupported --provider value: {raw_val!r}")
            provider = cand
            seen_mcp_only.append("--provider")
            idx += 1
            continue
        if arg == "--no-activate":
            no_activate = True
            seen_gui_only.append(arg)
            idx += 1
            continue
        if arg == "--isolated-gui-session":
            isolated_gui_session = True
            seen_gui_only.append(arg)
            idx += 1
            continue
        if arg == "--verify-e2e":
            if idx + 1 >= len(argv):
                raise ValueError("--verify-e2e requires an output directory")
            if verify_dir is not None:
                raise ValueError("Specify --verify-e2e at most once")
            verify_dir = _validate_option_value("--verify-e2e", argv[idx + 1])
            seen_gui_only.append(arg)
            idx += 2
            continue
        if arg.startswith("--verify-e2e="):
            if verify_dir is not None:
                raise ValueError("Specify --verify-e2e at most once")
            verify_dir = _validate_option_value("--verify-e2e", arg.split("=", 1)[1])
            seen_gui_only.append("--verify-e2e")
            idx += 1
            continue
        if arg == "--verify-phase":
            if idx + 1 >= len(argv):
                raise ValueError("--verify-phase requires a phase name")
            if verify_phase is not None:
                raise ValueError("Specify --verify-phase at most once")
            verify_phase = _validate_option_value("--verify-phase", argv[idx + 1])
            seen_gui_only.append(arg)
            idx += 2
            continue
        if arg.startswith("--verify-phase="):
            if verify_phase is not None:
                raise ValueError("Specify --verify-phase at most once")
            verify_phase = _validate_option_value("--verify-phase", arg.split("=", 1)[1])
            seen_gui_only.append("--verify-phase")
            idx += 1
            continue
        raise ValueError(f"Unsupported or ambiguous argument: {arg}")

    if mode == "mcp" and seen_gui_only:
        raise ValueError(f"GUI-only options cannot be used with 'mcp': {', '.join(seen_gui_only)}")
    if mode == "gui" and seen_mcp_only:
        raise ValueError(f"MCP-only options require the 'mcp' subcommand: {', '.join(seen_mcp_only)}")

    return {
        "mode": mode,
        "data_dir": data_dir,
        "allow_write": allow_write,
        "provider": provider,
        "no_activate": no_activate,
        "isolated_gui_session": isolated_gui_session,
        "verify_dir": verify_dir,
        "verify_phase_raw": verify_phase,
        "verify_phase": verify_phase or "phase1",
        "has_verify_intent": bool(verify_dir is not None or verify_phase is not None or isolated_gui_session),
    }


def decide_bundle_cli_action(
    argv: list[str],
    *,
    env: Mapping[str, str] | None = None,
    silent: bool = False,
) -> dict[str, Any]:
    """Pure, side-effect-free decision function evaluated BEFORE any library resolution, write, alert, or GUI import."""
    cleaned = [a for a in argv if not a.startswith("-psn_")]
    try:
        parsed = _parse_bundle_cli_argv(cleaned)
    except ValueError as exc:
        return {
            "action": "reject",
            "exit_code": 2,
            "stream_only": True,
            "write_report": False,
            "has_verify_intent": False,
            "stage": "invalid_args",
            "message": f"参数无效: {exc}",
        }

    if parsed["mode"] == "help":
        return {
            "action": "help",
            "exit_code": 0,
            "stream_only": True,
            "write_report": False,
            "has_verify_intent": False,
        }

    if parsed["mode"] == "mcp":
        return {
            "action": "mcp",
            "parsed": parsed,
            "exit_code": 0,
            "stream_only": True,
            "write_report": False,
            "has_verify_intent": False,
        }

    has_verify_intent = bool(parsed["has_verify_intent"])
    if has_verify_intent:
        env_map = env if env is not None else os.environ
        if parsed["verify_dir"] is None:
            return {
                "action": "reject",
                "exit_code": 2,
                "stream_only": True,
                "write_report": False,
                "has_verify_intent": True,
                "stage": "gui_session_required",
                "message": "验收参数不完整：--verify-phase / --isolated-gui-session 必须配合 --verify-e2e、显式 --home 及独立图形会话环境使用，已零写入停止。",
            }
        if parsed["data_dir"] is None:
            return {
                "action": "reject",
                "exit_code": 2,
                "stream_only": True,
                "write_report": False,
                "has_verify_intent": True,
                "stage": "gui_session_required",
                "message": "拒绝验证参数：--verify-e2e 必须配合显式隔离 --home 目录使用，不读取默认库或环境变量，已零写入停止。",
            }
        if not (parsed["isolated_gui_session"] and str(env_map.get("ICLIP_ISOLATED_GUI_SESSION", "")).strip() == "1"):
            return {
                "action": "reject",
                "exit_code": 2,
                "stream_only": True,
                "write_report": False,
                "has_verify_intent": True,
                "stage": "gui_session_required",
                "message": "默认自动验收禁止构造、显示原生窗口或写输出文件；如需可见交互验收，须显式传入 --isolated-gui-session 并设置 ICLIP_ISOLATED_GUI_SESSION=1。",
            }
        return {
            "action": "gui",
            "parsed": parsed,
            "exit_code": 0,
            "stream_only": True,
            "write_report": False,
            "has_verify_intent": True,
        }

    return {
        "action": "gui",
        "parsed": parsed,
        "exit_code": 0,
        "stream_only": bool(parsed["no_activate"] or silent),
        "write_report": False,
        "has_verify_intent": False,
    }


def run_bundle_cli(argv: list[str], *, silent: bool = False) -> int:
    """Packaged iClip.app entry point: evaluate all verification/CLI decisions BEFORE library resolution, writes, or alerts."""
    decision = decide_bundle_cli_action(argv, env=os.environ, silent=silent)
    if decision["action"] == "reject":
        print(f"[{APP_NAME}] {decision['message']}", file=sys.stderr)
        return int(decision["exit_code"])

    if decision["action"] == "help":
        print(
            "Usage:\n"
            "  iClip [--home DIR] [--no-activate]\n"
            "  iClip mcp [--home DIR] [--allow-write] [--provider auto|openai|anthropic|gemini|cli|mock]\n"
        )
        return 0

    parsed = decision["parsed"]
    if decision["action"] == "mcp":
        try:
            target_dir = resolve_iclip_target_dir(parsed["data_dir"])
            safe_dir = ensure_iclip_data_dir(target_dir)
        except ProtectedLibraryError as exc:
            print(f"[{APP_NAME}] 无法启动 iClip MCP: {exc}", file=sys.stderr)
            return 2
        from favbrain.cli import serve_mcp

        return serve_mcp(
            AppConfig(data_dir=safe_dir),
            allow_write=parsed["allow_write"],
            provider=parsed["provider"],
        )

    has_verify_intent = bool(decision["has_verify_intent"])
    err_silent = bool(decision["stream_only"])
    verify_path: Path | None = None
    if has_verify_intent:
        try:
            verify_path = validate_verify_output_dir(Path(parsed["verify_dir"]))
        except ProtectedLibraryError as exc:
            print(f"[{APP_NAME}] 拒绝验收输出目录: {exc}", file=sys.stderr)
            return 2

    try:
        target_dir = resolve_iclip_target_dir(parsed["data_dir"])
    except ProtectedLibraryError as exc:
        if has_verify_intent:
            print(f"[{APP_NAME}] 无法打开指定目录: {exc}", file=sys.stderr)
        else:
            show_native_error("无法打开指定目录", str(exc), silent=err_silent)
        return 2

    cfg = AppConfig(data_dir=target_dir)
    return launch(
        cfg,
        no_activate=parsed["no_activate"] or silent,
        verify_dir=verify_path,
        verify_phase=parsed["verify_phase"] if has_verify_intent else "",
        isolated_gui_session=parsed["isolated_gui_session"],
    )


if __name__ == "__main__":
    raise SystemExit(run_bundle_cli(sys.argv[1:]))
