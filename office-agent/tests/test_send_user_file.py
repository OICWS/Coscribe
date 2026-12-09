"""SendUserFile: a task's finished files, checked to be there and returned for the reply's end."""

from __future__ import annotations

from pathlib import Path

import pytest

from coscribe.coordinator import CORE_TOOL_NAMES
from coscribe.runtime import get_tool_metadata
from coscribe.tools import build_file_tools
from coscribe.tools._send_user_file import build_send_user_file_tools


def test_the_files_named_come_back_in_order_and_a_missing_one_is_listed(tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "report.pdf").write_bytes(b"%PDF-1.4 x")
    (tmp_path / "data.csv").write_bytes(b"a,b\n")
    outside = tmp_path.parent / f"{tmp_path.name}-shared"
    outside.mkdir()
    (outside / "notes.docx").write_bytes(b"PK")
    (tool,) = build_send_user_file_tools(tmp_path, extra_readable=[outside])

    result = tool(
        paths=[
            "data.csv",
            "out/report.pdf",
            "data.csv",
            "gone.xlsx",
            "out",
            str(outside / "notes.docx"),
        ]
    )

    assert result == {
        "sent": [
            {"path": "data.csv", "name": "data.csv", "size": 4},
            {"path": "out/report.pdf", "name": "report.pdf", "size": 10},
            {"path": str((outside / "notes.docx").resolve()), "name": "notes.docx", "size": 2},
        ],
        "missing": ["gone.xlsx", "out"],
    }


def test_nothing_to_send_or_a_whole_folder_is_refused(tmp_path: Path) -> None:
    (tool,) = build_send_user_file_tools(tmp_path)
    for n in range(21):
        (tmp_path / f"{n}.txt").write_text("x")

    with pytest.raises(ValueError, match="No such file: gone.pdf"):
        tool(paths=["gone.pdf"])
    with pytest.raises(ValueError, match="at least one"):
        tool(paths=[])
    with pytest.raises(ValueError, match="at most 20"):
        tool(paths=[f"{n}.txt" for n in range(21)])
    with pytest.raises(PermissionError):
        tool(paths=[str(tmp_path.parent / "elsewhere.pdf")])


def test_it_is_a_read_only_core_file_tool(tmp_path: Path) -> None:
    tools = {t.__name__: t for t in build_file_tools(tmp_path)}

    assert get_tool_metadata(tools["SendUserFile"]).risk_category == "READ"
    assert "SendUserFile" in CORE_TOOL_NAMES
