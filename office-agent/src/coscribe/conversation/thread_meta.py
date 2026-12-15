"""What coscribe keeps about a conversation beyond its messages. For the sidebar: which group
it sits in, whether it's archived, and whether it finished while nobody was looking, in a small
JSON file per conversation and one file for the group names (so an empty group survives and
groups keep their order). And the model and effort level it last ran on, so that reopening it
after the server restarts keeps them: sessions live only as long as the server process, and the
desktop app starts a new one each launch."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from openai import OpenAIError

from .. import tools
from ..config import Settings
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

    def get(self, thread_id: str) -> dict[str, Any]:
        try:
            data = json.loads(self._path(thread_id).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        return {
            "closed_outputs": data.get("closed_outputs", {}),
            "group": data.get("group") or None,
            "archived": bool(data.get("archived", False)),
            "unseen": bool(data.get("unseen", False)),
            # Taken out of the archive by hand: archiving for inactivity leaves it alone.
            "kept": bool(data.get("kept", False)),
        }

    def update(self, thread_id: str, **fields: Any) -> dict[str, Any]:
        meta = self.get(thread_id)
        meta.update(fields)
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
        self._path(thread_id).unlink(missing_ok=True)
        ThreadModelStore(self.root).forget(thread_id)

    def mark_finished(self, thread_id: str, watched: bool) -> None:
        """A turn ended: worth reviewing unless someone was looking."""
        if not watched and not self.get(thread_id)["unseen"]:
            self.update(thread_id, unseen=True)

    def mark_seen(self, thread_id: str) -> None:
        if self.get(thread_id)["unseen"]:
            self.update(thread_id, unseen=False)

    def groups(self) -> list[str]:
        try:
            data = json.loads(self._groups_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [g for g in data if isinstance(g, str)] if isinstance(data, list) else []

    def add_group(self, name: str) -> str:
        name = name.strip()[:MAX_GROUP_NAME]
        if not name:
            raise ValueError("A group needs a name.")
        groups = self.groups()
        existing = next((g for g in groups if g.casefold() == name.casefold()), None)
        if existing is not None:
            return existing
        tools.document_files.write_state_json(self._groups_path, [*groups, name], root=self.root)
        return name

    def _members(self, group: str) -> list[str]:
        found = []
        for path in self.root.glob("*.meta.json"):
            thread_id = path.name.removesuffix(".meta.json")
            if self.get(thread_id)["group"] == group:
                found.append(thread_id)
        return found

    def rename_group(self, old: str, new: str) -> str:
        new = new.strip()[:MAX_GROUP_NAME]
        if not new:
            raise ValueError("A group needs a name.")
        groups = self.groups()
        if old not in groups:
            raise KeyError(old)
        clash = next((g for g in groups if g != old and g.casefold() == new.casefold()), None)
        if clash is not None:
            raise ValueError(f"There's already a group called {clash!r}.")
        tools.document_files.write_state_json(
            self._groups_path, [new if g == old else g for g in groups], root=self.root
        )
        for thread_id in self._members(old):
            self.update(thread_id, group=new)
        return new

    def delete_group(self, name: str) -> None:
        """Its conversations become ungrouped."""
        groups = self.groups()
        if name not in groups:
            raise KeyError(name)
        tools.document_files.write_state_json(
            self._groups_path, [g for g in groups if g != name], root=self.root
        )
        for thread_id in self._members(name):
            self.update(thread_id, group=None)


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
