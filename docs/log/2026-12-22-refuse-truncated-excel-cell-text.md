# Refuse Excel cell text the writer would truncate (shipped)

Why: A long note could lose its ending before the workbook was verified.
A clean change receipt did not establish that the entire requested text survived.

## Shipped
- WriteCells rejects string values longer than 32,767 characters during block
  validation, including explicit text and strings imported from CSV. It
  identifies the input cell without echoing its contents.

## Not verified
- Native Windows Excel; this guards the Python writer's string truncation.
  Shorter formulas still have their own validation and calculation rules.

## Follow-ups
- None.
