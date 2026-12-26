"""Compile and check the offline reader's public source map and Prompt catalog.

Domain: release documentation. IO: only repository definitions and generated docs,
never the running service, a library, plugin discovery or environment overrides.
Docs: docs/开发文档.md and docs/产品文档.md.
"""
from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from functools import lru_cache
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from favbrain import __version__, ai_cli, ai_engine, builtin_connectors, item_chat, patterns, push_actions
from favbrain.product_doc import DOC_FILES, INDEX_FILENAME, DOC_FILENAME, DEV_FILENAME, unfenced_lines

# Ordered by user journey. Reversing this one map also produces the script -> button index.
FLOWS = {
    "F-01": "web:switchPrimaryModule web:loadOverview server:create_server storage:Storage.get_overview "
            "usage_telemetry:UsageTelemetryRecorder.record_page_view",
    "F-02": "web:loadItems web:runBatchMutation storage:Storage.list_items storage:Storage.batch_update_items "
            "storage:Storage.update_item_user_fields storage:Storage.empty_trash",
    "F-03": "web:openCreatorHome web:loadRadarCreatorProfile web:renderCreatorHomeShell "
            "storage:Storage.list_creator_works radar:get_radar_creator_profile radar:_compute_creator_video_metrics "
            "radar:backfill_radar_creators_from_sqlite",
    "F-04": "web:openRadarVideoDetail web:openItemModal web:openReaderWithItem radar:get_radar_video_detail "
            "storage:Storage.get_item web:renderStructuredTab web:renderStoryboardTab",
    "F-05": "web:sendNoteChatMessage web:appendChatMessageToNote web:loadRecentChatsView "
            "item_chat:build_item_chat_prompt item_chat:send_chat_message item_chat:send_radar_chat_message "
            "item_chat:append_message_to_note item_chat:append_radar_message_to_note "
            "item_chat:get_radar_chats_payload item_chat:list_recent_chat_sessions "
            "radar:update_radar_video_note radar:update_radar_video_fields "
            "storage:Storage.update_item_user_fields",
    "F-06": "web:loadRadarView web:ensureActiveRadarItemClipped radar:list_radar_creators radar:list_radar_videos "
            "radar:list_radar_deconstructions radar:list_radar_references radar:refresh_public_radar "
            "radar:import_radar_payload radar:migrate_radar_history radar:clip_radar_video_to_favorites "
            "search:unified_search",
    "F-07": "web:loadLayersBoard web:loadLayersSlice layers:get_library_head layers:recall_for_task "
            "layers:read_item_slice mcp_server:MCPServer._call_tool",
    "F-08": "web:scanPushActions web:runPushAction push_actions:probe_item_actionable "
            "push_actions:scan_and_enqueue_library push_actions:run_safety_precheck push_actions:run_action_item "
            "push_actions:_invoke_toolless_text_backend push_actions:_deterministic_skill_safety_guide "
            "push_actions:update_action_status",
    "F-09": "web:runSyncAction web:setupCapture sync_engine:SyncEngine.sync_connector "
            "sync_engine:SyncEngine._invoke_with_guard sync_engine:SyncEngine.try_recover_paused_auth "
            "sync_engine:SyncEngine.recover_paused_auth_sources sync_engine:_try_cross_process_lock "
            "connectors:run_connector_action builtin_connectors/__init__:run_builtin_connector "
            "sync_engine:SyncEngine.confirm_history sync_engine:SyncEngine.confirm_single_detail "
            "storage:Storage.commit_sync_batch sync_engine:SyncEngine._run_post_process_loop "
            "ingest:import_export exports:records",
    "F-10": "web:setupAISettings web:renderPromptEditor web:promptSourceMeta plugins:discover_plugins ai_cli:get_ai_config "
            "ai_cli:list_ai_prompts ai_cli:save_ai_prompt ai_cli:render_prompt_template "
            "ai_cli:resolve_effective_model ai_cli:build_cli_invocation ai_cli:run_ai_cli ai_cli:test_cli_connection",
    "F-11": "web:setupPaneResizers web:applyReaderZoom server:_write_preferences mac_window:_MacDesktopController",
    "F-12": "web:setupProductDoc web:openProductDocReader server:create_server product_doc:load_product_doc "
            "product_doc:parse_product_doc_sections web:renderProductDocMarkdown web:highlightDomTextNodes",
    "F-13": "web:setupBookmarklet web:setupCapture web:setupQueueDrawer web:loadQueueSnapshot web:renderQueueDrawer "
            "ingest:ingest_url security:validate_public_url "
            "ingest:detect_platform ingest:canonicalize_url ingest:extract_web_html x_extractor:enrich_x_payload "
            "storage:Storage.upsert_item ai_engine:process_queue_with_ai_cli "
            "queue_manager:get_queue_snapshot queue_manager:prioritize_queue_job "
            "queue_manager:cancel_queue_job queue_manager:retry_queue_jobs "
            "queue_manager:clear_recent_queue_jobs queue_manager:track_queue_job queue_manager:humanize_queue_error",
    "F-14": "web:renderKeyframesCard web:renderInlineKeyframeFigure server:_load_or_fetch_cached_cover "
            "server:_read_cross_feed_asset config:resolve_extra_asset_dirs transcribe:extract_video_keyframes_grid "
            "transcribe:ensure_video_keyframes ai_engine:_embed_keyframes_into_structured_md",
    "F-15": "web:runItemRetranscribe transcribe:transcribe_video_item media_resolver:extract_youtube_subtitles_and_metadata "
            "transcribe:transcribe_media_to_archive transcribe:detect_local_asr_backend storage:Storage.save_transcript "
            "web:setupSearch web:runGlobalSearch web:openGlobalSearchCreator search:unified_search "
            "storage:Storage._extract_match_quote web:formatCitation",
    "F-16": "web:runItemClassify ai_engine:classify_item_with_cli ai_engine:batch_classify_items_with_cli "
            "storage:Storage.save_classification_result web:runItemStructure ai_engine:structure_item_with_cli "
            "storage:Storage.save_structure_result web:runItemFactCheck ai_engine:fact_check_item_with_cli "
            "storage:Storage.save_fact_check_result web:runItemTeardown ai_engine:compute_spoken_rhythm_metrics "
            "ai_engine:discover_local_teardown_evidence ai_engine:teardown_item_with_cli "
            "storage:Storage.save_teardown_result web:runItemStoryboard ai_engine:storyboard_item_with_cli "
            "storage:Storage.save_storyboard_result",
    "F-17": "web:setupHostBridge host_bridge:prepare patterns:load_pattern ai_engine:resolve_host_pattern_spec ai_engine:prepare_item_for_host "
            "host_bridge:save_result ai_engine:save_host_analysis storage:Storage.save_skill "
            "cli:_run cli:serve_mcp mcp_server:MCPServer._read_resource_or_prompt mcp_server:MCPServer._call_tool "
            "providers:resolve_provider providers:ConfiguredAICLIProvider.generate ai_engine:process_item "
            "ai_engine:_run_pattern_pipeline ai_engine:distill_skill ai_engine:host_prompt_text",
}

# Tools and alternate entry points have no corresponding in-app button.
TOOLS = {
    "favbrain/__main__.py": ("main", "python -m favbrain → 命令行入口"),
    "favbrain/onboarding.py": ("doctor", "clipbrain doctor → 本机环境检查"),
    "favbrain/demo.py": ("seed_demo_data", "init --demo → 合成演示数据"),
    "favbrain/_mac_verify.py": ("run_packaged_verification", "隔离图形会话专用验证"),
    "scripts/build_demo.py": ("render", "生成离线演示页"),
    "scripts/demo_adapter.js": ("memoryLibrary", "演示页的内存请求适配"),
    "scripts/build_desktop.py": ("build_app", "桌面构建、验签与显式安装"),
    "scripts/build_doc_index.py": ("compile_index", "生成并校验本索引"),
    "scripts/wheel_docs.py": ("BuildPy", "将固定文档资源装入 wheel"),
    "scripts/generate_iclip_icon.py": ("build_icns", "生成桌面图标"),
    "scripts/verify_iclip_e2e_headless.py": ("SuiteRunner", "隔离库与桌面包离屏验收"),
    "scripts/verify_iclip_sandbox.py": ("main", "专用隔离环境验收"),
}

CORE = {
    "classify": ("F-16", "AI 分类，单条、批量或同步后"),
    "structure": ("F-16 F-15 F-17", "生成精读，普通材料或转写后"),
    "fact_check": ("F-16 F-17", "生成结构化判断"),
    "storyboard": ("F-16 F-17", "生成全篇分镜"),
    "viral_teardown": ("F-16 F-06 F-17", "爆款拆解，单条或批量"),
    "x_structure": ("F-16 F-17", "生成精读，X 复合材料"),
    "skill_distill": ("F-17", "蒸馏默认模板 · 单条、批处理第二步与宿主引用"),
}
VARIABLES = {
    "title": "标题，纸飞机", "author": "作者，示例作者", "platform": "平台，web",
    "folders_json": "候选目录数组，示例为手工", "canonical_folders_desc": "候选目录的兼容别名",
    "items_json": "待归类条目数组，示例为第 1 条纸飞机",
    "content_mode_note": "材料类型和分段说明，如第 1 段",
    "content": "待蒸馏材料，最多 24,000 字符", "url": "来源标识，如 local-note",
    "translation_instruction": "按外文比例添加的双语说明", "raw_text": "本段原文，如沿中线对折",
    "published_at": "发布日期，如 2026-01-01", "summary": "摘要，如折纸步骤",
    "content_text": "待核查的材料，如翼宽会影响航程", "metrics_line": "互动或时长，如时长 20s",
    "visual_note": "画面说明，如无图片附件", "ref_text": "参考文稿，如将两翼展开",
    "likes": "点赞数", "collects": "收藏数", "comments": "评论数", "shares": "分享数",
    "viral_score": "来源爆款分", "cl_ratio": "来源藏赞比", "sh_ratio": "来源分享比例",
}


def source(path: str) -> str:
    file = ROOT / path
    if (not file.is_relative_to(ROOT) or ".." in file.parts or file.resolve() != file
            or not file.is_file() or file.stat().st_size > 2 * 1024 * 1024):
        raise ValueError(f"Invalid documentation source: {path}")
    return file.read_text("utf-8")


@lru_cache(None)
def definitions(path: str) -> dict[str, ast.AST]:
    tree = ast.parse(source(path), filename=path)
    found = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            found[node.name] = node
            if isinstance(node, ast.ClassDef):
                for child in node.body:
                    if isinstance(child, ast.FunctionDef):
                        found[f"{node.name}.{child.name}"] = child
        elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            found[node.targets[0].id] = node
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            found[node.target.id] = node
        elif isinstance(node, ast.ImportFrom) and path == "favbrain/__main__.py":
            found.update({a.name: node for a in node.names})
    return found


def ref(path: str, symbol: str) -> str:
    if path.endswith(".js"):
        js = source(path)
        hits = list(re.finditer(rf"^(?:async )?function {re.escape(symbol)}\(", js, re.M))
        if len(hits) != 1:
            raise ValueError(f"Missing or ambiguous definition: {path} {symbol}")
        line = js.count("\n", 0, hits[0].start()) + 1
    else:
        if symbol not in definitions(path):
            raise ValueError(f"Missing definition: {path} {symbol}")
        line = definitions(path)[symbol].lineno
    return f"{path}:{line} · {symbol}"


def _assignment_values(path: str, function: str, name: str) -> list[ast.expr]:
    nodes = [n.value for n in ast.walk(definitions(path)[function])
             if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    return sorted(nodes, key=lambda n: n.lineno)


def _call_literal(path: str, function: str, called: str, index: int) -> tuple[int, str]:
    calls = [n for n in ast.walk(definitions(path)[function]) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == called]
    (call,) = calls
    arg = call.args[index]
    return arg.lineno, ast.literal_eval(arg)


def _check_calls(scripts: set[str]) -> None:
    """New model call sites require a reviewed route, even if their templates are dynamic."""
    callers = []
    for path in sorted(scripts):
        if not path.endswith(".py"):
            continue
        tree = ast.parse(source(path))
        for fn in tree.body:
            if not isinstance(fn, (ast.ClassDef, ast.FunctionDef)):
                continue
            for call in ast.walk(fn):
                if not isinstance(call, ast.Call):
                    continue
                name = getattr(call.func, "id", getattr(call.func, "attr", ""))
                if name in {"generate", "run_ai_cli", "invoke_configured_cli_text"}:
                    callers.append(f"{path}:{fn.name}:{name}")
    expected = [
        "favbrain/ai_cli.py:test_cli_connection:run_ai_cli",
        "favbrain/ai_engine.py:distill_skill:generate",
        "favbrain/ai_engine.py:distill_skill:generate",
        "favbrain/ai_engine.py:distill_skill:invoke_configured_cli_text",
        "favbrain/providers.py:ConfiguredAICLIProvider:run_ai_cli",
        *(["favbrain/ai_engine.py:_run_pattern_pipeline:generate"] * 8),
        *(f"favbrain/ai_engine.py:{fn}:run_ai_cli" for fn in (
            "classify_item_with_cli", "batch_classify_items_with_cli", "teardown_item_with_cli",
            "structure_item_with_cli", "invoke_configured_cli_text")),
        "favbrain/ai_engine.py:fact_check_item_with_cli:invoke_configured_cli_text",
        "favbrain/ai_engine.py:storyboard_item_with_cli:invoke_configured_cli_text",
        "favbrain/item_chat.py:send_chat_message:invoke_configured_cli_text",
        "favbrain/push_actions.py:_invoke_toolless_text_backend:run_ai_cli",
    ]
    if sorted(callers) != sorted(expected):
        raise ValueError("AI call sites changed. Review Prompt coverage before generating.")


def _render_keys(key: str) -> set[str]:
    """Verify the real render call and its supplied data, including nested long-text chunks."""
    module = "favbrain/ai_engine.py"
    function = {
        "classify": "_build_classify_prompt", "structure": "structure_item_with_cli",
        "x_structure": "structure_item_with_cli", "fact_check": "fact_check_item_with_cli",
        "storyboard": "storyboard_item_with_cli", "viral_teardown": "teardown_item_with_cli",
        "skill_distill": "distill_skill",
    }[key]
    tree = definitions(module)[function]
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
    lookup, = [node.args[1] for node in calls if node.func.id == "get_ai_prompt"]
    if isinstance(lookup, ast.Name):
        selector, = _assignment_values(module, function, lookup.id)
        keys = {n.value for n in ast.walk(selector) if isinstance(n, ast.Constant)}
    else:
        keys = {ast.literal_eval(lookup)}
    if key not in keys:
        raise ValueError(f"Unexpected Prompt binding: {function}")
    variables, = [node.args[1] for node in calls if node.func.id == "render_prompt_template"]
    if isinstance(variables, ast.Name):
        variables, = _assignment_values(module, function, variables.id)
    if isinstance(variables, ast.Call) and getattr(variables.func, "id", "") == "_extract_teardown_variables":
        variables, = [n.value for n in ast.walk(definitions(module)["_extract_teardown_variables"])
                      if isinstance(n, ast.Return) and isinstance(n.value, ast.Dict)]
    if not isinstance(variables, ast.Dict):
        raise ValueError(f"Review Prompt inputs: {function}")
    return {ast.literal_eval(v) for v in variables.keys}


def prompt_catalog() -> list[dict]:
    cli, engine = "favbrain/ai_cli.py", "favbrain/ai_engine.py"
    chat, actions = "favbrain/item_chat.py", "favbrain/push_actions.py"
    web, pattern_path = "favbrain/web/app.js", "favbrain/patterns.py"
    result = []

    def add(key, features, trigger, origin, text, note=""):
        if not isinstance(text, str) or not text.strip() or "~~~~" in text:
            raise ValueError(f"Invalid Prompt: {key}")
        result.append(dict(key=key, features=features.split(), trigger=trigger, ref=origin, text=text, note=note))

    js = source(web)
    order = json.loads(re.search(r"^const PROMPT_ORDER = (\[.*?\]);", js, re.M).group(1))
    if list(CORE) != order or set(CORE) != set(ai_cli._PROMPT_META):
        raise ValueError("CLI Prompt registry does not match the editor")
    constants = {name for name in definitions(cli) if re.fullmatch("DEFAULT_.*_PROMPT", name)}
    if constants != {f"DEFAULT_{k.upper()}_PROMPT" for k in CORE}:
        raise ValueError("Missing or unregistered CLI Prompt")
    for key, (features, trigger) in CORE.items():
        info = ai_cli._PROMPT_META[key]
        name = f"DEFAULT_{key.upper()}_PROMPT"
        template = ast.literal_eval(definitions(cli)[name].value)
        used = set(re.findall(r"{{([^{}]+)}}", template))
        # These two input keys are available to overrides but absent from the defaults.
        spare = {"classify": {"canonical_folders_desc"}, "viral_teardown": {"viral_score"}}.get(key, set())
        declared = set(info["placeholders"])
        if template != info["default_content"] or used != declared - spare or not declared <= _render_keys(key):
            raise ValueError(f"CLI Prompt content or variable mismatch: {key}")
        note = "变量与示例　" + " · ".join(
            f"`{v}` {VARIABLES[v]}" + ("（自定义可用）" if v in spare else "")
            for v in info["placeholders"])
        if key == "skill_distill":
            note = ("单条网页可取插件默认，CLI distill 不取，两者可用专项模型。"
                    "批处理先走 Pattern，再用全局配置蒸馏。宿主保留占位符、材料另附。"
                    "个人覆盖优先，详见 `F-17`。　" + note)
        add("cli." + key, features + " F-10", trigger, ref(cli, name), template, note)

    add("cli.translation", "F-16", "外文精读 · 自动填入 translation_instruction",
        ref(engine, "_FOREIGN_TRANSLATION_INSTRUCTION"), ai_engine._FOREIGN_TRANSLATION_INSTRUCTION)
    add("cli.guard", "F-10 F-05 F-08 F-16 F-17", "本机 CLI 调用前按需添加的安全前缀",
        ref(cli, "ANTI_INJECTION_PREAMBLE"), ai_cli.ANTI_INJECTION_PREAMBLE)
    line, text = _call_literal(cli, "test_cli_connection", "run_ai_cli", 0)
    add("cli.test", "F-10", "测试连接", f"{cli}:{line} · test_cli_connection", text)
    for key, spec in patterns.BUILTIN_PATTERNS.items():
        entry = next(node for node in ast.walk(definitions(pattern_path)["BUILTIN_PATTERNS"])
                     if isinstance(node, ast.Call) and any(kw.arg == "name" and ast.literal_eval(kw.value) == key
                                                         for kw in node.keywords))
        note = ("此条是默认 Pattern 的登记说明，实际宿主指令按下方三条路由生成。" if key == "default"
                else "这是 Pattern 登记文本，批处理可使用。宿主按当前生效模板解析，判断、蒸馏和拆解另见对应 cli 模板。")
        add("pattern." + key, "F-17", "选择模板或 MCP 调取 · " + spec.title,
            f"{pattern_path}:{entry.lineno} · BUILTIN_PATTERNS[{key}]", spec.system_prompt, note)
    for route, label in [("standard", "普通"), ("repo", "代码仓"), ("podcast_long", "长播客")]:
        add("host." + route, "F-17", "综合分析 · " + label, ref(engine, "build_host_system_prompt"),
            ai_engine.build_host_system_prompt(patterns.BUILTIN_PATTERNS["default"], route))
    add("host.fact_check", "F-17", "宿主或 MCP 的判断任务 · Markdown 输出契约",
        ref(engine, "_build_host_fact_check_prompt"),
        ai_engine.build_host_system_prompt(patterns.BUILTIN_PATTERNS["fact_check"], "standard"),
        "下方附内置判断标准，运行时可被实际生效的 fact_check 内容替换。")
    add("host.envelope", "F-17", "复制提示词或 MCP 请求模板", ref(engine, "host_prompt_text"),
        ai_engine.host_prompt_text("{{instructions}}", "{{source}}"), "instructions 为所选指令，source 为已准备的材料。")
    host_fn = definitions(engine)["prepare_item_for_host"]
    for node in ast.walk(host_fn):
        if isinstance(node, ast.Dict):
            for key, val in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == "host_instructions":
                    text = "".join(x.value if isinstance(x, ast.Constant) else "{{" + ast.unparse(x.value) + "}}"
                                   for x in val.values)
                    add("host.return", "F-17", "准备材料时的写回指引",
                        f"{engine}:{val.lineno} · prepare_item_for_host", text,
                        "pattern_spec.name 是模板名，cli_stdin_cmd 是本次保存命令。")

    # Pure formatters only. No Storage, plugins, external executables, provider resolution or user data.
    sample = {k: "{{" + k + "}}" for k in ("title", "author", "platform", "summary", "structured_md")}
    add("chat.context", "F-05", "发送问题或复制上下文包", ref(chat, "build_item_chat_prompt"),
        item_chat.build_item_chat_prompt(sample, "{{transcript}}", "{{note}}", [{"role": "user", "content": "{{history}}"}],
                                         "{{question}}"),
        "动态合成示例。标题、作者、平台、摘要、精读分别占位，来源为空。无精读时回退逐字稿或原文。transcript 为可选逐字稿摘录。note、history、question 分别代表笔记、近期问答、问题。")
    line, text = _call_literal(chat, "get_item_chats_payload", "build_item_chat_prompt", 4)
    add("chat.copy", "F-05", "未配置 CLI 时复制包的默认问题", f"{chat}:{line} · get_item_chats_payload", text)
    chips = list(re.finditer(r'^\s*"(chat\.q\d+)":\s*(".*?"),?$', js, re.M))
    if [c[1] for c in chips] != ["chat.q1", "chat.q2", "chat.q3"] * 2:
        raise ValueError("Review quick question coverage")
    for i, chip in enumerate(chips):
        locale = "en" if i < 3 else "zh"
        line = js.count("\n", 0, chip.start(1)) + 1
        add(chip[1] + "." + locale, "F-05", "问 AI · 快捷问题", f"{web}:{line} · {chip[1]}", json.loads(chip[2]))

    for key, ctx in [("default", ""), ("context", "{{background}}")]:
        system, user = push_actions._build_safe_prompt_sandbox_messages(
            title="{{title}}", extracted_payload="{{excerpt}}", source_excerpt="{{source}}", user_context=ctx)
        add("action." + key, "F-08", "低风险 Prompt 试跑" + (" · 带背景" if ctx else ""),
            ref(actions, "_build_safe_prompt_sandbox_messages"), system + "\n\n---\n\n" + user,
            "动态合成示例。title、excerpt、source、background 分别为标题、候选片段、参考节选和可选背景。")
    for var, labels in [("struct_sys", ["podcast_long", "repo", "standard"]),
                        ("fc_sys", ["audit"]), ("dec_sys", ["breakdown"])]:
        nodes = _assignment_values(engine, "_run_pattern_pipeline", var)
        for node, label in zip(nodes, labels, strict=True):
            add("batch." + label, "F-17", "批处理综合分析 · " + label,
                f"{engine}:{node.lineno} · _run_pattern_pipeline", ast.literal_eval(node),
                "非 mock 路径。审查跨类型使用，开场拆解仅普通内容。")
    add("batch.context", "F-17", "批处理材料", ref(engine, "_build_llm_context"),
        ai_engine._build_llm_context(sample, "{{route}}", "{{source}}"),
        "动态示例，route 是内容路由，source 是最多 24,000 字符的参考材料。")
    manual = "skills/clipbrain/references/quick-prompt-cn.md"
    sample_text = source(manual)
    add("manual.quick", "F-17", "仓库附带的手动速用词，应用不会自动运行",
        f"{manual}:{sample_text.split('```text')[0].count(chr(10)) + 2} · 速用版",
        sample_text.split("```text\n", 1)[1].split("\n```", 1)[0])
    keys = {p["key"] for p in result}
    if len(keys) != len(result) or "host.return" not in keys:
        raise ValueError("Missing or duplicate Prompt key")
    return result


class _ReaderHTML(HTMLParser):
    """Inspect actual elements and ancestry. Text, comments and attribute substrings cannot supply IDs."""

    VOID = set("area base br col embed hr img input link meta param source track wbr".split())
    INERT = set("template script style title textarea noscript iframe select svg math object".split())

    def __init__(self):
        super().__init__()
        self.stack = []
        self.nodes = {}
        self.labels = defaultdict(set)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        key = values.get("id")
        ids = [v for k, v in attrs if k == "id"]
        if len(ids) > 1 or key and key in self.nodes:
            raise ValueError(f"Duplicate HTML id: {', '.join(str(v) for v in ids)}")
        if key:
            self.nodes[key] = (tag, values, tuple(self.stack))
        if self.stack:
            parent = self.stack[-1]
            for attr in ("data-i18n", "data-icon"):
                if attr in values:
                    self.labels[parent[1].get("id")].add((tag, values[attr]))
        if tag not in self.VOID:
            self.stack.append((tag, values))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def require(self, key, tag, **attrs):
        actual, values, parents = self.nodes.get(key, (None, {}, ()))
        if (actual != tag or not all(values.get(k.replace("_", "-")) == v for k, v in attrs.items())
                or not any(t == "body" for t, _ in parents)
                or any(t in self.INERT or any(a in fields for a in ("disabled", "hidden", "inert"))
                       for t, fields in (*parents, (tag, values)))):
            raise ValueError(f"Invalid or missing documentation element: {key}")
        return values, parents


def validate_doc_entries(html: str) -> None:
    page = _ReaderHTML()
    page.feed(html)
    page.close()
    _, parents = page.require("docs-btn", "button", aria_controls="product-doc-dialog", aria_haspopup="dialog")
    if (len(parents) < 2 or parents[-1][0] != "footer" or parents[-2][0] != "aside"
            or parents[-2][1].get("id") != "sidebar"
            or not {("i", "book"), ("span", "pdoc.nav")} <= page.labels["docs-btn"]):
        raise ValueError("docs-btn must be the sidebar footer book button")
    button, parents = page.require("open-product-doc-btn", "button", type="button")
    if (len(parents) < 2 or parents[-2][0] != "dialog" or parents[-2][1].get("id") != "settings-dialog"
            or "settings-doc-footer" not in parents[-1][1].get("class", "").split()
            or "settings-doc-card" not in button.get("class", "").split()
            or ("span", "pdoc.entryCta") not in page.labels["open-product-doc-btn"]):
        raise ValueError("open-product-doc-btn must be the settings footer card")
    page.require("product-doc-dialog", "dialog", aria_labelledby="product-doc-title")
    for key in ("pdoc-software", "pdoc-developer", "pdoc-content"):
        attrs = {"role": "tab", "aria_controls": "pdoc-content"} if key != "pdoc-content" else {"role": "tabpanel"}
        _, parents = page.require(key, "button" if key != "pdoc-content" else "div", **attrs)
        if not any(el.get("id") == "product-doc-dialog" for _, el in parents):
            raise ValueError(f"Outside product-doc-dialog: {key}")
        if key != "pdoc-content" and parents[-1][1].get("role") != "tablist":
            raise ValueError(f"Missing document tablist for {key}")


def validate_references(markdown: str, index: dict) -> None:
    """Use the reader's two literal patterns. Fenced examples are inert in the same renderer."""
    js = source("favbrain/web/app.js")

    def grammar(name):
        pattern, = re.findall(rf"^const {name} = /(.+)/;$", js, re.M)
        return re.compile(pattern, re.ASCII)

    source_ref = grammar("DOC_SOURCE_REF")
    section_ref = grammar("DOC_SECTION_REF")
    sections = set(index["flows"]) | {f"P-{n:02}" for n in range(1, len(index["prompts"]) + 1)}
    # Generated refs also include literal lines *inside* functions and localized labels.
    generated = {p["ref"] for p in index["prompts"]} | set(index["tools"])
    generated.update(row for flow in index["flows"].values() for row in flow)
    for line_no, text in unfenced_lines(markdown):
        for target in re.findall(r"\b[FP]-[0-9]+\b", text):
            if section_ref.fullmatch(target) and target not in sections:
                raise ValueError(f"Unknown document reference at line {line_no}: {target}")
        for label in re.findall(r"`([^`]+)`", text):
            match = source_ref.fullmatch(label)
            if not match or label in generated:
                continue
            path, line, symbol = match.groups()
            if path == "docs/" + INDEX_FILENAME and line is None:
                # A clean checkout may be generating this file for the first time.
                continue
            content = source(path)
            if path.endswith(".json"):
                json.loads(content)
            if line is not None and not (1 <= int(line) <= len(content.splitlines())):
                raise ValueError(f"Invalid source line: {label}")
            if symbol and (not path.endswith((".py", ".js")) or ref(path, symbol) != label):
                raise ValueError(f"Source definition does not match: {label}")


def _root_manuals() -> tuple[str, str]:
    return source("docs/" + DOC_FILENAME), source("docs/" + DEV_FILENAME)


def compile_index(*, documents: tuple[str, str] | None = None) -> dict:
    definitions.cache_clear()
    validate_doc_entries(source("favbrain/web/index.html"))
    manual, design = documents if documents is not None else _root_manuals()
    if (not all(re.search(r"^# .+", text) and re.search(r"20\d\d-\d\d-\d\d", text[:500])
                for text in [manual, design]) or "## D-04" not in design):
        raise ValueError("Missing title, update date or development checklist")
    features = re.findall(r"^### (F-\d+) ", manual, re.M)
    if features != list(FLOWS):
        raise ValueError("Feature map and software sections differ")
    for section in re.split(r"^### F-\d+ ", manual, flags=re.M)[1:]:
        if section.count("<summary>它是怎么工作的</summary>") != 1 or section.count("\n</details>") != 1:
            raise ValueError("Each feature needs one source disclosure")
    flows = {}
    reverse = defaultdict(list)
    for feature, names in FLOWS.items():
        rows = []
        for token in names.split():
            module, symbol = token.split(":")
            path = "favbrain/web/app.js" if module == "web" else f"favbrain/{module}.py"
            rows.append(ref(path, symbol))
            if feature not in reverse[path]:
                reverse[path].append(feature)
        flows[feature] = rows
    for key, module in builtin_connectors.BUILTIN_CONNECTOR_MODULES.items():
        path = module.replace(".", "/") + ".py"
        spec = builtin_connectors.BUILTIN_CONNECTOR_MANIFESTS[key]
        if spec["entrypoint"] != "connector.py" or not spec["read_only"]:
            raise ValueError(f"Review connector: {key}")
        flows["F-09"].append(ref(path, "handle_request") + " · " + spec["name"])
        reverse[path].append("F-09")

    candidates = {f.relative_to(ROOT).as_posix() for base in ["favbrain", "scripts"]
                  for f in (ROOT / base).rglob("*") if f.suffix in {".py", ".js"}}
    omitted = {path for path in candidates if path.endswith("/__init__.py") and path not in reverse}
    for path in omitted:
        if any(isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
               for n in ast.parse(source(path)).body):
            raise ValueError(f"Unmapped package logic: {path}")
    missing = candidates ^ (set(reverse) | set(TOOLS) | omitted)
    if missing:
        raise ValueError(f"Unmapped or missing scripts: {sorted(missing)}")
    _check_calls(set(reverse))
    tools = {ref(path, symbol): label for path, (symbol, label) in TOOLS.items()}
    index = {"version": __version__, "flows": flows, "scripts": dict(sorted(reverse.items())),
             "tools": tools, "omitted": sorted(omitted), "prompts": prompt_catalog()}
    for text in (manual, design):
        validate_references(text, index)
    return index


def verify_resources(folder: Path, *, compare: bool = True, web_dir: Path | None = None) -> None:
    if web_dir is not None:
        for name in ("index.html", "app.js", "styles.css"):
            path = web_dir / name
            if (not path.is_file() or path.is_symlink()
                    or path.read_bytes() != (ROOT / "favbrain" / "web" / name).read_bytes()):
                raise ValueError(f"Missing or stale reader asset: {name}")
    for name in DOC_FILES:
        path = folder / name
        if (not path.is_file() or path.is_symlink() or not path.stat().st_size
                or compare and path.read_bytes() != (ROOT / "docs" / name).read_bytes()):
            raise ValueError(f"Missing or stale documentation resource: {name}")


def checked_sources(*, write: bool = False) -> tuple[str, str, dict]:
    """Keep checked text in memory so demo generation cannot reopen another package or override."""
    manuals = _root_manuals()
    index = compile_index(documents=manuals)
    generated = json.dumps(index, ensure_ascii=False, indent=2) + "\n"
    path = ROOT / "docs" / INDEX_FILENAME
    if path.is_symlink():
        raise ValueError("Refusing symlinked documentation index")
    if write:
        path.write_text(generated, encoding="utf-8", newline="\n")
    if source("docs/" + INDEX_FILENAME) != generated:
        raise ValueError("Stale index. Run python scripts/build_doc_index.py --write and review changes.")
    verify_resources(ROOT / "docs", compare=False)
    return manuals[0], manuals[1], index


def check_index(*, write: bool = False) -> dict:
    return checked_sources(write=write)[2]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--resources", type=Path, help="compare packaged docs with the current checkout")
    args = parser.parse_args()
    index = check_index(write=args.write)
    if args.resources:
        verify_resources(args.resources)
    print("Verified", index["version"], {k: len(v) for k, v in index.items() if k != "version"})
    print("Excluded package markers without business functions:", ", ".join(index["omitted"]))
    print("Prompt keys:", ", ".join(p["key"] for p in index["prompts"]))
    print("Excluded: runtime input, user overrides, local plugins and private connectors.")


if __name__ == "__main__":
    main()
