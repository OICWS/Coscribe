"""Check answer storage and compare everything outside the permitted Word field slots."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from lxml import etree

from .editing import EditRefused
from .fields import _xml
from .filling import Form, _text, box_look
from .form_inspection import FormValue, form_fields, holder
from .forms import CHECK, DATE, LIST, Field, field_parts
from .package import W14, Package, W, serialized


@dataclass(frozen=True)
class Answer:
    value: FormValue
    stored: str | None = None


def _require(condition: bool, field: Field) -> None:
    if not condition:
        raise EditRefused(f"Unexpected saved value or formatting at {field.said}.")


def _state(field: Field, original: Any, saved: Any, name: str, namespace: str, value: str) -> None:
    """Ignore just the switch or index that Word uses to store this answer."""
    index = None
    for parent in (original, saved):
        nodes = parent.findall(namespace + name)
        _require(len(nodes) <= 1, field)
        if not nodes:
            _require(parent is original, field)
            continue
        node = nodes[0]
        _require(not len(node) and not node.text and set(node.attrib) <= {namespace + "val"}, field)
        if parent is original:
            index = parent.index(node)
        else:
            _require(node.get(namespace + "val") == value, field)
            if index is None:
                index = len(parent) - 1 if parent.tag == W + "checkBox" else 0
            _require(parent.index(node) == index, field)
        parent.remove(node)


def _control(form: Form, old: Field, new: Field, expected: Answer) -> None:
    before = old.element.find(W + "sdtPr")
    after = new.element.find(W + "sdtPr")
    original = holder(old).find(W + "r")
    run = holder(new).find(W + "r")
    _require(run is not None, old)
    _require(len(run.findall(W + "rPr")) <= 1 and not (run.text or "").strip(), old)
    _require(dict(run.attrib) == (dict(original.attrib) if original is not None else {}), old)
    _require(run.tail == (original.tail if original is not None else None), old)
    contents = [n for n in run if n.tag != W + "rPr"]
    if old.kind == CHECK:
        on = bool(expected.value)
        look, code, font, symbol = box_look(old, on)
        _state(
            old,
            before.find(W14 + "checkbox"),
            after.find(W14 + "checkbox"),
            "checked",
            W14,
            "1" if on else "0",
        )
        _require(len(contents) == 1, old)
        sign = contents[0]
        if symbol:
            _require(
                sign.tag == W + "sym"
                and sign.get(W + "font") == font
                and sign.get(W + "char") == f"F0{int(code, 16) & 0xFF:02X}",
                old,
            )
        else:
            _require(sign.tag == W + "t" and sign.text == chr(int(code, 16)), old)
    else:
        look = form.answer_look(old)
        _require(after.find(W + "showingPlcHdr") is None, old)
        for prompt in before.findall(W + "showingPlcHdr"):
            before.remove(prompt)
        if old.kind in (DATE, LIST):
            key = W + ("fullDate" if old.kind == DATE else "lastValue")
            for kind in ("date", "dropDownList", "comboBox"):
                node = before.find(W + kind)
                if node is not None:
                    node.attrib.pop(key, None)
                    value = after.find(W + kind).attrib.pop(key, None)
                    _require(value == (expected.stored or None), old)
        _require(list(map(_xml, contents)) == list(map(_xml, _text(str(expected.value)))), old)
    saved_look = run.find(W + "rPr")
    _require(
        (_xml(saved_look) if saved_look is not None else None)
        == (_xml(look) if len(look) else None),
        old,
    )
    if original is not None:
        holder(old).remove(original)
    holder(new).remove(run)


def _legacy(old: Field, new: Field, expected: Answer) -> None:
    if old.kind in (CHECK, LIST):
        box = old.kind == CHECK
        path = f"{W}ffData/{W}" + ("checkBox" if box else "ddList")
        _state(
            old,
            old.element.find(path),
            new.element.find(path),
            "checked" if box else "result",
            W,
            str(int(bool(expected.value))) if box else str(expected.stored),
        )
        if box:
            return
    first, second = field_parts(old.element), field_parts(new.element)
    if old.kind == LIST and not first.result:
        _require(not second.result, old)
        return
    _require(list(map(_xml, second.result)) == list(map(_xml, _text(str(expected.value)))), old)
    # Keep the exact position of an existing result. Otherwise moving a value to
    # an empty, differently formatted run could disappear from the comparison.
    if first.result:
        for parts in (first, second):
            parts.result[0].addprevious(etree.Comment("answer"))
    else:
        _require(second.result[0].getprevious() is second.separate, old)
    for parts in (first, second):
        for node in parts.result:
            node.getparent().remove(node)
    if first.separate is None:
        added = second.separate
        _require(
            added is not None
            and added.getnext() is second.end
            and dict(added.attrib) == {W + "fldCharType": "separate"}
            and not len(added),
            old,
        )
        added.getparent().remove(added)


def check_answers(
    original: Package, saved: Package, prompts: set[str], answers: dict[str, Answer]
) -> list[str]:
    """Remove only checked answer data from disposable parses. Compare the rest verbatim."""
    source = form_fields(original)
    result = form_fields(saved)
    if source.keys() != result.keys():
        raise EditRefused("The set of form fields changed.")
    form = Form(original.document, prompts, selected=[field for field, _ in source.values()])
    names = []
    for place, answer in answers.items():
        old, anchor = source[place]
        new, item = result[place]
        _require(
            not item.reason
            and item.value == answer.value
            and item.value != anchor.value
            and item.name == anchor.name
            and item.kind == anchor.kind
            and item.paragraph == anchor.paragraph
            and item.location == anchor.location
            and old.control == new.control,
            old,
        )
        if old.control:
            _control(form, old, new, answer)
        else:
            _legacy(old, new, answer)
        names.append(old.said)
    if serialized(original.document.getroottree()) != serialized(saved.document.getroottree()):
        raise EditRefused("Collateral changes outside the requested Word form answers.")
    return names
