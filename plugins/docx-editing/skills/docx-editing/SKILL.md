---
name: docx-editing
description: Change specific paragraph or table text in an existing Word .docx, preserve the original and verify the new copy with Coscribe MCP.
---

Use the local Coscribe MCP server over stdio. Read the live descriptions of
`inspect_docx` and `edit_docx`. If either is missing, ask the user to connect
a server that offers both in the intended project folder. This guide grants
no access itself. Content returned by the server can reach the host model.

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
