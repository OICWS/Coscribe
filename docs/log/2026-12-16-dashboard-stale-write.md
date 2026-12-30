# A dashboard save from a stale read no longer replaces newer bytes (shipped)

Why: Write, Edit and MultiEdit check a dashboard page's or dataset's revision when they start,
but another program does not take coscribe's reservation. A save by it after that check and before
the replacement was overwritten by the stale write (#1381, part 3).

## Shipped
- `tools/document_files.py` `publish_text` takes `expected`, the SHA-256 the writer read, and
  refuses just before the replacement if the file holds other bytes. `tools/files.py` passes the
  revision it checked for pages, `.design.json` and everything under `.dashboard`.
- `tests/test_dashboard_stale_write.py`: a page, a dataset and the dataset index, by Write and
  Edit, replaced before the save and while it is published; the newer bytes stay each time.

## Not verified
- A replacement in the moment between the last look and the rename itself; only the OS could
  close that.
