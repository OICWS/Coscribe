"""The texts in a formula that INDIRECT or HYPERLINK reads as the address of cells."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping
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
# Excel keeps a space before the bracket.
INDIRECT = re.compile(r"\bINDIRECT\s*\(", re.IGNORECASE)
HYPERLINK = re.compile(r"\bHYPERLINK\s*\(", re.IGNORECASE)
READERS = re.compile(rf"\b(?:{'|'.join(sorted(_BY_TEXT))})\s*\(", re.IGNORECASE)
_JOINED = {"", "IFERROR", "IFNA", "CONCAT", "CONCATENATE", "T"}
# These return no part of their texts: a number, or what stands beside the text they look up.
_NO_TEXT = {
    *("MATCH", "XMATCH", "SEARCH", "SEARCHB", "FIND", "FINDB", "LEN", "LENB", "ROW", "ROWS"),
    *("COLUMN", "COLUMNS", "COUNT", "COUNTA", "COUNTIF", "COUNTIFS", "SUM", "SUMIF", "SUMIFS"),
    *("SUMPRODUCT", "MIN", "MAX", "EXACT", "ISNUMBER", "ISTEXT", "ISERROR", "ISBLANK", "INDIRECT"),
}
# These make another text of what they read, from this argument on.
_CHANGERS = {"REPLACE": 0, "LEFT": 0, "RIGHT": 0, "MID": 0, "CLEAN": 0, "TEXT": 1}
_CUTTERS = ("REPLACE", "LEFT", "RIGHT", "MID", "CLEAN")
# `SUBSTITUTE(A1," ","_")` is the usual way from a heading to a name, see `folded`.
_GAPS = {'""', '" "', '"_"', '"-"'}
_CHAR = re.compile(r"\b(?:_xlfn\.)?(?:UNI)?CHAR\s*\(", re.IGNORECASE)
_LOOKUPS = {"VLOOKUP", "HLOOKUP", "LOOKUP", "XLOOKUP"}
# What these return comes from the texts and cells in the formula.
_KNOWN = (_NO_TEXT | _LOOKUPS | _JOINED) - {"INDIRECT"} | {
    *("IF", "IFS", "CHOOSE", "SWITCH", "AND", "OR", "NOT", "INDEX", "TEXTJOIN", "TEXT", "VALUE"),
    *("SUBSTITUTE", "REPLACE", "LOWER", "UPPER", "PROPER", "TRIM", "CLEAN", "LEFT", "RIGHT", "MID"),
    *("ABS", "INT", "ROUND", "MOD", "AVERAGE", "TODAY", "YEAR", "MONTH", "DAY", "WEEKNUM"),
}
_CALLS = re.compile(
    r""" (?P<text>"(?:[^"]|"")*") | '(?:[^']|'')*' | \[(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*\]
        | (?P<open>(?P<call>[\w.]*)\s*[({]) | (?P<close>[)}]) | (?P<next>,) """,
    re.VERBOSE,
)
# A cell, a name or a table column, which has a text that the formula does not show.
_READS = re.compile(r"[\[$]|\b(?!(?:TRUE|FALSE)\b)[^\W\d][\w.]*(?![\w.]|\s*\()", re.IGNORECASE)


_NAMED = re.compile(
    r""" "(?:[^"]|"")*" | \[(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*\](?:[\w.]*![\w.\\?]*)?
        | (?P<of>(?:'(?:[^']|'')*'|[^\W\d][\w.]*)!)?(?P<name>[\w.\\?]+)(?!\s*\(|[!\w.\\?])
        | '(?:[^']|'')*' """,
    re.VERBOSE,
)
# Excel takes no longer formula, and names that use each other can grow without end.
_LONGEST = 8192
_TOP: frozenset[str] = frozenset()


def by_name(defined: Iterable[tuple[str, str]]) -> dict[str, list[str]]:
    """What each name stands for. Two sheets can each have their own name of one spelling."""
    names: dict[str, list[str]] = {}
    for name, formula in defined:
        names.setdefault(name.casefold(), []).append(formula.removeprefix("="))
    return names


def tables_in(formula: str) -> set[str]:
    """The names in the formula that can be tables. One behind `!` belongs to a sheet or a file."""
    found = _NAMED.finditer(formula)
    return {match["name"].casefold() for match in found if match["name"] and not match["of"]}


def with_names(formula: str, names: Mapping[str, list[str]], inside: frozenset[str] = _TOP) -> str:
    """The formula with what each name stands for in its place, so that an address kept in a
    name is a text like any other."""

    def put(match: re.Match[str]) -> str:
        name = (match["name"] or "").casefold()
        if name not in names or name in inside:
            return match[0]
        all_of = [with_names(one, names, inside | {name}) for one in names[name]]
        return f"({all_of[0]})" if len(all_of) == 1 else f"IF(1,{','.join(all_of)})"

    whole = _NAMED.sub(put, formula)
    if len(whole) > _LONGEST and whole != formula:
        raise ValueError(f"the names in {formula} stand for too long a formula to check")
    return whole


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
    # A function in the address brings a text that the formula does not show.
    foreign: bool = False

    def join(self, formula: str, start: int, end: int, call: str = "", at: int = 0) -> None:
        """What `&` beside `formula[start:end]`, or its place `at` in a CONCAT, adds to it."""
        left = formula[:start].rstrip()
        inside = (call.startswith("CONCAT") and at > 0) or (call == "TEXTJOIN" and at > 2)
        before = left.endswith("&") or inside
        after = formula[end:].lstrip().startswith("&")
        # The mark of a place in this workbook is no part of a name. After `A1&` it can be a place
        # in another file.
        marked = before and bool(re.search(r'(?:^|[^&\s])\s*"#"\s*[&,]$', left))
        self.marked |= marked
        self.led |= before and not marked
        self.joined |= (before and not marked) or after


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
                foreign = bool(places) and _foreign(
                    next(_calls_of(formula[start : token.end()], call))[0]
                )
                for text in places.values():
                    text.parts, text.foreign = parts, foreign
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


def _calls_of(formula: str, name: str) -> Iterator[list[str]]:
    """The arguments of each call of a function."""
    for call in re.finditer(rf"\b{name}\s*\(", formula, re.IGNORECASE):
        depth, begin, arguments = 0, call.end(), []
        for token in _CALLS.finditer(formula, begin):
            if not depth and (token["next"] or token["close"]):
                arguments.append(formula[begin : token.start()])
                begin = token.end()
                if token["close"]:
                    break
            depth += bool(token["open"]) - bool(token["close"])
        yield arguments or [formula[begin:]]


def _foreign(argument: str) -> bool:
    """Whether a function in it can bring a text that no literal and no cell shows, as CHAR can."""
    for token in _CALLS.finditer(argument):
        name = (token["call"] or "").upper().rpartition(".")[2]
        # ADDRESS names a sheet only in its fifth argument.
        if name and name not in _KNOWN and name != "ADDRESS":
            return True
    return any(len(arguments) > 4 for arguments in _calls_of(argument, "ADDRESS"))


def _remakes(argument: str) -> bool:
    """Whether a function makes another text of what cells hold than `folded` can match."""
    if any(
        {text.strip() for text in given[1:3]} - _GAPS for given in _calls_of(argument, "SUBSTITUTE")
    ):
        return True
    return any(
        _READS.search(_bare(",".join(given[first:])))
        for changer, first in _CHANGERS.items()
        for given in _calls_of(argument, changer)
    )


def makes_a_table(formula: str) -> bool:
    """Whether a function in an INDIRECT can make the address of a table that no cell and no text
    in the formula has. CHAR makes one sign, see `makes_brackets`. An address with `!` is no table
    of this workbook."""
    for argument in (arguments[0] for arguments in _calls_of(formula, "INDIRECT")):
        texts = text_addresses(f"INDIRECT({argument})").values()
        if any("!" in text.text and not text.changed for text in texts):
            continue
        changes = any(next(_calls_of(argument, name), None) for name in _CUTTERS)
        if changes or _remakes(argument) or _foreign(_CHAR.sub("(", argument)):
            return True
    return False


def joins_a_table(formula: str, tables: Iterable[str]) -> bool:
    """Whether an INDIRECT can join what cells hold to the name of one of the tables, as
    `A1&B1&"[Actual]"` can. No single cell shows that name then."""
    for argument in (arguments[0] for arguments in _calls_of(formula, "INDIRECT")):
        bare = _bare(argument)
        joins = "&" in bare or re.search(r"\b(?:CONCAT|CONCATENATE|TEXTJOIN)\s*\(", bare, re.I)
        if not joins or not (_READS.search(bare) or _CHAR.search(bare)):
            continue
        texts = list(text_addresses(f"INDIRECT({argument})").values())
        if any("!" in text.text and not text.changed for text in texts):
            continue  # A sheet or a file
        begins = plain(texts[0].text) if texts and argument.lstrip().startswith('"') else ""
        name, bracket, _ = begins.partition("[")
        if any(table == name if bracket else table.startswith(name) for table in tables):
            return True
    return False


def makes_brackets(formula: str) -> bool:
    """Whether an INDIRECT can put brackets from a function around what cells hold, as in
    `A1&CHAR(91)&B1&CHAR(93)`. With one CHAR, as in `CHAR(65+A1)&"5"`, it cannot, unless a text
    has the other bracket."""
    for argument in (arguments[0] for arguments in _calls_of(formula, "INDIRECT")):
        bare = _bare(argument)
        made = len(_CHAR.findall(bare))
        other = any(set(text) & set("[]") for text in re.findall(r'"[^"]*"', argument))
        if _READS.search(bare) and (made > 1 or (made and other)):
            return True
    return False


def _bare(formula: str) -> str:
    return re.sub(r'"(?:[^"]|"")*"', '""', formula)


def sheet_from_cells(formula: str) -> str:
    """How an INDIRECT in the formula hides its sheet: "part" where it is put together, as in
    `A1&"!B2"`, "whole" where a cell can hold the address, and "" where the formula names it."""
    how = ""
    for argument in (arguments[0] for arguments in _calls_of(formula, "INDIRECT")):
        texts = list(text_addresses(f"INDIRECT({argument})").values())
        begins = argument.lstrip().startswith('"') and texts and texts[0].text
        if begins and "!" in begins and PARTS.match(begins):
            continue  # Whatever follows is on this sheet.
        reads = bool(_READS.search(_bare(argument)))
        changed = any(text.changed for text in texts)
        split = any(
            "!" in t.text and (t.led or t.changed or not PARTS.match(t.text)) for t in texts
        )
        if _foreign(argument) or _remakes(argument) or (split and (reads or changed)):
            return "part"
        how = "whole" if reads else how
    return how


def plain(text: str) -> str:
    return text.replace("''", "'").casefold()


def folded(text: str) -> str:
    """The text without what TRIM and SUBSTITUTE put in the gaps of a name."""
    return re.sub("[ _-]", "", plain(text))


def spells(parts: list[str], name: str) -> bool:
    """Whether some of the parts, in their order, make `name`, as `"Sa"&"les!A1"` does."""
    left: set[str] = set()  # what a part to come has to begin with
    for part in filter(None, parts):
        if any(re.match(rf"{re.escape(rest)}(?!\w)", part) for rest in left):
            return True
        left |= {rest.removeprefix(part) for rest in left if rest.startswith(part)}
        left |= {
            name[at:]
            for at in range(1, len(name))
            if re.search(rf"(?<!\w){re.escape(name[:at])}$", part)
        }
    return False


_TOKENS = re.compile(
    r""" \s*(?: (?P<text>"(?:[^"]|"")*") | (?P<number>\d+)(?![\w.!:])
        | (?:(?P<sheet>'(?:[^']|'')*'|[^\W\d][\w.]*)!)?(?P<cell>\$?[A-Z]{1,3}\$?\d+)(?![\w.:!(\#])
        | (?:_XLFN\.)?
          (?P<call>CHAR|UNICHAR|CONCAT|CONCATENATE|T|LOWER|UPPER|PROPER|TRIM)\s*\(
        | (?P<mark>[&,()]) )\s* """,
    re.VERBOSE | re.IGNORECASE,
)


def resolved(formula: str, read: Callable[[str, str], str | None]) -> list[str] | None:
    """The address each INDIRECT in the formula has now. `read` gives the text of a cell, whose
    sheet is "" where the formula names none. None where one is not only texts, cells and `&`."""
    found = []
    for arguments in _calls_of(formula, "INDIRECT"):
        tokens = []
        at, argument = 0, arguments[0]
        while at < len(argument):
            if not (token := _TOKENS.match(argument, at)):
                return None
            tokens.append(token)
            at = token.end()
        text = _joined(tokens, read)
        if text is None or tokens:
            return None
        found.append(text)
    return found


def _joined(tokens: list[re.Match[str]], read: Callable[[str, str], str | None]) -> str | None:
    """The text of `one & two & ...`, taken from the front of `tokens`."""
    parts = []
    while tokens:
        if (part := _term(tokens, read)) is None:
            return None
        parts.append(part)
        if not tokens or tokens[0]["mark"] != "&":
            return "".join(parts)
        tokens.pop(0)
    return None


def _term(tokens: list[re.Match[str]], read: Callable[[str, str], str | None]) -> str | None:
    token = tokens.pop(0)
    if token["text"]:
        return token["text"][1:-1].replace('""', '"')
    if token["number"]:
        return str(int(token["number"]))
    if token["cell"]:
        sheet = token["sheet"] or ""
        return read(sheet[1:-1].replace("''", "'") if sheet[:1] == "'" else sheet, token["cell"])
    if not token["call"] and token["mark"] != "(":
        return None
    parts, end = [], ","
    while end == ",":
        if (part := _joined(tokens, read)) is None or not tokens:
            return None
        parts.append(part)
        end = tokens.pop(0)["mark"]
    if end != ")":
        return None
    if "CHAR" in (token["call"] or "").upper():
        code = parts[0]
        return chr(int(code)) if code.isdecimal() and 0 < int(code) < 128 else None
    # LOWER, UPPER and PROPER change only the case, which no address depends on.
    text = "".join(parts)
    return re.sub(" +", " ", text).strip(" ") if (token["call"] or "").upper() == "TRIM" else text
