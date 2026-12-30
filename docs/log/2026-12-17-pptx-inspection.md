# Shared inspection for imported presentations (shipped)

## Shipped

- [coscribe-pptx](../../office-agent/packages/coscribe-pptx/README.md) identifies an input
  by its byte digest, reports the slide size and lists slide and shape IDs, supported
  operations and refusal reasons. Ambiguous targets stay read-only.
- The imported Slides card uses the same inspection for its controls and its edit checks.
  The app still owns rendering, file publication and undo. Inspection writes nothing.

## Not verified

- A live PowerPoint session.

## Follow-ups

- Native patching, command-line editing and the plugin follow in #1261 E2–E4.
