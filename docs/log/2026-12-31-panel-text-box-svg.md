# Add text to an existing SVG slide

Adding a text box in the Slides panel used to save the page as HTML.
That could split a group of shapes the next time someone opened the
presentation in PowerPoint (#2083).

## Shipped

- A single new paragraph can now stay in the SVG as a wrapping text box.
  The editor checks the original objects, then compares the new native
  shape with the one built from the requested paragraph. Only the new
  shape is in scope for insertion.
- Typing can arrive before the panel reads the box back. The saved frame
  stays fixed when the words and their proofing language change. A later
  font size change and partial formatting work in either order.
- Moving an object leaves its measured width and height alone. Rounding
  those values made the next insertion look like an unrelated resize.
  The [before](screenshots/2083-text-box-before.png) and
  [after](screenshots/2083-text-box-after.png) views show the same
  move and insertion. The saved source changes from HTML to SVG.
- On two model-generated quarterly reports, both starting sizes on all
  16 pages kept the original groups. Each of 96 saves changed only the
  target slide XML in the PPTX. Undo and redo restored the exact bytes.

## Not verified

- Windows file sharing and the desktop shell.
- Office opening, editing and resaving the files in desktop PowerPoint.

## Follow-ups

The existing fallback still applies when a page cannot pass the build or
the proposed change cannot be verified. Chart edits remain in #2083.
