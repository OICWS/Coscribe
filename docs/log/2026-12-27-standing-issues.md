# Standing issues, recurring maintenance and an answer-only @claude (shipped)

Why: the plan issue and the bug registers only grew, recurring work had no owner, and "Not verified"
lines were left behind (maintainer, 2026-12-27; decision 0100).

## Shipped
- Three new issues: current roles and temporary rules (#2063), recurring maintenance (#2064) and a bug
  register that starts with the three defects still open (#2065).
- `docs/workflow.md`: what each standing issue holds, what agents decide and what goes to the maintainer,
  and how unverified lines are collected and tested in batches. `AGENTS.md` points to #2063.
- `.github/workflows/claude.yml`: `@claude` answers and cannot push. The job's token reads the code only.

## Not verified
- external account: the `@claude` change runs only from `main`, so its first reply after the merge is the test.

## Follow-ups
- #1609, #1898, #1539 and #2004 close once dots uses the new issues. #1341 closes with Batch 48.
