# Videos on a slide, played one after another from one click (shipped)

Why: OfficeVal dev task 045 puts three videos on a new slide that appear and play in turn after
one click. There was no video tool, so the agent wrote python-pptx scripts: the videos started
together or each needed its own click, and some runs re-encoded the files.

## Shipped
- `add_pptx_video` (`tools/office/pptx/video.py`): embeds the file's own bytes with a poster
  frame, and with `start` gives it an entrance that shows it and runs PowerPoint's Play command
  for the video's length (read from the mp4 movie header), so an after-previous video waits for
  the one before to finish. `rounded` gives it round corners to sit in a drawn frame.
- The PPTX Editing skill has a Videos section; a search recall case finds the tool.

## Not verified
- With the agent (`deepseek-flash`, two runs of 045): both used the tool and scored 0.43 and 0.40
  (before: 0.26 and 0.40). One run chained the videos from one click; the other gave each its own
  click, which the request ("点击后依次出现") also allows.
- 045's byte check expects files 36 bytes longer than the dataset's videos, so no run can pass it,
  nor the left-to-right order check that seems to tell the files apart the same way.
- Playback in real PowerPoint on Windows; the deck was opened in LibreOffice only.

## Follow-ups
- 045's phone frames (dark rounded bodies with buttons, the video filling the screen) are still
  not drawn; that is most of the points left.
