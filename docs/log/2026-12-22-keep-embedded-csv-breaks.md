# Keep line breaks inside CSV fields during Excel import (shipped)

Why: A multiline address or note was joined into one line when WriteCells
imported it from a CSV file.

## Shipped
- Give the CSV reader the original newlines. Quoted LF, CRLF and CR remain
  inside the cell; real record boundaries still start new rows. Both UTF-8
  and GB18030 imports use the same path.

## Not verified
- Native Windows Excel rendering of imported line breaks.

## Follow-ups
- None.
