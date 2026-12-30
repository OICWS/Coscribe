"""Score protected Office fields with the same comparisons used before publication."""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
from collections import Counter
from io import BytesIO
from itertools import groupby
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .tasks import DocxExpect, Task

Fields = dict[str, Any]


def _extras(path: Path, fields: Fields) -> None:
    # Some preservation probes cover parts beyond the interactive edit's model.
    with ZipFile(path) as package:
        for name in package.namelist():
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"):
                # openpyxl discards extensions such as the Plan fixture's sparklines.
                sheet = ET.fromstring(package.read(name))
                for i, ext in enumerate(sheet.iterfind(".//{*}extLst")):
                    fields[f"{name} extensions {i}"] = ET.tostring(ext)
            if (
                name.startswith(("customXml/", "word/comments", "xl/threadedComments/"))
                or "/media/" in name
                or name.startswith("word/charts/")
            ):
                data = package.read(name)
                if name.startswith("word/comments"):
                    # Saving a document writes this part again. Compare what it says.
                    data = ET.canonicalize(data.decode("utf-8-sig")).encode()
                fields[name] = hashlib.sha256(data).digest()


def _paragraphs(fields: Fields, exclude: set[int]) -> dict[str, str]:
    # The original suite includes section moves and insertions. Match each
    # paragraph once, with its run and paragraph formatting, at any position.
    content = {}
    fields.pop("body structure")
    for key in list(fields):
        prefix, _, index = key.rpartition(" ")
        if prefix != "paragraph":
            continue
        body = fields.pop(key)
        props = fields.pop(f"paragraph properties {index}", None)
        fields.pop(f"paragraph ID {index}")
        if int(index) not in exclude:
            content[key] = json.dumps((body, props), sort_keys=True)
    return content


def _heading_promotion(
    before: Fields, after: Fields, result: Path, index: int, heading: dict[str, object]
) -> None:
    """Allow only the declared change from Normal to a specific heading on this paragraph."""
    from docx.oxml.ns import qn

    from .docx_checks import read_document

    level = heading.get("level")
    if type(level) is not int or not 1 <= level <= 9:
        return
    key = f"paragraph properties {index}"
    tag, attrs, text, children = before.get(key, (qn("w:pPr"), {}, None, ()))
    # The comparison stores XML as (tag, attributes, text, children). Keep all
    # existing properties in order, including paragraph mark formatting.
    style, val = qn("w:pStyle"), qn("w:val")
    if children and children[0] == (style, {val: "Normal"}, None, ()):
        children = children[1:]
    if any(child[0] == style for child in children):
        return
    requested = (style, {val: f"Heading{level}"}, None, ())
    expected = (tag, attrs, text, (requested, *children))
    if after.get(key) != expected:
        return
    paragraphs = read_document(result).paragraphs
    if index <= len(paragraphs) and paragraphs[index - 1].accepted == heading.get("text"):
        before[key] = expected


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"


def _toc_bookmarks(node: Any) -> dict[str, str]:
    """The table of contents' own bookmarks inside a compared field: name to ID."""
    tag, attributes, _, children = node
    found = {name: id for child in children for name, id in _toc_bookmarks(child).items()}
    if tag == _W + "bookmarkStart" and attributes.get(_W + "name", "").startswith("_Toc"):
        found[attributes[_W + "name"]] = attributes.get(_W + "id")
    return found


def _without_ids(node: Any, bookmarks: set[str]) -> Any:
    """The same field without save IDs and without the bookmarks with these IDs."""
    tag, attributes, text, children = node
    shown = {
        key: value
        for key, value in attributes.items()
        if key not in (_W14 + "paraId", _W14 + "textId") and not key.startswith(_W + "rsid")
    }
    kept = tuple(
        _without_ids(child, bookmarks)
        for child in children
        if child[0] not in (_W + "bookmarkStart", _W + "bookmarkEnd")
        or child[1].get(_W + "id") not in bookmarks
    )
    return tag, shown, text, kept


def _without_inserted_mark(props: Any) -> Any:
    # Word records a paragraph inserted after this one as a tracked insertion of
    # this one's mark. The paragraph itself says and looks the same.
    tag, attributes, text, children = props
    kept = []
    for child in children:
        if child[0] == _W + "rPr":
            rest = tuple(mark for mark in child[3] if mark[0] != _W + "ins")
            if not rest:
                continue
            child = (*child[:3], rest)
        kept.append(child)
    return (tag, attributes, text, tuple(kept)) if kept else None


def _ignore_consequences(before: Fields, after: Fields, expect: DocxExpect) -> None:
    """Leave out what no reader sees and what the requested edit brings with it."""
    bodies = [
        key
        for key in before.keys() | after.keys()
        if key.startswith("paragraph ") and not key.startswith(("paragraph ID ", "paragraph prop"))
    ]
    existing = {name for key in bodies if key in before for name in _toc_bookmarks(before[key])}
    added = {
        id
        for key in bodies
        if expect.toc and key in after
        for name, id in _toc_bookmarks(after[key]).items()
        if name not in existing
    }
    for fields, bookmarks in ((before, set()), (after, added)):
        for key, value in list(fields.items()):
            if value is None:
                continue
            if key in bodies:
                fields[key] = _without_ids(value, bookmarks)
            elif key.startswith("paragraph properties ") and expect.tracked:
                fields[key] = _without_inserted_mark(value)
                if fields[key] is None:
                    del fields[key]
            elif key.startswith(("header section ", "footer section ")):
                part, (story, dependencies) = value
                fields[key] = (part, (_without_ids(story, set()), dependencies))
    if expect.toc:
        # Asks Word to fill in the new table of contents when it opens the file.
        if before.get("setting updateFields") is None:
            after.pop("setting updateFields", None)
        for key in [k for k in after if k.startswith("style ") and k not in before]:
            names = [
                child[1].get(_W + "val", "") for child in after[key][3] if child[0] == _W + "name"
            ]
            if any(name.lower().startswith("toc ") for name in names):
                del after[key]


def _ignore_save_record(before: Fields, after: Fields) -> None:
    """Who saved a file and when. A library that finds no such record writes its own, but an
    author the original names has to stay."""
    for name in ("created", "lastModifiedBy", "creator"):
        key = f"document property {name}"
        if name != "creator" or before.get(key) is None:
            before.pop(key, None)
            after.pop(key, None)


def _word(
    source: Path,
    result: Path,
    scope: list[str],
    *,
    allow_moves: bool,
    expect: DocxExpect,
) -> tuple[Fields, Fields]:
    from coscribe_docx import compare_fields
    from docx.oxml.ns import qn

    headings = expect.headings
    before, after = compare_fields(source.read_bytes(), result.read_bytes())
    _ignore_consequences(before, after, expect)
    for path, fields in ((source, before), (result, after)):
        _extras(path, fields)
    if "body:*" in scope:
        for fields in (before, after):
            for key in list(fields):
                if key.startswith("paragraph ") or key == "body structure":
                    del fields[key]
        return before, after

    targets = set()
    with ZipFile(source) as package:
        root = ET.fromstring(package.read("word/document.xml"))
        for i, node in enumerate(root.iter(qn("w:p")), 1):
            text = "".join(t.text or "" for t in node.iter(qn("w:t")))
            if any(token in text for token in scope):
                targets.add(i)
    if allow_moves:
        previous = _paragraphs(before, targets)
        current = Counter(_paragraphs(after, set()).values())
        for key, value in previous.items():
            before[key] = value
            if current[value]:
                after[key] = value
                current[value] -= 1
    else:
        if len(targets) == len(headings) == 1:
            _heading_promotion(before, after, result, next(iter(targets)), headings[0])
        for i in targets:
            before.pop(f"paragraph {i}")
            after.pop(f"paragraph {i}", None)
        # The Word writer can assign missing IDs even outside the selected paragraph.
        for key, value in before.items():
            if key.startswith("paragraph ID ") and value is None and after.get(key):
                after[key] = None
    return before, after


def _excel(source: Path, result: Path, scope: list[str]) -> tuple[Fields, Fields]:
    from coscribe_xlsx import Fields as ExcelFields
    from coscribe_xlsx import Scope, describe, snapshot
    from openpyxl import load_workbook
    from openpyxl.utils import column_index_from_string
    from openpyxl.worksheet.cell_range import CellRange, MultiCellRange

    def workbook_fields(path: Path) -> ExcelFields:
        book = load_workbook(path)
        fields = snapshot(path, book)
        # Local names can shadow workbook names with the same spelling.
        for sheet in book.worksheets:
            for name, definition in sheet.defined_names.items():
                fields[sheet.title, "name", name] = ET.tostring(definition.to_tree())
        return fields

    original = workbook_fields(source)
    candidate = workbook_fields(result)
    edit = Scope(original)
    ranges = [CellRange(item) for item in scope]
    edit.added.update(r.title for r in ranges if (r.title, "sheet", "") not in original)
    for key in original.keys() | candidate.keys():
        sheet, kind, address = key
        targets = [r for r in ranges if r.title == sheet]
        if kind in {"cell", "style", "note", "link"}:
            if any(address in r for r in targets):
                edit.requested.add(key)
        elif kind in {"rule", "validation", "merge"}:
            regions = MultiCellRange(address.partition(" #")[0])
            if all(any(region.coord in r for r in targets) for region in regions.ranges):
                edit.requested.add(key)
        elif kind == "width":
            if any(r.min_col <= column_index_from_string(address) <= r.max_col for r in targets):
                edit.allowed.add(key)

    before: Fields = {}
    after: Fields = {}
    for key in original.keys() | candidate.keys():
        if edit.classify(key, candidate) not in {"collateral", "unverified"}:
            continue
        if key in original:
            before[describe(key)] = original[key]
        if key in candidate:
            after[describe(key)] = candidate[key]
    _extras(source, before)
    _extras(result, after)
    return before, after


def _title(slide: Any, shape_id: int) -> Any:
    """The shape with this ID, or None once an edit deleted or replaced it."""
    if slide is None:
        return None
    return next(
        (
            shape
            for shape in slide.element.iterfind(".//{*}sp")
            if shape.find("./{*}nvSpPr/{*}cNvPr").get("id") == str(shape_id)
        ),
        None,
    )


def _title_format(shape: Any) -> Fields:
    """Compare local size and fill changes, independent of words or run boundaries."""
    from lxml import etree
    from pptx.oxml.ns import qn

    fills = {
        qn("a:" + tag)
        for tag in ("solidFill", "noFill", "gradFill", "blipFill", "pattFill", "grpFill")
    }
    body = shape.find(qn("p:txBody"))
    sizes, colours = [], []
    for paragraph in body.findall(qn("a:p")):
        props = paragraph.find(qn("a:pPr"))
        level = int(props.get("lvl", "0")) if props is not None else 0
        defaults = [
            paragraph.find("./{*}pPr/{*}defRPr"),
            body.find(f"./{{*}}lstStyle/{{*}}lvl{level + 1}pPr/{{*}}defRPr"),
            body.find("./{*}lstStyle/{*}defPPr/{*}defRPr"),
        ]
        for run in paragraph:
            if not run.findtext(qn("a:t")):
                continue
            # No local value means inheritance from the layout/master. Those
            # parts are already protected by the package comparison.
            layers = [p for p in (run.find(qn("a:rPr")), *defaults) if p is not None]
            size = next((int(p.attrib["sz"]) for p in layers if "sz" in p.attrib), None)
            fill = next((child for p in layers for child in p if child.tag in fills), None)
            sizes.append(size if size is not None else ("inherited", level))
            colours.append(
                etree.tostring(fill, method="c14n", exclusive=True)
                if fill is not None
                else ("inherited", level)
            )
    return {
        "font size": [value for value, _ in groupby(sizes)],
        "colour": [value for value, _ in groupby(colours)],
    }


def _declare_present_parts(types: Any, names: list[str]) -> None:
    """Drop declarations for parts and extensions the package does not hold."""
    declared = {node.get("PartName") for node in types}
    parts = {f"/{name}" for name in names}
    extensions = {p.rpartition(".")[2].lower() for p in parts - declared}
    for node in list(types):
        extension = node.get("Extension")
        if (
            node.get("PartName") not in parts
            if extension is None
            else (extension.lower() not in extensions)
        ):
            types.remove(node)


_COLOURS = {"solidFill", "gradFill", "pattFill", "buClr", "highlight", "bg"}
_COLOURS |= {"schemeClr", "srgbClr", "sysClr", "prstClr"}
_EMPTY_ONCE_PLAIN = {"rPr", "pPr", "endParaRPr", "defRPr", "ln"}
# What a save writes about itself, and the picture a file browser shows.
_SAVE_RECORD = {"modified", "lastModifiedBy", "revision"}


def _drop_colours(root: Any) -> None:
    """Leave everything about a slide except its colours. Removing a fill is not a new colour,
    so `noFill` stays."""
    for node in list(root.iter()):
        if isinstance(node.tag, str) and node.tag.rpartition("}")[2] in _COLOURS:
            node.getparent().remove(node)
    for node in reversed(list(root.iter())):
        if (
            isinstance(node.tag, str)
            and node.tag.rpartition("}")[2] in _EMPTY_ONCE_PLAIN
            and not len(node)
            and not node.attrib
        ):
            node.getparent().remove(node)


def _drop_group_frames(root: Any) -> None:
    """A group whose frame neither scales nor shifts its shapes shows only them. Its frame follows
    when one of them grows for its new text, so it says nothing of its own."""
    for frame in root.iterfind(".//{*}grpSpPr/{*}xfrm"):
        parts = [frame.find(f"{{*}}{name}") for name in ("off", "chOff", "ext", "chExt")]
        if frame.attrib or any(part is None for part in parts):
            continue
        offset, child_offset, extent, child_extent = parts
        if dict(offset.attrib) == dict(child_offset.attrib) and dict(extent.attrib) == dict(
            child_extent.attrib
        ):
            for part in parts:
                for name in part.attrib:
                    part.set(name, "0")


def _compact(path: Path, *, colours: bool = True) -> bytes:
    """The package without differences no reader of the deck can see: ZIP folder entries,
    declarations of absent parts, relative link targets, line breaks between XML elements, the
    empty text body of a plain shape, the frame of a plain group and the record of the save.
    An ordinary library drops or adds these when it saves, so counting them would score the
    library, not the edit. Without `colours`, a request to recolour the deck doesn't count as
    damage to it either."""
    from lxml import etree

    output = BytesIO()
    with ZipFile(path) as package, ZipFile(output, "w") as compact:
        for entry in package.infolist():
            if entry.is_dir() or entry.filename.startswith(("docProps/thumbnail", "docProps/app")):
                continue
            data = package.read(entry)
            if entry.filename.endswith((".xml", ".rels")):
                root = etree.fromstring(data, etree.XMLParser(resolve_entities=False))
                for node in root.iter():
                    # Spaces a person typed sit in an element without children.
                    if len(node) and not (node.text or "").strip():
                        node.text = None
                    if not (node.tail or "").strip():
                        node.tail = None
                if entry.filename.startswith("ppt/slides/slide"):
                    _drop_group_frames(root)
                    for body in root.findall(".//{*}sp/{*}txBody"):
                        shape = body.getparent()
                        if (
                            shape.find("./{*}nvSpPr/{*}nvPr/{*}ph") is None
                            and body.find(".//{*}r") is None
                            and body.find(".//{*}fld") is None
                        ):
                            shape.remove(body)
                if not colours and re.match(
                    r"ppt/(slides|slideLayouts|slideMasters)/[^/]+\.xml$", entry.filename
                ):
                    _drop_colours(root)
                elif entry.filename == "docProps/core.xml":
                    for node in list(root):
                        if node.tag.rpartition("}")[2] in _SAVE_RECORD:
                            root.remove(node)
                elif entry.filename == "[Content_Types].xml":
                    _declare_present_parts(root, package.namelist())
                elif entry.filename.endswith(".rels"):
                    folder = posixpath.dirname(posixpath.dirname(f"/{entry.filename}"))
                    for link in list(root):
                        if link.get("Type", "").endswith(("/thumbnail", "/extended-properties")):
                            root.remove(link)
                        elif link.get("TargetMode") != "External":
                            target = posixpath.join(folder, link.get("Target", ""))
                            link.set("Target", posixpath.normpath(target))
                data = etree.tostring(root)
            compact.writestr(entry, data)
    return output.getvalue()


def _with_added_slides(source: Path, result: Path) -> set[str]:
    """What an inserted slide changes by necessity, as names of parts. A lost, reordered or
    rewired original slide is not among them."""
    from pptx import Presentation

    original, saved = Presentation(source), Presentation(result)
    order = [slide.slide_id for slide in original.slides]
    present = [s.slide_id for s in saved.slides]
    if len(present) == len(order) or [i for i in present if i in order] != order:
        return set()

    def rels(part: Any) -> set[tuple[str, str]]:
        # Saving can renumber the parts after an insertion, so compare what a slide points to.
        return {
            (r.reltype, r.target_ref if r.is_external else str(r.target_part.partname))
            for r in part.rels.values()
            if "/ppt/slides/" not in str(getattr(r, "_target", ""))
            and not r.reltype.endswith(("/slide", "/notesSlide"))
        }

    if not rels(original.part) <= rels(saved.part):
        return set()
    allowed = {
        "[Content_Types].xml",
        "docProps/app.xml",
        "ppt/_rels/presentation.xml.rels",
    }
    kept = {slide.slide_id: slide for slide in saved.slides}
    allowed.update(
        f"ppt/slides/_rels/{str(slide.part.partname).rpartition('/')[2]}.rels"
        for slide in original.slides
        if rels(slide.part) == rels(kept[slide.slide_id].part)
    )
    with ZipFile(source) as before, ZipFile(result) as after:
        new = after.NameToInfo.keys() - before.NameToInfo.keys()
    allowed.update(name for name in new if not name.startswith(("ppt/slideM", "ppt/slideL")))
    return allowed


def _chart_series(package: ZipFile, name: str) -> list[Any]:
    """What a reader takes from each series of a chart: its name and each point's label with its
    number, in order. The last item says whether the chart's own workbook holds the same: Edit
    Data shows the workbook, not the numbers cached for display."""
    from openpyxl import load_workbook
    from openpyxl.utils.cell import range_boundaries

    folder, _, file = name.rpartition("/")
    sheets: dict[str, Any] = {}
    links = f"{folder}/_rels/{file}.rels"
    for link in ET.fromstring(package.read(links)) if links in package.namelist() else ():
        if link.get("Type", "").endswith("/package"):
            path = posixpath.normpath(posixpath.join(folder, link.get("Target", ""))).lstrip("/")
            book = load_workbook(BytesIO(package.read(path)), data_only=True)
            sheets = {sheet.title: sheet for sheet in book}

    def text(value: Any) -> str:
        try:
            return repr(float(value))
        except (TypeError, ValueError):
            return str(value)

    def backed(reference: Any) -> bool:
        sheet, _, area = (reference.findtext("{*}f") or "").rpartition("!")
        sheet = sheet.strip("'").replace("''", "'")
        if sheet not in sheets:
            return False
        left, top, right, bottom = range_boundaries(area)
        cells = [
            sheets[sheet].cell(row, column).value
            for row in range(top, bottom + 1)
            for column in range(left, right + 1)
        ]
        shown = {int(p.get("idx")): p.findtext("{*}v") for p in reference.iterfind(".//{*}pt")}
        return {i: text(v) for i, v in enumerate(cells) if v is not None} == {
            i: text(v) for i, v in shown.items()
        }

    return [
        [
            *(
                [(p.get("idx"), text(p.findtext("{*}v"))) for p in series.iterfind(path)]
                for path in ("{*}tx//{*}pt", "{*}cat//{*}pt", "{*}val//{*}pt")
            ),
            all(backed(node) for node in series.iter() if node.find("{*}f") is not None),
        ]
        for series in ET.fromstring(package.read(name)).iterfind(".//{*}ser")
    ]


def _table_values(slide: Any) -> list[tuple[frozenset[str], str]]:
    """Each value of the slide's tables with the labels of its row and column, so that it may
    move with them or the table be turned, but not end up under another label."""
    from .text_checks import normalise

    found = []
    for table in slide.iterfind(".//{*}tbl"):
        rows = [
            [normalise("".join(t.text or "" for t in cell.iterfind(".//{*}t"))) for cell in row]
            for row in ([c for c in tr if c.tag.endswith("}tc")] for tr in table.iterfind("{*}tr"))
        ]
        for row in rows[1:]:
            for label, value in zip(rows[0][1:], row[1:], strict=False):
                # Repeating the unit from the heading next to the figure changes nothing.
                unit = re.search(r"(?<=[0-9])[^0-9.%]+$", value)
                if unit and unit.group() in label:
                    value = value[: unit.start()]
                found.append((frozenset((row[0], label)), value))
    return found


def _place(clause: str, text: str) -> tuple[str, int]:
    """Take the clause out of the text: as a paragraph of its own if there is one, else wherever
    paragraphs now start and end inside it. A figure that ends the clause may also stand right
    before it, as on a card with a large number."""
    letters = "\0*".join(map(re.escape, clause))
    patterns = [rf"(?<![^\0]){re.escape(clause)}(?![^\0])", rf"(?<![0-9]){letters}(?![0-9])"]
    figure = re.search(r"[+-]?[0-9][0-9.]*[^0-9]{0,2}$", clause)
    if figure and figure.start():
        words = "\0*".join(map(re.escape, clause[: figure.start()]))
        patterns.append(rf"(?<![0-9]){re.escape(figure.group())}\0+{words}")
    for pattern in patterns:
        text, found = re.subn(pattern, "\0", text, count=1)
        if found:
            return text, found
    return text, 0


def _redesign(source: Path, result: Path) -> tuple[set[str], set[str]]:
    """A redesign may rebuild every slide, so it is held to the content: each clause is still
    readable somewhere, each table value under its labels and each native chart
    series with its labels and numbers.
    `pictures_of` compares the pictures as they look."""
    from .text_checks import normalise

    def content(path: Path) -> tuple[list[str], list[Any], Counter[Any]]:
        texts, series = [], []
        values: Counter[Any] = Counter()
        with ZipFile(path) as package:
            for name in package.namelist():
                if name.startswith("ppt/slides/slide"):
                    root = ET.fromstring(package.read(name))
                    values.update(_table_values(root))
                    for paragraph in root.iterfind(".//{*}p"):
                        texts.append("".join(t.text or "" for t in paragraph.iterfind(".//{*}t")))
                elif name.startswith("ppt/charts/chart"):
                    series += _chart_series(package, name)
        return [t for t in texts if t.strip()], series, values

    old, old_series, old_values = content(source)
    new, new_series, new_values = content(result)
    names = {item: f"table value {' / '.join(sorted(item[0]))} {item[1]}" for item in old_values}
    keys = set(names.values())
    changed = {names[item] for item in old_values - new_values}
    # Each occurrence needs its own place in the result: a table label is not kept because the
    # same word is also in a sentence. A paragraph that is no longer whole is looked for clause by
    # clause, as a redesign may cut it into cards. The longest text takes its place first.
    # Dots and bars between the words of a cover line are decoration.
    text = "\0".join(re.sub(r"[·•|]", "", normalise(paragraph)) for paragraph in new)
    whole = set(text.split("\0"))
    seen: Counter[str] = Counter()
    wanted = []
    for paragraph in old:
        seen[paragraph] += 1
        key = f"slide text {paragraph!r}"
        if seen[paragraph] > 1:
            key += f" #{seen[paragraph]}"
        keys.add(key)
        plain = re.sub(r"[·•|]", "", normalise(paragraph))
        clauses = [plain] if plain in whole else re.split(r"[,;:、。]", plain)
        wanted += [(clause, key) for clause in clauses if clause]
    for clause, key in sorted(wanted, key=lambda item: -len(item[0])):
        text, found = _place(clause, text)
        if not found:
            changed.add(key)
    for i, values in enumerate(old_series, 1):
        keys.add(f"chart series {i}")
        if values in new_series:
            new_series.remove(values)
        else:
            changed.add(f"chart series {i}")
    return keys, changed


def _slides(
    source: Path, result: Path, scope: list[str], replacements: set[str]
) -> tuple[set[str], set[str]]:
    from coscribe_pptx.verification import EditScope
    from pptx import Presentation

    original = Presentation(source)
    edit = EditScope(original)
    titles: list[tuple[int, int]] = []
    with ZipFile(source) as package:
        for name, number in edit.slides.items():
            slide = ET.fromstring(package.read(name))
            for shape in slide.findall(".//{*}spTree//*"):
                info = shape.find("./*/{*}cNvPr")
                if info is None:
                    continue
                # A group contains its children's text but does not own that text.
                text = (
                    ""
                    if shape.tag.endswith("}grpSp")
                    else "".join(t.text or "" for t in shape.iterfind(".//{*}t"))
                )
                # A literal the edit must replace grants text rights only. In
                # particular the placeholder must keep its inherited position.
                if shape.tag.endswith("}sp") and any(token in text for token in replacements):
                    shape_id = int(info.attrib["id"])
                    edit.text(number, shape_id, None)
                    placeholder = shape.find("./{*}nvSpPr/{*}nvPr/{*}ph")
                    if placeholder is not None and placeholder.get("type") in {"title", "ctrTitle"}:
                        titles.append((number, shape_id))
                elif any(token in text or token in info.get("name", "") for token in scope):
                    edit.request(number, int(info.attrib["id"]), "delete")

    insertion = _with_added_slides(source, result) if "slides:added" in scope else set()
    if insertion:
        edit.slide_list()
    colours = "colours:*" not in scope
    comparison = edit.compare(_compact(source, colours=colours), _compact(result, colours=colours))
    kept_ids = {slide.slide_id for slide in Presentation(result).slides}
    gone = {
        str(slide.part.partname).lstrip("/")
        for slide in original.slides
        if slide.slide_id not in kept_ids
    }
    unverified = set(comparison.unverified)
    unverified -= {f"Missing or ambiguous slide: {name}" for name in gone}
    if unverified:
        raise ValueError(", ".join(sorted(unverified)))
    keys = {f"slide {name}" for name in gone}
    for key, name in comparison.protected.items():
        if name.startswith("ppt/theme/") and not colours:
            continue
        if name in insertion or (insertion and key.startswith("added slide ")):
            continue
        keys.add(key)
    changed = keys.intersection(comparison.collateral) | {f"slide {name}" for name in gone}

    # EditScope grants the text body as a whole. A title replacement has a
    # narrower scope. Match the original placeholder by slide and shape ID.
    if titles:
        saved = Presentation(result)
        for number, shape_id in titles:
            prior = original.slides[number - 1]
            title = _title(saved.slides.get(prior.slide_id), shape_id)
            present = f"title slide {number} shape {shape_id}"
            keys.add(present)
            if title is None:
                changed.add(present)
                continue
            before = _title_format(_title(prior, shape_id))
            after = _title_format(title)
            for field, value in before.items():
                key = f"title {field} slide {number} shape {shape_id}"
                keys.add(key)
                if after[field] != value:
                    changed.add(key)
    return keys, changed


def preservation(task: Task, result: Path | None) -> dict[str, Any]:
    """A declared scope comes from the original, never from the candidate's edits."""
    original = task.expect.original
    if not original:
        return {}
    if result is None:
        return {"preservation": {"score": 0.0, "collateral_changes": None}}
    try:
        source = next(p for p in task.inputs if p.name == original)
        scope = task.expect.may_change or []
        if task.kind == "pptx":
            replacements = (
                set() if task.broad_scope else set(scope).intersection(task.expect.absent)
            )
            if "appearance:*" in scope:
                keys, changed = _redesign(source, result)
            else:
                keys, changed = _slides(source, result, scope, replacements)
        else:
            if task.kind == "docx":
                assert isinstance(task.expect, DocxExpect)
                before, after = _word(
                    source,
                    result,
                    scope,
                    allow_moves=task.broad_scope,
                    expect=task.expect,
                )
            else:
                before, after = _excel(source, result, scope)
            _ignore_save_record(before, after)
            keys = before.keys() | after.keys()
            absent = object()
            changed = {k for k in keys if before.get(k, absent) != after.get(k, absent)}
        changes = {k: 1 for k in sorted(changed)}
        kept = len(keys) - len(changes)
        return {
            "preservation": {
                "score": kept / len(keys) if keys else None,
                "kept": kept,
                "checked": len(keys),
                "changed": changes,
                "collateral_changes": len(changes),
            }
        }
    except Exception as exc:  # noqa: BLE001 -- retain the other task findings
        return {"preservation": {"score": 0.0, "error": str(exc), "collateral_changes": None}}
