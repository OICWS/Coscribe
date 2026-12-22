# Refuse PDF title or subject edits that would disagree with XMP (shipped)

Why: An edit could update the PDF Info dictionary while readers of its XMP packet still saw a different document title or subject (bug 67 in #1609).

## Shipped
- `EditPdf` checks a requested title or subject against existing document-level Dublin Core properties. If the XMP value differs or cannot be checked, the edit is refused before publication. An Info-only edit, or one unrelated to the XMP field, still works and does not rewrite the packet.

## Not verified
- Windows desktop PDF readers.

## Follow-ups
- Editing the XMP packet itself is not supported by this change.
