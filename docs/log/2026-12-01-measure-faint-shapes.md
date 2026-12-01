# measure_picture finds pale shapes whose edge fades into the background (shipped)

Why: `measure_picture` parts areas where neighbouring pixels differ by more than a step. A pale
tint on white whose anti-aliased edge fades in by smaller steps (055's five light blue-grey
circles, #E3EEF3 on white) joined the background area, so the circles were never listed and the
model guessed their colour.

## Shipped
- `tools/office/pptx/picture_measure.py`: inside the background area, the even pixels more than
  10 (largest channel) from the background colour are split off and measured like any other
  area; one covering a quarter of the picture or more is shading of the background and dropped.

## Checked
- `tests/tools/office/pptx/test_picture_measure.py`: a pale circle drawn large, shrunk and
  blurred is listed with its centre, radii and colour; it failed before the change.
- Listings for the other dev pictures: 046, 052, 056 and 057 unchanged; 051 and 053 gain a pale
  ellipse or a few faint lines (a light grey legend rule); 055 gains its five circles,
  `#E3EEF4`.
- Live, DeepSeek Flash, 055: 0.61 and 0.37 (0.44 on main the same day; 0.54 and 0.40 before).
  The first run drew the circles in the measured colour and size and scored on them; the totals
  are within run-to-run noise. One 051 run scored 0.11 because the model drew the slide with a
  script and never called `measure_picture`, so it says nothing about this change.
