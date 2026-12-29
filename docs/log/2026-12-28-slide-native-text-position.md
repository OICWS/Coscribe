# Keep the typing position close to the PowerPoint preview (shipped)

At 25% zoom an imported title could move one pixel vertically on entering
the editor. A substitute font also made the wrapped text 23 pixels wider
than the Office preview, even when the line broke at the right word (#2083).

## Shipped

- The native text editor compensates for the browser clipping a negative
  inset on centred text. It accounts for either edge when the font changes.
- The existing PDF preview supplies the longest visible line as a fraction
  of its box when the full text matches and there is one rectangle per line.
  No width is inferred from ambiguous or overlapping lines.
- The editor compensates for a wide substitute only while the original
  text is visible. Changed text flows in the full box. This adjustment
  never goes into the file, the draft or the typing history.
- The browser test also checks the width of the single-line title in both
  themes. The existing checks of the baseline, line widths, wrap position
  and untouched presentation still apply.

## Not verified

- Installed Windows fonts and desktop PowerPoint in #2024.

## Follow-ups

- #2083 covers the same editing controls for a file with generated pages.
