# Keep inherited Excel widths during edits (#1341 item 6)

Adding the Orders rule alone on main kept the ordinary A and D defaults.
An outlined column with no width did change. openpyxl loaded it at 13 and
saved that value as a custom width. Check the original column records before
applying edits so an inherited width stays inherited and an explicit 13 stays
explicit. WriteCells can still widen the column that received a large number.

## Checked

The saved XML comparison failed on main for the outlined column. The width
and block suites now pass, including the conditional rule and a subsequent
write to D only.

## Not verified

No live model or desktop Excel run. The original run's two width-10 records
could not be attributed to the conditional operation alone.
