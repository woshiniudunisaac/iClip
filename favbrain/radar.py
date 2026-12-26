"""Viral Radar (爆款雷达) creator tracking, viral feed, read-only SQLite import, legacy history migration & MCP layer.

Domain: Viral Radar & Creator Benchmark Intelligence (100% Open-Core)
IO: Reads/writes radar_creators, radar_videos, radar_deconstructions, radar_references, radar_sync_runs in local SQLite
    Storage; optionally reads an external compatible SQLite database in strict read-only URI mode (?mode=ro) and fetches
    public YouTube Atom RSS feeds via SSRF-checked HTTP.
Docs: docs/guide.md, README.md.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import sqlite3
import stat
from statistics import mean, median
import tempfile
import time
from typing import Any, Callable, Mapping
import urllib.parse
import xml.etree.ElementTree as ET

from favbrain.config import AppConfig, normalize_markdown, validate_limit, validate_offset
from favbrain.ingest import canonicalize_url
from favbrain.layers import estimate_tokens
from favbrain.search import (
    compact_search_text,
    escape_sql_like,
    split_search_terms,
)
from favbrain.security import is_safe_http_url, redact_error, safe_fetch_bytes, validate_no_symlink_chain
from favbrain.storage import Storage, slugify, utc_now

VALID_CREATOR_SORTS: frozenset[str] = frozenset({"fans", "delta_1d", "viral", "latest"})
VALID_CREATOR_STATUSES: frozenset[str] = frozenset({"active", "inactive", "all"})
VALID_VIDEO_SORTS: frozenset[str] = frozenset({"score", "ratio", "newest", "likes", "collects"})

PLATFORM_ALIASES: dict[str, str] = {
    "dy": "douyin",
    "douyin": "douyin",
    "抖音": "douyin",
    "xhs": "xiaohongshu",
    "red": "xiaohongshu",
    "xiaohongshu": "xiaohongshu",
    "小红书": "xiaohongshu",
    "bili": "bilibili",
    "b站": "bilibili",
    "哔哩哔哩": "bilibili",
    "bilibili": "bilibili",
    "twitter": "x",
    "x": "x",
    "yt": "youtube",
    "ytb": "youtube",
    "youtube": "youtube",
    "mp": "wechat",
    "weixin": "wechat",
    "wechat": "wechat",
    "wechat_mp": "wechat",
    "wechat-mp": "wechat",
    "gzh": "wechat",
    "公众号": "wechat",
    "微信公众号": "wechat",
    "weibo": "weibo",
    "微博": "weibo",
    "web": "web",
}

_CREATOR_MANUAL_DEFAULT_PROTECTED: frozenset[str] = frozenset(
    {"pinned", "active", "watch_group", "watch_role", "nickname", "bio", "profile_url", "discovery_note"}
)
_YT_CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{20,26}$")
_YT_CHANNEL_URL_RE = re.compile(r"/channel/(UC[A-Za-z0-9_-]{20,26})(?:[/?#]|$)")
_XML_DANGEROUS_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_URL_ID_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"/video/(\d+)"),
    re.compile(r"[?&]modal_id=(\d+)"),
    re.compile(r"/note/(\d+)"),
    re.compile(r"/explore/([0-9a-fA-F]{24})"),
    re.compile(r"/discovery/item/([0-9a-fA-F]{24})"),
    re.compile(r"\b(BV[0-9A-Za-z]{10})\b"),
    re.compile(r"[?&]v=([A-Za-z0-9_-]{11})"),
    re.compile(r"/shorts/([A-Za-z0-9_-]{11})"),
    re.compile(r"youtu\.be/([A-Za-z0-9_-]{11})"),
    re.compile(r"/status/(\d+)"),
    re.compile(r"mp\.weixin\.qq\.com/s/([A-Za-z0-9_-]{8,})"),
)


def normalize_radar_platform(raw: str | None) -> str:
    clean = str(raw or "").strip().lower()
    if not clean:
        return "web"
    return PLATFORM_ALIASES.get(clean, clean)


def canonicalize_radar_key(raw_key: str | None, platform: str | None = None) -> tuple[str, list[str]]:
    """Normalize legacy platform prefixes in creator_key/video_key (e.g., wechat_mp:X -> wechat:X).

    Returns (canonical_key, aliases_list) where aliases_list retains the raw key if it differed.
    """
    text = str(raw_key or "").strip()
    if not text:
        return "", []
    aliases: list[str] = []
    if ":" in text:
        prefix, tail = text.split(":", 1)
        norm_prefix = normalize_radar_platform(prefix)
        # Keep non-platform prefixes untouched if prefix was not a known alias
        if prefix.strip().lower() in PLATFORM_ALIASES:
            canon = f"{norm_prefix}:{tail.strip()}"
            if canon != text:
                aliases.append(text)
            return canon, aliases
    if platform:
        norm_plat = normalize_radar_platform(platform)
        if ":" not in text:
            return f"{norm_plat}:{text}", []
    return text, aliases


def _parse_str_list_json(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    text = str(raw or "").strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()]
    except ValueError:
        pass
    return []


def _merge_str_lists(*lists: list[str]) -> str:
    merged: list[str] = []
    seen: set[str] = set()
    for seq in lists:
        for item in seq:
            clean = str(item or "").strip()
            if clean and clean not in seen:
                seen.add(clean)
                merged.append(clean)
    return json.dumps(merged, ensure_ascii=False)


def _safe_int(value: Any, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    try:
        val = float(value)
    except (ValueError, TypeError, OverflowError):
        return default
    if not math.isfinite(val):
        return default
    return int(val)


def _safe_optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        val = float(text)
    except (ValueError, TypeError, OverflowError):
        return None
    if not math.isfinite(val):
        return None
    return int(val)


def _safe_float(value: Any, default: float = 0.0) -> float:
    if value is None or isinstance(value, bool):
        return default
    try:
        val = float(value)
    except (ValueError, TypeError, OverflowError):
        return default
    if not math.isfinite(val):
        return default
    return val


def _safe_bool_int(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, int):
        return 1 if value != 0 else 0
    if isinstance(value, float):
        if not math.isfinite(value):
            return default
        return 1 if int(value) != 0 else 0
    clean = str(value).strip().lower()
    if clean in ("1", "true", "yes", "on"):
        return 1
    if clean in ("0", "false", "no", "off", ""):
        return 0
    return default


def _first_positive_or_present_int(raw: Mapping[str, Any], *keys: str) -> int:
    """Return first finite positive integer across alias keys, else first finite non-None value (min 0)."""
    fallback: int | None = None
    for key in keys:
        parsed = _safe_optional_int(raw.get(key))
        if parsed is None:
            continue
        if parsed > 0:
            return parsed
        if fallback is None:
            fallback = max(0, parsed)
    return fallback if fallback is not None else 0


def _escape_sql_like(text: str) -> str:
    """Escape SQL LIKE wildcards and backslash using backslash as ESCAPE character."""
    return escape_sql_like(text, escape_char="\\")


def _build_platform_alias_sql(term: str, col_expr: str) -> tuple[str | None, list[Any]]:
    """Return optional SQL predicate when a search term matches a known platform alias."""
    norm_tok = str(term or "").strip().casefold()
    plat = PLATFORM_ALIASES.get(norm_tok)
    if not plat:
        return None, []
    if plat == "wechat":
        return f"LOWER({col_expr}) IN ('wechat', 'wechat_mp')", []
    return f"LOWER({col_expr}) = ?", [plat]


def _build_radar_creator_query_clause(
    query: str,
    rc_cols: set[str],
    *,
    alias: str = "c",
) -> tuple[str, list[Any]]:
    """Build NFKC multi-term, space-stripped, platform-alias SQL search clause for radar_creators."""
    terms = split_search_terms(query)
    if not terms:
        return "", []
    search_cols = [
        col
        for col in (
            "nickname",
            "handle_token",
            "bio",
            "watch_group",
            "discovery_note",
            "creator_id",
            "creator_key",
            "profile_url",
            "alias_keys_json",
        )
        if col in rc_cols
    ]
    if not search_cols:
        return "", []
    term_clauses: list[str] = []
    params: list[Any] = []
    for tok in terms:
        like = f"%{_escape_sql_like(tok)}%"
        parts = [f"LOWER(COALESCE({alias}.{col}, '')) LIKE ? ESCAPE '\\'" for col in search_cols]
        params.extend([like] * len(search_cols))
        if "nickname" in rc_cols:
            parts.append(f"REPLACE(LOWER(COALESCE({alias}.nickname, '')), ' ', '') LIKE ? ESCAPE '\\'")
            params.append(like)
        if "handle_token" in rc_cols:
            parts.append(f"REPLACE(LOWER(COALESCE({alias}.handle_token, '')), ' ', '') LIKE ? ESCAPE '\\'")
            params.append(like)
        if "platform" in rc_cols:
            plat_sql, plat_params = _build_platform_alias_sql(tok, f"{alias}.platform")
            if plat_sql:
                parts.append(plat_sql)
                params.extend(plat_params)
        term_clauses.append("(" + " OR ".join(parts) + ")")

    combined = "(" + " AND ".join(term_clauses) + ")"
    compact_q = compact_search_text(query)
    if len(terms) > 1 and len(compact_q) >= 2:
        c_like = f"%{_escape_sql_like(compact_q)}%"
        compact_parts: list[str] = []
        if "nickname" in rc_cols:
            compact_parts.append(f"REPLACE(LOWER(COALESCE({alias}.nickname, '')), ' ', '') LIKE ? ESCAPE '\\'")
            params.append(c_like)
        if "handle_token" in rc_cols:
            compact_parts.append(f"REPLACE(LOWER(COALESCE({alias}.handle_token, '')), ' ', '') LIKE ? ESCAPE '\\'")
            params.append(c_like)
        if compact_parts:
            return f"({combined} OR {' OR '.join(compact_parts)})", params
    return combined, params


def _build_radar_video_query_clause(
    query: str,
    rv_cols: set[str],
    rc_cols: set[str],
    *,
    v_alias: str = "v",
    c_alias: str = "c",
) -> tuple[str, list[Any]]:
    """Build NFKC multi-term, space-stripped, platform-alias SQL search clause for radar_videos."""
    terms = split_search_terms(query)
    if not terms:
        return "", []
    field_exprs = [
        f"COALESCE({v_alias}.{col}, '')"
        for col in ("title", "desc", "author_nickname", "hook_formula", "content_type", "user_note")
        if col in rv_cols
    ]
    if "nickname" in rc_cols:
        field_exprs.append(f"COALESCE({c_alias}.nickname, '')")
    if "handle_token" in rc_cols:
        field_exprs.append(f"COALESCE({c_alias}.handle_token, '')")
    if not field_exprs:
        return "", []
    term_clauses: list[str] = []
    params: list[Any] = []
    for tok in terms:
        like = f"%{_escape_sql_like(tok)}%"
        parts = [f"LOWER({expr}) LIKE ? ESCAPE '\\'" for expr in field_exprs]
        params.extend([like] * len(field_exprs))
        if "author_nickname" in rv_cols:
            parts.append(f"REPLACE(LOWER(COALESCE({v_alias}.author_nickname, '')), ' ', '') LIKE ? ESCAPE '\\'")
            params.append(like)
        if "nickname" in rc_cols:
            parts.append(f"REPLACE(LOWER(COALESCE({c_alias}.nickname, '')), ' ', '') LIKE ? ESCAPE '\\'")
            params.append(like)
        if "title" in rv_cols:
            parts.append(f"REPLACE(LOWER(COALESCE({v_alias}.title, '')), ' ', '') LIKE ? ESCAPE '\\'")
            params.append(like)
        if "platform" in rv_cols:
            plat_sql, plat_params = _build_platform_alias_sql(tok, f"{v_alias}.platform")
            if plat_sql:
                parts.append(plat_sql)
                params.extend(plat_params)
        term_clauses.append("(" + " OR ".join(parts) + ")")

    combined = "(" + " AND ".join(term_clauses) + ")"
    compact_q = compact_search_text(query)
    if len(terms) > 1 and len(compact_q) >= 2:
        c_like = f"%{_escape_sql_like(compact_q)}%"
        compact_parts: list[str] = []
        if "author_nickname" in rv_cols:
            compact_parts.append(f"REPLACE(LOWER(COALESCE({v_alias}.author_nickname, '')), ' ', '') LIKE ? ESCAPE '\\'")
            params.append(c_like)
        if "nickname" in rc_cols:
            compact_parts.append(f"REPLACE(LOWER(COALESCE({c_alias}.nickname, '')), ' ', '') LIKE ? ESCAPE '\\'")
            params.append(c_like)
        if "title" in rv_cols:
            compact_parts.append(f"REPLACE(LOWER(COALESCE({v_alias}.title, '')), ' ', '') LIKE ? ESCAPE '\\'")
            params.append(c_like)
        if compact_parts:
            return f"({combined} OR {' OR '.join(compact_parts)})", params
    return combined, params


def _sanitize_url(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text if is_safe_http_url(text) else ""


def _extract_stable_media_id(url: str | None, fallback_id: str | None = None) -> str:
    raw_id = str(fallback_id or "").strip()
    if raw_id:
        return raw_id.split(":")[-1]
    u = str(url or "").strip()
    if not u:
        return ""
    for pat in _URL_ID_PATTERNS:
        m = pat.search(u)
        if m:
            return m.group(1)
    return ""


def _extract_media_id_candidates(
    url: str | None = None,
    fallback_id: str | None = None,
    video_key: str | None = None,
) -> list[str]:
    """Return all normalized stable media ID candidates across URL, explicit ID, and video_key."""
    out: list[str] = []
    seen: set[str] = set()

    def _add(val: str | None) -> None:
        s = str(val or "").strip()
        if not s:
            return
        if ":" in s:
            s = s.split(":")[-1].strip()
        if not s or len(s) < 4:
            return
        if s not in seen:
            seen.add(s)
            out.append(s)
        # Handle legacy prefixes like xhs_<24hex>, dy_<aweme_id>, bili_<bvid>
        for prefix in ("xhs_", "dy_", "bili_", "yt_", "tw_"):
            if s.startswith(prefix) and len(s) > len(prefix) + 3:
                stripped = s[len(prefix):]
                if stripped not in seen:
                    seen.add(stripped)
                    out.append(stripped)

    u = str(url or "").strip()
    if u:
        for pat in _URL_ID_PATTERNS:
            m = pat.search(u)
            if m:
                _add(m.group(1))
    _add(fallback_id)
    if video_key and ":" in str(video_key):
        _add(str(video_key).split(":", 1)[1])
    return out


def _build_active_items_enrichment_index(conn: sqlite3.Connection) -> dict[str, Any]:
    """Build lightweight cross-table index of active Favorites items (including transcripts, teardowns, keyframes)."""
    idx: dict[str, Any] = {"by_id": {}, "by_canon": {}, "by_mid": {}}
    if not _has_table(conn, "items"):
        return idx
    item_cols = _table_columns(conn, "items")
    has_is_fav = "is_favorite" in item_cols
    has_tr_tbl = _has_table(conn, "item_transcripts")
    fav_cond = "AND COALESCE(i.is_favorite, 1) != 0" if has_is_fav else ""
    tr_expr = (
        "EXISTS(SELECT 1 FROM item_transcripts t WHERE t.item_id = i.id AND TRIM(COALESCE(t.content, '')) != '') AS has_tr_row"
        if has_tr_tbl
        else "0 AS has_tr_row"
    )
    struct_expr = "(TRIM(COALESCE(i.structured_md, '')) != '') AS has_structured" if "structured_md" in item_cols else "0 AS has_structured"
    decon_expr = "(TRIM(COALESCE(i.deconstruct_md, '')) != '') AS has_viral_md" if "deconstruct_md" in item_cols else "0 AS has_viral_md"
    raw_expr = "(TRIM(COALESCE(i.raw_text, '')) != '') AS has_raw_text" if "raw_text" in item_cols else "0 AS has_raw_text"
    tpath_expr = "COALESCE(i.transcript_path, '') AS transcript_path" if "transcript_path" in item_cols else "'' AS transcript_path"
    cover_expr = "COALESCE(i.cover_url, '') AS cover_url" if "cover_url" in item_cols else "'' AS cover_url"
    meta_expr = "COALESCE(i.source_meta_json, '{}') AS source_meta_json" if "source_meta_json" in item_cols else "'{}' AS source_meta_json"
    rows = conn.execute(
        f"""
        SELECT
            i.id, i.url, i.canonical_url, i.platform, i.title, i.author,
            {cover_expr}, {tpath_expr}, {meta_expr},
            {struct_expr}, {decon_expr}, {raw_expr}, {tr_expr}
        FROM items i
        WHERE i.deleted_at IS NULL {fav_cond}
        """
    ).fetchall()
    for r in rows:
        rec = dict(r)
        iid = int(rec["id"])
        plat = normalize_radar_platform(rec.get("platform"))
        try:
            meta = json.loads(str(rec.get("source_meta_json") or "{}"))
        except ValueError:
            meta = {}
        if not isinstance(meta, dict):
            meta = {}
        t_status = str(meta.get("transcript_status") or "").strip().lower()
        has_tr_file = bool(str(rec.get("transcript_path") or "").strip())
        has_tr_real = bool(rec.get("has_tr_row") or has_tr_file) and t_status != "caption_only"
        entry = {
            "id": iid,
            "platform": plat,
            "url": str(rec.get("url") or "").strip(),
            "canonical_url": str(rec.get("canonical_url") or "").strip(),
            "cover_url": str(rec.get("cover_url") or "").strip(),
            "has_structured": bool(rec.get("has_structured")),
            "has_viral_md": bool(rec.get("has_viral_md")),
            "has_raw_transcript": bool(has_tr_real or rec.get("has_raw_text")),
            "has_transcript": bool(has_tr_real),
            "has_keyframes": bool(str(meta.get("keyframes_grid") or "").strip()),
        }
        idx["by_id"][iid] = entry
        for u in (entry["canonical_url"], entry["url"]):
            if u:
                idx["by_canon"].setdefault(u, entry)
                if is_safe_http_url(u):
                    cu = canonicalize_url(u)
                    if cu:
                        idx["by_canon"].setdefault(cu, entry)
        cands: list[str] = []
        cands.extend(_extract_media_id_candidates(entry["url"]))
        cands.extend(_extract_media_id_candidates(entry["canonical_url"]))
        for mk in ("work_key", "item_id", "video_id", "aweme_id", "note_id", "bvid", "radar_video_key"):
            mv = str(meta.get(mk) or "").strip()
            if mv:
                cands.extend(_extract_media_id_candidates(fallback_id=mv))
        for mid in dict.fromkeys(cands):
            idx["by_mid"].setdefault(mid, []).append(entry)
    return idx


def _resolve_active_item_for_video(video: dict[str, Any], idx: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve matching active Favorites item by favorite_item_id, canonical URL, or stable media ID."""
    fav_id = video.get("favorite_item_id")
    if fav_id is not None:
        try:
            hit = idx["by_id"].get(int(fav_id))
            if hit is not None:
                return hit
        except (TypeError, ValueError):
            pass
    raw_url = str(video.get("url") or video.get("source_url") or "").strip()
    if raw_url:
        if raw_url in idx["by_canon"]:
            return idx["by_canon"][raw_url]
        if is_safe_http_url(raw_url):
            cu = canonicalize_url(raw_url)
            if cu and cu in idx["by_canon"]:
                return idx["by_canon"][cu]
    v_plat = normalize_radar_platform(video.get("platform"))
    cands = _extract_media_id_candidates(
        raw_url,
        str(video.get("video_id") or video.get("feed_id") or ""),
        str(video.get("video_key") or ""),
    )
    for mid in cands:
        hits = idx["by_mid"].get(mid)
        if not hits:
            continue
        same_plat = next((h for h in hits if h["platform"] == v_plat), None)
        if same_plat is not None:
            return same_plat
        # WeChat/Weibo radar items are clipped with platform='web' in items table
        if v_plat in ("wechat", "weibo"):
            web_hit = next((h for h in hits if h["platform"] == "web"), None)
            if web_hit is not None:
                return web_hit
        if len(mid) >= 10:
            return hits[0]
    return None


def _build_decon_summary_index(conn: sqlite3.Connection) -> dict[str, Any]:
    """Build lightweight cross-table index of radar_deconstructions for fast badge & detail linking."""
    idx: dict[str, Any] = {"by_vk": {}, "by_canon": {}, "by_mid": {}}
    if not _has_table(conn, "radar_deconstructions"):
        return idx
    rows = conn.execute(
        """
        SELECT
            decon_id, platform, video_key, source_url, canonical_url, linked_item_id,
            (TRIM(COALESCE(structured_md, '')) != '') AS has_structured,
            (TRIM(COALESCE(viral_breakdown_md, '')) != '') AS has_viral_md,
            (TRIM(COALESCE(raw_transcript_md, '')) != '') AS has_raw_transcript
        FROM radar_deconstructions
        """
    ).fetchall()
    for r in rows:
        entry = {
            "decon_id": str(r["decon_id"] or ""),
            "platform": normalize_radar_platform(r["platform"]),
            "video_key": str(r["video_key"] or "").strip(),
            "source_url": str(r["source_url"] or "").strip(),
            "canonical_url": str(r["canonical_url"] or "").strip(),
            "linked_item_id": r["linked_item_id"],
            "has_structured": bool(r["has_structured"]),
            "has_viral_md": bool(r["has_viral_md"]),
            "has_raw_transcript": bool(r["has_raw_transcript"]),
        }
        vk = entry["video_key"]
        if vk:
            idx["by_vk"].setdefault(vk, []).append(entry)
            canon_vk, _ = canonicalize_radar_key(vk, entry["platform"])
            if canon_vk and canon_vk != vk:
                idx["by_vk"].setdefault(canon_vk, []).append(entry)
        for u in (entry["canonical_url"], entry["source_url"]):
            if u:
                idx["by_canon"].setdefault(u, []).append(entry)
        for mid in _extract_media_id_candidates(entry["source_url"] or entry["canonical_url"], video_key=vk):
            if len(mid) >= 8:
                idx["by_mid"].setdefault(mid, []).append(entry)
    return idx


def _resolve_decons_summary_for_video(video: dict[str, Any], d_idx: dict[str, Any]) -> list[dict[str, Any]]:
    hits_by_id: dict[str, dict[str, Any]] = {}
    vk = str(video.get("video_key") or "").strip()
    if vk:
        for e in d_idx["by_vk"].get(vk, []):
            hits_by_id[e["decon_id"]] = e
    raw_url = str(video.get("url") or "").strip()
    if raw_url:
        for e in d_idx["by_canon"].get(raw_url, []):
            hits_by_id[e["decon_id"]] = e
        if is_safe_http_url(raw_url):
            cu = canonicalize_url(raw_url)
            for e in d_idx["by_canon"].get(cu, []):
                hits_by_id[e["decon_id"]] = e
    for mid in _extract_media_id_candidates(raw_url, str(video.get("video_id") or ""), vk):
        if len(mid) >= 8:
            for e in d_idx["by_mid"].get(mid, []):
                hits_by_id[e["decon_id"]] = e
    return list(hits_by_id.values())


def _radar_cover_proxy_url(video_key: str, cover_url: str, fav_item: dict[str, Any] | None) -> str:
    if fav_item and fav_item.get("id") and str(fav_item.get("cover_url") or "").strip():
        return f"/api/items/{int(fav_item['id'])}/cover"
    clean_cover = _sanitize_url(cover_url)
    if clean_cover and video_key:
        return f"/api/radar/videos/{urllib.parse.quote(video_key, safe='')}/cover"
    return ""


def _get_local_tz(now_local: datetime | None = None) -> tzinfo:
    """Return explicit timezone from now_local or current host local timezone."""
    if now_local is not None and now_local.tzinfo is not None:
        return now_local.tzinfo
    return datetime.now().astimezone().tzinfo or timezone.utc


def _local_day_bounds(day_offset: int, *, now_local: datetime | None = None) -> tuple[int, int]:
    """Return [start_ts, end_ts_exclusive) epoch seconds for a local calendar day offset (0=today, -1=yesterday, -2=2d ago)."""
    ref = now_local if now_local is not None else datetime.now().astimezone()
    if ref.tzinfo is None:
        ref = ref.astimezone()
    d0 = ref.date() + timedelta(days=day_offset)
    d1 = d0 + timedelta(days=1)
    if now_local is not None and now_local.tzinfo is not None:
        start_dt = datetime(d0.year, d0.month, d0.day, 0, 0, 0, tzinfo=now_local.tzinfo)
        end_dt = datetime(d1.year, d1.month, d1.day, 0, 0, 0, tzinfo=now_local.tzinfo)
    else:
        # Resolve exact host local offset per calendar date (DST-safe).
        start_dt = datetime(d0.year, d0.month, d0.day, 0, 0, 0).astimezone()
        end_dt = datetime(d1.year, d1.month, d1.day, 0, 0, 0).astimezone()
    return int(start_dt.timestamp()), int(end_dt.timestamp())


def _parse_iso_ts(raw: str | None, *, local_tz: tzinfo | None = None) -> int:
    """Parse epoch seconds/ms, ISO-8601 (with Z or offset), space-separated datetime, or pure YYYY-MM-DD date.

    Explicit offsets (Z / ±HH:MM) convert strictly to UTC epoch.
    Pure dates (YYYY-MM-DD) and naive local datetimes interpret in local_tz so calendar-day filters match host wall clock.
    """
    text = str(raw or "").strip()
    if not text:
        return 0
    if text.isdigit():
        iv = int(text)
        if iv > 10_000_000_000:
            iv = iv // 1000
        return max(0, iv)
    norm = text.replace("/", "-")
    tz = local_tz or _get_local_tz()
    if len(norm) == 10 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", norm):
        try:
            y, m, d = (int(p) for p in norm.split("-"))
            dt = datetime(y, m, d, 0, 0, 0, tzinfo=tz) if local_tz is not None else datetime(y, m, d, 0, 0, 0).astimezone()
            return max(0, int(dt.timestamp()))
        except ValueError:
            return 0
    norm = norm.replace(" ", "T")
    if norm.endswith(("Z", "z")):
        norm = norm[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(norm)
    except ValueError:
        return 0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz) if local_tz is not None else dt.astimezone()
    return max(0, int(dt.timestamp()))


def _resolve_radar_time_window(
    days: int | str | None,
    *,
    now_local: datetime | None = None,
) -> tuple[str, int | None, int | None]:
    """Resolve radar time range into (canonical_name, start_ts_inclusive, end_ts_exclusive).

    Single-day presets ('today'/'1', 'yesterday', 'day_before_yesterday'/'2d_ago') enforce exact local natural day
    boundaries [00:00:00, next_day 00:00:00). Multi-day presets ('7d'/'7', '30d'/'30', N) keep rolling N-day semantics.
    """
    if days is None:
        return "all", None, None
    raw = str(days).strip().lower()
    if not raw or raw == "all":
        return "all", None, None

    if raw in ("today", "1", "1d", "0d"):
        start_ts, end_ts = _local_day_bounds(0, now_local=now_local)
        return "today", start_ts, end_ts
    if raw in ("yesterday", "t-1"):
        start_ts, end_ts = _local_day_bounds(-1, now_local=now_local)
        return "yesterday", start_ts, end_ts
    if raw in ("day_before_yesterday", "2d_ago", "before_yesterday", "day-before-yesterday", "t-2"):
        start_ts, end_ts = _local_day_bounds(-2, now_local=now_local)
        return "day_before_yesterday", start_ts, end_ts

    num_str = raw[:-1] if raw.endswith("d") and raw[:-1].isdigit() else raw
    if num_str.isdigit():
        n = int(num_str)
        if n <= 0:
            raise ValueError("days must be a positive integer, 'today', 'yesterday', 'day_before_yesterday', '7d', '30d', or 'all'")
        capped = min(3650, n)
        ref = now_local if now_local is not None else datetime.now().astimezone()
        if ref.tzinfo is None:
            ref = ref.astimezone()
        cutoff_ts = int((ref - timedelta(days=capped)).timestamp())
        return f"{capped}d", cutoff_ts, None

    raise ValueError(
        f"Unsupported days/time_range '{days}'; expected 'today', 'yesterday', 'day_before_yesterday' ('2d_ago'), '7d', '30d', 'all', or a positive integer"
    )


def _register_radar_ts_udf(conn: sqlite3.Connection, *, local_tz: tzinfo) -> None:
    """Register deterministic timestamp parser UDF for mixed-format fallback rows where published_ts <= 0."""
    def _parse_for_sql(raw: Any) -> int:
        return _parse_iso_ts(str(raw or ""), local_tz=local_tz)

    conn.create_function("radar_parse_ts", 1, _parse_for_sql, deterministic=True)


def _sql_time_window_clause(
    start_ts: int,
    end_ts_exclusive: int | None,
    *,
    alias: str = "v",
) -> tuple[str, list[Any]]:
    """Build unified SQL predicate matching published_ts fast-path or mixed-format published_at/fetched_at fallback."""
    p = f"{alias}." if alias else ""
    fallback_expr = f"radar_parse_ts(COALESCE(NULLIF({p}published_at, ''), {p}fetched_at))"
    if end_ts_exclusive is not None:
        clause = (
            f"((COALESCE({p}published_ts, 0) > 0 AND {p}published_ts >= ? AND {p}published_ts < ?) "
            f"OR (COALESCE({p}published_ts, 0) <= 0 AND {fallback_expr} >= ? AND {fallback_expr} < ?))"
        )
        return clause, [start_ts, end_ts_exclusive, start_ts, end_ts_exclusive]
    clause = (
        f"((COALESCE({p}published_ts, 0) > 0 AND {p}published_ts >= ?) "
        f"OR (COALESCE({p}published_ts, 0) <= 0 AND {fallback_expr} >= ?))"
    )
    return clause, [start_ts, start_ts]


def _compute_weighted_score(likes: Any, collects: Any, comments: Any, shares: Any, views: Any) -> float:
    score = (
        max(0, _safe_int(likes, 0)) * 1.0
        + max(0, _safe_int(collects, 0)) * 2.5
        + max(0, _safe_int(comments, 0)) * 2.0
        + max(0, _safe_int(shares, 0)) * 3.0
    )
    safe_views = max(0, _safe_int(views, 0))
    if score <= 0 and safe_views > 0:
        score = round(safe_views * 0.02, 2)
    if not math.isfinite(score):
        return 0.0
    return round(float(score), 2)


def _today_boundaries(*, now_local: datetime | None = None) -> tuple[str, int]:
    """Return (local date prefix YYYY-MM-DD, start-of-day epoch seconds)."""
    ref = now_local if now_local is not None else datetime.now().astimezone()
    if ref.tzinfo is None:
        ref = ref.astimezone()
    start_ts, _ = _local_day_bounds(0, now_local=now_local)
    return ref.strftime("%Y-%m-%d"), start_ts


def _make_creator_key(platform: str, creator_id: str, handle_token: str, nickname: str) -> str:
    ident = (creator_id or handle_token or "").strip()
    if ident:
        return f"{platform}:{ident}"
    slug = slugify(nickname, fallback="creator")
    digest = hashlib.sha1(f"{platform}:{nickname}".encode("utf-8")).hexdigest()[:8]
    return f"{platform}:{slug}-{digest}"


def _make_video_key(platform: str, video_id: str, url: str, creator_key: str, title: str) -> str:
    vid = (video_id or "").strip()
    if vid:
        return f"{platform}:{vid}"
    basis = url.strip() or f"{creator_key}:{title.strip()}"
    digest = hashlib.sha1(f"{platform}:{basis}".encode("utf-8")).hexdigest()[:16]
    return f"{platform}:{digest}"


def _has_table(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _radar_tables_ready(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name IN ('radar_creators', 'radar_videos', 'radar_sync_runs')"
    ).fetchone()
    return int(row[0] or 0) == 3


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    return {str(r["name"]) for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}


def _load_alias_index(conn: sqlite3.Connection, table: str, key_col: str) -> dict[str, str]:
    """Build O(1) map of alias_key -> canonical_pk for rows that have non-empty alias_keys_json."""
    if not _has_table(conn, table):
        return {}
    cols = _table_columns(conn, table)
    if "alias_keys_json" not in cols:
        return {}
    mapping: dict[str, str] = {}
    for r in conn.execute(f"SELECT {key_col}, alias_keys_json FROM {table} WHERE alias_keys_json NOT IN ('', '[]')").fetchall():
        pk = str(r[0] or "")
        for ak in _parse_str_list_json(r[1]):
            mapping[ak] = pk
    return mapping


def _find_creator_row(
    conn: sqlite3.Connection,
    creator_key: str,
    *,
    alias_index: dict[str, str] | None = None,
) -> sqlite3.Row | None:
    """Resolve creator by exact key, canonicalized alias key, legacy wechat_mp key, or alias index."""
    clean = (creator_key or "").strip()
    if not clean:
        return None
    canon, _ = canonicalize_radar_key(clean)
    cands: list[str] = []
    for cand in (canon, clean):
        if cand and cand not in cands:
            cands.append(cand)
    if canon.startswith("wechat:"):
        legacy = "wechat_mp:" + canon.split(":", 1)[1]
        if legacy not in cands:
            cands.append(legacy)
    for cand in cands:
        row = conn.execute("SELECT * FROM radar_creators WHERE creator_key = ?", (cand,)).fetchone()
        if row is not None:
            return row
    if alias_index is not None:
        mapped = alias_index.get(clean) or alias_index.get(canon)
        if mapped:
            return conn.execute("SELECT * FROM radar_creators WHERE creator_key = ?", (mapped,)).fetchone()
        return None
    cols = _table_columns(conn, "radar_creators")
    if "alias_keys_json" in cols:
        like = f'%"{_escape_sql_like(clean)}"%'
        row = conn.execute(
            "SELECT * FROM radar_creators WHERE alias_keys_json NOT IN ('', '[]') AND alias_keys_json LIKE ? ESCAPE '\\' LIMIT 1",
            (like,),
        ).fetchone()
        if row is not None:
            return row
    return None


def _find_video_row(
    conn: sqlite3.Connection,
    video_key: str,
    *,
    alias_index: dict[str, str] | None = None,
) -> sqlite3.Row | None:
    """Resolve radar video by exact key, canonicalized alias key, legacy wechat_mp key, or alias index."""
    clean = (video_key or "").strip()
    if not clean:
        return None
    canon, _ = canonicalize_radar_key(clean)
    cands: list[str] = []
    for cand in (canon, clean):
        if cand and cand not in cands:
            cands.append(cand)
    if canon.startswith("wechat:"):
        legacy = "wechat_mp:" + canon.split(":", 1)[1]
        if legacy not in cands:
            cands.append(legacy)
    for cand in cands:
        row = conn.execute("SELECT * FROM radar_videos WHERE video_key = ?", (cand,)).fetchone()
        if row is not None:
            return row
    if alias_index is not None:
        mapped = alias_index.get(clean) or alias_index.get(canon)
        if mapped:
            return conn.execute("SELECT * FROM radar_videos WHERE video_key = ?", (mapped,)).fetchone()
        return None
    cols = _table_columns(conn, "radar_videos")
    if "alias_keys_json" in cols:
        like = f'%"{_escape_sql_like(clean)}"%'
        row = conn.execute(
            "SELECT * FROM radar_videos WHERE alias_keys_json NOT IN ('', '[]') AND alias_keys_json LIKE ? ESCAPE '\\' LIMIT 1",
            (like,),
        ).fetchone()
        if row is not None:
            return row
    return None


def get_radar_overview(storage: Storage, *, now_local: datetime | None = None) -> dict[str, Any]:
    """Return high-level Viral Radar metrics, per-platform breakdown (active & inactive), deconstructions, and sync runs."""
    local_tz = _get_local_tz(now_local)
    _, today_start_ts, today_end_ts = _resolve_radar_time_window("today", now_local=now_local)
    assert today_start_ts is not None
    today_clause, today_params = _sql_time_window_clause(today_start_ts, today_end_ts, alias="")

    with storage.connect() as conn:
        if not _radar_tables_ready(conn):
            return {
                "active_creators": 0,
                "inactive_creators": 0,
                "total_creators": 0,
                "pinned_creators": 0,
                "pinned_inactive_creators": 0,
                "total_videos": 0,
                "viral_videos": 0,
                "today_videos": 0,
                "videos_with_structured": 0,
                "videos_with_viral_md": 0,
                "videos_with_raw_transcript": 0,
                "legacy_unmatched_fav_count": 0,
                "deconstructions_count": 0,
                "references_count": 0,
                "platforms": {},
                "platform_video_counts": {},
                "platform_creator_counts": {},
                "platform_total_creator_counts": {},
                "platform_inactive_creator_counts": {},
                "watch_groups": [],
                "last_synced_at": "",
                "recent_runs": [],
            }

        _register_radar_ts_udf(conn, local_tz=local_tz)
        c_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_creators,
                SUM(CASE WHEN active = 1 THEN 1 ELSE 0 END) AS active_creators,
                SUM(CASE WHEN active = 0 THEN 1 ELSE 0 END) AS inactive_creators,
                SUM(CASE WHEN active = 1 AND pinned = 1 THEN 1 ELSE 0 END) AS pinned_creators,
                SUM(CASE WHEN active = 0 AND pinned = 1 THEN 1 ELSE 0 END) AS pinned_inactive_creators,
                MAX(COALESCE(NULLIF(last_synced_at, ''), updated_at)) AS max_creator_sync
            FROM radar_creators
            """
        ).fetchone()

        rv_cols = _table_columns(conn, "radar_videos")
        struct_expr = "SUM(CASE WHEN COALESCE(structured_md, '') != '' THEN 1 ELSE 0 END)" if "structured_md" in rv_cols else "0"
        viral_md_expr = "SUM(CASE WHEN COALESCE(viral_md, '') != '' THEN 1 ELSE 0 END)" if "viral_md" in rv_cols else "0"
        raw_tx_expr = "SUM(CASE WHEN COALESCE(raw_transcript_md, '') != '' THEN 1 ELSE 0 END)" if "raw_transcript_md" in rv_cols else "0"
        legacy_unmatched_expr = (
            "SUM(CASE WHEN COALESCE(legacy_in_favorites, 0) = 1 AND COALESCE(in_favorites, 0) = 0 AND COALESCE(legacy_fav_status, '') = 'unmatched_legacy' THEN 1 ELSE 0 END)"
            if ("legacy_in_favorites" in rv_cols and "legacy_fav_status" in rv_cols)
            else "0"
        )

        v_row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS total_videos,
                SUM(CASE WHEN is_viral = 1 THEN 1 ELSE 0 END) AS viral_videos,
                SUM(CASE WHEN {today_clause} THEN 1 ELSE 0 END) AS today_videos,
                {struct_expr} AS with_structured,
                {viral_md_expr} AS with_viral_md,
                {raw_tx_expr} AS with_raw_tx,
                {legacy_unmatched_expr} AS legacy_unmatched_fav
            FROM radar_videos
            """,
            today_params,
        ).fetchone()

        plat_creator_rows = conn.execute(
            """
            SELECT
                platform,
                COUNT(*) AS total_cnt,
                SUM(CASE WHEN active = 1 THEN 1 ELSE 0 END) AS active_cnt,
                SUM(CASE WHEN active = 0 THEN 1 ELSE 0 END) AS inactive_cnt
            FROM radar_creators
            GROUP BY platform
            """
        ).fetchall()
        plat_video_rows = conn.execute(
            """
            SELECT
                platform,
                COUNT(*) AS videos,
                SUM(CASE WHEN is_viral = 1 THEN 1 ELSE 0 END) AS viral
            FROM radar_videos
            GROUP BY platform
            """
        ).fetchall()

        group_rows = conn.execute(
            """
            SELECT COALESCE(NULLIF(watch_group, ''), '默认观测') AS grp, COUNT(*) AS cnt
            FROM radar_creators
            WHERE active = 1
            GROUP BY grp
            ORDER BY cnt DESC, grp ASC
            """
        ).fetchall()

        deconstructions_count = (
            int(conn.execute("SELECT COUNT(*) FROM radar_deconstructions").fetchone()[0])
            if _has_table(conn, "radar_deconstructions")
            else 0
        )
        references_count = (
            int(conn.execute("SELECT COUNT(*) FROM radar_references").fetchone()[0])
            if _has_table(conn, "radar_references")
            else 0
        )

        run_rows = conn.execute(
            """
            SELECT id, platform, trigger, status, creators_checked, videos_added, videos_updated, message, started_at, finished_at
            FROM radar_sync_runs
            ORDER BY id DESC
            LIMIT 5
            """
        ).fetchall()

    platforms: dict[str, dict[str, int]] = {}
    platform_creator_counts: dict[str, int] = {}
    platform_total_creator_counts: dict[str, int] = {}
    platform_inactive_creator_counts: dict[str, int] = {}
    platform_video_counts: dict[str, int] = {}

    for r in plat_creator_rows:
        p = normalize_radar_platform(r["platform"])
        acnt = int(r["active_cnt"] or 0)
        icnt = int(r["inactive_cnt"] or 0)
        tcnt = int(r["total_cnt"] or 0)
        platform_creator_counts[p] = platform_creator_counts.get(p, 0) + acnt
        platform_total_creator_counts[p] = platform_total_creator_counts.get(p, 0) + tcnt
        platform_inactive_creator_counts[p] = platform_inactive_creator_counts.get(p, 0) + icnt
        entry = platforms.setdefault(p, {"creators": 0, "inactive_creators": 0, "videos": 0, "viral": 0})
        entry["creators"] += acnt
        entry["inactive_creators"] += icnt

    for r in plat_video_rows:
        p = normalize_radar_platform(r["platform"])
        vcnt = int(r["videos"] or 0)
        viral = int(r["viral"] or 0)
        platform_video_counts[p] = platform_video_counts.get(p, 0) + vcnt
        entry = platforms.setdefault(p, {"creators": 0, "inactive_creators": 0, "videos": 0, "viral": 0})
        entry["videos"] += vcnt
        entry["viral"] += viral

    recent_runs = [dict(r) for r in run_rows]
    last_synced_at = ""
    if recent_runs:
        last_synced_at = str(recent_runs[0].get("finished_at") or recent_runs[0].get("started_at") or "")
    if not last_synced_at and c_row and c_row["max_creator_sync"]:
        last_synced_at = str(c_row["max_creator_sync"])

    return {
        "active_creators": int(c_row["active_creators"] or 0),
        "inactive_creators": int(c_row["inactive_creators"] or 0),
        "total_creators": int(c_row["total_creators"] or 0),
        "pinned_creators": int(c_row["pinned_creators"] or 0),
        "pinned_inactive_creators": int(c_row["pinned_inactive_creators"] or 0),
        "total_videos": int(v_row["total_videos"] or 0),
        "viral_videos": int(v_row["viral_videos"] or 0),
        "today_videos": int(v_row["today_videos"] or 0),
        "videos_with_structured": int(v_row["with_structured"] or 0),
        "videos_with_viral_md": int(v_row["with_viral_md"] or 0),
        "videos_with_raw_transcript": int(v_row["with_raw_tx"] or 0),
        "legacy_unmatched_fav_count": int(v_row["legacy_unmatched_fav"] or 0),
        "deconstructions_count": deconstructions_count,
        "references_count": references_count,
        "platforms": platforms,
        "platform_video_counts": platform_video_counts,
        "platform_creator_counts": platform_creator_counts,
        "platform_total_creator_counts": platform_total_creator_counts,
        "platform_inactive_creator_counts": platform_inactive_creator_counts,
        "watch_groups": [{"name": str(r["grp"]), "count": int(r["cnt"] or 0)} for r in group_rows],
        "last_synced_at": last_synced_at,
        "recent_runs": recent_runs,
    }


VIRAL_SCORE_RATIO_THRESHOLD: float = 3.0
_RECEIVED_LIKES_PLATFORMS: frozenset[str] = frozenset({"douyin", "bilibili", "xiaohongshu"})
_SUPPORTED_BACKFILL_PLATFORMS: frozenset[str] = frozenset(
    {"douyin", "xiaohongshu", "bilibili", "x", "youtube", "wechat", "weibo"}
)
_NICK_HANDLE_RE = re.compile(r"^(.*?)\s*\(@([^)]+)\)\s*$")


def _likes_label_kind(platform: str) -> str:
    return "likes_collects" if normalize_radar_platform(platform) == "xiaohongshu" else "likes"


def _creator_aliases_for_row(row: Mapping[str, Any] | sqlite3.Row) -> list[str]:
    pk = str(row["creator_key"] or "").strip() if "creator_key" in row.keys() else ""
    out: list[str] = [pk] if pk else []
    raw_aliases = row["alias_keys_json"] if "alias_keys_json" in row.keys() else "[]"
    for ak in _parse_str_list_json(raw_aliases):
        if ak and ak not in out:
            out.append(ak)
    if pk.startswith("wechat:"):
        legacy = "wechat_mp:" + pk.split(":", 1)[1]
        if legacy not in out:
            out.append(legacy)
    return out


def _fetch_creator_videos_schema_safe(
    conn: sqlite3.Connection,
    creator_keys: list[str],
) -> list[dict[str, Any]]:
    """Fetch radar_videos rows across creator keys while tolerating missing optional columns in legacy DBs."""
    uniq_keys = list(dict.fromkeys(k for k in creator_keys if k))
    if not uniq_keys or not _has_table(conn, "radar_videos"):
        return []
    rv_cols = _table_columns(conn, "radar_videos")
    if "creator_key" not in rv_cols:
        return []
    int_cols = ("likes", "views", "collects", "comments", "shares", "is_viral", "published_ts")
    float_cols = ("weighted_score", "creator_median_score", "score_ratio")
    text_cols = ("published_at", "updated_at")
    select_parts = ["creator_key"]
    for col in (*int_cols, *float_cols):
        select_parts.append(col if col in rv_cols else f"0 AS {col}")
    for col in text_cols:
        select_parts.append(col if col in rv_cols else f"'' AS {col}")
    order_parts: list[str] = []
    if "published_ts" in rv_cols:
        order_parts.append("published_ts DESC")
    if "published_at" in rv_cols:
        order_parts.append("published_at DESC")
    if "updated_at" in rv_cols:
        order_parts.append("updated_at DESC")
    order_sql = f"ORDER BY {', '.join(order_parts)}" if order_parts else ""
    out: list[dict[str, Any]] = []
    for start in range(0, len(uniq_keys), 500):
        chunk = uniq_keys[start : start + 500]
        ph = ",".join("?" for _ in chunk)
        rows = conn.execute(
            f"SELECT {', '.join(select_parts)} FROM radar_videos WHERE creator_key IN ({ph}) {order_sql}",
            chunk,
        ).fetchall()
        out.extend(dict(r) for r in rows)
    return out


def _compute_creator_video_metrics(
    video_rows: list[dict[str, Any]],
    *,
    fallback_works: list[dict[str, Any]] | None = None,
    allow_local_metric_fallback: bool = False,
) -> dict[str, Any]:
    """Single source of truth for creator KPIs & viral counts across list and detail views."""
    source_works: list[dict[str, Any]] = list(video_rows) if video_rows else list(fallback_works or [])
    scores_pos: list[float] = []
    stored_medians: list[float] = []
    computed_scores: list[float] = []
    for w in source_works:
        ws = _safe_float(w.get("weighted_score"), 0.0)
        if ws <= 0:
            ws = _compute_weighted_score(
                w.get("likes"),
                w.get("collects"),
                w.get("comments"),
                w.get("shares"),
                w.get("views"),
            )
        computed_scores.append(ws)
        if ws > 0:
            scores_pos.append(ws)
        cm = _safe_float(w.get("creator_median_score"), 0.0)
        if cm > 0:
            stored_medians.append(cm)

    if stored_medians:
        median_score = stored_medians[0]
    elif len(scores_pos) >= 2:
        median_score = float(median(scores_pos[:20]))
    else:
        median_score = 0.0
    if not math.isfinite(median_score):
        median_score = 0.0

    ratios_pos: list[float] = []
    likes_vals: list[int] = []
    views_vals: list[int] = []
    viral_count = 0
    latest_work_at = ""
    for w, ws in zip(source_works, computed_scores):
        sr = _safe_float(w.get("score_ratio"), 0.0)
        if sr <= 0 and median_score > 0 and ws > 0:
            sr = round(ws / max(median_score, 1.0), 2)
        if not math.isfinite(sr) or sr < 0:
            sr = 0.0
        if sr > 0:
            ratios_pos.append(sr)
        lk = max(0, _safe_int(w.get("likes"), 0))
        cl = max(0, _safe_int(w.get("collects"), 0))
        vw = max(0, _safe_int(w.get("views"), 0))
        if lk > 0:
            likes_vals.append(lk)
        if vw > 0:
            views_vals.append(vw)
        is_hit = _safe_bool_int(w.get("is_viral"), 0) != 0 or sr >= VIRAL_SCORE_RATIO_THRESHOLD
        if not is_hit and allow_local_metric_fallback and not video_rows and sr <= 0:
            is_hit = lk >= 5000 or cl >= 2000
        if is_hit:
            viral_count += 1
        pub = str(w.get("published_at") or w.get("created_at") or "").strip()
        if pub and pub > latest_work_at:
            latest_work_at = pub

    return {
        "synced_works_count": len(video_rows),
        "viral_count": viral_count,
        "max_ratio": max(ratios_pos) if ratios_pos else None,
        "avg_ratio": mean(ratios_pos) if ratios_pos else None,
        "median_score": median_score,
        "avg_likes": int(round(mean(likes_vals))) if likes_vals else 0,
        "avg_views": int(round(mean(views_vals))) if views_vals else 0,
        "latest_work_at": latest_work_at,
    }


def find_creator_profile_for_author(
    conn: sqlite3.Connection,
    author: str,
    platform: str | None = None,
    *,
    author_handle: str = "",
) -> sqlite3.Row | None:
    """Resolve matching radar_creators row for a Favorites author (escaped LIKE, schema-safe & @handle safe)."""
    if not _has_table(conn, "radar_creators"):
        return None
    rc_cols = _table_columns(conn, "radar_creators")
    if "nickname" not in rc_cols:
        return None
    clean_author = str(author or "").strip()
    if not clean_author:
        return None
    raw_plat = str(platform or "").strip().lower()
    norm_plat = normalize_radar_platform(raw_plat) if raw_plat and raw_plat != "all" else ""
    author_low = clean_author.lower()
    m_nick = _NICK_HANDLE_RE.match(clean_author)
    base_name = m_nick.group(1).strip().lower() if m_nick else author_low
    parsed_handle = m_nick.group(2).strip().lower() if m_nick else ""
    handle_cand = str(author_handle or parsed_handle or "").strip().lstrip("@").lower()
    if not handle_cand and author_low.startswith("@") and len(author_low) > 1:
        handle_cand = author_low.lstrip("@")

    order_parts: list[str] = []
    if "active" in rc_cols:
        order_parts.append("COALESCE(active, 0) DESC")
    if "current_fans" in rc_cols:
        order_parts.append("COALESCE(current_fans, 0) DESC")
    if "updated_at" in rc_cols:
        order_parts.append("updated_at DESC")
    order_sql = ", ".join(order_parts) if order_parts else "rowid DESC"

    def _query_one(where_sql: str, params: list[Any]) -> sqlite3.Row | None:
        return conn.execute(
            f"""
            SELECT * FROM radar_creators
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT 1
            """,
            params,
        ).fetchone()

    has_plat_col = "platform" in rc_cols
    has_cid_col = "creator_id" in rc_cols
    has_handle_col = "handle_token" in rc_cols
    plat_clause = ""
    plat_params: list[Any] = []
    if has_plat_col and norm_plat and norm_plat != "web":
        if norm_plat == "wechat":
            plat_clause = "platform IN ('wechat', 'wechat_mp') AND "
        else:
            plat_clause = "platform = ? AND "
            plat_params = [norm_plat]

    # 1. Exact case-insensitive nickname match within normalized platform
    hit = _query_one(f"{plat_clause}LOWER(TRIM(nickname)) = ?", [*plat_params, author_low])
    if hit is not None:
        return hit

    # 2. Match via creator_id / handle_token / stripped (@handle) base name within platform
    if plat_clause:
        if handle_cand:
            esc_handle = _escape_sql_like(handle_cand)
            sub_conds: list[str] = []
            sub_params: list[Any] = []
            if has_cid_col:
                sub_conds.append("LOWER(TRIM(creator_id)) = ?")
                sub_params.append(handle_cand)
            if has_handle_col:
                sub_conds.append("LOWER(TRIM(handle_token)) = ?")
                sub_params.append(handle_cand)
            sub_conds.append("LOWER(TRIM(nickname)) LIKE ? ESCAPE '\\'")
            sub_params.append(f"%(@{esc_handle})")
            hit = _query_one(
                f"{plat_clause}({' OR '.join(sub_conds)})",
                [*plat_params, *sub_params],
            )
            if hit is not None:
                return hit
        if base_name and base_name != author_low:
            esc_base = _escape_sql_like(base_name)
            hit = _query_one(
                f"{plat_clause}(LOWER(TRIM(nickname)) = ? OR LOWER(TRIM(nickname)) LIKE ? ESCAPE '\\')",
                [*plat_params, base_name, f"{esc_base} (@%"],
            )
            if hit is not None:
                return hit
        elif base_name and norm_plat == "x":
            esc_base = _escape_sql_like(base_name)
            hit = _query_one(
                f"{plat_clause}LOWER(TRIM(nickname)) LIKE ? ESCAPE '\\'",
                [*plat_params, f"{esc_base} (@%"],
            )
            if hit is not None:
                return hit
        # Also allow handle equality against author name stripped of leading @ (common on X/YouTube)
        bare_low = author_low.lstrip("@")
        if bare_low and bare_low != handle_cand and (has_cid_col or has_handle_col):
            id_conds: list[str] = []
            id_params: list[Any] = []
            if has_cid_col:
                id_conds.append("LOWER(TRIM(creator_id)) = ?")
                id_params.append(bare_low)
            if has_handle_col:
                id_conds.append("LOWER(TRIM(handle_token)) = ?")
                id_params.append(bare_low)
            hit = _query_one(
                f"{plat_clause}({' OR '.join(id_conds)})",
                [*plat_params, *id_params],
            )
            if hit is not None:
                return hit

    # 3. Fallback cross-platform exact nickname match only when platform is empty/generic web
    if not norm_plat or norm_plat == "web":
        return _query_one("LOWER(TRIM(nickname)) = ?", [author_low])
    return None


def _attach_creator_metric_fields(
    item: dict[str, Any],
    *,
    platform: str,
    local_works_count: int = 0,
    max_ratio: float | None = None,
    avg_ratio: float | None = None,
    median_score: float = 0.0,
) -> dict[str, Any]:
    norm_plat = normalize_radar_platform(platform)
    fans = max(0, _safe_int(item.get("current_fans"), 0))
    follows = max(0, _safe_int(item.get("follows_count"), 0))
    raw_likes = max(0, _safe_int(item.get("total_likes"), 0))
    has_received_likes = norm_plat in _RECEIVED_LIKES_PLATFORMS
    effective_total_likes = raw_likes if has_received_likes else 0
    works_db = max(0, _safe_int(item.get("works_count"), 0))
    synced_db = max(0, _safe_int(item.get("synced_works_count"), 0))
    total_works = max(works_db, synced_db, max(0, _safe_int(local_works_count, 0)))
    safe_max = _safe_float(max_ratio, 0.0) if max_ratio is not None else 0.0
    safe_avg = _safe_float(avg_ratio, 0.0) if avg_ratio is not None else 0.0
    safe_med = max(0.0, _safe_float(median_score, 0.0))
    clean_max_ratio = round(safe_max, 2) if safe_max > 0 else None
    clean_avg_ratio = round(safe_avg, 2) if safe_avg > 0 else None

    item["platform"] = norm_plat
    item["current_fans"] = fans
    item["follower_count"] = fans if fans > 0 else None
    item["follows_count"] = follows
    item["following_count"] = follows if follows > 0 else None
    item["total_likes"] = effective_total_likes
    item["total_favorited"] = effective_total_likes if (has_received_likes and effective_total_likes > 0) else None
    item["likes_label_kind"] = _likes_label_kind(norm_plat)
    item["works_count"] = works_db
    item["work_count"] = total_works
    item["creator_median_score"] = round(safe_med, 2)
    item["max_score_ratio"] = clean_max_ratio
    item["avg_score_ratio"] = clean_avg_ratio
    item["viral_multiplier"] = clean_max_ratio
    return item


def _build_creator_profile_payload(
    conn: sqlite3.Connection,
    creator_row: sqlite3.Row | None,
    *,
    author_fallback: str = "",
    platform_fallback: str = "",
    items_works: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build unified author profile KPIs from radar_creators + radar_videos, with items fallback."""
    local_works = list(items_works or [])
    base: dict[str, Any] = dict(creator_row) if creator_row is not None else {}
    has_radar = creator_row is not None
    platform = normalize_radar_platform(base.get("platform") or platform_fallback or (local_works[0].get("platform") if local_works else "web"))
    nickname = str(base.get("nickname") or author_fallback or "").strip()
    creator_key = str(base.get("creator_key") or "").strip()

    video_rows: list[dict[str, Any]] = []
    if has_radar and creator_key:
        video_rows = _fetch_creator_videos_schema_safe(conn, _creator_aliases_for_row(base))

    metrics = _compute_creator_video_metrics(
        video_rows,
        fallback_works=local_works,
        allow_local_metric_fallback=not has_radar,
    )
    fav_count = sum(1 for w in local_works if _safe_bool_int(w.get("is_favorite"), 1) != 0) if local_works else 0
    profile: dict[str, Any] = {
        "creator_key": creator_key,
        "author": nickname,
        "nickname": nickname,
        "platform": platform,
        "creator_id": str(base.get("creator_id") or ""),
        "handle_token": str(base.get("handle_token") or ""),
        "profile_url": _sanitize_url(base.get("profile_url")),
        "bio": str(base.get("bio") or "").strip(),
        "avatar_url": _sanitize_url(base.get("avatar_url")),
        "watch_group": str(base.get("watch_group") or ""),
        "watch_role": str(base.get("watch_role") or ""),
        "pinned": _safe_bool_int(base.get("pinned"), 0),
        "active": _safe_bool_int(base.get("active"), 1) if has_radar else 0,
        "has_radar_profile": has_radar,
        "current_fans": _safe_int(base.get("current_fans"), 0),
        "initial_fans": _safe_int(base.get("initial_fans"), 0),
        "follows_count": _safe_int(base.get("follows_count"), 0),
        "delta_fans_1d": _safe_optional_int(base.get("delta_fans_1d")),
        "delta_fans_7d": _safe_optional_int(base.get("delta_fans_7d")),
        "total_likes": _safe_int(base.get("total_likes"), 0),
        "works_count": _safe_int(base.get("works_count"), 0),
        "synced_works_count": metrics["synced_works_count"],
        "favorite_count": fav_count,
        "viral_count": metrics["viral_count"],
        "avg_likes": metrics["avg_likes"],
        "avg_views": metrics["avg_views"],
        "latest_work_at": metrics["latest_work_at"],
        "fans_synced_at": str(base.get("fans_synced_at") or ""),
        "last_synced_at": str(base.get("last_synced_at") or ""),
    }
    return _attach_creator_metric_fields(
        profile,
        platform=platform,
        local_works_count=len(local_works),
        max_ratio=metrics["max_ratio"],
        avg_ratio=metrics["avg_ratio"],
        median_score=metrics["median_score"],
    )


def get_radar_creator_profile(storage: Storage, creator_key: str) -> dict[str, Any]:
    """Return enriched profile KPIs (followers, following, likes, viral multiplier, bio) for a radar creator."""
    clean_key = str(creator_key or "").strip()
    if not clean_key:
        raise ValueError("creator_key is required")
    with storage.connect() as conn:
        if not _has_table(conn, "radar_creators"):
            raise KeyError(f"Radar creator '{clean_key}' not found")
        row = _find_creator_row(conn, clean_key)
        if row is None:
            raise KeyError(f"Radar creator '{clean_key}' not found")
        profile = _build_creator_profile_payload(conn, row)
    return {"creator": profile}


def list_radar_creators(
    storage: Storage,
    *,
    platform: str | None = None,
    query: str | None = None,
    pinned_only: bool = False,
    watch_group: str | None = None,
    active_only: bool = True,
    status: str | None = None,
    search_all_status: bool = False,
    sort: str = "fans",
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """List watched creators with strict monotonic sorting (never hijacked by pinned DESC).

    Supports explicit `status` in {"active", "inactive", "all"} (defaulting from `active_only` when omitted),
    enabling historical inactive authors (e.g., 87 inactive WeChat authors) to be inspected without auto-enabling them.
    """
    clean_sort = (sort or "fans").strip().lower()
    if clean_sort not in VALID_CREATOR_SORTS:
        raise ValueError(f"Unsupported creator sort '{sort}'; expected one of {sorted(VALID_CREATOR_SORTS)}")

    if status is not None and str(status).strip():
        clean_status = str(status).strip().lower()
        if clean_status not in VALID_CREATOR_STATUSES:
            raise ValueError(f"Unsupported creator status '{status}'; expected one of {sorted(VALID_CREATOR_STATUSES)}")
    else:
        clean_status = "active" if active_only else "all"

    lim = validate_limit(limit, default=100, minimum=1, maximum=500)
    off = validate_offset(offset, default=0)

    conditions: list[str] = []
    params: list[Any] = []

    with storage.connect() as conn:
        if not _has_table(conn, "radar_creators"):
            return {
                "creators": [],
                "total": 0,
                "count": 0,
                "limit": lim,
                "offset": off,
                "has_more": False,
                "sort": clean_sort,
                "status": clean_status,
            }
        rc_cols = _table_columns(conn, "radar_creators")
        q = (query or "").strip()
        effective_status = clean_status
        inactive_included = False
        if search_all_status and q and clean_status == "active":
            effective_status = "all"
            inactive_included = True

        if effective_status == "active" and "active" in rc_cols:
            conditions.append("c.active = 1")
        elif effective_status == "inactive" and "active" in rc_cols:
            conditions.append("c.active = 0")

        plat = (platform or "").strip().lower()
        if plat and plat != "all" and "platform" in rc_cols:
            norm_p = normalize_radar_platform(plat)
            if norm_p == "wechat":
                conditions.append("c.platform IN ('wechat', 'wechat_mp')")
            else:
                conditions.append("c.platform = ?")
                params.append(norm_p)
        if pinned_only and "pinned" in rc_cols:
            conditions.append("c.pinned = 1")
        wg = (watch_group or "").strip()
        if wg and wg != "all" and "watch_group" in rc_cols:
            conditions.append("c.watch_group = ?")
            params.append(wg)
        if q:
            q_clause, q_params = _build_radar_creator_query_clause(q, rc_cols, alias="c")
            if q_clause:
                conditions.append(q_clause)
                params.extend(q_params)

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        total = int(
            conn.execute(f"SELECT COUNT(*) FROM radar_creators c {where_sql}", params).fetchone()[0]
        )

        if clean_sort == "fans":
            order_parts = []
            if "current_fans" in rc_cols:
                order_parts.append("(CASE WHEN COALESCE(c.current_fans, 0) > 0 THEN 0 ELSE 1 END) ASC")
                order_parts.append("COALESCE(c.current_fans, 0) DESC")
            if "works_count" in rc_cols:
                order_parts.append("COALESCE(c.works_count, 0) DESC")
            if "nickname" in rc_cols:
                order_parts.append("c.nickname ASC")
            order_sql = ", ".join(order_parts) if order_parts else "c.rowid ASC"
            rows = conn.execute(
                f"SELECT c.* FROM radar_creators c {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
                [*params, lim, off],
            ).fetchall()
            raw_creators = [dict(r) for r in rows]
            all_keys = [ak for row_dict in raw_creators for ak in _creator_aliases_for_row(row_dict)]
            videos_by_key: dict[str, list[dict[str, Any]]] = {}
            for vr in _fetch_creator_videos_schema_safe(conn, all_keys):
                videos_by_key.setdefault(str(vr.get("creator_key") or ""), []).append(vr)
        elif clean_sort == "delta_1d":
            order_parts = []
            if "delta_fans_1d" in rc_cols:
                order_parts.append("(CASE WHEN c.delta_fans_1d IS NOT NULL THEN 0 ELSE 1 END) ASC")
                order_parts.append("COALESCE(c.delta_fans_1d, -999999999) DESC")
            if "current_fans" in rc_cols:
                order_parts.append("COALESCE(c.current_fans, 0) DESC")
            if "nickname" in rc_cols:
                order_parts.append("c.nickname ASC")
            order_sql = ", ".join(order_parts) if order_parts else "c.rowid ASC"
            rows = conn.execute(
                f"SELECT c.* FROM radar_creators c {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
                [*params, lim, off],
            ).fetchall()
            raw_creators = [dict(r) for r in rows]
            all_keys = [ak for row_dict in raw_creators for ak in _creator_aliases_for_row(row_dict)]
            videos_by_key = {}
            for vr in _fetch_creator_videos_schema_safe(conn, all_keys):
                videos_by_key.setdefault(str(vr.get("creator_key") or ""), []).append(vr)
        else:  # viral / latest -> compute exact unified metrics across alias keys before paginating
            rows = conn.execute(f"SELECT c.* FROM radar_creators c {where_sql}", params).fetchall()
            raw_creators = [dict(r) for r in rows]
            all_keys = [ak for row_dict in raw_creators for ak in _creator_aliases_for_row(row_dict)]
            videos_by_key = {}
            for vr in _fetch_creator_videos_schema_safe(conn, all_keys):
                videos_by_key.setdefault(str(vr.get("creator_key") or ""), []).append(vr)

    enriched_creators: list[dict[str, Any]] = []
    for item in raw_creators:
        alias_keys = _creator_aliases_for_row(item)
        c_videos = [vr for ak in alias_keys for vr in videos_by_key.get(ak, ())]
        if len(alias_keys) > 1:
            c_videos.sort(
                key=lambda vr: (
                    _safe_int(vr.get("published_ts"), 0),
                    str(vr.get("published_at") or ""),
                    str(vr.get("updated_at") or ""),
                ),
                reverse=True,
            )
        metrics = _compute_creator_video_metrics(c_videos, allow_local_metric_fallback=False)
        plat_norm = normalize_radar_platform(item.get("platform"))
        item["initial_fans"] = _safe_int(item.get("initial_fans"), 0)
        item["delta_fans_1d"] = _safe_optional_int(item.get("delta_fans_1d"))
        item["delta_fans_7d"] = _safe_optional_int(item.get("delta_fans_7d"))
        item["pinned"] = _safe_bool_int(item.get("pinned"), 0)
        item["active"] = _safe_bool_int(item.get("active"), 1)
        item["manual_edited"] = _safe_bool_int(item.get("manual_edited"), 0)
        item["canonical_creator_key"] = str(item.get("canonical_creator_key") or "")
        item["dedup_status"] = str(item.get("dedup_status") or "primary")
        item["alias_keys_json"] = str(item.get("alias_keys_json") or "[]")
        item["user_edited_fields_json"] = str(item.get("user_edited_fields_json") or "[]")
        item["viral_count"] = metrics["viral_count"]
        item["synced_works_count"] = metrics["synced_works_count"]
        item["avg_likes"] = metrics["avg_likes"]
        item["avg_views"] = metrics["avg_views"]
        item["latest_work_at"] = metrics["latest_work_at"]
        _attach_creator_metric_fields(
            item,
            platform=plat_norm,
            max_ratio=metrics["max_ratio"],
            avg_ratio=metrics["avg_ratio"],
            median_score=metrics["median_score"],
        )
        enriched_creators.append(item)

    if clean_sort == "viral":
        enriched_creators.sort(key=lambda c: str(c.get("nickname") or ""))
        enriched_creators.sort(key=lambda c: _safe_int(c.get("current_fans"), 0), reverse=True)
        enriched_creators.sort(key=lambda c: _safe_int(c.get("viral_count"), 0), reverse=True)
        creators = enriched_creators[off : off + lim]
    elif clean_sort == "latest":
        enriched_creators.sort(key=lambda c: str(c.get("nickname") or ""))
        enriched_creators.sort(key=lambda c: _safe_int(c.get("current_fans"), 0), reverse=True)
        enriched_creators.sort(
            key=lambda c: (1 if c.get("latest_work_at") else 0, str(c.get("latest_work_at") or "")),
            reverse=True,
        )
        creators = enriched_creators[off : off + lim]
    else:
        creators = enriched_creators

    return {
        "creators": creators,
        "total": total,
        "count": len(creators),
        "limit": lim,
        "offset": off,
        "has_more": (off + len(creators)) < total,
        "sort": clean_sort,
        "status": clean_status,
        "effective_status": effective_status,
        "inactive_included": inactive_included,
    }


def list_radar_videos(
    storage: Storage,
    *,
    platform: str | None = None,
    creator_key: str | None = None,
    viral_only: bool = False,
    has_body: bool = False,
    legacy_fav_only: bool = False,
    days: int | str | None = None,
    time_range: str | None = None,
    query: str | None = None,
    sort: str = "score",
    limit: int = 50,
    offset: int = 0,
    now_local: datetime | None = None,
) -> dict[str, Any]:
    """List radar videos with platform/creator/local-calendar time/viral filters, joined creator fan counts, and rich body flags."""
    clean_sort = (sort or "score").strip().lower()
    if clean_sort not in VALID_VIDEO_SORTS:
        raise ValueError(f"Unsupported video sort '{sort}'; expected one of {sorted(VALID_VIDEO_SORTS)}")
    lim = validate_limit(limit, default=50, minimum=1, maximum=200)
    off = validate_offset(offset, default=0)

    conditions: list[str] = []
    params: list[Any] = []

    plat = (platform or "").strip().lower()
    if plat and plat != "all":
        norm_p = normalize_radar_platform(plat)
        if norm_p == "wechat":
            conditions.append("v.platform IN ('wechat', 'wechat_mp')")
        else:
            conditions.append("v.platform = ?")
            params.append(norm_p)
    ck = (creator_key or "").strip()
    if viral_only:
        conditions.append("v.is_viral = 1")

    local_tz = _get_local_tz(now_local)
    effective_days = days if days is not None and str(days).strip() else time_range
    canonical_range, start_ts, end_ts_exclusive = _resolve_radar_time_window(effective_days, now_local=now_local)
    if start_ts is not None:
        win_clause, win_params = _sql_time_window_clause(start_ts, end_ts_exclusive, alias="v")
        conditions.append(win_clause)
        params.extend(win_params)

    q = (query or "").strip()

    if clean_sort == "score":
        order_sql = "v.weighted_score DESC, v.published_ts DESC, v.published_at DESC, v.video_key ASC"
    elif clean_sort == "ratio":
        order_sql = "v.score_ratio DESC, v.weighted_score DESC, v.published_ts DESC, v.video_key ASC"
    elif clean_sort == "newest":
        order_sql = "v.published_ts DESC, v.published_at DESC, v.weighted_score DESC, v.video_key ASC"
    elif clean_sort == "likes":
        order_sql = "v.likes DESC, v.weighted_score DESC, v.published_ts DESC, v.video_key ASC"
    else:  # collects
        order_sql = "v.collects DESC, v.weighted_score DESC, v.published_ts DESC, v.video_key ASC"

    with storage.connect() as conn:
        if not _radar_tables_ready(conn):
            return {
                "videos": [],
                "total": 0,
                "count": 0,
                "limit": lim,
                "offset": off,
                "has_more": False,
                "sort": clean_sort,
                "time_range": canonical_range,
            }

        if start_ts is not None:
            _register_radar_ts_udf(conn, local_tz=local_tz)

        rv_cols = _table_columns(conn, "radar_videos")
        rc_cols = _table_columns(conn, "radar_creators") if _has_table(conn, "radar_creators") else set()
        if ck:
            alias_candidates: list[str] = []
            c_row = _find_creator_row(conn, ck) if rc_cols else None
            if c_row is not None:
                alias_candidates.extend(_creator_aliases_for_row(dict(c_row)))
            canon_ck, _ = canonicalize_radar_key(ck)
            for cand in (canon_ck, ck):
                if cand and cand not in alias_candidates:
                    alias_candidates.append(cand)
            if len(alias_candidates) > 1:
                ph = ",".join("?" for _ in alias_candidates)
                conditions.append(f"v.creator_key IN ({ph})")
                params.extend(alias_candidates)
            else:
                conditions.append("v.creator_key = ?")
                params.append(alias_candidates[0] if alias_candidates else ck)
        if q:
            q_clause, q_params = _build_radar_video_query_clause(q, rv_cols, rc_cols, v_alias="v", c_alias="c")
            if q_clause:
                conditions.append(q_clause)
                params.extend(q_params)
        items_idx = _build_active_items_enrichment_index(conn)
        decon_idx = _build_decon_summary_index(conn)

        if legacy_fav_only:
            if "legacy_in_favorites" in rv_cols and "legacy_fav_status" in rv_cols:
                conditions.append(
                    "(COALESCE(v.legacy_in_favorites, 0) = 1 AND COALESCE(v.in_favorites, 0) = 0 AND COALESCE(v.legacy_fav_status, '') = 'unmatched_legacy')"
                )
            else:
                conditions.append("1 = 0")

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        has_decons_tbl = _has_table(conn, "radar_deconstructions")
        decon_join = (
            "LEFT JOIN (SELECT video_key, COUNT(*) AS decon_cnt FROM radar_deconstructions WHERE video_key != '' GROUP BY video_key) dc ON dc.video_key = v.video_key"
            if has_decons_tbl
            else ""
        )
        decon_expr = "COALESCE(dc.decon_cnt, 0) AS deconstruction_count" if has_decons_tbl else "0 AS deconstruction_count"
        has_struct_expr = "(TRIM(COALESCE(v.structured_md, '')) != '') AS has_structured" if "structured_md" in rv_cols else "0 AS has_structured"
        has_viral_expr = "(TRIM(COALESCE(v.viral_md, '')) != '') AS has_viral_md" if "viral_md" in rv_cols else "0 AS has_viral_md"
        has_tx_expr = "(TRIM(COALESCE(v.raw_transcript_md, '')) != '') AS has_raw_transcript" if "raw_transcript_md" in rv_cols else "0 AS has_raw_transcript"
        fav_id_expr = "v.favorite_item_id" if "favorite_item_id" in rv_cols else "NULL AS favorite_item_id"
        legacy_fav_expr = "COALESCE(v.legacy_in_favorites, 0) AS legacy_in_favorites" if "legacy_in_favorites" in rv_cols else "0 AS legacy_in_favorites"
        legacy_status_expr = "COALESCE(v.legacy_fav_status, '') AS legacy_fav_status" if "legacy_fav_status" in rv_cols else "'' AS legacy_fav_status"

        base_select_sql = f"""
        SELECT
            v.video_key, v.creator_key, v.platform, v.video_id, v.author_nickname,
            v.title, v.desc, v.url, v.published_at, v.published_ts, v.duration_sec,
            v.media_type, v.cover_url, v.likes, v.collects, v.comments, v.shares, v.views,
            v.weighted_score, v.creator_median_score, v.score_ratio, v.score_per_fan,
            v.is_viral, v.is_top, v.viral_tier, v.content_type, v.hook_formula,
            v.production_format, v.in_favorites, v.fetched_at, v.updated_at,
            {fav_id_expr},
            {legacy_fav_expr},
            {legacy_status_expr},
            {has_struct_expr},
            {has_viral_expr},
            {has_tx_expr},
            {decon_expr},
            COALESCE(c.current_fans, 0) AS current_fans,
            COALESCE(NULLIF(v.author_nickname, ''), c.nickname, '') AS resolved_author_nickname,
            COALESCE(c.profile_url, '') AS creator_profile_url,
            COALESCE(c.pinned, 0) AS creator_pinned
        FROM radar_videos v
        LEFT JOIN radar_creators c ON c.creator_key = v.creator_key
        {decon_join}
        {where_sql}
        ORDER BY {order_sql}
        """

        if has_body:
            raw_rows = conn.execute(base_select_sql, params).fetchall()
        else:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM radar_videos v LEFT JOIN radar_creators c ON c.creator_key = v.creator_key {where_sql}",
                    params,
                ).fetchone()[0]
            )
            raw_rows = conn.execute(f"{base_select_sql} LIMIT ? OFFSET ?", [*params, lim, off]).fetchall()

    def _hydrate_video_row(r: sqlite3.Row) -> dict[str, Any]:
        item = dict(r)
        item["platform"] = normalize_radar_platform(item.get("platform"))
        item["author_nickname"] = str(item.pop("resolved_author_nickname", "") or item.get("author_nickname") or "")
        item["current_fans"] = _safe_int(item.get("current_fans"), 0)
        item["creator_pinned"] = _safe_bool_int(item.get("creator_pinned"), 0)
        item["likes"] = _safe_int(item.get("likes"), 0)
        item["collects"] = _safe_int(item.get("collects"), 0)
        item["comments"] = _safe_int(item.get("comments"), 0)
        item["shares"] = _safe_int(item.get("shares"), 0)
        item["views"] = _safe_int(item.get("views"), 0)
        item["duration_sec"] = _safe_int(item.get("duration_sec"), 0)
        item["published_ts"] = _safe_int(item.get("published_ts"), 0)
        item["weighted_score"] = round(_safe_float(item.get("weighted_score"), 0.0), 2)
        item["creator_median_score"] = round(_safe_float(item.get("creator_median_score"), 0.0), 2)
        item["score_ratio"] = round(_safe_float(item.get("score_ratio"), 0.0), 2)
        item["score_per_fan"] = round(_safe_float(item.get("score_per_fan"), 0.0), 4)
        item["is_viral"] = _safe_bool_int(item.get("is_viral"), 0)
        item["is_top"] = _safe_bool_int(item.get("is_top"), 0)
        item["in_favorites"] = _safe_bool_int(item.get("in_favorites"), 0)
        item["legacy_in_favorites"] = _safe_bool_int(item.get("legacy_in_favorites"), 0)
        item["legacy_fav_status"] = str(item.get("legacy_fav_status") or "")

        matched_fav = _resolve_active_item_for_video(item, items_idx)
        matched_decons = _resolve_decons_summary_for_video(item, decon_idx)

        if matched_fav is not None:
            item["favorite_item_id"] = int(matched_fav["id"])
            item["in_favorites"] = 1
        elif item.get("favorite_item_id") is not None:
            # Keep numeric ID normalized if set, else None
            try:
                item["favorite_item_id"] = int(item["favorite_item_id"])
            except (TypeError, ValueError):
                item["favorite_item_id"] = None

        decon_has_s = any(d["has_structured"] for d in matched_decons)
        decon_has_v = any(d["has_viral_md"] for d in matched_decons)
        decon_has_t = any(d["has_raw_transcript"] for d in matched_decons)

        item["has_structured"] = bool(
            item.get("has_structured") or (matched_fav and matched_fav["has_structured"]) or decon_has_s
        )
        item["has_viral_md"] = bool(
            item.get("has_viral_md") or (matched_fav and matched_fav["has_viral_md"]) or decon_has_v
        )
        item["has_raw_transcript"] = bool(
            item.get("has_raw_transcript") or (matched_fav and matched_fav["has_raw_transcript"]) or decon_has_t
        )
        item["has_keyframes"] = bool(matched_fav and matched_fav["has_keyframes"])
        item["deconstruction_count"] = max(_safe_int(item.get("deconstruction_count"), 0), len(matched_decons))
        item["has_any_body"] = bool(
            item["has_structured"]
            or item["has_viral_md"]
            or item["has_raw_transcript"]
            or item["deconstruction_count"] > 0
        )
        item["cover_proxy_url"] = _radar_cover_proxy_url(
            str(item.get("video_key") or ""),
            str(item.get("cover_url") or ""),
            matched_fav,
        )
        return item

    if has_body:
        all_hydrated = [_hydrate_video_row(r) for r in raw_rows]
        matched_rows = [v for v in all_hydrated if v["has_any_body"]]
        total = len(matched_rows)
        videos = matched_rows[off : off + lim]
    else:
        videos = [_hydrate_video_row(r) for r in raw_rows]

    return {
        "videos": videos,
        "total": total,
        "count": len(videos),
        "limit": lim,
        "offset": off,
        "has_more": (off + len(videos)) < total,
        "sort": clean_sort,
        "time_range": canonical_range,
    }


def get_radar_video_detail(storage: Storage, video_key: str) -> dict[str, Any]:
    """Return full cross-table unified radar video record, linked favorites item, deconstructions, and reader_item."""
    with storage.connect() as conn:
        if not _radar_tables_ready(conn):
            raise KeyError(f"Radar video '{video_key}' not found")
        row = _find_video_row(conn, video_key)
        if row is None:
            raise KeyError(f"Radar video '{video_key}' not found")
        video = dict(row)
        video["platform"] = normalize_radar_platform(video.get("platform"))
        canon_vk = str(video["video_key"])
        raw_url = str(video.get("url") or "").strip()
        canon_url = canonicalize_url(raw_url) if is_safe_http_url(raw_url) else ""

        creator_row = _find_creator_row(conn, str(video.get("creator_key") or ""))
        creator = dict(creator_row) if creator_row else None

        items_idx = _build_active_items_enrichment_index(conn)
        matched_active_fav = _resolve_active_item_for_video(video, items_idx)
        active_fav_id: int | None = int(matched_active_fav["id"]) if matched_active_fav else None

        deconstructions: list[dict[str, Any]] = []
        if _has_table(conn, "radar_deconstructions"):
            aliases = _parse_str_list_json(video.get("alias_keys_json"))
            vkeys = [k for k in {canon_vk, *aliases} if k]
            placeholders = ",".join("?" for _ in vkeys)
            cond = f"video_key IN ({placeholders})"
            qparams: list[Any] = [*vkeys]
            if canon_url:
                cond = f"({cond} OR (canonical_url != '' AND canonical_url = ?))"
                qparams.append(canon_url)
            if raw_url and raw_url != canon_url:
                cond = f"({cond} OR (source_url != '' AND source_url = ?))"
                qparams.append(raw_url)
            if active_fav_id is not None:
                cond = f"({cond} OR linked_item_id = ?)"
                qparams.append(active_fav_id)
            decon_rows = [
                dict(r)
                for r in conn.execute(
                    f"SELECT * FROM radar_deconstructions WHERE {cond} ORDER BY updated_at DESC",
                    qparams,
                ).fetchall()
            ]
            # Also match by stable media ID when URL format differed (e.g. share URL vs canonical URL)
            seen_dids = {str(d.get("decon_id") or "") for d in decon_rows}
            d_idx = _build_decon_summary_index(conn)
            extra_dids = [
                d["decon_id"]
                for d in _resolve_decons_summary_for_video(video, d_idx)
                if d["decon_id"] and d["decon_id"] not in seen_dids
            ]
            if extra_dids:
                ph2 = ",".join("?" for _ in extra_dids)
                decon_rows.extend(
                    dict(r)
                    for r in conn.execute(
                        f"SELECT * FROM radar_deconstructions WHERE decon_id IN ({ph2}) ORDER BY updated_at DESC",
                        extra_dids,
                    ).fetchall()
                )
            deconstructions = decon_rows

        references: list[dict[str, Any]] = []
        if _has_table(conn, "radar_references"):
            aliases = _parse_str_list_json(video.get("alias_keys_json"))
            vkeys = [k for k in {canon_vk, *aliases} if k]
            placeholders = ",".join("?" for _ in vkeys)
            cond = f"linked_video_key IN ({placeholders})"
            qparams = [*vkeys]
            if canon_url:
                cond = f"({cond} OR (canonical_url != '' AND canonical_url = ?))"
                qparams.append(canon_url)
            ref_item_id = active_fav_id or video.get("favorite_item_id")
            if ref_item_id:
                cond = f"({cond} OR linked_item_id = ?)"
                qparams.append(int(ref_item_id))
            references = [
                dict(r)
                for r in conn.execute(
                    f"SELECT * FROM radar_references WHERE {cond} ORDER BY updated_at DESC",
                    qparams,
                ).fetchall()
            ]

        fallback_fav_meta = None
        if active_fav_id is None and video.get("favorite_item_id"):
            fav_row = conn.execute(
                "SELECT id, title, platform, deleted_at, is_favorite FROM items WHERE id = ?",
                (int(video["favorite_item_id"]),),
            ).fetchone()
            if fav_row:
                fallback_fav_meta = dict(fav_row)

    # Load full Favorites item (including decompressed transcript, keyframes, judgment, storyboard, notes)
    full_fav_item: dict[str, Any] | None = None
    if active_fav_id is not None:
        full_fav_item = storage.get_item(active_fav_id, include_transcript=True)
        if full_fav_item and (full_fav_item.get("deleted_at") or full_fav_item.get("is_favorite") == 0):
            full_fav_item = None

    favorite_item = full_fav_item or fallback_fav_meta

    def _first_non_empty(*vals: Any) -> str:
        for val in vals:
            s = str(val or "").strip()
            if s:
                return s
        return ""

    decon_struct = _first_non_empty(*(d.get("structured_md") for d in deconstructions))
    decon_viral = _first_non_empty(*(d.get("viral_breakdown_md") for d in deconstructions))
    decon_tx = _first_non_empty(*(d.get("raw_transcript_md") for d in deconstructions))

    fav_struct = str((full_fav_item or {}).get("structured_md") or "").strip()
    fav_viral = str((full_fav_item or {}).get("deconstruct_md") or "").strip()
    fav_tx = str((full_fav_item or {}).get("transcript_md") or "").strip()
    fav_raw = str((full_fav_item or {}).get("raw_text") or "").strip()

    rv_struct = str(video.get("structured_md") or "").strip()
    rv_viral = str(video.get("viral_md") or "").strip()
    rv_tx = str(video.get("raw_transcript_md") or "").strip()
    fav_note = str((full_fav_item or {}).get("personal_note") or "")
    rv_note = str(video.get("user_note") or "")
    merged_note = fav_note if fav_note.strip() else rv_note

    # Cross-table merge: prefer Favorites content when present (1:1 parity), seamlessly fall back to radar/deconstructions
    merged_struct = _first_non_empty(fav_struct, rv_struct, decon_struct)
    merged_viral = _first_non_empty(fav_viral, rv_viral, decon_viral)
    merged_tx = _first_non_empty(fav_tx, rv_tx, decon_tx)
    merged_raw = _first_non_empty(fav_raw, video.get("desc"))

    video["structured_md"] = merged_struct
    video["viral_md"] = merged_viral
    video["raw_transcript_md"] = merged_tx or merged_raw
    video["has_structured"] = bool(merged_struct)
    video["has_viral_md"] = bool(merged_viral)
    video["has_raw_transcript"] = bool(merged_tx or merged_raw)
    if full_fav_item is not None:
        video["favorite_item_id"] = int(full_fav_item["id"])
        video["in_favorites"] = 1
    cover_proxy_url = _radar_cover_proxy_url(canon_vk, str(video.get("cover_url") or ""), full_fav_item)
    video["cover_proxy_url"] = cover_proxy_url

    resolved_author = str(video.get("author_nickname") or (creator or {}).get("nickname") or (full_fav_item or {}).get("author") or "")
    radar_meta = {
        "video_key": canon_vk,
        "creator_key": str(video.get("creator_key") or ""),
        "author_nickname": resolved_author,
        "current_fans": _safe_int((creator or {}).get("current_fans"), 0),
        "published_at": str(video.get("published_at") or ""),
        "weighted_score": round(_safe_float(video.get("weighted_score"), 0.0), 2),
        "creator_median_score": round(_safe_float(video.get("creator_median_score"), 0.0), 2),
        "score_ratio": round(_safe_float(video.get("score_ratio"), 0.0), 2),
        "score_per_fan": round(_safe_float(video.get("score_per_fan"), 0.0), 4),
        "is_viral": _safe_bool_int(video.get("is_viral"), 0),
        "is_top": _safe_bool_int(video.get("is_top"), 0),
        "viral_tier": str(video.get("viral_tier") or ""),
        "content_type": str(video.get("content_type") or ""),
        "hook_formula": str(video.get("hook_formula") or ""),
        "production_format": str(video.get("production_format") or ""),
        "in_favorites": 1 if full_fav_item is not None else _safe_bool_int(video.get("in_favorites"), 0),
        "favorite_item_id": int(full_fav_item["id"]) if full_fav_item is not None else None,
        "cover_proxy_url": cover_proxy_url,
        "deconstructions_count": len(deconstructions),
    }

    if full_fav_item is not None:
        reader_item = dict(full_fav_item)
        if not str(reader_item.get("structured_md") or "").strip() and merged_struct:
            reader_item["structured_md"] = merged_struct
            reader_item["has_structured"] = True
        if not str(reader_item.get("deconstruct_md") or "").strip() and merged_viral:
            reader_item["deconstruct_md"] = merged_viral
            reader_item["has_teardown"] = True
        if not str(reader_item.get("transcript_md") or "").strip() and merged_tx:
            reader_item["transcript_md"] = merged_tx
            reader_item["has_transcript"] = True
        if not str(reader_item.get("personal_note") or "").strip() and rv_note.strip():
            reader_item["personal_note"] = rv_note
        for mc in ("likes", "collects", "comments", "shares", "views", "duration_sec"):
            if _safe_int(reader_item.get(mc), 0) <= 0 and _safe_int(video.get(mc), 0) > 0:
                reader_item[mc] = _safe_int(video.get(mc), 0)
        reader_item["is_radar_only"] = False
        reader_item["cover_proxy_url"] = cover_proxy_url
        reader_item["radar"] = radar_meta
        reader_item["deconstructions"] = deconstructions
    else:
        has_tr_valid = bool(merged_tx)
        reader_item = {
            "id": None,
            "is_radar_only": True,
            "url": raw_url,
            "canonical_url": canon_url,
            "platform": video["platform"],
            "title": str(video.get("title") or raw_url),
            "author": resolved_author,
            "summary": str(video.get("desc") or "").strip()[:500],
            "raw_text": merged_raw,
            "transcript_md": merged_tx,
            "has_transcript": has_tr_valid,
            "transcript_status": "full" if has_tr_valid else ("caption_only" if video["platform"] in ("douyin", "bilibili", "youtube") else ""),
            "structured_md": merged_struct,
            "has_structured": bool(merged_struct),
            "deconstruct_md": merged_viral,
            "has_teardown": bool(merged_viral),
            "fact_check_md": "",
            "judgment": None,
            "storyboard_md": "",
            "storyboard_url": "",
            "keyframes_url": "",
            "keyframes_count": 0,
            "cover_url": _sanitize_url(video.get("cover_url")),
            "cover_proxy_url": cover_proxy_url,
            "duration_sec": _safe_int(video.get("duration_sec"), 0),
            "likes": _safe_int(video.get("likes"), 0),
            "collects": _safe_int(video.get("collects"), 0),
            "comments": _safe_int(video.get("comments"), 0),
            "shares": _safe_int(video.get("shares"), 0),
            "views": _safe_int(video.get("views"), 0),
            "created_at": str(video.get("published_at") or video.get("updated_at") or ""),
            "updated_at": str(video.get("updated_at") or ""),
            "personal_note": str(video.get("user_note") or ""),
            "tags": [],
            "folder_id": None,
            "folder_name": "",
            "folder_locked": 0,
            "is_read": 0,
            "is_favorite": 0,
            "deleted_at": None,
            "pattern": "default",
            "source_meta": {
                "radar_video_key": canon_vk,
                "radar_creator_key": str(video.get("creator_key") or ""),
                "published_at": str(video.get("published_at") or ""),
                "transcript_status": "full" if has_tr_valid else ("caption_only" if video["platform"] in ("douyin", "bilibili", "youtube") else ""),
            },
            "radar": radar_meta,
            "deconstructions": deconstructions,
        }

    return {
        "video": video,
        "creator": creator,
        "deconstructions": deconstructions,
        "references": references,
        "favorite_item": favorite_item,
        "reader_item": reader_item,
    }


def list_radar_deconstructions(
    storage: Storage,
    *,
    platform: str | None = None,
    video_key: str | None = None,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """List migrated historical viral deconstructions with platform/video/text filters."""
    lim = validate_limit(limit, default=50, minimum=1, maximum=200)
    off = validate_offset(offset, default=0)

    conditions: list[str] = []
    params: list[Any] = []
    plat = (platform or "").strip().lower()
    if plat and plat != "all":
        norm_p = normalize_radar_platform(plat)
        if norm_p == "wechat":
            conditions.append("platform IN ('wechat', 'wechat_mp')")
        else:
            conditions.append("platform = ?")
            params.append(norm_p)
    vk = (video_key or "").strip()
    if vk:
        canon_vk, _ = canonicalize_radar_key(vk)
        if canon_vk and canon_vk != vk:
            conditions.append("video_key IN (?, ?)")
            params.extend([canon_vk, vk])
        else:
            conditions.append("video_key = ?")
            params.append(canon_vk or vk)
    q = (query or "").strip()
    if q:
        terms = split_search_terms(q)
        for tok in terms:
            like = f"%{_escape_sql_like(tok)}%"
            conditions.append(
                "(LOWER(title) LIKE ? ESCAPE '\\' OR LOWER(author) LIKE ? ESCAPE '\\' OR LOWER(hook_formula) LIKE ? ESCAPE '\\' "
                "OR LOWER(structure_skeleton) LIKE ? ESCAPE '\\' OR LOWER(viral_breakdown_md) LIKE ? ESCAPE '\\')"
            )
            params.extend([like, like, like, like, like])
    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    with storage.connect() as conn:
        if not _has_table(conn, "radar_deconstructions"):
            return {"deconstructions": [], "total": 0, "count": 0, "limit": lim, "offset": off, "has_more": False}
        total = int(conn.execute(f"SELECT COUNT(*) FROM radar_deconstructions {where_sql}", params).fetchone()[0])
        rows = conn.execute(
            f"""
            SELECT *
            FROM radar_deconstructions
            {where_sql}
            ORDER BY starred DESC, likes DESC, updated_at DESC
            LIMIT ? OFFSET ?
            """,
            [*params, lim, off],
        ).fetchall()

    items = [dict(r) for r in rows]
    return {
        "deconstructions": items,
        "total": total,
        "count": len(items),
        "limit": lim,
        "offset": off,
        "has_more": (off + len(items)) < total,
    }


def list_radar_references(
    storage: Storage,
    *,
    platform: str | None = None,
    linked_only: bool = False,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """List migrated cross-library references with resolved item/video linkage."""
    lim = validate_limit(limit, default=50, minimum=1, maximum=200)
    off = validate_offset(offset, default=0)

    conditions: list[str] = []
    params: list[Any] = []
    plat = (platform or "").strip().lower()
    if plat and plat != "all":
        norm_p = normalize_radar_platform(plat)
        conditions.append("platform = ?")
        params.append(norm_p)
    if linked_only:
        conditions.append("(linked_item_id IS NOT NULL OR linked_video_key != '')")
    q = (query or "").strip()
    if q:
        terms = split_search_terms(q)
        for tok in terms:
            like = f"%{_escape_sql_like(tok)}%"
            conditions.append(
                "(LOWER(title) LIKE ? ESCAPE '\\' OR LOWER(author) LIKE ? ESCAPE '\\' OR LOWER(summary) LIKE ? ESCAPE '\\' OR LOWER(folder_name) LIKE ? ESCAPE '\\')"
            )
            params.extend([like, like, like, like])
    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    with storage.connect() as conn:
        if not _has_table(conn, "radar_references"):
            return {"references": [], "total": 0, "count": 0, "limit": lim, "offset": off, "has_more": False}
        total = int(conn.execute(f"SELECT COUNT(*) FROM radar_references {where_sql}", params).fetchone()[0])
        rows = conn.execute(
            f"SELECT * FROM radar_references {where_sql} ORDER BY updated_at DESC LIMIT ? OFFSET ?",
            [*params, lim, off],
        ).fetchall()

    refs = [dict(r) for r in rows]
    return {
        "references": refs,
        "total": total,
        "count": len(refs),
        "limit": lim,
        "offset": off,
        "has_more": (off + len(refs)) < total,
    }


def _upsert_creator_in_conn(
    conn: sqlite3.Connection,
    raw: dict[str, Any],
    now: str,
    *,
    mode: str = "import",
    alias_index: dict[str, str] | None = None,
    return_row: bool = True,
) -> tuple[dict[str, Any] | None, bool, dict[str, Any]]:
    """Upsert a radar creator with alias unification and strict preservation of manual local overrides.

    mode="import": first insert accepts source defaults; incremental updates NEVER overwrite locally edited fields
                   (tracked in user_edited_fields_json / manual_edited=1) and NEVER erase existing non-empty fields
                   when incoming fields are omitted or blank.
    mode="manual": explicit local user edit; updates provided fields and marks them protected in user_edited_fields_json.
    """
    if not isinstance(raw, dict):
        raise ValueError("Creator entry must be an object")

    raw_platform = str(raw.get("platform") or "").strip()
    platform = normalize_radar_platform(raw_platform)
    wechat_normalized = raw_platform.lower() in ("wechat_mp", "wechat-mp", "gzh", "公众号", "微信公众号")

    raw_nick = str(raw.get("nickname") or raw.get("name") or "").strip()
    creator_id = str(raw.get("creator_id") or "").strip()
    handle_token = str(raw.get("handle_token") or raw.get("handle") or "").strip()
    raw_ck = str(raw.get("creator_key") or "").strip()

    if raw_ck:
        creator_key, key_aliases = canonicalize_radar_key(raw_ck, platform)
    else:
        if not raw_nick:
            raise ValueError("Creator 'nickname' is required")
        creator_key = _make_creator_key(platform, creator_id, handle_token, raw_nick)
        key_aliases = []

    if len(creator_key) > 256:
        raise ValueError("creator_key exceeds 256 characters")

    incoming_aliases = _parse_str_list_json(raw.get("alias_keys_json") or raw.get("alias_keys"))
    all_incoming_aliases = [*key_aliases, *incoming_aliases]
    if raw_ck and raw_ck != creator_key:
        all_incoming_aliases.append(raw_ck)

    existing_row = _find_creator_row(conn, creator_key, alias_index=alias_index)
    if existing_row is None and raw_ck and raw_ck != creator_key:
        existing_row = _find_creator_row(conn, raw_ck, alias_index=alias_index)

    # Canonicalize canonical_creator_key if provided
    raw_canon_ck = str(raw.get("canonical_creator_key") or "").strip()
    canon_ck_norm, _ = canonicalize_radar_key(raw_canon_ck, platform) if raw_canon_ck else ("", [])

    raw_profile = _sanitize_url(raw.get("profile_url"))
    raw_avatar = _sanitize_url(raw.get("avatar_url"))
    bio = str(raw.get("bio") or "").strip()[:1000]
    discovery_note = str(raw.get("discovery_note") or "").strip()[:1000]
    watch_group_in = str(raw.get("watch_group") or "").strip()[:64]
    watch_role_in = str(raw.get("watch_role") or "").strip()[:32]
    dedup_status_in = str(raw.get("dedup_status") or "").strip()[:32]
    current_fans_has = any(k in raw and _safe_optional_int(raw.get(k)) is not None for k in ("current_fans", "fans_count", "followers"))
    current_fans = _first_positive_or_present_int(raw, "current_fans", "fans_count", "followers")
    initial_fans = max(0, _safe_int(raw.get("initial_fans"), current_fans))
    has_follows = any(k in raw and _safe_optional_int(raw.get(k)) is not None for k in ("follows_count", "following_count"))
    follows_count = _first_positive_or_present_int(raw, "follows_count", "following_count")
    delta_1d = _safe_optional_int(raw.get("delta_fans_1d"))
    delta_7d = _safe_optional_int(raw.get("delta_fans_7d"))
    has_total_likes = any(k in raw and _safe_optional_int(raw.get(k)) is not None for k in ("total_likes", "total_favorited"))
    total_likes = _first_positive_or_present_int(raw, "total_likes", "total_favorited")
    has_works_count = any(k in raw and _safe_optional_int(raw.get(k)) is not None for k in ("works_count", "work_count"))
    works_count = _first_positive_or_present_int(raw, "works_count", "work_count")

    has_pinned = ("pinned" in raw and raw.get("pinned") is not None) or ("is_pinned" in raw and raw.get("is_pinned") is not None)
    pinned_in = _safe_bool_int(raw.get("pinned", raw.get("is_pinned")), 0)
    has_active = ("active" in raw and raw.get("active") is not None) or ("is_active" in raw and raw.get("is_active") is not None)
    active_in = _safe_bool_int(raw.get("active", raw.get("is_active")), 1)

    manual_edited_in = _safe_bool_int(raw.get("manual_edited"), 0)
    manual_override_at_in = str(raw.get("manual_override_at") or "").strip()
    edited_fields_in = _parse_str_list_json(raw.get("user_edited_fields_json"))
    last_synced_at = str(raw.get("last_synced_at") or "").strip()
    fans_synced_at = str(raw.get("fans_synced_at") or "").strip()
    updated_at = str(raw.get("updated_at") or "").strip() or now

    meta_info = {
        "wechat_normalized": wechat_normalized or (raw_ck.startswith("wechat_mp:")),
        "alias_merged": False,
        "preserved_manual_edit": False,
    }

    if existing_row is None:
        if not raw_nick:
            raise ValueError("Creator 'nickname' is required")
        init_edited = edited_fields_in
        if mode == "manual":
            manual_keys = {
                k
                for k in (
                    "pinned",
                    "active",
                    "watch_group",
                    "watch_role",
                    "nickname",
                    "profile_url",
                    "bio",
                    "avatar_url",
                    "current_fans",
                    "follows_count",
                    "total_likes",
                    "works_count",
                    "discovery_note",
                )
                if k in raw
            }
            if current_fans_has:
                manual_keys.add("current_fans")
            if has_follows:
                manual_keys.add("follows_count")
            if has_total_likes:
                manual_keys.add("total_likes")
            if has_works_count:
                manual_keys.add("works_count")
            init_edited = sorted(set(init_edited) | manual_keys)
            manual_edited_in = 1
            manual_override_at_in = manual_override_at_in or now
        elif edited_fields_in or manual_override_at_in:
            manual_edited_in = 1

        alias_json = _merge_str_lists(all_incoming_aliases)
        conn.execute(
            """
            INSERT INTO radar_creators (
                creator_key, platform, creator_id, handle_token, nickname, profile_url, bio, avatar_url,
                watch_group, watch_role, current_fans, initial_fans, follows_count, delta_fans_1d, delta_fans_7d,
                total_likes, works_count, pinned, active, canonical_creator_key, dedup_status, alias_keys_json,
                discovery_note, manual_edited, manual_override_at, user_edited_fields_json,
                last_synced_at, fans_synced_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                creator_key,
                platform,
                creator_id,
                handle_token,
                raw_nick,
                raw_profile,
                bio,
                raw_avatar,
                watch_group_in or "默认观测",
                watch_role_in or "benchmark",
                current_fans,
                initial_fans,
                follows_count,
                delta_1d,
                delta_7d,
                total_likes,
                works_count,
                pinned_in if has_pinned else 0,
                active_in if has_active else 1,
                canon_ck_norm,
                dedup_status_in or "primary",
                alias_json,
                discovery_note,
                manual_edited_in,
                manual_override_at_in,
                _merge_str_lists(init_edited),
                last_synced_at,
                fans_synced_at,
                updated_at,
            ),
        )
        if alias_index is not None:
            for ak in all_incoming_aliases:
                if ak:
                    alias_index[ak] = creator_key
        if not return_row:
            return None, True, meta_info
        row = conn.execute("SELECT * FROM radar_creators WHERE creator_key = ?", (creator_key,)).fetchone()
        return dict(row), True, meta_info

    # --- Existing creator update (merge carefully!) ---
    ex = dict(existing_row)
    target_key = str(ex["creator_key"])
    if target_key != creator_key:
        # Migrate legacy key (e.g., wechat_mp:X) to canonical key if needed
        if target_key.startswith("wechat_mp:") and creator_key.startswith("wechat:"):
            all_incoming_aliases.append(target_key)
            conn.execute("UPDATE radar_videos SET creator_key = ? WHERE creator_key = ?", (creator_key, target_key))
            conn.execute("UPDATE radar_creators SET creator_key = ? WHERE creator_key = ?", (creator_key, target_key))
            target_key = creator_key
        meta_info["alias_merged"] = True
    elif raw_ck and raw_ck != target_key:
        meta_info["alias_merged"] = True

    existing_edited = _parse_str_list_json(ex.get("user_edited_fields_json"))
    existing_manual = _safe_bool_int(ex.get("manual_edited"), 0)
    protected: set[str] = set(existing_edited)
    if existing_manual and not protected:
        protected = set(_CREATOR_MANUAL_DEFAULT_PROTECTED)

    if mode == "manual":
        new_edited = set(existing_edited)
        next_nick = raw_nick if ("nickname" in raw and raw_nick) else str(ex["nickname"])
        next_profile = raw_profile if "profile_url" in raw else str(ex.get("profile_url") or "")
        next_bio = bio if "bio" in raw else str(ex.get("bio") or "")
        next_avatar = raw_avatar if "avatar_url" in raw else str(ex.get("avatar_url") or "")
        next_disc = discovery_note if "discovery_note" in raw else str(ex.get("discovery_note") or "")
        next_wg = (watch_group_in or "默认观测") if "watch_group" in raw else str(ex.get("watch_group") or "默认观测")
        next_wr = (watch_role_in or "benchmark") if "watch_role" in raw else str(ex.get("watch_role") or "benchmark")
        next_fans = current_fans if current_fans_has else _safe_int(ex.get("current_fans"), 0)
        next_follows = follows_count if has_follows else _safe_int(ex.get("follows_count"), 0)
        next_likes = total_likes if has_total_likes else _safe_int(ex.get("total_likes"), 0)
        next_works = works_count if has_works_count else _safe_int(ex.get("works_count"), 0)
        next_pinned = pinned_in if has_pinned else _safe_bool_int(ex.get("pinned"), 0)
        next_active = active_in if has_active else _safe_bool_int(ex.get("active"), 1)
        for field_name, flag in (
            ("nickname", "nickname" in raw and bool(raw_nick)),
            ("profile_url", "profile_url" in raw),
            ("bio", "bio" in raw),
            ("avatar_url", "avatar_url" in raw),
            ("discovery_note", "discovery_note" in raw),
            ("watch_group", "watch_group" in raw),
            ("watch_role", "watch_role" in raw),
            ("current_fans", current_fans_has),
            ("follows_count", has_follows),
            ("total_likes", has_total_likes),
            ("works_count", has_works_count),
            ("pinned", has_pinned),
            ("active", has_active),
        ):
            if flag:
                new_edited.add(field_name)
        next_manual = 1
        next_manual_at = now
        next_edited_json = _merge_str_lists(sorted(new_edited))
    else:
        # Incremental import mode: NEVER clobber locally edited fields and NEVER wipe existing non-empty values!
        def _keep_or_update_text(field: str, incoming_val: str) -> str:
            cur_val = str(ex.get(field) or "")
            if field in protected:
                if incoming_val and incoming_val != cur_val:
                    meta_info["preserved_manual_edit"] = True
                return cur_val
            return incoming_val if incoming_val else cur_val

        next_nick = _keep_or_update_text("nickname", raw_nick) or str(ex["nickname"])
        next_profile = _keep_or_update_text("profile_url", raw_profile)
        next_bio = _keep_or_update_text("bio", bio)
        next_avatar = _keep_or_update_text("avatar_url", raw_avatar)
        next_disc = _keep_or_update_text("discovery_note", discovery_note)
        next_wg = _keep_or_update_text("watch_group", watch_group_in) or "默认观测"
        next_wr = _keep_or_update_text("watch_role", watch_role_in) or "benchmark"

        if "current_fans" in protected or "follower_count" in protected:
            next_fans = _safe_int(ex.get("current_fans"), 0)
            if current_fans_has and current_fans != next_fans:
                meta_info["preserved_manual_edit"] = True
        else:
            cur_f = _safe_int(ex.get("current_fans"), 0)
            next_fans = current_fans if (current_fans > 0 or cur_f == 0) else cur_f

        cur_follows = _safe_int(ex.get("follows_count"), 0)
        if "follows_count" in protected or "following_count" in protected:
            next_follows = cur_follows
            if has_follows and follows_count != cur_follows:
                meta_info["preserved_manual_edit"] = True
        else:
            next_follows = max(cur_follows, follows_count)

        cur_likes = _safe_int(ex.get("total_likes"), 0)
        if "total_likes" in protected or "total_favorited" in protected:
            next_likes = cur_likes
            if has_total_likes and total_likes != cur_likes:
                meta_info["preserved_manual_edit"] = True
        else:
            next_likes = max(cur_likes, total_likes)

        cur_works = _safe_int(ex.get("works_count"), 0)
        if "works_count" in protected or "work_count" in protected:
            next_works = cur_works
            if has_works_count and works_count != cur_works:
                meta_info["preserved_manual_edit"] = True
        else:
            next_works = max(cur_works, works_count)

        if "pinned" in protected:
            next_pinned = _safe_bool_int(ex.get("pinned"), 0)
            if has_pinned and pinned_in != next_pinned:
                meta_info["preserved_manual_edit"] = True
        else:
            next_pinned = pinned_in if has_pinned else _safe_bool_int(ex.get("pinned"), 0)

        if "active" in protected:
            next_active = _safe_bool_int(ex.get("active"), 1)
            if has_active and active_in != next_active:
                meta_info["preserved_manual_edit"] = True
        else:
            next_active = active_in if has_active else _safe_bool_int(ex.get("active"), 1)

        next_manual = 1 if (existing_manual or manual_edited_in or bool(edited_fields_in)) else 0
        next_manual_at = str(ex.get("manual_override_at") or "") or manual_override_at_in
        next_edited_json = _merge_str_lists(existing_edited, edited_fields_in)

    next_cid = creator_id or str(ex.get("creator_id") or "")
    next_handle = handle_token or str(ex.get("handle_token") or "")
    next_init_fans = _safe_int(ex.get("initial_fans"), 0) or initial_fans
    next_d1 = delta_1d if delta_1d is not None else _safe_optional_int(ex.get("delta_fans_1d"))
    next_d7 = delta_7d if delta_7d is not None else _safe_optional_int(ex.get("delta_fans_7d"))
    next_canon_ck = canon_ck_norm or str(ex.get("canonical_creator_key") or "")
    cur_dedup = str(ex.get("dedup_status") or "primary")
    next_dedup = dedup_status_in if (dedup_status_in and (dedup_status_in != "primary" or not cur_dedup)) else cur_dedup
    next_aliases_json = _merge_str_lists(_parse_str_list_json(ex.get("alias_keys_json")), all_incoming_aliases)
    next_last_synced = last_synced_at or str(ex.get("last_synced_at") or "")
    next_fans_synced = fans_synced_at or str(ex.get("fans_synced_at") or "")

    conn.execute(
        """
        UPDATE radar_creators SET
            platform = ?, creator_id = ?, handle_token = ?, nickname = ?, profile_url = ?, bio = ?,
            avatar_url = ?, watch_group = ?, watch_role = ?, current_fans = ?, initial_fans = ?,
            follows_count = ?, delta_fans_1d = ?, delta_fans_7d = ?, total_likes = ?, works_count = ?,
            pinned = ?, active = ?, canonical_creator_key = ?, dedup_status = ?, alias_keys_json = ?,
            discovery_note = ?, manual_edited = ?, manual_override_at = ?, user_edited_fields_json = ?,
            last_synced_at = ?, fans_synced_at = ?, updated_at = ?
        WHERE creator_key = ?
        """,
        (
            platform,
            next_cid,
            next_handle,
            next_nick,
            next_profile,
            next_bio,
            next_avatar,
            next_wg,
            next_wr,
            next_fans,
            next_init_fans,
            next_follows,
            next_d1,
            next_d7,
            next_likes,
            next_works,
            next_pinned,
            next_active,
            next_canon_ck,
            next_dedup,
            next_aliases_json,
            next_disc,
            next_manual,
            next_manual_at,
            next_edited_json,
            next_last_synced,
            next_fans_synced,
            updated_at,
            target_key,
        ),
    )
    if alias_index is not None:
        for ak in _parse_str_list_json(next_aliases_json):
            alias_index[ak] = target_key
    if not return_row:
        return None, False, meta_info
    row = conn.execute("SELECT * FROM radar_creators WHERE creator_key = ?", (target_key,)).fetchone()
    return dict(row), False, meta_info


def _upsert_video_in_conn(
    conn: sqlite3.Connection,
    raw: dict[str, Any],
    now: str,
    *,
    favorite_item_id: int | None = None,
    force_in_favorites: int | None = None,
    legacy_in_favorites: int | None = None,
    legacy_fav_status: str | None = None,
    alias_index: dict[str, str] | None = None,
    return_row: bool = True,
) -> tuple[dict[str, Any] | None, bool, dict[str, Any]]:
    """Upsert a radar video with alias normalization and preservation of richer historical Markdown & user notes."""
    if not isinstance(raw, dict):
        raise ValueError("Video entry must be an object")

    raw_platform = str(raw.get("platform") or "").strip()
    platform = normalize_radar_platform(raw_platform)
    wechat_normalized = raw_platform.lower() in ("wechat_mp", "wechat-mp", "gzh", "公众号", "微信公众号")

    title = str(raw.get("title") or "").strip()
    if not title:
        raise ValueError("Video 'title' is required")

    raw_ck = str(raw.get("creator_key") or "").strip()
    author_nickname = str(raw.get("author_nickname") or raw.get("author") or "").strip()
    if raw_ck:
        creator_key, _ = canonicalize_radar_key(raw_ck, platform)
    else:
        creator_key = _make_creator_key(platform, "", "", author_nickname or "unknown")

    video_id = str(raw.get("video_id") or "").strip()
    url = _sanitize_url(raw.get("url"))
    raw_vk = str(raw.get("video_key") or "").strip()
    if raw_vk:
        video_key, key_aliases = canonicalize_radar_key(raw_vk, platform)
    else:
        video_key = _make_video_key(platform, video_id, url, creator_key, title)
        key_aliases = []

    if len(video_key) > 256:
        raise ValueError("video_key exceeds 256 characters")

    all_aliases = [*key_aliases, *_parse_str_list_json(raw.get("alias_keys_json") or raw.get("alias_keys"))]
    if raw_vk and raw_vk != video_key:
        all_aliases.append(raw_vk)

    desc = str(raw.get("desc") if raw.get("desc") is not None else (raw.get("description") or "")).strip()[:4000]
    published_at = str(raw.get("published_at") or "").strip()
    published_ts = _safe_int(raw.get("published_ts"), 0)
    if published_ts <= 0 and published_at:
        published_ts = _parse_iso_ts(published_at)
    elif published_ts > 0 and not published_at:
        published_at = datetime.fromtimestamp(published_ts, tz=timezone.utc).replace(microsecond=0).isoformat()

    duration_sec = max(0, _safe_int(raw.get("duration_sec"), 0))
    media_type = str(raw.get("media_type") or "video").strip()[:32] or "video"
    cover_url = _sanitize_url(raw.get("cover_url"))
    likes = max(0, _safe_int(raw.get("likes"), 0))
    collects = max(0, _safe_int(raw.get("collects"), 0))
    comments = max(0, _safe_int(raw.get("comments"), 0))
    shares = max(0, _safe_int(raw.get("shares"), 0))
    views = max(0, _safe_int(raw.get("views"), 0))

    weighted_score = _safe_float(raw.get("weighted_score"), -1.0)
    if weighted_score < 0:
        weighted_score = _compute_weighted_score(likes, collects, comments, shares, views)
    creator_median_score = max(0.0, _safe_float(raw.get("creator_median_score"), 0.0))
    score_ratio = max(0.0, _safe_float(raw.get("score_ratio"), 0.0))
    if score_ratio <= 0 and creator_median_score > 0 and weighted_score > 0:
        score_ratio = round(weighted_score / creator_median_score, 2)
    score_per_fan = max(0.0, _safe_float(raw.get("score_per_fan"), 0.0))
    is_viral = _safe_bool_int(raw.get("is_viral"), 0)
    is_top = _safe_bool_int(raw.get("is_top"), 0)
    viral_tier = str(raw.get("viral_tier") or "").strip()[:32]
    content_type = str(raw.get("content_type") or "").strip()[:64]
    hook_formula = str(raw.get("hook_formula") or "").strip()[:128]
    production_format = str(raw.get("production_format") or "").strip()[:64]
    structure_skeleton = str(raw.get("structure_skeleton") or "").strip()[:2000]
    pain_points_json = str(raw.get("pain_points_json") or "[]").strip() or "[]"
    takeaways_json = str(raw.get("takeaways_json") or "[]").strip() or "[]"
    structured_md = str(raw.get("structured_md") or raw.get("structured_markdown") or "").strip()
    viral_md = str(raw.get("viral_md") or raw.get("viral_markdown") or "").strip()
    raw_transcript_md = str(raw.get("raw_transcript_md") or "").strip()
    user_note = str(raw.get("user_note") or "").strip()
    manual_override_at = str(raw.get("manual_override_at") or "").strip()
    edited_fields = _parse_str_list_json(raw.get("user_edited_fields_json"))
    in_favorites = (
        force_in_favorites
        if force_in_favorites is not None
        else _safe_bool_int(raw.get("in_favorites"), 0)
    )
    legacy_fav_val = (
        _safe_bool_int(legacy_in_favorites, 0)
        if legacy_in_favorites is not None
        else _safe_bool_int(raw.get("legacy_in_favorites"), 0)
    )
    legacy_status_val = (
        str(legacy_fav_status or "").strip()[:32]
        if legacy_fav_status is not None
        else str(raw.get("legacy_fav_status") or "").strip()[:32]
    )
    fetched_at = str(raw.get("fetched_at") or "").strip() or now
    updated_at = str(raw.get("updated_at") or "").strip() or now

    existing_row = _find_video_row(conn, video_key, alias_index=alias_index)
    if existing_row is None and raw_vk and raw_vk != video_key:
        existing_row = _find_video_row(conn, raw_vk, alias_index=alias_index)

    meta_info = {
        "wechat_normalized": wechat_normalized or raw_vk.startswith("wechat_mp:"),
        "alias_merged": False,
    }

    if existing_row is None:
        conn.execute(
            """
            INSERT INTO radar_videos (
                video_key, creator_key, platform, video_id, author_nickname, title, desc, url,
                published_at, published_ts, duration_sec, media_type, cover_url,
                likes, collects, comments, shares, views,
                weighted_score, creator_median_score, score_ratio, score_per_fan,
                is_viral, is_top, viral_tier, content_type, hook_formula, production_format,
                structure_skeleton, pain_points_json, takeaways_json,
                structured_md, viral_md, raw_transcript_md, user_note, alias_keys_json,
                manual_override_at, user_edited_fields_json, favorite_item_id,
                in_favorites, legacy_in_favorites, legacy_fav_status, fetched_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                video_key,
                creator_key,
                platform,
                video_id,
                author_nickname,
                title,
                desc,
                url,
                published_at,
                published_ts,
                duration_sec,
                media_type,
                cover_url,
                likes,
                collects,
                comments,
                shares,
                views,
                weighted_score,
                creator_median_score,
                score_ratio,
                score_per_fan,
                is_viral,
                is_top,
                viral_tier,
                content_type,
                hook_formula,
                production_format,
                structure_skeleton,
                pain_points_json,
                takeaways_json,
                structured_md,
                viral_md,
                raw_transcript_md,
                user_note,
                _merge_str_lists(all_aliases),
                manual_override_at,
                _merge_str_lists(edited_fields),
                favorite_item_id,
                in_favorites,
                legacy_fav_val,
                legacy_status_val,
                fetched_at,
                updated_at,
            ),
        )
        if alias_index is not None:
            for ak in all_aliases:
                if ak:
                    alias_index[ak] = video_key
        if not return_row:
            return None, True, meta_info
        row = conn.execute("SELECT * FROM radar_videos WHERE video_key = ?", (video_key,)).fetchone()
        return dict(row), True, meta_info

    ex = dict(existing_row)
    target_key = str(ex["video_key"])
    if target_key != video_key:
        if target_key.startswith("wechat_mp:") and video_key.startswith("wechat:"):
            all_aliases.append(target_key)
            conn.execute("UPDATE radar_videos SET video_key = ? WHERE video_key = ?", (video_key, target_key))
            if _has_table(conn, "radar_deconstructions"):
                conn.execute("UPDATE radar_deconstructions SET video_key = ? WHERE video_key = ?", (video_key, target_key))
            if _has_table(conn, "radar_references"):
                conn.execute("UPDATE radar_references SET linked_video_key = ? WHERE linked_video_key = ?", (video_key, target_key))
            for chat_tbl in ("item_chat_sessions", "item_chat_messages"):
                if _has_table(conn, chat_tbl) and "radar_video_key" in _table_columns(conn, chat_tbl):
                    conn.execute(f"UPDATE {chat_tbl} SET radar_video_key = ? WHERE radar_video_key = ?", (video_key, target_key))
            target_key = video_key
        meta_info["alias_merged"] = True
    elif raw_vk and raw_vk != target_key:
        meta_info["alias_merged"] = True

    ex_in_fav = _safe_bool_int(ex.get("in_favorites"), 0)
    if force_in_favorites is not None:
        # Respect an active iClip favorite if already linked locally, else use reconciled value
        next_in_fav = 1 if (ex_in_fav == 1 and ex.get("favorite_item_id")) else force_in_favorites
    else:
        next_in_fav = max(ex_in_fav, in_favorites)
    next_fav_item_id = favorite_item_id if favorite_item_id is not None else ex.get("favorite_item_id")
    ex_legacy_fav = _safe_bool_int(ex.get("legacy_in_favorites"), 0)
    next_legacy_fav = max(ex_legacy_fav, legacy_fav_val)
    ex_legacy_status = str(ex.get("legacy_fav_status") or "").strip()
    if next_in_fav == 1 and next_legacy_fav == 1:
        next_legacy_status = "linked"
    elif legacy_status_val:
        next_legacy_status = legacy_status_val
    else:
        next_legacy_status = ex_legacy_status

    def _keep_longer_md(field: str, incoming: str) -> str:
        cur = str(ex.get(field) or "")
        if not incoming:
            return cur
        if not cur:
            return incoming
        return incoming if len(incoming) > len(cur) else cur

    next_edited_list = _parse_str_list_json(ex.get("user_edited_fields_json"))
    if "user_note" in next_edited_list:
        next_user_note = str(ex.get("user_note") or "")
    else:
        next_user_note = str(ex.get("user_note") or "") or user_note
    next_aliases = _merge_str_lists(_parse_str_list_json(ex.get("alias_keys_json")), all_aliases)
    next_edited = _merge_str_lists(next_edited_list, edited_fields)

    conn.execute(
        """
        UPDATE radar_videos SET
            creator_key = ?,
            platform = ?,
            video_id = CASE WHEN ? != '' THEN ? ELSE video_id END,
            author_nickname = CASE WHEN ? != '' THEN ? ELSE author_nickname END,
            title = ?,
            desc = CASE WHEN LENGTH(?) >= LENGTH(desc) THEN ? ELSE desc END,
            url = CASE WHEN ? != '' THEN ? ELSE url END,
            published_at = CASE WHEN ? != '' THEN ? ELSE published_at END,
            published_ts = CASE WHEN ? > 0 THEN ? ELSE published_ts END,
            duration_sec = MAX(?, duration_sec),
            media_type = CASE WHEN ? != '' THEN ? ELSE media_type END,
            cover_url = CASE WHEN ? != '' THEN ? ELSE cover_url END,
            likes = MAX(?, likes),
            collects = MAX(?, collects),
            comments = MAX(?, comments),
            shares = MAX(?, shares),
            views = MAX(?, views),
            weighted_score = CASE WHEN ? > 0 THEN ? ELSE weighted_score END,
            creator_median_score = CASE WHEN ? > 0 THEN ? ELSE creator_median_score END,
            score_ratio = CASE WHEN ? > 0 THEN ? ELSE score_ratio END,
            score_per_fan = CASE WHEN ? > 0 THEN ? ELSE score_per_fan END,
            is_viral = MAX(?, is_viral),
            is_top = MAX(?, is_top),
            viral_tier = CASE WHEN ? != '' THEN ? ELSE viral_tier END,
            content_type = CASE WHEN ? != '' THEN ? ELSE content_type END,
            hook_formula = CASE WHEN ? != '' THEN ? ELSE hook_formula END,
            production_format = CASE WHEN ? != '' THEN ? ELSE production_format END,
            structure_skeleton = CASE WHEN ? != '' THEN ? ELSE structure_skeleton END,
            pain_points_json = CASE WHEN ? NOT IN ('', '[]') THEN ? ELSE pain_points_json END,
            takeaways_json = CASE WHEN ? NOT IN ('', '[]') THEN ? ELSE takeaways_json END,
            structured_md = ?,
            viral_md = ?,
            raw_transcript_md = ?,
            user_note = ?,
            alias_keys_json = ?,
            manual_override_at = CASE WHEN manual_override_at != '' THEN manual_override_at ELSE ? END,
            user_edited_fields_json = ?,
            favorite_item_id = ?,
            in_favorites = ?,
            legacy_in_favorites = ?,
            legacy_fav_status = ?,
            fetched_at = CASE WHEN ? != '' THEN ? ELSE fetched_at END,
            updated_at = ?
        WHERE video_key = ?
        """,
        (
            creator_key,
            platform,
            video_id, video_id,
            author_nickname, author_nickname,
            title,
            desc, desc,
            url, url,
            published_at, published_at,
            published_ts, published_ts,
            duration_sec,
            media_type, media_type,
            cover_url, cover_url,
            likes, collects, comments, shares, views,
            weighted_score, weighted_score,
            creator_median_score, creator_median_score,
            score_ratio, score_ratio,
            score_per_fan, score_per_fan,
            is_viral, is_top,
            viral_tier, viral_tier,
            content_type, content_type,
            hook_formula, hook_formula,
            production_format, production_format,
            structure_skeleton, structure_skeleton,
            pain_points_json, pain_points_json,
            takeaways_json, takeaways_json,
            _keep_longer_md("structured_md", structured_md),
            _keep_longer_md("viral_md", viral_md),
            _keep_longer_md("raw_transcript_md", raw_transcript_md),
            next_user_note,
            next_aliases,
            manual_override_at,
            next_edited,
            next_fav_item_id,
            next_in_fav,
            next_legacy_fav,
            next_legacy_status,
            fetched_at, fetched_at,
            updated_at,
            target_key,
        ),
    )
    if alias_index is not None:
        for ak in _parse_str_list_json(next_aliases):
            alias_index[ak] = target_key
    if not return_row:
        return None, False, meta_info
    row = conn.execute("SELECT * FROM radar_videos WHERE video_key = ?", (target_key,)).fetchone()
    return dict(row), False, meta_info


def upsert_radar_creator(storage: Storage, payload: dict[str, Any], *, mode: str = "manual") -> dict[str, Any]:
    """Create or update a single watched radar creator (manual edits are recorded as protected overrides)."""
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a JSON object")
    if "profile_url" in payload and str(payload["profile_url"] or "").strip():
        if not is_safe_http_url(str(payload["profile_url"]).strip()):
            raise ValueError("profile_url must be a valid public HTTP(S) URL")
    now = utc_now()
    with storage.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        creator, created, _ = _upsert_creator_in_conn(conn, payload, now, mode=mode)
    return {"creator": creator, "created": created}


def update_radar_creator(storage: Storage, creator_key: str, updates: dict[str, Any]) -> dict[str, Any]:
    """Patch pinned / active / watch_group / watch_role / nickname / bio / fans on an existing creator.

    Records every modified field in `user_edited_fields_json` and sets `manual_edited = 1` so future
    incremental syncs preserve the user's explicit overrides.
    """
    clean_key = (creator_key or "").strip()
    if not clean_key:
        raise ValueError("creator_key is required")
    if not isinstance(updates, dict) or not updates:
        raise ValueError("Update payload must be a non-empty object")

    allowed = {
        "pinned",
        "active",
        "watch_group",
        "watch_role",
        "nickname",
        "profile_url",
        "bio",
        "discovery_note",
        "current_fans",
        "delta_fans_1d",
        "delta_fans_7d",
    }
    unknown = set(updates.keys()) - allowed
    if unknown:
        raise ValueError(f"Unsupported creator field(s): {', '.join(sorted(unknown))}")

    sets: list[str] = []
    params: list[Any] = []
    edited_now: list[str] = []
    if "pinned" in updates:
        sets.append("pinned = ?")
        params.append(_safe_bool_int(updates["pinned"], 0))
        edited_now.append("pinned")
    if "active" in updates:
        sets.append("active = ?")
        params.append(_safe_bool_int(updates["active"], 1))
        edited_now.append("active")
    if "watch_group" in updates:
        if not isinstance(updates["watch_group"], str):
            raise ValueError("watch_group must be text")
        sets.append("watch_group = ?")
        params.append(updates["watch_group"].strip()[:64] or "默认观测")
        edited_now.append("watch_group")
    if "watch_role" in updates:
        if not isinstance(updates["watch_role"], str):
            raise ValueError("watch_role must be text")
        sets.append("watch_role = ?")
        params.append(updates["watch_role"].strip()[:32] or "benchmark")
        edited_now.append("watch_role")
    if "nickname" in updates:
        if not isinstance(updates["nickname"], str) or not updates["nickname"].strip():
            raise ValueError("nickname must be non-empty text")
        sets.append("nickname = ?")
        params.append(updates["nickname"].strip()[:128])
        edited_now.append("nickname")
    if "profile_url" in updates:
        if not isinstance(updates["profile_url"], str):
            raise ValueError("profile_url must be text")
        pu = updates["profile_url"].strip()
        if pu and not is_safe_http_url(pu):
            raise ValueError("profile_url must be a valid HTTP(S) URL")
        sets.append("profile_url = ?")
        params.append(pu)
        edited_now.append("profile_url")
    if "bio" in updates:
        if not isinstance(updates["bio"], str):
            raise ValueError("bio must be text")
        sets.append("bio = ?")
        params.append(updates["bio"].strip()[:1000])
        edited_now.append("bio")
    if "discovery_note" in updates:
        if not isinstance(updates["discovery_note"], str):
            raise ValueError("discovery_note must be text")
        sets.append("discovery_note = ?")
        params.append(updates["discovery_note"].strip()[:1000])
        edited_now.append("discovery_note")
    if "current_fans" in updates:
        sets.append("current_fans = ?")
        params.append(max(0, _safe_int(updates["current_fans"], 0)))
        edited_now.append("current_fans")
    if "delta_fans_1d" in updates:
        sets.append("delta_fans_1d = ?")
        params.append(_safe_optional_int(updates["delta_fans_1d"]))
    if "delta_fans_7d" in updates:
        sets.append("delta_fans_7d = ?")
        params.append(_safe_optional_int(updates["delta_fans_7d"]))

    now = utc_now()
    with storage.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = _find_creator_row(conn, clean_key)
        if not existing:
            raise KeyError(f"Radar creator '{clean_key}' not found")
        target_key = str(existing["creator_key"])
        prev_edited = _parse_str_list_json(existing["user_edited_fields_json"])
        merged_edited = _merge_str_lists(prev_edited, edited_now)
        sets.extend(["manual_edited = 1", "manual_override_at = ?", "user_edited_fields_json = ?", "updated_at = ?"])
        params.extend([now, merged_edited, now, target_key])
        conn.execute(f"UPDATE radar_creators SET {', '.join(sets)} WHERE creator_key = ?", params)
        row = conn.execute("SELECT * FROM radar_creators WHERE creator_key = ?", (target_key,)).fetchone()
    return {"creator": dict(row)}


def _insert_sync_run(
    conn: sqlite3.Connection,
    *,
    platform: str,
    trigger: str,
    status: str,
    creators_checked: int,
    videos_added: int,
    videos_updated: int,
    message: str,
    started_at: str,
    finished_at: str,
) -> dict[str, Any]:
    cur = conn.execute(
        """
        INSERT INTO radar_sync_runs (
            platform, trigger, status, creators_checked, videos_added, videos_updated,
            message, started_at, finished_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            platform,
            trigger,
            status,
            max(0, int(creators_checked)),
            max(0, int(videos_added)),
            max(0, int(videos_updated)),
            str(message or "")[:500],
            started_at,
            finished_at,
        ),
    )
    row = conn.execute("SELECT * FROM radar_sync_runs WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def import_radar_payload(storage: Storage, payload: dict[str, Any]) -> dict[str, Any]:
    """Idempotently import creators, videos, optional deconstructions/references, and a sync_run record."""
    if not isinstance(payload, dict):
        raise ValueError("Import payload must be a JSON object")
    creators_raw = payload.get("creators") or []
    videos_raw = payload.get("videos") or []
    decons_raw = payload.get("deconstructions") or []
    refs_raw = payload.get("references") or []
    sync_run_raw = payload.get("sync_run")

    if not isinstance(creators_raw, list):
        raise ValueError("Field 'creators' must be a list")
    if not isinstance(videos_raw, list):
        raise ValueError("Field 'videos' must be a list")
    if not isinstance(decons_raw, list):
        raise ValueError("Field 'deconstructions' must be a list")
    if not isinstance(refs_raw, list):
        raise ValueError("Field 'references' must be a list")
    if sync_run_raw is not None and not isinstance(sync_run_raw, dict):
        raise ValueError("Field 'sync_run' must be an object")

    started_at = utc_now()
    creators_upserted = 0
    videos_added = 0
    videos_updated = 0
    decons_upserted = 0
    refs_upserted = 0

    with storage.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        c_aliases = _load_alias_index(conn, "radar_creators", "creator_key")
        v_aliases = _load_alias_index(conn, "radar_videos", "video_key")
        for c in creators_raw:
            _upsert_creator_in_conn(conn, c, started_at, mode="import", alias_index=c_aliases, return_row=False)
            creators_upserted += 1
        for v in videos_raw:
            _, created, _ = _upsert_video_in_conn(conn, v, started_at, alias_index=v_aliases, return_row=False)
            if created:
                videos_added += 1
            else:
                videos_updated += 1
        if decons_raw or refs_raw:
            by_canon, by_mid = _build_iclip_items_index(conn)
            known_v_by_url = {
                canonicalize_url(str(r[1]).strip()): str(r[0])
                for r in conn.execute("SELECT video_key, url FROM radar_videos WHERE url LIKE 'http%'").fetchall()
            }
            for d in decons_raw:
                if not isinstance(d, dict):
                    raise ValueError("Each deconstruction entry must be an object")
                plat = normalize_radar_platform(d.get("source_platform") or d.get("platform"))
                raw_vk = str(d.get("video_key") or "").strip()
                canon_vk, _ = canonicalize_radar_key(raw_vk, plat) if raw_vk else ("", [])
                src_u = _sanitize_url(d.get("source_url") or d.get("url"))
                canon_u = canonicalize_url(src_u) if src_u else ""
                if not canon_vk and canon_u in known_v_by_url:
                    canon_vk = known_v_by_url[canon_u]
                mk, mid_item = _match_iclip_item(by_canon, by_mid, url=src_u, video_id=(canon_vk.split(":", 1)[1] if ":" in canon_vk else ""))
                linked_item = mid_item if mk in ("active_url", "active_id") else None
                _upsert_deconstruction_in_conn(
                    conn,
                    d,
                    video_key_norm=canon_vk,
                    canonical_url=canon_u,
                    linked_item_id=linked_item,
                    now=started_at,
                )
                decons_upserted += 1
            for rf in refs_raw:
                if not isinstance(rf, dict):
                    raise ValueError("Each reference entry must be an object")
                src_u = _sanitize_url(rf.get("source_url") or rf.get("url"))
                canon_u = canonicalize_url(src_u) if src_u else ""
                mk, mid_item = _match_iclip_item(by_canon, by_mid, url=src_u)
                linked_item = mid_item if mk in ("active_url", "active_id") else None
                linked_vkey = known_v_by_url.get(canon_u, "") if canon_u else ""
                _upsert_reference_in_conn(
                    conn,
                    rf,
                    canonical_url=canon_u,
                    linked_item_id=linked_item,
                    linked_video_key=linked_vkey,
                    now=started_at,
                )
                refs_upserted += 1

        finished_at = utc_now()
        sr = sync_run_raw or {}
        run_row = _insert_sync_run(
            conn,
            platform=str(sr.get("platform") or "all").strip() or "all",
            trigger=str(sr.get("trigger") or "http_import").strip() or "http_import",
            status=str(sr.get("status") or "ok").strip() or "ok",
            creators_checked=_safe_int(sr.get("creators_checked"), creators_upserted),
            videos_added=_safe_int(sr.get("videos_added"), videos_added),
            videos_updated=_safe_int(sr.get("videos_updated"), videos_updated),
            message=str(sr.get("message") or f"Imported {creators_upserted} creators, {videos_added + videos_updated} videos"),
            started_at=str(sr.get("started_at") or started_at),
            finished_at=str(sr.get("finished_at") or finished_at),
        )

    overview = get_radar_overview(storage)
    return {
        "creators_upserted": creators_upserted,
        "videos_upserted": videos_added + videos_updated,
        "videos_added": videos_added,
        "videos_updated": videos_updated,
        "deconstructions_upserted": decons_upserted,
        "references_upserted": refs_upserted,
        "today_videos": overview["today_videos"],
        "sync_run": run_row,
    }


def _compute_snapshot_deltas(src_conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Compute latest fans, delta_fans_1d, and delta_fans_7d per canonical creator_key from creator_daily_snapshots."""
    tables = {
        str(r["name"])
        for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    if "creator_daily_snapshots" not in tables:
        return {}

    cols = {
        str(r["name"])
        for r in src_conn.execute("PRAGMA table_info(creator_daily_snapshots)").fetchall()
    }
    key_col = "creator_key" if "creator_key" in cols else None
    date_col = next((c for c in ("snapshot_date", "recorded_at", "date", "created_at") if c in cols), None)
    fans_col = next((c for c in ("fans_count", "current_fans", "fans", "followers") if c in cols), None)
    if not key_col or not date_col or not fans_col:
        return {}

    has_d1 = "delta_fans_1d" in cols
    has_d7 = "delta_fans_7d" in cols
    extra = f", {('delta_fans_1d' if has_d1 else 'NULL')} AS d1, {('delta_fans_7d' if has_d7 else 'NULL')} AS d7"
    rows = src_conn.execute(
        f"SELECT {key_col} AS ck, {date_col} AS dt, {fans_col} AS fans{extra} FROM creator_daily_snapshots ORDER BY {key_col} ASC, {date_col} ASC"
    ).fetchall()

    series: dict[str, list[tuple[datetime, int, int | None, int | None]]] = {}
    for r in rows:
        raw_ck = str(r["ck"] or "").strip()
        if not raw_ck:
            continue
        ck, _ = canonicalize_radar_key(raw_ck)
        ts = _parse_iso_ts(str(r["dt"] or ""))
        if ts <= 0:
            continue
        fans = _safe_optional_int(r["fans"])
        if fans is None or fans < 0:
            continue
        series.setdefault(ck, []).append(
            (datetime.fromtimestamp(ts, tz=timezone.utc), fans, _safe_optional_int(r["d1"]), _safe_optional_int(r["d7"]))
        )

    deltas: dict[str, dict[str, Any]] = {}
    for ck, pts in series.items():
        if not pts:
            continue
        pts.sort(key=lambda pair: pair[0])
        latest_dt, latest_fans, latest_d1, latest_d7 = pts[-1]

        def _find_baseline(days_back: int, max_window_days: int) -> int | None:
            target_dt = latest_dt - timedelta(days=days_back)
            earliest_dt = latest_dt - timedelta(days=max_window_days)
            candidates = [p for p in pts[:-1] if earliest_dt <= p[0] <= target_dt]
            if candidates:
                return candidates[-1][1]
            older = [p for p in pts[:-1] if p[0] < latest_dt - timedelta(hours=max(12, days_back * 12))]
            if older:
                older.sort(key=lambda p: abs((target_dt - p[0]).total_seconds()))
                return older[0][1]
            return None

        base_1d = _find_baseline(1, 3)
        base_7d = _find_baseline(7, 14)
        computed_1d = (latest_fans - base_1d) if base_1d is not None else latest_d1
        computed_7d = (latest_fans - base_7d) if base_7d is not None else latest_d7
        deltas[ck] = {
            "latest_fans": latest_fans,
            "delta_fans_1d": computed_1d,
            "delta_fans_7d": computed_7d,
            "fans_synced_at": latest_dt.replace(microsecond=0).isoformat(),
        }
    return deltas


def _open_readonly_sqlite(source_path: str | Path) -> sqlite3.Connection:
    try:
        src_path = validate_no_symlink_chain(source_path, require_regular_file=True)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"Source SQLite file not found: {source_path}") from exc
    st_l = os.lstat(src_path)
    if not stat.S_ISREG(st_l.st_mode):
        raise ValueError(f"Source SQLite path must be a regular file: {source_path}")
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    fd = os.open(os.fspath(src_path), flags)
    try:
        st_f = os.fstat(fd)
        if not stat.S_ISREG(st_f.st_mode):
            raise ValueError(f"Source SQLite path must be a regular file: {source_path}")
        if st_l.st_ino and st_f.st_ino and (st_l.st_ino != st_f.st_ino or st_l.st_dev != st_f.st_dev):
            raise ValueError(f"Source SQLite file changed during validation: {source_path}")
    finally:
        os.close(fd)
    src_uri = f"{src_path.as_uri()}?mode=ro"
    conn = sqlite3.connect(src_uri, uri=True, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON;")
    conn.execute("PRAGMA busy_timeout=15000;")
    return conn


def import_radar_from_sqlite(storage: Storage, source_path: str | Path) -> dict[str, Any]:
    """Read-only import from any compatible external SQLite database (?mode=ro) into iClip Radar tables.

    Preserves manual local edits (`user_edited_fields_json` / `manual_edited`), unifies `wechat_mp` -> `wechat`,
    and backfills 1d/7d fan deltas from `creator_daily_snapshots`.
    """
    started_at = utc_now()
    src_conn = _open_readonly_sqlite(source_path)
    try:
        tables = {
            str(r["name"])
            for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }

        creator_table = "watchlist_creators" if "watchlist_creators" in tables else (
            "radar_creators" if "radar_creators" in tables else None
        )
        video_table = "creator_videos" if "creator_videos" in tables else (
            "radar_videos" if "radar_videos" in tables else None
        )
        if not creator_table and not video_table:
            raise ValueError(
                "Source SQLite has neither watchlist_creators/radar_creators nor creator_videos/radar_videos tables"
            )

        snapshot_deltas = _compute_snapshot_deltas(src_conn)

        creators_raw: list[dict[str, Any]] = []
        if creator_table:
            for row in src_conn.execute(f"SELECT * FROM {creator_table}").fetchall():
                rec = dict(row)
                raw_ck = str(rec.get("creator_key") or "").strip()
                canon_ck, _ = canonicalize_radar_key(raw_ck, rec.get("platform")) if raw_ck else ("", [])
                snap = snapshot_deltas.get(canon_ck) if canon_ck else None
                if snap:
                    if _safe_int(rec.get("current_fans", rec.get("fans_count")), 0) <= 0 and snap["latest_fans"] > 0:
                        rec["current_fans"] = snap["latest_fans"]
                    if rec.get("delta_fans_1d") is None and snap["delta_fans_1d"] is not None:
                        rec["delta_fans_1d"] = snap["delta_fans_1d"]
                    if rec.get("delta_fans_7d") is None and snap["delta_fans_7d"] is not None:
                        rec["delta_fans_7d"] = snap["delta_fans_7d"]
                    if not str(rec.get("fans_synced_at") or "").strip():
                        rec["fans_synced_at"] = snap["fans_synced_at"]
                if not str(rec.get("nickname") or rec.get("name") or "").strip():
                    rec["nickname"] = canon_ck or raw_ck or str(rec.get("creator_id") or "Unknown")
                creators_raw.append(rec)

        videos_raw: list[dict[str, Any]] = []
        if video_table:
            for row in src_conn.execute(f"SELECT * FROM {video_table}").fetchall():
                rec = dict(row)
                if not str(rec.get("title") or "").strip():
                    rec["title"] = str(rec.get("url") or rec.get("video_key") or "Untitled")
                videos_raw.append(rec)
    finally:
        src_conn.close()

    creators_upserted = 0
    creators_manual_preserved = 0
    videos_added = 0
    videos_updated = 0
    with storage.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        c_aliases = _load_alias_index(conn, "radar_creators", "creator_key")
        v_aliases = _load_alias_index(conn, "radar_videos", "video_key")
        for c in creators_raw:
            _, _, info = _upsert_creator_in_conn(conn, c, started_at, mode="import", alias_index=c_aliases, return_row=False)
            creators_upserted += 1
            if info["preserved_manual_edit"]:
                creators_manual_preserved += 1
        for v in videos_raw:
            _, created, _ = _upsert_video_in_conn(conn, v, started_at, alias_index=v_aliases, return_row=False)
            if created:
                videos_added += 1
            else:
                videos_updated += 1
        finished_at = utc_now()
        run_row = _insert_sync_run(
            conn,
            platform="all",
            trigger="sqlite_import",
            status="ok",
            creators_checked=creators_upserted,
            videos_added=videos_added,
            videos_updated=videos_updated,
            message=f"Read-only SQLite import: {creators_upserted} creators, {videos_added} added, {videos_updated} updated",
            started_at=started_at,
            finished_at=finished_at,
        )

    overview = get_radar_overview(storage)
    return {
        "creators_upserted": creators_upserted,
        "creators_manual_preserved": creators_manual_preserved,
        "videos_upserted": videos_added + videos_updated,
        "videos_added": videos_added,
        "videos_updated": videos_updated,
        "today_videos": overview["today_videos"],
        "snapshots_applied": len(snapshot_deltas),
        "sync_run": run_row,
    }


def _build_iclip_items_index(conn: sqlite3.Connection) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    """Index existing iClip items by canonical URL and stable media ID (distinguishing active vs deleted)."""
    by_canon: dict[str, list[dict[str, Any]]] = {}
    by_mid: dict[str, list[dict[str, Any]]] = {}
    if not _has_table(conn, "items"):
        return by_canon, by_mid
    rows = conn.execute(
        "SELECT id, url, canonical_url, platform, deleted_at, is_favorite, source_meta_json FROM items"
    ).fetchall()
    for r in rows:
        rec = dict(r)
        cu = str(rec.get("canonical_url") or "").strip()
        u = str(rec.get("url") or "").strip()
        if cu:
            by_canon.setdefault(cu, []).append(rec)
        if u and u != cu:
            by_canon.setdefault(u, []).append(rec)
        mid = _extract_stable_media_id(u) or _extract_stable_media_id(cu)
        if mid:
            by_mid.setdefault(mid, []).append(rec)
        try:
            meta = json.loads(str(rec.get("source_meta_json") or "{}"))
        except ValueError:
            meta = {}
        if isinstance(meta, dict):
            for k in ("work_key", "item_id", "video_id", "aweme_id", "note_id", "bvid", "radar_video_key"):
                val = str(meta.get(k) or "").strip()
                if val:
                    tail = val.split(":")[-1]
                    if tail:
                        by_mid.setdefault(tail, []).append(rec)
    return by_canon, by_mid


def _match_iclip_item(
    by_canon: dict[str, list[dict[str, Any]]],
    by_mid: dict[str, list[dict[str, Any]]],
    *,
    url: str,
    video_id: str = "",
) -> tuple[str, int | None]:
    """Return (match_kind, item_id_or_none).

    match_kind in:
      - 'active_url'
      - 'deleted_url'
      - 'active_id'
      - 'deleted_id'
      - 'none'
    """
    clean_u = (url or "").strip()
    canon_u = canonicalize_url(clean_u) if is_safe_http_url(clean_u) else ""
    hits = by_canon.get(canon_u) or by_canon.get(clean_u)
    if hits:
        active_hit = next((h for h in hits if h.get("deleted_at") is None), None)
        if active_hit:
            return "active_url", int(active_hit["id"])
        return "deleted_url", int(hits[0]["id"])
    mid = _extract_stable_media_id(clean_u, video_id)
    if mid and mid in by_mid:
        mhits = by_mid[mid]
        active_hit = next((h for h in mhits if h.get("deleted_at") is None), None)
        if active_hit:
            return "active_id", int(active_hit["id"])
        return "deleted_id", int(mhits[0]["id"])
    return "none", None


def _upsert_deconstruction_in_conn(
    conn: sqlite3.Connection,
    raw: dict[str, Any],
    *,
    video_key_norm: str,
    canonical_url: str,
    linked_item_id: int | None,
    now: str,
) -> bool:
    decon_id = str(raw.get("id") or raw.get("decon_id") or "").strip()
    if not decon_id:
        basis = f"{video_key_norm}:{canonical_url}:{raw.get('title', '')}"
        decon_id = "vd_" + hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]
    platform = normalize_radar_platform(raw.get("source_platform") or raw.get("platform"))
    title = str(raw.get("title") or "").strip() or decon_id
    source_url = _sanitize_url(raw.get("source_url") or raw.get("url"))
    tier = str(raw.get("tier") or "").strip()[:32]
    author = str(raw.get("author") or "").strip()[:128]
    author_id = str(raw.get("author_id") or "").strip()[:128]
    feed_id = str(raw.get("feed_id") or "").strip()[:128]
    published_at = str(raw.get("published_at") or "").strip()
    likes = max(0, _safe_int(raw.get("likes"), 0))
    collects = max(0, _safe_int(raw.get("collects"), 0))
    comments = max(0, _safe_int(raw.get("comments"), 0))
    shares = max(0, _safe_int(raw.get("shares"), 0))
    hook_formula = str(raw.get("hook_formula") or "").strip()[:256]
    structure_skeleton = str(raw.get("structure_skeleton") or "").strip()[:2000]
    cover_formula = str(raw.get("cover_formula") or "").strip()[:500]
    material_method = str(raw.get("material_method") or "").strip()[:500]
    topic_category = str(raw.get("topic_category") or "").strip()[:128]
    pain_points_json = str(raw.get("pain_points_json") or "[]").strip() or "[]"
    takeaways_json = str(raw.get("takeaways_json") or "[]").strip() or "[]"
    linked_topic_ids_json = str(raw.get("linked_topic_ids_json") or "[]").strip() or "[]"
    structured_md = str(raw.get("structured_md") or raw.get("structured_markdown") or "").strip()
    viral_breakdown_md = str(raw.get("viral_breakdown_md") or raw.get("viral_markdown") or "").strip()
    raw_transcript_md = str(raw.get("raw_transcript_md") or "").strip()
    deconstructed_at = str(raw.get("deconstructed_at") or "").strip()
    starred = _safe_bool_int(raw.get("starred"), 0)
    liked = _safe_bool_int(raw.get("liked"), 0)
    user_note = str(raw.get("user_note") or "").strip()
    manual_override_at = str(raw.get("manual_override_at") or "").strip()
    user_edited_fields_json = str(raw.get("user_edited_fields_json") or "[]").strip() or "[]"
    updated_at = str(raw.get("updated_at") or "").strip() or now

    pre = conn.execute("SELECT * FROM radar_deconstructions WHERE decon_id = ?", (decon_id,)).fetchone()
    if pre is None:
        conn.execute(
            """
            INSERT INTO radar_deconstructions (
                decon_id, platform, tier, author, author_id, title, feed_id, video_key,
                source_url, canonical_url, linked_item_id, published_at,
                likes, collects, comments, shares, hook_formula, structure_skeleton,
                cover_formula, material_method, topic_category,
                pain_points_json, takeaways_json, linked_topic_ids_json,
                structured_md, viral_breakdown_md, raw_transcript_md, deconstructed_at,
                starred, liked, user_note, manual_override_at, user_edited_fields_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                decon_id, platform, tier, author, author_id, title, feed_id, video_key_norm,
                source_url, canonical_url, linked_item_id, published_at,
                likes, collects, comments, shares, hook_formula, structure_skeleton,
                cover_formula, material_method, topic_category,
                pain_points_json, takeaways_json, linked_topic_ids_json,
                structured_md, viral_breakdown_md, raw_transcript_md, deconstructed_at,
                starred, liked, user_note, manual_override_at, user_edited_fields_json, updated_at,
            ),
        )
        return True

    ex = dict(pre)
    conn.execute(
        """
        UPDATE radar_deconstructions SET
            platform = ?,
            video_key = CASE WHEN video_key != '' THEN video_key ELSE ? END,
            canonical_url = CASE WHEN canonical_url != '' THEN canonical_url ELSE ? END,
            linked_item_id = COALESCE(linked_item_id, ?),
            likes = MAX(likes, ?),
            collects = MAX(collects, ?),
            comments = MAX(comments, ?),
            shares = MAX(shares, ?),
            structured_md = CASE WHEN LENGTH(?) > LENGTH(structured_md) THEN ? ELSE structured_md END,
            viral_breakdown_md = CASE WHEN LENGTH(?) > LENGTH(viral_breakdown_md) THEN ? ELSE viral_breakdown_md END,
            raw_transcript_md = CASE WHEN LENGTH(?) > LENGTH(raw_transcript_md) THEN ? ELSE raw_transcript_md END,
            user_note = CASE WHEN user_note != '' THEN user_note ELSE ? END,
            starred = MAX(starred, ?),
            liked = MAX(liked, ?),
            updated_at = ?
        WHERE decon_id = ?
        """,
        (
            platform,
            video_key_norm,
            canonical_url,
            linked_item_id,
            likes, collects, comments, shares,
            structured_md, structured_md,
            viral_breakdown_md, viral_breakdown_md,
            raw_transcript_md, raw_transcript_md,
            user_note,
            starred,
            liked,
            updated_at,
            decon_id,
        ),
    )
    return False


def _upsert_reference_in_conn(
    conn: sqlite3.Connection,
    raw: dict[str, Any],
    *,
    canonical_url: str,
    linked_item_id: int | None,
    linked_video_key: str,
    now: str,
) -> bool:
    ref_id = str(raw.get("ref_id") or "").strip()
    if not ref_id:
        basis = f"{raw.get('external_key', '')}:{canonical_url}:{raw.get('title', '')}"
        ref_id = "ref_" + hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]
    external_key = str(raw.get("external_key") or "").strip()[:128]
    platform = normalize_radar_platform(raw.get("platform"))
    title = str(raw.get("title") or "").strip() or ref_id
    author = str(raw.get("author") or "").strip()[:128]
    source_url = _sanitize_url(raw.get("source_url") or raw.get("url"))
    folder_name = str(raw.get("folder_name") or "").strip()[:128]
    summary = str(raw.get("summary") or "").strip()
    structured_md = str(raw.get("structured_md") or raw.get("structured_markdown") or "").strip()
    viral_md = str(raw.get("viral_md") or raw.get("viral_markdown") or "").strip()
    raw_text = str(raw.get("raw_text") or "").strip()
    likes = max(0, _safe_int(raw.get("likes"), 0))
    collects = max(0, _safe_int(raw.get("collects"), 0))
    views = max(0, _safe_int(raw.get("views"), 0))
    published_at = str(raw.get("published_at") or "").strip()
    read_status = str(raw.get("read_status") or "").strip()[:32]
    linked_topic_id = str(raw.get("linked_topic_id") or "").strip()[:128]
    manual_override_at = str(raw.get("manual_override_at") or "").strip()
    user_edited_fields_json = str(raw.get("user_edited_fields_json") or "[]").strip() or "[]"
    updated_at = str(raw.get("updated_at") or "").strip() or now

    pre = conn.execute("SELECT ref_id FROM radar_references WHERE ref_id = ?", (ref_id,)).fetchone()
    if pre is None:
        conn.execute(
            """
            INSERT INTO radar_references (
                ref_id, external_key, platform, title, author, source_url, canonical_url,
                folder_name, summary, structured_md, viral_md, raw_text,
                likes, collects, views, published_at, read_status,
                linked_topic_id, linked_item_id, linked_video_key,
                manual_override_at, user_edited_fields_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ref_id, external_key, platform, title, author, source_url, canonical_url,
                folder_name, summary, structured_md, viral_md, raw_text,
                likes, collects, views, published_at, read_status,
                linked_topic_id, linked_item_id, linked_video_key,
                manual_override_at, user_edited_fields_json, updated_at,
            ),
        )
        return True

    conn.execute(
        """
        UPDATE radar_references SET
            platform = ?,
            canonical_url = CASE WHEN canonical_url != '' THEN canonical_url ELSE ? END,
            linked_item_id = COALESCE(linked_item_id, ?),
            linked_video_key = CASE WHEN linked_video_key != '' THEN linked_video_key ELSE ? END,
            structured_md = CASE WHEN LENGTH(?) > LENGTH(structured_md) THEN ? ELSE structured_md END,
            viral_md = CASE WHEN LENGTH(?) > LENGTH(viral_md) THEN ? ELSE viral_md END,
            raw_text = CASE WHEN LENGTH(?) > LENGTH(raw_text) THEN ? ELSE raw_text END,
            updated_at = ?
        WHERE ref_id = ?
        """,
        (
            platform,
            canonical_url,
            linked_item_id,
            linked_video_key,
            structured_md, structured_md,
            viral_md, viral_md,
            raw_text, raw_text,
            updated_at,
            ref_id,
        ),
    )
    return False


def migrate_radar_history(
    storage: Storage,
    source_path: str | Path,
    *,
    radar_source_path: str | Path | None = None,
    dry_run: bool = False,
    _inject_failure_after_creators: bool = False,
) -> dict[str, Any]:
    """One-shot read-only migration & dry-run reconciliation of legacy radar history into iClip.

    - Strictly read-only (`?mode=ro` + `PRAGMA query_only=ON`) on source SQLite(s); never modifies source DBs.
    - Never copies non-radar authoring tables (topics, scripts, productions, etc.).
    - Reconciles `in_favorites` and cross-library references against existing iClip `items` by canonical URL and
      stable platform media ID, distinguishing active items vs user-deleted items and never blindly force-clipping
      unmatched records or overwriting existing iClip edits/status.
    - When `dry_run=True`, performs zero writes and returns anonymized category counts & reconciliation gaps.
    - When `dry_run=False`, executes all writes inside a single atomic `BEGIN IMMEDIATE ... COMMIT` transaction;
      any failure rolls back cleanly without partial writes.
    """
    started_at = utc_now()
    src_conn = _open_readonly_sqlite(source_path)
    try:
        src_tables = {
            str(r["name"])
            for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        creator_tbl = "watchlist_creators" if "watchlist_creators" in src_tables else (
            "radar_creators" if "radar_creators" in src_tables else None
        )
        video_tbl = "creator_videos" if "creator_videos" in src_tables else (
            "radar_videos" if "radar_videos" in src_tables else None
        )
        decon_tbl = "viral_deconstructions" if "viral_deconstructions" in src_tables else (
            "radar_deconstructions" if "radar_deconstructions" in src_tables else None
        )
        ref_tbl = "iclip_references" if "iclip_references" in src_tables else (
            "radar_references" if "radar_references" in src_tables else None
        )
        if not any((creator_tbl, video_tbl, decon_tbl, ref_tbl)):
            raise ValueError("Source SQLite contains no recognized radar history tables")

        snapshot_deltas = _compute_snapshot_deltas(src_conn)
        creators_src = [dict(r) for r in src_conn.execute(f"SELECT * FROM {creator_tbl}").fetchall()] if creator_tbl else []
        videos_src = [dict(r) for r in src_conn.execute(f"SELECT * FROM {video_tbl}").fetchall()] if video_tbl else []
        decons_src = [dict(r) for r in src_conn.execute(f"SELECT * FROM {decon_tbl}").fetchall()] if decon_tbl else []
        refs_src = [dict(r) for r in src_conn.execute(f"SELECT * FROM {ref_tbl}").fetchall()] if ref_tbl else []
    finally:
        src_conn.close()

    # Optional supplementary radar source (e.g. snapshots + canonical_creator_key / dedup_status / manual_edited)
    extra_creator_meta: dict[str, dict[str, Any]] = {}
    if radar_source_path:
        r_conn = _open_readonly_sqlite(radar_source_path)
        try:
            r_tables = {str(r["name"]) for r in r_conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}
            if not snapshot_deltas:
                snapshot_deltas = _compute_snapshot_deltas(r_conn)
            r_ctbl = "watchlist_creators" if "watchlist_creators" in r_tables else None
            if r_ctbl:
                for row in r_conn.execute(f"SELECT * FROM {r_ctbl}").fetchall():
                    rec = dict(row)
                    ck, _ = canonicalize_radar_key(str(rec.get("creator_key") or ""), rec.get("platform"))
                    if ck:
                        extra_creator_meta[ck] = rec
        finally:
            r_conn.close()

    # Merge snapshot deltas & optional dedup metadata into creators_src
    for rec in creators_src:
        raw_ck = str(rec.get("creator_key") or "").strip()
        canon_ck, _ = canonicalize_radar_key(raw_ck, rec.get("platform")) if raw_ck else ("", [])
        if canon_ck in extra_creator_meta:
            ex_m = extra_creator_meta[canon_ck]
            for fld in ("canonical_creator_key", "dedup_status", "manual_edited", "discovery_note", "avatar_url", "fans_synced_at"):
                if not rec.get(fld) and ex_m.get(fld):
                    rec[fld] = ex_m[fld]
        snap = snapshot_deltas.get(canon_ck) if canon_ck else None
        if snap:
            if _safe_int(rec.get("current_fans", rec.get("fans_count")), 0) <= 0 and snap["latest_fans"] > 0:
                rec["current_fans"] = snap["latest_fans"]
            if rec.get("delta_fans_1d") is None and snap["delta_fans_1d"] is not None:
                rec["delta_fans_1d"] = snap["delta_fans_1d"]
            if rec.get("delta_fans_7d") is None and snap["delta_fans_7d"] is not None:
                rec["delta_fans_7d"] = snap["delta_fans_7d"]
            if not str(rec.get("fans_synced_at") or "").strip():
                rec["fans_synced_at"] = snap["fans_synced_at"]
        if not str(rec.get("nickname") or rec.get("name") or "").strip():
            rec["nickname"] = canon_ck or raw_ck or str(rec.get("creator_id") or "Unknown")

    # Build lookup of radar video canonical keys & canonical URLs from source + existing DB
    src_video_keys: set[str] = set()
    src_video_by_url: dict[str, str] = {}
    for v in videos_src:
        plat = normalize_radar_platform(v.get("platform"))
        vk, _ = canonicalize_radar_key(str(v.get("video_key") or ""), plat)
        if vk:
            src_video_keys.add(vk)
        u = _sanitize_url(v.get("url"))
        if u and vk:
            src_video_by_url[canonicalize_url(u)] = vk

    # Statistics (100% anonymized counts — no titles, URLs, or personal names)
    creator_stats = {
        "total_source": len(creators_src),
        "inserted": 0,
        "updated": 0,
        "preserved_manual_edits": 0,
        "alias_merged": 0,
        "inactive_preserved": 0,
        "wechat_normalized": 0,
    }
    video_stats = {
        "total_source": len(videos_src),
        "inserted": 0,
        "updated": 0,
        "with_structured_md": 0,
        "with_viral_md": 0,
        "with_raw_transcript_md": 0,
        "alias_merged": 0,
        "wechat_normalized": 0,
    }
    fav_stats: dict[str, Any] = {
        "source_in_favorites": 0,
        "matched_active_by_url": 0,
        "matched_active_by_video_id": 0,
        "matched_deleted_skipped": 0,
        "unmatched_not_force_clipped": 0,
        "by_platform_unmatched": {},
    }
    decon_stats = {
        "total_source": len(decons_src),
        "inserted": 0,
        "updated": 0,
        "linked_to_radar_video": 0,
        "linked_to_iclip_item": 0,
        "standalone_preserved": 0,
    }
    ref_stats = {
        "total_source": len(refs_src),
        "inserted": 0,
        "updated": 0,
        "linked_to_iclip_active": 0,
        "linked_to_iclip_deleted": 0,
        "linked_to_radar_video": 0,
        "unmatched_preserved": 0,
    }

    with storage.connect() as conn:
        if not dry_run:
            conn.execute("BEGIN IMMEDIATE")

        c_aliases = _load_alias_index(conn, "radar_creators", "creator_key")
        v_aliases = _load_alias_index(conn, "radar_videos", "video_key")
        has_creators_tbl = _has_table(conn, "radar_creators")
        has_videos_tbl = _has_table(conn, "radar_videos")
        has_decons_tbl = _has_table(conn, "radar_deconstructions")
        has_refs_tbl = _has_table(conn, "radar_references")
        seen_c_keys: set[str] = set()
        seen_v_keys: set[str] = set()
        seen_d_ids: set[str] = set()
        seen_r_ids: set[str] = set()
        by_canon, by_mid = _build_iclip_items_index(conn)
        existing_vkeys = {str(r[0]) for r in conn.execute("SELECT video_key FROM radar_videos").fetchall()} if has_videos_tbl else set()
        all_known_vkeys = existing_vkeys | src_video_keys
        existing_v_by_url = {
            canonicalize_url(str(r[1]).strip()): str(r[0])
            for r in conn.execute("SELECT video_key, url FROM radar_videos WHERE url LIKE 'http%'").fetchall()
        } if has_videos_tbl else {}
        all_v_by_url = {**existing_v_by_url, **src_video_by_url}

        # 1. Creators
        for c in creators_src:
            raw_plat = str(c.get("platform") or "").strip().lower()
            raw_ck = str(c.get("creator_key") or "").strip()
            if _safe_bool_int(c.get("active"), 1) == 0:
                creator_stats["inactive_preserved"] += 1
            if dry_run:
                canon_ck, _ = canonicalize_radar_key(raw_ck, raw_plat)
                if raw_plat in ("wechat_mp", "wechat-mp", "公众号", "微信公众号") or raw_ck.startswith("wechat_mp:"):
                    creator_stats["wechat_normalized"] += 1
                ex_row = (
                    _find_creator_row(conn, canon_ck, alias_index=c_aliases)
                    if (canon_ck and has_creators_tbl)
                    else None
                )
                if ex_row is None and canon_ck not in seen_c_keys:
                    creator_stats["inserted"] += 1
                    if canon_ck:
                        seen_c_keys.add(canon_ck)
                else:
                    creator_stats["updated"] += 1
                    if ex_row is not None and _safe_bool_int(ex_row["manual_edited"], 0):
                        creator_stats["preserved_manual_edits"] += 1
                    if ex_row is not None and raw_ck and raw_ck != str(ex_row["creator_key"]):
                        creator_stats["alias_merged"] += 1
                    elif ex_row is None and raw_ck and raw_ck != canon_ck:
                        creator_stats["alias_merged"] += 1
            else:
                _, created, info = _upsert_creator_in_conn(conn, c, started_at, mode="import", alias_index=c_aliases, return_row=False)
                if created:
                    creator_stats["inserted"] += 1
                else:
                    creator_stats["updated"] += 1
                if info["preserved_manual_edit"]:
                    creator_stats["preserved_manual_edits"] += 1
                if info["alias_merged"]:
                    creator_stats["alias_merged"] += 1
                if info["wechat_normalized"]:
                    creator_stats["wechat_normalized"] += 1

        if _inject_failure_after_creators and not dry_run:
            raise RuntimeError("Injected migration failure to verify atomic transaction rollback")

        # 2. Videos + in_favorites reconciliation
        for v in videos_src:
            if not str(v.get("title") or "").strip():
                v["title"] = str(v.get("url") or v.get("video_key") or "Untitled")
            s_md = str(v.get("structured_md") or v.get("structured_markdown") or "").strip()
            v_md = str(v.get("viral_md") or v.get("viral_markdown") or "").strip()
            r_tx = str(v.get("raw_transcript_md") or "").strip()
            if s_md:
                video_stats["with_structured_md"] += 1
            if v_md:
                video_stats["with_viral_md"] += 1
            if r_tx:
                video_stats["with_raw_transcript_md"] += 1

            src_in_fav = _safe_bool_int(v.get("in_favorites"), 0)
            matched_item_id: int | None = None
            reconciled_in_fav = 0
            legacy_fav_flag = 0
            legacy_fav_status = ""
            u = _sanitize_url(v.get("url"))
            vid = str(v.get("video_id") or "").strip()
            match_kind, item_id = _match_iclip_item(by_canon, by_mid, url=u, video_id=vid)

            if src_in_fav == 1:
                fav_stats["source_in_favorites"] += 1
                if match_kind == "active_url":
                    fav_stats["matched_active_by_url"] += 1
                    matched_item_id = item_id
                    reconciled_in_fav = 1
                    legacy_fav_flag = 1
                    legacy_fav_status = "linked"
                elif match_kind == "active_id":
                    fav_stats["matched_active_by_video_id"] += 1
                    matched_item_id = item_id
                    reconciled_in_fav = 1
                    legacy_fav_flag = 1
                    legacy_fav_status = "linked"
                elif match_kind in ("deleted_url", "deleted_id"):
                    # User explicitly deleted/unfavorited in iClip — NEVER resurrect!
                    fav_stats["matched_deleted_skipped"] += 1
                    reconciled_in_fav = 0
                    legacy_fav_flag = 0
                    legacy_fav_status = "deleted_in_library"
                else:
                    # Preserve historical radar flag & source metadata without force-inserting into iClip items
                    fav_stats["unmatched_not_force_clipped"] += 1
                    p_norm = normalize_radar_platform(v.get("platform"))
                    fav_stats["by_platform_unmatched"][p_norm] = fav_stats["by_platform_unmatched"].get(p_norm, 0) + 1
                    reconciled_in_fav = 0
                    legacy_fav_flag = 1
                    legacy_fav_status = "unmatched_legacy"
            elif match_kind in ("active_url", "active_id"):
                matched_item_id = item_id
                reconciled_in_fav = 1

            if dry_run:
                raw_plat = str(v.get("platform") or "").strip().lower()
                raw_vk = str(v.get("video_key") or "").strip()
                canon_vk, _ = canonicalize_radar_key(raw_vk, raw_plat)
                if raw_plat in ("wechat_mp", "wechat-mp", "公众号", "微信公众号") or raw_vk.startswith("wechat_mp:"):
                    video_stats["wechat_normalized"] += 1
                ex_v = (
                    _find_video_row(conn, canon_vk, alias_index=v_aliases)
                    if (canon_vk and has_videos_tbl)
                    else None
                )
                if ex_v is None and canon_vk not in seen_v_keys:
                    video_stats["inserted"] += 1
                    if canon_vk:
                        seen_v_keys.add(canon_vk)
                else:
                    video_stats["updated"] += 1
                    if ex_v is not None and raw_vk and raw_vk != str(ex_v["video_key"]):
                        video_stats["alias_merged"] += 1
                    elif ex_v is None and raw_vk and raw_vk != canon_vk:
                        video_stats["alias_merged"] += 1
            else:
                _, created, info = _upsert_video_in_conn(
                    conn,
                    v,
                    started_at,
                    favorite_item_id=matched_item_id,
                    force_in_favorites=reconciled_in_fav,
                    legacy_in_favorites=legacy_fav_flag,
                    legacy_fav_status=legacy_fav_status,
                    alias_index=v_aliases,
                    return_row=False,
                )
                if created:
                    video_stats["inserted"] += 1
                else:
                    video_stats["updated"] += 1
                if info["alias_merged"]:
                    video_stats["alias_merged"] += 1
                if info["wechat_normalized"]:
                    video_stats["wechat_normalized"] += 1

        # 3. Historical viral deconstructions (preserve all radar/benchmark deconstructions + resolve linkages)
        for d in decons_src:
            plat = normalize_radar_platform(d.get("source_platform") or d.get("platform"))
            raw_vk = str(d.get("video_key") or "").strip()
            canon_vk, _ = canonicalize_radar_key(raw_vk, plat) if raw_vk else ("", [])
            src_u = _sanitize_url(d.get("source_url") or d.get("url"))
            canon_u = canonicalize_url(src_u) if src_u else ""
            if canon_vk not in all_known_vkeys and canon_u and canon_u in all_v_by_url:
                canon_vk = all_v_by_url[canon_u]
            mk, mid_item = _match_iclip_item(by_canon, by_mid, url=src_u, video_id=(canon_vk.split(":", 1)[1] if ":" in canon_vk else ""))
            linked_item = mid_item if mk in ("active_url", "active_id") else None

            if canon_vk and canon_vk in all_known_vkeys:
                decon_stats["linked_to_radar_video"] += 1
            elif linked_item is not None:
                decon_stats["linked_to_iclip_item"] += 1
            else:
                decon_stats["standalone_preserved"] += 1

            if dry_run:
                did = str(d.get("id") or d.get("decon_id") or "").strip()
                ex_d = (
                    conn.execute("SELECT 1 FROM radar_deconstructions WHERE decon_id = ?", (did,)).fetchone()
                    if (did and has_decons_tbl)
                    else None
                )
                if ex_d is None and did not in seen_d_ids:
                    decon_stats["inserted"] += 1
                    if did:
                        seen_d_ids.add(did)
                else:
                    decon_stats["updated"] += 1
            else:
                created = _upsert_deconstruction_in_conn(
                    conn,
                    d,
                    video_key_norm=canon_vk if canon_vk in all_known_vkeys else canon_vk,
                    canonical_url=canon_u,
                    linked_item_id=linked_item,
                    now=started_at,
                )
                if created:
                    decon_stats["inserted"] += 1
                else:
                    decon_stats["updated"] += 1

        # 4. Cross-library references (preserve linkage without force-inserting non-items into items)
        for rf in refs_src:
            src_u = _sanitize_url(rf.get("source_url") or rf.get("url"))
            canon_u = canonicalize_url(src_u) if src_u else ""
            mk, mid_item = _match_iclip_item(by_canon, by_mid, url=src_u)
            linked_item = mid_item if mk in ("active_url", "active_id") else None
            linked_vkey = all_v_by_url.get(canon_u, "") if canon_u else ""

            if mk in ("active_url", "active_id"):
                ref_stats["linked_to_iclip_active"] += 1
            elif mk in ("deleted_url", "deleted_id"):
                ref_stats["linked_to_iclip_deleted"] += 1
            elif linked_vkey:
                ref_stats["linked_to_radar_video"] += 1
            else:
                ref_stats["unmatched_preserved"] += 1

            if dry_run:
                rid = str(rf.get("ref_id") or "").strip()
                ex_r = (
                    conn.execute("SELECT 1 FROM radar_references WHERE ref_id = ?", (rid,)).fetchone()
                    if (rid and has_refs_tbl)
                    else None
                )
                if ex_r is None and rid not in seen_r_ids:
                    ref_stats["inserted"] += 1
                    if rid:
                        seen_r_ids.add(rid)
                else:
                    ref_stats["updated"] += 1
            else:
                created = _upsert_reference_in_conn(
                    conn,
                    rf,
                    canonical_url=canon_u,
                    linked_item_id=linked_item,
                    linked_video_key=linked_vkey,
                    now=started_at,
                )
                if created:
                    ref_stats["inserted"] += 1
                else:
                    ref_stats["updated"] += 1

        finished_at = utc_now()
        run_row = None
        if not dry_run:
            run_row = _insert_sync_run(
                conn,
                platform="all",
                trigger="history_migrate",
                status="ok",
                creators_checked=creator_stats["total_source"],
                videos_added=video_stats["inserted"],
                videos_updated=video_stats["updated"],
                message=(
                    f"Legacy history migrate: creators={creator_stats['inserted']}new/{creator_stats['updated']}upd, "
                    f"videos={video_stats['inserted']}new/{video_stats['updated']}upd, "
                    f"decons={decon_stats['total_source']}, refs={ref_stats['total_source']}"
                ),
                started_at=started_at,
                finished_at=finished_at,
            )

    return {
        "dry_run": bool(dry_run),
        "creators": creator_stats,
        "videos": video_stats,
        "favorites_reconciliation": fav_stats,
        "deconstructions": decon_stats,
        "references": ref_stats,
        "conflicts_and_gaps": {
            "creators_manual_overrides_preserved": creator_stats["preserved_manual_edits"],
            "inactive_historical_creators_preserved": creator_stats["inactive_preserved"],
            "deleted_favorites_not_resurrected": fav_stats["matched_deleted_skipped"],
            "unmatched_favorites_not_force_clipped": fav_stats["unmatched_not_force_clipped"],
            "standalone_deconstructions_preserved": decon_stats["standalone_preserved"],
            "unmatched_references_preserved": ref_stats["unmatched_preserved"],
        },
        "sync_run": run_row,
    }


def dry_run_migrate_radar_history(
    config: AppConfig,
    source_path: str | Path,
    *,
    radar_source_path: str | Path | None = None,
) -> dict[str, Any]:
    """Execute a 100% side-effect-free dry-run reconciliation against any target library state.

    - Never creates `config.data_dir`, never initializes/upgrades `config.db_path`, never creates `-wal`/`-shm` or
      preferences files in the real target directory.
    - Works safely for nonexistent/empty target dirs, unupgraded legacy iClip DBs (missing `radar_*` tables),
      and already-upgraded DBs with active WAL updates.
    - Copies ONLY the small target `favbrain.sqlite3` (+ `-wal`/`-shm` if present) into an ephemeral temp dir so
      committed WAL frames are preserved and the exact real migration code path runs without touching real data;
      source DBs are NEVER copied and remain strictly read-only (`?mode=ro` + `PRAGMA query_only=ON`).
    """
    # Validate source DB(s) read-only up front so invalid/missing sources fail fast without masking errors
    s_conn = _open_readonly_sqlite(source_path)
    s_conn.close()
    if radar_source_path is not None:
        r_conn = _open_readonly_sqlite(radar_source_path)
        r_conn.close()

    with tempfile.TemporaryDirectory(prefix="iclip_radar_dryrun_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        target_db = config.db_path
        if target_db.exists():
            if not target_db.is_file():
                raise ValueError(f"Target database path is not a regular file: {target_db}")
            dst_db = tmp_dir / target_db.name
            shutil.copy2(target_db, dst_db)
            for suffix in ("-wal", "-shm"):
                sibling = Path(f"{target_db}{suffix}")
                if sibling.exists() and sibling.is_file():
                    shutil.copy2(sibling, Path(f"{dst_db}{suffix}"))
        tmp_cfg = AppConfig(data_dir=tmp_dir)
        tmp_storage = Storage(tmp_cfg)
        result = migrate_radar_history(
            tmp_storage,
            source_path,
            radar_source_path=radar_source_path,
            dry_run=False,
        )
        result["dry_run"] = True
        result["target_touched"] = False
        result["sync_run"] = None
        return result


def _extract_youtube_channel_id(creator: dict[str, Any]) -> str | None:
    cid = str(creator.get("creator_id") or "").strip()
    if _YT_CHANNEL_ID_RE.fullmatch(cid):
        return cid
    profile_url = str(creator.get("profile_url") or "").strip()
    if profile_url:
        m = _YT_CHANNEL_URL_RE.search(profile_url)
        if m:
            return m.group(1)
    ck = str(creator.get("creator_key") or "").strip()
    if ":" in ck:
        tail = ck.split(":", 1)[1].strip()
        if _YT_CHANNEL_ID_RE.fullmatch(tail):
            return tail
    return None


def _parse_youtube_atom_feed(xml_bytes: bytes, *, creator: dict[str, Any]) -> list[dict[str, Any]]:
    text = xml_bytes.decode("utf-8", errors="replace")
    if _XML_DANGEROUS_RE.search(text):
        raise ValueError("Unsafe XML declaration in Atom feed")
    root = ET.fromstring(text)

    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
        "media": "http://search.yahoo.com/mrss/",
    }
    videos: list[dict[str, Any]] = []
    for entry in root.findall("atom:entry", ns):
        vid = (entry.findtext("yt:videoId", default="", namespaces=ns) or "").strip()
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        if not vid or not title:
            continue
        link_el = entry.find("atom:link[@rel='alternate']", ns)
        url = (link_el.attrib.get("href") if link_el is not None else "") or f"https://www.youtube.com/watch?v={vid}"
        published_at = (entry.findtext("atom:published", default="", namespaces=ns) or "").strip()
        author_name = (
            entry.findtext("atom:author/atom:name", default="", namespaces=ns)
            or str(creator.get("nickname") or "")
        ).strip()
        group = entry.find("media:group", ns)
        desc = ""
        cover_url = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        views = 0
        likes = 0
        if group is not None:
            desc = (group.findtext("media:description", default="", namespaces=ns) or "").strip()
            thumb = group.find("media:thumbnail", ns)
            if thumb is not None and thumb.attrib.get("url"):
                cover_url = thumb.attrib["url"].strip()
            comm = group.find("media:community", ns)
            if comm is not None:
                stats = comm.find("media:statistics", ns)
                if stats is not None:
                    views = max(0, _safe_int(stats.attrib.get("views"), 0))
                rating = comm.find("media:starRating", ns)
                if rating is not None:
                    likes = max(0, _safe_int(rating.attrib.get("count"), 0))

        wscore = _compute_weighted_score(likes, 0, 0, 0, views)
        videos.append(
            {
                "video_key": f"youtube:{vid}",
                "creator_key": str(creator["creator_key"]),
                "platform": "youtube",
                "video_id": vid,
                "author_nickname": author_name,
                "title": title,
                "desc": desc,
                "url": url,
                "published_at": published_at,
                "published_ts": _parse_iso_ts(published_at),
                "cover_url": cover_url,
                "likes": likes,
                "views": views,
                "weighted_score": wscore,
                "media_type": "video",
            }
        )

    scores = [v["weighted_score"] for v in videos if v["weighted_score"] > 0]
    med = float(median(scores)) if scores else 0.0
    fans = max(0, _safe_int(creator.get("current_fans"), 0))
    for v in videos:
        ratio = round(v["weighted_score"] / med, 2) if med > 0 else 0.0
        v["creator_median_score"] = round(med, 2)
        v["score_ratio"] = ratio
        v["score_per_fan"] = round(v["weighted_score"] / fans, 4) if fans > 0 else 0.0
        is_viral = 1 if (ratio >= 2.0 and v["weighted_score"] >= 100) or v["views"] >= 100_000 else 0
        v["is_viral"] = is_viral
        v["viral_tier"] = "super" if ratio >= 4.0 else ("viral" if is_viral else "")
    return videos


def refresh_public_radar(
    storage: Storage,
    *,
    delay_range: tuple[float, float] = (1.0, 1.8),
    fetcher: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    """Open-Core zero-login refresh for watched YouTube channels via official public Atom RSS feeds."""
    started_at = utc_now()
    with storage.connect() as conn:
        yt_creators = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM radar_creators WHERE active = 1 AND platform = 'youtube' ORDER BY current_fans DESC, nickname ASC"
            ).fetchall()
        ]

    checked = 0
    added = 0
    updated = 0
    errors: list[dict[str, str]] = []

    def _default_fetch(url: str) -> bytes:
        res = safe_fetch_bytes(
            url,
            timeout=15.0,
            max_bytes=2 * 1024 * 1024,
            headers={"Accept": "application/atom+xml, application/xml, text/xml;q=0.9"},
        )
        return res.body

    fetch_fn = fetcher or _default_fetch
    lo, hi = delay_range

    for creator in yt_creators:
        channel_id = _extract_youtube_channel_id(creator)
        if not channel_id:
            continue
        if checked > 0 and hi > 0:
            time.sleep(random.uniform(max(0.0, lo), max(lo, hi)))
        checked += 1
        feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={urllib.parse.quote(channel_id)}"
        try:
            raw_xml = fetch_fn(feed_url)
            parsed_videos = _parse_youtube_atom_feed(raw_xml, creator=creator)
            now = utc_now()
            with storage.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                for v in parsed_videos:
                    _, created, _ = _upsert_video_in_conn(conn, v, now)
                    if created:
                        added += 1
                    else:
                        updated += 1
                total_works = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM radar_videos WHERE creator_key = ?",
                        (creator["creator_key"],),
                    ).fetchone()[0]
                )
                conn.execute(
                    "UPDATE radar_creators SET last_synced_at = ?, works_count = MAX(works_count, ?), updated_at = ? WHERE creator_key = ?",
                    (now, total_works, now, creator["creator_key"]),
                )
        except Exception as exc:
            errors.append({"creator_key": str(creator["creator_key"]), "error": redact_error(exc)})

    finished_at = utc_now()
    status = "ok" if not errors else ("partial" if (added + updated) > 0 else "error")
    msg = (
        f"YouTube public RSS checked {checked} channels: +{added} added, {updated} updated"
        if checked > 0
        else "No active YouTube channels with UC... channel_id configured for public RSS refresh"
    )
    if errors:
        msg += f" ({len(errors)} failed)"

    with storage.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        run_row = _insert_sync_run(
            conn,
            platform="youtube",
            trigger="public_rss",
            status=status,
            creators_checked=checked,
            videos_added=added,
            videos_updated=updated,
            message=msg,
            started_at=started_at,
            finished_at=finished_at,
        )

    return {
        "ok": len(errors) == 0,
        "creators_checked": checked,
        "videos_added": added,
        "videos_updated": updated,
        "errors": errors,
        "message": msg,
        "sync_run": run_row,
    }


def update_radar_video_note(storage: Storage, video_key: str, personal_note: str) -> dict[str, Any]:
    """Persist personal note directly on a radar video (and mirror into active favorite if linked)."""
    clean_key = (video_key or "").strip()
    if not clean_key:
        raise ValueError("video_key is required")
    if not isinstance(personal_note, str):
        raise ValueError("personal_note must be text")
    clean_note = normalize_markdown(personal_note)
    now = utc_now()
    active_fav_id: int | None = None
    with storage.connect() as conn:
        if not _radar_tables_ready(conn):
            raise KeyError(f"Radar video '{clean_key}' not found")
        row = _find_video_row(conn, clean_key)
        if row is None:
            raise KeyError(f"Radar video '{clean_key}' not found")
        video = dict(row)
        target_vk = str(video["video_key"])
        edited = _merge_str_lists(_parse_str_list_json(video.get("user_edited_fields_json")), ["user_note"])
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            UPDATE radar_videos
            SET user_note = ?, user_edited_fields_json = ?, manual_override_at = ?, updated_at = ?
            WHERE video_key = ?
            """,
            (clean_note, edited, now, now, target_vk),
        )
        items_idx = _build_active_items_enrichment_index(conn)
        matched = _resolve_active_item_for_video(video, items_idx)
        if matched is not None:
            active_fav_id = int(matched["id"])

    if active_fav_id is not None:
        storage.update_item_user_fields(active_fav_id, personal_note=clean_note)

    detail = get_radar_video_detail(storage, target_vk)
    return {
        "ok": True,
        "video_key": target_vk,
        "personal_note": clean_note,
        "video": detail["video"],
        "reader_item": detail["reader_item"],
    }


def update_radar_video_fields(
    storage: Storage,
    video_key: str,
    *,
    structured_md: str | None = None,
    viral_md: str | None = None,
    raw_transcript_md: str | None = None,
) -> dict[str, Any]:
    """Save AI/transcript markdown directly onto radar_videos without creating an items row."""
    clean_key = (video_key or "").strip()
    if not clean_key:
        raise ValueError("video_key is required")
    now = utc_now()
    with storage.connect() as conn:
        if not _radar_tables_ready(conn):
            raise KeyError(f"Radar video '{clean_key}' not found")
        row = _find_video_row(conn, clean_key)
        if row is None:
            raise KeyError(f"Radar video '{clean_key}' not found")
        target_vk = str(row["video_key"])
        updates: dict[str, Any] = {}
        if structured_md is not None:
            updates["structured_md"] = normalize_markdown(structured_md)
        if viral_md is not None:
            updates["viral_md"] = normalize_markdown(viral_md)
        if raw_transcript_md is not None:
            updates["raw_transcript_md"] = normalize_markdown(raw_transcript_md)
        if updates:
            updates["updated_at"] = now
            sets = ", ".join(f"{k} = ?" for k in updates)
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(f"UPDATE radar_videos SET {sets} WHERE video_key = ?", (*updates.values(), target_vk))
    return get_radar_video_detail(storage, target_vk)


def clip_radar_video_to_favorites(storage: Storage, video_key: str) -> dict[str, Any]:
    """One-click clip a radar video into iClip items library (idempotent/deduped by URL and stable ID), inheriting notes and chat sessions."""
    clean_key = (video_key or "").strip()
    if not clean_key:
        raise ValueError("video_key is required")

    with storage.connect() as conn:
        row = _find_video_row(conn, clean_key)
        if not row:
            raise KeyError(f"Radar video '{clean_key}' not found")
        rec = dict(row)
        target_vk = str(rec["video_key"])
        aliases = _parse_str_list_json(rec.get("alias_keys_json"))
        creator_row = _find_creator_row(conn, str(rec.get("creator_key") or ""))
        resolved_author = str(rec.get("author_nickname") or (creator_row["nickname"] if creator_row else "") or "")
        by_canon, by_mid = _build_iclip_items_index(conn)

    raw_url = str(rec.get("url") or "").strip()
    if not raw_url or not is_safe_http_url(raw_url):
        raise ValueError("Radar video does not have a valid public HTTP(S) URL")

    canon = canonicalize_url(raw_url)
    radar_note = normalize_markdown(str(rec.get("user_note") or "")).strip()
    inherited_note = False
    # Check stable ID deduplication against existing active iClip items (same content, different URL variant!)
    match_kind, existing_id = _match_iclip_item(by_canon, by_mid, url=raw_url, video_id=str(rec.get("video_id") or ""))
    if match_kind in ("active_url", "active_id") and existing_id is not None:
        item = storage.get_item(existing_id, include_transcript=True)
        created = False
    else:
        desc = str(rec.get("desc") or "").strip()
        platform = normalize_radar_platform(rec.get("platform"))
        item_platform = "web" if platform in ("wechat", "weibo") else platform
        # Collect any linked deconstruction markdown so newly clipped items preserve full transcript/teardown
        extra_s_md = ""
        extra_v_md = ""
        extra_tx_md = ""
        with storage.connect() as dconn:
            if _has_table(dconn, "radar_deconstructions"):
                d_rows = dconn.execute(
                    "SELECT structured_md, viral_breakdown_md, raw_transcript_md FROM radar_deconstructions WHERE video_key = ? OR (canonical_url != '' AND canonical_url = ?) ORDER BY updated_at DESC",
                    (target_vk, canon),
                ).fetchall()
                for dr in d_rows:
                    if not extra_s_md and str(dr["structured_md"] or "").strip():
                        extra_s_md = str(dr["structured_md"]).strip()
                    if not extra_v_md and str(dr["viral_breakdown_md"] or "").strip():
                        extra_v_md = str(dr["viral_breakdown_md"]).strip()
                    if not extra_tx_md and str(dr["raw_transcript_md"] or "").strip():
                        extra_tx_md = str(dr["raw_transcript_md"]).strip()

        tx_md = str(rec.get("raw_transcript_md") or "").strip() or extra_tx_md
        item, created = storage.upsert_item(
            url=raw_url,
            canonical_url=canon,
            platform=item_platform,
            title=str(rec.get("title") or raw_url),
            author=resolved_author,
            summary=desc[:500] if desc else "",
            raw_text=tx_md or desc,
            cover_url=_sanitize_url(rec.get("cover_url")),
            duration_sec=max(0, _safe_int(rec.get("duration_sec"), 0)),
            likes=max(0, _safe_int(rec.get("likes"), 0)),
            collects=max(0, _safe_int(rec.get("collects"), 0)),
            shares=max(0, _safe_int(rec.get("shares"), 0)),
            comments=max(0, _safe_int(rec.get("comments"), 0)),
            views=max(0, _safe_int(rec.get("views"), 0)),
            source_meta={
                "radar_video_key": target_vk,
                "radar_creator_key": str(rec.get("creator_key") or ""),
                "radar_platform": platform,
                "viral_tier": str(rec.get("viral_tier") or ""),
                "score_ratio": _safe_float(rec.get("score_ratio"), 0.0),
                "published_at": str(rec.get("published_at") or ""),
            },
            status="queued",
        )
        # If newly clipped and radar/deconstruction already has transcript/structured/viral Markdown, preserve it cleanly
        if created and item and item.get("id"):
            new_item_id = int(item["id"])
            if tx_md and (tx_md != desc or len(tx_md) >= 80):
                try:
                    storage.save_transcript(new_item_id, tx_md)
                except Exception:
                    pass
            s_md = str(rec.get("structured_md") or "").strip() or extra_s_md
            v_md = str(rec.get("viral_md") or "").strip() or extra_v_md
            if s_md or v_md:
                with storage.connect() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    conn.execute(
                        """
                        UPDATE items SET
                            structured_md = CASE WHEN structured_md = '' THEN ? ELSE structured_md END,
                            deconstruct_md = CASE WHEN deconstruct_md = '' THEN ? ELSE deconstruct_md END,
                            deconstruct_status = CASE WHEN deconstruct_md = '' AND ? != '' THEN 'done' ELSE deconstruct_status END
                        WHERE id = ?
                        """,
                        (s_md, v_md, v_md, new_item_id),
                    )
            item = storage.get_item(new_item_id, include_transcript=True) or item

    now = utc_now()
    fav_id = int(item["id"]) if item and item.get("id") else None
    merged_note_for_radar: str | None = None
    if fav_id is not None and radar_note:
        existing_note = normalize_markdown(str((item or {}).get("personal_note") or "")).strip()
        if created or not existing_note:
            storage.update_item_user_fields(fav_id, personal_note=radar_note)
            inherited_note = True
            merged_note_for_radar = radar_note
        elif radar_note not in existing_note and existing_note not in radar_note:
            merged_note = f"{existing_note}\n\n---\n\n{radar_note}"
            storage.update_item_user_fields(fav_id, personal_note=merged_note)
            inherited_note = True
            merged_note_for_radar = merged_note
        elif existing_note and radar_note in existing_note:
            merged_note_for_radar = existing_note

    all_vks = [k for k in dict.fromkeys([target_vk, *aliases]) if k]
    migrated_chat_sessions = 0
    with storage.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if merged_note_for_radar is not None:
            conn.execute(
                """
                UPDATE radar_videos SET
                    user_note = ?,
                    in_favorites = 1,
                    favorite_item_id = COALESCE(?, favorite_item_id),
                    legacy_fav_status = CASE WHEN COALESCE(legacy_in_favorites, 0) = 1 THEN 'linked' ELSE legacy_fav_status END,
                    updated_at = ?
                WHERE video_key = ?
                """,
                (merged_note_for_radar, fav_id, now, target_vk),
            )
        else:
            conn.execute(
                """
                UPDATE radar_videos SET
                    in_favorites = 1,
                    favorite_item_id = COALESCE(?, favorite_item_id),
                    legacy_fav_status = CASE WHEN COALESCE(legacy_in_favorites, 0) = 1 THEN 'linked' ELSE legacy_fav_status END,
                    updated_at = ?
                WHERE video_key = ?
                """,
                (fav_id, now, target_vk),
            )
        if fav_id is not None and all_vks and _has_table(conn, "item_chat_sessions") and "radar_video_key" in _table_columns(conn, "item_chat_sessions"):
            ph = ",".join("?" for _ in all_vks)
            cur_s = conn.execute(
                f"UPDATE item_chat_sessions SET item_id = ? WHERE item_id IS NULL AND radar_video_key IN ({ph})",
                (fav_id, *all_vks),
            )
            migrated_chat_sessions = int(cur_s.rowcount or 0)
            if _has_table(conn, "item_chat_messages") and "radar_video_key" in _table_columns(conn, "item_chat_messages"):
                conn.execute(
                    f"""
                    UPDATE item_chat_messages
                    SET item_id = ?
                    WHERE item_id IS NULL AND (
                        radar_video_key IN ({ph})
                        OR session_id IN (
                            SELECT id FROM item_chat_sessions
                            WHERE item_id = ? AND radar_video_key IN ({ph})
                        )
                    )
                    """,
                    (fav_id, *all_vks, fav_id, *all_vks),
                )

    if fav_id is not None:
        item = storage.get_item(fav_id, include_transcript=True) or item

    return {
        "ok": True,
        "video_key": target_vk,
        "created": created,
        "already_in_favorites": not created,
        "in_favorites": 1,
        "favorite_item_id": fav_id,
        "inherited_note": inherited_note,
        "migrated_chat_sessions": migrated_chat_sessions,
        "item": item,
    }


def backfill_radar_creators_from_sqlite(
    storage: Storage,
    source_path: str | Path,
    *,
    dry_run: bool = False,
    include_unmatched_inactive: bool = True,
) -> dict[str, Any]:
    """Safely backfill missing creator metrics (followers/following/likes/works/bio) from a read-only local SQLite DB.

    Supports both `watchlist_creators`/`radar_creators` and `media_creators` schemas:
    - Opens source strictly read-only (`?mode=ro` + `PRAGMA query_only=ON`).
    - Normalizes localized platform names (e.g. Douyin/Xiaohongshu/Bilibili/WeChat).
    - Never maps outgoing X likes (`likes_collects_count`) into received `total_likes`.
    - Preserves manually edited local fields (`user_edited_fields_json` / `manual_edited=1`).
    - Inserts unmatched creators with metrics as `active=0` snapshots without enabling polling.
    - Also idempotently fills missing `radar_videos.score_ratio` where `weighted_score > 0`.
    """
    src_conn = _open_readonly_sqlite(source_path)
    try:
        tables = {
            str(r["name"])
            for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        src_table = next(
            (t for t in ("watchlist_creators", "media_creators", "radar_creators") if t in tables),
            None,
        )
        if not src_table:
            raise ValueError(
                "Source SQLite has none of watchlist_creators, media_creators, or radar_creators tables"
            )
        src_rows = [dict(r) for r in src_conn.execute(f"SELECT * FROM {src_table}").fetchall()]
    finally:
        src_conn.close()

    stats: dict[str, Any] = {
        "dry_run": bool(dry_run),
        "source_table": src_table,
        "source_rows": len(src_rows),
        "skipped_unsupported_platform": 0,
        "matched_existing": 0,
        "updated_existing": 0,
        "inserted_inactive": 0,
        "filled_fans": 0,
        "filled_follows": 0,
        "filled_total_likes": 0,
        "filled_works_count": 0,
        "filled_bio": 0,
        "filled_profile_url": 0,
        "video_ratios_filled": 0,
    }

    now = utc_now()
    with storage.connect() as conn:
        if not dry_run:
            conn.execute("BEGIN IMMEDIATE")
        if not _has_table(conn, "radar_creators"):
            raise RuntimeError("Target database does not have radar_creators table")

        existing_rows = [dict(r) for r in conn.execute("SELECT * FROM radar_creators").fetchall()]
        by_ck: dict[str, dict[str, Any]] = {}
        by_plat_uid: dict[tuple[str, str], dict[str, Any]] = {}
        by_plat_nick: dict[tuple[str, str], dict[str, Any]] = {}

        def _index_creator_row(row_dict: dict[str, Any], extra_uids: tuple[str, ...] = ()) -> None:
            ep = normalize_radar_platform(row_dict.get("platform"))
            ck_val = str(row_dict.get("creator_key") or "").strip()
            if ck_val:
                by_ck[ck_val] = row_dict
            for ak in _creator_aliases_for_row(row_dict):
                if ak:
                    by_ck[ak] = row_dict
            uid_cands: list[str] = [
                str(row_dict.get("creator_id") or ""),
                str(row_dict.get("handle_token") or ""),
                *extra_uids,
            ]
            if ":" in ck_val:
                uid_cands.append(ck_val.split(":", 1)[1])
            for cand in uid_cands:
                norm_u = str(cand or "").strip().lstrip("@").lower()
                if norm_u:
                    by_plat_uid.setdefault((ep, norm_u), row_dict)
            enick = str(row_dict.get("nickname") or "").strip().lower()
            if enick:
                by_plat_nick.setdefault((ep, enick), row_dict)

        for er in existing_rows:
            _index_creator_row(er)

        for raw in src_rows:
            norm_p = normalize_radar_platform(raw.get("platform"))
            if norm_p not in _SUPPORTED_BACKFILL_PLATFORMS:
                stats["skipped_unsupported_platform"] += 1
                continue
            platform_uid = str(raw.get("platform_uid") or "").strip()
            raw_creator_id = str(raw.get("creator_id") or "").strip()
            # Prefer real platform_uid over synthetic local creator_id (prevents duplicate clones on rename).
            uid = platform_uid or raw_creator_id
            nick = str(raw.get("nickname") or raw.get("name") or "").strip()
            if not uid and not nick:
                continue
            fans = _first_positive_or_present_int(raw, "current_fans", "fans_count", "followers")
            follows = _first_positive_or_present_int(raw, "follows_count", "following_count")
            # X outgoing likes are NOT received likes; only fill total_likes for received-likes platforms.
            likes = (
                _first_positive_or_present_int(raw, "total_likes", "likes_collects_count")
                if norm_p in _RECEIVED_LIKES_PLATFORMS
                else 0
            )
            works = _first_positive_or_present_int(raw, "works_count", "notes_count")
            bio = str(raw.get("bio") or "").strip()[:1000]
            profile_url = _sanitize_url(raw.get("profile_url"))
            avatar_url = _sanitize_url(raw.get("avatar_url"))

            puid_key = platform_uid.lstrip("@").lower()
            cid_key = raw_creator_id.lstrip("@").lower()
            nick_key = nick.lower()
            prospective_ck = _make_creator_key(norm_p, uid, "", nick or uid)
            target = by_plat_uid.get((norm_p, puid_key)) if puid_key else None
            if target is None and cid_key:
                target = by_plat_uid.get((norm_p, cid_key))
            if target is None and prospective_ck:
                target = by_ck.get(prospective_ck)
            if target is None and nick_key:
                target = by_plat_nick.get((norm_p, nick_key))

            if target is not None:
                stats["matched_existing"] += 1
                protected = set(_parse_str_list_json(target.get("user_edited_fields_json")))
                if _safe_bool_int(target.get("manual_edited"), 0) and not protected:
                    protected = set(_CREATOR_MANUAL_DEFAULT_PROTECTED)

                cur_fans = _safe_int(target.get("current_fans"), 0)
                cur_follows = _safe_int(target.get("follows_count"), 0)
                cur_likes = _safe_int(target.get("total_likes"), 0)
                cur_works = _safe_int(target.get("works_count"), 0)
                cur_bio = str(target.get("bio") or "").strip()
                cur_profile = str(target.get("profile_url") or "").strip()
                cur_avatar = str(target.get("avatar_url") or "").strip()

                updates: dict[str, Any] = {}
                if fans > cur_fans and "current_fans" not in protected and "follower_count" not in protected:
                    updates["current_fans"] = fans
                    stats["filled_fans"] += 1
                if follows > cur_follows and "follows_count" not in protected and "following_count" not in protected:
                    updates["follows_count"] = follows
                    stats["filled_follows"] += 1
                if likes > cur_likes and "total_likes" not in protected and "total_favorited" not in protected:
                    updates["total_likes"] = likes
                    stats["filled_total_likes"] += 1
                if works > cur_works and "works_count" not in protected and "work_count" not in protected:
                    updates["works_count"] = works
                    stats["filled_works_count"] += 1
                if bio and not cur_bio and "bio" not in protected:
                    updates["bio"] = bio
                    stats["filled_bio"] += 1
                if profile_url and not cur_profile and "profile_url" not in protected:
                    updates["profile_url"] = profile_url
                    stats["filled_profile_url"] += 1
                if avatar_url and not cur_avatar and "avatar_url" not in protected:
                    updates["avatar_url"] = avatar_url

                if updates:
                    stats["updated_existing"] += 1
                    target.update(updates)
                    if not dry_run:
                        sets = [f"{col} = ?" for col in updates]
                        params = [*updates.values(), now, str(target["creator_key"])]
                        sets.append("updated_at = ?")
                        conn.execute(
                            f"UPDATE radar_creators SET {', '.join(sets)} WHERE creator_key = ?",
                            params,
                        )
            elif include_unmatched_inactive and (fans > 0 or follows > 0 or likes > 0):
                stats["inserted_inactive"] += 1
                if fans > 0:
                    stats["filled_fans"] += 1
                if follows > 0:
                    stats["filled_follows"] += 1
                if likes > 0:
                    stats["filled_total_likes"] += 1
                if works > 0:
                    stats["filled_works_count"] += 1
                if bio:
                    stats["filled_bio"] += 1
                if profile_url:
                    stats["filled_profile_url"] += 1
                prospective_row: dict[str, Any] = {
                    "creator_key": prospective_ck,
                    "platform": norm_p,
                    "creator_id": uid,
                    "nickname": nick or uid,
                    "profile_url": profile_url,
                    "bio": bio,
                    "avatar_url": avatar_url,
                    "watch_group": "历史快照",
                    "watch_role": "snapshot",
                    "current_fans": fans,
                    "initial_fans": fans,
                    "follows_count": follows,
                    "total_likes": likes,
                    "works_count": works,
                    "pinned": 0,
                    "active": 0,
                    "manual_edited": 0,
                    "user_edited_fields_json": "[]",
                }
                if not dry_run:
                    new_row, _, _ = _upsert_creator_in_conn(
                        conn,
                        {
                            "platform": norm_p,
                            "creator_id": uid,
                            "nickname": nick or uid,
                            "profile_url": profile_url,
                            "bio": bio,
                            "avatar_url": avatar_url,
                            "watch_group": "历史快照",
                            "watch_role": "snapshot",
                            "current_fans": fans,
                            "initial_fans": fans,
                            "follows_count": follows,
                            "total_likes": likes,
                            "works_count": works,
                            "pinned": 0,
                            "active": 0,
                        },
                        now,
                        mode="import",
                    )
                    _index_creator_row(new_row or prospective_row, extra_uids=(platform_uid, raw_creator_id))
                else:
                    # Mirror the exact in-memory index update during dry_run so stats match real writes 1:1.
                    _index_creator_row(prospective_row, extra_uids=(platform_uid, raw_creator_id))

        # Idempotently fill missing score_ratio on radar_videos where weighted_score > 0
        if _has_table(conn, "radar_videos"):
            miss_rows = conn.execute(
                """
                SELECT video_key, creator_key, weighted_score, creator_median_score
                FROM radar_videos
                WHERE COALESCE(score_ratio, 0) <= 0 AND COALESCE(weighted_score, 0) > 0
                """
            ).fetchall()
            if miss_rows:
                ckeys = sorted({str(r["creator_key"] or "") for r in miss_rows if r["creator_key"]})
                med_map: dict[str, float] = {}
                for ck in ckeys:
                    sc_rows = conn.execute(
                        """
                        SELECT weighted_score FROM radar_videos
                        WHERE creator_key = ? AND COALESCE(weighted_score, 0) > 0
                        ORDER BY published_ts DESC, published_at DESC
                        LIMIT 20
                        """,
                        (ck,),
                    ).fetchall()
                    vals = [_safe_float(x[0], 0.0) for x in sc_rows if _safe_float(x[0], 0.0) > 0]
                    if len(vals) >= 2:
                        med_map[ck] = float(median(vals))
                for r in miss_rows:
                    ws = _safe_float(r["weighted_score"], 0.0)
                    cm = _safe_float(r["creator_median_score"], 0.0)
                    if cm <= 0:
                        cm = med_map.get(str(r["creator_key"] or ""), 0.0)
                    if cm > 0 and ws > 0:
                        sr = round(ws / max(cm, 1.0), 2)
                        stats["video_ratios_filled"] += 1
                        if not dry_run:
                            conn.execute(
                                """
                                UPDATE radar_videos
                                SET creator_median_score = CASE WHEN COALESCE(creator_median_score, 0) <= 0 THEN ? ELSE creator_median_score END,
                                    score_ratio = ?,
                                    updated_at = ?
                                WHERE video_key = ?
                                """,
                                (round(cm, 2), sr, now, str(r["video_key"])),
                            )

    return stats


def _make_radar_hint(text: str, action: str, params: dict[str, Any]) -> dict[str, Any]:
    """Deterministic hint strictly separated from untrusted radar content."""
    return {"text": text, "action": action, "params": params}


def mcp_get_radar_overview(storage: Storage) -> dict[str, Any]:
    """Read-only MCP tool: get_radar_overview() with physically separated {data, meta, hints} envelope."""
    ov = get_radar_overview(storage)
    data = {
        "active_creators": ov["active_creators"],
        "inactive_creators": ov["inactive_creators"],
        "total_creators": ov["total_creators"],
        "pinned_creators": ov["pinned_creators"],
        "pinned_inactive_creators": ov["pinned_inactive_creators"],
        "total_videos": ov["total_videos"],
        "viral_videos": ov["viral_videos"],
        "today_videos": ov["today_videos"],
        "videos_with_structured": ov["videos_with_structured"],
        "videos_with_viral_md": ov["videos_with_viral_md"],
        "legacy_unmatched_fav_count": ov["legacy_unmatched_fav_count"],
        "videos_with_raw_transcript": ov["videos_with_raw_transcript"],
        "deconstructions_count": ov["deconstructions_count"],
        "references_count": ov["references_count"],
        "platforms": ov["platforms"],
        "last_synced_at": ov["last_synced_at"],
        "recent_runs": [
            {
                "id": int(r.get("id") or 0),
                "platform": str(r.get("platform") or ""),
                "trigger": str(r.get("trigger") or ""),
                "status": str(r.get("status") or ""),
                "creators_checked": int(r.get("creators_checked") or 0),
                "videos_added": int(r.get("videos_added") or 0),
                "videos_updated": int(r.get("videos_updated") or 0),
                "finished_at": str(r.get("finished_at") or ""),
            }
            for r in ov["recent_runs"]
        ],
    }
    hints: list[dict[str, Any]] = []
    if ov["viral_videos"] > 0:
        hints.append(
            _make_radar_hint(
                f"Inspect top {min(15, ov['viral_videos'])} viral videos in Radar.",
                "search_radar_videos",
                {"query": "", "viral_only": True, "limit": 15},
            )
        )
    elif ov["total_videos"] > 0:
        hints.append(
            _make_radar_hint(
                f"Browse latest {min(15, ov['total_videos'])} tracked radar videos.",
                "search_radar_videos",
                {"query": "", "viral_only": False, "limit": 15},
            )
        )
    else:
        hints.append(
            _make_radar_hint(
                "Radar library is empty; import external SQLite or add creators first.",
                "get_radar_overview",
                {},
            )
        )

    return {
        "data": data,
        "meta": {
            "tool": "get_radar_overview",
            "estimated_tokens": estimate_tokens(data),
            "envelope": "isolated_data_hints",
        },
        "hints": hints[:2],
    }


def mcp_search_radar_videos(
    storage: Storage,
    *,
    query: str = "",
    platform: str | None = None,
    viral_only: bool = False,
    days: int | str | None = None,
    limit: int = 15,
) -> dict[str, Any]:
    """Read-only MCP tool: search_radar_videos() with physically separated {data, meta, hints} envelope."""
    lim = validate_limit(limit, default=15, minimum=1, maximum=50)
    plat_clean = normalize_radar_platform(platform) if platform and str(platform).strip().lower() != "all" else None
    res = list_radar_videos(
        storage,
        platform=plat_clean,
        viral_only=bool(viral_only),
        days=days,
        query=str(query or "").strip() or None,
        sort="score",
        limit=lim,
        offset=0,
    )
    compact_videos = [
        {
            "video_key": v["video_key"],
            "creator_key": v["creator_key"],
            "platform": v["platform"],
            "author_nickname": v["author_nickname"],
            "current_fans": v["current_fans"],
            "title": v["title"],
            "url": v["url"],
            "published_at": v["published_at"],
            "likes": v["likes"],
            "collects": v["collects"],
            "comments": v["comments"],
            "shares": v["shares"],
            "views": v["views"],
            "weighted_score": v["weighted_score"],
            "score_ratio": v["score_ratio"],
            "is_viral": bool(v["is_viral"]),
            "viral_tier": v["viral_tier"],
            "has_structured": bool(v["has_structured"]),
            "has_viral_md": bool(v["has_viral_md"]),
            "has_raw_transcript": bool(v["has_raw_transcript"]),
            "deconstruction_count": int(v["deconstruction_count"]),
            "in_favorites": bool(v["in_favorites"]),
            "favorite_item_id": v.get("favorite_item_id"),
        }
        for v in res["videos"]
    ]
    data = {
        "total": res["total"],
        "count": len(compact_videos),
        "viral_only": bool(viral_only),
        "platform": plat_clean or "all",
        "time_range": res.get("time_range", "all"),
        "videos": compact_videos,
    }
    hints: list[dict[str, Any]] = []
    if not viral_only and res["total"] > 0:
        hints.append(
            _make_radar_hint(
                "Filter to viral-only hits for higher signal.",
                "search_radar_videos",
                {"query": "", "viral_only": True, "limit": lim},
            )
        )
    hints.append(
        _make_radar_hint(
            "Check global radar overview and recent sync runs.",
            "get_radar_overview",
            {},
        )
    )
    return {
        "data": data,
        "meta": {
            "tool": "search_radar_videos",
            "total": res["total"],
            "returned": len(compact_videos),
            "estimated_tokens": estimate_tokens(data),
            "envelope": "isolated_data_hints",
        },
        "hints": hints[:2],
    }
