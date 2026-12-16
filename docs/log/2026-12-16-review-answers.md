# Executors answer each review finding in its thread (shipped)

Why: the maintainer noticed that the planner answers and resolves each Codex finding it fixes,
while executors fix findings silently, so nobody can tell which finding a commit answered. He
also asked that the product name be written Coscribe in prose.

## Shipped
- `docs/workflow.md` rule 3 and `AGENTS.md`: the executor replies in each finding's thread with
  the fix and its commit, then resolves it; a finding not fixed gets the reason and stays open for
  the planner. A session whose tools cannot reply in a thread lists the answers under
  `## Review answers` in the PR description.
- `AGENTS.md` and `office-agent/CLAUDE.md` write the product name as Coscribe; package names,
  paths and commands keep `coscribe`.

## Not verified
- Nothing to run: a process change.

## Follow-ups
- none
