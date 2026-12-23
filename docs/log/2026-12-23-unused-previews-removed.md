# Page previews nothing shows any more are removed (shipped)

Why: every page preview is saved as a new file in `state/previews`, and nothing deleted them
(S1 of "Storage" in #1341).

## Shipped
- `conversation/preview_cleanup.py`: ten minutes after the start, and then at most once a day
  however often the app starts, a preview older than 24 hours goes when nothing named it at one
  moment. That moment is one at which no record file changed; it fixes the list of stored
  checkpoints, and a run that finds one of them gone before it was read removes nothing and is
  repeated an hour later. So is one while a conversation is being copied. A new turn doesn't
  stop a run. What is read: every checkpoint and pending write kept (one at a time through the
  saver's `alist`), the replies recorded in `effects.sqlite`, every record file under the state
  folder, open approval cards and the steps of sub-agents on screen. `web/scheduler.py` starts
  it with the app's other periodic work.
- When any of these can't be read, every preview stays, and the reason is logged. The same holds
  while `runtime_lg_checkpoints.sqlite` exists and the app has another store open: the
  conversion of #1922 has to say that every conversation was copied.
- 200 chats with 5,000 previews (95 MiB database, Linux, one run): 11 seconds in the background,
  1,000 unused previews removed. The longest the event loop waited was 19 ms.

## Not verified
- Windows, and a real state folder.

## Follow-ups
- B2 of #1922: let `PreviewCleanup` run once the conversion has recorded every conversation.
