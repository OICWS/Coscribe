# dots reports daily in one issue, and the planner triages it (shipped)

Why: dots, an always-on OpenAI agent with a Linux computer and a browser, can test the web app,
watch competitors, collect test files and chase flaky tests around the clock. The maintainer wants
it to help without directing Codex or Duet, so its findings must pass through the planner.

## Shipped
- `docs/workflow.md`: dots in "Roles" (not an executor), `[dots]` comment prefix, and a new
  section "Reports from dots": one daily report plus urgent comments in the dots report issue,
  and the planner's daily triage table and `[Planner] Triaged through <date>` comment.

## Not verified
- The routine has not run yet; the dots report issue opens on 2026-12-17 (the day's five new
  issues were used).

## Follow-ups
- None.
