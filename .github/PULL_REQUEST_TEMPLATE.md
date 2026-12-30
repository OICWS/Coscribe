## What and why

<!-- What changes, and the reason. Link the issue if there is one. -->

## Issue

<!-- `Task: <ID>` from the Plan issue (several: `Task: 49-3, 49-4`), or `Fixes bug N in #<register>`. Then use `Closes #N` for the task delivered. Verify Development. `Part of #N` gives context only. For partial work say here what remains open. Use `none: <why>` only for a small change (under about 200 lines, no hot file or invariant path). -->

## Area

<!-- If the Task ID does not name the owner, write `Owner: <name>` here on its own line. A human contributor writes `Contributor: human` instead. Add change and applicable topic labels. If you lack access, list needed labels in Follow-ups. See docs/workflow.md. -->
<!-- runtime / tools / server / workflows / code / secrets / frontend / desktop / docs / ci / evals: one area per PR; the title is `[area] goal` and the branch `<area>/<slug>` (the `PR text` check reads them) -->

## How it was checked

- [ ] `cd office-agent && bash scripts/check.sh` passes, or CI is green (frontend `tsc -b` and build, oxlint, ruff, mypy, pytest)
- [ ] A test fails without this change; `PR tests` checks it (or a `Fails before: <why>` line)
- [ ] A UI change was looked at in the running app (screenshots below)
- [ ] `docs/log/<date>-<slug>.md` records what shipped (and `docs/plan.md` is updated if the open work changed)

## Independent review

<!-- Unless every changed file is documentation under office-agent/scripts/ci_scope.py, comment `@codex review` after the last push. The independent-review check requires a clean Codex review of the current head. A link here cannot satisfy it. -->

## Follow-ups

<!-- What is left, and where it is recorded (docs/plan.md or an issue). A change to the plan you could not make on GitHub yourself (a new issue, a blocked-by, a status): write it here for the planner. Otherwise: none. -->

## Not verified

<!-- What you could not test (a real account, a real Windows machine, a vendor flow). Say so plainly. Start each line with `Windows`, `Office`, `real model` or `external account`, and say if a script could check it on Windows. -->

## Screenshots

<!-- Required when the PR changes office-agent/frontend/src/ (not its tests) or the desktop app's UI: images of the change, before and after where something changed, light and dark where colours changed. A change with nothing visible (types, a refactor, tests only) writes one line instead: `Screenshots: none (<why>)`. The `screenshots` step of the PR text check fails without one or the other (office-agent/scripts/screenshots.py). -->
