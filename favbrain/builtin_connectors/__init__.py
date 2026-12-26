"""Built-in read-only platform connectors shipped inside the open-source iClip Core.

Domain: Open-Core Built-in Connectors (Douyin, Xiaohongshu, Bilibili, X/Twitter, GitHub, YouTube)
IO: Provides manifest SSOT and in-process request dispatch for frozen desktop bundles.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

BUILTIN_CONNECTOR_MODULES: dict[str, str] = {
    "douyin-open-cli": "favbrain.builtin_connectors.douyin.connector",
    "xiaohongshu-mcp-ro": "favbrain.builtin_connectors.xiaohongshu.connector",
    "bilibili-public-cc": "favbrain.builtin_connectors.bilibili.connector",
    "x-bookmarks-ro": "favbrain.builtin_connectors.x.connector",
    "github-stars": "favbrain.builtin_connectors.github.connector",
    "youtube-playlist-ro": "favbrain.builtin_connectors.youtube.connector",
}

BUILTIN_CONNECTOR_DIRS: dict[str, str] = {
    "douyin-open-cli": "douyin",
    "xiaohongshu-mcp-ro": "xiaohongshu",
    "bilibili-public-cc": "bilibili",
    "x-bookmarks-ro": "x",
    "github-stars": "github",
    "youtube-playlist-ro": "youtube",
}

BUILTIN_CONNECTOR_MANIFESTS: dict[str, dict[str, Any]] = {
    "douyin-open-cli": {
        "protocol_version": 1,
        "id": "douyin-open-cli",
        "name": "抖音",
        "platform": "douyin",
        "version": "1.1.0",
        "description": "同步你的抖音收藏视频与口播文字（配合本地 douyin-open-cli）",
        "read_only": True,
        "entrypoint": "connector.py",
        "interpreter": "python3",
        "args": [],
        "capabilities": ["health", "auth", "list_favorites", "fetch_detail"],
        "auth_mode": "cli",
        "requires_consent_ack": False,
        "consent_label": "",
        "rate_limit": {
            "min_interval_sec": 2.2,
            "max_interval_sec": 3.8,
            "action_cooldown_sec": 0.0,
            "daily_quota": 200,
            "max_consecutive_errors": 3,
            "pause_minutes": 30,
            "default_poll_interval_sec": 900,
        },
        "settings_schema": [],
    },
    "xiaohongshu-mcp-ro": {
        "protocol_version": 1,
        "id": "xiaohongshu-mcp-ro",
        "name": "小红书",
        "platform": "xiaohongshu",
        "version": "1.1.0",
        "description": "同步小红书收藏笔记（建议使用不发稿调研小号）",
        "read_only": True,
        "entrypoint": "connector.py",
        "interpreter": "python3",
        "args": [],
        "capabilities": ["health", "auth", "list_favorites", "fetch_detail"],
        "auth_mode": "qr",
        "requires_consent_ack": False,
        "consent_label": "",
        "rate_limit": {
            "min_interval_sec": 3.2,
            "max_interval_sec": 5.2,
            "action_cooldown_sec": 45.0,
            "daily_quota": 12,
            "max_consecutive_errors": 3,
            "pause_minutes": 30,
            "default_poll_interval_sec": 10800,
        },
        "settings_schema": [
            {
                "key": "endpoint_port",
                "label": "端口设置",
                "type": "integer",
                "default": 18060,
                "min": 1024,
                "max": 65535,
            }
        ],
    },
    "bilibili-public-cc": {
        "protocol_version": 1,
        "id": "bilibili-public-cc",
        "name": "B 站",
        "platform": "bilibili",
        "version": "1.1.0",
        "description": "粘贴视频链接一键导入正文与 CC 字幕（免登录公开元数据）",
        "read_only": True,
        "entrypoint": "connector.py",
        "interpreter": "python3",
        "args": [],
        "capabilities": ["health", "fetch_detail"],
        "auth_mode": "none",
        "requires_consent_ack": False,
        "consent_label": "",
        "rate_limit": {
            "min_interval_sec": 1.2,
            "max_interval_sec": 2.2,
            "action_cooldown_sec": 0.0,
            "daily_quota": 200,
            "max_consecutive_errors": 3,
            "pause_minutes": 30,
            "default_poll_interval_sec": 3600,
        },
        "settings_schema": [],
    },
    "x-bookmarks-ro": {
        "protocol_version": 1,
        "id": "x-bookmarks-ro",
        "name": "X (Twitter) 点赞与书签",
        "platform": "x",
        "version": "1.2.0",
        "description": "免付费同步 X (Twitter) 红心点赞与私人书签（支持 Cookie / bird CLI + FxTwitter 免费展开）",
        "read_only": True,
        "entrypoint": "connector.py",
        "interpreter": "python3",
        "args": [],
        "capabilities": ["health", "auth", "list_favorites", "fetch_detail"],
        "auth_mode": "cli",
        "requires_consent_ack": False,
        "consent_label": "",
        "rate_limit": {
            "min_interval_sec": 2.2,
            "max_interval_sec": 3.8,
            "action_cooldown_sec": 0.0,
            "daily_quota": 200,
            "max_consecutive_errors": 3,
            "pause_minutes": 30,
            "default_poll_interval_sec": 1800,
        },
        "settings_schema": [
            {
                "key": "sync_mode",
                "label": "同步范围：红心点赞 + 书签 / 仅红心点赞 / 仅书签",
                "type": "string",
                "default": "both",
                "choices": ["both", "likes", "bookmarks"],
            }
        ],
    },
    "github-stars": {
        "protocol_version": 1,
        "id": "github-stars",
        "name": "GitHub",
        "platform": "github",
        "version": "1.0.0",
        "description": "通过本机官方 gh CLI 只读同步你的 GitHub Star 仓库与完整 README",
        "read_only": True,
        "entrypoint": "connector.py",
        "interpreter": "python3",
        "args": [],
        "capabilities": ["health", "auth", "list_favorites", "fetch_detail"],
        "auth_mode": "cli",
        "requires_consent_ack": False,
        "consent_label": "",
        "rate_limit": {
            "min_interval_sec": 1.0,
            "max_interval_sec": 2.0,
            "action_cooldown_sec": 0.0,
            "daily_quota": 200,
            "max_consecutive_errors": 3,
            "pause_minutes": 30,
            "default_poll_interval_sec": 3600,
        },
        "settings_schema": [],
    },
    "youtube-playlist-ro": {
        "protocol_version": 1,
        "id": "youtube-playlist-ro",
        "name": "YouTube 播放列表",
        "platform": "youtube",
        "version": "1.0.0",
        "description": "免登录同步 YouTube 公开或不列出（Unlisted）播放列表，长播客优先提取官方字幕与章节（零 Cookie）",
        "read_only": True,
        "entrypoint": "connector.py",
        "interpreter": "python3",
        "args": [],
        "capabilities": ["health", "list_favorites", "fetch_detail"],
        "auth_mode": "none",
        "requires_consent_ack": False,
        "consent_label": "",
        "rate_limit": {
            "min_interval_sec": 1.2,
            "max_interval_sec": 2.2,
            "action_cooldown_sec": 0.0,
            "daily_quota": 200,
            "max_consecutive_errors": 3,
            "pause_minutes": 30,
            "default_poll_interval_sec": 3600,
        },
        "settings_schema": [
            {
                "key": "playlist_urls",
                "label": "播放列表链接或 ID（公开 / 不列出 Unlisted，支持多个，逗号或换行分隔）",
                "type": "string",
                "default": "",
                "max_length": 4000,
                "multiline": True,
                "placeholder": "https://www.youtube.com/playlist?list=PL...（支持多个，换行或逗号分隔）",
            }
        ],
    },
}

BUILTIN_CONNECTOR_IDS: tuple[str, ...] = tuple(BUILTIN_CONNECTOR_MANIFESTS.keys())


def builtin_root_dir() -> Path:
    """Resolve the built-in connectors root directory cleanly for source and frozen bundles."""
    return Path(__file__).resolve().parent


def run_builtin_connector(connector_id: str, request: dict[str, Any]) -> dict[str, Any]:
    """Execute a built-in connector request in-process (used in frozen desktop bundles)."""
    module_name = BUILTIN_CONNECTOR_MODULES.get(connector_id)
    if not module_name:
        return {
            "ok": False,
            "error": {
                "code": "CONNECTOR_ERROR",
                "message": f"Unknown built-in connector: {connector_id}",
                "retryable": False,
            },
        }
    mod = importlib.import_module(module_name)
    handler = getattr(mod, "handle_request", None)
    if not callable(handler):
        return {
            "ok": False,
            "error": {
                "code": "CONNECTOR_ERROR",
                "message": f"Built-in connector {connector_id} missing handle_request()",
                "retryable": False,
            },
        }
    return handler(request)
