# Compare both Python owners on a Windows runner (#1384)

## Shipped

Measure the same synthetic 2 and 32 page documents with two in-process threads and two Python workers behind a separate supervisor. The driver samples group private bytes and records queue and verified delivery tails. A worker exits after reading. The trial must recover, and only one verified retry can be acknowledged. The proposed decision criteria await Collins. No host is selected.

## Checked

Both orders and sizes completed locally with 192 timed reports plus warm-up and fault cases. Checked capacity, late delivery after cancellation or revocation, owner survival and replacement of a lost worker. Ruff and workflow parsing passed. Linux memory is USS, excluded from the Windows baseline.

## Not verified

Packaged Electron, desktop Office locks, non-synthetic workloads, installation, upgrade and rollback. The SQLite gate belongs to the test driver. No Rust run.

## Follow-ups

Confirm the proposed criteria with Collins before comparing any other language.
