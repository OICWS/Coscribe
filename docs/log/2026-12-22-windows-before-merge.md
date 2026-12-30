# The full Windows tests run before the merge, not on every push (shipped)

Why: the second step of decision 0092. Windows took about 18 runner minutes per push, and the merge
candidate runs the same tests again on the merged tree.

## Shipped
- `windows.yml` lost its `pull_request` trigger. It runs in the merge candidate, nightly and by hand.
- The maintainer changed the ruleset first (2026-12-22): it requires `full-checks`, no longer
  `pytest`. Real merge candidates had already put that status on pull requests.
- A group may hold up to 10 small, separate pull requests, at most 5 when one is large or risky.
