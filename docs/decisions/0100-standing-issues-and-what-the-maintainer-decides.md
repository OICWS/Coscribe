# 0100: A few standing issues, and agents decide technical questions

Status: accepted (2026-12-27, maintainer). Builds on 0071.

## Context
The Plan issue #1341 had grown to more than 60 rows with run numbers and daily progress in them, and two
bug registers held 292 rows of which three were open. Temporary rules (who merges, how many PRs) were
spread over the plan, prompts and chats. Recurring work ran only when somebody thought of it.
Agents asked the maintainer about technical details, while "Not verified" lines were never tested.

## Decision
- Each standing issue holds one kind of information: the plan of one batch, the bug register, the daily
  report, recurring maintenance, Windows and Office acceptance, and current roles with temporary rules.
  A body says what is true now. Plan and register are replaced, not extended.
- Temporary rules have an end date, change only with the maintainer's approval, and cannot loosen a check.
- Agents decide technical questions, also when they disagree. The maintainer decides direction, promises,
  visible UI, permissions and security, money and accounts, releases and loosened checks, once a day in one table.
- What a PR could not verify is collected by scenario and tested in batches.
- `@claude` on GitHub answers the maintainer's questions and cannot change code. Its job uses the
  workflow's own token with read access to the code, because the Claude app's token can write whatever the
  job's `permissions` say.

The steps are in `docs/workflow.md`.

## Consequences
- Changing who does the recurring work is one edit in the roles issue.
- A rule in an issue is not reviewed like a file. That is why it expires and may not loosen anything.
- `@claude` replies come from `github-actions[bot]`.
