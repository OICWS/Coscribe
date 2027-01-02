# An open PR takes in main only when it has to (shipped)

Why: #2181 changes one line. It passed two merge candidates on 2026-12-31, then merged `main` in
six times without a conflict. Four of those were pushed, and each ran CI and Codex again. Nothing
required it, but the rules read as if they did.

## Shipped
- `office-agent/CLAUDE.md`, `CONTRIBUTING.md` and `docs/workflow.md` say when to merge `main` into an
  open PR: a conflict, code it needs, or a check that asks.
- `docs/coordination.md`: acceptance holds after a clean merge of `main` that leaves the changes the same.

## Not verified
- None.

## Follow-ups
- None.
