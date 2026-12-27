# Keep Word bookmark destinations between two tables

Joining tables drops empty paragraphs between them. A paragraph without visible text
can still hold a bookmark used by a link in another paragraph. A join used to delete
the target while keeping the link, or remove just one end of a bookmark range.

`EditDocumentStructure` now refuses to join across a paragraph holding a bookmark
endpoint. Neither view of `ReadDocument` suggests that join. A genuine blank separator
still allows a join; bookmarks in retained text and between table rows remain intact.

Checked with synthetic Word files through the public read and edit tools, in place
and to a separate file. Checked the saved package's link, bookmark range and
unchanged text. No Windows Word run.
