"""Exact anchors for Word form fields in the main story, including fields in tables."""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
from itertools import islice
from typing import Any

from .editing import EditRefused
from .filling import _day, box_mark
from .forms import CHECK, DATE, LIST, Field, field_parts, iter_fields, local, result_text
from .inspection import MAX_TEXT, inspect_package
from .package import W14, W15, Package, W
from .walk import MC, paragraph_places

MAX_FIELDS = 100
FormValue = str | bool
_REVISIONS = {W + k for k in ("del", "ins", "moveTo", "moveFrom", "rPrChange", "pPrChange")}
_PLAIN = {W + k for k in ("t", "br", "cr", "tab", "noBreakHyphen", "softHyphen")}
_CONTROLS = {"text", "richText", "dropDownList", "comboBox", "date", "checkbox"}
_PROPERTIES = {
    W + name
    for name in (_CONTROLS - {"checkbox"})
    | {
        "rPr",
        "alias",
        "tag",
        "id",
        "lock",
        "placeholder",
        "showingPlcHdr",
        "label",
        "tabIndex",
    }
} | {W14 + "checkbox", W15 + "color", W15 + "appearance"}
_SWITCHES = {"1", "0", "true", "false", "on", "off"}


@dataclass(frozen=True)
class FormField:
    place: str
    name: str
    kind: str
    paragraph: int | None
    location: str | None
    value: FormValue | None
    prompt: bool
    choices: tuple[str, ...]
    reason: str | None


@dataclass(frozen=True)
class FormSnapshot:
    revision: str
    fields: tuple[FormField, ...]
    next_offset: int | None
    reason: str | None


def holder(field: Field) -> Any:
    content = field.element.find(W + "sdtContent")
    return next(content.iter(W + "p"), content)


def _plain(node: Any, *, checkbox: bool = False) -> bool:
    if len(node):
        return False
    if checkbox and node.tag == W + "sym":
        return set(node.attrib) == {W + "font", W + "char"}
    if node.tag == W + "t":
        return set(node.attrib) <= {"{http://www.w3.org/XML/1998/namespace}space"}
    return node.tag in _PLAIN and not node.attrib


def _mark(field: Field, on: bool) -> tuple[str, str] | None:
    code, font, symbol = box_mark(field, on)
    number = int(code, 16)
    if symbol:
        # A w:sym stores a font slot as F0xx. Truncating a Unicode character
        # to its low byte can select an unrelated mark in a symbol font.
        if number >> 8 not in (0, 0xF0) or (number & 0xFF) <= 0x20:
            return None
        return f"F0{number & 0xFF:02X}", font
    mark = chr(number)
    return (mark, "") if mark.isprintable() and not mark.isspace() else None


def _box_reason(field: Field, box: Any, parent: Any) -> str | None:
    # Word can ignore the w14 extension. The fallback glyph must tell the same story.
    tags = [n.tag for n in box]
    if len(set(tags)) != len(tags):
        return "Ambiguous check box state."
    for node in box:
        if node.tag == W14 + "checked":
            if node.get(W14 + "val", "1") not in _SWITCHES:
                return "Invalid check box state."
        elif node.tag in (W14 + "checkedState", W14 + "uncheckedState"):
            if not re.fullmatch("[0-9a-fA-F]{4}", node.get(W14 + "val", "")):
                return "Unsupported check box symbol."
        else:
            return "Unsupported check box property."
    current, other = _mark(field, field.checked), _mark(field, not field.checked)
    if current is None or other is None:
        return "Unsupported check box symbol."
    # Word's symbol font names are case insensitive. Both 00xx and F0xx
    # can refer to the same slot in the same font.
    if current[0] == other[0] and current[1].casefold() == other[1].casefold():
        return "Both check box states use the same symbol."
    marks = [n for run in parent.iterfind(W + "r") for n in run if n.tag != W + "rPr"]
    if len(marks) != 1:
        return "Expected a single displayed check box symbol."
    mark = marks[0]
    character, font = current
    if font:
        if (
            mark.tag == W + "sym"
            and mark.get(W + "font") == font
            and mark.get(W + "char", "").upper() == character
        ):
            return None
    elif mark.tag == W + "t" and mark.text == character:
        return None
    return "The displayed symbol disagrees with the check box state."


def _date_format(picture: str, language: str) -> str | None:
    if not picture:
        return None
    tokens = re.sub(r"'[^']*'", "", picture)
    if (
        not re.search("[yMd]", tokens)
        or re.search(r"[a-zA-Z'\\]", re.sub(r"yyyy|yy|M{1,4}|d{1,4}", "", tokens))
        or re.search(r"y{5}|M{5}|d{5}", tokens)
        or (re.search("MMM|ddd", tokens) and not language.lower().startswith("en"))
    ):
        return "Unsupported Word date format or language."
    return None


def legacy_date_pattern(picture: str) -> str | None:
    # A legacy text field has no fullDate. Recover the whole day from its
    # display alone. In a pattern like yyyyMd, 2027113 has two readings.
    if _date_format(picture, ""):
        return None
    formats = {"yyyy": "%Y", "MM": "%m", "M": "%m", "dd": "%d", "d": "%d"}
    parts = re.split(r"('[^']*'|y+|M+|d+)", picture or "yyyy-MM-dd")
    fields = [p for p in parts[1::2] if not p.startswith("'")]
    if len(fields) != 3 or {formats.get(p) for p in fields} != {"%Y", "%m", "%d"}:
        return None
    if "M" in fields and "d" in fields:
        plain = re.sub(r"'[^']*'|[0-9]", "", picture)
        if "Md" in plain or "dM" in plain:
            return None
    return "".join(formats.get(p, p.strip("'").replace("%", "%%")) for p in parts)


def _control_reason(field: Field) -> str | None:
    props = field.element.find(W + "sdtPr")
    keys = [local(item) for item in props]
    if len(set(keys)) != len(keys) or len(_CONTROLS.intersection(keys)) > 1:
        return "Ambiguous content control properties."
    if "temporary" in keys:
        return "Word removes this temporary control when it is edited."
    if any(node.tag not in _PROPERTIES for node in props):
        return "Unsupported content control property."
    content = field.element.find(W + "sdtContent")
    parent = holder(field)
    if parent is not content and list(content) != [parent]:
        return "Only one paragraph per form answer is supported."
    runs = parent.findall(W + "r")
    if len(runs) > 1 or any(node.tag not in {W + "pPr", W + "r"} for node in parent):
        return "The answer contains several runs, marks or other content."
    if runs and any(
        n.tag != W + "rPr" and not _plain(n, checkbox=field.kind == CHECK) for n in runs[0]
    ):
        return "The answer contains unsupported objects or formatting."
    if field.kind == CHECK:
        if "showingPlcHdr" in keys:
            return "Ambiguous check box state."
        return _box_reason(field, props.find(W14 + "checkbox"), parent)
    if field.kind == DATE:
        settings = props.find(W + "date")
        calendar = settings.find(W + "calendar")
        if calendar is not None and calendar.get(W + "val") != "gregorian":
            return "Only Gregorian date fields are supported."
        picture = settings.find(W + "dateFormat")
        language = settings.find(W + "lid")
        if picture is not None:
            if reason := _date_format(
                picture.get(W + "val", ""),
                language.get(W + "val", "") if language is not None else "",
            ):
                return reason
        stored = settings.get(W + "fullDate")
        if stored and not field.prompt:
            try:
                shown, _ = _day(field, stored[:10], field.said)
            except ValueError:
                return "Invalid stored date."
            if shown != field.text:
                return "The displayed answer disagrees with the stored date."
    if field.kind == LIST and not field.prompt:
        menu = next(props.iter(W + "dropDownList", W + "comboBox"))
        stored = menu.get(W + "lastValue")
        if stored and dict(field.choices).get(field.text) != stored:
            return "The displayed answer disagrees with the stored list value."
    return None


def _legacy_reason(field: Field) -> str | None:
    data = field.element.find(W + "ffData")
    types = [item for item in data if item.tag in {W + "checkBox", W + "ddList", W + "textInput"}]
    if (
        len(types) != 1
        or len(field.element.findall(W + "ffData")) != 1
        or len({node.tag for node in data}) != len(data)
    ):
        return "Ambiguous legacy form field."
    if any(data.find(W + name) is not None for name in ("entryMacro", "exitMacro")):
        return "This field runs a macro."
    given = data.find(W + "textInput")
    if given is not None:
        kind = given.find(W + "type")
        picture = given.find(W + "format")
        if kind is not None and kind.get(W + "val") not in ("regular", "date", "number"):
            return "Unsupported legacy text type."
        if kind is not None and kind.get(W + "val") == "date" and picture is not None:
            if legacy_date_pattern(picture.get(W + "val", "")) is None:
                return "Unsupported legacy date format. A complete numeric date is required."
    parts = field_parts(field.element)
    if parts.end is None or len({n.getparent() for n in parts.result}) > 1:
        return "The field result spans multiple runs or paragraphs."
    if any(not _plain(node) for node in parts.result) or (field.kind == CHECK and parts.result):
        return "Unsupported legacy form result."
    if field.kind == LIST and parts.result and result_text(parts.result) != field.text:
        return "The displayed answer disagrees with the legacy list index."
    if any(
        node is not None and node.get(W + "fldLock", "0") not in ("0", "false", "off")
        for node in (parts.begin, parts.separate, parts.end)
    ):
        return "The legacy field is locked."
    # ffData alone does not prove that Word will treat the instruction as a form.
    instructions: list[str] = []
    paragraph = next(parts.begin.iterancestors(W + "p"))
    inside = False
    for run in paragraph.iter(W + "r"):
        for node in run:
            if node is parts.begin:
                inside = True
            if not inside or node.tag == W + "rPr":
                continue
            if run.getparent() is not paragraph:
                return "The field is inside another object."
            if node is parts.end:
                code = {CHECK: "FORMCHECKBOX", LIST: "FORMDROPDOWN"}.get(field.kind, "FORMTEXT")
                instruction = " ".join("".join(instructions).upper().split())
                if instruction not in (code, code + r" \* MERGEFORMAT"):
                    return "The field instruction does not match its type."
                return None
            if node.tag == W + "instrText":
                instructions.append(node.text or "")
            elif node not in (parts.begin, parts.separate) and node not in parts.result:
                return "Ambiguous legacy field boundaries."
    return "Incomplete legacy field."


def _reason(field: Field, paragraph: Any, location: str | None, nested: bool) -> str | None:
    if field.locked:
        return field.locked
    for control in (field.element, *field.element.iterancestors(W + "sdt")):
        if control.tag == W + "sdt":
            for lock in control.iterfind(f"{W}sdtPr/{W}lock"):
                if lock.get(W + "val") != "unlocked":
                    return "The control or an enclosing control is locked."
    if not location or nested:
        return "The field is hidden or belongs to another field."
    if (
        any(
            p.tag in _REVISIONS | {MC + "AlternateContent", W + "fldSimple", W + "hyperlink"}
            for p in field.element.iterancestors()
        )
        or next(paragraph.iter(*_REVISIONS), None) is not None
    ):
        return "Revisions, alternate content or a containing field or link are unsupported."
    if field.kind == LIST:
        labels = {label.strip().casefold() for label, _ in field.choices}
        if not labels or len(labels) != len(field.choices) or "" in labels:
            return "Missing or ambiguous list choices."
        values = [value for _, value in field.choices if value]
        if len(values) != len(set(values)):
            return "Ambiguous stored list values."
    return _control_reason(field) if field.control else _legacy_reason(field)


def _anchors(package: Package) -> Iterator[tuple[Field, FormField]]:
    root = package.document
    body = root.find(W + "body")
    indexes = {p: n for n, p in enumerate(root.iter(W + "p"), 1)}
    places = {p: place for place, p in paragraph_places(body)}
    # A control inside a computed field could be replaced on the next field update.
    nested = set()
    level = 0
    for item in body.iter(W + "fldChar", W + "sdt"):
        if level:
            nested.add(item)
        kind = item.get(W + "fldCharType")
        if kind == "begin":
            level += 1
        elif kind == "end":
            level = max(level - 1, 0)
    for field in iter_fields(body, exact=True):
        paragraph = next(field.element.iterancestors(W + "p"), None)
        if paragraph is None:
            paragraph = next(field.element.iter(W + "p"), None)
        location = places.get(paragraph)
        reason = _reason(field, paragraph, location, field.element in nested)
        value: FormValue = field.checked if field.kind == CHECK else field.text
        labels = tuple(label for label, _ in field.choices)
        item = FormField(
            field.id,
            field.name,
            field.kind,
            indexes.get(paragraph),
            location,
            value,
            field.prompt,
            labels,
            reason,
        )
        if _size(item) > MAX_TEXT:
            item = FormField(
                field.id,
                "",
                field.kind,
                indexes.get(paragraph),
                location,
                None,
                field.prompt,
                (),
                f"Field exceeds {MAX_TEXT} characters. No partial anchor returned.",
            )
        yield field, item


def form_fields(package: Package) -> dict[str, tuple[Field, FormField]]:
    return {field.id: (field, item) for field, item in _anchors(package)}


def _size(item: FormField) -> int:
    return (
        len(item.name)
        + (len(item.value) if isinstance(item.value, str) else 0)
        + sum(len(label) for label in item.choices)
    )


def inspect_form(data: bytes, *, offset: int = 0, limit: int = MAX_FIELDS) -> FormSnapshot:
    """Return one bounded page of body form fields and the complete package revision."""
    if type(offset) is not int or not 0 <= offset <= sys.maxsize:
        raise EditRefused("Expected a non-negative field offset.")
    if type(limit) is not int or not 1 <= limit <= MAX_FIELDS:
        raise EditRefused(f"Expected a field limit from 1 to {MAX_FIELDS}.")
    package, reason = inspect_package(data)
    page: list[FormField] = []
    remaining = MAX_TEXT
    next_offset = None
    for _, item in islice(_anchors(package), offset, None):
        if len(page) == limit or _size(item) > remaining:
            next_offset = offset + len(page)
            break
        page.append(item)
        remaining -= _size(item)
    return FormSnapshot(sha256(data).hexdigest(), tuple(page), next_offset, reason)
