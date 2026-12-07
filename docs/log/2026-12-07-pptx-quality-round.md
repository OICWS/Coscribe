# PPT quality round: the scope note survives compaction, phones round videos, edit-scope checks (shipped)

Why: PowerPoint is the weakest office area on OfficeVal's dev tasks. Open items were: dev task 045's
phone frames, 069's red band, 073's edits beyond the ask, and the `ReadPresentation` scope note
being lost after compaction. Our own tasks also had no check that an edit leaves the rest of the
file alone, so a scope fix could only be measured by paying for a new model run.

## Shipped
- **Standing notes** (`ToolMetadata.standing_note`). A tool declares a note its result carries.
  The automatic compaction puts every such note from the summarized part back after the summary,
  and clearing old tool results keeps it on the last placeholder that carried it.
  `ReadPresentation`'s and `ReadDocument`'s scope notes are declared (PPTX_DESIGN §40).
- **Marked-up pictures**: the read note and the PPTX Editing skill say that a coloured frame holds
  the targets, the arrow of the same colour points at the model, and every shape in the frame is a
  target even when it already has the model's size. The skill alone says that a size limit
  changes only the shapes that break it.
- **`AddVideo(frame="phone")`** draws a near-black rounded body with an even bezel, side keys
  and an earpiece round the video, and returns the body's box.
- **`unchanged` checks** for our own tasks (`evals/pptx_checks.py`, `evals/docx_checks.py`). Every
  shape (pptx) or paragraph (docx) of the input that `unchanged.may_change` does not name must
  come back with the same place or style, words and format, so `--check-only` re-scores scope on
  saved runs. They are set on pptx task 11 and docx tasks 03, 07 and 11. A live run of pptx 11
  passes it (12 shapes checked).

## Checked
OfficeVal's 15 PowerPoint dev tasks ran on `opencode:deepseek-v4.1-flash` (OpenCode Go allowance,
no per-token bill), first on main (`34982c4`), then this branch on the tasks it can reach.

| Task | main | branch |
|---|---|---|
| 044 | 0.83, 0.35 | 0.53, 0.52, 0.83 |
| 045 | 0.63 | 0.87 (every phone-frame check passes) |
| 060 | 0.82 | 0.82 |
| 069 | 0.11 | 0.55 (red band matched) |
| 070 | 0.62 | 0.81 |
| 073 | 0 | 0 |

The baseline over all 15 tasks has a mean of 0.52. The picture-to-slide tasks scored 046 0.66,
049 0.67, 051 0.40, 052 0.68, 053 0.37, 055 0.70, 056 0.66 and 057 0.62; 072 scored 0.02. By
the verifiers' rules, the points those tasks lose are mostly exact colours, font sizes (several
want whole points; the compiler writes tenths), dashed frames and curves, fine geometry, and
icons drawn at the wrong size or place.

## Not verified
- Each number is one run, and 044 shows how far single runs swing (0.35 to 0.83 on the same code).
- The phone frame in real PowerPoint; it was rendered in LibreOffice only.
- Compaction re-adding the note in a real long conversation: unit-tested only.

## Follow-ups
- 073: the agent reads "图宽不超过8cm" as the whole figure and scales the slide; the verifier
  narrows only the oversized shapes. The request allows both readings, so this is left alone.
- Picture-to-slide: whole-point font sizes from the compiler (a change to the shared
  px-to-pt rounding) and dashed frames that MeasurePicture misses (053's legend frame).
- 072 (make an image deck's text editable) scored 0.02 and was not looked at.
