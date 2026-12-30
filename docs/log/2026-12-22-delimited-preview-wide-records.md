# Show values beyond the first row in CSV and TSV previews

Why: When a report started with a short heading, Files displayed only that many columns in later records, hiding values that were present in the file.

## Shipped
- The read-only table shows each record's own fields and still pads shorter rows to the width of the existing headings. It does not invent headings or change the file.

## Not verified
- Native Windows desktop; the preview was exercised in Chromium.
