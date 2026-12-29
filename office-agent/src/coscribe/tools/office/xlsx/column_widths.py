"""How wide a cell's shown text is, measured the way Excel draws it."""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from typing import Any, Literal

from coscribe_xlsx.number_text import (
    LITERAL,
    Section,
    number_sections,
    parse_section,
    pick_section,
    split_sections,
)

from .cell_text import displayed_text

# Excel's and LibreOffice's width of a column nobody sized, in characters of the default font.
DEFAULT_WIDTH = 8.43
# The cell's own margins and a bold header eat about two characters of the width.
PADDING = 2.0
# One long note must not push the rest of the sheet off the page; past this the text is cut,
# which a reader can still widen, rather than every other column being scrolled away.
MAX_WIDTH = 50.0


def text_width(text: str) -> float:
    """Width in characters of the default font; a CJK or full-width character takes two."""
    widest = 0
    for line in text.split("\n"):
        widest = max(widest, sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line))
    return float(widest)


# The longest a date part can print, so a column fits every month and weekday.
_DATE_PARTS = (
    (re.compile(r'"([^"]*)"'), r"\1"),
    (re.compile(r"\[[^\]]*\]|\\"), ""),
    (re.compile(r"m{4,}", re.IGNORECASE), "September"),
    (re.compile(r"d{4,}", re.IGNORECASE), "Wednesday"),
    (re.compile(r"am/pm", re.IGNORECASE), "AM"),
)
_DATE_CODES = re.compile(r"[ymdhs]", re.IGNORECASE)


def _date_like(section: str) -> str:
    for pattern, longest in _DATE_PARTS:
        section = pattern.sub(longest, section)
    return section


def _date_text(value: dt.date | dt.time, number_format: str) -> str:
    section = split_sections(number_format)[0]
    if _DATE_CODES.search(section.replace("General", "")):
        return _date_like(section)
    if isinstance(value, dt.datetime):
        return "yyyy-mm-dd hh:mm:ss"
    return "yyyy-mm-dd" if isinstance(value, dt.date) else "hh:mm:ss"


_Scale = Literal["number", "fraction", "points", "neutral_zero"]


def chart_number_scale(value: float, number_format: str) -> _Scale:
    """Chart ticks multiply only a fractional percent, never a printed percent sign."""
    if "%" not in number_format:
        return "number"
    sections = number_sections(number_format)
    chosen, _ = pick_section(value, sections)
    if chosen is None:
        return "number"
    if value == 0 and len(sections) == 3 and "%" not in sections[chosen]:
        # A dash or plain 0 has no scale. Keep its display verbatim. If positive
        # and negative sections disagree, only actual nonzero data may decide.
        other = {_section_scale(s, parse_section(s)) for s in sections[:2]}
        return other.pop() if len(other) == 1 else "neutral_zero"
    return _section_scale(sections[chosen], parse_section(sections[chosen]))


def _section_scale(section: str, pattern: Section) -> _Scale:
    if "%" not in section:
        return "number"
    if pattern.layout_percent or pattern.exponent or pattern.general or pattern.unmeasured:
        raise ValueError("Choose an unambiguous percentage format for chart data cells.")
    scaled = pattern.codes.count("%")
    literal = "".join(pattern.prefix + pattern.suffix)
    literal += "".join(code[1:] for code in pattern.codes if code.startswith(LITERAL))
    body = "".join(code for code in pattern.codes if not code.startswith(LITERAL)).replace("%", "")
    if scaled > 1 or body.endswith(",") or (scaled and "%" in literal):
        raise ValueError("Choose an unambiguous percentage format for chart data cells.")
    if scaled:
        return "fraction"
    if "%" in literal:
        if literal.strip(" %()+-"):
            raise ValueError("Choose an unambiguous percentage unit for chart data cells.")
        return "points"
    return "number"


def measured_text(value: Any, number_format: str = "General") -> str:
    """The text to size a column by: as shown, or the longest a date in this format can be."""
    fmt = number_format or "General"
    if isinstance(value, dt.date | dt.time):
        return _date_text(value, fmt)
    shown = displayed_text(value, fmt)
    if isinstance(value, int | float) and not isinstance(value, bool):
        sections = number_sections(fmt)
        chosen, _ = pick_section(value, sections)
        if chosen is not None and parse_section(sections[chosen]).unmeasured:
            return max(shown, _date_like(sections[chosen]), key=text_width)
    return shown


def needed_width(value: Any, number_format: str = "General") -> float:
    """The column width that shows the value whole; 0 for an empty cell."""
    width = text_width(measured_text(value, number_format))
    return width + PADDING if width else 0.0


# Excel sets one step of indent as wide as three spaces, which in an East Asian default font
# are as wide as three digits.
_INDENT = 3.0
_BOLD = 1.07


def cell_width(cell: Any, value: Any) -> float:
    """`needed_width` of `value` in the font and indent of `cell`; a smaller font asks no less."""
    width = needed_width(value, cell.number_format)
    if not width or not cell.has_style:
        return width
    font = cell.font
    # The first cell format is the default one. The default style can't be looked up by its
    # name: a Chinese or German Excel writes it as "常规" or "Standard".
    book = cell.parent.parent
    normal = book._fonts[book._cell_styles[0].fontId].sz or 11
    scale = max((font.sz or normal) / normal, 1.0) * (_BOLD if font.b else 1.0)
    indent = _INDENT * (cell.alignment.indent or 0)
    if cell.alignment.horizontal == "center":
        # Excel moves centred text by the whole indent, so the other side needs as much.
        indent *= 2
    return (width - PADDING) * scale + PADDING + indent
