# Report every Excel change the comparison does not model (shipped)

Why: the Excel comparison called 12 of 12 unrequested changes clean (#1341, batch 43 A2).

## Shipped
- `coscribe_xlsx/remainder.py` compares every setting, object and part without a typed field by its
  content (decision 0090). The mutation test's unreported Excel changes go from 286 to 58 of 503,
  and what is left is bookkeeping, defaults and derived values.
- WriteCells and ModifyWorkbook save to a copy when openpyxl drops content, and name lost printer
  and program settings under `not_kept` when they save in place. Both losses were silent.
- Author, title and dates survive an edit when the file keeps them outside `docProps/core.xml`.
- Each pivot cache keeps its own rows. openpyxl linked every cache after the first to the first
  one's rows, which the new comparison caught in our own fixture.

## Checked
- 10 dev workbooks: 8 save in place as before, one goes to a copy as before, one is refused as
  before. 5 own workbooks: no new refusal or copy.
- 33 public Apache POI workbooks: no new kind of refusal. More of them go to a copy, for pictures,
  partly formatted text, data connections and footers that openpyxl drops.
- A write takes 2 to 3 ms longer on small files (about 8%), and 7% longer on 192,000 cells.

## Follow-ups
- openpyxl drops the text of a header or footer that has no section code, such as
  `&A&RPage &P`. The edit goes to a copy until B1 writes only the changed parts.
