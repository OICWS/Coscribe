# Word read without picture bytes, and a chart's names from the table (shipped)

Why: a fresh OfficeVal baseline on `deepseek-flash` (011, 022, 034, 044, 045, 059, 070, 086)
scored 011 at 0 and 086 at 0.57.
- 011: `read_docx` inlined each picture as base64, 70k of the 71k characters, so the note that a
  table follows another directly came at the very end of a read the agent skimmed. It set rows
  not to break and shrank the picture instead of joining the table.
- 086: the request names its slices after its example picture ("人员薪酬-物料-其他"), the table
  holds 一级/二级/三级产品 and the parts of 一级产品. The agent charted the request's names.

## Shipped
- `read_docx`'s text view shows a picture as `![picture (image/png)]()`; 011's read is 6.8k
  characters with the join note in reach.
- Excel skill: a chart's names never come from names the request uses that the cells don't
  hold, and a pie of pie explains the slice whose parts the table lists.

## Checked
- Flash, two runs each: 011 from 0 to 1.0 and 0 (both runs joined the table with `join_tables`;
  the second then restyled the joined rows by script and lost 5 points of shading and spans);
  086 from 0.57 to 0.90 and 0.71.

## Not verified
- The held-out tasks, which stay unrun until the final pass.

## Follow-ups
- A pie of pie's combined slice reads "Other"; the `chart` op cannot name it after the slice it
  explains (086 loses 3 points). Noted in `docs/plan.md`.
- 022 names the files the other way round from what its checker expects, and 044 and 045 are
  PowerPoint work, so this batch left them.
