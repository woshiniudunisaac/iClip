"""Xiaohongshu read-only External Connector v1 (loopback MCP bridge with strict allowlist).

Domain: Open-Core Built-in Connector (Xiaohongshu loopback MCP read-only bridge).
IO: Connects strictly to http://127.0.0.1:<port>/mcp (no proxy, no redirects), delegates publish
    quiet checks to optional ~/.config/iclip/quiet_window.json (or ICLIP_QUIET_STATE_FILE), allows only 4 read-only tools.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import random
import re
import sys
import time
from typing import Any, Callable
import urllib.error
import urllib.request

ALLOWED_TOOLS = frozenset(("check_login_status", "get_login_qrcode", "get_my_profile", "get_feed_detail"))
MAX_RESPONSE_BYTES = 12 * 1024 * 1024
MAX_QR_BYTES = 1024 * 1024
DEFAULT_MCP_TIMEOUT_SEC = 60.0
DEFAULT_QUIET_PATH = Path.home() / ".config" / "iclip" / "quiet_window.json"
# Banner format: "✅ 已登录\n用户名: %s\n\n你可以使用其他功能了。" — only [ \t] may follow the colon, otherwise an empty
# username would swallow the next line ("你可以使用其他功能了。") as the account name.
_PLAIN_TEXT_USER_RE = re.compile(r"(?:用户名|昵称|账号|用户|username|nickname)[ \t]*[:：][ \t]*([^\r\n]+)", re.IGNORECASE)
# Random pause between consecutive MCP tool calls inside one connector process (each call is a browser navigation).
CALL_GAP_RANGE_SEC = (3.2, 5.2)
CALL_GAP_ENV = "ICLIP_XHS_CALL_GAP_SEC"  # test hook: "lo,hi" (or a single number); never raises the floor in production
# ASCII-only word boundary: Chinese text/note ids glue to digits ("限流429", "64a429bf-…") so \b is unreliable.
_RE_HTTP_429 = re.compile(r"(?<![0-9A-Za-z_-])429(?![0-9A-Za-z_-])")
_RE_BLOCKED = re.compile(r"(?<![0-9A-Za-z_-])blocked(?![0-9A-Za-z_-])")
_PLAIN_TEXT_LOGGED_IN_PREFIXES = ("✅ 已登录", "已登录", "你当前已处于登录状态")


def _load_radar_quiet() -> Any | None:
    """Import canonical radar_quiet module from sibling directory first, then parent engine dir."""
    here = Path(__file__).resolve().parent
    for candidate in (here, here.parent):
        if (candidate / "radar_quiet.py").is_file():
            s = str(candidate)
            if s not in sys.path:
                sys.path.insert(0, s)
            try:
                import radar_quiet  # type: ignore[import-not-found]

                return radar_quiet
            except Exception:
                return None
    return None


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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        raise RuntimeError("CONNECTOR_ERROR:禁止小红书本地连接器重定向。")


def _check_quiet_guard() -> tuple[bool, str]:
    """Check optional publish quiet-window state file (env ICLIP_QUIET_STATE_FILE or ~/.config/iclip/quiet_window.json).

    If a downstream module (radar_quiet.py) is installed alongside this connector, delegate to it.
    Otherwise, if no quiet-window file exists, proceed with standard rate limiting; if present and active
    or malformed, fail closed to protect the account.
    """
    env_path = os.environ.get("ICLIP_QUIET_STATE_FILE", "").strip()
    quiet_path = Path(env_path).expanduser() if env_path else DEFAULT_QUIET_PATH
    rq = _load_radar_quiet()
    if rq is not None and quiet_path.exists():
        if rq.active(quiet_path):
            st = rq.read_state(quiet_path)
            reason = str(st.get("paused_reason") or "").strip() if isinstance(st, dict) else ""
            return True, reason or "发稿避峰静默窗口生效中或状态异常，已暂停小红书读取。"
        return False, ""
    if not quiet_path.exists():
        return False, ""
    try:
        st = json.loads(quiet_path.read_text(encoding="utf-8"))
        if not isinstance(st, dict):
            return True, "静默策略文件格式异常，已保守暂停小红书读取。"
        if st.get("active") is True or st.get("paused") is True:
            return True, str(st.get("paused_reason") or st.get("reason") or "发稿避峰静默窗口生效中，已暂停小红书读取。")
        until_ts = st.get("paused_until") or st.get("until") or 0
        if isinstance(until_ts, (int, float)) and until_ts > time.time():
            return True, str(st.get("paused_reason") or st.get("reason") or "发稿避峰静默窗口生效中，已暂停小红书读取。")
    except (OSError, ValueError):
        return True, "静默策略文件读取失败，已保守暂停小红书读取。"
    return False, ""


def _classify_risk_error(text: str) -> tuple[str, str, bool] | None:
    """Preserve captcha/verify, rate-limit, risk-control, and auth signals without downgrading."""
    low = (text or "").lower()
    if any(tok in text for tok in ("验证码", "人机验证", "滑块", "安全验证")) or any(
        tok in low for tok in ("captcha", "verify_required", "verify required")
    ):
        return "CAPTCHA_REQUIRED", "小红书要求本人完成人机验证，已暂停，请亲自处理。", False
    if any(tok in text for tok in ("频繁", "限流", "请求过多", "稍后再试")) or any(
        tok in low for tok in ("rate limit", "rate_limited", "too many requests")
    ) or _RE_HTTP_429.search(low):
        return "RATE_LIMITED", "小红书触发访问频率限制，已暂停。", True
    if any(tok in text for tok in ("风控", "异常访问", "账号异常", "安全限制")) or any(
        tok in low for tok in ("risk_control", "risk control")
    ) or _RE_BLOCKED.search(low):
        return "RISK_CONTROL", "小红书触发风控限制，已暂停。", False
    if _needs_login(text):
        return "AUTH_REQUIRED", "小红书尚未登录或登录已失效，请本人扫码。", False
    return None


def _classify_rpc_error_obj(err_obj: Any) -> tuple[str, str, bool] | None:
    """Classify structured JSON-RPC / HTTP error codes before falling back to text matching."""
    codes: list[Any] = []
    texts: list[str] = []
    if isinstance(err_obj, dict):
        for k in ("code", "status", "status_code"):
            if err_obj.get(k) is not None:
                codes.append(err_obj[k])
        data = err_obj.get("data")
        if isinstance(data, dict):
            for k in ("code", "status", "status_code"):
                if data.get(k) is not None:
                    codes.append(data[k])
            if isinstance(data.get("message"), str):
                texts.append(data["message"])
        elif isinstance(data, str):
            texts.append(data)
        if isinstance(err_obj.get("message"), str):
            texts.append(err_obj["message"])
    elif isinstance(err_obj, str):
        texts.append(err_obj)

    for raw_code in codes:
        if isinstance(raw_code, bool):
            continue
        if isinstance(raw_code, int):
            if raw_code == 429:
                return "RATE_LIMITED", "小红书触发访问频率限制（429），已暂停。", True
            if raw_code == 401:
                return "AUTH_REQUIRED", "小红书登录已失效或未授权，已暂停，请本人扫码。", False
            if raw_code in (403, 461):
                return "RISK_CONTROL", "小红书触发风控限制，已暂停。", False
        elif isinstance(raw_code, str):
            up = raw_code.strip().upper()
            if up in ("429", "RATE_LIMITED", "TOO_MANY_REQUESTS", "QUOTA_EXCEEDED"):
                return "RATE_LIMITED", "小红书触发访问频率限制（429），已暂停。", True
            if up in ("401", "AUTH_REQUIRED", "AUTH_EXPIRED", "UNAUTHORIZED"):
                return "AUTH_REQUIRED", "小红书登录已失效或未授权，已暂停，请本人扫码。", False
            if up in ("CAPTCHA_REQUIRED", "VERIFY_REQUIRED"):
                return "CAPTCHA_REQUIRED", "小红书要求本人完成人机验证，已暂停，请亲自处理。", False
            if up in ("403", "461", "RISK_CONTROL", "FORBIDDEN"):
                return "RISK_CONTROL", "小红书触发风控限制，已暂停。", False

    combined = " ".join(t for t in texts if t)
    if combined:
        return _classify_risk_error(combined)
    return None


def _parse_rpc_frame(raw: str, req_id: int) -> dict[str, Any]:
    candidates = [raw] + [line[5:].strip() for line in reversed(raw.splitlines()) if line.startswith("data:")]
    for text in candidates:
        if not text:
            continue
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("id") == req_id:
            if "error" in obj and obj["error"] is not None:
                classified = _classify_rpc_error_obj(obj["error"])
                if classified:
                    raise RuntimeError(f"{classified[0]}:{classified[1]}")
                raise RuntimeError("CONNECTOR_ERROR:连接器拒绝了请求，请检查授权或平台验证。")
            result = obj.get("result")
            if isinstance(result, dict):
                if result.get("isError") is True:
                    first_txt = ""
                    for block in result.get("content") or []:
                        if isinstance(block, dict) and isinstance(block.get("text"), str):
                            first_txt = block["text"]
                            break
                    classified = _classify_risk_error(first_txt)
                    if classified:
                        raise RuntimeError(f"{classified[0]}:{classified[1]}")
                    raise RuntimeError("CONNECTOR_ERROR:小红书连接器返回错误，请检查授权或平台限制。")
                return result
    raise RuntimeError("CONNECTOR_ERROR:小红书连接器未返回可识别的 JSON-RPC 响应。")


def _needs_login(text: str) -> bool:
    return any(tok in text for tok in ("未登录", "未登陆", "登录已过期", "登录已失效", "请先登录", "需要登录"))


def _extract_payload(result: dict[str, Any], *, allow_auth_text: bool = False) -> dict[str, Any]:
    structured = result.get("structuredContent")
    plain_texts: list[str] = []
    if isinstance(structured, dict) and structured:
        out = structured
    else:
        out = None
        for block in result.get("content") or []:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                txt = block["text"]
                try:
                    parsed = json.loads(txt)
                    if isinstance(parsed, (dict, list)):
                        if out is None:
                            out = {"items": parsed} if isinstance(parsed, list) else parsed
                        continue
                except json.JSONDecodeError:
                    pass
                plain_texts.append(txt)
        if out is None:
            out = result
    # Always classify non-JSON / plain-text blocks even when isError is False (captcha/rate-limit/risk).
    for txt in plain_texts:
        classified = _classify_risk_error(txt)
        if classified and not (allow_auth_text and classified[0] == "AUTH_REQUIRED"):
            raise RuntimeError(f"{classified[0]}:{classified[1]}")
    if out.get("ok") is False or out.get("success") is False or (out.get("error") is not None):
        err_val = out.get("error")
        classified = _classify_rpc_error_obj(err_val) if err_val is not None else _classify_rpc_error_obj(out)
        if not classified:
            err_blob = json.dumps(err_val if err_val is not None else out.get("message") or "", ensure_ascii=False)
            classified = _classify_risk_error(err_blob)
        if classified:
            raise RuntimeError(f"{classified[0]}:{classified[1]}")
        raise RuntimeError("CONNECTOR_ERROR:小红书连接器返回失败载荷。")
    return out


def _extract_owner_ref(value: dict[str, Any]) -> tuple[str, str] | None:
    """Extract the typed self-account reference ("userid"|"redid", value) — never from note authors.

    Identifiers of different kinds are NOT comparable (userId vs redId), so callers must only compare equal kinds.

    Absent or null fields are treated as missing (allowing caller pre/post dual-checks).
    Explicit non-null invalid types or malformed strings fail closed with ACCOUNT_UNVERIFIED.
    """
    def _clean_present(val: Any, key: str) -> str:
        if not isinstance(val, str):
            raise RuntimeError(f"ACCOUNT_UNVERIFIED:小红书响应内本人账号标识（{key}）类型无效，必须为非空字符串，已拒绝写入以防混号。")
        s = val.strip()
        if not s or len(s) > 128 or s.lower() in ("0", "null", "undefined", "unknown", "none"):
            raise RuntimeError(f"ACCOUNT_UNVERIFIED:小红书响应内本人账号标识（{key}）格式无效，已拒绝写入以防混号。")
        if not all(ch.isalnum() or ch in "-_." for ch in s) or not any(ch.isalnum() for ch in s):
            raise RuntimeError(f"ACCOUNT_UNVERIFIED:小红书响应内本人账号标识（{key}）包含非法字符，已拒绝写入以防混号。")
        return s

    d1 = value.get("data") if isinstance(value.get("data"), dict) else None
    d2 = d1.get("data") if isinstance(d1, dict) and isinstance(d1.get("data"), dict) else None
    profile_nodes: list[dict[str, Any]] = []
    for profile in (d2, d1, value):
        if not isinstance(profile, dict):
            continue
        profile_nodes.append(profile)
        for container_key in ("basicInfo", "basic_info", "userBasicInfo", "user_basic_info", "user", "profile", "account"):
            node = profile.get(container_key)
            if isinstance(node, dict):
                profile_nodes.append(node)

    primary_ids: list[str] = []
    for node in profile_nodes:
        for k in ("userId", "user_id", "account_id", "accountId", "open_id", "openId"):
            if k not in node or node[k] is None:
                continue
            hit = _clean_present(node[k], k)
            if hit not in primary_ids:
                primary_ids.append(hit)
    if len(primary_ids) > 1:
        raise RuntimeError("ACCOUNT_CHANGED:小红书响应内本人账号标识矛盾，已拒绝写入以防混号。")

    fallback_ids: list[str] = []
    for node in profile_nodes:
        for k in ("redId", "red_id"):
            if k not in node or node[k] is None:
                continue
            hit = _clean_present(node[k], k)
            if hit not in fallback_ids:
                fallback_ids.append(hit)
    if len(fallback_ids) > 1:
        raise RuntimeError("ACCOUNT_CHANGED:小红书响应内本人账号标识矛盾，已拒绝写入以防混号。")
    if primary_ids:
        return ("userid", primary_ids[0])
    return ("redid", fallback_ids[0]) if fallback_ids else None


def _extract_owner_id(value: dict[str, Any]) -> str:
    ref = _extract_owner_ref(value)
    return ref[1] if ref else ""


def _call_gap_range() -> tuple[float, float]:
    raw = os.environ.get(CALL_GAP_ENV, "").strip()
    if raw:
        try:
            parts = [max(0.0, float(x)) for x in raw.split(",") if x.strip()]
            if len(parts) == 1:
                return parts[0], parts[0]
            if len(parts) >= 2:
                return min(parts[0], parts[1]), max(parts[0], parts[1])
        except ValueError:
            pass
    return CALL_GAP_RANGE_SEC


class LoopbackXhsMCP:
    def __init__(
        self,
        port: int,
        *,
        timeout: float = DEFAULT_MCP_TIMEOUT_SEC,
        sleep: Callable[[float], None] | None = None,
        uniform: Callable[[float, float], float] | None = None,
        gap_range: tuple[float, float] | None = None,
    ) -> None:
        if type(port) is not int or not (1024 <= port <= 65535):
            raise ValueError("INVALID_PORT:小红书端口必须在 1024–65535 之间。")
        self._sleep = sleep or time.sleep
        self._uniform = uniform or random.uniform
        self.gap_range = gap_range or _call_gap_range()
        self._tool_calls = 0
        self.port = port
        self.endpoint = f"http://127.0.0.1:{port}/mcp"
        self.timeout = timeout
        self.seq = 0
        self.headers: dict[str, str] = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        self.tools: dict[str, dict[str, Any]] = {}

    def _rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any] | None:
        self.seq += 1
        notify = method == "notifications/initialized"
        body_obj: dict[str, Any] = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            body_obj["id"] = self.seq
        req = urllib.request.Request(
            self.endpoint,
            data=json.dumps(body_obj, ensure_ascii=False).encode("utf-8"),
            headers=dict(self.headers),
            method="POST",
        )
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                if method == "initialize":
                    sid = resp.headers.get("mcp-session-id")
                    if sid:
                        self.headers["mcp-session-id"] = sid
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise RuntimeError("CONNECTOR_ERROR:小红书连接器响应超出上限。")
                if notify:
                    return None
                return _parse_rpc_frame(raw.decode("utf-8", errors="replace"), self.seq)
        except urllib.error.HTTPError as exc:
            body_text = ""
            try:
                raw_err = exc.read(4096) if exc.fp is not None else b""
                body_text = raw_err.decode("utf-8", errors="replace") if isinstance(raw_err, (bytes, bytearray)) else str(raw_err or "")
            except Exception:
                body_text = ""
            if exc.code == 429:
                raise RuntimeError("RATE_LIMITED:小红书触发 HTTP 429 频率限制，已暂停。") from exc
            if exc.code == 401:
                raise RuntimeError("AUTH_REQUIRED:小红书登录已失效或未授权，已暂停，请本人扫码。") from exc
            if exc.code in (403, 461):
                classified = _classify_risk_error(body_text or str(exc.reason or ""))
                if classified:
                    raise RuntimeError(f"{classified[0]}:{classified[1]}") from exc
                raise RuntimeError("RISK_CONTROL:小红书触发风控限制，已暂停。") from exc
            classified = _classify_risk_error(body_text or str(exc.reason or ""))
            if classified:
                raise RuntimeError(f"{classified[0]}:{classified[1]}") from exc
            raise RuntimeError(f"CONNECTOR_ERROR:本机小红书 MCP 返回 HTTP {exc.code}。") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"XHS_OFFLINE:未连接到本机小红书 MCP（{self.endpoint}）。") from exc

    def connect(self) -> None:
        init = self._rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "iclip-xhs-connector", "version": "1.0.0"},
            },
        )
        proto = (init or {}).get("protocolVersion")
        if isinstance(proto, str) and proto.strip():
            self.headers["mcp-protocol-version"] = proto.strip()
        self._rpc("notifications/initialized", {})
        listing = self._rpc("tools/list", {}) or {}
        for tool in listing.get("tools") or []:
            if isinstance(tool, dict) and isinstance(tool.get("name"), str):
                self.tools[tool["name"]] = tool

    def supports_favorites(self) -> bool:
        spec = self.tools.get("get_my_profile")
        if not spec:
            return False
        tab = ((spec.get("inputSchema") or {}).get("properties") or {}).get("tab")
        if not isinstance(tab, dict):
            return False
        enum_vals = tab.get("enum")
        if isinstance(enum_vals, list):
            return "fav" in enum_vals
        return True

    def cursor_is_int(self) -> bool | None:
        spec = self.tools.get("get_my_profile")
        if not spec:
            return None
        cur = ((spec.get("inputSchema") or {}).get("properties") or {}).get("cursor")
        if not isinstance(cur, dict):
            return None
        return cur.get("type") == "integer"

    def call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name not in ALLOWED_TOOLS:
            raise RuntimeError(f"TOOL_FORBIDDEN:禁止调用非只读工具 {name}。")
        if name not in self.tools:
            raise RuntimeError(f"TOOL_MISSING:当前小红书连接器缺少只读工具 {name}。")
        self._pace()
        return self._rpc("tools/call", {"name": name, "arguments": args}) or {}

    def _pace(self) -> None:
        """Random 3.2–5.2s pause between consecutive tool calls (each one is a real browser navigation)."""
        if self._tool_calls > 0:
            lo, hi = self.gap_range
            if hi > 0:
                self._sleep(self._uniform(lo, hi))
        self._tool_calls += 1


def _extract_plain_text_owner_id(text: str, *, port: int = 18060) -> str:
    """Extract the nickname from plain-text MCP login banners (weak identifier).

    Never falls back to a shared constant: that made every account look identical and defeated mixed-account checks.
    """
    for match in _PLAIN_TEXT_USER_RE.finditer(text or ""):
        candidate = match.group(1).strip()
        if (
            candidate
            and len(candidate) <= 128
            and candidate.lower() not in ("0", "null", "undefined", "unknown", "none")
            and not any(ord(ch) < 32 or ord(ch) == 127 for ch in candidate)
        ):
            return candidate
    raise RuntimeError("ACCOUNT_UNVERIFIED:小红书登录横幅未包含可识别的用户名，无法核对账号身份，已拒绝以防混号。")


def _is_plain_text_logged_in(text: str) -> bool:
    stripped = (text or "").strip()
    if not stripped or stripped.startswith(("{", "[")):
        return False
    if stripped.startswith(_PLAIN_TEXT_LOGGED_IN_PREFIXES):
        return True
    low = stripped.lower()
    return "logged in" in low and "not logged in" not in low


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
    """Extract read-only engagement counters from XHS interactInfo/noteCard/note."""
    stat_nodes: list[dict[str, Any]] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        for key in ("interactInfo", "interact_info", "stats", "statistics"):
            sub = node.get(key)
            if isinstance(sub, dict):
                stat_nodes.append(sub)
        stat_nodes.append(node)

    key_map = {
        "likes": ("likedCount", "liked_count", "likeCount", "like_count", "likes"),
        "collects": ("collectedCount", "collected_count", "collectCount", "collect_count", "collects"),
        "shares": ("shareCount", "share_count", "sharedCount", "shared_count", "shares"),
        "comments": ("commentCount", "comment_count", "comments"),
        "views": ("viewCount", "view_count", "views", "readCount"),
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


def _parse_login_ref(
    result: dict[str, Any], *, port: int = 18060, require_owner: bool = True
) -> tuple[dict[str, Any], tuple[str, str] | None]:
    """Parse login status; ref is ("userid"|"redid"|"name", value). "name" is a weak banner nickname.

    require_owner=False (health only) tolerates a plain-text banner without a username instead of ACCOUNT_UNVERIFIED.
    """
    v = _extract_payload(result, allow_auth_text=True)
    data = v.get("data") if isinstance(v.get("data"), dict) else v
    blocks = result.get("content") if isinstance(result.get("content"), list) else []
    text = next((b["text"].strip() for b in blocks if isinstance(b, dict) and isinstance(b.get("text"), str)), "")

    qr_b64 = next((b.get("data") for b in blocks if isinstance(b, dict) and b.get("type") == "image" and isinstance(b.get("data"), str)), None)
    if not qr_b64 and isinstance(data.get("qr_image"), str):
        qr_b64 = data["qr_image"]
    if qr_b64:
        clean_b64 = qr_b64.split(",", 1)[1] if "," in qr_b64 else qr_b64
        raw = base64.b64decode("".join(clean_b64.split()), validate=True)
        if not raw or len(raw) > MAX_QR_BYTES:
            raise ValueError("二维码大小异常。")
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif raw.startswith(b"\xff\xd8"):
            mime = "image/jpeg"
        else:
            raise ValueError("二维码不是有效 PNG/JPEG。")
        return (
            {
                "ready": False,
                "pending": True,
                "qr_data_url": f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}",
                "message": "请使用独立不发稿调研号本人扫码，确认后点击「我已完成授权」。",
            },
            None,
        )

    flag = None
    for k in ("is_logged_in", "logged_in", "isLoggedIn"):
        if isinstance(data.get(k), bool):
            flag = data[k]
            break
    plain_logged_in = _is_plain_text_logged_in(text)
    if flag is False or _needs_login(text):
        return {"ready": False, "pending": False, "message": "小红书尚未登录或已失效，请本人扫码。"}, None
    if flag is True or plain_logged_in:
        out: dict[str, Any] = {"ready": True, "pending": False, "message": "小红书已登录。"}
        # Always validate explicit JSON owner identity fields first (rejects invalid types like bool/int/dict).
        ref = _extract_owner_ref(v)
        if ref is None and plain_logged_in:
            try:
                ref = ("name", _extract_plain_text_owner_id(text, port=port))
            except RuntimeError:
                if require_owner:
                    raise
        if ref is not None:
            out["account_id"] = ref[1]
        return out, ref
    raise ValueError("未能确认小红书登录状态，请稍后复查。")


def _parse_login_ex(result: dict[str, Any], *, port: int = 18060) -> tuple[dict[str, Any], bool]:
    """Back-compat wrapper: (login, is_strong) where strong means a structured userId/redId."""
    out, ref = _parse_login_ref(result, port=port)
    return out, bool(ref and ref[0] != "name")


def _parse_login(result: dict[str, Any], *, port: int = 18060, require_owner: bool = True) -> dict[str, Any]:
    out, _ = _parse_login_ref(result, port=port, require_owner=require_owner)
    return out


def _parse_favorites(result: dict[str, Any]) -> dict[str, Any]:
    v = _extract_payload(result)
    outer = v.get("data") if isinstance(v.get("data"), dict) else v
    data = outer.get("data") if isinstance(outer.get("data"), dict) else outer
    tab = data.get("tab")
    if isinstance(tab, str) and tab.strip() and tab.strip().lower() not in ("fav", "favorites"):
        raise RuntimeError(f"TAB_MISMATCH:连接器返回了非收藏页签（{tab.strip()}），已停止以防误收。")
    rows = next((data[k] for k in ("notes", "feeds", "items") if isinstance(data.get(k), list)), None)
    if rows is None:
        raise RuntimeError("FAV_LIST_MISSING:未收到收藏列表，请确认连接器支持 tab=fav。")
    items: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        card = row.get("noteCard") or row.get("note_card") or row
        if not isinstance(card, dict):
            card = row
        note_id = str(row.get("id") or row.get("noteId") or row.get("note_id") or card.get("noteId") or card.get("note_id") or "").strip()
        if not note_id or not all(ch.isalnum() or ch in "-_" for ch in note_id):
            continue
        title = str(card.get("displayTitle") or card.get("title") or row.get("title") or "").strip()
        user = card.get("user") if isinstance(card.get("user"), dict) else {}
        author = str(user.get("nickname") or user.get("nickName") or row.get("author") or "").strip()
        summary = str(card.get("desc") or card.get("summary") or "").strip()
        token = str(row.get("xsecToken") or row.get("xsec_token") or "").strip()
        url = f"https://www.xiaohongshu.com/explore/{note_id}"
        cover = card.get("cover") if isinstance(card.get("cover"), dict) else {}
        cover_url = str(cover.get("urlDefault") or cover.get("url") or card.get("cover_url") or "").strip()
        if not cover_url and isinstance(card.get("cover"), str):
            cover_url = card["cover"].strip()
        entry: dict[str, Any] = {
            "work_key": f"xiaohongshu:{note_id}",
            "url": url,
            "canonical_url": url,
            "platform": "xiaohongshu",
            "title": (title or url)[:300],
            "author": author[:120],
            "summary": summary[:1000],
            "needs_detail": bool(token),
        }
        if cover_url.startswith("//"):
            cover_url = "https:" + cover_url
        elif cover_url.startswith("http://"):
            # WKWebView (ATS) blocks cleartext covers; XHS CDN serves the same path over https.
            cover_url = "https://" + cover_url[len("http://"):]
        if cover_url.startswith("https://"):
            entry["cover_url"] = cover_url[:2000]
        metrics = _extract_metrics(card, row)
        for mk, mv in metrics.items():
            entry[mk] = mv
        if token and len(token) < 4096:
            entry["detail_token"] = token
        for ct_node in (row, card):
            for ct_key in ("collect_time", "collectTime", "favoriteTime", "collectedAt", "favoritedAt", "collected_at", "favorited_at"):
                if ct_node.get(ct_key) is not None:
                    entry["collected_at"] = ct_node[ct_key]
                    break
            if "collected_at" in entry:
                break
        items.append(entry)

    has_more = bool(data.get("has_more") or data.get("hasMore"))
    next_cursor = None
    for k in ("next_cursor", "nextCursor", "cursor"):
        val = data.get(k)
        if val is not None and str(val).strip() not in ("", "0"):
            next_cursor = str(val).strip()
            break
    out: dict[str, Any] = {"items": items, "has_more": has_more, "next_cursor": next_cursor}
    if items and not any(it.get("collected_at") is not None for it in items):
        out["collected_at_supported"] = False
        out["list_order"] = "collected_desc"
    owner_ref = _extract_owner_ref(v)
    if owner_ref:
        out["account_id"] = owner_ref[1]
        out["_owner_kind"] = owner_ref[0]  # internal; stripped before responding
    return out


def _require_xhs_owner(client: LoopbackXhsMCP) -> tuple[str, tuple[str, str]]:
    """Return (account_id, typed_ref); ref kind is userid/redid (strong) or name (weak banner nickname)."""
    login, ref = _parse_login_ref(client.call_tool("check_login_status", {}), port=getattr(client, "port", 18060))
    if not login["ready"] or not login.get("account_id") or ref is None:
        raise RuntimeError("AUTH_REQUIRED:未能核对当前小红书账号身份，已拒绝读取以防混号。")
    return str(login["account_id"]), ref


def _is_strong(ref: tuple[str, str]) -> bool:
    return ref[0] != "name"


def _profile_owner_ref(client: LoopbackXhsMCP) -> tuple[str, str] | None:
    """Stable id (userBasicInfo.redId/userId) from get_my_profile; replaces the old redundant login post-check."""
    return _extract_owner_ref(_extract_payload(client.call_tool("get_my_profile", {"tab": "fav"})))


def _settle_owner(
    client: LoopbackXhsMCP,
    pre_owner: str,
    pre_ref: tuple[str, str],
    resp_ref: tuple[str, str] | None,
    *,
    profile_fallback: bool = False,
) -> tuple[str, str]:
    """Decide the account_id to report and verify identity. Returns (account_id, error_message_or_"").

    Only identifiers of the SAME kind are ever compared (userId vs redId vs banner nickname are different namespaces).
    - Strong login id (userId/redId): compare with the response id when same kind, otherwise re-check login once.
    - Weak login id (plain-text nickname): always run a login post-check first (fail-closed on mid-request switch or
      logout), then report the response's stable id when present; for detail, which has no self id, fetch
      get_my_profile once so list/detail agree. Falls back to the nickname only when no stable id is available.
    """
    if _is_strong(pre_ref):
        if resp_ref and resp_ref[0] == pre_ref[0]:
            if resp_ref[1] != pre_ref[1]:
                return pre_owner, "小红书响应账号标识与当前登录账号不一致，已拒绝写入以防混号。"
        else:
            _, post_ref = _require_xhs_owner(client)
            if post_ref != pre_ref:
                return pre_owner, "拉取小红书数据前后检测到账号变化，已拒绝写入以防混号。"
        return pre_owner, ""
    _, post_ref = _require_xhs_owner(client)
    if post_ref != pre_ref:
        return pre_owner, "拉取小红书数据前后检测到账号变化，已拒绝写入以防混号。"
    if resp_ref is None and profile_fallback:
        resp_ref = _profile_owner_ref(client)
    if resp_ref is not None:
        return resp_ref[1], ""
    return pre_owner, ""


def handle_request(req: dict[str, Any]) -> dict[str, Any]:
    """Execute one Connector Protocol v1 request dict as a pure, thread-safe function (no stdio mutation)."""
    if not isinstance(req, dict):
        return _respond(False, code="INVALID_REQUEST", message="Request must be a JSON object.", retryable=False)
    try:
        action = str(req.get("action") or "")
        if action not in ("health", "auth_start", "auth_poll", "list_favorites", "fetch_detail"):
            return _respond(False, code="UNKNOWN_ACTION", message=f"Unsupported action: {action}", retryable=False)
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        settings = req.get("settings") if isinstance(req.get("settings"), dict) else {}
        port = settings.get("endpoint_port", 18060)

        # Every action that drives the browser (health with probe, auth, list, detail) honours the publish quiet window.
        # health with probe_session=False only talks MCP protocol (no navigation), so it stays available.
        touches_browser = action in ("list_favorites", "fetch_detail", "auth_start", "auth_poll") or (
            action == "health" and params.get("probe_session") is not False
        )
        if touches_browser:
            is_quiet, reason = _check_quiet_guard()
            if is_quiet:
                return _respond(False, code="RISK_CONTROL", message=reason, retryable=True)

        client = LoopbackXhsMCP(port)
        client.connect()

        if action == "health":
            has_fav = client.supports_favorites()
            if params.get("probe_session") is False:
                msg = "本地小红书 MCP 可达（确认后检测登录状态）" if has_fav else "已连接，但当前小红书 MCP 不支持 tab=fav 收藏页。"
                return _respond(True, data={"available": has_fav, "logged_in": None, "message": msg})
            login = _parse_login(client.call_tool("check_login_status", {}), port=port, require_owner=False)
            ready = login["ready"] and has_fav
            msg = login["message"] if has_fav else "已连接，但当前小红书 MCP 不支持 tab=fav 收藏页。"
            return _respond(True, data={"available": True, "logged_in": ready, "message": msg})

        if action == "auth_start":
            return _respond(True, data=_parse_login(client.call_tool("get_login_qrcode", {}), port=port))

        if action == "auth_poll":
            login, login_ref = _parse_login_ref(client.call_tool("check_login_status", {}), port=port)
            if login["ready"] and not client.supports_favorites():
                login["ready"] = False
                login["message"] = "已登录，但该连接器缺少「我的收藏」页签支持。"
            elif login["ready"] and login_ref is not None and not _is_strong(login_ref):
                # Bind the authorization to the stable redId/userId (same id list/detail will report), not the nickname.
                prof_ref = _profile_owner_ref(client)
                if prof_ref:
                    login["account_id"] = prof_ref[1]
            return _respond(True, data=login)

        if action == "list_favorites":
            if not client.supports_favorites():
                return _respond(False, code="FAV_UNSUPPORTED", message="连接器未提供「我的收藏」页签支持。", retryable=False)
            pre_owner, pre_ref = _require_xhs_owner(client)
            args: dict[str, Any] = {"tab": "fav"}
            cursor = params.get("cursor")
            if cursor is not None and str(cursor).strip():
                cur_is_int = client.cursor_is_int()
                if cur_is_int is True:
                    args["cursor"] = int(str(cursor).strip())
                elif cur_is_int is False:
                    args["cursor"] = str(cursor).strip()
            fav_data = _parse_favorites(client.call_tool("get_my_profile", args))
            resp_kind = fav_data.pop("_owner_kind", None)
            resp_val = str(fav_data.get("account_id") or "").strip()
            resp_ref = (resp_kind, resp_val) if resp_kind and resp_val else None
            fav_data.pop("account_id", None)
            account_id, err = _settle_owner(client, pre_owner, pre_ref, resp_ref)
            if err:
                return _respond(False, code="ACCOUNT_CHANGED", message=err, retryable=False)
            fav_data["account_id"] = account_id
            return _respond(True, data=fav_data)

        if action == "fetch_detail":
            wk = str(params.get("work_key") or "").strip()
            feed_id = wk.split(":", 1)[1] if wk.startswith("xiaohongshu:") else wk
            token = str(params.get("detail_token") or "").strip()
            if not feed_id or not token:
                return _respond(False, code="MISSING_DETAIL_TOKEN", message="缺少小红书作品编号或详情引用。", retryable=False)
            pre_owner, pre_ref = _require_xhs_owner(client)
            res = _extract_payload(
                client.call_tool(
                    "get_feed_detail",
                    {"feed_id": feed_id, "xsec_token": token, "load_all_comments": False},
                )
            )
            if res.get("logged_in") is False:
                return _respond(False, code="AUTH_REQUIRED", message="小红书登录已失效。", retryable=False)
            # Never extract owner identity from get_feed_detail body (it carries note author userId).
            account_id, err = _settle_owner(client, pre_owner, pre_ref, None, profile_fallback=True)
            if err:
                return _respond(False, code="ACCOUNT_CHANGED", message=err, retryable=False)
            note = (res.get("data") or {}).get("note") if isinstance(res.get("data"), dict) else res.get("note")
            if not isinstance(note, dict):
                return _respond(False, code="DETAIL_EMPTY", message="小红书连接器未返回作品正文。", retryable=True)
            returned_id = str(note.get("noteId") or note.get("note_id") or "").strip()
            if returned_id and returned_id != feed_id:
                return _respond(False, code="ID_MISMATCH", message="返回作品编号不一致，已拒绝写回。", retryable=False)
            title = str(note.get("title") or note.get("displayTitle") or "").strip()
            desc = str(note.get("desc") or "").strip()
            user = note.get("user") if isinstance(note.get("user"), dict) else {}
            author = str(user.get("nickname") or user.get("nickName") or "").strip()
            out: dict[str, Any] = {"account_id": account_id}
            if title:
                out["title"] = title[:300]
            if author:
                out["author"] = author[:120]
            if desc:
                out["summary"] = desc[:1000]
                out["raw_text"] = desc[:120000]
            metrics = _extract_metrics(note, res)
            for mk, mv in metrics.items():
                out[mk] = mv
            return _respond(True, data=out)

        return _respond(False, code="UNKNOWN_ACTION", message=f"Unsupported action: {action}", retryable=False)
    except Exception as exc:
        text = str(exc)
        if ":" in text and text.split(":", 1)[0].isupper():
            code, _, msg = text.partition(":")
            return _respond(
                False,
                code=code,
                message=msg,
                retryable=(code not in ("AUTH_REQUIRED", "CAPTCHA_REQUIRED", "RISK_CONTROL", "TOOL_FORBIDDEN", "ID_MISMATCH", "TAB_MISMATCH", "ACCOUNT_CHANGED", "ACCOUNT_UNVERIFIED")),
            )
        return _respond(False, code="CONNECTOR_ERROR", message=text or "Xiaohongshu connector failure")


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
