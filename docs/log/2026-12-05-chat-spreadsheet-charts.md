# Excel charts in the chat (partly shipped)

A workbook analysis can show trends, comparisons and shares next to the answer. See
[#1235](https://github.com/OICWS/Coscribe/issues/1235).

## Shipped

- The agent selects worksheet ranges. Coscribe reads the stored workbook values and draws a
  native bar, line, stacked bar or pie chart (up to four series; one for a pie), leaving the
  file untouched. A line takes up to 120 points; a bar up to 24 categories and a pie up to 8,
  and with `top` the largest categories stay and the rest are added up as one.
- The card sits where the agent called it, with legend toggles, values on hover, a table view
  with the source ranges, a link to the workbook (its absolute path when it is outside the
  workspace), copy or download as an image, and buttons that ask the agent to add the chart to
  the workbook, a presentation or a Word document, which then goes through the usual approvals.
- A formula cell without a stored value tells the agent to recalculate the workbook first.

## Not verified

- The Windows desktop shell and a wider set of model providers.

## Follow-ups

- Telling the person when the workbook changed after the chart was drawn, and a refresh.
