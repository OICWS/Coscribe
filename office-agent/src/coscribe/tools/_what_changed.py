"""What a write changed in a Word, Excel or PowerPoint file, for the result of the tool or script
that wrote it. The app reads it from the files, so the model needs no script of its own to check
an edit, and sees a change it did not mean to make. The comparison itself is CompareDocuments'
for words and values and the format engines' for the rest (`_change_notes.py`)."""

from __future__ import annotations

import json
import re
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from ._change_notes import NOTES
from ._changed_slides import began_as
from ._compare_documents import TooLong, at_most, office_kind, text_changes
from ._deck_texts import DeckTexts, deck_texts
from ._files_written import snapshot_workspace, with_files_written
from ._revisions import mark_this_turn, source_this_turn, start_this_turn

NOTE = (
    "Read from the saved files: everything that differs from what each is compared with, save what "
    "`not_compared` names. A script to check that is not needed. Hold it against the request. Put "
    "back what nobody asked for, or tell the user about it."
)
DECK_NOTE = (
    " For slides these points are checked already: each changed text with the format it is shown "
    "in, a new paragraph against the ones beside it, the lines a changed text takes and whether "
    "its box holds it, and that everything else and the source file are as they were. No script "
    "to read them again. Where you want to see the changed slides, use one PreviewSlides after "
    "the last edit. It reports whether the numbered picture was visually verified."
)
# The list is for reading, not for storing: a longer one is cut and says so.
_CHARS = 5000
_LINE = 400
_ON_SLIDE = re.compile(r"slide (\d+)")
_NOTES = 25
_TEXTS = 40
# Unpacked, this is a workbook of about half a million cells, and some seconds to compare.
_UNPACKED = 80_000_000
# Below this share of kept content two files are not two versions of one.
_SAME_FILE = 0.5
_HELD = 60_000_000
_FILES = 30
_SOURCES = 4
# For the words, and as much again for the rest.
_SECONDS = 5.0
_UNREAD = "the whole file: it could not be read after it was saved"


def what_changed(kind: str, before: bytes, after: bytes) -> dict[str, Any]:
    """The differences, or under `not_compared` why there is no list."""
    if before == after:
        return {"changes": "none"}
    try:
        if max(_unpacked(before), _unpacked(after)) > _UNPACKED:
            return {"not_compared": ["the whole file: it is too large to compare after each write"]}
    except Exception:
        return {"not_compared": ["the whole file: it can't be opened, so it may be damaged"]}
    result: dict[str, Any] = {}
    not_compared: list[str] = []
    slides = DeckTexts()
    unread: list[str] = []
    try:
        with at_most(_SECONDS):
            if kind == "deck":
                slides = deck_texts(before, after)
            texts, unread = text_changes(kind, before, after, slides.read)
            texts = slides.changed + texts
    except TooLong:
        texts = []
        not_compared.append("words and values: comparing these two takes too long")
    except Exception as exc:
        texts = []
        not_compared.append(f"words and values: the file can't be read ({type(exc).__name__})")
    try:
        with at_most(_SECONDS):
            told = (slides.bodies,) if kind == "deck" else ()
            notes = NOTES[kind](before, after, *told)
        not_compared += notes.not_compared
    except TooLong:
        notes = None
        not_compared.append("format, objects and settings: comparing these two takes too long")
    except Exception as exc:
        # A parser's message can hold what the file says, so only its kind is given.
        notes = None
        not_compared.append(
            f"format, objects and settings: the file can't be read ({type(exc).__name__})"
        )
    changes = notes.changes if notes else []
    not_compared += _unread_and_changed(unread, notes.drawn_from if notes else set())
    other = slides.rest + changes
    if texts:
        result["changes"] = _short(texts)
    if notes and notes.new_sheets:
        result["new_sheets"] = notes.new_sheets
    if other:
        result["other_changes"] = [
            line if len(line) <= _LINE else line[: _LINE - 1] + "…" for line in other[:_NOTES]
        ]
    left = len(texts) - len(result.get("changes", [])) + max(len(other) - _NOTES, 0)
    if left:
        result["changes_not_listed"] = left
    if not_compared:
        result["not_compared"] = not_compared[:10]
    elif slides.count and not left and not any("not_shown" in text for text in texts):
        result["everything_else"] = (
            f"the same: every other text, object, position, picture, note and setting of all "
            f"{slides.count} slides, their layouts and theme. Compared part by part; a script that "
            "compares bytes finds only another way of writing the same XML"
        )
    return result or {"changes": "none that shows: only how the file is stored"}


def _unread_and_changed(unread: list[str], drawn_from: set[int]) -> list[str]:
    """The objects whose content can't be read, on slides where a part that an object draws from
    differs, or on any where that part belongs to no known slide (0). The others are byte for byte
    the same."""
    return [
        line for line in unread if (at := _ON_SLIDE.search(line)) and drawn_from & {0, int(at[1])}
    ]


def _short(changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    size = 0
    for change in changes[:_TEXTS]:
        size += len(json.dumps(change, ensure_ascii=False))
        if size > _CHARS:
            break
        kept.append(change)
    return kept


def _unpacked(data: bytes) -> int:
    with ZipFile(BytesIO(data)) as package:
        return sum(i.file_size for i in package.infolist() if i.filename.endswith(".xml"))


def with_what_changed(result: dict[str, Any], entries: list[dict[str, Any]]) -> dict[str, Any]:
    if entries:
        result["what_changed"] = entries
        if not mark_this_turn("what changed"):
            decks = any("everything_else" in entry for entry in entries)
            result["what_changed_note"] = NOTE + (DECK_NOTE if decks else "")
    return result


def after_a_tool(result: Any, name: str, before: bytes | None, path: Path, written: Path) -> Any:
    """`result` with what the tool changed in `path`, or in the copy `written` it made of it."""
    kind = office_kind(path)
    if before is None or kind is None or not isinstance(result, dict):
        return result
    try:
        after = written.read_bytes()
    except OSError:
        # The save itself is done: another program can hold the file by now.
        after = None
    if after == before:
        return result
    began_as(written, before)
    if written != path:
        start_this_turn(written, path, before)
    else:
        _begun_as_copy(path, before)
    entry: dict[str, Any] = {"file": written.name if written != path else name}
    entry["compared_with"] = name if written != path else "the version before"
    if after is None:
        return with_what_changed(result, [entry | {"not_compared": [_UNREAD]}])
    whole = _since_the_source(kind, written, after)
    return with_what_changed(result, [entry | (whole or what_changed(kind, before, after))])


def _since_the_source(kind: str, path: Path, after: bytes) -> dict[str, Any] | None:
    """Everything that differs from the file that `path` began as a copy of in this request, the
    earlier writes' changes with it: what the user gets against what they gave."""
    source = source_this_turn(path) if kind == "deck" else None
    if source is None or source == path:
        return None
    try:
        data = source.read_bytes()
    except OSError:
        return None
    if not start_this_turn(path, source, data):
        # The source itself was written since, so it no longer says how the copy began.
        return None
    return {
        "compared_with": f"{source.name}, all changes so far",
        **what_changed(kind, data, after),
        "source_file": f"{source.name} has not changed",
    }


def _begun_as_copy(path: Path, before: bytes) -> None:
    """Notes which file beside it `path` was a copy of until now."""
    if source_this_turn(path) is not None:
        return
    try:
        beside = [p for p in path.parent.iterdir() if p.suffix == path.suffix and p != path]
        for other in beside[:_FILES]:
            if (
                not other.is_symlink()
                and other.is_file()
                and other.stat().st_size == len(before)
                and other.read_bytes() == before
            ):
                start_this_turn(path, other, before)
                return
    except OSError:
        return


class EarlierFiles:
    """The Office files of a workspace as they were before a script ran."""

    def __init__(self, root: Path, script: str) -> None:
        self._root = root
        self._stamps = snapshot_workspace(root)
        self._script = script
        self._held: dict[str, bytes] = {}
        self._left_out: set[str] = set()
        names = [n for n in self._stamps or () if office_kind(Path(n)) is not None]
        size = 0
        for name in sorted(names, key=lambda n: (not self._named(n), -_modified(root / n))):
            if not self._is_inside(name):
                continue
            try:
                size += (root / name).stat().st_size
                if size > _HELD or len(self._held) == _FILES:
                    self._left_out.add(name)
                    continue
                self._held[name] = (root / name).read_bytes()
            except OSError:
                self._left_out.add(name)

    def _is_inside(self, name: str) -> bool:
        """Not a link: it can lead to a file that the script itself may not read."""
        path = self._root / name
        try:
            return path.resolve(strict=True) == self._root.resolve(strict=True) / name
        except (OSError, RuntimeError):
            return False

    def _named(self, name: str) -> bool:
        return Path(name).name in self._script

    def written(self, result: dict[str, Any]) -> dict[str, Any]:
        return with_files_written(result, self._stamps, self._root)

    def report(self, result: dict[str, Any]) -> dict[str, Any]:
        """`result` of a script with what differs in each Office file it wrote."""
        entries = []
        for name in result.get("files_written") or []:
            kind = office_kind(Path(name))
            if kind is None:
                continue
            if not self._is_inside(name):
                continue
            entry: dict[str, Any] = {"file": name}
            try:
                after = (self._root / name).read_bytes()
            except OSError:
                entries.append(entry | {"not_compared": [_UNREAD]})
                continue
            if name in self._left_out:
                entry["not_compared"] = ["the whole file: no copy of the version before was kept"]
                entries.append(entry)
                continue
            source = name if name in self._held else self._source(kind, after)
            if source is None or self._held[source] == after == self._held.get(name):
                continue
            path = self._root / name
            began_as(path, self._held[source])
            if source == name:
                _begun_as_copy(path, self._held[name])
            else:
                start_this_turn(path, self._root / source, self._held[source])
            entry["compared_with"] = "the version before" if source == name else source
            whole = _since_the_source(kind, path, after)
            entries.append(entry | (whole or what_changed(kind, self._held[source], after)))
        return with_what_changed(result, entries)

    def _source(self, kind: str, after: bytes) -> str | None:
        """The file a new one was made from: of those there before, the one it shares most with."""
        same = [n for n in self._held if office_kind(Path(n)) == kind]
        named = [n for n in same if self._named(n)]
        shares = {n: _share(kind, self._held[n], after) for n in (named or same)[:_SOURCES]}
        best = max(shares, key=lambda n: shares[n], default=None)
        return best if best is not None and shares[best] >= _SAME_FILE else None


def _modified(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


_SAID = re.compile(rb"<(?:\w+:)?(?:t|v|f)(?: [^>]*)?>([^<]+)<")


def _share(kind: str, before: bytes, after: bytes) -> float:
    """How much of what the earlier file says the later one still says."""
    if before == after:
        return 1.0
    try:
        old, new = _said(before), _said(after)
    except Exception:
        return 0.0
    return len(old & new) / len(old) if old else 0.0


def _said(data: bytes) -> set[bytes]:
    with ZipFile(BytesIO(data)) as package:
        if sum(i.file_size for i in package.infolist()) > 4 * _UNPACKED:
            return set()
        return {
            text
            for i in package.infolist()
            if i.filename.endswith(".xml")
            and not i.filename.startswith(("docProps/", "customXml/"))
            and "Layout" not in i.filename
            and "Master" not in i.filename
            for text in _SAID.findall(package.read(i))
        }
