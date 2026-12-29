# A problem report when Coscribe doesn't open (part 1 of #2082) (shipped)

Why: a person whose Coscribe doesn't open can reach neither `/doctor` nor Settings, and the start-up
failure screen only named a log, which can quote keys, chats and file names.

## Shipped
- The desktop app's start-up failure screen and the server's recovery page have a "Save a problem
  report…" button. It opens a small window with the whole file, and saves those same bytes.
- The app's main process makes this report (`startUpReport.ts`, decision 0102), since the server can't.
  It has the versions, how the start ended, and the errors in the logs of this run and the one before
  it, as types and places.
- The failure screen is in Chinese when Coscribe is, and says where the log is.
- When the system refused to run the server program, the app opened no window at all. It now shows the
  failure screen.
- The desktop smoke test opens and saves the report after three real failed starts.

## Not verified
- Windows: the packaged app, and a server program that an antivirus or a policy blocks.

## Follow-ups
- The person can't add words to this report: `redact_secrets` is in the server.
- The recovery page's text is still English only; its new button is not.
