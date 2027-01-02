# Earlier file copies for ordinary saves (49-12a, partly shipped)

Why: a completed tool call alone cannot establish which file version it replaced.

## Upstream
- LangGraph's SQLite checkpointer (langgraph-checkpoint-sqlite 3.2.0, MIT)
  stores graph channels and pending writes by checkpoint and task. Reuse those
  channels for the request and reply. They do not record the bytes at file
  publication, and graph pruning and file retention have different lifetimes.
  Use a separate bounded SQLite database and Coscribe's existing save helper.

## Shipped
- Keep earlier bytes with a digest, chat and request in private local storage.
  Children retain their originating request. Record publication separately from
  tool completion. Even a matching readback is at most “kept, not proven”.
- Keep the ordinary publisher and its conflict checks. If copying fails,
  allow the normal write and report the uncovered output and reason.
  Companion writes and rollback do not establish primary output coverage.
- On restart, check unfinished publications under the file reservation with
  current read rules. A missing or unreadable result stays uncertain. A busy
  reservation keeps the record pending. No file is restored.
- Keep copies and database side files in one private folder. Workspace tools,
  browsing, previews and attachments exclude it. Scripts, commands, the code
  agent and connectors can open files themselves. An isolated script cannot
  reach the folder outside its permitted roots. Without isolation it can.
- Check for active work before deletion. A committed deletion leaves a
  generation-specific cleanup receipt in the same transaction. Startup retries
  cleanup before starting chats or scheduled runs, without repeating any file
  removal. Registration transfer requires a matching entry and current access.
- Storage shows verified copy bytes separately. Delete the conversation or
  clear eligible copies in Storage. SQLite overwrites deleted cells, truncates
  the WAL and returns unused pages. This gives no guarantee about backups or
  storage device internals. Eligible inactive chains expire on access after 30 days or
  sooner for space. Active and unfinished work stays protected. The database
  is capped at 5 GB with a 1 GB free-space safeguard. Transient rollback
  journals also need space. The displayed byte count excludes database
  overhead and temporary files.
- Copy verification, durable publication records and readback add latency,
  especially for short text and PDF saves. The checks keep an interrupted
  write distinguishable from a completed tool call.
- The writer inventory distinguishes eligible ordinary writes from excluded
  operations. Scripts, moves, deletions and conversions remain separate.

## Not verified
- Actual displacement during an external save, physical network or removable
  volumes, native Windows and Office behavior, sync clients and power loss.
- Six eligible writers have direct file integrity checks. Eligibility alone
  provides no proof for every writer or every output of a request.

## Windows acceptance check
- Use the existing replacement helper on synthetic files. Measure three
  complete replacements, then interrupt 64 disposable children at random
  offsets. Inspect the original name before any restart. Require complete
  old or new bytes every time. Report counts before native call entry,
  between entry and return, and after return. The JSON summary includes file
  outcomes by phase (old, new, missing, partial). These markers cannot pinpoint
  the internal filesystem transition. Missing phase coverage is inconclusive.
- Native execution is pending the regular Windows CI run. A missing name or
  partial file is a current-save defect. No replacement method changes here.
