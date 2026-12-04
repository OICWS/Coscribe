# A renamed tool's kind is read from its original id (shipped)

Why: the rules that sort a tool into reads, searches, edits and writes (the transcript groups,
the evidence log, the "only looked" mention, the rewind warning, a workflow step's icon) read the
shape of the snake_case id (`read_`, `search_`, `_docx_`). Each rename family (decision 0063,
#1207) had to add a PascalCase copy of those rules; the Excel, PowerPoint and PDF renames would
have added three more.

## Shipped
- `coscribe.tool_titles.original_tool_id(name)`: the snake_case id a tool had before its
  rename, found from `RENAMED` (through every later rename); a tool never renamed is its own.
- `scripts/gen_tool_titles.py` writes the same mapping for the UI as
  `frontend/src/lib/toolOrigins.gen.json`; `toolLabels.ts` reads it as `originalToolId`.
  `tests/test_tool_titles.py` fails when the checked-in file is stale.
- The kind rules in `transcriptGrouping.ts`, `fileMentions.ts`, `messageActions.ts`,
  `plainSteps.ts`, `components/workflow/parts.tsx` and `runtime_lg/subagents.py` read the
  original id, and the PascalCase copies are gone. A later rename only adds its `RENAMED` rows.

## Not verified
- The app on Windows: the change is covered by the unit tests of each rule.

## Follow-ups
- Rename the Excel, PowerPoint, PDF and remaining tools (#1207 step 2).
