# Duet plans routine batches; the coordinator session oversees (shipped)

Why: the coordinator session's usage quota ran short; the maintainer asked that Duet and dots run
the daily loop, with the coordinator called back once a day (2026-12-17).

## Shipped
- Decision 0081 (changes 0080): Duet holds the planner role for routine work; the coordinator
  session is the overseer (daily direction check, release acceptance, real-key and browser checks,
  the merges the checklist leaves to it).
- `docs/workflow.md`: an Overseer role, the "Today" line, a "Planning a batch" section with the
  cases that stop at `needs-maintainer`, and the merge checklist's exceptions going to the overseer.

## Not verified
- Duet planning a real batch from #1341 alone; the first one will show it.
