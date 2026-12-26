# iClip — ClipBrain (formerly FavBrain)

面向 macOS、Windows 与 Linux 的本地优先（Local-First）AI 知识与内容工作台。把收藏的视频、播客、文章、GitHub 仓库和笔记整理成可秒搜的洞见与下次能直接复用的 **`SKILL.md`**——左边看原文、拆解与软广线索，右边写下自己的判断。

**路径 A · 纯 Skill**　把 [SKILL.md](skills/clipbrain/SKILL.md) 交给常用 AI，再贴一篇文章或逐字稿即可。也可直接复制[中文提示词](skills/clipbrain/references/quick-prompt-cn.md)。

**路径 B · 30 秒体验**　发布后运行 `uvx clipbrain try`，本仓源码体验运行 `uvx --from . clipbrain try`。

[English](README.md) · [离线演示](docs/demo/index.html) · [进阶指南](docs/guide.md) · [Good First Issue](CONTRIBUTING.md#good-first-issue)

**0 Docker · Host-First 0 Paid API Key · 免费本地 Whisper · Python 3.11+（零核心依赖） · MIT**

Web 与独立 Mac 桌面端（`iClip`）共用同一套界面（`favbrain/web/`）与核心引擎（`favbrain/`）；`iClip` 默认使用独立隔离本地库，CLI 与普通 Web 维持原有选库规则。

![ClipBrain 收藏库，可按来源平台、目录和博主筛选](docs/assets/clipbrain-library-zh.png)

## v0.4.0 核心亮点

- **四大一级工作区**　**收藏夹**（跨平台阅读、2×2 目录、作者主页、回收站）、**爆款雷达**（对标博主、爆款作品、粉丝单调排序、一键收入收藏）、**知识分层**（LOD 0/1/2 渐进式披露与「推 · 行动收件箱」）、**历史会话**（跨条目多轮 AI 对话与一键摘录回写笔记）。
- **未收藏爆款作品直接记笔记与 AI 对话**　无需污染收藏夹，即可直接在雷达作品上写笔记、多轮追问 AI、转写、精读或爆款拆解；点击「收入收藏」时无损合并笔记并迁移全部会话（零重复）。
- **全局统一搜索与中英混排召回**　顶栏搜索贯通博主、爆款雷达与收藏库，支持键盘上下键切换、中英混排匹配，并修复中文输入法组词丢字（WKWebView / macOS / Windows）。
- **可视化等待队列抽屉**　顶栏状态胶囊、卡片实时徽标与右侧抽屉，展示真实步骤、耗时、排队顺位（`#1/#2/...`）、人话失败原因，支持优先置顶、安全取消排队（不删条目）、单条/全部重试与清空已完成。
- **多证据 `viral_teardown` 与口播节奏指标**　自动预计算开头语速与 CPM（估算值诚实标注），在使用支持视觉的本机 AI CLI 时以 `data_dir` 相对路径喂入本地封面与关键帧。
- **6 个内置只读同步源 + 跨进程单写者锁**　抖音、小红书、B 站、X、GitHub 与公开/不列出 YouTube 播放列表（优先提取章节字幕，长播客不下载大视频）。支持授权失效自动解冻（校验 `owner_digest` 一致）与 POSIX `fcntl` / Windows `msvcrt` 跨进程单写者协调。
- **左下角离线双文档与源码索引**　内置《软件说明》与《开发文档》，支持搜索、章节跳转、经构建校验的源码行号与公开 Prompt 目录，断网也能查阅。

## 从收藏到复用

1. 点「添加链接」，或把「设置 → 数据与高级 → 书签栏剪藏」中的链接拖到浏览器书签栏。点击书签后先回到本机核对网址，确认再入库。
2. 打开作品，切换原文、结构化拆解和 `SKILL.md`。选 `fact_check`，让宿主区分可验证事实、作者观点和潜在推广。
3. 点「复制提示词」，发给已有的豆包、WorkBuddy、Claude 或 Cursor，再把 Markdown 回复粘回「粘贴 AI 回复」。
4. 遇到值得复用的步骤，选 `skill_distill` 生成技能。安装前请核对步骤。个人笔记独立自动保存，写回 AI 结果不会覆盖笔记。

![双栏阅读器，左侧核对拆解，右侧独立保存笔记](docs/assets/clipbrain-reader-zh.png)

想先看看效果？下载[单文件 Demo](docs/demo/index.html) 直接用浏览器打开即可。可搜索「小红书干货」、预览提示词、试写笔记。全程不外发请求，刷新还原示例。

## 搬入旧收藏

打开「设置 → 数据与高级 → 导入收藏」，或在终端运行对应命令。离线导入会按网址去重，保留库中已有内容和笔记。

```sh
clipbrain import-pocket pocket.csv
clipbrain import-omnivore export.zip
clipbrain import-bookmarks bookmarks.html
```

也支持 Pocket HTML、Omnivore JSON 和 Chrome、Safari、Edge、Firefox 导出的标准书签 HTML。详见[导入范围和上限](docs/guide.md#imports)。

## 四款工具怎么选

| iClip / ClipBrain | [Karakeep](https://karakeep.com/llms.txt) | [Readwise Reader](https://readwise.io/read) | [Obsidian Clipper](https://obsidian.md/help/web-clipper) |
|---|---|---|---|
| 本机运行，Web 与 Mac 单源 | 自托管或托管服务 | 云端阅读应用 | Obsidian 浏览器扩展 |
| SQLite 检索、雷达、队列与 Markdown 导出 | 链接、文件和清单检索 | 阅读队列与高亮 | 直接保存到笔记库 |
| 复用宿主 AI，软广排雷，生成 `SKILL.md` | AI 标签与摘要 | Ghostreader 与批注 | 自定义剪藏模板 |

## 新手常见问题

**怎样建立自己的库？** `uvx clipbrain try` 会打开独立的双语示例库。要用自己的库，请在源码目录的 Python 3.11+ 虚拟环境里运行：

```sh
python -m pip install .
clipbrain doctor
clipbrain serve --open
```

浏览器默认打开 `http://127.0.0.1:8765`。Mac 用户可安装 `python -m pip install ".[desktop]"` 后运行 `clipbrain desktop`。Windows、Linux 与 macOS 共用同一套核心 CLI、Web 界面与单测门禁。

**升级会找不到旧库吗？** 新用户默认用 `~/.clipbrain`。只有旧目录 `~/.favbrain` 时会原地复用。原来的 `favbrain` 命令和 Python 导入路径继续有效。升级前建议备份整个目录。

**哪些操作需要联网？** 文件导入、搜索、记笔记和离线双文档都可断网使用。读取公开网页、下载媒体和首次获取 Whisper 权重需要联网。只把愿意分享的内容发给 AI 宿主。启动无需登录或配置 [.env](.env.example)。

**怎么接入 Agent？** 在「设置 → 数据与高级 → 开发者工具」复制只读 MCP 配置，或运行 `clipbrain mcp-config --client claude`。需要写入时再[显式授权](docs/guide.md#host-first)。内置模板含 `extract_wisdom`、`viral_teardown`、`fact_check` 与 `skill_distill`。知识分层与雷达 MCP 统一使用 `{data, meta, hints}` 物理隔离防注入。

**常用命令：** `clipbrain queue`（含 `--retry-failed`）、`clipbrain radar-import-sqlite --source <path>`、`clipbrain radar-migrate-history --source <path> [--dry-run]`，本地接口含 `/api/patterns`、`/api/queue`、`/api/queue/process`、`/api/search`、`/api/radar/overview`。

## 参与贡献

[Good First Issue](CONTRIBUTING.md#good-first-issue) 从一份自定义 Pattern 开始，附上脱敏示例与可检查的预期输出。欢迎[反馈问题](https://github.com/woshiniudunisaac/iClip/issues)。代码采用 [MIT 协议](LICENSE)。
