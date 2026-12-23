# Distinguish literal examples from formulas in Excel layout summaries

A workbook can contain text such as `=SUM(B1:B5)` without that cell being a
formula. The layout summary used by Read and by the post-write report inferred
formula type from the first character, so a column of instructions was reported
as calculated, and mixed columns gave the wrong formula count and first address.
Check the stored formula type when describing textual formulas. The cell table,
workbook contents, and formula calculation are unchanged.
