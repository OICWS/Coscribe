# Edit Excel files with compatibility markup and Word forms with colors (shipped)

Excel can save a workbook path or chart style in a choice that the base
schema cannot read. Word can set a control's color or appearance without
changing how it stores an answer. Both cases used to block a new copy.

## Shipped

- `coscribe-xlsx` validates the fallback in place, omits a choice without a
  fallback and removes extension containers emptied by that processing on
  private trees. It checks the original extension structure and compares
  the full workbook and chart XML when verifying the saved copy.
- `coscribe-docx` permits `w15:color` and `w15:appearance` on otherwise
  supported controls and checks that both properties survive a fill.

## Reproduce with Excel files

Save the original files together, keeping the filenames below. From
`office-agent`, run `python packages/coscribe-xlsx/tests/check_excel_files.py DIRECTORY`
with the workspace or installed engine. It checks the input hashes, changes
one value per temporary copy and compares every package part. The files stay
outside the repository because Excel embeds local paths.

- [NST-EST2023-POP.xlsx](https://www2.census.gov/programs-surveys/popest/tables/2020-2023/state/totals/NST-EST2023-POP.xlsx) from the US Census Bureau exercises a path choice with no fallback.
- [ValidationWithSheetReference.xlsx](https://github.com/ClosedXML/ClosedXML/blob/057f5976c788d97e8eac86d1a528bd5411d9386e/ClosedXML.Tests/Resource/TryToLoad/ValidationWithSheetReference.xlsx) from ClosedXML has two sheets and no cell formulas. The copy keeps the validation rule on the other sheet.
- [chartTitle_withTitle.xlsx](https://github.com/apache/poi/blob/03550aa15dccae910fde11a45585cf3112892c58/test-data/spreadsheet/chartTitle_withTitle.xlsx) from Apache POI exercises the workbook extension and the chart style fallback. Only B1 and the corresponding cached chart point change.

## Not verified

Office — Opening and saving the copies in Microsoft Excel and Word on Windows.
The Open XML SDK passed the inputs and copies.

## Follow-ups

Excel often stores formulas filled down a column as shared formulas.
The copy writer still refuses these by cell address.
