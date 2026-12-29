# ruff: noqa: E402
"""Web tests: finding a conversation by what was said in it (#2081)."""

import socket
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import AIMessage

from ..environment_helpers import in_environment
from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until


def _say(client: Any, thread: str, *texts: str) -> None:
    with client.websocket_connect(f"/ws/{thread}") as ws:
        ws.receive_json()
        ws.receive_json()
        for text in texts:
            ws.send_json({"type": "user_message", "text": text})
            _receive_until(ws, "compacted" if text == "/compact" else "tasks_changed")


def _search(client: Any, query: str) -> dict[str, Any]:
    ids = [t["thread_id"] for t in client.get("/api/threads").json()]
    response = client.post("/api/threads/search", json={"query": query, "thread_ids": ids})
    assert response.status_code == 200, response.text
    return response.json()


def _named(client: Any, query: str) -> list[str]:
    return [r["thread_id"] for r in _search(client, query)["results"]]


def test_a_conversation_is_found_by_its_words_without_the_model_or_the_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replies = ["好，毛利率改成 23.5%", "ok", "Summary", "继续了", "晴"]
    model = FakeToolCallingChatModel(responses=[AIMessage(r) for r in replies])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        _say(client, "report", "预算按 Budget_v3.xlsx 做", "谢谢", "/compact", "接着做")
        _say(client, "weather", "天气怎么样")
        client.post("/api/threads/report/meta", json={"archived": True})
        asked = len(model.received)

        def refuse(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("a search must not use the network")

        with monkeypatch.context() as offline:
            for name in ("connect", "connect_ex", "sendto"):
                offline.setattr(socket.socket, name, refuse)
            offline.setattr(socket, "getaddrinfo", refuse)
            found = _search(client, "预算按 budget")
            assert _named(client, "毛利率") == _named(client, "继续了") == ["report"]
            assert _named(client, "没有的词") == []
        assert len(model.received) == asked
    assert found == {
        "results": [
            {"thread_id": "report", "before": "", "match": "预算按 Budget", "after": "_v3.xlsx 做"}
        ],
        "unreadable": 0,
        "more": False,
    }


def test_a_search_follows_the_conversations_folders_and_deletion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "clients"
    folder.mkdir()
    (tmp_path / "workspace").mkdir()
    both = [str(tmp_path / "workspace"), str(folder)]
    listed = folder / "名单.xlsx"
    listed.write_bytes(b"x")
    model = FakeToolCallingChatModel(responses=[AIMessage("里面有机密条款")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        in_environment(tmp_path / "state", "t1", folders=both)
        _say(client, "t1", f"看看\n\n(Attached files, now in the workspace: {listed})")
        assert _named(client, "机密条款") == _named(client, "名单") == ["t1"]
        in_environment(tmp_path / "state", "t1", folders=both[:1])
        assert _named(client, "机密条款") == _named(client, "名单") == []
        in_environment(tmp_path / "state", "t1", folders=both)
        assert _named(client, "机密条款") == ["t1"]
        client.delete("/api/threads/t1")
        body = {"query": "机密条款", "thread_ids": ["t1"]}
        assert client.post("/api/threads/search", json=body).json()["results"] == []


def test_a_blank_search_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        for query in ("", "  ", "x" * 201):
            body = {"query": query, "thread_ids": []}
            assert client.post("/api/threads/search", json=body).status_code == 422
