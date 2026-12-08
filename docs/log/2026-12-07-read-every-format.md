# Read reads every format and takes in the four format readers (shipped)

Why: #1207 step 5, first half. One Read, shaped like Claude Code's, for the office formats
coscribe exists for.

## Shipped
- `Read` reads a text file as before, a Word file as markdown (or with `view="structure"`), an
  Excel workbook as tables (one `sheet`), a deck slide by slide (one `slide`) and a PDF page by
  page (`start_page`, `end_page`). It picks the reader by the file's suffix; an argument of another
  format is refused by name. The readers stay in their own toolkits
  (`tools/_read_every_format.py`; `build_file_tools` takes the office tools and folds them in).
- `ReadDocument`, `ReadSpreadsheet`, `ReadPresentation` and `ReadPdf` are gone from the tool list;
  their ids (and `read_docx`, `read_xlsx`, `read_pptx`, `read_pdf`) now run `Read`, whose argument
  names are theirs, so an old call reads the same file the same way.
- `head` and `tail` default to 0 ("not given") instead of null, as do `sheet` and `slide`.
- The prompt, the skills and the tools' own messages name `Read`.

## Not verified
- On Windows.
- How the model does with one Read: a few agentic tasks against main follow in the PR.
- A saved workflow step that passes `head`, `tail`, `sheet` or `slide` as an explicit null: the
  schema now takes a number or text there.

## Follow-ups
- Read-before-edit, Edit in a .docx keeping its formatting, and MultiEdit taking a list (the rest
  of step 5).
