## What and why

<!-- What changes, and the reason. Link the issue if there is one. -->

## Issue

<!-- Use `Closes #N` for the task delivered. Verify Development. `Part of #N` gives context only. For partial work say here what remains open. Use `none: <why>` only for a small change (under about 200 lines, no hot file or invariant path). -->

## Area

<!-- Add one agent owner label or write `Contributor: human` here on its own line. Add change and applicable topic labels. If you lack access, list needed labels in Follow-ups. See docs/workflow.md. -->
<!-- runtime / tools / server / workflows / code / secrets / frontend / desktop / docs / ci / evals: one area per PR; the title is `[area] goal` and the branch `<area>/<slug>` (the `PR text` check reads them) -->
<!-- Add a `Touches:` line naming the hot files you expect to edit (docs/workflow.md, "Starting a task"). -->

## How it was checked

- [ ] `cd office-agent && bash scripts/check.sh` passes, or CI is green (frontend `tsc -b` and build, oxlint, ruff, mypy, pytest)
- [ ] A test fails without this change; `PR tests` checks it (or a `Fails before: <why>` line)
- [ ] A UI change was looked at in the running app (screenshots below)
- [ ] `docs/log/<date>-<slug>.md` records what shipped (and `docs/plan.md` is updated if the open work changed)
- [ ] Each document `python office-agent/scripts/doc_impact.py` lists is changed, or named on a `Docs checked: <path> (<why it still holds>)` line (the `docs-checked` job reads it)

## Independent review

<!-- Unless every changed file is documentation under office-agent/scripts/ci_scope.py, comment `@codex review` after the last push. The independent-review check requires a clean Codex review of the current head. A link here cannot satisfy it. -->

## Follow-ups

<!-- What is left, and where it is recorded (docs/plan.md or an issue). A change to the plan you could not make on GitHub yourself (a new issue, a blocked-by, a status): write it here for the planner. Otherwise: none. -->

## Not verified

<!-- What you could not test (a real account, a real Windows machine, a vendor flow). Say so plainly, and say if a script could check it on Windows. -->

## Screenshots

<!-- Required when the PR changes office-agent/frontend/src/ (not its tests): images of the change, before and after where something changed, light and dark where colours changed. A change with nothing visible (types, a refactor, tests only) writes one line instead: `Screenshots: none (<why>)`. `Screenshots: dots` asks dots to capture the final head (docs/workflow.md, "Review and merge", item 5); the check stays red until the images are here. The `screenshots` step of the PR text check fails without an image or the none line (office-agent/scripts/screenshots.py). Show desktop UI changes here too, though the check does not read them. -->
