"""Whether the change lists a turn's writes returned already settle a request of many parts.

A tool or script that writes an Office file returns what differs from the file before it
(tools/_what_changed.py), so the model has seen what it changed. Sending the request back beside
the files is a whole step more, and is worth it only where a list is missing or cut, or where the
request names something the files don't have and the lists don't show as replaced
by what it names beside that."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from langchain_core.messages import ToolMessage

from .delivery_check import OFFICE_SUFFIXES, destinations
from .messages import tool_result_value
from .tool_deferral import unwrap_use_tool_call

# What these write holds only what another file holds.
_COPIES = frozenset({"CopyFile", "MoveFile"})
_A_FILE = re.compile(r"[\w./\\-]+\.[A-Za-z]{2,5}\b")
# A code (TRAIN-042) or an amount. A small whole number is more often a count of things to do.
_VALUE = re.compile(
    r"(?<![A-Za-z0-9_.])(?:(?<!-)[A-Za-z]+(?:[-_/][A-Za-z0-9]+)*[-_/]\d[A-Za-z0-9_-]*"
    r"|(?:(?<![\w)])[-\u2212])?(?:\d[\d,]*\.\d+|\d{1,3}(?:,\d{3})+|\d{3,}))(?![A-Za-z0-9_])"
)

_QUOTE = r"[\s`\"'“”‘’「」]*"
_INTO = rf"{_QUOTE}(?:→|->|=>|改为|改成|换成|替换为|替换成|变为){_QUOTE}"
# These alone can as well add one amount to another.
_WITH_VERB = rf"{_QUOTE}\b(?:to|with|into)\b{_QUOTE}"
# Earlier in its sentence, these make a replacement unwanted. Later ones guard something else.
_NOT_ASKED = re.compile(
    r"\b(?:not|never|no|without|avoid|instead|rather|cannot|stop|undo|revert)\b"
    r"|n['’]t\b|不|别|勿|莫|禁|撤销|避免",
    re.IGNORECASE,
)
# Anywhere in its sentence, these can tie it to something only a reader can tell.
_MAYBE = re.compile(
    r"\b(?:only|when|whenever|where|wherever|after|before|until|once|while|except|subject)\b"
    r"|仅|只|后|前|时|才|除了",
    re.IGNORECASE,
)
# These do so from another sentence too.
_CONDITION = re.compile(
    r"\b(?:if|unless|provided|providing|assuming|otherwise|in case|as long as|approv\w*"
    r"|condition(?:al(?:ly)?)?)\b|如果|如若|若|假如|要是|除非|否则|前提|条件|批准|同意|获批",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"[.;!?。；！？\n](?=\s|$|[^\x00-\x7f])")
_VERB = r"\b(?:chang|replac|renam|updat|correct|turn|switch|set)\w*\b[^,;.\n]{0,60}?"
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def exact_values(request: str) -> list[str]:
    """The codes and amounts that a request gives."""
    return list(dict.fromkeys(_VALUE.findall(_A_FILE.sub(" ", request))))


def holds_value(held: str, value: str) -> bool:
    """Whether the text has this code or amount itself, not a longer one it is a part of. 1,140 may
    be written 1140 or 1140.00, but not -1140."""
    value, held = (
        _THOUSANDS.sub("", text.casefold().replace("\u2212", "-")) for text in (value, held)
    )
    number = value.lstrip("-")[0].isdigit()
    ends = (r"(?<![\d.])(?<!\s-)(?<!\(-)(?<!^-)", r"(?!\d|\.\d*[1-9])")
    if not number:
        ends = (r"(?<![a-z0-9_])", r"(?![a-z0-9_])")
    zeros = "0*" if number and "." in value else ""
    return re.search(ends[0] + re.escape(value) + zeros + ends[1], held) is not None


def names_it(text: str, named: str) -> bool:
    """`total` does not name `Subtotal`, nor 1,140 the amount 11,140."""
    if exact_values(named) == [named]:
        return holds_value(text, named)
    return re.search(rf"(?<!\w){re.escape(named.casefold())}(?!\w)", text) is not None or (
        not named.isascii() and named.casefold() in text
    )


def replaced(request: str, named: Sequence[str]) -> dict[str, str]:
    """What the request says gives way to what: `Draft` to `Final`. Two names it only gives one
    after the other, such as a total to keep and a reserve to set, are no such pair. Nor is a name
    it gives twice: `Draft` can be replaced in one place and kept in another. A replacement it
    forbids or ties to a condition is left to the closing check too."""
    pairs: dict[str, str] = {}
    if _CONDITION.search(request):
        return pairs
    for old in named:
        if len(re.findall(rf"(?<!\w){re.escape(old)}(?!\w)", request, re.IGNORECASE)) > 1:
            continue
        for new in named:
            one, other = re.escape(old), rf"{re.escape(new)}(?!\w)"
            stated = rf"{one}{_INTO}{other}|{_VERB}(?<!\w){one}{_WITH_VERB}{other}"
            if old == new or (found := re.search(stated, request, re.IGNORECASE)) is None:
                continue
            before = _SENTENCE_END.split(request[: found.end()])[-1]
            sentence = before + _SENTENCE_END.split(request[found.end() :])[0]
            if _NOT_ASKED.search(before) is None and _MAYBE.search(sentence) is None:
                pairs[old] = new
    return pairs


class ChangeLists:
    """The lists the writes of a turn returned, by file."""

    def __init__(
        self, turn: Sequence[Any], writers: set[str], resolve_file: Callable[[str], Path]
    ) -> None:
        self._whole: dict[Path, bool] = {}
        self._entries: list[dict[str, Any]] = []
        calls = {
            call["id"]: unwrap_use_tool_call(call["name"], call.get("args") or {})
            for message in turn
            for call in getattr(message, "tool_calls", None) or []
        }
        for message in turn:
            if not isinstance(message, ToolMessage) or message.status == "error":
                continue
            name, args = calls.get(message.tool_call_id, ("", {}))
            value = tool_result_value(message.content)
            for path, entry in _writes(
                name, args, value if isinstance(value, dict) else {}, writers
            ):
                try:
                    file = resolve_file(path)
                except Exception:
                    continue
                self._whole[file] = self._whole.get(file, True) and _is_whole(entry)
                self._entries.append(entry or {})

    def settle(
        self,
        files: Sequence[Path],
        text: str,
        held: str,
        named: Sequence[str],
        pairs: Mapping[str, str],
    ) -> bool:
        """Whether every one of `files` came with its whole list, something changed in them, each
        text of `pairs` gave way to the one the request puts for it and is nowhere in all that the
        files hold (`held`), and what else the request names is in the `text` they show. Of that
        there can be one: two amounts that are both there can stand in each other's place, which
        only a reader sees."""
        others = [name for name in named if name not in pairs and name not in pairs.values()]
        return (
            all(self._whole.get(file, False) for file in files)
            and any(
                isinstance(entry.get("changes"), list)
                or entry.get("other_changes")
                or entry.get("new_sheets")
                for entry in self._entries
            )
            and all(
                not _still_there(held, old) and self._gave_way(old, pairs[old]) for old in pairs
            )
            and len(others) < 2
            and all(names_it(text, name) for name in [*others, *pairs.values()])
        )

    def _gave_way(self, words: str, new: str) -> bool:
        """Whether `new` stands where `words` did."""
        for entry in self._entries:
            changes = entry.get("changes")
            places: dict[str, list[str]] = {}
            for change in changes if isinstance(changes, list) else []:
                # Two texts with nothing in common are listed as one removed and one added there.
                place = places.setdefault(str(change.get("where")), ["", ""])
                place[0] += str(change.get("before", "")).casefold() + "\n"
                place[1] += str(change.get("after", "")).casefold() + "\n"
            for was, now in places.values():
                if names_it(was, words) and names_it(now, new) and not names_it(was, new):
                    return True
        return False


def _still_there(held: str, old: str) -> bool:
    """`held` joins what stands in neighbouring parts, so a word counts also inside a longer one."""
    return names_it(held, old) or (exact_values(old) != [old] and old.casefold() in held)


def _is_whole(entry: dict[str, Any] | None) -> bool:
    return bool(entry) and not (
        entry.get("not_compared") or entry.get("changes_not_listed")  # type: ignore[union-attr]
    )


def _writes(
    name: str, args: dict[str, Any], value: dict[str, Any], writers: set[str]
) -> list[tuple[str, dict[str, Any] | None]]:
    """Each Office file a call wrote, with its list."""
    listed = value.get("what_changed")
    entries = [e for e in listed if isinstance(e, dict)] if isinstance(listed, list) else []
    if name in writers and name not in _COPIES:
        # A copy that a refused overwrite was saved as is named in the result only.
        saved = [value["path"]] if value.get("saved_as_copy") else destinations(args)
        found = [(path, entries[0] if entries else None) for path in saved]
    else:
        by_file = {e.get("file"): e for e in entries}
        found = [(path, by_file.get(path)) for path in value.get("files_written") or []]
    return [
        (path, entry)
        for path, entry in found
        if isinstance(path, str) and path.lower().endswith(OFFICE_SUFFIXES)
    ]
