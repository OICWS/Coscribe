# Give large titles room in the spreadsheet preview (shipped)

A 26 pt title was clipped inside a default 20 px row, including a merged title in #1609.

## Shipped

- Infer a minimum line height once per row before grid offsets. Explicit heights and hidden rows override the inferred values.
- The five-row workbook test checks rendering, selection and the original bytes. A grid test covers hidden rows and scrolling below a frozen title.

## Not verified

Windows font rendering. Column widths and deliberate clipping in explicitly short rows remain unchanged.
