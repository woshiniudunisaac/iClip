"""Reproducible macOS build and single-entry install script for iClip.app (iClip by Isaac).

Domain: Local desktop packaging (PyInstaller + Info.plist stamping with Documents usage description
    + optional local fixed certificate codesign via `security -i` stdin unlock with ad-hoc fallback
    + allowlisted atomic manifest + 4-step macOS single-entry install closure: CFBundleIdentifier check,
    exact-path graceful stop, 0o600 .tar.gz backup, staged verify & atomic swap with old_stage protection,
    dist/build cleanup, and LaunchServices unregister + single-entry verification).
IO: Writes build artifacts to build/ and dist/ (or explicit --output-dir). On explicit --install /
    --install-only, updates the target .app path and sibling .backups directory only; never touches user libraries.
Docs: docs/iclip-mac.md, docs/guide.md and docs/开发文档.md.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from favbrain import __version__  # noqa: E402
from scripts.build_doc_index import DOC_FILES, check_index, verify_resources  # noqa: E402
from favbrain.mac_window import APP_NAME, BRAND_FULL, BUNDLE_ID  # noqa: E402

ICON_PATH = ROOT / "assets" / "iClip.icns"
LSREGISTER_BIN = Path(
    "/System/Library/Frameworks/CoreServices.framework/Frameworks/"
    "LaunchServices.framework/Support/lsregister"
)
BACKUP_BUNDLE_DIR = f"{BUNDLE_ID}.backups"
DOCUMENTS_FOLDER_USAGE_DESCRIPTION = (
    "iClip 仅在您主动读取或导入本地文稿、书签及工作区文件时访问“文稿”文件夹。 / "
    "iClip accesses your Documents folder only when you read or import local documents and workspace files."
)
CODESIGN_ENV_KEYS = (
    "MACOS_CODESIGN_CERT_SHA1",
    "MACOS_CODESIGN_IDENTITY",
    "MACOS_CODESIGN_KEYCHAIN",
    "MACOS_CODESIGN_KEYCHAIN_PASSWORD",
)
PASSWORD_ENV_KEYS = frozenset({"MACOS_CODESIGN_KEYCHAIN_PASSWORD"})
_SIGNING_MANIFEST_KEY_ORDER = (
    "signing_mode",
    "config_source",
    "uses_custom_keychain",
    "notarized",
    "codesign_verify_ok",
    "spctl_exit_code",
    "binary_arch",
    "app_binary_sha256",
)
_RAW_CERT_SHA1_RE = re.compile(r"\b[0-9a-fA-F]{40}\b")
_LS_STANZA_SPLIT_RE = re.compile(r"(?m)^-{3,}\s*$")
_LS_IDENTIFIER_RE = re.compile(r"(?m)^identifier:\s*(\S+)\s*$")
_LS_PATH_RE = re.compile(r"(?m)^path:\s*(.+?)(?:\s+\(0x[0-9a-fA-F]+\))?\s*$")


@dataclass(frozen=True)
class CodesignConfig:
    """Resolved macOS codesigning configuration with redacted password repr."""

    sign_target: str
    keychain: Path | None = None
    keychain_password: str | None = field(default=None, repr=False)
    source: str = "ad-hoc-default"
    signing_mode: str = "ad-hoc-local"


def default_codesign_config_path(*, home: Path | None = None) -> Path:
    """Return the optional local codesign config file path without hardcoding personal paths."""
    return (home or Path.home()).expanduser() / ".config" / "macos-codesign" / "config.env"


def _clean_env_value(mapping: Mapping[str, str], key: str) -> str:
    raw = mapping.get(key)
    return raw.strip() if isinstance(raw, str) else ""


def _clean_password_value(mapping: Mapping[str, str], key: str) -> str:
    """Return password preserving leading/trailing spaces, stripping only trailing CR/LF."""
    raw = mapping.get(key)
    return raw.rstrip("\r\n") if isinstance(raw, str) else ""


def _parse_quoted_env_value(raw_val: str) -> tuple[str, bool]:
    """Parse a leading quoted env value with optional trailing whitespace and # comment."""
    if raw_val.startswith('"'):
        chars: list[str] = []
        i = 1
        length = len(raw_val)
        while i < length:
            ch = raw_val[i]
            if ch == "\\" and i + 1 < length and raw_val[i + 1] in ('"', "\\"):
                chars.append(raw_val[i + 1])
                i += 2
                continue
            if ch == '"':
                tail = raw_val[i + 1 :]
                if not tail or (
                    tail[0].isspace() and (not tail.strip() or tail.lstrip().startswith("#"))
                ):
                    return "".join(chars), True
                return raw_val, False
            chars.append(ch)
            i += 1
        return raw_val, False
    if raw_val.startswith("'"):
        end = raw_val.find("'", 1)
        if end >= 1:
            tail = raw_val[end + 1 :]
            if not tail or (
                tail[0].isspace() and (not tail.strip() or tail.lstrip().startswith("#"))
            ):
                return raw_val[1:end], True
        return raw_val, False
    return raw_val, False


def parse_codesign_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE / KEY="VALUE" entries from a local codesign config.env without logging secrets."""
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").split("\n"):
        raw_line = raw_line.rstrip("\r")
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        work = raw_line.lstrip()
        if work.startswith("export ") or work.startswith("export\t"):
            work = work[len("export") :].lstrip(" \t")
        key, sep, raw_val = work.partition("=")
        if not sep:
            continue
        name = key.strip()
        if not name:
            continue
        if name in PASSWORD_ENV_KEYS:
            # Keep leading/trailing spaces verbatim for unquoted and quoted passwords alike.
            val, quoted = _parse_quoted_env_value(raw_val)
            if not quoted:
                val = raw_val
        else:
            stripped = raw_val.strip()
            val, quoted = _parse_quoted_env_value(stripped)
            if not quoted:
                # Strip trailing inline comments only when separated by whitespace.
                val = re.split(r"\s+#", stripped, maxsplit=1)[0].strip()
        if val != "":
            values[name] = val
        else:
            values.pop(name, None)
    return values


def resolve_codesign_config(
    *,
    env: Mapping[str, str] | None = None,
    config_path: Path | None = None,
    home: Path | None = None,
) -> CodesignConfig:
    """Resolve signing target: explicit env -> ~/.config/macos-codesign/config.env -> ad-hoc '-'."""
    env_map = os.environ if env is None else env

    env_sha1 = _clean_env_value(env_map, "MACOS_CODESIGN_CERT_SHA1")
    env_ident = _clean_env_value(env_map, "MACOS_CODESIGN_IDENTITY")
    if env_sha1 or env_ident:
        target = env_sha1 or env_ident
        if target == "-":
            return CodesignConfig(
                sign_target="-",
                keychain=None,
                keychain_password=None,
                source="env",
                signing_mode="ad-hoc-local",
            )
        env_kc = _clean_env_value(env_map, "MACOS_CODESIGN_KEYCHAIN")
        env_pw = _clean_password_value(env_map, "MACOS_CODESIGN_KEYCHAIN_PASSWORD")
        return CodesignConfig(
            sign_target=target,
            keychain=Path(env_kc).expanduser() if env_kc else None,
            keychain_password=env_pw if env_pw != "" else None,
            source="env",
            signing_mode="local-certificate",
        )

    cfg_path = config_path or default_codesign_config_path(home=home)
    try:
        file_map = parse_codesign_env_file(cfg_path)
    except OSError:
        file_map = {}

    file_sha1 = _clean_env_value(file_map, "MACOS_CODESIGN_CERT_SHA1")
    file_ident = _clean_env_value(file_map, "MACOS_CODESIGN_IDENTITY")
    if file_sha1 or file_ident:
        target = file_sha1 or file_ident
        if target == "-":
            return CodesignConfig(
                sign_target="-",
                keychain=None,
                keychain_password=None,
                source="config-file",
                signing_mode="ad-hoc-local",
            )
        kc = _clean_env_value(env_map, "MACOS_CODESIGN_KEYCHAIN") or _clean_env_value(
            file_map, "MACOS_CODESIGN_KEYCHAIN"
        )
        env_pw = _clean_password_value(env_map, "MACOS_CODESIGN_KEYCHAIN_PASSWORD")
        file_pw = _clean_password_value(file_map, "MACOS_CODESIGN_KEYCHAIN_PASSWORD")
        pw = env_pw if env_pw != "" else file_pw
        return CodesignConfig(
            sign_target=target,
            keychain=Path(kc).expanduser() if kc else None,
            keychain_password=pw if pw != "" else None,
            source="config-file",
            signing_mode="local-certificate",
        )

    return CodesignConfig(
        sign_target="-",
        keychain=None,
        keychain_password=None,
        source="ad-hoc-default",
        signing_mode="ad-hoc-local",
    )


def _quote_security_interactive_arg(value: str, *, label: str) -> str:
    """Quote a single argument for `security -i` stdin without shell expansion or secret leakage."""
    if "\n" in value or "\r" in value or "\x00" in value:
        raise ValueError(f"Invalid control character in macOS codesign {label}")
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _build_security_unlock_stdin(password: str, keychain: Path | None = None) -> str:
    """Build a single-line `security -i` unlock-keychain command for stdin delivery."""
    quoted_pw = _quote_security_interactive_arg(password, label="keychain password")
    if keychain is not None:
        quoted_kc = _quote_security_interactive_arg(os.fspath(keychain), label="keychain path")
        return f"unlock-keychain -p {quoted_pw} -- {quoted_kc}\n"
    return f"unlock-keychain -p {quoted_pw}\n"


def _sanitize_signing_manifest(signing: Mapping[str, object]) -> dict[str, object]:
    """Keep only allowlisted signing metadata and block raw 40-hex cert SHA-1 fingerprints."""
    sanitized: dict[str, object] = {}
    for key in _SIGNING_MANIFEST_KEY_ORDER:
        if key not in signing:
            continue
        val = signing[key]
        if key != "app_binary_sha256" and isinstance(val, str) and _RAW_CERT_SHA1_RE.search(val):
            raise ValueError(f"Refusing to emit raw SHA-1 fingerprint in signing manifest field {key!r}")
        sanitized[key] = val
    return sanitized


def _atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text via a sibling temp file, refusing symlink targets."""
    if path.is_symlink():
        raise ValueError(f"Refusing to overwrite symlink file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}"
    try:
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def default_install_app_path(*, home: Path | None = None) -> Path:
    """Return the canonical single macOS install path for iClip.app."""
    return (home or Path.home()).expanduser() / "Applications" / f"{APP_NAME}.app"


def default_backup_dir(*, home: Path | None = None, platform_name: str | None = None) -> Path:
    """Return the sibling backup directory outside the guarded iClip data directory."""
    user_home = (home or Path.home()).expanduser()
    plat = sys.platform if platform_name is None else platform_name
    if plat == "darwin":
        return user_home / "Library" / "Application Support" / BACKUP_BUNDLE_DIR
    return user_home / ".iclip-backups"


def _canon_path(path: Path) -> str:
    return os.path.normcase(os.path.realpath(os.path.expanduser(os.fspath(path))))


def _is_same_or_child(candidate: Path, root: Path) -> bool:
    cand = Path(_canon_path(candidate))
    base = Path(_canon_path(root))
    try:
        cand.relative_to(base)
        return True
    except ValueError:
        return False


def _redact_path_for_manifest(path: Path, *, home: Path | None = None) -> str:
    """Format a path safely for BUILD-MANIFEST.json without leaking personal home directories."""
    user_home = (home or Path.home()).expanduser()
    resolved = Path(os.path.realpath(os.path.expanduser(os.fspath(path))))
    resolved_home = Path(os.path.realpath(os.path.expanduser(os.fspath(user_home))))
    try:
        rel = resolved.relative_to(resolved_home)
        return f"~/{rel.as_posix()}"
    except ValueError:
        pass
    apps_root = Path(os.path.realpath("/Applications"))
    try:
        rel = resolved.relative_to(apps_root)
        return f"/Applications/{rel.as_posix()}"
    except ValueError:
        return path.name


def _copy_app_bundle(src: Path, dst: Path, *, use_ditto: bool = False) -> None:
    if use_ditto and shutil.which("ditto"):
        subprocess.run(["ditto", str(src), str(dst)], check=True)
    else:
        shutil.copytree(src, dst, symlinks=True)


def read_bundle_identifier(app_path: Path) -> str | None:
    """Safely read CFBundleIdentifier from a non-symlink .app bundle Info.plist."""
    if app_path.is_symlink() or not app_path.is_dir():
        return None
    contents_dir = app_path / "Contents"
    plist_path = contents_dir / "Info.plist"
    if contents_dir.is_symlink() or plist_path.is_symlink() or not plist_path.is_file():
        return None
    try:
        data = plistlib.loads(plist_path.read_bytes())
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    bundle_id = data.get("CFBundleIdentifier")
    if not isinstance(bundle_id, str):
        return None
    cleaned = bundle_id.strip()
    return cleaned or None


def verify_app_bundle_identifier(
    app_path: Path,
    *,
    expected_bundle_id: str = BUNDLE_ID,
    role: str = "app bundle",
) -> str:
    """Fail closed unless app_path is a non-symlink bundle matching expected_bundle_id."""
    if app_path.is_symlink():
        raise ValueError(f"Refusing symlink {role}: {app_path}")
    if not app_path.is_dir():
        raise ValueError(f"{role.capitalize()} path is not a bundle directory: {app_path}")
    actual = read_bundle_identifier(app_path)
    if actual != expected_bundle_id:
        raise ValueError(
            f"Refusing {role} with unexpected CFBundleIdentifier: "
            f"expected {expected_bundle_id!r}, got {actual!r}"
        )
    return actual


def _is_foreign_existing_app_bundle(path: Path, *, bundle_id: str) -> bool:
    """Return True when path is an existing .app bundle or symlink not owned by bundle_id."""
    if not path.name.endswith(".app"):
        return False
    if not (path.exists() or path.is_symlink()):
        return False
    return read_bundle_identifier(path) != bundle_id


def find_running_app_pids(
    app_path: Path,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> list[int]:
    """Find PIDs whose exact executable path matches app_path/Contents/MacOS/<APP_NAME>."""
    exec_run = runner or subprocess.run
    expected_exec = _canon_path(app_path / "Contents" / "MacOS" / APP_NAME)
    proc = exec_run(["ps", "-ax", "-o", "pid=,comm="], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return []
    self_pid = os.getpid()
    pids: list[int] = []
    for raw_line in (proc.stdout or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        pid_str, comm = parts
        try:
            pid = int(pid_str)
        except ValueError:
            continue
        if pid <= 1 or pid == self_pid:
            continue
        if _canon_path(Path(comm.strip())) == expected_exec:
            pids.append(pid)
    return sorted(set(pids))


def stop_running_app_bundle(
    app_path: Path,
    *,
    platform_name: str | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    killer: Callable[[int, int], None] | None = None,
    sleeper: Callable[[float], None] | None = None,
    timeout_seconds: float = 3.0,
    poll_interval: float = 0.2,
) -> list[int]:
    """Gracefully stop running processes matching app_path's exact binary path."""
    plat = sys.platform if platform_name is None else platform_name
    if plat != "darwin":
        return []
    pids = find_running_app_pids(app_path, runner=runner)
    if not pids:
        return []
    send_signal = killer or os.kill
    wait = sleeper or time.sleep
    tracked = set(pids)
    for pid in sorted(tracked):
        try:
            send_signal(pid, signal.SIGTERM)
        except ProcessLookupError:
            tracked.discard(pid)
        except PermissionError:
            raise RuntimeError(f"Permission denied stopping running {APP_NAME} process") from None
    if not tracked:
        return pids

    max_polls = max(1, int(round(timeout_seconds / poll_interval))) if poll_interval > 0 else 1
    remaining = sorted(tracked)
    for _ in range(max_polls):
        wait(poll_interval)
        alive = set(find_running_app_pids(app_path, runner=runner))
        remaining = [pid for pid in tracked if pid in alive]
        if not remaining:
            return pids
    for pid in remaining:
        try:
            send_signal(pid, getattr(signal, "SIGKILL", 9))
        except ProcessLookupError:
            pass
        except PermissionError:
            raise RuntimeError(f"Permission denied force-stopping running {APP_NAME} process") from None
    return pids


def archive_existing_app_bundle(
    installed_app: Path,
    *,
    backup_dir: Path,
    timestamp: str | None = None,
    expected_bundle_id: str = BUNDLE_ID,
) -> Path | None:
    """Compress an existing installed .app bundle to a .tar.gz archive without leaving raw .app copies."""
    if installed_app.is_symlink():
        raise ValueError(f"Refusing to archive symlink app bundle: {installed_app}")
    if not installed_app.exists():
        return None
    if not installed_app.is_dir():
        raise ValueError(f"Installed app path is not a bundle directory: {installed_app}")
    verify_app_bundle_identifier(installed_app, expected_bundle_id=expected_bundle_id, role="installed app")
    if _is_same_or_child(backup_dir, installed_app):
        raise ValueError(f"Backup directory cannot reside inside app bundle: {backup_dir}")

    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = timestamp or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    stem = installed_app.stem
    final = backup_dir / f"{stem}-{ts}.tar.gz"
    counter = 1
    while final.exists():
        final = backup_dir / f"{stem}-{ts}-{counter}.tar.gz"
        counter += 1

    tmp_path = backup_dir / f".{final.name}.tmp.{os.getpid()}"
    try:
        if tmp_path.exists() or tmp_path.is_symlink():
            tmp_path.unlink()
        with tarfile.open(tmp_path, "w:gz") as tar:
            # Keep dereference=False so internal framework symlinks stay intact inside the archive.
            tar.add(installed_app, arcname=installed_app.name)
        if os.name == "posix":
            os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, final)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    if not tarfile.is_tarfile(final) or final.stat().st_size <= 0:
        final.unlink(missing_ok=True)
        raise RuntimeError(f"Backup archive verification failed: {final}")
    return final


def parse_lsregister_bundle_paths(dump_text: str, *, bundle_id: str = BUNDLE_ID) -> list[str]:
    """Extract deduplicated registered bundle paths for bundle_id from `lsregister -dump` output."""
    paths: list[str] = []
    seen: set[str] = set()
    for stanza in _LS_STANZA_SPLIT_RE.split(dump_text):
        id_match = _LS_IDENTIFIER_RE.search(stanza)
        if not id_match or id_match.group(1) != bundle_id:
            continue
        path_match = _LS_PATH_RE.search(stanza)
        if not path_match:
            continue
        raw_path = path_match.group(1).strip()
        if raw_path and raw_path not in seen:
            seen.add(raw_path)
            paths.append(raw_path)
    return paths


def cleanup_launch_services_entries(
    installed_app: Path,
    *,
    unregister_paths: Iterable[Path] = (),
    bundle_id: str = BUNDLE_ID,
    home: Path | None = None,
    platform_name: str | None = None,
    lsregister_bin: Path | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    verify_single_entry: bool = True,
) -> dict[str, object]:
    """Unregister stale LaunchServices paths, re-register installed_app, and verify single-entry status."""
    plat = sys.platform if platform_name is None else platform_name
    if plat != "darwin":
        return {
            "skipped": True,
            "reason": f"non-macos:{plat}",
            "bundle_id": bundle_id,
            "installed_app": str(installed_app),
            "unregistered": [],
            "discovered_stale": [],
            "registered": False,
            "verified_single_entry": False,
            "registered_paths": [],
            "stale_paths": [],
        }

    lsreg = lsregister_bin or LSREGISTER_BIN
    if runner is None and not lsreg.is_file():
        return {
            "skipped": True,
            "reason": "lsregister-missing",
            "bundle_id": bundle_id,
            "installed_app": str(installed_app),
            "unregistered": [],
            "discovered_stale": [],
            "registered": False,
            "verified_single_entry": False,
            "registered_paths": [],
            "stale_paths": [],
        }

    exec_run = runner or subprocess.run
    user_home = (home or Path.home()).expanduser()
    installed_canon = _canon_path(installed_app)

    candidates: list[Path] = list(unregister_paths)
    for std_app in (
        user_home / "Applications" / f"{APP_NAME}.app",
        Path("/Applications") / f"{APP_NAME}.app",
    ):
        if _canon_path(std_app) != installed_canon:
            candidates.append(std_app)

    unregistered: list[str] = []
    unregistered_canons: set[str] = set()
    for cand in candidates:
        cand_canon = _canon_path(cand)
        if cand_canon == installed_canon or cand_canon in unregistered_canons:
            continue
        if _is_foreign_existing_app_bundle(cand, bundle_id=bundle_id):
            continue
        exec_run([str(lsreg), "-u", str(cand)], capture_output=True, text=True, check=False)
        unregistered_canons.add(cand_canon)
        unregistered.append(str(cand))

    reg_proc = exec_run([str(lsreg), "-f", str(installed_app)], capture_output=True, text=True, check=False)
    reg_ok = reg_proc.returncode == 0

    discovered_stale: list[str] = []
    registered_paths: list[str] = []
    stale_paths: list[str] = []
    verified_single_entry = False

    if verify_single_entry:
        dump_proc = exec_run([str(lsreg), "-dump"], capture_output=True, text=True, check=False)
        if dump_proc.returncode == 0:
            registered_paths = parse_lsregister_bundle_paths(dump_proc.stdout or "", bundle_id=bundle_id)
            stale_paths = [p for p in registered_paths if _canon_path(Path(p)) != installed_canon]
            if stale_paths:
                for stale in stale_paths:
                    stale_path = Path(stale)
                    if _is_foreign_existing_app_bundle(stale_path, bundle_id=bundle_id):
                        continue
                    discovered_stale.append(stale)
                    stale_canon = _canon_path(stale_path)
                    exec_run([str(lsreg), "-u", stale], capture_output=True, text=True, check=False)
                    if stale_canon not in unregistered_canons:
                        unregistered_canons.add(stale_canon)
                        unregistered.append(stale)
                reg_proc = exec_run(
                    [str(lsreg), "-f", str(installed_app)], capture_output=True, text=True, check=False
                )
                reg_ok = reg_proc.returncode == 0
                dump_proc = exec_run([str(lsreg), "-dump"], capture_output=True, text=True, check=False)
                if dump_proc.returncode == 0:
                    registered_paths = parse_lsregister_bundle_paths(
                        dump_proc.stdout or "", bundle_id=bundle_id
                    )
                    stale_paths = [p for p in registered_paths if _canon_path(Path(p)) != installed_canon]
                else:
                    registered_paths = []
                    stale_paths = []
            verified_single_entry = bool(
                reg_ok
                and dump_proc.returncode == 0
                and not stale_paths
                and any(_canon_path(Path(p)) == installed_canon for p in registered_paths)
            )

    return {
        "skipped": False,
        "reason": "",
        "bundle_id": bundle_id,
        "installed_app": str(installed_app),
        "unregistered": unregistered,
        "discovered_stale": discovered_stale,
        "registered": reg_ok,
        "verified_single_entry": verified_single_entry,
        "registered_paths": registered_paths,
        "stale_paths": stale_paths,
    }


def _is_safe_to_remove(target: Path, protected: list[Path]) -> bool:
    for guard in protected:
        # Never remove a protected path or any of its ancestor directories.
        if _is_same_or_child(guard, target):
            return False
    return True


def _remove_path(target: Path) -> bool:
    if target.is_symlink() or target.is_file():
        target.unlink()
        return True
    if target.is_dir():
        shutil.rmtree(target)
        return True
    return False


def cleanup_build_artifacts(
    *,
    dist_app: Path,
    work_dir: Path | None = None,
    spec_dir: Path | None = None,
    protected_paths: Iterable[Path] = (),
) -> list[str]:
    """Delete dist/iClip.app, companion onedir folder, and temporary build artifacts safely."""
    guards = [ROOT, Path.home(), *protected_paths]
    removed: list[str] = []

    companion_dir = dist_app.parent / APP_NAME
    if (dist_app.exists() or dist_app.is_symlink()) and _is_safe_to_remove(dist_app, guards):
        if _remove_path(dist_app):
            removed.append(str(dist_app))

    if (
        _canon_path(companion_dir) != _canon_path(dist_app)
        and companion_dir.is_dir()
        and not companion_dir.is_symlink()
        and _is_safe_to_remove(companion_dir, guards)
    ):
        if _remove_path(companion_dir):
            removed.append(str(companion_dir))

    if work_dir is not None and (work_dir.exists() or work_dir.is_symlink()):
        if _canon_path(work_dir) != _canon_path(dist_app.parent) and _is_safe_to_remove(work_dir, guards):
            if _remove_path(work_dir):
                removed.append(str(work_dir))

    if spec_dir is not None:
        spec_file = spec_dir / f"{APP_NAME}.spec"
        if (spec_file.exists() or spec_file.is_symlink()) and _is_safe_to_remove(spec_file, guards):
            if _remove_path(spec_file):
                removed.append(str(spec_file))
        if (
            spec_dir.is_dir()
            and not spec_dir.is_symlink()
            and _canon_path(spec_dir) != _canon_path(dist_app.parent)
            and _is_safe_to_remove(spec_dir, guards)
        ):
            is_empty = not any(spec_dir.iterdir())
            if spec_dir.name == "build" or is_empty:
                if _remove_path(spec_dir):
                    removed.append(str(spec_dir))

    return removed


def install_macos_app(
    built_app: Path,
    *,
    install_path: Path | None = None,
    backup_dir: Path | None = None,
    work_dir: Path | None = None,
    spec_dir: Path | None = None,
    keep_dist_app: bool = False,
    extra_unregister_paths: Iterable[Path] = (),
    home: Path | None = None,
    platform_name: str | None = None,
    lsregister_bin: Path | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    killer: Callable[[int, int], None] | None = None,
    sleeper: Callable[[float], None] | None = None,
    verify_signature: bool = True,
    verify_single_entry: bool = True,
    strict_single_entry: bool = True,
) -> dict[str, object]:
    """Run the 4-step macOS single-entry install closure without leaving duplicate .app bundles."""
    plat = sys.platform if platform_name is None else platform_name
    user_home = (home or Path.home()).expanduser()
    target = (install_path or default_install_app_path(home=user_home)).expanduser()
    if plat != "darwin":
        ls_result = cleanup_launch_services_entries(
            target,
            bundle_id=BUNDLE_ID,
            home=user_home,
            platform_name=plat,
            lsregister_bin=lsregister_bin,
            runner=runner,
            verify_single_entry=verify_single_entry,
        )
        return {
            "skipped": True,
            "reason": f"non-macos:{plat}",
            "install_target": str(target),
            "backup_archive": None,
            "codesign_verify_ok": False,
            "kept_dist_app": keep_dist_app,
            "stopped_pids": [],
            "removed_artifacts": [],
            "launch_services": ls_result,
        }

    if built_app.is_symlink() or not built_app.is_dir():
        raise FileNotFoundError(f"Built macOS bundle not found or invalid: {built_app}")
    verify_app_bundle_identifier(built_app, expected_bundle_id=BUNDLE_ID, role="built app")

    if target.exists() or target.is_symlink():
        verify_app_bundle_identifier(target, expected_bundle_id=BUNDLE_ID, role="install target")

    resolved_backup_dir = (
        backup_dir or default_backup_dir(home=user_home, platform_name=plat)
    ).expanduser()
    if _canon_path(target) == _canon_path(built_app):
        raise ValueError(f"Install target must differ from built app path: {target}")
    if _is_same_or_child(resolved_backup_dir, target):
        raise ValueError(f"Backup directory cannot reside inside install target: {resolved_backup_dir}")

    exec_run = runner or subprocess.run
    target.parent.mkdir(parents=True, exist_ok=True)
    nonce = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"
    stage_path = target.parent / f".{target.name}.staging-{nonce}"
    old_stage = target.parent / f".{target.name}.old-{nonce}"
    codesign_ok = False
    stopped_pids: list[int] = []

    try:
        _copy_app_bundle(built_app, stage_path, use_ditto=(runner is None))
        if verify_signature:
            verify_proc = exec_run(
                ["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(stage_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            if verify_proc.returncode != 0:
                raise RuntimeError(
                    f"Staged bundle codesign verification failed (exit {verify_proc.returncode})"
                )
            codesign_ok = True

        if target.exists():
            stopped_pids = stop_running_app_bundle(
                target,
                platform_name=plat,
                runner=exec_run,
                killer=killer,
                sleeper=sleeper,
            )

        # Step 1: Compress existing installed .app into a .tar.gz archive before replacing it.
        backup_archive = archive_existing_app_bundle(
            target,
            backup_dir=resolved_backup_dir,
            expected_bundle_id=BUNDLE_ID,
        )

        moved_old = False
        installed_ok = False
        try:
            if target.exists() or target.is_symlink():
                os.replace(target, old_stage)
                moved_old = True
            os.replace(stage_path, target)
            installed_ok = True
        except Exception:
            if moved_old and old_stage.exists() and not target.exists():
                try:
                    os.replace(old_stage, target)
                except OSError:
                    # Preserve old_stage on disk if rollback also fails so recovery stays possible.
                    pass
            raise
        if installed_ok and moved_old and old_stage.exists():
            shutil.rmtree(old_stage)
    except Exception:
        if stage_path.exists() or stage_path.is_symlink():
            _remove_path(stage_path)
        raise

    # Step 2: Delete dist/iClip.app, companion onedir folder, and temporary build artifacts by default.
    removed_artifacts: list[str] = []
    if not keep_dist_app:
        removed_artifacts = cleanup_build_artifacts(
            dist_app=built_app,
            work_dir=work_dir,
            spec_dir=spec_dir,
            protected_paths=[target, resolved_backup_dir, ROOT, user_home],
        )

    # Steps 3 & 4: Unregister old/non-canonical paths, re-register target, and verify single entry.
    ls_unregister = [
        built_app,
        *(p for p in (work_dir, spec_dir) if p is not None),
        *extra_unregister_paths,
    ]
    ls_result = cleanup_launch_services_entries(
        target,
        unregister_paths=ls_unregister,
        bundle_id=BUNDLE_ID,
        home=user_home,
        platform_name=plat,
        lsregister_bin=lsregister_bin,
        runner=runner,
        verify_single_entry=verify_single_entry,
    )
    if (
        strict_single_entry
        and verify_single_entry
        and not ls_result["skipped"]
        and not ls_result["verified_single_entry"]
    ):
        raise RuntimeError(
            f"LaunchServices single-entry verification failed for {BUNDLE_ID}: "
            f"registered={ls_result['registered_paths']}, stale={ls_result['stale_paths']}"
        )

    return {
        "skipped": False,
        "reason": "",
        "install_target": str(target),
        "backup_archive": str(backup_archive) if backup_archive is not None else None,
        "codesign_verify_ok": codesign_ok,
        "kept_dist_app": keep_dist_app,
        "stopped_pids": stopped_pids,
        "removed_artifacts": removed_artifacts,
        "launch_services": ls_result,
    }


def _sanitize_install_manifest(
    install_result: dict[str, object],
    *,
    home: Path | None = None,
) -> dict[str, object]:
    """Strip local personal paths from install metadata written into BUILD-MANIFEST.json."""
    ls_raw = install_result.get("launch_services")
    ls_info = ls_raw if isinstance(ls_raw, dict) else {}
    backup_raw = install_result.get("backup_archive")
    removed_raw = install_result.get("removed_artifacts")
    removed_list = removed_raw if isinstance(removed_raw, list) else []
    stopped_raw = install_result.get("stopped_pids")
    stopped_list = stopped_raw if isinstance(stopped_raw, list) else []
    target_raw = install_result.get("install_target")
    return {
        "skipped": bool(install_result.get("skipped")),
        "reason": str(install_result.get("reason") or ""),
        "install_target": _redact_path_for_manifest(Path(str(target_raw)), home=home) if target_raw else "",
        "backup_archive_name": Path(str(backup_raw)).name if backup_raw else "",
        "codesign_verify_ok": bool(install_result.get("codesign_verify_ok")),
        "kept_dist_app": bool(install_result.get("kept_dist_app")),
        "stopped_process_count": len(stopped_list),
        "dist_app_removed": not bool(install_result.get("kept_dist_app")) and len(removed_list) > 0,
        "removed_artifact_count": len(removed_list),
        "launch_services": {
            "skipped": bool(ls_info.get("skipped")),
            "reason": str(ls_info.get("reason") or ""),
            "registered": bool(ls_info.get("registered")),
            "verified_single_entry": bool(ls_info.get("verified_single_entry")),
            "unregistered_count": len(ls_info.get("unregistered") or []),
            "discovered_stale_count": len(ls_info.get("discovered_stale") or []),
            "registered_count": len(ls_info.get("registered_paths") or []),
            "stale_count": len(ls_info.get("stale_paths") or []),
        },
    }


def git_short_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short=10", "HEAD"],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return out
    except Exception:
        return "dev"


def build_args(
    *,
    dist_dir: Path | None = None,
    work_dir: Path | None = None,
    spec_dir: Path | None = None,
) -> list[str]:
    options = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        APP_NAME,
        "--specpath",
        str(spec_dir or (ROOT / "build")),
        "--workpath",
        str(work_dir or (ROOT / "build" / "pyinstaller")),
        "--distpath",
        str(dist_dir or (ROOT / "dist")),
        "--paths",
        str(ROOT),
        "--collect-data",
        "favbrain",
        "--collect-submodules",
        "favbrain",
        "--hidden-import",
        "favbrain._mac_verify",
    ]
    check_index()
    for name in DOC_FILES:
        resource = ROOT / "docs" / name
        options += ["--add-data", f"{resource}{os.pathsep}docs"]
    if sys.platform == "darwin":
        options += ["--osx-bundle-identifier", BUNDLE_ID]
        if ICON_PATH.is_file():
            options += ["--icon", str(ICON_PATH)]
    return [*options, str(ROOT / "favbrain" / "mac_window.py")]


MACHO_MAGICS = (
    b"\xcf\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xce",
    b"\xca\xfe\xba\xbe",
    b"\xbe\xba\xfe\xca",
)
_MINOS_RE = re.compile(r"\bminos\s+(\d+(?:\.\d+)+)")
_VERSION_MIN_RE = re.compile(r"LC_VERSION_MIN_MACOSX[\s\S]{0,120}?\bversion\s+(\d+(?:\.\d+)+)")


def _version_tuple(raw: str) -> tuple[int, ...]:
    parts = [int(p) for p in raw.split(".") if p.isdigit()]
    return tuple(parts) if parts else (0,)


def _format_min_version(ver: tuple[int, ...]) -> str:
    if len(ver) == 1:
        return f"{ver[0]}.0"
    return ".".join(str(p) for p in ver[:2])


def detect_min_macos_version(app_path: Path, *, fallback: str = "15.0") -> tuple[str, int]:
    """Inspect bundled Mach-O binaries with otool -l so LSMinimumSystemVersion matches real dependencies."""
    if sys.platform != "darwin" or not shutil.which("otool"):
        return fallback, 0
    highest: tuple[int, ...] = (0,)
    checked = 0
    for path in app_path.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            with path.open("rb") as handle:
                magic = handle.read(4)
        except OSError:
            continue
        if magic not in MACHO_MAGICS:
            continue
        checked += 1
        proc = subprocess.run(
            ["otool", "-l", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            continue
        for match in (*_MINOS_RE.finditer(proc.stdout), *_VERSION_MIN_RE.finditer(proc.stdout)):
            cand = _version_tuple(match.group(1))
            if cand > highest:
                highest = cand
    if highest == (0,):
        return fallback, checked
    return _format_min_version(highest), checked


def stamp_info_plist(
    app_path: Path,
    *,
    version: str,
    commit: str,
    min_macos_version: str,
) -> dict[str, object]:
    plist_path = app_path / "Contents" / "Info.plist"
    data = plistlib.loads(plist_path.read_bytes())
    data["CFBundleName"] = APP_NAME
    data["CFBundleDisplayName"] = APP_NAME
    data["CFBundleIdentifier"] = BUNDLE_ID
    data["CFBundleShortVersionString"] = version
    data["CFBundleVersion"] = f"{version}+{commit}" if commit else version
    data["IClipBuildCommit"] = commit
    data["NSHumanReadableCopyright"] = f"{BRAND_FULL} · MIT License"
    data["NSDocumentsFolderUsageDescription"] = DOCUMENTS_FOLDER_USAGE_DESCRIPTION
    data["LSMinimumSystemVersion"] = min_macos_version
    data["NSHighResolutionCapable"] = True
    plist_path.write_bytes(plistlib.dumps(data, fmt=plistlib.FMT_XML))
    return data


def sign_and_verify_macos(
    app_path: Path,
    *,
    config: CodesignConfig | None = None,
    env: Mapping[str, str] | None = None,
    config_path: Path | None = None,
    home: Path | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, object]:
    """Sign app bundle with optional local certificate (no --options runtime) or ad-hoc fallback.

    Unlocks keychains via `security -i` stdin with check=False so passwords never appear in argv
    or CalledProcessError, and returns sanitized allowlisted metadata free of local paths,
    passwords, identities, or raw certificate SHA-1 fingerprints.
    """
    cfg = config or resolve_codesign_config(env=env, config_path=config_path, home=home)
    exec_run = runner or subprocess.run

    if cfg.sign_target == "-":
        sign_cmd = ["codesign", "--force", "--deep", "--sign", "-", str(app_path)]
    else:
        if cfg.keychain_password:
            try:
                unlock_script = _build_security_unlock_stdin(cfg.keychain_password, cfg.keychain)
            except ValueError as exc:
                raise RuntimeError(str(exc)) from None
            unlock = exec_run(
                ["security", "-i"],
                input=unlock_script,
                capture_output=True,
                text=True,
                check=False,
            )
            if unlock.returncode != 0:
                raise RuntimeError(f"Failed to unlock macOS codesign keychain (exit {unlock.returncode})")
        sign_cmd = ["codesign"]
        if cfg.keychain is not None:
            sign_cmd += ["--keychain", str(cfg.keychain)]
        # Omit --options runtime intentionally to avoid crashing PyInstaller-bundled Python .so modules.
        sign_cmd += ["--force", "--deep", "--sign", cfg.sign_target, str(app_path)]

    sign_proc = exec_run(sign_cmd, capture_output=True, text=True, check=False)
    if sign_proc.returncode != 0:
        raise RuntimeError(f"macOS codesign failed in {cfg.signing_mode} mode (exit {sign_proc.returncode})")

    verify = exec_run(
        ["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if verify.returncode != 0:
        raise RuntimeError(f"macOS codesign verification failed (exit {verify.returncode})")

    spctl = exec_run(
        ["spctl", "--assess", "--type", "execute", "--verbose=4", str(app_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    app_binary = app_path / "Contents" / "MacOS" / APP_NAME
    return _sanitize_signing_manifest(
        {
            "signing_mode": cfg.signing_mode,
            "config_source": cfg.source,
            "uses_custom_keychain": bool(cfg.keychain is not None and cfg.sign_target != "-"),
            "notarized": False,
            "codesign_verify_ok": verify.returncode == 0,
            "spctl_exit_code": spctl.returncode,
            "binary_arch": platform.machine(),
            "app_binary_sha256": sha256_file(app_binary) if app_binary.is_file() else "",
        }
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_app(
    output_dir: Path | None = None,
    *,
    make_zip: bool = True,
    install: bool = False,
    install_path: Path | None = None,
    backup_dir: Path | None = None,
    keep_dist_app: bool = False,
    home: Path | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    codesign_env: Mapping[str, str] | None = None,
    codesign_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    work_dir: Path | None = None,
    spec_dir: Path | None = None,
) -> dict[str, object]:
    dist_dir = (output_dir or (ROOT / "dist")).expanduser().resolve()
    resolved_work_dir = work_dir or (ROOT / "build" / "pyinstaller")
    resolved_spec_dir = spec_dir or (ROOT / "build")
    dist_dir.mkdir(parents=True, exist_ok=True)

    commit = git_short_commit()
    subprocess.run(
        build_args(dist_dir=dist_dir, work_dir=resolved_work_dir, spec_dir=resolved_spec_dir),
        cwd=ROOT,
        check=True,
    )

    manifest: dict[str, object] = {
        "app_name": APP_NAME,
        "brand_full": BRAND_FULL,
        "bundle_id": BUNDLE_ID,
        "version": __version__,
        "build_commit": commit,
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "host_arch": platform.machine(),
        "python_version": platform.python_version(),
    }

    if sys.platform == "darwin":
        app_path = dist_dir / f"{APP_NAME}.app"
        if not app_path.is_dir():
            raise FileNotFoundError(f"Expected macOS bundle not found: {app_path}")
        resources = app_path / "Contents" / "Resources"
        verify_resources(resources / "docs", web_dir=resources / "favbrain" / "web")
        min_macos, macho_count = detect_min_macos_version(app_path)
        stamp_info_plist(app_path, version=__version__, commit=commit, min_macos_version=min_macos)
        signing_kwargs: dict[str, object] = {"home": home}
        if codesign_env is not None:
            signing_kwargs["env"] = codesign_env
        if codesign_runner is not None:
            signing_kwargs["runner"] = codesign_runner
        signing = _sanitize_signing_manifest(sign_and_verify_macos(app_path, **signing_kwargs))
        manifest["app_bundle"] = app_path.name
        manifest["min_macos_version"] = min_macos
        manifest["macho_checked_count"] = macho_count
        manifest["signing"] = signing

        if make_zip:
            zip_name = f"{APP_NAME}-macOS-{platform.machine()}-{__version__}.zip"
            zip_path = dist_dir / zip_name
            if zip_path.exists():
                zip_path.unlink()
            # Use macOS ditto to preserve symlinks, extended attributes, and code signatures cleanly.
            if shutil.which("ditto"):
                subprocess.run(
                    ["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(app_path), str(zip_path)],
                    check=True,
                )
            else:
                shutil.make_archive(str(zip_path.with_suffix("")), "zip", dist_dir, app_path.name)
            manifest["zip_file"] = zip_name
            manifest["zip_bytes"] = zip_path.stat().st_size
            manifest["zip_sha256"] = sha256_file(zip_path)

        if install:
            install_result = install_macos_app(
                app_path,
                install_path=install_path,
                backup_dir=backup_dir,
                work_dir=resolved_work_dir,
                spec_dir=resolved_spec_dir,
                keep_dist_app=keep_dist_app,
                home=home,
                runner=runner,
            )
            manifest["install"] = _sanitize_install_manifest(install_result, home=home)

    manifest["manifest_file"] = "BUILD-MANIFEST.json"
    manifest_path = dist_dir / "BUILD-MANIFEST.json"
    _atomic_write_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Build standalone iClip.app (iClip by Isaac)")
    parser.add_argument("--output-dir", default=None, help="Output directory (default: ./dist)")
    parser.add_argument("--no-zip", action="store_true", help="Skip creating distributable .zip archive")
    parser.add_argument(
        "--install",
        action="store_true",
        help="Install built app to canonical macOS path with backup, dist cleanup, and LaunchServices pruning",
    )
    parser.add_argument(
        "--install-only",
        action="store_true",
        help="Skip PyInstaller build and run the 4-step install/cleanup closure on <output-dir>/iClip.app",
    )
    parser.add_argument(
        "--install-path",
        default=None,
        help="Target .app install path (default: ~/Applications/iClip.app; implies --install unless --install-only)",
    )
    parser.add_argument(
        "--backup-dir",
        default=None,
        help="Directory for compressed .tar.gz backups of replaced apps",
    )
    parser.add_argument(
        "--keep-dist-app",
        action="store_true",
        help="Debug flag: keep dist/iClip.app and build/ directories after installing",
    )
    args = parser.parse_args()
    out = Path(args.output_dir) if args.output_dir else None
    install_path = Path(args.install_path) if args.install_path else None
    backup_dir = Path(args.backup_dir) if args.backup_dir else None
    should_install = bool(args.install or install_path is not None)

    if args.install_only:
        dist_dir = (out or (ROOT / "dist")).expanduser().resolve()
        built_app = dist_dir / f"{APP_NAME}.app"
        install_result = install_macos_app(
            built_app,
            install_path=install_path,
            backup_dir=backup_dir,
            work_dir=ROOT / "build" / "pyinstaller",
            spec_dir=ROOT / "build",
            keep_dist_app=args.keep_dist_app,
        )
        print(json.dumps({"install": _sanitize_install_manifest(install_result)}, ensure_ascii=False, indent=2))
        return 0

    manifest = build_app(
        out,
        make_zip=not args.no_zip,
        install=should_install,
        install_path=install_path,
        backup_dir=backup_dir,
        keep_dist_app=args.keep_dist_app,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
