# RunPython and Skill in the fixed tool list (49-27)

Why: the maintainer approved making these already available capabilities
directly available without an extra ToolSearch round.

## Shipped
- Register the two existing names in the coordinator's fixed core list.
  The existing tool availability, argument definitions, permissions,
  approval and execution rules remain in force. No system-prompt wording changes.
- Update only their serialized fixed tool snapshot entries; the hidden-tool
  catalog still lists the tools that are actually deferred.

## Verification
- A synthetic first-request model check verifies both are bound and
  unrelated built-ins remain deferred. The prior RunPython recall queries
  are retained as no-search controls.
- Estimate the extra serialized ordinary-request prefix privately using the
  existing offline token approximation, including ToolSearch's index.
  Providers binding all built-ins already have these declarations.

## Not verified
- Provider billing, cache behavior and task quality with real models.
