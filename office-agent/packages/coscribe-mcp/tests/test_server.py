"""The standalone server over its public entry points: stdio as a client starts it, and HTTP."""

from __future__ import annotations

import inspect
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from coscribe_mcp.http import authenticated_app
from coscribe_mcp.server import create_server
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from reportlab.pdfgen.canvas import Canvas
from starlette.testclient import TestClient

_DASHBOARD = Path(__file__).resolve().parents[2] / "coscribe-dashboard/tests/sample"


def _make_pdf(path: Path, *texts: str) -> None:
    canvas = Canvas(str(path))
    for text in texts:
        canvas.drawString(80, 700, text)
        canvas.showPage()
    canvas.save()


@pytest.mark.anyio
async def test_stdio_edits_a_new_copy_like_the_cli(tmp_path: Path) -> None:
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Inches

    root = tmp_path / "shared"
    root.mkdir()
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_textbox(0, 0, Inches(4), Inches(1)).text = "Before"
    source = root / "input.pptx"
    deck.save(source)
    original = source.read_bytes()
    (tmp_path / "input.pptx").write_bytes(original)
    Image.new("RGB", (4, 4), "red").save(tmp_path / "outside.png")

    def cli(*args: str) -> dict[str, Any]:
        command = [
            sys.executable,
            "-c",
            "import sys; from coscribe_pptx.cli import main; sys.exit(main())",
        ]
        return json.loads(subprocess.check_output([*command, *args], cwd=root))

    parameters = StdioServerParameters(
        command=sys.executable, args=["-m", "coscribe_mcp.server", "--root", str(root)]
    )
    async with (
        stdio_client(parameters) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        snapshot = await session.call_tool("inspect_deck", {"path": source.name})
        assert not snapshot.isError and snapshot.structuredContent == cli("inspect", source.name)
        page = snapshot.structuredContent["slides"][0]
        change = {
            "action": "text",
            "slide_id": page["id"],
            "shape_id": page["objects"][0]["id"],
            "value": "After",
        }
        rev = snapshot.structuredContent["revision"]
        batch = root / "changes.json"
        batch.write_text(json.dumps([change]), encoding="utf-8")
        expected = cli(
            "edit", source.name, "cli.pptx", "--operations", batch.name, "--revision", rev
        )
        args = {"path": source.name, "output": "copy.pptx", "revision": rev, "operations": [change]}
        edited = await session.call_tool("edit_deck", args)
        assert not edited.isError and edited.structuredContent
        result = edited.structuredContent
        for key in ("ok", "affected", "changed_members", "diagnostics"):
            assert result[key] == expected[key]
        reopened = cli("inspect", result["path"])
        assert result["revision"] == reopened["revision"]
        assert reopened["slides"] == cli("inspect", "cli.pptx")["slides"]
        assert reopened["slides"][0]["objects"][0]["text"] == "After"
        assert (await session.call_tool("inspect_deck", {"path": "../input.pptx"})).isError
        picture = {"action": "picture", "slide_id": page["id"], "image": "../outside.png"}
        for invalid in (
            {"output": source.name},
            {"output": "cli.pptx"},
            {"output": "../escaped.pptx"},
            {"output": "wrong.txt"},
            {"revision": "0" * 64},
            {"path": "../input.pptx"},
            {"operations": [picture]},
            {"operations": [{**change, "image": "extra.png"}]},
        ):
            request = {**args, "output": "unused.pptx", **invalid}
            assert (await session.call_tool("edit_deck", request)).isError
        assert source.read_bytes() == original
        assert cli("inspect", "cli.pptx")["revision"] == expected["revision"]
        assert not (tmp_path / "escaped.pptx").exists()
        assert not (root / "unused.pptx").exists()


@pytest.mark.anyio
async def test_stdio_reads_page_text_and_enforces_its_root(tmp_path: Path) -> None:
    root = tmp_path / "docs"
    root.mkdir()
    _make_pdf(root / "minutes.pdf", "Project notes", "Decision: approve the pilot")
    (root / "broken.pdf").write_bytes(b"not a PDF")
    outside = tmp_path / "outside.pdf"
    _make_pdf(outside, "Outside")
    try:
        (root / "link.pdf").symlink_to(outside)
    except OSError:
        link = []
    else:
        link = ["link.pdf"]

    parameters = StdioServerParameters(
        command=sys.executable, args=["-m", "coscribe_mcp.server", "--root", str(root)]
    )
    async with (
        stdio_client(parameters) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        tools = {tool.name: tool for tool in (await session.list_tools()).tools}
        assert set(tools) == {
            "list_files",
            "read_pdf",
            "read_sheet",
            "build_deck",
            "edit_deck",
            "check_edit",
            "check_deck",
            "inspect_deck",
            "inspect_docx",
            "edit_docx",
            "inspect_docx_form",
            "fill_docx_form",
            "inspect_xlsx",
            "edit_xlsx",
            "build_dashboard",
            "check_dashboard",
        }
        snapshots = Path(__file__).with_name("tool_schemas")
        for name in (
            "check_edit",
            "inspect_docx",
            "edit_docx",
            "inspect_docx_form",
            "fill_docx_form",
            "inspect_xlsx",
            "edit_xlsx",
        ):
            expected = (snapshots / f"{name}.txt").read_text(encoding="utf-8").strip()
            assert inspect.cleandoc(tools[name].description or "") == expected
            assert tools[name].annotations.openWorldHint is False
        assert tools["edit_docx"].annotations.destructiveHint is False
        assert tools["fill_docx_form"].annotations.destructiveHint is False
        assert tools["edit_xlsx"].annotations.destructiveHint is False
        readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
        limit = (snapshots / "check_edit.txt").read_text(encoding="utf-8").rsplit("\n\n", 1)[-1]
        assert " ".join(limit.split()) in " ".join(readme.split())
        assert {name for name, tool in tools.items() if not tool.annotations.readOnlyHint} == {
            "build_deck",
            "edit_deck",
            "edit_docx",
            "fill_docx_form",
            "edit_xlsx",
            "build_dashboard",
        }
        result = await session.call_tool(
            "read_pdf", {"path": "minutes.pdf", "start_page": 2, "page_count": 1}
        )
        assert not result.isError
        assert result.structuredContent == {
            "pages": [
                {
                    "page": 2,
                    "text": "Decision: approve the pilot",
                    "truncated": False,
                    "cjk_radicals": False,
                }
            ]
        }
        for path in ("../outside.pdf", str(outside), *link):
            denied = await session.call_tool("read_pdf", {"path": path})
            assert denied.isError
        for output in ("../escaped.pptx", str(tmp_path / "absolute.pptx")):
            assert (await session.call_tool("build_deck", {"pages": ".", "output": output})).isError
        assert (await session.call_tool("check_deck", {"path": "../escaped.pptx"})).isError
        broken = await session.call_tool("read_pdf", {"path": "broken.pdf"})
        assert broken.isError
        too_many = await session.call_tool("read_pdf", {"path": "minutes.pdf", "page_count": 21})
        assert too_many.isError


@pytest.mark.anyio
async def test_stdio_exports_only_within_the_shared_folder(tmp_path: Path) -> None:
    root = tmp_path / "shared"
    shutil.copytree(_DASHBOARD, root / "source")
    (root / "source/orders.csv").write_text("city,amount\nParis,12\n", encoding="utf-8")
    shutil.copytree(_DASHBOARD, tmp_path / "private")
    parameters = StdioServerParameters(
        command=sys.executable, args=["-m", "coscribe_mcp.server", "--root", str(root)]
    )
    async with (
        stdio_client(parameters) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        listed = await session.call_tool("list_files", {"path": "source"})
        assert listed.structuredContent == {
            "entries": [
                {"name": "sales.dashboard", "directory": True},
                {"name": "sales.html", "directory": False},
            ],
            "next_offset": None,
        }
        listing = next(
            tool for tool in (await session.list_tools()).tools if tool.name == "list_files"
        )
        assert "host" in listing.description and "CSV" in listing.description
        assert (await session.call_tool("list_files", {"path": ".."})).isError
        source = {"path": "source/sales.html"}
        checked = await session.call_tool("check_dashboard", source)
        assert not checked.isError, checked
        report = {"ok": True, "datasets": {"orders": 2}, "figures": ["total"], "errors": []}
        assert checked.structuredContent == report
        assert not (root / "source/sales.offline.html").exists()
        request = {**source, "output": "report.html"}
        built = await session.call_tool("build_dashboard", request)
        assert built.structuredContent == {**report, "path": "report.html"}
        output = root / "report.html"
        assert "北京" in output.read_text(encoding="utf-8")
        output.write_bytes(b"later edit")
        existing = await session.call_tool("build_dashboard", request)
        assert not existing.structuredContent["ok"]
        assert output.read_bytes() == b"later edit"

        outside = {"path": "../private/sales.html"}
        assert (await session.call_tool("check_dashboard", outside)).isError
        denied = await session.call_tool("build_dashboard", {**outside, "output": "copy.html"})
        assert denied.isError and not (root / "copy.html").exists()
        for name in ("../escaped.html", "missing/file.html", "wrong.txt", "NUL.html"):
            assert (await session.call_tool("build_dashboard", {**source, "output": name})).isError
        assert not (tmp_path / "escaped.html").exists()


def test_http_requires_the_bearer_token_and_lists_only_readable_files(tmp_path: Path) -> None:
    _make_pdf(tmp_path / "a.pdf", "One")
    _make_pdf(tmp_path / "b.pdf", "Two")
    (tmp_path / "notes.md").write_text("Not an engine's format\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "local.xlsx").touch()
    (tmp_path / "local.docx").touch()

    token = "test-only-secret"
    with TestClient(
        authenticated_app(create_server(tmp_path), token), base_url="http://127.0.0.1:8765"
    ) as client:

        def rpc(method: str, params: dict[str, object], key: str | None = token) -> Any:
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

        def call(name: str, **arguments: object) -> dict[str, object]:
            response = rpc("tools/call", {"name": name, "arguments": arguments})
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "no-store"
            result = response.json()["result"]
            assert result.get("isError") is False, result
            content: dict[str, object] = result["structuredContent"]
            return content

        assert rpc(
            "tools/call", {"name": "build_deck", "arguments": {"pages": ".", "output": "out.pptx"}}
        ).json()["result"]["isError"]
        names = {t["name"] for t in rpc("tools/list", {}).json()["result"]["tools"]}
        assert names == {"list_files", "read_pdf", "read_sheet", "check_deck", "check_dashboard"}
        for name in (
            "inspect_docx",
            "edit_docx",
            "inspect_docx_form",
            "fill_docx_form",
            "inspect_xlsx",
            "edit_xlsx",
        ):
            path = "local.docx" if "docx" in name else "local.xlsx"
            denied = rpc("tools/call", {"name": name, "arguments": {"path": path}})
            assert "Unknown tool" in denied.json()["result"]["content"][0]["text"]
        denied = rpc(
            "tools/call",
            {
                "name": "check_edit",
                "arguments": {"before": "local.docx", "after": "local.docx", "scope": []},
            },
        ).json()["result"]
        assert denied["isError"] and "Unknown tool" in denied["content"][0]["text"]
        first = call("list_files", limit=2)
        assert first["entries"] == [
            {"name": "sub", "directory": True},
            {"name": "a.pdf", "directory": False},
        ]
        second = call("list_files", offset=first["next_offset"])
        assert second == {
            "entries": [
                {"name": "b.pdf", "directory": False},
                {"name": "local.xlsx", "directory": False},
            ],
            "next_offset": None,
        }
        assert call("read_pdf", path="b.pdf")["pages"] == [
            {"page": 1, "text": "Two", "truncated": False, "cjk_radicals": False}
        ]
        shutil.copytree(_DASHBOARD, tmp_path / "sales")
        assert call("check_dashboard", path="sales/sales.html")["ok"]
        names = {tool["name"] for tool in rpc("tools/list", {}).json()["result"]["tools"]}
        assert "build_dashboard" not in names
