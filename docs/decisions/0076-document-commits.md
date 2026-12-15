# 0076. One commit protocol for changes to local documents

Status: accepted design (2026-12-13, Collins, #1381). Builds on 0016, 0025, 0069, 0072 and 0074.
Migration is incremental. Existing formats and limits still apply.

## Context

Two editors can both pass a stale check and then take turns overwriting the same workbook.
An image and its document can move separately. A job may stop after publishing but before
reporting success. Each case needs evidence about a particular edit, beyond a path or a run.

## Decision

Keep local files authoritative. Apply one application contract to every controlled change,
including moves, companion files, restoration, cleanup and future MCP writes.
Engines prepare and validate candidates. The host checks consent and attempt authority.
The document layer alone decides publication, records the outcome and reconciles it on disk.

- Bind an edit to a document, binding generation, exact read set, selection, private draft
  and operation ID. A new read by someone else cannot advance that edit's base.
- Stage required outputs together. Coordinate overlapping resources and recheck permissions,
  bindings, versions and cancellation before claiming publication. Record intent before
  replacing files. Once claimed, report a pending or verified outcome even if Stop arrives.
- Recover from recorded evidence before retrying. Reject reuse with a different request.
  Preserve both versions under uncertainty. A separate copy needs its own authorization.
- Keep unacknowledged edits past panel closure and make critical drafts recoverable across
  restarts. Acknowledge only saved input. Opening an editor leaves the source unchanged.

## Consequences

Use the approved PDF insertion as the starting point for the receipt and recovery protocol.
Retain existing format checks and rollback until a replacement has equivalent tests. Extend
the closest adapter for new work. Do not introduce a separate per-format commit protocol.
Recovery needs local storage and verification time. Multiple files can be temporarily out of
sync to outside readers. Independent programs can race a replacement. A workspace scan can
invalidate a view but cannot establish who wrote a file.

See the [contract, migration and verification plan](../document-lifecycle.md).
