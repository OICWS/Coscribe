# Fill in a Word form in one call (shipped)

Why: no tool could tick a box or fill a field of a Word form, and a read did not show them.

## Shipped
- `EditDocumentStructure` has a `fill` operation: check boxes, text, list and date controls, the
  older form fields, table cells, and an empty line below a paragraph, any number in one call.
  Each answer is stored as Word stores it: the box's own ticked sign, no prompt left behind, the
  list's or date's value beside its words. No new tool.
- Reading a Word file showed a form's check boxes as empty cells and did not tell a prompt from an
  answer. It now shows every place with its address (`☐[f12]`, `[f3 prompt: ...]`, `[t2.r3.c4]`)
  and says how to fill it. Empty cells get one only in a table that is at least a quarter empty.
- Refused by name, with nothing saved: a locked control or a switched-off field, what the
  document's protection does not allow, a control that shows a value kept in the file's own data,
  a choice a list does not offer, and an answer over an older one that is not repeated as `old`.

## Not verified
- The filled forms opened in Word itself. LibreOffice shows five real templates right.

## Follow-ups
- Fields in headers, footers and notes: a read counts them, `fill` does not reach them.
- Controls that show a value kept in the file's own data.
