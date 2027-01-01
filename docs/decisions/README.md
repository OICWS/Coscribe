# Decision records

One short file per decision that a future session would otherwise reopen or
"fix" because it looks wrong. At most 40 lines: Context, Decision,
Consequences, Status. Name: `NNNN-slug.md`. A record is added in the PR that
makes the decision (or, for the first ones, writes down a decision that was
already made). A decision that changes gets a new record that supersedes the
old one; the old one stays, marked "Superseded by" in its status and in its row below. A record that makes
earlier wording false lists it on a last line, `Retired wording: "...", "..."`; the living
documents may not say it again (`tests/test_doc_freshness.py`).

| # | Decision |
|---|---|
| [0001](0001-fixed-cached-tool-list.md) | The agent's tool list is fixed; tools are deferred |
| [0002](0002-approvals-not-a-sandbox.md) | Approvals and risk tiers, not an OS sandbox (sandbox part superseded by 0021) |
| [0003](0003-secrets-promise.md) | Secrets: the model cannot see a value; nothing more is promised (narrowed by 0064) |
| [0004](0004-connectors-sign-in-once-in-the-browser.md) | Connectors sign in once, in the user's own browser |
| [0005](0005-code-is-a-second-runtime.md) | Code is a second runtime, never inside a fixed workflow (agent part superseded by 0028) |
| [0006](0006-changes-reach-main-through-pull-requests.md) | Changes reach `main` only through pull requests (who merges narrowed by 0070; auto-merge changed by 0085) |
| [0007](0007-working-with-more-than-one-human.md) | Working with more than one human and their AI sessions (auto-merge changed by 0085) |
| [0008](0008-conversations-can-message-each-other.md) | Conversations can message each other (opt-in replaced by 0023) |
| [0009](0009-a-structure-period-then-growth-for-ai-sessions.md) | A structure period, so AI sessions can keep up with growth to 1M lines (narrowed by 0059) |
| [0010](0010-office-files-are-compiled-from-whole-page-sources.md) | Office files are compiled from whole-page sources; open-source code is reused as owned copies |
| [0011](0011-workbooks-are-written-as-engine-neutral-blocks.md) | Workbooks are written as engine-neutral blocks; Excel engines come in stages (stage-1 engine superseded by 0012; narrowed by 0091) |
| [0012](0012-the-product-does-not-depend-on-libreoffice.md) | The product does not depend on LibreOffice (what it forbids superseded by 0026) |
| [0013](0013-word-documents-gain-a-document-style-not-a-script-route.md) | Word documents gain a document style, not a script route |
| [0014](0014-office-files-are-shown-in-the-app-as-panels.md) | Office files are shown in the app as panels; changes to them go through the backend (narrowed by 0025 and 0027) |
| [0015](0015-what-coscribe-makes-is-an-artifact.md) | What coscribe makes is an artifact; Slides are positioned HTML sections (partly superseded by 0016) |
| [0016](0016-new-slides-are-svg-pages-edited-slides-become-sections.md) | New slides are written as SVG pages and ordinary section edits convert them (narrowed by 0082) |
| [0017](0017-a-deck-has-a-design-system-its-slides-name-styles-from.md) | A deck has a design system; its slides name text styles from it |
| [0018](0018-sections-may-hold-containers-that-lay-out-their-children.md) | Sections may hold containers that lay out their children |
| [0019](0019-a-docs-artifact-is-the-docx-itself-edited-by-styles.md) | A Docs artifact is the .docx itself, edited in the app block by block, by styles not fonts (narrowed by 0025 and 0027) |
| [0020](0020-design-systems-are-a-library-the-user-keeps.md) | Design systems are a library the user keeps; a deck gets a copy |
| [0021](0021-scripts-run-in-an-appcontainer-held-to-the-folder-settings.md) | Scripts run in an AppContainer held to the folder settings (commands changed by 0022; scratch folder narrowed by 0056) |
| [0022](0022-commands-run-in-codexs-windows-sandbox.md) | Commands run in Codex's Windows sandbox (narrowed by 0049 and 0062) |
| [0023](0023-every-conversation-can-read-the-others-unless-archived.md) | Every conversation can list, read and message the others unless they are archived |
| [0024](0024-word-documents-are-written-from-a-spec-compiled-onto-a-theme-and-checked.md) | Word documents are written from a spec, compiled onto a theme and checked (not adopted) |
| [0025](0025-the-doc-artifact-is-a-markdown-document-and-the-word-panel-is-frozen.md) | The Doc artifact is a markdown document, and the Word panel is frozen |
| [0026](0026-libreoffice-is-an-optional-engine-found-or-installed-on-request.md) | LibreOffice is an optional engine, found or installed on request |
| [0027](0027-an-artifact-is-what-coscribe-made-from-a-source-it-owns.md) | An artifact is what coscribe made from a source it owns |
| [0028](0028-a-workflow-step-chooses-its-autonomy.md) | A workflow step chooses its autonomy; the graph stays fixed (accepted; narrowed by 0042, 0051, 0103) |
| [0029](0029-a-test-run-stops-before-a-step-that-cant-be-taken-back.md) | A test run stops before a step that can't be taken back (accepted) |
| [0030](0030-a-task-has-one-autonomy-setting-and-every-run-a-report.md) | A task has one autonomy setting, and every run a report (accepted; narrowed by 0032) |
| [0031](0031-a-workflow-asks-for-typed-inputs-and-goes-one-of-several-ways.md) | A workflow asks for typed inputs and goes one of several ways (accepted) |
| [0032](0032-a-step-says-what-happens-when-it-fails.md) | A step says what happens when it fails (accepted; narrowed by 0042) |
| [0033](0033-a-run-can-pause-for-a-person-or-a-time.md) | A run can pause for a person or a time (accepted) |
| [0034](0034-a-task-remembers-between-runs-and-starts-on-a-new-file.md) | A task remembers between runs, and starts on a schedule of minutes or a new file (accepted; narrowed by 0039, 0040) |
| [0035](0035-a-task-runs-another-and-keeps-its-versions.md) | A task runs another task as a step, and keeps every version it was saved as (accepted, narrowed by 0036 and [0074](0074-recovering-an-approved-pdf-insertion.md) for one approved PDF insertion, and by [0077](0077-office-job-recovery.md) for paused approvals in the new design) |
| [0036](0036-a-step-runs-several-lanes-at-the-same-time.md) | A step runs several lanes of steps at the same time (accepted; narrowed by 0047) |
| [0037](0037-the-simple-view-says-what-a-task-does-in-words.md) | The simple view says what a task does in words (accepted; narrowed by 0054) |
| [0038](0038-a-run-page-says-how-it-went-before-its-steps.md) | A run page says how it went and what it got, before its steps (accepted) |
| [0039](0039-a-task-starts-on-something-new-in-a-connector.md) | A task starts on something new in a connector (accepted) |
| [0040](0040-a-task-starts-on-an-event-another-program-sends.md) | A task starts on an event another program on the machine sends (accepted) |
| [0042](0042-a-run-may-add-steps-when-a-step-fails.md) | A run may add steps when a step fails, at proactive or above (accepted) |
| [0043](0043-a-run-asks-before-its-models-use-more.md) | A run asks before its models use more tokens, with no setting (accepted) |
| [0044](0044-a-workspace-keeps-its-own-coscribe-folder.md) | A workspace keeps its own `.coscribe/` folder: notes, skills and uploads (accepted, extended by 0099) |
| [0045](0045-how-each-turn-went-is-kept-on-the-machine-without-its-words.md) | How each turn went is kept on the machine, without its words (accepted) |
| [0046](0046-a-conversation-offers-a-connector-the-person-connects.md) | A conversation offers a connector, and the person connects it (accepted) |
| [0047](0047-browser-operations-follow-their-target-tab.md) | Browser operations follow their target tab |
| [0048](0048-a-workspace-is-a-folder-the-person-picks.md) | A workspace is a folder the person picks; other folders are allowed when needed (accepted; sites narrowed by 0050, Allowed folders by 0053) |
| [0049](0049-a-sandboxed-command-cant-read-other-drives-users-folders.md) | A sandboxed command can't read the Users folder of another drive (accepted) |
| [0050](0050-a-workspace-lists-its-sites-each-with-a-browser-level.md) | A workspace lists its sites, each with a browser level |
| [0051](0051-a-workflow-steps-sub-agents-keep-its-rules-and-never-wait.md) | A workflow step's sub-agents keep its rules and never wait for a person (accepted) |
| [0052](0052-a-failed-turn-leaves-the-machine-only-as-a-file-the-person-saves.md) | A failed turn leaves the machine only as a file the person saves (accepted) |
| [0053](0053-a-workspace-uses-only-the-allowed-folders-it-picks.md) | A workspace uses only the Allowed folders it picks (accepted; narrows 0048) |
| [0054](0054-a-workflow-task-page-is-one-row-of-tabs.md) | A workflow task's page is one row of tabs: Overview, Steps, Runs, Settings (accepted) |
| [0055](0055-a-provider-has-a-protocol-and-many-models-described-by-a-bundled-catalog.md) | A provider has a protocol and many models, described by a bundled catalog (accepted) |
| [0056](0056-a-scripts-own-scratch-folder-allows-delete.md) | A script's own scratch folder allows delete; the person's folders still don't (accepted) |
| [0057](0057-a-scripts-missing-package-is-installed-from-the-chat.md) | A script's missing package is installed from the chat, after the person says yes (accepted) |
| [0058](0058-a-plugin-is-a-folder-in-the-claude-and-codex-format.md) | A plugin is a folder in the Claude and Codex format; the core is not a plugin (proposed) |
| [0059](0059-a-pull-request-runs-the-tests-its-change-can-reach.md) | A pull request runs the tests its change can reach; main runs them all (proposed) |
| [0060](0060-a-question-card-waits-in-the-conversation-not-the-turn.md) | A question card waits in the conversation, not the turn (proposed) |
| [0061](0061-versioned-azure-openai.md) | Custom providers can use versioned Azure OpenAI deployments (proposed) |
| [0062](0062-auto-mode-reviews-commands-and-bypass-mode-asks-for-nothing.md) | Auto mode reviews commands, a card can allow similar calls, and Bypass mode asks for nothing (proposed; narrowed by 0065 and 0066) |
| [0063](0063-tool-ids-move-to-claude-code-style-names.md) | Tool ids move to Claude Code style names, and an old id keeps working (proposed) |
| [0064](0064-a-saved-login-is-typed-into-its-own-site.md) | A saved login is a secret that the browser types into its own site (proposed; narrows 0003) |
| [0065](0065-auto-mode-decides-certain-calls-without-its-reviewer.md) | Auto mode decides certain calls without its reviewer, and shows it what it would misjudge (proposed; narrowed by 0067 and 0073) |
| [0066](0066-auto-modes-reviewer-judges-by-office-rules-in-two-stages.md) | Auto mode's reviewer judges by office rules, in two stages (proposed) |
| [0067](0067-auto-mode-reviews-a-web-read-that-carries-the-persons-data.md) | Auto mode reviews a web read whose address carries the person's data (proposed) |
| [0068](0068-word-inserts-its-own-gallery-designs.md) | Word inserts its own gallery designs when it is installed (proposed; adds to 0012) |
| [0069](0069-office-engines-are-packages-the-app-and-plugins-share.md) | Office engines are packages the app and its plugins share; MCP is an adapter (proposed; adds to 0058) |
| [0070](0070-the-planner-merges-accepted-backend-pull-requests.md) | The planner merges accepted backend pull requests; the maintainer merges frontend ones (accepted; narrows 0006; changed by 0071; frontend merges changed by 0078; who merges changed by 0089) |
| [0071](0071-github-is-the-shared-memory-between-sessions.md) | GitHub is the shared memory between sessions: issue fields, not comments or chats (proposed; claiming changed by 0101; identity labels changed by 0092) |
| [0072](0072-native-presentation-edits.md) | An imported presentation keeps its native slide parts (proposed, narrowed by 0105) |
| [0073](0073-auto-mode-asks-the-person-before-it-takes-away-their-file.md) | Auto mode asks the person before it takes away their file, and no tool removes an Office lock file (proposed; narrows 0065) |
| [0074](0074-recovering-an-approved-pdf-insertion.md) | Recover a single approved PDF insertion on retry (proposed, narrows 0035) |
| [0075](0075-advisory-checks-for-shared-work.md) | Verify shared work from GitHub and the repository (accepted, builds on 0071) |
| [0076](0076-document-commits.md) | One commit protocol for changes to local documents (accepted design, builds on 0074) |
| [0077](0077-office-job-recovery.md) | Recover Office jobs from decisions and verified effects (accepted design, narrows 0035 for paused approvals; host narrowed by 0079) |
| [0078](0078-the-planner-merges-frontend-pull-requests-after-the-batch-hand-over.md) | The planner merges frontend pull requests after the maintainer's batch hand-over (accepted; changes 0070; changed by 0080; auto-merge changed by 0085; who merges changed by 0089) |
| [0079](0079-the-office-runtime-host-stays-in-python.md) | The Office runtime host stays in Python; only a measured component may move to Rust (accepted; narrows 0077) |
| [0080](0080-duet-merges-accepted-pull-requests-that-need-no-planner-check.md) | Duet merges accepted pull requests that need no planner check (accepted; changes 0078; changed by 0081; who merges changed by 0089) |
| [0081](0081-duet-plans-routine-batches-the-coordinator-oversees.md) | Duet plans routine batches; the coordinator session oversees (accepted; changes 0080; who merges changed by 0089) |
| [0082](0082-generated-icons-keep-their-svg-owner.md) | Isolated grouped icon edits preserve the authored SVG (proposed, narrows 0016, narrowed by 0105) |
| [0084](0084-verified-office-edits.md) | Verify changes to existing Office files before publication (accepted; Excel, Word, PowerPoint, PDF and scoped scripts) |
| [0085](0085-the-merger-turns-on-auto-merge-after-reading-the-diff.md) | The merger turns on auto-merge after reading the diff (accepted; changes 0006, 0007, 0078; when E2E runs changed by 0092) |
| [0086](0086-app-language.md) | The UI is offered in English and Simplified Chinese (accepted) |
| [0089](0089-one-agent-merges-and-any-agent-can-hold.md) | One agent merges, and any agent can hold a pull request (accepted; changes who merges in 0070, 0078, 0080 and 0081; who the merger is changed by 0101) |
| [0090](0090-an-unmodelled-change-is-never-clean.md) | A change the comparison does not model is never clean (accepted; extends 0084) |
| [0091](0091-plain-cell-values-are-patched-into-the-workbook.md) | Plain cell values are patched into the workbook (accepted for this kind of edit; narrows 0011, builds on 0090; extended by 0094) |
| [0092](0092-full-checks-once-before-the-merge.md) | The full checks run once, before the merge, and CI limits what agents start (accepted; changes 0085 and 0071; extended by 0110) |
| [0093](0093-slide-edit-ownership.md) | Route slide edits by owner and share native operations (proposed) |
| [0094](0094-formulas-looks-and-new-cells-are-patched-too.md) | Formulas, looks and new cells are patched into the workbook too (accepted; extends 0091; extended by 0097) |
| [0095](0095-a-structure-change-takes-its-references-along.md) | A structure change takes its references along, or is refused (accepted; builds on 0084, 0090 and 0094) |
| [0097](0097-a-new-sheet-is-added-to-the-workbooks-own-parts.md) | A new sheet is added to the workbook's own parts (accepted; extends 0091 and 0094; extended by 0098) |
| [0098](0098-charts-and-settings-are-written-into-the-workbooks-own-parts.md) | Charts and settings are written into the workbook's own parts (accepted; extends 0091, 0094 and 0097) |
| [0099](0099-workspace-memory.md) | Keep project references separate from permissions (proposed, extends 0044) |
| [0100](0100-standing-issues-and-what-the-maintainer-decides.md) | A few standing issues, and agents decide technical questions (accepted; builds on 0071) |
| [0101](0101-rules-name-roles-and-a-coordinator-assigns-tasks.md) | Rules name roles, and a coordinator assigns every task by ID (accepted; changes 0071 and 0089, builds on 0100) |
| [0102](0102-a-problem-report-copies-no-text.md) | A problem report copies no text, only names the program itself defines (proposed; builds on 0045 and 0052) |
| [0103](0103-a-persons-rules-hold-in-workflows.md) | A person's own rules hold for a workflow's steps as they hold in a conversation (proposed; narrows 0028, applies 0048 and 0062) |
| [0104](0104-a-site-level-holds-wherever-a-steps-page-goes.md) | A site's level holds wherever a step's page goes, and a chosen level is kept (proposed; extends 0050) |
| [0105](0105-choose-the-editor-for-each-slide.md) | Choose the editor for each slide (proposed, narrows 0072 and 0082, extends 0016 and 0093) |
| [0106](0106-a-rule-on-reading-holds-in-the-file-tools.md) | A workspace's rule on reading holds in the file tools (proposed; extends 0048 and 0063) |
| [0107](0107-accepted-rules-hold-while-a-folder-waits.md) | Accepted deny and ask rules hold while something else in the folder waits (proposed; extends 0044 and 0048; the unchanged file it needs changed by 0108, earlier records by 0109) |
| [0108](0108-accepted-rules-outlive-a-changed-settings-file.md) | Accepted deny and ask rules hold until the person accepts new ones (proposed; changes 0107; extended by 0109) |
| [0109](0109-every-file-counts-with-its-lengths.md) | Every file counts in a folder's fingerprint with its lengths (proposed; extends 0044 and 0108, changes 0107) |
| [0110](0110-merging-does-not-wait-for-mains-own-run.md) | Merging does not wait for `main`'s own run (accepted; extends 0092) |
| [0111](0111-look-upstream-before-building-a-general-capability.md) | Look upstream before building a general capability (accepted; builds on 0010) |
