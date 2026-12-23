"""The texts in a formula that INDIRECT or HYPERLINK reads as the address of cells."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

_NAME = r"""[^\s'"!(),;:+\-*/^&=<>{}\[\]%@\#]+"""
PARTS = re.compile(
    rf""" (?P<text>"(?:[^"]|"")*")
        | (?P<quoted>'(?:[^']|'')*')!
        | \#[A-Z/0]+[!?]?
        # A structured reference, or another file with the sheet it names.
        | \[(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*\](?:{_NAME}!)?
        | (?P<plain>{_NAME}(?::{_NAME})?)! """,
    re.VERBOSE,
)
# These find a sheet by their first argument, such as INDIRECT("Sales!B2").
_BY_TEXT = {"INDIRECT", "HYPERLINK"}
_JOINED = {"", "IFERROR", "IFNA", "CONCAT", "CONCATENATE", "T"}
# These return no part of their texts: a number, or what stands beside the text they look up.
_NO_TEXT = {
    *("MATCH", "XMATCH", "SEARCH", "SEARCHB", "FIND", "FINDB", "LEN", "LENB", "ROW", "ROWS"),
    *("COLUMN", "COLUMNS", "COUNT", "COUNTA", "COUNTIF", "COUNTIFS", "SUM", "SUMIF", "SUMIFS"),
    *("SUMPRODUCT", "MIN", "MAX", "EXACT", "ISNUMBER", "ISTEXT", "ISERROR", "ISBLANK", "INDIRECT"),
}
_LOOKUPS = {"VLOOKUP", "HLOOKUP", "LOOKUP", "XLOOKUP"}
_CALLS = re.compile(
    r""" (?P<text>"(?:[^"]|"")*") | '(?:[^']|'')*' | \[(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*\]
        | (?P<open>(?P<call>[\w.]*)\s*[({]) | (?P<close>[)}]) | (?P<next>,) """,
    re.VERBOSE,
)
# A cell, a name or a table column, which has a text that the formula does not show.
_READS = re.compile(r"[\[$]|\b(?!(?:TRUE|FALSE)\b)[^\W\d][\w.]*(?![\w.]|\s*\()", re.IGNORECASE)


def _returns(call: str, at: int, last: int) -> bool | None:
    """Whether a function can return the text of its argument `at`, counted from 0. None means
    that it can return a changed text."""
    if call in ("IF", "CHOOSE"):
        return at > 0
    if call == "IFS":
        return at % 2 == 1
    if call == "SWITCH":  # The value, then pairs of a case and its result, then the default.
        return at > 0 and (at % 2 == 0 or at == last)
    if call in _NO_TEXT or (call in _LOOKUPS and at == 0):
        return False
    return True if call in _JOINED else None


@dataclass
class Address:
    """A text that can be the address INDIRECT or HYPERLINK reads."""

    start: int
    text: str
    # Something stands before it in the address, or before or after it.
    led: bool = False
    joined: bool = False
    # `"#"` stands before it.
    marked: bool = False
    # A function such as LOWER or SUBSTITUTE makes another text of it.
    changed: bool = False
    # All the texts of the same address, in their order.
    parts: list[str] = field(default_factory=list)

    def join(self, formula: str, start: int, end: int, call: str = "", at: int = 0) -> None:
        """What `&` beside `formula[start:end]`, or its place `at` in a CONCAT, adds to it."""
        left = formula[:start].rstrip()
        before = left.endswith("&") or (call.startswith("CONCAT") and at > 0)
        after = formula[end:].lstrip().startswith("&")
        # The mark of a place in this workbook is no part of a name.
        marked = before and bool(re.search(r'"#"\s*[&,]$', left))
        self.marked |= marked
        self.led |= before and not marked
        self.joined |= before or after


def text_addresses(formula: str) -> dict[int, Address]:
    """The texts that tell INDIRECT or HYPERLINK the place, by where they start. A label or a text
    that is compared only looks like one."""
    found: dict[int, Address] = {}
    # Each open call with its start, its present argument, and the texts its arguments can be.
    calls: list[tuple[str, int, int, list[tuple[int, Address]]]] = []
    for token in _CALLS.finditer(formula):
        if token["open"]:
            calls.append((token["call"].upper().rpartition(".")[2], token.start(), 0, []))
        elif not calls:
            continue
        elif token["next"]:
            call, start, at, texts = calls.pop()
            calls.append((call, start, at + 1, texts))
        elif token["text"]:
            around = formula[: token.start()].rstrip()[-1:] + formula[token.end() :].lstrip()[:1]
            if not set(around) & set("=<>"):
                call, _, at, texts = calls[-1]
                literal = token["text"][1:-1].replace('""', '"')
                texts.append((at, text := Address(token.start(), literal)))
                text.join(formula, token.start(), token.end(), call, at)
        elif token["close"]:
            call, start, last, texts = calls.pop()
            if call in _BY_TEXT:
                places = _places(formula, call, [text for at, text in texts if at == 0])
                parts = [text.text for text in places.values()]
                for text in places.values():
                    text.parts = parts
                found |= places
            elif calls:
                outer, _, place, others = calls[-1]
                for at, text in texts:
                    returned = _returns(call, at, last)
                    if returned is not False:
                        text.changed |= returned is None
                        text.joined |= call.startswith("CONCAT") and last > 0
                        text.join(formula, start, token.end(), outer, place)
                        others.append((place, text))
    return found


def _places(formula: str, call: str, texts: list[Address]) -> dict[int, Address]:
    if call == "HYPERLINK":
        # Without the mark it is a file, and `Sales!plan.xlsx` is a file name. What stands before
        # a later part can hold the mark.
        marks = any(formula.startswith('"#"', text.start) for text in texts)
        texts = [
            text
            for text in texts
            if text.marked
            or formula.startswith('"#', text.start)
            or (marks and (text.led or text.changed))
        ]
    return {text.start: text for text in texts}


def _arguments(formula: str, name: str) -> Iterator[str]:
    """The first argument of each call of a function."""
    for call in re.finditer(rf"\b{name}\s*\(", formula, re.IGNORECASE):
        depth, end = 0, len(formula)
        for token in _CALLS.finditer(formula, call.end()):
            if not depth and (token["next"] or token["close"]):
                end = token.start()
                break
            depth += bool(token["open"]) - bool(token["close"])
        yield formula[call.end() : end]


def sheet_from_cells(formula: str) -> str:
    """How an INDIRECT in the formula takes its sheet from a cell: "part" as in `A1&"!B2"`,
    "whole" where a cell can hold the full address, and "" where the formula names the sheet."""
    how = ""
    for argument in _arguments(formula, "INDIRECT"):
        bare = re.sub(r'"(?:[^"]|"")*"', '""', argument)
        if not _READS.search(bare):
            continue
        texts = text_addresses(f"INDIRECT({argument})").values()
        sheets = [text for text in texts if "!" in text.text]
        known = all(PARTS.match(t.text) and not (t.led or t.changed) for t in sheets)
        if not known or "ADDRESS(" in bare.upper():
            return "part"
        how = how if sheets else "whole"
    return how
