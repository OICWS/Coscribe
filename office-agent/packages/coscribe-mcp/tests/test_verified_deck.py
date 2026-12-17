"""PPTX Editing uses the engine's verification before publishing a local copy."""

from pathlib import Path
from typing import Any
from zipfile import ZipFile, ZipInfo

import pytest
from coscribe_mcp.server import create_server
from coscribe_pptx import inspect_deck
from mcp.shared.memory import create_connected_server_and_client_session
from pptx import Presentation
from pptx.util import Inches


@pytest.mark.skip(reason="Waiting for #1553 to register edit_deck and forward its receipt")
@pytest.mark.anyio
async def test_local_edit_deck_checks_the_copy_and_returns_a_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_textbox(0, 0, Inches(4), Inches(1)).text = "Before"
    source, output = tmp_path / "original.pptx", tmp_path / "edited.pptx"
    deck.save(source)
    original = source.read_bytes()
    snapshot = inspect_deck(original)
    page = snapshot.slides[0]
    operation = {
        "slide_id": page.id,
        "shape_id": page.objects[0].id,
        "action": "text",
        "value": "After",
    }
    args = {
        "path": source.name,
        "revision": snapshot.revision,
        "operations": [operation],
        "output": output.name,
    }

    write = ZipFile.writestr

    def rewrite_master(
        archive: ZipFile, member: str | ZipInfo, data: bytes, *args: Any, **kw: Any
    ) -> None:
        name = member.filename if isinstance(member, ZipInfo) else member
        if name == "ppt/slideMasters/slideMaster1.xml":
            data = data.replace(b'<a:schemeClr val="bg1"/>', b'<a:schemeClr val="bg2"/>', 1)
        write(archive, member, data, *args, **kw)

    server = create_server(tmp_path, writable=True)
    assert "edit_deck" in {tool.name for tool in await server.list_tools()}
    async with create_connected_server_and_client_session(server) as session:
        with monkeypatch.context() as patch:
            patch.setattr(ZipFile, "writestr", rewrite_master)
            refused = await session.call_tool("edit_deck", args)
        assert refused.isError
        message = refused.content[0].text
        assert "collateral" in message and "slideMaster1.xml" in message
        assert source.read_bytes() == original and not output.exists()
        edited = await session.call_tool("edit_deck", args)

    assert not edited.isError and edited.structuredContent
    assert source.read_bytes() == original
    assert Presentation(output).slides[0].shapes[0].text == "After"
    assert edited.structuredContent["receipt"] == {
        "requested": ["text slide 1 shape 2"],
        "allowed_consequences": [],
        "collateral": [],
    }
