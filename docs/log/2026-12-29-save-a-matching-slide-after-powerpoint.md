# Edit a matching slide after PowerPoint saves the file

Saving an eight-slide Q3 report in PowerPoint rewrote all eight slide parts,
even when no words changed. A title or an effect on slide 2 could prevent
an edit on slide 1 (#2083).

## Shipped

- Check ownership [per slide](../decisions/0105-choose-the-editor-for-each-slide.md).
  Reproduce the recorded build and its pictures before applying a supported
  page edit to the current file. Check the actual XML and package members
  before publishing the file and its SVG together.
- Keep the PowerPoint file as an exact undo point, separate from the last
  generated version. Keep both through history eviction. A new external save
  ends the prior run of edits.
- Refuse stale or ambiguous saves. A failed projection cannot trigger a
  rebuild over a different presentation.

## Not verified

- Windows desktop PowerPoint with the complete resaved package. Linux tests
  replayed the slide and relationship XML returned by PowerPoint 16.

## Follow-ups

- #2083 covers the panel controls, the current drawing on a changed page
  and transferring edits back to the SVG after compilation proves a match.
