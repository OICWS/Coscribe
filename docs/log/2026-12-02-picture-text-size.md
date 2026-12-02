# The build names text set much smaller than the picture a page redraws (shipped)

Why: redrawing a picture as an editable slide, the model set labels at about two thirds of the
size measure_picture gave for them, so that they fit beside an icon in a box drawn a little
small. In OfficeVal 056, every step's label was set at 16 to 19 px where the picture's measure
about 30, and the checks on label size failed.

## Shipped

- build_pptx_from_pages compares each page's text with the picture the page redraws when that
  picture is in `sources` (one picture per page, in order). A text set below 0.7 of the
  picture's measured size at the same place gets a page warning that names it, its size and the
  picture's. A measured line much taller than the page's usual (a label measured with its icon)
  is left out.
- The tool's docstring and step 7 of the pptx-pages skill's picture section say to pass the
  picture in `sources`.
- `picture_measure.py` hands its measurement to the build without changing what it lists.
- On the last Flash pages of the dev picture tasks: it warns on 9 labels in 056 and on nothing
  in 046, 051, 052, 055 or 057.

## Not verified

- A picture with a different shape from its page whose frame the page stretches onto the whole
  canvas: the comparison places the picture fitted and centred, as measure_picture does.
