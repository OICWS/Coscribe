# Share PowerPoint cell edits with local clients (partly shipped)

## Shipped

The single and batch app tools and local copy writers now use the same cell
operation. The engine resolves a unique table ID, validates the whole table
batch and records zero-based cells before writing. The app still parses inline
emphasis and owns the locked commit. The CLI and local MCP write literal text
to a fresh copy. Existing card clients keep their previous capability list.

Tests reopen the saved files and compare text, font and receipts. Damage to
another cell refuses publication and keeps the original bytes. A grouped
table remains addressable by its app path.

## Not verified

Desktop PowerPoint rendering and Windows file sharing were not exercised locally.

## Follow-ups

After the public import boundary lands, recheck on main. Geometry and picture
replacement remain separate operations under the proposed slide ownership decision.
