# Check same-name report proposals across a chat restart (#1264)

## Shipped

Two chats can propose `report.md` through the existing manual Write approval. The pending arguments survive in each chat’s private checkpoint. This regression test covers that shipped path without introducing a second draft store.

## Checked

Two chat tests passed and Ruff passed. Both chats proposed distinct UTF-8 reports before any shared file existed. Only A was approved. After reopening the app and SQLite store with no model responses, B received its original arguments and the shared bytes still matched A exactly, including native line endings.

## Not verified

Other output tools, auto-approval and recovery after an explicit discard.

## Follow-ups

None.
