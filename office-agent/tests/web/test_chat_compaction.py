"""Compaction must read the whole prefix and return text before replacing anything."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from langchain_core.exceptions import ContextOverflowError
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from coscribe.conversation import session as chat
from coscribe.runtime_lg import CheckpointConversations, build_langgraph_agent

from .helpers import FakeToolCallingChatModel, _client_lg, _FakeContextWindowClient, _turn_event

_FACT = "Keep the total at 4217."
_LONG = "Use blue. " + "x" * 24000 + _FACT + "y" * 24000 + " Save a copy."
_BRIEF = f"Use blue. {_FACT} Save a copy."


class _Script(FakeToolCallingChatModel):
    summary: str = _BRIEF
    limit: int | None = None

    def _answer(self, messages):
        self.received.append(list(messages))
        text = "\n".join(str(m.content) for m in messages)
        if "## Requests" in text:
            if self.limit and len(text) // 4 > self.limit:
                raise ContextOverflowError("over the window")
            return self.summary if _FACT in text else "Missing the total."
        return "Ready."

    def _generate(self, messages, *args, **kwargs):
        reply = AIMessage(self._answer(messages))
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def _stream(self, messages, *args, **kwargs):
        yield ChatGenerationChunk(message=AIMessageChunk(self._answer(messages)))


def _open(ws: Any) -> tuple[str, list[dict]]:
    state = _turn_event(ws)
    return state["model"], _turn_event(ws)["entries"]


def _send(ws: Any, text: str) -> None:
    ws.send_json({"type": "user_message", "text": text})


def _turn(ws: Any, text: str) -> None:
    _send(ws, text)
    while _turn_event(ws)["type"] != "tasks_changed":
        pass


async def _stored(state: Path) -> list[Any]:
    async with CheckpointConversations.open(state) as saver:
        view = await CheckpointConversations(saver).read("memo")
        assert view is not None
        return view.messages


_INVISIBLE = " \u200b\n\u200c\u200d\u2060\ufeff "


def test_visible_summary_keeps_its_joiners():
    from coscribe.runtime_lg.messages import summary_text

    text = "记录：👩\u200d💻"
    assert summary_text(text) == text


@pytest.mark.parametrize("summary", ["", " \n ", _INVISIBLE], ids=["empty", "blank", "invisible"])
def test_failed_manual_summary_preserves_context(tmp_path, monkeypatch, summary):
    model = _Script(responses=[], summary=summary)
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/memo") as ws:
            _open(ws)
            _turn(ws, _FACT)
            _turn(ws, "Use blue.")
            before = client.portal.call(_stored, tmp_path / "state")
            _send(ws, "/compact")
            event = ws.receive_json()
            assert event["type"] == "error" and "empty" in event["message"].lower()
            assert client.portal.call(_stored, tmp_path / "state") == before
            _turn(ws, "Continue.")
            assert _FACT in str(model.received[-1])
        with client.websocket_connect("/ws/memo") as ws:
            _, entries = _open(ws)
            assert entries[0]["text"] == _FACT


async def test_manual_overflow_leaves_the_active_checkpoint_intact(tmp_path, monkeypatch):
    from tests.test_builtin_plugins import _session

    session, _ = _session(tmp_path, monkeypatch, set())
    session.model = _Script(responses=[], limit=1)
    session.lg_agent = session._build_lg_agent(session.model, "fake:model", [])
    turns = [HumanMessage(_FACT), AIMessage("OK"), HumanMessage("Check it.")]
    await session.lg_agent.ainvoke({"messages": turns}, session.config)
    before = await session._current_messages()
    sink = SimpleNamespace(send_json=AsyncMock())
    await session._handle_compact(sink)
    error = sink.send_json.await_args.args[0]
    assert error["type"] == "error" and "larger" in error["message"]
    assert await session._current_messages() == before


@pytest.mark.parametrize(
    ("summary", "limit"),
    [(" \n ", None), (_INVISIBLE, None), (_BRIEF, 8000)],
    ids=["empty", "invisible", "overflow"],
)
def test_automatic_failure_keeps_the_full_prefix(tmp_path, monkeypatch, summary, limit):
    model = _Script(
        responses=[],
        summary=summary,
        limit=limit,
    )
    monkeypatch.setattr(
        _FakeContextWindowClient,
        "get_context_window",
        lambda self, name: 1_000_000 if name == "fake:larger" else 128_000,
    )
    with _client_lg(tmp_path, monkeypatch, model, auto_compact_threshold=0.05) as client:
        with client.websocket_connect("/ws/memo") as ws:
            _open(ws)
            _turn(ws, _LONG)
            before = client.portal.call(_stored, tmp_path / "state")
            _send(ws, "Continue.")
            event = ws.receive_json()
            assert event["type"] == "error" and "compact" in event["message"].lower()
            after = client.portal.call(_stored, tmp_path / "state")
            assert after[: len(before)] == before
            assert len(model.received) == 2
            assert _FACT in str(model.received[-1])
        with client.websocket_connect("/ws/memo") as ws:
            _, entries = _open(ws)
            assert entries[0]["text"] == _LONG
            ws.send_json({"type": "switch_model", "model": "fake:larger"})
            assert _turn_event(ws)["model"] == "fake:larger"
            _turn(ws, "Try again.")
            assert _LONG in str(model.received[-1])


@pytest.mark.parametrize("limit", [None, 8000, 3000], ids=["empty", "overflow", "too-small"])
def test_synchronous_graph_never_replaces_a_prefix_after_a_failed_summary(limit):
    saver = InMemorySaver()
    config = {"configurable": {"thread_id": "saved"}}
    original = build_langgraph_agent(_Script(responses=[]), [], "Help", checkpointer=saver)
    original.invoke({"messages": [HumanMessage(_LONG)]}, config)
    before = original.get_state(config).values["messages"]
    model = _Script(responses=[], summary=_BRIEF if limit else "", limit=limit)
    graph = build_langgraph_agent(model, [], "Help", checkpointer=saver, auto_compact_tokens=6400)
    with pytest.raises(ContextOverflowError if limit else ValueError, match="compact"):
        graph.invoke({"messages": [HumanMessage("Continue.")]}, config)
    assert len(model.received) == 1 and _LONG in str(model.received[0])
    assert graph.get_state(config).values["messages"][: len(before)] == before


def test_no_visible_prefix_never_sends_an_empty_summary_request():
    model = _Script(responses=[])
    graph = build_langgraph_agent(
        model, [], "Help", auto_compact_tokens=6400, select_messages=lambda _: []
    )
    config = {"configurable": {"thread_id": "filtered"}}
    turns = [HumanMessage(_LONG), AIMessage("OK"), HumanMessage("Continue.")]
    with pytest.raises(ValueError, match="compact"):
        graph.invoke({"messages": turns}, config)
    assert not model.received
    assert graph.get_state(config).values["messages"][0].content == _LONG


@pytest.mark.parametrize(("window", "profile"), [(8000, None), (3000, None), (128000, 3000)])
def test_oversized_switch_keeps_the_previous_model_and_history(
    tmp_path, monkeypatch, window, profile
):
    big = _Script(responses=[])
    fits = _Script(responses=[], limit=32000)
    small = _Script(
        responses=[],
        limit=profile or window,
        profile={"max_input_tokens": profile} if profile else None,
    )
    monkeypatch.setattr(
        _FakeContextWindowClient,
        "get_context_window",
        lambda self, name: {"fake:small": window, "fake:fits": 32000}.get(name, 128000),
    )
    with _client_lg(tmp_path, monkeypatch, big) as client:
        monkeypatch.setattr(
            chat,
            "resolve_chat_model",
            lambda name, custom_providers=None: {"fake:small": small, "fake:fits": fits}.get(
                name, big
            ),
        )
        with client.websocket_connect("/ws/memo") as ws:
            _open(ws)
            _turn(ws, _LONG)
            _turn(ws, "Check the total.")
            before = client.portal.call(_stored, tmp_path / "state")
            ws.send_json({"type": "switch_model", "model": "fake:small"})
            result = ws.receive_json()
            assert result["type"] == "error" and "/compact" in result["message"]
            assert client.portal.call(_stored, tmp_path / "state") == before
            assert not small.received and len(big.received) == 2
        with client.websocket_connect("/ws/memo") as ws:
            assert _open(ws)[0] == "fake:model"
            _turn(ws, "Continue here.")
            assert _FACT in str(big.received[-1])
            _send(ws, "/compact")
            assert _turn_event(ws)["type"] == "compacted"
            ws.send_json({"type": "switch_model", "model": "fake:small"})
            # Even a short summary cannot make the fixed prompt and tools fit 3k or 8k.
            assert ws.receive_json()["type"] == "error"
            assert not small.received
            ws.send_json({"type": "switch_model", "model": "fake:fits"})
            assert _turn_event(ws)["model"] == "fake:fits"
            _turn(ws, "Continue on the smaller model.")
            assert len(fits.received) == 1 and _BRIEF in str(fits.received[0])
            ws.send_json({"type": "load_older_messages"})
            older = _turn_event(ws)
            assert older["entries"][0]["text"] == _LONG
