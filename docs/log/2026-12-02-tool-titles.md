# One table of tool titles, apart from the ids the model calls (shipped)

Why: #1197. The name a person read for a tool came from several places: the workflow editor and
task panel spelled the id out word by word ("Read xlsx"), the activity list had its own phrases,
and a tool exported in a plugin would have needed a third. Collins chose (2026-12-02) to keep the
ids, which providers cache and saved workflows, approval rules and plugins name, and to give each
built-in tool one title.

## Shipped
- `office-agent/src/coscribe/tool_titles.py`: `TOOL_TITLES` gives all 162 built-in tools (the browser's included) a short
  title in sentence case ("Read spreadsheet", "Find files", "Delegate to Code"); `tool_title`
  spells out any other id (a connector's) the way the UI already did.
- `/api/tools` returns each tool's `title`. The UI's `toolLabel` (workflow editor, task panel,
  folder rules, step summaries) reads a generated copy, `frontend/src/lib/toolTitles.gen.ts`,
  written by `scripts/gen_tool_titles_ts.py`; `check.sh` fails when it is stale.
- A test fails when a tool the agent registers has no title.
- `toolLabel` no longer turns an id word such as `toString` into a built-in function's source.

## Not verified
- On Windows (no platform-specific code).

## Follow-ups
- A plugin built from the deck engine sets each exported tool's MCP `title` from this table.
- The rest of #1197, in order, in `docs/plan.md`.
