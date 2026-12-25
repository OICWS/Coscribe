"""The places of a Word form that a person fills in: check boxes and other content controls, the
older form fields, and empty table cells, each with the address `_fill.py` fills it by. The
markdown of a read shows none of them, so `marked_copy` writes the addresses into a copy."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from io import BytesIO
from typing import Any
from zipfile import ZIP_STORED, ZipFile

from coscribe_docx import Cell, Table, blocks, read_paragraph
from coscribe_docx.package import W14, Package, W
from coscribe_docx.walk import MC, Block
from lxml import etree

CHECK, LIST, DATE, TEXT = "check box", "list", "date", "text field"
# What Word fills itself, or a frame around other places.
_NOT_FILLED = {
    *("picture", "docPartObj", "docPartList", "citation", "bibliography", "equation", "group"),
    *("repeatingSection", "repeatingSectionItem", "webExtension", "entityPicker"),
}
PLAIN = {
    W + name
    for name in ("rPr t tab ptab br cr noBreakHyphen softHyphen lastRenderedPageBreak".split())
}
MARKS = {
    W + name
    for name in (
        "pPr bookmarkStart bookmarkEnd commentRangeStart commentRangeEnd permStart permEnd "
        "proofErr".split()
    )
}
_ON = {"1", "true", "on"}
_CHOICES_SHOWN = 12


def local(node: Any) -> str:
    return str(node.tag).rpartition("}")[2]


def is_on(node: Any, attribute: str = W + "val") -> bool:
    """A switch of Word's: on when it is there and does not say off."""
    return node is not None and node.get(attribute, "1") in _ON


@dataclass(eq=False)
class Field:
    id: str
    kind: str
    element: Any
    """The `w:sdt`, or the `w:fldChar` that begins an older form field."""
    name: str
    prompt: bool
    """It shows a prompt, or nothing, and no answer yet."""
    text: str
    checked: bool = False
    choices: list[tuple[str, str]] = field(default_factory=list)
    """What a list offers: the words shown and the value stored."""
    locked: str = ""
    """Why Word itself would not let a person fill it."""

    @property
    def control(self) -> bool:
        return bool(self.element.tag == W + "sdt")

    @property
    def said(self) -> str:
        return f"{self.id} ({self.kind}{f', {self.name!r}' if self.name else ''})"


@dataclass(eq=False)
class FieldParts:
    """An older form field between its marks, in the one paragraph that holds it."""

    begin: Any
    separate: Any = None
    end: Any = None
    result: list[Any] = field(default_factory=list)
    """What its runs hold after `separate`, without the runs' formatting."""


def field_parts(begin: Any) -> FieldParts:
    parts = FieldParts(begin)
    paragraph = next(begin.iterancestors(W + "p"))
    inside = False
    for node in (child for run in paragraph.iter(W + "r") for child in run):
        if node is begin:
            inside = True
        elif not inside or node.tag == W + "rPr":
            continue
        elif node.tag == W + "fldChar" and node.get(W + "fldCharType") == "end":
            parts.end = node
            break
        elif node.tag == W + "fldChar" and node.get(W + "fldCharType") == "separate":
            parts.separate = node
        elif node.tag == W + "fldChar":
            break
        elif parts.separate is not None:
            parts.result.append(node)
    return parts


def more_than_text(parent: Any) -> list[Any]:
    """What it holds besides text, by name: a new answer would throw it away."""
    found = []
    for child in parent:
        if child.tag == W + "r":
            found += [local(node) for node in child if node.tag not in PLAIN]
        elif child.tag == W + "hyperlink":
            found += more_than_text(child)
        elif child.tag == W + "sdt":
            found.append("content control")
        elif child.tag not in MARKS:
            found.append(local(child))
    return found


def _shown(content: Any) -> str:
    """The words of a control's content: of its paragraphs, or of the runs it holds itself."""
    if content is None:
        return ""
    paragraphs = list(content.iter(W + "p"))
    return "\n".join(read_paragraph(p).text for p in paragraphs or [content]).strip()


def _is_place(content: Any) -> bool:
    """Whether it holds one answer, rather than other places, a table or several cells."""
    if content is None:
        return False
    cells = 0
    for node in content.iter(W + "sdt", W + "tbl", W + "tr", W + "ffData", W + "tc"):
        cells += node.tag == W + "tc"
        if node.tag != W + "tc" or cells > 1:
            return False
    return True


def _value(properties: Any, name: str) -> str:
    node = properties.find(W + name)
    return str(node.get(W + "val", "")) if node is not None else ""


def _control(sdt: Any) -> Field | None:
    properties, content = sdt.find(W + "sdtPr"), sdt.find(W + "sdtContent")
    if properties is None or not _is_place(content):
        return None
    kinds = {local(node): node for node in properties}
    if kinds.keys() & _NOT_FILLED:
        return None
    name = _value(properties, "alias") or _value(properties, "tag")
    prompt = is_on(kinds.get("showingPlcHdr"))
    text = _shown(content)
    if name.startswith("goog_rdk") and not (prompt and text):
        # Google Docs wraps plain words in a control when it saves a Word file.
        return None
    box = properties.find(W14 + "checkbox")
    holders = list(content.iter(W + "p")) or [content]
    if box is None and not text and any(more_than_text(holder) for holder in holders):
        return None  # A picture or an equation is an answer, though not one of words.
    found = Field("", TEXT, sdt, name, prompt or not text, text)
    if box is not None:
        found.kind, found.prompt = CHECK, False
        checked = box.find(W14 + "checked")
        found.checked = is_on(checked, W14 + "val")
    elif chooser := kinds.keys() & {"dropDownList", "comboBox"}:
        found.kind = LIST
        for item in kinds[chooser.pop()].iterfind(W + "listItem"):
            value = item.get(W + "value", "")
            if shown := item.get(W + "displayText") or value:
                # The first item often only repeats the prompt.
                if not (prompt and shown == text):
                    found.choices.append((shown, value))
    elif "date" in kinds:
        found.kind = DATE
    return found


def _older(begin: Any) -> Field | None:
    data = begin.find(W + "ffData")
    parts = field_parts(begin)
    if data is None:
        return None
    found = Field("", TEXT, begin, _value(data, "name"), False, "")
    if parts.end is None:
        found.locked = "it does not end in its own paragraph"
    if not is_on(data.find(W + "enabled")) and data.find(W + "enabled") is not None:
        found.locked = "the form's author switched it off"
    if (box := data.find(W + "checkBox")) is not None:
        found.kind = CHECK
        state = box.find(W + "checked")
        found.checked = is_on(state if state is not None else box.find(W + "default"))
    elif (choices := data.find(W + "ddList")) is not None:
        found.kind = LIST
        entries = [entry.get(W + "val", "") for entry in choices.iterfind(W + "listEntry")]
        found.choices = [(entry, str(at)) for at, entry in enumerate(entries)]
        # Until somebody chooses, it shows its default or else its first entry.
        found.prompt = choices.find(W + "result") is None
        chosen = int(_value(choices, "result") or _value(choices, "default") or 0)
        found.text = entries[chosen] if chosen < len(entries) else ""
    else:
        given = data.find(W + "textInput")
        given = given if given is not None else data
        shown = read_paragraph(next(begin.iterancestors(W + "p"))).characters
        found.text = "".join(c.text for c in shown if c.element in parts.result)
        found.prompt = found.text.strip() in ("", _value(given, "default").strip()) and all(
            node.tag in PLAIN for node in parts.result
        )
        if _value(given, "type") in ("calculated", "currentDate", "currentTime"):
            found.locked = "Word works out its value"
    return found


def fields(root: Any) -> list[Field]:
    """Every field of the story in order, `f1` first. One in a text box counts once, though the
    file keeps the box a second time for older programs."""
    found: list[Field] = []
    for element in root.iter(W + "sdt", W + "fldChar"):
        if element.tag == W + "fldChar" and element.get(W + "fldCharType") != "begin":
            continue
        around = {node.tag for node in element.iterancestors()}
        if around & {MC + "Fallback", W + "del", W + "moveFrom"}:
            continue
        place = _control(element) if element.tag == W + "sdt" else _older(element)
        if place is not None:
            place.id = f"f{len(found) + 1}"
            place.locked = place.locked or locked_by_control(element)
            found.append(place)
    return found


def twin(found: Field) -> Field | None:
    """The same field in the copy of its text box that the file keeps for older programs."""
    alternate = next(found.element.iterancestors(MC + "AlternateContent"), None)
    if alternate is None or (fallback := alternate.find(MC + "Fallback")) is None:
        return None
    tag = found.element.tag
    choice = next(found.element.iterancestors(MC + "Choice"))
    ours, theirs = list(choice.iter(tag)), list(fallback.iter(tag))
    if len(ours) != len(theirs):
        return None
    return replace(found, element=theirs[ours.index(found.element)])


def locked_by_control(element: Any) -> str:
    """Why a content control, this one or one around it, keeps its content from changing."""
    for control in (element, *element.iterancestors(W + "sdt")):
        properties = control.find(W + "sdtPr") if control.tag == W + "sdt" else None
        if properties is None:
            continue
        if any(local(node) == "dataBinding" for node in properties):
            # Also around it: Word builds a whole repeating section again from the data.
            return (
                "it shows a value kept in the file's own data, which Word would put back over "
                "the text"
            )
        group = control is not element and properties.find(W + "group") is not None
        if group and element.tag == W + "sdt":
            continue  # What stays open in a group is its controls, whatever its own lock says.
        if group or _value(properties, "lock") in ("contentLocked", "sdtContentLocked"):
            name = _value(properties, "alias") or _value(properties, "tag")
            if control is element:
                return "its content is locked"
            return f"it is in a locked content control{f' ({name!r})' if name else ''}"
    return ""


@dataclass(eq=False)
class Place:
    """A table cell, by its address in the document's body."""

    id: str
    cell: Cell

    @property
    def empty(self) -> bool:
        """Nothing in it, not even a picture, a field or a control."""
        tags = {node.tag for node in self.cell.element.iter()}
        return not self.cell.text.strip() and not tags & _FILLS


_FILLS = {
    MC + "AlternateContent",
    *(W + n for n in ("tbl", "sdt", "fldChar", "fldSimple", "drawing", "pict", "object", "sym")),
    *(W + n for n in ("ins", "del", "footnoteReference", "endnoteReference", "altChunk")),
}


def tables(story: Iterable[Block], way: str = "") -> Iterator[tuple[str, list[Place]]]:
    """Each table with the places of its cells, also a table inside a cell."""
    number = 0
    for block in story:
        if not isinstance(block, Table):
            continue
        number += 1
        table = f"{way}t{number}"
        places = [
            Place(f"{table}.r{at}.c{cell.column}", cell)
            for at, row in enumerate(block.rows, 1)
            for cell in row
        ]
        yield table, places
        for place in places:
            yield from tables(place.cell.blocks, f"{place.id}.")


def _is_blank_form(places: list[Place]) -> bool:
    """Whether a table waits to be filled in. A few holes in a table of data say nothing."""
    return 4 * sum(place.empty for place in places) >= len(places)


def _run(text: str) -> Any:
    run = etree.Element(W + "r")
    node = etree.SubElement(run, W + "t")
    node.text = text
    node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return run


def _mark(found: Field) -> str:
    said = found.id + " locked" * bool(found.locked)
    if found.kind == CHECK:
        return f"{'☒' if found.checked else '☐'}[{said}]"
    if found.kind != TEXT:
        said += f" {found.kind}"
    if found.prompt:
        said += f" prompt: {found.text.strip()}" if found.text.strip() else " empty"
    if found.choices:
        shown = [words for words, _ in found.choices[:_CHOICES_SHOWN]]
        more = len(found.choices) - len(shown)
        said += f"; choices: {' / '.join(shown)}" + (f" / {more} more" if more else "")
    # An older list keeps only the number of its choice, so nothing else shows the words.
    unseen = found.kind == LIST and not found.control and not found.prompt
    return f"{found.text if unseen else ''}[{said}]"


def _write_mark(found: Field) -> None:
    mark = _run(_mark(found))
    if not found.control:
        parts = field_parts(found.element)
        if found.prompt or found.kind != TEXT:
            for node in parts.result:
                node.getparent().remove(node)
        after = parts.end if parts.end is not None else found.element
        after.getparent().addnext(mark)
        return
    content = found.element.find(W + "sdtContent")
    if found.kind == CHECK:
        # A program that knows the control draws its own box, which markdown leaves out.
        properties = found.element.find(W + "sdtPr")
        properties.remove(properties.find(W14 + "checkbox"))
    replaced = found.kind == CHECK or found.prompt
    # After an answer of several paragraphs, in place of a prompt.
    holder = ([*content.iter(W + "p")] or [content])[0 if replaced else -1]
    if replaced:
        for run in list(content.iter(W + "r")):
            run.getparent().remove(run)
    holder.append(mark)


def marked_copy(data: bytes) -> tuple[bytes, str]:
    """The file with each place's address written into its text, and what to say of them. The
    file as it is, and nothing to say, when it holds no place to fill in."""
    package = Package(data)
    body = package.document.find(W + "body")
    found = fields(body)
    open_cells = [
        place
        for _, places in tables(blocks(body))
        if _is_blank_form(places)
        for place in places
        if place.empty
    ]
    elsewhere = sum(len(fields(story)) for name, story in package.stories() if name != package.main)
    if not found and not open_cells:
        return data, ""
    for place in open_cells:
        next(place.cell.element.iter(W + "p")).append(_run(f"[{place.id}]"))
    # A read shows the copy of a text box that is kept for older programs.
    for one in [*found, *filter(None, map(twin, found))]:
        _write_mark(one)
    said = []
    if found:
        said.append("[f1] is a form field, with ☐ or ☒ a check box")
    if open_cells:
        said.append("[t1.r2.c3] is an empty table cell (table 1, row 2, column 3)")
    first = found[0] if found else None
    example = "checked" if first is not None and first.kind == CHECK else "..."
    place_id = first.id if first is not None else open_cells[0].id
    note = (
        f"\n\nThis document has places to fill in: {'; '.join(said)}. The marks in brackets are "
        "not in the file. Fill all of them in one call, not with a script: "
        'EditDocumentStructure(path, operations=[{"op": "fill", "place": '
        f'"{place_id}", "value": "{example}"}}, ...]). An empty line is filled with "after": "<the '
        'paragraph above it>" in place of "place".'
    )
    if elsewhere:
        note += f" {elsewhere} more fields are in a header, footer or note, where fill can't reach."
    return _with_document(data, package), note


def _with_document(data: bytes, package: Package) -> bytes:
    out = BytesIO()
    with ZipFile(BytesIO(data)) as old, ZipFile(out, "w", ZIP_STORED) as new:
        for name in old.namelist():
            marked = name == package.main
            new.writestr(name, etree.tostring(package.document) if marked else old.read(name))
    return out.getvalue()
