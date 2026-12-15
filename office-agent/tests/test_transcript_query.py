"""Read saved and live transcripts from identical message snapshots, without a runnable graph."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from coscribe.runtime_lg import CheckpointConversations, serialize_history_for_ws_lg


def _call(name: str, key: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": {}, "id": key}])


@pytest.mark.parametrize(
    ("case", "messages", "outcomes"),
    [
        ("chat", [HumanMessage("Hello"), AIMessage("Hi")], []),
        (
            "paused",
            [
                HumanMessage("Read and revise"),
                _call("Read", "1"),
                ToolMessage('{"lines": 2}', tool_call_id="1"),
                _call("Edit", "2"),
            ],
            [("Read", {"lines": 2}, False)],
        ),
        (
            "compacted",
            [
                HumanMessage(
                    "Here is a summary of the conversation to date: private",
                    additional_kwargs={"lc_source": "summarization"},
                ),
                _call("Read", "3"),
                ToolMessage("missing", status="error", tool_call_id="3"),
            ],
            [("Read", "missing", True)],
        ),
        (
            "old",
            [
                HumanMessage("Today's real date is 2026-09-26. Start a task"),
                _call("BackgroundAgent", "4"),
                ToolMessage('{"task_id": "t1"}', tool_call_id="4"),
            ],
            [("Agent", {"task_id": "t1"}, False)],
        ),
    ],
)
async def test_both_readers_match_the_previous_replay(case, messages, outcomes) -> None:
    config = {"configurable": {"thread_id": case}}
    channels = {"messages": messages}
    checkpoint = {"ts": "2026-09-26T14:00:00Z", "channel_values": channels}
    tasks = (
        [SimpleNamespace(interrupts=[SimpleNamespace(value="approve Edit")])]
        if case == "paused"
        else []
    )
    saved = AsyncMock(return_value=SimpleNamespace(checkpoint=checkpoint))
    live = AsyncMock(return_value=SimpleNamespace(values=channels, tasks=tasks, config=config))

    expected = serialize_history_for_ws_lg(checkpoint["channel_values"]["messages"])
    stored = await CheckpointConversations(SimpleNamespace(aget_tuple=saved)).read(case)
    current = await CheckpointConversations.current(SimpleNamespace(aget_state=live), config)

    for view in (stored, current):
        assert view is not None and view.messages == messages
        assert view.entries == expected
        results = [e for e in view.entries if e["kind"] == "tool"]
        assert results == [e for e in expected if e["kind"] == "tool"]
        assert [(e["tool_name"], e["result"], e["is_error"]) for e in results] == outcomes
    saved.assert_awaited_once_with(config)
    live.assert_awaited_once_with(config)


async def test_unavailable_checkpoint_is_not_an_empty_transcript() -> None:
    reader = AsyncMock(side_effect=[None, OSError("checkpoint unavailable")])
    source = CheckpointConversations(SimpleNamespace(aget_tuple=reader))
    assert await source.read("missing") is None
    with pytest.raises(OSError, match="checkpoint unavailable"):
        await source.read("present")
