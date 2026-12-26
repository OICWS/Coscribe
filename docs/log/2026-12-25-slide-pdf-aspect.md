# Keep slide proportions in the PDF download (shipped)

Why: without desktop Office, the Slides panel drew a 4:3 slide into a widescreen PDF. A circular badge came out as an oval.

## Shipped
- The drawn PDF takes its aspect ratio from the built presentation and keeps its 540 pt export height. Slide artwork uses the compiler's viewBox even if the SVG also specifies a different display viewport. A 4:3 slide fills a 720 × 540 pt page; widescreen downloads remain 960 × 540 pt.
- A download regression builds native 4:3 and 16:9 presentations, includes a widescreen slide with a square SVG display viewport, measures the PDF pages and rendered badges, and checks that the PowerPoint and SVG sources are unchanged.

## Not verified
- PowerPoint and WPS PDF export on Windows. The native export path was not changed.
