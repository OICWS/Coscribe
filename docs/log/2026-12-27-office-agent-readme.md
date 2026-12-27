# Chat backups, model choices, context usage and slide edits in the README (shipped)

The [office-agent README](../../office-agent/README.md) pointed to a single file
for chat history and described older behaviour when reopening or editing work.

## Shipped

- Documented how to back up the chat database and message files together
  after all Coscribe processes using that state directory have stopped
  ([decision 0096](../decisions/0096-chat-messages.md)).
- Explained when a thread restores its model and effort and when it tries the default.
- Distinguished the live context ring from the open breakdown and explained
  when compaction refreshes it.
- Clarified which panel edits can keep a slide's SVG source
  ([0082](../decisions/0082-generated-icons-keep-their-svg-owner.md)).

## Not verified

- No manual backup restore or desktop session was run for this documentation change.

## Follow-ups

- None.
