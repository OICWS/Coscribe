"""Check Dashboard sources and export a new offline page over local stdio."""

from pathlib import Path
from typing import Any

import anyio
import coscribe_dashboard
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from .workspace import local_entry, scoped_file, scoped_output

EXTENSIONS = frozenset({".html"})


def _check_companions(page: Path) -> None:
    # The engine derives these paths from the page. Check each directory before entering it.
    folder = coscribe_dashboard.dashboard_folder(page)
    data = folder / "data"
    for entry in (folder, folder / "datasets.json", data):
        try:
            if not local_entry(entry):
                raise ToolError("Use a local Dashboard folder and manifest.")
        except FileNotFoundError:
            # The engine reports missing files by name, just as it does on the command line.
            continue
    if data.is_dir():
        for item in data.iterdir():
            if item.suffix.lower() == ".json" and not local_entry(item):
                raise ToolError("Use local Dashboard data files.")


def _run(root: Path, path: str, output: str | None = None) -> dict[str, Any]:
    page = scoped_file(root, path, EXTENSIONS)
    try:
        _check_companions(page)
        if output is None:
            return coscribe_dashboard.check_dashboard(page)
        target = scoped_output(root, output, ".html")
        report = coscribe_dashboard.build_dashboard(page, target)
        if "path" in report:
            report["path"] = target.relative_to(root).as_posix()
        return report
    except OSError:
        raise ToolError("Could not access the Dashboard files.") from None


def register(server: FastMCP, root: Path) -> None:
    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def check_dashboard(path: str) -> dict[str, Any]:
        """Check a Dashboard source page and its datasets without writing a file.
        Give the .html source path relative to the shared folder. Keep its .dashboard
        folder beside it. Inspect ok, errors, row counts by dataset and figure IDs.
        """
        return await anyio.to_thread.run_sync(_run, root, path)


def register_build(server: FastMCP, root: Path) -> None:
    @server.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
    )
    async def build_dashboard(path: str, output: str) -> dict[str, Any]:
        """Check a Dashboard and export it as one offline HTML file.
        Give the source .html path and a new .html output relative to the shared folder.
        Use an existing directory. Inspect ok and errors before sharing the returned path.
        """
        return await anyio.to_thread.run_sync(_run, root, path, output)
