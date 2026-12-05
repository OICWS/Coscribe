"""What a document's markdown leaves out: equations, SmartArt, charts and drawn shapes have no
markdown, so a read that shows none of them would let the model believe they are not there."""

from __future__ import annotations

from typing import Any

_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_DGM = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}"
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_WPS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
_WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_PIC = "{http://schemas.openxmlformats.org/drawingml/2006/picture}"


def _total(root: Any, tag: str) -> int:
    return sum(1 for _ in root.iter(tag))


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def unshown_objects(document: Any) -> str:
    """A note naming the objects the markdown above it cannot show, and where editing a picture,
    shape, equation or SmartArt is explained; "" for a document with none."""
    body = document.element.body
    equations = [
        e
        for e in body.iter(_M + "oMath")
        if not any(a.tag == _M + "oMath" for a in e.iterancestors())
    ]
    parts = []
    if equations:
        texts = ["".join(t.text or "" for t in e.iter(_M + "t")) for e in equations[:5]]
        shown = ", ".join(f'"{t}"' for t in texts if t)
        named = _count(len(equations), "equation", "equations")
        parts.append(named + (f" ({shown})" if shown else ""))
    for tag, one, many in (
        (_DGM + "relIds", "SmartArt graphic", "SmartArt graphics"),
        (_C + "chart", "chart", "charts"),
        (_WPS + "wsp", "drawn shape or text box", "drawn shapes or text boxes"),
    ):
        n = _total(body, tag)
        if n:
            parts.append(_count(n, one, many))
    floating = sum(1 for a in body.iter(_WP + "anchor") if _total(a, _PIC + "pic"))
    if floating:
        parts.append(_count(floating, "floating picture", "floating pictures"))
    hint = (
        "Before cropping, rotating, wrapping or giving an effect to a picture or shape, or "
        'editing an equation or SmartArt, load the "Word Documents" skill if it is listed: it '
        "says how Word stores each, which a script must match."
    )
    if parts:
        return f"\n\nNot in the text above: {'; '.join(parts)}. {hint}"
    return f"\n\n{hint}" if _total(body, _PIC + "pic") else ""
