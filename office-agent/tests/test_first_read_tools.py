"""An Office format's usual edit tools come with a conversation's first read of that format."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage

from coscribe.coordinator import CORE_TOOL_NAMES
from coscribe.runtime_lg import tool_name
from coscribe.runtime_lg.first_read import _USUAL_TOOLS, with_edit_tools
from coscribe.runtime_lg.tool_deferral import (
    DeferredToolMiddleware,
    _in_full,
)

from .test_prompt_cache import _RecordingModel, _session


def _hidden() -> dict[str, Any]:
    return {name: name for names in _USUAL_TOOLS.values() for name in names}


def _describe(tool: str) -> dict[str, Any]:
    return {"name": tool}


def _read(path: str, call_id: str, status: str = "success") -> list[AnyMessage]:
    call = {"name": "Read", "args": {"path": path}, "id": call_id}
    result = ToolMessage(content="text", tool_call_id=call_id, name="Read", status=status)
    return [AIMessage(content="", tool_calls=[call]), result]


def _given(messages: list[AnyMessage]) -> list[list[str]]:
    """The tools each result brings, in order."""
    out = []
    for message in messages:
        if isinstance(message, ToolMessage):
            _, _, tools = str(message.content).partition("]\n")
            out.append([tool["name"] for tool in json.loads(tools)] if tools else [])
    return out


@pytest.mark.parametrize(
    ("path", "first"),
    [("a.docx", "ReplaceDocumentText"), ("B.XLSX", "WriteCells"), ("c.pptx", "EditSlideText")],
)
def test_the_first_read_of_a_format_brings_its_tools_once(path: str, first: str) -> None:
    history = [*_read(path, "1"), HumanMessage("again"), *_read(path, "2")]
    given = _given(with_edit_tools(history, _hidden(), _describe))
    assert given[0][0] == first
    assert given[1] == []


def test_a_second_format_brings_only_tools_not_given_yet() -> None:
    given = _given(
        with_edit_tools([*_read("a.docx", "1"), *_read("b.xlsx", "2")], _hidden(), _describe)
    )
    assert given == [list(_USUAL_TOOLS[".docx"]), ["WriteCells"]]


def test_a_failed_read_or_another_format_brings_nothing() -> None:
    history = [*_read("a.docx", "1", "error"), *_read("b.pdf", "2"), *_read("a.docx", "3")]
    given = _given(with_edit_tools(history, _hidden(), _describe))
    assert given == [[], [], list(_USUAL_TOOLS[".docx"])]


def test_two_reads_in_one_answer_bring_the_tools_once() -> None:
    calls = [{"name": "Read", "args": {"path": f"{i}.pptx"}, "id": i} for i in ("1", "2")]
    results = [ToolMessage(content="text", tool_call_id=i, name="Read") for i in ("1", "2")]
    history = [AIMessage(content="", tool_calls=calls), *results]
    given = _given(with_edit_tools(history, _hidden(), _describe))
    assert given[0]
    assert given[1] == []


def test_a_tool_a_search_already_gave_in_full_is_not_sent_again() -> None:
    found = [
        {"name": "ReplaceDocumentText", "description": "", "parameters": {}},
        {"name": "CheckDocument", "summary": "Only named."},
    ]
    call = {"name": "ToolSearch", "args": {"query": "word"}, "id": "0"}
    search = [
        AIMessage(content="", tool_calls=[call]),
        ToolMessage(content=json.dumps(found), tool_call_id="0", name="ToolSearch"),
    ]
    shown = with_edit_tools([*search, *_read("a.docx", "1")], _hidden(), _describe)
    assert shown[:2] == search
    assert _given(shown[2:]) == [list(_USUAL_TOOLS[".docx"][1:])]


def test_a_tool_the_agent_does_not_have_is_never_offered() -> None:
    history = _read("a.docx", "1")
    assert with_edit_tools(history, {}, _describe) == history


def test_a_later_request_repeats_the_earlier_one_and_the_history_is_untouched() -> None:
    history = _read("a.docx", "1")
    before = with_edit_tools(history, _hidden(), _describe)
    longer = with_edit_tools([*history, *_read("a.docx", "2")], _hidden(), _describe)
    assert longer[: len(before)] == before
    assert history[1].content == "text"


def test_a_request_keeps_its_tool_list_and_sends_the_real_schemas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from langchain.agents.middleware.types import ModelRequest
    from langchain_core.tools import tool as create_tool

    model = _RecordingModel(responses=[])
    built = _session(tmp_path, monkeypatch, model, "t", tmp_path / "f")._build_lg_tools(model)  # noqa: SLF001
    by_name = {tool_name(tool): tool for tool in built}
    # `Skill` is there only when skills are installed, and this conversation has none.
    usual = {name for names in _USUAL_TOOLS.values() for name in names} - {"Skill"}
    # A renamed or newly core tool must be renamed or dropped in `_USUAL_TOOLS` as well.
    assert usual <= by_name.keys() - CORE_TOOL_NAMES

    tools = [create_tool(by_name[name]) for name in ("Read", *sorted(usual))]
    request = ModelRequest(
        model=model, messages=_read("a.pptx", "1"), tools=tools, state={"messages": []}
    )
    sent: list[Any] = []
    DeferredToolMiddleware(CORE_TOOL_NAMES).wrap_model_call(
        request, lambda narrowed: sent.append(narrowed) or AIMessage("ok")
    )
    assert [tool.name for tool in sent[0].tools] == ["Read"]
    shown = json.loads(str(sent[0].messages[-1].content).partition("]\n")[2])
    assert [tool["name"] for tool in shown] == [
        name for name in _USUAL_TOOLS[".pptx"] if name != "Skill"
    ]
    assert shown[0] == _in_full(tools[1 + sorted(usual).index("EditSlideText")])
