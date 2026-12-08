# The top-level docs catch up with the work merged on 12-05 to 12-07 (shipped)

Why: the recurring docs check, against the work merged since #1234.

## Shipped
- `office-agent/README.md`: Office files are read with `Read` and searched with `Grep` (#1276,
  #1279; `ReadDocument`, `ReadSpreadsheet`, `ReadPresentation` and `ReadPdf` were still named in
  three places, including ReviewWork's reviewer tools); the cards a reply can show
  (`ShowInteractiveVisual`, `ShowSpreadsheetChart`, #1258); `Agent`'s `required_write_tool`
  (#1269); deleting a chat can move the files it made to the Recycle Bin (#1248).
- `office-agent/evals/README.md`: the deck `editability` check names `Read`.

## Not verified
- Nothing to run: documentation only. `docs/plan.md` was not checked here, as #1282 is changing it.
