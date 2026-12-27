# Excel Read decodes saved values with formulas and names omitted ranges

Why: reading one workbook opened it separately for its values and formulas,
and a large workbook built tables that would then be cut short.

## Shipped
- Each ordinary read opens the resolved file's current bytes once for formulas,
  saved values and layout. The parsed view is local to the request; there is no
  cross-request parse cache. Existing access checks and file locks still run.
- Formula cells' saved results are decoded alongside their formulas from the
  same XML element; their status remains unverified or missing. No
  recalculation, writer or file-lock change.
- Small tables retain their table and layout. Large reads list sheets and used
  ranges; Read with sheet and cell_range returns up to 1,000 requested cells,
  their number formats and the saved formula cache state. The result names
  its omitted scope; oversized requests need a smaller rectangle.
- This is the request-local part of B1. Reuse between separate reads has not
  been delivered: it would need a proved authorization lifetime.

## Not verified
- Integrated registered Read, the guarded-copy save/reopen control and native
  Windows Excel must be verified on the final reviewed tree. No real model
  call, W5 measurement or native workbook claim.
