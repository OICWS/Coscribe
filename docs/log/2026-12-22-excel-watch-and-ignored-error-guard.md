# Refuse workbook edits that lose watched cells or ignored errors (shipped)

Why: A cell edit could silently remove another sheet's Watch Window entries
or restore dismissed Excel error indicators.

## Shipped
- Compare both settings from the worksheet XML. A guarded XLSX writer refuses
  before publishing a candidate that loses them; the read-only comparison
  reports a collateral change instead of a clean receipt.

## Not verified
- Native Windows Excel display of the indicators and Watch Window.

## Follow-ups
- This is a refusal, not support for preserving these settings during writes.
