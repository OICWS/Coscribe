# Word fidelity checks score individual revision decisions (shipped)

An unchanged contract can already contain the requested wording in its accepted
text view, even while the revision is pending and preservation scores 100%.

## Shipped

- Word tasks can list the original text revision IDs in `tracked.accept` and
  `tracked.reject`. The scorer checks each affected paragraph in both views and
  verifies that all other revisions remain pending. A nested decision can change
  the text of a pending parent revision.
- Offline #1510 controls reject an untouched original, accepting every change,
  and rejecting the requested changes instead of accepting them. Only the
  requested decisions pass, even when all four files satisfy the same text fact.

## Not verified

- No model run or real-file benchmark. The fixtures are synthetic DOCX packages.

## Follow-ups

- #1510 still tracks reviewed real-file tasks and the benchmark results.
