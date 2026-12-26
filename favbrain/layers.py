"""Layered knowledge disclosure (LOD 0/1/2) and Phase 1 intent-level action primitives.

Domain: Record System LOD Projection & Agent Action Layer
IO: Read-only queries against local SQLite Storage and gzipped transcript archive.
Docs: docs/guide.md.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import math
import re
from typing import Any

from favbrain.config import normalize_markdown, validate_limit, validate_offset
from favbrain.item_chat import get_item_chat_summary_for_lod
from favbrain.storage import Storage, utc_now

VALID_GOALS: tuple[str, ...] = ("research", "script", "build")
VALID_SLICE_VIEWS: tuple[str, ...] = ("outline", "structured", "transcript", "raw", "notes")
VALID_PLATFORMS: frozenset[str] = frozenset(
    {"douyin", "xiaohongshu", "bilibili", "youtube", "x", "github", "podcast", "xiaoyuzhou", "podcast_rss", "web"}
)
MAX_SLICE_LINES = 200
MAX_HINTS = 2
MAX_HEAD_SUMMARY_CHARS = 300
MAX_ONE_LINER_CHARS = 120
MAX_CANDIDATES = 500

_HTML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_TIMESTAMP_LINE_RE = re.compile(r"^\s*(?:[-*+]\s*)?`?\[(\d{1,2}:\d{2}(?::\d{2})?)\]`?\s*(.*)$")
_MD_SYNTAX_RE = re.compile(r"(?:^#+\s*|^[>*+-]\s*|\*\*|__|`|\[([^\]]+)\]\([^)]+\))")
_WHITESPACE_RE = re.compile(r"\s+")
_TOPIC_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_+.-]{1,24}|[\u4e00-\u9fff]{2,8}")

_STOP_TOPICS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "with", "from", "that", "this", "your", "into", "about",
        "how", "why", "what", "when", "where", "using", "guide", "video", "post", "link",
        "http", "https", "www", "com", "org", "net",
        "如何", "怎么", "为什么", "什么", "一个", "这个", "那个", "我们", "你们", "他们",
        "可以", "真的", "其实", "今天", "分享", "推荐", "教程", "干货", "合集", "总结",
        "方法", "技巧", "经验", "实测", "彻底", "完整", "最新", "深度", "解析", "视频",
        "笔记", "收藏", "作品", "内容", "文章", "链接", "简介", "原文", "逐字稿", "未分类",
    }
)

_BUILD_KEYWORDS: tuple[str, ...] = (
    "github", "mcp", "cli", "sdk", "api", "python", "rust", "typescript", "javascript",
    "sqlite", "sql", "docker", "agent", "skill", "workflow", "open-source", "opensource",
    "repo", "code", "script", "architecture", "framework", "plugin", "tool", "automation",
    "开源", "脚本", "工程", "代码", "架构", "工具", "自动化", "复刻", "开发", "编程", "部署", "源码",
)

_AD_SUSPECT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"小黄车|橱窗同款|领券下单|限时优惠价|私信领(?:课|资料)|评论区扣\s*1", re.IGNORECASE),
    re.compile(r"广告合作|商业推广|恰饭|带货软广|赞助商|#ad\b|sponsored\s+by", re.IGNORECASE),
)

_AD_FACT_CHECK_RE = re.compile(
    r"暗广|软广|高风险|商业推广|带货推广|疑似推广|promotional|sponsored|high[\s_-]?risk",
    re.IGNORECASE,
)


def estimate_tokens(value: Any) -> int:
    """Fast deterministic token estimator for mixed CJK and ASCII text/JSON."""
    if value is None:
        return 0
    if not isinstance(value, str):
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    else:
        text = value
    if not text:
        return 0
    non_ascii = sum(1 for ch in text if ord(ch) > 127)
    ascii_chars = len(text) - non_ascii
    return max(1, int(math.ceil(non_ascii * 1.1 + ascii_chars / 4.0)))


def _parse_iso_utc(raw: str | None) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _clean_plain_line(raw: str) -> str:
    text = _HTML_COMMENT_RE.sub("", str(raw or ""))
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"^[\s>#*\-•]+", "", text)
    text = text.replace("**", "").replace("__", "").replace("`", "")
    return _WHITESPACE_RE.sub(" ", text).strip()


def _truncate_chars(text: str, limit: int) -> str:
    clean = str(text or "").strip()
    if len(clean) <= limit:
        return clean
    if limit <= 1:
        return clean[:limit]
    return clean[: limit - 1].rstrip(" ，。、；;,:") + "…"


def _safe_json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def _extract_one_liner(
    *,
    structured_md: str,
    summary: str,
    personal_note: str,
    title: str,
) -> str:
    """Distill a single concise conclusion sentence (<= MAX_ONE_LINER_CHARS)."""
    struct_clean = _HTML_COMMENT_RE.sub("", normalize_markdown(structured_md or "")).strip()
    if struct_clean:
        # Prefer explicit thesis / core conclusion callout lines when present.
        for raw_line in struct_clean.splitlines():
            s = raw_line.strip()
            if not s or s.startswith("|") or s.startswith("```"):
                continue
            if any(k in s for k in ("核心主线", "核心结论", "一句话总结", "核心观点", "TL;DR", "Summary")):
                plain = _clean_plain_line(s)
                if len(plain) >= 8:
                    return _truncate_chars(plain, MAX_ONE_LINER_CHARS)
        for raw_line in struct_clean.splitlines():
            s = raw_line.strip()
            if not s or s.startswith("#") or s.startswith("|") or s.startswith("```") or s.startswith("---"):
                continue
            plain = _clean_plain_line(s)
            if len(plain) >= 8:
                return _truncate_chars(plain, MAX_ONE_LINER_CHARS)

    sum_clean = _clean_plain_line(summary or "")
    if sum_clean and not sum_clean.startswith("已保存条目骨架（受小红书/抖音登录墙限制"):
        return _truncate_chars(sum_clean, MAX_ONE_LINER_CHARS)

    note_clean = _clean_plain_line(personal_note or "")
    if note_clean:
        return _truncate_chars(note_clean, MAX_ONE_LINER_CHARS)

    return _truncate_chars(_clean_plain_line(title or ""), MAX_ONE_LINER_CHARS)


def _classify_judgment(
    *,
    judgment_obj: dict[str, Any] | None,
    fact_check_md: str,
    title: str,
    summary: str,
    raw_text: str,
) -> dict[str, str]:
    """Return normalized judgment badge {verdict: verified|ad_suspect|unverified, label, note}."""
    j = judgment_obj if isinstance(judgment_obj, dict) and judgment_obj else {}
    fc = normalize_markdown(fact_check_md or "").strip()
    level = str(j.get("verdict_level") or "").strip().lower()
    conf_sum = _clean_plain_line(str(j.get("confidence_summary") or ""))

    if level == "high_risk":
        return {
            "verdict": "ad_suspect",
            "label": "高风险 / 疑似软广",
            "note": _truncate_chars(conf_sum or "核查判定高风险或存在明显推广/逻辑漏洞", 80),
        }
    if level in ("high_trust", "mixed"):
        combined_j = f"{j.get('verdict_label', '')} {conf_sum}"
        if _AD_FACT_CHECK_RE.search(combined_j) and level != "high_trust":
            return {
                "verdict": "ad_suspect",
                "label": "疑似推广",
                "note": _truncate_chars(conf_sum or "核查提示存在推广或边界隐患", 80),
            }
        return {
            "verdict": "verified",
            "label": "已鉴真" if level == "high_trust" else "已核查",
            "note": _truncate_chars(conf_sum or str(j.get("verdict_label") or "已完成事实与逻辑核查"), 80),
        }
    if fc:
        if _AD_FACT_CHECK_RE.search(fc):
            return {
                "verdict": "ad_suspect",
                "label": "疑似暗广 / 需警惕",
                "note": _truncate_chars(_clean_plain_line(fc.splitlines()[0]), 80),
            }
        return {
            "verdict": "verified",
            "label": "已鉴真",
            "note": _truncate_chars(_clean_plain_line(fc.splitlines()[0]), 80),
        }

    # Lightweight deterministic promo heuristic on unverified items
    sample = f"{title}\n{summary}\n{raw_text[:800]}"
    hits = sum(1 for pat in _AD_SUSPECT_PATTERNS if pat.search(sample))
    if hits >= 1:
        return {
            "verdict": "ad_suspect",
            "label": "含推广特征",
            "note": "正文含引流/带货关键词，调研视角已自动降权",
        }

    return {
        "verdict": "unverified",
        "label": "待鉴真",
        "note": "尚未执行事实核查",
    }


def _collect_assets(row: dict[str, Any], *, has_transcript: bool) -> list[str]:
    """Return ordered asset completeness flags for an item."""
    assets: list[str] = []
    if has_transcript:
        assets.append("transcript")
    if str(row.get("structured_md") or "").strip():
        assets.append("structured")
    if str(row.get("deconstruct_status") or "") == "done" and str(row.get("deconstruct_md") or "").strip():
        assets.append("teardown")
    if str(row.get("storyboard_md") or "").strip():
        assets.append("storyboard")
    if str(row.get("personal_note") or "").strip():
        assets.append("note")
    if str(row.get("skill_slug") or "").strip():
        assets.append("skill")
    return assets


def _make_hint(text: str, action: str, params: dict[str, Any]) -> dict[str, Any]:
    """Construct a deterministic hint entry strictly separated from untrusted item data."""
    return {
        "text": str(text),
        "action": str(action),
        "params": dict(params),
    }


def _extract_recent_topics(rows: list[dict[str, Any]], *, max_topics: int = 8) -> list[dict[str, Any]]:
    """Extract high-frequency topic clusters from recent items' tags, folders, and titles."""
    counter: Counter[str] = Counter()
    display_case: dict[str, str] = {}

    def _add(raw_tok: str, weight: int = 1) -> None:
        tok = raw_tok.strip()
        if len(tok) < 2 or len(tok) > 24:
            return
        low = tok.lower()
        if low in _STOP_TOPICS or tok.isdigit():
            return
        counter[low] += weight
        if low not in display_case or (tok != low and display_case[low] == low):
            display_case[low] = tok

    for row in rows:
        meta = _safe_json_dict(row.get("source_meta_json"))
        tags = meta.get("tags")
        if isinstance(tags, list):
            for tag in tags:
                if isinstance(tag, str):
                    _add(tag, weight=3)
        fname = str(row.get("folder_name") or "").strip()
        if fname:
            _add(fname, weight=2)
        title = str(row.get("title") or "")
        seen_in_title: set[str] = set()
        for m in _TOPIC_TOKEN_RE.finditer(title):
            tok = m.group(0).strip()
            low = tok.lower()
            if low in seen_in_title:
                continue
            seen_in_title.add(low)
            _add(tok, weight=1)

    out: list[dict[str, Any]] = []
    for low, count in counter.most_common(max_topics * 2):
        if len(out) >= max_topics:
            break
        out.append({"topic": display_case.get(low, low), "count": int(count)})
    return out


def _normalize_platform_param(platform: str | None) -> str | None:
    if platform is None:
        return None
    clean = str(platform).strip().lower()
    if not clean or clean == "all":
        return None
    if clean not in VALID_PLATFORMS:
        raise ValueError(f"Unsupported platform filter: {clean}")
    return clean


def _normalize_folder_id_param(folder_id: Any) -> int | None:
    if folder_id is None or folder_id == "":
        return None
    if isinstance(folder_id, bool):
        raise ValueError("folder_id must be a non-negative integer")
    if isinstance(folder_id, str):
        s = folder_id.strip()
        if not s:
            return None
        if not s.isdigit():
            raise ValueError("folder_id must be a non-negative integer")
        return int(s)
    if isinstance(folder_id, int):
        if folder_id < 0:
            raise ValueError("folder_id must be a non-negative integer")
        return folder_id
    raise ValueError("folder_id must be a non-negative integer")


def _select_item_columns_sql(cols: set[str], has_t: bool) -> str:
    """Build backward-compatible SELECT expressions for read-only legacy databases."""
    parts = [
        "i.id",
        "i.url",
        "i.platform",
        "i.title",
        "i.author",
        "i.summary",
        "i.raw_text",
        "i.transcript_path",
        "i.duration_sec",
        "i.folder_id",
        "i.is_read",
        "i.status",
        "i.structured_md",
        "i.fact_check_md",
        "i.deconstruct_md",
        "i.deconstruct_status",
        "i.source_meta_json",
        "i.created_at",
        "i.updated_at",
        "i.personal_note" if "personal_note" in cols else "'' AS personal_note",
        "i.likes" if "likes" in cols else "0 AS likes",
        "i.collects" if "collects" in cols else "0 AS collects",
        "i.shares" if "shares" in cols else "0 AS shares",
        "i.comments" if "comments" in cols else "0 AS comments",
        "i.views" if "views" in cols else "0 AS views",
        "i.is_favorite" if "is_favorite" in cols else "1 AS is_favorite",
        "i.storyboard_md" if "storyboard_md" in cols else "'' AS storyboard_md",
        "i.judgment_json" if "judgment_json" in cols else "'{}' AS judgment_json",
        "f.slug AS folder_slug",
        "f.name AS folder_name",
        "f.icon AS folder_icon",
        "s.slug AS skill_slug",
        "s.name AS skill_name",
        "COALESCE(t.content, '') AS transcript_content" if has_t else "'' AS transcript_content",
    ]
    return ", ".join(parts)


def _row_has_transcript(storage: Storage, row: dict[str, Any]) -> bool:
    t_content = str(row.get("transcript_content") or "")
    tpath = str(row.get("transcript_path") or "").strip()
    meta = _safe_json_dict(row.get("source_meta_json"))
    if t_content.strip():
        return storage._compute_has_transcript(
            transcript_path=tpath or "indexed.md.gz",
            platform=str(row.get("platform") or ""),
            duration_sec=int(row.get("duration_sec") or 0),
            meta=meta,
            preloaded_md=t_content,
        )
    if not tpath:
        return False
    return storage._compute_has_transcript(
        transcript_path=tpath,
        platform=str(row.get("platform") or ""),
        duration_sec=int(row.get("duration_sec") or 0),
        meta=meta,
    )


def _build_head_summary(
    *,
    total_items: int,
    unread_count: int,
    folder_distribution: list[dict[str, Any]],
    recent_7d_count: int,
    recent_7d_topics: list[dict[str, Any]],
    funnel: dict[str, int],
    backlog: dict[str, int],
    skills_count: int,
) -> str:
    """Build a dense doorway HEAD summary strictly <= 300 chars."""
    if total_items == 0:
        return "收藏库为空（0 条）。可先导入链接或连接同步源，再调用 recall_for_task 按意图检索。"

    top_folders = "、".join(
        f"{_truncate_chars(f['name'], 10)}({f['count']})"
        for f in folder_distribution[:4]
        if int(f.get("count") or 0) > 0
    )
    top_topics = "、".join(
        _truncate_chars(t["topic"], 10) for t in recent_7d_topics[:4]
    )

    parts = [
        f"库内共{total_items}条（未读{unread_count}），近7天新增{recent_7d_count}条。",
        (
            f"漏斗：逐字稿{funnel['with_transcript']}/结构化{funnel['with_structured']}"
            f"/拆解分镜{funnel['with_teardown_or_storyboard']}/鉴真笔记{funnel['with_judgment_or_note']}/Skill{skills_count}。"
        ),
        (
            f"待办：未分类{backlog['unclassified_count']}、待结构化{backlog['unstructured_count']}、"
            f"待鉴真{backlog['unverified_count']}。"
        ),
    ]
    if top_folders:
        parts.append(f"主夹：{top_folders}。")
    if top_topics:
        parts.append(f"热词：{top_topics}。")

    text = "".join(parts)
    if len(text) <= MAX_HEAD_SUMMARY_CHARS:
        return text
    return _truncate_chars(text, MAX_HEAD_SUMMARY_CHARS)


def get_library_head(storage: Storage) -> dict[str, Any]:
    """LOD 0 doorway snapshot: <=300-char HEAD summary, funnel, folders, 7d topics, backlog, top 3, skills."""
    now_dt = datetime.now(timezone.utc)
    cutoff_7d = now_dt - timedelta(days=7)

    with storage.connect() as conn:
        cols = storage._items_columns(conn) if storage.read_only else {
            "personal_note", "likes", "collects", "shares", "comments", "views",
            "is_favorite", "storyboard_md", "judgment_json",
        }
        has_t = storage._has_table(conn, "item_transcripts") if storage.read_only else True
        select_sql = _select_item_columns_sql(cols, has_t)
        join_t = "LEFT JOIN item_transcripts t ON t.item_id = i.id" if has_t else ""
        raw_rows = conn.execute(
            f"""
            SELECT {select_sql}
            FROM items i
            LEFT JOIN folders f ON f.id = i.folder_id
            LEFT JOIN skills s ON s.item_id = i.id
            {join_t}
            WHERE i.deleted_at IS NULL
            ORDER BY i.updated_at DESC, i.id DESC
            """
        ).fetchall()
        folder_rows = conn.execute(
            """
            SELECT f.id, f.slug, f.name, f.icon, COUNT(i.id) AS count
            FROM folders f
            LEFT JOIN items i ON i.folder_id = f.id AND i.deleted_at IS NULL
            GROUP BY f.id
            ORDER BY count DESC, f.id ASC
            """
        ).fetchall()
        skill_rows = conn.execute(
            """
            SELECT s.slug, s.name, s.description, s.item_id
            FROM skills s
            LEFT JOIN items i ON i.id = s.item_id
            WHERE i.id IS NULL OR i.deleted_at IS NULL
            ORDER BY s.updated_at DESC, s.id DESC
            LIMIT 20
            """
        ).fetchall()

    # Deduplicate rows by item id in case multiple skills reference an item
    seen_ids: set[int] = set()
    rows: list[dict[str, Any]] = []
    for r in raw_rows:
        item_id = int(r["id"])
        if item_id in seen_ids:
            continue
        seen_ids.add(item_id)
        rows.append(dict(r))

    total_items = len(rows)
    unread_count = 0
    platform_counter: Counter[str] = Counter()
    recent_rows: list[dict[str, Any]] = []

    with_transcript = 0
    with_structured = 0
    with_teardown_or_storyboard = 0
    with_judgment_or_note = 0
    with_skill = 0
    unclassified_count = 0
    unstructured_count = 0
    unverified_count = 0
    full_library_tokens = 0

    scored_engagement: list[tuple[float, dict[str, Any]]] = []

    for row in rows:
        if not int(row.get("is_read") or 0):
            unread_count += 1
        plat = str(row.get("platform") or "web").strip().lower() or "web"
        if plat in ("xiaoyuzhou", "podcast_rss"):
            platform_counter["podcast"] += 1
        else:
            platform_counter[plat] += 1

        created_dt = _parse_iso_utc(row.get("created_at"))
        if created_dt is not None and created_dt >= cutoff_7d:
            recent_rows.append(row)

        has_tr = _row_has_transcript(storage, row)
        has_st = bool(str(row.get("structured_md") or "").strip())
        has_td = str(row.get("deconstruct_status") or "") == "done" and bool(str(row.get("deconstruct_md") or "").strip())
        has_sb = bool(str(row.get("storyboard_md") or "").strip())
        j_obj = _safe_json_dict(row.get("judgment_json"))
        has_fc = bool(str(row.get("fact_check_md") or "").strip())
        has_j = bool(j_obj) or has_fc
        has_note = bool(str(row.get("personal_note") or "").strip())
        has_sk = bool(str(row.get("skill_slug") or "").strip())

        if has_tr:
            with_transcript += 1
        if has_st:
            with_structured += 1
        else:
            unstructured_count += 1
        if has_td or has_sb:
            with_teardown_or_storyboard += 1
        if has_j or has_note:
            with_judgment_or_note += 1
        if not has_j:
            unverified_count += 1
        if has_sk:
            with_skill += 1
        if row.get("folder_id") is None:
            unclassified_count += 1

        # Estimate full library token footprint for context-savings telemetry
        full_library_tokens += estimate_tokens(
            "\n".join(
                part
                for part in (
                    str(row.get("title") or ""),
                    str(row.get("summary") or ""),
                    str(row.get("raw_text") or ""),
                    str(row.get("transcript_content") or ""),
                    str(row.get("structured_md") or ""),
                    str(row.get("deconstruct_md") or ""),
                    str(row.get("storyboard_md") or ""),
                    str(row.get("personal_note") or ""),
                )
                if part
            )
        )

        likes = int(row.get("likes") or 0)
        collects = int(row.get("collects") or 0)
        shares = int(row.get("shares") or 0)
        comments = int(row.get("comments") or 0)
        eng_score = (
            likes
            + collects * 2.0
            + shares * 3.0
            + comments * 2.0
            + (50.0 if has_note else 0.0)
            + (20.0 if has_sk else 0.0)
        )
        scored_engagement.append((eng_score, row))

    scored_engagement.sort(key=lambda pair: (pair[0], str(pair[1].get("updated_at") or ""), int(pair[1]["id"])), reverse=True)
    top_engaged = [
        {
            "id": int(r["id"]),
            "title": _truncate_chars(str(r.get("title") or ""), 80),
            "platform": str(r.get("platform") or "web"),
            "author": str(r.get("author") or ""),
            "likes": int(r.get("likes") or 0),
            "saves": int(r.get("collects") or 0),
            "folder_name": str(r.get("folder_name") or ""),
        }
        for _, r in scored_engagement[:3]
    ]

    folder_distribution = [
        {
            "id": int(fr["id"]),
            "slug": str(fr["slug"]),
            "name": str(fr["name"]),
            "icon": str(fr["icon"] or "📁"),
            "count": int(fr["count"] or 0),
        }
        for fr in folder_rows
    ]
    platform_distribution = dict(sorted(platform_counter.items(), key=lambda kv: (-kv[1], kv[0])))

    recent_7d_topics = _extract_recent_topics(recent_rows if recent_rows else rows[:30], max_topics=8)
    funnel = {
        "total": total_items,
        "with_transcript": with_transcript,
        "with_structured": with_structured,
        "with_teardown_or_storyboard": with_teardown_or_storyboard,
        "with_judgment_or_note": with_judgment_or_note,
        "with_skill": with_skill,
    }
    backlog = {
        "unclassified_count": unclassified_count,
        "unstructured_count": unstructured_count,
        "unverified_count": unverified_count,
    }
    skills = [
        {
            "slug": str(sr["slug"]),
            "name": str(sr["name"]),
            "item_id": int(sr["item_id"]) if sr["item_id"] is not None else None,
            "description": _truncate_chars(str(sr["description"] or ""), 90),
        }
        for sr in skill_rows
    ]

    summary_text = _build_head_summary(
        total_items=total_items,
        unread_count=unread_count,
        folder_distribution=folder_distribution,
        recent_7d_count=len(recent_rows),
        recent_7d_topics=recent_7d_topics,
        funnel=funnel,
        backlog=backlog,
        skills_count=len(skills),
    )

    from favbrain.push_actions import get_action_counts

    action_counts = get_action_counts(storage)

    data = {
        "summary_text": summary_text,
        "total_items": total_items,
        "unread_count": unread_count,
        "folder_distribution": folder_distribution,
        "platform_distribution": platform_distribution,
        "recent_7d_count": len(recent_rows),
        "recent_7d_topics": recent_7d_topics,
        "funnel": funnel,
        "backlog": backlog,
        "top_engaged": top_engaged,
        "skills": skills,
        "action_queue": {
            "ready_prompts": action_counts["ready_prompts"],
            "needs_confirm_count": action_counts["needs_confirm_count"],
            "detected_count": action_counts["detected_count"],
            "total_pending": action_counts["total_pending"],
        },
        "refreshed_at": utc_now(),
    }

    # Strictly deterministic hints — NEVER interpolate external item titles/topics/folders.
    hints: list[dict[str, Any]] = []
    if total_items > 0:
        hints.append(
            _make_hint(
                f"库内共 {total_items} 条（未读 {unread_count}、待结构化 {unstructured_count}）；"
                "按课题调资料请直接调 recall_for_task(topic='', goal='research', limit=8)，勿拉全量列表。",
                "recall_for_task",
                {"topic": "", "goal": "research", "limit": 8, "offset": 0},
            )
        )
        if action_counts["ready_prompts"] > 0 or action_counts["needs_confirm_count"] > 0:
            hints.append(
                _make_hint(
                    f"「推」层行动收件箱有 {action_counts['ready_prompts']} 条 Prompt 试跑初稿就绪、"
                    f"{action_counts['needs_confirm_count']} 条 Skill/风险项待确认；"
                    "请直接调 get_action_queue(status='active', limit=20) 验收或确认。",
                    "get_action_queue",
                    {"status": "active", "limit": 20},
                )
            )
        elif with_teardown_or_storyboard > 0 or len(recent_rows) > 0:
            hints.append(
                _make_hint(
                    f"近 7 天新增 {len(recent_rows)} 条、已拆解/分镜 {with_teardown_or_storyboard} 条；"
                    "写稿或选题请调 recall_for_task(topic='', goal='script', limit=8) 优先拉高互动与拆解卡。",
                    "recall_for_task",
                    {"topic": "", "goal": "script", "limit": 8, "offset": 0},
                )
            )
        else:
            hints.append(
                _make_hint(
                    f"已沉淀 {len(skills)} 个 Skill、待鉴真 {unverified_count} 条；"
                    "找工程方案或工具复刻请调 recall_for_task(topic='', goal='build', limit=8)。",
                    "recall_for_task",
                    {"topic": "", "goal": "build", "limit": 8, "offset": 0},
                )
            )
    else:
        hints.append(
            _make_hint(
                "当前库内为 0 条；入库后可再次调 get_library_head() 获取全局快照。",
                "get_library_head",
                {},
            )
        )

    est_tokens = estimate_tokens(data)
    meta = {
        "lod": 0,
        "total_items": total_items,
        "summary_chars": len(summary_text),
        "estimated_tokens": est_tokens,
        "full_text_tokens_saved": max(0, full_library_tokens - est_tokens),
    }
    return {
        "data": data,
        "meta": meta,
        "hints": hints[:MAX_HINTS],
    }


def _score_candidate(
    *,
    row: dict[str, Any],
    goal: str,
    assets: list[str],
    judgment: dict[str, str],
    topic: str,
    match_quote: str,
) -> tuple[float, list[str]]:
    """Compute goal-specific ranking score and concise reason badges."""
    score = 0.0
    reasons: list[str] = []
    asset_set = set(assets)

    likes = int(row.get("likes") or 0)
    collects = int(row.get("collects") or 0)
    shares = int(row.get("shares") or 0)
    comments = int(row.get("comments") or 0)
    plat = str(row.get("platform") or "web").strip().lower()
    raw_len = len(str(row.get("raw_text") or ""))

    eng_total = likes + collects * 2 + shares * 3 + comments * 2
    eng_boost = min(30.0, math.log10(1.0 + max(0, eng_total)) * 6.5)

    if goal == "script":
        if "teardown" in asset_set:
            score += 36.0
            reasons.append("爆款拆解")
        if "storyboard" in asset_set:
            score += 32.0
            reasons.append("全篇分镜")
        if eng_boost >= 12.0:
            score += eng_boost
            reasons.append("高赞藏互动")
        elif eng_boost > 0:
            score += eng_boost * 0.6
        if "structured" in asset_set:
            score += 18.0
            reasons.append("结构化精读")
        if "transcript" in asset_set:
            score += 14.0
            reasons.append("完整逐字稿")
        if plat in ("douyin", "xiaohongshu", "bilibili", "youtube"):
            score += 8.0
        if "note" in asset_set:
            score += 6.0
            reasons.append("含创作笔记")
        if judgment.get("verdict") == "ad_suspect":
            score -= 10.0

    elif goal == "research":
        verdict = judgment.get("verdict")
        if verdict == "verified":
            score += 38.0
            reasons.append("已鉴真非暗广")
        elif verdict == "ad_suspect":
            score -= 45.0
            reasons.append("疑似暗广降权")
        if "note" in asset_set:
            score += 26.0
            reasons.append("含个人笔记")
        if "structured" in asset_set:
            score += 22.0
            reasons.append("结构化精读")
        if "transcript" in asset_set:
            score += 18.0
            reasons.append("完整逐字稿")
        if raw_len >= 400:
            score += 6.0
            reasons.append("一手详稿")

    elif goal == "build":
        if "skill" in asset_set:
            score += 42.0
            reasons.append("已沉淀 Skill")
        if plat == "github":
            score += 32.0
            reasons.append("GitHub 仓库")
        meta = _safe_json_dict(row.get("source_meta_json"))
        tags_str = " ".join(str(t) for t in (meta.get("tags") or []) if isinstance(t, str))
        probe = " ".join(
            [
                str(row.get("title") or ""),
                str(row.get("summary") or ""),
                str(row.get("folder_name") or ""),
                tags_str,
                str(row.get("raw_text") or "")[:1200],
            ]
        ).lower()
        kw_hits = sum(1 for kw in _BUILD_KEYWORDS if kw in probe)
        if kw_hits >= 2:
            score += min(28.0, 12.0 + kw_hits * 3.5)
            reasons.append("工程/工具方案")
        elif kw_hits == 1:
            score += 10.0
            reasons.append("含技术线索")
        if "structured" in asset_set:
            score += 16.0
            reasons.append("结构化精读")
        if "note" in asset_set:
            score += 10.0
            reasons.append("含复刻笔记")
        if "transcript" in asset_set:
            score += 6.0
        if judgment.get("verdict") == "ad_suspect":
            score -= 15.0

    # Topic relevance boost when querying a concrete topic
    clean_topic = (topic or "").strip().lower()
    if clean_topic:
        title_low = str(row.get("title") or "").lower()
        terms = [t for t in clean_topic.split() if t][:8]
        if terms and all(t in title_low for t in terms):
            score += 14.0
            reasons.append("标题直击")
        elif match_quote:
            score += 8.0
            reasons.append("原话命中")

    return round(score, 1), reasons[:4]


def recall_for_task(
    storage: Storage,
    *,
    topic: str = "",
    goal: str = "research",
    limit: int = 8,
    offset: int = 0,
    platform: str | None = None,
    folder_id: int | None = None,
) -> dict[str, Any]:
    """LOD 1 intent-weighted index card recall. Never dumps full body or full transcript."""
    clean_goal = str(goal or "research").strip().lower()
    if clean_goal not in VALID_GOALS:
        raise ValueError(f"Field 'goal' must be one of: {', '.join(VALID_GOALS)}")
    clean_topic = str(topic or "").strip()
    clean_limit = validate_limit(limit, default=8, minimum=1, maximum=50)
    clean_offset = validate_offset(offset, default=0)
    clean_platform = _normalize_platform_param(platform)
    clean_folder_id = _normalize_folder_id_param(folder_id)

    with storage.connect() as conn:
        cols = storage._items_columns(conn) if storage.read_only else {
            "personal_note", "likes", "collects", "shares", "comments", "views",
            "is_favorite", "storyboard_md", "judgment_json",
        }
        has_t = storage._has_table(conn, "item_transcripts") if storage.read_only else True
        joins, where_sql, params = storage._build_item_filters(
            platform=clean_platform,
            folder_id=clean_folder_id,
            query=clean_topic or None,
            include_transcript_index=has_t,
        )
        total_matched = int(
            conn.execute(
                f"SELECT COUNT(DISTINCT i.id) FROM items i {' '.join(joins)} {where_sql}",
                params,
            ).fetchone()[0]
        )
        select_sql = _select_item_columns_sql(cols, has_t)
        raw_rows = conn.execute(
            f"""
            SELECT {select_sql}
            FROM items i
            {' '.join(joins)}
            {where_sql}
            ORDER BY i.updated_at DESC, i.id DESC
            LIMIT ?
            """,
            [*params, MAX_CANDIDATES],
        ).fetchall()

    seen_ids: set[int] = set()
    candidates: list[dict[str, Any]] = []
    for r in raw_rows:
        iid = int(r["id"])
        if iid in seen_ids:
            continue
        seen_ids.add(iid)
        candidates.append(dict(r))

    # Build lightweight author/folder lookup for related_refs
    by_author: dict[str, list[int]] = {}
    by_folder: dict[int, list[int]] = {}
    for c in candidates:
        cid = int(c["id"])
        auth = str(c.get("author") or "").strip()
        if auth:
            by_author.setdefault(auth, []).append(cid)
        fid = c.get("folder_id")
        if fid is not None:
            by_folder.setdefault(int(fid), []).append(cid)

    scored_cards: list[tuple[float, str, int, dict[str, Any], int]] = []

    for row in candidates:
        item_id = int(row["id"])
        has_tr = _row_has_transcript(storage, row)
        assets = _collect_assets(row, has_transcript=has_tr)
        j_obj = _safe_json_dict(row.get("judgment_json"))
        judgment = _classify_judgment(
            judgment_obj=j_obj,
            fact_check_md=str(row.get("fact_check_md") or ""),
            title=str(row.get("title") or ""),
            summary=str(row.get("summary") or ""),
            raw_text=str(row.get("raw_text") or ""),
        )
        one_liner = _extract_one_liner(
            structured_md=str(row.get("structured_md") or ""),
            summary=str(row.get("summary") or ""),
            personal_note=str(row.get("personal_note") or ""),
            title=str(row.get("title") or ""),
        )

        match_quote = ""
        match_field = ""
        match_line = 0
        if clean_topic:
            analysis_joined = "\n".join(
                p
                for p in (
                    str(row.get("structured_md") or ""),
                    str(row.get("fact_check_md") or ""),
                    str(row.get("deconstruct_md") or ""),
                )
                if p
            )
            match_quote, match_field, match_line = Storage._extract_match_quote(
                clean_topic,
                [
                    ("transcript", str(row.get("transcript_content") or "")),
                    ("raw_text", str(row.get("raw_text") or "")),
                    ("personal_note", str(row.get("personal_note") or "")),
                    ("summary", str(row.get("summary") or "")),
                    ("analysis", analysis_joined),
                    ("title", str(row.get("title") or "")),
                ],
                max_chars=180,
            )

        goal_score, score_reasons = _score_candidate(
            row=row,
            goal=clean_goal,
            assets=assets,
            judgment=judgment,
            topic=clean_topic,
            match_quote=match_quote,
        )

        related_refs: list[str] = []
        skill_slug = str(row.get("skill_slug") or "").strip()
        if skill_slug:
            related_refs.append(f"skill:{skill_slug}")
        auth = str(row.get("author") or "").strip()
        if auth:
            for other_id in by_author.get(auth, []):
                if other_id != item_id and len(related_refs) < 3:
                    related_refs.append(f"item:{other_id}")
        fid = row.get("folder_id")
        if fid is not None and len(related_refs) < 3:
            for other_id in by_folder.get(int(fid), []):
                ref = f"item:{other_id}"
                if other_id != item_id and ref not in related_refs and len(related_refs) < 3:
                    related_refs.append(ref)

        full_item_tokens = estimate_tokens(
            "\n".join(
                p
                for p in (
                    str(row.get("title") or ""),
                    str(row.get("summary") or ""),
                    str(row.get("raw_text") or ""),
                    str(row.get("transcript_content") or ""),
                    str(row.get("structured_md") or ""),
                    str(row.get("fact_check_md") or ""),
                    str(row.get("deconstruct_md") or ""),
                    str(row.get("storyboard_md") or ""),
                    str(row.get("personal_note") or ""),
                )
                if p
            )
        )

        card = {
            "id": item_id,
            "title": _truncate_chars(str(row.get("title") or ""), 120),
            "platform": str(row.get("platform") or "web"),
            "author": str(row.get("author") or ""),
            "folder_id": int(fid) if fid is not None else None,
            "folder_name": str(row.get("folder_name") or ""),
            "metrics": {
                "likes": int(row.get("likes") or 0),
                "saves": int(row.get("collects") or 0),
                "comments": int(row.get("comments") or 0),
                "shares": int(row.get("shares") or 0),
            },
            "created_at": str(row.get("created_at") or ""),
            "one_liner": one_liner,
            "judgment": judgment,
            "assets": assets,
            "match_quote": match_quote,
            "match_field": match_field,
            "match_line": int(match_line),
            "related_refs": related_refs,
            "goal_score": goal_score,
            "score_reasons": score_reasons,
        }
        scored_cards.append((goal_score, str(row.get("updated_at") or ""), item_id, card, full_item_tokens))

    scored_cards.sort(key=lambda tup: (tup[0], tup[1], tup[2]), reverse=True)
    page_slice = scored_cards[clean_offset : clean_offset + clean_limit]
    cards = [tup[3] for tup in page_slice]
    full_page_tokens = sum(tup[4] for tup in page_slice)

    returned = len(cards)
    effective_total = max(total_matched, len(scored_cards))
    has_more = (clean_offset + returned) < len(scored_cards)
    next_offset = (clean_offset + returned) if has_more else None

    data = {
        "goal": clean_goal,
        "topic": clean_topic,
        "platform": clean_platform,
        "folder_id": clean_folder_id,
        "items": cards,
    }

    # Strictly deterministic hints — ZERO untrusted item content.
    hints: list[dict[str, Any]] = []
    if cards:
        top_id = int(cards[0]["id"])
        hints.append(
            _make_hint(
                f"共命中 {effective_total} 条，已按 goal={clean_goal} 精选前 {returned} 条（仅目录卡不含全文）；"
                f"锁定条目请调 read_item_slice(id={top_id}, view='outline') 下钻。",
                "read_item_slice",
                {"id": top_id, "view": "outline", "line_start": 1, "line_end": MAX_SLICE_LINES},
            )
        )
        if has_more and next_offset is not None:
            remaining = len(scored_cards) - (clean_offset + returned)
            page_params: dict[str, Any] = {
                "goal": clean_goal,
                "limit": clean_limit,
                "offset": next_offset,
            }
            if clean_platform:
                page_params["platform"] = clean_platform
            if clean_folder_id is not None:
                page_params["folder_id"] = clean_folder_id
            hints.append(
                _make_hint(
                    f"当前为第 {clean_offset + 1}-{clean_offset + returned} 条，后续仍有 {remaining} 条；"
                    f"翻页请传 offset={next_offset}, limit={clean_limit}。",
                    "recall_for_task",
                    page_params,
                )
            )
        else:
            alt_goal = {"research": "script", "script": "build", "build": "research"}[clean_goal]
            alt_params: dict[str, Any] = {"goal": alt_goal, "limit": clean_limit, "offset": 0}
            if clean_platform:
                alt_params["platform"] = clean_platform
            if clean_folder_id is not None:
                alt_params["folder_id"] = clean_folder_id
            hints.append(
                _make_hint(
                    f"当前筛选范围内 {returned} 条已全部返回；如需换视角重排可切换 goal='{alt_goal}'。",
                    "recall_for_task",
                    alt_params,
                )
            )
    else:
        hints.append(
            _make_hint(
                "当前条件命中 0 条；可先调 get_library_head() 查看主夹与近 7 天热词，或清空平台/目录筛选后重试。",
                "get_library_head",
                {},
            )
        )

    est_tokens = estimate_tokens(data)
    meta = {
        "lod": 1,
        "goal": clean_goal,
        "total": effective_total,
        "returned": returned,
        "limit": clean_limit,
        "offset": clean_offset,
        "has_more": has_more,
        "next_offset": next_offset,
        "estimated_tokens": est_tokens,
        "full_text_tokens_saved": max(0, full_page_tokens - est_tokens),
    }
    return {
        "data": data,
        "meta": meta,
        "hints": hints[:MAX_HINTS],
    }


def _parse_markdown_outline(text: str, *, is_transcript: bool = False) -> list[dict[str, Any]]:
    """Build deterministic outline sections with 1-indexed [line_start, line_end] and optional timestamp."""
    cleaned = _HTML_COMMENT_RE.sub("", normalize_markdown(text or ""))
    lines = cleaned.splitlines()
    if not lines:
        return []

    total = len(lines)
    sections: list[dict[str, Any]] = []

    if is_transcript:
        # First inspect headings; if transcript is timestamped lines without headings, group into ~40-line chapters.
        heading_hits: list[tuple[int, str, str]] = []
        ts_hits: list[tuple[int, str, str]] = []
        for idx, line in enumerate(lines, start=1):
            m_h = _HEADING_RE.match(line.strip())
            if m_h:
                heading_hits.append((idx, _truncate_chars(_clean_plain_line(m_h.group(2)), 60), ""))
            else:
                m_ts = _TIMESTAMP_LINE_RE.match(line)
                if m_ts:
                    ts = m_ts.group(1)
                    body = _truncate_chars(_clean_plain_line(m_ts.group(2)), 52) or f"段落 {ts}"
                    ts_hits.append((idx, body, ts))

        if len(heading_hits) >= 2:
            for pos, (start_ln, title, ts) in enumerate(heading_hits[:24]):
                end_ln = (heading_hits[pos + 1][0] - 1) if pos + 1 < len(heading_hits) else total
                sections.append(
                    {"title": title, "line_start": start_ln, "line_end": max(start_ln, end_ln), "timestamp": ts}
                )
            return sections

        if ts_hits:
            step = max(1, len(ts_hits) // 8) if len(ts_hits) > 8 else 1
            sampled = ts_hits[::step][:10]
            for pos, (start_ln, title, ts) in enumerate(sampled):
                end_ln = (sampled[pos + 1][0] - 1) if pos + 1 < len(sampled) else total
                sections.append(
                    {"title": title, "line_start": start_ln, "line_end": max(start_ln, end_ln), "timestamp": ts}
                )
            return sections

    # Standard markdown headings
    headings: list[tuple[int, str]] = []
    for idx, line in enumerate(lines, start=1):
        m_h = _HEADING_RE.match(line.strip())
        if m_h:
            headings.append((idx, _truncate_chars(_clean_plain_line(m_h.group(2)), 60)))

    if headings:
        for pos, (start_ln, title) in enumerate(headings[:24]):
            end_ln = (headings[pos + 1][0] - 1) if pos + 1 < len(headings) else total
            sections.append(
                {"title": title, "line_start": start_ln, "line_end": max(start_ln, end_ln), "timestamp": ""}
            )
        return sections

    # Fallback chunking into 100-line slices
    chunk_size = 100
    for start_ln in range(1, total + 1, chunk_size):
        end_ln = min(total, start_ln + chunk_size - 1)
        first_non_empty = next((_clean_plain_line(ln) for ln in lines[start_ln - 1 : end_ln] if ln.strip()), "")
        label = _truncate_chars(first_non_empty, 52) or f"第 {start_ln}-{end_ln} 行"
        sections.append({"title": label, "line_start": start_ln, "line_end": end_ln, "timestamp": ""})
    return sections[:12]


def _find_related_items(storage: Storage, item: dict[str, Any], *, max_related: int = 2) -> list[dict[str, Any]]:
    """Find up to 2 related saved items by same author first, then same folder or platform."""
    item_id = int(item["id"])
    author = str(item.get("author") or "").strip()
    folder_id = item.get("folder_id")
    platform = str(item.get("platform") or "").strip()

    related: list[dict[str, Any]] = []
    seen: set[int] = {item_id}

    with storage.connect() as conn:
        if author:
            rows = conn.execute(
                """
                SELECT id, title, platform, author
                FROM items
                WHERE deleted_at IS NULL AND id != ? AND author = ?
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
                """,
                (item_id, author, max_related),
            ).fetchall()
            for r in rows:
                rid = int(r["id"])
                if rid not in seen and len(related) < max_related:
                    seen.add(rid)
                    related.append(
                        {
                            "id": rid,
                            "title": _truncate_chars(str(r["title"] or ""), 90),
                            "platform": str(r["platform"] or "web"),
                            "reason": "同作者",
                        }
                    )

        if len(related) < max_related and folder_id is not None:
            rows = conn.execute(
                """
                SELECT id, title, platform, author
                FROM items
                WHERE deleted_at IS NULL AND id != ? AND folder_id = ?
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
                """,
                (item_id, int(folder_id), max_related + 2),
            ).fetchall()
            for r in rows:
                rid = int(r["id"])
                if rid not in seen and len(related) < max_related:
                    seen.add(rid)
                    related.append(
                        {
                            "id": rid,
                            "title": _truncate_chars(str(r["title"] or ""), 90),
                            "platform": str(r["platform"] or "web"),
                            "reason": "同主题目录",
                        }
                    )

        if len(related) < max_related and platform:
            rows = conn.execute(
                """
                SELECT id, title, platform, author
                FROM items
                WHERE deleted_at IS NULL AND id != ? AND platform = ?
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
                """,
                (item_id, platform, max_related + 2),
            ).fetchall()
            for r in rows:
                rid = int(r["id"])
                if rid not in seen and len(related) < max_related:
                    seen.add(rid)
                    related.append(
                        {
                            "id": rid,
                            "title": _truncate_chars(str(r["title"] or ""), 90),
                            "platform": str(r["platform"] or "web"),
                            "reason": "同平台",
                        }
                    )

    return related[:max_related]


def _compose_notes_text(
    item: dict[str, Any],
    skill: dict[str, Any] | None,
    judgment: dict[str, str],
    chat_summary: dict[str, Any] | None = None,
) -> str:
    sections: list[str] = []
    note = normalize_markdown(str(item.get("personal_note") or "")).strip()
    if note:
        sections.append("## 个人笔记\n" + note)
    if chat_summary and int(chat_summary.get("chat_sessions_count") or 0) > 0:
        chat_lines = [f"## AI 对话会话（共 {int(chat_summary['chat_sessions_count'])} 个）"]
        for c in chat_summary.get("recent_chats") or []:
            preview = str(c.get("last_message_preview") or "").strip()
            line = f"- #{c.get('session_id')}「{c.get('title', '')}」（{int(c.get('message_count') or 0)} 条消息）"
            if preview:
                line += f"：{preview}"
            chat_lines.append(line)
        sections.append("\n".join(chat_lines))
    j_obj = item.get("judgment") if isinstance(item.get("judgment"), dict) else {}
    fc_md = normalize_markdown(str(item.get("fact_check_md") or "")).strip()
    if j_obj or fc_md:
        lines = [f"## 鉴真判断（{judgment['label']}）"]
        if j_obj.get("confidence_summary"):
            lines.append(str(j_obj["confidence_summary"]))
        if j_obj.get("actionable_takeaway"):
            lines.append(f"- 行动建议：{j_obj['actionable_takeaway']}")
        if fc_md:
            lines.append(fc_md)
        sections.append("\n".join(lines))
    td = normalize_markdown(str(item.get("deconstruct_md") or "")).strip()
    if td:
        sections.append("## 爆款拆解\n" + td)
    sb = normalize_markdown(str(item.get("storyboard_md") or "")).strip()
    if sb:
        sections.append("## 全篇分镜\n" + sb)
    if skill:
        sections.append(f"## 关联 Skill：{skill.get('name', '')} (`{skill.get('slug', '')}`)\n{skill.get('description', '')}")
    return "\n\n".join(sections).strip()


def read_item_slice(
    storage: Storage,
    item_id: int,
    *,
    view: str = "outline",
    line_start: int = 1,
    line_end: int | None = None,
) -> dict[str, Any]:
    """LOD 2 structure-aware drilldown with strict 200-line per-call cap and related items."""
    if isinstance(item_id, bool) or not isinstance(item_id, int) or item_id <= 0:
        raise ValueError("Field 'id' must be a positive integer")
    clean_view = str(view or "outline").strip().lower()
    if clean_view not in VALID_SLICE_VIEWS:
        raise ValueError(f"Field 'view' must be one of: {', '.join(VALID_SLICE_VIEWS)}")
    if isinstance(line_start, bool) or not isinstance(line_start, int) or line_start < 1:
        raise ValueError("Field 'line_start' must be an integer >= 1")
    if line_end is None:
        resolved_line_end = line_start + MAX_SLICE_LINES - 1
    else:
        if isinstance(line_end, bool) or not isinstance(line_end, int) or line_end < line_start:
            raise ValueError("Field 'line_end' must be an integer >= line_start")
        resolved_line_end = line_end

    item = storage.get_item(item_id, include_transcript=True)
    if not item or item.get("deleted_at"):
        raise LookupError(f"Item {item_id} not found")

    skill = storage.get_skill_by_item(item_id)
    transcript_md = normalize_markdown(str(item.get("transcript_md") or ""))
    # Fallback to item_transcripts table if transcript_md empty (e.g. indexed text)
    if not transcript_md.strip():
        with storage.connect() as conn:
            if storage._has_table(conn, "item_transcripts"):
                tr_row = conn.execute("SELECT content FROM item_transcripts WHERE item_id = ?", (item_id,)).fetchone()
                if tr_row and tr_row["content"]:
                    transcript_md = normalize_markdown(str(tr_row["content"]))

    structured_md = _HTML_COMMENT_RE.sub("", normalize_markdown(str(item.get("structured_md") or ""))).strip()
    raw_text = normalize_markdown(str(item.get("raw_text") or "")).strip()
    has_transcript = bool(item.get("has_transcript")) or bool(transcript_md.strip())

    judgment = _classify_judgment(
        judgment_obj=item.get("judgment") if isinstance(item.get("judgment"), dict) else None,
        fact_check_md=str(item.get("fact_check_md") or ""),
        title=str(item.get("title") or ""),
        summary=str(item.get("summary") or ""),
        raw_text=raw_text,
    )
    assets = _collect_assets(item, has_transcript=has_transcript)
    chat_summary = get_item_chat_summary_for_lod(storage, item_id, max_recent=2)
    notes_text = _compose_notes_text(item, skill, judgment, chat_summary=chat_summary)
    related_items = _find_related_items(storage, item, max_related=2)

    item_header = {
        "id": item_id,
        "title": str(item.get("title") or ""),
        "platform": str(item.get("platform") or "web"),
        "author": str(item.get("author") or ""),
        "url": str(item.get("url") or ""),
        "folder_id": item.get("folder_id"),
        "folder_name": str(item.get("folder_name") or ""),
        "created_at": str(item.get("created_at") or ""),
        "metrics": {
            "likes": int(item.get("likes") or 0),
            "saves": int(item.get("collects") or 0),
            "comments": int(item.get("comments") or 0),
            "shares": int(item.get("shares") or 0),
        },
        "assets": assets,
        "judgment": judgment,
    }

    full_item_tokens = estimate_tokens(
        "\n".join(
            p
            for p in (
                str(item.get("title") or ""),
                str(item.get("summary") or ""),
                raw_text,
                transcript_md,
                structured_md,
                notes_text,
            )
            if p
        )
    )

    t_lines = transcript_md.splitlines() if transcript_md.strip() else []
    s_lines = structured_md.splitlines() if structured_md.strip() else []
    r_lines = raw_text.splitlines() if raw_text.strip() else []

    hints: list[dict[str, Any]] = []

    if clean_view == "outline":
        notes_summary = {
            "personal_note_preview": _truncate_chars(str(item.get("personal_note") or "").strip(), 220),
            "judgment": judgment,
            "teardown_preview": _truncate_chars(_clean_plain_line(str(item.get("deconstruct_md") or "")), 180),
            "storyboard_preview": _truncate_chars(_clean_plain_line(str(item.get("storyboard_md") or "")), 180),
            "skill": {"slug": skill["slug"], "name": skill["name"]} if skill else None,
            "chat_sessions_count": int(chat_summary["chat_sessions_count"]),
            "recent_chats": chat_summary["recent_chats"],
        }
        data: dict[str, Any] = {
            "item": item_header,
            "view": "outline",
            "outline": {
                "structured": _parse_markdown_outline(structured_md, is_transcript=False),
                "transcript": _parse_markdown_outline(transcript_md, is_transcript=True),
                "raw": _parse_markdown_outline(raw_text, is_transcript=False),
            },
            "notes_summary": notes_summary,
            "chat_sessions_count": int(chat_summary["chat_sessions_count"]),
            "recent_chats": chat_summary["recent_chats"],
            "transcript_meta": {
                "available": len(t_lines) > 0,
                "total_lines": len(t_lines),
                "total_chars": len(transcript_md),
                "status": str(item.get("transcript_status") or ("full" if t_lines else "none")),
            },
            "structured_meta": {
                "available": len(s_lines) > 0,
                "total_lines": len(s_lines),
                "total_chars": len(structured_md),
            },
            "raw_meta": {
                "available": len(r_lines) > 0,
                "total_lines": len(r_lines),
                "total_chars": len(raw_text),
            },
            "related_items": related_items,
        }

        # Deterministic hints for outline view
        if len(t_lines) > 0:
            end_rec = min(MAX_SLICE_LINES, len(t_lines))
            hints.append(
                _make_hint(
                    f"条目 #{item_id} 逐字稿共 {len(t_lines)} 行，当前为大纲视图；"
                    f"精读原话请调 read_item_slice(id={item_id}, view='transcript', line_start=1, line_end={end_rec})。",
                    "read_item_slice",
                    {"id": item_id, "view": "transcript", "line_start": 1, "line_end": end_rec},
                )
            )
        elif len(s_lines) > 0:
            end_rec = min(MAX_SLICE_LINES, len(s_lines))
            hints.append(
                _make_hint(
                    f"条目 #{item_id} 结构化正文共 {len(s_lines)} 行，当前为大纲视图；"
                    f"下钻请调 read_item_slice(id={item_id}, view='structured', line_start=1, line_end={end_rec})。",
                    "read_item_slice",
                    {"id": item_id, "view": "structured", "line_start": 1, "line_end": end_rec},
                )
            )
        elif len(r_lines) > 0:
            end_rec = min(MAX_SLICE_LINES, len(r_lines))
            hints.append(
                _make_hint(
                    f"条目 #{item_id} 原始正文共 {len(r_lines)} 行，当前为大纲视图；"
                    f"下钻请调 read_item_slice(id={item_id}, view='raw', line_start=1, line_end={end_rec})。",
                    "read_item_slice",
                    {"id": item_id, "view": "raw", "line_start": 1, "line_end": end_rec},
                )
            )

        if len(s_lines) > 0 and len(t_lines) > 0:
            end_s = min(MAX_SLICE_LINES, len(s_lines))
            hints.append(
                _make_hint(
                    f"另有 {len(s_lines)} 行结构化精读可先速览；请调 read_item_slice(id={item_id}, view='structured', line_start=1, line_end={end_s})。",
                    "read_item_slice",
                    {"id": item_id, "view": "structured", "line_start": 1, "line_end": end_s},
                )
            )
        elif related_items:
            rel_id = int(related_items[0]["id"])
            hints.append(
                _make_hint(
                    f"已附带 {len(related_items)} 条同源/同主题关联收藏；横向对照请调 read_item_slice(id={rel_id}, view='outline')。",
                    "read_item_slice",
                    {"id": rel_id, "view": "outline", "line_start": 1, "line_end": MAX_SLICE_LINES},
                )
            )
        elif not hints:
            hints.append(
                _make_hint(
                    f"条目 #{item_id} 暂无长正文切片；可返回 recall_for_task 查看其他条目。",
                    "recall_for_task",
                    {"topic": "", "goal": "research", "limit": 8, "offset": 0},
                )
            )

        est_tokens = estimate_tokens(data)
        meta = {
            "lod": 2,
            "view": "outline",
            "line_start": 0,
            "line_end": 0,
            "total_lines": len(t_lines) or len(s_lines) or len(r_lines),
            "max_slice_lines": MAX_SLICE_LINES,
            "truncated": False,
            "next_line_start": None,
            "estimated_tokens": est_tokens,
            "full_text_tokens_saved": max(0, full_item_tokens - est_tokens),
        }
        return {
            "data": data,
            "meta": meta,
            "hints": hints[:MAX_HINTS],
        }

    # Content slice views: structured / transcript / raw / notes
    source_map = {
        "structured": structured_md,
        "transcript": transcript_md,
        "raw": raw_text,
        "notes": notes_text,
    }
    full_source = source_map[clean_view]
    all_lines = full_source.splitlines() if full_source.strip() else []
    total_lines = len(all_lines)

    # Hard upper cap of 200 lines per call
    capped_end = min(resolved_line_end, line_start + MAX_SLICE_LINES - 1)
    if total_lines == 0 or line_start > total_lines:
        sliced_lines: list[str] = []
        actual_start = 0
        actual_end = 0
        truncated = False
        next_line_start = None
    else:
        actual_start = line_start
        actual_end = min(total_lines, capped_end)
        sliced_lines = all_lines[actual_start - 1 : actual_end]
        truncated = actual_end < total_lines
        next_line_start = (actual_end + 1) if truncated else None

    data = {
        "item": item_header,
        "view": clean_view,
        "content": "\n".join(sliced_lines),
        "line_start": actual_start,
        "line_end": actual_end,
        "total_lines": total_lines,
        "truncated": truncated,
        "next_line_start": next_line_start,
        "related_items": related_items,
    }
    if clean_view == "notes":
        data["chat_sessions_count"] = int(chat_summary["chat_sessions_count"])
        data["recent_chats"] = chat_summary["recent_chats"]

    if truncated and next_line_start is not None:
        next_end = min(total_lines, next_line_start + MAX_SLICE_LINES - 1)
        hints.append(
            _make_hint(
                f"已返回条目 #{item_id} 的 {clean_view} 第 {actual_start}-{actual_end} 行（共 {total_lines} 行，单次上限 {MAX_SLICE_LINES} 行）；"
                f"继续下段请传 line_start={next_line_start}, line_end={next_end}。",
                "read_item_slice",
                {"id": item_id, "view": clean_view, "line_start": next_line_start, "line_end": next_end},
            )
        )
    else:
        hints.append(
            _make_hint(
                f"条目 #{item_id} 的 {clean_view} 视图已读至末尾（共 {total_lines} 行）；"
                f"切回大纲请调 read_item_slice(id={item_id}, view='outline')。",
                "read_item_slice",
                {"id": item_id, "view": "outline", "line_start": 1, "line_end": MAX_SLICE_LINES},
            )
        )

    if related_items:
        rel_id = int(related_items[0]["id"])
        hints.append(
            _make_hint(
                f"同源/同主题还有 {len(related_items)} 条关联收藏；对照阅读请调 read_item_slice(id={rel_id}, view='outline')。",
                "read_item_slice",
                {"id": rel_id, "view": "outline", "line_start": 1, "line_end": MAX_SLICE_LINES},
            )
        )

    est_tokens = estimate_tokens(data)
    meta = {
        "lod": 2,
        "view": clean_view,
        "line_start": actual_start,
        "line_end": actual_end,
        "total_lines": total_lines,
        "max_slice_lines": MAX_SLICE_LINES,
        "truncated": truncated,
        "next_line_start": next_line_start,
        "estimated_tokens": est_tokens,
        "full_text_tokens_saved": max(0, full_item_tokens - est_tokens),
    }
    return {
        "data": data,
        "meta": meta,
        "hints": hints[:MAX_HINTS],
    }
