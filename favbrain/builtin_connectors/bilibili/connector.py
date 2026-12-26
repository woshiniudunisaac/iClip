"""Bilibili anonymous public single-work External Connector v1 (metadata + public CC subtitles only).

Domain: Open-Core Built-in Connector (Bilibili public metadata & CC subtitles).
IO: Reads stdin JSON request, performs SSRF-pinned HTTPS GET to Bilibili public view endpoint and
    returned CC subtitle URL only (zero cookies, zero login synthesis), writes JSON to stdout.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import random
import re
import socket
import ssl
import sys
import time
from typing import Any
from urllib.parse import urlsplit

VIEW_URL = "https://api.bilibili.com/x/web-interface/view"
MAX_BYTES = 5 * 1024 * 1024
BVID_RE = re.compile(r"BV[A-Za-z0-9]{10}")
AID_RE = re.compile(r"av([1-9][0-9]{0,18})")
PAGE_RE = re.compile(r"[?&]p=([1-9][0-9]{0,3})(?![0-9])")
# view API codes meaning "this single work is gone/invisible": per-item failure, must not trip the whole source fuse.
UNAVAILABLE_WORK_CODES = (-404, 62002, 62004, 62012)
ALLOWED_CC_SUFFIXES = (".hdslb.com", ".bilivideo.com", ".bilibili.com", ".bilibili.net")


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
        "error": {"code": code or "connector_error", "message": message[:400], "retryable": retryable},
    }


def _emit(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


FAKE_IP_NETWORK = ipaddress.ip_network("198.18.0.0/15")
_LOCAL_SUFFIXES = (".local", ".internal", ".localhost", ".home.arpa", ".lan")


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
        raise RuntimeError("DNS_FAILED:域名解析为空。")
    for item in addresses:
        ip = ipaddress.ip_address(item[4][0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        # Allow RFC 2544 TUN Fake-IP (198.18.0.0/15) strictly for validated public domains, never bare IPs.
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
    raise RuntimeError(f"CONNECT_FAILED:{last_exc or '连接失败'}")


def _https_get_text(url: str, *, allow_hosts: set[str] | None = None, allow_suffixes: tuple[str, ...] = ()) -> str:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.fragment or any(ord(c) < 32 or c.isspace() for c in url):
        raise RuntimeError("URL_BLOCKED:非法公开请求地址。")
    if allow_hosts is not None and host not in allow_hosts:
        raise RuntimeError("HOST_BLOCKED:域名不在白名单中。")
    if allow_suffixes and not host.endswith(allow_suffixes):
        raise RuntimeError("HOST_BLOCKED:字幕域名不在白名单中。")

    ctx = ssl.create_default_context()
    conn = http.client.HTTPSConnection(host, timeout=8, context=ctx)
    conn._create_connection = _public_socket  # type: ignore[method-assign]
    try:
        target = parts.path + ("?" + parts.query if parts.query else "")
        conn.request("GET", target, headers={"User-Agent": "iClip-BiliReader/1.0 (public metadata)"})
        resp = conn.getresponse()
        if resp.status == 401:
            raise RuntimeError("AUTH_REQUIRED:该资源需要登录授权。")
        if resp.status == 429:
            raise RuntimeError("RATE_LIMITED:B 站触发请求限流，已暂停。")
        if resp.status in (403, 412):
            raise RuntimeError("RISK_CONTROL:B 站触发访问风控限制，已暂停。")
        if resp.status != 200:
            raise RuntimeError("CONNECTOR_ERROR:B 站公开接口未返回成功状态。")
        body = resp.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise RuntimeError("RESPONSE_TOO_LARGE:响应超出 5 MiB 上限。")
        return body.decode("utf-8", errors="replace")
    finally:
        conn.close()


def _extract_identifier(params: dict[str, Any]) -> tuple[str, str]:
    raw = " ".join(str(params.get(k) or "") for k in ("work_key", "detail_token", "url"))
    m_bv = BVID_RE.search(raw)
    if m_bv:
        bvid = m_bv.group(0)
        return bvid, f"bvid={bvid}"
    m_av = AID_RE.search(raw)
    if m_av:
        aid = m_av.group(1)
        return f"av{aid}", f"aid={aid}"
    raise RuntimeError("INVALID_ID:请提供有效的 BV 号或 av 号。")


def _extract_page(params: dict[str, Any]) -> int:
    """1-based multi-part index from a pasted ?p=N link (url/work_key/detail_token); default P1."""
    raw = " ".join(str(params.get(k) or "") for k in ("url", "work_key", "detail_token"))
    m = PAGE_RE.search(raw)
    return int(m.group(1)) if m else 1


def _choose_track(tracks: list[dict[str, Any]]) -> dict[str, Any] | None:
    usable = [t for t in tracks if isinstance(t, dict) and str(t.get("subtitle_url") or "").strip()]
    if not usable:
        return None
    for preferred in ("zh-CN", "zh-Hans", "zh", "ai-zh", "en-US", "en"):
        for tr in usable:
            if str(tr.get("lan") or "").lower() == preferred.lower():
                return tr
    return usable[0]


def _join_cues(payload: dict[str, Any]) -> str:
    body = payload.get("body")
    if not isinstance(body, list):
        return ""
    lines: list[str] = []
    for cue in body:
        if not isinstance(cue, dict):
            continue
        text = str(cue.get("content") or "").strip()
        if not text:
            continue
        start = cue.get("from")
        if isinstance(start, (int, float)) and start >= 0:
            sec = int(start)
            lines.append(f"- `[{sec // 60:02d}:{sec % 60:02d}]` {text}")
        else:
            lines.append(text)
    return "\n".join(lines)


def handle_request(req: dict[str, Any]) -> dict[str, Any]:
    """Execute one Connector Protocol v1 request dict as a pure, thread-safe function (no stdio mutation)."""
    if not isinstance(req, dict):
        return _respond(False, code="INVALID_REQUEST", message="Request must be a JSON object.", retryable=False)
    try:
        action = str(req.get("action") or "")
        params = req.get("params") if isinstance(req.get("params"), dict) else {}

        if action == "health":
            return _respond(True, data={"available": True, "logged_in": None, "message": "免登录单条公开元数据模式就绪（匿名请求通常拿不到 CC 字幕，仅元数据与简介）"})

        if action == "fetch_detail":
            ident, query = _extract_identifier(params)
            page = _extract_page(params)
            envelope = json.loads(_https_get_text(f"{VIEW_URL}?{query}", allow_hosts={"api.bilibili.com"}))
            code = envelope.get("code")
            if code in (-101, -104, -111):
                return _respond(False, code="AUTH_REQUIRED", message="该视频需要登录查看。", retryable=False)
            if code in (-352, -403, -412, -509, -799):
                return _respond(False, code="RISK_CONTROL", message="B 站触发限流或风控，已暂停。", retryable=True)
            if code in UNAVAILABLE_WORK_CODES:
                # Single deleted/private/under-review work: UNAVAILABLE (whitelisted by FavBrain) and not retryable.
                return _respond(False, code="UNAVAILABLE", message="该 B 站稿件不存在、已删除或不可见，已跳过。", retryable=False)
            if code != 0 or not isinstance(envelope.get("data"), dict):
                return _respond(False, code="BILI_UNAVAILABLE", message="B 站公开元数据暂不可用。", retryable=True)

            info = envelope["data"]
            bvid = str(info.get("bvid") or "").strip()
            title = str(info.get("title") or "").strip()
            owner = info.get("owner") if isinstance(info.get("owner"), dict) else {}
            author = str(owner.get("name") or "").strip()
            desc = str(info.get("desc") or "").strip()
            cover = str(info.get("pic") or "").strip()
            if cover.startswith("//"):
                cover = "https:" + cover
            elif cover.startswith("http://"):
                cover = "https://" + cover[len("http://"):]
            duration = info.get("duration")
            page_url = f"https://www.bilibili.com/video/{bvid or ident}"
            pages = info.get("pages") if isinstance(info.get("pages"), list) else []
            if page > 1:
                part = pages[page - 1] if page <= len(pages) and isinstance(pages[page - 1], dict) else None
                if part is None:
                    return _respond(False, code="UNAVAILABLE", message=f"该 B 站稿件没有第 {page} P，已跳过。", retryable=False)
                page_url += f"?p={page}"
                part_name = str(part.get("part") or "").strip()
                title = f"{title} · P{page} {part_name}".strip() if part_name else f"{title} · P{page}"
                duration = part.get("duration")
            # Description is NOT a transcript: it goes to description/summary only; raw_text stays empty until CC cues exist.
            out: dict[str, Any] = {
                "url": page_url,
                "title": (title or ident)[:300],
                "author": author[:120],
                "summary": desc[:1000],
                "description": desc[:1000],
                "raw_text": "",
                "transcript_status": "none",
            }
            if cover.startswith("https://"):
                out["cover_url"] = cover
            if isinstance(duration, int) and duration > 0:
                out["duration_sec"] = duration
            stat = info.get("stat") if isinstance(info.get("stat"), dict) else {}
            for out_key, stat_key in (
                ("likes", "like"),
                ("collects", "favorite"),
                ("shares", "share"),
                ("comments", "reply"),
                ("views", "view"),
            ):
                val = stat.get(stat_key)
                if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
                    out[out_key] = val

            sub = info.get("subtitle") if isinstance(info.get("subtitle"), dict) else {}
            tracks = sub.get("list") or sub.get("subtitles") or []
            target = _choose_track(tracks) if isinstance(tracks, list) and page == 1 else None
            if page == 1 and not target and info.get("need_login_subtitle") is True:
                out["transcript_status"] = "login_required"
            if target:
                sub_url = str(target.get("subtitle_url") or "").strip()
                if sub_url.startswith("//"):
                    sub_url = "https:" + sub_url
                time.sleep(random.uniform(1.2, 2.2))
                # Never swallow subtitle risk/auth/rate/SSRF/network errors: propagate them fail-closed.
                sub_data = json.loads(_https_get_text(sub_url, allow_suffixes=ALLOWED_CC_SUFFIXES))
                if not isinstance(sub_data, dict):
                    raise RuntimeError("CONNECTOR_ERROR:B 站字幕响应格式异常。")
                sub_code = sub_data.get("code")
                if sub_code in (-101, -104, -111):
                    return _respond(False, code="AUTH_REQUIRED", message="该视频字幕需要登录查看。", retryable=False)
                if sub_code in (-352, -403, -412, -509, -799):
                    return _respond(False, code="RISK_CONTROL", message="B 站字幕接口触发风控限制，已暂停。", retryable=True)
                if sub_code not in (None, 0):
                    return _respond(False, code="CONNECTOR_ERROR", message="B 站字幕接口返回异常状态。", retryable=True)
                cues_md = _join_cues(sub_data)
                if cues_md:
                    out["transcript_md"] = f"# 逐字稿：{title or bvid or ident}\n\n{cues_md}\n"
                    out["raw_text"] = cues_md[:120000]
                    out["transcript_status"] = "ok"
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
                retryable=(code not in ("AUTH_REQUIRED", "RISK_CONTROL", "RATE_LIMITED", "SSRF_BLOCKED", "HOST_BLOCKED", "URL_BLOCKED", "INVALID_ID")),
            )
        return _respond(False, code="CONNECTOR_ERROR", message=text or "Bilibili connector failure")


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
