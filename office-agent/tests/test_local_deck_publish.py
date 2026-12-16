"""A local MCP build and a panel edit compete for one pages folder (#1261)."""

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from coscribe_pptx import build
from coscribe_pptx.manifest import MANIFEST, package_digest, read_manifest, source_hash
from pptx import Presentation

from coscribe.tools.office.pptx import DeckChangedError, save_slide, slide_parts
from coscribe.tools.office.pptx.engine import panel_revision

from .test_deck_edit import _deck
from .test_deck_engine_template import _page

_ADAPTER = Path(__file__).resolve().parents[1] / "packages" / "coscribe-mcp" / "src"


def _consistent(deck: Path) -> None:
    pages = deck.parent / "pages"
    record = read_manifest(pages / MANIFEST)
    assert record["deck"] == str(deck.resolve())
    assert record["package"] == package_digest(deck)
    (page,) = record["pages"]
    assert source_hash((pages / page["page"]).read_text(encoding="utf-8")) == page["source"]
    assert len(Presentation(deck).slides) == 1


def test_panel_holds_the_claim_through_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck = _deck(tmp_path, ("01-title.svg", _page()))
    slide = slide_parts(deck, 0, tmp_path)
    publish = panel_revision._publish
    attempts = []

    def race(*args: Any) -> None:
        # A separate stdio host starts just after the panel's last comparison.
        child = subprocess.run(
            [
                sys.executable,
                "-c",
                """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from coscribe_mcp.decks import _build
from mcp.server.fastmcp.exceptions import ToolError
try:
    _build(Path(sys.argv[2]), 'pages', 'deck.pptx')
except ToolError as exc:
    print(str(exc))
""",
                str(_ADAPTER),
                str(tmp_path),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert child.returncode == 0, child.stderr
        attempts.append(child.stdout)
        publish(*args)

    monkeypatch.setattr(panel_revision, "_publish", race)
    save_slide(
        deck,
        0,
        source=slide["source"].replace("第三季度汇报", "Edited"),
        version=slide["version"],
        resource_root=tmp_path,
    )
    assert len(attempts) == 1 and "conflict" in attempts[0].lower()
    assert "Edited" in slide_parts(deck, 0, tmp_path)["source"]
    _consistent(deck)


def test_local_build_excludes_the_panel_and_keeps_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(_ADAPTER))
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
    _consistent(deck)
