"""Local CLI diagnostics and MCP client configuration.

Domain: First-run setup. IO: Probe local tools, SQLite and loopback. Never edit client files.
Docs: README.md and README.zh-CN.md.
"""

from __future__ import annotations

import codecs
import contextlib
import importlib.util
import json
import ntpath
import os
import platform
import shutil
import socket
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

from favbrain.config import AppConfig, DEFAULT_PORT


def _probe_database(path: Path) -> dict[str, Any]:
    """Probe a real DB without writing rows, or test its nearest existing parent before init."""
    result: dict[str, Any] = {"path": str(path), "exists": path.exists(), "readable": False, "writable": False}
    try:
        if path.exists():
            with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                db.execute("PRAGMA schema_version").fetchone()
                result["readable"] = True
            with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1)) as db:
                db.execute("BEGIN IMMEDIATE")
                db.rollback()
                result["writable"] = True
        else:
            parent = next(p for p in path.parents if p.exists())
            with tempfile.TemporaryFile(dir=parent) as probe:
                probe.write(b"test")
                probe.seek(0)
                result["readable"] = probe.read() == b"test"
                result["writable"] = True
    except (OSError, sqlite3.Error, StopIteration) as exc:
        result["error"] = str(exc)
    return result


def _is_utf8(encoding: str) -> bool:
    try:
        return codecs.lookup(encoding).name == "utf-8"
    except LookupError:
        return False


def doctor(config: AppConfig) -> dict[str, Any]:
    system = platform.system()
    encodings = {name: getattr(getattr(sys, name), "encoding", None) or "unknown"
                 for name in ("stdin", "stdout", "stderr")}
    tools = {name: bool(shutil.which(name)) for name in ("yt-dlp", "ffmpeg", "ffprobe")}
    for name in ("mlx-whisper", "faster-whisper"):
        tools[name] = importlib.util.find_spec(name.replace("-", "_")) is not None
    database = _probe_database(config.db_path)
    try:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", DEFAULT_PORT))
        available = True
    except OSError:
        available = False
    fixes = []
    if not database["writable"] or not database["readable"]:
        fixes.append("Choose a writable local folder with clipbrain --data-dir <folder> init")
    if not all(map(_is_utf8, encodings.values())):
        fixes.append("python -X utf8 -m favbrain doctor")
    if not available:
        fixes.append(f"clipbrain serve --port {DEFAULT_PORT + 1}")
    if not tools["ffmpeg"] or not tools["ffprobe"]:
        fixes.append({"Darwin": "brew install ffmpeg", "Windows": "winget install Gyan.FFmpeg"}.get(
            system, "Install ffmpeg with your package manager (Debian/Ubuntu: sudo apt install ffmpeg)"))
    if not tools["yt-dlp"]:
        fixes.append({"Darwin": "brew install yt-dlp", "Windows": "winget install yt-dlp.yt-dlp"}.get(
            system, "python3 -m pip install yt-dlp"))
    if not tools["mlx-whisper"] and not tools["faster-whisper"]:
        pkg = "mlx-whisper" if system == "Darwin" and platform.machine() == "arm64" else "faster-whisper"
        fixes.append(f'{"python" if system == "Windows" else "python3"} -m pip install {pkg}')
    return {
        "os": system,
        "python": {"version": platform.python_version(), "supported": sys.version_info >= (3, 11)},
        "stdio": {"encodings": encodings, "utf8": all(map(_is_utf8, encodings.values()))},
        "database": database,
        "tools": tools,
        "port": {"number": DEFAULT_PORT, "available": available},
        "fixes": fixes,
    }


def format_doctor(report: dict[str, Any]) -> str:
    db, port = report["database"], report["port"]
    lines = [
        f"{report['os']} · Python {report['python']['version']} · UTF-8 stdio {report['stdio']['utf8']}",
        f"Database {db['path']} · read {db['readable']} · write {db['writable']}",
        f"Port {port['number']} · {'available' if port['available'] else 'busy or unavailable'}",
    ]
    if db.get("error"):
        lines.append(db["error"])
    lines.append("Optional media tools")
    lines.extend(f"  {name} · {'found' if found else 'missing'}" for name, found in report["tools"].items())
    if report["fixes"]:
        lines.append("Suggested fixes (media tools are optional)")
        lines.extend(f"  {cmd}" for cmd in report["fixes"])
    return "\n".join(lines)


def mcp_config(config: AppConfig, client: str, *, allow_write: bool, toml: bool = False) -> str:
    """Keep a venv's Python symlink intact. Escape Windows paths via JSON, including TOML strings."""
    command = shutil.which("clipbrain") or shutil.which("favbrain")
    args: list[str] = []
    env = {}
    if not command:
        command = sys.executable
        if not getattr(sys, "frozen", False):
            args.extend(["-m", "favbrain"])
        # A host launched outside an uninstalled checkout must still find the package.
        root = Path(__file__).resolve().parent.parent
        if (root / "pyproject.toml").is_file():
            env["PYTHONPATH"] = str(root)
    if not (os.path.isabs(command) or ntpath.isabs(command)):
        command = os.path.abspath(command)
    args.extend(["--data-dir", str(config.data_dir), "mcp"])
    if allow_write:
        args.append("--allow-write")
    if toml:
        if client != "codex":
            raise ValueError("--toml is only supported for --client codex")
        output = (
            f"[mcp_servers.clipbrain]\ncommand = {json.dumps(command, ensure_ascii=False)}\n"
            f"args = {json.dumps(args, ensure_ascii=False)}"
        )
        if env:
            output += f'\nenv = {{ PYTHONPATH = {json.dumps(env["PYTHONPATH"], ensure_ascii=False)} }}'
        return output
    key = "mcp_servers" if client == "codex" else "mcpServers"
    spec = {"command": command, "args": args}
    if env:
        spec["env"] = env
    return json.dumps({key: {"clipbrain": spec}}, ensure_ascii=False, indent=2)
