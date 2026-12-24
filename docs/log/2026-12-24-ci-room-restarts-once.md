# `CI room` starts a turned-away run again only once (shipped)

Why: a run started again keeps the limits of its own commit. When `main` raised the limit to 8, two
pull requests that still had 5 were started, refused and started again about every 20 seconds.

## Shipped
- `scripts/ci_gate.py rerun` skips a run that was already started again and refused. Merging `main`
  into the pull request gives it the new limits.
- `CI room` was switched off by hand to stop the loop, and is switched on again after this merges.

## Not verified
- none
