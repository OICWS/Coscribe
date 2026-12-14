## What and why

<!-- What changes, and the reason. Link the issue if there is one. -->

## Issue

<!-- Use `Closes #N` for the task delivered. Verify Development. `Part of #N` gives context only. For partial work say here what remains open. Use `none: <why>` only for a small change (under about 200 lines, no hot file or invariant path). -->

## Area

<!-- Add one agent owner label or write `Contributor: human` here on its own line. Add change and applicable topic labels. If you lack access, list needed labels in Follow-ups. See docs/workflow.md. -->
<!-- runtime / tools / server / workflows / code / secrets / frontend / desktop / docs / ci / evals: one area per PR; the title is `[area] goal` and the branch `<area>/<slug>` (the `PR text` check reads them) -->

## How it was checked

- [ ] `cd office-agent && bash scripts/check.sh` passes, or CI is green (frontend `tsc -b` and build, oxlint, ruff, mypy, pytest)
- [ ] A test fails without this change; `PR tests` checks it (or a `Fails before: <why>` line)
- [ ] A UI change was looked at in the running app (screenshots below)
- [ ] `docs/log/<date>-<slug>.md` records what shipped (and `docs/plan.md` is updated if the open work changed)

## Independent review

<!-- Only if the change touches an invariant path (office-agent/CLAUDE.md): comment `@codex review` after the last push; the `independent-review` check passes when Codex has reviewed the head commit with no unresolved findings, and nothing goes here. Where Codex can't review it: the link to the GitHub review posted on this pull request by a session that did not write the change (https://github.com/OICWS/coscribe/pull/<n>#pullrequestreview-<id>); the `independent-review` check reads it. Otherwise: not needed. -->

## Follow-ups

<!-- What is left, and where it is recorded (docs/plan.md or an issue). A change to the plan you could not make on GitHub yourself (a new issue, a blocked-by, a status): write it here for the planner. Otherwise: none. -->

## Not verified

<!-- What you could not test (a real account, a real Windows machine, a vendor flow). Say so plainly, and say if a script could check it on Windows. -->

## Screenshots

<!-- Required when the PR changes office-agent/frontend/src/ (not its tests) or the desktop app's UI: images of the change, before and after where something changed, light and dark where colours changed. A change with nothing visible (types, a refactor, tests only) writes one line instead: `Screenshots: none (<why>)`. The `screenshots` step of the PR text check fails without one or the other (office-agent/scripts/screenshots.py). -->
