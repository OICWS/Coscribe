"""CompareDocuments: what changed between two versions of a Word, Excel or PowerPoint file, by
place. Each format is read as a list of (place, text); the lists are matched with a sequence diff,
so one inserted paragraph or slide is one change rather than every later one shifted."""

from __future__ import annotations

import difflib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from ..runtime import tool_metadata
from ._workspace import WorkspaceScope

_WORD = {".docx", ".docm"}
_BOOK = {".xlsx", ".xlsm"}
_DECK = {".pptx", ".pptm"}
_LISTED = 60
_SHOWN = 200
# Below this likeness a replaced item is one removed and another added, not one edited.
_SAME_ITEM = 0.4
# A replaced run bigger than this many item pairs is aligned greedily: the full alignment compares
# every pair.
_ALIGNED = 4000

Item = tuple[dict[str, Any], str]


def compare_files(before: Path, after: Path) -> dict[str, Any]:
    kinds = {before.suffix.lower(), after.suffix.lower()}
    unread: list[str] = []
    if kinds <= _WORD:
        changes = _diff(_word_items(before), _word_items(after))
    elif kinds <= _DECK:
        old = _deck_items(before, "before", unread)
        changes = _diff(old, _deck_items(after, "after", unread), lines=True)
    elif kinds <= _BOOK:
        changes = _book_changes(before, after)
    else:
        raise ValueError(
            "CompareDocuments compares two Word, two Excel or two PowerPoint files, not "
            f"{before.name} and {after.name}."
        )
    counts = {
        kind: sum(c["change"] == kind for c in changes) for kind in ("added", "removed", "changed")
    }
    result: dict[str, Any] = {**counts, "changes": changes[:_LISTED]}
    if unread:
        result["not_compared"] = unread
    if len(changes) > _LISTED:
        result["changes_not_listed"] = len(changes) - _LISTED
    return result


def _word_items(path: Path) -> list[Item]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = Document(str(path))
    items: list[Item] = []
    paragraphs = tables = 0
    for element in document.element.body.iterchildren():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = Paragraph(element, document).text.strip()
            if text:
                paragraphs += 1
                items.append(({"paragraph": paragraphs}, text))
        elif tag == "tbl":
            tables += 1
            for row_number, row in enumerate(Table(element, document).rows, 1):
                # A merged cell repeats in every column it spans.
                cells = {cell._tc: cell for cell in row.cells}.values()
                text = " | ".join(cell.text.strip() for cell in cells)
                items.append(({"table": tables, "row": row_number}, text))
    return items


def _deck_items(path: Path, version: str, unread: list[str]) -> list[Item]:
    """Each slide's text, its charts' and notes' included; what can't be read goes to `unread`."""
    from coscribe_pptx.slide_text import read_slide
    from pptx import Presentation

    items: list[Item] = []
    for number, slide in enumerate(Presentation(str(path)).slides, 1):
        lines: list[str] = []
        for passage in read_slide(slide):
            if passage.kind == "unread":
                unread.append(f"{version}, slide {number}: {passage.text}")
            elif passage.kind != "picture":
                lines += [line.strip() for line in passage.text.split("\n") if line.strip()]
        items.append(({"slide": number}, "\n".join(lines)))
    return items


def _diff(old: list[Item], new: list[Item], lines: bool = False) -> list[dict[str, Any]]:
    matcher = difflib.SequenceMatcher(
        None, [t for _, t in old], [t for _, t in new], autojunk=False
    )
    changes: list[dict[str, Any]] = []
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            continue
        changes += _matched(old[i1:i2], new[j1:j2], lines)
    return changes


def _matched(gone: list[Item], came: list[Item], lines: bool) -> list[dict[str, Any]]:
    """A replaced run, its earlier and later items paired in order so that the pairs read most
    alike in all: a later item left unpaired was added, an earlier one removed. Taking the first
    item that is alike enough instead would let an inserted item like its neighbours shift every
    pair after it."""
    pairs = _best_pairs([t for _, t in gone], [t for _, t in came])
    changes: list[dict[str, Any]] = []
    i = j = 0
    for pi, pj in [*pairs, (len(gone), len(came))]:
        changes += [_change("removed", where, was, None, lines) for where, was in gone[i:pi]]
        changes += [_change("added", where, None, now, lines) for where, now in came[j:pj]]
        if pi < len(gone):
            changes.append(_change("changed", came[pj][0], gone[pi][1], came[pj][1], lines))
        i, j = pi + 1, pj + 1
    return changes


def _best_pairs(old: list[str], new: list[str]) -> list[tuple[int, int]]:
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
        match = next((m for m in range(k, len(new)) if _likeness(was, new[m])), None)
        if match is not None:
            pairs.append((i, match))
            k = match + 1
    return pairs


def _likeness(was: str, now: str) -> float:
    """How alike two items read, 0 below `_SAME_ITEM`."""
    matcher = difflib.SequenceMatcher(None, was, now, autojunk=False)
    if matcher.real_quick_ratio() < _SAME_ITEM or matcher.quick_ratio() < _SAME_ITEM:
        return 0.0
    ratio = matcher.ratio()
    return ratio if ratio >= _SAME_ITEM else 0.0


def _change(
    kind: str, where: dict[str, Any], was: str | None, now: str | None, lines: bool
) -> dict[str, Any]:
    if lines and was is not None and now is not None:
        # A slide's text is many lines: show the lines that differ, not the whole slide twice.
        old, new = was.split("\n"), now.split("\n")
        ops = difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
        was = "\n".join(line for op, i1, i2, _, _ in ops if op != "equal" for line in old[i1:i2])
        now = "\n".join(line for op, _, _, j1, j2 in ops if op != "equal" for line in new[j1:j2])
    change: dict[str, Any] = {"change": kind, "where": where}
    if was:
        change["before"] = _cut(was)
    if now:
        change["after"] = _cut(now)
    return change


def _cut(text: str) -> str:
    return text if len(text) <= _SHOWN else text[: _SHOWN - 1] + "…"


def _book_changes(before: Path, after: Path) -> list[dict[str, Any]]:
    from openpyxl import load_workbook

    old, new = load_workbook(before, data_only=False), load_workbook(after, data_only=False)
    changes: list[dict[str, Any]] = []
    for name in new.sheetnames:
        if name not in old.sheetnames:
            changes.append({"change": "added", "where": {"sheet": name}})
            continue
        was, now = _cells(old[name]), _cells(new[name])
        for cell in sorted(was.keys() | now.keys(), key=lambda c: (c[0], c[1])):
            a, b = was.get(cell), now.get(cell)
            if a == b:
                continue
            kind = "added" if a is None else "removed" if b is None else "changed"
            change: dict[str, Any] = {"change": kind, "where": {"sheet": name, "cell": cell[2]}}
            shown = _shown_values(a, b)
            if a is not None:
                change["before"] = _cut(shown[0])
            if b is not None:
                change["after"] = _cut(shown[1])
            changes.append(change)
    changes += [
        {"change": "removed", "where": {"sheet": name}}
        for name in old.sheetnames
        if name not in new.sheetnames
    ]
    return changes


# A cell's kind (number, text, formula, boolean...) and value: the number 100 and the text "100"
# are different cells to a formula, though they read the same.
Cell = tuple[str, Any]


def _cells(sheet: Any) -> dict[tuple[int, int, str], Cell]:
    # The cells the file holds, not iter_rows(): that fills in every empty cell of the bounding
    # rectangle, millions for a sheet with one far-off value.
    return {
        (cell.row, cell.column, cell.coordinate): (cell.data_type, cell.value)
        for cell in list(sheet._cells.values())
        if cell.value is not None and str(cell.value) != ""
    }


def _shown_values(a: Cell | None, b: Cell | None) -> tuple[str, str]:
    """The two values as text; text is quoted where it would read the same as the other value."""
    was, now = str(a[1]) if a else "", str(b[1]) if b else ""
    if a and b and was == now:
        was, now = (f'"{v}"' if kind == "s" else v for kind, v in ((a[0], was), (b[0], now)))
    return was, now


def build_compare_documents_tools(
    root: str | Path, *, extra_readable: Sequence[str | Path] = ()
) -> list[Callable[..., Any]]:
    scope = WorkspaceScope(root, extra_readable=extra_readable)

    def compare_documents(before: str, after: str) -> dict[str, Any]:
        """Compare two versions of a Word, Excel or PowerPoint file and get what changed, by
        place: to tell what someone changed in a file, or to check a revision changed only what
        was asked. Read-only. Compares text and values only, not formatting, pictures or layout.

        Word: the body's paragraphs (counted without empty ones) and table rows. Excel: each
        sheet both have, cell by cell, a formula as written; a sheet added or removed is one
        change. PowerPoint: each slide's text, the lines that differ. One inserted paragraph,
        row or slide is one change, not every later one shifted.

        Returns `added`, `removed` and `changed` (counts) and `changes`, each with `change`,
        `where` (`paragraph`, `table` and `row`, `sheet` and `cell`, or `slide`: the place in
        `after`, or in `before` for a removed item) and the `before` and `after` text where
        there is one; past 60 the rest are counted in `changes_not_listed`.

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
