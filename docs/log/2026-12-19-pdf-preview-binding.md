# Keep Files messages on the PDF revision the preview received (shipped)

The Files panel could receive one PDF and later attach a replacement from the same path.

## Shipped

- The iframe URL and SHA-256 come from the same PDF response. A different digest
  from the scoped file lookup blocks sending and asks the user to reopen the file.
- The server still checks the binding again when a message arrives. The tab releases
  its object URL when closed.

## Not verified

- Windows desktop PDF rendering. Chromium tests check response and download bytes
  and the binding sent by the composer.

## Follow-ups

- None.
