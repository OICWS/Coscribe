# Use document-wide context for Word replacements (shipped)

When the same time appeared in a paragraph, a table and another paragraph, each paragraph could fall back to its own match even though only one had the requested context.

## Shipped

- ReplaceDocumentText counts individual occurrences across the accepted text, excluding generated table-of-contents entries. It uses a single contextual match or falls back to a globally unique occurrence.
- The shift checklist regression reopens the result and checks the receiving time, dispatch paragraph, table, headers, section settings and unchanged original.

## Not verified

- Rendering in desktop Word on Windows.

## Follow-ups

- None for bug 42 in #1609.
