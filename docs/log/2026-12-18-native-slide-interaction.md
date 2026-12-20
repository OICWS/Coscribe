# Edit imported PowerPoint text in place (shipped)

Imported presentations put text in a separate form, away from the selected shape.

## Shipped

- Both editors use the same insertion bar, canvas, thumbnail strip, floating object tools
  and properties entry. Undo and Redo sit beside the title. Narrow panels place the two
  toolbar groups on separate rows. Imported slides accept pictures. Inserting text boxes,
  tables, shapes or slides and opening properties are visibly disabled on those files.
- Double-click or press Enter to type at the selected box. Escape or clicking
  away saves a change. A single run can wrap across lines while typing. Mixed runs and
  explicit line breaks get an explanation in the bar.
- The imported preview resolves missing title bounds from the slide layout. The in-place
  field uses the shape’s font size, alignment and insets, including values inherited from
  the layout and master. Edits still target the slide’s own shape ID and package revision.
- When the rendered PDF lines match the run, the native editor uses their widths on entry.
  The draft keeps the original string and flows freely as soon as the text changes.
- Playwright checks the title baseline and actual word break at 25% zoom, compares untouched files byte for byte,
  reopens a title change and checks recovery after a rejected save.

## Not verified

- The Windows PowerPoint rendering and the overseer's light and dark comparisons.

## Follow-ups

- None.
