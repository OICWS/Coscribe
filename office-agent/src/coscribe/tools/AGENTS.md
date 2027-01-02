# tools: the built-in tools the agent can call, and the stores behind them

## Purpose
Owns the tool layer's shared entry point and the tools that fit no smaller component: files and
folders (`files.py`), Grep's search of text, Word, Excel, PowerPoint and PDF files (`_office_search.py`), conversions (`convert.py`, `pdf_pages.py`), finding a LibreOffice (`libreoffice.py`), the page check of a laid-out document (`_page_check.py`), CheckDocument's check of a finished file (`_check_document.py`, built with ConvertFile), CompareDocuments' changes between two versions of a file (`_compare_documents.py`, built with ConvertFile too), the list of what a write changed in an Office file, in the result of the tool or script that wrote it (`_what_changed.py`, `_change_notes.py`), SendUserFile's handing over of a task's finished files (`_send_user_file.py`, built with the file tools), the connector config and
permissions (`mcp.py`, `connector_permissions.py`) and the skills and PowerPoint template
catalogs (`skills.py`, `skill_catalog.py`, `_plugin_components.py`, `plugin_sources.py`, `pptx_templates.py`). The rest is split by card:
Word, Excel, PowerPoint and PDF in `office/<format>/`, scripts in `exec/`, the browser, search,
HTTP and images in `web/`, the model's own state in `bookkeeping/`. Does not own the agent loop
or approvals (`runtime_lg/`), the routes (`web/`) or the coordinator's tool list (`coordinator.py`).

## Public interface
`coscribe.tools` also re-exports the public names of its sub-components (`exec`, `bookkeeping`,
`web`, `office.docx`, `office.doc`, `office.xlsx`, `office.pdf`, `office.pptx`) so older imports
keep working; read those on the sub-component's own card, and import a new name from the
sub-component. This card lists the names that belong to `tools` itself. Connectors and
permissions: `validate_mcp_config`, `load_mcp_server_configs`, `prepare_for_connect`, `name_of`,
`is_read_only`, `connector_of`, `apply_connector_permissions`, `ConnectorPermissions`, `POLICIES`,
`with_secrets`, `secret_names_used`. Skills and templates: `SkillInfo`, `SkillUploadError`,
`load_skills`, `load_builtin_skills`, `all_skills`, `enabled_skill_names`, `disabled_skill_names`,
`set_skill_enabled`, `remove_skill`, `skill_source`, `save_uploaded_skill`, `slugify_skill_name`,
`format_skill_listing`, `format_template_listing`, `load_pptx_templates`, `build_skill_tools`,
`SKILL_SAVE_CURATOR_INSTRUCTIONS`, `SKILL_SOURCE_MARKER`; the skill catalog: `SkillCatalogError`,
`load_catalog`, `get_plugin`, `plugin_file`, `install_plugin`; the sources the person adds to
the marketplace (a GitHub repository's `marketplace.json`): `PluginSources`.
`all_skills` resolves names for Settings, tools and commands before `state_dir` filters disabled skills.
Component declarations are metadata only (0058). Design systems (0020): `DesignSystemStore`, `DesignSystemError`, `as_deck_design_system`,
`build_design_system_tools`. Folders, files and conversions: `document_files` (`check_page_inputs`, `check_preview` and `preview_bytes` check current preview sources before rendering or delivery. Its `write_state_json` stages a private record beside its destination and uses Windows replace retry without reserving a document. `move_document` reserves both names and moves companions before confirming the registry. `_move_doc.py` rebinds picture URLs, comment anchors and history in the staged Doc), `WorkspaceScope`, `build_file_tools` (it takes the office tools and folds their Word, Excel, PowerPoint and PDF
readers into `Read`, in `_read_every_format.py`, and hands a Word file's Edit and MultiEdit to the Word toolkit, in `_edit_every_format.py`),
`build_convert_tools`, `pdf_page_count`, `render_pdf_page`, `render_single_page_preview`. The Word document toolkit: `DocumentToolkit`, `build_document_tools`, `DocBlocksRefused`. For imported PowerPoint files, `ImportedSlides` reads the deck and applies revision-checked edits. The optional
LibreOffice (decision 0026): `find_libreoffice`, `libreoffice_status`, `LibreOfficeUnavailable`,
`install_libreoffice`, `libreoffice_offer`, `remove_libreoffice`. Import these from
`coscribe.tools`, not a submodule.

## Depends on
`coscribe.browser_viewport`, `coscribe.private_history`, `coscribe.file_history`, `coscribe.needs_permission`, `coscribe.runtime`, `coscribe.state_files`, `coscribe.thread_paths`, `coscribe.workflow_spec`.

## Invariants
- `WholeFileWrite` in `_revisions.py` uses `SingleFileCommit` for Word and PowerPoint packages. Only replacements add a receipt.
- On Windows, `reserve_files` holds a named mutex per resolved path until publication finishes. A busy Doc save must conflict before recovering history.
- `_document_commit.py` reserves file moves, dashboard and design writes, conversation cleanup and conversion publication through `document_files` and owns publication for Doc block saves and the approved PDF insert, including PDF recovery under the [commit contract](../../../../docs/document-lifecycle.md).
- Keep LangChain, LangGraph and the agent loop out of `tools`. Function signatures fix tool schemas
  (`docs/decisions/0001-fixed-cached-tool-list.md`, `tests/test_tool_schema_snapshot.py`).
- Approvals read every tool’s risk tier (`READ`, `WRITE_LOCAL`, `EXEC`, `EXTERNAL`) from `tool_metadata`.
- Recover interrupted panel saves via `_panel_commit.py` and `_document_commit.py` (see `tests/test_slide_recovery.py`).
- Share XLSX and PPTX digests across reads, guarded writes (including page rebuilds) and confirmed script outputs for one reader. Delegates and reviewers have separate observations. Compare under the same file lock as the save. See `tests/test_office_revision_checks.py`.
- File tools are scoped to the workspace root; the folder guard in `exec/script_guard.py` is not a
  security boundary (`docs/decisions/0002-approvals-not-a-sandbox.md`).
- A secret's value never reaches the model: `web/http_request.py` substitutes it after the call.
- Office files are compiled from whole-page sources (`docs/decisions/0010-office-files-are-compiled-from-whole-page-sources.md`).

## Tests
`tests/test_*_tool.py`, `tests/test_*_tools.py`, `tests/test_*_golden.py`, `tests/test_tool_schema_snapshot.py` and `tests/test_verified_whole_file_writers.py`. Each sub-component lists its own.

## Verify by hand
The file tools and conversions on Windows; connector permissions after a sign-in.

## Reviewed
2026-10-14 (first card).
