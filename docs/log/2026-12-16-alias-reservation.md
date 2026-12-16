# Reserve one document across Windows path aliases (#1381)

## Shipped

A thread lock alone let another process save after the final version check. Commit reservations now also hold an OS name derived from the resolved path across atomic replacement, using a Windows named mutex and a Linux abstract socket for CI. Doc block saves reserve before history recovery, resolve the long companion name and return the normal stale-edit conflict on contention. Nested claims retain the outer reservation.

## Checked

The two-process symlink test failed on main because the competing writer succeeded. It holds publication at the last replace, checks rejection, then verifies exact body bytes, both snapshots and the history index. 55 focused tests passed locally, including interrupted PDF and Doc saves. The three Windows cases run in Windows more checks and fail if the runner has no real short name. Backend fast checks passed. Median of seven 201-block Doc saves after warm-up on Linux tmpfs was 8.69 ms before and 6.69 ms after. This is a cost check only.

Changed-line coverage: Linux cannot exercise the Win32 mutex API. The Windows job exercises all three aliases with two processes and rejects skipped checks.

Docs checked: docs/document-entry-points.md (the same user writes participate in reservations)
Docs checked: docs/manual-checks.md (automated path contention does not replace desktop checks)

## Not verified

Hard links, network shares, external writers and Windows save latency.

## Follow-ups

None.
