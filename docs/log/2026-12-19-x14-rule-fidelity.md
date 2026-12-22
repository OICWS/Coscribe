# Detect changes to modern Excel data bars (shipped)

The XLSX loader discards conditional formatting extensions. A negative bar could change from red to green without appearing in a comparison.

## Shipped

- The shared XLSX comparison reads x14 rules from the worksheet and checks the ID, range and rule type before comparing the extension at the original rule position.
- A read-only comparison reports uncertain links as unverified. A strict snapshot refuses them.
- The local check_edit regression separates the requested Sales!B2 change from the extra rule change on Sales!A1:A2.

## Not verified

- Native Excel rendering, workbook writes and the appearance of colors inherited from a theme.

## Follow-ups

- None.
