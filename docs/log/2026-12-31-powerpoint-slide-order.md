# Follow surviving PowerPoint slides after the list changes (partly shipped)

Hiding or inserting the first slide used to block an edit on the next one.
Reusing its old position could instead edit a replacement (#2083).

## Shipped

- The page preview and editor resolve the live PowerPoint slide ID,
  relationship and package part. Older drawing proofs include the original ID.
- A replacement can reuse all three identifiers and default shape names.
  Check the original shape ID, type and name together with its frame or
  contents. Refuse a pasted slide when all the matching evidence and more
  belong to a different page. Source edits still require the full drawing.
- A save on a matching SVG reproduces its authored page and applies the
  measured changes to its current part. It checks the complete ordered
  list, including visibility, before publication and when restoring history.
- Unbound pages, duplicate identities, stale previews and changed lists
  during a save leave the presentation and history alone. The native
  editor still refuses a potentially shifted rendering of hidden slides.

## Not verified

- Desktop PowerPoint opening these edited files without repair on Windows.

## Follow-ups

- Route the panel to each slide's editor under [decision 0105](../decisions/0105-choose-the-editor-for-each-slide.md).
