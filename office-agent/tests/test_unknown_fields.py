"""A field that a tool does not read is refused by name before anything is written, at any depth.
Dropped, it is a part of the edit that does not happen or, like `start` for `at` in WriteCells,
one that happens somewhere else (Bug 390)."""

from __future__ import annotations

import copy
import json
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from coscribe.runtime import tool_metadata
from coscribe.runtime_lg import build_langgraph_agent
from coscribe.tools import build_file_tools
from coscribe.tools.design_systems import build_design_system_tools
from coscribe.tools.office.pdf import PdfToolkit, build_pdf_tools

from .openxml import tools_of
from .test_openxml_schema import FORMATS, _assets
from .test_turn_checks import _Model

STRAY = "zz_field"


def _objects(value: Any, at: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    if isinstance(value, dict):
        yield at
    items = value.items() if isinstance(value, dict) else enumerate(value)
    for key, item in items:
        if isinstance(item, dict | list):
            yield from _objects(item, (*at, key))


def _with_stray(value: Any, at: tuple[Any, ...]) -> Any:
    value = copy.deepcopy(value)
    inner = value
    for key in at:
        inner = inner[key]
    inner[STRAY] = "1"
    return value


def _nested(args: dict[str, Any]) -> Iterator[tuple[str, tuple[Any, ...], dict[str, Any]]]:
    """The call once for each object inside its arguments, with a field nobody reads in it."""
    for name, given in args.items():
        value, encoded = given, False
        if isinstance(given, str) and given[:1] in ("[", "{"):
            try:
                value, encoded = json.loads(given), True
            except ValueError:  # a slide's text can start with a bracket
                continue
        if isinstance(value, dict | list):
            for at in _objects(value):
                stray = _with_stray(value, at)
                yield name, at, {**args, name: json.dumps(stray) if encoded else stray}


def _contents(folder: Path) -> dict[Path, bytes]:
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("kind", FORMATS)
def test_every_nested_object_of_an_office_edit(kind: str, tmp_path: Path) -> None:
    edits = FORMATS[kind]
    start = tmp_path / "start"
    _assets(start)
    edits.clean(start)
    seen: set[Any] = set()
    for number, edit in enumerate(edits.EDITS):
        folder = tmp_path / str(number)
        shutil.copytree(start, folder)
        tools = tools_of(folder)
        for tool, args in edit.calls(folder / edits.NAME):
            for name, at, stray in _nested(args):
                value = args[name]
                op = value[at[0]].get("op") if at and isinstance(value, list) else None
                shape = tool, name, op, tuple("#" if isinstance(k, int) else k for k in at)
                if shape in seen:
                    continue
                seen.add(shape)
                before = _contents(folder)
                with pytest.raises(ValueError, match=STRAY):
                    tools[tool](**stray)
                assert _contents(folder) == before, shape
            tools[tool](**args)
    assert seen


def _tool(tools: list[Callable[..., Any]], name: str) -> Callable[..., Any]:
    return next(tool for tool in tools if tool.__name__ == name)


@pytest.mark.parametrize(
    "op",
    [
        {"op": "insert", "from": "a.pdf", "at": 1, "renumber": False},
        {"op": "keep", "pages": "1"},
        {"op": "delete", "pages": "1"},
        {"op": "move", "pages": "1", "to": 1},
        {"op": "properties", "title": "T"},
        {"op": "copy_header"},
        {"op": "running_text", "text": "Page {n}", "first": 1, "pages": ""},
    ],
)
def test_every_pdf_operation(op: dict[str, Any], tmp_path: Path) -> None:
    tools = build_pdf_tools(PdfToolkit(tmp_path))
    _tool(tools, "WritePdf")(path="a.pdf", content="# One\n\nText")
    before = _contents(tmp_path)
    with pytest.raises(ValueError, match=STRAY):
        _tool(tools, "EditPdf")(path="a.pdf", ops=[{**op, STRAY: 1}], save_as="b.pdf")
    assert _contents(tmp_path) == before


def test_a_text_edit(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("one one", encoding="utf-8")
    edit = {"old_text": "one", "new_text": "two", "replace_all": True, "count": 1}
    tools = build_file_tools(tmp_path)
    _tool(tools, "Read")(path="a.txt")
    with pytest.raises(ValueError, match="'count'"):
        _tool(tools, "MultiEdit")(path="a.txt", edits=[edit])
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "one one"


@pytest.mark.parametrize("field", ["colors", "text_styles", "spacing", "radius", "assets"])
def test_a_design_system_row(field: str, tmp_path: Path) -> None:
    [save] = build_design_system_tools(tmp_path)
    with pytest.raises(ValueError, match=STRAY):
        save(name="Brand", **{field: [{"name": "Navy", STRAY: "1"}]})
    assert not list(tmp_path.rglob("*.json"))


@pytest.mark.parametrize("risk", ["WRITE_LOCAL", "READ"])
@pytest.mark.parametrize("found", [False, True])
def test_an_argument_the_tool_does_not_take(risk: Any, found: bool) -> None:
    ran: list[str] = []

    def save(path: str, overwrite: bool = False) -> str:
        """Save."""
        ran.append(path)
        return "done"

    tool = tool_metadata(save, name="Save", risk_category=risk)
    args = {"path": "a", "force": True}
    call = {"id": "1", "name": "Save", "args": args}
    if found:
        call = {"id": "1", "name": "UseTool", "args": {"name": "Save", "arguments": args}}
    model = _Model(responses=[AIMessage(content="", tool_calls=[call]), AIMessage("ok")])
    agent = build_langgraph_agent(model, [tool], "test", defer_tools=found, core_tool_names=set())
    result = agent.invoke(
        {"messages": [HumanMessage("go")]}, config={"configurable": {"thread_id": "t"}}
    )
    [answer] = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    if risk == "READ":
        assert ran == ["a"] and answer.status == "success"
    else:
        # Refused before the person is asked, with the names to use instead.
        assert ran == [] and "__interrupt__" not in result and answer.status == "error"
        assert "'force'" in answer.content and "overwrite, path" in answer.content
