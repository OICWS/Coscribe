# [ci] Copy engine sources into mutation runs and show child errors (#1378)

## Shipped

The mutation workspace omitted the package tree resolved by the local MCP child. Copy each package source into both scratch trees. A failed subprocess now reports stderr. A runner-only change exercises deck_version with the panel publication tests so CI checks a real baseline.

## Checked

The new scratch-tree test failed before the copy. All 12 mutation and local publish tests passed after it. Ruff passed. The runner selected panel_revision.py on this diff.

## Not verified

No local mutation run. The Linux job runs mutmut on this PR.
