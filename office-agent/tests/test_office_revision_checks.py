import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook
from pptx import Presentation

from coscribe.config import Settings
from coscribe.coordinator import build_coordinator_agent
from coscribe.tools.exec import node_scripts, scripts


def _conversation(root: Path, thread: str) -> dict[str, Callable[..., Any]]:
    settings = Settings(
        workspace_root=root, state_dir=root.parent / "state", skills_dir=root.parent / "skills"
    )
    agent = build_coordinator_agent(settings, thread)
    return {tool.__name__: tool for tool in agent.tools}


def _cells(value: str) -> list[dict[str, Any]]:
    return [{"sheet": "Sheet", "at": "A1", "rows": [[value]]}]


def test_deck_requires_reread_after_another_save(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0])
    path = root / "report.pptx"
    deck.save(path)
    a["Read"](path.name)
    b["SetSpeakerNotes"](path.name, 1, "B")
    saved = path.read_bytes()
    with pytest.raises(
        ValueError, match="changed since this conversation read it.*[Rr]ead it again"
    ):
        a["SetSpeakerNotes"](path.name, 1, "A")
    assert path.read_bytes() == saved
    a["Read"](path.name)
    a["SetSpeakerNotes"](path.name, 1, "A")
    assert Presentation(path).slides[0].notes_slide.notes_text_frame.text == "A"


def test_workbook_requires_reread_after_another_save(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    path = root / "report.xlsx"
    Workbook().save(path)
    a["Read"](path.name)
    b["WriteCells"](path.name, _cells("B"), overwrite=True)
    with pytest.raises(
        ValueError, match="changed since this conversation read it.*[Rr]ead it again"
    ):
        a["WriteCells"](path.name, _cells("A"), overwrite=True)
    assert "B" in a["Read"](path.name)
    a["WriteCells"](path.name, _cells("A"), overwrite=True)
    assert load_workbook(path).active["A1"].value == "A"


def test_first_write_needs_no_read_and_records_the_save(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    Workbook().save(root / "report.xlsx")
    a["WriteCells"]("report.xlsx", _cells("first"), overwrite=True)
    a["WriteCells"]("report.xlsx", _cells("second"), overwrite=True)
    b["WriteCells"]("report.xlsx", _cells("other"), overwrite=True)
    with pytest.raises(ValueError, match="[Rr]ead it again"):
        a["WriteCells"]("report.xlsx", _cells("stale"), overwrite=True)


def test_run_python_refreshes_only_its_own_workbook_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    path = root / "report.xlsx"
    Workbook().save(path)
    a["Read"](path.name)
    b["Read"](path.name)
    monkeypatch.setattr(scripts, "ensure_script_env", lambda state: Path(sys.prefix))
    result = a["RunPython"](
        "from openpyxl import load_workbook\n"
        "book = load_workbook('report.xlsx')\n"
        "book.active['B1'] = 'script'\n"
        "book.save('report.xlsx')",
        "Write B1",
    )
    assert result["exit_code"] == 0, result
    assert result["files_written"] == [path.name]
    with pytest.raises(ValueError, match="[Rr]ead it again"):
        b["WriteCells"](path.name, _cells("stale"), overwrite=True)
    a["WriteCells"](path.name, _cells("A"), overwrite=True)
    assert load_workbook(path).active["B1"].value == "script"


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is unavailable")
def test_run_node_refreshes_the_deck_after_a_specialized_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    tools = _conversation(root, "a")
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[0])
    deck.save(root / "report.pptx")
    tools["ListShapes"]("report.pptx", 1)
    slide.shapes.title.text = "Updated"
    deck.save(root / "updated.pptx")
    monkeypatch.setattr(node_scripts, "ensure_node_env", lambda state: state)
    result = tools["RunNode"](
        "require('fs').copyFileSync('updated.pptx', 'report.pptx')", "Replace the report"
    )
    assert result["exit_code"] == 0, result
    assert result["files_written"] == ["report.pptx"]
    tools["SetSpeakerNotes"]("report.pptx", 1, "A")
    assert Presentation(root / "report.pptx").slides[0].shapes.title.text == "Updated"
