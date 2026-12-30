# Mutation runs replace an existing `[tool.mutmut]` table (shipped)

Why: on #1499 and #1501 the mutation job for `web/app.py` stopped before any mutant. Its own tests
include `tests/test_mutation_changes.py`, whose #1495 test calls `_prepare_module` inside the
scratch copy; that copy's `pyproject.toml` already held `[tool.mutmut]`, so the nested copy declared
the table twice and TOML refused it.

## Shipped

- `scripts/mutation.py` drops any `[tool.mutmut]` table (and its subtables) from the copied
  `pyproject.toml` before it writes its own; the engine packages are still copied as #1495 made them.
- When a pull request changes only the runner, its mutation job also mutates `web/app.py` with that
  module's own tests, so the runner's tests run inside the copy the runner made.

## Not verified

- Only on Linux, as the job runs; mutmut does not run on Windows.

## Follow-ups

None.
