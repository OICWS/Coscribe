# frontend: the React + TypeScript UI, built into the server's static directory

## Purpose
The UI of coscribe. Slides recovery in `components/slides/SlideRecovery.tsx` shares the private draft database with Doc recovery in `components/doc/useDocRecovery.ts`. Both survive a change of launch port. `src/main.tsx` mounts `App.tsx`, the first start's `components/FirstWorkspaceDialog.tsx` and `components/onboarding/`'s tour (or
`components/dock/PanelWindow.tsx` in a detached panel window); `App.tsx` owns the chat socket and the reducer and is the hot file.
`src/state/reducer.ts` turns server events into the chat log; `src/components/` holds the views
(`chatlog/` the transcript, `settings/` the settings modal, `workflow/` the workflow editor, run
view and the helpers that word a task's steps and runs, `dock/` the panel dock); `src/lib/` the transport and helpers (`ws.ts` the chat socket
with reconnect, `rest.ts` the typed `/api` calls, `launchToken.ts` the launch token, `electron.ts`
and `desktop.ts` the bridge to the Electron shell, `dockLayout.ts` and friends the panel layout);
`src/types/` the wire and REST shapes. Does not own the server (`web/`), a conversation's turns
(`conversation/`) or the Electron shell (`office-agent-desktop/`).

## Public interface
None: no package exports. The contract is the wire. `src/types/wire.gen.ts` is generated from
`conversation/wire.py` by `python scripts/gen_wire_ts.py` (never edit it); `wire.ts` re-exports it
as `WsServerEvent` and `WsClientMessage`. `types/session.ts`, `settings.ts`, `workflow.ts`,
`activity.ts` and `proxy.ts` are hand-written REST shapes pinned only by the e2e specs, so change them with the route.

## Depends on
No Python package. It talks to `web/` over `/api/*` and `/ws/{thread_id}` (the Vite dev server
proxies both to `COSCRIBE_BACKEND`, default `http://127.0.0.1:8000`) and, in the desktop app, to
the preload object `coscribeDesktop` of `office-agent-desktop/`. `npm run build` writes into
`../src/coscribe/web/static/`, which is gitignored.

## Invariants
- A new or changed WebSocket event starts in `conversation/wire.py`; regenerate the types, then
  fix the type errors. `check.sh` fails on a stale `wire.gen.ts`. `gen_wire_ts.py` writes the
  file on any run; `--check` only verifies. A new field of the state event also goes through
  `state/reducer.ts` (initial state and its case), a prop in `App.tsx` and the component, and into
  the full payload `tests/web/test_chat_modes.py` expects.
- A new `.env` setting the UI edits: the allowlist in `web/routes/settings/config.py`, its type in
  `types/settings.ts` and the `CONFIG_KEYS` list in `components/settings/SettingsModal.tsx`.
- A WebSocket and every non-read request must carry the launch token: `ws.ts` builds its URL with
  `socketUrl`, `main.tsx` calls `sendTokenWithWrites` to wrap `fetch`. Do not call `fetch`
  against a write route another way. Dev against a token-guarded backend needs the same
  `COSCRIBE_LAUNCH_TOKEN` in both processes.
- `ws.ts` holds a send until the connection's own `state` and `history` arrive, because `history`
  replaces the log wholesale (`reducer.ts`); keep new sends behind that.
- Hot files: `App.tsx` (about 1,100 lines, ratcheted in `quality/baseline.json`) and
  `components/slides/*` change often (Slides work); look at the open pull requests first.
- A folder of `src/components/` is a feature (`frontend.<folder>` in `components.toml`, with its
  own `CODEOWNERS` line). Another feature, the loose components, `lib/` or `App.tsx` enter it
  through its `index.ts`; an import into any other file of it is counted per pair by
  `frontend_feature_imports` in `scripts/ratchet.py`, and the count is 0, so any such import
  fails `check.sh`. To use something a feature does not export yet, add it to that feature's
  `index.ts` and import from there. The indexes import one another, so a file must not read
  another feature's export while its module loads (a constant built at the top of a file);
  `src/components/featureIndexes.test.ts` loads each index first and fails on such a cycle.
  Import `chatlog` as `./chatlog/index`: on Windows `./chatlog` finds `ChatLog.tsx` first (the
  same test fails otherwise).
- Add matching English and Simplified Chinese entries for every new UI string in the area's
  JSON files (decision 0086). Store keys in constants and translate at render time so switching
  languages updates the UI. Never call a translation function at module scope.
- What a person typed is never replaced or dropped by an answer that comes late or fails. A text the
  server keeps goes through `lib/serverDraft.ts`; a text sent once through `lib/useSentText.ts`; a
  request that ends by opening a page asks `markPage()` in `lib/nav.ts` before it sends. Add a new
  box or opener to the list in the matching class test (`components/keptDrafts.test.tsx`,
  `components/sentBoxes.test.tsx`, `lib/openedPages.test.tsx`).
- Unused files and exports fail `knip` (`knip.json`).
- In the generated Slides source editor, free pictures and shapes show four corner grips.
  Invisible edge targets resize one dimension; Shift on a corner keeps proportions, and the
  live badge reports slide pixels. Lines keep two endpoints, and layout-owned children do not
  get free resize handles. Move guides are hints, not snap targets. Native PowerPoint cards
  keep their own edit and save path. `tests/e2e/slides-panels.spec.ts` covers object resize.
- A build must pass `tsc -b`, not only `tsc --noEmit`: use `npm run build`.

## Simplified Chinese copy
- Use the [glossary](https://github.com/OICWS/Coscribe/issues/1701) and short, everyday
  labels. Name the task. Give similar choices one line each explaining what will happen.
- Put a necessary technical name in parentheses after the familiar term or in a tooltip.
  Keep jargon such as “token”, “context length”, “API key”, “rate limit”, “timeout” and
  “401” out of visible copy. Search aliases, identifiers and server diagnostics stay separate.
- Explain what went wrong and what the user can do next. In an empty view, say what will
  appear and how to get started. Check the actual behavior before describing permissions,
  retries or what the assistant will do.

## Controls
Use the shared control; a screen that draws its own looks like another product.
- On/off: `ToggleSwitch` (`components/ToggleSwitch.tsx`), not a raw `<input type="checkbox">`.
  In Settings it sits in a `SettingRow` (`components/settings/SettingRow.tsx`); elsewhere, with
  its words beside it, in a `ToggleRow` (same file as the switch). Where a table column or a
  property grid's row already names it, the switch stands alone with `label` set.
- Picking items from a list: `Checkbox` (`components/Checkbox.tsx`).
- Buttons: `primaryButton` and `secondaryButton` (`lib/formStyles.ts`) in panels and forms;
  `primaryButtonClass` and `secondaryButtonClass` (`SettingRow.tsx`) in Settings and its dialogs.
- Text fields: `inputClass` or `controlClass` (`lib/formStyles.ts`); `fieldClass` in Settings.
- Choices: `SelectMenu` (`components/SelectMenu.tsx`), not a native `<select>`; two to four short
  choices worth seeing at once: `SegmentedControl` (`components/settings/SegmentedControl.tsx`).
- Dialogs: `ConfirmDialog` (`components/ConfirmDialog.tsx`) to confirm; `SettingsDialog`
  (`components/settings/SettingsDialog.tsx`) for a setting of its own; any other dialog sits on
  `DIALOG_BACKDROP_CLASS` (`lib/titleBar.ts`).
- Menus: `menuClass` for the popup and `itemClass` for each item (`components/menuStyle.ts`).
- Content still loading: a skeleton from `components/Skeleton.tsx` (`ListSkeleton`, `DocumentSkeleton`,
  or `Skeleton` with `SkeletonBar` for another shape), not a "Loading…" line. It waits 200 ms before
  it draws, so a fast load shows nothing. A spinner is for work under way, not for content on its way.

## Tests
Unit tests (vitest, `npm test`) sit next to the file as `x.test.ts`:
`src/state/workflowTest.test.ts` covers streamed test records, parallel activity, loop passes and new-test reset; `src/state/reducer.test.ts`, `src/state/compaction.test.ts` (history and compaction lifecycle), `src/state/saveOffer.test.ts` (the save offer's state), `src/state/steerItems.test.ts` (notes sent mid-turn, attachments included),
`src/lib/launchToken.test.ts`, `src/lib/attachments.test.ts` (which sent files show as cards), `src/lib/dockLayout.test.ts`, `src/lib/workspaceFiles.test.ts` (the Files panel's tabs, file kinds and CSV), `src/lib/dockArrangement.test.ts`,
`src/lib/workflowLabels.test.ts` (the autonomy a task's steps need), `src/components/workflow/plainSteps.test.ts` (a step in plain words), `src/components/workflow/plainOutline.test.ts` (a task's steps as the task page's Overview lists them), `src/components/workflow/runResult.test.ts` (what a run got, as its simple view says it), `src/lib/madeOutputs.test.ts` (the made files the notices above the message box offer), `src/lib/sessionList.test.ts` (the Sessions page's tabs, search and "8 minutes ago"), `src/lib/workspaceSites.test.ts` (a workspace's sites and which secrets reach them), `src/lib/folderRules.test.ts` (a folder's permission rules in words), `src/lib/docModel.test.ts`, `docEditing.test.ts` and `docCommentMarks.test.ts` (jsdom, the Doc editor's blocks, edits and comment marks), `src/lib/slides.test.ts`, `src/lib/transcriptGrouping.test.ts`,
`src/components/chatlog/helpers.test.ts`, `src/lib/messageActions.test.ts` (which sent messages a rewind would leave changes after), `src/lib/reactions.test.ts` (the model's emoji on a message, out of the tool rows),
`src/components/onboarding/steps.test.ts` (which Getting started steps the server's answers tick), `src/components/settings/searchIndex.test.ts` (every Settings row can be searched), `src/components/slides/sectionDom.test.ts` (jsdom, for that
file only), `src/lib/scheduleRoundTrip.test.ts` (every schedule kind through the task form and back), `src/components/failedReads.test.tsx` (a read that failed can be tried again). `tests/e2e/*.spec.ts` (Playwright, `npm run test:e2e`)
runs against a live `coscribe-web` and `npm run dev` (nightly, by hand, and before a matching UI or backend PR merges, in `.github/workflows/e2e.yml` with
a stub model; `slides.spec.ts` builds a deck into the server's workspace
(`COSCRIBE_E2E_WORKSPACE`) and has the stub model read it). `e2e.yml` keeps one `SPECS` and one
`EXCLUDED` list, and a spec file in neither fails the run, so add a new spec to one of them. The
Slides specs also run on Windows in `windows-more-checks.yml`. `office-agent/tests/test_wire_ts.py` covers the generator.

`tests/e2e/files-panel.spec.ts` checks original PowerPoint and Excel downloads after
replacement and deletion. Keep Chromium caching enabled for these tests. The shared
`src/lib/threadFileUrl.ts` gives downloads their own cache key and leaves versioned
preview URLs unchanged.

The desktop smoke also checks Context popover overlap through the full application and its
native browser (`office-agent-desktop/scripts/browser-ui.mjs`); `lib/useOverlayOverlap.ts`
keeps uncovered native pages live.

## Screenshots
A PR that changes `src/` (not its tests) shows before and after images under `## Screenshots`, light
and dark where colours changed, or writes `Screenshots: none (<why>)` for a change with nothing
visible; `scripts/screenshots.py` fails it otherwise. `Screenshots: dots` asks dots to capture the
final head, and the check stays red until the images are in the description. Collins sees the
images of the current head before merge; images of an earlier head don't count
(`docs/workflow.md`, "Review and merge", item 5).

## Verify by hand
The desktop-only paths (native folder picker, browser panel bounds, detached panel windows) in
the Electron app on Windows; layout and the dock in a real window; a reconnect after the server
restarts.

## Reviewed
2026-10-17 (first card).
2026-11-26: read against the code with the unified file previews (#1083); the paths, the wire
contract, the launch-token rule and the feature-index rule still hold.
2026-12-05: read against the code after the tool id renames (#1207); the paths, the files and
tests it names, the wire contract and the launch-token rule still hold.
2026-12-09: read against the code with Monitor's update card (#1308); the files and tests it names
exist (the first-start dialog's path corrected), and the wire, launch-token and feature-index rules
still hold.
2026-12-18: checked the entry points, launch-token handling, named source and test paths
and the original download URLs against the code (#1643).
2026-12-20: checked Slides selection, resize, drag guides and their browser coverage against
#1719 after syncing with #1715; documented generated and native editing boundaries.
2026-12-21: read against the code with the Settings language preview (#1720); the paths, files and
tests it names, the wire contract, the launch-token rule and the bilingual catalog rule
(`src/lib/i18n.ts`, `src/locales/`) still hold.
2026-12-22: read against the code with the Chinese UI area pull requests (#1736, #1739, #1740,
#1741, #1743, #1758); the files and tests it names exist, and the per-area catalogs under
`src/locales/`, the wire contract and the launch-token rule still hold.
2026-12-22: read again with the slide properties and conversation progress in Chinese (#1748, #1749);
the files and tests it names exist, and the per-area catalogs, wire contract and launch-token rule hold.
2026-12-22: read again with the chat visuals and activity in Chinese (#1759, #1761); the files and
tests it names exist under `src/`, and the per-area catalogs, wire contract and launch-token rule hold.
2026-12-22: checked again when #1761 retargeted to main after #1759 merged; the files and tests it names still
exist under `src/`.
2026-12-22: checked again for #1747 after it retargeted to main; the files and tests it names still exist
under `src/`, and the per-area catalogs, wire contract and launch-token rule hold.
2026-12-22: checked again for #1750 after it retargeted to main; the files and tests it names still exist
under `src/`, and the per-area catalogs, wire contract and launch-token rule hold.
2026-12-22: checked again for #1752 after it retargeted to main; the files and tests it names still exist
under `src/`, and the per-area catalogs, wire contract and launch-token rule hold.
2026-12-22: checked again for #1755 after it retargeted to main; the files and tests it names still exist
under `src/`, and the per-area catalogs, wire contract and launch-token rule hold.
2026-12-22: checked again for #1751 after it retargeted to main; the files and tests it names still exist
under `src/`, and the per-area catalogs, wire contract and launch-token rule hold.
2026-12-22: read against the code with advanced setup in Chinese (#1753); every file and test it names exists,
and the per-area catalogs, launch-token rule and size of `App.tsx` hold.
2026-12-22: read against the code with the workflow language pull requests (#1755, #1756, #1757, #1760, #1762); every
file and test it names exists, each area has both catalogs, and no translation runs at module scope.
2026-12-23: read against the code with the drafts and schedule form (Batch 45 R4 in #1341); every file and test it
names exists, and the shared draft rule, wire contract, launch-token rule and both catalogs hold.
