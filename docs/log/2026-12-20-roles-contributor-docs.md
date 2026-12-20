# Bring the contributor docs and decision records in line with the 2026-12-19 roles (shipped)

Why: a doc audit of `main` at 67995a17 (2026-12-20) found the contributor docs still naming the
planner as merger, a green `test` as enough, and only one screenshot path, and decisions 0070,
0078, 0080 and 0081 still reading as current after #1660 changed the roles.

## Shipped
- Decision 0087 records the roles of #1341 "Decided" (2026-12-19) and #1660, and supersedes
  0070, 0078, 0080 and 0081 in their status lines and index rows.
- `CONTRIBUTING.md`: points to `AGENTS.md`, lists what `check.sh` runs, names the six required
  checks, adds the `@codex review` step and `Screenshots: dots`, and leaves merging to
  `docs/workflow.md`.
- `office-agent/CLAUDE.md`: required checks, the `Screenshots: dots` path and its red check,
  the hot-file overlap goes to the planner, what a revert PR needs, the full card list, and the
  Claude Code-only sections are marked as such.
- `docs/start-guide.md`, the PR and issue templates and `docs/manual-checks.md` follow.

## Not verified
- Who opens the revert when `main` is red is left for Collins; the docs say only what the PR needs.
- No local pytest run (no project environment in this session); CI runs the doc tests.

## Follow-ups
- `.github/workflows/pr-text.yml` still says `signature-lines` is not a required check.
