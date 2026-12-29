# Double-clicking a slide title near the top edge (shipped)

A title can have a taller hit area than its visible letters. Selecting the
title opened the formatting bar over the spot the user had clicked. The
second click hit the toolbar and failed to start text editing (#2083).

## Shipped

- Place the bar clear of both the measured letters and the saved target
  for text with fixed line breaks. The selection still follows the letters.
  Text that wraps still uses its measured lines.
- The browser test checks the lower edge of the target and double-clicks
  the original point. The two title screenshots in docs/log/screenshots
  show the result at the same zoom.

## Not verified

- Windows desktop shell.
