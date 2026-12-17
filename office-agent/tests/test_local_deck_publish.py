"""A local MCP build and a panel edit compete for one pages folder (#1261)."""

import asyncio
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from coscribe_pptx import build
from coscribe_pptx.manifest import (
    MANIFEST,
    archive_digest,
    package_digest,
    read_manifest,
    slide_hashes,
    source_hash,
)
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent
from pptx import Presentation

from coscribe.tools.office.pptx import DeckChangedError, save_slide, slide_parts
from coscribe.tools.office.pptx.engine import panel_revision

from .test_deck_edit import _deck
from .test_deck_engine_template import _page

_PACKAGES = Path(__file__).resolve().parents[1] / "packages"


def _consistent(deck: Path, title: str) -> None:
    pages = deck.parent / "pages"
    record = read_manifest(pages / MANIFEST)
    assert record["deck"] == str(deck.resolve())
    assert record["package"] == package_digest(deck)
    assert record["archive"] == archive_digest(deck, record["package"])
    (page,) = record["pages"]
    assert slide_hashes(deck) == [page["slide"]]
    assert source_hash((pages / page["page"]).read_text(encoding="utf-8")) == page["source"]
    (slide,) = Presentation(deck).slides
    assert title in [shape.text for shape in slide.shapes if shape.has_text_frame]


async def _compete_over_stdio(root: Path) -> None:
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "coscribe_mcp.server", "--root", str(root)],
        env={"PYTHONPATH": os.pathsep.join(str(p) for p in _PACKAGES.glob("*/src"))},
    )
    async with (
        asyncio.timeout(60),
        # The SDK default can retain pytest's already closed collection-time capture stream.
        stdio_client(server, errlog=sys.stderr) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        for output, refusal in (("../outside.pptx", "relative"), ("deck.pptx", "deck conflict")):
            result = await session.call_tool("build_deck", {"pages": "pages", "output": output})
            assert result.isError, result
            assert any(
                isinstance(item, TextContent) and refusal in item.text.lower()
                for item in result.content
            ), result


def test_panel_holds_the_claim_through_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "shared"
    outside = tmp_path / "outside.pptx"
    outside.write_bytes(b"unrelated")
    deck = _deck(root, ("01-title.svg", _page()))
    slide = slide_parts(deck, 0, root)
    publish = panel_revision._publish
    files = [deck, root / "pages" / MANIFEST, root / "pages/01-title.svg"]
    base = {file: file.read_bytes() for file in files}
    attempts = []

    def race(*args: Any) -> None:
        # A separate stdio host starts just after the panel's last comparison.
        asyncio.run(_compete_over_stdio(root))
        assert outside.read_bytes() == b"unrelated"
        assert {file: file.read_bytes() for file in files} == base
        attempts.append(True)
        publish(*args)

    monkeypatch.setattr(panel_revision, "_publish", race)
    save_slide(
        deck,
        0,
        source=slide["source"].replace("第三季度汇报", "Edited"),
        version=slide["version"],
        resource_root=root,
    )
    assert attempts == [True]
    assert "Edited" in slide_parts(deck, 0, root)["source"]
    _consistent(deck, "Edited")


def test_local_build_excludes_the_panel_and_keeps_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(_PACKAGES / "coscribe-mcp" / "src"))
    from coscribe_mcp.decks import _build
    from mcp.server.fastmcp.exceptions import ToolError

    deck = _deck(tmp_path, ("01-title.svg", _page()))
    slide = slide_parts(deck, 0, tmp_path)
    compile_pages = build.compile_sources
    attempts = []

    def race(*args: Any, **kwargs: Any) -> Any:
        with pytest.raises(DeckChangedError, match="conflict"):
            save_slide(
                deck,
                0,
                source=slide["source"].replace("第三季度汇报", "Edited"),
                version=slide["version"],
                resource_root=tmp_path,
            )
        attempts.append(True)
        return compile_pages(*args, **kwargs)

    monkeypatch.setattr(build, "compile_sources", race)
    with pytest.raises(ToolError, match="relative"):
        _build(tmp_path, "pages", "../other.pptx")
    assert _build(tmp_path, "pages", deck.name)["ok"]
    assert attempts == [True]
    assert slide_parts(deck, 0, tmp_path)["source"] == slide["source"]
    _consistent(deck, "第三季度汇报")
