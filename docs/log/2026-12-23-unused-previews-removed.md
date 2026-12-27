# Page previews nothing shows any more are removed (shipped)

Why: every page preview is saved as a new file in `state/previews`, and nothing deleted them
(S1 of "Storage" in #1341).

## Shipped
- `conversation/preview_cleanup.py`: ten minutes after the start, and then at most once a day
  however often the app starts, a preview older than 24 hours goes when nothing names it. What is
  read: every checkpoint and pending write kept (one at a time through the saver's `alist`), the
  replies recorded in `effects.sqlite`, every record file under the state folder, open approval
  cards and the steps of sub-agents on screen. `web/scheduler.py` starts it with the app's other
  periodic work.
- Unnamed pictures are first moved to `previews/removing`. Ten seconds later they are deleted, only if no record was
  written since before the reading began, no turn is at work and no conversation is being copied;
  no conversation is saved between that check and the deletion. Otherwise they go back and the
  run is repeated an hour later. A picture left there by a stopped app goes back at the start.
- When any of these can't be read, every preview stays, and the reason is logged. The same holds
  while `runtime_lg_checkpoints.sqlite` exists and the app has another store open: the
  conversion of #1922 has to say that every conversation was copied.
- 200 chats with 5,000 previews (95 MiB database, Linux, one run): 21 seconds in the background,
  1,000 unused previews removed. The longest the event loop waited was 6 ms.

## Not verified
- Windows, and a real state folder.

## Follow-ups
- B2 of #1922: let `PreviewCleanup` run once the conversion has recorded every conversation.
