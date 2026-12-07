"""Start CoScribe MCP over stdio or authenticated Streamable HTTP."""

from __future__ import annotations

import argparse
import os
from itertools import islice
from pathlib import Path
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field
from pypdfium2 import PdfiumError

from .office import register_office_tools
from .pdf import pdf_page_texts
from .workspace import SUPPORTED, office_file, scoped_path

_MAX_PAGES = 20
_MAX_PAGE_CHARACTERS = 8_000


class PdfPage(BaseModel):
    page: int
    text: str
    truncated: bool


class PdfText(BaseModel):
    pages: list[PdfPage]


def create_server(root: Path) -> FastMCP:
    root = root.expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("The PDF root must be a directory.")
    server = FastMCP(
        "CoScribe",
        host="127.0.0.1",
        stateless_http=True,
        json_response=True,
    )
    register_office_tools(server, root)
    _register_file_tools(server, root)

    @server.tool(
        name="read_pdf",
        title="Read PDF",
        annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False),
    )
    def read_pdf(
        path: str,
        start_page: Annotated[int, Field(ge=1)] = 1,
        page_count: Annotated[int, Field(ge=1, le=_MAX_PAGES)] = 5,
    ) -> PdfText:
        """Extract selectable PDF text with 1-based physical page numbers.

        Provide a path relative to the configured PDF folder. Increase start_page to read
        subsequent pages. A scan without a text layer returns empty text. Long pages are
        marked truncated when their text exceeds 8,000 characters.
        """
        try:
            file = office_file(root, path, frozenset({".pdf"}))
            pages = pdf_page_texts(file, start_page, start_page + page_count - 1)
        except PdfiumError:
            raise ToolError("The PDF could not be opened or read.") from None
        except (OSError, RuntimeError, ValueError):
            raise ToolError("The PDF is unavailable or could not be read.") from None
        return PdfText(
            pages=[
                PdfPage(
                    page=page,
                    text=text[:_MAX_PAGE_CHARACTERS],
                    truncated=len(text) > _MAX_PAGE_CHARACTERS,
                )
                for page, text in pages
            ]
        )

    return server


class FileEntry(BaseModel):
    name: str
    directory: bool


class DirectoryEntries(BaseModel):
    entries: list[FileEntry]
    next_offset: int | None


class TextLines(BaseModel):
    start_line: int
    lines: list[str]
    truncated: bool


def _register_file_tools(server: FastMCP, root: Path) -> None:
    annotations = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

    @server.tool(title="List Office Files", annotations=annotations)
    def list_files(
        path: str = ".",
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=100)] = 50,
    ) -> DirectoryEntries:
        """List folders and supported files one directory at a time."""
        folder = scoped_path(root, path)
        if not folder.is_dir():
            raise ToolError("Choose a directory.")
        try:
            entries = sorted(
                (
                    FileEntry(name=item.name, directory=item.is_dir())
                    for item in folder.iterdir()
                    if not item.name.startswith(".")
                    and not item.is_symlink()
                    and (item.is_dir() or (item.is_file() and item.suffix.lower() in SUPPORTED))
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

    @server.tool(title="Read Text File", annotations=annotations)
    def read_text(
        path: str,
        start_line: Annotated[int, Field(ge=1)] = 1,
        line_count: Annotated[int, Field(ge=1, le=100)] = 40,
    ) -> TextLines:
        """Read lines from a UTF-8 Markdown, CSV or plain text file."""
        file = office_file(root, path, frozenset({".md", ".txt", ".csv"}))
        try:
            with file.open(encoding="utf-8-sig") as source:
                lines = [
                    line.rstrip("\n")
                    for line in islice(source, start_line - 1, start_line - 1 + line_count)
                ]
        except (OSError, UnicodeError):
            raise ToolError("The file could not be read as UTF-8 text.") from None
        return TextLines(
            start_line=start_line,
            lines=[line[:1_000] for line in lines],
            truncated=any(len(line) > 1_000 for line in lines),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Folder shared with clients")
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    parser.add_argument("--port", type=int, default=8765, help="Loopback HTTP port")
    args = parser.parse_args()
    try:
        server = create_server(args.root)
    except (OSError, RuntimeError, ValueError):
        parser.error("--root must be an existing directory")
    if args.transport == "stdio":
        server.run(transport="stdio")
        return

    token = os.environ.get("COSCRIBE_MCP_TOKEN", "")
    if not token or not token.isascii() or not token.isprintable() or any(map(str.isspace, token)):
        parser.error("HTTP requires COSCRIBE_MCP_TOKEN to contain a nonempty ASCII bearer token")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    import uvicorn

    from .http import authenticated_app

    uvicorn.run(authenticated_app(server, token), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
