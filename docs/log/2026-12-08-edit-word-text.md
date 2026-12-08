# Edit and MultiEdit change the text of a Word file in place (shipped)

Why: #1207 step 5, the last part. As in Claude Code, Edit is the one tool for changing part of a
file: it now works on a .docx too, instead of refusing it as "not a text file".

## Shipped
- Edit and MultiEdit on a .docx replace text inside one paragraph (body and table cells, not the
  table of contents), with Edit's rules: `old_text` unique unless `replace_all`, MultiEdit all or
  nothing, the file read first and unchanged since. Only the words that differ are replaced, so
  the runs around them keep their formatting, and their tabs, breaks and pictures (the `w:t` text
  is changed in place); a changed word takes the formatting of the one it replaces. The change is plain: `ReplaceDocumentText` still makes a tracked one.
- An `old_text` copied from Read's markdown (`# Heading`, `**bold**`) matches once those marks
  are left out, and the result says so. Text across paragraphs is refused with what to use.
- `ReplaceDocumentText` placed a pure insertion ("north" to "far north") at the wrong spot, both
  tracked and plain; it now takes the next word along (`_widen_insertion` in the vendored
  `tracks.py`, noted in its NOTICE). A tracked replacement's inserted text took the formatting of
  the text after it; it now takes that of the text it replaces.

## Not verified
- In Word on Windows.
- With a real model choosing Edit over ReplaceDocumentText.

## Follow-ups
- Headers, footers and footnotes are not searched; `ReplaceDocumentText` does not reach them either.
- `ReplaceDocumentText` with `track_changes=False` still rebuilds the runs it edits, dropping a tab
  or break in them; Edit changes the `w:t` text in place and could serve it.
