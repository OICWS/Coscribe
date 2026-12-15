# Private Slides drafts across restarts

## Shipped

Slides uses the Doc draft database and sequence fences. Text and table input is captured
before leaving the field. Page source edits and imported text changes keep their base version.
Only the reply to a successful save clears that edit. Reopening offers a choice. A changed
version offers a plain text copy of the section or object text. Applying always uses the
existing revision-checked save, never a forced write.

## Not verified

A process killed before a private PUT reaches the server cannot recover that input.
Native picture uploads, deck history and arranging slides are separate operations.

## Follow-ups

The document lifecycle plan remains in #1381.
