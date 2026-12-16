# tools.office.pptx: PowerPoint tools and the deck engine

## Purpose
Owns the PowerPoint tools and the app wrapper (`engine/`) around the `coscribe_pptx`
folder builder, slide checks and manifest. The app owns source reading, history, editing, the object tools (shapes and copying one shape's format onto others, text, images, videos, notes, layouts, themes, animation and
transitions, SmartArt, XML-level edits and review), reading a deck and the QA checks (`qa.py`),
and measuring a picture that is to be redrawn as a slide (`picture_measure.py`, its reusable report and text geometry in `picture_reference.py`, its dashed boxes in
`picture_dashes.py`, the width of its drawn lines in `picture_strokes.py`, one style for repeated shapes in
`picture_alike.py`, text centred in its box in `picture_align.py`; the build compares a page's text sizes with the picture it redraws in
`engine/picture_sizes.py`).
`presentations.py` and `pptx_templates.py` in `tools/`, and `_pptx_*` and `_svg_*`
there, belong here too until they move. Does not own Word, Excel or PDF, or how the viewer draws
a deck.

## Public interface
`NEW_DECK_INSTRUCTIONS`, `PresentationToolkit`, `build_legacy_presentation_tools` (the tools that still live in
`tool_wrappers.py`, for `tools/presentations.py`), `build_presentation_tools`; for the Slides panel, `read_deck`, `slide_svg`, `NotBuiltFromPages`, for a deck coscribe did not build `foreign_deck`, `foreign_slide_svg`, `ImportedSlides` (revision-checked native object edits, decision 0072), its downloads `deck_pdf`, `deck_html`, `deck_basic_fonts`, `deck_edits_since_coscribe`, a finished deck's findings for CheckDocument `deck_findings`, and its comments `read_comments`, `add_comment`, `reply_to_comment`, `resolve_comment`, `delete_comment`, `CommentNotFound`; its edits `slide_parts`, `save_slide`, `add_slide_asset`, `insert_slide`, `duplicate_slide`, `move_slide`, `delete_slide`, `deck_history`, `step_history`, `design_system`, the deck's files for the Artifacts menu `deck_files`, `move_deck`, `copy_deck`, `SlideChanged`, `SectionError`, `DeckChangedError`. Import them from `coscribe.tools.office.pptx`.

## Depends on
`coscribe.runtime`, `coscribe.tools._chart_data`, `coscribe.tools._panel_commit`, `coscribe.tools._file_locks`,
`coscribe_pptx` (compiler, checker, OOXML validation and converters), `coscribe.tools._office_com`, `coscribe.tools._output_truncation`, `coscribe.tools._pdfium`, `coscribe.tools._pptx_shapes`,
`coscribe.tools._pptx_text`, `coscribe.tools._presentation_record`, `coscribe.tools._svg_slide`, `coscribe.tools._thumbnail`,
`coscribe.tools._revisions`, `coscribe.tools._workspace`, `coscribe.tools.design_systems` (the conversation's system a build checks against), `coscribe.tools.libreoffice`, `coscribe.tools.office.markdown_blocks`, `coscribe_pdf` (the PDF engine, for the checker's page text),
`coscribe.tools.pptx_templates`.

## Invariants
- Card edits keep the template selector on the section. The panel and logo come from the
  verified template on rebuild and a read-only underlay in the editor. See
  `tests/test_deck_edit_safety.py` and the three template cells in `tests/test_deck_coverage.py`.
- Bind slide uploads to the page index and version. `AddSlideImage` and panel insertions use
  the same validated picture record in `engine/view_edit.py`. Create uploads exclusively so two pictures cannot claim one name. Keep the digests of
  local pictures consumed by the build. Check retained inputs on edit and the target on undo.
  See `engine/picture_inputs.py` and `tests/test_deck_picture_revisions.py` (#1406).
- Office files are compiled from whole-page sources
  (`docs/decisions/0010-office-files-are-compiled-from-whole-page-sources.md`); every design
  decision is numbered in `office-agent/PPTX_DESIGN.md`, read it before changing a tool.
- Tool schemas are fixed and snapshotted (`tests/tool_schemas/`, one file per tool); a wrapper change must not
  change them.
- Every write is validated against the OOXML schemas before the file is touched.
- Protect the entire generated PPTX, including themes, document settings and embedded data.
  Compare package contents and slide hashes with the last build. Never adopt the current
  file as proof for an older record. See `tests/test_deck_package.py` (#1408).
- Slides panel edits, arrangement and history changes use `engine/panel_revision.py` under
  the deck lock. Preview and editor reads leave healthy builds untouched, including a
  renamed deck. The opaque page version carries the full deck revision and a deck-local
  slide ID. Move IDs with pages and restore them with history. Check both fields on saves
  and uploads, and the deck revision on order and history operations.
  Only publish a candidate that preserves all slides and passes the compiler
  and schema checks. Recover interrupted groups via tools/_panel_commit.py (test_slide_recovery.py).

## Tests
`tests/test_office_revision_checks.py`,
`tests/tools/office/pptx/` (the tool tests, one file per concern: layouts, charts, animation,
templates, ...; shared builders in `helpers.py`), `tests/test_deck_engine*.py`,
`tests/test_pptx_*.py`, `tests/test_office_golden.py` (XML goldens), `tests/test_evals_pptx.py`.

## Verify by hand
A generated and an edited deck opened in the real PowerPoint on Windows: fonts, charts,
animation and transitions.

## Reviewed
2026-12-14 (generated slide selection and history, #1403, and standalone compiler, #1280).
