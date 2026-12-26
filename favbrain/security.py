"""SSRF-safe URL validation, safe redirect-checked HTTP fetcher, and HTML/URL hygiene.

Domain: Network & Input Security
IO: Performs DNS resolution and outbound public HTTP(S) requests with strict IP filtering.
Docs: README.md.
"""

from __future__ import annotations

import http.client
import ipaddress
import os
from pathlib import Path
import re
import socket
import stat
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable

from favbrain import __version__

USER_AGENT = f"clipbrain/{__version__} (+https://github.com/woshiniudunisaac/iClip)"
MAX_HTML_BYTES = 5 * 1024 * 1024  # 5 MiB cap for web/feed fetches
MAX_REDIRECTS = 5
# RFC 2544 benchmark range widely used as Fake-IP pool by TUN proxies (Clash/Surge/mihomo/QuantumultX).
FAKE_IP_NETWORK = ipaddress.ip_network("198.18.0.0/15")
_LOCAL_SUFFIXES = (".local", ".internal", ".localhost", ".home.arpa", ".lan")

ResolverFn = Callable[[str, int], list[str]]


class SSRFError(ValueError):
    """Raised when a URL or its resolved IP violates SSRF safety rules."""


def _is_valid_public_domain(host: str) -> bool:
    """Return True only for non-IP domain names outside reserved local suffixes."""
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


def _is_forbidden_ip(ip_str: str, *, allow_fake_ip: bool = False) -> bool:
    """Return True if the IP is non-global (loopback, private, link-local, multicast, reserved).

    When allow_fake_ip is True (validated public domains only, never bare IP literals),
    IPv4 addresses inside 198.18.0.0/15 are allowed so TUN Fake-IP proxies do not break fetches.
    """
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if allow_fake_ip and isinstance(ip, ipaddress.IPv4Address) and ip in FAKE_IP_NETWORK:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    )


def default_dns_resolver(hostname: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr and sockaddr[0] not in ips:
            ips.append(sockaddr[0])
    return ips


def _resolve_public(url: str, resolver: ResolverFn | None) -> tuple[urllib.parse.ParseResult, list[str]]:
    """Return the validated URL and the only socket destinations allowed for this hop."""
    raw = (url or "").strip()
    try:
        parsed = urllib.parse.urlparse(raw)
        port = parsed.port
    except ValueError as exc:
        raise SSRFError("Malformed URL or port") from exc
    if parsed.scheme not in ("http", "https") or not parsed.hostname or port == 0:
        raise SSRFError("Only HTTP(S) URLs with a hostname and valid port are allowed")
    if parsed.username is not None or parsed.password is not None:
        raise SSRFError("Embedded credentials in URL are not allowed")
    host = parsed.hostname
    host_clean = host.strip().lower().rstrip(".")
    if re.search(r"[%\\\s]", host) or host_clean in ("localhost", "localhost.localdomain") or host_clean.endswith(_LOCAL_SUFFIXES):
        raise SSRFError(f"Blocked local or malformed hostname: {host}")

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        allow_fake_ip = _is_valid_public_domain(host)
        try:
            ips = (resolver or default_dns_resolver)(host, port or (443 if parsed.scheme == "https" else 80))
        except (OSError, UnicodeError) as exc:
            raise SSRFError(f"DNS resolution failed for {host}") from exc
    else:
        allow_fake_ip = False
        ips = [str(address)]
    if not ips:
        raise SSRFError(f"DNS resolution returned no addresses for {host}")
    for ip in ips:
        if _is_forbidden_ip(ip, allow_fake_ip=allow_fake_ip):
            raise SSRFError(f"Blocked non-public IP {ip} for host {host}")
    return parsed, ips


def validate_public_url(url: str, *, resolver: ResolverFn | None = None) -> urllib.parse.ParseResult:
    return _resolve_public(url, resolver)[0]


class _PinnedHandler(urllib.request.AbstractHTTPHandler):
    """Pin the TCP destination only. http.client still uses the hostname for Host and TLS."""

    http_request = https_request = urllib.request.AbstractHTTPHandler.do_request_

    def http_open(self, req):
        def connection(host, timeout):
            cls = http.client.HTTPSConnection if req.type == "https" else http.client.HTTPConnection
            conn = cls(host, timeout=timeout)

            def dial(address, timeout, source_address):
                # Never retry by hostname, even after an IPv6 or IPv4 connection failure.
                for index, ip in enumerate(req.pinned_ips):
                    try:
                        return socket.create_connection((ip, address[1]), timeout, source_address)
                    except OSError:
                        if index == len(req.pinned_ips) - 1:
                            raise

            conn._create_connection = dial
            return conn

        return self.do_open(connection, req)

    https_open = http_open


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-validates every HTTP redirect target against SSRF rules before connecting."""

    def __init__(self, resolver: ResolverFn | None = None, max_redirects: int = MAX_REDIRECTS) -> None:
        super().__init__()
        self._resolver = resolver
        self._max_redirects = max_redirects
        self._count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._count += 1
        if self._count > self._max_redirects:
            raise SSRFError(f"Too many redirects (>{self._max_redirects})")
        resolved_url = urllib.parse.urljoin(req.full_url, newurl)
        _, ips = _resolve_public(resolved_url, self._resolver)
        redirected = super().redirect_request(req, fp, code, msg, headers, resolved_url)
        redirected.pinned_ips = ips
        return redirected


def open_public_url(
    url: str, *, timeout: float, headers: dict[str, str] | None = None, resolver: ResolverFn | None = None
):
    """One resolution per hop, with no ambient proxy or fallback protocol handlers."""
    _, ips = _resolve_public(url, resolver)
    req = urllib.request.Request(url.strip(), headers={"User-Agent": USER_AGENT, **(headers or {})}, method="GET")
    req.pinned_ips = ips
    opener = urllib.request.OpenerDirector()
    opener.add_handler(_PinnedHandler())
    opener.add_handler(urllib.request.HTTPDefaultErrorHandler())
    opener.add_handler(urllib.request.HTTPErrorProcessor())
    opener.add_handler(_SafeRedirectHandler(resolver=resolver))
    return opener.open(req, timeout=timeout)


@dataclass
class FetchResult:
    url: str
    final_url: str
    status: int
    content_type: str
    body: bytes


def safe_fetch_bytes(
    url: str,
    *,
    timeout: float = 15.0,
    max_bytes: int = MAX_HTML_BYTES,
    headers: dict[str, str] | None = None,
    resolver: ResolverFn | None = None,
) -> FetchResult:
    """Fetch a public URL safely with SSRF checks on the initial URL and all redirect hops."""
    req_headers = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", **(headers or {})}
    with open_public_url(url, timeout=timeout, headers=req_headers, resolver=resolver) as resp:
        final_url = resp.geturl()
        content_type = resp.headers.get("Content-Type", "")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"Response exceeded {max_bytes} byte limit")
            chunks.append(chunk)
        return FetchResult(
            url=url,
            final_url=final_url,
            status=getattr(resp, "status", 200),
            content_type=content_type,
            body=b"".join(chunks),
        )


def is_safe_http_url(url: str) -> bool:
    """Lightweight syntactic check for rendering clickable links in UI (blocks javascript:/data:)."""
    try:
        parsed = urllib.parse.urlparse((url or "").strip())
        return bool(
            parsed.scheme in ("http", "https") and parsed.hostname and parsed.port != 0
            and parsed.username is None and not re.search(r"[\\\s]", parsed.netloc)
        )
    except ValueError:
        return False


_SENSITIVE_KEY_NAMES = (
    r"set-cookie|cookie|x-goog-api-key|x-api-key|api[_-]?key|xsec[_-]?token|"
    r"csrf[_-]?token|csrf|sessdata|web[_-]?session|session[_-]?id|session|sid|"
    r"refresh[_-]?token|client[_-]?secret|authorization|password|passwd|open[_-]?id|"
    r"access[_-]?token|token|secret|key"
)
_COOKIE_ARRAY_RE = re.compile(
    r"""(?is)(?:\\?["'])(?:set-cookie|cookie)(?:\\?["'])\s*:\s*\[[^\]]*\]"""
)
_QUOTED_SECRET_KV_RE = re.compile(
    rf"""(?is)(?:\\?["'])(?:{_SENSITIVE_KEY_NAMES})(?:\\?["'])\s*[:=]\s*"""
    r"""(?:\\"(?:\\\\.|[^"\\])*\\"|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
)
_COOKIE_HEADER_RE = re.compile(
    r"(?im)\b(?:set-cookie|cookie)\s*[:=]\s*[^\r\n]+(?:\r?\n[ \t]+[^\r\n]+)*"
)
_AUTH_HEADER_RE = re.compile(r"(?im)\bauthorization\s*[:=]\s*[^\r\n]+")
_SECRET_RE = re.compile(
    rf"""(?i)(?:\b(?:{_SENSITIVE_KEY_NAMES})"""
    r"""["']?\s*[:=]\s*["']?(?:Bearer\s+)?[^\s&"'#,;}\]]+"""
    r"|\bBearer\s+\S+|\b(?:sk-|AIza)[A-Za-z0-9_.-]+)"
)


def redact_error(error: object) -> str:
    """Remove credentials, cookies, and tokens before errors reach logs, SQLite metadata or clients."""
    text = _COOKIE_ARRAY_RE.sub("[REDACTED]", str(error))
    text = _QUOTED_SECRET_KV_RE.sub("[REDACTED]", text)
    text = _COOKIE_HEADER_RE.sub("[REDACTED]", text)
    text = _AUTH_HEADER_RE.sub("[REDACTED]", text)
    return _SECRET_RE.sub("[REDACTED]", text)


def is_macos_system_root_alias(anc: Path) -> bool:
    """Allow only SIP-managed depth-0 /tmp, /var, and /etc aliases on macOS."""
    if sys.platform != "darwin":
        return False
    if len(anc.parts) != 2 or anc.parts[0] != "/":
        return False
    anc_str = str(anc)
    if anc_str not in ("/tmp", "/var", "/etc"):
        return False
    try:
        target = os.readlink(anc)
    except OSError:
        return False
    name = anc_str.lstrip("/")
    return target in (f"private/{name}", f"/private/{name}")


def validate_no_symlink_chain(raw_path: str | Path, *, require_regular_file: bool = False) -> Path:
    """Validate raw path segments via lstat before any normalization or resolve call.

    Rejects traversal segments ('..') and any symlink along root-to-leaf (allowing only
    depth-0 macOS system aliases /tmp, /var, /etc as non-leaf ancestors).
    """
    raw_str = os.fspath(raw_path)
    if not raw_str or "\x00" in raw_str:
        raise ValueError("Invalid empty or NUL-containing path")
    if require_regular_file and raw_str.endswith(("/", os.sep)):
        raise ValueError(f"Path must be a regular file: {raw_path}")
    try:
        expanded = Path(os.path.expanduser(raw_str))
    except (RuntimeError, ValueError) as exc:
        raise ValueError(f"Invalid path: {raw_path}") from exc
    if ".." in expanded.parts:
        raise ValueError(f"Refusing path traversal segment in path: {raw_path}")
    if not expanded.is_absolute():
        expanded = Path.cwd() / expanded
    if ".." in expanded.parts:
        raise ValueError(f"Refusing path traversal segment in path: {raw_path}")
    anchor = expanded.anchor
    if not anchor:
        raise ValueError(f"Path must have a root anchor: {raw_path}")
    cur = Path(anchor)
    st = os.lstat(cur)
    if stat.S_ISLNK(st.st_mode):
        raise ValueError(f"Refusing symlink root in path: {raw_path}")
    rest = [part for part in expanded.parts[1:] if part and part != "."]
    if require_regular_file and not rest:
        raise ValueError(f"Path must be a regular file: {raw_path}")
    for idx, part in enumerate(rest):
        cur = cur / part
        st = os.lstat(cur)
        is_leaf = idx == len(rest) - 1
        if stat.S_ISLNK(st.st_mode):
            if not is_leaf and idx == 0 and is_macos_system_root_alias(cur):
                continue
            raise ValueError(f"Refusing symlink in path: {raw_path}")
    if require_regular_file and not stat.S_ISREG(st.st_mode):
        raise ValueError(f"Path must be a regular file: {raw_path}")
    return cur
