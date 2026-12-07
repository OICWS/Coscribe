"""`coscribe_pdf` as MCP tools."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Annotated

import anyio.to_thread
from coscribe_pdf import read_pages
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field
from pypdfium2 import PdfiumError

from .workspace import scoped_file

EXTENSIONS = frozenset({".pdf"})
_MAX_PAGES = 20
_MAX_PAGE_CHARACTERS = 8_000


class PdfPage(BaseModel):
    page: int
    text: str
    truncated: bool
    cjk_radicals: bool


class PdfText(BaseModel):
    pages: list[PdfPage]


def register(server: FastMCP, root: Path) -> None:
    @server.tool(
        title="Read PDF",
        annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False),
    )
    async def read_pdf(
        path: str,
        start_page: Annotated[int, Field(ge=1)] = 1,
        page_count: Annotated[int, Field(ge=1, le=_MAX_PAGES)] = 5,
    ) -> PdfText:
        """Extract selectable PDF text with 1-based physical page numbers.

        Provide a path relative to the shared folder. Increase start_page to read later
        pages. A scan without a text layer returns empty text. A page is marked truncated
        when its text exceeds 8,000 characters. cjk_radicals marks a page whose text layer
        turns Chinese characters into look-alike radicals (⽬ for 目): quote from the page
        image or say so, because the text will not match a search.
        """
        file = scoped_file(root, path, EXTENSIONS)
        try:
            # PDFium holds the thread for the whole read; off the event loop, other HTTP
            # clients keep being served meanwhile.
            pages = await anyio.to_thread.run_sync(
                partial(read_pages, file, start_page, start_page + page_count - 1)
            )
        except PdfiumError:
            raise ToolError("The PDF could not be opened or read.") from None
        except (OSError, RuntimeError, ValueError):
            raise ToolError("The PDF is unavailable or could not be read.") from None
        return PdfText(
            pages=[
                PdfPage(
                    page=page.number,
                    text=page.text[:_MAX_PAGE_CHARACTERS],
                    truncated=len(page.text) > _MAX_PAGE_CHARACTERS,
                    cjk_radicals=page.cjk_radicals,
                )
                for page in pages
            ]
        )
