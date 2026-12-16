# Measure a Rust supervisor against isolated Python on Windows (#1384)

## Shipped

The optional #1477 driver flag compares two supervisors on identical Python PDF workers. Both enforce bounded FIFO admission and check lease IDs. The shared driver verifies every result, injects worker loss, tests cancellation, revoked access and duplicate delivery, and checks process cleanup. The Windows job retains partial samples and runs the original Python modes again with the flag off.

## Checked

Local Linux smoke covered one pair per size and all eight original trials, plus three unit tests, Ruff and rustc --edition=2021 -O. Linux timing does not enter the decision. Windows results will be recorded before review.

Docs checked: docs/office-runtime-validation.md (thresholds confirmed, measurement method fixed before the run)

## Not verified

No production migration, installer, packaged Windows rollback or end-user workload.

## Follow-ups

None.
