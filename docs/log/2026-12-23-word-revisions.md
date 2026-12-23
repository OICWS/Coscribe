# Word tracked changes are found and settled in every part (shipped)

Why: row T3 of Batch 46. The review tools, CheckDocument, and Accept and Reject each looked for
tracked changes on their own. They missed headers, notes and Strict files, took the mark off a
deleted table row and left the row, and counted it as done.

## Shipped
- `_tracked.py` is the one reader of tracked changes. It settles text, table rows and paragraph
  ends in the body, headers, footers and notes. What it can't settle (a row with a cell merged
  into the next, a join of two formats, moves, formatting) stays as it was and is named in
  `not_settled` (bugs 186, 274, 373).
- `_package.py` finds a part by its link, not its name, and reads Strict Open XML. An edit of a
  Strict file is refused before anything is written (bugs 266, 274).
- A change in a header is listed with an ID such as `header1:5`. An ID that changes of several
  authors share is refused, not settled for all of them.
- New tracked changes take an ID no other markup in the body has, in every tool that writes them
  (bug 316). They cover links, content controls, tabs and fields (bug 311). A tracked deletion
  of a paragraph with an equation is refused.
- Comment threads hold together in any stored order, and `done` is read in every spelling (bugs
  302, 320). `WriteDocument` adds its comments to those of the template (bug 348).
- `EditDocumentStructure` refuses to move a section that holds one end of a bookmark, a comment
  or a field (bug 199), and inserts after the last section (bug 323). Pictures, charts and tables
  fit the section and column they go into (bug 290).
- A template's last section keeps the headers and footers it inherits (bug 350).
- Checked against LibreOffice: 150 generated documents, all accepted and all rejected. 293 of the
  300 results were the same. In the other 7 LibreOffice joined two paragraphs although the end
  between them carried no change.

## Not verified
- Results opened in the real Word on Windows.

## Follow-ups
- A paragraph that `WriteDocument` or `EditDocumentStructure` inserts as a tracked change does not
  mark its end, so rejecting it leaves an empty paragraph, as before.
