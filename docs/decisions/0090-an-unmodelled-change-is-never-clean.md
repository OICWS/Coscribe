# 0090. A change the comparison does not model is never clean

Status: accepted (batch 43 in #1341). Builds on 0011 and 0084.

## Context

The Excel, Word and PDF comparisons listed the fields they knew. A lost picture, header, sheet lock or partly bold
cell was outside the list, so the receipt called the edit clean. A longer list has the same fault
for whatever is still missing from it.

## Decision

A format's comparison covers the whole file. What has no typed field is compared by its content,
under the name the file gives it, and is reported as collateral. An exception needs a reason in
the code: another way to write the same thing, a value derived again on each save, or a program's
own bookkeeping. `office-agent/tests/fixtures/edit_check_gaps.json` lists what is still not
reported, and `edit_check_gaps` in `quality/budgets.json` keeps the list from growing.

A writer that finds such a change after its own save does one of three things:

- It refuses when a typed field changed (0084).
- It saves to a copy and names the loss when content or an unknown setting is gone (0011).
- It saves in place and names the setting under `not_kept` when only a printer, program or
  note-display setting is gone, or a leftover part of a Word file that nothing links to, or
  the encryption of a PDF. The answer to the user must name it.

When Word itself writes the file (a gallery design), its own settings and shared parts are allowed
consequences. The first two only make a writer stricter. The third was a silent loss before.

## Consequences

An edit with openpyxl of a workbook with pictures it cannot hold or partly bold text now goes to a
copy. Writing only the changed parts (batch 43, B1) is the way back to saving those in place.
A new Office feature needs no code to be reported, only to be saved.
