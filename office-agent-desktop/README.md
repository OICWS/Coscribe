# coscribe-desktop

An Electron shell around `coscribe-web` -- not a second frontend. It
starts the existing server as a supervised local sidecar process on a
free port and opens a window pointed directly at it. See
`src/main/index.ts`'s own module docs for the entry point.

This is the **only desktop distribution** as of the Electron
migration's Phase 4 cutover -- see `docs/history/roadmap-through-2026-10-08.md`'s "Browser
panel: native second-window architecture" migration plan for the full
history of **why this package exists**: the original Tauri shell it
replaced (since removed -- see below) hit six real-hardware rounds of unresolved,
framework-level bugs trying to embed a live browser panel as a second
Tauri window on Windows. This package replaces that shell entirely,
using Electron's `WebContentsView` (a genuine embedded child view, not
a synced sibling window) instead, and cleared its own real-hardware
checkpoints across all three build phases (shell parity,
`WebContentsView` embedding + navigation, element-picking) before the
cutover.

**Platform: Windows only** -- same standing constraint the original
Tauri shell had. The `mac` block in `package.json`'s `build` config
exists only because electron-builder expects one to be present-but-
valid even when unused; it is not an active target, and Windows is the
only platform this has been (or will be) verified on.

**The Tauri shell is gone.** It was kept for a while after the cutover
as a rollback net, was never needed, and was deleted on 2026-09-30;
`docs/history/roadmap-through-2026-10-08.md` keeps the history.

## Window chrome

The window has no OS title bar or menu bar (`src/main/windowChrome.ts`):
`titleBarStyle: "hidden"` plus `titleBarOverlay`, so Windows still draws
minimize/maximize/close -- snapping and double-click-to-maximize keep
working -- on the page's own background color, which the page re-sends
when the theme changes. The page draws a 40px title bar across the whole
window: on the left, the sidebar's top row ("☰", which pops up the
application menu -- File/Edit/View/Go/Help, whose shortcuts still
work with the menu bar hidden -- the sidebar toggle, and Back/Forward
through the pages visited); on the right, "⋮" (Settings) beside the OS
buttons; the rest drags the window. Help > Keyboard Shortcuts (Ctrl+/)
opens the page's shortcuts list. The splash page is cleared from history
once the app loads, so Back never returns to it. Only the desktop
shell's preload exposes `platform`, so a browser tab keeps its plain
layout.

The main window and detached panels share **Settings → General → Appearance → Zoom**.
Ctrl+wheel and the View menu use half a Chromium zoom level per step. Ctrl+0
resets the interface to 100%. The shell keeps the factor in
`interface-zoom.json` under Electron's user data directory across port changes.
It converts page coordinates to window units once, using the host zoom factor.
The Browser panel's web content keeps its independent zoom.
The application and tray menus, Browser panel menu and dialogs, and startup error box use
`src/main/uiLanguage.ts`. The shell reads `COSCRIBE_UI_LANGUAGE` from its app-data `.env`
before building menus. It defaults to English and uses Simplified Chinese for `zh-CN`.
The main window's `coscribeDesktop.setUiLanguage` updates both persistent menus immediately.
The renderer owns saving the choice.

Windows computes the drag area in page order -- each no-drag element
subtracts from the drag regions before it -- so the sidebar (whose
buttons sit over the title bar) is rendered last in the page. A test
that clicks through Playwright/CDP skips this hit-testing entirely;
check clicks with real input (xdotool under Xvfb, or Windows itself).

## Compared to the original Tauri shell

- **No Rust toolchain, no `tauri-plugin-*` crates, no `capabilities/`
  ACL files.** Everything native this shell needs is a plain Node
  main-process module (`src/main/*.ts`) plus a `contextBridge` preload
  (`src/preload/index.ts`) -- see the file-by-file mapping in each
  module's own header comment (each names the exact Tauri/Rust file it
  was originally ported from).
- **No `remote` capability grant needed for the sidecar's own origin.**
  Tauri's IPC bridge doesn't extend to a `WebviewUrl::External` origin
  by default, which the Tauri shell had to work around with a `remote.urls`
  capability grant. Electron's preload
  re-executes on every navigation of the same window (including the one
  to the sidecar's own `http://127.0.0.1:<port>` origin) -- there's no
  equivalent origin-ACL problem here at all.
- **Bundle size is real, permanent, and roughly double.** The Tauri
  shell's portable package was a few-MB shell exe (reusing the OS's own
  WebView2 runtime) plus the ~146MB PyInstaller-frozen sidecar, ≈150MB
  total. This package adds its own bundled Chromium+Node runtime on top
  of the *same* unchanged sidecar, ≈300-350MB total. This is the
  direct, known cost of a first-party, non-buggy embedding API -- see
  the migration plan for why that trade was made deliberately, not
  discovered late.
- **The Browser panel is a true native embedded view, not a screencast.**
  `src/main/browserPanel.ts`'s `WebContentsView` -- real rendering, real
  input/IME, element-picking via a content-script preload
  (`src/preload/browserPanelContent.ts`) drawing directly in the live
  page's own DOM. `office-agent/src/coscribe/web/browser_panel.py` and
  `/ws/browser` (the CDP-relay/screencast implementation) stay
  completely untouched -- they still serve the plain-browser-tab case.
  The same content script reports a sign-in the person types by hand, which
  `browserLoginOffer.ts` turns into the offer to save that login (decision 0064).

- **Opening links.** Settings → Browser and the panel menu share
  `openLinksInBuiltIn`. Workspaces still owns the saved rules for each site.

- **Site access.** Each step checks the workspace's network limit and the most specific
  browser rule first (decision 0050). A blocked site stays blocked. Saved workflows keep
  their reviewed sites inside those limits. For a chat, a workspace allowance wins, then
  a temporary grant, then a prompt. A more specific Ask needs a grant at that site or
  below, even when the server omits the default level for a listed site.
  `browserSiteGate.ts` asks the same of every address a step's page or a tab it opened goes to,
  before the request is sent (decision 0104), and of the page between the actions of one step.
  A request waits while the person is asked. A saved workflow's step stops at a site it doesn't
  name; the run asks and repeats the step only if the step had sent nothing yet.
  Settings → Browser can list and revoke a single chat's grant. These grants live in
  memory until quit, separately from the cookies and site data shared by all chats.
- **Tab menus.** `browserTabActions.ts` resolves the clicked tab by ID within
  the visible conversation. Reordering preserves selection and creation order
  for workflow targets. The main process checks the current HTTP or HTTPS URL
  before opening a page in the system browser. `browserPanel.ts` closes a
  group of tabs together and restores a blank page when the last one closes.

- **Tabs, shared with the AI.** `browserPanel.ts` keeps one
  `WebContentsView` per tab, with sixteen tabs per conversation and background views
  attached off-window, in its own
  persistent session; `browserAgent.ts` takes the AI's `browser_*`
  commands from the sidecar's token-authenticated `/internal/browser-host`
  stream and performs them on those tabs with real input events, reading
  pages through `browserAgentPage.ts` in an isolated world. No
  remote-debugging port is opened. A workflow or scheduled task with a fixed
  viewport keeps its starting width and height in CSS pixels for that run.
  `TabCdp.fit` in `browserCdp.ts` holds the layout while `browserViewport.ts`
  clips the native view to the panel. The isolated preload sets a temporary
  100% zoom for the task document. Other tabs keep their site zoom.
  Electron keeps that document's zoom private until navigation. If the
  person then adjusts it, `browserPageZoom.ts` passes the change to a regular
  tab on the same host. With none open, the next visit saves it. Only those
  pending host names and factors can be written to `pending-page-zoom.json`
  in the browser profile on exit.
  Screenshots and clicks still cover the page outside the panel. During
  takeover Chromium scales the view and pointer input to fit the panel.
  Without a fixed size, saved workflows and sites
  switched to desktop layout keep a 1280 px minimum width and the panel's
  height. Other pages follow the panel, widening only as far as a click
  target beyond the edge needs (`TabCdp.widenTo`). The person
  switches a site in the panel's menu, the AI with `OpenPage`'s
  `desktop_layout`; the list is kept with the browser's settings
  (`desktopLayoutFor` in `browserPermissions.ts`). Where the AI clicks and what a scroll moves is
  `browserAgentLocate.ts`. Popups preserve Electron's opener and POST semantics,
  stay in the background during AI work, and are reported with their source
  tab. The AI can select or close them with `Tabs`, several at once
  (`close` with `tab_ids`, or `close_all`), which skips pages the person used or controls and
  busy ones and reports why; closing a popup prefers its source. Automation selection is separate from the visible tab; targeted
  commands run concurrently across tabs, serially within each. The panel reports per-tab
  activity and supports user takeover. Saved names, structured tab info and source-scoped
  relative targets work in workflows. `browserAgentBatch.ts` fills a form in one page execution,
  using browser editing commands for text and reporting values the page changed. It supports
  standard dropdowns, checkboxes, radio buttons and native date fields too. The explicit typing
  mode retains sequential input for sites that need it; a batch requires one frame and never
  silently switches to typing. Readback alone does not prove server acceptance. Several
  actions on one page run as one step (`steps`), stopping at the first that fails, and a wait can
  end at the first of several texts (`any_of`). The AI drags with real mouse input, or hands an
  HTML5 drag's data to its drop target (`browserAgentMoves.ts`), drops files onto a drop area, and
  copies and pastes through a clipboard of its own per conversation; the person's clipboard is
  never read or written. A table or list is read as rows, found by a text it holds (tables carry
  no refs), across pages by a Next button found again by its description on each page, or as it
  loads more on scrolling; a page prints to PDF (`browserAgentData.ts`). The server writes both
  files.
  A step that fails on a page showing a sign-in form, a one-time-code field or a captcha comes
  back marked (`browserAgentSignIn.ts`), and the server asks the person instead of failing.
  A saved login's password (decision 0064) is typed only into a one-line input whose frame is
  https on one of the login's hosts, and never read back (`browserAgentSecret.ts`).
  The model can see the visible part of a page as a picture and click a point of it, scaled
  back to page pixels, and read the text by a label (`browserAgentLook.ts`).
  Downloads belong to the conversation even if their tab
  closes. Only untouched blank download popups close automatically after a
  successful download; explicit completed-download cleanup retains user-touched, visible,
  active and unsuccessful pages. Foreground overlays keep covered native views off-window.
  Uncovered pages stay live beside popovers; overlapping popovers reuse a captured page
  while the native view steps aside.
  Unchanged geometry and viewport metrics are skipped, with double bounds calls retained
  when geometry changes. Protocol operations
  have a deadline, and backend request timeouts cancel only that request.

Run `npm run test:browser` for the panel/command-queue regressions using an
Electron transport double, and the workspace's site levels the permission check reads. `npm run test:browser:native` checks real popup
handles, content, focus, bounds, overlays, background form input, takeover and permission
queuing. The same suite checks a responsive page with a saved site zoom,
background screenshots, clicks and restoration after a run ends out of view.
`npm run test:browser:secret` types a saved login on
pages served on its own and other hosts. The
Windows desktop smoke job runs both separately from the Playwright UI smoke. The UI smoke
also opens the actual Context card beside a native page, checks overlap capture/restore,
and verifies that Settings keeps precedence. It also edits a local skill and a marked
upload while the app is closed and checks **Created by you** after restarting on a different port.

`npm run test:browser` also covers the start-up report, and the UI smoke opens and saves one from
three real failed starts.

## When Coscribe doesn't open

The splash page (`src/splash/index.html`) says so when the server can't be run, stops or doesn't
answer within three minutes, in the saved app language. Its button, and the one on the server's
own recovery page, opens the start-up report (`startUpReportWindow.ts`, decision 0102): the person
reads the file, then saves those bytes. `startUpReport.ts` builds it without the server.
`npm run build` writes the module and class names it may repeat to `dist/main/server-names.json`.

## Prerequisites

- Node.js 22 or later: the tar that electron-builder uses is forced to 8.x (see the
  `overrides` in `package.json`), which needs it. No Rust toolchain is needed at all.
- No native Node modules. `build.npmRebuild` is off, because node-gyp, which rebuilds them,
  streams into `tar.extract()` and tar 8 no longer takes that. A native module needs that
  override undone first.
- `office-agent`'s own venv (`office-agent/.venv`) and `uv` on PATH:
  `scripts/stage-sidecar.sh` installs the venv's packages from
  `office-agent/uv.lock`, PyInstaller included, before freezing the sidecar.
- Icons: `icons/icon.svg` is the source (a paper plane). `icon.png`,
  the sized PNGs, `icon.ico` and `icon.icns` are rendered from it with a
  transparent background; there is no generation script, so re-render
  them all when the SVG changes.

## Dev loop

```bash
npm install                # once
bash scripts/stage-sidecar.sh   # rebuilds the frontend, then coscribe-web
                                  # itself via PyInstaller, stages the result
                                  # into resources/sidecar/
npm start                  # tsc build + launch electron .
```

`stage-sidecar.sh` must be re-run whenever `office-agent`'s own source
changes (frontend or backend) and you want this shell to pick it up --
`npm start` does **not** rebuild the Python sidecar itself, only the
Electron main process. Re-run it on each target platform separately --
PyInstaller does not cross-compile.

To run a copy beside an installed Coscribe without touching its data, start it with
`COSCRIBE_APP_DATA_DIR` set to a folder of its own. Everything follows it: the server's `.env`,
workspace and state, the keychain entries (filed under `coscribe@<folder>`), and Electron's own
data in `<folder>/electron`, which also gives the copy its own single-instance lock.
The **Created by you** filter reads standalone local skills from the server. Marks for
uploads and manually added connectors persist under `coscribe.createdPlugins` in
`<folder>/electron/ui-preferences.json`.

**Always run it after pulling, even if you think nothing frontend-
facing changed** -- a real, costly live bug came from assuming a prior
build's frontend output was still valid because "this session's own
changes didn't touch it," when the checkout that produced that output
had actually been several commits behind at build time. `stage-sidecar.sh`
rebuilding the frontend unconditionally, every run, is what actually
closes that gap -- see the script's own comment.

## Building distributables

```bash
bash scripts/stage-sidecar.sh
npm run dist:portable   # release/win-unpacked/ (exe + resources, no installer)
npm run dist:nsis        # release/Coscribe-Setup-<version>.exe
```

**`dist:portable` deliberately does not use electron-builder's own
`"portable"` target -- real-hardware finding, not a naming
coincidence.** That target is actually an NSIS self-extracting exe,
which unpacks its *entire* payload (Electron's runtime + the sidecar,
~300MB) to a temp directory on **every single launch** -- confirmed
live: a real double-click-to-window-appearing time of about 3 minutes.
`dist:portable` instead runs `electron-builder --win dir`, producing
the plain unpacked `win-unpacked/` folder -- an exe + resources folder,
zip and ship, no extraction step ever, instant launch every time. Zip
`release/win-unpacked/` yourself for distribution, or use
`.github/workflows/desktop-build.yml`'s own artifact upload, which
already does this.

**The NSIS installer also runs a one-time warm-up** (`build/
installer.nsh`'s `customInstall` step): it executes the freshly-
installed sidecar exe once with `--version` (exits instantly, no
server start) purely to trigger Windows Defender's real-time scan of
that large, unsigned, freshly-extracted binary *during* the install
step -- where a moment's extra wait is already expected -- instead of
at the user's first real launch, where a live-reported real-hardware
round found it looked exactly like the app was broken (the splash
page's own 180s failure UI firing, sidecar log completely empty the
whole time). Only helps the NSIS build; `dist:portable`'s unpacked
folder has no install step to hook this into. Not yet confirmed on
real hardware -- see `docs/history/roadmap-through-2026-10-08.md`.

Both outputs are unsigned (no code-signing secrets configured) --
Windows SmartScreen will show its usual "unrecognized app" warning on
first run. `.github/workflows/desktop-build.yml` runs both build steps
in CI, `workflow_dispatch`-only (manual trigger from the Actions tab).
Its optional `version` input stages the selected version in the desktop
manifest, its lockfile and the bundled server before the build. Leave it blank
for ordinary non-release builds (the checked-in version). The optional
`update_channel` defaults to `unknown`; `stable` requires an explicit valid
non-prerelease version, and does not publish anything. The build rejects
version/channel discrepancies before staging. The packaged Windows startup
test reads both the desktop and running server version and channel. The workflow still
only produces short-lived artifacts; a release is a separate decision.
It launches both the unpacked and silently installed builds with fresh,
upgraded and damaged data before uploading them as separate artifacts.

### Update notices

Only a matching explicitly stable installed or unpacked Windows bundle checks
public release metadata once at launch, unless the update check in Settings is
off. Unknown, ordinary and preview builds remain quiet without changing the
saved preference. The legacy unversioned beta tag and embedded numeric version
do not establish a channel. It uses the running server's saved proxy, is silent
when offline and offers only newer ordered published stable versions. A silent native notice
is shown once per offered version unless notifications are off; clicking it
opens the release page. It never downloads, installs or restarts the app.
Synthetic packaged smoke profiles turn off the public lookup; separate stub
tests cover the fresh default and the notice.

## Verification

Nothing in this package is verifiable from a Linux sandbox beyond
`npm run typecheck`/`npm run build` (no Windows, no real GUI). A
headless smoke test (Electron under Xvfb with `--no-sandbox`) can catch
startup-level bugs -- e.g. `child_process.spawn()`'s `stdio` option
needing an already-open file descriptor, not a `fs.WriteStream` whose
own fd opens asynchronously, a real bug this exact technique caught
before it ever reached a real-hardware test. It cannot substitute for
the actual point of each phase in the migration plan: real window/tray/
notification/embedding behavior on Windows, which is where every real
bug found across Phases 1-3 was actually caught (see
`docs/history/roadmap-through-2026-10-08.md`'s Phase 8ae/8af/8ag entries).
