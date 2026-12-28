# 0101: Rules name roles, and a coordinator assigns every task by ID

Status: accepted (2026-12-27, maintainer). Changes 0071 (claiming) and 0089 (who merges). Builds on 0100.

## Context
The maintainer wants any agent to be able to join without confusion. A review of the rules found them
naming different agents for one job: the roles issue gave merging to dots, `AGENTS.md` to Duet.
Tasks were claimed with labels and issue statuses, while the real tasks were rows of the Plan issue, so
two agents could take one row and nothing noticed. Several agents edited the same issue bodies, and
GitHub keeps only the last write. An agent had about 9,500 words of rules to read first.

## Decision
- Rules name roles. The names stand only in the roles issue (#2063).
- The coordinator assigns each task as one row of the Plan issue, with an ID, an owner, files and a
  done-when. An agent without a row does not start. Labels and statuses no longer claim anything.
- A pull request names its task's ID. `scripts/pr_task.py` fails one without an ID, or with an ID that an
  older open pull request has.
- Each standing issue body has one writer. Everyone else comments.
- `docs/workflow.md` is for everyone and stays near 1,500 words. `docs/coordination.md` has the rest.
- A finished batch is sampled by an agent that built none of it.

## Consequences
- Agents picking their own work was rejected: with one shared account a claim cannot be made atomic.
- The shared account also means that GitHub cannot tell who edits, claims or merges. The ID check stops
  double work, not a wrong agent.
- The ID check only reports until the coordinator sets `required_from` in `scripts/pr_labels.toml`
  with the first Plan issue that has IDs, so open pull requests are not blocked.

Retired wording: "Duet is the only agent that merges", "only Duet does", "Screenshots: dots"
