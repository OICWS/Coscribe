# Excel charts over numbers written as text plot them (shipped)

Why: OfficeVal 097 asks for sixteen charts over a survey export whose counts are text ("82").
The agent drew all sixteen, every one empty, because Excel plots a text value as 0: 6 of 62.

## Shipped
- `modify_xlsx`'s `chart` turns a value cell under the chart that holds a plain number or a
  percent as text into that number, keeping a percent's look. Labels and any other text stay.

## Not verified
- 097 is not rerun yet: this full run was kept small to save the month's quota.
