"""Arguments a call got nearly right are put where the tool expects them when one thing can be
meant; a call that could mean two things is refused before anyone is asked."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command

from coscribe.runtime import tool_metadata
from coscribe.runtime_lg import build_langgraph_agent, tool_name
from coscribe.runtime_lg.certain_arguments import certain_arguments, two_meanings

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
    ("blocks", "whole", "expected"),
    [
        ([True, True], None, True),
        ([False, None], None, False),
        ([True, None], True, True),
        ([False], False, False),
    ],
)
def test_blocks_that_agree_with_the_call_give_it_once(
    blocks: list[bool | None], whole: bool | None, expected: bool
) -> None:
    sent = certain_arguments("WriteCells", _cells(blocks, whole))
    assert sent == _cells([None] * len(blocks), expected)
    assert two_meanings("WriteCells", sent) == ""


def _cells(blocks: list[Any], whole: Any) -> dict[str, Any]:
    """One cell a block, each with its own `overwrite` where one is given."""
    written = [
        {"sheet": "Sheet", "at": f"A{i}", "rows": [["new"]]}
        | ({} if flag is None else {"overwrite": flag})
        for i, flag in enumerate(blocks, 1)
    ]
    args: dict[str, Any] = {"path": "book.xlsx", "blocks": written}
    return args if whole is None else {**args, "overwrite": whole}


_TWO_MEANINGS = [
    ("RunPython", {"code": "1", "script": "2", "description": "Two scripts"}),
    ("WriteCells", _cells([True, None], None)),
    ("WriteCells", _cells([True, False], None)),
    ("WriteCells", _cells([True, False], True)),
    ("WriteCells", _cells([False, False], True)),
    ("WriteCells", _cells([True], False)),
    ("WriteCells", _cells(["yes"], None)),
]


@pytest.mark.parametrize(("name", "args"), _TWO_MEANINGS)
@pytest.mark.parametrize("found", [False, True])
def test_a_call_that_could_mean_two_things_is_refused_before_the_approval(
    tmp_path: Path, name: str, args: dict[str, Any], found: bool
) -> None:
    from openpyxl import Workbook

    from coscribe.tools.office.xlsx import build_spreadsheet_tools

    book = Workbook()
    book.active["A1"], book.active["A2"] = "keep", "keep"
    book.save(tmp_path / "book.xlsx")
    before = (tmp_path / "book.xlsx").read_bytes()
    ran: list[str] = []

    def run(script: str, description: str) -> str:
        """Run a script."""
        ran.append(script)
        return "done"

    tools = [
        tool_metadata(run, name="RunPython", risk_category="EXEC"),
        *(t for t in build_spreadsheet_tools(tmp_path) if tool_name(t) == "WriteCells"),
    ]
    call = {"id": "1", "name": name, "args": args}
    if found:
        call = {"id": "1", "name": "UseTool", "args": {"name": name, "arguments": args}}
    model = _Model(responses=[AIMessage(content="", tool_calls=[call]), AIMessage("ok")])
    agent = build_langgraph_agent(model, tools, "test", defer_tools=found, core_tool_names=set())
    result = agent.invoke(
        {"messages": [HumanMessage("go")]}, config={"configurable": {"thread_id": "t"}}
    )
    assert "__interrupt__" not in result
    [refused] = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert refused.status == "error"
    assert two_meanings(name, args) in refused.content
    assert ran == []
    assert (tmp_path / "book.xlsx").read_bytes() == before


def test_a_refused_call_does_not_stop_the_other_one_from_being_asked() -> None:
    ran: list[str] = []

    def run(script: str, description: str) -> str:
        """Run a script."""
        ran.append(script)
        return "done"

    tool = tool_metadata(run, name="RunPython", risk_category="EXEC")
    calls = [
        {"id": "1", "name": "RunPython", "args": {"code": "1", "script": "2"}},
        {"id": "2", "name": "RunPython", "args": {"code": "3"}},
    ]
    model = _Model(responses=[AIMessage(content="", tool_calls=calls), AIMessage("ok")])
    agent = build_langgraph_agent(model, [tool], "test")
    config: Any = {"configurable": {"thread_id": "t"}}
    paused = agent.invoke({"messages": [HumanMessage("go")]}, config=config)
    asked = paused["__interrupt__"][0].value["action_requests"]
    assert [a["args"]["script"] for a in asked] == ["3"]
    agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), config=config)
    assert ran == ["3"]


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("RunPython", {"code": ["1"]}),
        ("RunPython", {"description": "No script"}),
        ("OtherTool", {"code": "1", "script": "2"}),
        ("WriteCells", {"blocks": "A1"}),
    ],
)
def test_any_other_call_is_left_to_the_tool(name: str, args: dict[str, Any]) -> None:
    assert certain_arguments(name, args) == args
    assert two_meanings(name, args) == ""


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
