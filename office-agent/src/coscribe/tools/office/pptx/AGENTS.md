# tools.office.pptx: PowerPoint tools and the deck engine

## Purpose
Owns PowerPoint tools and the app wrapper (`engine/`) around the `coscribe_pptx` builder, checks, inspection, native patching, SVG conversion and manifest.
The app owns source reads, object and XML edits, review, QA (`qa.py`), locks, revision checks, publication and history.
Word, Excel, PDF and the viewer's rendering belong elsewhere. `coscribe_pptx.slide_text` is the one reader of what a slide says (Read, Grep, the comparison and the checks): add a kind of content there, never a second walk.
For picture redraws see `picture_measure.py`, `picture_reference.py` (text geometry), `picture_dashes.py`, `picture_strokes.py`, `picture_alike.py`, `picture_align.py` and `engine/picture_sizes.py` (compare text sizes).

## Public interface
`NEW_DECK_INSTRUCTIONS`, `PresentationToolkit`, `build_legacy_presentation_tools` (the tools that still live in
`tool_wrappers.py`, for `tools/presentations.py`), `build_presentation_tools`; for the Slides panel, `read_deck`, `slide_svg`, `NotBuiltFromPages`, for a deck coscribe did not build `foreign_deck`, `foreign_slide_svg`, `ImportedSlides` (revision-checked native object edits, decision 0072), its downloads `deck_pdf`, `deck_html`, `deck_basic_fonts`, `deck_edits_since_coscribe`, a finished deck's findings for CheckDocument `deck_findings`, a slide as text `render_slide`, and its comments `read_comments`, `add_comment`, `reply_to_comment`, `resolve_comment`, `delete_comment`, `CommentNotFound`; its edits `slide_parts`, `save_slide`, `add_slide_asset`, `insert_slide`, `duplicate_slide`, `move_slide`, `delete_slide`, `deck_history`, `step_history`, `design_system`, the deck's files for the Artifacts menu `deck_files`, `build_records` (generated paths for chat cleanup), `move_deck`, `copy_deck`, `SlideChanged`, `SectionError`, `DeckChangedError`; model forwarding confirms the picture revision with `settle_slide_picture`. Import them from `coscribe.tools.office.pptx`.

## Depends on
`coscribe.runtime`, `coscribe.state_files`, `coscribe.tools._changed_slides`, `coscribe.tools._chart_data`, `coscribe.tools._document_commit`, `coscribe.tools._panel_commit`, `coscribe.tools._file_locks`, `coscribe.tools._known_fields`,
`coscribe_pptx` (compiler, checker, rendering, formula and converters), `coscribe_ooxml`, `coscribe.tools._office_com`, `coscribe.tools._output_truncation`, `coscribe.tools._pdfium`, `coscribe.tools._pptx_shapes`,
`coscribe.tools._pptx_text`, `coscribe.tools._presentation_record`, `coscribe.tools._svg_slide`, `coscribe.tools._thumbnail`,
`coscribe.tools._revisions`, `coscribe.tools._workspace`, `coscribe.tools.design_systems` (the conversation's system a build checks against), `coscribe.tools.libreoffice`, `coscribe.tools.office.markdown_blocks`, `coscribe_pdf` (the PDF engine, for the checker's page text), `coscribe.tools.pptx_templates`.

## Invariants
- Use `convert_page` for SVG conversion. `inspect_page` maps each source object to emitted members.
  Request parts with `include_selection=true` for the tree and revision. PUT path, version,
  revision, key, action and arguments to the slide's `icon` route. `save_slide` keeps the SVG
  via `edit_page_icon` or `engine/svg_text.py`. Reopen parts after edits. Never index a child.
- `engine/local_edit.py` verifies the saved slide against its page before writing object, text, formatting or transition changes to that slide's XML. Verify that the staged package, sources, manifest and undo copy describe one revision. Check the pictures and chart inputs on untouched slides.
- The SVG root carries the transition and its duration in milliseconds. The panel edits the effect. `SetTransition` uses `engine/page_action.py` to check the compiled slide against the requested native change before publishing the page and file together. Refuse a conversion that drops an effect, animation or link.
- For a full rebuild, `engine/retained_png.py` can recover the only linked PNG from the saved deck. `UnsafeRebuild` names the slide and cause for the panel.
- Preserve the template selector on edits. Rebuild from the verified template and show its artwork as a read-only layer.
- For imported decks, `coscribe_pptx.inspect_deck` supplies the revision, IDs and actions. `engine/native_text.py` reads inherited styles for display only.
  Keep the preview, file lock, publication and conversation history in the app.
- Bind slide uploads to the page index and version. `AddSlideImage` and panel insertions use
  the same validated picture record in `engine/view_edit.py`. Create uploads exclusively so two pictures cannot claim one name. Keep the digests of
  local pictures consumed by the build. Check retained inputs on edit and the target on undo.
  See `engine/picture_inputs.py` and `tests/test_deck_picture_revisions.py` (#1406).
- Compile whole pages (`docs/decisions/0010-office-files-are-compiled-from-whole-page-sources.md`).
  Read the numbered design decisions in `office-agent/PPTX_DESIGN.md` before changing a tool.
- A wrapper change must preserve the fixed tool schemas in `tests/tool_schemas/`.
- `EditSlideText` (`text_tools.py`) and `EditShape` take a single target or `edits` as a JSON array string. Paragraph and notes edits exist only as entries of `edits`, which keeps the schema short. A paragraph is named by its words, and a name that fits several is refused.
  Verify native edits with `DeckEdit` in `edit_commit.py`. For a page picture, bind the compiled page before save and verify it inside the panel commit.
- Every write is validated against the OOXML schemas before the file is touched, for faults the edit brings in (`DeckEdit.check_schema`). Slides leave through `coscribe_pptx.slide_removal`, pictures enter through `coscribe_ooxml.upright_picture`.
- Protect the whole PPTX including themes, settings and embedded data. Check the package and slide hashes against the last build. Never use the current file as proof for an older record. See `tests/test_deck_package.py` (#1408).
- After a PowerPoint save, choose the editor per slide (decision 0105). In `engine/file_edit.py`, reproduce the recorded build, project only the requested changes onto the actual file, then verify the schema, fields and package. A drawing match alone never permits a write.
- `engine/file_revision.py` binds the exact file and verified pages to one history state. Undo stops at the latest external save. Replacing that save in a rebuild requires approval.
- Slides panel edits, arrangement and history changes use `engine/panel_revision.py` under
  the deck lock. Preview and editor reads leave healthy builds untouched, including a
  renamed deck. The opaque page version carries the full deck revision and a deck-local
  slide ID. In the card, preserve section object IDs and name deletions (`object_ids.py`). Move slide IDs with pages and restore them with history. Check both fields on saves
  and uploads, and the deck revision on order and history operations.
  Preserve all slides, pass compiler and schema checks and recover interrupted groups via tools/_panel_commit.py (test_slide_recovery.py).
- `WritePresentation` and `FillTemplate` bind destination and template before rendering. `WholeFileWrite` verifies the full replacement and reports the prior slide count.

## Tests
`tests/test_svg_panel_transition.py`, `tests/test_svg_transition_tool.py`, `tests/test_verified_whole_file_writers.py`, `tests/test_office_revision_checks.py`, `tests/test_deck_native_edit.py`, `tests/test_local_slide_edit.py`, `tests/test_retained_slide_picture.py`, `tests/tools/office/pptx/` (the tool tests, one file per concern: layouts, charts, animation,
templates, ...; shared builders in `helpers.py`), `tests/test_deck_engine*.py`,
`tests/test_pptx_*.py`, `tests/test_office_golden.py` (XML goldens), `tests/test_evals_pptx.py`.

## Verify by hand
Check fonts, charts, animations and transitions in generated and edited decks in PowerPoint on Windows.

## Reviewed
2026-12-29 (SVG edits, transitions, per-slide ownership and verified history, #2083). 2026-12-24 (local moves, resizes, words and colours, #1786). 2026-12-22 (local title saves, staged revision check and retained pictures, #1786).
