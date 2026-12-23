"""What coscribe keeps about a conversation beyond its messages. For the sidebar: which group
it sits in, whether it's archived, and whether it finished while nobody was looking, in a small
JSON file per conversation and one file for the group names (so an empty group survives and
groups keep their order). And the model and effort level it last ran on, so that reopening it
after the server restarts keeps them: sessions live only as long as the server process, and the
desktop app starts a new one each launch."""

from __future__ import annotations

import contextlib
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from openai import OpenAIError

from .. import tools
from ..config import Settings
from ..state_files import forget_state, read_state
from ..thread_paths import thread_file

logger = logging.getLogger(__name__)

MAX_GROUP_NAME = 60


class ThreadMetaStore:
    def __init__(self, state_dir: str | Path) -> None:
        self.root = Path(state_dir)

    def _path(self, thread_id: str) -> Path:
        return thread_file(self.root, thread_id, ".meta.json")

    @property
    def _groups_path(self) -> Path:
        return self.root / "thread_groups.json"

    def get(self, thread_id: str, *, changing: bool = False) -> dict[str, Any]:
        data = read_state(self._path(thread_id), dict, changing=changing)
        return {
            "closed_outputs": data.get("closed_outputs", {}),
            "group": data.get("group") or None,
            "archived": bool(data.get("archived", False)),
            "unseen": bool(data.get("unseen", False)),
            # Taken out of the archive by hand: archiving for inactivity leaves it alone.
            "kept": bool(data.get("kept", False)),
        }

    def update(self, thread_id: str, **fields: Any) -> dict[str, Any]:
        return self._store(thread_id, {**self.get(thread_id, changing=True), **fields})

    def _store(self, thread_id: str, meta: dict[str, Any]) -> dict[str, Any]:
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
        data = read_state(self._groups_path, list, changing=changing)
        return [g for g in data if isinstance(g, str)]

    def add_group(self, name: str) -> str:
        name = name.strip()[:MAX_GROUP_NAME]
        if not name:
            raise ValueError("A group needs a name.")
        groups = self.groups(changing=True)
        existing = next((g for g in groups if g.casefold() == name.casefold()), None)
        if existing is not None:
            return existing
        tools.document_files.write_state_json(self._groups_path, [*groups, name], root=self.root)
        return name

    def _regroup(self, old: str, new: str | None, groups: list[str]) -> None:
        """Moves every conversation of `old` to `new` and replaces the list of groups, or changes
        nothing: a conversation whose record can't be read or written would be left in a group
        that is gone."""
        members = {}
        for path in self.root.glob("*.meta.json"):
            thread_id = path.name.removesuffix(".meta.json")
            meta = self.get(thread_id, changing=True)
            if meta["group"] == old:
                members[thread_id] = meta
        moved = []
        try:
            for thread_id, meta in members.items():
                self._store(thread_id, {**meta, "group": new})
                moved.append(thread_id)
            tools.document_files.write_state_json(self._groups_path, groups, root=self.root)
        except OSError:
            for thread_id in moved:
                with contextlib.suppress(OSError):
                    self._store(thread_id, members[thread_id])
            raise

    def rename_group(self, old: str, new: str) -> str:
        new = new.strip()[:MAX_GROUP_NAME]
        if not new:
            raise ValueError("A group needs a name.")
        groups = self.groups(changing=True)
        if old not in groups:
            raise KeyError(old)
        clash = next((g for g in groups if g != old and g.casefold() == new.casefold()), None)
        if clash is not None:
            raise ValueError(f"There's already a group called {clash!r}.")
        self._regroup(old, new, [new if g == old else g for g in groups])
        return new

    def delete_group(self, name: str) -> None:
        """Its conversations become ungrouped."""
        groups = self.groups(changing=True)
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
    if saved and saved[0] in session._configured_models():
        try:
            fitted = session._conversation_model(*saved)
        except (ValueError, OpenAIError) as exc:
            logger.warning("Opening without the saved model (%s)", type(exc).__name__)
        else:
            session._model_string, session._effort = saved
            return fitted
    try:
        return session._conversation_model(session._model_string, session._effort)
    except (ValueError, OpenAIError) as exc:
        logger.warning("Opening without the default model (%s)", type(exc).__name__)
        session._model_string = ""
        return session._conversation_model("", session._effort)
