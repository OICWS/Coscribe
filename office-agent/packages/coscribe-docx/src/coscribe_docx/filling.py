"""Bind Word form answers before editing their controls, fields, lines or table cells."""

from __future__ import annotations

import re
from collections.abc import Callable
from copy import deepcopy
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from itertools import islice
from typing import Any

from lxml import etree

from .forms import (
    CHECK,
    DATE,
    LIST,
    MARKS,
    PLAIN,
    Field,
    Place,
    field_parts,
    fields,
    is_on,
    local,
    locked_by_control,
    more_than_text,
    tables,
    twin,
)
from .package import W14, W
from .text_map import read_paragraph
from .walk import Block, Paragraph, blocks

_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_FONTS = ("ascii", "eastAsia", "hAnsi", "cs")
# Word stores a character of these by its place in the font, not as a letter.
_SYMBOL_FONTS = {"wingdings", "wingdings 2", "wingdings 3", "webdings", "symbol"}
_MONTHS = (
    "January February March April May June July August September October November December"
).split()
_DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()


def _text(words: str) -> list[Any]:
    """The words as a run holds them: a line break between lines, a tab for a tab."""
    nodes = []
    for piece in re.split(r"(\n|\t)", words):
        if piece in ("\n", "\t"):
            nodes.append(etree.Element(W + ("br" if piece == "\n" else "tab")))
        elif piece:
            node = etree.Element(W + "t")
            node.text = piece
            node.set(_SPACE, "preserve")
            nodes.append(node)
    return nodes


def _set_runs(holder: Any, words: str, look: Any) -> None:
    """One run with the words in place of the holder's runs, where the first of them stood."""
    old = [child for child in holder if child.tag not in MARKS]
    run = etree.Element(W + "r")
    if look is not None and len(look):
        run.append(look)
    run.extend(_text(words))
    if old:
        old[0].addprevious(run)
    else:
        holder.append(run)
    for child in old:
        holder.remove(child)


def _typed_look(paragraph: Any) -> Any:
    """How Word formats what is typed into an empty paragraph: as its end mark."""
    mark = paragraph.find(f"{W}pPr/{W}rPr") if paragraph.tag == W + "p" else None
    if mark is None:
        return None
    look = deepcopy(mark)
    for node in list(look):
        if local(node) in ("ins", "del", "moveFrom", "moveTo", "rPrChange"):
            look.remove(node)
    return look


def _set_paragraphs(first: Any, words: str, look: Any) -> None:
    """The first line into this paragraph, each further line into a new one like it."""
    lines = words.split("\n")
    _set_runs(first, lines[0], look)
    after, properties = first, first.find(W + "pPr")
    for line in lines[1:]:
        paragraph = etree.Element(W + "p")
        if properties is not None:
            paragraph.append(deepcopy(properties))
            # A section ends with its last paragraph, which is now the new one.
            if (section := properties.find(W + "sectPr")) is not None:
                properties.remove(section)
        _set_runs(paragraph, line, deepcopy(look))
        after.addnext(paragraph)
        after, properties = paragraph, paragraph.find(W + "pPr")


class Form:
    """The places of one document as it was read: every address is bound before any edit."""

    def __init__(
        self,
        root: Any,
        prompts: set[str],
        protection: str = "none",
        *,
        selected: list[Field] | None = None,
    ) -> None:
        self.root = root
        self._describe = selected is None
        self.body = root.find(W + "body")
        bound = fields(self.body) if selected is None else selected
        self.fields = {found.id: found for found in bound}
        self.story: list[Block] = list(blocks(self.body)) if selected is None else []
        self.cells = {place.id: place for _, places in tables(self.story) for place in places}
        self.prompts = prompts
        self.protection = protection

    def bind(self, operation: dict[str, str], what: str) -> Callable[[], str]:
        """The edit one operation asks for, checked but not made."""
        value = operation.get("value", "")
        address, after = operation.get("place", "").strip().lower(), operation.get("after", "")
        if bool(address) == bool(after):
            raise ValueError(f"{what}: give exactly one of place, after")
        if not value.strip():
            raise ValueError(f"{what}: value is empty")
        old = operation.get("old", "")
        value = value.replace("\r\n", "\n")
        if after:
            return self._bind_line(after, value, what)
        if found := self.fields.get(address):
            return self._bind_field(found, value, old, f"{what}: {found.said}")
        if cell := self.cells.get(address):
            return self._bind_cell(cell, value, old, f"{what}: {address}")
        raise ValueError(
            f"{what}: the document has no place {address!r}. It has {len(self.fields)} fields "
            f"and {len(self.cells)} table cells; Read shows the addresses"
        )

    def _refuse_protected(self, element: Any, what: str) -> None:
        if self.protection == "none":
            return
        open_to_fields = self.protection == "forms"
        if open_to_fields and (element.tag != W + "tc" and element.tag != W + "p"):
            return
        if open_to_fields and self._section_is_open(element):
            return
        kind = "filling in its form fields" if open_to_fields else f"{self.protection!r} only"
        raise ValueError(f"{what}: the document is protected, for {kind}. Nothing was changed")

    def _section_is_open(self, element: Any) -> bool:
        """A section can be left out of the protection of a form."""
        top = next(n for n in (element, *element.iterancestors()) if n.getparent() is self.body)
        section = next((s for n in (top, *top.itersiblings()) for s in n.iter(W + "sectPr")), None)
        switch = section.find(W + "formProt") if section is not None else None
        return switch is not None and not is_on(switch)

    # ---- fields

    def _bind_field(self, found: Field, value: str, old: str, what: str) -> Callable[[], str]:
        if found.locked:
            raise ValueError(f"{what} can't be filled: {found.locked}. Nothing was changed")
        self._refuse_protected(found.element, what)
        if found.kind == CHECK:
            state = value.strip().lower()
            if state not in ("checked", "unchecked"):
                raise ValueError(f"{what}: value is checked or unchecked, not {value!r}")
            return self._written(found, lambda one: _tick(one, state == "checked"), state)
        if not found.prompt and not _same(old, found.text):
            raise ValueError(_holds(what, found.text))
        if found.kind == LIST:
            words, stored = _choice(found, value, what)
            return self._written(found, lambda one: self._choose(one, words, stored), words)
        if found.kind == DATE:
            words, day = _day(found, value, what)
            return self._written(found, lambda one: self._date(one, words, day), words)
        self._check_text(found, value, what)
        value = value if found.control else _pictured(found.element, value, what)
        return self._written(found, lambda one: self._answer(one, value), value)

    def _written(
        self, found: Field, write: Callable[[Field], None], said: str
    ) -> Callable[[], str]:
        copy = twin(found)

        def run() -> str:
            self._refuse_removed(found.element)
            for one in (found, copy):
                if one is not None:
                    write(one)
            context = self._around(found.element) if self._describe else ""
            return f"{found.said}: {_cut(said)}{context}"

        return run

    @staticmethod
    def _check_text(found: Field, value: str, what: str) -> None:
        if found.control:
            content = found.element.find(W + "sdtContent")
            plain = found.element.find(f"{W}sdtPr/{W}text")
            lines = plain is None or plain.get(W + "multiLine", "0") in ("1", "true", "on")
            if "\n" in value and not lines:
                raise ValueError(f"{what} takes one line of text")
            holders = list(content.iter(W + "p")) or [content]
            if not found.prompt and (held := [h for p in holders for h in more_than_text(p)]):
                raise ValueError(f"{what} holds more than text ({', '.join(held[:3])})")
            if any(p.find(f"{W}pPr/{W}sectPr") is not None for p in holders[1:]):
                raise ValueError(f"{what} holds more than text (a section break)")
            return
        parts = field_parts(found.element)
        if held := [local(node) for node in parts.result if node.tag not in PLAIN]:
            raise ValueError(f"{what} holds more than text ({', '.join(held[:3])})")
        limit = found.element.find(f"{W}ffData/{W}textInput/{W}maxLength")
        if limit is not None and len(value) > int(limit.get(W + "val", "0")) > 0:
            raise ValueError(f"{what} takes {limit.get(W + 'val')} characters at most")

    def answer_look(self, found: Field) -> Any:
        properties, content = found.element.find(W + "sdtPr"), found.element.find(W + "sdtContent")
        first = next(content.iter(W + "r"), None)
        look = first.find(W + "rPr") if first is not None else None
        own = properties.find(W + "rPr")
        if found.prompt and own is not None:
            look = own
        look = deepcopy(look) if look is not None else etree.Element(W + "rPr")
        style = look.find(W + "rStyle")
        if found.prompt and style is not None and style.get(W + "val") in self.prompts:
            look.remove(style)
        return look

    def _answer(self, found: Field, words: str) -> None:
        if not found.control:
            _set_result(found.element, words)
            return
        properties, content = found.element.find(W + "sdtPr"), found.element.find(W + "sdtContent")
        look = self.answer_look(found)
        for prompt in properties.findall(W + "showingPlcHdr"):
            properties.remove(prompt)
        paragraphs = list(content.iter(W + "p"))
        for extra in paragraphs[1:]:
            extra.getparent().remove(extra)
        if paragraphs and properties.find(W + "text") is None:
            _set_paragraphs(paragraphs[0], words, look)
        else:
            _set_runs(paragraphs[0] if paragraphs else content, words, look)

    def _choose(self, found: Field, words: str, stored: str) -> None:
        if not found.control:
            choices = found.element.find(f"{W}ffData/{W}ddList")
            result = choices.find(W + "result")
            if result is None:
                result = etree.Element(W + "result")
                choices.insert(0, result)
            result.set(W + "val", stored)
            if field_parts(found.element).result:
                # Most programs keep no words there, but those that do show them.
                _set_result(found.element, words)
            return
        self._answer(found, words)
        for chooser in found.element.find(W + "sdtPr").iter(W + "dropDownList", W + "comboBox"):
            if not stored:
                chooser.attrib.pop(W + "lastValue", None)
                continue
            chooser.set(W + "lastValue", stored)

    def _date(self, found: Field, words: str, day: date) -> None:
        self._answer(found, words)
        node = found.element.find(f"{W}sdtPr/{W}date")
        node.set(W + "fullDate", f"{day.isoformat()}T00:00:00Z")

    # ---- cells and empty lines

    def _bind_cell(self, place: Place, value: str, old: str, what: str) -> Callable[[], str]:
        cell = place.cell.element
        self._refuse_protected(cell, what)
        if locked := locked_by_control(cell):
            raise ValueError(f"{what} can't be filled: {locked}. Nothing was changed")
        for one in self.fields.values():
            # A control stands in its cell or around it.
            if cell in one.element.iterancestors() or one.element in cell.iterancestors():
                raise ValueError(f"{what} is for the field {one.said}: fill that")
        own = [b.element for b in place.cell.blocks if isinstance(b, Paragraph)]
        held = [h for paragraph in own for h in more_than_text(paragraph)]
        if (
            held
            or len(own) != len(place.cell.blocks)
            or any(p.getparent() is not cell for p in own)
        ):
            raise ValueError(f"{what} holds more than text ({', '.join(held[:3]) or 'a table'})")
        text = place.cell.text.strip()
        if text and not _same(old, text):
            raise ValueError(_holds(what, text))

        def run() -> str:
            self._refuse_removed(own[0])
            first = next(own[0].iter(W + "r"), None)
            look = first.find(W + "rPr") if first is not None else None
            for extra in own[1:] if text else ():
                cell.remove(extra)
            _set_paragraphs(
                own[0], value, deepcopy(look) if look is not None else _typed_look(own[0])
            )
            return f"{place.id}: {_cut(value)}{self._around(cell)}"

        return run

    def _bind_line(self, after: str, value: str, what: str) -> Callable[[], str]:
        """The empty line under a paragraph, which the paragraph's own text names."""
        wanted = after.strip()
        said = [
            (at, block.text.strip())
            for at, block in enumerate(self.story)
            if isinstance(block, Paragraph)
        ]
        found = [at for at, text in said if text == wanted] or [
            at for at, text in said if wanted in text
        ]
        if len(found) != 1:
            raise ValueError(
                f"{what}: {len(found) or 'no'} paragraphs contain {after!r}; give the text of one"
            )
        line = self.story[found[0] + 1] if found[0] + 1 < len(self.story) else None
        if (
            not isinstance(line, Paragraph)
            or line.text.strip()
            or more_than_text(line.element)
            or any(node.tag == W + "br" for node in line.element.iter())
        ):
            raise ValueError(
                f"{what}: no empty line follows {after!r}. Use insert with the same after to add "
                "a paragraph there"
            )
        self._refuse_protected(line.element, what)
        if locked := locked_by_control(line.element):
            raise ValueError(f"{what} can't be filled: {locked}. Nothing was changed")

        def run() -> str:
            self._refuse_removed(line.element)
            _set_paragraphs(line.element, value, _typed_look(line.element))
            return f"the empty line after {_cut(after)!r}: {_cut(value)}"

        return run

    def _refuse_removed(self, element: Any) -> None:
        if self.root not in element.iterancestors():
            raise ValueError("an earlier operation of this call removed the place to fill")

    # ---- what the result says

    def _around(self, element: Any) -> str:
        """The heading, row and column a place is in, so that a wrong address shows."""
        # A control can also stand around its cell.
        near = {element, *element.iter(W + "tc"), *islice(element.iterancestors(W + "tc"), 1)}
        said = []
        place = next((p for p in self.cells.values() if p.cell.element in near), None)
        if place is not None:
            table = place.id.rpartition(".r")[0]
            row = place.id.rpartition(".c")[0]
            same_table = {i: p for i, p in self.cells.items() if i.rpartition(".r")[0] == table}
            beside = [
                " ".join(_words(p.cell.element).split())
                for i, p in same_table.items()
                if i.rpartition(".c")[0] == row and p is not place
            ]
            said.append(f"row {_cut(' | '.join(filter(None, beside)))!r}")
            head = same_table.get(f"{table}.r1.c{place.cell.column}")
            if head is not None and head is not place and head.cell.text.strip():
                said.append(f"column {_cut(head.cell.text)!r}")
        else:
            paragraph = next(element.iterancestors(W + "p"), None)
            if paragraph is not None:
                said.append(f"line {_cut(read_paragraph(paragraph).text)!r}")
        return f" ({', '.join(said)})" if said else ""


def _words(cell: Any) -> str:
    return " ".join(read_paragraph(p).text for p in cell.iter(W + "p"))


def _same(given: str, there: str) -> bool:
    return given.split() == there.split()


def _cut(text: str, length: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= length else text[: length - 1] + "…"


def _holds(what: str, text: str) -> str:
    return f"{what} already says {_cut(text, 200)!r}. To write over it, give that text as old"


# ---- what each kind of field stores


def _tick(found: Field, on: bool) -> None:
    if not found.control:
        box = found.element.find(f"{W}ffData/{W}checkBox")
        state = box.find(W + "checked")
        if state is None:
            state = etree.SubElement(box, W + "checked")
        state.set(W + "val", "1" if on else "0")
        return
    box = found.element.find(f"{W}sdtPr/{W14}checkbox")
    state = box.find(W14 + "checked")
    if state is None:
        state = etree.Element(W14 + "checked")
        box.insert(0, state)
    state.set(W14 + "val", "1" if on else "0")
    look, code, font, symbol = box_look(found, on)
    content = found.element.find(W + "sdtContent")
    holder = next(content.iter(W + "p"), content)
    _set_runs(holder, chr(int(code, 16)), look)
    if symbol:
        text = next(holder.iter(W + "t"))
        node = etree.Element(W + "sym")
        node.set(W + "font", font)
        node.set(W + "char", f"F0{int(code, 16) & 0xFF:02X}")
        text.getparent().replace(text, node)


def box_mark(found: Field, on: bool) -> tuple[str, str, bool]:
    box = found.element.find(f"{W}sdtPr/{W14}checkbox")
    sign = box.find(W14 + ("checkedState" if on else "uncheckedState"))
    code = sign.get(W14 + "val", "") if sign is not None else ""
    font = sign.get(W14 + "font", "") if sign is not None else ""
    code, font = code or ("2612" if on else "2610"), font or "MS Gothic"
    return code, font, font.lower() in _SYMBOL_FONTS


def box_look(found: Field, on: bool) -> tuple[Any, str, str, bool]:
    code, font, symbol = box_mark(found, on)
    content = found.element.find(W + "sdtContent")
    first = next(content.iter(W + "r"), None)
    look = first.find(W + "rPr") if first is not None else None
    look = deepcopy(look) if look is not None else etree.Element(W + "rPr")
    fonts = look.find(W + "rFonts")
    if fonts is None:
        fonts = etree.Element(W + "rFonts")
        style = look.find(W + "rStyle")
        look.insert(0 if style is None else 1, fonts)
    if not symbol:
        fonts.attrib.clear()
        fonts.attrib.update({W + name: font for name in _FONTS[:3]} | {W + "hint": "eastAsia"})
    return look, code, font, symbol


def _choice(found: Field, value: str, what: str) -> tuple[str, str]:
    """The words a list shows and what it stores for the choice named by either."""
    wanted = value.strip().casefold()
    for by in (0, 1) if found.control else (0,):
        for choice in found.choices:
            if choice[by].strip().casefold() == wanted:
                return choice
    if found.control and found.element.find(f"{W}sdtPr/{W}comboBox") is not None:
        return value.strip(), ""
    offered = " / ".join(words for words, _ in found.choices[:60])
    raise ValueError(f"{what} does not offer {value!r}. Its choices: {offered}")


def _day(found: Field, value: str, what: str) -> tuple[str, date]:
    try:
        day = date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError(f"{what}: value is a date as YYYY-MM-DD, not {value!r}") from exc
    settings = found.element.find(f"{W}sdtPr/{W}date")

    def said(name: str) -> str:
        node = settings.find(W + name)
        return str(node.get(W + "val", "")) if node is not None else ""

    look, language = said("dateFormat"), said("lid").lower()
    ours = said("calendar") in ("", "gregorian") and (
        not re.search("MMM|ddd", look) or language.startswith("en")
    )
    if not look or not ours:
        # Another language's month names or another calendar are not guessed at.
        return day.isoformat(), day
    return _formatted(day, look), day


def _formatted(day: date, look: str) -> str:
    """A date in Word's picture of one, such as `MMMM d, yyyy`; quoted words stand as they are."""
    month, name = _MONTHS[day.month - 1], _DAYS[day.weekday()]
    signs = {
        **{"yyyy": f"{day.year:04}", "yy": f"{day.year % 100:02}"},
        **{"MMMM": month, "MMM": month[:3], "MM": f"{day.month:02}", "M": str(day.month)},
        **{"dddd": name, "ddd": name[:3], "dd": f"{day.day:02}", "d": str(day.day)},
    }
    pattern = r"'([^']*)'|yyyy|yy|MMMM|MMM|MM|M|dddd|ddd|dd|d"
    return re.sub(pattern, lambda m: m[1] if m[1] is not None else signs[m[0]], look)


_CASES: dict[str, Callable[[str], str]] = {
    "UPPERCASE": str.upper,
    "LOWERCASE": str.lower,
    "FIRST CAPITAL": lambda words: words[:1].upper() + words[1:],
    "TITLE CASE": lambda words: re.sub(r"(?<!\S)\S", lambda m: m[0].upper(), words.lower()),
}


_NUMBER = re.compile(r"-?(\d+|\d{1,3}(,\d{3})+)(\.\d+)?")
# The pictures Word's own list offers, with any currency sign.
_PICTURE = re.compile(r"([^\w\s#.,;()%+'-]?)(#,##)?0(\.0+)?(%?)(;\(\1\2?0\3\))?")


def _pictured(begin: Any, value: str, what: str) -> str:
    """What an older text field shows for an answer: Word applies the field's format to it."""
    data = begin.find(f"{W}ffData/{W}textInput")

    def said(name: str) -> str:
        node = data.find(W + name) if data is not None else None
        return str(node.get(W + "val", "")) if node is not None else ""

    kind, picture = said("type"), said("format")
    if kind == "number":
        return _number(value, picture, what)
    if kind == "date" and picture:
        if re.search(r"[hHsS]|[aA][mM]/", re.sub(r"'[^']*'", "", picture)):
            raise ValueError(f"{what} shows a time, {picture!r}, which can't be filled here")
        try:
            return _formatted(date.fromisoformat(value.strip()), picture)
        except ValueError as exc:
            raise ValueError(f"{what}: value is a date as YYYY-MM-DD, not {value!r}") from exc
    return _CASES.get(picture.upper(), str)(value)


def _number(value: str, picture: str, what: str) -> str:
    if not picture:
        if not re.search(r"\d", value):
            raise ValueError(f"{what} takes a number, not {value!r}")
        return value
    if not (form := _PICTURE.fullmatch(picture)):
        raise ValueError(f"{what} shows numbers as {picture!r}, which can't be filled here")
    sign, thousands, decimals, percent, brackets = form.groups()
    if percent and not value.strip().endswith("%"):
        # Whether 0.5 means 50% or 0.5% is the person's to say.
        raise ValueError(f"{what} shows a percentage: give the value with its sign, such as 50%")
    plain = value.strip().removesuffix("%").replace(sign or " ", "").strip()
    if not _NUMBER.fullmatch(plain):
        raise ValueError(f"{what} takes a number such as 1234.5, not {value!r}")
    places = Decimal(1).scaleb(-len((decimals or ".")[1:]))
    number = Decimal(plain.replace(",", "")).quantize(places, ROUND_HALF_UP)
    # Word pads the places of `#` that have no digit with spaces, which an answer does not need.
    words = f"{sign}{abs(number):{',' if thousands else ''}f}{percent}"
    if number >= 0:
        return words
    return f"({words})" if brackets else f"-{words}"


def _set_result(begin: Any, words: str) -> None:
    parts = field_parts(begin)
    if parts.separate is None:
        # A field nobody filled yet can lack the mark its result follows.
        parts.separate = etree.Element(W + "fldChar")
        parts.separate.set(W + "fldCharType", "separate")
        parts.end.addprevious(parts.separate)
    text = _text(words)
    if parts.result:
        for node in text:
            parts.result[0].addprevious(node)
    else:
        for node in reversed(text):
            parts.separate.addnext(node)
    for node in parts.result:
        run = node.getparent()
        run.remove(node)
        if not any(child.tag != W + "rPr" for child in run):
            run.getparent().remove(run)
