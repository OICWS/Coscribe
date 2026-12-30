# Keep function names inside Excel formula strings unchanged (shipped)

A formula that prints a function name, for example `="XLOOKUP("`, returned
`_xlfn.XLOOKUP(`, and a literal `"FILTER("` could make a valid write fail.

## Shipped
- Preserve Excel string literals, including doubled quotes, when normalizing
  function calls. Keep the existing prefixes and spill refusals for actual calls.
- Check stored formula text and its calculated cache in a saved workbook.

## Not verified
- Native Windows Excel.

## Follow-ups
- None.
