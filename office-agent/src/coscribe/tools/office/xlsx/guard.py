"""What an edit through openpyxl would lose from a user's workbook.

openpyxl drops what it cannot read (sparklines, Excel 2010 conditional-format extensions,
slicers, form controls, VBA unless kept) and warns while loading; the parts of the file before
and after the save show the rest. A write that would lose something goes to a copy instead
(decision 0011), so the user's own file is never saved short of what it had."""

from __future__ import annotations

import hashlib
import re
import sys
import warnings
import zipfile
from collections import Counter
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from io import BytesIO
from pathlib import Path
from threading import Lock, get_ident
from typing import Any
from uuid import uuid4

from coscribe_xlsx import snapshot

from ....runtime import current_agent
from ..._document_commit import CommitFiles, SingleFileCommit
from .affected import Cell, References
from .calc import NO_PREDICTIONS
from .original import Original
from .scope import Scope

# A file's parts by what they hold; a kind that has fewer parts after the save was lost.
_PART_KINDS = {
    "xl/charts/chart": "charts",
    "xl/drawings/drawing": "drawings",
    "xl/media/": "pictures",
    "xl/pivotTables/": "pivot tables",
    "xl/pivotCache/": "pivot caches",
    "xl/tables/": "tables",
    "xl/comments": "comments",
    "xl/slicers/": "slicers",
    "xl/slicerCaches/": "slicers",
    "xl/timelines/": "timelines",
    "xl/ctrlProps/": "form controls",
    "xl/vbaProject.bin": "macros",
    "xl/externalLinks/": "links to other files",
    "xl/threadedComments/": "threaded comments",
}
_EXTENSION = re.compile(rb"<(?:\w+:)?ext\s[^>]*uri=")
SPARKLINES = "Sparkline Group extension"


def carry_sparklines(source: Path, entries: dict[str, bytes]) -> bool:
    """Keep standalone sparkline groups in the cell writer's copy, with no row or sheet moves.

    Only carry complete, self-contained extension lists. A relationship would refer to the
    original package. Leave mixed or unsupported lists to the existing loss report.
    """
    from coscribe_xlsx.parts import sheet_parts
    from lxml import etree

    main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    group = "{http://schemas.microsoft.com/office/spreadsheetml/2009/9/main}sparklineGroups"
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    targets = sheet_parts(entries)
    changed = {}
    with zipfile.ZipFile(source) as archive:
        index = ("xl/workbook.xml", "xl/_rels/workbook.xml.rels")
        for name, part in sheet_parts({key: archive.read(key) for key in index}).items():
            if name not in targets:
                continue
            extensions = etree.fromstring(archive.read(part)).find(main + "extLst")
            if extensions is None or not len(extensions):
                continue
            if any(
                ext.tag != main + "ext" or len(ext) != 1 or ext[0].tag != group
                for ext in extensions
            ) or any(key.startswith(rel) for node in extensions.iter() for key in node.attrib):
                return False
            target = targets[name]
            sheet = etree.fromstring(entries[target])
            if sheet.find(main + "extLst") is not None:
                return False
            sheet.append(extensions)
            changed[target] = etree.tostring(sheet, encoding="UTF-8")
    entries.update(changed)
    return bool(changed)


def inventory(path: Path) -> Counter[str]:
    """How many of each kind of part the file has, and how many extensions its sheets carry."""
    counts: Counter[str] = Counter()
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            for prefix, kind in _PART_KINDS.items():
                if name.startswith(prefix):
                    counts[kind] += 1
            if name.startswith("xl/worksheets/sheet"):
                counts["sheet extensions"] += len(_EXTENSION.findall(archive.read(name)))
    return counts


# On Python without context-aware warnings, overlapping catch_warnings(record=True)
# contexts replace each other's sink. Share one temporary hook, never a workbook or
# a warning list. The lock protects only hook lifetime, not ZIP parsing or tool calls.
_watch_lock = Lock()
_watchers: dict[int, set[str]] = {}
_hooks = ExitStack()


def _record_drop(dropped: set[str], message: str) -> None:
    if "will be removed" in message:
        dropped.add(message.split(" is not supported")[0])


def _route_warnings() -> None:
    previous = warnings.showwarning

    def showwarning(message: Warning | str, *args: Any, **kwargs: Any) -> None:
        dropped = _watchers.get(get_ident())
        if dropped is None:
            previous(message, *args, **kwargs)
        else:
            _record_drop(dropped, str(message))

    _hooks.enter_context(warnings.catch_warnings())
    warnings.filterwarnings("always", module=r"openpyxl(?:\.|$)")
    warnings.showwarning = showwarning


@contextmanager
def watch_drops() -> Iterator[set[str]]:
    """Collect openpyxl's loss warnings for just this synchronous parser invocation."""
    dropped: set[str] = set()
    if getattr(sys.flags, "context_aware_warnings", False):
        with warnings.catch_warnings(record=True, action="always") as caught:
            yield dropped
        for warning in caught:
            _record_drop(dropped, str(warning.message))
        return

    thread = get_ident()
    with _watch_lock:
        if not _watchers:
            _route_warnings()
        outer = _watchers.get(thread)
        _watchers[thread] = dropped
    try:
        yield dropped
    finally:
        with _watch_lock:
            if outer is not None:
                _watchers[thread] = outer
            else:
                del _watchers[thread]
            if not _watchers:
                _hooks.close()


def load_watching(path: Path) -> tuple[Any, list[str]]:
    """The workbook, and the features openpyxl says it will drop when it saves."""
    from coscribe_xlsx import open_workbook

    from .chart_labels import install_chart_readers

    install_chart_readers()
    with watch_drops() as dropped:
        workbook = open_workbook(str(path), keep_vba=path.suffix.lower() == ".xlsm")
    _keep_properties(path, workbook)
    return workbook, sorted(dropped)


def _keep_properties(path: Path, workbook: Any) -> None:
    """The document's own title, author and dates. openpyxl looks for them in one fixed place,
    and signs the file as its author when they are elsewhere or missing."""
    from coscribe_xlsx.parts import resolve_part
    from lxml import etree
    from openpyxl.packaging.core import DocumentProperties

    creator = None
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        links = archive.read("_rels/.rels") if "_rels/.rels" in names else b"<none/>"
        for link in etree.fromstring(links):
            part = resolve_part("", link.get("Target", "")).lstrip("/")
            if link.get("Type", "").endswith("/core-properties") and part in names:
                root = etree.fromstring(archive.read(part))
                workbook.properties = DocumentProperties.from_tree(root)
                creator = root.findtext("{http://purl.org/dc/elements/1.1/}creator")
    workbook.properties.creator = creator


def losses(
    before: Counter[str],
    after: Counter[str],
    dropped: list[str],
    deleted_sheets: bool,
    removed: Counter[str] | None = None,
) -> list[str]:
    """What the saved file lacks. Deleting a sheet removes its parts on purpose, so only
    openpyxl's own warnings count then; `removed` is what the edit itself took out."""
    lost = [f"{name} (openpyxl cannot keep it)" for name in dropped]
    if not deleted_sheets:
        removed = removed or Counter()
        lost += [
            f"{kind}: {before[kind]} -> {after[kind]}"
            for kind in sorted(before)
            if after[kind] + removed[kind] < before[kind]
        ]
    return lost


def copy_path(path: Path) -> Path:
    """`budget.xlsx` -> `budget (coscribe).xlsx`, numbered if that is taken."""
    candidate = path.with_name(f"{path.stem} (coscribe){path.suffix}")
    number = 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} (coscribe {number}){path.suffix}")
        number += 1
    return candidate


class WorkbookEdit(SingleFileCommit):
    """One interactive edit. Its host keeps evidence for this call, with no automatic retry."""

    def __init__(self, path: Path, action: str) -> None:
        self.files = CommitFiles({}, path)
        self.scope = Scope({})
        self.original: Original
        self.candidate: Path
        self.checked: bytes
        self.changes: dict[str, list[str]]
        evidence = {"actor": current_agent.get(), "action": action, "operation_id": uuid4().hex}
        # The tool call owns the receipt in memory. Only a durable host can replay it.
        super().__init__({}, evidence, lambda _: None)
        self.capture()

    def resolve(self) -> CommitFiles:
        return self.files

    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        self.candidate.replace(stage)
        return {"receipt": self.changes}

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        return hashlib.sha256(data.getbuffer()).digest() == self.checked

    @staticmethod
    def require_checked(recalc: dict[str, Any]) -> None:
        # The chart pass can only see its own first missing value. Report the
        # underlying unchecked cells before it reads stale or missing caches.
        if missing := recalc.get("unchecked"):
            raise ValueError(
                "Formula value unverified at " + ", ".join(missing["cells"]) + ". " + missing["why"]
            )

    def verify(
        self,
        candidate: Path,
        workbook: Any,
        recalc: dict[str, Any],
        *,
        recalculated: set[Cell] | None = None,
        expanded: dict[Cell, str] | None = None,
    ) -> None:
        from openpyxl.utils.cell import coordinate_to_tuple

        self.require_checked(recalc)
        self.candidate = candidate
        self.checked = hashlib.sha256(candidate.read_bytes()).digest()
        after = snapshot(candidate, workbook)
        before = self.scope.before
        references = References(workbook)
        unknown = []
        unresolved_names = []
        for key, value in after.items():
            sheet, kind, address = key
            if kind != "cell" or value[0] != "f":
                continue
            cache = (sheet, "recalculated", address)
            text = value[1] if isinstance(value[1], str) else value[1].get("text") or ""
            text = text.removeprefix("=")
            cell = (sheet, *coordinate_to_tuple(address))
            if cache not in after or recalc["status"] == "skipped":
                unknown.append(f"{sheet}!{address}")
            elif expanded and cell in expanded and expanded[cell] != text:
                unknown.append(f"{sheet}!{address}")
            # A rebuild cannot prove a shortened SUMIF was expanded, or that an
            # INDEX endpoint was untouched. IFERROR can hide either mistake.
            elif (
                not (expanded and cell in expanded)
                and references.calculation_text(text, cell) != text
                and (
                    recalculated is None
                    or cell in recalculated
                    or before.get(key) != value
                    or before.get(cache) != after[cache]
                )
            ):
                unknown.append(f"{sheet}!{address}")
            # A formerly usable value cannot prove a name is missing in Excel, and
            # the calculator cannot vouch for a saved value it failed to compute.
            elif (
                after[cache] == ("e", "#NAME?")
                and before.get(cache, ("e",))[0] in ("n", "str", "b")
                and before.get(key) == value
            ):
                unresolved_names.append(f"{sheet}!{address}")
        if unknown:
            raise ValueError(
                "Formula value unverified at " + ", ".join(unknown[:12]) + f". {NO_PREDICTIONS}"
            )
        if unresolved_names:
            raise ValueError(
                "Formula value unverified at "
                + ", ".join(sorted(unresolved_names)[:12])
                + ". The built-in calculator returned #NAME? for an unchanged formula with "
                "a previously saved value. The original workbook was not changed. " + NO_PREDICTIONS
            )
        self.changes = self.scope.receipt(after)
