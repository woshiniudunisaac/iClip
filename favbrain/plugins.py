"""Optional plugin extension protocol v1: read-only discovery for non-core creator capabilities.

Domain: Open-Core Extension Points (Plugin Extension Protocol v1)
IO: Scans an external plugins directory (read-only, zero writes) for validated ``plugin.json``
    manifests and optional Markdown prompt templates. Never executes arbitrary code.
Docs: README.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

from favbrain.security import redact_error

PLUGIN_PROTOCOL_VERSION = 1
PLUGINS_BUNDLE_DIR = "io.github.woshiniudunisaac.iclip.plugins"
PLUGIN_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")

CAPABILITY_NAMES: tuple[str, ...] = ("skill_distiller", "viral_teardown", "storyboard")
ALLOWED_CAPABILITIES = frozenset(CAPABILITY_NAMES)
ALLOWED_TABS = frozenset(("skill", "teardown", "deconstruct", "storyboard"))
ALLOWED_PROMPTS = frozenset(("viral_teardown", "storyboard", "skill_distill"))

MAX_PLUGIN_MANIFEST_BYTES = 65536
MAX_PLUGIN_PROMPT_BYTES = 65536
MAX_PLUGIN_COUNT = 64


class PluginSecurityError(RuntimeError):
    """Raised when a plugins directory or manifest violates isolation or safety invariants."""


@dataclass(frozen=True)
class PluginSpec:
    id: str
    name: str
    version: str
    description: str
    directory: Path
    capabilities: tuple[str, ...] = ()
    tabs: tuple[str, ...] = ()
    prompts: tuple[str, ...] = ()
    prompt_files: dict[str, Path] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "capabilities": list(self.capabilities),
            "tabs": list(self.tabs),
            "prompts": list(self.prompts),
            "prompt_keys": sorted(self.prompt_files.keys()),
        }


@dataclass(frozen=True)
class PluginRegistry:
    plugins_dir: Path | None
    plugins_dir_exists: bool
    plugins: tuple[PluginSpec, ...] = ()
    errors: tuple[dict[str, str], ...] = ()
    prompt_defaults: dict[str, str] = field(default_factory=dict)
    prompt_sources: dict[str, str] = field(default_factory=dict)

    @property
    def enabled_capabilities(self) -> dict[str, bool]:
        caps = {name: False for name in CAPABILITY_NAMES}
        for plugin in self.plugins:
            for cap in plugin.capabilities:
                if cap in caps:
                    caps[cap] = True
        return caps

    def has_capability(self, name: str) -> bool:
        return bool(self.enabled_capabilities.get(name, False))

    def to_payload(self) -> dict[str, Any]:
        return {
            "protocol_version": PLUGIN_PROTOCOL_VERSION,
            "plugins_dir": str(self.plugins_dir) if self.plugins_dir is not None else "",
            "plugins_dir_exists": self.plugins_dir_exists,
            "enabled_plugins": [p.to_dict() for p in self.plugins],
            "enabled_capabilities": self.enabled_capabilities,
            "errors": list(self.errors),
        }


def default_plugins_dir(*, home: Path | None = None) -> Path:
    """Return the default external plugins directory outside any app bundle."""
    user_home = (home or Path.home()).expanduser()
    if sys.platform == "darwin":
        return user_home / "Library" / "Application Support" / PLUGINS_BUNDLE_DIR
    return user_home / ".iclip-plugins"


def resolve_plugins_dir(
    explicit_dir: str | Path | None = None,
    *,
    data_dir: Path | None = None,
    home: Path | None = None,
) -> Path | None:
    """Resolve the active plugins directory from explicit arg, env var, data_dir/plugins, or default."""
    if explicit_dir is not None:
        raw = os.fspath(explicit_dir).strip()
        if not raw:
            return None
        return Path(raw).expanduser()

    for key in ("ICLIP_PLUGINS_DIR", "CLIPBRAIN_PLUGINS_DIR"):
        if key in os.environ:
            raw = os.environ.get(key, "").strip()
            if not raw:
                return None
            return Path(raw).expanduser()

    default_dir = default_plugins_dir(home=home)
    if default_dir.exists() and not default_dir.is_symlink():
        return default_dir

    if data_dir is not None:
        local_plugins = Path(data_dir).expanduser() / "plugins"
        if local_plugins.exists() and not local_plugins.is_symlink():
            return local_plugins

    return default_dir


def _is_within(candidate: Path, root: Path) -> bool:
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def _infer_capabilities(
    declared_caps: list[str],
    tabs: list[str],
    prompts: list[str],
) -> tuple[str, ...]:
    enabled: set[str] = set()
    for cap in declared_caps:
        if cap in ALLOWED_CAPABILITIES:
            enabled.add(cap)
    for tab in tabs:
        if tab == "skill":
            enabled.add("skill_distiller")
        elif tab in ("teardown", "deconstruct"):
            enabled.add("viral_teardown")
        elif tab == "storyboard":
            enabled.add("storyboard")
    for pkey in prompts:
        if pkey == "viral_teardown":
            enabled.add("viral_teardown")
        elif pkey == "storyboard":
            enabled.add("storyboard")
        elif pkey == "skill_distill":
            enabled.add("skill_distiller")
    return tuple(name for name in CAPABILITY_NAMES if name in enabled)


def _normalize_string_list(raw: Any, *, field_name: str, allowed: frozenset[str] | None = None) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise PluginSecurityError(f"Field '{field_name}' must be a list of strings")
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            raise PluginSecurityError(f"Field '{field_name}' entries must be strings")
        clean = item.strip().lower()
        if not clean:
            continue
        if allowed is not None and clean not in allowed:
            raise PluginSecurityError(f"Unsupported value {clean!r} in '{field_name}'")
        if clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def _read_plugin_prompt_file(plugin_root: Path, rel_path: str) -> tuple[Path, str]:
    clean_rel = str(rel_path or "").strip()
    if not clean_rel or clean_rel.startswith(("/", "\\")):
        raise PluginSecurityError(f"Invalid prompt file path: {rel_path!r}")
    raw_target = plugin_root / clean_rel
    if raw_target.is_symlink():
        raise PluginSecurityError(f"Prompt file cannot be a symlink: {clean_rel}")
    resolved_root = Path(os.path.realpath(os.fspath(plugin_root)))
    resolved_target = Path(os.path.realpath(os.fspath(raw_target)))
    if not _is_within(resolved_target, resolved_root) or not resolved_target.is_file():
        raise PluginSecurityError(f"Prompt file escapes plugin directory or is missing: {clean_rel}")
    size = resolved_target.stat().st_size
    if size <= 0 or size > MAX_PLUGIN_PROMPT_BYTES:
        raise PluginSecurityError(f"Prompt file size out of range (1..{MAX_PLUGIN_PROMPT_BYTES} bytes): {clean_rel}")
    text = resolved_target.read_text(encoding="utf-8-sig")
    # Strip optional leading HTML comment header used in standalone prompt markdown files.
    text = re.sub(r"^\s*<!--[\s\S]*?-->\s*", "", text, count=1).strip()
    if not text:
        raise PluginSecurityError(f"Prompt file is empty: {clean_rel}")
    return resolved_target, text


def _load_single_plugin(plugin_dir: Path) -> tuple[PluginSpec, dict[str, str]]:
    if plugin_dir.is_symlink():
        raise PluginSecurityError("Plugin directory cannot be a symlink")
    manifest_path = plugin_dir / "plugin.json"
    if manifest_path.is_symlink():
        raise PluginSecurityError("plugin.json cannot be a symlink")
    if not manifest_path.is_file():
        raise PluginSecurityError("Missing plugin.json")
    if manifest_path.stat().st_size > MAX_PLUGIN_MANIFEST_BYTES:
        raise PluginSecurityError(f"plugin.json exceeds {MAX_PLUGIN_MANIFEST_BYTES} byte limit")

    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise PluginSecurityError(f"Invalid JSON in plugin.json: {exc}") from exc
    if not isinstance(raw, dict):
        raise PluginSecurityError("plugin.json must be a JSON object")

    plugin_id = str(raw.get("id") or "").strip().lower()
    if not PLUGIN_ID_RE.fullmatch(plugin_id):
        raise PluginSecurityError(f"Invalid plugin id: {plugin_id!r}")

    name = str(raw.get("name") or plugin_id).strip()[:80]
    version = str(raw.get("version") or "1.0.0").strip()[:32]
    description = str(raw.get("description") or "").strip()[:240]

    if raw.get("enabled") is False:
        raise PluginSecurityError("Plugin explicitly disabled")

    raw_caps = _normalize_string_list(raw.get("capabilities"), field_name="capabilities", allowed=ALLOWED_CAPABILITIES)
    tabs = _normalize_string_list(raw.get("tabs"), field_name="tabs", allowed=ALLOWED_TABS)
    prompts = _normalize_string_list(raw.get("prompts"), field_name="prompts", allowed=ALLOWED_PROMPTS)

    raw_prompt_files = raw.get("prompt_files") or {}
    if not isinstance(raw_prompt_files, dict):
        raise PluginSecurityError("Field 'prompt_files' must be an object mapping prompt key to relative path")

    prompt_files: dict[str, Path] = {}
    prompt_texts: dict[str, str] = {}
    for pkey, rel in raw_prompt_files.items():
        clean_key = str(pkey or "").strip().lower()
        if clean_key not in ALLOWED_PROMPTS:
            raise PluginSecurityError(f"Unsupported prompt key in 'prompt_files': {clean_key!r}")
        if not isinstance(rel, str):
            raise PluginSecurityError(f"Prompt file entry for {clean_key!r} must be a string path")
        resolved_path, text = _read_plugin_prompt_file(plugin_dir, rel)
        prompt_files[clean_key] = resolved_path
        prompt_texts[clean_key] = text

    # Ensure every prompt_file key is also represented in prompts/capabilities.
    all_prompts = list(dict.fromkeys([*prompts, *sorted(prompt_files.keys())]))
    capabilities = _infer_capabilities(raw_caps, tabs, all_prompts)
    if not capabilities:
        raise PluginSecurityError("Plugin declares no recognized capabilities, tabs, or prompts")

    spec = PluginSpec(
        id=plugin_id,
        name=name,
        version=version,
        description=description,
        directory=plugin_dir,
        capabilities=capabilities,
        tabs=tuple(tabs),
        prompts=tuple(all_prompts),
        prompt_files=prompt_files,
    )
    return spec, prompt_texts


def discover_plugins(plugins_dir: Path | None) -> PluginRegistry:
    """Scan a plugins directory safely without creating files or executing plugin code."""
    if plugins_dir is None:
        return PluginRegistry(plugins_dir=None, plugins_dir_exists=False)

    expanded = Path(plugins_dir).expanduser()
    if expanded.is_symlink():
        return PluginRegistry(
            plugins_dir=expanded,
            plugins_dir_exists=False,
            errors=({"id": "*", "error": "Plugins directory cannot be a symlink"},),
        )
    if not expanded.exists():
        return PluginRegistry(plugins_dir=expanded, plugins_dir_exists=False)
    if not expanded.is_dir():
        return PluginRegistry(
            plugins_dir=expanded,
            plugins_dir_exists=False,
            errors=({"id": "*", "error": "Plugins path is not a directory"},),
        )

    plugins: list[PluginSpec] = []
    errors: list[dict[str, str]] = []
    prompt_defaults: dict[str, str] = {}
    prompt_sources: dict[str, str] = {}
    seen_ids: set[str] = set()

    try:
        entries = sorted(expanded.iterdir(), key=lambda p: p.name.lower())
    except OSError as exc:
        return PluginRegistry(
            plugins_dir=expanded,
            plugins_dir_exists=True,
            errors=({"id": "*", "error": redact_error(exc)},),
        )

    for entry in entries:
        if len(plugins) >= MAX_PLUGIN_COUNT:
            break
        if entry.name.startswith("."):
            continue
        if not entry.is_dir() or entry.is_symlink():
            if entry.is_symlink():
                errors.append({"id": entry.name, "error": "Plugin directory cannot be a symlink"})
            continue
        if not (entry / "plugin.json").exists() and not (entry / "plugin.json").is_symlink():
            continue
        try:
            spec, prompt_texts = _load_single_plugin(entry)
        except PluginSecurityError as exc:
            if "explicitly disabled" not in str(exc):
                errors.append({"id": entry.name, "error": redact_error(exc)})
            continue
        except Exception as exc:
            errors.append({"id": entry.name, "error": redact_error(exc)})
            continue
        if spec.id in seen_ids:
            errors.append({"id": spec.id, "error": f"Duplicate plugin id: {spec.id}"})
            continue
        seen_ids.add(spec.id)
        plugins.append(spec)
        for pkey, text in prompt_texts.items():
            if pkey not in prompt_defaults:
                prompt_defaults[pkey] = text
                prompt_sources[pkey] = spec.id

    return PluginRegistry(
        plugins_dir=expanded,
        plugins_dir_exists=True,
        plugins=tuple(plugins),
        errors=tuple(errors),
        prompt_defaults=prompt_defaults,
        prompt_sources=prompt_sources,
    )
