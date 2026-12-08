# ListSlideOptions takes the place of four PowerPoint list tools (shipped)

Why: #1207 step 6. Four tools that each returned a static list of names cost four entries in the
provider-cached tool list; one tool with a `kind` does the same.

## Shipped
- `ListSlideOptions(kind)` returns the names AddShape (`shapes`), AddIcon (`icons`),
  SetTransition (`transitions`) or AddAnimation (`animations`) accepts; an unknown kind is
  refused with the four kinds listed (`tools/office/pptx/wrappers_shapes.py`, `toolkit.py`).
- `ListShapeTypes`, `ListIcons`, `ListTransitions` and `ListAnimations` are gone; their ids and
  the older snake_case ones are in `RENAMED` and reach ListSlideOptions. The tool docs, error
  messages and the pptx-editing skill name the new tool.

## Not verified
- With a real model; on Windows.
- A call by an old id gets its `kind` from `IMPLIED_ARGUMENTS` (added with Agent's
  `run_in_background`, 2026-12-08-agent-in-background.md).

## Follow-ups
- Agent with `run_in_background` and TaskStop (the rest of step 6).
