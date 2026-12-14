# Preserve changes outside the slide XML on rebuild (shipped)

A presentation can change without a change to any slide or its immediate relationships.
Editing another page could reset the slide size, restore an old theme or overwrite the
Excel workbook behind a chart (#1408).

## Shipped

- A generated deck's `build.json` records a SHA-256 digest of member names and contents.
  A second hash ties the exact ZIP to that digest. Only a mismatch requires opening each
  member again. Repacking identical parts in another order or compression level is harmless.
  The slide hashes still identify direct edits. Both checks protect a renamed deck's binding.
- A preview checks the current build and selected pages. The panel checks the output before
  preparing an edit and again before publishing it. Agent builds prepare a private candidate
  and record only its contents. A change to the destination during compilation stops the
  replacement, even if the user agreed to replace a previous change.
- Opening a deck with an older record retains its slide checks without rewriting the record.
  On the first write, unchanged local sources must reproduce the complete old package in a
  temporary directory. Otherwise the original stays in place. This includes templates and
  assets the limited check cannot reproduce. Only a successful build records new proof.

## Not verified

- Interactive Windows PowerPoint, recovery after process termination and another application
  writing during the final replacement. A changed embedded workbook was tested separately
  from its chart's cached values.

## Follow-ups

- #1359 covers live Office verification, legacy recovery, and coordination of source pages,
  exported files and history after an interruption.
