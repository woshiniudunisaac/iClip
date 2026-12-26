"""GitHub Star read-only External Connector v1 (bridges local official `gh` CLI).

Domain: Open-Core Built-in Connector (GitHub starred repositories + README Markdown via `gh api`).
IO: Reads stdin JSON request, invokes local `gh` CLI with shell=False and bounded timeout,
    writes single-line JSON response to stdout. Zero token storage, zero write operations.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any
from urllib.parse import urlsplit

PROTOCOL_VERSION = 1
CLI_TIMEOUT_SEC = 30.0
MAX_OUTPUT_BYTES = 10 * 1024 * 1024
MAX_README_CHARS = 80_000
DEFAULT_PER_PAGE = 30

REPO_FULL_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}$")
EXTRA_CLI_BIN_DIRS: tuple[str, ...] = ("/opt/homebrew/bin", "/usr/local/bin")


def _redact_text(text: str) -> str:
    out = str(text or "")
    out = re.sub(r"(?i)(authorization|token|bearer)\s*[:=]\s*[^\s,;\"']+", r"\1=***", out)
    out = re.sub(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{8,}\b", "gh*_***", out)
    out = re.sub(r"\bgithub_pat_[A-Za-z0-9_]{8,}\b", "github_pat_***", out)
    return out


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
            "message": _redact_text(message)[:400],
            "retryable": retryable,
        },
    }


def _emit(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _find_cli_binary(name: str = "gh", *, home: Path | None = None) -> str | None:
    """Locate a CLI executable on PATH or standard Homebrew/local bin directories (GUI PATH safe)."""
    user_home = (home or Path.home()).expanduser()
    candidates: list[Path] = [
        *(Path(d) / name for d in EXTRA_CLI_BIN_DIRS),
        user_home / ".local" / "bin" / name,
    ]
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return shutil.which(name)


def _gh_env() -> dict[str, str]:
    env: dict[str, str] = {"GH_PROMPT_DISABLED": "1"}
    for key in ("HOME", "LANG", "LC_ALL", "TMPDIR", "SSL_CERT_FILE", "GH_CONFIG_DIR", "XDG_CONFIG_HOME"):
        val = os.environ.get(key)
        if val:
            env[key] = val
    home_val = env.get("HOME") or str(Path.home())
    path_parts = [*EXTRA_CLI_BIN_DIRS, str(Path(home_val) / ".local" / "bin")]
    if os.environ.get("PATH"):
        path_parts.append(os.environ["PATH"])
    env["PATH"] = os.pathsep.join(path_parts)
    return env


def _classify_gh_error(stderr_txt: str, stdout_txt: str) -> tuple[str, str]:
    combined = f"{stderr_txt}\n{stdout_txt}".lower()
    if (
        "not logged into" in combined
        or "gh auth login" in combined
        or "http 401" in combined
        or "401 unauthorized" in combined
        or "bad credentials" in combined
        or "authentication" in combined
        or "requires authentication" in combined
    ):
        return (
            "AUTH_REQUIRED",
            "GitHub CLI 尚未登录或凭证已失效，请在终端执行 gh auth login 后重试。",
        )
    if "rate limit" in combined or "http 429" in combined or "secondary rate limit" in combined:
        return (
            "RATE_LIMITED",
            "GitHub API 触发频率限制，已暂停同步，请稍后再试。",
        )
    if "http 404" in combined or "not found" in combined:
        return (
            "UNAVAILABLE",
            "目标 GitHub 仓库或 README 不存在或无访问权限。",
        )
    return (
        "CONNECTOR_ERROR",
        _redact_text((stderr_txt or stdout_txt or "gh CLI 调用失败").strip())[:240],
    )


def _run_gh_json(args: list[str], *, timeout: float = CLI_TIMEOUT_SEC) -> Any:
    gh_bin = _find_cli_binary("gh")
    if not gh_bin:
        raise RuntimeError(
            "CLI_MISSING:未找到本机 gh CLI，请先安装 GitHub CLI（brew install gh）并执行 gh auth login。"
        )
    proc = subprocess.Popen(
        [gh_bin, *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=_gh_env(),
        shell=False,
    )
    try:
        stdout_b, stderr_b = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.wait(timeout=5.0)
        raise RuntimeError("TIMEOUT:gh CLI 调用超时。") from exc
    if len(stdout_b) > MAX_OUTPUT_BYTES:
        raise RuntimeError("CONNECTOR_ERROR:gh CLI 输出超出安全上限。")

    stdout_txt = stdout_b.decode("utf-8", errors="replace").strip()
    stderr_txt = stderr_b.decode("utf-8", errors="replace").strip()
    if proc.returncode != 0:
        code, msg = _classify_gh_error(stderr_txt, stdout_txt)
        raise RuntimeError(f"{code}:{msg}")
    if not stdout_txt:
        raise RuntimeError("CONNECTOR_ERROR:gh CLI 返回空响应。")
    try:
        return json.loads(stdout_txt)
    except json.JSONDecodeError as exc:
        raise RuntimeError("CONNECTOR_ERROR:gh CLI 未返回有效 JSON。") from exc


def _resolve_gh_user() -> dict[str, str]:
    """Bind strictly to the authenticated GitHub user via `gh api user` (never repo owner)."""
    payload = _run_gh_json(["api", "user"])
    if not isinstance(payload, dict):
        raise RuntimeError("ACCOUNT_UNVERIFIED:gh api user 返回格式异常。")
    login = str(payload.get("login") or "").strip()
    raw_id = payload.get("id")
    uid = str(raw_id).strip() if isinstance(raw_id, int) and not isinstance(raw_id, bool) and raw_id > 0 else (
        str(raw_id).strip() if isinstance(raw_id, str) and raw_id.strip().isdigit() else ""
    )
    if not login or not uid:
        raise RuntimeError("AUTH_REQUIRED:无法确认当前 gh 登录账号（缺少 login/id），请执行 gh auth login。")
    account_id = f"{uid}:{login}"
    return {
        "account_id": account_id,
        "login": login,
        "user_id": uid,
        "name": str(payload.get("name") or "").strip(),
    }


def _safe_int(val: Any) -> int:
    if isinstance(val, bool) or val is None:
        return 0
    if isinstance(val, int):
        return max(0, val)
    if isinstance(val, float):
        return max(0, int(val))
    s = str(val).strip().replace(",", "")
    return int(s) if s.isdigit() else 0


def _validate_full_name(raw: str) -> str:
    clean = str(raw or "").strip().strip("/")
    if not REPO_FULL_NAME_RE.fullmatch(clean):
        raise RuntimeError("INVALID_ID:请提供有效的 GitHub 仓库标识（owner/repo）。")
    owner, repo = clean.split("/", 1)
    if owner in (".", "..") or repo in (".", ".."):
        raise RuntimeError("INVALID_ID:GitHub 仓库标识包含非法路径段。")
    return clean


def _extract_repo_full_name(params: dict[str, Any]) -> str:
    for key in ("detail_token", "work_key"):
        raw = str(params.get(key) or "").strip()
        if raw.startswith("github:"):
            raw = raw.split(":", 1)[1].strip()
        if raw and "/" in raw and not raw.startswith(("http://", "https://")):
            return _validate_full_name(raw)
    url = str(params.get("url") or "").strip()
    if url:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if host in ("github.com", "www.github.com"):
            segs = [s for s in (parts.path or "").split("/") if s]
            if len(segs) >= 2:
                repo_seg = segs[1][:-4] if segs[1].endswith(".git") else segs[1]
                return _validate_full_name(f"{segs[0]}/{repo_seg}")
    raise RuntimeError("INVALID_ID:请提供有效的 GitHub 仓库链接或 owner/repo。")


def _parse_starred_entry(entry: Any) -> dict[str, Any] | None:
    if not isinstance(entry, dict):
        return None
    repo = entry.get("repo") if isinstance(entry.get("repo"), dict) else entry
    if not isinstance(repo, dict):
        return None
    full_name_raw = str(repo.get("full_name") or "").strip()
    if not REPO_FULL_NAME_RE.fullmatch(full_name_raw):
        return None
    owner_obj = repo.get("owner") if isinstance(repo.get("owner"), dict) else {}
    owner = str(owner_obj.get("login") or full_name_raw.split("/", 1)[0]).strip()
    html_url = str(repo.get("html_url") or f"https://github.com/{full_name_raw}").strip()
    if not html_url.startswith(("https://", "http://")):
        html_url = f"https://github.com/{full_name_raw}"
    description = str(repo.get("description") or "").strip()
    starred_at = str(entry.get("starred_at") or repo.get("starred_at") or "").strip()
    stars = _safe_int(repo.get("stargazers_count"))
    forks = _safe_int(repo.get("forks_count"))
    language = str(repo.get("language") or "").strip()
    topics = [
        str(t).strip()[:48]
        for t in (repo.get("topics") or [])
        if isinstance(t, str) and str(t).strip()
    ][:20]
    lic_obj = repo.get("license") if isinstance(repo.get("license"), dict) else {}
    license_name = str(lic_obj.get("spdx_id") or lic_obj.get("name") or "").strip()
    if license_name == "NOASSERTION":
        license_name = ""

    title = f"{full_name_raw} — {description}" if description else full_name_raw
    item: dict[str, Any] = {
        "work_key": f"github:{full_name_raw}",
        "url": html_url,
        "canonical_url": html_url,
        "platform": "github",
        "title": title[:300],
        "author": owner[:120],
        "summary": description[:1000],
        "raw_text": "",
        "needs_detail": True,
        "published_at": starred_at,
        "likes": stars,
        "shares": forks,
        "raw_metadata": {
            "full_name": full_name_raw,
            "language": language,
            "topics": topics,
            "stars": stars,
            "forks": forks,
            "license": license_name,
            "starred_at": starred_at,
        },
    }
    if starred_at:
        item["collected_at"] = starred_at
    if topics:
        item["tags"] = topics[:12]
    return item


def _decode_readme_payload(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    content = str(payload.get("content") or "")
    if not content:
        return ""
    encoding = str(payload.get("encoding") or "base64").strip().lower()
    if encoding == "base64":
        try:
            raw_bytes = base64.b64decode(content)
            return raw_bytes.decode("utf-8", errors="replace").strip()[:MAX_README_CHARS]
        except Exception:
            return ""
    return content.strip()[:MAX_README_CHARS]


def _list_starred_page(params: dict[str, Any], owner_ident: dict[str, str]) -> dict[str, Any]:
    raw_cursor = str(params.get("cursor") or "").strip()
    page = 1
    if raw_cursor:
        if not raw_cursor.isdigit() or int(raw_cursor) < 1:
            raise RuntimeError("INVALID_REQUEST:无效的 GitHub 分页游标。")
        page = int(raw_cursor)
    raw_limit = params.get("limit") or params.get("count") or DEFAULT_PER_PAGE
    try:
        per_page = max(1, min(100, int(raw_limit)))
    except (TypeError, ValueError):
        per_page = DEFAULT_PER_PAGE

    endpoint = f"user/starred?per_page={per_page}&page={page}"
    rows = _run_gh_json(["api", endpoint, "-H", "Accept: application/vnd.github.star+json"])
    if not isinstance(rows, list):
        raise RuntimeError("FAV_LIST_MISSING:GitHub Star 响应缺少列表结构，拒绝按空列表处理。")

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        parsed = _parse_starred_entry(row)
        if parsed and parsed["work_key"] not in seen:
            seen.add(parsed["work_key"])
            items.append(parsed)

    has_more = len(rows) >= per_page
    next_cursor = str(page + 1) if has_more else None
    return {
        "items": items,
        "has_more": has_more,
        "next_cursor": next_cursor,
        "account_id": owner_ident["account_id"],
        "login": owner_ident["login"],
        "user_id": owner_ident["user_id"],
    }


def _fetch_repo_detail(full_name: str, owner_ident: dict[str, str]) -> dict[str, Any]:
    """Fetch full README Markdown (base64 decoded, <= 80,000 chars) and repo metadata.

    NEVER sets account_id from repo owner; always binds account_id to authenticated `gh api user`.
    """
    owner, repo_name = full_name.split("/", 1)
    repo_meta: dict[str, Any] = {}
    try:
        raw_repo = _run_gh_json(["api", f"repos/{owner}/{repo_name}"])
        if isinstance(raw_repo, dict):
            repo_meta = raw_repo
    except RuntimeError as exc:
        code = str(exc).split(":", 1)[0] if ":" in str(exc) else ""
        if code in ("CLI_MISSING", "AUTH_REQUIRED", "RATE_LIMITED", "TIMEOUT"):
            raise

    readme_text = ""
    try:
        raw_readme = _run_gh_json(["api", f"repos/{owner}/{repo_name}/readme"])
        readme_text = _decode_readme_payload(raw_readme)
    except RuntimeError as exc:
        code = str(exc).split(":", 1)[0] if ":" in str(exc) else ""
        if code in ("CLI_MISSING", "AUTH_REQUIRED", "RATE_LIMITED", "TIMEOUT"):
            raise
        # 404 (repository without README) degrades cleanly to repository metadata if available.
        if code != "UNAVAILABLE" and not repo_meta:
            raise

    if not readme_text and not repo_meta:
        raise RuntimeError("UNAVAILABLE:无法读取该 GitHub 仓库信息与 README。")

    owner_obj = repo_meta.get("owner") if isinstance(repo_meta.get("owner"), dict) else {}
    repo_owner = str(owner_obj.get("login") or owner).strip()
    html_url = str(repo_meta.get("html_url") or f"https://github.com/{full_name}").strip()
    description = str(repo_meta.get("description") or "").strip()
    stars = _safe_int(repo_meta.get("stargazers_count"))
    forks = _safe_int(repo_meta.get("forks_count"))
    language = str(repo_meta.get("language") or "").strip()
    topics = [
        str(t).strip()[:48]
        for t in (repo_meta.get("topics") or [])
        if isinstance(t, str) and str(t).strip()
    ][:20]
    lic_obj = repo_meta.get("license") if isinstance(repo_meta.get("license"), dict) else {}
    license_name = str(lic_obj.get("spdx_id") or lic_obj.get("name") or "").strip()
    if license_name == "NOASSERTION":
        license_name = ""

    raw_text = readme_text
    if not raw_text:
        fallback_lines = [f"# {full_name}"]
        if description:
            fallback_lines.append(description)
        if language:
            fallback_lines.append(f"- Language: {language}")
        if topics:
            fallback_lines.append(f"- Topics: {', '.join(topics)}")
        raw_text = "\n\n".join(fallback_lines)

    title = f"{full_name} — {description}" if description else full_name
    out: dict[str, Any] = {
        "url": html_url,
        "title": title[:300],
        "author": repo_owner[:120],
        "summary": description[:1000],
        "raw_text": raw_text[:MAX_README_CHARS],
        "likes": stars,
        "shares": forks,
        "account_id": owner_ident["account_id"],
        "raw_metadata": {
            "full_name": full_name,
            "language": language,
            "topics": topics,
            "stars": stars,
            "forks": forks,
            "license": license_name,
        },
    }
    return out


def handle_request(req: dict[str, Any]) -> dict[str, Any]:
    """Execute one Connector Protocol v1 request dict as a pure, thread-safe function (no stdio mutation)."""
    if not isinstance(req, dict):
        return _respond(False, code="INVALID_REQUEST", message="Request must be a JSON object.", retryable=False)
    try:
        action = str(req.get("action") or "")
        params = req.get("params") if isinstance(req.get("params"), dict) else {}

        if action in ("health", "status"):
            gh_bin = _find_cli_binary("gh")
            if not gh_bin:
                return _respond(
                    True,
                    data={
                        "available": False,
                        "logged_in": False,
                        "code": "CLI_MISSING",
                        "message": "未找到本机 gh CLI，请先安装 GitHub CLI（brew install gh）并执行 gh auth login。",
                    },
                )
            if params.get("probe_session") is False:
                return _respond(
                    True,
                    data={
                        "available": True,
                        "logged_in": None,
                        "message": "本机 gh CLI 可用（确认后检测登录态）",
                    },
                )
            try:
                ident = _resolve_gh_user()
            except RuntimeError as exc:
                text = str(exc)
                code, _, msg = text.partition(":") if ":" in text else ("CONNECTOR_ERROR", "", text)
                if code in ("AUTH_REQUIRED", "AUTH_EXPIRED"):
                    return _respond(
                        True,
                        data={
                            "available": True,
                            "logged_in": False,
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
                    "login": ident["login"],
                    "user_id": ident["user_id"],
                    "message": f"已连接 GitHub 账号 @{ident['login']}（id={ident['user_id']}）。",
                },
            )

        if action == "auth_start":
            gh_bin = _find_cli_binary("gh")
            if not gh_bin:
                raise RuntimeError(
                    "CLI_MISSING:未找到本机 gh CLI，请先安装 GitHub CLI（brew install gh）并执行 gh auth login。"
                )
            try:
                ident = _resolve_gh_user()
                return _respond(
                    True,
                    data={
                        "ready": True,
                        "pending": False,
                        "logged_in": True,
                        "account_id": ident["account_id"],
                        "login": ident["login"],
                        "user_id": ident["user_id"],
                        "message": f"已检测到本机 gh 登录账号 @{ident['login']}。",
                    },
                )
            except RuntimeError as exc:
                code = str(exc).split(":", 1)[0] if ":" in str(exc) else ""
                if code not in ("AUTH_REQUIRED", "AUTH_EXPIRED"):
                    raise
            guide = "请在终端运行 `gh auth login` 完成 GitHub 登录，完成后点击「我已完成授权」复查。"
            return _respond(
                True,
                data={
                    "ready": False,
                    "pending": True,
                    "code": "AUTH_REQUIRED",
                    "instructions": guide,
                    "message": guide,
                },
            )

        if action == "auth_poll":
            ident = _resolve_gh_user()
            return _respond(
                True,
                data={
                    "ready": True,
                    "pending": False,
                    "logged_in": True,
                    "account_id": ident["account_id"],
                    "login": ident["login"],
                    "user_id": ident["user_id"],
                    "message": f"GitHub 账号 @{ident['login']} 已就绪。",
                },
            )

        if action == "list_favorites":
            pre_ident = _resolve_gh_user()
            page_data = _list_starred_page(params, pre_ident)
            post_ident = _resolve_gh_user()
            if post_ident["account_id"] != pre_ident["account_id"]:
                raise RuntimeError("ACCOUNT_CHANGED:请求前后检测到 GitHub 登录账号变化，已拒绝写入以防混号。")
            return _respond(True, data=page_data)

        if action == "fetch_detail":
            full_name = _extract_repo_full_name(params)
            pre_ident = _resolve_gh_user()
            detail = _fetch_repo_detail(full_name, pre_ident)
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
                        "CLI_MISSING",
                        "AUTH_REQUIRED",
                        "AUTH_EXPIRED",
                        "ACCOUNT_CHANGED",
                        "ACCOUNT_UNVERIFIED",
                        "FAV_LIST_MISSING",
                        "INVALID_ID",
                        "INVALID_REQUEST",
                        "UNAVAILABLE",
                    )
                ),
            )
        return _respond(False, code="CONNECTOR_ERROR", message=text or "GitHub connector failure")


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
