# One shared save and recovery path for the approved PDF insert (partly shipped)

A retry after a lost reply must not insert the same page twice. Stage 2 of #1381 moves
that decision out of the PDF adapter while keeping the existing approval and run store.

## Shipped

- `SingleFileCommit` in `tools/_document_commit.py` checks the request and files, records
  intent before replacement, and verifies the bytes on disk before confirming the save.
- Only one unconditional approval followed by one literal PDF insertion uses this path.
  The runtime checks the grant, approval and attempt. The adapter checks the PDF page count.
- Existing 0074 receipts remain readable. A claimed operation without a matching result
  requires inspection. A retry cannot replace a different file with the candidate.

## Not verified

- Power loss, independent processes writing at the instant of replacement and the packaged
  installer. The process interruption tests cover one local application instance.
