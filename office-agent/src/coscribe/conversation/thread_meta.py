"""What coscribe keeps about a conversation beyond its messages. For the sidebar: which group
it sits in, whether it's archived, and whether it finished while nobody was looking, in a small
JSON file per conversation and one file for the group names (so an empty group survives and
groups keep their order). And the model and effort level it last ran on, so that reopening it
after the server restarts keeps them: sessions live only as long as the server process, and the
desktop app starts a new one each launch."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager, suppress
from contextvars import ContextVar
from pathlib import Path
from threading import RLock
from typing import Any, Protocol

from openai import OpenAIError

from .. import tools
from ..config import Settings
from ..state_files import StateUnreadable, forget_state, read_state, read_text_with_retry
from ..thread_paths import thread_file
from ._group_recovery import GroupChange, sync_records

logger = logging.getLogger(__name__)

MAX_GROUP_NAME = 60
# Sessions and the web routes create separate stores for the same sidebar.
_META_LOCK = RLock()


class ThreadMetaStore:
    def __init__(self, state_dir: str | Path) -> None:
        self.root = Path(state_dir)

    def _path(self, thread_id: str) -> Path:
        return thread_file(self.root, thread_id, ".meta.json")

    @property
    def _groups_path(self) -> Path:
        return self.root / "thread_groups.json"

    @contextmanager
    def _ready(self, *, changing: bool = True) -> Iterator[None]:
        with _META_LOCK:
            self._recover(changing=changing)
            yield

    @property
    def _intent(self) -> Path:
        return self.root / ".thread-group-change.json"

    def get(self, thread_id: str, *, changing: bool = False) -> dict[str, Any]:
        with self._ready(changing=changing):
            return self._read(thread_id, changing=changing)

    def _read(self, thread_id: str, *, changing: bool = False) -> dict[str, Any]:
        data = read_state(self._path(thread_id), dict, changing=changing)
        value = data.get("compact_percent")
        return {
            **({"compact_percent": value} if type(value) is int and 30 <= value <= 99 else {}),
            "closed_outputs": data.get("closed_outputs", {}),
            "group": data.get("group") or None,
            "archived": bool(data.get("archived", False)),
            "unseen": bool(data.get("unseen", False)),
            # Taken out of the archive by hand: archiving for inactivity leaves it alone.
            "kept": bool(data.get("kept", False)),
        }

    def update(self, thread_id: str, **fields: Any) -> dict[str, Any]:
        with self._ready():
            return self._store(thread_id, {**self._read(thread_id, changing=True), **fields})

    def _store(self, thread_id: str, meta: dict[str, Any]) -> dict[str, Any]:
        if meta.get("compact_percent") is None:
            meta.pop("compact_percent", None)
        if meta == {
            "group": None,
            "archived": False,
            "unseen": False,
            "kept": False,
            "closed_outputs": {},
        }:
            self._path(thread_id).unlink(missing_ok=True)
        else:
            tools.document_files.write_state_json(self._path(thread_id), meta, root=self.root)
        return meta

    def delete(self, thread_id: str) -> None:
        with self._ready():
            forget_state(self._path(thread_id))
        ThreadModelStore(self.root).forget(thread_id)

    def mark_finished(self, thread_id: str, watched: bool) -> None:
        """A turn ended: worth reviewing unless someone was looking."""
        if not watched and not self.get(thread_id)["unseen"]:
            self.update(thread_id, unseen=True)

    def mark_seen(self, thread_id: str) -> None:
        if self.get(thread_id)["unseen"]:
            self.update(thread_id, unseen=False)

    def groups(self, *, changing: bool = False) -> list[str]:
        with self._ready(changing=changing):
            return self._group_names(changing=changing)

    def _group_names(self, *, changing: bool) -> list[str]:
        data = read_state(self._groups_path, list, changing=changing)
        return [g for g in data if isinstance(g, str)]

    def add_group(self, name: str) -> str:
        with self._ready():
            name = name.strip()[:MAX_GROUP_NAME]
            if not name:
                raise ValueError("A group needs a name.")
            groups = self._group_names(changing=True)
            existing = next((g for g in groups if g.casefold() == name.casefold()), None)
            if existing is not None:
                return existing
            tools.document_files.write_state_json(
                self._groups_path, [*groups, name], root=self.root
            )
            return name

    def _regroup(self, old: str, new: str | None, groups: list[str]) -> None:
        if old == new:
            return
        members = {}
        for path in self.root.glob("*.meta.json"):
            thread_id = path.name.removesuffix(".meta.json")
            meta = read_state(self._path(thread_id), dict, changing=True)
            if meta.get("group") == old:
                members[thread_id] = meta
        change = GroupChange(old, new, list(members))
        change.keep(self._intent)
        try:
            for thread_id, meta in members.items():
                self._store(thread_id, {**meta, "group": new})
            sync_records(self.root, [self._path(t) for t in members])
            # The group index is the commit point: it cannot lead the member writes.
            tools.document_files.write_state_json(self._groups_path, groups, root=self.root)
        except OSError:
            self._recover()
            raise
        sync_records(self.root, [self._groups_path])
        # Once the new index is durable, cleanup cannot turn success into a failed rename.
        with suppress(OSError):
            self._forget_intent()

    def _forget_intent(self) -> None:
        self._intent.unlink()
        sync_records(self.root, [])

    def _recover(self, *, changing: bool = True) -> None:
        pending = GroupChange.read(self._intent)
        if pending is None:
            return
        try:
            # Do not interpret an unreadable/malformed index as a committed deletion.
            groups = json.loads(read_text_with_retry(self._groups_path))
            if not isinstance(groups, list) or not all(isinstance(g, str) for g in groups):
                raise ValueError
            if pending.old in groups:
                for t in pending.members:
                    self._restore_group(t, pending)
                sync_records(self.root, [self._path(t) for t in pending.members])
            elif pending.new is not None and pending.new not in groups:
                raise ValueError
            elif not changing:
                # A leftover intent cannot hide the committed sidebar. Leave it for the
                # next writer if the volume still won't allow cleanup.
                with suppress(OSError):
                    sync_records(self.root, [self._groups_path])
                    self._forget_intent()
                return
            sync_records(self.root, [self._groups_path])
            self._forget_intent()
        except (OSError, ValueError, RecursionError) as exc:
            raise StateUnreadable(
                "Could not finish recovering the group change. Try again."
            ) from exc

    def _restore_group(self, thread_id: str, pending: GroupChange) -> None:
        path = self._path(thread_id)
        try:
            meta = json.loads(read_text_with_retry(path))
        except FileNotFoundError:
            if pending.new is not None:
                raise
            # Clearing the last field removes an otherwise empty record.
            meta = self._read(thread_id, changing=True)
        if not isinstance(meta, dict):
            raise ValueError
        if meta.get("group") == pending.new:
            self._store(thread_id, {**meta, "group": pending.old})

    def rename_group(self, old: str, new: str) -> str:
        with self._ready():
            new = new.strip()[:MAX_GROUP_NAME]
            if not new:
                raise ValueError("A group needs a name.")
            groups = self._group_names(changing=True)
            if old not in groups:
                raise KeyError(old)
            clash = next((g for g in groups if g != old and g.casefold() == new.casefold()), None)
            if clash is not None:
                raise ValueError(f"There's already a group called {clash!r}.")
            self._regroup(old, new, [new if g == old else g for g in groups])
            return new

    def delete_group(self, name: str) -> None:
        """Its conversations become ungrouped."""
        with self._ready():
            groups = self._group_names(changing=True)
            if name not in groups:
                raise KeyError(name)
            self._regroup(name, None, [g for g in groups if g != name])


class ThreadModelStore:
    def __init__(self, state_dir: str | Path) -> None:
        self.root = Path(state_dir)

    def _path(self, thread_id: str) -> Path:
        return thread_file(self.root, thread_id, ".model.json")

    def get(self, thread_id: str) -> tuple[str, str] | None:
        """("provider:model", effort), or None when the conversation never chose one."""
        try:
            data = json.loads(self._path(thread_id).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        model, effort = data.get("model"), data.get("effort")
        if not isinstance(model, str) or ":" not in model or not isinstance(effort, str):
            return None
        return model, effort

    def set(self, thread_id: str, model: str, effort: str) -> None:
        try:
            tools.document_files.write_state_json(
                self._path(thread_id), {"model": model, "effort": effort}, root=self.root
            )
        except OSError:
            # The switch itself worked; only a restart would lose it.
            logger.warning("Could not save the model of thread %r", thread_id)

    def forget(self, thread_id: str) -> None:
        self._path(thread_id).unlink(missing_ok=True)


class _Opening(Protocol):
    _fallback_model: bool
    settings: Settings
    thread_id: str
    _model_string: str
    _effort: str
    _configured_models: Callable[[], list[str]]

    def _conversation_model(self, model_string: str, effort: str) -> tuple[Any, Any]: ...


def opening_model(session: _Opening) -> tuple[Any, Any]:
    """The conversation's model at its effort, and the effort's fit: its saved choice while that
    model is still turned on and builds, else the default it was given, else none. Sets the
    session's model string and effort to the one it opens on."""
    saved = ThreadModelStore(session.settings.state_dir).get(session.thread_id)
    session._fallback_model = False
    if saved and saved[0] in session._configured_models():
        try:
            fitted = session._conversation_model(*saved)
        except (ValueError, OpenAIError) as exc:
            logger.warning("Opening without the saved model (%s)", type(exc).__name__)
        else:
            session._model_string, session._effort = saved
            return fitted
    session._fallback_model = saved is not None
    try:
        return session._conversation_model(session._model_string, session._effort)
    except (ValueError, OpenAIError) as exc:
        logger.warning("Opening without the default model (%s)", type(exc).__name__)
        session._model_string = ""
        return session._conversation_model("", session._effort)


# Workers can outlive a cancelled turn. Only an opaque marker travels in their context.
_turn: ContextVar[object | None] = ContextVar("search_turn", default=None)
_Account = tuple[str, Mapping[str, Mapping[str, str]]]


class SearchAccount:
    """In memory only. The saved model name alone cannot identify a billable connection."""

    def __init__(self) -> None:
        self._switch = asyncio.Lock()
        self._built: tuple[object, _Account] | None = None
        self._active: tuple[object, _Account] | None = None
        self._turn: object | None = None

    @asynccontextmanager
    async def switching(self) -> AsyncIterator[None]:
        # A second tab can switch while the first is waiting to send state. Do not let
        # one attempt publish another's connection or a failed reload replace a key.
        async with self._switch:
            self._active = self._built = self._turn = None
            try:
                yield
            finally:
                self._built = None

    def built(self, model: object, name: str, providers: Mapping[str, Mapping[str, str]]) -> None:
        # Keep only the connection passed to the resolver, never re-read a mutable alias.
        self._active = self._turn = None
        prefix = name.partition(":")[0]
        config = providers.get(prefix)
        self._built = (model, (name, {prefix: dict(config)})) if config else None

    def confirm(self, model: object) -> None:
        built, self._built = self._built, None
        self._active = built if built is not None and built[0] is model else None

    def turn(self, started: bool) -> None:
        self._turn = object() if started and self._active is not None else None
        _turn.set(self._turn)

    def current(self, model: object, name: str) -> _Account | None:
        active, turn = self._active, self._turn
        if active is None or turn is None or _turn.get() is not turn:
            return None
        built_model, account = active
        if built_model is not model or account[0] != name:
            return None
        return account if self._active is active and self._turn is turn else None
