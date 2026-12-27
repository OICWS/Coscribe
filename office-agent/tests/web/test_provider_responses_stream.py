"""The plan check can put two native Responses replies in one visible segment."""

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from coscribe.conversation.turn_record import turns_path
from coscribe.runtime_lg import CheckpointConversations, extract_text
from coscribe.web import app as web_app
from coscribe.web.app import create_app_lg

from .helpers import TokenClient, _FakeContextWindowClient, _settings, _turn_event
from .test_provider_anthropic_stream import _event, _messages_endpoint, _settle

_MODEL = "fixture-codex"
_REPLIES = ("I made a plan.", "The memo needs your figures first.")


def _response(index: int, text: str = "") -> bytes:
    response = {
        "id": f"resp_{index}",
        "object": "response",
        "model": _MODEL,
        "created_at": 1_700_000_000.25 + index,
        "metadata": {"part": str(index)},
    }
    events = []

    def emit(kind: str, **fields: Any) -> None:
        events.append(_event("response." + kind, sequence_number=len(events), **fields))

    emit("created", response=dict(response, status="in_progress", output=[]))
    if text:
        item = {"id": f"msg_{index}", "type": "message", "role": "assistant", "content": []}
        emit("output_item.added", output_index=0, item=dict(item, status="in_progress"))
        position = {"output_index": 0, "content_index": 0, "item_id": item["id"]}
        part = {"type": "output_text", "text": "", "annotations": []}
        emit("content_part.added", **position, part=part)
        for piece in (text[:4], text[4:]):
            emit("output_text.delta", **position, delta=piece, logprobs=[])
        emit("output_text.done", **position, text=text, logprobs=[])
        part["text"] = text
        emit("content_part.done", **position, part=part)
        item["content"] = [part]
    else:
        item = {
            "id": "fc_plan",
            "call_id": "call_plan",
            "type": "function_call",
            "name": "TaskCreate",
            "arguments": "",
        }
        emit("output_item.added", output_index=0, item=dict(item, status="in_progress"))
        args = json.dumps({"content": "Write the memo"})
        emit("function_call_arguments.delta", output_index=0, item_id=item["id"], delta=args)
        emit(
            "function_call_arguments.done",
            output_index=0,
            item_id=item["id"],
            arguments=args,
            name=item["name"],
        )
        item["arguments"] = args
    item["status"] = "completed"
    emit("output_item.done", output_index=0, item=item)
    usage = {
        "input_tokens": 10 + index,
        "output_tokens": 2,
        "total_tokens": 12 + index,
        "input_tokens_details": {"cached_tokens": 0},
        "output_tokens_details": {"reasoning_tokens": 0},
    }
    emit("completed", response=dict(response, status="completed", output=[item], usage=usage))
    return b"".join(events)


async def test_two_responses_survive_the_plan_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web_app, "LLMClient", lambda **_kwargs: _FakeContextWindowClient())
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-fixture-only")
    settings = _settings(
        tmp_path,
        default_model=f"openai:{_MODEL}",
        providers_config_path=tmp_path / "providers.json",
    )
    streams = [_response(0), _response(1, _REPLIES[0]), _response(2, _REPLIES[1])]
    with _messages_endpoint(*streams) as (url, requests):
        monkeypatch.setenv("OPENAI_API_BASE", url + "/v1")
        monkeypatch.setenv("OPENAI_BASE_URL", url + "/v1")
        with TokenClient(create_app_lg(settings)) as client:
            with client.websocket_connect("/ws/memo") as ws:
                assert _turn_event(ws)["type"] == "state"
                assert _turn_event(ws)["type"] == "history"
                ws.send_json({"type": "user_message", "text": "Write a memo."})
                frames = []
                for _ in range(40):
                    frames.append(_turn_event(ws))
                    if frames[-1]["type"] == "agent_message":
                        break
                client.portal.call(_settle)
            with client.websocket_connect("/ws/memo") as ws:
                assert _turn_event(ws)["type"] == "state"
                history = _turn_event(ws)["entries"]

    assert requests == [("/v1/responses", _MODEL, True)] * 3
    [row] = map(json.loads, turns_path(settings.state_dir).read_text(encoding="utf-8").splitlines())
    assert (row["outcome"], row["model_calls"], row["tools"]) == (
        "completed",
        3,
        {"TaskCreate": {"calls": 1, "errors": 0}},
    )
    assert (row["input_tokens"], row["output_tokens"]) == (33, 6)
    assert [e["total_tokens"] for e in frames if e["type"] == "usage"][-1] == 27
    expected = "\n\n".join(_REPLIES)
    assert "".join(e["text"] for e in frames if e["type"] == "agent_delta") == expected
    assert [e["text"] for e in frames if e["type"] == "agent_message"] == [expected]
    assert [e["text"] for e in history if e["kind"] == "agent"] == list(_REPLIES)
    async with CheckpointConversations.open(settings.state_dir) as saver:
        view = await CheckpointConversations(saver).read("memo")
        assert view is not None
        replies = [m for m in view.messages if isinstance(m, AIMessage)]
    assert [m.id for m in replies] == ["resp_0", "resp_1", "resp_2"]
    assert replies[0].tool_calls[0]["id"] == "call_plan"
    for index, reply in enumerate(replies):
        assert reply.response_metadata["created_at"] == 1_700_000_000.25 + index
        assert reply.response_metadata["metadata"] == {"part": str(index)}
        assert reply.usage_metadata["total_tokens"] == 12 + index
    assert [extract_text(m.content) for m in replies[1:]] == list(_REPLIES)
