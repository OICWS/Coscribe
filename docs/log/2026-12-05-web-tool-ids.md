# The web and picture tools take their Claude Code style ids (shipped)

Why: #1207 step 2, after the file, Word, Excel, PowerPoint, PDF and browser tools (#1224, #1228,
#1232, #1238, #1241, #1243); decision 0063.

## Shipped
- `web_search` is `WebSearch`, `read_web_page` `WebFetch`, `http_request` `HttpRequest`,
  `list_secrets` `ListSecrets`, `search_images` `SearchImages`, `search_licensed_images`
  `SearchLicensedImages`, `download_image` `DownloadImage`, `look_at_page` `ViewPage`,
  `look_at_image` `ViewImage`, `measure_picture` `MeasurePicture`, `save_design_system`
  `SaveDesignSystem`, `request_folder_access` `RequestFolderAccess` and `list_artifacts`
  `ListArtifacts`. Every old id is in `RENAMED`.
- The kind rules read the original id (#1230), so none changed. The transcript's wording for four
  of them (`TOOL_SUMMARIES`) is keyed by the new ids.
- Names that only look like a tool id kept theirs: a provider's `web_search` capability, Codex's
  `web_search` setting and the `web_search.json` table.

## Not verified
- On Windows (no platform-specific code). A real model run with the new names.

## Follow-ups
- Scripts, background tasks, sub-agents and waits, then the rest, in `docs/plan.md`.
