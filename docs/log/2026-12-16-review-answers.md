# Executors answer each review finding in its thread (shipped)

Why: the maintainer noticed that the planner answers and resolves each Codex finding it fixes,
while executors fix findings silently, so nobody can tell which finding a commit answered. He
also asked that the product name be written Coscribe in prose.

## Shipped
- `docs/workflow.md` rule 3 and `AGENTS.md`: the executor replies in each finding's thread with
  the fix and its commit, then resolves it; a finding not fixed gets the reason and stays open for
  the planner. Before acceptance every thread, outdated ones included, is resolved or answered.
- `AGENTS.md` and `office-agent/CLAUDE.md` write the product name as Coscribe; package names,
  paths and commands keep `coscribe`.
- A review of `AGENTS.md` as the one guide every session reads (there are no skills): the layer
  list now matches the import-linter contract, repo-relative paths are written from the root,
  the no-signature-lines rule of `office-agent/CLAUDE.md` is stated where sessions read it first
  (a cloud session's defaults add a `Co-Authored-By` trailer), and acceptance of a Codex-written
  PR names the planner's reading of the diff, as `docs/workflow.md` already did.

## Not verified
- Nothing to run: a process change.

## Follow-ups
- none
