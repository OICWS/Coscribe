# Conversation checkpoints stop growing with the square of their length (shipped)

Why: Bug 51 (dots, #1609). Every LangGraph checkpoint stores the whole message list, and the
app kept every step of every conversation in `runtime_lg_checkpoints.sqlite`. Sixteen turns
with 8 KiB tool results stored about 1.1 MB for 134 KB of history; a long chat grows the shared
database without bound.

## Shipped
- `CheckpointConversations.prune` (`runtime_lg/checkpoints.py`) deletes a conversation's
  checkpoints whose message IDs all appear in the next checkpoint, with their writes. It keeps
  the latest checkpoint (an open approval resumes from it) and the last checkpoint before each
  removal (/compact, automatic compaction, /clear, edit, rewind), which is what paging back
  reads. Only the root namespace of the one thread is touched.
- A conversation prunes in the background (`CheckpointUpkeep` in `conversation/history.py`) each time a turn lets go of the turn lock. Scheduled
  and workflow run threads (`scheduled-…`) are never pruned: they retry from older checkpoints.
- Measured in `tests/test_checkpoint_pruning.py`: 16 turns of 8 KiB results store under twice
  the latest checkpoint's size (was over six times); a web chat of five turns and a compact
  keeps 3 checkpoints instead of 41, and "load older" still shows the compacted epoch.

## Not verified
- A real user's long database on Windows. Old conversations shrink only when they get a new
  turn, and SQLite reuses the freed pages rather than shrinking the file.

## Follow-ups
- Reclaim the file size of databases that already grew (an offline `VACUUM` with a free-space
  check and a backup), and a read-only size readout in diagnostics.
