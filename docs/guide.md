# ClipBrain guide · 进阶指南

## Install and upgrade

Use Python 3.11 or newer with SQLite FTS5. In a checkout, create an isolated environment with `python -m venv .venv`. Activate it with `source .venv/bin/activate` on macOS/Linux or `.venv\Scripts\Activate.ps1` in Windows PowerShell. Then run `python -m pip install .`.

The distribution is named `clipbrain`. Both `clipbrain` and `favbrain` run `favbrain.cli:main`. Existing `import favbrain` and `python -m favbrain` calls keep working. Avoid installing the old and new distributions together because they own the same module. A fresh virtual environment can use the existing library.

| Library choice | Behavior |
|---|---|
| `clipbrain --home PATH serve` | Explicit directory, also accepted as `--data-dir` |
| `CLIPBRAIN_HOME` or `CLIPBRAIN_DATA_DIR` | Overrides the legacy `FAVBRAIN_HOME` and `FAVBRAIN_DATA_DIR` settings |
| No overrides | Use `~/.clipbrain`, or the existing `~/.favbrain` when the new directory is absent |
| `clipbrain try` | Isolated `demo/` subdirectory with synthetic fixtures, separate from `serve` and `desktop` |

Close running processes and back up the entire directory before an upgrade. The original `favbrain.sqlite3` filename is intentional. Writable startup upgrades the schema in place. Read-only MCP can read an older library without rewriting it. When both directories exist, specify `--home` to select the older one. ClipBrain never merges libraries automatically.

- `archive/notes/personal/<id>.md` stores your own note. Editing the note in ClipBrain replaces this file. Changes made in an external editor are not imported automatically.
- Analysis lives in `archive/notes/`. Transcripts use `archive/transcripts/<id>.md.gz` and skills use `skills/<slug>/SKILL.md`.
- New libraries start unfiled. Existing folder assignments are preserved. Manual moves lock the assignment against later classification. Removing a custom folder leaves its clips unfiled.
- **Recently removed** hides items from search, creators, queue and active skills. Restore returns the same item. Confirming **Empty trash** deletes the removed records, managed notes, transcripts and linked local skills. Copies exported outside the library and backups are independent.

## Web and desktop

`clipbrain serve --open` opens the local browser. Use `--port 0` for a free port or choose a stable port for the bookmarklet. Open **Settings → Data & advanced → Bookmarks bar**. Drag **Save to ClipBrain** to the bookmarks bar. It strips the source fragment and opens a confirmation page. Review URLs including their query parameters before saving. Some sites restrict bookmarklets.

```sh
python -m pip install ".[desktop]"
clipbrain desktop
clipbrain desktop --home ./test-library
```

The Mac shell opens a private pywebview window on a random loopback port as **iClip** (`iClip by Isaac`), using an isolated local library (`~/Library/Application Support/io.github.woshiniudunisaac.iclip/`) with a pre-storage legacy library guard so legacy Preview or CLI databases are never mutated automatically. The CLI, MCP, and browser continue to share the same core and paths. Reload to see changes made by another client. A bookmarklet created on a random port is only useful for that session.

To build an app from a checkout on macOS, install the desktop extra and PyInstaller in the same environment, then run `python scripts/build_desktop.py`. The output is `dist/iClip.app` with bundle ID `io.github.woshiniudunisaac.iclip` (uses optional local codesigning configured via `MACOS_CODESIGN_*` or `~/.config/macos-codesign/config.env`, falling back cleanly to ad-hoc `-`; Apple Developer ID signing and notarization are separate release steps). See [docs/iclip-mac.md](iclip-mac.md) for details.

Use **⌘/Ctrl + N** to add a link, **⌘/Ctrl + F** or **/** to search, **⌘/Ctrl + S** to save the note, and **Esc** to close. Browsers may reserve their own shortcuts. Buttons provide equivalent controls. On a narrow screen, open **My notes** in the tab row.

## Settings

The sidebar opens one dialog. **Source sync** manages connections, history and schedules. **AI & Prompts** contains local tool settings (supporting per-task `task_models`, `use_stdin=false` / `{prompt_file}` custom CLIs, and opt-in `allow_custom_toolless` + validated `toolless_args`), automation and seven editable core templates (with 4-state source badges highlighting when a custom override shadows a plugin default). Expand **More templates** for additional built-in and custom patterns. **Data & advanced** groups file imports, the bookmarklet, read-only MCP configuration, theme and library information. The offline demo only offers simulated operations.

Home paths appear as `~/…`. The web client requests the full read-only configuration from `GET /api/mcp-config` only when you choose **Copy MCP config**. It contains local paths. Keep the clipboard and any manual copy window off screen while recording.

## Imports

| Command | Supported offline files |
|---|---|
| `clipbrain import-pocket PATH` | CSV with `url`, `title`, `time_added`, `tags` and optional `status`, or HTML with anchor attributes |
| `clipbrain import-omnivore PATH` | JSON records or a ZIP of metadata JSON and matching article bodies. Labels become tags. Notes, highlighted quotations and annotations are kept apart from the source. |
| `clipbrain import-bookmarks PATH` | Netscape HTML from Chrome, Safari, Edge or Firefox |

All three accept UTF-8 with or without BOM. The maximum input is 32 MiB. Omnivore JSON and individual ZIP members are limited to 4 MiB, with 32 MiB expanded overall and at most 10,000 entries. Use standard unencrypted stored or deflated ZIPs. Unsupported files, missing bodies or unavailable source fields cannot be reconstructed. ZIP files are read in memory. Traversal paths and symlinks are rejected.

Only HTTP(S) links are imported. Matching canonical URLs are skipped, including recently removed items. The same importers back the Web upload. An HTTP request cannot choose a file from your disk.

Other sources include `import-x`, `import-douyin-json`, `import-markdown` and `import-inbox`. `import-github --limit 100` uses the authorized GitHub CLI. Add `--fetch-readme` to request public README content. For login-gated sources, supply text or an export you have permission to use.

## Host-First

```sh
clipbrain add https://example.org/article --queue --pattern fact_check
clipbrain queue
clipbrain prepare 1 --pattern fact_check
clipbrain save-result 1 --pattern fact_check --content-file reply.md
clipbrain search "knowledge" --json
```

Use the ID returned by capture. Give your AI host only the material you intend to share and save its Markdown in `reply.md`. For automation, use `prepare --json` and `save-result --stdin`. The Web reader provides the same loop with copy and paste. Host-First itself never calls a model provider. AI-generated claims and instructions still need review.

| Pattern | Result |
|---|---|
| `default` | Structured summary and source-specific checks |
| `extract_wisdom` | Ideas and actionable insights |
| `viral_teardown` | Hooks, pacing and structure |
| `fact_check` | Evidence gaps, opinions and promotional claims |
| `skill_distill` | Reusable agent instructions and a verification checklist |

`clipbrain mcp-config --client claude` prints a read-only configuration. Other clients include `cursor`, `workbuddy` and `codex` (with optional `--toml`). Add `--allow-write` only when you want the host to capture or change local data. The stdio server starts with `clipbrain mcp`. Common tools include `get_library_head`, `recall_for_task`, `read_item_slice` (LOD 0/1/2 layered disclosure with physically separated `{data, meta, hints}` envelopes), `get_radar_overview` & `search_radar_videos` (read-only Viral Radar overview and viral video search with anti-injection `{data, meta, hints}` envelopes), `list_item_chats` & `get_item_chat` (read-only Personal Notes AI chat sessions and multi-turn messages), `get_action_queue` (read-only Push Action Inbox), `scan_actionable_items` & `run_action_item` (`--allow-write`, fail-closed static safety precheck + toolless text sandbox for pure-text Prompts; Skills never auto-executed), `search_stashes`, `get_stash_detail`, `add_stash`, `prepare_for_host` and `save_host_analysis`. Skill resources use `clipbrain://skills/<slug>`. Legacy resource URLs remain readable.

**Local media & YouTube long podcasts.** Install FFmpeg and the optional `video` and `transcribe` extras for supported public media. Prefer available subtitles. For YouTube videos and 2h+ podcasts, the built-in `youtube-playlist-ro` connector syncs Public or Unlisted playlists (zero cookies; `yt-dlp --flat-playlist` with official Atom RSS fallback, rejecting private `WL`/`LL` lists), extracts manual official subtitles before auto captions (`zh-Hans`, `zh-CN`, `zh-Hant`, `zh`, `en-US`, `en`) using `--skip-download`, aligns cues into `## [MM:SS]` chapters, and never downloads remote YouTube video/audio files or runs Whisper once valid subtitles (>=80 spoken chars) are present. Remote YouTube keyframe downloads are skipped to protect local SSD space, and chaptered multi-chunk structuring covers long podcasts without truncation. For other videos without subtitles, the local Whisper fallback processes five-minute chunks and can download model weights on first use. Use `faster-whisper` on Windows/Linux or the `apple-silicon` extra for `mlx-whisper` on supported Macs. `CLIPBRAIN_WHISPER_MODEL` defaults to `small`. `prepare --no-fetch --no-transcribe` uses existing material.

**Batch mode.** `clipbrain process --retry-failed` uses the configured local AI CLI or `CLIPBRAIN_CLI_CMD` in `auto` mode and otherwise falls back cleanly to offline `mock` (ambient cloud API keys never trigger silent paid requests unless you explicitly pass `--provider openai|anthropic|gemini` or set `CLIPBRAIN_PROVIDER`). Force the deterministic offline test provider with `--provider mock` or PowerShell `$env:CLIPBRAIN_PROVIDER="mock"`. The desktop launcher and `try` select the test provider for batch actions. `CLIPBRAIN_*` settings take precedence over matching `FAVBRAIN_*` names, including `BASE_URL`, `MODEL` and `WHISPER_MODEL`.

## Local HTTP reference

Keep the service on loopback. Local Host checks apply to every method and foreign browser origins are rejected. Use same-origin JSON requests. No cloud sync or authentication gateway is included.

| Method and path | Payload or result |
|---|---|
| GET `/api/layers/head` | LOD 0 doorway snapshot (`<=300`-char summary, asset funnel, folder/platform distribution, 7d topics, backlog, top 3, skills) in `{data, meta, hints}` envelope |
| GET `/api/radar/overview` | Viral Radar metrics (active/inactive/pinned creators, total/viral/today/body videos, deconstructions/references counts, per-platform active+inactive breakdown, last sync, recent 5 sync runs) |
| GET / POST `/api/radar/creators` | List watched creators (`platform`, `status=active\|inactive\|all`, `q`, `pinned_only=1`, `watch_group`, `sort=fans\|delta_1d\|viral\|latest`, strict monotonic ranking with 0-fan sink; unifies `wechat_mp`/`wechat`) or add/update a watched creator |
| PATCH `/api/radar/creators/<key>` | Toggle `pinned`, `active`, `watch_group`, or update creator metadata (records `user_edited_fields_json` + `manual_edited=1` so future imports never clobber manual overrides) |
| GET `/api/radar/videos` | List radar works (`platform`, `creator_key`, `viral_only=1`, `has_body=1`, `legacy_fav_only=1`, `days=1\|7\|30\|all`, `q`, `sort=score\|ratio\|newest\|likes\|collects`) with joined creator fan counts, body-availability flags, and preserved unmatched legacy favorite markers |
| GET `/api/radar/videos/<key>` | Read full historical Markdown bodies (`structured_md`, `viral_md`, `raw_transcript_md`) and linked deconstructions for a single radar work (accepts legacy `wechat_mp:` aliases) |
| GET `/api/radar/deconstructions` | List migrated historical viral deconstructions (`platform`, `video_key`, `q`, `limit`, `offset`) |
| GET `/api/radar/references` | List cross-library radar references (`platform`, `q`, `limit`, `offset`) with resolved `linked_item_id` / `linked_video_key` |
| POST `/api/radar/import` | Idempotently import batch `{creators, videos, deconstructions, references, sync_run}` JSON (also available via CLI `clipbrain radar-import-sqlite --source <path>` and one-shot historical backfill/reconciliation `clipbrain radar-migrate-history --source <path> [--radar-source <path>] [--dry-run]` in strict `?mode=ro` read-only mode) |
| POST `/api/radar/refresh-public` | Open-Core zero-cookie refresh for watched YouTube channels via official public Atom RSS feeds |
| POST `/api/radar/videos/<key>/clip` | One-click clip a radar work into the iClip library (deduplicated by canonical URL and stable platform media ID, preserving existing library edits) and link `favorite_item_id` / `in_favorites=1` |
| GET `/api/layers/recall` | LOD 1 intent-weighted index cards (`topic`, `goal=research\|script\|build`, `limit`, `offset`, `platform`, `folder_id`); never dumps full text |
| GET `/api/layers/items/<id>/slice` | LOD 2 outline or 200-line capped slice (`view=outline\|structured\|transcript\|raw\|notes`, `line_start`, `line_end`) + up to 2 related items |
| GET `/api/actions` | Push Action Inbox queue (`status=active\|all\|ready\|needs_confirm\|handled`, `kind=prompt\|skill`, `limit`) in `{data, meta, hints}` envelope |
| POST `/api/actions/scan` | Zero-token library probe scan (`limit`, `auto_run_safe_prompts`, `max_auto_runs`); fail-closes Skills and risky Prompts into `needs_confirm` |
| POST `/api/actions/<id>/run` | Run a `safe_text` Prompt in the toolless text sandbox (`user_context`), or build a read-only safety usage guide for a `requires_confirm` item with `confirm=true` (never executes shell commands) |
| POST `/api/actions/<id>/status` | Transition an action item status (`approved`, `dismissed`, `ready`, `needs_confirm`) |
| GET / POST `/api/items/<id>/chats` | List all persistent AI chat sessions + active messages & CLI status for an item, or create a new session |
| POST `/api/items/<id>/chats/send` | Send a multi-turn question (`message`, optional `session_id`) using item content + latest personal note + session history via the configured local AI CLI (Host-First bundle fallback when unconfigured) |
| POST `/api/items/<id>/chats/append-note` | Append an assistant reply (`message_id`) as a Markdown quote block into the item's `personal_note` |
| GET / PATCH / DELETE `/api/chats/<session_id>` | Read messages of a chat session, rename (`{"title":"..."}`), or delete the session |
| GET `/api/chats/recent` | List recently active chat sessions across the whole library (`limit`, `q`) |
| GET `/api/items` | Filters include `q`, `author`, `platform`, `folder_id`, `stage`, `unread=1`, `has_skill=1` and `deleted=1`. Use `limit` and `offset` to page. |
| PATCH `/api/items/<id>` | Any of `personal_note`, `tags` (string array), `folder_id` (null for unfiled), `folder_name`, `is_read` or `deleted` (boolean) |
| GET / POST `/api/folders` | List folders or create with `{"name":"Research"}` |
| PATCH / DELETE `/api/folders/<id>` | Rename with `{"name":"Reading"}` or remove the folder. DELETE `/api/folders` also accepts `{"id":1}`. |
| GET `/api/creators` | Per-platform author totals, unread counts and most recent save |
| DELETE `/api/trash` | Requires `{"confirm":true}` for permanent removal |
| POST `/api/import` | `format` is `pocket`, `omnivore` or `bookmarks`. Supply text `content` or file bytes encoded as `base64`. |
| GET `/api/patterns` | Built-in and custom patterns |
| POST `/api/items/<id>/prepare` and `/save-result` | Prepare a prompt, then save approved Markdown |
| POST `/api/queue/process` | Optional batch processing, with explicit `retry_failed` support |

## Static demo

Run `python scripts/build_demo.py` after changing the interface or synthetic fixtures. This compiles the same HTML, CSS and JavaScript into [one page](demo/index.html) with an in-memory data adapter. The test suite checks exact regeneration. A static host such as GitHub Pages can serve `docs/demo/` as-is. No API or build step runs in the browser. The demo simulates imports with samples and resets on reload.
