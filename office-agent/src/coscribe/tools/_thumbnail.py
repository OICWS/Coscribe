"""Page previews of an office file, shared by the write tools, `preview_pptx`, `ReviewWork`
and the approval card's slide preview (conversation/edit_preview.py).

No office program is needed for a PDF (PDFium) or for a deck still as its SVG pages built it
(resvg); any other Word, Excel or PowerPoint file is drawn through the office program installed,
Microsoft Office or WPS over COM, else a LibreOffice the computer has (decisions 0012 and 0026).
Without one there is no preview, and the reason says so: a preview is never an error, since the
write has already succeeded.

Under `<state_dir>/previews/` each new PNG has a private record binding its bytes, owner and
sources. A handle identifies a record. Only the current conversation scope can authorize it.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from ..state_files import write_state
from ..thread_paths import is_thread_id
from . import _office_com
from ._file_locks import write_atomically
from ._page_check import page_problems
from ._pdfium import PDFIUM_LOCK, init_static_forms, page_characters
from ._workspace import WorkspaceScope
from .libreoffice import convert_with_libreoffice

# The first start of Word or PowerPoint after a login can take half a minute.
OFFICE_TIMEOUT = 60.0
NO_OFFICE_PROGRAM = (
    "drawing this file needs Microsoft Office, WPS Office or LibreOffice, and none was found"
)

_PREVIEW_DPI = 100
# What drawing a page raises: resvg's ValueError, a malformed SVG, PDFium's RuntimeError, a file
# that went away, the office program failing (ValueError). A preview is never worth failing the
# write.
_DRAW_ERRORS = (ValueError, SyntaxError, RuntimeError, OSError)


def _handle(record: dict[str, Any], scope: WorkspaceScope | None) -> str:
    # Keep the existing opaque handle shape. A truncated list or a record copied
    # beside another image must never validate, even if the JSON is well formed.
    # The chat store replaces the log on ID reuse. Bind its identity without
    # copying any log metadata or access grants into the sidecar.
    generation = None
    if scope is not None and scope.preview_generation is not None:
        generation = scope.preview_generation(record["owner"])
        if not generation:
            raise PermissionError
    data = json.dumps([generation, record], sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()[:32] + ".png"


def _authorize(paths: set[Path], scope: WorkspaceScope | None) -> None:
    if not paths or scope is None:
        raise PermissionError
    for path in paths:
        if not path.is_absolute() or scope.resolve(str(path)) != path:
            raise PermissionError
    if not all(path.is_file() for path in paths):
        raise PermissionError


def _current(paths: set[Path]) -> WorkspaceScope | None:
    if owner := WorkspaceScope.preview_owner():
        scope = owner[1]()
        _authorize(paths, scope)
        return scope
    return None


def _publish(state: Path, png: bytes, sources: set[Path]) -> str:
    scope = _current(sources)
    owner = WorkspaceScope.preview_owner()
    record = {
        "version": 1,
        "id": uuid.uuid4().hex,
        "owner": owner[0] if owner else None,
        "sources": sorted(map(str, sources)),
        "sha256": hashlib.sha256(png).hexdigest(),
    }
    folder = state / "previews"
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve() != state.resolve() / "previews":
        raise PermissionError
    target = folder / _handle(record, scope)
    write_atomically(target, lambda tmp: tmp.write_bytes(png), create_only=True)
    try:
        # The atomic sidecar write publishes the pair. A PNG alone is never served.
        write_state(target.with_suffix(".png.json"), record, private=True)
    except OSError:
        target.unlink(missing_ok=True)
        raise
    return target.name


@dataclass(frozen=True)
class _Preview:
    image: Path
    sources: set[Path]
    digest: str

    def read(self) -> bytes:
        png = self.image.read_bytes()
        if hashlib.sha256(png).hexdigest() != self.digest:
            raise PermissionError("Preview unavailable.")
        return png


def _record(state: Path, name: str, scope_for: Callable[[str], WorkspaceScope | None]) -> _Preview:
    if not WorkspaceScope.preview_name(name):
        raise PermissionError
    folder = state.resolve() / "previews"
    image = folder / name
    sidecar = image.with_suffix(".png.json")
    if (
        sidecar.resolve(strict=True) != sidecar
        or image.resolve(strict=True) != image
        or not sidecar.is_file()
        or not image.is_file()
    ):
        raise PermissionError
    data = _provenance(sidecar)
    sources = {Path(p) for p in data["sources"]}
    if sorted(map(str, sources)) != data["sources"]:
        raise PermissionError
    owner = data["owner"]
    scope = scope_for(owner)
    if scope is None or _handle(data, scope) != name:
        raise PermissionError
    _authorize(sources, scope)
    return _Preview(image, sources, data["sha256"])


def _provenance(sidecar: Path) -> dict[str, Any]:
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or set(data) != {"version", "id", "owner", "sources", "sha256"}
        or type(data["version"]) is not int
        or data["version"] != 1
        or not isinstance(data["owner"], str)
        or not is_thread_id(data["owner"])
        or not isinstance(data["id"], str)
        or not re.fullmatch("[0-9a-f]{32}", data["id"])
        or not isinstance(data["sha256"], str)
        or not re.fullmatch("[0-9a-f]{64}", data["sha256"])
        or not isinstance(data["sources"], list)
        or not data["sources"]
        or not all(isinstance(p, str) and Path(p).is_absolute() for p in data["sources"])
    ):
        raise PermissionError
    return data


def checked_previews(
    state: Path, names: list[str], scope_for: Callable[[str], WorkspaceScope | None] | None = None
) -> list[_Preview]:
    """Check every source of the whole batch before reading any pixels."""
    if scope_for is None:
        turn = WorkspaceScope.preview_owner()
        if turn is None:
            raise PermissionError("Preview unavailable.")

        def current(owner: str) -> WorkspaceScope | None:
            return turn[1]() if turn and owner == turn[0] else None

        scope_for = current
    try:
        return [_record(state, name, scope_for) for name in names]
    except WorkspaceScope.HeldByRule:
        raise
    except (OSError, ValueError, RuntimeError) as exc:
        raise PermissionError("Preview unavailable.") from exc


def preview_bytes(
    state_dir: Path, names: list[str], scope_for: Callable[[str], WorkspaceScope | None]
) -> list[bytes]:
    """Only read after every source in the request passes the current owner checks."""
    return [p.read() for p in checked_previews(state_dir, names, scope_for)]


def check_preview(
    state_dir: Path,
    name: str,
    scope_for: Callable[[str], WorkspaceScope | None],
) -> None:
    """History needs the current ownership and source decision without reading pixels."""
    checked_previews(state_dir, [name], scope_for)


def _draw(
    file_path: Path,
    out_dir: Path,
    first: int,
    last: int,
    layout: list[dict[str, Any]] | None = None,
    state_dir: Path | None = None,
    check: dict[str, Any] | None = None,
    *,
    inputs: set[Path],
) -> list[Path] | None:
    """Pages first..last as PNG files: a PDF with PDFium; a deck its SVG pages last built, deck
    and pages still as built, with resvg; any other Office file through the office program
    installed, its PDF then drawn by PDFium, with the words of its pages added to `layout`.
    None when no office program can draw it. Raises one of `_DRAW_ERRORS` on a failure."""
    if file_path.suffix.lower() == ".pdf":
        return _render_pdf_pages(file_path, out_dir, first, last)
    pages = _built_pages(file_path)
    if pages is None:
        pdf_path = out_dir / f"{file_path.stem}.pdf"
        program = lay_out_as_pdf(file_path, pdf_path, state_dir)
        if not program:
            return None
        if check is not None:
            try:
                check.update(laid_out_by=program, **page_problems(pdf_path))
            except _DRAW_ERRORS:  # the preview is still worth drawing
                check["failed"] = f"{program} laid it out, but its PDF could not be read"
        if layout is not None:
            try:
                measured = measure_page_words(pdf_path, last)
            except Exception:  # noqa: BLE001 -- a measurement failure must not discard the PNGs
                measured = None
            if measured is not None:
                layout.extend(measured)
        return _render_pdf_pages(pdf_path, out_dir, first, last)
    from ._svg_preview import render_page
    from .office.pptx.engine.build import built_slide_svg

    files = []
    for number, page in enumerate(pages[max(first, 1) - 1 : last], max(first, 1)):
        target = out_dir / f"page-{number:04d}.png"
        svg = built_slide_svg(file_path, number - 1)
        sources = {page.resolve(), (page.parent / "build.json").resolve()}
        for element in ET.fromstring(svg).iter():
            for key, href in element.attrib.items():
                if key.rsplit("}", 1)[-1] == "href" and not href.startswith(("data:", "#")):
                    sources.add((page.parent / href).resolve())
        _current(sources)
        inputs.update(sources)
        render_page(svg, page.parent, target)
        files.append(target)
    return files


def lay_out_as_pdf(file_path: Path, pdf_path: Path, state_dir: Path | None) -> str | None:
    """Write `pdf_path` as the installed office program lays out `file_path`, and name the
    program; None when there is none. Raises one of `_DRAW_ERRORS` on a failure."""
    return (
        _office_com.convert(file_path, pdf_path, "pdf", OFFICE_TIMEOUT)
        or (
            state_dir
            and convert_with_libreoffice(state_dir, file_path, pdf_path, "pdf", OFFICE_TIMEOUT)
        )
        or None
    )


def _built_pages(file_path: Path) -> list[Path] | None:
    if file_path.suffix.lower() != ".pptx":
        return None
    from .office.pptx.engine.build import built_pages

    if owner := WorkspaceScope.preview_owner():
        scope = owner[1]()
        if scope is None:
            raise PermissionError
        check_page_inputs(file_path, scope)
    return built_pages(file_path)


def check_page_inputs(deck: Path, scope: WorkspaceScope) -> None:
    """Validate the neighboring build record and page paths before the engine reads them."""
    from ._presentation_record import MANIFEST, pages_folder, read_manifest

    # The engine discovers the build by examining sibling manifests.
    for sibling in deck.parent.iterdir():
        if sibling.is_dir():
            scope.resolve(str(sibling / MANIFEST))
    folder = pages_folder(deck)
    if folder is None:
        return
    manifest = folder / MANIFEST
    _authorize({manifest}, scope)
    for entry in read_manifest(manifest).get("pages", []):
        name = entry["page"]
        if not isinstance(name, str) or not name or Path(name).name != name:
            raise PermissionError
        page = folder / name
        if scope.resolve(str(page)) != page:
            raise PermissionError


def _previews(
    file_path: Path,
    state_dir: Path | None,
    first: int,
    last: int,
    layout: list[dict[str, Any]] | None = None,
    check: dict[str, Any] | None = None,
    source: Path | None = None,
) -> tuple[list[str], str | None]:
    if state_dir is None:
        return [], "no state_dir configured"
    out_dir = Path(tempfile.mkdtemp(prefix="coscribe_thumbnail_"))
    try:
        try:
            origin = (source or file_path).resolve()
            _current({origin})
            inputs: set[Path] = {origin}
            page_files = _draw(
                file_path, out_dir, first, last, layout, state_dir, check, inputs=inputs
            )
        except _DRAW_ERRORS:
            return [], "page rendering failed"
        if page_files is None:
            return [], NO_OFFICE_PROGRAM
        if not page_files:
            return [], (
                f"page {first} out of range for this document"
                if first > 1
                else "no pages to render"
            )
        try:
            # A changed-slide picture may include a page past the advertised range.
            # Each handle proves the entire drawing, including those extra inputs.
            return [_publish(state_dir, page.read_bytes(), inputs) for page in page_files], None
        except _DRAW_ERRORS:
            return [], "could not store preview"
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def render_thumbnail(
    file_path: Path,
    state_dir: Path | None,
    check: dict[str, Any] | None = None,
    *,
    source: Path | None = None,
) -> tuple[str | None, str | None]:
    """The first page of `file_path` (docx/pdf/xlsx/pptx) as a PNG under `state_dir/previews/`:
    `(preview_name, None)`, the name a bare file name for `GET /api/previews/{name}`, or
    `(None, reason)`. Never raises. Given `check`, an Office file the office program laid out
    fills it with `laid_out_by` and its `page_problems`, or `failed` when they could not be read."""
    names, reason = _previews(file_path, state_dir, 1, 1, check=check, source=source)
    return (names[0] if names else None), reason


def measure_page_words(pdf_path: Path, max_pages: int) -> list[dict[str, Any]] | None:
    """Per page: {"width", "height", "words": [(x0, y0, x1, y1)]} in points
    with y measured down from the top, from PDFium's character boxes -- where
    the text really landed once rendered, which the file alone can't say
    (inherited sizes, autofit). The loose box is the font's own ascent to
    descent, about 1.2x the size, the same box poppler's word boxes gave.
    One entry per page even without words. None if measurement is incomplete."""
    with PDFIUM_LOCK:
        return _measure_page_words(pdf_path, max_pages)


def _measure_page_words(pdf_path: Path, max_pages: int) -> list[dict[str, Any]] | None:
    try:
        import pypdfium2 as pdfium

        document = pdfium.PdfDocument(str(pdf_path))
    except Exception:  # noqa: BLE001 -- see docstring
        return None
    pages: list[dict[str, Any]] = []
    try:
        for index in range(min(max_pages, len(document))):
            page = document[index]
            width, height = page.get_size()
            textpage = page.get_textpage()
            words: list[tuple[float, float, float, float]] = []
            current: list[float] | None = None
            for position, char in page_characters(textpage):
                if char.isspace() or char in "\x02\ufffe":
                    if current is not None:
                        words.append((current[0], current[1], current[2], current[3]))
                        current = None
                    continue
                left, bottom, right, top = textpage.get_charbox(position, loose=True)
                box = [left, height - top, right, height - bottom]
                if current is None:
                    current = box
                else:
                    current = [
                        min(current[0], box[0]),
                        min(current[1], box[1]),
                        max(current[2], box[2]),
                        max(current[3], box[3]),
                    ]
            if current is not None:
                words.append((current[0], current[1], current[2], current[3]))
            pages.append({"width": float(width), "height": float(height), "words": words})
    except Exception:  # noqa: BLE001 -- see docstring
        return None
    finally:
        document.close()
    return pages


def _render_pdf_pages(pdf_path: Path, out_dir: Path, first: int, last: int) -> list[Path]:
    """PNG files for pages first..last (1-based, clipped to the document).
    PDFium renders them, so nothing outside Python is needed -- poppler is
    not something a Windows machine has."""
    with PDFIUM_LOCK:
        return _render_locked(pdf_path, out_dir, first, last)


def _render_locked(pdf_path: Path, out_dir: Path, first: int, last: int) -> list[Path]:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(pdf_path))
    files: list[Path] = []
    try:
        init_static_forms(document)
        for number in range(max(first, 1), min(last, len(document)) + 1):
            image = document[number - 1].render(scale=_PREVIEW_DPI / 72).to_pil()
            target = out_dir / f"page-{number:04d}.png"
            image.save(target)
            files.append(target)
    finally:
        document.close()
    return files


def render_all_page_previews(
    file_path: Path,
    state_dir: Path | None,
    max_pages: int = 8,
    layout: list[dict[str, Any]] | None = None,
) -> tuple[list[str], str | None]:
    """Every page of `file_path` up to `max_pages`, each its own PNG: a first-page check missed a
    deck whose title slide looked fine and whose other slides were plain bullet lists. A large
    deck's every slide is not worth the tokens of reviewing each. `layout` receives the words of
    each page when the file was drawn through its PDF. `([], reason)` when skipped; never
    raises."""
    return _previews(file_path, state_dir, 1, max_pages, layout)


# Three across keeps a sheet under the 1568-pixel long edge ViewImage and the reviewer shrink
# to, with a 16:9 slide still about 500 pixels wide: titles, layout and contrast stay readable.
_SHEET_COLUMNS = 3
_SHEET_PER_SHEET = 9
_SHEET_TILE_WIDTH = 500
_SHEET_GAP = 12
# Up to so many slides: the columns and the width of each.
_LOOK_SIZES = (
    (1, (1, 1100)),
    (4, (2, 760)),
    (_SHEET_PER_SHEET, (_SHEET_COLUMNS, _SHEET_TILE_WIDTH)),
)
LOOK_AT_MOST = _SHEET_PER_SHEET
# A result's picture for the model itself and its opaque revision receipt.
LOOK = "_look"
# On an image block the model did not ask for: only a model known to take pictures gets it.
UNASKED_PICTURE = "unasked"
_SHEET_LABEL = 22


def contact_sheets(names: list[str], state_dir: Path | None) -> list[str]:
    """`names` (previews under `state_dir/previews/`) drawn small in numbered grids, nine to a
    sheet, saved beside them: one look at a sheet replaces nine. The model opened a deck's
    previews one per reply, and every reply re-sends the whole conversation. `[]` when there is
    nothing to draw or a preview cannot be read; never raises."""
    if state_dir is None or not names:
        return []
    try:
        return _contact_sheets(names, state_dir)
    except (OSError, ValueError):
        return []


def _contact_sheets(names: list[str], state_dir: Path) -> list[str]:
    sheets: list[str] = []
    for start in range(0, len(names), _SHEET_PER_SHEET):
        batch = names[start : start + _SHEET_PER_SHEET]
        pages = checked_previews(state_dir, batch)
        slides = [(n, BytesIO(page.read())) for n, page in enumerate(pages, start + 1)]
        out = BytesIO()
        _sheet(slides, _SHEET_COLUMNS, _SHEET_TILE_WIDTH).save(out, format="PNG")
        sources = {source for page in pages for source in page.sources}
        sheets.append(_publish(state_dir, out.getvalue(), sources))
    return sheets


def _sheet(slides: list[tuple[int, BytesIO]], most_columns: int, width: int) -> Any:
    from PIL import Image, ImageDraw

    tiles = []
    for _, file in slides:
        with Image.open(file) as page:
            tile = page.convert("RGB")
        tile.thumbnail((width, width))
        tiles.append(tile)
    cell_height = max(tile.height for tile in tiles) + _SHEET_LABEL
    rows = -(-len(tiles) // most_columns)
    columns = min(len(tiles), most_columns)
    size = columns * (width + _SHEET_GAP), rows * (cell_height + _SHEET_GAP)
    sheet = Image.new("RGB", (size[0] + _SHEET_GAP, size[1] + _SHEET_GAP), "#9AA0A6")
    draw = ImageDraw.Draw(sheet)
    for index, ((number, _), tile) in enumerate(zip(slides, tiles, strict=True)):
        row, column = divmod(index, most_columns)
        x = _SHEET_GAP + column * (width + _SHEET_GAP)
        y = _SHEET_GAP + row * (cell_height + _SHEET_GAP)
        draw.text((x, y + 3), f"Slide {number}", fill="#000000")
        sheet.paste(tile, (x, y + _SHEET_LABEL))
    return sheet


def picture_of_slides(slides: list[tuple[int, str]], state_dir: Path) -> str | None:
    """The numbered previews in one picture as a data URL, each as large as fits for so many:
    body text is readable up to four, titles and layout up to nine. None when one can't be read."""
    columns, width = next(size for most, size in _LOOK_SIZES if len(slides) <= most)
    out = BytesIO()
    try:
        pages = checked_previews(state_dir, [name for _, name in slides])
        files = [(n, BytesIO(p.read())) for (n, _), p in zip(slides, pages, strict=True)]
        _sheet(files, columns, width).save(out, format="PNG", optimize=True)
    except (OSError, ValueError):
        return None
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def render_single_page_preview(
    file_path: Path, state_dir: Path | None, page: int, *, source: Path | None = None
) -> tuple[str | None, str | None]:
    """Page `page` (1-based) alone, for the approval card's preview of the one slide an edit
    targets, without drawing the pages before it as images. `(None, reason)` on any failure,
    a page out of range included; never raises."""
    names, reason = _previews(file_path, state_dir, page, page, source=source)
    return (names[0] if names else None), reason
