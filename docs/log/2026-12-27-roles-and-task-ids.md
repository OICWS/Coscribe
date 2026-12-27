# Rules name roles, and every task has an ID (partly shipped)

Why: the maintainer wants any agent to be able to join without confusion. The rules contradicted each other
about who merges, and nothing stopped two agents from taking one task (decision 0101).

## Shipped
- `docs/workflow.md` starts with "How to join" and is 1,500 words (was 5,600). Planning, assigning, the daily
  report and merging moved to `docs/coordination.md`.
- Rules name roles. Who has them is only in #2063.
- `scripts/pr_task.py`, a step of `PR text`: a pull request names its task's ID, and two open ones never
  share one. It only reports for now.
- `scripts/pr_size.py` warns about a pull request over about 600 changed lines. An independent check of recent
  merges found three of 2,000 to 3,300 lines, and the largest had an unnoticed side effect.
- The advisory report no longer compares owner labels on issues (`CLAIM`).

## Not verified
- real model: the text was tried with two vendors (Claude and DeepSeek), each with and without a task. All
  four named role, task, files, stop rule and merger correctly, and the two without a task did not start.
  None carried a task through to a merge.

## Follow-ups
- When Batch 48 ends, the coordinator opens the next Plan issue with IDs, points `docs/plan.md` to it and
  sets `required_from`.
