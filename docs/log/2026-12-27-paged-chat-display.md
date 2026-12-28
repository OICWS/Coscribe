# Load older chat messages on scroll

Long text conversations sent every saved message to the chat panel on each
open or reconnect. That left the panel to render a large backlog before the
reader could work with the latest replies.

## Shipped

- The chat panel requests the newest complete turns in eligible saved text
  conversations. Scrolling up fetches earlier turns and keeps the reader's
  place. Find explains when it searches only loaded messages.
- The reader uses existing line positions and verifies each page against the
  saved checkpoint and the conversation visible to the current view. Older
  stores and conversations that cannot use this path keep their full replay.
  Plans, tools, file controls and compacted history retain their prior paths.
- The model and export still receive the complete history available to them.
  Messages retain their saved identities for edits and rewinds.
- In a synthetic 1,000-turn text conversation the initial history event fell
  from 87,873 to 1,901 UTF-8 bytes before framing. The next page read 40
  records (7,970 bytes). These figures depend on message content.

## Limits

Reconnect still performs the full recovery and identity checks. The same
example read 6,040 JSONL records at open instead of 6,000, including the
additional display page. This change makes no claim about faster recovery.
Author checks used a local scripted model and Linux Chromium. Real providers
and the Windows desktop were outside this check.
