"""The codes and amounts a request gives, and whether a file's text has them, so that the closing
check can name one that is missing (request_check.py)."""

from __future__ import annotations

import re

_A_FILE = re.compile(r"[\w./\\-]+\.[A-Za-z]{2,5}\b")
# A code (TRAIN-042) or an amount. A small whole number is more often a count of things to do.
_VALUE = re.compile(
    r"(?<![A-Za-z0-9_.])(?:(?<!-)[A-Za-z]+(?:[-_/][A-Za-z0-9]+)*[-_/]\d[A-Za-z0-9_-]*"
    r"|(?:(?<![\w)])[-\u2212])?(?:\d[\d,]*\.\d+|\d{1,3}(?:,\d{3})+|\d{3,}))(?![A-Za-z0-9_])"
)
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def exact_values(request: str) -> list[str]:
    """The codes and amounts that a request gives."""
    return list(dict.fromkeys(_VALUE.findall(_A_FILE.sub(" ", request))))


def holds_value(held: str, value: str) -> bool:
    """Whether the text has this code or amount itself, not a longer one it is a part of. 1,140 may
    be written 1140 or 1140.00, but not -1140."""
    value, held = (
        _THOUSANDS.sub("", text.casefold().replace("\u2212", "-")) for text in (value, held)
    )
    number = value.lstrip("-")[0].isdigit()
    ends = (r"(?<![\d.])(?<!\s-)(?<!\(-)(?<!^-)", r"(?!\d|\.\d*[1-9])")
    if not number:
        ends = (r"(?<![a-z0-9_])", r"(?![a-z0-9_])")
    zeros = "0*" if number and "." in value else ""
    return re.search(ends[0] + re.escape(value) + zeros + ends[1], held) is not None
