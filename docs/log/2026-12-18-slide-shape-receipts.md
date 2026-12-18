# PowerPoint slide and shape edit receipts (shipped)

Ten tools could save changes to the open deck before checking what else
the writer had changed.

## Shipped
- DeleteSlide, DuplicateSlide and MoveSlide bind the slide list to a
  `DeckEdit`. Surviving slides keep their package names, even across a
  deletion followed by duplication.
- AddShape, DeleteShape, CopyShapeFormat, AddFormula, MergeTableCells,
  AddSlideChart and AddLink bind the selected shapes on their slides.
  The scope accounts for equation markup, link targets, a chart's
  embedded workbook and the caption box that makes room for a chart.
- Each tool compares staged bytes with the edit plan and the original,
  rechecks the source through `SingleFileCommit`, then returns requested
  changes, allowed consequences and an empty collateral list on success.
  A refused save leaves the file on disk intact.

## Not verified
- Manual review in PowerPoint on Windows.

## Follow-ups
- The remaining PowerPoint writers are item 2 of #1341 batch 36 under #1381.
