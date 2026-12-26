"""Unified local search engine across creators, viral radar videos, favorites, and skills.

Domain: Cross-module Search (100% Open-Core, zero network, zero AI calls)
IO: Reads local SQLite Storage (items, items_fts, item_transcripts, skills, and optional
    radar_creators/radar_videos tables) strictly in read-safe parameterized queries.
Docs: docs/开发文档.md (D-08), docs/产品文档.md (F-06, F-15).
"""

from __future__ import annotations

import unicodedata
from typing import TYPE_CHECKING, Any

from favbrain.config import validate_limit

if TYPE_CHECKING:
    from favbrain.storage import Storage

MAX_SEARCH_QUERY_CHARS = 200
MAX_SEARCH_TERMS = 12


def normalize_search_text(text: str | None) -> str:
    """Normalize search input/target using NFKC, collapsed whitespace, and casefold."""
    if not text:
        return ""
    norm = unicodedata.normalize("NFKC", str(text))
    return " ".join(norm.split()).casefold()


def compact_search_text(text: str | None) -> str:
    """Normalize text and remove all whitespace for forgiving CJK/ASCII name matching."""
    norm = normalize_search_text(text)
    return "".join(norm.split()) if norm else ""


def split_search_terms(raw_query: str | None, *, max_terms: int = MAX_SEARCH_TERMS) -> list[str]:
    """Split NFKC-normalized query into deduplicated non-empty tokens capped at max_terms."""
    norm = normalize_search_text(raw_query)
    if not norm:
        return []
    seen: set[str] = set()
    terms: list[str] = []
    for tok in norm.split():
        if not tok or tok in seen:
            continue
        seen.add(tok)
        terms.append(tok)
        if len(terms) >= max_terms:
            break
    return terms


def escape_sql_like(text: str, *, escape_char: str = "\\") -> str:
    """Escape SQL LIKE wildcard characters using the specified single escape character."""
    return (
        str(text or "")
        .replace(escape_char, escape_char + escape_char)
        .replace("%", escape_char + "%")
        .replace("_", escape_char + "_")
    )


def match_tier_score(
    query_norm: str,
    query_compact: str,
    terms: list[str],
    text: str | None,
) -> int:
    """Score how strongly a candidate text matches a normalized query (0 = no match)."""
    if not query_norm or not text:
        return 0
    cand = normalize_search_text(text)
    if not cand:
        return 0
    cand_compact = "".join(cand.split())
    if cand == query_norm or (query_compact and cand_compact == query_compact):
        return 100
    if cand.startswith(query_norm) or (query_compact and cand_compact.startswith(query_compact)):
        return 75
    if query_norm in cand or (len(query_compact) >= 2 and query_compact in cand_compact):
        return 55
    if terms and all(t in cand or (len(t) >= 2 and t in cand_compact) for t in terms):
        return 40
    if terms and any(t in cand or (len(t) >= 2 and t in cand_compact) for t in terms):
        return 15
    return 0


def _score_creator_row(
    q_norm: str,
    q_compact: str,
    terms: list[str],
    *,
    nickname: str,
    handle_token: str = "",
    creator_id: str = "",
    watch_group: str = "",
    bio: str = "",
    discovery_note: str = "",
    profile_url: str = "",
    alias_keys_json: str = "",
    creator_key: str = "",
    platform: str = "",
    platform_aliases: dict[str, str] | None = None,
) -> tuple[int, str]:
    """Compute highest relevance score and best matched field for a creator candidate."""
    best_score = 0
    best_field = "bio"

    nick_score = match_tier_score(q_norm, q_compact, terms, nickname)
    if nick_score == 100:
        nick_ranked = 100
    elif nick_score == 75:
        nick_ranked = 80
    elif nick_score == 55:
        nick_ranked = 60
    elif nick_score == 40:
        nick_ranked = 45
    else:
        nick_ranked = 0
    if nick_ranked > best_score:
        best_score = nick_ranked
        best_field = "nickname"

    for handle_val in (handle_token, creator_id, creator_key):
        hs = match_tier_score(q_norm, q_compact, terms, handle_val)
        if hs == 100:
            hr = 90
        elif hs == 75:
            hr = 70
        elif hs >= 55:
            hr = 50
        elif hs == 40:
            hr = 38
        else:
            hr = 0
        if hr > best_score:
            best_score = hr
            best_field = "handle"

    if watch_group:
        gs = match_tier_score(q_norm, q_compact, terms, watch_group)
        if gs >= 40 and 35 > best_score:
            best_score = 35
            best_field = "group"

    for meta_val in (bio, discovery_note, profile_url, alias_keys_json):
        if meta_val:
            ms = match_tier_score(q_norm, q_compact, terms, meta_val)
            if ms >= 40 and 25 > best_score:
                best_score = 25
                best_field = "bio"

    # Handle multi-term queries that span platform alias + nickname (e.g. "抖音 星辰").
    if best_score == 0 and terms:
        combined_parts = [nickname, handle_token, creator_id, watch_group, bio, discovery_note, profile_url, alias_keys_json, creator_key]
        if platform:
            combined_parts.append(platform)
            if platform_aliases:
                for alias_k, alias_v in platform_aliases.items():
                    if alias_v == platform:
                        combined_parts.append(alias_k)
        combined = " ".join(p for p in combined_parts if p)
        if match_tier_score(q_norm, q_compact, terms, combined) >= 40:
            best_score = 42 if all(
                t in normalize_search_text(nickname)
                or (platform_aliases and platform_aliases.get(t) == platform)
                for t in terms
            ) else 25
            best_field = "nickname" if best_score >= 42 else "bio"

    return best_score, best_field


def _clamp_query(raw_query: str | None) -> str:
    if not raw_query:
        return ""
    return unicodedata.normalize("NFKC", str(raw_query)).strip()[:MAX_SEARCH_QUERY_CHARS]


def _normalize_platform_pair(platform: str | None) -> tuple[str | None, str | None]:
    """Return (radar_platform_filter, items_platform_filter) keeping wechat/wechat_mp aligned."""
    raw = str(platform or "").strip().lower()
    if not raw or raw == "all":
        return None, None
    from favbrain.radar import normalize_radar_platform

    radar_plat = normalize_radar_platform(raw)
    if radar_plat == "wechat":
        return "wechat", "wechat"
    return radar_plat, raw


def _search_merged_creators(
    storage: Storage,
    *,
    q: str,
    q_norm: str,
    q_compact: str,
    terms: list[str],
    plat_radar: str | None,
    plat_items: str | None,
    creator_limit: int,
) -> tuple[list[dict[str, Any]], int]:
    """Search all radar_creators (active & inactive) plus favorites creators with zero pre-truncation."""
    from favbrain.radar import (
        PLATFORM_ALIASES,
        _attach_creator_metric_fields,
        _build_radar_creator_query_clause,
        _compute_creator_video_metrics,
        _creator_aliases_for_row,
        _fetch_creator_videos_schema_safe,
        _has_table,
        _safe_bool_int,
        _safe_int,
        _safe_optional_int,
        _table_columns,
        normalize_radar_platform,
    )

    fav_map: dict[tuple[str, str], dict[str, Any]] = {}
    radar_rows_matched: list[dict[str, Any]] = []
    videos_by_key: dict[str, list[dict[str, Any]]] = {}

    with storage.connect() as conn:
        items_cols = storage._items_columns(conn)
        if "author" in items_cols:
            fav_conds = ["TRIM(i.author) != ''"]
            fav_params: list[Any] = []
            if "deleted_at" in items_cols:
                fav_conds.append("i.deleted_at IS NULL")
            if plat_items:
                if plat_items == "podcast":
                    fav_conds.append("i.platform IN ('xiaoyuzhou', 'podcast_rss')")
                elif plat_items in ("wechat", "wechat_mp"):
                    fav_conds.append("LOWER(i.platform) IN ('wechat', 'wechat_mp')")
                else:
                    fav_conds.append("LOWER(i.platform) = ?")
                    fav_params.append(plat_items)
            unread_expr = "SUM(1 - COALESCE(i.is_read, 0))" if "is_read" in items_cols else "0"
            latest_expr = "MAX(i.created_at)" if "created_at" in items_cols else "''"
            for r in conn.execute(
                f"""
                SELECT i.platform, TRIM(i.author) AS author, COUNT(*) AS item_count,
                       {unread_expr} AS unread_count, {latest_expr} AS latest_at
                FROM items i
                WHERE {' AND '.join(fav_conds)}
                GROUP BY i.platform, TRIM(i.author)
                """,
                fav_params,
            ).fetchall():
                rp = normalize_radar_platform(r["platform"])
                na = normalize_search_text(r["author"])
                if not na:
                    continue
                k = (rp, na)
                prev = fav_map.get(k)
                if prev is None:
                    fav_map[k] = {
                        "platform": rp,
                        "author": str(r["author"]),
                        "item_count": int(r["item_count"] or 0),
                        "unread_count": int(r["unread_count"] or 0),
                        "latest_at": str(r["latest_at"] or ""),
                    }
                else:
                    prev["item_count"] += int(r["item_count"] or 0)
                    prev["unread_count"] += int(r["unread_count"] or 0)
                    if str(r["latest_at"] or "") > prev["latest_at"]:
                        prev["latest_at"] = str(r["latest_at"] or "")

        if _has_table(conn, "radar_creators"):
            rc_cols = _table_columns(conn, "radar_creators")
            conds: list[str] = []
            params: list[Any] = []
            if plat_radar and "platform" in rc_cols:
                if plat_radar == "wechat":
                    conds.append("c.platform IN ('wechat', 'wechat_mp')")
                else:
                    conds.append("c.platform = ?")
                    params.append(plat_radar)
            q_clause, q_params = _build_radar_creator_query_clause(q, rc_cols, alias="c")
            if q_clause:
                conds.append(q_clause)
                params.extend(q_params)
            where_sql = f"WHERE {' AND '.join(conds)}" if conds else ""
            raw_rows = conn.execute(f"SELECT c.* FROM radar_creators c {where_sql}", params).fetchall()
            radar_rows_matched = [dict(r) for r in raw_rows]

            if radar_rows_matched:
                all_keys = [ak for row_dict in radar_rows_matched for ak in _creator_aliases_for_row(row_dict)]
                for vr in _fetch_creator_videos_schema_safe(conn, all_keys):
                    videos_by_key.setdefault(str(vr.get("creator_key") or ""), []).append(vr)

    merged_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    scored_entries: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    for row in radar_rows_matched:
        plat_norm = normalize_radar_platform(row.get("platform"))
        nick = str(row.get("nickname") or "").strip()
        ck = str(row.get("creator_key") or "").strip()
        score, match_field = _score_creator_row(
            q_norm,
            q_compact,
            terms,
            nickname=nick,
            handle_token=str(row.get("handle_token") or ""),
            creator_id=str(row.get("creator_id") or ""),
            watch_group=str(row.get("watch_group") or ""),
            bio=str(row.get("bio") or ""),
            discovery_note=str(row.get("discovery_note") or ""),
            profile_url=str(row.get("profile_url") or ""),
            alias_keys_json=str(row.get("alias_keys_json") or ""),
            creator_key=ck,
            platform=plat_norm,
            platform_aliases=PLATFORM_ALIASES,
        )
        if score <= 0:
            continue

        norm_pair = (plat_norm, normalize_search_text(nick))
        fav_entry = fav_map.get(norm_pair)
        alias_keys = _creator_aliases_for_row(row)
        c_videos = [vr for ak in alias_keys for vr in videos_by_key.get(ak, ())]
        metrics = _compute_creator_video_metrics(c_videos, allow_local_metric_fallback=False)

        active_int = _safe_bool_int(row.get("active"), 1)
        fans_int = _safe_int(row.get("current_fans"), 0)
        fav_count = int(fav_entry["item_count"]) if fav_entry else 0
        source = "both" if fav_entry else "radar"
        source_priority = 2 if fav_entry else 1

        entry: dict[str, Any] = {
            "creator_key": ck,
            "platform": plat_norm,
            "nickname": nick or ck,
            "author": nick or ck,
            "handle_token": str(row.get("handle_token") or ""),
            "watch_group": str(row.get("watch_group") or ""),
            "bio": str(row.get("bio") or "")[:240],
            "current_fans": fans_int,
            "total_likes": _safe_int(row.get("total_likes"), 0),
            "follows_count": _safe_int(row.get("follows_count"), 0),
            "delta_fans_1d": _safe_optional_int(row.get("delta_fans_1d")),
            "works_count": max(_safe_int(row.get("works_count"), 0), metrics["synced_works_count"]),
            "synced_works_count": metrics["synced_works_count"],
            "viral_count": metrics["viral_count"],
            "favorite_count": fav_count,
            "pinned": _safe_bool_int(row.get("pinned"), 0),
            "active": active_int,
            "source": source,
            "match_field": match_field,
            "relevance_score": score,
            "latest_work_at": metrics["latest_work_at"] or (fav_entry["latest_at"] if fav_entry else ""),
        }
        _attach_creator_metric_fields(
            entry,
            platform=plat_norm,
            max_ratio=metrics["max_ratio"],
            avg_ratio=metrics["avg_ratio"],
            median_score=metrics["median_score"],
        )

        prev = merged_by_key.get(norm_pair)
        if prev is None:
            merged_by_key[norm_pair] = entry
        else:
            # Prefer active / higher score / higher fans row when duplicate radar keys share nickname+platform.
            prev_rank = (prev["relevance_score"], prev["active"], prev["current_fans"], prev["works_count"])
            cur_rank = (entry["relevance_score"], entry["active"], entry["current_fans"], entry["works_count"])
            if cur_rank > prev_rank:
                merged_by_key[norm_pair] = entry

    # Add favorites-only creators not already covered by radar_creators.
    for norm_pair, fav_entry in fav_map.items():
        if norm_pair in merged_by_key:
            continue
        author = fav_entry["author"]
        plat_norm = fav_entry["platform"]
        score, match_field = _score_creator_row(
            q_norm,
            q_compact,
            terms,
            nickname=author,
            platform=plat_norm,
            platform_aliases=PLATFORM_ALIASES,
        )
        if score <= 0:
            continue
        merged_by_key[norm_pair] = {
            "creator_key": "",
            "platform": plat_norm,
            "nickname": author,
            "author": author,
            "handle_token": "",
            "watch_group": "",
            "bio": "",
            "current_fans": 0,
            "follower_count": None,
            "total_likes": 0,
            "total_favorited": None,
            "follows_count": 0,
            "following_count": None,
            "delta_fans_1d": None,
            "works_count": fav_entry["item_count"],
            "synced_works_count": 0,
            "viral_count": 0,
            "viral_multiplier": None,
            "max_score_ratio": None,
            "avg_score_ratio": None,
            "favorite_count": fav_entry["item_count"],
            "pinned": 0,
            "active": 1,
            "source": "favorites",
            "match_field": match_field,
            "relevance_score": score,
            "latest_work_at": fav_entry["latest_at"],
        }

    for entry in merged_by_key.values():
        sp = 2 if entry["source"] == "both" else (1 if entry["source"] == "radar" else 0)
        sort_key = (
            -int(entry["relevance_score"]),
            -int(entry["active"]),
            -sp,
            -int(entry["current_fans"]),
            -int(entry["favorite_count"]),
            str(entry["nickname"]).casefold(),
        )
        scored_entries.append((sort_key, entry))

    scored_entries.sort(key=lambda pair: pair[0])
    total = len(scored_entries)
    return [entry for _, entry in scored_entries[:creator_limit]], total


def _search_radar_videos(
    storage: Storage,
    *,
    q: str,
    q_norm: str,
    q_compact: str,
    terms: list[str],
    plat_radar: str | None,
    radar_video_limit: int,
) -> tuple[list[dict[str, Any]], int]:
    """Search radar_videos with SQL relevance ranking and hydrated creator fan counts."""
    from favbrain.radar import (
        _build_radar_video_query_clause,
        _has_table,
        _radar_tables_ready,
        _safe_bool_int,
        _safe_float,
        _safe_int,
        _table_columns,
        normalize_radar_platform,
    )

    with storage.connect() as conn:
        if not _radar_tables_ready(conn):
            return [], 0
        rv_cols = _table_columns(conn, "radar_videos")
        rc_cols = _table_columns(conn, "radar_creators") if _has_table(conn, "radar_creators") else set()

        conds: list[str] = []
        params: list[Any] = []
        if plat_radar and "platform" in rv_cols:
            if plat_radar == "wechat":
                conds.append("v.platform IN ('wechat', 'wechat_mp')")
            else:
                conds.append("v.platform = ?")
                params.append(plat_radar)
        q_clause, q_params = _build_radar_video_query_clause(q, rv_cols, rc_cols, v_alias="v", c_alias="c")
        if q_clause:
            conds.append(q_clause)
            params.extend(q_params)
        where_sql = f"WHERE {' AND '.join(conds)}" if conds else ""

        join_sql = "LEFT JOIN radar_creators c ON c.creator_key = v.creator_key" if rc_cols else ""
        total = int(
            conn.execute(
                f"SELECT COUNT(*) FROM radar_videos v {join_sql} {where_sql}",
                params,
            ).fetchone()[0]
        )
        if total == 0:
            return [], 0

        esc_norm = escape_sql_like(q_norm)
        esc_compact = escape_sql_like(q_compact)
        like_sub = f"%{esc_norm}%"
        like_prefix = f"{esc_norm}%"
        like_compact = f"%{esc_compact}%"
        author_expr = "COALESCE(NULLIF(v.author_nickname, ''), c.nickname, '')" if rc_cols else "COALESCE(v.author_nickname, '')"
        hook_expr = "COALESCE(v.hook_formula, '')" if "hook_formula" in rv_cols else "''"
        ctype_expr = "COALESCE(v.content_type, '')" if "content_type" in rv_cols else "''"
        fav_id_expr = "v.favorite_item_id" if "favorite_item_id" in rv_cols else "NULL AS favorite_item_id"
        in_fav_expr = "COALESCE(v.in_favorites, 0) AS in_favorites" if "in_favorites" in rv_cols else "0 AS in_favorites"
        fans_expr = "COALESCE(c.current_fans, 0) AS current_fans" if rc_cols else "0 AS current_fans"

        rel_sql = (
            "CASE "
            "WHEN LOWER(TRIM(v.title)) = ? THEN 100 "
            f"WHEN LOWER(TRIM({author_expr})) = ? THEN 95 "
            "WHEN LOWER(TRIM(v.title)) LIKE ? ESCAPE '\\' THEN 80 "
            f"WHEN LOWER(TRIM({author_expr})) LIKE ? ESCAPE '\\' THEN 75 "
            "WHEN LOWER(v.title) LIKE ? ESCAPE '\\' THEN 65 "
            f"WHEN LOWER({author_expr}) LIKE ? ESCAPE '\\' "
            f"OR REPLACE(LOWER({author_expr}), ' ', '') LIKE ? ESCAPE '\\' THEN 55 "
            f"WHEN LOWER({hook_expr}) LIKE ? ESCAPE '\\' OR LOWER({ctype_expr}) LIKE ? ESCAPE '\\' THEN 40 "
            "ELSE 25 END"
        )
        rel_params = [
            q_norm,
            q_norm,
            like_prefix,
            like_prefix,
            like_sub,
            like_sub,
            like_compact,
            like_sub,
            like_sub,
        ]
        rows = conn.execute(
            f"""
            SELECT
                v.video_key, v.creator_key, v.platform, v.title, v.desc, v.url,
                v.published_at, v.published_ts, v.weighted_score, v.score_ratio,
                v.is_viral, {hook_expr} AS hook_formula, {ctype_expr} AS content_type,
                {in_fav_expr}, {fav_id_expr}, {fans_expr},
                {author_expr} AS resolved_author_nickname,
                {rel_sql} AS relevance_score
            FROM radar_videos v
            {join_sql}
            {where_sql}
            ORDER BY relevance_score DESC, v.is_viral DESC, v.weighted_score DESC, v.published_ts DESC, v.video_key ASC
            LIMIT ?
            """,
            [*rel_params, *params, radar_video_limit],
        ).fetchall()

    videos: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        author = str(d.pop("resolved_author_nickname", "") or "")
        title = str(d.get("title") or "")
        hook = str(d.get("hook_formula") or "")
        ctype = str(d.get("content_type") or "")
        if match_tier_score(q_norm, q_compact, terms, title) >= 55:
            match_field = "title"
        elif match_tier_score(q_norm, q_compact, terms, author) >= 55:
            match_field = "author"
        elif match_tier_score(q_norm, q_compact, terms, hook) >= 55 or match_tier_score(q_norm, q_compact, terms, ctype) >= 55:
            match_field = "hook"
        else:
            match_field = "desc"
        videos.append({
            "video_key": str(d.get("video_key") or ""),
            "creator_key": str(d.get("creator_key") or ""),
            "platform": normalize_radar_platform(d.get("platform")),
            "author_nickname": author,
            "title": title,
            "desc": str(d.get("desc") or "")[:180],
            "url": str(d.get("url") or ""),
            "published_at": str(d.get("published_at") or ""),
            "published_ts": _safe_int(d.get("published_ts"), 0),
            "current_fans": _safe_int(d.get("current_fans"), 0),
            "weighted_score": round(_safe_float(d.get("weighted_score"), 0.0), 2),
            "score_ratio": round(_safe_float(d.get("score_ratio"), 0.0), 2),
            "is_viral": _safe_bool_int(d.get("is_viral"), 0),
            "hook_formula": hook,
            "content_type": ctype,
            "in_favorites": _safe_bool_int(d.get("in_favorites"), 0),
            "favorite_item_id": int(d["favorite_item_id"]) if d.get("favorite_item_id") is not None else None,
            "match_field": match_field,
            "relevance_score": _safe_int(d.get("relevance_score"), 25),
        })
    return videos, total


def unified_search(
    storage: Storage,
    *,
    query: str,
    platform: str | None = None,
    limit: int = 30,
    creator_limit: int = 12,
    radar_video_limit: int = 12,
    item_limit: int | None = None,
    include_skills: bool = True,
) -> dict[str, Any]:
    """Run unified local search across merged creators, radar videos, favorite items, and skills."""
    eff_limit = validate_limit(limit, default=30, minimum=1, maximum=200)
    eff_creator_limit = validate_limit(creator_limit, default=12, minimum=1, maximum=50)
    eff_radar_limit = validate_limit(radar_video_limit, default=12, minimum=1, maximum=50)
    eff_item_limit = (
        validate_limit(item_limit, default=eff_limit, minimum=1, maximum=200)
        if item_limit is not None
        else eff_limit
    )

    q = _clamp_query(query)
    q_norm = normalize_search_text(q)
    q_compact = compact_search_text(q)
    terms = split_search_terms(q)
    plat_radar, plat_items = _normalize_platform_pair(platform)

    if not q:
        items = storage.list_items(query=None, platform=plat_items, limit=eff_item_limit)
        items_total = storage.count_items(query=None, platform=plat_items)
        skills = storage.list_skills(query=None, limit=eff_item_limit) if include_skills else []
        return {
            "query": "",
            "normalized_query": "",
            "creators": [],
            "creators_total": 0,
            "radar_videos": [],
            "radar_videos_total": 0,
            "items": items,
            "items_total": items_total,
            "skills": skills,
            "counts": {
                "creators": 0,
                "radar_videos": 0,
                "items": items_total,
                "skills": len(skills),
            },
        }

    creators, creators_total = _search_merged_creators(
        storage,
        q=q,
        q_norm=q_norm,
        q_compact=q_compact,
        terms=terms,
        plat_radar=plat_radar,
        plat_items=plat_items,
        creator_limit=eff_creator_limit,
    )
    radar_videos, radar_videos_total = _search_radar_videos(
        storage,
        q=q,
        q_norm=q_norm,
        q_compact=q_compact,
        terms=terms,
        plat_radar=plat_radar,
        radar_video_limit=eff_radar_limit,
    )
    items_total = storage.count_items(query=q, platform=plat_items)
    items = storage.list_items(query=q, platform=plat_items, sort="relevance", limit=eff_item_limit)
    skills = storage.list_skills(query=q, limit=eff_item_limit) if include_skills else []

    return {
        "query": q,
        "normalized_query": q_norm,
        "creators": creators,
        "creators_total": creators_total,
        "radar_videos": radar_videos,
        "radar_videos_total": radar_videos_total,
        "items": items,
        "items_total": items_total,
        "skills": skills,
        "counts": {
            "creators": creators_total,
            "radar_videos": radar_videos_total,
            "items": items_total,
            "skills": len(skills),
        },
    }
