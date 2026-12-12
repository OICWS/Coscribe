# Reuse unchanged pages in the imported Slides preview (#1359)

A one-word edit on an imported slide was spending most of its time drawing
the other slides. The LibreOffice fallback now remembers fingerprints for up
to eight presentations in this process. It hashes each uncompressed package
member and resolves page order through the presentation relationships.

When one slide XML part changed and every other member matches, ask Impress
for that page. Use PDFium under its process lock to compose the cached preview
with the new page. A changed shared part, media, relationship, external link,
hidden slide, ambiguous order, missing prior preview or ignored page filter
requires the full drawing. Work stays in a temporary directory until the source
is checked again. Export and the Office COM path are unchanged.

## Local measurements

The fixture was a 30-slide widescreen PPTX. Every slide had a rounded rectangle
with text, a group of four coloured circles and speaker notes. Three edits to
slide 15 used the native package editor in #1367 on Linux with LibreOffice.
Each measurement starts after the save and ends with the refreshed deck metadata
and the edited slide SVG. No model, browser or network time is included.

| Milliseconds | Full preview | Incremental preview |
| --- | ---: | ---: |
| Cold open including first slide | 7255 | 7776 |
| Median package write | 32 | 31 |
| Median redraw | 6892 | 1151 |

Each edit requested one conversion. The full path drew 30 pages and the incremental
path drew one. For every edit, all 30 rendered PNGs matched an independent full
conversion. Only the slide 15 XML changed among 159 members. Three undo operations
restored the original PPTX bytes and all 30 images. Results apply to this fixture.
Office COM, WPS and Windows PowerPoint repair prompts remain unverified.
