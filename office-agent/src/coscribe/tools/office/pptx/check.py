"""A finished deck's findings for CheckDocument, by slide: what the compiled-deck checker sees on
any deck (text off the slide, text over text, text that cannot be read, XML PowerPoint repairs),
and what only matters once the file leaves this computer (a hidden slide, a font another machine
may lack, heavy media)."""

from __future__ import annotations

import math
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from coscribe_pptx.checker import check_deck
from coscribe_pptx.compiler import CompileReport, PageReport
from pptx import Presentation

from .toolkit_helpers import DELIVERY_MEDIA_ADVISORY_BYTES, analyze_pptx_delivery

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
# Where each kind of shape keeps its own place.
_OWN_XFRM = {
    f"{_P}sp": f"{_P}spPr/{_A}xfrm",
    f"{_P}pic": f"{_P}spPr/{_A}xfrm",
    f"{_P}cxnSp": f"{_P}spPr/{_A}xfrm",
    f"{_P}grpSp": f"{_P}grpSpPr/{_A}xfrm",
    f"{_P}graphicFrame": f"{_P}xfrm",
}


def deck_findings(path: Path) -> list[dict[str, Any]]:
    """Raises what python-pptx raises for a file it cannot read as a deck."""
    out_dir = Path(tempfile.mkdtemp(prefix="coscribe_deck_check_"))
    try:
        placed = out_dir / path.name
        count = _placed_copy(path, placed)
        report = CompileReport(placed, [PageReport(str(n)) for n in range(1, count + 1)])
        # Without the texts the deck was made from, every number would read as invented.
        check_deck(report, sources=None)
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)
    findings = [
        _finding(severity, {"slide": n}, problem)
        for n, page in enumerate(report.pages, 1)
        for severity, problems in (("error", page.errors), ("warning", page.warnings))
        for problem in problems
    ]
    delivery = analyze_pptx_delivery(path)
    findings += [
        _finding(
            "warning",
            {"slide": n},
            "the slide is hidden and will not show in a slideshow",
            fix="show it, or delete it if it was left behind",
        )
        for n in delivery["hidden_slides"]
    ]
    if delivery["unsafe_fonts"]:
        findings.append(
            _finding(
                "warning",
                {"part": "fonts"},
                "fonts another computer may not have, so its lines can break differently",
                evidence=", ".join(delivery["unsafe_fonts"]),
                fix="use a font that ships with Windows and macOS, or embed the fonts",
            )
        )
    findings += _media(path)
    return findings


def _placed_copy(path: Path, out: Path) -> int:
    """A copy of the deck in which every shape states its own place on the slide, as a compiled
    deck's do and as the checker reads them: a placeholder that takes its place from the layout
    gets it written out, and a group's children are moved from the group's coordinates onto the
    slide."""
    prs = Presentation(str(path))
    for slide in prs.slides:
        for shape in slide.placeholders:
            place = (shape.left, shape.top, shape.width, shape.height)
            if None not in place:
                shape.left, shape.top, shape.width, shape.height = place
        for group in slide.shapes._spTree.iterchildren(f"{_P}grpSp"):
            _flatten(group)
    prs.save(str(out))
    return len(prs.slides)


def _flatten(group: Any) -> None:
    """Move every shape inside `group` from the group's own coordinates onto its parent's, as
    PowerPoint draws it: scaled and moved from the child frame to the group's box, then flipped
    and turned about the box's centre. Inner groups go first, so their shapes are already in this
    group's coordinates; a group without a place of its own leaves them where they are."""
    for inner in group.iterchildren(f"{_P}grpSp"):
        _flatten(inner)
    xfrm = group.find(f"{_P}grpSpPr/{_A}xfrm")
    box = _box_of(xfrm)
    if box is None:
        return
    frame = _box_of(xfrm, "chOff", "chExt") or box
    for element in group.iterdescendants(*_OWN_XFRM):
        shape_xfrm = element.find(_OWN_XFRM[element.tag])
        place = _box_of(shape_xfrm)
        if place is not None:
            _set_box(shape_xfrm, _placed(place, frame, box, xfrm))


def _box_of(xfrm: Any, off: str = "off", ext: str = "ext") -> tuple[float, ...] | None:
    o = xfrm.find(f"{_A}{off}") if xfrm is not None else None
    e = xfrm.find(f"{_A}{ext}") if xfrm is not None else None
    if o is None or e is None:
        return None
    return (int(o.get("x")), int(o.get("y")), int(e.get("cx")), int(e.get("cy")))


def _placed(
    place: tuple[float, ...], frame: tuple[float, ...], box: tuple[float, ...], xfrm: Any
) -> tuple[float, ...]:
    """A shape's box in the group's frame, as a box on the group's parent. A turned shape keeps
    its size around its moved centre, as the checker reads any turned shape."""
    sx = box[2] / frame[2] if frame[2] else 1.0
    sy = box[3] / frame[3] if frame[3] else 1.0
    width, height = place[2] * sx, place[3] * sy
    x = box[0] + (place[0] - frame[0]) * sx + width / 2
    y = box[1] + (place[1] - frame[1]) * sy + height / 2
    gx, gy = box[0] + box[2] / 2, box[1] + box[3] / 2
    if xfrm.get("flipH") in ("1", "true"):
        x = 2 * gx - x
    if xfrm.get("flipV") in ("1", "true"):
        y = 2 * gy - y
    turn = math.radians(int(xfrm.get("rot", 0)) / 60000)
    if turn:
        dx, dy = x - gx, y - gy
        x = gx + dx * math.cos(turn) - dy * math.sin(turn)
        y = gy + dx * math.sin(turn) + dy * math.cos(turn)
    return (x - width / 2, y - height / 2, width, height)


def _set_box(xfrm: Any, box: tuple[float, ...]) -> None:
    off, ext = xfrm.find(f"{_A}off"), xfrm.find(f"{_A}ext")
    off.set("x", str(round(box[0])))
    off.set("y", str(round(box[1])))
    ext.set("cx", str(round(box[2])))
    ext.set("cy", str(round(box[3])))


def _media(path: Path) -> list[dict[str, Any]]:
    with zipfile.ZipFile(path) as archive:
        media = [i for i in archive.infolist() if i.filename.startswith("ppt/media/")]
    total = sum(info.file_size for info in media)
    if total <= DELIVERY_MEDIA_ADVISORY_BYTES:
        return []
    largest = sorted(media, key=lambda info: info.file_size, reverse=True)[:3]
    return [
        _finding(
            "warning",
            {"part": "media"},
            f"pictures and media add up to {total / 1_000_000:.1f} MB, heavy for email",
            evidence=", ".join(f"{i.filename} ({i.file_size / 1_000_000:.1f} MB)" for i in largest),
            fix="compress the largest pictures",
        )
    ]


def _finding(
    severity: str, where: dict[str, Any], problem: str, *, evidence: str = "", fix: str = ""
) -> dict[str, Any]:
    finding: dict[str, Any] = {"severity": severity, "where": where, "problem": problem}
    if evidence:
        finding["evidence"] = evidence
    if fix:
        finding["fix"] = fix
    return finding
