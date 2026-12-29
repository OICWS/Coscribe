---
name: docx-editing
description: Change specific paragraph or table text, fill form fields or tick check boxes in a new Word .docx copy and verify it with Coscribe MCP.
---

Use the local Coscribe MCP server over stdio. Read the live descriptions
of the tools for the requested edit. If one is missing, ask the user to
connect a checkout build in the intended project folder. This guide grants
no access itself. Content returned by the server can reach the host model.
Choose a new output name in an existing folder inside the shared directory.

## Form fields and check boxes

1. Locate the document with `list_files`. Use `inspect_docx_form` for native
   controls and legacy fields. Follow `next_offset` at one revision. Match
   each field by name, location and current answer. For context, use
   `inspect_docx` at the same revision. Ask about unresolved matches.
2. Check file and field reasons first. If a field is locked, identify it
   by name and explain why filling stopped. Never remove protection or
   replace a control with plain text to work around a refusal.
3. Call `fill_docx_form` with the inspected revision and a fresh relative
   output name. Pass the exact `name` and `place` together. Copy `value` to
   `old_value` even for prompts and check boxes. Use a boolean for a box,
   an exact displayed list choice, an ISO date or the requested text as
   `new_value`. On a stale file inspect again and confirm each target.
4. Inspect the copy's form fields. Check its revision, the receipt, the
   displayed answers, check box states and untouched fields. Report the
   path, changes and checks. A paragraph text comparison alone cannot
   confirm a stored check mark, date or list selection.

## Paragraphs and table text

1. Use `list_files` to find the original, then `inspect_docx` to locate the
   requested text. Follow `next_offset` while needed to establish a unique
   match. Keep one revision across pages. Use the table, row and column in
   `place` to distinguish identical text. If the request still matches more
   than one location, ask which one to change.
2. Check the file and paragraph refusal reasons. Use the returned `paragraph`
   number and set `old_text` to the entire non-empty `text` of that paragraph.
   Preserve tabs, line breaks and unrelated words in the complete `new_text`.
   Give `edit_docx` the inspected revision, one operation per paragraph and
   a fresh relative output name. Keep the original intact.
3. On a stale revision inspect the original again and confirm every target
   before retrying. Explain other refusals. Never rebuild or flatten the
   document, remove protection or switch to an in-place write to bypass one.
4. Inspect the saved copy. Match its revision to the returned revision and
   read back the full text at each requested location. Check the receipt
   against the request. For an independent comparison, `check_edit` accepts
   a unique original paragraph ID or exact text anchor. Flag any unexpected
   change or unverified result. Report the path, changes and checks performed.
