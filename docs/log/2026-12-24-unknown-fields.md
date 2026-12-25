# A field that a tool does not read is refused by name (shipped)

Why: Bug 390 in #1898, row V10 of batch 47. `WriteCells` dropped a block field it did not know. With
`start` in place of `at` and `overwrite` on, the values replaced A1 and the receipt was clean.

## Shipped
- Nested objects: a `WriteCells` block, a chart's `font` in `EditSpreadsheet`, the operations of
  `EditDocumentReview`, `EditDocumentStructure` and `EditPdf`, an edit of `EditTableCells` and
  `MultiEdit`, and the rows of `SaveDesignSystem` refuse an unknown field before anything is
  written. The message names the field and lists the ones there are. An operation takes only its
  own fields, so `text` on `resolve` is refused too. The other tools did this already.
- Top level: LangChain drops an argument that a built-in tool does not take. A tool that writes,
  runs or sends something now refuses the call before the person is asked.
- The corrections of #1950 (`code` for `script`, `overwrite` in a block) run first, as before.
- `tests/test_unknown_fields.py` puts a stray field in every nested object of every edit in
  `tests/openxml/`, so a new operation is covered with its sample.

## Not changed
A read still drops an argument it does not take: nothing is written. A connector's tool checks
its own arguments.

## Not verified
How often a real model sends an unknown argument to a tool that used to run anyway: each now costs
one more step.
