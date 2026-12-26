"""Namespace constants and four small functions `tracks.py` and `spans.py` need,
extracted from `docx_mcp/document/base.py` (see NOTICE.md) rather than
vendoring the whole 519-line `BaseMixin`. `_find_para` and `_next_markup_id`
are methods in the original but never read `self`, so they are plain
functions here."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import count

from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
# Word reads an ID as a signed 32-bit number.
_LAST_ID = 2**31
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _preserve(t_el: etree._Element, text: str) -> None:
    """Set text on a <w:t> or <w:delText> element with xml:space=preserve."""
    t_el.text = text
    t_el.set(XML_SPACE, "preserve")


def _find_para(root: etree._Element, para_id: str) -> etree._Element | None:
    for p in root.iter(f"{W}p"):
        if p.get(f"{W14}paraId") == para_id:
            return p
    return None


def unused_ids(*roots: etree._Element) -> Iterator[int]:
    """IDs no markup in these parts has. Every kind of change counts: two with one ID are
    accepted or rejected together."""
    values = (el.get(f"{W}id", "") for root in roots for el in root.iter())
    used = {int(value) for value in values if value.isdigit()}
    following = max(used, default=0) + 1
    # Above all others while there is room for a whole document's changes.
    start = following if following < _LAST_ID // 2 else 1
    return (n for n in count(start) if n not in used)


def _next_markup_id(doc: etree._Element) -> int:
    return next(unused_ids(doc))
