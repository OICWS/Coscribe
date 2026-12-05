# The top-level docs catch up with the work merged on 12-01 to 12-04 (shipped)

Why: the recurring docs check. The living documents were checked against what merged after #1182
(the tool id renames to Glob, Grep, the file and Word tools, saved logins in the Browser panel,
the first-run tour and Getting started, Auto mode's static gate, the docs site redesign, the
model catalog from models.dev, desktop startup recovery).

## Shipped
- `README.md`: the user docs are in English and Chinese, not nine languages (#1225 retired seven
  translations). A first start asks for the workspace first, then the tour ends in
  Settings › Providers (#1211), where the steps had the provider first.

## Not verified
- Nothing to run; wording checked against `site/_docs/content/`,
  `frontend/src/components/onboarding/` and `FirstWorkspaceDialog.tsx`.

## Follow-ups
- `docs/plan.md`, `office-agent/README.md`, `ARCHITECTURE.md`, `SECURITY.md` and
  `office-agent/evals/README.md` were not checked: open PRs #1229 to #1233 change them. In
  `docs/plan.md`, "the other eight languages follow" no longer holds (two languages now) and the
  transcript-labels item names Word tools by their old ids.
