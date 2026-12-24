# Copy each formula once from a Markdown table (shipped)

Why: A rendered math cell showed x², but Copy table placed x2x^2x2 in its TSV field. Copying that same cell as a selection already gave its original TeX.

## Shipped
- Reuse the selection-copy math conversion on a detached table only when it contains formulas. Preserve TSV cell boundaries, other cell text, and the original rendered message.

## Not verified
- A native Windows clipboard or pasting into native Excel. Browser tests capture writes in an isolated page.

## Follow-ups
- None.
