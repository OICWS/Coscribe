# The top-level docs catch up with the work merged on 12-07 to 12-10 (shipped)

Why: the recurring docs check. The living documents were checked against what merged after #1283
(CheckDocument, CompareDocuments, SendUserFile, Monitor, TaskStop, PushNotification,
EnterPlanMode, WaitForMcpServers, Edit on Word files, ReviewWork's findings, the app-data
override, the Codex review gate).

## Shipped
- `office-agent/README.md`: `Edit` and `MultiEdit` change a Word file's paragraphs in place; a
  "Checking and handing over" entry for `CheckDocument`, `CompareDocuments` and `SendUserFile`;
  `Monitor` and `TaskStop` for background tasks; `EnterPlanMode` under Plan mode;
  `PushNotification` under Notifications; `WaitForMcpServers` under MCP servers; ReviewWork's
  findings in CheckDocument's shape. The `.env` fallback named `cli.py`'s `_dotenv_path`, which is
  `runtime/dotenv_file.py`'s `dotenv_path` (and `COSCRIBE_APP_DATA_DIR` overrides the folder).
- `ARCHITECTURE.md`: the model can turn Plan mode on itself; `CheckDocument` beside ReviewWork.
- `docs/plan.md`: "Last reviewed" was 2026-11-22. Lines that said "in review" for work that has
  merged (#1073, #1082, the save-login offer of #1217, #1188's sessions and run files, the Code
  command failure limit of #1196) now say what is left to verify. The "Later" item on a second
  model family reviewing invariant paths is gone (Codex does, `2026-12-08-codex-review-gate.md`),
  and the Settings item no longer says Bypass mode does not exist (decision 0062).

## Not verified
- Nothing to run; wording checked against `tool_titles.py`, `runtime/dotenv_file.py`,
  `runtime_lg/review_report.py`, `runtime_lg/subagents.py`, the Settings components and the
  merged pull requests.
