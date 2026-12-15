# Answer while a foreground delegate keeps working (shipped)

A follow-up could release the parent through #1357 but let it start a second
write to the same file while the original task was waiting to edit it.

## Shipped

- Keep the existing steer, task ID, visible background status and completion report.
  The parent can answer and read while a write-capable child it just detached runs.
- The session holds back parent file edits, downloads, execution and another
  write-capable delegate until that runner finishes. Commands do not declare a
  complete future file list. This covers the session, including previously allowed
  writes. The child retains its own approvals. A read-only child does not impose
  the restriction. Explicit Stop still cancels a foreground wait.

## Not verified

Live providers and the Windows desktop. Tests use a scripted model and fake Code server.

## Follow-ups

Short Office operation routing stays under #1196.
