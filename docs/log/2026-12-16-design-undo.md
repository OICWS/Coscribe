# A panel edit to an artboard keeps its undo across a stop (shipped)

Why: the design route wrote the page before it kept the edit's undo step (#1381, part 1 of the
lifecycle checks from #1503). An app that stopped between the two left a changed page the panel
could not take back.

## Shipped

- `conversation/board_edits.py` gains `plan_board_edit` (what an edit would write, without writing
  it); `commit_board_edit` writes it with its undo step.
- `conversation/board_undo.py` gains `intend_undo`: the step is written as pending, with a hash of
  what the edit writes, before the page. Reading the history counts a pending step only when its
  file holds exactly that source; otherwise it is dropped, so an edit that never landed or a later
  change by anything else is never taken back by it.
- `web/routes/design.py` plans the edit, writes the pending step, writes the page, then the note for
  coscribe and the kept step.
- `tests/web/test_design_undo_interrupted.py` stops the route before and after the page is written,
  and with a change by something else after the stop.

## Not verified

On Windows only through CI; no real process exit (the stop is an injected exception).

## Follow-ups

- The note that tells coscribe of a panel edit is still written after the page; a stop there loses
  that one note (the page and its undo stay consistent).
