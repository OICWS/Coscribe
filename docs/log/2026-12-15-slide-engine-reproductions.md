# Delete and undo on a template and save a mixed full-HD deck (shipped)

A safe refusal in #1361 prevented data loss but still blocked these operations.

## Shipped

- Template builds fingerprint the exact input and remember its relative location.
  Delete and history rebuild from a matching in-scope copy. Changed or unavailable
  templates and unverified older builds still block the operation. Section editing
  of template pages stays disabled.
- A 1920 × 1080 SVG alongside sections uses the section scale during conversion.
  The source stays untouched. Incompatible aspect ratios still block publication.
- The other two #1359 reproductions already pass with #1361's staged checks.
  The tests cover a photo moved after opening the editor and a failed first build.

## Not verified

Windows PowerPoint rendering and real sharing locks.

## Follow-ups

The separate process-exit work is in #1427. Other template edits stay under #1359.
