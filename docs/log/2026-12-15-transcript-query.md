# One transcript with tool outcomes (shipped)

The sidebar and the conversation used different ways of reading the same checkpoint.

## Shipped

- `CheckpointConversations` reads a saved checkpoint or the live graph snapshot. Replay,
  Markdown export and workflow drafting share the ordered entries. A tool result stays
  with its call, including its error flag. A paused call has no result.
- The sidebar only needs a preview. Reading a different conversation still returns
  user and assistant text alone. Paging and mutations keep their continuation checks.
- The tests compare both sources with the previous replay on plain, paused, compacted
  and legacy messages. A missing checkpoint and a failed read remain distinguishable.

## Not verified

No provider or historical customer database was used.

## Follow-ups

Attachment references and deletion remain separate steps under #1384.
