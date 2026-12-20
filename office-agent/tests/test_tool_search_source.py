"""The current viewer file can break a tie even when the query shares no words with a tool."""

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from pypdf import PdfWriter

from coscribe.coordinator import CORE_TOOL_NAMES
from coscribe.runtime_lg import build_search_tools_tool, tool_name
from coscribe.runtime_lg.messages import steer_message, viewer_note
from coscribe.runtime_lg.tool_deferral import _parameters_schema

from .test_prompt_cache import _RecordingModel, _session
from .test_tool_deferral import _FakeTool
from .web.helpers import FakeToolCallingChatModel, _client_lg, _receive_until, _tool_call

# Reconstructed from #1533 F2 and the three-page dispatch task in #1539.
_FOOTER = (
    "修改打印在页脚的页码",
    "フッターに印刷されるページ番号を変更",
    "Cambiar el número de página impreso en el pie de página",
)


@pytest.fixture(scope="module")
def hidden(tmp_path_factory: pytest.TempPathFactory) -> list[Any]:
    root = tmp_path_factory.mktemp("source")
    with pytest.MonkeyPatch.context() as patch:
        model = _RecordingModel(responses=[AIMessage(content="ok")])
        session = _session(root, patch, model, "dispatch", root / "folder")
        return [
            tool
            for tool in session._build_lg_tools(model)  # noqa: SLF001
            if tool_name(tool) not in CORE_TOOL_NAMES
        ]


def _state(kind: str) -> dict[str, Any]:
    file = {"path": f"/dispatch/checklist.{kind}", "type": kind, "revision": "a" * 64}
    request = HumanMessage(content="Change this", response_metadata={"coscribe_open_file": file})
    return {"messages": [request, steer_message("Keep the cover")]}


@pytest.mark.parametrize("count", [0, 20, 300])
def test_registered_pdf_editor_beats_near_matches(hidden: list[Any], count: int) -> None:
    description = "Edit PDF printed footer page number. " + " ".join(_FOOTER)
    decoys = [_FakeTool(f"PdfFooterPageNumber{i}", description) for i in range(count)]
    search = build_search_tools_tool([*decoys, *hidden])
    for query in (*_FOOTER, "PDF " + _FOOTER[0], "PDF footer page number"):
        matches = json.loads(search(query, state=_state("pdf")))
        names = [entry["name"] for entry in matches]
        assert names.index("EditPdf") < min(3, names.index("WritePdf")), query
        editor = matches[names.index("EditPdf")]
        assert "running_text" in editor["description"]
        assert "ops" in editor["parameters"]["properties"]
        assert len(matches) <= 8
        assert sum("parameters" in entry for entry in matches) <= 3


def test_file_type_breaks_ties_without_displacing_unrelated_or_exact_requests(
    hidden: list[Any],
) -> None:
    search = build_search_tools_tool(hidden)
    assert _parameters_schema(search) == {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    }
    for kind, tool in (
        ("pptx", "AddSlideChart"),
        ("docx", "AddDocumentChart"),
        ("xlsx", "ShowSpreadsheetChart"),
    ):
        assert json.loads(search("chart", state=_state(kind)))[0]["name"] == tool
    for query in ("run python", "WritePdf", "write_pdf", "AddDocumentChart", "delete file"):
        assert search(query, state=_state("pdf")) == search(query)
    assert not json.loads(search("", state=_state("pdf")))
    assert [row["name"] for row in json.loads(search("PDF"))] == ["WritePdf", "EditPdf"]
    for query in _FOOTER:
        assert not json.loads(search(query))


def test_real_turn_injects_only_its_own_verified_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    query = _FOOTER[1]
    model = FakeToolCallingChatModel(
        responses=[
            message
            for call_id in ("bound", "unbound")
            for message in (
                AIMessage(
                    content="", tool_calls=[_tool_call(call_id, "ToolSearch", {"query": query})]
                ),
                AIMessage(content="ok"),
            )
        ]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        file = tmp_path / "workspace" / "dock-checklist.pdf"
        file.parent.mkdir(exist_ok=True)
        pdf = PdfWriter()
        for _ in range(3):
            pdf.add_blank_page(612, 792)
        pdf.write(file)
        opened = client.get("/api/threads/dispatch/open-file", params={"path": file.name}).json()
        with client.websocket_connect("/ws/dispatch") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": query, "open_file": opened})
            _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": viewer_note(opened) + query})
            _receive_until(ws, "tasks_changed")
    first, second = (json.loads(str(model.received[i][-1].content)) for i in (1, 3))
    assert first[0]["name"] == "EditPdf"
    assert second == []
