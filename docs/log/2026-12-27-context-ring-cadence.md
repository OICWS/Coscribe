# Keep the context ring steady during a reply

The capacity ring now groups closely spaced usage samples during an active turn.
It uses the latest measured sample, and shows the current value immediately when
the turn ends, the conversation or capacity changes, or the details open.
Compaction estimates and confirmed measurements remain distinct. Reading the
details preserves the existing snapshot, expanded groups and menu focus. No
polling, manual refresh control, or extra request is added.
The ring and its tests now belong to the sessions feature alongside its usage
detail panel, with the ring exposed through the existing feature interface.

## Verified
- Synthetic usage bursts in the focused component tests, including the final
  sample, a conversation switch, and reopening the details.

## Not verified
- Windows and live provider traffic.
