"""Arguments a call got nearly right are put where the tool expects them, but only when one thing
can be meant."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command

from coscribe.runtime import tool_metadata
from coscribe.runtime_lg import build_langgraph_agent
from coscribe.runtime_lg.certain_arguments import certain_arguments

from .test_turn_checks import _Model


@pytest.mark.parametrize(
    ("name", "given", "expected"),
    [
        (
            "RunPython",
            {"code": "print(1)", "description": "Print"},
            {"script": "print(1)", "description": "Print"},
        ),
        ("RunNode", {"code": "1", "timeout": 5}, {"script": "1", "timeout": 5, "description": ""}),
        ("RunPython", {"script": "1"}, {"script": "1", "description": ""}),
        (
            "WriteCells",
            {"path": "a.xlsx", "blocks": [{"at": "A1", "rows": [[1]], "overwrite": True}]},
            {"path": "a.xlsx", "blocks": [{"at": "A1", "rows": [[1]]}], "overwrite": True},
        ),
    ],
)
def test_a_certain_meaning_is_put_right(
    name: str, given: dict[str, Any], expected: dict[str, Any]
) -> None:
    assert certain_arguments(name, given) == expected


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("RunPython", {"code": "1", "script": "2", "description": "Two scripts"}),
        ("RunPython", {"code": ["1"]}),
        ("RunPython", {"description": "No script"}),
        ("OtherTool", {"code": "1"}),
        ("WriteCells", {"blocks": [{"at": "A1", "overwrite": True}, {"at": "B1"}]}),
        (
            "WriteCells",
            {"blocks": [{"at": "A1", "overwrite": True}, {"at": "B1", "overwrite": False}]},
        ),
        ("WriteCells", {"blocks": [{"at": "A1", "overwrite": True}], "overwrite": False}),
        ("WriteCells", {"blocks": [{"at": "A1", "overwrite": "yes"}]}),
        ("WriteCells", {"blocks": "A1"}),
    ],
)
def test_a_call_that_could_mean_two_things_is_left_to_the_tool(
    name: str, args: dict[str, Any]
) -> None:
    assert certain_arguments(name, args) == args


def test_the_approval_shows_the_arguments_the_script_runs_with() -> None:
    ran: list[tuple[str, str]] = []

    def run(script: str, description: str) -> str:
        """Run a script."""
        ran.append((script, description))
        return "done"

    tool = tool_metadata(run, name="RunPython", risk_category="EXEC")
    call = {"id": "1", "name": "RunPython", "args": {"code": "print(1)"}}
    model = _Model(responses=[AIMessage(content="", tool_calls=[call]), AIMessage("ok")])
    agent = build_langgraph_agent(model, [tool], "test")
    config: Any = {"configurable": {"thread_id": "t"}}
    paused = agent.invoke({"messages": [HumanMessage("go")]}, config=config)
    asked = paused["__interrupt__"][0].value["action_requests"][0]
    assert asked["args"] == {"script": "print(1)", "description": ""}
    result = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), config=config)
    assert ran == [("print(1)", "")]
    assert [m.content for m in result["messages"] if isinstance(m, ToolMessage)] == ["done"]
