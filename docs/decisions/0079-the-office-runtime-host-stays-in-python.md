# 0079. The Office runtime host stays in Python

Status: accepted (2026-12-16, Collins, #1384). Narrows 0077 (the host it may move to).

## Context

0077 left the job owner's language open: a Rust owner could follow equivalent correctness, a
measured Windows benefit and safe rollback. The paired Windows trial (#1483,
[log](../log/2026-12-16-runtime-owner-trial.md)) put a Rust supervisor in front of the same
Python workers as isolated Python. It missed every requirement for faster delivery that Collins
had confirmed: 32-page p95 delivery was only 2.19% (0.54 ms) faster, it won 12 of 18 blocks, and
the paired interval crossed zero.

## Decision

End the Rust trial, with no second round. The Office core and the job owner stay in Python. A
component may move to Rust only when it has been measured, is compute-heavy and has a stable
interface, each on its own evidence and its own record. The next runtime work is #1488.

## Consequences

- No host rewrite is planned, so no packaging, debugging or rollback cost for a second language.
- The choice between the in-process owner and a separate Python owner still follows the packaged
  Windows checks in `docs/office-runtime-validation.md`.
- `scripts/runtime_owner.rs` and the workflow's manual `rust_trial` input stay only to reproduce
  the measured result.

Retired wording: "consider moving admission, scheduling, leases, process control and recovery to Rust", "before a Rust trial"
