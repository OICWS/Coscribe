---
name: Word Documents
description: When and how to use WriteDocument's table-of-contents, comments, tracked-changes, and template features, and how to crop a picture, rotate a shape, insert SmartArt, add a footnote or endnote or lay out a header or footer in a user's .docx -- load before writing a Word (.docx) file the person asked for by name, built on their template, or with tracked changes, and before such an edit; other documents are Docs.
---
Deeper guidance for `WriteDocument`/`ReadDocument` -- on top of what's already in
your base instructions (the markdown subset, and the "no partial editing,
rewrite the whole content and overwrite=True" rule).

## A new document

Without `template_path`, `WriteDocument` lays the document out itself: fonts
for the document's language, heading styles, A4, page numbers, and tables
with a shaded header row; a last row whose first cell is "Total" or "合计" is
set bold. Pass `language` as the language the person wants the document in
(usually the one they write to you in). Spend the effort on content and
structure instead:

- Decide who reads it and what they must see first. The opening says what
  the document is, for whom, and its point in two lines.
- `#` once for the title, `##` for sections; put figures a reader compares
  in a table, not in sentences.
- Every figure, date and name exactly as in the sources. Add nothing they
  do not contain: no attendees, roles or budget lines the notes don't give.

## Page breaks and finishing

A line that is exactly `[PAGEBREAK]` starts the next block on a new page (a cover page, a template
that is to stand alone on its page). Layout the subset cannot say (a font size, an indent, a column)
is not worth a script: write the document once, look at the rendered `preview_path` once, fix what the
tools can fix, and tell the person what could not be done. Every Word write (accepting or rejecting
tracked changes and review edits too) returns `page_check`: what the office program's layout showed (an empty page, a table past the paper's edge, a last page of a line
or two): fix those and write again; when it says "not checked", say so rather than call the layout
fine. Do not convert the file to PDF and read
it page by page again and again, and do not patch the .docx with a script to polish it.

## Changing an existing document's structure

To add a section, a list, a table or a contents list to a user's document,
move a section or delete one, use `EditDocumentStructure` -- one call with a
list of operations -- not a script and not `WriteDocument` (which would rebuild
the file and lose what the markdown subset can't hold). For example, a
contents list after the introduction and a section moved to the front:

    [{"op": "insert", "after": "<first words of the intro>", "content": "# Contents\n\n[TOC]"},
     {"op": "move_section", "section": "Safety", "before": "Onboarding"}]

`after_section` places content after everything under a heading. Pass
`output_path` when the user wants a new file. Everything the operations
don't name is kept as it is, and the result's `document` lists the new
headings, tables, pictures, header and footer: check the edit there, not
with a script. Before editing, `ReadDocument(path, view="structure")` shows each
block's style, the tables with their styles, the pictures, and the header
and footer -- what the markdown view leaves out -- without a script. Use `ReplaceDocumentText` and
friends for wording inside paragraphs.

A table that should read as one but shows as two (one floats beside a picture, or two tables sit
back to back) is two tables in the file, not a page-break problem: `ReadDocument` says where one
follows another, and the `join_tables` operation makes them one table with both tables' columns.

## Table of contents

A line that is exactly `[TOC]` inserts a real Word TOC field, built from
the document's own heading levels (`#`/`##`/`###`). It only works if the
document actually uses headings for its sections -- a document written as
plain paragraphs with bold text standing in for headings produces an empty
or missing TOC, since Word has no way to tell that text is structural. For
any document long enough to want a TOC, use real `#`/`##`/`###` lines for
every section and subsection, not just for the ones that happen to need
one. The list shows the headings without page numbers: only Word can
paginate, and the person adds them with right-click, Update Field. Don't
describe it as broken, and don't write page numbers or page breaks into it
with a script. A heading written just above `[TOC]` reading "Contents" is
the list's title and stays out of it.

A cover page and a contents list suit a document of about six pages or more.
A shorter one gets neither unless the person asks, since each takes a nearly
empty page. Headline figures go in a short table or a list, not in large type
in a table of many columns: the numbers break across lines.

## Comments vs. tracked changes -- pick the one that matches the ask

These are two different things and answer different requests:

- `{{comment: your comment text}}` at the end of a heading/paragraph/
  bullet/numbered-item line attaches a real Word comment anchored to that
  line, visible in Word's Comments pane. Use this for *feedback on* content
  that isn't changing -- a note, a question, a flag for the reader. Not
  recognized inside table cells.
- `track_changes=True` marks everything this call writes as a tracked
  insertion instead of final content, and (with `template_path`) marks the
  template's old body as a tracked deletion instead of removing it
  outright. Use this when the document itself should change and the
  *change* is what needs review -- a redline the user can accept or reject
  in Word.

Don't reach for `track_changes=True` when what's actually wanted is a
comment on unchanged text, or vice versa -- they produce visibly different
documents and Word review workflows expect the right one.

To review a document that already has changes or comments -- accept or
reject a change, answer or resolve a comment, comment on some words -- use
`ReadDocumentReview` for the ids, then `EditDocumentReview`, rather than a script.

## Templates

`template_path` carries over an existing document's styles and page setup
(useful for matching a user's letterhead or house style) but its own body
content is removed (or tracked-deleted, with `track_changes=True`) before
your new content is added -- it is a *style* source, not something your
new content gets appended to. Tables in a template are always removed
outright, tracked changes or not, since table-level tracked deletions
aren't supported.

## Charts and pictures

`WriteDocument` has no syntax for them. Write the document first, then call
`AddDocumentChart(path, chart_type, data, title=..., after_text="<heading>")`
for a bar/line/pie chart from a pipe-table -- it is a native Word chart, so
the reader can edit its data, and it needs no plotting library. Use
`AddDocumentImage` for an existing PNG/JPEG. Both put the item after the
paragraph named by `after_text` (or at the end) and leave the rest of the
file alone. Writing the document again with `WriteDocument` discards them, so
make text changes with `ReplaceDocumentText`/`InsertDocumentText` afterwards.
Give a caption when the text refers to the figure.

When the person wants a file (a deck, a workbook, a PDF) inserted so that clicking it opens it,
use `EmbedDocumentFile`: the file goes inside the document as an icon with its name, and opens in
its own program from Word. For a form's blank answer cell, `in_cell_beside="<the label>"` puts
it in the cell beside that label. Don't add a picture of the file's first page, a link to a path
on this computer or a note saying where the file is instead; keep the file's own name.

## Pictures, shapes, SmartArt, notes, headers and footers the tools don't edit

Cropping a picture, rotating a shape, inserting SmartArt, adding a footnote or endnote or laying out
a header or footer in a user's document has no tool: edit the XML with a script, the way Word itself stores the change, so
that Word shows it as that edit and the person can undo it there.

- **Crop** with `<a:srcRect l=".." t=".." r=".." b=".."/>` in the picture's `<pic:blipFill>`,
  between `<a:blip>` and `<a:stretch>`, in thousandths of a percent of the image (3125 is 3.125%).
  Keep the image file as it is: cutting its pixels leaves Word nothing to crop or restore. Then
  shrink `<wp:extent>` and the picture's `<a:ext>` to the part kept, so it is not stretched. "Crop
  to 5:3, centered" on a wider picture keeps the height and takes the same share off left and right.
- **Rotate** with `rot` on the shape's `<a:xfrm>`, in 60,000ths of a degree, clockwise
  (`rot="5400000"` is 90°). Keep its `<a:ext>` and `<wp:extent>`: swapping width and height turns
  the box but is not a rotation. A shape inside `<mc:AlternateContent>` also has a VML fallback;
  give it the same angle (`rotation:90` in its `style`).
- **A header or footer** paragraph takes the `Header` or `Footer` style. If `styles.xml` lacks it,
  add it based on `Normal`, with a center tab at half the text width and a right tab at the full
  width. A "three columns" layout is one paragraph with `<w:ptab w:relativeTo="margin"
  w:alignment="center" w:leader="none"/>` and then `w:alignment="right"` between the parts.
  A layout the person names from Word's gallery ("Ion (Light)", "Blank (Three Columns)", a page
  number style, a cover page, a text box, a watermark) is `InsertWordDesign`'s: it lists the
  gallery's designs as the installed Word names them and inserts the one asked for, with the
  bound title and author. Build one by hand only when it says Word is not installed, and tell the
  person it is not Word's own design. In `<w:sectPr>` the `<w:headerReference>`/`<w:footerReference>` elements come first,
  before `<w:pgSz>`.
- **SmartArt** is four parts beside `document.xml` (data, layout, quick style, colors), each
  with its relationship from the document and its content type, and Word lays it out itself when
  it opens the file. One misplaced element makes a file Word refuses to open (a `dataModel`
  nested in a `dataModel` did): give each part one root element, check the parts against the
  schema, and tell the person it was not opened in Word, since nothing here draws SmartArt.
- **A footnote or endnote** is a run with `<w:footnoteReference w:id="N"/>` (or
  `<w:endnoteReference>`) in the `FootnoteReference`/`EndnoteReference` character style, placed
  where the request says, and a `<w:footnote w:id="N">` in `footnotes.xml` (`endnotes.xml`) after
  the separator notes Word keeps there. A place named once applies to every note the same sentence
  asks for: "a footnote after 'TARGET' ... and an endnote ..." puts both marks right after that
  word, the footnote's first, not the endnote at the end of the paragraph.

Read the file back after the script (the picture's `srcRect`, the shape's `rot`, the footer's
style) rather than only looking at a rendering: LibreOffice draws some of these differently from
Word.

## Before finishing

For a document with real structure (a TOC, multiple sections, a template
applied, tracked changes), look at the rendered `preview_path` or consider
asking `review_work` to check it -- whether that extra step is worth it is
your judgment call for the specific document, not a fixed rule. A one-
paragraph memo doesn't need it; a multi-section report going to someone
else usually does.
