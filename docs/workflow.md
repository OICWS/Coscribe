# How work is planned, assigned, reviewed and merged

The working rules agreed on 2026-12-11 (maintainer, in #1341, #1345 and the planner's handoff).
`AGENTS.md` points here; the rules for one change (branches, checks, commits) are in
`office-agent/CLAUDE.md`, "how a change reaches `main`".

## Roles

- **Maintainer**: decides anything labelled `needs-collins`, merges frontend PRs, and is the only
  one who raises the limits of decision 0009 and adds `loosening-approved`.
- **Planner**: keeps the Plan issue in order, assigns work, accepts results, merges accepted
  backend PRs. Does not write the fix for a PR that fails acceptance.
- **Executor**: claims issues and does the work. Never merges.

Today: the maintainer is Collins; the planner is the coordinator session; the executors are
**Duet** (a Claude Code session, label `duet`) and **Codex** (label `codex`, task cards written by
the planner). Change this line, not the rules, when it changes.

## Plan, assign, claim

1. Work comes from an issue labelled with the executor's label and is a sub-issue of the Plan issue
   (#1341). Only the planner reorders the Plan; an executor proposes a change in a comment there.
   Anything that changes the frontend goes to Duet only; Codex takes backend work, preferably
   clear and demanding. A Codex task card states its difficulty (small / demanding); the
   maintainer picks the model when starting it.
2. Every open issue has a **type** (`Bug`, `Feature`, `Task`) and a **status**: `Backlog` (not
   assigned), `Todo` (assigned), `In progress` (claimed with a comment "starting"), `In review`
   (its PR is open, with `Closes #N`), closed as `Done` or `Not planned`. Set both through the REST
   API: `gh api -X PATCH repos/OICWS/Coscribe/issues/N -f status="In progress" -f type=Task`.
   An issue that must wait for another records it under Relationships as "blocked by".
3. An executor starts each of its GitHub comments with its prefix (`[Duet]`), and keeps one status
   comment per issue on the Plan issue, edited in place.

## Decisions

4. A disagreement goes in the issue or PR with the `needs-collins` label; the maintainer decides.
5. **Every decision the maintainer makes is recorded** in the related issue or PR, whether they
   took the AI's recommendation or chose something else. It starts `**Decision:**` and states the
   question, the options offered, what was chosen and by whom, and why in a short line. That keeps
   every session working from the same decisions, not from its own private chat.

## Review and merge

6. **Acceptance** = CI green and a clean Codex review of the head commit. A PR that fails it gets
   the reason in a PR comment from the planner; the executor makes the fix.
7. **Merge**: an accepted PR that does not touch the frontend is merged by the planner, in order.
   A PR that touches `office-agent/frontend/src/` is merged by the maintainer and shows screenshots
   in its description (`scripts/screenshots.py` checks it). Nobody pushes to `main` or enables
   auto-merge.
8. **Leftovers** go in `docs/plan.md`, or in a new issue only where `AGENTS.md` asks for one.
   Closing an issue as done says in one line where it shipped and where any leftover is recorded.
