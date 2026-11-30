# A straight line in a built deck is PowerPoint's line shape (shipped)

Why: the emitter wrote an SVG `<line>` without an arrowhead, and a `<path>` of one straight
segment, as a freeform of one segment (`a:custGeom`). PowerPoint draws it but selects it with
edit points instead of two ends, and a reader that looks for lines (`prst="line"`) finds none.
OfficeVal's picture-redraw checks count only line presets and connectors, so in 057 and 051 the
drawn rules and dividers did not count as lines.

## Shipped
- `tools/office/pptx/engine/lines.py`: an unfilled, untexted, unrotated shape whose geometry is
  one move and one straight line becomes the line preset, its box spanning the two ends and
  flips keeping which end is which. The compiler and the section path apply it to each shape
  they emit, not to shapes copied from a template.

## Checked
- `tests/test_deck_lines.py`: a rising and a flat line keep their ends; a one-segment path
  becomes a line, a bent or filled one stays a freeform. `tests/test_svg_to_section.py` reads
  a rising line's ends from its box and flips.
- Earlier Flash outputs regraded with only their lines changed: 057 12 → 22 and 13 → 34 of 60,
  051 28 → 31 of 82; 072 −27 → −30 (that run drew straight lines where the picture has wave
  arcs, which the grader now counts against it); 046, 052, 053, 055, 056 unchanged.
- Live, DeepSeek Flash, one run each: 057 0.57 (0.18 before), 051 0.46 (0.10 before).
