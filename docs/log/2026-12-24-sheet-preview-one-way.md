# The sheet preview and charts read a workbook one way (shipped)

Why: The preview, chat charts and column widths each read number formats in their own way, and the
preview's charts ignored settings the workbook has. A failing score read "PASS", a positive amount
stood in parentheses, and a hidden value showed as a spike.

## Shipped
- One reading of number formats for the preview, chat charts and column widths: conditions such as
  `[>=80]`, the spaces of accounting formats, halves rounded as Excel rounds them, dates as dates,
  and long numbers in General as `1.23457E+12` instead of cut off.
- A chart in the sheet preview leaves out hidden rows and columns, draws an empty cell as a gap, a
  zero or a joined line, and turns reversed axes round, each as the workbook says. Its categories
  show their number format, and a bar chart starts at the bottom as in Excel.
- A column without a width has the sheet's own, which is Excel's 8.43 characters when the sheet
  names none. A wrapped cell with its own line breaks shows all of them.
- Chat charts and Doc charts keep a width for every bar. A Doc pie draws a category that is the
  whole. Small amounts no longer read as 0.
- A dashboard refuses a whole number that a page would change into another one, such as a 16-digit
  order number, and says to write it as text.

## Not verified
- The Windows desktop app, and the same files side by side in real Excel.

## Follow-ups
- A chart drawn in the chat plots every row of the range it is given, hidden rows included.
