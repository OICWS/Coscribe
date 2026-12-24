"""A number as the text its number format shows, the one reading that the sheet preview, chat charts
and column widths share."""

from __future__ import annotations

import operator
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Context, Decimal
from functools import lru_cache
from math import inf, nextafter

# Excel shows a General number in at most this many characters, its sign aside: it rounds the
# decimals, and writes a longer whole number as a power of ten.
_GENERAL_MAX_CHARS = 11
_DIGIT_CODES = "0#?"
# Marks text that stands between digit codes (`000-00-0000`) in a section's codes.
LITERAL = "\x00"
# Fractions, dates, times and text placeholders are not rendered here: such a number shows as
# General, and is measured by the longer of that and its format.
_UNMEASURED_CODES = frozenset("/@yYmMdDhHsS")
_CONDITION = re.compile(r"\[(<=|>=|<>|<|>|=)\s*(-?\d*\.?\d+(?:e[+-]?\d+)?)\]", re.IGNORECASE)
_QUOTED = re.compile(r'"[^"]*"|\\.')
_TESTS = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "=": operator.eq,
    "<>": operator.ne,
}
_Condition = tuple[str, float]
# Room for the largest number and the longest format, so that no digit is lost on the way.
_EXCEL = Context(prec=700, rounding=ROUND_HALF_UP)


def split_sections(number_format: str) -> list[str]:
    sections: list[str] = []
    current: list[str] = []
    quoted = escaped = False
    for char in number_format:
        if escaped:
            escaped = False
        elif char == "\\" and not quoted:
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif char == ";" and not quoted:
            sections.append("".join(current))
            current = []
            continue
        current.append(char)
    sections.append("".join(current))
    return sections


@dataclass
class Section:
    codes: list[str] = field(default_factory=list)
    prefix: list[str] = field(default_factory=list)
    suffix: list[str] = field(default_factory=list)
    condition: _Condition | None = None
    layout_percent: bool = False
    exponent: bool = False
    general: bool = False
    unmeasured: bool = False
    pending: list[str] = field(default_factory=list)

    def literal(self, text: str) -> None:
        (self.pending if self.codes else self.prefix).append(text)

    def code(self, char: str) -> None:
        self.codes.extend(LITERAL + text for text in self.pending)
        self.pending.clear()
        self.codes.append(char)


def _closing(section: str, start: int, mark: str) -> int:
    end = section.find(mark, start)
    return len(section) if end < 0 else end


@lru_cache(maxsize=512)
def parse_section(section: str) -> Section:
    """The digit codes (`#,##0.00%`) and the text printed before and after them (`$`, `元`)."""
    parsed = Section()
    i = 0
    while i < len(section):
        char, following = section[i], section[i + 1 : i + 2]
        if char == '"':
            end = _closing(section, i + 1, '"')
            parsed.literal(section[i + 1 : end])
            i = end + 1
            continue
        if char == "[":
            end = _closing(section, i, "]")
            if condition := _CONDITION.match(section, i):
                parsed.condition = condition[1], float(condition[2])
            if section[i + 1 : i + 2] == "$":
                parsed.literal(section[i + 2 : end].split("-")[0])
            i = end + 1
            continue
        if section[i : i + 7].lower() == "general":
            parsed.general = True
            parsed.code("G")
            i += 7
            continue
        if char in "Ee" and following in "+-" and following and parsed.codes:
            parsed.exponent = True
            break
        if char in "\\_*":
            # `\x` prints x, `_x` leaves a gap as wide as x, `*x` only fills spare room.
            if following == "%" and char in "_*":
                parsed.layout_percent = True
            parsed.literal(following if char == "\\" else " " if char == "_" else "")
            i += 2
            continue
        if char in _DIGIT_CODES + ".,%":
            parsed.code(char)
        else:
            parsed.unmeasured = parsed.unmeasured or char in _UNMEASURED_CODES
            parsed.literal(char)
        i += 1
    parsed.suffix.extend(parsed.pending)
    return parsed


def exact(value: float) -> Decimal:
    """The number as Excel rounds it, by its first 15 digits: 1.005 is a half, not just below."""
    return Decimal(value) if isinstance(value, int) else Decimal(f"{value:.15g}")


def _rounded(number: Decimal, decimals: int) -> str:
    """A half is rounded away from zero, as Excel does and Python's own formatting does not."""
    return f"{number.quantize(Decimal(1).scaleb(-decimals), context=_EXCEL):f}"


def _scientific(number: Decimal, decimals: int, optional: bool = False) -> str:
    power = number.adjusted() if number else 0
    digits = _rounded(number.scaleb(-power), decimals)
    if digits.startswith("10"):
        power += 1
        digits = _rounded(number.scaleb(-power), decimals)
    if optional and "." in digits:
        digits = digits.rstrip("0").rstrip(".")
    return f"{digits}E{'-' if power < 0 else '+'}{abs(power):02d}"


def general_text(value: float) -> str:
    """A number in the General format, whose length does not depend on the column's width here."""
    number = abs(exact(value))
    sign = "-" if value < 0 else ""
    power = number.adjusted() if number else 0
    # A small number keeps its zeros only when all its digits fit behind them.
    if -5 < power < _GENERAL_MAX_CHARS or (power < 0 and number == round(number, 9)):
        text = _rounded(number, min(9, max(0, 9 - power)))
        text = text.rstrip("0").rstrip(".") if "." in text else text
        if len(text) <= _GENERAL_MAX_CHARS:
            return sign + text
    return sign + _scientific(number, 5, optional=True)


def _conditions(sections: list[Section]) -> list[_Condition | None]:
    """Which numbers each section is for, the first that fits: its own condition or Excel's
    default. None fits every number."""
    if len(sections) == 1:
        return [sections[0].condition]
    three = len(sections) > 2
    first = sections[0].condition or (">" if three else ">=", 0.0)
    second = sections[1].condition or (("<", 0.0) if three else None)
    return [first, second, None] if three else [first, second]


def _fits(value: float, conditions: list[_Condition | None]) -> int | None:
    return next(
        (i for i, c in enumerate(conditions) if c is None or _TESTS[c[0]](value, c[1])), None
    )


def number_sections(number_format: str) -> list[str]:
    """The sections a number can take, without the one for text."""
    sections = split_sections(number_format)
    if 1 < len(sections) < 4 and "@" in _QUOTED.sub("", sections[-1]):
        sections.pop()
    return sections[:3]


def pick_section(value: float, sections: list[str]) -> tuple[int | None, bool]:
    """The section for a number, and whether it shows the minus sign: one that only negative
    numbers reach carries its own sign, such as parentheses or a colour."""
    conditions = _conditions([parse_section(section) for section in sections])
    chosen = _fits(value, conditions)
    limits = [abs(c[1]) for c in conditions if c is not None]
    positive = [p for x in (0.0, *limits, 1e300) for p in (x, nextafter(x, 0), nextafter(x, inf))]
    return chosen, value < 0 and any(p > 0 and _fits(p, conditions) == chosen for p in positive)


def _fill(digits: str, codes: list[str]) -> str:
    """Digits placed into the digit codes right to left, with the text between them kept; digits
    beyond the codes go in front."""
    left = list(digits)
    shown = []
    for code in reversed(codes):
        if code.startswith(LITERAL):
            shown.append(code[1:])
        elif code in _DIGIT_CODES:
            shown.append(left.pop() if left else {"0": "0", "?": " "}.get(code, ""))
    return "".join(left) + "".join(reversed(shown))


def _grouped(digits: str) -> str:
    groups: list[str] = []
    while len(digits) > 3:
        groups.insert(0, digits[-3:])
        digits = digits[:-3]
    return ",".join([digits, *groups])


def _number(value: float, parsed: Section) -> str:
    body = "".join(code for code in parsed.codes if not code.startswith(LITERAL))
    body = body.replace("%", "")
    # A comma after the last digit divides by a thousand (`#,##0,"K"`, `#,##0.0,"K"`).
    thousands = len(body) - len(body.rstrip(","))
    integer_codes, _, decimal_codes = body.rstrip(",").partition(".")
    decimal_codes = "".join(code for code in decimal_codes if code in _DIGIT_CODES)
    decimals = len(decimal_codes)
    number = abs(exact(value))
    if parsed.exponent:
        return _scientific(number, decimals)
    percent = parsed.codes.count("%")
    number = number.scaleb(2 * percent - 3 * thousands)
    whole, _, fraction = _rounded(number, decimals).partition(".")
    # `#` leaves out a digit that says nothing: 1.5 in `0.0#`, 0.5 in `#.0`.
    for code in reversed(decimal_codes):
        if code != "#" or not fraction.endswith("0"):
            break
        fraction = fraction[:-1]
    whole = ("" if whole == "0" else whole).zfill(integer_codes.count("0"))
    point = parsed.codes.index(".") if "." in parsed.codes else len(parsed.codes)
    if "," in integer_codes:
        whole = _grouped(whole)
    if any(code.startswith(LITERAL) for code in parsed.codes[:point]):
        whole = _fill(whole, parsed.codes[:point])
    between = "".join(code[1:] for code in parsed.codes[point:] if code.startswith(LITERAL))
    return f"{whole}{'.' if decimals else ''}{fraction}{between}{'%' * percent}"


def number_text(value: float, number_format: str) -> str:
    sections = number_sections(number_format)
    chosen, signed = pick_section(value, sections)
    if chosen is None:
        return general_text(value)
    section = sections[chosen]
    if not section.strip():
        # An empty section shows nothing (`0;;0` hides negatives); a format of nothing is General.
        return "" if len(sections) > 1 else general_text(value)
    parsed = parse_section(section)
    if parsed.unmeasured:
        return general_text(value)
    sign = "-" if signed else ""
    prefix, suffix = "".join(parsed.prefix), "".join(parsed.suffix)
    if parsed.general:
        return f"{sign}{prefix}{general_text(abs(value))}{suffix}"
    if not any(code in parsed.codes for code in _DIGIT_CODES):
        return sign + prefix + suffix
    return f"{sign}{prefix}{_number(value, parsed)}{suffix}"
