# Name the combined slice of an Excel pie of pie (shipped)

Excel's default "Other" can obscure which category the second pie explains.

## Shipped

The `chart` op accepts a non-empty `combined_label` on `pie_of_pie`. For
example, `"combined_label": "Travel"` names the wedge that combines hotel and
meal costs. Omitting it keeps the native Excel default. The label belongs to
the extra point after the source categories. The source cells, the two pies'
split and the other labels stay as supplied.

## Not verified

The regression checks the chart XML and reopens the workbook with openpyxl.
Desktop Excel rendering was not checked.

## Follow-ups

A later workbook save can fail when openpyxl reads the projected chart's
connector lines. This also reproduces with the default label.
