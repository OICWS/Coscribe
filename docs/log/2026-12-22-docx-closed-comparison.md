# Report every Word change the comparison does not model (shipped)

Why: the Word comparison called 4 of 7 unrequested changes clean (#1341, batch 43 A3).

## Shipped
- `coscribe_docx/remainder.py` compares every setting, property and part without a field of its own
  by content (decision 0090). The mutation test's unreported Word changes go from 495 to 65 of 827.
  What is left is editing-session IDs, proofing state, counts and dates that each save writes.
- A bookmark whose start and end no longer both exist is reported by name, also when the two were in
  different sections.
- A part that loses the mark which lets Word open it, or changes its content type, is reported.
- A leftover part that nothing links to does not stop an edit. The receipt names it in `not_kept`.

## Checked
- The same five edits (tracked and plain replacement, deletion, comment, accepting changes) on 39
  Word files with text, 8 from the dev tasks and the rest from Apache POI and our own tasks: no new
  refusal.
- Opening and saving all readable files with python-docx reports nothing new.
- One edit takes up to 1 ms longer on small files and 13 ms (8%) longer on 3,000 paragraphs.

## Not verified
- Inserting a gallery design needs Word on Windows. Its own settings and shared parts are listed as
  allowed consequences, which only a stand-in for Word has tested.

## Follow-ups
- Editing text is refused with "failed schema validation" in Word 2007 files, which do not declare
  the paragraph ID namespace as ignorable. 21 of the 39 sample files are affected,
  on `main` too.
