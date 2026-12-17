# 0082. An isolated grouped icon edit keeps its authored SVG

Status: proposed for the approved #1542 pilot. Narrows 0016 for three icon operations.

## Context

A generated panel and its building symbol can become one residual drawing in a section.
Saving that section after a symbol change would lose the link to the original child.

## Decision

For a supported grouped icon, move, tint and delete act on the inspected SVG revision.
The page stays SVG. The generated editor still converts to a section on a regular
section save. Old sections without source provenance stay atomic.

The engine resolves an authored ID or a revision-scoped key and checks the parent,
paint order and allowed action. The app binds that edit to the current slide and
deck version, rebuilds privately, and publishes with the existing history protocol.
A detached export has native slide and shape IDs. Never reuse generated selection
keys there. The native contract in 0072 is unchanged.

## Consequences

The card can request a tree for drill-in without changing older clients. A changed
anonymous icon gets a persisted ID. Deletion returns no successor. The app keeps
the original ZIP timestamps and digest for exact undo after a validated rebuild.

Retired wording: "A slide becomes a positioned HTML section when the user first edits it in the app."
