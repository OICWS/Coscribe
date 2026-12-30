# AGENTS.md keeps only general rules; executors answer each review finding (shipped)

Why: the maintainer noticed that the planner answers and resolves each Codex finding it fixes,
while executors fix findings silently, so nobody can tell which finding a commit answered. He
also asked that the product name be written Coscribe in prose.

## Shipped
- `docs/workflow.md` rule 3 and `AGENTS.md`: the executor replies in each finding's thread with
  the fix and its commit, then resolves it; a finding not fixed gets the reason and stays open for
  the planner. Before acceptance every thread, outdated ones included, is resolved or answered.
- `AGENTS.md` and `office-agent/CLAUDE.md` write the product name as Coscribe; package names,
  paths and commands keep `coscribe`.
- `AGENTS.md` keeps only what holds for every change (invariants, the checks before a push, how
  sessions work together) and a map of where each kind of guidance lives; the details moved to
  the narrowest document that owns them: the layer list to `office-agent/pyproject.toml`, the
  sandbox wording to `ARCHITECTURE.md`, the issue-first and pace rules to `docs/workflow.md`,
  the `Loosened:` and Windows-job rules to `office-agent/CLAUDE.md`, the `slice.py` output guide
  to `docs/components.md` (its generator), and the project's direction to `docs/plan.md`.
- `AGENTS.md` states the no-signature-lines rule up front, since a cloud session adds a
  `Co-Authored-By` trailer by default.

## Not verified
- Nothing to run: a process change.

## Follow-ups
- none
