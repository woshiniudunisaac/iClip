"""Read-only product documentation loader for the built-in iClip reader dialog.

Domain: Product Documentation Reader (100% Open-Core, zero host path disclosure)
IO: Reads optional env override (regular .md file <= 2 MiB, zero symlink ancestors, SF_DATALESS & O_NOFOLLOW guarded),
    PyInstaller bundled docs/, or repo docs/.
Docs: docs/产品文档.md and docs/开发文档.md
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import Any

from favbrain import __version__
from favbrain.security import validate_no_symlink_chain

MAX_PRODUCT_DOC_BYTES = 2 * 1024 * 1024
DOC_FILENAME = "产品文档.md"
DEV_FILENAME = "开发文档.md"
INDEX_FILENAME = "文档索引.json"
DOC_FILES = (DOC_FILENAME, DEV_FILENAME, INDEX_FILENAME)
_SF_DATALESS = getattr(stat, "SF_DATALESS", 0x40000000)
_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_FENCE_RE = re.compile(r"^(`{3,}|~{3,})")

_FALLBACK_MARKDOWN = """# iClip 产品文档

> 当前构建未附带完整产品文档文件，以下为精简占位说明。

## 一、一页看懂 iClip

iClip 提供本地优先的跨平台收藏夹与爆款雷达。查看已保存资料无需外部模型。

## 二、功能清单与页面交互

- **F-01 收藏夹**：按平台、目录、博主与关键词快速检索收藏内容。
- **F-02 爆款雷达**：查看观测博主粉丝/获赞/关注/爆款倍率与历史作品。
"""


def _strip_heading_markup(text: str) -> str:
    cleaned = _HTML_TAG_RE.sub("", text)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"\s+#+\s*$", "", cleaned)
    return cleaned.strip()


def unfenced_lines(markdown: str) -> Iterator[tuple[int, str]]:
    """Ignore sample code when locating both navigation targets and inline references."""
    fence_char = ""
    fence_len = 0

    for line_no, raw_line in enumerate(markdown.splitlines(), start=1):
        stripped = raw_line.strip()
        fm = _FENCE_RE.match(stripped)
        if fm:
            marker = fm.group(1)
            if not fence_char:
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and stripped[len(marker):].strip() == "":
                fence_char = ""
                fence_len = 0
            continue
        if fence_char:
            continue
        yield line_no, stripped


def parse_product_doc_sections(markdown: str, *, label: str = "产品文档") -> tuple[str, list[dict[str, Any]]]:
    """Extract document title and navigable H2/H3 sections while ignoring fenced code blocks."""
    title = "iClip 产品文档"
    sections: list[dict[str, Any]] = []
    sec_idx = 0
    for line_no, stripped in unfenced_lines(markdown):
        m = _HEADING_RE.match(stripped)
        if not m:
            continue
        level = len(m.group(1))
        heading = _strip_heading_markup(m.group(2))
        if not heading:
            continue
        if level == 1:
            if title == "iClip 产品文档":
                title = heading
            continue
        sec_idx += 1
        sections.append(
            {
                "id": f"pdoc-sec-{sec_idx}",
                "level": level,
                "title": heading,
                "ref_label": f"[iClip {label} · {heading}]",
                "line": line_no,
            }
        )
    return title, sections


def _extract_updated_at(markdown: str, mtime: float | None) -> str:
    head = "\n".join(markdown.splitlines()[:25])
    m = _DATE_RE.search(head)
    if m:
        return m.group(1)
    if mtime is not None:
        try:
            dt = datetime.fromtimestamp(mtime, tz=timezone.utc)
            return dt.strftime("%Y-%m-%d")
        except (OSError, OverflowError, ValueError):
            pass
    return ""


def _validate_no_symlink_chain(raw_path: Path) -> Path | None:
    """Reject traversal segments and any symlink along the full path chain (root to leaf)."""
    try:
        return validate_no_symlink_chain(raw_path, require_regular_file=False)
    except (OSError, ValueError):
        return None


def _read_candidate(path: Path, *, index: bool = False) -> tuple[str, float] | None:
    """Apply the same bounded file guards to a Markdown file or the one fixed index."""
    if index and path.name != INDEX_FILENAME:
        return None
    if not index and path.suffix.lower() != ".md":
        return None
    checked = _validate_no_symlink_chain(path)
    if checked is None:
        return None
    try:
        st_l = os.lstat(checked)
        if not stat.S_ISREG(st_l.st_mode):
            return None
        if getattr(st_l, "st_flags", 0) & _SF_DATALESS:
            return None
        if st_l.st_size > MAX_PRODUCT_DOC_BYTES:
            return None
        flags = (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_BINARY", 0)
        )
        fd = os.open(os.fspath(checked), flags)
        try:
            st_f = os.fstat(fd)
            if not stat.S_ISREG(st_f.st_mode):
                return None
            if getattr(st_f, "st_flags", 0) & _SF_DATALESS:
                return None
            if st_l.st_ino and st_f.st_ino and (st_l.st_ino != st_f.st_ino or st_l.st_dev != st_f.st_dev):
                return None
            if st_f.st_size > MAX_PRODUCT_DOC_BYTES:
                return None
            chunks: list[bytes] = []
            total = 0
            while True:
                buf = os.read(fd, min(65536, MAX_PRODUCT_DOC_BYTES + 1 - total))
                if not buf:
                    break
                total += len(buf)
                if total > MAX_PRODUCT_DOC_BYTES:
                    return None
                chunks.append(buf)
        finally:
            os.close(fd)
        raw_text = b"".join(chunks).decode("utf-8", errors="replace")
        return (raw_text, st_f.st_mtime) if raw_text.strip() else None
    except (OSError, ValueError):
        return None


def _bundled(name: str) -> tuple[str, float] | None:
    if name not in DOC_FILES:
        raise ValueError("Unknown documentation resource")
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        # PyInstaller on Mac links Frameworks/docs to Resources/docs. Never follow that link.
        roots = (Path(bundle).parent / "Resources" / "docs", Path(bundle) / "docs")
    else:
        package = Path(__file__).resolve().parent
        roots = (package / "docs", package.parent / "docs")
    for folder in roots:
        loaded = _read_candidate(folder / name, index=name == INDEX_FILENAME)
        if loaded:
            return loaded
    return None


def _document(raw: str, kind: str, mtime: float | None, label: str) -> dict[str, Any]:
    title, sections = parse_product_doc_sections(raw, label=label)
    return {"title": title, "updated_at": _extract_updated_at(raw, mtime), "source_kind": kind,
            "markdown": raw, "sections": sections}


def _with_references(raw: str, index: dict) -> str:
    """Join only the bundled F sections with compiled references. No dynamic prompt expansion."""
    by_feature: dict[str, list[str]] = {}
    appendix = [
        "## 七、脚本与功能索引",
        "点功能编号可返回入口。源码路径从仓库根开始，冒号后是本版本定义行。"
        "业务逻辑通常由同一进程内的函数完成，只有连接器、外部工具或特定命令按需独立运行。",
        f"共 {len(index['scripts'])} 个业务文件，另列 {len(index['tools'])} 个工具与入口。"
        f"排除 {len(index['omitted'])} 个仅含包标记或版本信息的初始化文件、测试夹具及私人扩展。",
    ]
    for path, features in index["scripts"].items():
        links = " ".join(f"`{f}`" for f in features)
        appendix.append(f"- `{path}`　{links}")
    appendix.extend(["", "### 开发与命令行工具"])
    for origin, label in index["tools"].items():
        appendix.append(f"- {label}　`{origin}`")
    appendix.extend(["", "## 八、Prompt 原文与触发入口",
                     f"收录 {len(index['prompts'])} 条公开模板、片段和示例。点编号返回功能，展开看原文。"
                     "动态部分用双括号标出，不读取个人内容。变量例子均为虚构。实际覆盖与模型选择见 `F-10`。"])
    for number, prompt in enumerate(index["prompts"], 1):
        pid = f"P-{number:02}"
        for feature in prompt["features"]:
            by_feature.setdefault(feature, []).append(f"`{pid}` {prompt['key']}")
        links = " ".join(f"`{f}`" for f in prompt["features"])
        appendix.extend(["", f"### {pid} {prompt['key']}", f"{prompt['trigger']}　{links}",
                         f"`{prompt['ref']}`", prompt["note"],
                         "<details><summary>展开 Prompt 原文</summary>",
                         "~~~~text", prompt["text"], "~~~~", "</details>"])

    out = []
    feature = ""
    for line in raw.splitlines():
        if line.startswith("### F-"):
            feature = line.split()[1]
        if line == "</details>" and feature:
            out.extend(["", "**入口与处理位置**"])
            out.extend(f"- `{entry}`" for entry in index["flows"][feature])
            if feature in by_feature:
                out.extend(["", "**相关 Prompt**　" + "　".join(by_feature[feature])])
            feature = ""
        out.append(line)
    return "\n".join([*out, "", *appendix, ""])


def render_documents(
    manual: str,
    design: str,
    index: dict | None,
    *,
    source_kind: str = "bundled",
    mtime: float | None = None,
    dev_mtime: float | None = None,
) -> dict[str, Any]:
    """Pure renderer. The release builder passes only the exact three inputs it validated."""
    if index is not None:
        if index["version"] != __version__:
            raise ValueError("Version mismatch")
        manual = _with_references(manual, index)
    developer = (_document(design, "bundled", dev_mtime, "开发文档") if design else
                 _document("# iClip 开发文档\n\n当前构建缺少开发文档，请核对版本。", "fallback", None, "开发文档"))
    label = "产品文档" if source_kind == "custom" else "软件说明"
    return {**_document(manual, source_kind, mtime, label), "version": __version__, "developer": developer}


def load_product_doc(*, bundled_only: bool = False) -> dict[str, Any]:
    """Runtime only. Installed packages may use their bundled resources and graceful fallback."""
    design, dev_mtime = _bundled(DEV_FILENAME) or ("", None)
    if not bundled_only:
        for key in ("ICLIP_PRODUCT_DOC_PATH", "CLIPBRAIN_PRODUCT_DOC_PATH"):
            override = os.environ.get(key, "").strip()
            if override and (custom := _read_candidate(Path(override))):
                return render_documents(custom[0], design, None, source_kind="custom", mtime=custom[1], dev_mtime=dev_mtime)
    doc = _bundled(DOC_FILENAME)
    if not doc:
        return render_documents(_FALLBACK_MARKDOWN, design, None, source_kind="fallback", dev_mtime=dev_mtime)
    raw, mtime = doc
    try:
        data = _bundled(INDEX_FILENAME)
        index = json.loads(data[0]) if data else {}
        if not isinstance(index, dict):
            raise ValueError("Invalid index")
        return render_documents(raw, design, index, mtime=mtime, dev_mtime=dev_mtime)
    except (KeyError, IndexError, TypeError, ValueError):
        raw = "> 此构建缺少匹配的源码索引，请核对版本。\n\n" + raw
        return render_documents(raw, design, None, mtime=mtime, dev_mtime=dev_mtime)
