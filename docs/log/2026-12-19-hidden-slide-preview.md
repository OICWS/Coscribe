# Keep hidden slides in imported PowerPoint previews (shipped)

LibreOffice skipped hidden slides, so the viewer showed later slides under the wrong numbers.

## Shipped

- Full LibreOffice conversions for imported previews now include hidden slides. The server checks the PDF page count before caching and ignores older cached previews.
- The hidden deck stays read-only. Ordinary PDF exports and single-page redraws keep their previous options.
- In Chromium, the three thumbnail and large image pairs matched the all-visible control. Both presentations kept their original bytes.

## Not verified

- Windows desktop with Microsoft Office or WPS.

## Follow-ups

- None.
