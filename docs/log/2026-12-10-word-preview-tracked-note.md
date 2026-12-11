# Word previews flag tracked changes (shipped)

Why: A Word preview can look final even when the source document has tracked edits. See #1317.

## Shipped

- Word previews show a note when the source document contains tracked insertions, deletions, or moves. The note directs readers to open the file in Word to see the revision marks.
- Route and rendering tests cover the flag, a plain document, and a damaged DOCX package. Detection also covers revisions in headers, footers, footnotes, and endnotes, with one test per story type. Headers, footers and notes are counted by `changes_outside_the_body`, the function CheckDocument uses, now part of the `tools.office.docx` interface. Formatting, table, section and numbering revisions (`rPrChange`, `cellDel` and the rest of the kinds `_review.py` counts) raise the note too, with one test per kind.

## Not verified

- Windows desktop app and native Word conversion.

## Follow-ups

- None.
