"""Compliant multi-source ingestion: public URL fetcher + official CLI & offline importers.

Domain: Ingestion
IO: Fetches public web/RSS pages via SSRF-checked HTTP, optionally invokes public `yt-dlp` or
    official `gh` CLI, and parses local bookmark/JSON/Markdown exports. Zero cookie scraping.
Docs: README.md.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from favbrain import exports
from favbrain.config import MAX_TRANSCRIPT_BYTES, normalize_markdown
from favbrain.media_resolver import extract_youtube_subtitles_and_metadata
from favbrain.security import SSRFError, is_safe_http_url, redact_error, safe_fetch_bytes, validate_public_url
from favbrain.storage import README_SECTION_MARKER, StaleClaimError, Storage
from favbrain.transcribe import (
    MIN_VALID_TRANSCRIPT_CHARS,
    needs_transcript_backfill,
    resolve_video_media_url,
    transcribe_media_to_archive,
    update_item_source_meta,
)
from favbrain.x_extractor import enrich_x_payload, parse_x_status_url, transcribe_x_video_to_archive

URL_RE = re.compile(r"https?://[^\s<>()\"'\]]+")
SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "iframe"}

SOCIAL_LOGIN_WALL_HINT = (
    "已保存条目骨架（受小红书/抖音登录墙限制，ClipBrain 坚持 0 爬虫/0 窃取 Cookie，未抓取私密正文）。"
    "可通过离线导入、手贴正文、微信转发给 WorkBuddy，或可选社区工具 xiaohongshu-mcp / douyin-open-cli 补全正文。"
)

_GENERIC_SOCIAL_TITLES = frozenset(
    {
        "小红书",
        "小红书 - 你的生活兴趣社区",
        "小红书 - 你的生活指南",
        "抖音",
        "抖音短视频",
        "抖音-记录美好生活",
    }
)

_LOGIN_WALL_MARKERS = (
    "登录",
    "请先登录",
    "安全验证",
    "验证码",
    "访问受限",
    "页面不见了",
    "captcha",
    "login",
    "verify",
)


_PLACEHOLDER_VIDEO_DESCRIPTIONS = frozenset(
    {"-", "—", "–", "--", "---", "n/a", "na", "none", "null", "无", "暂无", "暂无简介"}
)
_EMPTY_VIDEO_DESC_SUMMARY = "仅保存视频信息（原视频无简介文字）"


def _clean_video_description(value: object) -> str:
    """Treat whitespace and placeholder video descriptions (e.g. Bilibili '-') as empty."""
    text = str(value or "").strip()
    if not text or text.lower() in _PLACEHOLDER_VIDEO_DESCRIPTIONS:
        return ""
    return text


def _host_matches(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith(f".{d}") for d in domains)


def _looks_like_social_login_wall(platform: str, extracted: dict[str, Any], url: str) -> bool:
    raw = str(extracted.get("raw_text") or "").strip()
    title = str(extracted.get("title") or "").strip()
    if len(raw) < 40:
        return True
    if len(raw) < 200:
        haystack = f"{title}\n{raw}".lower()
        if any(marker in haystack for marker in _LOGIN_WALL_MARKERS):
            return True
        if not title or title == url.strip() or title in _GENERIC_SOCIAL_TITLES:
            return True
    return False


def detect_platform(url: str) -> str:
    """Detect source platform from a URL."""
    parsed = urllib.parse.urlparse((url or "").strip())
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()

    if _host_matches(host, ("xiaohongshu.com", "xhslink.com", "xhs.cn")):
        return "xiaohongshu"
    if _host_matches(host, ("douyin.com", "iesdouyin.com")):
        return "douyin"
    if host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"):
        return "youtube"
    if host in ("bilibili.com", "www.bilibili.com", "m.bilibili.com", "b23.tv"):
        return "bilibili"
    if "xiaoyuzhoufm.com" in host:
        return "xiaoyuzhou"
    if host in ("github.com", "www.github.com"):
        return "github"
    if host in (
        "x.com",
        "www.x.com",
        "twitter.com",
        "www.twitter.com",
        "mobile.twitter.com",
        "fxtwitter.com",
        "www.fxtwitter.com",
        "vxtwitter.com",
        "www.vxtwitter.com",
    ):
        return "x"
    if path.endswith((".rss", ".xml", ".atom")) or "/feed" in path or "/rss" in path:
        return "podcast_rss"
    return "web"


def canonicalize_url(url: str) -> str:
    """Normalize URL by stripping common tracking query parameters and fragments."""
    parsed = urllib.parse.urlparse(url.strip())
    query_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
    filtered = [
        (k, v)
        for k, v in query_pairs
        if not k.lower().startswith(("utm_", "spm", "fbclid", "gclid", "ref", "share_"))
    ]
    clean_query = urllib.parse.urlencode(filtered)
    path = parsed.path.rstrip("/") or "/"
    return urllib.parse.urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path, "", clean_query, ""))


class _ArticleHTMLParser(HTMLParser):
    """Stdlib HTML parser extracting metadata, JSON-LD, __NEXT_DATA__, and readable text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: str = ""
        self.meta: dict[str, str] = {}
        self.json_ld: list[str] = []
        self.next_data: str = ""
        self.text_parts: list[str] = []
        self._in_title = False
        self._skip_depth = 0
        self._script_mode: str | None = None
        self._script_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "title":
            self._in_title = True
        elif t == "meta":
            key = (attr_map.get("property") or attr_map.get("name") or "").lower().strip()
            content = attr_map.get("content", "").strip()
            if key and content and key not in self.meta:
                self.meta[key] = content
        elif t == "script":
            self._skip_depth += 1
            script_type = attr_map.get("type", "").lower()
            script_id = attr_map.get("id", "")
            if script_id == "__NEXT_DATA__":
                self._script_mode = "next_data"
                self._script_buf = []
            elif "ld+json" in script_type:
                self._script_mode = "json_ld"
                self._script_buf = []
        elif t in SKIP_TAGS:
            self._skip_depth += 1
        elif t in ("p", "h1", "h2", "h3", "h4", "li", "blockquote", "br", "tr", "pre"):
            self.text_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        elif t == "script":
            if self._script_mode == "next_data":
                self.next_data = "".join(self._script_buf).strip()
            elif self._script_mode == "json_ld":
                self.json_ld.append("".join(self._script_buf).strip())
            self._script_mode = None
            self._script_buf = []
            self._skip_depth = max(0, self._skip_depth - 1)
        elif t in SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif t in ("p", "h1", "h2", "h3", "h4", "li", "blockquote", "pre"):
            self.text_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._script_mode:
            self._script_buf.append(data)
            return
        if self._in_title:
            self.title += data
            return
        if self._skip_depth == 0:
            cleaned = re.sub(r"\s+", " ", data)
            if cleaned.strip():
                self.text_parts.append(cleaned)

    @property
    def readable_text(self) -> str:
        raw = "".join(self.text_parts)
        lines = [re.sub(r"\s+", " ", ln).strip() for ln in raw.splitlines()]
        non_empty = [ln for ln in lines if ln]
        return "\n\n".join(non_empty)


def _parse_duration_str(val: Any) -> int:
    if isinstance(val, (int, float)):
        return max(0, int(val))
    s = str(val or "").strip()
    if not s:
        return 0
    if s.isdigit():
        return int(s)
    # ISO 8601 duration PT1H23M45S
    iso = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", s, re.IGNORECASE)
    if iso:
        return int(iso.group(1) or 0) * 3600 + int(iso.group(2) or 0) * 60 + int(iso.group(3) or 0)
    parts = s.split(":")
    if all(p.isdigit() for p in parts) and 2 <= len(parts) <= 3:
        nums = [int(p) for p in parts]
        if len(nums) == 2:
            return nums[0] * 60 + nums[1]
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return 0


def extract_web_html(html_text: str, url: str) -> dict[str, Any]:
    """Extract clean article metadata & readable text from HTML."""
    parser = _ArticleHTMLParser()
    parser.feed(html_text)
    meta = parser.meta
    title = (meta.get("og:title") or meta.get("twitter:title") or parser.title or url).strip()
    author = (meta.get("author") or meta.get("article:author") or meta.get("og:site_name") or "").strip()
    description = (meta.get("og:description") or meta.get("description") or "").strip()
    cover_url = (meta.get("og:image") or meta.get("twitter:image") or "").strip()
    audio_url = (meta.get("og:audio") or meta.get("og:audio:url") or "").strip()
    duration_sec = 0

    # Parse Xiaoyuzhou __NEXT_DATA__ if present
    if parser.next_data:
        try:
            nd = json.loads(parser.next_data)
            ep = (
                nd.get("props", {}).get("pageProps", {}).get("episode")
                or nd.get("props", {}).get("pageProps", {}).get("data", {}).get("episode")
                or {}
            )
            if isinstance(ep, dict) and ep:
                title = ep.get("title") or title
                podcast = ep.get("podcast") or {}
                if isinstance(podcast, dict):
                    author = podcast.get("title") or podcast.get("author") or author
                description = ep.get("shownotes") or ep.get("description") or description
                media = ep.get("media") or ep.get("enclosure") or {}
                if isinstance(media, dict):
                    audio_url = media.get("url") or media.get("source", {}).get("url") or audio_url
                duration_sec = _parse_duration_str(ep.get("duration")) or duration_sec
                image = ep.get("image") or {}
                if isinstance(image, dict):
                    cover_url = image.get("picUrl") or image.get("largePicUrl") or cover_url
        except json.JSONDecodeError:
            pass

    # Parse JSON-LD for audio/duration/author enrichment
    for ld_raw in parser.json_ld:
        try:
            ld = json.loads(ld_raw)
        except json.JSONDecodeError:
            continue
        entries = ld if isinstance(ld, list) else [ld]
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if not author:
                a = entry.get("author")
                if isinstance(a, dict):
                    author = str(a.get("name", "")).strip()
                elif isinstance(a, str):
                    author = a.strip()
            if not audio_url:
                media = entry.get("associatedMedia") or entry.get("audio") or {}
                if isinstance(media, dict):
                    audio_url = str(media.get("contentUrl") or media.get("url") or "").strip()
            if not duration_sec and entry.get("timeRequired"):
                duration_sec = _parse_duration_str(entry.get("timeRequired"))
            if not duration_sec and entry.get("duration"):
                duration_sec = _parse_duration_str(entry.get("duration"))

    readable = parser.readable_text
    if description and len(readable) < len(description):
        readable = description

    return {
        "title": html.unescape(title),
        "author": html.unescape(author),
        "summary": html.unescape(description)[:500],
        "raw_text": readable[:120000],
        "cover_url": cover_url,
        "audio_url": audio_url,
        "duration_sec": duration_sec,
    }


def extract_podcast_rss(xml_text: str, feed_url: str, max_episodes: int = 5) -> list[dict[str, Any]]:
    """Extract podcast episodes from a standard RSS/Atom XML feed."""
    root = ET.fromstring(xml_text)
    channel = root.find("channel")
    if channel is None:
        return []
    podcast_title = (channel.findtext("title") or "").strip()
    episodes: list[dict[str, Any]] = []
    itunes_ns = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
    for item in channel.findall("item")[:max_episodes]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or feed_url).strip()
        desc = (item.findtext("description") or "").strip()
        desc_clean = re.sub(r"<[^>]+>", " ", desc)
        desc_clean = re.sub(r"\s+", " ", html.unescape(desc_clean)).strip()
        enclosure = item.find("enclosure")
        audio_url = enclosure.attrib.get("url", "").strip() if enclosure is not None else ""
        dur_text = item.findtext(f"{itunes_ns}duration") or ""
        duration_sec = _parse_duration_str(dur_text)
        author = (item.findtext(f"{itunes_ns}author") or podcast_title).strip()
        episodes.append(
            {
                "url": link or audio_url or feed_url,
                "platform": "podcast_rss",
                "title": title or podcast_title or feed_url,
                "author": author,
                "summary": desc_clean[:500],
                "raw_text": desc_clean[:60000],
                "audio_url": audio_url,
                "duration_sec": duration_sec,
            }
        )
    return episodes


def _extract_video_with_ytdlp(url: str) -> dict[str, Any]:
    """Use optional `yt-dlp` subprocess to fetch public metadata and CC subtitles."""
    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        return {
            "available": False,
            "note": "yt-dlp not installed; saved basic URL metadata. Install `pip install clipbrain[video]` for subtitles.",
        }

    with tempfile.TemporaryDirectory(prefix="clipbrain_ytdlp_", ignore_cleanup_errors=True) as tmp:
        out_tmpl = str(Path(tmp) / "sub.%(ext)s")
        cmd = [
            ytdlp,
            "--no-playlist",
            "--no-simulate",
            "--skip-download",
            "--dump-single-json",
            "--write-subs",
            "--write-auto-subs",
            "--sub-format",
            "vtt/srt/best",
            "-o",
            out_tmpl,
            url,
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        if proc.returncode != 0:
            return {
                "available": True,
                "error": redact_error(proc.stderr.strip())[:300],
            }
        info = json.loads(proc.stdout)
        sub_text = ""
        for sub_file in sorted(Path(tmp).glob("*.vtt")) + sorted(Path(tmp).glob("*.srt")):
            try:
                sub_text = sub_file.read_text(encoding="utf-8", errors="replace")
                if sub_text.strip():
                    break
            except OSError:
                continue
        audio_url = ""
        formats = info.get("formats") or []
        if isinstance(formats, list):
            for fmt in reversed(formats):
                if isinstance(fmt, dict) and fmt.get("acodec") not in (None, "none") and fmt.get("vcodec") in (None, "none"):
                    if str(fmt.get("url") or "").startswith(("http://", "https://")):
                        audio_url = str(fmt["url"])
                        break
        desc = _clean_video_description(info.get("description"))
        return {
            "available": True,
            "title": str(info.get("title") or ""),
            "author": str(info.get("uploader") or info.get("channel") or ""),
            "summary": desc[:500],
            "raw_text": desc,
            "cover_url": str(info.get("thumbnail") or ""),
            "audio_url": audio_url,
            "duration_sec": int(info.get("duration") or 0),
            "subtitle_text": sub_text,
        }


def ingest_text(
    storage: Storage, text: str, *, title: str = "", tags: list[str] | None = None
) -> tuple[dict[str, Any], bool]:
    """Capture an offline note without treating embedded links as network requests."""
    body = normalize_markdown(text).strip()
    if not body or len(body.encode("utf-8")) > MAX_TRANSCRIPT_BYTES:
        raise ValueError(f"Text must contain 1 to {MAX_TRANSCRIPT_BYTES} bytes")
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return storage.upsert_item(
        url=f"local-note://capture-{digest}",
        title=title or body.splitlines()[0].lstrip("# ").strip()[:140] or "Note",
        raw_text=body,
        summary=body[:400],
        source_meta={"ingest_method": "text", **({"tags": tags} if tags is not None else {})},
    )


def ingest_url(
    storage: Storage,
    url: str,
    *,
    fetch_network: bool = True,
    title_override: str = "",
    pattern: str | None = None,
    enqueue: bool = False,
    needs_fetch: bool | None = None,
    expected_claim_token: str | None = None,
    transcribe_audio: bool = True,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Validate and ingest a single public URL into local SQLite storage.

    When enqueue=True (Karakeep fast-capture mode), validates the URL for SSRF
    and inserts it immediately with status='queued' without blocking on network I/O.
    """
    validate_public_url(url)
    platform = detect_platform(url)
    canon = canonicalize_url(url)
    tag_meta = {"tags": tags} if tags is not None else {}
    clean_pattern = pattern.strip().lower() if pattern and pattern.strip() else None

    if enqueue:
        should_fetch_later = fetch_network if needs_fetch is None else bool(needs_fetch)
        queue_meta: dict[str, Any] = {
            **tag_meta,
            "ingest_method": "queue",
            "needs_fetch": should_fetch_later,
        }
        if title_override:
            queue_meta["title_override"] = title_override
        item, created = storage.upsert_item(
            url=url,
            canonical_url=canon,
            platform=platform,
            title=title_override or url,
            source_meta=queue_meta,
            status="queued",
            pattern=clean_pattern,
            reset_status=True,
        )
        return {
            "item": item,
            "created": created,
            "transcription": None,
            "queued": item.get("status") == "queued",
            "already_processing": item.get("status") == "processing",
            "hint": "",
        }

    extracted: dict[str, Any] = {
        "title": title_override or url,
        "author": "",
        "summary": "",
        "raw_text": "",
        "cover_url": "",
        "audio_url": "",
        "duration_sec": 0,
        "likes": 0,
        "collects": 0,
        "shares": 0,
        "comments": 0,
        "views": 0,
        "videos": [],
    }
    meta: dict[str, Any] = {"ingest_method": "url", **tag_meta}
    subtitle_text = ""
    preformatted_transcript_md = ""
    yt_chapters: list[dict[str, Any]] | None = None

    if fetch_network:
        if platform in ("youtube", "bilibili"):
            yt_res = (
                extract_youtube_subtitles_and_metadata(url)
                if platform == "youtube"
                else _extract_video_with_ytdlp(url)
            )
            meta["yt_dlp"] = {
                k: v for k, v in yt_res.items() if k not in ("subtitle_text", "transcript_md")
            }
            if yt_res.get("chapters"):
                yt_chapters = list(yt_res["chapters"])
                meta["chapters"] = yt_chapters
                meta["chapter_count"] = len(yt_chapters)
            if yt_res.get("subtitle_lang"):
                meta["subtitle_lang"] = str(yt_res["subtitle_lang"])
            if yt_res.get("subtitle_kind"):
                meta["subtitle_kind"] = str(yt_res["subtitle_kind"])
            if yt_res.get("published_at"):
                meta["published_at"] = str(yt_res["published_at"])
            if yt_res.get("title"):
                subtitle_text = str(yt_res.get("subtitle_text") or "")
                preformatted_transcript_md = str(yt_res.get("transcript_md") or "")
                clean_summary = _clean_video_description(yt_res.get("summary"))
                clean_raw = _clean_video_description(yt_res.get("raw_text"))
                has_subs = bool(preformatted_transcript_md.strip() or subtitle_text.strip())
                extracted.update(
                    {
                        "title": yt_res["title"],
                        "author": yt_res.get("author", ""),
                        "summary": clean_summary or ("" if (clean_raw or has_subs) else _EMPTY_VIDEO_DESC_SUMMARY),
                        "raw_text": clean_raw,
                        "cover_url": yt_res.get("cover_url", ""),
                        # Hard 256G anti-disk-explosion guard: never attach audio_url when valid YouTube subtitles exist.
                        "audio_url": "" if (platform == "youtube" and has_subs) else yt_res.get("audio_url", ""),
                        "duration_sec": yt_res.get("duration_sec", 0),
                    }
                )
            else:
                try:
                    fetched = safe_fetch_bytes(url)
                    html_text = fetched.body.decode("utf-8", errors="replace")
                    extracted.update(extract_web_html(html_text, fetched.final_url))
                except SSRFError:
                    raise
                except Exception as exc:
                    meta["fetch_warning"] = redact_error(exc)
                else:
                    clean_raw = _clean_video_description(extracted.get("raw_text"))
                    clean_summary = _clean_video_description(extracted.get("summary"))
                    extracted["raw_text"] = clean_raw
                    extracted["summary"] = clean_summary or ("" if clean_raw else _EMPTY_VIDEO_DESC_SUMMARY)
        elif platform in ("xiaohongshu", "douyin"):
            try:
                fetched = safe_fetch_bytes(url)
                text = fetched.body.decode("utf-8", errors="replace")
                parsed_data = extract_web_html(text, fetched.final_url)
                if _looks_like_social_login_wall(platform, parsed_data, url):
                    parsed_title = str(parsed_data.get("title") or "").strip()
                    title_low = parsed_title.lower()
                    if (
                        parsed_title
                        and parsed_title not in _GENERIC_SOCIAL_TITLES
                        and not any(marker in title_low for marker in _LOGIN_WALL_MARKERS)
                    ):
                        extracted["title"] = parsed_title
                    if parsed_data.get("author"):
                        extracted["author"] = parsed_data["author"]
                    if parsed_data.get("cover_url"):
                        extracted["cover_url"] = parsed_data["cover_url"]
                    extracted["summary"] = SOCIAL_LOGIN_WALL_HINT
                    extracted["raw_text"] = ""
                    meta["login_wall"] = True
                    meta["compliance_hint"] = SOCIAL_LOGIN_WALL_HINT
                else:
                    extracted.update(parsed_data)
            except SSRFError:
                raise
            except Exception as exc:
                meta["fetch_warning"] = redact_error(exc)
                meta["login_wall"] = True
                meta["compliance_hint"] = SOCIAL_LOGIN_WALL_HINT
                if not extracted["summary"]:
                    extracted["summary"] = SOCIAL_LOGIN_WALL_HINT
                extracted["raw_text"] = ""
        elif platform == "x" and parse_x_status_url(url):
            try:
                x_res = enrich_x_payload(
                    {"url": url, "title": title_override or url},
                    fetch_network=True,
                    expand_links=True,
                )
                x_meta = x_res.get("raw_metadata") if isinstance(x_res.get("raw_metadata"), dict) else {}
                meta.update(x_meta)
                extracted.update(
                    {
                        "title": x_res.get("title") or url,
                        "author": x_res.get("author") or "",
                        "summary": x_res.get("summary") or "",
                        "raw_text": x_res.get("raw_text") or "",
                        "cover_url": x_res.get("cover_url") or "",
                        "duration_sec": int(x_res.get("duration_sec") or 0),
                        "likes": int(x_res.get("likes") or 0),
                        "collects": int(x_res.get("collects") or 0),
                        "shares": int(x_res.get("shares") or 0),
                        "comments": int(x_res.get("comments") or 0),
                        "views": int(x_res.get("views") or 0),
                        "videos": list(x_res.get("videos") or []),
                    }
                )
                # If all free X status providers failed and returned no body, fall back to HTML scrape.
                if not extracted["raw_text"] and x_meta.get("x_provider_errors"):
                    fetched = safe_fetch_bytes(url)
                    text = fetched.body.decode("utf-8", errors="replace")
                    extracted.update(extract_web_html(text, fetched.final_url))
            except SSRFError:
                raise
            except Exception as exc:
                meta["fetch_warning"] = redact_error(exc)
                try:
                    fetched = safe_fetch_bytes(url)
                    text = fetched.body.decode("utf-8", errors="replace")
                    extracted.update(extract_web_html(text, fetched.final_url))
                except SSRFError:
                    raise
                except Exception:
                    pass
        else:
            fetched = safe_fetch_bytes(url)
            ctype = fetched.content_type.lower()
            text = fetched.body.decode("utf-8", errors="replace")
            if platform == "podcast_rss" or "xml" in ctype or text.lstrip().startswith("<?xml"):
                episodes = extract_podcast_rss(text, fetched.final_url, max_episodes=1)
                if episodes:
                    ep = episodes[0]
                    platform = "podcast_rss"
                    extracted.update(ep)
                else:
                    extracted.update(extract_web_html(text, fetched.final_url))
            else:
                extracted.update(extract_web_html(text, fetched.final_url))

    if title_override:
        extracted["title"] = title_override

    item, created = storage.upsert_item(
        url=url,
        canonical_url=canon,
        platform=platform,
        title=extracted.get("title") or url,
        author=extracted.get("author") or "",
        summary=extracted.get("summary") or "",
        raw_text=extracted.get("raw_text") or "",
        cover_url=extracted.get("cover_url") or "",
        audio_url=extracted.get("audio_url") or "",
        duration_sec=int(extracted.get("duration_sec") or 0),
        likes=int(extracted.get("likes") or 0),
        collects=int(extracted.get("collects") or 0),
        shares=int(extracted.get("shares") or 0),
        comments=int(extracted.get("comments") or 0),
        views=int(extracted.get("views") or 0),
        source_meta=meta,
        pattern=clean_pattern,
        expected_claim_token=expected_claim_token,
    )

    is_video = platform in ("youtube", "bilibili", "douyin") or (platform == "x" and bool(extracted.get("videos")))
    min_chars_for_ingest = MIN_VALID_TRANSCRIPT_CHARS if is_video else 0

    transcription: dict[str, Any] | None = None
    if transcribe_audio:
        if expected_claim_token and not storage.verify_claim_token(item["id"], expected_claim_token):
            raise StaleClaimError(f"Stale claim token for item {item['id']}; refusing transcription update")
        if preformatted_transcript_md.strip() or subtitle_text.strip():
            transcription = transcribe_media_to_archive(
                storage,
                item["id"],
                title=item["title"],
                subtitle_text=subtitle_text or None,
                preformatted_transcript_md=preformatted_transcript_md or None,
                chapters=yt_chapters,
                expected_claim_token=expected_claim_token,
                min_valid_chars=min_chars_for_ingest,
            )
            item = storage.get_item(item["id"], include_transcript=True) or item
        elif platform == "x" and fetch_network and extracted.get("videos"):
            try:
                transcription = transcribe_x_video_to_archive(
                    storage,
                    item["id"],
                    videos=list(extracted.get("videos") or []),
                    tweet_url=url,
                    title=item["title"],
                    expected_claim_token=expected_claim_token,
                )
                item = storage.get_item(item["id"], include_transcript=True) or item
            except (StaleClaimError, SSRFError):
                raise
            except Exception as exc:
                transcription = {"ok": False, "method": "error", "message": redact_error(exc)}
        elif fetch_network and extracted.get("audio_url"):
            try:
                transcription = transcribe_media_to_archive(
                    storage,
                    item["id"],
                    title=item["title"],
                    audio_url=extracted["audio_url"],
                    expected_claim_token=expected_claim_token,
                    min_valid_chars=min_chars_for_ingest,
                )
                item = storage.get_item(item["id"], include_transcript=True) or item
            except (StaleClaimError, SSRFError):
                raise
            except Exception as exc:
                transcription = {"ok": False, "method": "error", "message": redact_error(exc)}
        elif fetch_network and platform == "douyin":
            try:
                media_res = resolve_video_media_url("douyin", url)
                if media_res.get("ok") and (media_res.get("subtitle_text") or media_res.get("audio_url")):
                    transcription = transcribe_media_to_archive(
                        storage,
                        item["id"],
                        title=item["title"],
                        subtitle_text=media_res.get("subtitle_text") or None,
                        audio_url=media_res.get("audio_url") or None,
                        expected_claim_token=expected_claim_token,
                        download_headers=media_res.get("headers") if isinstance(media_res.get("headers"), dict) else None,
                        min_valid_chars=min_chars_for_ingest,
                    )
                    item = storage.get_item(item["id"], include_transcript=True) or item
                else:
                    transcription = {
                        "ok": False,
                        "method": str(media_res.get("method") or "unavailable"),
                        "message": str(media_res.get("error") or "未获取到抖音视频字幕或音轨"),
                    }
            except (StaleClaimError, SSRFError):
                raise
            except Exception as exc:
                transcription = {"ok": False, "method": "error", "message": redact_error(exc)}

    # Honest gate: mark video items full ONLY when an archived transcript is readable and meets the 80-char spoken bar.
    if is_video and not expected_claim_token:
        has_valid_archived_transcript = not needs_transcript_backfill(item, storage=storage)
        if has_valid_archived_transcript:
            update_item_source_meta(
                storage,
                item["id"],
                {
                    "transcript_status": "full",
                    "transcript_reason": "",
                    "transcript_method": str((transcription or {}).get("method") or "existing"),
                },
            )
            item = storage.get_item(item["id"], include_transcript=True) or item
        elif fetch_network or transcription is not None:
            reason = str((transcription or {}).get("message") or "未获取到完整视频逐字稿，当前仅保留标题/简介")[:240]
            update_item_source_meta(
                storage,
                item["id"],
                {
                    "transcript_status": "caption_only",
                    "transcript_reason": reason,
                    "transcript_method": str((transcription or {}).get("method") or "unavailable"),
                },
            )
            item = storage.get_item(item["id"], include_transcript=True) or item

    return {
        "item": item,
        "created": created,
        "transcription": transcription,
        "queued": False,
        "hint": meta.get("compliance_hint", ""),
    }


def hydrate_queued_item(
    storage: Storage,
    item: dict[str, Any],
    *,
    claim_token: str | None = None,
) -> dict[str, Any]:
    """Fetch deferred web/media content for fast-captured queued items before AI processing."""
    try:
        meta = json.loads(item.get("source_meta_json") or "{}")
        if not isinstance(meta, dict):
            meta = {}
    except json.JSONDecodeError:
        meta = {}

    raw_url = str(item.get("url") or "").strip()
    if (
        meta.get("needs_fetch")
        and not item.get("raw_text")
        and not item.get("transcript_path")
        and raw_url.startswith(("http://", "https://"))
    ):
        if claim_token and not storage.verify_claim_token(item["id"], claim_token):
            raise StaleClaimError(
                f"Stale claim token for item {item['id']}; refusing deferred network hydration"
            )
        ingest_url(
            storage,
            raw_url,
            fetch_network=True,
            title_override=str(meta.get("title_override") or ""),
            pattern=str(item.get("pattern") or "default"),
            enqueue=False,
            expected_claim_token=claim_token,
        )
        return storage.get_item(item["id"], include_transcript=True) or item
    return item


# --- Official CLI & Offline Importers ---


def import_export(storage: Storage, kind: str, data: bytes) -> dict[str, int]:
    """Use the same parsing and atomic insertion path for HTTP and local files."""
    def rows():
        for record in exports.records(kind, data):
            url = str(record.get("url") or "").strip()
            if not is_safe_http_url(url):
                continue
            text = str(record.get("content") or "")
            if re.search(r"<[a-zA-Z][^>]*>", text):
                parser = _ArticleHTMLParser()
                parser.feed(text)
                parser.close()
                text = parser.readable_text
            meta = {"importer": kind, "tags": exports.tags(record.get("tags")),
                    "time_added": record.get("time_added"), "highlights": record.get("highlights", [])}
            yield {
                "url": url, "canonical_url": canonicalize_url(url), "platform": detect_platform(url),
                "title": str(record.get("title") or "").strip() or url,
                "author": str(record.get("author") or "").strip(), "raw_text": normalize_markdown(text),
                "personal_note": normalize_markdown(record.get("note") or ""),
                "created_at": exports.timestamp(record.get("time_added")),
                "is_read": str(record.get("status")).lower() in ("archive", "archived", "read"),
                "source_meta_json": json.dumps(meta, ensure_ascii=False),
            }

    return storage.insert_export(kind, rows())


def import_file(storage: Storage, kind: str, path: Path) -> dict[str, int]:
    with Path(path).open("rb") as stream:
        return import_export(storage, kind, stream.read(exports.MAX_TOTAL + 1))


def import_bookmarks_html(storage: Storage, html_path: Path) -> dict[str, int]:
    return import_file(storage, "bookmarks", html_path)


def import_pocket(storage: Storage, path: Path) -> dict[str, int]:
    return import_file(storage, "pocket", path)


def import_omnivore(storage: Storage, path: Path) -> dict[str, int]:
    return import_file(storage, "omnivore", path)


def _extract_x_entry(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize a single X/Twitter bookmark record including note_tweet, quoted_tweet, and X Article."""
    # Support both flat export shapes and nested GraphQL/API shapes
    tweet = raw.get("legacy") if isinstance(raw.get("legacy"), dict) else raw
    tweet_id = str(raw.get("rest_id") or raw.get("id_str") or raw.get("id") or tweet.get("id_str") or "").strip()

    # Author extraction
    user = raw.get("user") or raw.get("author") or raw.get("core", {}).get("user_results", {}).get("result", {}).get("legacy") or {}
    screen_name = ""
    display_name = ""
    if isinstance(user, dict):
        screen_name = str(user.get("screen_name") or user.get("username") or "").strip()
        display_name = str(user.get("name") or "").strip()
    elif isinstance(user, str):
        screen_name = user.strip()
    author = f"{display_name} (@{screen_name})".strip() if display_name and screen_name else (screen_name or display_name)

    # Full text: prefer note_tweet (long posts) > X Article > full_text > text
    parts: list[str] = []
    note_text = ""
    note_tweet = raw.get("note_tweet") or tweet.get("note_tweet")
    if isinstance(note_tweet, dict):
        note_text = (
            note_tweet.get("text")
            or note_tweet.get("note_tweet_results", {}).get("result", {}).get("text")
            or ""
        )
    elif isinstance(note_tweet, str):
        note_text = note_tweet

    base_text = str(note_text or raw.get("full_text") or tweet.get("full_text") or raw.get("text") or tweet.get("text") or "").strip()
    if base_text:
        parts.append(base_text)

    # X Article extraction
    article = raw.get("article") or raw.get("article_results", {}).get("result") or tweet.get("article")
    article_title = ""
    if isinstance(article, dict):
        article_title = str(article.get("title") or "").strip()
        article_body = str(
            article.get("plain_text")
            or article.get("text")
            or article.get("preview_text")
            or article.get("body")
            or ""
        ).strip()
        if article_title or article_body:
            parts.append(f"## X Article: {article_title}\n\n{article_body}".strip())

    # Quoted tweet extraction
    quoted = (
        raw.get("quoted_tweet")
        or raw.get("quoted_status")
        or raw.get("quoted_status_result", {}).get("result")
    )
    if isinstance(quoted, dict):
        q_legacy = quoted.get("legacy") if isinstance(quoted.get("legacy"), dict) else quoted
        q_note = quoted.get("note_tweet") or {}
        q_text = ""
        if isinstance(q_note, dict):
            q_text = str(
                q_note.get("text")
                or q_note.get("note_tweet_results", {}).get("result", {}).get("text")
                or ""
            ).strip()
        q_text = q_text or str(q_legacy.get("full_text") or q_legacy.get("text") or "").strip()
        q_author = ""
        q_user = quoted.get("user") or quoted.get("author") or {}
        if isinstance(q_user, dict):
            q_author = str(q_user.get("screen_name") or q_user.get("username") or q_user.get("name") or "").strip()
        elif isinstance(q_user, str):
            q_author = q_user.strip()
        if q_text:
            header = f"> Quoted (@{q_author}):" if q_author else "> Quoted:"
            parts.append(f"{header}\n> {q_text}")

    combined_text = "\n\n".join(p for p in parts if p).strip()
    url = str(raw.get("url") or raw.get("tweet_url") or "").strip()
    if not url and tweet_id:
        handle = screen_name or "i"
        url = f"https://x.com/{handle}/status/{tweet_id}"
    if not is_safe_http_url(url):
        return None

    first_line = (article_title or base_text.splitlines()[0] if base_text else url).strip()
    title = first_line[:120] + ("…" if len(first_line) > 120 else "")
    return {
        "url": url,
        "title": title,
        "author": author,
        "summary": combined_text[:400],
        "raw_text": combined_text,
    }


def import_x_json(storage: Storage, json_path: Path) -> dict[str, int]:
    """Import offline X/Twitter bookmark JSON export (supports note_tweet, quoted_tweet, X Article)."""
    data = json.loads(Path(json_path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        records = data.get("bookmarks") or data.get("tweets") or data.get("items") or data.get("data") or []
    elif isinstance(data, list):
        records = data
    else:
        records = []

    added = 0
    updated = 0
    for rec in records:
        if not isinstance(rec, dict):
            continue
        norm = _extract_x_entry(rec)
        if not norm:
            continue
        _, created = storage.upsert_item(
            url=norm["url"],
            canonical_url=canonicalize_url(norm["url"]),
            platform="x",
            title=norm["title"],
            author=norm["author"],
            summary=norm["summary"],
            raw_text=norm["raw_text"],
            source_meta={"importer": "x_json"},
        )
        if created:
            added += 1
        else:
            updated += 1
    storage.record_sync_run(source="x_json", status="ok", added_count=added, updated_count=updated)
    return {"added": added, "updated": updated, "total": added + updated}


def _fetch_gh_readme(full_name: str) -> str:
    gh = shutil.which("gh")
    if not gh or "/" not in full_name:
        return ""
    proc = subprocess.run(
        [gh, "api", f"repos/{full_name}/readme"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        check=False,
    )
    if proc.returncode != 0:
        return ""
    try:
        payload = json.loads(proc.stdout)
        encoded = payload.get("content", "")
        if encoded:
            return base64.b64decode(encoded).decode("utf-8", errors="replace")[:80000]
    except Exception:
        return ""
    return ""


def import_github(
    storage: Storage,
    *,
    from_json: Path | None = None,
    limit: int = 100,
    fetch_readme: bool = False,
) -> dict[str, int]:
    """Import GitHub Starred repos via official `gh api user/starred --paginate` or offline JSON."""
    if from_json is not None:
        raw_data = json.loads(Path(from_json).read_text(encoding="utf-8-sig"))
        repos = raw_data if isinstance(raw_data, list) else raw_data.get("items") or raw_data.get("repos") or []
    else:
        gh = shutil.which("gh")
        if not gh:
            raise RuntimeError(
                "GitHub CLI (`gh`) not found. Install `gh` and run `gh auth login`, "
                "or pass `--from-json <file>` for offline import."
            )
        proc = subprocess.run(
            [gh, "api", "user/starred", "--paginate", "--slurp"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"gh api user/starred failed: {redact_error(proc.stderr.strip())[:300]}")
        pages = json.loads(proc.stdout)
        repos = []
        for page in pages:
            if isinstance(page, list):
                repos.extend(page)
            elif isinstance(page, dict):
                repos.append(page)

    added = 0
    updated = 0
    for repo in repos[: max(1, limit)]:
        if not isinstance(repo, dict):
            continue
        url = str(repo.get("html_url") or repo.get("url") or "").strip()
        full_name = str(repo.get("full_name") or repo.get("name") or url).strip()
        if not is_safe_http_url(url):
            continue
        desc = str(repo.get("description") or "").strip()
        lang = str(repo.get("language") or "").strip()
        stars = int(repo.get("stargazers_count") or repo.get("stars") or 0)
        topics = repo.get("topics") or []
        readme = normalize_markdown(str(repo.get("readme") or "")).strip()
        if not readme and fetch_readme and from_json is None:
            readme = _fetch_gh_readme(full_name)
        owner = repo.get("owner")
        author = owner.get("login", "") if isinstance(owner, dict) else str(owner or "")
        header_lines = [
            f"# {full_name}",
            f"- Language: {lang or 'Unknown'} | Stars: {stars}",
            f"- Topics: {', '.join(topics)}" if topics else "",
            "",
            desc,
        ]
        header_text = "\n".join(line for line in header_lines if line is not None).strip()
        has_readme = bool(readme)
        raw_text = f"{header_text}{README_SECTION_MARKER}{readme}" if has_readme else header_text
        _, created = storage.upsert_item(
            url=url,
            canonical_url=canonicalize_url(url),
            platform="github",
            title=full_name,
            author=author,
            summary=desc[:400],
            raw_text=raw_text,
            source_meta={
                "importer": "github",
                "language": lang,
                "stars": stars,
                "topics": topics,
                "has_readme": has_readme,
            },
            replace_raw_text=has_readme,
        )
        if created:
            added += 1
        else:
            updated += 1

    storage.record_sync_run(source="github", status="ok", added_count=added, updated_count=updated)
    return {"added": added, "updated": updated, "total": added + updated}


def import_douyin_json(storage: Storage, json_path: Path) -> dict[str, int]:
    """Import official `douyin-open-cli` JSON output cleanly (zero unofficial scraping)."""
    data = json.loads(Path(json_path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        items = (
            data.get("list")
            or data.get("data", {}).get("list")
            or data.get("items")
            or data.get("videos")
            or []
        )
    elif isinstance(data, list):
        items = data
    else:
        items = []

    added = 0
    updated = 0
    for rec in items:
        if not isinstance(rec, dict):
            continue
        item_id = str(rec.get("item_id") or rec.get("aweme_id") or rec.get("id") or "").strip()
        url = str(rec.get("share_url") or rec.get("url") or "").strip()
        if not url and item_id:
            url = f"https://www.douyin.com/video/{item_id}"
        if not is_safe_http_url(url):
            continue
        title = str(rec.get("title") or rec.get("desc") or url).strip()
        author = str(rec.get("author") or rec.get("nickname") or "").strip()
        transcript = str(rec.get("text") or rec.get("transcript") or rec.get("desc") or title).strip()
        cover = str(rec.get("cover") or rec.get("cover_url") or "").strip()
        duration_sec = int(rec.get("duration") or rec.get("duration_sec") or 0)
        _, created = storage.upsert_item(
            url=url,
            canonical_url=canonicalize_url(url),
            platform="douyin",
            title=title[:140],
            author=author,
            summary=transcript[:400],
            raw_text=transcript,
            cover_url=cover if is_safe_http_url(cover) else "",
            duration_sec=duration_sec,
            source_meta={"importer": "douyin_open_json", "item_id": item_id},
        )
        if created:
            added += 1
        else:
            updated += 1
    storage.record_sync_run(source="douyin_open_json", status="ok", added_count=added, updated_count=updated)
    return {"added": added, "updated": updated, "total": added + updated}


def import_markdown(storage: Storage, md_path: Path) -> dict[str, int]:
    """Import URLs or standalone Markdown note from a .md file."""
    path = Path(md_path)
    text = normalize_markdown(path.read_text(encoding="utf-8-sig", errors="replace"))
    md_links = re.findall(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", text)
    seen_urls: set[str] = set()
    added = 0
    updated = 0

    for label, url in md_links:
        if not is_safe_http_url(url):
            continue
        canon = canonicalize_url(url)
        if canon in seen_urls:
            continue
        seen_urls.add(canon)
        _, created = storage.upsert_item(
            url=url,
            canonical_url=canon,
            platform=detect_platform(url),
            title=label.strip() or url,
            source_meta={"importer": "markdown", "source_file": path.name},
        )
        if created:
            added += 1
        else:
            updated += 1

    for url in URL_RE.findall(text):
        cleaned = url.rstrip(".,;:)")
        if not is_safe_http_url(cleaned):
            continue
        canon = canonicalize_url(cleaned)
        if canon in seen_urls:
            continue
        seen_urls.add(canon)
        _, created = storage.upsert_item(
            url=cleaned,
            canonical_url=canon,
            platform=detect_platform(cleaned),
            title=cleaned,
            source_meta={"importer": "markdown", "source_file": path.name},
        )
        if created:
            added += 1
        else:
            updated += 1

    # If the Markdown file had no URLs, import the note itself as a local knowledge stash
    if not seen_urls and text.strip():
        resolved_path = path.resolve()
        first_heading = next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.strip()), resolved_path.stem)
        path_digest = hashlib.sha256(resolved_path.as_posix().encode("utf-8")).hexdigest()[:12]
        safe_basename = urllib.parse.quote(resolved_path.name, safe=".-_")
        note_url = f"local-note://{safe_basename}#{path_digest}"
        _, created = storage.upsert_item(
            url=note_url,
            canonical_url=note_url,
            platform="web",
            title=first_heading,
            summary=text.strip()[:400],
            raw_text=text.strip(),
            source_meta={"importer": "markdown_note", "source_file": resolved_path.name, "source_digest": path_digest},
            replace_raw_text=True,
        )
        if created:
            added += 1
        else:
            updated += 1

    storage.record_sync_run(source="markdown", status="ok", added_count=added, updated_count=updated)
    return {"added": added, "updated": updated, "total": added + updated}


def import_inbox(storage: Storage, inbox_dir: Path) -> dict[str, int]:
    """Import all .md files from a local drop folder (iPhone Shortcuts / Obsidian workflows)."""
    folder = Path(inbox_dir)
    if not folder.is_dir():
        raise FileNotFoundError(f"Inbox directory not found: {folder}")
    total_added = 0
    total_updated = 0
    for md_file in sorted(folder.glob("*.md")):
        res = import_markdown(storage, md_file)
        total_added += res["added"]
        total_updated += res["updated"]
    return {"added": total_added, "updated": total_updated, "total": total_added + total_updated}
