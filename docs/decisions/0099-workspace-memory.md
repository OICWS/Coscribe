# 0099. Keep project references separate from permissions

Status: proposed. Extends 0044 for optional automatic notes. The instructions and acceptance
flow in 0044 remain available.

## Context

Project notes should be usable across conversations without sharing all history with
the model. An editable Markdown document can also arrive from an untrusted colleague.

## Decision

- Use the primary workspace folder's `.coscribe/memory/MEMORY.md` and topic Markdown files.
  Keep existing global and folder instructions where they are. Store the goal, opt-in,
  approved revisions and replay markers in private state keyed by folder identity.
- Automatic capture defaults to off. Record only short, explicit preference statements from
  completed interactive turns. A repeated statement cannot restore a removed note.
- At each applicable model call check access and the approved bytes again. Send the index
  and relevant topics as reference material in that request. Keep them out of checkpoints.
  To resume a pending approval, tag the original message with the folder identity and
  length of the user's text. Re-select notes from that text after reconnecting.
  Conversation history can still include the original user message and model replies.
- Manage files through checked saves. Direct file tools cannot write the managed notes.
  To shorten the 16 KiB index, copy complete labelled historical records first and verify
  them before committing any index change. Preserve instructions and existing links.
- Workspace permission decisions continue to use reviewed settings. No note can grant access.

## Consequences

Sharing a directory shares its files. Approval and automatic recording remain local.
An external edit requires fresh review. Previously sent content cannot be retracted.
A topic needs a matching name or supported topic keyword. Automatic recording is conservative.
