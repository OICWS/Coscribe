"""Local stdio entry point for CoScribe's MCP tools."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field
from pypdfium2 import PdfiumError

from .pdf import pdf_page_texts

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
    server = FastMCP("CoScribe")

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
            relative = Path(path)
            if relative.anchor:
                raise ToolError("Use a path relative to the configured PDF folder.")
            file = (root / relative).resolve(strict=True)
            if not file.is_relative_to(root):
                raise ToolError("The PDF must be inside the configured folder.")
            if file.suffix.lower() != ".pdf" or not file.is_file():
                raise ToolError("Choose an existing PDF file.")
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Folder containing readable PDFs")
    args = parser.parse_args()
    try:
        server = create_server(args.root)
    except (OSError, RuntimeError, ValueError):
        parser.error("--root must be an existing directory")
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
