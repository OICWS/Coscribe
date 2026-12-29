# Verified Excel input copies (shipped)

## Shipped

The app and standalone `coscribe-xlsx` wheel share cell patches, dependency
tracking, IronCalc, chart cache updates and staged formula checks. Registered
spreadsheet tools retain their existing behavior, including guarded rebuilds.

The new copy API edits up to 100 existing input cells in an `.xlsx`. It binds
the original SHA-256, worksheet, address and typed value. Numbers, literal
text, booleans and blanks are supported. The caller gets a separate copy
and a receipt listing requested changes and verified cache updates. An
ambiguous, stale, protected or unsupported input stops the batch.

A second check evaluates the supported numeric formulas from their inputs
without using saved results. It checks every chart point against the saved
cells, compares the worksheet and chart XML and requires the other parts to
keep their bytes. The host still owns grants and exclusive publication.

## Verification

The app and isolated wheel produced 35 byte-identical copy pairs with equal
receipts and 21 matching refusals. Microsoft Open XML SDK reported no
errors across the 19 originals and 70 copies. Tests injected changes to
inputs, neighbours, formulas, caches, styles, worksheet settings and charts.
They also checked results too small for Excel to retain and numbers that
Python and LibreOffice Calc read differently despite passing the SDK.
Four more input and output pairs passed the SDK with an inherited workbook
content type, Excel's extended input validation, both features or neither.
The copy API refuses unverified worksheet extensions, including sparklines
and extended conditional formatting.

The 298 calculation tests passed both on main at `42e0d6a3` and after the
move, with matching `xl/` contents across 351 workbook pairs. This includes
the fixes for conditional totals, array IF formulas and table references.
On 48 additional workbooks with charts the copy API named the unsupported
formula in 43 cases. The other five had the expected totals and chart values.

## Not verified

Office — Opening and saving the copies in Microsoft Excel on Windows.

## Follow-ups

Expose inspection and verified input copies over local MCP and document
the workflow in the Excel editing plugin.
