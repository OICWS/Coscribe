# 0086. Route slide edits by owner and share native operations

Status: proposed under #1359 and #1261. Extends 0069, 0072, 0082 and 0084.

## Context

A page projection can collapse siblings into one drawing. Its bounds or label
cannot identify a writable child. The app also edits tables outside the four
native operations shared by the panel and MCP. A second writer can drift.

## Decision

- A generated page has one source in its manifest. Keep authored SVG when
  the operation can be proved against it. A section remains authoritative
  for existing sections and new pages created by section-based workflows.
  A preview is disposable. Selecting a child never converts the page.
- Keep 0016 conversion for supported edits that need it. Prove equivalence
  before transfer, then commit source, manifest and output together. Retain
  the old owner on failure. Never reconstruct children from flattened art.
- An imported deck owns its OOXML, with manual layout. Address the slide ID,
  local shape ID and optional cell within the inspected package revision.
  Generated keys carry the page revision and parent. Refuse stale, ambiguous
  or unsupported targets. Refresh keys after commit and after undo.
- Advertise only operations that the owner and calling client can perform.
  The app owns locks, staging, history and recovery. The engine applies typed
  edits, verifies the declared scope against the original and returns bytes
  and a receipt. MCP translates requests within its own file policy.
  Preserve the previous version and draft on refusal. Undo checks the current
  revision and restores the previous owner. Native history remains in memory.

## Consequences

Pilot cell text first, then bounds and picture replacement separately. Each
needs identical outcomes through each enabled client, a rejected sibling edit,
a stale-revision control and a preserved original. Disable the new route on
regression. Never retry a rejected operation through a weaker writer.
Retire conversion per operation only after mixed pages, layout, undo and
reopen match on real files. Record desktop PowerPoint checks separately from
#1510 edit correctness and preservation scores. No new generation default here.
