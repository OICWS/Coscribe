"""What a chat says, for finding the chat again by its words or its files' names (#2081).

The saved message files tell which chats could match. They also hold text that an edit, a rewind,
a compaction or a removed folder took out of view, so `CheckpointConversations.search` shows a
match only after finding it in what the chat still shows."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any, NamedTuple

from ..state_files import UnreadableChat
from ..tool_titles import TOOL_TITLES, current_tool_name
from .chat_store import ChatSaver
from .messages import extract_text, split_attached_files, strip_mode_note, tool_result_value

# Few enough before it that the match is on the first line in the narrow sidebar.
_BEFORE, _AFTER = 16, 100
# The verbs of the tools that make a file. A tool that changes one names a file that was there.
_MAKERS = ("Write", "Build", "Save", "Download", "Fill", "Convert")


class ChatMatch(NamedTuple):
    thread_id: str
    before: str
    match: str
    after: str


class ChatMatches(NamedTuple):
    found: list[ChatMatch]
    # Chats whose files are damaged or missing, so nobody can say whether they match.
    unreadable: int
    more: bool


def words(query: str) -> re.Pattern[str]:
    return re.compile(re.escape(query), re.IGNORECASE)


def _name(path: str) -> str:
    return re.split(r"[\\/]", path)[-1]


def _names(*paths: Any) -> Iterator[str]:
    yield from dict.fromkeys(_name(p) for p in paths if isinstance(p, str) and p)


def _listed(result: dict[str, Any], key: str) -> list[Any]:
    value = result.get(key)
    return value if isinstance(value, list) else []


def _made(tool: str, args: dict[str, Any], result: Any) -> Iterator[str]:
    """The files a call made. What it says it saved counts before the name it was asked for: a
    tool can add the extension, or take another name where that one was in use."""
    from .tool_deferral import unwrap_use_tool_call

    tool, args = unwrap_use_tool_call(tool, args)
    title = TOOL_TITLES.get(current_tool_name(tool))
    if title is None:  # a connector's: what it names is not on this computer
        return
    told = result if isinstance(result, dict) else {}
    paths = _listed(told, "files_written")
    paths += [args.get(key) for key in ("destination", "output_path", "save_as")]
    if title == "WaitForPage":
        paths += _listed(told, "files")  # what the page downloaded
    if title.startswith(_MAKERS) or told.get("saved_as_copy"):
        saved = told.get("file") or told.get("path")
        # What a conversion was given is its source.
        paths.append(saved or (args.get("path") if title != "ConvertFile" else None))
    yield from _names(*paths)


def _shown(entry: dict[str, Any]) -> Iterator[str]:
    """The words and file names in one entry of the chat as the app replays it."""
    if entry["kind"] in ("user", "steer", "agent"):
        yield entry["text"]
        yield from map(_name, entry.get("files", []))
    elif entry["kind"] == "tool" and not entry["is_error"]:
        yield from _made(entry["tool_name"], entry["arguments"], entry["result"])


def newest_match(
    entries: list[dict[str, Any]], wanted: re.Pattern[str]
) -> tuple[str, str, str] | None:
    for entry in reversed(entries):
        for text in _shown(entry):
            if hit := wanted.search(text):
                start, stop = max(0, hit.start() - _BEFORE), hit.end() + _AFTER
                before = "…" * (start > 0) + text[start : hit.start()].lstrip()
                after = text[hit.end() : stop].rstrip() + "…" * (stop < len(text))
                return before, hit.group(), after
    return None


def _saved_texts(message: dict[str, Any]) -> Iterator[str]:
    """At least what `_shown` gives for a saved message, before its call and result are joined."""
    data = message["data"]
    text = extract_text(data["content"])
    if message["type"] == "tool":
        told = tool_result_value(data["content"])
        if isinstance(told, dict):
            listed = _listed(told, "files_written") + _listed(told, "files")
            yield from _names(told.get("file"), told.get("path"), *listed)
        return
    if message["type"] == "human":
        text, files = split_attached_files(strip_mode_note(text))
        yield from map(_name, files)
    yield text
    for call in data.get("tool_calls") or []:
        yield from _made(call["name"], call["args"], None)


def may_match(saver: ChatSaver, thread_id: str, query: str) -> bool:
    """False only when nothing the chat ever saved matches."""
    wanted = words(query)
    # As the words stand inside a JSON string.
    stored = words(json.dumps(query, ensure_ascii=False)[1:-1])
    try:
        return any(
            wanted.search(text)
            for message in saver.saved_with(thread_id, stored)
            for text in _saved_texts(message)
        )
    except UnreadableChat:
        # The damage may be in a line the chat no longer uses: reading the chat decides.
        return True
