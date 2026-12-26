"""YouTube Public/Unlisted Playlist read-only External Connector v1 (zero cookies, zero login).

Domain: Open-Core Built-in Connector (YouTube Playlists + official subtitles/chapters metadata).
IO: Pure thread-safe `handle_request(req)` with thin CLI `main()` shell. Primary fetch via
    `yt-dlp --flat-playlist --dump-single-json --no-warnings -- <url>` (metadata only, zero download),
    automatic fallback to YouTube official public Atom RSS Feed (`https://www.youtube.com/feeds/videos.xml`)
    over SSRF-pinned HTTPS. Zero cookies, zero keychain prompts, zero video/audio download.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import os
from pathlib import Path
import random
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit
import xml.etree.ElementTree as ET

PROTOCOL_VERSION = 1
CLI_TIMEOUT_SEC = 45.0
MAX_OUTPUT_BYTES = 10 * 1024 * 1024
MAX_RSS_BYTES = 5 * 1024 * 1024
DEFAULT_PAGE_LIMIT = 50
MAX_PAGE_LIMIT = 200
MAX_PLAYLISTS = 20

ALLOWED_YOUTUBE_HOSTS: frozenset[str] = frozenset(
    (
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
    )
)
RSS_ALLOW_HOSTS: frozenset[str] = frozenset(("www.youtube.com",))
PRIVATE_PLAYLIST_IDS: frozenset[str] = frozenset(("WL", "LL"))
PRIVATE_PLAYLIST_MESSAGE = (
    "稍后观看 / 点赞属于 YouTube 私密列表，无需登录最稳的方式是在 YouTube 新建一个"
    "『不列出（Unlisted）』播放列表，将链接填入此处即可自动同步"
)

PLAYLIST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,64}$")
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
EXTRA_CLI_BIN_DIRS: tuple[str, ...] = ("/opt/homebrew/bin", "/usr/local/bin")
FAKE_IP_NETWORK = ipaddress.ip_network("198.18.0.0/15")
_LOCAL_SUFFIXES = (".local", ".internal", ".localhost", ".home.arpa", ".lan")

_ATOM_NS = "{http://www.w3.org/2005/Atom}"
_YT_NS = "{http://www.youtube.com/xml/schemas/2015}"
_MEDIA_NS = "{http://search.yahoo.com/mrss/}"


def _respond(
    ok: bool,
    *,
    data: dict[str, Any] | None = None,
    code: str = "",
    message: str = "",
    retryable: bool = True,
) -> dict[str, Any]:
    if ok:
        return {"ok": True, "data": data or {}}
    return {
        "ok": False,
        "error": {
            "code": code or "CONNECTOR_ERROR",
            "message": str(message or "")[:400],
            "retryable": retryable,
        },
    }


def _emit(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _find_cli_binary(name: str = "yt-dlp", *, home: Path | None = None) -> str | None:
    """Locate a CLI executable on PATH or Homebrew/local bin directories (macOS/Windows GUI safe)."""
    found = shutil.which(name)
    if found:
        return found
    user_home = (home or Path.home()).expanduser()
    for cand in (
        *(Path(d) / name for d in EXTRA_CLI_BIN_DIRS),
        user_home / ".local" / "bin" / name,
    ):
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def _tool_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for key in ("HOME", "USERPROFILE", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP", "SSL_CERT_FILE", "SystemRoot"):
        val = os.environ.get(key)
        if val:
            env[key] = val
    home_val = env.get("HOME") or env.get("USERPROFILE") or str(Path.home())
    path_parts = [*EXTRA_CLI_BIN_DIRS, str(Path(home_val) / ".local" / "bin")]
    if os.environ.get("PATH"):
        path_parts.append(os.environ["PATH"])
    env["PATH"] = os.pathsep.join(path_parts)
    return env


def _is_valid_public_domain(host: str) -> bool:
    clean = (host or "").strip().lower().rstrip(".")
    if not clean or "." not in clean:
        return False
    if clean in ("localhost", "localhost.localdomain") or clean.endswith(_LOCAL_SUFFIXES):
        return False
    try:
        ipaddress.ip_address(clean)
        return False
    except ValueError:
        return True


def _public_socket(pair: tuple[str, int], timeout: float, source_address: Any = None) -> socket.socket:
    allow_fake_ip = _is_valid_public_domain(pair[0])
    addresses = socket.getaddrinfo(pair[0], pair[1], type=socket.SOCK_STREAM)
    if not addresses:
        raise RuntimeError("CONNECTOR_ERROR:YouTube 域名解析为空。")
    for item in addresses:
        ip = ipaddress.ip_address(item[4][0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if allow_fake_ip and isinstance(ip, ipaddress.IPv4Address) and ip in FAKE_IP_NETWORK:
            continue
        if not ip.is_global or ip.is_multicast:
            raise RuntimeError("SSRF_BLOCKED:拒绝访问非公网地址。")
    last_exc: OSError | None = None
    for family, kind, proto, _, address in addresses:
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(timeout)
            sock.connect(address)
            return sock
        except OSError as exc:
            last_exc = exc
            sock.close()
    raise RuntimeError(f"CONNECTOR_ERROR:{last_exc or '连接 YouTube 失败'}")


def _https_get_text(url: str, *, allow_hosts: frozenset[str] = RSS_ALLOW_HOSTS, timeout: float = 12.0) -> str:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    if (
        parts.scheme != "https"
        or not host
        or parts.username is not None
        or parts.password is not None
        or parts.fragment
        or any(ord(c) < 32 or c.isspace() for c in url)
    ):
        raise RuntimeError("URL_BLOCKED:非法的 YouTube HTTPS 请求地址。")
    if host not in allow_hosts:
        raise RuntimeError("HOST_BLOCKED:仅允许访问 YouTube 官方白名单域名。")

    ctx = ssl.create_default_context()
    conn = http.client.HTTPSConnection(host, timeout=timeout, context=ctx)
    conn._create_connection = _public_socket  # type: ignore[method-assign]
    try:
        target = parts.path + ("?" + parts.query if parts.query else "")
        conn.request("GET", target, headers={"User-Agent": "iClip-YouTubePlaylist/1.0 (public read-only)"})
        resp = conn.getresponse()
        if resp.status == 429:
            raise RuntimeError("RATE_LIMITED:YouTube 触发请求限流，已暂停。")
        if resp.status in (401, 403):
            raise RuntimeError("UNAVAILABLE:该播放列表为私密或不可访问，请确认权限为公开或不列出（Unlisted）。")
        if resp.status == 404:
            raise RuntimeError("UNAVAILABLE:未找到该 YouTube 播放列表，请检查链接或 ID。")
        if resp.status != 200:
            raise RuntimeError(f"CONNECTOR_ERROR:YouTube Atom RSS 接口返回异常状态（HTTP {resp.status}）。")
        body = resp.read(MAX_RSS_BYTES + 1)
        if len(body) > MAX_RSS_BYTES:
            raise RuntimeError("CONNECTOR_ERROR:YouTube RSS 响应超出安全大小上限。")
        return body.decode("utf-8", errors="replace")
    finally:
        conn.close()


def parse_playlist_entry(raw_entry: str) -> str:
    """Validate and extract a canonical YouTube Playlist ID from a URL or bare Playlist ID.

    - Explicitly rejects private `WL` (Watch Later) and `LL` (Liked Videos) with Chinese guidance.
    - Strictly enforces YouTube allowlisted domains and `^[A-Za-z0-9_-]{10,64}$` Playlist ID format.
    """
    raw = str(raw_entry or "").strip()
    if not raw:
        raise RuntimeError("INVALID_ID:播放列表链接或 ID 不能为空。")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise RuntimeError("URL_BLOCKED:播放列表输入包含非法控制字符。")

    if raw.upper() in PRIVATE_PLAYLIST_IDS:
        raise RuntimeError(f"FAV_UNSUPPORTED:{PRIVATE_PLAYLIST_MESSAGE}")

    looks_like_url = ("://" in raw) or ("/" in raw) or ("?" in raw) or ("." in raw) or (":" in raw)
    if looks_like_url:
        if "://" not in raw:
            if raw.lower().startswith(("youtube.com/", "www.youtube.com/", "m.youtube.com/", "music.youtube.com/", "youtu.be/")):
                raw = "https://" + raw
            else:
                raise RuntimeError("URL_BLOCKED:仅支持 https:// 开头的 YouTube 播放列表链接或合法 Playlist ID。")
        parts = urlsplit(raw)
        scheme = (parts.scheme or "").lower()
        if scheme not in ("https", "http"):
            raise RuntimeError("URL_BLOCKED:仅支持 HTTP(S) YouTube 播放列表链接。")
        if parts.username is not None or parts.password is not None:
            raise RuntimeError("URL_BLOCKED:播放列表链接不允许包含账号密码。")
        host = (parts.hostname or "").lower().rstrip(".")
        if host not in ALLOWED_YOUTUBE_HOSTS:
            raise RuntimeError(
                "HOST_BLOCKED:仅允许 youtube.com / www.youtube.com / m.youtube.com / music.youtube.com / youtu.be 域名。"
            )
        qs = parse_qs(parts.query, keep_blank_values=False)
        list_vals = qs.get("list") or []
        pid = str(list_vals[0]).strip() if list_vals else ""
        if not pid:
            raise RuntimeError("INVALID_ID:该 YouTube 链接缺少 list= 播放列表参数。")
        if pid.upper() in PRIVATE_PLAYLIST_IDS:
            raise RuntimeError(f"FAV_UNSUPPORTED:{PRIVATE_PLAYLIST_MESSAGE}")
        if not PLAYLIST_ID_RE.fullmatch(pid):
            raise RuntimeError("INVALID_ID:YouTube 播放列表 ID 格式无效（需为 10-64 位字母、数字、下划线或连字符）。")
        return pid

    if not PLAYLIST_ID_RE.fullmatch(raw):
        raise RuntimeError("INVALID_ID:无效的 YouTube 播放列表链接或 ID。")
    return raw


def parse_playlist_inputs(settings: dict[str, Any], params: dict[str, Any]) -> list[str]:
    """Extract and validate one or more YouTube playlist IDs from settings/params (comma or newline separated)."""
    raw_sources: list[Any] = []
    for container in (params, settings):
        if not isinstance(container, dict):
            continue
        for key in ("playlist_urls", "playlist_url"):
            val = container.get(key)
            if val is not None:
                raw_sources.append(val)

    tokens: list[str] = []
    for src in raw_sources:
        if isinstance(src, list):
            for entry in src:
                s = str(entry or "").strip()
                if s:
                    tokens.append(s)
        elif isinstance(src, str):
            for chunk in re.split(r"[\r\n,，]+", src):
                s = chunk.strip()
                if s:
                    tokens.append(s)

    playlist_ids: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        pid = parse_playlist_entry(token)
        if pid not in seen:
            seen.add(pid)
            playlist_ids.append(pid)
        if len(playlist_ids) >= MAX_PLAYLISTS:
            break
    return playlist_ids


def extract_video_id(params: dict[str, Any]) -> str:
    """Validate and extract an 11-character YouTube video ID from params."""
    for key in ("work_key", "detail_token", "url"):
        raw = str(params.get(key) or "").strip()
        if not raw:
            continue
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
            raise RuntimeError("URL_BLOCKED:视频链接包含非法控制字符。")
        if raw.startswith("youtube:"):
            cand = raw.split(":", 1)[1].strip()
            if VIDEO_ID_RE.fullmatch(cand):
                return cand
            raise RuntimeError("INVALID_VIDEO_ID:无效的 YouTube 视频 ID。")
        if VIDEO_ID_RE.fullmatch(raw):
            return raw
        if "://" in raw or "/" in raw:
            parts = urlsplit(raw)
            if (parts.scheme or "").lower() not in ("https", "http"):
                raise RuntimeError("URL_BLOCKED:仅支持 HTTP(S) YouTube 视频链接。")
            if parts.username is not None or parts.password is not None:
                raise RuntimeError("URL_BLOCKED:视频链接不允许包含账号密码。")
            host = (parts.hostname or "").lower().rstrip(".")
            if host not in ALLOWED_YOUTUBE_HOSTS:
                raise RuntimeError("HOST_BLOCKED:仅允许访问 YouTube 官方白名单域名。")
            segs = [s for s in (parts.path or "").split("/") if s]
            if host == "youtu.be" and segs and VIDEO_ID_RE.fullmatch(segs[0]):
                return segs[0]
            qs = parse_qs(parts.query, keep_blank_values=False)
            v_vals = qs.get("v") or []
            if v_vals and VIDEO_ID_RE.fullmatch(str(v_vals[0]).strip()):
                return str(v_vals[0]).strip()
            if len(segs) >= 2 and segs[0].lower() in ("shorts", "live", "embed", "v") and VIDEO_ID_RE.fullmatch(segs[1]):
                return segs[1]
    raise RuntimeError("INVALID_VIDEO_ID:请提供有效的 YouTube 视频链接或 11 位视频 ID。")


def _normalize_upload_date(raw: Any) -> str:
    s = str(raw or "").strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return s[:32]


def _safe_int(val: Any) -> int:
    if isinstance(val, bool) or val is None:
        return 0
    if isinstance(val, int):
        return max(0, val)
    if isinstance(val, float):
        return max(0, int(val))
    s = str(val).strip()
    return int(s) if s.isdigit() else 0


def _build_playlist_item(
    *,
    video_id: str,
    title: str,
    author: str,
    duration_sec: int,
    published_at: str,
    summary: str,
    playlist_id: str,
    playlist_title: str,
    engine: str,
) -> dict[str, Any]:
    canonical_url = f"https://www.youtube.com/watch?v={video_id}"
    cover_url = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    clean_title = (title or canonical_url).strip()[:300]
    clean_author = (author or "").strip()[:120]
    clean_summary = (summary or "").strip()[:1000]
    item: dict[str, Any] = {
        "work_key": f"youtube:{video_id}",
        "url": canonical_url,
        "canonical_url": canonical_url,
        "platform": "youtube",
        "title": clean_title,
        "author": clean_author,
        "summary": clean_summary,
        "raw_text": "",
        "cover_url": cover_url,
        "duration_sec": max(0, int(duration_sec)),
        "published_at": published_at,
        "needs_detail": True,
        "raw_metadata": {
            "video_id": video_id,
            "playlist_id": playlist_id,
            "playlist_title": playlist_title[:180],
            "published_at": published_at,
            "fetch_engine": engine,
        },
    }
    return item


def _fetch_playlist_via_ytdlp(playlist_id: str, *, timeout: float = CLI_TIMEOUT_SEC) -> tuple[str, list[dict[str, Any]]]:
    """Primary engine: `yt-dlp --flat-playlist --dump-single-json --no-warnings -- <playlist_url>`."""
    ytdlp_bin = _find_cli_binary("yt-dlp")
    if not ytdlp_bin:
        raise RuntimeError("CLI_MISSING:未找到本机 yt-dlp。")
    playlist_url = f"https://www.youtube.com/playlist?list={playlist_id}"
    cmd = [
        ytdlp_bin,
        "--flat-playlist",
        "--dump-single-json",
        "--no-warnings",
        "--",
        playlist_url,
    ]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=_tool_env(),
        shell=False,
    )
    try:
        stdout_b, stderr_b = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.wait(timeout=5.0)
        raise RuntimeError("TIMEOUT:yt-dlp 读取播放列表超时。") from exc
    if len(stdout_b) > MAX_OUTPUT_BYTES:
        raise RuntimeError("CONNECTOR_ERROR:yt-dlp 播放列表输出超出安全上限。")

    stdout_txt = stdout_b.decode("utf-8", errors="replace").strip()
    stderr_txt = stderr_b.decode("utf-8", errors="replace").strip()
    if proc.returncode != 0:
        low = f"{stderr_txt}\n{stdout_txt}".lower()
        if "private" in low or "this playlist does not exist" in low:
            raise RuntimeError("UNAVAILABLE:播放列表不存在或为私密状态，请确认设置为公开或不列出（Unlisted）。")
        if "429" in low or "too many requests" in low:
            raise RuntimeError("RATE_LIMITED:YouTube 触发限流，已暂停同步。")
        raise RuntimeError(f"CONNECTOR_ERROR:{(stderr_txt or stdout_txt or 'yt-dlp 读取失败')[:220]}")
    if not stdout_txt:
        raise RuntimeError("CONNECTOR_ERROR:yt-dlp 返回空播放列表 JSON。")
    try:
        payload = json.loads(stdout_txt)
    except json.JSONDecodeError as exc:
        raise RuntimeError("CONNECTOR_ERROR:yt-dlp 返回的播放列表数据不是有效 JSON。") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("CONNECTOR_ERROR:yt-dlp 播放列表结构异常。")

    playlist_title = str(payload.get("title") or "").strip()
    raw_entries = payload.get("entries")
    if not isinstance(raw_entries, list):
        raw_entries = []

    items: list[dict[str, Any]] = []
    for entry in raw_entries:
        if not isinstance(entry, dict):
            continue
        vid = str(entry.get("id") or "").strip()
        if not VIDEO_ID_RE.fullmatch(vid):
            raw_u = str(entry.get("url") or entry.get("webpage_url") or "").strip()
            if raw_u:
                try:
                    vid = extract_video_id({"url": raw_u})
                except RuntimeError:
                    continue
            else:
                continue
        title = str(entry.get("title") or "").strip()
        if title in ("[Deleted video]", "[Private video]"):
            continue
        author = str(entry.get("channel") or entry.get("uploader") or payload.get("channel") or payload.get("uploader") or "").strip()
        duration_sec = _safe_int(entry.get("duration"))
        published_at = _normalize_upload_date(entry.get("upload_date") or entry.get("release_date"))
        summary = str(entry.get("description") or "").strip()
        items.append(
            _build_playlist_item(
                video_id=vid,
                title=title,
                author=author,
                duration_sec=duration_sec,
                published_at=published_at,
                summary=summary,
                playlist_id=playlist_id,
                playlist_title=playlist_title,
                engine="yt-dlp",
            )
        )
    return playlist_title, items


def _parse_atom_rss_xml(xml_text: str, playlist_id: str) -> tuple[str, list[dict[str, Any]]]:
    """Parse YouTube official public Atom RSS XML into normalized playlist items."""
    text = str(xml_text or "")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise RuntimeError("CONNECTOR_ERROR:拒绝解析包含 DTD/ENTITY 的 XML 响应。")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise RuntimeError("CONNECTOR_ERROR:YouTube Atom RSS XML 解析失败。") from exc

    playlist_title = str(root.findtext(f"{_ATOM_NS}title") or "").strip()
    items: list[dict[str, Any]] = []
    for entry in root.findall(f"{_ATOM_NS}entry"):
        vid = str(entry.findtext(f"{_YT_NS}videoId") or "").strip()
        if not VIDEO_ID_RE.fullmatch(vid):
            continue
        title = str(entry.findtext(f"{_ATOM_NS}title") or "").strip()
        author_el = entry.find(f"{_ATOM_NS}author")
        author = str(author_el.findtext(f"{_ATOM_NS}name") or "").strip() if author_el is not None else ""
        published_at = str(entry.findtext(f"{_ATOM_NS}published") or entry.findtext(f"{_ATOM_NS}updated") or "").strip()
        media_group = entry.find(f"{_MEDIA_NS}group")
        summary = ""
        if media_group is not None:
            summary = str(media_group.findtext(f"{_MEDIA_NS}description") or "").strip()
        items.append(
            _build_playlist_item(
                video_id=vid,
                title=title,
                author=author,
                duration_sec=0,
                published_at=published_at,
                summary=summary,
                playlist_id=playlist_id,
                playlist_title=playlist_title,
                engine="atom_rss",
            )
        )
    return playlist_title, items


def _fetch_playlist_via_atom_rss(playlist_id: str) -> tuple[str, list[dict[str, Any]]]:
    """Fallback engine: YouTube official public Atom RSS Feed (SSRF-pinned HTTPS)."""
    feed_url = f"https://www.youtube.com/feeds/videos.xml?playlist_id={playlist_id}"
    xml_text = _https_get_text(feed_url, allow_hosts=RSS_ALLOW_HOSTS)
    return _parse_atom_rss_xml(xml_text, playlist_id)


def _sleep_between_playlists() -> None:
    """Polite serial backoff between multiple playlists."""
    time.sleep(random.uniform(1.2, 2.2))


def _fetch_single_playlist(playlist_id: str) -> tuple[str, list[dict[str, Any]], str]:
    """Dual-engine fetch: yt-dlp primary -> YouTube official public Atom RSS fallback."""
    yt_err: RuntimeError | None = None
    try:
        pl_title, items = _fetch_playlist_via_ytdlp(playlist_id)
        return pl_title, items, "yt-dlp"
    except RuntimeError as exc:
        code = str(exc).split(":", 1)[0] if ":" in str(exc) else ""
        if code in ("RATE_LIMITED", "FAV_UNSUPPORTED", "URL_BLOCKED", "HOST_BLOCKED", "SSRF_BLOCKED"):
            raise
        yt_err = exc

    try:
        pl_title, items = _fetch_playlist_via_atom_rss(playlist_id)
        return pl_title, items, "atom_rss"
    except RuntimeError as rss_exc:
        if yt_err is not None:
            yt_code = str(yt_err).split(":", 1)[0] if ":" in str(yt_err) else ""
            if yt_code == "UNAVAILABLE":
                raise yt_err from rss_exc
        raise


def _import_media_resolver() -> Any:
    """Import shared favbrain.media_resolver cleanly in both frozen in-process and isolated -I subprocess modes."""
    try:
        from favbrain import media_resolver

        return media_resolver
    except ImportError:
        repo_root = Path(__file__).resolve().parents[3]
        if (repo_root / "favbrain" / "media_resolver.py").is_file():
            root_str = str(repo_root)
            if root_str not in sys.path:
                sys.path.insert(0, root_str)
            from favbrain import media_resolver

            return media_resolver
        raise


def _fetch_video_detail(video_id: str) -> dict[str, Any]:
    """Fetch official subtitles + chapters + metadata for a YouTube video (0 MB video/audio downloaded)."""
    canonical_url = f"https://www.youtube.com/watch?v={video_id}"
    resolver = _import_media_resolver()
    res = resolver.extract_youtube_subtitles_and_metadata(canonical_url)
    if not isinstance(res, dict) or (not res.get("ok") and not res.get("title")):
        err = str((res or {}).get("error") or "无法读取该 YouTube 视频信息。")
        if (res or {}).get("method") == "ytdlp_missing":
            raise RuntimeError("CLI_MISSING:未找到本机 yt-dlp，请安装后提取 YouTube 字幕与章节。")
        raise RuntimeError(f"UNAVAILABLE:{err}")

    has_subs = bool(res.get("has_valid_subtitles") and str(res.get("transcript_md") or "").strip())
    desc = str(res.get("description") or res.get("summary") or "").strip()
    out: dict[str, Any] = {
        "url": canonical_url,
        "title": str(res.get("title") or canonical_url)[:300],
        "author": str(res.get("author") or "")[:120],
        "summary": desc[:1000],
        "description": desc[:4000],
        "raw_text": desc[:4000],
        "cover_url": str(res.get("cover_url") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"),
        "published_at": str(res.get("published_at") or ""),
        "transcript_status": "full" if has_subs else "caption_only",
        "raw_metadata": {
            "video_id": video_id,
            "published_at": str(res.get("published_at") or ""),
            "chapters": list(res.get("chapters") or []),
            "chapter_count": int(res.get("chapter_count") or 0),
            "subtitle_lang": str(res.get("subtitle_lang") or ""),
            "subtitle_kind": str(res.get("subtitle_kind") or ""),
            "transcript_status": "full" if has_subs else "caption_only",
            "transcript_method": str(res.get("method") or ""),
        },
    }
    dur = _safe_int(res.get("duration_sec"))
    if dur > 0:
        out["duration_sec"] = dur
    if has_subs:
        out["transcript_md"] = str(res["transcript_md"])
    return out


def handle_request(req: dict[str, Any]) -> dict[str, Any]:
    """Execute one Connector Protocol v1 request dict as a pure, thread-safe function (no stdio mutation)."""
    if not isinstance(req, dict):
        return _respond(False, code="INVALID_REQUEST", message="Request must be a JSON object.", retryable=False)
    try:
        action = str(req.get("action") or "")
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        settings = req.get("settings") if isinstance(req.get("settings"), dict) else {}

        if action in ("health", "status"):
            playlist_ids = parse_playlist_inputs(settings, params)
            ytdlp_ok = _find_cli_binary("yt-dlp") is not None
            if not playlist_ids:
                return _respond(
                    True,
                    data={
                        "available": True,
                        "logged_in": None,
                        "configured": False,
                        "playlist_count": 0,
                        "yt_dlp_available": ytdlp_ok,
                        "message": "免登录就绪：请填写 YouTube 公开或不列出（Unlisted）播放列表链接或 ID 后保存同步。",
                    },
                )
            engine_note = "yt-dlp + Atom RSS 双引擎" if ytdlp_ok else "Atom RSS 兜底模式（安装 yt-dlp 可提字幕/章节）"
            return _respond(
                True,
                data={
                    "available": True,
                    "logged_in": None,
                    "configured": True,
                    "playlist_count": len(playlist_ids),
                    "yt_dlp_available": ytdlp_ok,
                    "message": f"已配置 {len(playlist_ids)} 个 YouTube 播放列表（{engine_note}）",
                },
            )

        if action == "list_favorites":
            playlist_ids = parse_playlist_inputs(settings, params)
            if not playlist_ids:
                return _respond(
                    False,
                    code="INVALID_ID",
                    message="请先填写至少一个 YouTube 公开或不列出（Unlisted）播放列表链接或 ID，保存后再点击同步。",
                    retryable=False,
                )

            raw_cursor = str(params.get("cursor") or "").strip()
            offset = 0
            if raw_cursor:
                if not raw_cursor.isdigit():
                    return _respond(False, code="INVALID_REQUEST", message="无效的 YouTube 播放列表分页游标。", retryable=False)
                offset = int(raw_cursor)
            raw_limit = params.get("limit") or params.get("count") or DEFAULT_PAGE_LIMIT
            try:
                limit = max(1, min(MAX_PAGE_LIMIT, int(raw_limit)))
            except (TypeError, ValueError):
                limit = DEFAULT_PAGE_LIMIT

            merged: list[dict[str, Any]] = []
            seen_canon: set[str] = set()
            engines_used: list[str] = []
            for idx, pid in enumerate(playlist_ids):
                if idx > 0:
                    _sleep_between_playlists()
                _pl_title, pl_items, engine = _fetch_single_playlist(pid)
                if engine not in engines_used:
                    engines_used.append(engine)
                for entry in pl_items:
                    canon = str(entry.get("canonical_url") or "")
                    if not canon or canon in seen_canon:
                        continue
                    seen_canon.add(canon)
                    merged.append(entry)

            page_items = merged[offset : offset + limit]
            next_offset = offset + len(page_items)
            has_more = next_offset < len(merged)
            return _respond(
                True,
                data={
                    "items": page_items,
                    "has_more": has_more,
                    "next_cursor": str(next_offset) if has_more else None,
                    "ordered_favorites": True,
                    "collected_at_supported": False,
                    "playlists_synced": len(playlist_ids),
                    "engines_used": engines_used,
                },
            )

        if action == "fetch_detail":
            video_id = extract_video_id(params)
            detail = _fetch_video_detail(video_id)
            return _respond(True, data=detail)

        return _respond(False, code="UNKNOWN_ACTION", message=f"Unsupported action: {action}", retryable=False)
    except Exception as exc:
        text = str(exc)
        if ":" in text and text.split(":", 1)[0].isupper():
            code, _, msg = text.partition(":")
            non_retryable = (
                "FAV_UNSUPPORTED",
                "INVALID_ID",
                "INVALID_VIDEO_ID",
                "INVALID_REQUEST",
                "URL_BLOCKED",
                "HOST_BLOCKED",
                "SSRF_BLOCKED",
                "UNAVAILABLE",
                "CLI_MISSING",
            )
            return _respond(False, code=code, message=msg, retryable=(code not in non_retryable))
        return _respond(False, code="CONNECTOR_ERROR", message=text or "YouTube playlist connector failure")


def main() -> int:
    raw = sys.stdin.readline()
    if not raw.strip():
        _emit(_respond(False, code="INVALID_REQUEST", message="Empty stdin request.", retryable=False))
        return 1
    try:
        req = json.loads(raw)
    except Exception as exc:
        _emit(_respond(False, code="CONNECTOR_ERROR", message=str(exc) or "Invalid JSON request."))
        return 0
    resp = handle_request(req)
    _emit(resp)
    if resp.get("ok") is False:
        err_code = str((resp.get("error") or {}).get("code") or "")
        if err_code in ("UNKNOWN_ACTION", "INVALID_REQUEST"):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
