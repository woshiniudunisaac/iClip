"""Model Context Protocol (MCP) JSON-RPC 2.0 server over stdio (read-only by default, Host-First ready).

Domain: Agent Integration (MCP)
IO: Reads JSON-RPC 2.0 requests from stdin, queries local SQLite Storage (read-only by default;
    --allow-write unlocks add_stash, Host-First save_host_analysis, local hydration/Whisper in prepare_for_host,
    and process_queue), and writes JSON-RPC 2.0 responses to stdout.
Docs: README.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, BinaryIO

from favbrain import __version__, host_bridge
from favbrain.ai_engine import (
    build_host_system_prompt,
    host_prompt_text,
    process_item,
    process_queue,
    resolve_host_pattern_spec,
    summarize_batch_results,
)
from favbrain.config import configure_utf8_stdio, validate_limit, validate_offset
from favbrain.item_chat import mcp_get_item_chat, mcp_list_item_chats
from favbrain.layers import get_library_head, read_item_slice, recall_for_task
from favbrain.patterns import BUILTIN_PATTERNS, list_patterns, validate_pattern_name
from favbrain.plugins import discover_plugins
from favbrain.push_actions import get_action_queue, run_action_item, scan_and_enqueue_library
from favbrain.radar import mcp_get_radar_overview, mcp_search_radar_videos
from favbrain.security import redact_error
from favbrain.storage import SLUG_RE, Storage

MCP_PROTOCOL_VERSION = "2024-11-05"
WRITE_TOOLS = {
    "add_stash",
    "save_host_analysis",
    "process_queue",
    "scan_actionable_items",
    "run_action_item",
}
SKILL_URI_PREFIX = "clipbrain://skills/"
MAX_MESSAGE_BYTES = 8 * 1024 * 1024

TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "get_library_head",
        "description": (
            "LOD 0 doorway snapshot (<=300-char summary): returns global counts, asset processing funnel, "
            "folder & platform distribution, recent 7-day topic clusters, backlog, top 3 engaged clips, and skills "
            "with physically separated {data, meta, hints} envelope."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "recall_for_task",
        "description": (
            "LOD 1 intent-weighted recall: searches FTS5 + CJK + transcripts (or scans full scope when topic is empty) "
            "and ranks compact 2-3 line index cards by goal (research | script | build) with judgment status, asset flags, "
            "match quotes, and physically separated navigation hints. Never dumps full article text or transcripts."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Optional topic or keyword query (empty scans scoped library)", "default": ""},
                "goal": {
                    "type": "string",
                    "enum": ["research", "script", "build"],
                    "description": "Intent weighting mode: research (verified/notes, demotes ads), script (teardown/storyboard/engagement), build (skills/GitHub/engineering)",
                    "default": "research",
                },
                "limit": {"type": "integer", "description": "Max cards per call (default 8, max 50)", "default": 8},
                "offset": {"type": "integer", "description": "Pagination offset (default 0)", "default": 0},
                "platform": {"type": "string", "description": "Optional platform filter"},
                "folder_id": {"type": "integer", "description": "Optional folder ID filter (0 for unfiled)"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "read_item_slice",
        "description": (
            "LOD 2 structure-aware drilldown: default view='outline' returns section headings/timestamps with line ranges, "
            "notes/judgment/teardown summary, transcript metadata, and up to 2 related items. Content views "
            "(structured | transcript | raw | notes) enforce a hard 200-line cap per call with pagination hints."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "integer", "description": "Numeric item ID"},
                "view": {
                    "type": "string",
                    "enum": ["outline", "structured", "transcript", "raw", "notes"],
                    "description": "View to inspect (default: outline)",
                    "default": "outline",
                },
                "line_start": {"type": "integer", "description": "1-indexed start line for slice views (default 1)", "default": 1},
                "line_end": {"type": "integer", "description": "1-indexed inclusive end line (hard cap: 200 lines per call)", "default": 200},
            },
            "required": ["id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_item_chats",
        "description": (
            "Read-only per-item or library-wide chat session listing from Personal Notes AI Chat. "
            "Returns sessions with title, message_count, preview, and timestamps in a physically separated {data, meta, hints} envelope."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {
                    "type": ["integer", "null"],
                    "description": "Optional numeric item ID (omit to list recent chat sessions across the entire library)",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max sessions to return (default 20, max 100)",
                    "default": 20,
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_item_chat",
        "description": (
            "Read-only detail of a specific Personal Notes AI chat session including ordered user/assistant turns "
            "in a physically separated {data, meta, hints} envelope."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "integer", "description": "Numeric chat session ID"},
                "limit": {
                    "type": "integer",
                    "description": "Max recent messages to return (default 40, max 200)",
                    "default": 40,
                },
            },
            "required": ["session_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_radar_overview",
        "description": (
            "Read-only Viral Radar overview: active/pinned creator counts, total & viral video counts, "
            "today's new videos, per-platform breakdown, and recent sync runs in a physically separated "
            "{data, meta, hints} envelope."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "search_radar_videos",
        "description": (
            "Read-only Viral Radar video search: filter tracked creator videos by query, platform, viral_only, "
            "and limit, ordered by weighted_score with joined creator fan counts in a physically separated "
            "{data, meta, hints} envelope."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Optional keyword matching title, desc, author, or hook", "default": ""},
                "platform": {
                    "type": "string",
                    "description": "Optional platform filter: douyin, xiaohongshu, bilibili, x, youtube, wechat, web",
                },
                "viral_only": {"type": "boolean", "description": "Return only viral hits (is_viral=1)", "default": False},
                "days": {
                    "type": "string",
                    "description": "Optional local-calendar time filter: today, yesterday, day_before_yesterday (or 2d_ago), 7d, 30d, all, or positive day count",
                },
                "limit": {"type": "integer", "description": "Max videos to return (default 15, max 50)", "default": 15},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_action_queue",
        "description": (
            "Push Layer ('推') Action Inbox: lists probed Prompt drafts (safe_text, toolless sandbox) "
            "and Skills/risky items awaiting confirmation (requires_confirm, never auto-executed) "
            "in a physically separated {data, meta, hints} envelope."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["active", "all", "handled", "detected", "running", "ready", "needs_confirm", "approved", "dismissed", "failed"],
                    "description": "Queue status filter (default: active)",
                    "default": "active",
                },
                "kind": {
                    "type": "string",
                    "enum": ["prompt", "skill"],
                    "description": "Optional kind filter: prompt or skill",
                },
                "limit": {"type": "integer", "description": "Max action items to return (default 20, max 100)", "default": 20},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "scan_actionable_items",
        "description": (
            "Zero-token deterministic library probe scan for actionable Prompts and Skills. "
            "Skills and any risky/injected prompts are fail-closed into needs_confirm (never auto-executed). "
            "Optional auto_run only runs safe_text prompts in a toolless pure-text sandbox capped by max_auto_runs. "
            "Requires `clipbrain mcp --allow-write`."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Max library items to scan (default 200, max 1000)", "default": 200},
                "auto_run": {"type": "boolean", "description": "Auto-run safe_text prompts in toolless sandbox (default false)", "default": False},
                "max_auto_runs": {"type": "integer", "description": "Circuit breaker cap on auto-runs per scan (default 3, max 20)", "default": 3},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "run_action_item",
        "description": (
            "Run a safe_text Prompt in the toolless pure-text sandbox (optionally tailored with user_context), "
            "or generate a read-only safety usage guide for a Skill/risky item when confirm=true (NEVER executes shell commands). "
            "Requires `clipbrain mcp --allow-write`."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action_id": {"type": "integer", "description": "Numeric action_queue ID"},
                "user_context": {"type": "string", "description": "Optional user background context for tailoring the output", "default": ""},
                "confirm": {"type": "boolean", "description": "Explicit confirmation required for requires_confirm items (read-only guide only)", "default": False},
            },
            "required": ["action_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "add_stash",
        "description": (
            "Provide exactly one public URL (url) or offline note (text). Returns item_id for prepare_for_host. "
            "Requires --allow-write. This makes no LLM calls."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Public HTTP(S) URL"},
                "text": {"type": "string", "description": "Offline note or Markdown"},
                "title": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "no_transcribe": {"type": "boolean", "default": False},
            },
            # Some hosts reject top-level schema combinators. Enforce exclusivity in add_stash.
            "additionalProperties": False,
        },
    },
    {
        "name": "search_stashes",
        "description": "Search locally stashed bookmarks, articles, videos, podcasts, and GitHub repos using SQLite FTS5.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Full-text search query"},
                "platform": {
                    "type": "string",
                    "description": "Optional platform filter: xiaohongshu, douyin, bilibili, podcast, github, web, youtube, x",
                },
                "folder": {"type": "string", "description": "Optional folder slug filter"},
                "limit": {"type": "integer", "description": "Max results (default 15, max 50)", "default": 15},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_stash_detail",
        "description": "Retrieve full structured notes, fact-check audit, breakdown, and archived transcript for a stashed item.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "integer", "description": "Numeric item ID"},
            },
            "required": ["item_id"],
        },
    },
    {
        "name": "list_folders",
        "description": "List all local folders with item counts, unread counts, and distilled skill counts.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_skills",
        "description": "List distilled standalone Agent Skills (SKILL.md) stored locally.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Optional filter keyword"},
            },
        },
    },
    {
        "name": "get_skill_markdown",
        "description": "Fetch the complete standalone SKILL.md content and local export path for a distilled skill by slug.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": "Skill slug (kebab-case)"},
            },
            "required": ["slug"],
        },
    },
    {
        "name": "list_patterns",
        "description": "List all built-in and custom Fabric-style analysis patterns available locally.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "prepare_for_host",
        "description": (
            "Host-First Step 1 (0 external LLM API calls): fetch public URL and run local Whisper transcription "
            "if needed (when --allow-write is enabled), and return source text, metadata, active Pattern system "
            "prompt, and write-back instructions so the current host AI can analyze with zero API keys."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "integer", "description": "Numeric item ID"},
                "pattern": {
                    "type": "string",
                    "description": "Optional pattern name (default, extract_wisdom, viral_teardown, fact_check, skill_distill, or custom)",
                },
                "hydrate": {
                    "type": "boolean",
                    "description": "Fetch unfetched public URL locally before returning (skipped in read-only mode)",
                    "default": True,
                },
                "transcribe": {
                    "type": "boolean",
                    "description": "Run local Whisper transcription if audio_url exists without transcript (skipped in read-only mode)",
                    "default": True,
                },
                "max_chars": {
                    "type": "integer",
                    "description": "Max source text characters to return (default 24000)",
                    "default": 24000,
                },
            },
            "required": ["item_id"],
        },
    },
    {
        "name": "save_host_analysis",
        "description": (
            "Host-First Step 2: atomically save Markdown analysis generated by the current host AI into SQLite "
            "(status=ready, last_error=''), archive note Markdown, and optionally export SKILL.md. "
            "Requires `clipbrain mcp --allow-write`."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "integer", "description": "Numeric item ID"},
                "pattern": {
                    "type": "string",
                    "description": "Pattern name used for the analysis (default: item's stored pattern or 'default')",
                },
                "content": {
                    "type": "string",
                    "description": "Markdown analysis generated by the host AI",
                },
                "summary": {"type": "string", "description": "Optional concise summary override"},
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional tags list (stored in metadata and archived Markdown frontmatter)",
                },
                "fact_check_md": {"type": "string", "description": "Optional separate fact-check Markdown"},
                "deconstruct_md": {"type": "string", "description": "Optional separate structure breakdown Markdown"},
                "skill_markdown": {"type": "string", "description": "Optional standalone SKILL.md generated by the host AI"},
                "export_skill": {
                    "type": "boolean",
                    "description": "Export SKILL.md when applicable (default true)",
                    "default": True,
                },
                "force": {
                    "type": "boolean",
                    "description": "Explicitly override an item currently in 'processing' status (default false)",
                    "default": False,
                },
            },
            "required": ["item_id", "content"],
        },
    },
    {
        "name": "process_queue",
        "description": "Process queued items (or a single item_id) with an optional Pattern and retry_failed option. Requires `clipbrain mcp --allow-write`.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "integer", "description": "Optional specific item ID to analyze"},
                "pattern": {"type": "string", "description": "Optional pattern name (default, extract_wisdom, viral_teardown, fact_check, skill_distill, or custom)"},
                "limit": {"type": "integer", "description": "Max queued items to process (default 10, max 50)", "default": 10},
                "retry_failed": {"type": "boolean", "description": "Also retry failed/partial items", "default": False},
                "provider": {"type": "string", "description": "Optional AI provider override"},
            },
        },
    },
]


class MCPServer:
    """Read-only MCP dispatcher with explicit opt-in for capture, write-back and processing."""

    def __init__(
        self,
        storage: Storage,
        *,
        provider_name: str | None = None,
        plugins_dir: Path | None = None,
    ) -> None:
        self.storage = storage
        self.provider_name = provider_name
        self.plugins_dir = plugins_dir

    def handle_request(self, req: Any) -> dict[str, Any] | None:
        if not isinstance(req, dict):
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request: JSON-RPC payload must be an object"},
            }
        method = req.get("method")
        if not isinstance(method, str) or not method:
            return {
                "jsonrpc": "2.0",
                "id": req.get("id"),
                "error": {"code": -32600, "message": "Invalid Request: missing or non-string 'method'"},
            }
        req_id = req.get("id")
        params = req.get("params") if isinstance(req.get("params"), dict) else {}

        # Notifications have no id and must not receive a response
        if "id" not in req or method.startswith("notifications/"):
            return None

        try:
            if "params" in req and not isinstance(req["params"], dict):
                raise ValueError("params must be an object")
            if method == "initialize":
                result = {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}, "prompts": {}, "resources": {}},
                    "serverInfo": {"name": "ClipBrain", "version": __version__},
                }
                return {"jsonrpc": "2.0", "id": req_id, "result": result}

            if method == "ping":
                return {"jsonrpc": "2.0", "id": req_id, "result": {}}

            if method in ("prompts/list", "prompts/get", "resources/list", "resources/read", "resources/templates/list"):
                return {"jsonrpc": "2.0", "id": req_id, "result": self._read_resource_or_prompt(method, params)}

            if method == "tools/list":
                tools = [t for t in TOOLS_SPEC if not self.storage.read_only or t["name"] not in WRITE_TOOLS]
                return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}

            if method == "tools/call":
                name = str(params.get("name") or "")
                arguments = params.get("arguments", {})
                try:
                    if not isinstance(arguments, dict):
                        raise ValueError("arguments must be an object")
                    if self.storage.read_only and name in WRITE_TOOLS:
                        raise ValueError("Read-only mode. Restart with 'clipbrain mcp --allow-write' for this tool.")
                    if "item_id" in arguments and arguments["item_id"] is not None and (
                        type(arguments["item_id"]) is not int or arguments["item_id"] <= 0
                    ):
                        raise ValueError("Field 'item_id' must be a positive integer")
                    tool_result = self._call_tool(name, arguments)
                except (KeyError, ValueError, PermissionError, RuntimeError, TypeError, OSError, OverflowError) as exc:
                    tool_result = {"isError": True, "content": [{"type": "text", "text": redact_error(exc)}]}
                return {"jsonrpc": "2.0", "id": req_id, "result": tool_result}

            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        except ValueError as exc:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": redact_error(exc)}}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32603, "message": redact_error(exc)},
            }

    def _read_resource_or_prompt(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        # Never interpolate a URI into a filesystem path. The registered SQLite copy is authoritative.
        if method == "resources/templates/list":
            return {"resourceTemplates": []}
        if method == "resources/list":
            offset = validate_offset(params.get("cursor"), field_name="cursor")
            page = self.storage.list_skills(limit=101, offset=offset)
            result = {"resources": [
                {"uri": SKILL_URI_PREFIX + skill["slug"], "name": skill["name"],
                 "description": skill["description"], "mimeType": "text/markdown"}
                for skill in page[:100]
            ]}
            if len(page) > 100:
                result["nextCursor"] = str(offset + 100)
            return result
        if method == "resources/read":
            uri = str(params.get("uri") or "")
            slug = uri.removeprefix(SKILL_URI_PREFIX if uri.startswith(SKILL_URI_PREFIX) else "favbrain://skills/")
            if slug == uri or not SLUG_RE.fullmatch(slug):
                raise ValueError("Invalid skill URI")
            skill = self.storage.get_skill_by_slug(slug)
            if not skill:
                raise ValueError("Skill not found")
            return {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": skill["markdown"]}]}
        if method == "prompts/list":
            return {"prompts": [
                {"name": spec.name, "description": spec.description,
                 "arguments": [{"name": "text", "description": "Source material", "required": False}]}
                for spec in BUILTIN_PATTERNS.values()
            ]}
        raw_name = str(params.get("name") or "")
        args = params.get("arguments", {})
        if not isinstance(args, dict) or not isinstance(args.get("text", ""), str):
            raise ValueError("Specify a valid prompt name and optional text")
        clean_name = validate_pattern_name(raw_name)
        plugin_defaults = discover_plugins(self.plugins_dir).prompt_defaults if self.plugins_dir is not None else None
        spec = resolve_host_pattern_spec(
            self.storage,
            clean_name,
            plugin_prompt_defaults=plugin_defaults,
        )
        prompt = host_prompt_text(
            build_host_system_prompt(
                spec,
                "standard",
                storage=self.storage,
                plugin_prompt_defaults=plugin_defaults,
            ),
            args.get("text", ""),
        )
        return {"description": spec.description, "messages": [
            {"role": "user", "content": {"type": "text", "text": prompt}}
        ]}

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "get_library_head":
            payload = get_library_head(self.storage)
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

        if name == "recall_for_task":
            topic = str(args.get("topic") or "")
            goal = str(args.get("goal") or "research")
            limit = validate_limit(args.get("limit"), default=8, minimum=1, maximum=50)
            offset = validate_offset(args.get("offset"), default=0)
            platform = str(args.get("platform") or "").strip() or None
            folder_id = args.get("folder_id")
            payload = recall_for_task(
                self.storage,
                topic=topic,
                goal=goal,
                limit=limit,
                offset=offset,
                platform=platform,
                folder_id=folder_id,
            )
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

        if name == "read_item_slice":
            raw_id = args.get("id", args.get("item_id"))
            if isinstance(raw_id, bool) or not isinstance(raw_id, int) or raw_id <= 0:
                raise ValueError("Field 'id' must be a positive integer")
            view = str(args.get("view") or "outline")
            line_start = args.get("line_start", 1)
            line_end = args.get("line_end")
            try:
                payload = read_item_slice(
                    self.storage,
                    raw_id,
                    view=view,
                    line_start=line_start,
                    line_end=line_end,
                )
            except LookupError as exc:
                return {"isError": True, "content": [{"type": "text", "text": redact_error(exc)}]}
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

        if name == "list_item_chats":
            raw_item_id = args.get("item_id")
            limit = validate_limit(args.get("limit"), default=20, minimum=1, maximum=100)
            try:
                payload = mcp_list_item_chats(self.storage, item_id=raw_item_id, limit=limit)
            except LookupError as exc:
                return {"isError": True, "content": [{"type": "text", "text": redact_error(exc)}]}
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

        if name == "get_item_chat":
            raw_sid = args.get("session_id")
            if isinstance(raw_sid, bool) or not isinstance(raw_sid, int) or raw_sid <= 0:
                raise ValueError("Field 'session_id' must be a positive integer")
            limit = validate_limit(args.get("limit"), default=40, minimum=1, maximum=200)
            try:
                payload = mcp_get_item_chat(self.storage, raw_sid, limit=limit)
            except LookupError as exc:
                return {"isError": True, "content": [{"type": "text", "text": redact_error(exc)}]}
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

        if name == "get_radar_overview":
            payload = mcp_get_radar_overview(self.storage)
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

        if name == "search_radar_videos":
            query = str(args.get("query") or "")
            platform = str(args.get("platform") or "").strip() or None
            viral_only = host_bridge.boolean(args, "viral_only", False)
            days_raw = args.get("days")
            days = str(days_raw).strip() or None if days_raw is not None else None
            limit = validate_limit(args.get("limit"), default=15, minimum=1, maximum=50)
            payload = mcp_search_radar_videos(
                self.storage,
                query=query,
                platform=platform,
                viral_only=viral_only,
                days=days,
                limit=limit,
            )
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

        if name == "get_action_queue":
            status_f = str(args.get("status") or "active")
            kind_f = str(args.get("kind") or "").strip() or None
            limit = validate_limit(args.get("limit"), default=20, minimum=1, maximum=100)
            payload = get_action_queue(self.storage, status=status_f, kind=kind_f, limit=limit)
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

        if name == "scan_actionable_items":
            limit = validate_limit(args.get("limit"), default=200, minimum=1, maximum=1000)
            auto_run = host_bridge.boolean(args, "auto_run", False)
            max_runs = args.get("max_auto_runs", 3)
            if isinstance(max_runs, bool) or not isinstance(max_runs, int):
                raise ValueError("Field 'max_auto_runs' must be an integer between 0 and 20")
            payload = scan_and_enqueue_library(
                self.storage,
                limit=limit,
                auto_run_safe_prompts=auto_run,
                max_auto_runs=max_runs,
                provider_name=self.provider_name,
            )
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

        if name == "run_action_item":
            raw_aid = args.get("action_id")
            if isinstance(raw_aid, bool) or not isinstance(raw_aid, int) or raw_aid <= 0:
                raise ValueError("Field 'action_id' must be a positive integer")
            user_ctx = str(args.get("user_context") or "")
            confirm_flag = host_bridge.boolean(args, "confirm", False)
            payload = run_action_item(
                self.storage,
                raw_aid,
                user_context=user_ctx,
                force_confirm=confirm_flag,
                provider_name=self.provider_name,
            )
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

        if name == "search_stashes":
            query = str(args.get("query") or "").strip()
            platform = str(args.get("platform") or "").strip() or None
            folder = str(args.get("folder") or "").strip() or None
            try:
                limit = validate_limit(args.get("limit"), default=15, minimum=1, maximum=50)
            except ValueError as exc:
                return {"isError": True, "content": [{"type": "text", "text": redact_error(exc)}]}
            items = self.storage.list_items(
                query=query,
                platform=platform,
                folder_slug=folder,
                limit=limit,
            )
            payload = {"query": query, "count": len(items), "items": items}
            return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

        if name == "get_stash_detail":
            item_id = int(args["item_id"])
            item = self.storage.get_item(item_id, include_transcript=True)
            if not item or item.get("deleted_at"):
                return {
                    "isError": True,
                    "content": [{"type": "text", "text": f"Item {item_id} not found."}],
                }
            skill = self.storage.get_skill_by_item(item_id)
            item["skill"] = skill
            return {"content": [{"type": "text", "text": json.dumps(item, ensure_ascii=False, indent=2)}]}

        if name == "list_folders":
            folders = self.storage.list_folders()
            return {"content": [{"type": "text", "text": json.dumps({"folders": folders}, ensure_ascii=False, indent=2)}]}

        if name == "list_skills":
            q = str(args.get("query") or "").strip() or None
            skills = self.storage.list_skills(query=q)
            compact = [
                {
                    "slug": s["slug"],
                    "name": s["name"],
                    "description": s["description"],
                    "export_path": s["export_path"],
                    "item_id": s["item_id"],
                }
                for s in skills
            ]
            return {"content": [{"type": "text", "text": json.dumps({"skills": compact}, ensure_ascii=False, indent=2)}]}

        if name == "get_skill_markdown":
            slug = str(args.get("slug") or "").strip()
            skill = self.storage.get_skill_by_slug(slug)
            if not skill:
                return {
                    "isError": True,
                    "content": [{"type": "text", "text": f"Skill '{slug}' not found."}],
                }
            return {"content": [{"type": "text", "text": skill["markdown"]}]}

        if name == "list_patterns":
            patterns = [p.to_dict() for p in list_patterns(self.storage.config.patterns_dir)]
            return {"content": [{"type": "text", "text": json.dumps({"patterns": patterns}, ensure_ascii=False, indent=2)}]}

        if name in ("add_stash", "prepare_for_host", "save_host_analysis"):
            if name == "add_stash":
                result = host_bridge.add_stash(self.storage, args)
            else:
                if "item_id" not in args:
                    raise ValueError("Field 'item_id' is required")
                handler = host_bridge.prepare if name == "prepare_for_host" else host_bridge.save_result
                result = handler(self.storage, args["item_id"], args)
            return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}]}

        if name == "process_queue":
            prov = str(args.get("provider") or "").strip() or self.provider_name
            pattern = str(args.get("pattern") or "").strip() or None
            try:
                limit = validate_limit(args.get("limit"), default=10, minimum=1, maximum=50)
                if args.get("item_id") is not None:
                    res = process_item(
                        self.storage,
                        int(args["item_id"]),
                        provider_name=prov,
                        pattern=pattern,
                    )
                    payload = {
                        "item": res["item"],
                        "pattern": res["pattern"],
                        "route": res["route"],
                        "provider": res["provider"],
                        "skill": res.get("skill"),
                        "error": res.get("error"),
                    }
                    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}

                retry_failed = host_bridge.boolean(args, "retry_failed")
                results = process_queue(
                    self.storage,
                    provider_name=prov,
                    limit=limit,
                    retry_failed=retry_failed,
                    pattern=pattern,
                )
                payload = {
                    "summary": summarize_batch_results(results),
                    "queue": self.storage.get_queue_summary()["counts"],
                }
                return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}
            except (KeyError, ValueError) as exc:
                return {
                    "isError": True,
                    "content": [{"type": "text", "text": redact_error(exc)}],
                }

        return {
            "isError": True,
            "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
        }

    def serve_stdio(self, stdin: BinaryIO | None = None, stdout: BinaryIO | None = None) -> None:
        """Serve JSON-RPC 2.0 over stdio (supports newline-delimited JSON and Content-Length framing)."""
        if stdin is None or stdout is None:
            configure_utf8_stdio()
        in_stream = stdin or sys.stdin.buffer
        out_stream = stdout or sys.stdout.buffer

        while True:
            line = in_stream.readline(MAX_MESSAGE_BYTES + 1)
            if not line:
                break
            stripped = line.strip()
            if not stripped:
                continue

            use_content_length = stripped.lower().startswith((b"content-length:", b"content-type:"))
            try:
                if len(line) > MAX_MESSAGE_BYTES:
                    raise ValueError("Message exceeds 8 MiB")
                if use_content_length:
                    # Some clients send Content-Type first. Never accept an unbounded read(-1).
                    length = None
                    header_bytes = 0
                    while line.strip():
                        header_bytes += len(line)
                        if header_bytes > 8192:
                            raise ValueError("Headers exceed 8 KiB")
                        key, _, value = line.partition(b":")
                        if key.strip().lower() == b"content-length":
                            if length is not None or not value.strip().isdigit():
                                raise ValueError("Invalid Content-Length")
                            length = int(value)
                        line = in_stream.readline(8193)
                    if length is None or length > MAX_MESSAGE_BYTES:
                        raise ValueError("Missing or excessive Content-Length")
                    raw_msg = in_stream.read(length)
                else:
                    raw_msg = stripped
                req = json.loads(raw_msg.decode("utf-8-sig"))
            except (ValueError, RecursionError) as exc:
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
                self._write_message(out_stream, err_resp, framed=use_content_length)
                if len(line) > MAX_MESSAGE_BYTES or (use_content_length and not isinstance(exc, json.JSONDecodeError)):
                    break  # Invalid framing cannot be resynchronized safely.
                continue

            resp = self.handle_request(req)
            if resp is not None:
                self._write_message(out_stream, resp, framed=use_content_length)

    @staticmethod
    def _write_message(out_stream: BinaryIO, payload: dict[str, Any], *, framed: bool = False) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if framed:
            header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
            out_stream.write(header + encoded)
        else:
            out_stream.write(encoded + b"\n")
        out_stream.flush()
