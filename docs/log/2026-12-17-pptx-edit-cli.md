# Inspect and edit from the PowerPoint wheel (#1261 E3)

## Shipped

The standalone command lists native targets and applies a batch against the inspected
revision. It publishes only a new copy. The wheel test edits and reopens that copy, refuses
a stale base and protects existing output bytes. It runs in the Windows and Linux matrix.

## Not verified

Windows locally and desktop PowerPoint. Publishing needs hard-link support.

## Follow-ups

E4 covers the local MCP tools and plugin after E3 merges.
