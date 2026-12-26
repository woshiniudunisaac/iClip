// ClipBrain Web and desktop library. IO: same-origin JSON or the offline demo adapter.
// Docs: docs/guide.md. All untrusted strings enter textContent, value, or esc().
"use strict";

const I18N = {
  en: {
    "reader.read": "Text",
    "reader.ask": "Ask AI",
    "reader.notes": "Notes",
    "reader.filing": "Folder & tags",
    "reader.source": "Source link",
    "reader.sourceHint": "Used for opening and copying. Clear and save to restore the original.",
    "reader.tools": "Quick tools",
    "reader.cover": "Cover",
    "reader.frames": "{n} frames",
    "reader.judgment": "Judgment",
    "reader.regenerate": "Regenerate structure",
    "reader.badLink": "Enter an HTTP or HTTPS link without credentials",
    "reader.count": "{n} chars",
    "search": "Search clips, viral creators, notes…",
    "gs.creators": "Creators",
    "gs.radarVideos": "Viral radar works",
    "gs.items": "Library clips",
    "gs.empty": "No matching creators, radar works, or clips.",
    "gs.loading": "Searching…",
    "gs.viewAllCreators": "View all {n} creators →",
    "gs.viewAllVideos": "View all {n} radar works →",
    "gs.sourceRadar": "Radar",
    "gs.sourceFav": "Library",
    "gs.sourceBoth": "Radar + Library",
    "gs.escHint": "↑↓ navigate · Enter open · Esc close",
    "gs.openCreator": "Open creator page",
    "gs.matchedCreatorsTitle": "Matched creators ({n})",
    "gs.autoAllStatusHint": "Including historical inactive creators in search results.",
    "menu": "Open navigation",
    "settings": "Settings",
    "ai.more": "More templates",
    "sourceUnavailable": "Link saved. Open the original page to read it.",
    "settings.data": "Data & advanced",
    "settings.clip": "Bookmarks bar",
    "settings.developer": "Developer tools",
    "mcpHint": "Contains local paths. Keep the configuration off screen while recording.",
    "sync.warning": "A source needs attention",
    "sync.demo": "This demo stays offline. Open the local app to connect your sources.",
    "close": "Close",
    "cancel": "Cancel",
    "save": "Save",
    "copy": "Copy",
    "copied": "Copied",
    "theme": "Switch theme",
    "modules": "Modules",
    "module.library": "Library",
    "subnav.library": "Library views",
    "subnav.radar": "Radar views",
    "platforms": "Sources",
    "platforms.library": "Library sources",
    "platforms.radar": "Radar platforms",
    "allPlatforms": "All",
    "folders": "My folders",
    "foldersView": "Folders",
    "browseByFolder": "By folder",
    "platformBrowse": "Platform browse mode",
    "backFolders": "All folders",
    "backPlatformFolders": "Back to {platform} folders",
    "newFolder": "New folder",
    "editFolder": "Edit folder",
    "deleteFolder": "Delete folder",
    "keepItems": "Clips stay in your library without this folder.",
    "unfiled": "Unfiled",
    "folder": "Folder",
    "all": "All clips",
    "unread": "Unread",
    "radar": "Viral radar",
    "radar.creatorsCount": "Creators",
    "radar.viralCount": "Viral hits",
    "radar.todayCount": "Today",
    "radar.lastSync": "Last sync",
    "radar.neverSynced": "Not synced",
    "radar.refreshPublic": "Refresh public feeds",
    "radar.refreshing": "Refreshing…",
    "radar.refreshDone": "Checked {c} channels · +{a} added · {u} updated",
    "radar.modeVideos": "Viral works",
    "radar.modeCreators": "Watched creators",
    "radar.modeDecons": "History teardowns",
    "radar.allPlatforms": "All",
    "radar.plat.douyin": "Douyin",
    "radar.plat.xiaohongshu": "Xiaohongshu",
    "radar.plat.bilibili": "Bilibili",
    "radar.plat.x": "X",
    "radar.plat.youtube": "YouTube",
    "radar.plat.wechat": "WeChat",
    "radar.plat.weibo": "Weibo",
    "radar.plat.web": "Web",
    "radar.daysAriaLabel": "Date range",
    "radar.days.today": "Today",
    "radar.days.yesterday": "Yesterday",
    "radar.days.day_before_yesterday": "2 Days Ago",
    "radar.days.7d": "7d",
    "radar.days.30d": "30d",
    "radar.days.all": "All",
    "radar.viralOnly": "Viral only",
    "radar.hasBodyOnly": "Has notes/teardown",
    "radar.legacyFavOnly": "Legacy flagged",
    "radar.legacyFavBadge": "Legacy mark",
    "radar.subDecons": "Deconstructions",
    "radar.subRefs": "Cross-lib refs",
    "radar.emptyRefsTitle": "No cross-library references",
    "radar.emptyRefsHint": "Migrated cross-library references appear here with resolved links.",
    "radar.pinnedOnly": "Pinned only",
    "radar.statusActive": "Active only",
    "radar.statusAll": "Include inactive",
    "radar.statusInactive": "Inactive history",
    "radar.inactiveBadge": "Inactive",
    "radar.inactiveHint": "{n} inactive historical creators in this platform (not auto-enabled).",
    "radar.showInactiveBtn": "View inactive history",
    "radar.viewDetail": "Details",
    "radar.openInLibrary": "Open in library",
    "radar.tagStruct": "Structured",
    "radar.tagViral": "Teardown",
    "radar.tagTx": "Transcript",
    "radar.tagKeyframes": "Keyframes",
    "radar.tabStruct": "Structured notes",
    "radar.tabViral": "Viral teardown",
    "radar.tabTx": "Raw transcript",
    "radar.tabDecons": "Linked teardowns",
    "radar.detailEmpty": "No saved text in this section.",
    "radar.ctaTitle": "Save to library for full AI workflow",
    "radar.ctaDesc": "Save this radar work into your iClip library to unlock AI Q&A, personal notes, auto-filing, transcript extraction, and viral teardown.",
    "radar.ctaClipBtn": "Save to library & open chat",
    "radar.ctaExtractBtn": "Extract transcript & read",
    "radar.ctaTeardownBtn": "Run viral teardown",
    "radar.ctaStructBtn": "Generate structured notes",
    "radar.ctaClipHint": "Actions automatically save this work into your local library first (zero paid APIs).",
    "radar.hookPrefix": "Hook",
    "radar.typePrefix": "Type",
    "radar.medianLabel": "Creator median",
    "radar.searchDecons": "Search teardown title, author, hook…",
    "radar.emptyDeconsTitle": "No historical teardowns yet",
    "radar.emptyDeconsHint": "Migrate legacy radar history via CLI (`clipbrain radar-migrate-history --source <path>`) to browse teardowns here.",
    "radar.sortVideo.score": "Viral score ↓",
    "radar.sortVideo.ratio": "Score ratio ↓",
    "radar.sortVideo.newest": "Newest ↓",
    "radar.sortVideo.likes": "Likes ↓",
    "radar.sortVideo.collects": "Collects ↓",
    "radar.sortCreator.fans": "Followers ↓",
    "radar.sortCreator.delta_1d": "1d growth ↓",
    "radar.sortCreator.viral": "Viral count ↓",
    "radar.sortCreator.latest": "Latest post ↓",
    "radar.searchVideos": "Search title, creator, hook…",
    "radar.searchCreators": "Search creator, group, bio…",
    "radar.clip": "Save to library",
    "radar.clipped": "Saved",
    "radar.clipSuccess": "Saved to iClip library",
    "radar.clipAlready": "Already in iClip library",
    "radar.openSource": "Original",
    "radar.viewWorks": "View works",
    "radar.clearCreator": "All creators",
    "radar.filteringCreator": "Filtering works by",
    "radar.fansLabel": "Followers",
    "radar.followsLabel": "Following",
    "radar.likesLabel": "Likes",
    "radar.likesCollectsLabel": "Likes & saves",
    "radar.multiplierLabel": "Viral multiplier",
    "radar.maxRatioLabel": "Top ratio",
    "radar.avgRatioLabel": "Avg {v}",
    "radar.medianScoreLabel": "Median {v}",
    "radar.delta1dLabel": "1d delta",
    "radar.viralLabel": "Viral",
    "radar.worksLabel": "Works",
    "radar.fansUnknown": "—",
    "radar.fansSuffix": " fans",
    "radar.avgLikes": "Avg likes {v}",
    "radar.avgViews": "Avg views {v}",
    "radar.noSnapshotHint": "No follower or likes snapshot yet. Sync or refresh public metadata to populate.",
    "radar.bioEmpty": "No bio yet.",
    "radar.bioExpand": "Expand bio",
    "radar.bioCollapse": "Collapse bio",
    "radar.openProfile": "Original profile",
    "radar.backToCreators": "Back to creators",
    "radar.sortWork.newest": "Newest",
    "radar.sortWork.ratio": "Multiplier ↓",
    "radar.sortWork.likes": "Likes ↓",
    "radar.sortWork.score": "Score ↓",
    "pdoc.entryTitle": "Product doc",
    "pdoc.entrySub": "User guide · Developer guide",
    "pdoc.nav": "Docs",
    "pdoc.software": "User guide",
    "pdoc.developer": "Development",
    "pdoc.scripts": "Scripts",
    "pdoc.prompts": "Prompts",
    "pdoc.copyPath": "Copy path",
    "pdoc.clear": "Clear search",
    "pdoc.prev": "Previous match (Shift + Enter)",
    "pdoc.next": "Next match (Enter)",
    "pdoc.retry": "Try again",
    "pdoc.custom": "Custom",
    "pdoc.fallback": "Incomplete",
    "pdoc.other": "Search {name}",
    "pdoc.entryCta": "Read →",
    "pdoc.title": "Product doc",
    "pdoc.updated": "Updated {d}",
    "pdoc.searchPlaceholder": "Find a feature, script or prompt…",
    "pdoc.quickNav": "Quick sections",
    "pdoc.chipFeatures": "Features",
    "pdoc.chipData": "Data rules",
    "pdoc.chipParity": "Web parity",
    "pdoc.chipTests": "Test cases",
    "pdoc.toc": "Table of contents",
    "pdoc.copyRef": "Copy ref",
    "pdoc.copiedRef": "Copied reference: {ref}",
    "pdoc.noMatches": "No matching sections for “{q}”.",
    "pdoc.loading": "Loading product document…",
    "pdoc.loadFailed": "Failed to load product document.",
    "radar.pin": "Pin",
    "radar.pinned": "Pinned",
    "radar.scoreLabel": "Score",
    "radar.viralTag": "Viral",
    "radar.emptyVideosTitle": "No radar works yet",
    "radar.emptyVideosHint": "Import from a compatible SQLite database via CLI (`clipbrain radar-import-sqlite`), push via `/api/radar/import`, or add a YouTube channel and refresh public RSS.",
    "radar.emptyFilteredTitle": "No matching radar works",
    "radar.emptyFilteredDayTitle": "No matching works for {range}",
    "radar.emptyFilteredHint": "Library has {total} works (last sync: {sync}). Try another day, platform, or reset filters.",
    "radar.resetFilters": "Reset filters",
    "radar.emptyCreatorsTitle": "No watched creators match",
    "radar.emptyCreatorsHint": "Adjust your filters or add a creator below to start tracking.",
    "radar.addCreatorToggle": "+ Add watched creator",
    "radar.addNickname": "Nickname",
    "radar.addPlatform": "Platform",
    "radar.addProfileUrl": "Profile / Channel URL",
    "radar.addFans": "Followers (optional)",
    "radar.addSubmit": "Add creator",
    "radar.creatorAdded": "Creator added to Radar",
    "layers": "Knowledge layers",
    "layers.headTitle": "Global HEAD snapshot",
    "layers.copySummary": "Copy LOD 0 summary",
    "layers.copyJson": "Copy MCP JSON",
    "layers.refresh": "Refresh",
    "layers.funnelTitle": "Asset processing funnel",
    "layers.funnel.total": "Total clips",
    "layers.funnel.transcript": "Full transcript",
    "layers.funnel.structured": "Structured reading",
    "layers.funnel.teardown": "Teardown / Storyboard",
    "layers.funnel.judgment": "Verified / Notes",
    "layers.funnel.skill": "Distilled Skills",
    "layers.foldersTitle": "Top folders",
    "layers.topicsTitle": "Recent 7d topic clusters",
    "layers.backlogTitle": "Backlog & Top 3 engaged",
    "layers.unclassified": "Unfiled",
    "layers.unstructured": "Unstructured",
    "layers.unverified": "Unverified",
    "layers.recallTitle": "Intent index cards & Action Layer",
    "layers.goal.research": "Research (verify)",
    "layers.goal.script": "Script (viral)",
    "layers.goal.build": "Build (engineering)",
    "layers.topicPlaceholder": "Topic or keyword (blank scans all)…",
    "layers.allPlatforms": "All sources",
    "layers.allFolders": "All folders",
    "layers.searchBtn": "Recall",
    "layers.hintsBadge": "<hint> rail · Physically separated from data · Anti-injection",
    "layers.tokensInfo": "~{est} tokens · saved ~{saved} vs full dump",
    "layers.runHint": "Run",
    "layers.openReader": "Open full reader",
    "layers.inspectSlice": "LOD 2 slice",
    "layers.sliceTitle": "LOD 2 on-demand slice inspector",
    "layers.sliceEmpty": "Select any LOD 1 card or click a <hint> above to inspect outline, 200-line slices, and related clips.",
    "layers.view.outline": "Outline",
    "layers.view.structured": "Structured",
    "layers.view.transcript": "Transcript",
    "layers.view.raw": "Raw text",
    "layers.view.notes": "Notes & judgment",
    "layers.prevSlice": "Prev 200 lines",
    "layers.nextSlice": "Next 200 lines",
    "layers.relatedTitle": "Related clips (max 2)",
    "layers.noSliceContent": "No content available in this view.",
    "layers.noRecall": "No matching LOD 1 cards for the current filter.",
    "layers.asset.transcript": "Transcript",
    "layers.asset.structured": "Structured",
    "layers.asset.teardown": "Teardown",
    "layers.asset.storyboard": "Storyboard",
    "layers.asset.note": "Note",
    "layers.asset.skill": "Skill",
    "layers.pagePrev": "Prev page",
    "layers.pageNext": "Next page",
    "layers.subviewBoard": "Three-layer board (LOD 0/1/2)",
    "layers.subviewInbox": "Push · Action Inbox",
    "layers.inboxJump": "{n} Prompts/Skills to review →",
    "push.title": "Push · Action Inbox",
    "push.subtitle": "Zero-token local probe · Safe prompts auto-drafted in toolless text sandbox · Skills & risky items always require confirmation",
    "push.scanBtn": "Scan library (0-token)",
    "push.scanning": "Scanning…",
    "push.filterAll": "All",
    "push.filterReady": "Ready drafts",
    "push.filterConfirm": "Needs confirm",
    "push.filterHandled": "Handled",
    "push.statReady": "Ready drafts",
    "push.statConfirm": "Needs confirm",
    "push.statDetected": "Detected",
    "push.empty": "No actionable Prompts or Skills in this view yet. Click 'Scan library (0-token)' to run the local probe.",
    "push.badgeSafe": "Toolless text sandbox",
    "push.badgeConfirm": "Needs confirm · Never auto-executed",
    "push.kindPrompt": "Prompt",
    "push.kindSkill": "Skill / Script",
    "push.kindBlockedPrompt": "Risk-blocked Prompt",
    "push.status.ready": "Ready",
    "push.status.detected": "Detected",
    "push.status.running": "Running",
    "push.status.needs_confirm": "Needs confirm",
    "push.status.approved": "Approved",
    "push.status.dismissed": "Dismissed",
    "push.status.failed": "Failed",
    "push.modelHost": "Host-First (0 API Key)",
    "push.tplSummary": "Extracted reusable Prompt template",
    "push.skillSnippet": "Extracted Skill / command snippet",
    "push.copyTpl": "Copy template",
    "chats": "Chat history",
    "chat.title": "AI chat",
    "chat.sessions": "Chat sessions",
    "chat.newSession": "New chat session",
    "chat.newShort": "New",
    "chat.rename": "Rename session",
    "chat.renamePlaceholder": "New session title…",
    "chat.delete": "Delete session",
    "chat.deleteConfirmTitle": "Delete chat session?",
    "chat.deleteConfirmBody": "All messages in \"{title}\" will be permanently deleted.",
    "chat.deleted": "Session deleted",
    "chat.renamed": "Session renamed",
    "chat.created": "New session created",
    "chat.noSessionsOption": "New chat",
    "chat.cliUnconfigured": "Configure CLI",
    "chat.cliUnconfiguredHint": "Local AI CLI is not configured yet. Open AI Settings to enable it, or copy the context prompt bundle for any AI.",
    "chat.openSettings": "AI Settings",
    "chat.copyBundle": "Copy context bundle",
    "chat.copiedBundle": "Context prompt bundle copied",
    "chat.copiedReply": "Reply copied",
    "chat.emptyHint": "Explore this clip",
    "chat.q1": "Suggest three next steps",
    "chat.q2": "Find gaps in my notes",
    "chat.q3": "Extract a reusable prompt",
    "chat.inputPlaceholder": "Ask about this clip & your notes…",
    "chat.sendHint": "Enter to send · Shift+Enter newline",
    "chat.send": "Send",
    "chat.thinking": "Thinking with local AI CLI…",
    "chat.copy": "Copy",
    "chat.appendNote": "Save to notes",
    "chat.appendedNote": "Saved reply into personal notes",
    "chat.msgCount": "{n} msgs",
    "chat.historyDesc": "Revisit any past Q&A session across your library and jump straight back into its personal notes.",
    "chat.historySearch": "Search session title, clip title, or snippet…",
    "chat.historyEmpty": "No chat sessions yet. Open any clip and start asking inside Personal Notes.",
    "chat.openSession": "Open chat →",
    "chat.radarBadge": "Radar",
    "resize.tip": "Drag to resize, double-click to reset",
    "resize.reset": "Reset size to default",
    "push.copyHost": "Copy for Host AI",
    "push.previewTitle": "AI sandbox draft preview",
    "push.guideTitle": "Read-only safety usage guide (no commands executed)",
    "push.ctxPlaceholder": "Add your background (e.g. indie dev building iClip this year…)",
    "push.rerunBtn": "Rerun with context",
    "push.runBtn": "Run in sandbox",
    "push.approveBtn": "Approve",
    "push.dismissBtn": "Dismiss",
    "push.safetyTitle": "Static safety precheck (Fail-Closed)",
    "push.confirmGuideBtn": "Confirm & build safe guide",
    "push.copyStepsBtn": "Copy safe steps",
    "push.scanDone": "Scanned {scanned} clips · {detected} matched · {ran} auto-drafted",
    "push.ranDone": "Action updated",
    "push.cat.shell_exec": "Shell / Exec",
    "push.cat.sensitive_paths_creds": "Sensitive path / Creds",
    "push.cat.prompt_injection": "Prompt injection",
    "push.extUrls": "Detected external URLs",
    "push.sourceItem": "Open source clip",
    "push.inVideoTitle": "Executable Prompt / Skill",
    "push.inVideoProbe": "Extract Prompt / Skill",
    "push.inVideoReprobe": "Re-probe",
    "push.inVideoProbing": "Probing…",
    "push.inVideoEmptyHint": "Run a 0-token local probe to extract reusable Prompts or Agent Skills from this clip",
    "push.probeMatched": "Extracted actionable Prompt / Skill",
    "push.probeNone": "No reusable Prompt or Skill detected in this clip",
    "push.saveToNoteBtn": "Save to notes",
    "push.savedToNote": "Saved to personal notes",
    "push.listBadge.promptReady": "Prompt ready",
    "push.listBadge.promptDetected": "Prompt detected",
    "push.listBadge.skillConfirm": "Skill confirm",
    "push.listBadge.skillReady": "Skill guide ready",
    "push.listBadge.riskConfirm": "Needs confirm",
    "creators": "Creators",
    "skills": "Skill library",
    "trash": "Recently removed",
    "emptyTrash": "Empty trash",
    "permanent": "Permanently delete removed clips and their local notes and skills? This cannot be undone.",
    "restore": "Restore",
    "remove": "Move to trash",
    "removed": "Moved to Recently removed",
    "restored": "Restored",
    "move": "Move to folder",
    "moveBatch": "Move {n} clips to folder",
    "read": "Mark read",
    "unreadBtn": "Mark unread",
    "markScopeRead": "Mark {n} read",
    "markedRead": "Marked {n} clips as read",
    "mcp": "Copy MCP config",
    "demo": "Interactive demo",
    "volatile": "Changes reset on reload",
    "queue": "Processing queue",
    "queueStats": "{n} queued · {f} failed or partial",
    "queue.drawerTitle": "Waiting queue",
    "queue.idle": "Queue idle",
    "queue.pillActive": "Running {r} · Queued {q}",
    "queue.pillRunning": "Running {r}",
    "queue.pillQueued": "Queued {q}",
    "queue.pillFail": "Failed {f}",
    "queue.live": "Live 2s",
    "queue.summaryActive": "{r} running · {q} waiting · {f} failed · {d} done recently",
    "queue.summaryIdle": "All caught up. Recent completed or failed runs stay here for review.",
    "queue.kpiRunning": "Running",
    "queue.kpiQueued": "Waiting",
    "queue.kpiFailed": "Failed",
    "queue.kpiDone": "Done",
    "queue.secRunning": "Now running",
    "queue.secQueued": "Waiting order",
    "queue.secFailed": "Needs retry",
    "queue.secDone": "Recently finished",
    "queue.emptyTitle": "No active tasks",
    "queue.emptyHint": "Links, transcripts, and teardowns appear here with live steps and queue order.",
    "queue.stepFmt": "Step {i}/{t}",
    "queue.waitFmt": "Waited {t}",
    "queue.prioritize": "Move to #1",
    "queue.cancel": "Dequeue",
    "queue.retryOne": "Retry",
    "queue.retryAll": "Retry all failed",
    "queue.clearRecent": "Clear finished",
    "queue.targetItem": "Library",
    "queue.targetRadar": "Radar",
    "queue.cardRunning": "Running · {step} {t}",
    "queue.cardQueued": "Queued #{pos}",
    "queue.cardFailed": "Failed · Retry",
    "queue.doneToastPrioritized": "Moved to the front of the queue (#1)",
    "queue.doneToastCancelled": "Removed from queue (item kept)",
    "queue.doneToastRetried": "Re-queued {n} task(s)",
    "queue.doneToastCleared": "Cleared {n} finished record(s)",
    "batch": "Advanced · Batch processing",
    "batchHint": "Uses your configured provider. Processing may fetch public sources or send text to your provider.",
    "process": "Process queue",
    "retry": "Retry failed",
    "add": "Add link",
    "addHint": "Save the link now or read the public page and save its text.",
    "pattern": "Analysis pattern",
    "pattern.default": "Full analysis",
    "pattern.extract_wisdom": "Key ideas",
    "pattern.viral_teardown": "Teardown",
    "pattern.fact_check": "Fact check",
    "pattern.skill_distill": "Create a skill",
    "queueLink": "Save link",
    "fetch": "Save with text",
    "import": "Import",
    "importTitle": "Import a library",
    "format": "Export format",
    "file": "Choose file",
    "bookmarks": "Browser bookmarks · HTML",
    "importHint": "Local only. Duplicates are skipped. Up to 32 MiB total, 4 MiB per Omnivore file.",
    "imported": "{n} imported · {d} duplicates skipped",
    "oversize": "Choose a file under 32 MiB.",
    "sample": "Demo imports use a sample. Your file stays unopened.",
    "sampleTitle": "A short reading list",
    "stage": "All states",
    "link": "Link only",
    "source": "Source saved",
    "badge.transcript": "Transcript",
    "badge.captionOnly": "Caption only",
    "analysis": "Analyzed",
    "skill": "Has skill",
    "filterClassified": "Filter by classification",
    "filterFolder": "Filter by folder",
    "classifiedAll": "All folders",
    "classifiedYes": "Classified",
    "classifiedNo": "Unclassified",
    "xType.filter": "Filter X content type",
    "xType.all": "All",
    "xType.article": "Article",
    "xType.video": "Video",
    "xType.quote": "Quote",
    "xType.link": "Link",
    "xType.post": "Post",
    "xType.badge.article": "Article",
    "xType.badge.video": "Video",
    "xType.badge.quote": "Quote",
    "xType.badge.link": "Link",
    "xType.badge.post": "Post",
    "keyframes.title": "Video keyframes contact sheet",
    "keyframes.titleCount": "Video keyframes contact sheet ({n} frames)",
    "keyframes.hint": "Click image to view full resolution",
    "keyframes.openFull": "View full image",
    "keyframes.missing": "Keyframe unavailable (local file missing)",
    "keyframes.visualReadyTitle": "Keyframes contact sheet ready (visual reading supported)",
    "keyframes.visualReadyDesc": "No spoken transcript detected, but keyframes are captured — click Generate for visual-fused reading.",
    "struct.visualKeyframesBadge": "Visual keyframes fused",
    "filterTeardown": "Filter by viral teardown",
    "teardownAll": "All teardowns",
    "teardownYes": "Torn down",
    "teardownNo": "Not torn down",
    "sort": "Sort clips",
    "newest": "Newest first",
    "unreadFirst": "Unread first",
    "updated": "Last edited",
    "oldest": "Oldest first",
    "title": "Title",
    "prev": "Previous page",
    "next": "Next page",
    "nothing": "No matches",
    "noData": "Start your library",
    "emptyHint": "Choose Add link or connect a source under Settings → Source sync.",
    "noResults": "Try a different search or filter.",
    "clear": "Clear filters",
    "creatorStats": "{n} saved · {u} unread",
    "folderStats": "{n} clips · {s} structured · {t} teardowns",
    "folderStatsCore": "{n} clips · {s} structured",
    "folderUnread": "{n} unread",
    "last": "Latest",
    "original": "Source",
    "transcript": "Transcript",
    "tabStructured": "Read",
    "tabStoryboard": "Storyboard",
    "tabCreator30d": "More by creator",
    "viralTeardown": "Teardown",
    "structuredCheck": "Structure & check",
    "breakdown": "Analysis",
    "structure": "Structured source",
    "check": "Structured judgment",
    "teardown": "Teardown",
    "teardownDoneBadge": "Torn down",
    "summaryLabel": "Summary",
    "noSummary": "No summary saved for this clip.",
    "summary.expand": "Show more",
    "summary.collapse": "Show less",
    "rawCollapseTitle": "View raw unformatted transcript (verify verbatim)",
    "rawCollapseCaptionTitle": "View saved video caption (full transcript not extracted yet)",
    "rawEmptyNotice": "No raw transcript or source text saved yet. Summary is kept separate and never shown as transcript.",
    "likes": "Likes",
    "collects": "Saves",
    "shares": "Shares",
    "comments": "Comments",
    "views": "Views",
    "saveLikeRatio": "Save/Like",
    "unfavorite": "Unfavorite",
    "refavorite": "Restore favorite",
    "unfavorited": "Removed from favorites (restore in Recently removed)",
    "favorited": "Restored to favorites",
    "creatorHomeBack": "Back to library",
    "creatorHomeMyFavs": "My saved ({n})",
    "creatorHomeRecent30": "Recent works saved locally ({n})",
    "creatorHomeWorks30": "Recent local works {n}",
    "creatorHomeViral30": "Viral {n}",
    "creatorHomeEnter": "Open creator page",
    "creatorHomeEmptyFavs": "No saved clips from this creator yet.",
    "creatorHomeEmptyWorks": "No recent local works for this creator yet.",
    "creatorHomeCurrent": "Current",
    "creatorHomeSavedBadge": "Saved",
    "creatorHomeUnsavedBadge": "Not saved",
    "fc.title": "Structured judgment",
    "fc.expand": "Show details",
    "fc.recheck": "Re-check",
    "fc.generate": "Run judgment",
    "fc.running": "Checking…",
    "fc.idle": "Not checked yet — verify factual claims, promotions, and logic.",
    "fc.done": "Judgment ready",
    "fc.claims": "Claims vs. opinions",
    "fc.claim": "Claim",
    "fc.claimType": "Type",
    "fc.rating": "Rating",
    "fc.evidence": "Basis",
    "fc.flaws": "Reasoning gaps",
    "fc.takeaway": "Grounded takeaway",
    "fc.high_trust": "High trust",
    "fc.mixed": "Verify",
    "fc.high_risk": "High risk",
    "struct.title": "Structured reading",
    "struct.emptyTitle": "Not structured yet",
    "struct.emptyDesc": "Summary and raw transcript are stored separately. Run local AI to generate structured reading and fact-check judgment.",
    "struct.emptyMissingDesc": "To organize just the caption, open More.",
    "struct.genBoth": "Generate structure & judgment",
    "struct.genOnly": "Structure only",
    "struct.captionOnlyAction": "Organize caption only",
    "struct.captionOnlyBadge": "Based on caption only",
    "struct.staleBadge": "Outdated — regenerate",
    "struct.partialBadge": "Partial coverage",
    "struct.blockedToast": "Full transcript unavailable — aborted full reading. Extract transcript first or choose “Organize caption only”.",
    "struct.rerun": "Regenerate",
    "struct.running": "Structuring…",
    "struct.done": "Structured reading completed",
    "struct.editPrompt": "Edit structure Prompt",
    "sb.title": "Full storyboard",
    "sb.emptyTitle": "No storyboard yet",
    "sb.emptyDesc": "Generate a shot-by-shot timeline and visual breakdown with your local AI CLI.",
    "sb.generate": "Generate storyboard",
    "sb.rerun": "Regenerate storyboard",
    "sb.running": "Generating…",
    "sb.done": "Storyboard generated",
    "sb.editPrompt": "Edit storyboard Prompt",
    "sb.duration": "Duration {v}",
    "sb.cuts": "Cuts {v}",
    "sb.avgShot": "Avg shot {v}",
    "sb.cutRate": "Cuts/min {v}",
    "notes": "My notes",
    "write": "Write a thought, a question, or a next step…",
    "tags": "Tags",
    "tagsHint": "Separate tags with commas",
    "saving": "Saving…",
    "dirty": "Unsaved",
    "saved": "Saved",
    "inMemory": "In memory",
    "saveNote": "Save notes (⌘S)",
    "copyLink": "Copy link",
    "copyQuote": "Copy quote & source",
    "copiedQuote": "Quote and source copied",
    "matchFrom.transcript": "Matched in transcript",
    "matchFrom.raw_text": "Matched in source",
    "matchFrom.personal_note": "Matched in note",
    "matchFrom.summary": "Matched in summary",
    "matchFrom.analysis": "Matched in analysis",
    "matchFrom.title": "Matched in title",
    "matchFrom.author": "Matched in creator",
    "about": "About & library",
    "aboutBundle": "Bundle ID",
    "aboutLibrary": "Library location",
    "aboutShortcuts": "Shortcuts",
    "aboutNote": "Local-first reading & knowledge library. Powered by ClipBrain open-source core (MIT).",
    "open": "Open original",
    "copySkill": "Copy SKILL.md",
    "noText": "Only the link is saved. Copying a prompt will try to fetch the public text.",
    "noAnalysis": "Copy the prompt, run it in your AI chat, then paste the reply here.",
    "noSkill": "Choose “Create a skill” to turn this clip into a skill.",
    "manual": "Select and copy this text",
    "invalid": "Select a public HTTP or HTTPS link.",
    "preview": "Preview built-in prompt",
    "ai.demoNote": "Demo edits last for this session. Preview always uses the built-in prompt.",
    "stat.classified": "Classified {y} / Unfiled {n}",
    "stat.teardown": "Teardowns {y} / Pending {n}",
    "lock.locked": "Folder locked (manual)",
    "lock.unlocked": "Auto-classify allowed",
    "lock.unlock": "Unlock",
    "lock.lock": "Lock",
    "lock.hint": "Manually assigned; AI classify will not overwrite unless unlocked.",
    "batch.select": "Select",
    "batch.selecting": "Done",
    "batch.count": "{n} selected",
    "batch.selectPage": "Select page",
    "batch.clear": "Clear",
    "batch.classify": "AI Classify",
    "batch.teardown": "Viral Teardown",
    "batch.move": "Move",
    "batch.read": "Mark read",
    "batch.remove": "Remove",
    "batch.restore": "Restore",
    "batch.running": "Running on {n} clips…",
    "batch.classifyDone": "Classified {c} · skipped locked {l} · failed {f}",
    "batch.teardownDone": "Torn down {s} · skipped {k} · failed {f}",
    "batch.updated": "Updated {n} clips",
    "batch.partial": "Updated {n} clips · {f} failed",
    "ai.menu": "AI & Prompts",
    "ai.tabCli": "Local AI Tool",
    "ai.tabPrompts": "Prompt Templates",
    "ai.enabled": "Enable one-click AI classification and teardown",
    "ai.enabledCore": "Enable one-click AI classification and structured reading",
    "reader.expand": "Full screen",
    "reader.collapse": "Exit full screen",
    "reader.fontSize": "Reader font size",
    "captionOnly.title": "Caption only (full transcript not extracted yet)",
    "captionOnly.desc": "Shown honestly without pretending to be the full transcript. Extract the full spoken transcript and structure it.",
    "captionOnly.action": "Extract full transcript & read",
    "captionOnly.running": "Extracting…",
    "captionOnly.done": "Full transcript extracted",
    "captionOnly.doneRestructured": "Full transcript extracted and structured reading updated",
    "captionOnly.doneStructureFailed": "Full transcript saved, but AI re-structuring failed (previous notes need regeneration)",
    "captionOnly.doneStale": "Full transcript saved — regenerate structured reading to replace older notes",
    "captionOnly.stillCaption": "Still caption only — check audio/subtitle availability",
    "ai.provider": "Local AI CLI",
    "ai.displayName": "Display name (optional)",
    "ai.displayNameHint": "e.g. My Local CLI",
    "ai.command": "Command or executable path",
    "ai.commandHint": "e.g. claude or /usr/local/bin/my-cli",
    "ai.args": "Arguments template (optional)",
    "ai.argsHint": "e.g. --print {prompt} (leave blank for default)",
    "ai.useStdin": "Send prompt via standard input (stdin)",
    "ai.model": "Model name (optional)",
    "ai.modelHint": "Leave blank to use CLI default",
    "ai.timeout": "Timeout (seconds)",
    "ai.autoClassify": "Auto-classify new clips after sync",
    "ai.autoStructure": "Auto-structure source text after sync",
    "ai.testBtn": "Test connection",
    "ai.testing": "Testing…",
    "ai.saveConfig": "Save settings",
    "ai.configSaved": "AI settings saved",
    "ai.detected": "Detected: {path}",
    "ai.notDetected": "Not found on PATH yet — enter a custom command path or install the CLI.",
    "ai.customHint": "Run any local CLI command. Use {prompt} or {prompt_file} in Arguments, or enable stdin.",
    "ai.testOk": "Connected ({ms} ms) · Reply: {out}",
    "ai.testFail": "Connection failed: {err}",
    "ai.promptPlaceholder": "Write your prompt template here…",
    "ai.resetPrompt": "Reset to default",
    "ai.savePrompt": "Save prompt",
    "ai.promptSaved": "Prompt saved",
    "ai.promptReset": "Prompt reset to default",
    "ai.promptCustom": "Customized",
    "ai.promptCustomShadow": "Customized (shadows plugin default)",
    "ai.promptCustomShadowShort": "Shadows plugin",
    "ai.promptPluginDefault": "From plugin default",
    "ai.promptPluginDefaultWithId": "Plugin default ({id})",
    "ai.promptBuiltinDefault": "Built-in default",
    "ai.promptDefault": "Default",
    "ai.promptVars": "Available variables (click to insert):",
    "ai.classifyBtn": "AI Classify",
    "ai.classifying": "Classifying…",
    "ai.classifyCard": "Classify",
    "ai.classifyDone": "Moved to “{folder}”",
    "ai.classifySkipped": "Folder is locked — unlock first to re-classify",
    "ai.classifyReason": "AI reason: {reason}",
    "ai.teardownBtn": "Viral Teardown",
    "ai.teardownRerun": "Re-run teardown",
    "ai.teardownRunning": "Analyzing…",
    "ai.teardownCard": "Teardown",
    "ai.teardownDone": "Teardown completed",
    "ai.teardownEmptyTitle": "No viral teardown yet",
    "ai.teardownEmptyDesc": "Run one-click teardown with your local AI CLI to extract hooks, pacing, structure, and reusable patterns.",
    "ai.teardownMeta": "Generated by {model} · {time}",
    "ai.editPrompts": "Edit Prompt",
    "clip.link": "Save to ClipBrain",
    "clip.hint": "Drag this link to your bookmarks bar. Click it on a public page while ClipBrain is running.",
    "clip.heading": "Save this page?",
    "clip.note": "Review the URL before adding it to your local queue. The page will be fetched when you process it.",
    "clip.confirm": "Add to queue",
    "clip.invalid": "Choose an HTTP or HTTPS page without credentials.",
    "host.copy": "Copy prompt",
    "host.paste": "Paste AI Result",
    "host.preparing": "Preparing…",
    "host.manual": "Copy the selected prompt and paste it into your AI chat.",
    "host.review": "{title} · {pattern}. Check the reply before replacing the saved analysis.",
    "host.export": "Create or update SKILL.md",
    "host.save": "Save analysis",
    "host.close": "Done",
    "host.placeholder": "Paste the Markdown reply here.",
    "host.noSource": "No source text available. Check the original or capture the text first.",
    "host.copied": "Prompt copied. Paste it into your AI chat, then bring back the Markdown reply.",
    "host.truncated": "Prompt copied with the first 24,000 characters of the source.",
    "host.saved": "Analysis saved locally.",
    "host.savedSkill": "Analysis saved and SKILL.md exported.",
    "toast.captured": "Source saved. Open it to copy a prompt for your AI.",
    "toast.enterUrl": "Enter a URL first.",
    "toast.queuedUrl": "Link queued",
    "toast.alreadyProcessing": "Item is already processing (not re-queued).",
    "toast.error": "Error: {msg}",
    "sync.title": "Source sync",
    "sync.advanced": "Advanced settings",
    "sync.initialBadge": "First sync covers the last {days} days · {used} of {cap} saved",
    "sync.windowEnable": "Daily schedule (avoid publishing times)",
    "sync.windowHint": "Choose different start and end times",
    "sync.windowSaved": "Schedule saved",
    "sync.saveWindow": "Save schedule",
    "sync.directory": "Source folder",
    "sync.emptyHint": "No sources installed. Check the folder in Advanced settings or paste a link to save an item.",
    "sync.refresh": "Refresh sources",
    "sync.discovery": "Some sources could not load. Check the source folder and refresh.",
    "sync.authStart": "Scan to sign in",
    "sync.authorize": "Authorize",
    "sync.authPoll": "I scanned the code · Connect",
    "sync.confirm": "Confirm connection",
    "sync.scan": "Scan with {platform} and approve on your phone.",
    "sync.approve": "Approve access in {platform}, then confirm here.",
    "sync.pending": "Still waiting for approval. Confirm on your phone and try again.",
    "sync.syncNow": "Sync now",
    "sync.busy": "Working…",
    "sync.syncing": "Syncing…",
    "sync.boundSyncing": "Connected · Syncing",
    "sync.historyPreview": "Import older favorites",
    "sync.historyTitle": "Select older favorites",
    "sync.historySummary": "{total} found · {fresh} new · {dup} already saved",
    "sync.historyConfirm": "Import selected",
    "sync.historyDone": "Added {n} favorites",
    "sync.historyNext": "Next page",
    "sync.historyReset": "Start over",
    "sync.detailPlaceholder": "Paste a link or video ID",
    "sync.biliPlaceholder": "Paste a Bilibili link or BV ID",
    "sync.import": "Import",
    "sync.detailSaved": "Saved to your library",
    "sync.detailDuplicate": "Already in your library",
    "sync.unbind": "Disconnect",
    "sync.unbindConfirm": "Stop syncing this source? Saved items and notes will stay in your library.",
    "sync.auto": "Auto-sync",
    "sync.saveConfig": "Save settings",
    "sync.bound": "Connected",
    "sync.unbound": "Not connected",
    "sync.more": "More",
    "sync.port": "Port",
    "sync.relogin": "Sign in again",
    "sync.hint": "Sync favorite videos automatically",
    "sync.xhsHint": "Sync saved notes. Use a separate account.",
    "sync.xHint": "Scope: {scope} (local cookie / bird session)",
    "sync.xScopeDegraded": "Effective scope: {scope}",
    "sync.githubHint": "Sync starred repositories and READMEs",
    "sync.youtubeName": "YouTube Playlists",
    "sync.youtubeHint": "Sync Public or Unlisted playlists (no login, no cookies)",
    "sync.youtubeGuide": "Create an Unlisted or Public YouTube playlist, paste one or more URLs or IDs (newline or comma separated), save, and click Sync now. Private Watch Later (WL) and Liked Videos (LL) are not supported.",
    "sync.youtubePlaceholder": "https://www.youtube.com/playlist?list=PL... (multiple separated by newline or comma)",
    "sync.youtubeReady": "Configured",
    "sync.youtubeUnconfigured": "Needs playlist",
    "sync.playlistUrlsLabel": "Playlist URLs or IDs",
    "sync.syncDone": "{n} added",
    "sync.upToDate": "Up to date",
    "sync.justNow": "Just now",
    "sync.scheduled": "Sync starts at {time}",
    "sync.retry": "Retry",
    "sync.error": "Could not connect. Try again later.",
    "sync.quota": "Daily limit reached. Automatic sync continues tomorrow.",
    "sync.manualQuota": "Daily limit reached. Try again tomorrow.",
    "sync.rate": "The platform is limiting requests. Try again later.",
    "sync.xhsOffline": "Start the Xiaohongshu service and retry.",
    "sync.cliMissing": "Install the Douyin authorization tool and try again.",
    "sync.ghCliMissing": "GitHub CLI (gh) not found. Install it and run gh auth login.",
    "sync.quiet": "Sync paused for two hours around publishing.",
    "sync.paused": "Sync paused. Try again later.",
    "sync.inProgress": "Sync is already running in another process.",
    "sync.tokenExpiresIn": "Token expires in ~{h}h {m}m",
    "sync.tokenExpiresSoon": "Token expires in ~{m}m",
    "sync.tokenExpiredNow": "Authorization token expired. Please sign in again.",
    "sync.verify": "Complete verification on the platform and sign in again.",
    "sync.expired": "Please sign in again.",
    "sync.changed": "Account changed. Switch back or disconnect in More.",
    "sync.unsupported": "Update the service to access favorites.",
    "sync.outside": "Outside sync hours. Check the schedule in Advanced settings.",
    "sync.invalid": "Check the video link or ID and try again.",
    "sync.previewExpired": "Refresh older favorites and try again.",
    "sync.settingsError": "Check your settings and try again.",
  },
  zh: {
    "reader.read": "正文",
    "reader.ask": "问 AI",
    "reader.notes": "笔记",
    "reader.filing": "目录与标签",
    "reader.source": "来源链接",
    "reader.sourceHint": "仅用于打开和复制链接，清空后保存可恢复原地址。",
    "reader.tools": "快捷工具",
    "reader.cover": "封面",
    "reader.frames": "关键帧 {n} 帧",
    "reader.judgment": "判断",
    "reader.regenerate": "重新生成结构化",
    "reader.badLink": "请输入不含账号密码的 HTTP 或 HTTPS 链接",
    "reader.count": "{n} 字",
    "search": "搜索作品、爆款博主、笔记…",
    "gs.creators": "博主",
    "gs.radarVideos": "爆款雷达作品",
    "gs.items": "收藏夹作品",
    "gs.empty": "未找到匹配的博主、爆款作品或收藏。",
    "gs.loading": "搜索中…",
    "gs.viewAllCreators": "查看全部 {n} 位观测博主 →",
    "gs.viewAllVideos": "查看全部 {n} 条雷达作品 →",
    "gs.sourceRadar": "爆款观测",
    "gs.sourceFav": "收藏博主",
    "gs.sourceBoth": "观测+收藏",
    "gs.escHint": "↑↓ 选择 · Enter 打开 · Esc 关闭",
    "gs.openCreator": "查看博主主页",
    "gs.matchedCreatorsTitle": "匹配的观测博主（{n}）",
    "gs.autoAllStatusHint": "搜索已自动包含历史停用作者",
    "menu": "打开侧栏",
    "close": "关闭",
    "cancel": "取消",
    "save": "保存",
    "copy": "复制",
    "copied": "已复制",
    "theme": "切换深浅色",
    "settings": "设置",
    "ai.more": "更多模板",
    "sourceUnavailable": "链接已保存，请打开原文阅读。",
    "settings.data": "数据与高级",
    "settings.clip": "书签栏剪藏",
    "settings.developer": "开发者工具",
    "mcpHint": "含本机路径，录屏勿展开",
    "sync.warning": "来源同步异常",
    "sync.demo": "演示版不会连接账号。请在本机应用中设置来源同步。",
    "modules": "主模块",
    "module.library": "收藏夹",
    "subnav.library": "收藏视图",
    "subnav.radar": "雷达视图",
    "platforms": "来源平台",
    "platforms.library": "收藏来源",
    "platforms.radar": "雷达平台",
    "allPlatforms": "全部",
    "folders": "我的目录",
    "foldersView": "目录",
    "browseByFolder": "按目录",
    "platformBrowse": "平台浏览模式",
    "backFolders": "返回收藏夹",
    "backPlatformFolders": "返回{platform}目录",
    "newFolder": "新建目录",
    "editFolder": "编辑目录",
    "deleteFolder": "删除目录",
    "keepItems": "作品会保留在库中，移回未分类。",
    "unfiled": "未分类",
    "folder": "目录",
    "all": "全部作品",
    "unread": "未读",
    "radar": "爆款雷达",
    "radar.creatorsCount": "观测博主",
    "radar.viralCount": "爆款作品",
    "radar.todayCount": "今日新增",
    "radar.lastSync": "最近同步",
    "radar.neverSynced": "暂未同步",
    "radar.refreshPublic": "刷新公开源",
    "radar.refreshing": "刷新中…",
    "radar.refreshDone": "已检查 {c} 个公开频道 · 新增 {a} 条 · 更新 {u} 条",
    "radar.modeVideos": "爆款作品",
    "radar.modeCreators": "观测博主",
    "radar.modeDecons": "历史拆解",
    "radar.allPlatforms": "全部",
    "radar.plat.douyin": "抖音",
    "radar.plat.xiaohongshu": "小红书",
    "radar.plat.bilibili": "B站",
    "radar.plat.x": "X",
    "radar.plat.youtube": "YouTube",
    "radar.plat.wechat": "公众号",
    "radar.plat.weibo": "微博",
    "radar.plat.web": "网页",
    "radar.daysAriaLabel": "日期筛选",
    "radar.days.today": "今天",
    "radar.days.yesterday": "昨天",
    "radar.days.day_before_yesterday": "前天",
    "radar.days.7d": "近7天",
    "radar.days.30d": "近30天",
    "radar.days.all": "全部",
    "radar.viralOnly": "仅看爆款",
    "radar.hasBodyOnly": "有正文/拆解",
    "radar.legacyFavOnly": "历史待收",
    "radar.legacyFavBadge": "历史标记",
    "radar.subDecons": "历史拆解",
    "radar.subRefs": "跨库引用",
    "radar.emptyRefsTitle": "暂无跨库引用",
    "radar.emptyRefsHint": "补迁的历史跨库引用将在此集中展示并保留关联链接。",
    "radar.pinnedOnly": "仅看置顶",
    "radar.statusActive": "仅启用中",
    "radar.statusAll": "含历史停用",
    "radar.statusInactive": "仅历史停用",
    "radar.inactiveBadge": "历史停用",
    "radar.inactiveHint": "当前平台有 {n} 位历史停用博主（保持未启用，不自动恢复追踪）。",
    "radar.showInactiveBtn": "查看历史停用博主",
    "radar.viewDetail": "看详情",
    "radar.openInLibrary": "在收藏夹打开",
    "radar.tagStruct": "精读",
    "radar.tagViral": "拆解",
    "radar.tagTx": "原稿",
    "radar.tagKeyframes": "关键帧",
    "radar.tabStruct": "结构化正文",
    "radar.tabViral": "爆款拆解",
    "radar.tabTx": "原始逐字稿",
    "radar.tabDecons": "关联拆解记录",
    "radar.detailEmpty": "该分栏暂无已沉淀正文。",
    "radar.ctaTitle": "收入收藏夹，解锁完整精读工作流",
    "radar.ctaDesc": "收入本地收藏夹即可开启本作品专属 AI 对话、个人笔记、自动归类，并一键提取逐字稿与生成爆款拆解。",
    "radar.ctaClipBtn": "收入收藏夹并开启对话",
    "radar.ctaExtractBtn": "提取原文并精读",
    "radar.ctaTeardownBtn": "一键生成爆款拆解",
    "radar.ctaStructBtn": "生成结构化精读",
    "radar.ctaClipHint": "点击提取或拆解会自动将该作品纳入本地解析管线（零付费 API），完成后原地刷新。",
    "radar.hookPrefix": "钩子",
    "radar.typePrefix": "类型",
    "radar.medianLabel": "博主中位",
    "radar.searchDecons": "搜索拆解标题、作者、钩子公式…",
    "radar.emptyDeconsTitle": "暂无历史拆解记录",
    "radar.emptyDeconsHint": "可通过 CLI（`clipbrain radar-migrate-history --source <旧库>`）只读补迁历史正文与拆解记录。",
    "radar.sortVideo.score": "综合爆款分 ↓",
    "radar.sortVideo.ratio": "爆款倍率 ↓",
    "radar.sortVideo.newest": "最新发布 ↓",
    "radar.sortVideo.likes": "点赞 ↓",
    "radar.sortVideo.collects": "收藏 ↓",
    "radar.sortCreator.fans": "按粉丝数 ↓",
    "radar.sortCreator.delta_1d": "按日涨粉 ↓",
    "radar.sortCreator.viral": "按爆款数 ↓",
    "radar.sortCreator.latest": "按最新作品 ↓",
    "radar.searchVideos": "搜索标题、博主、钩子…",
    "radar.searchCreators": "搜索博主昵称、分组、简介…",
    "radar.clip": "收入收藏",
    "radar.clipped": "已在收藏",
    "radar.clipSuccess": "已收入 iClip 收藏库",
    "radar.clipAlready": "该作品已在收藏库中",
    "radar.openSource": "原文",
    "radar.viewWorks": "看作品",
    "radar.clearCreator": "查看全部",
    "radar.filteringCreator": "当前筛选博主",
    "radar.fansLabel": "粉丝",
    "radar.followsLabel": "关注",
    "radar.likesLabel": "获赞",
    "radar.likesCollectsLabel": "获赞与收藏",
    "radar.multiplierLabel": "爆款倍率",
    "radar.maxRatioLabel": "最高倍率",
    "radar.avgRatioLabel": "均 {v}",
    "radar.medianScoreLabel": "中位分 {v}",
    "radar.delta1dLabel": "日涨粉",
    "radar.viralLabel": "爆款数",
    "radar.worksLabel": "作品数",
    "radar.fansUnknown": "—",
    "radar.fansSuffix": "粉",
    "radar.avgLikes": "均赞 {v}",
    "radar.avgViews": "均播 {v}",
    "radar.noSnapshotHint": "暂无该作者粉丝/获赞快照，待同步或平台公开数据后自动补齐。",
    "radar.bioEmpty": "暂无个人简介",
    "radar.bioExpand": "展开简介",
    "radar.bioCollapse": "收起简介",
    "radar.openProfile": "原平台主页",
    "radar.backToCreators": "返回观测博主",
    "radar.sortWork.newest": "最新发布",
    "radar.sortWork.ratio": "爆款倍率 ↓",
    "radar.sortWork.likes": "点赞 ↓",
    "radar.sortWork.score": "互动分 ↓",
    "pdoc.entryTitle": "产品文档",
    "pdoc.entrySub": "软件说明 · 开发文档",
    "pdoc.nav": "文档",
    "pdoc.software": "软件说明",
    "pdoc.developer": "开发文档",
    "pdoc.scripts": "脚本",
    "pdoc.prompts": "Prompt 原文",
    "pdoc.copyPath": "复制路径",
    "pdoc.clear": "清空搜索",
    "pdoc.prev": "上一处（Shift + Enter）",
    "pdoc.next": "下一处（Enter）",
    "pdoc.retry": "重试",
    "pdoc.custom": "自定义",
    "pdoc.fallback": "资源不完整",
    "pdoc.other": "去「{name}」查找",
    "pdoc.entryCta": "阅读 →",
    "pdoc.title": "产品文档",
    "pdoc.updated": "更新于 {d}",
    "pdoc.searchPlaceholder": "搜索功能、脚本、Prompt…",
    "pdoc.quickNav": "快捷章节",
    "pdoc.chipFeatures": "功能清单",
    "pdoc.chipData": "数据口径",
    "pdoc.chipParity": "网页对照",
    "pdoc.chipTests": "测试案例",
    "pdoc.toc": "目录导航",
    "pdoc.copyRef": "复制引用",
    "pdoc.copiedRef": "已复制引用：{ref}",
    "pdoc.noMatches": "没有找到包含「{q}」的章节内容。",
    "pdoc.loading": "正在加载产品文档…",
    "pdoc.loadFailed": "产品文档加载失败。",
    "radar.pin": "置顶",
    "radar.pinned": "已置顶",
    "radar.scoreLabel": "爆款分",
    "radar.viralTag": "爆款",
    "radar.emptyVideosTitle": "暂无爆款雷达作品",
    "radar.emptyVideosHint": "可通过 CLI（`clipbrain radar-import-sqlite`）只读导入兼容库、调用 `/api/radar/import` 推送，或添加 YouTube 频道后点击「刷新公开源」。",
    "radar.emptyFilteredTitle": "当前筛选条件下暂无作品",
    "radar.emptyFilteredDayTitle": "{range}暂无匹配作品",
    "radar.emptyFilteredHint": "当前库共 {total} 条作品（最近同步：{sync}）。可切换日期、平台或重置筛选查看。",
    "radar.resetFilters": "重置筛选",
    "radar.emptyCreatorsTitle": "暂无匹配的观测博主",
    "radar.emptyCreatorsHint": "可调整筛选条件，或在下方添加观测博主。",
    "radar.addCreatorToggle": "+ 添加观测博主",
    "radar.addNickname": "博主昵称",
    "radar.addPlatform": "平台",
    "radar.addProfileUrl": "主页 / 频道链接",
    "radar.addFans": "粉丝数（选填）",
    "radar.addSubmit": "添加博主",
    "radar.creatorAdded": "已添加至爆款雷达",
    "layers": "知识分层",
    "layers.headTitle": "门口总览便签 · 全局 HEAD",
    "layers.copySummary": "复制 LOD 0 摘要",
    "layers.copyJson": "复制 MCP JSON",
    "layers.refresh": "刷新",
    "layers.funnelTitle": "资产加工漏斗",
    "layers.funnel.total": "总收藏",
    "layers.funnel.transcript": "完整逐字稿",
    "layers.funnel.structured": "结构化精读",
    "layers.funnel.teardown": "拆解 / 分镜",
    "layers.funnel.judgment": "已鉴真 / 笔记",
    "layers.funnel.skill": "沉淀 Skill",
    "layers.foldersTitle": "主夹分布",
    "layers.topicsTitle": "近 7 天高频主题簇（点击直筛）",
    "layers.backlogTitle": "待消化与高互动 Top 3",
    "layers.unclassified": "未分类",
    "layers.unstructured": "待结构化",
    "layers.unverified": "待鉴真",
    "layers.recallTitle": "意图目录卡 · 「做」层演练台",
    "layers.goal.research": "调研鉴真 (research)",
    "layers.goal.script": "写稿选题 (script)",
    "layers.goal.build": "工程造轮子 (build)",
    "layers.topicPlaceholder": "输入主题或原话关键词（留空扫描全范围）…",
    "layers.allPlatforms": "全部平台",
    "layers.allFolders": "全部目录",
    "layers.searchBtn": "检索",
    "layers.hintsBadge": "提示轨 <hint> · 与数据轨物理分离 · 防注入",
    "layers.tokensInfo": "本次 ~{est} tokens · 较全量省 ~{saved} tokens",
    "layers.runHint": "执行",
    "layers.openReader": "完整阅读页",
    "layers.inspectSlice": "下钻切片",
    "layers.sliceTitle": "按需切片精读 · 200 行硬上限",
    "layers.sliceEmpty": "点击左侧任意 LOD 1 目录卡或上方 <hint> 按钮，展开章节大纲、200 行切片与关联收藏。",
    "layers.view.outline": "大纲",
    "layers.view.structured": "结构化",
    "layers.view.transcript": "逐字稿",
    "layers.view.raw": "原文",
    "layers.view.notes": "笔记与判断",
    "layers.prevSlice": "上一段 200 行",
    "layers.nextSlice": "下一段 200 行",
    "layers.relatedTitle": "同源 / 同主题关联收藏",
    "layers.noSliceContent": "该视图暂无正文内容。",
    "layers.noRecall": "当前条件下无命中 LOD 1 目录卡。",
    "layers.asset.transcript": "逐字稿",
    "layers.asset.structured": "结构化",
    "layers.asset.teardown": "拆解",
    "layers.asset.storyboard": "分镜",
    "layers.asset.note": "笔记",
    "layers.asset.skill": "Skill",
    "layers.pagePrev": "上一页",
    "layers.pageNext": "下一页",
    "layers.subviewBoard": "三层看板 (LOD 0/1/2)",
    "layers.subviewInbox": "推 · 行动收件箱",
    "layers.inboxJump": "{n} 条 Prompt/Skill 待验收 →",
    "push.title": "推 · 行动收件箱",
    "push.subtitle": "零 Token 本地探针 · 纯文本 Prompt 无工具沙箱自动试跑 · Skill 与风险项强制人工确认",
    "push.scanBtn": "全库探针扫描",
    "push.scanning": "扫描中…",
    "push.filterAll": "全部",
    "push.filterReady": "🟢 自动试跑就绪",
    "push.filterConfirm": "🟡 需确认",
    "push.filterHandled": "已处理",
    "push.statReady": "就绪初稿",
    "push.statConfirm": "待确认",
    "push.statDetected": "待试跑",
    "push.empty": "当前筛选下暂无可执行 Prompt 或 Skill。点击右上角「全库探针扫描」执行零 Token 极速扫描。",
    "push.badgeSafe": "无工具纯文本沙箱",
    "push.badgeConfirm": "需你确认 · 禁止自动执行",
    "push.kindPrompt": "纯文本 Prompt",
    "push.kindSkill": "Skill / 脚本",
    "push.kindBlockedPrompt": "风险拦截 Prompt",
    "push.status.ready": "试跑就绪",
    "push.status.detected": "已探测待试跑",
    "push.status.running": "试跑中",
    "push.status.needs_confirm": "需你确认",
    "push.status.approved": "已采纳",
    "push.status.dismissed": "已忽略",
    "push.status.failed": "试跑失败",
    "push.modelHost": "Host-First 零 Key 就绪",
    "push.tplSummary": "提取的可复用 Prompt 模板",
    "push.skillSnippet": "提取的 Skill / 命令片段",
    "push.copyTpl": "复制模板",
    "chats": "历史会话",
    "chat.title": "AI 对话",
    "chat.sessions": "切换历史会话",
    "chat.newSession": "新建对话会话",
    "chat.newShort": "新会话",
    "chat.rename": "重命名会话",
    "chat.renamePlaceholder": "输入新会话标题…",
    "chat.delete": "删除会话",
    "chat.deleteConfirmTitle": "删除此对话会话？",
    "chat.deleteConfirmBody": "会话「{title}」下的全部对话记录将被永久删除。",
    "chat.deleted": "已删除会话",
    "chat.renamed": "已重命名会话",
    "chat.created": "已新建会话",
    "chat.noSessionsOption": "新对话",
    "chat.cliUnconfigured": "未配 CLI",
    "chat.cliUnconfiguredHint": "尚未配置本地 AI CLI。可前往「AI 设置」启用，或一键复制带上下文提问包发给任意 AI。",
    "chat.openSettings": "去 AI 设置",
    "chat.copyBundle": "复制上下文包",
    "chat.copiedBundle": "已复制带上下文提问包",
    "chat.copiedReply": "已复制回答",
    "chat.emptyHint": "从这篇内容开始",
    "chat.q1": "列出三个可执行的步骤",
    "chat.q2": "看看我的笔记漏了什么",
    "chat.q3": "提炼可复用的提示词",
    "chat.inputPlaceholder": "结合本条内容与笔记提问…",
    "chat.sendHint": "Enter 发送 · Shift+Enter 换行",
    "chat.send": "发送",
    "chat.thinking": "本地 AI CLI 思考中…",
    "chat.copy": "复制",
    "chat.appendNote": "沉淀进笔记",
    "chat.appendedNote": "已沉淀进个人笔记",
    "chat.msgCount": "{n} 条",
    "chat.historyDesc": "按最近活跃回看全库聊过的收藏，点击任意会话回到原对话。",
    "chat.historySearch": "搜索会话标题、收藏标题或对话片段…",
    "chat.historyEmpty": "还没有历史对话。打开任意收藏，在右侧「个人笔记」下方直接发问即可持久化保存。",
    "chat.openSession": "进入对话 →",
    "chat.radarBadge": "爆款雷达",
    "resize.tip": "拖动调整大小，双击恢复默认",
    "resize.reset": "已恢复默认尺寸",
    "push.copyHost": "一键复制发给宿主 AI 试跑",
    "push.previewTitle": "AI 试跑初稿预览",
    "push.guideTitle": "只读安全使用指南（服务端未执行任何命令）",
    "push.ctxPlaceholder": "补充你的背景信息，如：我是独立开发者，今年重点做 iClip…",
    "push.rerunBtn": "带背景重跑",
    "push.runBtn": "沙箱试跑",
    "push.approveBtn": "采纳完成",
    "push.dismissBtn": "忽略",
    "push.safetyTitle": "静态安全预检结果（Fail-Closed 硬防线）",
    "push.confirmGuideBtn": "确认并生成安全使用指南",
    "push.copyStepsBtn": "复制安全步骤",
    "push.scanDone": "已扫描 {scanned} 条 · 命中 {detected} 条 · 自动试跑 {ran} 条",
    "push.ranDone": "行动项已更新",
    "push.cat.shell_exec": "命令执行",
    "push.cat.sensitive_paths_creds": "敏感路径/凭据",
    "push.cat.prompt_injection": "提示词注入",
    "push.extUrls": "检出外链",
    "push.sourceItem": "查看原收藏",
    "push.inVideoTitle": "本条可执行 Prompt / Skill",
    "push.inVideoProbe": "提取本条 Prompt / Skill",
    "push.inVideoReprobe": "重新探测",
    "push.inVideoProbing": "探测中…",
    "push.inVideoEmptyHint": "零 Token 扫描本条是否包含可复用 Prompt 模板或 Agent Skill",
    "push.probeMatched": "已提取本条可执行 Prompt / Skill",
    "push.probeNone": "本条未检出可复用 Prompt 或 Skill",
    "push.saveToNoteBtn": "一键写入个人笔记",
    "push.savedToNote": "已写入个人笔记",
    "push.listBadge.promptReady": "Prompt 初稿就绪",
    "push.listBadge.promptDetected": "Prompt 待试跑",
    "push.listBadge.skillConfirm": "Skill 待确认",
    "push.listBadge.skillReady": "Skill 指南就绪",
    "push.listBadge.riskConfirm": "风险待确认",
    "creators": "博主",
    "skills": "技能库",
    "trash": "最近移除",
    "emptyTrash": "清空回收站",
    "permanent": "永久删除已移除的作品、库内笔记和技能？此操作无法撤销。",
    "restore": "恢复",
    "remove": "移入回收站",
    "removed": "已移至最近移除",
    "restored": "已恢复",
    "move": "移至目录",
    "moveBatch": "将已选 {n} 条移至目录",
    "read": "标为已读",
    "unreadBtn": "标为未读",
    "markScopeRead": "本页标已读 ({n})",
    "markedRead": "已将 {n} 条标为已读",
    "mcp": "复制 MCP 配置",
    "demo": "互动演示",
    "volatile": "刷新后还原，试写不落盘",
    "queue": "处理队列",
    "queueStats": "{n} 条待处理 · {f} 条失败或未完成",
    "queue.drawerTitle": "等待队列",
    "queue.idle": "队列空闲",
    "queue.pillActive": "处理中 {r} · 排队 {q}",
    "queue.pillRunning": "处理中 {r}",
    "queue.pillQueued": "排队 {q}",
    "queue.pillFail": "失败 {f}",
    "queue.live": "实时刷新中",
    "queue.summaryActive": "进行中 {r} · 等待 {q} · 失败 {f} · 刚完成 {d}",
    "queue.summaryIdle": "当前没有进行中或排队中的任务，可在此回看已完成与失败记录。",
    "queue.kpiRunning": "进行中",
    "queue.kpiQueued": "等待中",
    "queue.kpiFailed": "失败",
    "queue.kpiDone": "刚完成",
    "queue.secRunning": "正在处理",
    "queue.secQueued": "排队等待",
    "queue.secFailed": "失败待处理",
    "queue.secDone": "刚刚完成",
    "queue.emptyTitle": "队列当前空闲",
    "queue.emptyHint": "新增解析、语音转写、关键帧补抽与爆款拆解都会在这里实时展示顺位与步骤。",
    "queue.stepFmt": "步骤 {i}/{t}",
    "queue.waitFmt": "已等待 {t}",
    "queue.prioritize": "优先",
    "queue.cancel": "取消排队",
    "queue.retryOne": "重试",
    "queue.retryAll": "全部重试",
    "queue.clearRecent": "清已完成",
    "queue.targetItem": "收藏",
    "queue.targetRadar": "雷达",
    "queue.cardRunning": "处理中 · {step} {t}",
    "queue.cardQueued": "排队第 {pos} 位",
    "queue.cardFailed": "解析失败 · 点此重试",
    "queue.doneToastPrioritized": "已置顶为下一位（#1）",
    "queue.doneToastCancelled": "已移出排队（原条目保留）",
    "queue.doneToastRetried": "已重新加入队列（{n} 项）",
    "queue.doneToastCleared": "已清空 {n} 条已完成记录",
    "batch": "高级选项 · 批量处理",
    "batchHint": "按本机设置处理，可能会读取公开原文或将文本发给你配置的服务。",
    "process": "处理队列",
    "retry": "重试失败项",
    "add": "添加链接",
    "addHint": "可先收藏链接，或读取公开网页并保存原文。",
    "pattern": "拆解模板",
    "pattern.default": "综合分析",
    "pattern.extract_wisdom": "提炼观点",
    "pattern.viral_teardown": "爆款拆解",
    "pattern.fact_check": "真伪核查",
    "pattern.skill_distill": "提炼技能",
    "queueLink": "保存链接",
    "fetch": "读取原文",
    "import": "导入",
    "importTitle": "导入收藏",
    "format": "导出格式",
    "file": "选择文件",
    "bookmarks": "浏览器书签 · HTML",
    "importHint": "仅本机处理，自动跳过重复链接。总计不超过 32 MiB，Omnivore 单文件不超过 4 MiB。",
    "imported": "已导入 {n} 条，跳过重复 {d} 条",
    "oversize": "请选择小于 32 MiB 的文件。",
    "sample": "演示仅导入示例，不读取你的文件。",
    "sampleTitle": "周末阅读清单",
    "stage": "全部状态",
    "link": "仅链接",
    "source": "已有原文",
    "badge.transcript": "有逐字稿",
    "badge.captionOnly": "仅简介",
    "analysis": "已结构化",
    "skill": "含 Skill",
    "filterClassified": "按分类状态筛选",
    "filterFolder": "按具体目录筛选",
    "classifiedAll": "全部目录",
    "classifiedYes": "已分类",
    "classifiedNo": "未分类",
    "xType.filter": "按 X 体裁筛选",
    "xType.all": "全部",
    "xType.article": "长文 Article",
    "xType.video": "视频 Video",
    "xType.quote": "引用 Quote",
    "xType.link": "外链 Link",
    "xType.post": "短推 Post",
    "xType.badge.article": "长文",
    "xType.badge.video": "视频",
    "xType.badge.quote": "引用",
    "xType.badge.link": "外链",
    "xType.badge.post": "短推",
    "keyframes.title": "视频关键帧联系表",
    "keyframes.titleCount": "视频关键帧联系表（{n} 帧）",
    "keyframes.hint": "点击预览图查看高清原图",
    "keyframes.openFull": "查看原图",
    "keyframes.missing": "关键画面暂不可用（本地文件缺失）",
    "keyframes.visualReadyTitle": "已提取关键帧联系表（支持视觉融合精读）",
    "keyframes.visualReadyDesc": "当前视频无口播逐字稿，但已提取均匀关键帧网格，可直接生成视觉融合结构化精读。",
    "struct.visualKeyframesBadge": "视觉关键帧融合",
    "filterTeardown": "按爆款拆解状态筛选",
    "teardownAll": "全部拆解",
    "teardownYes": "已拆解",
    "teardownNo": "未拆解",
    "sort": "排序",
    "newest": "最近收藏",
    "unreadFirst": "未读优先",
    "updated": "最近更新",
    "oldest": "最早收藏",
    "title": "按标题",
    "prev": "上一页",
    "next": "下一页",
    "nothing": "暂无匹配作品",
    "noData": "收藏第一条作品",
    "emptyHint": "点击「添加链接」，或在「设置 → 来源同步」连接收藏平台。",
    "noResults": "试试其他关键词或筛选条件。",
    "clear": "清除筛选",
    "creatorStats": "收藏 {n} 条 · 未读 {u} 条",
    "folderStats": "{n} 条 · 已精读 {s} · 拆解 {t}",
    "folderStatsCore": "{n} 条 · 已精读 {s}",
    "folderUnread": "{n} 未读",
    "last": "最近收藏",
    "original": "原文",
    "transcript": "逐字稿",
    "tabStructured": "精读",
    "tabStoryboard": "分镜",
    "tabCreator30d": "TA 的作品",
    "viralTeardown": "拆解",
    "structuredCheck": "结构化与核查",
    "breakdown": "结构化拆解",
    "structure": "原文结构化",
    "check": "结构化判断 · 真伪核查",
    "teardown": "爆款拆解",
    "teardownDoneBadge": "爆款拆解",
    "summaryLabel": "作品简介",
    "noSummary": "暂无作品简介",
    "summary.expand": "展开全文",
    "summary.collapse": "收起",
    "rawCollapseTitle": "查看原始未排版逐字稿（核对零篡改）",
    "rawCollapseCaptionTitle": "查看视频简介文本（尚未提取完整逐字稿）",
    "rawEmptyNotice": "暂无原始逐字稿或正文（仅保存了链接或简介，不会拿简介冒充逐字稿）。",
    "likes": "点赞",
    "collects": "收藏",
    "shares": "分享",
    "comments": "评论",
    "views": "播放",
    "saveLikeRatio": "藏赞比",
    "unfavorite": "取消收藏",
    "refavorite": "恢复收藏",
    "unfavorited": "已取消收藏（可在最近移除中恢复）",
    "favorited": "已恢复收藏",
    "creatorHomeBack": "返回收藏列表",
    "creatorHomeMyFavs": "我收藏的 ({n})",
    "creatorHomeRecent30": "本地最近作品 ({n})",
    "creatorHomeWorks30": "本地最近作品 {n}",
    "creatorHomeViral30": "爆款 {n}",
    "creatorHomeEnter": "进入博主主页",
    "creatorHomeEmptyFavs": "暂未收藏该博主的其他作品。",
    "creatorHomeEmptyWorks": "本地暂无该博主的最近作品记录。",
    "creatorHomeCurrent": "当前阅读",
    "creatorHomeSavedBadge": "已收藏",
    "creatorHomeUnsavedBadge": "未收藏",
    "fc.title": "结构化判断",
    "fc.expand": "展开详情",
    "fc.recheck": "重新判断",
    "fc.generate": "生成结构化判断",
    "fc.running": "判断中…",
    "fc.idle": "核查事实、识别软广并评估内容价值。",
    "fc.done": "已完成判断",
    "fc.claims": "① 事实 vs 观点拆分",
    "fc.claim": "主张",
    "fc.claimType": "类型",
    "fc.rating": "评级",
    "fc.evidence": "判断依据",
    "fc.flaws": "② 关键推理漏洞",
    "fc.takeaway": "③ 去水后最合理版本",
    "fc.high_trust": "高可信",
    "fc.mixed": "需核验",
    "fc.high_risk": "高风险",
    "struct.title": "原文结构化",
    "struct.emptyTitle": "尚未生成原文结构化",
    "struct.emptyDesc": "用本机 AI 整理原文、核查观点，保留原始逐字稿。",
    "struct.emptyMissingDesc": "可在更多菜单中仅整理简介。",
    "struct.genBoth": "生成原文结构化与判断",
    "struct.genOnly": "仅生成结构化",
    "struct.captionOnlyAction": "仅整理简介",
    "struct.captionOnlyBadge": "基于简介整理（非完整逐字稿）",
    "struct.staleBadge": "旧精读待重算",
    "struct.partialBadge": "分段部分覆盖",
    "struct.blockedToast": "未获取到完整逐字稿，已中止全文精读；请先点击提取完整逐字稿，或选择「仅整理简介」。",
    "struct.rerun": "重新生成",
    "struct.running": "生成中…",
    "struct.done": "原文结构化已生成",
    "struct.editPrompt": "编辑结构化 Prompt",
    "sb.title": "全篇分镜",
    "sb.emptyTitle": "尚未生成全篇分镜",
    "sb.emptyDesc": "一键调用本机 AI 生成全篇分镜时间轴与画面拆解。",
    "sb.generate": "生成全篇分镜",
    "sb.rerun": "重新生成分镜",
    "sb.running": "生成中…",
    "sb.done": "全篇分镜已生成",
    "sb.editPrompt": "编辑分镜 Prompt",
    "sb.duration": "时长 {v}",
    "sb.cuts": "切点 {v}",
    "sb.avgShot": "均镜 {v}",
    "sb.cutRate": "切频 {v}",
    "notes": "个人笔记",
    "write": "写下想法、疑问或下一步…",
    "tags": "标签",
    "tagsHint": "用逗号分隔",
    "saving": "保存中…",
    "dirty": "待保存",
    "saved": "已保存",
    "inMemory": "仅试写",
    "saveNote": "保存笔记 (⌘S)",
    "copyLink": "复制链接",
    "copyQuote": "复制原话与出处",
    "copiedQuote": "已复制原话与出处",
    "matchFrom.transcript": "命中逐字稿原话",
    "matchFrom.raw_text": "命中原文原话",
    "matchFrom.personal_note": "命中个人笔记",
    "matchFrom.summary": "命中摘要",
    "matchFrom.analysis": "命中拆解",
    "matchFrom.title": "命中标题",
    "matchFrom.author": "命中于博主",
    "about": "关于与本地库",
    "aboutBundle": "应用标识",
    "aboutLibrary": "库位置",
    "aboutShortcuts": "快捷键",
    "aboutNote": "本地优先的阅读与知识收藏桌面应用，基于 ClipBrain 开源核心（MIT）。独立运行，不修改旧版库。",
    "open": "打开原文",
    "copySkill": "复制 SKILL.md",
    "noText": "当前仅收藏了链接，复制提示词时会尝试读取公开原文。",
    "noAnalysis": "复制提示词交给宿主 AI，再粘贴回复保存拆解。",
    "noSkill": "选择「提炼技能」模板，粘贴 AI 回复即可生成 SKILL.md。",
    "manual": "请手动复制已选中文本",
    "invalid": "请选择有效的 HTTP 或 HTTPS 链接。",
    "preview": "预览内置提示词",
    "ai.demoNote": "演示编辑仅在本页保留，预览固定使用内置模板。",
    "stat.classified": "已分类 {y} · 未分类 {n}",
    "stat.teardown": "已拆解 {y} · 待拆解 {n}",
    "lock.locked": "已手动锁定分类",
    "lock.unlocked": "允许 AI 自动分类",
    "lock.unlock": "解锁",
    "lock.lock": "锁定",
    "lock.hint": "手动选定目录后自动锁定，AI 分类不会覆盖；点击解锁可恢复自动分类。",
    "batch.select": "多选",
    "batch.selecting": "完成",
    "batch.count": "已选 {n} 项",
    "batch.selectPage": "全选本页",
    "batch.clear": "取消选择",
    "batch.classify": "AI 分类",
    "batch.teardown": "爆款拆解",
    "batch.move": "移至目录",
    "batch.read": "标已读",
    "batch.remove": "移除",
    "batch.restore": "恢复",
    "batch.running": "正在处理 {n} 条…",
    "batch.classifyDone": "已分类 {c} 条 · 跳过锁定 {l} 条 · 失败 {f} 条",
    "batch.teardownDone": "已拆解 {s} 条 · 跳过 {k} 条 · 失败 {f} 条",
    "batch.updated": "已更新 {n} 条作品",
    "batch.partial": "已更新 {n} 条作品 · 失败 {f} 条",
    "ai.menu": "AI 与 Prompt",
    "ai.tabCli": "本机 AI 工具",
    "ai.tabPrompts": "Prompt 模板",
    "ai.enabled": "启用AI 分类与爆款拆解",
    "ai.enabledCore": "启用 AI 分类与原文结构化",
    "reader.expand": "全屏阅读",
    "reader.collapse": "退出全屏",
    "reader.fontSize": "正文字号缩放",
    "captionOnly.title": "当前仅视频简介（未拿到完整逐字稿）",
    "captionOnly.desc": "不会拿简介冒充全文；一键提取完整口播逐字稿并生成结构化精读。",
    "captionOnly.action": "提取完整逐字稿并精读",
    "captionOnly.running": "提取中…",
    "captionOnly.done": "已提取完整逐字稿",
    "captionOnly.doneRestructured": "已提取完整逐字稿并重新生成精读",
    "captionOnly.doneStructureFailed": "逐字稿已拿到，但 AI 重新精读失败（旧精读待重算）",
    "captionOnly.doneStale": "逐字稿已拿到，旧精读待重新生成",
    "captionOnly.stillCaption": "仍仅拿到简介（未检测到可用字幕或音轨）",
    "ai.provider": "选择本机 AI 工具",
    "ai.displayName": "自定义名称（可选）",
    "ai.displayNameHint": "例如：我的本机 AI 助手",
    "ai.command": "可执行命令或路径",
    "ai.commandHint": "例如 claude 或 /usr/local/bin/my-cli",
    "ai.args": "参数模板（可选）",
    "ai.argsHint": "支持 {prompt} 占位符，留空走默认参数",
    "ai.useStdin": "通过标准输入 (stdin) 传入提示词",
    "ai.model": "模型",
    "ai.modelHint": "留空即使用工具默认模型",
    "ai.timeout": "超时时间（秒）",
    "ai.autoClassify": "同步新收藏后自动 AI 分类",
    "ai.autoStructure": "同步新收藏后自动原文结构化",
    "ai.testBtn": "测试连接",
    "ai.testing": "测试中…",
    "ai.saveConfig": "保存设置",
    "ai.configSaved": "AI 设置已保存",
    "ai.detected": "已找到：{path}",
    "ai.notDetected": "暂未在系统路径中检测到，可直接填写自定义命令路径或先安装该工具。",
    "ai.customHint": "支持接入任意本机命令行 AI 工具：在参数里写 {prompt} 或 {prompt_file}，或勾选通过 stdin 传入。",
    "ai.testOk": "连接成功（{ms} ms）· 返回：{out}",
    "ai.testFail": "连接失败：{err}",
    "ai.promptPlaceholder": "在这里编辑 Prompt 模板…",
    "ai.resetPrompt": "恢复默认",
    "ai.savePrompt": "保存模板",
    "ai.promptSaved": "Prompt 模板已保存生效",
    "ai.promptReset": "已恢复默认模板",
    "ai.promptCustom": "已自定义",
    "ai.promptCustomShadow": "已自定义（遮蔽插件默认）",
    "ai.promptCustomShadowShort": "遮蔽插件默认",
    "ai.promptPluginDefault": "来自插件默认",
    "ai.promptPluginDefaultWithId": "来自插件默认（{id}）",
    "ai.promptBuiltinDefault": "内置默认",
    "ai.promptDefault": "默认模板",
    "ai.promptVars": "可用变量（点击插入）：",
    "ai.classifyBtn": "AI 分类",
    "ai.classifying": "分类中…",
    "ai.classifyCard": "分类",
    "ai.classifyDone": "已归入「{folder}」",
    "ai.classifySkipped": "该作品已手动锁定分类，解锁后可重新 AI 分类",
    "ai.classifyReason": "AI 归类依据：{reason}",
    "ai.teardownBtn": "爆款拆解",
    "ai.teardownRerun": "重新拆解",
    "ai.teardownRunning": "拆解中…",
    "ai.teardownCard": "拆解",
    "ai.teardownDone": "爆款拆解已完成",
    "ai.teardownEmptyTitle": "尚未生成爆款拆解",
    "ai.teardownEmptyDesc": "一键调用本机 AI 提炼开场钩子、叙事结构、留存节奏与可复用公式。",
    "ai.teardownMeta": "拆解模型：{model} · {time}",
    "ai.editPrompts": "编辑拆解 Prompt",
    "clip.link": "收藏此页",
    "clip.hint": "将下方链接拖到浏览器书签栏。保持应用运行，在网页上点击书签即可收藏。",
    "clip.heading": "收藏这个网页？",
    "clip.note": "核对网址和参数后再加入本地队列。处理时才会读取网页内容。",
    "clip.confirm": "确认入队",
    "clip.invalid": "请选择不含账号密码的 HTTP 或 HTTPS 网页。",
    "host.copy": "复制提示词",
    "host.paste": "粘贴 AI 回复",
    "host.preparing": "正在准备原文…",
    "host.manual": "请手动复制已选中的提示词，粘贴到 AI 对话。",
    "host.review": "{title} · {pattern}。请先核对内容，保存将更新本条收藏的分析。",
    "host.export": "同时生成或更新 SKILL.md",
    "host.save": "保存拆解",
    "host.close": "完成",
    "host.placeholder": "在这里粘贴 AI 回复的 Markdown。",
    "host.noSource": "暂时没有可拆解的原文，请先核对来源或补充正文。",
    "host.copied": "已复制。发给常用的 AI，再将 Markdown 回复粘贴回来。",
    "host.truncated": "已复制提示词，包含原文前 24,000 个字符。",
    "host.saved": "拆解结果已保存到本地。",
    "host.savedSkill": "已保存拆解并导出 SKILL.md。",
    "toast.captured": "已保存原文，打开收藏即可复制提示词。",
    "toast.enterUrl": "请先输入链接。",
    "toast.queuedUrl": "链接已加入队列",
    "toast.alreadyProcessing": "条目正在处理中（未重复入队）。",
    "toast.error": "出错：{msg}",
    "sync.title": "来源同步",
    "sync.advanced": "高级设置",
    "sync.initialBadge": "首次同步近 {days} 天的收藏，共可导入 {cap} 条，已导入 {used} 条",
    "sync.windowEnable": "定时同步时段（避开发稿时段）",
    "sync.windowHint": "开始和结束时间不能相同",
    "sync.windowSaved": "同步时段已保存",
    "sync.saveWindow": "保存时段",
    "sync.directory": "来源目录",
    "sync.emptyHint": "还没有可用的来源。请在高级设置里查看安装目录，或先粘贴链接收藏。",
    "sync.refresh": "刷新来源",
    "sync.discovery": "部分来源加载失败，请检查来源目录后刷新",
    "sync.authStart": "扫码登录",
    "sync.authorize": "去授权",
    "sync.authPoll": "我已扫码，确认连接",
    "sync.confirm": "确认连接",
    "sync.scan": "请用{platform}扫码并在手机上确认",
    "sync.approve": "请在{platform}完成授权，再确认连接",
    "sync.pending": "还未收到授权，请在手机上确认后重试",
    "sync.syncNow": "立即同步",
    "sync.busy": "处理中…",
    "sync.syncing": "正在同步…",
    "sync.boundSyncing": "已连接 · 同步中",
    "sync.historyPreview": "补更早历史",
    "sync.historyTitle": "选择要补录的收藏",
    "sync.historySummary": "共 {total} 条 · 新增 {fresh} 条 · 已收藏 {dup} 条",
    "sync.historyConfirm": "补录所选",
    "sync.historyDone": "已补录 {n} 条收藏",
    "sync.historyNext": "下一页",
    "sync.historyReset": "从头查看",
    "sync.detailPlaceholder": "粘贴视频链接或作品编号",
    "sync.biliPlaceholder": "粘贴 B 站视频链接或 BV 号",
    "sync.import": "导入",
    "sync.detailSaved": "已导入收藏",
    "sync.detailDuplicate": "这条视频已在收藏中",
    "sync.unbind": "断开连接",
    "sync.unbindConfirm": "断开后将停止同步，已有收藏和笔记会保留。",
    "sync.auto": "自动同步",
    "sync.saveConfig": "保存设置",
    "sync.bound": "已连接",
    "sync.unbound": "未连接",
    "sync.more": "更多",
    "sync.port": "端口设置",
    "sync.relogin": "重新登录",
    "sync.hint": "自动同步收藏视频",
    "sync.xhsHint": "同步收藏笔记，建议使用小号扫码",
    "sync.xHint": "同步范围：{scope}（本地 Cookie / bird 会话）",
    "sync.xScopeDegraded": "实际覆盖：{scope}",
    "sync.githubHint": "同步 Star 仓库与 README",
    "sync.youtubeName": "YouTube 播放列表",
    "sync.youtubeHint": "免登录同步公开或不列出播放列表（零 Cookie）",
    "sync.youtubeGuide": "一步上手：在 YouTube 新建「不列出（Unlisted）」或公开播放列表，粘贴链接或 ID（支持多个，换行或逗号分隔），保存后即可「立即同步」。不支持私密「稍后观看(WL)/点赞(LL)」。",
    "sync.youtubePlaceholder": "https://www.youtube.com/playlist?list=PL...（支持多个，换行或逗号分隔）",
    "sync.youtubeReady": "已配置",
    "sync.youtubeUnconfigured": "待配置",
    "sync.playlistUrlsLabel": "播放列表链接或 ID",
    "sync.syncDone": "已同步 {n} 条",
    "sync.upToDate": "已是最新",
    "sync.justNow": "刚刚",
    "sync.scheduled": "将在 {time} 开始同步",
    "sync.retry": "重试",
    "sync.error": "暂时无法连接，请稍后重试",
    "sync.quota": "今日同步次数已达上限，明天会自动继续",
    "sync.manualQuota": "今日同步次数已达上限，请明天再试",
    "sync.rate": "平台限流中，请稍后重试",
    "sync.xhsOffline": "未检测到小红书连接服务，请确认已启动",
    "sync.cliMissing": "未检测到抖音授权工具，请先安装",
    "sync.ghCliMissing": "未检测到 GitHub CLI (`gh`)，请先安装并运行 `gh auth login`",
    "sync.quiet": "为避免影响发稿，已暂停同步 2 小时",
    "sync.paused": "同步已暂停，请稍后再试",
    "sync.inProgress": "该来源正在另一进程中同步，已跳过重复执行",
    "sync.tokenExpiresIn": "令牌约剩 {h} 小时 {m} 分钟到期",
    "sync.tokenExpiresSoon": "令牌约剩 {m} 分钟到期",
    "sync.tokenExpiredNow": "授权令牌已过期，请本人重新扫码",
    "sync.verify": "请先在平台完成验证，再重新登录",
    "sync.expired": "登录已失效，请重新登录",
    "sync.changed": "账号已变更，请切回原账号，或在更多中断开连接",
    "sync.unsupported": "当前服务不支持读取收藏，请更新后重试",
    "sync.outside": "当前不在同步时段，请在高级设置中查看时间",
    "sync.invalid": "无法导入，请检查视频链接或编号",
    "sync.previewExpired": "请重新查看历史收藏后再补录",
    "sync.settingsError": "请检查设置后重试",
  },
};

const $ = id => document.getElementById(id);
const demo = window.clipbrainDemo;
const params = new URLSearchParams(location.search);
const desktop = !demo && params.get("desktop") === "1";
if (desktop) document.documentElement.dataset.desktopShell = "1";
function preference(key, value) {
  if (demo) return;
  try {
    if (value === undefined) return localStorage.getItem("clipbrain_" + key) || localStorage.getItem(key === "lang" ? "favbrain_lang" : "favbrain_theme");
    localStorage.setItem("clipbrain_" + key, value);
  } catch { /* Private webviews need no persistent preferences. */ }
}
let currentLang = (params.get("lang") || preference("lang") || navigator.language).startsWith("zh") ? "zh" : "en";
function t(key, vars = {}) {
  return (I18N[currentLang][key] || key).replace(/\{(\w+)\}/g, (match, k) => (Object.hasOwn(vars, k) ? String(vars[k] ?? "") : match));
}

const icons = {
  library: "M3 4h7v7H3zM14 4h7v7h-7zM3 15h7v6H3zM14 15h7v6h-7z",
  layers: "M12 3L2 8l10 5 10-5-10-5zM2 13l10 5 10-5M2 18l10 5 10-5",
  unread: "M3 6v13h18V6H3zm1 1 8 6 8-6",
  creators: "M15 20v-2a5 5 0 0 0-5-5H8a5 5 0 0 0-5 5v2m9-13a3 3 0 1 1-6 0 3 3 0 1 1 6 0zm4-3a3 3 0 0 1 0 6m1 3q4 1 4 6",
  skill: "M10 5q0 8 8 8-8 0-8 8 0-8-8-8 8 0 8-8zm8-3v6m-3-3h6m-2 12v4m-2-2h4",
  sparkle: "M12 3l2.2 6.2L20 11.5l-5.8 2.3L12 20l-2.2-6.2L4 11.5l5.8-2.3z",
  flame: "M12 3c2 3 6 5.5 6 10a6 6 0 1 1-12 0c0-2.5 1.3-4.6 2.8-6.2.3 1.8 1.2 2.9 2.2 3.2C10.5 7.4 11.2 5 12 3z",
  lock: "M7 11V8a5 5 0 0 1 10 0v3M5 11h14v9H5z",
  check: "M5 5h14v14H5zM8.5 12l2.5 2.5L16 9.5",
  trash: "M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15m-9 4v7m4 0v-7",
  folder: "M2 6q0-2 2-2h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2z",
  plus: "M12 5v14M5 12h14", close: "M6 6l12 12M6 18 18 6",
  more: "M5 12h.1m6.9 0h.1m6.9 0h.1", menu: "M3 6h18M3 12h18M3 18h18",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0zm-2 5 6 6",
  sort: "M4 6h10M4 11h7m-7 5h4m9-8v12m-3-3 3 3 3-3",
  filter: "M3 7h3m4 0h11M3 17h11m4 0h3M10 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0zm8 10a2 2 0 1 1-4 0 2 2 0 1 1 4 0z",
  import: "M12 3v12M7 10l5 5 5-5M4 15v5h16v-5",
  book: "M12 6C9 4 6 4 2 5v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-4-1-7-1-10 1Zm0 0v14",
  bookmark: "M6 3h12v18l-6-4-6 4z",
  bookmarkOff: "M6 3h12v12M6 3v18l6-4 3 2M3 3l18 18",
  heart: "M12 20.5s-7-4.5-9-9C1.5 8 3.5 4.5 7 4.5c2 0 3.6 1.1 5 2.8 1.4-1.7 3-2.8 5-2.8 3.5 0 5.5 3.5 4 7-2 4.5-9 9-9 9z",
  share: "M4 12v7a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-7M16 6l-4-4-4 4M12 2v13",
  comment: "M21 15a2 2 0 0 1-2 2H8l-5 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z",
  eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7-10-7-10-7zm10-3a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  film: "M3 5h18v14H3zM7 5v14M17 5v14M3 9h4M17 9h4M3 15h4M17 15h4",
  shield: "M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7l8-4zm-3 9l2 2 4-4",
  plug: "M8 3v5m8-5v5M5 8h14v2a7 7 0 0 1-14 0zm7 9v4",
  moon: "M20 14A9 9 0 0 1 10 3a9 9 0 1 0 10 11z",
  bolt: "M14 2 4 14h7l-1 8 10-12h-7z", prev: "M15 5l-7 7 7 7", next: "M9 5l7 7-7 7",
  read: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0zM8 12l3 3 5-6",
  source: "M5 3h10l4 4v14H5zm4 8h6m-6 4h5",
  analysis: "M4 19V9m5 10V4m6 15v-7m5 7V7",
  restore: "M3 10a9 9 0 1 1 2 8M3 4v6h6",
  link: "M9 15l6-6m-4-2 3-3a5 5 0 0 1 7 7l-3 3m-5 3-3 3a5 5 0 0 1-7-7l3-3",
  pen: "m4 16 12-12 4 4L8 20l-5 1zm10-10 4 4", save: "M4 3h13l3 3v15H4zm4 0v6h8V3M8 21v-8h8v8",
  info: "M12 22a10 10 0 1 1 0-20 10 10 0 0 1 0 20zm0-11v5m0-8h.01",
  sync: "M21 12a9 9 0 0 1-15.4 6.4L3 16m0 4v-4h4M3 12a9 9 0 0 1 15.4-6.4L21 8m0-4v4h-4",
  expand: "M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7",
  collapse: "M4 14h6v6M20 10h-6V4M14 10l7-7M10 14l-7 7",
  quote: "M7 11h4v6H5v-5a6 6 0 0 1 6-6v2a4 4 0 0 0-4 3zm10 0h4v6h-6v-5a6 6 0 0 1 6-6v2a4 4 0 0 0-4 3z",
  douyin: "M12 15a4 4 0 1 1-4-4m4 4V3q1 6 7 6",
  xiaohongshu: "M3 5q4-2 9 1 5-3 9-1v14q-5-2-9 1-5-3-9-1zm9 1v14",
  bilibili: "M3 7h18v13H3zM7 3l4 4m6-4-4 4m-5 5v3m8-3v3",
  youtube: "M3 5h18v14H3zm7 4 5 3-5 3z", x: "M4 4h5l11 16h-5zM20 4l-6 7m-4 3-6 6",
  github: "M6 9l-4 4 4 4m12-8 4 4-4 4M14 5l-4 15",
  podcast: "M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4",
  web: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0zM3 12h18M12 3q-8 9 0 18 8-9 0-18",
};
function icon(key) {
  return `<svg class="svg" viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[key] || icons.library}"/></svg>`;
}
const platforms = {
  douyin: ["Douyin","抖音"], xiaohongshu: ["Xiaohongshu","小红书"], bilibili: ["Bilibili","B站"],
  youtube: ["YouTube"], x: ["X"], github: ["GitHub"], podcast: ["Podcast","播客"], web: ["Web","网页"],
};
const WECHAT_PLATFORM_KEYS = new Set(["wechat", "wechat_mp", "wechat-mp", "weixin", "mp", "gzh", "公众号", "微信公众号"]);
function isWechatPlatform(key) {
  return WECHAT_PLATFORM_KEYS.has(String(key || "").trim().toLowerCase());
}
function platformKey(key) {
  if (["xiaoyuzhou","podcast_rss"].includes(key)) return "podcast";
  return Object.hasOwn(platforms, key) ? key : "web";
}
function sourceLabel(key) {
  if (isWechatPlatform(key)) return t("radar.plat.wechat");
  const [en,zh] = platforms[platformKey(key)];
  return currentLang === "zh" && zh ? zh : en;
}
const PLATFORM_LOGOS = {
  douyin: {
    d: "M12.5 2h3c.2 1.8 1.2 3.3 2.9 4.1.5.2 1 .4 1.6.4v3c-1.5 0-3-.5-4.2-1.3v6.2a5.8 5.8 0 1 1-5-5.7v3.1a2.7 2.7 0 1 0 1.7 2.5V2z",
  },
  xiaohongshu: {
    d: "M3.2 7.5h1.5v7.6c0 1-.4 1.6-1.3 1.8l-.6-.9c.3-.2.4-.5.4-.9V7.5zm2.5 2.1h1.2l-.4 3.9H5.4l.3-3.9zm-4 0h1.2l.3 3.9H2l-.3-3.9zm6.2-2.1h2.7l-1 2.2h1.2L9.3 13h1.3l-.7 1.5H7.2l1.3-2.9H7.3l1.3-2.6H7.9V7.5zm4.5 1.1h4.1v1.4h-1.3v3.2h1.4v1.4h-4.3v-1.4h1.4v-3.2h-1.3V8.6zm5.5-.8h1.5v1.6h1.9c.9 0 1.5.6 1.5 1.5v2.4c0 .8-.5 1.3-1.4 1.3h-1v-1.3h.6c.2 0 .3-.1.3-.3v-1.8c0-.2-.1-.3-.4-.3h-1.5v4.3h-1.5v-4.3h-1.1V9.4h1.1V7.8z",
  },
  bilibili: {
    d: "M17.8 4.7h.9a5.2 5.2 0 0 1 5.3 5.3v7.3a5.2 5.2 0 0 1-5.3 5.3H5.3A5.2 5.2 0 0 1 0 17.3V10a5.2 5.2 0 0 1 5.3-5.3h.8L4.9 3.5a1.2 1.2 0 1 1 1.7-1.7l2.9 2.9h5l2.9-2.9a1.2 1.2 0 1 1 1.7 1.7l-1.3 1.2zM5.3 7.3A2.7 2.7 0 0 0 2.6 10v7.3A2.7 2.7 0 0 0 5.3 20h13.4a2.7 2.7 0 0 0 2.7-2.7V10a2.7 2.7 0 0 0-2.7-2.7H5.3zm2.7 3.8a1.3 1.3 0 0 1 1.3 1.3v1.2a1.3 1.3 0 0 1-2.6 0v-1.2A1.3 1.3 0 0 1 8 11.1zm8 0a1.3 1.3 0 0 1 1.3 1.3v1.2a1.3 1.3 0 0 1-2.6 0v-1.2a1.3 1.3 0 0 1 1.3-1.3z",
  },
  youtube: {
    d: "M22.5 7.2a2.8 2.8 0 0 0-2-2C18.8 4.7 12 4.7 12 4.7s-6.8 0-8.5.5a2.8 2.8 0 0 0-2 2C1 9 1 12 1 12s0 3 .5 4.8a2.8 2.8 0 0 0 2 2c1.7.5 8.5.5 8.5.5s6.8 0 8.5-.5a2.8 2.8 0 0 0 2-2C23 15 23 12 23 12s0-3-.5-4.8zM9.8 15.2V8.8L15.4 12l-5.6 3.2z",
  },
  x: {
    d: "M17.8 3h3l-6.6 7.6L22 21h-6.1l-4.8-6.2L5.7 21h-3l7.1-8.1L2.3 3h6.3l4.3 5.7L17.8 3zm-1 16.2h1.7L7.4 4.7H5.6l11.2 14.5z",
  },
  github: {
    d: "M12 2a10 10 0 0 0-3.2 19.5c.5.1.7-.2.7-.5v-1.7c-2.8.6-3.4-1.2-3.4-1.2-.5-1.2-1.1-1.5-1.1-1.5-.9-.6.1-.6.1-.6 1 .1 1.5 1 1.5 1 .9 1.5 2.4 1.1 3 .8.1-.6.3-1.1.6-1.3-2.2-.3-4.6-1.1-4.6-4.9 0-1.1.4-2 1-2.7-.1-.2-.4-1.3.1-2.7 0 0 .8-.3 2.7 1a9.4 9.4 0 0 1 5 0c1.9-1.3 2.7-1 2.7-1 .5 1.4.2 2.5.1 2.7.6.7 1 1.6 1 2.7 0 3.8-2.4 4.6-4.6 4.9.4.3.7.9.7 1.9V21c0 .3.2.6.7.5A10 10 0 0 0 12 2z",
  },
  podcast: {
    stroke: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zm7 9a7 7 0 0 1-14 0m7 7v2m-4 0h8",
  },
  wechat: {
    d: "M9.5 4C5.4 4 2 6.8 2 10.3c0 2 1.1 3.7 2.8 4.9L4 18l3-1.5c.8.2 1.6.3 2.5.3 4.1 0 7.5-2.8 7.5-6.3S13.6 4 9.5 4zm-2.5 5a1 1 0 1 1 0 2 1 1 0 0 1 0-2zm5 0a1 1 0 1 1 0 2 1 1 0 0 1 0-2zm4.8 2.6c3 0 5.2 2 5.2 4.5 0 1.4-.8 2.7-2 3.5l.6 2-2.2-1.1c-.5.1-1 .2-1.6.2-2.8 0-5.1-1.9-5.2-4.3 3.4-.3 6.1-2.5 6.4-5.4.4.3.8.6.8.6z",
  },
  web: {
    stroke: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18",
  },
};
function platformIcon(key, sizeClass = "") {
  const k = isWechatPlatform(key) ? "wechat" : platformKey(key);
  const logo = PLATFORM_LOGOS[k] || PLATFORM_LOGOS.web;
  const strokeCls = logo.stroke ? " is-stroke" : "";
  const extra = sizeClass ? " " + sizeClass : "";
  const inner = logo.stroke
    ? `<path d="${logo.stroke}"/>`
    : `<path d="${logo.d}"/>`;
  return `<span class="plat-icon is-${k}${strokeCls}${extra}" data-plat-icon="${k}" aria-hidden="true"><svg viewBox="0 0 24 24">${inner}</svg></span>`;
}
function formatCompactCount(val) {
  const n = Number(val) || 0;
  if (n <= 0) return "0";
  const fmt = (v, suffix) => v.toFixed(1).replace(/\.0$/, "") + suffix;
  if (currentLang === "zh") {
    if (n >= 100000000) return fmt(n / 100000000, "亿");
    if (n >= 10000) return fmt(n / 10000, "万");
  } else {
    // English uses SI-style K/M/B (1e8 is 100M, not 1B).
    if (n >= 1000000000) return fmt(n / 1000000000, "B");
    if (n >= 1000000) return fmt(n / 1000000, "M");
    if (n >= 10000) return fmt(n / 1000, "K");
  }
  return Math.round(n).toLocaleString("en-US");
}
function renderMetrics(x, { showRatio = false, showViews = false } = {}) {
  const likes = Number(x?.likes) || 0;
  const collects = Number(x?.collects) || 0;
  const shares = Number(x?.shares) || 0;
  const comments = Number(x?.comments) || 0;
  const views = Number(x?.views) || 0;
  // Nothing captured (all zero) is not a real "0": hide the whole row instead of showing four zeros.
  if (!likes && !collects && !shares && !comments && !(showViews && views > 0)) return "";
  const parts = [
    `<span class="pf-metric" title="${esc(t("likes"))}">${icon("heart")}<b>${esc(formatCompactCount(likes))}</b></span>`,
    `<span class="pf-metric" title="${esc(t("collects"))}">${icon("bookmark")}<b>${esc(formatCompactCount(collects))}</b></span>`,
    `<span class="pf-metric" title="${esc(t("shares"))}">${icon("share")}<b>${esc(formatCompactCount(shares))}</b></span>`,
    `<span class="pf-metric" title="${esc(t("comments"))}">${icon("comment")}<b>${esc(formatCompactCount(comments))}</b></span>`,
  ];
  if (showViews && views > 0) {
    parts.unshift(`<span class="pf-metric" title="${esc(t("views"))}">${icon("eye")}<b>${esc(formatCompactCount(views))}</b></span>`);
  }
  if (showRatio && likes > 0 && collects > 0) {
    const pct = Math.round((collects / likes) * 100);
    parts.push(`<span class="pf-metric-ratio">${esc(t("saveLikeRatio"))} ${pct}%</span>`);
  }
  return parts.join("");
}
// Negative cache: item ids whose /cover request already failed this session, so re-renders
// (busy toggles, refresh, sync polling) never fire the same failing request again.
const failedCovers = new Set();
const coverOk = id => !failedCovers.has(String(id));
const DEFAULT_CAPS = { skill_distiller: false, viral_teardown: false, storyboard: false };
const READER_ZOOM_MIN = 85;
const READER_ZOOM_MAX = 160;
const READER_ZOOM_STEP = 10;
const PROMPT_CAPABILITIES = { viral_teardown: "viral_teardown", storyboard: "storyboard", skill_distill: "skill_distiller" };
const PATTERN_CAPABILITIES = { viral_teardown: "viral_teardown", skill_distill: "skill_distiller" };
const PROMPT_ORDER = ["classify", "structure", "fact_check", "storyboard", "viral_teardown", "x_structure", "skill_distill"];
const VIRAL_RATIO_THRESHOLD = 3.0;
const state = {
  view: "all", platform: "", author: "", folder: "", page: 0,
  classified: "all", teardown: "all", xType: "all", xTypeCounts: null,
  libraryMemory: { view: "all", platform: "", folder: "", author: "", classified: "all", teardown: "all", xType: "all" },
  selectMode: false, selectedIds: new Set(), itemBusy: new Set(), batchBusy: false,
  data: {}, platformFolders: null, patterns: [], rows: [], activeItem: null,
  capabilities: { ...DEFAULT_CAPS },
  enabledPlugins: [],
  readerExpanded: false,
  readerZoom: 100,
  creatorHome: { author: "", platform: "", subtab: "works30", sort: "newest", bioExpanded: false, data: null, loading: false, error: "", seq: 0 },
  creatorHomeSeq: 0,
  creatorWorksCache: new Map(),
  productDoc: { docs: null, key: "software", error: "", query: "", sections: [], activeSecId: "", loadPromise: null, hits: [], position: 0 },
  aiConfig: null, aiPresets: [], aiPrompts: [], activePromptKey: "classify",
  noteChat: {
    itemId: 0,
    radarVideoKey: "",
    targetKey: "",
    sessions: [],
    activeSessionId: 0,
    messages: [],
    cliConfigured: false,
    modelLabel: "",
    copyPromptBundle: "",
    sending: false,
    optimisticUserText: "",
    renaming: false,
    loadVersion: 0,
  },
  recentChats: {
    sessions: [],
    query: "",
    loading: false,
    composing: false,
  },
  globalSearch: {
    query: "",
    open: false,
    loading: false,
    seq: 0,
    activeIndex: -1,
    data: null,
    error: "",
  },
  radar: {
    mode: "videos",
    platform: "all",
    overview: null,
    videos: [],
    videosTotal: 0,
    videosOffset: 0,
    videosLimit: 30,
    videoDays: "all",
    viralOnly: false,
    hasBodyOnly: false,
    legacyFavOnly: false,
    videoSort: "score",
    query: "",
    videoQuery: "",
    creatorKey: "",
    creatorLabel: "",
    creatorProfile: null,
    creatorProfileLoading: false,
    creatorProfileKeyInFlight: "",
    creatorProfileSeq: 0,
    creatorBioExpanded: false,
    creators: [],
    creatorsTotal: 0,
    creatorsOffset: 0,
    creatorsLimit: 100,
    creatorStatus: "active",
    creatorsInactiveIncluded: false,
    pinnedOnly: false,
    creatorSort: "fans",
    creatorQuery: "",
    matchedCreators: [],
    matchedCreatorsTotal: 0,
    decons: [],
    deconsTotal: 0,
    deconsOffset: 0,
    deconsLimit: 30,
    deconQuery: "",
    deconSubMode: "decons",
    refs: [],
    refsTotal: 0,
    refsOffset: 0,
    refsLimit: 30,
    detail: null,
    detailTab: "structured",
    loading: false,
    refreshing: false,
    composing: false,
    pendingRender: false,
    busyKeys: new Set(),
    loadVersion: 0,
  },
  layers: {
    subview: "board",
    head: null,
    recall: null,
    slice: null,
    goal: "research",
    topic: "",
    platform: "",
    folderId: "",
    offset: 0,
    limit: 8,
    selectedId: null,
    sliceView: "outline",
    lineStart: 1,
    lineEnd: 200,
    activeHints: [],
    activeMeta: null,
    loadingHead: false,
    loadingRecall: false,
    loadingSlice: false,
  },
  pushActions: {
    filter: "all",
    queue: null,
    loading: false,
    scanning: false,
    busyIds: {},
    ctxDrafts: {},
  },
  queue: {
    snapshot: null,
    runningMap: new Map(),
    queuedMap: new Map(),
    failedMap: new Map(),
    pollTimer: null,
    tickTimer: null,
    serverOffsetMs: 0,
    prevActiveKeys: new Set(),
    busyAction: false,
    seq: 0,
  },
};
const BASE_PATH_RE = /^(\/[A-Za-z0-9][A-Za-z0-9._-]{0,63})*$/;
function normalizeBasePath(raw) {
  const v = String(raw || "").trim();
  if (!v || v === "/") return "";
  if (v.includes("//") || v.includes("\\") || v.includes("..")) return "";
  const trimmed = v.endsWith("/") ? v.slice(0, -1) : v;
  return BASE_PATH_RE.test(trimmed) ? trimmed : "";
}
function readBasePath() {
  try {
    const meta = document.querySelector?.('meta[name="iclip-base-path"]');
    return normalizeBasePath(meta?.getAttribute?.("content") ?? meta?.content ?? "");
  } catch {
    return "";
  }
}
const BASE_PATH = readBasePath();
function withBasePath(path) {
  const raw = String(path || "");
  if (!raw || !BASE_PATH) return raw;
  if (raw.startsWith("data:") || raw.startsWith("blob:") || /^https?:\/\//i.test(raw)) return raw;
  if (raw === BASE_PATH || raw.startsWith(BASE_PATH + "/")) return raw;
  if (raw.startsWith("/")) return BASE_PATH + raw;
  return raw;
}
function stripBasePath(path) {
  const raw = String(path || "").trim();
  if (!raw || !BASE_PATH) return raw;
  if (raw.startsWith(BASE_PATH + "/")) return raw.slice(BASE_PATH.length);
  return raw;
}
const X_TYPE_ORDER = ["all", "article", "video", "quote", "link", "post"];
const KEYFRAME_BASENAME_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.(?:jpg|jpeg|png|webp)$/i;
const SAFE_KEYFRAME_URL_RE = /^\/api\/assets\/keyframes\/(?:[A-Za-z0-9][A-Za-z0-9._-]{0,63}\/)?[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.(?:jpg|jpeg|png|webp)$/i;
const SAFE_CROSS_FEED_ASSET_URL_RE = /^\/api\/cross-feed\/asset\/[a-z0-9][a-z0-9_-]{0,31}\/[A-Za-z0-9][A-Za-z0-9._-]{0,127}\/(?:[A-Za-z0-9][A-Za-z0-9._-]{0,63}\/){0,2}[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.(?:jpg|jpeg|png|webp|gif)$/i;
const DEMO_KEYFRAME_DATA_RE = /^data:image\/(?:svg\+xml|png);base64,[A-Za-z0-9+/=]+$/;
const INLINE_KEYFRAME_MD_RE = /^!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)$/;
function isSafeKeyframeAssetUrl(url) {
  const clean = String(url || "").trim();
  if (!clean || clean.includes("..") || clean.includes("\\") || clean.includes("%")) return false;
  if (SAFE_KEYFRAME_URL_RE.test(clean) || SAFE_CROSS_FEED_ASSET_URL_RE.test(clean)) return true;
  return Boolean(demo) && DEMO_KEYFRAME_DATA_RE.test(clean);
}
function renderBlockedMarkdownImage(altText) {
  const altEsc = escapeHtml(String(altText || "").trim());
  return altEsc ? `<p class="pf-md-img-blocked" data-blocked-img="1">${altEsc}</p>` : "";
}
function renderInlineKeyframeFigure(altText, srcUrl) {
  const rawSrc = String(srcUrl || "").trim();
  if (!isSafeKeyframeAssetUrl(rawSrc)) return "";
  const altClean = String(altText || "").trim();
  const altEsc = escapeHtml(altClean);
  const srcEsc = escapeHtml(withBasePath(rawSrc));
  const cap = altEsc ? `<figcaption>${altEsc}</figcaption>` : "";
  return `<figure class="pf-inline-keyframe"><img class="pf-inline-keyframe-img" src="${srcEsc}" role="button" tabindex="0" alt="${altEsc}" loading="lazy" decoding="async" data-lightbox-src="${srcEsc}" data-lightbox-title="${altEsc}">${cap}</figure>`;
}
function safeKeyframesUrl(x) {
  if (!x) return "";
  if (demo) {
    const demoUrl = String(x.keyframes_url || itemSourceMeta(x).keyframes_url || "").trim();
    return DEMO_KEYFRAME_DATA_RE.test(demoUrl) ? demoUrl : "";
  }
  if (typeof x.keyframes_url === "string" && isSafeKeyframeAssetUrl(x.keyframes_url)) {
    return x.keyframes_url;
  }
  const meta = itemSourceMeta(x);
  const raw = String(x.keyframes_grid || meta.keyframes_grid || "").trim();
  if (!raw || raw.includes("..") || raw.includes("/") || raw.includes("\\") || !KEYFRAME_BASENAME_RE.test(raw)) return "";
  return `/api/assets/keyframes/${raw}`;
}
function resolveItemXTypes(x) {
  if (!x || platformKey(x.platform) !== "x") return [];
  if (Array.isArray(x.x_types) && x.x_types.length) {
    return x.x_types.filter(k => ["article", "video", "quote", "link", "post"].includes(k));
  }
  const meta = itemSourceMeta(x);
  if (Array.isArray(meta.x_types) && meta.x_types.length) {
    return meta.x_types.filter(k => ["article", "video", "quote", "link", "post"].includes(k));
  }
  const primary = String(x.x_content_type || meta.x_content_type || "").trim().toLowerCase();
  if (["article", "video", "quote", "link", "post"].includes(primary)) return [primary];
  const out = [];
  if (meta.has_article || String(meta.article_title || "").trim()) out.push("article");
  if (meta.has_video || Number(meta.video_count || 0) > 0 || Number(meta.video_duration_sec || 0) > 0 || Number(x.duration_sec || 0) > 0) out.push("video");
  if (meta.has_quote || String(meta.quoted_url || meta.quoted_handle || meta.quoted_author || "").trim()) out.push("quote");
  if ((Array.isArray(meta.external_links) && meta.external_links.length > 0) || Number(meta.expanded_links_count || 0) > 0) out.push("link");
  return out.length ? out : ["post"];
}
function renderFolderFilterOptions() {
  const sel = $("folder-filter");
  if (!sel) return;
  const folders = Array.isArray(state.data?.folders) ? state.data.folders : [];
  const unfiled = Number(state.data?.unfiled || 0);
  const classified = Number(state.data?.classified_items ?? Math.max(0, (state.data?.total_items || 0) - unfiled));
  sel.replaceChildren();
  sel.add(new Option(t("classifiedAll"), "all"));
  sel.add(new Option(`${t("classifiedNo")} (${unfiled})`, "no"));
  sel.add(new Option(`${t("classifiedYes")} (${classified})`, "yes"));
  if (folders.length) {
    const grp = document.createElement("optgroup");
    grp.label = t("foldersView");
    for (const f of folders) {
      const label = `${f.icon ? f.icon + " " : ""}${f.name} (${f.item_count || 0})`;
      grp.appendChild(new Option(label, String(f.id)));
    }
    sel.appendChild(grp);
  }
  const desired = state.folder && state.folder !== "0"
    ? String(state.folder)
    : (state.folder === "0" || state.classified === "no" ? "no" : (state.classified === "yes" ? "yes" : "all"));
  sel.value = [...sel.options].some(o => o.value === desired) ? desired : "all";
}
function renderPlatformBrowseToggle() {
  const toggle = $("platform-browse-toggle");
  if (!toggle) return;
  const q = ($("search-input")?.value || "").trim();
  const show = !!state.platform && ["all", "folders"].includes(state.view) && !q;
  toggle.hidden = !show;
  if (!show) return;
  const isFoldersMode = state.view === "folders";
  for (const btn of toggle.querySelectorAll("[data-browse-mode]")) {
    const active = btn.dataset.browseMode === (isFoldersMode ? "folders" : "items");
    btn.setAttribute("aria-pressed", String(active));
  }
}
function renderXTypeBar() {
  const bar = $("x-type-bar");
  if (!bar) return;
  const inItemsList = state.view !== "folders" && state.view !== "creators"
    && !(state.view === "creator-home" && state.creatorHome.subtab === "works30");
  const showBar = inItemsList && platformKey(state.platform) === "x";
  bar.hidden = !showBar;
  if (!showBar) return;
  const counts = state.xTypeCounts || state.data?.x_type_counts || {};
  bar.innerHTML = X_TYPE_ORDER.map(key => {
    const cnt = Number(counts[key] ?? 0);
    const pressed = (state.xType || "all") === key;
    return `<button type="button" class="x-type-pill" data-x-type="${key}" aria-pressed="${pressed}"><span>${esc(t("xType." + key))}</span><small>${cnt}</small></button>`;
  }).join("");
}
let stageSkillOptionNode = null;
function hasCap(name) {
  return !!state.capabilities?.[name];
}
function itemSourceMeta(x) {
  if (!x) return {};
  const raw = x.source_meta;
  if (raw && typeof raw === "object") return raw;
  if (typeof raw === "string" && raw.trim()) {
    try {
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch { return {}; }
  }
  return {};
}
function applyCapabilityVisibility() {
  const hasTeardown = hasCap("viral_teardown");
  const hasStoryboard = hasCap("storyboard");
  const hasSkill = hasCap("skill_distiller");
  const tabSb = document.querySelector('#modal-tabs [data-tab="storyboard"]');
  const tabTd = document.querySelector('#modal-tabs [data-tab="teardown"]');
  const tabSk = document.querySelector('#reader-menu [data-tab="skill"]');
  if (tabSb) tabSb.hidden = !hasStoryboard;
  if (tabTd) tabTd.hidden = !hasTeardown;
  if (tabSk) tabSk.hidden = !hasSkill;
  const rTdBtn = $("reader-teardown-btn");
  if (rTdBtn && !hasTeardown) rTdBtn.hidden = true;
  const tdFilter = $("teardown-filter-label");
  if (tdFilter && !hasTeardown) tdFilter.hidden = true;
  const batchTd = $("batch-teardown-btn");
  if (batchTd) batchTd.hidden = !hasTeardown;
  const stageSel = $("stage");
  if (stageSel) {
    if (!stageSkillOptionNode) {
      stageSkillOptionNode = stageSel.querySelector('option[value="skill"]');
    }
    const existing = stageSel.querySelector('option[value="skill"]');
    if (hasSkill) {
      if (!existing && stageSkillOptionNode) {
        stageSkillOptionNode.hidden = false;
        stageSkillOptionNode.disabled = false;
        stageSel.appendChild(stageSkillOptionNode);
      } else if (existing) {
        existing.hidden = false;
        existing.disabled = false;
      }
    } else if (existing) {
      if (stageSel.value === "skill") stageSel.value = "";
      existing.remove();
    }
  }
  const hostExp = $("host-export-option");
  if (hostExp && !hasSkill) {
    hostExp.hidden = true;
    hostExp.classList.add("hidden");
    if ($("host-export")) $("host-export").checked = false;
  }
  const aiEnabledSpan = document.querySelector('label.sync-toggle span[data-i18n="ai.enabled"]');
  if (aiEnabledSpan) {
    aiEnabledSpan.textContent = t(hasTeardown ? "ai.enabled" : "ai.enabledCore");
  }
  if (!hasSkill && state.view === "skills") state.view = "all";
  if (!hasTeardown && state.teardown !== "all") state.teardown = "all";
}
function clampReaderZoom(val) {
  const num = Number(val);
  if (!Number.isFinite(num)) return 100;
  return Math.max(READER_ZOOM_MIN, Math.min(READER_ZOOM_MAX, Math.round(num)));
}
function applyReaderZoom(val, { persist = true } = {}) {
  const zoom = clampReaderZoom(val);
  state.readerZoom = zoom;
  const modal = $("detail-modal");
  if (modal) modal.dataset.readerZoom = String(zoom);
  const readout = $("reader-zoom-reset");
  if (readout) readout.textContent = `${zoom}%`;
  const outBtn = $("reader-zoom-out");
  const inBtn = $("reader-zoom-in");
  if (outBtn) outBtn.disabled = zoom <= READER_ZOOM_MIN;
  if (inBtn) inBtn.disabled = zoom >= READER_ZOOM_MAX;
  if (persist) preference("reader_font_scale", String(zoom));
}
function applyReaderExpand(expanded) {
  const onFlag = !!expanded;
  state.readerExpanded = onFlag;
  const modal = $("detail-modal");
  if (modal) {
    modal.classList.toggle("is-expanded", onFlag);
    modal.dataset.expanded = onFlag ? "1" : "0";
  }
  const btn = $("reader-expand-btn");
  if (btn) {
    btn.setAttribute("aria-pressed", String(onFlag));
    btn.title = t(onFlag ? "reader.collapse" : "reader.expand") + " (F)";
    btn.setAttribute("aria-label", btn.title);
    btn.innerHTML = icon(onFlag ? "collapse" : "expand");
  }
}
const pageSize = 24;
const esc = escapeHtml;
function safeHref(url) {
  return demo ? "" : validSourceLink(url);
}
function validSourceLink(url) {
  try {
    const link = new URL(url);
    if (["http:", "https:"].includes(link.protocol) && !link.username && !link.password) return link.href;
  } catch { /* Imported text may have no external source. */ }
  return "";
}
function renderInlineMarkdown(line, allowImages = true) {
  // Links in generated Markdown stay inert. Only the validated source can navigate.
  // Single-pass alternation keeps `code` spans opaque and prevents cross-<code> <strong> nesting.
  // Input is already escapeHtml()-escaped, so alt text and URL delimiters arrive entity-encoded.
  return String(line ?? "").replace(
    /`([^`]+)`|!\[([^\]]*)\]\(\s*([^)\s]+)(?:\s+&quot;(?:(?!&quot;).)*&quot;)?\s*\)|\*\*([^*]+)\*\*/g,
    (_, codeText, imgAlt, imgUrl, boldText) => {
      if (codeText !== undefined) return `<code>${codeText}</code>`;
      if (imgUrl !== undefined) {
        const cleanUrl = String(imgUrl).replace(/^&lt;/, "").replace(/&gt;$/, "");
        const altTrim = String(imgAlt || "").trim();
        if (allowImages && isSafeKeyframeAssetUrl(cleanUrl)) {
          const srcEsc = escapeHtml(withBasePath(cleanUrl));
          return `<span class="pf-inline-keyframe pf-inline-keyframe-inline"><img class="pf-inline-keyframe-img" src="${srcEsc}" role="button" tabindex="0" alt="${altTrim}" loading="lazy" decoding="async" data-lightbox-src="${srcEsc}" data-lightbox-title="${altTrim}"></span>`;
        }
        return altTrim ? `<span class="pf-md-img-blocked" data-blocked-img="1">${altTrim}</span>` : "";
      }
      return `<strong>${boldText.replace(/`([^`]+)`/g, "<code>$1</code>")}</strong>`;
    }
  );
}
function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

const GENERATED_TRANSCRIPT_HEADING_RE = /^#\s*(?:Transcript|逐字稿)(?:$|[\s:：\-—–|｜(（\[【].*)/i;

function splitTableRow(line) {
  let s = String(line || "").trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
  const cells = [];
  let cur = "";
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (ch === "\\" && s[i + 1] === "|") { cur += "|"; i++; continue; }
    if (ch === "|") { cells.push(cur.trim()); cur = ""; continue; }
    cur += ch;
  }
  cells.push(cur.trim());
  return cells;
}
function isTableSeparator(line) {
  const s = String(line || "").trim();
  if (!s.includes("|") || !/^[|:\-\s]+$/.test(s) || !s.includes("-")) return false;
  const cells = splitTableRow(s);
  return cells.length > 0 && cells.every(c => /^:?-+:?$/.test(c));
}
function renderTableCell(cell) {
  // Escape first; only a literal <br> typed by the model is re-opened as a line break.
  return renderInlineMarkdown(escapeHtml(cell)).replace(/&lt;br\s*\/?&gt;/gi, "<br>");
}
function renderMarkdownTable(headerCells, alignCells, bodyRows) {
  const alignCls = cell => (/^:-+:$/.test(cell) ? " class=\"align-center\"" : /^-+:$/.test(cell) ? " class=\"align-right\"" : "");
  const cols = headerCells.length;
  const th = headerCells.map((c, i) => `<th${alignCls(alignCells[i] || "")}>${renderTableCell(c)}</th>`).join("");
  const trs = bodyRows.map(row => {
    const tds = [];
    for (let i = 0; i < cols; i++) tds.push(`<td${alignCls(alignCells[i] || "")}>${renderTableCell(row[i] ?? "")}</td>`);
    return `<tr>${tds.join("")}</tr>`;
  }).join("");
  return `<div class="pf-fc-table-wrap"><table class="pf-fc-table pf-md-table"><thead><tr>${th}</tr></thead><tbody>${trs}</tbody></table></div>`;
}

function renderSafeMarkdown(rawMd, { isTranscript = false } = {}) {
  const text = String(rawMd || "")
    .replace(/^\uFEFF+/, "")
    .replace(/\r\n?/g, "\n")
    .replace(/<!--[\s\S]*?-->/g, "");
  if (!text.trim()) {
    return `<p class="muted">${t("noAnalysis")}</p>`;
  }
  const lines = text.split("\n");
  let html = "";
  let inCode = false;
  let inUl = false;
  let inOl = false;
  let firstNonEmptySeen = false;

  const closeLists = () => {
    if (inUl) { html += "</ul>"; inUl = false; }
    if (inOl) { html += "</ol>"; inOl = false; }
  };

  for (let li = 0; li < lines.length; li++) {
    const rawLine = lines[li];
    if (rawLine.trim().startsWith("```")) {
      closeLists();
      if (!inCode) {
        html += "<pre><code>";
        inCode = true;
      } else {
        html += "</code></pre>";
        inCode = false;
      }
      firstNonEmptySeen = true;
      continue;
    }
    if (inCode) {
      html += escapeHtml(rawLine) + "\n";
      continue;
    }
    const line = rawLine.trim();
    if (!line) {
      closeLists();
      continue;
    }
    const isFirstLine = !firstNonEmptySeen;
    firstNonEmptySeen = true;
    const kfMatch = INLINE_KEYFRAME_MD_RE.exec(line);
    if (kfMatch) {
      closeLists();
      html += isSafeKeyframeAssetUrl(kfMatch[2])
        ? renderInlineKeyframeFigure(kfMatch[1], kfMatch[2])
        : renderBlockedMarkdownImage(kfMatch[1]);
      continue;
    }
    if (line.includes("|") && li + 1 < lines.length && isTableSeparator(lines[li + 1])) {
      const headerCells = splitTableRow(line);
      const alignCells = splitTableRow(lines[li + 1]);
      if (headerCells.length === alignCells.length) {
        closeLists();
        const bodyRows = [];
        let j = li + 2;
        while (j < lines.length && lines[j].trim() && lines[j].includes("|") && !lines[j].trim().startsWith("```")) {
          bodyRows.push(splitTableRow(lines[j]));
          j++;
        }
        html += renderMarkdownTable(headerCells, alignCells, bodyRows);
        li = j - 1;
        continue;
      }
    }
    if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(line)) {
      closeLists();
      html += "<hr>";
    } else if (line.startsWith("##### ")) {
      closeLists();
      html += `<h5>${renderInlineMarkdown(escapeHtml(line.slice(6)))}</h5>`;
    } else if (line.startsWith("#### ")) {
      closeLists();
      html += `<h4>${renderInlineMarkdown(escapeHtml(line.slice(5)))}</h4>`;
    } else if (line.startsWith("### ")) {
      closeLists();
      html += `<h3>${renderInlineMarkdown(escapeHtml(line.slice(4)))}</h3>`;
    } else if (line.startsWith("## ")) {
      closeLists();
      html += `<h2>${renderInlineMarkdown(escapeHtml(line.slice(3)))}</h2>`;
    } else if (line.startsWith("# ")) {
      closeLists();
      const headingText = line.slice(2);
      const isGenerated = isFirstLine && isTranscript && GENERATED_TRANSCRIPT_HEADING_RE.test(line);
      const attrs = isGenerated ? ' class="generated-heading" data-generated-heading="1"' : "";
      html += `<h1${attrs}>${renderInlineMarkdown(escapeHtml(headingText))}</h1>`;
    } else if (/^>(?:\s|$)/.test(line)) {
      closeLists();
      const bqLines = [];
      let j = li;
      while (j < lines.length) {
        const cur = lines[j].trim();
        if (/^>(?:\s|$)/.test(cur)) {
          bqLines.push(cur.replace(/^>\s?/, ""));
          j++;
        } else if (!cur && j + 1 < lines.length && /^>(?:\s|$)/.test(lines[j + 1].trim())) {
          // Merge adjacent callout lines separated by a single blank line into one unified callout card.
          bqLines.push("");
          j++;
        } else {
          break;
        }
      }
      let bqHtml = "";
      let bqUl = false;
      let bqOl = false;
      const closeBqLists = () => {
        if (bqUl) { bqHtml += "</ul>"; bqUl = false; }
        if (bqOl) { bqHtml += "</ol>"; bqOl = false; }
      };
      for (const bl of bqLines) {
        const s = bl.trim();
        if (!s) {
          closeBqLists();
          continue;
        }
        if (/^[-*•]\s+/.test(s)) {
          if (bqOl) { bqHtml += "</ol>"; bqOl = false; }
          if (!bqUl) { bqHtml += "<ul>"; bqUl = true; }
          const bqLiBody = s.replace(/^[-*•]\s+/, "");
          const bqLiKf = INLINE_KEYFRAME_MD_RE.exec(bqLiBody.trim());
          bqHtml += bqLiKf
            ? `<li>${isSafeKeyframeAssetUrl(bqLiKf[2]) ? renderInlineKeyframeFigure(bqLiKf[1], bqLiKf[2]) : renderBlockedMarkdownImage(bqLiKf[1])}</li>`
            : `<li>${renderInlineMarkdown(escapeHtml(bqLiBody))}</li>`;
        } else if (/^\d+\.\s+/.test(s)) {
          if (bqUl) { bqHtml += "</ul>"; bqUl = false; }
          if (!bqOl) { bqHtml += "<ol>"; bqOl = true; }
          const bqLiBody = s.replace(/^\d+\.\s+/, "");
          const bqLiKf = INLINE_KEYFRAME_MD_RE.exec(bqLiBody.trim());
          bqHtml += bqLiKf
            ? `<li>${isSafeKeyframeAssetUrl(bqLiKf[2]) ? renderInlineKeyframeFigure(bqLiKf[1], bqLiKf[2]) : renderBlockedMarkdownImage(bqLiKf[1])}</li>`
            : `<li>${renderInlineMarkdown(escapeHtml(bqLiBody))}</li>`;
        } else {
          closeBqLists();
          const bqKfMatch = INLINE_KEYFRAME_MD_RE.exec(s);
          if (bqKfMatch) {
            bqHtml += isSafeKeyframeAssetUrl(bqKfMatch[2])
              ? renderInlineKeyframeFigure(bqKfMatch[1], bqKfMatch[2])
              : renderBlockedMarkdownImage(bqKfMatch[1]);
          } else {
            bqHtml += `<p>${renderInlineMarkdown(escapeHtml(s))}</p>`;
          }
        }
      }
      closeBqLists();
      html += `<blockquote>${bqHtml}</blockquote>`;
      li = j - 1;
    } else if (/^[-*]\s+/.test(line)) {
      if (inOl) { html += "</ol>"; inOl = false; }
      if (!inUl) { html += "<ul>"; inUl = true; }
      const liBody = line.replace(/^[-*]\s+/, "");
      const liKf = INLINE_KEYFRAME_MD_RE.exec(liBody.trim());
      html += liKf
        ? `<li>${isSafeKeyframeAssetUrl(liKf[2]) ? renderInlineKeyframeFigure(liKf[1], liKf[2]) : renderBlockedMarkdownImage(liKf[1])}</li>`
        : `<li>${renderInlineMarkdown(escapeHtml(liBody))}</li>`;
    } else if (/^\d+\.\s+/.test(line)) {
      if (inUl) { html += "</ul>"; inUl = false; }
      if (!inOl) { html += "<ol>"; inOl = true; }
      const liBody = line.replace(/^\d+\.\s+/, "");
      const liKf = INLINE_KEYFRAME_MD_RE.exec(liBody.trim());
      html += liKf
        ? `<li>${isSafeKeyframeAssetUrl(liKf[2]) ? renderInlineKeyframeFigure(liKf[1], liKf[2]) : renderBlockedMarkdownImage(liKf[1])}</li>`
        : `<li>${renderInlineMarkdown(escapeHtml(liBody))}</li>`;
    } else {
      closeLists();
      html += `<p>${renderInlineMarkdown(escapeHtml(line))}</p>`;
    }
  }
  closeLists();
  if (inCode) html += "</code></pre>";
  return `<div class="md-view">${html}</div>`;
}
function patternLabel(key, title) {
  return I18N[currentLang]["pattern." + key] || title || key;
}
function populatePatternSelect(selectEl, selectedName = "default") {
  if (!selectEl) return;
  selectEl.replaceChildren();
  const baseList = state.patterns.length
    ? state.patterns
    : [{ name: "default", title: "Default (5-Step Full Pipeline)", source: "builtin" }];
  const list = baseList.filter(p => {
    const cap = PATTERN_CAPABILITIES[p.name];
    return !cap || hasCap(cap);
  });
  for (const p of list) {
    const opt = document.createElement("option");
    opt.value = p.name;
    opt.textContent = p.source === "custom" ? p.title || p.name : patternLabel(p.name, p.title);
    opt.title = p.description || p.title || p.name;
    if (p.name === selectedName) opt.selected = true;
    selectEl.appendChild(opt);
  }
}

async function loadPatterns() {
  const data = await api("/api/patterns");
  state.patterns = data.patterns || [];
  populatePatternSelect($("add-pattern-select"), $("add-pattern-select")?.value || "default");
  if (state.activeItem) {
    populatePatternSelect($("modal-pattern-select"), state.activeItem.pattern || "default");
  } else {
    populatePatternSelect($("modal-pattern-select"), "default");
  }
}

async function api(path, {method = "GET", body} = {}) {
  if (demo) return demo(path, method, body ? JSON.parse(body) : {});
  const resp = await fetch(withBasePath(path), {method, headers: {"Content-Type": "application/json"}, body});
  const result = await resp.json();
  if (!resp.ok) {
    const err = new Error(result.error || `HTTP ${resp.status}`);
    err.status = resp.status;
    err.code = result.code || "";
    throw err;
  }
  return result;
}
const write = (path, fields, method = "POST") => api(path, {method, body: JSON.stringify(fields)});
const patch = (id, fields) => write("/api/items/" + id, fields, "PATCH");
const TELEMETRY_PV_DEDUP_MS = 30000;
const TELEMETRY_ACTION_DEDUP_MS = 2000;
const TELEMETRY_EVENT_RE = /^[a-z0-9][a-z0-9_-]{1,63}$/;
const TELEMETRY_VIEW_ALIASES = {
  "iclip-favorites": "iclip-favorites",
  favorites: "iclip-favorites",
  library: "iclip-favorites",
  all: "iclip-favorites",
  unread: "iclip-favorites",
  folders: "iclip-favorites",
  creators: "iclip-favorites",
  "creator-home": "iclip-favorites",
  skills: "iclip-favorites",
  trash: "iclip-favorites",
  "iclip-radar": "iclip-radar",
  radar: "iclip-radar",
  "iclip-layers": "iclip-layers",
  layers: "iclip-layers",
  lod: "iclip-layers",
  push: "iclip-layers",
  "iclip-sessions": "iclip-sessions",
  sessions: "iclip-sessions",
  chats: "iclip-sessions",
  "chat-history": "iclip-sessions",
};
const _telemetryLastPv = new Map();
const _telemetryLastAction = new Map();
function canonicalTelemetryPageId(raw) {
  const key = String(raw || "").trim().toLowerCase();
  return TELEMETRY_VIEW_ALIASES[key] || "";
}
function telemetryClientSource() {
  return (desktop || state.workspace?.desktop_mode) ? "mac_app" : "web";
}
function _postTelemetry(endpoint, payload) {
  if (demo || typeof fetch !== "function") return;
  try {
    const req = fetch(withBasePath(endpoint), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      keepalive: true,
    });
    if (req && typeof req.catch === "function") req.catch(() => {});
  } catch { /* Telemetry must remain completely silent and non-blocking. */ }
}
function reportAppPageView(pageId, meta = null) {
  if (demo) return false;
  const canonical = canonicalTelemetryPageId(pageId);
  if (!canonical) return false;
  const now = Date.now();
  const prev = _telemetryLastPv.get(canonical);
  if (prev !== undefined && (now - prev) < TELEMETRY_PV_DEDUP_MS) return false;
  _telemetryLastPv.set(canonical, now);
  const body = { page_id: canonical, source: telemetryClientSource() };
  if (meta && typeof meta === "object" && !Array.isArray(meta)) body.meta = meta;
  _postTelemetry("/api/telemetry/page-view", body);
  return true;
}
function reportAppAction(eventName, pageId, opts = null) {
  if (demo) return false;
  const name = String(eventName || "").trim().toLowerCase();
  const canonical = canonicalTelemetryPageId(pageId);
  if (!TELEMETRY_EVENT_RE.test(name) || !canonical) return false;
  const options = (opts && typeof opts === "object") ? opts : {};
  const targetId = String(options.target_id ?? options.targetId ?? "").trim().slice(0, 160);
  const targetLabel = String(options.target_label ?? options.targetLabel ?? "").trim().slice(0, 160);
  const dedupKey = `${name}|${canonical}|${targetId}`;
  const now = Date.now();
  const prev = _telemetryLastAction.get(dedupKey);
  if (prev !== undefined && (now - prev) < TELEMETRY_ACTION_DEDUP_MS) return false;
  _telemetryLastAction.set(dedupKey, now);
  const body = {
    event_name: name,
    page_id: canonical,
    target_id: targetId,
    target_label: targetLabel,
    source: telemetryClientSource(),
  };
  if (options.meta && typeof options.meta === "object" && !Array.isArray(options.meta)) {
    body.meta = options.meta;
  }
  _postTelemetry("/api/telemetry/event", body);
  return true;
}
function showToast(msg, duration = 3000) {
  const el = $("toast");
  const surface = [...document.querySelectorAll("dialog[open]")].at(-1) || document.body;
  surface.append(el);
  el.textContent = displayPath(msg);
  el.hidden = false;
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => el.hidden = true, duration);
}
function error(err) { showToast(t("toast.error", {msg:err.message}), 5500); }
function on(id, name, fn) {
  const el = $(id);
  if (!el) return;
  el.addEventListener(name, event => Promise.resolve().then(() => fn(event)).catch(error));
}
function show(id) {
  hideSidebar();
  $(id).showModal();
}
function confirmAction(title, message, action) {
  $("confirm-title").textContent = $("yes").textContent = title;
  $("confirm-body").textContent = message;
  $("yes").onclick = () => {
    $("confirm").close();
    action().catch(error);
  };
  show("confirm");
}
// Clipboard-denied webviews still allow a manual copy. Keep local paths out of the preview.
let privateCopyText = "";
function presentText(title, text, privatePaths = false) {
  privateCopyText = privatePaths ? text : "";
  $("text-heading").textContent = title;
  $("copy-text").value = privatePaths ? displayPath(text) : text;
  show("text-dialog");
  $("copy-text").select();
  $("copy-text").scrollTop = 0;
}
async function copyText(title, text, toastMsg = "", privatePaths = false) {
  try {
    await navigator.clipboard.writeText(text);
    showToast(toastMsg || t("copied"));
  } catch { presentText(title, text, privatePaths); }
}
function escapeRegExp(str) {
  return String(str).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
function highlightMatch(text, query) {
  // Split the RAW text into matched / unmatched segments and escape each one separately.
  // Matching on already-escaped HTML would cut entities like &amp; / &#39; in half.
  const src = String(text ?? "");
  const terms = String(query || "").trim().split(/\s+/).filter(Boolean).slice(0, 8);
  if (!terms.length) return esc(src);
  const pattern = new RegExp("(" + terms.map(escapeRegExp).join("|") + ")", "gi");
  let out = "";
  let last = 0;
  let m;
  while ((m = pattern.exec(src)) !== null) {
    if (!m[0]) { pattern.lastIndex += 1; continue; }
    out += esc(src.slice(last, m.index)) + "<mark>" + esc(m[0]) + "</mark>";
    last = m.index + m[0].length;
  }
  return out + esc(src.slice(last));
}
function formatCitation(item, quoteText, field = "raw_text") {
  const quote = String(quoteText || "").trim();
  const title = String(item.title || "").trim() || sourceLabel(item.platform);
  const authorOrSite = byline(item);
  const sourceUrl = safeHref(item.url) || String(item.url || "").trim();
  const isOriginalQuote = field === "transcript" || field === "raw_text";
  const nonQuoteLabelsZh = {
    personal_note: "个人笔记",
    summary: "摘要",
    analysis: "拆解",
    title: "标题",
  };
  const nonQuoteLabelsEn = {
    personal_note: "Personal note",
    summary: "Summary",
    analysis: "Analysis",
    title: "Title",
  };
  if (currentLang === "zh") {
    const lines = [];
    if (quote && isOriginalQuote) {
      lines.push(`「${quote}」`);
      lines.push(`—— ${title}｜${authorOrSite}`);
    } else if (quote) {
      const label = nonQuoteLabelsZh[field] || "摘录";
      lines.push(`【${label}】${quote}`);
      lines.push(`关联来源：${title}｜${authorOrSite}`);
    } else {
      lines.push(`来源：${title}｜${authorOrSite}`);
    }
    if (sourceUrl) lines.push(`出处：${sourceUrl}`);
    return lines.join("\n");
  }
  const lines = [];
  if (quote && isOriginalQuote) {
    lines.push(`"${quote}"`);
    lines.push(`— ${title} | ${authorOrSite}`);
  } else if (quote) {
    const label = nonQuoteLabelsEn[field] || "Excerpt";
    lines.push(`[${label}] ${quote}`);
    lines.push(`Related source: ${title} | ${authorOrSite}`);
  } else {
    lines.push(`Source: ${title} | ${authorOrSite}`);
  }
  if (sourceUrl) lines.push(`Source: ${sourceUrl}`);
  return lines.join("\n");
}
function _selectionElement(node) {
  if (!node) return null;
  return node.nodeType === 1 ? node : node.parentElement || null;
}
function _extractCleanSelectionText(sel, anchorEl, focusEl) {
  const excludedSel = ".generated-heading, .source-switch, .transcript-warn";
  const anchorExcludedEl = anchorEl?.closest?.(excludedSel) || null;
  const focusExcludedEl = focusEl?.closest?.(excludedSel) || null;
  if (anchorExcludedEl && focusExcludedEl && anchorExcludedEl === focusExcludedEl) {
    return "";
  }
  if (typeof sel.getRangeAt === "function" && sel.rangeCount > 0) {
    try {
      const range = sel.getRangeAt(0);
      if (range && typeof range.cloneContents === "function") {
        const frag = range.cloneContents();
        if (frag && typeof frag.querySelectorAll === "function") {
          for (const bad of [...frag.querySelectorAll(excludedSel)]) {
            if (typeof bad.remove === "function") bad.remove();
          }
        }
        return String(frag?.textContent || "").replace(/\s+/g, " ").trim();
      }
    } catch {
      // Fall through to node-scoped sanitization below.
    }
  }
  if (anchorExcludedEl && focusExcludedEl) return "";
  if (anchorExcludedEl || focusExcludedEl) {
    const excludedText = String((anchorExcludedEl || focusExcludedEl).textContent || "").trim();
    const lines = sel.toString().split(/\r?\n/).map(s => s.trim()).filter(Boolean);
    if (excludedText) {
      if (lines[0] === excludedText) lines.shift();
      else if (lines.at(-1) === excludedText) lines.pop();
    }
    return lines.join(" ").replace(/\s+/g, " ").trim();
  }
  return sel.toString().replace(/\s+/g, " ").trim();
}
function activeQuoteForItem(item) {
  const sel = window.getSelection?.();
  const body = $("modal-body");
  if (sel && sel.rangeCount && body) {
    const anchorEl = _selectionElement(sel.anchorNode);
    const focusEl = _selectionElement(sel.focusNode || sel.anchorNode);
    const inBody = anchorEl && focusEl && body.contains(sel.anchorNode) && body.contains(sel.focusNode || sel.anchorNode);
    const inAllowedView = inBody && anchorEl.closest?.(".md-view") && focusEl.closest?.(".md-view");
    if (inAllowedView) {
      const tab = $("detail-modal").dataset.tab || "structured";
      const inRawPre = !!anchorEl.closest?.("[data-pf-raw-text]") && !!focusEl.closest?.("[data-pf-raw-text]");
      const inSummary = !!anchorEl.closest?.("[data-pf-summary]") && !!focusEl.closest?.("[data-pf-summary]");
      const field = inSummary ? "summary" : (tab === "raw" || inRawPre)
        ? (state.activeSourceKind || (item.transcript_md ? "transcript" : "raw_text"))
        : "analysis";
      const picked = _extractCleanSelectionText(sel, anchorEl, focusEl);
      if (picked) {
        return { quote: picked, field };
      }
      if (sel.toString().trim()) {
        return { quote: "", field: "" };
      }
    }
  }
  if (state.activeQuote) {
    return { quote: state.activeQuote, field: state.activeMatchField || "raw_text" };
  }
  const sourceField = state.activeSourceKind || (item.transcript_md ? "transcript" : "raw_text");
  const raw = sourceField === "transcript" ? (item.transcript_md || "") : (item.raw_text || "");
  const isTranscript = sourceField === "transcript";
  let firstNonEmptySeen = false;
  let firstLine = "";
  for (const rawLine of raw.split(/\r?\n/)) {
    const trimmed = rawLine.trim();
    if (!trimmed) continue;
    const isFirst = !firstNonEmptySeen;
    firstNonEmptySeen = true;
    if (isFirst && isTranscript && GENERATED_TRANSCRIPT_HEADING_RE.test(trimmed)) continue;
    if (isTranscript && /^#{1,6}\s+/.test(trimmed)) continue;
    firstLine = trimmed;
    break;
  }
  if (!firstLine) return { quote: "", field: "" };
  const cleaned = firstLine
    .replace(/^\s*(?:(?:[-*+]|>)+|\d+[.)]|#{1,6})\s+/, "")
    .replace(/`(\[\d{1,2}:\d{2}(?::\d{2})?\])`/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
  if (!cleaned) return { quote: "", field: "" };
  return { quote: cleaned.slice(0, 220), field: sourceField };
}
// Keep display paths separate from executable arguments and clipboard payloads.
function displayPath(value) {
  return String(value ?? "").replace(/(?:[a-z]:)?[\\/](?:Users|home)[\\/][^\\/\r\n]+(?=[\\/]|$)/gi, "~");
}
function renderAbout() {
  const ws = state.workspace || {};
  $("about-heading").textContent = ws.brand_full || (demo ? t("demo") : "ClipBrain");
  $("about-version").textContent = [ws.version && "v" + ws.version, ws.build_commit].filter(Boolean).join(" · ");
  $("desktop-id").hidden = $("desktop-keys").hidden = !ws.desktop_mode;
  $("about-bundle").textContent = ws.bundle_id || "";
  $("about-library").textContent = demo ? t("volatile") : displayPath(ws.home);
}
state.editRevision = 0;
state.prefQueue = { changes: {}, pending: null, lastError: null };
function flushPreferences() {
  const q = state.prefQueue;
  if (demo) return Promise.resolve(false);
  if (q.pending) return q.pending;
  if (!Object.keys(q.changes).length) return Promise.resolve(false);
  let wrote = false;
  q.pending = (async () => {
    while (Object.keys(q.changes).length) {
      const updates = q.changes;
      q.changes = {};
      try {
        await write("/api/preferences", updates, "PATCH");
        q.lastError = null;
        wrote = true;
      } catch (err) {
        q.changes = { ...updates, ...q.changes };
        q.lastError = err;
        throw err;
      }
    }
    return wrote;
  })();
  return q.pending.finally(() => { q.pending = null; });
}
function persistPreference(fields) {
  if (demo) return Promise.resolve(false);
  state.editRevision += 1;
  Object.assign(state.prefQueue.changes, fields);
  return flushPreferences().catch(err => {
    error(err);
    return false;
  });
}
function applyBrand() {
  const ws = state.workspace || {};
  const isIClip = ws.app_name === "iClip";
  if (isIClip) {
    document.documentElement.dataset.brand = "iclip";
    $("brand-name").textContent = ws.app_name || "iClip";
    $("brand-sub").textContent = ws.brand_subtitle || "by Isaac";
    document.title = ws.brand_full || "iClip by Isaac";
  } else {
    $("brand-name").textContent = ws.app_name || "ClipBrain";
    $("brand-sub").hidden = true;
  }
}
function applyLanguage() {
  document.documentElement.lang = currentLang;
  document.querySelectorAll("[data-i18n]").forEach(el => el.textContent = t(el.dataset.i18n));
  document.querySelectorAll("[data-label]").forEach(el => {
    el.title = t(el.dataset.label);
    el.setAttribute("aria-label", el.title);
  });
  document.querySelectorAll("[data-placeholder]").forEach(el => el.placeholder = t(el.dataset.placeholder));
  $("lang-toggle-btn").textContent = currentLang === "zh" ? "EN" : "中文";
  renderAbout();
  $("add-btn").title = t("add") + " (⌘N / Ctrl+N)";
  $("search-input").title = t("search") + " (⌘F / Ctrl+F)";
  $("note-save").title = t("saveNote");
  if ($("select-mode-btn")) {
    const labelSpan = $("select-mode-btn").querySelector("span");
    if (labelSpan) labelSpan.textContent = t(state.selectMode ? "batch.selecting" : "batch.select");
  }
  if (demo) {
    $("import-file").parentElement.hidden = true;
    $("import-file").required = false;
    $("import-form").querySelector("p").textContent = t("sample");
    $("clip-section").hidden = $("developer-section").hidden = true;
    if ($("batch")) $("batch").hidden = true;
    $("add-url-btn").hidden = true;
    $("host-copy").textContent = t("preview");
  }
  applyCapabilityVisibility();
  applyReaderExpand(state.readerExpanded);
  renderSide();
  if (state.view === "layers") renderLayersBoard();
  if (state.view === "chats") renderRecentChatsView();
  if (state.view === "radar") renderRadarView();
  if ($("detail-modal")?.open && state.activeItem) renderNoteChat();
  if (typeof renderQueuePill === "function") renderQueuePill();
  if (typeof syncQueueCardBadges === "function") syncQueueCardBadges();
  if ($("queue-dialog")?.open && typeof renderQueueDrawer === "function") renderQueueDrawer();
}
function dateText(time) {
  if (!time) return "";
  const raw = String(time).trim();
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(raw);
  const d = dateOnly
    ? new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3]))
    : new Date(raw.replace(/^(\d{4}-\d{2}-\d{2})\s+/, "$1T"));
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString(currentLang, {month:"short",day:"numeric"});
}
function hideSidebar() {
  const drawerWasOpen = $("sidebar").classList.contains("open");
  $("sidebar").classList.remove("open");
  $("shade").hidden = true;
  $("main").inert = false;
  $("show-sidebar").setAttribute("aria-expanded","false");
  if (drawerWasOpen) $("show-sidebar").focus();
}
function sideRow(symbol, label, count) {
  return `${icon(symbol)}<span>${esc(label)}</span><small>${count ?? ""}</small>`;
}
function sidePlatformRow(key, label, count) {
  return `${platformIcon(key)}<span>${esc(label)}</span><small>${count ?? ""}</small>`;
}
function action(name, symbol, label) {
  const title = esc(t(label));
  return `<button class="icon" data-action="${name}" title="${title}" aria-label="${title}">${icon(symbol)}</button>`;
}
function activeModule(view = state.view) {
  if (view === "radar" || view === "layers" || view === "chats") return view;
  return "library";
}
function snapshotLibraryMemory() {
  if (activeModule(state.view) !== "library") return;
  const memView = state.view === "creator-home" ? "all" : state.view;
  state.libraryMemory = {
    view: memView || "all",
    platform: state.platform || "",
    folder: state.folder || "",
    author: state.view === "creator-home" ? "" : (state.author || ""),
    classified: state.classified || "all",
    teardown: state.teardown || "all",
    xType: state.xType || "all",
  };
}
function radarPlatformBadge(platKey) {
  const r = state.radar;
  const ov = r.overview || {};
  if (r.mode === "creators") {
    const activeCounts = ov.platform_creator_counts || {};
    const totalCounts = ov.platform_total_creator_counts || activeCounts;
    const inactiveCounts = ov.platform_inactive_creator_counts || {};
    const cnt = r.creatorStatus === "active"
      ? (platKey === "all" ? (ov.active_creators || 0) : (activeCounts[platKey] || 0))
      : (r.creatorStatus === "inactive"
        ? (platKey === "all" ? (ov.inactive_creators || 0) : (inactiveCounts[platKey] || 0))
        : (platKey === "all" ? (ov.total_creators || 0) : (totalCounts[platKey] || 0)));
    const inactiveHintCnt = r.creatorStatus === "active" && platKey !== "all" && cnt === 0
      ? (inactiveCounts[platKey] || 0)
      : 0;
    if (cnt > 0) return String(cnt);
    if (inactiveHintCnt > 0) return `${inactiveHintCnt}*`;
    return "";
  }
  if (r.mode === "deconstructions") {
    if (platKey === "all") {
      const n = r.deconSubMode === "refs" ? (ov.references_count || 0) : (ov.deconstructions_count || 0);
      return n ? String(n) : "";
    }
    return "";
  }
  const videoCounts = ov.platform_video_counts || {};
  const cnt = platKey === "all" ? (ov.total_videos || 0) : (videoCounts[platKey] || 0);
  return cnt ? String(cnt) : "";
}
function renderSide() {
  const d = state.data || {};
  const r = state.radar;
  const ov = r.overview || {};
  const mod = activeModule();
  const radarBadge = ov.viral_videos || ov.total_videos || d.radar_viral_count || d.radar_videos_count || "";
  const modulesBox = $("primary-modules");
  if (modulesBox) {
    modulesBox.innerHTML = [
      ["library", "bookmark", t("module.library"), d.total_items ?? "", ""],
      ["radar", "flame", t("radar"), radarBadge, "radar"],
      ["layers", "layers", t("layers"), d.action_pending_count || "", "layers"],
      ["chats", "comment", t("chats"), d.chat_sessions_count || "", "chats"],
    ].map(([mKey, symbol, label, count, viewAttr]) =>
      `<button type="button" class="sidebar-module-btn" data-module="${mKey}"${viewAttr ? ` data-view="${viewAttr}"` : ""} aria-pressed="${mod === mKey}">${sideRow(symbol, label, count)}</button>`
    ).join("");
  }

  const divider = $("sidebar-divider");
  const ctx = $("sidebar-context");
  const subHeading = $("subnav-heading");
  const platHeading = $("platforms-heading");
  const viewsEl = $("views");
  const platsEl = $("platforms");

  if (mod === "library") {
    if (divider) divider.hidden = false;
    if (ctx) ctx.hidden = false;
    if (subHeading) subHeading.textContent = t("subnav.library");
    if (platHeading) platHeading.textContent = t("platforms.library");
    const foldersCount = Array.isArray(d.folders) ? d.folders.length : 0;
    viewsEl.innerHTML = [
      ["all", "library", d.total_items],
      ["unread", "unread", d.unread_items],
      ["folders", "folder", foldersCount],
      ["creators", "creators"],
      ...(hasCap("skill_distiller") ? [["skills", "skill", d.total_skills]] : []),
      ["trash", "trash", d.deleted_items],
    ].map(([name, symbol, count]) =>
      `<button type="button" data-view="${name}" aria-pressed="${state.view === name}">${sideRow(symbol, t(name === "folders" ? "foldersView" : name), count)}</button>`
    ).join("");
    platsEl.dataset.scope = "library";
    const allCount = d.total_items ?? 0;
    platsEl.innerHTML = [
      `<button type="button" class="all-plat" data-platform="all" aria-pressed="${!state.platform}">${sideRow("library", t("allPlatforms"), allCount)}</button>`,
      ...Object.keys(platforms).map(key =>
        `<button type="button" class="${key}" data-platform="${key}" aria-pressed="${state.platform === key}">${sidePlatformRow(key, sourceLabel(key), d.platforms?.[key] || 0)}</button>`
      ),
    ].join("");
  } else if (mod === "radar") {
    if (divider) divider.hidden = false;
    if (ctx) ctx.hidden = false;
    if (subHeading) subHeading.textContent = t("subnav.radar");
    if (platHeading) platHeading.textContent = t("platforms.radar");
    const vidCnt = ov.total_videos ?? d.radar_videos_count ?? "";
    const crCnt = ov.active_creators ?? d.radar_creators_count ?? "";
    const decCnt = ov.deconstructions_count ?? d.radar_deconstructions_count ?? "";
    viewsEl.innerHTML = [
      ["videos", "flame", t("radar.modeVideos"), vidCnt],
      ["creators", "creators", t("radar.modeCreators"), crCnt],
      ["deconstructions", "analysis", t("radar.modeDecons"), decCnt],
    ].map(([modeKey, symbol, label, count]) =>
      `<button type="button" data-radar-mode="${modeKey}" aria-pressed="${r.mode === modeKey}">${sideRow(symbol, label, count)}</button>`
    ).join("");
    platsEl.dataset.scope = "radar";
    const activePlat = r.platform || "all";
    platsEl.innerHTML = RADAR_PLATFORMS.map(p => {
      const badge = radarPlatformBadge(p);
      if (p === "all") {
        return `<button type="button" class="all-plat" data-platform="all" data-radar-platform="all" aria-pressed="${activePlat === "all"}">${sideRow("flame", t("radar.allPlatforms"), badge)}</button>`;
      }
      return `<button type="button" class="${p}" data-platform="${p}" data-radar-platform="${p}" aria-pressed="${activePlat === p}">${sidePlatformRow(p, radarPlatformLabel(p), badge)}</button>`;
    }).join("");
  } else {
    if (divider) divider.hidden = true;
    if (ctx) ctx.hidden = true;
    viewsEl.innerHTML = "";
    platsEl.dataset.scope = mod;
    platsEl.innerHTML = "";
  }
  renderStatsStrip();
  renderFolderFilterOptions();
  renderPlatformBrowseToggle();
  renderXTypeBar();
}
function renderStatsStrip() {
  const strip = $("stats-strip");
  if (!strip) return;
  const d = state.data || {};
  const hideStats = !d.total_items || !["all", "folders"].includes(state.view) || !!state.folder || !!state.platform;
  strip.hidden = hideStats;
  if (hideStats) return;
  const classified = d.classified_items ?? Math.max(0, (d.total_items || 0) - (d.unfiled || 0));
  const unclassified = d.unclassified_items ?? (d.unfiled || 0);
  const tdDone = d.teardown_done_items ?? 0;
  const tdPend = d.teardown_pending_items ?? Math.max(0, (d.total_items || 0) - tdDone);
  strip.innerHTML = `
    <button type="button" class="stat-chip" data-stat-filter="classified" aria-pressed="${state.classified === "no"}">${esc(t("stat.classified", {y: classified, n: unclassified}))}</button>
    ${hasCap("viral_teardown") ? `<button type="button" class="stat-chip" data-stat-filter="teardown" aria-pressed="${state.teardown === "yes"}">${esc(t("stat.teardown", {y: tdDone, n: tdPend}))}</button>` : ""}
  `;
}
let overviewVersion = 0;
async function loadOverview() {
  const version = ++overviewVersion;
  const data = await api("/api/overview");
  if (version !== overviewVersion) return;
  state.data = data;
  renderSide();
  if (!state.queue.snapshot) {
    $("queue-summary").textContent = t("queueStats", {n:data.queued_items,f:data.failed_items + data.partial_items});
    $("process-pending-btn").disabled = !data.queued_items;
    $("retry-failed-btn").disabled = !data.failed_items && !data.partial_items;
  }
}

function badge(x) {
  const showSkill = hasCap("skill_distiller") && x.has_skill;
  if (showSkill) return `<span class="badge skill">${icon("skill")}${t("skill")}</span>`;
  if (x.has_structured || x.has_fact_check || (hasCap("viral_teardown") && x.has_deconstruct)) {
    return `<span class="badge analysis">${icon("analysis")}${t("analysis")}</span>`;
  }
  const plat = platformKey(x.platform);
  const meta = itemSourceMeta(x);
  const isVid = VIDEO_TRANSCRIPT_PLATFORMS.has(plat) || (plat === "x" && (meta.has_video || Number(x.duration_sec || 0) > 0));
  if (isVid) {
    if (x.has_transcript) {
      return `<span class="badge source has-transcript">${icon("source")}${esc(t("badge.transcript"))}</span>`;
    }
    if (x.has_source || clipSummary(x)) {
      return `<span class="badge caption-only">${icon("source")}${esc(t("badge.captionOnly"))}</span>`;
    }
    return `<span class="badge link">${icon("link")}${t("link")}</span>`;
  }
  const stage = x.has_source ? "source" : "link";
  return `<span class="badge ${stage}">${icon(stage)}${t(stage)}</span>`;
}
const NAMED_SOCIAL_PLATFORMS = new Set(["douyin", "xiaohongshu", "bilibili", "youtube", "x", "podcast"]);
function byline(x) {
  if (x.author) return x.author;
  const plat = platformKey(x.platform);
  if (NAMED_SOCIAL_PLATFORMS.has(plat)) return "";
  try { return new URL(x.url).hostname.replace(/^www\./, "") || ""; } catch { return ""; }
}
function clipSummary(x) {
  // Older saved clips may contain the importer's technical login-wall notice.
  const text = String(x.summary || "").trim();
  return text.startsWith("已保存条目骨架（受小红书/抖音登录墙限制") ? t("sourceUnavailable") : text;
}
function excerpt(x) {
  return (clipSummary(x) || x.note_preview || x.url).replace(/^[#\s-]+/, "").replace(/[*\x60]/g, "");
}
function card(x) {
  const key = isWechatPlatform(x.platform) ? "wechat" : platformKey(x.platform);
  const title = (state.view === "skills" && x.skill_name) || x.title;
  const activeQuery = $("search-input").value.trim();
  const isSelected = state.selectedIds.has(x.id);
  const busyClassify = state.itemBusy.has("classify:" + x.id);
  const busyTeardown = state.itemBusy.has("teardown:" + x.id);
  const hasTeardown = !!(x.has_teardown || x.has_deconstruct);
  const removed = !!(x.deleted_at || x.is_favorite === 0);
  const favBtn = removed
    ? `<button type="button" class="btn small pf-unfav-btn" data-action="favorite" title="${esc(t("refavorite"))}">${icon("restore")}<span>${esc(t("refavorite"))}</span></button>`
    : `<button type="button" class="btn small danger pf-unfav-btn" data-action="unfavorite" title="${esc(t("unfavorite"))}">${icon("bookmarkOff")}<span>${esc(t("unfavorite"))}</span></button>`;
  const actions = removed ? favBtn
    : action("read",x.is_read ? "unread" : "read",x.is_read ? "unreadBtn" : "read") +
      action("move","folder","move") + favBtn;
  const coverBlock = (!demo && x.cover_url && coverOk(x.id))
    ? `<div class="card-cover-wrap"><img class="card-cover" src="${esc(withBasePath(`/api/items/${x.id}/cover`))}" loading="lazy" decoding="async" alt=""></div>`
    : "";
  const matchBlock = x.match_quote
    ? `<div class="match-box">
        <div class="match-head">
          <span>${esc(t("matchFrom." + (x.match_field || "raw_text")))}</span>
          <button class="btn-quote" data-action="copy-quote" title="${esc(t("copyQuote"))}">${icon("quote")}<span>${esc(t("copyQuote"))}</span></button>
        </div>
        <blockquote class="match-quote">${highlightMatch(x.match_quote, activeQuery)}</blockquote>
      </div>`
    : `<p>${esc(excerpt(x))}</p>`;
  const lockHtml = x.folder_locked ? `<span class="lock-mark" title="${esc(t("lock.hint"))}">${icon("lock")}</span>` : "";
  const folderPill = x.folder_name
    ? `<span class="folder-pill" title="${esc(x.folder_name)}">${esc(x.folder_name)}${lockHtml}</span>`
    : `<span class="folder-pill unfiled">${esc(t("unfiled"))}</span>`;
  const teardownBadge = hasCap("viral_teardown") && hasTeardown
    ? `<span class="badge teardown">${icon("flame")}${esc(t("teardownDoneBadge"))}</span>`
    : "";
  const xTypeBadges = key === "x"
    ? resolveItemXTypes(x).map(xt => `<span class="x-type-badge is-${xt}" data-x-badge="${xt}">${esc(t("xType.badge." + xt))}</span>`).join("")
    : "";
  const actionBadgeHtml = renderActionBadge(x.action_badge);
  const aiButtons = removed ? "" : `<div class="card-ai-btns">
    <button type="button" class="btn small" data-action="classify" ${busyClassify ? "disabled" : ""} title="${esc(t("ai.classifyBtn"))}">${icon("sparkle")}<span>${esc(t(busyClassify ? "ai.classifying" : "ai.classifyCard"))}</span></button>
    ${hasCap("viral_teardown") ? `<button type="button" class="btn small" data-action="teardown" ${busyTeardown ? "disabled" : ""} title="${esc(t("ai.teardownBtn"))}">${icon("flame")}<span>${esc(t(busyTeardown ? "ai.teardownRunning" : "ai.teardownCard"))}</span></button>` : ""}
  </div>`;
  const authorText = byline(x);
  const authorEl = authorText
    ? `<button type="button" class="author-btn" data-action="filter-author" title="${esc(authorText)}">${esc(authorText)}</button>`
    : `<span class="byline-spacer" aria-hidden="true"></span>`;
  const metricsHtml = renderMetrics(x);
  const metricsBlock = metricsHtml ? `<div class="pf-metrics" data-pf-metrics>${metricsHtml}</div>` : "";
  return `<article class="clip ${key}${isSelected ? " is-selected" : ""}" data-id="${x.id}">
    <label class="card-select-wrap" title="${esc(t("batch.select"))}"><input type="checkbox" class="card-select" data-select-id="${x.id}" ${isSelected ? "checked" : ""}></label>
    ${coverBlock}
    <div class="clip-content">
      <div class="cover byline">
        <span class="platform">${platformIcon(key)}${sourceLabel(key)}</span>
        ${authorEl}
        ${x.duration_sec ? `<time>${Math.floor(x.duration_sec/60)}:${String(x.duration_sec%60).padStart(2,"0")}</time>` : ""}
        <time>${dateText(x.created_at)}</time>
        ${x.is_read ? "" : `<span class="dot" aria-label="${t("unread")}"></span>`}
      </div>
      <h2><button class="open-card" aria-label="${esc([title,authorText,sourceLabel(key)].filter(Boolean).join(" · "))}">${esc(title)}</button></h2>
      ${matchBlock}
      <div class="clip-foot">
        ${metricsBlock}
        <div class="card-pills">${folderPill}${xTypeBadges}${actionBadgeHtml}${teardownBadge}${badge(x)}${typeof renderCardQueueBadge === "function" ? renderCardQueueBadge("item", String(x.id)) : ""}</div>
        <div class="actions">${aiButtons}<div class="card-icon-btns">${actions}</div></div>
      </div>
    </div></article>`;
}
function folderCard(f) {
  const isUnfiled = !f.id;
  const previews = Array.isArray(f.preview_item_ids)
    ? f.preview_item_ids.slice(0, 4)
    : (Array.isArray(f.covers)
        ? f.covers.slice(0, 4).map(u => {
            const m = /\/api\/items\/(\d+)\/cover/.exec(String(u || ""));
            return m ? Number(m[1]) : 0;
          }).filter(Boolean)
        : []);
  const tiles = [0, 1, 2, 3].map(idx => {
    const pid = previews[idx];
    if (!demo && pid && coverOk(pid)) {
      return `<span class="folder-tile tile-${idx}"><img class="folder-tile-img" src="${esc(withBasePath(`/api/items/${pid}/cover`))}" loading="lazy" decoding="async" alt=""></span>`;
    }
    return `<span class="folder-tile tile-${idx}">${idx === 0 ? esc(f.icon || "📁") : ""}</span>`;
  }).join("");
  const count = isUnfiled ? (f.item_count ?? state.data.unfiled ?? 0) : (f.item_count || 0);
  const unread = f.unread_count || 0;
  const structured = f.structured_count || 0;
  const teardowns = f.teardown_count || 0;
  return `<article class="folder-card${count === 0 ? " is-empty" : ""}" data-folder-card="${f.id}">
    ${isUnfiled || f.is_default ? "" : `<button type="button" class="icon folder-card-edit" data-folder-edit="${f.id}" title="${esc(t("editFolder"))}" aria-label="${esc(t("editFolder"))}">${icon("more")}</button>`}
    <button type="button" class="folder-card-open" data-folder-open="${f.id}">
      <span class="folder-mosaic" aria-hidden="true">${tiles}</span>
      <span class="folder-card-body">
        <span class="folder-card-head">
          <strong class="folder-card-title">${esc((f.icon ? f.icon + " " : "") + f.name)}</strong>
          ${unread ? `<span class="folder-unread-pill">${esc(t("folderUnread", {n: unread}))}</span>` : ""}
        </span>
        <span class="folder-card-stats">${esc(hasCap("viral_teardown") ? t("folderStats", {n: count, s: structured, t: teardowns}) : t("folderStatsCore", {n: count, s: structured}))}</span>
        <span class="folder-card-foot">
          <span>${esc(isUnfiled ? t("unfiled") : t("folder"))}</span>
          ${f.latest_at ? `<time>${esc(dateText(f.latest_at))}</time>` : ""}
        </span>
      </span>
    </button>
  </article>`;
}
function creator(x, index) {
  const key = isWechatPlatform(x.platform) ? "wechat" : platformKey(x.platform);
  const activeQuery = ($("search-input")?.value || "").trim();
  return `<button class="creator ${key}" data-creator="${index}"><b>${esc(Array.from(x.author)[0])}</b>
    <strong>${highlightMatch(x.author, activeQuery)}</strong><span class="platform">${platformIcon(key, "plat-sm")}${sourceLabel(key)}</span>
    <span>${t("creatorStats",{n:x.item_count,u:x.unread_count})}</span>
    <small>${t("last")} · ${dateText(x.latest_at)}</small></button>`;
}

function normalizeCreatorPlatformParam(platform) {
  const s = String(platform || "").trim();
  return (!s || s.toLowerCase() === "all") ? "" : s;
}
function creatorCacheKey(author, platform, sort = "newest") {
  return `${normalizeCreatorPlatformParam(platform)}::${author || ""}::${sort || "newest"}`;
}
async function fetchCreatorWorks(author, platform = "", { force = false, sort = "newest" } = {}) {
  if (!author) return null;
  const cleanPlat = normalizeCreatorPlatformParam(platform);
  const cleanSort = sort || "newest";
  const cacheKey = creatorCacheKey(author, cleanPlat, cleanSort);
  if (!force && state.creatorWorksCache.has(cacheKey)) {
    return state.creatorWorksCache.get(cacheKey);
  }
  const qs = new URLSearchParams({ limit: "30", sort: cleanSort });
  if (cleanPlat) qs.set("platform", cleanPlat);
  const res = await api(`/api/creators/${encodeURIComponent(author)}/works?${qs}`);
  state.creatorWorksCache.set(cacheKey, res);
  return res;
}
function formatOptionalCount(val) {
  const n = Number(val);
  if (val === null || val === undefined || val === "" || !Number.isFinite(n) || n <= 0) return "—";
  return formatCompactCount(Math.round(n));
}
function formatMultiplierValue(val) {
  const n = Number(val);
  if (val === null || val === undefined || val === "" || !Number.isFinite(n) || n <= 0) return "—";
  return `${n.toFixed(1)}×`;
}
function safeProfileHttpUrl(raw) {
  const s = String(raw || "").trim();
  return /^https?:\/\/\S+$/i.test(s) ? s : "";
}
// Shared Author Profile Hero used by both Favorites and Viral Radar (single source of truth).
function renderAuthorProfileHero(profile, opts = {}) {
  const mode = opts.mode === "radar" ? "radar" : "favorites";
  const p = profile && typeof profile === "object" ? profile : {};
  const name = String(opts.author || p.author || p.nickname || p.creator_key || "—").trim();
  const rawPlat = String(opts.platform || p.platform || "web").trim().toLowerCase();
  const pKey = isWechatPlatform(rawPlat) ? "wechat" : platformKey(rawPlat);
  const isXhs = rawPlat === "xiaohongshu" || p.likes_label_kind === "likes_collects";
  const likesLabel = t(isXhs ? "radar.likesCollectsLabel" : "radar.likesLabel");
  const fansVal = p.follower_count ?? (Number(p.current_fans || 0) > 0 ? Number(p.current_fans) : null);
  const likesVal = p.total_favorited ?? ((Number(p.total_likes || 0) > 0 && ["douyin", "bilibili", "xiaohongshu"].includes(rawPlat)) ? Number(p.total_likes) : null);
  const followsVal = p.following_count ?? (Number(p.follows_count || 0) > 0 ? Number(p.follows_count) : null);
  const maxRatio = Number(p.viral_multiplier ?? p.max_score_ratio ?? 0) > 0 ? Number(p.viral_multiplier ?? p.max_score_ratio) : null;
  const avgRatio = Number(p.avg_score_ratio || 0) > 0 ? Number(p.avg_score_ratio) : null;
  const medianScore = Number(p.creator_median_score || 0) > 0 ? Number(p.creator_median_score) : null;
  const delta1d = p.delta_fans_1d !== null && p.delta_fans_1d !== undefined && p.delta_fans_1d !== "" ? formatRadarDelta(p.delta_fans_1d) : null;
  const viralCnt = Number(p.viral_count || p.viral_count_30d || 0);
  const workTotal = Math.max(Number(p.work_count || 0), Number(p.works_count || 0), Number(p.synced_works_count || 0), Number(opts.worksCount || 0));
  const favCnt = Number(p.favorite_count ?? opts.favCount ?? 0);
  const avgLikes = Number(p.avg_likes || 0);
  const avgViews = Number(p.avg_views || 0);
  const profileUrl = safeProfileHttpUrl(p.profile_url);
  const bio = String(p.bio || "").trim();
  const bioLong = bio.length > 96 || bio.split("\n").length > 2;
  const bioExpanded = Boolean(opts.bioExpanded);
  const allMissing = fansVal === null && likesVal === null && followsVal === null;
  const backAttr = mode === "radar" ? `data-radar-clear-creator="1"` : `data-ch-action="back"`;
  const backLabel = mode === "radar" ? t("radar.backToCreators") : t("creatorHomeBack");
  const bioToggleAttr = mode === "radar" ? `data-radar-bio-toggle="1"` : `data-ch-action="toggle-bio"`;
  const ratioSub = [
    avgRatio ? t("radar.avgRatioLabel", { v: `${avgRatio.toFixed(1)}×` }) : "",
    viralCnt > 0 ? `${t("radar.viralLabel")} ${viralCnt}` : (medianScore ? t("radar.medianScoreLabel", { v: formatCompactCount(Math.round(medianScore)) }) : ""),
  ].filter(Boolean).join(" · ");
  const extraBadges = [];
  if (workTotal > 0) extraBadges.push(`<span class="author-meta-chip">${esc(t("radar.worksLabel"))} <strong>${esc(formatCompactCount(workTotal))}</strong></span>`);
  if (mode === "favorites" || favCnt > 0) extraBadges.push(`<span class="author-meta-chip">${esc(t("creatorHomeMyFavs", { n: favCnt }))}</span>`);
  if (avgLikes > 0) extraBadges.push(`<span class="author-meta-chip">${esc(t("radar.avgLikes", { v: formatCompactCount(avgLikes) }))}</span>`);
  if (avgViews > 0) extraBadges.push(`<span class="author-meta-chip">${esc(t("radar.avgViews", { v: formatCompactCount(avgViews) }))}</span>`);
  const pinBtnHtml = (mode === "radar" && p.creator_key)
    ? `<button type="button" class="radar-pin-btn" data-radar-pin="${esc(p.creator_key)}" data-pinned="${p.pinned ? "1" : "0"}" aria-pressed="${!!p.pinned}">📌 ${esc(t(p.pinned ? "radar.pinned" : "radar.pin"))}</button>`
    : "";
  const activeHint = (mode === "radar" && p.has_radar_profile && !p.active)
    ? `<span class="radar-inactive-badge">${esc(t("radar.inactiveBadge"))}</span>`
    : "";

  return `
    <div class="author-hero ${pKey}${mode === "radar" ? " radar-active-creator" : ""}" data-author-hero="${mode}">
      <div class="author-hero-nav">
        <button type="button" class="btn small" ${backAttr}>${icon("prev")}<span>${esc(backLabel)}</span></button>
        <div class="author-hero-nav-right">
          ${pinBtnHtml}
          ${profileUrl ? `<a class="btn small" href="${esc(profileUrl)}" target="_blank" rel="noopener noreferrer">↗ ${esc(t("radar.openProfile"))}</a>` : ""}
        </div>
      </div>
      <div class="author-hero-head">
        <div class="pf-ch-avatar" aria-hidden="true">${esc(Array.from(name)[0] || "·")}</div>
        <div class="author-hero-id">
          <div class="pf-ch-name-row">
            <h2>${esc(name)}</h2>
            <span class="platform">${platformIcon(pKey, "plat-md")}<span>${esc(sourceLabel(pKey))}</span></span>
            ${p.watch_group ? `<span class="badge">${esc(p.watch_group)}</span>` : ""}
            ${activeHint}
          </div>
          <p class="author-hero-bio${bioLong && !bioExpanded ? " is-clamped" : ""}">${esc(bio || t("radar.bioEmpty"))}</p>
          ${bioLong ? `<button type="button" class="btn-link author-bio-toggle" ${bioToggleAttr}>${esc(t(bioExpanded ? "radar.bioCollapse" : "radar.bioExpand"))}</button>` : ""}
        </div>
      </div>
      <div class="author-kpi-grid" data-author-kpi-grid="${mode}">
        <div class="author-kpi-card" data-kpi="fans">
          <span class="author-kpi-label">${esc(t("radar.fansLabel"))}</span>
          <strong class="author-kpi-val${fansVal === null ? " is-muted" : ""}">${esc(formatOptionalCount(fansVal))}</strong>
          ${delta1d && fansVal !== null ? `<small class="author-kpi-sub ${delta1d.cls}">${esc(t("radar.delta1dLabel"))} ${esc(delta1d.text)}</small>` : ""}
        </div>
        <div class="author-kpi-card" data-kpi="likes">
          <span class="author-kpi-label">${esc(likesLabel)}</span>
          <strong class="author-kpi-val${likesVal === null ? " is-muted" : ""}">${esc(formatOptionalCount(likesVal))}</strong>
        </div>
        <div class="author-kpi-card" data-kpi="follows">
          <span class="author-kpi-label">${esc(t("radar.followsLabel"))}</span>
          <strong class="author-kpi-val${followsVal === null ? " is-muted" : ""}">${esc(formatOptionalCount(followsVal))}</strong>
        </div>
        <div class="author-kpi-card is-accent" data-kpi="multiplier">
          <span class="author-kpi-label">${esc(t("radar.multiplierLabel"))}</span>
          <strong class="author-kpi-val${maxRatio === null ? " is-muted" : ""}">${esc(formatMultiplierValue(maxRatio))}</strong>
          ${ratioSub ? `<small class="author-kpi-sub">${esc(ratioSub)}</small>` : ""}
        </div>
      </div>
      ${extraBadges.length ? `<div class="author-meta-row">${extraBadges.join("")}</div>` : ""}
      ${allMissing ? `<p class="author-snapshot-hint" data-author-snapshot-hint="1">${esc(t("radar.noSnapshotHint"))}</p>` : ""}
    </div>
  `;
}
function renderWorkItem(w, currentItemId = 0) {
  const coverSrc = !demo && w.id && w.cover_url && coverOk(w.id)
    ? withBasePath(`/api/items/${w.id}/cover`)
    : (!demo && w.video_key && w.cover_proxy_url && coverOk("radar:" + w.video_key) ? withBasePath(w.cover_proxy_url) : "");
  const hasCover = !!coverSrc;
  const isCurrent = currentItemId && w.id && w.id === currentItemId;
  const isSavedFav = Boolean(w.id) && Number(w.is_favorite ?? 0) !== 0 && !w.deleted_at;
  const savedBadge = isSavedFav
    ? `<span class="badge analysis">${esc(t("creatorHomeSavedBadge"))}</span>`
    : `<span class="badge">${esc(t("creatorHomeUnsavedBadge"))}</span>`;
  const ratio = Number(w.viral_multiplier ?? w.score_ratio ?? 0);
  const ratioHot = !!w.is_viral || ratio >= VIRAL_RATIO_THRESHOLD;
  const ratioBadge = ratio > 0
    ? `<span class="pf-ratio-badge${ratioHot ? " is-hot" : ""}" data-work-ratio="${ratio.toFixed(2)}">${ratioHot ? "🔥 " : ""}${ratio.toFixed(1)}×</span>`
    : "";
  const openAttr = w.id
    ? `data-open-work-id="${esc(w.id)}"`
    : (w.video_key ? `data-open-radar-key="${esc(w.video_key)}"` : "");
  return `<button type="button" class="pf-work-item${hasCover ? "" : " no-cover"}${isCurrent ? " is-current" : ""}" ${openAttr}>
    ${hasCover ? `<span class="pf-work-cover"><img src="${esc(coverSrc)}" loading="lazy" decoding="async" alt=""></span>` : ""}
    <span class="pf-work-body">
      <span class="pf-work-title-row">
        <strong class="pf-work-title">${esc(w.title || w.url || "")}</strong>
        ${ratioBadge}
        ${isCurrent ? `<span class="badge source">${esc(t("creatorHomeCurrent"))}</span>` : savedBadge}
      </span>
      <span class="pf-work-meta">
        ${platformIcon(w.platform, "plat-sm")}
        <span>${esc(dateText(w.published_at || w.created_at) || "")}</span>
        ${w.duration_sec ? `<span>${Math.floor(w.duration_sec/60)}:${String(w.duration_sec%60).padStart(2,"0")}</span>` : ""}
      </span>
      ${renderMetrics(w) ? `<span class="pf-metrics">${renderMetrics(w)}</span>` : ""}
    </span>
  </button>`;
}
function renderCreatorHomeShell(favCount = 0) {
  const box = $("creator-home");
  if (!box) return;
  const ch = state.creatorHome;
  const showHome = state.view === "creator-home" && !!ch.author;
  box.hidden = !showHome;
  if (!showHome) return;
  const pKey = ch.platform || ch.data?.platform || "web";
  const works = Array.isArray(ch.data?.recent_works) ? ch.data.recent_works : [];
  const worksCount = ch.data?.works_30d_count ?? works.length;
  const profileData = ch.data?.profile || {
    author: ch.author,
    platform: pKey,
    favorite_count: ch.data?.favorite_count ?? favCount,
    work_count: ch.data?.work_count ?? ch.data?.works_count ?? worksCount,
    follower_count: ch.data?.follower_count ?? null,
    following_count: ch.data?.following_count ?? null,
    total_favorited: ch.data?.total_favorited ?? null,
    viral_multiplier: ch.data?.viral_multiplier ?? null,
    avg_score_ratio: ch.data?.avg_score_ratio ?? null,
    bio: ch.data?.bio ?? "",
    profile_url: ch.data?.profile_url ?? "",
  };
  const sortOptions = ["newest", "ratio", "likes", "score"].map(k =>
    `<option value="${k}"${(ch.sort || "newest") === k ? " selected" : ""}>${esc(t(`radar.sortWork.${k}`))}</option>`
  ).join("");
  let worksHtml = "";
  if (ch.subtab === "works30") {
    if (ch.loading) worksHtml = `<div class="pf-works-empty">${esc(t("sync.busy"))}</div>`;
    else if (ch.error) worksHtml = `<div class="pf-works-empty">${esc(displayPath(ch.error))}</div>`;
    else if (!works.length) worksHtml = `<div class="pf-works-empty">${esc(t("creatorHomeEmptyWorks"))}</div>`;
    else worksHtml = `<div class="pf-works-list" data-pf-creator-works>${works.map(w => renderWorkItem(w)).join("")}</div>`;
  }
  box.innerHTML = `
    ${renderAuthorProfileHero(profileData, {
      mode: "favorites",
      author: ch.author,
      platform: pKey,
      favCount: ch.data?.favorite_count ?? favCount,
      worksCount,
      bioExpanded: !!ch.bioExpanded,
    })}
    <div class="pf-ch-toolbar">
      <div class="pf-ch-subtabs" role="tablist">
        <button type="button" data-ch-subtab="favorites" aria-pressed="${ch.subtab === "favorites"}">${esc(t("creatorHomeMyFavs", { n: ch.data?.favorite_count ?? favCount }))}</button>
        <button type="button" data-ch-subtab="works30" aria-pressed="${ch.subtab === "works30"}">${esc(t("creatorHomeRecent30", { n: worksCount }))}</button>
      </div>
      ${ch.subtab === "works30" ? `<select id="creator-home-sort" class="radar-select" aria-label="${esc(t("sort"))}">${sortOptions}</select>` : ""}
    </div>
    ${worksHtml}
  `;
}
async function openCreatorHome(author, platform = "", subtab = "works30", sort = "newest", { reloadItems = true, keepBioExpanded = false } = {}) {
  const cleanAuthor = String(author || "").trim();
  if (!cleanAuthor) return;
  if ($("detail-modal")?.open) {
    try { await closeReader(); } catch (err) { error(err); return; }
  }
  const cleanPlat = normalizeCreatorPlatformParam(platform);
  const cleanSort = sort || "newest";
  const seq = ++state.creatorHomeSeq;
  hideSidebar();
  state.view = "creator-home";
  state.author = cleanAuthor;
  state.platform = cleanPlat;
  state.folder = "";
  state.page = 0;
  state.selectedIds.clear();
  state.creatorHome = {
    author: cleanAuthor,
    platform: cleanPlat,
    subtab,
    sort: cleanSort,
    bioExpanded: keepBioExpanded ? !!state.creatorHome.bioExpanded : false,
    data: keepBioExpanded ? state.creatorHome.data : null,
    loading: true,
    error: "",
    seq,
  };
  renderSide();
  if (reloadItems) window.scrollTo(0, 0);
  renderCreatorHomeShell(keepBioExpanded ? (state.creatorHome.data?.favorite_count ?? state.rows.length) : 0);
  if (reloadItems) loadItems().catch(error);
  try {
    const res = await fetchCreatorWorks(cleanAuthor, cleanPlat, { force: true, sort: cleanSort });
    if (seq === state.creatorHomeSeq && state.view === "creator-home" && state.creatorHome.author === cleanAuthor) {
      state.creatorHome.data = res;
      state.creatorHome.loading = false;
      renderCreatorHomeShell(res?.favorite_count ?? state.rows.length);
      if (state.creatorHome.subtab === "works30") {
        $("item-grid").hidden = true;
        $("empty").hidden = true;
        $("pages").hidden = true;
      }
    }
  } catch (err) {
    if (seq === state.creatorHomeSeq && state.view === "creator-home" && state.creatorHome.author === cleanAuthor) {
      state.creatorHome.loading = false;
      state.creatorHome.error = err.message || t("sync.error");
      renderCreatorHomeShell(state.rows.length);
    }
  }
}

function updateBatchBar() {
  const bar = $("batch-bar");
  if (!bar) return;
  const count = state.selectedIds.size;
  const inItemsView = state.view !== "creators" && state.view !== "folders" && state.view !== "layers" && state.view !== "chats" && state.view !== "radar" && !(state.view === "creator-home" && state.creatorHome.subtab === "works30");
  bar.hidden = !inItemsView || (!state.selectMode && count === 0);
  $("item-grid").classList.toggle("select-mode", state.selectMode || count > 0);
  const toggleBtn = $("select-mode-btn");
  if (toggleBtn) {
    toggleBtn.hidden = !inItemsView;
    toggleBtn.setAttribute("aria-pressed", String(state.selectMode));
    const span = toggleBtn.querySelector("span");
    if (span) span.textContent = t(state.selectMode ? "batch.selecting" : "batch.select");
  }
  if (bar.hidden) return;
  $("batch-count").textContent = t("batch.count", {n: count});
  const inTrash = state.view === "trash";
  const disable = count === 0 || state.batchBusy;
  for (const id of ["batch-classify-btn", "batch-teardown-btn", "batch-move-btn", "batch-read-btn", "batch-remove-btn"]) {
    const btn = $(id);
    if (!btn) continue;
    btn.disabled = disable;
    if (id !== "batch-remove-btn") {
      btn.hidden = inTrash || (id === "batch-teardown-btn" && !hasCap("viral_teardown"));
    }
  }
  const remBtn = $("batch-remove-btn");
  if (remBtn) {
    remBtn.innerHTML = icon(inTrash ? "restore" : "trash") + `<span>${esc(t(inTrash ? "batch.restore" : "batch.remove"))}</span>`;
    remBtn.classList.toggle("danger", !inTrash);
  }
}

let listVersion = 0;
async function loadItems() {
  const version = ++listVersion;
  const creators = state.view === "creators";
  const foldersView = state.view === "folders";
  const layersView = state.view === "layers";
  const chatsView = state.view === "chats";
  const radarView = state.view === "radar";
  const creatorHomeView = state.view === "creator-home";
  const chBox = $("creator-home");
  if (chBox && !creatorHomeView) chBox.hidden = true;
  const layersBox = $("layers-board");
  if (layersBox) layersBox.hidden = !layersView;
  const chatsBox = $("chats-view");
  if (chatsBox) chatsBox.hidden = !chatsView;
  const radarBox = $("radar-view");
  if (radarBox) radarBox.hidden = !radarView;
  $("item-grid").hidden = layersView || chatsView || radarView;
  const filterLabels = ["folder-filter-label", "teardown-filter-label", "stage-label", "sort-label"];
  for (const fid of filterLabels) {
    if (!$(fid)) continue;
    if (fid === "teardown-filter-label" && !hasCap("viral_teardown")) {
      $(fid).hidden = true;
      continue;
    }
    $(fid).hidden = foldersView || creatorHomeView || layersView || chatsView || radarView || (creators && fid === "sort-label");
  }
  if ($("new-folder-view-btn")) $("new-folder-view-btn").hidden = !foldersView;
  renderPlatformBrowseToggle();
  if (radarView) {
    renderXTypeBar();
    if ($("folder-breadcrumb")) $("folder-breadcrumb").hidden = true;
    $("selection").hidden = true;
    $("empty").hidden = true;
    $("pages").hidden = true;
    $("empty-trash").hidden = true;
    if ($("mark-scope-read-btn")) $("mark-scope-read-btn").hidden = true;
    $("heading").textContent = (state.radar.platform && state.radar.platform !== "all")
      ? `${t("radar")} · ${radarPlatformLabel(state.radar.platform)}`
      : t("radar");
    $("count").textContent = state.radar.overview
      ? String(
          state.radar.mode === "creators"
            ? state.radar.creatorsTotal
            : (state.radar.mode === "deconstructions"
              ? (state.radar.deconSubMode === "refs" ? state.radar.refsTotal : state.radar.deconsTotal)
              : state.radar.videosTotal)
        )
      : "";
    updateBatchBar();
    await loadRadarView();
    return;
  }
  if (chatsView) {
    renderXTypeBar();
    if ($("folder-breadcrumb")) $("folder-breadcrumb").hidden = true;
    $("selection").hidden = true;
    $("empty").hidden = true;
    $("pages").hidden = true;
    $("empty-trash").hidden = true;
    if ($("mark-scope-read-btn")) $("mark-scope-read-btn").hidden = true;
    $("heading").textContent = t("chats");
    $("count").textContent = state.data.chat_sessions_count || 0;
    updateBatchBar();
    await loadRecentChatsView();
    return;
  }
  if (layersView) {
    renderXTypeBar();
    if ($("folder-breadcrumb")) $("folder-breadcrumb").hidden = true;
    $("selection").hidden = true;
    $("empty").hidden = true;
    $("pages").hidden = true;
    $("empty-trash").hidden = true;
    if ($("mark-scope-read-btn")) $("mark-scope-read-btn").hidden = true;
    $("heading").textContent = t("layers");
    $("count").textContent = "LOD 0 · 1 · 2";
    updateBatchBar();
    await loadLayersBoard();
    return;
  }
  const crumb = $("folder-breadcrumb");
  if (crumb) {
    const showCrumb = !foldersView && !creators && !!state.folder;
    crumb.hidden = !showCrumb;
    if (showCrumb) {
      const backLabel = $("back-to-folders-label");
      if (backLabel) {
        backLabel.textContent = state.platform
          ? t("backPlatformFolders", { platform: sourceLabel(state.platform) })
          : t("backFolders");
      }
      const folderSource = (state.platform && state.platformFolders?.platform === state.platform)
        ? (state.platformFolders.folders || [])
        : (state.data.folders || []);
      const folderObj = folderSource.find(f => String(f.id) === String(state.folder))
        || (state.data.folders || []).find(f => String(f.id) === String(state.folder));
      $("crumb-name").textContent = folderObj ? folderObj.name : t("unfiled");
      $("crumb-meta").textContent = folderObj
        ? (hasCap("viral_teardown")
            ? t("folderStats", {n: folderObj.item_count || 0, s: folderObj.structured_count || 0, t: folderObj.teardown_count || 0})
            : t("folderStatsCore", {n: folderObj.item_count || 0, s: folderObj.structured_count || 0}))
        : "";
    }
  }
  if (foldersView) {
    renderXTypeBar();
    let folderRows = [];
    let unfiledCount = Number(state.data.unfiled || 0);
    if (state.platform) {
      const pfData = await api("/api/folders?platform=" + encodeURIComponent(state.platform));
      if (version !== listVersion) return;
      folderRows = [...(pfData.folders || [])];
      unfiledCount = Number(pfData.unfiled || 0);
      state.platformFolders = { platform: state.platform, folders: folderRows, unfiled: unfiledCount };
    } else {
      state.platformFolders = null;
      folderRows = [...(state.data.folders || [])];
    }
    if (unfiledCount > 0 || !folderRows.length) {
      folderRows.push({id: 0, name: t("unfiled"), icon: "📥", is_default: 1, item_count: unfiledCount});
    }
    const q = $("search-input").value.trim().toLowerCase();
    const visible = q ? folderRows.filter(f => String(f.name || "").toLowerCase().includes(q)) : folderRows;
    state.rows = [];
    $("heading").textContent = state.platform ? `${sourceLabel(state.platform)} · ${t("foldersView")}` : t("foldersView");
    $("count").textContent = visible.length;
    $("empty-trash").hidden = true;
    if ($("mark-scope-read-btn")) $("mark-scope-read-btn").hidden = true;
    $("selection").hidden = true;
    $("item-grid").classList.add("folder-grid");
    $("item-grid").innerHTML = visible.map(folderCard).join("");
    $("empty").hidden = visible.length !== 0;
    if (!visible.length) {
      $("empty-title").textContent = t("nothing");
      $("empty-hint").textContent = t("noResults");
      $("empty-action").hidden = false;
      $("empty-action").innerHTML = icon("close") + esc(t("clear"));
      $("empty-action").onclick = () => navigate("folders", state.platform, "");
    }
    $("pages").hidden = true;
    updateBatchBar();
    return;
  }
  $("item-grid").classList.remove("folder-grid");
  const query = new URLSearchParams({
    q: $("search-input").value.trim(),
    stage: $("stage").value,
    sort: $("sort").value,
    platform: state.platform,
    author: state.author,
    folder_id: state.folder,
    classified: state.classified || "all",
    teardown: state.teardown || "all",
    x_type: platformKey(state.platform) === "x" ? (state.xType || "all") : "",
    deleted: +(state.view === "trash"),
    unread: +(state.view === "unread"),
    has_skill: +(state.view === "skills"),
    offset: state.page * pageSize,
    limit: pageSize,
  });
  const data = await api((creators ? "/api/creators?" : "/api/items?") + query);
  if (version !== listVersion) return;
  if (data.x_type_counts && typeof data.x_type_counts === "object") {
    state.xTypeCounts = data.x_type_counts;
  } else if (platformKey(state.platform) !== "x") {
    state.xTypeCounts = null;
  }
  renderXTypeBar();
  const total = creators ? data.creators.length : data.total;
  const rows = creators ? data.creators.slice(state.page*pageSize,(state.page+1)*pageSize) : data.items;
  if (!rows.length && state.page > 0) {
    state.page = 0;
    return loadItems();
  }
  state.rows = rows;
  $("heading").textContent = creatorHomeView ? state.creatorHome.author : t(state.view);
  $("count").textContent = total;
  $("empty-trash").hidden = state.view !== "trash" || !state.data.deleted_items;
  const unreadOnPage = creators || creatorHomeView || state.view === "trash" ? [] : rows.filter(r => !r.is_read).map(r => r.id);
  const markBtn = $("mark-scope-read-btn");
  if (markBtn) {
    markBtn.hidden = !unreadOnPage.length;
    markBtn.textContent = t("markScopeRead", {n: unreadOnPage.length});
    markBtn.dataset.unreadIds = unreadOnPage.join(",");
  }
  const labels = [];
  if (!creatorHomeView) {
    if (state.platform) labels.push(sourceLabel(state.platform));
    if (state.folder && state.folder !== "0") {
      const fObj = (state.data.folders || []).find(f => String(f.id) === String(state.folder));
      if (fObj) labels.push(fObj.name);
    } else if (state.folder === "0" || state.classified === "no") {
      labels.push(t("classifiedNo"));
    } else if (state.classified === "yes") {
      labels.push(t("classifiedYes"));
    }
    if (platformKey(state.platform) === "x" && state.xType && state.xType !== "all") {
      labels.push(t("xType." + state.xType));
    }
    if (state.author) labels.push(state.author);
    if (state.teardown !== "all") labels.push(t("clear"));
  }
  $("selection").hidden = !labels.length;
  $("selection").innerHTML = `<button id="clear-filters">${esc(labels.join(" · "))} ${icon("close")}</button>`;
  if (creatorHomeView) {
    renderCreatorHomeShell(total);
    if (state.creatorHome.subtab === "works30") {
      $("item-grid").hidden = true;
      $("empty").hidden = true;
      $("pages").hidden = true;
      updateBatchBar();
      return;
    }
    $("item-grid").hidden = false;
  }
  $("item-grid").innerHTML = rows.map(creators ? creator : card).join("");
  $("empty").hidden = total !== 0;
  const first = !state.data.total_items && !state.folder && state.view === "all" && !labels.length && !query.get("q") && !query.get("stage");
  $("empty-title").textContent = t(creatorHomeView ? "creatorHomeEmptyFavs" : first ? "noData" : "nothing");
  $("empty-hint").textContent = t(creatorHomeView ? "noResults" : first ? (demo ? "volatile" : "emptyHint") : "noResults");
  $("empty-action").hidden = first;
  $("empty-action").innerHTML = icon("close") + esc(t("clear"));
  $("empty-action").onclick = () => navigate();
  $("pages").hidden = total <= pageSize;
  $("prev").disabled = !state.page;
  $("next").disabled = (state.page+1)*pageSize >= total;
  $("page-info").textContent = `${state.page+1} / ${Math.ceil(total/pageSize)}`;
  updateBatchBar();
}
function navigate(view = "all", platform = "", folder = "", author = "") {
  hideSidebar();
  if (activeModule(state.view) === "library" && activeModule(view) !== "library") {
    snapshotLibraryMemory();
  }
  const nextFolder = folder === "0" ? "" : String(folder || "");
  const nextClassified = folder === "0" ? "no" : "all";
  Object.assign(state,{view,platform,folder:nextFolder,author,page:0,classified:nextClassified,teardown:"all",xType:"all",xTypeCounts:null});
  // Leaving the creator page must also drop its header state, or showHome stays true.
  if (view !== "creator-home") {
    state.creatorHomeSeq += 1;
    state.creatorHome = { author: "", platform: "", subtab: "works30", sort: "newest", bioExpanded: false, data: null, loading: false, error: "", seq: state.creatorHomeSeq };
  }
  if (activeModule(view) === "library") snapshotLibraryMemory();
  state.selectedIds.clear();
  closeGlobalSearchPanel();
  $("search-input").value = $("stage").value = "";
  syncSearchClearBtn();
  if ($("teardown-filter")) $("teardown-filter").value = "all";
  $("sort").value = "newest";
  renderSide();
  window.scrollTo(0,0);
  reportAppPageView(view, {
    subview: view === "layers"
      ? String(state.layers.subview || "board")
      : (view === "radar" ? String(state.radar.mode || "videos") : String(view || "all")),
  });
  loadItems().catch(error);
}
function switchPrimaryModule(targetMod) {
  hideSidebar();
  const curMod = activeModule();
  if (curMod === "library" && targetMod !== "library") {
    snapshotLibraryMemory();
  }
  if (targetMod === "library") {
    if (curMod === "library") {
      if (state.view === "creator-home") return navigate("all", state.platform, "");
      return;
    }
    const mem = state.libraryMemory || { view: "all", platform: "", folder: "", author: "", classified: "all", teardown: "all", xType: "all" };
    Object.assign(state, {
      view: mem.view || "all",
      platform: mem.platform || "",
      folder: mem.folder || "",
      author: mem.author || "",
      page: 0,
      classified: mem.classified || "all",
      teardown: mem.teardown || "all",
      xType: mem.xType || "all",
      xTypeCounts: null,
    });
    state.creatorHomeSeq += 1;
    state.creatorHome = { author: "", platform: "", subtab: "works30", sort: "newest", bioExpanded: false, data: null, loading: false, error: "", seq: state.creatorHomeSeq };
    state.selectedIds.clear();
    closeGlobalSearchPanel();
    $("search-input").value = $("stage").value = "";
    syncSearchClearBtn();
    if ($("teardown-filter")) $("teardown-filter").value = state.teardown || "all";
    $("sort").value = "newest";
    renderSide();
    window.scrollTo(0, 0);
    reportAppPageView("iclip-favorites", { subview: String(state.view || "all") });
    loadItems().catch(error);
    return;
  }
  if (curMod === targetMod) return;
  return navigate(targetMod, "");
}
async function switchRadarMode(nextMode) {
  hideSidebar();
  const normalized = nextMode === "creators" ? "creators" : (nextMode === "deconstructions" ? "deconstructions" : "videos");
  if (state.view !== "radar") {
    if (activeModule() === "library") snapshotLibraryMemory();
    state.radar.mode = normalized;
    return navigate("radar", "");
  }
  if (state.radar.mode === normalized) return;
  state.radar.mode = normalized;
  if (normalized === "creators") {
    state.radar.creatorKey = "";
    state.radar.creatorLabel = "";
    state.radar.creatorProfile = null;
    state.radar.creatorBioExpanded = false;
    state.radar.creatorsOffset = 0;
  } else if (normalized === "deconstructions") {
    state.radar.deconsOffset = 0;
    state.radar.refsOffset = 0;
  } else {
    state.radar.videosOffset = 0;
  }
  renderSide();
  renderRadarView();
  const loader = normalized === "creators"
    ? loadRadarCreators
    : (normalized === "deconstructions" ? loadRadarDeconstructions : loadRadarVideos);
  await loader().catch(error);
}
async function selectRadarPlatform(plat) {
  hideSidebar();
  const nextPlat = plat || "all";
  const changed = state.radar.platform !== nextPlat;
  state.radar.platform = nextPlat;
  if (changed) {
    state.radar.creatorKey = "";
    state.radar.creatorLabel = "";
    state.radar.videosOffset = 0;
    state.radar.creatorsOffset = 0;
    state.radar.deconsOffset = 0;
    state.radar.refsOffset = 0;
  }
  renderSide();
  renderRadarView();
  const loader = state.radar.mode === "creators"
    ? loadRadarCreators
    : (state.radar.mode === "deconstructions" ? loadRadarDeconstructions : loadRadarVideos);
  await loader().catch(error);
}
async function refresh() { await Promise.all([loadOverview(), loadItems(), typeof loadQueueSnapshot === "function" ? loadQueueSnapshot({ silent: true }) : Promise.resolve()]); }

function folderOptions(el, item) {
  el.replaceChildren(new Option(t("unfiled"), "0"));
  for (const folder of (state.data.folders || [])) el.add(new Option(folder.name,folder.id));
  el.value = item?.folder_id || "0";
}
function editFolder(folder) {
  $("folder-title").textContent = t(folder ? "editFolder" : "newFolder");
  $("new-folder-name").value = folder?.name || "";
  $("delete-folder").hidden = !folder;
  state.editingFolder = folder;
  show("folder-modal");
}
async function changeFolder(remove = false) {
  const folder = state.editingFolder;
  const name = $("new-folder-name").value.trim();
  await write("/api/folders" + (folder ? "/" + folder.id : ""), {name}, remove ? "DELETE" : folder ? "PATCH" : "POST");
  $("folder-modal").close();
  if (remove && state.folder === String(folder.id)) state.folder = "";
  await refresh();
}

// Coalesce only edited fields. A write arriving while another is in flight follows it,
// and Esc waits for both. Never replace the note editor with a stale Host-First response.
let saveTimer;
function dirty(field, value) {
  const draft = state.draft;
  state.editRevision += 1;
  draft.changes[field] = value;
  if (field === "personal_note") syncNoteCount();
  $("note-status").textContent = t("dirty");
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => flush().catch(error), 500);
}
async function flush() {
  clearTimeout(saveTimer);
  const draft = state.draft;
  if (!draft) return;
  if (draft.pending) return draft.pending;
  draft.pending = (async () => {
    while (Object.keys(draft.changes).length) {
      const updates = draft.changes;
      draft.changes = {};
      if ("is_read" in updates) draft.inFlightRead = updates.is_read;
      $("note-status").textContent = t("saving");
      try {
        if (draft.kind === "radar" && draft.videoKey) {
          if ("personal_note" in updates) {
            const res = await write(`/api/radar/videos/${encodeURIComponent(draft.videoKey)}`, { personal_note: updates.personal_note }, "PATCH");
            if (state.activeItem && activeReaderTargetKey(state.activeItem) === draft.key) {
              state.activeItem.personal_note = updates.personal_note;
            }
            const rRow = state.radar.videos.find(x => x.video_key === draft.videoKey);
            if (rRow) rRow.user_note = updates.personal_note;
            if (res?.reader_item && state.activeItem && activeReaderTargetKey(state.activeItem) === draft.key) {
              state.activeItem.personal_note = String(res.reader_item.personal_note ?? updates.personal_note);
            }
          }
          draft.modified = true;
        } else {
          const res = await patch(draft.id, updates);
          if (state.activeItem?.id === draft.id) {
            if ("personal_note" in updates) state.activeItem.personal_note = updates.personal_note;
            if ("tags" in updates) state.activeItem.tags = updates.tags;
            if ("folder_id" in updates) {
              state.activeItem.folder_id = updates.folder_id;
              syncReaderFolder();
            }
            if ("folder_locked" in updates) state.activeItem.folder_locked = updates.folder_locked;
            else if (res?.item?.id === draft.id && "folder_locked" in res.item) state.activeItem.folder_locked = res.item.folder_locked;
            if ("is_read" in updates) state.activeItem.is_read = updates.is_read;
            syncFolderLockUI(state.activeItem);
          }
          draft.modified = true;
        }
      } catch (err) {
        draft.changes = {...updates,...draft.changes};
        $("note-status").textContent = t("dirty");
        throw err;
      } finally {
        if ("is_read" in updates) draft.inFlightRead = undefined;
      }
    }
    $("note-status").textContent = t(demo ? "inMemory" : "saved");
  })();
  try { await draft.pending; } finally { draft.pending = null; }
}
async function closeReader() {
  const draft = state.draft;
  if (draft) {
    if (draft.closing) return;
    draft.closing = true;
    try { await flush(); } catch (err) { draft.closing = false; throw err; }
  }
  const dlg = $("detail-modal");
  if (dlg?.open) dlg.close();
  state.draft = state.activeItem = null;
  state.activeQuote = "";
  state.activeMatchField = "";
  if (draft?.modified) await refresh();
}
function highlightBodyMatch(body, query, matchQuote = "") {
  const nodes = [...body.querySelectorAll("p, li, blockquote, h1, h2, h3, h4, td, pre[data-pf-raw-text]")]
    .filter(el => !el.classList?.contains("generated-heading"));
  if (!nodes.length) return null;
  const norm = s => String(s || "").replace(/\s+/g, " ").trim().toLowerCase();
  const stripTs = s => norm(s).replace(/^\[\d{1,2}:\d{2}(?::\d{2})?\]\s*/, "");
  const cleanQuote = stripTs(String(matchQuote || "").replace(/^…+|…+$/g, ""));

  if (cleanQuote) {
    const exact = nodes.find(el => norm(el.textContent).includes(cleanQuote));
    if (exact) {
      exact.classList.add("match-hit");
      return exact;
    }
  }
  const terms = String(query || "").trim().split(/\s+/).filter(Boolean).slice(0, 8).map(t => t.toLowerCase());
  if (!terms.length) return null;
  if (terms.length > 1) {
    const allHit = nodes.find(el => {
      const low = norm(el.textContent);
      return terms.every(term => low.includes(term));
    });
    if (allHit) {
      allHit.classList.add("match-hit");
      return allHit;
    }
  }
  const target = [...terms].sort((a, b) => b.length - a.length)[0];
  for (const el of nodes) {
    if (norm(el.textContent).includes(target)) {
      el.classList.add("match-hit");
      return el;
    }
  }
  return null;
}
function scrollMatchIntoView(body) {
  const hit = body.querySelector(".match-hit");
  if (!hit) {
    body.scrollTop = 0;
    return;
  }
  const disclosure = hit.closest?.("details");
  if (disclosure) disclosure.open = true;
  const centerHit = () => {
    if (typeof body.contains === "function" && !body.contains(hit)) return;
    const bodyRect = typeof body.getBoundingClientRect === "function" ? body.getBoundingClientRect() : null;
    const hitRect = typeof hit.getBoundingClientRect === "function" ? hit.getBoundingClientRect() : null;
    if (bodyRect && hitRect && bodyRect.height > 0) {
      const targetTop = body.scrollTop + (hitRect.top - bodyRect.top) - (bodyRect.height - hitRect.height) / 2;
      const maxScroll = Math.max(0, (body.scrollHeight || 0) - (body.clientHeight || Math.round(bodyRect.height)));
      body.scrollTop = Math.max(0, Math.min(maxScroll, Math.round(targetTop)));
      const afterHit = hit.getBoundingClientRect();
      const afterBody = body.getBoundingClientRect();
      if ((afterHit.top < afterBody.top || afterHit.bottom > afterBody.bottom) && typeof hit.scrollIntoView === "function") {
        hit.scrollIntoView({ block: "center", behavior: "instant" });
      }
    } else if (typeof hit.scrollIntoView === "function") {
      hit.scrollIntoView({ block: "center", behavior: "instant" });
    }
  };
  centerHit();
  let userScrolled = false;
  const onUserScroll = () => { userScrolled = true; };
  if (typeof body.addEventListener === "function") {
    body.addEventListener("wheel", onUserScroll, { once: true, passive: true });
    body.addEventListener("touchstart", onUserScroll, { once: true, passive: true });
  }
  setTimeout(() => {
    if (!userScrolled) centerHit();
  }, 0);
}
function isRadarOnlyItem(item) {
  return Boolean(item && item.is_radar_only && !item.id);
}
function canRadarDirectInteract(item) {
  return Boolean(item && isRadarOnlyItem(item) && item.radar?.video_key);
}
function isRadarBlockedItem(item) {
  return Boolean(item && isRadarOnlyItem(item) && !item.radar?.video_key);
}
function activeReaderTargetKey(item) {
  if (!item) return "";
  if (item.id) return `item:${item.id}`;
  if (item.radar?.video_key) return `radar:${item.radar.video_key}`;
  return "";
}
function isItemRemoved(item) {
  return !!(item && !isRadarOnlyItem(item) && (item.deleted_at || item.is_favorite === 0));
}
function syncReaderRemovedUI(item) {
  if (!item) return;
  const radarOnly = isRadarOnlyItem(item);
  const blockedRadar = isRadarBlockedItem(item);
  const removed = isItemRemoved(item);
  const itemOnlyDisabled = removed || radarOnly;
  const interactDisabled = removed || blockedRadar;
  for (const key of ["tags","source-link","modal-folder-select","modal-read-btn"]) {
    if ($(key)) $(key).disabled = itemOnlyDisabled;
  }
  for (const key of ["personal-note","note-save","chat-session-select","chat-new-btn","chat-rename-btn","chat-delete-btn","chat-input","chat-send-btn"]) {
    if ($(key)) $(key).disabled = interactDisabled;
  }
  const hostEl = $("detail-modal").querySelector(".host");
  if (hostEl) hostEl.hidden = itemOnlyDisabled;
  if ($("tools")) $("tools").hidden = itemOnlyDisabled;
  if ($("filing")) $("filing").hidden = radarOnly;
  if ($("source")) $("source").hidden = radarOnly;
  const toolsBtn = document.querySelector('#reader-menu [data-archive="tools"]');
  if (toolsBtn) toolsBtn.hidden = itemOnlyDisabled;
  for (const k of ["filing", "source"]) {
    const ab = document.querySelector(`#reader-menu [data-archive="${k}"]`);
    if (ab) ab.hidden = radarOnly;
  }
  const readBtn = $("modal-read-btn");
  if (readBtn) readBtn.hidden = radarOnly;
  const rm = $("remove");
  if (rm) {
    rm.hidden = radarOnly;
    rm.textContent = t(removed ? "restore" : "remove");
    rm.title = t(removed ? "restore" : "remove");
    rm.setAttribute("aria-label", rm.title);
  }
  syncFolderLockUI(item);
}
function syncFolderLockUI(item) {
  const row = $("folder-lock-row");
  const badgeEl = $("folder-lock-badge");
  const btn = $("folder-lock-toggle");
  const reasonEl = $("classify-reason-note");
  if (!row || !item) return;
  const locked = !!item.folder_locked;
  row.hidden = !!(item.deleted_at || item.is_favorite === 0);
  if (badgeEl) {
    badgeEl.innerHTML = locked ? icon("lock") + esc(t("lock.locked")) : esc(t("lock.unlocked"));
  }
  if (btn) {
    btn.textContent = t(locked ? "lock.unlock" : "lock.lock");
    btn.title = t("lock.hint");
  }
  if (reasonEl) {
    const reason = String(item.classify_reason || "").trim();
    reasonEl.hidden = !reason;
    if (reason) reasonEl.textContent = t("ai.classifyReason", {reason});
  }
}
function parseJudgment(item) {
  if (item?.judgment && typeof item.judgment === "object") return item.judgment;
  const raw = String(item?.fact_check_md || "").trim();
  if (raw.startsWith("{")) {
    try {
      const obj = JSON.parse(raw);
      if (obj && typeof obj === "object" && (obj.verdict_level || obj.claims || obj.confidence_summary)) return obj;
    } catch { /* Non-JSON markdown renders gracefully below. */ }
  }
  return null;
}
function renderJudgmentCard(x) {
  if (!x) return "";
  const busyFC = state.itemBusy.has("fact-check:" + x.id);
  const j = parseJudgment(x);
  const hasMd = !!(x.fact_check_md && String(x.fact_check_md).trim());
  if (!j && !hasMd) return "";
  if (!j && hasMd) {
    return `<section class="pf-fc-card is-mixed" data-pf-fact-check>
      <div class="pf-fc-top">
        <div class="pf-fc-head-left">
          <span class="pf-verdict-badge is-mixed">${icon("shield")}<span>${esc(t("fc.done"))}</span></span>
        </div>
        <div class="pf-fc-actions">
          <button type="button" class="btn small" data-reader-action="fact-check" ${busyFC ? "disabled" : ""}>${esc(t(busyFC ? "fc.running" : "fc.recheck"))}</button>
        </div>
      </div>
      <details class="pf-fc-details">
        <summary>${esc(t("fc.expand"))}</summary>
        <div class="pf-fc-body">${renderSafeMarkdown(x.fact_check_md)}</div>
      </details>
    </section>`;
  }
  const lvl = ["high_trust", "mixed", "high_risk"].includes(j.verdict_level) ? j.verdict_level : "mixed";
  const label = j.verdict_label || t("fc." + lvl);
  const claims = Array.isArray(j.claims) ? j.claims : [];
  const flaws = Array.isArray(j.logic_flaws) ? j.logic_flaws : [];
  const takeaway = String(j.actionable_takeaway || "").trim();
  const errText = j.status === "failed" && j.error_text ? `<p class="pf-fc-error">${esc(displayPath(j.error_text))}</p>` : "";
  const claimsHtml = claims.length
    ? `<div><h4 class="pf-fc-subhead">${esc(t("fc.claims"))}</h4><div class="pf-fc-table-wrap"><table class="pf-fc-table"><thead><tr><th>${esc(t("fc.claim"))}</th><th>${esc(t("fc.claimType"))}</th><th>${esc(t("fc.rating"))}</th><th>${esc(t("fc.evidence"))}</th></tr></thead><tbody>${
      claims.map(c => `<tr><td>${esc(c.claim || "")}</td><td>${esc(c.claim_type || "")}</td><td>${esc(c.rating || "")}</td><td>${esc(c.how_judged || "")}</td></tr>`).join("")
    }</tbody></table></div></div>`
    : "";
  const flawsHtml = flaws.length
    ? `<div><h4 class="pf-fc-subhead">${esc(t("fc.flaws"))}</h4><ul class="pf-fc-flaws">${flaws.map(f => `<li>${esc(typeof f === "string" ? f : (f.flaw || f.detail || JSON.stringify(f)))}</li>`).join("")}</ul></div>`
    : "";
  const takeawayHtml = takeaway
    ? `<div class="pf-fc-takeaway"><strong>${esc(t("fc.takeaway"))}：</strong>${esc(takeaway)}</div>`
    : "";
  const metaParts = [j.model_used, dateText(j.checked_at || x.updated_at)].filter(Boolean);
  return `<section class="pf-fc-card is-${lvl}" data-pf-fact-check>
    <div class="pf-fc-top">
      <div class="pf-fc-head-left">
        <span class="pf-verdict-badge is-${lvl}">${icon("shield")}<span>${esc(label)}</span></span>
        ${j.confidence_summary ? `<p class="pf-fc-summary-text">${esc(j.confidence_summary)}</p>` : ""}
      </div>
      <div class="pf-fc-actions">
        <button type="button" class="btn small" data-reader-action="fact-check" ${busyFC ? "disabled" : ""}>${esc(t(busyFC ? "fc.running" : "fc.recheck"))}</button>
      </div>
    </div>
    ${errText}
    <details class="pf-fc-details">
      <summary>${esc(t("fc.expand"))}</summary>
      <div class="pf-fc-body">
        ${claimsHtml}${flawsHtml}${takeawayHtml}
        ${metaParts.length ? `<div class="pf-fc-meta">${esc(metaParts.join(" · "))}</div>` : ""}
      </div>
    </details>
  </section>`;
}
function renderRawCollapse(x, { open = false } = {}) {
  if (!x) return "";
  const missingTr = isVideoTranscriptMissing(x);
  const rawMatchesSummary = Boolean(x.raw_text && x.summary && x.raw_text.trim() === x.summary.trim());
  const hasRealTranscript = Boolean(x.has_transcript !== false && x.transcript_md && x.transcript_md.trim() && !missingTr);
  const hasBoth = Boolean(hasRealTranscript && x.raw_text && !rawMatchesSummary);
  const kind = hasRealTranscript
    ? (hasBoth && state.activeSourceKind === "raw_text" ? "raw_text" : "transcript")
    : (state.activeSourceKind === "transcript" && hasRealTranscript ? "transcript" : "raw_text");
  const rawOnly = kind === "raw_text"
    ? (x.raw_text || (hasRealTranscript ? x.transcript_md : "") || "")
    : (hasRealTranscript ? x.transcript_md : (x.raw_text || ""));
  const errBanner = x.transcript_error ? `<p class="transcript-warn">${esc(displayPath(x.transcript_error))}</p>` : "";
  // When a video lacks a real transcript and has no separate raw_text/error (only summary, already shown in the
  // top summary card), omit the redundant empty disclosure so opening it never reveals a blank box.
  if (missingTr && !rawOnly && !errBanner) return "";
  const switcher = hasBoth
    ? `<div class="source-switch"><button type="button" class="btn" data-source-kind="transcript" aria-pressed="${kind === "transcript"}">${t("transcript")}</button><button type="button" class="btn" data-source-kind="raw_text" aria-pressed="${kind === "raw_text"}">${t("original")}</button></div>`
    : "";
  const bodyHtml = rawOnly
    ? `<pre class="pf-raw-pre md-view" data-pf-raw-text>${esc(rawOnly)}</pre>`
    : `<p class="muted">${esc(t("rawEmptyNotice"))}</p>`;
  const collapseTitle = missingTr ? t("rawCollapseCaptionTitle") : t("rawCollapseTitle");
  return `<details class="pf-raw-collapse" data-pf-raw-collapse${open ? " open" : ""}>
    <summary>${esc(collapseTitle)}</summary>
    <div class="pf-raw-inner">${switcher}${errBanner}${bodyHtml}</div>
  </details>`;
}
const VIDEO_TRANSCRIPT_PLATFORMS = new Set(["douyin", "bilibili", "youtube"]);
function isVideoTranscriptMissing(x) {
  if (!x) return false;
  const sourceMeta = itemSourceMeta(x);
  if (sourceMeta.transcript_status === "caption_only") return true;
  const plat = platformKey(x.platform);
  const isVideo = VIDEO_TRANSCRIPT_PLATFORMS.has(plat) || (plat === "x" && (sourceMeta.has_video || Number(x.duration_sec || 0) > 0));
  if (!isVideo) return false;
  // Respect an explicit backend boolean `has_transcript === false` (e.g. corrupt archive or <80-char stub).
  if (typeof x.has_transcript === "boolean") return !x.has_transcript;
  const hasTranscript = Boolean(
    x.has_transcript ||
    (typeof x.transcript_md === "string" && x.transcript_md.trim())
  );
  return !hasTranscript;
}
function renderKeyframesCard(x) {
  const kfUrl = safeKeyframesUrl(x);
  if (!kfUrl) return "";
  const kfHref = withBasePath(kfUrl);
  const meta = itemSourceMeta(x);
  const frameCount = Number(x.keyframes_count || meta.keyframes_count || 0);
  const titleText = frameCount > 0 ? t("keyframes.titleCount", { n: frameCount }) : t("keyframes.title");
  return `<details class="pf-keyframes-card" data-pf-keyframes>
    <summary>${icon("film")}${esc(frameCount ? t("reader.frames", { n: frameCount }) : t("keyframes.title"))}</summary>
    <div class="pf-keyframes-body">
      <button type="button" class="pf-keyframes-trigger" data-lightbox-src="${esc(kfHref)}" data-lightbox-title="${esc(titleText)}" title="${esc(t("keyframes.openFull"))}">
        <img class="pf-keyframes-img" src="${esc(kfHref)}" loading="lazy" decoding="async" alt="${esc(titleText)}">
      </button>
      <div class="pf-keyframes-hint">
        <span>${esc(t("keyframes.hint"))}</span>
        <button type="button" class="btn small" data-lightbox-src="${esc(kfHref)}" data-lightbox-title="${esc(titleText)}">${esc(t("keyframes.openFull"))}</button>
      </div>
    </div>
  </details>`;
}
function openImageLightbox(src, title = "") {
  const canonical = stripBasePath(src);
  if (!isSafeKeyframeAssetUrl(canonical)) return;
  const dlg = $("image-lightbox");
  const img = $("lightbox-img");
  if (!dlg || !img) return;
  $("lightbox-title").textContent = title || t("keyframes.title");
  img.src = withBasePath(canonical);
  img.alt = title || t("keyframes.title");
  dlg.showModal();
}
function renderStructuredTab(x, { openRaw = false } = {}) {
  if (!x) return "";
  const sourceMeta = itemSourceMeta(x);
  const kfUrl = safeKeyframesUrl(x);
  const hasKeyframes = Boolean(kfUrl);
  const missingTr = isVideoTranscriptMissing(x);
  const missingWithoutVisual = missingTr && !hasKeyframes;
  const busyKeyId = x.id || x.radar?.video_key || "radar";
  const busyRT = state.itemBusy.has("retranscribe:" + busyKeyId);
  const captionBannerHtml = missingWithoutVisual
    ? `<div class="caption-only-banner" id="caption-only-banner" data-transcript-status="caption_only" role="status">
        <div class="caption-only-copy">
          <strong>${esc(t("captionOnly.title"))}</strong>
          <span>${esc(t("captionOnly.desc"))}</span>
        </div>
        <button type="button" class="btn small primary" id="retranscribe-btn" data-reader-action="retranscribe" ${busyRT ? "disabled" : ""}>${icon("sync")}<span>${esc(t(busyRT ? "captionOnly.running" : "captionOnly.action"))}</span></button>
      </div>`
    : (missingTr && hasKeyframes && !x.structured_md
      ? `<div class="caption-only-banner is-visual-ready" data-transcript-status="visual_only" role="status">
          <div class="caption-only-copy">
            <strong>${esc(t("keyframes.visualReadyTitle"))}</strong>
            <span>${esc(t("keyframes.visualReadyDesc"))}</span>
          </div>
        </div>`
      : "");
  const coverSrc = !demo
    ? (x.id && x.cover_url && coverOk(x.id)
      ? withBasePath(`/api/items/${x.id}/cover`)
      : (x.cover_proxy_url && coverOk("radar:" + (x.radar?.video_key || ""))
        ? withBasePath(x.cover_proxy_url)
        : ""))
    : "";
  const coverHtml = coverSrc
    ? `<div class="reader-cover-wrap"><img class="reader-cover" src="${esc(coverSrc)}" data-radar-cover-key="${esc(x.radar?.video_key || "")}" loading="lazy" decoding="async" alt=""></div>`
    : "";
  const summaryText = clipSummary(x);
  const summaryHtml = summaryText
    ? `<details class="pf-summary-card" data-pf-summary><summary>${esc(t("summaryLabel"))}</summary><p>${esc(summaryText)}</p></details>` : "";
  const judgment = parseJudgment(x);
  const judgmentHtml = judgment || x.fact_check_md
    ? `<details class="reader-judgment"><summary>${icon("shield")}${esc(judgment?.verdict_label || t("reader.judgment"))}</summary>${renderJudgmentCard(x)}</details>` : "";
  const busyS = state.itemBusy.has("structure:" + busyKeyId);
  const isVisualFused = sourceMeta.source_kind === "visual_keyframes"
    || sourceMeta.structure_source_kind === "visual_keyframes"
    || sourceMeta.transcript_status === "visual_keyframes";
  const structFlags = [
    sourceMeta.structure_stale ? `<span class="pf-struct-flag is-warn">${esc(t("struct.staleBadge"))}</span>` : "",
    isVisualFused ? `<span class="pf-struct-flag">${esc(t("struct.visualKeyframesBadge"))}</span>` : "",
    sourceMeta.structure_source_kind === "caption_only" ? `<span class="pf-struct-flag is-warn">${esc(t("struct.captionOnlyBadge"))}</span>` : "",
    sourceMeta.structure_partial_coverage ? `<span class="pf-struct-flag">${esc(t("struct.partialBadge"))}</span>` : "",
  ].filter(Boolean).join("");
  const structHtml = x.structured_md
    ? `<section class="pf-structured-section" data-pf-structured>
        ${structFlags ? `<div class="pf-structured-head-left">${structFlags}</div>` : ""}
        ${renderSafeMarkdown(x.structured_md)}
      </section>`
    : (missingWithoutVisual
      ? `<section class="pf-structured-section" data-pf-structured>
          <div class="teardown-empty is-missing-transcript">
            <h3>${esc(t("struct.emptyTitle"))}</h3>
            <p>${esc(t("struct.emptyMissingDesc"))}</p>
          </div>
        </section>`
      : `<section class="pf-structured-section" data-pf-structured>
          <div class="teardown-empty">
            <h3>${esc(t("struct.emptyTitle"))}</h3>
            <p>${esc(t("struct.emptyDesc"))}</p>
            <div class="teardown-empty-actions">
              <button type="button" class="btn primary" data-reader-action="structure-and-judgment" ${busyS ? "disabled" : ""}>${icon("sparkle")}<span>${esc(t(busyS ? "struct.running" : "struct.genBoth"))}</span></button>
            </div>
          </div>
        </section>`);
  const keyframesHtml = renderKeyframesCard(x);
  const inVideoPushHtml = isRadarOnlyItem(x) ? "" : renderItemPushActions(x);
  const extras = keyframesHtml + inVideoPushHtml + judgmentHtml + summaryHtml;
  return `<div class="pf-reader-flow">${captionBannerHtml}
    ${extras ? `<div class="reader-extras">${extras}</div>` : ""}
    ${structHtml}${renderRawCollapse(x, { open: openRaw })}
    ${coverHtml ? `<details class="pf-raw-collapse"><summary>${esc(t("reader.cover"))}</summary>${coverHtml}</details>` : ""}
  </div>`;
}
function renderStoryboardTab(x) {
  if (!x) return "";
  const busySB = state.itemBusy.has("storyboard:" + x.id);
  const vm = x.video_metrics && typeof x.video_metrics === "object" ? x.video_metrics : null;
  const metricChips = vm ? `<div class="pf-storyboard-metrics">${
    [
      vm.duration_sec ? `<span class="badge">${esc(t("sb.duration", { v: `${vm.duration_sec}s` }))}</span>` : "",
      vm.cut_count ? `<span class="badge">${esc(t("sb.cuts", { v: vm.cut_count }))}</span>` : "",
      vm.avg_shot_sec ? `<span class="badge">${esc(t("sb.avgShot", { v: `${vm.avg_shot_sec}s` }))}</span>` : "",
      vm.cuts_per_min ? `<span class="badge">${esc(t("sb.cutRate", { v: vm.cuts_per_min }))}</span>` : "",
    ].join("")
  }</div>` : "";
  const sbImg = (!demo && typeof x.storyboard_url === "string" && /^\/api\//.test(x.storyboard_url))
    ? `<img class="pf-storyboard-img" src="${esc(withBasePath(x.storyboard_url))}" loading="lazy" decoding="async" alt="">`
    : "";
  if (x.storyboard_md) {
    const metaText = [x.storyboard_model || "local", dateText(x.storyboard_at || x.updated_at) || "—"].join(" · ");
    const sbMdForRender = sbImg
      ? String(x.storyboard_md).replace(/^!\[[^\]]*\]\(archive\/covers\/sb-\d+\.(?:jpg|jpeg|png|webp|gif)\)[ \t]*\r?\n?/gim, "")
      : x.storyboard_md;
    return `<div class="teardown-banner">
      <span>${esc(metaText)}</span>
      <div class="pf-structured-actions">
        <button type="button" class="btn small" data-reader-action="edit-storyboard-prompt">${esc(t("sb.editPrompt"))}</button>
        <button type="button" class="btn small" data-reader-action="storyboard" ${busySB ? "disabled" : ""}>${icon("film")}<span>${esc(t(busySB ? "sb.running" : "sb.rerun"))}</span></button>
      </div>
    </div>${metricChips}${sbImg}${renderSafeMarkdown(sbMdForRender)}`;
  }
  return `${metricChips}${sbImg}<div class="teardown-empty">
    <h3>${esc(t("sb.emptyTitle"))}</h3>
    <p>${esc(t("sb.emptyDesc"))}</p>
    <div class="teardown-empty-actions">
      <button type="button" class="btn primary" data-reader-action="storyboard" ${busySB ? "disabled" : ""}>${icon("film")}<span>${esc(t(busySB ? "sb.running" : "sb.generate"))}</span></button>
      <button type="button" class="btn" data-reader-action="edit-storyboard-prompt">${icon("sparkle")}<span>${esc(t("sb.editPrompt"))}</span></button>
    </div>
  </div>`;
}
function renderCreator30dTab(x) {
  if (!x) return "";
  const author = String(x.author || "").trim();
  if (!author) {
    return `<div class="pf-works-empty">${esc(t("creatorHomeEmptyWorks"))}</div>`;
  }
  const cacheKey = creatorCacheKey(author, x.platform);
  const cached = state.creatorWorksCache.get(cacheKey);
  const pKey = platformKey(x.platform);
  const head = `<div class="pf-creator-inline-head">
    <div class="pf-creator-inline-copy">
      ${platformIcon(pKey, "plat-lg")}
      <div>
        <strong>${esc(author)}</strong>
        <small>${cached ? esc(t("creatorHomeWorks30", { n: cached.works_30d_count ?? cached.works_count ?? (cached.recent_works || []).length })) : esc(t("sync.busy"))}</small>
      </div>
    </div>
    <button type="button" class="btn small primary" data-reader-action="open-creator-home">${esc(t("creatorHomeEnter"))} →</button>
  </div>`;
  if (!cached) {
    return head + `<div class="pf-works-empty">${esc(t("sync.busy"))}</div>`;
  }
  const works = Array.isArray(cached.recent_works) ? cached.recent_works : [];
  if (!works.length) {
    return head + `<div class="pf-works-empty">${esc(t("creatorHomeEmptyWorks"))}</div>`;
  }
  return head + `<div class="pf-works-list" data-pf-creator-works>${works.map(w => renderWorkItem(w, x.id)).join("")}</div>`;
}
function syncReaderFavBtn() {
  const x = state.activeItem;
  const favBtn = $("reader-unfav-btn");
  if (!x || !favBtn) return;
  if (isRadarOnlyItem(x)) {
    favBtn.hidden = true;
    return;
  }
  favBtn.hidden = false;
  const removed = !!(x.deleted_at || x.is_favorite === 0);
  favBtn.classList.toggle("danger", !removed);
  favBtn.innerHTML = icon(removed ? "restore" : "bookmarkOff") + `<span>${esc(t(removed ? "refavorite" : "unfavorite"))}</span>`;
}
function syncReaderAIButtons() {
  const x = state.activeItem;
  const cBtn = $("reader-classify-btn");
  const tBtn = $("reader-teardown-btn");
  if (!x || !cBtn || !tBtn) return;
  const radarOnly = isRadarOnlyItem(x);
  const removed = isItemRemoved(x);
  cBtn.hidden = removed || radarOnly;
  const showTeardown = !removed && (hasCap("viral_teardown") || Boolean(x.radar));
  tBtn.hidden = !showTeardown;
  tBtn.classList.toggle("primary", !isVideoTranscriptMissing(x));
  const busyId = x.id || x.radar?.video_key || "radar";
  const busyC = state.itemBusy.has("classify:" + busyId);
  const busyT = state.itemBusy.has("teardown:" + busyId);
  cBtn.disabled = busyC;
  tBtn.disabled = busyT;
  const cSpan = cBtn.querySelector("span");
  if (cSpan) cSpan.textContent = t(busyC ? "ai.classifying" : "ai.classifyBtn");
  const tSpan = tBtn.querySelector("span");
  if (tSpan) tSpan.textContent = t(busyT ? "ai.teardownRunning" : (x.deconstruct_md ? "ai.teardownRerun" : "ai.teardownBtn"));
  syncReaderFavBtn();
}
function canShowTeardownTab(x) {
  if (!x) return false;
  return Boolean(
    hasCap("viral_teardown")
    || x.radar
    || (x.deconstruct_md && String(x.deconstruct_md).trim())
    || (Array.isArray(x.deconstructions) && x.deconstructions.length > 0)
  );
}
function renderReaderRadarChrome(item) {
  const bar = $("reader-radar-bar");
  const strip = $("reader-radar-strip");
  const cta = $("reader-radar-cta");
  const r = item?.radar || null;
  const radarOnly = isRadarOnlyItem(item);
  if (bar) {
    if (!r) {
      bar.hidden = true;
      bar.innerHTML = "";
    } else {
      const safeUrl = safeHref(item.url);
      const vk = r.video_key || "";
      const clipBusy = vk && state.radar.busyKeys.has(vk);
      const parts = [];
      if (radarOnly && vk) {
        parts.push(`<button type="button" class="btn small primary" id="reader-radar-clip-btn" data-reader-action="radar-clip" ${clipBusy ? "disabled" : ""}>📥 ${esc(t("radar.clip"))}</button>`);
      } else if (item.id) {
        parts.push(`<span class="reader-radar-saved-pill">✓ ${esc(t("radar.clipped"))}</span>`);
      }
      if (safeUrl) {
        parts.push(`<a class="btn small reader-radar-ext" href="${esc(safeUrl)}" target="_blank" rel="noopener noreferrer">↗ ${esc(t("radar.openSource"))}</a>`);
      }
      bar.innerHTML = parts.join("");
      bar.hidden = !parts.length;
    }
  }
  if (strip) {
    if (!r) {
      strip.hidden = true;
      strip.innerHTML = "";
    } else {
      const pills = [];
      const ratio = Number(r.score_ratio || 0);
      if (r.is_viral || ratio >= VIRAL_RATIO_THRESHOLD) {
        const badgeText = ratio >= 1.2 ? `${ratio.toFixed(1)}× ${t("radar.viralTag")}` : t("radar.viralTag");
        pills.push(`<span class="radar-viral-badge">🔥 ${esc(badgeText)}</span>`);
      }
      if (Number(r.weighted_score || 0) > 0) {
        pills.push(`<span class="radar-score-pill">${esc(t("radar.scoreLabel"))} ${esc(formatCompactCount(r.weighted_score))}</span>`);
      }
      if (Number(r.creator_median_score || 0) > 0) {
        pills.push(`<span class="radar-fans-tag">${esc(t("radar.medianLabel"))} ${esc(formatCompactCount(r.creator_median_score))}</span>`);
      }
      if (Number(r.current_fans || 0) > 0) {
        pills.push(`<span class="radar-fans-tag">${esc(formatRadarFans(r.current_fans))}</span>`);
      }
      if (r.published_at) {
        pills.push(`<span class="radar-fans-tag">${esc(dateText(r.published_at))}</span>`);
      }
      if (item.duration_sec > 0) {
        const m = Math.floor(item.duration_sec / 60);
        const s = String(item.duration_sec % 60).padStart(2, "0");
        pills.push(`<span class="radar-fans-tag">${m}:${s}</span>`);
      }
      if (r.content_type) {
        pills.push(`<span class="radar-body-tag">${esc(t("radar.typePrefix"))}：${esc(r.content_type)}</span>`);
      }
      if (r.hook_formula) {
        pills.push(`<span class="radar-body-tag">${esc(t("radar.hookPrefix"))}：${esc(r.hook_formula)}</span>`);
      }
      strip.innerHTML = pills.join("");
      strip.hidden = !pills.length;
    }
  }
  if (cta) {
    if (!isRadarBlockedItem(item)) {
      cta.hidden = true;
      cta.innerHTML = "";
    } else {
      const safeUrl = safeHref(item.url);
      const btns = [];
      if (safeUrl) {
        btns.push(`<a class="btn" href="${esc(safeUrl)}" target="_blank" rel="noopener noreferrer">↗ ${esc(t("radar.openSource"))}</a>`);
      }
      cta.innerHTML = `
        <div class="reader-radar-cta-card">
          <h3>${esc(t("radar.ctaTitle"))}</h3>
          <p>${esc(t("radar.ctaDesc"))}</p>
          <div class="reader-radar-cta-actions">${btns.join("")}</div>
          <p class="reader-radar-cta-hint">${esc(t("radar.ctaClipHint"))}</p>
        </div>
      `;
      cta.hidden = false;
    }
  }
}
// Re-render the reader tab after a background AI task, but only when the user is still on that
// tab (never yank them away) and keep scroll position + expanded <details> where they were.
function refreshReaderTab(targetOrId, tab) {
  const modal = $("detail-modal");
  const curKey = activeReaderTargetKey(state.activeItem);
  const wantKey = typeof targetOrId === "object" && targetOrId !== null
    ? activeReaderTargetKey(targetOrId)
    : (typeof targetOrId === "string" && targetOrId.includes(":") ? targetOrId : `item:${targetOrId}`);
  if (!curKey || curKey !== wantKey || !modal.open || modal.dataset.tab !== tab) return;
  const body = $("modal-body");
  const top = body.scrollTop;
  // Restore disclosures by identity even when probing adds or removes a section.
  const disclosureKey = d => d.id || [d.closest("[data-push-card-id]")?.dataset.pushCardId, d.className, d.querySelector("summary")?.textContent].join("|");
  const opened = new Set([...body.querySelectorAll("details[open]")].map(disclosureKey));
  setTab(tab);
  const after = [...body.querySelectorAll("details")];
  after.forEach(d => { if (opened.has(disclosureKey(d))) d.open = true; });
  body.scrollTop = top;
}
function setTab(tab) {
  const x = state.activeItem;
  if (!x) return;
  const root = $("detail-modal");
  const openRawRequested = tab === "raw";
  if (openRawRequested) tab = "structured";
  if (tab === "storyboard" && (!hasCap("storyboard") || isRadarOnlyItem(x))) tab = "structured";
  if (tab === "teardown" && !canShowTeardownTab(x)) tab = "structured";
  if (tab === "skill" && (!hasCap("skill_distiller") || isRadarOnlyItem(x))) tab = "structured";
  if (tab === "note") return selectReaderPane("note");
  root.dataset.tab = tab;
  for (const btn of root.querySelectorAll("button[data-tab]")) btn.setAttribute("aria-pressed", btn.dataset.tab === tab);
  const body = document.querySelector("#modal-body > #reader-content") || $("modal-body");
  if (tab === "structured") {
    const autoOpenRaw = openRawRequested || state.activeMatchField === "transcript" || state.activeMatchField === "raw_text";
    body.innerHTML = renderStructuredTab(x, { openRaw: autoOpenRaw });
    if (state.activeSearch && (x.transcript_md || x.raw_text || x.structured_md)) {
      highlightBodyMatch(body, state.activeSearch, state.activeQuote);
    }
  } else if (tab === "storyboard") {
    body.innerHTML = renderStoryboardTab(x);
  } else if (tab === "teardown") {
    const busyId = x.id || x.radar?.video_key || "radar";
    const busyT = state.itemBusy.has("teardown:" + busyId);
    const extraDecons = Array.isArray(x.deconstructions) ? x.deconstructions.filter(dc => dc && (dc.viral_breakdown_md || dc.structured_md || dc.hook_formula)) : [];
    const extraDeconsHtml = extraDecons.length
      ? `<details class="pf-raw-collapse" data-pf-radar-decons${!x.deconstruct_md ? " open" : ""}>
          <summary>${esc(t("radar.tabDecons"))} (${extraDecons.length})</summary>
          <div class="pf-raw-inner">${extraDecons.map(dc => {
            const md = [dc.viral_breakdown_md, dc.structured_md].filter(Boolean).join("\n\n---\n\n");
            return `<section class="radar-decon-inline">
              <h4>${esc(dc.title || dc.decon_id || "")}</h4>
              ${dc.hook_formula ? `<div class="radar-decon-hook">${esc(dc.hook_formula)}</div>` : ""}
              <div>${md ? renderSafeMarkdown(md) : ""}</div>
            </section>`;
          }).join("")}</div>
        </details>`
      : "";
    if (x.deconstruct_md) {
      const metaText = t("ai.teardownMeta", {
        model: x.teardown_model || x.analysis_model || (x.radar ? "radar" : "local"),
        time: dateText(x.teardown_at || x.updated_at) || "—",
      });
      body.innerHTML = `<div class="teardown-banner">
        <span>${esc(metaText)}</span>
        <button type="button" class="btn small" data-reader-action="teardown" ${busyT ? "disabled" : ""}>${icon("flame")}<span>${esc(t(busyT ? "ai.teardownRunning" : "ai.teardownRerun"))}</span></button>
      </div>${renderSafeMarkdown(x.deconstruct_md)}${extraDeconsHtml}`;
    } else if (extraDeconsHtml) {
      body.innerHTML = `<div class="teardown-banner">
        <span>${esc(t("radar.tabDecons"))} (${extraDecons.length})</span>
        <button type="button" class="btn small" data-reader-action="teardown" ${busyT ? "disabled" : ""}>${icon("flame")}<span>${esc(t(busyT ? "ai.teardownRunning" : "ai.teardownBtn"))}</span></button>
      </div>${extraDeconsHtml}`;
    } else {
      body.innerHTML = `<div class="teardown-empty">
        <h3>${esc(t("ai.teardownEmptyTitle"))}</h3>
        <p>${esc(t("ai.teardownEmptyDesc"))}</p>
        <div class="teardown-empty-actions">
          <button type="button" class="btn primary" data-reader-action="teardown" ${busyT ? "disabled" : ""}>${icon("flame")}<span>${esc(t(busyT ? "ai.teardownRunning" : "ai.teardownBtn"))}</span></button>
          ${!isRadarOnlyItem(x) ? `<button type="button" class="btn" data-reader-action="edit-prompt">${icon("sparkle")}<span>${esc(t("ai.editPrompts"))}</span></button>` : ""}
        </div>
      </div>`;
    }
  } else if (tab === "creator30d") {
    body.innerHTML = renderCreator30dTab(x);
    if (x.author && !state.creatorWorksCache.has(creatorCacheKey(x.author, x.platform))) {
      fetchCreatorWorks(x.author, x.platform).then(() => {
        if (state.activeItem?.id === x.id && $("detail-modal").dataset.tab === "creator30d") {
          body.innerHTML = renderCreator30dTab(state.activeItem);
        }
      }).catch(() => {});
    }
  } else {
    body.innerHTML = x.skill?.markdown
      ? `<button id="copy-skill" class="btn">${t("copySkill")}</button><pre>${esc(x.skill.markdown)}</pre>`
      : `<p>${t("noSkill")}</p>`;
  }
  if ($("detail-modal").open) scrollMatchIntoView($("modal-body"));
}
function syncReadBtn(overrideRead = undefined) {
  const isRead = overrideRead !== undefined ? !!overrideRead : !!state.activeItem?.is_read;
  $("modal-read-btn").textContent = t(isRead ? "unreadBtn" : "read");
}
let openModalVersion = 0;
async function openReaderWithItem(item, tab = "structured", matchInfo = null, opts = null, version = null) {
  if (!item) return;
  const activeVersion = version ?? ++openModalVersion;
  const radarOnly = isRadarOnlyItem(item);
  let carriedModified = false;
  if ($("detail-modal").open) {
    if (state.draft) {
      try { await flush(); } catch (err) { error(err); return; }
      if (activeVersion !== openModalVersion) return;
      carriedModified = !!state.draft?.modified;
      state.draft = null;
    }
    if (!opts?.keepOpen) $("detail-modal").close();
  }
  state.activeItem = item;
  state.draft = item.id
    ? { kind: "item", id: item.id, key: `item:${item.id}`, changes: {}, modified: carriedModified }
    : (item.radar?.video_key
      ? { kind: "radar", id: null, videoKey: item.radar.video_key, key: `radar:${item.radar.video_key}`, changes: {}, modified: carriedModified }
      : null);
  state.activeQuote = matchInfo?.quote || "";
  state.activeMatchField = matchInfo?.field || "";
  state.activeSearch = $("search-input").value.trim();
  state.activeSourceKind = (state.activeMatchField === "raw_text" && item.raw_text)
    ? "raw_text"
    : (item.transcript_md ? "transcript" : "raw_text");
  const quoteBar = $("quote-bar");
  if (state.activeQuote) {
    $("quote-bar-label").textContent = t("matchFrom." + (state.activeMatchField || "raw_text"));
    $("quote-bar-text").innerHTML = highlightMatch(state.activeQuote, state.activeSearch);
    quoteBar.hidden = false;
  } else {
    quoteBar.hidden = true;
  }
  $("modal-title").textContent = item.title || "";
  const pKey = platformKey(item.platform);
  const author = String(item.author || "").trim();
  const authorHtml = author
    ? `<button type="button" id="modal-author-btn" class="pf-reader-author-btn" data-reader-author="${esc(author)}">${esc(author)}</button>`
    : `<span>${esc(byline(item) || sourceLabel(pKey))}</span>`;
  $("modal-meta").innerHTML = platformIcon(pKey, "plat-sm") + authorHtml;
  const teardownTab = document.querySelector('#modal-tabs [data-tab="teardown"]');
  if (teardownTab) teardownTab.hidden = !canShowTeardownTab(item);
  const storyboardTab = document.querySelector('#modal-tabs [data-tab="storyboard"]');
  if (storyboardTab) storyboardTab.hidden = radarOnly || !hasCap("storyboard") ||
    !(item.storyboard_md || item.storyboard_url || item.video_metrics || item.duration_sec || VIDEO_TRANSCRIPT_PLATFORMS.has(pKey) || itemSourceMeta(item).has_video || safeKeyframesUrl(item));
  const creatorTab = document.querySelector('#modal-tabs [data-tab="creator30d"]');
  if (creatorTab) creatorTab.hidden = radarOnly || !author;
  const metricsEl = $("modal-metrics");
  if (metricsEl) {
    metricsEl.innerHTML = renderMetrics(item, { showViews: Boolean(item.radar), showRatio: Boolean(item.radar) });
    metricsEl.hidden = !metricsEl.innerHTML;
  }
  const folderBtn = $("reader-folder");
  if (folderBtn) folderBtn.hidden = radarOnly;
  $("personal-note").value = item.personal_note || "";
  syncNoteCount();
  syncReaderSource(item);
  renderReaderRadarChrome(item);
  for (const d of $("detail-modal").querySelectorAll("#note-panel details")) d.open = false;
  if ($("note-panel")) $("note-panel").scrollTop = 0;
  toggleReaderMenu(false);
  $("tags").value = (item.tags || []).join(", ");
  $("note-status").textContent = t(demo ? "inMemory" : "saved");
  syncReaderRemovedUI(item);
  if (!radarOnly) {
    folderOptions($("modal-folder-select"), item);
    syncReaderFolder();
    populatePatternSelect($("modal-pattern-select"), item.pattern);
  }
  syncReaderAIButtons();
  syncReadBtn();
  setTab(tab === "note" ? "structured" : tab);
  const defaultPane = opts?.pane || (tab === "note" ? "note" : opts?.chatSessionId ? "chat" : "read");
  selectReaderPane(defaultPane);
  if (!$("detail-modal").open) show("detail-modal");
  if (opts?.focusPush && !radarOnly) {
    const pushSection = $("reader-push-actions");
    if (pushSection) {
      pushSection.open = true;
      pushSection.scrollIntoView({ block: "start", behavior: "smooth" });
    }
  } else {
    scrollMatchIntoView($("modal-body"));
  }
  if (item.id || item.radar?.video_key) {
    loadItemChats(item, opts?.chatSessionId ? Number(opts.chatSessionId) : 0).catch(() => {});
  } else {
    resetNoteChatState(0, "");
  }
}
async function openItemModal(id, tab = "structured", matchInfo = null, opts = null) {
  const version = ++openModalVersion;
  const item = (await api("/api/items/" + id))?.item;
  if (!item || version !== openModalVersion) return;
  await openReaderWithItem(item, tab, matchInfo, opts, version);
  reportAppAction("iclip_item_open", activeModule(state.view), {
    target_id: `item:${item.id}`,
    meta: {
      platform: platformKey(item.platform),
      kind: String(item.content_route || "standard"),
      subview: String(tab || "structured"),
    },
  });
}
async function toggleFavorite(x) {
  const isRemoved = !!(x.deleted_at || x.is_favorite === 0);
  const op = isRemoved ? "favorite" : "unfavorite";
  const res = await write(`/api/items/${x.id}/${op}`, {});
  state.creatorWorksCache.clear();
  if (state.activeItem?.id === x.id) {
    if (!isRemoved) {
      if (state.draft) state.draft.modified = true;
      await closeReader();
    } else {
      if (res?.item) Object.assign(state.activeItem, res.item);
      else { state.activeItem.deleted_at = null; state.activeItem.is_favorite = 1; }
      // Same sync path as opening the reader: #remove icon/label, locks, host row, AI buttons.
      syncReaderRemovedUI(state.activeItem);
      syncReaderSource(state.activeItem);
      folderOptions($("modal-folder-select"), state.activeItem);
      syncReaderFolder();
      syncReaderAIButtons();
      await refresh();
    }
  } else {
    await refresh();
  }
  showToast(t(isRemoved ? "favorited" : "unfavorited"));
}
async function runItemRetranscribe(itemId, radarVideoKey = "") {
  const isRadar = !itemId && Boolean(radarVideoKey);
  const targetKey = isRadar ? `radar:${radarVideoKey}` : `item:${itemId}`;
  const busyId = isRadar ? radarVideoKey : itemId;
  const key = "retranscribe:" + busyId;
  if (state.itemBusy.has(key)) return;
  state.itemBusy.add(key);
  refreshReaderTab(targetKey, "structured");
  try {
    const endpoint = isRadar
      ? `/api/radar/videos/${encodeURIComponent(radarVideoKey)}/retranscribe`
      : `/api/items/${itemId}/retranscribe`;
    const res = await write(endpoint, { restructure: true });
    if (activeReaderTargetKey(state.activeItem) === targetKey && (res.reader_item || res.item)) {
      Object.assign(state.activeItem, res.reader_item || res.item);
    }
    const status = res.transcript_status || itemSourceMeta(res.reader_item || res.item).transcript_status;
    if (status === "full" || res.retranscribed) {
      state.activeSourceKind = "transcript";
      syncReaderAIButtons();
      if (res.restructured) {
        showToast(t("captionOnly.doneRestructured"));
      } else if (res.structure_error) {
        showToast(t("captionOnly.doneStructureFailed"));
      } else if (res.stale_structured) {
        showToast(t("captionOnly.doneStale"));
      } else {
        showToast(t("captionOnly.done"));
      }
    } else {
      showToast(t("captionOnly.stillCaption"));
    }
    await refresh();
  } catch (err) {
    error(err);
  } finally {
    state.itemBusy.delete(key);
    refreshReaderTab(targetKey, "structured");
  }
}
async function runItemStructure(itemId, { includeJudgment = false, force = true, allowCaptionOnly = false, autoTranscribe = undefined, radarVideoKey = "" } = {}) {
  const isRadar = !itemId && Boolean(radarVideoKey);
  const targetKey = isRadar ? `radar:${radarVideoKey}` : `item:${itemId}`;
  const busyId = isRadar ? radarVideoKey : itemId;
  const key = "structure:" + busyId;
  if (state.itemBusy.has(key)) return;
  state.itemBusy.add(key);
  if (includeJudgment && !isRadar) state.itemBusy.add("fact-check:" + busyId);
  refreshReaderTab(targetKey, "structured");
  try {
    const endpoint = isRadar
      ? `/api/radar/videos/${encodeURIComponent(radarVideoKey)}/structure`
      : `/api/items/${itemId}/structure`;
    const res = await write(endpoint, {
      force,
      include_judgment: includeJudgment && !isRadar,
      allow_caption_only: allowCaptionOnly,
      auto_transcribe: autoTranscribe !== undefined ? autoTranscribe : !allowCaptionOnly,
    });
    if (activeReaderTargetKey(state.activeItem) === targetKey) {
      if (res.reader_item || res.item) Object.assign(state.activeItem, res.reader_item || res.item);
      if (res.auto_transcribed) state.activeSourceKind = "transcript";
      if (!res.blocked) {
        if (res.structured_md) state.activeItem.structured_md = res.structured_md;
        if (res.judgment) state.activeItem.judgment = res.judgment;
        if (res.fact_check_md) state.activeItem.fact_check_md = res.fact_check_md;
        if (state.draft) state.draft.modified = true;
      }
      syncReaderAIButtons();
    }
    if (res.blocked) {
      showToast(t("struct.blockedToast"));
    } else {
      showToast(res.judgment_error ? `${t("struct.done")} (${res.judgment_error})` : t("struct.done"));
    }
    await refresh();
  } catch (err) {
    error(err);
  } finally {
    state.itemBusy.delete(key);
    if (includeJudgment && !isRadar) state.itemBusy.delete("fact-check:" + busyId);
    refreshReaderTab(targetKey, "structured");
  }
}
async function runItemFactCheck(itemId, { force = true } = {}) {
  const key = "fact-check:" + itemId;
  if (state.itemBusy.has(key)) return;
  state.itemBusy.add(key);
  refreshReaderTab(itemId, "structured");
  try {
    const res = await write(`/api/items/${itemId}/fact-check`, { force });
    if (state.activeItem?.id === itemId) {
      if (res.item) Object.assign(state.activeItem, res.item);
      if (res.judgment) state.activeItem.judgment = res.judgment;
      if (res.fact_check_md) state.activeItem.fact_check_md = res.fact_check_md;
      if (state.draft) state.draft.modified = true;
    }
    showToast(t("fc.done"));
    await refresh();
  } catch (err) {
    error(err);
  } finally {
    state.itemBusy.delete(key);
    refreshReaderTab(itemId, "structured");
  }
}
async function runItemStoryboard(itemId, { force = true } = {}) {
  const key = "storyboard:" + itemId;
  if (state.itemBusy.has(key)) return;
  state.itemBusy.add(key);
  refreshReaderTab(itemId, "storyboard");
  try {
    const res = await write(`/api/items/${itemId}/storyboard`, { force });
    if (state.activeItem?.id === itemId) {
      if (res.item) Object.assign(state.activeItem, res.item);
      if (res.storyboard_md) state.activeItem.storyboard_md = res.storyboard_md;
      state.activeItem.has_storyboard = true;
      if (state.draft) state.draft.modified = true;
    }
    showToast(t("sb.done"));
    await refresh();
  } catch (err) {
    error(err);
  } finally {
    state.itemBusy.delete(key);
    refreshReaderTab(itemId, "storyboard");
  }
}
async function toggleTrash(x) {
  const wasRemoved = !!x.deleted_at;
  await patch(x.id,{deleted:!wasRemoved});
  state.creatorWorksCache.clear();
  if (state.activeItem?.id === x.id) {
    if (state.draft) state.draft.modified = true;
    await closeReader();
  } else await refresh();
  showToast(t(wasRemoved ? "restored" : "removed"));
}

async function runItemClassify(itemId, { force = false } = {}) {
  const key = "classify:" + itemId;
  if (state.itemBusy.has(key)) return;
  state.itemBusy.add(key);
  syncReaderAIButtons();
  if (!$("detail-modal").open) loadItems().catch(() => {});
  try {
    const res = await write(`/api/items/${itemId}/classify`, { force });
    if (res.skipped && res.reason === "folder_locked") {
      showToast(t("ai.classifySkipped"), 4500);
    } else {
      showToast(t("ai.classifyDone", { folder: res.folder_name || res.item?.folder_name || t("unfiled") }));
    }
    if (state.activeItem?.id === itemId && res.item) {
      Object.assign(state.activeItem, res.item);
      if (state.draft) state.draft.modified = true;
      folderOptions($("modal-folder-select"), state.activeItem);
      syncReaderFolder();
      syncFolderLockUI(state.activeItem);
    }
    await refresh();
  } catch (err) {
    error(err);
  } finally {
    state.itemBusy.delete(key);
    syncReaderAIButtons();
    if (!$("detail-modal").open) loadItems().catch(() => {});
  }
}

async function runItemTeardown(itemId, { force = true, radarVideoKey = "" } = {}) {
  const isRadar = !itemId && Boolean(radarVideoKey);
  const targetKey = isRadar ? `radar:${radarVideoKey}` : `item:${itemId}`;
  const busyId = isRadar ? radarVideoKey : itemId;
  const key = "teardown:" + busyId;
  if (state.itemBusy.has(key)) return;
  state.itemBusy.add(key);
  syncReaderAIButtons();
  refreshReaderTab(targetKey, "teardown");
  if (!$("detail-modal").open) loadItems().catch(() => {});
  try {
    const endpoint = isRadar
      ? `/api/radar/videos/${encodeURIComponent(radarVideoKey)}/teardown`
      : `/api/items/${itemId}/teardown`;
    const res = await write(endpoint, { force });
    showToast(t("ai.teardownDone"));
    if (activeReaderTargetKey(state.activeItem) === targetKey) {
      if (res.reader_item || res.item) Object.assign(state.activeItem, res.reader_item || res.item);
      if (res.deconstruct_md) state.activeItem.deconstruct_md = res.deconstruct_md;
      state.activeItem.has_teardown = true;
      if (state.draft) state.draft.modified = true;
    }
    await refresh();
  } catch (err) {
    error(err);
  } finally {
    state.itemBusy.delete(key);
    syncReaderAIButtons();
    refreshReaderTab(targetKey, "teardown");
    if (!$("detail-modal").open) loadItems().catch(() => {});
  }
}

async function runBatchAI(kind) {
  const ids = [...state.selectedIds];
  if (!ids.length || state.batchBusy) return;
  state.batchBusy = true;
  if ($("batch-status")) $("batch-status").textContent = t("batch.running", { n: ids.length });
  updateBatchBar();
  try {
    if (kind === "classify") {
      const res = await write("/api/items/batch/classify", { item_ids: ids });
      showToast(t("batch.classifyDone", { c: res.classified || 0, l: res.skipped_locked || 0, f: res.failed || 0 }), 5000);
    } else {
      const res = await write("/api/items/batch/teardown", { item_ids: ids, skip_done: false });
      showToast(t("batch.teardownDone", { s: res.succeeded || 0, k: res.skipped || 0, f: res.failed || 0 }), 5000);
    }
    state.selectedIds.clear();
    await refresh();
  } catch (err) {
    error(err);
  } finally {
    state.batchBusy = false;
    if ($("batch-status")) $("batch-status").textContent = "";
    updateBatchBar();
  }
}

async function runBatchMutation(actionName, extra = {}) {
  const ids = [...state.selectedIds];
  if (!ids.length || state.batchBusy) return;
  state.batchBusy = true;
  updateBatchBar();
  try {
    const res = await write("/api/items/batch", { action: actionName, item_ids: ids, ...extra });
    const updated = Number(res.updated ?? 0);
    const failed = Number(res.failed ?? 0);
    showToast(failed > 0 || updated < ids.length
      ? t("batch.partial", { n: updated, f: failed || Math.max(0, ids.length - updated) })
      : t("batch.updated", { n: updated }), failed > 0 ? 5000 : 3000);
    state.selectedIds.clear();
    await refresh();
  } catch (err) {
    error(err);
  } finally {
    state.batchBusy = false;
    updateBatchBar();
  }
}

function syncNoteCount() {
  const el = $("note-count");
  if (!el) return;
  const n = Array.from($("personal-note").value.trim()).length;
  el.textContent = n ? t("reader.count", { n }) : "";
}
function syncReaderFolder() {
  const el = $("reader-folder");
  if (!el) return;
  el.textContent = $("modal-folder-select").selectedOptions[0]?.textContent || t("unfiled");
  el.title = el.textContent;
}
function readerLink(item) {
  return safeHref(itemSourceMeta(item).source_link) || safeHref(item.url);
}
function syncReaderSource(item) {
  const open = $("reader-open");
  if (!open) return;
  const href = readerLink(item);
  open.hidden = !href;
  if (href) open.href = href;
  else open.removeAttribute("href");
  $("copy-url").disabled = !href;
  $("source-link").value = itemSourceMeta(item).source_link || validSourceLink(item.url);
  $("source-link").placeholder = item.url || "https://";
  $("source-form").hidden = isItemRemoved(item);
  const sourceInfo = [
    sourceLabel(platformKey(item.platform)), dateText(item.created_at),
    item.duration_sec ? Math.floor(item.duration_sec / 60) + ":" + String(item.duration_sec % 60).padStart(2, "0") : "",
    item.structure_model, dateText(item.structure_at)
  ].filter(Boolean).join(" · ");
  $("reader-source-info").innerHTML = esc(sourceInfo) + renderMetrics(item, { showViews: true, showRatio: true });
}
// Pane changes never rebuild the article, chat history or either draft.
function selectReaderPane(pane) {
  const root = $("detail-modal");
  const mobile = matchMedia("(max-width: 760px)").matches;
  const blockedRadar = isRadarBlockedItem(state.activeItem);
  const selected = !mobile && pane === "read" ? "chat" : pane;
  root.dataset.pane = selected;
  root.dataset.radarOnly = blockedRadar ? "1" : "0";
  for (const btn of root.querySelectorAll("button[data-pane]")) {
    btn.setAttribute("aria-pressed", String(btn.dataset.pane === selected));
  }
  if ($("reader-radar-cta")) $("reader-radar-cta").hidden = !blockedRadar;
  if ($("note-panel")) $("note-panel").hidden = blockedRadar || selected !== "note";
  if ($("note-chat-panel")) $("note-chat-panel").hidden = blockedRadar || selected !== "chat";
}
function toggleReaderMenu(open) {
  const menu = $("reader-menu");
  const x = state.activeItem;
  if (!menu) return;
  menu.hidden = !open;
  $("reader-more").setAttribute("aria-expanded", String(open));
  if (!open || !x) return;
  const actions = [];
  const busyId = x.id || x.radar?.video_key || "radar";
  const add = (key, label, busy = key) => {
    actions.push(`<button data-reader-action="${key}" ${state.itemBusy.has(busy + ":" + busyId) ? "disabled" : ""}>${esc(t(label))}</button>`);
  };
  if (isRadarOnlyItem(x)) {
    if (x.radar?.video_key) {
      add("radar-clip", "radar.clip", "radar-clip");
      add("retranscribe", "captionOnly.action");
      add("structure", x.structured_md ? "reader.regenerate" : "struct.genOnly");
      add("teardown", x.deconstruct_md ? "ai.teardownRerun" : "ai.teardownBtn");
    }
  } else if (!isItemRemoved(x)) {
    add("structure", x.structured_md ? "reader.regenerate" : "struct.genOnly");
    add("edit-structure-prompt", "struct.editPrompt");
    if (isVideoTranscriptMissing(x)) add("structure-caption-only", "struct.captionOnlyAction", "structure");
    if (VIDEO_TRANSCRIPT_PLATFORMS.has(platformKey(x.platform)) || x.duration_sec || isVideoTranscriptMissing(x)) {
      add("retranscribe", "captionOnly.action");
    }
    add("fact-check", x.fact_check_md || parseJudgment(x) ? "fc.recheck" : "fc.generate");
    add("probe-actions", "push.inVideoProbe");
  }
  $("reader-processing").innerHTML = actions.join("");
  menu.scrollTop = 0;
}
function setupReader() {
  on("modal-close-btn","click",closeReader);
  on("reader-expand-btn","click",() => applyReaderExpand(!state.readerExpanded));
  on("reader-zoom-out","click",() => applyReaderZoom(state.readerZoom - READER_ZOOM_STEP));
  on("reader-zoom-in","click",() => applyReaderZoom(state.readerZoom + READER_ZOOM_STEP));
  on("reader-zoom-reset","click",() => applyReaderZoom(100));
  const root = $("detail-modal");
  const menu = $("reader-menu");
  // Chromium can emit a non-cancelable dialog cancel event. Consume Escape first
  // so dismissing the disclosure never closes the reader or discards a draft.
  root.addEventListener("keydown", e => {
    if (e.key !== "Escape" || e.isComposing || menu.hidden) return;
    e.preventDefault();
    toggleReaderMenu(false);
    $("reader-more").focus();
  });
  root.oncancel = event => {
    event.preventDefault();
    if (menu && !menu.hidden) {
      toggleReaderMenu(false);
      $("reader-more").focus();
    } else closeReader().catch(error);
  };
  on("reader-more", "click", () => toggleReaderMenu(menu.hidden));
  for (const event of ["pointerdown", "focusin"]) {
    on("detail-modal", event, e => {
      if (!menu.hidden && !e.target.closest("#reader-menu, #reader-more")) toggleReaderMenu(false);
    });
  }
  on("reader-panes", "click", e => {
    const btn = e.target.closest("button[data-pane]");
    if (btn) selectReaderPane(btn.dataset.pane);
  });
  $("source-form")?.addEventListener("submit", async e => {
    e.preventDefault();
    const x = state.activeItem;
    const input = $("source-link");
    const link = input.value.trim();
    if (!x || isItemRemoved(x)) return;
    if (link && !validSourceLink(link)) return showToast(t("reader.badLink"));
    try {
      const res = await patch(x.id, { source_link: link === validSourceLink(x.url) ? "" : link });
      if (state.activeItem !== x) return;
      x.source_meta = res.item.source_meta;
      syncReaderSource(x);
      showToast(t(demo ? "inMemory" : "saved"));
    } catch (err) { error(err); }
  });
  on("reader-classify-btn","click",() => {
    if (state.activeItem) return runItemClassify(state.activeItem.id);
  });
  on("reader-teardown-btn","click",async () => {
    if (!state.activeItem) return;
    if (canRadarDirectInteract(state.activeItem)) {
      return runItemTeardown(null, { radarVideoKey: state.activeItem.radar.video_key });
    }
    if (isRadarOnlyItem(state.activeItem)) {
      const upgraded = await ensureActiveRadarItemClipped();
      if (upgraded?.id) return runItemTeardown(upgraded.id);
      return;
    }
    return runItemTeardown(state.activeItem.id);
  });
  on("reader-unfav-btn","click",async () => {
    if (!state.activeItem || isRadarOnlyItem(state.activeItem)) return;
    await flush();
    return toggleFavorite(state.activeItem);
  });
  on("modal-meta","click",async e => {
    const authorBtn = e.target.closest?.("[data-reader-author]");
    if (authorBtn && state.activeItem) {
      if (isRadarOnlyItem(state.activeItem) && state.activeItem.radar?.creator_key) {
        const ck = state.activeItem.radar.creator_key;
        const cname = authorBtn.dataset.readerAuthor || ck;
        await closeReader();
        state.view = "radar";
        state.radar.mode = "videos";
        state.radar.creatorKey = ck;
        state.radar.creatorLabel = cname;
        state.radar.creatorProfile = null;
        state.radar.creatorBioExpanded = false;
        state.radar.videosOffset = 0;
        renderSide();
        return loadRadarView();
      }
      return openCreatorHome(authorBtn.dataset.readerAuthor, state.activeItem.platform);
    }
  });
  on("folder-lock-toggle","click",async () => {
    const x = state.activeItem;
    if (!x) return;
    const nextLocked = !x.folder_locked;
    dirty("folder_locked", nextLocked);
    x.folder_locked = nextLocked;
    syncFolderLockUI(x);
    await flush();
  });
  on("detail-modal","click",e => {
    const target = e.target;
    if (menu?.contains(target) && target.closest("a,button") && !target.closest(".reader-zoom-controls")) {
      toggleReaderMenu(false);
      if (menu.contains(document.activeElement)) $("reader-more").focus();
    }
    const archive = target.closest?.("[data-archive]")?.dataset.archive;
    if (archive) {
      selectReaderPane("note");
      const section = $(archive);
      section.open = true;
      section.querySelector("summary").focus();
      section.scrollIntoView({ block: "nearest" });
      return;
    }
    const tab = target.closest?.("button[data-tab]")?.dataset.tab;
    if (tab && state.activeItem) {
      if (matchMedia("(max-width: 760px)").matches) selectReaderPane("read");
      return setTab(tab);
    }
    const rAct = target.closest?.("[data-reader-action]")?.dataset?.readerAction;
    if (rAct === "radar-clip" && state.activeItem) {
      ensureActiveRadarItemClipped({ announce: true }).catch(error);
      return;
    }
    if (!target.closest?.("#modal-body, #reader-processing, #reader-radar-cta, #reader-radar-bar")) return;
    const lbTrigger = e.target.closest?.("[data-lightbox-src]");
    if (lbTrigger) {
      openImageLightbox(lbTrigger.dataset.lightboxSrc, lbTrigger.dataset.lightboxTitle || "");
      return;
    }
    if (e.target.id === "copy-skill" && state.activeItem?.skill?.markdown) return copyText("SKILL.md",state.activeItem.skill.markdown);
    const workBtn = e.target.closest?.("[data-open-work-id]");
    if (workBtn) {
      const targetId = Number(workBtn.dataset.openWorkId);
      if (targetId && targetId !== state.activeItem?.id) {
        return flush().then(() => openItemModal(targetId, "structured"));
      }
      return;
    }
    const runDirectOrClip = (fnItem, fnRadar) => {
      if (!state.activeItem) return;
      if (canRadarDirectInteract(state.activeItem)) {
        return fnRadar(state.activeItem.radar.video_key);
      }
      if (isRadarOnlyItem(state.activeItem)) {
        return ensureActiveRadarItemClipped().then(upgraded => {
          if (upgraded?.id) return fnItem(upgraded.id);
        });
      }
      return fnItem(state.activeItem.id);
    };
    if (rAct === "probe-actions" && state.activeItem && !isRadarOnlyItem(state.activeItem)) return probeItemPushActions(state.activeItem.id);
    if (rAct === "retranscribe" && state.activeItem) return runDirectOrClip(id => runItemRetranscribe(id), vk => runItemRetranscribe(null, vk)).catch(error);
    if (rAct === "teardown" && state.activeItem) return runDirectOrClip(id => runItemTeardown(id), vk => runItemTeardown(null, { radarVideoKey: vk })).catch(error);
    if (rAct === "structure-and-judgment" && state.activeItem) return runDirectOrClip(id => runItemStructure(id, { includeJudgment: true }), vk => runItemStructure(null, { includeJudgment: false, radarVideoKey: vk })).catch(error);
    if (rAct === "structure" && state.activeItem) return runDirectOrClip(id => runItemStructure(id, { includeJudgment: false }), vk => runItemStructure(null, { includeJudgment: false, radarVideoKey: vk })).catch(error);
    if (rAct === "structure-caption-only" && state.activeItem) return runDirectOrClip(id => runItemStructure(id, { includeJudgment: false, allowCaptionOnly: true, autoTranscribe: false }), vk => runItemStructure(null, { includeJudgment: false, allowCaptionOnly: true, autoTranscribe: false, radarVideoKey: vk })).catch(error);
    if (rAct === "fact-check" && state.activeItem && !isRadarOnlyItem(state.activeItem)) return runItemFactCheck(state.activeItem.id);
    if (rAct === "storyboard" && state.activeItem && !isRadarOnlyItem(state.activeItem)) return runItemStoryboard(state.activeItem.id);
    if (rAct === "open-creator-home" && state.activeItem) return openCreatorHome(state.activeItem.author, state.activeItem.platform);
    if (rAct === "edit-prompt") return openAIDialog("prompts", "viral_teardown");
    if (rAct === "edit-structure-prompt") return openAIDialog("prompts", state.activeItem?.platform === "x" ? "x_structure" : "structure");
    if (rAct === "edit-storyboard-prompt") return openAIDialog("prompts", "storyboard");
    const pushBtn = e.target.closest?.("button");
    if (pushBtn && handlePushCardButtonClick(pushBtn)) return;
    const kind = e.target.closest?.("[data-source-kind]")?.dataset?.sourceKind;
    if (kind && state.activeItem) {
      state.activeSourceKind = kind;
      setTab("raw");
    }
  });
  on("modal-body", "input", e => {
    if (e.target.dataset?.pushCtxInput) {
      state.pushActions.ctxDrafts[Number(e.target.dataset.pushCtxInput)] = e.target.value;
    }
  });
  $("modal-body").addEventListener("keydown", e => {
    if (e.target.matches?.("img[data-lightbox-src]") && ["Enter", " "].includes(e.key)) {
      e.preventDefault();
      e.target.click();
    }
  });
  on("modal-body", "keydown", e => {
    if (e.target.dataset?.pushCtxInput && !e.isComposing && e.key === "Enter") {
      e.preventDefault();
      const aid = Number(e.target.dataset.pushCtxInput);
      state.pushActions.ctxDrafts[aid] = e.target.value;
      runPushAction(aid, { confirm: false }).catch(error);
    }
  });
  matchMedia("(max-width: 760px)").addEventListener("change", e => {
    if (state.activeItem) selectReaderPane(e.matches ? "read" : root.dataset.pane);
  });
  $("personal-note").oninput = e => dirty("personal_note", e.target.value);
  $("tags").oninput = e => dirty("tags", e.target.value.split(/[,，]/).map(s => s.trim()).filter(Boolean));
  on("modal-folder-select","change", e => {
    dirty("folder_id",+e.target.value);
    if (+e.target.value > 0) dirty("folder_locked", true);
    return flush();
  });
  on("modal-read-btn","click", async () => {
    const x = state.activeItem;
    const draft = state.draft;
    if (!x || !draft) return;
    const currentRead = ("is_read" in draft.changes)
      ? draft.changes.is_read
      : (draft.inFlightRead !== undefined ? draft.inFlightRead : !!x.is_read);
    const nextRead = !currentRead;
    dirty("is_read", nextRead);
    syncReadBtn(nextRead);
    try {
      await flush();
    } finally {
      if (x === state.activeItem) {
        const settled = ("is_read" in draft.changes)
          ? draft.changes.is_read
          : (draft.inFlightRead !== undefined ? draft.inFlightRead : !!x.is_read);
        syncReadBtn(settled);
      }
    }
  });
  on("note-save","click",flush);
  on("copy-quote-btn","click",() => {
    if (!state.activeItem) return;
    const picked = activeQuoteForItem(state.activeItem);
    return copyText(t("copyQuote"), formatCitation(state.activeItem, picked.quote, picked.field), t("copiedQuote"));
  });
  on("quote-bar-copy-btn","click",() => {
    if (!state.activeItem) return;
    const picked = state.activeQuote
      ? { quote: state.activeQuote, field: state.activeMatchField || "raw_text" }
      : activeQuoteForItem(state.activeItem);
    return copyText(t("copyQuote"), formatCitation(state.activeItem, picked.quote, picked.field), t("copiedQuote"));
  });
  on("copy-url","click",() => {
    if (!state.activeItem) return;
    return copyText(t("copyLink"),readerLink(state.activeItem));
  });
  on("remove","click",async () => {
    if (!state.activeItem) return;
    await flush();
    // Unfavorited rows (is_favorite=0) are restored through the favorite endpoint, not the trash flag.
    if (state.activeItem.is_favorite === 0) return toggleFavorite(state.activeItem);
    await toggleTrash(state.activeItem);
  });
  window.__iclipFlushState = {};
  window.__iclipFlushBeforeQuit = async () => {
    let didSave = false;
    const syncLiveDomDraft = () => {
      if (!state.draft || !state.activeItem) return;
      const noteEl = $("personal-note");
      const tagsEl = $("tags");
      if (noteEl && !noteEl.disabled && noteEl.value !== (state.activeItem.personal_note || "")) {
        if (state.draft.changes.personal_note !== noteEl.value) {
          state.draft.changes.personal_note = noteEl.value;
          state.editRevision += 1;
        }
      }
      if (tagsEl && !tagsEl.disabled) {
        const parsedTags = tagsEl.value.split(/[,，]/).map(s => s.trim()).filter(Boolean);
        const prevTags = state.activeItem.tags || [];
        if (JSON.stringify(parsedTags) !== JSON.stringify(prevTags)) {
          if (JSON.stringify(state.draft.changes.tags) !== JSON.stringify(parsedTags)) {
            state.draft.changes.tags = parsedTags;
            state.editRevision += 1;
          }
        }
      }
    };

    for (let pass = 0; pass < 20; pass++) {
      syncLiveDomDraft();
      const startRev = state.editRevision;
      const hasDraftWork = !!(state.draft && (state.draft.pending || Object.keys(state.draft.changes).length));
      if (hasDraftWork) {
        try {
          await flush();
          didSave = true;
        } catch (err) {
          return "error:" + (err?.message || String(err));
        }
      }
      const pq = state.prefQueue;
      const hasPrefWork = !!(pq && (pq.pending || Object.keys(pq.changes).length || pq.lastError));
      if (hasPrefWork) {
        try {
          if (pq.pending) await pq.pending;
          if (Object.keys(pq.changes).length) await flushPreferences();
          if (pq.lastError) throw pq.lastError;
          didSave = true;
        } catch (err) {
          return "error:" + (err?.message || String(err));
        }
      }
      syncLiveDomDraft();
      const stillPendingDraft = !!(state.draft && (state.draft.pending || Object.keys(state.draft.changes).length));
      const stillPendingPref = !!(pq && (pq.pending || Object.keys(pq.changes).length || pq.lastError));
      if (state.editRevision === startRev && !stillPendingDraft && !stillPendingPref) {
        return didSave ? "saved" : "clean";
      }
    }
    return "error:edits_did_not_converge";
  };
  window.__iclipStartQuitFlush = (token) => {
    window.__iclipFlushState[token] = "pending";
    window.__iclipFlushBeforeQuit().then(
      res => { window.__iclipFlushState[token] = res; },
      err => { window.__iclipFlushState[token] = "error:" + (err?.message || String(err)); }
    );
    return "started";
  };
  window.__iclipCommand = (cmd) => {
    if ($("product-doc-dialog")?.open && cmd === "search") {
      $("product-doc-search").focus();
      $("product-doc-search").select();
      return "ok";
    }
    if (cmd === "add") {
      if ($("detail-modal").open) return closeReader().then(() => show("add-dialog"));
      show("add-dialog");
      $("add-url-input").focus();
      return "ok";
    }
    if (cmd === "import") { openSettings("data", "import"); return "ok"; }
    if (cmd === "save") {
      if (state.draft) return flush().then(() => showToast(t("saved")));
      return "noop";
    }
    if (cmd === "search") {
      const focusSearch = () => { hideSidebar(); $("search-input").focus(); $("search-input").select(); };
      if ($("detail-modal").open) return closeReader().then(focusSearch);
      focusSearch();
      return "ok";
    }
    if (cmd === "reload") return refresh();
    if (cmd === "toggleTheme") { $("theme-toggle-btn").click(); return "ok"; }
    if (cmd === "toggleLang") { $("lang-toggle-btn").click(); return "ok"; }
    if (cmd === "about") { openSettings("data", "about"); return "ok"; }
    if (cmd === "sync") { openSettings("sync"); return "ok"; }
    if (cmd === "ai") { openAIDialog(); return "ok"; }
    return "unknown";
  };
  window.addEventListener("beforeunload", e => {
    if (state.draft && (state.draft.pending || Object.keys(state.draft.changes).length)) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
}

function setupBookmarklet() {
  const link = $("bookmarklet");
  const prefix = (typeof BASE_PATH === "string" && BASE_PATH) ? BASE_PATH : "";
  const target = JSON.stringify(window.location.origin + prefix + "/#clip=");
  const script = "(()=>{const u=new URL(location.href);if(!/^https?:$/.test(u.protocol)||u.username||u.password)return;" +
    "u.hash='';window.open(" + target + "+encodeURIComponent(u.href),'_blank','noopener,noreferrer')})()";
  link.href = "javascript:" + encodeURIComponent(script);
  link.onclick = (event) => {
    event.preventDefault();
    showToast(t("clip.hint"), 5500);
  };

  if (!window.location.hash.startsWith("#clip=")) return;
  const raw = new URLSearchParams(window.location.hash.slice(1)).get("clip");
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
  let url;
  try {
    url = new URL(raw);
    if (!/^https?:$/.test(url.protocol) || url.username || url.password) throw new Error();
  } catch {
    showToast(t("clip.invalid"));
    return;
  }
  const dialog = $("clip-dialog");
  $("clip-url").textContent = url.href;
  $("clip-cancel").onclick = () => dialog.close();
  $("clip-confirm").onclick = () => {
    if (!dialog.open) return;
    dialog.close();
    $("add-url-input").value = url.href;
    $("queue-url-btn").click();
  };
  dialog.showModal();
}

function setupHostBridge() {
  const dialog = $("host-dialog");
  const editor = $("host-text");
  const save = $("host-save");
  const copy = $("host-copy");
  const paste = $("host-paste");
  const cancel = $("host-cancel");
  const pattern = $("modal-pattern-select");
  let targetId;
  let selectedPattern;

  function showEditor(item, prompt = null) {
    const isCopy = prompt !== null;
    targetId = item.id;
    selectedPattern = pattern.value;
    $("host-heading").textContent = t(isCopy ? "host.copy" : "host.paste");
    $("host-description").textContent = isCopy
      ? t("host.manual")
      : t("host.review", { title: item.title, pattern: pattern.selectedOptions?.[0]?.textContent || selectedPattern });
    $("host-error").textContent = "";
    $("host-export-option").classList.toggle("hidden", isCopy || !hasCap("skill_distiller"));
    $("host-export-option").hidden = isCopy || !hasCap("skill_distiller");
    $("host-export").checked = !isCopy && hasCap("skill_distiller");
    save.classList.toggle("hidden", isCopy);
    cancel.textContent = t(isCopy ? "host.close" : "cancel");
    editor.readOnly = isCopy;
    editor.value = prompt || "";
    editor.placeholder = t("host.placeholder");
    dialog.showModal();
    editor.focus();
    if (isCopy) { editor.select(); editor.scrollTop = 0; }
  }

  copy.onclick = async () => {
    const item = state.activeItem;
    if (!item || copy.disabled) return;
    copy.disabled = paste.disabled = pattern.disabled = true;
    copy.textContent = t("host.preparing");
    try {
      const result = await api("/api/items/" + item.id + "/prepare", {
        method: "POST", body: JSON.stringify({ pattern: pattern.value }),
      });
      if (item !== state.activeItem || !$("detail-modal").open) return;
      if (!result.source_text?.trim()) throw new Error(t("host.noSource"));
      if (demo) return presentText(t("preview"),result.prompt);
      try {
        await navigator.clipboard.writeText(result.prompt);
        showToast(t(result.source_text_truncated ? "host.truncated" : "host.copied"), 5000);
      } catch {
        showEditor(item, result.prompt);
      }
    } catch (err) {
      showToast(t("toast.error", { msg: err.message }), 5500);
    } finally {
      copy.disabled = paste.disabled = pattern.disabled = false;
      copy.textContent = t(demo ? "preview" : "host.copy");
    }
  };

  paste.onclick = () => showEditor(state.activeItem);
  cancel.onclick = () => dialog.close();
  dialog.oncancel = (event) => { if (save.disabled) event.preventDefault(); };
  dialog.onclose = () => { editor.value = ""; };
  $("host-form").onsubmit = async (event) => {
    event.preventDefault();
    if (editor.readOnly || save.disabled || targetId !== state.activeItem?.id) return;
    const content = editor.value.trim();
    if (!content) {
      $("host-error").textContent = t("host.placeholder");
      return;
    }
    save.disabled = cancel.disabled = editor.disabled = true;
    const id = targetId;
    let result;
    try {
      await flush();
      result = await api("/api/items/" + id + "/save-result", {
        method: "POST",
        body: JSON.stringify({ pattern: selectedPattern, content, export_skill: $("host-export").checked }),
      });
    } catch (err) {
      $("host-error").textContent = displayPath(err.message);
      return;
    } finally {
      save.disabled = cancel.disabled = editor.disabled = false;
    }
    dialog.close();
    showToast(t(demo ? "inMemory" : result.skill ? "host.savedSkill" : "host.saved"));
    try {
      state.draft.modified = true;
      const updated = await api("/api/items/" + id);
      if (state.activeItem?.id !== id) return;
      state.activeItem = updated.item;
      setTab(selectedPattern === "skill_distill" ? "skill" : "structured");
    } catch (err) {
      showToast(t("toast.error", { msg: err.message }));
    }
  };
}

function setupCapture() {
  $("queue-url-btn").onclick = async () => {
    const url = $("add-url-input").value.trim();
    if (!url) {
      showToast(t("toast.enterUrl"));
      return;
    }
    const pattern = $("add-pattern-select")?.value || "default";
    $("queue-url-btn").disabled = true;
    try {
      const resp = await api("/api/items", { method: "POST", body: JSON.stringify({ url, pattern, queue: true }) });
      if (resp?.already_processing) {
        showToast(t("toast.alreadyProcessing"));
      } else {
        $("add-url-input").value = "";
        $("add-dialog")?.close();
        showToast(t("toast.queuedUrl", { pattern }));
      }
      await Promise.all([loadOverview(), loadItems()]);
    } catch (err) {
      showToast(t("toast.error", { msg: err.message }));
    } finally {
      $("queue-url-btn").disabled = false;
    }
  };

  $("add-url-form").onsubmit = async e => {
    e.preventDefault();
    if (demo) return $("queue-url-btn").click();
    $("add-url-btn").disabled = $("queue-url-btn").disabled = true;
    try {
      await write("/api/items", {url:$("add-url-input").value.trim(),pattern:$("add-pattern-select").value});
      $("add-dialog").close();
      $("add-url-input").value = "";
      showToast(t("toast.captured"));
      await refresh();
    } catch (err) { error(err); }
    finally { $("add-url-btn").disabled = $("queue-url-btn").disabled = false; }
  };
  $("import-form").onsubmit = async e => {
    e.preventDefault();
    const button = $("import-form").querySelector(".primary");
    button.disabled = true;
    try {
      const upload = {format:$("import-format").value};
      if (demo) upload.title = t("sampleTitle");
      else {
        const file = $("import-file").files[0];
        if (file.size > 32*1024*1024) throw new Error(t("oversize"));
        const encoded = await new Promise((resolve,reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result);
          reader.onerror = () => reject(reader.error);
          reader.readAsDataURL(file);
        });
        upload.base64 = encoded.split(",")[1];
      }
      const result = await write("/api/import",upload);
      $("import-section").open = false;
      $("import-file").value = "";
      showToast(t("imported",{n:result.added,d:result.duplicates}));
      await refresh();
    } catch (err) { error(err); }
    finally { button.disabled = false; }
  };
  for (const key of ["process-pending-btn","retry-failed-btn"]) {
    // Handled by setupQueueDrawer() so retry-failed-btn uses /api/queue/retry and stays synchronized with the drawer.
    void key;
  }
}

/* AI CLI & Visual Prompt Settings */
const FALLBACK_AI_PRESETS = [
  { id: "claude", label: "Claude Code (claude)", binary: "claude", detected: false, detected_path: "", default_model: "", default_timeout_sec: 90 },
  { id: "codex", label: "Codex CLI (codex)", binary: "codex", detected: false, detected_path: "", default_model: "", default_timeout_sec: 90 },
  { id: "gemini", label: "Gemini CLI (gemini)", binary: "gemini", detected: false, detected_path: "", default_model: "", default_timeout_sec: 90 },
  { id: "custom", label: "Custom CLI", binary: "", detected: false, detected_path: "", default_model: "", default_timeout_sec: 90 },
];

function setAITab(tab) {
  for (const btn of $("ai-tabs").children) {
    btn.setAttribute("aria-pressed", String(btn.dataset.aiTab === tab));
  }
  $("ai-pane-cli").hidden = tab !== "cli";
  $("ai-pane-prompts").hidden = tab !== "prompts";
}

function updateAIPresetVisibility() {
  const provider = $("ai-provider").value || "claude";
  const preset = state.aiPresets.find(p => p.id === provider);
  const isCustom = provider === "custom";
  $("ai-custom-fields").hidden = !isCustom;
  $("ai-display-name-wrap").hidden = !isCustom;
  const statusEl = $("ai-preset-status");
  if (isCustom) {
    statusEl.textContent = t("ai.customHint");
  } else if (preset?.detected) {
    statusEl.textContent = t("ai.detected", { path: displayPath(preset.detected_path || preset.binary) });
  } else {
    statusEl.textContent = t("ai.notDetected");
  }
}

let aiFormDirty = false;
let aiPromptDirty = false;
function fieldValue(input, original) {
  return input.value === displayPath(original) ? original : input.value;
}
function aiArgs(cfg) {
  return Array.isArray(cfg.args) ? cfg.args.join(" ") : String(cfg.args || "");
}
function readAIFormPayload() {
  const provider = $("ai-provider").value || "claude";
  const cfg = state.aiConfig || {};
  const payload = {
    enabled: $("ai-enabled").checked,
    provider,
    display_name: fieldValue($("ai-display-name"), cfg.display_name || "").trim(),
    command: fieldValue($("ai-command"), cfg.command || "").trim(),
    args: fieldValue($("ai-args"), aiArgs(cfg)).trim(),
    use_stdin: $("ai-use-stdin").checked,
    model: fieldValue($("ai-model"), cfg.model || "").trim(),
    timeout_sec: Math.max(10, Math.min(600, Number($("ai-timeout").value) || 90)),
    auto_classify: $("ai-auto-classify").checked,
    auto_structure: $("ai-auto-structure").checked,
  };
  if (typeof cfg.allow_custom_toolless === "boolean") {
    payload.allow_custom_toolless = cfg.allow_custom_toolless;
  }
  if (Array.isArray(cfg.toolless_args)) {
    payload.toolless_args = [...cfg.toolless_args];
  }
  if (cfg.task_models && typeof cfg.task_models === "object" && !Array.isArray(cfg.task_models)) {
    payload.task_models = { ...cfg.task_models };
  }
  return payload;
}
function readAITestPayload() {
  const { auto_classify: _ac, auto_structure: _as, ...testFields } = readAIFormPayload();
  return testFields;
}

function renderAIConfigForm() {
  const cfg = state.aiConfig || { enabled: true, provider: "claude", command: "", args: [], model: "", timeout_sec: 90, auto_classify: false, auto_structure: false, display_name: "", use_stdin: false };
  const presets = state.aiPresets.length ? state.aiPresets : FALLBACK_AI_PRESETS;
  const sel = $("ai-provider");
  sel.replaceChildren();
  for (const p of presets) {
    const label = p.id === "custom"
      ? (cfg.display_name ? `${cfg.display_name} (custom)` : (currentLang === "zh" ? "自定义命令" : p.label))
      : `${p.label}${p.detected ? " ✓" : ""}`;
    sel.add(new Option(displayPath(label), p.id));
  }
  sel.value = presets.some(p => p.id === cfg.provider) ? cfg.provider : presets[0].id;
  $("ai-enabled").checked = cfg.enabled !== false;
  $("ai-display-name").value = displayPath(cfg.display_name);
  $("ai-command").value = displayPath(cfg.command);
  $("ai-args").value = displayPath(aiArgs(cfg));
  $("ai-use-stdin").checked = !!cfg.use_stdin;
  $("ai-model").value = displayPath(cfg.model);
  $("ai-timeout").value = String(cfg.timeout_sec || 90);
  $("ai-auto-classify").checked = !!cfg.auto_classify;
  $("ai-auto-structure").checked = !!cfg.auto_structure;
  $("ai-test-result").hidden = true;
  updateAIPresetVisibility();
}

function promptSourceMeta(p) {
  const isCustom = !!p?.is_custom;
  const hasPlugin = !!(p?.has_plugin_default ?? p?.plugin_provided);
  const pluginId = String(p?.plugin_id || "").trim();
  if (isCustom && hasPlugin) {
    return {
      badgeClass: "badge custom-shadow",
      badgeText: t("ai.promptCustomShadow"),
      listClass: "is-shadow",
      listTag: t("ai.promptCustomShadowShort"),
    };
  }
  if (isCustom) {
    return {
      badgeClass: "badge custom",
      badgeText: t("ai.promptCustom"),
      listClass: "is-custom",
      listTag: t("ai.promptCustom"),
    };
  }
  if (hasPlugin) {
    return {
      badgeClass: "badge plugin-default",
      badgeText: pluginId ? t("ai.promptPluginDefaultWithId", { id: pluginId }) : t("ai.promptPluginDefault"),
      listClass: "is-plugin",
      listTag: t("ai.promptPluginDefault"),
    };
  }
  return {
    badgeClass: "badge",
    badgeText: t("ai.promptBuiltinDefault"),
    listClass: "is-builtin",
    listTag: "",
  };
}

function renderPromptEditor() {
  const listEl = $("ai-prompt-list");
  const prompts = (state.aiPrompts || []).filter(p => {
    const cap = p.capability || PROMPT_CAPABILITIES[p.key] || "";
    if (cap && !hasCap(cap)) return false;
    if (p.plugin_enabled === false) return false;
    return true;
  });
  if (!prompts.length) return;
  if (!prompts.some(p => p.key === state.activePromptKey)) {
    state.activePromptKey = prompts[0].key;
  }
  const label = p => PROMPT_ORDER.includes(p.key) ? p.title : patternLabel(p.key, p.title);
  const core = PROMPT_ORDER.map(key => prompts.find(p => p.key === key)).filter(Boolean);
  const extra = prompts.filter(p => !PROMPT_ORDER.includes(p.key));
  const buttons = items => items.map(p => {
    const meta = promptSourceMeta(p);
    return `
    <button type="button" class="ai-prompt-item" data-prompt-key="${esc(p.key)}" aria-pressed="${p.key === state.activePromptKey}">
      <strong>${esc(label(p))}</strong>
      ${meta.listTag ? `<small class="${esc(meta.listClass)}">${esc(meta.listTag)}</small>` : ""}
    </button>
  `;
  }).join("");
  const current = prompts.find(p => p.key === state.activePromptKey) || prompts[0];
  const currentMeta = promptSourceMeta(current);
  const expanded = extra.includes(current) || listEl.querySelector("details")?.open;
  listEl.innerHTML = buttons(core) + (extra.length ? `<details ${expanded ? "open" : ""}>
    <summary>${esc(t("ai.more"))}</summary>${buttons(extra)}</details>` : "");
  $("ai-prompt-title").textContent = label(current);
  $("ai-prompt-desc").textContent = [current.description, demo && t("ai.demoNote")].filter(Boolean).join(" ");
  const badgeEl = $("ai-prompt-badge");
  badgeEl.textContent = currentMeta.badgeText;
  badgeEl.className = currentMeta.badgeClass;
  const varsEl = $("ai-prompt-vars");
  const placeholders = Array.isArray(current.placeholders) ? current.placeholders : [];
  varsEl.innerHTML = placeholders.length
    ? `<span class="muted">${esc(t("ai.promptVars"))}</span>` +
      placeholders.map(ph => {
        const tok = String(ph).startsWith("{{") ? String(ph) : `{{${ph}}}`;
        return `<button type="button" class="var-chip" data-insert-var="${esc(tok)}">${esc(tok)}</button>`;
      }).join("")
    : "";
  $("ai-prompt-editor").value = current.content || "";
  $("ai-prompt-reset-btn").disabled = !current.is_custom;
}

// Switching sections preserves unsaved forms. Reload AI data once per dialog session.
function openSettings(section, disclosure = "") {
  const dialog = $("settings-dialog");
  const tab = $("tab-" + section);
  for (const button of $("settings-tabs").children) {
    const active = button === tab;
    button.setAttribute("aria-selected", String(active));
    button.tabIndex = active ? 0 : -1;
    $(button.getAttribute("aria-controls")).hidden = !active;
  }
  if (!dialog.open) {
    delete dialog.dataset.aiLoaded;
    show("settings-dialog");
  }
  dialog.scrollTop = 0;
  tab.focus();
  if (section === "sync" && !demo) {
    if (syncPollTimer === null) startSyncSession();
  } else {
    stopSyncPolling();
  }
  if (section === "ai" && !dialog.dataset.aiLoaded) {
    dialog.dataset.aiLoaded = "1";
    loadAISettings();
  }
  if (disclosure) {
    const box = $(disclosure + "-section");
    box.open = true;
    box.querySelector("summary").focus();
  }
}
function openAIDialog(tab = "cli", promptKey = "") {
  openSettings("ai");
  setAITab(tab);
  if (promptKey) {
    state.activePromptKey = promptKey;
    renderPromptEditor();
  }
}
async function loadAISettings() {
  aiFormDirty = false;
  aiPromptDirty = false;
  setAITab("cli");
  renderAIConfigForm();
  renderPromptEditor();
  try {
    const [cfgRes, prRes] = await Promise.all([
      api("/api/ai/config"),
      api("/api/ai/prompts"),
    ]);
    state.aiConfig = cfgRes.config || {};
    state.aiPresets = cfgRes.presets || FALLBACK_AI_PRESETS;
    state.aiPrompts = prRes.prompts || [];
  } catch (err) {
    if (!demo) error(err);
    state.aiConfig = state.aiConfig || { enabled: true, provider: "claude", timeout_sec: 90 };
    state.aiPresets = state.aiPresets.length ? state.aiPresets : FALLBACK_AI_PRESETS;
  }
  if (!aiFormDirty) renderAIConfigForm();
  if (!aiPromptDirty) renderPromptEditor();
}

function setupAISettings() {
  on("ai-tabs", "click", e => {
    const tab = e.target.closest?.("[data-ai-tab]")?.dataset?.aiTab;
    if (tab) setAITab(tab);
  });
  for (const ev of ["input", "change"]) {
    on("ai-config-form", ev, () => { aiFormDirty = true; });
  }
  on("ai-prompt-editor", "input", () => { aiPromptDirty = true; });
  on("ai-provider", "change", () => {
    $("ai-test-result").hidden = true;
    updateAIPresetVisibility();
  });
  on("ai-test-btn", "click", async () => {
    const btn = $("ai-test-btn");
    const box = $("ai-test-result");
    const span = btn.querySelector("span");
    btn.disabled = true;
    if (span) span.textContent = t("ai.testing");
    box.hidden = true;
    try {
      const res = await write("/api/ai/test", readAITestPayload());
      box.hidden = false;
      box.className = "ai-test-result " + (res.ok ? "ok" : "err");
      box.textContent = res.ok
        ? t("ai.testOk", { ms: res.latency_ms ?? 0, out: displayPath(res.output || "OK").slice(0, 120) })
        : t("ai.testFail", { err: displayPath(res.error || "Unknown error") });
    } catch (err) {
      box.hidden = false;
      box.className = "ai-test-result err";
      box.textContent = t("ai.testFail", { err: displayPath(err.message) });
    } finally {
      btn.disabled = false;
      if (span) span.textContent = t("ai.testBtn");
    }
  });
  $("ai-config-form").onsubmit = async e => {
    e.preventDefault();
    const saveBtn = $("ai-save-config-btn");
    saveBtn.disabled = true;
    try {
      const res = await write("/api/ai/config", readAIFormPayload(), "PATCH");
      aiFormDirty = false;
      state.aiConfig = res.config || state.aiConfig;
      if (res.presets) state.aiPresets = res.presets;
      renderAIConfigForm();
      showToast(t("ai.configSaved"));
      await loadOverview();
      if ($("detail-modal")?.open && state.activeItem) {
        loadItemChats(state.activeItem, state.noteChat.activeSessionId || 0).catch(() => {});
      }
    } catch (err) {
      error(err);
    } finally {
      saveBtn.disabled = false;
    }
  };
  on("ai-prompt-list", "click", e => {
    const btn = e.target.closest?.("[data-prompt-key]");
    if (!btn || btn.dataset.promptKey === state.activePromptKey) return;
    aiPromptDirty = false;
    state.activePromptKey = btn.dataset.promptKey;
    renderPromptEditor();
    $("ai-prompt-list").querySelector('[aria-pressed="true"]')?.focus();
  });
  on("ai-prompt-vars", "click", e => {
    const chip = e.target.closest?.("[data-insert-var]");
    if (!chip) return;
    const editor = $("ai-prompt-editor");
    const token = chip.dataset.insertVar;
    const start = editor.selectionStart ?? editor.value.length;
    const end = editor.selectionEnd ?? editor.value.length;
    aiPromptDirty = true;
    editor.value = editor.value.slice(0, start) + token + editor.value.slice(end);
    editor.focus();
    editor.selectionStart = editor.selectionEnd = start + token.length;
  });
  on("ai-prompt-save-btn", "click", async () => {
    const key = state.activePromptKey;
    const content = $("ai-prompt-editor").value.trim();
    if (!key || !content) return;
    const btn = $("ai-prompt-save-btn");
    btn.disabled = true;
    try {
      const res = await write("/api/ai/prompts", { key, content }, "PATCH");
      aiPromptDirty = false;
      if (res.prompt) {
        const idx = state.aiPrompts.findIndex(p => p.key === key);
        if (idx >= 0) state.aiPrompts[idx] = res.prompt;
      }
      renderPromptEditor();
      showToast(t(demo ? "ai.demoNote" : "ai.promptSaved"));
      loadPatterns().catch(() => {});
    } catch (err) {
      error(err);
    } finally {
      btn.disabled = false;
    }
  });
  on("ai-prompt-reset-btn", "click", async () => {
    const key = state.activePromptKey;
    if (!key) return;
    const btn = $("ai-prompt-reset-btn");
    btn.disabled = true;
    try {
      const res = await write(`/api/ai/prompts/${encodeURIComponent(key)}/reset`, {});
      aiPromptDirty = false;
      if (res.prompt) {
        const idx = state.aiPrompts.findIndex(p => p.key === key);
        if (idx >= 0) state.aiPrompts[idx] = res.prompt;
      }
      renderPromptEditor();
      showToast(t("ai.promptReset"));
      loadPatterns().catch(() => {});
    } catch (err) {
      error(err);
    } finally {
      btn.disabled = false;
    }
  });
}

function setupLibrary() {
  on("show-sidebar","click",() => {
    $("sidebar").classList.add("open");
    $("shade").hidden = false;
    $("main").inert = true;
    $("show-sidebar").setAttribute("aria-expanded","true");
    $("hide-sidebar").focus();
  });
  on("hide-sidebar","click",hideSidebar);
  on("shade","click",hideSidebar);
  matchMedia("(max-width: 850px)").addEventListener("change", hideSidebar);
  on("navigation","click",e => {
    const btn = e.target.closest("button");
    if (!btn) return;
    const { module: mod, view, radarMode, platform } = btn.dataset;
    if (mod) return switchPrimaryModule(mod);
    if (radarMode) return switchRadarMode(radarMode);
    if (view === "unread") return navigate(view, state.platform, state.folder);
    if (view) return navigate(view, view === "creators" ? state.platform : "");
    if (platform) {
      if (activeModule() === "radar") {
        return selectRadarPlatform(platform);
      }
      // From the creator page or folders/trash, clicking a library platform returns cleanly to all clips of that platform.
      const leavingCreator = state.view === "creator-home";
      const nextPlat = platform === "all" ? "" : platform;
      const nextView = (state.view === "trash" || state.view === "folders" || leavingCreator) ? "all" : state.view;
      return navigate(nextView, nextPlat, state.folder);
    }
  });
  on("new-folder-view-btn","click",() => editFolder(null));
  on("back-to-folders","click",() => navigate("folders", state.platform, ""));
  on("platform-browse-toggle","click",e => {
    const btn = e.target.closest?.("[data-browse-mode]");
    if (!btn || !state.platform) return;
    if (btn.dataset.browseMode === "folders") {
      return navigate("folders", state.platform, "");
    }
    return navigate("all", state.platform, "");
  });
  on("image-lightbox", "close", () => {
    const img = $("lightbox-img");
    if (img) img.removeAttribute("src");
  });
  on("image-lightbox", "click", e => {
    if (e.target === $("image-lightbox")) $("image-lightbox").close();
  });
  on("stats-strip","click",e => {
    const kind = e.target.closest?.("[data-stat-filter]")?.dataset?.statFilter;
    if (!kind) return;
    if (kind === "classified") {
      state.folder = "";
      state.classified = state.classified === "no" ? "all" : "no";
      renderFolderFilterOptions();
      if (state.view === "folders") state.view = "all";
    } else if (kind === "teardown") {
      state.teardown = state.teardown === "yes" ? "all" : "yes";
      if ($("teardown-filter")) $("teardown-filter").value = state.teardown;
      if (state.view === "folders") state.view = "all";
    }
    state.page = 0;
    renderSide();
    return loadItems();
  });
  on("x-type-bar", "click", e => {
    const pill = e.target.closest?.("[data-x-type]");
    if (!pill) return;
    state.xType = pill.dataset.xType || "all";
    state.page = 0;
    renderXTypeBar();
    return loadItems();
  });
  on("mark-scope-read-btn","click",async () => {
    const raw = $("mark-scope-read-btn").dataset.unreadIds || "";
    const ids = raw.split(",").map(Number).filter(n => Number.isInteger(n) && n > 0);
    if (!ids.length) return;
    $("mark-scope-read-btn").disabled = true;
    try {
      await write("/api/items/batch", { action: "read", item_ids: ids, is_read: true });
      showToast(t("markedRead", { n: ids.length }));
      await refresh();
    } finally {
      $("mark-scope-read-btn").disabled = false;
    }
  });
  on("select-mode-btn","click",() => {
    state.selectMode = !state.selectMode;
    if (!state.selectMode) state.selectedIds.clear();
    updateBatchBar();
    if (state.view !== "folders" && state.view !== "creators") loadItems().catch(error);
  });
  on("batch-select-page","click",() => {
    for (const row of state.rows || []) {
      if (row.id) state.selectedIds.add(row.id);
    }
    state.selectMode = true;
    updateBatchBar();
    loadItems().catch(error);
  });
  on("batch-clear","click",() => {
    state.selectedIds.clear();
    state.selectMode = false;
    updateBatchBar();
    loadItems().catch(error);
  });
  on("batch-classify-btn","click",() => runBatchAI("classify"));
  on("batch-teardown-btn","click",() => runBatchAI("teardown"));
  on("batch-move-btn","click",() => {
    if (!state.selectedIds.size) return;
    state.moveId = null;
    state.moveBatch = true;
    $("move-title").textContent = t("moveBatch", { n: state.selectedIds.size });
    folderOptions($("move-to"), { folder_id: 0 });
    show("move-dialog");
  });
  on("batch-read-btn","click",() => runBatchMutation("read", { is_read: true }));
  on("batch-remove-btn","click",() => runBatchMutation(state.view === "trash" ? "restore" : "remove"));
  $("folder-create-form").onsubmit = e => { e.preventDefault(); changeFolder().catch(error); };
  on("delete-folder","click",() => confirmAction(t("deleteFolder"),t("keepItems"),() => changeFolder(true)));
  on("selection","click",() => navigate(state.view));
  on("empty-trash","click",() => confirmAction(t("emptyTrash"),t("permanent"),async () => {
    await write("/api/trash",{confirm:true},"DELETE");
    await refresh();
  }));
  on("item-grid","change",e => {
    const box = e.target.closest?.(".card-select");
    if (!box) return;
    const id = Number(box.dataset.selectId);
    if (box.checked) state.selectedIds.add(id);
    else state.selectedIds.delete(id);
    box.closest(".clip")?.classList.toggle("is-selected", box.checked);
    updateBatchBar();
  });
  on("creator-home","click",e => {
    const actionBtn = e.target.closest?.("[data-ch-action]");
    if (actionBtn?.dataset?.chAction === "back") {
      return navigate("all", "", "");
    }
    if (actionBtn?.dataset?.chAction === "toggle-bio") {
      state.creatorHome.bioExpanded = !state.creatorHome.bioExpanded;
      renderCreatorHomeShell(state.rows.length);
      return;
    }
    const subBtn = e.target.closest?.("[data-ch-subtab]");
    if (subBtn) {
      state.creatorHome.subtab = subBtn.dataset.chSubtab;
      renderCreatorHomeShell(state.rows.length);
      renderXTypeBar();
      const showWorks = state.creatorHome.subtab === "works30";
      $("item-grid").hidden = showWorks;
      $("empty").hidden = showWorks || state.rows.length !== 0;
      $("pages").hidden = showWorks || state.rows.length <= pageSize;
      updateBatchBar();
      return;
    }
    const radarBtn = e.target.closest?.("[data-open-radar-key]");
    if (radarBtn?.dataset?.openRadarKey) {
      return openRadarVideoDetail(radarBtn.dataset.openRadarKey);
    }
    const workBtn = e.target.closest?.("[data-open-work-id]");
    if (workBtn) {
      const workId = Number(workBtn.dataset.openWorkId);
      if (workId) return openItemModal(workId, "structured");
    }
  });
  on("creator-home","change",e => {
    if (e.target.id === "creator-home-sort") {
      const nextSort = e.target.value || "newest";
      state.creatorHome.sort = nextSort;
      openCreatorHome(state.creatorHome.author, state.creatorHome.platform, "works30", nextSort, { reloadItems: false, keepBioExpanded: true });
    }
  });
  on("item-grid","click",e => {
    if (e.target.closest?.(".card-select-wrap")) {
      e.stopPropagation();
      return;
    }
    const editFolderBtn = e.target.closest?.("[data-folder-edit]");
    if (editFolderBtn) {
      e.stopPropagation();
      const fid = Number(editFolderBtn.dataset.folderEdit);
      return editFolder((state.data.folders || []).find(f => f.id === fid));
    }
    const openFolderBtn = e.target.closest?.("[data-folder-open]");
    if (openFolderBtn) {
      return navigate("all", state.platform, openFolderBtn.dataset.folderOpen);
    }
    const target = e.target.closest("[data-id], [data-creator]");
    if (!target) return;
    if (target.hasAttribute("data-creator")) {
      const x = state.rows[+target.dataset.creator];
      return openCreatorHome(x.author, x.platform);
    }
    const x = state.rows.find(row => row.id === +target.dataset.id);
    if (!x) return;
    const key = e.target.closest("button")?.dataset.action;
    if (key === "open-queue") {
      e.stopPropagation();
      return openQueueDrawer();
    }
    if (key === "retry-queue") {
      e.stopPropagation();
      const qid = e.target.closest("button")?.dataset.queueId || ("item:" + x.id);
      return retryQueueJob(qid);
    }
    if (key === "filter-author") {
      e.stopPropagation();
      if (x.author) return openCreatorHome(x.author, x.platform);
      return;
    }
    if (key === "unfavorite" || key === "favorite") {
      e.stopPropagation();
      return toggleFavorite(x);
    }
    if (key === "classify") {
      e.stopPropagation();
      return runItemClassify(x.id);
    }
    if (key === "teardown") {
      e.stopPropagation();
      return runItemTeardown(x.id);
    }
    if (key === "copy-quote") {
      e.stopPropagation();
      const hasMatch = !!x.match_quote;
      return copyText(
        t("copyQuote"),
        formatCitation(x, hasMatch ? x.match_quote : "", hasMatch ? (x.match_field || "raw_text") : ""),
        t("copiedQuote"),
      );
    }
    if (key === "read") return patch(x.id,{is_read:!x.is_read}).then(refresh);
    if (key === "move") {
      state.moveId = x.id;
      state.moveBatch = false;
      $("move-title").textContent = t("move");
      folderOptions($("move-to"),x);
      return show("move-dialog");
    }
    if (key === "remove" || key === "restore") return toggleTrash(x);
    return openItemModal(
      x.id,
      state.view === "skills" ? "skill" : "structured",
      x.match_quote ? {quote: x.match_quote, field: x.match_field || "raw_text"} : null,
    );
  });
  $("move-form").onsubmit = async e => {
    e.preventDefault();
    const fid = +$("move-to").value;
    try {
      if (state.moveBatch) {
        $("move-dialog").close();
        state.moveBatch = false;
        await runBatchMutation("move", { folder_id: fid, lock_folder: fid > 0 });
      } else {
        await patch(state.moveId, { folder_id: fid, folder_locked: fid > 0 });
        $("move-dialog").close();
        await refresh();
      }
    } catch (err) { error(err); }
  };
  on("copy-mcp", "click", async () => {
    const {mcp} = await api("/api/mcp-config");
    await copyText(t("mcpHint"), mcp, "", true);
  });
  $("copy-text").addEventListener("copy", event => {
    if (!privateCopyText || !event.clipboardData) return;
    event.preventDefault();
    event.clipboardData.setData("text/plain", privateCopyText);
  });
  on("text-dialog", "close", () => {
    privateCopyText = "";
    $("copy-text").value = "";
  });
  on("copy-text-btn","click",async () => {
    $("copy-text").select();
    try { await navigator.clipboard.writeText(privateCopyText || $("copy-text").value); showToast(t("copied")); }
    catch { showToast(t("manual")); }
  });
  for (const [btn,id] of [["add-btn","add-dialog"]]) {
    on(btn,"click",() => show(id));
  }
  on("lang-toggle-btn","click",() => {
    currentLang = currentLang === "zh" ? "en" : "zh";
    preference("lang",currentLang);
    persistPreference({lang: currentLang});
    applyLanguage();
    for (const id of ["add-pattern-select", "modal-pattern-select"]) populatePatternSelect($(id), $(id).value);
    if (state.syncStatus) {
      const list = $("sync-connector-list");
      const drafts = new Map([...list.children].map(card => [card.dataset.connectorId, card.querySelector("[data-detail-input]")?.value]));
      list.replaceChildren();
      renderSyncStatus(state.syncStatus);
      for (const card of list.children) {
        const draft = drafts.get(card.dataset.connectorId);
        if (draft) card.querySelector("[data-detail-input]").value = draft;
      }
    }
    renderSide();
    return loadItems();
  });
  on("theme-toggle-btn","click",() => {
    const html = document.documentElement;
    html.dataset.theme = html.dataset.theme === "dark" ? "light" : "dark";
    preference("theme", html.dataset.theme);
    persistPreference({theme: html.dataset.theme});
  });
  document.querySelectorAll(".cancel").forEach(btn => btn.onclick = () => btn.closest("dialog").close());
  for (const id of ["stage","sort"]) on(id,"change",() => { state.page = 0; return loadItems(); });
  on("folder-filter","change",e => {
    const val = String(e.target.value || "all");
    if (val === "all" || val === "yes" || val === "no") {
      state.folder = "";
      state.classified = val;
    } else {
      state.folder = val;
      state.classified = "all";
    }
    state.page = 0;
    renderStatsStrip();
    return loadItems();
  });
  on("teardown-filter","change",e => { state.teardown = e.target.value; state.page = 0; renderStatsStrip(); return loadItems(); });
  for (const id of ["prev","next"]) on(id,"click",() => {
    state.page += id === "prev" ? -1 : 1;
    window.scrollTo(0,0);
    return loadItems();
  });
  setupSearch($("search-input"));
  document.addEventListener("error", e => {
    const el = e.target;
    if (el?.tagName !== "IMG") return;
    const cls = el.classList;
    if (cls.contains("pf-inline-keyframe-img")) {
      el.hidden = true;
      el.removeAttribute("data-lightbox-src");
      el.removeAttribute("data-lightbox-title");
      el.removeAttribute("role");
      el.removeAttribute("tabindex");
      const fig = el.closest(".pf-inline-keyframe");
      if (fig) {
        fig.classList.add("is-missing");
        fig.dataset.keyframeMissing = "1";
        if (!fig.querySelector(".pf-inline-keyframe-fallback")) {
          const hasCap = Boolean(fig.querySelector("figcaption"));
          const altTxt = String(el.alt || "").trim();
          const msg = (!hasCap && altTxt) ? `${altTxt} · ${t("keyframes.missing")}` : t("keyframes.missing");
          const fallback = document.createElement(fig.tagName === "SPAN" ? "span" : "div");
          fallback.className = "pf-inline-keyframe-fallback";
          fallback.setAttribute("role", "note");
          fallback.innerHTML = `${icon("film")}<span>${esc(msg)}</span>`;
          fig.prepend(fallback);
        }
      }
      return;
    }
    const isCover = cls.contains("card-cover") || cls.contains("reader-cover") || cls.contains("folder-tile-img")
      || cls.contains("radar-card-cover")
      || cls.contains("pf-storyboard-img") || cls.contains("pf-keyframes-img")
      || !!el.closest(".pf-work-cover");
    if (!isCover) return;
    // Remember the failing /cover so later re-renders skip the request entirely.
    const m = /\/api\/items\/(\d+)\/cover/.exec(el.getAttribute("src") || "");
    if (m) failedCovers.add(m[1]);
    const rKey = el.dataset?.radarCoverKey;
    if (rKey) failedCovers.add("radar:" + rKey);
    const wrap = el.closest(".card-cover-wrap, .reader-cover-wrap, .radar-card-cover-wrap, .pf-work-cover, .pf-keyframes-card");
    if (wrap) wrap.hidden = true;
    else el.hidden = true;
    el.closest(".pf-work-item")?.classList.add("no-cover");
  }, true);
}

function minutesToHHMM(mins) {
  const safe = Math.max(0, Math.min(1439, Number(mins) || 0));
  return String(Math.floor(safe / 60)).padStart(2, "0") + ":" + String(safe % 60).padStart(2, "0");
}
function hhmmToMinutes(str) {
  const parts = String(str || "").split(":");
  if (parts.length !== 2) return null;
  const h = Number(parts[0]), m = Number(parts[1]);
  if (!Number.isInteger(h) || !Number.isInteger(m) || h < 0 || h > 23 || m < 0 || m > 59) return null;
  return h * 60 + m;
}
const syncDirtyCards = new Set();
const syncDetailInputsDirty = new Set();
const syncBusy = new Set();
const syncHealth = new Map();
let syncWindowDirty = false;
let syncPollTimer = null;
let syncRevision = 0;
let activeHistoryPreview = null;

function xSyncScopeLabel(mode) {
  const m = String(mode || "both").toLowerCase();
  if (currentLang === "zh") {
    return m === "likes" ? "仅红心点赞" : m === "bookmarks" ? "仅书签" : "红心点赞 + 书签";
  }
  return m === "likes" ? "Likes only" : m === "bookmarks" ? "Bookmarks only" : "Likes + Bookmarks";
}

function syncError(err, c) {
  let code = String(err.code || "").toUpperCase();
  if (code === "RISK_CONTROL" && /发稿|发布|PUBLISH_QUIET_ACTIVE/.test(err.message)) code = "PUBLISH_QUIET_ACTIVE";
  if (code === "CLI_MISSING" && c?.platform === "github") return t("sync.ghCliMissing");
  if (code === "CONNECTOR_ERROR" && c?.platform === "x" && err.message && /仅支持书签|红心点赞/.test(err.message)) {
    return err.message;
  }
  if (c?.platform === "youtube" && err.message && /稍后观看|不列出|播放列表|YouTube|白名单|list=/i.test(err.message)) {
    return err.message;
  }
  const keys = {
    DAILY_QUOTA_EXCEEDED: c?.state.automatic ? "quota" : "manualQuota",
    QUOTA_EXCEEDED: "manualQuota", RATE_LIMITED: "rate", PUBLISH_QUIET_ACTIVE: "quiet",
    XHS_OFFLINE: "xhsOffline", CLI_MISSING: "cliMissing", CIRCUIT_OPEN: "paused",
    RISK_CONTROL: "paused", CAPTCHA_REQUIRED: "verify", VERIFY_REQUIRED: "verify",
    SYNC_IN_PROGRESS: "inProgress",
    AUTH_REQUIRED: "expired", AUTH_EXPIRED: "expired", ACCOUNT_UNVERIFIED: "expired",
    ACCOUNT_CHANGED: "changed", SCOPE_INSUFFICIENT: "expired", FAV_UNSUPPORTED: "unsupported",
    FAV_LIST_MISSING: "unsupported", OUTSIDE_SYNC_WINDOW: "outside", PREVIEW_EXPIRED: "previewExpired",
    INVALID_ID: "invalid", INVALID_VIDEO_ID: "invalid", DETAIL_EMPTY: "invalid",
  };
  return t("sync." + (keys[code] || (err.status === 400 ? "invalid" : "error")));
}

const syncRequest = (id, op, body = {}) =>
  write(`/api/sync/connectors/${encodeURIComponent(id)}/${op}`, body, op === "config" ? "PATCH" : "POST");

function sourceName(c) {
  if (c.platform === "bilibili" && currentLang === "zh") return "B 站";
  if (c.platform === "youtube") return t("sync.youtubeName");
  return ["douyin", "xiaohongshu", "bilibili", "x"].includes(c.platform) ? sourceLabel(c.platform) : c.name;
}

async function probeSource(c) {
  const probe = {};
  syncHealth.set(c.id, probe);
  try {
    const result = await syncRequest(c.id, "health");
    if (!result.available) {
      probe.error = t(
        c.platform === "xiaohongshu"
          ? "sync.xhsOffline"
          : c.platform === "github"
            ? "sync.ghCliMissing"
            : c.platform === "douyin"
              ? "sync.cliMissing"
              : "sync.error"
      );
    } else if (result.logged_in === false && c.state.owner_bound) {
      probe.expired = true;
    }
  } catch (err) {
    probe.error = syncError(err, c);
  }
  if (syncHealth.get(c.id) === probe) renderSyncStatus(state.syncStatus);
}

function syncVisible() {
  return $("settings-dialog").open && !$("settings-sync").hidden;
}
async function startSyncSession() {
  syncHealth.clear();
  startSyncPolling();
  try {
    await loadSyncStatus();
    for (const c of state.syncStatus.connectors) {
      if (!syncVisible()) break;
      if (c.capabilities.includes("health") && !syncBusy.has(c.id)) await probeSource(c);
    }
  } catch { showToast(t("sync.error")); }
}

function stopSyncPolling() {
  if (syncPollTimer !== null) {
    clearInterval(syncPollTimer);
    syncPollTimer = null;
  }
}

function startSyncPolling() {
  if (demo || syncPollTimer !== null) return;
  syncPollTimer = setInterval(() => {
    if (!syncVisible()) {
      stopSyncPolling();
      return;
    }
    loadSyncStatus().catch(() => {});
  }, 1500);
}

function updateSyncBanner(status) {
  const pol = status.initial_policy;
  $("sync-initial-badge").textContent = t("sync.initialBadge", { days: pol.window_days, used: pol.used, cap: pol.total_cap });
  const win = status.window || { enabled: false, start_minute: 540, end_minute: 1320 };
  if (!syncWindowDirty) {
    $("sync-window-enabled").checked = !!win.enabled;
    $("sync-window-start").value = minutesToHHMM(win.start_minute);
    $("sync-window-end").value = minutesToHHMM(win.end_minute);
  }
  const errs = status.discovery_errors || [];
  $("sync-errors").hidden = !errs.length;
  const list = status.connectors || [];
  const hasWarn = errs.length > 0 || list.some(c => {
    const health = syncHealth.get(c.id);
    return health?.error || health?.expired || c.state?.circuit_open ||
      ["error", "paused", "account_changed", "account_unverified"].includes(c.state?.last_status);
  });
  $("sync-dot").hidden = !hasWarn;
  $("sync-dot").title = hasWarn ? t("sync.warning") : "";
  $("settings-btn").setAttribute("aria-label", hasWarn ? t("settings") + " · " + t("sync.warning") : t("settings"));
}

function syncCard(c) {
  const st = c.state;
  const caps = new Set(c.capabilities);
  const platform = platformKey(c.platform);
  const name = esc(sourceName(c));
  const placeholder = t(platform === "bilibili" ? "sync.biliPlaceholder" : "sync.detailPlaceholder");
  const button = (op, label, cls = "") =>
    `<button type="button" class="btn ${cls}" data-sync-op="${op}">${esc(t("sync." + label))}</button>`;
  const schemaFields = (c.settings_schema || []).map(f => {
    const label = f.key === "endpoint_port"
      ? t("sync.port")
      : f.key === "sync_mode"
        ? (currentLang === "zh" ? "同步范围" : "Sync Scope")
        : f.key === "playlist_urls"
          ? t("sync.playlistUrlsLabel")
          : displayPath(f.label);
    const val = st.settings?.[f.key] ?? f.default ?? "";
    const attrs = `data-setting-key="${esc(f.key)}" data-setting-type="${esc(f.type)}"`;
    if (f.type === "boolean") {
      return `<label class="sync-toggle"><input type="checkbox" ${attrs} ${val ? "checked" : ""}>${esc(label)}</label>`;
    }
    const syncModeLabels = {
      both: currentLang === "zh" ? "红心点赞 + 书签" : "Likes + Bookmarks",
      likes: currentLang === "zh" ? "仅红心点赞" : "Likes only",
      bookmarks: currentLang === "zh" ? "仅书签" : "Bookmarks only",
    };
    const choiceText = ch => (f.key === "sync_mode" && syncModeLabels[ch]) ? syncModeLabels[ch] : displayPath(ch);
    const fieldPlaceholder = f.key === "playlist_urls" ? t("sync.youtubePlaceholder") : (f.placeholder || "");
    const input = f.choices?.length
      ? `<select ${attrs}>${f.choices.map(ch => `<option value="${esc(ch)}" ${val === ch ? "selected" : ""}>${esc(choiceText(ch))}</option>`).join("")}</select>`
      : f.multiline
        ? `<textarea ${attrs} rows="2" spellcheck="false" placeholder="${esc(fieldPlaceholder)}">${esc(displayPath(val))}</textarea>`
        : `<input ${attrs} ${f.type === "integer" ? `type="number" required min="${esc(f.min ?? "")}" max="${esc(f.max ?? "")}"` : 'type="text"'} value="${esc(displayPath(val))}">`;
    return `<label>${esc(label)}${input}</label>`;
  }).join("");
  const inlineSettings = c.platform === "youtube" && Boolean(schemaFields);
  const detail = caps.has("fetch_detail") && !caps.has("list_favorites");
  return `<article class="sync-card" data-connector-id="${esc(c.id)}">
    <div class="sync-card-head">
      <span class="sync-mark ${platform}">${platformIcon(platform, "plat-lg")}</span>
      <div class="sync-copy">
        <div class="sync-card-title"><strong>${name}</strong><span class="sync-state"></span></div>
        <p class="sync-card-desc"></p>
      </div>
      ${detail ? `<div class="sync-detail-row">
        <input data-detail-input aria-label="${esc(placeholder)}" placeholder="${esc(placeholder)}">
        ${button("import", "import", "primary")}
      </div>` : `<div class="sync-controls">
        ${button("primary", "syncNow", "primary")}
        <label class="sync-toggle"><input type="checkbox" role="switch" data-field="automatic">${esc(t("sync.auto"))}</label>
      </div>`}
    </div>
    ${inlineSettings ? `<div class="sync-inline-config">
      <p class="sync-inline-guide">${esc(t("sync.youtubeGuide"))}</p>
      <div class="sync-inline-settings">${schemaFields}<div class="sync-inline-actions">${button("save", "saveConfig")}</div></div>
    </div>` : ""}
    <div class="sync-issue" role="status" hidden><span></span>${button("retry", "retry")}</div>
    <details>
      <summary>${esc(t("sync.more"))}</summary>
      <div class="sync-card-actions">
        ${caps.has("list_favorites") ? button("history", "historyPreview") : ""}
        ${caps.has("auth") ? button("auth-start", "relogin") : ""}
        ${button("unbind", "unbind", "danger")}
      </div>
      ${schemaFields && !inlineSettings ? `<div class="sync-settings">${schemaFields}${button("save", "saveConfig")}</div>` : ""}
    </details>
  </article>`;
}

function markCardBoundSyncing(card, c) {
  if (c?.state) {
    c.state.enabled = true;
    c.state.owner_bound = true;
  }
  const statusEl = card.querySelector(".sync-state");
  if (statusEl) {
    statusEl.classList.add("connected");
    statusEl.textContent = t("sync.boundSyncing");
  }
  const primary = card.querySelector('[data-sync-op="primary"]');
  if (primary) {
    primary.textContent = t("sync.syncing");
    primary.disabled = true;
  }
  const desc = card.querySelector(".sync-card-desc");
  if (desc) desc.textContent = t("sync.syncing");
}

function patchSyncCardInPlace(card, c) {
  const st = c.state;
  const probe = syncHealth.get(c.id);
  const auth = c.capabilities.includes("auth");
  const connected = st.enabled && (!auth || st.owner_bound);
  const needsLogin = auth && (!connected || probe?.expired);
  const progress = state.syncStatus.progress;
  const syncing = progress?.active && progress.connector_id === c.id;
  const primary = card.querySelector('[data-sync-op="primary"]');
  const status = card.querySelector(".sync-state");
  const desc = card.querySelector(".sync-card-desc");
  status.hidden = desc.hidden = !primary;
  if (primary) {
    primary.dataset.action = needsLogin ? "auth-start" : "sync";
    primary.textContent = t(syncing ? "sync.syncing" : !needsLogin ? "sync.syncNow" :
      c.auth_mode === "cli" ? "sync.authorize" : "sync.authStart");
    primary.disabled = !!syncing;
    const auto = card.querySelector('[data-field="automatic"]');
    const isYt = c.platform === "youtube";
    const ytConfigured = isYt && Boolean(String(st.settings?.playlist_urls || "").trim());
    const ytReady = isYt ? (ytConfigured && !probe?.error) : false;
    auto.parentElement.hidden = isYt ? !ytConfigured : (!connected || needsLogin);
    auto.checked = !!(st.automatic && state.syncStatus.window.enabled);
    status.classList.toggle("connected", isYt ? ytReady : (connected && !needsLogin));
    status.textContent = isYt
      ? t(syncing ? "sync.boundSyncing" : ytReady ? (st.enabled ? "sync.bound" : "sync.youtubeReady") : "sync.youtubeUnconfigured")
      : t(connected && !needsLogin ? (syncing ? "sync.boundSyncing" : "sync.bound") : "sync.unbound");
    const time = st.last_sync_at;
    const when = Date.now() - Date.parse(time) < 60000 ? t("sync.justNow") : dateText(time);
    const summary = st.last_added ? t("sync.syncDone", { n: st.last_added }) : t("sync.upToDate");
    const configuredXScope = st.settings?.sync_mode || "both";
    const effXScope = st.effective_sync_mode || configuredXScope;
    const xDegraded = c.platform === "x" && Boolean(st.partial_warning || (st.effective_sync_mode && st.effective_sync_mode !== configuredXScope));
    const xScopePrefix = c.platform === "x"
      ? (xDegraded ? t("sync.xScopeDegraded", { scope: xSyncScopeLabel(effXScope) }) : xSyncScopeLabel(configuredXScope))
      : "";
    let hint = c.platform === "xiaohongshu"
      ? t("sync.xhsHint")
      : c.platform === "github"
        ? t("sync.githubHint")
        : c.platform === "youtube"
          ? t("sync.youtubeHint")
          : c.platform === "x"
            ? t("sync.xHint", { scope: xSyncScopeLabel(configuredXScope) })
            : t("sync.hint");
    if (syncing) {
      hint = progress.message || t("sync.syncing");
    } else if (connected && !needsLogin && time && st.initialized && st.last_status === "ok") {
      hint = c.platform === "x"
        ? `${xScopePrefix} · ${summary} · ${when}`
        : c.platform === "github"
          ? `${t("sync.githubHint")} · ${summary} · ${when}`
          : c.platform === "youtube"
            ? `${t("sync.youtubeHint")} · ${summary} · ${when}`
            : summary + " · " + when;
    } else if (connected && auto.checked && !state.syncStatus.in_window) {
      hint = t("sync.scheduled", {time: minutesToHHMM(state.syncStatus.window.start_minute)});
    }
    desc.textContent = displayPath(hint);
  }
  const warning = probe?.error || (st.last_status === "account_changed" ? t("sync.changed") :
    probe?.expired || st.last_status === "account_unverified" ? t("sync.expired") :
    st.circuit_open || st.last_status === "paused" ? t("sync.paused") :
    st.enabled && st.last_status === "error"
      ? (c.platform === "x" && /仅支持书签|红心点赞/.test(st.last_message || "")
          ? st.last_message
          : c.platform === "youtube" && st.last_message
            ? st.last_message
            : t("sync.error"))
      : (typeof st.auth_expires_in_sec === "number" && st.auth_expires_in_sec <= 0
          ? t("sync.tokenExpiredNow")
          : (typeof st.auth_expires_in_sec === "number" && st.auth_expires_in_sec > 0 && st.auth_expires_in_sec < 21600
              ? (st.auth_expires_in_sec >= 3600
                  ? t("sync.tokenExpiresIn", { h: Math.floor(st.auth_expires_in_sec / 3600), m: Math.floor((st.auth_expires_in_sec % 3600) / 60) })
                  : t("sync.tokenExpiresSoon", { m: Math.max(1, Math.floor(st.auth_expires_in_sec / 60)) }))
              : (st.partial_warning || ""))));
  const issue = card.querySelector(".sync-issue");
  issue.hidden = !warning;
  issue.querySelector("span").textContent = warning;
  issue.querySelector("button").hidden = !probe?.error;
  const more = card.querySelector("details");
  const manageable = st.owner_bound || (connected && !!primary);
  const hasMoreSettings = Boolean(c.settings_schema?.length) && c.platform !== "youtube";
  more.hidden = !manageable && !hasMoreSettings;
  more.querySelector(".sync-card-actions").hidden = !manageable;
  if (more.hidden) more.open = false;
  if (!syncDirtyCards.has(c.id)) {
    for (const el of card.querySelectorAll("[data-setting-key]")) {
      const val = st.settings?.[el.dataset.settingKey];
      if (val === undefined || el === document.activeElement) continue;
      if (el.type === "checkbox") el.checked = !!val;
      else el.value = (el.type === "text" || el.tagName === "TEXTAREA") ? displayPath(val) : String(val);
    }
  }
}

function renderSyncStatus(status) {
  if (!status?.initial_policy) return;
  state.syncStatus = status;
  updateSyncBanner(status);
  $("sync-dir-path").textContent = displayPath(status.connectors_dir);
  $("sync-empty").hidden = !!status.connectors.length;
  const container = $("sync-connector-list");
  const list = [...status.connectors].sort((a, b) =>
    Number(b.capabilities.includes("list_favorites")) - Number(a.capabilities.includes("list_favorites")));
  const cards = new Map([...container.children].map(card => [card.dataset.connectorId, card]));
  for (const c of list) {
    if ((!c.state.enabled || c.state.last_status === "account_changed") &&
        activeHistoryPreview?.connector_id === c.id) clearHistoryPreview();
    let card = cards.get(c.id);
    if (!card) {
      container.insertAdjacentHTML("beforeend", syncCard(c));
      card = container.lastElementChild;
    }
    cards.delete(c.id);
    if (!syncBusy.has(c.id)) {
      patchSyncCardInPlace(card, c);
    } else {
      const auth = c.capabilities.includes("auth");
      const boundNow = c.state.enabled && (!auth || c.state.owner_bound);
      const isSyncing = status.progress?.active && status.progress.connector_id === c.id;
      if (boundNow) {
        const statusEl = card.querySelector(".sync-state");
        if (statusEl) {
          statusEl.classList.add("connected");
          statusEl.textContent = t(isSyncing ? "sync.boundSyncing" : "sync.bound");
        }
      }
      if (isSyncing) {
        const desc = card.querySelector(".sync-card-desc");
        if (desc) desc.textContent = displayPath(status.progress.message || t("sync.syncing"));
        const primary = card.querySelector('[data-sync-op="primary"]');
        if (primary) {
          primary.textContent = t("sync.syncing");
          primary.disabled = true;
        }
      }
    }
  }
  for (const [id, card] of cards) {
    if (!syncDetailInputsDirty.has(id) && !syncDirtyCards.has(id) && !syncBusy.has(id)) card.remove();
  }
}

async function loadSyncStatus() {
  if (demo) return;
  const revision = ++syncRevision;
  const status = await api("/api/sync/status");
  if (revision !== syncRevision) return;
  const previous = state.syncStatus?.connectors;
  const prevProg = state.syncStatus?.progress;
  renderSyncStatus(status);
  const progAdded = status.progress?.active && status.progress.added > (prevProg?.added || 0);
  if (progAdded || (previous && status.connectors.some(c => c.state.last_sync_at &&
      previous.find(p => p.id === c.id)?.state.last_sync_at !== c.state.last_sync_at))) await refresh();
}

function renderHistoryPreview(preview) {
  activeHistoryPreview = preview;
  $("sync-history-box").hidden = false;
  $("sync-history-summary").textContent = t("sync.historySummary", {
    total: preview.total || 0,
    fresh: preview.new_count || 0,
    dup: preview.duplicate_count || 0,
  });
  const rows = preview.items || [];
  $("sync-history-list").innerHTML = rows.map(it =>
    `<label class="sync-history-row ${it.is_duplicate ? "dup" : ""}">
      <input type="checkbox" value="${esc(it.work_key)}" ${it.is_duplicate ? "disabled" : "checked"}>
      <div><strong>${esc(it.title)}</strong><small>${esc(it.author || sourceLabel(it.platform))}${it.collected_at ? " · " + esc(dateText(it.collected_at)) : ""}${it.is_duplicate ? " · ✓" : ""}</small></div>
    </label>`
  ).join("");
  $("sync-history-confirm").disabled = !(preview.new_count > 0);
  const nextBtn = $("sync-history-next");
  if (nextBtn) nextBtn.disabled = !preview.has_more;
  $("sync-history-box").scrollIntoView?.({block:"nearest"});
}

function clearHistoryPreview() {
  activeHistoryPreview = null;
  const box = $("sync-history-box");
  if (box) box.hidden = true;
  const list = $("sync-history-list");
  if (list) list.innerHTML = "";
  const btn = $("sync-history-confirm");
  if (btn) btn.disabled = true;
}

function isPreviewInvalidError(err) {
  const code = String(err?.code || "").toLowerCase();
  return err?.status === 409 || code === "account_changed" || code === "account_unverified" || code === "preview_expired";
}

async function setAutomatic(id, automatic) {
  const win = state.syncStatus.window;
  if (automatic && !win.enabled) {
    const schedule = {...win, enabled:true};
    if (!state.syncStatus.window_configured) schedule.automatic_only = true;
    await write("/api/sync/window", schedule, "PATCH");
  }
  await syncRequest(id, "config", automatic ? {automatic, enabled:true, consent_acked:true} : {automatic});
}

function showAuthorization(c, result) {
  const qrUrl = result.qr_data_url;
  const safeQr = typeof qrUrl === "string" && /^data:image\/(?:png|jpeg);base64,[A-Za-z0-9+/=]+$/i.test(qrUrl) ? qrUrl : "";
  const slot = $("sync-auth-image");
  slot.replaceChildren();
  if (safeQr) {
    const img = document.createElement("img");
    img.alt = t("sync.authStart");
    img.src = safeQr;
    slot.append(img);
  }
  slot.hidden = !safeQr;
  $("sync-auth-title").textContent = sourceName(c);
  $("sync-auth-hint").textContent = t(safeQr ? "sync.scan" : "sync.approve", {platform:sourceName(c)});
  $("sync-auth-confirm").textContent = t(safeQr ? "sync.authPoll" : "sync.confirm");
  $("sync-auth").dataset.connectorId = c.id;
  show("sync-auth");
}

async function finishAuthorization(c) {
  const result = await syncRequest(c.id, "auth/poll");
  if (!result.ready || !result.owner_bound) {
    if ($("sync-auth").open) $("sync-auth-hint").textContent = t("sync.pending");
    else showToast(t("sync.pending"));
    return false;
  }
  if ($("sync-auth").open) $("sync-auth").close();
  syncHealth.delete(c.id);
  if (!c.state.owner_bound && c.capabilities.includes("list_favorites") &&
      (!state.syncStatus.window_configured || state.syncStatus.window.enabled)) {
    await setAutomatic(c.id, true);
  }
  showToast(t("sync.bound"));
  return true;
}

async function runSyncAction(card, op, trigger) {
  const id = card.dataset.connectorId;
  const c = state.syncStatus.connectors.find(item => item.id === id);
  if (!c || syncBusy.has(id)) return;
  if (op === "unbind") {
    confirmAction(t("sync.unbind"), t("sync.unbindConfirm"), () => runSyncAction(card, "disconnect", trigger));
    return;
  }
  const input = card.querySelector("[data-detail-input]");
  const url = input?.value.trim();
  if (op === "import" && !url) {
    input.focus();
    return showToast(t("toast.enterUrl"));
  }
  const controls = [...card.querySelectorAll("button,input,select,textarea")];
  if (op === "auth-poll") controls.push(trigger);
  const caption = trigger.textContent;
  const collectSettings = () => {
    const out = {};
    for (const el of card.querySelectorAll("[data-setting-key]")) {
      if (!el.reportValidity()) return null;
      const key = el.dataset.settingKey;
      const original = c.state.settings?.[key] ?? c.settings_schema?.find(f => f.key === key)?.default ?? "";
      out[key] = el.type === "checkbox" ? el.checked :
        el.dataset.settingType === "integer" ? Number(el.value) : fieldValue(el, original);
    }
    return out;
  };
  syncBusy.add(id);
  for (const el of controls) el.disabled = true;
  if (trigger.tagName === "BUTTON") trigger.textContent = t(op === "sync" ? "sync.syncing" : "sync.busy");
  try {
    const request = (action, body) => syncRequest(id, action, body);
    if (["auth-start", "sync", "import", "history"].includes(op)) {
      syncHealth.delete(id);
      const cfgBody = {enabled:true, consent_acked:true};
      if (op === "sync" && syncDirtyCards.has(id)) {
        const dirtySettings = collectSettings();
        if (dirtySettings === null) return;
        cfgBody.settings = dirtySettings;
      }
      await request("config", cfgBody);
      if (cfgBody.settings) syncDirtyCards.delete(id);
    }
    if (op === "retry") {
      await probeSource(c);
    } else if (op === "automatic") {
      await setAutomatic(id, trigger.checked);
    } else if (op === "save") {
      const settings = collectSettings();
      if (settings === null) return;
      const savePayload = c.platform === "youtube" && String(settings.playlist_urls || "").trim()
        ? {enabled: true, settings}
        : {settings};
      await request("config", savePayload);
      syncDirtyCards.delete(id);
      showToast(t("saved"));
      await probeSource(c);
    } else if (op === "auth-start") {
      const result = await request("auth/start");
      if (!syncVisible()) return;
      if (result.ready) {
        const ok = await finishAuthorization(c);
        if (ok && c.capabilities.includes("list_favorites")) {
          markCardBoundSyncing(card, c);
          if (trigger.tagName === "BUTTON") trigger.textContent = t("sync.syncing");
          const syncRes = await request("sync");
          showToast(syncRes.added ? t("sync.syncDone", {n:syncRes.added}) : t("sync.upToDate"));
          await refresh();
        }
      } else {
        showAuthorization(c, result);
      }
    } else if (op === "auth-poll") {
      const ok = await finishAuthorization(c);
      if (ok && c.capabilities.includes("list_favorites")) {
        markCardBoundSyncing(card, c);
        const syncRes = await request("sync");
        showToast(syncRes.added ? t("sync.syncDone", {n:syncRes.added}) : t("sync.upToDate"));
        await refresh();
      }
    } else if (op === "sync") {
      reportAppAction("iclip_sync_trigger", activeModule(state.view), {
        target_id: `connector:${id}`,
        meta: {
          platform: platformKey(c.platform),
          kind: "connector_sync",
          subview: "settings_sync",
        },
      });
      const result = await request("sync");
      showToast(result.added ? t("sync.syncDone", {n:result.added}) : t("sync.upToDate"));
      await refresh();
    } else if (op === "history") {
      renderHistoryPreview(await request("history/preview", {}));
    } else if (op === "import") {
      const preview = await request("detail/preview", {url});
      const result = await request("detail/confirm", {preview_token:preview.preview_token});
      input.value = "";
      syncDetailInputsDirty.delete(id);
      showToast(t(result.created ? "sync.detailSaved" : "sync.detailDuplicate"));
      if (result.created) await refresh();
    } else if (op === "disconnect") {
      await request("config", {enabled:false, consent_acked:false});
      await request("unbind");
      syncHealth.delete(id);
      card.querySelector("details").open = false;
      if (activeHistoryPreview?.connector_id === id) clearHistoryPreview();
    }
  } catch (err) {
    if (isPreviewInvalidError(err) && activeHistoryPreview?.connector_id === id) clearHistoryPreview();
    if (["AUTH_REQUIRED", "AUTH_EXPIRED"].includes(err.code)) syncHealth.set(id, {expired:true});
    const message = op === "save"
      ? (c?.platform === "youtube" && err.message ? syncError(err, c) : t("sync.settingsError"))
      : syncError(err, c);
    if (["XHS_OFFLINE", "CLI_MISSING", "OFFLINE"].includes(err.code)) syncHealth.set(id, {error:message});
    showToast(message, 5000);
  } finally {
    if (trigger.tagName === "BUTTON") trigger.textContent = caption;
    for (const el of controls) el.disabled = false;
    syncBusy.delete(id);
    renderSyncStatus(state.syncStatus);
    await loadSyncStatus().catch(() => showToast(t("sync.error")));
  }
}

function setupSync() {
  if (demo) {
    $("sync-advanced").hidden = true;
    $("sync-empty").hidden = false;
    $("sync-empty").dataset.i18n = "sync.demo";
    $("sync-empty").textContent = t("sync.demo");
  }
  on("settings-btn", "click", () => openSettings("sync"));
  const tabs = [...$("settings-tabs").children].filter(tab => !tab.hidden);
  tabs.forEach((tab, index) => {
    on(tab.id, "click", () => openSettings(tab.id.slice(4)));
    tab.addEventListener("keydown", event => {
      const next = {ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: tabs.length - 1}[event.key];
      if (next === undefined) return;
      event.preventDefault();
      tabs[(next + tabs.length) % tabs.length].click();
    });
  });
  $("settings-dialog").addEventListener("close", () => {
    // A native menu command can reopen the dialog before its queued close event.
    if ($("settings-dialog").open) return;
    for (const el of $("settings-dialog").querySelectorAll("details")) el.open = false;
    $("import-file").value = "";
    if (demo) return;
    stopSyncPolling();
    syncDirtyCards.clear();
    syncDetailInputsDirty.clear();
    syncWindowDirty = false;
    clearHistoryPreview();
  });
  if (demo) return;
  on("sync-refresh-btn", "click", () => loadSyncStatus().catch(() => showToast(t("sync.error"))));
  on("sync-copy-dir", "click", () => copyText(t("sync.directory"), state.syncStatus?.connectors_dir || "", "", true));
  $("sync-auth").addEventListener("close", () => {
    $("sync-auth-image").replaceChildren();
    delete $("sync-auth").dataset.connectorId;
  });
  on("sync-auth-confirm", "click", () => {
    const card = [...$("sync-connector-list").children].find(el => el.dataset.connectorId === $("sync-auth").dataset.connectorId);
    if (card) return runSyncAction(card, "auth-poll", $("sync-auth-confirm"));
  });
  $("sync-history-close").onclick = $("sync-history-cancel").onclick = clearHistoryPreview;
  on("sync-history-list", "change", () => {
    $("sync-history-confirm").disabled = !$("sync-history-list").querySelector("input:checked");
  });
  for (const action of ["next", "reset", "confirm"]) {
    on("sync-history-" + action, "click", async () => {
      if (!activeHistoryPreview) return;
      const {connector_id:id, preview_token} = activeHistoryPreview;
      const buttons = $("sync-history-box").querySelectorAll(".form-footer button");
      for (const btn of buttons) btn.disabled = true;
      try {
        if (action === "confirm") {
          const selected_keys = [...$("sync-history-list").querySelectorAll("input:checked")].map(el => el.value);
          const res = await syncRequest(id, "history/confirm", {preview_token, selected_keys});
          clearHistoryPreview();
          showToast(t("sync.historyDone", { n: res.added || 0 }));
          await refresh();
        } else {
          const preview = await syncRequest(id, "history/preview",
            action === "next" ? {prev_preview_token:preview_token} : {reset_cursor:true});
          if (activeHistoryPreview?.preview_token === preview_token) renderHistoryPreview(preview);
        }
      } catch (err) {
        if (isPreviewInvalidError(err)) clearHistoryPreview();
        showToast(syncError(err));
      } finally {
        for (const btn of buttons) btn.disabled = false;
        $("sync-history-confirm").disabled = !$("sync-history-list").querySelector("input:checked");
        $("sync-history-next").disabled = !activeHistoryPreview?.has_more;
      }
    });
  }
  for (const wid of ["sync-window-enabled", "sync-window-start", "sync-window-end"]) {
    $(wid).addEventListener("input", () => { syncWindowDirty = true; });
    $(wid).addEventListener("change", () => { syncWindowDirty = true; });
  }
  $("sync-window-form").onsubmit = async e => {
    e.preventDefault();
    const start_minute = hhmmToMinutes($("sync-window-start").value);
    const end_minute = hhmmToMinutes($("sync-window-end").value);
    if (start_minute === null || end_minute === null || start_minute === end_minute) {
      showToast(t("sync.windowHint"));
      return;
    }
    try {
      await write("/api/sync/window", { enabled: $("sync-window-enabled").checked, start_minute, end_minute }, "PATCH");
      syncWindowDirty = false;
      showToast(t("sync.windowSaved"));
      await loadSyncStatus();
    } catch { showToast(t("sync.settingsError")); }
  };
  const list = $("sync-connector-list");
  list.addEventListener("input", e => {
    const id = e.target.closest("[data-connector-id]")?.dataset.connectorId;
    if (e.target.matches("[data-detail-input]")) {
      if (e.target.value) syncDetailInputsDirty.add(id);
      else syncDetailInputsDirty.delete(id);
    } else if (e.target.matches("[data-setting-key]")) syncDirtyCards.add(id);
  });
  on("sync-connector-list", "change", e => {
    if (e.target.matches('[data-field="automatic"]')) {
      return runSyncAction(e.target.closest("[data-connector-id]"), "automatic", e.target);
    }
  });
  list.addEventListener("keydown", e => {
    if (!e.isComposing && e.key === "Enter" && e.target.matches("[data-detail-input]")) {
      e.preventDefault();
      e.target.parentElement.querySelector("button").click();
    }
  });
  on("sync-connector-list", "click", e => {
    const btn = e.target.closest("button[data-sync-op]");
    if (btn) return runSyncAction(btn.closest("[data-connector-id]"), btn.dataset.action || btn.dataset.syncOp, btn);
  });
}

// --- Three-Layer Knowledge Board (LOD 0 / 1 / 2 + Physically Separated <hint>) ---
let layersRecallTimer = null;
let layersRecallSeq = 0;
let layersSliceSeq = 0;

function formatHintActionLabel(hint) {
  const act = String(hint?.action || "");
  const p = hint?.params || {};
  if (act === "read_item_slice") {
    const view = p.view || "outline";
    const range = view === "outline" ? "" : ` L${p.line_start || 1}-${p.line_end || 200}`;
    return `${t("layers.runHint")}: read_item_slice(#${p.id}, ${view}${range})`;
  }
  if (act === "recall_for_task") {
    const off = Number(p.offset || 0);
    return `${t("layers.runHint")}: recall_for_task(${p.goal || "research"}${off ? `, offset=${off}` : ""})`;
  }
  if (act === "get_action_queue") {
    return `${t("layers.runHint")}: get_action_queue(${p.status || "active"})`;
  }
  if (act === "scan_actionable_items") {
    return `${t("layers.runHint")}: scan_actionable_items()`;
  }
  if (act === "run_action_item" && p.action_id) {
    return `${t("layers.runHint")}: run_action_item(#${p.action_id}${p.confirm ? ", confirm=true" : ""})`;
  }
  return `${t("layers.runHint")}: ${act || "get_library_head"}()`;
}

function renderActionBadge(b) {
  if (!b || !b.status) return "";
  const kind = String(b.kind || "prompt");
  const st = String(b.status || "");
  const isConfirm = st === "needs_confirm" || b.risk_level === "requires_confirm";
  let cls = "is-detected";
  let labelKey = "push.listBadge.promptDetected";
  if (isConfirm && st !== "ready") {
    cls = "is-confirm";
    labelKey = kind === "skill" ? "push.listBadge.skillConfirm" : "push.listBadge.riskConfirm";
  } else if (st === "ready") {
    cls = "is-safe";
    labelKey = kind === "skill" ? "push.listBadge.skillReady" : "push.listBadge.promptReady";
  } else if (kind === "skill") {
    cls = "is-confirm";
    labelKey = "push.listBadge.skillConfirm";
  }
  const countSuffix = Number(b.count || 1) > 1 ? ` · ${Number(b.count)}` : "";
  return `<span class="badge push-list-badge ${cls}" data-action-badge="${esc(kind)}:${esc(st)}">${esc(t(labelKey) + countSuffix)}</span>`;
}

function findPushActionById(actionId) {
  const id = Number(actionId);
  if (!id) return null;
  const fromItem = (state.activeItem?.actions || []).find(x => Number(x.id) === id);
  if (fromItem) return fromItem;
  return (state.pushActions.queue?.data?.actions || []).find(x => Number(x.id) === id) || null;
}

// Single shared Push Action card renderer reused by both the global Push Action Inbox
// and the in-video reader embedded Push section (zero duplicated card markup).
function renderPushActionCard(a, { compact = false, showSourceRow = true, allowSaveToNote = false } = {}) {
  const pa = state.pushActions;
  const isSafe = a.risk_level === "safe_text";
  const isBusy = !!pa.busyIds[a.id];
  const pre = a.safety_precheck || {};
  const findings = Array.isArray(pre.findings) ? pre.findings : [];
  const extUrls = Array.isArray(pre.external_urls) ? pre.external_urls : [];
  const signalsHtml = (a.probe_signals || []).map(sig => `<span class="lod-tag is-reason">${esc(sig)}</span>`).join("");
  const statusLabel = t("push.status." + a.status) || a.status;
  const kindLabel = a.kind === "skill"
    ? t("push.kindSkill")
    : (isSafe ? t("push.kindPrompt") : t("push.kindBlockedPrompt"));
  const modelLabel = a.run_model === "host_ready" ? t("push.modelHost") : (a.run_model || "");
  const draftCtx = pa.ctxDrafts[a.id] !== undefined ? pa.ctxDrafts[a.id] : (a.user_context || "");
  const errHtml = a.error_message ? `<p class="push-error-note">${esc(a.error_message)}</p>` : "";
  const compactCls = compact ? " is-compact" : "";
  const sourceRowHtml = showSourceRow
    ? `<div class="push-source-row">
        <button type="button" class="push-source-btn" data-lod-open-reader-push="${a.item_id}">
          ${platformIcon(a.item_platform, "plat-sm")}
          <span>${esc(a.title || a.item_title)}</span>
        </button>
        <button type="button" class="btn small" data-lod-open-reader-push="${a.item_id}">${esc(t("push.sourceItem"))}</button>
      </div>`
    : "";
  const saveNoteBtn = allowSaveToNote
    ? `<button type="button" class="btn small" data-push-append-note="${a.id}" ${isBusy ? "disabled" : ""}>${esc(t("push.saveToNoteBtn"))}</button>`
    : "";

  if (isSafe) {
    const hasOutput = !!String(a.run_output_md || "").trim();
    const isHostMode = !hasOutput || a.run_model === "host_ready";
    return `<article class="push-card is-safe${compactCls}" data-push-card-id="${a.id}" data-push-risk="safe_text" data-push-status-val="${esc(a.status)}">
      <div class="push-card-head">
        <div class="push-card-badges">
          <span class="push-risk-pill is-safe">${icon("shield")}<span>${esc(t("push.badgeSafe"))}</span></span>
          <span class="lod-tag is-asset">${esc(kindLabel)}</span>
          <span class="push-status-pill is-${esc(a.status)}">${esc(statusLabel)}</span>
          ${modelLabel ? `<span class="lod-tag">${esc(modelLabel)}</span>` : ""}
        </div>
        <span class="lod-score-badge">${esc(String(a.probe_score ?? 0))}</span>
      </div>
      ${sourceRowHtml}
      ${signalsHtml ? `<div class="lod-card-badges">${signalsHtml}</div>` : ""}
      <details class="push-details">
        <summary>${esc(t("push.tplSummary"))}</summary>
        <pre class="push-code">${esc(a.extracted_payload || "")}</pre>
        <div class="push-details-actions">
          <button type="button" class="btn small" data-push-copy-tpl="${a.id}">${esc(t("push.copyTpl"))}</button>
        </div>
      </details>
      ${hasOutput ? `<div class="push-preview">
        <div class="push-preview-head">
          <strong>${esc(t("push.previewTitle"))}</strong>
          ${isHostMode ? `<button type="button" class="btn small primary" data-push-copy-host="${a.id}">${esc(t("push.copyHost"))}</button>` : `<button type="button" class="btn small" data-push-copy-tpl="${a.id}">${esc(t("push.copyTpl"))}</button>`}
        </div>
        <div class="push-preview-body">${renderSafeMarkdown(a.run_output_md)}</div>
      </div>` : `<div class="push-preview-actions"><button type="button" class="btn small primary" data-push-copy-host="${a.id}">${esc(t("push.copyHost"))}</button></div>`}
      ${errHtml}
      <div class="push-actions-bar">
        <input type="text" class="push-context-input" data-push-ctx-input="${a.id}" value="${esc(draftCtx)}" placeholder="${esc(t("push.ctxPlaceholder"))}" autocomplete="off">
        <button type="button" class="btn small primary" data-push-run="${a.id}" ${isBusy ? "disabled" : ""}>${esc(hasOutput ? t("push.rerunBtn") : t("push.runBtn"))}</button>
        ${a.status !== "approved" ? `<button type="button" class="btn small" data-push-set-status="approved" data-push-id="${a.id}" ${isBusy ? "disabled" : ""}>${esc(t("push.approveBtn"))}</button>` : ""}
        ${saveNoteBtn}
        ${a.status !== "dismissed" ? `<button type="button" class="btn small" data-push-set-status="dismissed" data-push-id="${a.id}" ${isBusy ? "disabled" : ""}>${esc(t("push.dismissBtn"))}</button>` : ""}
      </div>
    </article>`;
  }

  // Yellow / Amber Needs-Confirm Card (Skill / Script / Risk-blocked Prompt)
  const findingsHtml = findings.length
    ? `<ul class="push-findings-list">${findings.map(f =>
        `<li><span class="push-cat-tag">${esc(t("push.cat." + f.category) || f.category)}</span><strong>${esc(f.rule || "")}</strong> <code>${esc(f.match || "")}</code></li>`
      ).join("")}</ul>`
    : "";
  const urlsHtml = extUrls.length
    ? `<div class="push-ext-urls"><span>${esc(t("push.extUrls"))}:</span> ${extUrls.map(u => `<code>${esc(u)}</code>`).join(" ")}</div>`
    : "";
  const hasGuide = !!String(a.run_output_md || "").trim();

  return `<article class="push-card is-confirm${compactCls}" data-push-card-id="${a.id}" data-push-risk="requires_confirm" data-push-status-val="${esc(a.status)}">
    <div class="push-card-head">
      <div class="push-card-badges">
        <span class="push-risk-pill is-confirm">${icon("shield")}<span>${esc(t("push.badgeConfirm"))}</span></span>
        <span class="lod-tag is-ad">${esc(kindLabel)}</span>
        <span class="push-status-pill is-${esc(a.status)}">${esc(statusLabel)}</span>
      </div>
      <span class="lod-score-badge">${esc(String(a.probe_score ?? 0))}</span>
    </div>
    ${sourceRowHtml}
    ${signalsHtml ? `<div class="lod-card-badges">${signalsHtml}</div>` : ""}
    <div class="push-safety-box" data-push-safety-box="${a.id}">
      <strong>${esc(t("push.safetyTitle"))}</strong>
      <p>${esc(pre.summary || "")}</p>
      ${findingsHtml}
      ${urlsHtml}
    </div>
    <details class="push-details">
      <summary>${esc(t("push.skillSnippet"))}</summary>
      <pre class="push-code">${esc(a.extracted_payload || "")}</pre>
    </details>
    ${hasGuide ? `<div class="push-preview">
      <div class="push-preview-head"><strong>${esc(t("push.guideTitle"))}</strong></div>
      <div class="push-preview-body">${renderSafeMarkdown(a.run_output_md)}</div>
    </div>` : ""}
    ${errHtml}
    <div class="push-actions-bar">
      <button type="button" class="btn small primary" data-push-confirm-run="${a.id}" ${isBusy ? "disabled" : ""}>${esc(t("push.confirmGuideBtn"))}</button>
      <button type="button" class="btn small" data-push-copy-steps="${a.id}">${esc(t("push.copyStepsBtn"))}</button>
      ${hasGuide && a.status !== "approved" ? `<button type="button" class="btn small" data-push-set-status="approved" data-push-id="${a.id}" ${isBusy ? "disabled" : ""}>${esc(t("push.approveBtn"))}</button>` : ""}
      ${saveNoteBtn}
      ${a.status !== "dismissed" ? `<button type="button" class="btn small" data-push-set-status="dismissed" data-push-id="${a.id}" ${isBusy ? "disabled" : ""}>${esc(t("push.dismissBtn"))}</button>` : ""}
    </div>
  </article>`;
}

function renderItemPushActions(x) {
  if (!x || x.deleted_at || x.is_favorite === 0) return "";
  const actions = Array.isArray(x.actions) ? x.actions.filter(a => a && a.status !== "dismissed") : [];
  const probing = state.itemBusy.has("probe-actions:" + x.id);
  if (!actions.length) return "";
  const badge = renderActionBadge(x.action_badge || actions[0]);
  return `<details id="reader-push-actions" data-pf-push-actions>
    <summary>${badge || esc(t("push.inVideoTitle"))}</summary>
    <div class="pf-push-cards">${actions.map(a => renderPushActionCard(a, { compact: true, showSourceRow: false, allowSaveToNote: true })).join("")}</div>
    <button type="button" class="btn small" data-reader-action="probe-actions" ${probing ? "disabled" : ""}>${esc(t(probing ? "push.inVideoProbing" : "push.inVideoReprobe"))}</button>
  </details>`;
}

function renderPushInbox() {
  const pa = state.pushActions;
  const env = pa.queue;
  const qd = env?.data || null;
  const counts = qd?.counts || state.layers.head?.data?.action_queue || {
    ready_prompts: 0, needs_confirm_count: 0, detected_count: 0, total_pending: 0,
  };
  const actions = qd?.actions || [];
  const hints = env?.hints || [];
  const meta = env?.meta || {};

  const filterTabs = [
    ["all", t("push.filterAll")],
    ["ready", t("push.filterReady")],
    ["needs_confirm", t("push.filterConfirm")],
    ["handled", t("push.filterHandled")],
  ].map(([val, label]) =>
    `<button type="button" class="lod-goal-tab" data-push-filter="${val}" aria-pressed="${pa.filter === val}">${esc(label)}</button>`
  ).join("");

  const hintsRowsHtml = hints.map((h, idx) => `<div class="lod-hint-row" data-push-hint-row="${idx}">
    <span class="lod-hint-text">${esc(h.text || "")}</span>
    <button type="button" class="btn small primary lod-hint-exec" data-push-hint-idx="${idx}">${esc(formatHintActionLabel(h))}</button>
  </div>`).join("");

  const hintsRailHtml = hints.length ? `<section id="push-hints-rail" class="lod-hints-rail" data-push-hints-rail aria-label="Action inbox hints">
    <div class="lod-hints-head">
      <span class="lod-isolation-badge">${icon("shield")}<span>${esc(t("layers.hintsBadge"))}</span></span>
      <span class="lod-token-pill">~${Number(meta.estimated_tokens || 0)} tokens</span>
    </div>
    <div class="lod-hints-list">${hintsRowsHtml}</div>
  </section>` : "";

  const cardsHtml = pa.loading && !actions.length
    ? `<div class="lod-panel"><div class="lod-slice-empty">${esc(t("sync.busy"))}</div></div>`
    : (!actions.length
      ? `<div class="lod-panel"><div class="lod-slice-empty" id="push-empty-state">${esc(t("push.empty"))}</div></div>`
      : actions.map(a => renderPushActionCard(a, { compact: false, showSourceRow: true, allowSaveToNote: false })).join(""));

  return `
    <section class="lod-panel push-toolbar-panel" id="push-inbox-panel">
      <div class="lod-panel-head">
        <div class="lod-title-group">
          <span class="lod-tier-badge is-push">推 · PUSH</span>
          <h2 class="lod-panel-title">${esc(t("push.title"))}</h2>
        </div>
        <button type="button" class="btn small primary" id="push-scan-btn" data-push-action="scan" ${pa.scanning ? "disabled" : ""}>
          ${icon("sparkle")}<span>${esc(pa.scanning ? t("push.scanning") : t("push.scanBtn"))}</span>
        </button>
      </div>
      <p class="push-subtitle">${esc(t("push.subtitle"))}</p>
      <div class="push-toolbar-row">
        <div class="lod-backlog-row">
          <span class="lod-backlog-chip is-safe-chip">${esc(t("push.statReady"))} <strong id="push-stat-ready">${Number(counts.ready_prompts || 0)}</strong></span>
          <span class="lod-backlog-chip is-confirm-chip">${esc(t("push.statConfirm"))} <strong id="push-stat-confirm">${Number(counts.needs_confirm_count || 0)}</strong></span>
          <span class="lod-backlog-chip">${esc(t("push.statDetected"))} <strong>${Number(counts.detected_count || 0)}</strong></span>
        </div>
        <div class="lod-goal-tabs" role="group" aria-label="Action filters">${filterTabs}</div>
      </div>
    </section>
    ${hintsRailHtml}
    <div class="push-cards-list" id="push-cards-list">${cardsHtml}</div>
  `;
}

function renderLayersBoard() {
  const box = $("layers-board");
  if (!box || state.view !== "layers") return;
  const activeEl = document.activeElement;
  const hadTopicFocus = activeEl?.id === "lod-topic-input";
  const topicSelStart = hadTopicFocus ? activeEl.selectionStart : null;
  const topicSelEnd = hadTopicFocus ? activeEl.selectionEnd : null;
  const hadCtxFocusId = activeEl?.dataset?.pushCtxInput || null;
  const ctxSelStart = hadCtxFocusId ? activeEl.selectionStart : null;
  const ctxSelEnd = hadCtxFocusId ? activeEl.selectionEnd : null;

  const ls = state.layers;
  const headEnv = ls.head;
  const hd = headEnv?.data || null;
  const hMeta = headEnv?.meta || {};
  const recallEnv = ls.recall;
  const rd = recallEnv?.data || null;
  const rMeta = recallEnv?.meta || {};
  const sliceEnv = ls.slice;
  const sd = sliceEnv?.data || null;
  const sMeta = sliceEnv?.meta || {};

  const aqCounts = state.pushActions.queue?.data?.counts || hd?.action_queue || {};
  const pendingPush = Number(aqCounts.ready_prompts || 0) + Number(aqCounts.needs_confirm_count || 0) + Number(aqCounts.detected_count || 0);
  const subviewSwitcherHtml = `<div class="layers-subview-bar" role="tablist" aria-label="Layers mode">
    <div class="lod-goal-tabs">
      <button type="button" class="lod-goal-tab" data-lod-subview="board" aria-pressed="${ls.subview !== "inbox"}">${esc(t("layers.subviewBoard"))}</button>
      <button type="button" class="lod-goal-tab" data-lod-subview="inbox" aria-pressed="${ls.subview === "inbox"}">${esc(t("layers.subviewInbox"))}${pendingPush > 0 ? ` <span class="push-nav-count">${pendingPush}</span>` : ""}</button>
    </div>
  </div>`;

  if (ls.subview === "inbox") {
    box.innerHTML = `${subviewSwitcherHtml}${renderPushInbox()}`;
    if (hadCtxFocusId) {
      const inp = box.querySelector(`[data-push-ctx-input="${hadCtxFocusId}"]`);
      if (inp) {
        inp.focus();
        if (ctxSelStart !== null && ctxSelEnd !== null) {
          try { inp.setSelectionRange(ctxSelStart, ctxSelEnd); } catch { /* ignore */ }
        }
      }
    }
    return;
  }

  // LOD 0: Global HEAD Dashboard
  let lod0Html = "";
  if (!hd) {
    lod0Html = `<section class="lod-panel" data-lod-zone="0"><div class="lod-slice-empty">${esc(t("sync.busy"))}</div></section>`;
  } else {
    const total = Math.max(1, Number(hd.funnel?.total || 0));
    const funnelRows = [
      ["total", hd.funnel?.total || 0],
      ["transcript", hd.funnel?.with_transcript || 0],
      ["structured", hd.funnel?.with_structured || 0],
      ["teardown", hd.funnel?.with_teardown_or_storyboard || 0],
      ["judgment", hd.funnel?.with_judgment_or_note || 0],
      ["skill", hd.funnel?.with_skill || 0],
    ].map(([k, val]) => {
      const pct = hd.funnel?.total ? Math.round((Number(val) / total) * 100) : 0;
      return `<div class="lod-funnel-row" data-funnel-stage="${k}">
        <span class="lod-funnel-label">${esc(t("layers.funnel." + k))}</span>
        <progress class="lod-funnel-bar" value="${Number(val)}" max="${total}"></progress>
        <span class="lod-funnel-val"><strong>${Number(val)}</strong> (${pct}%)</span>
      </div>`;
    }).join("");

    const folderPills = (hd.folder_distribution || []).slice(0, 8).map(f => {
      const pressed = String(ls.folderId) === String(f.id);
      return `<button type="button" class="lod-pill-btn" data-lod-folder="${f.id}" aria-pressed="${pressed}">${esc((f.icon ? f.icon + " " : "") + f.name)}<small>${Number(f.count || 0)}</small></button>`;
    }).join("") || `<span class="muted">${esc(t("unfiled"))}</span>`;

    const topicPills = (hd.recent_7d_topics || []).map(tp => {
      const pressed = ls.topic.trim().toLowerCase() === String(tp.topic || "").trim().toLowerCase();
      return `<button type="button" class="lod-pill-btn" data-lod-topic="${esc(tp.topic)}" aria-pressed="${pressed}">${esc(tp.topic)}<small>${Number(tp.count || 0)}</small></button>`;
    }).join("") || `<span class="muted">—</span>`;

    const topButtons = (hd.top_engaged || []).map(item => {
      const stat = `${formatCompactCount(item.likes)}赞 · ${formatCompactCount(item.saves)}藏`;
      return `<button type="button" class="lod-top-btn" data-lod-open-slice="${item.id}">
        <span>${platformIcon(item.platform, "plat-sm")} ${esc(item.title)}</span>
        <small>${esc(stat)}</small>
      </button>`;
    }).join("") || `<span class="muted">—</span>`;

    lod0Html = `<section class="lod-panel" data-lod-zone="0">
      <div class="lod-panel-head">
        <div class="lod-title-group">
          <span class="lod-tier-badge is-l0">LOD 0</span>
          <h2 class="lod-panel-title">${esc(t("layers.headTitle"))}</h2>
          <span class="lod-token-pill">${esc(t("layers.tokensInfo", { est: hMeta.estimated_tokens || 0, saved: hMeta.full_text_tokens_saved || 0 }))}</span>
        </div>
        <div class="lod-panel-actions">
          ${pendingPush > 0 ? `<button type="button" class="btn small primary lod-inbox-jump" data-lod-subview="inbox" id="lod-inbox-jump-btn">${icon("bolt")}<span>${esc(t("layers.inboxJump", { n: pendingPush }))}</span></button>` : ""}
          <button type="button" class="btn small" data-lod-action="copy-head-text">${icon("quote")}<span>${esc(t("layers.copySummary"))}</span></button>
          <button type="button" class="btn small" data-lod-action="copy-head-json">${icon("source")}<span>${esc(t("layers.copyJson"))}</span></button>
          <button type="button" class="btn small" data-lod-action="refresh-head">${icon("sync")}<span>${esc(t("layers.refresh"))}</span></button>
        </div>
      </div>
      <div class="lod-head-summary">
        <p id="lod-head-summary-text">${esc(hd.summary_text || "")}</p>
        <div class="lod-head-summary-meta">
          <span>${Number(hMeta.summary_chars || (hd.summary_text || "").length)} / 300 chars · 7d +${Number(hd.recent_7d_count || 0)} · Skills ${(hd.skills || []).length}</span>
          <span>${esc(hd.refreshed_at || "")}</span>
        </div>
      </div>
      <div class="lod-head-grid">
        <div class="lod-subcard">
          <h3>${esc(t("layers.funnelTitle"))}</h3>
          <div class="lod-funnel-list" id="lod-funnel-list">${funnelRows}</div>
        </div>
        <div id="resizer-lod-head" class="pane-resizer is-col is-grid-col is-lod-head" role="separator" aria-orientation="vertical" tabindex="0" data-resize-pane="lod-head" title="${esc(t("resize.tip"))}" aria-label="${esc(t("resize.tip"))}"></div>
        <div class="lod-subcard">
          <h3>${esc(t("layers.foldersTitle"))}</h3>
          <div class="lod-pill-wrap">${folderPills}</div>
          <h3>${esc(t("layers.topicsTitle"))}</h3>
          <div class="lod-pill-wrap" id="lod-topics-wrap">${topicPills}</div>
          <h3>${esc(t("layers.backlogTitle"))}</h3>
          <div class="lod-backlog-row">
            <span class="lod-backlog-chip">${esc(t("layers.unclassified"))} <strong>${Number(hd.backlog?.unclassified_count || 0)}</strong></span>
            <span class="lod-backlog-chip">${esc(t("layers.unstructured"))} <strong>${Number(hd.backlog?.unstructured_count || 0)}</strong></span>
            <span class="lod-backlog-chip">${esc(t("layers.unverified"))} <strong>${Number(hd.backlog?.unverified_count || 0)}</strong></span>
          </div>
          <div class="lod-top-list">${topButtons}</div>
        </div>
      </div>
    </section>`;
  }

  // Physically isolated <hint> rail (strictly separated from untrusted item data)
  const activeHints = ls.activeHints || [];
  const activeMeta = ls.activeMeta || rMeta || hMeta || {};
  const hintsRowsHtml = activeHints.map((h, idx) => `<div class="lod-hint-row" data-lod-hint-row="${idx}">
    <span class="lod-hint-text">${esc(h.text || "")}</span>
    <button type="button" class="btn small primary lod-hint-exec" data-lod-hint-idx="${idx}">${esc(formatHintActionLabel(h))}</button>
  </div>`).join("");

  const hintsRailHtml = `<section id="lod-hints-rail" class="lod-hints-rail" data-lod-hints-rail aria-label="Isolated navigation hints">
    <div class="lod-hints-head">
      <span class="lod-isolation-badge">${icon("shield")}<span>${esc(t("layers.hintsBadge"))}</span></span>
      <span class="lod-token-pill">${esc(t("layers.tokensInfo", { est: activeMeta.estimated_tokens || 0, saved: activeMeta.full_text_tokens_saved || 0 }))}</span>
    </div>
    <div class="lod-hints-list">${hintsRowsHtml || `<span class="muted">—</span>`}</div>
  </section>`;

  // LOD 1 Controls & Cards
  const goalButtons = ["research", "script", "build"].map(g =>
    `<button type="button" class="lod-goal-tab" data-lod-goal="${g}" aria-pressed="${ls.goal === g}">${esc(t("layers.goal." + g))}</button>`
  ).join("");
  const platformOpts = [
    `<option value="">${esc(t("layers.allPlatforms"))}</option>`,
    ...Object.keys(platforms).map(p => `<option value="${p}"${ls.platform === p ? " selected" : ""}>${esc(sourceLabel(p))}</option>`),
  ].join("");
  const folderOpts = [
    `<option value="">${esc(t("layers.allFolders"))}</option>`,
    `<option value="0"${String(ls.folderId) === "0" ? " selected" : ""}>${esc(t("unfiled"))}</option>`,
    ...(hd?.folder_distribution || state.data?.folders || []).map(f =>
      `<option value="${f.id}"${String(ls.folderId) === String(f.id) ? " selected" : ""}>${esc(f.name)}</option>`
    ),
  ].join("");

  const recallItems = rd?.items || [];
  const cardsHtml = ls.loadingRecall
    ? `<div class="lod-panel"><div class="lod-slice-empty">${esc(t("sync.busy"))}</div></div>`
    : (!recallItems.length
      ? `<div class="lod-panel"><div class="lod-slice-empty">${esc(t("layers.noRecall"))}</div></div>`
      : recallItems.map(c => {
          const isActive = Number(ls.selectedId) === Number(c.id);
          const jCls = c.judgment?.verdict === "verified" ? "is-verified" : (c.judgment?.verdict === "ad_suspect" ? "is-ad" : "");
          const reasonsHtml = (c.score_reasons || []).map(r => `<span class="lod-tag is-reason">${esc(r)}</span>`).join("");
          const assetsHtml = (c.assets || []).map(a => `<span class="lod-tag is-asset">${esc(t("layers.asset." + a))}</span>`).join("");
          const quoteHtml = c.match_quote
            ? `<div class="lod-quote-box">${c.match_line ? `<span class="lod-quote-line">L${Number(c.match_line)}</span>` : ""}${highlightMatch(c.match_quote, ls.topic)}</div>`
            : "";
          const m = c.metrics || {};
          const mText = (m.likes || m.saves) ? `${formatCompactCount(m.likes)}赞 · ${formatCompactCount(m.saves)}藏` : "";
          return `<article class="lod-card${isActive ? " is-active" : ""}" data-lod-item-id="${c.id}" data-lod-score="${c.goal_score}">
            <div class="lod-card-top">
              <button type="button" class="lod-card-title-btn" data-lod-select-id="${c.id}">${esc(c.title)}</button>
              <span class="lod-score-badge">${esc(String(c.goal_score ?? 0))}</span>
            </div>
            <div class="lod-card-meta">
              <span class="platform">${platformIcon(c.platform, "plat-sm")}${esc(sourceLabel(c.platform))}</span>
              ${c.author ? `<span>${esc(c.author)}</span>` : ""}
              ${c.folder_name ? `<span>${esc(c.folder_name)}</span>` : ""}
              ${mText ? `<span>${esc(mText)}</span>` : ""}
            </div>
            <p class="lod-card-oneliner">${esc(c.one_liner || "")}</p>
            ${quoteHtml}
            <div class="lod-card-badges">
              <span class="lod-tag ${jCls}" title="${esc(c.judgment?.note || "")}">${esc(c.judgment?.label || "")}</span>
              ${reasonsHtml}
              ${assetsHtml}
            </div>
            <div class="lod-card-foot">
              <span class="muted">#${c.id}${c.related_refs?.length ? " · " + esc(c.related_refs.join(", ")) : ""}</span>
              <div class="lod-panel-actions">
                <button type="button" class="btn small" data-lod-select-id="${c.id}">${esc(t("layers.inspectSlice"))}</button>
                <button type="button" class="btn small" data-lod-open-reader="${c.id}">${esc(t("layers.openReader"))}</button>
              </div>
            </div>
          </article>`;
        }).join(""));

  const recallPagerHtml = (rMeta.offset > 0 || rMeta.has_more)
    ? `<div class="lod-slice-pager">
        <button type="button" class="btn small" data-lod-recall-page="prev" ${Number(rMeta.offset || 0) <= 0 ? "disabled" : ""}>${esc(t("layers.pagePrev"))}</button>
        <span class="muted">${Number(rMeta.offset || 0) + 1}–${Number(rMeta.offset || 0) + Number(rMeta.returned || 0)} / ${Number(rMeta.total || 0)}</span>
        <button type="button" class="btn small" data-lod-recall-page="next" ${!rMeta.has_more ? "disabled" : ""}>${esc(t("layers.pageNext"))}</button>
      </div>`
    : "";

  // LOD 2 Slice Inspector
  let sliceBodyHtml = `<div class="lod-slice-empty">${esc(t("layers.sliceEmpty"))}</div>`;
  if (ls.loadingSlice) {
    sliceBodyHtml = `<div class="lod-slice-empty">${esc(t("sync.busy"))}</div>`;
  } else if (sd && sd.item) {
    const it = sd.item;
    const viewTabs = ["outline", "structured", "transcript", "raw", "notes"].map(v =>
      `<button type="button" class="lod-slice-tab" data-lod-slice-view="${v}" aria-pressed="${sd.view === v}">${esc(t("layers.view." + v))}</button>`
    ).join("");
    let mainContentHtml = "";
    if (sd.view === "outline") {
      const renderOutlineGroup = (label, viewKey, secs, totalLines) => {
        if (!secs || !secs.length) return "";
        const btns = secs.map(sec => {
          const tsTag = sec.timestamp ? `[${sec.timestamp}] ` : "";
          return `<button type="button" class="lod-outline-btn" data-lod-outline-view="${viewKey}" data-lod-line-start="${sec.line_start}" data-lod-line-end="${sec.line_end}">
            <span>${esc(tsTag + sec.title)}</span>
            <small>L${sec.line_start}–${sec.line_end}</small>
          </button>`;
        }).join("");
        return `<div class="lod-outline-group"><h4>${esc(label)} (${Number(totalLines || 0)} lines)</h4>${btns}</div>`;
      };
      const ns = sd.notes_summary || {};
      const nsParts = [];
      if (ns.judgment?.label) nsParts.push(`<span class="lod-tag ${ns.judgment.verdict === "verified" ? "is-verified" : ns.judgment.verdict === "ad_suspect" ? "is-ad" : ""}">${esc(ns.judgment.label)} · ${esc(ns.judgment.note || "")}</span>`);
      if (ns.personal_note_preview) nsParts.push(`<p class="lod-card-oneliner">${esc(ns.personal_note_preview)}</p>`);
      if (ns.teardown_preview) nsParts.push(`<p class="muted">${esc(ns.teardown_preview)}</p>`);
      if (ns.skill?.slug) nsParts.push(`<span class="lod-tag is-asset">Skill: ${esc(ns.skill.name)}</span>`);

      const outlineBlocks = [
        renderOutlineGroup(t("layers.view.transcript"), "transcript", sd.outline?.transcript, sd.transcript_meta?.total_lines),
        renderOutlineGroup(t("layers.view.structured"), "structured", sd.outline?.structured, sd.structured_meta?.total_lines),
        renderOutlineGroup(t("layers.view.raw"), "raw", sd.outline?.raw, sd.raw_meta?.total_lines),
      ].filter(Boolean).join("");

      mainContentHtml = `
        ${nsParts.length ? `<div class="lod-subcard">${nsParts.join("")}</div>` : ""}
        ${outlineBlocks || `<div class="lod-slice-empty">${esc(t("layers.noSliceContent"))}</div>`}
      `;
    } else {
      const hasPrev = Number(sd.line_start || 0) > 1;
      const hasNext = !!sd.truncated && Number(sd.next_line_start || 0) > 0;
      const statusText = sd.total_lines
        ? `L${sd.line_start}–${sd.line_end} / ${sd.total_lines} lines${sd.truncated ? " · truncated (200 cap)" : ""}`
        : t("layers.noSliceContent");
      mainContentHtml = `
        <div class="lod-slice-status">
          <span>${esc(statusText)}</span>
          <span>~${Number(sMeta.estimated_tokens || 0)} tokens</span>
        </div>
        ${sd.content ? `<pre class="lod-slice-code" id="lod-slice-content">${esc(sd.content)}</pre><div id="resizer-lod-slice-h" class="pane-resizer is-row is-lod-row" role="separator" aria-orientation="horizontal" tabindex="0" data-resize-pane="lod-slice-h" title="${esc(t("resize.tip"))}" aria-label="${esc(t("resize.tip"))}"></div>` : `<div class="lod-slice-empty">${esc(t("layers.noSliceContent"))}</div>`}
        <div class="lod-slice-pager">
          <button type="button" class="btn small" data-lod-slice-page="prev" ${!hasPrev ? "disabled" : ""}>${esc(t("layers.prevSlice"))}</button>
          <button type="button" class="btn small" data-lod-slice-page="next" ${!hasNext ? "disabled" : ""}>${esc(t("layers.nextSlice"))}</button>
        </div>
      `;
    }

    const relatedHtml = (sd.related_items || []).length
      ? `<div class="lod-related-box" id="lod-related-list">
          <h4>${esc(t("layers.relatedTitle"))}</h4>
          ${(sd.related_items || []).map(rel => `<button type="button" class="lod-related-btn" data-lod-related-id="${rel.id}">
            <span>${platformIcon(rel.platform, "plat-sm")} ${esc(rel.title)}</span>
            <small>${esc(rel.reason || "")}</small>
          </button>`).join("")}
        </div>`
      : "";

    sliceBodyHtml = `
      <div class="lod-panel-head">
        <div class="lod-title-group">
          <span class="lod-tier-badge is-l2">LOD 2</span>
          <strong class="lod-panel-title">#${it.id} ${esc(it.title)}</strong>
        </div>
        <button type="button" class="btn small primary" data-lod-open-reader="${it.id}">${esc(t("layers.openReader"))}</button>
      </div>
      <div class="lod-slice-tabs" role="group">${viewTabs}</div>
      ${mainContentHtml}
      ${relatedHtml}
    `;
  }

  box.innerHTML = `
    ${subviewSwitcherHtml}
    ${lod0Html}
    <section class="lod-panel" data-lod-zone="1">
      <div class="lod-panel-head">
        <div class="lod-title-group">
          <span class="lod-tier-badge is-l1">LOD 1</span>
          <h2 class="lod-panel-title">${esc(t("layers.recallTitle"))}</h2>
        </div>
        <span class="muted">${Number(rMeta.returned || 0)} / ${Number(rMeta.total || 0)}</span>
      </div>
      <div class="lod-controls-bar">
        <div class="lod-goal-tabs" role="group" aria-label="Goal">${goalButtons}</div>
        <div class="lod-query-bar">
          <input id="lod-topic-input" type="search" value="${esc(ls.topic)}" placeholder="${esc(t("layers.topicPlaceholder"))}" autocomplete="off">
          <select id="lod-platform-select" aria-label="Platform">${platformOpts}</select>
          <select id="lod-folder-select" aria-label="Folder">${folderOpts}</select>
          <button type="button" class="btn small primary" data-lod-action="run-recall">${esc(t("layers.searchBtn"))}</button>
        </div>
      </div>
      ${hintsRailHtml}
      <div class="lod-split">
        <div class="lod-cards-col" id="lod-cards-list">
          ${cardsHtml}
          ${recallPagerHtml}
        </div>
        <div id="resizer-lod-split" class="pane-resizer is-col is-grid-col is-lod-split" role="separator" aria-orientation="vertical" tabindex="0" data-resize-pane="lod-split" title="${esc(t("resize.tip"))}" aria-label="${esc(t("resize.tip"))}"></div>
        <aside id="lod-slice-panel" class="lod-slice-panel" data-lod-zone="2">
          ${sliceBodyHtml}
        </aside>
      </div>
    </section>
  `;
  if (hadTopicFocus) {
    const inp = $("lod-topic-input");
    if (inp) {
      inp.focus();
      if (topicSelStart !== null && topicSelEnd !== null) {
        try { inp.setSelectionRange(topicSelStart, topicSelEnd); } catch { /* ignore */ }
      }
    }
  }
}

async function loadLayersHead() {
  state.layers.loadingHead = true;
  try {
    const res = await api("/api/layers/head");
    state.layers.head = res;
    if (!state.layers.activeHints.length) {
      state.layers.activeHints = res.hints || [];
      state.layers.activeMeta = res.meta || null;
    }
  } finally {
    state.layers.loadingHead = false;
  }
}

async function loadLayersRecall() {
  const seq = ++layersRecallSeq;
  const ls = state.layers;
  ls.loadingRecall = true;
  renderLayersBoard();
  const qs = new URLSearchParams({
    topic: ls.topic || "",
    goal: ls.goal || "research",
    limit: String(ls.limit || 8),
    offset: String(ls.offset || 0),
  });
  if (ls.platform) qs.set("platform", ls.platform);
  if (ls.folderId !== "" && ls.folderId !== null && ls.folderId !== undefined) qs.set("folder_id", String(ls.folderId));
  try {
    const res = await api("/api/layers/recall?" + qs);
    if (seq !== layersRecallSeq) return;
    ls.recall = res;
    ls.activeHints = res.hints || [];
    ls.activeMeta = res.meta || null;
  } finally {
    if (seq === layersRecallSeq) {
      ls.loadingRecall = false;
      renderLayersBoard();
    }
  }
}

async function loadLayersSlice(itemId, view = "outline", lineStart = 1, lineEnd = 200) {
  const id = Number(itemId);
  if (!id || id <= 0) return;
  const seq = ++layersSliceSeq;
  const ls = state.layers;
  ls.selectedId = id;
  ls.sliceView = view;
  ls.lineStart = Math.max(1, Number(lineStart) || 1);
  ls.lineEnd = Math.max(ls.lineStart, Number(lineEnd) || (ls.lineStart + 199));
  ls.loadingSlice = true;
  renderLayersBoard();
  const qs = new URLSearchParams({
    view: ls.sliceView,
    line_start: String(ls.lineStart),
    line_end: String(ls.lineEnd),
  });
  try {
    const res = await api(`/api/layers/items/${id}/slice?` + qs);
    if (seq !== layersSliceSeq) return;
    ls.slice = res;
    ls.activeHints = res.hints || [];
    ls.activeMeta = res.meta || null;
  } finally {
    if (seq === layersSliceSeq) {
      ls.loadingSlice = false;
      renderLayersBoard();
    }
  }
}

async function loadPushActions() {
  const pa = state.pushActions;
  pa.loading = true;
  if (state.view === "layers" && state.layers.subview === "inbox") renderLayersBoard();
  const qs = new URLSearchParams({
    status: pa.filter || "all",
    limit: "50",
  });
  try {
    pa.queue = await api("/api/actions?" + qs);
  } finally {
    pa.loading = false;
    if (state.view === "layers") renderLayersBoard();
  }
}

async function scanPushActions() {
  const pa = state.pushActions;
  if (pa.scanning) return;
  pa.scanning = true;
  renderLayersBoard();
  try {
    const res = await api("/api/actions/scan", {
      method: "POST",
      body: JSON.stringify({ limit: 200, auto_run_safe_prompts: true, max_auto_runs: 3 }),
    });
    const d = res?.data || {};
    showToast(t("push.scanDone", { scanned: d.scanned_items || 0, detected: d.detected_items || 0, ran: d.auto_ran_count || 0 }));
    await Promise.all([loadPushActions(), loadLayersHead(), loadOverview()]);
  } finally {
    pa.scanning = false;
    renderLayersBoard();
  }
}

async function syncActiveItemPushState(itemId) {
  const id = Number(itemId);
  if (!id || state.activeItem?.id !== id) return;
  try {
    const fresh = (await api("/api/items/" + id))?.item;
    if (fresh && state.activeItem?.id === id) {
      state.activeItem.actions = Array.isArray(fresh.actions) ? fresh.actions : [];
      state.activeItem.action_badge = fresh.action_badge || null;
      refreshReaderTab(id, "structured");
    }
  } catch { /* non-blocking refresh */ }
}

async function probeItemPushActions(itemId) {
  const id = Number(itemId);
  if (!id) return;
  const busyKey = "probe-actions:" + id;
  if (state.itemBusy.has(busyKey)) return;
  state.itemBusy.add(busyKey);
  refreshReaderTab(id, "structured");
  try {
    const res = await api(`/api/items/${id}/actions/probe`, {
      method: "POST",
      body: JSON.stringify({ auto_run_safe_prompts: true }),
    });
    const matched = !!res?.data?.matched;
    if (state.activeItem?.id === id && Array.isArray(res?.data?.actions)) {
      state.activeItem.actions = res.data.actions;
    }
    showToast(t(matched ? "push.probeMatched" : "push.probeNone"));
    await Promise.all([
      syncActiveItemPushState(id),
      loadOverview(),
      state.view === "layers" ? loadPushActions() : loadItems(),
    ]);
  } catch (err) {
    error(err);
  } finally {
    state.itemBusy.delete(busyKey);
    refreshReaderTab(id, "structured");
    if (state.activeItem?.id === id && $("reader-push-actions")) $("reader-push-actions").open = true;
  }
}

async function appendPushActionToNote(actionId) {
  const a = findPushActionById(actionId);
  if (!a || !state.activeItem) return;
  const itemId = state.activeItem.id;
  if (state.draft?.id === itemId && (state.draft.pending || Object.keys(state.draft.changes).length)) {
    try { await flush(); } catch (err) { error(err); return; }
  }
  if (state.activeItem?.id !== itemId) return;
  const dateTag = new Date().toISOString().slice(0, 10);
  const kindText = a.kind === "skill" ? "Skill 安全指南" : "Prompt 试跑沉淀";
  const parts = [`> **「推」${kindText}**（${dateTag}）`];
  if (a.kind === "prompt" && a.extracted_payload) {
    parts.push(`>\n> **模板**：\n${String(a.extracted_payload).trim().split("\n").map(l => `> ${l}`).join("\n")}`);
  }
  const outputBody = String(a.run_output_md || (a.kind === "skill" ? a.extracted_payload : "") || "").trim();
  if (outputBody) {
    parts.push(`>\n${outputBody.split("\n").map(l => (l.trim() ? `> ${l}` : ">")).join("\n")}`);
  }
  const block = parts.join("\n");
  const cur = String($("personal-note")?.value ?? state.activeItem.personal_note ?? "").trimEnd();
  const nextNote = cur ? `${cur}\n\n${block}` : block;
  if ($("personal-note")) $("personal-note").value = nextNote;
  dirty("personal_note", nextNote);
  try {
    await flush();
    showToast(t("push.savedToNote"));
  } catch (err) {
    error(err);
  }
}

function handlePushCardButtonClick(target) {
  if (!target) return false;
  const pa = state.pushActions;
  if (target.dataset.pushRun) {
    runPushAction(Number(target.dataset.pushRun), { confirm: false }).catch(error);
    return true;
  }
  if (target.dataset.pushConfirmRun) {
    runPushAction(Number(target.dataset.pushConfirmRun), { confirm: true }).catch(error);
    return true;
  }
  if (target.dataset.pushSetStatus && target.dataset.pushId) {
    setPushActionStatus(Number(target.dataset.pushId), target.dataset.pushSetStatus).catch(error);
    return true;
  }
  if (target.dataset.pushAppendNote) {
    appendPushActionToNote(Number(target.dataset.pushAppendNote)).catch(error);
    return true;
  }
  if (target.dataset.pushCopyTpl) {
    const a = findPushActionById(target.dataset.pushCopyTpl);
    if (a) copyText(t("push.copyTpl"), a.extracted_payload || "").catch(error);
    return true;
  }
  if (target.dataset.pushCopyHost) {
    const a = findPushActionById(target.dataset.pushCopyHost);
    if (a) {
      const ctx = String(pa.ctxDrafts[a.id] ?? a.user_context ?? "").trim();
      const pkg = ctx
        ? `${a.extracted_payload || ""}\n\n---\n我的背景信息：${ctx}`
        : (a.extracted_payload || a.run_output_md || "");
      copyText(t("push.copyHost"), pkg).catch(error);
    }
    return true;
  }
  if (target.dataset.pushCopySteps) {
    const a = findPushActionById(target.dataset.pushCopySteps);
    if (a) {
      const txt = a.run_output_md || a.extracted_payload || "";
      copyText(t("push.copyStepsBtn"), txt).catch(error);
    }
    return true;
  }
  return false;
}

async function runPushAction(actionId, { confirm = false } = {}) {
  const id = Number(actionId);
  if (!id) return;
  const pa = state.pushActions;
  const beforeItemId = Number(findPushActionById(id)?.item_id || state.activeItem?.id || 0);
  pa.busyIds[id] = true;
  if (state.view === "layers") renderLayersBoard();
  if (beforeItemId && state.activeItem?.id === beforeItemId) refreshReaderTab(beforeItemId, "structured");
  const userContext = String(pa.ctxDrafts[id] || "").trim();
  let updatedItemId = beforeItemId;
  try {
    const res = await api(`/api/actions/${id}/run`, {
      method: "POST",
      body: JSON.stringify({ user_context: userContext, confirm }),
    });
    reportAppAction("iclip_push_action_run", activeModule(state.view), {
      target_id: `action:${id}`,
      meta: {
        kind: String((res?.data?.action || findPushActionById(id))?.kind || "prompt"),
        subview: state.view === "layers" ? String(state.layers.subview || "inbox") : "reader",
        confirm: Boolean(confirm),
      },
    });
    updatedItemId = Number(res?.data?.action?.item_id || beforeItemId || 0);
    showToast(t("push.ranDone"));
    const tasks = [loadOverview()];
    if (state.view === "layers") tasks.push(loadPushActions(), loadLayersHead());
    else tasks.push(loadItems());
    if (updatedItemId && state.activeItem?.id === updatedItemId) tasks.push(syncActiveItemPushState(updatedItemId));
    await Promise.all(tasks);
  } finally {
    delete pa.busyIds[id];
    if (state.view === "layers") renderLayersBoard();
    if (updatedItemId && state.activeItem?.id === updatedItemId) refreshReaderTab(updatedItemId, "structured");
  }
}

async function setPushActionStatus(actionId, status) {
  const id = Number(actionId);
  if (!id) return;
  const pa = state.pushActions;
  const beforeItemId = Number(findPushActionById(id)?.item_id || state.activeItem?.id || 0);
  pa.busyIds[id] = true;
  if (state.view === "layers") renderLayersBoard();
  if (beforeItemId && state.activeItem?.id === beforeItemId) refreshReaderTab(beforeItemId, "structured");
  let updatedItemId = beforeItemId;
  try {
    const res = await api(`/api/actions/${id}/status`, {
      method: "POST",
      body: JSON.stringify({ status }),
    });
    updatedItemId = Number(res?.data?.action?.item_id || beforeItemId || 0);
    showToast(t("push.ranDone"));
    const tasks = [loadOverview()];
    if (state.view === "layers") tasks.push(loadPushActions(), loadLayersHead());
    else tasks.push(loadItems());
    if (updatedItemId && state.activeItem?.id === updatedItemId) tasks.push(syncActiveItemPushState(updatedItemId));
    await Promise.all(tasks);
  } finally {
    delete pa.busyIds[id];
    if (state.view === "layers") renderLayersBoard();
    if (updatedItemId && state.activeItem?.id === updatedItemId) refreshReaderTab(updatedItemId, "structured");
  }
}

async function loadLayersBoard() {
  renderLayersBoard();
  await loadLayersHead();
  if (state.layers.subview === "inbox") {
    await loadPushActions();
    return;
  }
  renderLayersBoard();
  await loadLayersRecall();
}

async function executeLayerHint(hint) {
  if (!hint || !hint.action) return;
  const p = hint.params || {};
  const ls = state.layers;
  if (hint.action === "get_action_queue") {
    ls.subview = "inbox";
    if (p.status && ["all", "ready", "needs_confirm", "handled"].includes(p.status)) {
      state.pushActions.filter = p.status;
    } else {
      state.pushActions.filter = "all";
    }
    await loadPushActions();
    return;
  }
  if (hint.action === "scan_actionable_items") {
    ls.subview = "inbox";
    await scanPushActions();
    return;
  }
  if (hint.action === "run_action_item" && p.action_id) {
    ls.subview = "inbox";
    await runPushAction(Number(p.action_id), { confirm: !!p.confirm });
    return;
  }
  if (hint.action === "get_library_head") {
    ls.subview = "board";
    ls.topic = "";
    ls.platform = "";
    ls.folderId = "";
    ls.offset = 0;
    await loadLayersBoard();
    return;
  }
  if (hint.action === "recall_for_task") {
    ls.subview = "board";
    if (p.goal) ls.goal = String(p.goal);
    if (typeof p.topic === "string" && p.topic !== "") ls.topic = p.topic;
    if (p.platform !== undefined) ls.platform = p.platform ? String(p.platform) : "";
    if (p.folder_id !== undefined) ls.folderId = p.folder_id === null ? "" : String(p.folder_id);
    ls.offset = Number(p.offset || 0);
    if (p.limit) ls.limit = Number(p.limit);
    await loadLayersRecall();
    return;
  }
  if (hint.action === "read_item_slice" && p.id) {
    ls.subview = "board";
    await loadLayersSlice(p.id, p.view || "outline", p.line_start || 1, p.line_end || 200);
  }
}

function setupLayers() {
  const box = $("layers-board");
  if (!box) return;
  box.addEventListener("click", e => {
    const target = e.target.closest("button");
    if (!target) return;
    const ls = state.layers;
    const pa = state.pushActions;
    if (target.dataset.lodSubview) {
      ls.subview = target.dataset.lodSubview;
      if (ls.subview === "inbox") {
        return loadPushActions().catch(error);
      }
      return loadLayersBoard().catch(error);
    }
    if (target.dataset.pushAction === "scan") {
      return scanPushActions().catch(error);
    }
    if (target.dataset.pushFilter) {
      pa.filter = target.dataset.pushFilter;
      return loadPushActions().catch(error);
    }
    if (target.dataset.pushHintIdx !== undefined) {
      const hint = (pa.queue?.hints || [])[Number(target.dataset.pushHintIdx)];
      return executeLayerHint(hint).catch(error);
    }
    if (handlePushCardButtonClick(target)) return;
    if (target.dataset.lodOpenReaderPush) {
      const id = Number(target.dataset.lodOpenReaderPush);
      return openItemModal(id, "structured", null, { focusPush: true }).catch(error);
    }
    const action = target.dataset.lodAction;
    if (action === "copy-head-text") {
      return copyText(t("layers.copySummary"), ls.head?.data?.summary_text || "").catch(error);
    }
    if (action === "copy-head-json") {
      return copyText(t("layers.copyJson"), JSON.stringify(ls.head || {}, null, 2)).catch(error);
    }
    if (action === "refresh-head") {
      return loadLayersBoard().catch(error);
    }
    if (action === "run-recall") {
      const inp = $("lod-topic-input");
      if (inp) ls.topic = inp.value.trim();
      ls.offset = 0;
      return loadLayersRecall().catch(error);
    }
    if (target.dataset.lodTopic !== undefined) {
      const clicked = target.dataset.lodTopic;
      ls.topic = ls.topic.trim().toLowerCase() === clicked.trim().toLowerCase() ? "" : clicked;
      ls.offset = 0;
      return loadLayersRecall().catch(error);
    }
    if (target.dataset.lodFolder !== undefined) {
      const fid = target.dataset.lodFolder;
      ls.folderId = String(ls.folderId) === String(fid) ? "" : fid;
      ls.offset = 0;
      return loadLayersRecall().catch(error);
    }
    if (target.dataset.lodGoal) {
      ls.goal = target.dataset.lodGoal;
      ls.offset = 0;
      return loadLayersRecall().catch(error);
    }
    if (target.dataset.lodHintIdx !== undefined) {
      const hint = (ls.activeHints || [])[Number(target.dataset.lodHintIdx)];
      return executeLayerHint(hint).catch(error);
    }
    if (target.dataset.lodSelectId || target.dataset.lodOpenSlice) {
      const id = Number(target.dataset.lodSelectId || target.dataset.lodOpenSlice);
      return loadLayersSlice(id, "outline", 1, 200).catch(error);
    }
    if (target.dataset.lodOpenReader) {
      const id = Number(target.dataset.lodOpenReader);
      return openItemModal(id, "structured").catch(error);
    }
    if (target.dataset.lodSliceView && ls.selectedId) {
      return loadLayersSlice(ls.selectedId, target.dataset.lodSliceView, 1, 200).catch(error);
    }
    if (target.dataset.lodOutlineView && ls.selectedId) {
      const start = Number(target.dataset.lodLineStart || 1);
      const end = Math.min(start + 199, Number(target.dataset.lodLineEnd || (start + 199)));
      return loadLayersSlice(ls.selectedId, target.dataset.lodOutlineView, start, end).catch(error);
    }
    if (target.dataset.lodSlicePage && ls.selectedId && ls.slice?.data) {
      const sd = ls.slice.data;
      if (target.dataset.lodSlicePage === "next" && sd.next_line_start) {
        return loadLayersSlice(ls.selectedId, sd.view, sd.next_line_start, sd.next_line_start + 199).catch(error);
      }
      if (target.dataset.lodSlicePage === "prev" && sd.line_start > 1) {
        const prevStart = Math.max(1, sd.line_start - 200);
        return loadLayersSlice(ls.selectedId, sd.view, prevStart, prevStart + 199).catch(error);
      }
    }
    if (target.dataset.lodRelatedId) {
      return loadLayersSlice(Number(target.dataset.lodRelatedId), "outline", 1, 200).catch(error);
    }
    if (target.dataset.lodRecallPage) {
      if (target.dataset.lodRecallPage === "next" && ls.recall?.meta?.has_more) {
        ls.offset = Number(ls.recall.meta.next_offset || (ls.offset + ls.limit));
      } else if (target.dataset.lodRecallPage === "prev") {
        ls.offset = Math.max(0, ls.offset - ls.limit);
      }
      return loadLayersRecall().catch(error);
    }
  });
  box.addEventListener("change", e => {
    const ls = state.layers;
    if (e.target.id === "lod-platform-select") {
      ls.platform = e.target.value;
      ls.offset = 0;
      loadLayersRecall().catch(error);
    } else if (e.target.id === "lod-folder-select") {
      ls.folderId = e.target.value;
      ls.offset = 0;
      loadLayersRecall().catch(error);
    }
  });
  box.addEventListener("keydown", e => {
    if (e.target.id === "lod-topic-input" && !e.isComposing && e.key === "Enter") {
      e.preventDefault();
      state.layers.topic = e.target.value.trim();
      state.layers.offset = 0;
      loadLayersRecall().catch(error);
    } else if (e.target.dataset?.pushCtxInput && !e.isComposing && e.key === "Enter") {
      e.preventDefault();
      const aid = Number(e.target.dataset.pushCtxInput);
      state.pushActions.ctxDrafts[aid] = e.target.value;
      runPushAction(aid, { confirm: false }).catch(error);
    }
  });
  let layersComposing = false;
  box.addEventListener("compositionstart", e => {
    if (e.target.id === "lod-topic-input") {
      layersComposing = true;
      clearTimeout(layersRecallTimer);
    }
  });
  box.addEventListener("compositionend", e => {
    if (e.target.id !== "lod-topic-input") return;
    layersComposing = false;
    state.layers.topic = e.target.value;
    clearTimeout(layersRecallTimer);
    layersRecallTimer = setTimeout(() => {
      state.layers.offset = 0;
      loadLayersRecall().catch(error);
    }, 180);
  });
  box.addEventListener("input", e => {
    if (e.target.dataset?.pushCtxInput) {
      state.pushActions.ctxDrafts[Number(e.target.dataset.pushCtxInput)] = e.target.value;
      return;
    }
    if (e.target.id !== "lod-topic-input" || e.isComposing || layersComposing) return;
    state.layers.topic = e.target.value;
    clearTimeout(layersRecallTimer);
    layersRecallTimer = setTimeout(() => {
      state.layers.offset = 0;
      loadLayersRecall().catch(error);
    }, 260);
  });
}

const RADAR_PLATFORMS = ["all", "douyin", "xiaohongshu", "bilibili", "x", "youtube", "wechat"];
const RADAR_DAYS = ["today", "yesterday", "day_before_yesterday", "7d", "30d", "all"];

function radarPlatformLabel(key) {
  if (!key || key === "all") return t("radar.allPlatforms");
  return t(`radar.plat.${key}`) || sourceLabel(key);
}

function formatRadarDelta(val) {
  if (val === null || val === undefined || val === "") return { text: "—", cls: "is-muted" };
  const n = Number(val);
  if (!Number.isFinite(n)) return { text: "—", cls: "is-muted" };
  if (n > 0) return { text: `+${formatCompactCount(n)}`, cls: "is-pos" };
  if (n < 0) return { text: `-${formatCompactCount(Math.abs(n))}`, cls: "is-neg" };
  return { text: "0", cls: "is-muted" };
}

function formatRadarFans(val) {
  const n = Number(val) || 0;
  if (n <= 0) return t("radar.fansUnknown");
  return `${formatCompactCount(n)}${t("radar.fansSuffix")}`;
}

function formatRadarSyncTime(iso) {
  if (!iso) return t("radar.neverSynced");
  const norm = String(iso).trim().replace(/^(\d{4}-\d{2}-\d{2})\s+/, "$1T");
  const d = new Date(norm);
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 16);
  return d.toLocaleString(currentLang === "zh" ? "zh-CN" : "en-US", {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

async function loadRadarOverview() {
  const data = await api("/api/radar/overview");
  state.radar.overview = data;
  if (state.data) {
    state.data.radar_creators_count = data.active_creators || 0;
    state.data.radar_videos_count = data.total_videos || 0;
    state.data.radar_viral_count = data.viral_videos || 0;
  }
  return data;
}

async function loadRadarCreatorProfile(creatorKey, { force = false } = {}) {
  const r = state.radar;
  const ck = String(creatorKey || "").trim();
  if (!ck) {
    r.creatorProfileSeq += 1;
    r.creatorProfileKeyInFlight = "";
    r.creatorProfile = null;
    r.creatorProfileLoading = false;
    return null;
  }
  if (!force && r.creatorProfileLoading && r.creatorProfileKeyInFlight === ck) {
    return null;
  }
  const seq = ++r.creatorProfileSeq;
  r.creatorProfileKeyInFlight = ck;
  r.creatorProfileLoading = true;
  try {
    const res = await api(`/api/radar/creators/${encodeURIComponent(ck)}`);
    if (seq !== r.creatorProfileSeq || r.creatorKey !== ck) return null;
    r.creatorProfile = res?.creator || null;
    return r.creatorProfile;
  } catch {
    if (seq === r.creatorProfileSeq && r.creatorKey === ck) {
      r.creatorProfile = null;
    }
    return null;
  } finally {
    if (seq === r.creatorProfileSeq && r.creatorKey === ck) {
      r.creatorProfileLoading = false;
      r.creatorProfileKeyInFlight = "";
      if (state.view === "radar" && r.mode === "videos") renderRadarView();
    }
  }
}

function setRadarQuery(raw) {
  const val = String(raw ?? "");
  state.radar.query = val;
  state.radar.videoQuery = val;
  state.radar.creatorQuery = val;
  state.radar.deconQuery = val;
  return val;
}

async function loadRadarVideos() {
  const r = state.radar;
  const v = ++r.loadVersion;
  r.loading = true;
  if (r.creatorKey && (!r.creatorProfile || r.creatorProfile.creator_key !== r.creatorKey)) {
    loadRadarCreatorProfile(r.creatorKey);
  }
  const activeQ = String(r.query || r.videoQuery || "").trim();
  const qs = new URLSearchParams();
  if (r.platform && r.platform !== "all") qs.set("platform", r.platform);
  if (r.creatorKey) qs.set("creator_key", r.creatorKey);
  if (r.viralOnly) qs.set("viral_only", "1");
  if (r.hasBodyOnly) qs.set("has_body", "1");
  if (r.legacyFavOnly) qs.set("legacy_fav_only", "1");
  if (r.videoDays && r.videoDays !== "all") qs.set("days", r.videoDays);
  if (activeQ) qs.set("q", activeQ);
  qs.set("sort", r.videoSort || "score");
  qs.set("limit", String(r.videosLimit));
  qs.set("offset", String(r.videosOffset));
  const shouldFetchMatchedCreators = Boolean(activeQ && !r.creatorKey);
  let creatorPromise = Promise.resolve(null);
  if (shouldFetchMatchedCreators) {
    const cqs = new URLSearchParams();
    if (r.platform && r.platform !== "all") cqs.set("platform", r.platform);
    cqs.set("status", "all");
    cqs.set("q", activeQ);
    cqs.set("sort", "fans");
    cqs.set("limit", "6");
    creatorPromise = api(`/api/radar/creators?${cqs.toString()}`).catch(() => null);
  }
  const [res, cRes] = await Promise.all([
    api(`/api/radar/videos?${qs.toString()}`),
    creatorPromise,
  ]);
  if (v !== r.loadVersion) return;
  r.videos = Array.isArray(res.videos) ? res.videos : [];
  r.videosTotal = Number(res.total || 0);
  if (shouldFetchMatchedCreators && cRes) {
    r.matchedCreators = Array.isArray(cRes.creators) ? cRes.creators : [];
    r.matchedCreatorsTotal = Number(cRes.total || r.matchedCreators.length);
  } else {
    r.matchedCreators = [];
    r.matchedCreatorsTotal = 0;
  }
  r.loading = false;
  if (state.view === "radar") {
    $("count").textContent = String(r.videosTotal);
    renderRadarView();
  }
}

async function loadRadarCreators() {
  const r = state.radar;
  const v = ++r.loadVersion;
  r.loading = true;
  const activeQ = String(r.query || r.creatorQuery || "").trim();
  const qs = new URLSearchParams();
  if (r.platform && r.platform !== "all") qs.set("platform", r.platform);
  if (r.pinnedOnly) qs.set("pinned_only", "1");
  qs.set("status", r.creatorStatus || "active");
  if (activeQ) {
    qs.set("q", activeQ);
    if ((r.creatorStatus || "active") === "active") qs.set("search_all_status", "1");
  }
  qs.set("sort", r.creatorSort || "fans");
  qs.set("limit", String(r.creatorsLimit));
  qs.set("offset", String(r.creatorsOffset));
  const res = await api(`/api/radar/creators?${qs.toString()}`);
  if (v !== r.loadVersion) return;
  r.creators = Array.isArray(res.creators) ? res.creators : [];
  r.creatorsTotal = Number(res.total || 0);
  r.creatorsInactiveIncluded = Boolean(res.inactive_included);
  r.loading = false;
  if (state.view === "radar") {
    $("count").textContent = String(r.creatorsTotal);
    renderRadarView();
  }
}

async function loadRadarDeconstructions() {
  const r = state.radar;
  const v = ++r.loadVersion;
  r.loading = true;
  const activeQ = String(r.query || r.deconQuery || "").trim();
  if (r.deconSubMode === "refs") {
    const qs = new URLSearchParams();
    if (r.platform && r.platform !== "all") qs.set("platform", r.platform);
    if (activeQ) qs.set("q", activeQ);
    qs.set("limit", String(r.refsLimit));
    qs.set("offset", String(r.refsOffset));
    const res = await api(`/api/radar/references?${qs.toString()}`);
    if (v !== r.loadVersion) return;
    r.refs = Array.isArray(res.references) ? res.references : [];
    r.refsTotal = Number(res.total || 0);
    r.loading = false;
    if (state.view === "radar") {
      $("count").textContent = String(r.refsTotal);
      renderRadarView();
    }
    return;
  }
  const qs = new URLSearchParams();
  if (r.platform && r.platform !== "all") qs.set("platform", r.platform);
  if (activeQ) qs.set("q", activeQ);
  qs.set("limit", String(r.deconsLimit));
  qs.set("offset", String(r.deconsOffset));
  const res = await api(`/api/radar/deconstructions?${qs.toString()}`);
  if (v !== r.loadVersion) return;
  r.decons = Array.isArray(res.deconstructions) ? res.deconstructions : [];
  r.deconsTotal = Number(res.total || 0);
  r.loading = false;
  if (state.view === "radar") {
    $("count").textContent = String(r.deconsTotal);
    renderRadarView();
  }
}

async function loadRadarView() {
  await loadRadarOverview();
  if (state.radar.mode === "creators") {
    await loadRadarCreators();
  } else if (state.radar.mode === "deconstructions") {
    await loadRadarDeconstructions();
  } else {
    await loadRadarVideos();
  }
  renderSide();
}

function buildRadarReaderFallback(res, videoKey) {
  const v = res?.video || {};
  const fav = (res?.favorite_item && !res.favorite_item.deleted_at && res.favorite_item.is_favorite !== 0)
    ? res.favorite_item
    : null;
  const decons = Array.isArray(res?.deconstructions) ? res.deconstructions : [];
  const mergedStruct = String(fav?.structured_md || v.structured_md || decons.find(d => d.structured_md)?.structured_md || "");
  const mergedViral = String(fav?.deconstruct_md || v.viral_md || decons.find(d => d.viral_breakdown_md)?.viral_breakdown_md || "");
  const mergedTx = String(fav?.transcript_md || v.raw_transcript_md || decons.find(d => d.raw_transcript_md)?.raw_transcript_md || "");
  const author = String(v.author_nickname || res?.creator?.nickname || fav?.author || "");
  const radarMeta = {
    video_key: v.video_key || videoKey,
    creator_key: v.creator_key || "",
    author_nickname: author,
    current_fans: Number(res?.creator?.current_fans || v.current_fans || 0),
    published_at: v.published_at || "",
    weighted_score: Number(v.weighted_score || 0),
    creator_median_score: Number(v.creator_median_score || 0),
    score_ratio: Number(v.score_ratio || 0),
    score_per_fan: Number(v.score_per_fan || 0),
    is_viral: Number(v.is_viral || 0),
    is_top: Number(v.is_top || 0),
    viral_tier: v.viral_tier || "",
    content_type: v.content_type || "",
    hook_formula: v.hook_formula || "",
    production_format: v.production_format || "",
    in_favorites: fav ? 1 : Number(v.in_favorites || 0),
    favorite_item_id: fav?.id || null,
    cover_proxy_url: v.cover_proxy_url || "",
    deconstructions_count: decons.length,
  };
  if (fav && fav.id) {
    return {
      ...fav,
      structured_md: fav.structured_md || mergedStruct,
      deconstruct_md: fav.deconstruct_md || mergedViral,
      transcript_md: fav.transcript_md || mergedTx,
      has_transcript: Boolean(fav.has_transcript || mergedTx),
      is_radar_only: false,
      cover_proxy_url: v.cover_proxy_url || "",
      radar: radarMeta,
      deconstructions: decons,
    };
  }
  return {
    id: null,
    is_radar_only: true,
    url: v.url || "",
    platform: v.platform || "web",
    title: v.title || v.url || videoKey,
    author,
    summary: String(v.desc || "").slice(0, 500),
    raw_text: v.desc || mergedTx || "",
    transcript_md: mergedTx,
    has_transcript: Boolean(mergedTx),
    structured_md: mergedStruct,
    has_structured: Boolean(mergedStruct),
    deconstruct_md: mergedViral,
    has_teardown: Boolean(mergedViral),
    cover_url: v.cover_url || "",
    cover_proxy_url: v.cover_proxy_url || "",
    duration_sec: Number(v.duration_sec || 0),
    likes: Number(v.likes || 0),
    collects: Number(v.collects || 0),
    comments: Number(v.comments || 0),
    shares: Number(v.shares || 0),
    views: Number(v.views || 0),
    created_at: v.published_at || v.updated_at || "",
    updated_at: v.updated_at || "",
    personal_note: v.user_note || "",
    tags: [],
    folder_id: null,
    folder_name: "",
    is_read: 0,
    is_favorite: 0,
    deleted_at: null,
    pattern: "default",
    source_meta: { radar_video_key: v.video_key || videoKey, transcript_status: mergedTx ? "full" : "caption_only" },
    radar: radarMeta,
    deconstructions: decons,
  };
}

async function openRadarVideoDetail(videoKey, initialTab = "", opts = null) {
  const vk = String(videoKey || "").trim();
  if (!vk) return;
  const version = ++openModalVersion;
  const res = await api(`/api/radar/videos/${encodeURIComponent(vk)}`);
  if (version !== openModalVersion) return;
  const readerItem = (res && res.reader_item && typeof res.reader_item === "object")
    ? res.reader_item
    : buildRadarReaderFallback(res, vk);
  let targetTab = initialTab;
  if (!targetTab) {
    if (readerItem.structured_md || readerItem.transcript_md) targetTab = "structured";
    else if (readerItem.deconstruct_md || (Array.isArray(readerItem.deconstructions) && readerItem.deconstructions.length)) targetTab = "teardown";
    else targetTab = "structured";
  }
  await openReaderWithItem(readerItem, targetTab, null, opts, version);
  reportAppAction("iclip_radar_open", "iclip-radar", {
    target_id: `radar:${String(vk).split(/[?#]/, 1)[0].slice(0, 120)}`,
    meta: {
      platform: platformKey(readerItem.platform),
      kind: isRadarOnlyItem(readerItem) ? "radar_only" : "linked",
      subview: String(targetTab || "structured"),
    },
  });
}

async function ensureActiveRadarItemClipped({ announce = false } = {}) {
  const cur = state.activeItem;
  const vk = cur?.radar?.video_key || "";
  if (!cur) return null;
  if (!isRadarOnlyItem(cur) && cur.id) return cur;
  if (!vk) return null;
  if (state.radar.busyKeys.has(vk)) return null;
  const currentPane = $("detail-modal")?.dataset?.pane || "chat";
  const currentSessionId = Number(state.noteChat.activeSessionId || 0);
  if (state.draft && state.draft.kind === "radar" && (state.draft.pending || Object.keys(state.draft.changes).length)) {
    try { await flush(); } catch (err) { error(err); return null; }
  }
  state.radar.busyKeys.add(vk);
  renderReaderRadarChrome(cur);
  try {
    const res = await write(`/api/radar/videos/${encodeURIComponent(vk)}/clip`, {});
    reportAppAction("iclip_radar_clip", "iclip-radar", {
      target_id: `radar:${String(vk).split(/[?#]/, 1)[0].slice(0, 120)}`,
      meta: {
        platform: platformKey(cur.platform || "web"),
        kind: res?.already_in_favorites ? "already_saved" : "clipped",
        subview: "radar",
      },
    });
    const target = state.radar.videos.find(x => x.video_key === vk);
    if (target) {
      target.in_favorites = 1;
      if (res.favorite_item_id || res.item?.id) {
        target.favorite_item_id = Number(res.favorite_item_id || res.item.id);
      }
    }
    if (announce) {
      showToast(t(res.already_in_favorites ? "radar.clipAlready" : "radar.clipSuccess"));
    }
    let upgraded = null;
    try {
      const detail = await api(`/api/radar/videos/${encodeURIComponent(vk)}`);
      upgraded = detail?.reader_item || buildRadarReaderFallback(detail, vk);
    } catch {
      if (res.item && res.item.id) {
        upgraded = {
          ...res.item,
          is_radar_only: false,
          radar: { ...(cur.radar || {}), in_favorites: 1, favorite_item_id: res.item.id },
          deconstructions: cur.deconstructions || [],
        };
      }
    }
    if (upgraded && state.activeItem?.radar?.video_key === vk) {
      const currentTab = $("detail-modal")?.dataset?.tab || "structured";
      await openReaderWithItem(upgraded, currentTab, null, { keepOpen: true, chatSessionId: currentSessionId, pane: currentPane });
    }
    loadOverview().catch(() => {});
    if (state.view === "radar") renderRadarView();
    return upgraded || state.activeItem;
  } finally {
    state.radar.busyKeys.delete(vk);
    if (state.activeItem?.radar?.video_key === vk) renderReaderRadarChrome(state.activeItem);
  }
}

async function openRadarDeconDetail(decon) {
  if (!decon) return;
  if (decon.video_key) {
    try {
      await openRadarVideoDetail(decon.video_key, "teardown");
      return;
    } catch {
      // Fall through to direct synthetic reader if video_key is not in radar_videos
    }
  }
  if (decon.linked_item_id) {
    try {
      await openItemModal(Number(decon.linked_item_id), "teardown");
      return;
    } catch {
      // Fall through to synthetic deconstruction reader
    }
  }
  const readerItem = {
    id: null,
    is_radar_only: true,
    url: decon.source_url || "",
    platform: decon.platform || "web",
    title: decon.title || decon.decon_id || "",
    author: decon.author || "",
    summary: decon.hook_formula || decon.structure_skeleton || "",
    raw_text: decon.raw_transcript_md || "",
    transcript_md: decon.raw_transcript_md || "",
    has_transcript: Boolean(decon.raw_transcript_md),
    structured_md: decon.structured_md || "",
    has_structured: Boolean(decon.structured_md),
    deconstruct_md: decon.viral_breakdown_md || "",
    has_teardown: Boolean(decon.viral_breakdown_md),
    likes: Number(decon.likes || 0),
    collects: Number(decon.collects || 0),
    comments: Number(decon.comments || 0),
    shares: Number(decon.shares || 0),
    views: 0,
    duration_sec: 0,
    created_at: decon.published_at || decon.deconstructed_at || "",
    updated_at: decon.updated_at || "",
    personal_note: decon.user_note || "",
    tags: [],
    folder_id: null,
    folder_name: "",
    is_read: 0,
    is_favorite: 0,
    deleted_at: null,
    pattern: "default",
    source_meta: { transcript_status: decon.raw_transcript_md ? "full" : "" },
    radar: {
      video_key: decon.video_key || "",
      creator_key: "",
      author_nickname: decon.author || "",
      current_fans: 0,
      published_at: decon.published_at || "",
      weighted_score: 0,
      score_ratio: 0,
      is_viral: 1,
      viral_tier: decon.tier || "",
      hook_formula: decon.hook_formula || "",
      content_type: decon.topic_category || "",
      in_favorites: decon.linked_item_id ? 1 : 0,
      favorite_item_id: decon.linked_item_id || null,
    },
    deconstructions: [],
  };
  const targetTab = readerItem.deconstruct_md ? "teardown" : "structured";
  await openReaderWithItem(readerItem, targetTab);
  reportAppAction("iclip_radar_open", "iclip-radar", {
    target_id: `radar_decon:${String(decon.decon_id || "synthetic").slice(0, 120)}`,
    meta: {
      platform: platformKey(readerItem.platform),
      kind: "deconstruction",
      subview: "teardown",
    },
  });
}

function renderRadarVideosBody() {
  const r = state.radar;
  const ov = r.overview || {};
  const dayChips = RADAR_DAYS.map(d =>
    `<button type="button" class="radar-chip" data-radar-days="${d}" aria-pressed="${r.videoDays === d}">${esc(t(`radar.days.${d}`))}</button>`
  ).join("");
  const sortOptions = ["score", "ratio", "newest", "likes", "collects"].map(k =>
    `<option value="${k}"${r.videoSort === k ? " selected" : ""}>${esc(t(`radar.sortVideo.${k}`))}</option>`
  ).join("");

  const activeCreatorBanner = r.creatorKey ? renderAuthorProfileHero(
    (r.creatorProfile && r.creatorProfile.creator_key === r.creatorKey)
      ? r.creatorProfile
      : {
          creator_key: r.creatorKey,
          nickname: r.creatorLabel || r.creatorKey,
          platform: r.platform !== "all" ? r.platform : (r.videos[0]?.platform || "web"),
          follower_count: r.videos[0]?.current_fans > 0 ? r.videos[0].current_fans : null,
        },
    {
      mode: "radar",
      author: r.creatorProfile?.nickname || r.creatorLabel || r.creatorKey,
      platform: r.creatorProfile?.platform || (r.platform !== "all" ? r.platform : (r.videos[0]?.platform || "web")),
      worksCount: r.videosTotal,
      bioExpanded: !!r.creatorBioExpanded,
    }
  ) : "";

  const activeQuery = String(r.query || r.videoQuery || "").trim();
  const hasActiveFilters = (r.videoDays && r.videoDays !== "all")
    || (r.platform && r.platform !== "all")
    || !!r.viralOnly
    || !!r.hasBodyOnly
    || !!r.legacyFavOnly
    || !!r.creatorKey
    || !!activeQuery;
  const matchedCreatorsHtml = (!r.creatorKey && activeQHasCreators(r, activeQuery))
    ? `<div class="radar-matched-creators" data-radar-matched-creators>
        <div class="radar-matched-creators-head">
          <span>${esc(t("gs.matchedCreatorsTitle", { n: r.matchedCreatorsTotal || r.matchedCreators.length }))}</span>
          ${r.matchedCreatorsTotal > r.matchedCreators.length
            ? `<button type="button" class="gs-section-more" data-radar-mode="creators">${esc(t("gs.viewAllCreators", { n: r.matchedCreatorsTotal }))}</button>`
            : ""}
        </div>
        <div class="radar-matched-creators-row">
          ${r.matchedCreators.map(c => {
            const fans = Number(c.follower_count ?? c.current_fans ?? 0);
            const ratio = Number(c.viral_multiplier ?? c.max_score_ratio ?? 0);
            return `<button type="button" class="radar-matched-creator-chip${!c.active ? " is-inactive" : ""}" data-radar-open-creator="${esc(c.creator_key)}" data-radar-creator-name="${esc(c.nickname)}">
              ${platformIcon(c.platform, "plat-sm")}
              <span>${highlightMatch(c.nickname, activeQuery)}</span>
              ${fans > 0 ? `<small>${esc(formatCompactCount(fans))}</small>` : ""}
              ${ratio >= 1.2 ? `<small>${ratio.toFixed(1)}×</small>` : ""}
              ${!c.active ? `<span class="radar-inactive-badge">${esc(t("radar.inactiveBadge"))}</span>` : ""}
            </button>`;
          }).join("")}
        </div>
      </div>`
    : "";
  const totalInLib = Number(ov.total_videos || 0);
  const emptyHtml = (hasActiveFilters || totalInLib > 0)
    ? `<div class="radar-empty" data-radar-empty-kind="filtered">
        <h3>${esc(r.videoDays && r.videoDays !== "all"
          ? t("radar.emptyFilteredDayTitle", { range: t(`radar.days.${r.videoDays}`) })
          : t("radar.emptyFilteredTitle"))}</h3>
        <p>${esc(t("radar.emptyFilteredHint", { total: totalInLib, sync: formatRadarSyncTime(ov.last_synced_at) }))}</p>
        ${hasActiveFilters ? `<div class="radar-empty-actions"><button type="button" class="btn small primary" data-radar-reset-filters="1">${esc(t("radar.resetFilters"))}</button></div>` : ""}
      </div>`
    : `<div class="radar-empty" data-radar-empty-kind="library-empty"><h3>${esc(t("radar.emptyVideosTitle"))}</h3><p>${esc(t("radar.emptyVideosHint"))}</p></div>`;

  const cardsHtml = r.videos.length ? `<div class="radar-video-grid">${r.videos.map(v => {
    const busy = r.busyKeys.has(v.video_key);
    const clipped = !!v.in_favorites;
    const ratio = Number(v.score_ratio || 0);
    const showBadge = !!v.is_viral || ratio >= VIRAL_RATIO_THRESHOLD;
    const badgeText = ratio >= 1.2 ? `${ratio.toFixed(1)}× ${t("radar.viralTag")}` : t("radar.viralTag");
    const ratioPillHtml = showBadge
      ? `<span class="radar-viral-badge">${esc(badgeText)}</span>`
      : (ratio > 0 ? `<span class="radar-ratio-pill" data-video-ratio="${ratio.toFixed(2)}">${ratio.toFixed(1)}×</span>` : "");
    const safeUrl = /^https?:\/\//i.test(String(v.url || "")) ? String(v.url) : "";
    const fansStr = Number(v.current_fans || 0) > 0 ? formatRadarFans(v.current_fans) : "";
    const durStr = Number(v.duration_sec || 0) > 0
      ? `${Math.floor(Number(v.duration_sec) / 60)}:${String(Number(v.duration_sec) % 60).padStart(2, "0")}`
      : "";
    const coverProxy = (!demo && v.cover_proxy_url && coverOk("radar:" + v.video_key))
      ? withBasePath(v.cover_proxy_url)
      : "";
    const coverHtml = coverProxy
      ? `<div class="radar-card-cover-wrap"><img class="radar-card-cover" src="${esc(coverProxy)}" data-radar-cover-key="${esc(v.video_key)}" loading="lazy" decoding="async" alt="">${durStr ? `<span class="radar-cover-dur">${esc(durStr)}</span>` : ""}</div>`
      : "";
    const hasAnyTag = Boolean(
      clipped
      || v.has_structured
      || v.has_viral_md
      || v.has_raw_transcript
      || v.has_keyframes
      || v.deconstruction_count > 0
      || (v.legacy_fav_status === "unmatched_legacy" && !clipped)
      || (typeof hasQueueStateFor === "function" && hasQueueStateFor("radar", v.video_key))
    );
    return `<article class="radar-video-card is-clickable${coverHtml ? " has-cover" : ""}" data-video-key="${esc(v.video_key)}" data-radar-card="video">
      <div class="radar-card-main">
        ${coverHtml}
        <div class="radar-card-content">
          <div class="radar-video-head">
            <h3 class="radar-video-title"><button type="button" class="radar-card-open" data-radar-open-video="${esc(v.video_key)}">${esc(v.title)}</button></h3>
            ${ratioPillHtml}
          </div>
          <div class="radar-video-byline">
            <button type="button" class="radar-author-link" data-radar-open-creator="${esc(v.creator_key)}" data-radar-creator-name="${esc(v.author_nickname || v.creator_key)}">
              ${platformIcon(v.platform)}<span>${esc(v.author_nickname || v.creator_key)}</span>
            </button>
            ${fansStr ? `<span class="radar-fans-tag">${esc(fansStr)}</span>` : ""}
            ${!coverHtml && durStr ? `<span class="radar-fans-tag">${esc(durStr)}</span>` : ""}
            ${v.published_at ? `<span>${esc(dateText(v.published_at))}</span>` : ""}
          </div>
          ${(v.hook_formula || v.desc) ? `<p class="radar-video-desc">${esc(v.hook_formula || v.desc)}</p>` : ""}
        </div>
      </div>
      <div class="radar-video-metrics">
        <span>${icon("heart")} <b>${esc(formatCompactCount(v.likes))}</b></span>
        <span>${icon("bookmark")} <b>${esc(formatCompactCount(v.collects))}</b></span>
        <span>${icon("comment")} <b>${esc(formatCompactCount(v.comments))}</b></span>
        ${v.shares ? `<span>${icon("share")} <b>${esc(formatCompactCount(v.shares))}</b></span>` : ""}
        ${v.views ? `<span>${icon("eye")} <b>${esc(formatCompactCount(v.views))}</b></span>` : ""}
        ${v.weighted_score ? `<span class="radar-score-pill">${esc(t("radar.scoreLabel"))} ${esc(formatCompactCount(v.weighted_score))}</span>` : ""}
      </div>
      ${hasAnyTag ? `
      <div class="radar-body-tags">
        ${clipped ? `<span class="radar-body-tag is-fav">✓ ${esc(t("radar.clipped"))}</span>` : ""}
        ${(v.legacy_fav_status === "unmatched_legacy" && !clipped) ? `<span class="radar-body-tag">🏷️ ${esc(t("radar.legacyFavBadge"))}</span>` : ""}
        ${v.has_structured ? `<button type="button" class="radar-body-tag is-link" data-radar-open-video="${esc(v.video_key)}" data-radar-open-tab="structured">${esc(t("radar.tagStruct"))}</button>` : ""}
        ${(v.has_viral_md || v.deconstruction_count > 0) ? `<button type="button" class="radar-body-tag is-viral is-link" data-radar-open-video="${esc(v.video_key)}" data-radar-open-tab="teardown">🔥 ${esc(t("radar.tagViral"))}</button>` : ""}
        ${v.has_raw_transcript ? `<button type="button" class="radar-body-tag is-link" data-radar-open-video="${esc(v.video_key)}" data-radar-open-tab="raw">${esc(t("radar.tagTx"))}</button>` : ""}
        ${v.has_keyframes ? `<button type="button" class="radar-body-tag is-link" data-radar-open-video="${esc(v.video_key)}" data-radar-open-tab="structured">${esc(t("radar.tagKeyframes"))}</button>` : ""}
        ${typeof renderCardQueueBadge === "function" ? renderCardQueueBadge("radar", v.video_key) : ""}
      </div>` : `<span class="card-queue-slot" data-queue-slot="radar:${esc(v.video_key)}"></span>`}
      <div class="radar-video-foot">
        <div class="radar-video-foot-left">
          <button type="button" class="btn small${clipped ? " is-clipped" : " primary"}" data-radar-clip="${esc(v.video_key)}" ${busy ? "disabled" : ""}>
            ${clipped ? `✓ ${esc(t("radar.clipped"))}` : `📥 ${esc(t("radar.clip"))}`}
          </button>
          <button type="button" class="btn small" data-radar-open-video="${esc(v.video_key)}">📖 ${esc(t("radar.viewDetail"))}</button>
        </div>
        ${safeUrl ? `<a class="radar-ext-link" href="${esc(safeUrl)}" target="_blank" rel="noopener noreferrer">↗ ${esc(t("radar.openSource"))}</a>` : ""}
      </div>
    </article>`;
  }).join("")}</div>` : emptyHtml;

  const totalPages = Math.max(1, Math.ceil(r.videosTotal / r.videosLimit));
  const curPage = Math.floor(r.videosOffset / r.videosLimit) + 1;
  const pagerHtml = r.videosTotal > r.videosLimit ? `
    <div class="radar-pager">
      <button type="button" class="btn small" data-radar-vpage="prev" ${r.videosOffset <= 0 ? "disabled" : ""}>${esc(t("prev"))}</button>
      <span>${curPage} / ${totalPages}</span>
      <button type="button" class="btn small" data-radar-vpage="next" ${(r.videosOffset + r.videos.length) >= r.videosTotal ? "disabled" : ""}>${esc(t("next"))}</button>
    </div>` : "";

  return `
    <div class="radar-controls">
      <div class="radar-control-row">
        <div class="radar-chip-group is-days" role="group" aria-label="${esc(t("radar.daysAriaLabel"))}">${dayChips}</div>
        <button type="button" class="radar-chip" data-radar-viral-only="1" aria-pressed="${r.viralOnly}">🔥 ${esc(t("radar.viralOnly"))}</button>
        <button type="button" class="radar-chip" data-radar-has-body="1" aria-pressed="${r.hasBodyOnly}">📖 ${esc(t("radar.hasBodyOnly"))}</button>
        ${((ov.legacy_unmatched_fav_count || 0) > 0 || r.legacyFavOnly)
          ? `<button type="button" class="radar-chip" data-radar-legacy-fav="1" aria-pressed="${r.legacyFavOnly}">🏷️ ${esc(t("radar.legacyFavOnly"))}${ov.legacy_unmatched_fav_count ? `<small>${Number(ov.legacy_unmatched_fav_count)}</small>` : ""}</button>`
          : ""}
        <select id="radar-video-sort" class="radar-select" aria-label="${esc(t("sort"))}">${sortOptions}</select>
        <div class="radar-search-wrap">
          ${icon("search")}
          <input id="radar-video-search" type="search" value="${esc(r.query || r.videoQuery)}" placeholder="${esc(t("radar.searchVideos"))}" autocomplete="off">
          <button type="button" class="radar-search-clear" data-radar-clear-search="1"${(r.query || r.videoQuery) ? "" : " hidden"} aria-label="${esc(t("pdoc.clear"))}">×</button>
        </div>
      </div>
    </div>
    ${activeCreatorBanner}
    ${matchedCreatorsHtml}
    ${cardsHtml}
    ${pagerHtml}
  `;
}

function renderRadarCreatorsBody() {
  const r = state.radar;
  const ov = r.overview || {};
  const inactiveCounts = ov.platform_inactive_creator_counts || {};
  const sortOptions = ["fans", "delta_1d", "viral", "latest"].map(k =>
    `<option value="${k}"${r.creatorSort === k ? " selected" : ""}>${esc(t(`radar.sortCreator.${k}`))}</option>`
  ).join("");
  const statusOptions = [
    ["active", `${t("radar.statusActive")} (${ov.active_creators || 0})`],
    ["all", `${t("radar.statusAll")} (${ov.total_creators || 0})`],
    ["inactive", `${t("radar.statusInactive")} (${ov.inactive_creators || 0})`],
  ].map(([k, label]) => `<option value="${k}"${r.creatorStatus === k ? " selected" : ""}>${esc(label)}</option>`).join("");

  const selPlatInactive = r.creatorStatus === "active"
    ? (r.platform === "all" ? 0 : Number(inactiveCounts[r.platform] || 0))
    : 0;
  const inactiveBanner = (selPlatInactive > 0 && r.creators.length === 0) ? `
    <div class="radar-inactive-banner">
      <span>${esc(t("radar.inactiveHint", { n: selPlatInactive }))}</span>
      <button type="button" class="btn small primary" data-radar-show-inactive="1">${esc(t("radar.showInactiveBtn"))}</button>
    </div>` : "";

  const cardsHtml = r.creators.length ? `<div class="radar-creator-grid">${r.creators.map(c => {
    const busy = r.busyKeys.has(c.creator_key);
    const initials = (String(c.nickname || "?").trim().slice(0, 1) || "?").toUpperCase();
    const fansVal = Number(c.follower_count ?? c.current_fans ?? 0);
    const likesRaw = c.total_favorited ?? ((Number(c.total_likes || 0) > 0 && ["douyin", "bilibili", "xiaohongshu"].includes(String(c.platform || "").toLowerCase())) ? Number(c.total_likes) : null);
    const followsRaw = c.following_count ?? (Number(c.follows_count || 0) > 0 ? Number(c.follows_count) : null);
    const maxRatioVal = Number(c.viral_multiplier ?? c.max_score_ratio ?? 0);
    const isXhs = String(c.platform || "").toLowerCase() === "xiaohongshu" || c.likes_label_kind === "likes_collects";
    const delta = formatRadarDelta(c.delta_fans_1d);
    const worksNum = Math.max(Number(c.work_count || 0), Number(c.synced_works_count || 0), Number(c.works_count || 0));
    return `<article class="radar-creator-card" data-creator-key="${esc(c.creator_key)}" data-current-fans="${fansVal}" data-active="${c.active ? "1" : "0"}">
      <div class="radar-creator-top">
        <div class="radar-avatar">${esc(initials)}${platformIcon(c.platform)}</div>
        <div class="radar-creator-id">
          <button type="button" class="radar-creator-name-btn" data-radar-open-creator="${esc(c.creator_key)}" data-radar-creator-name="${esc(c.nickname)}">${esc(c.nickname)}</button>
          <div class="radar-creator-sub">
            <span>${esc(radarPlatformLabel(c.platform))}</span>
            ${c.watch_group ? `<span>· ${esc(c.watch_group)}</span>` : ""}
            ${!c.active ? `<span class="radar-inactive-badge">${esc(t("radar.inactiveBadge"))}</span>` : ""}
          </div>
        </div>
        <button type="button" class="radar-pin-btn" data-radar-pin="${esc(c.creator_key)}" data-pinned="${c.pinned ? "1" : "0"}" aria-pressed="${!!c.pinned}" ${busy ? "disabled" : ""}>
          📌 ${esc(t(c.pinned ? "radar.pinned" : "radar.pin"))}
        </button>
      </div>
      <div class="radar-creator-stats is-six">
        <div class="radar-stat-cell">
          <span>${esc(t("radar.fansLabel"))}</span>
          <strong class="${fansVal > 0 ? "" : "is-muted"}">${esc(fansVal > 0 ? formatCompactCount(fansVal) : "—")}</strong>
        </div>
        <div class="radar-stat-cell">
          <span>${esc(t(isXhs ? "radar.likesCollectsLabel" : "radar.likesLabel"))}</span>
          <strong class="${likesRaw !== null ? "" : "is-muted"}">${esc(formatOptionalCount(likesRaw))}</strong>
        </div>
        <div class="radar-stat-cell">
          <span>${esc(t("radar.followsLabel"))}</span>
          <strong class="${followsRaw !== null ? "" : "is-muted"}">${esc(formatOptionalCount(followsRaw))}</strong>
        </div>
        <div class="radar-stat-cell">
          <span>${esc(t("radar.maxRatioLabel"))}</span>
          <strong class="${maxRatioVal > 0 ? "is-accent" : "is-muted"}">${esc(formatMultiplierValue(maxRatioVal))}</strong>
        </div>
        <div class="radar-stat-cell">
          <span>${esc(t("radar.delta1dLabel"))}</span>
          <strong class="${delta.cls}">${esc(delta.text)}</strong>
        </div>
        <div class="radar-stat-cell">
          <span>${esc(t("radar.viralLabel"))} / ${esc(t("radar.worksLabel"))}</span>
          <strong>${esc(String(c.viral_count || 0))} / ${esc(String(worksNum))}</strong>
        </div>
      </div>
      <div class="radar-creator-foot">
        <span>${c.latest_work_at ? esc(dateText(c.latest_work_at)) : esc(t("radar.neverSynced"))}</span>
        <button type="button" class="btn small" data-radar-open-creator="${esc(c.creator_key)}" data-radar-creator-name="${esc(c.nickname)}">${esc(t("radar.viewWorks"))} →</button>
      </div>
    </article>`;
  }).join("")}</div>` : (inactiveBanner ? "" : `<div class="radar-empty"><h3>${esc(t("radar.emptyCreatorsTitle"))}</h3><p>${esc(t("radar.emptyCreatorsHint"))}</p></div>`);

  const totalPages = Math.max(1, Math.ceil(r.creatorsTotal / r.creatorsLimit));
  const curPage = Math.floor(r.creatorsOffset / r.creatorsLimit) + 1;
  const pagerHtml = r.creatorsTotal > r.creatorsLimit ? `
    <div class="radar-pager">
      <button type="button" class="btn small" data-radar-cpage="prev" ${r.creatorsOffset <= 0 ? "disabled" : ""}>${esc(t("prev"))}</button>
      <span>${curPage} / ${totalPages}</span>
      <button type="button" class="btn small" data-radar-cpage="next" ${(r.creatorsOffset + r.creators.length) >= r.creatorsTotal ? "disabled" : ""}>${esc(t("next"))}</button>
    </div>` : "";

  return `
    <div class="radar-controls">
      <div class="radar-control-row">
        <button type="button" class="radar-chip" data-radar-pinned-only="1" aria-pressed="${r.pinnedOnly}">📌 ${esc(t("radar.pinnedOnly"))}</button>
        <select id="radar-creator-status" class="radar-select" aria-label="${esc(t("radar.statusAll"))}">${statusOptions}</select>
        <select id="radar-creator-sort" class="radar-select" aria-label="${esc(t("sort"))}">${sortOptions}</select>
        <div class="radar-search-wrap">
          ${icon("search")}
          <input id="radar-creator-search" type="search" value="${esc(r.query || r.creatorQuery)}" placeholder="${esc(t("radar.searchCreators"))}" autocomplete="off">
          <button type="button" class="radar-search-clear" data-radar-clear-search="1"${(r.query || r.creatorQuery) ? "" : " hidden"} aria-label="${esc(t("pdoc.clear"))}">×</button>
        </div>
      </div>
    </div>
    ${(String(r.query || r.creatorQuery || "").trim() && r.creatorsInactiveIncluded && r.creators.some(c => !c.active))
      ? `<div class="radar-search-scope-note" data-radar-scope-note="1">${esc(t("gs.autoAllStatusHint"))}</div>`
      : ""}
    <details class="radar-add-box">
      <summary>${esc(t("radar.addCreatorToggle"))}</summary>
      <form id="radar-add-creator-form" class="radar-add-form">
        <label><span>${esc(t("radar.addPlatform"))}</span>
          <select name="platform">
            <option value="youtube">YouTube</option>
            <option value="douyin">${esc(t("radar.plat.douyin"))}</option>
            <option value="xiaohongshu">${esc(t("radar.plat.xiaohongshu"))}</option>
            <option value="bilibili">${esc(t("radar.plat.bilibili"))}</option>
            <option value="x">X</option>
            <option value="wechat">${esc(t("radar.plat.wechat"))}</option>
          </select>
        </label>
        <label><span>${esc(t("radar.addNickname"))}</span><input name="nickname" type="text" maxlength="100" required></label>
        <label><span>${esc(t("radar.addProfileUrl"))}</span><input name="profile_url" type="url" placeholder="https://www.youtube.com/channel/UC..."></label>
        <label><span>${esc(t("radar.addFans"))}</span><input name="current_fans" type="number" min="0" value="0"></label>
        <button type="submit" class="btn primary small">${esc(t("radar.addSubmit"))}</button>
      </form>
    </details>
    ${inactiveBanner}
    ${cardsHtml}
    ${pagerHtml}
  `;
}

function renderRadarDeconsBody() {
  const r = state.radar;
  const ov = r.overview || {};
  const subSwitch = (Number(ov.references_count || 0) > 0 || r.deconSubMode === "refs") ? `
      <div class="radar-chip-group" role="group">
        <button type="button" class="radar-chip" data-radar-dsub="decons" aria-pressed="${r.deconSubMode !== "refs"}">📚 ${esc(t("radar.subDecons"))}${ov.deconstructions_count ? `<small>${Number(ov.deconstructions_count)}</small>` : ""}</button>
        <button type="button" class="radar-chip" data-radar-dsub="refs" aria-pressed="${r.deconSubMode === "refs"}">🔗 ${esc(t("radar.subRefs"))}${ov.references_count ? `<small>${Number(ov.references_count)}</small>` : ""}</button>
      </div>` : "";

  if (r.deconSubMode === "refs") {
    const refCards = r.refs.length ? `<div class="radar-decon-grid">${r.refs.map(rf => {
      const safeUrl = /^https?:\/\//i.test(String(rf.source_url || "")) ? String(rf.source_url) : "";
      return `<article class="radar-decon-card" data-ref-id="${esc(rf.ref_id)}">
        <div class="radar-video-head">
          <h3 class="radar-video-title">${esc(rf.title)}</h3>
          ${rf.folder_name ? `<span class="radar-body-tag">${esc(rf.folder_name)}</span>` : ""}
        </div>
        <div class="radar-video-byline">
          ${platformIcon(rf.platform)}
          <span>${esc(rf.author || radarPlatformLabel(rf.platform))}</span>
          ${rf.published_at ? `<span>· ${esc(dateText(rf.published_at))}</span>` : ""}
        </div>
        ${rf.summary ? `<p class="radar-video-desc">${esc(String(rf.summary).slice(0, 180))}</p>` : ""}
        <div class="radar-video-foot">
          <div class="radar-video-foot-left">
            ${rf.linked_item_id ? `<button type="button" class="btn small primary" data-radar-open-fav-item="${Number(rf.linked_item_id)}">✓ ${esc(t("radar.openInLibrary"))}</button>` : ""}
            ${rf.linked_video_key ? `<button type="button" class="btn small" data-radar-open-video="${esc(rf.linked_video_key)}">📖 ${esc(t("radar.viewDetail"))}</button>` : ""}
          </div>
          ${safeUrl ? `<a class="radar-ext-link" href="${esc(safeUrl)}" target="_blank" rel="noopener noreferrer">↗ ${esc(t("radar.openSource"))}</a>` : ""}
        </div>
      </article>`;
    }).join("")}</div>` : `<div class="radar-empty"><h3>${esc(t("radar.emptyRefsTitle"))}</h3><p>${esc(t("radar.emptyRefsHint"))}</p></div>`;
    const totalPages = Math.max(1, Math.ceil(r.refsTotal / r.refsLimit));
    const curPage = Math.floor(r.refsOffset / r.refsLimit) + 1;
    const pagerHtml = r.refsTotal > r.refsLimit ? `
      <div class="radar-pager">
        <button type="button" class="btn small" data-radar-dpage="prev" ${r.refsOffset <= 0 ? "disabled" : ""}>${esc(t("prev"))}</button>
        <span>${curPage} / ${totalPages}</span>
        <button type="button" class="btn small" data-radar-dpage="next" ${(r.refsOffset + r.refs.length) >= r.refsTotal ? "disabled" : ""}>${esc(t("next"))}</button>
      </div>` : "";
    return `
      <div class="radar-controls">
        <div class="radar-control-row">
          ${subSwitch}
          <div class="radar-search-wrap">
            ${icon("search")}
            <input id="radar-decon-search" type="search" value="${esc(r.query || r.deconQuery)}" placeholder="${esc(t("radar.searchDecons"))}" autocomplete="off">
            <button type="button" class="radar-search-clear" data-radar-clear-search="1"${(r.query || r.deconQuery) ? "" : " hidden"} aria-label="${esc(t("pdoc.clear"))}">×</button>
          </div>
        </div>
      </div>
      ${refCards}
      ${pagerHtml}
    `;
  }

  const cardsHtml = r.decons.length ? `<div class="radar-decon-grid">${r.decons.map((dc, idx) => {
    const safeUrl = /^https?:\/\//i.test(String(dc.source_url || "")) ? String(dc.source_url) : "";
    return `<article class="radar-decon-card is-clickable" data-decon-id="${esc(dc.decon_id)}" data-decon-idx="${idx}">
      <div class="radar-video-head">
        <h3 class="radar-video-title"><button type="button" class="radar-card-open" data-radar-open-decon="${idx}">${esc(dc.title)}</button></h3>
        ${dc.tier ? `<span class="radar-viral-badge">${esc(dc.tier)}</span>` : ""}
      </div>
      <div class="radar-video-byline">
        ${platformIcon(dc.platform)}
        <span>${esc(dc.author || radarPlatformLabel(dc.platform))}</span>
        ${dc.published_at ? `<span>· ${esc(dateText(dc.published_at))}</span>` : ""}
      </div>
      ${dc.hook_formula ? `<div class="radar-decon-hook">${esc(dc.hook_formula)}</div>` : ""}
      <div class="radar-body-tags">
        ${dc.structured_md ? `<span class="radar-body-tag">${esc(t("radar.tagStruct"))}</span>` : ""}
        ${dc.viral_breakdown_md ? `<span class="radar-body-tag is-viral">🔥 ${esc(t("radar.tagViral"))}</span>` : ""}
        ${dc.raw_transcript_md ? `<span class="radar-body-tag">${esc(t("radar.tagTx"))}</span>` : ""}
      </div>
      <div class="radar-video-foot">
        <div class="radar-video-foot-left">
          <button type="button" class="btn small primary" data-radar-open-decon="${idx}">📖 ${esc(t("radar.viewDetail"))}</button>
          ${dc.linked_item_id ? `<button type="button" class="btn small" data-radar-open-fav-item="${Number(dc.linked_item_id)}">✓ ${esc(t("radar.openInLibrary"))}</button>` : ""}
        </div>
        ${safeUrl ? `<a class="radar-ext-link" href="${esc(safeUrl)}" target="_blank" rel="noopener noreferrer">↗ ${esc(t("radar.openSource"))}</a>` : ""}
      </div>
    </article>`;
  }).join("")}</div>` : `<div class="radar-empty"><h3>${esc(t("radar.emptyDeconsTitle"))}</h3><p>${esc(t("radar.emptyDeconsHint"))}</p></div>`;

  const totalPages = Math.max(1, Math.ceil(r.deconsTotal / r.deconsLimit));
  const curPage = Math.floor(r.deconsOffset / r.deconsLimit) + 1;
  const pagerHtml = r.deconsTotal > r.deconsLimit ? `
    <div class="radar-pager">
      <button type="button" class="btn small" data-radar-dpage="prev" ${r.deconsOffset <= 0 ? "disabled" : ""}>${esc(t("prev"))}</button>
      <span>${curPage} / ${totalPages}</span>
      <button type="button" class="btn small" data-radar-dpage="next" ${(r.deconsOffset + r.decons.length) >= r.deconsTotal ? "disabled" : ""}>${esc(t("next"))}</button>
    </div>` : "";

  return `
    <div class="radar-controls">
      <div class="radar-control-row">
        ${subSwitch}
        <div class="radar-search-wrap">
          ${icon("search")}
          <input id="radar-decon-search" type="search" value="${esc(r.query || r.deconQuery)}" placeholder="${esc(t("radar.searchDecons"))}" autocomplete="off">
          <button type="button" class="radar-search-clear" data-radar-clear-search="1"${(r.query || r.deconQuery) ? "" : " hidden"} aria-label="${esc(t("pdoc.clear"))}">×</button>
        </div>
      </div>
    </div>
    ${cardsHtml}
    ${pagerHtml}
  `;
}

function activeQHasCreators(r, activeQuery) {
  return Boolean(activeQuery && Array.isArray(r.matchedCreators) && r.matchedCreators.length > 0);
}

function renderRadarView() {
  const box = $("radar-view");
  if (!box || state.view !== "radar") return;
  const r = state.radar;
  const ov = r.overview || {};
  $("heading").textContent = (r.platform && r.platform !== "all")
    ? `${t("radar")} · ${radarPlatformLabel(r.platform)}`
    : t("radar");
  const activeEl = document.activeElement;
  const preserveFocusId = (activeEl && box.contains(activeEl) && ["radar-video-search", "radar-creator-search", "radar-decon-search"].includes(activeEl.id))
    ? activeEl.id : "";
  if (r.composing && preserveFocusId) {
    r.pendingRender = true;
    return;
  }
  const selStart = preserveFocusId ? activeEl.selectionStart : null;
  const selEnd = preserveFocusId ? activeEl.selectionEnd : selStart;

  const bodyHtml = r.mode === "creators"
    ? renderRadarCreatorsBody()
    : (r.mode === "deconstructions" ? renderRadarDeconsBody() : renderRadarVideosBody());

  box.innerHTML = `
    <div class="radar-strip">
      <div class="radar-strip-metrics">
        <span class="radar-metric-pill">${esc(t("radar.creatorsCount"))} <strong>${Number(ov.active_creators || 0)}</strong>${ov.inactive_creators ? `<small> (+${Number(ov.inactive_creators)})</small>` : ""}</span>
        <span class="radar-metric-pill is-viral">${esc(t("radar.viralCount"))} <strong>${Number(ov.viral_videos || 0)}</strong></span>
        <span class="radar-metric-pill">${esc(t("radar.todayCount"))} <strong>${Number(ov.today_videos || 0)}</strong></span>
        <span class="radar-metric-pill">${esc(t("radar.lastSync"))} <span>${esc(formatRadarSyncTime(ov.last_synced_at))}</span></span>
      </div>
      <div class="radar-strip-actions">
        <div class="radar-mode-tabs" role="group">
          <button type="button" class="radar-mode-tab" data-radar-mode="videos" aria-pressed="${r.mode === "videos"}">🔥 ${esc(t("radar.modeVideos"))}</button>
          <button type="button" class="radar-mode-tab" data-radar-mode="creators" aria-pressed="${r.mode === "creators"}">👥 ${esc(t("radar.modeCreators"))}</button>
          <button type="button" class="radar-mode-tab" data-radar-mode="deconstructions" aria-pressed="${r.mode === "deconstructions"}">📚 ${esc(t("radar.modeDecons"))}${ov.deconstructions_count ? ` <small>${Number(ov.deconstructions_count)}</small>` : ""}</button>
        </div>
        <button type="button" class="btn small" id="radar-refresh-btn" ${r.refreshing ? "disabled" : ""}>
          ${icon("sync")}<span>${esc(t(r.refreshing ? "radar.refreshing" : "radar.refreshPublic"))}</span>
        </button>
      </div>
    </div>
    ${bodyHtml}
  `;

  if (preserveFocusId) {
    const restored = $(preserveFocusId);
    if (restored) {
      restored.focus();
      if (typeof selStart === "number") restored.setSelectionRange(selStart, typeof selEnd === "number" ? selEnd : selStart);
    }
  }
}

let radarSearchTimer = 0;
function setupRadar() {
  const box = $("radar-view");
  if (!box) return;

  box.addEventListener("click", async e => {
    const modeBtn = e.target.closest?.("[data-radar-mode]");
    if (modeBtn) {
      await switchRadarMode(modeBtn.dataset.radarMode);
      return;
    }
    if (e.target.closest?.("#radar-refresh-btn")) {
      if (state.radar.refreshing) return;
      state.radar.refreshing = true;
      renderRadarView();
      try {
        reportAppAction("iclip_sync_trigger", "iclip-radar", {
          target_id: "radar:public_refresh",
          meta: {
            platform: String(state.radar.platform || "all"),
            kind: "radar_refresh_public",
            subview: String(state.radar.mode || "videos"),
          },
        });
        const res = await write("/api/radar/refresh-public", {});
        showToast(t("radar.refreshDone", {
          c: res.creators_checked || 0,
          a: res.videos_added || 0,
          u: res.videos_updated || 0,
        }));
        await loadRadarView();
      } catch (err) {
        error(err);
      } finally {
        state.radar.refreshing = false;
        if (state.view === "radar") renderRadarView();
      }
      return;
    }
    const daysBtn = e.target.closest?.("[data-radar-days]");
    if (daysBtn) {
      state.radar.videoDays = daysBtn.dataset.radarDays || "all";
      state.radar.videosOffset = 0;
      loadRadarVideos().catch(error);
      return;
    }
    if (e.target.closest?.("[data-radar-reset-filters]")) {
      state.radar.videoDays = "all";
      state.radar.platform = "all";
      state.radar.viralOnly = false;
      state.radar.hasBodyOnly = false;
      state.radar.legacyFavOnly = false;
      state.radar.creatorKey = "";
      state.radar.creatorLabel = "";
      setRadarQuery("");
      state.radar.matchedCreators = [];
      state.radar.matchedCreatorsTotal = 0;
      state.radar.videosOffset = 0;
      renderSide();
      loadRadarVideos().catch(error);
      return;
    }
    const clearSearchBtn = e.target.closest?.("[data-radar-clear-search]");
    if (clearSearchBtn) {
      setRadarQuery("");
      state.radar.matchedCreators = [];
      state.radar.matchedCreatorsTotal = 0;
      state.radar.videosOffset = 0;
      state.radar.creatorsOffset = 0;
      state.radar.deconsOffset = 0;
      state.radar.refsOffset = 0;
      const topInp = $("search-input");
      if (topInp && state.view === "radar" && topInp.value) {
        topInp.value = "";
        syncSearchClearBtn();
      }
      const targetId = state.radar.mode === "creators"
        ? "radar-creator-search"
        : (state.radar.mode === "deconstructions" ? "radar-decon-search" : "radar-video-search");
      const loader = state.radar.mode === "creators"
        ? loadRadarCreators
        : (state.radar.mode === "deconstructions" ? loadRadarDeconstructions : loadRadarVideos);
      loader().then(() => $(targetId)?.focus()).catch(error);
      return;
    }
    if (e.target.closest?.("[data-radar-viral-only]")) {
      state.radar.viralOnly = !state.radar.viralOnly;
      state.radar.videosOffset = 0;
      loadRadarVideos().catch(error);
      return;
    }
    if (e.target.closest?.("[data-radar-has-body]")) {
      state.radar.hasBodyOnly = !state.radar.hasBodyOnly;
      state.radar.videosOffset = 0;
      loadRadarVideos().catch(error);
      return;
    }
    if (e.target.closest?.("[data-radar-legacy-fav]")) {
      state.radar.legacyFavOnly = !state.radar.legacyFavOnly;
      state.radar.videosOffset = 0;
      loadRadarVideos().catch(error);
      return;
    }
    const dsub = e.target.closest?.("[data-radar-dsub]");
    if (dsub) {
      state.radar.deconSubMode = dsub.dataset.radarDsub === "refs" ? "refs" : "decons";
      state.radar.deconsOffset = 0;
      state.radar.refsOffset = 0;
      renderSide();
      loadRadarDeconstructions().catch(error);
      return;
    }
    if (e.target.closest?.("[data-radar-show-inactive]")) {
      state.radar.creatorStatus = "inactive";
      state.radar.creatorsOffset = 0;
      renderSide();
      loadRadarCreators().catch(error);
      return;
    }
    const qBadgeBtn = e.target.closest?.("[data-queue-badge-action]");
    if (qBadgeBtn) {
      e.stopPropagation();
      if (qBadgeBtn.dataset.queueBadgeAction === "retry") {
        retryQueueJob(qBadgeBtn.dataset.queueId || "").catch(error);
      } else {
        openQueueDrawer();
      }
      return;
    }
    const openVidBtn = e.target.closest?.("[data-radar-open-video]");
    if (openVidBtn) {
      e.stopPropagation();
      openRadarVideoDetail(openVidBtn.dataset.radarOpenVideo || "", openVidBtn.dataset.radarOpenTab || "").catch(error);
      return;
    }
    const openDeconBtn = e.target.closest?.("[data-radar-open-decon]");
    if (openDeconBtn) {
      e.stopPropagation();
      const idx = Number(openDeconBtn.dataset.radarOpenDecon);
      openRadarDeconDetail(state.radar.decons[idx]).catch(error);
      return;
    }
    const openFavBtn = e.target.closest?.("[data-radar-open-fav-item]");
    if (openFavBtn) {
      e.stopPropagation();
      const iid = Number(openFavBtn.dataset.radarOpenFavItem);
      if (iid > 0) openItemModal(iid, "structured").catch(error);
      return;
    }
    const dpage = e.target.closest?.("[data-radar-dpage]");
    if (dpage) {
      const dir = dpage.dataset.radarDpage === "next" ? 1 : -1;
      if (state.radar.deconSubMode === "refs") {
        state.radar.refsOffset = Math.max(0, state.radar.refsOffset + dir * state.radar.refsLimit);
      } else {
        state.radar.deconsOffset = Math.max(0, state.radar.deconsOffset + dir * state.radar.deconsLimit);
      }
      loadRadarDeconstructions().catch(error);
      return;
    }
    if (e.target.closest?.("[data-radar-clear-creator]")) {
      state.radar.creatorProfileSeq += 1;
      state.radar.creatorProfileKeyInFlight = "";
      state.radar.creatorProfileLoading = false;
      state.radar.creatorKey = "";
      state.radar.creatorLabel = "";
      state.radar.creatorProfile = null;
      state.radar.creatorBioExpanded = false;
      state.radar.videosOffset = 0;
      loadRadarVideos().catch(error);
      return;
    }
    if (e.target.closest?.("[data-radar-bio-toggle]")) {
      state.radar.creatorBioExpanded = !state.radar.creatorBioExpanded;
      renderRadarView();
      return;
    }
    if (e.target.closest?.("[data-radar-pinned-only]")) {
      state.radar.pinnedOnly = !state.radar.pinnedOnly;
      state.radar.creatorsOffset = 0;
      loadRadarCreators().catch(error);
      return;
    }
    const openCreator = e.target.closest?.("[data-radar-open-creator]");
    if (openCreator) {
      const ck = openCreator.dataset.radarOpenCreator || "";
      state.radar.creatorKey = ck;
      state.radar.creatorLabel = openCreator.dataset.radarCreatorName || ck;
      state.radar.creatorProfile = null;
      state.radar.creatorBioExpanded = false;
      state.radar.videoDays = "all";
      state.radar.viralOnly = false;
      state.radar.hasBodyOnly = false;
      state.radar.legacyFavOnly = false;
      setRadarQuery("");
      state.radar.matchedCreators = [];
      state.radar.matchedCreatorsTotal = 0;
      state.radar.mode = "videos";
      state.radar.videosOffset = 0;
      renderSide();
      loadRadarVideos().catch(error);
      return;
    }
    const pinBtn = e.target.closest?.("[data-radar-pin]");
    if (pinBtn) {
      const ck = pinBtn.dataset.radarPin || "";
      if (!ck || state.radar.busyKeys.has(ck)) return;
      const nextPinned = pinBtn.dataset.pinned !== "1";
      state.radar.busyKeys.add(ck);
      renderRadarView();
      try {
        await write(`/api/radar/creators/${encodeURIComponent(ck)}`, { pinned: nextPinned }, "PATCH");
        if (state.radar.creatorProfile && state.radar.creatorProfile.creator_key === ck) {
          state.radar.creatorProfile.pinned = nextPinned ? 1 : 0;
        }
        await loadRadarOverview();
        if (state.radar.mode === "creators") await loadRadarCreators();
      } catch (err) {
        error(err);
      } finally {
        state.radar.busyKeys.delete(ck);
        if (state.view === "radar") renderRadarView();
      }
      return;
    }
    const clipBtn = e.target.closest?.("[data-radar-clip]");
    if (clipBtn) {
      e.stopPropagation();
      const vk = clipBtn.dataset.radarClip || "";
      if (!vk || state.radar.busyKeys.has(vk)) return;
      state.radar.busyKeys.add(vk);
      renderRadarView();
      try {
        const res = await write(`/api/radar/videos/${encodeURIComponent(vk)}/clip`, {});
        const target = state.radar.videos.find(x => x.video_key === vk);
        reportAppAction("iclip_radar_clip", "iclip-radar", {
          target_id: `radar:${String(vk).split(/[?#]/, 1)[0].slice(0, 120)}`,
          meta: {
            platform: platformKey(target?.platform || "web"),
            kind: res?.already_in_favorites ? "already_saved" : "clipped",
            subview: "radar",
          },
        });
        if (target) {
          target.in_favorites = 1;
          if (res.favorite_item_id || res.item?.id) {
            target.favorite_item_id = Number(res.favorite_item_id || res.item.id);
          }
        }
        showToast(t(res.already_in_favorites ? "radar.clipAlready" : "radar.clipSuccess"));
        await loadOverview();
      } catch (err) {
        error(err);
      } finally {
        state.radar.busyKeys.delete(vk);
        if (state.view === "radar") renderRadarView();
      }
      return;
    }
    const vpage = e.target.closest?.("[data-radar-vpage]");
    if (vpage) {
      const dir = vpage.dataset.radarVpage === "next" ? 1 : -1;
      state.radar.videosOffset = Math.max(0, state.radar.videosOffset + dir * state.radar.videosLimit);
      loadRadarVideos().catch(error);
      return;
    }
    const cpage = e.target.closest?.("[data-radar-cpage]");
    if (cpage) {
      const dir = cpage.dataset.radarCpage === "next" ? 1 : -1;
      state.radar.creatorsOffset = Math.max(0, state.radar.creatorsOffset + dir * state.radar.creatorsLimit);
      loadRadarCreators().catch(error);
      return;
    }
    // Card-body click: open unified detail reader (ignoring clicks on independent links/buttons/controls)
    if (!e.target.closest?.("a[href], button, input, select, textarea, summary")) {
      const vCard = e.target.closest?.(".radar-video-card[data-video-key]");
      if (vCard?.dataset.videoKey) {
        openRadarVideoDetail(vCard.dataset.videoKey).catch(error);
        return;
      }
      const dCard = e.target.closest?.(".radar-decon-card[data-decon-idx]");
      if (dCard) {
        const idx = Number(dCard.dataset.deconIdx);
        if (Number.isFinite(idx) && state.radar.decons[idx]) {
          openRadarDeconDetail(state.radar.decons[idx]).catch(error);
        }
      }
    }
  });

  box.addEventListener("change", e => {
    if (e.target.id === "radar-video-sort") {
      state.radar.videoSort = e.target.value || "score";
      state.radar.videosOffset = 0;
      loadRadarVideos().catch(error);
      return;
    }
    if (e.target.id === "radar-creator-sort") {
      state.radar.creatorSort = e.target.value || "fans";
      state.radar.creatorsOffset = 0;
      loadRadarCreators().catch(error);
      return;
    }
    if (e.target.id === "radar-creator-status") {
      state.radar.creatorStatus = e.target.value || "active";
      state.radar.creatorsOffset = 0;
      renderSide();
      loadRadarCreators().catch(error);
    }
  });

  function scheduleRadarSearch(targetId, delay = 200) {
    clearTimeout(radarSearchTimer);
    radarSearchTimer = setTimeout(() => {
      if (targetId === "radar-video-search") {
        state.radar.videosOffset = 0;
        loadRadarVideos().catch(error);
      } else if (targetId === "radar-creator-search") {
        state.radar.creatorsOffset = 0;
        loadRadarCreators().catch(error);
      } else if (targetId === "radar-decon-search") {
        state.radar.deconsOffset = 0;
        state.radar.refsOffset = 0;
        loadRadarDeconstructions().catch(error);
      }
    }, delay);
  }
  box.addEventListener("compositionstart", e => {
    if (!["radar-video-search", "radar-creator-search", "radar-decon-search"].includes(e.target.id)) return;
    state.radar.composing = true;
    clearTimeout(radarSearchTimer);
  });
  box.addEventListener("compositionend", e => {
    if (!["radar-video-search", "radar-creator-search", "radar-decon-search"].includes(e.target.id)) return;
    state.radar.composing = false;
    setRadarQuery(e.target.value);
    const clr = e.target.closest?.(".radar-search-wrap")?.querySelector?.("[data-radar-clear-search]");
    if (clr) clr.hidden = !e.target.value;
    if (state.radar.pendingRender) {
      state.radar.pendingRender = false;
      renderRadarView();
    }
    scheduleRadarSearch(e.target.id, 120);
  });
  box.addEventListener("input", e => {
    if (!["radar-video-search", "radar-creator-search", "radar-decon-search"].includes(e.target.id)) return;
    if (e.isComposing || state.radar.composing) return;
    setRadarQuery(e.target.value);
    const clr = e.target.closest?.(".radar-search-wrap")?.querySelector?.("[data-radar-clear-search]");
    if (clr) clr.hidden = !e.target.value;
    scheduleRadarSearch(e.target.id, 200);
  });
  box.addEventListener("keydown", e => {
    if (!["radar-video-search", "radar-creator-search", "radar-decon-search"].includes(e.target.id)) return;
    if (e.isComposing || state.radar.composing) return;
    if (e.key === "Escape" && e.target.value) {
      e.preventDefault();
      setRadarQuery("");
      e.target.value = "";
      const clr = e.target.closest?.(".radar-search-wrap")?.querySelector?.("[data-radar-clear-search]");
      if (clr) clr.hidden = true;
      scheduleRadarSearch(e.target.id, 0);
    } else if (e.key === "Enter") {
      e.preventDefault();
      setRadarQuery(e.target.value);
      scheduleRadarSearch(e.target.id, 0);
    }
  });

  box.addEventListener("submit", async e => {
    if (e.target.id !== "radar-add-creator-form") return;
    e.preventDefault();
    const fd = new FormData(e.target);
    const payload = {
      platform: String(fd.get("platform") || "youtube"),
      nickname: String(fd.get("nickname") || "").trim(),
      profile_url: String(fd.get("profile_url") || "").trim(),
      current_fans: Number(fd.get("current_fans") || 0) || 0,
    };
    if (!payload.nickname) return;
    try {
      await write("/api/radar/creators", payload);
      showToast(t("radar.creatorAdded"));
      e.target.reset();
      await loadRadarView();
    } catch (err) {
      error(err);
    }
  });
}

function syncSearchClearBtn() {
  const input = $("search-input");
  const clearBtn = $("search-clear-btn");
  const hasVal = Boolean(input && input.value);
  if (clearBtn) clearBtn.hidden = !hasVal;
  const kbd = input?.closest?.(".search")?.querySelector?.("kbd");
  if (kbd) kbd.hidden = hasVal;
}

function closeGlobalSearchPanel() {
  const panel = $("global-search-panel");
  const input = $("search-input");
  state.globalSearch.open = false;
  state.globalSearch.activeIndex = -1;
  if (panel) panel.hidden = true;
  if (input?.setAttribute) input.setAttribute("aria-expanded", "false");
}

function setGlobalSearchActiveIndex(nextIdx) {
  const panel = $("global-search-panel");
  if (!panel) return;
  const rows = [...panel.querySelectorAll(".gs-row")];
  if (!rows.length) {
    state.globalSearch.activeIndex = -1;
    return;
  }
  const wrapped = ((nextIdx % rows.length) + rows.length) % rows.length;
  state.globalSearch.activeIndex = wrapped;
  rows.forEach((el, idx) => {
    const active = idx === wrapped;
    el.classList.toggle("is-active", active);
    if (active && typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "nearest" });
  });
}

function renderGlobalSearchPanel() {
  const panel = $("global-search-panel");
  const input = $("search-input");
  if (!panel) return;
  const gs = state.globalSearch;
  if (!gs.open || !gs.query) {
    panel.hidden = true;
    if (input?.setAttribute) input.setAttribute("aria-expanded", "false");
    return;
  }
  panel.hidden = false;
  if (input?.setAttribute) input.setAttribute("aria-expanded", "true");
  if (gs.loading && !gs.data) {
    panel.innerHTML = `<div class="gs-empty">${esc(t("gs.loading"))}</div>`;
    return;
  }
  const data = gs.data || {};
  const q = gs.query;
  const creators = Array.isArray(data.creators) ? data.creators : [];
  const creatorsTotal = Number(data.creators_total || creators.length);
  const radarVideos = Array.isArray(data.radar_videos) ? data.radar_videos : [];
  const radarTotal = Number(data.radar_videos_total || radarVideos.length);
  const items = Array.isArray(data.items) ? data.items : [];
  const itemsTotal = Number(data.items_total || items.length);

  if (!creators.length && !radarVideos.length && !items.length) {
    panel.innerHTML = gs.loading
      ? `<div class="gs-empty">${esc(t("gs.loading"))}</div>`
      : `<div class="gs-empty">${esc(t("gs.empty"))}</div>`;
    return;
  }

  const sections = [];
  if (creators.length) {
    const cRows = creators.map((c, idx) => {
      const nick = String(c.nickname || c.author || c.creator_key || "");
      const initial = (Array.from(nick.trim())[0] || "?").toUpperCase();
      const fans = Number(c.follower_count ?? c.current_fans ?? 0);
      const ratio = Number(c.viral_multiplier ?? c.max_score_ratio ?? 0);
      const works = Math.max(Number(c.works_count || 0), Number(c.synced_works_count || 0), Number(c.favorite_count || 0));
      const srcLabel = c.source === "both" ? t("gs.sourceBoth") : (c.source === "radar" ? t("gs.sourceRadar") : t("gs.sourceFav"));
      return `<button type="button" class="gs-row" data-gs-creator="${idx}">
        <span class="gs-row-avatar">${esc(initial)}</span>
        <span class="gs-row-main">
          <span class="gs-row-title">${highlightMatch(nick, q)}</span>
          <span class="gs-row-sub">
            ${platformIcon(c.platform, "plat-sm")}
            <span>${esc(radarPlatformLabel(c.platform))}</span>
            <span class="gs-pill">${esc(srcLabel)}</span>
            ${!c.active ? `<span class="gs-pill is-inactive">${esc(t("radar.inactiveBadge"))}</span>` : ""}
          </span>
        </span>
        <span class="gs-row-tail">
          ${fans > 0 ? `<span>${esc(formatCompactCount(fans))}</span>` : ""}
          ${ratio >= 1.2 ? `<span class="gs-pill is-viral">${ratio.toFixed(1)}×</span>` : ""}
          ${works > 0 ? `<span>${esc(String(works))}</span>` : ""}
        </span>
      </button>`;
    }).join("");
    sections.push(`<div class="gs-section">
      <div class="gs-section-head">
        <span class="gs-section-title">👤 ${esc(t("gs.creators"))} <span class="gs-section-count">${creatorsTotal}</span></span>
        ${creatorsTotal > 0 ? `<button type="button" class="gs-section-more" data-gs-jump-radar="creators">${esc(t("gs.viewAllCreators", { n: creatorsTotal }))}</button>` : ""}
      </div>
      ${cRows}
    </div>`);
  }

  if (radarVideos.length) {
    const vRows = radarVideos.map(v => {
      const ratio = Number(v.score_ratio || 0);
      return `<button type="button" class="gs-row" data-gs-radar-video="${esc(v.video_key)}">
        <span class="gs-row-plat">${platformIcon(v.platform, "plat-sm")}</span>
        <span class="gs-row-main">
          <span class="gs-row-title">${highlightMatch(v.title || "", q)}</span>
          <span class="gs-row-sub">
            <span class="gs-row-sub-text">${highlightMatch(v.author_nickname || "", q)}${v.published_at ? ` · ${esc(dateText(v.published_at))}` : ""}</span>
            ${v.in_favorites ? `<span class="gs-pill">✓ ${esc(t("radar.clipped"))}</span>` : ""}
          </span>
        </span>
        <span class="gs-row-tail">
          ${(v.is_viral || ratio >= 1.2) ? `<span class="gs-pill is-viral">${ratio >= 1.2 ? `${ratio.toFixed(1)}×` : esc(t("radar.viralTag"))}</span>` : ""}
        </span>
      </button>`;
    }).join("");
    sections.push(`<div class="gs-section">
      <div class="gs-section-head">
        <span class="gs-section-title">🔥 ${esc(t("gs.radarVideos"))} <span class="gs-section-count">${radarTotal}</span></span>
        ${radarTotal > 0 ? `<button type="button" class="gs-section-more" data-gs-jump-radar="videos">${esc(t("gs.viewAllVideos", { n: radarTotal }))}</button>` : ""}
      </div>
      ${vRows}
    </div>`);
  }

  if (items.length) {
    const iRows = items.map(it => {
      const subParts = [];
      if (it.author) subParts.push(highlightMatch(it.author, q));
      if (it.folder_name) subParts.push(`<span class="gs-pill">${esc(it.folder_name)}</span>`);
      const snippet = it.match_quote ? `<span class="gs-row-sub-text">${highlightMatch(it.match_quote, q)}</span>` : "";
      return `<button type="button" class="gs-row" data-gs-item="${Number(it.id)}">
        <span class="gs-row-plat">${platformIcon(it.platform, "plat-sm")}</span>
        <span class="gs-row-main">
          <span class="gs-row-title">${highlightMatch(it.title || "", q)}</span>
          <span class="gs-row-sub">${subParts.join(" ")}${snippet}</span>
        </span>
      </button>`;
    }).join("");
    sections.push(`<div class="gs-section">
      <div class="gs-section-head">
        <span class="gs-section-title">📚 ${esc(t("gs.items"))} <span class="gs-section-count">${itemsTotal}</span></span>
      </div>
      ${iRows}
    </div>`);
  }

  panel.innerHTML = `${sections.join("")}<div class="gs-foot"><span>${esc(t("gs.escHint"))}</span></div>`;
  gs.activeIndex = -1;
}

async function runGlobalSearch(rawQuery) {
  const q = String(rawQuery || "").trim();
  const gs = state.globalSearch;
  const seq = ++gs.seq;
  gs.query = q;
  if (!q) {
    gs.loading = false;
    gs.data = null;
    closeGlobalSearchPanel();
    return;
  }
  gs.open = true;
  gs.loading = true;
  gs.error = "";
  renderGlobalSearchPanel();
  try {
    const res = await api(`/api/search?q=${encodeURIComponent(q)}&creator_limit=8&radar_limit=6&limit=6`);
    if (seq !== gs.seq || String($("search-input")?.value || "").trim() !== q) return;
    gs.data = res;
    gs.loading = false;
    renderGlobalSearchPanel();
  } catch (err) {
    if (seq !== gs.seq) return;
    gs.loading = false;
    gs.error = err?.message || "";
    renderGlobalSearchPanel();
  }
}

async function openRadarCreatorPage(creatorKey, author = "", platform = "") {
  const ck = String(creatorKey || "").trim();
  if (!ck) return;
  if ($("detail-modal")?.open) {
    try { await closeReader(); } catch (err) { error(err); return; }
  }
  hideSidebar();
  if (activeModule(state.view) === "library") snapshotLibraryMemory();
  state.view = "radar";
  state.creatorHomeSeq += 1;
  state.creatorHome = { author: "", platform: "", subtab: "works30", sort: "newest", bioExpanded: false, data: null, loading: false, error: "", seq: state.creatorHomeSeq };
  state.radar.mode = "videos";
  state.radar.platform = "all";
  state.radar.videoDays = "all";
  state.radar.viralOnly = false;
  state.radar.hasBodyOnly = false;
  state.radar.legacyFavOnly = false;
  setRadarQuery("");
  state.radar.matchedCreators = [];
  state.radar.matchedCreatorsTotal = 0;
  state.radar.videosOffset = 0;
  state.radar.creatorKey = ck;
  state.radar.creatorLabel = author || ck;
  state.radar.creatorProfile = null;
  state.radar.creatorBioExpanded = false;
  for (const id of ["creator-home", "layers-board", "chats-view", "folder-breadcrumb", "selection", "empty", "pages", "empty-trash", "mark-scope-read-btn", "item-grid"]) {
    if ($(id)) $(id).hidden = true;
  }
  for (const fid of ["folder-filter-label", "teardown-filter-label", "stage-label", "sort-label"]) {
    if ($(fid)) $(fid).hidden = true;
  }
  if ($("radar-view")) $("radar-view").hidden = false;
  renderXTypeBar();
  renderSide();
  updateBatchBar();
  renderRadarView();
  window.scrollTo(0, 0);
  reportAppPageView("radar", { subview: "videos" });
  loadRadarOverview().catch(() => {});
  await Promise.all([
    loadRadarCreatorProfile(ck, { force: true }),
    loadRadarVideos(),
  ]);
}

async function openGlobalSearchCreator(creatorKey, author = "", platform = "", source = "") {
  closeGlobalSearchPanel();
  if (creatorKey) {
    return openRadarCreatorPage(creatorKey, author, platform);
  }
  return openCreatorHome(author, platform);
}

/* Waiting Queue: Single-Source-of-Truth Snapshot, Topbar Pill, Card Badges & Drawer (Item 521 / D-11) */
function formatQueueSeconds(rawSec) {
  const sec = Math.max(0, Math.floor(Number(rawSec) || 0));
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  if (m < 60) return s > 0 ? `${m}m${String(s).padStart(2, "0")}s` : `${m}m`;
  const h = Math.floor(m / 60);
  const remM = m % 60;
  return `${h}h${String(remM).padStart(2, "0")}m`;
}
function formatQueueClock(isoStr) {
  if (!isoStr) return "";
  const dt = new Date(isoStr);
  if (Number.isNaN(dt.getTime())) return "";
  return dt.toLocaleTimeString(currentLang === "zh" ? "zh-CN" : "en-US", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}
function liveQueueSeconds(isoStr, fallbackSec = 0) {
  if (!isoStr) return Math.max(0, Math.floor(Number(fallbackSec) || 0));
  const startedMs = Date.parse(isoStr);
  if (!Number.isFinite(startedMs)) return Math.max(0, Math.floor(Number(fallbackSec) || 0));
  const estServerNow = Date.now() + (state.queue.serverOffsetMs || 0);
  return Math.max(0, Math.floor((estServerNow - startedMs) / 1000));
}
function queueTargetMapKey(targetType, targetKey) {
  return `${String(targetType || "item")}:${String(targetKey || "")}`;
}
function hasQueueStateFor(targetType, targetKey) {
  const k = queueTargetMapKey(targetType, targetKey);
  return state.queue.runningMap.has(k) || state.queue.queuedMap.has(k) || state.queue.failedMap.has(k);
}
function buildCardQueueBadgeInner(targetType, targetKey) {
  const k = queueTargetMapKey(targetType, targetKey);
  const run = state.queue.runningMap.get(k);
  if (run) {
    const step = String(run.current_step || run.job_type || "").trim();
    const secStr = formatQueueSeconds(liveQueueSeconds(run.started_at, run.elapsed_sec));
    const txt = t("queue.cardRunning", { step, t: secStr });
    return `<button type="button" class="q-card-badge is-running" data-action="open-queue" data-queue-badge-action="open" data-queue-id="${esc(run.id)}" title="${esc(txt)}">${esc(txt)}</button>`;
  }
  const queued = state.queue.queuedMap.get(k);
  if (queued) {
    const txt = t("queue.cardQueued", { pos: Number(queued.position || 1) });
    return `<button type="button" class="q-card-badge is-queued" data-action="open-queue" data-queue-badge-action="open" data-queue-id="${esc(queued.id)}" title="${esc(txt)}">${esc(txt)}</button>`;
  }
  const failed = state.queue.failedMap.get(k);
  if (failed) {
    const txt = t("queue.cardFailed");
    const reason = String(failed.error_message || txt);
    return `<button type="button" class="q-card-badge is-failed" data-action="retry-queue" data-queue-badge-action="retry" data-queue-id="${esc(failed.id)}" title="${esc(reason)}">${esc(txt)}</button>`;
  }
  return "";
}
function renderCardQueueBadge(targetType, targetKey) {
  const key = queueTargetMapKey(targetType, targetKey);
  const inner = buildCardQueueBadgeInner(targetType, targetKey);
  return `<span class="card-queue-slot" data-queue-slot="${esc(key)}">${inner}</span>`;
}
function syncQueueCardBadges() {
  document.querySelectorAll?.(".card-queue-slot[data-queue-slot]").forEach(slot => {
    const rawKey = String(slot.dataset.queueSlot || "");
    const sep = rawKey.indexOf(":");
    if (sep <= 0) return;
    const tt = rawKey.slice(0, sep);
    const tk = rawKey.slice(sep + 1);
    const nextHtml = buildCardQueueBadgeInner(tt, tk);
    if (slot.innerHTML !== nextHtml) slot.innerHTML = nextHtml;
  });
}
function indexQueueSnapshot(snap) {
  const runMap = new Map();
  const qMap = new Map();
  const fMap = new Map();
  const running = Array.isArray(snap?.running) ? snap.running : [];
  const queued = Array.isArray(snap?.queued) ? snap.queued : [];
  const failed = Array.isArray(snap?.recent_failed) ? snap.recent_failed : [];
  for (const r of running) runMap.set(queueTargetMapKey(r.target_type, r.target_key), r);
  for (const q of queued) {
    const k = queueTargetMapKey(q.target_type, q.target_key);
    if (!runMap.has(k) && !qMap.has(k)) qMap.set(k, q);
  }
  for (const f of failed) {
    const k = queueTargetMapKey(f.target_type, f.target_key);
    if (!runMap.has(k) && !qMap.has(k) && !fMap.has(k)) fMap.set(k, f);
  }
  state.queue.runningMap = runMap;
  state.queue.queuedMap = qMap;
  state.queue.failedMap = fMap;
}
function renderQueuePill() {
  const btn = $("queue-btn");
  const textEl = $("queue-btn-text");
  const failEl = $("queue-btn-fail");
  if (!btn || !textEl || !failEl) return;
  const s = state.queue.snapshot?.summary || {};
  const r = Number(s.running_count || 0);
  const q = Number(s.queued_count || 0);
  const f = Number(s.failed_count || 0);
  const isActive = r > 0 || q > 0;
  btn.classList.toggle("is-active", isActive);
  btn.classList.toggle("is-idle", !isActive && f === 0);
  btn.classList.toggle("has-failed", f > 0);
  if (r > 0 && q > 0) textEl.textContent = t("queue.pillActive", { r, q });
  else if (r > 0) textEl.textContent = t("queue.pillRunning", { r });
  else if (q > 0) textEl.textContent = t("queue.pillQueued", { q });
  else textEl.textContent = t("queue.idle");
  if (f > 0) {
    failEl.textContent = t("queue.pillFail", { f });
    failEl.hidden = false;
  } else {
    failEl.textContent = "";
    failEl.hidden = true;
  }
  const ariaParts = [t("queue.drawerTitle"), textEl.textContent];
  if (f > 0) ariaParts.push(failEl.textContent);
  btn.title = ariaParts.join(" · ");
  btn.setAttribute("aria-label", btn.title);
}
function renderQueueStepTrack(stepIndex, stepTotal) {
  const total = Math.max(1, Math.min(8, Number(stepTotal) || 1));
  const cur = Math.max(1, Math.min(total, Number(stepIndex) || 1));
  const segs = [];
  for (let i = 1; i <= total; i++) {
    const cls = i < cur ? "is-done" : (i === cur ? "is-active" : "");
    segs.push(`<span class="q-step-seg${cls ? " " + cls : ""}"></span>`);
  }
  return `<div class="q-step-track" aria-hidden="true">${segs.join("")}</div>`;
}
function queueTargetChip(entry) {
  const tt = entry.target_type === "radar" ? "radar" : "item";
  const label = t(tt === "radar" ? "queue.targetRadar" : "queue.targetItem");
  return `<span class="q-target-chip">${platformIcon(entry.platform || "web", "plat-sm")}<span>${esc(label)}</span></span>`;
}
function renderQueueDrawer() {
  const body = $("queue-drawer-body");
  const kpi = $("queue-kpi-bar");
  const sumEl = $("queue-summary");
  const liveEl = $("queue-live-indicator");
  const procBtn = $("process-pending-btn");
  const retryBtn = $("retry-failed-btn");
  const clearBtn = $("queue-clear-recent-btn");
  if (!body || !kpi) return;

  const snap = state.queue.snapshot || {
    summary: { running_count: 0, queued_count: 0, failed_count: 0, done_recent_count: 0 },
    running: [],
    queued: [],
    recent_failed: [],
    recent_done: [],
  };
  const s = snap.summary || {};
  const rCnt = Number(s.running_count || 0);
  const qCnt = Number(s.queued_count || 0);
  const fCnt = Number(s.failed_count || 0);
  const dCnt = Number(s.done_recent_count || 0);
  const running = Array.isArray(snap.running) ? snap.running : [];
  const queued = Array.isArray(snap.queued) ? snap.queued : [];
  const failed = Array.isArray(snap.recent_failed) ? snap.recent_failed : [];
  const done = Array.isArray(snap.recent_done) ? snap.recent_done : [];

  if (liveEl) {
    liveEl.textContent = t("queue.live");
    liveEl.hidden = !(rCnt > 0 || qCnt > 0);
  }
  if (sumEl) {
    sumEl.textContent = (rCnt || qCnt || fCnt || dCnt)
      ? t("queue.summaryActive", { r: rCnt, q: qCnt, f: fCnt, d: dCnt })
      : t("queue.summaryIdle");
  }
  kpi.innerHTML = [
    ["is-running", rCnt, t("queue.kpiRunning")],
    ["is-queued", qCnt, t("queue.kpiQueued")],
    ["is-failed", fCnt, t("queue.kpiFailed")],
    ["is-done", dCnt, t("queue.kpiDone")],
  ].map(([cls, n, lbl]) =>
    `<div class="q-kpi ${cls}${n > 0 ? " is-nonzero" : ""}"><strong class="q-kpi-num">${n}</strong><span class="q-kpi-label">${esc(lbl)}</span></div>`
  ).join("");

  const busy = !!state.queue.busyAction;
  if (procBtn) {
    procBtn.hidden = demo;
    procBtn.disabled = busy || qCnt === 0;
  }
  if (retryBtn) {
    retryBtn.hidden = fCnt === 0;
    retryBtn.disabled = busy || fCnt === 0;
  }
  if (clearBtn) {
    clearBtn.hidden = dCnt === 0;
    clearBtn.disabled = busy || dCnt === 0;
  }

  const sections = [];
  if (running.length) {
    const cards = running.map(r => {
      const elapsed = formatQueueSeconds(liveQueueSeconds(r.started_at, r.elapsed_sec));
      const stepTotal = Math.max(1, Number(r.step_total || 1));
      const stepIdx = Math.max(1, Math.min(stepTotal, Number(r.step_index || 1)));
      const stepLabel = String(r.current_step || r.job_type || "");
      return `<article class="q-running-card" data-queue-running-id="${esc(r.id)}">
        <div class="q-card-top">
          ${queueTargetChip(r)}
          <span class="q-type-chip">${esc(r.job_type || "")}</span>
          <span class="q-elapsed-chip" data-q-elapsed-from="${esc(r.started_at || "")}" data-q-fallback="${Number(r.elapsed_sec || 0)}">${esc(elapsed)}</span>
        </div>
        <button type="button" class="q-item-title-btn" data-q-open-target="${esc(r.target_type)}" data-q-open-key="${esc(r.target_key)}">${esc(r.title || r.target_key)}</button>
        <div class="q-step-meta">
          <span class="q-step-label">${esc(stepLabel)}</span>
          <span class="q-step-count">${esc(t("queue.stepFmt", { i: stepIdx, t: stepTotal }))}</span>
        </div>
        ${renderQueueStepTrack(stepIdx, stepTotal)}
      </article>`;
    }).join("");
    sections.push(`<section class="q-section">
      <div class="q-section-head"><h3 class="q-section-title">${esc(t("queue.secRunning"))} <span class="q-section-count">${rCnt}</span></h3></div>
      ${cards}
    </section>`);
  }

  if (queued.length) {
    const rows = queued.map(q => {
      const pos = Number(q.position || 1);
      const waitTxt = t("queue.waitFmt", { t: formatQueueSeconds(liveQueueSeconds(q.queued_at, q.wait_sec)) });
      return `<article class="q-queued-row" data-queue-queued-id="${esc(q.id)}" data-queue-pos="${pos}">
        <span class="q-pos-badge${pos === 1 ? " is-top" : ""}">#${pos}</span>
        <div class="q-row-main">
          <button type="button" class="q-item-title-btn" data-q-open-target="${esc(q.target_type)}" data-q-open-key="${esc(q.target_key)}">${esc(q.title || q.target_key)}</button>
          <div class="q-row-sub">
            ${queueTargetChip(q)}
            <span class="q-type-chip">${esc(q.job_type || "")}</span>
            <span data-q-wait-from="${esc(q.queued_at || "")}" data-q-fallback="${Number(q.wait_sec || 0)}">${esc(waitTxt)}</span>
          </div>
          <div class="q-row-actions">
            ${pos > 1 ? `<button type="button" class="btn small" data-q-prioritize="${esc(q.id)}" ${busy ? "disabled" : ""}>${esc(t("queue.prioritize"))}</button>` : ""}
            <button type="button" class="btn small danger" data-q-cancel="${esc(q.id)}" ${busy ? "disabled" : ""}>${esc(t("queue.cancel"))}</button>
          </div>
        </div>
      </article>`;
    }).join("");
    sections.push(`<section class="q-section">
      <div class="q-section-head"><h3 class="q-section-title">${esc(t("queue.secQueued"))} <span class="q-section-count">${qCnt}</span></h3></div>
      <div class="q-queued-list">${rows}</div>
    </section>`);
  }

  if (failed.length) {
    const cards = failed.map(f => {
      const fTime = formatQueueClock(f.failed_at);
      return `<article class="q-failed-card" data-queue-failed-id="${esc(f.id)}">
        <div class="q-card-top">
          ${queueTargetChip(f)}
          <span class="q-type-chip">${esc(f.job_type || "")}</span>
          ${fTime ? `<span class="q-done-meta">${esc(fTime)}</span>` : ""}
        </div>
        <button type="button" class="q-item-title-btn" data-q-open-target="${esc(f.target_type)}" data-q-open-key="${esc(f.target_key)}">${esc(f.title || f.target_key)}</button>
        <div class="q-error-msg">${esc(f.error_message || "")}</div>
        <div class="q-failed-foot">
          <span>${esc(fTime ? fTime : "")}</span>
          <button type="button" class="btn small primary" data-q-retry="${esc(f.id)}" ${busy ? "disabled" : ""}>${esc(t("queue.retryOne"))}</button>
        </div>
      </article>`;
    }).join("");
    sections.push(`<section class="q-section">
      <div class="q-section-head"><h3 class="q-section-title">${esc(t("queue.secFailed"))} <span class="q-section-count">${fCnt}</span></h3></div>
      ${cards}
    </section>`);
  }

  if (done.length) {
    const rows = done.map(d => {
      const finishedClock = formatQueueClock(d.finished_at);
      const dur = d.duration_sec > 0 ? formatQueueSeconds(d.duration_sec) : "";
      const metaParts = [finishedClock, dur].filter(Boolean).join(" · ");
      return `<div class="q-done-row" data-queue-done-id="${esc(d.id)}">
        <span class="q-done-check" aria-hidden="true">✓</span>
        <button type="button" class="q-item-title-btn" data-q-open-target="${esc(d.target_type)}" data-q-open-key="${esc(d.target_key)}">${esc(d.title || d.target_key)}</button>
        <span class="q-done-meta">${esc(metaParts)}</span>
      </div>`;
    }).join("");
    const openByDefault = (rCnt === 0 && qCnt === 0) || done.length <= 8;
    sections.push(`<details class="q-done-details"${openByDefault ? " open" : ""}>
      <summary><span>${esc(t("queue.secDone"))}</span><span class="q-section-count">${done.length}</span></summary>
      <div class="q-done-list">${rows}</div>
    </details>`);
  }

  if (!sections.length) {
    sections.push(`<div class="q-empty-state"><strong>${esc(t("queue.emptyTitle"))}</strong><p>${esc(t("queue.emptyHint"))}</p></div>`);
  }
  body.innerHTML = sections.join("");
}
function tickQueueClocks() {
  document.querySelectorAll?.("[data-q-elapsed-from]").forEach(el => {
    el.textContent = formatQueueSeconds(liveQueueSeconds(el.dataset.qElapsedFrom, el.dataset.qFallback));
  });
  if ($("queue-dialog")?.open) {
    document.querySelectorAll?.("[data-q-wait-from]").forEach(el => {
      el.textContent = t("queue.waitFmt", { t: formatQueueSeconds(liveQueueSeconds(el.dataset.qWaitFrom, el.dataset.qFallback)) });
    });
  }
  syncQueueCardBadges();
}
function syncQueueTimers() {
  const s = state.queue.snapshot?.summary || {};
  const hasActive = Number(s.running_count || 0) > 0 || Number(s.queued_count || 0) > 0;
  const pageVisible = typeof document === "undefined" || !document.hidden;
  if (hasActive && pageVisible && !demo) {
    if (!state.queue.pollTimer) {
      state.queue.pollTimer = setInterval(() => {
        if (!document.hidden) loadQueueSnapshot({ silent: true }).catch(() => {});
      }, 2000);
    }
  } else if (state.queue.pollTimer) {
    clearInterval(state.queue.pollTimer);
    state.queue.pollTimer = null;
  }
  const needClock = (Number(s.running_count || 0) > 0 || ($("queue-dialog")?.open && Number(s.queued_count || 0) > 0)) && pageVisible;
  if (needClock) {
    if (!state.queue.tickTimer) {
      state.queue.tickTimer = setInterval(tickQueueClocks, 1000);
    }
  } else if (state.queue.tickTimer) {
    clearInterval(state.queue.tickTimer);
    state.queue.tickTimer = null;
  }
}
function applyQueueSnapshot(snap, { notifyCompletion = true } = {}) {
  if (!snap || typeof snap !== "object") return;
  if (snap.server_time) {
    const srvMs = Date.parse(snap.server_time);
    if (Number.isFinite(srvMs)) state.queue.serverOffsetMs = srvMs - Date.now();
  }
  const nextActive = new Set();
  for (const r of (snap.running || [])) nextActive.add(queueTargetMapKey(r.target_type, r.target_key));
  for (const q of (snap.queued || [])) nextActive.add(queueTargetMapKey(q.target_type, q.target_key));
  const finishedAny = notifyCompletion && [...state.queue.prevActiveKeys].some(k => !nextActive.has(k));
  state.queue.prevActiveKeys = nextActive;
  state.queue.snapshot = snap;
  indexQueueSnapshot(snap);
  renderQueuePill();
  syncQueueCardBadges();
  if ($("queue-dialog")?.open) renderQueueDrawer();
  syncQueueTimers();
  if (finishedAny) {
    loadOverview().catch(() => {});
    if (state.view === "radar" && typeof loadRadarVideos === "function") loadRadarVideos().catch(() => {});
    else if (typeof loadItems === "function") loadItems().catch(() => {});
  }
}
async function loadQueueSnapshot({ silent = true } = {}) {
  const seq = ++state.queue.seq;
  try {
    const snap = await api("/api/queue?limit=100");
    if (seq !== state.queue.seq) return null;
    applyQueueSnapshot(snap, { notifyCompletion: true });
    return snap;
  } catch (err) {
    if (!silent) error(err);
    return null;
  }
}
async function openQueueDrawer() {
  const dlg = $("queue-dialog");
  if (!dlg) return;
  if (!dlg.open) {
    renderQueueDrawer();
    show("queue-dialog");
    $("queue-btn")?.setAttribute("aria-expanded", "true");
  }
  syncQueueTimers();
  await loadQueueSnapshot({ silent: true });
}
async function runQueueControl(endpoint, payload, toastFn) {
  if (state.queue.busyAction) return;
  state.queue.busyAction = true;
  if ($("queue-dialog")?.open) renderQueueDrawer();
  try {
    const res = await write(endpoint, payload);
    if (res?.queue && typeof res.queue === "object" && res.queue.summary) {
      applyQueueSnapshot(res.queue, { notifyCompletion: false });
    } else {
      await loadQueueSnapshot({ silent: true });
    }
    if (toastFn) showToast(toastFn(res));
    loadOverview().catch(() => {});
  } catch (err) {
    error(err);
    await loadQueueSnapshot({ silent: true });
  } finally {
    state.queue.busyAction = false;
    if ($("queue-dialog")?.open) renderQueueDrawer();
  }
}
function prioritizeQueueJob(jobId) {
  return runQueueControl("/api/queue/prioritize", { id: String(jobId) }, () => t("queue.doneToastPrioritized"));
}
function cancelQueueJob(jobId) {
  return runQueueControl("/api/queue/cancel", { id: String(jobId) }, () => t("queue.doneToastCancelled"));
}
function retryQueueJob(jobId) {
  return runQueueControl("/api/queue/retry", { id: String(jobId) }, res => t("queue.doneToastRetried", { n: Number(res?.retried || 1) }));
}
function retryAllQueueJobs() {
  return runQueueControl("/api/queue/retry", { all: true }, res => t("queue.doneToastRetried", { n: Number(res?.retried || 0) }));
}
function clearRecentQueueJobs() {
  return runQueueControl("/api/queue/clear-recent", {}, res => t("queue.doneToastCleared", { n: Number(res?.cleared || 0) }));
}
function setupQueueDrawer() {
  const dlg = $("queue-dialog");
  const btn = $("queue-btn");
  if (!dlg || !btn) return;
  btn.addEventListener("click", () => openQueueDrawer());
  dlg.addEventListener("close", () => {
    btn.setAttribute("aria-expanded", "false");
    syncQueueTimers();
  });
  dlg.addEventListener("click", e => {
    if (e.target === dlg) return dlg.close();
    const openBtn = e.target.closest?.("[data-q-open-target]");
    if (openBtn) {
      const tt = openBtn.dataset.qOpenTarget;
      const tk = openBtn.dataset.qOpenKey || "";
      dlg.close();
      if (tt === "radar" && tk) openRadarVideoDetail(tk).catch(error);
      else if (Number(tk) > 0) openItemModal(Number(tk), "structured").catch(error);
      return;
    }
    const prioBtn = e.target.closest?.("[data-q-prioritize]");
    if (prioBtn) return prioritizeQueueJob(prioBtn.dataset.qPrioritize).catch(error);
    const cancelBtn = e.target.closest?.("[data-q-cancel]");
    if (cancelBtn) return cancelQueueJob(cancelBtn.dataset.qCancel).catch(error);
    const retryOneBtn = e.target.closest?.("[data-q-retry]");
    if (retryOneBtn) return retryQueueJob(retryOneBtn.dataset.qRetry).catch(error);
  });
  on("process-pending-btn", "click", async () => {
    if (state.queue.busyAction) return;
    state.queue.busyAction = true;
    renderQueueDrawer();
    try {
      await write("/api/queue/process", { retry_failed: false });
      await refresh();
    } finally {
      state.queue.busyAction = false;
      if (dlg.open) renderQueueDrawer();
    }
  });
  on("retry-failed-btn", "click", () => retryAllQueueJobs());
  on("queue-clear-recent-btn", "click", () => clearRecentQueueJobs());
  document.addEventListener("visibilitychange", () => {
    syncQueueTimers();
    if (!document.hidden && (state.queue.snapshot?.summary?.running_count || state.queue.snapshot?.summary?.queued_count)) {
      loadQueueSnapshot({ silent: true }).catch(() => {});
    }
  });
}

function setupSearch(input) {
  let composing = false, timer;
  const byId = id => (typeof $ === "function" ? $(id) : null);
  const clearBtn = byId("search-clear-btn");
  const shell = byId("global-search-shell");
  const panel = byId("global-search-panel");
  const favViews = new Set(["all", "unread", "folders", "creators", "skills", "trash", "creator-home"]);

  function triggerSearch(immediate = false) {
    clearTimeout(timer);
    const exec = () => {
      const q = String(input.value || "").trim();
      if (typeof syncSearchClearBtn === "function") syncSearchClearBtn();
      if (typeof runGlobalSearch === "function") runGlobalSearch(q).catch(() => {});
      const curView = state?.view || "all";
      if (curView === "radar") {
        setRadarQuery(input.value);
        state.radar.videosOffset = 0;
        state.radar.creatorsOffset = 0;
        state.radar.deconsOffset = 0;
        state.radar.refsOffset = 0;
        const loader = state.radar.mode === "creators"
          ? loadRadarCreators
          : (state.radar.mode === "deconstructions" ? loadRadarDeconstructions : loadRadarVideos);
        loader().catch(error);
      } else if (favViews.has(curView)) {
        state.page = 0;
        loadItems().catch(error);
      }
    };
    if (immediate) exec();
    else timer = setTimeout(exec, 160);
  }

  if (typeof syncSearchClearBtn === "function") syncSearchClearBtn();
  input.addEventListener("compositionstart", () => { composing = true; clearTimeout(timer); });
  input.addEventListener("compositionend", () => { composing = false; triggerSearch(false); });
  input.oninput = e => {
    if (typeof syncSearchClearBtn === "function") syncSearchClearBtn();
    if (!composing && !e.isComposing) triggerSearch(false);
  };
  input.addEventListener("focus", () => {
    const q = String(input.value || "").trim();
    if (q && state?.globalSearch?.data && state.globalSearch.query === q) {
      state.globalSearch.open = true;
      renderGlobalSearchPanel();
    }
  });
  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      input.value = "";
      if (typeof syncSearchClearBtn === "function") syncSearchClearBtn();
      triggerSearch(true);
      input.focus();
    });
  }
  input.addEventListener("keydown", e => {
    if (composing || e.isComposing || e.keyCode === 229) return;
    const gsOpen = Boolean(state?.globalSearch?.open);
    if (e.key === "ArrowDown" && gsOpen) {
      e.preventDefault();
      setGlobalSearchActiveIndex(state.globalSearch.activeIndex + 1);
    } else if (e.key === "ArrowUp" && gsOpen) {
      e.preventDefault();
      setGlobalSearchActiveIndex(state.globalSearch.activeIndex - 1);
    } else if (e.key === "Enter") {
      if (gsOpen && state.globalSearch.activeIndex >= 0 && panel) {
        const rows = panel.querySelectorAll(".gs-row");
        const activeRow = rows[state.globalSearch.activeIndex];
        if (activeRow) {
          e.preventDefault();
          activeRow.click();
          return;
        }
      }
      if (gsOpen && typeof closeGlobalSearchPanel === "function") closeGlobalSearchPanel();
      triggerSearch(true);
    } else if (e.key === "Escape") {
      if (gsOpen && typeof closeGlobalSearchPanel === "function") {
        e.preventDefault();
        closeGlobalSearchPanel();
      } else if (input.value) {
        e.preventDefault();
        input.value = "";
        if (typeof syncSearchClearBtn === "function") syncSearchClearBtn();
        triggerSearch(true);
      } else {
        input.blur();
      }
    }
  });
  if (panel) {
    panel.addEventListener("click", e => {
      const jumpBtn = e.target.closest?.("[data-gs-jump-radar]");
      if (jumpBtn) {
        const nextMode = jumpBtn.dataset.gsJumpRadar === "creators" ? "creators" : "videos";
        const q = String(state.globalSearch.query || input.value || "").trim();
        closeGlobalSearchPanel();
        if (activeModule(state.view) === "library") snapshotLibraryMemory();
        state.view = "radar";
        state.radar.mode = nextMode;
        state.radar.platform = "all";
        state.radar.creatorKey = "";
        state.radar.creatorLabel = "";
        state.radar.videosOffset = 0;
        state.radar.creatorsOffset = 0;
        setRadarQuery(q);
        for (const id of ["creator-home", "layers-board", "chats-view", "folder-breadcrumb", "selection", "empty", "pages", "empty-trash", "mark-scope-read-btn", "item-grid"]) {
          if ($(id)) $(id).hidden = true;
        }
        for (const fid of ["folder-filter-label", "teardown-filter-label", "stage-label", "sort-label"]) {
          if ($(fid)) $(fid).hidden = true;
        }
        if ($("radar-view")) $("radar-view").hidden = false;
        renderXTypeBar();
        renderSide();
        updateBatchBar();
        reportAppPageView("radar", { subview: nextMode });
        loadRadarView().catch(error);
        return;
      }
      const creatorBtn = e.target.closest?.("[data-gs-creator]");
      if (creatorBtn) {
        const idx = Number(creatorBtn.dataset.gsCreator);
        const c = state.globalSearch.data?.creators?.[idx];
        if (c) openGlobalSearchCreator(c.creator_key || "", c.nickname || c.author || "", c.platform || "", c.source || "").catch(error);
        return;
      }
      const rvBtn = e.target.closest?.("[data-gs-radar-video]");
      if (rvBtn) {
        const vk = rvBtn.dataset.gsRadarVideo || "";
        closeGlobalSearchPanel();
        if (vk) openRadarVideoDetail(vk).catch(error);
        return;
      }
      const itemBtn = e.target.closest?.("[data-gs-item]");
      if (itemBtn) {
        const iid = Number(itemBtn.dataset.gsItem);
        const it = (state.globalSearch.data?.items || []).find(row => Number(row.id) === iid);
        closeGlobalSearchPanel();
        if (iid > 0) {
          openItemModal(
            iid,
            "structured",
            it?.match_quote ? { quote: it.match_quote, field: it.match_field || "raw_text" } : null,
          ).catch(error);
        }
      }
    });
  }
  document.addEventListener("click", e => {
    if (!state?.globalSearch?.open) return;
    if (shell && shell.contains(e.target)) return;
    closeGlobalSearchPanel();
  });
  document.addEventListener("keydown", e => {
    if (composing || e.isComposing || e.keyCode === 229) return;
    const key = e.key.toLowerCase(), mod = e.metaKey || e.ctrlKey;
    if ($("product-doc-dialog")?.open) return;
    if (key === "escape" && !$("shade").hidden) return hideSidebar();
    if (document.querySelector("dialog[open]")) {
      if (mod && key === "s" && state.draft) {
        e.preventDefault();
        flush().catch(error);
        return;
      }
      if ($("detail-modal").open && !$("image-lightbox")?.open) {
        const inInput = !!e.target.closest?.("input, textarea, select, [contenteditable]");
        if (!mod && !e.altKey && key === "f" && !inInput) {
          e.preventDefault();
          applyReaderExpand(!state.readerExpanded);
          return;
        }
        if (mod && (key === "=" || key === "+")) {
          e.preventDefault();
          applyReaderZoom(state.readerZoom + READER_ZOOM_STEP);
          return;
        }
        if (mod && key === "-") {
          e.preventDefault();
          applyReaderZoom(state.readerZoom - READER_ZOOM_STEP);
          return;
        }
        if (mod && key === "0") {
          e.preventDefault();
          applyReaderZoom(100);
          return;
        }
      }
      return;
    }
    if (mod && key === "n") { e.preventDefault(); show("add-dialog"); }
    if ((mod && key === "f") || (key === "/" && !e.target?.closest?.("input, textarea, select"))) {
      e.preventDefault();
      hideSidebar();
      input.focus();
      input.select();
    }
  });
}

// --- Personal Notes Embedded AI Chat & Global Chat History ---
function formatChatElapsed(ms) {
  const n = Number(ms) || 0;
  if (n <= 0) return "";
  return n >= 1000 ? `${(n / 1000).toFixed(1)}s` : `${n}ms`;
}
function resetNoteChatState(itemId = 0, targetKey = "") {
  state.noteChat.itemId = itemId;
  state.noteChat.radarVideoKey = targetKey.startsWith("radar:") ? targetKey.slice(6) : "";
  state.noteChat.targetKey = targetKey || (itemId ? `item:${itemId}` : "");
  state.noteChat.sessions = [];
  state.noteChat.activeSessionId = 0;
  state.noteChat.messages = [];
  state.noteChat.copyPromptBundle = "";
  state.noteChat.sending = false;
  state.noteChat.optimisticUserText = "";
  state.noteChat.renaming = false;
  if ($("chat-rename-form")) $("chat-rename-form").hidden = true;
}
function chatBasePathForTarget(target) {
  if (target?.kind === "radar" && target.videoKey) {
    return `/api/radar/videos/${encodeURIComponent(target.videoKey)}/chats`;
  }
  if (target?.itemId) {
    return `/api/items/${target.itemId}/chats`;
  }
  return "";
}
function resolveChatTarget(targetOrId) {
  if (targetOrId && typeof targetOrId === "object") {
    if (targetOrId.id) return { kind: "item", itemId: Number(targetOrId.id), videoKey: "", key: `item:${targetOrId.id}` };
    if (targetOrId.radar?.video_key) return { kind: "radar", itemId: 0, videoKey: String(targetOrId.radar.video_key), key: `radar:${targetOrId.radar.video_key}` };
    return null;
  }
  const n = Number(targetOrId) || 0;
  if (n > 0) return { kind: "item", itemId: n, videoKey: "", key: `item:${n}` };
  return null;
}
async function loadItemChats(targetOrId, preferredSessionId = 0) {
  const target = resolveChatTarget(targetOrId);
  if (!target) return;
  const basePath = chatBasePathForTarget(target);
  if (!basePath) return;
  const ver = ++state.noteChat.loadVersion;
  if (state.noteChat.targetKey !== target.key) {
    if ($("chat-input")) $("chat-input").value = "";
    resetNoteChatState(target.itemId, target.key);
    renderNoteChat();
  }
  const qs = preferredSessionId ? `?session_id=${encodeURIComponent(preferredSessionId)}` : "";
  try {
    const res = await api(`${basePath}${qs}`);
    if (ver !== state.noteChat.loadVersion || activeReaderTargetKey(state.activeItem) !== target.key) return;
    state.noteChat.itemId = target.itemId;
    state.noteChat.radarVideoKey = target.videoKey;
    state.noteChat.targetKey = target.key;
    state.noteChat.sessions = Array.isArray(res.sessions) ? res.sessions : [];
    state.noteChat.activeSessionId = Number(res.active_session?.id || 0);
    state.noteChat.messages = Array.isArray(res.messages) ? res.messages : [];
    state.noteChat.cliConfigured = !!res.cli_configured;
    state.noteChat.modelLabel = String(res.model_label || res.cli_status?.model_label || "");
    state.noteChat.copyPromptBundle = String(res.copy_prompt_bundle || "");
    renderNoteChat();
  } catch (err) {
    if (ver !== state.noteChat.loadVersion) return;
    state.noteChat.cliConfigured = false;
    renderNoteChat();
    if (!demo) error(err);
  }
}
async function selectNoteChatSession(sessionId) {
  const sid = Number(sessionId) || 0;
  const target = resolveChatTarget(state.activeItem);
  if (!sid || !target) return;
  const ver = ++state.noteChat.loadVersion;
  state.noteChat.renaming = false;
  if ($("chat-rename-form")) $("chat-rename-form").hidden = true;
  try {
    const res = await api(`/api/chats/${sid}`);
    if (ver !== state.noteChat.loadVersion || activeReaderTargetKey(state.activeItem) !== target.key) return;
    state.noteChat.activeSessionId = Number(res.session?.id || sid);
    state.noteChat.messages = Array.isArray(res.messages) ? res.messages : [];
    state.noteChat.cliConfigured = !!res.cli_configured;
    state.noteChat.modelLabel = String(res.model_label || state.noteChat.modelLabel || "");
    renderNoteChat();
  } catch (err) {
    error(err);
  }
}
function renderNoteChat() {
  const panel = $("note-chat-panel");
  if (!panel) return;
  const nc = state.noteChat;
  const removed = isItemRemoved(state.activeItem);

  const badgeEl = $("chat-model-badge");
  if (badgeEl) {
    badgeEl.textContent = nc.cliConfigured
      ? (nc.modelLabel || "Local CLI")
      : t("chat.cliUnconfigured");
    badgeEl.classList.toggle("is-unconfigured", !nc.cliConfigured);
    badgeEl.title = nc.cliConfigured ? nc.modelLabel || "Local CLI" : t("chat.openSettings");
    badgeEl.setAttribute("aria-label", badgeEl.title);
  }

  const sel = $("chat-session-select");
  if (sel) {
    sel.replaceChildren();
    if (!nc.sessions.length) {
      sel.add(new Option(t("chat.noSessionsOption"), "0"));
      sel.value = "0";
    } else {
      for (const s of nc.sessions) {
        const label = `${s.title || "默认对话"} (${t("chat.msgCount", { n: s.message_count || 0 })})`;
        sel.add(new Option(label, String(s.id)));
      }
      sel.value = String(nc.activeSessionId || nc.sessions[0].id);
    }
    sel.disabled = removed || nc.sending;
  }

  const hasActiveSession = nc.activeSessionId > 0 && nc.sessions.some(s => s.id === nc.activeSessionId);
  if ($("chat-new-btn")) $("chat-new-btn").disabled = removed || nc.sending;
  if ($("chat-rename-btn")) $("chat-rename-btn").disabled = removed || nc.sending || !hasActiveSession;
  if ($("chat-delete-btn")) $("chat-delete-btn").disabled = removed || nc.sending || !hasActiveSession;
  if ($("chat-input")) $("chat-input").disabled = removed || nc.sending;
  if ($("chat-send-btn")) $("chat-send-btn").disabled = removed || nc.sending;

  const banner = $("chat-cli-banner");
  if (banner) {
    banner.hidden = nc.cliConfigured || removed;
  }

  const listEl = $("chat-messages");
  if (!listEl) return;
  const msgs = Array.isArray(nc.messages) ? nc.messages : [];
  if (!msgs.length && !nc.sending) {
    const prompts = [t("chat.q1"), t("chat.q2"), t("chat.q3")];
    listEl.innerHTML = `<div class="note-chat-empty">
      <p class="note-chat-empty-hint">${esc(t("chat.emptyHint"))}</p>
      <div class="note-chat-quick-list">
        ${prompts.map((q, idx) => `<button type="button" class="note-chat-quick-chip" data-chat-quick="${idx}" data-chat-prompt="${esc(q)}">${esc(q)}</button>`).join("")}
      </div>
    </div>`;
    return;
  }

  const parts = msgs.map(m => {
    const isUser = m.role === "user";
    const isErr = m.status === "error";
    if (isUser) {
      return `<div class="chat-msg is-user" data-chat-msg-id="${m.id}">
        <div class="chat-bubble">${esc(m.content)}</div>
      </div>`;
    }
    const elapsed = formatChatElapsed(m.elapsed_ms);
    const metaBits = [m.model ? esc(m.model) : "", elapsed ? esc(elapsed) : ""].filter(Boolean).join(" · ");
    const bodyHtml = isErr ? esc(m.content) : renderSafeMarkdown(m.content);
    const actionsHtml = isErr
      ? (nc.copyPromptBundle ? `<button type="button" class="chat-mini-btn" data-chat-copy-bundle="1">${esc(t("chat.copyBundle"))}</button>` : "")
      : `<button type="button" class="chat-mini-btn" data-chat-copy-msg="${m.id}">${esc(t("chat.copy"))}</button>
         <button type="button" class="chat-mini-btn is-accent" data-chat-append-note="${m.id}">${esc(t("chat.appendNote"))}</button>`;
    return `<div class="chat-msg is-assistant${isErr ? " is-error" : ""}" data-chat-msg-id="${m.id}">
      <div class="chat-bubble${isErr ? "" : " md-view"}">${bodyHtml}</div>
      <div class="chat-msg-foot">
        <span class="chat-msg-meta">${metaBits}</span>
        <span class="chat-msg-actions">${actionsHtml}</span>
      </div>
    </div>`;
  });

  if (nc.sending && nc.optimisticUserText) {
    parts.push(`<div class="chat-msg is-user is-optimistic"><div class="chat-bubble">${esc(nc.optimisticUserText)}</div></div>`);
    parts.push(`<div class="chat-msg is-assistant is-thinking"><div class="chat-bubble">${esc(t("chat.thinking"))}</div></div>`);
  }

  listEl.innerHTML = parts.join("");
  listEl.scrollTop = listEl.scrollHeight;
}
async function createNoteChatSession() {
  const target = resolveChatTarget(state.activeItem);
  if (!target || isRadarBlockedItem(state.activeItem) || state.noteChat.sending) return;
  const basePath = chatBasePathForTarget(target);
  try {
    const res = await write(basePath, {});
    if (activeReaderTargetKey(state.activeItem) !== target.key) return;
    state.noteChat.sessions = Array.isArray(res.sessions) ? res.sessions : state.noteChat.sessions;
    state.noteChat.activeSessionId = Number(res.session?.id || 0);
    state.noteChat.messages = [];
    state.noteChat.renaming = false;
    if ($("chat-rename-form")) $("chat-rename-form").hidden = true;
    renderNoteChat();
    showToast(t("chat.created"));
    loadOverview().catch(() => {});
    $("chat-input")?.focus();
  } catch (err) {
    error(err);
  }
}
async function sendNoteChatMessage(rawText) {
  const target = resolveChatTarget(state.activeItem);
  if (!target || isItemRemoved(state.activeItem) || isRadarBlockedItem(state.activeItem) || state.noteChat.sending) return;
  const text = String(rawText ?? $("chat-input")?.value ?? "").trim();
  if (!text) return;
  const basePath = chatBasePathForTarget(target);

  // Flush unsaved personal_note edits first so the AI always receives the very latest note.
  if (state.draft?.key === target.key && (state.draft.pending || Object.keys(state.draft.changes).length)) {
    try { await flush(); } catch (err) { error(err); return; }
  }
  if (activeReaderTargetKey(state.activeItem) !== target.key || state.noteChat.sending) return;

  state.noteChat.sending = true;
  state.noteChat.optimisticUserText = text;
  if ($("chat-input")) $("chat-input").value = "";
  renderNoteChat();

  try {
    const payload = { message: text };
    if (state.noteChat.activeSessionId > 0) {
      payload.session_id = state.noteChat.activeSessionId;
    }
    const res = await write(`${basePath}/send`, payload);
    reportAppAction("iclip_note_chat_send", activeModule(state.view), {
      target_id: target.key,
      meta: {
        platform: platformKey(state.activeItem?.platform || "web"),
        kind: res?.cli_configured ? (res?.ok ? "ok" : "error") : "unconfigured",
        subview: target.kind === "radar" ? "radar_chat" : "note_chat",
      },
    });
    if (activeReaderTargetKey(state.activeItem) !== target.key) return;
    state.noteChat.cliConfigured = !!res.cli_configured;
    if (res.cli_status?.model_label) state.noteChat.modelLabel = String(res.cli_status.model_label);
    if (res.copy_prompt_bundle) state.noteChat.copyPromptBundle = String(res.copy_prompt_bundle);
    if (Array.isArray(res.sessions)) state.noteChat.sessions = res.sessions;
    if (res.session?.id) state.noteChat.activeSessionId = Number(res.session.id);
    if (Array.isArray(res.messages)) state.noteChat.messages = res.messages;

    if (!res.cli_configured) {
      if ($("chat-input")) $("chat-input").value = text;
      showToast(res.error || t("chat.cliUnconfiguredHint"), 4500);
    } else if (!res.ok) {
      showToast(res.error || "AI CLI error", 4500);
    }
    loadOverview().catch(() => {});
    if (state.view === "chats") loadRecentChatsView().catch(() => {});
  } catch (err) {
    if (activeReaderTargetKey(state.activeItem) === target.key && $("chat-input") && !$("chat-input").value) $("chat-input").value = text;
    error(err);
  } finally {
    if (state.noteChat.targetKey === target.key) {
      state.noteChat.sending = false;
      state.noteChat.optimisticUserText = "";
      renderNoteChat();
      if (document.activeElement === document.body && $("detail-modal").open && !$("note-chat-panel").hidden) $("chat-input").focus();
    }
  }
}
async function appendChatMessageToNote(messageId) {
  const target = resolveChatTarget(state.activeItem);
  if (!target || isRadarBlockedItem(state.activeItem)) return;
  const basePath = chatBasePathForTarget(target);
  if (state.draft?.key === target.key && (state.draft.pending || Object.keys(state.draft.changes).length)) {
    try { await flush(); } catch (err) { error(err); return; }
  }
  try {
    const res = await write(`${basePath}/append-note`, { message_id: Number(messageId) });
    if (activeReaderTargetKey(state.activeItem) !== target.key) return;
    const nextNote = String(res.personal_note ?? res.item?.personal_note ?? "");
    state.activeItem.personal_note = nextNote;
    if ($("personal-note")) $("personal-note").value = nextNote;
    syncNoteCount();
    if (target.kind === "radar") {
      const rRow = state.radar.videos.find(x => x.video_key === target.videoKey);
      if (rRow) rRow.user_note = nextNote;
    }
    if (state.draft && state.draft.key === target.key) {
      delete state.draft.changes.personal_note;
      state.draft.modified = true;
    }
    if ($("note-status")) $("note-status").textContent = t(demo ? "inMemory" : "saved");
    showToast(t("chat.appendedNote"));
  } catch (err) {
    error(err);
  }
}
let recentChatsVersion = 0;
async function loadRecentChatsView() {
  const ver = ++recentChatsVersion;
  state.recentChats.loading = true;
  renderRecentChatsView();
  try {
    const q = state.recentChats.query.trim();
    const qs = new URLSearchParams({ limit: "50" });
    if (q) qs.set("q", q);
    const res = await api("/api/chats/recent?" + qs);
    if (ver !== recentChatsVersion) return;
    state.recentChats.sessions = Array.isArray(res.sessions) ? res.sessions : [];
    state.recentChats.loading = false;
    if (state.view === "chats") {
      $("count").textContent = state.recentChats.sessions.length;
    }
    renderRecentChatsView();
  } catch (err) {
    if (ver !== recentChatsVersion) return;
    state.recentChats.loading = false;
    renderRecentChatsView();
    error(err);
  }
}
function renderRecentChatsView() {
  const box = $("chats-view");
  if (!box || state.view !== "chats") return;
  const rc = state.recentChats;
  const sessions = rc.sessions || [];
  const cardsHtml = sessions.length
    ? `<div class="chats-list">${sessions.map(s => {
        const pKey = platformKey(s.platform);
        const preview = s.last_message_preview || "";
        const isRadarSess = !s.item_id && Boolean(s.radar_video_key);
        const openAttr = isRadarSess
          ? `data-open-chat-radar="${esc(s.radar_video_key)}"`
          : `data-open-chat-item="${s.item_id}"`;
        const itemLabel = s.item_title || (isRadarSess ? s.radar_video_key : ("#" + s.item_id));
        return `<article class="chat-history-card" tabindex="0" ${openAttr} data-open-chat-session="${s.session_id || s.id}">
          <div class="chat-history-top">
            <h3 class="chat-history-session">${esc(s.session_title || s.title || "默认对话")}</h3>
            <button type="button" class="icon small-icon danger" data-delete-history-session="${s.session_id || s.id}" data-delete-history-title="${esc(s.session_title || s.title || "默认对话")}" title="${esc(t("chat.delete"))}" aria-label="${esc(t("chat.delete"))}">${icon("trash")}</button>
          </div>
          <div class="chat-history-item-meta">
            ${platformIcon(pKey, "plat-sm")}
            <span>${esc(sourceLabel(pKey))}</span>
            ${isRadarSess ? `<span class="chat-history-pill is-radar">${esc(t("chat.radarBadge"))}</span>` : ""}
            <span>·</span>
            <span class="chat-history-item-title">${esc(itemLabel)}</span>
          </div>
          ${preview ? `<p class="chat-history-preview">${esc(preview)}</p>` : ""}
          <div class="chat-history-foot">
            <span class="chat-history-badges">
              <span class="chat-history-pill">${esc(t("chat.msgCount", { n: s.message_count || 0 }))}</span>
              ${s.model ? `<span class="chat-history-pill">${esc(s.model)}</span>` : ""}
              <span>${esc(dateText(s.updated_at || s.created_at))}</span>
            </span>
            <span class="btn-link">${esc(t("chat.openSession"))}</span>
          </div>
        </article>`;
      }).join("")}</div>`
    : `<section class="empty"><div class="paper-stack" aria-hidden="true">${icon("comment")}</div><h2>${esc(t("chats"))}</h2><p>${esc(t("chat.historyEmpty"))}</p></section>`;

  const prevFocus = document.activeElement?.id === "chats-search-input";
  const prevSel = prevFocus ? document.activeElement.selectionStart : null;
  box.innerHTML = `<div class="chats-view-head">
      <p class="chats-view-desc">${esc(t("chat.historyDesc"))}</p>
      <div class="chats-search-row">
        <input id="chats-search-input" type="search" value="${esc(rc.query)}" placeholder="${esc(t("chat.historySearch"))}" autocomplete="off">
      </div>
    </div>
    ${cardsHtml}`;
  const searchEl = $("chats-search-input");
  if (searchEl) {
    if (prevFocus) {
      searchEl.focus();
      if (prevSel !== null) searchEl.setSelectionRange(prevSel, prevSel);
    }
    let timer = null;
    searchEl.addEventListener("compositionstart", () => {
      state.recentChats.composing = true;
      clearTimeout(timer);
    });
    searchEl.addEventListener("compositionend", e => {
      state.recentChats.composing = false;
      state.recentChats.query = e.target.value;
      clearTimeout(timer);
      timer = setTimeout(() => loadRecentChatsView().catch(error), 140);
    });
    searchEl.oninput = e => {
      if (e.isComposing || state.recentChats.composing) return;
      state.recentChats.query = e.target.value;
      clearTimeout(timer);
      timer = setTimeout(() => loadRecentChatsView().catch(error), 180);
    };
  }
}
function setupNoteChat() {
  on("chat-model-badge", "click", () => openAIDialog("cli"));
  on("chat-open-ai-settings", "click", () => openAIDialog("cli"));
  on("chat-copy-bundle", "click", () => {
    if (!state.noteChat.copyPromptBundle) return;
    return copyText(t("chat.copyBundle"), state.noteChat.copyPromptBundle, t("chat.copiedBundle"));
  });
  on("chat-session-select", "change", e => {
    const sid = Number(e.target.value) || 0;
    if (sid > 0) selectNoteChatSession(sid);
  });
  on("chat-new-btn", "click", () => createNoteChatSession());
  on("chat-rename-btn", "click", () => {
    const cur = state.noteChat.sessions.find(s => s.id === state.noteChat.activeSessionId);
    if (!cur) return;
    const form = $("chat-rename-form");
    const inp = $("chat-rename-input");
    if (!form || !inp) return;
    state.noteChat.renaming = true;
    inp.value = cur.title || "";
    form.hidden = false;
    inp.focus();
    inp.select();
  });
  on("chat-rename-cancel", "click", () => {
    state.noteChat.renaming = false;
    if ($("chat-rename-form")) $("chat-rename-form").hidden = true;
  });
  if ($("chat-rename-form")) {
    $("chat-rename-form").onsubmit = async e => {
      e.preventDefault();
      const sid = state.noteChat.activeSessionId;
      const nextTitle = ($("chat-rename-input")?.value || "").trim();
      if (!sid || !nextTitle) return;
      try {
        const res = await write(`/api/chats/${sid}`, { title: nextTitle }, "PATCH");
        const updated = res.session;
        if (updated) {
          state.noteChat.sessions = state.noteChat.sessions.map(s => (s.id === sid ? { ...s, ...updated } : s));
        }
        state.noteChat.renaming = false;
        $("chat-rename-form").hidden = true;
        renderNoteChat();
        showToast(t("chat.renamed"));
        if (state.view === "chats") loadRecentChatsView().catch(() => {});
      } catch (err) {
        error(err);
      }
    };
  }
  on("chat-delete-btn", "click", () => {
    const cur = state.noteChat.sessions.find(s => s.id === state.noteChat.activeSessionId);
    const targetItem = state.activeItem;
    if (!cur || !targetItem) return;
    confirmAction(
      t("chat.deleteConfirmTitle"),
      t("chat.deleteConfirmBody", { title: cur.title || "默认对话" }),
      async () => {
        await write(`/api/chats/${cur.id}`, {}, "DELETE");
        showToast(t("chat.deleted"));
        await loadItemChats(targetItem, 0);
        loadOverview().catch(() => {});
        if (state.view === "chats") loadRecentChatsView().catch(() => {});
      }
    );
  });
  if ($("chat-composer")) {
    $("chat-composer").onsubmit = e => {
      e.preventDefault();
      sendNoteChatMessage();
    };
  }
  if ($("chat-input")) {
    $("chat-input").addEventListener("keydown", e => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === "Enter" && (!e.shiftKey || e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        sendNoteChatMessage();
      }
    });
  }
  on("chat-messages", "click", e => {
    const quickBtn = e.target.closest?.("[data-chat-prompt]");
    if (quickBtn) {
      const q = quickBtn.dataset.chatPrompt || "";
      if (q) return sendNoteChatMessage(q);
    }
    const copyBundleBtn = e.target.closest?.("[data-chat-copy-bundle]");
    if (copyBundleBtn && state.noteChat.copyPromptBundle) {
      return copyText(t("chat.copyBundle"), state.noteChat.copyPromptBundle, t("chat.copiedBundle"));
    }
    const copyBtn = e.target.closest?.("[data-chat-copy-msg]");
    if (copyBtn) {
      const mid = Number(copyBtn.dataset.chatCopyMsg);
      const found = state.noteChat.messages.find(m => m.id === mid);
      if (found) return copyText(t("chat.copy"), found.content, t("chat.copiedReply"));
    }
    const appendBtn = e.target.closest?.("[data-chat-append-note]");
    if (appendBtn) {
      const mid = Number(appendBtn.dataset.chatAppendNote);
      if (mid > 0) return appendChatMessageToNote(mid);
    }
  });
  on("chats-view", "click", e => {
    const delBtn = e.target.closest?.("[data-delete-history-session]");
    if (delBtn) {
      e.stopPropagation();
      const sid = Number(delBtn.dataset.deleteHistorySession);
      const title = delBtn.dataset.deleteHistoryTitle || "默认对话";
      if (!sid) return;
      confirmAction(
        t("chat.deleteConfirmTitle"),
        t("chat.deleteConfirmBody", { title }),
        async () => {
          await write(`/api/chats/${sid}`, {}, "DELETE");
          showToast(t("chat.deleted"));
          await Promise.all([loadOverview(), loadRecentChatsView()]);
        }
      );
      return;
    }
    const radarCardEl = e.target.closest?.("[data-open-chat-radar]");
    if (radarCardEl) {
      const vk = String(radarCardEl.dataset.openChatRadar || "").trim();
      const sid = Number(radarCardEl.dataset.openChatSession);
      if (vk) openRadarVideoDetail(vk, "", { chatSessionId: sid, pane: "chat" }).catch(error);
      return;
    }
    const cardEl = e.target.closest?.("[data-open-chat-item]");
    if (cardEl) {
      const itemId = Number(cardEl.dataset.openChatItem);
      const sid = Number(cardEl.dataset.openChatSession);
      if (itemId > 0) openItemModal(itemId, "structured", null, { chatSessionId: sid });
    }
  });
  on("chats-view", "keydown", e => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const radarCardEl = e.target.closest?.("[data-open-chat-radar]");
    if (radarCardEl && !e.target.closest?.("button, input")) {
      e.preventDefault();
      const vk = String(radarCardEl.dataset.openChatRadar || "").trim();
      const sid = Number(radarCardEl.dataset.openChatSession);
      if (vk) openRadarVideoDetail(vk, "", { chatSessionId: sid, pane: "chat" }).catch(error);
      return;
    }
    const cardEl = e.target.closest?.("[data-open-chat-item]");
    if (!cardEl || e.target.closest?.("button, input")) return;
    e.preventDefault();
    const itemId = Number(cardEl.dataset.openChatItem);
    const sid = Number(cardEl.dataset.openChatSession);
    if (itemId > 0) openItemModal(itemId, "structured", null, { chatSessionId: sid });
  });
}

// --- Smooth Resizable Pane Dividers (Pointer Events + CSSOM CSS Variables, zero DOM [style]) ---
const PANE_STORAGE_KEY = "iclip_pane_sizes_v1";
const PANE_SPECS = {
  sidebar: {
    key: "sidebar",
    cssVar: "--pane-sidebar-w",
    axis: "col",
    unit: "px",
    min: 180,
    max: () => {
      const vw = window.innerWidth || 1280;
      const cap = vw <= 1000 ? Math.min(300, Math.floor(vw * 0.29)) : Math.min(360, Math.floor(vw * 0.32));
      return Math.max(180, cap);
    },
    measure: () => $("sidebar")?.getBoundingClientRect().width || 216,
    delta: (startVal, dx) => startVal + dx,
    step: 16,
  },
  "drawer-left": {
    key: "drawer",
    cssVar: "--pane-drawer-w",
    axis: "col",
    unit: "px",
    min: () => Math.min(560, Math.floor((window.innerWidth || 1280) * 0.96)),
    max: () => Math.max(560, Math.floor((window.innerWidth || 1280) * 0.96)),
    measure: () => $("detail-modal")?.getBoundingClientRect().width || 1100,
    delta: (startVal, dx) => startVal - dx * 2,
    step: -24,
  },
  "drawer-right": {
    key: "drawer",
    cssVar: "--pane-drawer-w",
    axis: "col",
    unit: "px",
    min: () => Math.min(560, Math.floor((window.innerWidth || 1280) * 0.96)),
    max: () => Math.max(560, Math.floor((window.innerWidth || 1280) * 0.96)),
    measure: () => $("detail-modal")?.getBoundingClientRect().width || 1100,
    delta: (startVal, dx) => startVal + dx * 2,
    step: 24,
  },
  "reader-right": {
    key: "readerRight",
    cssVar: "--pane-reader-right-w",
    axis: "col",
    unit: "px",
    min: () => ((window.innerWidth || 1280) <= 1000 ? 230 : 240),
    max: () => {
      const readingW = document.querySelector("#detail-modal .reading")?.getBoundingClientRect().width || 960;
      const expanded = !!$("detail-modal")?.classList.contains("is-expanded");
      const hardCap = expanded ? 680 : ((window.innerWidth || 1280) <= 1000 ? 520 : 640);
      const minLeft = expanded ? 320 : ((window.innerWidth || 1280) <= 1000 ? 240 : 260);
      return Math.max(240, Math.min(hardCap, Math.floor(readingW * 0.56), Math.floor(readingW - minLeft)));
    },
    measure: () => document.querySelector("#detail-modal .right")?.getBoundingClientRect().width || 360,
    delta: (startVal, dx) => startVal - dx,
    step: -20,
  },
  "note-height": {
    key: "noteHeight",
    cssVar: "--pane-note-h",
    axis: "row",
    unit: "px",
    min: 72,
    max: 460,
    measure: () => $("personal-note")?.getBoundingClientRect().height || 118,
    delta: (startVal, _dx, dy) => startVal + dy,
    step: 16,
  },
  "chat-height": {
    key: "chatHeight",
    cssVar: "--pane-chat-h",
    axis: "row",
    unit: "px",
    min: 120,
    max: () => ($("detail-modal")?.classList.contains("is-expanded") ? 680 : 620),
    measure: () => $("chat-messages")?.getBoundingClientRect().height || 210,
    delta: (startVal, _dx, dy) => startVal + dy,
    step: 20,
  },
  "lod-head": {
    key: "lodHead",
    cssVar: "--pane-lod-head-left",
    axis: "col",
    unit: "%",
    min: 34,
    max: 68,
    measure: () => {
      const grid = document.querySelector(".lod-head-grid");
      const first = grid?.firstElementChild;
      if (!grid || !first) return 53;
      const gw = Math.max(1, grid.getBoundingClientRect().width - 14);
      return (first.getBoundingClientRect().width / gw) * 100;
    },
    delta: (startVal, dx) => {
      const grid = document.querySelector(".lod-head-grid");
      const gw = Math.max(1, (grid?.getBoundingClientRect().width || 900) - 14);
      return startVal + (dx / gw) * 100;
    },
    step: 2,
  },
  "lod-split": {
    key: "lodSplit",
    cssVar: "--pane-lod-left",
    axis: "col",
    unit: "%",
    min: 32,
    max: 68,
    measure: () => {
      const split = document.querySelector(".lod-split");
      const left = $("lod-cards-list");
      if (!split || !left) return 51;
      const sw = Math.max(1, split.getBoundingClientRect().width - 14);
      return (left.getBoundingClientRect().width / sw) * 100;
    },
    delta: (startVal, dx) => {
      const split = document.querySelector(".lod-split");
      const sw = Math.max(1, (split?.getBoundingClientRect().width || 900) - 14);
      return startVal + (dx / sw) * 100;
    },
    step: 2,
  },
  "lod-slice-h": {
    key: "lodSliceHeight",
    cssVar: "--pane-lod-slice-h",
    axis: "row",
    unit: "px",
    min: 180,
    max: 760,
    measure: () => $("lod-slice-content")?.getBoundingClientRect().height || 340,
    delta: (startVal, _dx, dy) => startVal + dy,
    step: 24,
  },
  "prompt-list": {
    key: "promptList",
    cssVar: "--pane-prompt-list-w",
    axis: "col",
    unit: "px",
    min: 150,
    max: () => {
      const lay = document.querySelector(".ai-prompt-layout");
      const w = lay?.getBoundingClientRect().width || 700;
      return Math.max(150, Math.min(300, Math.floor(w * 0.42)));
    },
    measure: () => $("ai-prompt-list")?.getBoundingClientRect().width || 200,
    delta: (startVal, dx) => startVal + dx,
    step: 16,
  },
};
const PANE_KEY_TO_SPEC = {};
for (const sp of Object.values(PANE_SPECS)) {
  if (!PANE_KEY_TO_SPEC[sp.key]) PANE_KEY_TO_SPEC[sp.key] = sp;
}
let paneSizes = {};
let paneStyleRule = null;
let paneAdoptedSheet = null;
let paneSyncTimer = null;

function resolvePaneBound(bound) {
  return typeof bound === "function" ? bound() : bound;
}
function clampPaneValue(spec, value) {
  const lo = resolvePaneBound(spec.min);
  const hi = Math.max(lo, resolvePaneBound(spec.max));
  const clamped = Math.max(lo, Math.min(hi, value));
  return spec.unit === "%" ? Math.round(clamped * 10) / 10 : Math.round(clamped);
}
function getPaneStyleRule() {
  if (paneStyleRule) return paneStyleRule;
  document.documentElement.dataset.layoutVars = "1";
  try {
    for (const sheet of Array.from(document.styleSheets || [])) {
      let rules;
      try {
        rules = sheet.cssRules;
      } catch {
        continue;
      }
      if (!rules) continue;
      for (let i = rules.length - 1; i >= 0; i--) {
        const r = rules[i];
        if (r && r.type === 1 && typeof r.selectorText === "string" && r.selectorText.includes("data-layout-vars")) {
          paneStyleRule = r;
          return paneStyleRule;
        }
      }
    }
  } catch { /* fallback to constructable stylesheet below */ }
  try {
    if (typeof CSSStyleSheet === "function" && "adoptedStyleSheets" in document) {
      paneAdoptedSheet = new CSSStyleSheet();
      paneAdoptedSheet.replaceSync(':root[data-layout-vars="1"] {}');
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, paneAdoptedSheet];
      paneStyleRule = paneAdoptedSheet.cssRules[0];
      return paneStyleRule;
    }
  } catch { /* ignore */ }
  return null;
}
function setPaneCssVar(spec, value) {
  const rule = getPaneStyleRule();
  if (!rule) return;
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    rule.style.removeProperty(spec.cssVar);
  } else {
    const safeVal = clampPaneValue(spec, Number(value));
    rule.style.setProperty(spec.cssVar, `${safeVal}${spec.unit}`);
  }
}
function applyAllPaneSizes() {
  for (const [key, spec] of Object.entries(PANE_KEY_TO_SPEC)) {
    const val = paneSizes[key];
    if (typeof val === "number" && Number.isFinite(val)) {
      setPaneCssVar(spec, val);
    } else {
      setPaneCssVar(spec, null);
    }
  }
}
function loadStoredPaneSizes(serverPaneSizes) {
  let rawLocal = null;
  try {
    rawLocal = localStorage.getItem(PANE_STORAGE_KEY);
  } catch {
    rawLocal = null;
  }
  let source = null;
  if (rawLocal !== null) {
    try {
      const parsed = JSON.parse(rawLocal);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) source = parsed;
    } catch {
      source = null;
    }
  } else if (serverPaneSizes && typeof serverPaneSizes === "object" && !Array.isArray(serverPaneSizes)) {
    source = serverPaneSizes;
  }
  const next = {};
  if (source) {
    for (const [key, spec] of Object.entries(PANE_KEY_TO_SPEC)) {
      const num = Number(source[key]);
      if (Number.isFinite(num) && num > 0) {
        next[key] = spec.unit === "%" ? Math.round(num * 10) / 10 : Math.round(num);
      }
    }
  }
  paneSizes = next;
  applyAllPaneSizes();
}
function persistPaneSizes() {
  try {
    localStorage.setItem(PANE_STORAGE_KEY, JSON.stringify(paneSizes));
  } catch { /* ignore private storage failure */ }
  if (!demo) {
    clearTimeout(paneSyncTimer);
    paneSyncTimer = setTimeout(() => {
      write("/api/preferences", { pane_sizes: { ...paneSizes } }, "PATCH").catch(() => {});
    }, 180);
  }
}
function resetPaneSize(spec) {
  delete paneSizes[spec.key];
  setPaneCssVar(spec, null);
  persistPaneSizes();
  showToast(t("resize.reset"));
}
function setupPaneResizers(serverPaneSizes) {
  loadStoredPaneSizes(serverPaneSizes);
  let activeDrag = null;

  const endDrag = () => {
    if (!activeDrag) return;
    const { handle, pointerId, onMove, onUp, moved } = activeDrag;
    activeDrag = null;
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
    window.removeEventListener("pointercancel", onUp);
    try {
      if (handle.hasPointerCapture?.(pointerId)) handle.releasePointerCapture(pointerId);
    } catch { /* ignore synthetic events */ }
    if (moved) {
      // Commit final dragged geometry while transitions are suppressed so release never rubber-bands
      void document.documentElement.offsetWidth;
    }
    handle.classList.remove("is-dragging");
    document.body.classList.remove("is-pane-resizing", "is-pane-resizing-col", "is-pane-resizing-row");
    if (moved) persistPaneSizes();
  };

  document.addEventListener("pointerdown", e => {
    if (e.button !== 0) return;
    const handle = e.target?.closest?.("[data-resize-pane]");
    if (!handle) return;
    const spec = PANE_SPECS[handle.dataset.resizePane];
    if (!spec) return;
    e.preventDefault();
    endDrag();
    const startX = e.clientX;
    const startY = e.clientY;
    const startVal = spec.measure();
    const pointerId = e.pointerId;
    try {
      handle.setPointerCapture?.(pointerId);
    } catch { /* synthetic pointer events may not have active capture id */ }
    handle.classList.add("is-dragging");
    document.body.classList.add("is-pane-resizing", spec.axis === "col" ? "is-pane-resizing-col" : "is-pane-resizing-row");

    const onMove = mv => {
      if (!activeDrag) return;
      const dx = mv.clientX - startX;
      const dy = mv.clientY - startY;
      if (!activeDrag.moved && Math.abs(dx) + Math.abs(dy) < 1) return;
      activeDrag.moved = true;
      const nextVal = clampPaneValue(spec, spec.delta(startVal, dx, dy));
      paneSizes[spec.key] = nextVal;
      setPaneCssVar(spec, nextVal);
    };
    const onUp = () => endDrag();
    activeDrag = { handle, pointerId, onMove, onUp, moved: false };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  });

  document.addEventListener("dblclick", e => {
    const handle = e.target?.closest?.("[data-resize-pane]");
    if (!handle) return;
    const spec = PANE_SPECS[handle.dataset.resizePane];
    if (!spec) return;
    e.preventDefault();
    resetPaneSize(spec);
  });

  document.addEventListener("keydown", e => {
    const handle = e.target?.closest?.("[data-resize-pane]");
    if (!handle) return;
    const spec = PANE_SPECS[handle.dataset.resizePane];
    if (!spec) return;
    if (e.key === "Enter" || e.key === "0" || e.key === "Backspace") {
      e.preventDefault();
      resetPaneSize(spec);
      return;
    }
    let dir = 0;
    if (spec.axis === "col") {
      if (e.key === "ArrowRight") dir = 1;
      else if (e.key === "ArrowLeft") dir = -1;
    } else {
      if (e.key === "ArrowDown") dir = 1;
      else if (e.key === "ArrowUp") dir = -1;
    }
    if (!dir) return;
    e.preventDefault();
    const cur = spec.measure();
    const nextVal = clampPaneValue(spec, cur + dir * (spec.step || 16));
    paneSizes[spec.key] = nextVal;
    setPaneCssVar(spec, nextVal);
    persistPaneSizes();
  });

  let resizeRaf = 0;
  window.addEventListener("resize", () => {
    if (resizeRaf) return;
    resizeRaf = requestAnimationFrame(() => {
      resizeRaf = 0;
      applyAllPaneSizes();
    });
  });
}

function highlightDomTextNodes(container, query) {
  const q = String(query || "").trim();
  if (!container || !q || typeof document === "undefined" || typeof document.createTreeWalker !== "function") {
    return 0;
  }
  const escapedQ = q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const rx = new RegExp(escapedQ, "gi");
  const showText = typeof NodeFilter !== "undefined" ? NodeFilter.SHOW_TEXT : 4;
  const accept = typeof NodeFilter !== "undefined" ? NodeFilter.FILTER_ACCEPT : 1;
  const reject = typeof NodeFilter !== "undefined" ? NodeFilter.FILTER_REJECT : 2;
  const walker = document.createTreeWalker(container, showText, {
    acceptNode(node) {
      const parent = node.parentElement || node.parentNode;
      if (!parent || !node.nodeValue) return reject;
      const tag = String(parent.tagName || "").toUpperCase();
      if (tag === "SCRIPT" || tag === "STYLE" || tag === "MARK" || tag === "BUTTON") return reject;
      if (typeof parent.closest === "function" && parent.closest("button, script, style, mark")) return reject;
      return accept;
    },
  });
  const nodes = [];
  let cur;
  while ((cur = walker.nextNode())) {
    rx.lastIndex = 0;
    if (rx.test(cur.nodeValue)) nodes.push(cur);
  }
  let matchCount = 0;
  for (const textNode of nodes) {
    const val = textNode.nodeValue || "";
    const frag = document.createDocumentFragment();
    let lastIdx = 0;
    let m;
    rx.lastIndex = 0;
    while ((m = rx.exec(val)) !== null) {
      if (m.index > lastIdx) {
        frag.appendChild(document.createTextNode(val.slice(lastIdx, m.index)));
      }
      const mark = document.createElement("mark");
      mark.textContent = m[0];
      frag.appendChild(mark);
      matchCount += 1;
      lastIdx = m.index + m[0].length;
      if (m[0].length === 0) {
        rx.lastIndex += 1;
      }
    }
    if (lastIdx < val.length) {
      frag.appendChild(document.createTextNode(val.slice(lastIdx)));
    }
    textNode.parentNode?.replaceChild(frag, textNode);
  }
  return matchCount;
}

function decorateProductDocInline(escapedHtml) {
  const out = renderInlineMarkdown(escapedHtml, false);
  const parts = out.split(/(<pre\b[^>]*>[\s\S]*?<\/pre>|<code\b[^>]*>[\s\S]*?<\/code>)/gi);
  for (let i = 0; i < parts.length; i += 2) {
    parts[i] = parts[i]
      .replace(/✅\s*(本次已修复|已实现)/g, '<span class="pdoc-pill is-ok">✅ $1</span>')
      .replace(/⚠️\s*(部分实现)/g, '<span class="pdoc-pill is-warn">⚠️ $1</span>')
      .replace(/❌\s*(未迁移)/g, '<span class="pdoc-pill is-miss">❌ $1</span>')
      .replace(/🚫\s*(有意不搬)/g, '<span class="pdoc-pill is-skip">🚫 $1</span>')
      .replace(/🧪/g, '<span class="pdoc-pill is-test">🧪</span>');
  }
  return parts.join("");
}

function stripProductDocHeadingMarkup(headingRaw) {
  return String(headingRaw || "")
    .replace(/<[^>]+>/g, "")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/\s+#+\s*$/, "")
    .trim();
}

function renderProductDocMarkdown(rawMd, label = "产品文档") {
  const text = String(rawMd || "")
    .replace(/^\uFEFF+/, "")
    .replace(/\r\n?/g, "\n");
  if (!text.trim()) {
    return { html: `<p class="muted">${esc(t("pdoc.loadFailed"))}</p>`, sections: [] };
  }
  const lines = text.split("\n");
  let html = "";
  let fenceChar = "";
  let fenceLen = 0;
  let inUl = false;
  let inOl = false;
  let detailsDepth = 0;
  let secIdx = 0;
  const sections = [];

  const closeLists = () => {
    if (inUl) { html += "</ul>"; inUl = false; }
    if (inOl) { html += "</ol>"; inOl = false; }
  };

  for (let li = 0; li < lines.length; li++) {
    const rawLine = lines[li];
    const trimmed = rawLine.trim();

    const fenceMatch = /^(`{3,}|~{3,})/.exec(trimmed);
    if (fenceMatch) {
      const marker = fenceMatch[1];
      if (!fenceChar) {
        closeLists();
        html += `<pre class="pdoc-pre"><code>`;
        fenceChar = marker[0];
        fenceLen = marker.length;
        continue;
      }
      if (marker[0] === fenceChar && marker.length >= fenceLen && trimmed.slice(marker.length).trim() === "") {
        html += `</code></pre>`;
        fenceChar = "";
        fenceLen = 0;
        continue;
      }
    }
    if (fenceChar) {
      html += escapeHtml(rawLine) + "\n";
      continue;
    }

    const detailsStartMatch = /^<details\b((?:"[^"]*"|'[^']*'|[^>"'])*)>(.*)$/i.exec(trimmed);
    if (detailsStartMatch) {
      closeLists();
      const rawAttrs = detailsStartMatch[1] || "";
      const isOpen = /(?:^|\s)open(?=\s|=|$)/i.test(rawAttrs);
      const rest = detailsStartMatch[2] || "";
      let summaryTxt = "";
      let inlineTail = "";
      let closedOnSameLine = false;
      let summaryHandled = false;

      const sumSameLine = /^\s*<summary\b[^>]*>([\s\S]*?)<\/summary>([\s\S]*)$/i.exec(rest);
      if (sumSameLine) {
        summaryTxt = sumSameLine[1].replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();
        inlineTail = sumSameLine[2] || "";
        summaryHandled = true;
      } else if (/^\s*<summary\b[^>]*>/i.test(rest)) {
        const bufParts = [rest.replace(/^\s*<summary\b[^>]*>/i, "")];
        let j = li + 1;
        while (j < lines.length) {
          const nextRaw = lines[j];
          const closeSum = /^([\s\S]*?)<\/summary>([\s\S]*)$/i.exec(nextRaw);
          if (closeSum) {
            bufParts.push(closeSum[1]);
            inlineTail = closeSum[2] || "";
            li = j;
            summaryHandled = true;
            break;
          }
          bufParts.push(nextRaw);
          j++;
        }
        summaryTxt = bufParts.join(" ").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();
        if (!summaryHandled) li = lines.length - 1;
      } else if (!rest.trim()) {
        let j = li + 1;
        while (j < lines.length && !lines[j].trim()) j++;
        if (j < lines.length) {
          const peekTrim = lines[j].trim();
          const peekSame = /^<summary\b[^>]*>([\s\S]*?)<\/summary>([\s\S]*)$/i.exec(peekTrim);
          if (peekSame) {
            summaryTxt = peekSame[1].replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();
            inlineTail = peekSame[2] || "";
            li = j;
            summaryHandled = true;
          } else if (/^<summary\b[^>]*>/i.test(peekTrim)) {
            const bufParts = [peekTrim.replace(/^<summary\b[^>]*>/i, "")];
            let k = j + 1;
            while (k < lines.length) {
              const nextRaw = lines[k];
              const closeSum = /^([\s\S]*?)<\/summary>([\s\S]*)$/i.exec(nextRaw);
              if (closeSum) {
                bufParts.push(closeSum[1]);
                inlineTail = closeSum[2] || "";
                li = k;
                summaryHandled = true;
                break;
              }
              bufParts.push(nextRaw);
              k++;
            }
            summaryTxt = bufParts.join(" ").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();
            if (!summaryHandled) li = lines.length - 1;
          }
        }
      } else {
        inlineTail = rest;
      }

      if (inlineTail) {
        const closeDet = /^([\s\S]*?)<\/details>\s*$/i.exec(inlineTail);
        if (closeDet) {
          inlineTail = closeDet[1];
          closedOnSameLine = true;
        }
      }

      html += `<details class="pdoc-details"${isOpen ? " open" : ""}><summary>${decorateProductDocInline(escapeHtml(summaryTxt || "更多"))}</summary><div class="pdoc-details-body">`;
      detailsDepth += 1;
      const tailTrim = inlineTail.trim();
      if (tailTrim) {
        html += `<p>${decorateProductDocInline(escapeHtml(tailTrim))}</p>`;
      }
      if (closedOnSameLine) {
        html += `</div></details>`;
        detailsDepth -= 1;
      }
      continue;
    }
    if (/^<\/details>\s*$/i.test(trimmed)) {
      closeLists();
      if (detailsDepth > 0) {
        html += `</div></details>`;
        detailsDepth -= 1;
      }
      continue;
    }

    if (!trimmed) {
      closeLists();
      continue;
    }

    if (trimmed.includes("|") && li + 1 < lines.length && isTableSeparator(lines[li + 1])) {
      const headerCells = splitTableRow(trimmed);
      const alignCells = splitTableRow(lines[li + 1]);
      if (headerCells.length === alignCells.length) {
        closeLists();
        const bodyRows = [];
        let j = li + 2;
        while (j < lines.length && lines[j].trim() && lines[j].includes("|") && !/^(`{3,}|~{3,})/.test(lines[j].trim())) {
          bodyRows.push(splitTableRow(lines[j]));
          j++;
        }
        const th = headerCells.map(c => `<th>${decorateProductDocInline(escapeHtml(c))}</th>`).join("");
        const trs = bodyRows.map(row => {
          const tds = headerCells.map((_, idx) => `<td>${decorateProductDocInline(escapeHtml(row[idx] ?? ""))}</td>`).join("");
          return `<tr>${tds}</tr>`;
        }).join("");
        html += `<div class="pdoc-table-wrap"><table class="pdoc-table"><thead><tr>${th}</tr></thead><tbody>${trs}</tbody></table></div>`;
        li = j - 1;
        continue;
      }
    }

    if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      closeLists();
      html += `<hr class="pdoc-hr">`;
    } else if (/^(#{1,3})\s+(.+)$/.test(trimmed)) {
      closeLists();
      const headingMatch = /^(#{1,3})\s+(.+)$/.exec(trimmed);
      const level = headingMatch[1].length;
      const headingRaw = headingMatch[2].trim();
      if (level === 1) {
        html += `<h1 class="pdoc-h1">${decorateProductDocInline(escapeHtml(headingRaw))}</h1>`;
      } else {
        const headingPlain = stripProductDocHeadingMarkup(headingRaw);
        if (!headingPlain) continue;
        secIdx += 1;
        const secId = `pdoc-sec-${secIdx}`;
        const refLabel = `[iClip ${label} · ${headingPlain}]`;
        sections.push({ id: secId, level, title: headingPlain, ref_label: refLabel });
        html += `<h${level} id="${secId}" class="pdoc-heading is-h${level}" data-pdoc-sec="${secId}"><span>${decorateProductDocInline(escapeHtml(headingRaw))}</span><button type="button" class="pdoc-copy-ref" data-pdoc-copy-ref="${esc(refLabel)}" title="${esc(refLabel)}">${esc(t("pdoc.copyRef"))}</button></h${level}>`;
      }
    } else if (/^>(?:\s|$)/.test(trimmed)) {
      closeLists();
      const bqLines = [];
      let j = li;
      while (j < lines.length && /^>(?:\s|$)/.test(lines[j].trim())) {
        bqLines.push(lines[j].trim().replace(/^>\s?/, ""));
        j++;
      }
      const bqHtml = bqLines
        .filter(Boolean)
        .map(bl => `<p>${decorateProductDocInline(escapeHtml(bl))}</p>`)
        .join("");
      html += `<blockquote class="pdoc-callout">${bqHtml}</blockquote>`;
      li = j - 1;
    } else if (/^[-*]\s+/.test(trimmed)) {
      if (inOl) { html += "</ol>"; inOl = false; }
      if (!inUl) { html += "<ul>"; inUl = true; }
      const itemTxt = trimmed.replace(/^[-*]\s+/, "");
      html += `<li>${decorateProductDocInline(escapeHtml(itemTxt))}</li>`;
    } else if (/^\d+\.\s+/.test(trimmed)) {
      if (inUl) { html += "</ul>"; inUl = false; }
      if (!inOl) { html += "<ol>"; inOl = true; }
      const itemTxt = trimmed.replace(/^\d+\.\s+/, "");
      html += `<li>${decorateProductDocInline(escapeHtml(itemTxt))}</li>`;
    } else {
      closeLists();
      html += `<p>${decorateProductDocInline(escapeHtml(trimmed))}</p>`;
    }
  }
  closeLists();
  if (fenceChar) html += `</code></pre>`;
  while (detailsDepth > 0) {
    html += `</div></details>`;
    detailsDepth -= 1;
  }
  return { html, sections };
}

function docVersion() {
  const version = state.productDoc.docs?.software?.version || state.workspace?.version;
  return [version && "v" + version, state.workspace?.build_commit].filter(Boolean).join(" · ");
}

// Also read by scripts/build_doc_index.py. Keep regex syntax common to JS and Python (ASCII).
const DOC_SOURCE_REF = /^((?:favbrain|scripts|docs|skills)\/[\w\u4e00-\u9fff./-]+\.(?:py|js|css|html|md|json))(?::([0-9]+)(?: · (.+))?)?$/;
const DOC_SECTION_REF = /^[FP]-[0-9]+$/;

// Only known F/P identifiers navigate. Source positions are plain copyable text, never file URLs.
function linkDocReferences(article) {
  const pd = state.productDoc;
  const ids = new Map(pd.sections.map(sec => [sec.title.split(" ")[0], sec]));
  for (const node of article.querySelectorAll("code")) {
    if (node.closest("pre")) continue;
    const text = node.textContent;
    const button = document.createElement("button");
    button.type = "button";
    if (DOC_SECTION_REF.test(text) && ids.has(text)) {
      const sec = ids.get(text);
      button.className = "pdoc-link";
      button.dataset.pdocTarget = sec.id;
      button.textContent = text;
      button.title = sec.title;
      node.replaceWith(button);
    } else if (DOC_SOURCE_REF.test(text) && !text.includes("..")) {
      button.className = "pdoc-copy-ref";
      button.dataset.pdocPath = text;
      button.textContent = t("pdoc.copyPath");
      button.title = text;
      node.after(button);
    }
  }
}

function renderProductDocDialog() {
  const pd = state.productDoc;
  const doc = pd.docs?.[pd.key];
  const body = $("product-doc-body");
  const toc = $("product-doc-toc");
  const jump = $("pdoc-jump-menu");
  const updated = $("product-doc-updated");
  for (const tab of document.querySelectorAll(".pdoc-tabs button")) {
    const selected = tab.id === "pdoc-" + pd.key;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    tab.disabled = !pd.docs?.[tab.id.slice(5)];
    if (selected) $("pdoc-content").setAttribute("aria-labelledby", tab.id);
  }
  pd.hits = [];
  pd.sections = [];
  toc.replaceChildren();
  jump.replaceChildren();
  $("product-doc-chips").hidden = !doc;
  if (!doc) {
    body.innerHTML = pd.error
      ? `<p class="pdoc-error">${esc(t("pdoc.loadFailed"))} <button type="button" class="btn" data-pdoc-retry>${esc(t("pdoc.retry"))}</button></p>`
      : `<p class="muted pdoc-status">${esc(t("pdoc.loading"))}</p>`;
    return;
  }
  updated.hidden = false;
  updated.textContent = [docVersion(), doc.updated_at && t("pdoc.updated", { d: doc.updated_at }),
    ["custom", "fallback"].includes(doc.source_kind) && t("pdoc." + doc.source_kind)].filter(Boolean).join(" · ");
  const label = doc.source_kind === "custom" ? "产品文档" : t("pdoc." + pd.key);
  const rendered = renderProductDocMarkdown(doc.markdown, label);
  pd.sections = rendered.sections;
  pd.activeSecId = pd.sections[0]?.id || "";
  toc.innerHTML = pd.sections.map(sec =>
    `<button type="button" class="pdoc-toc-item is-h${sec.level}${pd.activeSecId === sec.id ? " is-active" : ""}" data-pdoc-toc="${sec.id}">${esc(sec.title)}</button>`
  ).join("");
  for (const sec of pd.sections) jump.add(new Option((sec.level === 3 ? "　" : "") + sec.title, sec.id));
  for (const chip of $("product-doc-chips").querySelectorAll("[data-pdoc-auto]")) chip.remove();
  if (pd.key === "developer") {
    for (const sec of pd.sections.filter(s => s.level === 2)) {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "pdoc-chip";
      chip.dataset.pdocAuto = "1";
      chip.dataset.pdocTarget = sec.id;
      chip.textContent = sec.title.replace(/^D-\d+\s+/, "");
      updated.before(chip);
    }
  }
  for (const chip of $("product-doc-chips").querySelectorAll("[data-pdoc-jump]")) {
    const target = pd.sections.find(sec => sec.title.includes(chip.dataset.pdocJump));
    chip.hidden = !target;
    chip.dataset.pdocTarget = target?.id || "";
  }
  body.innerHTML = `<div class="pdoc-article">${rendered.html}</div>`;
  linkDocReferences(body);
  body.scrollTop = toc.scrollTop = 0;
  searchProductDoc();
}

function openAncestorDetails(el, stopAt = null) {
  let cur = el?.parentElement || el?.parentNode || null;
  while (cur && cur !== stopAt) {
    if (String(cur.tagName || "").toUpperCase() === "DETAILS") cur.open = true;
    cur = cur.parentElement || cur.parentNode || null;
  }
}

function setActiveDocSection(secId) {
  state.productDoc.activeSecId = secId;
  const menu = $("pdoc-jump-menu");
  if (menu) menu.value = secId;
  const toc = $("product-doc-toc");
  if (!toc) return;
  for (const btn of toc.querySelectorAll("[data-pdoc-toc]")) {
    const active = btn.dataset.pdocToc === secId;
    btn.classList.toggle("is-active", active);
    if (active && toc.clientHeight) {
      const rect = btn.getBoundingClientRect(), box = toc.getBoundingClientRect();
      if (rect.top < box.top || rect.bottom > box.bottom) toc.scrollTop += rect.top - box.top - 10;
    }
  }
}

function scrollProductDocToSection(secId) {
  const bodyEl = $("product-doc-body");
  const escId = (typeof CSS !== "undefined" && typeof CSS.escape === "function") ? CSS.escape(secId) : secId;
  const target = bodyEl?.querySelector?.(`[id="${escId}"]`) || $(secId);
  if (!target) return;
  openAncestorDetails(target, bodyEl);
  setActiveDocSection(secId);
  target.scrollIntoView({ behavior: "instant", block: "start" });
}

function moveDocMatch(delta) {
  const pd = state.productDoc;
  const total = pd.hits.length;
  if (!total) return;
  pd.hits[pd.position]?.classList.remove("is-current");
  pd.position = (pd.position + total + delta) % total;
  const hit = pd.hits[pd.position];
  hit.classList.add("is-current");
  openAncestorDetails(hit, $("product-doc-body"));
  hit.scrollIntoView({ block: "center", inline: "nearest" });
  $("product-doc-match-count").textContent = `${pd.position + 1} / ${total}`;
}

function searchProductDoc() {
  const pd = state.productDoc;
  const body = $("product-doc-body");
  const article = body.querySelector(".pdoc-article");
  if (!article) return;
  // Preserve disclosures and their scroll positions while removing only our last search marks.
  const parents = new Set();
  for (const hit of pd.hits) {
    parents.add(hit.parentNode);
    hit.replaceWith(document.createTextNode(hit.textContent));
  }
  for (const parent of parents) parent?.normalize();
  body.querySelector(".pdoc-empty")?.remove();
  pd.query = $("product-doc-search").value.trim();
  highlightDomTextNodes(article, pd.query);
  pd.hits = Array.from(article.querySelectorAll("mark"));
  pd.position = 0;
  $("product-doc-search-clear").hidden = !pd.query;
  $("pdoc-prev").hidden = $("pdoc-next").hidden = !pd.hits.length;
  const count = $("product-doc-match-count");
  count.hidden = !pd.query;
  count.textContent = "0";
  if (pd.hits.length) {
    // For a template key, take the reader to its definition before its references.
    const definition = pd.hits.findIndex(hit => hit.closest(".pdoc-heading"));
    if (definition >= 0) pd.hits = pd.hits.slice(definition).concat(pd.hits.slice(0, definition));
    moveDocMatch(0);
  } else if (pd.query) {
    const other = pd.key === "software" ? "developer" : "software";
    const link = pd.docs[other] ? `<button type="button" class="btn-link" data-pdoc-other>${esc(t("pdoc.other", { name: t("pdoc." + other) }))}</button>` : "";
    article.insertAdjacentHTML("beforebegin", `<div class="pdoc-empty">${esc(t("pdoc.noMatches", { q: pd.query }))} ${link}</div>`);
    body.scrollTop = 0;
  }
}

async function openProductDocReader() {
  const dlg = $("product-doc-dialog"), pd = state.productDoc;
  if (!dlg) return;
  if (!dlg.open) {
    pd.key = "software";
    $("product-doc-search").value = "";
    show("product-doc-dialog");
    $("product-doc-search").focus();
  }
  if (pd.loadPromise) return pd.loadPromise;
  pd.error = "";
  renderProductDocDialog();
  if (pd.docs) return;
  pd.loadPromise = api("/api/product-doc").then(res => {
    if (!res?.markdown) throw new Error();
    pd.docs = { software: res, developer: res.developer };
  }).catch(() => {
    pd.error = t("pdoc.loadFailed");
  }).finally(() => {
    pd.loadPromise = null;
    if (dlg.open) renderProductDocDialog();
  });
  return pd.loadPromise;
}

function setupProductDoc() {
  const dlg = $("product-doc-dialog");
  if (!dlg) return;
  const pd = state.productDoc;
  const search = $("product-doc-search");
  const body = $("product-doc-body");
  let timer;
  for (const id of ["docs-btn", "open-product-doc-btn"]) {
    $(id)?.addEventListener("click", () => openProductDocReader());
  }
  document.addEventListener("keydown", e => {
    if (e.key === "F1" && !dlg.open && !e.isComposing) {
      e.preventDefault();
      openProductDocReader();
    }
  });
  dlg.addEventListener("close", () => {
    clearTimeout(timer);
    // The mobile drawer is closed by show(), so restore focus to its visible trigger.
    if (!dlg.open && !document.querySelector("dialog[open]") && $("show-sidebar").offsetWidth) $("show-sidebar").focus();
  });
  dlg.addEventListener("keydown", e => {
    if (e.isComposing) return;
    if (((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "f") || (e.key === "/" && e.target !== search)) {
      e.preventDefault();
      search.focus();
      search.select();
    } else if (e.target === search && e.key === "Enter") {
      e.preventDefault();
      clearTimeout(timer);
      if (pd.query !== search.value.trim()) searchProductDoc();
      else moveDocMatch(e.shiftKey ? -1 : 1);
    } else if (e.target.matches(".pdoc-tabs button") && ["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) {
      e.preventDefault();
      const next = e.key === "Home" ? "software" : e.key === "End" ? "developer" : pd.key === "software" ? "developer" : "software";
      $("pdoc-" + next).click();
    }
  });
  search.addEventListener("input", e => {
    clearTimeout(timer);
    if (!e.isComposing) timer = setTimeout(searchProductDoc, 140);
  });
  search.addEventListener("compositionend", () => {
    clearTimeout(timer);
    timer = setTimeout(searchProductDoc, 140);
  });
  $("pdoc-jump-menu").addEventListener("change", e => scrollProductDocToSection(e.target.value));
  dlg.addEventListener("click", e => {
    if (e.target === dlg) return dlg.close();
    const btn = e.target.closest("button");
    if (!btn) return;
    if (btn.hasAttribute("data-pdoc-retry")) return openProductDocReader();
    if (btn.hasAttribute("data-pdoc-other")) return $(pd.key === "software" ? "pdoc-developer" : "pdoc-software").click();
    if (btn.matches(".pdoc-tabs button")) {
      clearTimeout(timer);
      const key = btn.id.slice(5);
      if (pd.key !== key) {
        pd.key = key;
        renderProductDocDialog();
      }
      btn.focus();
      return;
    }
    if (btn.id === "product-doc-search-clear") {
      clearTimeout(timer);
      search.value = "";
      searchProductDoc();
      search.focus();
      return;
    }
    if (btn.id === "pdoc-prev" || btn.id === "pdoc-next") return moveDocMatch(btn.id === "pdoc-prev" ? -1 : 1);
    const target = btn.dataset.pdocToc || btn.dataset.pdocTarget;
    if (target) {
      scrollProductDocToSection(target);
      if (btn.classList.contains("pdoc-link")) {
        const heading = $(target);
        heading.tabIndex = -1;
        heading.focus({ preventScroll: true });
        if (heading.textContent.startsWith("P-")) {
          let el = heading.nextElementSibling;
          while (el && !el.matches("details, .pdoc-heading")) el = el.nextElementSibling;
          if (el?.matches("details")) el.open = true;
        }
      }
      return;
    }
    const path = btn.dataset.pdocPath;
    const label = btn.dataset.pdocCopyRef;
    if (path || label) {
      const text = path || [label, docVersion()].filter(Boolean).join(" · ");
      copyText(t(path ? "pdoc.copyPath" : "pdoc.copyRef"), text, t("copied"));
    }
  });
  body.addEventListener("scroll", () => {
    const top = body.getBoundingClientRect().top + 64;
    let id = pd.sections[0]?.id;
    for (const h of body.querySelectorAll("[data-pdoc-sec]")) {
      if (!h.getClientRects().length) continue;
      if (h.getBoundingClientRect().top > top) break;
      id = h.dataset.pdocSec;
    }
    if (id && id !== pd.activeSecId) setActiveDocSection(id);
  });
}

async function boot() {
  document.querySelectorAll("[data-icon]").forEach(el => el.innerHTML = icon(el.dataset.icon));
  state.workspace = await api("/api/bootstrap").catch(() => api("/api/workspace"));
  const caps = state.workspace?.enabled_capabilities || state.workspace?.plugins?.enabled_capabilities;
  state.capabilities = { ...DEFAULT_CAPS, ...(caps && typeof caps === "object" ? caps : {}) };
  state.enabledPlugins = Array.isArray(state.workspace?.enabled_plugins) ? state.workspace.enabled_plugins : [];
  const savedZoom = preference("reader_font_scale");
  applyReaderZoom(savedZoom ? Number(savedZoom) : 100, { persist: false });
  applyReaderExpand(false);
  const savedPrefs = state.workspace?.preferences || {};
  const resolvedLang = params.get("lang") || savedPrefs.lang || preference("lang") || state.workspace?.default_lang || navigator.language;
  currentLang = String(resolvedLang || "en").startsWith("zh") ? "zh" : "en";
  const resolvedTheme = savedPrefs.theme || preference("theme") || "light";
  document.documentElement.dataset.theme = resolvedTheme === "dark" ? "dark" : "light";
  applyBrand();
  applyLanguage();
  applyCapabilityVisibility();
  setupLibrary();
  setupLayers();
  setupRadar();
  setupNoteChat();
  setupPaneResizers(savedPrefs.pane_sizes);
  setupCapture();
  setupReader();
  setupHostBridge();
  setupAISettings();
  setupSync();
  setupQueueDrawer();
  setupProductDoc();
  if (!demo) setupBookmarklet();
  await Promise.all([loadPatterns(), refresh()]);
  reportAppPageView(activeModule(state.view), { subview: String(state.view || "all") });
  if (!demo) {
    loadSyncStatus().catch(() => {});
    setInterval(() => {
      if (!syncVisible() && state.syncStatus?.window.enabled &&
          state.syncStatus.connectors.some(c => c.state.automatic)) loadSyncStatus().catch(() => {});
    }, 30000);
  }
}
boot().catch(error);
