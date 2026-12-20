# Slides panel save receipts (shipped)

A rebuild could compile successfully after changing another slide. A user needs to know which edits reached the file.

## Shipped
- Source and template edits bind the submitted objects, keep slide identities through moves and history, and compare the private package before grouped publication.
- A refused change leaves the prior build and the private draft available for recovery. A successful save returns the affected fields, related changes and anything unverified.
- Imported edits and their undo and redo carry the verified fields with the exact stored bytes.
- Before accepting the build, the panel checks the number, type and native ID of each submitted object's members. A line keeps both endpoints checked even when PowerPoint gives it a generated display name.
- A title edit keeps the same slide's chart data, embedded workbooks and speaker notes protected. Explicit chart and notes edits are checked against the submitted data on a separate in-memory slide.
- Chart bindings follow the slide’s references in drawing order, so deleting a picture can renumber relationships without permitting two charts to trade values. Native table cells are checked against the submitted rows before staging is accepted.
- Shared SVG definitions supply gradients and filters without adding a visible object. A missing picture still refuses the save without disclosing its path.
- A title edit preserves picture bytes and template logos, including pictures inherited from a layout or master. Picture replacements use the submitted assets. Copies are checked against the source slide and inserts against the submitted section.
- Section edits compare the full drawing tree, including text runs, nested SVG labels and picture and chart transforms. The projection uses the verified template’s own notes master. An icon edit checks the independently projected SVG and keeps the original slide’s picture and chart bindings.
- A copied hyperlink must keep its destination even if its relationship ID stays the same. Saving does not visit the link.
- A structural change keeps unrelated presentation settings and relationships intact, including the default text style.

## Not verified
- PowerPoint rendering after SVG conversion. The receipt marks this explicitly.

## Follow-ups
- Show the receipt on both cards in #1341 item 7.
