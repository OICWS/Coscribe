# The checkpoint database stays bounded during a turn and stops writing on a nearly full disk (shipped)

Why: Bug 51 (#1609). One long task grew `runtime_lg_checkpoints.sqlite` to about 41 GB, with
about 1,800 checkpoints from that one turn, and filled the disk. #1785 trimmed only after a
turn ended and never shrank the file. Collins made it the top priority on 2026-12-23 (#1341).

## Shipped
- `runtime_lg/checkpoint_store.py`: `BoundedSqliteSaver` drops a chat's superseded checkpoint
  (and its writes) as soon as two newer ones exist, so a turn keeps the latest checkpoint, its
  parent and the last one before each removal. A 60-call turn (120 steps) peaked at 4
  checkpoint rows, against about 120 before. Scheduled runs and workflow step graphs are never
  pruned, because they retry from older checkpoints; a workflow's agent step (its
  `workflow-agent-` thread) is trimmed at start like a chat, keeping its latest checkpoint,
  parent and pending writes.
- Low space: a chat turn doesn't start with less than 1 GB free on the database's disk; a
  running chat is stopped through Stop below 512 MB, with a message saying how much is free.
  Other runs fail their next checkpoint below 512 MB; a task's result is still recorded down to
  128 MB, below which nothing is written. Turns write their checkpoints synchronously, so a
  refused checkpoint ends the run before another tool acts, and the finished results stay in
  its state. The check samples free space before each write; it is not a hard quota, so one
  write can still pass the line.
- Shrinking grown files: on start the app trims every stored chat in the background. When the
  file is opened and at least 256 MB and more than half of it is free pages, an in-place
  `VACUUM` shrinks it. It is one SQLite transaction, so other connections are locked out and an
  interruption leaves the old file whole. Skipped without room for twice the live data plus
  1 GB, or while any other connection has the file open: the vacuum runs out of WAL mode,
  which SQLite allows only to a lone connection, so no reader can make the file grow. The WAL
  is capped at 64 MB.
- The full trim now keeps the latest checkpoint's parent too, and reads one checkpoint at a
  time.

## Not verified
- The maintainer's 41 GB database, and Windows disk and file-lock behaviour. CI's Windows job
  runs the same tests.
- A real 1,800-step turn; the tests use 120 steps with 8 KiB results.

## Follow-ups
- The structural fix in Bug 51: append-only JSONL events and payload references instead of
  full-state snapshots (Collins approved the direction on 2026-12-23).
- A grown file shrinks only at the second start: the first trims it, the next compacts it.
