# Codex and Planner may have 8 open pull requests each (shipped)

Why: the maintainer upgraded the GitHub plan to run more jobs at a time, and fewer than 20 were
running, so the limit of 5 held both back without need.

## Shipped
- `max_open` in `scripts/pr_labels.toml` sets the limit per owner label: 8 for `codex` and
  `planner`, 5 for the others. The brake stays at 100 waiting runs.

## Not verified
- none
