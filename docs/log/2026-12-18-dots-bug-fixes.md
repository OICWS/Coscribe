# dots plans the fixes for the bugs it finds (shipped)

Why: the maintainer decided on 2026-12-18 (#1341 "Decided") that dots plans bug fixes directly,
bugs only: it records each bug and its fix plan in the bug tracker (#1609) and writes the prompts for a separate Codex chat for bug fixes; every fix carries a regression test from dots's sample file; Duet's triage now covers
dots's other findings.

## Shipped
- `docs/workflow.md`: dots's description under "Roles" and a paragraph at the end of
  "Reports from dots" on how a bug's fix is recorded, planned, handed over and merged, and a line in
  the merge checklist's *Scope* item for bug-fix PRs.

## Not verified
- Nothing to run: a documentation change.
