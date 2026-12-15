"""Read the transcript and tool outcomes of a single checkpoint without running the graph."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, ToolMessage

from ..config import Settings
from ..runtime import Environments
from ..thread_paths import script_output_dir
from ..tool_titles import current_tool_name
from ..tools import (
    SCHEDULED_THREAD_PREFIX,
    ConversationTranscript,
    WorkspaceScope,
    disabled_skill_names,
    load_builtin_skills,
    load_skills,
)
from .messages import (
    extract_text,
    serialize_history_for_ws_lg,
    split_attached_files,
    starts_a_turn,
    strip_mode_note,
)


def _allowed(scope: WorkspaceScope, path: str, root: str | None) -> Path | None:
    try:
        # A relative name must not silently refer to a different file after a workspace switch.
        expanded = Path(path).expanduser()
        if root and not expanded.is_absolute():
            original = Path(root) / expanded
            if not original.is_absolute():
                return None
            return scope.resolve(str(original))
        return scope.resolve(path)
    except (OSError, ValueError, RuntimeError):
        return None


def _paths(value: Any) -> Iterator[str]:
    if isinstance(value, list):
        for item in value:
            yield from _paths(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == "paths" and isinstance(item, list):
                yield from (path for path in item if isinstance(path, str))
            elif isinstance(item, str) and (key == "path" or key.endswith("_path")):
                yield item
            else:
                yield from _paths(item)


_INHERITED = "coscribe_inherited_output"


def _allowed_call(
    scope: WorkspaceScope, call: dict[str, Any], root: str | None, inherited: dict[str, Any]
) -> bool:
    args = call.get("args")
    tool = current_tool_name(call.get("name", ""))
    if tool in {"Grep", "Glob"} and isinstance(args, dict) and "path" not in args:
        # Both tools search "." when the caller omits the path.
        return _allowed(scope, ".", root) is not None
    if tool == "BuildPresentation" and isinstance(args, dict):
        # Inspecting a template may return slide text before the output even exists.
        inputs = [args.get("template"), args.get("pages_dir")]
        if isinstance(args.get("sources"), list):
            inputs.extend(args["sources"])
        if any(p and (not isinstance(p, str) or not _allowed(scope, p, root)) for p in inputs):
            return False
    if tool == "CompareDocuments" and isinstance(args, dict):
        for key in ("before", "after"):
            document = args.get(key)
            if not isinstance(document, str) or not _allowed(scope, document, root):
                return False
    # ReadSkillFile paths belong to the plugin, independently of the active workspace.
    if tool == "ReadSkillFile" and isinstance(args, dict):
        name, path = args.get("name"), args.get("path")
        if not scope.skill_reference or not isinstance(name, str) or not isinstance(path, str):
            return False
        try:
            scope.skill_reference(name, path)
            return True
        except (OSError, ValueError, RuntimeError):
            return False
    recorded = inherited.get(call.get("id", ""))
    return all(path == recorded or _allowed(scope, path, root) for path in _paths(call))


def _visible_turn(turn: list[Any], scope: WorkspaceScope) -> list[Any]:
    first = turn[0]
    human = isinstance(first, HumanMessage)
    root = first.response_metadata.get("coscribe_root") if human else None
    files = [
        path
        for message in turn
        if isinstance(message, HumanMessage)
        for path in split_attached_files(extract_text(message.content))[1]
    ]
    kept = [p for p in files if _allowed(scope, p, root)]
    # A refused read contributed no file contents. Keep checking pending calls.
    failed = {m.tool_call_id for m in turn if isinstance(m, ToolMessage) and m.status == "error"}
    calls = (
        call for m in turn for call in getattr(m, "tool_calls", []) if call.get("id") not in failed
    )
    inherited = {
        m.tool_call_id: m.response_metadata[_INHERITED]
        for m in turn
        if isinstance(m, ToolMessage) and _INHERITED in m.response_metadata
    }
    if kept == files and all(_allowed_call(scope, call, root, inherited) for call in calls):
        return turn
    if not human:
        return []
    # Tool results, image blocks and the answer may all quote the revoked input. Keep
    # one user position so that an edit in a later visible turn still targets its own turn.
    notice = "[Folder access changed]"
    if kept:
        notice += f"\n(Attached files, now in the workspace: {', '.join(kept)})"
    return [HumanMessage(notice, id=first.id, response_metadata=first.response_metadata)]


@dataclass(frozen=True)
class Transcript:
    """One epoch. Only the owning conversation sees the tool results and raw messages."""

    messages: list[Any]
    updated_at: str | None = None

    def visible(self, scope: WorkspaceScope | None) -> Transcript:
        if scope is None:
            return Transcript([], self.updated_at)
        visible: list[Any] = []
        start = 0
        for i, message in enumerate(self.messages):
            if i and starts_a_turn(message):
                visible.extend(_visible_turn(self.messages[start:i], scope))
                start = i
        if self.messages:
            visible.extend(_visible_turn(self.messages[start:], scope))
        return Transcript(visible, self.updated_at)

    @cached_property
    def entries(self) -> list[dict[str, Any]]:
        """Replay in order, including each completed tool outcome at its call site."""
        # Pending calls have no result. Preserve the existing replay rules for errors,
        # renamed tools and compaction without serializing every thread for the sidebar.
        return serialize_history_for_ws_lg(self.messages)

    @property
    def preview(self) -> str:
        for message in self.messages:
            if getattr(message, "type", None) != "human":
                continue
            text = extract_text(message.content)
            if message.additional_kwargs.get("lc_source") == "summarization" or text.startswith(
                "[Earlier conversation compacted to save context.]"
            ):
                continue
            return strip_mode_note(text)
        return ""


class CheckpointConversations:
    def __init__(
        self, checkpointer: Any, scope_for: Callable[[str], WorkspaceScope | None] | None = None
    ) -> None:
        self._scope_for = scope_for
        self._checkpointer = checkpointer

    async def thread_ids(self) -> list[str]:
        # Same setup the sidebar listing does: a fresh database has no tables yet.
        await self._checkpointer.setup()
        cursor = await self._checkpointer.conn.execute(
            "SELECT DISTINCT thread_id FROM checkpoints ORDER BY thread_id"
        )
        ids = [row[0] for row in await cursor.fetchall()]
        return [i for i in ids if isinstance(i, str) and not i.startswith(SCHEDULED_THREAD_PREFIX)]

    @staticmethod
    def transcript_scope(
        settings: Settings, thread_id: str, root: Path, extra: list[Path]
    ) -> WorkspaceScope | None:
        def skill_reference(name: str, path: str) -> Path:
            if name not in disabled_skill_names(settings.state_dir):
                local = load_skills(settings.skills_dir, create_if_missing=False)
                skills = {s.name: s for s in load_builtin_skills() + local}
                if name in skills:
                    return skills[name].reference(path)
            raise PermissionError("Skill unavailable")

        try:
            if not root.is_dir():
                return None
            grants = Environments(settings.state_dir).thread_folders(thread_id)
            output = script_output_dir(settings.state_dir, thread_id)
            return WorkspaceScope(
                root,
                extra_readable=[*extra, *grants, settings.skills_dir, output],
                create_root=False,
                skill_reference=skill_reference,
            )
        except (OSError, RuntimeError, ValueError):
            return None

    @staticmethod
    def fork_outputs(messages: list[Any], state_dir: Path, source: str) -> list[Any]:
        """Keep provenance on the copied result only. A fork never gains filesystem
        access to the source thread or any of its future output."""
        folder = script_output_dir(state_dir, source).resolve()
        outputs: dict[str, str] = {}
        copied = []
        for message in messages:
            for call in getattr(message, "tool_calls", []):
                if current_tool_name(call["name"]) not in {"Read", "Grep", "Glob"}:
                    continue
                path = call["args"].get("path")
                if not isinstance(path, str) or not Path(path).is_absolute():
                    continue
                try:
                    location = Path(path).resolve()
                except (OSError, ValueError, RuntimeError):
                    continue
                if location == folder or location.parent == folder:
                    outputs[call["id"]] = path
            if isinstance(message, ToolMessage) and message.status == "success":
                original = outputs.pop(message.tool_call_id, None)
                if original:
                    metadata = {**message.response_metadata, _INHERITED: original}
                    message = message.model_copy(update={"response_metadata": metadata})
            copied.append(message)
        return copied

    @staticmethod
    def visible_messages(messages: list[Any], scope: WorkspaceScope | None) -> list[Any]:
        return Transcript(messages).visible(scope).messages

    @staticmethod
    def from_snapshot(snapshot: Any) -> Transcript:
        return Transcript(list((snapshot.values or {}).get("messages", [])))

    @classmethod
    async def current(cls, graph: Any, config: dict[str, Any]) -> Transcript:
        """Use the conversation's existing graph reader, including its pending writes."""
        return cls.from_snapshot(await graph.aget_state(config))

    async def read(self, thread_id: str) -> Transcript | None:
        """Read a stored thread without opening a session or constructing a graph."""
        checkpoint = await self._checkpointer.aget_tuple({"configurable": {"thread_id": thread_id}})
        if checkpoint is None:
            return None
        data = checkpoint.checkpoint
        view = Transcript(list(data["channel_values"].get("messages", [])), data.get("ts"))
        return view.visible(self._scope_for(thread_id)) if self._scope_for else view

    @staticmethod
    def attachments(messages: list[Any], scope: WorkspaceScope) -> dict[str, bool]:
        """Resolve current files in display order, retaining the last message's fork marker."""
        found: dict[str, bool] = {}
        for message in messages:
            if not isinstance(message, HumanMessage):
                continue
            _, files = split_attached_files(extract_text(message.content))
            for path in files:
                resolved = _allowed(scope, path, message.response_metadata.get("coscribe_root"))
                if resolved is not None and resolved.is_file():
                    found[str(resolved)] = bool(
                        message.response_metadata.get("coscribe_forked_activity")
                    )
        return found

    async def transcript(self, thread_id: str) -> ConversationTranscript | None:
        """Keep the text-only view used when a different conversation reads this thread."""
        view = await self.read(thread_id)
        if view is None:
            return None
        messages = []
        for message in view.messages:
            if message.type not in ("human", "ai"):
                continue
            text = extract_text(message.content)
            if message.type == "human":
                text = strip_mode_note(text)
            if text.strip():
                messages.append(("user" if message.type == "human" else "assistant", text))
        return ConversationTranscript(updated_at=view.updated_at or "", messages=messages)
