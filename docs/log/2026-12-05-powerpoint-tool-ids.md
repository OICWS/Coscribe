# The PowerPoint tools take their Claude Code style ids (shipped)

Why: #1207 step 2, the PowerPoint family after the file, Word and Excel tools (#1224, #1228,
#1232); decision 0063.

## Shipped
- The 43 PowerPoint tools take the ids their titles already had (`read_pptx` is
  `ReadPresentation`, `write_pptx` `WritePresentation`, `build_pptx_from_pages`
  `BuildPresentation`, `edit_pptx_shape` `EditShape`, `list_pptx_transition_types`
  `ListTransitions`, ...). Every old id is in `RENAMED`; the toolkit methods keep their names.
- The kind rules read the original id (#1230), so none changed. Two places that compared a stored
  call's name with the deck build's id now normalise it: the Outputs panel's page sources
  (`activity.py`) and the draft pages of an unfinished build (`draftPages.ts`). The transcript's
  own wording for six PowerPoint steps (`TOOL_SUMMARIES`) is keyed by the new ids.
- `search_tools` words: "deck", "ppt" and "powerpoint" also mean "presentation", "make" means
  "write" or "add" ("make a chart" still leads with the chart tools) and "stock" means
  "licensed" ("stock price chart" now lists the licensed image search third of four). With "Slide" in a dozen tool names, "make slides" and
  "slide deck" otherwise lost `WritePresentation`, and with "Image" in five, "stock photo" lost
  `search_licensed_images` (`tests/test_tool_search_recall.py`).
- `PPTX_DESIGN.md` keeps its sections' old ids, with a note that `RENAMED` maps them.

## Not verified
- On Windows (no platform-specific code). A real model run with the new names.

## Follow-ups
- The PDF and remaining families, in `docs/plan.md`.
