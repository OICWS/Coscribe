# A dashed line in a built deck is one of PowerPoint's dash styles (shipped)

Why: the emitter wrote every SVG `stroke-dasharray` as a custom dash (`a:custDash`). PowerPoint
draws it, but its Dash type menu shows a custom pattern, and a reader that looks for the dash
type (`a:prstDash`) sees a solid line. OfficeVal's picture-redraw checks read only the dash type,
so in 053 every dashed box and arrow counted as solid in both live runs.

## Shipped
- `tools/office/pptx/engine/dashes.py`: a custom dash within about a factor of e of a preset
  (dash and space in line widths, ST_PresetLineDashVal) becomes that preset; one far from all of
  them keeps its own lengths. The compiler and the section path apply it to each shape they
  emit, not to shapes copied from a template.
- A section's `border: … dashed` is drawn as 4 and 3 line widths, PowerPoint's "dash".

## Checked
- `tests/test_deck_dashes.py`: the nearest preset for each family, none for a far pattern, and a
  dashed box and arrow on a page built as "dash".
- Earlier Flash outputs regraded with only their dashes changed: 053 45 → 58 and 39 → 47 of 86,
  055 37 → 43 and 36 → 42 of 90, 052 56 → 62 of 119, 056 54 → 57 of 92; 046, 057, 072 and 073
  unchanged.
- Live, DeepSeek Flash: 055 0.54 (0.41 and 0.40 before), 052 0.58 (0.47 before), 053 0.40 and
  0.21 (0.52 and 0.45 before). In 053 the dashed boxes now read as dashed, but those two runs
  filled the boxes and left out the legend's lines, which this change doesn't touch.
