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
  step's icon. These cover the Excel, PowerPoint and PDF families before they are renamed.

## Not verified
- On Windows (no platform-specific code). A real model run with the new names.

## Follow-ups
- The Excel, PowerPoint and PDF families, in `docs/plan.md`.
