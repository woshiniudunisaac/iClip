"""External read-only connector protocol: discovery, manifest validation, and bounded subprocess runner.

Domain: Open-Core Extension Points (External Connector Protocol v1)
IO: Scans an isolated external connectors directory (read-only, zero writes) and runs validated
    read-only connector subprocesses over stdin/stdout JSON with sanitized environment and hard limits.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from typing import Any

from favbrain.security import redact_error

PROTOCOL_VERSION = 1
CONNECTORS_BUNDLE_DIR = "io.github.woshiniudunisaac.iclip.connectors"
ICLIP_LIBRARY_BUNDLE_DIR = "io.github.woshiniudunisaac.iclip"
CONNECTOR_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
PLATFORM_RE = re.compile(r"^[a-z0-9_]{1,24}$")
SETTING_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")

ALLOWED_CAPABILITIES = frozenset(("health", "auth", "list_favorites", "fetch_detail"))
ALLOWED_ACTIONS = frozenset(("health", "status", "auth_start", "auth_poll", "list_favorites", "fetch_detail"))
ALLOWED_INTERPRETERS = frozenset(("", "python3"))
ALLOWED_SETTING_TYPES = frozenset(("integer", "string", "boolean"))
ALLOWED_AUTH_MODES = frozenset(("none", "qr", "external", "cli"))
ALLOWED_ERROR_CODES = frozenset(
    (
        "AUTH_REQUIRED",
        "AUTH_EXPIRED",
        "SCOPE_INSUFFICIENT",
        "CAPTCHA_REQUIRED",
        "RISK_CONTROL",
        "VERIFY_REQUIRED",
        "RATE_LIMITED",
        "QUOTA_EXCEEDED",
        "ACCOUNT_CHANGED",
        "ACCOUNT_UNVERIFIED",
        "CLI_MISSING",
        "OFFLINE",
        "XHS_OFFLINE",
        "TAB_MISMATCH",
        "FAV_UNSUPPORTED",
        "FAV_LIST_MISSING",
        "TOOL_FORBIDDEN",
        "TOOL_MISSING",
        "INVALID_VIDEO_ID",
        "INVALID_ID",
        "MISSING_DETAIL_TOKEN",
        "ID_MISMATCH",
        "DETAIL_EMPTY",
        "SSRF_BLOCKED",
        "HOST_BLOCKED",
        "URL_BLOCKED",
        "TIMEOUT",
        "UNAVAILABLE",
        "INVALID_REQUEST",
        "UNKNOWN_ACTION",
        "CONNECTOR_ERROR",
        "TEMP_FAIL",
        "CANCELLED",
    )
)
DETAIL_TEXT_FIELDS = ("title", "author", "summary", "raw_text", "transcript_md", "url", "cover_url")
LEGACY_LIBRARY_MARKERS = (
    ".favbrain-library",
    ".iclip-library",
    "desktop.sqlite3",
    "desktop_config.json",
    "favbrain.sqlite3",
    "favbrain.db",
    "clipbrain.sqlite3",
)

MAX_MANIFEST_BYTES = 65536
MAX_STDOUT_BYTES = 12 * 1024 * 1024
MAX_STDERR_BYTES = 65536
MAX_QR_BYTES = 1024 * 1024
MAX_ARGS = 16
MAX_ARG_LEN = 256
DEFAULT_TIMEOUT_SEC = 35.0
DATA_ACTION_TIMEOUT_SEC = 90.0
MIN_TIMEOUT_SEC = 1.0
MAX_TIMEOUT_SEC = 120.0

PROTECTED_APP_SUPPORT_PREFIXES = ("com.favbrain.", "favbrain")
PROTECTED_APP_SUPPORT_EXACT = frozenset(("iclip", "com.clipbrain.desktop", ICLIP_LIBRARY_BUNDLE_DIR))


class ConnectorSecurityError(RuntimeError):
    """Raised when a connectors directory or manifest violates isolation or safety invariants."""


class ConnectorExecutionError(RuntimeError):
    """Raised when executing a connector subprocess fails, times out, or returns an invalid reply."""

    def __init__(self, code: str, message: str, *, retryable: bool = True) -> None:
        super().__init__(redact_error(message))
        self.code = code or "connector_error"
        self.message = redact_error(message)
        self.retryable = retryable


@dataclass(frozen=True)
class RateLimitSpec:
    min_interval_sec: float = 1.5
    max_interval_sec: float = 3.0
    action_cooldown_sec: float = 0.0
    daily_quota: int = 200
    max_consecutive_errors: int = 3
    pause_minutes: int = 30
    default_poll_interval_sec: int = 900

    def to_dict(self) -> dict[str, Any]:
        return {
            "min_interval_sec": self.min_interval_sec,
            "max_interval_sec": self.max_interval_sec,
            "action_cooldown_sec": self.action_cooldown_sec,
            "daily_quota": self.daily_quota,
            "max_consecutive_errors": self.max_consecutive_errors,
            "pause_minutes": self.pause_minutes,
            "default_poll_interval_sec": self.default_poll_interval_sec,
        }


@dataclass(frozen=True)
class SettingFieldSpec:
    key: str
    label: str
    type: str
    default: Any = None
    minimum: int | None = None
    maximum: int | None = None
    choices: tuple[str, ...] = ()
    max_length: int | None = None
    multiline: bool = False
    placeholder: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "key": self.key,
            "label": self.label,
            "type": self.type,
            "default": self.default,
        }
        if self.minimum is not None:
            out["min"] = self.minimum
        if self.maximum is not None:
            out["max"] = self.maximum
        if self.choices:
            out["choices"] = list(self.choices)
        if self.max_length is not None:
            out["max_length"] = self.max_length
        if self.multiline:
            out["multiline"] = True
        if self.placeholder:
            out["placeholder"] = self.placeholder
        return out


@dataclass(frozen=True)
class ConnectorSpec:
    id: str
    name: str
    platform: str
    version: str
    description: str
    directory: Path
    entrypoint: Path
    interpreter: str
    args: tuple[str, ...]
    capabilities: frozenset[str]
    auth_mode: str
    requires_consent_ack: bool
    consent_label: str
    rate_limit: RateLimitSpec
    settings_schema: tuple[SettingFieldSpec, ...] = ()
    protocol_version: int = PROTOCOL_VERSION
    read_only: bool = True
    builtin: bool = False
    builtin_module: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "platform": self.platform,
            "version": self.version,
            "description": self.description,
            "capabilities": sorted(self.capabilities),
            "auth_mode": self.auth_mode,
            "requires_consent_ack": self.requires_consent_ack,
            "consent_label": self.consent_label,
            "rate_limit": self.rate_limit.to_dict(),
            "settings_schema": [s.to_dict() for s in self.settings_schema],
            "protocol_version": self.protocol_version,
            "read_only": self.read_only,
            "builtin": self.builtin,
        }


@dataclass
class DiscoveryResult:
    connectors_dir: Path
    connectors: list[ConnectorSpec] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)

    def by_id(self) -> dict[str, ConnectorSpec]:
        return {c.id: c for c in self.connectors}


def default_connectors_dir(*, home: Path | None = None) -> Path:
    """Return the default external connectors directory strictly outside any library data_dir."""
    user_home = (home or Path.home()).expanduser()
    if sys.platform == "darwin":
        return user_home / "Library" / "Application Support" / CONNECTORS_BUNDLE_DIR
    return user_home / ".iclip-connectors"


def resolve_connectors_dir(explicit_dir: str | Path | None = None, *, home: Path | None = None) -> Path:
    """Resolve external connectors directory from explicit arg or env without reading CWD .env."""
    if explicit_dir is not None:
        raw = os.fspath(explicit_dir).strip()
        if not raw:
            raise ConnectorSecurityError("Connectors directory override cannot be blank.")
        return Path(raw).expanduser()
    for key in ("ICLIP_CONNECTORS_DIR", "CLIPBRAIN_CONNECTORS_DIR"):
        if key in os.environ:
            raw = os.environ.get(key, "").strip()
            if not raw:
                raise ConnectorSecurityError(f"Environment variable {key} is set but blank.")
            return Path(raw).expanduser()
    return default_connectors_dir(home=home)


def _realpath(path: Path) -> Path:
    return Path(os.path.realpath(os.fspath(path.expanduser())))


def _is_same_or_child(candidate: Path, root: Path) -> bool:
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def _paths_overlap(a: Path, b: Path) -> bool:
    return _is_same_or_child(a, b) or _is_same_or_child(b, a)


def _check_no_symlink_components(path: Path, *, stop_at: Path | None = None) -> None:
    """Reject symlinked target or ancestor components up to stop_at (or filesystem root)."""
    cur = path
    while True:
        try:
            if cur.is_symlink():
                raise ConnectorSecurityError(f"Connectors path component cannot be a symlink: {cur}")
        except ConnectorSecurityError:
            raise
        except OSError as exc:
            raise ConnectorSecurityError(f"Unable to inspect connectors path component: {exc}") from exc
        if stop_at is not None and os.path.normpath(os.fspath(cur)) == os.path.normpath(os.fspath(stop_at)):
            break
        parent = cur.parent
        if parent == cur:
            break
        cur = parent


def validate_connectors_dir(
    connectors_dir: Path,
    *,
    data_dir: Path | None = None,
    home: Path | None = None,
) -> Path:
    """Fail-closed validation of external connectors dir (read-only; zero mkdir/writes)."""
    expanded = connectors_dir.expanduser()
    try:
        abs_expanded = Path(os.path.abspath(os.fspath(expanded)))
        user_home_raw = (home or Path.home()).expanduser()
        user_home = _realpath(user_home_raw)
        # Check every component under home (or entire path if outside home) without resolving symlinks.
        abs_home = Path(os.path.abspath(os.fspath(user_home_raw)))
        if _is_same_or_child(abs_expanded, abs_home):
            _check_no_symlink_components(abs_expanded, stop_at=abs_home)
        else:
            if expanded.is_symlink():
                raise ConnectorSecurityError(f"Connectors directory cannot be a symlink: {expanded}")
            _check_no_symlink_components(abs_expanded)
        resolved = _realpath(expanded)
    except ConnectorSecurityError:
        raise
    except OSError as exc:
        raise ConnectorSecurityError(f"Unable to inspect connectors directory: {exc}") from exc

    # Reject any .app bundle path (e.g. Applications/FavBrain Mac.app/ext).
    for part in resolved.parts:
        if part.lower().endswith(".app"):
            raise ConnectorSecurityError(
                f"Connectors directory cannot reside inside an application bundle: {resolved}"
            )

    if resolved == user_home:
        raise ConnectorSecurityError(
            f"Connectors directory cannot be the home directory directly: {resolved}"
        )

    if data_dir is not None:
        data_resolved = _realpath(data_dir)
        if _paths_overlap(resolved, data_resolved):
            raise ConnectorSecurityError(
                "Connectors directory must stay outside the library data directory."
            )

    protected_roots = [
        _realpath(user_home / ".favbrain"),
        _realpath(user_home / ".clipbrain"),
        _realpath(user_home / ".iclip"),
        _realpath(user_home / "FavBrain Library"),
        _realpath(user_home / "Library" / "Application Support" / "iClip"),
        _realpath(user_home / "Library" / "Application Support" / "com.clipbrain.desktop"),
        _realpath(user_home / "Library" / "Application Support" / ICLIP_LIBRARY_BUNDLE_DIR),
    ]
    for root in protected_roots:
        if _paths_overlap(resolved, root):
            raise ConnectorSecurityError(
                f"Connectors directory must not overlap protected legacy directory: {resolved}"
            )

    app_support = _realpath(user_home / "Library" / "Application Support")
    if _is_same_or_child(resolved, app_support) and resolved != app_support:
        top_name = resolved.relative_to(app_support).parts[0].lower()
        if top_name in PROTECTED_APP_SUPPORT_EXACT or any(
            top_name.startswith(prefix) for prefix in PROTECTED_APP_SUPPORT_PREFIXES
        ):
            raise ConnectorSecurityError(
                f"Connectors directory must not overlap legacy or library directory: {resolved}"
            )

    # Check target and ancestors up to user_home for legacy/library markers.
    for ancestor in (resolved, *resolved.parents):
        fail_here = ancestor == resolved or _is_same_or_child(ancestor, user_home)
        if not fail_here:
            continue
        if not ancestor.exists():
            continue
        if ancestor != resolved and not ancestor.is_dir():
            raise ConnectorSecurityError(f"Connectors ancestor path is not a directory: {ancestor}")
        for marker in LEGACY_LIBRARY_MARKERS:
            marker_path = ancestor / marker
            try:
                os.lstat(marker_path)
                raise ConnectorSecurityError(
                    f"Connectors directory overlaps an existing library ({marker}): {ancestor}"
                )
            except FileNotFoundError:
                pass
            except NotADirectoryError:
                pass
            except OSError as exc:
                raise ConnectorSecurityError(f"Unable to inspect ancestor path {ancestor}: {exc}") from exc

    if resolved.exists():
        if not resolved.is_dir():
            raise ConnectorSecurityError(f"Connectors path is not a directory: {resolved}")
        try:
            with os.scandir(resolved) as it:
                for entry in it:
                    lower_name = entry.name.lower()
                    if lower_name.endswith((".sqlite", ".sqlite3", ".db")):
                        raise ConnectorSecurityError(
                            f"Connectors directory must not contain database files: {entry.name}"
                        )
        except ConnectorSecurityError:
            raise
        except OSError as exc:
            raise ConnectorSecurityError(f"Unable to inspect connectors directory contents: {exc}") from exc

    return resolved


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _parse_rate_limit(raw: Any) -> RateLimitSpec:
    if raw is None:
        return RateLimitSpec()
    if not isinstance(raw, dict):
        raise ValueError("rate_limit must be an object")

    min_iv = raw.get("min_interval_sec", 1.5)
    max_iv = raw.get("max_interval_sec", max(float(min_iv) if _is_number(min_iv) else 3.0, 3.0))
    cooldown = raw.get("action_cooldown_sec", 0.0)
    daily_quota = raw.get("daily_quota", 200)
    max_errors = raw.get("max_consecutive_errors", 3)
    pause_minutes = raw.get("pause_minutes", 30)
    poll_interval = raw.get("default_poll_interval_sec", 900)

    if not _is_number(min_iv) or not (0.0 <= float(min_iv) <= 60.0):
        raise ValueError("rate_limit.min_interval_sec must be between 0 and 60")
    if not _is_number(max_iv) or not (float(min_iv) <= float(max_iv) <= 120.0):
        raise ValueError("rate_limit.max_interval_sec must be >= min_interval_sec and <= 120")
    if not _is_number(cooldown) or not (0.0 <= float(cooldown) <= 300.0):
        raise ValueError("rate_limit.action_cooldown_sec must be between 0 and 300")
    if type(daily_quota) is not int or not (1 <= daily_quota <= 10000):
        raise ValueError("rate_limit.daily_quota must be an integer between 1 and 10000")
    if type(max_errors) is not int or max_errors < 1:
        raise ValueError("rate_limit.max_consecutive_errors must be a positive integer")
    if type(pause_minutes) is not int or pause_minutes < 30:
        raise ValueError("rate_limit.pause_minutes must be an integer >= 30")
    if type(poll_interval) is not int or poll_interval < 60:
        raise ValueError("rate_limit.default_poll_interval_sec must be an integer >= 60")

    return RateLimitSpec(
        min_interval_sec=float(min_iv),
        max_interval_sec=float(max_iv),
        action_cooldown_sec=float(cooldown),
        daily_quota=daily_quota,
        max_consecutive_errors=min(max_errors, 3),
        pause_minutes=pause_minutes,
        default_poll_interval_sec=poll_interval,
    )


def _parse_settings_schema(raw: Any) -> tuple[SettingFieldSpec, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ValueError("settings_schema must be a list")
    fields: list[SettingFieldSpec] = []
    seen_keys: set[str] = set()
    for entry in raw[:16]:
        if not isinstance(entry, dict):
            raise ValueError("settings_schema items must be objects")
        key = str(entry.get("key") or "").strip()
        if not SETTING_KEY_RE.fullmatch(key) or key in seen_keys:
            raise ValueError(f"Invalid or duplicate setting key: {key!r}")
        seen_keys.add(key)
        ftype = str(entry.get("type") or "").strip()
        if ftype not in ALLOWED_SETTING_TYPES:
            raise ValueError(f"Unsupported setting type for {key!r}: {ftype!r}")
        label = str(entry.get("label") or key).strip()[:80]
        default = entry.get("default")
        minimum = entry.get("min")
        maximum = entry.get("max")
        if minimum is not None and type(minimum) is not int:
            raise ValueError(f"Setting {key!r} min must be an integer")
        if maximum is not None and type(maximum) is not int:
            raise ValueError(f"Setting {key!r} max must be an integer")
        choices_raw = entry.get("choices")
        choices: tuple[str, ...] = ()
        if choices_raw is not None:
            if not isinstance(choices_raw, list) or not all(isinstance(c, str) for c in choices_raw):
                raise ValueError(f"Setting {key!r} choices must be a list of strings")
            choices = tuple(c[:64] for c in choices_raw[:32])
        max_length_raw = entry.get("max_length")
        max_length: int | None = None
        if max_length_raw is not None:
            if type(max_length_raw) is not int or not (1 <= max_length_raw <= 8192):
                raise ValueError(f"Setting {key!r} max_length must be an integer between 1 and 8192")
            max_length = max_length_raw
        multiline = entry.get("multiline") is True
        placeholder = str(entry.get("placeholder") or "").strip()[:160]
        if default is not None:
            if ftype == "integer" and type(default) is not int:
                raise ValueError(f"Setting {key!r} default must be an integer")
            if ftype == "boolean" and type(default) is not bool:
                raise ValueError(f"Setting {key!r} default must be a boolean")
            if ftype == "string" and not isinstance(default, str):
                raise ValueError(f"Setting {key!r} default must be a string")
        fields.append(
            SettingFieldSpec(
                key=key,
                label=label,
                type=ftype,
                default=default,
                minimum=minimum,
                maximum=maximum,
                choices=choices,
                max_length=max_length,
                multiline=multiline,
                placeholder=placeholder,
            )
        )
    return tuple(fields)


def validate_settings_values(spec: ConnectorSpec, raw_settings: dict[str, Any] | None) -> dict[str, Any]:
    """Validate user-supplied connector settings strictly against the manifest settings_schema."""
    schema_map = {f.key: f for f in spec.settings_schema}
    incoming = raw_settings if isinstance(raw_settings, dict) else {}
    unknown = set(incoming) - set(schema_map)
    if unknown:
        raise ValueError(f"Unknown connector setting(s): {', '.join(sorted(unknown))}")

    result: dict[str, Any] = {}
    for field_spec in spec.settings_schema:
        if field_spec.key in incoming:
            value = incoming[field_spec.key]
        elif field_spec.default is not None:
            value = field_spec.default
        else:
            continue

        if field_spec.type == "integer":
            if type(value) is not int:
                raise ValueError(f"Setting {field_spec.key!r} must be an integer")
            if field_spec.minimum is not None and value < field_spec.minimum:
                raise ValueError(f"Setting {field_spec.key!r} must be >= {field_spec.minimum}")
            if field_spec.maximum is not None and value > field_spec.maximum:
                raise ValueError(f"Setting {field_spec.key!r} must be <= {field_spec.maximum}")
        elif field_spec.type == "boolean":
            if type(value) is not bool:
                raise ValueError(f"Setting {field_spec.key!r} must be a boolean")
        elif field_spec.type == "string":
            max_len = field_spec.max_length if field_spec.max_length is not None else 256
            if not isinstance(value, str) or len(value) > max_len or "\x00" in value:
                raise ValueError(f"Setting {field_spec.key!r} must be a clean string (<= {max_len} chars)")
            if field_spec.choices and value not in field_spec.choices:
                raise ValueError(f"Setting {field_spec.key!r} must be one of {list(field_spec.choices)}")
        result[field_spec.key] = value
    return result


def _parse_manifest(subdir: Path) -> ConnectorSpec:
    dir_real = _realpath(subdir)
    manifest_path = subdir / "manifest.json"
    if manifest_path.is_symlink():
        raise ValueError("manifest.json cannot be a symlink")
    if not manifest_path.is_file():
        raise ValueError("manifest.json missing or not a regular file")
    st = os.lstat(manifest_path)
    if st.st_size > MAX_MANIFEST_BYTES:
        raise ValueError(f"manifest.json exceeds {MAX_MANIFEST_BYTES} bytes")

    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("manifest.json must be a JSON object")

    if type(raw.get("protocol_version")) is not int or raw.get("protocol_version") != PROTOCOL_VERSION:
        raise ValueError(f"protocol_version must be integer {PROTOCOL_VERSION}")
    if raw.get("read_only") is not True:
        raise ValueError("read_only must be explicitly true")

    cid = raw.get("id")
    if not isinstance(cid, str) or not CONNECTOR_ID_RE.fullmatch(cid) or cid != subdir.name:
        raise ValueError("id must match directory name and ^[a-z0-9][a-z0-9_-]{0,47}$")

    platform = raw.get("platform")
    if not isinstance(platform, str) or not PLATFORM_RE.fullmatch(platform):
        raise ValueError("platform must match ^[a-z0-9_]{1,24}$")

    caps_raw = raw.get("capabilities")
    if not isinstance(caps_raw, list) or not all(isinstance(c, str) for c in caps_raw):
        raise ValueError("capabilities must be a list of strings")
    caps = frozenset(caps_raw)
    if "health" not in caps or not caps.issubset(ALLOWED_CAPABILITIES):
        raise ValueError("capabilities must include 'health' and contain only allowed values")

    entrypoint_raw = raw.get("entrypoint")
    if not isinstance(entrypoint_raw, str) or not entrypoint_raw.strip():
        raise ValueError("entrypoint must be a non-empty relative path")
    ep_rel = Path(entrypoint_raw)
    if ep_rel.is_absolute() or ".." in ep_rel.parts or "\x00" in entrypoint_raw:
        raise ValueError("entrypoint must be a safe relative path inside the connector directory")

    # Walk every path component under subdir without following symlinks.
    cursor = subdir
    for part in ep_rel.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"entrypoint path component cannot be a symlink: {part}")
    if not cursor.is_file():
        raise ValueError("entrypoint does not exist or is not a regular file")
    ep_real = _realpath(cursor)
    if not _is_same_or_child(ep_real, dir_real):
        raise ValueError("entrypoint escapes connector directory")

    interpreter = str(raw.get("interpreter") if raw.get("interpreter") is not None else "")
    if interpreter not in ALLOWED_INTERPRETERS:
        raise ValueError(f"Unsupported interpreter: {interpreter!r}")
    if interpreter == "" and not os.access(ep_real, os.X_OK):
        raise ValueError("entrypoint must be executable when interpreter is empty")

    args_raw = raw.get("args", [])
    if not isinstance(args_raw, list) or len(args_raw) > MAX_ARGS:
        raise ValueError(f"args must be a list of at most {MAX_ARGS} strings")
    args: list[str] = []
    for item in args_raw:
        if not isinstance(item, str) or len(item) > MAX_ARG_LEN or any(ord(ch) < 32 or ord(ch) == 127 for ch in item):
            raise ValueError("args entries must be clean strings <= 256 chars")
        args.append(item)

    auth_mode = str(raw.get("auth_mode") or ("qr" if "auth" in caps else "none")).strip().lower()
    if auth_mode not in ALLOWED_AUTH_MODES:
        raise ValueError(f"Unsupported auth_mode: {auth_mode!r}")

    name = str(raw.get("name") or cid).strip()[:80]
    version = str(raw.get("version") or "0.0.0").strip()[:32]
    description = str(raw.get("description") or "").strip()[:300]
    requires_consent_ack = raw.get("requires_consent_ack") is True
    consent_label = str(raw.get("consent_label") or "").strip()[:240]
    rate_limit = _parse_rate_limit(raw.get("rate_limit"))
    settings_schema = _parse_settings_schema(raw.get("settings_schema"))

    return ConnectorSpec(
        id=cid,
        name=name,
        platform=platform,
        version=version,
        description=description,
        directory=dir_real,
        entrypoint=ep_real,
        interpreter=interpreter,
        args=tuple(args),
        capabilities=caps,
        auth_mode=auth_mode,
        requires_consent_ack=requires_consent_ack,
        consent_label=consent_label,
        rate_limit=rate_limit,
        settings_schema=settings_schema,
    )


def builtin_connectors_dir() -> Path:
    """Locate built-in connector manifests/scripts cleanly for source and frozen PyInstaller bundles."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "favbrain" / "builtin_connectors"
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parent / "builtin_connectors"


def _build_builtin_spec(cid: str, raw: dict[str, Any], pkg_dir: Path, module_name: str) -> ConnectorSpec:
    platform = str(raw["platform"])
    caps = frozenset(raw["capabilities"])
    ep_path = pkg_dir / str(raw.get("entrypoint") or "connector.py")
    return ConnectorSpec(
        id=cid,
        name=str(raw.get("name") or cid).strip()[:80],
        platform=platform,
        version=str(raw.get("version") or "1.0.0").strip()[:32],
        description=str(raw.get("description") or "").strip()[:300],
        directory=pkg_dir,
        entrypoint=ep_path,
        interpreter=str(raw.get("interpreter") or "python3"),
        args=tuple(str(a) for a in (raw.get("args") or ())),
        capabilities=caps,
        auth_mode=str(raw.get("auth_mode") or "none").strip().lower(),
        requires_consent_ack=raw.get("requires_consent_ack") is True,
        consent_label=str(raw.get("consent_label") or "").strip()[:240],
        rate_limit=_parse_rate_limit(raw.get("rate_limit")),
        settings_schema=_parse_settings_schema(raw.get("settings_schema")),
        protocol_version=int(raw.get("protocol_version") or PROTOCOL_VERSION),
        read_only=True,
        builtin=True,
        builtin_module=module_name,
    )


def discover_builtin_connectors() -> list[ConnectorSpec]:
    """Return validated ConnectorSpec objects for the 6 built-in open-core platform connectors."""
    from favbrain.builtin_connectors import (
        BUILTIN_CONNECTOR_DIRS,
        BUILTIN_CONNECTOR_IDS,
        BUILTIN_CONNECTOR_MANIFESTS,
        BUILTIN_CONNECTOR_MODULES,
    )

    root = builtin_connectors_dir()
    specs: list[ConnectorSpec] = []
    for cid in BUILTIN_CONNECTOR_IDS:
        sub_name = BUILTIN_CONNECTOR_DIRS.get(cid, cid)
        pkg_dir = root / sub_name
        raw = BUILTIN_CONNECTOR_MANIFESTS[cid]
        manifest_path = pkg_dir / "manifest.json"
        if manifest_path.is_file():
            try:
                loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and loaded.get("id") == cid and loaded.get("read_only") is True:
                    raw = loaded
            except (OSError, json.JSONDecodeError):
                pass
        module_name = BUILTIN_CONNECTOR_MODULES.get(cid, "")
        specs.append(_build_builtin_spec(cid, raw, pkg_dir, module_name))
    return specs


def discover_connectors(
    connectors_dir: Path | None = None,
    *,
    data_dir: Path | None = None,
    home: Path | None = None,
    include_builtins: bool | None = None,
) -> DiscoveryResult:
    """Discover built-in and/or external connectors without creating directories or executing plugins.

    When connectors_dir is None, built-in connectors are included automatically.
    When an explicit connectors_dir is passed, include_builtins defaults to False to preserve strict
    isolation semantics; pass include_builtins=True to merge built-ins with external overrides.
    """
    use_builtins = (connectors_dir is None) if include_builtins is None else bool(include_builtins)
    merged: dict[str, ConnectorSpec] = {}
    if use_builtins:
        for bspec in discover_builtin_connectors():
            merged[bspec.id] = bspec

    if connectors_dir is None:
        return DiscoveryResult(
            connectors_dir=builtin_connectors_dir(),
            connectors=list(merged.values()),
            errors=[],
        )

    resolved = validate_connectors_dir(connectors_dir, data_dir=data_dir, home=home)
    result = DiscoveryResult(connectors_dir=resolved)
    if resolved.exists():
        try:
            with os.scandir(resolved) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError as exc:
            result.errors.append({"id": "*", "error": redact_error(f"Cannot read connectors dir: {exc}")})
            result.connectors = list(merged.values())
            return result

        for entry in entries:
            name = entry.name
            if name.startswith("."):
                continue
            entry_path = Path(entry.path)
            try:
                if entry.is_symlink():
                    raise ValueError("Connector directory cannot be a symlink")
                if not entry.is_dir(follow_symlinks=False):
                    continue
                if not CONNECTOR_ID_RE.fullmatch(name):
                    raise ValueError("Connector directory name must match ^[a-z0-9][a-z0-9_-]{0,47}$")
                spec = _parse_manifest(entry_path)
                merged[spec.id] = spec
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                result.errors.append({"id": name[:48], "error": redact_error(exc)})

    result.connectors = [merged[k] for k in sorted(merged)]
    return result


def find_python_interpreter() -> str:
    """Locate a Python 3 interpreter for running python3-based external connectors."""
    if not getattr(sys, "frozen", False):
        return sys.executable
    if os.name == "nt":
        for name in ("python", "python3"):
            found = shutil.which(name)
            if found:
                return found
    for candidate in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    found = shutil.which("python3")
    if found:
        return found
    raise ConnectorExecutionError(
        "python_missing",
        "No local python3 interpreter found to execute this connector.",
        retryable=False,
    )


def validate_qr_data_url(raw_url: str) -> str:
    """Validate and normalize a QR image data URL (PNG/JPEG only, <= 1 MiB)."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise ConnectorExecutionError("invalid_qr", "Connector returned an empty QR image.", retryable=False)
    text = raw_url.strip()
    if "," in text and text.lower().startswith("data:"):
        header, _, b64_part = text.partition(",")
        lower_header = header.lower()
        if "image/png" not in lower_header and "image/jpeg" not in lower_header and "image/jpg" not in lower_header:
            raise ConnectorExecutionError("invalid_qr", "QR image must be PNG or JPEG.", retryable=False)
    elif text.lower().startswith(("http://", "https://", "javascript:", "data:")):
        raise ConnectorExecutionError("invalid_qr", "QR image must be an inline PNG/JPEG data URL.", retryable=False)
    else:
        b64_part = text

    if len(b64_part) > ((MAX_QR_BYTES * 4) // 3) + 16:
        raise ConnectorExecutionError("invalid_qr", "QR image exceeds 1 MiB limit.", retryable=False)
    try:
        raw_bytes = base64.b64decode("".join(b64_part.split()), validate=True)
    except ValueError as exc:
        raise ConnectorExecutionError("invalid_qr", "QR image base64 payload is invalid.", retryable=False) from exc
    if not raw_bytes or len(raw_bytes) > MAX_QR_BYTES:
        raise ConnectorExecutionError("invalid_qr", "QR image size out of bounds.", retryable=False)

    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif raw_bytes.startswith(b"\xff\xd8"):
        mime = "image/jpeg"
    else:
        raise ConnectorExecutionError("invalid_qr", "QR payload is not a valid PNG or JPEG image.", retryable=False)
    clean_b64 = base64.b64encode(raw_bytes).decode("ascii")
    return f"data:{mime};base64,{clean_b64}"


def _build_sanitized_env(spec: ConnectorSpec) -> dict[str, str]:
    """Construct a minimal subprocess env without leaking API keys or workspace secrets."""
    env: dict[str, str] = {}
    keys = ("HOME", "LANG", "LC_ALL", "TMPDIR", "SSL_CERT_FILE")
    if os.name == "nt":
        keys = (
            *keys,
            "SYSTEMROOT",
            "WINDIR",
            "COMSPEC",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "HOMEDRIVE",
            "HOMEPATH",
            "APPDATA",
            "LOCALAPPDATA",
            "PATHEXT",
            "NUMBER_OF_PROCESSORS",
            "PROCESSOR_ARCHITECTURE",
        )
    for key in keys:
        val = os.environ.get(key)
        if val:
            env[key] = val
    base_parts: list[str] = []
    if os.name == "nt":
        base_parts.append(str(Path(sys.executable).parent))
        userprofile = env.get("USERPROFILE")
        if userprofile:
            base_parts.append(str(Path(userprofile) / ".local" / "bin"))
        sysroot = env.get("SYSTEMROOT") or env.get("WINDIR")
        if sysroot:
            base_parts.extend([str(Path(sysroot) / "System32"), sysroot])
    else:
        home_val = env.get("HOME")
        if home_val:
            base_parts.append(str(Path(home_val) / ".local" / "bin"))
        if sys.platform == "darwin":
            base_parts.extend(["/opt/homebrew/bin", "/usr/local/bin"])
        base_parts.extend(["/usr/bin", "/bin"])
    env["PATH"] = os.pathsep.join(base_parts)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["ICLIP_CONNECTOR_ID"] = spec.id
    env["ICLIP_CONNECTOR_DIR"] = str(spec.directory)
    return env


def _read_bounded_stream(stream: Any, limit: int, out_box: dict[str, Any]) -> None:
    chunks: list[bytes] = []
    total = 0
    overflow = False
    try:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            if total + len(chunk) > limit:
                overflow = True
                break
            chunks.append(chunk)
            total += len(chunk)
    except Exception:
        pass
    out_box["data"] = b"".join(chunks)
    out_box["overflow"] = overflow


def _kill_process_tree(proc: subprocess.Popen[bytes]) -> None:
    """Kill the connector process group on POSIX or tree via taskkill on Windows, and reap cleanly."""
    if os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except OSError:
                pass
    else:
        if os.name == "nt":
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=5.0,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        pass


def _close_proc_pipes(proc: subprocess.Popen[bytes]) -> None:
    for stream in (proc.stdin, proc.stdout, proc.stderr):
        if stream is None:
            continue
        try:
            stream.close()
        except OSError:
            pass


_UNSAFE_ERROR_MARKERS = (
    "cookie:",
    "set-cookie:",
    '"cookie"',
    "'cookie'",
    '"set-cookie"',
    "'set-cookie'",
    "authorization:",
    "xsec_token",
    "xsectoken",
)


def _sanitize_error_code(raw_code: Any) -> str:
    candidate = str(raw_code or "").strip().upper()
    return candidate if candidate in ALLOWED_ERROR_CODES else "CONNECTOR_ERROR"


def _sanitize_connector_error_message(code: str, raw_msg: Any, connector_id: str) -> str:
    """Return a bounded, secret-free summary; never echo raw JSON payloads, cookies, or tracebacks."""
    fallback = f"Connector {connector_id} reported {code}."
    if not isinstance(raw_msg, str):
        return fallback
    stripped = raw_msg.strip()
    if not stripped:
        return fallback
    if stripped.startswith(("{", "[")) or "Traceback (" in stripped:
        return fallback
    low = stripped.lower()
    if any(marker in low for marker in _UNSAFE_ERROR_MARKERS):
        return fallback
    cleaned = re.sub(r"\s+", " ", redact_error(stripped)).strip()[:240]
    return cleaned or fallback


def _validate_action_payload(action: str, data: dict[str, Any], connector_id: str) -> None:
    """Enforce strict per-action response schema so empty {} or missing items never look successful."""
    if action in ("health", "status"):
        if type(data.get("available")) is not bool:
            raise ConnectorExecutionError(
                "CONNECTOR_ERROR",
                f"Connector {connector_id} health response missing boolean 'available'.",
            )
    elif action == "auth_start":
        if type(data.get("pending")) is not bool and type(data.get("ready")) is not bool:
            raise ConnectorExecutionError(
                "CONNECTOR_ERROR",
                f"Connector {connector_id} auth_start response missing boolean 'pending'/'ready'.",
            )
    elif action == "auth_poll":
        if type(data.get("ready")) is not bool:
            raise ConnectorExecutionError(
                "CONNECTOR_ERROR",
                f"Connector {connector_id} auth_poll response missing boolean 'ready'.",
            )
    elif action == "list_favorites":
        if "items" not in data or not isinstance(data.get("items"), list):
            raise ConnectorExecutionError(
                "CONNECTOR_ERROR",
                f"Connector {connector_id} list_favorites response missing list 'items'.",
            )
    elif action == "fetch_detail":
        if data.get("unsupported_detail") is True:
            return
        has_valid_field = False
        for key in DETAIL_TEXT_FIELDS:
            if key in data and data[key] is not None:
                if not isinstance(data[key], str):
                    raise ConnectorExecutionError(
                        "CONNECTOR_ERROR",
                        f"Connector {connector_id} fetch_detail field '{key}' must be a string.",
                    )
                if data[key].strip():
                    has_valid_field = True
        if not has_valid_field:
            raise ConnectorExecutionError(
                "DETAIL_EMPTY",
                f"Connector {connector_id} returned no usable detail fields.",
            )


def _run_builtin_in_process(
    spec: ConnectorSpec,
    action: str,
    request_obj: dict[str, Any],
    *,
    timeout: float,
    cancel_event: threading.Event | None,
) -> dict[str, Any]:
    """Run a built-in connector module in-process with bounded timeout/cancel (for frozen bundles)."""
    box: dict[str, Any] = {}

    def _target() -> None:
        try:
            mod = importlib.import_module(spec.builtin_module)
            handler = getattr(mod, "handle_request", None)
            if not callable(handler):
                raise ConnectorExecutionError(
                    "CONNECTOR_ERROR",
                    f"Built-in connector {spec.id} missing handle_request().",
                    retryable=False,
                )
            box["response"] = handler(request_obj)
        except Exception as exc:
            box["error"] = exc

    worker = threading.Thread(target=_target, name=f"iclip-builtin-{spec.id}", daemon=True)
    worker.start()
    deadline = time.monotonic() + timeout
    while worker.is_alive():
        if cancel_event is not None and cancel_event.is_set():
            raise ConnectorExecutionError("CANCELLED", f"Connector {spec.id} cancelled.", retryable=False)
        if time.monotonic() >= deadline:
            raise ConnectorExecutionError("timeout", f"Connector {spec.id} timed out after {timeout:.0f}s.")
        worker.join(timeout=0.05)

    if "error" in box:
        err = box["error"]
        if isinstance(err, ConnectorExecutionError):
            raise err
        raise ConnectorExecutionError("CONNECTOR_ERROR", f"Built-in connector {spec.id} failed: {redact_error(err)}")

    response = box.get("response")
    if not isinstance(response, dict) or type(response.get("ok")) is not bool:
        raise ConnectorExecutionError("CONNECTOR_ERROR", f"Connector {spec.id} returned invalid response.")
    if response["ok"] is False:
        err_obj = response.get("error")
        if isinstance(err_obj, dict):
            code = _sanitize_error_code(err_obj.get("code"))
            msg = _sanitize_connector_error_message(code, err_obj.get("message"), spec.id)
            retryable = bool(err_obj.get("retryable", True))
        else:
            code = "CONNECTOR_ERROR"
            msg = f"Connector {spec.id} returned an error ({code})."
            retryable = True
        raise ConnectorExecutionError(code, msg, retryable=retryable)
    data = response.get("data")
    if not isinstance(data, dict):
        raise ConnectorExecutionError("CONNECTOR_ERROR", f"Connector {spec.id} field 'data' must be an object.")
    _validate_action_payload(action, data, spec.id)
    if "qr_data_url" in data and data["qr_data_url"] is not None:
        data = dict(data)
        data["qr_data_url"] = validate_qr_data_url(str(data["qr_data_url"]))
    return data


def run_connector_action(
    spec: ConnectorSpec,
    action: str,
    params: dict[str, Any] | None = None,
    settings: dict[str, Any] | None = None,
    *,
    timeout: float = DEFAULT_TIMEOUT_SEC,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Execute one read-only action against a validated built-in or external connector.

    Note: read_only is a trusted connector contract enforced by manifest validation and
    protocol allowlists; it does not provide OS-level filesystem sandboxing for untrusted code.
    """
    if action not in ALLOWED_ACTIONS:
        raise ConnectorExecutionError("INVALID_REQUEST", f"Unsupported connector action: {action}", retryable=False)

    safe_settings = validate_settings_values(spec, settings)
    effective_timeout = max(MIN_TIMEOUT_SEC, min(MAX_TIMEOUT_SEC, float(timeout)))
    deadline = time.monotonic() + effective_timeout

    if cancel_event is not None and cancel_event.is_set():
        raise ConnectorExecutionError("CANCELLED", "Connector action cancelled before launch.", retryable=False)

    request_obj = {
        "protocol_version": PROTOCOL_VERSION,
        "action": action,
        "params": params if isinstance(params, dict) else {},
        "settings": safe_settings,
    }

    # In frozen desktop bundles (or when the .py file is archived inside PYZ), dispatch built-ins in-process.
    if spec.builtin and spec.builtin_module and (getattr(sys, "frozen", False) or not spec.entrypoint.is_file()):
        return _run_builtin_in_process(
            spec,
            action,
            request_obj,
            timeout=effective_timeout,
            cancel_event=cancel_event,
        )

    if spec.interpreter == "python3":
        argv = [find_python_interpreter(), "-I", "-B", "-X", "utf8", str(spec.entrypoint), *spec.args]
    else:
        argv = [str(spec.entrypoint), *spec.args]

    payload = json.dumps(request_obj, ensure_ascii=False).encode("utf-8") + b"\n"

    # Re-verify connector entrypoint wasn't swapped with a symlink right before exec.
    if spec.entrypoint.is_symlink() or not spec.entrypoint.is_file():
        raise ConnectorExecutionError("CLI_MISSING", "Connector entrypoint is unavailable.", retryable=False)
    if not _is_same_or_child(_realpath(spec.entrypoint), _realpath(spec.directory)):
        raise ConnectorExecutionError("CONNECTOR_ERROR", "Connector entrypoint escaped its directory.", retryable=False)

    popen_kwargs: dict[str, Any] = {
        "stdin": subprocess.PIPE,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "cwd": str(spec.directory),
        "env": _build_sanitized_env(spec),
        "shell": False,
    }
    if os.name == "posix":
        popen_kwargs["start_new_session"] = True

    try:
        proc = subprocess.Popen(argv, **popen_kwargs)
    except OSError as exc:
        raise ConnectorExecutionError("CLI_MISSING", f"Failed to start connector {spec.id}: {redact_error(exc)}") from exc

    stdout_box: dict[str, Any] = {"data": b"", "overflow": False}
    stderr_box: dict[str, Any] = {"data": b"", "overflow": False}
    t_out = threading.Thread(target=_read_bounded_stream, args=(proc.stdout, MAX_STDOUT_BYTES, stdout_box), daemon=True)
    t_err = threading.Thread(target=_read_bounded_stream, args=(proc.stderr, MAX_STDERR_BYTES, stderr_box), daemon=True)
    t_out.start()
    t_err.start()

    try:
        try:
            if proc.stdin is not None:
                proc.stdin.write(payload)
                proc.stdin.flush()
                proc.stdin.close()
        except OSError:
            pass

        timed_out = False
        cancelled = False
        while proc.poll() is None:
            if stdout_box["overflow"]:
                break
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break
            if time.monotonic() >= deadline:
                timed_out = True
                break
            time.sleep(0.02)

        if cancelled or timed_out or stdout_box["overflow"]:
            _kill_process_tree(proc)
            t_out.join(timeout=1.0)
            t_err.join(timeout=1.0)
            if cancelled:
                raise ConnectorExecutionError("CANCELLED", f"Connector {spec.id} cancelled.", retryable=False)
            if stdout_box["overflow"]:
                raise ConnectorExecutionError("response_too_large", "Connector response exceeded 12 MiB limit.")
            raise ConnectorExecutionError("timeout", f"Connector {spec.id} timed out after {effective_timeout:.0f}s.")

        t_out.join(timeout=2.0)
        t_err.join(timeout=2.0)
    finally:
        if proc.poll() is None:
            _kill_process_tree(proc)
        _close_proc_pipes(proc)
        t_out.join(timeout=1.0)
        t_err.join(timeout=1.0)

    raw_stdout = stdout_box["data"].decode("utf-8", errors="replace").strip()
    if not raw_stdout:
        if proc.returncode != 0:
            raise ConnectorExecutionError(
                "CONNECTOR_ERROR",
                f"Connector {spec.id} exited with code {proc.returncode}.",
            )
        raise ConnectorExecutionError("CONNECTOR_ERROR", f"Connector {spec.id} returned an empty response.")

    try:
        response = json.loads(raw_stdout)
    except json.JSONDecodeError:
        raise ConnectorExecutionError("CONNECTOR_ERROR", f"Connector {spec.id} returned invalid JSON.")

    if not isinstance(response, dict):
        raise ConnectorExecutionError("CONNECTOR_ERROR", f"Connector {spec.id} response must be a JSON object.")

    if type(response.get("ok")) is not bool:
        raise ConnectorExecutionError("CONNECTOR_ERROR", f"Connector {spec.id} response missing boolean 'ok'.")

    if response["ok"] is False:
        err_obj = response.get("error")
        if isinstance(err_obj, dict):
            code = _sanitize_error_code(err_obj.get("code"))
            msg = _sanitize_connector_error_message(code, err_obj.get("message"), spec.id)
            retryable = bool(err_obj.get("retryable", True))
        else:
            code = "CONNECTOR_ERROR"
            msg = f"Connector {spec.id} returned an error ({code})."
            retryable = True
        raise ConnectorExecutionError(code, msg, retryable=retryable)

    if "data" not in response or not isinstance(response.get("data"), dict):
        raise ConnectorExecutionError("CONNECTOR_ERROR", f"Connector {spec.id} field 'data' must be an object.")

    data = response["data"]
    if proc.returncode not in (0, None):
        raise ConnectorExecutionError("CONNECTOR_ERROR", f"Connector {spec.id} exited with code {proc.returncode}.")

    _validate_action_payload(action, data, spec.id)

    if "qr_data_url" in data and data["qr_data_url"] is not None:
        data = dict(data)
        data["qr_data_url"] = validate_qr_data_url(str(data["qr_data_url"]))

    return data
