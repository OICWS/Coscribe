# coscribe-pdf

Coscribe's PDF engine. The Coscribe app reads PDFs with it, and so does the standalone
[`coscribe-mcp`](../coscribe-mcp/) server, so the two return the same pages.

```python
from pathlib import Path
from coscribe_pdf import read_pages

for page in read_pages(Path("report.pdf"), start_page=1, end_page=3):
    print(page.number, page.cjk_radicals, page.text[:80])
```

- Text comes from PDFium, about 100 times faster than pure-Python parsers on long files.
- Page numbers are physical, counting from 1, so a quote can be checked against its page.
- `cjk_radicals` marks a page whose text layer maps ordinary Chinese characters to Kangxi
  radicals (⽬ for 目). The page looks right, but copied or searched text does not match.
  `readable` maps such a character back.
- `PDFIUM_LOCK` serializes every PDFium call in the process, because PDFium is not thread-safe.

## Compare two versions

`compare(before_bytes, after_bytes, Scope(pages=frozenset({2, 3})))` selects the
content streams and resources of pages 2 and 3. Page positions and outline entries
are one-based. Select links and annotations with `annotations`, fully qualified form
names with `fields`, and bookmarks in depth-first order with `outlines`. Geometry,
page labels and lost widgets are checked separately. The result lists requested
and allowed changes, collateral changes, unverified objects and unchanged targets.
A permutation of intact pages is collateral. When only some displaced pages
match and others changed, the receipt marks page order unverified. If several
pages have changed paint (including resource-only edits), the comparison looks for distinct, unchanged
body text at the same positions, excluding the top and bottom tenth of each
page. Missing, rotated, repeated or changed body text leaves order unverified.
Catalog XMP and each page’s tab order are separate from page paint.
Everything else is compared too. A `document` entry names a key of the whole file, such as
`document /OpenAction`, `document /Names/EmbeddedFiles` or `document /Encrypt`, and
`other settings of page 2` covers the keys of a page that have no entry of their own.
Two spellings of one number, such as 595 and 595.0, are equal.
An XFA form is unverified. Comparison inspects PDF objects with pypdf and does
not check rendered pixels or certify signature validity.
