# Compare both Python owners on a Windows runner (#1384)

## Shipped

Measure the same synthetic 2 and 32 page documents with two in-process threads and two Python workers behind a separate supervisor. The driver samples group private bytes and records queue and verified delivery tails. A worker exits after reading. The trial must recover, and only one verified retry can be acknowledged. The proposed decision criteria await Collins. No host is selected.

## Checked

Both orders and sizes completed locally with 192 timed reports plus warm-up and fault cases. Checked capacity, late delivery after cancellation or revocation, owner survival and replacement of a lost worker. Ruff and workflow parsing passed. Linux memory is USS, excluded from the Windows baseline.

## Not verified

Packaged Electron, desktop Office locks, non-synthetic workloads, installation, upgrade and rollback. The SQLite gate belongs to the test driver. No Rust run.

## Follow-ups

Confirm the proposed criteria with Collins before comparing any other language.

## Windows results

[Windows CI on 24f4f5a0](https://github.com/OICWS/Coscribe/actions/runs/49567729490/job/152624480150), build 26100, Python 3.11.9. Each row contains 24 verified reports after warm-up. The job retained per-request samples in the `python-owner-trials` artifact. Both owners passed capacity, cancellation, revoked access and single-delivery checks. The in-process application restarted on worker exit. The separate owner stayed up and replaced the lost worker. All eight trials recovered, with no traceback.

| Pages | Order | Python owner | Queue p95 ms | Verified delivery p95 ms | Sampled group peak private MiB | Recovery ms |
| ---: | ---: | --- | ---: | ---: | ---: | ---: |
| 2 | 1 | in-process | 7.38 | 9.61 | 37.08 | 163.96 |
| 2 | 2 | separate | 4.57 | 5.84 | 66.8 | 157.22 |
| 2 | 3 | separate | 4.54 | 6.1 | 65.12 | 162.28 |
| 2 | 4 | in-process | 7.49 | 9.06 | 37.25 | 156.6 |
| 32 | 1 | in-process | 20.67 | 24.29 | 38.35 | 170.27 |
| 32 | 2 | separate | 13.26 | 17.52 | 69.43 | 161.18 |
| 32 | 3 | separate | 11.73 | 15.75 | 69.54 | 171.23 |
| 32 | 4 | in-process | 20.09 | 24.45 | 38.28 | 160 |

For 32 pages both separate-owner trials had lower queue delay and about 31 MiB higher sampled peak private memory. Two pairs on a hosted runner cannot establish a host choice. The [proposed thresholds](../office-runtime-validation.md#decision-criteria-pending-collinss-confirmation) still require confirmation.
