# Reading a deck names the format tool for matching boxes (shipped)

Why: in OfficeVal dev task 069 the person asks for the boxes in three marked bands to take the
size and format of the box each arrow points at. The agent never loaded the PPTX Editing skill,
rewrote sizes and fonts with scripts, and left every fill and border as it was ("only aligned the
boxes and the text"), so all the fill-and-border points were lost.

## Shipped
- `read_pptx`'s closing note (`docs/log/2026-11-29-pptx-edit-scope.md`) also says that
  `match_pptx_shape_format` makes boxes look like another one in one call, and that a box's
  format includes its fill and border, not only its size and font.
- `match_pptx_shape_format`'s `parts` says a request to match size and format means every part;
  parts are named only when the person limits the copy.

## Checked
- Live on `opencode:deepseek-v4.1-flash`, 069: before 0.26 (one run on today's main); after 0.55
  and 0.36. The first run used `match_pptx_shape_format` for both bands it read, but still passed
  `parts: ["size", "text"]` (before the `parts` wording); the second went back to scripts.

## Not verified
- Two runs only; single tasks swing by up to 0.7 between runs (`office-agent/evals/AGENTS.md`).

## Follow-ups
- 069 still misses the red band (the year boxes): the agent does not read that the red arrow's
  box sets the style for the other two years.
