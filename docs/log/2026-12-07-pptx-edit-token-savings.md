# PPT editing loop spends fewer tokens per edit (shipped)

Why: §37's 9.3M-token task was the XML/script route; the plain tool route had
its own per-call waste -- a 95-token scope note repeated on every
ReadPresentation, an EditTableCell result that said nothing about what the
cell now holds (so writes were confirmed by re-reading the deck), and N cell
updates costing N calls and N saves.

## Shipped
- `EditTableCell` echoes the written `text` in its result
  (`tools/office/pptx/shape_tools.py`); its description says a re-read is not
  needed to confirm.
- `ReadPresentation` appends `_SCOPE_NOTE` only on each agent's first read
  (keyed by `runtime.current_agent`, so a sub-agent's first read still has it): 414 characters / 95 cl100k tokens
  removed from every later read.
- New `EditTableCells(path, slide, shape_index, edits)`: a JSON array of
  `{row, col, text}` objects, every entry validated before any write (a bad
  entry leaves the file byte-identical), duplicate cells refused, one save,
  every written cell echoed. Appended last in `_TOOLS` so the pptx schemas
  before it keep their cached prefix. Measured on a 12-cell update: 1,008 -> 559 cl100k
  tokens of args+results (-45%), 12 calls -> 1, 12 saves -> 1.
- Both table cell tools keep a rewritten cell's font (face, size, colour,
  bold), which `clear()` used to drop, and refuse a cell hidden under a merge.
- `pptx-editing/SKILL.md`: the one-pass loop (read once with `slide`, batch
  the edits, trust the echo, look at changed slides once only where the look
  changed) and `EditTableCells` in the Tables section; `pptx-pages`'
  small-edit list names it too. A first wording ("verify once at the end")
  made 07 edit-deck cost 22% more; the measurements are in PPTX_DESIGN §39.
- Tests: 10 new in `tests/tools/office/pptx/` (echo, one-save count, bad entry
  leaves the bytes unchanged, malformed/duplicate/non-table refusals,
  first-read-only note); tool schema snapshots and the generated frontend
  tool titles regenerated. Decision: `office-agent/PPTX_DESIGN.md` §39.

## Not verified
- A task with a large table update, where the batch would show; the two
  edit tasks measured change two cells each.
- A batch-edited deck opened in real PowerPoint on Windows; the tests re-open
  it with python-pptx only.

## Follow-ups
- The scope note is not re-injected after auto-compaction clears the first
  read's result; the skill carries the same rule meanwhile.
- Other edit tools (`EditSlideText`, `EditShape`) still return no echo of
  what they wrote and have no batch form.
- Both also in `docs/plan.md`.