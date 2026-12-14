# coscribe-pptx

Compile SVG pages or positioned HTML sections into native PowerPoint shapes. Each
compiler accepts ordered pairs of page names and source strings, plus the output path.
Use the matching checker on the returned report. A caller can supply source text for
number checks.

```python
from pathlib import Path

from coscribe_pptx import check_deck, compile_pages

page = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">' \
       '<text x="80" y="100" font-size="36">Results</text></svg>'
report = compile_pages([("01.svg", page)], Path("results.pptx"))
check_deck(report)
```

For HTML sections use `compile_sections` and `check_sections`. The app supplies the
page folder, reads any source documents, checks its design system and owns editing,
the manifest and history. There is no app or transport dependency.

From `office-agent`, build with `uv build packages/coscribe-pptx`. The standalone
wheel job imports both compilers in a clean environment on Linux and Windows. The
existing integration tests live in `tests/test_deck_engine*.py` and
`tests/test_deck_sections.py`.

The package includes the [SVG converter](src/coscribe_pptx/_native_svg/NOTICE.md),
[formula compiler](src/coscribe_pptx/_native_formula/NOTICE.md),
[animation presets](src/coscribe_pptx/_native_animation_presets/NOTICE.md),
[OOXML schemas](src/coscribe_pptx/_ooxml_schemas/NOTICE.md) and
[icon data](src/coscribe_pptx/ICONS_NOTICE.md) with their notices.
