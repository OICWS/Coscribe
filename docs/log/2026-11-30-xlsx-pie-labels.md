# Excel: a pie's labels name the slice and give its percent (shipped)

Why: on OfficeVal dev task 086 (a pie of pie "like the picture") the chart's labels read 0.55,
0.34, 0.11: `labels` showed only each slice's value, which on a pie is a share written as a
decimal, with no name on the slice.

## Shipped
- `modify_xlsx`'s chart op with `labels` on a pie, pie of pie or bar of pie shows each slice's
  category and percent; other charts still show the value (`engine_objects.py`).
- The Excel skill says a picture of a chart is the kind of chart to make, its names and numbers
  come from the workbook, nothing unasked is added to the sheet, and a labelled pie needs no
  legend.

## Not verified
- Live, 086 went from 0.40 to 0.45 on DeepSeek V4.1 Flash, within one run's noise. The request
  itself names categories (人员薪酬, 物料, 其他; 交通, 住宿, 餐饮) that are the picture's, not
  the workbook's (一级/二级/三级产品; 优等品/合格品/残次品). The agent charts the names the
  person typed, and the checker wants the workbook's. Neither the labels nor the skill line
  changed that, so most of the task's points stay out of reach.

## Follow-ups
- None.
