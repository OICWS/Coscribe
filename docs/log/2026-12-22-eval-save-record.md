# The edit score no longer counts who saved a file (shipped)

Eval scorer for #1510, batch 44 item N3. No product code.

- Since #1853 and #1864 the shared comparison reports every document property and setting. That is
  right for a user's check, but an ordinary openpyxl save then counted as damage on all ten real
  workbooks of the development split: it finds no properties where it looks for them and writes its
  own author and creation date.
- The scorer now leaves out the creation date, who saved the file last, an author added to a file
  without one, and the setting that refreshes a requested table of contents. Replacing an existing author
  still counts.
- The rule was set before looking at any answer of the 30-task comparison.

Checked: `tests/test_evals_verdict.py`. Untouched copies of all 30 real files score no change, and
so do plain library saves of 28 of them. The other two are workbooks in which openpyxl really drops
a data bar's or a validation's extension.
