# A problem report the person reads, then saves (part 1 of #2082)

Why: a crashed window or a failed connection left the person with a log that can quote keys, chats and
file names, and no safe file to give to whoever helps them.

## Shipped
- `POST /api/problem-report` (`web/problem_report.py`, decision 0102) makes one JSON file: versions,
  each `/doctor` check's outcome, the window's error and the errors in this and the previous server
  log. It copies no text: error types, modules and scripts count only when this program has them.
- The `/doctor` card and the crash screen open it. The window shows the file and saves the same bytes.
  The person can add their own words. Nothing is sent, and making a report asks no model.
- `/doctor` checks carry a `reason`, a fixed word or an exception's type, for the report.
- Tests plant a key, a password, a chat sentence and a file name in the settings, both logs, a chat, a
  provider's answer, a failing check and the crash's stack, and find none in the file.

## Not verified
- Windows: the packaged app's log, its version text and the save dialog.

## Follow-ups
- An entry in Settings, after #2100.
- A report when the server does not start, after 49-21 changes `office-agent-desktop/src/main/`.
