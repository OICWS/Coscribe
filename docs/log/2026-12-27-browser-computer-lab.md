# Browser and Computer Use on local test pages (review branch)

Browser actions need checks against the resulting page state. A separate Computer Use
experiment tests consent, stopping and screenshot coordinates without granting desktop access.

## Scope

- [The harness](../../office-agent-desktop/scripts/computer-use/labs.cjs) runs the existing
  `TabCdp`, page snapshot, `dragBetween` and `fillBatch` code. The frontend's Playwright
  client supplies the debugger transport for a headless Chromium session. The coordinates
  come from known fixture elements. No model chooses actions in these checks.
- Each lab gets a fresh, offline Chromium context with the Chromium sandbox enabled.
  Only exact GET requests for that page's static files are fulfilled in memory. The tests
  check empty cookies, offline status and blocked fetch. The only screenshot source is the
  fixture page. No system mouse, keyboard, clipboard or account is connected.
- [The Computer Use entry point](../../office-agent-desktop/scripts/computer-use.cjs)
  requires the boolean `computer-use` flag in `plugin-switches.json` in the settings
  directory. Missing, invalid or false values disable it. Each run also requires a fresh
  terminal confirmation. Approval, drawing, saving, verification and the terminal outcome
  appear in the terminal. Ctrl+C stops the run. Switching the plugin off blocks subsequent
  steps. There is no URL, command, host window or unattended approval option.
- The scripts live outside the packaged app. The lab leaves provider schemas, production
  browser tools, approval modes and sandbox policy unchanged.

## Sources

| Source | Local use |
| --- | --- |
| [OpenAI CUA labs](https://github.com/openai/openai-cua-sample-app/tree/6dd34b40acc1d002696ccd41aaf0a1f2f2be290c/labs), MIT | 16 unmodified HTML, CSS and JS files from `labs/kanban-lab-template`, `labs/booking-lab-template` and `labs/paint-lab-template`, including the paint editor. Each Git blob matched the pinned tree. |
| [Anthropic Quickstarts image.py](https://github.com/anthropics/claude-quickstarts/blob/9089c6a3c9cee90dcc882aacad5a7b79589d890d/computer-use-best-practices/computer_use/image.py), MIT | [Image sizing](../../office-agent-desktop/scripts/computer-use/image.cjs) ports the tile count and aspect-preserving size search for the board and paint tests. The actual PNG dimensions determine the coordinate conversion. A document, viewport, scroll or scale change invalidates the observation. |

[NOTICE and license copies](../../office-agent-desktop/scripts/computer-use/NOTICE.md)
record both revisions and the extent of reuse.

## Reproduce

From `office-agent-desktop`, with the desktop and frontend dependencies and a sandbox-capable
Chromium installed, run `npm run test:browser` to build and check the existing panel.
Run `node --test scripts/computer-use.test.cjs` for the local fixtures. It uses temporary
settings, simulated consent decisions and no account. Setting `COSCRIBE_LAB_EVIDENCE`
to an existing test output directory saves four synthetic PNGs. For the manual paint
rehearsal, enable the experimental switch, run
`node scripts/computer-use.cjs --state-dir <settings-directory>` and type `YES` for one run.

## Observed results

- The desktop build, existing browser regressions and all nine lab tests passed. A separate
  check wrote the switch through Python's `PluginSwitches` in a temporary directory. The CLI
  stayed disabled by default, rejected piped confirmation when enabled and returned to
  disabled after revocation.
- In Chromium 156, the 1920 × 1200 viewport produced a 1389 × 868 observation.
  `kanban.png` shows REL-198 between REL-223 and REL-205 in Done. The test checks the
  membership and order of all three columns after the HTML5 drop.
- `booking.png` shows a local Luma Harbor Hotel confirmation. The test filters for breakfast
  and a desk, verifies five fields and checks the confirmation object, including the dates,
  synthetic guest and late-arrival request.
- `paint-observation.png` shows a check mark before saving. `paint.png` shows the restored
  draft after reload. The test compared its pixel hash with the drawing before saving
  and counted 7,747 painted pixels in this run. Stop and switch revocation after drawing
  both ended before the save step.

## Not verified

The checks do not establish live model accuracy, Windows desktop automation, native
Electron behavior or production account access. No real booking was attempted.
