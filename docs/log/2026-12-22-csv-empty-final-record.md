# Keep an explicitly empty last row in CSV and TSV previews

A one-column file that ends in `""` has a real final row containing an empty value, even without a newline after it. Files now shows that row. A trailing newline on its own does not add another row, and an empty file still displays as empty. This changes the preview only, not the file.
