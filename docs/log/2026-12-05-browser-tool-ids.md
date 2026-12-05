# The browser tools take their Claude Code style ids (shipped)

Why: #1207 step 2, the browser family after the file, Word, Excel, PowerPoint and PDF tools
(#1224, #1228, #1232, #1238, #1241); decision 0063.

## Shipped
- The 24 `browser_*` tools take the ids their titles already had (`browser_navigate` is
  `OpenPage`, `browser_snapshot` `ReadPage`, `browser_click` `Click`, `browser_type` `Type`,
  `browser_evaluate` `RunPageScript`, ...). Every old id is in `RENAMED`. The desktop app's
  browser commands (`click`, `snapshot`, ...) are unchanged; only the tool names in its error
  messages are.
- What asked "is this a browser step" by the `browser_` prefix now asks
  `tool_titles.is_browser_tool` (the workflow engine, healing, permissions, parallel lanes,
  solidifying and test runs), or `originalToolId(...)` in the UI (the workflow canvas, plain
  steps, the "Browsing" status, the workflow editor's irreversible-step check). Solidifying reads
  a recorded call by its current id, so a conversation recorded before the rename still names
  its elements.
- The coordinator's prompt, skills, docstrings, the approval probes and the workflow eval
  sites name the new ids.

## Not verified
- On Windows, and the desktop app's browser panel with a real page: the change there is only
  error message text. A real model run with the new names.

## Follow-ups
- The web and remaining families, in `docs/plan.md`.
