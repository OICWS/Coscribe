# A shared contract for editing and recovering documents (design shipped)

Why: A writer can make a stale decision before taking a lock. A document can also change
before its companion files or the job that requested the change record success.

## Shipped

- [Decision 0076](../decisions/0076-document-commits.md) and the [document lifecycle](../document-lifecycle.md)
  record the accepted direction in #1381 and how the five existing paths converge.
- The design separates authorization, format validation and evidence of publication.
  No product behavior changes in this PR.

## Not verified

- Migration of individual writers, cross-process exclusion, packaged Windows recovery and
  fidelity in desktop Office remain separate implementation and verification work.

## Follow-ups

- Exercise competing edits, identity reuse, failed moves and stale selections first.
  Keep #1264 for workspace requirements, #1359 for slide fidelity and #1384 for run recovery.
