// Read-only Pages transport for the shared Web UI. IO: only synthetic objects in this tab.
// Generated into docs/demo/index.html by scripts/build_demo.py. See docs/guide.md.
function memoryLibrary({items, patterns, prompts, docs, promptDefaults}) {
  let folders = [], nextId = items.length + 1, nextFolder = 1;
  let demoQueueJobs = [], nextDemoJobId = 1;
  function demoQueueSnapshot() {
    const nowIso = new Date().toISOString();
    const liveJobs = demoQueueJobs.filter(j => !j.dismissed_at);
    const running = liveJobs.filter(j => j.status === "running");
    const queued = liveJobs
      .filter(j => j.status === "queued")
      .sort((a, b) => (b.priority - a.priority) || a.queued_at.localeCompare(b.queued_at) || (a.job_id - b.job_id))
      .map((j, idx) => ({ ...j, position: idx + 1, wait_sec: 0 }));
    const failed = liveJobs
      .filter(j => j.status === "failed")
      .sort((a, b) => String(b.failed_at || "").localeCompare(String(a.failed_at || "")));
    const done = liveJobs
      .filter(j => j.status === "done")
      .sort((a, b) => String(b.finished_at || "").localeCompare(String(a.finished_at || "")))
      .slice(0, 8);
    return {
      counts: { queued: queued.length, processing: running.length, ready: items.filter(x => !x.deleted_at).length, partial: 0, failed: failed.length, total: items.filter(x => !x.deleted_at).length },
      queued_items: queued,
      processing_items: running,
      failed_items: failed,
      partial_items: [],
      summary: { running_count: running.length, queued_count: queued.length, failed_count: failed.length, done_recent_count: done.length },
      running,
      queued,
      recent_failed: failed,
      recent_done: done,
      server_time: nowIso,
    };
  }
  const demoPrefs = {};
  let aiConfig = {
    enabled: true,
    provider: "custom",
    display_name: "Demo Local CLI",
    command: "demo-cli",
    args: [],
    use_stdin: true,
    model: "demo-model",
    timeout_sec: 90,
    auto_classify: false,
    auto_structure: false,
    allow_custom_toolless: false,
    toolless_args: [],
    task_models: {},
  };
  const aiPresets = [
    {id: "claude", label: "Claude Code (claude)", binary: "claude", detected: false, detected_path: "", default_model: "", default_timeout_sec: 90, use_stdin: true},
    {id: "codex", label: "Codex CLI (codex)", binary: "codex", detected: false, detected_path: "", default_model: "", default_timeout_sec: 90, use_stdin: true},
    {id: "gemini", label: "Gemini CLI (gemini)", binary: "gemini", detected: false, detected_path: "", default_model: "", default_timeout_sec: 90, use_stdin: true},
    {id: "custom", label: "Custom Local CLI", binary: "demo-cli", detected: true, detected_path: "demo-cli", default_model: "", default_timeout_sec: 90, use_stdin: true},
  ];
  const aiPrompts = new Map(promptDefaults.map(p => [p.key, {...p}]));

  // Pre-seeded demo Push Action Inbox (1 green safe_text Prompt draft + 1 amber requires_confirm Skill precheck)
  const demoFirstItem = items[0] || {id: 1, title: "Demo Prompt Source", platform: "web", author: "Demo", url: "https://example.org/prompt"};
  const demoSecondItem = items[1] || demoFirstItem;

  // Synthetic offline SVG keyframe contact sheet & single frames (CSP img-src data:; safe, 0 external requests)
  function makeDemoSvgDataUrl(svgText) {
    return "data:image/svg+xml;base64," + btoa(unescape(encodeURIComponent(svgText)));
  }
  const demoGridSvg = makeDemoSvgDataUrl(
    `<svg xmlns="http://www.w3.org/2000/svg" width="960" height="522" viewBox="0 0 960 522">`
    + `<rect width="960" height="522" fill="#f5f1e8"/>`
    + [0, 1, 2, 3, 4, 5, 6, 7, 8].map(i => {
      const col = i % 3, row = Math.floor(i / 3);
      const x = 18 + col * 314, y = 18 + row * 168;
      const ts = ["00:08", "00:26", "00:48", "01:12", "01:36", "02:04", "02:19", "02:33", "02:51"][i];
      return `<rect x="${x}" y="${y}" width="296" height="150" rx="10" fill="#fffdf8" stroke="#d8cfc0" stroke-width="2"/>`
        + `<rect x="${x + 14}" y="${y + 14}" width="84" height="24" rx="6" fill="#2d6a4f"/>`
        + `<text x="${x + 26}" y="${y + 31}" fill="#ffffff" font-family="sans-serif" font-size="13" font-weight="600">${ts} · #${i + 1}</text>`
        + `<text x="${x + 16}" y="${y + 84}" fill="#2b2620" font-family="sans-serif" font-size="16" font-weight="600">Keyframe Preview #${i + 1}</text>`
        + `<text x="${x + 16}" y="${y + 112}" fill="#6e6559" font-family="sans-serif" font-size="12">Offline Demo Contact Sheet</text>`;
    }).join("")
    + `</svg>`
  );
  const demoInlineFrame1 = makeDemoSvgDataUrl(
    `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="220" viewBox="0 0 640 220">`
    + `<rect width="640" height="220" rx="12" fill="#fbf8f1" stroke="#d8cfc0" stroke-width="2"/>`
    + `<rect x="20" y="20" width="110" height="28" rx="6" fill="#2d6a4f"/>`
    + `<text x="34" y="39" fill="#fff" font-family="sans-serif" font-size="13" font-weight="600">00:18 · Frame #1</text>`
    + `<text x="24" y="114" fill="#2b2620" font-family="sans-serif" font-size="20" font-weight="650">Key Visual Moment Beneath Section Heading</text>`
    + `<text x="24" y="148" fill="#6e6559" font-family="sans-serif" font-size="13">Click any keyframe to inspect in full lightbox</text></svg>`
  );
  if (demoFirstItem && typeof demoFirstItem === "object") {
    demoFirstItem.keyframes_url = demoGridSvg;
    demoFirstItem.keyframes_count = 9;
    if (demoFirstItem.structured_md && !demoFirstItem.structured_md.includes("data:image/svg+xml")) {
      demoFirstItem.structured_md = String(demoFirstItem.structured_md).replace(
        /^(##\s+[^\n]+)/m,
        `$1\n\n![关键画面 00:18 · 帧 #1](${demoInlineFrame1})`
      );
    }
  }
  const nowIsoDemo = new Date().toISOString();
  const demoRadarCreators = [
    {
      creator_key: "youtube:UCdemo000000000000000001",
      platform: "youtube",
      creator_id: "UCdemo000000000000000001",
      handle_token: "@ai-systems-lab",
      nickname: "AI Systems Lab",
      profile_url: "https://www.youtube.com/channel/UCdemo000000000000000001",
      bio: "Deep technical breakdowns of local-first AI tools.",
      watch_group: "AI Engineering",
      watch_role: "benchmark",
      current_fans: 1280000,
      initial_fans: 1200000,
      delta_fans_1d: 8400,
      delta_fans_7d: 42000,
      total_likes: 9800000,
      works_count: 142,
      pinned: 0,
      active: 1,
      last_synced_at: nowIsoDemo,
      fans_synced_at: nowIsoDemo,
      updated_at: nowIsoDemo,
    },
    {
      creator_key: "douyin:dy-demo-02",
      platform: "douyin",
      creator_id: "dy-demo-02",
      handle_token: "dy_creator_02",
      nickname: "短视频叙事实验室",
      profile_url: "https://www.douyin.com/user/dy-demo-02",
      bio: "拆解高留存口播与视觉节奏。",
      watch_group: "内容创作",
      watch_role: "benchmark",
      current_fans: 450000,
      initial_fans: 430000,
      delta_fans_1d: 3200,
      delta_fans_7d: 18500,
      total_likes: 4200000,
      works_count: 96,
      pinned: 1,
      active: 0,
      last_synced_at: nowIsoDemo,
      fans_synced_at: nowIsoDemo,
      updated_at: nowIsoDemo,
    },
    {
      creator_key: "bilibili:bili-demo-03",
      platform: "bilibili",
      creator_id: "bili-demo-03",
      handle_token: "bili_03",
      nickname: "开源硬核工坊",
      profile_url: "https://space.bilibili.com/10003",
      bio: "本地部署、效率工程与工具评测。",
      watch_group: "AI Engineering",
      watch_role: "benchmark",
      current_fans: 185000,
      initial_fans: 180000,
      delta_fans_1d: 950,
      delta_fans_7d: 5100,
      total_likes: 1650000,
      works_count: 68,
      pinned: 0,
      active: 1,
      last_synced_at: nowIsoDemo,
      fans_synced_at: nowIsoDemo,
      updated_at: nowIsoDemo,
    },
    {
      creator_key: "wechat:mp-demo-04",
      platform: "wechat",
      creator_id: "mp-demo-04",
      handle_token: "mp_notes",
      nickname: "深度研读笔记",
      profile_url: "https://example.org/wechat-demo",
      bio: "公众号长文观测示例（0 粉置顶自动沉底验证）。",
      watch_group: "长文观察",
      watch_role: "benchmark",
      current_fans: 0,
      initial_fans: 0,
      delta_fans_1d: null,
      delta_fans_7d: null,
      total_likes: 0,
      works_count: 24,
      pinned: 1,
      active: 0,
      last_synced_at: nowIsoDemo,
      fans_synced_at: "",
      updated_at: nowIsoDemo,
    },
  ];
  function demoLocalDateParts(dayOffset, hour = 10, minute = 30) {
    const base = new Date();
    const dt = new Date(base.getFullYear(), base.getMonth(), base.getDate() + dayOffset, hour, minute, 0);
    const pad = n => String(n).padStart(2, "0");
    return {
      dateStr: `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}`,
      ts: Math.floor(dt.getTime() / 1000),
    };
  }
  function demoLocalDayBounds(dayOffset) {
    const base = new Date();
    const start = new Date(base.getFullYear(), base.getMonth(), base.getDate() + dayOffset, 0, 0, 0);
    const end = new Date(base.getFullYear(), base.getMonth(), base.getDate() + dayOffset + 1, 0, 0, 0);
    return [Math.floor(start.getTime() / 1000), Math.floor(end.getTime() / 1000)];
  }
  function demoResolveRadarWindow(rawDays) {
    const raw = String(rawDays || "").trim().toLowerCase();
    if (!raw || raw === "all") return { range: "all", startTs: null, endTs: null };
    if (raw === "today" || raw === "1" || raw === "1d" || raw === "0d") {
      const [s, e] = demoLocalDayBounds(0);
      return { range: "today", startTs: s, endTs: e };
    }
    if (raw === "yesterday" || raw === "t-1") {
      const [s, e] = demoLocalDayBounds(-1);
      return { range: "yesterday", startTs: s, endTs: e };
    }
    if (raw === "day_before_yesterday" || raw === "2d_ago" || raw === "before_yesterday" || raw === "day-before-yesterday" || raw === "t-2") {
      const [s, e] = demoLocalDayBounds(-2);
      return { range: "day_before_yesterday", startTs: s, endTs: e };
    }
    const numStr = raw.endsWith("d") ? raw.slice(0, -1) : raw;
    const n = Number(numStr);
    if (Number.isInteger(n) && n > 0) {
      return { range: `${n}d`, startTs: Math.floor(Date.now() / 1000) - n * 86400, endTs: null };
    }
    return { range: "all", startTs: null, endTs: null };
  }
  const demoToday = demoLocalDateParts(0, 9, 30);
  const demoYesterday = demoLocalDateParts(-1, 15, 20);
  const demoDby = demoLocalDateParts(-2, 18, 10);
  const demoRadarVideos = [
    {
      video_key: "douyin:dy-v-101",
      creator_key: "douyin:dy-demo-02",
      platform: "douyin",
      video_id: "dy-v-101",
      author_nickname: "短视频叙事实验室",
      title: "3 秒定生死：高留存知识口播的 4 种反常识开场模板",
      desc: "用真实完播曲线对比常规开场与冲突开场，附逐句脚本结构。",
      url: "https://www.douyin.com/video/7400000000000000101",
      published_at: demoToday.dateStr,
      published_ts: demoToday.ts,
      duration_sec: 192,
      media_type: "video",
      cover_url: "",
      likes: 68200,
      collects: 34500,
      comments: 2940,
      shares: 8120,
      views: 920000,
      weighted_score: 184690,
      creator_median_score: 41000,
      score_ratio: 4.5,
      score_per_fan: 0.41,
      is_viral: 1,
      is_top: 1,
      viral_tier: "super",
      content_type: "tutorial",
      hook_formula: "counter-intuitive",
      production_format: "talking-head",
      structured_md: "## 核心框架\n\n1. 前 3 秒用反常识结论替代铺垫。\n2. 用真实完播曲线佐证差异。",
      viral_md: "## 爆款胜负点\n\n- **冲突钩子**：直接点破常规开场流失原因。\n- **可复用结构**：结论 → 对比证据 → 模板清单。",
      raw_transcript_md: "[00:00] 很多人前 3 秒流失，不是选题不好，而是开场铺垫太长。",
      has_structured: true,
      has_viral_md: true,
      has_raw_transcript: true,
      deconstruction_count: 1,
      in_favorites: 0,
      fetched_at: nowIsoDemo,
      updated_at: nowIsoDemo,
    },
    {
      video_key: "youtube:yt-v-201",
      creator_key: "youtube:UCdemo000000000000000001",
      platform: "youtube",
      video_id: "yt-v-201",
      author_nickname: "AI Systems Lab",
      title: "Local-First Knowledge Bases in 2026: SQLite FTS5 vs Vector Stores",
      desc: "Benchmarking retrieval latency, offline portability, and MCP integration.",
      url: "https://www.youtube.com/watch?v=demoRadar201",
      published_at: demoYesterday.dateStr,
      published_ts: demoYesterday.ts,
      duration_sec: 1420,
      media_type: "video",
      cover_url: "",
      likes: 28400,
      collects: 9100,
      comments: 1420,
      shares: 3200,
      views: 410000,
      weighted_score: 63590,
      creator_median_score: 21000,
      score_ratio: 3.03,
      score_per_fan: 0.05,
      is_viral: 1,
      is_top: 1,
      viral_tier: "viral",
      content_type: "deep-dive",
      hook_formula: "benchmark",
      production_format: "screen-walkthrough",
      in_favorites: 0,
      fetched_at: nowIsoDemo,
      updated_at: nowIsoDemo,
    },
    {
      video_key: "bilibili:bili-v-301",
      creator_key: "bilibili:bili-demo-03",
      platform: "bilibili",
      video_id: "bili-v-301",
      author_nickname: "开源硬核工坊",
      title: "零 API 费搭建离线音视频转写与知识蒸馏流水线",
      desc: "字幕优先 + 本地 Whisper + 结构化精读完整实测。",
      url: "https://www.bilibili.com/video/BV1DemoRadar01",
      published_at: demoDby.dateStr,
      published_ts: demoDby.ts,
      duration_sec: 840,
      media_type: "video",
      cover_url: "",
      likes: 15200,
      collects: 11800,
      comments: 860,
      shares: 1940,
      views: 195000,
      weighted_score: 52240,
      creator_median_score: 18500,
      score_ratio: 2.82,
      score_per_fan: 0.28,
      is_viral: 1,
      is_top: 0,
      viral_tier: "viral",
      content_type: "workflow",
      hook_formula: "zero-cost",
      production_format: "demo",
      in_favorites: 0,
      fetched_at: nowIsoDemo,
      updated_at: nowIsoDemo,
    },
  ];
  const demoRadarDecons = [
    {
      decon_id: "demo_vd_1",
      platform: "douyin",
      tier: "super",
      author: "短视频叙事实验室",
      title: "3 秒定生死：高留存知识口播的 4 种反常识开场模板",
      video_key: "douyin:dy-v-101",
      source_url: "https://www.douyin.com/video/7400000000000000101",
      published_at: nowIsoDemo,
      likes: 68200,
      collects: 34500,
      comments: 2940,
      shares: 8120,
      hook_formula: "反常识冲突 + 真实曲线对比",
      structure_skeleton: "反常识钩子 -> 曲线对比 -> 4 模板清单 -> 行动呼吁",
      structured_md: "## 结构化拆解要点\n\n- 开场 3 秒直接给结论\n- 第 15 秒切入完播率对比图",
      viral_breakdown_md: "## 为什么爆\n\n把抽象的「前 3 秒法则」具象为 4 套可抄模板，收藏率高达 50%。",
      raw_transcript_md: "[00:00] 很多人前 3 秒流失，不是选题不好，而是开场铺垫太长。",
      starred: 1,
      linked_item_id: null,
      updated_at: nowIsoDemo,
    },
  ];
  const demoRadarRuns = [
    {
      id: 1,
      platform: "all",
      trigger: "demo_seed",
      status: "ok",
      creators_checked: demoRadarCreators.length,
      videos_added: demoRadarVideos.length,
      videos_updated: 0,
      message: "Demo radar data initialized",
      started_at: nowIsoDemo,
      finished_at: nowIsoDemo,
    },
  ];

  const demoActions = [
    {
      id: 1,
      item_id: demoFirstItem.id,
      kind: "prompt",
      risk_level: "safe_text",
      status: "ready",
      title: "年终总结与复盘万能提示词模板（自动试跑就绪）",
      probe_score: 8.6,
      probe_signals: ["显式复制发送指令", "角色扮演/专家设定", "含可复用变量占位符", "高频实操场景(总结/复盘/写作)"],
      extracted_payload: "你是一位资深职业复盘顾问。请根据我的角色 {{你的角色}} 与今年核心成果 {{今年核心项目}}，输出：1) 3 条量化亮点；2) 2 个底层短板与改进动作；3) 明年 Q1 三件高杠杆目标。",
      safety_precheck: {
        verdict: "safe",
        risk_level: "safe_text",
        summary: "通过零 Token 静态安全预检：未检出命令执行、敏感路径/凭据或提示词注入特征，允许在无工具纯文本沙箱试跑。",
        categories: {shell_exec: [], sensitive_paths_creds: [], prompt_injection: []},
        findings: [],
        external_urls: [],
      },
      run_output_md: "## 试跑初稿预览\n\n### 1. 今年 3 条量化亮点\n- 将碎片收藏沉淀为三层知识披露看板，检索定位耗时从分钟级降至秒级。\n- 打通本地零 Key Host-First 工作流，沉淀可复用 `SKILL.md`。\n\n### 2. 关键改进动作\n- 为高频复盘建立固定节奏，每周五 15 分钟清理行动收件箱。\n\n### 3. 明年 Q1 高杠杆目标\n- 持续输出高质量实操案例与开源工具。",
      run_model: "host_ready",
      user_context: "",
      error_message: "",
      source_hash: "demo-safe-prompt-v1",
      notified_at: "",
      created_at: "2026-03-08T12:00:00+00:00",
      updated_at: "2026-03-08T12:00:00+00:00",
      item_title: demoFirstItem.title,
      item_platform: demoFirstItem.platform,
      item_author: demoFirstItem.author || "",
      item_url: demoFirstItem.url || "",
    },
    {
      id: 2,
      item_id: demoSecondItem.id,
      kind: "skill",
      risk_level: "requires_confirm",
      status: "needs_confirm",
      title: "开源 Agent Skill 安装与 MCP 配置脚本（需人工确认）",
      probe_score: 7.4,
      probe_signals: ["SKILL.md 规范/技能包", "Agent Skill / MCP 安装配置", "CLI 安装/克隆命令"],
      extracted_payload: "```bash\nnpx skills add example/local-knowledge-skill\ngit clone https://github.com/example/local-knowledge-skill\n```",
      safety_precheck: {
        verdict: "requires_confirm",
        risk_level: "requires_confirm",
        summary: "Skill/脚本类内容强制需人工确认（严禁自动执行），并检出 2 项高风险信号（命令 2 · 敏感凭据 0 · 注入 0）。",
        categories: {
          shell_exec: [
            {rule: "package install (pip/npm/npx/brew/uv)", match: "npx skills add"},
            {rule: "git clone", match: "git clone https://github.com/example/local-knowledge-skill"},
          ],
          sensitive_paths_creds: [],
          prompt_injection: [],
        },
        findings: [
          {category: "shell_exec", severity: "high", rule: "package install (pip/npm/npx/brew/uv)", match: "npx skills add"},
          {category: "shell_exec", severity: "high", rule: "git clone", match: "git clone https://github.com/example/local-knowledge-skill"},
        ],
        external_urls: ["https://github.com/example/local-knowledge-skill"],
      },
      run_output_md: "",
      run_model: "",
      user_context: "",
      error_message: "",
      source_hash: "demo-confirm-skill-v1",
      notified_at: "",
      created_at: "2026-03-08T11:30:00+00:00",
      updated_at: "2026-03-08T11:30:00+00:00",
      item_title: demoSecondItem.title,
      item_platform: demoSecondItem.platform,
      item_author: demoSecondItem.author || "",
      item_url: demoSecondItem.url || "",
    },
  ];
  function demoActionCounts() {
    const ready_prompts = demoActions.filter(a => a.kind === "prompt" && a.status === "ready").length;
    const needs_confirm_count = demoActions.filter(a => a.status === "needs_confirm").length;
    const detected_count = demoActions.filter(a => a.status === "detected").length;
    const approved_count = demoActions.filter(a => a.status === "approved").length;
    const dismissed_count = demoActions.filter(a => a.status === "dismissed").length;
    return {
      ready_prompts,
      needs_confirm_count,
      detected_count,
      approved_count,
      dismissed_count,
      failed_count: 0,
      total_active: demoActions.filter(a => !["approved", "dismissed"].includes(a.status)).length,
      total_pending: ready_prompts + needs_confirm_count + detected_count,
    };
  }

  // Pre-seeded demo Personal Notes AI Chat sessions (in-memory only)
  let nextChatSessionId = 3;
  let nextChatMessageId = 5;
  const demoChatSessions = [
    {
      id: 1,
      item_id: demoFirstItem.id,
      title: "结合本条提炼 3 个可执行动作",
      model: "Demo Local CLI:demo-model",
      created_at: "2026-03-08T12:10:00+00:00",
      updated_at: "2026-03-08T12:12:00+00:00",
    },
    {
      id: 2,
      item_id: demoSecondItem.id,
      title: "对照我的笔记补漏",
      model: "Demo Local CLI:demo-model",
      created_at: "2026-03-08T11:40:00+00:00",
      updated_at: "2026-03-08T11:42:00+00:00",
    },
  ];
  const demoChatMessages = [
    {
      id: 1,
      session_id: 1,
      item_id: demoFirstItem.id,
      role: "user",
      content: "结合本条给我 3 个可执行动作",
      model: "",
      elapsed_ms: 0,
      status: "ok",
      created_at: "2026-03-08T12:10:00+00:00",
    },
    {
      id: 2,
      session_id: 1,
      item_id: demoFirstItem.id,
      role: "assistant",
      content: "结合本条内容与你的笔记，建议直接落地这 3 步：\n\n1. **锁定单一输入入口**：把高频收藏统一收口到本地库，避免多处散落。\n2. **先结构化再行动**：用 30 秒看清核心结论，再决定是否拆解或转写。\n3. **沉淀成个人笔记与模板**：点击下方「沉淀进笔记」即可直接并入本条个人笔记。",
      model: "Demo Local CLI:demo-model",
      elapsed_ms: 420,
      status: "ok",
      created_at: "2026-03-08T12:12:00+00:00",
    },
    {
      id: 3,
      session_id: 2,
      item_id: demoSecondItem.id,
      role: "user",
      content: "对照我的笔记挑刺/补漏",
      model: "",
      elapsed_ms: 0,
      status: "ok",
      created_at: "2026-03-08T11:40:00+00:00",
    },
    {
      id: 4,
      session_id: 2,
      item_id: demoSecondItem.id,
      role: "assistant",
      content: "- **亮点**：你已抓住核心工作流。\n- **待补漏**：建议补充一条最小验收标准（如耗时/转化指标），方便后续复盘对照。",
      model: "Demo Local CLI:demo-model",
      elapsed_ms: 360,
      status: "ok",
      created_at: "2026-03-08T11:42:00+00:00",
    },
  ];
  function demoCliStatus() {
    const label = (aiConfig.display_name || aiConfig.provider || "custom") + (aiConfig.model ? `:${aiConfig.model}` : "");
    return {
      cli_configured: !!aiConfig.enabled,
      enabled: !!aiConfig.enabled,
      provider: aiConfig.provider || "custom",
      display_name: aiConfig.display_name || "Demo Local CLI",
      model: aiConfig.model || "",
      model_label: label,
    };
  }
  function demoSessionView(s) {
    const msgs = demoChatMessages.filter(m => m.session_id === s.id);
    const last = msgs[msgs.length - 1];
    const x = s.item_id ? items.find(r => r.id === s.item_id) : null;
    const rv = (!x && s.radar_video_key) ? demoRadarVideos.find(r => r.video_key === s.radar_video_key) : null;
    return {
      id: s.id,
      session_id: s.id,
      item_id: s.item_id || null,
      radar_video_key: s.radar_video_key || "",
      target_kind: (!s.item_id && s.radar_video_key) ? "radar" : "item",
      title: s.title,
      session_title: s.title,
      model: s.model || "",
      message_count: msgs.length,
      last_message_preview: last ? String(last.content || "").replace(/\s+/g, " ").slice(0, 140) : "",
      created_at: s.created_at,
      updated_at: s.updated_at,
      item_title: x?.title || rv?.title || "",
      platform: x?.platform || rv?.platform || "web",
      author: x?.author || rv?.author_nickname || "",
    };
  }

  function demoItemActions(itemId) {
    return demoActions.filter(a => a.item_id === +itemId && a.status !== "dismissed");
  }
  function demoActionBadgeForItem(itemId) {
    const active = demoActions.filter(a => a.item_id === +itemId && !["approved", "dismissed"].includes(a.status));
    if (!active.length) return null;
    const order = {ready: 1, needs_confirm: 2, detected: 3, running: 4, failed: 5};
    active.sort((a, b) => (order[a.status] || 9) - (order[b.status] || 9));
    const top = active[0];
    return {action_id: top.id, kind: top.kind, risk_level: top.risk_level, status: top.status, count: active.length};
  }

  function hasTeardown(x) {
    return x.deconstruct_status === "done" && !!x.deconstruct_md;
  }

  function summary(x, queryText = "") {
    const folder = folders.find(f => f.id === x.folder_id);
    const out = {
      ...x,
      action_badge: demoActionBadgeForItem(x.id),
      folder_slug: folder?.slug || "",
      folder_name: folder?.name || "",
      folder_icon: folder?.icon || "",
      folder_locked: x.folder_locked ? 1 : 0,
      has_skill: !!x.skill,
      skill_name: x.skill?.name,
      has_source: !!x.raw_text,
      has_structured: !!x.structured_md,
      has_storyboard: !!x.storyboard_md,
      has_fact_check: !!x.fact_check_md,
      has_judgment: !!x.judgment || !!x.fact_check_md,
      has_deconstruct: !!x.deconstruct_md,
      has_teardown: hasTeardown(x),
      likes: +x.likes || 0,
      collects: +x.collects || 0,
      shares: +x.shares || 0,
      comments: +x.comments || 0,
      views: +x.views || 0,
      duration_sec: +x.duration_sec || 0,
      is_favorite: x.deleted_at ? 0 : (x.is_favorite === 0 ? 0 : 1),
      storyboard_md: x.storyboard_md || "",
      judgment: x.judgment || null,
      structure_model: x.structure_model || "",
      structure_at: x.structure_at || "",
      storyboard_model: x.storyboard_model || "",
      storyboard_at: x.storyboard_at || "",
      classify_reason: x.classify_reason || "",
      classify_confidence: x.classify_confidence ?? null,
      classified_at: x.classified_at || "",
      teardown_model: x.teardown_model || "",
      teardown_at: x.teardown_at || "",
      teardown_history: x.teardown_history || [],
      note_preview: x.personal_note || "",
    };
    const needle = String(queryText || "").trim().toLowerCase();
    if (needle) {
      for (const [field, content] of [["raw_text", x.raw_text], ["personal_note", x.personal_note], ["summary", x.summary], ["title", x.title]]) {
        const hit = String(content || "").split(/\r?\n/).find(line => line.toLowerCase().includes(needle));
        if (hit) {
          out.match_quote = hit.replace(/^\s*(?:[-*+>]+|#{1,6})\s*/, "").trim().slice(0, 220);
          out.match_field = field;
          break;
        }
      }
    }
    return out;
  }

  function estimateTokens(val) {
    const txt = typeof val === "string" ? val : JSON.stringify(val || "");
    if (!txt) return 0;
    let nonAscii = 0;
    for (let i = 0; i < txt.length; i++) if (txt.charCodeAt(i) > 127) nonAscii++;
    return Math.max(1, Math.ceil(nonAscii * 1.1 + (txt.length - nonAscii) / 4));
  }
  function demoJudgment(x) {
    if (x.judgment?.verdict_level === "high_risk" || /暗广|软广|高风险|promotional|sponsored/i.test(x.fact_check_md || "")) {
      return {verdict: "ad_suspect", label: "疑似暗广 / 需警惕", note: "核查提示含推广或边界风险"};
    }
    if (x.judgment || x.fact_check_md) {
      return {verdict: "verified", label: "已鉴真", note: x.judgment?.confidence_summary || "已完成事实与逻辑核查"};
    }
    return {verdict: "unverified", label: "待鉴真", note: "尚未执行事实核查"};
  }
  function demoAssets(x) {
    const out = [];
    if (x.transcript_md) out.push("transcript");
    if (x.structured_md) out.push("structured");
    if (hasTeardown(x)) out.push("teardown");
    if (x.storyboard_md) out.push("storyboard");
    if (x.personal_note) out.push("note");
    if (x.skill) out.push("skill");
    return out;
  }
  function demoOutline(text) {
    const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
    if (!lines.length || !lines.some(l => l.trim())) return [];
    const heads = [];
    lines.forEach((ln, idx) => {
      const m = /^#{1,4}\s+(.+)$/.exec(ln.trim());
      if (m) heads.push({title: m[1].trim().slice(0, 60), line_start: idx + 1});
    });
    if (heads.length) {
      return heads.slice(0, 16).map((h, i) => ({
        title: h.title,
        line_start: h.line_start,
        line_end: i + 1 < heads.length ? Math.max(h.line_start, heads[i + 1].line_start - 1) : lines.length,
        timestamp: "",
      }));
    }
    return [{title: lines.find(l => l.trim())?.slice(0, 50) || "Section 1", line_start: 1, line_end: lines.length, timestamp: ""}];
  }

  function dispatch(route, method, body) {
    const [path, query] = route.split("?");
    const q = Object.fromEntries(new URLSearchParams(query));
    const live = items.filter(x => !x.deleted_at);
    if (path === "/api/workspace" || path === "/api/bootstrap") {
      return { base_path: "", auto_sync_enabled: false, preferences: { ...demoPrefs } };
    }
    if (path === "/api/radar/overview") {
      const activeCreators = demoRadarCreators.filter(c => c.active);
      const inactiveCreators = demoRadarCreators.filter(c => !c.active);
      const platformsMap = {};
      const platCreators = {};
      const platTotalCreators = {};
      const platInactiveCreators = {};
      const platVideos = {};
      for (const c of demoRadarCreators) {
        platTotalCreators[c.platform] = (platTotalCreators[c.platform] || 0) + 1;
        platformsMap[c.platform] = platformsMap[c.platform] || {creators: 0, inactive_creators: 0, videos: 0, viral: 0};
        if (c.active) {
          platCreators[c.platform] = (platCreators[c.platform] || 0) + 1;
          platformsMap[c.platform].creators++;
        } else {
          platInactiveCreators[c.platform] = (platInactiveCreators[c.platform] || 0) + 1;
          platformsMap[c.platform].inactive_creators++;
        }
      }
      for (const v of demoRadarVideos) {
        platVideos[v.platform] = (platVideos[v.platform] || 0) + 1;
        platformsMap[v.platform] = platformsMap[v.platform] || {creators: 0, inactive_creators: 0, videos: 0, viral: 0};
        platformsMap[v.platform].videos++;
        if (v.is_viral) platformsMap[v.platform].viral++;
      }
      const [todayStartTs, todayEndTs] = demoLocalDayBounds(0);
      return {
        active_creators: activeCreators.length,
        inactive_creators: inactiveCreators.length,
        total_creators: demoRadarCreators.length,
        pinned_creators: activeCreators.filter(c => c.pinned).length,
        pinned_inactive_creators: inactiveCreators.filter(c => c.pinned).length,
        total_videos: demoRadarVideos.length,
        viral_videos: demoRadarVideos.filter(v => v.is_viral).length,
        today_videos: demoRadarVideos.filter(v => v.published_ts >= todayStartTs && v.published_ts < todayEndTs).length,
        deconstructions_count: demoRadarDecons.length,
        references_count: 0,
        platforms: platformsMap,
        platform_video_counts: platVideos,
        platform_creator_counts: platCreators,
        platform_total_creator_counts: platTotalCreators,
        platform_inactive_creator_counts: platInactiveCreators,
        watch_groups: [],
        last_synced_at: demoRadarRuns[0]?.finished_at || nowIsoDemo,
        recent_runs: demoRadarRuns.slice(0, 5),
      };
    }
    if (path === "/api/radar/creators" && method === "GET") {
      const plat = (q.platform || "").toLowerCase();
      const normPlat = plat === "wechat_mp" ? "wechat" : plat;
      const statusMode = (q.status || (q.active_only === "0" ? "all" : "active")).toLowerCase();
      const searchAllStatus = ["1", "true", "yes"].includes(String(q.search_all_status || "").toLowerCase());
      const pinnedOnly = ["1", "true", "yes"].includes(String(q.pinned_only || "").toLowerCase());
      const needle = (q.q || "").trim().toLowerCase();
      const effectiveStatus = (searchAllStatus && needle && statusMode === "active") ? "all" : statusMode;
      const sortBy = (q.sort || "fans").toLowerCase();
      const enriched = demoRadarCreators.filter(c => {
        if (effectiveStatus === "active" && !c.active) return false;
        if (effectiveStatus === "inactive" && c.active) return false;
        return true;
      }).map(c => {
        const works = demoRadarVideos.filter(v => v.creator_key === c.creator_key);
        return {
          ...c,
          viral_count: works.filter(v => v.is_viral).length,
          synced_works_count: works.length,
          latest_work_at: works.map(v => v.published_at).sort().slice(-1)[0] || "",
        };
      }).filter(c => {
        if (normPlat && normPlat !== "all" && c.platform !== normPlat) return false;
        if (pinnedOnly && !c.pinned) return false;
        if (needle && !`${c.nickname} ${c.bio} ${c.watch_group} ${c.handle_token || ""} ${c.creator_key || ""}`.toLowerCase().includes(needle)) return false;
        return true;
      });
      enriched.sort((a, b) => {
        if (sortBy === "delta_1d") {
          const an = a.delta_fans_1d == null ? 1 : 0, bn = b.delta_fans_1d == null ? 1 : 0;
          if (an !== bn) return an - bn;
          return ((b.delta_fans_1d ?? -1e9) - (a.delta_fans_1d ?? -1e9)) || (b.current_fans - a.current_fans);
        }
        if (sortBy === "viral") return (b.viral_count - a.viral_count) || (b.current_fans - a.current_fans);
        if (sortBy === "latest") return b.latest_work_at.localeCompare(a.latest_work_at) || (b.current_fans - a.current_fans);
        const az = a.current_fans > 0 ? 0 : 1, bz = b.current_fans > 0 ? 0 : 1;
        if (az !== bz) return az - bz;
        return (b.current_fans - a.current_fans) || (b.works_count - a.works_count) || a.nickname.localeCompare(b.nickname);
      });
      const lim = Math.min(500, Math.max(1, +(q.limit || 100)));
      const off = Math.max(0, +(q.offset || 0));
      const slice = enriched.slice(off, off + lim);
      return {creators: slice, total: enriched.length, count: slice.length, limit: lim, offset: off, has_more: off + slice.length < enriched.length, sort: sortBy, status: statusMode, effective_status: effectiveStatus, inactive_included: effectiveStatus !== statusMode};
    }
    if (path === "/api/radar/creators" && method === "POST") {
      const plat = String(body?.platform || "youtube").toLowerCase();
      const nick = String(body?.nickname || "").trim();
      if (!nick) throw Error("Creator nickname is required");
      const ck = `${plat}:demo-${Date.now()}`;
      const rec = {
        creator_key: ck, platform: plat, creator_id: "", handle_token: "", nickname: nick,
        profile_url: String(body?.profile_url || ""), bio: String(body?.bio || ""), avatar_url: "",
        watch_group: "默认观测", watch_role: "benchmark",
        current_fans: Math.max(0, +(body?.current_fans || 0)), initial_fans: Math.max(0, +(body?.current_fans || 0)),
        delta_fans_1d: null, delta_fans_7d: null, total_likes: 0, works_count: 0,
        pinned: 0, active: 1, last_synced_at: new Date().toISOString(), fans_synced_at: "", updated_at: new Date().toISOString(),
      };
      demoRadarCreators.push(rec);
      return {creator: rec, created: true};
    }
    if (path === "/api/search" && method === "GET") {
      const needle = String(q.q || "").trim().toLowerCase();
      const plat = String(q.platform || "").toLowerCase();
      const normPlat = plat === "wechat_mp" ? "wechat" : plat;
      const lim = Math.min(200, Math.max(1, +(q.limit || 30)));
      const cLim = Math.min(50, Math.max(1, +(q.creator_limit || 12)));
      const rLim = Math.min(50, Math.max(1, +(q.radar_limit || 12)));
      const matchedItems = live.filter(x => {
        if (normPlat && normPlat !== "all" && platformKey(x.platform) !== normPlat && x.platform !== normPlat) return false;
        if (!needle) return true;
        return `${x.title || ""} ${x.author || ""} ${x.summary || ""} ${x.personal_note || ""} ${x.raw_text || ""} ${x.transcript_md || ""}`.toLowerCase().includes(needle);
      }).map(x => summary(x, needle));
      const matchedCreators = needle ? demoRadarCreators.filter(c => {
        if (normPlat && normPlat !== "all" && c.platform !== normPlat) return false;
        return `${c.nickname || ""} ${c.bio || ""} ${c.watch_group || ""} ${c.handle_token || ""}`.toLowerCase().includes(needle);
      }).map(c => ({
        ...c,
        author: c.nickname,
        source: live.some(it => String(it.author || "").toLowerCase() === String(c.nickname || "").toLowerCase()) ? "both" : "radar",
        follower_count: c.current_fans > 0 ? c.current_fans : null,
      })) : [];
      const matchedVideos = needle ? demoRadarVideos.filter(v => {
        if (normPlat && normPlat !== "all" && v.platform !== normPlat) return false;
        return `${v.title || ""} ${v.desc || ""} ${v.author_nickname || ""} ${v.hook_formula || ""}`.toLowerCase().includes(needle);
      }) : [];
      return {
        query: String(q.q || "").trim(),
        normalized_query: needle,
        creators: matchedCreators.slice(0, cLim),
        creators_total: matchedCreators.length,
        radar_videos: matchedVideos.slice(0, rLim),
        radar_videos_total: matchedVideos.length,
        items: matchedItems.slice(0, lim),
        items_total: matchedItems.length,
        skills: [],
        counts: {creators: matchedCreators.length, radar_videos: matchedVideos.length, items: matchedItems.length, skills: 0},
      };
    }
    if (path === "/api/product-doc" && method === "GET") return docs;
    const demoRadarCreatorDetail = path.match(/^\/api\/radar\/creators\/([^/]+)$/);
    if (demoRadarCreatorDetail && method === "GET") {
      const ck = decodeURIComponent(demoRadarCreatorDetail[1]);
      const rec = demoRadarCreators.find(c => c.creator_key === ck);
      if (!rec) throw Error("Radar creator not found");
      const vids = demoRadarVideos.filter(v => v.creator_key === ck);
      const ratios = vids.map(v => Number(v.score_ratio || 0)).filter(n => n > 0);
      const maxR = ratios.length ? Math.round(Math.max(...ratios) * 100) / 100 : null;
      const avgR = ratios.length ? Math.round((ratios.reduce((a, b) => a + b, 0) / ratios.length) * 100) / 100 : null;
      const fans = Number(rec.current_fans || 0);
      const follows = Number(rec.follows_count || 0);
      const likes = Number(rec.total_likes || 0);
      return {
        creator: {
          ...rec,
          author: rec.nickname,
          has_radar_profile: true,
          follower_count: fans > 0 ? fans : null,
          following_count: follows > 0 ? follows : null,
          total_favorited: (likes > 0 && ["douyin", "bilibili", "xiaohongshu"].includes(rec.platform)) ? likes : null,
          likes_label_kind: rec.platform === "xiaohongshu" ? "likes_collects" : "likes",
          work_count: Math.max(Number(rec.works_count || 0), vids.length),
          synced_works_count: vids.length,
          viral_count: vids.filter(v => v.is_viral).length,
          viral_multiplier: maxR,
          max_score_ratio: maxR,
          avg_score_ratio: avgR,
        },
      };
    }
    const demoRadarCreatorPatch = path.match(/^\/api\/radar\/creators\/([^/]+)$/);
    if (demoRadarCreatorPatch && method === "PATCH") {
      const ck = decodeURIComponent(demoRadarCreatorPatch[1]);
      const rec = demoRadarCreators.find(c => c.creator_key === ck);
      if (!rec) throw Error("Radar creator not found");
      if ("pinned" in body) rec.pinned = body.pinned ? 1 : 0;
      if ("active" in body) rec.active = body.active ? 1 : 0;
      if ("watch_group" in body) rec.watch_group = String(body.watch_group || "默认观测");
      rec.updated_at = new Date().toISOString();
      return {creator: {...rec}};
    }
    const demoFindFavForRadar = v => {
      if (!v) return null;
      if (v.favorite_item_id) {
        const byId = items.find(it => !it.deleted_at && it.is_favorite !== 0 && it.id === Number(v.favorite_item_id));
        if (byId) return byId;
      }
      const normUrl = String(v.url || "").trim().replace(/\/+$/, "");
      if (normUrl) {
        const byUrl = items.find(it => !it.deleted_at && it.is_favorite !== 0 && String(it.url || "").trim().replace(/\/+$/, "") === normUrl);
        if (byUrl) return byUrl;
      }
      const vid = String(v.video_id || "").trim();
      if (vid && vid.length >= 6) {
        return items.find(it => !it.deleted_at && it.is_favorite !== 0 && String(it.url || "").includes(vid)) || null;
      }
      return null;
    };
    const demoHydrateRadarVideo = (v, creatorMap) => {
      const c = creatorMap.get(v.creator_key);
      const fav = demoFindFavForRadar(v);
      const decons = demoRadarDecons.filter(d => d.video_key === v.video_key);
      const hasS = Boolean(v.structured_md || fav?.structured_md || decons.some(d => d.structured_md));
      const hasV = Boolean(v.viral_md || fav?.deconstruct_md || decons.some(d => d.viral_breakdown_md));
      const hasT = Boolean(v.raw_transcript_md || fav?.transcript_md || fav?.raw_text || decons.some(d => d.raw_transcript_md));
      return {
        ...v,
        current_fans: c ? c.current_fans : 0,
        author_nickname: v.author_nickname || c?.nickname || "",
        favorite_item_id: fav ? fav.id : (v.favorite_item_id || null),
        in_favorites: fav ? 1 : (v.in_favorites ? 1 : 0),
        has_structured: hasS,
        has_viral_md: hasV,
        has_raw_transcript: hasT,
        has_keyframes: Boolean(fav?.keyframes_url),
        deconstruction_count: Math.max(Number(v.deconstruction_count || 0), decons.length),
        has_any_body: Boolean(hasS || hasV || hasT || decons.length > 0),
        cover_proxy_url: "",
      };
    };
    if (path === "/api/radar/videos" && method === "GET") {
      const plat = (q.platform || "").toLowerCase();
      const normPlat = plat === "wechat_mp" ? "wechat" : plat;
      const ck = (q.creator_key || "").trim();
      const viralOnly = ["1", "true", "yes"].includes(String(q.viral_only || "").toLowerCase());
      const hasBody = ["1", "true", "yes"].includes(String(q.has_body || "").toLowerCase());
      const win = demoResolveRadarWindow(q.days || q.time_range || "all");
      const needle = (q.q || "").trim().toLowerCase();
      const sortBy = (q.sort || "score").toLowerCase();
      const creatorMap = new Map(demoRadarCreators.map(c => [c.creator_key, c]));
      const filtered = demoRadarVideos.map(v => demoHydrateRadarVideo(v, creatorMap)).filter(v => {
        if (normPlat && normPlat !== "all" && v.platform !== normPlat) return false;
        if (ck && v.creator_key !== ck) return false;
        if (viralOnly && !v.is_viral) return false;
        if (hasBody && !v.has_any_body) return false;
        if (win.startTs !== null && Number(v.published_ts || 0) < win.startTs) return false;
        if (win.endTs !== null && Number(v.published_ts || 0) >= win.endTs) return false;
        if (needle && !`${v.title} ${v.desc} ${v.author_nickname}`.toLowerCase().includes(needle)) return false;
        return true;
      });
      filtered.sort((a, b) => {
        if (sortBy === "ratio") return (b.score_ratio - a.score_ratio) || (b.weighted_score - a.weighted_score);
        if (sortBy === "newest") return (b.published_ts - a.published_ts) || (b.weighted_score - a.weighted_score);
        if (sortBy === "likes") return (b.likes - a.likes) || (b.weighted_score - a.weighted_score);
        if (sortBy === "collects") return (b.collects - a.collects) || (b.weighted_score - a.weighted_score);
        return (b.weighted_score - a.weighted_score) || (b.published_ts - a.published_ts);
      });
      const lim = Math.min(200, Math.max(1, +(q.limit || 50)));
      const off = Math.max(0, +(q.offset || 0));
      const slice = filtered.slice(off, off + lim);
      return {videos: slice, total: filtered.length, count: slice.length, limit: lim, offset: off, has_more: off + slice.length < filtered.length, sort: sortBy, time_range: win.range};
    }
    const demoRadarVidDetail = path.match(/^\/api\/radar\/videos\/([^/]+)$/);
    if (demoRadarVidDetail && method === "GET") {
      const vk = decodeURIComponent(demoRadarVidDetail[1]);
      const v = demoRadarVideos.find(row => row.video_key === vk);
      if (!v) throw Error("Radar video not found");
      const creator = demoRadarCreators.find(c => c.creator_key === v.creator_key) || null;
      const decons = demoRadarDecons.filter(d => d.video_key === vk);
      const fav = demoFindFavForRadar(v);
      const mergedStruct = String(fav?.structured_md || v.structured_md || decons.find(d => d.structured_md)?.structured_md || "");
      const mergedViral = String(fav?.deconstruct_md || v.viral_md || decons.find(d => d.viral_breakdown_md)?.viral_breakdown_md || "");
      const mergedTx = String(fav?.transcript_md || v.raw_transcript_md || decons.find(d => d.raw_transcript_md)?.raw_transcript_md || "");
      const mergedRaw = String(fav?.raw_text || v.desc || "");
      const radarMeta = {
        video_key: v.video_key,
        creator_key: v.creator_key,
        author_nickname: v.author_nickname || creator?.nickname || "",
        current_fans: creator ? creator.current_fans : 0,
        published_at: v.published_at || "",
        weighted_score: v.weighted_score || 0,
        creator_median_score: v.creator_median_score || 0,
        score_ratio: v.score_ratio || 0,
        score_per_fan: v.score_per_fan || 0,
        is_viral: v.is_viral ? 1 : 0,
        is_top: v.is_top ? 1 : 0,
        viral_tier: v.viral_tier || "",
        content_type: v.content_type || "",
        hook_formula: v.hook_formula || "",
        production_format: v.production_format || "",
        in_favorites: fav ? 1 : (v.in_favorites ? 1 : 0),
        favorite_item_id: fav ? fav.id : null,
        cover_proxy_url: "",
        deconstructions_count: decons.length,
      };
      const outVideo = {
        ...v,
        structured_md: mergedStruct,
        viral_md: mergedViral,
        raw_transcript_md: mergedTx || mergedRaw,
        has_structured: Boolean(mergedStruct),
        has_viral_md: Boolean(mergedViral),
        has_raw_transcript: Boolean(mergedTx || mergedRaw),
        favorite_item_id: fav ? fav.id : null,
        in_favorites: fav ? 1 : (v.in_favorites ? 1 : 0),
        cover_proxy_url: "",
      };
      const reader_item = fav
        ? {
            ...detail(fav),
            structured_md: fav.structured_md || mergedStruct,
            deconstruct_md: fav.deconstruct_md || mergedViral,
            transcript_md: fav.transcript_md || mergedTx,
            has_transcript: Boolean(fav.transcript_md || mergedTx),
            is_radar_only: false,
            radar: radarMeta,
            deconstructions: decons,
          }
        : {
            id: null,
            is_radar_only: true,
            url: v.url,
            platform: v.platform,
            title: v.title,
            author: radarMeta.author_nickname,
            summary: v.desc || "",
            raw_text: mergedRaw,
            transcript_md: mergedTx,
            has_transcript: Boolean(mergedTx),
            structured_md: mergedStruct,
            has_structured: Boolean(mergedStruct),
            deconstruct_md: mergedViral,
            has_teardown: Boolean(mergedViral),
            duration_sec: v.duration_sec || 0,
            likes: v.likes || 0,
            collects: v.collects || 0,
            comments: v.comments || 0,
            shares: v.shares || 0,
            views: v.views || 0,
            created_at: v.published_at || nowIsoDemo,
            updated_at: v.updated_at || nowIsoDemo,
            personal_note: String(v.user_note || ""),
            tags: [],
            folder_id: null,
            folder_name: "",
            is_read: 0,
            is_favorite: 0,
            deleted_at: null,
            pattern: "default",
            source_meta: {radar_video_key: vk, transcript_status: mergedTx ? "full" : "caption_only"},
            radar: radarMeta,
            deconstructions: decons,
          };
      return {video: outVideo, creator, deconstructions: decons, references: [], favorite_item: fav ? detail(fav) : null, reader_item};
    }
    if (path === "/api/radar/deconstructions" && method === "GET") {
      const plat = (q.platform || "").toLowerCase();
      const normPlat = plat === "wechat_mp" ? "wechat" : plat;
      const needle = (q.q || "").trim().toLowerCase();
      const list = demoRadarDecons.filter(d => {
        if (normPlat && normPlat !== "all" && d.platform !== normPlat) return false;
        if (needle && !`${d.title} ${d.author} ${d.hook_formula}`.toLowerCase().includes(needle)) return false;
        return true;
      });
      return {deconstructions: list, total: list.length, count: list.length, limit: 50, offset: 0, has_more: false};
    }
    if (path === "/api/radar/refresh-public" && method === "POST") {
      return {ok: true, creators_checked: 1, videos_added: 0, videos_updated: 1, errors: [], message: "Demo offline refresh simulated"};
    }
    const demoRadarChatMatch = path.match(/^\/api\/radar\/videos\/([^/]+)\/chats(?:\/(send|append-note))?$/);
    if (demoRadarChatMatch) {
      const vk = decodeURIComponent(demoRadarChatMatch[1]);
      const subOp = demoRadarChatMatch[2] || "";
      const v = demoRadarVideos.find(row => row.video_key === vk);
      if (!v) throw Error("Radar video not found");
      const fav = demoFindFavForRadar(v);
      if (fav) {
        return dispatch(`/api/items/${fav.id}/chats${subOp ? "/" + subOp : ""}` + (q.session_id ? `?session_id=${encodeURIComponent(q.session_id)}` : ""), method, body);
      }
      const st = demoCliStatus();
      const radarSessions = () => demoChatSessions
        .filter(s => !s.item_id && s.radar_video_key === vk)
        .map(demoSessionView)
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at) || b.id - a.id);
      if (!subOp && method === "GET") {
        const list = radarSessions();
        const reqSid = +(q.session_id || 0);
        const active = reqSid ? list.find(s => s.id === reqSid) : (list[0] || null);
        const msgs = active ? demoChatMessages.filter(m => m.session_id === active.id) : [];
        return {
          item_id: null,
          radar_video_key: vk,
          target_kind: "radar",
          sessions: list,
          active_session: active,
          messages: msgs,
          cli_configured: st.cli_configured,
          model_label: st.model_label,
          cli_status: st,
          copy_prompt_bundle: st.cli_configured ? "" : `【爆款雷达】${v.title}\n【我的笔记】${v.user_note || "（无）"}`,
        };
      }
      if (!subOp && method === "POST") {
        const now = new Date().toISOString();
        const s = {id: nextChatSessionId++, item_id: null, radar_video_key: vk, title: String(body?.title || "").trim() || "默认对话", model: "", created_at: now, updated_at: now};
        demoChatSessions.unshift(s);
        return {session: demoSessionView(s), sessions: radarSessions()};
      }
      if (subOp === "send" && method === "POST") {
        const msg = String(body?.message || "").trim();
        if (!msg) throw Error("Message cannot be empty");
        let s = body?.session_id ? demoChatSessions.find(row => row.id === +body.session_id && !row.item_id && row.radar_video_key === vk) : demoChatSessions.find(row => !row.item_id && row.radar_video_key === vk);
        if (!st.cli_configured) {
          const msgs = s ? demoChatMessages.filter(m => m.session_id === s.id) : [];
          return {
            ok: false, status: "cli_unconfigured", cli_configured: false,
            error: "演示模式 AI CLI 已关闭，请重新开启或复制上下文提问包。",
            copy_prompt_bundle: `【爆款雷达】${v.title}\n【我的笔记】${v.user_note || "（无）"}\n【我的问题】${msg}`,
            session: s ? demoSessionView(s) : null, sessions: radarSessions(), messages: msgs,
            user_message: null, assistant_message: null, cli_status: st,
          };
        }
        const now = new Date().toISOString();
        if (!s) {
          s = {id: nextChatSessionId++, item_id: null, radar_video_key: vk, title: "默认对话", model: st.model_label, created_at: now, updated_at: now};
          demoChatSessions.unshift(s);
        }
        if (s.title === "默认对话" && !demoChatMessages.some(m => m.session_id === s.id)) {
          s.title = msg.replace(/\s+/g, " ").slice(0, 18);
        }
        const uMsg = {id: nextChatMessageId++, session_id: s.id, item_id: null, radar_video_key: vk, role: "user", content: msg, model: "", elapsed_ms: 0, status: "ok", created_at: now};
        demoChatMessages.push(uMsg);
        const reply = `针对爆款作品「**${v.title}**」，关于你的问题「${msg.slice(0, 32)}」：\n\n- **核心结论**：可直接在这里沉淀笔记与对话，无需先收入收藏夹。`;
        const aMsg = {id: nextChatMessageId++, session_id: s.id, item_id: null, radar_video_key: vk, role: "assistant", content: reply, model: st.model_label, elapsed_ms: 210, status: "ok", created_at: new Date().toISOString()};
        demoChatMessages.push(aMsg);
        s.model = st.model_label;
        s.updated_at = aMsg.created_at;
        return {ok: true, status: "ok", cli_configured: true, model: st.model_label, elapsed_ms: 210, user_message: uMsg, assistant_message: aMsg, session: demoSessionView(s), sessions: radarSessions(), messages: demoChatMessages.filter(m => m.session_id === s.id), cli_status: st};
      }
      if (subOp === "append-note" && method === "POST") {
        const mid = +(body?.message_id || 0);
        const m = demoChatMessages.find(row => row.id === mid && !row.item_id && row.radar_video_key === vk);
        if (!m) throw Error("Chat message not found");
        const s = demoChatSessions.find(row => row.id === m.session_id);
        const dateTag = String(m.created_at || new Date().toISOString()).slice(0, 10);
        const quoted = [`> **AI 对话沉淀**（${s?.title || "默认对话"} · ${dateTag}）`, ">", ...String(m.content || "").split("\n").map(l => (l.trim() ? `> ${l}` : ">"))].join("\n");
        v.user_note = v.user_note ? `${String(v.user_note).trimEnd()}\n\n${quoted}` : quoted;
        v.updated_at = new Date().toISOString();
        return {ok: true, video_key: vk, personal_note: v.user_note, appended_block: quoted, message_id: mid};
      }
    }
    const demoRadarNotePatch = path.match(/^\/api\/radar\/videos\/([^/]+)$/);
    if (demoRadarNotePatch && method === "PATCH") {
      const vk = decodeURIComponent(demoRadarNotePatch[1]);
      const v = demoRadarVideos.find(row => row.video_key === vk);
      if (!v) throw Error("Radar video not found");
      v.user_note = String(body?.personal_note ?? "");
      v.updated_at = new Date().toISOString();
      const fav = demoFindFavForRadar(v);
      if (fav) fav.personal_note = v.user_note;
      return {ok: true, video_key: vk, personal_note: v.user_note, video: v, reader_item: {personal_note: v.user_note}};
    }
    const demoRadarClip = path.match(/^\/api\/radar\/videos\/([^/]+)\/clip$/);
    if (demoRadarClip && method === "POST") {
      const vk = decodeURIComponent(demoRadarClip[1]);
      const v = demoRadarVideos.find(row => row.video_key === vk);
      if (!v) throw Error("Radar video not found");
      const existing = demoFindFavForRadar(v);
      let outItem = existing;
      let created = false;
      if (!outItem) {
        const now = new Date().toISOString();
        const decons = demoRadarDecons.filter(d => d.video_key === vk);
        const sMd = String(v.structured_md || decons.find(d => d.structured_md)?.structured_md || "");
        const vMd = String(v.viral_md || decons.find(d => d.viral_breakdown_md)?.viral_breakdown_md || "");
        const tMd = String(v.raw_transcript_md || decons.find(d => d.raw_transcript_md)?.raw_transcript_md || "");
        outItem = {
          id: nextId++, url: v.url, platform: v.platform === "wechat" ? "web" : v.platform,
          title: v.title, author: v.author_nickname, summary: v.desc, raw_text: tMd || v.desc,
          transcript_md: tMd, duration_sec: v.duration_sec, likes: v.likes, collects: v.collects,
          comments: v.comments, shares: v.shares, views: v.views, content_route: "standard",
          pattern: "default", structured_md: sMd, deconstruct_md: vMd,
          deconstruct_status: vMd ? "done" : "", fact_check_md: "", personal_note: String(v.user_note || ""), tags: "",
          folder_id: null, folder_locked: 0, is_read: 0, is_favorite: 1, deleted_at: null,
          source_meta: {radar_video_key: vk, transcript_status: tMd ? "full" : "caption_only"},
          created_at: now, updated_at: now,
        };
        items.unshift(outItem);
        created = true;
      } else if (String(v.user_note || "").trim()) {
        const curNote = String(outItem.personal_note || "").trim();
        const rNote = String(v.user_note || "").trim();
        outItem.personal_note = !curNote ? rNote : (curNote.includes(rNote) ? curNote : `${curNote}\n\n---\n\n${rNote}`);
        v.user_note = outItem.personal_note;
      }
      for (const s of demoChatSessions) {
        if (!s.item_id && s.radar_video_key === vk) s.item_id = outItem.id;
      }
      for (const m of demoChatMessages) {
        if (!m.item_id && m.radar_video_key === vk) m.item_id = outItem.id;
      }
      v.in_favorites = 1;
      v.favorite_item_id = outItem.id;
      return {ok: true, video_key: vk, created, already_in_favorites: !created, in_favorites: 1, favorite_item_id: outItem.id, item: detail(outItem)};
    }
    if (path === "/api/layers/head") {
      const pCounts = {};
      const topicCounts = new Map();
      let fullTokens = 0;
      for (const x of live) {
        const pk = platformKey(x.platform);
        pCounts[pk] = (pCounts[pk] || 0) + 1;
        fullTokens += estimateTokens([x.title, x.summary, x.raw_text, x.structured_md, x.deconstruct_md, x.fact_check_md].join("\n"));
        for (const tok of String(x.title || "").split(/[\s·｜|:：,，、()（）]+/)) {
          const clean = tok.trim();
          if (clean.length >= 2 && clean.length <= 16) topicCounts.set(clean, (topicCounts.get(clean) || 0) + 1);
        }
      }
      const funnel = {
        total: live.length,
        with_transcript: live.filter(x => !!x.transcript_md).length,
        with_structured: live.filter(x => !!x.structured_md).length,
        with_teardown_or_storyboard: live.filter(x => hasTeardown(x) || !!x.storyboard_md).length,
        with_judgment_or_note: live.filter(x => !!x.judgment || !!x.fact_check_md || !!x.personal_note).length,
        with_skill: live.filter(x => !!x.skill).length,
      };
      const backlog = {
        unclassified_count: live.filter(x => !x.folder_id).length,
        unstructured_count: live.filter(x => !x.structured_md).length,
        unverified_count: live.filter(x => !x.judgment && !x.fact_check_md).length,
      };
      const recentTopics = [...topicCounts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 6).map(([topic, count]) => ({topic, count}));
      const topEngaged = [...live].sort((a, b) => ((b.likes || 0) + (b.collects || 0) * 2) - ((a.likes || 0) + (a.collects || 0) * 2)).slice(0, 3)
        .map(x => ({id: x.id, title: x.title, platform: x.platform, author: x.author || "", likes: x.likes || 0, saves: x.collects || 0, folder_name: ""}));
      const skillsList = live.filter(x => x.skill).map(x => ({slug: "skill-" + x.id, name: x.skill.name, item_id: x.id, description: x.summary || ""}));
      const summaryText = `库内共${live.length}条（未读${live.filter(x => !x.is_read).length}）。漏斗：逐字稿${funnel.with_transcript}/结构化${funnel.with_structured}/拆解分镜${funnel.with_teardown_or_storyboard}/鉴真笔记${funnel.with_judgment_or_note}/Skill${skillsList.length}。待办：未分类${backlog.unclassified_count}、待结构化${backlog.unstructured_count}。`.slice(0, 300);
      const aqCounts = demoActionCounts();
      const data = {
        summary_text: summaryText,
        total_items: live.length,
        unread_count: live.filter(x => !x.is_read).length,
        folder_distribution: folders.map(f => ({id: f.id, slug: f.slug, name: f.name, icon: f.icon, count: live.filter(x => x.folder_id === f.id).length})),
        platform_distribution: pCounts,
        recent_7d_count: live.length,
        recent_7d_topics: recentTopics,
        funnel,
        backlog,
        top_engaged: topEngaged,
        skills: skillsList,
        action_queue: {
          ready_prompts: aqCounts.ready_prompts,
          needs_confirm_count: aqCounts.needs_confirm_count,
          detected_count: aqCounts.detected_count,
          total_pending: aqCounts.total_pending,
        },
        refreshed_at: new Date().toISOString(),
      };
      const est = estimateTokens(data);
      const secondHint = (aqCounts.ready_prompts > 0 || aqCounts.needs_confirm_count > 0)
        ? {text: `「推」层行动收件箱有 ${aqCounts.ready_prompts} 条 Prompt 试跑初稿就绪、${aqCounts.needs_confirm_count} 条 Skill 待确认；请调 get_action_queue(status='active') 验收。`, action: "get_action_queue", params: {status: "active", limit: 20}}
        : {text: "写稿或选题可切换 goal='script' 优先拉取拆解与高互动素材。", action: "recall_for_task", params: {topic: "", goal: "script", limit: 8, offset: 0}};
      return {
        data,
        meta: {lod: 0, total_items: live.length, summary_chars: summaryText.length, estimated_tokens: est, full_text_tokens_saved: Math.max(0, fullTokens - est)},
        hints: [
          {text: `库内共 ${live.length} 条；按任务调取目录卡请调 recall_for_task(topic='', goal='research', limit=8)。`, action: "recall_for_task", params: {topic: "", goal: "research", limit: 8, offset: 0}},
          secondHint,
        ],
      };
    }
    if (path === "/api/actions") {
      const sf = String(q.status || "active").toLowerCase();
      const kf = String(q.kind || "").toLowerCase();
      const lim = Math.min(100, Math.max(1, +(q.limit || 20)));
      const filtered = demoActions.filter(a => {
        if (kf && a.kind !== kf) return false;
        if (sf === "all") return true;
        if (sf === "active") return !["approved", "dismissed"].includes(a.status);
        if (sf === "handled") return ["approved", "dismissed"].includes(a.status);
        return a.status === sf;
      }).slice(0, lim);
      const counts = demoActionCounts();
      const data = {status_filter: sf, kind_filter: kf || null, counts, actions: filtered};
      return {
        data,
        meta: {layer: "push", returned: filtered.length, limit: lim, ready_prompts: counts.ready_prompts, needs_confirm_count: counts.needs_confirm_count, detected_count: counts.detected_count, estimated_tokens: estimateTokens(data)},
        hints: [
          {text: `行动收件箱有 ${counts.ready_prompts} 条 Prompt 就绪、${counts.needs_confirm_count} 条 Skill 待确认。`, action: "get_action_queue", params: {status: "active", limit: 20}},
        ],
      };
    }
    if (path === "/api/actions/scan" && method === "POST") {
      const counts = demoActionCounts();
      const data = {
        scanned_items: live.length,
        detected_items: demoActions.length,
        enqueued_count: 0,
        skipped_handled: 0,
        auto_ran_count: 0,
        auto_run_throttled: 0,
        max_auto_runs: +(body?.max_auto_runs ?? 3),
        notified: false,
        counts,
        actions: demoActions.filter(a => !["approved", "dismissed"].includes(a.status)),
      };
      return {
        data,
        meta: {layer: "push", operation: "scan", scanned_items: live.length, auto_ran_count: 0, estimated_tokens: estimateTokens(data)},
        hints: [{text: `演示库零 Token 扫描完成（${live.length} 条）。`, action: "get_action_queue", params: {status: "active", limit: 20}}],
      };
    }
    const actionRunMatch = path.match(/^\/api\/actions\/(\d+)\/run$/);
    if (actionRunMatch && method === "POST") {
      const a = demoActions.find(x => x.id === +actionRunMatch[1]);
      if (!a) throw Error("Action not found");
      const ctx = String(body?.user_context || "").trim();
      if (a.risk_level === "requires_confirm" && !body?.confirm && !body?.force_confirm) {
        const err = Error("安全拦截：需先确认静态安全预检结果");
        err.status = 403;
        err.code = "requires_confirm";
        throw err;
      }
      a.user_context = ctx;
      a.status = "ready";
      a.run_model = "demo-sandbox";
      a.updated_at = new Date().toISOString();
      if (a.risk_level === "requires_confirm") {
        a.run_output_md = "## 1. 只读安全使用指南（演示模式 · 未执行命令）\n\n- [ ] 核实仓库来源与脚本。\n\n```bash\nnpx skills add example/local-knowledge-skill\n```";
      } else {
        a.run_output_md = `## 试跑初稿预览（已结合你的背景重跑）\n\n${ctx ? `> 背景：${ctx}\n\n` : ""}- 已按你的场景重新定制结构化输出，可直接复制复用。`;
      }
      const counts = demoActionCounts();
      const data = {action: a, counts};
      return {data, meta: {layer: "push", operation: "run", action_id: a.id, estimated_tokens: estimateTokens(data)}, hints: [{text: "试跑完成。", action: "get_action_queue", params: {status: "active", limit: 20}}]};
    }
    const actionStatusMatch = path.match(/^\/api\/actions\/(\d+)\/status$/);
    if (actionStatusMatch && method === "POST") {
      const a = demoActions.find(x => x.id === +actionStatusMatch[1]);
      if (!a) throw Error("Action not found");
      a.status = String(body?.status || a.status);
      a.updated_at = new Date().toISOString();
      const counts = demoActionCounts();
      const data = {action: a, counts};
      return {data, meta: {layer: "push", operation: "status", action_id: a.id, estimated_tokens: estimateTokens(data)}, hints: [{text: "状态已更新。", action: "get_action_queue", params: {status: "active", limit: 20}}]};
    }
    if (path === "/api/layers/recall") {
      const goal = ["research", "script", "build"].includes(q.goal) ? q.goal : "research";
      const topic = String(q.topic || q.q || "").trim();
      const lim = Math.min(50, Math.max(1, +(q.limit || 8)));
      const off = Math.max(0, +(q.offset || 0));
      const words = topic.toLowerCase().split(/\s+/).filter(Boolean);
      const matched = live.filter(x => {
        if (q.platform && x.platform !== q.platform && platformKey(x.platform) !== q.platform) return false;
        if (q.folder_id !== undefined && q.folder_id !== "") {
          if (+q.folder_id === 0 ? !!x.folder_id : +(x.folder_id || 0) !== +q.folder_id) return false;
        }
        if (!words.length) return true;
        const hay = [x.title, x.summary, x.raw_text, x.structured_md, x.deconstruct_md, x.fact_check_md, x.personal_note, x.author].join(" ").toLowerCase();
        return words.every(w => hay.includes(w));
      });
      const scored = matched.map(x => {
        const s = summary(x, topic);
        const j = demoJudgment(x);
        const assets = demoAssets(x);
        const reasons = [];
        let score = 0;
        if (goal === "script") {
          if (assets.includes("teardown")) { score += 36; reasons.push("爆款拆解"); }
          if (assets.includes("storyboard")) { score += 32; reasons.push("全篇分镜"); }
          if (assets.includes("structured")) { score += 18; reasons.push("结构化精读"); }
          if (["douyin", "xiaohongshu", "bilibili", "youtube"].includes(platformKey(x.platform))) score += 8;
        } else if (goal === "build") {
          if (assets.includes("skill")) { score += 42; reasons.push("已沉淀 Skill"); }
          if (platformKey(x.platform) === "github") { score += 32; reasons.push("GitHub 仓库"); }
          if (/sqlite|mcp|python|cli|skill|workflow|code|开源|工程|工具/i.test(`${x.title} ${x.raw_text || ""}`)) { score += 20; reasons.push("工程/工具方案"); }
          if (assets.includes("structured")) { score += 16; reasons.push("结构化精读"); }
        } else {
          if (j.verdict === "verified") { score += 38; reasons.push("已鉴真非暗广"); }
          else if (j.verdict === "ad_suspect") { score -= 45; reasons.push("疑似暗广降权"); }
          if (assets.includes("note")) { score += 26; reasons.push("含个人笔记"); }
          if (assets.includes("structured")) { score += 22; reasons.push("结构化精读"); }
        }
        const oneLiner = (x.summary || x.title || "").slice(0, 120);
        const fullTok = estimateTokens([x.title, x.raw_text, x.structured_md, x.deconstruct_md, x.fact_check_md].join("\n"));
        return {
          fullTok,
          card: {
            id: x.id, title: x.title, platform: x.platform, author: x.author || "",
            folder_id: x.folder_id || null, folder_name: s.folder_name || "",
            metrics: {likes: s.likes, saves: s.collects, comments: s.comments, shares: s.shares},
            created_at: x.created_at, one_liner: oneLiner, judgment: j, assets,
            match_quote: s.match_quote || "", match_field: s.match_field || "", match_line: s.match_quote ? 1 : 0,
            related_refs: x.skill ? [`skill:${x.skill.name}`] : [],
            goal_score: Math.round(score * 10) / 10, score_reasons: reasons.slice(0, 4),
          },
        };
      }).sort((a, b) => b.card.goal_score - a.card.goal_score || b.card.id - a.card.id);
      const page = scored.slice(off, off + lim);
      const cards = page.map(p => p.card);
      const data = {goal, topic, platform: q.platform || null, folder_id: q.folder_id || null, items: cards};
      const est = estimateTokens(data);
      const fullPageTok = page.reduce((acc, p) => acc + p.fullTok, 0);
      const hasMore = off + cards.length < scored.length;
      const hints = cards.length
        ? [
            {text: `共命中 ${scored.length} 条，已按 goal=${goal} 排前 ${cards.length} 条；锁定条目请调 read_item_slice(id=${cards[0].id}, view='outline') 下钻。`, action: "read_item_slice", params: {id: cards[0].id, view: "outline", line_start: 1, line_end: 200}},
            hasMore
              ? {text: `后续仍有 ${scored.length - off - cards.length} 条；翻页请传 offset=${off + cards.length}。`, action: "recall_for_task", params: {goal, limit: lim, offset: off + cards.length}}
              : {text: "如需换视角重排可切换其他 goal。", action: "recall_for_task", params: {goal: goal === "research" ? "script" : goal === "script" ? "build" : "research", limit: lim, offset: 0}},
          ]
        : [{text: "当前条件命中 0 条；可先调 get_library_head() 查看全局快照。", action: "get_library_head", params: {}}];
      return {
        data,
        meta: {lod: 1, goal, total: scored.length, returned: cards.length, limit: lim, offset: off, has_more: hasMore, next_offset: hasMore ? off + cards.length : null, estimated_tokens: est, full_text_tokens_saved: Math.max(0, fullPageTok - est)},
        hints,
      };
    }
    const sliceMatch = path.match(/^\/api\/layers\/items\/(\d+)\/slice$/);
    if (sliceMatch) {
      const id = +sliceMatch[1];
      const x = live.find(r => r.id === id);
      if (!x) throw Error("Item not found");
      const view = ["outline", "structured", "transcript", "raw", "notes"].includes(q.view) ? q.view : "outline";
      const ls = Math.max(1, +(q.line_start || 1));
      const le = Math.min(ls + 199, Math.max(ls, +(q.line_end || (ls + 199))));
      const j = demoJudgment(x);
      const related = live.filter(r => r.id !== x.id && (r.author === x.author || r.platform === x.platform)).slice(0, 2)
        .map(r => ({id: r.id, title: r.title, platform: r.platform, reason: r.author === x.author ? "同作者" : "同平台"}));
      const header = {id: x.id, title: x.title, platform: x.platform, author: x.author || "", url: x.url, folder_id: x.folder_id || null, folder_name: "", created_at: x.created_at, metrics: {likes: x.likes || 0, saves: x.collects || 0, comments: x.comments || 0, shares: x.shares || 0}, assets: demoAssets(x), judgment: j};
      const fullTok = estimateTokens([x.raw_text, x.structured_md, x.transcript_md, x.deconstruct_md].join("\n"));
      if (view === "outline") {
        const sLines = String(x.structured_md || "").split("\n").filter(Boolean);
        const rLines = String(x.raw_text || "").split("\n").filter(Boolean);
        const tLines = String(x.transcript_md || "").split("\n").filter(Boolean);
        const data = {
          item: header, view: "outline",
          outline: {structured: demoOutline(x.structured_md), transcript: demoOutline(x.transcript_md), raw: demoOutline(x.raw_text)},
          notes_summary: {personal_note_preview: (x.personal_note || "").slice(0, 200), judgment: j, teardown_preview: (x.deconstruct_md || "").slice(0, 160), storyboard_preview: "", skill: x.skill ? {slug: "skill-" + x.id, name: x.skill.name} : null},
          transcript_meta: {available: tLines.length > 0, total_lines: tLines.length, total_chars: (x.transcript_md || "").length, status: tLines.length ? "full" : "none"},
          structured_meta: {available: sLines.length > 0, total_lines: sLines.length, total_chars: (x.structured_md || "").length},
          raw_meta: {available: rLines.length > 0, total_lines: rLines.length, total_chars: (x.raw_text || "").length},
          related_items: related,
        };
        const est = estimateTokens(data);
        const targetView = tLines.length ? "transcript" : sLines.length ? "structured" : "raw";
        return {
          data,
          meta: {lod: 2, view: "outline", line_start: 0, line_end: 0, total_lines: Math.max(tLines.length, sLines.length, rLines.length), max_slice_lines: 200, truncated: false, next_line_start: null, estimated_tokens: est, full_text_tokens_saved: Math.max(0, fullTok - est)},
          hints: [{text: `当前为条目 #${id} 大纲视图；精读正文请调 read_item_slice(id=${id}, view='${targetView}', line_start=1, line_end=200)。`, action: "read_item_slice", params: {id, view: targetView, line_start: 1, line_end: 200}}],
        };
      }
      const src = view === "structured" ? (x.structured_md || "") : view === "transcript" ? (x.transcript_md || "") : view === "notes" ? [x.personal_note, x.fact_check_md, x.deconstruct_md].filter(Boolean).join("\n\n") : (x.raw_text || "");
      const allLines = src.trim() ? src.replace(/\r\n?/g, "\n").split("\n") : [];
      const slice = allLines.slice(ls - 1, Math.min(allLines.length, le));
      const actualEnd = slice.length ? ls + slice.length - 1 : 0;
      const truncated = actualEnd > 0 && actualEnd < allLines.length;
      const data = {item: header, view, content: slice.join("\n"), line_start: slice.length ? ls : 0, line_end: actualEnd, total_lines: allLines.length, truncated, next_line_start: truncated ? actualEnd + 1 : null, related_items: related};
      const est = estimateTokens(data);
      const hints = truncated
        ? [{text: `已返回第 ${ls}-${actualEnd} 行（共 ${allLines.length} 行）；继续请传 line_start=${actualEnd + 1}。`, action: "read_item_slice", params: {id, view, line_start: actualEnd + 1, line_end: actualEnd + 200}}]
        : [{text: `已读完条目 #${id} 的 ${view} 视图；可切回大纲视图。`, action: "read_item_slice", params: {id, view: "outline", line_start: 1, line_end: 200}}];
      return {
        data,
        meta: {lod: 2, view, line_start: data.line_start, line_end: actualEnd, total_lines: allLines.length, max_slice_lines: 200, truncated, next_line_start: data.next_line_start, estimated_tokens: est, full_text_tokens_saved: Math.max(0, fullTok - est)},
        hints,
      };
    }
    if (path === "/api/preferences") {
      if (method === "PATCH" && body && typeof body === "object") {
        Object.assign(demoPrefs, body);
      }
      return {preferences: {...demoPrefs}};
    }
    if (path === "/api/sync/status") return {connectors: [], discovery_errors: [], window: {enabled: false, start_minute: 540, end_minute: 1320}, in_window: false, initial_policy: {window_days: 30, total_cap: 100, used: 0, remaining: 100}, progress: {active: false}};
    if (path === "/api/patterns") return {patterns};
    if (path === "/api/ai/config") {
      if (method === "PATCH" && body && typeof body === "object") {
        aiConfig = {...aiConfig, ...body};
      }
      return {config: {...aiConfig}, ai_ready: !!aiConfig.enabled, resolved_binary: aiConfig.command || "demo-cli", presets: aiPresets};
    }
    if (path === "/api/ai/test") {
      return {ok: true, provider: aiConfig.provider, display_name: aiConfig.display_name || "Demo Local CLI", command: aiConfig.command || "demo-cli", model: aiConfig.model || "", latency_ms: 42, output: "OK", error: ""};
    }
    if (path === "/api/ai/prompts" && method === "GET") {
      return {prompts: [...aiPrompts.values()].map(p => ({...p}))};
    }
    if ((path === "/api/ai/prompts" || /^\/api\/ai\/prompts\/[a-z0-9_-]+$/.test(path)) && method === "PATCH") {
      const key = path === "/api/ai/prompts" ? String(body?.key || "") : path.split("/")[4];
      const existing = aiPrompts.get(key);
      if (!existing) throw Error("Unknown prompt");
      existing.content = String(body?.content || "").trim() || existing.default_content;
      existing.is_custom = true;
      existing.shadows_plugin_default = !!existing.has_plugin_default;
      existing.source_status = existing.shadows_plugin_default ? "custom_shadows_plugin" : "custom";
      existing.updated_at = new Date().toISOString();
      return {prompt: {...existing}};
    }
    if (/^\/api\/ai\/prompts\/[a-z0-9_-]+\/reset$/.test(path) && method === "POST") {
      const key = path.split("/")[4];
      const existing = aiPrompts.get(key);
      if (!existing) throw Error("Unknown prompt");
      existing.content = existing.default_content;
      existing.is_custom = false;
      existing.shadows_plugin_default = false;
      existing.source_status = existing.has_plugin_default ? "plugin_default" : "builtin_default";
      existing.updated_at = "";
      return {prompt: {...existing}, reset: true};
    }
    if (path === "/api/overview") {
      const counts = {};
      for (const x of live) {
        const k = platformKey(x.platform);
        counts[k] = (counts[k] || 0) + 1;
      }
      const unfiled = live.filter(x => !x.folder_id).length;
      const teardownDone = live.filter(hasTeardown).length;
      const aqCounts = demoActionCounts();
      return {
        total_items: live.length,
        unread_items: live.filter(x => !x.is_read).length,
        total_skills: live.filter(x => x.skill).length,
        action_ready_count: aqCounts.ready_prompts,
        action_needs_confirm_count: aqCounts.needs_confirm_count,
        action_detected_count: aqCounts.detected_count,
        action_pending_count: aqCounts.total_pending,
        chat_sessions_count: demoChatSessions.filter(s => (s.item_id && live.some(x => x.id === s.item_id)) || (!s.item_id && s.radar_video_key && demoRadarVideos.some(r => r.video_key === s.radar_video_key))).length,
        radar_creators_count: demoRadarCreators.filter(c => c.active).length,
        radar_videos_count: demoRadarVideos.length,
        radar_viral_count: demoRadarVideos.filter(v => v.is_viral).length,
        radar_deconstructions_count: demoRadarDecons.length,
        radar_references_count: 0,
        platforms: counts,
        deleted_items: items.length - live.length,
        unfiled,
        classified_items: live.length - unfiled,
        unclassified_items: unfiled,
        teardown_done_items: teardownDone,
        teardown_pending_items: live.length - teardownDone,
        structured_items: live.filter(x => !!x.structured_md).length,
        storyboard_items: live.filter(x => !!x.storyboard_md).length,
        judgment_items: live.filter(x => !!x.judgment || !!x.fact_check_md).length,
        ai_ready: !!aiConfig.enabled,
        queued_items: 0,
        failed_items: 0,
        partial_items: 0,
        folders: folders.map(f => {
          const rows = live.filter(x => x.folder_id === f.id);
          return {
            ...f,
            item_count: rows.length,
            unread_count: rows.filter(x => !x.is_read).length,
            teardown_count: rows.filter(hasTeardown).length,
            structured_count: rows.filter(x => !!x.structured_md).length,
            latest_at: rows.reduce((acc, r) => (r.updated_at > acc ? r.updated_at : acc), ""),
            preview_item_ids: rows.filter(x => !!x.cover_url).slice(0, 4).map(x => x.id),
          };
        }),
      };
    }
    if (path === "/api/trash") {
      items = live;
      return {};
    }
    if (path === "/api/folders" && method === "GET") {
      const plat = String(q.platform || "").trim().toLowerCase();
      const scoped = plat && plat !== "all"
        ? live.filter(x => x.platform === plat || platformKey(x.platform) === plat)
        : live;
      const outFolders = folders.map(f => {
        const rows = scoped.filter(x => x.folder_id === f.id);
        const pids = rows.filter(x => !!x.cover_url).slice(0, 4).map(x => x.id);
        return {
          ...f,
          item_count: rows.length,
          unread_count: rows.filter(x => !x.is_read).length,
          teardown_count: rows.filter(hasTeardown).length,
          structured_count: rows.filter(x => !!x.structured_md).length,
          latest_at: rows.reduce((acc, r) => (r.updated_at > acc ? r.updated_at : acc), ""),
          preview_item_ids: pids,
          covers: pids.map(pid => `/api/items/${pid}/cover`),
        };
      });
      const resp = {folders: outFolders};
      if (plat && plat !== "all") {
        resp.platform = plat;
        resp.unfiled = scoped.filter(x => !x.folder_id).length;
      }
      return resp;
    }
    if (path.startsWith("/api/folders")) {
      const id = +path.split("/")[3];
      if (method === "DELETE") {
        folders = folders.filter(f => f.id !== id);
        items.filter(x => x.folder_id === id).forEach(x => x.folder_id = null);
      } else {
        if (!body.name || folders.some(f => f.id !== id && f.name === body.name)) throw Error(t("folder"));
        if (id) folders.find(f => f.id === id).name = body.name;
        else folders.push({id: nextFolder++, slug: "folder-" + nextFolder, name: body.name, icon: body.icon || "📁"});
      }
      return {};
    }
    if (path === "/api/items/batch" && method === "POST") {
      const ids = Array.isArray(body?.item_ids) ? body.item_ids : [];
      const updatedIds = [];
      for (const id of ids) {
        const x = items.find(row => row.id === +id);
        if (!x) continue;
        if (body.action === "move") {
          x.folder_id = body.folder_id || null;
          if (body.lock_folder !== false) x.folder_locked = 1;
        } else if (body.action === "read") {
          x.is_read = body.is_read !== false ? 1 : 0;
        } else if (body.action === "remove") {
          x.deleted_at = new Date().toISOString();
        } else if (body.action === "restore") {
          x.deleted_at = null;
        } else if (body.action === "unlock_folder") {
          x.folder_locked = 0;
        }
        x.updated_at = new Date().toISOString();
        updatedIds.push(x.id);
      }
      return {action: body.action, updated: updatedIds.length, failed: ids.length - updatedIds.length, item_ids: updatedIds};
    }
    if (path === "/api/items/batch/classify" && method === "POST") {
      const ids = Array.isArray(body?.item_ids) ? body.item_ids : [];
      const results = ids.map(id => {
        const res = dispatch(`/api/items/${id}/classify`, "POST", {force: !!body?.force});
        return {item_id: id, ok: true, folder_id: res.folder_id, folder_slug: res.folder_slug, folder_name: res.folder_name, reason: res.reason, skipped: res.skipped, error: ""};
      });
      return {total: results.length, classified: results.filter(r => !r.skipped).length, skipped_locked: results.filter(r => r.skipped).length, failed: 0, results, errors: []};
    }
    if (path === "/api/items/batch/teardown" && method === "POST") {
      const ids = Array.isArray(body?.item_ids) ? body.item_ids : [];
      const results = ids.map(id => {
        const res = dispatch(`/api/items/${id}/teardown`, "POST", {force: !body?.skip_done});
        return {item_id: id, ok: true, skipped: !!res.skipped, deconstruct_status: "done", model: res.model, latency_ms: res.latency_ms, error: ""};
      });
      return {total: results.length, succeeded: results.filter(r => !r.skipped).length, skipped: results.filter(r => r.skipped).length, failed: 0, results, errors: []};
    }
    if (path === "/api/queue" && method === "GET") {
      return demoQueueSnapshot();
    }
    if (path === "/api/queue/prioritize" && method === "POST") {
      const target = demoQueueJobs.find(j => j.id === String(body?.id || "") && j.status === "queued");
      if (!target) throw Error("Queue task not found");
      const maxP = demoQueueJobs.reduce((m, j) => Math.max(m, j.priority || 0), 0);
      target.priority = maxP + 1;
      return { ok: true, id: target.id, position: 1, priority: target.priority, queue: demoQueueSnapshot() };
    }
    if (path === "/api/queue/cancel" && method === "POST") {
      const target = demoQueueJobs.find(j => j.id === String(body?.id || "") && j.status === "queued");
      if (!target) throw Error("Queue task not found");
      target.status = "cancelled";
      target.priority = 0;
      target.finished_at = new Date().toISOString();
      return { ok: true, cancelled: true, id: target.id, queue: demoQueueSnapshot() };
    }
    if (path === "/api/queue/retry" && method === "POST") {
      const nowIso = new Date().toISOString();
      const targets = body?.all
        ? demoQueueJobs.filter(j => j.status === "failed" && !j.dismissed_at)
        : demoQueueJobs.filter(j => j.id === String(body?.id || "") && j.status === "failed");
      for (const j of targets) {
        j.status = "queued";
        j.error_message = "";
        j.queued_at = nowIso;
        j.failed_at = "";
      }
      return { ok: true, retried: targets.length, retried_ids: targets.map(j => j.id), queue: demoQueueSnapshot() };
    }
    if (path === "/api/queue/clear-recent" && method === "POST") {
      const nowIso = new Date().toISOString();
      let cleared = 0;
      for (const j of demoQueueJobs) {
        if ((j.status === "done" || j.status === "cancelled") && !j.dismissed_at) {
          j.dismissed_at = nowIso;
          cleared++;
        }
      }
      return { ok: true, cleared, queue: demoQueueSnapshot() };
    }
    if (path === "/api/queue/process" && method === "POST") {
      const nowIso = new Date().toISOString();
      const targets = demoQueueJobs.filter(j => j.status === "queued" || (body?.retry_failed && j.status === "failed"));
      for (const j of targets) {
        j.status = "done";
        j.error_message = "";
        j.finished_at = nowIso;
        j.duration_sec = 2;
      }
      return { processed: targets.length, total: targets.length, succeeded: targets.length, partial: 0, failed: 0, queue: demoQueueSnapshot().counts };
    }
    if (path === "/api/import" || (path === "/api/items" && method === "POST")) {
      const url = path.endsWith("import") ? "https://example.org/demo/" + body.format : body.url;
      if (!/^https?:\/\//i.test(url) || new URL(url).username || new URL(url).password) throw Error(t("invalid"));
      if (items.some(x => x.url === url)) return {added: 0, duplicates: 1};
      const now = new Date().toISOString();
      const newId = nextId++;
      items.push({id: newId, title: body.title || url, url, platform: "web", pattern: body.pattern,
        created_at: now, updated_at: now, raw_text: body.title || url});
      if (body.queue) {
        const jid = nextDemoJobId++;
        demoQueueJobs.push({
          id: "job:" + jid, job_id: jid, target_type: "item", target_key: String(newId), item_id: newId,
          title: body.title || url, platform: "web", job_type_key: "extract_read", job_type: "提取原文与精读",
          status: "queued", priority: 0, queued_at: now, started_at: "", finished_at: "", failed_at: "", dismissed_at: "",
          error_message: "", duration_sec: 0,
        });
      }
      return {added: 1, duplicates: 0, queued: true};
    }
    if (path === "/api/chats/recent" && method === "GET") {
      const needle = String(q.q || "").trim().toLowerCase();
      const lim = Math.min(100, Math.max(1, +(q.limit || 30)));
      const rows = demoChatSessions
        .filter(s => (s.item_id && live.some(x => x.id === s.item_id)) || (!s.item_id && s.radar_video_key && demoRadarVideos.some(r => r.video_key === s.radar_video_key)))
        .map(demoSessionView)
        .filter(s => !needle || [s.title, s.last_message_preview, s.item_title, s.author, s.platform].join(" ").toLowerCase().includes(needle))
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at) || b.id - a.id)
        .slice(0, lim);
      return {sessions: rows, count: rows.length};
    }
    const demoChatDetailMatch = path.match(/^\/api\/chats\/(\d+)$/);
    if (demoChatDetailMatch) {
      const sid = +demoChatDetailMatch[1];
      const s = demoChatSessions.find(row => row.id === sid);
      if (!s) throw Error("Chat session not found");
      if (method === "GET") {
        const msgs = demoChatMessages.filter(m => m.session_id === sid);
        const st = demoCliStatus();
        return {session: demoSessionView(s), messages: msgs, total_messages: msgs.length, truncated: false, cli_configured: st.cli_configured, model_label: st.model_label, cli_status: st};
      }
      if (method === "PATCH") {
        const nextTitle = String(body?.title || "").trim();
        if (!nextTitle) throw Error("Session title cannot be empty");
        s.title = nextTitle.slice(0, 80);
        s.updated_at = new Date().toISOString();
        return {session: demoSessionView(s)};
      }
      if (method === "DELETE") {
        const idx = demoChatSessions.findIndex(row => row.id === sid);
        if (idx >= 0) demoChatSessions.splice(idx, 1);
        for (let i = demoChatMessages.length - 1; i >= 0; i--) {
          if (demoChatMessages[i].session_id === sid) demoChatMessages.splice(i, 1);
        }
        return {deleted: true, session_id: sid, item_id: s.item_id};
      }
    }
    const demoItemChatMatch = path.match(/^\/api\/items\/(\d+)\/chats(?:\/(send|append-note))?$/);
    if (demoItemChatMatch) {
      const itemId = +demoItemChatMatch[1];
      const subOp = demoItemChatMatch[2] || "";
      const x = items.find(row => row.id === itemId && !row.deleted_at);
      if (!x) throw Error("Item not found");
      const st = demoCliStatus();
      const itemSessions = () => demoChatSessions
        .filter(s => s.item_id === itemId)
        .map(demoSessionView)
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at) || b.id - a.id);

      if (!subOp && method === "GET") {
        const list = itemSessions();
        const reqSid = +(q.session_id || 0);
        const active = reqSid ? list.find(s => s.id === reqSid) : (list[0] || null);
        const msgs = active ? demoChatMessages.filter(m => m.session_id === active.id) : [];
        return {
          item_id: itemId,
          sessions: list,
          active_session: active,
          messages: msgs,
          cli_configured: st.cli_configured,
          model_label: st.model_label,
          cli_status: st,
          copy_prompt_bundle: st.cli_configured ? "" : `【上下文】${x.title}\n【笔记】${x.personal_note || "（无）"}`,
        };
      }
      if (!subOp && method === "POST") {
        const now = new Date().toISOString();
        const s = {id: nextChatSessionId++, item_id: itemId, title: String(body?.title || "").trim() || "默认对话", model: "", created_at: now, updated_at: now};
        demoChatSessions.unshift(s);
        return {session: demoSessionView(s), sessions: itemSessions()};
      }
      if (subOp === "send" && method === "POST") {
        const msg = String(body?.message || "").trim();
        if (!msg) throw Error("Message cannot be empty");
        let s = body?.session_id ? demoChatSessions.find(row => row.id === +body.session_id && row.item_id === itemId) : demoChatSessions.find(row => row.item_id === itemId);
        if (!st.cli_configured) {
          const msgs = s ? demoChatMessages.filter(m => m.session_id === s.id) : [];
          return {
            ok: false,
            status: "cli_unconfigured",
            cli_configured: false,
            error: "演示模式 AI CLI 已关闭，请重新开启或复制上下文提问包。",
            copy_prompt_bundle: `【收藏标题】${x.title}\n【我的笔记】${x.personal_note || "（无）"}\n【我的问题】${msg}`,
            session: s ? demoSessionView(s) : null,
            sessions: itemSessions(),
            messages: msgs,
            user_message: null,
            assistant_message: null,
            cli_status: st,
          };
        }
        const now = new Date().toISOString();
        if (!s) {
          s = {id: nextChatSessionId++, item_id: itemId, title: "默认对话", model: st.model_label, created_at: now, updated_at: now};
          demoChatSessions.unshift(s);
        }
        if (s.title === "默认对话" && !demoChatMessages.some(m => m.session_id === s.id)) {
          s.title = msg.replace(/\s+/g, " ").slice(0, 18);
        }
        const uMsg = {id: nextChatMessageId++, session_id: s.id, item_id: itemId, role: "user", content: msg, model: "", elapsed_ms: 0, status: "ok", created_at: now};
        demoChatMessages.push(uMsg);
        const noteSnippet = x.personal_note ? `，并结合你的个人笔记（${String(x.personal_note).slice(0, 40)}…）` : "";
        const reply = `针对「**${x.title}**」${noteSnippet}，关于你的问题「${msg.slice(0, 32)}」：\n\n- **核心结论**：先抓住本条最关键的 1 个可复用机制，再做最小闭环验证。\n- **下一步建议**：点击下方「沉淀进笔记」把这条回答直接并入个人笔记。`;
        const aMsg = {id: nextChatMessageId++, session_id: s.id, item_id: itemId, role: "assistant", content: reply, model: st.model_label, elapsed_ms: 280, status: "ok", created_at: new Date().toISOString()};
        demoChatMessages.push(aMsg);
        s.model = st.model_label;
        s.updated_at = aMsg.created_at;
        return {
          ok: true,
          status: "ok",
          cli_configured: true,
          model: st.model_label,
          elapsed_ms: 280,
          user_message: uMsg,
          assistant_message: aMsg,
          session: demoSessionView(s),
          sessions: itemSessions(),
          messages: demoChatMessages.filter(m => m.session_id === s.id),
          cli_status: st,
        };
      }
      if (subOp === "append-note" && method === "POST") {
        const mid = +(body?.message_id || 0);
        const m = demoChatMessages.find(row => row.id === mid && row.item_id === itemId);
        if (!m) throw Error("Chat message not found");
        const s = demoChatSessions.find(row => row.id === m.session_id);
        const dateTag = String(m.created_at || new Date().toISOString()).slice(0, 10);
        const quoted = [`> **AI 对话沉淀**（${s?.title || "默认对话"} · ${dateTag}）`, ">", ...String(m.content || "").split("\n").map(l => (l.trim() ? `> ${l}` : ">"))].join("\n");
        x.personal_note = x.personal_note ? `${x.personal_note.trimEnd()}\n\n${quoted}` : quoted;
        x.updated_at = new Date().toISOString();
        return {ok: true, item: summary(x), personal_note: x.personal_note, appended_block: quoted, message_id: mid};
      }
    }
    const demoItemProbeMatch = path.match(/^\/api\/items\/(\d+)\/actions\/probe$/);
    if (demoItemProbeMatch && method === "POST") {
      const itemId = +demoItemProbeMatch[1];
      const x = items.find(row => row.id === itemId && !row.deleted_at);
      if (!x) throw Error("Item not found");
      let existing = demoActions.find(a => a.item_id === itemId);
      if (!existing && /prompt|提示词|模板|skill|工作流/i.test(`${x.title} ${x.raw_text || ""} ${x.summary || ""}`)) {
        existing = {
          id: Math.max(0, ...demoActions.map(a => a.id)) + 1,
          item_id: itemId,
          kind: "prompt",
          risk_level: "safe_text",
          status: "ready",
          title: x.title,
          probe_score: 6.4,
          probe_signals: ["可执行任务指令句式"],
          extracted_payload: `请基于「${x.title}」输出结构化执行清单，并结合 {{你的背景}} 给出第一步动作。`,
          safety_precheck: {verdict: "safe", risk_level: "safe_text", summary: "通过零 Token 静态安全预检。", categories: {shell_exec: [], sensitive_paths_creds: [], prompt_injection: []}, findings: [], external_urls: []},
          run_output_md: "## 试跑初稿预览（演示模式）\n\n- 已基于本条提炼可复用模板，填入你的背景即可定制重跑。",
          run_model: "demo-sandbox",
          user_context: "",
          error_message: "",
          source_hash: "demo-probe-" + itemId,
          notified_at: "",
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
          item_title: x.title,
          item_platform: x.platform,
          item_author: x.author || "",
          item_url: x.url,
        };
        demoActions.unshift(existing);
      } else if (existing && existing.status === "dismissed") {
        existing.status = existing.risk_level === "requires_confirm" ? "needs_confirm" : "ready";
      }
      const actions = demoItemActions(itemId);
      const counts = demoActionCounts();
      const data = {item_id: itemId, matched: !!existing, action: existing || null, actions, counts};
      return {data, meta: {layer: "push", operation: "probe_item", item_id: itemId, matched: !!existing, estimated_tokens: estimateTokens(data)}, hints: [{text: "单条探针扫描完成。", action: "get_action_queue", params: {status: "active", limit: 20}}]};
    }
    if (path.startsWith("/api/items/")) {
      const [, , , id, op] = path.split("/");
      const x = items.find(row => row.id === +id);
      if (op === "classify") {
        if (x.folder_locked && !body?.force) {
          return {item: summary(x), folder_id: x.folder_id || null, folder_slug: "", folder_name: "", confidence: null, reason: "folder_locked", model: "", skipped: true, changed: false};
        }
        const target = folders[0] || null;
        if (target) x.folder_id = target.id;
        x.classify_reason = "Demo 主题匹配";
        x.classify_confidence = 0.92;
        x.classified_at = new Date().toISOString();
        x.updated_at = x.classified_at;
        return {item: summary(x), folder_id: target?.id || null, folder_slug: target?.slug || "", folder_name: target?.name || "", confidence: 0.92, reason: x.classify_reason, model: "demo-cli", skipped: false, changed: !!target};
      }
      if (op === "retranscribe") {
        x.has_transcript = true;
        x.transcript_md = x.transcript_md || `# Transcript\n\n- \`[00:00]\` ${x.raw_text || x.summary || x.title}`;
        x.source_meta = {...(x.source_meta || {}), transcript_status: "full", transcript_method: "demo"};
        x.updated_at = new Date().toISOString();
        if (body?.restructure) {
          dispatch(`/api/items/${id}/structure`, "POST", {force: true});
        }
        return {item: summary(x), transcript_status: "full", retranscribed: true, restructured: !!body?.restructure};
      }
      if (op === "structure") {
        x.structured_md = `> **核心主线**：${x.title}\n\n## 要点整理\n\n${x.raw_text || x.summary || ""}`;
        x.structure_model = "demo-cli";
        x.structure_at = new Date().toISOString();
        x.updated_at = x.structure_at;
        const out = {item: summary(x), structured_md: x.structured_md, model: "demo-cli", latency_ms: 60};
        if (body?.include_judgment) {
          const fc = dispatch(`/api/items/${id}/fact-check`, "POST", {force: true});
          out.item = fc.item;
          out.judgment = fc.judgment;
          out.fact_check_md = fc.fact_check_md;
        }
        return out;
      }
      if (op === "fact-check" || op === "judgment") {
        x.judgment = {
          verdict_level: "mixed",
          verdict_label: "🟡 部分可信 · 需核实边界",
          confidence_summary: "核心路径清晰，演示模式下仅基于示例正文生成判断。",
          claims: [{claim: x.title, claim_type: "推理结论", rating: "需收窄", how_judged: "示例核查说明：需结合真实样本量复核边界条件。"}],
          logic_flaws: ["演示样例未提供外部对照组数据。"],
          actionable_takeaway: "先以小成本自测核心步骤。",
          status: "done",
          model_used: "demo-cli",
          error_text: "",
          checked_at: new Date().toISOString(),
        };
        x.fact_check_md = `## 结构化判断：${x.judgment.verdict_label}\n\n> ${x.judgment.confidence_summary}`;
        x.updated_at = x.judgment.checked_at;
        return {item: summary(x), judgment: x.judgment, fact_check_md: x.fact_check_md, model: "demo-cli", latency_ms: 55};
      }
      if (op === "storyboard") {
        x.storyboard_md = `> **片型判定**：模式A · 口播/录屏/动效干货片\n\n## 1. 制作形态与量化指标\n- 演示分镜，时长 ${x.duration_sec || 60}s。\n\n## 2. 前 5 秒逐秒镜头表\n| 秒数 | 景别与构图 | 画面主体与动作 | 字幕/包装 | 原话/音效 |\n| :--- | :--- | :--- | :--- | :--- |\n| 0–1s | 近景居中 | 主体开场定帧 | 大字标题 | 无音频证据 |\n`;
        x.storyboard_model = "demo-cli";
        x.storyboard_at = new Date().toISOString();
        x.updated_at = x.storyboard_at;
        return {item: summary(x), storyboard_md: x.storyboard_md, model: "demo-cli", latency_ms: 65};
      }
      if (op === "unfavorite" || op === "favorite") {
        const isFav = op === "favorite";
        x.is_favorite = isFav ? 1 : 0;
        x.deleted_at = isFav ? null : new Date().toISOString();
        x.updated_at = new Date().toISOString();
        return {item: summary(x), favorited: isFav, unfavorited: !isFav, deleted: !isFav};
      }
      if (op === "teardown") {
        if (hasTeardown(x) && body?.force === false) {
          return {item: summary(x), deconstruct_md: x.deconstruct_md, deconstruct_status: "done", model: x.teardown_model || "demo-cli", latency_ms: 0, skipped: true};
        }
        x.deconstruct_md = `# 爆款拆解｜${x.title}\n\n> **总导演判词**：\`值得精拆\` ｜ **胜负点**：开头直击痛点并用清单承接。\n\n## 1. 为什么爆？\n- 明确痛点与可执行步骤。\n`;
        x.deconstruct_status = "done";
        x.teardown_model = "demo-cli";
        x.teardown_at = new Date().toISOString();
        x.updated_at = x.teardown_at;
        return {item: summary(x), deconstruct_md: x.deconstruct_md, deconstruct_status: "done", model: "demo-cli", latency_ms: 88};
      }
      if (op === "prepare") {
        const source = x.raw_text;
        return {source_text: source, prompt: (prompts[x.content_route] || prompts.standard)[body.pattern] + source};
      }
      if (op === "save-result") {
        x.pattern = body.pattern;
        if (body.pattern === "fact_check") x.fact_check_md = body.content;
        else x.structured_md = body.content;
        if (body.export_skill) x.skill = {name: x.title, markdown: body.content};
      }
      if (method === "PATCH") {
        if ("source_link" in body) {
          x.source_meta = {...x.source_meta, source_link: body.source_link};
          return {item: summary(x)};
        }
        if ("is_favorite" in body && !("deleted" in body)) body.deleted = !body.is_favorite;
        if ("deleted" in body) {
          x.deleted_at = body.deleted ? new Date().toISOString() : null;
          x.is_favorite = body.deleted ? 0 : 1;
        }
        if ("folder_id" in body && !("folder_locked" in body)) x.folder_locked = 1;
        Object.assign(x, body);
      }
      if (method !== "GET") x.updated_at = new Date().toISOString();
      const outItem = summary(x);
      outItem.actions = demoItemActions(x.id);
      return {item: outItem, skill: x.skill};
    }
    const words = (q.q || "").toLowerCase().split(/\s+/).filter(Boolean);
    const authorFilter = q.author || q.creator || "";
    const result = items.map(x => summary(x, q.q || "")).filter(x => {
      if (!!x.deleted_at !== !!+q.deleted || (+q.unread && x.is_read) || (+q.has_skill && !x.skill)) return false;
      if (q.folder_id && +q.folder_id !== +(x.folder_id || 0)) return false;
      if (q.folder_slug && x.folder_slug !== q.folder_slug) return false;
      if (q.folder && !q.folder_id && !q.folder_slug) {
        if (/^\d+$/.test(q.folder)) {
          if (+q.folder !== +(x.folder_id || 0)) return false;
        } else if (x.folder_slug !== q.folder) {
          return false;
        }
      }
      if (q.classified === "yes" && !x.folder_id) return false;
      if (q.classified === "no" && x.folder_id) return false;
      if (q.teardown === "yes" && !x.has_teardown) return false;
      if (q.teardown === "no" && x.has_teardown) return false;
      if (q.platform && x.platform !== q.platform && platformKey(x.platform) !== q.platform) return false;
      if (q.x_type && q.x_type !== "all") {
        const types = Array.isArray(x.x_types) && x.x_types.length ? x.x_types : (x.x_content_type ? [x.x_content_type] : ["post"]);
        if (platformKey(x.platform) !== "x" || !types.includes(q.x_type)) return false;
      }
      if (authorFilter && x.author !== authorFilter) return false;
      if (q.stage && !({link: !x.has_source, source: x.has_source, skill: x.has_skill,
        analysis: x.has_structured || x.has_fact_check || x.has_deconstruct})[q.stage]) return false;
      const haystack = [x.title, x.raw_text, x.author, x.url, x.personal_note, x.tags, x.summary, x.structured_md,
        x.fact_check_md, x.deconstruct_md].join(" ").toLowerCase();
      return words.every(word => haystack.includes(word));
    });
    result.sort((a, b) => {
      if (q.sort === "unread_first") {
        const diff = (a.is_read ? 1 : 0) - (b.is_read ? 1 : 0);
        return diff !== 0 ? diff : b.updated_at.localeCompare(a.updated_at);
      }
      if (q.sort === "title") return a.title.localeCompare(b.title);
      if (q.sort === "updated") return b.updated_at.localeCompare(a.updated_at);
      return a.created_at.localeCompare(b.created_at) * (q.sort === "oldest" ? 1 : -1);
    });
    if (path === "/api/creators") {
      const groups = new Map();
      for (const x of result) {
        if (!x.author) continue;
        const key = JSON.stringify([x.platform, x.author]);
        const g = groups.get(key) || {platform: x.platform, author: x.author, item_count: 0, unread_count: 0, latest_at: ""};
        g.item_count++;
        if (!x.is_read) g.unread_count++;
        if (g.latest_at < x.created_at) g.latest_at = x.created_at;
        groups.set(key, g);
      }
      return {creators: [...groups.values()].sort((a, b) => b.item_count - a.item_count || b.latest_at.localeCompare(a.latest_at))};
    }
    const creatorWorksMatch = path.match(/^\/api\/creators\/([^/]+)\/works$/);
    if (creatorWorksMatch) {
      const creatorName = decodeURIComponent(creatorWorksMatch[1]);
      const rawPlatFilter = (q.platform || "").trim().toLowerCase();
      const platFilter = rawPlatFilter === "all" ? "" : rawPlatFilter;
      const sortBy = String(q.sort || "newest").toLowerCase();
      const lim = Math.min(100, Math.max(1, +(q.limit || 30)));
      const matched = items.filter(x => !x.deleted_at && x.author === creatorName && (!platFilter || x.platform.toLowerCase() === platFilter))
        .map(x => summary(x));
      const favCount = matched.filter(x => x.is_favorite !== 0).length;
      const rc = demoRadarCreators.find(c => c.nickname.toLowerCase() === creatorName.toLowerCase() && (!platFilter || c.platform === platFilter));
      const rVids = rc ? demoRadarVideos.filter(v => v.creator_key === rc.creator_key) : [];
      const ratios = rVids.map(v => Number(v.score_ratio || 0)).filter(n => n > 0);
      const maxR = ratios.length ? Math.round(Math.max(...ratios) * 100) / 100 : null;
      const avgR = ratios.length ? Math.round((ratios.reduce((a, b) => a + b, 0) / ratios.length) * 100) / 100 : null;
      if (sortBy === "ratio") matched.sort((a, b) => (b.score_ratio || 0) - (a.score_ratio || 0));
      else if (sortBy === "likes") matched.sort((a, b) => (b.likes || 0) - (a.likes || 0));
      else matched.sort((a, b) => b.created_at.localeCompare(a.created_at));
      const platOut = rc?.platform || platFilter || matched[0]?.platform || "web";
      const fans = Number(rc?.current_fans || 0);
      const follows = Number(rc?.follows_count || 0);
      const likes = Number(rc?.total_likes || 0);
      const profile = {
        creator_key: rc?.creator_key || "",
        author: rc?.nickname || creatorName,
        nickname: rc?.nickname || creatorName,
        platform: platOut,
        bio: rc?.bio || "",
        profile_url: rc?.profile_url || "",
        has_radar_profile: !!rc,
        current_fans: fans,
        follower_count: fans > 0 ? fans : null,
        follows_count: follows,
        following_count: follows > 0 ? follows : null,
        total_likes: likes,
        total_favorited: (likes > 0 && ["douyin", "bilibili", "xiaohongshu"].includes(platOut)) ? likes : null,
        likes_label_kind: platOut === "xiaohongshu" ? "likes_collects" : "likes",
        works_count: Math.max(Number(rc?.works_count || 0), matched.length),
        work_count: Math.max(Number(rc?.works_count || 0), matched.length),
        favorite_count: favCount,
        viral_count: matched.filter(x => Number(x.score_ratio || 0) >= 3.0 || (x.likes || 0) >= 5000 || (x.collects || 0) >= 2000).length,
        viral_multiplier: maxR,
        max_score_ratio: maxR,
        avg_score_ratio: avgR,
      };
      return {
        ...profile,
        works_30d_count: Math.min(matched.length, lim),
        viral_count_30d: profile.viral_count,
        recent_works: matched.slice(0, lim),
        sort: sortBy,
        profile,
      };
    }
    if (path === "/api/items") return {items: result.slice(+q.offset || 0, (+q.offset || 0) + (+q.limit || 24)), total: result.length};
    throw Error("Unknown demo operation");
  }
  return dispatch;
}
