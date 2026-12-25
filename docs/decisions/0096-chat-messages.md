# 0096. Store each chat's messages once

Status: accepted (Collins, 2026-12-23, #1922).

## Context

A single turn grew the checkpoint database to about 41 GB. Trimming redundant checkpoints
bounds retained history for chats, but still writes the entire history at each step.
Scheduled tasks and workflows need their earlier checkpoints for retries.

## Decision

Web and CLI use the same LangGraph saver for all persistent threads. Each thread that
has messages gets a randomly suffixed JSONL file in the state directory's `chats/`.
A versioned header identifies the thread. Numbered lines hold readable messages or their
packed representation when JSON would lose information. A changed list is recorded as
half-open ranges, so edits, clears and rewinds preserve earlier messages.

Take the SQLite write lock before appending. Sync the file before publishing the line
index and checkpoint together in `chats/runtime_lg_checkpoints.sqlite`. Only committed
references count.
Pending writes, including tool results and approvals, stay in SQLite. Missing or damaged
references fail the read. A deletion records the file for cleanup in the same commit.

A `runtime_lg_checkpoints.sqlite` directly in the state directory is from an earlier version.
The application neither reads, converts nor deletes it (Collins, 2026-12-25: Coscribe is still
in testing, so earlier versions' chats need no support). Its chats don't appear.

## Consequences

A crash can leave unreferenced bytes. Keep them and start a fresh line after a torn write.
An older application sees none of the chats in this store.
Back up the new database and the message files together while the application is closed.
