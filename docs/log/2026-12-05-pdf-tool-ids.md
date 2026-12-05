# The PDF and document search tools take their Claude Code style ids (shipped)

Why: #1207 step 2, the PDF family after the file, Word, Excel and PowerPoint tools (#1224,
#1228, #1232, #1238); decision 0063.

## Shipped
- `read_pdf` is `ReadPdf`, `search_pdf` `SearchPdf`, `write_pdf` `WritePdf` and `modify_pdf`
  `EditPdf`; the two other document tools came along: `search_documents` is `SearchDocuments`
  and `convert_office_file` `ConvertFile`. Every old id is in `RENAMED`; the toolkit methods keep
  their names.
- The kind rules read the original id (#1230), so none changed. The transcript's wording for four
  of them (`TOOL_SUMMARIES`) is keyed by the new ids; the Word-and-PDF writers of the static check
  (`static_gate.py`) name `WritePdf`. The coordinator's prompt, skills, docstrings and the
  approval probe name the new ids.

## Not verified
- On Windows (no platform-specific code). A real model run with the new names.

## Follow-ups
- The web, browser and remaining families, in `docs/plan.md`.
- Auto mode's static check (`static_gate.WRITERS`) does not list `EditPdf` or `ConvertFile` with
  an `output_path`, as before this rename; whether an in-place PDF edit or a conversion over an
  existing file should go to the reviewer is open.
