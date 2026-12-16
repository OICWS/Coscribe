# coscribe-dashboard

Read an HTML dashboard and its companion folder with Python 3.11.5 or later.
The engine uses only the standard library. It does not start a server or write to the source.

```python
from pathlib import Path
from coscribe_dashboard import is_dashboard, render_dashboard

page = Path("sales.html")
body = page.read_bytes()
if is_dashboard(body):
    Path("sales.offline.html").write_bytes(render_dashboard(page, body))
```

Put `<meta name="coscribe" content="dashboard">` within the first 8192 bytes of the page.
`dashboard_folder(page)` gives the sibling folder, here `sales.dashboard/`.
Its `datasets.json` maps dataset IDs under `datasets` and figure IDs under `figures`.
For each dataset, `data/<id>.json` contains an array of objects or an object with
`columns` and equal-width `rows`. The data limit is 8 MiB.

`read_dashboard_data(page)` returns the figures and datasets with rows as objects.
An unfinished page can lack the folder or some rows. Malformed data raises
`DashboardDataError`. For the live preview, `render_dashboard(page, body)` instead puts
the error in `window.coscribe.error`. It sets `window.coscribe` before the page's scripts,
inlines [d3](src/coscribe_dashboard/_vendor/d3.LICENSE) where the page asks for
`<script data-coscribe-lib="d3"></script>`, and adds source details for elements
marked with `data-figure` or `data-source`.

From `office-agent`, run `uv build packages/coscribe-dashboard` to build the wheel.
The standalone install workflow runs the package tests against that wheel.
