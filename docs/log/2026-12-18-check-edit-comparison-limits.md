# Clarify what a clean check_edit receipt establishes (shipped)

Why: During the [live MCP client check](https://github.com/OICWS/Coscribe/issues/1275#issuecomment-7850065183),
a model described the two decks as identical apart from the title.

## Shipped
- The standalone MCP tool description and README explain that the engine
  compares only fields it models. A clean receipt cannot prove file identity.
- The stdio test checks the description from `tools/list` against the package's
  snapshot and verifies that the README contains the same limit.

## Not verified
- Whether a live model follows the guidance.

## Follow-ups
- Publication and verification after release remain with #1275.
