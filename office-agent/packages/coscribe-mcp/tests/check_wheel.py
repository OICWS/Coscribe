"""Verify the standalone wheels (engine and adapter) from an environment without the app."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import shutil
from importlib.metadata import metadata, version
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PACKAGE = Path(__file__).resolve().parents[1]
FIXTURE = PACKAGE.parents[1] / "frontend/tests/e2e/fixtures/sample.pdf"


async def check() -> None:
    assert importlib.util.find_spec("coscribe") is None
    manifest = json.loads((PACKAGE / "server.json").read_text(encoding="utf-8"))
    (package,) = manifest["packages"]
    installed = metadata(package["identifier"])
    assert installed["Version"] == package["version"] == manifest["version"]
    assert f"mcp-name: {manifest['name']}" in str(installed.get_payload())
    for engine in (
        "coscribe-dashboard",
        "coscribe-pdf",
        "coscribe-pptx",
        "coscribe-xlsx",
        "coscribe-docx",
    ):
        pin = "0.1.0" if engine in ("coscribe-dashboard", "coscribe-pdf") else package["version"]
        assert version(engine) == pin
        assert f"{engine}=={pin}" in installed.get_all("Requires-Dist")
    command = shutil.which("coscribe-mcp")
    assert command is not None, "The standalone package did not install its command"

    with TemporaryDirectory(prefix="coscribe mcp ") as directory:
        shutil.copyfile(FIXTURE, Path(directory) / "review notes.pdf")
        parameters = StdioServerParameters(command=command, args=["--root", directory])
        async with (
            stdio_client(parameters) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            assert set(tools) == {
                "list_files",
                "read_pdf",
                "build_deck",
                "check_deck",
                "check_edit",
                "inspect_deck",
                "edit_deck",
                "build_dashboard",
                "check_dashboard",
            }, tools
            for document in ("README.md", "CHANGELOG.md"):
                text = (PACKAGE / document).read_text(encoding="utf-8")
                for name, tool in tools.items():
                    summary = (tool.description or "").splitlines()[0].strip()
                    assert any(
                        f"`{name}`" in line and summary in line for line in text.splitlines()
                    ), (document, name, summary)
            listed = await session.call_tool("list_files", {})
            assert not listed.isError and listed.structuredContent == {
                "entries": [{"name": "review notes.pdf", "directory": False}],
                "next_offset": None,
            }, listed
            page = await session.call_tool(
                "read_pdf", {"path": "review notes.pdf", "start_page": 2, "page_count": 1}
            )
            assert not page.isError and page.structuredContent == {
                "pages": [
                    {"page": 2, "text": "Page two", "truncated": False, "cjk_radicals": False}
                ],
            }, page
            pages = Path(directory) / "slides"
            pages.mkdir()
            (pages / "01.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">'
                '<text x="100" y="120" font-size="32">Quarterly results</text></svg>',
                encoding="utf-8",
            )
            built = await session.call_tool("build_deck", {"pages": "slides", "output": "q1.pptx"})
            assert not built.isError, built
            checked = await session.call_tool("check_deck", {"path": "q1.pptx"})
            for result in (built, checked):
                assert not result.isError and result.structuredContent["ok"], result
                assert result.structuredContent["slides"] == 1
                assert result.structuredContent["path"] == "q1.pptx"
            sample = PACKAGE.parent / "coscribe-dashboard/tests/sample"
            shutil.copytree(sample, Path(directory) / "sales")
            source = {"path": "sales/sales.html"}
            checked = await session.call_tool("check_dashboard", source)
            assert not checked.isError and checked.structuredContent["ok"], checked
            built = await session.call_tool("build_dashboard", {**source, "output": "sales.html"})
            assert not built.isError and built.structuredContent == {
                **checked.structuredContent,
                "path": "sales.html",
            }, built
            assert "window.coscribe=" in Path(directory, "sales.html").read_text(encoding="utf-8")
    print("Read PDF page 2, built and checked a presentation and a Dashboard over stdio.")


if __name__ == "__main__":
    asyncio.run(check())
