"""The workspace's deny and ask rules on `Read`, for every file tool that opens a file (decision
0106). The rule is about a file, so the file tools hold it: each checks a path here as it opens
it, whichever tool, agent or task made the call.
What a call names outright is also looked at before it runs, to refuse it or ask the person."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from time import monotonic
from typing import Any, Protocol

from ..tools import WorkspaceScope
from .workspace_permissions import FolderVerdict, WorkspacePermissions

# Coscribe's own tools that open files. A connector's path is on its own service, and a script
# opens what it likes: neither goes through the file tools.
_CATEGORIES = ("filesystem", "documents", "interaction", "web", "browser")
# The arguments they name a file or folder in, alone, in a list or in a list of edits.
_FILES = frozenset({
    "path", "paths", "file_path", "before", "after", "source", "sources", "source_path",
    "template", "template_path", "image_path", "audio_path", "video_path", "poster_path",
    "pages_dir", "destination", "output_path", "save_as", "from", "from_csv", "file", "deck",
})  # fmt: skip
# In those categories, but built apart from the catalog the session keeps.
_LOOKS = ("ViewImage", "ViewPage")
# Removing a file shows nothing of it.
_OPENS_NOTHING = ("DeleteFile",)


class _Host(Protocol):
    workspace_root: Path
    _gated_tool_risks: dict[str, str]

    def tool_catalog(self) -> Mapping[str, Any]: ...


def _named(value: Any, key: str = "") -> Iterator[str]:
    if isinstance(value, str) and value.strip() and key in _FILES:
        yield value
    elif isinstance(value, Mapping):
        for name, item in value.items():
            yield from _named(item, str(name))
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _named(item, key)


class ReadRules:
    """One conversation's or run's view of the rules, read again at each check."""

    def __init__(
        self,
        host: _Host,
        accepted: Callable[[Path], dict[str, Any]],
        sources: Callable[[Path], Any],
    ) -> None:
        self._host = host
        self._accepted = accepted
        # What tells that the accepted settings may have changed, without reading them.
        self._sources = sources
        self._last: tuple[Any, float, WorkspacePermissions | None] | None = None
        # What the person said yes to reading, until the turn or the run ends.
        self._approved: set[Path] = set()
        # Whether the agent hands its reading calls over to be looked at. Once it does it goes on
        # doing so: a call that is waiting must be found again as it was.
        self.watching = self.any()

    def _permissions(self) -> WorkspacePermissions | None:
        root = Path(self._host.workspace_root)
        settings = self._accepted(root)
        return WorkspacePermissions(settings, root) if settings else None

    def _for_a_file(self) -> WorkspacePermissions | None:
        """The rules for one of the many files a search opens. Settings that are not accepted are
        looked at again within a second, as what else is in the folder can make them so."""
        sources, now = self._sources(Path(self._host.workspace_root)), monotonic()
        if self._last is not None:
            seen, at, permissions = self._last
            if seen == sources and (permissions is not None or now - at < 1):
                return permissions
        self._last = (sources, now, self._permissions())
        return self._last[2]

    def any(self) -> bool:
        found = self._permissions()
        return found is not None and found.limits_reading()

    def unwatched(self) -> bool:
        return not self.watching and self.any()

    def new_turn(self) -> None:
        self._approved.clear()

    def check(self, path: str, resolved: Path) -> None:
        """`WorkspaceScope`'s: raise unless the file or folder a tool opens may be read."""
        permissions = self._for_a_file()
        found = permissions.reading(path) if permissions else None
        if found is None:
            return
        verdict, rule = found
        if verdict == "deny":
            raise WorkspaceScope.HeldByRule(
                f"The workspace's settings don't let {path} be read or changed ({rule})."
            )
        if not self._said_yes(resolved):
            raise WorkspaceScope.HeldByRule(
                f"The workspace's settings ask before {path} is read ({rule}). Read it by its "
                "own path, so the user is asked first."
            )

    def _held(
        self, permissions: WorkspacePermissions, name: str, args: dict[str, Any]
    ) -> Iterator[tuple[FolderVerdict, str, str]]:
        category = getattr(self._host.tool_catalog().get(name), "category", None)
        if name in _OPENS_NOTHING or (category not in _CATEGORIES and name not in _LOOKS):
            return
        for value in _named(args):
            # A folder moves with its files.
            found = permissions.reading(value, inside=name == "MoveFile")
            if found and not (found[0] == "ask" and self._said_yes(self._file(value))):
                yield (*found, value)

    def _file(self, value: str) -> Path:
        return (Path(self._host.workspace_root) / Path(value).expanduser()).resolve()

    def _said_yes(self, file: Path) -> bool:
        return not self._approved.isdisjoint((file, *file.parents))

    def on_picture(self, saved: list[str], name: str) -> tuple[FolderVerdict, str, str] | None:
        """The rule on a picture the person attached, with the path it is about: one of the files
        it is `saved` in, or, when it is in none, its bare `name`."""
        permissions = self._permissions()
        if permissions is None:
            return None
        found = [(permissions.reading(path), path) for path in saved] or [
            (permissions.naming(name), name)
        ]
        held = [
            (*ruling, path)
            for ruling, path in found
            if ruling and not (ruling[0] == "ask" and self._said_yes(self._file(path)))
        ]
        return next((each for each in held if each[0] == "deny"), held[0] if held else None)

    def ruling(self, name: str, args: dict[str, Any]) -> tuple[FolderVerdict, str] | None:
        """The rule that decides this call: the first list holding one about the call itself or
        about reading a file it names. A tool that needs no approval meets the second only."""
        permissions = self._permissions()
        if permissions is None:
            return None
        risk = getattr(self._host.tool_catalog().get(name), "risk_category", None)
        gated = name in self._host._gated_tool_risks
        call = permissions.decide(name, args, risk) if gated else None
        if call is not None and call[0] == "deny":
            return call
        held = [(verdict, rule) for verdict, rule, _ in self._held(permissions, name, args)]
        denied = next((found for found in held if found[0] == "deny"), None)
        if denied is not None or (call is not None and call[0] == "ask"):
            return denied or call
        return held[0] if held else call

    def approve(self, name: str, args: dict[str, Any]) -> None:
        """The person said yes to a call a rule asked about: the files it names may be read."""
        permissions = self._permissions()
        if permissions is None:
            return
        for *_, value in list(self._held(permissions, name, args)):
            self._approved.add(self._file(value))
