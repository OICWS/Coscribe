# Doc block saves publish with their required history (partly shipped)

A failed history write used to leave new text on disk. The editor retried an old
version and received a conflict for its own edit (#1381, stage 3).

## Shipped

- The block adapter checks original text and version. The shared commit path binds
  images, installs the snapshots and index, then replaces and verifies the Markdown.
  The route no longer appends a history entry after saving.
- Picture uploads wait for save confirmation. Document replacement retries a brief
  Windows sharing violation using the same helper as the history files.
- Failure at the index or final replacement leaves the original body and history
  usable for a retry. The losing editor keeps its draft on a concurrent change.
- Seven warm local saves of one block among 101 with a 64 KiB asset took a median
  5.01 ms, up from 3.61 ms on 108872bc. The additional 1.40 ms includes checking
  the asset bytes, recording intent and verifying the staged and installed files.

## Not verified

- Power loss, independent processes, rollback failure, packaged Windows builds
  or image-heavy documents. The conflict test ran in Chromium with the stub provider.

## Follow-ups

- Other Doc routes and restart recovery for groups remain with #1381.
