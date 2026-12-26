# AGENTS.md — ClipBrain (`iClip`) Engineering Rules

> ClipBrain 开源仓库（Upstream SSOT）的工程边界、模块架构、遥测契约与 macOS 单入口打包规范。

## 1. 仓库定位（Upstream SSOT）与四一级模块架构

- **唯一公共上游**：ClipBrain 是对外公开发行的唯一 **Upstream SSOT**（Open-Core 公共核心）。
- **核心组成**：兼容包 `favbrain/` 提供 Python 3.11+ 零第三方核心依赖的 CLI / MCP / Web 核心；可选 `favbrain/mac_window.py` 原生 macOS 薄壳共用 `favbrain/web/` 单一真相源。
- **跨平台纯净**：所有新增代码与文档必须开箱即用，兼容 macOS / Linux / Windows，路径与配置统一经参数或环境变量注入。
- **四一级同级模块（Scheme A）**：
  1. **收藏夹（Favorites / `iclip-favorites`）**：跨平台收藏入库、正文/逐字稿/关键帧精读、个人笔记、目录/创作者/回收站与 Host-First 分析闭环。
  2. **爆款雷达（Viral Radar / `iclip-radar`）**：关注创作者与爆款作品只读视图、严格单调粉丝排序、历史拆解/跨库引用溯源与一键收入收藏夹（与收藏夹共用统一卡片与详情阅读器）。
  3. **知识分层（Knowledge Layers / `iclip-layers`）**：LOD 0/1/2 渐进式披露与 Push Action Inbox（零 Token 扫描、防注入 `{data, meta, hints}` 隔离信封、纯文本无工具沙盒、高风险 Skill 强制人工确认）。
  4. **历史会话（Chat History / `iclip-sessions`）**：跨条目持久化多轮 AI 对话记录、全局会话检索与一键摘录回写个人笔记。

## 2. Open-Core 同源与洁癖红线

- **零私人残留**：严禁写入任何个人本机绝对路径、用户名、个人账号/Cookie/Token，或私有工作台与专属本地服务依赖。
- **内置通用只读连接器边界**：Core 内置 6 个通用只读平台连接器（抖音、小红书、B 站、X、GitHub、YouTube），供所有用户开箱接入收藏夹、订阅列表或公开单条导入；所有连接器严格遵守只读原则、零写操作、零验证码绕过、零个人凭据入仓；用户个人登录态与运行锁一律保存在用户本机隔离目录中，绝不写入仓库或打包产物。
- **合规安全底线**：保留 `favbrain.security` SSRF 防护、路径穿越防护、库目录隔离守卫（`validate_iclip_data_dir()`）、Web CSP 零内联脚本/样式与参数化 SQL。
- **Extension Points 解耦**：创作拆解、Skill 蒸馏、私域工作台联动等增值或个人定制能力留在外部插件 / **Downstream** 扩展端，通过标准 **Plugin / CLI / JSON / MCP** 接口外挂，严禁硬编码进 ClipBrain 核心。
- **单向流转防 Fork Drift**：通用修复与核心能力一律先在 ClipBrain（Upstream）落地并验证，再单向同步至下游自用端；严禁公版与自用端两边各自复制改写核心逻辑。

## 3. 本地 `usage_telemetry.jsonl` 契约（Open-Core Local-Only NDJSON v1）

- **存储与轮转**：默认写入 `<data_dir>/usage_telemetry.jsonl`（可用 `CLIPBRAIN_TELEMETRY_LOG` 覆盖、`CLIPBRAIN_TELEMETRY_DISABLED=1` 关闭），文件权限 `0o600`，单文件达 5 MiB 时原子单备份轮转为 `.1`，拒绝符号链接；只读模式与探针请求（`x-health-check` / `x-workbench-probe` / `x-probe` 请求头，或 `probe` / `healthcheck` / `bot` / `crawler` 来源）自动跳过，写入 fail-open 不阻塞主流程。
- **零网络与零内容采集**：仅写本地文件、零外发、不写 SQLite；仅允许记录 4 个规范一级模块 `page_id`（`iclip-favorites` / `iclip-radar` / `iclip-layers` / `iclip-sessions`）、动作事件名及脱敏枚举/计数元数据；严禁采集任何正文、逐字稿、笔记、URL、查询词、本地路径或凭据字段（由 `SENSITIVE_KEY_SUBSTRINGS` 强制剥离）。
- **HTTP 入口与限流去重**：`POST /api/telemetry/page-view`（30s 去重）与 `POST /api/telemetry/event`（2s 去重），请求体上限 64 KiB。

## 4. Mac App 打包唯一入口与旧入口清零规范

- **全机唯一规范入口**：默认仅保留 `~/Applications/iClip.app`（或显式指定的单一路径），严禁在仓库 `dist/`、worktree 或备份目录残留未压缩裸 `.app`。
- **换装 4 步收口（`scripts/build_desktop.py --install` 或 `--install-only`）**：
  1. **旧包必压 `.tar.gz`**：覆盖前将既有已安装 `iClip.app` 原子打包为时间戳 `.tar.gz` 归档存入独立备份目录（默认 `~/Library/Application Support/io.github.woshiniudunisaac.iclip.backups/`），严禁留存裸 `.app` 目录或写入受保护的数据目录内部。
  2. **暂存验签再原子换装**：将新包暂存至目标同级隐藏目录并执行 `codesign --verify --deep --strict` 校验，通过后再原子替换目标 `.app`（失败自动回滚，不动既有已安装应用）。
  3. **装完必清构建产物**：默认删除 `dist/iClip.app`、PyInstaller 伴随目录 `dist/iClip` 及临时 `build/` 目录（仅排查调试时可传 `--keep-dist-app`，排查结束后必须立即清理）。
  4. **LaunchServices 注销旧路径 + 全机单入口校验**：调用 `cleanup_launch_services_entries(...)` 执行 `lsregister -u` 注销本次 `dist/iClip.app`、临时构建路径、非规范位置（规范路径为 `~/Applications/iClip.app` 时注销 `/Applications/iClip.app`，反向亦然）及 `lsregister -dump` 发现的幽灵条目，再执行 `lsregister -f <installed_app>` 并校验 `io.github.woshiniudunisaac.iclip` 全机仅注册唯一入口（非 macOS 优雅跳过）。

## 5. 验证与提交纪律

- **全量 Python 单测**：`python3 -W default -m unittest discover -s tests -v`（必须零失败、零错误）。
- **静态隐私与洁癖扫描（必须 0 命中）**：确保通过 `.github/workflows/ci.yml` 同款 5 项 `git grep` 静态扫描（历史项目名、个人绝对路径、密钥占位符、私有平台/服务词、文档本地模型说明）以及 `favbrain/web/` CSP 与零外链检查。
- **离屏无打扰 E2E 门禁**：涉及 UI / 桌面端 / 遥测 / 核心链路且构建了新包时，执行 `python3 scripts/verify_iclip_e2e_headless.py --app-bin <path/to/iClip.app/Contents/MacOS/iClip>`（隔离临时 `--home`，零占屏）；改动 `favbrain/web/` 时同步运行 `python3 scripts/build_demo.py`。
- **显式原子提交**：仅显式 `git add <本轮改动文件>`，保持仓内规范匿名作者身份，按原子语义前缀（`feat` / `fix` / `docs` / `refactor` / `test` / `chore`）完成本地提交。
- **敏感与大文件禁区**：绝不提交密钥、`.env`、`.sqlite3` 数据库、私有导出数据或 `.app` / `.zip` 构建产物。
- **分支与推送边界**：未经明确指令，严禁执行 `git push`，严禁改动无关分支或并行工作树。

## 6. 协作参考

- 安全规范与 PR 流程同步遵循仓库根目录 `CONTRIBUTING.md`；桌面端隔离与构建细则见 `docs/iclip-mac.md` 与 `docs/guide.md`。公版工程边界以本文件为准。

## 7. 左下角双文档随功能维护

- **改动前**在 `docs/开发文档.md` 写目标、用户路径、范围、前后端设计、数据与接口、依赖、脚本及 Prompt 变化、验收和回退。把已实现、计划中、待验证分开。保留上游文档路径、外部共享软链接及既有 PRD 和前后端材料，不在共享目录维护副本。
- **交付时**更新 `docs/产品文档.md` 的软件说明、按钮、自动与手动触发、产物、失败恢复、隐私与更新日期。保留功能 F、历史差距 G、验收 T 编号与旧入口。每个 F 章节留一个「它是怎么工作的」折叠块。UI、API、任务、模型、脚本或 Prompt 有变化时，同步检查两篇与 `scripts/build_doc_index.py` 的来源登记。仅允许公开默认定义和合成变量。
- **生成与校验**依次运行 `python scripts/build_doc_index.py --write`、`python scripts/build_doc_index.py` 和 `python scripts/build_demo.py`。检查覆盖数、排除原因与差异，连同生成的 `docs/文档索引.json` 及演示一起提交。禁止手改生成物或复制第二套模板。CI、wheel 与桌面构建检查同一份索引。Mac 构建签名前逐字节核对三份资源，离屏验收覆盖两个入口、键盘、窄窗、复制与草稿恢复。
- **入口与路由回归**　变更阅读器、脚本或 Prompt 时运行 `python -m unittest tests.test_offline_docs tests.test_doc_routes tests.test_demo -v`。在发布验收环境设置 `ICLIP_REQUIRE_DOC_BROWSER=1` 和可用的 `ICLIP_E2E_CHROMIUM`，不能将跳过当成通过。演示只用经校验的根目录文档。C33/C35 保留真实入口点击，C36 逐条独立比对源码、可见内容、提交给模拟剪贴板的值与拒绝后的手选内容。静态索引不能替代运行时断言。
