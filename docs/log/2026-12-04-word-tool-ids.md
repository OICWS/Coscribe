# The Word tools take their Claude Code style ids (shipped)

Why: #1207 step 2, the Word family after the file tools (#1224); decision 0063.

## Shipped
- The 13 Word tools take the ids their titles already had: `read_docx` is `ReadDocument`,
  `write_docx` `WriteDocument`, `insert_docx_text`, `replace_docx_text` and `delete_docx_text`
  `InsertDocumentText`, `ReplaceDocumentText` and `DeleteDocumentText`, `edit_docx_structure`
  `EditDocumentStructure`, `add_docx_chart` and `add_docx_image` `AddDocumentChart` and
  `AddDocumentImage`, `embed_docx_file` `EmbedDocumentFile`, `read_docx_review` and
  `edit_docx_review` `ReadDocumentReview` and `EditDocumentReview`, and the two tracked-change
  tools `AcceptTrackedChanges` and `RejectTrackedChanges`. Every old id is in `RENAMED`.
- The approval card's before and after picture finds the toolkit method by the tool's old id,
  which the method keeps as its name.
- What read a tool's kind from its id also reads a PascalCase one: the transcript's categories
  (`Write…`, `Read…`, and an id naming a Document, Spreadsheet, Presentation or Pdf is an
  edit), the files a turn made, the reviewer's evidence log (`Read…`, `Search…`) and a workflow
  step's icon. They give the Word family the same results as before; for the later families they
  are not enough on their own (see Follow-ups).

- A call the model makes by an old id now brings its arguments to its result in the live stream
  (`turn_stream.py`), so a file it wrote shows as a chip and a card; since #1224 such a call ran
  but its live row lost its path. The Simple robot's e2e spec sends the file tools' new ids.

## Not verified
- On Windows (no platform-specific code). A real model run with the new names.

## Follow-ups
- The Excel, PowerPoint and PDF families, in `docs/plan.md`. Read through the new rules, about 25
  PowerPoint edit tools (`EditShape`, `DeleteSlide`, ...) would fall from an edit to "other", the
  script tools (`RunPython`, ...) out of the reviewer's evidence log and `SavePageAsPdf` into the
  edits: read a tool's kind from its metadata or title table instead of its name's shape.
