# Check accepted pull requests together before merging (shipped)

Green checks on separate branches missed a changed OpenAPI upload field when #1367
and #1379 were combined.

## Shipped

- The [merger](../workflow.md#review-and-merge) can run an advisory check on
  a single PR or a batch in order. Each job tests the changes through one PR
  against the dispatch SHA, showing the heads and the trees before and after that merge.
- The planner and candidate preparation run from main with read-only permissions.
  Credentials are confined to preparation. Test jobs never update a branch or merge a PR.

## Not verified

Hosted dispatch from main before merge. The local rehearsal used historical commits.

## Follow-ups

Collins chooses among the GitHub enforcement options in #1395. Required checks are unchanged.
