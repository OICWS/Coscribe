# Word text edits share one map of the paragraph, and the save check looks inside it (shipped)

Why: seven Word bugs of #1609 (78, 238, 270, 326, 351, 353, 359; 333 rechecked) had two causes.
Each operation searched a paragraph by joining its `w:t` texts, so words on both sides of a tab,
a break or a field looked like one word, and an edit placed by that search changed other text.
And the save check let a named paragraph change in any way, so the receipt was clean.

## Shipped
- `coscribe_docx.read_paragraph`: every character a reader sees in a paragraph, where it is stored,
  and the pictures, fields, marks and deleted text between them.
- `_native_docx_tracks/spans.py`: insert, delete, replace, Edit and MultiEdit, tracked and direct,
  change the text there. Runs are cut, not rebuilt. Asked-for line breaks and tabs become Word's
  own. An insertion inside another person's pending one parts it, so either can be settled alone.
- The check after the save compares the named paragraph's text with the request, and its pictures,
  fields, tabs, breaks, links and formatting with the original. For a tracked edit it also rejects
  the change on a copy and compares that with the original. A difference refuses the save.
- A comment is put on exactly the words it names. `join_tables` finds its table by the text of one
  cell. `check_edit` binds an exact anchor with its tabs and breaks, and reports text that passed
  one of them.
- Refused before writing: changing text across a field, a formula or a picture, the value of a
  field, and text in an inline content control. The text of a link or a form field that Word
  stores as a field stays editable.

## Not verified
- Opening the results in the real Word on Windows.

## Follow-ups
- A field that spans several paragraphs (a long quote, a bibliography) is only seen in the
  paragraph where it begins, so its text in the ones after that can still be edited. A table of
  contents is left out as before.
- `InsertWordDesign`'s `near_text` still joins `w:t` texts to find its paragraph.
