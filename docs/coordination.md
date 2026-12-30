# Planning, assigning, testing and merging

For the planner, coordinator, tester and merger. Everyone else needs only [workflow.md](workflow.md).
[#2063](https://github.com/OICWS/Coscribe/issues/2063) says who has each role. A role here is never one of an agent's sessions: Collins
decides which session does what. Only Collins names a replacement for the merger (decision 0089).
None of these roles may spend, publish or loosen a check on its own. Coscribe MCP packages reach PyPI and the
MCP Registry only through the `MCP release` workflow, which waits for Collins to approve its
`pypi` environment (`office-agent/packages/coscribe-mcp/RELEASING.md`).

## The Plan issue

It holds one batch of at most about 25 tasks, one row each:

| ID | Owner | Task | Files | Depends on | Done when | Tier, budget | Status, PR |
|---|---|---|---|---|---|---|---|
| 49-1 | codex | Word form fields keep their style (#N) | `tools/office/docx/` | none | the sample reopens unchanged | normal, small | open |

- The ID is `<batch>-<number>` and is never used again. A task that needs two PRs becomes two rows, such as
  `49-1a` and `49-1b`.
- A row has one owner, or none while it waits. Never two. No executor assigns
  itself, and no label or issue status claims a task.
- Split work by component (`docs/components.md`), so two owners never change the same files. A task that needs more
  than about 600 changed lines, or has two topics, becomes two rows. Where
  that cannot be avoided, one row depends on the other.
- Above the table: the batch's goal, open questions and decisions in force. Commit and run numbers,
  test counts and progress go in the PR.
- A row with no PR after two days goes back to the coordinator.
- The issue closes with its batch, and the next batch gets a new one. `docs/plan.md` is the only document
  that names its number. A task too large for a row gets its own issue, linked from the row.

## Planning a batch

The planner prepares the next batch with Collins. Its goal and order change only with Collins's agreement. The
coordinator assigns, splits and reorders rows within that goal, and never relaxes a done-when.

- Take the goal from the evidence: open issues, the bug register, the daily report. Write each done-when so that
  someone else can repeat the check.
- Make a batch as large as the goal and the 25 rows allow. Put independent work where a
  dependency would otherwise make someone wait.
- Accept or send back an executor's audit or design comment within the goal of its issue. Close an issue
  whose done-when holds, with one line on where it shipped.
- Stop and label `needs-maintainer` for anything the decisions in the Plan issue do not
  settle: a change of direction or of the pillar order, a new large design or its first slice over two days,
  relaxing a done-when gate, a release or publication, or spending on a paid model route.
- **When the batch ends**, batch acceptance samples it: an agent that built none of it takes some of the
  rows and checks their done-when on `main`. What fails goes to the bug register before the issue closes.

## Issues

- An issue outside the Plan is for a goal, a design or a defect that needs more than a row. It has a type
  (`Bug`, `Feature` or `Task`), its parent, and **blocked by** where real. Its body says what is true now.
- One idle for 30 days is closed, merged into another or moved to a line in `docs/plan.md`.
- Keep an umbrella open until its owner has verified the combined outcome and recorded what is left
  (decision 0075).
- Recurring work lives only in #2064. Its results go in a PR, the bug register or the daily report. Work that a
  workflow already does is only linked. A task has at most one unmerged PR and posts nothing when it
  finds nothing.
- The bug register is replaced when it reaches 100 rows. A decision that Collins makes is recorded in the related body.

## Daily report

#1533 gets one `[<name>] Daily report` a day from the tester: Web test sessions, research
proposals and assigned measurements. There are no hourly reports. Data loss, a security problem or a
broken `main` is reported at once as `[<name>] Urgent`. The coordinator looks for these with every PR check, and
at least every four hours while working.

A confirmed defect goes straight to the bug register: one row, plus a `[<name>] Bug N` comment with the steps, the
sample file and the proposed fix. Fixes in one component share one PR. A fix leaves alone the files that a
row of the current batch is changing.

Once a day the coordinator goes through the findings since the last triage and replies in one comment,
`[<name>] Triaged through <date>`, with one line per finding:

| Finding | Goes to |
|---|---|
| Already tracked | That issue or PR, if it adds evidence |
| A user problem with evidence | A row or a new issue. A confirmed defect: the bug register |
| A choice for the maintainer | That issue, with `needs-maintainer` |
| Evidence missing | A question in the triage comment |
| A competitor change or an idea | A line in `docs/plan.md`, or nothing |
| A real test file | Check its licence and content first |
| Not worth acting on | Dropped, with the reason |

## What could not be verified

At the merge the merger adds each `Windows` or `Office` line of "Not verified" to the matching scenario in #2024,
without a second row for the same scenario. `real model` lines are tested in the weekly quality run
(#2064). Windows and Office lines are tested together on Collins's computer, when Collins starts the
run: before a release or once about five important scenarios wait, at most weekly. The result is one comment. The
merger then deletes the lines that passed, and failures go to the bug register. A manual check done
for the second time becomes a script where it can.

## Merging

**Acceptance** requires green CI and a clean independent Codex review of the head commit. The merger also
reads the diff against the task's done-when and sends back anything outside it for a split. The
executor makes the fix. A push runs only the quick checks: the browser tests and the merged tree on
Linux and Windows run once, in the merge candidate (decision 0092).

1. **Test a group on the latest `main`, then merge it one at a time.** Finish one merge before
   starting the next. Every PR passes the merge candidate before it merges. This needs no push to the
   branch, so Codex's review of the head still counts. Resolving a conflict does change the head, which then needs
   CI and Codex again. The merger dispatches
   [Merge candidate](../.github/workflows/merge-candidate.yml) on `main` for one accepted PR
   or a space-separated batch in squash-merge order. For example, from a current checkout run
   `gh workflow run merge-candidate.yml --ref main -f pulls="123 124 125"` with the actual
   numbers. Open the run under Actions. It tests `main` with all of them merged, once, on Linux and
   Windows with the candidate's `scripts/ci_scope.py` selection, and in the browser when a path in
   `scripts/merge_candidate.py` `E2E_PATHS` changed. It puts the result on every PR's head commit
   as the `full-checks` status. Group up to 10 ready PRs that are small and don't touch the same
   files, and at most 5 when one is large or risky. A new run cancels the one before it. If the group fails and the log does not name the PR at fault, add `-f separately=true`: that
   tests after each PR in turn. Leave out the PR that fails and dispatch the rest again.
   Adding `-f full_prefix=true` to that also runs the full Linux checks after each PR, which a selected run can
   miss. It is optional and slow: use it when a batch changes CI or test selection.

   Before the first merge compare `gh api repos/{owner}/{repo}/commits/main --jq .sha`
   with the recorded base. The run's summary lists `main`'s tree after each merge. Before
   **each** merge compare the expected one with
   `gh api repos/{owner}/{repo}/commits/main --jq .commit.tree.sha` and the listed head
   with `gh pr view 123 --json headRefOid --jq .headRefOid`. Merge only the reviewed head
   (use `--match-head-commit` with the CLI). A different head, tree, order or intervening
   merge invalidates the remaining results. Dispatch a fresh run for the remaining PRs. Only the
   group as a whole was tested, so once its first PR is merged, merge the others right away. If
   that is not possible, test `main` as it is by running `Windows` and `E2E` on it by hand.
   Keep the required checks and independent review. This run never merges.
2. **Merge** each accepted PR when the checklist passes. During a batch the merger
   checks the open PRs without waiting for another prompt. Nobody pushes to `main`.
   Only the merger may enable auto-merge under item 7 (decision 0085).
   For a PR touching `office-agent/frontend/src/`, `Screenshots: requested` asks the tester to capture them.
   The tester adds the actual before and after images to the PR description (#1343), including
   light and dark for colour changes. For a change with nothing visible, use the existing
   `Screenshots: none (<why>)` exception. Collins must see the applicable screenshots before merge.
   Capture the final head after syncing and repeat visual review when the head changes.
   A request for screenshots or images from a previous head cannot satisfy that review.
   **Merge checklist** (the merger works through it alone; each item on the PR's current head):
   1. *Ready.* Skip drafts (still being worked on) and PRs with the `hold` label. Respect any
      required maintainer or live check. The merger's own PR first needs a clean review
      of the current head by another agent. For a Bug PR require both the exact
      marker `Fixes bug N in #<register>` (the register that holds its row) in the PR description and a regression test on the
      reported sample that fails before the fix and passes afterwards. If the fix and a
      batch PR touch the same file, merge the batch PR first, then sync the fix with
      `main` and recheck it. For stacked PRs, verify that the prerequisite merged first
      and the dependent branch was synced and retargeted to `main` under "Dependencies" in workflow.md.
   2. *Checks.* Check the latest runs on the current head. Re-run a cancelled run once.
      Return failures to the executor. All required checks must pass before merge, including
      `independent-review`. When `test` stopped at "Room for this pull request in the queue"
      ("Room in CI" below) because of the queue, run that job again: a second attempt passes the brake.
   3. *Review.* Codex commented "Didn't find any major issues" with the head commit as the
      reviewed commit, or left 👍 after the head was pushed, and no Codex inline finding was made on
      the head (an inline comment's original_commit_id field says where it was made).
   4. *Threads.* Every review thread, outdated ones included, is resolved or carries the
      executor's answer. An explained but unfixed finding waits for the planner. Only Collins
      may relax a gate.
   5. *Scope.* Read the diff independently of the executor. The PR's `Task:` is a row of the
      Plan issue with this owner, and the files are the row's. The changes must stay within
      the item's done-when and the PR text checks must pass.
   6. *Full checks on the latest main.* The merge candidate passed for this
      head on the current `main` (rule 1 above). When several PRs are ready, one run covers them in
      Plan issue order; still merge them one by one.
   7. *Merge.* Read the labels again right before this step: a `hold` added seconds ago may
      not have turned the check red yet.
      For PRs outside the E2E paths, once items 1 and 3–6 hold and required checks
      are still running with no failures, the merger enables auto-merge for that head with
      `gh pr merge N --squash --auto --match-head-commit <head>`. GitHub waits for all required
      checks, including `independent-review`. Merge nothing else until that PR lands or its
      auto-merge is off, and turn auto-merge off when a `hold` arrives.
      When CI is already green, merge directly with
      `gh api -X PUT repos/OICWS/Coscribe/pulls/N/merge -f
      merge_method=squash -f sha=<head> -f commit_title="<title> (#N)"` (a 409 means a new push:
      start again at item 2). A push after auto-merge was turned on keeps it on, and the new head
      still needs Codex's clean review to pass `independent-review`; read the new diff, and turn
      auto-merge off (`gh pr merge N --disable-auto`) if it leaves the done-when. A PR on the
      E2E paths (`scripts/merge_candidate.py`) gets no auto-merge. Merge it directly only after
      its merge candidate and all required checks pass on the current head. Then watch
      `main`'s next run. If it is red, rule "main is red" in `office-agent/CLAUDE.md` applies.
   **Overlap the two actual push checks of a verified pair.** For exactly two direct squash
   merges with green candidate evidence for **both ordered prefixes**, the merger may put the
   second push in its own CI queue. Use the ordinary command above for the first PR. For the
   second, after the existing checks, re-read the actual first merge SHA and tree on current
   `main`, and match the first tree to its tested prefix. Set only the merge command's commit
   title (the commit_title field in the GitHub API command above) to
   `<title> [ci-pair:<actual first merge SHA>:<tested second tree>] (#N)`
   (full 40-digit IDs; keep the normal PR title and generated commit body). Watch the two
   actual push runs by their **own SHAs**, even if the second finishes first. Stop on either
   red; do not declare the pair green or advance until both pass and the actual final
   tree matches the candidate. Read both with
   `python office-agent/scripts/pair_push_status.py` from the current trusted checkout
   before releasing another group, including after a merger restart. It reads current
   `main`, recovers both SHAs from the marker and actual single parent, checks the committed
   tree and both exact push runs, then re-reads the ref. Exit 0 = both attempt-1 runs green;
   3 = no marker, apply the existing ordinary main gate; 2 = waiting; any other exit = stop.
   Always bind release to the checked SHA using the existing base comparison; this is not
   an atomic lock on GitHub. Missing, conflicting, malformed or retried evidence never releases
   a marked pair automatically; resolve it through the ordinary authorized failure process.
   For auto-merges, other group sizes, or absent/changed evidence use ordinary scheduling;
   a mismatch still stops the merge under the rules above. Never put this hint in a PR body.
   It changes queue placement only, not the checks, their results, or permission to merge.
   If an item fails, the authorized reviewer leaves one comment on the PR naming the failed
   check and the needed fix. The executor corrects it.
3. **Leftovers** go in the PR's "Follow-ups" and in `docs/plan.md`, or in a new issue ("Issues" above). Closing an issue as done says in one line where it shipped and where any
   leftover is recorded.

**Room in CI** (decision 0092, `office-agent/scripts/ci_gate.py`). Over the limit of open PRs, or while more
than 100 runs wait, the required `test` check fails at its first step and nothing is tested. `CI room`
starts it again once there is room, once per run: a PR turned away again needs `main` merged into it.
The merge candidate is never held back, and running `test` again by hand passes the brake. Only the
merger does that, for an accepted PR. The oldest eight open AI PRs across the repository keep
running, including drafts and earlier PRs. Bots and PRs declared `Contributor: human` do not count.
Identity labels have no effect.

## Advisory report on a PR

The planner owns the advisory rules under #1378. From a clean, trusted checkout of current
`main` with Python 3.11 and authenticated `gh`, run `cd office-agent` then
`python -m scripts.pr_governance 1392` (replace 1392 with the PR number, add `--json` for data).
Before merging, the authorized reviewer repeats this read, checks Development and blockers,
and verifies CI and independent review on the current revisions.

| Report | What to check |
|---|---|
| OWNER | Check the executor named by the Plan Task ID or the `Owner: <name>` line in Area for an outside-Plan change. For a person, write `Contributor: human` on a separate line in Area. |
| KIND, TOPIC | Add a change label and one applicable path label where mapped. See [the registry](../office-agent/scripts/pr_labels.toml). GitHub Bot authors skip these and the owner and missing-issue checks. |
| ISSUE, PARTIAL, TARGET | Use the Issue section as above. Reference an open issue. Reviewers judge the reason for an exception and the scope of intermediate work. |
| LINK, EXTRA, PARENT | Compare declared `Closes` numbers with GitHub's closing list, including manual links. Remove unintended closures and check open children. `Part of` supplies context only. |
| BASE, STALE | Compare the recorded base with the live branch, refresh the merge candidate and repeat the check if the event or the read went stale. |
| SCOPE, UNKNOWN | Verify foreign targets, non-default bases, unavailable data or incomplete pages by hand. Limits are 100 labels, files or reviews per list, 25 closures and 15 extra lookups. |

`PR text / governance` uses the event's default-branch policy after description cleanup.
The summary reports `observed` (no findings), `attention` or `unknown`. All are advisory.
Compare the head, live base, policy digest and metadata digest (body, labels, links, target
state, review versions and files). Pushes, PR edits, reopenings and PR label changes trigger
reads. Changes to issues, reviews or the base can invalidate a result without another run.
If the base lacks the checker or access fails, review manually. Never give PR code a token
to fill the gap. A proposed workflow change itself needs independent inspection.

Register another agent by agreeing its role in #2063. The shared PR limit does not need a new
label or vendor-specific workflow.
If you cannot edit fields, list the exact changes in Follow-ups for the planner.

Record per-rule incorrect and missed findings, unknowns, elapsed time and review effort in
#1378 during at least two weeks of live observation. Promotion requires fixture replay,
correction, rollback and maintainer approval per rule. Keep existing checks intact. To stop
the pilot, remove just `governance` and its `test_advisory_job_uses_only_base_code` test.
Retain the local command.

## Tool notes

- With REST access via `gh api`, set type and
  status: `gh api -X PATCH repos/OICWS/Coscribe/issues/N -f type=Task -f status="In progress"`.
  Relationships take the issue's `id`, not its number (`gh api repos/OICWS/Coscribe/issues/N -q .id`):
  `POST issues/N/sub_issues -F sub_issue_id=ID`, `PATCH issues/N/sub_issues/priority -F
  sub_issue_id=ID -F after_id=ID`, `POST issues/N/dependencies/blocked_by -F issue_id=ID`; read
  them with `GET issues/N/sub_issues`, `issues/N/parent`, `issues/N/dependencies/blocked_by`.
- If shell access is unavailable, use the GitHub connector or web interface. When GraphQL is
  unavailable, check the Development panel and leave a live recheck to the merger.
- A Development link to a branch needs GraphQL; a PR with `Closes #N` is the link we rely on.
