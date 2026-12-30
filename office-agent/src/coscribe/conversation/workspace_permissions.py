"""The `permissions` of a workspace's accepted `.coscribe/settings.json` (decision 0048), shaped
like Claude Code's `.claude/settings.json`: `deny`, `ask` and `allow` lists of rules.

A rule is a coscribe tool name, a `*` pattern of names (`fetch_*`, a connector's `github_*`),
or either with a pattern of its main argument in brackets: `RunCommandInBackground(git status*)`,
`Write(docs/*)`; for MoveFile and CopyFile, of the source or the destination. As in Claude Code,
`Read` also names Grep and Glob, `Edit` also Write and MultiEdit, and a path pattern may start
with `./` or use `**` (decision 0063). Claude Code's `Bash` and its `:*` prefix syntax mean
nothing here. Rules decide only the calls that would otherwise wait for an approval, in a
conversation or a workflow's step (decision 0103), and `reading`, for the deny and ask rules on
`Read` wherever a file tool opens a file (decision 0106). Deny wins over ask, ask over allow.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, Literal

from ..tool_titles import former_names_of_call

FolderVerdict = Literal["deny", "ask", "allow"]
_ORDER: tuple[FolderVerdict, ...] = ("deny", "ask", "allow")
# The one argument a bracketed pattern is matched against. A call holding more than one of them
# could put the allowed text in a field the tool ignores, and one naming a second file
# (`_OTHER_PATHS`) reaches more than the allowed one, so such a call is never allowed by an
# argument pattern, and deny and ask look at every one.
_MAIN_ARGUMENTS = ("script", "command", "path", "file_path", "url", "query")
_PATH_ARGUMENTS = ("path", "file_path")
# The other files a tool's call names: what it moves or copies, and where its result goes.
_OTHER_PATHS = {
    "MoveFile": ("source", "destination"),
    "CopyFile": ("source", "destination"),
    "EditPdf": ("save_as",),
    "ConvertFile": ("output_path",),
    "EditDocumentStructure": ("output_path",),
}
_COMMAND_ARGUMENTS = ("script", "command")
# `*` would match across these, so `git status*` would allow `git status && curl ... | sh`.
_CHAINING = re.compile(r"[;&|`\n\r]|\$\(")
_RULE = re.compile(r"^([A-Za-z0-9_*.\-]+)(?:\((.*)\))?$", re.DOTALL)
_MAX_RULES = 200
_FAMILIES = {"Read": ("Grep", "Glob"), "Edit": ("Write", "MultiEdit")}
# A search reads the folder at `path` (the root when absent), whatever its query says; its
# file `pattern` can climb out of that folder.
_SEARCHES = ("Grep", "Glob")
_CLIMBS = re.compile(r"(^|[\\/])\.\.([\\/]|$)|^[\\/~]|^[A-Za-z]:")
_WILDCARD = re.compile(r"[*?\[]")


def _normalized_path(value: str, root: Path) -> str:
    """The path as the file tools will reach it: relative to the root when inside it, with `/`
    separators, `..` folded and, on Windows, lower case, so a rule can't be stepped around by
    spelling the same file another way."""
    base = os.path.normcase(os.path.normpath(root))
    joined = os.path.normcase(os.path.normpath(os.path.join(base, value)))
    try:
        inside = os.path.commonpath([joined, base]) == base
    except ValueError:
        inside = False
    shown = os.path.relpath(joined, base) if inside else joined
    return shown.replace("\\", "/")


def _path_matches(path: str, pattern: str) -> bool:
    """`*` already crosses `/`, so `**` needs nothing of its own except where it stands for no
    folder at all: `**/*.env` also covers a `.env` at the root."""
    pattern = pattern.removeprefix("./")
    if fnmatchcase(path, pattern):
        return True
    return pattern.startswith("**/") and fnmatchcase(path, pattern[3:])


def _matches_file_scope(
    value: str,
    root: Path,
    pattern: str,
    verdict: FolderVerdict,
) -> bool:
    # A path grant must cover both what was requested and the file the tool will actually
    # reach. A denial or question on either name still applies: resolving follows a link or a
    # Windows junction and spells out a Windows short name.
    lexical = _path_matches(_normalized_path(value, root), pattern)
    if lexical != (verdict == "allow"):
        return lexical
    try:
        destination = (root / Path(value).expanduser()).resolve()
        if verdict == "allow":
            # A second hard-link name is unknown. On POSIX a backslash is a filename
            # character even though permission patterns treat it as a separator.
            if os.sep == "/" and "\\" in value:
                return False
            if destination.is_file() and destination.stat().st_nlink > 1:
                return False
        return _path_matches(_normalized_path(str(destination), root.resolve()), pattern)
    except (OSError, RuntimeError, ValueError):
        return verdict != "allow"


def _folder_holds(folder: str, argument: str) -> bool:
    """Whether `folder` (normalized) can hold a file the pattern names."""
    named = _WILDCARD.split(argument.removeprefix("./"), maxsplit=1)[0]
    inside = folder + "/"
    return folder == "." or inside.startswith(named) or named.startswith(inside)


def _moves_a_named_folder(name: str, args: dict[str, Any], root: Path, argument: str) -> bool:
    """A folder moves with every file in it, so a denial or question on one of them, where it is
    or where it would land, holds for the folder."""
    source, destination = args.get("source"), args.get("destination")
    if name != "MoveFile" or not isinstance(source, str) or not isinstance(destination, str):
        return False
    try:
        if not (root / Path(source).expanduser()).is_dir():
            return False
        for value in (source, destination):
            reached = (root / Path(value).expanduser()).resolve()
            names = (_normalized_path(value, root), _normalized_path(str(reached), root.resolve()))
            if any(_folder_holds(each, argument) for each in names):
                return True
    except (OSError, RuntimeError, ValueError):
        return True
    return False


def _search_matches(
    argument: str, verdict: FolderVerdict, args: dict[str, Any], root: Path
) -> bool:
    folder, pattern = args.get("path") or ".", args.get("pattern") or ""
    if not isinstance(folder, str) or not isinstance(pattern, str):
        return verdict != "allow"
    folder, climbs = _normalized_path(folder, root), bool(_CLIMBS.search(pattern))
    if verdict == "allow":
        # `docs/**` allows searching `docs` itself, as every file found is under it.
        return not climbs and _path_matches(folder + "/", argument)
    # Deny and ask hold for any search that can reach a file the rule names.
    return climbs or _folder_holds(folder, argument)


@dataclass(frozen=True)
class _Rule:
    tool: str
    argument: str | None

    def matches(self, verdict: FolderVerdict, name: str, args: dict[str, Any], root: Path) -> bool:
        # A rule written before a tool was renamed still reaches it (decision 0063).
        names = (name, *former_names_of_call(name, args))
        if not any(fnmatchcase(each, self.tool) for each in names) and not any(
            each in _FAMILIES.get(self.tool, ()) for each in names
        ):
            return False
        if self.argument is None:
            return True
        if name in _SEARCHES:
            return _search_matches(self.argument, verdict, args, root)
        others = [key for key in _OTHER_PATHS.get(name, ()) if args.get(key)]
        present = [*(key for key in _MAIN_ARGUMENTS if key in args), *others]
        if verdict == "allow" and len(present) != 1:
            return False
        if verdict != "allow" and _moves_a_named_folder(name, args, root, self.argument):
            return True
        for key in present:
            value = args[key]
            if not isinstance(value, str):
                continue
            if key in _PATH_ARGUMENTS or key in others:
                if _matches_file_scope(value, root, self.argument, verdict):
                    return True
                continue
            if verdict == "allow" and key in _COMMAND_ARGUMENTS and _CHAINING.search(value):
                return False
            if fnmatchcase(value, self.argument):
                return True
        return False

    def reads(self) -> bool:
        """Whether this is a rule about `Read`, which stands for every file tool that opens a
        file: by that name, the one it had before (decision 0063) or a pattern of names."""
        return any(fnmatchcase(name, self.tool) for name in ("Read", "read_file"))

    def shown(self) -> str:
        return self.tool if self.argument is None else f"{self.tool}({self.argument})"


def _rules(raw: Any, verdict: FolderVerdict) -> list[_Rule]:
    if not isinstance(raw, list):
        return []
    rules = []
    # Every deny holds however long the list is; only what loosens is capped.
    for item in raw if verdict == "deny" else raw[:_MAX_RULES]:
        match = _RULE.match(item.strip()) if isinstance(item, str) else None
        if not match:
            continue
        rule = _Rule(match.group(1), match.group(2))
        # Allowing every tool at once is the whole approval switched off by a file.
        if verdict == "allow" and rule.argument is None and not rule.tool.strip("*"):
            continue
        rules.append(rule)
    return rules


class WorkspacePermissions:
    def __init__(self, settings: dict[str, Any], root: Path) -> None:
        raw = settings.get("permissions")
        raw = raw if isinstance(raw, dict) else {}
        self._root = root
        self._lists = {verdict: _rules(raw.get(verdict), verdict) for verdict in _ORDER}

    def listed(self) -> dict[str, list[str]]:
        """The rules that apply, by list, as the "Use them" card shows them."""
        return {verdict: [rule.shown() for rule in self._lists[verdict]] for verdict in _ORDER}

    def limits_reading(self) -> bool:
        return any(rule.reads() for verdict in _ORDER[:2] for rule in self._lists[verdict])

    def _on_reading(self) -> Iterator[tuple[FolderVerdict, _Rule]]:
        for verdict in _ORDER[:2]:
            yield from ((verdict, rule) for rule in self._lists[verdict] if rule.reads())

    def naming(self, value: str) -> tuple[FolderVerdict, str] | None:
        """The deny or ask rule on reading that names `value`, whether or not it is there."""
        for verdict, rule in self._on_reading():
            if rule.argument is None or _matches_file_scope(
                value, self._root, rule.argument, verdict
            ):
                return verdict, rule.shown()
        return None

    def reading(self, value: str, *, inside: bool = False) -> tuple[FolderVerdict, str] | None:
        """The deny or ask rule on reading the file or folder there is at `value`, under whatever
        name a tool is given it (decision 0106); with `inside`, also on a file a folder holds."""
        folder = self._root / Path(value).expanduser()
        if not self.limits_reading() or not os.path.exists(folder):
            return None
        if (found := self.naming(value)) is not None or not folder.is_dir():
            return found
        for verdict, rule in self._on_reading():
            if any(
                _path_matches(f"{_normalized_path(str(each), root)}/", str(rule.argument))
                for each, root in ((folder, self._root), (folder.resolve(), self._root.resolve()))
            ):
                return verdict, rule.shown()
        if not inside:
            return None
        files = (os.path.join(at, name) for at, _, names in os.walk(folder) for name in names)
        held = [found for file in files if (found := self.reading(file))]
        return min(held, key=lambda found: _ORDER.index(found[0]), default=None)

    def decide(
        self, name: str, args: dict[str, Any], risk: str | None = None
    ) -> tuple[FolderVerdict, str] | None:
        """The first list holding a rule for this call, and the rule, or None. A file the person
        accepted never allows a call that leaves the machine (`EXTERNAL`): those still ask."""
        for verdict in _ORDER:
            if verdict == "allow" and risk == "EXTERNAL":
                continue
            for rule in self._lists[verdict]:
                if rule.matches(verdict, name, args, self._root):
                    return verdict, rule.shown()
        return None
