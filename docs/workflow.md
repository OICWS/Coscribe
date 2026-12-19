# How sessions share work: plan, claim, hand over, review and merge

No session can read another session's chat, and every session ends. **GitHub is the shared memory**:
what a later session needs to know is in an issue, a pull request or the repository, never only in
a conversation. `AGENTS.md` points here; the rules for one change (branches, checks, commits) are in
`office-agent/CLAUDE.md`, "how a change reaches `main`". Why it is shaped this way: decision 0071.

## Roles

- **Maintainer**: decides anything labelled `needs-maintainer`, reviews frontend PRs, and is the only
  one who raises the limits of decision 0009 and adds `loosening-approved`.
- **Planner**: keeps the Plan issue in order, triages new issues, accepts results, merges accepted
  PRs (frontend ones once the maintainer has looked at them, see "Merge" below). Does not write the fix for a PR that fails acceptance.
- **Executor**: claims issues and does the work. Merges only as the merger below, never its own PR.
- **Merger**: accepts and merges PRs by the merge checklist ("Review and merge"), except those the
  checklist leaves to the overseer (decision 0080).
- **Overseer**: checks the direction once a day when the maintainer calls it, accepts a release,
  runs what needs a real model key or a browser (live checks, E2E, screenshots), and merges the
  PRs the merge checklist leaves to it (decision 0081).

Roles say who decides and who merges, not who may think. Any session may investigate, propose a
design, split a task or open an issue (see "Changing the plan").

Today (maintainer, 2026-12-17, [#1341 comment](https://github.com/OICWS/Coscribe/issues/1341#issuecomment-7806580542)): the maintainer is Collins; the overseer is the coordinator session (Claude) and is also the planner for direction: it orders the sub-issues of #1341, turns dots's proposals into issues and accepts releases. **Duet** does the rest of the planner's work: it writes each Codex batch into #1341 from that order and hands the prompt to Codex ("Planning a batch"), and triages dots's findings ("Reports from dots"); the executors are
**Codex** (label `codex`: the main executor since 2026-12-13, backend work, the logic of frontend
work, and the architecture work under #1381 and #1384; one Codex session may split it among its own
sub-agents) and **Duet** (a Claude Code session, label `duet`: frontend work with visual design,
that is new or restyled controls, layout and how a screen looks, since 2026-12-16, plus the tasks
it queues for itself when it writes a batch). A frontend task that needs both is split: Codex's PR does the logic with
existing components, Duet's PR does the look. Work that needs a real model API key or a browser (a
live-model check, an end-to-end run, screenshots) goes to the overseer, not to Duet,
which cannot run those parts: for a Duet frontend PR the overseer runs the E2E suite, takes the
light and dark screenshots and adds them to the PR before accepting it. Two sessions merge (maintainer, 2026-12-19, #1341 "Decided"): **dots** merges the batch PRs (Codex's PRs for items in #1341's "Codex queue"), and **Duet** merges everything else, the bug-fix PRs from #1609 included, so dots never accepts a fix it planned. Both follow the merge checklist, report a PR that fails it in one comment on that PR (`[dots]` or `[Duet]`), and dots notes its merges in one line per pass in #1539; the overseer merges only the PRs the checklist leaves to it. Since Codex writes most of the code, the planner's reading
of the diff (rule 3 below) is the review by the other model family. Change this line, not the
rules, when it changes.

**dots** (label `dots`, since 2026-12-17) is an always-on OpenAI agent with a Linux computer and a
browser: researcher, experimenter and worker. It is not an executor: it tests the web app as a user would, runs the office
evaluations (#1533 job 0), runs research experiments, watches competitors, collects real test files and chases flaky tests, and
reports only in its two long-lived issues (#1533, #1539).
It writes nothing else on GitHub and never addresses an executor; what it finds reaches the work
only through the planner ("Reports from dots" below).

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

The Plan issue (#1341) is the parent of everything that is assigned. Its sub-issue order is the
order of work; its body holds only what that order cannot say (what was decided, what waits on the
maintainer). Only the planner reorders it; an executor proposes a change in the issue concerned.

Status (set through the REST API, see "Tool notes"): `Backlog` (open, not assigned), `Todo`
(owner label set), `In progress` (claimed), `In review` (its PR is open), closed as `Done` or
`Not planned`. Every open issue also has a type: `Bug`, `Feature` or `Task`.

## Starting a task

Read only what bears on the task, in this order, and stop when you can act:

1. The issue body, then its comments newer than the body's last edit.
2. Its parent and siblings (titles; open the ones your change touches), and its **blocked by**
   list. If a blocker is open, stop and say so in the issue.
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
8. **Skip a queue item whose dependency has not merged.** The planner marks each item of a
   batch queue with `Depends on: #N` (an issue or PR that must be on `main` first) or
   `Depends on: none`. When you reach an item whose dependency is not merged yet, leave it, take
   the next independent item, and come back to it once the dependency is on `main`. One exception
   (maintainer, 2026-12-18, #1341 "Decided"): when the dependency is your own open PR from the same
   batch, you may branch the item off that PR's branch and continue. Once the base merges, sync the
   item's branch with `main` before it merges; the base always merges first, and a review change on
   the base means syncing the branch on top once more. Do not build on anyone else's unmerged
   branch. Never merge your own PR. Stop only when every item left depends on something unmerged
   that you cannot stack on; then say so in one `[Codex]` comment on #1341. Once every item you
   can do is done and only outside approval, screenshots or merges remain, leave that checkpoint
   and end the session instead of watching, unless the prompt explicitly asks you to keep
   monitoring (maintainer, 2026-12-19). Every batch prompt states this end condition.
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

The planner writes the next batch into #1341 when the executor's last one stops (its `[Codex]`
stop comment):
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
  a new kind of work for dots, or spending on a paid model route. The overseer's daily check
  reads those first.

## Reports from dots

dots reports in two issues, both labelled `dots` and sub-issues of #1341: #1539 for real-user
testing of the web app, one `[dots] Test session` comment after each session in DeepSeek's off-peak
hours, and #1533 for everything else, one `[dots] Daily report` comment a day. Either takes a
separate `[dots] Urgent` comment at once for data loss, a security problem or a broken `main`.
Each issue's body is dots's standing brief for it: jobs, hours, real-model budget, report format
and limits. The planner owns both bodies and edits them to steer dots.

dots may change no field, so nothing signals an urgent comment: the planner looks for new
`[dots] Urgent` comments whenever it checks the open PRs, and at least every four hours while it
works, and handles one at once like a daily finding.

Once a day, per issue, the planner reads every dots comment since its own last `[Planner] Triaged`
comment there and settles each finding (`F1`, `F2`, ...) one way:

| Finding | Planner's action |
|---|---|
| Already tracked | Add the new evidence to that issue or PR in a `[Planner]` comment if it adds something |
| A bug or user problem with the evidence the report format asks for | Reproduce it if the report leaves doubt; then an issue from the template, owner label and status as for any task, within the five a day ("Changing the plan") |
| A choice for the maintainer | That issue with `needs-maintainer` |
| Evidence missing or unclear | Ask in the triage comment; dots answers in its next report |
| A competitor change or an idea | A line in `docs/plan.md`, a comment on the research issue it bears on, or nothing |
| A real test file | Added to the eval line by the planner's eval thread once its licence and content were checked |
| Not worth acting on | Dropped, with the reason in one line |

Then the planner posts one `[Planner] Triaged through <date>` comment in that issue: one
line per finding with where it went (`F2 -> #1600`, `F3 duplicate of #1588`, `F4 needs: the
output file`, `F5 dropped: by design`), then what dots should look at next. That comment is the
mark the next triage starts from and dots's only feedback; dots reads it before it starts its next
day. A finding is copied into the issue it lands in with a link back, so its executor never needs
to read the dots issues.

Today Duet does this triage. A `[dots] Proposal` and the office evaluation results go to the
overseer instead: it reads them, turns a proposal into an issue or drops it, and orders the work
that follows ("Today" under "Roles").

## Comments

A comment is for something that happens once: a review finding, an acceptance result, a question
that needs an answer, or a handover when a session stops mid-task (what is done, what is next, the
branch). Start it with the author's prefix: `[Planner]`, `[Duet]`, `[Codex]`, `[dots]`. No progress
reports: status and the PR already show progress. dots's reports are the one exception, and only
in its two issues. Nobody is notified reliably, so anything a person or
session must act on also changes a field they will see: a status, a label, a blocked-by.

## Decisions

1. A disagreement goes in the issue or PR with the `needs-maintainer` label; the maintainer decides.
2. **Every decision the maintainer makes is recorded** in the body of the related issue or PR,
   whether they took the AI's recommendation or chose something else. It starts `**Decision:**`
   and states the question, the options offered, what was chosen and by whom, and why in a short
   line. That keeps every session working from the same decisions, not from its own private chat.

## Review and merge

3. **Acceptance** = CI green and a clean Codex review of the head commit. A PR that fails it gets
   the reason in a PR comment from the planner; the executor makes the fix. Codex also writes code,
   so for a Codex-written PR the planner's acceptance reads the diff, not only the checks. A diff
   that goes beyond the issue's done-when is sent back to be split, whatever its quality.
   **Answering review findings.** The executor answers every inline finding (Codex's or the
   planner's) in its own review thread: what was changed and the commit, then Resolve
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
5. **Merge**: an accepted PR is merged as soon as it is accepted, not at the end of its batch
   (maintainer, 2026-12-17), by the merger, or by the overseer for the PRs the checklist below
   leaves to it. Whoever merges follows the PR's GitHub activity and merges when the last item
   of the checklist turns true. While a batch runs, the merger checks the open PRs on its own from
   time to time and does not wait to be asked for each merge (maintainer, 2026-12-18).
   A PR that touches `office-agent/frontend/src/` shows screenshots in its description (CI
   enforces it, #1343). The maintainer looks at a batch's frontend PRs before passing the batch's
   results to the overseer; that hand-over is the approval, so the overseer merges an accepted
   frontend PR like any other (decision 0078). Nobody pushes to `main`. Only whoever merges a PR
   turns on its auto-merge, and only as item 7 below says (decision 0085).
   **Merge checklist** (the merger works through it alone; each item on the PR's current head):
   1. *Whose merge.* Leave the PR to the overseer when it is your own, when it changes
      `office-agent/frontend/src/`, or when its queue item in #1341 or its issue asks for an overseer
      check (a real model key, a browser, a live client check). Skip drafts. dots takes only batch
      PRs and never a Duet PR or a bug-fix PR (`Fixes bug N in #1609`); Duet takes the rest.
   2. *Checks.* Every required check's latest run on the head is green or still running, and
      for E2E paths **E2E / playwright** too (rule 3). Re-run a cancelled run once; a red one is
      the executor's to fix.
   3. *Review.* Codex commented "Didn't find any major issues" with the head commit as the
      reviewed commit, or left 👍 after the head was pushed, and no Codex inline finding was made on
      the head (an inline comment's original_commit_id field says where it was made).
   4. *Threads.* Every review thread, outdated ones included, is resolved or carries the
      executor's answer; an unfixed finding the executor explained waits for the planner.
   5. *Scope.* The diff stays inside the issue's done-when and the PR text checks pass. Read the
      diff: this is the other model family's review of Codex's code (rule 3).
   6. *Together.* When several PRs are ready at once, run the merge candidate for them in #1341
      queue order (rule 4), or merge them locally on `main` and run the tests they touch. A
      single PR needs neither: its green CI on the head is the evidence, so do not run the suite
      again locally.
   7. *Merge.* When items 1 and 3-6 hold, do not wait for CI: turn on auto-merge for the head
      you read, `gh pr merge N --squash --auto --match-head-commit <head>`, and GitHub squashes it
      once every required check, `independent-review` included, is green. When CI is already
      green, merge directly: `gh api -X PUT repos/OICWS/Coscribe/pulls/N/merge -f
      merge_method=squash -f sha=<head> -f commit_title="<title> (#N)"` (a 409 means a new push:
      start again at item 2). A push after auto-merge was turned on keeps it on, and the new head
      still needs Codex's clean review to pass `independent-review`; read the new diff, and turn
      auto-merge off (`gh pr merge N --disable-auto`) if it leaves the done-when. E2E is not a
      required check, so auto-merge cannot hold a PR for it: a PR on the E2E paths (rule 3) gets
      no auto-merge and is merged directly once E2E passes on its head. Then watch
      `main`'s next run; if it is red, rule "main is red" in `office-agent/CLAUDE.md` applies.
   A PR that fails an item gets one `[Duet]` or `[dots]` comment naming the item and the fix; the executor
   makes the fix.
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
