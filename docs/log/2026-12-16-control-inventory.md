# The frontend card names the shared controls (shipped)

Why: screens drew their own switches, buttons, fields, selects, dialogs and menus, so parts of the
app looked like another product (#1378, "the frontend looks like one product", task 2).

## Shipped
- `office-agent/frontend/AGENTS.md` has a "Controls" section: the shared switch, buttons, text
  fields, choices, dialogs and menus, and the file of each.
- The pull request lists every place that builds its own instead, grouped by kind, with the
  smallest fix for each; the planner turns the list into tasks.

## Not verified
- No behaviour change, so nothing to run beyond the checks.
