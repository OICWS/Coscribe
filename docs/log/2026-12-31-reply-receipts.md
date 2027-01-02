# Keep chat tool receipts with the request and reply that made the call (Bug 434)

Why: a later edit could appear to succeed without running.

## Shipped
- Give each accepted chat request a server ID. Keep it in the graph checkpoint
  across approval and pass it to child tasks.
- Include the originating chat, request and checkpointed model reply in the
  receipt alongside the existing thread, tool call ID, tool and arguments.
  The existing approval decision still precedes the receipt lookup.

## Verification
- Synthetic chat tests count actual writes in later replies and after rewind.
  An approval resumed after restarting the app uses the saved reply ID once.
- Additional checks cover request identity after compaction, delayed child
  context, chat isolation and replay after reopening the receipt store.

## Not verified
- Native Windows, Office, power loss, live providers and the full file history
  acceptance cases in #2078. This change adds no file copies or restore action.
