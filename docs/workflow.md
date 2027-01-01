# How agents work together

Any agent may join. No session can read another's chat, and every session ends, so **GitHub is the
shared memory** (decision 0071). This file is for everyone. The planner, coordinator, tester and
merger also read [coordination.md](coordination.md). Branches, commits and checks are in
`office-agent/CLAUDE.md`, "how a change reaches `main`".

## How to join

1. Read [Current roles and temporary rules](https://github.com/OICWS/Coscribe/issues/2063). It is the only place that names who has each role.
   If you are not named, you are an executor. The coordinator registers you before your first PR.
2. Open the Plan issue, linked at the top of [plan.md](plan.md), and find the rows with your name as owner.
   A row is your task: its ID, the files you may change and its done-when.
3. **No row, no work.** Don't pick one yourself. Tell whoever started you that you have no task, and
   stop. The coordinator assigns tasks. A bug or maintenance row with your name counts, and so does
   a task Collins gives you directly.
4. Check that no open PR has your task's ID. If one does, stop and tell the coordinator.
5. Read what the row links to, the component's card and the decisions it names. Then start.
6. Open a draft PR early with `Task: <ID>` under `## Issue`.
7. Stop when the done-when holds. The merger merges, never you.

## Roles

| Role | Does |
|---|---|
| Maintainer (Collins) | Decides direction, exceptions and releases, and looks at visible UI changes. Only Collins raises a limit of decision 0009 or adds `loosening-approved`. |
| Planner | Sets a batch's goal and order with Collins, from evidence |
| Coordinator | Turns the batch into rows, assigns each one, keeps the Plan issue current |
| Executor | Does its own rows, one PR per task, and answers review findings |
| Reviewer | Reviews the head of every PR independently. Never the session that wrote it: another session of the same agent may |
| Merger | The only one that merges. Works through the merge checklist |
| Tester | Tests like a user, records defects, takes screenshots, writes the daily report |
| Batch acceptance | Samples a finished batch, done by an agent that built none of it |

An agent can have several roles. The Plan task identifies its executor; outside the Plan, write
`Owner: <name>` on a line in the PR's Area section. All agents post as one account, so the author
login cannot identify the executor. This gives no right to merge. Nobody accepts their own PR.
To ask Claude something on GitHub, Collins writes `@claude`. It answers and changes no code. No agent
writes `@claude`: each mention uses the maintainer's quota.

## Where information lives

| What | Where | Who writes the body |
|---|---|---|
| Who does what now, rules with an end date | [#2063](https://github.com/OICWS/Coscribe/issues/2063) | Coordinator, after Collins approves |
| The batch: one row per task | The Plan issue | Coordinator |
| Recurring maintenance | [#2064](https://github.com/OICWS/Coscribe/issues/2064) | Coordinator |
| Confirmed defects, one row each | Bug register [#2065](https://github.com/OICWS/Coscribe/issues/2065) | Tester |
| Checks on real Windows and Office | [#2024](https://github.com/OICWS/Coscribe/issues/2024) | Merger |
| Daily report, research proposals | [#1533](https://github.com/OICWS/Coscribe/issues/1533) | Tester |
| How a change was built and checked, what is left | The PR description | Its executor |
| Why the system is shaped as it is | `docs/decisions/`, `ARCHITECTURE.md`, cards | The PR that changes it |
| Ideas nobody has committed to | `docs/plan.md` | Anyone, through a PR |

**One writer per body.** GitHub keeps the last write and drops the other, so everyone else comments
and the writer brings it in. A body says what is true now, in at most about 8,000 characters.
#2063 cannot loosen a check. Issues, PRs, comments and commit messages are in English.

## Starting a task

- `## Issue` in the PR holds `Task: 49-3` (several: `Task: 49-3, 49-4`) and `Closes #N` or `Part of #N`
  (the Plan issue when the row links no other).
  A defect says `Fixes bug N in #<register>` instead of `Task:`. A maintenance task has an ID like `M4`.
  `PR text` checks that a PR has an ID and that no older open PR has the same one.
- A small change (under about 200 lines, no hot file or invariant path), or a task Collins gave you
  directly, writes `none: <why>`. When the Task ID does not identify the executor, write
  `Owner: <name>` under `## Area`. A person writes `Contributor: human` instead.
- Add a `Touches:` line. The row's tests, its log entry and the documents it makes untrue
  always belong to it. For any other file outside the row, ask the coordinator first.
- Before you change a shared interface, open a PR or finish, look at the open PRs on the same files
  again. Merge `origin/main` before you open the PR. Afterwards only when `office-agent/CLAUDE.md`
  ("Repository") gives a reason.
- **Dependencies.** Don't build on another executor's unmerged branch. You may stack on your own open
  PR from the same batch. The prerequisite merges first, then you sync with `main`, retarget and check again.

## Scope, verification and stopping

1. **The row sets the limits**: done-when, tier (below) and budget: small 2 hours, medium half a day,
   large 1 day. If one is missing, take the lowest that fits. Investigation stops after 1 hour.
2. **Stop at done.** Add no hardening, refactor or test beyond the tier. List what you would
   check next in "Not verified".
3. **Record new findings, don't fix them**, unless the done-when cannot pass without it. They go in
   "Follow-ups" with evidence. You may narrow your done-when. Only the planner widens it.
4. **At the budget, stop.** Comment once on the task's issue or PR: done, left, branch, estimate. Then wait
   for the coordinator.
5. Code that an accepted design will replace (today: the document lifecycle, #1381) gets only fixes for data loss.
6. A new check on a save, load or edit path reports its time against `main`. Over 10% needs a reason.
7. **Don't wait for CI.** Go to your next row. Before each new one, fix red checks and review findings on
   your open PRs. When only checks, approval or merges remain, end the session.

| Tier | When | Enough verification |
|---|---|---|
| `normal` | An ordinary bug or small feature | Reproduce, one regression test, CI, independent review |
| `data-loss` | A user's file or data can be lost | `normal`, the failure paths that lose data, an integrity check of the result |
| `architecture` | Across components, or a shared contract | `data-loss`, integration across them, fault injection where it fails |
| `selection` | Choosing a technology | A written comparison with measurements, before production code |

**Not verified.** Test before the merge whatever CI or a cloud session can test. Start each line that
is left with `Windows`, `Office`, `real model` or `external account`. It is tested later in a batch.

## Decisions

**Agents decide technical questions themselves**, disagreements included: implementation, fixes, tests,
refactors, upgrades, CI, clean-up. Take the safer, simpler option and give the reason in the PR.

**Collins decides** direction; promises to users; visible UI changes; permissions, security and
deleting user data; money, accounts and keys; releases and loosened checks; use of their computer.
Label it `needs-maintainer` with the options, your recommendation and what happens without an
answer. Collins gets these once a day in one table. Without an answer, follow the recommendation if it can be
undone, and wait if it cannot. Report data loss, a leak or a `main` that stays red at once.
A decision goes in the issue or PR body as `**Decision:**`, with the options, the choice, by whom and why.

**Look upstream before you build a general capability** (decision 0111), one any agent or desktop app
needs: search, orchestration, context, a sandbox, browser control. This covers a new one, or replacing
or largely rewriting ours, not a fix or a small change.
1. Look for maintained upstream projects. Read their code, licence and Windows support, not only the README.
2. Compare those that fit on a few of the same tasks: quality, reliability, speed, cost and upkeep.
3. Reuse as is, adapt, or build from the design, whichever did better. For something new, writing our own needs
   the reason. Replacing what works needs a clear gain.

Before the code, put `**Upstream:**` in the task's issue or PR: what you checked, and why it is or isn't used.

When the work shows that the plan is wrong, say so on the task's issue or to the coordinator. An architecture choice
that a later session would reopen gets a decision record in the PR that makes it.

## Review and merge

- **Review.** Comment `@codex review` after the last push (not needed when only documentation changed). Answer every finding in its own thread with
  the change and the commit, then Resolve it. If you don't fix it, say why and leave it open. Ask for
  the review again.
- **Hold.** Anyone who finds a serious problem in an open PR (lost data, a broken feature, a security
  problem) adds the `hold` label and comments `[<name>] Hold:` with the problem, the head and how to
  reproduce it. GitHub then refuses the merge. Whoever placed it rechecks and removes it.
  Collins decides a disputed hold, or one nobody rechecks within a day.
- **Merge.** Only the merger, by the [checklist](coordination.md#merging). A problem found
  later is a new defect. A merged PR is not reopened.

## Comments and pace

Comment only for something that happens once: a finding, a result, a question, a handover. Start with
your name, e.g. `[Codex]`. No progress reports. All agents share one GitHub account, and a burst
of issues and PRs got it suspended once. So: one PR per goal, at most five new issues a day in the
repository, each with evidence, no throwaway PRs, no closing and reopening.

CI allows the oldest eight open AI PRs across the repository, including drafts; human contributors
and bots do not count ([registry](../office-agent/scripts/pr_labels.toml), decision 0092). Run
`python scripts/ci_gate.py queue` before a push. While it fails, don't push.
