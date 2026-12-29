# Retry a busy chat checkpoint write lock once (shipped)

Why: Bug 426 in #2065. Two processes can compete for the same SQLite write
lock while a message file is synced. A Windows merge candidate failed when
the second writer's existing busy wait was exhausted. The failure happened
before the message file was touched; the exact lock holder in that run is
not established.

## Shipped

- Retry once only if `BEGIN IMMEDIATE` returns SQLite BUSY, before any
  message-file append or checkpoint write. The second failure still raises
  its original SQLite error. No SQLite default timeout changes.
- The retry waits asynchronously, checks the disk reserve again and cannot
  replay a partially committed transaction. Cancellation waits for the
  current attempt as before and does not start another acquisition. A
  failed acquisition clears cached message-index state before another try.
- The decision 0096 lock, append, sync, index and checkpoint commit order
  remains the same. Tests hold a real second process at file sync and check
  recovery, persistent contention, cancellation and that an error after
  append is never retried.

## Not verified

- Windows: the native Windows contention path needs the normal candidate CI;
  the local two-process and cancellation tests use synthetic Linux data.
