# Excel pie of pie charts (shipped)

Why: in OfficeVal dev task 086 the person asked for a 复合饼图: a pie of costs whose "other"
slice is broken down in a second pie beside it. `modify_xlsx` had no such chart, so the agent
drew two separate pies. Every check on the chart then failed, because Excel's own pie of pie is
a single chart that holds both plots.

## Shipped
- `modify_xlsx`'s chart op takes the kinds `pie_of_pie` and `bar_of_pie`, written as Excel's
  `ofPieChart`. `split` says how many of the source's last rows make the second plot (3 by
  default). Lines join the two plots, and the chart has no axes, as with a pie.
- The Excel skill says how to lay out the source: first the main slices, leaving out the one
  being explained, then its parts, each as its share of the whole.

## Not verified
- Excel's rendering: LibreOffice 24.2, used here, draws an `ofPieChart` as a plain pie.
- A live run of 086.
