# A PDF's page labels renumbered, and its header copied onto an inserted page (shipped)

Why: OfficeVal dev task 017 adds a contents page after the cover of a 16-page PDF. Every page
draws "第 N 页" in its footer and a running header, so the pages after the new one need new
numbers and the new page needs the header and footer. A script cannot rewrite that text in
place: the numbers are single glyph codes of font subsets, and one subset has only some digits.

## Shipped
- `modify_pdf`'s `running_text` op (`tools/office/pdf/running_text.py`): finds a line every page
  draws in each page's content stream, rewrites `{n}` to the page's number in the page's own font
  codes (a digit a subset lacks comes from another subset of the same font), keeps the label
  centred, and copies the line onto a page that lacks it with its transformation, colour and font.
- A simple font without a ToUnicode map (a standard font such as Helvetica) is read through its
  encoding; a TJ array's spacing survives the new number; a rotated label moves along its own
  baseline; text placed after the label from its line start stays where it was; and every copy
  is made before any page is renumbered, so a copy reads its source as it was.
- The font, leading, horizontal scale and character spacing a `q` saves come back at its `Q`; a
  label's width change counts its horizontal scale and character spacing; and a relative line
  start inside a label moves only by what its earlier one has not moved it already.
- A label is looked for only in the top or bottom 15% of a page, so a body that names it ("see
  Page 9") is not taken for it; a label drawn in one op after other text keeps its line start,
  so that text stays put.
- After pages go in, out or move, `modify_pdf`'s report names the label the pages draw and the
  op that renumbers it.
- The tool's docstring says a contents page goes after the cover and lists the numbers the pages
  will have once it is in.

## Checked
- On the task's own file, inserting a blank page and running the op for the footer and the header
  earns the checker's footer-numbering, contents-page header and footer items (11 of 65 points).
- Live on `opencode:deepseek-v4.1-flash`, 017: before 0.35 (one run on today's main, whose own
  script attempt at renumbering failed); after 0.31, 0 and 0.23. In none of the three did the
  agent renumber: each time it kept the numbers the sample picture shows (2 to 16) and said a
  contents page is not counted, and once it put the contents page before the cover. The checker
  counts the contents page (3 to 17), so the score turns on that reading, not on the tool.

## Not verified
- A PDF made by Word or WPS on Windows; the tests build theirs with reportlab, and the live file
  came from Chrome.

## Follow-ups
- 017 loses 5 more points for a Japanese-glyph CJK font on the contents page: the Linux eval
  machine has no Simplified Chinese Hei font; on Windows `write_pdf` finds Microsoft YaHei.
- DeepSeek sometimes writes its DSML markup into a `use_tool` call's tool name
  (`run_python_script">\n<｜DSML｜ parameter ...`); each such call fails (five in one 017 run).
