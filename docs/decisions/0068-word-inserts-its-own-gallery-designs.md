# 0068: Word inserts its own gallery designs when it is installed

Status: proposed 2026-12-05 (#1244). Adds to 0012 what Microsoft Office is used for; 0012's
engines and its rule that no code path needs LibreOffice stand.

## Context
A request can name one of Word's gallery designs: a header or footer layout ("Ion (Light)"), a
page number style, a cover page, a text box, a watermark. Each is a building block in Word's own
template, with its styles, theme colours and content controls bound to the document's title and
author. A header built by hand looks similar but is not that design, and Word cannot change it as
one. The designs are Microsoft's: coscribe may not copy them into its own files.

WordEval names a gallery design in 45 of 546 atomic cases; on its published results Claude Code
(Opus 5) passes 36 of them and OpenCode with DeepSeek V4 Pro 13.

## Decision
- `InsertWordDesign` asks the Microsoft Word installed on the person's Windows computer to insert
  the named design, through the same PowerShell COM route conversion uses (`_office_com`), into
  a copy of the document that replaces the original only once Word saved it.
- Its listing gives a gallery's designs as that Word names them, so the agent matches the
  request to a name the local Word knows.
- Without Word (WPS has no Word building blocks) it inserts nothing and says so; the agent builds
  the part by hand and tells the person.

## Consequences
- Office edits a document here for the first time, not only converts or previews one; the copy
  keeps a failed or slow Word from touching the person's file.
- CI tests the route with a fake; the real check is WordEval's gallery cases graded in Word.
