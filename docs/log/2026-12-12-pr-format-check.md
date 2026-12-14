# The PR text check reads the title, branch and template sections (shipped)

Why: the PR format lived only in the template and in memory; recent pull requests used other
headings, titles without `[area]` and branches outside `<area>/<slug>` (#1347).

## Shipped
- `office-agent/scripts/pr_format.py` (tests in `tests/test_pr_format.py`), a step of the
  `signature-lines` job in `.github/workflows/pr-text.yml` after `strip_footer.py`: the title is
  `[area] goal` and the branch `<area>/<slug>` with an area from one list (runtime, tools, server,
  workflows, code, secrets, frontend, desktop, docs, ci, evals); the description has `## What and
  why`, `## Issue`, `## Area`, `## How it was checked`, `## Follow-ups` and `## Not verified`, each
  with text beyond the template (an unticked template checklist does not count); `## Issue` holds
  `Closes #N`, `Part of #N` or `none: <why>`. `## Screenshots` stays with `screenshots.py`.
  Dependabot's pull requests are exempt. The failure lists every missing item.
- `## Follow-ups` is required too, beyond the issue's list: #1363 added it to the template after
  the issue was written, and `docs/workflow.md` relies on it for Codex's requests to the planner.
- The area list in `office-agent/CLAUDE.md`, `docs/start-guide.md` and both templates now matches
  the script's (`ci` and `evals` added); a test compares `office-agent/CLAUDE.md` with it.

## Not verified
- Nothing outside GitHub; the check runs on Linux CI only.

## Follow-ups
- Pull requests opened before this one lack `## Follow-ups` and fail the step on their next push or
  edit until the section is added; `PR text` is not a required check.
