# Charts and column widths as real Office shows them

Item V10 of #1341 (batch 47), bugs 392 to 397 in #1898. Found in the pages that Word, Excel and
PowerPoint 16 exported from 60 results of the edit tools; the schema check can't see them.

## Shipped
- The title, the axis titles and the legend of a chart that `WriteCells` adds have their own
  place. Excel laid them over the plot, because the file did not say (392).
- A pie of pie or bar of pie keeps at least one slice in its main pie: with three rows or fewer
  the default split is smaller, and a `split` that takes every slice is refused, as is one with
  a single row (393).
- `AddSlideChart` adds a legend to a pie and to a chart with two or more series (394).
- A column is widened, and a number that prints as `###` is reported, by the size and weight of
  the font and the indent of the cell too, not only by its value and number format (395).
- A line chart that `WriteCells` adds goes straight from point to point; Excel bent it, because
  the file did not say (396).
- In a chart that `WriteCells`, `AddDocumentChart` or `AddSlideChart` adds, the category names stand
  at the low edge of the plot, clear of negative bars (397). `BuildPresentation` leaves the place to
  the page's author, as its skill says.

A chart that is already in a file is left as it is.

A second run opened new files with these changes in Excel and PowerPoint 16: titles, legends, pies
and numbers are right there.

## Not verified
- In real Office: the category names at the low edge.
- In real Excel: the straight lines, and the extra room for a centred header with an indent, whose
  first letter was still cut in the second run. LibreOffice shows both right.
