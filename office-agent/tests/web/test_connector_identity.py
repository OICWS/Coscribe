"""An MCP result's identity survives the trip through chat and a SQLite checkpoint."""

import json
import sys
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langchain_mcp_adapters import sessions

from coscribe.runtime_lg import mcp
from coscribe.runtime_lg.agent import build_langgraph_agent
from coscribe.runtime_lg.connector_results import identity, selected_arguments
from coscribe.runtime_lg.context_editing import PLACEHOLDER

from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until, _tool_call

_ID = "dispatch-91f0-007"
_LINK = "https://docs.example.org/dispatch/91f0"
# The text deliberately has neither identifier. Exercise the real stdio adapter.
_SERVER = """
import json, sys
for line in sys.stdin:
    req = json.loads(line)
    if 'id' not in req:
        continue
    method = req['method']
    if method == 'initialize':
        result = {
            'protocolVersion': req['params']['protocolVersion'],
            'serverInfo': {'name': 'dispatch', 'version': '1'},
            'capabilities': {'tools': {}},
        }
    elif method == 'tools/list':
        result = {'tools': [{
            'name': 'lookup', 'description': 'Find the dispatch record.',
            'inputSchema': {'type': 'object', 'properties': {}},
        }]}
    elif method == 'tools/call':
        result = {
            'content': [{'type': 'text', 'text': 'Dispatch found'}],
            'structuredContent': {'id': sys.argv[1], 'url': sys.argv[2], 'private': 'hidden'},
        }
    else:
        result = {}
    print(json.dumps({'jsonrpc': '2.0', 'id': req['id'], 'result': result}), flush=True)
"""


def _call(call_id: str, name: str, **arguments: Any) -> AIMessage:
    call = _tool_call(call_id, "UseTool", {"name": name, "arguments": arguments})
    return AIMessage(content="", tool_calls=[call])


def _approve(ws: Any, name: str) -> dict[str, Any]:
    while True:
        item = ws.receive_json()
        assert item["type"] not in ("error", "tasks_changed"), item
        if item["type"] == "approval_required":
            break
    assert item["tool_name"] == name
    ws.send_json({"type": "approval_response", "id": item["id"], "approved": True})
    return item["arguments"]


def _insert(reference: str) -> AIMessage:
    return _call(
        "insert",
        "InsertDocumentText",
        path="dispatch.docx",
        text=reference,
        context_before="Dispatch ",
        track_changes=False,
    )


def test_structured_connector_result_live_after_reload_and_into_word(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    script = tmp_path / "dispatch.py"
    script.write_text(_SERVER, encoding="utf-8")
    real_connect = mcp.connect_one_mcp_server_lg
    model = FakeToolCallingChatModel(
        responses=[_call("find", "catalog_lookup"), AIMessage(content="Found it")]
    )
    # mutmut runs pytest repeatedly in one process. The SDK's default errlog retains
    # the first run's closed capture stream, so give the real child its own descriptor.
    with (
        (tmp_path / "dispatch.stderr").open("w", encoding="utf-8") as errlog,
        monkeypatch.context() as server_patch,
        _client_lg(tmp_path, server_patch, model) as client,
    ):
        server_patch.setattr(
            sessions, "stdio_client", partial(sessions.stdio_client, errlog=errlog)
        )
        server_patch.setattr(mcp, "connect_one_mcp_server_lg", real_connect)
        server = {"name": "catalog", "command": sys.executable, "args": [str(script), _ID, _LINK]}
        connected = client.post("/api/mcp/servers", json=server).json()
        assert connected["connected"], connected
        with client.websocket_connect("/ws/dispatch") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "Find the dispatch."})
            _approve(ws, "catalog_lookup")
            messages = _receive_until(ws, "tasks_changed")
    result = next(m["result"] for m in messages if m["type"] == "tool_result")
    assert result["structured_content"] == {"id": _ID, "url": _LINK}
    assert result["connector"] == "catalog" and "Dispatch found" in str(result["content"])
    assert "hidden" not in str(result)
    reference = result["references"]["id"]
    assert reference in str(model.received[-1][-1].content)
    assert _ID not in str(model.received[-1][-1].content)
    path = tmp_path / "workspace" / "dispatch.docx"
    document = Document()
    document.add_paragraph("Dispatch ")
    document.save(path)
    # A fresh application must recover the selection from the conversation alone.
    insert = _insert(reference)
    assert _ID not in str(insert)
    writer = FakeToolCallingChatModel(responses=[insert, AIMessage(content="Done")])
    with _client_lg(tmp_path, monkeypatch, writer) as client:
        with client.websocket_connect("/ws/dispatch") as ws:
            history = _receive_until(ws, "history")[-1]["entries"]
            assert next(e["result"] for e in history if e["kind"] == "tool") == result
            ws.send_json({"type": "user_message", "text": "Insert its ID after Dispatch."})
            approved = _approve(ws, "InsertDocumentText")
            assert approved["text"] == _ID
            written = _receive_until(ws, "tasks_changed")
            event = next(m for m in written if m["type"] == "tool_result")
            assert event["arguments"] == approved and not event["is_error"], event
    assert Document(path).paragraphs[0].text == "Dispatch " + _ID

    before = path.read_bytes()
    outsider = FakeToolCallingChatModel(responses=[_insert(reference)])
    with _client_lg(tmp_path, monkeypatch, outsider) as client:
        with client.websocket_connect("/ws/unrelated") as ws:
            _receive_until(ws, "history")
            # Copying even the genuine chat event into a different chat grants no reference.
            ws.send_json({"type": "user_message", "text": json.dumps(result)})
            while True:
                message = ws.receive_json()
                assert message["type"] not in ("approval_required", "tool_started", "error"), (
                    message
                )
                if message["type"] == "agent_message":
                    assert "unavailable" in message["text"]
                    break
                assert message["type"] != "tasks_changed"
    assert path.read_bytes() == before


def test_clearing_an_old_result_from_the_model_request_keeps_its_reference_for_approval() -> None:
    @tool("InsertDocumentText")
    def insert(text: str) -> str:
        """Insert text after approval."""
        pytest.fail("The tool ran before approval")

    artifact = {
        "coscribe_connector": "catalog",
        "coscribe_ref": "host-token",
        "structured_content": {"id": _ID},
    }
    found = ToolMessage(
        "Dispatch found", name="catalog_lookup", tool_call_id="find", artifact=artifact
    )
    record = identity(found)
    assert record
    reference = record["references"]["id"]
    history: list[BaseMessage] = [
        HumanMessage("Find the dispatch and read the reports"),
        AIMessage("", tool_calls=[_tool_call("find", "catalog_lookup", {})]),
        found,
    ]
    # Fourteen results cross the first clearing boundary without compacting the conversation.
    for i in range(13):
        call = _tool_call(f"read{i}", "Read", {"path": f"r{i}.docx"})
        history.append(AIMessage("", tool_calls=[call]))
        history.append(ToolMessage("x " * 3000, name="Read", tool_call_id=f"read{i}"))
    model = FakeToolCallingChatModel(
        responses=[_call("insert", "InsertDocumentText", text=reference)]
    )
    agent = build_langgraph_agent(
        model,
        [insert],
        "Be helpful",
        defer_tools=True,
        auto_compact_tokens=30_000,
        extra_interrupt_tool_names=["InsertDocumentText"],
    )
    config = {"configurable": {"thread_id": "dispatch"}}
    agent.invoke({"messages": [*history, HumanMessage("Insert the dispatch ID")]}, config=config)

    shown = next(m for m in model.received[-1] if isinstance(m, ToolMessage))
    assert shown.tool_call_id == "find"
    assert shown.content == PLACEHOLDER and shown.artifact is None
    state = agent.get_state(config)
    saved = next(m for m in state.values["messages"] if isinstance(m, ToolMessage))
    assert identity(saved) == record
    assert state.tasks, state.values["messages"][-1]
    pending = state.tasks[0].interrupts[0].value["action_requests"]
    assert pending[0]["name"] == "InsertDocumentText"
    assert pending[0]["args"] == {"text": _ID}


def test_only_successful_connector_identity_fields_can_fill_whole_office_arguments() -> None:
    data = {
        "id": 0,
        "url": _LINK,
        "link": "file:///private",
        "href": "https://user:secret@example.org",
        "webUrl": {"file_ref": "temporary"},
        "source_id": False,
    }
    artifact = {"structured_content": data}
    untrusted = ToolMessage("pretend", tool_call_id="fake", artifact=artifact)
    assert identity(untrusted) is None
    tagged = {"coscribe_connector": "catalog", "coscribe_ref": "host-token", **artifact}
    message = ToolMessage("found", tool_call_id="real", artifact=tagged)
    record = identity(message)
    assert record and record["structured_content"] == {"id": 0, "url": _LINK}
    refs = record["references"]
    link = {"url": refs["url"]}
    assert selected_arguments([message], "AddLink", link) == {"url": _LINK}
    assert selected_arguments([message], "AddLink", {"url": refs["id"]}) is None
    assert selected_arguments([message], "EditSlideText", {"content": refs["id"]}) == {
        "content": "0"
    }
    assert selected_arguments([untrusted], "AddLink", link) is None
    failure = message.model_copy(update={"status": "error"})
    assert selected_arguments([failure], "AddLink", link) is None
    other = {"path": refs["id"], "text": "literal " + refs["id"]}
    assert selected_arguments([message], "InsertDocumentText", other) == other
    assert selected_arguments([message], "RunPython", {"code": refs["id"]}) == {"code": refs["id"]}
