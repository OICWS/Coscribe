# 0105. Choose the editor for each slide

Status: proposed for #2083. Narrows 0072 for generated decks. Narrows 0082 for verified SVG edits. Extends 0016 and 0093.

## Context

Saving the eight-slide Q3 report in Windows PowerPoint rewrote every slide
and its relationships, even without an edit. Shape names and IDs survived.
Changing a title could also change its box and language. A new glow on
slide 2 must survive an edit to slide 1, including a later undo or rebuild.

## Decision

Choose the editor per slide. Keep one transaction and history for the deck.

- A generated page owns a drawing it can reproduce, including the targets
  of its relationships. Keep SVG for verified edits. Sections can serve
  as the working view. Existing section sources keep their own checks.
- Before saving a matching page, reproduce the recorded build with its
  pictures. Project the requested fields onto the current slide. Verify
  both the changes and the untouched parts against the current package.
- An externally changed drawing belongs to the file. Show its real preview
  and use the native operations in 0072 with the current package revision,
  slide ID and local shape ID. Its old page cannot replace it.
- Return to SVG only if names and IDs match and compiling the updated page
  reproduces the saved drawing. Keep the file for ambiguous matches or
  unsupported effects. Reading the presentation never writes a page.
- Keep the build record separate from the exact file revision. Stage the
  pages, file, receipts and history under the deck lock. Check the inputs
  again before publishing. Refuse stale or partial transactions.

## Consequences

Capture the latest external save before the first panel edit. Undo stops
there. Restoring the file and pages together uses more disk space. A rebuild
needs approval to replace external changes it cannot reproduce. Imported
presentations still use their native operations and in-memory history.

Retired wording: "Keep one owner for each deck.", "Other section edits still convert to a section."
