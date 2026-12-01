# A picture to redraw as slides goes to the pages route, not a python-pptx script (shipped)

Why: the new-deck instructions named write_pptx, fill_pptx_template and run_node_script as tools
not to use for a new deck, but not a python-pptx script, and did not say a picture to redraw is
a new deck. In about one Flash run in seven on the picture-to-slide dev tasks (16 of 110) the
model drew the slide with a python-pptx script, never measured the picture and left no source
pages to revise; none of the engine's fixes (native lines, dash presets, icons) reach such a deck.

## Shipped
- `tools/office/pptx/engine/instructions.py`: a picture (a flowchart, a diagram, a slide
  screenshot) to redraw as an editable slide is built from pages like a new deck, and a
  python-pptx script is listed beside the tools not to use for one; the sections variant lists it
  too.
- The PPTX Pages skill's description names redrawing a picture.
- `tests/tool_schemas/_system_prompt.txt` updated (about 50 tokens more).

## Checked
- Live, DeepSeek Flash, all four runs took the pages route and measured the picture: 051 0.52
  and 0.39 (0.41 on main the same day, a mean of 0.23 before), 053 0.30, 052 0.13 (a run that
  recoloured the model well but drew it far from the picture; 0.46 on main). Within run-to-run
  noise on the totals; the route is what changed.
