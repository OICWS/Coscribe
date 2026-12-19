# Show elapsed hours in Excel previews (shipped)

The Web preview converted an Excel duration to a Python string. A shift lasting 27 hours and five minutes appeared as one day plus a clock time in both the grid and the selected value.

## Shipped

- The read-only preview counts total hours for nonnegative durations with the Excel `[h]:mm` format, including an escaped colon. The value bar still gives formulas precedence.
- The attachment regression opens the workbook before sending a message in en-US and zh-CN Chromium. It checks elapsed hours alongside clock time, a General number, a date and a percentage. Workbook bytes stay unchanged.

## Not verified

- Windows desktop and other custom duration formats.

## Follow-ups

- None for bug 15.
