# The workflow names the current division of work (shipped)

Why: on 2026-12-22 Collins moved the main implementation away from Codex and let dots open
fixes for the defects it confirms (#1341 "Decided"). The roles in `docs/workflow.md` still said
that Codex implements every batch and that dots never opens a pull request.

## Shipped
- `docs/workflow.md`: the executors are whoever Collins assigns in #1341. Codex reviews every
  pull request and implements when assigned. dots may fix confirmed defects outside the current
  batch, grouped by component and with at most 5 of its pull requests open. Duet stays the only merger (decision 0089).

## Not verified
- Nothing to run: text only.

## Follow-ups
- #1771 describes the 2026-12-19 roles and needs a rework or closing.
