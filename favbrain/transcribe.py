"""Local zero-token transcription: subtitle-first + external mlx_whisper CLI & chunked Whisper pipeline.

Domain: Audio/Video Transcription
IO: Downloads media into a short-lived temp directory, runs local ffmpeg/whisper/yt-dlp tools,
    writes atomic .md.gz transcripts, updates honest source_meta transcript_status, and guarantees
    0 MB temp media residue.
Docs: README.md.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from favbrain.config import (
    AUDIO_CHUNK_SECONDS,
    MAX_MEDIA_DOWNLOAD_BYTES,
    MAX_MEDIA_DURATION_SEC,
    normalize_markdown,
    setting,
)
from favbrain.media_resolver import (
    extract_youtube_subtitles_and_metadata,
    format_youtube_transcript_markdown,
)
from favbrain.security import is_safe_http_url, open_public_url, redact_error
from favbrain.storage import StaleClaimError, Storage

TIMECODE_RE = re.compile(
    r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,]\d{3}\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,]\d{3}"
)
HTML_TAG_RE = re.compile(r"<[^>]+>")
DIGITS_ID_RE = re.compile(r"(\d{10,24})")
DEFAULT_MLX_WHISPER_MODEL = "mlx-community/whisper-small-mlx"
VIDEO_PLATFORMS = frozenset(("douyin", "bilibili", "youtube", "x"))
MIN_VALID_TRANSCRIPT_CHARS = 80
MAX_KEYFRAMES_GRID_BYTES = 350 * 1024
KEYFRAMES_CELL_WIDTH = 420
KEYFRAMES_SINGLE_COUNT = 6
KEYFRAMES_SINGLE_WIDTH = 720
_SAFE_KEYFRAME_BASENAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.(?:jpg|jpeg|png|webp)$", re.IGNORECASE)
_TS_PREFIX_RE = re.compile(r"^(?:[-*•]\s*)?`?\[(?:\d{1,2}:)?\d{2}:\d{2}\]`?\s*")
_NON_WORD_SPACE_RE = re.compile(r"[\s`*_~>|#\[\]()（）【】.,，。!?！？:：;；\"'“”‘’\-—–/\\]+")
EXTRA_CLI_BIN_DIRS: tuple[str, ...] = ("/opt/homebrew/bin", "/usr/local/bin")
PLACEHOLDER_HOSTS = frozenset(("example.com", "example.org", "example.net", "test.invalid", "localhost", "127.0.0.1"))
DEFAULT_MEDIA_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def format_timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def parse_subtitles_to_markdown(
    raw_text: str,
    title: str = "",
    *,
    chapters: list[dict[str, Any]] | None = None,
) -> str:
    """Convert SRT or WebVTT subtitles into clean timestamped Markdown paragraphs.

    Delegates to `format_youtube_transcript_markdown` for VTT/SRT tag cleaning, rolling-caption
    deduplication, and optional chapter alignment (`## [MM:SS] Title`).
    When input is recognized as VTT/SRT subtitle markup (WEBVTT header or timecode lines) but yields
    zero spoken cues, returns empty string instead of falling back to raw timecodes.
    """
    return format_youtube_transcript_markdown(raw_text, title=title, chapters=chapters)


def _is_executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def _find_cli_binary(name: str, *, home: Path | None = None) -> str | None:
    """Locate a CLI executable on PATH or standard macOS/Linux user bin directories.

    GUI app bundles launched from Finder often have a minimal PATH that omits Homebrew and ~/.local/bin.
    """
    which_bin = shutil.which(name)
    if which_bin:
        return which_bin
    user_home = (home or Path.home()).expanduser()
    search_dirs = [*EXTRA_CLI_BIN_DIRS, str(user_home / ".local" / "bin")]
    for directory in search_dirs:
        cand = Path(directory) / name
        if _is_executable(cand):
            return str(cand)
    return None


def _augmented_tool_env(*, home: Path | None = None) -> dict[str, str]:
    env = dict(os.environ)
    user_home = (home or Path.home()).expanduser()
    path_parts = [*EXTRA_CLI_BIN_DIRS, str(user_home / ".local" / "bin")]
    if env.get("PATH"):
        path_parts.append(env["PATH"])
    env["PATH"] = os.pathsep.join(path_parts)
    return env


def find_local_mlx_whisper_bin_with_source(*, home: Path | None = None) -> tuple[Path | None, str]:
    """Locate an external `mlx_whisper` CLI executable (works even inside frozen app bundles).

    Order:
    1) ICLIP_MLX_WHISPER_BIN / MLX_WHISPER_BIN env vars
    2) PATH lookup (`shutil.which("mlx_whisper")`)
    3) Generic user locations (`~/.local/bin/mlx_whisper`, `~/.local/share/*/tools/mlx-whisper-venv/bin/mlx_whisper`,
       `~/.local/share/mlx-whisper-venv/bin/mlx_whisper`)
    4) Standard Homebrew / `/usr/local/bin` fallback when `home` is not isolated
    """
    for env_key in ("ICLIP_MLX_WHISPER_BIN", "MLX_WHISPER_BIN"):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            cand = Path(raw).expanduser()
            if _is_executable(cand):
                return cand, f"env:{env_key}"

    which_bin = shutil.which("mlx_whisper")
    if which_bin:
        cand = Path(which_bin)
        if _is_executable(cand):
            return cand, "path"

    user_home = (home or Path.home()).expanduser()
    local_bin = user_home / ".local" / "bin" / "mlx_whisper"
    if _is_executable(local_bin):
        return local_bin, "local_bin"

    share_dir = user_home / ".local" / "share"
    if share_dir.is_dir():
        try:
            for cand in sorted(share_dir.glob("*/tools/mlx-whisper-venv/bin/mlx_whisper")):
                if _is_executable(cand):
                    return cand, "local_share_venv"
        except OSError:
            pass
        direct_venv = share_dir / "mlx-whisper-venv" / "bin" / "mlx_whisper"
        if _is_executable(direct_venv):
            return direct_venv, "local_share_venv"

    if home is None:
        for directory in EXTRA_CLI_BIN_DIRS:
            cand = Path(directory) / "mlx_whisper"
            if _is_executable(cand):
                return cand, "system_bin"

    return None, "missing"


def find_local_mlx_whisper_bin(*, home: Path | None = None) -> Path | None:
    """Return path to an executable local `mlx_whisper` CLI, or None."""
    bin_path, _source = find_local_mlx_whisper_bin_with_source(home=home)
    return bin_path


def find_douyin_dtk_python(*, home: Path | None = None) -> Path | None:
    """Locate an optional local `douyin-dtk-mcp` virtualenv Python interpreter (zero hardcoded usernames)."""
    env_py = os.environ.get("DOUYIN_DTK_PYTHON", "").strip()
    if env_py:
        cand = Path(env_py).expanduser()
        if _is_executable(cand):
            return cand
    user_home = (home or Path.home()).expanduser()
    rel_paths = (
        (".venv", "Scripts", "python.exe"),
        (".venv", "bin", "python"),
    ) if os.name == "nt" else (
        (".venv", "bin", "python"),
    )
    for parts in rel_paths:
        cand = user_home / ".local" / "share" / "douyin-dtk-mcp" / Path(*parts)
        if _is_executable(cand):
            return cand
    return None


def detect_local_asr_backend(*, home: Path | None = None) -> str | None:
    """Detect available local ASR engine in priority order (frozen-bundle safe)."""
    if find_local_mlx_whisper_bin(home=home) is not None:
        return "mlx_whisper_cli"
    if importlib.util.find_spec("mlx_whisper") is not None:
        return "mlx_whisper"
    if importlib.util.find_spec("faster_whisper") is not None:
        return "faster_whisper"
    if _find_cli_binary("whisper", home=home):
        return "whisper_cli"
    return None


def _resolve_mlx_whisper_model() -> str:
    for env_key in ("ICLIP_WHISPER_MODEL", "MLX_WHISPER_MODEL"):
        val = os.environ.get(env_key, "").strip()
        if val:
            if "/" in val:
                return val
            return f"mlx-community/whisper-{val.lower()}-mlx"
    name = setting("WHISPER_MODEL").lower() or "small"
    if name in {"tiny", "base", "small", "medium"}:
        return f"mlx-community/whisper-{name}-mlx"
    return DEFAULT_MLX_WHISPER_MODEL


def _has_hf_cached_model(model_id: str, *, home: Path | None = None) -> bool:
    """Return True if a HuggingFace Hub snapshot for `model_id` already exists locally."""
    if not model_id or "/" not in model_id:
        return False
    user_home = (home or Path.home()).expanduser()
    cache_dir_env = os.environ.get("HF_HUB_CACHE", "").strip()
    if cache_dir_env:
        hub_root = Path(cache_dir_env).expanduser()
    else:
        hf_home = os.environ.get("HF_HOME", "").strip()
        hub_root = (Path(hf_home).expanduser() / "hub") if hf_home else (user_home / ".cache" / "huggingface" / "hub")
    snap_dir = hub_root / f"models--{model_id.replace('/', '--')}" / "snapshots"
    if not snap_dir.is_dir():
        return False
    try:
        return any(child.is_dir() and any(child.iterdir()) for child in snap_dir.iterdir())
    except OSError:
        return False


def _build_asr_env(model_id: str, *, home: Path | None = None) -> dict[str, str]:
    env = _augmented_tool_env(home=home)
    if _has_hf_cached_model(model_id, home=home):
        env.setdefault("HF_HUB_OFFLINE", "1")
        env.setdefault("TRANSFORMERS_OFFLINE", "1")
    return env


def _stream_download_media(
    url: str,
    dest: Path,
    *,
    max_bytes: int = MAX_MEDIA_DOWNLOAD_BYTES,
    headers: dict[str, str] | None = None,
) -> int:
    """SSRF-checked streaming download with strict byte cap."""
    total = 0
    with open_public_url(url, timeout=60.0, headers=headers) as resp:
        with dest.open("wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"Media download exceeded {max_bytes} byte safety cap")
                out.write(chunk)
    return total


def _probe_duration_sec(media_path: Path, *, home: Path | None = None) -> float | None:
    ffprobe = _find_cli_binary("ffprobe", home=home)
    if not ffprobe:
        return None
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        env=_augmented_tool_env(home=home),
        check=False,
    )
    if proc.returncode != 0:
        return None
    try:
        return float(proc.stdout.strip())
    except ValueError:
        return None


def _probe_has_video_stream(media_path: Path, *, home: Path | None = None) -> bool | None:
    """Return True if media_path contains a video stream, False if audio-only, None if ffprobe unavailable."""
    ffprobe = _find_cli_binary("ffprobe", home=home)
    if not ffprobe:
        return None
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        env=_augmented_tool_env(home=home),
        check=False,
    )
    if proc.returncode != 0:
        return False
    return "video" in (proc.stdout or "").strip().lower()


def resolve_keyframes_grid_path(
    storage_or_archive_dir: Storage | Path,
    rel_path: str,
) -> Path | None:
    """Safely resolve `<archive_dir>/keyframes/<basename>` if valid, non-symlink, and non-empty."""
    clean = str(rel_path or "").strip()
    if not clean or "/" in clean or "\\" in clean or ".." in clean:
        return None
    if not _SAFE_KEYFRAME_BASENAME_RE.fullmatch(clean):
        return None
    archive_dir = (
        storage_or_archive_dir.config.data_dir / "archive"
        if isinstance(storage_or_archive_dir, Storage)
        else Path(storage_or_archive_dir)
    )
    if archive_dir.is_symlink():
        return None
    kf_dir = archive_dir / "keyframes"
    if kf_dir.is_symlink() or not kf_dir.is_dir():
        return None
    target = kf_dir / clean
    if target.is_symlink() or not target.is_file():
        return None
    try:
        if target.stat().st_size <= 0:
            return None
        resolved_dir = kf_dir.resolve()
        resolved_target = target.resolve()
        resolved_target.relative_to(resolved_dir)
        return resolved_target
    except (OSError, ValueError):
        return None


def get_item_keyframes_grid_path(item: dict[str, Any], storage: Storage) -> Path | None:
    """Return the validated local keyframes grid image Path for an item, or None."""
    meta = parse_item_source_meta(item)
    rel = str(meta.get("keyframes_grid") or "").strip()
    if not rel:
        return None
    return resolve_keyframes_grid_path(storage, rel)


def _is_valid_jpeg_file(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        size = path.stat().st_size
        if size < 512:
            return False
        with path.open("rb") as fh:
            return fh.read(3) == b"\xff\xd8\xff"
    except OSError:
        return False


def _enforce_grid_size_cap(
    ffmpeg_bin: str,
    src_jpg: Path,
    tmp_dir: Path,
    *,
    env: dict[str, str],
    max_bytes: int = MAX_KEYFRAMES_GRID_BYTES,
) -> Path:
    """Re-encode or gently scale down a contact sheet JPEG if it exceeds `max_bytes`."""
    if not src_jpg.is_file() or src_jpg.stat().st_size <= max_bytes:
        return src_jpg
    attempts: tuple[tuple[str, ...], ...] = (
        ("-q:v", "7"),
        ("-q:v", "10"),
        ("-vf", "scale=trunc(iw*0.8/2)*2:-2", "-q:v", "8"),
        ("-vf", "scale=trunc(iw*0.65/2)*2:-2", "-q:v", "10"),
        ("-vf", "scale=trunc(iw*0.5/2)*2:-2", "-q:v", "12"),
    )
    current = src_jpg
    for idx, extra_args in enumerate(attempts):
        out_cand = tmp_dir / f"reencode_{idx}.jpg"
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-y",
                "-i",
                str(src_jpg),
                *extra_args,
                "-frames:v",
                "1",
                str(out_cand),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            env=env,
            check=False,
        )
        if proc.returncode == 0 and _is_valid_jpeg_file(out_cand):
            current = out_cand
            if out_cand.stat().st_size <= max_bytes:
                return out_cand
    return current


def extract_video_keyframes_grid(
    media_path: Path,
    archive_dir: Path,
    item_id: int,
    *,
    home: Path | None = None,
) -> dict[str, Any]:
    """Extract 6-9 evenly spaced frames into a 2x3 or 3x3 JPEG contact sheet (<= 350 KB).

    Writes atomically to `<archive_dir>/keyframes/<item_id>_grid.jpg`. Uses `_find_cli_binary`
    for ffmpeg/ffprobe discovery so macOS GUI bundles find Homebrew and ~/.local/bin tools.
    """
    src = Path(media_path)
    if not src.is_file():
        return {"ok": False, "rel_path": "", "abs_path": "", "frame_count": 0, "error": "media file not found"}
    try:
        if src.stat().st_size <= 0:
            return {"ok": False, "rel_path": "", "abs_path": "", "frame_count": 0, "error": "media file is empty"}
    except OSError as exc:
        return {"ok": False, "rel_path": "", "abs_path": "", "frame_count": 0, "error": redact_error(exc)[:200]}

    ffmpeg = _find_cli_binary("ffmpeg", home=home)
    if not ffmpeg:
        return {"ok": False, "rel_path": "", "abs_path": "", "frame_count": 0, "error": "ffmpeg not found"}

    has_video = _probe_has_video_stream(src, home=home)
    if has_video is False:
        return {"ok": False, "rel_path": "", "abs_path": "", "frame_count": 0, "error": "no video stream"}

    arch = Path(archive_dir)
    if arch.is_symlink():
        return {"ok": False, "rel_path": "", "abs_path": "", "frame_count": 0, "error": "archive_dir cannot be a symlink"}
    kf_dir = arch / "keyframes"
    if kf_dir.is_symlink():
        return {"ok": False, "rel_path": "", "abs_path": "", "frame_count": 0, "error": "keyframes dir cannot be a symlink"}
    kf_dir.mkdir(parents=True, exist_ok=True)

    rel_name = f"{int(item_id)}_grid.jpg"
    target_path = kf_dir / rel_name
    if target_path.is_symlink():
        return {"ok": False, "rel_path": "", "abs_path": "", "frame_count": 0, "error": "target grid cannot be a symlink"}

    dur = _probe_duration_sec(src, home=home)
    if dur is not None and 0 < dur <= 12.0:
        n_frames = 6
        tile_layout = "2x3"
    else:
        n_frames = 9
        tile_layout = "3x3"
    eff_dur = float(dur) if (dur is not None and dur > 0) else 15.0
    env = _augmented_tool_env(home=home)

    def _run_seek_stitch(work_dir: Path) -> tuple[Path | None, int]:
        frames_dir = work_dir / "frames"
        frames_dir.mkdir(exist_ok=True)
        step = max(eff_dur, 0.6) / n_frames
        extracted = 0
        for fi in range(n_frames):
            ts_sec = max(0.05, min(max(eff_dur - 0.05, 0.05), (fi + 0.5) * step))
            f_out = frames_dir / f"frame_{fi:02d}.jpg"
            proc = subprocess.run(
                [
                    ffmpeg,
                    "-nostdin",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-y",
                    "-ss",
                    f"{ts_sec:.3f}",
                    "-i",
                    str(src),
                    "-frames:v",
                    "1",
                    "-vf",
                    f"scale={KEYFRAMES_CELL_WIDTH}:-2",
                    "-q:v",
                    "4",
                    str(f_out),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                env=env,
                check=False,
            )
            if proc.returncode == 0 and _is_valid_jpeg_file(f_out):
                extracted += 1
        if extracted < 1:
            return None, 0
        grid_out = work_dir / "seek_grid.jpg"
        proc_tile = subprocess.run(
            [
                ffmpeg,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-y",
                "-pattern_type",
                "glob",
                "-i",
                str(frames_dir / "frame_*.jpg"),
                "-vf",
                f"tile={tile_layout}",
                "-frames:v",
                "1",
                "-q:v",
                "4",
                str(grid_out),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            env=env,
            check=False,
        )
        if proc_tile.returncode == 0 and _is_valid_jpeg_file(grid_out):
            return grid_out, extracted
        return None, 0

    with tempfile.TemporaryDirectory(prefix="iclip_kf_grid_", ignore_cleanup_errors=True) as tmp:
        tmp_dir = Path(tmp)
        grid_file: Path | None = None
        actual_frames = n_frames

        if eff_dur > 90.0:
            grid_file, actual_frames = _run_seek_stitch(tmp_dir)
        else:
            fps_expr = f"{n_frames}/{max(eff_dur, 0.5):.3f}"
            cand = tmp_dir / "fps_grid.jpg"
            proc = subprocess.run(
                [
                    ffmpeg,
                    "-nostdin",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-y",
                    "-i",
                    str(src),
                    "-vf",
                    f"fps={fps_expr},scale={KEYFRAMES_CELL_WIDTH}:-2,tile={tile_layout}",
                    "-frames:v",
                    "1",
                    "-q:v",
                    "4",
                    str(cand),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                env=env,
                check=False,
            )
            if proc.returncode == 0 and _is_valid_jpeg_file(cand):
                grid_file = cand
            else:
                grid_file, actual_frames = _run_seek_stitch(tmp_dir)

        if grid_file is None or not _is_valid_jpeg_file(grid_file):
            return {
                "ok": False,
                "rel_path": "",
                "abs_path": "",
                "frame_count": 0,
                "error": "ffmpeg failed to render keyframes grid",
            }

        final_src = _enforce_grid_size_cap(ffmpeg, grid_file, tmp_dir, env=env)
        if not _is_valid_jpeg_file(final_src):
            return {
                "ok": False,
                "rel_path": "",
                "abs_path": "",
                "frame_count": 0,
                "error": "invalid keyframes JPEG after size cap",
            }

        # Extract & atomically save 6 individual inline keyframes under archive/keyframes/<item_id>/frame_01.jpg..frame_06.jpg
        keyframes_frames: list[dict[str, Any]] = []
        item_kf_dir = kf_dir / str(int(item_id))
        if not item_kf_dir.is_symlink():
            item_kf_dir.mkdir(parents=True, exist_ok=True)
            single_step = max(eff_dur, 0.6) / KEYFRAMES_SINGLE_COUNT
            for fi in range(KEYFRAMES_SINGLE_COUNT):
                ts_sec = max(0.05, min(max(eff_dur - 0.05, 0.05), (fi + 0.5) * single_step))
                tmp_single = tmp_dir / f"inline_{fi + 1:02d}.jpg"
                proc_s = subprocess.run(
                    [
                        ffmpeg,
                        "-nostdin",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-protocol_whitelist",
                        "file,pipe",
                        "-y",
                        "-ss",
                        f"{ts_sec:.3f}",
                        "-i",
                        str(src),
                        "-frames:v",
                        "1",
                        "-vf",
                        f"scale={KEYFRAMES_SINGLE_WIDTH}:-2",
                        "-q:v",
                        "4",
                        str(tmp_single),
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=20,
                    env=env,
                    check=False,
                )
                if proc_s.returncode == 0 and _is_valid_jpeg_file(tmp_single):
                    frame_idx = fi + 1
                    frame_name = f"frame_{frame_idx:02d}.jpg"
                    frame_target = item_kf_dir / frame_name
                    if frame_target.is_symlink():
                        continue
                    s_fd, s_staged = tempfile.mkstemp(
                        prefix=f".frame_{frame_idx:02d}_",
                        suffix=".tmp",
                        dir=str(item_kf_dir),
                    )
                    s_staged_path = Path(s_staged)
                    try:
                        os.close(s_fd)
                        shutil.copyfile(tmp_single, s_staged_path)
                        os.replace(s_staged_path, frame_target)
                        keyframes_frames.append(
                            {
                                "index": frame_idx,
                                "ts": format_timestamp(ts_sec),
                                "rel_path": f"{int(item_id)}/{frame_name}",
                            }
                        )
                    except OSError:
                        s_staged_path.unlink(missing_ok=True)

        # Atomic move into archive/keyframes/<item_id>_grid.jpg
        fd, staged_name = tempfile.mkstemp(prefix=f".{int(item_id)}_grid_", suffix=".tmp", dir=str(kf_dir))
        staged_path = Path(staged_name)
        try:
            os.close(fd)
            shutil.copyfile(final_src, staged_path)
            os.replace(staged_path, target_path)
        except Exception as exc:
            staged_path.unlink(missing_ok=True)
            return {
                "ok": False,
                "rel_path": "",
                "abs_path": "",
                "frame_count": 0,
                "keyframes_frames": [],
                "error": redact_error(exc)[:200],
            }

    final_size = target_path.stat().st_size
    return {
        "ok": True,
        "rel_path": rel_name,
        "abs_path": str(target_path.resolve()),
        "frame_count": int(actual_frames),
        "grid": tile_layout,
        "bytes": int(final_size),
        "keyframes_frames": keyframes_frames,
    }


def _split_to_wav_chunks(media_path: Path, chunks_dir: Path, chunk_sec: int = AUDIO_CHUNK_SECONDS) -> list[Path]:
    """Convert media to 16kHz mono WAV and segment into fixed chunks using safe ffmpeg flags."""
    ffmpeg = _find_cli_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(
            "ffmpeg is required for local audio chunking; install ffmpeg "
            "(Windows: 'winget install Gyan.FFmpeg', macOS: 'brew install ffmpeg') and retry."
        )
    pattern = str(chunks_dir / "chunk_%04d.wav")
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "segment",
        "-segment_time",
        str(chunk_sec),
        "-c:a",
        "pcm_s16le",
        pattern,
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
        env=_augmented_tool_env(),
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg conversion failed: {proc.stderr.strip()[:300]}")
    return sorted(chunks_dir.glob("chunk_*.wav"))


def _whisper_model_name() -> str:
    name = setting("WHISPER_MODEL").lower() or "small"
    if name not in {"tiny", "base", "small", "medium"}:
        raise ValueError("CLIPBRAIN_WHISPER_MODEL / FAVBRAIN_WHISPER_MODEL must be tiny, base, small or medium")
    return name


def _format_whisper_json_lines(payload: dict[str, Any], offset_sec: float = 0.0) -> list[str]:
    """Convert mlx_whisper JSON output into timestamped Markdown bullet lines."""
    lines: list[str] = []
    segs = payload.get("segments")
    if isinstance(segs, list) and segs:
        for seg in segs:
            if not isinstance(seg, dict):
                continue
            txt = str(seg.get("text") or "").strip()
            if not txt:
                continue
            ts = format_timestamp(offset_sec + float(seg.get("start") or 0.0))
            lines.append(f"- `[{ts}]` {txt}")
        return lines
    full_text = str(payload.get("text") or "").strip()
    if full_text:
        lines.append(f"- `[{format_timestamp(offset_sec)}]` {full_text}")
    return lines


def _extract_single_wav(media_path: Path, wav_path: Path, *, timeout: int = 180) -> Path:
    ffmpeg = _find_cli_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(
            "ffmpeg is required for local audio extraction; install ffmpeg (macOS: 'brew install ffmpeg') and retry."
        )
    env = _augmented_tool_env()
    proc = subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-y",
            "-i",
            str(media_path),
            "-vn",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "16000",
            "-ac",
            "1",
            str(wav_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
        check=False,
    )
    if proc.returncode != 0 or not wav_path.is_file():
        raise RuntimeError(f"ffmpeg audio extraction failed: {proc.stderr.strip()[:240]}")
    return wav_path


def transcribe_audio_with_mlx_cli(
    media_path: Path,
    *,
    title: str = "",
    model: str = "",
    language: str | None = "zh",
    mlx_bin: Path | None = None,
    offset_sec: float = 0.0,
    timeout: int = 360,
    home: Path | None = None,
) -> dict[str, Any]:
    """Transcribe a local audio/video file using external `mlx_whisper` CLI (zero LLM tokens).

    Extracts 16kHz mono WAV via ffmpeg if input isn't already a WAV, writes JSON into a temporary
    directory, returns timestamped Markdown lines and plain text, and guarantees temp cleanup.
    """
    bin_path = mlx_bin or find_local_mlx_whisper_bin(home=home)
    if bin_path is None or not _is_executable(bin_path):
        raise RuntimeError("No executable local mlx_whisper CLI found.")
    model_id = (model or "").strip() or _resolve_mlx_whisper_model()
    asr_env = _build_asr_env(model_id, home=home)

    with tempfile.TemporaryDirectory(prefix="iclip_mlx_asr_", ignore_cleanup_errors=True) as tmp:
        tmp_dir = Path(tmp)
        wav_path = Path(media_path)
        if wav_path.suffix.lower() != ".wav":
            wav_path = _extract_single_wav(wav_path, tmp_dir / "audio.wav")
        asr_dir = tmp_dir / "asr"
        asr_dir.mkdir(exist_ok=True)
        cmd = [
            str(bin_path),
            str(wav_path),
            "--model",
            model_id,
            "--output-dir",
            str(asr_dir),
            "--output-format",
            "json",
            "--output-name",
            "asr",
            "--verbose",
            "False",
            "--condition-on-previous-text",
            "False",
        ]
        if language:
            cmd.extend(["--language", language])
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=asr_env,
            check=False,
        )
        asr_json = asr_dir / "asr.json"
        if proc.returncode != 0 or not asr_json.is_file():
            err_tail = (proc.stderr or proc.stdout or "").strip()[:240]
            raise RuntimeError(f"mlx_whisper CLI failed (rc={proc.returncode}): {err_tail}")
        payload = json.loads(asr_json.read_text(encoding="utf-8", errors="replace"))
        if not isinstance(payload, dict):
            raise RuntimeError("mlx_whisper CLI returned unexpected JSON format.")
        lines = _format_whisper_json_lines(payload, offset_sec=offset_sec)
        header = f"# Transcript: {title}\n\n" if title else "# Transcript\n\n"
        md = (header + "\n".join(lines) + "\n") if lines else ""
        plain = "\n".join(
            str(seg.get("text") or "").strip()
            for seg in (payload.get("segments") or [])
            if isinstance(seg, dict) and str(seg.get("text") or "").strip()
        ).strip() or str(payload.get("text") or "").strip()
        return {
            "ok": bool(plain),
            "method": "mlx_whisper_cli",
            "model": model_id,
            "lines": lines,
            "markdown": md,
            "text": plain,
            "chars": len(md),
        }


def _transcribe_wav_chunk(
    chunk_path: Path, backend: str, offset_sec: int, *, model: Any, model_name: str
) -> list[str]:
    if backend == "mlx_whisper_cli":
        res = transcribe_audio_with_mlx_cli(
            chunk_path,
            model=_resolve_mlx_whisper_model(),
            language=None,
            offset_sec=float(offset_sec),
        )
        return list(res.get("lines") or [])

    if backend == "mlx_whisper":
        import mlx_whisper  # type: ignore

        result = mlx_whisper.transcribe(
            str(chunk_path), path_or_hf_repo=f"mlx-community/whisper-{model_name}-mlx", verbose=None
        )
        segments = result.get("segments") or []
        if segments:
            return [
                f"- `[{format_timestamp(offset_sec + float(seg.get('start', 0)))}]` {str(seg.get('text', '')).strip()}"
                for seg in segments
                if str(seg.get("text", "")).strip()
            ]
        text = str(result.get("text", "")).strip()
        return [f"- `[{format_timestamp(offset_sec)}]` {text}"] if text else []

    if backend == "faster_whisper":
        segments, _ = model.transcribe(str(chunk_path))
        return [
            f"- `[{format_timestamp(offset_sec + float(seg.start))}]` {seg.text.strip()}"
            for seg in segments
            if seg.text.strip()
        ]

    if backend == "whisper_cli":
        whisper_bin = _find_cli_binary("whisper") or "whisper"
        out_dir = chunk_path.parent / f"out_{chunk_path.stem}"
        out_dir.mkdir(exist_ok=True)
        proc = subprocess.run(
            [whisper_bin, str(chunk_path), "--model", model_name, "--output_format", "txt", "--output_dir", str(out_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
            env=_augmented_tool_env(),
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"whisper CLI failed: {proc.stderr.strip()[:200]}")
        txt_file = out_dir / f"{chunk_path.stem}.txt"
        text = txt_file.read_text(encoding="utf-8-sig", errors="replace").strip() if txt_file.is_file() else ""
        return [f"- `[{format_timestamp(offset_sec)}]` {text}"] if text else []

    raise RuntimeError(f"Unsupported ASR backend: {backend}")


def _resolve_douyin_dtk_dir(py_bin: Path) -> Path:
    """Locate the douyin-dtk-mcp root directory containing server.py relative to its venv Python."""
    for ancestor in (py_bin.parent.parent.parent, py_bin.parent.parent, py_bin.parent):
        if (ancestor / "server.py").is_file():
            return ancestor
    return py_bin.parent.parent.parent


def _extract_probe_json(stdout_text: str) -> dict[str, Any] | None:
    lines = (stdout_text or "").splitlines()
    for line in reversed(lines):
        if line.startswith("__JSON__"):
            try:
                parsed = json.loads(line[len("__JSON__"):])
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
    for line in reversed(lines):
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
    return None


def _probe_douyin_dtk_media(video_id: str, *, home: Path | None = None, timeout: int = 45) -> dict[str, Any]:
    """Optional zero-username probe via local `douyin-dtk-mcp` virtualenv to fetch watermark-free play URL."""
    py_bin = find_douyin_dtk_python(home=home)
    if py_bin is None:
        return {"ok": False, "error": "douyin-dtk-mcp not installed"}
    dtk_dir = _resolve_douyin_dtk_dir(py_bin)
    probe_code = (
        "import asyncio, json, sys\n"
        "dtk_dir, video_id = sys.argv[1], sys.argv[2]\n"
        "if dtk_dir and dtk_dir not in sys.path:\n"
        "    sys.path.insert(0, dtk_dir)\n"
        "import server\n"
        "async def run():\n"
        "    res = await server.client.get_video(aweme_id_or_url=video_id)\n"
        "    print('__JSON__' + json.dumps(res, ensure_ascii=False))\n"
        "asyncio.run(run())\n"
    )
    try:
        proc = subprocess.run(
            [str(py_bin), "-c", probe_code, str(dtk_dir), video_id],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_augmented_tool_env(home=home),
            check=False,
        )
        if proc.returncode != 0:
            return {"ok": False, "error": redact_error(proc.stderr or proc.stdout)[:200]}
        payload = _extract_probe_json(proc.stdout)
        if not isinstance(payload, dict) or not payload.get("ok"):
            err_raw = str(payload.get("error") or payload.get("blocked_reason") or "empty") if isinstance(payload, dict) else "empty"
            return {"ok": False, "error": redact_error(err_raw)[:200]}
        play_url = str(payload.get("video_play_url") or payload.get("play_url") or "").strip()
        dur_ms = int(payload.get("duration_ms") or 0)
        if play_url and is_safe_http_url(play_url):
            return {
                "ok": True,
                "platform": "douyin",
                "audio_url": play_url,
                "video_url": play_url,
                "subtitle_text": "",
                "duration_sec": max(0, dur_ms // 1000),
                "method": "douyin_dtk",
                "headers": {"Referer": "https://www.douyin.com/", "User-Agent": DEFAULT_MEDIA_UA},
                "error": "",
            }
        return {"ok": False, "error": "douyin-dtk returned no playable URL"}
    except Exception as exc:
        return {"ok": False, "error": redact_error(exc)[:200]}


def _probe_ytdlp_media(platform: str, url: str, *, timeout: int = 60) -> dict[str, Any]:
    """Use optional `yt-dlp` to extract CC subtitles first, else direct audio/video URL."""
    ytdlp = _find_cli_binary("yt-dlp")
    if not ytdlp:
        return {
            "ok": False,
            "platform": platform,
            "audio_url": "",
            "video_url": "",
            "subtitle_text": "",
            "duration_sec": 0,
            "method": "ytdlp_missing",
            "error": "yt-dlp not installed",
        }
    if not url or not is_safe_http_url(url):
        return {
            "ok": False,
            "platform": platform,
            "audio_url": "",
            "video_url": "",
            "subtitle_text": "",
            "duration_sec": 0,
            "method": "invalid_url",
            "error": "Invalid or unsafe media URL",
        }
    with tempfile.TemporaryDirectory(prefix="iclip_ytdlp_probe_", ignore_cleanup_errors=True) as tmp:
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
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=_augmented_tool_env(),
                check=False,
            )
        except Exception as exc:
            return {
                "ok": False,
                "platform": platform,
                "audio_url": "",
                "video_url": "",
                "subtitle_text": "",
                "duration_sec": 0,
                "method": "ytdlp_error",
                "error": redact_error(exc)[:200],
            }
        if proc.returncode != 0:
            return {
                "ok": False,
                "platform": platform,
                "audio_url": "",
                "video_url": "",
                "subtitle_text": "",
                "duration_sec": 0,
                "method": "ytdlp_error",
                "error": redact_error(proc.stderr or proc.stdout)[:200],
            }
        try:
            info = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            return {
                "ok": False,
                "platform": platform,
                "audio_url": "",
                "video_url": "",
                "subtitle_text": "",
                "duration_sec": 0,
                "method": "ytdlp_bad_json",
                "error": redact_error(exc)[:200],
            }
        sub_text = ""
        for sub_file in sorted(Path(tmp).glob("*.vtt")) + sorted(Path(tmp).glob("*.srt")):
            try:
                content = sub_file.read_text(encoding="utf-8", errors="replace")
                if content.strip():
                    sub_text = content
                    break
            except OSError:
                continue
        audio_url = ""
        video_url = ""
        video_only_url = ""
        formats = info.get("formats") or []
        if isinstance(formats, list):
            for fmt in reversed(formats):
                if not isinstance(fmt, dict):
                    continue
                furl = str(fmt.get("url") or "").strip()
                if not is_safe_http_url(furl):
                    continue
                acodec = fmt.get("acodec")
                vcodec = fmt.get("vcodec")
                if not audio_url and acodec not in (None, "none") and vcodec in (None, "none"):
                    audio_url = furl
                elif not video_url and acodec not in (None, "none") and vcodec not in (None, "none"):
                    video_url = furl
                elif not video_only_url and vcodec not in (None, "none"):
                    video_only_url = furl
        if not video_url and video_only_url:
            video_url = video_only_url
        if not audio_url and isinstance(info.get("url"), str) and is_safe_http_url(info["url"]):
            audio_url = info["url"].strip()
        duration_sec = int(info.get("duration") or 0) if isinstance(info.get("duration"), (int, float)) else 0
        raw_hdrs = info.get("http_headers")
        headers_out: dict[str, str] = {}
        if isinstance(raw_hdrs, dict):
            for hk, hv in raw_hdrs.items():
                if isinstance(hk, str) and isinstance(hv, str) and hk.lower() in ("referer", "user-agent", "origin"):
                    headers_out[hk] = hv
        if platform == "bilibili" and not any(k.lower() == "referer" for k in headers_out):
            headers_out["Referer"] = "https://www.bilibili.com/"
        ok = bool(sub_text.strip() or audio_url or video_url)
        return {
            "ok": ok,
            "platform": platform,
            "audio_url": audio_url or video_url,
            "video_url": video_url,
            "headers": headers_out,
            "subtitle_text": sub_text,
            "duration_sec": max(0, duration_sec),
            "method": "ytdlp_subtitles" if sub_text.strip() else ("ytdlp_stream" if ok else "ytdlp_empty"),
            "error": "" if ok else "yt-dlp returned neither subtitles nor playable stream",
        }


def _is_placeholder_url(url: str) -> bool:
    try:
        from urllib.parse import urlparse

        host = (urlparse(url).hostname or "").lower().rstrip(".")
    except Exception:
        return False
    return host in PLACEHOLDER_HOSTS or host.endswith(".example.com") or host.endswith(".example.org")


def resolve_video_media_url(platform: str, url: str, *, home: Path | None = None) -> dict[str, Any]:
    """Resolve subtitles or a playable audio/video stream URL across supported platforms.

    - Douyin: optional local `douyin-dtk-mcp` get_video -> `yt-dlp` fallback.
    - Bilibili / YouTube / X: `yt-dlp` CC subtitles first -> audio/video stream URL fallback.
    """
    plat = (platform or "").strip().lower()
    target = (url or "").strip()
    if _is_placeholder_url(target):
        return {
            "ok": False,
            "platform": plat,
            "audio_url": "",
            "video_url": "",
            "subtitle_text": "",
            "duration_sec": 0,
            "method": "skipped_placeholder",
            "error": "Placeholder or local test URL cannot be resolved remotely",
        }
    if plat == "douyin":
        m = DIGITS_ID_RE.search(target)
        dtk_err = ""
        if m:
            dtk_res = _probe_douyin_dtk_media(m.group(1), home=home)
            if dtk_res.get("ok"):
                return dtk_res
            dtk_err = str(dtk_res.get("error") or "")
        elif "v.douyin.com" not in target.lower() and "iesdouyin.com" not in target.lower():
            return {
                "ok": False,
                "platform": plat,
                "audio_url": "",
                "video_url": "",
                "subtitle_text": "",
                "duration_sec": 0,
                "method": "invalid_douyin_id",
                "error": "Douyin video ID missing or invalid",
            }
        yt_res = _probe_ytdlp_media(plat, target)
        if yt_res.get("ok"):
            return yt_res
        combined = "; ".join(p for p in (dtk_err, str(yt_res.get("error") or "")) if p)
        return {
            **yt_res,
            "error": combined or "Unable to resolve Douyin media stream",
        }
    if plat == "x":
        x_err = ""
        try:
            from favbrain.x_extractor import fetch_x_status_data, parse_x_status_url

            if parse_x_status_url(target):
                xdata, _errs = fetch_x_status_data(target)
                vids = xdata.get("videos") if isinstance(xdata.get("videos"), list) else []
                direct_mp4 = next(
                    (
                        str(v.get("url") or "").strip()
                        for v in vids
                        if isinstance(v, dict) and is_safe_http_url(str(v.get("url") or "").strip())
                    ),
                    "",
                )
                if direct_mp4:
                    return {
                        "ok": True,
                        "platform": "x",
                        "audio_url": direct_mp4,
                        "video_url": direct_mp4,
                        "subtitle_text": "",
                        "duration_sec": int(xdata.get("duration_sec") or 0),
                        "method": "x_direct_mp4",
                        "error": "",
                    }
        except Exception as exc:
            x_err = redact_error(exc)[:160]
        yt_res = _probe_ytdlp_media(plat, target)
        if yt_res.get("ok"):
            return yt_res
        combined = "; ".join(p for p in (x_err, str(yt_res.get("error") or "")) if p)
        return {**yt_res, "error": combined or "Unable to resolve X video stream"}
    if plat == "youtube":
        return extract_youtube_subtitles_and_metadata(target, home=home)
    return _probe_ytdlp_media(plat, target)


def parse_item_source_meta(item: dict[str, Any]) -> dict[str, Any]:
    raw = item.get("source_meta")
    if isinstance(raw, dict):
        return dict(raw)
    raw_json = item.get("source_meta_json")
    if isinstance(raw_json, str) and raw_json.strip():
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return {}


def update_item_source_meta(storage: Storage, item_id: int, updates: dict[str, Any]) -> dict[str, Any]:
    """Safely merge keys into an item's `source_meta_json` without touching user-editable fields."""
    if not updates:
        return {}
    with storage.connect() as conn:
        row = conn.execute("SELECT source_meta_json FROM items WHERE id = ?", (int(item_id),)).fetchone()
        if not row:
            return {}
        try:
            meta = json.loads(row["source_meta_json"] or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except json.JSONDecodeError:
            meta = {}
        meta.update(updates)
        conn.execute(
            "UPDATE items SET source_meta_json = ? WHERE id = ?",
            (json.dumps(meta, ensure_ascii=False), int(item_id)),
        )
        conn.commit()
        return meta


def is_video_item(item: dict[str, Any]) -> bool:
    """Return True if the item represents a video entry whose full speech transcript may differ from its caption."""
    platform = str(item.get("platform") or "").strip().lower()
    if platform in ("douyin", "bilibili", "youtube"):
        return True
    if platform == "x":
        meta = parse_item_source_meta(item)
        if meta.get("has_video") or int(item.get("duration_sec") or 0) > 0:
            return True
    return False


def extract_spoken_transcript_text(markdown_text: str) -> str:
    """Strip Markdown headings, subtitle headers/timecodes, timestamps, and punctuation to measure real spoken content."""
    text = normalize_markdown(str(markdown_text or ""))
    if not text.strip():
        return ""
    body_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#") or line.startswith(">"):
            continue
        if line.upper().startswith(("WEBVTT", "KIND:", "LANGUAGE:", "NOTE")):
            continue
        if TIMECODE_RE.search(line) or "-->" in line:
            continue
        if line.isdigit():
            continue
        cleaned = _TS_PREFIX_RE.sub("", line).strip()
        if cleaned:
            body_lines.append(cleaned)
    joined = " ".join(body_lines).strip()
    return _NON_WORD_SPACE_RE.sub("", joined)


_SILENT_ASR_HALLUCINATIONS = frozenset(
    ("you", "thankyou", "thanksforwatching", "thanks", "字幕", "谢谢观看", "感谢观看", "请订阅", "subtitle")
)


def _is_silent_or_empty_asr(markdown_text: str) -> bool:
    spoken = extract_spoken_transcript_text(markdown_text)
    if not spoken:
        return True
    if spoken.lower() in _SILENT_ASR_HALLUCINATIONS:
        return True
    return len(spoken) < 4


def is_valid_full_transcript(
    markdown_text: str,
    *,
    min_chars: int = MIN_VALID_TRANSCRIPT_CHARS,
) -> bool:
    """Return True only when transcript text contains real spoken content (not heading-only or silent noise)."""
    if _is_silent_or_empty_asr(markdown_text):
        return False
    return len(extract_spoken_transcript_text(markdown_text)) >= max(1, int(min_chars))


def needs_transcript_backfill(item: dict[str, Any], storage: Storage | None = None) -> bool:
    """Return True when a video item lacks a readable archived transcript containing real spoken content."""
    if not is_video_item(item):
        return False
    if str(item.get("transcript_error") or "").strip():
        return True
    md = str(item.get("transcript_md") or "").strip()
    if not md:
        tpath = str(item.get("transcript_path") or "").strip()
        if not tpath:
            return True
        if storage is not None:
            try:
                md = str(storage.read_transcript(tpath) or "").strip()
            except Exception:
                return True
        else:
            # Caller did not preload transcript_md or pass storage; trust non-empty path unless explicitly flagged.
            meta = parse_item_source_meta(item)
            return str(meta.get("transcript_status") or "").strip().lower() == "caption_only"
    return not is_valid_full_transcript(md)


def transcribe_media_to_archive(
    storage: Storage,
    item_id: int,
    *,
    title: str = "",
    subtitle_text: str | None = None,
    preformatted_transcript_md: str | None = None,
    chapters: list[dict[str, Any]] | None = None,
    audio_url: str | None = None,
    local_media_path: Path | None = None,
    transcriber_fn: Any = None,
    expected_claim_token: str | None = None,
    download_headers: dict[str, str] | None = None,
    min_valid_chars: int = 0,
    extract_keyframes: bool = False,
    home: Path | None = None,
) -> dict[str, Any]:
    """Subtitle-first transcription with anti-OOM chunked Whisper fallback and guaranteed cleanup.

    When `extract_keyframes=True` and a local/downloaded video media file is available, also extracts
    `archive/keyframes/<item_id>_grid.jpg` right before cleaning up the temporary media file (zero extra download).
    Returns a status dict with keys: ok, method, transcript_path, chars, message (plus keyframes_* when extracted).
    """
    # 1. Subtitle-first: zero media download!
    if (preformatted_transcript_md and preformatted_transcript_md.strip()) or (subtitle_text and subtitle_text.strip()):
        md = (
            normalize_markdown(preformatted_transcript_md).strip() + "\n"
            if (preformatted_transcript_md and preformatted_transcript_md.strip())
            else parse_subtitles_to_markdown(subtitle_text or "", title=title, chapters=chapters)
        )
        if not md.strip() or _is_silent_or_empty_asr(md) or (
            min_valid_chars > 0 and not is_valid_full_transcript(md, min_chars=min_valid_chars)
        ):
            spoken_len = len(extract_spoken_transcript_text(md))
            return {
                "ok": False,
                "method": "empty_subtitles",
                "transcript_path": "",
                "chars": spoken_len,
                "message": (
                    f"Subtitle track produced insufficient spoken content ({spoken_len} chars); "
                    "refusing to mark empty, timecode-only, or silent subtitles as full transcript."
                ),
            }
        rel_path = storage.save_transcript(
            item_id,
            md,
            expected_claim_token=expected_claim_token,
        )
        return {
            "ok": True,
            "method": "subtitles",
            "transcript_path": rel_path,
            "chars": len(md),
            "message": "Imported existing subtitles directly (0 MB media downloaded).",
        }

    # 2. Local ASR fallback with guaranteed temp cleanup
    backend = "custom" if transcriber_fn else detect_local_asr_backend(home=home)
    if not backend:
        kf_local: dict[str, Any] = {}
        if extract_keyframes and local_media_path:
            try:
                kf_res = extract_video_keyframes_grid(
                    Path(local_media_path).resolve(),
                    storage.config.data_dir / "archive",
                    item_id,
                    home=home,
                )
                if kf_res.get("ok"):
                    kf_local = {
                        "keyframes_grid": str(kf_res["rel_path"]),
                        "keyframes_abs_path": str(kf_res["abs_path"]),
                        "keyframes_count": int(kf_res.get("frame_count") or 0),
                        "keyframes_frames": list(kf_res.get("keyframes_frames") or []),
                        "has_keyframes": True,
                    }
            except Exception:
                kf_local = {}
        return {
            "ok": False,
            "method": "visual_only" if kf_local else "unavailable",
            "transcript_path": "",
            "chars": 0,
            "message": (
                "未检测到本地 Whisper 语音转写后端，已从本地视频提取关键帧联系表供视觉结构化。"
                if kf_local
                else (
                    "No local Whisper ASR backend detected (100% local & free speech-to-text, decoupled from LLMs). "
                    "macOS Apple Silicon: run `pip install \"clipbrain[apple-silicon]\"` (mlx-whisper); "
                    "Windows/Linux/Intel Mac: run `pip install \"clipbrain[transcribe]\"` (faster-whisper) or install `openai-whisper` + ffmpeg."
                )
            ),
            **kf_local,
        }

    if not audio_url and not local_media_path:
        return {
            "ok": False,
            "method": "none",
            "transcript_path": "",
            "chars": 0,
            "message": "No subtitle or audio source available for transcription.",
        }

    if expected_claim_token is not None and not storage.verify_claim_token(item_id, expected_claim_token):
        raise StaleClaimError(
            f"Stale claim token for item {item_id}; refusing local audio download/transcription"
        )

    model_name = _whisper_model_name() if (transcriber_fn is None and backend != "mlx_whisper_cli") else ""
    tmp_dir_obj = tempfile.TemporaryDirectory(prefix="clipbrain_media_", ignore_cleanup_errors=True)
    tmp_dir = Path(tmp_dir_obj.name)
    keyframes_info: dict[str, Any] = {}
    try:
        if local_media_path:
            media_file = Path(local_media_path).resolve()
        else:
            assert audio_url is not None
            media_file = tmp_dir / "source_media.bin"
            if download_headers:
                _stream_download_media(audio_url, media_file, headers=download_headers)
            else:
                _stream_download_media(audio_url, media_file)

        duration = _probe_duration_sec(media_file, home=home)
        if duration is not None and duration > MAX_MEDIA_DURATION_SEC:
            raise ValueError(
                f"Media duration {int(duration)}s exceeds {MAX_MEDIA_DURATION_SEC}s safety cap"
            )

        # Extract keyframes contact sheet from the already-downloaded temp MP4 BEFORE ASR & cleanup (0 extra download).
        if extract_keyframes:
            try:
                kf_res = extract_video_keyframes_grid(
                    media_file,
                    storage.config.data_dir / "archive",
                    item_id,
                    home=home,
                )
                if kf_res.get("ok"):
                    keyframes_info = {
                        "keyframes_grid": str(kf_res["rel_path"]),
                        "keyframes_abs_path": str(kf_res["abs_path"]),
                        "keyframes_count": int(kf_res.get("frame_count") or 0),
                        "keyframes_frames": list(kf_res.get("keyframes_frames") or []),
                        "has_keyframes": True,
                    }
            except Exception:
                keyframes_info = {}

        if transcriber_fn is not None:
            md = str(transcriber_fn(media_file, tmp_dir))
            if min_valid_chars > 0 and (
                _is_silent_or_empty_asr(md) or not is_valid_full_transcript(md, min_chars=min_valid_chars)
            ):
                spoken_len = len(extract_spoken_transcript_text(md))
                return {
                    "ok": False,
                    "method": "visual_only" if keyframes_info else "empty_asr",
                    "transcript_path": "",
                    "chars": spoken_len,
                    "message": (
                        f"Local ASR produced insufficient spoken content ({spoken_len} spoken chars); "
                        "keyframes contact sheet saved for visual structuring."
                        if keyframes_info
                        else (
                            f"Local ASR produced insufficient spoken content ({spoken_len} spoken chars); "
                            "refusing to archive silent or heading-only output as full transcript."
                        )
                    ),
                    **keyframes_info,
                }
        else:
            chunks_dir = tmp_dir / "chunks"
            chunks_dir.mkdir(exist_ok=True)
            try:
                chunks = _split_to_wav_chunks(media_file, chunks_dir, chunk_sec=AUDIO_CHUNK_SECONDS)
            except Exception:
                if keyframes_info:
                    return {
                        "ok": False,
                        "method": "visual_only",
                        "transcript_path": "",
                        "chars": 0,
                        "message": "Video contains no extractable spoken audio track; keyframes contact sheet saved for visual structuring.",
                        **keyframes_info,
                    }
                raise
            lines: list[str] = [f"# Transcript: {title or f'Item {item_id}'}\n"]
            # Reuse one model for this job. Keeping it local avoids global state across concurrent jobs.
            model = None
            if backend == "faster_whisper" and chunks:
                from faster_whisper import WhisperModel  # type: ignore

                model = WhisperModel(model_name, device="auto", compute_type="int8")
            for idx, chunk in enumerate(chunks):
                if expected_claim_token is not None and not storage.verify_claim_token(item_id, expected_claim_token):
                    raise StaleClaimError(
                        f"Stale claim token for item {item_id}; aborting remaining ASR chunks"
                    )
                offset_sec = idx * AUDIO_CHUNK_SECONDS
                lines.extend(_transcribe_wav_chunk(chunk, backend, offset_sec, model=model, model_name=model_name))
            md = "\n".join(lines).strip() + "\n"
            if _is_silent_or_empty_asr(md) or (
                min_valid_chars > 0 and not is_valid_full_transcript(md, min_chars=min_valid_chars)
            ):
                spoken_len = len(extract_spoken_transcript_text(md))
                return {
                    "ok": False,
                    "method": "visual_only" if keyframes_info else "empty_asr",
                    "transcript_path": "",
                    "chars": spoken_len,
                    "message": (
                        f"Local ASR produced insufficient spoken content ({spoken_len} spoken chars); "
                        "keyframes contact sheet saved for visual structuring."
                        if keyframes_info
                        else (
                            f"Local ASR produced insufficient spoken content ({spoken_len} spoken chars); "
                            "refusing to archive silent or heading-only output as full transcript."
                        )
                    ),
                    **keyframes_info,
                }

        rel_path = storage.save_transcript(
            item_id,
            md,
            expected_claim_token=expected_claim_token,
        )
        return {
            "ok": True,
            "method": backend,
            "transcript_path": rel_path,
            "chars": len(md),
            "message": f"Transcribed locally via {backend} and cleaned up temporary media.",
            **keyframes_info,
        }
    finally:
        # Guarantees 0 MB audio/video residue on disk
        tmp_dir_obj.cleanup()


def _is_valid_keyframe_image_file(path: Path) -> bool:
    """Return True if path is a non-symlink, non-empty JPEG/PNG/WebP image file."""
    if path.is_symlink() or not path.is_file():
        return False
    try:
        size = path.stat().st_size
        if size <= 0:
            return False
        with path.open("rb") as fh:
            head = fh.read(12)
        if head.startswith(b"\xff\xd8\xff") and size >= 512:
            return True
        if head.startswith(b"\x89PNG\r\n\x1a\n"):
            return True
        if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            return True
        return False
    except OSError:
        return False


def _collect_existing_single_keyframes(storage: Storage, item: dict[str, Any]) -> list[dict[str, Any]]:
    """Return verified existing single keyframes for an item when `frame_01.jpg` (or frame entries) exist on disk."""
    item_id = int(item["id"])
    archive_dir = storage.config.data_dir / "archive"
    if archive_dir.is_symlink():
        return []
    kf_dir = archive_dir / "keyframes"
    if kf_dir.is_symlink() or not kf_dir.is_dir():
        return []
    item_kf_dir = kf_dir / str(item_id)
    if item_kf_dir.is_symlink() or not item_kf_dir.is_dir():
        return []
    try:
        resolved_kf_dir = kf_dir.resolve()
        resolved_item_dir = item_kf_dir.resolve()
        resolved_item_dir.relative_to(resolved_kf_dir)
    except (OSError, ValueError):
        return []

    meta = parse_item_source_meta(item)
    raw_frames = meta.get("keyframes_frames")
    valid: list[dict[str, Any]] = []
    if isinstance(raw_frames, list) and raw_frames:
        for pos, entry in enumerate(raw_frames, start=1):
            if not isinstance(entry, dict):
                continue
            rel = str(entry.get("rel_path") or "").strip().lstrip("/")
            if not rel or ".." in rel or "\\" in rel:
                continue
            parts = rel.split("/")
            if len(parts) != 2 or parts[0] != str(item_id) or not _SAFE_KEYFRAME_BASENAME_RE.fullmatch(parts[1]):
                continue
            fpath = item_kf_dir / parts[1]
            if not _is_valid_keyframe_image_file(fpath):
                continue
            valid.append(
                {
                    "index": int(entry.get("index") or pos),
                    "ts": str(entry.get("ts") or "").strip(),
                    "rel_path": rel,
                }
            )
    # Require frame_01.jpg (or validated meta frames) to exist on disk
    frame_01 = item_kf_dir / "frame_01.jpg"
    if valid and (_is_valid_keyframe_image_file(frame_01) or any(f["rel_path"].endswith("/frame_01.png") for f in valid)):
        return valid

    # Fallback: disk already has frame_01.jpg..frame_06.jpg even if source_meta.keyframes_frames was missing
    if _is_valid_keyframe_image_file(frame_01):
        disk_frames: list[dict[str, Any]] = []
        for pos, fpath in enumerate(sorted(item_kf_dir.glob("frame_*.jpg"))[:KEYFRAMES_SINGLE_COUNT], start=1):
            if _is_valid_keyframe_image_file(fpath):
                disk_frames.append(
                    {
                        "index": pos,
                        "ts": "",
                        "rel_path": f"{item_id}/{fpath.name}",
                    }
                )
        if disk_frames:
            return disk_frames
    return []


def ensure_video_keyframes(
    storage: Storage,
    item_id: int,
    *,
    resolver_fn: Callable[[str, str], dict[str, Any]] | None = None,
    local_media_path: Path | None = None,
    home: Path | None = None,
) -> dict[str, Any]:
    """Ensure a video item has 6 single inline keyframes + contact sheet grid (without re-running Whisper ASR).

    - Non-video items are skipped cleanly.
    - When `archive/keyframes/<id>/frame_01.jpg` and `source_meta.keyframes_frames` already exist, reuses them at zero cost.
    - When missing, attempts a lightweight media download + ffmpeg frame extraction only; failures degrade safely
      (`ok=False`, never raising) so text structuring is never blocked.
    """
    item = storage.get_item(int(item_id), include_transcript=False)
    if not item or item.get("deleted_at"):
        return {
            "ok": False,
            "skipped": True,
            "reused": False,
            "extracted": False,
            "keyframes_grid": "",
            "keyframes_frames": [],
            "reason": "item_not_found",
        }
    if not is_video_item(item):
        return {
            "ok": False,
            "skipped": True,
            "reused": False,
            "extracted": False,
            "keyframes_grid": "",
            "keyframes_frames": [],
            "reason": "not_video_item",
        }

    existing_grid = get_item_keyframes_grid_path(item, storage)
    existing_frames = _collect_existing_single_keyframes(storage, item)
    meta = parse_item_source_meta(item)
    if existing_frames:
        # Backfill source_meta if disk frames existed without metadata
        if not isinstance(meta.get("keyframes_frames"), list) or not meta.get("keyframes_frames"):
            if not storage.read_only:
                meta_patch: dict[str, Any] = {
                    "has_keyframes": True,
                    "keyframes_frames": existing_frames,
                }
                if existing_grid is not None:
                    meta_patch["keyframes_grid"] = existing_grid.name
                update_item_source_meta(storage, int(item_id), meta_patch)
        return {
            "ok": True,
            "skipped": False,
            "reused": True,
            "extracted": False,
            "keyframes_grid": existing_grid.name if existing_grid else str(meta.get("keyframes_grid") or ""),
            "keyframes_abs_path": str(existing_grid) if existing_grid else "",
            "keyframes_count": int(meta.get("keyframes_count") or len(existing_frames)),
            "keyframes_frames": existing_frames,
            "reason": "",
        }

    if storage.read_only:
        return {
            "ok": False,
            "skipped": True,
            "reused": False,
            "extracted": False,
            "keyframes_grid": existing_grid.name if existing_grid else "",
            "keyframes_frames": [],
            "reason": "read_only",
        }

    platform = str(item.get("platform") or "").strip().lower()
    url = str(item.get("url") or "").strip()
    archive_dir = storage.config.data_dir / "archive"

    # Hard 256G anti-disk-explosion guard: never download remote YouTube videos (or 30m+ already-transcribed
    # long podcasts) just to extract keyframe thumbnails.
    if local_media_path is None:
        if platform == "youtube":
            return {
                "ok": False,
                "skipped": True,
                "reused": False,
                "extracted": False,
                "keyframes_grid": existing_grid.name if existing_grid else "",
                "keyframes_frames": [],
                "reason": "youtube_skip_remote_keyframe_download",
            }
        if int(item.get("duration_sec") or 0) >= 1800 and not needs_transcript_backfill(item, storage=storage):
            return {
                "ok": False,
                "skipped": True,
                "reused": False,
                "extracted": False,
                "keyframes_grid": existing_grid.name if existing_grid else "",
                "keyframes_frames": [],
                "reason": "long_podcast_skip_remote_keyframe_download",
            }

    if not _find_cli_binary("ffmpeg", home=home):
        return {
            "ok": False,
            "skipped": False,
            "reused": False,
            "extracted": False,
            "keyframes_grid": existing_grid.name if existing_grid else "",
            "keyframes_frames": [],
            "reason": "ffmpeg not found",
        }

    try:
        with tempfile.TemporaryDirectory(prefix="iclip_kf_backfill_", ignore_cleanup_errors=True) as tmp:
            if local_media_path is not None:
                media_file = Path(local_media_path).resolve()
            else:
                resolve = resolver_fn or (lambda p, u: resolve_video_media_url(p, u, home=home))
                res = resolve(platform, url)
                if not isinstance(res, dict):
                    res = {}
                media_url = str(res.get("video_url") or "").strip()
                if not media_url:
                    cand_audio = str(res.get("audio_url") or item.get("audio_url") or "").strip()
                    if cand_audio and platform in ("douyin", "x"):
                        media_url = cand_audio
                if not media_url or not is_safe_http_url(media_url):
                    reason = str(res.get("error") or "unable to resolve video stream for keyframes")[:200]
                    return {
                        "ok": False,
                        "skipped": False,
                        "reused": False,
                        "extracted": False,
                        "keyframes_grid": existing_grid.name if existing_grid else "",
                        "keyframes_frames": [],
                        "reason": reason,
                    }
                hdrs = res.get("headers")
                download_headers = {str(k): str(v) for k, v in hdrs.items()} if isinstance(hdrs, dict) else None
                media_file = Path(tmp) / "backfill_video.mp4"
                _stream_download_media(media_url, media_file, headers=download_headers)

            kf_res = extract_video_keyframes_grid(media_file, archive_dir, int(item_id), home=home)
            if not kf_res.get("ok"):
                return {
                    "ok": False,
                    "skipped": False,
                    "reused": False,
                    "extracted": False,
                    "keyframes_grid": existing_grid.name if existing_grid else "",
                    "keyframes_frames": [],
                    "reason": str(kf_res.get("error") or "keyframes extraction failed")[:200],
                }
            kf_rel = str(kf_res.get("rel_path") or "").strip()
            kf_abs = str(kf_res.get("abs_path") or "").strip()
            kf_count = int(kf_res.get("frame_count") or 0)
            kf_frames = list(kf_res.get("keyframes_frames") or [])
            patch_meta: dict[str, Any] = {
                "has_keyframes": True,
                "keyframes_grid": kf_rel,
            }
            if kf_count > 0:
                patch_meta["keyframes_count"] = kf_count
            if kf_frames:
                patch_meta["keyframes_frames"] = kf_frames
            update_item_source_meta(storage, int(item_id), patch_meta)
            return {
                "ok": True,
                "skipped": False,
                "reused": False,
                "extracted": True,
                "keyframes_grid": kf_rel,
                "keyframes_abs_path": kf_abs,
                "keyframes_count": kf_count,
                "keyframes_frames": kf_frames,
                "reason": "",
            }
    except Exception as exc:
        return {
            "ok": False,
            "skipped": False,
            "reused": False,
            "extracted": False,
            "keyframes_grid": existing_grid.name if existing_grid else "",
            "keyframes_frames": [],
            "reason": redact_error(exc)[:200],
        }


def transcribe_video_item(
    storage: Storage,
    item: dict[str, Any],
    *,
    force: bool = False,
    resolver_fn: Callable[[str, str], dict[str, Any]] | None = None,
    transcriber_fn: Any = None,
    local_media_path: Path | None = None,
    home: Path | None = None,
) -> dict[str, Any]:
    """Ensure a video item has a real archived transcript (plus keyframes grid), or mark `visual_only`/`caption_only`.

    Single source of truth used by `SyncEngine` (before `auto_structure`) and the re-transcribe API.
    """
    item_id = int(item["id"])
    platform = str(item.get("platform") or "").strip().lower()
    url = str(item.get("url") or "").strip()
    title = str(item.get("title") or "").strip()
    existing_path = str(item.get("transcript_path") or "").strip()
    if existing_path and not force:
        existing_md = str(item.get("transcript_md") or "").strip()
        if not existing_md:
            try:
                existing_md = str(storage.read_transcript(existing_path) or "").strip()
            except Exception:
                existing_md = ""
        if is_valid_full_transcript(existing_md):
            update_item_source_meta(storage, item_id, {"transcript_status": "full", "transcript_reason": ""})
            existing_kf = get_item_keyframes_grid_path(item, storage)
            out_existing: dict[str, Any] = {
                "ok": True,
                "transcript_status": "full",
                "method": "existing",
                "transcript_path": existing_path,
                "chars": len(existing_md),
                "reason": "",
                "message": "Existing full transcript already archived.",
                "has_keyframes": existing_kf is not None,
            }
            if existing_kf is not None:
                out_existing["keyframes_grid"] = existing_kf.name
                out_existing["keyframes_abs_path"] = str(existing_kf)
            return out_existing

    # Resolve subtitles or playable stream
    audio_url = str(item.get("audio_url") or "").strip()
    subtitle_text = ""
    preformatted_md = ""
    chapters: list[dict[str, Any]] | None = None
    extra_sub_meta: dict[str, Any] = {}
    download_headers: dict[str, str] | None = None
    resolve_error = ""
    if not local_media_path and (not audio_url or force or platform == "youtube"):
        resolve = resolver_fn or (lambda p, u: resolve_video_media_url(p, u, home=home))
        try:
            res = resolve(platform, url)
        except Exception as exc:
            res = {"ok": False, "error": redact_error(exc)[:200]}
        if isinstance(res, dict):
            subtitle_text = str(res.get("subtitle_text") or "")
            preformatted_md = str(res.get("transcript_md") or "")
            raw_ch = res.get("chapters")
            if isinstance(raw_ch, list) and raw_ch:
                chapters = raw_ch
                extra_sub_meta["chapters"] = raw_ch
                extra_sub_meta["chapter_count"] = len(raw_ch)
            if res.get("subtitle_lang"):
                extra_sub_meta["subtitle_lang"] = str(res["subtitle_lang"])
            if res.get("subtitle_kind"):
                extra_sub_meta["subtitle_kind"] = str(res["subtitle_kind"])
            if preformatted_md.strip() or subtitle_text.strip():
                # Hard anti-disk-explosion rule: valid subtitles NEVER download audio/video.
                audio_url = ""
            else:
                vid_u = str(res.get("video_url") or "").strip()
                aud_u = str(res.get("audio_url") or "").strip()
                # Prefer combined MP4 video URL on Douyin/X (or when audio_url absent) so keyframes + ASR share 1 download.
                if vid_u and (platform in ("douyin", "x") or not aud_u):
                    audio_url = vid_u
                elif aud_u:
                    audio_url = aud_u
                elif platform == "youtube":
                    # Never fall back to stale/oversized audio URLs on YouTube when resolver intentionally omitted audio.
                    audio_url = ""
            hdrs = res.get("headers")
            if isinstance(hdrs, dict):
                download_headers = {str(k): str(v) for k, v in hdrs.items()}
            if not res.get("ok") or (platform == "youtube" and not preformatted_md.strip() and not subtitle_text.strip() and not audio_url):
                resolve_error = str(res.get("error") or "无法获取字幕或音视频直链")

    if not local_media_path and not preformatted_md.strip() and not subtitle_text.strip() and not audio_url:
        reason = (resolve_error or "未获取到字幕或可下载音视频直链")[:240]
        existing_kf = get_item_keyframes_grid_path(item, storage)
        if existing_kf is not None:
            update_item_source_meta(
                storage,
                item_id,
                {
                    "transcript_status": "visual_only",
                    "transcript_reason": reason,
                    "transcript_method": "visual_only",
                    "keyframes_grid": existing_kf.name,
                    "has_keyframes": True,
                },
            )
            return {
                "ok": False,
                "transcript_status": "visual_only",
                "method": "visual_only",
                "transcript_path": "",
                "chars": 0,
                "keyframes_grid": existing_kf.name,
                "keyframes_abs_path": str(existing_kf),
                "has_keyframes": True,
                "reason": reason,
                "message": reason,
            }
        update_item_source_meta(
            storage,
            item_id,
            {
                "transcript_status": "caption_only",
                "transcript_reason": reason,
                "transcript_method": "unavailable",
            },
        )
        return {
            "ok": False,
            "transcript_status": "caption_only",
            "method": "unavailable",
            "transcript_path": "",
            "chars": 0,
            "has_keyframes": False,
            "reason": reason,
            "message": reason,
        }

    try:
        tr = transcribe_media_to_archive(
            storage,
            item_id,
            title=title,
            subtitle_text=subtitle_text or None,
            preformatted_transcript_md=preformatted_md or None,
            chapters=chapters,
            audio_url=audio_url or None,
            local_media_path=local_media_path,
            transcriber_fn=transcriber_fn,
            download_headers=download_headers,
            min_valid_chars=MIN_VALID_TRANSCRIPT_CHARS,
            extract_keyframes=(platform != "youtube"),
            home=home,
        )
    except Exception as exc:
        reason = redact_error(exc)[:240]
        update_item_source_meta(
            storage,
            item_id,
            {
                "transcript_status": "caption_only",
                "transcript_reason": reason,
                "transcript_method": "error",
            },
        )
        return {
            "ok": False,
            "transcript_status": "caption_only",
            "method": "error",
            "transcript_path": "",
            "chars": 0,
            "has_keyframes": False,
            "reason": reason,
            "message": reason,
        }

    kf_rel = str(tr.get("keyframes_grid") or "").strip()
    kf_abs = str(tr.get("keyframes_abs_path") or "").strip()
    kf_count = int(tr.get("keyframes_count") or 0)
    kf_frames = tr.get("keyframes_frames") if isinstance(tr.get("keyframes_frames"), list) else []
    has_kf = bool(tr.get("has_keyframes") and kf_rel)
    kf_meta: dict[str, Any] = {}
    if has_kf:
        kf_meta["keyframes_grid"] = kf_rel
        kf_meta["has_keyframes"] = True
        if kf_count > 0:
            kf_meta["keyframes_count"] = kf_count
        if kf_frames:
            kf_meta["keyframes_frames"] = kf_frames

    if tr.get("ok") and str(tr.get("transcript_path") or "").strip():
        saved_path = str(tr.get("transcript_path") or "").strip()
        try:
            saved_md = str(storage.read_transcript(saved_path) or "").strip()
        except Exception:
            saved_md = ""
        if is_valid_full_transcript(saved_md):
            update_item_source_meta(
                storage,
                item_id,
                {
                    "transcript_status": "full",
                    "transcript_method": str(tr.get("method") or ""),
                    "transcript_chars": len(saved_md),
                    "transcript_reason": "",
                    **extra_sub_meta,
                    **kf_meta,
                },
            )
            out_ok: dict[str, Any] = {
                "ok": True,
                "transcript_status": "full",
                "method": str(tr.get("method") or ""),
                "transcript_path": saved_path,
                "chars": len(saved_md),
                "has_keyframes": has_kf,
                "reason": "",
                "message": str(tr.get("message") or ""),
            }
            if has_kf:
                out_ok["keyframes_grid"] = kf_rel
                out_ok["keyframes_abs_path"] = kf_abs
                out_ok["keyframes_count"] = kf_count
                if kf_frames:
                    out_ok["keyframes_frames"] = kf_frames
            return out_ok
        if has_kf:
            reason = (
                f"有效口播不足 {MIN_VALID_TRANSCRIPT_CHARS} 字，已生成关键帧联系表（{kf_count} 帧），支持视觉融合精读"
            )
            update_item_source_meta(
                storage,
                item_id,
                {
                    "transcript_status": "visual_only",
                    "transcript_reason": reason,
                    "transcript_method": "visual_only",
                    **kf_meta,
                },
            )
            return {
                "ok": False,
                "transcript_status": "visual_only",
                "method": "visual_only",
                "transcript_path": "",
                "chars": len(extract_spoken_transcript_text(saved_md)),
                "keyframes_grid": kf_rel,
                "keyframes_abs_path": kf_abs,
                "keyframes_count": kf_count,
                "keyframes_frames": kf_frames,
                "has_keyframes": True,
                "reason": reason,
                "message": reason,
            }
        reason = (
            f"转写结果有效口播不足 {MIN_VALID_TRANSCRIPT_CHARS} 字（可能为静音/空字幕），已保持待补稿状态"
        )
        update_item_source_meta(
            storage,
            item_id,
            {
                "transcript_status": "caption_only",
                "transcript_reason": reason,
                "transcript_method": "empty_asr",
            },
        )
        return {
            "ok": False,
            "transcript_status": "caption_only",
            "method": "empty_asr",
            "transcript_path": "",
            "chars": len(extract_spoken_transcript_text(saved_md)),
            "has_keyframes": False,
            "reason": reason,
            "message": reason,
        }

    if has_kf:
        spoken_chars = int(tr.get("chars") or 0)
        reason = (
            f"有效口播不足 {MIN_VALID_TRANSCRIPT_CHARS} 字（{spoken_chars} 字），已生成关键帧联系表（{kf_count} 帧），支持视觉融合精读"
        )
        update_item_source_meta(
            storage,
            item_id,
            {
                "transcript_status": "visual_only",
                "transcript_reason": reason,
                "transcript_method": "visual_only",
                **kf_meta,
            },
        )
        return {
            "ok": False,
            "transcript_status": "visual_only",
            "method": "visual_only",
            "transcript_path": "",
            "chars": spoken_chars,
            "keyframes_grid": kf_rel,
            "keyframes_abs_path": kf_abs,
            "keyframes_count": kf_count,
            "keyframes_frames": kf_frames,
            "has_keyframes": True,
            "reason": reason,
            "message": reason,
        }

    reason = str(tr.get("message") or "本地语音转写不可用")[:240]
    update_item_source_meta(
        storage,
        item_id,
        {
            "transcript_status": "caption_only",
            "transcript_reason": reason,
            "transcript_method": str(tr.get("method") or "unavailable"),
        },
    )
    return {
        "ok": False,
        "transcript_status": "caption_only",
        "method": str(tr.get("method") or "unavailable"),
        "transcript_path": "",
        "chars": 0,
        "has_keyframes": False,
        "reason": reason,
        "message": reason,
    }


def transcribe_radar_video(
    storage: Storage,
    video_key: str,
    *,
    force: bool = False,
    resolver_fn: Callable[[str, str], dict[str, Any]] | None = None,
    transcriber_fn: Any = None,
    home: Path | None = None,
) -> dict[str, Any]:
    """Extract a full transcript directly onto radar_videos.raw_transcript_md without inserting into items."""
    from favbrain.radar import get_radar_video_detail, update_radar_video_fields

    detail = get_radar_video_detail(storage, video_key)
    ri = detail["reader_item"]
    video = detail["video"]
    canon_vk = str(video.get("video_key") or video_key)
    if ri.get("id") is not None and not ri.get("deleted_at") and int(ri.get("is_favorite", 1)) != 0:
        return transcribe_video_item(
            storage,
            ri,
            force=force,
            resolver_fn=resolver_fn,
            transcriber_fn=transcriber_fn,
            home=home,
        )

    existing_tx = str(ri.get("transcript_md") or "").strip()
    if existing_tx and not force and is_valid_full_transcript(existing_tx):
        return {
            "ok": True,
            "transcript_status": "full",
            "method": "existing",
            "chars": len(existing_tx),
            "reason": "",
            "message": "Existing full transcript already saved.",
            "has_keyframes": False,
        }

    platform = str(video.get("platform") or "").strip().lower()
    url = str(video.get("url") or "").strip()
    title = str(video.get("title") or "").strip()
    resolve = resolver_fn or (lambda p, u: resolve_video_media_url(p, u, home=home))
    try:
        res = resolve(platform, url)
    except Exception as exc:
        res = {"ok": False, "error": redact_error(exc)[:200]}

    subtitle_text = ""
    preformatted_md = ""
    chapters: list[dict[str, Any]] | None = None
    audio_url = ""
    download_headers: dict[str, str] | None = None
    resolve_error = ""
    if isinstance(res, dict):
        subtitle_text = str(res.get("subtitle_text") or "")
        preformatted_md = str(res.get("transcript_md") or "")
        raw_ch = res.get("chapters")
        if isinstance(raw_ch, list) and raw_ch:
            chapters = raw_ch
        if not preformatted_md.strip() and not subtitle_text.strip():
            vid_u = str(res.get("video_url") or "").strip()
            aud_u = str(res.get("audio_url") or "").strip()
            if vid_u and (platform in ("douyin", "x") or not aud_u):
                audio_url = vid_u
            elif aud_u:
                audio_url = aud_u
        hdrs = res.get("headers")
        if isinstance(hdrs, dict):
            download_headers = {str(k): str(v) for k, v in hdrs.items()}
        if not res.get("ok") and not preformatted_md.strip() and not subtitle_text.strip() and not audio_url:
            resolve_error = str(res.get("error") or "无法获取字幕或音视频直链")

    md = ""
    method = "unavailable"
    if preformatted_md.strip():
        md = preformatted_md.strip()
        method = "subtitle"
    elif subtitle_text.strip():
        md = parse_subtitles_to_markdown(subtitle_text, title=title, chapters=chapters).strip()
        method = "subtitle"
    elif audio_url:
        backend = "custom" if transcriber_fn is not None else detect_local_asr_backend(home=home)
        if not backend:
            return {
                "ok": False,
                "transcript_status": "caption_only",
                "method": "unavailable",
                "chars": 0,
                "has_keyframes": False,
                "reason": "未检测到本机语音转写后端（mlx_whisper / faster-whisper / whisper）",
                "message": "未检测到本机语音转写后端",
            }
        with tempfile.TemporaryDirectory(prefix="iclip_radar_asr_", ignore_cleanup_errors=True) as tmp:
            tmp_dir = Path(tmp)
            media_path = tmp_dir / "media.bin"
            try:
                _stream_download_media(audio_url, media_path, headers=download_headers)
                if transcriber_fn is not None:
                    raw_out = transcriber_fn(media_path, title=title)
                    md = str(raw_out.get("markdown") if isinstance(raw_out, dict) else raw_out or "").strip()
                    method = "custom"
                elif backend == "mlx_whisper_cli":
                    tr_res = transcribe_audio_with_mlx_cli(media_path, title=title, home=home)
                    md = str(tr_res.get("markdown") or "").strip()
                    method = "mlx_whisper_cli"
                else:
                    chunks = _split_to_wav_chunks(media_path, tmp_dir / "chunks")
                    model_name = _whisper_model_name()
                    model = None
                    if backend == "faster_whisper":
                        from faster_whisper import WhisperModel  # type: ignore

                        model = WhisperModel(model_name, device="cpu", compute_type="int8")
                    lines: list[str] = []
                    for idx, chunk in enumerate(chunks):
                        lines.extend(
                            _transcribe_wav_chunk(
                                chunk,
                                backend,
                                idx * AUDIO_CHUNK_SECONDS,
                                model=model,
                                model_name=model_name,
                            )
                        )
                    header = f"# Transcript: {title}\n\n" if title else "# Transcript\n\n"
                    md = (header + "\n".join(lines) + "\n").strip() if lines else ""
                    method = backend
            except Exception as exc:
                reason = redact_error(exc)[:240]
                return {
                    "ok": False,
                    "transcript_status": "caption_only",
                    "method": "error",
                    "chars": 0,
                    "has_keyframes": False,
                    "reason": reason,
                    "message": reason,
                }
    else:
        reason = (resolve_error or "未获取到字幕或可下载音视频直链")[:240]
        return {
            "ok": False,
            "transcript_status": "caption_only",
            "method": "unavailable",
            "chars": 0,
            "has_keyframes": False,
            "reason": reason,
            "message": reason,
        }

    if not md or not is_valid_full_transcript(md):
        return {
            "ok": False,
            "transcript_status": "caption_only",
            "method": method,
            "chars": len(md),
            "has_keyframes": False,
            "reason": "提取到的逐字稿过短或无有效口播内容",
            "message": "提取到的逐字稿过短或无有效口播内容",
        }

    update_radar_video_fields(storage, canon_vk, raw_transcript_md=md)
    return {
        "ok": True,
        "transcript_status": "full",
        "method": method,
        "chars": len(md),
        "has_keyframes": False,
        "reason": "",
        "message": "Transcript saved to radar video.",
    }
