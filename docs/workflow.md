# How sessions share work: plan, claim, hand over, review and merge

No session can read another session's chat, and every session ends. **GitHub is the shared memory**:
what a later session needs to know is in an issue, a pull request or the repository, never only in
a conversation. `AGENTS.md` points here; the rules for one change (branches, checks, commits) are in
`office-agent/CLAUDE.md`, "how a change reaches `main`". Why it is shaped this way: decision 0071.

## Roles

Before starting, read the [current roles and temporary rules](https://github.com/OICWS/Coscribe/issues/2063): who does what now, and
rules with an end date. Only its body counts, only Collins approves a change to it, and it cannot
loosen a check. While it names another agent for a role below, that agent has the role. A rule there
that holds for over two weeks moves here. Then read the Plan issue (linked in [plan.md](plan.md)) and the
live PRs. Several sessions share a GitHub account.
Labels such as `codex` and `duet` name the owner and do not grant merge rights.

| Who | Responsibility |
|---|---|
| Collins | The maintainer. Makes the final decisions on direction, batches, exceptions and releases. Reviews frontend screenshots. Only Collins may raise the limits in decision 0009 or apply `loosening-approved`. |
| The executors | Whoever is assigned work in the Plan issue. Each implements its part of the confirmed batch or a confirmed defect in the bug register, opens a separate PR per item and addresses review findings. Runs formal benchmarks only when assigned, under the existing approvals, budgets and stop rules. |
| Codex | Reviews the head of every PR independently ("Review and merge"), and is an executor when Collins assigns it work. |
| Duet | The only agent that merges, whatever kind of PR it is. Works through the merge checklist, syncs branches and resolves their merge conflicts. |
| dots | Researches Office tasks, tests the Web app, records defects and may fix the confirmed ones, relays approved batches, looks for problems in open PRs and takes screenshots. |

Rules name agents, never one of an agent's sessions: Collins decides which session does what.
"The planner" is whoever plans with Collins at the time: reviews the evidence, sets priorities
with Collins's approval, writes the batch and its handoff prompts, and records confirmed
decisions in the Plan issue.

To ask Claude something on GitHub, Collins writes `@claude`. It answers and changes no code. No
other agent writes `@claude`: each mention uses the maintainer's Claude quota.

dots does not direct other agents. It may forward only the batch and handoff prompts that the planner
wrote and Collins approved, unchanged. See “Reports from dots” for the separate defect path.
The planner has no standing authority to merge, spend or publish. Coscribe MCP packages reach PyPI
and the MCP Registry only through the `MCP release` workflow, which waits for Collins to approve
its `pypi` environment (`office-agent/packages/coscribe-mcp/RELEASING.md`). Nobody accepts their
own PR. Only Collins names a replacement when Duet cannot merge (decision 0089). Anyone may investigate and propose changes within the limits of their brief.

## Where each kind of information lives

| What | Where | Kept current by |
|---|---|---|
| A task's goal, scope, files it touches, done-when, decisions so far | The issue **body**, edited in place | Whoever changes it |
| A goal and its parts; the order of the parts | Sub-issues of the parent; their order under it is the priority | Planner |
| A task that must wait for another | Relationships: **blocked by** | Whoever finds it |
| Who should do it / where it stands | Owner label; issue **type** and **status** | Planner, then the executor |
| The code for it | A PR with `Closes #N` (this fills the issue's Development) | Executor |
| How it was built and checked, what is left | The PR description | Executor |
| Why the system is shaped as it is | `docs/decisions/`, `ARCHITECTURE.md`, component cards | The PR that changes it |
| Ideas and findings nobody has committed to | `docs/plan.md` | Anyone |

Issues, PRs, comments and commit messages are in English.

A comment is an event, not a store: when it holds something that stays true, fold it into the body
or description too. GitHub Projects is not used.

## The Plan issue and the Backlog

The Plan issue holds one batch: one line per task with its goal, owner, status and PR, plus open
questions and decisions in force. Only the planner edits it, when scope, order or status changes.
Commit and run numbers, test counts and progress go in the PR. It closes with its batch, and the
next batch gets a new one; `docs/plan.md` is the only document that names its number.
Executors propose changes in the relevant issue.

The other standing issues:

| Issue | Holds |
|---|---|
| [#2063](https://github.com/OICWS/Coscribe/issues/2063) | Current roles and temporary rules |
| [#2064](https://github.com/OICWS/Coscribe/issues/2064) | Recurring maintenance: how often, who, last done, next due |
| [#2065](https://github.com/OICWS/Coscribe/issues/2065) | Bug register: one row per confirmed defect. Replaced when it reaches 100 rows |
| [#2024](https://github.com/OICWS/Coscribe/issues/2024) | Checks that need real Windows or Office, run in batches |
| [#1533](https://github.com/OICWS/Coscribe/issues/1533) | dots's daily report and research proposals |

Recurring work lives only in #2064. Its results go in a PR, the bug register or the daily report,
never in comments there. Work that a workflow already does is only linked. A task has at most one
unmerged PR and posts nothing when it finds nothing.

An issue body says what is true now, in at most about 8,000 characters. An open issue idle for 30
days is closed, merged into another or moved to a line in `docs/plan.md`.

Status (set through the REST API, see "Tool notes"): `Backlog` (open, not assigned), `Todo`
(owner label set), `In progress` (claimed), `In review` (its PR is open), closed as `Done` or
`Not planned`. Every open issue also has a type: `Bug`, `Feature` or `Task`.

## Starting a task

Read only what bears on the task, in this order, and stop when you can act:

1. The issue body, then its comments newer than the body's last edit.
2. Its parent and siblings (titles; open the ones your change touches), and its **blocked by**
   list. If a blocker is open, check the stacking rule below before setting the item aside.
3. Open PRs that close it or touch the same files; on a hot file (`office-agent/CLAUDE.md`), any
   open PR that changes it.
4. The component card and the decision records the issue names; then the code on `main`.

An executor claims a scoped task with one owner label and status `In progress`.
Read the fields again after claiming. If another owner or PR claims the same work, pause
the overlap and let the planner reconcile it. A label cannot reserve work atomically.
Open the PR early (draft is fine) with `Closes #N` and a
`Touches:` line. A change over about 200 lines, or one that touches a hot file or an invariant
path, starts from an issue; a smaller one writes `none: <why>` under `## Issue`. The owner label and the status are the claim, because every session posts as the
same GitHub account. A claim with no PR after two days may be taken back by the planner.

Close only the task the PR delivers. For an intermediate change, use `Part of #N` and
explain the remaining work. For a small exception, give the reason with `none:`.
Verify what merging will close in Development. Keep an umbrella open
until its owner has verified the combined outcome and recorded outstanding risks
([decision 0075](decisions/0075-advisory-checks-for-shared-work.md)).

## Scope, verification and stopping

A task ends when its done-when holds, not when nothing more could be checked. Finding real
problems is welcome; fixing all of them inside one task is not.

1. **The issue sets the limits.** An assigned issue carries `Done when`, `Verification` (a tier
   from the table below) and `Budget`: small 2 hours, medium half a day, large 1 day. If one is
   missing, take the lowest tier that fits and the small budget, and say which in the PR.
   Investigation stops after 1 hour whatever the size: write what you found in the issue body,
   then change code or checkpoint (rule 4).
   A large task splits its done-when into milestones, each with its own check; stop at the
   first milestone that fails and fix it before the next.
2. **Stop at done.** When every done-when check passes at the issue's tier, stop: open or
   finish the PR, report, and move on. Do not keep hardening, add defensive paths nobody asked
   for, refactors, abstractions or test cases beyond the tier. Good enough at the tier is done, even if more could be
   checked; list what you would check next in "Not verified".
3. **New findings are recorded, not fixed.** Anything outside the issue's done-when goes in
   the PR's "Follow-ups" with its evidence; a new issue for it needs the planner's OK. Fix it in
   this task only when the done-when cannot pass without it, or the planner says so. An executor
   may narrow its issue's done-when; widening it is the planner's call.
4. **At the budget, checkpoint and stop.** Post one comment on the issue: what is
   done, what is left, the branch, and your estimate for the rest. Set the issue back to `Todo`
   and wait for the planner; do not continue past the budget on your own.
5. **Code slated for replacement gets no hardening.** Where an accepted design will replace the
   code (today: the document lifecycle of #1381), fix only data loss in a shipped path, with the
   smallest change, and leave the rest to the replacement.
6. **Checks on a hot path state their cost.** A new check on a save, load or edit path reports
   its measured time against `main` in the PR; more than 10% needs a reason there.
7. **Work in plan order.** Take the top open, unblocked item of the Plan issue that is yours. Something more urgent goes to the planner as a finding, not into your current task.
8. **Follow the declared dependencies.** Each item has `Depends on: #N` or `Depends on: none`.
   The planner splits work by component (`docs/components.md`), so two executors never have open
   work in the same one. Where that cannot be avoided, one item depends on the other.
   An executor may stack an item on its own open prerequisite in the same batch, including
   a carry-over explicitly named in the queue. Branch from that PR and continue.
   Keep each item on its own branch and PR. Parallel items must not edit the same file.
   Do not build on another executor's unmerged branch.
   Merge the prerequisite first. Sync the dependent branch with the actual `main`, retarget
   its PR to `main` and repeat the checks on the resulting head before it merges.
   Take other unblocked items while waiting and address red checks and review findings.
   Once all executable work is done and only external checks, screenshots, approval or
   merges remain, post one checkpoint in the daily report #1533, starting with your prefix ("Comments"), with
   each PR, its result and remaining blockers. End the session unless explicitly asked to keep monitoring.
9. **Do not wait for CI.** Once the PR is pushed and `@codex review` is commented, take the next
   independent item; CI on a code PR takes about half an hour. Before starting each new item,
   look at your open PRs: a red required check or a review finding on one is fixed first, as a new
   commit on it. Locally run `bash scripts/check.sh --fast` and the tests for what you touched,
   not the full suite: CI runs that.

| Tier | When | What verification is enough |
|---|---|---|
| `normal` | An ordinary bug or small feature | Reproduce, one regression test, CI, independent review |
| `data-loss` | A user's file or data can be lost or corrupted | `normal` plus the failure paths that lose data and an integrity check of the result |
| `architecture` | A change across components or of a shared contract | `data-loss` plus integration across the components and fault injection where it fails |
| `selection` | Choosing a technology or approach | A written comparison with measurements, before any production code |

**What you could not verify is tested later, not left.** Test before the merge whatever CI or a cloud
session can test. Mark each remaining "Not verified" line `Windows`, `Office`, `real model` or
`external account`. At the merge the merger adds it to the matching scenario in #2024, without a
second row for the same scenario. A real-model line is tested in the weekly quality run (#2064).
Windows and Office lines are tested together on Collins's computer, when Collins starts the run: before a
release or once about five important scenarios wait, at most weekly. A pass deletes the line, a failure goes to the bug register,
and a manual check done for the second time becomes a script where it can.

## Before you change a shared interface, open a PR or finish

Read the issue, its blockers and the open PRs on the same files again, and merge `origin/main`.
If the picture changed, adjust the work or the issue before going on.

## Check the PR against GitHub

The planner owns the advisory rules under #1378. From a clean, trusted checkout of current
`main` with Python 3.11 and authenticated `gh`, run `cd office-agent` then
`python -m scripts.pr_governance 1392` (replace 1392 with the PR number, add `--json` for data).
Before merging, the authorized reviewer repeats this read, checks Development and blockers,
and verifies CI and independent review on the current revisions.

| Report | What to check |
|---|---|
| OWNER, CLAIM | Put one registered agent label on the PR and the task it closes. For a person, write `Contributor: human` on a separate line in Area without an agent label. Resolve conflicting claims with the planner. |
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

Register another agent by agreeing its role here, creating its GitHub label with the planner,
and adding the lowercase name to `owners`. No vendor-specific workflow is needed.
If you cannot edit fields, list the exact changes in Follow-ups for the planner.

Record per-rule incorrect and missed findings, unknowns, elapsed time and review effort in
#1378 during at least two weeks of live observation. Promotion requires fixture replay,
correction, rollback and maintainer approval per rule. Keep existing checks intact. To stop
the pilot, remove just `governance` and its `test_advisory_job_uses_only_base_code` test.
Retain the local command.

## Changing the plan

A plan is a hypothesis; code is the evidence. When the work shows the plan is wrong:

- **The issue you work on**: edit its body (narrower scope, a clarified done-when) and say what
  changed and why in a one-line `**Changed:**` entry in it. Wider scope is the planner's call
  ("Scope, verification and stopping").
- **Missing work** (found during an assigned task: Follow-ups first, as "Scope, verification and
  stopping" says): open an issue with the template, status `Backlog`, as a sub-issue of the goal it
  serves, with **blocked by** where real. No owner label: the planner triages it (label, `Todo`,
  place in the order). Every agent posts as one GitHub account, so the pace limit is the
  account's: if five issues were already opened in the repository today, or the idea has no
  evidence yet, add a line to `docs/plan.md` instead.
- **Overlap or conflict with another issue or PR**: say so in both, link them, and let the planner
  decide which goes first.
- **An architecture choice** a later session would otherwise reopen: a decision record in the PR
  that makes it. A choice between options for the maintainer: `needs-maintainer` on the issue.

## Pace

A burst of AI-made issues and PRs got the maintainer's account suspended (2026-11), and every
session posts as that account, so across all sessions: one PR per goal (fixes, review answers and
follow-ups are new commits on it; small changes in one area share one PR); at most five new
issues a day in the repository, each with evidence ("Changing the plan"); no throwaway PRs or
branches to try CI, no closing and reopening; only the comments a person needs.

All agents also share the account's limit on running CI jobs, so CI holds two limits itself (decision 0092,
`office-agent/scripts/ci_gate.py`). Over either one, the required `test` check fails at its first
step and nothing is tested. `CI room` starts it again once there is room: it looks each time a
`Coscribe CI` run finishes. It does so once per run: a PR turned away again needs `main` merged into it. The merge candidate is never held back, and running `test` again by hand passes the brake.
Only the merger does that, for an accepted PR.

- **At most 5 open PRs per agent, 8 for Codex and Planner, 16 for dots for now**, drafts and stacked ones included,
  counted by the owner label
  (`max_open` in [the registry](../office-agent/scripts/pr_labels.toml)). `planner` is the project
  Collins plans in, all its threads together. PRs without an owner label share one limit. The
  oldest ones within the limit keep running. Finish old ones first and put small fixes of one kind into one PR.
  PRs opened before 2026-12-23 are not stopped, and count only for dots.
- **Nobody pushes while more than 100 runs wait.** Run `python scripts/ci_gate.py queue` before a
  push. While it fails, answer reviews and merge what is green.

## Planning a batch

Planner prepares the next batch with Collins and records the confirmed queue in the Plan issue.
When Collins relays the batch to an agent, Planner writes that agent's prompt and a Chinese
handoff. dots may relay them verbatim. It cannot add tasks, change the order, alter dependencies or relax acceptance.
Proposed changes go back to Planner and Collins. An earlier batch may still have open PRs.
Keep their dependencies explicit.

- Take the open items of the Plan issue in order; an item is an issue's "Next task" section with
  done-when, tier, budget and reasoning effort. Where an issue has none, write it from the
  issue's goal and its latest audit, within that goal. Add confirmed dots findings.
- Prefer batches as large as the goal, dependencies and budgets allow. Group enough ready
  work to keep the executors moving between reviews. Mark each item with `Depends on:` and put
  independent work where a dependency would otherwise cause a wait. Name an explicit last
  item. Include the checkpoint and stopping rule from rule 8 in any handoff prompt.
- Accept or send back an executor's audit or design comment within the goal of its issue; close
  an issue whose done-when holds, with one line on where it shipped.
- Stop and label `needs-maintainer` instead of planning, for anything the decisions in
  the Plan issue do not already settle: a change of direction or of the pillar order, a new large
  design or its first slice over two days, relaxing a done-when gate, a release or publication,
  a new kind of work for dots, or spending on a paid model route. Collins decides these items.

## Reports from dots

#1533 receives one `[dots] Daily report` per day, which includes the day's Web test sessions,
research proposals and reports on assigned measurements. There are no hourly reports. The planner
maintains its brief.
Keep their report formats, shared budgets and stop rules. Send a separate `[dots] Urgent`
report immediately for data loss, a security problem or a broken `main`. The planner checks
for urgent reports whenever it checks open PRs and at least every four hours while working,
and handles them at once.

Confirmed defects bypass planning triage. In the bug register
[#2065](https://github.com/OICWS/Coscribe/issues/2065), dots keeps one row per defect with its symptom, sample file, status and PR link. A
`[dots] Bug N` comment gives the reproduction steps and proposed fix. dots may implement the fix
and open the PR. Fixes in one component share one PR, and at most 16 dots PRs are open at a time (temporary, normally 8).
It leaves alone the defects named in the current batch and the
files a batch item is changing, so two agents never edit the same code. The Bug PR requirements in “Review and merge” apply. Feature requests,
direction changes and proposals to relax acceptance go to the planner and Collins.

Once a day, per issue, the planner reads the comments since the last `[Planner] Triaged`
entry and accounts for the remaining findings (`F1`, `F2`, ...).

| Finding | Planner's action |
|---|---|
| Already tracked | Add the new evidence to that issue or PR in a `[Planner]` comment if it adds something |
| A user problem with evidence | Check uncertain reports, then use “Changing the plan” for proposed work. Confirmed defects go to the bug register. |
| A choice for the maintainer | That issue with `needs-maintainer` |
| Evidence missing or unclear | Ask in the triage comment; dots answers in its next report |
| A competitor change or an idea | A line in `docs/plan.md`, a comment on the research issue it bears on, or nothing |
| A real test file | Check its licence and content first. Follow the assignment in the Plan issue for any benchmark work. |
| Not worth acting on | Dropped, with the reason in one line |

Then the planner posts one `[Planner] Triaged through <date>` comment in that issue: one
line per finding with where it went (`F2 -> #1600`, `F3 duplicate of #1588`, `F4 needs: the
output file`, `F5 dropped: by design`), then what dots should look at next. That comment is the
mark the next triage starts from. dots reads it before starting the next day.
A finding is copied into the issue it lands in with a link back, so its executor never needs
to read the dots issues.

The planner reviews `[dots] Proposal` entries and evaluation evidence with Collins.
Only confirmed work enters the queue. Batch acceptance findings belong on the relevant PR.

## Comments

A comment is for something that happens once: a review finding, an acceptance result, a question
that needs an answer, or a handover when a session stops mid-task (what is done, what is next, the
branch). Start it with the author's prefix, e.g. `[Planner]`, `[Codex]` or `[dots]`. No progress
reports outside the reports and handoffs described above. For work that needs action,
keep the relevant status, label or dependency current. Notifications alone are unreliable.

## Decisions

1. **Agents decide technical questions themselves**: implementation, bug fixes, tests, refactors,
   dependency upgrades, CI, clean-up of issues and branches, and disagreements about any of these. Take
   the safer, simpler option and give the reason in the PR.
   **Collins decides** direction; promises to users; visible UI changes; permissions, security and
   deleting user data; money, accounts and keys; releases and loosened checks; use of their computer.
   These go on the issue or PR with `needs-maintainer`, and reach Collins once a day in one table: the options,
   the recommendation, and what happens without an answer. Without one, follow the recommendation where it can be
   undone and wait where it cannot. Report data loss, a leak or a `main` that stays red at once.
2. **Every decision the maintainer makes is recorded** in the body of the related issue or PR,
   whether they took the AI's recommendation or chose something else. It starts `**Decision:**`
   and states the question, the options offered, what was chosen and by whom, and why in a short
   line. That keeps every session working from the same decisions, not from its own private chat.

## Review and merge

3. **Acceptance** requires green CI and a clean independent Codex review of the head commit.
   The authorized merger also reads the diff against the item's done-when and sends back
   anything outside scope for a split. The executor makes the fix.
   **Answering review findings.** The executor answers every inline finding in its own
   review thread with the change and the commit, then selects Resolve
   conversation. A finding not fixed gets a reply saying why and stays open for the planner to
   decide. Then comment `@codex review` again. Before the PR is handed in for acceptance, every
   review thread, outdated ones included, is resolved or carries its answer.
   A push runs only the quick checks. The browser tests and the merged tree on Linux and Windows
   run once, in the merge candidate (rule 4, decision 0092). To see the browser tests earlier, run
   `E2E` by hand on the branch.
   **Stopping a merge.** Any agent that finds a serious problem in an open PR (lost or
   corrupted data, a broken feature, a security problem) adds the `hold` label, then comments
   `[<name>] Hold:` with the problem, the head commit and how to reproduce it. While the
   label is on, the required `independent-review` check fails and GitHub refuses the merge.
   The executor fixes it or answers. The agent that placed the hold rechecks the new head, comments
   the result and removes the label. Nobody else removes it, except Collins, who also decides
   a hold that is disputed or that nobody rechecks within a day. Smaller findings are ordinary
   comments and never hold a PR. A problem found after the merge is a new defect (bug register);
   a merged PR is not reopened.
4. **Test a group on the latest `main`, then merge it one at a time.** Finish one merge before
   starting the next. Every PR passes the merge candidate before it merges. This needs no push to the
   branch, so Codex's review of the head still counts. Resolving a conflict does change the head, which then needs
   CI and Codex again. Duet dispatches
   [Merge candidate](../.github/workflows/merge-candidate.yml) on `main` for one accepted PR
   or a space-separated batch in squash-merge order. For example, from a current checkout run
   `gh workflow run merge-candidate.yml --ref main -f pulls="123 124 125"` with the actual
   numbers. Open the run under Actions. It tests `main` with all of them merged, once, on Linux and
   Windows with the candidate's `scripts/ci_scope.py` selection, and in the browser when a path in
   `scripts/merge_candidate.py` `E2E_PATHS` changed. It puts the result on every PR's head commit
   as the `full-checks` status. Group up to 10 ready PRs that are small and don't touch the same
   files, and at most 5 when one is large or risky. A new run cancels the one before it. If the group fails and the log does not name the PR at fault, add `-f separately=true`: that
   tests after each PR in turn. Leave out the PR that fails and dispatch the rest again.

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
5. **Merge** each accepted PR when the checklist passes. During a batch Duet
   checks the open PRs without waiting for another prompt. Nobody pushes to `main`.
   Only Duet may enable auto-merge under item 7 (decision 0085).
   For a PR touching `office-agent/frontend/src/`, `Screenshots: dots` requests capture only.
   dots adds the actual before and after images to the PR description (#1343), including
   light and dark for colour changes. For a change with nothing visible, use the existing
   `Screenshots: none (<why>)` exception. Collins must see the applicable screenshots before merge.
   Capture the final head after syncing and repeat visual review when the head changes.
   A request for screenshots or images from a previous head cannot satisfy that review.
   **Merge checklist** (the merger works through it alone; each item on the PR's current head):
   1. *Ready.* Skip drafts (still being worked on) and PRs with the `hold` label. Respect any
      required maintainer or live check. Duet's own PR first needs a clean review
      of the current head by another agent. For a Bug PR require both the exact
      marker `Fixes bug N in #<register>` (the register that holds its row) in the PR description and a regression test on the
      reported sample that fails before the fix and passes afterwards. If the fix and a
      batch PR touch the same file, merge the batch PR first, then sync the fix with
      `main` and recheck it. For stacked PRs, verify that the prerequisite merged first
      and the dependent branch was synced and retargeted to `main` under rule 8.
   2. *Checks.* Check the latest runs on the current head. Re-run a cancelled run once.
      Return failures to the executor. All required checks must pass before merge, including
      `independent-review`. When `test` stopped at "Room for this pull request in the queue"
      ("Pace") because of the queue, run that job again: a second attempt passes the brake.
   3. *Review.* Codex commented "Didn't find any major issues" with the head commit as the
      reviewed commit, or left 👍 after the head was pushed, and no Codex inline finding was made on
      the head (an inline comment's original_commit_id field says where it was made).
   4. *Threads.* Every review thread, outdated ones included, is resolved or carries the
      executor's answer. An explained but unfixed finding waits for the planner. Only Collins
      may relax a gate.
   5. *Scope.* Read the diff independently of the executor. The changes must stay within
      the item's done-when and the PR text checks must pass.
   6. *Full checks on the latest main.* The merge candidate passed for this
      head on the current `main` (rule 4). When several PRs are ready, one run covers them in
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
   If an item fails, the authorized reviewer leaves one comment on the PR naming the failed
   check and the needed fix. The executor corrects it.
6. **Leftovers** go in the PR's "Follow-ups" and in `docs/plan.md`, or in a new issue as "Changing
   the plan" allows. Closing an issue as done says in one line where it shipped and where any
   leftover is recorded.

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
