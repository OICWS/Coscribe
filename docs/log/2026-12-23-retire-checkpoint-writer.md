# Retire the full-history writer and original database vacuum (shipped)

Once both hosts use the same saver, only the first-start import needs the original (#1922).

## Shipped
- Removed the legacy opener and vacuum. Checkpoint writes require the indexed saver.
- A bounded chat retires superseded rows in the same SQLite transaction as its new checkpoint.
  A failed append or a failed trim preserves the previous recovery points and pending writes.
- Workflow children skip per-turn pruning as they do during startup.

## Measurements

Replaying the [same synthetic fixture](2026-12-23-use-chat-store.md) with trimming inside the
commit wrote 69.21 MiB in 1,801 steps (90.38 MiB charged to dirty blocks). Peak was 5.63 MiB,
closed size 1.64 MiB and time 10.48 ms/step against 17.70 on main at e186516b. All 3,602
messages matched. One fresh-process read took 243 ms against 95. In five warm runs, median
open and read took 107 ms against 71. Listing 200 previews took 279 ms against 146.
Opening each file, checking the index and digest, and decoding each message cost read time.

## Not verified
- Windows sharing, volume exhaustion, a multi-GB source and the packaged app.

## Follow-ups
- Independent acceptance in #1922. The original remains until its owner removes it.
