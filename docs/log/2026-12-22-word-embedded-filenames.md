# Keep supplementary characters in embedded Word attachment names

A Word attachment named `预算📊.txt` was embedded with its file bytes intact, but
the icon label and the package's first Unicode path both read back as ending
in `.tx`. The two records stored Python character counts instead of UTF-16
code-unit counts. Emit the latter for the package's three Unicode strings and
the icon's text records, keeping one glyph advance per supplementary character.

Checked through `EmbedDocumentFile` with ASCII, Chinese, emoji and supplementary
Han characters. The saved package supplies the original file bytes, all three
names and the full icon label. The surrounding paragraphs are unchanged. This
does not exercise double-clicking the attachment in Windows Word.
