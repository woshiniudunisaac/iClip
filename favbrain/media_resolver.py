"""YouTube media metadata, official subtitle priority, VTT cleaning, and chapter alignment.

Domain: Media Resolution & 256G Anti-Disk-Explosion Protection (YouTube long podcasts & videos)
IO: Invokes optional local `yt-dlp` in strictly `--skip-download` metadata/subtitle mode into a
    short-lived temporary directory (immediate cleanup). Zero cookies, zero video/audio download
    when valid subtitles (>=80 spoken chars) exist, zero paid APIs.
Docs: docs/iclip-mac.md and README.md.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from favbrain.config import MAX_MEDIA_DURATION_SEC, normalize_markdown
from favbrain.security import is_safe_http_url, redact_error

EXTRA_CLI_BIN_DIRS: tuple[str, ...] = ("/opt/homebrew/bin", "/usr/local/bin")

ALLOWED_YOUTUBE_HOSTS: frozenset[str] = frozenset(
    (
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
    )
)

YOUTUBE_SUBTITLE_LANG_PRIORITY: tuple[str, ...] = (
    "zh-Hans",
    "zh-CN",
    "zh-Hant",
    "zh",
    "en-US",
    "en",
)

# Never auto-download YouTube audio when duration >= 30 min (protects 256G local SSD on long podcasts).
YOUTUBE_MAX_AUDIO_FALLBACK_DURATION_SEC = 1800
MIN_VALID_SPOKEN_CHARS = 80

_TIMECODE_LINE_RE = re.compile(
    r"^\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{1,3})"
)
_INLINE_TAG_RE = re.compile(r"<[^>]+>")
_TS_PREFIX_RE = re.compile(r"^(?:[-*•]\s*)?`?\[(?:\d{1,2}:)?\d{2}:\d{2}\]`?\s*")
_NON_WORD_SPACE_RE = re.compile(r"[\s`*_~>|#\[\]()（）【】.,，。!?！？:：;；\"'“”‘’\-—–/\\]+")
_LANG_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
_YOUTUBE_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_SILENT_HALLUCINATIONS = frozenset(
    ("you", "thankyou", "thanksforwatching", "thanks", "字幕", "谢谢观看", "感谢观看", "请订阅", "subtitle")
)


def _format_ts(seconds: float) -> str:
    total = max(0, int(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _find_cli_binary(name: str, *, home: Path | None = None) -> str | None:
    """Locate an executable on PATH or standard Homebrew/local bin directories (GUI bundle safe)."""
    found = shutil.which(name)
    if found:
        return found
    user_home = (home or Path.home()).expanduser()
    for directory in (*EXTRA_CLI_BIN_DIRS, str(user_home / ".local" / "bin")):
        cand = Path(directory) / name
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def _augmented_tool_env(*, home: Path | None = None) -> dict[str, str]:
    env = dict(os.environ)
    user_home = (home or Path.home()).expanduser()
    parts = [*EXTRA_CLI_BIN_DIRS, str(user_home / ".local" / "bin")]
    if env.get("PATH"):
        parts.append(env["PATH"])
    env["PATH"] = os.pathsep.join(parts)
    return env


def is_youtube_url(url: str) -> bool:
    """Return True strictly when url is an HTTP(S) URL targeting an allowlisted YouTube host."""
    raw = str(url or "").strip()
    if not raw or not is_safe_http_url(raw):
        return False
    parts = urlsplit(raw)
    host = (parts.hostname or "").lower().rstrip(".")
    return host in ALLOWED_YOUTUBE_HOSTS


def _spoken_text_len(markdown_text: str) -> int:
    text = normalize_markdown(str(markdown_text or ""))
    if not text.strip():
        return 0
    body_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(">"):
            continue
        if line.upper().startswith(("WEBVTT", "KIND:", "LANGUAGE:", "NOTE")):
            continue
        if "-->" in line or _TIMECODE_LINE_RE.match(line):
            continue
        if line.isdigit():
            continue
        cleaned = _TS_PREFIX_RE.sub("", line).strip()
        if cleaned:
            body_lines.append(cleaned)
    spoken = _NON_WORD_SPACE_RE.sub("", " ".join(body_lines).strip())
    if not spoken or spoken.lower() in _SILENT_HALLUCINATIONS or len(spoken) < 4:
        return 0
    return len(spoken)


def _normalize_upload_date(raw: Any) -> str:
    s = str(raw or "").strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return s[:32]


def select_youtube_subtitle_track(info: dict[str, Any]) -> tuple[str | None, str | None]:
    """Choose best subtitle track: manual `subtitles` first, then `automatic_captions`.

    Language order: zh-Hans, zh-CN, zh-Hant, zh, en-US, en.
    Returns (kind, lang_key) where kind is 'manual' | 'auto' | None.
    """
    if not isinstance(info, dict):
        return None, None

    for kind, field in (("manual", "subtitles"), ("auto", "automatic_captions")):
        tracks = info.get(field)
        if not isinstance(tracks, dict) or not tracks:
            continue
        usable_keys = [
            str(k).strip()
            for k, v in tracks.items()
            if isinstance(k, str)
            and _LANG_CODE_RE.fullmatch(k.strip())
            and isinstance(v, list)
            and len(v) > 0
            and k.strip().lower() != "live_chat"
        ]
        if not usable_keys:
            continue
        lower_map = {k.lower(): k for k in usable_keys}
        for target in YOUTUBE_SUBTITLE_LANG_PRIORITY:
            t_low = target.lower()
            if t_low in lower_map:
                return kind, lower_map[t_low]
            # Accept regional/original variant like zh-Hans-orig or en-orig within the same priority tier.
            prefix = f"{t_low}-"
            for cand_low, orig_key in lower_map.items():
                if cand_low.startswith(prefix):
                    return kind, orig_key
    return None, None


def _clean_cue_line(raw_line: str) -> str:
    no_tags = _INLINE_TAG_RE.sub("", raw_line)
    unescaped = html.unescape(no_tags).replace("\u200b", "").replace("\ufeff", "")
    return re.sub(r"\s+", " ", unescaped).strip()


def parse_vtt_cues(raw_text: str) -> tuple[list[tuple[float, str]], bool]:
    """Parse WebVTT or SRT subtitle text into deduplicated (start_sec, clean_text) cues.

    Strips WEBVTT headers, Kind/Language metadata, NOTE/STYLE/REGION blocks, cue timestamps,
    inline `<00:00:01.000>` / `<c>` / HTML tags, and adjacent rolling-caption duplicates.
    Returns (cues, saw_subtitle_markup).
    """
    text = normalize_markdown(str(raw_text or ""))
    lines = text.splitlines()
    raw_cues: list[tuple[float, list[str]]] = []
    saw_markup = False
    skip_block = False
    current_start: float | None = None
    buf: list[str] = []

    def flush() -> None:
        nonlocal buf
        if current_start is not None and buf:
            cleaned_lines = [_clean_cue_line(ln) for ln in buf]
            cleaned_lines = [ln for ln in cleaned_lines if ln]
            if cleaned_lines:
                raw_cues.append((current_start, cleaned_lines))
        buf = []

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped:
            flush()
            skip_block = False
            continue
        if skip_block:
            continue
        upper = stripped.upper()
        if upper.startswith(("WEBVTT", "KIND:", "LANGUAGE:")):
            saw_markup = True
            continue
        if upper.startswith(("NOTE", "STYLE", "REGION")):
            saw_markup = True
            flush()
            skip_block = True
            continue
        if stripped.isdigit() and not buf:
            continue
        m = _TIMECODE_LINE_RE.match(stripped)
        if m:
            saw_markup = True
            flush()
            h = int(m.group(1) or 0)
            mm = int(m.group(2))
            ss = int(m.group(3))
            ms_str = m.group(4).ljust(3, "0")
            current_start = h * 3600 + mm * 60 + ss + int(ms_str) / 1000.0
            continue
        if current_start is not None:
            buf.append(stripped)
    flush()

    # Deduplicate rolling caption lines while preserving 100% of spoken content.
    emitted: list[tuple[float, str]] = []
    for start_sec, cue_lines in raw_cues:
        for line in cue_lines:
            if not line:
                continue
            if not emitted:
                emitted.append((start_sec, line))
                continue
            prev_ts, prev_line = emitted[-1]
            if line == prev_line or line.lower() == prev_line.lower():
                continue
            # Rolling YouTube auto-captions incrementally extend or echo the previous line within ~10s.
            if abs(start_sec - prev_ts) <= 10.0:
                prev_low = prev_line.lower()
                cur_low = line.lower()
                if cur_low.startswith(prev_low) and len(line) > len(prev_line):
                    emitted[-1] = (prev_ts, line)
                    continue
                if prev_low.startswith(cur_low) and len(line) < len(prev_line):
                    continue
            emitted.append((start_sec, line))

    return emitted, saw_markup


def _normalize_chapters(chapters: Any) -> list[dict[str, Any]]:
    if not isinstance(chapters, list):
        return []
    out: list[dict[str, Any]] = []
    for ch in chapters:
        if not isinstance(ch, dict):
            continue
        raw_start = ch.get("start_time")
        if isinstance(raw_start, bool) or not isinstance(raw_start, (int, float)):
            continue
        start_sec = max(0.0, float(raw_start))
        title = re.sub(r"\s+", " ", str(ch.get("title") or "").strip())[:180]
        if not title:
            continue
        entry: dict[str, Any] = {
            "start_time": start_sec,
            "title": title,
        }
        raw_end = ch.get("end_time")
        if not isinstance(raw_end, bool) and isinstance(raw_end, (int, float)) and float(raw_end) >= start_sec:
            entry["end_time"] = float(raw_end)
        out.append(entry)
    out.sort(key=lambda item: item["start_time"])
    return out


def _group_cues_into_paragraphs(cues: list[tuple[float, str]], *, max_chars: int = 380) -> list[str]:
    """Merge consecutive subtitle cues into readable paragraphs without dropping any words."""
    paragraphs: list[str] = []
    buf: list[str] = []
    buf_chars = 0
    last_ts: float | None = None

    def flush() -> None:
        nonlocal buf, buf_chars
        if buf:
            # Join CJK-heavy lines cleanly without injecting awkward spaces between Chinese characters,
            # while keeping spaces between Latin/ASCII words.
            joined = buf[0]
            for seg in buf[1:]:
                if not seg:
                    continue
                prev_ch = joined[-1]
                next_ch = seg[0]
                if prev_ch.isascii() and next_ch.isascii() and (prev_ch.isalnum() or prev_ch in ",.;:!?") and next_ch.isalnum():
                    joined = f"{joined} {seg}"
                elif prev_ch.isascii() and next_ch.isascii():
                    joined = f"{joined} {seg}"
                else:
                    joined = f"{joined} {seg}" if (prev_ch in ".!?" and next_ch.isascii()) else f"{joined}{seg}"
            paragraphs.append(joined.strip())
        buf = []
        buf_chars = 0

    for ts, text in cues:
        pause_break = last_ts is not None and (ts - last_ts) >= 5.0 and buf_chars >= 120
        size_break = buf_chars >= max_chars and bool(buf) and buf[-1][-1:] in ("。", "！", "？", ".", "!", "?")
        hard_break = buf_chars >= max_chars + 160
        if pause_break or size_break or hard_break:
            flush()
        buf.append(text)
        buf_chars += len(text)
        last_ts = ts
    flush()
    return paragraphs


def format_youtube_transcript_markdown(
    raw_subtitle_text: str,
    *,
    title: str = "",
    chapters: list[dict[str, Any]] | None = None,
) -> str:
    """Format cleaned VTT/SRT subtitles into readable Markdown, aligned with YouTube chapters when present."""
    cues, saw_markup = parse_vtt_cues(raw_subtitle_text)
    header = f"# Transcript: {title}\n\n" if title else "# Transcript\n\n"
    if not cues:
        if saw_markup:
            return ""
        stripped = normalize_markdown(str(raw_subtitle_text or "")).strip()
        return (header + stripped + "\n") if stripped else ""

    norm_chapters = _normalize_chapters(chapters)
    if not norm_chapters:
        body = "\n".join(f"- `[{_format_ts(ts)}]` {txt}" for ts, txt in cues)
        return f"{header}{body}\n"

    # Bucket every cue into its corresponding chapter by start_time (zero words dropped).
    intro_cues: list[tuple[float, str]] = []
    chapter_buckets: list[list[tuple[float, str]]] = [[] for _ in norm_chapters]
    ch_idx = 0
    num_ch = len(norm_chapters)
    first_ch_start = norm_chapters[0]["start_time"]

    for ts, txt in cues:
        if ts < first_ch_start and first_ch_start > 1.0:
            intro_cues.append((ts, txt))
            continue
        while ch_idx + 1 < num_ch and ts >= norm_chapters[ch_idx + 1]["start_time"]:
            ch_idx += 1
        chapter_buckets[ch_idx].append((ts, txt))

    sections: list[str] = []
    if intro_cues:
        intro_paras = _group_cues_into_paragraphs(intro_cues)
        if intro_paras:
            sections.append("## [00:00] 开场\n\n" + "\n\n".join(intro_paras))

    for ch, bucket in zip(norm_chapters, chapter_buckets):
        ts_label = _format_ts(ch["start_time"])
        heading = f"## [{ts_label}] {ch['title']}"
        paras = _group_cues_into_paragraphs(bucket)
        if paras:
            sections.append(f"{heading}\n\n" + "\n\n".join(paras))
        else:
            sections.append(heading)

    return header + "\n\n".join(sections).strip() + "\n"


def fetch_youtube_metadata(
    url: str,
    *,
    home: Path | None = None,
    timeout: int = 45,
) -> dict[str, Any]:
    """Fetch complete YouTube video metadata (chapters, subtitles, duration) with --skip-download."""
    if not is_youtube_url(url):
        raise ValueError("URL must target an allowed YouTube domain")
    ytdlp = _find_cli_binary("yt-dlp", home=home)
    if not ytdlp:
        raise FileNotFoundError("yt-dlp not installed")
    cmd = [
        ytdlp,
        "--no-playlist",
        "--skip-download",
        "--dump-json",
        "--no-warnings",
        "--",
        url,
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=_augmented_tool_env(home=home),
        shell=False,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(redact_error(proc.stderr or proc.stdout or "yt-dlp metadata fetch failed")[:240])
    raw_out = (proc.stdout or "").strip()
    if not raw_out:
        raise RuntimeError("yt-dlp returned empty metadata JSON")
    # --dump-json outputs one JSON object per line; take the first valid object.
    first_line = next((ln.strip() for ln in raw_out.splitlines() if ln.strip().startswith("{")), raw_out)
    parsed = json.loads(first_line)
    if not isinstance(parsed, dict):
        raise RuntimeError("yt-dlp metadata payload is not a JSON object")
    return parsed


def download_youtube_subtitle_text(
    url: str,
    *,
    kind: str,
    lang: str,
    home: Path | None = None,
    timeout: int = 45,
) -> str:
    """Download ONLY the selected subtitle file into a temp directory and clean up immediately."""
    if not is_youtube_url(url):
        raise ValueError("URL must target an allowed YouTube domain")
    if kind not in ("manual", "auto"):
        raise ValueError(f"Unsupported subtitle kind: {kind!r}")
    clean_lang = str(lang or "").strip()
    if not _LANG_CODE_RE.fullmatch(clean_lang):
        raise ValueError(f"Invalid subtitle language code: {lang!r}")
    ytdlp = _find_cli_binary("yt-dlp", home=home)
    if not ytdlp:
        raise FileNotFoundError("yt-dlp not installed")

    with tempfile.TemporaryDirectory(prefix="iclip_yt_sub_", ignore_cleanup_errors=True) as tmp:
        out_tmpl = str(Path(tmp) / "sub.%(ext)s")
        sub_flags = (
            ["--write-subs", "--no-write-auto-subs"]
            if kind == "manual"
            else ["--no-write-subs", "--write-auto-subs"]
        )
        cmd = [
            ytdlp,
            "--no-playlist",
            "--skip-download",
            *sub_flags,
            "--sub-langs",
            clean_lang,
            "--sub-format",
            "vtt/srt/best",
            "--no-warnings",
            "-o",
            out_tmpl,
            "--",
            url,
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_augmented_tool_env(home=home),
            shell=False,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(redact_error(proc.stderr or proc.stdout or "yt-dlp subtitle fetch failed")[:240])
        for sub_file in sorted(Path(tmp).glob("*.vtt")) + sorted(Path(tmp).glob("*.srt")):
            try:
                content = sub_file.read_text(encoding="utf-8", errors="replace")
                if content.strip():
                    return content
            except OSError:
                continue
    return ""


def extract_youtube_subtitles_and_metadata(
    url: str,
    *,
    home: Path | None = None,
    timeout: int = 45,
) -> dict[str, Any]:
    """Extract YouTube metadata + official/auto subtitles + chapters with hard anti-disk-explosion guards.

    - Strictly metadata + subtitle download only (`--skip-download`).
    - Priority: manual `subtitles` (`zh-Hans`, `zh-CN`, `zh-Hant`, `zh`, `en-US`, `en`) > `automatic_captions`.
    - When valid subtitles (>=80 spoken chars) are extracted, `audio_url` and `video_url` are ALWAYS empty
      so callers never download YouTube media or invoke Whisper.
    - Even when no subtitles exist, `video_url` stays empty (never download full YouTube video for keyframes)
      and `audio_url` is omitted for long videos (>=30 min) to protect 256G disks.
    """
    if not is_youtube_url(url):
        return {
            "ok": False,
            "available": False,
            "platform": "youtube",
            "audio_url": "",
            "video_url": "",
            "subtitle_text": "",
            "transcript_md": "",
            "has_valid_subtitles": False,
            "duration_sec": 0,
            "chapters": [],
            "method": "invalid_url",
            "error": "Invalid or non-YouTube URL",
        }

    if not _find_cli_binary("yt-dlp", home=home):
        return {
            "ok": False,
            "available": False,
            "platform": "youtube",
            "audio_url": "",
            "video_url": "",
            "subtitle_text": "",
            "transcript_md": "",
            "has_valid_subtitles": False,
            "duration_sec": 0,
            "chapters": [],
            "method": "ytdlp_missing",
            "error": "yt-dlp not installed",
        }

    try:
        info = fetch_youtube_metadata(url, home=home, timeout=timeout)
    except Exception as exc:
        return {
            "ok": False,
            "available": True,
            "platform": "youtube",
            "audio_url": "",
            "video_url": "",
            "subtitle_text": "",
            "transcript_md": "",
            "has_valid_subtitles": False,
            "duration_sec": 0,
            "chapters": [],
            "method": "ytdlp_error",
            "error": redact_error(exc)[:240],
        }

    vid_id = str(info.get("id") or "").strip()
    title = str(info.get("title") or "").strip()
    author = str(info.get("channel") or info.get("uploader") or "").strip()
    description = str(info.get("description") or "").strip()
    duration_raw = info.get("duration")
    duration_sec = int(duration_raw) if isinstance(duration_raw, (int, float)) and duration_raw > 0 else 0
    published_at = _normalize_upload_date(info.get("upload_date"))
    chapters = _normalize_chapters(info.get("chapters"))
    cover_url = (
        f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"
        if _YOUTUBE_VIDEO_ID_RE.fullmatch(vid_id)
        else (str(info.get("thumbnail") or "").strip() if is_safe_http_url(str(info.get("thumbnail") or "").strip()) else "")
    )
    canonical_url = f"https://www.youtube.com/watch?v={vid_id}" if _YOUTUBE_VIDEO_ID_RE.fullmatch(vid_id) else url

    sub_kind, sub_lang = select_youtube_subtitle_track(info)
    raw_sub_text = ""
    transcript_md = ""
    has_valid_subs = False
    sub_err = ""

    # Try manual track first; if manual track yields <80 spoken chars, fall back to automatic_captions if present.
    candidates: list[tuple[str, str]] = []
    if sub_kind and sub_lang:
        candidates.append((sub_kind, sub_lang))
        if sub_kind == "manual":
            auto_only = {"automatic_captions": info.get("automatic_captions")}
            ak, al = select_youtube_subtitle_track(auto_only)
            if ak and al:
                candidates.append((ak, al))

    chosen_kind = ""
    chosen_lang = ""
    for cand_kind, cand_lang in candidates:
        try:
            fetched_sub = download_youtube_subtitle_text(
                canonical_url,
                kind=cand_kind,
                lang=cand_lang,
                home=home,
                timeout=timeout,
            )
        except Exception as exc:
            sub_err = redact_error(exc)[:200]
            continue
        if not fetched_sub.strip():
            continue
        formatted = format_youtube_transcript_markdown(fetched_sub, title=title, chapters=chapters)
        if _spoken_text_len(formatted) >= MIN_VALID_SPOKEN_CHARS:
            raw_sub_text = fetched_sub
            transcript_md = formatted
            has_valid_subs = True
            chosen_kind = cand_kind
            chosen_lang = cand_lang
            break

    # Anti-disk-explosion hard rule:
    # 1) Valid official/auto subtitles (>=80 chars) -> NEVER expose audio_url or video_url (0 MB media downloaded, 0 Whisper).
    # 2) Never expose video_url on YouTube so keyframes never download full YouTube videos.
    # 3) For long YouTube videos (>=30 min) with no subtitles, omit audio_url to prevent huge audio downloads.
    audio_url = ""
    if not has_valid_subs and 0 < duration_sec < min(YOUTUBE_MAX_AUDIO_FALLBACK_DURATION_SEC, MAX_MEDIA_DURATION_SEC):
        formats = info.get("formats") or []
        if isinstance(formats, list):
            for fmt in reversed(formats):
                if not isinstance(fmt, dict):
                    continue
                furl = str(fmt.get("url") or "").strip()
                if not is_safe_http_url(furl):
                    continue
                if fmt.get("acodec") not in (None, "none") and fmt.get("vcodec") in (None, "none"):
                    audio_url = furl
                    break

    method = (
        f"youtube_subtitles_{chosen_kind}"
        if has_valid_subs
        else ("youtube_audio_stream" if audio_url else "youtube_metadata_only")
    )
    ok = bool(has_valid_subs or audio_url or title)
    err_msg = ""
    if not has_valid_subs and not audio_url:
        if duration_sec >= YOUTUBE_MAX_AUDIO_FALLBACK_DURATION_SEC:
            err_msg = "该 YouTube 长视频无可用官方/自动字幕；为保护本地磁盘空间已跳过整片音视频下载，仅保留标题、简介与章节元数据。"
        else:
            err_msg = sub_err or "该 YouTube 视频暂无可用官方/自动字幕。"

    return {
        "ok": ok,
        "available": True,
        "platform": "youtube",
        "video_id": vid_id,
        "url": canonical_url,
        "canonical_url": canonical_url,
        "title": title,
        "author": author,
        "summary": description[:1000],
        "description": description[:4000],
        "raw_text": description[:4000],
        "cover_url": cover_url,
        "published_at": published_at,
        "duration_sec": duration_sec,
        "chapters": chapters,
        "chapter_count": len(chapters),
        "subtitle_kind": chosen_kind,
        "subtitle_lang": chosen_lang,
        "subtitle_text": raw_sub_text,
        "transcript_md": transcript_md,
        "has_valid_subtitles": has_valid_subs,
        "audio_url": audio_url,
        "video_url": "",
        "headers": {},
        "method": method,
        "error": err_msg,
    }
