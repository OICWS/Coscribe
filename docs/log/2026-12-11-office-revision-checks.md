# PowerPoint and Excel check the version the conversation used

## Shipped

- The coordinator shares the file tools' revision dictionary with its Office tools.
  Each conversation keeps its own SHA-256 digests. The early edit guard consults
  the reader's observations. The writer compares again under its file lock.
  A conflict leaves the file and proposed edits alone. A first write still works.
- A workspace scan is a hint. For a known workbook or deck, foreground RunPython
  and RunNode can report the exact output from a completed ZIP save, synchronous
  Node copy or Node buffer save. The host checks the original binding, write scope
  and live digest under lock, including selected folders outside the workspace.
  An unsupported save, failed script or handoff leaves the prior observation in place.
  Read the file again before editing changed bytes.
- This is a cooperative check. A script controls its own process. Its evidence cannot
  grant access, authorize cleanup, guarantee exclusive writes or serve as a durable receipt.

## Not verified

- Desktop PowerPoint and Excel. Outside processes can race a replacement.

## Follow-ups

- #1264 and #1381 cover private drafts, independent delegated work, the remaining
  writers and recovery. MCP writes are also tracked in #1261.
