# Fewer calls before an edit (shipped)

Why: row W2d of batch 48 in #1341. Before an edit of a presentation, recorded runs listed the
shapes of each slide in a call of its own and searched for tools whose names they already knew.

## Shipped
- `ListShapes` takes several slides as `slides` and returns them in one result. `slide` returns
  what it did.
- The first read of a Word, Excel or PowerPoint file also brings `Skill` and `CopyFile`: the
  recorded runs searched for these by name before they changed anything (`runtime_lg/first_read.py`).
- `ToolSearch` with several tool names in one query returns each of them in full. A tool's name
  among other words counts as the words it is made of; before, such a name matched nothing.
- The descriptions of `ListShapes` and `ReadSlideXml` are shorter.

## Not chosen
- `ReadSlideXml` with the first read: once it came unasked, runs called it several times as often
  and read more before the edit.
- `RunPython`, for the reason in `2026-12-23-edit-tools-with-first-read.md`.
- The preview tools: they are searched for after the edit, which row W3 works on.
