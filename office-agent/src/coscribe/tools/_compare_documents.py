"""CompareDocuments: what changed between two versions of a Word, Excel or PowerPoint file, by
place. Each format is read as a list of (place, text); the lists are matched with a sequence diff,
so one inserted paragraph or slide is one change rather than every later one shifted."""

from __future__ import annotations

import difflib
import re
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any

from ..runtime import tool_metadata
from ._table_row import table_row
from ._workspace import WorkspaceScope

_WORD = {".docx", ".docm"}
_BOOK = {".xlsx", ".xlsm"}
_DECK = {".pptx", ".pptm"}
_KINDS = {"word": _WORD, "book": _BOOK, "deck": _DECK}
_LISTED = 60
_SHOWN = 200
_LEAD = 60
# Below this likeness a replaced item is one removed and another added, not one edited.
_SAME_ITEM = 0.4
# A replaced run bigger than this many item pairs is aligned greedily: the full alignment compares
# every pair.
_ALIGNED = 4000
# Past that, how far ahead an alike item is looked for.
_AHEAD = 100
# Pairs of equal items, and of letters and words in two texts, that are still compared exactly.
_REPEATS = 2_000_000
_BY_LETTERS = 20_000
_BY_WORDS = 250_000
# A word, or one character of a script that writes no spaces.
A_WORD = re.compile(r"[^\W\u2e80-\uffff]+|\S")

FURTHER_ON = "the two differ further on too"
# The body of a Word document, then what stands around it.
_STORIES = ("", "header", "footer", "footnote", "endnote")

Told = dict[int, tuple[Counter[str], Counter[str]]]
Item = tuple[dict[str, Any], str]


def compare_files(before: Path, after: Path) -> dict[str, Any]:
    if office_kind(before) is None or office_kind(before) != office_kind(after):
        raise ValueError(
            "CompareDocuments compares two Word, two Excel or two PowerPoint files, not "
            f"{before.name} and {after.name}."
        )
    changes, not_compared = text_changes(
        office_kind(before), before.read_bytes(), after.read_bytes()
    )
    counts = {
        kind: sum(c["change"] == kind for c in changes) for kind in ("added", "removed", "changed")
    }
    result: dict[str, Any] = {**counts, "changes": changes[:_LISTED]}
    if len(changes) > _LISTED:
        result["changes_not_listed"] = len(changes) - _LISTED
    if not_compared:
        result["not_compared"] = not_compared
    return result


def office_kind(path: Path) -> str | None:
    suffix = path.suffix.lower()
    return next((kind for kind, held in _KINDS.items() if suffix in held), None)


def text_changes(
    kind: str | None, before: bytes, after: bytes, told: Told | None = None
) -> tuple[list[dict[str, Any]], list[str]]:
    """Every text and value that differs between two files of one kind, and what in them can't
    be read as text. `told` is, by slide id, the lines of the earlier and the later deck that
    another list has."""
    not_compared: list[str] = []
    if kind == "word":
        (old, left), (new, right) = _word_items(before), _word_items(after)
        # Each kind on its own, so that a new footnote is not matched with a paragraph.
        changes = [c for kind in _STORIES for c in _diff(old.get(kind, []), new.get(kind, []))]
        not_compared = sorted({*left, *right})
    elif kind == "deck":
        left_out = [{n: lines[i] for n, lines in (told or {}).items()} for i in (0, 1)]
        slides = _deck_items(before, "before", not_compared, left_out[0])
        changes = _diff(slides, _deck_items(after, "after", not_compared, left_out[1]), lines=True)
    else:
        changes, not_compared = _book_changes(before, after)
    return changes, not_compared


def _word_items(data: bytes) -> tuple[dict[str, list[Item]], list[str]]:
    """The text of each kind of story, a table by its rows, and what of it can't be read."""
    from coscribe_docx import blocks, open_document

    items: dict[str, list[Item]] = {}
    document = open_document(data)
    for name, story in document.stories:
        lines = _word_lines(blocks(story))
        found = items.setdefault(name.partition(" ")[0], [])
        found += (_held_in({}, name, place, text) for place, text in lines) if name else lines
    return items, document.unread()


def _word_lines(story: Iterable[Any]) -> Iterator[Item]:
    from coscribe_docx import Paragraph, Table

    paragraphs = tables = 0
    for block in story:
        if isinstance(block, Paragraph):
            text = block.text.strip()
            paragraphs += bool(text)
            here: dict[str, Any] = {"paragraph": max(paragraphs, 1)}
            if text:
                yield here, text
            yield from _word_inside(here, [block])
        elif isinstance(block, Table):
            tables += 1
            for number, row in enumerate(block.rows, 1):
                here = {"table": tables, "row": number}
                yield here, table_row(cell.text.strip() for cell in row)[2:-2]
                yield from _word_inside(here, [b for cell in row for b in cell.blocks])


def _word_inside(here: dict[str, Any], held: list[Any]) -> Iterator[Item]:
    """The text boxes of these paragraphs and the tables among them."""
    boxes = [box for block in held for box in getattr(block, "boxes", ())]
    inner = [block for block in held if hasattr(block, "rows")]
    for way, story in [*((f"text box {n}", box) for n, box in enumerate(boxes, 1)), ("", inner)]:
        for place, text in _word_lines(story):
            yield _held_in(here, way, place, text)


def _held_in(here: dict[str, Any], way: str, place: dict[str, Any], text: str) -> Item:
    steps = [way, *(f"{key} {value}" for key, value in place.items() if key != "inside")]
    steps.append(place.get("inside", ""))
    return {**here, "inside": ", ".join(filter(None, steps))}, text


def _taken(left: Counter[str], line: str) -> bool:
    left[line] -= 1
    return left[line] >= 0


def _deck_items(
    data: bytes, version: str, unread: list[str], told: dict[int, Counter[str]]
) -> list[Item]:
    """Each slide's text, its charts' and notes' included; what can't be read goes to `unread`."""
    from coscribe_pptx.slide_text import read_slide
    from pptx import Presentation

    items: list[Item] = []
    for number, slide in enumerate(Presentation(BytesIO(data)).slides, 1):
        lines: list[str] = []
        here = told.get(slide.slide_id)
        for passage in read_slide(slide):
            if passage.kind == "unread":
                unread.append(f"{version}, slide {number}: {passage.text}")
            elif passage.kind == "picture" or (here is not None and passage.kind == "row"):
                continue
            else:
                lines += [line.strip() for line in passage.text.split("\n") if line.strip()]
        if here is not None:
            # As often as it was told: a chart can say the same words as a text box.
            left = here.copy()
            lines = [line for line in lines if not _taken(left, line)]
        items.append(({"slide": number}, "\n".join(lines)))
    return items


def _diff(old: list[Item], new: list[Item], lines: bool = False) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    for i1, i2, j1, j2 in changed_runs([t for _, t in old], [t for _, t in new]):
        changes += _matched(old[i1:i2], new[j1:j2], lines)
    return changes


class TooLong(Exception):
    """The comparison was given a time and used it up."""


_until: ContextVar[float | None] = ContextVar("comparison_until", default=None)


@contextmanager
def at_most(seconds: float) -> Iterator[None]:
    """Stops with `TooLong` a comparison that takes longer: a few odd files (thousands of
    reordered paragraphs, many long ones rewritten) would hold up the save they follow."""
    token = _until.set(time.monotonic() + seconds)
    try:
        yield
    finally:
        _until.reset(token)


class _Alignment(difflib.SequenceMatcher[Any]):
    # Every alignment comes through one of these, again and again when it is a long one.
    def set_seq2(self, b: Any) -> None:
        _check_time()
        super().set_seq2(b)

    def find_longest_match(self, *args: Any, **kwargs: Any) -> Any:
        _check_time()
        return super().find_longest_match(*args, **kwargs)


def _check_time() -> None:
    until = _until.get()
    if until is not None and time.monotonic() > until:
        raise TooLong


def _too_common(a: list[str], b: list[str]) -> set[str]:
    """The items to match only beside a rarer one, so that one search for a match, which looks at
    every pair of equal items and can't be stopped halfway, stays below `_REPEATS` pairs."""
    here, there = Counter(a), Counter(b)
    pairs = sorted((n * there[item], item) for item, n in here.items() if item in there)
    total = 0
    for number, (count, _) in enumerate(pairs):
        total += count
        if total > _REPEATS:
            return {item for _, item in pairs[number:]}
    return set()


def changed_runs(old: list[str], new: list[str]) -> list[tuple[int, int, int, int]]:
    """Where the two differ, as (from, to) in each. A list that repeats an item thousands of times
    is not searched for the shortest answer, which would take minutes."""
    start = 0
    while start < min(len(old), len(new)) and old[start] == new[start]:
        start += 1
    end = 0
    while end < min(len(old), len(new)) - start and old[-1 - end] == new[-1 - end]:
        end += 1
    a, b = old[start : len(old) - end], new[start : len(new) - end]
    crowd = _too_common(a, b)
    matcher = _Alignment(crowd.__contains__ if crowd else None, a, b, autojunk=False)
    return [
        (start + i1, start + i2, start + j1, start + j2)
        for op, i1, i2, j1, j2 in matcher.get_opcodes()
        if op != "equal"
    ]


def _matched(gone: list[Item], came: list[Item], lines: bool) -> list[dict[str, Any]]:
    """A replaced run, its earlier and later items paired in order so that the pairs read most
    alike in all: a later item left unpaired was added, an earlier one removed. Taking the first
    item that is alike enough instead would let an inserted item like its neighbours shift every
    pair after it."""
    pairs = best_pairs([t for _, t in gone], [t for _, t in came])
    changes: list[dict[str, Any]] = []
    i = j = 0
    for pi, pj in [*pairs, (len(gone), len(came))]:
        changes += [_change("removed", where, was, None, lines) for where, was in gone[i:pi]]
        changes += [_change("added", where, None, now, lines) for where, now in came[j:pj]]
        if pi < len(gone):
            changes.append(_change("changed", came[pj][0], gone[pi][1], came[pj][1], lines))
        i, j = pi + 1, pj + 1
    return changes


def best_pairs(old: list[str], new: list[str]) -> list[tuple[int, int]]:
    """The ordered pairs of alike items with the highest total likeness (a sequence alignment);
    past `_ALIGNED` cells, the first alike item in order, which is cheap and good enough there."""
    if len(old) * len(new) > _ALIGNED:
        return _first_pairs(old, new)
    score = [[_likeness(a, b) for b in new] for a in old]
    best = [[0.0] * (len(new) + 1) for _ in range(len(old) + 1)]
    for i in range(len(old) - 1, -1, -1):
        for j in range(len(new) - 1, -1, -1):
            paired = score[i][j] + best[i + 1][j + 1] if score[i][j] else 0.0
            best[i][j] = max(best[i + 1][j], best[i][j + 1], paired)
    pairs, i, j = [], 0, 0
    while i < len(old) and j < len(new):
        if score[i][j] and best[i][j] == score[i][j] + best[i + 1][j + 1]:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return pairs


def _first_pairs(old: list[str], new: list[str]) -> list[tuple[int, int]]:
    pairs, k = [], 0
    for i, was in enumerate(old):
        ahead = range(k, min(k + _AHEAD, len(new)))
        match = next((m for m in ahead if _likeness(was, new[m])), None)
        if match is not None:
            pairs.append((i, match))
            k = match + 1
    return pairs


@lru_cache(maxsize=8192)
def _likeness(was: str, now: str) -> float:
    """How alike two items read, 0 below `_SAME_ITEM`: by letters, long ones by words, and very
    long ones by which words they have."""
    matcher = _Alignment(None, was, now, autojunk=False)
    if matcher.real_quick_ratio() < _SAME_ITEM or matcher.quick_ratio() < _SAME_ITEM:
        return 0.0
    if len(was) * len(now) > _BY_LETTERS:
        words = A_WORD.findall(was), A_WORD.findall(now)
        by_words = _Alignment(None, *words, autojunk=False)
        exact = len(words[0]) * len(words[1]) <= _BY_WORDS
        ratio = by_words.ratio() if exact else by_words.quick_ratio()
    else:
        ratio = matcher.ratio()
    return ratio if ratio >= _SAME_ITEM else 0.0


def _change(
    kind: str, where: dict[str, Any], was: str | None, now: str | None, lines: bool
) -> dict[str, Any]:
    if lines and was is not None and now is not None:
        # A slide's text is many lines: show the lines that differ, not the whole slide twice.
        old, new = was.split("\n"), now.split("\n")
        runs = changed_runs(old, new)
        was = "\n".join(line for i1, i2, _, _ in runs for line in old[i1:i2])
        now = "\n".join(line for _, _, j1, j2 in runs for line in new[j1:j2])
    change: dict[str, Any] = {"change": kind, "where": where}
    if was and was == now:
        change["moved"] = True
    elif was and now:
        was, now = from_the_difference(was, now)
        if differ_further_on(was, now, _SHOWN - 1):
            change["not_shown"] = FURTHER_ON
    if was:
        change["before"] = _cut(was)
    if now:
        change["after"] = _cut(now)
    return change


def from_the_difference(was: str, now: str, most: int = _SHOWN) -> tuple[str, str]:
    """A long text from shortly before the first difference, which would else be cut off."""
    same = next((n for n, (a, b) in enumerate(zip(was, now, strict=False)) if a != b), None)
    start = (min(len(was), len(now)) if same is None else same) - _LEAD
    if start <= 0 or max(len(was), len(now)) <= most:
        return was, now
    return "…" + was[start:], "…" + now[start:]


def differ_further_on(was: str, now: str, shown: int) -> bool:
    """Whether the first `shown` letters of the two leave out a part that differs."""
    rest = min(len(was), len(now))
    same = next((n for n in range(rest) if was[-1 - n] != now[-1 - n]), rest)
    return max(len(was), len(now)) - same > shown


def _cut(text: str) -> str:
    return text if len(text) <= _SHOWN else text[: _SHOWN - 1] + "…"


def _book_changes(before: bytes, after: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    from coscribe_xlsx import open_workbook

    old, new = open_workbook(BytesIO(before)), open_workbook(BytesIO(after))
    was_sheets, now_sheets = ({s.title: s for s in book._sheets} for book in (old, new))
    changes: list[dict[str, Any]] = []
    not_compared = []
    for name, sheet in now_sheets.items():
        earlier = was_sheets.get(name)
        if earlier is None or type(earlier) is not type(sheet):
            changes.append({"change": "added", "where": {"sheet": name}})
        elif hasattr(sheet, "_cells"):
            changes += _sheet_changes(earlier, sheet)
        else:
            not_compared.append(f"chart sheet {name}")
    changes += [
        {"change": "removed", "where": {"sheet": name}}
        for name, sheet in was_sheets.items()
        if type(now_sheets.get(name)) is not type(sheet)
    ]
    return changes, not_compared


def _sheet_changes(earlier: Any, sheet: Any) -> list[dict[str, Any]]:
    was, now = _cells(earlier), _cells(sheet)
    changes: list[dict[str, Any]] = []
    for cell in sorted(was.keys() | now.keys(), key=lambda c: (c[0], c[1])):
        a, b = was.get(cell), now.get(cell)
        if a == b:
            continue
        kind = "added" if a is None else "removed" if b is None else "changed"
        change: dict[str, Any] = {
            "change": kind,
            "where": {"sheet": sheet.title, "cell": cell[2]},
        }
        shown = _shown_values(a, b)
        if a is not None:
            change["before"] = _cut(shown[0])
        if b is not None:
            change["after"] = _cut(shown[1])
        changes.append(change)
    return changes


# A cell's kind (number, text, formula, boolean...) and value: the number 100 and the text "100"
# are different cells to a formula, though they read the same.
Cell = tuple[str, Any]


def _cells(sheet: Any) -> dict[tuple[int, int, str], Cell]:
    # The cells the file holds, not iter_rows(): that fills in every empty cell of the bounding
    # rectangle, millions for a sheet with one far-off value.
    from coscribe_xlsx import value_text

    def said(cell: Any) -> Any:
        value = cell.value
        return value if isinstance(value, int | float) else value_text(value, cell.data_type == "f")

    return {
        (cell.row, cell.column, cell.coordinate): (cell.data_type, said(cell))
        for cell in list(sheet._cells.values())
        if cell.value is not None
    }


def _shown_values(a: Cell | None, b: Cell | None) -> tuple[str, str]:
    """The two values as text; text is quoted where it would read the same as the other value."""
    was, now = (str(cell[1]) if cell else "" for cell in (a, b))
    if was == now:
        kinds = (cell[0] if cell else "" for cell in (a, b))
        was, now = (
            f'"{v}"' if kind == "s" else v for kind, v in zip(kinds, (was, now), strict=True)
        )
    return was, now


def build_compare_documents_tools(
    root: str | Path, *, extra_readable: Sequence[str | Path] = ()
) -> list[Callable[..., Any]]:
    scope = WorkspaceScope(root, extra_readable=extra_readable)

    def compare_documents(before: str, after: str) -> dict[str, Any]:
        """Compare two versions of a Word, Excel or PowerPoint file and get what changed, by
        place: to tell what someone changed in a file, or to check a revision changed only what
        was asked. Read-only. Compares text and values only, not formatting, pictures or layout.

        Word: the body's paragraphs (counted without empty ones) and table rows, then its
        headers, footers and notes, but not its comments. Excel: each
        sheet both have, cell by cell, a formula as written; a sheet added or removed is one
        change. PowerPoint: each slide's text, the lines that differ. One inserted paragraph,
        row or slide is one change, not every later one shifted.

        An inner table or a text box counts at the paragraph or row it stands in, with `inside`.
        Text in a header, footer or note has only `inside`, such as "footnote 2, paragraph 1".

        Returns `added`, `removed` and `changed` (counts) and `changes`, each with `change`,
        `where` (`paragraph`, `table` and `row`, `sheet` and `cell`, or `slide`: the place in
        `after`, or in `before` for a removed item) and the `before` and `after` text where
        there is one, with `moved` for lines of a slide that only stand elsewhere on it; past
        60 the rest are counted in `changes_not_listed`.
        `not_compared` names what both files show but this can't read.

        Args:
            before: the earlier version, relative to the workspace root
            after: the later version, relative to the workspace root
        """
        old, new = scope.resolve(before), scope.resolve(after)
        for given, path in ((before, old), (after, new)):
            if not path.is_file():
                raise ValueError(f"No such file: {given}")
        return {"before": before, "after": after, **compare_files(old, new)}

    return [
        tool_metadata(
            compare_documents, name="CompareDocuments", risk_category="READ", category="documents"
        )
    ]
