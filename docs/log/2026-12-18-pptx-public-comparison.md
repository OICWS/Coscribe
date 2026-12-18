# Compare PowerPoint edits without saving a file (shipped)

A read-only check can identify changes by scope. A writer also knows the values
it intended to save and must reject a dropped or altered edit.

## Shipped

- The PPTX engine compares two byte snapshots with targets bound to original slide
  and shape IDs. It reports changed, unchanged and unverified locations.
- The app and the standalone editor keep their independent pre-save checks.
  The preservation scorer uses the same comparison and applies its own policy for
  theme changes and slide redesign.

## Not verified

Desktop PowerPoint rendering and live model runs.

## Follow-ups

The standalone MCP tool follows the other comparison engines in #1275.
