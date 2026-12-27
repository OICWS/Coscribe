# Tell the next turn when Undo restores a slide previously reported deleted (shipped)

Why: the assistant was told a slide was deleted. Undo restored the slide on disk, but the
next turn got no notice: the snapshot it already knew was ahead of the history cursor.

## Shipped
- Compare with the last reported snapshot even if Undo moved back before it. Undoing an edit
  the assistant was never told about still stays quiet when there is no net change.
- A real Slides route test deletes, restores and re-deletes a slide. A turn gets the current
  change once, and reading the notice never changes the PowerPoint file.

## Not verified
- No live model or native desktop was used. This change uses snapshots still retained in history.

## Follow-ups
- None.
