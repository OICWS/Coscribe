# Preserve chat message IDs when history shifts (shipped)

LangChain can treat two messages with the same text and different generated IDs
as equal. After a tool result was inserted, the chat store could reuse the line
from the old position and save the second ID twice. Reopening the chat kept
that mistake.

## Shipped

- The chat store checks the message type and exact ID before comparing the
  payload for cache reuse and serialization. A content edit with the same ID
  still writes a new line. The file format and checkpoint schema stay the same.
- Regression tests check generated and supplied IDs through tool result repair,
  restoring an earlier sequence, reopening the store and reading a saved page.
  A separate test simulates a decoder returning a different ID.

## Not verified

- The Windows file sharing test requires Windows. The checks used synthetic
  histories on Linux. The fix leaves existing checkpoints untouched and cannot
  infer a missing ID from a previously saved duplicate.

## Follow-ups

- #1341 tracks edit and rewind targeting by ID and reconnect paging separately.
