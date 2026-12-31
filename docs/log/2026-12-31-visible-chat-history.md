# Keep reopened chat history consistent after a rewind (Bug 432)

Why: opening an older page should respect edits and rewinds even after
automatic compaction.

## Shipped
- Chat paging now tracks the message IDs seen throughout each compacted
  interval, matching the rule used by chat search. The existing workspace
  filter and page size stay in place.

## Verification
- A synthetic chat reopened through the WebSocket shows the surviving turns
  in order. The new assertion failed before the fix and passed afterward.
- Local tests covered paging across multiple compactions, clearing a chat,
  deleting a thread and matching visible search results.

## Not verified
- Browser rendering, the full frontend and backend suites, and native Windows.
