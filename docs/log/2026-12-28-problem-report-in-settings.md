# The problem report is in Settings too (part 1 of #2082)

Why: a person whose window works but whose Coscribe misbehaves looks in Settings, not for `/doctor`.

## Shipped
- Settings › General ends with a Help section that opens the problem report (decision 0102). It looks at
  this computer again first. Settings search finds it by words such as "crash" or "log".

## Not verified
- Windows: the row in the desktop app.

## Follow-ups
- A report when the server does not start, after 49-21 changes `office-agent-desktop/src/main/`.
