"""`ViewPage`: coscribe sees a Design or Dashboard page as the app draws it, with a report of
what a look catches. The page is served as the design route serves it (`served_page`), so a canvas's
variables, a dashboard's data and the light or dark scheme are all in."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Callable
from contextlib import suppress
from io import BytesIO
from pathlib import Path
from typing import Any

from coscribe_dashboard import (
    DashboardDataError,
    dashboard_folder,
    is_dashboard,
    read_dashboard_data,
    render_dashboard,
)

from .. import tools
from ..runtime import tool_metadata
from ..tools import DesignSystemStore, WorkspaceScope
from .design_canvas import (
    BOARD_INSPECTOR,
    BOARD_LINKS,
    PART_SUFFIX,
    CanvasError,
    canvas_folder,
    canvas_of_page,
    in_scheme,
    is_canvas,
    placed_pictures,
    read_canvas,
    variables_style,
    with_parts,
    with_pictures,
)
from .look_image import _MAX_BYTES, _MAX_PIXELS, image_blocks
from .page_shot import PageShotError, shoot_page

_MAX_BOARDS = 4
_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
_MAX_SIDE = 1568
_PAGE_SIZE = (1280, 800)
_LONGEST_PAGE = 4000


_PARTS = re.compile(r"""<coscribe-part\s+name\s*=\s*["']?([\w-]+)""", re.IGNORECASE)


def _check_page(scope: WorkspaceScope, page: Path) -> None:
    """The workspace's rules on reading, for all that a page is drawn from (decision 0106)."""
    scope.check_page(page, _PARTS, PART_SUFFIX)
    if canvas := canvas_of_page(page):  # its variables are in every board
        scope.check_readable(canvas)
    if not page.is_file() or not is_dashboard(page.read_bytes()):
        return
    folder = dashboard_folder(page)
    names: list[str] = []
    with suppress(DashboardDataError):  # the page then says what is wrong with its data
        names = list(read_dashboard_data(page)["datasets"])
    for data in (folder / "datasets.json", *(folder / "data" / f"{name}.json" for name in names)):
        scope.check_page(data)


def served_page(page: Path, body: bytes, scheme: str | None = None) -> bytes:
    """A page as the app serves it to its frame: a dashboard with its data and chart library, an
    artboard with the parts it places and the picture files it names filled in, its canvas's
    variables last in its head, its links to other artboards handed to the panel and the panel's
    inspector, in a scheme when one is asked for."""
    if is_dashboard(body):
        body = render_dashboard(page, body)
    canvas = canvas_of_page(page)
    if canvas is not None:
        expanded = with_parts(page, body)
        revision = hashlib.sha256(expanded).hexdigest().encode("ascii")
        inspector = BOARD_INSPECTOR.replace(b"__BOARD_REVISION__", revision)
        body = with_pictures(page, expanded)
        try:
            style = variables_style(read_canvas(canvas)) + BOARD_LINKS + inspector
        except CanvasError:
            style = BOARD_LINKS + inspector
        end = body.lower().find(b"</head>")
        body = body[:end] + style + body[end:] if end >= 0 else style + body
    return in_scheme(body, scheme) if scheme else body


class NotSquare(PageShotError):
    """An icon asked of an artboard that is not square."""


def export_board(page: Path, kind: str, scheme: str | None = None) -> bytes:
    """An artboard's page as a file to keep: a PNG at twice its size, or, for a square board (a
    logo, an icon), an .ico holding it at the sizes Windows asks for. Drawn as the app serves it,
    in the computer's own browser."""
    from PIL import Image

    canvas = canvas_of_page(page)
    try:
        boards = read_canvas(canvas)["boards"] if canvas is not None else []
    except CanvasError as exc:
        raise PageShotError(str(exc)) from exc
    board = next((b for b in boards if b["file"].lower() == page.name.lower()), None)
    if board is None:
        raise PageShotError("Only an artboard of a canvas is exported here")
    width, height = int(board["width"]), int(board["height"])
    if kind == "ico" and width != height:
        raise NotSquare("An icon is made from a square artboard")
    # An icon's largest size is 256 px; a smaller board is drawn denser to reach it.
    scale = 2 if kind == "png" else max(1, min(4, -(-256 // width)))
    shot = shoot_page(
        served_page(page, page.read_bytes(), scheme), width, height, fixed=True, scale=scale
    )
    if kind == "png":
        return shot.png
    out = BytesIO()
    with Image.open(BytesIO(shot.png)) as image:
        side = min(image.size)
        sizes = [(s, s) for s in _ICON_SIZES if s <= side] or [(side, side)]
        image.convert("RGBA").save(out, format="ICO", sizes=sizes)
    return out.getvalue()


def _smaller(png: bytes) -> bytes:
    """Neither side over what a vision model reads at full detail: fewer tokens, the same look."""
    from PIL import Image

    with Image.open(BytesIO(png)) as image:
        if max(image.size) <= _MAX_SIDE:
            return png
        image.thumbnail((_MAX_SIDE, _MAX_SIDE))
        out = BytesIO()
        image.save(out, format="PNG", optimize=True)
        return out.getvalue()


def _preview_blocks(png: bytes, name: str) -> list[dict[str, Any]]:
    """Decode only the bytes verified for this handle. Never reopen the managed path."""
    from PIL import Image

    if len(png) > _MAX_BYTES:
        raise ValueError("Preview too large.")
    with Image.open(BytesIO(png), formats=["PNG"]) as image:
        w, h = image.size
        if w * h > _MAX_PIXELS:
            raise ValueError("Preview too large.")
        image.thumbnail((_MAX_SIDE, _MAX_SIDE))
        out = BytesIO()
        image.save(out, format="PNG", optimize=True)
        note = {"path": name, "size": f"{w}x{h}", "shown": f"{image.width}x{image.height}"}
    return [{"type": "text", "text": json.dumps(note)}, _encoded_image(out.getvalue())]


def _image_block(png: bytes) -> dict[str, Any]:
    return _encoded_image(_smaller(png))


def _encoded_image(png: bytes) -> dict[str, Any]:
    data = base64.b64encode(png).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}


def _targets(file: Path, board: str | None) -> tuple[list[dict[str, Any]], list[str]]:
    """What to draw: each artboard of a canvas (or the one named), or the page itself."""
    if not is_canvas(file):
        width, height = _PAGE_SIZE
        return [{"id": None, "page": file, "width": width, "height": height, "fixed": False}], []
    boards = read_canvas(file)["boards"]
    if board is not None:
        boards = [b for b in boards if board in (b["id"], b["title"])]
        if not boards:
            raise ValueError(f"The canvas has no artboard {board!r}")
    folder = canvas_folder(file)
    chosen = [
        {
            "id": b["id"],
            "page": folder / b["file"],
            "width": int(b["width"]),
            "height": int(b["height"]),
            "fixed": True,
        }
        for b in boards[:_MAX_BOARDS]
    ]
    return chosen, [b["id"] for b in boards[_MAX_BOARDS:]]


def _logo_note(file: Path, state_dir: str | Path, thread_id: str) -> str | None:
    """For a canvas: the note when the conversation's system has a logo and no artboard (all of
    them, not only those drawn this time) places it."""
    if not is_canvas(file):
        return None
    folder = canvas_folder(file)
    placed: set[str] = set()
    for board in read_canvas(file)["boards"]:
        page = folder / board["file"]
        if page.is_file():
            placed |= placed_pictures(page, with_parts(page, page.read_bytes()))
    return DesignSystemStore(state_dir).unplaced_logo_for_thread(
        thread_id, placed, where="artboard", folder="canvas folder"
    )


def _look_at_preview(
    state: Path, name: str, scope_for: Callable[[str], WorkspaceScope | None]
) -> list[dict[str, Any]]:
    try:
        (png,) = tools.document_files.preview_bytes(state, [name], scope_for)
        return _preview_blocks(png, name)
    except WorkspaceScope.HeldByRule:
        raise
    except OSError:
        raise ValueError(f"File does not exist: {name}") from None


def build_page_tools(
    scope: Callable[[], WorkspaceScope],
    state_dir: str | Path | None = None,
    thread_id: str | None = None,
    preview_scope: Callable[[], WorkspaceScope | None] | None = None,
) -> list[Callable[..., Any]]:
    """`ViewPage` and `ViewImage`, read only and deferred like the other non-core tools
    (0001). With the
    conversation (`state_dir`, `thread_id`), a canvas is also checked for the logo of the library
    system the conversation started with."""

    def look_at_page(
        path: str, board: str | None = None, scheme: str | None = None
    ) -> list[dict[str, Any]]:
        """Look at a Design canvas, a Dashboard or another .html page as the app draws it: a
        screenshot of each page and a report of script errors, loads the page tried (it has no
        network), a page wider than its board, text over text and text past a board's edge.
        Use it after writing or changing a design or dashboard, before saying it is done, and
        fix what it shows. A canvas shows each artboard (four at most per call; name one with
        `board` to look at it alone).

        Args:
            path: the .design.json canvas, or the .html page.
            board: one artboard of the canvas, by id or title.
            scheme: "light" or "dark", to see the page in that scheme.
        """
        if scheme not in (None, "light", "dark"):
            raise ValueError('scheme is "light" or "dark"')
        file = scope().resolve(path)
        if not file.is_file():
            raise ValueError(f"File does not exist: {path}")
        targets, not_shown = _targets(file, board)
        pages: list[dict[str, Any]] = []
        images: list[dict[str, Any]] = []
        for target in targets:
            page: Path = target["page"]
            _check_page(scope(), page)
            if not page.is_file():
                pages.append({"board": target["id"], "problem": f"{page.name} does not exist"})
                continue
            body = served_page(page, page.read_bytes(), scheme)
            try:
                shot = shoot_page(body, target["width"], target["height"], fixed=target["fixed"])
                if not target["fixed"] and shot.report.get("content_height", 0) > target["height"]:
                    tall = min(int(shot.report["content_height"]), _LONGEST_PAGE)
                    shot = shoot_page(body, target["width"], tall, fixed=False)
            except PageShotError as exc:
                raise ValueError(str(exc)) from exc
            entry = {"size": f"{target['width']}x{target['height']}", **shot.report}
            pages.append({"board": target["id"], **entry} if target["id"] else entry)
            images.append(_image_block(shot.png))
        summary: dict[str, Any] = {"path": path, "pages": pages}
        if not_shown:
            summary["not_shown"] = not_shown
        if state_dir is not None and thread_id and (note := _logo_note(file, state_dir, thread_id)):
            summary["design_system"] = note
        return [{"type": "text", "text": json.dumps(summary, ensure_ascii=False)}, *images]

    def look_at_image(path: str) -> list[dict[str, Any]]:
        """See a picture file with your own eyes: a scan or photo whose words to read, a chart,
        diagram or slide to redraw, a screenshot. Use it whenever a task hands you a picture,
        before working from it, rather than guessing from its pixels in a script. PNG, JPEG, GIF,
        WebP, BMP or TIFF; shrunk to at most 1568 pixels on its long side. Also opens a preview
        a render tool returned (its preview_path or preview name), to check your own work.

        Args:
            path: the picture, relative to the workspace root (or an allowed absolute path),
                a preview's name, or the absolute path of a scratch image a successful
                foreground script saved this turn
        """
        workspace = scope()
        if (
            state_dir is not None
            and Path(path).name == path
            and not (workspace.root / path).exists()
        ):
            return _look_at_preview(
                Path(state_dir),
                path,
                lambda owner: (preview_scope or scope)() if owner == thread_id else None,
            )
        file = workspace.resolve(path, image=True)
        if not file.is_file():
            raise ValueError(f"File does not exist: {path}")
        shown = workspace.relative(file)
        # Give ambiguous ordinary filenames an explicit workspace-relative
        # identity. Managed previews always report their bare handle.
        if WorkspaceScope.preview_name(path) and file == workspace.root / path:
            shown = f"./{path}"
        return image_blocks(file, shown)

    return [
        tool_metadata(look_at_page, name="ViewPage", risk_category="READ", category="documents"),
        tool_metadata(look_at_image, name="ViewImage", risk_category="READ", category="documents"),
    ]
