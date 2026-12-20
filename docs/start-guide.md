# Start here: from invite to first pull request

For a new person and their own Claude Code or Codex session. The rules live in
[`CONTRIBUTING.md`](../CONTRIBUTING.md), [`AGENTS.md`](../AGENTS.md) and
[`office-agent/CLAUDE.md`](../office-agent/CLAUDE.md); this page only gives the order.

1. **Accept the invite.** You join `OICWS/coscribe` as a collaborator, not a fork, so CI and
   the ruleset apply to you as to everyone.
2. **Clone, then set your identity before the first commit.** A fresh clone or cloud
   container may carry another identity (Claude's), and commits would be authored as it:
   ```bash
   git config user.name "<your GitHub login>"
   git config user.email "<id>+<login>@users.noreply.github.com"   # id: https://api.github.com/users/<login>
   ```
   Never copy someone else's identity. A commit, PR title or PR description has no
   `Co-authored-by`, session link or "Generated with" line; the `PR text` check fails the PR.
3. **Set up** as in [`README.md`](../README.md) (a venv in `office-agent/.venv`, `npm install`
   in `office-agent/frontend`). Then run `cd office-agent && bash scripts/check.sh --fast`;
   it must pass before you change anything. `scripts/check.sh` finds `.venv` itself, but
   `pytest` on its own needs the venv active (or call `.venv/bin/python -m pytest`).
   The fast check needs no model key.
4. **Read, in this order:** `AGENTS.md`, all of `office-agent/CLAUDE.md`,
   [`docs/workflow.md`](workflow.md), `docs/plan.md` and
   [`docs/decisions/README.md`](decisions/README.md). Read a decision record before touching
   anything an invariant in `AGENTS.md` covers, and
   [`0007`](decisions/0007-working-with-more-than-one-human.md) for how people and sessions
   share the work.
5. **Pick an issue the planner or Collins assigned to you and claim it** as `docs/workflow.md`,
   "Starting a task", says (status `In progress`, then an early PR with `Closes #N`). Owner labels
   are for agent sessions; a person writes `Contributor: human` on its own line under `## Area`. The open issues and PRs are the
   board; a new task uses
   [`.github/ISSUE_TEMPLATE/session_task.md`](../.github/ISSUE_TEMPLATE/session_task.md).
   Start with a docs or tests task; leave invariant paths to an experienced contributor.
6. **Branch `<area>/<slug>`** (areas: runtime, tools, server, workflows, code, secrets,
   frontend, desktop, docs, ci, evals), from a fresh `origin/main`. If `git fetch` looks stale behind a
   proxy, cross-check with `git ls-remote origin main`.
7. **Make the change, small and in one area,** with its test, and stop when the issue's done-when
   holds, inside its budget (`docs/workflow.md`, "Scope, verification and stopping"). Add
   `docs/log/<date>-<slug>.md` in the same PR (format: [`docs/log/README.md`](log/README.md))
   and update `docs/plan.md` if the open work changed.
8. **Push and open a draft PR** titled `[area] goal`, filling
   [`.github/PULL_REQUEST_TEMPLATE.md`](../.github/PULL_REQUEST_TEMPLATE.md): the issue
   (`Closes #N`), a "Touches:" line, and a plain "Not verified" section.
   [Check the owner, labels and Development](workflow.md#check-the-pr-against-github).
   A change to `office-agent/frontend/src/` also needs images under `## Screenshots`, or the line
   `Screenshots: none (<why>)`; `PR text` fails without one. `Screenshots: dots` asks dots to
   capture the final head instead, and the check stays red until the images are added.
   The attribution header and footer a cloud session's GitHub integration adds to the
   description are removed by `PR text` itself before it checks, and from issues, comments and
   reviews by `strip-footer.yml` (`office-agent/scripts/strip_footer.py`).
   Name the documents you checked: `python office-agent/scripts/doc_impact.py` lists the ones
   your change can make untrue; change each or add `Docs checked: <path> (<why it still holds>)`
   to the description, or the `docs-checked` job of `PR text` stays red. A change that loosens
   a limit (a worse ratchet number, a raised budget, an import exception) keeps its `loosened`
   job red until the description has a `Loosened:` line and the maintainer adds the
   `loosening-approved` label.
9. **Keep it current** with `git merge origin/main`; never rebase or force-push an open PR.
   Fix a red `test` check before asking for review.

## Who reviews and merges

Collins has final say. Follow the [merge checklist](workflow.md#review-and-merge).
dots accepts and squash-merges eligible batch PRs. Quality independently accepts and
squash-merges qualifying #1609 Bug PRs. Collins designates a reviewer for other PRs.
For frontend changes, dots captures the current head and Collins sees the applicable
screenshots before merge. Executors never merge their own PRs or enable auto-merge.
Nobody pushes to `main`. Every code PR needs a clean
Codex review. Comment `@codex review` after the last push. The `independent-review` job
of `PR text` passes once Codex has reviewed that commit with no unresolved findings.
Only changes entirely within the documentation paths in `office-agent/scripts/ci_scope.py`
are exempt. Test changes and mixed changes still need review.

## A red ratchet

`bash scripts/check.sh` compares numbers about the code (file length, deep imports, ...) with
`office-agent/quality/baseline.json`. If one got worse, fix the code. Never run
`scripts/ratchet.py --update --accept-worse` and never edit the baseline upward: only the
maintainer does.
