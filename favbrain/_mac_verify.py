"""Isolated background E2E verifier for the packaged macOS iClip.app bundle.

Domain: Packaged desktop acceptance verification (invoked only via explicit --verify-e2e + --no-activate + --home).
IO: Drives real Cocoa NSWindow/WKWebView/NSMenu in background without stealing focus, writes JSON report and PNG screenshots.
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import json
from pathlib import Path
import threading
import time
from typing import Any
from urllib.parse import urlparse

from favbrain.config import AppConfig
from favbrain.storage import Storage

SAMPLE_QUOTE = "真正决定长期复利的不是收藏数量，而是写稿时十秒内找回原话与出处的能力。"
SAMPLE_NUMERIC_LINE = "我们测了两次。-12℃才是正确读数。3.14是记录圆周率的近似值。"
SAMPLE_NOTE = "实测笔记：这是关闭前五百毫秒内敲下的最后一个字：稳"
SAMPLE_BOOKMARKS_HTML = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">
<TITLE>Bookmarks</TITLE>
<DL><p>
  <DT><A HREF="https://example.org/sqlite-local-first" ADD_DATE="1734500000">SQLite 本地优先架构笔记</A>
  <DT><A HREF="https://example.org/creator-workflow" ADD_DATE="1734500100">创作者知识库复用实践</A>
</DL><p>
"""


def _run_on_main_sync(fn: Any, timeout: float = 15.0) -> Any:
    from PyObjCTools import AppHelper

    done = threading.Event()
    box: dict[str, Any] = {"value": None, "error": None}

    def _wrapped() -> None:
        try:
            box["value"] = fn()
        except Exception as exc:
            box["error"] = exc
        finally:
            done.set()

    AppHelper.callAfter(_wrapped)
    if not done.wait(timeout):
        raise TimeoutError("Timed out waiting for Cocoa main thread action")
    if box["error"] is not None:
        raise box["error"]
    return box["value"]


def _eval_js(controller: Any, script: str, timeout: float = 4.0) -> Any:
    return _run_on_main_sync(lambda: controller.eval_js_sync_on_main(script, timeout=timeout), timeout=timeout + 2.0)


def _wait_until(predicate: Any, *, timeout: float = 10.0, interval: float = 0.08, label: str = "condition") -> Any:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"Timed out waiting for {label} (last={last!r})")


def _capture_webview_png(controller: Any, out_path: Path) -> dict[str, Any]:
    """Capture a real rendered WKWebView PNG snapshot without activating or focusing the app."""
    import AppKit
    import Foundation
    import WebKit

    def _snap() -> dict[str, Any]:
        bv = controller._get_browser_view()
        if bv is None or bv.webview is None:
            raise RuntimeError("WKWebView not available for snapshot")
        state: dict[str, Any] = {"done": False, "image": None, "error": None}
        cfg = WebKit.WKSnapshotConfiguration.alloc().init()
        cfg.setAfterScreenUpdates_(True)

        def handler(image: Any, error: Any) -> None:
            state["image"] = image
            state["error"] = str(error) if error is not None else None
            state["done"] = True

        bv.webview.takeSnapshotWithConfiguration_completionHandler_(cfg, handler)
        deadline = time.monotonic() + 8.0
        rl = Foundation.NSRunLoop.currentRunLoop()
        while not state["done"] and time.monotonic() < deadline:
            rl.runMode_beforeDate_(
                Foundation.NSDefaultRunLoopMode,
                Foundation.NSDate.dateWithTimeIntervalSinceNow_(0.02),
            )
        if state["error"] or state["image"] is None:
            raise RuntimeError(f"WKWebView snapshot failed: {state['error']}")
        tiff = state["image"].TIFFRepresentation()
        rep = AppKit.NSBitmapImageRep.imageRepWithData_(tiff)
        png_data = rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, None)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(bytes(png_data))
        return {
            "path": str(out_path),
            "bytes": out_path.stat().st_size,
            "width": int(rep.pixelsWide()),
            "height": int(rep.pixelsHigh()),
        }

    return _run_on_main_sync(_snap, timeout=12.0)


def _inspect_menus() -> list[dict[str, Any]]:
    import AppKit

    def _read() -> list[dict[str, Any]]:
        menu = AppKit.NSApplication.sharedApplication().mainMenu()
        result: list[dict[str, Any]] = []
        if menu is None:
            return result
        for top in menu.itemArray():
            sub = top.submenu()
            items = []
            if sub is not None:
                for mi in sub.itemArray():
                    if mi.isSeparatorItem():
                        continue
                    items.append(
                        {
                            "title": str(mi.title()),
                            "key": str(mi.keyEquivalent() or ""),
                            "modifiers": int(mi.keyEquivalentModifierMask()),
                        }
                    )
            result.append({"title": str(sub.title() if sub else top.title()), "items": items})
        return result

    return _run_on_main_sync(_read)


def _write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def run_packaged_verification(
    controller: Any,
    *,
    url: str,
    data_dir: Path,
    output_dir: Path,
    phase: str = "phase1",
) -> None:
    """Execute deterministic background E2E acceptance inside the real packaged iClip.app process."""
    import AppKit

    port = urlparse(url).port
    report: dict[str, Any] = {
        "phase": phase,
        "port": port,
        "data_dir": str(data_dir),
        "ok": False,
        "checks": {},
        "screenshots": [],
        "error": "",
    }
    report_path = output_dir / f"verify-{phase}.json"

    try:
        _wait_until(
            lambda: _eval_js(
                controller,
                "document.readyState === 'complete' && document.getElementById('brand-name')?.textContent === 'iClip'",
            ),
            timeout=12.0,
            label="iClip UI boot",
        )
        time.sleep(0.25)

        if phase == "phase1":
            # 1. Empty library Chinese-first boot & branding
            boot_info = json.loads(
                _eval_js(
                    controller,
                    "JSON.stringify({"
                    "title: document.title,"
                    "lang: document.documentElement.lang,"
                    "theme: document.documentElement.dataset.theme,"
                    "brandName: document.getElementById('brand-name')?.textContent,"
                    "brandSub: document.getElementById('brand-sub')?.textContent,"
                    "emptyHidden: document.getElementById('empty')?.hidden,"
                    "emptyTitle: document.getElementById('empty-title')?.textContent"
                    "})",
                )
            )
            assert boot_info["brandName"] == "iClip", boot_info
            assert boot_info["brandSub"] == "by Isaac", boot_info
            assert boot_info["title"] == "iClip by Isaac", boot_info
            assert boot_info["lang"] == "zh", boot_info
            assert boot_info["emptyHidden"] is False, boot_info
            report["checks"]["empty_boot"] = boot_info
            report["screenshots"].append(_capture_webview_png(controller, output_dir / "01-empty-zh.png"))

            # 2. Native menu bar check (including shortcut keys AND Cocoa modifier flags)
            menus = _inspect_menus()
            menu_titles = [m["title"] for m in menus]
            assert menu_titles == ["iClip", "文件", "编辑", "显示", "窗口"], menus
            by_title = {it["title"]: it for m in menus for it in m["items"]}
            cmd_flag = int(AppKit.NSEventModifierFlagCommand)
            shift_cmd_flag = int(AppKit.NSEventModifierFlagShift | AppKit.NSEventModifierFlagCommand)
            for label, key, mod in (
                ("添加链接…", "n", cmd_flag),
                ("导入收藏…", "i", shift_cmd_flag),
                ("保存笔记", "s", cmd_flag),
                ("关闭窗口", "w", cmd_flag),
                ("查找…", "f", cmd_flag),
                ("退出 iClip", "q", cmd_flag),
            ):
                entry = by_title.get(label)
                assert entry and entry["key"] == key and entry["modifiers"] == mod, (label, entry)
            assert "关于 iClip by Isaac" in by_title, by_title
            report["checks"]["native_menus"] = {
                "titles": menu_titles,
                "verified_shortcuts": ["⌘N", "⇧⌘I", "⌘S", "⌘W", "⌘F", "⌘Q"],
            }

            # 3. Offline import + add link + compressed .md.gz long transcript (100 prelude lines + numeric quote)
            _eval_js(
                controller,
                f"(async () => {{"
                f"const r = await fetch('/api/import', {{method:'POST', headers:{{'Content-Type':'application/json'}}, "
                f"body: JSON.stringify({{format:'bookmarks', content:{json.dumps(SAMPLE_BOOKMARKS_HTML)}}})}});"
                f"window.__impRes = JSON.stringify(await r.json());"
                f"}})(), 'ok'",
            )
            import_res = json.loads(_wait_until(lambda: _eval_js(controller, "window.__impRes || ''"), label="import result"))
            assert import_res.get("added") == 2, import_res

            _eval_js(
                controller,
                "window.__iclipCommand('add');"
                "document.getElementById('add-url-input').value = 'https://93.184.216.34/manual-clip';"
                "document.getElementById('queue-url-btn').click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(controller, "document.querySelectorAll('#item-grid .clip').length >= 3"),
                label="3 clips rendered",
            )

            # Seed isolated podcast with 100 prelude lines + compressed .md.gz containing -12℃, 3.14 & quote
            store = Storage(AppConfig(data_dir=data_dir))
            vid_item, _ = store.upsert_item(
                url="https://example.org/podcast/ep-42",
                platform="podcast_rss",
                title="长视频播客实战复盘 Ep.42",
                author="林深见鹿",
                summary="本期讨论创作者工作流与知识资产沉淀。",
                raw_text="本期播客简介：原文简介不含逐字稿原句。",
                duration_sec=1845,
            )
            prelude = "\n".join(f"- `[00:{idx % 60:02d}]` 虚构前文段落第 {idx + 1} 行，用于验证长逐字稿自动定位。" for idx in range(100))
            store.save_transcript(
                vid_item["id"],
                f"# Transcript: 长视频播客实战复盘 Ep.42\n{prelude}\n- `[04:18]` {SAMPLE_QUOTE}\n- `[05:17]` {SAMPLE_NUMERIC_LINE}\n",
            )
            _eval_js(controller, "window.__iclipCommand('reload'); 'ok'")
            _wait_until(
                lambda: _eval_js(controller, "document.querySelectorAll('#item-grid .clip').length >= 4"),
                label="4 clips rendered",
            )

            # 4. Chinese numeric quote search (-12℃ preserved with timestamp [05:17])
            _eval_js(
                controller,
                "(() => { const el = document.getElementById('search-input');"
                "el.value = '正确读数';"
                "el.dispatchEvent(new Event('input', {bubbles:true})); return 'ok'; })()",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "document.querySelectorAll('#item-grid .clip').length === 1 && "
                    "Boolean(document.querySelector('.match-quote')?.textContent.includes('-12℃才是正确读数'))",
                ),
                label="numeric transcript quote search hit",
            )
            numeric_quote = _eval_js(controller, "document.querySelector('.match-quote').textContent")
            assert numeric_quote == "[05:17] -12℃才是正确读数。", numeric_quote
            report["checks"]["numeric_quote_preserved"] = numeric_quote

            # Also verify decimal 3.14 preservation via independent search
            _eval_js(
                controller,
                "(() => { const el = document.getElementById('search-input');"
                "el.value = '圆周率';"
                "el.dispatchEvent(new Event('input', {bubbles:true})); return 'ok'; })()",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "document.querySelectorAll('#item-grid .clip').length === 1 && "
                    "Boolean(document.querySelector('.match-quote')?.textContent.includes('3.14是记录圆周率的近似值'))",
                ),
                label="decimal transcript quote search hit",
            )
            decimal_quote = _eval_js(controller, "document.querySelector('.match-quote').textContent")
            assert decimal_quote == "[05:17] 3.14是记录圆周率的近似值。", decimal_quote
            report["checks"]["decimal_quote_preserved"] = decimal_quote

            # Also verify primary Chinese quote search & screenshot
            _eval_js(
                controller,
                "(() => { const el = document.getElementById('search-input');"
                "el.value = '十秒内找回原话';"
                "el.dispatchEvent(new Event('input', {bubbles:true})); return 'ok'; })()",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "document.querySelectorAll('#item-grid .clip').length === 1 && "
                    "Boolean(document.querySelector('.match-quote')?.textContent.includes('十秒内找回原话'))",
                ),
                label="compressed transcript quote search hit",
            )
            quote_card_text = _eval_js(controller, "document.querySelector('.match-quote').textContent")
            report["checks"]["transcript_search_quote"] = quote_card_text
            report["screenshots"].append(_capture_webview_png(controller, output_dir / "02-search-quote-zh.png"))

            # 5. Copy quote & source with denied clipboard -> manual select fallback dialog
            _eval_js(
                controller,
                "Object.defineProperty(navigator, 'clipboard', {configurable:true, value:{writeText: () => Promise.reject(new Error('denied'))}});"
                "document.querySelector('.btn-quote').click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(controller, "document.getElementById('text-dialog').open"),
                label="manual copy fallback dialog",
            )
            time.sleep(0.32)
            fallback_text = _eval_js(controller, "document.getElementById('copy-text').value")
            assert SAMPLE_QUOTE in fallback_text, fallback_text
            assert "长视频播客实战复盘 Ep.42" in fallback_text, fallback_text
            assert "林深见鹿" in fallback_text, fallback_text
            assert "https://example.org/podcast/ep-42" in fallback_text, fallback_text
            report["checks"]["quote_citation_fallback"] = fallback_text
            report["screenshots"].append(_capture_webview_png(controller, output_dir / "03-quote-citation-fallback.png"))
            _eval_js(controller, "document.getElementById('text-dialog').close(); 'ok'")

            # 6. Open reader -> verify long-transcript auto-scroll (BUG-174) WITHOUT relying on rAF + capture layout/occlusion telemetry
            _eval_js(
                controller,
                "(() => { window.__iclipRafCount = 0; "
                "if (typeof window.requestAnimationFrame === 'function') {"
                "  const tick = () => { window.__iclipRafCount += 1; };"
                "  window.requestAnimationFrame(() => { tick(); window.requestAnimationFrame(tick); });"
                "} return 'ok'; })()",
            )
            _eval_js(controller, "document.querySelector('#item-grid .open-card').click(); 'ok'")
            _wait_until(
                lambda: _eval_js(controller, "document.getElementById('detail-modal').open && !document.getElementById('quote-bar').hidden"),
                label="reader open with quote bar",
            )
            occlusion_visible = _run_on_main_sync(
                lambda: bool(
                    int(controller._get_browser_view().window.occlusionState())
                    & int(AppKit.NSWindowOcclusionStateVisible)
                )
            )
            scroll_info = json.loads(
                _eval_js(
                    controller,
                    "JSON.stringify((() => {"
                    "const body = document.getElementById('modal-body');"
                    "const hit = body.querySelector('.match-hit');"
                    "const br = body.getBoundingClientRect();"
                    "const hr = hit ? hit.getBoundingClientRect() : null;"
                    "return {"
                    "scrollTop: Math.round(body.scrollTop),"
                    "scrollHeight: Math.round(body.scrollHeight),"
                    "clientHeight: Math.round(body.clientHeight),"
                    "hasHit: !!hit,"
                    "inViewport: !!(hr && br.height > 0 && hr.top >= br.top - 4 && hr.bottom <= br.bottom + 4),"
                    "visibilityState: document.visibilityState,"
                    "rafCount: Number(window.__iclipRafCount || 0)"
                    "};"
                    "})())",
                )
            )
            scroll_info["occlusionVisible"] = occlusion_visible
            assert (
                scroll_info["scrollHeight"] > scroll_info["clientHeight"]
                and scroll_info["scrollTop"] > 100
                and scroll_info["inViewport"] is True
            ), scroll_info
            report["checks"]["long_transcript_scroll"] = scroll_info

            # Double-click read button: unread -> read -> unread
            _eval_js(controller, "document.getElementById('modal-read-btn').click(); 'ok'")
            _wait_until(lambda: _eval_js(controller, "document.getElementById('modal-read-btn').textContent === '标为未读'"), label="mark read")
            _eval_js(controller, "document.getElementById('modal-read-btn').click(); 'ok'")
            _wait_until(lambda: _eval_js(controller, "document.getElementById('modal-read-btn').textContent === '标为已读'"), label="mark unread")
            report["checks"]["reader_double_click_read_toggle"] = "unread->read->unread"

            # 7. Switch BOTH theme (dark) AND language (en), then type note and trigger ⌘Q strictly within <500ms!
            _eval_js(controller, "document.getElementById('theme-toggle-btn').click(); document.getElementById('lang-toggle-btn').click(); 'ok'")
            report["stage"] = "pre_terminate"
            report["ok"] = False
            report["external_confirmation_required"] = True
            _write_report(report_path, report)

            t_input_start = time.monotonic()
            _eval_js(
                controller,
                f"(() => {{ const ta = document.getElementById('personal-note');"
                f"ta.value = {json.dumps(SAMPLE_NOTE)};"
                f"ta.dispatchEvent(new Event('input', {{bubbles:true}})); return 'typed'; }})()",
            )

            # Dispatch genuine Cocoa ⌘Q terminate_ immediately; NEVER mark ok=True before external exit/DB verification!
            def _invoke_terminate() -> None:
                elapsed_ms = round((time.monotonic() - t_input_start) * 1000, 1)
                report["checks"]["quit_interval_ms"] = elapsed_ms
                report["stage"] = "terminate_dispatched"
                report["ok"] = False
                _write_report(report_path, report)
                AppKit.NSApplication.sharedApplication().terminate_(None)

            from PyObjCTools import AppHelper

            AppHelper.callAfter(_invoke_terminate)
            return

        if phase == "phase2":
            # 1. Verify persistence of BOTH language (en) and theme (dark) and last char of note after restart
            persisted = json.loads(
                _eval_js(
                    controller,
                    "JSON.stringify({"
                    "lang: document.documentElement.lang,"
                    "theme: document.documentElement.dataset.theme,"
                    "count: document.getElementById('count')?.textContent"
                    "})",
                )
            )
            assert persisted["lang"] == "en", persisted
            assert persisted["theme"] == "dark", persisted
            assert int(persisted["count"]) >= 4, persisted
            report["checks"]["reopen_persistence"] = persisted

            _eval_js(
                controller,
                "(() => { const btn = [...document.querySelectorAll('#item-grid .open-card')].find(b => b.textContent.includes('Ep.42'));"
                "btn && btn.click(); return 'ok'; })()",
            )
            _wait_until(lambda: _eval_js(controller, "document.getElementById('detail-modal').open"), label="reopen reader")
            saved_note = _eval_js(controller, "document.getElementById('personal-note').value")
            assert saved_note == SAMPLE_NOTE, f"Expected {SAMPLE_NOTE!r}, got {saved_note!r}"
            report["checks"]["last_char_preserved"] = saved_note
            _eval_js(controller, "document.getElementById('modal-close-btn').click(); 'ok'")
            _wait_until(lambda: not _eval_js(controller, "document.getElementById('detail-modal').open"), label="reader closed")

            # Switch back to zh + light for compact 860x620 & About screenshots
            _eval_js(controller, "document.getElementById('theme-toggle-btn').click(); document.getElementById('lang-toggle-btn').click(); 'ok'")
            time.sleep(0.2)
            _run_on_main_sync(
                lambda: controller._get_browser_view().window.setContentSize_(AppKit.NSSize(860, 620))
            )
            time.sleep(0.25)
            layout_860 = json.loads(
                _eval_js(
                    controller,
                    "JSON.stringify((() => {"
                    "const ids = ['search-input','add-btn','queue-btn','lang-toggle-btn','settings-btn'];"
                    "const vw = window.innerWidth, vh = window.innerHeight;"
                    "const checks = Object.fromEntries(ids.map(id => {"
                    "  const r = document.getElementById(id).getBoundingClientRect();"
                    "  return [id, {w: Math.round(r.width), h: Math.round(r.height), inView: r.width > 0 && r.height > 0 && r.left >= 0 && r.right <= vw + 1 && r.bottom <= vh + 1}];"
                    "}));"
                    "return {vw, vh, overflowX: document.documentElement.scrollWidth > vw + 1, checks};"
                    "})())",
                )
            )
            assert layout_860["overflowX"] is False, layout_860
            assert all(v["inView"] for v in layout_860["checks"].values()), layout_860
            report["checks"]["layout_860x620"] = layout_860
            report["screenshots"].append(_capture_webview_png(controller, output_dir / "04-compact-860x620.png"))

            # 2. About iClip by Isaac dialog
            _eval_js(controller, "window.__iclipCommand('about'); 'ok'")
            _wait_until(lambda: _eval_js(controller, "document.getElementById('settings-dialog').open && document.getElementById('about-section').open"), label="about dialog")
            time.sleep(0.32)
            about_info = json.loads(
                _eval_js(
                    controller,
                    "JSON.stringify({"
                    "heading: document.getElementById('about-heading').textContent,"
                    "version: document.getElementById('about-version').textContent,"
                    "bundle: document.getElementById('about-bundle').textContent"
                    "})",
                )
            )
            assert about_info["heading"] == "iClip by Isaac", about_info
            assert about_info["bundle"] == "io.github.woshiniudunisaac.iclip", about_info
            report["checks"]["about_dialog"] = about_info
            report["screenshots"].append(_capture_webview_png(controller, output_dir / "05-about-iclip-by-isaac.png"))
            _eval_js(controller, "document.getElementById('settings-dialog').close(); 'ok'")

            # 3. ⌘W close-to-hide + Dock single-window reopen (check visible titled main windows!)
            def _test_hide_reopen() -> dict[str, Any]:
                bv = controller._get_browser_view()
                win = bv.window
                win_num = int(win.windowNumber())
                app = AppKit.NSApplication.sharedApplication()
                visible_main = lambda: [w for w in app.windows() if w.isVisible() and str(w.title() or "") == "iClip"]
                before_vis = len(visible_main())
                win.performClose_(None)
                import Foundation

                rl = Foundation.NSRunLoop.currentRunLoop()
                for _ in range(10):
                    rl.runMode_beforeDate_(
                        Foundation.NSDefaultRunLoopMode,
                        Foundation.NSDate.dateWithTimeIntervalSinceNow_(0.02),
                    )
                hidden_after_cmd_w = not bool(win.isVisible())
                vis_while_hidden = len(visible_main())
                still_alive = not controller.quitting
                app.delegate().applicationShouldHandleReopen_hasVisibleWindows_(app, False)
                visible_after_dock = bool(win.isVisible())
                after_vis = len(visible_main())
                same_window = int(win.windowNumber()) == win_num
                return {
                    "hidden_after_cmd_w": hidden_after_cmd_w,
                    "visible_main_while_hidden": vis_while_hidden,
                    "still_alive_after_cmd_w": still_alive,
                    "visible_after_dock_reopen": visible_after_dock,
                    "same_single_window": same_window,
                    "visible_main_before": before_vis,
                    "visible_main_after": after_vis,
                }

            hide_reopen = _run_on_main_sync(_test_hide_reopen)
            assert hide_reopen["hidden_after_cmd_w"] is True, hide_reopen
            assert hide_reopen["visible_main_while_hidden"] == 0, hide_reopen
            assert hide_reopen["still_alive_after_cmd_w"] is True, hide_reopen
            assert hide_reopen["visible_after_dock_reopen"] is True, hide_reopen
            assert hide_reopen["same_single_window"] is True, hide_reopen
            assert hide_reopen["visible_main_after"] == 1, hide_reopen
            report["checks"]["cmd_w_hide_and_dock_reopen"] = hide_reopen

            report["stage"] = "terminate_dispatched"
            report["ok"] = False
            report["external_confirmation_required"] = True
            _write_report(report_path, report)

            from PyObjCTools import AppHelper

            AppHelper.callAfter(lambda: AppKit.NSApplication.sharedApplication().terminate_(None))
            return

        if phase == "radar":
            import sqlite3
            from favbrain.radar import migrate_radar_history

            store = Storage(AppConfig(data_dir=data_dir))
            existing_item, _ = store.upsert_item(
                url="https://www.douyin.com/video/7400000000000099001?previous_page=share",
                platform="douyin",
                title="已有收藏原标题（不可覆写）",
                author="WK百万博主",
                summary="原收藏摘要",
                raw_text="原收藏正文",
            )
            output_dir.mkdir(parents=True, exist_ok=True)
            seed_db = output_dir / "_wk_radar_seed.sqlite3"
            if seed_db.exists():
                seed_db.unlink()
            sconn = sqlite3.connect(str(seed_db))
            try:
                sconn.executescript(
                    """
                    CREATE TABLE watchlist_creators (
                        creator_key TEXT PRIMARY KEY,
                        platform TEXT,
                        creator_id TEXT,
                        nickname TEXT,
                        current_fans INTEGER,
                        works_count INTEGER,
                        pinned INTEGER,
                        active INTEGER,
                        manual_edited INTEGER DEFAULT 0,
                        dedup_status TEXT DEFAULT 'primary'
                    );
                    CREATE TABLE creator_videos (
                        video_key TEXT PRIMARY KEY,
                        creator_key TEXT,
                        platform TEXT,
                        video_id TEXT,
                        author_nickname TEXT,
                        title TEXT,
                        desc TEXT,
                        url TEXT,
                        published_at TEXT,
                        likes INTEGER,
                        collects INTEGER,
                        weighted_score REAL,
                        score_ratio REAL,
                        is_viral INTEGER,
                        in_favorites INTEGER,
                        structured_markdown TEXT,
                        viral_markdown TEXT,
                        raw_transcript_md TEXT
                    );
                    CREATE TABLE viral_deconstructions (
                        id TEXT PRIMARY KEY,
                        source_platform TEXT,
                        video_key TEXT,
                        source_url TEXT,
                        author TEXT,
                        title TEXT,
                        hook_formula TEXT,
                        structure_skeleton TEXT,
                        viral_breakdown_md TEXT,
                        deconstructed_at TEXT
                    );
                    CREATE TABLE iclip_references (
                        ref_id TEXT PRIMARY KEY,
                        platform TEXT,
                        title TEXT,
                        author TEXT,
                        source_url TEXT,
                        summary TEXT
                    );
                    """
                )
                sconn.executemany(
                    "INSERT INTO watchlist_creators VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        ("wechat_mp:wk_hist_mp", "wechat_mp", "wk_hist_mp", "WK历史停用公众号", 0, 120, 1, 0, 1, "primary"),
                        ("douyin:wk_million", "douyin", "wk_million", "WK百万粉博主", 2400000, 90, 0, 1, 0, "primary"),
                        ("youtube:wk_mid", "youtube", "wk_mid", "WK中腰部博主", 580000, 60, 0, 1, 0, "primary"),
                        ("xiaohongshu:wk_low_pin", "xiaohongshu", "wk_low_pin", "WK低粉置顶博主", 4200, 150, 1, 1, 0, "primary"),
                    ],
                )
                now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                sconn.executemany(
                    "INSERT INTO creator_videos VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            "wechat_mp:wk_mp_v1",
                            "wechat_mp:wk_hist_mp",
                            "wechat_mp",
                            "wk_mp_v1",
                            "WK历史停用公众号",
                            "WK公众号爆款长文历史正文实测",
                            "公众号历史文章摘要",
                            "https://mp.weixin.qq.com/s/wk_mp_v1",
                            now_iso,
                            18000,
                            9200,
                            82000.0,
                            3.6,
                            1,
                            0,
                            "## 历史结构化正文\nWK_STRUCT_BODY_OK",
                            "## 历史爆款拆解\nWK_VIRAL_BODY_OK",
                            "## 历史原始逐字稿\nWK_RAW_BODY_OK",
                        ),
                        (
                            "douyin:7400000000000099001",
                            "douyin:wk_million",
                            "douyin",
                            "7400000000000099001",
                            "WK百万粉博主",
                            "WK同视频不同URL收藏去重实测",
                            "验证按稳定视频ID去重",
                            "https://www.douyin.com/video/7400000000000099001",
                            now_iso,
                            65000,
                            31000,
                            155000.0,
                            4.5,
                            1,
                            1,
                            "",
                            "",
                            "",
                        ),
                        (
                            "douyin:7400000000000099002",
                            "douyin:wk_million",
                            "douyin",
                            "7400000000000099002",
                            "WK百万粉博主",
                            "WK未匹配历史标记按需收藏实测",
                            "验证未匹配历史标记可找回并按需单条收藏",
                            "https://www.douyin.com/video/7400000000000099002",
                            now_iso,
                            42000,
                            19000,
                            98000.0,
                            3.1,
                            1,
                            1,
                            "",
                            "",
                            "",
                        ),
                    ],
                )
                sconn.execute(
                    "INSERT INTO viral_deconstructions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        "vd_wk_1",
                        "wechat_mp",
                        "wechat_mp:wk_mp_v1",
                        "https://mp.weixin.qq.com/s/wk_mp_v1",
                        "WK历史停用公众号",
                        "WK公众号爆款拆解样本",
                        "反常识标题钩子",
                        "钩子→案例→行动",
                        "## 拆解全文\nWK_DECON_BODY_OK",
                        now_iso,
                    ),
                )
                sconn.execute(
                    "INSERT INTO iclip_references VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        "ref_wk_1",
                        "douyin",
                        "WK跨库引用回看样本",
                        "WK百万粉博主",
                        "https://www.douyin.com/video/7400000000000099001",
                        "验证 200 跨库引用可在雷达中回看并关联既有收藏。",
                    ),
                )
                sconn.commit()
            finally:
                sconn.close()

            mig_res = migrate_radar_history(store, seed_db)
            assert mig_res["creators"]["wechat_normalized"] == 1, mig_res
            assert mig_res["favorites_reconciliation"]["matched_active_by_video_id"] == 1, mig_res
            assert mig_res["deconstructions"]["linked_to_radar_video"] == 1, mig_res
            report["checks"]["migration"] = {
                "wechat_normalized": mig_res["creators"]["wechat_normalized"],
                "matched_active_by_video_id": mig_res["favorites_reconciliation"]["matched_active_by_video_id"],
                "deconstructions_linked": mig_res["deconstructions"]["linked_to_radar_video"],
            }

            # 1. Switch to Viral Radar view via top-level primary module in real WKWebView
            _eval_js(controller, "document.querySelector('#primary-modules button[data-module=\"radar\"]')?.click(); 'ok'")
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "Boolean(!document.querySelector('#radar-view')?.hidden && document.querySelectorAll('#radar-view .radar-video-card').length >= 3 "
                    "&& document.querySelector('#platforms')?.dataset?.scope === 'radar' "
                    "&& !document.querySelector('#radar-view [data-radar-vplat], #radar-view [data-radar-cplat], #radar-view [data-radar-dplat]'))",
                ),
                label="radar videos rendered via Scheme A sidebar",
            )

            # 2. Verify unmatched legacy favorite chip finds 99002 without auto-creating items, then on-demand single clip works
            _wait_until(
                lambda: _eval_js(controller, "Boolean(document.querySelector('#radar-view button[data-radar-legacy-fav]'))"),
                label="legacy unmatched fav chip visible",
            )
            _eval_js(controller, "document.querySelector('#radar-view button[data-radar-legacy-fav]')?.click(); 'ok'")
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "document.querySelectorAll('#radar-view .radar-video-card').length === 1 && "
                    "Boolean(document.querySelector('#radar-view button[data-radar-clip=\"douyin:7400000000000099002\"]'))",
                ),
                label="legacy unmatched fav filtered",
            )
            # Clear legacy filter back to all
            _eval_js(controller, "document.querySelector('#radar-view button[data-radar-legacy-fav]')?.click(); 'ok'")
            _wait_until(
                lambda: _eval_js(controller, "document.querySelectorAll('#radar-view .radar-video-card').length >= 3"),
                label="all radar videos restored",
            )
            pre_clipped = _eval_js(
                controller,
                "Boolean(document.querySelector('#radar-view button[data-radar-clip=\"douyin:7400000000000099001\"]')?.classList.contains('is-clipped'))",
            )
            assert pre_clipped is True, pre_clipped
            _eval_js(
                controller,
                "document.querySelector('#radar-view button[data-radar-clip=\"douyin:7400000000000099002\"]')?.click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "Boolean(document.querySelector('#radar-view button[data-radar-clip=\"douyin:7400000000000099002\"]')?.classList.contains('is-clipped'))",
                ),
                label="one-click clip updated",
            )
            # Ensure total active items is 2 (no duplicate for 99001, exact 1 added for 99002)
            with store.connect() as vconn:
                item_cnt = int(vconn.execute("SELECT COUNT(*) FROM items WHERE deleted_at IS NULL").fetchone()[0])
                orig_title = str(vconn.execute("SELECT title FROM items WHERE id = ?", (existing_item["id"],)).fetchone()[0])
            assert item_cnt == 2, item_cnt
            assert orig_title == "已有收藏原标题（不可覆写）", orig_title
            report["checks"]["favorite_dedup"] = {"active_items": item_cnt, "existing_title_preserved": True}

            # 3. Filter videos by WeChat (`wechat`) via left sidebar -> stays in radar + shows normalized wechat_mp video + open detail modal
            _eval_js(
                controller,
                "document.querySelector('#platforms[data-scope=\"radar\"] button[data-platform=\"wechat\"]')?.click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "Boolean(!document.querySelector('#radar-view')?.hidden) && "
                    "document.querySelectorAll('#radar-view .radar-video-card').length === 1 && "
                    "Boolean(document.querySelector('#radar-view button[data-radar-open-video=\"wechat:wk_mp_v1\"]'))",
                ),
                label="wechat filter shows normalized video",
            )
            _eval_js(
                controller,
                "document.querySelector('#radar-view .radar-video-card[data-video-key=\"wechat:wk_mp_v1\"] .radar-video-desc')?.click() || document.querySelector('#radar-view button[data-radar-open-video=\"wechat:wk_mp_v1\"]')?.click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "Boolean(document.getElementById('detail-modal')?.open && "
                    "(document.getElementById('modal-body')?.textContent || '').includes('WK_STRUCT_BODY_OK'))",
                ),
                label="unified radar detail modal structured_md",
            )
            _eval_js(
                controller,
                "document.querySelector('#modal-tabs button[data-tab=\"teardown\"]')?.click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "(document.getElementById('modal-body')?.textContent || '').includes('WK_VIRAL_BODY_OK')",
                ),
                label="unified radar detail modal viral_md",
            )
            report["checks"]["wechat_video_and_body_modal"] = True
            _eval_js(controller, "document.getElementById('modal-close-btn')?.click(); 'ok'")
            _wait_until(
                lambda: _eval_js(controller, "!document.getElementById('detail-modal')?.open"),
                label="unified radar detail modal closed",
            )

            # 4. Switch to Deconstructions mode -> verify migrated deconstruction is reachable
            _eval_js(
                controller,
                "document.querySelector('#radar-view button[data-radar-mode=\"deconstructions\"]')?.click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "document.querySelectorAll('#radar-view .radar-decon-card').length === 1 && "
                    "(document.querySelector('#radar-view .radar-decon-card')?.textContent || '').includes('WK公众号爆款拆解样本')",
                ),
                label="migrated deconstruction visible",
            )
            report["checks"]["deconstructions_reachable"] = True

            # 4b. Switch sub-toggle to Cross-library references -> select Douyin via left sidebar -> verify migrated reference is reachable
            _eval_js(
                controller,
                "document.querySelector('#radar-view button[data-radar-dsub=\"refs\"]')?.click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "document.querySelector('#radar-view button[data-radar-dsub=\"refs\"]')?.getAttribute('aria-pressed') === 'true'",
                ),
                label="refs sub-mode selected",
            )
            _eval_js(
                controller,
                "document.querySelector('#platforms[data-scope=\"radar\"] button[data-platform=\"douyin\"]')?.click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "document.querySelectorAll('#radar-view .radar-decon-card[data-ref-id]').length === 1 && "
                    "(document.querySelector('#radar-view .radar-decon-card[data-ref-id]')?.textContent || '').includes('WK跨库引用回看样本')",
                ),
                label="migrated cross-library reference visible",
            )
            report["checks"]["references_reachable"] = True

            # Re-select WeChat before switching to Creators mode to prove platform carries cleanly across sub-modes
            _eval_js(
                controller,
                "document.querySelector('#platforms[data-scope=\"radar\"] button[data-platform=\"wechat\"]')?.click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "document.querySelector('#platforms[data-scope=\"radar\"] button[data-platform=\"wechat\"]')?.getAttribute('aria-pressed') === 'true'",
                ),
                label="wechat selected before creators switch",
            )

            # 5. Switch to Creators mode -> WeChat remains selected automatically across radar sub-modes -> verify inactive viewing path + strict fan ranking
            _eval_js(
                controller,
                "document.querySelector('#views button[data-radar-mode=\"creators\"]')?.click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "Boolean(document.querySelector('#platforms[data-scope=\"radar\"] button[data-platform=\"wechat\"][aria-pressed=\"true\"]') "
                    "&& document.querySelector('#radar-view button[data-radar-show-inactive]'))",
                ),
                label="creators mode preserves wechat & shows inactive banner",
            )
            _eval_js(
                controller,
                "document.querySelector('#radar-view button[data-radar-show-inactive]')?.click(); 'ok'",
            )
            _wait_until(
                lambda: _eval_js(
                    controller,
                    "Boolean(document.querySelector('#radar-view .radar-creator-card[data-creator-key=\"wechat:wk_hist_mp\"]'))",
                ),
                label="inactive wechat creator visible",
            )
            with store.connect() as vconn:
                mp_active = int(
                    vconn.execute(
                        "SELECT active FROM radar_creators WHERE creator_key = 'wechat:wk_hist_mp'"
                    ).fetchone()[0]
                )
            assert mp_active == 0, mp_active

            # Show all platforms via left sidebar + status=all -> verify strict monotonic fan descending with 0-fan pinned sunk
            _eval_js(
                controller,
                "(() => {"
                "document.querySelector('#platforms[data-scope=\"radar\"] button[data-platform=\"all\"]')?.click();"
                "const sel = document.getElementById('radar-creator-status');"
                "if (sel) { sel.value = 'all'; sel.dispatchEvent(new Event('change', {bubbles:true})); }"
                "return 'ok'; })()",
            )
            _wait_until(
                lambda: _eval_js(controller, "document.querySelectorAll('#radar-view .radar-creator-card').length === 4"),
                label="all 4 creators rendered",
            )
            order_info = json.loads(
                _eval_js(
                    controller,
                    "JSON.stringify({"
                    "keys: [...document.querySelectorAll('#radar-view .radar-creator-card')].map(el => el.dataset.creatorKey),"
                    "fans: [...document.querySelectorAll('#radar-view .radar-creator-card')].map(el => Number(el.dataset.currentFans || 0)),"
                    "badStyle: document.querySelector('#radar-view')?.querySelectorAll('[style]').length || 0,"
                    "extImgs: [...(document.querySelector('#radar-view')?.querySelectorAll('img') || [])].filter(img => /^https?:/i.test(img.getAttribute('src') || '')).length,"
                    "overflowX: document.documentElement.scrollWidth > document.documentElement.clientWidth"
                    "})",
                )
            )
            assert order_info["keys"] == [
                "douyin:wk_million",
                "youtube:wk_mid",
                "xiaohongshu:wk_low_pin",
                "wechat:wk_hist_mp",
            ], order_info
            assert order_info["fans"] == [2400000, 580000, 4200, 0], order_info
            assert order_info["badStyle"] == 0, order_info
            assert order_info["extImgs"] == 0, order_info
            assert order_info["overflowX"] is False, order_info
            report["checks"]["creators_fan_sort_and_inactive"] = {
                "order": order_info["keys"],
                "fans": order_info["fans"],
                "wechat_still_inactive": mp_active == 0,
                "badStyle": order_info["badStyle"],
                "extImgs": order_info["extImgs"],
                "overflowX": order_info["overflowX"],
            }
            report["ok"] = True
            report["stage"] = "completed"
            _write_report(report_path, report)

            from PyObjCTools import AppHelper

            def _stop_clean() -> None:
                app = AppKit.NSApplication.sharedApplication()
                app.stop_(None)
                try:
                    ev = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                        AppKit.NSEventTypeApplicationDefined,
                        (0, 0),
                        0,
                        0,
                        0,
                        None,
                        0,
                        0,
                        0,
                    )
                    app.postEvent_atStart_(ev, True)
                except Exception:
                    pass

            AppHelper.callAfter(_stop_clean)
            return

        raise ValueError(f"Unknown verification phase: {phase}")
    except BaseException as exc:
        controller.exit_code = 1
        controller.quitting = True
        report["ok"] = False
        report["stage"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
        _write_report(report_path, report)
        try:
            from PyObjCTools import AppHelper

            def _stop_with_failure() -> None:
                app = AppKit.NSApplication.sharedApplication()
                # Stop -[NSApplication run] so control returns to Python (closing server & returning exit_code=1)
                # instead of NSApplication.terminate_ calling C exit(0) directly.
                app.stop_(None)
                try:
                    ev = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                        AppKit.NSEventTypeApplicationDefined,
                        (0, 0),
                        0,
                        0,
                        0,
                        None,
                        0,
                        0,
                        0,
                    )
                    app.postEvent_atStart_(ev, True)
                except Exception:
                    pass

            AppHelper.callAfter(_stop_with_failure)
        except Exception:
            pass
