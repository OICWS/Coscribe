import hashlib
from pathlib import Path
from typing import Any

import pytest

from coscribe.config import Settings
from coscribe.coordinator import build_coordinator_agent
from coscribe.tools import _check_document


def _tools(root: Path) -> dict[str, Any]:
    settings = Settings(
        default_model="anthropic:claude-sonnet-4-5",
        workspace_root=root,
        state_dir=root / "state",
        skills_dir=root / "skills",
    )
    agent = build_coordinator_agent(settings, "book")
    return {t.__name__: t for t in agent.tools}


def test_final_report_expires_on_edit_and_external_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_check_document, "lay_out_as_pdf", lambda *_: False)
    tools = _tools(tmp_path)
    book = tmp_path / "order.xlsx"
    result = tools["WriteCells"](
        path=book.name, blocks=[{"sheet": "S", "rows": [[1]]}], final=True
    )
    check = result["document_check"]
    assert check["revision"] == hashlib.sha256(book.read_bytes()).hexdigest()
    assert check == tools["CheckDocument"](path=book.name)
    assert "layout" in check["not_checked"]
    assert tools["SendUserFile"](paths=[book.name])["sent"]
    ops = [{"op": "add_sheet", "name": "New"}]
    edit = tools["EditSpreadsheet"](path=book.name, ops=ops)
    assert "document_check" not in edit
    with pytest.raises(ValueError, match="CheckDocument"):
        tools["SendUserFile"](paths=[book.name])
    updated = tools["CheckDocument"](path=book.name)
    assert updated["revision"] != check["revision"]
    assert tools["SendUserFile"](paths=[book.name])["sent"]
    book.write_bytes(b"external")
    with pytest.raises(ValueError, match="CheckDocument"):
        tools["SendUserFile"](paths=[book.name])


def test_final_object_edit_reports_change_during_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def replace(book: Path, *_: Any) -> bool:
        book.write_bytes(b"external")
        return False

    monkeypatch.setattr(_check_document, "lay_out_as_pdf", replace)
    tools = _tools(tmp_path)
    tools["WriteCells"](path="x.xlsx", blocks=[{"sheet": "S", "rows": [[1]]}])
    result = tools["EditSpreadsheet"](
        path="x.xlsx", ops=[{"op": "add_sheet", "name": "New"}], final=True
    )
    assert {"layout", "revision"} <= result["document_check"]["not_checked"].keys()
    with pytest.raises(ValueError, match="CheckDocument"):
        tools["SendUserFile"](paths=["x.xlsx"])
