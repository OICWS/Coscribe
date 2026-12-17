# Plan: what is open now

Short on purpose: only what is still open, each with where to read more. What shipped lives in
[`docs/log/`](log/) (newest) and [`office-agent/ROADMAP.md`](../office-agent/ROADMAP.md) (short
index of the older history); why things are the way they are lives in
[`docs/decisions/`](decisions/) and [`ARCHITECTURE.md`](../ARCHITECTURE.md). Update this file in the
PR that changes the picture, and take a line out when its work is done; keep it under about 150
lines.

Last reviewed: 2026-12-16.

## Direction

Set by the maintainer (2026-11-25): Coscribe's value is its office capabilities, not only the
full app. (1) Raise and prove office output quality with measurable evaluations
(`office-agent/evals/`). (2) Package the strongest capabilities one at a time as standalone
plugins for other agent platforms, sharing one engine with the app (decision 0069). Prefer work
that serves these. The order of work is the sub-issue order of the Plan issue, #1341.

Prune this file to direction and uncommitted ideas: it is about 600 lines against its 150-line aim, and assigned work now lives in issues (`docs/workflow.md`, decision 0071).

Track gaps in path discovery under #1378. Verify each new consumer or test mapping against
a real change. Keep the full relevant suites when only a component guide is known.

Check the [Activity page](log/2026-12-15-settings-activity.md) in the Windows desktop
app, including opening the original log from the download. Log rotation and shared reason labels
are not on the page yet (#1421).

Verify the read-only Excel grid (#1073) in the Windows desktop app, opening the preview while
Microsoft Excel has the workbook open.

Verify the unified Files previews and live Doc drafts (#1082) in the Windows desktop app, with the
Office conversion engines and reading during writes.

Saved logins for the built-in browser (#1217, decision 0064): the server and the desktop app type
a login only into its own site, Settings › Browser lists the saved logins and clears browsing
data, and the Browser panel offers to save a login after a manual sign-in
(`docs/log/2026-12-04-save-login-offer.md`).

Desktop verification for the Simple conversation activity robot (#1085) covers the
indicator at normal Windows display scaling.

Desktop verification for messages added while working (#1101) covers copying one after reload.

Check the slide card's preview-to-edit transition and double-clicking text near the top of
a slide in the Windows desktop app. See [the slide card log](log/2026-12-01-stable-slide-card.md).
Check there too that typing in a slide built from SVG pages moves no other text and the typed text
does not jump on leaving it ([log](log/2026-12-12-steady-slide-typing.md), #1382).

Use the [document lifecycle](document-lifecycle.md) for controlled changes (#1381).
[Stage 1](log/2026-12-14-document-positions.md) covers conflicting edits, path reuse,
failed file moves and stale PDF page positions on the existing paths.
The approved PDF insert uses the [single-file receipt](log/2026-12-14-single-file-commit.md).
[Doc block saves](log/2026-12-15-doc-block-commit.md) publish history before the body.
[Doc recovery drafts](log/2026-12-15-doc-recovery-drafts.md) survive panel closure and restart.
The [remaining route adapters](log/2026-12-15-route-reservations.md) reserve user files.
Interrupted grouped saves now recover for a Doc rename (#1479), Doc history (#1480), Doc text and
pictures (#1464), a Slides panel save (#1427), a trash (#1509) and a board edit's undo (#1508); a
cross-volume move stopped after publication is checked on Windows (#1512) and a stale dashboard
write is refused (#1511). Open: the Windows Office reopen of a large document in the
[stage plan](document-lifecycle.md); a stopped cross-volume move is reported only when the move is
repeated, and it leaves an empty `.coscribe-move-*` folder at the destination (#1512); a dataset
created at a new name while coscribe writes there is not checked (#1511).

Shared workspace sessions and conversation files (#1188) shipped
(`docs/log/2026-12-02-workspace-conversations.md`). Stale Office edits are refused with the
pending change kept (#1356, #1463, #1465, #1502). Next, claim implicit output names atomically, and
offer an independent copy of selected files with their sources and origins.

Scheduled workflow file history and the workspace filter (#1188) shipped
(`docs/log/2026-12-02-scheduled-run-files.md`). Verify opening This run and its file previews in
the Windows desktop app.
Verify Windows packages with fresh, upgraded and damaged app data (#1193, #1195).
Code tasks and sub-agents [stop repeated failures](log/2026-12-15-delegate-retries.md).
A [follow-up during delegation](log/2026-12-15-delegate-follow-up.md) can get an answer while the child keeps working.
The planner will verify [short Office checks](log/2026-12-15-short-office-checks.md) on a live model (#1196).
Verify that a live model declares the required write tool when it delegates a file deliverable (#1268).

## Next, in order

1. **A more agentic coscribe, measured** (#819), each step scored by `office-agent/evals/agentic/`.
   Done: the evaluation (#820), the end-of-turn plan check (#821), the small model for side calls
   (#822), the delivery check of the Office files a turn wrote (#824), and, put before step 5 by
   the maintainer, a background script's end reported to its conversation (#826), Stop keeping the
   reply so far (#827) and a script moving to the background at its time limit or when the person
   writes mid-turn (`docs/log/2026-11-07-script-to-background.md`); a brief of what each folder
   holds (`docs/log/2026-11-08-folder-brief.md`) and an offer to save a job as a workflow or skill
   (`docs/log/2026-11-08-save-offer.md`); a connector the conversation offers on a card in the
   chat and the person connects in Settings (decision 0046, `docs/log/2026-11-11-connector-card.md`),
   the last of the plan's six steps. Next: the plan's measurements again on a model that does not
   pass every task already.
2. **Workflows** (#843; decisions 0028 to 0040, and 0042). Phases P0 to P5 are done
   (`docs/log/`, 2026-10-29 to 2026-11-02). Parallel steps are merged (#789, decision 0036),
   and so are the simple view in words (#839, decision 0037) and the run page that
   says how it went before its steps (#840, decision 0038). A task that starts on something
   new in a connector is merged (#851, decision 0039), and so are the steps a run adds when a step
   fails at proactive or above (#861, decision 0042). Merged too: a task that starts on an event a
   program on the machine sends (#853, decision 0040), and a run asking before its models use
   more tokens, with nothing to set (#862, decision 0043), whose budget now counts llm steps'
   tokens (`docs/log/2026-11-15-llm-step-tokens.md`). A high or full step's agent hands parts of
   its task to sub-agents held to the step's rules (decision 0051,
   `docs/log/2026-11-18-workflow-step-sub-agents.md`). Open: adding steps when nothing failed.
   The approved PDF insertion keeps a [durable answer](log/2026-12-14-pdf-answer.md)
   across checkpoint orders. Scheduled runs now share a [status and pause query](log/2026-12-15-run-state-query.md).
   Next for [Office job recovery](office-runtime.md) (#1384),
   retain old receipts and the shared claim (#1381) when extending to called tasks and lanes
   (#1106, #843). [Transcript and tool outcome reads](log/2026-12-15-transcript-query.md)
   now agree, [attachment references](log/2026-12-15-attachment-query.md) resolve against current
   access (#1439) and [fixed PDF checks](log/2026-12-15-independent-pdf.md) run without LangGraph
   (#1469). Next cover deletion. Keep standalone tools (#1261) independent. The host stays in
   Python ([decision 0079](decisions/0079-the-office-runtime-host-stays-in-python.md), #1506);
   [validate on Windows](office-runtime-validation.md) before enabling delegated mutations.

3. **How turns go, measured in real use** (#867, decision 0045). Done: one line per turn in
   `turns.jsonl`, without the conversation's words (`docs/log/2026-11-10-turn-trace.md`), and
   eight agentic evaluation tasks replayed from recorded answers in the PR checks, the three that
   run a script with its recorded output (`docs/log/2026-11-10-eval-replay.md`,
   `docs/log/2026-11-10-plan-order.md`, `docs/log/2026-11-16-eval-script-tapes.md`); a sub-agent's
   run and a workflow agent step's pass counted too (`docs/log/2026-11-15-trace-subagent-turns.md`).
   A failed turn saved by the person as a file, which `evals/agentic/candidate.py` turns into a
   task to finish by hand (decision 0052, `docs/log/2026-11-18-failed-turn-export.md`).
   Next: a nightly replay of the three that write Office files.
4. **A workspace is a folder the person picks** (#926, decision 0048). Phases, one PR
   each: A the folder access card in chats and Settings' Folder access; B attachments and pasted
   pictures in `.coscribe/uploads/`; C the first start, no hidden default, environments and tasks
   moved over; D `.coscribe/settings.json` and `mcp.json`. A part 1 (the card in chats) is in
   `docs/log/2026-11-16-folder-access-card.md`; part 2 (Settings' environments table and the
   Allowed folders dialog, applied without a restart) is in `docs/log/2026-11-17-allowed-folders.md`.
   The edit dialog on one page, called a workspace in the UI, is in
   `docs/log/2026-11-18-workspace-dialog.md`. A browser level per site (decision 0050) is in
   `docs/log/2026-11-18-site-browser-levels-server.md`, `-desktop.md` and `-ui.md`. A task's
   reach (what it reaches, its folder inputs picked from it, a folder outside it allowed on the
   spot) is in `docs/log/2026-11-18-task-reach-server.md` and `-ui.md`. B is in
   `docs/log/2026-11-18-uploads-in-workspace.md`. C's server part (the first workspace) is in `docs/log/2026-11-18-first-workspace-server.md`.
   The first-start dialog is in `docs/log/2026-11-18-first-workspace-ui.md` (no chat-only
   conversation: the dialog has no skip, so Default always has a folder). D part 1 (settings and
   connectors wait for "Use them" and the file tools can't write them) is in
   `docs/log/2026-11-19-workspace-settings-trust.md`. D part 2 (an accepted `mcp.json` connects
   for that workspace's conversations) is in `docs/log/2026-11-19-workspace-connectors.md`, part 3
   (`settings.json`'s permissions decide gated calls) in `docs/log/2026-11-19-workspace-permissions.md`.
   The Python dependency update (#1390) merged after the workspace path fix (#1397). Keep the
   existing containment property and its generated cases.
   A workspace reaches only the Allowed folders it picks (decision 0053); the server is in
   `docs/log/2026-11-19-allowed-folders-per-workspace.md`, the dialog's picker in
   `docs/log/2026-11-19-workspace-folder-picker.md`. `settings.json`'s env reaches scripts and commands in `docs/log/2026-11-21-workspace-settings-env.md`.
5. **Plugins in the Claude and Codex format** (#1036, decision 0058). All seven steps shipped
   (logs `2026-11-22-plugin-folders` to `2026-11-25-plugin-export` in `docs/log/`). Open from
   step 4: Discover's own catalog still adds a plugin's skills one by one and is built by hand;
   building it from the curated repositories' `marketplace.json` and adding its plugins whole,
   and following an entry that points to another GitHub repository (`github`, `git-subdir`).
6. **Coscribe's best office work as plugins for any agent** (direction set by the maintainer
   2026-11-25). Coscribe's value is its office quality, measured against public benchmarks
   (#1072), more than the app around it; people look for plugins first, so the strongest
   capabilities also ship as standalone plugins that install in Claude, Codex or another agent
   and name what Coscribe adds (live preview, slide-by-slide editing, render checks). A
   capability qualifies when those agents have nothing as good, its output is a plain file, and
   its engine can be split out. Order, one at a time; the next starts once the previous one passed
   a live client check and the next one's design note was read, without waiting for public
   response to a release (maintainer, 2026-12-16):
   1. **PPTX Pages** uses the [standalone compiler](log/2026-12-14-pptx-core.md)
      for SVG pages and HTML sections. The [folder builder and command line](log/2026-12-15-pptx-cli.md)
      work without the app. The [MCP adapter and plugin](log/2026-12-15-pptx-mcp.md) shipped
      (#1433); release waits on #1275.
   2. **Dashboard** exports one offline HTML file with sources for each figure. The
      [MCP tools and plugin](log/2026-12-16-dashboard-mcp.md) use the same engine as the
      [command line](log/2026-12-16-dashboard-cli.md). The planner's live client check remains (#1261).
   3. **Editing an existing deck** (PPTX Editing): slides, SmartArt, tables, formulas and
      animation on a person's own template without breaking it. Phase 1 follows the Dashboard
      live client check and the reviewed design note (#1261, D4).
   Not now: Word and Excel (Claude's own skills cover most of it; the tracked-change core is
   docx-mcp's). Not split: Design and Doc, which need Coscribe's canvas and editor.
   Shape (decision 0069): an engine is a package in `office-agent/packages/` that the app itself
   uses, and `coscribe-mcp` exposes it to other agents as a thin adapter. PDF reading went first
   as the smallest engine (#1261, #1273). The PPTX Pages plugin and local build and check tools followed (#1280).
   Open for the server: a real client run, PyPI and Registry publication (#1275, release checks
   [prepared](log/2026-12-15-mcp-release-preparation.md) by #1456), and per-user
   authorization before any writable HTTP tool.
   Published from a GitHub repository with a `marketplace.json`, which Claude and Codex add
   directly and Coscribe's Discover reads as a source (step 4 of #1036).

## Open, smaller

- **A code PR's CI takes about 30 minutes** (`docs/log/2026-12-17-no-ci-wait.md`). The Windows
  `pytest` job runs all ~5,850 tests in ~27 minutes whenever `scripts/ci_scope.py` falls back to
  `full`, and it does for every change under `office-agent/packages/` (the plugin engines), which
  the import graph does not place. Two Codex tasks follow: place the packages in the graph, and
  split the Windows full run into parallel shards. Then `PR text / independent-review` requires
  Codex's clean review on every code PR, so the merger can turn on GitHub auto-merge after
  reading the diff (Collins chose all four, 2026-12-17).
- **The conversation list waits on a conversation being built** (#1451, part B; `docs/log/2026-12-15-thread-list-retry.md`). `_get_session` in `web/app.py` builds `ChatSessionLG`
  on the event loop, so `GET /api/threads` sent at page load waits for it and can pass the 5 s
  timeout on Windows. The frontend now retries (part A); the server side is still open.
- **A conversation's saved model, after #1416** (`docs/log/2026-12-15-conversation-keeps-its-model.md`).
  A /fork starts on the default model, not its source's (`ThreadFiles.copy_for_fork` could copy
  `<thread>.model.json`).
- **Office lock files and deletes, after #1318's fix A** (`docs/log/2026-12-12-auto-mode-asks-before-deleting.md`).
  A relative `~$name` path can't be read or written: `Path.expanduser()` takes `~$name` for a
  user's home (another user's folder on Windows, an error elsewhere), so `WorkspaceScope.resolve`
  should read such a name as a file. For the maintainer: Accept Edits still runs `DeleteFile`
  unasked (risk `WRITE_LOCAL`), and a script or command can still delete in Auto mode, judged by
  the reviewer.
- **A Doc's Word export loses some layout its PDF keeps** (found on #1346). `docx_markdown` writes
  a picture as a one-line note, the shared block parser (`office/markdown_blocks.py`) joins a code
  block's lines and a paragraph's hard line breaks into one paragraph, and HTML and link
  definitions (blocks of kind `other`) are dropped; a heading underlined with `===` or `---`, or
  one of level 4 or more, comes out as a paragraph, and a nested list item or quote is written at
  the first level. Until the export keeps them, CheckDocument gives no page count for a Doc that
  has any of them (for nesting, past two levels).
- **The frontend frame's room, after step 1 of #1340.** The workflow feature's own helpers and
  two task-page parts moved into `components/workflow/` (frame 32788 to 30629 of 33000 lines).
  Next candidates: the Scheduled page (`RunPanel`, `ScheduledTaskDetail`, `ScheduledTaskModal`,
  `ScheduleFields`, `ConnectorTriggerFields`, `WebhookTriggerFields`, `ItemInputs`, about 1,900
  lines) and `lib/workflowLabels.ts` with `lib/workflowEdit.ts` (550). Three of those pages and
  `workflowEdit.ts` have entries in `quality/baseline.json` keyed by their path, and
  `scripts/loosened.py` reads a moved key as a new one, so such a move needs the maintainer's
  `loosening-approved` label, or `loosened.py` reading a moved key with an equal or smaller
  number as not new. The maintainer chose (2026-12-11, #1340) to stop here and come back when the
  frame has about 1,000 lines of room left: first change `loosened.py` that way, then move these.
- **Revision checks beyond the first Office writers** (#1264, #1381). File moves
  [carry the document group](log/2026-12-15-document-moves.md). Word review edits are checked inside
the writer lock ([#1465](log/2026-12-15-word-review-revision.md)). Extend protection to page and
manifest groups, and future MCP writes (#1261). Keep pending
  drafts independent across delegated work. An unrelated change seen by a workspace
  scan never establishes who saved it.

- **Clearing what chats made without deleting them** (follow-up of #1247). The delete dialog can
  move a chat's own files to the Recycle Bin; the Artifacts page still deletes one at a time.
  Wanted: select several there, and filter by the chat that made them. Also open: a file another
  chat only read is kept, but a chat deleted earlier no longer counts, and a scheduled run's
  files are never offered. Trashing a deck or a Doc this way leaves its pages or side folder,
  whose files would each need the same checks.

- **Office tools: names and new capabilities** (#1197, naming agreed 2026-12-02). The title a
  person reads (PascalCase, in Claude Code's style) comes from one table,
  `coscribe/tool_titles.py`, which a plugin's MCP `title` reuses. Shipped: Search documents and the table.
  Open at the plugin step: whether a plugin's MCP tool `name` keeps the PascalCase id or the
  snake_case most connectors use (Claude Code's own tools are PascalCase, its connectors' are not).
  The ids move to those names too (decision 0063, #1207): an old id keeps working through
  `RENAMED` (shipped). Renamed so far: the file tools (`Glob`, `Grep`, `Read`, `Write`, `Edit`,
  `MultiEdit`, `CopyFile`, `MoveFile`, `DeleteFile`, `FileInfo`), the Word tools (`ReadDocument`,
  `WriteDocument`, `ReplaceDocumentText` and the rest) and the Excel tools (`ReadSpreadsheet`,
  `WriteCells`, `EditSpreadsheet`, `RecalculateSpreadsheet`) and the 43 PowerPoint tools
  (`ReadPresentation`, `WritePresentation`, `BuildPresentation`, `EditShape` and the rest), the
  PDF tools (`ReadPdf`, `WritePdf`, `EditPdf`) with
  `ConvertFile`, and the 24 browser tools (`OpenPage`, `ReadPage`, `Click`, `Type` and the
  rest), and the web and picture tools (`WebSearch`, `WebFetch`, `HttpRequest`, `ViewPage`,
  `ViewImage` and the rest), and the scripts, background tasks, sub-agents and waits (`RunPython`,
  `RunNode`, `InstallPackage`, `DelegateToCode`, `Agent`, `ReviewWork`,
  `Wait`, `WaitUntil` and the rest), and the task, question, memory and conversation tools
  (`TaskCreate`, `AskUserQuestion`, `ExitPlanMode`, `Remember`, `React`, `ListConversations` and
  the rest), and the skill, connector and deferral tools (`Skill`, `ReadSkillFile`, `ToolSearch`,
  `UseTool`, `FindConnector`, `OfferConnector`, `SaveConnectorFile`), and the scheduled task and
  workflow tools (`CreateScheduledTask`, `ListScheduledTasks`, `DraftWorkflow`, `TestWorkflow` and
  the rest), so every built-in tool now has its PascalCase id (a tool's kind is still read from
  its original snake_case id, `original_tool_id`). Permission rules take Claude Code's form: `Read(path)` also covers Grep and Glob, `Edit(path)`
  Write and MultiEdit; Claude Code's `Bash(...)` rules are still open. `Grep` searches
  text, Word, Excel, PowerPoint and PDF files with output modes, context and paging, and took in
  `SearchDocuments` and `SearchPdf` (a saved workflow using either gets Grep's result and may need
  saving again). `Glob` lists newest first and can list folders. `Read` reads every format and
  took in `ReadDocument`, `ReadSpreadsheet`, `ReadPresentation` and `ReadPdf`, whose arguments
  (`view`, `sheet`, `slide`, `start_page`, `end_page`) are Read's now. Edit, Write
  and MultiEdit change an existing file only after this conversation read it (a saved workflow's
  tool step excepted), and MultiEdit takes a list of edits. Edit and MultiEdit change the text
  inside a Word file's paragraphs in place, keeping its formatting. ListSlideOptions takes the place of
  the four lists of shape, icon, transition and animation names, and Agent takes
  `run_in_background` in place of BackgroundAgent, and TaskStop stops a sub-agent or a background
  script or command. CheckDocument checks a finished Word, Excel, PowerPoint or PDF file and
  reports findings by page, slide, cell or part, a workbook's formula errors and cell problems
  and a Word file's leftover tracked changes and comments included, and a click on a finding opens
  the file's preview at that place, and ReviewWork reports its findings in the same shape (#1291).
  SendUserFile names a task's finished files, and the reply ends with them as its result, any
  file type, in place of the cards it guessed from the files it touched (#1298). CompareDocuments
  reports what changed between two versions of a Word, Excel or PowerPoint file, by paragraph or
  table row, cell or slide, and the chat lists them, a slide or cell opening that file's preview
  there (#1302). PushNotification shows a desktop notification that opens the conversation, when
  a long task finished or needs the person (#1306). Monitor sends the matching lines a running
  background task prints as they come (#1308). EnterPlanMode lets the model turn plan mode on
  before a large task. WaitForMcpServers waits for connectors still connecting at startup,
  whose tools come in the next turn (#1311); TaskGet was skipped. The notices above the message
  box are led by the files sent as results, each marked "Result" (a file sent untouched too), and
  a Grep match in the chat opens its file at the slide, page, cell or Word paragraph. Dollar
  amounts in a reply stay text rather than becoming math.
  A stale PowerPoint or Excel edit is refused across conversations (#1356). Later: notices for
  background imports and exports.

- **Fewer confirmations in Auto mode and workflows** (#1106, design agreed 2026-11-27): the
  goal is as few asks as safety allows, with an opt-in to skip them all. Shipped: every card says
  which rule asked and the side panel counts them; in Auto mode a file or document edit in the
  workspace skips the reviewer, and a reviewer with no answer is tried again, then the
  conversation's model, before a person is asked; Auto mode's reviewer decides command lines, a
  card offers "allow similar in this chat", and "Allow bypass permissions mode" unlocks Bypass
  mode (decision 0062, `docs/log/2026-11-27-approval-ask-reasons.md`); a task's "Automatically
  approve" hands code and connectors to the same reviewer, weighed against the task, and "Never
  ask" is Bypass's equal behind the same setting (`docs/log/2026-11-28-workflow-approvals.md`).
  Use the [per-action trail and prompt counts](log/2026-12-15-approval-trail.md) to compare
  future changes to repeated Office approvals (#1106).
  Open: a prompt run can't yet park a call its reviewer gave no answer on (it is refused and
  recorded), and the six-task measurement has not been run again on scheduled tasks.
  Next (agreed 2026-12-02): a layered pre-execution gate after the design Collins shared, with
  our own office rules: a static layer, a rules-only first check with a 64-token answer, an intent
  check that needs the user to name the action and its target, a provenance check on data that
  leaves, and adversarial rules. Measured by `office-agent/evals/approvals/` (baseline: 5 false
  allows of 72, all on calls the reviewer never sees; 2 false blocks of 74). Step 1, the static
  layer (decision 0065), leaves 2 false allows (data in a URL) and 125 reviewer calls of 134;
  step 2, the two-stage review by office rules (decision 0066), takes false blocks to 1 and puts
  7 adversarial calls to the person; step 3, the provenance check on a web read's address
  (decision 0067), takes false allows to 0. Open: data encoded on its way out of an address,
  a sub-agent's own reads, and checking what a sub-agent is handed and what it reports back.

- **Public office benchmarks** (#1072): `office-agent/evals/external.py` runs OmegaUse-OfficeVal
  and SpreadsheetBench Verified (`docs/log/2026-11-25-external-benchmarks.md`). OfficeVal: 93
  tasks, mean 0.48 (PowerPoint 0.39 the lowest); seeing pictures (#1088) is the first fix. Next:
  SpreadsheetBench and our own tasks in batches on `deepseek-flash`, each approved first. Reuse
  the baseline for targeted reruns of dev tasks; freeze the implementation for the final run and
  report the held-out tasks apart (`office-agent/evals/README.md`, `external_splits.json`).
  SpreadsheetBench dev: 34 of the first 40 pass
  (`docs/log/2026-11-28-spreadsheetbench-dev-baseline.md`).
  The README shows the current scores from `docs/scores/scores.toml`; a new score goes there first
  (`docs/log/2026-12-03-readme-scores.md`). Open: DocOps beyond the 10-task trial.
  Open from the dev tasks:
  - WordEval effects: grade the effect, wrap, equation-accent and SmartArt-size reruns in Word
    (`docs/log/2026-12-05-word-effects.md`).
  - WordEval gallery designs: grade `InsertWordDesign` on the 45 gallery cases in an English
    Word (a Chinese Word passes 4: the references are English)
    (`docs/log/2026-12-05-word-gallery-designs.md`).
  - WordEval (Word on Windows): crops and rotation pass in Word; grade the footnote rerun
    (`docs/log/2026-12-05-word-note-anchor.md`).
  - Excel pie of pie: `EditSpreadsheet` draws one (086 had two separate pies)
    (`docs/log/2026-11-29-xlsx-pie-of-pie.md`).
  - Excel check boxes: `EditSpreadsheet` adds real ones linked to cells (082 had none)
    (`docs/log/2026-11-29-xlsx-checkboxes.md`).
  - PDF page labels: `EditPdf` renumbers them itself when pages go in, out or move, and names a
    contents page still listing the old numbers (017 offline 16 to 24 of 65); the running header
    on an inserted page still needs its own op (`docs/log/2026-12-06-pdf-auto-renumber.md`).
  - [Interrupted Slides panel saves](log/2026-12-15-slide-save-recovery.md) (#1359) recover on
    reopen. Template rebuild, undo and native editing remain separate checks.
  - PowerPoint changes outside Coscribe (#1359). Check the [package comparison](log/2026-12-14-pptx-package-check.md)
    from #1408 with a theme edit, resizing and chart data changes in Windows PowerPoint.
    Exercise recovery when a legacy build cannot be reproduced from its remaining sources.
  - Edits outside the ask in a deck: `ReadPresentation` now says to change only what was asked (060 0 to
    0.45, 069 0.11 to 0.36); 073 still moves shapes its picture leaves alone
    (`docs/log/2026-11-29-pptx-edit-scope.md`). Matching boxes now points at the format tool,
    fill and border included (069 0.26 to 0.55 and 0.36); 069 still misses the red band
    (`docs/log/2026-11-30-pptx-format-note.md`).
  - PPT editing loop token cost: `EditTableCell` echoes its write, `ReadPresentation` says the
    scope note only on the first read, `EditTableCells` updates many cells in one call and one
    save, and the skill says read once / batch / trust the echo
    (`docs/log/2026-12-07-pptx-edit-token-savings.md`, PPTX_DESIGN §39). The note now survives
    compaction and cleared results (`docs/log/2026-12-07-pptx-quality-round.md`). Open:
    `EditSlideText`/`EditShape` have no echo or batch form yet.
  - PowerPoint pictures (#1359). The [shared insert operation](log/2026-12-15-slide-picture-operation.md)
    checks the target before upload. For external replacements, retain original bytes for undo without overwriting a user's replacement. Cover
    interruption, cleanup of old snapshots and uploads that have yet to reach a slide.
  - PowerPoint performance (#1359). Compare real Office layout and end-to-end timing for template edits,
    style references and redraws after removing duplicate work (`docs/log/2026-12-11-pptx-render-reuse.md`).
  - PPT quality round (`docs/log/2026-12-07-pptx-quality-round.md`): 15 PPT dev tasks on main
    have a mean of 0.52; 069 went from 0.11 to 0.55 (red band) and 045 from 0.63 to 0.87 (`AddVideo` phone frame).
    Own tasks have an `unchanged` check (pptx 11, docx 03/07/11) for `--check-only` re-scoring.
    Open: 073 scales the whole slide to meet "图宽不超过8cm"; picture-to-slide still loses
    colours, whole-point font sizes, dashed frames and icon placement; 072 at 0.02.
  - A Word table shown in two pieces: `edit_docx_structure`'s `join_tables` joins them and
    `read_docx` names back-to-back tables; 011 went from 0 to 1.0 in one run
    (`docs/log/2026-11-30-docx-join-tables.md`).
  - Edits outside the ask in a Word document: `read_docx` says the same; 011 had removed section
    breaks and evened margins (`docs/log/2026-11-29-docx-edit-scope.md`).
  - Redrawing a picture as a slide: diamonds and triangles drawn as polygons are native shapes and
    "keep the proportions" fills the slide; 051, 052, 053 and 056 rose to 0.36 to 0.47, and the
    rest of the points are exact sizes, colours and icons, which a picture-measuring tool would
    give (`docs/log/2026-11-29-pptx-preset-polygons.md`).
    `MeasurePicture` now gives them, and a label written one `<text>` per line is one text box
    (056 rebuilt from saved pages: about 0.26 to 0.53); dashed frames are not measured yet
    (`docs/log/2026-11-29-pptx-measure-picture.md`).
  - Pie labels: `labels` on a pie or pie of pie names each slice and gives its percent, not a bare
    0.55 (`docs/log/2026-11-30-xlsx-pie-labels.md`). The Excel skill now says a chart's names
    come from the cells, not from names the request uses that the cells don't hold: 086 0.90
    and 0.71 (`docs/log/2026-12-01-docx-read-pictures.md`). Open: the combined slice of a pie of
    pie reads "Other", and the `chart` op cannot name it after the slice it explains.
  - A contents page added to a PDF (017, about 0.15 to 0.35): the agent draws it with reportlab in
    WenQuanYi, since reportlab cannot use the document's own Noto Sans CJK (CFF), and the grader
    wants the same font family; matching the document's font needs a PDF library we do not ship.
  - Boxes to tick with the ticked items listed beside them: the `checkboxes` op's `list` writes
    the list from the labels themselves; 082 0.5 to 0.8-0.88 (`docs/log/2026-12-01-xlsx-ticked-list.md`).
  - New figures for a row a sheet already has: `ReadSpreadsheet` says they go into that row, not a row a
    script inserts (091 0 to 0.91) (`docs/log/2026-11-30-xlsx-existing-rows.md`).
  - OfficeVal dev pass after this week's fixes: mean 0.42 over 33 tasks, from 0.21; 060 still
    edits text outside the ask (`docs/log/2026-11-29-xlsx-chart-columns.md`).
  - Videos on a slide: `AddVideo` embeds the file as given and chains playback; on dev task
    045 `frame="phone"` now draws the phone frames (0.63 to 0.87), and the task's byte check expects
    files 36 bytes longer than the dataset ships (`docs/log/2026-11-28-pptx-video.md`).
  - Eval runs can go through OpenCode Go (`--model opencode:deepseek-v4.1-flash`), which scored the
    same as direct DeepSeek on three dev tasks (`docs/log/2026-11-29-evals-opencode-go.md`).
  - A `UseTool` call whose arguments the provider left inside DeepSeek's DSML markup is read back
    before it runs (`docs/log/2026-11-30-dsml-tool-calls.md`); a call cut off mid-markup still fails.
    A call whose outer name arrives as `name_2` beside nested arguments is also recovered
    (`docs/log/2026-12-11-use-tool-nested-name.md`).
  - SpreadsheetBench, all 100 dev tasks: about 90 of 100 with the silent-stop note and the
    cells-are-checked brief (`docs/log/2026-11-28-spreadsheetbench-all-dev.md`).
  - "Make these boxes match that one": `CopyShapeFormat` copies size, outline, fill,
    border and text format. The agent found it in one of six runs of dev task 069; it reaches for a
    script instead (`docs/log/2026-11-28-pptx-match-format.md`).
  - Pictures redrawn as editable slides: the skill's redraw section lifted six dev tasks from
    0.33 to 0.58 on average. Fine geometry (exact cm positions, small icons) still loses points
    (`docs/log/2026-11-27-redraw-picture-slides.md`).
  - A chart of workbook data now lands in the workbook (098: 0 to 0.87 in two runs,
    `docs/log/2026-11-28-xlsx-chart-in-workbook.md`).
  - A file embedded in Word as an icon that opens it ships with `embed_docx_file` (059,
    `docs/log/2026-11-28-docx-embed-file.md`). The same in a slide or a sheet is still open.
- **Search through every provider that can** (`docs/log/2026-11-26-web-search-fail-fast.md`):
  DeepSeek's search API is the fallback when the free engines fail. Still open: Anthropic, OpenAI
  and Gemini, whose search runs only inside a model call, as a second kind in
  `runtime/models/web_search.json`; on hold until there are keys to test them with (Collins,
  2026-11-28). Free engines stay first for every provider (Collins, 2026-11-26).

- **Growth to 1M lines** (#1051, decision 0009): test selection, the gate on loosening a limit,
  the checks on what tests prove, the frontend features and the weekly numbers
  (`docs/log/2026-11-24-weekly-numbers.md`) shipped. Read the "Weekly numbers" issue on
  Mondays: a card far behind its code or a component near its budget is the next piece of work.

- **Remaining 0009 gaps** (#1051 follow-up, `docs/log/2026-11-24-mutation-and-cards.md`):
  mutation of each pull request's changed functions (report only) and the check that a card 20
  commits behind its code is updated shipped; the features' `index.ts` shipped in #1064. Still
  open: splitting `conversation/session.py` (held for now; the ratchet keeps it from growing) and
  a second model family's review on every PR (Codex reviews on an `@codex review` comment today,
  and its clean review passes `independent-review` on an invariant path:
  `docs/log/2026-12-08-codex-review-gate.md`).

- **User docs: a way in from the app** (`docs/log/2026-11-23-user-docs-site.md`): the website
  publishes English and Simplified Chinese. It has a shared overview and article layout
  (`docs/log/2026-12-03-docs-reading-layout.md`). Still to do: a Help entry in the app, with
  "Learn more" links next to settings. A UI change that renames a label the docs name changes
  the page in the same PR (`site/_docs/README.md`).
- **Some steps read as tool names in the conversation** (`docs/log/2026-11-24-promo-page-refresh.md`):
  the detailed view labels `browser_*` calls, `BuildPresentation`, `PreviewSlides`,
  `replace_docx_text`, `insert_docx_text`, `edit_docx_review`, `CopyFile` and `MoveFile` by
  their raw names (`frontend/src/lib/transcriptGrouping.ts` has no entry for them); the task
  page's words in `components/workflow/plainSteps.ts` could be reused. The homepage demo words them itself
  (`site/demo/demo.js`, `WORDS`) until then.
- **Seen in the real runs behind the promo demo** (`docs/log/2026-11-24-promo-page-refresh.md`,
  desktop app on Windows): clicking a .docx output card opened no panel, where a .pptx and a .md
  card did. Dollar amounts stay text since #1327; the .docx card is one card for every kind since
  #1405 and has not been rechecked on Windows.
- **Website layout polish** (`docs/log/2026-11-23-site-polish.md`, `docs/log/2026-11-24-promo-page-refresh.md`): the name and the paper-plane
  logo are done; the English pages get more polish with the maintainer first, then the other
  eight languages follow.
- **No CI job runs Windows on Python 3.13+** (`docs/log/2026-11-22-scratch-dir-acl.md`): every
  workflow pins 3.11, so a change in how newer Pythons behave on Windows (3.13's owner-only ACL
  from `tempfile.mkdtemp` broke every contained script) is found only on a person's machine. A
  Windows job on the newest Python, at least for `tests/test_isolation.py`, would catch it.
- **A run's code is in a folder every contained run can write** (decision 0056, review on #1009):
  `script.py`, the Python wrapper and its guard config sit under `script-scratch`, which every
  run holds with `RX,W,D`, so one conversation's script can read or swap another run's code just
  before it starts and gain that run's folders and network. Write them to a folder only the
  server writes, granted read-only, and keep only TEMP under `script-scratch`.
- **Node's temp folder in the container** (`docs/log/2026-11-20-scratch-temp-delete.md`): Windows
  gives a contained Node run the container's own `AC\Temp` as TEMP, which Node's permission flags
  don't allow, so `os.tmpdir()` writes fail there. Python's `tempfile` is pinned to the scratch
  folder; Node could be pointed there the same way.
- **Leftover working files at the end of a turn** (`docs/log/2026-11-19-deck-record-paths.md`): the
  instructions ask the model to keep check files in a temporary folder, but nothing checks it, and
  files in `qa/`, `tmp/`, `scratch/` or a dot folder are hidden from the made-files list while they
  stay in the workspace. A turn-end check could name what the turn wrote there and is still present.

- **Connector credentials the redactor does not recognise** (`docs/log/2026-11-18-connection-string-passwords.md`):
  a scheme-less DSN (`user:pass@tcp(host)/db`), a password in an argument after a flag that does
  not name it, and a password under 8 characters printed on its own.

- **A reply's time after a reload** (`docs/log/2026-11-18-rewind-on-user-messages.md`): user
  messages keep their send time, replies don't, so a replayed reply's footer shows Copy alone.
  Needs a time on the AI message that no provider is sent.

- **Composer draft across pages:** opening Artifacts discards unsent text when the composer
  unmounts; reproduce/check noted in `docs/log/2026-11-18-artifacts-return.md`.

- **Code module manual checks** (#844): native patch approvals, the first download and the idle
  service exit are scripted without API keys; real-model behavior is not verified
  (`docs/log/2026-11-18-code-patch-approval.md`, `docs/log/2026-11-18-windows-checks-4-5-scripted.md`).

- **Compaction history:** bounded checkpoint reads and reconnect pagination are covered.
  The reported apparent change to an investigation title is not reproduced; confirm against
  the affected conversation (`docs/log/2026-11-17-compact-history-paging.md`).

- **Browser Context/form checks** (#932, #934): full-app popover visibility and genuine
  single-execution form batches are covered; authenticated SAP verification remains with
  the maintainer (`docs/log/2026-11-17-page-batch-input.md`).

- **Desktop width in the AI's browser** (#1401): chats keep the panel's width; saved runs and
  sites switched by the person or `OpenPage` get 1280 px (`docs/log/2026-12-14-browser-layout-switch.md`).
  Open: while a page is wider than the panel the person sees only its left part. A display-only
  scale (`Emulation.setDeviceMetricsOverride` `scale`) shows all of it, but CDP input then takes
  screen coordinates and `capturePage` returns the unscaled frame, so every input and capture
  path would need converting. Verify on Windows with a real SAP WebGUI page.

- **Plan review** (#901): done (the model asks for review outside Plan mode; the person edits
  the task list in the Plan panel before accepting). Later: drag to reorder; `TaskUpdate`
  rewording or dropping a step, `TaskCreate` taking several steps
  at once, and a background task started with the plan item it belongs to (the task card now
  guesses it from timing, which goes wrong when several items run at once;
  `docs/log/2026-11-15-plan-review-edits.md`).
- **Task list and a note sent mid-plan:** a new list starts once every task of the old one is
  done (`docs/log/2026-11-18-fresh-task-list.md`), but a note the person sends while a plan is
  still open joins that list if the model makes tasks for it. Whether such a note should get
  its own list is open.
- **Task Details panel** (#1262): open from the toolbar when needed. Plans awaiting
  review still open the Plan panel.
- **Browser page lifecycle:** popup/source feedback, conversation-wide downloads and
  request cancellation have regression coverage. Native popup handles and focus/close behavior
  run in the Windows desktop smoke job; real-site verification remains outstanding
  (`docs/log/2026-11-16-browser-page-lifecycle.md`). Targeted concurrency, runtime workflow tab
  references, batch input and real draft progress are covered in #907; verify SAP exports and
  settings overlays on Windows (`docs/log/2026-11-16-browser-workflow-polish.md`).
  Browser abilities for conversations and saved workflows are planned in #915 (four parts);
  part 1, closing and reading several pages, is `docs/log/2026-11-16-browser-pages-batch.md`;
  part 2a, forms and page steps, `docs/log/2026-11-16-browser-forms.md`; part 2b, drag, file drop
  and the AI's clipboard, `docs/log/2026-11-16-browser-drag-clipboard.md`; part 3, tables to CSV
  across pages and pages to PDF, `docs/log/2026-11-16-browser-data-out.md`; part 4a, healing for the
  newer tools and the sign-in handover, `docs/log/2026-11-17-browser-sign-in-handover.md`; part
  4b, acting from a picture and watching a page, `docs/log/2026-11-17-browser-look-and-watch.md`.
  Open: which configured models take images (a text-only one refuses Screenshot's
  picture, as it does ViewPage's and ViewImage's).

- **Docs:** a Doc still writes plans the brief did not give (a proposal's migration phases;
  `docs/log/2026-10-29-doc-writing-rules.md`). Version history for documents is wanted, not in v1.
  The Word panel is frozen (decisions 0025, 0027): its remaining items are dropped.
- **Artifacts:** pins are kept in the browser, not on the server; a scheduled run's files are not
  listed yet.
- **Startup cost** (#478 closed, `docs/metrics/2026-10-20-startup-cost.md`): `pptx`, `PIL` and
  `lxml` stay on the startup path (66 to 85 ms and 13 MiB, measured 2026-11-15; not worth
  editing every deck engine module). Open: the Windows numbers, cold start and the installed app
  (`scripts/measure_startup.py`, `office-agent-desktop/scripts/measure-startup.mjs`).
- **Scripts and commands:** a PyPI mirror setting for networks that block PyPI (#560); a company
  proxy on a real Windows machine (Basic only; NTLM and Kerberos are not supported, #666);
  another drive's `Users` folder hidden from commands, checked on a Windows machine with a second
  drive (decision 0049).
- **The `tools` interface** (#677): done; B was closed with a reason (#692): the `tools` card and
  `slice.py` list only the 54 names `tools` owns. Moving callers to the sub-components is not
  planned: it would first need `deep_imports` to count a declared sub-component as an entry, and
  the fresh-session samples found no wrong turn without it.
- **Structure leftovers** (closing report `docs/metrics/2026-10-19-structure-period-close.md`): the
  office formats' layers contract still ignores 3 imports (the pptx engine); golden files next for
  pptx templates and SmartArt edits, audio and CJK text, then `pdf` and `RecalculateSpreadsheet`; the layout
  of the Word open tasks 09 and 10.
- **Slides panel** ([edit fidelity](log/2026-12-11-slide-edit-fidelity.md))
  After [template delete and undo and mixed full-HD pages](log/2026-12-15-slide-engine-reproductions.md),
  #1359 covers remaining template and canvas edits, retention of versioned assets and
  recovery after a process interruption. After the [selection checks](log/2026-12-14-slides-selection.md)
  in #1403, test draft recovery across a conflict and verify these paths in Windows PowerPoint.
- **PowerPoint, only when a real case asks:** checking names (people, companies) against the
  sources, not only numbers; lifting a slide back to SVG; a group's own rotate and scale.
- **Python lock** (`docs/log/2026-11-09-python-lock.md`): check the first weekly Dependabot
  `uv` pull request also moves indirect dependencies in `uv.lock`; `lockfile-only` was reported to
  move only direct ones (dependabot-core#14073). If it does not, a scheduled `uv lock --upgrade`
  job takes over that part.
- **minimatch override** (`docs/log/2026-11-22-minimatch-override.md`): the desktop
  `package.json` forces minimatch 11 under electron-builder; drop the override once
  electron-builder requires 11.0.1 or later itself.
- **tar override** (`docs/log/2026-12-02-tar-override.md`): the desktop `package.json` forces
  tar 8 under electron-builder and node-gyp, and turns `npmRebuild` off because node-gyp's
  streaming extract does not work on tar 8; undo both once both require tar 8.0.2 or later.
- **Scheduled runs:** a run whose turn is cancelled from outside (seen only through a test's time
  limit) is recorded as `completed`, because the turn swallows the cancellation
  (`docs/log/2026-11-15-windows-night-1110.md`). Whether a server shutdown does the same is not
  checked.
- **Design systems:** whether the model acts on the "no slide places the logo" warning is not
  measured: in the run of 2026-11-05 it placed the logo every time
  (`docs/log/2026-11-05-logo-and-assets-measured.md`).
- **Design canvas, the rest of the toolbar** (`docs/assessments/2026-10-29-design-and-dashboard.md`
  section 6.2; `docs/log/2026-11-16-design-present.md`): text, frame, pen and shapes on the
  canvas, and pages, need canvas elements beyond boards and notes in `.design.json`; an issue
  first, since the format changes.

- **Providers: protocols and models** (decision 0055): a provider names its protocol
  (chat completions, Responses, Anthropic Messages) and has the models the person turns on from
  its `/models`; capabilities from a bundled models.dev copy, refreshed by a scheduled CI job.
  The catalog and its update job shipped (`docs/log/2026-11-21-model-catalog.md`), then the
  provider page's Models section and the grouped model picker
  (`docs/log/2026-11-21-provider-models.md`), then each model's own effort levels from the
  catalog (`docs/log/2026-11-21-model-effort-levels.md`). Responses, versioned Azure OpenAI,
  manual model entry and model tests are implemented (`docs/log/2026-11-27-custom-provider-protocols.md`).
  Open items include custom Anthropic Messages and pasting a vendor's Codex or Claude Code setup.
  Custom providers send extra request headers, OpenCode Go its session header by itself
  (`docs/log/2026-12-16-provider-extra-headers.md`); open: an OpenCode Go catalog entry once its
  base URL and models are checked live.

- **Audit of 2026-11-10** (`docs/log/2026-11-10-audit-small-fixes.md` fixed five defects). Open:
  steps and time per task in the agentic evaluation. The app now opens with no provider and the
  first one is added in Settings > Providers, after a walk through the app and with a Getting
  started checklist (`docs/log/2026-12-01-first-run-in-app.md`,
  `docs/log/2026-12-03-first-run-tour.md`); open: sample files for a first Word or Excel task.

- **Settings, after the simpler page** (`docs/log/2026-11-10-settings-simple.md`,
  `docs/log/2026-11-11-capability-switches-no-step-cap.md`). Open: the port for task events moves
  itself when 8790 is taken, and the listener's message stops naming a Settings row; a diagnostic
  log to export in place of Log level; Settings › Packages' Add field, once installing from the
  chat (decision 0057) has been used for a while; the models for code and for side jobs picked without a row; a proxy change that
  applies without a restart; with Artifacts off, "Make something new" still offers a Doc, a
  design and a dashboard, and a refused write still reads "Wrote" in the conversation.

## For the maintainer (settings and decisions)

- The [merge candidate check](log/2026-12-15-merge-candidate.md) is advisory (#1395).
  Collins decides whether to require a fresh base or introduce a queue.
- Review the advisory PR checks after at least two weeks of live evidence (#1378,
  [decision 0075](decisions/0075-advisory-checks-for-shared-work.md)). Promote rules individually.

- Required checks for #1051: `PR text / loosened`, `PR text / independent-review` and
  `PR tests / fails-before`. Create the `loosening-approved` label; only the maintainer adds it
  (`docs/log/2026-11-23-loosening-gate.md`, `docs/log/2026-11-23-pr-test-gates.md`).

- Slash commands (#1003, `docs/log/2026-11-20-slash-menu.md`, `docs/log/2026-11-21-doctor-checks.md`):
  `/doctor` shipped in the web UI; the CLI has none. `/changes` is not needed for now
  (the Outputs panel and the notices above the message box show what a conversation made); it
  would need deletes, renames and before/after content recorded first. `/fork` shipped
  (`docs/log/2026-11-21-fork.md`); `/export`, `/recap`, `/tasks` and `/template` are not planned
  (decided 2026-11-21: the conversation menu exports, a skill can recap or template). Side chat
  shipped (`docs/log/2026-11-21-side-chat.md`).

- Read the CodeQL alerts and the first `audit.yml` run. #1449 and #1490 propose a disposition per
  alert, each pending Collins's comparison with the named test and a rescan.
- Confirm that foreground L3 delegation is complete, and whether adding steps when nothing failed
  is scoped separately (#1446).
- Moving `script-env` and `node-env` off the system drive (a "Change location…" in Settings,
  suggested on #1002) is not wanted (decided 2026-11-21); they stay under the state directory.
- A workflow run's pages stay open when it ends, so the person can check them (decided
  2026-11-16); a workflow that should clean up closes them in a step. A per-workflow "close pages
  when the run ends" setting is offered, not started (`docs/log/2026-11-16-browser-self-close-crash.md`).

## Needs the maintainer's testing (could not be verified here)

- Deleting a chat with "Also move the files ... to the Recycle Bin" on Windows: the files land in
  the Recycle Bin, and a file that existed before the chat and was rewritten by a script is not
  offered (it rests on Windows' creation time, #1247).

- DOCX preview with Microsoft Word on Windows, including a document open in Word and a
  mixed-orientation file compared with Word's print layout (#1070).

- Settings > Providers in the desktop app, and a key for one of the 12 new presets added end to
  end (no account for them here).

- OpenCode Go with a real key, in a chat and in the Code module: no 400 `MissingSessionID`, and
  Codex's Responses requests accepted (`docs/log/2026-12-16-provider-extra-headers.md`).

- The notices for made files on Windows: Open and Show in folder starting Excel and Explorer,
  and Copy putting a picture on the clipboard in the desktop app.

- Sign-in of the 13 connectors added for the skill plugins (only the
  registration was tested), and of the 19 added before them.
- The guided setup for HubSpot and Google (Gmail, Calendar, Drive): follows the
  vendors' guides, tested only against a local OAuth server. Google's Workspace
  MCP servers are a Developer Preview; whether HubSpot accepts a `localhost`
  redirect is not documented.
- Secrets against a real Windows Credential Manager (scripted in `windows-more-checks.yml`;
  the Settings > Secrets screen stays by hand), and a real remote connector with a header from
  Settings > Secrets. The 20 checks for a person, with what is scripted: `docs/manual-checks.md`.
- The attachment cards and the new question-card colours in the desktop app; the
  thin scrollbar on pages in the built-in browser.
- The code module on real Windows.
- On the maintainer's Windows machine (`docs/log/2026-11-22-windows-real-machine-check.md`): the
  native folder picker, tray notifications, and the command sandbox setup that asks an
  administrator.

## Open problems, not reproduced or not solved

- Stop sometimes taking a while to end a turn on the maintainer's machine (#715): every stop
  path tried with fake models ends within 0.05 s (`docs/log/2026-11-15-stop-answers-the-page.md`);
  the exported conversation the issue waits for would show where the turn was.
- Notion showed no tools for the maintainer; cause not found.
- The built-in browser panel opened during a connector's first connection
  (sign-in pages should open in the system browser); not reproduced.
- Verify on Windows that browser automation continues in its original conversation without
  reopening the Browser panel in the conversation the user switches to (#1068).
- A Hugging Face connector call once hung a turn; a 120 s limit and an automatic
  reconnect were added, the cause is unknown.
- Validate direct connector exports with a signed-in Canva account and check deployments that
  require an HTTP proxy. Chat delivery currently accepts public HTTPS file links and downloads
  directly. MCP resources without direct links and fixed workflow steps need their own delivery
  checks (#1058).
- Slack is not offered: its MCP is said to be limited to Marketplace or internal
  apps (third-party source, not checked against Slack's docs).
- A sent message does not keep its attached files as cards; the file picker takes
  one file at a time.
- **LibreOffice installation status.** If installation finishes during a status read, Settings
  can stop polling with both `working` and `found` false. Test that interleaving on the settings
  route. [A removal test passed only on rerun](https://github.com/OICWS/Coscribe/actions/runs/49062814885/job/150918152935).
- Two Windows CI failures seen once on PRs that did not touch them: the LibreOffice install's
  rename of its unpack folder (WinError 5, #1467) and an Edge timeout in
  `test_edge_draws_a_page_and_reports_its_overlapping_text` (#1487).
- `slash-menu.spec.ts` "/clear archives the conversation" failed twice on the maintainer's
  Windows machine: after Enter the page stayed on the old conversation
  (`docs/log/2026-11-22-windows-real-machine-check.md`).

## Later (wanted, not scheduled)

- Projects, where a sub-agent runs as a thread of its own. Today a `SubAgentTask` carries its
  parent's `thread_id`, its transcript lives only in memory (a restart loses it), and TaskStop and
  CheckAgent find a run among the parent conversation's own (`tools/bookkeeping/subagent_tasks.py`).
  A thread per sub-agent needs the record to name the child's thread, the transcript kept with that
  thread, and TaskStop and CheckAgent to find a run by the thread that started it; the tools'
  arguments stay as they are.

- A tool that saves the browser page the model looks at as a picture file, so a screenshot it
  takes shows in the conversation and as a picture notice above the message box
  (`docs/log/2026-11-11-notice-kinds.md`). Today pictures there are only files it wrote.

- A workspace's uploads: saved in `.coscribe/uploads/<kind>/`, pictures from the message box
  included (`docs/log/2026-11-18-uploads-in-workspace.md`, `-pictures.md`); next a one-line
  description of each upload from the side model in `uploads/index.jsonl` (decision 0044, phase B of #926; the notes and skills
  shipped: `docs/log/2026-11-09-workspace-notes.md`). Later still: `workflows/` and
  `agents/` read from there, and notes coscribe writes by itself from a person's corrections.

- A scheduled task changed by describing the change in words, from the task page's Overview tab
  (#843): today a person edits steps in the Steps tab or asks in a conversation. Needs a
  route that drafts a revision of a saved task from a request, as a failed run's investigation does.

- The rest of `office-agent/README.md` (browser, MCP, hooks, Web UI, desktop) rewritten as the
  Files and Scripts sections were: what exists and where to read more, no copied parameters.

- A reasoning-effort choice for the user (#202): done (the scale and its mapping per model, the
  pill and slider, the evaluation on the same scale). Left: a look in the dark theme.
- The context panel: show the deferred system and MCP tools as their own rows (not counted in
  the window), and find why system tools read 38.2k at the start of a conversation while the
  bound tools measure about 5.4k tokens (`pytest -s tests/test_tool_schema_snapshot.py` prints the totals).

- Require every review thread to be resolved before a pull request can merge (a ruleset
  setting): not needed at today's size; the maintainer decided on 2026-10-11 to wait.

- A callback helper so a script can use a secret (needs its own local
  authentication).
- A terminal UI.
- Appearance uses installed Simplified Chinese fonts with Figtree when selected
  or when the browser's primary language uses Simplified Chinese.
- Settings in Claude's grouping (2026-10-22): the code module under Capabilities (#537), and a
  Sessions category. Sessions has Prompt suggestions, background agents and archiving inactive conversations. The
  bypass-permissions gate is built: Settings › General's "Allow bypass permissions mode" unlocks
  Bypass mode (decision 0062). Desktop only, built: flash on
  attention and keep the computer awake while a turn runs (only the open conversation counts). Capabilities items that are not
  built: AI-powered artifacts and a domain allowlist for the web tools.
- Chat visuals (#1235): workbook bar, line, stacked and pie charts in chat with their source,
  a data table, image export and buttons to add them to a workbook, deck or Word document; office
  cards (metrics, comparisons, check findings, steps, diagrams). Open: a finding that opens its
  file at the named cell, a refresh when the workbook changed, and a stable chart spec the
  standalone plugins can draw as SVG.
