---
name: dashboard
description: Create or check a data dashboard with sources for each figure and export one offline HTML file using Coscribe MCP.
---

Stay inside the shared folder. Start there with `list_files` to find HTML pages and
their matching `.dashboard` folders. Never list the parent directory. Use the host's
file tools inside the shared folder to read or write HTML, CSV and JSON sources.
If a source is missing, ask the user to share it in that folder.

Use Coscribe MCP for validation and export.
Read the live descriptions of `check_dashboard` and `build_dashboard` for arguments and
results. Checking works over HTTP too. For export, connect a local stdio server to the
intended project folder. The plugin itself grants no file access.

## Prepare the source

Start with the question the reader needs to answer. Confirm the units, date range and
origin of each dataset. Include only rows the recipient may see. The offline file contains
all embedded rows, even those hidden by filters.

Keep the page and its matching folder together inside the shared project.

```text
sales.html
sales.dashboard/
  datasets.json
  data/orders.json
```

1. Put the rows in `data/orders.json`, for example
   `[{"city":"Paris","amount":12},{"city":"北京","amount":30}]`. Use the same keys
   on every row. Give each dataset a plain ID matching its filename.
2. In `datasets.json`, record the actual source and ISO update date. Link each figure
   to the datasets behind it. Replace the sample values with the user's evidence.

```json
{
  "datasets": {
    "orders": {"source": "orders.csv", "updated": "2026-12-12", "columns": ["city", "amount"]}
  },
  "figures": {
    "total": {"label": "Total sales", "from": ["orders"], "formula": "sum(amount)", "value": 42}
  }
}
```

3. Put `<meta name="coscribe" content="dashboard">` early in the page's `<head>`.
   Use inline styles and scripts. Read `window.coscribe.datasets.orders.rows` in the
   page and mark the chart with `data-source="orders"`. Mark the total with
   `data-figure="total"`. Recompute the displayed total when filters change.
   For d3, use `<script data-coscribe-lib="d3"></script>` instead of a CDN.

## Check and deliver

Run `check_dashboard` on the source page after changing the page or the data. Correct
reported errors and compare the row counts and totals with the source. Stop here for
a check-only request.

For delivery, run `build_dashboard` on the source with a fresh HTML filename. Confirm
success before sharing the returned file. Keep the page and data folder for future
edits. The checker does not run JavaScript, so when a browser is available open the
export offline and test a filter and a figure's source.
