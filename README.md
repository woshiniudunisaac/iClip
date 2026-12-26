# iClip — ClipBrain (formerly FavBrain)

Local-first AI knowledge & content workbench for macOS, Windows, and Linux. Turn saved videos, podcasts, articles, GitHub repos, and notes into searchable insights and reusable **`SKILL.md`** files — while keeping your source, hidden-ad checks, and personal notes side by side.

**Path A · Pure Skill** — Open [SKILL.md](skills/clipbrain/SKILL.md) in your AI host and feed it any article or transcript. No install.

**Path B · 30-second tour** — Run `uvx clipbrain try` once published, or `uvx --from . clipbrain try` from this checkout.

[简体中文](README.zh-CN.md) · [Offline demo](docs/demo/index.html) · [Guide](docs/guide.md) · [Good First Issue](CONTRIBUTING.md#good-first-issue)

**0 Docker · Host-First, 0 Paid API Keys · Free local Whisper · Python 3.11+ (zero core deps) · MIT**

The Web app and the standalone macOS desktop app (`iClip`) share one UI (`favbrain/web/`) and one core engine (`favbrain/`). `iClip` defaults to its own isolated local library while `clipbrain`/`favbrain` CLI and Web keep their existing library rules.

![Six synthetic clips in ClipBrain, with source filters and a skill library](docs/assets/clipbrain-library.png)

## What's new in v0.4.0

- **Four top-level workspaces** — **Favorites** (cross-platform reading, 2×2 folders, creator profiles, trash), **Viral Radar** (benchmark creators, breakout works, follower sorting & one-click clipping), **Knowledge Layers** (LOD 0/1/2 progressive disclosure + Push Action Inbox), and **Chat History** (cross-item multi-turn AI conversations with one-click excerpt-to-note).
- **Direct notes & AI chat on unclipped radar works** — Take notes, run multi-turn AI chat, retranscribe, structure, or teardown viral radar works directly without polluting Favorites. Clicking **Save to library** merges notes and migrates chat sessions seamlessly with zero duplicates.
- **Unified global search & CJK+ASCII recall** — Search creators, radar works, and saved clips from the top bar with keyboard navigation, mixed CJK/English matching, and IME composition protection (no dropped characters in WKWebView/macOS/Windows).
- **Visual waiting queue drawer** — Top-bar pill, per-card badges, and a right-hand drawer showing real step progress, elapsed time, queue position (`#1/#2/...`), human-readable failure hints, prioritize, safe cancel (keeps your items), retry, and clear recent.
- **Multi-evidence `viral_teardown` & spoken rhythm metrics** — Precomputes opening pacing and CPM honestly (clearly marking estimates) and feeds local cover/keyframe paths cleanly inside `data_dir` when using a vision-capable local AI CLI.
- **6 built-in read-only connectors + cross-process single-writer locks** — Douyin, Xiaohongshu, Bilibili, X, GitHub Stars, and Public/Unlisted YouTube Playlists (`youtube-playlist-ro` with chaptered subtitles to avoid downloading huge podcast videos). Includes auth auto-unfreeze (owner-digest verified) and POSIX `fcntl` / Windows `msvcrt` single-writer locks.
- **Offline dual documentation & verified source index** — Open **Docs** in the bottom-left corner for both the Software Guide and Developer Guide with live search, verified source line links, and public Prompt catalog — 100% offline.

## From one clip to a skill

1. Choose **Add link**, or drag **Save to ClipBrain** to your bookmarks bar. The bookmark opens a local confirmation page so you can review the URL before saving.
2. Open any clip. Switch between **Source**, **Analysis**, and **SKILL.md**. Pick `fact_check` to separate verifiable claims from opinions and spot sponsorship signals.
3. Select **Copy prompt**. Paste it into your existing chat with Claude, Cursor, WorkBuddy, or another host. Bring the Markdown reply back via **Paste AI Result**.
4. Use `skill_distill` for repeatable workflows. Review the generated steps before installing the skill. Personal notes autosave independently.

![The reader separates the source and AI analysis from your notes](docs/assets/clipbrain-reader.png)

Prefer a test drive? Download [the single demo file](docs/demo/index.html) and open it directly. Search the bilingual examples, inspect prompts, and try editing notes with zero outbound requests. Reload to reset.

## Bring your library

**Settings → Data & advanced → Import a library** and the CLI share the same offline importers. Existing URLs preserve their original content and notes.

```sh
clipbrain import-pocket pocket.csv
clipbrain import-omnivore export.zip
clipbrain import-bookmarks bookmarks.html
```

Pocket HTML, Omnivore JSON, and Netscape browser bookmark exports also work. See [limits and file formats](docs/guide.md#imports).

## Pick your workflow

| iClip / ClipBrain | [Karakeep](https://karakeep.com/llms.txt) | [Readwise Reader](https://readwise.io/read) | [Obsidian Clipper](https://obsidian.md/help/web-clipper) |
|---|---|---|---|
| Local Python app, Web and Mac | Self-hosted or managed bookmark service | Hosted reading app | Browser extension for Obsidian |
| SQLite search, radar, queue and Markdown exports | Searchable links, files and lists | Reading queue and highlights | Markdown notes in your vault |
| Host-First prompts, hidden-ad review and `SKILL.md` | AI tags and summaries | Ghostreader and annotations | Customizable clipping templates |

## Beginner Quick-Start & FAQ

**How do I start my own library?** Run `uvx clipbrain try` for an isolated bilingual sample library. For your own clips, install from source inside a Python 3.11+ virtual environment:

```sh
python -m pip install .
clipbrain doctor
clipbrain serve --open
```

The browser connects to `http://127.0.0.1:8765`. For a native Mac window, install `python -m pip install ".[desktop]"` and run `clipbrain desktop`. Windows, Linux, and macOS share the same core CLI, Web UI, and test suite.

**Where did my old data go?** The default library is `~/.clipbrain`. If only `~/.favbrain` exists, ClipBrain continues using it in place. The `favbrain` command and Python package imports remain supported. Back up the whole directory before upgrading.

**What goes online?** File imports, searches, notes, and offline docs work without network access. Fetching public pages, downloading media, or initial Whisper weights requires a connection. Only share content you are comfortable sending to your chosen AI host. No login or [.env](.env.example) is required to start.

**How do I connect an agent?** Run `clipbrain mcp-config --client claude` or copy the read-only config from **Settings → Data & advanced → Developer tools**. [Enable writes explicitly](docs/guide.md#host-first) for capture and write-back. Built-in patterns include `extract_wisdom`, `viral_teardown`, `fact_check`, and `skill_distill`. All MCP layer/radar responses isolate untrusted `data` from deterministic `hints` (`{data, meta, hints}`).

**Key commands:** `clipbrain queue` (with `--retry-failed`), `clipbrain radar-import-sqlite --source <path>`, `clipbrain radar-migrate-history --source <path> [--dry-run]`, and local HTTP routes `/api/patterns`, `/api/queue`, `/api/queue/process`, `/api/search`, `/api/radar/overview`.

## Contribute

A great [Good First Issue](CONTRIBUTING.md#good-first-issue) is a custom Pattern with one anonymized example and a checkable output. [Report an issue](https://github.com/woshiniudunisaac/iClip/issues) or read the [MIT license](LICENSE).
