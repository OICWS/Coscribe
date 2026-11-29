# A chart takes chosen columns of a table or a table laid out across, and the OfficeVal dev pass after this week's fixes (shipped)

Why: a full pass over the 34 OfficeVal dev tasks found dev task 089 down from 1.0 to 0.19 in two
runs. The charts go on Sheet2 and need columns that are not side by side (B and C, D, H, K and
L, each against the periods in A); the chart op only took one contiguous range, so the agent
copied and rescaled the data into a helper range and charted the copy, and the checks want the
source columns.

## Shipped
- `modify_xlsx`'s `chart` op takes `"columns"`: series columns of `source` by letter, against
  its first column as categories, on any sheet. Columns outside the source or on its category
  column are refused.
- The Excel skill: a chart on another sheet, or of columns that are not side by side, charts
  their cells with `columns`, never a copy.
- The `chart` op also takes `"by_rows"` (row 1 the categories, each row under it a series) and
  `"x_step"`/`"y_step"` (the gap between gridlines). Dev task 096 asks for a chart that fills in
  as the person types into a table laid out across; the agent fed it through a hidden copy with
  `NA()` formulas and edited the chart XML for the steps, and the grader fails a workbook with
  more than three error cells. The skill now says to chart the input cells themselves (an empty
  cell is a gap) and never to show error values. 096: 0 to 0.92 in one run, using both options.
- 089 with this: 1.0, 1.0 and 1.0 (about $0.02 a run, from $0.06).
- Full OfficeVal dev pass on `deepseek-flash` (main with the video tool and the silent-stop note):
  mean 0.42 over the 33 tasks with an earlier score, from 0.21 ($2.4 for 34 tasks). Up most:
  059, 092, 097 and 098 (0.7 or more each), and 012, 034, 046, 049. Down: 089 (fixed here) and
  060, which moves text it should leave alone.

## Not verified
- The chart in the real Excel on Windows; checked by the grader and in the chart XML.
