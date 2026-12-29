# Restore the exact SVG edit beside a section on redo (shipped)

An SVG slide can have a neighbour saved as an HTML section. Redo rebuilt
the same PowerPoint parts with new ZIP timestamps on these decks (#2083).

## Shipped

- Keep the ZIP timestamps, workbook dates and archive digest of the local
  SVG edit with its undo state. They stay private until the candidate
  passes the package, revision and asset checks.
- Restoring the timestamps still requires a matching archive digest.
  The tests change the clock between the save and redo, with a section
  on either side of the edited slide, and exercise Undo my edits as well.

## Not verified

- Office on Windows with these mixed-source decks.
