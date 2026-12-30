# Local deck build conflict over MCP stdio (shipped)

The existing cross-process race in #1466 called the adapter's private build function.
A client also needs to receive a recognizable conflict through the tool protocol.

## Shipped

- The panel pauses after its last comparison in `tests/test_local_deck_publish.py`.
  An MCP client starts the local server over stdio. It gets a path refusal for an output
  above the root and a deck conflict for a build from the panel's base. The original files
  remain byte-identical until the panel publishes.
- In the reverse race, a panel save competes with compilation and gets a conflict.
  Both tests reopen the winning deck and compare the slide text, source hash, slide hash,
  package digest and archive digest with the expected result.
- The existing claim handles both races. No production path or HTTP permissions changed.

## Not verified

- The Windows-only junction and NTFS alias test runs in CI.

## Follow-ups

- None.
