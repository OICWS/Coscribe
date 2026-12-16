# coscribe-dashboard

Turn an HTML dashboard and its companion data into one offline page. The engine runs
on Python 3.11.5 or later with only the standard library.

## Check and export

From `office-agent`, try the [sample](tests/sample/sales.html) without installing the app.

```sh
uv run --no-project --with ./packages/coscribe-dashboard coscribe-dashboard check packages/coscribe-dashboard/tests/sample/sales.html
uv run --no-project --with ./packages/coscribe-dashboard coscribe-dashboard build packages/coscribe-dashboard/tests/sample/sales.html -o report.html
```

Both commands print JSON. Exit 0 means the checks passed, 1 means the report contains
errors, and 2 means invalid command syntax. The report gives row counts by dataset and the
figure IDs. A successful build adds `path`. Without `-o`, `build sales.html` creates
`sales.offline.html` beside the source. Choose a new output name each time. Existing files
are never replaced.

## Source files

- Put `<meta name="coscribe" content="dashboard">` within the first 8192 bytes of the UTF-8
  page. Use inline scripts and styles. Embed images and media as data URLs. The checker
  rejects linked stylesheets, CSS imports, script URLs and object sources, including data
  URLs in those positions. Request d3 with
  `<script data-coscribe-lib="d3"></script>`. The export embeds the library and a policy
  that blocks network resources. The checker does not execute your scripts.
- In [sales.dashboard/datasets.json](tests/sample/sales.dashboard/datasets.json), give
  every dataset a `source` and an ISO date or timestamp in `updated`. Each figure needs
  a nonempty `from` list of existing dataset IDs. Mark elements with `data-figure` or
  `data-source` to show where their data came from.
- Each `data/<id>.json` holds an array of objects or an object with `columns` and equal-width
  `rows`. Use distinct column names. Object keys must match the declared columns, or the
  first row when no columns are declared. A table's column order must match its declaration.
  The page, manifest and declared data files together may use up to 8 MiB.

## Python

`check_dashboard(page)` and `build_dashboard(page, output)` take `Path` objects and return
the same reports as the commands. A build embeds the data it checked.

For a live preview, `is_dashboard(body)` recognizes the marker and `dashboard_folder(page)`
locates the data. `read_dashboard_data(page)` accepts an unfinished page with missing files
and raises `DashboardDataError` on malformed data. `render_dashboard(page, body)` puts
the datasets and figures or the read error in `window.coscribe` before the page's scripts.

Run `uv build packages/coscribe-dashboard` to build the wheel from `office-agent`.
The wheel includes [d3 and its licence](src/coscribe_dashboard/_vendor/d3.LICENSE).
The standalone install workflow tests the commands and opens the export in Chrome offline.
