# Share Excel comparison between the app and preservation scoring (shipped)

The app and scorer now use the same workbook field model and classification,
including PivotTable state, column widths, formula results and chart caches.

## Shipped

- The standalone coscribe-xlsx package reads workbook fields and reports changes
  and verification gaps together. Reading two files cannot prove recalculation.
- The app still binds parsed operations, checks feature loss and calculation,
  and decides whether to publish a staged workbook. The scorer still owns its
  benchmark probes for local names and worksheet extensions.

## Not verified

Desktop Excel and live model use.

## Follow-ups

The local MCP adapter follows the remaining engine extraction under #1275.
