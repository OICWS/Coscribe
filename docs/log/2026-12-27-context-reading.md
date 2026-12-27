# Keep the reading position in context details during a reply (shipped)

While someone read a long list of tools, each new usage total sent the list back to the top.
A person choosing when to compact the conversation could also lose the open menu and keyboard focus.

## Shipped

- `ContextRing.tsx` keeps the same breakdown open across ordinary usage reports.
  The ring still follows live usage. Close and reopen the details to read a fresh breakdown.
- A failed load stays visible until the reader retries by reopening the panel.
  Compaction estimates and their replacement by a measured total still refresh the breakdown.
- In the [Bug 398 reproduction](https://github.com/OICWS/Coscribe/issues/1898#issuecomment-8054152763),
  Chromium kept the expanded group and scroll position through four file reads.
  It kept focus on the same menu option. The open panel made one request instead of four.
  Reopening it fetched the final 44K total.

## Not verified

The browser runs used synthetic files and a local provider stub on Linux.
The Windows desktop app and a live provider were outside these checks.

## Follow-ups

The update frequency of the outer ring is unchanged.
