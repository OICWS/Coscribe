# Bind the open file to one chat message (shipped)

The viewer could show one workbook while a request about “this file” reached the model
without a source.

## Shipped

- The viewer and inline Files preview ask the server for the scoped path, file type and
  SHA-256 when the file opens. When both are open, the latest selection supplies context.
- An ordinary chat message carries that record. At the turn lock the server checks it
  again. A changed, missing or inaccessible file stops the request with a stale-file
  error. This check grants no access and leaves writer revision checks alone.
- The model sees a note on the message. Replay keeps the original words and separate
  file metadata, subject to the conversation's folder grants. Closing the viewer leaves
  later messages unbound.
- A viewer updates the file record when it loads a new revision or acknowledges a
  save. Excel, PowerPoint and Word carry the source digest with the preview. A newer
  file seen only by the later identity check cannot replace what the user saw.
- Editing a chat message revalidates its original file before truncating the
  conversation. If that file is stale, the server restores the original transcript.

## Not verified

- No live provider or Windows desktop run. A scripted chat checks the source record,
  without judging how a model resolves a contradictory request.

## Follow-ups

- Tool search ranking and connector results are separate items in #1341.
