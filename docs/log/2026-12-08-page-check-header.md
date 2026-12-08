# The page check no longer takes a page's first line for a header (shipped)

Why: found while checking #1291 part 3 live. In a Word file whose pages each started with a line of
the same shape ("Line 53 of the report.", digits aside), a last page holding only one such line was
reported empty: that line lies in the top 12% band, so it counted as a header repeated on most
pages.

## Shipped
- A line counts as part of a header or footer only when its whole block lies in the band. A block
  is a run of lines no more than 1.5 times the page's usual line gap apart, and a descender's lower
  bottom does not split a line (`_in_margin` in `tools/_page_check.py`). A body's first line runs
  on into the body, so it is body; a header, a footer, a page number or a three-line letterhead
  stands apart, so it is still left out.

Checked with LibreOffice on two Word files. A 79-line list now reports its short last page, where
it used to report an empty page. A file with a header, a footer and an empty page still reports
that page as empty.

## Not verified
- With Microsoft Word's own PDFs on Windows; a header that runs on into the body at body spacing
  would now count as body.
