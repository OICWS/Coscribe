"""Cell parsing and formula checks behind the xlsx tools."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from coscribe_xlsx import value_text

from ..._table_row import table_row

if TYPE_CHECKING:
    from openpyxl.chartsheet import Chartsheet
    from openpyxl.worksheet.worksheet import Worksheet

# SORT/FILTER/UNIQUE/SEQUENCE stay blocked -- they're "dynamic array"
# functions (spill a result across multiple cells), which needs real
# Excel-365-only OOXML machinery openpyxl can't write (a `t="array"`
# `<f>`/`cm=` cell plus a new `xl/metadata.xml` part; reference:
# `jmcnamara/XlsxWriter`, BSD-2-Clause), and IronCalc returns #SPILL! for
# them. Writing a partial version (values with no spill metadata) would
# silently populate only the top-left cell rather than failing loudly, so
# still hard-blocked rather than half-supported. XLOOKUP/XMATCH in their
# scalar form need no spill metadata, and IronCalc evaluates them.
_XLSX_UNSUPPORTED_FUNCTIONS = ("SORT", "FILTER", "UNIQUE", "SEQUENCE")

# Excel stores these post-2007 functions with a hidden `_xlfn.` prefix in
# the file's XML (its UI hides the prefix) -- written bare, each evaluates
# to #NAME? in real Excel. First six confirmed against Anthropic's own
# published xlsx skill; XLOOKUP/XMATCH confirmed against `formulas`
# (vinci1it2000, real open-source formula-evaluation library)'s own
# `FUNCTIONS['_XLFN.XLOOKUP']`/`FUNCTIONS['_XLFN.XMATCH']` registrations --
# plain `_xlfn.`, not the `_xlfn._xlws.` prefix FILTER/SORT need (those
# stay hard-blocked above, unrelated to this list).
_XLSX_XLFN_FUNCTIONS = (
    "TEXTJOIN",
    "CONCAT",
    "IFS",
    "SWITCH",
    "MAXIFS",
    "MINIFS",
    "XLOOKUP",
    "XMATCH",
)


# Quoted text is data, including its doubled-quote escapes. Consume a quoted
# sheet name or bracketed reference whole so a quote there cannot start a string.
_FUNCTION_NAMES = "|".join((*_XLSX_UNSUPPORTED_FUNCTIONS, *_XLSX_XLFN_FUNCTIONS))
# In a structured header, an apostrophe escapes a literal bracket or apostrophe.
# A closing bracket consumed this way does not end the header.
_BRACKETED_REFERENCE = r"\[(?:'[][']|[^][']|'(?![][']))*\]"
_FORMULA_PART = re.compile(
    r""" "(?:[^"]|"")*" | '(?:[^']|'')*'! | """
    rf"{_BRACKETED_REFERENCE} | "
    rf"\b(?P<prefix>_xlfn\.)?(?P<name>{_FUNCTION_NAMES})(?P<opening>\s*\()",
    re.IGNORECASE | re.VERBOSE,
)


def _validate_and_normalize_formula(formula: str) -> str:
    """`formula` is a cell string starting with `=`. Raises ValueError for
    a dynamic-array function (see _XLSX_UNSUPPORTED_FUNCTIONS' comment);
    auto-prefixes the functions Excel itself stores with a hidden `_xlfn.`
    prefix so the model doesn't
    have to know that OOXML wrinkle."""

    def normalize(match: re.Match[str]) -> str:
        name = match["name"]
        if not name:
            return match[0]
        name = name.upper()
        if name in _XLSX_UNSUPPORTED_FUNCTIONS:
            raise ValueError(
                f"Formula {formula!r} uses {name}(), which spills over several cells and "
                f"has no spill-range metadata when openpyxl writes it -- only the "
                f"top-left cell would silently get a value. Use INDEX/MATCH for lookups; "
                f"sort, filter, and de-duplicate data in Python before writing the cells."
            )
        return match[0] if match["prefix"] else f"_xlfn.{name}{match['opening']}"

    return _FORMULA_PART.sub(normalize, formula)


# Excel keeps 15 significant digits; a longer number is an identifier.
_EXCEL_DIGITS = 15
_PLAIN_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")


def _coerce_cell(value: str) -> Any:
    if value.startswith("="):
        return _validate_and_normalize_formula(value)
    text = value.strip()
    # Only what a person would type as a plain number. Python's int()/float()
    # also take "00123" (an ID, becomes 123), "1_000", "1e5", "inf"/"NaN"
    # (became empty cells) and full-width digits, and a 19-digit card number
    # became a rounded float -- silent data loss.
    if _PLAIN_NUMBER.fullmatch(text) and len(text.lstrip("-").replace(".", "")) <= _EXCEL_DIGITS:
        return float(text) if "." in text else int(text)
    return value


def _render_sheet_table(
    sheet: Worksheet | Chartsheet,
    saved_value: Callable[[Any], Any],
    limit: int,
) -> str | None:
    if not hasattr(sheet, "iter_rows"):
        return "(A chart sheet: it shows a chart and has no cells.)"
    lines = []
    length = 0
    for row in sheet.iter_rows():
        cells = []
        raw = 0
        for cell in row:
            value = saved_value(cell)
            text = (
                str(int(value))
                if isinstance(value, float) and value.is_integer()
                else value_text(value)
            )
            raw += len(text) + 3
            if length + raw > limit:
                return None
            cells.append(text)
        line = table_row(cells)
        length += len(line) + 1
        if length > limit:
            return None
        lines.append(line)
    return "\n".join(lines)


def split_sheet_ref(ref: str, default_sheet: str) -> tuple[str, str]:
    """`'Sales data'!A1:C13` or `A1:C13` -> (sheet, range)."""
    if "!" not in ref:
        return default_sheet, ref
    sheet, cells = ref.rsplit("!", 1)
    if sheet.startswith("'") and sheet.endswith("'"):
        sheet = sheet[1:-1].replace("''", "'")
    return sheet, cells
