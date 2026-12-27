"""What the model is sent that providers cache, written down so a change shows.

Decision 0001: the tool list bound to the model and the system prompt are the same for
every conversation, and providers cache them by prefix. `tests/test_prompt_cache.py` pins
that two conversations get the same ones. This pins what they are: a checked-in snapshot,
`tests/tool_schemas/`, holds one file per tool (bound to the model or found through
ToolSearch, its risk tier, its parameters, its description's size and hash) and
`_system_prompt.txt` (the system prompt's size and hash). Changing a tool's name, parameters
or description, or the system prompt, edits the snapshot in the same pull request, so a
reviewer sees which tools changed and by how much.
`UPDATE_TOOL_SCHEMAS=1 pytest tests/test_tool_schema_snapshot.py` rewrites it; read the diff
before committing it.

One file per tool and no totals in any file: two pull requests that change different tools
then change different files and never conflict. For the same reason ToolSearch is pinned
without the index of hidden tools appended to its description, which changes with every tool
added; the test checks instead that the index counts every hidden tool in its group.

A description is hashed with its indentation removed (`inspect.cleandoc`): Python 3.13 strips
docstring indentation and 3.11 does not, and the snapshot must be the same on both.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langchain_core.utils.function_calling import convert_to_openai_tool

from coscribe.coordinator import CORE_TOOL_NAMES
from coscribe.runtime import get_tool_metadata
from coscribe.runtime_lg.agent import tool_name

from .test_prompt_cache import _RecordingModel, _session, _Socket

SNAPSHOT = Path(__file__).with_name("tool_schemas")
PROMPT_FILE = "_system_prompt.txt"
INDEX_MARKER = "\n\nHidden tools you can find with this, by group:"
INDEX_LINE = re.compile(r"- (.+?) \((\d+) tools?\), e\.g\. ([A-Za-z0-9_]+(?:, [A-Za-z0-9_]+)*)")


class _BindingModel(_RecordingModel):
    """Keeps the tools the agent binds, as a provider would receive them."""

    bound: list[Any] = []

    def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
        self.bound = list(tools)
        return self


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]


def _tokens(chars: int) -> int:
    return chars // 4


def _parameters(function: dict[str, Any]) -> str:
    schema = function.get("parameters", {})
    required = set(schema.get("required", []))
    parts = []
    for name, spec in sorted(schema.get("properties", {}).items()):
        kind = spec.get("type") or "|".join(
            str(option.get("type", "?")) for option in spec.get("anyOf", [])
        )
        parts.append(f"{name}{'' if name in required else '?'}:{kind or '?'}")
    return ", ".join(parts)


def _description(function: dict[str, Any]) -> str:
    description = str(function.get("description", ""))
    if function["name"] == "ToolSearch":
        assert INDEX_MARKER in description, "ToolSearch' index of hidden tools moved"
        description = description.split(INDEX_MARKER, 1)[0]
    return inspect.cleandoc(description)


def _normalized(schema: Any) -> Any:
    """The schema with each description's whitespace collapsed, for the reason above."""
    if isinstance(schema, dict):
        return {
            key: " ".join(value.split())
            if key == "description" and isinstance(value, str)
            else _normalized(value)
            for key, value in schema.items()
        }
    if isinstance(schema, list):
        return [_normalized(item) for item in schema]
    return schema


def _tool_file(function: dict[str, Any], where: str, kind: str) -> str:
    description = _description(function)
    schema = json.dumps(_normalized(function.get("parameters", {})), sort_keys=True)
    return (
        f"{function['name']}\n"
        f"{where}\n"
        f"{kind}\n"
        f"parameters: {_parameters(function) or '-'}\n"
        f"parameter schema: {len(schema)} chars, sha256 {_hash(schema)}\n"
        f"description: {len(description)} chars, sha256 {_hash(description)}\n"
    )


async def _describe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, thread: str = "snapshot"
) -> tuple[dict[str, str], str]:
    """The snapshot's files by name, and the totals a failure reports."""
    monkeypatch.delenv("COSCRIBE_BROWSER_HOST_TOKEN", raising=False)
    files, totals = await _describe_session(tmp_path / "web", monkeypatch, thread)
    monkeypatch.setenv("COSCRIBE_BROWSER_HOST_TOKEN", "snapshot-only")
    desktop, desktop_totals = await _describe_session(tmp_path / "desktop", monkeypatch, thread)

    # The desktop appends browser instructions. Keep the default prompt snapshot,
    # and require every shared tool to have the same schema in both installations.
    for name in files.keys() - {PROMPT_FILE}:
        assert desktop[name] == files[name], name
    browser = desktop.keys() - files.keys()
    assert {"ReadPageText.txt", "RunPageScript.txt"} <= browser
    for name in browser:
        assert desktop[name].splitlines()[2].endswith(" | browser"), name
        files[name] = desktop[name]
    return files, f"web: {totals}; desktop: {desktop_totals}"


async def _describe_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, thread: str
) -> tuple[dict[str, str], str]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    model = _BindingModel(responses=[AIMessage(content="ok")])
    session = _session(tmp_path, monkeypatch, model, thread, tmp_path / "folder")
    await session.handle_user_message("hello", _Socket())  # type: ignore[arg-type]
    # The one install-specific part of the prompt: where new skills are written. It is the
    # same for every conversation of an install, so the cache is not affected, but it is not
    # the same for two installs, so it is replaced before the prompt is measured.
    system = str(model.received[0][0].content).replace(
        str(session.settings.skills_dir), "<skills dir>"
    )
    assert str(tmp_path) not in system, "a path from this conversation is in the system prompt"

    files = {
        PROMPT_FILE: f"system prompt: {len(system)} chars, ~{_tokens(len(system))} tokens, "
        f"sha256 {_hash(system)}\n"
    }
    bound = {
        function["name"]: function
        for function in (convert_to_openai_tool(tool)["function"] for tool in model.bound)
    }
    for name, function in bound.items():
        files[f"{name}.txt"] = _tool_file(function, "bound to the model", "built into the agent")
    registered = sorted(session._build_lg_tools(model), key=tool_name)  # noqa: SLF001
    for tool in registered:
        name = tool_name(tool)
        metadata = get_tool_metadata(tool)
        kind = f"{metadata.risk_category} | {metadata.category or '-'}"
        if name in bound:
            assert name in CORE_TOOL_NAMES, f"{name} is bound but not a core tool"
            files[f"{name}.txt"] = _tool_file(bound[name], "bound to the model", kind)
        else:
            function = convert_to_openai_tool(tool)["function"]
            files[f"{name}.txt"] = _tool_file(function, "found through ToolSearch", kind)

    _check_the_index(bound["ToolSearch"], files)

    bound_chars = sum(
        len(f.get("description", "")) + len(str(f.get("parameters"))) for f in bound.values()
    )
    registered_chars = sum(
        len(str(convert_to_openai_tool(tool)["function"])) for tool in registered
    )
    totals = (
        f"system prompt ~{_tokens(len(system))} tokens; {len(bound)} tools bound, "
        f"~{_tokens(bound_chars)} tokens; {len(registered)} registered, "
        f"~{_tokens(registered_chars)} tokens"
    )
    return files, totals


def _check_the_index(search_tools: dict[str, Any], files: dict[str, str]) -> None:
    """Every line of the index is a group of hidden tools, its exact count and names from it:
    nothing else may be in the text the snapshot leaves out."""
    hidden: dict[str, set[str]] = {}
    for name, text in files.items():
        lines = text.splitlines()
        if len(lines) > 2 and lines[1] == "found through ToolSearch":
            group = lines[2].split(" | ", 1)[1]
            label = "other" if group == "-" else group.replace("mcp:", "connector ", 1)
            hidden.setdefault(label, set()).add(name.removesuffix(".txt"))
    index = str(search_tools["description"]).split(INDEX_MARKER, 1)[1]
    listed: dict[str, int] = {}
    for line in index.strip("\n").splitlines():
        entry = re.fullmatch(INDEX_LINE, line)
        assert entry, f"ToolSearch' index has a line that is not a group: {line!r}"
        label, count, examples = entry.groups()
        assert set(examples.split(", ")) <= hidden.get(label, set()), line
        listed[label] = int(count)
    assert listed == {label: len(names) for label, names in hidden.items()}


def _read_snapshot() -> dict[str, str]:
    if not SNAPSHOT.is_dir():
        return {}
    return {path.name: path.read_text(encoding="utf-8") for path in SNAPSHOT.iterdir()}


def _write_snapshot(files: dict[str, str]) -> None:
    SNAPSHOT.mkdir(exist_ok=True)
    for path in SNAPSHOT.iterdir():
        if path.name not in files:
            path.unlink()
    for name, text in files.items():
        path = SNAPSHOT / name
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8", newline="\n")


async def test_the_system_prompt_and_tool_schemas_match_the_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    current, totals = await _describe(tmp_path, monkeypatch)
    print(totals)

    if os.environ.get("UPDATE_TOOL_SCHEMAS"):
        _write_snapshot(current)
    expected = _read_snapshot()
    changed = sorted(
        name for name in current.keys() | expected.keys() if current.get(name) != expected.get(name)
    )
    assert not changed, (
        f"What the model is sent changed: {', '.join(changed)} in tests/tool_schemas/ ({totals}). "
        "If that is intended, run `UPDATE_TOOL_SCHEMAS=1 pytest "
        "tests/test_tool_schema_snapshot.py`, read the diff and commit it (decision 0001)."
    )


async def test_the_snapshot_does_not_depend_on_the_folder_or_the_conversation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same description from two conversations in other folders: nothing in it may come
    from the conversation (a path, a thread id, a secret's name)."""
    one = await _describe(tmp_path / "a", monkeypatch, "first-conversation")
    two = await _describe(tmp_path / "bb", monkeypatch, "2")

    assert one == two
