# Plan: what is open now

Short on purpose: the live backlog and decisions, not a release log. Shipped work is in
[docs/log/](log/) and the older [roadmap index](../office-agent/ROADMAP.md); design is in
[decisions](decisions/) and [ARCHITECTURE](../ARCHITECTURE.md). Keep this file under 150 lines.
Last reviewed: 2026-12-27.

## Direction and assigned work

Coscribe's value is reliable, verifiable Office work, with the strongest proven capabilities also
available as standalone plugins sharing the app's engines (maintainer, 2026-11-25; decision 0069).
The [Plan issue #1341](https://github.com/OICWS/Coscribe/issues/1341) owns the accepted queue,
order, owners, budgets and stop rules; [workflow.md](workflow.md) owns how work is done.
- Current batch 48: W1–W4 merged; W5 is pinned to #2014's merge `5cc3b92d` (main CI passed).
  The W5 comparison and batch acceptance remain. #2006 is offline preparation only until W5
  is reported; no production system prompt or fixed-tool-list change before then.
- The extended dots block in #1341 owns A1–R, including grant safety, Office/browser efficiency,
  slide editing, interrupted runs, provider fixtures, search, paging and CI (R trial #2023).
  The W5 pin is fixed; keep other dependency/hold gates. E1/session.py, F1 and Q wait for #1926.
- #1693/#1745 are O1/O2; #1764/#1765 resumed as O3/O4. #1926/#1927, Bug 398 and #1986 are Duet's queue.
  The [bug register #2065](https://github.com/OICWS/Coscribe/issues/2065) tracks individual defects.
- Recurring maintenance: #2064. Current roles and temporary rules: #2063. Research: #1533, #2006 (context engineering),
  #1912 (search) and #1992 (provider contracts). Each implementation needs its assigned scope.
- MCP 0.2.0 is published ([release](log/2026-12-21-mcp-020-published.md), #1275); 0.2.1 waits for
  Collins. GitHub's MCP directory listing and per-user authorization for writable HTTP still need work.
- Plugin direction (#1261): Dashboard's [live check passed](https://github.com/OICWS/Coscribe/issues/1261#issuecomment-7775749469)
  and PPTX Editing [phase 1 shipped](log/2026-12-17-pptx-editing-plugin.md); its live fidelity/advantage
  comparison against Anthropic's PPTX skill gates phase 2. P covers verified Word and Excel edits in shared engines and local plugins. Design and Doc need the app.

## Remaining engineering and verification

- #1378: path discovery and test selection against real changes; do not drop suites on inference
  from a component guide alone. Review advisory PR checks individually after live evidence (0075).
- #1381 [document lifecycle](document-lifecycle.md): current writer inventory is in the issue,
  not a new parallel save path. Windows large-Office reopen remains; cover version/manifest groups,
  drafts across delegates and future writable MCP. Row M stopped: no automatic-name overwrite reproduced;
  an independent copy of selected files with sources/origins is still wanted (#1188/#1264).
- #1488 orchestration after #1384: Python host, [runtime validation](office-runtime-validation.md)
  before delegated mutations; retain receipts, shared claims, called tasks/lanes (#1106/#843), and
  cover deletion. Standalone engines stay independent; Rust only on measured component evidence (0079).
- #843: foreground L3 delegation is done (#1446); deciding permission for a successful run to add
  steps is still open (0042 covers recovery). Later: describe revisions of saved tasks in words.
- #1106/#1891: reduce repeated approvals without loosening checks; reviewer-no-answer parking,
  rerun scheduled-task measurements, encoded outbound data, sub-agent reads and what is handed/reported.
  Use [audit trail](log/2026-12-15-approval-trail.md); Accept Edits DeleteFile and script/command
  deletes in Auto still deserve maintainer attention ([delete note](log/2026-12-12-auto-mode-asks-before-deleting.md)).
- #1196: live positive Code-delegate control and short Office checks; verify delegation with correct
  write tools (#1268), real-model patch approvals/download/idle exit. Keep failures distinct from completion.
- #1359/#1382: Windows PowerPoint template/rebuild/undo and picture replacement, draft-conflict
  recovery, external size/theme/chart changes, old sources, mixed full-HD pages and timings. Keep
  exact geometry, native objects and unaffected edits; retain the existing refusal of unsafe external edits.
  Recheck original-picture bytes for undo, interrupted uploads and old snapshot cleanup without data loss.
  C2/C3 in #1341 own picture reuse and independent slide drafts (#1987/#1988 cover earlier fixes).
- #1197/#1207: built-in IDs are now PascalCase; decide plugin MCP names and Claude Code-style
  Bash permission syntax. Later: notices for background import/export. Existing title registry and old IDs stay.
- #1036: build Discover's curated catalogs from marketplace manifests, add plugins whole and
  follow github/git-subdir entries ([source log](log/2026-11-23-plugin-sources.md)).
- #1912 owns free-first search health and paid fallback; Anthropic/OpenAI/Gemini search/fetch routes remain
  gated on actual access. #1992 owns compatibility testing; custom Anthropic Messages, importing
  vendor CLI setups, cut-off DSML calls and OpenCode Go live requests/Responses remain (catalog entry exists).
- #819/#867: repeat agentic measures on a model that leaves room to improve; nightly replay of
  Office-writing tasks 06/07/09 remains in [script tapes](log/2026-11-16-eval-script-tapes.md).
- #1051/#1340: keep frame and layer limits; scheduled-page/workflow helpers are the next move
  candidates when room nears 1,000 lines. Keep moved baseline keys equal/smaller (no raising limits).
  Read weekly numbers, stale cards and path budgets; further session.py splitting when agreed.
  Activity log rotation and shared reason wording remain ([Activity log](log/2026-12-15-settings-activity.md)).
- Windows nightly failures belong to I/J in #1341 (#1537); old LibreOffice rename/Edge timeout,
  status-poll interleaving and package-install interruption are not proof of current failures.
- Remaining older structure checks: PPTX engine's import exceptions, golden template/SmartArt,
  audio/CJK, PDF/recalculation and Word layout cases ([assessment](metrics/2026-10-19-structure-period-close.md)).
- Python lock: verify indirect dependencies on the weekly Dependabot run; reviews of minimatch/tar
  overrides and Node's Windows scratch TEMP still need checks ([node temp](log/2026-11-20-scratch-temp-delete.md)).
  PyPI mirror setting and real Windows company proxy (Basic; NTLM/Kerberos not supported in #666) checks remain.
- Short connector passwords outside their DSN are ambiguous ([redaction](log/2026-12-17-connector-dsn.md)).
  Consider a turn-end reminder for leftover workspace working files; name/scan alone never proves deletion scope.
- #1986: card titles/blocks/timing shipped; remaining history refusal and assistant-only note handling
  stays in that issue, Windows/real connectors/screen reader still need checks.
- #1705/#1745: language coverage and guard. Default Figtree with CJK fallback/System choice shipped
  ([log](log/2026-12-25-interface-fonts.md)); native Windows scaling/fallback is not claimed.
- Context window's bound/deferred counts and estimates shipped ([log](log/2026-12-23-context-window.md));
  remaining: reconcile estimates against provider reports, especially the old bound-tool/system discrepancy.

## Evaluation: existing follow-ups, not a new campaign

Use #1341 and the approved eval split/limits (office-agent/evals/README.md); do not rerun historical
scores or held-out tasks to maintain this page. W5 is the next assigned comparison, results internal
unless Collins decides otherwise. Other benchmark reruns stay under their existing approval gates.
- Historical dev cases to recheck only when assigned: Word effects, template gallery and footnote
  grading in Word ([effects](log/2026-12-05-word-effects.md), [gallery](log/2026-12-05-word-gallery-designs.md),
  [note anchor](log/2026-12-05-word-note-anchor.md)); table joins and unexpected section/margin edits.
- PPT picture redraw/geometry (exact centimetres, small icons, dashed frames, colours/font sizes);
  edit scope/format matching (060/069/073), picture-to-slide 072; names as well as numbers, SVG
  lifting and group rotation/scale. See [quality round](log/2026-12-07-pptx-quality-round.md),
  [picture measure](log/2026-11-29-pptx-measure-picture.md), [format note](log/2026-11-30-pptx-format-note.md).
- PDF contents font matching, XLSX checkboxes/ticked lists and existing-row writes, and embedding
  a file in a slide/sheet (Word embeds already); keep historical dev findings in their original logs.
- DocOps/external and own task coverage, live Office/render timings, native opening and unchanged
  regions; compare completed results only, report implementation and benchmark sample separately.
- Design systems: whether the model reacts to a missing-logo warning remains unmeasured ([log](log/2026-11-05-logo-and-assets-measured.md)).

## Smaller UI and product follow-ups (not new assignments)

- Input-method composition in slide comments, group name/box and Slides/Design properties.
  Remaining inline Loading states: earlier chats, folder tree, Activity, skill/plugin and workbook preview.
- Artifacts: multi-select cleanup, filter by producing chat; protect files read by another chat, revisit
  deleted-chat/scheduled ownership, list scheduled-run artifacts, server-side pins; retain drafts on unmount.
- Plan/task UI: drag reorder, reword/drop, batch task creation, explicit task-to-background job ownership;
  decide whether a mid-plan note should get its own list.
- Browser: display full oversized page without coordinate/capture mismatch, real-site popup/download
  behavior, text-only model picture handling, user-controlled per-workflow tab cleanup (not default).
- Doc: prompt shouldn't invent migration phases; browse/restore version history. Design canvas toolbar
  (text/frame/pen/shapes/pages) needs a format decision before an issue/implementation.
- User docs Help entry and settings Learn more links; English site polish before other languages;
  office-agent README's browser/MCP/hooks/web/desktop sections should link sources, not copy schemas.
- Settings ideas: port collision handling/listener wording, diagnostic export, Packages Add after chat install,
  code/side model picker without row; proxy hot-change and Artifacts-off home options need checks.
  First-run Word/Excel samples; test plan steps/time in agentic evaluation; AI-powered artifacts switch.
- Slash/CLI: /doctor CLI is not there; /changes remains deferred until deletion/rename/before-after
  are recorded. No new slash commands from this list; prior no-plan decisions remain in #1003.
- Projects with persistent child threads (not memory-only subagents); uploads indexed with description,
  workspace workflows/agents and notes from corrections (0044). PR #1926/#1927 handle current memory/rules.
- Browser picture to a saved artifact; script callback for a secret needs local authentication; terminal UI.
- Chat visuals: findings open exact cell, workbook change refresh, shared chart spec for SVG plugins (#1235).

## Manual acceptance and unresolved reports

Native Windows/Office acceptance: [#2024](https://github.com/OICWS/Coscribe/issues/2024); dedicated Windows thread only with explicit authorization.

- Windows: Activity download/original log; Excel open during grid preview; Word mixed orientation
  and open-in-Word preview; unified Files previews during Office writes/Doc drafts. Scheduled This run
  files, Simple robot scaling, mid-turn message copy after reload, slide card transition/top text
  and unchanged generated-slide typing; verify draft/undo/repair via Windows PowerPoint (#1359/#1382).
- Windows fresh/upgraded/damaged data (#1193/#1195); native file cards, Explorer/Open and clipboard,
  file picker, tray notices, command sandbox/admin and second-drive isolation; real Code module;
  recheck the unified DOCX output card actually opens its panel (#1405).
  credentials/keychain and real remote secret header; see [manual checks](manual-checks.md).
- Live providers: one preset's full connection; OpenCode Go chat/Code session header and Responses.
  Sign-ins for new MCP connectors, guided HubSpot/Google redirects, Canva direct export/proxy and
  resources without direct links/fixed workflow delivery. Notion showed no tools; first sign-in wrongly opened
  built-in browser once; a Hugging Face call once hung. Causes not established.
- Browser Windows: authenticated SAP layout/form batches/exports and settings overlays, automation
  after switching conversation (recheck closed #1068), attachment/question colours and scrollbar.
  Apparent investigation-title change after compaction remains unreproduced.
- Prior Windows reports to recheck only with evidence: Stop latency (#715 closed), slash-menu /clear,
  Recycle Bin creation-time filter (#1247), LibreOffice status/remove interleaving. Attachment cards
  shipped ([log](log/2026-10-23-sent-attachment-cards.md)); multi-file picker remains. Verify Slack eligibility.
- Maintainer decisions/checks: full-checks freshness/queue (#1341, 0092); review CodeQL/audit findings
  against tests/rescan; startup and installed-app cost/Windows numbers. No moving script/node
  env off the state directory (previous decision #1002); no unapproved limit or permission changes.
