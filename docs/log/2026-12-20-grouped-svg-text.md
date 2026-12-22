# Preserve grouped icons across a plain title edit (partly shipped)

A title edit used to turn the editable page into a section. Two building symbols
inside one drawing then lost their separate selection targets.

## Shipped

- For generated pages with grouped icons, prove the section text belongs to a
  plain SVG text element. Keep the SVG and persist the edited object's ID.
  A fresh read supplies the child keys for the new revision.
- Verify the new projection and use the same independent slide rebuild check,
  publication and exact undo as grouped icon operations.

## Not verified

- Desktop PowerPoint rendering and frontend drill-in.

## Follow-ups

- #1542 tracks child selection. Mixed formatting edits and rich text can still
  convert to sections. Existing opaque drawings stay atomic.
