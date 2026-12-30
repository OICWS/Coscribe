# Distinguish an empty text formula cache from a missing result (shipped)

A workbook computed by Coscribe can intentionally cache an empty string, for
example when the true branch of an IF returns "". The MCP sheet read reported
that this result was missing rather than present and unverified.

## Shipped
- For ambiguous string-typed formula results, check the worksheet for an
  explicitly present, empty value element. Return empty text and unverified
  only when that evidence is present. No formulas are recalculated.
- Preserve missing results, plain blank cells, errors and false values.

## Not verified
- Native Windows Excel; this change affects the standalone read-only engine.

## Follow-ups
- None.
