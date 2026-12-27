"""What a generated document's pages look like once an office program has laid them out (decision
0026): an empty page, text that runs past the paper's edge (a table too wide), and a last page that
holds only a line or two. The file alone can't say any of this; only the PDF the program made can.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ._pdfium import PDFIUM_LOCK, page_characters

# A character this far past the paper (in points) has left it; nearer is rounding.
_EDGE_PT = 1.0
# A last page with fewer letters than this is a line or two that spilled over.
_SHORT_LAST_PAGE = 80
# A page whose body reaches this near its foot (a share of its height) is full, so a short page
# after it is a spill; a short page after a half-empty one was put there on purpose (a signature
# after a page break).
_FULL_PAGE_FOOT = 0.2
# Headers, footers and page numbers sit in this share of the page at its top or foot.
_MARGIN_BAND = 0.12
# Lines this many times the page's usual line gap apart are separate blocks (a header and the body).
_BLOCK_GAP = 1.5
# No line gap is wider than this share of the page: on a page of a header, one line and a footer
# the only gaps are the blank stretches between them, which must not read as its spacing.
_WIDEST_LINE_GAP = 0.04
# A line's letters sit this near one another in height: a descender's bottom is a little lower.
_SAME_LINE = 3.0
_LISTED = 4
# Not letters: PDFium's markers for a soft hyphen and a generated line end.
_NOT_LETTERS = "\x02￾"


@dataclass
class _Page:
    # (baseline, text with digits as '#') -> letters: a header, footer or "Page 3 of 5" has the
    # same key on every page it repeats on.
    lines: Counter[tuple[int, str]] = field(default_factory=Counter)
    lowest: dict[tuple[int, str], float] = field(default_factory=dict)
    in_margin: set[tuple[int, str]] = field(default_factory=set)
    drawings: list[tuple[Any, ...]] = field(default_factory=list)
    # A picture or gradient in the body, which can differ from another of the same place and size.
    body_image: bool = False
    # A visible shape in the body that is no rule or page frame. On every page it is still what
    # the page shows.
    body_shape: bool = False
    off: bool = False
    height: float = 0.0


def page_problems(pdf_path: Path) -> dict[str, Any]:
    """`{"pages": n, "problems": [...]}` for the PDF of a document; empty problems when its pages
    look right. Raises what PDFium raises for a file it cannot open."""
    pages, found = _found(pdf_path)
    problems = []
    if found["empty"]:
        problems.append(f"empty page: {_listed(found['empty'])}")
    if found["unverified"]:
        problems.append(f"could not verify image content on page {_listed(found['unverified'])}")
    if found["past_edge"]:
        problems.append(
            "text runs past the paper's edge (a table or line too wide): "
            f"page {_listed(found['past_edge'])}"
        )
    if found["spill"]:
        problems.append(
            f"page {pages}, the last, holds only a line or two: fit it on the page before"
        )
    return {"pages": pages, "problems": problems}


def counted_page_findings(pdf_path: Path) -> tuple[int, list[dict[str, Any]]]:
    """How many pages the PDF has, and the same check as `page_problems`, one finding per page in
    CheckDocument's shape. Raises what PDFium raises for a file it cannot open."""
    pages, found = _found(pdf_path)
    findings = [
        _finding(
            int(n), "the page is empty", "delete the empty paragraphs or page break that make it"
        )
        for n in found["empty"]
    ] + [
        _finding(
            int(n),
            "text runs past the paper's edge",
            "narrow the table or picture, or wrap the long line, to fit inside the margins",
        )
        for n in found["past_edge"]
    ]
    for n in found["unverified"]:
        findings.append(
            _finding(
                int(n), "could not verify image content", "inspect the page before removing it"
            )
        )
    if found["spill"]:
        findings.append(
            _finding(pages, "the last page holds only a line or two", "fit it on the page before")
        )
    return pages, sorted(findings, key=lambda finding: finding["where"]["page"])


def _finding(page: int, problem: str, fix: str) -> dict[str, Any]:
    return {"severity": "warning", "where": {"page": page}, "problem": problem, "fix": fix}


def _found(pdf_path: Path) -> tuple[int, dict[str, Any]]:
    import pypdfium2 as pdfium

    with PDFIUM_LOCK:
        document = pdfium.PdfDocument(str(pdf_path))
        try:
            pages = [_page_facts(document[index]) for index in range(len(document))]
            repeated = _repeated(pages)
            body = [
                {key: n for key, n in page.lines.items() if key not in repeated} for page in pages
            ]
            letters = [sum(lines.values()) for lines in body]
            empty, unverified = [], []
            for index, page in enumerate(pages):
                if (
                    letters[index]
                    or page.body_shape
                    or any(key not in repeated for key in page.drawings)
                ):
                    continue
                candidate = document[index]
                try:
                    if _has_visible_widget(candidate):
                        continue
                    if not page.body_image:
                        empty.append(str(index + 1))
                    elif not _visible_body(candidate):
                        unverified.append(str(index + 1))
                finally:
                    candidate.close()
        finally:
            document.close()
    past = [str(n) for n, page in enumerate(pages, 1) if page.off]
    spill = len(pages) > 1 and 0 < letters[-1] < _SHORT_LAST_PAGE and _full(pages[-2], body[-2])
    return len(pages), {"empty": empty, "unverified": unverified, "past_edge": past, "spill": spill}


def _has_visible_widget(page: Any) -> bool:
    """Form controls are annotations, not ordinary page text or drawings."""
    from ctypes import byref

    import pypdfium2.raw as pdfium_c

    hidden = (
        pdfium_c.FPDF_ANNOT_FLAG_INVISIBLE
        | pdfium_c.FPDF_ANNOT_FLAG_HIDDEN
        | pdfium_c.FPDF_ANNOT_FLAG_NOVIEW
    )
    count = pdfium_c.FPDFPage_GetAnnotCount(page)
    if count <= 0:
        return False
    left, bottom, right, top = page.get_bbox()
    for i in range(count):
        item = pdfium_c.FPDFPage_GetAnnot(page, i)
        if not item:
            continue
        try:
            if pdfium_c.FPDFAnnot_GetSubtype(item) != pdfium_c.FPDF_ANNOT_WIDGET:
                continue
            if pdfium_c.FPDFAnnot_GetFlags(item) & hidden:
                continue
            rect = pdfium_c.FS_RECTF()
            if pdfium_c.FPDFAnnot_GetRect(item, byref(rect)) and (
                max(left, rect.left) < min(right, rect.right)
                and max(bottom, rect.bottom) < min(top, rect.top)
            ):
                return True
        finally:
            pdfium_c.FPDFPage_CloseAnnot(item)
    return False


def _visible_body(page: Any) -> bool:
    """Only probe would-be blanks with repeated body images. Matching bounds, even
    matching pixels, do not make a scan a logo. A thumbnail can prove visible ink
    but cannot rule out fine print. Undo page rotation to use the same margin bands."""
    try:
        scale = 256 / max(page.get_size())
        bitmap = page.render(scale=scale, rotation=(-page.get_rotation()) % 360, grayscale=True)
        try:
            image = bitmap.to_pil()
            band = round(image.height * _MARGIN_BAND)
            body = image.crop((0, band, image.width, image.height - band))
            return bool(body.getextrema()[0] < 255)
        finally:
            bitmap.close()
    except (OSError, RuntimeError, ValueError, ZeroDivisionError):
        return False


def _page_facts(page: Any) -> _Page:
    """The page's lines of letters, its other objects (pictures, drawings) by place, and whether
    a letter lies past the paper. The character boxes are in the unrotated page space, so the edge
    is the MediaBox, not the rotated size."""
    import pypdfium2.raw as pdfium_c

    left_edge, bottom_edge, right_edge, top_edge = page.get_mediabox()
    facts = _Page(height=max(top_edge - bottom_edge, 1.0))  # a malformed box has none
    textpage = page.get_textpage()
    words: dict[int, list[str]] = {}
    lowest: dict[int, float] = {}
    for position, char in page_characters(textpage):
        if char.isspace() or char in _NOT_LETTERS:
            continue
        left, bottom, right, top = textpage.get_charbox(position)
        baseline = round(bottom)
        words.setdefault(baseline, []).append(char)
        lowest[baseline] = bottom - bottom_edge
        if (
            left < left_edge - _EDGE_PT
            or right > right_edge + _EDGE_PT
            or bottom < bottom_edge - _EDGE_PT
            or top > top_edge + _EDGE_PT
        ):
            facts.off = True
    for baseline, chars in words.items():
        key = (baseline, "".join("#" if c.isdigit() else c for c in chars))
        facts.lines[key] += len(chars)
        facts.lowest[key] = lowest[baseline]
    facts.in_margin = _in_margin(facts)
    band = facts.height * _MARGIN_BAND
    for obj in page.get_objects():
        if obj.type == pdfium_c.FPDF_PAGEOBJ_TEXT:
            continue
        bounds = obj.get_bounds()
        look = _path_look(obj) if obj.type == pdfium_c.FPDF_PAGEOBJ_PATH else ()
        facts.drawings.append((obj.type, tuple(round(v) for v in bounds), look))
        if look and _is_body_shape(bounds, look, bottom_edge + band, top_edge - band):
            facts.body_shape = True
        if obj.type in (pdfium_c.FPDF_PAGEOBJ_IMAGE, pdfium_c.FPDF_PAGEOBJ_SHADING):
            _, bottom, _, top = bounds
            if top > bottom_edge + band and bottom < top_edge - band:
                facts.body_image = True
    return facts


def _is_body_shape(
    bounds: tuple[float, ...], look: tuple[Any, ...], low: float, high: float
) -> bool:
    """Whether a path can be a page's content wherever it repeats: not a header's or footer's, a
    straight rule, a frame or stripe down the page, or something white or see-through."""
    left, bottom, right, top = bounds
    fill_mode, stroked, stroke_width, fill, stroke = look[1]
    if min(right - left, top - bottom) <= stroke_width + 2:
        return False
    if (bottom < low and top > high) or not low < (bottom + top) / 2 < high:
        return False
    painted = [colour for colour, on in ((fill, fill_mode), (stroke, stroked)) if on]
    return any(colour[3] and min(colour[:3]) < 255 for colour in painted)


def _path_look(path: Any) -> tuple[Any, ...]:
    """What a line or shape looks like: two charts can fill the same rectangle."""
    from ctypes import byref, c_float, c_int, c_uint

    import pypdfium2.raw as pdfium_c

    x, y, width, mode, stroked = c_float(), c_float(), c_float(), c_int(), c_int()
    shape, matrix = hashlib.sha256(), path.get_matrix()
    for index in range(pdfium_c.FPDFPath_CountSegments(path)):
        segment = pdfium_c.FPDFPath_GetPathSegment(path, index)
        pdfium_c.FPDFPathSegment_GetPoint(segment, byref(x), byref(y))
        kind = pdfium_c.FPDFPathSegment_GetType(segment)
        # As near as the bounds are compared, so a header rule a hair off is still the same rule.
        at_x, at_y = matrix.on_point(x.value, y.value)
        shape.update(f"{kind} {at_x:.0f} {at_y:.0f};".encode())
    pdfium_c.FPDFPath_GetDrawMode(path, byref(mode), byref(stroked))
    pdfium_c.FPDFPageObj_GetStrokeWidth(path, byref(width))
    colours = []
    for read in (pdfium_c.FPDFPageObj_GetFillColor, pdfium_c.FPDFPageObj_GetStrokeColor):
        channels = [c_uint() for _ in range(4)]
        read(path, *map(byref, channels))
        colours.append(tuple(channel.value for channel in channels))
    paint = (mode.value, stroked.value, round(width.value, 1), *colours)
    return shape.hexdigest(), paint


def _in_margin(facts: _Page) -> set[tuple[int, str]]:
    """The lines of each block that lies wholly in the top or foot band. A body's first line sits
    in the top band too, but it runs on into the body at its usual spacing: taken alone, a page
    holding only such a line would read as empty when most pages start with one of its shape."""
    keys = sorted(facts.lines, key=lambda key: facts.lowest[key])
    heights = [facts.lowest[key] for key in keys]
    gaps = sorted(
        g for g in (b - a for a, b in zip(heights, heights[1:], strict=False)) if g > _SAME_LINE
    )
    usual = min(gaps[len(gaps) // 2] if gaps else 0.0, facts.height * _WIDEST_LINE_GAP)
    reach = max(usual * _BLOCK_GAP, _SAME_LINE)
    blocks: list[list[tuple[int, str]]] = []
    for key in keys:
        if blocks and facts.lowest[key] - facts.lowest[blocks[-1][-1]] <= reach:
            blocks[-1].append(key)
        else:
            blocks.append([key])
    return {
        key
        for block in blocks
        if all(not _MARGIN_BAND < facts.lowest[k] / facts.height < 1 - _MARGIN_BAND for k in block)
        for key in block
    }


def _repeated(pages: list[_Page]) -> set[Any]:
    """Lines in the top or foot band, and drawings anywhere, at the same place on most pages: the
    header, footer, page number and logo every page carries, which keep neither an empty page from
    being empty nor count as body. A body line that happens to repeat is not in the band."""
    if len(pages) < 2:
        return set()
    seen: Counter[Any] = Counter()
    for page in pages:
        seen.update(page.in_margin | set(page.drawings))
    return {key for key, n in seen.items() if n >= 2 and n * 2 > len(pages)}


def _full(page: _Page, body: dict[tuple[int, str], int]) -> bool:
    return bool(body) and min(page.lowest[key] for key in body) < page.height * _FULL_PAGE_FOOT


def _listed(pages: list[str]) -> str:
    shown = ", ".join(pages[:_LISTED])
    return shown + (f" and {len(pages) - _LISTED} more" if len(pages) > _LISTED else "")


def checked_pages(
    check: dict[str, Any], preview_skipped_reason: str | None
) -> dict[str, Any] | str:
    """What a write tool returns as `page_check`: the check an office program filled, or why there
    is none, from what really happened. It is never reported as a pass when it could not run."""
    if "problems" in check:
        return check
    return f"not checked ({check.get('failed') or preview_skipped_reason or 'no office program'})"
