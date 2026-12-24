"""Find and replace text anywhere on a slide (placeholders, text boxes, group members, table
cells), keeping how it looks.

A paragraph's text is split into runs, each with its own font, size and colour, and a phrase can
cross runs ("399" bold, " 元" plain). The match is found in the text of the runs between two line
breaks (or fields, such as a slide number), never across one, so text never moves to another
line. Only the words that differ change, and they look like the ones they replace
(`coscribe_pptx.text_edit`).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from coscribe_pptx.text_edit import replace_range
from coscribe_pptx.text_edit import segments as _segments

from ._pptx_shapes import walk

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


def replace_text(
    prs: Any,
    slide: int,
    find: str,
    replace: str,
    remove: bool = False,
    *,
    record: Callable[[int, int, tuple[int, int] | None], None] | None = None,
    drops_links: Callable[[int, int, tuple[int, int] | None], None] | None = None,
) -> list[dict[str, object]]:
    """Replace every `find` on slide `slide` (0: every slide); where it was, by slide and shape.
    An empty `replace` deletes only with `remove`: a forgotten argument must not wipe a phrase
    from the whole deck."""
    if not find:
        raise ValueError("find must not be empty.")
    if not replace and not remove:
        raise ValueError("replace is empty: give the new text, or remove=true to delete it.")
    if replace and remove:
        raise ValueError("remove=true deletes the phrase; leave replace empty with it.")
    if "\n" in replace or "\v" in replace:
        raise ValueError(
            "replace is one line of text; for several lines or paragraphs give the placeholder's "
            "whole new text with content= instead."
        )
    numbers = range(1, len(prs.slides) + 1) if slide == 0 else [slide]
    found: list[dict[str, object]] = []
    for number in numbers:
        for path, shape in walk(prs.slides[number - 1].shapes):
            if shape.element.tag == f"{_P}grpSp":  # its members are walked on their own
                continue
            count = 0
            for paragraph in shape.element.iter(f"{_A}p"):
                where = f"{shape.name!r} on slide {number}"
                hits = _replace_in_paragraph(paragraph, find, replace, where)
                if hits and record:
                    cell = next(paragraph.iterancestors(f"{_A}tc"), None)
                    address = None
                    if cell is not None:
                        row = cell.getparent()
                        rows = row.getparent().findall(f"{_A}tr")
                        address = rows.index(row), row.findall(f"{_A}tc").index(cell)
                    record(number, shape.shape_id, address)
                    if remove and drops_links:
                        drops_links(number, shape.shape_id, address)
                count += hits
            if count:
                found.append({"slide": number, "shape": path, "name": shape.name, "count": count})
    if not found:
        where = "any slide" if slide == 0 else f"slide {slide}"
        raise ValueError(
            f"{find!r} is not on {where}. Read shows the text as it is (spaces, "
            f"full-width characters, a number's separators, a line break inside the phrase)."
        )
    return found


def _replace_in_paragraph(paragraph: Any, find: str, replace: str, where: str) -> int:
    starts: list[int] = []
    at = 0
    for text in _segments(paragraph):
        found = text.find(find)
        while found != -1:
            starts.append(at + found)
            found = text.find(find, found + len(find))
        at += len(text)
    # From the end, so that a replacement does not move the matches before it.
    for start in reversed(starts):
        replace_range(paragraph, start, start + len(find), replace, where)
    return len(starts)
