# The assignment, review and merge rules are in the repository (shipped)

Why: the rules agreed on 2026-12-11 lived only in comments on #1341 and a handoff note.

## Shipped
- `docs/workflow.md`: roles (maintainer, planner, executor, and who fills them today), the Plan
  issue, issue type and status, claiming, acceptance, who merges, and recording the maintainer's
  decisions (question, options, choice, why).
- `AGENTS.md`: a short section and a layout row pointing to it; "Never merge a PR or push to
  `main`: the maintainer merges." and "The maintainer decides splits of work and merges." are
  changed. `office-agent/CLAUDE.md` and `docs/start-guide.md` say the same, by pointer.
- Decision 0070 narrows 0006 (who merges) and lists the retired wording.

## Not verified
- Nothing enforces who merges; it stays a written rule (as in 0006).
- The screenshots rule in `docs/workflow.md` is enforced by the check from #1344, which may merge after this PR.

## Follow-ups
- None.
