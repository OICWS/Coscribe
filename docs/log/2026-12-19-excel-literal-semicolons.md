# Excel previews keep literal semicolons in dates (shipped)

Date previews used to lose everything after a quoted or escaped semicolon.

## Shipped

- The preview now ends the first date format section only at a standalone
  semicolon token. The workbook stays unchanged.

## Not verified

- Windows Excel and the browser display of this sample. The regression checks
  the strings returned by the preview server.

## Follow-ups

- Locale and elapsed time remain separate reports in #1609 (bugs 14 and 15).
