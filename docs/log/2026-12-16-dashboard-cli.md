# Dashboard checks and offline export (shipped)

A person can check and share a dashboard without running the app or sending the input folder.

## Shipped

- [coscribe-dashboard](../../office-agent/packages/coscribe-dashboard/README.md) checks
  figure and page references, dataset sources and dates, column names, row shapes and the
  combined 8 MiB limit. Both commands return JSON and a nonzero exit code on failure.
- `build` writes the validated data, source popup and requested d3 into a new HTML file.
  The app still previews incomplete work.
- In an offline browser the installed command's sample export drew both rows and the total,
  showed the source and requested only the HTML file. The standalone workflow repeats the test.

## Not verified

- Arbitrary page scripts. The checker reads HTML and metadata without running the page.

## Follow-ups

- The MCP tools and Dashboard plugin remain in #1261 D3.
