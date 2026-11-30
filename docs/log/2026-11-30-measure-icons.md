# measure_picture lists a picture's icons with the box to draw them in (shipped)

Why: measure_picture listed an icon as a line of text, one large mark with a font size. The
model then drew the icon at about a third of the picture's size: in OfficeVal 055 each of the
five icons (laptop, magnifier, server, cloud, monitor) came out 1 to 1.4 cm wide where the
checker wants 2 to 3.2 cm, and every icon check failed in every run.

## Shipped
- `picture_measure.py`: a single connected mark at least 1.8 times as tall as the picture's usual
  line of text (the median of lines of three marks or more), about as wide as tall and not the
  outline of a listed box or ellipse, is listed under Icons with its box and main colour. A
  column of such marks one above the other is a title set one letter per line, and stays text.
- The tool's docstring names the Icons listing; the pptx-pages skill's step 5 says an icon fills
  that box.

## Checked
- `tests/tools/office/pptx/test_picture_measure.py`: a star among words is listed under Icons with
  its box; a column of large letters is not.
- On the dev pictures: 055 lists its five icons and 056 its eleven, and nothing else. 046, 051,
  052, 053 and 057 list three to ten marks each, mostly real icons, plus a few stray ones.
- Live, DeepSeek Flash, without the dash change of #1157:
  - 055 scored 0.49 and 0.43, against 0.41 and 0.40 before.
  - 055's icons came out 1.3 to 2.4 cm wide instead of 0.9 to 1.4 cm, and 3 and 4 of its ten
    icon checks passed instead of 0 or 1.
  - 056 scored 0.55, against 0.59 in one run before.
