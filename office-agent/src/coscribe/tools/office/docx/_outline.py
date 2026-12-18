"""List and quote paragraphs supplied by the Doc export (decision 0025)."""

from __future__ import annotations

import json
import re
from contextlib import suppress
from dataclasses import replace
from typing import Any

from ..markdown_blocks import Block
from ._markers import _make, _put
from ._xml import _add_inline_runs

_ITEM = re.compile(r'§(bullet|number|quote|indent):(\d{1,3}):(\d+\.\d+):(?:h([1-6]))?(".*")§')


def _numbering(document: Any, ordered: bool) -> int:
    """Define Word's nine native levels. Each source list gets its own counter."""
    from docx.oxml.ns import qn

    numbering = document.part.numbering_part.element
    ids = [int(n.get(qn("w:abstractNumId"))) for n in numbering.findall(qn("w:abstractNum"))]
    ident = max(ids, default=-1) + 1
    abstract = _make("w:abstractNum", abstractNumId=str(ident))
    abstract.append(_make("w:multiLevelType", val="multilevel"))
    for level in range(9):
        item = _make("w:lvl", ilvl=str(level))
        item.append(_make("w:start", val="1"))
        item.append(_make("w:numFmt", val="decimal" if ordered else "bullet"))
        item.append(_make("w:lvlText", val=f"%{level + 1}." if ordered else "•"))
        abstract.append(item)
    numbering.insert_element_before(abstract, "w:num", "w:numIdMacAtCleanup")
    return int(numbering.add_num(ident).numId)


def outline_block(document: Any, block: Block, counters: dict[str, int]) -> Block | None:
    """Return the block for the writer, or None if already emitted with its nesting."""
    if block.kind != "paragraph":
        return block
    if heading := re.fullmatch(r'§heading:([4-6]):(".*")§', block.text):
        with suppress(ValueError):  # An invalid marker is literal text.
            title = json.loads(heading[2])
            return replace(block, kind="heading", level=int(heading[1]), text=title)
    match = _ITEM.fullmatch(block.text)
    if not match:
        return block
    kind, depth, group, level, encoded = match.groups()
    try:
        body = json.loads(encoded)
    except ValueError:
        return block
    paragraph = document.add_heading("", level=int(level)) if level else document.add_paragraph()
    indent = {"left": str(360 * int(depth))}
    if kind in ("bullet", "number"):
        if not level:
            paragraph.style = "List Number" if kind == "number" else "List Bullet"
        if group not in counters:
            counters[group] = _numbering(document, kind == "number")
        num = paragraph._p.get_or_add_pPr().get_or_add_numPr()
        num.get_or_add_ilvl().val = min(8, int(depth) - 1)
        num.get_or_add_numId().val = counters[group]
        indent["hanging"] = "360"
    elif kind == "quote" and not level:
        paragraph.style = "Quote"
    _put(paragraph._p.get_or_add_pPr(), _make("w:ind", **indent))
    _add_inline_runs(paragraph, body.replace("\n", "\r"))
    return None
