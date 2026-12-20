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


@pytest.mark.anyio
async def test_cell_batch_edits_a_copy_only_after_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    table = slide.shapes.add_table(1, 3, 0, 0, Inches(4), Inches(1)).table
    table.cell(0, 0).text = "Sales"
    source = tmp_path / "table.pptx"
    output = tmp_path / "updated.pptx"
    deck.save(source)
    original = source.read_bytes()
    server = create_server(tmp_path, writable=True)
    async with create_connected_server_and_client_session(server) as session:
        read = await session.call_tool("inspect_deck", {"path": source.name})
        assert read.structuredContent
        page = read.structuredContent["slides"][0]
        obj = page["objects"][0]
        assert "cell" in obj["actions"]
        op = {"action": "cell", "slide_id": page["id"], "shape_id": obj["id"], "row": 0}
        batch = [dict(op, col=1, value="**125**"), dict(op, col=2, value="150")]
        request = {
            "path": source.name,
            "revision": read.structuredContent["revision"],
            "output": output.name,
            "operations": batch,
        }
        for invalid in [batch[0], dict(batch[1], col=3), dict(batch[1], row=False)]:
            bad = dict(request, operations=[batch[0], invalid])
            assert (await session.call_tool("edit_deck", bad)).isError
            assert not output.exists()

        write = ZipFile.writestr

        def damage(z: ZipFile, member: str | ZipInfo, data: bytes, *args: Any, **kw: Any) -> None:
            if (
                member.filename if isinstance(member, ZipInfo) else member
            ) == "ppt/slides/slide1.xml":
                data = data.replace(b">Sales<", b">Lost<")
            write(z, member, data, *args, **kw)

        with monkeypatch.context() as patch:
            patch.setattr(ZipFile, "writestr", damage)
            refused = await session.call_tool("edit_deck", request)
        assert refused.isError and "row 0 col 0" in refused.content[0].text
        assert not output.exists() and source.read_bytes() == original
        edited = await session.call_tool("edit_deck", request)

    assert not edited.isError and edited.structuredContent
    assert edited.structuredContent["receipt"]["requested"] == [
        "cell slide 1 shape 2 row 0 col 1",
        "cell slide 1 shape 2 row 0 col 2",
    ]
    row = Presentation(output).slides[0].shapes[0].table.rows[0]
    assert [cell.text for cell in row.cells] == ["Sales", "**125**", "150"]
    assert source.read_bytes() == original


@pytest.mark.anyio
async def test_bounds_copy_preserves_unspecified_axes(tmp_path: Path) -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_textbox(0, 0, Inches(4), Inches(1)).text = "Original"
    source, output = tmp_path / "source.pptx", tmp_path / "resized.pptx"
    deck.save(source)
    before = source.read_bytes()
    server = create_server(tmp_path, writable=True)
    async with create_connected_server_and_client_session(server) as session:
        read = await session.call_tool("inspect_deck", {"path": source.name})
        assert read.structuredContent
        page = read.structuredContent["slides"][0]
        shape = page["objects"][0]
        assert "bounds" in shape["actions"] and shape["bounds_emu"]["width"] == 3657600
        op = {"action": "bounds", "slide_id": page["id"], "shape_id": shape["id"]}
        args = {
            "path": source.name,
            "output": output.name,
            "revision": read.structuredContent["revision"],
        }
        for bad in [{}, {"width": 0}, {"left": True}, {"height": -1}, {"x": 1}]:
            request = dict(args, operations=[dict(op, bounds_emu=bad)])
            assert (await session.call_tool("edit_deck", request)).isError
            assert not output.exists()
        edits = [dict(op, bounds_emu={"top": 321, "height": 800000})]
        result = await session.call_tool("edit_deck", dict(args, operations=edits))
    assert not result.isError and result.structuredContent
    assert result.structuredContent["receipt"]["requested"] == [
        "height slide 1 shape 2",
        "top slide 1 shape 2",
    ]
    changed = Presentation(output).slides[0].shapes[0]
    assert (changed.left, changed.top, changed.width, changed.height) == (0, 321, 3657600, 800000)
    assert changed.text == "Original" and source.read_bytes() == before


@pytest.mark.anyio
async def test_replace_picture_local_copy_checks_image_path_and_keeps_source(
    tmp_path: Path,
) -> None:
    from PIL import Image

    root = tmp_path / "shared"
    root.mkdir()
    old, new = root / "old.png", root / "new.png"
    Image.new("RGB", (30, 12), "red").save(old)
    Image.new("RGB", (10, 20), "blue").save(new)
    (tmp_path / "outside.png").write_bytes(new.read_bytes())
    (root / "invalid.png").write_bytes(b"not a picture")
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i in range(2):
        slide.shapes.add_picture(str(old), Inches(i), 0, Inches(1), Inches(1))
    source = root / "input.pptx"
    output = root / "copy.pptx"
    deck.save(source)
    original = source.read_bytes()
    server = create_server(root, writable=True)
    async with create_connected_server_and_client_session(server) as session:
        read = await session.call_tool("inspect_deck", {"path": source.name})
        assert read.structuredContent
        page = read.structuredContent["slides"][0]
        obj = page["objects"][1]
        assert "replace_picture" in obj["actions"]
        op = dict(action="replace_picture", slide_id=page["id"], shape_id=obj["id"], image=new.name)
        args = dict(
            path=source.name, output=output.name, revision=read.structuredContent["revision"]
        )
        for bad in [[dict(op, image="../outside.png")], [dict(op, image="invalid.png")], [op, op]]:
            assert (await session.call_tool("edit_deck", dict(args, operations=bad))).isError
            assert not output.exists() and source.read_bytes() == original
        edited = await session.call_tool("edit_deck", dict(args, operations=[op]))
    assert not edited.isError and edited.structuredContent
    assert edited.structuredContent["receipt"]["requested"] == ["slide 1 shape 3"]
    first, second = Presentation(output).slides[0].shapes
    assert first.image.blob == old.read_bytes()
    assert second.image.blob == new.read_bytes()
    assert source.read_bytes() == original
