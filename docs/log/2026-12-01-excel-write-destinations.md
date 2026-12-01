# Protect existing Excel cells during fill-down (shipped)

## Shipped

- The overwrite check covers generated rows and compares each translated formula and Excel cell type. A conflict names the occupied cell before the workbook is saved.
- Charts and checkbox links resolve apostrophes in quoted sheet names. Saved checkbox links use Excel's sheet quoting, and the overlap check recognizes lowercase cell addresses.

## Verification

Five regression cases fail on the original code. The revised tests inspect the saved chart and control parts, check the workbook bytes after a refused fill, and repeat the fill with and without explicit overwrite permission. Excel on Windows was not opened locally.
