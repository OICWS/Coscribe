# Verify the pinned reusable workflow path (shipped)

GitHub reported the reusable workflow path with a commit SHA in run 51998586062.
The offline reader expected a branch suffix and rejected the record.

## Shipped

- The reader checks the exact repository, workflow path and base SHA in both the
  attempt and latest run records. It also requires the separate main ref and SHA.
- The author and an independent reviewer each verified 80 focused tests, including
  14 invalid identity cases. The fast check passed on the candidate based on
  `eb160bae`. The parser and test files are identical on `bab813fe`.

## Not verified

- No new hosted run was performed. The earlier receipts cannot establish a
  successful pre-squash verification or exact coverage equivalence.

## Follow-ups

- Track the remaining evidence work in #1341. The reader stays offline.
  Every squash still requires green main CI.
