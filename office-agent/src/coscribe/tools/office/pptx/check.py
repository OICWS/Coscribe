"""A finished deck's findings for CheckDocument, by slide: what the compiled-deck checker sees on
any deck (text off the slide, text over text, text that cannot be read, XML PowerPoint repairs),
and what only matters once the file leaves this computer (a hidden slide, a font another machine
may lack, heavy media)."""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from pptx import Presentation

from .engine.checker import check_deck
from .engine.compiler import CompileReport, PageReport
from .toolkit_helpers import DELIVERY_MEDIA_ADVISORY_BYTES, analyze_pptx_delivery

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_GROUP_PARTS = ("off", "ext", "chOff", "chExt")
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
    xfrm = group.find(f"{_P}grpSpPr/{_A}xfrm")
    parts: list[Any] = [xfrm.find(f"{_A}{n}") for n in _GROUP_PARTS] if xfrm is not None else []
    if not parts or any(part is None for part in parts):
        return
    off, ext, ch_off, ch_ext = parts
    scale = [int(ext.get(k)) / (int(ch_ext.get(k)) or 1) for k in ("cx", "cy")]
    origin = [int(off.get(k)) - int(ch_off.get(k)) * s for k, s in zip("xy", scale, strict=True)]
    for child in group:
        child_xfrm = child.find(_OWN_XFRM[child.tag]) if child.tag in _OWN_XFRM else None
        if child_xfrm is not None:
            _move(child_xfrm, origin, scale)
        if child.tag == f"{_P}grpSp":
            _flatten(child)
    ch_off.set("x", off.get("x"))
    ch_off.set("y", off.get("y"))
    ch_ext.set("cx", ext.get("cx"))
    ch_ext.set("cy", ext.get("cy"))


def _move(xfrm: Any, origin: list[float], scale: list[float]) -> None:
    off, ext = xfrm.find(f"{_A}off"), xfrm.find(f"{_A}ext")
    if off is None or ext is None:
        return
    for axis, size, o, s in (("x", "cx", origin[0], scale[0]), ("y", "cy", origin[1], scale[1])):
        off.set(axis, str(round(o + int(off.get(axis)) * s)))
        ext.set(size, str(round(int(ext.get(size)) * s)))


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
