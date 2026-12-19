# PDF object comparison (shipped)

Why: A footer edit can leave the file readable while losing a bookmark or form widget.

## Shipped
- The standalone PDF engine compares two byte strings against declared targets.
  It checks pages, annotations, links, labels, forms, outlines and properties,
  and separates unchanged targets from missing ones.

## Not verified
- Rendered appearance, signature validity and XFA contents.

## Follow-ups
- Connect the PDF writers and the local MCP adapter in #1381 and #1275.
