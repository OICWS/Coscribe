# Excel: new figures go into the row a sheet already has (shipped)

Why: OfficeVal dev task 091 asks to enter a delivery note into a monthly sales sheet and to add a
summary by product class. The customer on the note already had a row. The agent inserted a new
row with openpyxl's `insert_rows`, which moves cells but not the formulas that point at them, so
every subtotal and the grand total below read the wrong rows. It scored 0.

## Shipped
- `read_xlsx` adds a note to what it returns: figures for something the sheet already lists go
  into that row and column, added to what is there; `insert_rows` leaves formulas pointing at the
  old rows; existing rows, formulas and totals stay, and a new summary goes on its own sheet or
  below the data (`tools/office/xlsx/tools.py`). The tool's schema is unchanged.
- Live, DeepSeek V4.1 Flash through OpenCode Go: 091 went from 0 to 0.91 (21 of 23 points, no
  penalty). The one point missed is a per-customer total column in the summary.

## Not verified
- One run of one task; other Excel tasks were not rerun.

## Follow-ups
- None.
