"""Shared Host-First parameters for MCP and the local web workbench.

Domain: Host integration. IO: Validate JSON, then use the existing ingestion and analysis APIs.
Docs: README.md and README.zh-CN.md.
"""

from __future__ import annotations

from typing import Any

from favbrain.ai_engine import normalize_tags, prepare_item_for_host, save_host_analysis
from favbrain.config import validate_limit
from favbrain.ingest import ingest_text, ingest_url
from favbrain.storage import Storage


def boolean(args: dict[str, Any], name: str, default: bool = False) -> bool:
    value = args.get(name, default)
    if not isinstance(value, bool):
        raise ValueError(f"Field '{name}' must be a boolean")
    return value


def _string(args: dict[str, Any], name: str) -> str:
    value = args.get(name, "")
    if not isinstance(value, str):
        raise ValueError(f"Field '{name}' must be a string")
    return value.strip()


def tags_arg(args: dict[str, Any]) -> list[str] | None:
    if "tags" not in args:
        return None
    raw = args["tags"]
    if not isinstance(raw, list) or not all(isinstance(t, str) for t in raw):
        raise ValueError("Field 'tags' must be a list of strings")
    return normalize_tags(raw)


def add_stash(storage: Storage, args: dict[str, Any]) -> dict[str, Any]:
    if args.keys() - {"url", "text", "title", "tags", "no_transcribe"}:
        raise ValueError("Unknown add_stash field")
    url, text = _string(args, "url"), _string(args, "text")
    if bool(url) == bool(text):
        raise ValueError("Provide exactly one of 'url' or 'text'")
    title = _string(args, "title")
    tags = tags_arg(args)
    no_transcribe = boolean(args, "no_transcribe")
    if url:
        result = ingest_url(storage, url, title_override=title, tags=tags, transcribe_audio=not no_transcribe)
        item, created = result["item"], result["created"]
    else:
        item, created = ingest_text(storage, text, title=title, tags=tags)
    return {"item_id": item["id"], "created": created, "title": item["title"], "status": item["status"]}


def prepare(
    storage: Storage,
    item_id: int,
    args: dict[str, Any],
    *,
    plugin_prompt_defaults: dict[str, str] | None = None,
) -> dict[str, Any]:
    return prepare_item_for_host(
        storage, item_id,
        pattern=_string(args, "pattern") or None,
        hydrate=boolean(args, "hydrate", True),
        transcribe=boolean(args, "transcribe", True),
        max_chars=validate_limit(args.get("max_chars"), default=24000, minimum=1000,
                                 maximum=200000, field_name="max_chars"),
        plugin_prompt_defaults=plugin_prompt_defaults,
    )


def save_result(storage: Storage, item_id: int, args: dict[str, Any], *, web: bool = False) -> dict[str, Any]:
    # HTTP can never choose a filesystem target or override another worker's lease.
    if web and any(k in args for k in ("force", "export_dir")):
        raise ValueError("Unsupported web save option")
    return save_host_analysis(
        storage, item_id, _string(args, "content"),
        pattern=_string(args, "pattern") or None,
        summary=_string(args, "summary") or None,
        tags=tags_arg(args),
        fact_check_md=_string(args, "fact_check_md") or None,
        deconstruct_md=_string(args, "deconstruct_md") or None,
        skill_markdown=_string(args, "skill_markdown") or None,
        export_skill=boolean(args, "export_skill", True),
        always_export=web,
        force=boolean(args, "force"),
    )
