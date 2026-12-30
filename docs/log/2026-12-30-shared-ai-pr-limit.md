# One shared AI pull request limit (shipped)

Why: The maintainer approved replacing four agent identity labels and their quotas
with a shared repository limit ([0092](../decisions/0092-full-checks-once-before-the-merge.md)).

## Shipped
- The oldest eight open AI PRs keep their CI room, drafts included. Human contributors
  and bots do not count; existing queue and review checks keep their rules.
- The Plan task or PR description identifies the executor. Only functional labels
  remain part of the governance report.

## Not verified
- Live GitHub CI and the actual label deletion are not part of the local test.

## Follow-ups
- The coordinator deletes the four identity labels only after the change merges and
  main CI passes.
