"""Douyin read-only External Connector v1 (bridges official `douyin-open-cli`).

Domain: Open-Core Built-in Connector (Douyin read-only via local douyin-open-cli).
IO: Reads stdin JSON request, invokes local `douyin-open-cli` with shell=False and bounded timeout,
    writes single-line JSON response to stdout. Zero auto-login, zero CAPTCHA bypass, zero cookies.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

PROTOCOL_VERSION = 1
MAX_QR_BYTES = 1024 * 1024
MAX_OUTPUT_BYTES = 10 * 1024 * 1024
CLI_TIMEOUT_SEC = 30.0
DIGITS_RE = re.compile(r"^[0-9]{1,24}$")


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
        "error": {"code": code or "CONNECTOR_ERROR", "message": message[:400], "retryable": retryable},
    }


def _emit(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _find_cli() -> str | None:
    candidates: list[Path] = []
    home = os.environ.get("HOME")
    if home:
        candidates.append(Path(home) / ".local" / "bin" / "douyin-open-cli")
    candidates.extend([Path("/opt/homebrew/bin/douyin-open-cli"), Path("/usr/local/bin/douyin-open-cli")])
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return shutil.which("douyin-open-cli")


def _map_cli_error(value: dict[str, Any]) -> tuple[str, str, bool]:
    raw_code = ""
    err = value.get("error")
    if isinstance(err, dict):
        raw_code = str(err.get("code") or err.get("type") or "").strip().upper()
    if raw_code in ("CAPTCHA_REQUIRED", "VERIFY_REQUIRED"):
        return "CAPTCHA_REQUIRED", "需要平台验证，已暂停。请本人在抖音官方客户端处理。", False
    if raw_code == "RISK_CONTROL":
        return "RISK_CONTROL", "触发平台风控，已暂停。请本人在抖音官方客户端核实。", False
    if raw_code in ("RATE_LIMITED", "QUOTA_EXCEEDED", "TOO_MANY_REQUESTS"):
        return "RATE_LIMITED", "平台限额或触发频率限制，已暂停，请稍后再试。", True
    if raw_code in ("AUTH_REQUIRED", "SCOPE_INSUFFICIENT"):
        return "AUTH_REQUIRED", "抖音官方工具尚未授权或授权已失效，请本人重新扫码授权。", False
    if raw_code in ("AUTH_EXPIRED", "AUTH_REFRESH_FAILED"):
        return "AUTH_EXPIRED", "授权已过期或续期失败，请本人重新扫码。", False
    return "CONNECTOR_ERROR", "抖音官方工具暂未返回可用内容，请检查权限与网络。", True


def _is_own_video_only(envelope: dict[str, Any]) -> bool:
    """Return True when official Douyin video/text rejects third-party videos (err_no=28001007)."""
    data = envelope.get("data")
    if isinstance(data, dict):
        if str(data.get("err_no") or "").strip() == "28001007":
            return True
        if "只能查自己的视频" in str(data.get("err_msg") or ""):
            return True
        inner = data.get("data")
        if isinstance(inner, dict):
            if str(inner.get("err_no") or "").strip() == "28001007":
                return True
            if "只能查自己的视频" in str(inner.get("err_msg") or ""):
                return True
    err = envelope.get("error")
    if isinstance(err, dict):
        msg = str(err.get("message") or "")
        if "28001007" in msg or "只能查自己的视频" in msg:
            return True
    return False


def _run_cli(args: list[str], *, timeout: float = CLI_TIMEOUT_SEC) -> dict[str, Any]:
    cli = _find_cli()
    if not cli:
        raise RuntimeError("CLI_MISSING:未找到本机 douyin-open-cli，请确认已安装。")
    proc = subprocess.Popen(
        [cli, *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
    )
    try:
        stdout_b, _stderr_b = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.wait(timeout=5.0)
        raise RuntimeError("TIMEOUT:douyin-open-cli 调用超时。") from exc
    if len(stdout_b) > MAX_OUTPUT_BYTES:
        raise RuntimeError("CONNECTOR_ERROR:douyin-open-cli 输出超出安全上限。")
    try:
        envelope = json.loads(stdout_b.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        raise RuntimeError("CONNECTOR_ERROR:douyin-open-cli 未返回有效 JSON。") from exc
    if not isinstance(envelope, dict):
        raise RuntimeError("CONNECTOR_ERROR:douyin-open-cli 返回格式异常。")
    if proc.returncode != 0 or envelope.get("ok") is not True:
        if _is_own_video_only(envelope):
            raise RuntimeError("OWN_VIDEO_ONLY:只能查自己的视频")
        code, msg, _ = _map_cli_error(envelope)
        raise RuntimeError(f"{code}:{msg}")
    data = envelope.get("data")
    if isinstance(data, dict):
        for k in ("error_code", "status_code"):
            val = data.get(k)
            if val not in (None, 0, "0"):
                code, msg, _ = _map_cli_error(envelope)
                raise RuntimeError(f"{code}:{msg}")
        inner = data.get("data")
        if isinstance(inner, dict):
            for k in ("error_code", "status_code"):
                val = inner.get(k)
                if val not in (None, 0, "0"):
                    code, msg, _ = _map_cli_error(envelope)
                    raise RuntimeError(f"{code}:{msg}")
    return envelope


def _encode_qr_file(raw_path: str) -> str:
    path = Path(raw_path)
    if not path.is_absolute() or path.is_symlink() or path.suffix.lower() != ".png":
        raise ValueError("二维码路径不可用。")
    st = os.lstat(path)
    if st.st_size <= 0 or st.st_size > MAX_QR_BYTES:
        raise ValueError("二维码文件大小异常。")
    raw = path.read_bytes()
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("二维码不是有效 PNG 图片。")
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def _parse_login(envelope: dict[str, Any], *, begin: bool) -> dict[str, Any]:
    d = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
    status = str(d.get("status") or "").strip().lower()
    expires_at = str(d.get("expires_at") or "").strip()
    cred = str(d.get("credential_status") or "").strip().lower()
    extra_meta: dict[str, Any] = {}
    if expires_at:
        extra_meta["expires_at"] = expires_at
    if cred:
        extra_meta["credential_status"] = cred
    if status == "pending":
        if begin:
            qr_path = d.get("qr_image_path")
            if not isinstance(qr_path, str) or not qr_path.strip():
                raise ValueError("本次授权未返回二维码路径。")
            return {
                "ready": False,
                "pending": True,
                "qr_data_url": _encode_qr_file(qr_path.strip()),
                "message": "请本人扫码，确认后点击「我已完成授权」复查。",
                **extra_meta,
            }
        return {"ready": False, "pending": True, "message": "官方工具仍在等待扫码确认，请稍后复查。", **extra_meta}

    missing = d.get("missing_scopes")
    needs_scope = (isinstance(missing, list) and "user.video.engagement.records" in missing) or (
        d.get("scope_insufficient") is True and missing is None
    )
    if needs_scope or d.get("scope_metadata_missing") is True:
        return {"ready": False, "pending": False, "message": "当前授权缺少收藏读取权限，请本人重新授权。", **extra_meta}

    if d.get("token_expired") is True or cred == "expired" or d.get("logged_in") is False or status in ("expired", "failed", "not_logged_in"):
        return {"ready": False, "pending": False, "message": "尚未登录或授权已失效，请本人扫码。", **extra_meta}

    if d.get("logged_in") is True or status == "success" or cred == "valid":
        raw_oid = d.get("open_id")
        open_id = raw_oid.strip() if isinstance(raw_oid, str) else ""
        out: dict[str, Any] = {"ready": True, "pending": False, "message": "抖音官方工具已授权可读。", **extra_meta}
        if open_id:
            out["account_id"] = open_id
        return out
    raise ValueError("工具未明确返回登录状态，请检查 douyin-open-cli 版本。")


_SELF_OWNER_KEYS = (
    "open_id",
    "openId",
    "account_id",
    "accountId",
    "user_id",
    "userId",
    "self_open_id",
    "self_user_id",
)
_SELF_OWNER_CONTAINERS = (
    "account",
    "profile",
    "current_user",
    "self_user",
    "user_info",
    "userInfo",
    "basicInfo",
    "basic_info",
    "userBasicInfo",
    "user_basic_info",
)


def _extract_response_owner_id(envelope: dict[str, Any]) -> str:
    """Extract self identity strictly from top-level/profile nodes (never from item authors)."""
    outer = envelope.get("data") if isinstance(envelope.get("data"), dict) else None
    inner = outer.get("data") if isinstance(outer, dict) and isinstance(outer.get("data"), dict) else None
    nodes: list[dict[str, Any]] = []
    for base in (envelope, outer, inner):
        if not isinstance(base, dict):
            continue
        nodes.append(base)
        for ck in _SELF_OWNER_CONTAINERS:
            sub = base.get(ck)
            if isinstance(sub, dict):
                nodes.append(sub)

    found: list[str] = []
    for node in nodes:
        for key in _SELF_OWNER_KEYS:
            if key not in node or node[key] is None:
                continue
            val = node[key]
            if not isinstance(val, str):
                raise RuntimeError("ACCOUNT_CHANGED:响应中的本人账号标识格式无效，已拒绝写入以防混号。")
            clean = val.strip()
            if clean and clean not in found:
                found.append(clean)
    if len(found) > 1:
        raise RuntimeError("ACCOUNT_CHANGED:响应内本人账号标识矛盾，已拒绝写入以防混号。")
    return found[0] if found else ""


def _pick_str(obj: dict[str, Any], *keys: str) -> str:
    for key in keys:
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _pick_collect_time(row: dict[str, Any]) -> Any:
    info = row.get("ItemInfo") if isinstance(row.get("ItemInfo"), dict) else {}
    base = info.get("BaseInfo") if isinstance(info.get("BaseInfo"), dict) else {}
    for node in (row, base, info):
        for key in ("collect_time", "CollectTime", "collectTime", "favorite_time", "favoriteTime", "collected_at", "favorited_at"):
            val = node.get(key)
            if val is not None and not isinstance(val, bool) and str(val).strip():
                return val
    return None


def _extract_related_author(row: dict[str, Any], base: dict[str, Any]) -> str:
    """Resolve author nickname from RelatedUserInfo matching BaseInfo.OpenUserId."""
    related = row.get("RelatedUserInfo")
    if not isinstance(related, dict) or not related:
        return ""
    author_open_id = _pick_str(base, "OpenUserId", "open_user_id", "AuthorOpenId")
    first_nick = ""
    for entry in related.values():
        if not isinstance(entry, dict):
            continue
        u_base = entry.get("BaseInfo") if isinstance(entry.get("BaseInfo"), dict) else entry
        nick = _pick_str(u_base, "Nickname", "nickname", "Name", "name")
        if not nick:
            continue
        if not first_nick:
            first_nick = nick
        entry_oid = _pick_str(u_base, "OpenId", "open_id", "OpenUserId")
        if author_open_id and entry_oid == author_open_id:
            return nick
    return first_nick


def _parse_count(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return max(0, int(val))
    s = str(val).strip().replace(",", "").replace(" ", "")
    if not s:
        return None
    m = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(万|亿|w|W|k|K)?\+?", s)
    if not m:
        return None
    num = float(m.group(1))
    unit = (m.group(2) or "").lower()
    if unit in ("万", "w"):
        num *= 10_000
    elif unit == "亿":
        num *= 100_000_000
    elif unit == "k":
        num *= 1_000
    return max(0, int(round(num)))


def _extract_metrics(*nodes: dict[str, Any]) -> dict[str, int]:
    """Extract read-only engagement counters (likes/collects/shares/comments/views)."""
    stat_nodes: list[dict[str, Any]] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        # Real douyin-open-cli favorites put counters under ItemInfo.StatisticsInfo (DiggCountI64 ...).
        for key in ("StatisticsInfo", "statistics_info", "Statistics", "statistics", "Stats", "stats", "interactInfo", "interact_info"):
            sub = node.get(key)
            if isinstance(sub, dict):
                stat_nodes.append(sub)
        stat_nodes.append(node)

    key_map = {
        "likes": ("DiggCountI64", "DiggCount", "digg_count", "LikeCount", "like_count", "likes", "likedCount"),
        "collects": ("CollectCountI64", "CollectCount", "collect_count", "FavoriteCount", "favorite_count", "collects", "collectedCount"),
        "shares": ("ShareCountI64", "ShareCount", "share_count", "shares", "shareCount"),
        "comments": ("CommentCountI64", "CommentCount", "comment_count", "comments", "commentCount", "reply_count"),
        "views": ("PlayCountI64", "PlayCount", "play_count", "ViewCount", "view_count", "views", "readCount"),
    }
    out: dict[str, int] = {}
    for out_key, candidates in key_map.items():
        for node in stat_nodes:
            found = False
            for ck in candidates:
                if ck in node:
                    parsed = _parse_count(node.get(ck))
                    if parsed is not None:
                        out[out_key] = parsed
                        found = True
                        break
            if found:
                break
    return out


def _extract_cover_url(info: dict[str, Any], base: dict[str, Any]) -> str:
    video = info.get("VideoInfo") if isinstance(info.get("VideoInfo"), dict) else {}
    cover = video.get("Cover") if isinstance(video.get("Cover"), dict) else {}
    url_list = cover.get("UrlList")
    if isinstance(url_list, list):
        for candidate in url_list:
            if isinstance(candidate, str) and candidate.strip().startswith(("https://", "http://")):
                return candidate.strip()[:2000]
    raw = _pick_str(base, "cover_url", "CoverUrl")
    return raw[:2000] if raw.startswith(("https://", "http://")) else ""


def _parse_favorite_item(row: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(row, dict):
        return None
    info = row.get("ItemInfo") if isinstance(row.get("ItemInfo"), dict) else row
    base = info.get("BaseInfo") if isinstance(info.get("BaseInfo"), dict) else info
    raw_id = None
    for k in ("Id", "aweme_id", "item_id", "video_id"):
        if base.get(k) is not None:
            raw_id = str(base[k]).strip()
            break
    url = _pick_str(base, "url", "share_url", "link", "video_url")
    if not url and isinstance(info.get("ShareInfo"), dict):
        url = _pick_str(info["ShareInfo"], "Url", "url")
    if raw_id and DIGITS_RE.fullmatch(raw_id):
        url = f"https://www.douyin.com/video/{raw_id}"
        work_key = f"douyin:{raw_id}"
    elif url:
        work_key = url
    else:
        return None

    author = _extract_related_author(row, base) or _pick_str(base, "AuthorName", "author", "nickname", "author_name", "creator")
    if not author and isinstance(info.get("author"), dict):
        author = _pick_str(info["author"], "nickname", "name")
    desc = _pick_str(base, "Desc", "desc")
    caption = _pick_str(base, "Caption", "caption")
    summary_parts: list[str] = []
    for part in (desc, caption):
        if part and part not in summary_parts:
            summary_parts.append(part)
    if not summary_parts:
        fallback_sum = _pick_str(base, "summary")
        if fallback_sum:
            summary_parts.append(fallback_sum)
    full_text = "\n\n".join(summary_parts)
    summary = full_text
    title = _pick_str(base, "ItemTitle", "title", "name")
    if not title and summary:
        title = summary.splitlines()[0][:56]
    # Keep explicit spoken-text fields separate from ordinary Desc/Caption/summary so descriptions never masquerade as transcript.
    spoken_text = _pick_str(base, "high_quality_text", "HighQualityText", "transcript")
    if not spoken_text:
        spoken_text = _pick_str(info, "high_quality_text", "HighQualityText", "transcript")
    if not spoken_text:
        spoken_text = _pick_str(row, "high_quality_text", "HighQualityText", "transcript")
    cover_url = _extract_cover_url(info, base)

    is_numeric_id = bool(raw_id and DIGITS_RE.fullmatch(raw_id))
    # Keep caption/Desc strictly in `summary`; only populate `raw_text` when genuine spoken text is returned,
    # so short video descriptions never masquerade as full transcripts.
    item: dict[str, Any] = {
        "work_key": work_key,
        "url": url,
        "canonical_url": url,
        "platform": "douyin",
        "title": (title or url)[:300],
        "author": author[:120],
        "summary": summary[:1000],
        "raw_text": spoken_text[:120000] if spoken_text else "",
        "needs_detail": False,
    }
    if cover_url:
        item["cover_url"] = cover_url
    metrics = _extract_metrics(info, base, row)
    # Unobtainable counters are explicit None (never a fake 0): the official API often omits PlayCount.
    for mk in ("likes", "collects", "shares", "comments", "views"):
        item[mk] = metrics.get(mk)
    if spoken_text:
        item["transcript_md"] = f"# 逐字稿：{item['title'] or raw_id}\n\n{spoken_text}\n"
    if is_numeric_id:
        item["detail_token"] = raw_id
    # Never borrow BaseInfo.CreateTime (publish time) as collected_at.
    ct = _pick_collect_time(row)
    if ct is not None:
        item["collected_at"] = ct
    return item


def _extract_favorites_response(envelope: dict[str, Any], account_id: str) -> dict[str, Any]:
    resp_owner = _extract_response_owner_id(envelope)
    if resp_owner and account_id and resp_owner != account_id:
        raise RuntimeError("ACCOUNT_CHANGED:抖音收藏响应的本人账号标识与授权账号不一致，已拒绝写入以防混号。")
    outer = envelope.get("data") if isinstance(envelope.get("data"), dict) else envelope
    inner = outer.get("data") if isinstance(outer.get("data"), dict) else outer
    rows: list[Any] | None = None
    for node in (inner, outer, envelope):
        for key in ("Items", "items", "list"):
            if key in node and isinstance(node.get(key), list):
                rows = node[key]
                break
        if rows is not None:
            break
    if rows is None:
        raise RuntimeError("FAV_LIST_MISSING:抖音收藏响应缺少列表字段（Items/items/list），拒绝按空列表处理。")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        parsed = _parse_favorite_item(row)
        if parsed and parsed["work_key"] not in seen:
            seen.add(parsed["work_key"])
            items.append(parsed)
    has_more = bool(inner.get("HasMore") or inner.get("has_more") or inner.get("hasMore") or outer.get("HasMore") or outer.get("has_more"))
    cursor = None
    for node in (inner, outer, envelope):
        for k in ("next_cursor", "nextCursor", "Cursor", "cursor"):
            val = node.get(k)
            if val is not None and str(val).strip() not in ("", "0"):
                cursor = str(val).strip()
                break
        if cursor:
            break
    out: dict[str, Any] = {"items": items, "has_more": has_more, "next_cursor": cursor}
    if items and not any(it.get("collected_at") is not None for it in items):
        # Official Douyin favorites API returns items ordered newest-favorited first without per-item collected_at.
        out["collected_at_supported"] = False
        out["list_order"] = "collected_desc"
    eff_account = resp_owner or account_id
    if eff_account:
        out["account_id"] = eff_account
    return out


def _extract_video_detail(envelope: dict[str, Any], video_id: str, account_id: str) -> dict[str, Any]:
    resp_owner = _extract_response_owner_id(envelope)
    if resp_owner and account_id and resp_owner != account_id:
        raise RuntimeError("ACCOUNT_CHANGED:抖音详情响应的本人账号标识与授权账号不一致，已拒绝写入以防混号。")
    outer = envelope.get("data") if isinstance(envelope.get("data"), dict) else envelope
    inner = outer.get("data") if isinstance(outer.get("data"), dict) else outer
    # Only explicit spoken-text fields become transcript_md; ordinary desc/summary never masquerade as transcripts.
    text = _pick_str(inner, "high_quality_text", "HighQualityText", "text", "transcript")
    if not text:
        text = _pick_str(outer, "high_quality_text", "HighQualityText", "text", "transcript")
    title = _pick_str(inner, "title", "ItemTitle") or _pick_str(outer, "title", "ItemTitle")
    summary = _pick_str(inner, "desc", "Desc", "summary") or _pick_str(outer, "desc", "Desc", "summary")
    author = _pick_str(inner, "author", "AuthorName", "nickname")
    out: dict[str, Any] = {"account_id": resp_owner or account_id}
    if title:
        out["title"] = title[:300]
    if author:
        out["author"] = author[:120]
    if summary:
        out["summary"] = summary[:1000]
    metrics = _extract_metrics(inner, outer)
    for mk, mv in metrics.items():
        out[mk] = mv
    if text:
        out["raw_text"] = text[:120000]
        out["transcript_md"] = f"# 逐字稿：{title or video_id}\n\n{text}\n"
    return out


def _require_douyin_owner() -> str:
    status_env = _run_cli(["auth", "status"])
    login = _parse_login(status_env, begin=False)
    if not login["ready"]:
        raise RuntimeError(f"AUTH_REQUIRED:{login['message']}")
    account_id = str(login.get("account_id") or "").strip()
    if not account_id:
        raise RuntimeError("AUTH_REQUIRED:未能核对抖音本人账号标识（缺少 open_id），已拒绝读取以防混号。")
    return account_id


def handle_request(req: dict[str, Any]) -> dict[str, Any]:
    """Execute one Connector Protocol v1 request dict as a pure, thread-safe function (no stdio mutation)."""
    if not isinstance(req, dict):
        return _respond(False, code="INVALID_REQUEST", message="Request must be a JSON object.", retryable=False)
    try:
        action = str(req.get("action") or "")
        params = req.get("params") if isinstance(req.get("params"), dict) else {}

        if action == "health":
            cli = _find_cli()
            if not cli:
                return _respond(True, data={"available": False, "logged_in": False, "message": "未找到 douyin-open-cli"})
            if params.get("probe_session") is False:
                return _respond(True, data={"available": True, "logged_in": None, "message": "本地 douyin-open-cli 可用（确认后检测登录状态）"})
            env = _run_cli(["auth", "status"])
            login = _parse_login(env, begin=False)
            health_out: dict[str, Any] = {
                "available": True,
                "logged_in": login["ready"],
                "message": login["message"],
            }
            if login.get("account_id"):
                health_out["account_id"] = login["account_id"]
            if login.get("expires_at"):
                health_out["expires_at"] = login["expires_at"]
            if login.get("credential_status"):
                health_out["credential_status"] = login["credential_status"]
            return _respond(True, data=health_out)

        if action == "auth_start":
            env = _run_cli(["auth", "login", "--begin"])
            return _respond(True, data=_parse_login(env, begin=True))

        if action == "auth_poll":
            try:
                status_env = _run_cli(["auth", "status"])
                status_login = _parse_login(status_env, begin=False)
            except Exception as exc:
                code = str(exc).split(":", 1)[0] if ":" in str(exc) else ""
                if code in ("CAPTCHA_REQUIRED", "RISK_CONTROL", "RATE_LIMITED", "ACCOUNT_CHANGED", "CLI_MISSING"):
                    raise
                status_login = {"ready": False}
            if status_login.get("ready") and str(status_login.get("account_id") or "").strip():
                return _respond(
                    True,
                    data={
                        "ready": True,
                        "pending": False,
                        "account_id": str(status_login["account_id"]).strip(),
                        "logged_in": True,
                        "message": "抖音已授权",
                    },
                )
            env = _run_cli(["auth", "login", "--complete"])
            return _respond(True, data=_parse_login(env, begin=False))

        if action == "list_favorites":
            pre_account = _require_douyin_owner()
            cursor = params.get("cursor")
            mode = str(params.get("mode") or "recent")
            since_us = params.get("since_us")
            count = "30" if cursor else "15"
            args = ["user", "favorites", "--count", count]
            if cursor is not None and str(cursor).strip().isdigit():
                args.extend(["--max-time", str(cursor).strip()])
            if mode == "recent" and isinstance(since_us, int) and since_us > 0:
                if cursor is None or (str(cursor).strip().isdigit() and int(str(cursor).strip()) > since_us):
                    args.extend(["--min-time", str(since_us)])
            fav_env = _run_cli(args)
            resp_account = _extract_response_owner_id(fav_env)
            if resp_account:
                if resp_account != pre_account:
                    raise RuntimeError("ACCOUNT_CHANGED:抖音收藏响应的本人账号标识与授权账号不一致，已拒绝写入以防混号。")
            else:
                post_account = _require_douyin_owner()
                if post_account != pre_account:
                    raise RuntimeError("ACCOUNT_CHANGED:请求前后检测到抖音账号变化，已拒绝写入以防混号。")
            return _respond(True, data=_extract_favorites_response(fav_env, pre_account))

        if action == "fetch_detail":
            vid = str(params.get("detail_token") or "").strip()
            if not vid:
                wk = str(params.get("work_key") or "")
                if wk.startswith("douyin:"):
                    vid = wk.split(":", 1)[1]
            if not DIGITS_RE.fullmatch(vid):
                return _respond(False, code="INVALID_VIDEO_ID", message="缺少有效抖音作品编号。", retryable=False)
            pre_account = _require_douyin_owner()
            try:
                env = _run_cli(["video", "text", "--video-id", vid])
            except RuntimeError as exc:
                msg = str(exc)
                if msg.startswith("OWN_VIDEO_ONLY:") or "28001007" in msg or "只能查自己的视频" in msg:
                    return _respond(True, data={"unsupported_detail": True, "account_id": pre_account})
                raise
            resp_account = _extract_response_owner_id(env)
            if resp_account:
                if resp_account != pre_account:
                    raise RuntimeError("ACCOUNT_CHANGED:抖音详情响应的本人账号标识与授权账号不一致，已拒绝写入以防混号。")
            else:
                post_account = _require_douyin_owner()
                if post_account != pre_account:
                    raise RuntimeError("ACCOUNT_CHANGED:请求前后检测到抖音账号变化，已拒绝写入以防混号。")
            return _respond(True, data=_extract_video_detail(env, vid, pre_account))

        return _respond(False, code="UNKNOWN_ACTION", message=f"Unsupported action: {action}", retryable=False)
    except Exception as exc:
        text = str(exc)
        if ":" in text and text.split(":", 1)[0].isupper():
            code, _, msg = text.partition(":")
            return _respond(
                False,
                code=code,
                message=msg,
                retryable=(code not in ("CAPTCHA_REQUIRED", "RISK_CONTROL", "AUTH_REQUIRED", "AUTH_EXPIRED", "CLI_MISSING", "ACCOUNT_CHANGED", "FAV_LIST_MISSING")),
            )
        return _respond(False, code="CONNECTOR_ERROR", message=text or "Douyin connector failure")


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
