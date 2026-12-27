# Full-width numbers align the same way in a Doc and its Word export (shipped)

Why: a receipt column containing full-width digits aligned left in the Doc preview
even though the exported Word table aligned it right.

## Shipped
- The Doc preview recognises Unicode decimal digits just as the Word exporter does.
  A mix of full-width and ASCII digits still counts as numeric; a column containing
  text stays left-aligned. Cell text and the exported file are unchanged.

## Not verified
- The Windows desktop app and Microsoft Word.
