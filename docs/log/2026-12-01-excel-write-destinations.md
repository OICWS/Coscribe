# Protect existing Excel cells during fill-down (shipped)

## Shipped

- The overwrite check covers generated rows and compares each translated formula and Excel cell type. Date-only retries recognize the saved midnight value. A conflict names the occupied cell before the workbook is saved.
- Charts and checkbox links resolve apostrophes in quoted sheet names. Saved checkbox links use Excel's sheet quoting, and the overlap check recognizes lowercase cell addresses.
- Editing a font, alignment or border keeps unrelated formatting, including the theme font of a cell that is only made bold. Naming a new font face drops the old face's theme scheme and family. Adding a checkbox preserves the cell’s rotation and reading order.

## Verification

Seven regression cases fail on the original code. The revised tests inspect the saved chart and control parts, check the workbook bytes after a refused fill, and repeat the fill with and without explicit overwrite permission. Excel on Windows was not opened locally.
