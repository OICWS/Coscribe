# Append chat messages once and check the original on import (partly shipped)

A long turn rewrote its entire message history at every step (#1922).

## Shipped
- The new saver publishes synced JSONL lines through SQLite. Import checks each checkpoint and its pending writes before advancing the cursor. The original stays in place.

## Not verified
- Windows sharing, a physically full volume and multi-GB inputs need independent acceptance.

## Follow-ups
- #1922 B2 connects both hosts. B3 removes the previous writer and its vacuum.
