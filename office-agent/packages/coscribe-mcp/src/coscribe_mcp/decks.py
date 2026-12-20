"""PowerPoint checks, local builds and edits to new copies."""

from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any, Literal

import anyio
import coscribe_pptx
from coscribe_pptx.manifest import MANIFEST
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, StrictInt

from .workspace import local_entry, scoped_file, scoped_output, scoped_path

EXTENSIONS = frozenset({".pptx"})


def _report(root: Path, result: coscribe_pptx.BuildReport) -> dict[str, Any]:
    return {**result.as_dict(), "path": result.path.relative_to(root).as_posix()}


def _build(root: Path, pages: str, output: str) -> dict[str, Any]:
    folder = scoped_path(root, pages)
    if not folder.is_dir():
        raise ToolError("Choose a pages folder.")
    out = scoped_output(root, output, ".pptx")
    # The engine opens page files and its build record before resolving image resources.
    for item in folder.iterdir():
        if item.suffix.lower() in {".svg", ".html"} or item.name.casefold() == MANIFEST:
            if not local_entry(item) or not item.is_file():
                raise ToolError("Use local pages and a local build record.")
    try:
        return _report(root, coscribe_pptx.build_deck(folder, out))
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    except Exception:
        raise ToolError("Could not build this deck. Check the pages and output file.") from None


def register(server: FastMCP, root: Path) -> None:
    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def check_deck(path: str, expected_charts: str = "") -> dict[str, Any]:
        """Check an existing .pptx relative to the shared folder without modifying it.
        Inspect ok and per-slide errors and warnings. No source pages are required.
        charts reports schema and cache vs embedded cells, independently of any preview.
        To check intent supply expected_charts, a JSON array with entries like
        {"slide":1,"shape":2,"chart":"ppt/charts/chart1.xml","workbook":"ppt/embeddings/book.xlsx",
        "series":1,"role":"val","formula":"Sheet1!$B$2:$B$3","values":[135,80]}.
        Use slide and series order from 1, shape ID and exact stored paths and formulas.
        """
        file = scoped_file(root, path, EXTENSIONS)
        try:
            result = await anyio.to_thread.run_sync(coscribe_pptx.check_file, file, expected_charts)
        except Exception:
            raise ToolError("Could not read this presentation.") from None
        return _report(root, result)


def register_local(server: FastMCP, root: Path) -> None:
    # Serialize builds sharing a manifest or output in this local client.
    lock = anyio.Lock()

    @server.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)
    )
    async def build_deck(pages: str, output: str) -> dict[str, Any]:
        """Compile a pages directory of numbered SVG or HTML slides into an editable .pptx.
        Both paths are relative to the shared folder. Use an existing output directory.
        Keep images under pages. Writes build.json there and refuses unrelated or edited output.
        Check ok and per-slide diagnostics before sharing the result.
        """
        async with lock:
            return await anyio.to_thread.run_sync(_build, root, pages, output)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def inspect_deck(path: str) -> dict[str, Any]:
        """List a presentation's revision, slide IDs, shape IDs and permitted edits.
        Use a .pptx path relative to the shared folder. Check reason and per-object refusals.
        """
        file = scoped_file(root, path, EXTENSIONS)
        try:
            snapshot = await anyio.to_thread.run_sync(coscribe_pptx.inspect_file, file)
        except Exception:
            raise ToolError("Could not inspect this presentation.") from None
        return {"ok": True, **asdict(snapshot)}

    @server.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
    )
    async def edit_deck(
        path: str,
        output: str,
        revision: str,
        operations: Annotated[list[Operation], Field(min_length=1)],
    ) -> dict[str, Any]:
        """Apply inspected edits to a new .pptx copy without replacing any file.
        Use the revision and IDs from inspect_deck. Paths including pictures are relative
        to the shared folder. Text is one line, fill is #RRGGBB and picture adds an image.
        Use replace_picture with an inspected shape_id and local image path to keep its frame.
        For bounds, set only changed left, top, width or height in bounds_emu.
        Use absolute integer EMUs (914400 per inch) and positive dimensions.
        For an editable table use cell with zero-based row and col and literal text in value.
        """
        return await anyio.to_thread.run_sync(_edit, root, path, output, revision, operations)


class _Slide(BaseModel, extra="forbid"):
    slide_id: StrictInt


class Change(_Slide):
    action: Literal["text", "fill"]
    shape_id: StrictInt
    value: str


class Frame(BaseModel, extra="forbid"):
    left: StrictInt | None = None
    top: StrictInt | None = None
    width: StrictInt | None = Field(default=None, gt=0)
    height: StrictInt | None = Field(default=None, gt=0)


class BoundsChange(_Slide):
    action: Literal["bounds"]
    shape_id: StrictInt
    bounds_emu: Frame


class Cell(_Slide):
    action: Literal["cell"]
    shape_id: StrictInt
    row: StrictInt = Field(ge=0)
    col: StrictInt = Field(ge=0)
    value: str


class Delete(_Slide):
    action: Literal["delete"]
    shape_id: StrictInt


class Picture(_Slide):
    action: Literal["picture"]
    image: str


class ReplacePicture(_Slide):
    action: Literal["replace_picture"]
    shape_id: StrictInt
    image: str


Operation = Annotated[
    Change | BoundsChange | Cell | Delete | Picture | ReplacePicture, Field(discriminator="action")
]
_IMAGES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff"})


def _operation(root: Path, op: Operation) -> coscribe_pptx.EditOperation:
    if isinstance(op, BoundsChange):
        return coscribe_pptx.EditOperation(
            op.slide_id,
            op.action,
            op.shape_id,
            bounds_emu=coscribe_pptx.Bounds(**op.bounds_emu.model_dump()),
        )
    if isinstance(op, (Picture, ReplacePicture)):
        image = scoped_file(root, op.image, _IMAGES)
        return coscribe_pptx.EditOperation(
            op.slide_id,
            op.action,
            op.shape_id if isinstance(op, ReplacePicture) else None,
            image=coscribe_pptx.read_picture(image),
        )
    return coscribe_pptx.EditOperation(**op.model_dump())


def _edit(
    root: Path, path: str, output: str, revision: str, operations: list[Operation]
) -> dict[str, Any]:
    source = scoped_file(root, path, EXTENSIONS)
    target = scoped_output(root, output, ".pptx")
    try:
        batch = [_operation(root, item) for item in operations]
        result = coscribe_pptx.edit_copy(source, target, revision, batch)
    except ToolError:
        raise
    except FileExistsError:
        raise ToolError("Choose a new output file.") from None
    except coscribe_pptx.VerificationError as exc:
        raise ToolError(str(exc)) from None
    except coscribe_pptx.StaleRevision:
        raise ToolError("Inspect the current presentation again before editing.") from None
    except Exception:
        raise ToolError("Could not apply the edits. Check permitted actions and output.") from None
    return {
        "ok": True,
        "path": target.relative_to(root).as_posix(),
        "revision": result.revision,
        "affected": result.affected,
        "changed_members": result.changed_members,
        "diagnostics": result.diagnostics,
        "receipt": result.receipt,
    }
