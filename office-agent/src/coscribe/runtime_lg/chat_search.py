"""What a chat says, for finding the chat again by its words or its files' names (#2081).

The saved message files tell which chats could match. They also hold text that an edit, a rewind,
a compaction or a removed folder took out of view, so `CheckpointConversations.search` shows a
match only after finding it in what the chat still shows."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, NamedTuple

from ..runtime import redactor
from ..state_files import UnreadableChat
from ..tool_titles import TOOL_TITLES, current_tool_name
from ..tools import MessagingStore
from .chat_store import ChatSaver
from .messages import (
    extract_text,
    serialize_history_for_ws_lg,
    split_attached_files,
    strip_mode_note,
    tool_result_value,
)

if TYPE_CHECKING:
    from .conversation_source import CheckpointConversations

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
    return re.compile(re.escape(query), re.IGNORECASE if query.lower() != query.upper() else 0)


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


def _excerpt(hit: re.Match[str]) -> tuple[str, str, str]:
    text = hit.string
    start, stop = max(0, hit.start() - _BEFORE), hit.end() + _AFTER
    before = "…" * (start > 0) + text[start : hit.start()].lstrip()
    after = text[hit.end() : stop].rstrip() + "…" * (stop < len(text))
    return before, hit.group(), after


def newest_match(
    entries: list[dict[str, Any]], wanted: re.Pattern[str]
) -> tuple[str, str, str] | None:
    for entry in reversed(entries):
        for text in _shown(entry):
            if hit := wanted.search(text):
                return _excerpt(hit)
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


def may_match(
    saver: ChatSaver,
    thread_id: str,
    wanted: re.Pattern[str],
    stored: re.Pattern[str],
    redact: Callable[[str], str] | None,
) -> bool:
    """False only when nothing the chat ever saved matches."""
    try:
        return any(
            wanted.search(redact(text) if redact else text)
            for message in saver.saved_with(thread_id, stored)
            for text in _saved_texts(message)
        )
    except UnreadableChat:
        # The damage may be in a line the chat no longer uses: reading the chat decides.
        return True


class HistoricalMessage(NamedTuple):
    reference: dict[str, str]
    role: str
    timestamp: datetime | None
    text: str
    files: tuple[str, ...]

    def match(
        self, wanted: re.Pattern[str], since: datetime | None, until: datetime | None
    ) -> dict[str, Any] | None:
        if since and (not self.timestamp or self.timestamp < since):
            return None
        if until and (not self.timestamp or self.timestamp >= until):
            return None
        if hit := wanted.search(self.text):
            return {
                **self.metadata(),
                "snippet": "".join(_excerpt(hit)),
                "match_start": hit.start(),
            }
        for name in self.files:
            if wanted.search(name):
                return {"file_name": name, "reference": self.reference}
        return None

    def metadata(self) -> dict[str, Any]:
        return {
            "kind": "historical_data",
            "role": self.role,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "reference": self.reference,
        }

    def slice(self, start: int = 0) -> dict[str, Any]:
        total = len(self.text)
        stop = min(total, start + 2000)
        return {
            **self.metadata(),
            "text": self.text[start:stop],
            "start": start,
            "total": total,
            "truncated": start > 0 or stop < total,
            "next_start": stop if stop < total else None,
        }


def _timestamp(stamp: Any) -> datetime | None:
    # Checkpoint time belongs to a save, possibly long after this message.
    if isinstance(stamp, str):
        try:
            parsed = datetime.fromisoformat(stamp)
            if parsed.tzinfo is not None:
                return parsed.astimezone(UTC)
        except (ValueError, OverflowError):
            pass
    return None


def original_messages(
    turn: list[Any],
    thread_id: str,
    generation: str,
    unique: set[str],
    redact: Callable[[str], str],
) -> Iterator[HistoricalMessage | None]:
    """A made file points to the request in its own turn, never the tool's payload."""
    made = []
    if any(m.type == "tool" for m in turn):
        made = [
            name
            for entry in serialize_history_for_ws_lg(turn)
            if entry["kind"] == "tool"
            for name in _shown(entry)
        ]
    for message in turn:
        if message.type not in ("human", "ai"):
            continue
        entries = serialize_history_for_ws_lg([message])
        if not entries or entries[0]["kind"] == "system":
            continue
        entry = entries[0]
        text = redact(entry["text"])
        filenames = list(map(_name, entry.get("files", [])))
        if message is turn[0] and message.type == "human" and entry["kind"] == "user":
            filenames.extend(made)
        files = tuple(dict.fromkeys(redact(n) for n in filenames))
        if not text and not files:
            continue
        if message.id not in unique:
            yield None
            continue
        role = "assistant" if message.type == "ai" else "user"
        extra = message.additional_kwargs
        if extra.get("notice") or extra.get("lc_source") or MessagingStore.incoming(text):
            role = "other"
        content = json.dumps([role, text, files], ensure_ascii=False).encode()
        ref = {
            "thread_id": thread_id,
            "chat_generation": generation,
            "message_id": message.id,
            "digest": hashlib.sha256(content).hexdigest(),
        }
        yield HistoricalMessage(ref, role, _timestamp(entry.get("sent_at")), text, files)


class HistoryChanged(Exception):
    """Another checkpoint was saved while reading the same chat generation."""


# Chat ID -> message ID -> exact reference. IDs are only unique within a chat.
_Pending = dict[str, dict[str, dict[str, str]]]


@dataclass
class _Scan:
    source: CheckpointConversations
    store: MessagingStore
    actor: str
    wanted: re.Pattern[str]
    since: datetime | None
    until: datetime | None
    damaged: set[str] = field(default_factory=set)
    unchecked: set[str] = field(default_factory=set)

    async def originals(self, thread: str) -> list[HistoricalMessage | None]:
        try:
            return await self.source._originals(self.store, self.actor, thread)
        except UnreadableChat:
            self.damaged.add(thread)
        except HistoryChanged:
            self.unchecked.add(thread)
        return []

    async def page(
        self, candidates: AsyncIterator[tuple[str, bool]], skip: int, limit: int
    ) -> list[dict[str, Any]]:
        # Only verified matches count towards the offset or the extra hit for
        # "more". Keep scanning if any candidate vanished during verification.
        pending: _Pending = {}
        count = 0
        async for thread, _ in candidates:
            rows = await self.originals(thread)
            refs = {
                row.reference["message_id"]: row.reference
                for row in reversed(rows)
                if row and row.match(self.wanted, self.since, self.until)
            }
            if not refs:
                continue
            pending[thread] = refs
            count += len(refs)
            if count <= limit:
                continue
            results, skip = await self.verify(pending, skip, limit)
            if len(results) > limit:
                return results
            # Retain only references. Even a surviving hit may change while
            # scanning later chats to fill a short page.
            pending.clear()
            for hit in results:
                ref = hit["reference"]
                pending.setdefault(ref["thread_id"], {})[ref["message_id"]] = ref
            count = len(results)
        results, _ = await self.verify(pending, skip, limit)
        return results

    async def verify(
        self, pending: _Pending, skip: int, limit: int
    ) -> tuple[list[dict[str, Any]], int]:
        results: list[dict[str, Any]] = []
        if not pending:
            return results, skip
        current = set(await self.store.searchable_ids(self.actor, self.source, pending))
        for thread, references in pending.items():
            if thread not in current:
                continue
            for row in reversed(await self.originals(thread)):
                if not row or references.get(row.reference["message_id"]) != row.reference:
                    continue
                if not (hit := row.match(self.wanted, self.since, self.until)):
                    continue
                if skip:
                    skip -= 1
                    continue
                results.append(hit)
                if len(results) > limit:
                    return results, skip
        return results, skip


class MessageRetrieval(NamedTuple):
    source: CheckpointConversations

    async def candidates(
        self, ids: list[str], query: str, redact: Callable[[str], str] | None = None
    ) -> AsyncIterator[tuple[str, bool]]:
        chats = await self.source._ordered(ids)
        # Both spellings are constant across the scan, including JSON escapes on disk.
        wanted = words(query)
        escaped = json.dumps(query, ensure_ascii=False)[1:-1]
        stored = wanted if escaped == query else words(escaped)
        # Cross the worker boundary per candidate rather than per saved chat.
        matches = (
            (thread, number < len(chats))
            for number, thread in enumerate(chats, 1)
            if may_match(self.source._checkpointer, thread, wanted, stored, redact)
        )
        while candidate := await asyncio.to_thread(next, matches, None):
            yield candidate

    async def search(
        self,
        actor: str,
        query: str,
        *,
        thread_id: str | None = None,
        offset: int = 0,
        limit: int = 5,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> dict[str, Any]:
        """Latest chats first, then newest original messages first within each chat."""
        if not 2 <= len(query.strip()) <= len(query) <= 200:
            raise ValueError("Search for 2 to 200 characters.")
        if type(limit) is not int or not 1 <= limit <= 10 or type(offset) is not int or offset < 0:
            raise ValueError("Use a limit of 1 to 10 and a nonnegative offset.")
        if any(d is not None and d.tzinfo is None for d in (since, until)):
            raise ValueError("Include the time zone in the date range.")
        store = self.source._message_store(actor)
        if not store:
            return {
                "results": [],
                "more": False,
                "next_offset": None,
                "unreadable": 0,
                "unchecked": 0,
            }
        ids = await store.searchable_ids(
            actor, self.source, [thread_id] if thread_id is not None else None
        )
        scan = _Scan(self.source, store, actor, words(query), since, until)
        candidates = self.candidates(ids, query, redactor(store.state_dir))
        results = await scan.page(candidates, offset, limit)
        more = len(results) > limit
        return {
            "results": results[:limit],
            "more": more,
            "next_offset": offset + limit if more else None,
            "unreadable": len(scan.damaged),
            "unchecked": len(scan.unchecked),
        }

    async def read(
        self,
        actor: str,
        reference: dict[str, str],
        *,
        start: int = 0,
        before: int = 0,
        after: int = 0,
    ) -> dict[str, Any]:
        """Only an exact, currently visible original can anchor a bounded window."""
        if (
            type(start) is not int
            or start < 0
            or any(type(n) is not int or not 0 <= n <= 2 for n in (before, after))
        ):
            raise ValueError("Use a nonnegative start and at most two neighbors on each side.")
        stale = {"error": "invalid_reference", "message": "This reference is no longer valid."}
        thread = reference.get("thread_id")
        store = self.source._message_store(actor)
        if not thread or not store or not await store.searchable_ids(actor, self.source, [thread]):
            return stale
        try:
            rows = await self.source._originals(store, actor, thread)
        except HistoryChanged:
            return {
                "error": "temporarily_unavailable",
                "message": "Temporarily unavailable, retry.",
            }
        except UnreadableChat:
            return stale
        for i, row in enumerate(rows):
            if row and row.reference == reference:
                if start and start >= len(row.text):
                    return stale

                def context(window: list[HistoricalMessage | None]) -> list[dict[str, Any]]:
                    return [item.slice() if item else {"hidden": True} for item in window]

                return {
                    **row.slice(start),
                    "before": context(rows[max(0, i - before) : i]),
                    "after": context(rows[i + 1 : i + 1 + after]),
                }
        return stale
