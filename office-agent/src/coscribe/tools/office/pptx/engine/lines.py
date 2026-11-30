"""A straight line as PowerPoint's own line shape.

The emitter writes an SVG `<line>` without an arrowhead, and a `<path>` of one straight segment,
as a freeform of one segment (`a:custGeom`). PowerPoint draws it, but selects it as a freeform
with edit points rather than a line with two ends to drag, and a reader that looks for lines
(`prst="line"`, as a tool or a check on a drawing does) finds none. So such a shape becomes the
line preset, with flips that keep which end is which.
"""

from __future__ import annotations

from typing import Any

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


def native_lines(element: Any) -> None:
    """Make each one-segment freeform outline under `element` the line preset."""
    for shape in list(element.iter(f"{_P}sp")):
        _make_line(shape)


def _make_line(shape: Any) -> None:
    sp_pr = shape.find(f"{_P}spPr")
    if sp_pr is None or shape.find(f"{_P}txBody") is not None:
        return
    geometry = sp_pr.find(f"{_A}custGeom")
    xfrm = sp_pr.find(f"{_A}xfrm")
    if geometry is None or xfrm is None or sp_pr.find(f"{_A}noFill") is None:
        return
    if xfrm.get("rot") or xfrm.get("flipH") or xfrm.get("flipV"):
        return
    ends = _segment(geometry)
    off, ext = xfrm.find(f"{_A}off"), xfrm.find(f"{_A}ext")
    if ends is None or off is None or ext is None:
        return
    (x1, y1), (x2, y2), (path_w, path_h) = ends
    left, top = int(off.get("x", "0")), int(off.get("y", "0"))
    width, height = int(ext.get("cx", "0")), int(ext.get("cy", "0"))
    sx = width / path_w if path_w else 1.0
    sy = height / path_h if path_h else 1.0
    ax, ay = left + x1 * sx, top + y1 * sy
    bx, by = left + x2 * sx, top + y2 * sy
    off.set("x", str(round(min(ax, bx))))
    off.set("y", str(round(min(ay, by))))
    # A horizontal or vertical line keeps one EMU across, as the emitter's arrows do.
    ext.set("cx", str(max(1, round(abs(bx - ax)))))
    ext.set("cy", str(max(1, round(abs(by - ay)))))
    if ax > bx:
        xfrm.set("flipH", "1")
    if ay > by:
        xfrm.set("flipV", "1")
    preset = geometry.makeelement(f"{_A}prstGeom", {"prst": "line"})
    preset.append(preset.makeelement(f"{_A}avLst", {}))
    sp_pr.replace(geometry, preset)


def _segment(geometry: Any) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]] | None:
    """The two ends of a path list holding one move and one straight line, and the path's size."""
    paths = geometry.findall(f"{_A}pathLst/{_A}path")
    if len(paths) != 1:
        return None
    path = paths[0]
    steps = list(path)
    if [step.tag for step in steps] != [f"{_A}moveTo", f"{_A}lnTo"]:
        return None
    points = [step.find(f"{_A}pt") for step in steps]
    if any(point is None for point in points):
        return None
    start, end = ((int(p.get("x", "0")), int(p.get("y", "0"))) for p in points)
    size = (int(path.get("w", "0")), int(path.get("h", "0")))
    return start, end, size
