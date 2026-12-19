# How sessions share work: plan, claim, hand over, review and merge

No session can read another session's chat, and every session ends. **GitHub is the shared memory**:
what a later session needs to know is in an issue, a pull request or the repository, never only in
a conversation. `AGENTS.md` points here; the rules for one change (branches, checks, commits) are in
`office-agent/CLAUDE.md`, "how a change reaches `main`". Why it is shaped this way: decision 0071.

## Roles

Use the current queue and latest confirmed decisions in [#1341](https://github.com/OICWS/Coscribe/issues/1341)
alongside the live PRs. Earlier assignments in decisions and handoffs are historical.

- **Collins (maintainer)** has final say on product direction, batches and releases. Collins
  decides `needs-maintainer` items, reviews frontend screenshots and alone may raise the
  limits of decision 0009 or apply `loosening-approved`.
- **Coscribe Dev Planner** takes over product direction and batch planning from Claude Project.
  The planner reviews findings, proposes priorities with Collins and records confirmed decisions
  and batches in #1341. Planning confers no merge, spending or publication authority.
- **Main Dev (Codex)** implements the batch queue. **Fix** implements the defects in #1609.
  **Quality** verifies independently. **Eval** owns formal benchmark runs. Existing approvals,
  budgets and stop conditions apply to each.
- **dots** hands the confirmed queue to Main Dev and the Chinese version to Collins, checks
  batch results independently, takes screenshots and merges eligible batch PRs under #1600.
  dots also tests the Web app, researches Office tasks and prepares fix plans for #1609.
- **The independent bug reviewer (Duet)** accepts and merges only PRs marked
  `Fixes bug N in #1609` under #1600. If Duet cannot continue, Collins names an independent
  replacement. Neither the planner nor dots inherits that role.

Anyone may investigate and propose a change within the limits of their brief. Executors
never accept or merge their own PRs. See “Review and merge” for the checks on each head.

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

A comment is an event, not a store: when it holds something that stays true, fold it into the body
or description too. GitHub Projects is not used.

## The Plan issue and the Backlog

#1341 records the confirmed batch queue, decisions and items waiting on Collins. Use the
sub-issue order for assigned work and the current queue for batch scope, order and dependencies.
The planner records changes agreed with Collins. Executors propose changes in the relevant issue.
Confirmed defects follow #1609 separately.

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
4. **At the budget, checkpoint and stop.** Post one `[Codex]` comment on the issue: what is
   done, what is left, the branch, and your estimate for the rest. Set the issue back to `Todo`
   and wait for the planner; do not continue past the budget on your own.
5. **Code slated for replacement gets no hardening.** Where an accepted design will replace the
   code (today: the document lifecycle of #1381), fix only data loss in a shipped path, with the
   smallest change, and leave the rest to the replacement.
6. **Checks on a hot path state their cost.** A new check on a save, load or edit path reports
   its measured time against `main` in the PR; more than 10% needs a reason there.
7. **Work in plan order.** Take the top open, unblocked sub-issue of #1341 that carries your
   label. Something more urgent goes to the planner as a finding, not into your current task.
8. **Follow the declared dependencies.** Each item has `Depends on: #N` or `Depends on: none`.
   For a dependency on Codex's own open PR in the current batch, including a named carry-over,
   branch from that PR and continue. Keep each item on its own branch and PR. Parallel items
   must not edit the same file. Do not build on another executor's unmerged branch.
   Merge the prerequisite first. Sync the dependent branch with the actual `main`, retarget
   its PR to `main` and repeat the checks on the resulting head before it merges.
   Take other unblocked items while waiting and address red checks and review findings.
   Once all executable work is done and only outside steps remain, post one `[Codex]`
   checkpoint in #1341 listing each PR, its state and what it awaits. End the session unless
   explicitly asked to keep monitoring. Every batch prompt includes this stopping rule.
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
and adding the lowercase name to `owners` and a test. No vendor-specific workflow is needed.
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

## Planning a batch

Coscribe Dev Planner prepares the next batch with Collins and records the confirmed queue in
#1341. Keep open dependencies explicit even when an earlier batch has reached its checkpoint.
dots relays the queue to Main Dev and the Chinese handoff to Collins.

- Take the open sub-issues of #1341 in order; an item is an issue's "Next task" section with
  done-when, tier, budget and reasoning effort. Where an issue has none, write it from the
  issue's goal and its latest audit, within that goal. Add confirmed dots findings.
- Mark each item `Depends on:`; put the independent items where the executor would otherwise
  wait. Make the batch large (6-12 items) with an explicit last item to stop at.
- Accept or send back an executor's audit or design comment within the goal of its issue; close
  an issue whose done-when holds, with one line on where it shipped.
- Stop and label `needs-maintainer` instead of planning, for anything the "Decided" list of
  #1341 does not already settle: a change of direction or of the pillar order, a new large
  design or its first slice over two days, relaxing a done-when gate, a release or publication,
  a new kind of work for dots, or spending on a paid model route. Collins decides these items.

## Reports from dots

dots posts one `[dots] Test session` in #1539 per Web session during DeepSeek's off-peak hours
and one short line per batch merge pass. #1533 receives one `[dots] Daily report` per day,
research proposals and reports on assigned measurements. The planner maintains both briefs.
Keep their report formats, shared budgets and stop rules. Send a separate `[dots] Urgent`
report immediately for data loss, a security problem or a broken `main`. The planner checks
for urgent reports whenever it checks open PRs and at least every four hours while working,
and handles them at once.

dots records confirmed defects, samples, fix plans and status in #1609 and hands the prompts
to Fix. Those defects bypass planning triage. Feature requests, changes of direction and
requests to relax acceptance criteria stay with the planning side.

Once a day, per issue, the planner reads the comments since the last `[Planner] Triaged`
entry and accounts for the remaining findings (`F1`, `F2`, ...).

| Finding | Planner's action |
|---|---|
| Already tracked | Add the new evidence to that issue or PR in a `[Planner]` comment if it adds something |
| A user problem with evidence | Check uncertain reports, then use “Changing the plan” for proposed work. Confirmed defects go to #1609. |
| A choice for the maintainer | That issue with `needs-maintainer` |
| Evidence missing or unclear | Ask in the triage comment; dots answers in its next report |
| A competitor change or an idea | A line in `docs/plan.md`, a comment on the research issue it bears on, or nothing |
| A real test file | Check its licence and content first. Follow the assignment in #1341 for any benchmark work. |
| Not worth acting on | Dropped, with the reason in one line |

Then the planner posts one `[Planner] Triaged through <date>` comment in that issue: one
line per finding with where it went (`F2 -> #1600`, `F3 duplicate of #1588`, `F4 needs: the
output file`, `F5 dropped: by design`), then what dots should look at next. That comment is the
mark the next triage starts from. dots reads it before starting the next day.
A finding is copied into the issue it lands in with a link back, so its executor never needs
to read the dots issues.

Coscribe Dev Planner reviews `[dots] Proposal` entries and evaluation evidence with Collins.
Only confirmed work enters the queue. Batch acceptance findings belong on the relevant PR.

## Comments

A comment is for something that happens once: a review finding, an acceptance result, a question
that needs an answer, or a handover when a session stops mid-task (what is done, what is next, the
branch). Start it with the author's prefix: `[Planner]`, `[Duet]`, `[Codex]`, `[dots]`. No progress
reports outside the reports and handoffs described above. For work that needs action,
keep the relevant status, label or dependency current. Notifications alone are unreliable.

## Decisions

1. A disagreement goes in the issue or PR with the `needs-maintainer` label; the maintainer decides.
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
   For PRs matching the [E2E paths](../.github/workflows/e2e.yml), including changes only in
   `office-agent/frontend/src/`, the merger checks that **E2E / playwright** passed on the
   current head before merging. A missing run needs investigation. Branch protection does
   not require this path-filtered check.
4. **Check the candidate before merging.** The authorized merger dispatches
   [Merge candidate](../.github/workflows/merge-candidate.yml) on `main` for one accepted PR
   or a space-separated batch in squash-merge order. For example, from a current checkout run
   `gh workflow run merge-candidate.yml --ref main -f pulls="123 124 125"` with the actual
   numbers. Open the run under Actions. Each job tests through the named PR, including
   every earlier change, using the candidate's `scripts/ci_scope.py` selection. Jobs can
   run in parallel. Stop at the first conflict or failed check in order.

   Before the first merge compare `gh api repos/{owner}/{repo}/commits/main --jq .sha`
   with the recorded base. Before **each** merge compare the expected main tree with
   `gh api repos/{owner}/{repo}/commits/main --jq .commit.tree.sha` and the listed head
   with `gh pr view 123 --json headRefOid --jq .headRefOid`. Merge only the reviewed head
   (use `--match-head-commit` with the CLI). A different head, tree, order or intervening
   merge invalidates the remaining results. Dispatch a fresh run for the remaining PRs.
   Keep the required checks and independent review. This advisory run never merges.
5. **Merge** each accepted PR when the checklist passes. During a batch the authorized merger
   checks the open PRs without waiting for another prompt. Nobody pushes to `main`.
   Only the authorized merger may enable auto-merge under item 7 (decision 0085).
   For a PR touching `office-agent/frontend/src/`, use `Screenshots: dots` to request capture.
   dots adds the actual before and after images to the PR description (#1343), including
   light and dark for colour changes. For a change with nothing visible, use the existing
   `Screenshots: none (<why>)` exception. Collins must see the applicable screenshots before merge.
   Capture the final head after syncing and repeat visual review when the head changes.
   A request for screenshots or images from a previous head cannot satisfy that review.
   **Merge checklist** (the merger works through it alone; each item on the PR's current head):
   1. *Whose merge.* Skip drafts and your own PRs. dots handles only eligible Main Dev
      batch PRs from #1341. Exclude Duet PRs, bug fixes and items reserved for a separate
      maintainer or live check under #1341. The independent bug reviewer handles only fixes marked
      `Fixes bug N in #1609`. Require a regression that fails on the reported sample before
      the fix. If the fix and a batch PR touch the same file, merge the batch PR first.
      For a stacked PR, verify the prerequisite merged and the branch is synced to real
      `main`. Leave any unassigned merge or replacement decision to Collins.
   2. *Checks.* Check the latest runs on the current head. Re-run a cancelled run once.
      Return failures to the executor. All required checks must pass before merge, including
      `independent-review`. On E2E paths also require **E2E / playwright** (rule 3).
   3. *Review.* Codex commented "Didn't find any major issues" with the head commit as the
      reviewed commit, or left 👍 after the head was pushed, and no Codex inline finding was made on
      the head (an inline comment's original_commit_id field says where it was made).
   4. *Threads.* Every review thread, outdated ones included, is resolved or carries the
      executor's answer. An explained but unfixed finding waits for the planner. Only Collins
      may relax a gate.
   5. *Scope.* Read the diff independently of the executor. The changes must stay within
      the item's done-when and the PR text checks must pass.
   6. *Together.* When several PRs are ready at once, run the merge candidate for them in #1341
      queue order (rule 4), or merge them locally on `main` and run the tests they touch. A
      single PR needs neither: its green CI on the head is the evidence, so do not run the suite
      again locally.
   7. *Merge.* For PRs outside the E2E paths, once items 1 and 3–6 hold and required checks
      are still running with no failures, the merger enables auto-merge for that head with
      `gh pr merge N --squash --auto --match-head-commit <head>`. GitHub waits for all required
      checks, including `independent-review`. When CI is already green, merge directly with
      `gh api -X PUT repos/OICWS/Coscribe/pulls/N/merge -f
      merge_method=squash -f sha=<head> -f commit_title="<title> (#N)"` (a 409 means a new push:
      start again at item 2). A push after auto-merge was turned on keeps it on, and the new head
      still needs Codex's clean review to pass `independent-review`; read the new diff, and turn
      auto-merge off (`gh pr merge N --disable-auto`) if it leaves the done-when. E2E is not a
      required check. A PR on the E2E paths (rule 3) gets no auto-merge. Merge it directly
      only after E2E and all required checks pass on the current head. Then watch
      `main`'s next run. If it is red, rule "main is red" in `office-agent/CLAUDE.md` applies.
   If an item fails, the authorized reviewer leaves one comment on the PR naming the failed
   check and the needed fix. The executor corrects it. dots reports batch merges in #1539.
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
