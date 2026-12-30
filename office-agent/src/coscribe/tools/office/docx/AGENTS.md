# tools.office.docx: Word (.docx) read, write, edit and review tools

## Purpose
Owns the Word tools and their toolkit: reading a document as markdown, writing one from the
shared markdown subset, structure edits (headings, tables, styles, TOC; `_structure.py`,
`_style.py`; the styles asked for by name in a document that lacks them, `_named_styles.py`; joining a table shown in two pieces, `_tables.py`; what the markdown cannot show, named after it, `_unshown.py`; the markdown marks for form fields in `_form.py` and the app's style and protection settings in `_fill.py`), tracked-change edits, the review tools (`_review.py`), every tracked change and settling it (`_tracked.py`), the file's parts found by their links (`coscribe_docx.package`), the plain in-paragraph replacements Edit and MultiEdit make in a Word file (`coscribe_docx.text_edits`), the paragraph a tracked-change edit names (`coscribe_docx.locate`), a file embedded as an
icon that opens it (`_embed.py`, with the OLE Package in `_ole.py` and the icon in `_icon.py`), Word's
own gallery designs inserted by the installed Word (`_designs.py`, decision 0068),
and the raw XML helpers (`_xml.py`). The tool wrappers (names, parameters, docstrings the model sees) are in `tools.py`, the
implementation in `toolkit.py`; a changed signature also changes the tool's file in `tests/tool_schemas/`. Does not own PDF, Excel or PowerPoint, the shared markdown blocks and table
layout (`tools/office/`), or an editor for a Word file: the app has none (decision 0027).

## Public interface
`DocxToolkit`, `build_docx_tools`, `inspect_docx` for bounded paragraph anchors, `edit_docx_copy` for verified replacements in a new file, `inspect_docx_form` and `fill_docx_form_copy` for native form answers, `docx_from_doc`, a Word file made from a Doc's parsed blocks (`office/doc_body.py`) for an export, `review_findings`, the tracked changes and open comments left in a finished file, for CheckDocument, and `changes_outside_the_body`, the tracked changes by header, footer and note part, and `REVISION_KINDS`, the names of every tracked-change element; the Word preview uses both. Import them from `coscribe.tools.office.docx`; the coordinator
reaches them through `coscribe.tools.office.document_tools`.

## Depends on
`coscribe.runtime`, `coscribe.tools._document_commit`, `coscribe.tools._chart_data`, `coscribe.tools._docx_chart`, `coscribe.tools._edit_every_format`,
`coscribe.tools._file_locks`, `coscribe.tools._known_fields`, `coscribe.tools._revisions`, `coscribe.tools._office_com`, `coscribe_docx`, `coscribe_docx_tracks`, `coscribe_ooxml`,
`coscribe.tools._output_truncation`, `coscribe.tools._page_check`, `coscribe.tools._thumbnail`, `coscribe.tools.office.doc_body`, `coscribe.tools.office.markdown_blocks`,
`coscribe.tools.office.table_layout`, `coscribe.tools.office.toolkit`.

## Invariants
- The inspection helpers hold read locks. The copy helpers reserve both paths and call `coscribe_docx` with the exclusive app publisher. These helpers register no tools.
- `WriteDocument` binds its destination and optional template before rendering. On
  replacement, `WholeFileWrite` verifies the complete package and reports the prior part count.
- For paragraph, structure, media, design and review edits, `_verified.py` uses
  `coscribe_docx` to compare the original and staged packages before `SingleFileCommit`
  publishes (0084, and 0090 for everything without a field of its own). Bind revision decisions by author or requested change IDs. Report
  generated paragraph IDs separately. Preserve section properties, explicit and inherited
  header and footer bindings outside gallery targets, shared styles and numbering definitions.
- Every edit of text inside a paragraph (insert, delete, replace, Edit, MultiEdit, a comment on
  words) finds its place with `coscribe_docx.read_paragraph` (given `fields_into`) and changes it through
  `coscribe_docx_tracks.spans`. Never join `w:t` texts to search a paragraph: that hides tabs,
  breaks and fields. `ParagraphEdit` uses `coscribe_docx.verification` to compare the saved paragraph with the text the request asks
  for and with everything beside it, and for a tracked edit rejects it on a copy to see the original come back.
- A Doc's export writes its parsed blocks (`_doc_body.py`: callout frames, native charts, list start numbers, task boxes); it does not read markdown, and `WriteDocument` does not run it.
- Validate the XML against ECMA-376 before publication. Registered edits allow existing
  faults by giving `assert_wml_valid` the original part (`before`). A verified copy requires
  both the original and saved document XML to pass the schema in full.
- Heavy libraries (`mammoth`, `python-docx`, `markdownify`) are imported inside the method that needs them (startup time); tool signatures name no library type.
- A Word document gains a document style, not a script route (`docs/decisions/0013-word-documents-gain-a-document-style-not-a-script-route.md`).
- `coscribe_docx.forms` assigns the same field and table addresses for reads and fills. `coscribe_docx.filling` binds every operation before the first write. Registered fills require `old` for existing answers except check boxes. Form copies require the inspected old value even for check boxes and prompts. A lock, protection or binding stops a copy by name.
- Every list of tracked changes comes from `_tracked.py`. One it can't settle stays as it was and is named in `not_settled`, never counted as done.
- Read or list text with the walk in `coscribe_docx` (`blocks`, `texts`), which also reaches content controls, inner tables and text boxes. Find a part by its link (`Package`), never by its name. A Strict Open XML file is read, and refused before an edit is saved. A new tracked change takes an unused ID (`_ChangeIdCounter.after`, `_next_markup_id`): two with one ID are settled together.

## Tests
`tests/test_verified_whole_file_writers.py`,
`tests/test_verified_docx.py` (inspection, locations and saved edits), `tests/test_verified_word_writers.py`, `tests/test_edit_word_text.py` (every text edit on every kind of paragraph content),
`tests/test_documents_tool.py`, `tests/test_docx_structure_tool.py` (also for a file without the styles asked for), `tests/test_docx_review_tool.py`,
`tests/test_docx_golden.py` (canonical XML goldens), `tests/test_docx_embed.py`,
`tests/test_word_designs.py`, `tests/test_docx_unshown.py` (also forms).

## Verify by hand
A written and an edited document opened in the real Word on Windows, tracked changes shown and
accepted there; an embedded file's icon double-clicked there opens the file; a gallery design
inserted by `InsertWordDesign` matches the one Word's Insert menu adds.

## Reviewed
2026-10-17 (first card); 2026-12-05 (read against the code for `InsertWordDesign`); 2026-12-08 (read against the code for Edit in a Word file); 2026-12-23 (read against the code for text edits, then for tracked changes); 2026-12-24 (read against the code for missing styles); 2026-12-25 (read against the code for forms). 2026-12-27 (bounded paragraph inspection). 2026-12-28 (shared form fields and copy verification).
