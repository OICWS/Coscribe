# Keep the slide's proportions in a downloaded PNG (shipped)

Why: downloading a 4:3 slide as an image stretched it to 16:9. A square on the slide
became a rectangle in the PNG.

## Shipped
- The browser draws at the decoded slide's aspect ratio within the existing 1920 × 1080
  limit. A 4:3 slide exports at 1440 × 1080; a widescreen slide still exports at 1920 × 1080.

## Not verified
- Native Windows desktop was not tested. This change is limited to PNG, not PDF.

## Follow-ups
- The raster PDF fallback has a separate fixed page size; this patch does not change it.
