# Measure a Rust supervisor against isolated Python on Windows (#1384)

## Shipped

The optional #1477 driver flag compares two supervisors on identical Python PDF workers. Both enforce bounded FIFO admission and check lease IDs. The shared driver verifies every result, injects worker loss, tests cancellation, revoked access and duplicate delivery, and checks process cleanup. The Windows job retains partial samples and runs the original Python modes again with the flag off.

## Checked

Local Linux smoke covered one pair per size and all eight original trials, plus four unit tests, Ruff and rustc --edition=2021 -O. Linux timing does not enter the decision.

Docs checked: docs/office-runtime-validation.md (thresholds confirmed, measurement method fixed before the run)

**Recommendation for Collins: keep Python.** Eight concurrent 32-page reads saved 0.54 ms (2.19%) at p95. The paired interval includes zero. Better recovery and memory do not meet the delivery requirement. No further tuning or migration is proposed.

[Windows run at 9348819e](https://github.com/OICWS/Coscribe/actions/runs/49691658500/job/153066635665) · [raw paired and fallback samples](https://github.com/OICWS/Coscribe/actions/runs/49691658500/artifacts/16949059584). Python 3.11.9 and rustc 1.100.1. Each size had 18 alternating blocks, 24 measured reads per owner per block. All 1,728 timed reports verified. Positive paired differences favor Rust.

| Confirmed criterion | Isolated Python | Rust supervisor | Result |
| --- | ---: | ---: | --- |
| 32-page delivery p95, at least 10% faster | 24.65 ms | 24.11 ms | Miss, 2.19% |
| Same p95, at least 5 ms faster | 24.65 ms | 24.11 ms | Miss, 0.54 ms |
| Win at least 14 of 18 blocks | 6 | 12 | Miss |
| 95% paired median interval above zero | | −0.405 to +2.085 ms | Miss |
| 2-page p95, at most 5% slower | 9.95 ms | 9.58 ms | Pass |
| Queue p95, at most 5% slower | 15.29 ms | 14.87 ms | Pass |
| Recovery p95, at most 10% slower | 346.46 ms | 231.02 ms | Pass |
| Peak group private memory, at most 16 MiB more | 66.77 MiB | 57.93 MiB | Pass |
| Capacity, cancellation, revocation, verified retry, no duplicate or leaked process | 36/36 | 36/36 | Pass |

**Rollback failed on the initial run.** The paired phase completed. With the flag off, the final original in-process test saw WinError 109 in pipe polling after the deliberate exit. The harness handled that signal only at receive. The fix checks for the expected exit at either point and propagates unrelated failures. [Python-only recheck](https://github.com/OICWS/Coscribe/actions/runs/49692168904) passed all eight original trials after the fix ([raw output](https://github.com/OICWS/Coscribe/actions/runs/49692168904/artifacts/16950598235)). The original failed trial remains in the artifact. The paired measurement was not repeated. The workflow now requires explicit dispatch with `rust_trial` for another paired run.

## Not verified

No production migration, installer, packaged Windows rollback or end-user workload.

## Follow-ups

None.
