# Shorter Excel edits and guarded sparkline copies (partly shipped)

Simple edits spent model calls on style discovery, extra writes and scripted repairs
(#1538). The original cell edit on a rich fixture kept 46 of 47 units in the copy.

## Shipped

- The Excel skill separates small edits from authoring. The tools flag risky features
  on read, explain invalid styles, fit new columns styled after a neighbour and show
  the saved layout and formula results.
- Cell writes carry self-contained sparkline groups into the guarded copy under
  [decision 0011](../decisions/0011-workbooks-are-written-as-engine-neutral-blocks.md).
  The original stays in place. A report distinguishes recovered features from losses.
- Across 15 OpenCode Go runs, calls fell from 244 to 144 (median 16 to 9)
  and summed task time from 1,296.4 to 921.8 seconds, down 28.9%. The target was
  at most 8 and at least 40%. Both versions passed 180 checks and retained 1,047
  of 1,047 units. The final check ran on all 15 edits, up from 10 on main.

## Not verified

The SpreadsheetBench dev 20 regression gate and live desktop Excel.

## Follow-ups

#1538 remains open for the shared discovery and checking proposal.
