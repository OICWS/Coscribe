# Keep a slide transition when editing and rebuilding (shipped)

SetTransition used to change the finished file and leave every generated
page read-only (#2083).

## Shipped

- Write the effect and its duration on an SVG page. Removing a transition
  clears both fields. Repeating a request leaves the existing files alone.
  The page and PowerPoint use the same whole milliseconds to select the speed.
- The panel shows the saved Fade, Push or Magic transition. Changing the
  effect keeps its duration. Removing it leaves the drawing and named
  groups in place, and undo restores the original package.
- Compare the page build with the checked native edit. Bind the exact saved
  package and undo state, including original workbooks and picture inputs.
- Recheck linked pictures with the full compiler when the local reader
  cannot verify a neighbouring section. Refuse a picture replaced during
  the edit.
- Refuse a fallback that would discard a transition, animation or link. Edits
  on imported presentations still use the native path.

## Not verified

- Office on Windows for playback, including Morph.
