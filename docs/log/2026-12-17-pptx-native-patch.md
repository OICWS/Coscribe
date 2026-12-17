# Imported PowerPoint edits use coscribe-pptx (shipped)

## Shipped

The Slides card and Python callers now use the same in-memory batch for plain text,
fill, deletion and picture insertion (#1261 E2). The caller receives the new revision,
affected IDs and changed package members. The app still handles file locks, final
revision checks, publication and owner-specific undo. The Windows Slides job also
runs the imported-deck specs on changes to this path.

## Not verified

Live PowerPoint.

## Follow-ups

The CLI and MCP adapters remain in #1261.
