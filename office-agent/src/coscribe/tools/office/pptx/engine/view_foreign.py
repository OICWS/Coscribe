"""A .pptx coscribe did not build, drawn by Office for the Slides panel.

Its slides are not pages coscribe can draw, so the installed office program (Microsoft Office or
WPS, with LibreOffice as a fallback) writes the deck as a PDF once per file version. PDFium
draws each slide as an image inside an SVG. Without a converter the existing fallback still
explains that the presentation was not built from pages.
"""

from __future__ import annotations

import base64
import hashlib
import io
import threading
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from pptx import Presentation

from ...._file_locks import file_lock
from ...._office_com import convert
from ...._pdfium import PDFIUM_LOCK
from ....libreoffice import convert_with_libreoffice
from .native_edit import capabilities, edit_native
from .view import NotBuiltFromPages, _label, _notes, _transition, slide_elements

_OFFICE_TIMEOUT = 60.0
_WIDTH = 1280
_RENDER_SCALE = 2.0
# The panel asks for every thumbnail at once; the first one makes the PDF and the rest wait for it.
_PDF_LOCK = threading.Lock()


def _pdf(deck: Path, state_dir: Path) -> Path:
    """The deck's PDF under `state_dir`, made once for this version of the file."""
    stat = deck.stat()
    key = hashlib.sha256(
        # Older previews may have omitted hidden slides.
        f"physical-slides:{deck.resolve()}:{stat.st_mtime_ns}:{stat.st_ctime_ns}:{stat.st_size}".encode()
    ).hexdigest()
    target = state_dir / "foreign-decks" / f"{key[:32]}.pdf"
    with _PDF_LOCK:
        if target.is_file():
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            written = convert(deck, target, "pdf", _OFFICE_TIMEOUT)
            if written is None:
                from .import_preview import render_preview

                written = render_preview(
                    state_dir, deck, target, _OFFICE_TIMEOUT, convert_with_libreoffice
                )
        except ValueError as error:
            raise NotBuiltFromPages(str(error)) from None
        if written is None or not target.is_file():
            raise NotBuiltFromPages(
                f"{deck.name} was not built from pages and cannot be drawn here"
            )
    return target


def _imported_elements(
    slide: Any, width: int, height: int, layouts: dict[tuple[str, int], list[Any]]
) -> list[dict[str, Any]]:
    elements = slide_elements(slide, width, height)
    # A title can inherit its box from the layout, or only its place or its size. Only the
    # slide's own placeholder is a native target, even though its dimensions are shared.
    tree = slide.shapes._spTree
    whole = "p:spPr/a:xfrm[a:off and a:ext]"
    missing = tree.xpath(
        f"./p:sp[p:nvSpPr/p:nvPr/p:ph and not({whole})]"
        f" | ./p:pic[p:nvPicPr/p:nvPr/p:ph and not({whole})]"
    )
    if not missing:
        return elements
    for shape in missing:
        try:
            layout = slide.slide_layout
            key = (layout.part.partname, shape.ph_idx)
            if key not in layouts:
                template = layout.placeholders.get(idx=shape.ph_idx)
                if template is None:
                    continue
                layouts[key] = [template.left, template.top, template.width, template.height]
        except (KeyError, ValueError):
            continue  # A missing layout cannot supply a reliable position.
        own = (shape.x, shape.y, shape.cx, shape.cy)
        box = [b if a is None else a for a, b in zip(own, layouts[key], strict=True)]
        if None in box:
            continue
        x, y, w, h = box
        elements.append(
            {
                "id": str(shape.shape_id),
                "label": _label(shape, shape.tag.rsplit("}", 1)[-1]),
                "box": [x / width, y / height, w / width, h / height],
            }
        )
    # The last hit area wins, including when another shape covers a title.
    order = {key: i for i, key in enumerate(tree.xpath(".//p:cNvPr/@id"))}
    elements.sort(key=lambda item: order.get(item["id"], -1))
    return elements


def _line_width(
    rectangles: list[tuple[float, float, float, float]],
    bounds: tuple[float, float, float, float],
    count: int,
) -> float | None:
    """Fraction of the shape used by its longest rendered line, independent of PDF scale."""
    left, bottom, right, top = bounds
    inside = [
        rect
        for rect in rectangles
        if left <= rect[0] < rect[2] <= right and bottom <= rect[1] < rect[3] <= top
    ]
    # A PDF can split one line into many font or link rectangles. Only use a
    # width when each line has exactly one unambiguous row of text.
    if len(inside) != count or right <= left:
        return None
    inside.sort(key=lambda rect: rect[1])
    if any(a[3] > b[1] for a, b in zip(inside, inside[1:], strict=False)):
        return None
    return max(rect[2] - rect[0] for rect in inside) / (right - left)


def _preview_lines(pdf: Path, native: dict[str, Any], slides: list[dict[str, Any]]) -> None:
    """Use only visual breaks that reproduce the entire editable run in its own box."""
    import pypdfium2 as pdfium

    with PDFIUM_LOCK, pdfium.PdfDocument(str(pdf)) as document:
        for index, (slide, page) in enumerate(zip(slides, native["slides"], strict=True)):
            boxes = {item["id"]: item["box"] for item in slide["elements"]}
            runs = [
                obj
                for obj in page["objects"]
                if "text" in obj["actions"]
                and (obj.get("textStyle") or {}).get("wrap")
                and str(obj["id"]) in boxes
                and " " in (obj.get("text") or "")
            ]
            if not runs or index >= len(document):
                continue
            rendered = document[index]
            width, height = rendered.get_size()
            text = rendered.get_textpage()
            try:
                rectangles = None
                for obj in runs:
                    x, y, w, h = boxes[str(obj["id"])]
                    bounds = (x * width, (1 - y - h) * height, (x + w) * width, (1 - y) * height)
                    content = text.get_text_bounded(*bounds)
                    lines = [line.strip() for line in content.splitlines() if line.strip()]
                    if not lines or " ".join(lines) != obj["text"]:
                        continue
                    if len(lines) > 1:
                        obj["textStyle"]["previewLines"] = lines
                    if rectangles is None:
                        rectangles = [text.get_rect(i) for i in range(text.count_rects())]
                    used = _line_width(rectangles, bounds, len(lines))
                    if used is not None:
                        obj["textStyle"]["previewWidth"] = used
            finally:
                text.close()
                rendered.close()


def foreign_deck(deck: Path, state_dir: Path, owner: str = "") -> dict[str, Any]:
    """The source editor stays locked. A separate native capability lists safe operations."""
    with file_lock(deck):
        data = deck.read_bytes()
        pdf = _pdf(deck, state_dir)
    prs = Presentation(io.BytesIO(data))
    width, height = prs.slide_width or 1, prs.slide_height or 1
    layouts: dict[tuple[str, int], list[Any]] = {}
    slides = [
        {
            "name": f"slide {number}",
            "kind": "page",
            "notes": _notes(slide),
            "transition": _transition(slide),
            "background": None,
            "elements": _imported_elements(slide, width, height, layouts),
        }
        for number, slide in enumerate(prs.slides, start=1)
    ]
    native = capabilities(deck, owner, prs, data)
    if native and isinstance(pdf, Path):
        _preview_lines(pdf, native, slides)
    return {
        "title": deck.stem,
        "folder": "",
        "changed": False,
        "readOnly": True,
        "native": native,
        "slides": slides,
    }


def foreign_slide_svg(deck: Path, index: int, state_dir: Path) -> str:
    """Slide `index` (from 0) as an SVG holding its picture. Raises IndexError for no such slide."""
    import pypdfium2 as pdfium

    pdf = _pdf(deck, state_dir)
    with PDFIUM_LOCK:
        document = pdfium.PdfDocument(str(pdf))
        try:
            if not 0 <= index < len(document):
                raise IndexError(f"no slide {index + 1}")
            page = document[index]
            page_width, page_height = page.get_size()
            image = page.render(scale=_RENDER_SCALE).to_pil()
        finally:
            document.close()
    height = round(_WIDTH * page_height / page_width)
    png = io.BytesIO()
    image.save(png, format="PNG")
    data = base64.b64encode(png.getvalue()).decode()
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_WIDTH} {height}" '
        f'width="{_WIDTH}" height="{height}">'
        f'<image width="{_WIDTH}" height="{height}" href="data:image/png;base64,{escape(data)}"/>'
        "</svg>"
    )


class ImportedSlides:
    """The card's read and write boundary for presentations with no page sources."""

    read = staticmethod(foreign_deck)
    edit = staticmethod(edit_native)
