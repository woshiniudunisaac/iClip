"""X (Twitter) read-only External Connector v1 (free Likes + Bookmarks dual-source sync + FxTwitter deep expand).

Domain: Open-Core Built-in Connector (X/Twitter read-only likes & bookmarks + FxTwitter deep expand).
IO: Reads optional local cookie session from ~/.config/iclip/x_auth.json (chmod 600, zero Keychain
    prompts), prefers @steipete/bird CLI if installed or falls back to pure-Python X Web GraphQL
    Likes/Bookmarks/Viewer read-only GETs, and enriches single tweets via free api.fxtwitter.com plus
    SSRF-guarded 1-hop external link summaries. Writes single-line JSON to stdout.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import html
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
import stat
import subprocess
import sys
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

PROTOCOL_VERSION = 1
AUTH_REL_PATH = Path(".config") / "iclip" / "x_auth.json"

# Standard public X web-client bearer token (hardcoded in X's public PWA bundles).
PUBLIC_BEARER_TOKEN = (
    "AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs"
    "%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"
)
DEFAULT_BOOKMARKS_QUERY_ID = "-o3LMml9J5Q8INq3-2dxlw"
LIKES_QUERY_ID = "T3d9dQSqYsXq277yhUgNJQ"
DEFAULT_LIKES_QUERY_ID = LIKES_QUERY_ID
DEFAULT_VIEWER_QUERY_ID = "k3027HdkVqbuDPpdoniLKA"
VALID_SYNC_MODES = frozenset(("both", "likes", "bookmarks"))
DEFAULT_SYNC_MODE = "both"
X_HOST = "x.com"
X_API_HOST = "api.x.com"
FXTWITTER_HOST = "api.fxtwitter.com"

BOOKMARKS_FEATURES: dict[str, bool] = {
    "rweb_tipjar_consumption_enabled": True,
    "responsive_web_graphql_exclude_directive_enabled": True,
    "verified_phone_label_enabled": False,
    "creator_subscriptions_tweet_preview_api_enabled": True,
    "responsive_web_graphql_timeline_navigation_enabled": True,
    "responsive_web_graphql_skip_user_profile_image_extensions_enabled": False,
    "communities_web_enable_tweet_community_results_fetch": True,
    "c9s_tweet_anatomy_moderator_badge_enabled": True,
    "articles_preview_enabled": True,
    "responsive_web_edit_tweet_api_enabled": True,
    "graphql_is_translatable_rweb_tweet_is_translatable_enabled": True,
    "view_counts_everywhere_api_enabled": True,
    "longform_notetweets_consumption_enabled": True,
    "responsive_web_twitter_article_tweet_consumption_enabled": True,
    "tweet_awards_web_tipping_enabled": False,
    "creator_subscriptions_quote_tweet_preview_enabled": False,
    "freedom_of_speech_not_reach_fetch_enabled": True,
    "standardized_nudges_misinfo": True,
    "tweet_with_visibility_results_prefer_gql_limited_actions_policy_enabled": True,
    "rweb_video_timestamps_enabled": True,
    "longform_notetweets_rich_text_read_enabled": True,
    "longform_notetweets_inline_media_enabled": True,
    "responsive_web_enhance_cards_enabled": False,
    "graphql_timeline_v2_bookmark_timeline": True,
    "profile_label_improvements_pcf_label_in_post_enabled": True,
    "rweb_video_screen_enabled": False,
    "responsive_web_twitter_article_notes_tab_enabled": True,
    "responsive_web_twitter_article_plain_text_enabled": True,
    "premium_content_api_read_enabled": False,
    "payments_enabled": False,
    "responsive_web_grok_analyze_button_fetch_trends_enabled": False,
    "responsive_web_grok_analyze_post_followups_enabled": True,
    "responsive_web_jetfuel_frame": False,
    "responsive_web_grok_share_attachment_enabled": True,
    "responsive_web_grok_show_grok_translated_post": False,
    "responsive_web_grok_analysis_button_from_backend": False,
    "responsive_web_grok_image_annotation_enabled": True,
    "responsive_web_grok_imagine_annotation_enabled": True,
    "responsive_web_grok_community_note_auto_translation_is_enabled": False,
}

LIKES_FEATURES: dict[str, bool] = {
    **BOOKMARKS_FEATURES,
    "responsive_web_profile_redirect_enabled": False,
}

VIEWER_FEATURES: dict[str, bool] = {
    "hidden_profile_subscriptions_enabled": True,
    "rweb_tipjar_consumption_enabled": True,
    "responsive_web_graphql_exclude_directive_enabled": True,
    "verified_phone_label_enabled": False,
    "subscriptions_verification_info_is_identity_verified_enabled": True,
    "subscriptions_verification_info_verified_since_enabled": True,
    "highlights_tweets_tab_ranking_enabled": True,
    "responsive_web_twitter_article_notes_tab_enabled": True,
    "subscriptions_feature_can_gift_premium": True,
    "creator_subscriptions_tweet_preview_api_enabled": True,
    "responsive_web_graphql_skip_user_profile_image_extensions_enabled": False,
    "responsive_web_graphql_timeline_navigation_enabled": True,
}

CALL_GAP_RANGE_SEC = (2.2, 3.8)
CALL_GAP_ENV = "ICLIP_X_CALL_GAP_SEC"
CLI_TIMEOUT_SEC = 30.0
HTTP_TIMEOUT_SEC = 15.0
LINK_TIMEOUT_SEC = 5.0
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
MAX_DETAIL_BYTES = 5 * 1024 * 1024
MAX_LINK_BYTES = 512 * 1024
MAX_EXTERNAL_LINKS_ENRICH = 2
DEFAULT_BOOKMARKS_COUNT = 20

TWEET_ID_RE = re.compile(r"^[0-9]{1,24}$")
SCREEN_NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,32}$")
X_STATUS_URL_RE = re.compile(
    r"https?://(?:www\.|mobile\.)?(?:x|twitter|fxtwitter|vxtwitter|fixupx)\.com/"
    r"(?:[A-Za-z0-9_]+|i/web|i)/status/([0-9]{1,24})",
    re.IGNORECASE,
)
HTML_TITLE_RE = re.compile(r"<title[^>]*>([\s\S]*?)</title>", re.IGNORECASE)
META_DESC_RE = re.compile(
    r"""<meta[^>]+(?:name|property)=["'](?:description|og:description|twitter:description)["'][^>]+content=["']([^"']+)["']""",
    re.IGNORECASE,
)
META_DESC_REV_RE = re.compile(
    r"""<meta[^>]+content=["']([^"']+)["'][^>]+(?:name|property)=["'](?:description|og:description|twitter:description)["']""",
    re.IGNORECASE,
)
TAG_STRIP_RE = re.compile(r"<[^>]+>")
FAKE_IP_NETWORK = ipaddress.ip_network("198.18.0.0/15")
_LOCAL_SUFFIXES = (".local", ".internal", ".localhost", ".home.arpa", ".lan")
_X_INTERNAL_HOSTS = frozenset(("x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com", "mobile.x.com", "t.co", "pic.twitter.com", "pic.x.com"))
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _auth_path() -> Path:
    return Path.home() / AUTH_REL_PATH


def _setup_guide(auth_path: Path | None = None) -> str:
    target = auth_path or _auth_path()
    script_path = Path(__file__).resolve()
    return (
        "请在已登录 x.com 的浏览器按 F12 -> Application/Storage -> Cookies -> https://x.com，"
        f"复制 auth_token 与 ct0，然后执行：\n"
        f"python3 -m favbrain.builtin_connectors.x.connector save-cookie --auth-token '<AUTH_TOKEN>' --ct0 '<CT0>'\n"
        f"（或将 JSON 写入 {target} 并执行 chmod 600 {target}）"
    )


def _redact_secrets(text: str, *secrets: str) -> str:
    out = str(text or "")
    for sec in secrets:
        clean = str(sec or "").strip()
        if len(clean) >= 4 and clean in out:
            out = out.replace(clean, "***")
    out = re.sub(r"(?i)(auth_token|ct0|authorization|cookie)\s*[:=]\s*[^\s,;\"']+", r"\1=***", out)
    return out


def _respond(
    ok: bool,
    *,
    data: dict[str, Any] | None = None,
    code: str = "",
    message: str = "",
    retryable: bool = True,
    secrets: tuple[str, ...] = (),
) -> dict[str, Any]:
    if ok:
        return {"ok": True, "data": data or {}}
    safe_msg = _redact_secrets(message, *secrets)[:400]
    return {"ok": False, "error": {"code": code or "CONNECTOR_ERROR", "message": safe_msg, "retryable": retryable}}


def _emit(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _call_gap_sleep() -> None:
    raw = os.environ.get(CALL_GAP_ENV, "").strip()
    lo, hi = CALL_GAP_RANGE_SEC
    if raw:
        try:
            if "," in raw:
                p0, p1 = raw.split(",", 1)
                lo, hi = max(0.0, float(p0)), max(0.0, float(p1))
            else:
                v = max(0.0, float(raw))
                lo, hi = v, v
        except ValueError:
            lo, hi = CALL_GAP_RANGE_SEC
    if hi < lo:
        hi = lo
    if hi > 0:
        time.sleep(random.uniform(lo, hi))


def _validate_cookie_value(raw: Any, label: str) -> str:
    if not isinstance(raw, str):
        raise ValueError(f"{label} 必须是非空字符串。")
    val = raw.strip()
    if not val or len(val) > 1024:
        raise ValueError(f"{label} 长度无效。")
    if any(ord(ch) < 33 or ord(ch) == 127 or ch in (";", ",", '"', "'") for ch in val):
        raise ValueError(f"{label} 含非法字符（禁止空白、控制字符或分号）。")
    return val


def _read_auth_config(auth_path: Path | None = None) -> dict[str, Any] | None:
    path = auth_path or _auth_path()
    parent = path.parent
    if parent.is_symlink() or path.is_symlink():
        raise RuntimeError("AUTH_REQUIRED:X 登录态路径不得为软链接，请检查 ~/.config/iclip/x_auth.json。")
    if not path.exists():
        return None
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise RuntimeError("AUTH_REQUIRED:X 登录态文件不是普通文件。")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("AUTH_REQUIRED:X 登录态文件无法解析，请重新运行 save-cookie。") from exc
    if not isinstance(data, dict):
        raise RuntimeError("AUTH_REQUIRED:X 登录态文件格式必须是 JSON 对象。")
    auth_token = str(data.get("auth_token") or "").strip()
    ct0 = str(data.get("ct0") or "").strip()
    if not auth_token or not ct0:
        raise RuntimeError(f"AUTH_REQUIRED:X 登录态缺少 auth_token 或 ct0。\n{_setup_guide(path)}")
    try:
        auth_token = _validate_cookie_value(auth_token, "auth_token")
        ct0 = _validate_cookie_value(ct0, "ct0")
    except ValueError as exc:
        raise RuntimeError(f"AUTH_REQUIRED:{exc}") from exc
    out = dict(data)
    out["auth_token"] = auth_token
    out["ct0"] = ct0
    return out


def _write_auth_config_atomic(payload: dict[str, Any], auth_path: Path | None = None) -> Path:
    path = auth_path or _auth_path()
    parent = path.parent
    if parent.is_symlink() or path.is_symlink():
        raise RuntimeError("CONNECTOR_ERROR:拒绝写入软链接路径 ~/.config/iclip/x_auth.json。")
    if not parent.exists():
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(parent, 0o700)
    tmp_path = parent / f".{path.name}.tmp.{os.getpid()}"
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(tmp_path, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, path)
        os.chmod(path, 0o600)
    except Exception:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
    return path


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
        raise RuntimeError("CONNECTOR_ERROR:域名解析为空。")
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
    raise RuntimeError(f"UNAVAILABLE:{last_exc or '连接失败'}")


def _https_get_raw(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    allow_hosts: set[str] | None = None,
    timeout: float = HTTP_TIMEOUT_SEC,
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> tuple[int, str, str]:
    """Perform SSRF-pinned HTTPS GET without following redirects; returns (status, content_type, text)."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or any(ord(c) < 32 or c.isspace() for c in url):
        raise RuntimeError("URL_BLOCKED:非法 HTTPS 请求地址。")
    if allow_hosts is not None and host not in allow_hosts:
        raise RuntimeError("HOST_BLOCKED:目标域名不在允许列表中。")

    req_headers = {"User-Agent": _USER_AGENT, "Accept": "application/json,text/html;q=0.8,*/*;q=0.5"}
    if headers:
        req_headers.update(headers)
    ctx = ssl.create_default_context()
    port = parts.port or 443
    conn = http.client.HTTPSConnection(host, port=port, timeout=timeout, context=ctx)
    conn._create_connection = _public_socket  # type: ignore[method-assign]
    try:
        target = (parts.path or "/") + ("?" + parts.query if parts.query else "")
        conn.request("GET", target, headers=req_headers)
        resp = conn.getresponse()
        body = resp.read(max_bytes + 1)
        if len(body) > max_bytes:
            raise RuntimeError("CONNECTOR_ERROR:响应体超出安全大小上限。")
        ctype = str(resp.getheader("Content-Type") or "")
        return int(resp.status), ctype, body.decode("utf-8", errors="replace")
    except TimeoutError as exc:
        raise RuntimeError("TIMEOUT:X 网络请求超时。") from exc
    except OSError as exc:
        raise RuntimeError(f"UNAVAILABLE:网络请求失败：{exc}") from exc
    finally:
        conn.close()


def _find_bird() -> str | None:
    candidates: list[Path] = []
    home = os.environ.get("HOME")
    if home:
        candidates.append(Path(home) / ".local" / "bin" / "bird")
    candidates.extend([Path("/opt/homebrew/bin/bird"), Path("/usr/local/bin/bird")])
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return shutil.which("bird")


def _classify_auth_or_rate_error(status: int, text: str) -> tuple[str, str, bool]:
    low = (text or "").lower()
    if status == 429 or "rate limit" in low or "too many requests" in low or "code 88" in low or '"code":88' in low:
        return "RATE_LIMITED", "X 触发请求频率限制（429），已暂停同步，请稍后再试。", True
    if (
        status in (401, 403)
        or "unauthorized" in low
        or "not logged in" in low
        or "no cookies" in low
        or "missing auth_token" in low
        or "missing ct0" in low
        or "could not authenticate" in low
        or "bad authentication" in low
        or "invalid or expired token" in low
        or "csrf" in low
    ):
        return "AUTH_REQUIRED", f"X 登录态缺失或已过期，请重新配置。\n{_setup_guide()}", False
    if "challenge" in low or "captcha" in low or "arkose" in low:
        return "CAPTCHA_REQUIRED", "X 要求本人完成人机验证，已暂停，请在浏览器登录后更新 Cookie。", False
    if "suspended" in low or "locked" in low:
        return "RISK_CONTROL", "X 账号触发风控或受限，已暂停同步。", False
    return "CONNECTOR_ERROR", "X 书签接口暂未返回可用数据，请检查网络或切换登录态。", True


def _run_bird(args: list[str], auth_cfg: dict[str, Any] | None, *, timeout: float = CLI_TIMEOUT_SEC) -> Any:
    bird_bin = _find_bird()
    if not bird_bin:
        raise RuntimeError("CLI_MISSING:未找到本机 bird CLI。")
    env: dict[str, str] = {}
    for key in ("HOME", "LANG", "LC_ALL", "TMPDIR", "PATH", "SSL_CERT_FILE"):
        val = os.environ.get(key)
        if val:
            env[key] = val
    secrets: list[str] = []
    if auth_cfg:
        tok = str(auth_cfg.get("auth_token") or "").strip()
        ct0 = str(auth_cfg.get("ct0") or "").strip()
        if tok and ct0:
            env["AUTH_TOKEN"] = tok
            env["CT0"] = ct0
            env["TWITTER_AUTH_TOKEN"] = tok
            env["TWITTER_CT0"] = ct0
            secrets.extend([tok, ct0])

    proc = subprocess.Popen(
        [bird_bin, *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        shell=False,
    )
    try:
        stdout_b, stderr_b = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.wait(timeout=5.0)
        raise RuntimeError("TIMEOUT:bird CLI 调用超时。") from exc
    if len(stdout_b) > MAX_RESPONSE_BYTES:
        raise RuntimeError("CONNECTOR_ERROR:bird CLI 输出超出安全上限。")

    stdout_txt = stdout_b.decode("utf-8", errors="replace").strip()
    stderr_txt = stderr_b.decode("utf-8", errors="replace").strip()
    if proc.returncode != 0:
        code, msg, _ = _classify_auth_or_rate_error(0, f"{stderr_txt}\n{stdout_txt}")
        raise RuntimeError(f"{code}:{_redact_secrets(msg, *secrets)}")
    if not stdout_txt:
        raise RuntimeError("CONNECTOR_ERROR:bird CLI 返回空内容。")
    try:
        parsed = json.loads(stdout_txt)
    except json.JSONDecodeError as exc:
        code, msg, _ = _classify_auth_or_rate_error(0, stdout_txt)
        if code != "CONNECTOR_ERROR":
            raise RuntimeError(f"{code}:{_redact_secrets(msg, *secrets)}") from exc
        raise RuntimeError("CONNECTOR_ERROR:bird CLI 未返回有效 JSON。") from exc
    return parsed


def _graphql_get(
    operation: str,
    query_id: str,
    variables: dict[str, Any],
    features: dict[str, bool],
    auth_cfg: dict[str, Any],
) -> dict[str, Any]:
    auth_token = str(auth_cfg.get("auth_token") or "").strip()
    ct0 = str(auth_cfg.get("ct0") or "").strip()
    if not auth_token or not ct0:
        raise RuntimeError(f"AUTH_REQUIRED:缺少 X auth_token/ct0。\n{_setup_guide()}")
    query = urlencode(
        {
            "variables": json.dumps(variables, separators=(",", ":")),
            "features": json.dumps(features, separators=(",", ":")),
        }
    )
    url = f"https://{X_HOST}/i/api/graphql/{query_id}/{operation}?{query}"
    headers = {
        "Authorization": f"Bearer {PUBLIC_BEARER_TOKEN}",
        "x-csrf-token": ct0,
        "x-twitter-active-user": "yes",
        "x-twitter-auth-type": "OAuth2Session",
        "Cookie": f"auth_token={auth_token}; ct0={ct0}",
    }
    status, _ctype, body = _https_get_raw(url, headers=headers, allow_hosts={X_HOST})
    if status != 200:
        code, msg, _ = _classify_auth_or_rate_error(status, body)
        raise RuntimeError(f"{code}:{_redact_secrets(msg, auth_token, ct0)}")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError("CONNECTOR_ERROR:X GraphQL 未返回有效 JSON。") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("CONNECTOR_ERROR:X GraphQL 响应格式异常。")
    errors = payload.get("errors")
    if isinstance(errors, list) and errors:
        for err in errors:
            if not isinstance(err, dict):
                continue
            ecode = err.get("code")
            emsg = str(err.get("message") or "")
            if ecode == 88:
                raise RuntimeError("RATE_LIMITED:X GraphQL 触发频率限制（88），已暂停同步。")
            if ecode in (32, 37, 64, 89, 215, 353):
                raise RuntimeError(f"AUTH_REQUIRED:X 登录态失效（code={ecode}）。\n{_setup_guide()}")
            if ecode in (141, 326):
                raise RuntimeError("RISK_CONTROL:X 账号需要验证或受限，已暂停同步。")
            if "could not authenticate" in emsg.lower() or "expired" in emsg.lower():
                raise RuntimeError(f"AUTH_REQUIRED:X 登录态已过期。\n{_setup_guide()}")
        # Return payload if data is partially populated (X sometimes includes non-fatal field warnings).
        if not isinstance(payload.get("data"), dict):
            code, msg, _ = _classify_auth_or_rate_error(0, json.dumps(errors, ensure_ascii=False))
            raise RuntimeError(f"{code}:{_redact_secrets(msg, auth_token, ct0)}")
    return payload


def _parse_bird_whoami(payload: Any) -> dict[str, str]:
    node = payload.get("user") if isinstance(payload, dict) and isinstance(payload.get("user"), dict) else payload
    if isinstance(node, dict) and isinstance(node.get("data"), dict):
        node = node["data"]
    if not isinstance(node, dict):
        raise RuntimeError("ACCOUNT_UNVERIFIED:bird whoami 返回格式无效。")
    rest_id = str(node.get("id") or node.get("rest_id") or node.get("user_id") or "").strip()
    screen_name = str(node.get("username") or node.get("screen_name") or node.get("handle") or "").strip().lstrip("@")
    name = str(node.get("name") or node.get("displayName") or "").strip()
    if not rest_id and not screen_name:
        raise RuntimeError(f"AUTH_REQUIRED:bird whoami 未返回有效登录账号。\n{_setup_guide()}")
    account_id = rest_id or screen_name
    return {"account_id": account_id, "rest_id": rest_id, "screen_name": screen_name, "name": name, "engine": "bird"}


def _parse_graphql_viewer(payload: dict[str, Any]) -> dict[str, str]:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    viewer = data.get("viewer") if isinstance(data.get("viewer"), dict) else {}
    user_results = viewer.get("user_results") if isinstance(viewer.get("user_results"), dict) else {}
    result = user_results.get("result") if isinstance(user_results.get("result"), dict) else {}
    legacy = result.get("legacy") if isinstance(result.get("legacy"), dict) else {}
    core = result.get("core") if isinstance(result.get("core"), dict) else {}

    rest_id = str(result.get("rest_id") or "").strip()
    screen_name = str(legacy.get("screen_name") or core.get("screen_name") or "").strip().lstrip("@")
    name = str(legacy.get("name") or core.get("name") or "").strip()
    if not rest_id and not screen_name:
        raise RuntimeError(f"AUTH_REQUIRED:X Viewer 未返回当前登录账号，Cookie 可能已过期。\n{_setup_guide()}")
    account_id = rest_id or screen_name
    return {"account_id": account_id, "rest_id": rest_id, "screen_name": screen_name, "name": name, "engine": "graphql"}


def _fetch_account_settings_whoami(auth_cfg: dict[str, Any]) -> dict[str, str]:
    """Fallback identity check via live GET https://api.x.com/1.1/account/settings.json."""
    auth_token = str(auth_cfg.get("auth_token") or "").strip()
    ct0 = str(auth_cfg.get("ct0") or "").strip()
    if not auth_token or not ct0:
        raise RuntimeError(f"AUTH_REQUIRED:缺少 X auth_token/ct0。\n{_setup_guide()}")
    headers = {
        "Authorization": f"Bearer {PUBLIC_BEARER_TOKEN}",
        "x-csrf-token": ct0,
        "x-twitter-active-user": "yes",
        "x-twitter-auth-type": "OAuth2Session",
        "Cookie": f"auth_token={auth_token}; ct0={ct0}",
    }
    url = f"https://{X_API_HOST}/1.1/account/settings.json"
    status, _ctype, body = _https_get_raw(url, headers=headers, allow_hosts={X_API_HOST})
    if status != 200:
        code, msg, _ = _classify_auth_or_rate_error(status, body)
        raise RuntimeError(f"{code}:{_redact_secrets(msg, auth_token, ct0)}")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError("CONNECTOR_ERROR:X account/settings 未返回有效 JSON。") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("CONNECTOR_ERROR:X account/settings 响应格式异常。")
    screen_name = str(payload.get("screen_name") or "").strip().lstrip("@")
    if not screen_name:
        raise RuntimeError(f"AUTH_REQUIRED:X account/settings 未返回 screen_name，Cookie 可能已过期。\n{_setup_guide()}")
    return {"account_id": screen_name, "rest_id": "", "screen_name": screen_name, "name": "", "engine": "settings"}


def _bookmarks_request_config(auth_cfg: dict[str, Any]) -> tuple[str, dict[str, bool]]:
    """Resolve GraphQL Bookmarks queryId and merged feature flags (auth_cfg overrides defaults)."""
    qid = str(auth_cfg.get("bookmarks_query_id") or DEFAULT_BOOKMARKS_QUERY_ID).strip() or DEFAULT_BOOKMARKS_QUERY_ID
    features = dict(BOOKMARKS_FEATURES)
    override_features = auth_cfg.get("bookmarks_features")
    if isinstance(override_features, dict):
        for fk, fv in override_features.items():
            if isinstance(fk, str) and isinstance(fv, bool):
                features[fk] = fv
    return qid, features


def _likes_request_config(auth_cfg: dict[str, Any]) -> tuple[str, dict[str, bool]]:
    """Resolve GraphQL Likes queryId and merged feature flags (auth_cfg overrides defaults)."""
    qid = str(auth_cfg.get("likes_query_id") or LIKES_QUERY_ID).strip() or LIKES_QUERY_ID
    features = dict(LIKES_FEATURES)
    override_features = auth_cfg.get("likes_features")
    if isinstance(override_features, dict):
        for fk, fv in override_features.items():
            if isinstance(fk, str) and isinstance(fv, bool):
                features[fk] = fv
    return qid, features


def _fetch_bookmarks_whoami(auth_cfg: dict[str, Any]) -> dict[str, str]:
    """3rd-level fallback: verify auth_token+ct0 via read-only Bookmarks(count=1) when Viewer/settings fail.

    NEVER extracts account identity from tweet authors. Identity comes strictly from auth_cfg
    (user_id/rest_id/account_id/screen_name) or a deterministic hash of auth_token.
    """
    auth_token = str(auth_cfg.get("auth_token") or "").strip()
    ct0 = str(auth_cfg.get("ct0") or "").strip()
    if not auth_token or not ct0:
        raise RuntimeError(f"AUTH_REQUIRED:缺少 X auth_token/ct0。\n{_setup_guide()}")
    qid, features = _bookmarks_request_config(auth_cfg)
    payload = _graphql_get(
        "Bookmarks",
        qid,
        {"count": 1, "includePromotedContent": True},
        features,
        auth_cfg,
    )
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    timeline_root = data.get("bookmark_timeline_v2") or data.get("bookmark_timeline")
    timeline = timeline_root.get("timeline") if isinstance(timeline_root, dict) else None
    instructions = timeline.get("instructions") if isinstance(timeline, dict) else None
    if not isinstance(instructions, list):
        raise RuntimeError(f"AUTH_REQUIRED:X Bookmarks 未返回合法 bookmark_timeline_v2，Cookie 可能已过期。\n{_setup_guide()}")

    rest_id = str(auth_cfg.get("user_id") or auth_cfg.get("rest_id") or "").strip()
    screen_name = str(auth_cfg.get("screen_name") or "").strip().lstrip("@")
    name = str(auth_cfg.get("name") or "").strip()
    fallback_id = f"x-session:{hashlib.sha256(auth_token.encode('utf-8')).hexdigest()[:12]}"
    account_id = rest_id or str(auth_cfg.get("account_id") or "").strip() or screen_name or fallback_id
    return {
        "account_id": account_id,
        "rest_id": rest_id,
        "screen_name": screen_name,
        "name": name,
        "engine": "graphql_bookmarks",
    }


def _resolve_whoami(auth_cfg: dict[str, Any] | None, *, verify_pinned: bool = True) -> dict[str, str]:
    """Verify current X self identity via bird CLI (preferred), GraphQL Viewer, settings.json, or Bookmarks(count=1)."""
    bird_bin = _find_bird()
    if bird_bin:
        raw = _run_bird(["whoami", "--json"], auth_cfg)
        ident = _parse_bird_whoami(raw)
    else:
        if not auth_cfg:
            raise RuntimeError(f"AUTH_REQUIRED:未检测到本机 X 登录态或 bird CLI。\n{_setup_guide()}")
        qid = str(auth_cfg.get("viewer_query_id") or DEFAULT_VIEWER_QUERY_ID).strip() or DEFAULT_VIEWER_QUERY_ID
        ident = None
        try:
            raw = _graphql_get("Viewer", qid, {"withCommunitiesMemberships": True}, VIEWER_FEATURES, auth_cfg)
            ident = _parse_graphql_viewer(raw)
        except RuntimeError as exc:
            code = str(exc).split(":", 1)[0] if ":" in str(exc) else ""
            if code in ("RATE_LIMITED", "CAPTCHA_REQUIRED", "RISK_CONTROL"):
                raise
        if ident is None:
            try:
                ident = _fetch_account_settings_whoami(auth_cfg)
            except RuntimeError as exc:
                code = str(exc).split(":", 1)[0] if ":" in str(exc) else ""
                if code in ("RATE_LIMITED", "CAPTCHA_REQUIRED", "RISK_CONTROL"):
                    raise
        if ident is None:
            ident = _fetch_bookmarks_whoami(auth_cfg)

    if verify_pinned and auth_cfg:
        pinned_rest = str(auth_cfg.get("user_id") or auth_cfg.get("rest_id") or "").strip()
        pinned_acct = str(auth_cfg.get("account_id") or "").strip()
        if pinned_rest and ident["rest_id"] and ident["rest_id"] != pinned_rest:
            raise RuntimeError("ACCOUNT_CHANGED:当前 X 登录账号 rest_id 与已绑定账号不一致，已拒绝写入以防混号。")
        if pinned_acct and ident["account_id"] and ident["account_id"] != pinned_acct:
            # Allow seamless upgrade when old pin was screen_name and new live identity adds matching rest_id.
            pinned_sn = str(auth_cfg.get("screen_name") or "").strip().lstrip("@").lower()
            if not (pinned_sn and ident["screen_name"] and ident["screen_name"].lower() == pinned_sn):
                raise RuntimeError("ACCOUNT_CHANGED:当前 X 登录账号与已绑定账号不一致，已拒绝写入以防混号。")
    # Backfill numeric rest_id from auth_cfg (user_id / rest_id) when live endpoint only returned screen_name.
    if not ident.get("rest_id") and auth_cfg:
        cfg_uid = str(auth_cfg.get("user_id") or auth_cfg.get("rest_id") or "").strip()
        if TWEET_ID_RE.fullmatch(cfg_uid):
            ident["rest_id"] = cfg_uid
    return ident


def _resolve_likes_user_id(ident: dict[str, str] | None, auth_cfg: dict[str, Any] | None) -> str:
    """Resolve numeric self userId for X Likes GraphQL (prefers auth_cfg['user_id'] / Viewer rest_id; never tweet authors)."""
    cfg_uid = str((auth_cfg or {}).get("user_id") or (auth_cfg or {}).get("rest_id") or "").strip()
    ident_uid = str((ident or {}).get("rest_id") or "").strip()
    if cfg_uid and not TWEET_ID_RE.fullmatch(cfg_uid):
        cfg_uid = ""
    if ident_uid and not TWEET_ID_RE.fullmatch(ident_uid):
        ident_uid = ""
    if cfg_uid and ident_uid and cfg_uid != ident_uid:
        raise RuntimeError("ACCOUNT_CHANGED:x_auth.json 中 user_id 与当前登录账号 rest_id 不一致，已拒绝写入以防混号。")
    return cfg_uid or ident_uid


def _parse_x_timestamp(raw: Any) -> str:
    if raw is None or isinstance(raw, bool):
        return ""
    if isinstance(raw, (int, float)):
        try:
            ts = float(raw)
            if ts > 1e12:
                ts /= 1000.0
            return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")
        except (OSError, ValueError, OverflowError):
            return ""
    text = str(raw).strip()
    if not text:
        return ""
    for fmt in ("%a %b %d %H:%M:%S %z %Y", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            dt = datetime.strptime(text, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except ValueError:
        return text[:64]


def _safe_int(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        return max(0, val)
    if isinstance(val, float):
        return max(0, int(val))
    s = str(val).strip().replace(",", "")
    if s.isdigit():
        return int(s)
    return None


def _is_external_link(url: str) -> bool:
    parts = urlsplit(str(url or "").strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    host = parts.hostname.lower().rstrip(".")
    return host not in _X_INTERNAL_HOSTS and not host.endswith(".twimg.com")


def _build_canonical_tweet_url(tweet_id: str, screen_name: str = "") -> str:
    clean_sn = screen_name.strip().lstrip("@")
    if clean_sn and SCREEN_NAME_RE.fullmatch(clean_sn):
        return f"https://x.com/{clean_sn}/status/{tweet_id}"
    return f"https://x.com/i/status/{tweet_id}"


def _format_author(name: str, screen_name: str) -> str:
    sn = screen_name.strip().lstrip("@")
    nm = name.strip()
    if nm and sn and nm.lower() != sn.lower():
        return f"{nm} (@{sn})"[:120]
    if sn:
        return f"@{sn}"[:120]
    return nm[:120]


def _build_raw_text(
    *,
    main_text: str,
    article_title: str = "",
    article_body: str = "",
    quote_author: str = "",
    quote_handle: str = "",
    quote_text: str = "",
    quote_url: str = "",
    external_links: list[dict[str, str]] | None = None,
    video_urls: list[str] | None = None,
    duration_sec: int = 0,
) -> str:
    """Build compound raw_text using Layer A (favbrain/x_extractor.py) canonical section markers."""
    sections: list[str] = []
    if main_text.strip() and main_text.strip() != article_body.strip():
        sections.append(f"[主推原文]\n{main_text.strip()}")
    if article_title or article_body:
        art_parts: list[str] = ["[X 长文专栏]"]
        if article_title:
            art_parts.append(article_title.strip())
        if article_body:
            art_parts.append(article_body.strip())
        sections.append("\n".join(art_parts))
    if quote_text.strip() or quote_url.strip():
        q_label = quote_author.strip()
        if quote_handle.strip() and f"@{quote_handle.strip().lstrip('@')}" not in q_label:
            q_label = f"{q_label} (@{quote_handle.strip().lstrip('@')})".strip()
        q_lines = [f"[引用原推] {q_label}".strip()]
        if quote_text.strip():
            q_lines.append(quote_text.strip())
        if quote_url.strip():
            q_lines.append(f"原链：{quote_url.strip()}")
        sections.append("\n".join(q_lines))
    if external_links:
        ext_lines = ["[内嵌外链展开]"]
        for link in external_links:
            u = str(link.get("url") or "").strip()
            if not u:
                continue
            t = str(link.get("title") or "").strip()
            desc = str(link.get("description") or "").strip()
            line = f"- {t} ({u})" if t else f"- {u}"
            if desc:
                line += f" — {desc[:1200]}"
            ext_lines.append(line)
        if len(ext_lines) > 1:
            sections.append("\n".join(ext_lines))
    if video_urls:
        dur_hint = f"（约 {duration_sec}s）" if duration_sec > 0 else ""
        v_lines = [f"[媒体视频]{dur_hint}"]
        for vu in video_urls[:4]:
            v_lines.append(f"- {vu}")
        sections.append("\n".join(v_lines))
    return "\n\n".join(sections)[:120000]


def _make_raw_metadata(
    *,
    author_name: str,
    author_handle: str,
    published_at: str,
    metrics: dict[str, int | None],
    x_provider: str,
    quote_author: str = "",
    quote_handle: str = "",
    quote_url: str = "",
    quote_present: bool = False,
    external_links: list[dict[str, str]] | None = None,
    blocked_external_links: int = 0,
    videos: list[dict[str, Any]] | None = None,
    video_duration_sec: int = 0,
    article_title: str = "",
    has_article: bool = False,
) -> dict[str, Any]:
    clean_handle = author_handle.strip().lstrip("@")
    author_url = f"https://x.com/{clean_handle}" if clean_handle and SCREEN_NAME_RE.fullmatch(clean_handle) else ""
    links = external_links or []
    expanded_count = sum(1 for lnk in links if lnk.get("title") or lnk.get("description"))
    vids = videos or []
    return {
        "has_quote": bool(quote_present or quote_url or quote_author),
        "quoted_author": quote_author[:120],
        "quoted_handle": quote_handle.strip().lstrip("@")[:32],
        "quoted_url": quote_url[:2000],
        "external_links": links,
        "expanded_links_count": expanded_count,
        "blocked_external_links": max(0, int(blocked_external_links)),
        "has_video": bool(vids),
        "video_count": len(vids),
        "video_transcribed": False,
        "video_duration_sec": max(0, int(video_duration_sec)),
        "has_article": bool(has_article or article_title),
        "article_title": article_title[:300],
        "author_url": author_url,
        "author_handle": clean_handle,
        "published_at": published_at,
        "metrics": metrics,
        "x_provider": x_provider,
    }


def _make_metrics(
    likes: int | None,
    collects: int | None,
    shares: int | None,
    comments: int | None,
    views: int | None,
) -> dict[str, int | None]:
    return {
        "likes": likes,
        "bookmarks": collects,
        "collects": collects,
        "shares": shares,
        "comments": comments,
        "views": views,
    }


def _extract_article_text(article: Any) -> tuple[str, str]:
    if not isinstance(article, dict):
        return "", ""
    title = str(article.get("title") or "").strip()
    parts: list[str] = []
    preview = str(article.get("preview_text") or "").strip()
    content = article.get("content")
    if isinstance(content, dict) and isinstance(content.get("blocks"), list):
        for blk in content["blocks"]:
            if isinstance(blk, dict):
                txt = str(blk.get("text") or "").strip()
                if txt:
                    parts.append(txt)
    elif isinstance(article.get("text"), str) and article["text"].strip():
        parts.append(article["text"].strip())
    body = "\n\n".join(parts) if parts else preview
    return title, body


def _parse_bird_bookmark(row: Any) -> dict[str, Any] | None:
    if not isinstance(row, dict):
        return None
    tweet_id = str(row.get("id") or row.get("rest_id") or "").strip()
    if not TWEET_ID_RE.fullmatch(tweet_id):
        return None
    author_obj = row.get("author") if isinstance(row.get("author"), dict) else {}
    screen_name = str(author_obj.get("username") or author_obj.get("screen_name") or row.get("username") or "").strip().lstrip("@")
    author_name = str(author_obj.get("name") or "").strip()
    url = str(row.get("url") or "").strip()
    if not url or not url.startswith("https://"):
        url = _build_canonical_tweet_url(tweet_id, screen_name)

    main_text = str(row.get("text") or row.get("fullText") or row.get("full_text") or "").strip()
    art_title, art_body = _extract_article_text(row.get("article"))

    quoted = row.get("quotedTweet") if isinstance(row.get("quotedTweet"), dict) else row.get("quote")
    q_author = ""
    q_handle = ""
    q_text = ""
    q_url = ""
    if isinstance(quoted, dict):
        qa = quoted.get("author") if isinstance(quoted.get("author"), dict) else {}
        q_handle = str(qa.get("username") or qa.get("screen_name") or "").strip().lstrip("@")
        q_author = _format_author(str(qa.get("name") or ""), q_handle)
        q_text = str(quoted.get("text") or quoted.get("fullText") or "").strip()
        q_id = str(quoted.get("id") or quoted.get("rest_id") or "").strip()
        q_url = str(quoted.get("url") or "").strip() or (_build_canonical_tweet_url(q_id, q_handle) if TWEET_ID_RE.fullmatch(q_id) else "")

    ext_links: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    urls_raw = row.get("urls")
    if isinstance(urls_raw, list):
        for u_entry in urls_raw:
            u_str = str(u_entry.get("expanded_url") or u_entry.get("url") or "").strip() if isinstance(u_entry, dict) else str(u_entry or "").strip()
            if _is_external_link(u_str) and u_str not in seen_urls:
                seen_urls.add(u_str)
                ext_links.append({"url": u_str})

    cover_url = ""
    video_urls: list[str] = []
    videos_meta: list[dict[str, Any]] = []
    duration_sec = 0
    media_raw = row.get("media")
    if isinstance(media_raw, list):
        for m in media_raw:
            if not isinstance(m, dict):
                continue
            mtype = str(m.get("type") or "").lower()
            murl = str(m.get("url") or "").strip()
            thumb = str(m.get("previewUrl") or m.get("thumbnail_url") or m.get("media_url_https") or "").strip()
            if not cover_url and thumb.startswith("https://"):
                cover_url = thumb
            elif not cover_url and mtype == "photo" and murl.startswith("https://"):
                cover_url = murl
            if mtype in ("video", "animated_gif"):
                v_dur = 0
                dur_ms = _safe_int(m.get("durationMs") or m.get("duration_millis"))
                dur_s = _safe_int(m.get("duration"))
                if dur_s:
                    v_dur = dur_s
                elif dur_ms:
                    v_dur = int(round(dur_ms / 1000.0))
                if v_dur > 0:
                    duration_sec = max(duration_sec, v_dur)
                if murl.startswith("https://"):
                    video_urls.append(murl)
                    videos_meta.append({"url": murl, "thumbnail_url": thumb if thumb.startswith("https://") else "", "duration_sec": v_dur})

    likes = _safe_int(row.get("likeCount") if "likeCount" in row else row.get("favorite_count"))
    collects = _safe_int(row.get("bookmarkCount") if "bookmarkCount" in row else row.get("bookmark_count"))
    shares = _safe_int(row.get("retweetCount") if "retweetCount" in row else row.get("retweet_count"))
    comments = _safe_int(row.get("replyCount") if "replyCount" in row else row.get("reply_count"))
    views = _safe_int(row.get("viewCount") if "viewCount" in row else row.get("views"))
    published_at = _parse_x_timestamp(row.get("createdAt") or row.get("created_at"))
    metrics = _make_metrics(likes, collects, shares, comments, views)

    raw_text = _build_raw_text(
        main_text=main_text,
        article_title=art_title,
        article_body=art_body,
        quote_author=q_author,
        quote_handle=q_handle,
        quote_text=q_text,
        quote_url=q_url,
        external_links=ext_links,
        video_urls=video_urls,
        duration_sec=duration_sec,
    )
    title_seed = art_title or (main_text.splitlines()[0] if main_text else "") or f"X 推文 {tweet_id}"
    tags: list[str] = []
    if art_title or art_body:
        tags.append("x-article")
    if video_urls:
        tags.append("x-video")
    if q_text or q_url:
        tags.append("x-quote")

    needs_detail = bool(q_text or q_url or ext_links or video_urls or art_title or "https://t.co/" in main_text or main_text.endswith("…"))
    raw_metadata = _make_raw_metadata(
        author_name=author_name,
        author_handle=screen_name,
        published_at=published_at,
        metrics=metrics,
        x_provider="bird",
        quote_author=q_author,
        quote_handle=q_handle,
        quote_url=q_url,
        quote_present=bool(q_text or q_url),
        external_links=ext_links,
        videos=videos_meta,
        video_duration_sec=duration_sec,
        article_title=art_title,
        has_article=bool(art_title or art_body),
    )
    # Leave raw_text empty when needs_detail=True so storage.enrich_synced_item_empty_fields
    # (fill-empty-only) lets fetch_detail persist the full FxTwitter + 1-hop compound raw_text.
    item: dict[str, Any] = {
        "work_key": f"x:{tweet_id}",
        "url": url,
        "canonical_url": url,
        "platform": "x",
        "title": title_seed[:300],
        "author": _format_author(author_name, screen_name),
        "summary": (art_title or main_text or raw_text)[:1000],
        "raw_text": "" if needs_detail else raw_text,
        "raw_metadata": raw_metadata,
        "needs_detail": needs_detail,
        "detail_token": tweet_id,
        "likes": likes,
        "collects": collects,
        "shares": shares,
        "comments": comments,
        "views": views,
        "metrics": metrics,
    }
    if published_at:
        item["published_at"] = published_at
    if cover_url:
        item["cover_url"] = cover_url[:2000]
    if duration_sec > 0:
        item["duration_sec"] = duration_sec
    if tags:
        item["tags"] = tags
    if video_urls:
        item["has_video"] = True
        item["video_urls"] = video_urls[:4]
        item["videos"] = videos_meta[:4]
    if ext_links:
        item["external_links"] = ext_links
    return item


def _unwrap_gql_tweet(node: Any) -> dict[str, Any] | None:
    if not isinstance(node, dict):
        return None
    typename = str(node.get("__typename") or "")
    if typename == "TweetTombstone":
        return None
    if typename == "TweetWithVisibilityResults" and isinstance(node.get("tweet"), dict):
        return node["tweet"]
    if isinstance(node.get("tweet"), dict) and "legacy" not in node:
        return node["tweet"]
    return node


def _extract_gql_user(result: dict[str, Any]) -> tuple[str, str]:
    core = result.get("core") if isinstance(result.get("core"), dict) else {}
    ur = core.get("user_results") if isinstance(core.get("user_results"), dict) else {}
    ures = ur.get("result") if isinstance(ur.get("result"), dict) else {}
    legacy = ures.get("legacy") if isinstance(ures.get("legacy"), dict) else {}
    ucore = ures.get("core") if isinstance(ures.get("core"), dict) else {}
    screen_name = str(legacy.get("screen_name") or ucore.get("screen_name") or "").strip().lstrip("@")
    name = str(legacy.get("name") or ucore.get("name") or "").strip()
    return name, screen_name


def _extract_gql_text(result: dict[str, Any]) -> str:
    note_tweet = result.get("note_tweet")
    if isinstance(note_tweet, dict):
        ntr = note_tweet.get("note_tweet_results")
        if isinstance(ntr, dict) and isinstance(ntr.get("result"), dict):
            nt_text = str(ntr["result"].get("text") or "").strip()
            if nt_text:
                return nt_text
    legacy = result.get("legacy") if isinstance(result.get("legacy"), dict) else {}
    return str(legacy.get("full_text") or legacy.get("text") or "").strip()


def _parse_graphql_tweet(raw_result: Any) -> dict[str, Any] | None:
    result = _unwrap_gql_tweet(raw_result)
    if not result:
        return None
    tweet_id = str(result.get("rest_id") or "").strip()
    if not TWEET_ID_RE.fullmatch(tweet_id):
        return None
    legacy = result.get("legacy") if isinstance(result.get("legacy"), dict) else {}
    author_name, screen_name = _extract_gql_user(result)
    url = _build_canonical_tweet_url(tweet_id, screen_name)
    main_text = _extract_gql_text(result)
    art_title, art_body = _extract_article_text(
        (result.get("article") or {}).get("article_results", {}).get("result")
        if isinstance(result.get("article"), dict) and isinstance(result["article"].get("article_results"), dict)
        else result.get("article")
    )

    q_author = ""
    q_handle = ""
    q_text = ""
    q_url = ""
    qsr = result.get("quoted_status_result")
    if isinstance(qsr, dict):
        q_res = _unwrap_gql_tweet(qsr.get("result"))
        if q_res:
            qa_name, q_handle = _extract_gql_user(q_res)
            q_id = str(q_res.get("rest_id") or "").strip()
            q_author = _format_author(qa_name, q_handle)
            q_text = _extract_gql_text(q_res)
            if TWEET_ID_RE.fullmatch(q_id):
                q_url = _build_canonical_tweet_url(q_id, q_handle)

    ext_links: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    entities = legacy.get("entities") if isinstance(legacy.get("entities"), dict) else {}
    for u_entry in entities.get("urls") or []:
        if not isinstance(u_entry, dict):
            continue
        expanded = str(u_entry.get("expanded_url") or u_entry.get("unwound_url") or "").strip()
        if _is_external_link(expanded) and expanded not in seen_urls:
            seen_urls.add(expanded)
            ext_links.append({"url": expanded})
    # Replace t.co short links inside main_text with expanded URLs for cleaner downstream reading.
    for u_entry in entities.get("urls") or []:
        if isinstance(u_entry, dict):
            short_u = str(u_entry.get("url") or "").strip()
            exp_u = str(u_entry.get("expanded_url") or "").strip()
            if short_u and exp_u and short_u in main_text:
                main_text = main_text.replace(short_u, exp_u)

    cover_url = ""
    video_urls: list[str] = []
    videos_meta: list[dict[str, Any]] = []
    duration_sec = 0
    ext_ent = legacy.get("extended_entities") if isinstance(legacy.get("extended_entities"), dict) else {}
    media_list = ext_ent.get("media") if isinstance(ext_ent.get("media"), list) else (entities.get("media") or [])
    for m in media_list:
        if not isinstance(m, dict):
            continue
        mtype = str(m.get("type") or "").lower()
        thumb = str(m.get("media_url_https") or m.get("media_url") or "").strip()
        if not cover_url and thumb.startswith("https://"):
            cover_url = thumb
        if mtype in ("video", "animated_gif"):
            vinfo = m.get("video_info") if isinstance(m.get("video_info"), dict) else {}
            dur_ms = _safe_int(vinfo.get("duration_millis"))
            v_dur = int(round(dur_ms / 1000.0)) if dur_ms else 0
            if v_dur > 0:
                duration_sec = max(duration_sec, v_dur)
            variants = vinfo.get("variants") if isinstance(vinfo.get("variants"), list) else []
            mp4s = [
                (int(v.get("bitrate") or 0), str(v.get("url") or "").strip())
                for v in variants
                if isinstance(v, dict) and str(v.get("content_type") or "") == "video/mp4" and str(v.get("url") or "").startswith("https://")
            ]
            chosen_url = ""
            if mp4s:
                mp4s.sort(key=lambda pair: pair[0], reverse=True)
                chosen_url = mp4s[0][1]
            elif str(m.get("expanded_url") or "").startswith("https://"):
                chosen_url = str(m["expanded_url"]).strip()
            if chosen_url:
                video_urls.append(chosen_url)
                videos_meta.append({"url": chosen_url, "thumbnail_url": thumb if thumb.startswith("https://") else "", "duration_sec": v_dur})

    views_obj = result.get("views") if isinstance(result.get("views"), dict) else {}
    likes = _safe_int(legacy.get("favorite_count"))
    collects = _safe_int(legacy.get("bookmark_count"))
    shares = _safe_int(legacy.get("retweet_count"))
    comments = _safe_int(legacy.get("reply_count"))
    views = _safe_int(views_obj.get("count"))
    published_at = _parse_x_timestamp(legacy.get("created_at"))
    metrics = _make_metrics(likes, collects, shares, comments, views)

    raw_text = _build_raw_text(
        main_text=main_text,
        article_title=art_title,
        article_body=art_body,
        quote_author=q_author,
        quote_handle=q_handle,
        quote_text=q_text,
        quote_url=q_url,
        external_links=ext_links,
        video_urls=video_urls,
        duration_sec=duration_sec,
    )
    title_seed = art_title or (main_text.splitlines()[0] if main_text else "") or f"X 推文 {tweet_id}"
    tags: list[str] = []
    if art_title or art_body:
        tags.append("x-article")
    if video_urls:
        tags.append("x-video")
    if q_text or q_url:
        tags.append("x-quote")

    needs_detail = bool(q_text or q_url or ext_links or video_urls or art_title or "https://t.co/" in main_text or main_text.endswith("…"))
    raw_metadata = _make_raw_metadata(
        author_name=author_name,
        author_handle=screen_name,
        published_at=published_at,
        metrics=metrics,
        x_provider="graphql",
        quote_author=q_author,
        quote_handle=q_handle,
        quote_url=q_url,
        quote_present=bool(q_text or q_url),
        external_links=ext_links,
        videos=videos_meta,
        video_duration_sec=duration_sec,
        article_title=art_title,
        has_article=bool(art_title or art_body),
    )
    # Leave raw_text empty when needs_detail=True so storage.enrich_synced_item_empty_fields
    # (fill-empty-only) lets fetch_detail persist the full FxTwitter + 1-hop compound raw_text.
    item: dict[str, Any] = {
        "work_key": f"x:{tweet_id}",
        "url": url,
        "canonical_url": url,
        "platform": "x",
        "title": title_seed[:300],
        "author": _format_author(author_name, screen_name),
        "summary": (art_title or main_text or raw_text)[:1000],
        "raw_text": "" if needs_detail else raw_text,
        "raw_metadata": raw_metadata,
        "needs_detail": needs_detail,
        "detail_token": tweet_id,
        "likes": likes,
        "collects": collects,
        "shares": shares,
        "comments": comments,
        "views": views,
        "metrics": metrics,
    }
    if published_at:
        item["published_at"] = published_at
    if cover_url:
        item["cover_url"] = cover_url[:2000]
    if duration_sec > 0:
        item["duration_sec"] = duration_sec
    if tags:
        item["tags"] = tags
    if video_urls:
        item["has_video"] = True
        item["video_urls"] = video_urls[:4]
        item["videos"] = videos_meta[:4]
    if ext_links:
        item["external_links"] = ext_links
    return item


def _extract_graphql_bookmarks_page(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], str | None, bool]:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    timeline_root = data.get("bookmark_timeline_v2") or data.get("bookmark_timeline")
    timeline = timeline_root.get("timeline") if isinstance(timeline_root, dict) else None
    instructions = timeline.get("instructions") if isinstance(timeline, dict) else None
    if not isinstance(instructions, list):
        raise RuntimeError("FAV_LIST_MISSING:X 书签响应缺少 timeline.instructions，拒绝按空列表处理。")

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    next_cursor: str | None = None
    for inst in instructions:
        if not isinstance(inst, dict):
            continue
        entries = inst.get("entries")
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            eid = str(entry.get("entryId") or "")
            content = entry.get("content") if isinstance(entry.get("content"), dict) else {}
            if eid.startswith("cursor-bottom-") or str(content.get("cursorType") or "") == "Bottom":
                cval = str(content.get("value") or "").strip()
                if cval:
                    next_cursor = cval
                continue
            item_content = content.get("itemContent") if isinstance(content.get("itemContent"), dict) else {}
            tweet_results = item_content.get("tweet_results") if isinstance(item_content.get("tweet_results"), dict) else {}
            parsed = _parse_graphql_tweet(tweet_results.get("result"))
            if parsed and parsed["work_key"] not in seen:
                seen.add(parsed["work_key"])
                items.append(parsed)
    has_more = bool(next_cursor and items)
    return items, next_cursor, has_more


def _tag_stream(items: list[dict[str, Any]], stream_name: str) -> list[dict[str, Any]]:
    for item in items:
        item["source_stream"] = stream_name
        item["source_streams"] = [stream_name]
    return items


def _list_favorites_bird(
    params: dict[str, Any],
    auth_cfg: dict[str, Any] | None,
    *,
    sync_mode: str = "bookmarks",
) -> dict[str, Any]:
    if sync_mode == "likes":
        raise RuntimeError(
            "CONNECTOR_ERROR:当前连接方式仅支持书签，请配置含数字账号 ID 的 X Cookie 以同步红心点赞，或切换为仅书签。"
        )
    count = params.get("limit") or params.get("count") or DEFAULT_BOOKMARKS_COUNT
    try:
        count_int = max(1, min(100, int(count)))
    except (TypeError, ValueError):
        count_int = DEFAULT_BOOKMARKS_COUNT
    args = ["bookmarks", "-n", str(count_int), "--json"]
    cursor = str(params.get("cursor") or "").strip()
    if cursor.startswith("bookmarks:"):
        cursor = cursor[len("bookmarks:"):].strip()
    if cursor:
        args.extend(["--cursor", cursor])
    raw = _run_bird(args, auth_cfg)

    rows: list[Any] | None = None
    next_cursor: str | None = None
    has_more = False
    if isinstance(raw, list):
        rows = raw
    elif isinstance(raw, dict):
        for key in ("tweets", "bookmarks", "items", "data"):
            if isinstance(raw.get(key), list):
                rows = raw[key]
                break
        nc = raw.get("nextCursor") or raw.get("next_cursor") or raw.get("cursor")
        if nc is not None and str(nc).strip():
            next_cursor = str(nc).strip()
        has_more = bool(raw.get("hasMore") or raw.get("has_more") or next_cursor)
    if rows is None:
        raise RuntimeError("FAV_LIST_MISSING:bird bookmarks 未返回列表结构，拒绝按空列表处理。")

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        parsed = _parse_bird_bookmark(row)
        if parsed and parsed["work_key"] not in seen:
            seen.add(parsed["work_key"])
            items.append(parsed)
    _tag_stream(items, "bookmarks")
    out: dict[str, Any] = {
        "items": items,
        "has_more": has_more,
        "next_cursor": f"bookmarks:{next_cursor}" if (has_more and next_cursor) else None,
        "engine": "bird",
        "sync_mode": sync_mode,
        "effective_sync_mode": "bookmarks",
        "stream_has_more": {"bookmarks": has_more},
        "collected_at_supported": False,
        "list_order": "collected_desc",
    }
    if sync_mode == "both":
        warn = "当前仅同步了书签（缺少数字账号 ID 或仅使用 bird CLI，暂无法拉取红心点赞）"
        out["partial_warning"] = warn
        out["message"] = warn
    return out


def _extract_graphql_likes_page(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], str | None, bool]:
    """Parse X GraphQL Likes timeline (supports timeline_v2 & timeline + TweetWithVisibilityResults)."""
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    user_res = user.get("result") if isinstance(user.get("result"), dict) else {}
    timeline_root = user_res.get("timeline_v2") or user_res.get("timeline")
    timeline = timeline_root.get("timeline") if isinstance(timeline_root, dict) else None
    instructions = timeline.get("instructions") if isinstance(timeline, dict) else None
    if not isinstance(instructions, list):
        raise RuntimeError("FAV_LIST_MISSING:X 点赞响应缺少 timeline.instructions，拒绝按空列表处理。")

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    next_cursor: str | None = None

    def _collect(item_content: Any) -> None:
        if not isinstance(item_content, dict):
            return
        tweet_results = item_content.get("tweet_results")
        if not isinstance(tweet_results, dict):
            return
        parsed = _parse_graphql_tweet(tweet_results.get("result"))
        if parsed and parsed["work_key"] not in seen:
            seen.add(parsed["work_key"])
            items.append(parsed)

    for inst in instructions:
        if not isinstance(inst, dict):
            continue
        entries = inst.get("entries")
        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                eid = str(entry.get("entryId") or "")
                content = entry.get("content") if isinstance(entry.get("content"), dict) else {}
                if eid.startswith("cursor-bottom-") or str(content.get("cursorType") or "") == "Bottom":
                    cval = str(content.get("value") or "").strip()
                    if cval:
                        next_cursor = cval
                    continue
                _collect(content.get("itemContent"))
                mod_items = content.get("items")
                if isinstance(mod_items, list):
                    for mi in mod_items:
                        if isinstance(mi, dict):
                            item_obj = mi.get("item") if isinstance(mi.get("item"), dict) else {}
                            _collect(item_obj.get("itemContent"))
        mod_entries = inst.get("moduleItems")
        if isinstance(mod_entries, list):
            for mi in mod_entries:
                if isinstance(mi, dict):
                    item_obj = mi.get("item") if isinstance(mi.get("item"), dict) else {}
                    _collect(item_obj.get("itemContent"))

    has_more = bool(next_cursor and items)
    return items, next_cursor, has_more


def _resolve_sync_mode(params: dict[str, Any], settings: dict[str, Any] | None = None) -> str:
    raw = str((settings or {}).get("sync_mode") or params.get("sync_mode") or DEFAULT_SYNC_MODE).strip().lower()
    return raw if raw in VALID_SYNC_MODES else DEFAULT_SYNC_MODE


def _fetch_likes_page_graphql(
    *,
    count_int: int,
    cursor: str | None,
    user_id: str,
    auth_cfg: dict[str, Any],
) -> tuple[list[dict[str, Any]], str | None, bool]:
    variables: dict[str, Any] = {
        "userId": user_id,
        "count": count_int,
        "includePromotedContent": False,
        "withClientEventToken": False,
        "withBirdwatchNotes": False,
        "withVoice": True,
    }
    if cursor:
        variables["cursor"] = cursor
    qid, features = _likes_request_config(auth_cfg)
    payload = _graphql_get("Likes", qid, variables, features, auth_cfg)
    return _extract_graphql_likes_page(payload)


def _fetch_bookmarks_page_graphql(
    *,
    count_int: int,
    cursor: str | None,
    auth_cfg: dict[str, Any],
) -> tuple[list[dict[str, Any]], str | None, bool]:
    variables: dict[str, Any] = {
        "count": count_int,
        "includePromotedContent": False,
    }
    if cursor:
        variables["cursor"] = cursor
    qid, features = _bookmarks_request_config(auth_cfg)
    payload = _graphql_get("Bookmarks", qid, variables, features, auth_cfg)
    return _extract_graphql_bookmarks_page(payload)


def _decode_dual_cursor(cursor: str) -> tuple[str | None, str | None, bool, bool]:
    """Decode encoded pagination cursor into (likes_cursor, bookmarks_cursor, fetch_likes, fetch_bookmarks)."""
    clean = (cursor or "").strip()
    if not clean:
        return None, None, True, True
    if clean.startswith("likes:"):
        tok = clean[len("likes:"):].strip()
        return (tok or None), None, True, False
    if clean.startswith("bookmarks:"):
        tok = clean[len("bookmarks:"):].strip()
        return None, (tok or None), False, True
    if clean.startswith("both:"):
        raw_obj = clean[len("both:"):].strip()
        try:
            obj = json.loads(raw_obj)
            if isinstance(obj, dict):
                l_cur = str(obj.get("l") or "").strip() or None
                b_cur = str(obj.get("b") or "").strip() or None
                return l_cur, b_cur, bool(l_cur), bool(b_cur)
        except json.JSONDecodeError:
            pass
    # Fallback for any legacy raw bookmarks cursor.
    return None, clean, False, True


def _encode_dual_cursor(
    likes_next: str | None,
    likes_more: bool,
    bm_next: str | None,
    bm_more: bool,
) -> tuple[str | None, bool]:
    l_tok = (likes_next or "").strip() if likes_more else ""
    b_tok = (bm_next or "").strip() if bm_more else ""
    if l_tok and b_tok:
        return "both:" + json.dumps({"l": l_tok, "b": b_tok}, separators=(",", ":")), True
    if l_tok:
        return f"likes:{l_tok}", True
    if b_tok:
        return f"bookmarks:{b_tok}", True
    return None, False


def _merge_dedup_items(primary: list[dict[str, Any]], secondary: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    by_wk: dict[str, dict[str, Any]] = {}
    for bucket in (primary, secondary):
        for item in bucket:
            wk = str(item.get("work_key") or "")
            if not wk:
                continue
            item_streams = list(item.get("source_streams") or ([item["source_stream"]] if item.get("source_stream") else []))
            if wk in by_wk:
                existing = by_wk[wk]
                ex_streams = list(existing.get("source_streams") or ([existing["source_stream"]] if existing.get("source_stream") else []))
                for s in item_streams:
                    if s and s not in ex_streams:
                        ex_streams.append(s)
                if ex_streams:
                    existing["source_streams"] = ex_streams
                continue
            if item_streams:
                item["source_streams"] = item_streams
                item.setdefault("source_stream", item_streams[0])
            by_wk[wk] = item
            merged.append(item)
    return merged


def _list_favorites_graphql(
    params: dict[str, Any],
    auth_cfg: dict[str, Any],
    *,
    ident: dict[str, str] | None = None,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    count = params.get("limit") or params.get("count") or DEFAULT_BOOKMARKS_COUNT
    try:
        count_int = max(1, min(100, int(count)))
    except (TypeError, ValueError):
        count_int = DEFAULT_BOOKMARKS_COUNT

    sync_mode = _resolve_sync_mode(params, settings)
    raw_cursor = str(params.get("cursor") or "").strip()
    done_streams = {
        str(s).strip().lower()
        for s in (params.get("done_streams") or [])
        if isinstance(s, str) and str(s).strip()
    }

    if sync_mode == "bookmarks":
        if "bookmarks" in done_streams:
            return {
                "items": [],
                "has_more": False,
                "next_cursor": None,
                "engine": "graphql",
                "sync_mode": sync_mode,
                "effective_sync_mode": "bookmarks",
                "stream_has_more": {"bookmarks": False},
                "collected_at_supported": False,
                "list_order": "collected_desc",
            }
        bm_cursor = raw_cursor[len("bookmarks:"):].strip() if raw_cursor.startswith("bookmarks:") else raw_cursor
        items, bm_next, bm_more = _fetch_bookmarks_page_graphql(
            count_int=count_int,
            cursor=bm_cursor or None,
            auth_cfg=auth_cfg,
        )
        _tag_stream(items, "bookmarks")
        next_cursor = f"bookmarks:{bm_next}" if (bm_more and bm_next) else None
        return {
            "items": items,
            "has_more": bool(next_cursor),
            "next_cursor": next_cursor,
            "engine": "graphql",
            "sync_mode": sync_mode,
            "effective_sync_mode": "bookmarks",
            "stream_has_more": {"bookmarks": bool(next_cursor)},
            "collected_at_supported": False,
            "list_order": "collected_desc",
        }

    likes_uid = _resolve_likes_user_id(ident, auth_cfg)

    if sync_mode == "likes":
        if not likes_uid:
            raise RuntimeError(
                f"AUTH_REQUIRED:当前连接方式仅支持书签，请配置含数字账号 ID 的 X Cookie 以同步红心点赞，或切换为仅书签。\n{_setup_guide()}"
            )
        if "likes" in done_streams:
            return {
                "items": [],
                "has_more": False,
                "next_cursor": None,
                "engine": "graphql",
                "sync_mode": sync_mode,
                "effective_sync_mode": "likes",
                "stream_has_more": {"likes": False},
                "collected_at_supported": False,
                "list_order": "collected_desc",
            }
        l_cursor = raw_cursor[len("likes:"):].strip() if raw_cursor.startswith("likes:") else raw_cursor
        items, l_next, l_more = _fetch_likes_page_graphql(
            count_int=count_int,
            cursor=l_cursor or None,
            user_id=likes_uid,
            auth_cfg=auth_cfg,
        )
        _tag_stream(items, "likes")
        next_cursor = f"likes:{l_next}" if (l_more and l_next) else None
        return {
            "items": items,
            "has_more": bool(next_cursor),
            "next_cursor": next_cursor,
            "engine": "graphql",
            "sync_mode": sync_mode,
            "effective_sync_mode": "likes",
            "stream_has_more": {"likes": bool(next_cursor)},
            "collected_at_supported": False,
            "list_order": "collected_desc",
        }

    # sync_mode == "both" (default): prioritize Likes, merge Bookmarks, deduplicate by work_key,
    # while preserving per-stream tags & independent pagination state.
    l_cur, b_cur, want_likes, want_bm = _decode_dual_cursor(raw_cursor)
    degraded_warning = ""
    effective_mode = "both"
    if not likes_uid:
        # Transparently degrade to Bookmarks when numeric user_id/rest_id is missing.
        want_likes = False
        effective_mode = "bookmarks"
        degraded_warning = "当前仅同步了书签（缺少数字账号 ID 或仅使用 bird CLI，暂无法拉取红心点赞）"

    if "likes" in done_streams:
        want_likes = False
    if "bookmarks" in done_streams:
        want_bm = False

    if not want_likes and not want_bm:
        out_empty: dict[str, Any] = {
            "items": [],
            "has_more": False,
            "next_cursor": None,
            "engine": "graphql",
            "sync_mode": sync_mode,
            "effective_sync_mode": effective_mode,
            "stream_has_more": {"likes": False, "bookmarks": False} if effective_mode == "both" else {"bookmarks": False},
            "collected_at_supported": False,
            "list_order": "collected_desc",
        }
        if degraded_warning:
            out_empty["partial_warning"] = degraded_warning
            out_empty["message"] = degraded_warning
        return out_empty

    likes_items: list[dict[str, Any]] = []
    likes_next: str | None = None
    likes_more = False
    if want_likes:
        likes_items, likes_next, likes_more = _fetch_likes_page_graphql(
            count_int=count_int,
            cursor=l_cur,
            user_id=likes_uid,
            auth_cfg=auth_cfg,
        )
        _tag_stream(likes_items, "likes")

    bm_items: list[dict[str, Any]] = []
    bm_next: str | None = None
    bm_more = False
    if want_bm:
        if want_likes:
            _call_gap_sleep()
        bm_items, bm_next, bm_more = _fetch_bookmarks_page_graphql(
            count_int=count_int,
            cursor=b_cur,
            auth_cfg=auth_cfg,
        )
        _tag_stream(bm_items, "bookmarks")

    merged = _merge_dedup_items(likes_items, bm_items)
    next_cursor, has_more = _encode_dual_cursor(likes_next, likes_more, bm_next, bm_more)
    stream_more = (
        {"likes": bool(likes_more and likes_next), "bookmarks": bool(bm_more and bm_next)}
        if effective_mode == "both"
        else {"bookmarks": bool(bm_more and bm_next)}
    )
    out_dual: dict[str, Any] = {
        "items": merged,
        "has_more": has_more,
        "next_cursor": next_cursor,
        "engine": "graphql",
        "sync_mode": sync_mode,
        "effective_sync_mode": effective_mode,
        "stream_has_more": stream_more,
        "collected_at_supported": False,
        "list_order": "collected_desc",
    }
    if degraded_warning:
        out_dual["partial_warning"] = degraded_warning
        out_dual["message"] = degraded_warning
    return out_dual


def _extract_tweet_id(params: dict[str, Any]) -> str:
    tok = str(params.get("detail_token") or "").strip()
    if TWEET_ID_RE.fullmatch(tok):
        return tok
    wk = str(params.get("work_key") or "").strip()
    if wk.startswith("x:"):
        cand = wk.split(":", 1)[1].strip()
        if TWEET_ID_RE.fullmatch(cand):
            return cand
    url = str(params.get("url") or "").strip()
    m = X_STATUS_URL_RE.search(url)
    if m:
        return m.group(1)
    raise RuntimeError("INVALID_ID:请提供有效的 X 推文 ID 或链接。")


def _fetch_link_summary(url: str) -> dict[str, str]:
    """Best-effort SSRF-guarded 1-hop HTML title/meta description fetch; never fails the tweet."""
    if not _is_external_link(url):
        return {"url": url}
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        return {"url": url}
    try:
        status, ctype, body = _https_get_raw(
            url,
            headers={"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1"},
            allow_hosts={parts.hostname.lower()},
            timeout=LINK_TIMEOUT_SEC,
            max_bytes=MAX_LINK_BYTES,
        )
        if status != 200 or ("html" not in ctype.lower() and "<title" not in body[:4096].lower()):
            return {"url": url}
        title = ""
        m_title = HTML_TITLE_RE.search(body[:65536])
        if m_title:
            title = html.unescape(TAG_STRIP_RE.sub("", m_title.group(1))).strip()
            title = re.sub(r"\s+", " ", title)[:200]
        desc = ""
        m_desc = META_DESC_RE.search(body[:65536]) or META_DESC_REV_RE.search(body[:65536])
        if m_desc:
            desc = html.unescape(m_desc.group(1)).strip()
            desc = re.sub(r"\s+", " ", desc)[:1200]
        out: dict[str, str] = {"url": url}
        if title:
            out["title"] = title
        if desc:
            out["description"] = desc
        return out
    except Exception:
        return {"url": url}


def _parse_fxtwitter_detail(payload: dict[str, Any], tweet_id: str, owner_account_id: str) -> dict[str, Any]:
    """Parse free api.fxtwitter.com response. NEVER derive owner_account_id from tweet author!"""
    tweet = payload.get("tweet")
    if not isinstance(tweet, dict):
        return {"url": _build_canonical_tweet_url(tweet_id), "account_id": owner_account_id}

    author_obj = tweet.get("author") if isinstance(tweet.get("author"), dict) else {}
    screen_name = str(author_obj.get("screen_name") or "").strip().lstrip("@")
    author_name = str(author_obj.get("name") or "").strip()
    canonical_url = str(tweet.get("url") or "").strip()
    if not canonical_url.startswith("https://"):
        canonical_url = _build_canonical_tweet_url(tweet_id, screen_name)

    main_text = str(tweet.get("text") or "").strip()
    raw_text_obj = tweet.get("raw_text") if isinstance(tweet.get("raw_text"), dict) else {}
    if not main_text and isinstance(raw_text_obj.get("text"), str):
        main_text = raw_text_obj["text"].strip()

    art_title, art_body = _extract_article_text(tweet.get("article"))

    q_author = ""
    q_handle = ""
    q_text = ""
    q_url = ""
    quoted_obj: dict[str, Any] | None = None
    quote = tweet.get("quote")
    if isinstance(quote, dict):
        qa = quote.get("author") if isinstance(quote.get("author"), dict) else {}
        q_handle = str(qa.get("screen_name") or "").strip().lstrip("@")
        q_author = _format_author(str(qa.get("name") or ""), q_handle)
        q_text = str(quote.get("text") or "").strip()
        q_id = str(quote.get("id") or "").strip()
        q_url = str(quote.get("url") or "").strip() or (_build_canonical_tweet_url(q_id, q_handle) if TWEET_ID_RE.fullmatch(q_id) else "")
        quoted_obj = {"author": q_author, "handle": q_handle, "text": q_text, "url": q_url}

    # Collect external links from facets, urls, and card.
    raw_ext_urls: list[str] = []
    seen_ext: set[str] = set()

    def _add_ext(cand: Any) -> None:
        u = str(cand or "").strip()
        if _is_external_link(u) and u not in seen_ext:
            seen_ext.add(u)
            raw_ext_urls.append(u)

    for facet in raw_text_obj.get("facets") or []:
        if isinstance(facet, dict) and str(facet.get("type") or "") == "url":
            _add_ext(facet.get("replacement") or facet.get("original"))
    for u_item in tweet.get("urls") or []:
        if isinstance(u_item, dict):
            _add_ext(u_item.get("expanded_url") or u_item.get("url"))
        else:
            _add_ext(u_item)
    card = tweet.get("card")
    if isinstance(card, dict):
        _add_ext(card.get("url"))

    external_links: list[dict[str, str]] = []
    blocked_ext = 0
    for idx, eu in enumerate(raw_ext_urls[:6]):
        if urlsplit(eu).scheme != "https":
            blocked_ext += 1
            external_links.append({"url": eu})
        elif idx < MAX_EXTERNAL_LINKS_ENRICH:
            external_links.append(_fetch_link_summary(eu))
        else:
            external_links.append({"url": eu})

    cover_url = ""
    video_urls: list[str] = []
    videos_meta: list[dict[str, Any]] = []
    duration_sec = 0
    media = tweet.get("media") if isinstance(tweet.get("media"), dict) else {}
    for photo in media.get("photos") or []:
        if isinstance(photo, dict):
            pu = str(photo.get("url") or "").strip()
            if pu.startswith("https://") and not cover_url:
                cover_url = pu
    for vid in media.get("videos") or []:
        if isinstance(vid, dict):
            vu = str(vid.get("url") or "").strip()
            thumb = str(vid.get("thumbnail_url") or "").strip()
            if thumb.startswith("https://") and not cover_url:
                cover_url = thumb
            dur = vid.get("duration")
            v_dur = int(round(dur)) if isinstance(dur, (int, float)) and dur > 0 else 0
            if v_dur > 0:
                duration_sec = max(duration_sec, v_dur)
            if vu.startswith("https://"):
                video_urls.append(vu)
                videos_meta.append({"url": vu, "thumbnail_url": thumb if thumb.startswith("https://") else "", "duration_sec": v_dur})

    likes = _safe_int(tweet.get("likes"))
    collects = _safe_int(tweet.get("bookmarks"))
    shares = _safe_int(tweet.get("retweets"))
    comments = _safe_int(tweet.get("replies"))
    views = _safe_int(tweet.get("views"))
    published_at = _parse_x_timestamp(tweet.get("created_at") or tweet.get("created_timestamp"))
    metrics = _make_metrics(likes, collects, shares, comments, views)

    full_raw = _build_raw_text(
        main_text=main_text,
        article_title=art_title,
        article_body=art_body,
        quote_author=q_author,
        quote_handle=q_handle,
        quote_text=q_text,
        quote_url=q_url,
        external_links=external_links,
        video_urls=video_urls,
        duration_sec=duration_sec,
    )
    raw_metadata = _make_raw_metadata(
        author_name=author_name,
        author_handle=screen_name,
        published_at=published_at,
        metrics=metrics,
        x_provider="fxtwitter",
        quote_author=q_author,
        quote_handle=q_handle,
        quote_url=q_url,
        quote_present=bool(quoted_obj),
        external_links=external_links,
        blocked_external_links=blocked_ext,
        videos=videos_meta,
        video_duration_sec=duration_sec,
        article_title=art_title,
        has_article=bool(art_title or art_body),
    )
    out: dict[str, Any] = {
        "url": canonical_url,
        "account_id": owner_account_id,
        "raw_metadata": raw_metadata,
    }
    title_seed = art_title or (main_text.splitlines()[0] if main_text else "")
    if title_seed:
        out["title"] = title_seed[:300]
    author_fmt = _format_author(author_name, screen_name)
    if author_fmt:
        out["author"] = author_fmt
    if art_title or main_text:
        out["summary"] = (art_title or main_text)[:1000]
    if full_raw:
        out["raw_text"] = full_raw
    if cover_url:
        out["cover_url"] = cover_url[:2000]
    if duration_sec > 0:
        out["duration_sec"] = duration_sec
    if published_at:
        out["published_at"] = published_at
    for k, v in (("likes", likes), ("collects", collects), ("shares", shares), ("comments", comments), ("views", views)):
        if v is not None:
            out[k] = v
    out["metrics"] = metrics
    if art_title or art_body:
        out["is_article"] = True
    if quoted_obj:
        out["quoted_tweet"] = quoted_obj
    if external_links:
        out["external_links"] = external_links
    if video_urls:
        out["has_video"] = True
        out["video_urls"] = video_urls[:4]
        out["videos"] = videos_meta[:4]
    return out


def _fetch_fxtwitter(tweet_id: str, owner_account_id: str) -> dict[str, Any]:
    url = f"https://{FXTWITTER_HOST}/status/{tweet_id}"
    status, _ctype, body = _https_get_raw(
        url,
        allow_hosts={FXTWITTER_HOST},
        timeout=HTTP_TIMEOUT_SEC,
        max_bytes=MAX_DETAIL_BYTES,
    )
    if status == 404:
        raise RuntimeError("UNAVAILABLE:该推文已删除或不可见。")
    if status == 429:
        raise RuntimeError("RATE_LIMITED:FxTwitter 触发频率限制（429），请稍后再试。")
    if status != 200:
        raise RuntimeError(f"UNAVAILABLE:FxTwitter 暂未返回推文详情（HTTP {status}）。")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError("CONNECTOR_ERROR:FxTwitter 响应 JSON 无效。") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("CONNECTOR_ERROR:FxTwitter 响应格式异常。")
    code = payload.get("code")
    if code == 404:
        raise RuntimeError("UNAVAILABLE:该推文已删除或不可见。")
    if code == 429:
        raise RuntimeError("RATE_LIMITED:FxTwitter 触发频率限制（429），请稍后再试。")
    return _parse_fxtwitter_detail(payload, tweet_id, owner_account_id)


def _cmd_save_cookie(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="x_connector.py save-cookie", description="Save X session cookies (0600) and verify whoami.")
    parser.add_argument("--auth-token", default="", help="X auth_token cookie value")
    parser.add_argument("--ct0", default="", help="X ct0 CSRF cookie value")
    parser.add_argument("--screen-name", default="", help="Optional expected @screen_name")
    parser.add_argument("--rest-id", default="", help="Optional expected numeric rest_id")
    parser.add_argument("--user-id", default="", help="Optional numeric user_id alias for rest_id")
    parser.add_argument("--likes-query-id", default="", help="Optional GraphQL Likes queryId override")
    parser.add_argument("--bookmarks-query-id", default="", help="Optional GraphQL Bookmarks queryId override")
    parser.add_argument("--viewer-query-id", default="", help="Optional GraphQL Viewer queryId override")
    args = parser.parse_args(argv)

    auth_token = args.auth_token
    ct0 = args.ct0
    screen_name = args.screen_name
    rest_id = args.rest_id or args.user_id
    likes_qid = args.likes_query_id
    bm_qid = args.bookmarks_query_id
    vw_qid = args.viewer_query_id
    if (not auth_token or not ct0) and not sys.stdin.isatty():
        stdin_raw = sys.stdin.read().strip()
        if stdin_raw:
            try:
                obj = json.loads(stdin_raw)
            except json.JSONDecodeError:
                _emit(_respond(False, code="INVALID_REQUEST", message="stdin 必须是有效的 JSON 对象。", retryable=False))
                return 1
            if not isinstance(obj, dict):
                _emit(_respond(False, code="INVALID_REQUEST", message="stdin JSON 必须是对象。", retryable=False))
                return 1
            auth_token = auth_token or str(obj.get("auth_token") or "")
            ct0 = ct0 or str(obj.get("ct0") or "")
            screen_name = screen_name or str(obj.get("screen_name") or "")
            rest_id = rest_id or str(obj.get("user_id") or obj.get("rest_id") or "")
            likes_qid = likes_qid or str(obj.get("likes_query_id") or "")
            bm_qid = bm_qid or str(obj.get("bookmarks_query_id") or "")
            vw_qid = vw_qid or str(obj.get("viewer_query_id") or "")

    try:
        clean_tok = _validate_cookie_value(auth_token, "auth_token")
        clean_ct0 = _validate_cookie_value(ct0, "ct0")
    except ValueError as exc:
        _emit(_respond(False, code="INVALID_REQUEST", message=str(exc), retryable=False))
        return 1

    payload: dict[str, Any] = {
        "auth_token": clean_tok,
        "ct0": clean_ct0,
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    if screen_name.strip():
        payload["screen_name"] = screen_name.strip().lstrip("@")
    if rest_id.strip():
        payload["rest_id"] = rest_id.strip()
        payload["user_id"] = rest_id.strip()
    if likes_qid.strip():
        payload["likes_query_id"] = likes_qid.strip()
    if bm_qid.strip():
        payload["bookmarks_query_id"] = bm_qid.strip()
    if vw_qid.strip():
        payload["viewer_query_id"] = vw_qid.strip()

    try:
        target = _write_auth_config_atomic(payload)
        ident = _resolve_whoami(payload, verify_pinned=True)
        payload["account_id"] = ident["account_id"]
        if ident.get("rest_id"):
            payload["rest_id"] = ident["rest_id"]
        if ident.get("screen_name"):
            payload["screen_name"] = ident["screen_name"]
        payload["verified_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        _write_auth_config_atomic(payload, target)
        _emit(
            _respond(
                True,
                data={
                    "saved": True,
                    "verified": True,
                    "account_id": ident["account_id"],
                    "rest_id": ident.get("rest_id", ""),
                    "screen_name": ident.get("screen_name", ""),
                    "engine": ident["engine"],
                    "auth_path": str(target),
                    "message": f"已保存并验证 X 账号 @{ident['screen_name'] or ident['account_id']}（权限 0600）。",
                },
            )
        )
        return 0
    except Exception as exc:
        text = str(exc)
        if ":" in text and text.split(":", 1)[0].isupper():
            code, _, msg = text.partition(":")
            _emit(_respond(False, code=code, message=msg, retryable=(code in ("TIMEOUT", "UNAVAILABLE", "RATE_LIMITED")), secrets=(clean_tok, clean_ct0)))
        else:
            _emit(_respond(False, code="CONNECTOR_ERROR", message=text or "save-cookie 失败", retryable=False, secrets=(clean_tok, clean_ct0)))
        return 1


def handle_request(req: dict[str, Any]) -> dict[str, Any]:
    """Execute one Connector Protocol v1 request dict as a pure, thread-safe function (no stdio mutation)."""
    if not isinstance(req, dict):
        return _respond(False, code="INVALID_REQUEST", message="Request must be a JSON object.", retryable=False)
    secrets: tuple[str, ...] = ()
    try:
        action = str(req.get("action") or "")
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        settings = req.get("settings") if isinstance(req.get("settings"), dict) else {}
        auth_path = _auth_path()
        bird_bin = _find_bird()

        if action in ("health", "status"):
            auth_cfg = None
            auth_error = ""
            try:
                auth_cfg = _read_auth_config(auth_path)
            except RuntimeError as exc:
                auth_error = str(exc)
            if auth_cfg:
                secrets = (auth_cfg["auth_token"], auth_cfg["ct0"])
            available = bool(bird_bin or auth_cfg)
            if params.get("probe_session") is False:
                engine = "bird" if bird_bin else ("graphql" if auth_cfg else "none")
                msg = (
                    f"X 连接器就绪（引擎：{engine}，确认后校验登录态）"
                    if available
                    else f"尚未配置 X 登录态或 bird CLI。\n{_setup_guide(auth_path)}"
                )
                return _respond(
                    True,
                    data={
                        "available": available,
                        "logged_in": None,
                        "bird_available": bool(bird_bin),
                        "auth_file_present": auth_cfg is not None,
                        "auth_path": str(auth_path),
                        "engine": engine,
                        "message": msg,
                    },
                )
            if not available:
                return _respond(
                    True,
                    data={
                        "available": False,
                        "logged_in": False,
                        "bird_available": False,
                        "auth_file_present": False,
                        "auth_path": str(auth_path),
                        "code": "AUTH_REQUIRED",
                        "message": auth_error.split(":", 1)[-1] if auth_error else f"尚未配置 X 登录态。\n{_setup_guide(auth_path)}",
                    },
                )
            try:
                ident = _resolve_whoami(auth_cfg)
            except RuntimeError as exc:
                text = str(exc)
                code, _, msg = text.partition(":") if ":" in text else ("CONNECTOR_ERROR", "", text)
                if code in ("AUTH_REQUIRED", "AUTH_EXPIRED"):
                    return _respond(
                        True,
                        data={
                            "available": True,
                            "logged_in": False,
                            "bird_available": bool(bird_bin),
                            "auth_file_present": auth_cfg is not None,
                            "auth_path": str(auth_path),
                            "code": code,
                            "message": msg,
                        },
                    )
                raise
            return _respond(
                True,
                data={
                    "available": True,
                    "logged_in": True,
                    "account_id": ident["account_id"],
                    "rest_id": ident.get("rest_id", ""),
                    "screen_name": ident.get("screen_name", ""),
                    "bird_available": bool(bird_bin),
                    "auth_file_present": auth_cfg is not None,
                    "auth_path": str(auth_path),
                    "engine": ident["engine"],
                    "message": f"已连接 X 账号 @{ident['screen_name'] or ident['account_id']}（引擎：{ident['engine']}）。",
                },
            )

        if action == "auth_start":
            guide = _setup_guide(auth_path)
            return _respond(
                True,
                data={
                    "ready": False,
                    "pending": True,
                    "bird_available": bool(bird_bin),
                    "auth_path": str(auth_path),
                    "instructions": guide,
                    "message": guide,
                },
            )

        if action == "auth_poll":
            auth_cfg = _read_auth_config(auth_path)
            if auth_cfg:
                secrets = (auth_cfg["auth_token"], auth_cfg["ct0"])
            ident = _resolve_whoami(auth_cfg)
            return _respond(
                True,
                data={
                    "ready": True,
                    "pending": False,
                    "logged_in": True,
                    "account_id": ident["account_id"],
                    "rest_id": ident.get("rest_id", ""),
                    "screen_name": ident.get("screen_name", ""),
                    "engine": ident["engine"],
                    "message": f"X 账号 @{ident['screen_name'] or ident['account_id']} 已就绪。",
                },
            )

        if action == "list_favorites":
            auth_cfg = _read_auth_config(auth_path)
            if auth_cfg:
                secrets = (auth_cfg["auth_token"], auth_cfg["ct0"])
            pre_ident = _resolve_whoami(auth_cfg)
            sync_mode = _resolve_sync_mode(params, settings)
            if pre_ident["engine"] == "bird" and not auth_cfg and sync_mode == "likes":
                raise RuntimeError(
                    "CONNECTOR_ERROR:当前连接方式仅支持书签，请配置含数字账号 ID 的 X Cookie 以同步红心点赞，或切换为仅书签。"
                )
            _call_gap_sleep()
            if pre_ident["engine"] == "bird" and (sync_mode == "bookmarks" or not auth_cfg):
                page = _list_favorites_bird(params, auth_cfg, sync_mode=sync_mode)
            else:
                if not auth_cfg:
                    raise RuntimeError(f"AUTH_REQUIRED:缺少 X 登录态。\n{_setup_guide(auth_path)}")
                page = _list_favorites_graphql(params, auth_cfg, ident=pre_ident, settings=settings)
            post_ident = _resolve_whoami(auth_cfg)
            if post_ident["account_id"] != pre_ident["account_id"]:
                raise RuntimeError("ACCOUNT_CHANGED:请求前后检测到 X 登录账号变化，已拒绝写入以防混号。")
            page["account_id"] = pre_ident["account_id"]
            page["rest_id"] = pre_ident.get("rest_id", "")
            page["screen_name"] = pre_ident.get("screen_name", "")
            return _respond(True, data=page)

        if action == "fetch_detail":
            tweet_id = _extract_tweet_id(params)
            auth_cfg = _read_auth_config(auth_path)
            if auth_cfg:
                secrets = (auth_cfg["auth_token"], auth_cfg["ct0"])
            pre_ident = _resolve_whoami(auth_cfg)
            _call_gap_sleep()
            # FxTwitter returns the TWEET AUTHOR, never the self account; always bind account_id from whoami.
            detail = _fetch_fxtwitter(tweet_id, pre_ident["account_id"])
            detail["account_id"] = pre_ident["account_id"]
            return _respond(True, data=detail)

        return _respond(False, code="UNKNOWN_ACTION", message=f"Unsupported action: {action}", retryable=False)
    except Exception as exc:
        text = str(exc)
        if ":" in text and text.split(":", 1)[0].isupper():
            code, _, msg = text.partition(":")
            return _respond(
                False,
                code=code,
                message=msg,
                retryable=(
                    code not in (
                        "AUTH_REQUIRED",
                        "AUTH_EXPIRED",
                        "CAPTCHA_REQUIRED",
                        "RISK_CONTROL",
                        "CLI_MISSING",
                        "ACCOUNT_CHANGED",
                        "ACCOUNT_UNVERIFIED",
                        "FAV_LIST_MISSING",
                        "INVALID_ID",
                        "UNAVAILABLE",
                        "SSRF_BLOCKED",
                        "HOST_BLOCKED",
                        "URL_BLOCKED",
                    )
                ),
                secrets=secrets,
            )
        return _respond(False, code="CONNECTOR_ERROR", message=text or "X connector failure", secrets=secrets)


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "save-cookie":
        return _cmd_save_cookie(sys.argv[2:])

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
