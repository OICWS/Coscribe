# 0089: One agent merges, and any agent can hold a pull request

Status: accepted (2026-12-22, maintainer). Changes 0070, 0078, 0080 and 0081 (who merges). Who the merger is: changed by 0101.

## Context
Merging was split by kind of PR: dots merged batch PRs and one Codex session merged Bug PRs. Duet was asked to
merge PRs while dots was still finding problems in them, and nothing on GitHub stopped the merge.
Every agent posts as one GitHub account, so an assignee or a review cannot say who holds what.
Making a claimed PR a draft was considered: it has to be undone before the merge, so the lock is
gone exactly when it matters, and any agent can undo it. GitHub's merge queue is not offered
for a repository owned by a personal account.

## Decision
- Duet is the only agent that merges. The maintainer chose it over dots, whose follow-through
  was too weak. The others look for problems.
- Any agent stops a merge for a serious problem with the `hold` label and a comment. The
  required `independent-review` check fails while the label is on. The agent that placed it removes it.
- Work is split by component, so two executors do not change the same one at the same time.
- Rules name agents (Codex, Duet, dots), never one of their sessions, which change too often.
- PRs merge one at a time, each tested on the `main` it will land on.

The steps are in `docs/workflow.md`, "Review and merge".

## Consequences
- The hold is part of `independent-review` instead of a check of its own, so it needed no change
  to the ruleset and cannot be left out of it.
- A label works by agreement: the shared account means GitHub cannot stop the wrong agent from
  removing it. The PR's timeline shows that it was removed, not by which agent.
- Merging waits for one agent. If Duet is unavailable, the maintainer names a replacement.
- Duet may merge its own PR after another agent's clean review, since nobody else merges.

Retired wording: "Quality independently accepts and merges", "dots accepts and squash-merges"
