"""Local PPTX Pages builds and read-only checks."""

from pathlib import Path
from typing import Any

import anyio
import coscribe_pptx
from coscribe_pptx.manifest import MANIFEST
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from .workspace import local_entry, relative_path, scoped_file, scoped_path

EXTENSIONS = frozenset({".pptx"})


def _report(root: Path, result: coscribe_pptx.BuildReport) -> dict[str, Any]:
    return {**result.as_dict(), "path": result.path.relative_to(root).as_posix()}


def _build(root: Path, pages: str, output: str) -> dict[str, Any]:
    folder = scoped_path(root, pages)
    target = relative_path(output)
    if not folder.is_dir() or target.suffix.lower() != ".pptx":
        raise ToolError("Choose a pages folder and a .pptx output.")
    out = scoped_path(root, str(target.parent)) / target.name
    if out.is_symlink() or (out.exists() and (not out.is_file() or not local_entry(out))):
        raise ToolError("Choose a regular output file.")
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
    async def check_deck(path: str) -> dict[str, Any]:
        """Check an existing .pptx relative to the shared folder without modifying it.
        Inspect ok and per-slide errors and warnings. No source pages are required.
        """
        file = scoped_file(root, path, EXTENSIONS)
        try:
            result = await anyio.to_thread.run_sync(coscribe_pptx.check_file, file)
        except Exception:
            raise ToolError("Could not read this presentation.") from None
        return _report(root, result)


def register_build(server: FastMCP, root: Path) -> None:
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
