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

It needs only `pypdfium2`.
