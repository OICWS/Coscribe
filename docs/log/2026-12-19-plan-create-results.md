# A failed task creation leaves the confirmed plan in place (shipped)

A rejected creation left its temporary step in chat and Plan, even after a reload.

## Shipped

- Only unresolved calls can add a temporary step. A failed creation has its own
  keyboard-accessible error disclosure in both conversation views.
- A successful empty task list clears current tasks and keeps completed history.

## Not verified

- Actual storage failures. Chromium replays synthetic tool events and history.

## Follow-ups

- None.
