# Store chat and run messages as JSONL in both hosts (shipped)

One copy of each message avoids rewriting a growing history at every step (#1922).

## Shipped

- Web and CLI import and verify on first open, including scheduled and workflow checkpoints.
  See [decision 0096](../decisions/0096-chat-messages.md). Back up the entire state directory
  with the application closed. The original database still contains chats deleted after import.
- Before suggesting a file for the Recycle Bin, scan committed lines in other chats and pending
  writes, including messages from before a clear or edit. Keep the file on a failed check.

## Synthetic comparison

Linux cloud runner, Python 3.11, LangGraph 1.3.3, main at e186516b. The #1922 stage A fixture
adds a Read call and 256-character result per step. It saves the pending writes and checkpoint,
trims superseded chat steps and verifies all 3,602 messages after reopening in a fresh process.

| 1,801 steps, one run each | Written MiB | Peak MiB | Closed MiB | ms/step | Reopen ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Main | 1,865.33 | 8.88 | 3.71 | 16.77 | 103 |
| JSONL | 83.52 | 5.63 | 1.64 | 10.61 | 184 |

Written counts bytes passed to write calls (Linux /proc/self/io wchar). The kernel separately
charged 1,887 and 112 MiB to write_bytes, including dirty blocks. Peak sums allocated blocks
sampled every millisecond, including the WAL, shared memory and chat file.

Listing 200 short chats (one question and reply each) took 141 ms on main and 224 ms here,
medians of five passes through thread_ids, read and preview. The saver reuses a connection,
but each chat now needs a file open and an index lookup. Reopening a long history also verifies
a digest and decodes JSON for each line. These timings vary with load.

## Not verified

- Windows file sharing, a full volume, multi-GB originals and the packaged desktop app.

## Follow-ups

- #1922 B3 removes the inactive full-history saver and compaction of the original database.
