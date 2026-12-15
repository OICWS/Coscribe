# Move a file with its companions (shipped)

A rename could leave a document's history, pictures or registry row at its old name.
The File adapter covers file moves in stage 3 of [the document lifecycle](../document-lifecycle.md).

## Shipped

- MoveFile and the Artifacts menu reserve both names and the associated folders with
  the locks used by editors. Concurrent edits can refuse the move before publication.
- The adapter copies to the destination volume, verifies the group, updates Doc image
  references and history or the deck manifest, and keeps originals through registry
  confirmation. A failed publication or registry update rolls the files back.
- Rebind comment anchors using the matching blocks in the complete rewritten Doc, including
  reference definitions that appear separately from the image. A code example does not count
  as another instance of the image block.
- Registered documents keep their ID. A new file at the old name gets a distinct ID.
  A different registered owner at the destination prevents replacement.

## Not verified

Cross-process locking, process death, power loss and Windows file sharing on a physical drive.
The reservation and registry lock coordinate writers within one process.

## Follow-ups

Whole-directory moves still use the filesystem path. Grouped Slides panel saves remain
under #1359. Copy, trash and external filesystem changes are outside this migration.
