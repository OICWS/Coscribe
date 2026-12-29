"""An anonymous shape gets a persistent name on its first panel edit."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from lxml import etree

from .svg_objects import Changed
from .svg_text import parse

_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_ACTIONS = ("data-build-ins",)


def _names(slide: Any, edited: Changed, build: Callable[[str], Any]) -> dict[tuple[int, str], str]:
    # The numbered shapes tell us which names to propose. This separate
    # measurement has no effects. The two proof builds still need every one.
    probe = parse(edited.labelled)
    for field in _ACTIONS:
        probe.attrib.pop(field, None)
    labelled = build(etree.tostring(probe, encoding="unicode"))
    names = {change.key for change in edited.changes}
    before = {int(n.get("id")): n.get("name") for n in slide.element.iter(_P + "cNvPr")}
    changed = {}
    for node in labelled.element.iter(_P + "cNvPr"):
        number, name = int(node.get("id")), node.get("name")
        if name in names and number in before and before[number] != name:
            changed[number, before[number]] = name
    return changed


def _rename(source: str, names: dict[tuple[int, str], str]) -> str:
    root = parse(source)
    for field in _ACTIONS:
        if field not in root.attrib:
            continue
        actions = json.loads(root.attrib[field])
        for entry in actions:
            target = entry["shape"], entry["name"]
            if target in names:
                entry["name"] = names[target]
        root.set(field, json.dumps(actions, ensure_ascii=False, separators=(",", ":")))
    result: str = etree.tostring(root, encoding="unicode")
    return result


def bind(slide: Any, edited: Changed, build: Callable[[str], Any]) -> Changed:
    if not any(field in edited.labelled for field in _ACTIONS) or not any(
        change.key.startswith("obj-") for change in edited.changes
    ):
        return edited
    names = _names(slide, edited, build)
    if not names:
        return edited
    return replace(edited, labelled=_rename(edited.labelled, names), svg=_rename(edited.svg, names))
