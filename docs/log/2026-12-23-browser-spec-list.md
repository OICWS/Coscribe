# The browser spec list comes from the merged tree (shipped)

Why: a merge candidate takes `e2e.yml` from `main`, and the list of specs to run was written in it. So
a pull request that added a spec could never pass: its file was there and the list did not have it.

## Shipped
- `frontend/tests/e2e/specs.json` is the one list: the specs that run, and those left out with the
  reason. `scripts/e2e_specs.py`, taken from `main`, reads it after the merged tree is checked out. It stops the run when a
  spec file is in neither list or the list and the files disagree in another way. The same 65 specs run.
- The required `loosened` check names a spec that no longer runs before a merge, left out or
  deleted. It needs a `Loosened:` line and the maintainer's label like the other limits.
- A push that adds a spec without listing it fails `test_e2e_specs.py` at once.

## Known limits
- Renaming a spec counts as taking one off, so it needs the label too.
