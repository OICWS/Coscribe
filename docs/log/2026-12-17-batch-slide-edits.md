# Edit multiple slide texts or shapes in one save (shipped)

Previously each target required another tool call and another save of the
same deck.

## Shipped

EditSlideText and EditShape each take a path and an edits list encoded as a
JSON string, like EditTableCells (PPTX_DESIGN section 39). Put the slide and
single-target fields in each entry. The tools apply them in order in memory,
check the changed slides and save once. A bad entry reports its index and
leaves the existing file untouched. The result echoes each edit in order.
Single-target calls keep the same result.

## Not verified

Desktop PowerPoint rendering and live model use.
