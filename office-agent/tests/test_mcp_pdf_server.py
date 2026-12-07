"""Exercise the standalone PDF tool over its public stdio MCP entry point."""

from __future__ import annotations

import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from reportlab.pdfgen.canvas import Canvas


def _make_pdf(path: Path) -> None:
    canvas = Canvas(str(path))
    for text in ("Project notes", "Decision: approve the pilot"):
        canvas.drawString(80, 700, text)
        canvas.showPage()
    canvas.save()


async def test_pdf_server_reads_page_text_and_enforces_its_root(tmp_path: Path) -> None:
    root = tmp_path / "docs"
    root.mkdir()
    _make_pdf(root / "minutes.pdf")
    (root / "broken.pdf").write_bytes(b"not a PDF")
    outside = tmp_path / "outside.pdf"
    _make_pdf(outside)
    try:
        (root / "link.pdf").symlink_to(outside)
    except OSError:
        link = []
    else:
        link = ["link.pdf"]

    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "coscribe_mcp.server", "--root", str(root)],
    )
    async with (
        stdio_client(parameters) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        [tool] = (await session.list_tools()).tools
        assert tool.name == "read_pdf" and tool.annotations and tool.annotations.readOnlyHint
        result = await session.call_tool(
            "read_pdf", {"path": "minutes.pdf", "start_page": 2, "page_count": 1}
        )
        assert not result.isError
        assert result.structuredContent == {
            "pages": [{"page": 2, "text": "Decision: approve the pilot", "truncated": False}]
        }
        for path in ("../outside.pdf", str(outside), *link):
            denied = await session.call_tool("read_pdf", {"path": path})
            assert denied.isError
        broken = await session.call_tool("read_pdf", {"path": "broken.pdf"})
        assert broken.isError
        too_many = await session.call_tool("read_pdf", {"path": "minutes.pdf", "page_count": 21})
        assert too_many.isError
