"""The usual edit tools of an Office format, shown with a conversation's first read of one.

Every Office edit tool is deferred, so a small edit spent two or three model calls on
`ToolSearch` before it could start. A read of a Word, Excel or PowerPoint file says which tools
come next, so their schemas go with its result. Only the request carries them: the tool list and
the system prompt stay as they are (decision 0001), and the transcript, the edit guard and
everything else that reads the stored result see what the tool returned. The place is worked out
from the history alone, so a request repeats the one before it and the provider's cache holds.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import PurePath
from typing import Any

from langchain_core.messages import AIMessage, AnyMessage, ToolMessage

# Few on purpose: each schema is sent again with every later request. Beside the edit tools they
# are those that recorded edits searched for by name before they changed anything, and
# `PreviewSlides`: edits that did not find it drew the whole deck by script. Scripts are
# left out so that they stay the choice for what no edit tool does, and so is `ReadSlideXml`:
# once it came unasked, it was called several times as often, and each result is long.
_WORD = ("ReplaceDocumentText", "CheckDocument", "Skill", "CopyFile")
_EXCEL = ("WriteCells", "CheckDocument", "Skill", "CopyFile")
_POWERPOINT = ("EditSlideText", "ListShapes", "CheckDocument", "PreviewSlides", "Skill", "CopyFile")
_USUAL_TOOLS = {".docx": _WORD, ".xlsx": _EXCEL, ".xlsm": _EXCEL, ".pptx": _POWERPOINT}
_INTRO = (
    "\n\n[Tools for editing this kind of file, ready to run with UseTool(name, arguments) "
    "without a ToolSearch. Search for anything they don't do.]\n"
)


def _office_reads(messages: Sequence[AnyMessage]) -> dict[str, tuple[str, ...]]:
    """The usual tools for each `Read` call of an Office file, by the call's id."""
    reads: dict[str, tuple[str, ...]] = {}
    for message in messages:
        for call in message.tool_calls if isinstance(message, AIMessage) else ():
            path = call["args"].get("path")
            if call["name"] == "Read" and call["id"] and isinstance(path, str):
                if names := _USUAL_TOOLS.get(PurePath(path).suffix.lower()):
                    reads[call["id"]] = names
    return reads


def _found(message: ToolMessage) -> set[str]:
    """The tools a `ToolSearch` result already gave in full; its weaker matches are only named."""
    if message.name != "ToolSearch" or not isinstance(message.content, str):
        return set()
    try:
        matches = json.loads(message.content)
    except json.JSONDecodeError:
        return set()
    if not isinstance(matches, list):
        return set()
    return {str(m.get("name")) for m in matches if isinstance(m, dict) and "parameters" in m}


def with_edit_tools(
    messages: Sequence[AnyMessage],
    hidden: Mapping[str, Any],
    describe: Callable[[Any], dict[str, Any]],
) -> list[AnyMessage]:
    """The history with each format's usual tools on the first successful read of that format.
    A tool goes out once, not again after a search found it, and only when it is one of
    `hidden`: the tools this agent may run but that are not bound."""
    reads = _office_reads(messages)
    shown: list[AnyMessage] = []
    given: set[str] = set()
    for message in messages:
        if isinstance(message, ToolMessage):
            given |= _found(message)
        if (
            isinstance(message, ToolMessage)
            and message.status != "error"
            and isinstance(message.content, str)
        ):
            names = [
                name
                for name in reads.get(message.tool_call_id, ())
                if name in hidden and name not in given
            ]
            if names:
                given.update(names)
                tools = json.dumps([describe(hidden[name]) for name in names])
                message = message.model_copy(update={"content": message.content + _INTRO + tools})
        shown.append(message)
    return shown
