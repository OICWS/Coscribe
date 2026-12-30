# [runtime] Reserve approved tool effects before dispatch and replay recorded replies (#1488)

## Shipped

Store one SQLite intent for an approved non-read call, keyed by thread, tool call ID, name and normalized arguments. A completed call returns its redacted ToolMessage. A missing result reports uncertainty without a second dispatch. Document operations owned by the PDF and Doc commit paths retain their existing operation IDs. Approval logic is unchanged.

## Checked

The approval replay test sent the same fake mail twice on main. With the record it sends once and returns the same result twice. A simulated exit after reservation leaves an uncertain intent across reopen. A simultaneous duplicate with reordered arguments cannot acquire the call. 146 tests passed, one skipped. All 25 import contracts and backend fast checks passed.

## Not verified

No live providers or physical power failure. A remote action without a durable reply still needs verification. Old conversations are not migrated.
