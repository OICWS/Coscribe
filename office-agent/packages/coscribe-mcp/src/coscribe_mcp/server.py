"""Start Coscribe MCP over stdio or authenticated Streamable HTTP."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import comparison, dashboards, decks, pdf, sheets, word
from .workspace import local_entry, scoped_path

# One entry per engine adapter; the next engine adds its module here.
_ENGINES = (pdf, decks, dashboards, sheets)
SUPPORTED = frozenset().union(*(engine.EXTENSIONS for engine in _ENGINES))


class FileEntry(BaseModel):
    name: str
    directory: bool


class DirectoryEntries(BaseModel):
    entries: list[FileEntry]
    next_offset: int | None


def create_server(root: Path, *, writable: bool = False) -> FastMCP:
    root = root.expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("The shared folder must be a directory.")
    server = FastMCP("Coscribe", host="127.0.0.1", stateless_http=True, json_response=True)
    _register_list_files(server, root, SUPPORTED | comparison.EXTENSIONS if writable else SUPPORTED)
    for engine in _ENGINES:
        engine.register(server, root)
    if writable:
        comparison.register_local(server, root)
        decks.register_local(server, root)
        sheets.register_local(server, root)
        word.register_local(server, root)
        dashboards.register_build(server, root)
    return server


def _register_list_files(server: FastMCP, root: Path, extensions: frozenset[str]) -> None:
    @server.tool(
        title="List Files",
        annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False),
    )
    def list_files(
        path: str = ".",
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=100)] = 50,
    ) -> DirectoryEntries:
        """List folders and the files Coscribe can read, one directory at a time.

        Stay inside the shared folder. Dashboard HTML pages and their .dashboard folders
        appear here. Use the host's file tools in that folder to read CSV and JSON sources.
        """
        folder = scoped_path(root, path)
        if not folder.is_dir():
            raise ToolError("Choose a directory.")
        try:
            entries = sorted(
                (
                    FileEntry(name=item.name, directory=item.is_dir())
                    for item in folder.iterdir()
                    if not item.name.startswith(".")
                    and local_entry(item)
                    and (item.is_dir() or (item.is_file() and item.suffix.lower() in extensions))
                ),
                key=lambda entry: (not entry.directory, entry.name.casefold(), entry.name),
            )
        except OSError:
            raise ToolError("The directory could not be listed.") from None
        end = offset + limit
        return DirectoryEntries(
            entries=entries[offset:end],
            next_offset=end if end < len(entries) else None,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Folder shared with clients")
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    parser.add_argument("--port", type=int, default=8765, help="Loopback HTTP port")
    args = parser.parse_args()
    try:
        server = create_server(args.root, writable=args.transport == "stdio")
    except (OSError, RuntimeError, ValueError):
        parser.error("--root must be an existing directory")
    if args.transport == "stdio":
        server.run(transport="stdio")
        return

    token = os.environ.get("COSCRIBE_MCP_TOKEN", "")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    import uvicorn

    from .http import authenticated_app

    try:
        app = authenticated_app(server, token)
    except ValueError as exc:
        parser.error(str(exc))
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
