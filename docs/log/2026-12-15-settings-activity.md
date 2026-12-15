# Review the local audit log in Settings › Activity (shipped)

The command and script settings mentioned an audit log without a way to find it (#931).

## Shipped

- Activity shows the latest decisions first, with local times, chat links where available,
  explanations and original reason codes. Expand Arguments to see what the log recorded.
  The workspace editor can show the same page without dropping its draft.
- The read-only settings route reads the log from the end. A byte cursor keeps the next
  page stable while new records arrive. Filtering by chat happens before the page limit.
  **Open the file** downloads the original log.
- The UI in [light](screenshots/2026-12-15-activity-light.png) and
  [dark](screenshots/2026-12-15-activity-dark.png) themes uses synthetic local activity.

## Not verified

- The Windows desktop download flow and the two Windows-only sandbox prompts.

## Follow-ups

- Log rotation and shared reason wording are outside this page.
