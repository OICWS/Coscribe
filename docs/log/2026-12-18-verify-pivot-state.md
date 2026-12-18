# Verify Excel PivotTable filters and shared caches (shipped)

A workbook can show the same totals after an edit while a report loses a filter
or stops sharing its cache. A one-time update could also change future opens.

## Shipped

- The Excel comparison resolves hidden items to typed cache members and groups
  reports by the cache definition part they share. A consistently renumbered
  workbook passes. A change to membership stops replacement.
- Saving a PivotTable workbook preserves its on-open calculation policy.
  The verifier checks both refresh and full calculation on open.
- The Excel skill explains what to check after a one-time PivotTable refresh.
  The script still supplies the refreshed cache records and visible totals.

## Not verified

Interactive desktop Excel refresh and a live model session.
