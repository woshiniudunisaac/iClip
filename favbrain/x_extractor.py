"""Free zero-key X/Twitter compound status extractor with SSRF-safe link expansion and local ASR.

Domain: Ingestion (X / Twitter)
IO: Fetches public status metadata from fxtwitter/vxtwitter/syndication endpoints via SSRF-checked
    HTTP, expands up to 2 external public links (1 hop), and optionally invokes yt-dlp + local
    Whisper transcription (reusing favbrain.transcribe) with guaranteed temp cleanup.
Docs: README.md.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any, Callable

from favbrain.config import normalize_markdown
from favbrain.security import (
    ResolverFn,
    SSRFError,
    is_safe_http_url,
    redact_error,
    safe_fetch_bytes,
    validate_public_url,
)
from favbrain.storage import StaleClaimError, Storage
from favbrain.transcribe import (
    MIN_VALID_TRANSCRIPT_CHARS,
    _augmented_tool_env,
    _find_cli_binary,
    detect_local_asr_backend,
    transcribe_media_to_archive,
    update_item_source_meta,
)

URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>()\"'\]]+")
STATUS_PATH_RE = re.compile(r"^/(?:i/web|i|([A-Za-z0-9_]{1,32}))/status/(\d+)(?:/.*)?$")
X_STATUS_HOSTS = frozenset(
    {
        "x.com",
        "www.x.com",
        "twitter.com",
        "www.twitter.com",
        "mobile.twitter.com",
        "fxtwitter.com",
        "www.fxtwitter.com",
        "vxtwitter.com",
        "www.vxtwitter.com",
    }
)
EXCLUDED_EXTERNAL_DOMAINS = (
    "x.com",
    "twitter.com",
    "t.co",
    "twimg.com",
    "fxtwitter.com",
    "vxtwitter.com",
    "fixupx.com",
    "fixvx.com",
    "pic.twitter.com",
    "pic.x.com",
)
SKIP_LINK_EXTENSIONS = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".bmp",
    ".mp4",
    ".mov",
    ".webm",
    ".m3u8",
    ".mp3",
    ".wav",
    ".m4a",
    ".ogg",
    ".zip",
    ".tar",
    ".gz",
    ".bz2",
    ".xz",
    ".7z",
    ".rar",
    ".dmg",
    ".exe",
    ".pkg",
    ".iso",
)

SECTION_MAIN = "[主推原文]"
SECTION_ARTICLE = "[X 长文专栏]"
SECTION_QUOTE = "[引用原推]"
SECTION_LINKS = "[内嵌外链展开]"
SECTION_VIDEO = "[内嵌视频逐字稿]"
X_CONTENT_TYPE_PRIORITY: tuple[str, ...] = ("article", "video", "quote", "link", "post")

DEFAULT_MAX_LINKS = 2
DEFAULT_MAX_LINK_CHARS = 1200
DEFAULT_LINK_TIMEOUT_SEC = 8.0
DEFAULT_API_TIMEOUT_SEC = 12.0
MAX_LINK_FETCH_BYTES = 2 * 1024 * 1024
MAX_API_FETCH_BYTES = 4 * 1024 * 1024

FetcherFn = Callable[..., Any]


def _safe_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return max(0, int(value))
    try:
        return max(0, int(str(value).strip()))
    except (TypeError, ValueError):
        return 0


def _host_matches(host: str, domains: tuple[str, ...]) -> bool:
    clean = (host or "").strip().lower().rstrip(".")
    return any(clean == d or clean.endswith(f".{d}") for d in domains)


def _clean_url_token(raw: str) -> str:
    return (raw or "").strip().rstrip(".,;:!?)]}>\"'")


def parse_x_status_url(url: str) -> tuple[str, str] | None:
    """Parse an X/Twitter status URL into (user_handle_or_i, tweet_id)."""
    try:
        parsed = urllib.parse.urlparse((url or "").strip())
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    if host not in X_STATUS_HOSTS:
        return None
    match = STATUS_PATH_RE.match(parsed.path or "")
    if not match:
        return None
    user = (match.group(1) or "i").strip() or "i"
    tweet_id = match.group(2).strip()
    return user, tweet_id


def _is_expandable_external_url(url: str) -> bool:
    """Return True if url is an HTTP(S) link worth 1-hop expansion (excludes X/t.co/media)."""
    clean = _clean_url_token(url)
    if not is_safe_http_url(clean):
        return False
    try:
        parsed = urllib.parse.urlparse(clean)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or _host_matches(host, EXCLUDED_EXTERNAL_DOMAINS):
        return False
    path_low = (parsed.path or "").lower()
    if any(path_low.endswith(ext) for ext in SKIP_LINK_EXTENSIONS):
        return False
    return True


def _collect_external_links(candidates: list[str], *, limit: int = 10) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in candidates:
        clean = _clean_url_token(raw)
        if not clean or clean in seen:
            continue
        if not _is_expandable_external_url(clean):
            continue
        seen.add(clean)
        out.append(clean)
        if len(out) >= limit:
            break
    return out


def _extract_article_fields(article: Any) -> tuple[str, str, str, list[str]]:
    """Extract (title, body_text, cover_url, embedded_links) from an X Article object."""
    if not isinstance(article, dict):
        return "", "", "", []
    title = str(article.get("title") or "").strip()
    cover_url = ""
    cover_media = article.get("cover_media") or {}
    if isinstance(cover_media, dict):
        media_info = cover_media.get("media_info") or {}
        if isinstance(media_info, dict):
            cand = str(media_info.get("original_img_url") or media_info.get("url") or "").strip()
            if is_safe_http_url(cand):
                cover_url = cand
    elif isinstance(article.get("cover_image"), str) and is_safe_http_url(article["cover_image"]):
        cover_url = article["cover_image"].strip()

    body_parts: list[str] = []
    links: list[str] = []
    content = article.get("content")
    if isinstance(content, dict) and isinstance(content.get("blocks"), list):
        for blk in content["blocks"]:
            if not isinstance(blk, dict):
                continue
            txt = str(blk.get("text") or "").strip()
            if not txt:
                continue
            btype = str(blk.get("type") or "").lower()
            if btype in ("header-one", "header-two"):
                body_parts.append(f"## {txt}")
            elif btype == "header-three":
                body_parts.append(f"### {txt}")
            elif btype == "unordered-list-item":
                body_parts.append(f"- {txt}")
            elif btype == "ordered-list-item":
                body_parts.append(f"1. {txt}")
            elif btype == "blockquote":
                body_parts.append(f"> {txt}")
            else:
                body_parts.append(txt)
            links.extend(URL_IN_TEXT_RE.findall(txt))
        entity_map = content.get("entityMap") or {}
        if isinstance(entity_map, dict):
            for ent in entity_map.values():
                if isinstance(ent, dict):
                    data = ent.get("value", ent).get("data") if isinstance(ent.get("value", ent), dict) else None
                    if isinstance(data, dict) and isinstance(data.get("url"), str):
                        links.append(data["url"])
    elif isinstance(content, str) and content.strip():
        body_parts.append(content.strip())
        links.extend(URL_IN_TEXT_RE.findall(content))

    if not body_parts:
        fallback_body = str(
            article.get("plain_text")
            or article.get("text")
            or article.get("preview_text")
            or article.get("body")
            or ""
        ).strip()
        if fallback_body:
            body_parts.append(fallback_body)
            links.extend(URL_IN_TEXT_RE.findall(fallback_body))

    return title, "\n\n".join(body_parts).strip(), cover_url, links


def _extract_facet_and_entity_links(tweet: dict[str, Any]) -> list[str]:
    links: list[str] = []
    raw_text = tweet.get("raw_text")
    if isinstance(raw_text, dict):
        facets = raw_text.get("facets") or []
        if isinstance(facets, list):
            for f in facets:
                if not isinstance(f, dict):
                    continue
                if str(f.get("type") or "").lower() == "url":
                    rep = str(f.get("replacement") or f.get("original") or "").strip()
                    if rep:
                        links.append(rep)
    entities = tweet.get("entities")
    if isinstance(entities, dict):
        for u in entities.get("urls") or []:
            if isinstance(u, dict):
                exp = str(u.get("expanded_url") or u.get("url") or "").strip()
                if exp:
                    links.append(exp)
    for field_name in ("external_links", "urls"):
        vals = tweet.get(field_name)
        if isinstance(vals, list):
            for v in vals:
                if isinstance(v, str):
                    links.append(v)
                elif isinstance(v, dict):
                    cand = str(v.get("expanded_url") or v.get("url") or "").strip()
                    if cand:
                        links.append(cand)
    card = tweet.get("card")
    if isinstance(card, dict):
        for key in ("url", "expanded_url"):
            if isinstance(card.get(key), str):
                links.append(card[key])
    return links


def _format_author(display_name: str, handle: str) -> str:
    name = (display_name or "").strip()
    sc = (handle or "").strip().lstrip("@")
    if name and sc:
        return f"{name} (@{sc})"
    if sc:
        return f"@{sc}"
    return name


def _normalize_media_videos(raw_videos: Any) -> list[dict[str, Any]]:
    videos: list[dict[str, Any]] = []
    if not isinstance(raw_videos, list):
        return videos
    for v in raw_videos:
        if not isinstance(v, dict):
            continue
        url = str(v.get("url") or "").strip()
        if url and not is_safe_http_url(url):
            url = ""
        thumb = str(v.get("thumbnail_url") or v.get("thumbnail") or "").strip()
        if thumb and not is_safe_http_url(thumb):
            thumb = ""
        dur = v.get("duration") if v.get("duration") is not None else v.get("duration_sec")
        dur_sec = 0
        if isinstance(dur, (int, float)) and not isinstance(dur, bool):
            dur_sec = max(0, int(round(dur)))
        elif isinstance(dur, str) and dur.strip():
            try:
                dur_sec = max(0, int(round(float(dur.strip()))))
            except ValueError:
                dur_sec = 0
        # FxTwitter sometimes reports milliseconds on duration_ms.
        if dur_sec == 0 and v.get("duration_ms") is not None:
            dur_sec = max(0, _safe_int(v.get("duration_ms")) // 1000)
        videos.append(
            {
                "url": url,
                "duration_sec": dur_sec,
                "thumbnail_url": thumb,
                "width": _safe_int(v.get("width")),
                "height": _safe_int(v.get("height")),
            }
        )
    return videos


def _parse_quote_dict(quoted: Any) -> dict[str, Any] | None:
    """Parse a single layer of quoted tweet (never recurses into nested quotes)."""
    if not isinstance(quoted, dict):
        return None
    q_legacy = quoted.get("legacy") if isinstance(quoted.get("legacy"), dict) else quoted
    q_author = quoted.get("author") if isinstance(quoted.get("author"), dict) else {}
    q_user = quoted.get("user") if isinstance(quoted.get("user"), dict) else {}
    handle = str(
        q_author.get("screen_name")
        or q_author.get("username")
        or q_user.get("screen_name")
        or q_user.get("username")
        or quoted.get("user_screen_name")
        or ""
    ).strip().lstrip("@")
    name = str(
        q_author.get("name")
        or q_user.get("name")
        or quoted.get("user_name")
        or ""
    ).strip()

    q_note = quoted.get("note_tweet") or q_legacy.get("note_tweet")
    note_text = ""
    if isinstance(q_note, dict):
        note_text = str(
            q_note.get("text")
            or q_note.get("note_tweet_results", {}).get("result", {}).get("text")
            or ""
        ).strip()
    elif isinstance(q_note, str):
        note_text = q_note.strip()

    raw_text_field = quoted.get("raw_text")
    raw_text_str = raw_text_field.get("text", "") if isinstance(raw_text_field, dict) else (
        raw_text_field if isinstance(raw_text_field, str) else ""
    )
    text = str(
        note_text
        or raw_text_str
        or quoted.get("text")
        or q_legacy.get("full_text")
        or q_legacy.get("text")
        or ""
    ).strip()

    q_id = str(quoted.get("id") or quoted.get("tweetID") or quoted.get("rest_id") or q_legacy.get("id_str") or "").strip()
    q_url = str(quoted.get("url") or quoted.get("tweetURL") or "").strip()
    if not q_url and q_id:
        q_url = f"https://x.com/{handle or 'i'}/status/{q_id}"
    if q_url and not is_safe_http_url(q_url):
        q_url = ""

    media_parts: list[str] = []
    q_media = quoted.get("media") if isinstance(quoted.get("media"), dict) else {}
    q_vids = q_media.get("videos") if isinstance(q_media.get("videos"), list) else []
    q_photos = q_media.get("photos") if isinstance(q_media.get("photos"), list) else []
    if not q_vids and isinstance(quoted.get("media_extended"), list):
        q_vids = [m for m in quoted["media_extended"] if isinstance(m, dict) and str(m.get("type") or "").lower() in ("video", "gif")]
        q_photos = [m for m in quoted["media_extended"] if isinstance(m, dict) and str(m.get("type") or "").lower() == "image"]
    if not q_vids and isinstance(quoted.get("mediaDetails"), list):
        q_vids = [m for m in quoted["mediaDetails"] if isinstance(m, dict) and str(m.get("type") or "").lower() in ("video", "animated_gif")]
        q_photos = [m for m in quoted["mediaDetails"] if isinstance(m, dict) and str(m.get("type") or "").lower() == "photo"]
    if q_vids:
        media_parts.append(f"{len(q_vids)} 段视频")
    if q_photos:
        media_parts.append(f"{len(q_photos)} 张图片")

    q_links = _collect_external_links(
        _extract_facet_and_entity_links(quoted) + URL_IN_TEXT_RE.findall(text),
        limit=4,
    )
    if not text and not media_parts and not q_url:
        return None
    return {
        "author": _format_author(name, handle),
        "author_name": name,
        "handle": handle,
        "author_url": f"https://x.com/{handle}" if handle else "",
        "text": text,
        "url": q_url,
        "media_summary": "、".join(media_parts),
        "external_links": q_links,
    }


def parse_fxtwitter_tweet(payload: dict[str, Any], *, fallback_url: str = "") -> dict[str, Any]:
    """Normalize an api.fxtwitter.com status response."""
    tweet = payload.get("tweet") if isinstance(payload.get("tweet"), dict) else payload
    author_obj = tweet.get("author") if isinstance(tweet.get("author"), dict) else {}
    handle = str(author_obj.get("screen_name") or author_obj.get("username") or "").strip().lstrip("@")
    name = str(author_obj.get("name") or "").strip()
    author_url = str(author_obj.get("url") or (f"https://x.com/{handle}" if handle else "")).strip()
    if author_url and not is_safe_http_url(author_url):
        author_url = f"https://x.com/{handle}" if handle else ""

    tweet_id = str(tweet.get("id") or "").strip()
    url = str(tweet.get("url") or fallback_url or "").strip()
    if tweet_id and (not url or not parse_x_status_url(url)):
        url = f"https://x.com/{handle or 'i'}/status/{tweet_id}"

    raw_text_obj = tweet.get("raw_text")
    raw_text_str = raw_text_obj.get("text", "") if isinstance(raw_text_obj, dict) else (
        raw_text_obj if isinstance(raw_text_obj, str) else ""
    )
    note_obj = tweet.get("note_tweet")
    note_str = ""
    if isinstance(note_obj, dict):
        note_str = str(
            note_obj.get("text")
            or note_obj.get("note_tweet_results", {}).get("result", {}).get("text")
            or ""
        ).strip()
    elif isinstance(note_obj, str):
        note_str = note_obj.strip()
    main_text = str(note_str or raw_text_str or tweet.get("text") or "").strip()

    article_title, article_body, article_cover, article_links = _extract_article_fields(tweet.get("article"))
    quote = _parse_quote_dict(tweet.get("quote") or tweet.get("quoted_tweet"))

    media = tweet.get("media") if isinstance(tweet.get("media"), dict) else {}
    videos = _normalize_media_videos(media.get("videos"))
    images: list[dict[str, str]] = []
    for p in media.get("photos") or []:
        if isinstance(p, dict):
            purl = str(p.get("url") or "").strip()
            if is_safe_http_url(purl):
                images.append({"url": purl, "alt": str(p.get("altText") or p.get("alt") or "").strip()})

    cover_url = article_cover or (videos[0]["thumbnail_url"] if videos and videos[0].get("thumbnail_url") else "")
    if not cover_url and images:
        cover_url = images[0]["url"]

    duration_sec = max((int(v.get("duration_sec") or 0) for v in videos), default=0)

    link_candidates = (
        _extract_facet_and_entity_links(tweet)
        + article_links
        + URL_IN_TEXT_RE.findall(main_text)
        + (list(quote.get("external_links") or []) if quote else [])
    )
    external_links = _collect_external_links(link_candidates, limit=10)

    first_line = (article_title or (main_text.splitlines()[0] if main_text else url)).strip()
    title = first_line[:120] + ("…" if len(first_line) > 120 else "")

    metrics = {
        "likes": _safe_int(tweet.get("likes")),
        "collects": _safe_int(tweet.get("bookmarks")),
        "shares": _safe_int(tweet.get("retweets")),
        "comments": _safe_int(tweet.get("replies")),
        "views": _safe_int(tweet.get("views")),
    }
    return {
        "tweet_id": tweet_id,
        "url": url,
        "title": title,
        "author": _format_author(name, handle),
        "author_name": name,
        "author_handle": handle,
        "author_url": author_url,
        "published_at": str(tweet.get("created_at") or "").strip(),
        "main_text": main_text,
        "article_title": article_title,
        "article_body": article_body,
        "quote": quote,
        "external_links": external_links,
        "videos": videos,
        "images": images,
        "cover_url": cover_url,
        "duration_sec": duration_sec,
        "metrics": metrics,
        "source_provider": "fxtwitter",
    }


def parse_vxtwitter_tweet(payload: dict[str, Any], *, fallback_url: str = "") -> dict[str, Any]:
    """Normalize an api.vxtwitter.com status response."""
    handle = str(payload.get("user_screen_name") or "").strip().lstrip("@")
    name = str(payload.get("user_name") or "").strip()
    author_url = f"https://x.com/{handle}" if handle else ""
    tweet_id = str(payload.get("tweetID") or payload.get("id") or "").strip()
    url = str(payload.get("tweetURL") or fallback_url or "").strip()
    if tweet_id and (not url or not parse_x_status_url(url)):
        url = f"https://x.com/{handle or 'i'}/status/{tweet_id}"

    main_text = str(payload.get("text") or "").strip()
    article_title, article_body, article_cover, article_links = _extract_article_fields(payload.get("article"))
    quote = _parse_quote_dict(payload.get("qrt") or payload.get("quoted_tweet"))

    videos: list[dict[str, Any]] = []
    images: list[dict[str, str]] = []
    for m in payload.get("media_extended") or []:
        if not isinstance(m, dict):
            continue
        mtype = str(m.get("type") or "").lower()
        murl = str(m.get("url") or "").strip()
        thumb = str(m.get("thumbnail_url") or "").strip()
        if mtype in ("video", "gif"):
            dur_ms = _safe_int(m.get("duration_millis"))
            videos.append(
                {
                    "url": murl if is_safe_http_url(murl) else "",
                    "duration_sec": dur_ms // 1000 if dur_ms else _safe_int(m.get("duration")),
                    "thumbnail_url": thumb if is_safe_http_url(thumb) else "",
                    "width": 0,
                    "height": 0,
                }
            )
        elif mtype == "image" and is_safe_http_url(murl):
            images.append({"url": murl, "alt": str(m.get("altText") or "").strip()})

    cover_url = article_cover or (videos[0]["thumbnail_url"] if videos and videos[0].get("thumbnail_url") else "")
    if not cover_url and images:
        cover_url = images[0]["url"]

    duration_sec = max((int(v.get("duration_sec") or 0) for v in videos), default=0)
    link_candidates = (
        _extract_facet_and_entity_links(payload)
        + article_links
        + URL_IN_TEXT_RE.findall(main_text)
        + (list(quote.get("external_links") or []) if quote else [])
    )
    external_links = _collect_external_links(link_candidates, limit=10)
    first_line = (article_title or (main_text.splitlines()[0] if main_text else url)).strip()
    title = first_line[:120] + ("…" if len(first_line) > 120 else "")
    metrics = {
        "likes": _safe_int(payload.get("likes")),
        "collects": _safe_int(payload.get("bookmarks")),
        "shares": _safe_int(payload.get("retweets")),
        "comments": _safe_int(payload.get("replies")),
        "views": _safe_int(payload.get("views")),
    }
    return {
        "tweet_id": tweet_id,
        "url": url,
        "title": title,
        "author": _format_author(name, handle),
        "author_name": name,
        "author_handle": handle,
        "author_url": author_url,
        "published_at": str(payload.get("date") or "").strip(),
        "main_text": main_text,
        "article_title": article_title,
        "article_body": article_body,
        "quote": quote,
        "external_links": external_links,
        "videos": videos,
        "images": images,
        "cover_url": cover_url,
        "duration_sec": duration_sec,
        "metrics": metrics,
        "source_provider": "vxtwitter",
    }


def parse_syndication_tweet(payload: dict[str, Any], *, fallback_url: str = "") -> dict[str, Any]:
    """Normalize a cdn.syndication.twimg.com/tweet-result response."""
    user = payload.get("user") if isinstance(payload.get("user"), dict) else {}
    handle = str(user.get("screen_name") or "").strip().lstrip("@")
    name = str(user.get("name") or "").strip()
    author_url = f"https://x.com/{handle}" if handle else ""
    tweet_id = str(payload.get("id_str") or payload.get("id") or "").strip()
    url = fallback_url or (f"https://x.com/{handle or 'i'}/status/{tweet_id}" if tweet_id else "")

    note = payload.get("note_tweet")
    note_text = note.get("text", "") if isinstance(note, dict) else ""
    main_text = str(note_text or payload.get("text") or "").strip()
    quote = _parse_quote_dict(payload.get("quoted_tweet"))

    videos: list[dict[str, Any]] = []
    images: list[dict[str, str]] = []
    for m in payload.get("mediaDetails") or []:
        if not isinstance(m, dict):
            continue
        mtype = str(m.get("type") or "").lower()
        thumb = str(m.get("media_url_https") or "").strip()
        if mtype in ("video", "animated_gif"):
            mp4_url = ""
            vinfo = m.get("video_info") if isinstance(m.get("video_info"), dict) else {}
            variants = vinfo.get("variants") if isinstance(vinfo.get("variants"), list) else []
            mp4s = [
                var for var in variants
                if isinstance(var, dict) and str(var.get("content_type") or "") == "video/mp4" and is_safe_http_url(str(var.get("url") or ""))
            ]
            if mp4s:
                mp4s.sort(key=lambda x: _safe_int(x.get("bitrate")), reverse=True)
                mp4_url = str(mp4s[0]["url"])
            dur_ms = _safe_int(vinfo.get("duration_millis"))
            videos.append(
                {
                    "url": mp4_url,
                    "duration_sec": dur_ms // 1000 if dur_ms else 0,
                    "thumbnail_url": thumb if is_safe_http_url(thumb) else "",
                    "width": 0,
                    "height": 0,
                }
            )
        elif mtype == "photo" and is_safe_http_url(thumb):
            images.append({"url": thumb, "alt": str(m.get("ext_alt_text") or "").strip()})

    cover_url = videos[0]["thumbnail_url"] if videos and videos[0].get("thumbnail_url") else (images[0]["url"] if images else "")
    duration_sec = max((int(v.get("duration_sec") or 0) for v in videos), default=0)
    link_candidates = (
        _extract_facet_and_entity_links(payload)
        + URL_IN_TEXT_RE.findall(main_text)
        + (list(quote.get("external_links") or []) if quote else [])
    )
    external_links = _collect_external_links(link_candidates, limit=10)
    first_line = (main_text.splitlines()[0] if main_text else url).strip()
    title = first_line[:120] + ("…" if len(first_line) > 120 else "")
    metrics = {
        "likes": _safe_int(payload.get("favorite_count")),
        "collects": _safe_int(payload.get("bookmark_count")),
        "shares": _safe_int(payload.get("retweet_count")),
        "comments": _safe_int(payload.get("conversation_count")),
        "views": _safe_int(payload.get("views")),
    }
    return {
        "tweet_id": tweet_id,
        "url": url,
        "title": title,
        "author": _format_author(name, handle),
        "author_name": name,
        "author_handle": handle,
        "author_url": author_url,
        "published_at": str(payload.get("created_at") or "").strip(),
        "main_text": main_text,
        "article_title": "",
        "article_body": "",
        "quote": quote,
        "external_links": external_links,
        "videos": videos,
        "images": images,
        "cover_url": cover_url,
        "duration_sec": duration_sec,
        "metrics": metrics,
        "source_provider": "syndication",
    }


def _default_fetch(
    url: str,
    *,
    timeout: float,
    max_bytes: int,
    resolver: ResolverFn | None = None,
) -> tuple[str, str, bytes]:
    fetched = safe_fetch_bytes(
        url,
        timeout=timeout,
        max_bytes=max_bytes,
        headers={"Accept": "application/json,text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"},
        resolver=resolver,
    )
    return fetched.final_url, fetched.content_type, fetched.body


def _call_fetcher(
    fetcher: FetcherFn | None,
    url: str,
    *,
    timeout: float,
    max_bytes: int,
    resolver: ResolverFn | None = None,
) -> tuple[str, str, bytes]:
    if fetcher is None:
        return _default_fetch(url, timeout=timeout, max_bytes=max_bytes, resolver=resolver)
    res = fetcher(url, timeout=timeout, max_bytes=max_bytes, resolver=resolver)
    if isinstance(res, tuple) and len(res) == 3:
        return str(res[0]), str(res[1]), res[2]
    # Support FetchResult-like objects returned directly from safe_fetch_bytes mocks.
    return str(getattr(res, "final_url", url)), str(getattr(res, "content_type", "")), bytes(getattr(res, "body", b""))


def fetch_x_status_data(
    url: str,
    *,
    timeout: float = DEFAULT_API_TIMEOUT_SEC,
    resolver: ResolverFn | None = None,
    fetcher: FetcherFn | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Fetch X/Twitter status via free zero-key fallback chain: fxtwitter -> vxtwitter -> syndication."""
    parsed = parse_x_status_url(url)
    if not parsed:
        raise ValueError(f"Not a valid X/Twitter status URL: {url}")
    user, tweet_id = parsed
    canonical_x_url = f"https://x.com/{user}/status/{tweet_id}"

    providers: list[tuple[str, str, Callable[[dict[str, Any]], dict[str, Any]]]] = [
        (
            "fxtwitter",
            f"https://api.fxtwitter.com/{urllib.parse.quote(user)}/status/{tweet_id}",
            lambda data: parse_fxtwitter_tweet(data, fallback_url=canonical_x_url),
        ),
        (
            "vxtwitter",
            f"https://api.vxtwitter.com/{urllib.parse.quote(user)}/status/{tweet_id}",
            lambda data: parse_vxtwitter_tweet(data, fallback_url=canonical_x_url),
        ),
        (
            "syndication",
            f"https://cdn.syndication.twimg.com/tweet-result?id={tweet_id}&token=a",
            lambda data: parse_syndication_tweet(data, fallback_url=canonical_x_url),
        ),
    ]

    errors: list[str] = []
    for name, endpoint, parser_fn in providers:
        try:
            validate_public_url(endpoint, resolver=resolver)
            _, _, body = _call_fetcher(
                fetcher,
                endpoint,
                timeout=timeout,
                max_bytes=MAX_API_FETCH_BYTES,
                resolver=resolver,
            )
            payload = json.loads(body.decode("utf-8", errors="replace"))
            if not isinstance(payload, dict):
                raise ValueError("Non-object JSON payload")
            if name == "fxtwitter":
                code = payload.get("code")
                if isinstance(code, int) and code >= 400:
                    raise ValueError(f"fxtwitter returned code {code}")
                if not isinstance(payload.get("tweet"), dict):
                    raise ValueError("fxtwitter missing tweet object")
            if name == "vxtwitter" and not (payload.get("tweetID") or payload.get("text") or payload.get("user_screen_name")):
                raise ValueError("vxtwitter empty tweet payload")
            if name == "syndication" and not (payload.get("id_str") or payload.get("text")):
                raise ValueError("syndication empty tweet payload")
            normalized = parser_fn(payload)
            if not (normalized.get("main_text") or normalized.get("article_body") or normalized.get("quote") or normalized.get("videos")):
                raise ValueError(f"{name} returned empty tweet content")
            return normalized, errors
        except Exception as exc:
            errors.append(f"{name}: {redact_error(exc)[:160]}")
            continue

    raise RuntimeError(f"All free X status providers failed ({'; '.join(errors)})")


def _extract_html_title_and_excerpt(html_text: str, url: str, *, max_chars: int) -> tuple[str, str]:
    """Extract a clean title and bounded readable excerpt from an external HTML page."""
    # Lazy import avoids circular dependency with favbrain.ingest.
    from favbrain.ingest import extract_web_html

    parsed = extract_web_html(html_text, url)
    title = html.unescape(str(parsed.get("title") or url)).strip()[:200]
    raw = str(parsed.get("raw_text") or parsed.get("summary") or "").strip()
    summary = str(parsed.get("summary") or "").strip()
    excerpt = raw if raw else summary
    excerpt = re.sub(r"\n{3,}", "\n\n", excerpt).strip()
    if len(excerpt) > max_chars:
        excerpt = excerpt[:max_chars].rstrip() + "…"
    return title, excerpt


def expand_external_links(
    urls: list[str],
    *,
    max_links: int = DEFAULT_MAX_LINKS,
    max_chars: int = DEFAULT_MAX_LINK_CHARS,
    timeout: float = DEFAULT_LINK_TIMEOUT_SEC,
    resolver: ResolverFn | None = None,
    fetcher: FetcherFn | None = None,
) -> tuple[list[dict[str, str]], list[str]]:
    """Safely expand up to `max_links` external public URLs (1 hop, SSRF-validated).

    Returns (expanded_records, blocked_ssrf_urls). Network failures degrade silently.
    """
    candidates = _collect_external_links(urls, limit=max(max_links * 3, 6))
    expanded: list[dict[str, str]] = []
    blocked_ssrf: list[str] = []

    for link in candidates:
        if len(expanded) >= max(0, max_links):
            break
        try:
            validate_public_url(link, resolver=resolver)
        except SSRFError:
            blocked_ssrf.append(link)
            continue
        try:
            final_url, ctype, body = _call_fetcher(
                fetcher,
                link,
                timeout=timeout,
                max_bytes=MAX_LINK_FETCH_BYTES,
                resolver=resolver,
            )
            # Re-check final redirect destination just in case a custom fetcher skipped redirect checks.
            if final_url and final_url != link:
                validate_public_url(final_url, resolver=resolver)
            ctype_low = (ctype or "").lower()
            text = body.decode("utf-8", errors="replace")
            if "json" in ctype_low:
                try:
                    jobj = json.loads(text)
                    title = str(jobj.get("full_name") or jobj.get("title") or jobj.get("name") or link)[:200] if isinstance(jobj, dict) else link
                    excerpt = str(jobj.get("description") or jobj.get("summary") or text)[:max_chars] if isinstance(jobj, dict) else text[:max_chars]
                except json.JSONDecodeError:
                    title, excerpt = link, text[:max_chars]
            elif "text/plain" in ctype_low or "text/markdown" in ctype_low:
                first = next((ln.strip().lstrip("# ") for ln in text.splitlines() if ln.strip()), link)
                title = first[:200]
                excerpt = text.strip()[:max_chars]
            else:
                title, excerpt = _extract_html_title_and_excerpt(text, final_url or link, max_chars=max_chars)
            if not excerpt and not title:
                continue
            expanded.append(
                {
                    "url": final_url or link,
                    "original_url": link,
                    "title": title or link,
                    "excerpt": excerpt,
                }
            )
        except SSRFError:
            blocked_ssrf.append(link)
            continue
        except Exception:
            # 1-hop link expansion must never block saving the main tweet.
            continue

    return expanded, blocked_ssrf


def _download_x_video_via_ytdlp(tweet_url: str, dest_dir: Path, *, timeout: int = 90) -> Path | None:
    """Use optional `yt-dlp` to download a compact MP4 (for keyframes + ASR), else audio-only."""
    ytdlp = _find_cli_binary("yt-dlp") or shutil.which("yt-dlp")
    if not ytdlp or not tweet_url or not is_safe_http_url(tweet_url):
        return None
    env = _augmented_tool_env()
    out_tmpl = str(dest_dir / "x_video.%(ext)s")
    for fmt_args in (
        ["-f", "best[ext=mp4]/best"],
        ["-f", "bestaudio/best", "--extract-audio", "--audio-format", "m4a"],
    ):
        cmd = [
            ytdlp,
            "--no-playlist",
            "--no-warnings",
            *fmt_args,
            "-o",
            out_tmpl,
            tweet_url,
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            check=False,
        )
        if proc.returncode == 0:
            for candidate in sorted(dest_dir.glob("x_video.*")):
                if candidate.is_file() and candidate.stat().st_size > 0:
                    return candidate
    return None


def _extract_audio_via_ytdlp(tweet_url: str, dest_dir: Path, *, timeout: int = 90) -> Path | None:
    """Backward-compatible wrapper that prefers compact MP4 (for keyframes + ASR) via yt-dlp."""
    return _download_x_video_via_ytdlp(tweet_url, dest_dir, timeout=timeout)


def _persist_x_video_keyframes_meta(
    storage: Storage,
    item_id: int,
    res: dict[str, Any],
) -> dict[str, Any]:
    """Persist extracted keyframes_grid / visual_only status onto an X video item's source_meta."""
    kf_rel = str(res.get("keyframes_grid") or "").strip()
    kf_count = int(res.get("keyframes_count") or 0)
    kf_frames = res.get("keyframes_frames") if isinstance(res.get("keyframes_frames"), list) else []
    has_kf = bool(res.get("has_keyframes") and kf_rel)
    if not has_kf:
        return res
    meta_updates: dict[str, Any] = {
        "keyframes_grid": kf_rel,
        "has_keyframes": True,
    }
    if kf_count > 0:
        meta_updates["keyframes_count"] = kf_count
    if kf_frames:
        meta_updates["keyframes_frames"] = kf_frames
    if res.get("ok"):
        meta_updates["video_transcribed"] = True
        meta_updates["transcript_status"] = "full"
    else:
        meta_updates["transcript_status"] = "visual_only"
        meta_updates["transcript_method"] = "visual_only"
        meta_updates["transcript_reason"] = str(
            res.get("message") or f"有效口播不足 {MIN_VALID_TRANSCRIPT_CHARS} 字，已生成关键帧联系表供视觉精读"
        )[:240]
    update_item_source_meta(storage, item_id, meta_updates)
    out = dict(res)
    out["has_keyframes"] = True
    out["keyframes_grid"] = kf_rel
    if kf_frames:
        out["keyframes_frames"] = kf_frames
    if not out.get("ok"):
        out["transcript_status"] = "visual_only"
    else:
        out["transcript_status"] = "full"
    return out


def transcribe_x_video_to_archive(
    storage: Storage,
    item_id: int,
    *,
    videos: list[dict[str, Any]],
    tweet_url: str = "",
    title: str = "",
    expected_claim_token: str | None = None,
    transcriber_fn: Any = None,
    resolver: ResolverFn | None = None,
) -> dict[str, Any]:
    """Transcribe the first embedded X native video using local Whisper + keyframes contact sheet.

    Priority: validated direct MP4 URL -> optional yt-dlp download -> graceful degradation.
    Extracts `archive/keyframes/<item_id>_grid.jpg` from the same temp MP4 (zero extra download).
    """
    if not videos:
        return {
            "ok": False,
            "has_video": False,
            "method": "none",
            "transcript_path": "",
            "chars": 0,
            "duration_sec": 0,
            "cover_url": "",
            "message": "No embedded video found.",
        }

    primary = videos[0]
    dur_sec = max((_safe_int(v.get("duration_sec")) for v in videos), default=0)
    cover = next((str(v.get("thumbnail_url") or "") for v in videos if v.get("thumbnail_url")), "")
    direct_url = str(primary.get("url") or "").strip()

    backend = "custom" if transcriber_fn else detect_local_asr_backend()
    if not backend:
        return {
            "ok": False,
            "has_video": True,
            "method": "unavailable",
            "transcript_path": "",
            "chars": 0,
            "duration_sec": dur_sec,
            "cover_url": cover,
            "message": f"检测到内嵌视频（时长 {dur_sec}s），未检测到本地 Whisper 转写后端，已保留视频时长与封面，未执行转写。",
        }

    if direct_url:
        try:
            validate_public_url(direct_url, resolver=resolver)
            res = transcribe_media_to_archive(
                storage,
                item_id,
                title=title,
                audio_url=direct_url,
                transcriber_fn=transcriber_fn,
                expected_claim_token=expected_claim_token,
                min_valid_chars=MIN_VALID_TRANSCRIPT_CHARS,
                extract_keyframes=True,
            )
            res = _persist_x_video_keyframes_meta(storage, item_id, res)
            return {**res, "has_video": True, "duration_sec": dur_sec, "cover_url": cover}
        except (StaleClaimError, SSRFError):
            raise
        except Exception:
            pass

    if tweet_url and (_find_cli_binary("yt-dlp") or shutil.which("yt-dlp")):
        with tempfile.TemporaryDirectory(prefix="clipbrain_x_video_", ignore_cleanup_errors=True) as tmp:
            media_file = _download_x_video_via_ytdlp(tweet_url, Path(tmp))
            if media_file is not None:
                res = transcribe_media_to_archive(
                    storage,
                    item_id,
                    title=title,
                    local_media_path=media_file,
                    transcriber_fn=transcriber_fn,
                    expected_claim_token=expected_claim_token,
                    min_valid_chars=MIN_VALID_TRANSCRIPT_CHARS,
                    extract_keyframes=True,
                )
                res = _persist_x_video_keyframes_meta(storage, item_id, res)
                return {**res, "has_video": True, "duration_sec": dur_sec, "cover_url": cover}

    return {
        "ok": False,
        "has_video": True,
        "method": "unavailable",
        "transcript_path": "",
        "chars": 0,
        "duration_sec": dur_sec,
        "cover_url": cover,
        "message": f"检测到内嵌视频（时长 {dur_sec}s），暂无可下载直链或 yt-dlp 抽轨失败，已保留视频信息，未执行转写。",
    }


def format_x_raw_text(
    data: dict[str, Any],
    *,
    expanded_links: list[dict[str, str]] | None = None,
    video_transcript: str = "",
    video_note: str = "",
) -> str:
    """Assemble standardized compound Markdown blocks for X/Twitter content."""
    sections: list[str] = []

    main_text = normalize_markdown(str(data.get("main_text") or "")).strip()
    if main_text:
        sections.append(f"{SECTION_MAIN}\n{main_text}")

    article_title = str(data.get("article_title") or "").strip()
    article_body = normalize_markdown(str(data.get("article_body") or "")).strip()
    if article_title or article_body:
        head = f"## {article_title}" if article_title else ""
        art_block = "\n\n".join(p for p in (head, article_body) if p).strip()
        sections.append(f"{SECTION_ARTICLE}\n{art_block}")

    quote = data.get("quote")
    if isinstance(quote, dict) and (quote.get("text") or quote.get("url") or quote.get("media_summary")):
        q_lines: list[str] = []
        q_author = str(quote.get("author") or quote.get("handle") or "").strip()
        if q_author:
            q_lines.append(f"引用作者：{q_author}")
        if quote.get("url"):
            q_lines.append(f"原推链接：{quote['url']}")
        if quote.get("text"):
            q_lines.append(normalize_markdown(str(quote["text"])).strip())
        if quote.get("media_summary"):
            q_lines.append(f"附带媒体：{quote['media_summary']}")
        sections.append(f"{SECTION_QUOTE}\n" + "\n".join(q_lines))

    if expanded_links:
        link_blocks: list[str] = []
        for idx, entry in enumerate(expanded_links, start=1):
            l_title = str(entry.get("title") or entry.get("url") or "").strip()
            l_url = str(entry.get("url") or "").strip()
            l_excerpt = str(entry.get("excerpt") or "").strip()
            block = [f"### {idx}. {l_title}"]
            if l_url:
                block.append(f"链接：{l_url}")
            if l_excerpt:
                block.append(l_excerpt)
            link_blocks.append("\n".join(block))
        sections.append(f"{SECTION_LINKS}\n" + "\n\n".join(link_blocks))

    videos = data.get("videos") if isinstance(data.get("videos"), list) else []
    clean_vt = normalize_markdown(video_transcript or "").strip()
    if clean_vt:
        sections.append(f"{SECTION_VIDEO}\n{clean_vt}")
    elif videos:
        dur = max((_safe_int(v.get("duration_sec")) for v in videos), default=0)
        fallback_note = video_note or (
            f"检测到 {len(videos)} 段内嵌视频（最长时长 {dur}s），暂未完成本地语音转写。"
            if dur > 0
            else f"检测到 {len(videos)} 段内嵌视频，暂未完成本地语音转写。"
        )
        sections.append(f"{SECTION_VIDEO}\n{fallback_note}")

    return "\n\n".join(sections).strip()


def classify_x_content_types(meta: dict[str, Any] | None) -> tuple[str, list[str]]:
    """Classify an X/Twitter payload/metadata into `(x_content_type, x_types)`.

    Priority order: `article` > `video` > `quote` > `link` > `post`.
    Multi-label `x_types` lists all matched compound genres in priority order; a plain short tweet
    with none of the compound features returns `("post", ["post"])`.
    """
    m = meta if isinstance(meta, dict) else {}
    matched: list[str] = []

    has_article = bool(
        m.get("has_article")
        or str(m.get("article_title") or "").strip()
        or str(m.get("article_body") or "").strip()
    )
    if has_article:
        matched.append("article")

    raw_videos = m.get("videos")
    has_video = bool(
        m.get("has_video")
        or _safe_int(m.get("video_count")) > 0
        or _safe_int(m.get("video_duration_sec")) > 0
        or (isinstance(raw_videos, list) and len(raw_videos) > 0)
    )
    if has_video:
        matched.append("video")

    raw_quote = m.get("quote")
    has_quote = bool(
        m.get("has_quote")
        or (
            isinstance(raw_quote, dict)
            and bool(
                str(raw_quote.get("text") or "").strip()
                or str(raw_quote.get("url") or "").strip()
                or str(raw_quote.get("author") or "").strip()
                or str(raw_quote.get("handle") or "").strip()
                or str(raw_quote.get("media_summary") or "").strip()
            )
        )
        or str(m.get("quoted_url") or "").strip()
        or str(m.get("quoted_handle") or "").strip()
        or str(m.get("quoted_author") or "").strip()
    )
    if has_quote:
        matched.append("quote")

    ext_links = m.get("external_links")
    has_ext_links = False
    if isinstance(ext_links, list):
        for entry in ext_links:
            if isinstance(entry, str) and entry.strip():
                has_ext_links = True
                break
            if isinstance(entry, dict) and str(entry.get("url") or entry.get("original_url") or "").strip():
                has_ext_links = True
                break
    has_link = bool(
        m.get("has_link")
        or has_ext_links
        or _safe_int(m.get("expanded_links_count")) > 0
    )
    if has_link:
        matched.append("link")

    if not matched:
        return "post", ["post"]
    return matched[0], matched


def build_x_raw_metadata(
    data: dict[str, Any],
    *,
    expanded_links: list[dict[str, str]] | None = None,
    blocked_ssrf: list[str] | None = None,
    video_transcribed: bool = False,
) -> dict[str, Any]:
    """Build structured raw_metadata dictionary for X/Twitter items, including 5-genre classification."""
    quote = data.get("quote") if isinstance(data.get("quote"), dict) else None
    videos = data.get("videos") if isinstance(data.get("videos"), list) else []
    dur_sec = max((_safe_int(v.get("duration_sec")) for v in videos), default=_safe_int(data.get("duration_sec")))
    metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
    has_quote = bool(
        quote
        or data.get("has_quote")
        or str(data.get("quoted_url") or "").strip()
        or str(data.get("quoted_handle") or "").strip()
        or str(data.get("quoted_author") or "").strip()
    )
    has_video = bool(videos or data.get("has_video") or _safe_int(data.get("video_count")) > 0 or dur_sec > 0)
    video_count = len(videos) if videos else max(_safe_int(data.get("video_count")), 1 if has_video else 0)
    has_article = bool(data.get("has_article") or data.get("article_title") or data.get("article_body"))
    meta: dict[str, Any] = {
        "has_quote": has_quote,
        "quoted_author": str(quote.get("author") or "") if quote else str(data.get("quoted_author") or ""),
        "quoted_handle": str(quote.get("handle") or "") if quote else str(data.get("quoted_handle") or ""),
        "quoted_url": str(quote.get("url") or "") if quote else str(data.get("quoted_url") or ""),
        "external_links": list(data.get("external_links") or []),
        "expanded_links_count": len(expanded_links or []),
        "blocked_external_links": list(blocked_ssrf or []),
        "has_video": has_video,
        "video_count": video_count,
        "video_transcribed": bool(video_transcribed),
        "video_duration_sec": dur_sec,
        "has_article": has_article,
        "article_title": str(data.get("article_title") or ""),
        "author_url": str(data.get("author_url") or ""),
        "author_handle": str(data.get("author_handle") or ""),
        "published_at": str(data.get("published_at") or ""),
        "metrics": {
            "likes": _safe_int(metrics.get("likes")),
            "collects": _safe_int(metrics.get("collects")),
            "shares": _safe_int(metrics.get("shares")),
            "comments": _safe_int(metrics.get("comments")),
            "views": _safe_int(metrics.get("views")),
        },
        "x_provider": str(data.get("source_provider") or "connector"),
    }
    x_content_type, x_types = classify_x_content_types(meta)
    meta["x_content_type"] = x_content_type
    meta["x_types"] = x_types
    return meta


def enrich_x_payload(
    payload: dict[str, Any],
    *,
    fetch_network: bool = True,
    expand_links: bool = True,
    max_links: int = DEFAULT_MAX_LINKS,
    max_link_chars: int = DEFAULT_MAX_LINK_CHARS,
    link_timeout: float = DEFAULT_LINK_TIMEOUT_SEC,
    timeout: float = DEFAULT_API_TIMEOUT_SEC,
    resolver: ResolverFn | None = None,
    fetcher: FetcherFn | None = None,
    video_transcript: str = "",
) -> dict[str, Any]:
    """Enrich an X/Twitter URL or connector payload with compound blocks, 1-hop links & metadata.

    Reused by both `favbrain.ingest.ingest_url()` and `SyncEngine` so there is zero duplicate logic.
    Never sets or alters connector `account_id` (preserves owner identity binding invariants).
    """
    out = dict(payload or {})
    raw_url = str(out.get("url") or "").strip()
    existing_raw_text = str(out.get("raw_text") or "").strip()
    existing_meta = out.get("raw_metadata") if isinstance(out.get("raw_metadata"), dict) else {}
    existing_source_meta = out.get("source_meta") if isinstance(out.get("source_meta"), dict) else {}

    data: dict[str, Any] = {
        "tweet_id": "",
        "url": raw_url,
        "title": str(out.get("title") or raw_url).strip(),
        "author": str(out.get("author") or "").strip(),
        "author_name": "",
        "author_handle": str(existing_meta.get("author_handle") or "").strip(),
        "author_url": str(existing_meta.get("author_url") or "").strip(),
        "published_at": str(out.get("published_at") or existing_meta.get("published_at") or "").strip(),
        "main_text": existing_raw_text,
        "article_title": str(existing_meta.get("article_title") or "").strip(),
        "article_body": "",
        "has_article": bool(existing_meta.get("has_article") or existing_meta.get("article_title")),
        "quote": out.get("quote") if isinstance(out.get("quote"), dict) else None,
        "has_quote": bool(existing_meta.get("has_quote")),
        "quoted_author": str(existing_meta.get("quoted_author") or "").strip(),
        "quoted_handle": str(existing_meta.get("quoted_handle") or "").strip(),
        "quoted_url": str(existing_meta.get("quoted_url") or "").strip(),
        "external_links": _collect_external_links(
            [
                (e.get("url") if isinstance(e, dict) else e)
                for e in list(out.get("external_links") or existing_meta.get("external_links") or [])
                if isinstance(e, (str, dict))
            ]
            + URL_IN_TEXT_RE.findall(existing_raw_text),
            limit=10,
        ),
        "videos": _normalize_media_videos(out.get("videos")),
        "has_video": bool(out.get("has_video") or existing_meta.get("has_video")),
        "video_count": _safe_int(existing_meta.get("video_count")),
        "images": list(out.get("images") or []) if isinstance(out.get("images"), list) else [],
        "cover_url": str(out.get("cover_url") or "").strip(),
        "duration_sec": max(_safe_int(out.get("duration_sec")), _safe_int(existing_meta.get("video_duration_sec"))),
        "metrics": {
            "likes": _safe_int(out.get("likes") or (existing_meta.get("metrics") or {}).get("likes")),
            "collects": _safe_int(out.get("collects") or (existing_meta.get("metrics") or {}).get("collects")),
            "shares": _safe_int(out.get("shares") or (existing_meta.get("metrics") or {}).get("shares")),
            "comments": _safe_int(out.get("comments") or (existing_meta.get("metrics") or {}).get("comments")),
            "views": _safe_int(out.get("views") or (existing_meta.get("metrics") or {}).get("views")),
        },
        "source_provider": str(existing_meta.get("x_provider") or "connector"),
    }

    provider_errors: list[str] = []
    if fetch_network and parse_x_status_url(raw_url):
        try:
            fetched_data, provider_errors = fetch_x_status_data(
                raw_url,
                timeout=timeout,
                resolver=resolver,
                fetcher=fetcher,
            )
            # Merge fetched fields without losing non-empty caller values.
            for k in ("tweet_id", "author_name", "author_handle", "author_url", "published_at", "article_title", "article_body", "source_provider"):
                if fetched_data.get(k):
                    data[k] = fetched_data[k]
            if fetched_data.get("url") and not data.get("url"):
                data["url"] = fetched_data["url"]
            if fetched_data.get("author"):
                data["author"] = fetched_data["author"]
            if fetched_data.get("main_text"):
                data["main_text"] = fetched_data["main_text"]
            if fetched_data.get("title") and (not data["title"] or data["title"] == raw_url):
                data["title"] = fetched_data["title"]
            elif fetched_data.get("article_title"):
                data["title"] = fetched_data["article_title"][:120]
            if fetched_data.get("quote"):
                data["quote"] = fetched_data["quote"]
            if fetched_data.get("videos"):
                data["videos"] = fetched_data["videos"]
            if fetched_data.get("images"):
                data["images"] = fetched_data["images"]
            if fetched_data.get("cover_url") and not data.get("cover_url"):
                data["cover_url"] = fetched_data["cover_url"]
            data["duration_sec"] = max(_safe_int(data["duration_sec"]), _safe_int(fetched_data.get("duration_sec")))
            data["external_links"] = _collect_external_links(
                list(fetched_data.get("external_links") or []) + list(data["external_links"] or []),
                limit=10,
            )
            f_metrics = fetched_data.get("metrics") or {}
            for mk in ("likes", "collects", "shares", "comments", "views"):
                data["metrics"][mk] = max(_safe_int(data["metrics"].get(mk)), _safe_int(f_metrics.get(mk)))
        except Exception as exc:
            provider_errors.append(redact_error(exc)[:200])

    # Avoid re-expanding if already present in compound raw_text.
    already_expanded = SECTION_LINKS in existing_raw_text
    expanded_links: list[dict[str, str]] = []
    blocked_ssrf: list[str] = []
    if expand_links and not already_expanded and data["external_links"]:
        expanded_links, blocked_ssrf = expand_external_links(
            data["external_links"],
            max_links=max_links,
            max_chars=max_link_chars,
            timeout=link_timeout,
            resolver=resolver,
            fetcher=fetcher,
        )

    eff_vt = (video_transcript or str(out.get("transcript_md") or "")).strip()
    if already_expanded and not expanded_links and not data.get("article_body") and not data.get("quote") and not eff_vt:
        composite_raw = existing_raw_text
    else:
        composite_raw = format_x_raw_text(
            data,
            expanded_links=expanded_links,
            video_transcript=eff_vt,
        )

    raw_metadata = build_x_raw_metadata(
        data,
        expanded_links=expanded_links,
        blocked_ssrf=blocked_ssrf,
        video_transcribed=bool(eff_vt),
    )
    if provider_errors:
        raw_metadata["x_provider_errors"] = provider_errors[:3]

    merged_source_meta = {**existing_source_meta, **raw_metadata}
    if not data.get("title"):
        data["title"] = raw_url

    summary_source = data.get("article_title") or data.get("main_text") or composite_raw
    summary = re.sub(r"\s+", " ", str(summary_source or "")).strip()[:400]

    out.update(
        {
            "platform": "x",
            "title": data["title"],
            "author": data["author"],
            "summary": summary or str(out.get("summary") or "")[:400],
            "raw_text": composite_raw or existing_raw_text,
            "cover_url": data["cover_url"],
            "duration_sec": _safe_int(data["duration_sec"]),
            "likes": _safe_int(data["metrics"]["likes"]),
            "collects": _safe_int(data["metrics"]["collects"]),
            "shares": _safe_int(data["metrics"]["shares"]),
            "comments": _safe_int(data["metrics"]["comments"]),
            "views": _safe_int(data["metrics"]["views"]),
            "videos": data["videos"],
            "external_links": data["external_links"],
            "raw_metadata": raw_metadata,
            "source_meta": merged_source_meta,
        }
    )
    if data.get("published_at") and not out.get("published_at"):
        out["published_at"] = data["published_at"]
    return out
