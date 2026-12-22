# Keep escaped pipes in Markdown table cells

A two-column price table whose plan was written as `A\|B` put `B` in the price column and
`200` in a third, unlabeled column. PDF and Word share the row parser. Only an escaped
pipe inside a table row now loses its escape and stays in the cell; other separators and
inline formatting are unchanged.

Author check: the actual WritePdf candidate read back with Poppler as `A|B   200`, and
the Word export reopened with two cells in every row. The ordinary Base/100 row stayed
unchanged. No native Windows or Office visual check.
