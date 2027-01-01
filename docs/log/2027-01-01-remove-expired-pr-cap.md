# Remove the expired AI pull request limit override (shipped)

Why: The one-day exception in #2187 ended at 07:00 UTC on January 1, 2027.
The configured limit of eight had already taken effect.

## Shipped
- Removed the clock check and the temporary limit of twelve from the CI gate.
  The gate reads the existing limit from `pr_labels.toml`.
- Kept the queue regression that counts an older draft while later requests
  enter in order as slots open. Human contributors and bots remain exempt.
  [Decision 0092](../decisions/0092-full-checks-once-before-the-merge.md) still applies.

## Not verified
- The overflow test simulates queue changes. No live pull requests were
  closed or rerun to exercise it.
