# Show saved AcroForm values in static PDF previews

The attachment preview and shared thumbnail renderer could return successful, entirely white
images for a page whose only visible content was a filled form field. The PDF was not blank.

Both rendering paths now initialize PDFium's static form environment under the existing lock,
before opening a page. Only standard AcroForms are initialized, with XFA disabled and no script
platform or URI callback. This is display only; it does not fill or rewrite the file.

## Author verification
- Uploaded a synthetic three-page PDF and requested each page through the attachment preview API.
  The form-only page previously rendered white; its saved text now reads “Dispatch approved:
  Bay A”, matching an independent Poppler render. The ordinary text page and truly blank page
  returned byte-identical PNGs before and after the change.
- The shared single-page thumbnail also shows the saved text. Two otherwise identical form
  fixtures with different field values now produce different glyph pixels through both paths.
  Inputs remain unchanged. No native Windows or interactive form behavior was tested.
