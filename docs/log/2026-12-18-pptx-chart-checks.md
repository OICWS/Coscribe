# Check saved PowerPoint chart data and XML (shipped)

A rendered slide can show stale chart values. Two workbooks can also contain identical values while only one belongs to the intended chart.

## Shipped

- CheckDocument and MCP check_deck use the saved-deck checker in coscribe-pptx. It follows slide and chart relationships, validates linked chart parts with the bundled dml-chart.xsd and compares indexed cache points with the stored worksheet cells. PreviewSlides reports rendering separately.
- The optional expected_charts argument binds independently supplied values to a slide, shape, chart part, workbook part and series range. Without it, the chart report marks the target as unsupplied. The check never follows external links or writes either file.
- Replayed the [six binding and value controls and the axis title control](https://github.com/OICWS/Coscribe/issues/1533#issuecomment-7837074988). LibreOffice rendered both slides even when chart XML failed validation.

## Not verified

- PowerPoint on Windows. The checker reads stored cells without recalculation. External workbooks, unsupported references and unreadable parts can leave data unchecked.
