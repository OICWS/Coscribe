"""Exercise the standalone PDF tool over its public stdio MCP entry point."""

from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches
from reportlab.pdfgen.canvas import Canvas
from starlette.testclient import TestClient

from coscribe_mcp.http import authenticated_app
from coscribe_mcp.server import create_server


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
        tools = {tool.name: tool for tool in (await session.list_tools()).tools}
        assert set(tools) == {
            "read_pdf",
            "read_docx",
            "read_xlsx",
            "read_pptx",
            "read_text",
            "list_files",
        }
        assert all(tool.annotations and tool.annotations.readOnlyHint for tool in tools.values())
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


def test_authenticated_http_lists_and_reads_office_files(tmp_path: Path) -> None:
    word = Document()
    word.add_paragraph("Pilot plan")
    word.add_table(rows=1, cols=1).cell(0, 0).text = "Owner"
    word.save(tmp_path / "plan.docx")
    slides = Presentation()
    slide = slides.slides.add_slide(slides.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1)).text = "Rollout"
    slides.save(tmp_path / "slides.pptx")
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["Team", "Count"])
    sheet.append(["Operations", 4])
    workbook.save(tmp_path / "counts.xlsx")
    (tmp_path / "notes.md").write_text("Draft\nApproved\n", encoding="utf-8")

    token = "test-only-secret"
    with TestClient(
        authenticated_app(create_server(tmp_path), token), base_url="http://127.0.0.1:8765"
    ) as client:

        def rpc(method: str, params: dict, key: str | None = token):
            headers = {"Accept": "application/json, text/event-stream"}
            if key is not None:
                headers["Authorization"] = f"Bearer {key}"
            return client.post(
                "/mcp",
                headers=headers,
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            )

        assert rpc("tools/list", {}, None).status_code == 401
        assert rpc("tools/list", {}, "wrong").status_code == 401

        def call(name: str, **arguments):
            response = rpc("tools/call", {"name": name, "arguments": arguments})
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "no-store"
            result = response.json()["result"]
            assert result.get("isError") is False, result
            return result["structuredContent"]

        first = call("list_files", limit=2)
        second = call("list_files", offset=first["next_offset"])
        names = {entry["name"] for entry in first["entries"] + second["entries"]}
        assert names == {"plan.docx", "slides.pptx", "counts.xlsx", "notes.md"}
        assert second["next_offset"] is None
        assert call("read_docx", path="plan.docx", start_block=2)["items"][0]["text"] == "Owner"
        assert call("read_pptx", path="slides.pptx")["items"][0]["text"] == "Rollout"
        assert call("read_xlsx", path="counts.xlsx", start_row=2)["rows"] == [["Operations", "4"]]
        assert call("read_text", path="notes.md", start_line=2)["lines"] == ["Approved"]
