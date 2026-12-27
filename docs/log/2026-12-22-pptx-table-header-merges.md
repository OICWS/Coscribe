# Keep merged cells when switching off a slide table's header (shipped)

Why: switching off Header row removed the first row's horizontal and vertical spans.
A valid merged table could then fail to save because its row widths no longer matched.

## Shipped
- Changing a header cell into a body cell preserves its colspan and rowspan. The header's
  colors still change; the cell's contents and non-color formatting stay intact.

## Not verified
- Native Windows PowerPoint was not tested.

## Follow-ups
- None.
