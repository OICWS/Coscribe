# 0077. Recover Office jobs from decisions and verified effects

Status: accepted design (2026-12-13, Collins, #1384). Narrows 0035 for work resumed
under an approval. Host narrowed by 0079 (it stays in Python). Builds on 0032–0036, 0043, 0051, 0069 and 0074. Rollout is incremental.

## Context

A paused run can ask about one task and then execute an edited definition. A graph may
also replay a step after its file was replaced. Resuming the conversation alone cannot
tell a person which action they authorized or whether it already took effect.

## Decision

Give the application one durable owner for a job across attempts. It records the plan,
pauses, answers, grants to recheck, usage, cancellations and references to results.
An executor can resume computation. Only the owner may authorize further effects.

- Freeze the root and called definitions, tool versions, inputs, target revisions and
  intended action at approval. Consume an answer once for that pause. An upgrade requires
  a visible comparison and a new decision for changed work. Keep version history.
- Carry one operation ID across retries of the same intent. Check current authority and
  attempt at the document service's publication claim, ordered against Stop. Only that
  service installs local changes and verifies receipts. Resolve uncertainty before retry.
- Keep Office engines callable directly. A delegated job goes through the same admission,
  recovery and delivery rules regardless of client. Keep Code out of workflows (0005).

## Consequences

Start in Python with the existing approved PDF insertion. Preserve old records and recover
unprovable pauses explicitly. Store private evidence locally and limit its disclosure.
Keep LangGraph behind an executor and history reader as those boundaries become usable.
The runtime pays for durable writes and verification. It can require inspection even if
an operation appears to have failed. External systems can leave an effect unknowable.

See the [job protocol and migration](../office-runtime.md) and [failure tests](../office-runtime-validation.md).
A Rust owner depends on equivalent correctness, a measured Windows benefit and safe rollback.

Retired wording: "A run still reads its task's current definition at each action, as before; versions record it, they do not pin it."
