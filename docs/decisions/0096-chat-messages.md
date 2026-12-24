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

On first startup, lock the original `runtime_lg_checkpoints.sqlite` in the state directory
against writers. It stays outside `chats/`.
Copy the retained checkpoints and verify each one with its pending writes before advancing
a durable cursor. Log unreadable threads and leave them in the original. Keep that database
in place until its owner removes it. The conversion never runs again after completion.

## Consequences

A crash can leave unreferenced bytes. Keep them and start a fresh line after a torn write.
An older application sees only the original state, including chats deleted since conversion.
Back up the new database and the message files together while the application is closed.
