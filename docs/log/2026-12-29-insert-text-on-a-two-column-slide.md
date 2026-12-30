# New text beside a crowded column

The second page of the Chinese Q3 report has room under the 55.4% figure.
The old search missed it. Even the leftmost position in that row crossed
the divider, so the new box covered the regional sales figures. The overlap
then kept the next edit from using the local SVG save (#2083).

## Shipped

- Keep the centre and all the previous clear positions first. If none
  fit, try both side margins before falling back to a crowded spot.
- The new box starts at (96, 635) on that 1920 × 1080 canvas. Nothing
  already on the page moves. The other 15 pages in the two model reports
  kept their original insertion positions.
- The screenshots in `docs/log/screenshots/2083-open-column-{before,after}.png`
  show the same entry in the Slides panel, including the overlap warning
  in the first view.

## Not verified

- Windows desktop shell and PowerPoint.
